"""2026-11-24 の物品化から出た Issue #13〜#18 の回帰テスト。

    python tests/test_issues_13_18.py
    python -m pytest tests/

- #14 赤入れが清書で効かない / 指摘が残った完成画像を ok と分ける
- #15 体の部位を物の部分に当てる（parts）
- #16 尾の本数と配置（tail_layout、先端を位置つきで数える）
- #17 番号の重複を検査が見逃す
- #18 改稿で描き方の指定を上書きする / 表情の指定（expression）
- #13 合同の物品化（キャラクターごとに形状か物）と、合同の場面

生成 API も Vision も呼ばない。
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.mcp_server import tools  # noqa: E402
from src.pipeline import correction_generator, natural_parser, shape_pipeline  # noqa: E402
from src.shape import cues  # noqa: E402
from src.shape.objects import apply_details, build_object_spec  # noqa: E402
from src.utils import content_policy  # noqa: E402

# ガイドラインの禁止事項（生成前の判定など）は tests/test_content_policy.py で確かめる。ここでは上流に宣言が無い版として流す
content_policy.load = lambda: None
from tests.test_pipeline import _OK, _FakeGenerator, _fake_vision, _run  # noqa: E402

_EMPTY = {"shape_issues": [], "violations": [], "missing": [], "composition_issues": []}


def _preview(argv):
    return shape_pipeline.preview(argv)


# ── #14・#17 清書のやり直しと状態 ─────────────────────────────────────


def test_final_is_redrawn_for_markup_tail_and_number_findings_but_not_for_others():
    found = {**_EMPTY,
             "composition_issues": ["赤入れ未反映: 座面の下のブーツが残っている", "左端が見切れている"],
             "missing": ["尾: 配置が指定と違う（右上の 1 本が無い）", "手がかり: 前髪のハート"],
             "violations": ["番号: 「63」が 2 か所", "蛇足: 羽"]}
    # 尾の本数の指摘は tail_counts へ移るので、missing に残る「尾」（配置の指定違い）はやり直しのきっかけになる（PR #26）
    assert correction_generator.retry_issues(found) == [
        "赤入れ未反映: 座面の下のブーツが残っている", "尾: 配置が指定と違う（右上の 1 本が無い）", "番号: 「63」が 2 か所"]
    assert correction_generator.retry_issues({**_EMPTY, "violations": ["蛇足: 羽"]}) == []

    # 赤入れの指摘が出た清書は 1 回だけやり直し、指摘が減ればそちらを採る
    generator, vision = _FakeGenerator(), _fake_vision([_OK, _OK, _OK])
    vision.final = [{**_EMPTY, "composition_issues": ["赤入れの印: 赤い × が残っている"]}, dict(_EMPTY)]
    with tempfile.TemporaryDirectory() as tmp:
        code, _, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"], generate=generator,
                          vision=vision)
        (run_dir,) = Path(tmp).iterdir()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    assert code == 0 and meta["status"] == "ok" and meta["results"][0]["file"].endswith("_retry_01.png")
    assert "- 赤入れの印: 赤い × が残っている" in generator.calls[-1]["prompt"]


def test_duplicated_numbers_are_counted_blind_and_reported():
    result = {"missing": [], "composition_issues": [], "violations": []}
    measured = {"tail_tips": [], "figure_count": 1,
                "numbers": [{"text": "63", "position": "ベルト"}, {"text": "6 3", "position": "座面の前面"},
                            {"text": "", "position": "?"}, {"text": "♡", "position": "前髪"}]}
    correction_generator._measured_issues(measured, {"tail_count": None}, result, build_object_spec("ソファ"))
    assert result["violations"] == ["番号: 「63」が 2 か所（ベルト、座面の前面）に描かれている。設定の位置に 1 つだけ描く"]
    # 数える呼び出しには、どの番号かを知らせない
    prompts = []
    correction_generator.measure(Path("draft.png"), lambda prompt, _: prompts.append(prompt) or measured)
    assert "63" not in prompts[0] and "numbers" in prompts[0]


# ── #16 尾 ──────────────────────────────────────────────────────────


def test_tail_tips_are_listed_with_positions_and_the_layout_reaches_prompt_and_inspection():
    spec = apply_details(build_object_spec("ベッド"), tail_layout="左に 3 本、右上に 1 本、右の壁際に 2 本")
    result = {"missing": [], "composition_issues": [], "violations": []}
    correction_generator._measured_issues({"tail_tips": [{"position": "左"}, {"position": "右下"}]},
                                          {"tail_count": 6}, result, spec)
    assert result["missing"] == [] and result["tail_counts"] == ["尾: 先端が見えているのは 2 本（左、右下）。設定は 6 本なので、配置は「左に 3 本、"
                                 "右上に 1 本、右の壁際に 2 本」のとおりにし、6 本すべての先端が見えるように描く"]
    prompts = []
    correction_generator.measure(Path("draft.png"), lambda prompt, _: prompts.append(prompt) or {})
    # 数え上げは VisionReview の計測文を使う。f4070bd（PR #4）の文は髪・リボン・衣装飾りを除くが、
    # 旧版にあった「物の房飾り」の除外は書かれていない（物品化の房飾りを尾に数えうる。PR 本文の既知の弱点）
    assert "髪、リボン、衣装飾りを末端に数えない" in prompts[0]

    preview = _preview(["--badge", "26", "--object", "ベッド", "--tail-layout", "左に 3 本、右上に 1 本、右の壁際に 2 本"])
    prompt = preview["subjects"][0]["prompt"]
    assert "[尾の配置]\n- 左に 3 本、右上に 1 本、右の壁際に 2 本\n- 設定の 6 本を、この配置どおりに" in prompt
    # 配置を書かない物品化でも、房ごとの本数を物の面に置き換えさせる
    plain = _preview(["--badge", "26", "--object", "ベッド"])["subjects"][0]["prompt"]
    assert "房ごとの本数）を、物のどの面から何本出すかに置き換えて描く" in plain and "合計 6 本" in plain
    # 形状の変形では、配置を書いたときだけ
    assert "[尾の配置]" not in _preview(["--badge", "26", "--mode", "4"])["subjects"][0]["prompt"]

    character = {"name_ja": "x", "appearance_details": [], "tails": [], "palette": []}
    inspection = correction_generator._object_inspection_prompt(character, cues.apply(spec), {}, False, False, False)
    assert "尾の配置の指定: 左に 3 本" in inspection


# ── #15 部位の割り当て ─────────────────────────────────────────────────


def test_body_parts_become_parts_of_the_object():
    preview = _preview(["--badge", "63", "--object", "ソファ", "--part", "arms=肘掛け", "--part", "legs=前脚",
                        "--part", "torso=背もたれ", "--part", "face=背もたれの上端"])
    (subject,) = preview["subjects"]
    prompt = subject["prompt"]
    assert subject["parts"] == {"face": "背もたれの上端", "torso": "背もたれ", "arms": "肘掛け", "legs": "前脚"}
    for expected in ("- 腕: ソファの「肘掛け」になる。袖と手の色と柄を「肘掛け」へ移す。物の外に人の腕・手は描かない。",
                     "- 脚: ソファの「前脚」になる。脚の衣装と靴の色と柄を「前脚」へ移す。物の外に人の脚・靴は描かない。",
                     "- 胴: ソファの「背もたれ」になる。", "顔（目・口・表情）を「背もたれの上端」の表面に 1 つ描く"):
        assert expected in prompt, expected
    character = {"name_ja": "x", "appearance_details": [], "tails": [], "palette": []}
    spec = cues.apply(apply_details(build_object_spec("ソファ"), parts={"arms": "肘掛け"}))
    inspection = correction_generator._object_inspection_prompt(character, spec, {}, False, False, False)
    assert "部位の割り当て: 腕→「肘掛け」" in inspection and "「部位: 〜」" in inspection

    # 尾が物の部分になれば、尾は数えない
    tail = apply_details(build_object_spec("ベッド"), parts={"tail": "毛布"})
    result = {"missing": [], "composition_issues": [], "violations": []}
    correction_generator._measured_issues({"tail_tips": []}, {"tail_count": 6}, result, tail)
    assert result["missing"] == []

    for argv, expected in (
        (["--badge", "63", "--mode", "4", "--part", "arms=x"], "物品化（--object）のときだけ"),
        (["--badge", "63", "--object", "ソファ", "--part", "wings=x"], "部位は"),
        (["--badge", "63", "--object", "ソファ", "--face", "none", "--part", "face=背もたれ"], "--face none と --part face"),
        (["--badge", "63", "--object", "ソファ", "--part", "tail=房", "--tail-layout", "左右"], "--tail-layout"),
    ):
        code, _, err = _run(argv + ["--dry-run"])
        assert code == 2 and expected in err, (argv, err)


def test_assigned_parts_ban_only_themselves_outside_the_object():
    # PR #19 のレビュー: 割り当てていない部位まで「外に描かない」と書いて、--arms keep などと食い違っていた
    from src.shape import objects

    spec = apply_details(build_object_spec("ソファ", arms="keep", legs="keep"), parts={"arms": "肘掛け"})
    assert "no human arms or hands" in objects.limb_text(spec, "arms")[1]
    assert "shoes" not in objects.limb_text(spec, "arms")[1]
    assert objects.limb_text(spec, "legs") == objects._LIMB_TEXT["keep"]       # 脚は --legs keep のまま
    prompt = _preview(["--badge", "63", "--object", "ソファ", "--arms", "keep", "--part", "torso=背もたれ"])[
        "subjects"][0]["prompt"]
    assert "Assigned body parts (torso)" in prompt and "no human body part" not in prompt

    # 割り当てた耳・尾には、元の keep / integrate の説明を英語でも使わない
    both = apply_details(build_object_spec("ベッド"), parts={"ears": "枕", "tail": "毛布"})
    ja, en = objects.appendage_text(both)
    assert "keep their original form" not in en and "\"枕\"" in en and "\"毛布\"" in en
    one = apply_details(build_object_spec("ベッド", appendages="integrate"), parts={"tail": "毛布"})
    ja, en = objects.appendage_text(one)
    assert en.startswith("Tail: they become") and "Ears: merged into the object" in en and "耳は物の表面へ統合し" in ja


def test_single_object_reference_counts_an_omitted_subject_as_the_first():
    import io

    from PIL import Image

    from src.pipeline import input_images

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buffer, format="PNG")
    png = buffer.getvalue()
    try:
        input_images.resolve(
            [{"role": "object", "object_key": key, "provenance": "own_photo", **extra}
             for key, extra in (("a", {}), ("b", {"subject": 1}))],
            locate=None, fetch=lambda key: png)
    except ValueError as err:
        assert "1 体目のキャラクターに 1 枚まで" in str(err), err
    else:
        raise AssertionError("省略と subject: 1 の 2 枚を通した")


# ── #18 表情と改稿の上書き ─────────────────────────────────────────────


def test_expression_replaces_the_calm_face_rule():
    prompt = _preview(["--badge", "63", "--object", "ソファ", "--expression", "困り眉でおちょくりながら甘やかす"])[
        "subjects"][0]["prompt"]
    assert "[表情の指定]\n- 困り眉でおちょくりながら甘やかす" in prompt
    assert "表情は [表情の指定] に従う（穏やかか楽しげに限らない）" in prompt and "穏やかか楽しげにする" not in prompt
    assert "全年齢向け" in prompt and "痛み・損傷・流血" in prompt
    code, _, err = _run(["--badge", "63", "--object", "ソファ", "--face", "none", "--expression", "笑顔", "--dry-run"])
    assert code == 2 and "--face none と --expression" in err

    character = {"name_ja": "x", "appearance_details": [], "tails": [], "palette": []}
    spec = cues.apply(apply_details(build_object_spec("ソファ"), expression="余裕のある温かい微笑み"))
    inspection = correction_generator._object_inspection_prompt(character, spec, {}, False, False, False)
    assert "表情の指定: 余裕のある温かい微笑み" in inspection and "「表情: 〜」" in inspection
    assert correction_generator.retry_issues({**_EMPTY, "violations": ["表情: 微笑んでいない"]}) == []


def test_iterate_overrides_replace_or_clear_the_drawing_settings_and_record_them():
    previous = ["--badge", "26", "--object", "ベッド", "--arms", "keep", "--extra=枕を添える", "--part=legs=脚板"]
    argv, record = tools.apply_changes(previous, {"arms": "hide", "extra": "", "parts": {"arms": "枕"},
                                                  "expression": "困り眉"})
    assert argv == ["--badge", "26", "--object", "ベッド", "--arms=hide", "--part=arms=枕", "--expression=困り眉"]
    assert record == {"arms": {"before": "keep", "after": "hide"}, "extra": {"before": "枕を添える", "after": None},
                      "parts": {"before": {"legs": "脚板"}, "after": {"arms": "枕"}},
                      "expression": {"before": "", "after": "困り眉"}}
    for bad in ({"object": "ソファ"}, {"mode": 4}, {"layout": "sequence"}):
        try:
            tools.apply_changes(previous, bad)
        except ValueError as err:
            assert "変えられない" in str(err)
        else:
            raise AssertionError(bad)

    # 合同は、何体目かを添えてその子の分だけ上書きする
    joint = ["--joint=26:ベッド,63:ソファ", "--work", "NumberTales"]
    argv, record = tools.apply_changes(joint, {}, [{"index": 2, "parts": {"arms": "肘掛け"}, "expression": "微笑み"}])
    (subjects,) = [item for item in argv if item.startswith("--subjects=")]
    assert json.loads(subjects.split("=", 1)[1]) == [
        {"id": "26", "object": "ベッド"},
        {"id": "63", "object": "ソファ", "parts": {"arms": "肘掛け"}, "expression": "微笑み"}]
    assert record["subjects[2].parts"] == {"before": None, "after": {"arms": "肘掛け"}}
    try:
        tools.apply_changes(["--badge", "26", "--mode", "4"], {}, [{"index": 1, "expression": "x"}])
    except ValueError as err:
        assert "合同の実行" in str(err)
    else:
        raise AssertionError("単体の実行に subjects の上書きは使えない")

    # 上書きは dry_run に「前回 → 今回」で出る
    shown = _preview(["--badge", "26", "--object", "ベッド", "--overrides", json.dumps(record, ensure_ascii=False)])
    assert shown["overrides"]["subjects[2].expression"] == {"before": None, "after": "微笑み"}


# ── #13 合同の物品化 ─────────────────────────────────────────────────


def test_joint_mixes_objects_and_shapes_with_settings_per_character():
    items = [{"id": "26", "object": "ベッド", "tail_layout": "ヘッドボードの左右から 3 本ずつ"},
             {"id": "63", "object": "ソファ", "parts": {"arms": "肘掛け"}, "expression": "余裕のある温かい微笑み"},
             {"id": "57", "mode": 4}]
    preview = _preview(["--subjects", json.dumps(items, ensure_ascii=False), "--composition", "scene",
                        "--scene", "寝室。ベッドの足元にソファ、その上に球"])
    assert [subject["shape"] for subject in preview["subjects"]] == ["物品化「ベッド」", "物品化「ソファ」", "Mode 04 真球"]
    assert preview["subjects"][1]["parts"] == {"arms": "肘掛け"}
    joint = preview["joint_preview"]["prompt"]
    for expected in ("形を変えた 3 体のキャラクター", "[変形後の姿: 物品化「ベッド」]", "[変形後の形状: Mode 04 真球",
                     "ヘッドボードの左右から 3 本ずつ", "ソファの「肘掛け」になる", "[表情の指定]\n- 余裕のある温かい微笑み",
                     "キャラクターごとの [表情の指定] に従い", "3 体を、[場面] の中に溶け込ませて描く"):
        assert expected in joint, expected

    for argv, expected in (
        (["--joint", "26:ベッド,63:ソファ", "--part", "arms=x"], "--subjects でキャラクターごとに"),
        (["--subjects", '[{"id": "26", "object": "ベッド", "wings": 2}, {"id": "63", "mode": 4}]'], "wings"),
        (["--subjects", '[{"id": "26", "object": "ベッド", "mode": 4}, {"id": "63", "mode": 4}]'], "どちらか一方"),
        (["--subjects", '[{"id": "26", "mode": 4, "face": "none"}, {"id": "63", "mode": 4}]'], "face は物品化"),
        (["--joint", "26:ベッド,63:ソファ", "--states", "a", "--subjects", "[]"], "どちらか一方"),
    ):
        code, _, err = _run(argv + ["--dry-run"])
        assert code == 2 and expected in err, (argv, err[-300:])


def test_joint_object_reference_goes_only_to_its_owner():
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        shape_pipeline_original = shape_pipeline.references_dir
        shape_pipeline.references_dir = lambda: Path(tmp)
        try:
            image = Path(tmp) / "sofa.png"
            Image.new("RGB", (64, 64), "white").save(image)
            spec = [{"role": "object", "path": str(image), "provenance": "own_photo", "subject": 2}]
            preview = _preview(["--joint", "26:ベッド,63:ソファ", "--images", json.dumps(spec)])
            roles = [[ref["role"] for ref in subject["references"]] for subject in preview["subjects"]]
            assert not any("変形先の参考" in role for role in roles[0])
            assert any(role.startswith("変形先の参考") for role in roles[1])
            attachments = [item["role"] for item in preview["joint_preview"]["attachments"]]
            assert any(role.startswith("変形先の参考") and role.endswith("（63(ムツミ)）") for role in attachments)
            # 清書のプロンプトでも、参考画像に合わせるのはソファになる 63 だけ（PR #19 のレビュー）
            bed, sofa = preview["joint_preview"]["prompt"].split("===== 2 体目")
            assert "「変形先の参考」の画像に合わせる" not in bed and "「変形先の参考」の画像に合わせる" in sofa
            for bad, expected in (({"subject": 1}, "物品化するキャラクター"), ({"subject": None}, "subject")):
                wrong = [{**spec[0], **bad}]
                code, _, err = _run(["--joint", "26:4,63:ソファ", "--images", json.dumps(wrong), "--dry-run"])
                assert code == 2 and expected in err, (bad, err[-200:])
        finally:
            shape_pipeline.references_dir = shape_pipeline_original


def test_connector_turns_parts_and_subjects_into_arguments():
    assert tools.build_argv({"badge": "63", "object": "ソファ", "parts": {"arms": "肘掛け", "legs": None},
                             "expression": "", "tail_layout": "左右"}) == [
        "--badge=63", "--object=ソファ", "--part=arms=肘掛け", "--tail-layout=左右"]
    # id・形状・物・状態だけなら短い --joint、ほかの項目があれば --subjects
    assert tools.build_argv({"subjects": [{"id": "26", "object": "ベッド", "mode": None, "parts": None},
                                          {"id": "63", "mode": 4}]}) == ["--joint=26:ベッド,63:4"]
    (argv,) = tools.build_argv({"subjects": [{"id": "26", "object": "ベッド", "parts": {"arms": "枕", "tail": None}},
                                             {"id": "63", "mode": 4, "expression": ""}]})
    assert json.loads(argv.split("=", 1)[1]) == [{"id": "26", "object": "ベッド", "parts": {"arms": "枕"}},
                                                 {"id": "63", "mode": 4}]


def test_rereview_findings_on_scene_tails_joint_sizes_mixed_rules_and_subject_values():
    # PR #19 の再レビュー: 場面で尾を手がかりに選ばなければ、尾の配置を自動で足さない
    hidden = _preview(["--badge", "26", "--object", "ベッド", "--composition", "scene", "--scene", "家具に一部が隠れている",
                       "--cues", "face,palette"])["subjects"][0]["prompt"]
    assert "[尾の配置]" not in hidden
    shown = _preview(["--badge", "26", "--object", "ベッド", "--composition", "scene", "--scene", "家具に一部が隠れている",
                      "--cues", "face,tail"])["subjects"][0]["prompt"]
    assert "[尾の配置]" in shown

    # 合同の場面の清書は、形状の寸法を比率だけにする。混在のときは、衣装と素材の決まりを子ごとに分ける
    joint = _preview(["--joint", "26:ベッド,63:4", "--composition", "scene", "--scene", "カードの山に同じ大きさで混ぜる"])
    prompt = joint["joint_preview"]["prompt"]
    assert "絵の中での大きさは [場面] に従う" in prompt and "cm）" not in prompt.split("Mode 04")[1].split("=====")[0]
    assert "形状の子は衣装を着たまま形状の面に沿わせ、物になった子は衣装を色と柄として物の表面に移す" in prompt
    assert "- 痛み・損傷・流血・破れた衣装の表現は入れない。衣装は着たまま形状の面に沿わせる。" not in prompt
    showcase = _preview(["--joint", "26:4,63:4"])["joint_preview"]["prompt"]
    assert "cm）" in showcase                                    # 並べる構図では、これまでどおり cm も書く

    # --subjects の値も CLI と同じ選択肢で確かめ、トレースバックでなく指定の誤りとして返す
    for item, expected in (({"arms": "extend"}, "arms は"), ({"mode": 99}, "mode は 0〜"), ({"parts": "肘掛け"}, "parts は")):
        bad = json.dumps([{"id": "26", "mode": 4, **item}, {"id": "63", "mode": 4}], ensure_ascii=False)
        code, _, err = _run(["--subjects", bad, "--dry-run"])
        assert code == 2 and expected in err, (item, err[-200:])

    # --subjects をファイルで渡しても、記録する argv には読み込んだ中身を残す（改稿でファイルを読み直さない）
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "subjects.json"
        file.write_text('[{"id": "26", "object": "ベッド"}, {"id": "63", "mode": 4}]', encoding="utf-8")
        plan = shape_pipeline.build_plan(shape_pipeline.parse_args(["--subjects", str(file)]), ["--subjects", str(file)])
    assert plan.argv == ['--subjects=[{"id": "26", "object": "ベッド"}, {"id": "63", "mode": 4}]']


# ── 自然文 ──────────────────────────────────────────────────────────


def test_natural_request_reads_objects_parts_expression_and_tail_layout():
    def ask(prompt, images):
        assert "subjects[].parts" in prompt and "arms=腕" in prompt
        return {"subjects": [{"character": "63", "mode": None, "object": "ソファ",
                              "parts": {"arms": "肘掛け", "wings": "x"}, "expression": "困り眉で甘やかす",
                              "tail_layout": "背もたれの左右から 3 本ずつ"}], "layout": "sequence"}

    parsed = natural_parser.parse_request("63をソファにして。肘掛けが腕", ask)
    assert "--object=ソファ" in parsed["argv"] and "--part=arms=肘掛け" in parsed["argv"]
    assert "--expression=困り眉で甘やかす" in parsed["argv"] and "--layout" not in parsed["argv"]
    assert not any("wings" in item for item in parsed["argv"])
    (subject,) = parsed["interpretation"]["subjects"]
    assert subject["shape"] == "物品化「ソファ」" and subject["parts"] == {"arms": "肘掛け"}

    def ask_joint(prompt, images):
        return {"subjects": [{"character": "26", "object": "ベッド"}, {"character": "63", "mode": 4}],
                "composition": "scene", "scene": "寝室"}

    joint = natural_parser.parse_request("26はベッド、63は球で寝室に", ask_joint)
    (items,) = [arg for arg in joint["argv"] if arg.startswith("--subjects=")]
    assert [{k: v for k, v in item.items() if k != "id"} for item in json.loads(items.split("=", 1)[1])] == [
        {"object": "ベッド"}, {"mode": 4}]
    assert "--composition=scene" in joint["argv"]
    shape_pipeline.build_plan(shape_pipeline.parse_args(joint["argv"]))       # そのまま計画を立てられる


if __name__ == "__main__":
    from _runner import run_module_tests

    run_module_tests(globals())
