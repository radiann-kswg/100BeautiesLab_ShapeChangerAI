"""キャラクターデータの読み取りと AI 利用ゲートの回帰テスト。

    python tests/test_dataset_gate.py
    python -m pytest tests/

合成レコードでゲートの規則を、実 manifest で許可・拒否レコードの扱いを確認する。
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.utils import dataset  # noqa: E402
from src.pipeline.natural_parser import parse_request  # noqa: E402


def test_gate_is_fail_closed():
    assert dataset.generation_gate({"ai_training": {"allowed": True, "reason": "ok"}})["allowed"] is True
    assert dataset.generation_gate({"ai_training": {"allowed": False, "reason": "AI_Optout"}})["allowed"] is False
    # 欠落・不明・真偽値以外は許可しない
    assert dataset.generation_gate({})["allowed"] is False
    assert dataset.generation_gate(None)["allowed"] is False
    assert dataset.generation_gate({"ai_training": {"allowed": "true"}})["allowed"] is False


def test_find_allowed_character_by_badge_and_name():
    izuna = dataset.find_character(badge=57)
    assert izuna["work_key"] == "#Works_NumberTales" and dataset.character_slug(izuna) == "NumberTales-57"
    scoped = dataset.find_character(badge="57", work_key="NumberTales")   # 作品キーは表記ゆれを許す
    assert dataset.character_slug(scoped) == "NumberTales-57"
    alt = dataset.find_character(badge="2B")       # Num_Badge → Num "2-alt"
    assert dataset.identity_label(alt) == "2-alt"
    # 2026-11-19 の上流で #DB_Regioministrators が許可され、スフィリアは 2 レコードになった。名前だけでは絞れない
    sphiria = dataset.find_character(badge="SCG-ENE")
    assert dataset.character_slug(sphiria) == "SinisterChangingGirls-ENE"


def test_characters_are_found_by_their_index_badge():
    # バッジは作品別 db_type.json の $IndexDef.$badge の宣言どおり（Num_Badge / 辞書の Beast_Badge / 方位そのまま）
    mouse = dataset.find_character(badge="EZ1", work_key="ShauErRiders")
    assert dataset.character_slug(mouse) == "ShauErRiders-Mouse" and dataset.full_badge(mouse) == "SAR-EZ1"
    # 作品コード付きなら作品の指定は要らない。大文字小文字は問わない
    for badge, slug in (("sar-ez1", "ShauErRiders-Mouse"), ("NTS-2B", "NumberTales-2-alt"),
                        ("SCG-ENE", "SinisterChangingGirls-ENE"), ("NTS-57", "NumberTales-57")):
        assert dataset.character_slug(dataset.find_character(badge=badge)) == slug
    # 番号と作品内の識別子も引き続き使える（ハイフン入りの番号を作品コードと取り違えない）
    assert dataset.character_slug(dataset.find_character(badge="2-alt")) == "NumberTales-2-alt"
    assert dataset.character_slug(dataset.find_character(badge="Mouse", work_key="ShauErRiders")) == "ShauErRiders-Mouse"
    assert dataset.character_slug(dataset.find_any("SAR-EZ4")) == "ShauErRiders-Rabbit"
    # 許可されたキャラクターは全員、作品コード付きのバッジ 1 語で本人に届く
    # 識別子 "W" は DB をまたいで重なる。バッジ "W" は #DB_Primary、"AW" は #DB_Regioministrators
    assert dataset.find_character(badge="SCG-W")["db_key"] == "#DB_Primary"
    assert dataset.find_character(badge="SCG-AW")["db_key"] == "#DB_Regioministrators"
    by_badge: dict[str, list[dict]] = {}
    for record in dataset.get_characters():
        by_badge.setdefault(dataset.full_badge(record), []).append(record)
    for badge, records in by_badge.items():
        if len(records) == 1:
            found = dataset.find_character(badge=badge)
            assert dataset.character_slug(found) == dataset.character_slug(records[0]), badge
            continue
        # 上流で同じ索引を持つ別 DB のレコード（運命線探偵のカード #DB_Primary とその持ち主 #DB_PrimaryDealer の
        # FLI-D79 / D80。2026-12-05 に持ち主の DB が AI_Optout: null で許可された）は、推測で選ばず複数該当で止め、
        # 作品を添えた名前で本人に届く
        assert len({r["work_key"] for r in records}) == 1 and len({r["db_key"] for r in records}) == len(records), badge
        try:
            dataset.find_character(badge=badge)
        except dataset.CharacterLookupError as err:
            assert "複数のキャラクターが該当" in str(err), badge
        else:
            raise AssertionError(f"{badge} が 1 件に決まった")
        for record in records:
            found = dataset.find_character(name=dataset.display_name(record), work_key=record["work_key"])
            assert (found["db_key"], found["id"]) == (record["db_key"], record["id"]), badge
            # 自然文の依頼を引数に変えても本人に届く（単体は --name と --work、合同は --subjects の id と --work）
            _assert_natural_round_trip(record)


def test_badge_omits_a_series_already_in_the_number():
    # 上流 tests/graph.badge.test.js と同じ例。汎用オートマトンの実際の宣言で確かめる
    for series, num, badge in (("40", 4001, "4001"), ("40", "40106", "40106"), ("45", "4511", "4511"),
                               ("74x", "181", "74x181"), ("K155", "ID1", "K155ID1"), ("40", None, "40")):
        record = {"work_key": "#Works_UnauthedLogica", "db_key": "#DB_Mobs7274",
                  "data": {"Logic": {"LogicSeries": series, "Num": num}}}
        assert dataset.record_badge(record) == badge


def test_index_def_is_chosen_by_exact_name_then_longest_prefix_then_work_default():
    # 上流 lib/graph/graph-model.js の resolveIndexDef() と同じ順（宣言順には依らない）
    types = {"$IndexDef": {"hashTag": "Model"}, "$IndexDef_Mobs*": {"hashTag": "Logic"},
             "$IndexDef_Mobs72*": {"hashTag": "Logic72"}, "$IndexDef_Mobs755": {"hashTag": "Logic755"},
             "$IndexDef_*": {"hashTag": "Never"}}
    for db_key, root in (("#DB_Mobs755", "Logic755"), ("#DB_Mobs7274", "Logic72"), ("#DB_Mobs", "Logic"),
                         ("#DB_MobsX", "Logic"), ("#DB_PrimaryMobs", "Model"), ("#DB_Primary", "Model"),
                         (None, "Model")):
        assert dataset.resolve_index_def(types, db_key)["hashTag"] == root, db_key
    assert dataset.resolve_index_def({}, "#DB_Primary") == {}


def _argv_value(argv: list[str], flag: str) -> str | None:
    return argv[argv.index(flag) + 1] if flag in argv else None


def _assert_natural_round_trip(record: dict) -> None:
    key = (record["work_key"], record["db_key"], record["id"])
    name = dataset.display_name(record)
    single = parse_request(f"{name} を真球に", ask=lambda *_: {"subjects": [{"character": name, "mode": 4}]},
                           work_key=record["work_key"])["argv"]
    work = _argv_value(single, "--work")
    if "--badge" in single:
        found = dataset.find_character(badge=_argv_value(single, "--badge"), work_key=work)
    else:
        found = dataset.find_character(name=_argv_value(single, "--name"), work_key=work)
    assert (found["work_key"], found["db_key"], found["id"]) == key, single
    # 合同の相手は別作品のキャラクター（作品コード付きのバッジで指す）
    joint = parse_request(f"{name} と 57 を真球に", ask=lambda *_: {"subjects": [
        {"character": name, "mode": 4}, {"character": "NTS-57", "mode": 4}]}, work_key=record["work_key"])["argv"]
    items = json.loads(next(arg for arg in joint if arg.startswith("--subjects=")).split("=", 1)[1])
    hits = [dataset.find_any(str(item["id"]), _argv_value(joint, "--work")) for item in items]
    assert (hits[0]["work_key"], hits[0]["db_key"], hits[0]["id"]) == key, joint
    assert dataset.character_slug(hits[1]) == "NumberTales-57", joint


def test_natural_parser_preserves_the_full_badge_when_building_arguments():
    original = dataset.find_any("SCG-AW")
    parsed = parse_request(
        "SCG-AW を真球に",
        ask=lambda *_: {"subjects": [{"character": "SCG-AW", "mode": 4}]},
    )
    badge = parsed["argv"][parsed["argv"].index("--badge") + 1]
    work = parsed["argv"][parsed["argv"].index("--work") + 1]
    resolved = dataset.find_character(badge=badge, work_key=work)
    assert badge == "SCG-AW"
    assert resolved["db_key"] == original["db_key"] == "#DB_Regioministrators"


def test_denied_and_ambiguous_lookups_do_not_return_records():
    denied = [r for r in dataset.load_manifest()
              if dataset.is_character(r) and not dataset.generation_gate(r)["allowed"]]
    assert denied, "拒否設定のレコードが manifest にある前提"
    target = next(r for r in denied if (r.get("data") or {}).get("Name_JP"))
    name = str(target["data"]["Name_JP"]).split("\n")[0]
    for query in (dict(name=name, work_key=target["work_key"]), dict(name="扇"), dict(name="スフィリア"), dict(badge="no-such-badge")):
        try:
            dataset.find_character(**query)
        except dataset.CharacterLookupError:
            continue
        raise AssertionError(f"特定できないはずの検索が通った: {query}")
    listed = {id(r) for r in dataset.get_characters()}
    assert not any(id(r) in listed for r in denied)


def test_summary_and_references_use_only_the_target_character():
    izuna = dataset.find_character(badge=57)
    summary = dataset.summarize_character(izuna)
    assert summary["form"] == "humanoid" and summary["height_cm"] == 152.0
    assert any("7 tails" in line for line in summary["tails"])
    assert any("57" in line for line in summary["appearance_details"])
    refs = dataset.collect_reference_images(izuna, summary["form"])
    data_root = (dataset.creations_db_root() / "data").resolve()
    assert 1 <= len(refs) <= 4
    for ref in refs:
        assert ref["path"].is_file() and data_root in ref["path"].parents
        assert "NTS-57" in ref["path"].name          # 本人の画像だけ
    # 形態データの無い作品でも要約できる。身長の複数値は先頭の数値を採る
    sphiria = dataset.summarize_character(dataset.find_character(badge="SCG-ENE"))
    assert sphiria["form"] is None and sphiria["height_cm"] == 159.0
    # 文章の設定があるかどうかは原典の更新で変わるので、合成レコードで確かめる
    assert not dataset.summarize_character({"data": {}})["has_text_design"]
    assert dataset.summarize_character({"ai_hints": {"common": {}}})["has_text_design"]
    muna = dataset.find_character(badge=67)
    assert dataset.resolve_height_cm(muna) == (145.0, "通常時")
    # 拒否設定のレコードには参照画像を返さない
    assert dataset.collect_reference_images({**izuna, "ai_training": {"allowed": False}}, "humanoid") == []


def test_tails_unit_reference_says_it_is_drawn_from_behind():
    # 尾の部位図は背面から見た図（User 2026-12-07）。役割にその向きと、画面の右が本人の右であることを書く。
    # 役割は生成・検査・観察の添付ラベルにそのまま使われる
    trinitia = dataset.find_character(badge=333)
    refs = dataset.collect_reference_images(trinitia, "humanoid")
    tails = [ref for ref in refs if "/attr/tailsUnit/" in ref["rel"]]
    assert tails, [ref["rel"] for ref in refs]
    assert all(ref["role"] == dataset.TAILS_UNIT_ROLE for ref in tails)
    assert "背面から見た" in dataset.TAILS_UNIT_ROLE and "画面の右が本人の右" in dataset.TAILS_UNIT_ROLE
    # 背面の図では左右が逆、という既存の左右の決まりと食い違わない
    from src.pipeline.prompt_builder import SIDE_RULE
    assert "背面から見た図では逆になる" in SIDE_RULE[0]
    assert all("背面" not in ref["role"] for ref in refs if ref not in tails)


def test_illustrations_shared_with_other_characters_are_not_used_as_references():
    # 2 周年のイラストには 2(ツグ) とバイナが、sphericateDay の絵には 20 とバイナが写る。誰がどこにいるかを
    # 伝えられないので、本人だけの画像があるうちは使わない
    shared = dataset.group_illustrations()
    assert any(rel.endswith("art_numbertalesAniv2nd.png") for rel in shared)
    assert not any("/concept/" in rel or "/attr/" in rel for rel in shared)     # 設定画と部位図は数えない
    for badge, form in (("2B", "humanoid"), ("2B", "corefolder"), ("20", "corefolder"), ("2", "humanoid")):
        refs = dataset.collect_reference_images(dataset.find_character(badge=badge), form)
        assert refs and not any(ref["rel"] in shared for ref in refs), (badge, form)
    # 一緒に写る絵しか無いときは、役割にその旨を書いて渡す
    izuna = dataset.find_character(badge=57)
    solo = dataset.collect_reference_images(izuna, "humanoid")
    original = dataset.group_illustrations
    dataset.group_illustrations = lambda: frozenset(ref["rel"] for ref in solo)
    try:
        only_group = dataset.collect_reference_images(izuna, "humanoid")
    finally:
        dataset.group_illustrations = original
    assert [ref["rel"] for ref in only_group] == [ref["rel"] for ref in solo]
    assert all("ほかのキャラクターも一緒に写る" in ref["role"] and "57(イズナ)" in ref["role"] for ref in only_group)


def test_structurally_resynced_tags_override_older_form_descriptions():
    record = {"ai_hints": {"common": {
        "identity_tags": ["fox", "TODO: ear type"],
        "silhouette_features": ["small", " todo: silhouette"],
        "immutable_traits": ["keep tail count", "TODO: constraints"],
    }, "forms": {"humanoid": {
        "ai_tags": ["new coat", "TODO: outfit"],
        "silhouette_notes": {"body_description": ["old jacket", "TODO: body"],
                             "attached_items": ["old hat", "TODO: items"]},
        "outfit_features": ["old boots", "TODO: clothes"],
        "negative_keywords": ["wrong limbs", " NEW COAT ", "TODO: negatives"],
        "negative_visuals": ["other form outfit", "new coat"],
    }}}}
    summary = dataset.summarize_character(record, "humanoid")
    assert summary["form_features"] == ["new coat"]
    assert summary["negative_keywords"] == ["wrong limbs", "other form outfit"]
    assert summary["attached_items"] == []
    assert summary["identity_tags"] == ["fox"]
    assert summary["silhouette_features"] == ["small"]
    assert summary["immutable_constraints"] == ["keep tail count"]
    assert record["ai_hints"]["common"]["identity_tags"] == ["fox", "TODO: ear type"]
    assert record["ai_hints"]["forms"]["humanoid"]["ai_tags"] == ["new coat", "TODO: outfit"]
    del record["ai_hints"]["forms"]["humanoid"]["ai_tags"]
    assert dataset.summarize_character(record, "humanoid")["form_features"] == ["old jacket", "old boots"]
    assert dataset.summarize_character(record, "humanoid")["attached_items"] == ["old hat"]
    izuna = dataset.summarize_character(dataset.find_character(badge=57), "humanoid")
    assert "long olive-green skirt" in izuna["form_features"]
    assert "orange shorts" not in izuna["form_features"]
    assert "amber eyes" not in izuna["form_features"]
    one = dataset.summarize_character(dataset.find_character(badge=1), "humanoid")
    assert "light pink hooded top" in one["form_features"]
    assert "light pink hooded top" not in one["negative_keywords"]


def test_palette_notes_and_character_relative_sides_survive_summary():
    record = {"data": {
        "AppearanceDetail": [{"BodyPart": ["#BodyPart_Chest"], "Laterality": "#Lat_Left",
                              "Attrs": [{"value_EN": "number mark"}]}],
        "ColorPalette": [
            {"Hex": "#FFFFFF", "AppliesTo": ["#BodyPart_Hair"], "Note_EN": "clips only"},
            {"Hex": "#000000", "Formation": "humanoid", "Note_EN": "not this form"},
            {"Hex": "#FF0000", "Note_JP": "髪飾りだけ"},
        ],
    }}
    summary = dataset.summarize_character(record)
    assert "character's Left" in summary["appearance_details"][0]
    assert len(summary["palette"]) == 2
    assert "clips only" in summary["palette"][0]
    assert "髪飾りだけ" in summary["palette"][1]


def test_normal_state_is_drawn_and_counted_by_default():
    summary = dataset.summarize_character({"data": {"AppearanceDetail": [
        {"Formation": "normal", "BodyPart": ["#BodyPart_Tail"], "Attrs": [
            {"value_EN": "snake tail"}, {"AttrLabel": "#DesignAttr_Count", "value_Num": 1}]},
        {"Formation": "beasted", "BodyPart": ["#BodyPart_Tail"], "Attrs": [
            {"value_EN": "giant tail"}, {"AttrLabel": "#DesignAttr_Count", "value_Num": 3}]},
    ]}})
    normal, beasted = summary["appearance_details"]
    assert normal == "Tail: snake tail; count: 1"                     # 獣化前は通常の項目
    assert beasted.startswith("[別状態 beasted")
    assert summary["tail_count"] == 1


def test_shape_codes_counts_notes_and_story_states_reach_the_summary():
    record = {"data": {"AppearanceDetail": [
        {"BodyPart": ["#BodyPart_Ear"], "Attrs": [
            {"AttrLabel": "#DesignAttr_Ear", "vdict_EarShapeType": "#EarShapeType_Mouse",
             "about_EN": "large and round"}]},
        {"BodyPart": ["#BodyPart_Tail"], "Note_EN": "usual uniform", "Attrs": [
            {"AttrLabel": "#DesignAttr_Shape", "vdict_TailShapeType": "#TailShapeType_Mouse"},
            {"AttrLabel": "#DesignAttr_Count", "value_Num": 1}]},
        {"BodyPart": ["#BodyPart_Wing"], "Attrs": [{"AttrLabel": "#DesignAttr_Count", "value_Num": 2}]},
        {"Formation": "beforeChange", "BodyPart": ["#BodyPart_Eye"], "Attrs": [{"value_EN": "orange"}]},
        {"Formation": "afterChanged", "BodyPart": ["#BodyPart_Tail"], "Attrs": [
            {"value_EN": "many tails"}, {"AttrLabel": "#DesignAttr_Count", "value_Num": 9}]},
        {"Formation": "corefolder", "BodyPart": ["#BodyPart_Eye"], "Attrs": [{"value_EN": "other form"}]},
    ]}}
    summary = dataset.summarize_character(record)
    ears, tail, wing, before, after = summary["appearance_details"]   # 別形態の項目は入らない
    assert ears == "Ear: Mouse (large and round)"
    assert tail == "Tail: Mouse; count: 1 (usual uniform)"
    assert wing == "Wing: count: 2"
    assert before == "Eye: orange"                                    # 既定の状態は通常の項目
    assert after.startswith("[別状態 afterChanged") and "many tails" in after
    assert summary["tail_count"] == 1                                 # 翼の本数と別状態の尾は数えない
    # 実データ: 獣爾騎兵は耳・尾を辞書コードと本数で、豹変系女子は豹変前後を Formation で持つ
    mouse = dataset.summarize_character(dataset.find_character(badge="Mouse", work_key="ShauErRiders"))
    assert mouse["tail_count"] == 1
    assert any("Mouse (large and round)" in line for line in mouse["appearance_details"])
    runo = dataset.summarize_character(dataset.find_character(badge="E", work_key="SinisterChangingGirls"))
    assert any(line.startswith("Eye") and "reddish orange" in line for line in runo["appearance_details"])
    fox = [line for line in runo["appearance_details"] if "Fox" in line]
    assert fox and all(line.startswith("[別状態 afterChanged") for line in fox)
    assert runo["tail_count"] is None                                 # 豹変後の尾は既定の本数にしない
    assert dataset.summarize_character(dataset.find_character(badge=57))["tail_count"] == 7   # TailsUnit が優先


def test_only_usual_costume_reaches_the_summary():
    def entry(costume, text):
        return {"Formation": "humanoid", "Costume": costume, "DesignElement": "#Element_CostumeItem",
                "Attrs": [{"AttrLabel": "#DesignAttr_Overview", "value_EN": text},
                          {"AttrLabel": "#DesignAttr_Color", "value_EN": "dark"}]}
    tags = ["pink vest (usual outfit)", "red uniform (idol outfit)", "long ponytail"]
    record = {
        "data": {"AppearanceDetail": [entry("usual", "pink vest (usual outfit)"),
                                      entry("idol", "red uniform (idol outfit)"), entry(None, "long ponytail")]},
        "ai_hints": {"common": {"identity_tags": list(tags)},
                     "forms": {"humanoid": {"ai_tags": list(tags), "prompt_export": ", ".join(tags)}}},
        "images": {"corefolder": ["a/emstk_corefolderNTS-61-1.png", "a/emstk_corefolderNTS-61-idol1.png"]},
        "preferred_reference_images": {"common": {"design_sheet": "a/chr-dsgn-alt_wipNTS-61-idol.png"}},
    }
    result = dataset._usual_costume_only(record, "emstk_corefolderNTS-61-idol1 chr-dsgn-alt_wipNTS-61-idol")
    assert [e["Costume"] for e in result["data"]["AppearanceDetail"]] == ["usual", None]
    assert result["ai_hints"]["common"]["identity_tags"] == ["pink vest (usual outfit)", "long ponytail"]
    assert result["ai_hints"]["forms"]["humanoid"] == {"ai_tags": ["pink vest (usual outfit)", "long ponytail"],
                                                        "prompt_export": ""}
    assert result["images"] == {"corefolder": ["a/emstk_corefolderNTS-61-1.png"]}
    assert result["preferred_reference_images"] == {"common": {}}
    assert len(record["data"]["AppearanceDetail"]) == 3          # 元のレコードは変えない
    # 衣装の印が無いレコードはそのまま返す。data が辞書でないレコード（辞書・型定義）でも落ちない
    plain = {"data": {"AppearanceDetail": [entry(None, "long ponytail")]}}
    assert dataset._usual_costume_only(plain) is plain
    assert dataset._usual_costume_only({"data": []}) == {"data": []}


def test_excluded_costume_is_absent_from_real_manifest():
    # NumberTales 61 のアイドル衣装は AI に渡さない（記述も画像も）。35 と 60 は通常衣装だけを描く
    for badge, marks in (("61", ("idol outfit",)), ("35", ("(miko)",)), ("60", ("otaku outfit",))):
        record = dataset.find_character(badge=badge)
        summary = json.dumps(dataset.summarize_character(record, "humanoid"), ensure_ascii=False)
        assert not any(mark in summary for mark in marks), (badge, marks)
        assert not any(dataset.is_ai_excluded_image(ref["rel"])
                       for form in dataset.FORMS for ref in dataset.collect_reference_images(record, form))
    roi = dataset.find_character(badge="61")
    assert "idol" not in json.dumps([roi.get("images"), roi.get("preferred_reference_images")])


def test_state_and_costume_are_chosen_by_db_name_or_given_as_free_text():
    kamitsu = dataset.find_character(badge="SAR-EZ6")
    default, beast = dataset.summarize_character(kamitsu), dataset.summarize_character(kamitsu, state="beasted")
    assert default["states"] == ["beasted", "normal"] and default["state"] == "" and default["tail_count"] == 1
    assert beast["state"] == "beasted" and beast["tail_count"] is None       # 尾の本数が無い状態では、本数を照合しない
    assert any(line.startswith("[別状態 beasted") for line in default["appearance_details"])
    assert any(line.startswith("[別状態 normal") for line in beast["appearance_details"])
    assert not any("別状態 beasted" in line for line in beast["appearance_details"])

    satoko = dataset.find_character(badge=35)
    usual, miko = dataset.summarize_character(satoko), dataset.summarize_character(satoko, costume="miko")
    assert usual["costumes"] == ["miko", "usual"] and usual["costume"] == "" and miko["costume"] == "miko"
    text = json.dumps(miko, ensure_ascii=False)
    assert "(miko)" in text and "(usual)" not in text and "only for usual outfit" not in text
    assert "(miko)" not in json.dumps(usual, ensure_ascii=False)

    # 名前に当たらない文は、体型と着用物を変える自由な指定として残る。外せるのは Detachable の品目だけ
    free = dataset.summarize_character(satoko, state="寝起きで  ぼんやり", costume="黒いワンピース")
    assert (free["state"], free["state_note"], free["costume_note"]) == ("", "寝起きで ぼんやり", "黒いワンピース")
    assert free["detachable"] == [] and "(usual)" in json.dumps(free, ensure_ascii=False)
    assert dataset.summarize_character(dataset.find_character(badge=14), "humanoid")["detachable"]

    # 状態の文は、条件付きの値（身長）の選び方にも効く
    muna = dataset.find_character(badge=67)
    assert dataset.summarize_character(muna)["height_cm"] == 145.0
    strong = dataset.summarize_character(muna, state="筋装備時の姿")
    assert (strong["height_cm"], strong["height_note"]) == (190.0, "筋装備時")

    try:        # 第三者がデザインした衣装は、データに現れても選べない
        dataset.summarize_character(dataset.find_character(badge=61), costume="idol")
    except dataset.CharacterLookupError as err:
        assert "AI 向けの利用から外している" in str(err)
    else:
        raise AssertionError("idol を選べてしまった")


def test_scorpion_tails_and_halo_are_described_and_referenced():
    # #78: サソリ型の分節尾が狐の尾に、ヘイローがただの光る輪に寄る。形の作り・節の数・部位図を渡す
    for badge, segments in (("22", 11), ("3x11", 11), ("333", 3)):
        summary = dataset.summarize_character(dataset.find_character(badge=badge))
        tail = summary["tails"][0]
        assert tail.startswith("Scorpion") and f"{segments} segments per tail" in tail and "lower back" not in tail
        halo = [line for line in summary["appearance_details"] if "Halo" in line]
        assert halo and all("documented shape" in line for line in halo)
    trinitia = dataset.find_character(badge=333)
    assert "Braided" in dataset.summarize_character(trinitia)["tails"][0]
    refs = dataset.collect_reference_images(trinitia, "humanoid")
    halo_refs = [ref for ref in refs if "/attr/halo/" in ref["rel"]]
    assert [ref["role"] for ref in halo_refs] == [dataset.HALO_ROLE]
    assert all("NTS-333" in ref["rel"] for ref in refs)           # 本人の部位図だけ
    core = dataset.collect_reference_images(trinitia, "corefolder")
    assert not any("/attr/tailsUnit/" in ref["rel"] for ref in core)
    assert any(ref["role"] == dataset.HALO_ROLE for ref in core)


def test_halo_part_sheet_keeps_a_slot_under_the_image_limit():
    # 全体図だけで上限に届いても、ヘイローの部位図は落とさない（22 のコアフォルダは全体図 4 枚）
    tread = dataset.find_character(badge="3x11")
    for form in ("humanoid", "corefolder"):
        refs = dataset.collect_reference_images(tread, form, max_images=1)
        assert [ref["role"] for ref in refs] == [dataset.HALO_ROLE]
        refs = dataset.collect_reference_images(tread, form, max_images=2)
        assert len(refs) == 2 and refs[-1]["role"] == dataset.HALO_ROLE


def test_fuji_corefolder_reserves_only_eligible_halo_parts():
    from tempfile import TemporaryDirectory
    from unittest.mock import patch

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    )
    key = "#Works_NumberTales"
    prefix = "data/Works_NumberTales/Images/DB_Primary"
    core = [f"{prefix}/corefolder/22/core-{i}.png" for i in range(4)]
    halo = f"{prefix}/attr/halo/valid.png"
    other = f"{prefix}/attr/halo/other-state.png"
    missing = f"{prefix}/attr/halo/missing.png"
    record = {
        "work_key": key, "db_key": "#DB_Primary", "ai_training": {"allowed": True},
        "data": {"Num": 22, "AppearanceDetail": [
            {"DesignElement": "#Element_Halo", "Formation": "corefolder", "img_PNGName": name}
            for name in ("valid", "other-state", "missing")
        ]},
        "images": {"corefolder": [*core, core[0]], "arts": [{"path": other, "form": "beasted"}]},
    }
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        manifest = root / "manifest.jsonl"
        manifest.with_name("image-index.json").write_text(json.dumps({
            "works": {key: {"images": [{"path": rel} for rel in (halo, other, missing)]}},
        }), encoding="utf-8")
        for rel in [*core, halo, other]:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(png)  # 読めない画像は選ばれない
        with (patch.object(dataset, "manifest_path", return_value=manifest),
              patch.object(dataset, "creations_db_root", return_value=root),
              patch.object(dataset, "group_illustrations", return_value=set())):
            for limit in (1, 2, 4):
                refs = dataset.collect_reference_images(record, "corefolder", max_images=limit, state="normal")
                assert [ref["rel"] for ref in refs] == [*core[:limit - 1], halo]
                assert refs[-1]["role"] == dataset.HALO_ROLE


def test_halo_requires_matching_scope_and_index():
    from tempfile import TemporaryDirectory
    from unittest.mock import patch

    key = "#Works_NumberTales"
    own = "data/Works_NumberTales/Images/DB_SemiPrimary/attr/halo/declared.png"
    other = "data/Works_NumberTales/Images/DB_Primary/attr/halo/declared.png"
    record = {
        "work_key": key, "db_key": "#DB_SemiPrimary",
        "ai_training": {"allowed": True},
        "data": {"AppearanceDetail": [{"DesignElement": "#Element_Halo",
                                        "Formation": "humanoid", "img_PNGName": "declared"}]},
    }
    with TemporaryDirectory() as tmp:
        manifest = Path(tmp) / "manifest.jsonl"
        index = manifest.with_name("image-index.json")
        with patch.object(dataset, "manifest_path", return_value=manifest):
            assert dataset._halo_part_paths(record, "humanoid", "") == []
            index.write_text(json.dumps({"works": {key: {"images": [{"path": other}]}}}), encoding="utf-8")
            assert dataset._halo_part_paths(record, "humanoid", "") == []
            index.write_text(json.dumps({"works": {key: {"images": [{"path": own}, {"path": other}]}}}), encoding="utf-8")
            assert dataset._halo_part_paths(record, "humanoid", "") == [own]
            assert dataset._halo_part_paths(record, "corefolder", "") == []
            record["ai_training"]["discouraged"] = True
            assert dataset._halo_part_paths(record, "humanoid", "") == []


def test_unreadable_official_image_is_replaced_before_numbering():
    # 送る直前に外れると「参照N」と添付の番号がずれるので、選ぶ段階で外す
    izuna = dataset.find_character(badge=57)
    before = dataset.collect_reference_images(izuna, "humanoid", max_images=2)
    original = dataset._readable
    dataset._readable = lambda path, *rest: path != before[0]["path"]
    try:
        after = dataset.collect_reference_images(izuna, "humanoid", max_images=2)
    finally:
        dataset._readable = original
    assert after[0]["rel"] == before[1]["rel"] and before[0]["rel"] not in [ref["rel"] for ref in after]


if __name__ == "__main__":
    from _runner import run_module_tests

    run_module_tests(globals())
