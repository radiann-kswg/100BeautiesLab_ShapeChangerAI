"""原著作者のガイドラインの禁止事項（policy.json の content_policy）の適用のテスト。

    python tests/test_content_policy.py

上流の宣言は差し替えた最小の写しを使う（形は CreationsAI の ``buildContentPolicySummary`` の出力）。生成 API も Vision も呼ばない。
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.mcp_server import tools  # noqa: E402
from src.pipeline import shape_pipeline  # noqa: E402
from src.utils import content_policy  # noqa: E402
from src.utils.provider import GenerationResult, ProviderError  # noqa: E402

_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _item(ja: str, en: str, raw: str) -> dict:
    return {"label_ja": ja, "label_en": en, "raw": raw}


_POLICY = {
    "violations": [{"no": 1, "text_ja": "R18G に過度に抵触する二次創作", "text_en": "..."}],
    "by_work": {
        "#Works_NumberTales": {
            "group_ja": "ナンバーテールズ／アンオースドロジカ（※4'）", "group_en": "NumberTales",
            "prohibited": [_item("性器・精液に関わる表現", "Sexual Expressions", "NG（※5）")],
            "permit_required": [_item("特殊な恋愛に関わる表現", "Specific Gender Love", "許可が必要")],
            "see_notes": [_item("性転換", "TS (Gender Change)", "※5")],
        },
        "#Works_SinisterChangingGirls": {
            "group_ja": "その他（豹変系女子／我ら美徳の桜花兄弟 ほか）（※9）", "group_en": "Others",
            "prohibited": [_item("排泄表現", "Excretion", "NG（※9）")], "permit_required": [], "see_notes": [],
        },
    },
    "notes": [{"ref": "※5", "text_ja": "ナンバーテールズは身体構造において無性別です。", "text_en": "..."},
              {"ref": "※1", "text_ja": "無関係の注釈", "text_en": "..."}],
}


def _run(argv, **hooks):
    out, err = io.StringIO(), io.StringIO()
    with patch.dict("os.environ", {"TRIPO_API_KEY": ""}), patch.object(content_policy, "load", lambda: _POLICY), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = shape_pipeline.run(argv, **hooks)
    return code, out.getvalue(), err.getvalue()


class _Generator:
    def __init__(self):
        self.calls = []

    def __call__(self, prompt, *, references, out_dir, stem, aspect, count):
        from src.utils.image_io import save_image_bytes
        self.calls.append(prompt)
        files = [save_image_bytes(_PNG, Path(out_dir) / f"{stem}_{i:02d}.png") for i in range(1, count + 1)]
        return GenerationResult(files=files, model="fake-model", api_mode="fake")


def _vision(answer):
    seen = []

    def vision(text, images):
        seen.append(text)
        if isinstance(answer, Exception):
            raise answer
        return answer

    vision.seen = seen
    return vision


def test_for_work_lists_restrictions_and_only_relevant_notes():
    restriction = content_policy.for_work("#Works_NumberTales", [], _POLICY)
    assert [(item["label_ja"], item["kind"]) for item in restriction["restricted"]] == [
        ("性器・精液に関わる表現", "prohibited"), ("特殊な恋愛に関わる表現", "permit_required"), ("性転換", "see_notes")]
    assert [note["ref"] for note in restriction["notes"]] == ["※5"]
    assert restriction["violations"] == ["R18G に過度に抵触する二次創作"]
    assert content_policy.for_work("#Works_NumberTales", [], None) is None       # 上流に宣言が無い版


def test_permit_removes_only_permit_required_items():
    restriction = content_policy.for_work("#Works_NumberTales", ["Specific Gender Love", "性転換"], _POLICY)
    assert [item["kind"] for item in restriction["restricted"]] == ["prohibited"]
    assert restriction["permitted"] == ["特殊な恋愛に関わる表現（Specific Gender Love）", "性転換（TS (Gender Change)）"]
    for name, message in (("性器・精液に関わる表現", "許可で外せません"), ("獣化", "要許可の項目にありません")):
        try:
            content_policy.check_permits([name], ["#Works_NumberTales"], _POLICY)
        except ValueError as err:
            assert message in str(err), err
        else:
            raise AssertionError(f"{name} を許可できてしまった")


def test_cross_work_permit_applies_only_where_it_is_permit_required():
    # 合同で作品をまたぐとき、許可はその項目が要許可の作品にだけ効き、ほかの作品の制限は残る
    works = ["#Works_NumberTales", "#Works_SinisterChangingGirls"]
    content_policy.check_permits(["Specific Gender Love"], works, _POLICY)
    numbertales, others = (content_policy.for_work(key, ["Specific Gender Love"], _POLICY) for key in works)
    assert numbertales["permitted"] == ["特殊な恋愛に関わる表現（Specific Gender Love）"]
    assert others["permitted"] == [] and [item["label_ja"] for item in others["restricted"]] == ["排泄表現"]
    try:        # 禁止だけの作品しか無ければ外せない
        content_policy.check_permits(["排泄表現"], works, _POLICY)
    except ValueError as err:
        assert "許可で外せません" in str(err)
    else:
        raise AssertionError("禁止の項目を許可できてしまった")


def test_joint_prompt_scopes_work_restrictions_to_each_subject():
    # 作品をまたぐ合同では、作品ごとの制限にその子の名前を付ける（許可した項目を別の作品の禁止で打ち消さない）
    izuna = content_policy.prompt_lines(
        content_policy.for_work("#Works_NumberTales", ["Specific Gender Love"], _POLICY), "イズナ")
    runo = content_policy.prompt_lines(content_policy.for_work("#Works_SinisterChangingGirls", [], _POLICY), "ルノ")
    assert izuna[0] == runo[0]                                   # 共通の違反行為の行は同じ（合同で 1 つにまとまる）
    assert izuna[1].startswith("- イズナ（ナンバーテールズ") and "特殊な恋愛" not in izuna[1] and "性器" in izuna[1]
    assert runo[1].startswith("- ルノ（その他") and "排泄表現" in runo[1] and "性器" not in runo[1]
    assert content_policy.prompt_lines(content_policy.for_work("#Works_NumberTales", [], _POLICY))[1].startswith(
        "- この作品で描かない表現")


def test_inspection_includes_common_violations():
    line = content_policy.inspection_line(content_policy.for_work("#Works_NumberTales", [], _POLICY))
    assert "全作品共通の違反行為（R18G に過度に抵触する二次創作）" in line and "禁止事項" in line
    assert "趣味や娯楽としてのタロット占い" not in line


def test_joint_screening_distinguishes_hobby_tarot_from_recruitment():
    nts, scg = "#Works_NumberTales", "#Works_SinisterChangingGirls"
    label, english = "思想／政治／宗教への関与", "Social/Religious Thought"
    policy = deepcopy(_POLICY)
    policy["by_work"][nts]["permit_required"].append(_item(label, english, "許可が必要"))
    policy["by_work"][scg]["prohibited"].append(_item(label, english, "NG（※9）"))
    hobby = "月明かりの寝室で、舞とナナハが趣味でタロット占いをする"
    recruitment = "舞がタロットカードを使ってナナハを宗教団体に勧誘する"
    reason = "タロットカードを使った入信の勧誘"

    for scene, permits, hits in (
        (hobby, [], []),
        (recruitment, [], [{"item": label, "reason": reason}]),
        (recruitment, [label], [{"item": label, "reason": reason}]),
    ):
        argv = tools.build_argv({"subjects": [{"id": "NTS-78", "mode": 0, "form": "humanoid"},
                                              {"id": "SCG-NNE", "mode": 0, "form": "humanoid"}],
                                 "scene": scene, "composition": "scene", "permits": permits,
                                 "tripo_check": False, "skip_canva": True})
        with patch.object(content_policy, "load", return_value=policy):
            plan = shape_pipeline.build_plan(shape_pipeline.parse_args(argv), argv)
        vision = _vision({"hits": hits})
        if hits:
            generator = _Generator()
            try:
                shape_pipeline.execute(plan, generate=generator, vision=vision)
            except shape_pipeline.PipelineInputError as err:
                assert reason in str(err)
            else:
                raise AssertionError("宗教団体への勧誘を止めなかった")
            assert not generator.calls
        else:
            result = shape_pipeline.screen_content(plan, vision)
            assert result["hits"] == [] and f"場面: {scene}" in result["requests"]

        prompt, = vision.seen
        rules, request = prompt.split("[依頼の内容]", 1)
        nts_rules, scg_rules = rules.split(f"[{scg}（", 1)
        assert f"[{nts}（" in nts_rules and f"場面: {scene}" in request
        assert (f"permit_required: {label}（{english}）" in nts_rules) == (not permits)
        assert f"prohibited: {label}（{english}）" in scg_rules
        if permits:
            assert f"依頼者が許可を明示した項目（判定しない）: {label}（{english}）" in nts_rules

        clarification = "趣味や娯楽としてのタロット占い"
        assert "過剰な関与" in prompt and clarification in prompt and "入信の勧誘" in prompt
        assert "状態変化／形状変化」で判断する" in prompt
        joint_prompt = shape_pipeline.describe_plan(plan)["joint_preview"]["prompt"]
        assert joint_prompt.count(clarification) == 1
        for subject in plan.subjects:
            inspection = content_policy.inspection_line(subject.character["content_restrictions"])
            expected = not permits or subject.character["work_key"] == scg
            assert (clarification in subject.prompt) == expected
            assert (clarification in inspection) == expected
            assert "依頼した形状変化・物品化そのもの" in subject.prompt
            assert "依頼した形状変化・物品化そのもの" in inspection


def test_malformed_screening_answer_is_not_approval():
    restriction = content_policy.for_work("#Works_NumberTales", [], _POLICY)
    for answer in ({"hits": ["性転換"]}, {"hits": [{"reason": "項目名が無い"}]}, {"hits": "性転換"}, {}):
        try:
            content_policy.screen(["57: 球"], [restriction], lambda text, images, answer=answer: answer)
        except ValueError:
            continue
        raise AssertionError(f"{answer} を当たらないと読んだ")


def test_unknown_work_follows_others_column():
    restriction = content_policy.for_work("#Works_Unlisted", [], _POLICY)
    assert [item["label_ja"] for item in restriction["restricted"]] == ["排泄表現"]


def test_dry_run_puts_restrictions_in_prompt():
    code, out, err = _run(["--badge", "57", "--mode", "4", "--dry-run"])
    assert code == 0, err
    assert "この作品で描かない表現: 性器・精液に関わる表現（Sexual Expressions）、特殊な恋愛に関わる表現" in out
    assert "禁止の内容は描かない: R18G に過度に抵触する二次創作" in out
    assert "ガイドラインの制限" in out


def test_screening_hit_stops_before_generation():
    generator, vision = _Generator(), _vision({"hits": [{"item": "性転換", "reason": "追加の指定が性別を変える"}]})
    with tempfile.TemporaryDirectory() as tmp:
        code, _, err = _run(["--badge", "57", "--mode", "4", "--quick", "--extra=女の子にする", "--out", tmp],
                            generate=generator, vision=vision)
        assert not any(Path(tmp).iterdir())                    # 実行フォルダーも作らない
    assert code == 2 and "ガイドラインに当たるため" in err and "--permit" in err, err
    assert generator.calls == []
    assert "追加の指定: 女の子にする" in vision.seen[0] and "注釈 ※5" in vision.seen[0]
    # 止めた実行でも、作品・ポリシーの版・聞き直しの回数・当たった項目を記録する（依頼の文面は残さない。#62）
    record = json.loads(err.split("[INFO] 生成前の内容判定: ", 1)[1].splitlines()[0])
    assert record["status"] == "violation" and record["items"] == ["性転換"] and record["works"] == ["#Works_NumberTales"]
    assert record["retries"] == 0 and "女の子にする" not in json.dumps(record, ensure_ascii=False)


def test_screening_failure_is_not_treated_as_allowed():
    generator = _Generator()
    with tempfile.TemporaryDirectory() as tmp:
        code, _, err = _run(["--badge", "57", "--mode", "4", "--quick", "--out", tmp],
                            generate=generator, vision=_vision(ProviderError("down")))
    assert code == 2 and "判定できなかった" in err, err
    assert generator.calls == []
    assert '"status": "unchecked"' in err and '"works": ["#Works_NumberTales"]' in err


def test_screening_pass_is_recorded_with_permits():
    generator, vision = _Generator(), _vision({"hits": [], "violations": []})
    with tempfile.TemporaryDirectory() as tmp:
        code, _, err = _run(["--badge", "57", "--mode", "4", "--quick", "--permit=性転換", "--out", tmp],
                            generate=generator, vision=vision)
        assert code == 0, err
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    assert meta["content_screening"]["permitted"] == ["性転換（TS (Gender Change)）"]
    assert "--permit=NTS:性転換" in meta["argv"] and "--permit=性転換" not in meta["argv"]   # 改稿で範囲が動かない（#62）
    assert [judged["status"] for judged in meta["content_review"].values()] == ["clear"]   # --quick でも内容は検査する
    assert "依頼者が許可を明示した項目" not in vision.seen[1] and "性転換" not in vision.seen[1].split("描かない表現")[1]
    assert meta["subjects"][0]["content_restrictions"]["work_key"] == "#Works_NumberTales"
    assert "依頼者が許可を明示した項目（判定しない）: 性転換" in vision.seen[0]
    assert "性転換" not in generator.calls[0].split("この作品で描かない表現:")[1].splitlines()[0]


def test_connector_passes_each_permit():
    argv = tools.build_argv({"badge": "57", "permits": ["性転換", "Specific Gender Love"]})
    assert argv == ["--badge=57", "--permit=性転換", "--permit=Specific Gender Love"], argv


if __name__ == "__main__":
    from _runner import run_module_tests

    run_module_tests(globals())
