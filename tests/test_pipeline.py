"""パイプライン全体（プロンプト・参照の制限・記録）の回帰テスト。

    python tests/test_pipeline.py
    python -m pytest tests/

生成 API も Vision も呼ばず、差し替えた関数で 5 段階の流れと記録の残り方を確認する。
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.pipeline import correction_generator, design_reference, prompt_builder, shape_pipeline  # noqa: E402
from src.utils import dataset  # noqa: E402
from src.shape.vrc_source import shapechange_root  # noqa: E402
from src.utils.provider import GenerationResult, ProviderError  # noqa: E402
from src.utils import content_policy  # noqa: E402

# ガイドラインの禁止事項（生成前の判定など）は tests/test_content_policy.py で確かめる。ここでは上流に宣言が無い版として流す
content_policy.load = lambda: None

_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def _run(argv, **hooks):
    out, err = io.StringIO(), io.StringIO()
    with patch.dict("os.environ", {"TRIPO_API_KEY": ""}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = shape_pipeline.run(argv, **hooks)
        except SystemExit as exit_:  # argparse の使い方エラー
            code = exit_.code
    return code, out.getvalue(), err.getvalue()


def test_dry_run_prints_prompt_and_writes_nothing():
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--dry-run"])
        assert code == 0 and not list(Path(tmp).iterdir())
    for expected in ("57(イズナ)", "Mode 04 真球", "7 tails in total", "Arabic numeral '57'",
                     "参照1:", "変形前: 身長 152 cm", "約 106.4 cm", "本人の右側", "背面"):
        assert expected in out, expected


def test_inspection_describes_body_relative_sides_only_when_specified():
    character = {"appearance_details": ["armband on character's Right shoulder"], "tails": [], "palette": [],
                 "immutable_constraints": []}
    inspection = "\n".join(correction_generator._identity_lines(character))
    assert "本人の右側" in inspection and "体を画面の右へ向け" not in inspection
    assert "体を画面の右へ向け" not in "\n".join(prompt_builder._keep_block(character))
    character["appearance_details"] = ["bright armband"]
    assert "本人の右側" not in "\n".join(correction_generator._identity_lines(character))


def test_scorpion_tail_and_halo_are_promoted_as_priority_features():
    character = {
        # 判定は TailsUnit 由来の節数と #Element_Halo の行（_HALO_NOTE 付き）だけで行う。語句では拾わない
        "appearance_details": [
            "Tail / Motif: three scorpion-type segmented tails gathered as if braided together",
            "Back / Halo: halo featuring heart shapes, a three-color motif, and six bands; "
            + dataset._HALO_NOTE,
            "Back / Motif: a halo-like glowing ring",
            "[別状態 beasted だけの特徴。今回の絵には描かない] Back / Halo: dark ring; " + dataset._HALO_NOTE,
        ],
        "tails": ["Scorpion-type segmented tail: 3 tails in total, 3 segments per tail (Braided)"],
        "palette": [],
        "immutable_constraints": [],
    }
    keep = "\n".join(prompt_builder._keep_block(character))
    assert "優先して残す尾の意匠: Scorpion-type segmented tail: 3 tails in total, 3 segments" in keep
    assert "優先して残す後背装飾" in keep and "heart shapes" in keep
    assert "glowing ring" not in keep.split("優先して残す後背装飾")[1].split("\n")[0]

    identity = "\n".join(correction_generator._identity_lines(character))
    assert "重点特徴（尾）: Scorpion-type segmented tail" in identity
    assert "重点特徴（後背装飾）" in identity and "heart shapes" in identity
    # 生成側と検査側は同じ行を重点にする
    assert dataset.priority_features(character)[1] == [character["appearance_details"][1]]


def test_corefolder_prompt_uses_corefolder_references_and_no_humanoid_outfit():
    # 2026-11-25 の 42・58 は、コアフォルダから変形させても箱が人型の服を着た（設定画と衣装の色に引っ張られた）
    _, out, _ = _run(["--badge", "58", "--form", "corefolder", "--mode", "0", "--dry-run"])
    refs = [line for line in out.splitlines() if line.startswith("[INFO]") and "参照" in line]
    assert "corefolder/58/" in refs[0] and "/concept/" in refs[-1] and "コアフォルダの姿だけを見る" in refs[-1]
    assert "服を着ておらず" in out and "襟・衣装の前面" not in out and "靴底" not in out
    assert "#85E6EA" not in out and "stature" not in out       # 人型の服の色と背丈は渡さない
    _, cylinder, _ = _run(["--badge", "58", "--form", "corefolder", "--mode", "6", "--dry-run"])
    assert "上端の円い面だけに置き" in cylinder and "正面に顔" not in cylinder   # 顔の位置は形状の記述に任せる
    _, humanoid, _ = _run(["--badge", "58", "--form", "humanoid", "--mode", "0", "--dry-run"])
    assert "#85E6EA" in humanoid and "襟・衣装の前面" in humanoid


def test_named_state_uses_its_own_reference_and_observes_only_that_state():
    # 巳刻カミツの獣化は、AIHints の forms.beasted.reference_images にしか描かれていない（以前は参照画像 0 枚）
    _, out, _ = _run(["--badge", "SAR-EZ6", "--state", "beasted", "--mode", "4", "--dry-run"])
    refs = [line for line in out.splitlines() if line.startswith("[INFO]") and "参照" in line]
    assert refs and "状態 beasted の姿" in refs[0] and refs[0].endswith("art_imgSAR-EZ6-B.png")
    assert "描くのは状態 beasted の姿" in out and "この状態に無い手足" in out
    assert "通常の状態・通常衣装の姿を写している" not in out   # 状態を選んだのに参照画像を「通常の姿」と書かない
    _, normal, _ = _run(["--badge", "SAR-EZ6", "--mode", "4", "--dry-run"])     # 代表画像が無いので AIHints の共通の枠を使う
    assert [line for line in normal.splitlines() if "参照1:" in line][0].endswith("art_imgSAR-EZ6-A.png")
    seen: list[str] = []

    def vision(prompt, images):
        seen.append(prompt)
        return {"observations": ["白い髪"], "unknowns": [], "conflicts": []}

    record = dataset.find_character(badge="SCG-E")          # 六花ルノ。設定画に豹変前と豹変後が並ぶ
    with tempfile.TemporaryDirectory() as tmp:
        design_reference.observe_design(dataset.summarize_character(record),
                                        dataset.collect_reference_images(record, None), Path(tmp), vision=vision)
    assert "観察するのは状態 beforeChange の姿" in seen[0] and "afterChanged" in seen[0]


def test_named_state_drops_references_drawn_only_for_another_state():
    # #33: 獣化を選ぶと、共通の枠（common.main）にある通常絵 A も参照と観察に渡っていた
    kamitsu = dataset.find_character(badge="SAR-EZ6")
    for state, name in (("normal", "art_imgSAR-EZ6-A.png"), ("beasted", "art_imgSAR-EZ6-B.png")):
        refs = dataset.collect_reference_images(kamitsu, None, state=state)
        assert [ref["path"].name for ref in refs] == [name], (state, refs)
        observed: list[str] = []

        def vision(prompt, images):
            observed.extend(Path(path).name for _, path in images)
            return {"observations": ["白い髪"], "unknowns": [], "conflicts": []}

        with tempfile.TemporaryDirectory() as tmp:
            design_reference.observe_design(dataset.summarize_character(kamitsu, state=state), refs, Path(tmp),
                                            vision=vision)
        assert observed == [name], (state, observed)
    # 状態の印（form）が無い画像は、共通の設定画として残す
    shared = {**kamitsu, "images": {"new_year": [
        {**entry, "form": None} if entry["path"].endswith("EZ6-A.png") else entry
        for entry in kamitsu["images"]["new_year"]]}}
    assert [ref["path"].name for ref in dataset.collect_reference_images(shared, None, state="beasted")] == [
        "art_imgSAR-EZ6-B.png", "art_imgSAR-EZ6-A.png"]


def test_layouts_and_midway_change_the_composition():
    _, single, _ = _run(["--badge", "57", "--mode", "0", "--dry-run"])
    _, sequence, _ = _run(["--badge", "57", "--mode", "0", "--layout", "sequence", "--dry-run"])
    _, sheet, _ = _run(["--badge", "57", "--mode", "0", "--layout", "five-view", "--dry-run"])
    _, midway, _ = _run(["--badge", "57", "--mode", "0", "--amount", "0.5", "--dry-run"])
    assert "変形前」「途中" in sequence and "変形前」「途中" not in single
    assert "五方向図" in sheet and "五方向図" not in single
    assert "変形量 約 50%" in midway and "まだ完成形にはしない" in midway
    code, _, err = _run(["--badge", "57", "--mode", "0", "--amount", "0.5", "--layout", "sequence", "--dry-run"])
    assert code == 2 and "--amount" in err          # argparse の使い方エラー


def test_prompts_limit_duplicate_markings_per_view_and_allow_requested_props():
    keep = "\n".join(prompt_builder._keep_block({"immutable_constraints": []}))
    assert "対象は各姿・各方向図の1体の内部に限る" in keep
    assert "within each individual figure in each state or view" in keep
    assert "each drawn once" not in keep

    closing = "\n".join("\n".join(block) for block in
                        prompt_builder._closing_blocks(None, "", "", "赤いりんごを持つ", None, []))
    assert "赤いりんごを持つ" in closing
    assert "unless requested in the scene or additional instructions" in closing


def test_duplicate_inspection_is_scoped_to_each_figure_or_view_and_includes_all_details():
    inspection = correction_generator._inspection_prompt(
        {"name_ja": "test", "appearance_details": [], "tails": [], "palette": []},
        {"kind": "mode", "name_ja": "test shape", "silhouette_ja": "shape", "face_ja": "face",
         "surface_ja": "surface", "dimensions": {"width": 1.0, "height": 1.0, "depth": 1.0},
         "limbs": {"arms": None, "legs": None}, "appendages": "none"},
        "five-view", 1.0, {}, False)
    assert "1 方向図の内部だけで判定する" in inspection
    assert "別方向図に同じ記号が描かれている場合は重複にしない" in inspection

    details = [f"detail-{index}" for index in range(10)]
    seen = []

    def vision(prompt, images):
        seen.append(prompt)
        return {"mixed": []}

    result = correction_generator.inspect_joint_mixing(
        Path("joint.png"), [{"name_ja": "test", "appearance_details": details}], vision)
    assert result == {"mixed": [], "skipped": False}
    assert all(detail in seen[0] for detail in details)
    failed = correction_generator.inspect_joint_mixing(
        Path("joint.png"), [{"name_ja": "test", "appearance_details": details}],
        lambda *_: (_ for _ in ()).throw(ProviderError("vision down")))
    assert failed == {"mixed": [], "skipped": True, "error": "vision down"}


def test_refused_character_stops_before_generation():
    called = []
    code, _, err = _run(["--name", "四春", "--mode", "4"], generate=lambda *a, **k: called.append(1))
    assert code == 2 and not called and "許可されていません" in err


def test_extra_references_are_limited_to_reviewed_locations():
    from PIL import Image

    shader_file = next(shapechange_root().rglob("*.hlsl"))  # 検証用の画像は退避済み。置き場所だけで拒否する
    for bad in (str(shader_file), str(_ROOT / "README.md")):
        code, _, err = _run(["--badge", "57", "--mode", "4", "--ref", bad, "--dry-run"])
        assert code == 2 and "--ref" in err, bad
    # references/ の中は受け付ける（リポジトリを汚さないよう、置き場を一時フォルダーへ差し替える）
    original = shape_pipeline.references_dir
    with tempfile.TemporaryDirectory() as tmp:
        shape_pipeline.references_dir = lambda: Path(tmp)
        try:
            own = Path(tmp) / "own-sketch.png"
            Image.new("RGB", (4, 4)).save(own)
            code, out, _ = _run(["--badge", "57", "--mode", "4", "--no-refs", "--ref", str(own), "--dry-run"])
            assert code == 0 and "手元の追加資料" in out
            # 読めない画像は「参照N」と添付がずれるので、生成前に止める
            own.write_bytes(b"broken")
            code, _, err = _run(["--badge", "57", "--mode", "4", "--no-refs", "--ref", str(own), "--dry-run"])
            assert code == 2 and "画像を読めません" in err
        finally:
            shape_pipeline.references_dir = original


def test_quick_run_leaves_three_logs_and_images():
    def fake(prompt, *, references, out_dir, stem, aspect, count):
        assert aspect == "3:2" and count == 2 and len(references) >= 1
        from src.utils.image_io import save_image_bytes
        files = [save_image_bytes(_JPEG, out_dir / f"{stem}_{i:02d}.png") for i in (1, 2)]
        return GenerationResult(files=files, model="fake-model", api_mode="fake")

    with tempfile.TemporaryDirectory() as tmp:
        code, _, _ = _run(["--badge", "57", "--mode", "8", "--layout", "sequence", "--count", "2", "--quick",
                           "--out", tmp, "--revisions", "顔を大きく; 尾を 7 本に", "--retry-of", "prev-run"],
                          generate=fake)
        assert code == 0
        (run_dir,) = Path(tmp).iterdir()
        assert "_openai_mode08_NumberTales-57" in run_dir.name
        names = sorted(p.name for p in run_dir.iterdir())
        # JPEG 実体は拡張子を .jpg に直して保存する
        assert names == ["mode08_NumberTales-57_01.jpg", "mode08_NumberTales-57_02.jpg",
                         "notes.md", "prompt.txt", "run_meta.json"]
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        assert meta["status"] == "ok" and meta["model"] == "fake-model" and meta["service"] == "openai"
        (subject,) = meta["subjects"]
        assert subject["character"]["identity"] == "57" and subject["ai_training_gate"]["allowed"] is True
        assert subject["shape"]["mode"] == 8 and meta["revisions"] == ["顔を大きく", "尾を 7 本に"]
        assert meta["sources"]["shapechange"]["commit"] and meta["sources"]["creations_ai"]["commit"]
        assert all(ref["path"].startswith("data/") for ref in subject["reference_images"])
        assert meta["argv"][:4] == ["--badge", "57", "--mode", "8"]          # 改稿で同じ指定を再現するために残す
        assert "顔を大きく" in (run_dir / "prompt.txt").read_text(encoding="utf-8")
        notes = (run_dir / "notes.md").read_text(encoding="utf-8")
        assert "再生成元: prev-run" in notes and "再試行で見直す点" in notes


def test_failed_generation_keeps_prompt_and_reason():
    def failing(*args, **kwargs):
        raise ProviderError("quota exceeded")

    with tempfile.TemporaryDirectory() as tmp:
        code, _, err = _run(["--badge", "57", "--mode", "4", "--quick", "--out", tmp], generate=failing)
        assert code == 1 and "quota exceeded" in err
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        assert meta["status"] == "failed" and meta["errors"] == ["quota exceeded"]
        assert (run_dir / "prompt.txt").stat().st_size > 0 and (run_dir / "notes.md").is_file()


# ── 5 段階 ────────────────────────────────────────────────────────────


class _FakeGenerator:
    """呼び出しを記録し、指定の枚数だけ PNG を書く。``fail_on`` を含むプロンプトでは失敗する。"""

    def __init__(self, fail_on: str = ""):
        self.calls: list[dict] = []
        self.fail_on = fail_on

    def __call__(self, prompt, *, references, out_dir, stem, aspect, count):
        self.calls.append({"prompt": prompt, "references": references, "stem": stem, "count": count})
        if self.fail_on and self.fail_on in prompt:
            raise ProviderError("generation failed")
        from src.utils.image_io import save_image_bytes
        files = [save_image_bytes(_PNG, Path(out_dir) / f"{stem}_{i:02d}.png") for i in range(1, count + 1)]
        return GenerationResult(files=files, model="fake-model", api_mode="fake")


def _is_count(images) -> bool:
    """VisionReview の数え上げ（beauty_review.measure）の呼び出しか。計測文は版ごとに変わるので、画像のラベルで見分ける。"""
    return [label for label, _ in images] == ["数える対象の画像"]


def _fake_vision(inspections, observation=None):
    """Stage 2 の観察と、Stage 4 の検査（ラフの順に ``inspections`` を返す）を演じる。"""
    queue = list(inspections)
    seen: list[dict] = []

    def vision(text, images):
        if "清書の参照に使うラフの候補" in text:      # 清書の前の作風の採点。検査の順番とは別に数える
            vision.style.append([label for label, _ in images])
            count = sum(label.startswith("候補") for label, _ in images)
            return {"candidates": [{"index": i, "score": vision.style_score, "differences": []} for i in range(1, count + 1)]}
        seen.append({"text": text, "labels": [label for label, _ in images]})
        if any(mark in Path(images[0][1]).name for mark in ("_corrected_", "_regen_")):   # 直したラフの再検査
            if _is_count(images):
                return dict(_COUNTED)
            outcome = vision.recheck.pop(0) if isinstance(vision.recheck, list) else vision.recheck
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        if "観察してください" in text:
            if isinstance(observation, Exception):
                raise observation
            return observation or {"observations": ["尾は 7 本に見える"], "unknowns": ["背面の模様"], "conflicts": []}
        if '"members"' in text:
            return {**_COUNTED, "figure_count": 2, "members": [
                {"position": "画面左", "visible_number": "25", "tail_tips": [{"position": "左下"}]},
                {"position": "画面右", "visible_number": "52", "tail_tips": []},
            ]}
        if _is_count(images):      # 設定を知らせない計数。判定の直後に、同じラフについて呼ばれる
            measured = vision.measurements.pop(0) if vision.measurements else dict(_COUNTED)
            if isinstance(measured, Exception):
                raise measured
            return measured
        if '"mixed"' in text:                      # 合同の完成画像の、識別記号の取り違えの検査
            mix = vision.mixing.pop(0) if isinstance(vision.mixing, list) else vision.mixing
            if isinstance(mix, Exception):
                raise mix
            return mix
        # ラフを使い切ったあとは、1 体の完成画像の検査（並びを渡すと、清書・やり直しの順に返す）
        outcome = queue.pop(0) if queue else (vision.final.pop(0) if isinstance(vision.final, list) else vision.final)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    vision.seen = seen
    vision.style, vision.style_score = [], 4
    vision.measurements = [{"tail_tips": [{}] * 7, "figure_count": 1, "numbers": []}] * len(queue)
    vision.mixing = {"mixed": []}
    vision.recheck = {"shape_issues": [], "violations": [], "missing": [], "composition_issues": []}
    vision.final = {"shape_issues": [], "violations": [], "missing": [], "composition_issues": []}
    return vision


_OK = {"shape_issues": [], "violations": [], "missing": [], "composition_issues": [], "overall_ok": True}
_COUNTED = {"tail_tips": [{}] * 7, "figure_count": 1, "numbers": []}   # 57 の設定どおりに数えた答え
_LIGHT = {**_OK, "missing": ["髪飾り: 設定ではポニーテールの根元に緑の髪留めがあるが無い"], "composition_issues": ["左端が見切れている"]}
_SEVERE = {**_OK, "shape_issues": ["輪郭が球でなく人型のまま", "腕が外に出ている", "脚が外に出ている"],
           "violations": ["蛇足: 羽", "文字: ラベル"]}


def test_five_stages_inspect_fix_and_finalize():
    generator, vision, notified = _FakeGenerator(), _fake_vision([_LIGHT, _OK, _SEVERE]), []
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp], generate=generator, vision=vision,
                            on_stage=lambda stage, paths, run_dir: notified.append((stage, len(paths))))
        assert code == 0, out
        (run_dir,) = Path(tmp).iterdir()
        files = sorted(p.relative_to(run_dir).as_posix() for p in run_dir.rglob("*") if p.is_file())
        assert files == [
            "notes.md", "prompt.txt", "run_meta.json",
            "stage2_reference/observation.json",
            "stage3_rough/rough_01.png", "stage3_rough/rough_02.png", "stage3_rough/rough_03.png",
            "stage4_correct/analysis_log.json", "stage4_correct/inspection_prompt.txt",
            "stage4_correct/rough_01_corrected_01.png", "stage4_correct/rough_03_regen_01.png",
            "stage5_final/mode04_NumberTales-57_01.png",
        ], files
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        log = json.loads((run_dir / "stage4_correct" / "analysis_log.json").read_text(encoding="utf-8"))
        prompt = (run_dir / "prompt.txt").read_text(encoding="utf-8")
    assert notified == [("stage3", 3), ("stage4", 3)]
    assert meta["status"] == "ok" and meta["pipeline"] == "five-stage"
    assert meta["results"] == [{"file": "stage5_final/mode04_NumberTales-57_01.png", "status": "ok"}]
    assert meta["stages"]["stage4"][0]["actions"] == ["corrected", "passed", "regenerated"]
    assert [entry["action"] for entry in log] == ["corrected", "passed", "regenerated"]
    # 観察は補助としてプロンプトに入り、以降のステージへ渡る
    assert "[公式設定画の観察（補助）]" in prompt and "尾は 7 本に見える" in prompt
    rough_call, fix_call, regen_call, synth_call = generator.calls
    assert rough_call["count"] == 3 and "尾は 7 本に見える" in rough_call["prompt"]
    # 軽い指摘はそのラフを起点に直し、重い指摘（形状 + 違反が 3 件以上）は作り直す
    assert fix_call["references"][0]["role"] == "修正対象のラフ" and "緑の髪留めがあるが無い" in fix_call["prompt"]
    assert all(ref["official"] for ref in regen_call["references"]) and "蛇足: 羽" in regen_call["prompt"]
    # 清書の参照は、問題の無かったラフが先頭
    assert [Path(ref["path"]).name for ref in synth_call["references"][:2]] == ["rough_02.png", "rough_01_corrected_01.png"]
    # 検査には形状の指定と公式画像を渡している
    inspection = next(call for call in vision.seen if "検査係" in call["text"])
    assert "全身が一つの真球になる" in inspection["text"] and inspection["labels"][0] == "検査対象のラフ"
    # 検査の文にキャラクター名を書かない（名前があると gpt-4o が「特定のキャラクターの識別」として断る。#25 の 6）
    assert "イズナ" not in inspection["text"] and "依頼者のオリジナルキャラクター" in inspection["text"]
    assert any("Canva" in note for note in meta["stages"]["stage5"]["notes"])   # 連携が無ければ省いたと記録する


def test_roughs_whose_inspection_was_refused_are_ranked_after_checked_ones():
    # 2026-11-26 の 120940 で、gpt-4o が数えるのを断ったラフが「指摘なし」で清書の基準になった。
    # 検査そのものを断られたラフも同じ（measurements が無いので、以前は確かめた絵と同じ先頭に並んだ）
    for case in ("inspection", "count"):
        generator = _FakeGenerator()
        if case == "inspection":
            vision = _fake_vision([ProviderError("I'm sorry, I can't assist"), _LIGHT, _OK])
        else:
            vision = _fake_vision([_OK, _LIGHT, _OK])
            vision.measurements = [ProviderError("refused"), dict(_COUNTED), dict(_COUNTED), dict(_COUNTED)]
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"],
                                generate=generator, vision=vision)
        rough_call, fix_call, synth_call = generator.calls
        assert code == 0 and fix_call["stem"] == "rough_02_corrected", (case, out)
        # 確かめて指摘の無いラフ → 修正したラフ の順。断られたラフ 1 は清書の参照（上位 2 枚）に入らない
        assert [Path(ref["path"]).name for ref in synth_call["references"][:2]] == [
            "rough_03.png", "rough_02_corrected_01.png"], case


def test_partial_fix_gets_a_short_prompt_and_fixed_roughs_are_rechecked():
    # #25 の 2・3: 部分修正には元の作画指定の全文を付けず、公式画像は 2 枚まで。直した絵は再検査して、その結果で並べる
    generator, vision = _FakeGenerator(), _fake_vision([_LIGHT, _LIGHT, _OK])
    vision.recheck = [{**_OK, "missing": ["髪飾り: まだ無い"]}, dict(_OK)]       # ラフ 1 の修正は指摘が残り、ラフ 2 は直った
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=generator, vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        log = json.loads((run_dir / "stage4_correct" / "analysis_log.json").read_text(encoding="utf-8"))
    assert code == 0, out
    _, fix_call, _, synth_call = generator.calls
    assert fix_call["prompt"].startswith("[修正の依頼 — 最小修正]") and "緑の髪留めがあるが無い" in fix_call["prompt"]
    assert "全身が一つの真球になる" in fix_call["prompt"] and "- 参照1: 修正対象のラフ" in fix_call["prompt"]
    assert "[表現の約束]" not in fix_call["prompt"] and "[構図]" not in fix_call["prompt"]
    assert sum(ref["official"] for ref in fix_call["references"]) == 2
    assert [entry["recheck"]["missing"] for entry in log[:2]] == [["髪飾り: まだ無い"], []] and "recheck" not in log[2]
    # 確かめて指摘の無いラフ 3 → 直ったラフ 2 の修正。指摘の残ったラフ 1 の修正は後ろ
    assert [Path(ref["path"]).name for ref in synth_call["references"][:2]] == ["rough_03.png", "rough_02_corrected_01.png"]


def test_partial_fix_keeps_a_midway_transformation():
    # --amount < 1 の部分修正に完成形の輪郭だけを書くと、編集が変形を完了させる（PR #26 のレビュー）
    generator = _FakeGenerator()
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--amount", "0.5", "--out", tmp, "--skip-canva"],
                            generate=generator, vision=_fake_vision([_LIGHT, _OK, _OK]))
    fix_call = next(call for call in generator.calls if call["stem"] == "rough_01_corrected")
    assert code == 0, out
    assert "変形の途中（変形量 約 50%）" in fix_call["prompt"] and "まだ完成形にはしない" in fix_call["prompt"]
    assert "全身が一つの真球になる" not in fix_call["prompt"]


def test_tail_counts_are_taken_out_whatever_the_wording_and_the_joint_target_survives_a_scene():
    # PR #26 のレビュー: 尾の本数は言い回しや欄が違っても指摘に残さない。配置の指摘は残す
    found = {"shape_issues": ["尾が片側に重なっている"], "violations": ["尾: 4本しかない"],
             "missing": ["尻尾が4本しかなく、設定は7本", "尾: 配置が指定と違う（右上の 1 本が無い）", "尾: 本数が少ない"],
             "composition_issues": []}
    found["violations"] += ["尾の先端が1本だけ橙色。公式は銀色", "尾の先端が1本だけオレンジ。公式は白"]   # 色の違反は残す
    found["missing"].append("尾が8本ある（設定は7本）")
    assert correction_generator._pop_tail_counts(found) == [
        "尾: 4本しかない", "尻尾が4本しかなく、設定は7本", "尾: 本数が少ない", "尾が8本ある（設定は7本）"]
    assert found["violations"] == ["尾の先端が1本だけ橙色。公式は銀色", "尾の先端が1本だけオレンジ。公式は白"]
    assert found["missing"] == ["尾: 配置が指定と違う（右上の 1 本が無い）"]
    assert found["shape_issues"] == ["尾が片側に重なっている"]
    # 合同の 1 体ずつの検査は、場面に溶け込む構図でも、誰を検査するかを書く
    from src.shape import cues
    from src.shape.objects import build_object_spec
    character = {"name_ja": "A", "appearance_details": [], "tails": [], "palette": [], "tail_count": 0}
    vision = _fake_vision([])
    vision.final = dict(_OK)
    for composition in ("showcase", "scene"):
        spec = cues.apply(build_object_spec("ソファ"), composition, ["face"])
        correction_generator.inspect_joint_member(Path("x.png"), character=character, spec=spec, design={},
                                                  references=[], others=["B"], vision=vision)
        assert "検査するのは A の 1 体だけ" in vision.seen[-1]["text"] and "B も描かれている" in vision.seen[-1]["text"]


def test_a_run_still_draws_when_every_inspection_fails():
    # GeneratorsAI PR #47 では、OpenAI のキーが無いか全部断られると、清書の候補が 0 枚になって絵が出なくなる。
    # ShapeChangerAI は、確かめられなかったラフを外さずに後ろへ並べるので、絵は出て「未確認」が残る
    generator, asked = _FakeGenerator(), []

    def vision(text, images):
        asked.append(text)
        raise ProviderError("OPENAI_API_KEY が未設定です")

    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=generator,
                            vision=vision, confirm=lambda warning: True)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        assert (run_dir / meta["results"][0]["file"]).is_file()
        # 自動修正の上限を使い切って指摘が残った清書は、API へ再投入せず手作業の修正用に退避する（#88）
        manual = json.loads((run_dir / "manual_fix" / "issues.json").read_text(encoding="utf-8"))
        assert [entry["image"] for entry in manual] == meta["stages"]["stage5"]["manual_fix"]["images"]
        assert all((run_dir / "manual_fix" / entry["image"]).is_file() for entry in manual)
    assert code == 0 and meta["status"] == "ok_with_issues", out
    (issues,) = meta["issues"].values()
    assert issues[0].startswith("未確認:")
    # 閉じた目は、瞳の欠落に数えさせない（GeneratorsAI 2a82897 と同じ）
    inspections = [text for text in asked if "検査係" in text]
    assert inspections and all(correction_generator._CLOSED_EYES_RULE in text for text in inspections)


def test_default_provider_is_openai_and_never_reaches_gemini():
    from src.gemini import generate as gemini
    from src.openai import generate as openai

    args = shape_pipeline.build_parser().parse_args(["--badge", "57", "--mode", "4"])
    assert args.provider == "openai"
    calls = []

    def refuse(prompt, **kwargs):
        calls.append(kwargs["stem"])
        raise ProviderError("GPT Image down")

    def forbidden(*args, **kwargs):
        raise AssertionError("既定の実行が Gemini を呼んだ")

    with patch.object(openai, "generate_images", refuse), patch.object(gemini, "generate_images", forbidden), \
            tempfile.TemporaryDirectory() as tmp:
        final, rough, model = shape_pipeline._provider(args.provider)
        assert final is refuse and rough is refuse and model == openai.resolve_model()
        # GPT Image が失敗しても、Gemini へ回さずに失敗で終わる
        code, _, _ = _run(["--badge", "57", "--mode", "4", "--skip-canva", "--out", tmp], vision=_fake_vision([_OK]))
    assert code != 0 and calls


def test_mixed_provider_draws_roughs_with_gpt_image_and_finals_with_gemini():
    draw, fix = _FakeGenerator(), _FakeGenerator()
    original = shape_pipeline._provider
    shape_pipeline._provider = lambda name: (draw, fix, f"label-{name}")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = _run(["--badge", "57", "--mode", "4", "--provider", "mixed", "--skip-canva", "--out", tmp],
                                vision=_fake_vision([_LIGHT, _OK, _SEVERE]))
            (run_dir,) = Path(tmp).iterdir()
            meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    finally:
        shape_pipeline._provider = original
    assert code == 0, out
    assert run_dir.name.split("_")[2] == "mixed" and meta["service"] == "mixed"
    # ラフは 1 枚を清書と同じ Gemini、残りと作り直し・部分修正（Stage 3・4）は GPT Image、清書（Stage 5）は Gemini。
    # Gemini のラフを先に並べる。Stage 4 の出力名は、ラフの並びの番号で付く
    assert [call["stem"] for call in fix.calls] == ["rough", "rough_01_corrected", "rough_03_regen"]
    assert [(call["stem"], call["count"]) for call in draw.calls] == [("rough_main", 1), ("mode04_NumberTales-57", 1)]
    assert fix.calls[0]["count"] == 2


def test_mixed_roughs_continue_with_the_part_that_was_drawn():
    ok, failing = _FakeGenerator(), _FakeGenerator(fail_on="ラフ")
    with tempfile.TemporaryDirectory() as tmp:
        result = shape_pipeline._draw_roughs(failing, ok, "ラフ", count=3, references=[], out_dir=tmp, aspect="1:1")
        assert [path.name for path in result.files] == ["rough_01.png", "rough_02.png"]
        try:
            shape_pipeline._draw_roughs(failing, _FakeGenerator(fail_on="ラフ"), "ラフ", count=3, references=[],
                                        out_dir=tmp, aspect="1:1")
        except ProviderError as err:
            assert "ラフを描けませんでした" in str(err)
        else:
            raise AssertionError("両方が失敗したら止める")


def test_mixed_editor_falls_back_to_gemini_when_gpt_image_fails():
    failing, backup = _FakeGenerator(fail_on="直して"), _FakeGenerator()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
        result = shape_pipeline._with_fallback(failing, backup)(
            "直してください", references=[], out_dir=tmp, stem="fix", aspect="1:1", count=1)
    assert len(failing.calls) == 1 and len(backup.calls) == 1 and len(result.files) == 1
    assert "Gemini で直します" in out.getvalue()


def test_redo_that_could_not_be_counted_is_not_chosen_over_the_first_final():
    # 2026-11-25 の 57 の真球（手足なし）で、やり直しの清書は Vision が数えるのを断ったぶん指摘が少なく見え、選ばれた
    generator, vision = _FakeGenerator(), _fake_vision([_OK, _OK, _OK])
    doubled = [{"text": "57", "position": "腕章"}, {"text": "57", "position": "胸"}]     # 番号の重複で清書をやり直す
    vision.measurements = vision.measurements + [{"tail_tips": [{}] * 7, "figure_count": 1, "numbers": doubled},
                                                 ProviderError("refused")]
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=generator,
                            vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    (retry,) = meta["stages"]["stage5"]["retries"]
    assert code == 0 and len(generator.calls) == 3
    assert retry["to"] == "mode04_NumberTales-57_01_retry_01.png" and retry["kept"] == "mode04_NumberTales-57_01.png"
    assert meta["results"] == [{"file": "stage5_final/mode04_NumberTales-57_01.png", "status": "ok"}]


def test_incomplete_counts_are_treated_as_not_counted():
    # 数えた答えに項目が欠けていたり null だったりすると、尾の照合が黙って省かれ ok になっていた（PR #21 のレビュー）
    for broken in ({}, {"tail_tips": None, "figure_count": 1, "numbers": []},
                   {"tail_tips": [{}] * 7, "figure_count": True, "numbers": []}):
        vision = _fake_vision([_OK, _OK, _OK])
        vision.measurements = vision.measurements + [broken]
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"],
                              generate=_FakeGenerator(), vision=vision)
            (run_dir,) = Path(tmp).iterdir()
            meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        (issues,) = meta["issues"].values()
        assert code == 0 and meta["status"] == "ok_with_issues", broken
        assert issues[0].startswith("未確認:") and "項目が欠けている" in issues[0], broken


def test_incomplete_inspection_answers_are_treated_as_not_inspected():
    # 検査の答えの欠けた項目を空の指摘として読むと、検査していない完成画像が ok になった（PR #21 のレビュー）
    for broken in ({}, {"shape_issues": None, "violations": [], "missing": [], "composition_issues": []}):
        vision = _fake_vision([_OK, _OK, _OK])
        vision.final = broken
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"],
                              generate=_FakeGenerator(), vision=vision)
            (run_dir,) = Path(tmp).iterdir()
            meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        (found,) = meta["stages"]["stage5"]["inspection"].values()
        assert code == 0 and meta["status"] == "ok_with_issues" and found["skipped"] is True, broken
        assert "項目が欠けている" in found["error"], broken


def test_single_final_is_inspected_and_findings_are_recorded_without_redrawing():
    # 2026-11-21 の 58 のカードで、清書した完成画像に番号が 2 か所、靴が 4 つ描かれ、どこにも記録されなかった
    generator, vision = _FakeGenerator(), _fake_vision([_OK, _OK, _OK])
    vision.final = {"shape_issues": [], "violations": ["蛇足: 番号が 2 か所"], "missing": [],
                    "composition_issues": ["靴が 4 つ描かれている"]}
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=generator,
                            vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    # 指摘があっても完成画像は完成画像のまま。状態は ok と分ける（一覧で気付けるように。#14）
    assert code == 0 and meta["status"] == "ok_with_issues"
    assert meta["issues"] == {"mode04_NumberTales-57_01.png": ["蛇足: 番号が 2 か所", "靴が 4 つ描かれている"]}
    assert "完成画像に検査の指摘が残っています" in out
    (name,) = meta["stages"]["stage5"]["inspection"]
    found = meta["stages"]["stage5"]["inspection"][name]
    assert name == "mode04_NumberTales-57_01.png" and found["skipped"] is False
    assert found["violations"] == ["蛇足: 番号が 2 か所"] and found["composition_issues"] == ["靴が 4 つ描かれている"]
    assert "Stage 5: mode04_NumberTales-57_01.png の検査で指摘がありました" in out
    assert len(generator.calls) == 2                               # ラフと清書だけ。指摘を受けて描き直しはしない
    inspected = [call for call in vision.seen if "検査係" in call["text"]]
    assert len(inspected) == 4 and inspected[-1]["labels"][0] == "検査対象のラフ"
    assert "靴が 4 つ、脚が 2 組など" in inspected[-1]["text"]

    # 検査できなかったときは、検査していないと記録する（完成画像は残す）
    failing = _fake_vision([_OK, _OK, _OK])
    failing.final = ProviderError("vision down")
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=_FakeGenerator(),
                            vision=failing)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    (found,) = meta["stages"]["stage5"]["inspection"].values()
    assert code == 0 and found["skipped"] is True and found["error"] == "vision down"
    assert "を検査できませんでした" in out
    assert meta["status"] == "ok_with_issues" and found["missing"][0].startswith("未確認:")   # ok にはしない


def test_final_whose_tails_could_not_be_counted_is_not_reported_as_ok():
    # 2026-11-25 の 57 の真球で、Vision が尾を数えるのを断り、7 本に届かない完成画像が ok になった
    generator, vision = _FakeGenerator(), _fake_vision([_OK, _OK, _OK])
    vision.measurements = vision.measurements + [ProviderError("I'm sorry, I can't assist with that.")]
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=generator,
                            vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    (issues,) = meta["issues"].values()
    assert code == 0 and meta["status"] == "ok_with_issues"
    assert issues[0].startswith("未確認:") and "can't assist" in issues[0]
    assert len(generator.calls) == 2                       # 未確認は清書のやり直しのきっかけにしない


def test_final_with_a_shape_issue_is_redrawn_once_and_the_better_one_is_kept():
    # 2026-11-21 の 58 のカードで、同じ指定でも清書ごとに「体がカードになった絵」と「絵の描かれたカード」に分かれた
    bad = {"shape_issues": ["絵の描かれた板: カードに全身の絵が描かれている"], "violations": [], "missing": [],
           "composition_issues": []}
    good = {"shape_issues": [], "violations": [], "missing": [], "composition_issues": []}
    generator, vision = _FakeGenerator(), _fake_vision([_OK, _OK, _OK])
    vision.final = [bad, good]
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=generator,
                            vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        assert (run_dir / "stage5_final" / "mode04_NumberTales-57_01.png").is_file()      # 最初の清書も残す
    assert code == 0 and meta["status"] == "ok"
    assert meta["results"] == [{"file": "stage5_final/mode04_NumberTales-57_01_retry_01.png", "status": "ok"}]
    assert meta["stages"]["stage5"]["retries"] == [{
        "from": "mode04_NumberTales-57_01.png", "method": "redraw", "reason": bad["shape_issues"],
        "kept": "mode04_NumberTales-57_01_retry_01.png", "to": "mode04_NumberTales-57_01_retry_01.png",
        "counts": {}}]
    assert sorted(meta["stages"]["stage5"]["inspection"]) == ["mode04_NumberTales-57_01.png",
                                                              "mode04_NumberTales-57_01_retry_01.png"]
    retry_call = generator.calls[-1]
    assert len(generator.calls) == 3 and retry_call["prompt"].startswith("[清書のやり直し]")
    assert "- 絵の描かれた板: カードに全身の絵が描かれている" in retry_call["prompt"] and "[清書の依頼]" in retry_call["prompt"]
    # 単体の清書でも、部位が形のどの面にあるかを保たせる（333 の長箱で、耳が短辺へ移り、靴が箱から出た）
    assert "形のどの面にあるかを保ちます" in retry_call["prompt"]
    assert "やり直しの対象の指摘があったため清書をやり直しました" in out

    # やり直しても指摘が減らなければ、最初の清書を完成画像のままにする。やり直しは 1 回だけ
    generator, vision = _FakeGenerator(), _fake_vision([_OK, _OK, _OK])
    vision.final = [bad, bad]
    with tempfile.TemporaryDirectory() as tmp:
        _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=generator, vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    assert meta["results"] == [{"file": "stage5_final/mode04_NumberTales-57_01.png", "status": "ok"}]
    assert meta["stages"]["stage5"]["retries"][0]["kept"] == "mode04_NumberTales-57_01.png" and len(generator.calls) == 3

    # やり直し画像を検査できなければ、未検査の画像へ差し替えない
    generator, vision = _FakeGenerator(), _fake_vision([_OK, _OK, _OK])
    vision.final = [bad, ProviderError("vision down")]
    with tempfile.TemporaryDirectory() as tmp:
        _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=generator, vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    assert meta["results"] == [{"file": "stage5_final/mode04_NumberTales-57_01.png", "status": "ok"}]
    assert meta["stages"]["stage5"]["retries"][0]["kept"] == "mode04_NumberTales-57_01.png"
    assert meta["stages"]["stage5"]["inspection"]["mode04_NumberTales-57_01_retry_01.png"]["skipped"] is True
    assert len(generator.calls) == 3

    # 形状以外の指摘（蛇足など）だけなら、やり直さない。合同の清書も 1 回までやり直す
    plan = shape_pipeline.describe_plan(shape_pipeline.build_plan(shape_pipeline.parse_args(["--badge", "57", "--mode", "4"])))
    joint = shape_pipeline.describe_plan(shape_pipeline.build_plan(shape_pipeline.parse_args(["--joint", "85:0,73:3"])))
    assert plan["max_generated_images"] == 9 and joint["max_generated_images"] == 12


def test_requested_scene_objects_are_not_reported_as_additions():
    # 同じ実行で、場面に指定したトランプの山が「蛇足」として挙がった
    vision = _fake_vision([_OK])
    with tempfile.TemporaryDirectory() as tmp:
        _run(["--badge", "57", "--mode", "4", "--scene", "机の上のトランプの山", "--extra", "赤いリボンを添える",
              "--rough-count", "1", "--skip-canva", "--out", tmp], generate=_FakeGenerator(), vision=vision)
    inspection = next(call["text"] for call in vision.seen if "検査係" in call["text"])
    assert "[依頼された場面と追加の指定]\n- 机の上のトランプの山 / 赤いリボンを添える" in inspection
    assert "依頼どおりなので、蛇足として violations に入れない" in inspection
    plain = _fake_vision([_OK])
    with tempfile.TemporaryDirectory() as tmp:
        _run(["--badge", "57", "--mode", "4", "--rough-count", "1", "--skip-canva", "--out", tmp],
             generate=_FakeGenerator(), vision=plain)
    assert "[依頼された場面と追加の指定]" not in next(call["text"] for call in plain.seen if "検査係" in call["text"])


def test_counted_measurements_are_checked_against_the_settings_in_code():
    # 判定が「問題なし」でも、設定を知らせずに数えた体数が設定と違えば指摘になる。尾の本数は指摘にせず記録だけ（#25）
    vision = _fake_vision([_OK, _OK, _OK])
    vision.measurements = [{"tail_tips": [{}] * 5, "figure_count": 1, "numbers": []}, {"tail_tips": [{}] * 7, "figure_count": 2, "numbers": []},
                           {"tail_tips": [{}] * 7, "figure_count": 1, "numbers": []}]
    with tempfile.TemporaryDirectory() as tmp:
        _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=_FakeGenerator(), vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        log = json.loads((run_dir / "stage4_correct" / "analysis_log.json").read_text(encoding="utf-8"))
    assert [entry["action"] for entry in log] == ["passed", "corrected", "passed"]
    assert log[0]["missing"] == [] and "先端が見えているのは 5 本（" in log[0]["tail_counts"][0]
    assert any("2 体描かれている" in item for item in log[1]["composition_issues"])
    # 数える呼び出しには設定（本数）を渡さない
    blind = next(call for call in vision.seen if call["labels"] == ["数える対象の画像"])
    assert "7" not in blind["text"] and blind["labels"] == ["数える対象の画像"]


def test_observation_failure_needs_explicit_approval():
    failing = ProviderError("vision down")
    for answer, expected in ((None, "cancelled"), (False, "cancelled"), (True, "ok")):
        generator = _FakeGenerator()
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--rough-count", "1"],
                              generate=generator, vision=_fake_vision([_OK], observation=failing),
                              confirm=lambda warning: answer)
            (run_dir,) = Path(tmp).iterdir()
            meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
            state = json.loads((run_dir / "stage2_reference" / "observation.json").read_text(encoding="utf-8"))
        assert meta["status"] == expected, (answer, meta["status"])
        if expected == "cancelled":       # 無回答も拒否も、生成を 1 回も呼ばずに止まる
            assert code == 1 and not generator.calls and state["status"] == "cancelled"
        else:
            assert code == 0 and state["status"] == "fallback_approved" and meta["stages"]["stage2"][0]["fallback"]


def test_one_sided_observations_bring_the_side_rule_even_without_sides_in_the_database():
    # DB に左右の記述が無い 36 は、観察の「右耳が高い・左側に編み込み」だけが渡り、合同の清書で鏡写しになった
    plain = {"appearance_details": ["狐耳", "尾は 6 本"]}
    one_sided = {"observations": ["頭頂の左右に狐耳があり、キャラクターの右耳の先端が左耳より高い"]}
    block = design_reference.observation_block(one_sided, plain)
    assert "[左右の基準]" in block and "本人の右側（右腕・右耳など）は画面の左側" in block
    # 両側の言い方だけなら足さない。DB に左右の記述がある子は side_lines が足すので重ねない
    assert "[左右の基準]" not in design_reference.observation_block(
        {"observations": ["瞳は左右ともピンク", "頭頂の左右に耳"]}, plain)
    assert "[左右の基準]" not in design_reference.observation_block(one_sided, {"appearance_details": ["right armband"]})


def test_failed_inspection_and_failed_synthesis_are_recorded_not_hidden():
    generator = _FakeGenerator(fail_on="[清書の依頼]")
    vision = _fake_vision([ProviderError("vision down"), _OK])
    vision.final = {**_OK, "shape_issues": ["輪郭が球でなく人型のまま"]}
    with tempfile.TemporaryDirectory() as tmp:
        code, _, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--rough-count", "2", "--skip-canva"],
                          generate=generator, vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        log = json.loads((run_dir / "stage4_correct" / "analysis_log.json").read_text(encoding="utf-8"))
        assert (run_dir / "stage5_final" / "mode04_NumberTales-57_01.png").is_file()   # Stage 4 の画像で代用
    assert code == 0 and meta["status"] == "partial"
    assert log[0]["skipped"] is True and log[0]["action"] == "passed" and log[1]["skipped"] is False
    assert any("清書に失敗" in error for error in meta["errors"])
    (name,) = meta["stages"]["stage5"]["inspection"]
    assert name == "mode04_NumberTales-57_01.png"
    assert meta["stages"]["stage5"]["inspection"][name]["shape_issues"]
    assert len(generator.calls) == 2


def test_joint_run_inspects_each_character_then_draws_them_together():
    generator, vision = _FakeGenerator(), _fake_vision([_OK, _OK, _OK, _OK])
    vision.measurements = [{"tail_tips": [{}] * 8, "figure_count": 1, "numbers": []}] * 2 + [{"tail_tips": [{}] * 7, "figure_count": 1, "numbers": []}] * 2
    vision.mixing = {"mixed": ["73(ナトミ) に 85(ハッコ) の番号"]}
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--joint", "85:0,73:3", "--scene", "公園の芝生", "--out", tmp, "--skip-canva"],
                            generate=generator, vision=vision)
        assert code == 0, out
        assert "識別記号の取り違え" in out
        (run_dir,) = Path(tmp).iterdir()
        assert run_dir.name.endswith("_openai_joint_NumberTales-85_NumberTales-73")
        for index, slug in enumerate(("NumberTales-85", "NumberTales-73"), start=1):
            root = run_dir / f"char_{slug}_{index:02d}"
            assert (root / "stage3_rough" / "rough_02.png").is_file()   # 1 体あたり 2 枚
            assert (root / "stage4_correct" / "analysis_log.json").is_file()
        assert (run_dir / "stage5_final" / "joint_01.png").is_file()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        prompt = (run_dir / "prompt.txt").read_text(encoding="utf-8")
    # 取り違えが見つかった合同の完成画像も、指摘が残った完成画像として返す
    assert [s["shape"]["mode"] for s in meta["subjects"]] == [0, 3] and meta["status"] == "ok_with_issues"
    rough_85, rough_73, final, retry = generator.calls
    assert "73(ナトミ) に写った85(ハッコ) の番号だけを消す" in retry["prompt"]
    assert "公園の芝生" not in rough_85["prompt"] and "立方体" in rough_85["prompt"] and "膨体" in rough_73["prompt"]
    assert [ref["role"] for ref in final["references"][:2]] == ["検査を通ったラフ: 85(ハッコ)", "検査を通ったラフ: 73(ナトミ)"]
    # 公式画像にも持ち主の名前を付け、清書の取り違えが残った候補は採用しない。
    assert [ref["role"][-9:] for ref in final["references"][2:]] == ["（85(ハッコ)）", "（73(ナトミ)）"]
    assert "持ち主のキャラクターにだけ描きます" in prompt
    assert meta["stages"]["stage5"]["mixing"] == {
        "joint_01.png": {"mixed": ["73(ナトミ) に 85(ハッコ) の番号"], "skipped": False},
        "joint_01_mixing_retry_01.png": {"mixed": ["73(ナトミ) に 85(ハッコ) の番号"], "skipped": False}}
    # 各キャラクターの検査を通ったラフを配色の基準として添え、色の混ざりも見る（2026-11-25 の 26 と 63 の寝室）
    assert vision.seen[-1]["labels"] == ["検査対象の完成画像", "配色の基準: 85(ハッコ)（検査を通ったラフ）",
                                         "配色の基準: 73(ナトミ)（検査を通ったラフ）"]
    assert "85(ハッコ)" in vision.seen[-1]["text"] and "「配色: <名前> の <部位>" in vision.seen[-1]["text"]
    for expected in ("1 体目: 85(ハッコ)", "2 体目: 73(ナトミ)", "Mode 00 立方体", "Mode 03 膨体", "公園の芝生", "同じ縮尺"):
        assert expected in prompt, expected
    # 数字でない値は物の名前として読む（#13）。「:」が無い・1 体だけ・途中経過は受け付けない
    for bad in (["--joint", "85:0"], ["--joint", "85:0,73:3", "--layout", "sequence"], ["--joint", "85:0,73"]):
        code, _, _ = _run(bad + ["--dry-run"])
        assert code == 2, bad


def test_hidden_numbers_extra_tails_and_joint_final_review():
    """2026-11-26 の箱化 6 件: 検査が尾の本数しか挙げず、脚の出た 42・隠れているはずの「58」・ハートの 24 が通った。"""
    empty = {"shape_issues": [], "violations": [], "missing": [], "composition_issues": []}
    hidden = {"tail_count": 4, "name_ja": "58(イソヤ)",
              "appearance_details": ["Shoulder / NumberMark: left shoulder (hidden, normally not visible)"]}
    result = {key: [] for key in empty}
    correction_generator._measured_issues(
        {"tail_tips": [{}] * 5, "figure_count": 1, "numbers": [{"text": "58", "position": "右側面"}]}, hidden, result)
    assert result["violations"][0].startswith("番号: 設定では隠れている") and "余分な尾を消して 4 本" in result["tail_counts"][0]
    assert result["missing"] == []
    # 隠れ番号は本人の番号の字だけで判定する。時計の文字盤の数字は消させない（PR #26 のレビュー）
    result = {key: [] for key in empty}
    correction_generator._measured_issues(
        {"tail_tips": [], "figure_count": 1, "numbers": [{"text": "12", "position": "上"}, {"text": "3", "position": "右"}]},
        hidden, result)
    assert result["violations"] == []
    # 「隠れることがある」「一部が隠れる」番号は描く。25 の番号を Stage 4 が消し、清書が反対の側に足していた（2026-12-02）
    assert not correction_generator._hidden_number({"appearance_details": [
        "Chest / character's Left / NumberMark: the gray fur area on the left chest of the sphere"
        " (may be hidden by scarf and charm accessories); dark color; Arabic numeral '25'"]})
    assert not correction_generator._hidden_number({"appearance_details": [   # 肩は見えなくても胸の「28」は見える
        "Shoulder / character's Left / NumberMark: body paint (not visible when wearing a blazer); Arabic numeral '28'",
        "Chest / NumberMark: on the innerwear (partially hidden when wearing a blazer); orange; Arabic numeral '28'"]})
    assert correction_generator._hidden_number(hidden)

    # 合同の清書も 1 体ずつ検査し、指摘があれば 1 回やり直す。画風はラフに渡さない
    generator, vision = _FakeGenerator(), _fake_vision([_OK, _OK, _OK, _OK])
    vision.measurements = [{"tail_tips": [{}] * 8, "figure_count": 1, "numbers": []}] * 2 + [_COUNTED] * 2
    vision.final = [{**empty, "shape_issues": ["脚: 脚が箱の外に出ている"]}, dict(empty), dict(empty), dict(empty)]
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--joint", "85:0,73:3", "--style", "ゆるいちびキャラ風", "--out", tmp, "--skip-canva"],
                            generate=generator, vision=vision)
        assert code == 0, out
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    rough_85, rough_73, final, retry = generator.calls
    assert "ちびキャラ" not in rough_85["prompt"] + rough_73["prompt"] and "ちびキャラ" in final["prompt"]
    assert "85(ハッコ): 脚: 脚が箱の外に出ている" in retry["prompt"]
    assert meta["status"] == "ok" and meta["stages"]["stage5"]["retries"][0]["kept"].endswith("_retry_01.png")
    assert set(meta["stages"]["stage5"]["inspection"]["joint_01.png"]) == {"85(ハッコ)", "73(ナトミ)"}


def _joint_final_review(outcomes):
    vision = _fake_vision([_OK, _OK])
    vision.final = list(outcomes)
    with tempfile.TemporaryDirectory() as tmp:
        result = shape_pipeline.run_pipeline(["--joint=85:0,73:3", "--rough-count=1", "--skip-canva", "--no-tripo-check", f"--out={tmp}"],
                                             generate=_FakeGenerator(), vision=vision)
        meta = json.loads((Path(result["run_dir"]) / "run_meta.json").read_text(encoding="utf-8"))
        assert Path(result["finals"][0]).is_file()
    assert meta["status"] == result["status"]
    assert meta["issues"] == result.get("issues", {})
    return result


def test_final_retry_keeps_first_image_if_number_is_duplicated():
    # 57 の真球。形状が改善しても、番号の大きさの指摘が両袖の番号の重複に替わった。
    first = {**_OK, "shape_issues": ["手足: 靴が球から突出", "輪郭が平たい"], "violations": ["番号: 大きすぎる"]}
    redo = {**_OK, "violations": ["番号: 「57」が 2 か所（左袖、右袖）に描かれている。"]}
    vision = _fake_vision([_OK])
    vision.final = [first, redo]
    with tempfile.TemporaryDirectory() as tmp:
        result = shape_pipeline.run_pipeline(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", f"--out={tmp}"],
                                             generate=_FakeGenerator(), vision=vision)
    assert result["final_retries"][0]["kept"] == "mode04_NumberTales-57_01.png"


def test_joint_retry_addresses_palette_and_requires_complete_mixing_check():
    for last, kept in (({"mixed": []}, "joint_01_retry_01.png"), (ProviderError("refused"), "joint_01.png")):
        vision = _fake_vision([_OK, _OK])
        vision.mixing = [{"mixed": ["配色: 42 の袖がピンク（基準は青灰色）"]}, last]
        generator = _FakeGenerator()
        with tempfile.TemporaryDirectory() as tmp:
            result = shape_pipeline.run_pipeline(["--joint=42:0,58:0", "--rough-count=1", "--skip-canva", f"--out={tmp}"],
                                                 generate=generator, vision=vision)
        assert "42 の袖がピンク" in generator.calls[-1]["prompt"]
        assert result["final_retries"][0]["kept"] == kept


def test_member_review_does_not_trade_one_characters_limbs_for_anothers():
    limb = {**_OK, "shape_issues": ["手足: 手と袖が箱から突出"]}
    result = _joint_final_review([{**limb, "missing": ["配色: 袖がピンク"]}, _OK, _OK, limb])
    assert result["final_retries"][0]["kept"] == "joint_01.png"


def test_only_rechecked_findings_reach_the_final_prompt():
    vision = _fake_vision([{**_OK, "violations": ["蛇足: 以前の装飾"]}])
    vision.recheck = {**_OK, "missing": ["長袖: 設定は青灰色だがラフはピンク"]}
    generator = _FakeGenerator()
    with tempfile.TemporaryDirectory() as tmp:
        shape_pipeline.run_pipeline(["--badge=42", "--mode=0", "--rough-count=1", "--skip-canva", f"--out={tmp}"],
                                    generate=generator, vision=vision)
    prompt = generator.calls[-1]["prompt"]
    assert "参照1: 長袖: 設定は青灰色だがラフはピンク" in prompt and "以前の装飾" not in prompt


def test_joint_final_reports_each_uninspected_member():
    refused = ProviderError("inspection refused")
    for outcomes, missing in (([refused, _OK], ["85(ハッコ)"]), ([refused, refused], ["85(ハッコ)", "73(ナトミ)"])):
        result = _joint_final_review(outcomes)
        assert result["status"] == "ok_with_issues"
        assert "final_retries" not in result
        warnings = result["issues"]["joint_01.png"]
        assert len(warnings) == len(missing)
        for name in missing:
            assert any(name in warning and "未確認" in warning for warning in warnings)
            assert result["final_inspection"]["joint_01.png"][name]["error"] == "inspection refused"


def test_joint_retry_requires_complete_inspection_before_replacing_original():
    defect = {**_OK, "shape_issues": ["脚: 箱から出ている"]}
    refused = ProviderError("inspection refused")
    for retry in ([refused, _OK], [_OK, refused], [refused, refused]):
        result = _joint_final_review([defect, _OK, *retry])
        assert result["final_retries"][0]["kept"] == "joint_01.png"
        assert result["issues"]["joint_01.png"] == ["85(ハッコ): 脚: 箱から出ている"]
        assert result["status"] == "ok_with_issues"

    result = _joint_final_review([defect, refused, _OK, _OK])
    assert result["final_retries"][0]["kept"] == "joint_01_retry_01.png"
    assert result["status"] == "ok"


def test_joint_run_keeps_same_slug_characters_in_separate_directories():
    generator = _FakeGenerator()
    base_vision = _fake_vision([_OK, _OK])
    observations = iter(["Observation for SCG-W", "Observation for SCG-AW"])

    def vision(text, images):
        if "観察してください" in text:
            return {"observations": [next(observations)], "unknowns": [], "conflicts": []}
        return base_vision(text, images)

    with tempfile.TemporaryDirectory() as tmp:
        dry_run = shape_pipeline.preview(["--joint=SCG-W:4,SCG-AW:4"])["joint_preview"]
        assert dry_run["prompt"].startswith("[清書の依頼]")
        # ラフの向きと、部位が形のどの面にあるかを保たせる。置き場所を動かす余地は与えない（部位の割り当てごと組み直された）
        assert "ラフの左右の向きのまま" in dry_run["prompt"] and "形のどの面にあるかを保ちます" in dry_run["prompt"]
        assert "置き場所" not in dry_run["prompt"]
        assert [item["role"].split(":")[0] for item in dry_run["attachments"][:2]] == [
            "検査を通ったラフ", "検査を通ったラフ"]
        assert dry_run["observations"] == "generated during Stage 2"

        code, out, _ = _run(["--joint", "SCG-W:4,SCG-AW:4", "--rough-count", "1",
                             "--out", tmp, "--skip-canva"], generate=generator, vision=vision)
        assert code == 0, out
        (run_dir,) = Path(tmp).iterdir()
        roots = [run_dir / f"char_SinisterChangingGirls-W_{index:02d}" for index in (1, 2)]
        for root in roots:
            assert (root / "stage2_reference" / "observation.json").is_file()
            assert (root / "stage3_rough" / "rough_01.png").is_file()
            assert (root / "stage4_correct" / "analysis_log.json").is_file()
        rough_references = generator.calls[-1]["references"][:2]
        assert all(ref["role"].startswith("検査を通ったラフ: ") for ref in rough_references)
        assert len({Path(ref["path"]).parent for ref in rough_references}) == 2
        assert (run_dir / "stage5_final" / "joint_01.png").is_file()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        saved = meta["design_observations"]
        assert len(saved) == 2
        assert any("Observation for SCG-W" in block for block in saved.values())
        assert any("Observation for SCG-AW" in block for block in saved.values())

        quick_argv = ["--joint=SCG-W:4,SCG-AW:4", "--quick", f"--iterate-from={run_dir.name}", f"--out={tmp}"]
        preview = shape_pipeline.preview(quick_argv)["joint_preview"]
        assert preview["prompt"].startswith("[軽い加筆の依頼]")
        assert "Observation for SCG-W" in preview["prompt"] and "Observation for SCG-AW" in preview["prompt"]
        assert preview["observations"] == "reused"
        assert preview["attachments"][0]["role"] == shape_pipeline.ITERATE_ROLE

        quick_generator = _FakeGenerator()
        code, out, _ = _run(quick_argv, generate=quick_generator)
        assert code == 0, out
        assert quick_generator.calls[0]["prompt"] == preview["prompt"]


def test_joint_synthesis_failure_is_returned_without_using_individual_roughs():
    from src.pipeline import final_generator

    with tempfile.TemporaryDirectory() as tmp:
        rough = Path(tmp) / "rough.png"
        rough.write_bytes(_PNG)

        def failing(*args, **kwargs):
            raise ProviderError("generation failed")

        try:
            final_generator.generate_finals(
                [{"path": rough}], header="", prompt="", references=[],
                stage_dir=Path(tmp) / "stage5", stem="joint", aspect="3:2", count=1,
                generator=failing, skip_canva=True, title="joint", fallback_to_rough=False,
            )
        except ProviderError as err:
            assert str(err) == "generation failed"
        else:
            raise AssertionError("合同清書の失敗が呼び出し側へ返されなかった")
        assert not list((Path(tmp) / "stage5").glob("joint_*.png"))


def test_joint_run_fails_without_finals_when_the_synthesis_fails():
    generator, vision = _FakeGenerator(fail_on="[清書の依頼]"), _fake_vision([_OK, _OK, _OK, _OK])
    vision.measurements = [{"tail_tips": [{}] * 8, "figure_count": 1, "numbers": []}] * 2 + [{"tail_tips": [{}] * 7, "figure_count": 1, "numbers": []}] * 2
    with tempfile.TemporaryDirectory() as tmp:
        code, _, _ = _run(["--joint", "85:0,73:3", "--out", tmp, "--skip-canva"], generate=generator, vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        leftovers = list((run_dir / "stage5_final").glob("joint_*"))
    assert code == 1 and meta["status"] == "failed" and meta["results"] == []      # 1 体ぶんのラフを完成画像にしない
    assert not leftovers


def test_canva_failure_falls_back_to_that_image_only():
    from unittest.mock import patch

    from src.canva import generate as canva
    from src.pipeline import final_generator

    def generate(prompt, *, references, out_dir, stem, aspect, count):
        files = [Path(out_dir) / f"{stem}_{index:02d}.png" for index in range(1, count + 1)]
        for path in files:
            path.write_bytes(_PNG)
        return GenerationResult(files=files, model="fake", api_mode="fake")

    with tempfile.TemporaryDirectory() as tmp:
        stage_dir = Path(tmp) / "stage5"
        def export(image, out_dir, title):
            if image.name.endswith("_02.png"):
                raise ProviderError("Canva unavailable")
            return [Path(out_dir) / "first_export.png"]

        with patch.object(canva, "access_token", return_value="token"), \
                patch.object(canva, "export_via_canva", side_effect=export):
            result = final_generator.generate_finals(
                [], header="", prompt="", references=[], stage_dir=stage_dir,
                stem="final", aspect="1:1", count=2, generator=generate,
                skip_canva=False, title="test",
            )
    assert [path.name for path in result["all"]] == ["first_export.png", "final_02.png"]
    assert [path.name for path in result["canva"]] == ["first_export.png"]


def test_iterate_starts_from_a_previous_result_and_records_the_link():
    with tempfile.TemporaryDirectory() as tmp:
        _run(["--badge", "57", "--mode", "4", "--quick", "--out", tmp], generate=_FakeGenerator())
        (first,) = Path(tmp).iterdir()
        generator = _FakeGenerator()
        code, _, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--rough-count", "1", "--skip-canva",
                           "--iterate-from", first.name, "--revisions", "尾を 7 本そろえる"],
                          generate=generator, vision=_fake_vision([_OK]))
        second = next(p for p in Path(tmp).iterdir() if p != first)
        meta = json.loads((second / "run_meta.json").read_text(encoding="utf-8"))
        outside = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--iterate-from", str(_ROOT / "README.md"),
                        "--dry-run"])
    assert code == 0 and meta["retry_of"] == first.name
    rough_call = generator.calls[0]
    assert rough_call["references"][0]["role"] == "以前の生成結果（改稿の起点）"
    assert Path(rough_call["references"][0]["path"]).name == "mode04_NumberTales-57_01.png"
    assert "尾を 7 本そろえる" in rough_call["prompt"] and "構図と良い点を引き継ぎ" in rough_call["prompt"]
    assert outside[0] == 2                       # outputs/ の外の画像は起点にできない


def test_iterate_rejects_a_corrupt_starting_image():
    with tempfile.TemporaryDirectory() as tmp:
        rough = Path(tmp) / "broken.png"
        rough.write_bytes(b"not an image")
        code, _, error = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--iterate-from", str(rough), "--dry-run"])
    assert code == 2 and "--iterate-from の画像を読めません" in error


def test_state_and_costume_reach_the_prompt_and_the_inspection():
    code, out, _ = _run(["--badge", "SAR-EZ6", "--mode", "4", "--state", "beasted", "--dry-run"])
    assert code == 0 and "- 状態: beasted（設定資料にある状態）" in out and "選べる状態: beasted, normal" in out
    assert "上の外見の項目（この状態のもの）に合う姿" in out and "体型と衣装・着用物だけ" not in out  # 名前で選んだ状態は DB の項目に従う
    _, out, _ = _run(["--badge", "14", "--mode", "4", "--state", "ブレザーを脱いでいる", "--dry-run"])
    assert "- 状態の指定: ブレザーを脱いでいる" in out and "変えてよいのは、体型と衣装・着用物だけ" in out
    assert "外してよい着用物は、着脱できる設定のもの（" in out
    _, out, _ = _run(["--badge", "57", "--mode", "4", "--state", "上着を脱いでいる", "--dry-run"])
    assert "着脱できる設定の着用物は無い" in out
    _, plain, _ = _run(["--badge", "57", "--mode", "4", "--dry-run"])
    assert "[状態と衣装の指定" not in plain
    code, out, _ = _run(["--badge", "35", "--mode", "4", "--costume", "miko", "--dry-run"])
    assert code == 0 and "- 衣装: miko（設定資料にある衣装）" in out and "(usual)" not in out
    code, _, err = _run(["--badge", "61", "--mode", "4", "--costume", "idol", "--dry-run"])
    assert code == 2 and "AI 向けの利用から外している" in err

    # 合同は、キャラクターごとに --states で指定する
    code, out, _ = _run(["--joint", "SCG-E:4,SCG-S:4", "--states", "afterChanged;", "--dry-run"])
    assert code == 0 and out.count("- 状態: afterChanged（設定資料にある状態）") == 1
    for bad in (["--joint", "SCG-E:4,SCG-S:4", "--state", "afterChanged"], ["--badge", "57", "--mode", "4", "--states", "a"],
                ["--joint", "SCG-E:4,SCG-S:4", "--states", "a;b;c"]):
        assert _run(bad + ["--dry-run"])[0] == 2, bad

    vision = _fake_vision([_OK])
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge", "35", "--mode", "4", "--costume", "miko", "--out", tmp, "--rough-count", "1",
                             "--skip-canva"], generate=_FakeGenerator(), vision=vision)
        assert code == 0, out
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    inspection = next(call for call in vision.seen if "検査係" in call["text"])
    assert "- 衣装: miko" in inspection["text"] and "violations や missing に入れない" in inspection["text"]
    assert meta["subjects"][0]["character"]["costume"] == "miko"


def test_natural_request_is_mapped_to_arguments_and_reported():
    asked = []

    def ask(text, images):
        asked.append(text)
        return {"subjects": [{"character": "85", "mode": 0}], "layout": "single", "arms": None, "legs": "hide",
                "appendages": None, "scene": "図書館", "extra": ""}

    code, out, _ = _run(["--natural", "図書館で85(ハッコ)が箱化している様子", "--dry-run"], ask=ask)
    assert code == 0 and "依頼文の読み取り: 85(ハッコ) → Mode 00 立方体" in out
    assert "図書館" in out and "脚: 描かない。" in out
    assert "箱・箱化・キューブ・四角くなる → 0" in asked[0]       # 代表の形状の表を LLM に渡している

    def joint(text, images):
        return {"subjects": [{"character": "85", "mode": 0}, {"character": "ナトミ", "mode": 3}], "layout": "single"}

    code, out, _ = _run(["--natural", "ハッコを箱に、ナトミを風船に", "--dry-run"], ask=joint)
    assert code == 0 and "85(ハッコ) → Mode 00 立方体 / 73(ナトミ) → Mode 03 膨体" in out

    def unknown(text, images):
        return {"subjects": [{"character": "存在しない誰か", "mode": 0}]}

    code, _, err = _run(["--natural", "だれかを箱に", "--dry-run"], ask=unknown)
    assert code == 2 and "読み取れませんでした" in err

    # MCP ツールは作品を「--work=X」の 1 語で渡す。この形でも、読み取りの段階で作品を絞り込む
    code, _, err = _run(["--natural", "85 を箱に", "--work=SinisterChangingGirls", "--dry-run"], ask=ask)
    assert code == 2 and "自然文の依頼を読み取れませんでした" in err
    code, out, _ = _run(["--natural", "85 を箱に", "--work=NumberTales", "--dry-run"], ask=ask)
    assert code == 0 and "85(ハッコ) → Mode 00 立方体" in out


def test_canva_finishing_runs_only_with_this_repos_own_token():
    import os

    from src.pipeline import final_generator

    exported = []

    def fake_export(image, out_dir, title):
        exported.append((image.name, title))
        from src.utils.image_io import save_image_bytes
        return [save_image_bytes(_PNG, Path(out_dir) / f"{image.stem}_canva_01.png")]

    original = final_generator.canva.export_via_canva
    saved = {key: os.environ.get(key) for key in ("CANVA_ACCESS_TOKEN",)}
    os.environ["CANVA_ACCESS_TOKEN"] = ""    # 消すと手元の .env のトークンを load_dotenv が読み込む。空にして「無い」にする
    final_generator.canva.export_via_canva = fake_export
    try:
        with tempfile.TemporaryDirectory() as tmp:                     # トークンが無ければ Canva を省く
            _run(["--badge", "57", "--mode", "4", "--out", tmp, "--rough-count", "1"],
                 generate=_FakeGenerator(), vision=_fake_vision([_OK]))
        assert not exported
        os.environ["CANVA_ACCESS_TOKEN"] = "shared-token"              # GeneratorsAI と同じ連携
        with tempfile.TemporaryDirectory() as tmp:
            _run(["--badge", "57", "--mode", "4", "--out", tmp, "--rough-count", "1"],
                 generate=_FakeGenerator(), vision=_fake_vision([_OK]))
            (run_dir,) = Path(tmp).iterdir()
            meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        assert exported == [("mode04_NumberTales-57_01.png", "ShapeChange 57(イズナ) Mode 04")]
        assert meta["results"][0]["file"] == "stage5_final/canva/mode04_NumberTales-57_01_canva_01.png"
    finally:
        final_generator.canva.export_via_canva = original
        for key, value in saved.items():
            os.environ.pop(key, None)
            if value is not None:
                os.environ[key] = value


def test_shape_and_side_findings_redraw_rough_and_final():
    side = "左右反転: 腕章を画面右から左へ"
    mixed = {**_SEVERE, "violations": [side]}
    vision = _fake_vision([mixed])
    vision.recheck = {**_OK, "violations": [side]}
    vision.final = [mixed, _OK]
    painter = _FakeGenerator()
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--out", tmp],
                            generate=painter, vision=vision)
        assert code == 0, out
        (run_dir,) = Path(tmp).iterdir()
        (rough,) = json.loads((run_dir / "stage4_correct" / "analysis_log.json").read_text("utf-8"))
        assert rough["action"] == "regenerated" and rough["recheck"]["violations"] == [side]
        assert "side_edit_check" not in rough
    assert len(painter.calls) == 4
    redraw, final, retry = painter.calls[1:]
    assert side not in redraw["prompt"] and side in final["prompt"]
    assert "[清書のやり直し]" in retry["prompt"] and side in retry["prompt"]
    assert _SEVERE["shape_issues"][0] in retry["prompt"]


def test_mixed_final_retries_edit_the_selected_image_and_reject_regressions():
    side = "左右反転: 腕章を画面右から左へ"
    mixed = {**_OK, "shape_issues": ["手足: 袖が突出"], "violations": [side]}
    for redraw_ok, edit_ok in ((True, True), (True, False), (False, False), (False, True)):
        base = _fake_vision([_OK])
        base.final = [mixed, {**_OK, "violations": [side]} if redraw_ok else mixed,
                      _OK if redraw_ok else {**_OK, "shape_issues": mixed["shape_issues"]}]
        def inspect(text, images):
            if "左右の部分修正の比較" in text:
                return {"sides_correct": True, "rest_preserved": edit_ok, "text_preserved": True, "whole_mirrored": False}
            return base(text, images)
        painter = _FakeGenerator()
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = _run(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--out", tmp],
                                generate=painter, vision=inspect)
            assert code == 0, out
            (run_dir,) = Path(tmp).iterdir()
            stage = json.loads((run_dir / "run_meta.json").read_text("utf-8"))["stages"]["stage5"]
        redraw, edit = stage["retries"]
        assert [redraw["method"], edit["method"]] == ["redraw", "side_edit"]
        assert redraw["kept"] == (redraw["to"] if redraw_ok else redraw["from"])
        assert edit["from"] == redraw["kept"] == painter.calls[-1]["references"][0]["path"].name
        assert edit["to"] != redraw["to"]
        assert edit["side_edit_check"]["accepted"] == edit_ok
        assert Path(stage["synth"][0]).name == (edit["to"] if edit_ok else edit["from"])


def test_side_edit_final_uses_original_and_only_keeps_verified_local_edit():
    flagged = {**_OK, "violations": ["左右反転: 腕章を画面右から左へ"]}
    for localized in (True, False):
        base = _fake_vision([_OK])
        base.final = [flagged, _OK]
        painter = _FakeGenerator()

        def inspect(text, images):
            if "左右の部分修正の比較" in text:
                assert images[0][1].name.endswith("_01.png") and "_retry_" in images[1][1].name
                return {"sides_correct": True, "rest_preserved": localized, "text_preserved": True, "whole_mirrored": False}
            return base(text, images)

        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = _run(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--out", tmp],
                                generate=painter, vision=inspect)
            assert code == 0, out
            (run_dir,) = Path(tmp).iterdir()
            meta = json.loads((run_dir / "run_meta.json").read_text("utf-8"))
        retry = meta["stages"]["stage5"]["retries"][0]
        assert retry["method"] == "side_edit" and ("_retry_" in retry["kept"]) == localized
        edit = painter.calls[-1]
        assert edit["references"][0]["path"].name == retry["from"]
        assert "画面の左" in edit["prompt"] and "腕章" in edit["prompt"]


def test_mixed_provider_edits_the_final_with_the_model_that_drew_it():
    # 2026-12-02: 清書を GPT Image で部分修正すると、線と塗りが清書と揃わない。Stage 5 は清書と同じモデルで直す
    base = _fake_vision([_OK])
    base.final = [{**_OK, "violations": ["左右反転: 腕章を画面右から左へ"]}, _OK]

    def inspect(text, images):
        if "左右の部分修正の比較" in text:
            return {"sides_correct": True, "rest_preserved": True, "text_preserved": True, "whole_mirrored": False}
        return base(text, images)

    draw, fix = _FakeGenerator(), _FakeGenerator()
    original = shape_pipeline._provider
    shape_pipeline._provider = lambda name: (draw, fix, f"label-{name}")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = _run(["--badge=57", "--mode=4", "--rough-count=1", "--provider=mixed", "--skip-canva",
                                 "--out", tmp], vision=inspect)
    finally:
        shape_pipeline._provider = original
    assert code == 0, out
    assert "_retry" in draw.calls[-1]["stem"] and not any("_retry" in call["stem"] for call in fix.calls)


def test_final_gets_roughs_in_colour_or_grayscale_by_style_and_falls_back_to_the_colour_original():
    from PIL import Image

    from src.pipeline import final_generator

    with tempfile.TemporaryDirectory() as tmp:
        roughs = []
        for name in ("rough_01", "rough_02", "rough_03"):
            path = Path(tmp) / "char_x" / "stage3_rough" / f"{name}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (8, 8), (200, 40, 40)).save(path)
            roughs.append(path)
        official = Path(tmp) / "official.png"
        Image.new("RGB", (8, 8)).save(official)
        asked = []

        def vision(prompt, images):
            asked.append([label for label, _ in images])
            return {"candidates": [{"index": 1, "score": 2, "differences": ["人物: 主線が太い"]},
                                   {"index": 2, "score": 3, "differences": []},
                                   {"index": 3, "score": 5, "differences": []}]}

        picked, record = final_generator.select_roughs(roughs, [official], vision, Path(tmp) / "guides", count=2)
        assert asked == [["候補1", "候補2", "候補3", "公式画像"]]          # 候補はまとめて 1 回で採点する
        # 選ぶのは Stage 4 の並びの先頭 2 枚。作風の点が最も高い 3 枚目へは繰り上げない
        assert [ref["source"] for ref in picked] == roughs[:2]
        with Image.open(picked[0]["path"]) as gray:          # 2 点は白黒にして形と構図だけを渡す
            assert gray.mode == "L" and "白黒" in picked[0]["role"]
        assert picked[1]["path"] == roughs[1] and "公式画像を優先" in picked[1]["role"]    # 基準ちょうどは色付きで念押し
        assert [(row["colour"], row["chosen"]) for row in record] == [(False, True), (True, True), (True, False)]
        # 採点できなければ、削減前と同じく色付きで渡す
        colour, _ = final_generator.select_roughs(roughs, [], vision, Path(tmp) / "guides", count=1)
        assert colour[0]["path"] == roughs[0] and "白黒" not in colour[0]["role"]
        guide = picked[0]

        def failing(*args, **kwargs):
            raise ProviderError("generation failed")

        result = final_generator.generate_finals(
            [guide], header="", prompt="", references=[], stage_dir=Path(tmp) / "stage5", stem="final",
            aspect="1:1", count=1, generator=failing, skip_canva=True, title="t")
        (fallback,) = result["all"]
        with Image.open(fallback) as image:      # 清書に失敗したら、色付きの元のラフを完成画像にする
            assert image.mode == "RGB"


def test_mirrored_side_edits_require_a_single_figure_and_legible_text():
    flagged = {**_OK, "violations": ["左右反転: 腕章が本人の左"]}
    for joint, readable, accepted in ((False, True, True), (True, True, False),
                                      (False, False, False), (False, None, False)):
        args = ["--joint=57:4,42:0"] if joint else ["--badge=57", "--mode=4"]
        base = _fake_vision([flagged, _OK] if joint else [flagged])
        base.final = [flagged, _OK, _OK, _OK] if joint else [flagged, _OK]
        def inspect(prompt, images):
            if "左右の部分修正の比較" in prompt:
                assert ("単体では" in prompt) == (not joint)
                return {"sides_correct": True, "whole_mirrored": True, "text_preserved": readable, "rest_preserved": True}
            return base(prompt, images)

        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = _run([*args, "--rough-count=1", "--skip-canva", "--out", tmp],
                                generate=_FakeGenerator(), vision=inspect)
            assert code == 0, out
            (run_dir,) = Path(tmp).iterdir()
            stages = json.loads((run_dir / "run_meta.json").read_text("utf-8"))["stages"]
            rough = json.loads((run_dir / stages["stage4"][0]["log"]).read_text("utf-8"))[0]
        assert rough["side_edit_check"]["accepted"] is accepted
        assert rough["action"] == ("corrected" if accepted else "kept_after_rejected_edit")
        (retry,) = stages["stage5"]["retries"]
        assert retry["side_edit_check"]["accepted"] is accepted
        assert retry["kept"] == (retry["to"] if accepted else retry["from"])


def test_side_edit_rough_keeps_original_on_inconclusive_comparison():
    base = _fake_vision([{**_OK, "violations": ["左右反転：腕章"]}])
    def inspect(text, images):
        if "左右の部分修正の比較" in text:
            raise ProviderError("判定不能")
        return base(text, images)
    with tempfile.TemporaryDirectory() as tmp:
        code, out, _ = _run(["--badge=57", "--mode=4", "--rough-count=1", "--skip-canva", "--out", tmp],
                            generate=_FakeGenerator(), vision=inspect)
        assert code == 0, out
        (run_dir,) = Path(tmp).iterdir()
        (entry,) = json.loads((run_dir / "stage4_correct" / "analysis_log.json").read_text("utf-8"))
        assert entry["action"] == "kept_after_rejected_edit" and not entry["side_edit_check"]["accepted"]


def test_joint_objects_retry_reversed_number_and_record_visible_tips():
    side = "左右反転: 25 の番号を物の正面で本人の左（画面右）へ戻す"
    base = _fake_vision([_OK, _OK])
    base.final = [{**_OK, "violations": [side]}, _OK, _OK, _OK]
    generator = _FakeGenerator()

    def vision(text, images):
        if "sides_correct は" in text:
            return dict(sides_correct=True, whole_mirrored=False, text_preserved=True, rest_preserved=True)
        return base(text, images)

    with tempfile.TemporaryDirectory() as tmp:
        result = shape_pipeline.run_pipeline(
            ["--joint=25:麻雀牌,52:麻雀牌", "--rough-count=1", "--skip-canva", f"--out={tmp}"],
            generate=generator, vision=vision,
        )
        meta = json.loads((Path(result["run_dir"]) / "run_meta.json").read_text(encoding="utf-8"))
    assert meta["stages"]["stage5"]["tail_counts"] == result["tail_counts"]
    retry, = result["final_retries"]
    assert retry["method"] == "side_edit" and retry["kept"] == retry["to"]
    assert "元の衣装や着用物" in generator.calls[0]["prompt"] and "面に沿う平らな模様" in generator.calls[0]["prompt"]
    assert any("番号の左右はこの1体" in call["text"] for call in base.seen)
    assert result["tail_counts"][retry["kept"]] == [
        "画面左（見えている番号 25）: 見える尾の先端 1 本（左下）",
        "画面右（見えている番号 52）: 見える尾の先端 0 本",
    ]


def test_joint_accessory_mixup_edits_only_the_wrong_wearer_before_redraw():
    copied_scarf = "52(イツギ) に 25(フィズ) の深緑色のスカーフと、紺色の葉形の宝石5枚をリングで束ねたチャーム"
    copied_clip = "25(フィズ) に 52(イツギ) の青緑色の髪留め"
    palette = "配色: 25(フィズ) の胸元の毛が青みがかった白（基準はクリーム色）"
    shape_regression = {**_OK, "shape_issues": ["狐耳が牌の表面の絵になっている"]}
    for owner_preserved, rest_preserved, verified, redraw_regression in (
        (True, True, True, "shape"),
        (False, True, True, "shape"),
        (True, False, True, "shape"),
        (True, True, False, "shape"),
        (True, True, True, "owner"),
        (True, True, True, "mixing"),
    ):
        palette_findings = [palette]
        redraw_findings = []
        if redraw_regression == "mixing":
            palette_findings.append("体数: 背景の個体と区別できない")
            redraw_findings.append("52(イツギ) に 25(フィズ) のスカーフ")
        base = _fake_vision([_OK, _OK])
        base.mixing = [{"mixed": [copied_scarf, copied_clip, *palette_findings]},
                       {"mixed": palette_findings}, {"mixed": redraw_findings}]
        base.final = [_OK, _OK, _OK, _OK, shape_regression if redraw_regression == "shape" else _OK, _OK]
        generator = _FakeGenerator()

        def vision(text, images):
            if "取り違えの部分修正の比較" in text:
                assert images[0][1].name == "joint_01.png"
                assert copied_scarf in text and copied_clip in text
                return {"targets_fixed": verified, "owner_preserved": owner_preserved,
                        "rest_preserved": rest_preserved}
            if "後続修正での識別要素の比較" in text:
                assert images[0][1].name == "joint_01_mixing_retry_01.png"
                assert copied_scarf in text and "targets_fixed" in text
                return {"owner_preserved": redraw_regression != "owner",
                        "targets_fixed": redraw_regression != "mixing"}
            return base(text, images)

        with tempfile.TemporaryDirectory() as tmp:
            result = shape_pipeline.run_pipeline(
                ["--joint=25:麻雀牌,52:麻雀牌", "--rough-count=1", "--skip-canva", "--no-tripo-check", f"--out={tmp}"],
                generate=generator, vision=vision,
            )
            log = json.loads((Path(result["run_dir"]) / "run_meta.json").read_text(encoding="utf-8"))
        edit, redraw = result["final_retries"]
        assert [edit["method"], redraw["method"]] == ["mixing_edit", "redraw"]
        correction = generator.calls[-2]
        assert correction["references"][0]["path"].name == edit["from"] == "joint_01.png"
        assert correction["references"][0]["required"] is True
        assert {ref["owner"] for ref in correction["references"][1:]} == {"25(フィズ)", "52(イツギ)"}
        assert "52(イツギ) に写った" in correction["prompt"] and "25(フィズ) 自身" in correction["prompt"]
        assert "スカーフ" in correction["prompt"] and palette not in correction["prompt"]

        accepted = owner_preserved and rest_preserved and verified
        assert edit["mixing_edit_check"]["accepted"] is accepted
        assert edit["kept"] == (edit["to"] if accepted else edit["from"])
        assert redraw["kept"] == edit["kept"] == Path(result["finals"][0]).name
        if redraw_regression != "shape":
            assert redraw["mixing_preservation_check"]["accepted"] is False
        kept_issues = result["issues"][edit["kept"]]
        assert (copied_scarf in kept_issues) is not accepted
        assert log["stages"]["stage5"]["retries"] == result["final_retries"]


def test_declared_no_number_form_draws_no_number():
    """この形態に番号の印字なしと宣言された子は、番号を描かない子として扱う（CreationsDB #93）。"""
    from src.utils.dataset import find_character, summarize_character
    for badge in ("29", "58", "85", "92", "333"):
        character = summarize_character(find_character(badge=badge), "corefolder")
        assert correction_generator._hidden_number(character), badge
        result = {key: [] for key in ("violations", "composition_issues", "tail_counts")}
        correction_generator._measured_issues(
            {"tail_tips": [], "figure_count": 1, "numbers": [{"text": badge, "position": "胸"}]}, character, result)
        assert any("隠れている番号が描かれている" in v for v in result["violations"]), badge
    # 人型で番号が見える 333 は従来どおり描く
    assert not correction_generator._hidden_number(summarize_character(find_character(badge="333"), "humanoid"))
    ja, en = prompt_builder._number_rule({"cues": ["palette"]}, "形状の表面")
    assert "この形態では番号の印字なし" in ja and "no number marking in this form" in en


def test_number_cue_is_dropped_for_a_form_without_number():
    """番号の印字が無い形態の子は、番号を手がかりに選んでも外す。描かせない番号を検査が求めない（PR #54 のレビュー）。"""
    plain = shape_pipeline.preview(["--badge", "58", "--form", "corefolder", "--mode", "4", "--cues", "face,number"])
    assert any("手がかりから「番号・紋章」を外しました" in w for w in plain["warnings"])
    assert "読める位置に、設定の字形のまま残す" not in plain["subjects"][0]["prompt"]
    assert "この形態では番号の印字なし" in plain["subjects"][0]["prompt"]
    # 検査も「無ければ missing」を求めず、描かれた番号は消させる
    from src.shape import cues as cue_rules
    from src.utils.dataset import find_character, summarize_character
    character = summarize_character(find_character(badge="58"), "corefolder")
    spec = cue_rules.drop_absent_number({"cues": ["face", "number"], "warnings": []}, character)
    assert spec["cues"] == ["face"]
    assert "無ければ missing に入れる" not in correction_generator._cue_lines(spec)
    result = {key: [] for key in ("violations", "composition_issues", "tail_counts")}
    correction_generator._measured_issues(
        {"tail_tips": [], "figure_count": 1, "numbers": [{"text": "58", "position": "胸"}]}, character, result, spec)
    assert any("番号を消す" in v for v in result["violations"])
    # 番号だけを選んでいたら、既定の手がかりに戻す
    only = cue_rules.drop_absent_number({"cues": ["number"], "warnings": []}, character)
    assert only["cues"] == cue_rules.default_cues(only)
    # 番号のある形態の子は、選んだとおり残る
    shown = summarize_character(find_character(badge="57"), "corefolder")
    assert cue_rules.drop_absent_number({"cues": ["number"], "warnings": []}, shown) == {"cues": ["number"], "warnings": []}


if __name__ == "__main__":
    from _runner import run_module_tests

    run_module_tests(globals())
