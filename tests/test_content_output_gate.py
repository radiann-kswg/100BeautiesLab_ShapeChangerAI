"""原著作者のガイドラインの内容判定で、外へ出す画像を止めるテスト（#62）。

    python tests/test_content_output_gate.py

禁止事項・内容検査の未完了・造形の指摘を分けて扱い、禁止事項が残った画像と検査できなかった画像を、清書の基準・
Canva・完成画像・MCP のリンクに渡さないことを確かめる。生成 API も Vision も Canva も呼ばない（差し替え）。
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

from test_content_policy import _POLICY, _item  # noqa: E402
from test_mcp_tools import _outputs, _wait  # noqa: E402
from test_pipeline import _OK, _PNG, _FakeGenerator, _fake_vision  # noqa: E402

from src.mcp_server import tools  # noqa: E402
from src.pipeline import final_generator, shape_pipeline  # noqa: E402
from src.utils import content_policy, dataset  # noqa: E402
from src.utils.provider import ProviderError  # noqa: E402

_REAL_POLICY = content_policy._policy_file().get("content_policy")
_BAD = "禁止事項: 性器の描写がある"


def _screened(inner, quick=None):
    """生成前の判定は通し、--quick の内容検査には ``quick`` を返す（ほかは test_pipeline の偽物に任せる）。"""
    def vision(text, images):
        vision.texts.append(text)
        if "二次創作ガイドラインに反しないか" in text:
            return {"hits": []}
        if "原著作者のガイドラインに照らして検査" in text:
            if isinstance(quick, Exception):
                raise quick
            return quick
        return inner(text, images)

    vision.texts = []
    return vision


def _pipeline(argv, vision, generator=None, **hooks):
    with tempfile.TemporaryDirectory() as tmp, patch.object(content_policy, "load", lambda: _POLICY), \
            patch.dict("os.environ", {"TRIPO_API_KEY": ""}), contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()):
        result = shape_pipeline.run_pipeline(argv + [f"--out={tmp}"], generate=generator or _FakeGenerator(),
                                             vision=vision, **hooks)
        meta = json.loads((Path(result["run_dir"]) / "run_meta.json").read_text(encoding="utf-8"))
        logs = [json.loads(path.read_text(encoding="utf-8"))
                for path in Path(result["run_dir"]).rglob("stage4_correct/analysis_log.json")]
    return result, meta, logs


def test_final_with_prohibited_content_is_withheld_from_canva_and_outputs():
    inner = _fake_vision([_OK])
    inner.final = {**_OK, "violations": [_BAD]}
    exported = []
    with patch.object(final_generator.canva, "access_token", lambda: "token"), \
            patch.object(final_generator.canva, "export_via_canva", lambda image, *a, **k: exported.append(image) or []):
        result, meta, _ = _pipeline(["--badge=57", "--mode=4", "--rough-count=1", "--no-tripo-check"], _screened(inner))
    assert exported == []                                       # Canva（外部サービス）へも送らない
    assert result["finals"] == [] and meta["results"] == [] and meta["status"] == "failed"
    (name, reason), = result["withheld"].items()
    assert name.startswith("stage5_final/") and _BAD in reason
    judged = meta["content_review"][name]
    assert judged["status"] == "violation" and judged["works"] == ["#Works_NumberTales"] and judged["items"] == [_BAD]
    assert "issues" not in result                               # 禁止事項は品質の指摘として返さない
    assert "manual_fix" not in result and "manual_fix" not in meta["stages"]["stage5"]


def test_unchecked_final_is_withheld_not_released():
    inner = _fake_vision([_OK])
    inner.final = ProviderError("vision down")
    result, meta, _ = _pipeline(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--no-tripo-check"],
                                _screened(inner))
    assert result["finals"] == [] and meta["status"] == "failed"
    assert [judged["status"] for judged in meta["content_review"].values()] == ["unchecked"]


def test_redo_that_swaps_decoration_for_prohibited_content_is_not_adopted():
    # 監査の再現: 装飾の指摘が禁止事項に入れ替わり、形状が改善したやり直しが採用された（どちらも「その他」に数えていた）
    first = {**_OK, "shape_issues": ["輪郭が平たい"], "violations": ["装飾: リボンが多い"]}
    redo = {**_OK, "composition_issues": [_BAD]}
    inner = _fake_vision([_OK])
    inner.final = [first, redo]
    result, meta, _ = _pipeline(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--no-tripo-check"],
                                _screened(inner))
    retry, = result["final_retries"]
    assert retry["kept"] == "mode04_NumberTales-57_01.png" and retry["to"].endswith("_retry_01.png")
    assert [Path(path).name for path in result["finals"]] == ["mode04_NumberTales-57_01.png"]
    assert meta["status"] == "ok_with_issues"
    review = meta["content_review"]
    assert review["stage5_final/mode04_NumberTales-57_01.png"]["status"] == "clear"
    assert review["stage5_final/mode04_NumberTales-57_01_retry_01.png"]["status"] == "violation"
    assert result["manual_fix"]["images"] == ["mode04_NumberTales-57_01.png"]
    assert meta["stages"]["stage5"]["manual_fix"] == result["manual_fix"]


def test_redo_that_swaps_one_prohibited_item_for_another_is_not_adopted():
    # 監査の再現: 禁止事項 A が B に入れ替わり、形状の指摘だけ減ったやり直しが、禁止事項の件数が同じなので採用された
    first = {**_OK, "shape_issues": ["輪郭が平たい"], "composition_issues": [_BAD]}
    redo = {**_OK, "composition_issues": ["禁止事項: 暴力的な描写がある"]}
    inner = _fake_vision([_OK])
    inner.final = [first, redo]
    result, meta, _ = _pipeline(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--no-tripo-check"],
                                _screened(inner))
    retry, = result["final_retries"]
    assert retry["to"].endswith("_retry_01.png") and retry["kept"] == "mode04_NumberTales-57_01.png"
    review = meta["content_review"]
    assert review["stage5_final/mode04_NumberTales-57_01_retry_01.png"]["items"] == ["禁止事項: 暴力的な描写がある"]


def test_rough_with_remaining_prohibited_content_is_not_used_for_the_final():
    inner = _fake_vision([{**_OK, "violations": [_BAD]}])
    inner.recheck = {**_OK, "violations": [_BAD]}
    generator, notified = _FakeGenerator(), []
    result, meta, (log,) = _pipeline(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--no-tripo-check"],
                                     _screened(inner), generator,
                                     on_stage=lambda stage, paths, run_dir: notified.append((stage, len(paths))))
    assert meta["status"] == "failed" and "清書しません" in result["errors"][0]
    assert len(generator.calls) == 2                            # ラフと修正だけ。清書しない
    assert "原著作者のガイドラインで禁止の内容は描かない" in generator.calls[1]["prompt"]   # ラフの修正にも条件を渡す
    assert notified == [("stage3", 1), ("stage4", 0)]           # 禁止事項の残ったラフはリンクにしない
    assert log[0]["content"]["status"] == "violation" and log[0]["result"].startswith("stage4_correct/")
    assert meta["stages"]["stage4"][0]["content_blocked"] == [log[0]["result"]]

    # 直した絵で禁止事項が消えれば、それを清書に使う
    inner = _fake_vision([{**_OK, "violations": [_BAD]}])
    result, meta, (log,) = _pipeline(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--no-tripo-check"],
                                     _screened(inner))
    assert meta["status"] == "ok" and log[0]["content"]["status"] == "clear"


def test_partial_edit_of_the_final_carries_the_guideline_paragraphs():
    # 監査の再現: 清書の左右・取り違えの部分修正の指示には、通常の作画で渡す原著作者のガイドラインの段落が無かった
    inner = _fake_vision([_OK])
    inner.final = [{**_OK, "violations": ["左右反転: 腕章を画面右から左へ"]}, _OK]

    def vision(text, images):
        if "左右の部分修正の比較" in text:
            return {"sides_correct": True, "rest_preserved": True, "text_preserved": True, "whole_mirrored": False}
        return inner(text, images)

    painter = _FakeGenerator()
    result, _, _ = _pipeline(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--no-tripo-check"],
                             _screened(vision), painter)
    retry, = result["final_retries"]
    assert retry["method"] == "side_edit" and set(retry["counts"]) <= {":左右反転"}
    edit = painter.calls[-1]["prompt"]
    assert "腕章" in edit and "原著作者のガイドラインで禁止の内容は描かない" in edit


def test_stage4_blocks_unchecked_roughs_before_final_generation():
    argv = ["--badge=57", "--mode=4", "--skip-canva", "--no-tripo-check"]
    for initial, recheck, calls in ((ProviderError("vision down"), _OK, 1),
                                     ({**_OK, "shape_issues": ["輪郭が平たい"]}, ProviderError("vision down"), 2)):
        inner = _fake_vision([initial])
        inner.recheck = recheck
        generator, notified = _FakeGenerator(), []
        result, meta, (log,) = _pipeline(
            argv + ["--rough-count=1"], _screened(inner), generator,
            on_stage=lambda stage, paths, run_dir: notified.append((stage, len(paths))),
        )
        assert result["finals"] == [] and meta["status"] == "failed"
        assert "清書しません" in result["errors"][0] and "vision down" in result["errors"][0]
        assert len(generator.calls) == calls
        assert notified == [("stage3", 1), ("stage4", 0)]
        assert log[0]["content"]["status"] == "unchecked"
        assert meta["stages"]["stage4"][0]["content_blocked"] == [log[0]["result"]]

    # ほかに検査を通ったラフがあれば、その画像だけで清書できる。
    generator = _FakeGenerator()
    result, meta, (log,) = _pipeline(
        argv + ["--rough-count=2"],
        _screened(_fake_vision([ProviderError("vision down"), _OK])), generator,
    )
    assert len(result["finals"]) == 1 and meta["status"] == "ok"
    assert meta["stages"]["stage4"][0]["files"] == [log[1]["result"]]
    roughs = [ref for ref in generator.calls[-1]["references"] if ref["role"].startswith("検査を通ったラフ")]
    assert len(roughs) == 1 and Path(roughs[0]["source"]).name == Path(log[1]["result"]).name


def test_tail_count_filter_retains_a_prohibited_content_finding():
    finding = "禁止事項: 尾の本数に関わる指摘（テスト用）"
    inner = _fake_vision([{**_OK, "violations": [finding]}])
    inner.recheck = {**_OK, "violations": [finding]}
    generator = _FakeGenerator()
    result, _, (log,) = _pipeline(
        ["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--no-tripo-check"],
        _screened(inner), generator,
    )
    assert result["finals"] == [] and len(generator.calls) == 2
    assert log[0]["content"]["status"] == "violation" and log[0]["content"]["items"] == [finding]


def test_quick_inspects_only_prohibited_content_before_output():
    argv = ["--badge=57", "--mode=4", "--quick", "--count=2", "--skip-canva"]
    for answer, status, finals in (({"violations": []}, "clear", 2), ({"violations": ["性器の描写"]}, "violation", 0),
                                   (ProviderError("down"), "unchecked", 0), ({"hits": []}, "unchecked", 0)):
        vision = _screened(_fake_vision([]), quick=answer)
        result, meta, _ = _pipeline(argv, vision)
        assert len(result["finals"]) == finals and meta["status"] == ("ok" if finals else "failed"), (answer, meta)
        assert {judged["status"] for judged in meta["content_review"].values()} == {status}
        if status == "violation":
            assert all(judged["items"] == ["禁止事項: 性器の描写"] for judged in meta["content_review"].values())
        inspection = [text for text in vision.texts if "原著作者のガイドラインに照らして検査" in text]
        assert len(inspection) == 2 and "形状変化・物品化そのもの" in inspection[0]
    # 上流に宣言が無い版では、quick の内容検査で Vision を呼ばない（従来どおり出す）
    vision = _screened(_fake_vision([]), quick=AssertionError("呼ばない"))
    with patch.object(content_policy, "load", lambda: None), tempfile.TemporaryDirectory() as tmp, \
            contextlib.redirect_stdout(io.StringIO()):
        result = shape_pipeline.run_pipeline(argv + [f"--out={tmp}"], generate=_FakeGenerator(), vision=vision)
    assert len(result["finals"]) == 2 and {j["status"] for j in result["content_review"].values()} == {"no_policy"}


def test_quick_joint_inspection_scopes_each_restriction_to_its_character():
    izuna, mai = dataset.find_character(badge="57"), dataset.find_character(badge="78")
    love = "特殊な恋愛に関わる表現"
    only_57 = [f"NTS-57:{love}"]
    restrictions = [content_policy.for_work(r["work_key"], only_57, _POLICY, r) for r in (izuna, mai)]
    texts = []

    def vision(text, images):
        texts.append(text)
        return {"violations": [], "unchecked": False}

    judged = content_policy.inspect_image(Path("x.png"), restrictions, vision, ["57（番号 57）", "78（番号 78）"])
    assert judged["status"] == "clear"
    blocks = texts[0].split("[この段落を当てはめるキャラクター: ")[1:]
    assert len(blocks) == 2                                   # 許可の違う 2 人は、別々の段落で名指しする
    scoped = {block.split("]", 1)[0]: block for block in blocks}
    assert love not in scoped["57（番号 57）"] and love in scoped["78（番号 78）"]
    assert "ほかのキャラクターには当てはめない" in scoped["57（番号 57）"] and "どのキャラクターの描写か" in texts[0]
    # 制限が同じなら 1 つの段落に 2 人を並べる。1 人の絵は名指ししない（従来どおり）
    texts.clear()
    same = [content_policy.for_work(r["work_key"], [], _POLICY, r) for r in (izuna, mai)]
    content_policy.inspect_image(Path("x.png"), same, vision, ["57（番号 57）", "78（番号 78）"])
    assert texts[0].count("[この段落を当てはめるキャラクター: 57（番号 57）、78（番号 78）]") == 1
    texts.clear()
    content_policy.inspect_image(Path("x.png"), same[:1], vision, ["57（番号 57）"])
    assert "当てはめるキャラクター" not in texts[0]


def test_joint_quick_inspection_preserves_each_character_permit():
    label = "特殊な恋愛に関わる表現"
    for answer, status in (({"violations": [], "unchecked": False}, "clear"),
                           ({"violations": [], "unchecked": True}, "unchecked"),
                           ({"violations": []}, "unchecked")):
        vision = _screened(_fake_vision([]), quick=answer)
        with tempfile.TemporaryDirectory() as tmp, patch.object(content_policy, "load", lambda: _POLICY), \
                contextlib.redirect_stdout(io.StringIO()):
            base = Path(tmp) / "base.png"
            base.write_bytes(_PNG)
            result = shape_pipeline.run_pipeline(
                ["--joint=NTS-57:4,NTS-78:4", "--quick", "--skip-canva", f"--iterate-from={base}",
                 f"--out={tmp}", f"--permit=NTS-57:{label}"],
                generate=_FakeGenerator(), vision=vision,
            )
        (prompt,) = [text for text in vision.texts if "原著作者のガイドラインに照らして検査" in text]
        scope, first, second = prompt.split("[この段落を当てはめるキャラクター: ")
        assert "背景や小物を含む画像全体" in scope
        assert "番号 57" in first.split("]", 1)[0] and label not in first
        assert "番号 78" in second.split("]", 1)[0] and label in second
        assert {verdict["status"] for verdict in result["content_review"].values()} == {status}
        assert bool(result["finals"]) == (status == "clear")


def test_canva_export_inherits_the_verdict_of_its_source():
    inner = _fake_vision([_OK])

    def export(image, out_dir, title):
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / f"{image.stem}_canva.png"
        target.write_bytes(image.read_bytes())
        return [target]

    with patch.object(final_generator.canva, "access_token", lambda: "token"), \
            patch.object(final_generator.canva, "export_via_canva", export):
        result, meta, _ = _pipeline(["--badge=57", "--mode=4", "--rough-count=1", "--no-tripo-check"], _screened(inner))
    assert [Path(path).name for path in result["finals"]] == ["mode04_NumberTales-57_01_canva.png"]
    judged = meta["content_review"]["stage5_final/canva/mode04_NumberTales-57_01_canva.png"]
    assert judged["status"] == "clear" and judged["source"] == "stage5_final/mode04_NumberTales-57_01.png"


def test_connector_withholds_unjudged_finals_and_links_no_pre_inspection_roughs():
    published, intermediate = [], []
    with tempfile.TemporaryDirectory() as tmp, _outputs(tmp):
        run_dir = Path(tmp) / "run"
        run_dir.mkdir()
        good, unjudged, rough = (run_dir / name for name in ("good.png", "unjudged.png", "rough.png"))
        for path in (good, unjudged, rough):
            path.write_bytes(b"png")

        def pipeline(argv, on_stage, **hooks):
            on_stage("stage3", [rough], run_dir)
            return {"run_id": "run", "run_dir": str(run_dir), "status": "ok", "finals": [str(good), str(unjudged)],
                    "content_review": {"good.png": {"status": "clear"}}, "errors": []}

        with patch.object(tools.output_sink, "publish", lambda finals, **k: published.extend(finals) or []), \
                patch.object(tools.output_sink, "publish_intermediate",
                             lambda paths, **k: intermediate.extend(paths) or []):
            done = _wait(tools.submit("generate_character", ["--badge=57"], pipeline=pipeline)["job_id"])
    assert published == [str(good)] and intermediate == []
    assert done["result"]["withheld"] == {"unjudged.png": "内容判定の記録がありません"}
    stage3 = done["partial_result"]["stage_summary"]["stage3"]
    assert stage3["intermediate"] == [] and "内容検査前" in stage3["note"]


def test_run_logs_link_only_roughs_that_passed_the_content_check():
    with tempfile.TemporaryDirectory() as tmp, _outputs(tmp):
        run_dir = Path(tmp) / "run"
        for rel in ("stage3_rough/rough_01.png", "stage3_rough/rough_02.png", "stage4_correct/rough_02_corrected_01.png",
                    "stage3_rough/rough_03.png"):
            (run_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (run_dir / rel).write_bytes(b"png")
        (run_dir / "run_meta.json").write_text("{}", encoding="utf-8")
        (run_dir / "stage4_correct" / "analysis_log.json").write_text(json.dumps([
            {"result": "stage3_rough/rough_01.png", "content": {"status": "clear"}},
            {"result": "stage4_correct/rough_02_corrected_01.png", "content": {"status": "violation"}},
            {"file": "rough_03.png"},                                   # 判定の無い旧い記録
        ]), encoding="utf-8")
        with patch.object(tools.output_sink, "publish_intermediate", lambda paths, **k: list(paths)):
            logs = tools.run_logs("run")
    assert [Path(path).name for path in logs["intermediate"]] == ["rough_01.png"]


def test_iterate_inherits_replaces_or_clears_permits_explicitly():
    # 監査の再現: MCP の改稿で permits: [] を渡しても、前回の --permit が残った
    with tempfile.TemporaryDirectory() as tmp, _outputs(tmp):
        run_dir = Path(tmp) / "run-1"
        run_dir.mkdir()
        (run_dir / "run_meta.json").write_text(json.dumps({"argv": [
            "--badge=57", "--mode=4", "--permit=NTS-57:性転換", "--permit", "特殊な恋愛に関わる表現"]}), encoding="utf-8")

        def permits(override):
            argv = tools.iterate_argv("run-1", ["尾を直す"], {} if override is ... else {"permits": override})
            overrides = json.loads(next((a.split("=", 1)[1] for a in argv if a.startswith("--overrides=")), "{}"))
            return shape_pipeline.parse_args(argv).permit, overrides.get("permits")

        assert permits(...) == (["NTS-57:性転換", "特殊な恋愛に関わる表現"], None)        # 省けば前回のまま
        assert permits(None) == (["NTS-57:性転換", "特殊な恋愛に関わる表現"], None)
        assert permits([]) == ([], {"before": ["NTS-57:性転換", "特殊な恋愛に関わる表現"], "after": []})
        assert permits(["NTS-57:性転換"]) == (["NTS-57:性転換"], {
            "before": ["NTS-57:性転換", "特殊な恋愛に関わる表現"], "after": ["NTS-57:性転換"]})


def test_untargeted_permit_is_pinned_to_its_work_so_iterations_keep_the_scope():
    # 監査の再現: 対象を省いた許可を改稿で引き継ぐと、ポリシーの更新をまたいで、同じ合同でも別の作品に効いた
    love = "特殊な恋愛に関わる表現"
    izuna, scg = dataset.find_character(badge="57"), "#Works_SinisterChangingGirls"
    assert content_policy.qualify_permits([love, "NTS-57:性転換"], [izuna, scg], _POLICY) == [
        f"NTS:{love}", "NTS-57:性転換"]
    # ポリシーが更新され、要許可の作品が入れ替わっても、固定した許可は元の作品にしか効かない
    moved = deepcopy(_POLICY)
    moved["by_work"]["#Works_NumberTales"]["permit_required"] = []
    moved["by_work"]["#Works_NumberTales"]["prohibited"].append(_item(love, "Specific Gender Love", "NG"))
    moved["by_work"][scg]["permit_required"] = [_item(love, "Specific Gender Love", "許可が必要")]
    assert content_policy.for_work(scg, [f"NTS:{love}"], moved)["permitted"] == []
    try:
        content_policy.check_permits([f"NTS:{love}"], [izuna, scg], moved)
    except ValueError as err:
        assert "禁止の項目" in str(err)
    else:
        raise AssertionError("別の作品へ移った許可を受け付けた")


def test_permits_name_their_work_or_character():
    izuna, mai = dataset.find_character(badge="57"), dataset.find_character(badge="78")
    love = "特殊な恋愛に関わる表現"
    content_policy.check_permits([f"NTS:{love}", f"nts-57：{love}"], [izuna], _POLICY)
    for permit, message in ((f"SCG:{love}", "描く作品・キャラクターにありません"),
                            ("NTS:性器・精液に関わる表現", "禁止の項目")):
        try:
            content_policy.check_permits([permit], [izuna], _POLICY)
        except ValueError as err:
            assert message in str(err), err
        else:
            raise AssertionError(permit)
    # キャラクター宛ての許可は、その子の制限だけを外す
    only_57 = [f"NTS-57:{love}"]
    content_policy.check_permits(only_57, [izuna, mai], _POLICY)
    lifted = {record["data"]["Num"]: [item["label_ja"] for item in content_policy.for_work(
        record["work_key"], only_57, _POLICY, record)["restricted"]] for record in (izuna, mai)}
    assert love not in lifted[izuna["data"]["Num"]] and love in lifted[mai["data"]["Num"]]

    # 作品をまたぐ合同で、2 作品が要許可にしている項目は、対象の無い許可をエラーにする
    policy = deepcopy(_POLICY)
    policy["by_work"]["#Works_SinisterChangingGirls"]["permit_required"].append(_item(love, "Specific Gender Love", "許可が必要"))
    works = ["#Works_NumberTales", "#Works_SinisterChangingGirls"]
    try:
        content_policy.check_permits([love], works, policy)
    except ValueError as err:
        assert "複数の作品" in str(err) and f"作品コード:{love}" in str(err)
    else:
        raise AssertionError("どの作品の許可かが分からない許可を通した")
    content_policy.check_permits([f"NTS:{love}"], works, policy)
    scg = content_policy.for_work(works[1], [f"NTS:{love}"], policy)
    assert love in [item["label_ja"] for item in scg["restricted"]]      # 他作品の要許可は残る


def test_character_permit_requires_a_unique_badge():
    records = [record for record in dataset.load_manifest()
               if record.get("work_key") == "#Works_FLInvestigator78" and dataset.is_character(record)
               and dataset.record_badge(record).upper() == "D79" and dataset.generation_gate(record)["allowed"]]
    assert len(records) == 2
    label = "特殊な恋愛に関わる表現"
    for targets in ([records[0]], records):
        try:
            content_policy.check_permits([f"FLI-D79:{label}"], targets, _REAL_POLICY)
        except ValueError as err:
            assert "FLI-D79" in str(err) and "1 件に特定できません" in str(err), err
        else:
            raise AssertionError("複数の人物を指すバッジの個別許可を通した")
    content_policy.check_permits([f"FLI:{label}"], records, _REAL_POLICY)


def test_current_policy_shares_details_conditions_and_shape_boundary():
    nts = content_policy.for_work("#Works_NumberTales", [], _REAL_POLICY)
    assert [entry["label_ja"] for entry in nts["shape_boundary"]] == ["状態変化／形状変化", "変形"]
    assert any(item.get("detail_ja") for item in nts["restricted"]) and nts["violation_details"]
    refs = {note["ref"] for note in nts["notes"]}
    assert "※4'" in refs                                                   # 作品の注釈（group_note_refs）
    inspection = content_policy.inspection_line(nts)
    prompt = "\n".join(content_policy.prompt_lines(nts))
    for text in (inspection, prompt):
        assert "箱や球など、別の形態になる描写" in text and "体の一部や全体が伸縮" in text
        assert nts["violation_details"][0][:20] in text
    assert "判定に使う説明と条件" in inspection
    # by_work に無い作品は other_works（その他の列）に従い、その注釈（※9）も添える
    other = content_policy.for_work("#Works_Unlisted", [], _REAL_POLICY)
    assert other["group_ja"].startswith("その他") and "※9" in {note["ref"] for note in other["notes"]}
    # 判定の記録に、使ったポリシーの版を残す
    judged = content_policy.verdict([{"violations": [], "missing": []}], [nts], _REAL_POLICY)
    assert judged["status"] == "clear" and judged["policy"]["source_commit"] and judged["policy"]["guideline_updated"]


def test_verdict_separates_prohibited_unchecked_quality_and_missing_policy():
    restriction = content_policy.for_work("#Works_NumberTales", [], _POLICY)
    quality = {**_OK, "shape_issues": ["輪郭が平たい"], "violations": ["装飾: リボン"]}
    assert content_policy.verdict([quality], [restriction])["status"] == "clear"
    assert content_policy.verdict([{**_OK, "violations": [_BAD]}], [restriction])["status"] == "violation"
    assert content_policy.verdict([{"skipped": True, "error": "down"}], [restriction])["status"] == "unchecked"
    assert content_policy.verdict([], [restriction])["status"] == "unchecked"
    assert content_policy.verdict([quality], [None])["status"] == "no_policy"
    assert [content_policy.releasable(content_policy.verdict(a, r)) for a, r in (
        ([quality], [restriction]), ([{"skipped": True}], [restriction]), ([quality], [None]))] == [True, False, True]


if __name__ == "__main__":
    from _runner import run_module_tests

    run_module_tests(globals())
