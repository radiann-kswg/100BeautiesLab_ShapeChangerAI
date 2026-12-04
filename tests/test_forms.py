"""変形前の形態（ナンバーテールズのコアフォルダ姿など）を、単体・合同・自然文・改稿で指定できるかの回帰テスト。

    python tests/test_forms.py
    python -m pytest tests/

2026-11-25 の Cowork で、42(ヨツグ) と 58(イソヤ) をコアフォルダ姿で箱化する合同の依頼が、
合同のツールに形態の指定が無かったためにヒューマノイド姿（上着を着た姿）で描かれた。
生成 API も Vision も呼ばない。
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.mcp_server import server, tools  # noqa: E402
from src.pipeline import natural_parser, shape_pipeline  # noqa: E402
from tests.test_pipeline import _run  # noqa: E402


def _forms(preview):
    return [subject["form"] for subject in preview["subjects"]]


def test_joint_takes_form_per_character_and_a_common_default():
    per_subject = json.dumps([{"id": "58", "mode": 0, "form": "corefolder"}, {"id": "42", "mode": 0}])
    assert _forms(shape_pipeline.preview(["--subjects", per_subject])) == ["corefolder", "humanoid"]
    # 全員共通の --form は既定で、キャラクターごとの form が優先する
    mixed = json.dumps([{"id": "58", "mode": 0, "form": "humanoid"}, {"id": "42", "mode": 0}])
    preview = shape_pipeline.preview(["--subjects", mixed, "--form", "corefolder"])
    assert _forms(preview) == ["humanoid", "corefolder"]
    assert preview["subjects"][1]["selectable_forms"] == ["humanoid", "corefolder"]
    assert "変形前の形態: コアフォルダ" in preview["subjects"][1]["prompt"]
    # コアフォルダの公式画像を参照に使う
    assert any("/corefolder/" in ref["source"] for ref in preview["subjects"][1]["references"])
    assert _forms(shape_pipeline.preview(["--joint", "58:0,42:0", "--form", "corefolder"])) == ["corefolder"] * 2


def test_common_form_skips_characters_without_forms_but_a_named_form_must_exist():
    preview = shape_pipeline.preview(["--joint", "58:0,SCG-AW:4", "--form", "corefolder"])
    assert _forms(preview) == ["corefolder", None]
    bad = json.dumps([{"id": "58", "mode": 0}, {"id": "SCG-AW", "mode": 4, "form": "corefolder"}])
    code, _, err = _run(["--subjects", bad, "--dry-run"])
    assert code != 0 and "形態 'corefolder' のデータがありません" in err, err[-300:]
    wrong = json.dumps([{"id": "58", "mode": 0, "form": "beast"}, {"id": "42", "mode": 0}])
    code, _, err = _run(["--subjects", wrong, "--dry-run"])
    assert code == 2 and "form は humanoid / corefolder" in err, err[-300:]


def test_connector_passes_form_for_joint_subjects_and_the_common_default():
    params = server.GenerateJointInput(subjects=[{"id": "58", "mode": 0, "form": "corefolder"},
                                                 {"id": "42", "mode": 0, "form": "corefolder"}]).model_dump()
    params.pop("dry_run")
    argv = tools.build_argv(params)
    (subjects,) = [arg for arg in argv if arg.startswith("--subjects=")]
    assert [item["form"] for item in json.loads(subjects.split("=", 1)[1])] == ["corefolder", "corefolder"]
    assert not any(arg.startswith("--joint=") for arg in argv)       # 短い --joint は形態を運べない
    common = server.GenerateJointInput(subjects=[{"id": "58", "mode": 0}, {"id": "42", "mode": 0}],
                                       form="corefolder").model_dump()
    common.pop("dry_run")
    assert "--form=corefolder" in tools.build_argv(common)
    preview = tools.dry_run(tools.build_argv(params))
    assert _forms(preview) == ["corefolder", "corefolder"]


def test_character_list_shows_selectable_forms():
    entries = {entry["badge"]: entry for entry in tools.list_characters("NumberTales")}
    assert entries["NTS-58"]["forms"] == ["humanoid", "corefolder"]
    others = {entry["badge"]: entry for entry in tools.list_characters("SinisterChangingGirls")}
    assert "forms" not in others["SCG-AW"]


def test_joint_connector_resolves_badges_and_forms_across_works():
    subjects = [{"id": "NTS-78", "mode": 4, "form": "corefolder"},
                {"id": "SCG-NNE", "mode": 4, "form": "humanoid"}]
    for entries, work in ((subjects, "NumberTales"), (subjects[::-1], "SinisterChangingGirls")):
        params = server.GenerateJointInput(subjects=entries, work=work, dry_run=True)
        preview = json.loads(asyncio.run(server.shapechange_generate_joint(params)))
        assert preview["status"] == "dry_run", preview.get("message")
        by_name = {item["character"]: item for item in preview["subjects"]}
        assert list(by_name) == (["78(ナナハ)", "錦野 舞"] if work == "NumberTales" else ["錦野 舞", "78(ナナハ)"])
        assert by_name["78(ナナハ)"]["form"] == "corefolder"
        assert any("/corefolder/" in ref["source"] for ref in by_name["78(ナナハ)"]["references"])
        assert by_name["錦野 舞"]["form"] is None
        assert any("/Works_SinisterChangingGirls/" in ref["source"] for ref in by_name["錦野 舞"]["references"])


def test_joint_common_form_skips_state_only_characters():
    result = shape_pipeline.preview(["--joint", "NTS-78:4,SCG-NNE:4", "--form", "corefolder"])
    assert _forms(result) == ["corefolder", None]


def test_natural_joint_keeps_the_requested_badges_across_works():
    subjects = [{"character": "NTS-78", "mode": 4, "form": "corefolder"},
                {"character": "SCG-NNE", "mode": 4, "form": "humanoid"}]
    for order in (subjects, subjects[::-1]):
        preview = shape_pipeline.preview(["--natural", "ナナハと錦野舞を球にする", "--work=NumberTales"],
                                         ask=lambda *_: {"subjects": order})
        assert [item["badge"] for item in preview["interpretation"]["subjects"]] == [
            item["character"] for item in order]
        assert _forms(preview) == ["corefolder" if item["character"] == "NTS-78" else None for item in order]


def test_natural_request_reads_the_form_of_each_character():
    def ask(prompt, images):
        assert "subjects[].form" in prompt and "corefolder" in prompt
        return {"subjects": [{"character": "58", "mode": 0, "form": "corefolder"},
                             {"character": "42", "mode": 0, "form": "corefolder"}], "layout": "single"}

    parsed = natural_parser.parse_request("42(ヨツグ)と58(イソヤ)がコアフォルダ姿で箱化している", ask)
    (subjects,) = [arg for arg in parsed["argv"] if arg.startswith("--subjects=")]
    assert [item["form"] for item in json.loads(subjects.split("=", 1)[1])] == ["corefolder", "corefolder"]
    assert [item["form"] for item in parsed["interpretation"]["subjects"]] == ["corefolder", "corefolder"]

    single = natural_parser.parse_request(
        "57をコアフォルダで球に", lambda prompt, images: {"subjects": [{"character": "57", "mode": 4, "form": "corefolder"}]})
    assert single["argv"][-2:] == ["--form", "corefolder"]
    # 形態を持たない子には、読み違えた形態を当てない
    other = natural_parser.parse_request(
        "スフィリアを球に", lambda prompt, images: {"subjects": [{"character": "SCG-AW", "mode": 4, "form": "corefolder"}]})
    assert "--form" not in other["argv"] and "form" not in other["interpretation"]["subjects"][0]


def test_iterate_can_change_the_form_for_everyone_or_one_character():
    previous = ["--subjects=" + json.dumps([{"id": "58", "mode": 0}, {"id": "42", "mode": 0}])]
    argv, record = tools.apply_changes(previous, {"form": "corefolder"})
    assert "--form=corefolder" in argv and record["form"] == {"before": None, "after": "corefolder"}
    argv, record = tools.apply_changes(previous, {}, [{"index": 1, "form": "corefolder"}])
    (subjects,) = [arg for arg in argv if arg.startswith("--subjects=")]
    assert json.loads(subjects.split("=", 1)[1])[0]["form"] == "corefolder"
    assert record["subjects[1].form"] == {"before": None, "after": "corefolder"}
    assert _forms(shape_pipeline.preview(argv)) == ["corefolder", "humanoid"]
    # 空文字で前回の指定を消す
    argv, _ = tools.apply_changes(["--badge", "58", "--mode", "0", "--form=corefolder"], {"form": ""})
    assert not any(arg.startswith("--form") for arg in argv)


if __name__ == "__main__":
    from tests._runner import run_module_tests

    run_module_tests(globals())
