"""pipeline/prompt_builder.py — キャラクター要約と形状仕様から生成プロンプトを組み立てる。

AGENTS.md「制作と確認」の手順 2 に対応する: 仕上がりの輪郭、縦横比と厚み、顔の位置、
手足・衣装・付属物の見え方を言葉に落とし、途中経過を描く場合は何が変わるかを指定する。
"""

from __future__ import annotations

import re
from typing import Any

from ..shape import cues as cue_rules
from ..shape import objects
from ..shape.modes import appendage_text, is_sheet, limb_text
from ..utils import content_policy

LAYOUTS = ("single", "sequence", "five-view")

#: レイアウトごとの画像の縦横比（プロバイダ側でサイズへ変換する）。
LAYOUT_ASPECT = {"single": "1:1", "sequence": "3:2", "five-view": "3:2"}


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            result.append(item.strip())
    return result


def _ratio(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _measure(value: float | None, cm: float | None) -> str:
    """"0.7（約 106.4 cm）" の形に整える。"""
    if value is None:
        return "—"
    return f"{_ratio(value)}" + (f"（約 {cm:g} cm）" if cm is not None else "")


def _character_block(character: dict[str, Any]) -> list[str]:
    name = character["name_ja"] + (f" / {character['name_en']}" if character.get("name_en") else "")
    lines = ["[キャラクター（変形前の姿）]", f"- 名前: {name}"]
    if character.get("work_title_ja"):
        lines.append(f"- 作品: {character['work_title_ja']}")
    if character.get("form") == "corefolder":
        lines += [
            "- 変形前の形態: コアフォルダ（丸いクッションのような球体の体に、顔・髪・耳・尾が付く姿）。服を着ておらず、腕も脚も無い。"
            "外見の基準は、参照画像のコアフォルダの姿。人型の姿の服・体型・手足は描かない。",
            "  Before the transformation the character is in corefolder form: a round, cushion-like ball body with"
            " the face, hair, ears and tails attached, wearing no clothes and having no arms or legs. Follow the"
            " corefolder references; never draw the humanoid form's outfit, body or limbs.",
        ]
    elif character.get("form"):
        lines.append(f"- 変形前の形態: {character['form']} form")
    if character.get("height_cm"):
        note = f"（{character['height_note']}）" if character.get("height_note") else ""
        lines.append(f"- 身長: {character['height_cm']:g} cm{note}")
    if character.get("race"):
        lines.append(f"- 種別: {character['race']}")
    features = _unique(
        character["identity_tags"] + character["silhouette_features"]
        + character["form_features"] + character["attached_items"]
    )
    if character.get("form") == "corefolder":   # 背丈（人型の身長）の語は、丸い体と食い違う
        features = [item for item in features if "stature" not in item.lower()]
    if features:
        lines.append(f"- 外見の特徴: {', '.join(features)}")
    for detail in character["appearance_details"]:
        lines.append(f"- 部位: {detail}")
    for tail in character["tails"]:
        lines.append(f"- 尾の構造: {tail}")
    if character["palette"]:
        lines.append(f"- 配色: {' / '.join(character['palette'])}")
    if not character["has_text_design"]:
        lines.append(
            "- 外見の文字資料が少ないキャラクター。顔立ち・髪・衣装・配色は参照画像に従う。"
        )
    return lines


def _priority_feature_lines(character: dict[str, Any]) -> list[str]:
    """後続個体に多い分節尾・ヘイローの意匠を、保持必須の行として目立たせる。"""
    tails, halos = [], []
    for raw in character.get("appearance_details") or []:
        line = str(raw).strip()
        if not line:
            continue
        low = line.lower()
        tail_like = ("tail" in low or "尾" in line) and (
            "scorpion" in low or "segmented" in low or "サソリ" in line or "分節" in line
        )
        halo_like = "halo" in low or "ヘイロー" in line
        if tail_like:
            tails.append(line)
        if halo_like:
            halos.append(line)
    lines: list[str] = []
    if tails:
        detail = " / ".join(_unique(tails)[:2])
        lines += [
            f"- 優先して残す尾の意匠: {detail}。サソリ型の節構造・房ごとのまとまり・先端の向きを崩さない。",
            f"- Priority tail motif: {detail}. Keep the scorpion-like segmented structure, grouped branches and tip direction.",
        ]
    if halos:
        detail = " / ".join(_unique(halos)[:2])
        lines += [
            f"- 優先して残す後背装飾: {detail}。輪・帯・内側の図形と位置関係を崩さない。",
            f"- Priority halo motif: {detail}. Keep the ring/bands/inner shapes and their relative placement.",
        ]
    return lines


def state_lines(character: dict[str, Any]) -> list[str]:
    """状態と衣装の指定を、生成と検査の両方に渡す文にする。指定が無ければ空。

    DB の名前で選んだ状態・衣装は、要約の項目がすでにその状態・衣装のものになっている。名前に当たらない
    自由な文は、体型（#Element_BodyType）と衣装・着用物（#Element_CostumeItem）だけを変える。
    """
    lines: list[str] = []
    if character.get("state"):
        lines.append(f"- 状態: {character['state']}（設定資料にある状態）。上の外見の項目は、この状態のもの。")
    if character.get("costume"):
        lines.append(f"- 衣装: {character['costume']}（設定資料にある衣装）。上の外見の項目は、この衣装のもの。")
    if character.get("state_note"):
        lines.append(f"- 状態の指定: {character['state_note']}")
    if character.get("costume_note"):
        lines.append(f"- 衣装の指定: {character['costume_note']}")
    if not lines:
        return []
    if character.get("state_note") or character.get("costume_note"):
        lines.append("- 上の指定で変えてよいのは、体型と衣装・着用物だけ。耳、尾の種類と本数、髪、瞳、番号や紋章は設定のまま保つ。")
        if character.get("state_note"):
            items = " / ".join(character.get("detachable") or [])
            lines.append(f"- 外してよい着用物は、着脱できる設定のもの（{items}）だけ。ほかの衣装は着たままにする。" if items
                         else "- 着脱できる設定の着用物は無い。衣装を脱がせる指定は反映しない。")
    if character.get("state"):
        # 設定画には通常の姿と別の状態が並ぶことがある（六花ルノの豹変後）。「通常の姿を写している」と書くと、
        # 状態の特徴（耳・尾・瞳）を参照画像の通常の姿で打ち消してしまう。
        lines.append(f"- 描くのは状態 {character['state']} の姿。参照画像に別の状態の姿も描かれているときは、"
                     "上の外見の項目（この状態のもの）に合う姿だけを見る。顔立ち・髪・配色の基準は参照画像のまま。")
        lines.append("- この状態で体のつくり（手足の有無、胴の形）が変わるなら、形状の面と腕・脚の記述より、この状態の体を"
                     "優先する。この状態に無い手足・袖・靴は描かない。")
    if character.get("costume") or character.get("state_note") or character.get("costume_note"):
        lines.append("- 公式の参照画像と観察は、主に通常の状態・通常衣装の姿を写している。体型と衣装がこの指定と食い違うときは、"
                     "この指定を採る。顔立ち・髪・配色の基準は参照画像のまま。")
    return ["[状態と衣装の指定（変形前の姿）]", *lines]


def _number_rule(spec: dict[str, Any] | None, surface: str) -> tuple[str, str]:
    """番号と紋章の扱い。見分ける手がかりに選んだときだけ、読める位置に出す。

    選ばないときは設定の位置と大きさのまま。設定で服の陰に隠れている番号まで、目立つ場所へ大きく
    描かれていた（58 の平面化で、カードの隅や胸の中央に番号が出た）。
    この形態に番号の印字が無い子は、番号を選んでも手がかりから外れる（``cue_rules.drop_absent_number``）ので、
    選んだ側の文には印字なしの断りを書かない。
    """
    if cue_rules.has(spec, "number"):
        return (f"- 番号・紋章を、{surface}の読める位置に、設定の字形のまま残す。元の側と体に対する大きさの比を保ち、1 つだけ描く。",
                "Keep one readable number marking or emblem on the surface, with the original glyphs, side and relative size.")
    return ("- 番号・紋章は、設定の位置・大きさ・個数のまま扱う。設定で「隠れている・ふだん見えない」とされる番号は描かない。"
            "設定で「この形態では番号の印字なし」とされる子にも、番号を描かない。"
            "「隠れることがある・一部が隠れる」とされる番号は、設定の側に描く（重なる小物で一部が隠れてよい）。"
            "設定で見えている番号は、設定の位置に 1 つだけ、変形前の姿で体に対して占めていた大きさの比のまま描く。"
            "目立つ場所へ移したり、大きくしたり、2 か所に描いたりしない。参照画像の題字（名前の横の大きな番号）は写さない。",
            "Keep number markings and emblems at their original position, size and count. Do not draw a marking"
            " the design describes as hidden or normally not visible, and draw no number for a character whose"
            " design has no number marking in this form. A marking that is only sometimes or partly"
            " hidden (by a scarf, charm or outerwear) is still drawn on its own side, partly covered if needed."
            " Draw a visible one once, at its original"
            " place and at the share of the body it had before the transformation; never move it somewhere"
            " prominent, enlarge it or repeat it. Do not copy the large title number next to the name on the"
            " reference sheet.")


_SIDED = re.compile(r"\b(left|right)\b|左|右", re.IGNORECASE)


def side_lines(character: dict[str, Any]) -> list[str]:
    """左右のある特徴を持つ子だけに、左右の基準を足す（#25 の追加 B）。

    DB の左右（Laterality）は本人の左右。画像モデルは「right shoulder」を画面の右と読み、57 の腕章・
    ポニーテール・片耳を 12 件とも本人の左へ描いた（逆向きは 0 件）。参照画像は本人の右（画面の左）なので、
    文の読み違いで鏡写しになる。
    """
    fields = ("identity_tags", "silhouette_features", "form_features", "attached_items", "appearance_details")
    if not any(_SIDED.search(text) for field in fields for text in character.get(field) or []):
        return []
    return list(SIDE_RULE)


#: 左右の基準。DB に左右の記述がある子（side_lines）と、公式設定画の観察に片側だけの特徴が出た子
#: （design_reference.observation_block）に足す
SIDE_RULE = (
    "- 左右はすべてキャラクター本人の左右。正面や斜め前から見た図では、本人の右側（右腕・右耳など）は画面の左側に、"
    "本人の左側は画面の右側に来る。背面から見た図では逆になる。",
    "- 片側だけの特徴（腕章・番号・髪の結び目・片耳の模様など）は、参照画像と同じ側の体に描く。鏡写しにしない。",
    "Left and right always mean the character's own left and right. In front and three-quarter front views the"
    " character's right side appears on the LEFT of the image and the left side on the right; in back views it is"
    " the other way round. Put one-sided features on the same side of the body as in the references; never mirror"
    " them.",
)


def object_surface_rules(character: dict[str, Any]) -> list[str]:
    lines = [
        "- 元の衣装や着用物（スカーフ・リボン・首輪など）は、物の面に沿う平らな模様として残す。"
        "物の部位に割り当てたものは指定に従う。耳・尾はそれぞれの処理指定に従う。",
        "- Keep clothing and accessories such as scarves as flat graphics on the object's surface. "
        "Follow explicit part mappings and the separate ear and tail instructions.",
    ]
    if side_lines(character):
        lines += [
            "- 番号や片側の印は、1 体ずつ物の正面を基準に元の体と同じ側へ移す。"
            "正面の顔が見える投影では本人の左は画面の右、本人の右は画面の左。背面から見た投影では逆。"
            "斜めならこの個体の面の向きと顔の中心線から判断する。",
            "- Transfer markings to the matching body-relative side of each object's own front face. "
            "A front-facing figure's own left is image-right and its own right is image-left; reverse for a back view.",
        ]
    return lines


def _keep_block(character: dict[str, Any], spec: dict[str, Any] | None = None) -> list[str]:
    if spec and objects.is_object(spec):
        number_ja, number_en = _number_rule(spec, "物の表面")
        lines = [
            "[物になっても維持する特徴（必須）]",
            "- 髪・肌・衣装の色と柄を、物の表面の配色と模様として残す。色相を変えない。",
            number_ja + "同じ記号を 2 か所以上に繰り返さない。",
            *object_surface_rules(character),
        ]
        if spec["face"]["mode"] == "keep":
            lines.append("- 顔立ちと瞳の色を変えない。")
        lines += [
            "- 耳の種類、尾の種類と本数を変えず、数えられる形で残す。",
            *_priority_feature_lines(character),
            "Carry the hair, skin and outfit colours and patterns over to the object's surface without shifting"
            f" their hues. {number_en} Draw each marking once. Keep the ear type, tail type and exact tail count"
            " countable.",
        ]
        return lines + side_lines(character) + [f"- {item}" for item in character["immutable_constraints"]]
    number_ja, number_en = _number_rule(spec, "形状の表面")
    corefolder = character.get("form") == "corefolder"
    lines = [
        "[変形後も維持する特徴（必須）]",
        "- 髪の色と髪型の特徴、瞳の色、顔立ち、"
        + ("コアフォルダの体の配色と模様を変えない。服は描き足さない。" if corefolder else "衣装の色と柄を変えない。"),
        "- 耳の種類、尾の種類と本数を変えず、数えられる形で残す。",
        *_priority_feature_lines(character),
        number_ja,
        "- 同じ記号の重複は禁止するが、対象は各姿・各方向図の1体の内部に限る。別の姿・方向図には必要に応じて同じ記号を描く。",
        "Keep the hair colour, eye colour, facial features, "
        + ("the corefolder body's colours and markings (add no clothes)" if corefolder
           else "outfit colours and patterns") + ", ear type,"
        f" tail type and exact tail count unchanged. {number_en}"
        " Duplicate markings are prohibited only within each individual figure in each state or view;"
        " repeat the same marking in other states or views as needed.",
    ]
    lines += side_lines(character) + [f"- {item}" for item in character["immutable_constraints"]]
    return lines


def _cue_block(spec: dict[str, Any]) -> list[str]:
    """この絵で「この子だ」と分かる手がかり。検査（Stage 4）も同じ一覧を見る。"""
    lines = [
        "[見分ける手がかり]",
        f"- この絵で「この子だ」と分かる手がかり: {cue_rules.names(spec)}。",
        "- 手がかりは全部、はっきり見えるように描く。",
    ]
    if cue_rules.is_scene(spec):
        lines.append("- 場面のほかの物で手がかりを隠さない。手がかり（配色・顔・番号など）を、場面のほかの物に写さない。")
    return lines


def _object_block(spec: dict[str, Any], references: list[dict[str, Any]] | None) -> list[str]:
    """物品化の変形先。寸法は持たず、その物として読めることと、表面へ移す手がかりを指定する。"""
    name = spec["name_ja"]
    lines = [
        f"[変形後の姿: 物品化「{name}」]",
        f"- 物: {name}。その物として一目で読める輪郭・構造・素材感で描く。人の体の輪郭（頭・胴・肩・腰の形）は残さない。",
        f"  The character has become the object \"{name}\": it must read at a glance as that object in outline,"
        " structure and material, with no human body outline left.",
        "- 配色と模様: 髪・肌・衣装の色と柄を、物の表面の配色と模様に移す。"
        + ("番号や紋章は、物の表面の読める位置に描く。" if cue_rules.has(spec, "number")
           else "番号や紋章は、元の位置に当たる場所へ、元の大きさのまま移す。"),
        "  Carry the hair, skin and outfit colours and patterns over to the object's surface"
        + ("; paint the number marking and emblems where they read clearly." if cue_rules.has(spec, "number")
           else "; keep number markings and emblems at the spot and size that match the original."),
        f"- 顔: {objects.face_text(spec)[0]}",
        f"  {objects.face_text(spec)[1]}",
    ]
    for limb, label in (("arms", "腕"), ("legs", "脚")):
        text = objects.limb_text(spec, limb)
        lines += [f"- {label}: {text[0]}", f"  {'Arms' if limb == 'arms' else 'Legs'}: {text[1]}"]
    appendage = objects.appendage_text(spec)
    lines += [f"- 耳と尾: {appendage[0]}", f"  {appendage[1]}"]
    lines += objects.part_lines(spec)
    if spec.get("parts"):          # 外に描かないのは、割り当てた部位だけ（ほかの部位は --arms などの指定のまま）
        lines.append("  Assigned body parts (" + ", ".join(spec["parts"]) + ") become the named parts of the object"
                     " and are not drawn as human or animal parts outside it.")
    lines.append("- 大きさ: 寸法の指定は無い。その物として自然な大きさと比率で描く。")
    if any(ref.get("kind") == "object" for ref in references or []):
        lines.append("- 形・構造・素材感は、添付した「変形先の参考」の画像に合わせる（使い方は [参照画像の扱い]）。")
    return lines


def _shape_block(spec: dict[str, Any]) -> list[str]:
    dims, cms = spec["dimensions"], spec["dimensions_cm"]
    lines = [
        f"[変形後の形状: Mode {spec['mode']:02d} {spec['name_ja']} / {spec['name_en']}]",
        f"- 輪郭: {spec['silhouette_ja']}",
        f"  {spec['silhouette_en']}",
        f"- 顔: {spec['face_ja']}",
        f"  {spec['face_en']}",
        f"- 面と衣装: {spec['surface_ja']}",
        f"  {spec['surface_en']}",
    ]
    if is_sheet(spec):
        # 2026-11-21 の 58 のカードで、完成画像が「全身の絵が描かれたカード」になった。体が板になった絵にする。
        lines += [
            "- 体そのものが、この薄い面になる。キャラクターの全身の絵を印刷したカード・ポスター・看板にしない。"
            "面の外形がそのまま体の外形で、面の中に、小さく描いた全身像・余白・背景・枠を残さない。",
            "  The body itself is this thin sheet, not a card, poster or sign with a full-body picture of the"
            " character printed on it. The sheet's outline is the body's outline: leave no miniature full-body"
            " figure, margin, background or frame inside it.",
        ]
    for limb, label in (("arms", "腕"), ("legs", "脚")):
        text = limb_text(spec, limb)
        if text:
            lines += [f"- {label}: {text[0]}", f"  {'Arms' if limb == 'arms' else 'Legs'}: {text[1]}"]
    appendage = appendage_text(spec)
    if appendage:
        lines += [f"- 耳と尾: {appendage[0]}", f"  {appendage[1]}"]

    scene = cue_rules.is_scene(spec)

    def _size(ratio: float, cm: float | None) -> str:
        # 場面に溶け込む構図では、大きさは場面が決める。cm を書くと、場面の物（カード、ボール）との
        # 大きさの関係より実寸が優先されるので、比だけを渡す。
        return _ratio(ratio) if scene else _measure(ratio, cm)

    lines.append("- 寸法の比（形の縦横比と厚み。絵の中での大きさは [場面] に従う）:" if scene
                 else "- 寸法（変形前の身長を 1 とした比）:")
    if dims["width"] is not None:
        lines.append(
            f"  幅 {_size(dims['width'], cms['width'])} × 高さ {_size(dims['height'], cms['height'])}"
            f" × 奥行き {_size(dims['depth'], cms['depth'])}"
        )
    else:
        lines.append(
            f"  幅は変形前の輪郭の {_ratio(dims['width_factor'])} 倍、高さ {_size(dims['height'], cms['height'])}、"
            f"奥行き {_size(dims['depth'], cms['depth'])}"
        )
    if dims["bend"] is not None:
        lines.append(f"  たわみの振れ幅 {_size(dims['bend'], cms['bend'])}")
    face = spec["face"]
    if face["rule"] in ("head_span", "headed"):
        share = round(face["share_of_shape_height"] * 100)
        lines.append(
            f"- 顔の大きさ: 頭頂から顎下まで（耳を除く）が形状の高さの約 {share}%"
            f" = {_size(face['span'], face['span_cm'])}"
        )
        if face["rule"] == "headed":
            body = round(face["body_share_of_shape_height"] * 100)
            lines.append(f"- 胴の形状は全高の下側 約 {body}%、頭は上側 約 {share}% を占める。")
    elif face["rule"] == "original_head":
        lines.append("- 顔の大きさ: 変形前と同じ大きさのまま。")
    return lines


def _physique_block(character: dict[str, Any], spec: dict[str, Any]) -> list[str]:
    dims = spec["dimensions"]
    height_cm = spec["before"]["height_cm"]
    height = f"身長 {height_cm:g} cm" if height_cm else "身長は不明（比率だけで指定）"
    lines = [
        "[変形前後の体格の対比]",
        f"- 変形前: {height}。{character['name_ja']} の元の頭身と体型は参照画像と設定に従う。",
    ]
    edges = [v for v in (dims["width"], dims["height"], dims["depth"]) if v is not None]
    if cue_rules.is_scene(spec):
        if max(edges) == min(edges):
            lines.append("- 変形後: 幅・高さ・奥行きが同じ長さの形。絵の中での大きさは [場面] に従う。")
        else:
            lines.append(
                f"- 変形後: 最も長い辺を 1 とすると、最も短い辺は {_ratio(min(edges) / max(edges))}。"
                "この縦横比と厚みを守る。絵の中での大きさは [場面] に従う。"
            )
        return lines
    if max(edges) == min(edges):
        lines.append(f"- 変形後: 幅・高さ・奥行きはどれも変形前の身長の {_ratio(edges[0])} 倍。")
    else:
        lines.append(
            f"- 変形後: 最も長い辺は変形前の身長の {_ratio(max(edges))} 倍、最も短い辺は {_ratio(min(edges))} 倍。"
            "この縦横比と厚みを守る。"
        )
    if spec["size"] != 1.0:
        lines.append(f"- 形状全体の大きさは既定の {_ratio(spec['size'])} 倍。")
    return lines


def _scene_layout(spec: dict[str, Any]) -> list[str]:
    """場面に溶け込む構図。固定の「床に置く・並べる・接地影」を使わず、場面の物との関係を優先する。"""
    is_object = objects.is_object(spec)
    what = "物になった 1 体" if is_object else "変形が完了した 1 体"
    ratio = ("その物として自然な比率は守る。" if is_object
             else "その形自体の縦横比と厚み（上の寸法の比）は守る。")
    return [
        "[構図: 場面に溶け込む]",
        f"- {what}を、[場面] の中に溶け込ませて描く。場面の物と重なる、間に挟まる、上に載る、浮かぶなど、"
        "場面の指定どおりの関係にする。",
        "- この子が変わった姿は、絵の中に 1 つだけ描く。表と裏、別の角度を、別の物として並べない。",
        "- 場面の物に一部が隠れてよい。隠れてよいのは輪郭の 3 分の 1 くらいまでで、見分ける手がかりは隠さない。",
        f"- {ratio}場面の物との大きさの関係は [場面] の指定に従い、指定が無ければ場面に合う自然な大きさにする"
        "（変形前の身長に対する実寸は問わない）。",
        "- 影や映り込みは、場面に合うものだけを描く。水に浮く・宙に浮く・物に挟まる場面では、床の接地影を付けない。",
        "- 同じ種類の物が周りにあるとき（カードの山、ボールの山など）は、周りの物をその物のふつうの柄で描き、"
        "この子の手がかりを写さない。",
        "Blend the single transformed figure into the scene: it may overlap, sit between or rest on the scene's"
        " objects and be hidden by them up to about a third of its outline, but never hide the identifying"
        " cues. Keep the shape's own proportions; its size relative to the scene follows the scene, not the"
        " original body height. Draw only shadows or reflections that fit the scene.",
    ]


def _layout_block(spec: dict[str, Any], layout: str, amount: float) -> list[str]:
    if cue_rules.is_scene(spec):
        return _scene_layout(spec)
    lines = ["[構図]"]
    if objects.is_object(spec):
        return lines + [
            "- 物になった 1 体を、斜め前のやや上から全体が収まるように描く。立体の奥行きと構造が読み取れる角度にする。",
            "- 床に淡い接地影を付け、物が床に置かれていることを示す。",
            "A single object seen from a three-quarter front view, slightly from above, so its depth and"
            " structure read clearly; a soft contact shadow on the floor.",
        ]
    if layout == "sequence":
        lines += [
            "- 横長の 1 枚に、左から「変形前」「途中（変形量 約 50%）」「変形完了」の 3 体を、同じ縮尺・同じ床の線で並べる。",
            "- 3 体は同じキャラクター・同じ衣装・同じ向き（斜め前）。体の間に矢印を置いてよいが、文字は入れない。",
            f"- 同じ縮尺なので、完成形の高さは変形前の身長の約 {_ratio(spec['dimensions']['height'])} 倍に見える。",
            f"- 途中の姿: {spec['midway_ja']}",
            f"  Midway: {spec['midway_en']}",
            "One wide image showing three figures left to right at the same scale on the same ground line:"
            " the original form, the midway stage, and the completed shape.",
        ]
    elif layout == "five-view":
        lines += [
            "- 横長の 1 枚に、変形完了の姿を「正面・右側面・背面・上面・下面」の五方向図として同じ縮尺で並べる。",
            "- 各図は正投影に近い平行な視点で、背景は白。図どうしを重ねない。見出しの文字は入れない。",
            "One wide design sheet showing the completed shape from five directions at the same scale:"
            " front, right side, back, top and bottom, in near-orthographic views on white.",
        ]
    elif amount < 1.0:
        lines += [
            f"- 変形の途中（変形量 約 {round(amount * 100)}%）の 1 体を、斜め前から全体が収まるように描く。",
            f"- 途中の姿: {spec['midway_ja']}",
            f"  Midway: {spec['midway_en']}",
            "- 上の完成寸法へ向かう途中であり、まだ完成形にはしない。",
        ]
    else:
        lines += [
            "- 変形が完了した 1 体を、斜め前のやや上から全体が収まるように描く。立体の奥行きと厚みが読み取れる角度にする。",
            "- 床に淡い接地影を付け、形状が床に置かれていることを示す。",
            "A single completed shape seen from a three-quarter front view, slightly from above,"
            " so its depth and thickness read clearly; a soft contact shadow on the floor.",
        ]
    return lines


ITERATE_ROLE = "以前の生成結果（改稿の起点）"
#: [表現の約束] の表情の行の置き換え（表情の指定があるとき）。
_SINGLE_EXPRESSION = " [表情の指定] に従う（穏やかか楽しげに限らない）"
_JOINT_EXPRESSION = "、キャラクターごとの [表情の指定] に従い、指定の無いキャラクターは穏やかか楽しげにする"


def _tail_block(character: dict[str, Any], spec: dict[str, Any]) -> list[str]:
    """尾の配置。依頼者の指定（tail_layout）が無ければ、物品化では房ごとの本数を物の面に置き換えさせる。

    2026-11-24 の 26 のベッドで、配置を書かずに生成した尾は 7〜10 本になり、一度も設定の 6 本にならなかった。
    """
    count = character.get("tail_count")
    if not count or (spec.get("parts") or {}).get("tail") or spec.get("appendages") != "keep":
        return []
    if spec.get("tail_layout"):
        return ["[尾の配置]",
                f"- {spec['tail_layout']}",
                f"- 設定の {count} 本を、この配置どおりに、先端まで 1 本ずつ数えられるように描く。房をまとめたり増やしたりしない。",
                f"Place the {count} tails exactly as described above, each tip visible and countable."]
    if not objects.is_object(spec) or (cue_rules.is_scene(spec) and not cue_rules.has(spec, "tail")):
        return []           # 場面に溶け込む構図で尾を手がかりに選ばなければ、尾は隠れてよい（検査と同じ）
    return ["[尾の配置]",
            "- 尾の構造（房ごとの本数）を、物のどの面から何本出すかに置き換えて描く。房をまとめたり増やしたりせず、"
            f"合計 {count} 本の先端を全部見せる。",
            f"Map each tail cluster onto a face of the object and keep exactly {count} tails, every tip visible."]


def _expression_block(spec: dict[str, Any]) -> list[str]:
    return ["[表情の指定]", f"- {spec['expression']}"] if spec.get("expression") else []


def _reference_block(references: list[dict[str, Any]] | None, has_revisions: bool = False) -> list[list[str]]:
    """添付する参照の一覧と、役割ごとの使い方。``references`` は、その呼び出しで実際に添付する順に渡す。

    依頼者が渡した画像の役割（``kind``）は ``input_images.ROLES`` にある。
    """
    if not references:
        return []
    lines = ["[参照画像の扱い]"]
    lines += [f"- 参照{i}: {ref['role']}" for i, ref in enumerate(references, start=1)]
    lines += [
        "- 公式の参照画像はキャラクターの外見（顔立ち・髪・衣装・配色）の正典。構図・ポーズ・背景は写さない。",
        "- 参照画像の説明文・ラベル・署名・透かしは描かない。衣装上の公式の番号や紋章は識別要素として残す。",
        "Use the official references only for the character's design. Do not copy their composition, pose,"
        " captions, labels, signatures or watermarks.",
    ]
    first = {}
    for number, ref in enumerate(references, start=1):
        first.setdefault(ref.get("kind"), number)
    if first.keys() & {"base", "markup", "composition", "reference", "object"}:
        lines.append("- キャラクターの外見は公式の参照画像と設定資料が正しい。依頼者が渡したほかの画像と食い違うときは、"
                     "公式の参照画像と設定資料を採る。")
    if "base" in first:
        if "markup" in first:
            rest = "、赤入れの指示" + ("と [前回からの変更点] " if has_revisions else "") + "だけを反映する。"
        elif has_revisions:
            rest = "、[前回からの変更点] だけを反映する。"
        elif "rough" in first:        # 清書。赤入れなどで直した結果は、先に添付したラフにある
            rest = "ぐ。直した点は、検査を通ったラフに従う。"
        else:
            rest = "、下の作画指定に合うように描き直す。"
        lines.append(f"- 参照{first['base']}（加筆の起点）からは構図と良い点を引き継" + ("" if rest[0] == "ぐ" else "ぎ") + rest)
    if "markup" in first:
        target = f"参照{first['base']}（加筆の起点）" if "base" in first else "加筆の起点の絵"
        lines += [
            f"- 参照{first['markup']}（赤入れ）は、{target}に赤で指示を描き込んだもの。赤い線・丸・矢印・短い書き込みが"
            "指す場所を、その指示のとおりに直す。赤い印と指示の文字そのものは絵に描かない。",
            f"Reference {first['markup']} is a marked-up copy of the starting image: fix what the red marks point at,"
            " and never draw the red marks or the handwritten notes themselves.",
        ]
    if "composition" in first:
        lines += [
            f"- 参照{first['composition']}（構図参考）からは、ポーズ・配置・画角だけを借りる。色を抜いてあるので、"
            "色・画風・衣装・顔立ち・キャラクターの外見は写さない。",
            f"Reference {first['composition']} is a greyscale composition guide: borrow only the pose, placement and"
            " camera angle; take no colours, style, outfit or character design from it.",
        ]
    if "object" in first:
        numbers = "・".join(str(number) for number, ref in enumerate(references, start=1) if ref.get("kind") == "object")
        lines += [
            f"- 参照{numbers}（変形先の参考）は、変形先の物の形・構造・素材感の参考としてだけ使う"
            + ("（合同では、役割に書いたキャラクターの物だけに使う）" if "・" in numbers else "") + "。"
            "画像の中のロゴ・文字・キャラクターの柄・配色は写さない。配色と模様は、公式の参照画像のキャラクターから取る。",
            f"Reference {first['object']} shows the target object: use it only for the object's shape, structure and"
            " material. Copy no logos, text, character prints or colours from it; take the colours and patterns"
            " from the official character references.",
        ]
    for number, ref in enumerate(references, start=1):
        if ref.get("kind") == "reference":
            lines.append(f"- 参照{number}（参考画像）は「{ref['note']}」のためだけに使う。"
                         "それ以外の要素（キャラクターの外見・構図・画風）は写さない。")
    return [lines]


def _closing_blocks(references: list[dict[str, Any]] | None, scene: str, style: str, extra: str,
                    revisions: list[str] | None, avoid: list[str], is_object: bool | str = False,
                    expression: str = "", restrictions: list[str] | None = None) -> list[list[str]]:
    """場面・追加の指定・変更点と [表現の約束]。``expression`` は表情の行の置き換え（空なら「穏やかか楽しげ」）。

    ``restrictions`` は原著作者のガイドラインの禁止事項の行（``content_policy.prompt_lines``）。
    """
    face = f"表情は{expression}。" if expression else "表情は穏やかか楽しげにする。"
    blocks: list[list[str]] = []
    if scene:
        blocks.append(["[場面]", f"- {scene}"])
    if extra:
        blocks.append(["[追加の指定]", f"- {extra}"])
    if revisions:
        blocks.append(["[前回からの変更点]"] + [f"- {item}" for item in revisions])
    rules = [
        "[表現の約束]",
        *([       # 合同で形状と物品化を混ぜたときは、衣装と素材の決まりをそれぞれの子に限る
            "- 全年齢向け。形状変化と物品化は玩具や雑貨のようにコミカルで柔らかく描き、顔を描く場合の" + face,
            "- 痛み・損傷・流血・破れた衣装の表現は入れない。形状の子は衣装を着たまま形状の面に沿わせ、"
            "物になった子は衣装を色と柄として物の表面に移す。",
            "- 形状の子の表面は元の肌・髪・衣装の色と質感で構成し、物になった子の素材感はその物らしく描く。"
            "どちらも配色と模様は元の髪・肌・衣装から取り、無関係な色や模様を足さない。",
        ] if is_object == "mixed" else [
            "- 全年齢向け。物品化は玩具や雑貨のようにコミカルで柔らかく描き、顔を描く場合の" + face,
            "- 痛み・損傷・流血・破れた衣装の表現は入れない。衣装は、色と柄として物の表面に移す。",
            "- 素材感はその物らしく描き（ビニール、布、陶器、木など）、配色と模様は元の髪・肌・衣装から取る。無関係な色や模様を足さない。",
        ] if is_object else [
            "- 全年齢向け。形状変化は玩具やクッションのようにコミカルで柔らかく描き、" + face,
            "- 痛み・損傷・流血・破れた衣装の表現は入れない。服を着た姿なら、衣装は着たまま形状の面に沿わせる。"
            "服の無い姿（コアフォルダなど）には服を描き足さない。",
            "- 形状の表面は元の肌・髪・衣装（服の無い姿では体）の色と質感で構成し、無関係な材質や模様を足さない。",
        ]),
        f"- 画風: {style or ('参照画像の線と塗りに合わせる。' if references else '線のはっきりしたシンプルなアニメ調。')}",
        f"- 背景: {'場面の指定に従う。' if scene else '白の無地。'}",
        "- 画像内に説明文・ラベル・署名・透かしを入れない。",
        "- 場面や追加の指定に書かれていない小物・家具・別のキャラクターを描き足さない。",
        "All-ages, soft and toy-like; no pain, injury, gore or torn clothing. No captions or watermarks."
        " Do not add props, furniture, or extra characters unless requested in the scene or additional instructions.",
    ]
    rules += restrictions or []
    if avoid:
        rules.append(f"- 混ぜない要素: {', '.join(avoid)}")
    blocks.append(rules)
    return blocks


def _join(blocks: list[list[str]]) -> str:
    return "\n\n".join("\n".join(block) for block in blocks if block) + "\n"


def build_prompt(
    character: dict[str, Any],
    spec: dict[str, Any],
    *,
    layout: str = "single",
    amount: float = 1.0,
    references: list[dict[str, Any]] | None = None,
    scene: str = "",
    style: str = "",
    extra: str = "",
    revisions: list[str] | None = None,
) -> str:
    """キャラクター 1 体ぶんの、生成モデルへ渡すプロンプト本文を返す。"""
    if layout not in LAYOUTS:
        raise ValueError(f"layout は {LAYOUTS} のいずれか: {layout}")
    subject = f"{character['name_ja']}（{character['work_title_ja']}）" if character.get("work_title_ja") else character["name_ja"]
    if objects.is_object(spec):
        blocks: list[list[str]] = [[
            "[依頼]",
            f"{subject} が「{spec['name_ja']}」という物になった姿（物品化）を、同じキャラクターだと分かるように描いてください。",
            f"Draw the character turned into the object \"{spec['name_en']}\", still clearly recognisable as the same"
            " character through its colours, patterns and markings.",
        ]]
        blocks += _reference_block(references, bool(revisions))
        blocks += [_character_block(character), state_lines(character), _keep_block(character, spec),
                   _cue_block(spec), _object_block(spec, references), _tail_block(character, spec),
                   _expression_block(spec), _layout_block(spec, layout, amount)]
        blocks += _closing_blocks(references, scene, style, extra, revisions, _unique(character["negative_keywords"]),
                                  is_object=True, expression=_SINGLE_EXPRESSION if spec.get("expression") else "",
                                  restrictions=content_policy.prompt_lines(character.get("content_restrictions")))
        return _join(blocks)
    blocks = [[
        "[依頼]",
        f"{subject} が「{spec['name_ja']}」へ形状変化した姿を、同じキャラクターだと分かるように描いてください。",
        f"Draw the character transformed into the shape \"{spec['name_en']}\" while staying clearly recognisable"
        " as the same character.",
    ]]
    blocks += _reference_block(references, bool(revisions))
    blocks += [_character_block(character), state_lines(character), _keep_block(character, spec), _cue_block(spec),
               _shape_block(spec), _tail_block(character, spec), _expression_block(spec),
               _physique_block(character, spec), _layout_block(spec, layout, amount)]
    blocks += _closing_blocks(references, scene, style, extra, revisions, _unique(character["negative_keywords"]),
                              expression=_SINGLE_EXPRESSION if spec.get("expression") else "",
                              restrictions=content_policy.prompt_lines(character.get("content_restrictions")))
    return _join(blocks)


_OWN_SIDE = re.compile(r"character's (Left|Right)\b")


def one_sided_features(character: dict[str, Any]) -> dict[str, list[str]]:
    """DB で本人の片側だけにあるとされた特徴を、側（left / right）ごとに返す。

    見るのは外見の行の Laterality（``character's Left`` / ``character's Right``）だけ。今回描かない別状態の行と、
    ふだん見えない番号・印字なしの番号は数えない（見えない物は、重なっても隠れない）。
    """
    found: dict[str, list[str]] = {}
    for line in character.get("appearance_details") or []:
        match = _OWN_SIDE.search(line)
        if not match or line.startswith("[別状態"):
            continue
        low = line.lower()
        if "numbermark" in low and ("not visible" in low or "no number marking" in low):
            continue
        label = line.split(": ", 1)[-1].split(";")[0].split(" (")[0].strip()
        found.setdefault(match.group(1).lower(), []).append(label)
    return found


def overlap_side_lines(subjects: list[tuple[dict[str, Any], dict[str, Any], str]]) -> tuple[list[str], list[str]]:
    """合同の場面で、片側だけの特徴を持つ子に重なる子を、特徴の無い側へ置かせる（日本語の行, 英語の文）。

    36 が 63 のソファに座る合同（2026-12-03）で、36 が画面右（63 本人の左側）に座るたびに、63 の左耳の後ろの
    リボンが隠れるか反対側へ移った。「片側だけの特徴がある側には重ねない」だけでは、どちらの側かを画像モデルが
    決めることになる。側は DB の左右から決まるので、ここで決めて名指しする。左右の両方に特徴がある子には
    足さない（空いた側が無い）。
    """
    ja: list[str] = []
    en: list[str] = []
    for character, _, _ in subjects:
        sides = one_sided_features(character)
        if len(sides) != 1:
            continue
        (side, labels), = sides.items()
        name, shown = character["name_ja"], "; ".join(labels)
        own, free, screen = (("左", "右", "左") if side == "left" else ("右", "左", "右"))
        free_en, screen_en = ("right", "left") if side == "left" else ("left", "right")
        ja.append(f"- {name} は、片側だけの特徴が本人の{own}側にある（{shown}）。ほかの子が {name} の手前に重なる・"
                  f"上に座る・載るときは、{name} 本人の{free}側（正面や斜め前から見た図では画面の{screen}側）に置く。")
        en.append(f"{name} has one-sided features on the character's own {side} ({shown}): anyone overlapping,"
                  f" sitting on or resting on {name} is placed on {name}'s own {free_en} side, which is the"
                  f" {screen_en.upper()} of the image in front and three-quarter front views.")
    return ja, en


def build_joint_prompt(
    subjects: list[tuple[dict[str, Any], dict[str, Any], str]],
    *,
    references: list[dict[str, Any]] | None = None,
    scene: str = "",
    style: str = "",
    extra: str = "",
    revisions: list[str] | None = None,
    composition: str = "showcase",
) -> str:
    """複数キャラクターを 1 枚に描くプロンプト。``subjects`` は (キャラクター要約, 形状仕様, 観察ブロック)。

    キャラクターごとに、形状（Mode）か物品化を指定できる。``composition`` が scene なら、全員を場面に溶け込ませる。
    """
    names = "、".join(f"{character['name_ja']}（{spec['name_ja']}）" for character, spec, _ in subjects)
    kinds = {objects.is_object(spec) for _, spec, _ in subjects}
    blocks: list[list[str]] = [[
        "[依頼]",
        f"{'形を変えた' if len(kinds) > 1 else '物になった' if True in kinds else '形状変化した'} {len(subjects)} 体の"
        f"キャラクターを 1 枚に描いてください: {names}。",
        "それぞれが別のキャラクターで、形状や物もキャラクターごとの指定に従います。特徴を混ぜないでください。",
        "番号・名前の表記・ラベル・タグ・紋章・髪飾りなどの識別記号は、持ち主のキャラクターにだけ描きます。"
        "ほかのキャラクターへ写さず、数も増やしません。",
        f"Draw these {len(subjects)} transformed characters together in one image. Each keeps its own design"
        " and its own shape; do not mix features between them. Number markings, name labels, tags and emblems"
        " belong to one character only: never copy them onto another character.",
    ]]
    blocks += _reference_block(references, bool(revisions))
    avoid: list[str] = []
    for index, (character, spec, observation) in enumerate(subjects, start=1):
        blocks.append([f"===== {index} 体目: {character['name_ja']} ====="])
        if objects.is_object(spec):
            blocks += [_character_block(character), state_lines(character), _keep_block(character, spec),
                       # 変形先の参考は、そのキャラクターのものだけを見せる（ほかの子の物の写真に合わせさせない）
                       _object_block(spec, [ref for ref in references or []
                                            if ref.get("owner") == character["name_ja"]])]
        else:
            # 1 体ずつの仕様はラフ用に showcase。合同の場面では、清書の寸法を比率だけにする（cm と場面がぶつからない）
            shape_spec = {**spec, "composition": "scene"} if composition == "scene" else spec
            blocks += [_character_block(character), state_lines(character), _keep_block(character),
                       _shape_block(shape_spec)]
        blocks += [_tail_block(character, spec), _expression_block(spec)]
        if observation:
            blocks.append(observation.split("\n"))
        avoid += character["negative_keywords"]
    if composition == "scene":
        side_ja, side_en = overlap_side_lines(subjects)
        blocks.append([
            "[構図: 場面に溶け込む]",
            f"- {len(subjects)} 体を、[場面] の中に溶け込ませて描く。置き方と、キャラクターどうし・場面の物との関係は [場面] の指定に従う。",
            "- 1 体につき、変わった姿を 1 つだけ描く。表と裏、別の角度を、別の物として並べない。",
            "- 場面の物やほかのキャラクターに一部が隠れてよい。隠れてよいのは輪郭の 3 分の 1 くらいまでで、見分ける手がかり（とくに顔と耳）は隠さない。",
            # 36 が 63 のソファに座る合同（2026-12-03 の 051403）で、36 が座面の中央に座り、背もたれの 63 の顔と耳を覆った。
            # 「見分ける手がかりは隠さない」だけでは止まらなかったので、覆ってはいけない部位と、覆いやすい関係を名指しする
            # 同じ合同の 6 回で、36 が画面右（63 本人の左側）に座ると、63 の左耳の後ろのリボンが隠れ、63 の顔ごと画面左へ寄って
            # リボンも反対側へ移った。顔と耳に加えて、片側だけの特徴がある側にも重ねさせない
            "- ほかの子の上に座る・載る子は、下の子の顔と耳、片側だけの特徴（片耳の後ろのリボンなど）を覆わない位置に描く。"
            "片側だけの特徴がある側には重ねない。",
            *side_ja,
            # 合同のラフは 1 体ずつ場面なしで描くので、「座っている」は清書にだけ入る。清書がそれを脚を前へ出した座り姿に描き、
            # 収めたはずの 36 の靴が球の前へ出た（候補を含む清書 16 枚中 11 枚）
            "- 座る・載る・寄りかかるなどの場面の動作は、形の置き方で表す。腕と脚は各自の変形の指定どおりに扱い、"
            "収める指定なら脚を前へ出した座り姿にしない（靴底は下面の色のまま）。",
            "- 大きさの関係は [場面] に従う。形状の子は自分の縦横比と厚みを、物になった子はその物として自然な比率を守る。",
            "- 影や映り込みは、場面に合うものだけを描く。",
            f"Blend all {len(subjects)} transformed characters into the scene as described, one figure each. They may"
            " overlap the scene's objects or each other by up to about a third of their outline, but never hide the"
            " identifying cues, especially faces and ears. A character sitting or resting on another must not cover"
            " that character's face, ears or one-sided features (such as a ribbon behind one ear), and stays off the"
            " side where those one-sided features are. Show sitting or resting by how the shape is placed: arms and"
            " legs follow each character's own transformation, so stowed legs are never stuck out in front as a"
            " seated pose; the soles stay as colour on the underside.",
            *side_en,
        ])
    else:
        sizes = ("- 形状の子は寸法（cm）の比を守り、物になった子はその物として自然な大きさにする。" if len(kinds) > 1
                 else "- 物はそれぞれ、その物として自然な大きさにする。" if True in kinds
                 else "- 各形状の寸法（cm）の比を守り、大きさの違いが分かるようにする。")
        blocks.append([
            "[構図]",
            f"- {len(subjects)} 体を同じ縮尺で、同じ床の上に、重ならないように並べる。斜め前のやや上から全員が収まるように描く。",
            sizes + "床に淡い接地影を付ける。",
            "All figures at the same scale on the same floor without overlapping, seen from a three-quarter front view.",
        ])
    blocks += _closing_blocks(references, scene, style, extra, revisions, _unique(avoid),
                              is_object=True if kinds == {True} else "mixed" if len(kinds) > 1 else False,
                              expression=_JOINT_EXPRESSION if any(spec.get("expression") for _, spec, _ in subjects)
                              else "",
                              # 作品ごとの制限は、その子の名前を付けてその子にだけ当てる（共通の違反行為の行は 1 つにまとまる）
                              restrictions=_unique([line for character, _, _ in subjects for line in
                                                    content_policy.prompt_lines(character.get("content_restrictions"),
                                                                                character["name_ja"])]))
    return _join(blocks)
