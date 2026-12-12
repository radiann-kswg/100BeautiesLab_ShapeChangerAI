"""prompt-pack（src/pipeline/prompt_pack.py）と、その入口（--from-pack・MCP の pack）の回帰テスト。生成 API は呼ばない。

    python tests/test_prompt_pack.py
    python -m pytest tests/
"""
from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.mcp_server import tools  # noqa: E402
from src.pipeline import shape_pipeline  # noqa: E402
from src.pipeline.prompt_pack import load_pack, parse_pack  # noqa: E402

PACK = """schema: prompt-pack/v1
approved_by: radiann
tested_in: gemini-app
target:
  num: 57
  form: humanoid
scene: "図書館で本を読んでいる"
composition: "斜め前からのアングル"
prompt_additions: |
  午後のやわらかい自然光
avoid: ["文字", "ロゴ"]
sc:
  mode: 4
run:
  rough_count: 2
notes: "テスト"
"""


def _data(**changes):
    import yaml

    data = yaml.safe_load(PACK)
    for key, value in changes.items():
        section, _, name = key.partition("__")
        if name:
            if value is None:
                data[section].pop(name, None)
            else:
                data.setdefault(section, {})[name] = value
        elif value is None:
            data.pop(section, None)
        else:
            data[section] = value
    return data


def _rejects(data) -> str:
    try:
        parse_pack(data)
    except ValueError as err:
        return str(err)
    raise AssertionError(f"受け付けてはいけない pack を受け付けた: {data}")


def test_pack_maps_to_the_cli_and_tool_fields():
    pack = load_pack(PACK, allow_path=False)
    assert pack.badge == "57" and pack.mode == 4 and pack.form == "humanoid" and pack.rough_count == 2
    assert pack.scene_text() == "図書館で本を読んでいる; 補足: 午後のやわらかい自然光; 描かないもの: 文字、ロゴ"
    assert pack.tool_fields() == {"badge": "57", "scene": pack.scene_text(), "mode": 4, "form": "humanoid",
                                  "extra": "構図: 斜め前からのアングル", "rough_count": 2}
    assert pack.argv()[:3] == ["--badge=57", f"--scene={pack.scene_text()}", "--mode=4"]
    assert pack.meta()["source"] == "inline" and pack.meta()["approved_by"] == "radiann"


def test_object_and_shape_details_are_carried():
    data = _data(sc={"object": "ソファ", "face": "none", "placement": "scene", "arms": "fold",
                     "appendages": "integrate", "expression": "眠そう"})
    fields = parse_pack(data).tool_fields()
    assert fields["object"] == "ソファ" and "mode" not in fields and fields["composition"] == "scene"
    assert fields["face"] == "none" and fields["arms"] == "fold" and fields["appendages"] == "integrate"
    assert fields["expression"] == "眠そう"
    assert parse_pack(_data(sc={"mode": 0, "amount": 0.5, "size": 1.5})).tool_fields()["amount"] == 0.5


def test_bad_packs_stop_with_a_reason():
    assert "sc 節" in _rejects(_data(sc=None))
    assert "どちらか一方" in _rejects(_data(sc={"mode": 4, "object": "ソファ"}))
    assert "どちらか一方" in _rejects(_data(sc={"face": "keep"}))
    assert "0〜15" in _rejects(_data(sc__mode=16))
    assert "0〜15" in _rejects(_data(sc__mode=True))
    assert "知らない項目" in _rejects(_data(sc__modes=3))
    assert "知らない項目" in _rejects(_data(run={"rough_counts": 3}))
    assert "知らない項目" in _rejects(_data(run={1: 2, "rough_counts": 3}))
    assert "run は対応表" in _rejects(_data(run=False))
    assert "sc.amount" in _rejects(_data(sc__amount=float("nan")))
    assert "知らない項目" in _rejects(_data(target={"num": 57, "from": "humanoid"}))
    assert "知らない項目" in _rejects(_data(extra="x"))
    assert "1〜5" in _rejects(_data(run={"rough_count": 6}))
    assert "approved_by" in _rejects(_data(approved_by=""))
    assert "scene" in _rejects(_data(scene=""))
    assert "target.form" in _rejects(_data(target={"num": 57, "form": "sphere"}))
    assert "変形完了" in _rejects(_data(sc={"object": "ソファ", "amount": 0.5}))
    assert "sc.face" in _rejects(_data(sc={"mode": 4, "face": "none"}))
    assert "上限" in _rejects(_data(prompt_additions="あ" * 590))


def test_a_ga_pack_with_an_sc_section_is_the_same_file():
    """GA の pack に sc 節を足しただけのファイルを、SC でもそのまま読める。"""
    ga = PACK.replace("sc:\n  mode: 4\n", "background: \"\"\nstyle: \"\"\nsc:\n  mode: 0\n")
    assert load_pack(ga, allow_path=False).mode == 0


def test_documented_pack_is_valid():
    doc = (_ROOT / "docs/usage-prompt-pack.md").read_text(encoding="utf-8")
    example = doc.split("```yaml\n", 1)[1].split("\n```", 1)[0]
    assert load_pack(example, allow_path=False).mode == 4


def test_from_pack_expands_and_records_the_pack():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "pack.yaml"
        path.write_text(PACK, encoding="utf-8")
        argv = shape_pipeline.expand_pack(["--from-pack", str(path), "--dry-run"])
        assert argv[0] == "--badge=57" and argv[-1] == "--dry-run"
        assert any(arg.startswith("--pack-meta=") and path.as_posix() in arg for arg in argv)
        for clash in (["--mode", "3"], ["--scene=海"], ["--joint", "85:0,73:3"], ["--quick"],
                      ["--rough-count=4"], ["--composition=scene"], ["--ref=trial.png"]):
            try:
                shape_pipeline.expand_pack(["--from-pack", str(path), *clash])
            except shape_pipeline.PipelineInputError as err:
                assert "一緒に指定できない" in str(err)
                continue
            raise AssertionError(f"pack と重なる指定を受け付けた: {clash}")
        plan = tools.dry_run([f"--from-pack={path}"])
        assert tools.dry_run([f"--from-pack={path}", "--im=[]"])["status"] == "error"
        assert tools.dry_run([f"--from-pack={path}", "--mo=3"])["status"] == "error"
    assert plan["status"] == "dry_run", plan
    assert plan["rough_count"] == 2 and plan["prompt_pack"]["approved_by"] == "radiann"
    assert plan["subjects"][0]["shape"].endswith("真球") and plan["extra"] == "構図: 斜め前からのアングル"
    assert tools.dry_run(["--from-pack=missing.yaml"])["status"] == "error"


def test_connector_input_fills_from_the_pack():
    try:
        from src.mcp_server.server import GenerateCharacterInput
    except ImportError:                                # mcp を入れていない環境では、入力モデルを読めない
        return
    params = GenerateCharacterInput(pack=PACK)
    assert params.badge == "57" and params.mode == 4 and params.rough_count == 2
    assert params.extra == "構図: 斜め前からのアングル" and params.scene.startswith("図書館")
    for bad in ({"badge": "25"}, {"mode": 0}, {"object": "ソファ"}, {"quick": True}, {"name": "イズナ"},
                {"composition": "scene"}, {"images": [{"object_key": "trial.png", "role": "composition",
                                                       "provenance": "own_work"}]}):
        try:
            GenerateCharacterInput(pack=PACK, **bad)
        except ValueError:
            continue
        raise AssertionError(f"pack と重なる指定を受け付けた: {bad}")
    try:
        GenerateCharacterInput(pack="/srv/secret.yaml")      # MCP ではサーバーのファイルを読まない
    except ValueError:
        pass
    else:
        raise AssertionError("MCP の pack でファイルのパスを受け付けた")
    try:
        GenerateCharacterInput(mode=4)
    except ValueError as err:
        assert "badge" in str(err)
    else:
        raise AssertionError("対象を省略した入力が通った")


def test_published_tool_schema_accepts_pack_or_existing_selector():
    try:
        from src.mcp_server.server import mcp
        from jsonschema import Draft202012Validator
    except ImportError:
        return
    tool = next(tool for tool in asyncio.run(mcp.list_tools()) if tool.name == "shapechange_generate_character")
    schema = Draft202012Validator(tool.inputSchema)
    assert schema.is_valid({"params": {"pack": PACK, "dry_run": True}})
    assert schema.is_valid({"params": {"badge": "57", "mode": 0}})
    assert schema.is_valid({"params": {"name": "イズナ", "object": "ソファ"}})
    assert not schema.is_valid({"params": {"mode": 4}})
    assert not schema.is_valid({"params": {"pack": PACK, "badge": "57"}})


if __name__ == "__main__":
    from _runner import run_module_tests

    run_module_tests(globals())
