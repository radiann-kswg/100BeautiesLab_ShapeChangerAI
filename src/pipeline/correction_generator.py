"""pipeline/correction_generator.py — Stage 4: ラフの検査と修正。

各ラフを Vision で公式画像・形状の指定と見比べ、問題を 4 種に分けて挙げさせる:

- ``shape_issues``        形状の指定（輪郭・縦横比と厚み・顔の位置・手足と付属物の扱い）との食い違い
- ``violations``          設定に無い要素、左右反転、画像内の文字
- ``missing``             識別特徴の欠落・数や位置の違い
- ``composition_issues``  構図の破綻

形状の食い違い（shape_issues）が 3 件以上なら指摘を添えて作り直し、それ未満は
そのラフを起点に画像編集で直す（規則は GeneratorsAI の Stage 4 と同じ）。画像編集には、元の作画指定の
全文ではなく、直す点と保つ点だけの短い指示を渡す。直した絵はもう一度検査し、その結果で並べる。検査に失敗した
ラフは「未検査」と記録してそのまま通し、確かめた絵より後ろに並べる。

数えれば分かる点（見えている尾の本数、描かれた体数）は、設定を知らせない別の呼び出しで
数えさせ、設定との照合はコードで行う。設定の本数を先に見せると、Vision はその数に合わせて
答えてしまう（2026-11-18 の実行で、尾が 5〜6 本の絵にも「8 本」と答えた）。数え方には
1〜2 本の誤差があるので、指摘は「全部の先端が見えるように描く」という修正の依頼にとどまる。

物品化（``--object``）では、形状の指定の代わりに「名前（と参考画像）のとおりの物として読めるか、人の体の輪郭が
残りすぎていないか」を ``shape_issues`` に、配色・模様と顔の扱いの食い違いを ``violations`` に挙げさせる。
尾の本数の照合は、耳と尾の形を保つ指定（``keep``）のときだけ行い、体数は数えない。

依頼者の入力画像のうち、検査と修正に渡すのは赤入れ（``markup``）と、物品化の変形先の参考（``object``）だけ。赤入れがあれば、印の場所が
直っているか、印や指示の文字がラフに残っていないかも検査する。プロンプトは、その呼び出しで添付する
参照の並びに合わせて ``compose`` で組み直す（参照の番号と役割をずらさないため）。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from beauty_review.measure import measure
from beauty_review.mixing import mixed_issues, mixing_prompt

from ..shape import cues as cue_rules
from ..shape import objects
from ..shape.modes import appendage_text, is_sheet, limb_text
from ..utils import content_policy
from ..utils.provider import GenerationResult, ProviderError
from . import laterality
from .design_reference import Vision, observation_block
from .input_images import for_stage
from .prompt_builder import object_surface_rules, side_lines, state_lines

Generator = Callable[..., GenerationResult]
#: 添付する参照の並びから、作画指定のプロンプトを組む関数。
Compose = Callable[[list[dict[str, Any]]], str]

SEVERE_THRESHOLD = 3
_ISSUE_KEYS = ("shape_issues", "violations", "missing", "composition_issues")
_LAYOUT_NOTE = {
    "single": "1 体だけを描いた絵。",
    "sequence": "左から「変形前」「途中」「変形完了」の 3 体を並べた絵。形状の指定は右端の完成形に当てはめる。",
    "five-view": "完成形を正面・右側面・背面・上面・下面の五方向から描いた設計図。",
}


#: 検査の文で対象を呼ぶ言い方。キャラクター名は書かない。gpt-4o は名前の付いた絵を「特定のキャラクターの識別」と
#: 読んで検査を断ることがある（2026-11-26 の 57 の真球で「can't help with identifying or analyzing images of
#: specific characters」。#25 の 6）。見分ける特徴は [キャラクターの識別特徴] に文字で渡すので、名前は要らない
_SUBJECT = "依頼者のオリジナルキャラクター"


def _priority_identity_lines(character: dict[str, Any]) -> list[str]:
    """分節尾・ヘイローの意匠を、検査で取りこぼさないよう重点項目として渡す。"""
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
        lines.append(
            "重点特徴（尾）: " + " / ".join(list(dict.fromkeys(tails))[:2])
        )
    if halos:
        lines.append(
            "重点特徴（後背装飾）: " + " / ".join(list(dict.fromkeys(halos))[:2])
        )
    return lines


def _identity_lines(character: dict[str, Any]) -> list[str]:
    identity = [f"- {line}" for line in _priority_identity_lines(character)]
    identity += [f"- {line}" for line in character["appearance_details"]]
    identity += [f"- 尾の構造: {line}" for line in character["tails"]]
    if character["palette"]:
        identity.append(f"- 配色: {' / '.join(character['palette'])}")
    if not identity:
        identity.append("- 文字の設定資料が少ないキャラクター。公式画像と下の観察を基準にする。")
    return identity + side_lines(character)


def _marking_text(character: dict[str, Any]) -> str:
    """本人の番号の字（「Arabic numeral '58'」の 58。無ければ名前の先頭の数字）。分からなければ空。"""
    for line in character.get("appearance_details") or []:
        if "numbermark" in line.lower() and (match := re.search(r"numeral '([^']+)'", line)):
            return match.group(1)
    return (re.match(r"\d+", character.get("name_ja") or "") or [""])[0]


def _hidden_number(character: dict[str, Any]) -> bool:
    """設定で番号が隠れている（ふだん見えない）子か。58 の肩の番号など。

    番号の記述がすべて「not visible」のときだけ隠れているとする。「may be hidden」「sometimes hidden」
    「partially hidden / obscured」は小物や上着で一部や時々隠れるだけで、番号は描く。"hidden" の語だけで
    判定すると、25 のコアフォルダの番号を Stage 4 が消し、清書が反対の側に描き足していた（2026-12-02）。
    28 のように肩は見えなくても胸は見える子は、隠れているとしない。
    この形態に番号の印字が無いと宣言された子（29・58・85・92・333 のコアフォルダ。CreationsDB #93）も、
    番号を描かない子として同じに扱う。
    """
    lines = [line.lower() for line in character.get("appearance_details") or [] if "numbermark" in line.lower()]
    return bool(lines) and all("not visible" in line or "no number marking" in line for line in lines)


#: 閉じた目は、瞳の色の欠落に数えさせない。gpt-6.2-sol は、眠って目を閉じた子を 5 枚とも「瞳の欠落」と数えた
#: （GeneratorsAI #46 の Codex の比較。GeneratorsAI 2a82897 と同じ扱い）
_CLOSED_EYES_RULE = "閉じた目で見えない瞳の色や形は、missing に入れない。"

#: 尾の本数は、検査の指摘（修正・並べ替え・清書のやり直しのきっかけ）にしない。gpt-4o は扇状に重なった尾をまとめて
#: 「1 本」と数え、同じ絵（平均差 0.7/255）を 1 本・5 本と数え分けた（2026-11-26 の 57 の真球。#25）。
#: 数えた本数は ``tail_counts`` に記録し、依頼者が画像で確かめる
_TAIL_COUNT_RULE = "尾の本数は数えない（別に数えて記録する）。"


#: 尾の本数の指摘: 総数の過不足を言う文（「尾: 4 本しかない」「尻尾が 4 本しかなく」「尾: 本数が少ない」
#: 「尾が 8 本ある（設定は 7 本）」）。「尾の先端が 1 本だけオレンジ」のような色や形の指摘は除く（PR #26 の追試）
_TAIL_COUNT = re.compile(r"(尾|しっぽ)[^。]*?(本数|しか|足りな|余分|多い|少ない|設定は\s*\d+\s*本)")


def _pop_tail_counts(result: dict[str, Any]) -> list[str]:
    """検査が書いた尾の本数の指摘を、どの欄からも抜き出す。配置とガイドラインの禁止事項は残す。"""
    # ponytail: 「尾」の後に「〜本」がある文を本数の指摘とみなす。数字を漢数字で書かれたら取りこぼす
    moved: list[str] = []
    for key in _ISSUE_KEYS:
        counts = [item for item in result[key]
                  if _TAIL_COUNT.search(item) and "配置" not in item and not content_policy.is_violation(item)]
        result[key] = [item for item in result[key] if item not in counts]
        moved += counts
    return moved


def _layout_note(spec: dict[str, Any], layout: str) -> str:
    if cue_rules.is_scene(spec):
        return "1 体を、場面の中に溶け込ませて描いた絵。場面の物と重なったり、同じ種類の物が周りにあったりしてよい。"
    return _LAYOUT_NOTE[layout]


def _cue_lines(spec: dict[str, Any]) -> str:
    """検査に渡す、見分ける手がかり・番号の扱い・場面に溶け込む構図での許容範囲。"""
    lines = [
        "[見分ける手がかり]",
        f"- {cue_rules.names(spec)}",
        "- 手がかりが見えない、ほかの物に隠れている、崩れて読めない場合は、missing に「手がかり: 〜」として入れる。",
    ]
    if cue_rules.has(spec, "number"):
        lines.append("- 番号・紋章は、読める位置に、設定の字形で描かれていること。無ければ missing に入れる。")
    else:
        lines.append("- 番号・紋章は、この絵の手がかりではない。見えないこと、小さくて読めないこと、設定で服や髪の陰に"
                     "隠れている番号が描かれていないことは、missing にも「手がかり: 〜」にも入れない。変形前の姿での大きさの比より"
                     "明らかに大きい、設定に無い目立つ場所へ移っている、設定で隠れている番号が描かれている場合だけ、"
                     "violations に「番号: 〜」として入れる。")
    if cue_rules.is_scene(spec):
        lines += [
            "[構図: 場面に溶け込む]",
            "- 場面の物と重なる、間に挟まる、一部が隠れるのは指定どおり。輪郭の 3 分の 1 くらいまで隠れていても、"
            "見切れや重なりとして composition_issues に入れない。それ以上隠れて形が読めなければ shape_issues に入れる。",
            "- このキャラクターの顔・配色・番号が、場面のほかの物にも描かれていれば、violations に「取り違え: 〜」として入れる。",
            "- このキャラクターが変わった姿が 2 つ以上描かれていれば（表と裏を別の物として並べた場合を含む）、"
            "composition_issues に「体数: 〜」として入れる。",
            "- 床の接地影が無いこと、場面の物との大きさの関係は問題にしない。寸法は形の縦横比と厚みとして読む。",
            "- 手がかりに選んでいない特徴（尾の本数など）が、場面の物に隠れて確認できないことは、missing に入れない。",
        ]
    return "\n".join(lines)


def _requested_lines(spec: dict[str, Any]) -> str:
    """依頼された場面と追加の指定。ここに書かれた物を、検査が蛇足と数えないようにする。"""
    text = spec.get("requested") or ""
    if not text:
        return ""
    return ("[依頼された場面と追加の指定]\n"
            f"- {text}\n"
            "- ここに書かれた物・背景・小物（周りにある同じ種類の物を含む）は依頼どおりなので、蛇足として violations に入れない。")


def _detail_lines(spec: dict[str, Any]) -> str:
    """依頼者が指定した部位の割り当て・尾の配置・表情。検査が指定どおりの描写を指摘しないように、また照合に使う。"""
    lines = []
    if note := objects.assigned_note(spec):
        lines.append(f"- 部位の割り当て: {note}。割り当てた部位は、物のその部分として描かれていればよい。"
                     "割り当てた部分とは別に、人の腕・脚・手・靴・顔などの同じ部位が描かれていれば、composition_issues に"
                     "「部位: 〜」として入れる（左右の対は、物の部分の左右 1 つずつで数える）。")
    if spec.get("tail_layout"):
        lines.append(f"- 尾の配置の指定: {spec['tail_layout']}。尾の付き方がこの配置と違えば、missing に「尾: 配置が〜」として入れる。")
    if spec.get("expression"):
        lines.append(f"- 表情の指定: {spec['expression']}。穏やかでない表情でも、この指定どおりなら問題にしない。"
                     "指定と違う表情なら、violations に「表情: 〜」として入れる。")
    return "[依頼者の指定]\n" + "\n".join(lines) if lines else ""


def _object_inspection_prompt(character: dict[str, Any], spec: dict[str, Any], design: dict[str, Any],
                              has_official: bool, has_markup: bool, has_object_image: bool) -> str:
    """物品化のラフの検査。寸法は無いので、物として読めるかと、表面へ移した手がかりを見る。"""
    name, face = spec["name_ja"], spec["face"]["mode"]
    target = [
        f"- 物: {name}",
        *object_surface_rules(character),
        "- 配色と模様: 髪・肌・衣装の色と柄を、物の表面の配色と模様に移す。番号や紋章は物の表面に描く。",
        f"- 顔: {objects.face_text(spec)[0]}",
        f"- 腕: {objects.limb_text(spec, 'arms')[0]}",
        f"- 脚: {objects.limb_text(spec, 'legs')[0]}",
        f"- 耳と尾: {objects.appendage_text(spec)[0]}",
    ]
    face_rule = ("顔が無い、顔立ちや瞳の色が公式画像と違う場合は「顔: 〜」" if face == "keep"
                 else "顔が描かれていれば「顔: 描かない指定」")
    check_tail = not cue_rules.is_scene(spec) or cue_rules.has(spec, "tail")
    appendage_rule = "耳の種類・本数" + ("や尾の種類" if check_tail else "")
    appendage_rule += "が設定と違う場合に「〜: 設定ではどうか」の形で入れる。" + _TAIL_COUNT_RULE
    if not check_tail:
        appendage_rule += "尾は手がかりに選んでいないので確認しない。"
    composition_rule = (
        "見切れ、破綻した描写を入れる。場面の周囲にある物の個数は問題にしない。"
        if cue_rules.is_scene(spec) else "見切れ、物が 2 つ以上描かれている、破綻した描写を入れる。"
    )
    parts = [
        f"あなたはイラストの検査係です。1 枚目の画像は、{_SUBJECT}が"
        f"「{name}」という物になった姿（物品化）として生成されたラフです。{_layout_note(spec, 'single')}",
        "[変形先の物の指定]\n" + "\n".join(target),
        "[キャラクターの識別特徴（物の表面へ移す手がかり）]\n" + "\n".join(_identity_lines(character)),
        _cue_lines(spec),
        _requested_lines(spec),
        _detail_lines(spec),
        "\n".join(state_lines(character) + ["- この指定で変えた体型と衣装は、公式画像と違っていても violations や missing に入れない。"]
                  if state_lines(character) else []),
        observation_block(design, character),
        "[検査のしかた]\n"
        f"- shape_issues: 「{name}」として一目で読めない"
        + ("、変形先の参考の画像と形や構造が大きく違う" if has_object_image else "")
        + "、人の体の輪郭（頭・胴・肩・腰の形）が残りすぎている、腕・脚・耳・尾の扱いが指定と違う場合に入れる。\n"
        "- violations: 物の表面の配色や模様が、キャラクターの髪・肌・衣装の色と柄から取られていなければ「配色: 〜」、"
        f"{face_rule}、設定に無い装飾の描き足しは「蛇足: 〜」、説明文・ラベル・透かしは「文字: 〜」として入れる。"
        "見せる設定の番号が大きすぎる、または隠れている番号が描かれたときは「番号: 〜」。"
        "番号の側が逆なら「左右反転: 〜」。表面の模様にする着用物が立体で突き出すなら「装飾: 〜」。"
        + ("変形先の参考の画像にあるロゴ・文字・キャラクターの柄や配色が写っていれば「写し込み: 〜」として入れる。"
           if has_object_image else "") + "\n"
        "- missing: "
        + ("番号や紋章が物の表面に無い、位置や字形が違う場合と、" if cue_rules.has(spec, "number") else "")
        + appendage_rule
        + "同じ番号や紋章が 2 か所以上に描かれていれば「重複: 〜」として入れる。\n"
        "- composition_issues: " + composition_rule
        + "物の外へ出す腕・脚・耳・尾が設定より多い場合は、破綻として入れる。\n"
        "- 指定どおりの変化（体が物の形になる、衣装が色と柄として表面に移る、手足の収納）は問題にしない。"
        "物の素材感（ビニール、布、陶器、木など）、陰影による濃淡、角度の違いも問題にしない。" + _CLOSED_EYES_RULE
        + ("\n- 公式画像は、キャラクターの外見（配色・模様・顔立ち）の照合に使う。" if has_official else "")
        + ("\n- 「変形先の参考」の画像は、物の形・構造・素材感の照合にだけ使う。キャラクターの外見の基準ではない。"
           if has_object_image else "")
        + ("\n- 「赤入れ」の画像は公式画像ではなく、加筆の起点の絵に赤い印で修正の指示を描き込んだもの。"
           "印が指す場所が指示のとおりに直っていなければ「赤入れ未反映: 〜」、赤い印や指示の文字がラフに"
           "残っていれば「赤入れの印: 〜」として composition_issues に入れる。" if has_markup else ""),
        content_policy.inspection_line(character.get("content_restrictions")),
        "次の JSON だけを返してください（各配列は日本語の短い文。問題が無ければ空配列）:\n"
        '{"shape_issues": [], "violations": [], "missing": [], "composition_issues": []}',
    ]
    return "\n\n".join(part for part in [*parts, laterality.INSPECT] if part)


def _inspection_prompt(character: dict[str, Any], spec: dict[str, Any], layout: str, amount: float,
                       design: dict[str, Any], has_official: bool, has_markup: bool = False,
                       has_object_image: bool = False) -> str:
    if objects.is_object(spec):
        return _object_inspection_prompt(character, spec, design, has_official, has_markup, has_object_image)
    dims = spec["dimensions"]
    size = (
        f"幅 {dims['width']:g} × 高さ {dims['height']:g} × 奥行き {dims['depth']:g}"
        if dims["width"] is not None
        else f"幅は元の輪郭の {dims['width_factor']:g} 倍、高さ {dims['height']:g}、奥行き {dims['depth']:g}"
    )
    shape = [f"- 輪郭: {spec['silhouette_ja']}", f"- 顔: {spec['face_ja']}", f"- 面と衣装: {spec['surface_ja']}"]
    for limb, label in (("arms", "腕"), ("legs", "脚")):
        text = limb_text(spec, limb)
        if text:
            shape.append(f"- {label}: {text[0]}")
    appendage = appendage_text(spec)
    if appendage:
        shape.append(f"- 耳と尾: {appendage[0]}")
    shape.append(f"- 寸法（変形前の身長を 1 とした比）: {size}")
    if amount < 1.0:
        shape.append(f"- この絵は変形の途中（変形量 約 {round(amount * 100)}%）: {spec['midway_ja']}")
    check_tail = not cue_rules.is_scene(spec) or cue_rules.has(spec, "tail")
    tail_rule = "尾は種類と付き方を見る。" + _TAIL_COUNT_RULE if check_tail else (
        "尾は手がかりに選んでいないので、本数を確認しない。"
    )
    composition_rule = (
        "見切れ、破綻した描写を入れる。場面の周囲にある物の個数は問題にしない。"
        if cue_rules.is_scene(spec) else "見切れ、体数の誤り、破綻した描写を入れる。"
    )

    identity = _identity_lines(character)

    parts = [
        f"あなたはイラストの検査係です。1 枚目の画像は、{_SUBJECT}が"
        f"「{spec['name_ja']}」へ形状変化した姿として生成されたラフです。{_layout_note(spec, layout)}",
        "[形状の指定]\n" + "\n".join(shape),
        "[キャラクターの識別特徴]\n" + "\n".join(identity),
        ("[コアフォルダの姿から変形した子]\n- 元の姿は服を着ていない丸い体。人型の服（襟・ボタン・袖・シャツ・ドレス・靴など）や、"
         "形状に巻き付くベルト・紐が描かれていれば、violations に「人型の服: 〜」として入れる。"
         "体の配色は公式画像のコアフォルダの姿と照合する。" if character.get("form") == "corefolder" else ""),
        _cue_lines(spec),
        _requested_lines(spec),
        _detail_lines(spec),
        "\n".join(state_lines(character) + ["- この指定で変えた体型と衣装は、公式画像と違っていても violations や missing に入れない。"]
                  if state_lines(character) else []),
        observation_block(design, character),
        "[検査のしかた]\n"
        "- shape_issues: 輪郭が指定の形状でない、縦横比や厚みが大きく違う、顔の位置が違う、"
        "腕・脚・耳・尾の扱いが指定と違う場合に入れる。手・袖・脚・靴の収納や突出の違反には「手足: 」を付ける。"
        + ("薄い面の中に、小さく描いた全身像・余白・背景・枠があり、体が面になった姿ではなく"
           "「全身の絵が描かれた板」に見える場合は、「絵の描かれた板: 〜」として入れる。" if is_sheet(spec) else "")
        + "\n"
        "- violations: 設定に無い装飾や部位の描き足しは「蛇足: 〜」、左右で異なる要素が公式画像と"
        "逆なら「左右反転: 〜」、説明文・ラベル・透かしは「文字: 〜」として入れる。\n"
        "- 見える部位の色相が公式と明らかに違えば、violations に「配色: 部位・描かれた色・設定色」と入れる。"
        "陰影や隠れた部位は含めない。同じ指摘を missing に重ねて書かない。\n"
        "- missing: 識別特徴が無い、数が違う、位置が違う場合に"
        f"「〜: 設定ではどうか」の形で入れる。{tail_rule}"
        + ("番号や紋章は位置と字形を確認し、" if cue_rules.has(spec, "number") else "") + "重複は 1 体の 1 つの姿または五方向図の 1 方向図の内部だけで判定する。"
        "同じ姿で同じ番号を増やした場合は「番号の重複: 」を付ける。sequence の別の姿や五方向図の別方向図に同じ記号が描かれている場合は重複にしない。\n"
        "- composition_issues: " + composition_rule
        + "腕・脚・靴・耳などの部位が設定より多い（靴が 4 つ、脚が 2 組など）場合は、破綻として入れる。\n"
        "- 指定どおりの変形（顔の拡大、衣装が面に沿う、手足の収納）は問題にしない。"
        "陰影による濃淡、ポーズや角度の違いも問題にしない。" + _CLOSED_EYES_RULE
        + ("\n- 2 枚目以降は公式画像。キャラクターの外見はこれと照合する。" if has_official else "")
        + ("\n- 最後の 1 枚（赤入れ）は公式画像ではなく、加筆の起点の絵に赤い印で修正の指示を描き込んだもの。"
           "印が指す場所が指示のとおりに直っていなければ「赤入れ未反映: 〜」、赤い印や指示の文字がラフに"
           "残っていれば「赤入れの印: 〜」として composition_issues に入れる。" if has_markup else ""),
        content_policy.inspection_line(character.get("content_restrictions")),
        "次の JSON だけを返してください（各配列は日本語の短い文。問題が無ければ空配列）:\n"
        '{"shape_issues": [], "violations": [], "missing": [], "composition_issues": []}',
    ]
    return "\n\n".join(part for part in [*parts, laterality.INSPECT] if part)


def inspect_joint_member(image: Path, *, character: dict[str, Any], spec: dict[str, Any], design: dict[str, Any],
                         references: list[dict[str, Any]], others: list[str], vision: Vision) -> dict[str, Any]:
    """合同の完成画像のうち、1 体だけをラフと同じ観点で検査する。直しはしない。

    合同の清書は、取り違えの検査しかしていなかった。ラフの検査を通った特徴が清書で崩れても気付けない。
    数え上げはパイプラインで完成画像ごとに行う。
    """
    official = [ref for ref in references if ref.get("official")]
    # 構図の文（場面に溶け込む構図では別の文）を、誰を検査するかの文に置き換える（PR #26 のレビュー）
    prompt = _inspection_prompt(character, spec, "single", 1.0, design, bool(official)).replace(
        _layout_note(spec, "single"),
        f"この絵には {character['name_ja']} のほかに {'、'.join(others)} も描かれている。"
        f"造形・設定の違いを検査するのは {character['name_ja']} の 1 体だけ。"
        "この検査では、ほかのキャラクター、場面の物と背景、体数、見切れは問題にしない。"
        "ガイドラインの共通の違反行為は背景や小物を含む画像全体を見て、この作品・人物の条件はこの 1 体に適用する。"
        "番号の左右はこの1体の物の正面・顔・向きから求める。隣の個体や画面全体の左右は基準にしない。", 1)
    images = [("検査対象の完成画像", image)] + [(f"公式画像: {ref['role']}", ref["path"]) for ref in official[:2]]
    try:
        raw = vision(prompt, images)
        if [key for key in _ISSUE_KEYS if not isinstance(raw.get(key), list)]:
            raise ProviderError("検査の答えに項目が欠けているか型が違います")
    except ProviderError as err:
        return {key: [] for key in _ISSUE_KEYS} | {"skipped": True, "error": str(err)}
    found: dict[str, Any] = {key: [str(v) for v in raw[key] if v] for key in _ISSUE_KEYS}
    found["tail_counts"] = _pop_tail_counts(found)
    found["skipped"] = False
    return found


def inspect_joint_mixing(image: Path, characters: list[dict[str, Any]], vision: Vision,
                         basis: list[Path] | None = None) -> dict[str, Any]:
    """合同の完成画像で、体数が合っているか、識別記号が持ち主以外のキャラクターに描かれていないかを見る。

    ``basis`` は各キャラクターの検査を通ったラフ（``characters`` と同じ順）。渡すと、それを配色の基準にして、
    ほかのキャラクターの色が混ざっていないかも見る（2026-11-25 の寝室で、63 の背もたれの髪色が 26 のピンクに
    寄ったが、識別記号だけの検査では拾えなかった。GeneratorsAI の合同の検査と同じ観点）。
    見つけた取り違えと検査状態を返す。清書のやり直し判定にも使う。
    """
    basis = basis or []
    listed = "\n".join(
        f"- {character['name_ja']}: " + (" / ".join(character["appearance_details"]) or "（文字の設定資料なし）")
        for character in characters
    )
    prompt = mixing_prompt(listed, len(characters), has_colour_basis=bool(basis))
    images = [("検査対象の完成画像", image)] + [
        (f"配色の基準: {character['name_ja']}（検査を通ったラフ）", path) for character, path in zip(characters, basis)]
    try:
        raw = vision(prompt, images)
        found = mixed_issues(raw)
    except (ProviderError, ValueError) as err:
        print(f"[WARN] Stage 5: {image.name} の取り違えの検査に失敗しました: {err}")
        return {"mixed": [], "skipped": True, "error": str(err)}
    return {"mixed": found, "skipped": False}


#: 清書をやり直すきっかけにする指摘（形状の指摘はすべて）。2026-11-24 の 63 のソファで、赤入れの指摘が出ても
#: 清書をやり直さず、消したブーツと大きな番号が完成画像に残った。
_RETRY_PREFIXES = {
    "composition_issues": ("赤入れ未反映", "赤入れの印", content_policy.VIOLATION_PREFIX),
    # 尾の本数の指摘は _pop_tail_counts が tail_counts へ移すので、ここに残る「尾」は配置などの指摘だけ
    "missing": ("尾", "番号", "重複", "配色", content_policy.VIOLATION_PREFIX),
    "violations": ("番号", "重複", "配色", content_policy.VIOLATION_PREFIX, "装飾", *laterality.PREFIXES),
}


def _measured_issues(measured: dict[str, Any], character: dict[str, Any], result: dict[str, list[str]],
                     spec: dict[str, Any] | None = None) -> None:
    """数えさせた値を設定と照合し、食い違いを指摘に加える（1 体だけを描く絵が対象）。

    尾の本数の食い違いは指摘にせず、``tail_counts`` に記録だけを残す（:data:`_TAIL_COUNT_RULE`）。

    物品化では、耳と尾の形を保つ指定のときだけ尾を照合し、体数は照合しない（顔の無い物は 0 体と数えられる）。
    場面に溶け込む構図では、尾を手がかりに選んだときだけ尾を照合し（選ばなければ隠れてよい）、体数は照合しない
    （周りの同じ種類の物まで数えられる）。
    """
    is_object = bool(spec) and objects.is_object(spec)
    scene = bool(spec) and cue_rules.is_scene(spec)
    tips, expected = measured.get("tail_tips"), character.get("tail_count")
    if is_object and spec["appendages"] != "keep":
        expected = None
    if spec and (spec.get("parts") or {}).get("tail"):        # 尾が物の部分になる指定では、尾を数えない
        expected = None
    if scene and not cue_rules.has(spec, "tail"):
        expected = None
    if isinstance(tips, list) and expected and len(tips) != expected:
        where = "、".join(str(tip.get("position") or "?") for tip in tips if isinstance(tip, dict))
        layout = f"配置は「{spec['tail_layout']}」のとおりにし、" if spec and spec.get("tail_layout") else ""
        # 多いときに「すべての先端が見えるように」と頼むと、5 本の絵に 4 本を描き足させる（2026-11-26 の 24）
        fix = (f"{expected} 本すべての先端が見えるように描く" if len(tips) < expected
               else f"余分な尾を消して {expected} 本にする")
        result.setdefault("tail_counts", []).append(
            f"尾: 先端が見えているのは {len(tips)} 本（{where or 'なし'}）。設定は {expected} 本なので、{layout}{fix}")
    numbers: dict[str, list[str]] = {}
    for item in measured.get("numbers") or [] if not scene else []:   # 場面の物（カードなど）の数字は数えない
        text = "".join(str(item.get("text") or "").split()) if isinstance(item, dict) else ""
        if any(ch.isdigit() for ch in text):
            numbers.setdefault(text, []).append(str(item.get("position") or "?"))
    marking = _marking_text(character)
    if marking in numbers and _hidden_number(character) and not cue_rules.has(spec, "number"):
        # 検査の目は、隠れている番号が描かれていても見逃した（2026-11-26 の 58 の箱の側面に「58」）。数えた結果で決める。
        # 本人の番号の字だけを見る（時計の文字盤など、変形先の物の数字は消させない。PR #26 のレビュー）
        result["violations"].append(
            f"番号: 設定では隠れている番号が描かれている（{marking} が {numbers[marking][0]}）。番号を消す")
    for text, places in numbers.items():
        if len(places) > 1:
            result["violations"].append(
                f"番号: 「{text}」が {len(places)} か所（{'、'.join(places)}）に描かれている。設定の位置に 1 つだけ描く")
    figures = measured.get("figure_count")
    if isinstance(figures, int) and figures != 1 and not is_object and not scene:
        result["composition_issues"].append(f"体数: {figures} 体描かれている。1 体だけを描く")


def inspect_rough(image: Path, prompt: str, official: list[dict[str, Any]], vision: Vision,
                  character: dict[str, Any], layout: str, markup: dict[str, Any] | None = None,
                  spec: dict[str, Any] | None = None, target: dict[str, Any] | None = None) -> dict[str, Any]:
    """1 枚を検査する。Vision が失敗したら ``skipped`` を立てて返す。``target`` は物品化の変形先の参考。"""
    images = [("検査対象のラフ", image)] + [(f"公式画像: {ref['role']}", ref["path"]) for ref in official[:2]]
    if target:
        images.append(("変形先の参考（物の形と素材感。キャラクターの外見の基準ではない）", target["path"]))
    if markup:
        images.append(("赤入れ（加筆の起点への指示書き。公式画像ではない）", markup["path"]))
    try:
        raw = vision(prompt, images)
        # 項目の欠けた答えを空の指摘として読むと、検査していない絵が「指摘なし」になる（PR #21 のレビュー）
        missing_keys = [key for key in _ISSUE_KEYS if not isinstance(raw.get(key), list)]
        if missing_keys:
            raise ProviderError(f"検査の答えに項目が欠けているか型が違います: {', '.join(missing_keys)}")
    except ProviderError as err:
        return {key: [] for key in _ISSUE_KEYS} | {"overall_ok": True, "skipped": True, "error": str(err)}
    result: dict[str, Any] = {
        key: [str(v) for v in raw.get(key) or [] if v] if isinstance(raw.get(key), list) else []
        for key in _ISSUE_KEYS
    }
    measured = measure(image, vision) if layout == "single" else {}
    _measured_issues(measured, character, result, spec)
    result["tail_counts"] = result.get("tail_counts", []) + _pop_tail_counts(result)
    result["measurements"] = measured
    result["overall_ok"] = not any(result[key] for key in _ISSUE_KEYS)
    result["skipped"] = False
    return result


def inspect_final(image: Path, *, character: dict[str, Any], spec: dict[str, Any], layout: str, amount: float,
                  design: dict[str, Any], references: list[dict[str, Any]], vision: Vision) -> dict[str, Any]:
    """1 体の完成画像を、ラフと同じ観点で検査する。清書のやり直し判定にも使う。

    清書で入る破綻（番号の重複、部位の数）は、ラフの検査では見つけられない。2026-11-21 の 58 のカードで、
    完成画像に番号が 2 か所、靴が 4 つ描かれた。
    """
    official = [ref for ref in references if ref.get("official")]
    markup = next((ref for ref in references if ref.get("kind") == "markup"), None)
    target = next((ref for ref in references if ref.get("kind") == "object"), None)
    prompt = _inspection_prompt(character, spec, layout, amount, design, bool(official), bool(markup), bool(target))
    analysis = inspect_rough(image, prompt, official, vision, character, layout, markup, spec, target)
    found: dict[str, Any] = {key: analysis[key] for key in _ISSUE_KEYS}
    found["tail_counts"] = analysis.get("tail_counts", [])
    found["skipped"] = analysis["skipped"]
    if analysis.get("error"):
        found["error"] = analysis["error"]
    # 検査か数えが失敗した完成画像を「指摘なし」で返さない（2026-11-25 の 57 の真球で、Vision が尾を数えるのを
    # 断り、7 本に届かない絵が ok になった）。``unverified`` の絵は、やり直しのきっかけにも、やり直しとの比較にも使わない
    error = analysis.get("error") or (analysis.get("measurements") or {}).get("error")
    found["unverified"] = bool(error)
    if error:
        found["missing"].append(f"未確認: 検査の一部ができなかったため、番号・体数を確かめていない。"
                                f"画像で数えて確かめる（{error}）")
    return found


def final_issues(found: dict[str, Any]) -> list[str]:
    """:func:`inspect_final` の指摘を、1 本の並びにする。"""
    return [item for key in _ISSUE_KEYS for item in found[key]]


def retry_issues(found: dict[str, Any]) -> list[str]:
    """清書をやり直すきっかけにする指摘: 形状、赤入れ、尾の配置、番号、配色。"""
    issues = list(found["shape_issues"])
    for key, prefixes in _RETRY_PREFIXES.items():
        issues += [item for item in found[key] if item.lstrip().startswith(prefixes)]
    return issues


def _issue_lines(analysis: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(直すこと, 必ず描くこと) に分ける。"""
    fix = analysis["shape_issues"] + analysis["violations"] + analysis["composition_issues"]
    return fix, analysis["missing"]


def _keep_shape_lines(spec: dict[str, Any]) -> list[str]:
    """部分修正で保たせる形: 輪郭（物品化は物の名前）と、手足・耳と尾の扱い。"""
    if objects.is_object(spec):
        return [f"- 物: 「{spec['name_ja']}」として読める形のまま。人の体の輪郭（頭・胴・肩・腰）を戻さない。",
                f"- 顔: {objects.face_text(spec)[0]}",
                f"- 腕: {objects.limb_text(spec, 'arms')[0]}",
                f"- 脚: {objects.limb_text(spec, 'legs')[0]}",
                f"- 耳と尾: {objects.appendage_text(spec)[0]}"]
    lines = [f"- 輪郭: {spec['silhouette_ja']}"]
    for limb, label in (("arms", "腕"), ("legs", "脚")):
        text = limb_text(spec, limb)
        if text:
            lines.append(f"- {label}: {text[0]}")
    appendage = appendage_text(spec)
    if appendage:
        lines.append(f"- 耳と尾: {appendage[0]}")
    return lines


def _fix_prompt(character: dict[str, Any], spec: dict[str, Any], layout: str, amount: float,
                refs: list[dict[str, Any]], notes: list[str]) -> str:
    """ラフを起点にした部分修正のプロンプト。元の作画指定の全文は付けない。

    全文を付けると、編集が「最初から描く」指示として読まれ、描き直しに寄る。GeneratorsAI は同じ理由で、i2i の
    修正には短い最小修正の指示だけを使う（#25 の 2）。2026-11-25 の 57 の真球では、全文と人型の公式画像を受けた
    GPT Image の修正が、尾を足す代わりに手と靴を球の外へ出した。変形の途中（``amount`` < 1）の絵では、完成形の
    輪郭の代わりに途中の姿を保たせる（完成形を書くと、編集が変形を完了させてしまう。PR #26 のレビュー）。
    """
    keep = _keep_shape_lines(spec)
    if amount < 1.0:
        keep = [f"- 変形の途中（変形量 約 {round(amount * 100)}%）: {spec['midway_ja']}",
                "- まだ完成形にはしない。参照1 の途中の姿のまま保つ。"]
    lines = [
        "[修正の依頼 — 最小修正]",
        f"参照1 は、{character['name_ja']} が{'「' + spec['name_ja'] + '」になった' if objects.is_object(spec) else '形状変化した'}"
        f"姿のラフです。{_layout_note(spec, layout)}",
        "構図・画風・線と塗り・形状の輪郭と、問題の無い部分は参照1 のまま保ち、次の点だけを最小限の変更で直してください。"
        "最初から描き直さないでください。",
        "",
        *notes,
        "",
        "[保つこと]",
        *keep,
        *_identity_lines(character),
        *[line for line in state_lines(character) if line.startswith("-")],
        # 通常の作画と同じ、原著作者のガイドラインの段落（描かない表現・説明と条件）。直した絵も再検査する（#62）
        *content_policy.prompt_lines(character.get("content_restrictions")),
        "",
        "[参照画像の扱い]",
        *[f"- 参照{i}: {ref['role']}" for i, ref in enumerate(refs, start=1)],
    ]
    if any(ref.get("official") for ref in refs):
        lines.append("- 公式画像は、顔立ち・髪・瞳・配色・耳・尾・番号の字形の照合にだけ使う。体の形・頭身・ポーズ・手足は写さない"
                     "（形は参照1 のまま）。")
    if any(ref.get("kind") == "object" for ref in refs):
        lines.append("- 変形先の参考は、物の形・構造・素材感の照合にだけ使う。ロゴ・文字・柄・配色は写さない。")
    lines += [
        "- 画像内に説明文・ラベル・署名・透かしを入れない。",
        "Edit reference 1 minimally: fix only the listed points and keep its composition, style, shape outline"
        " and everything else unchanged. Use the official references only to check the character's design,"
        " never their body shape, pose or limbs.",
    ]
    return "\n".join(lines)


def _rank(entry: dict[str, Any], final: dict[str, Any]) -> tuple[int, int, int]:
    """並べ替えのキー。``final`` は、修正した絵なら再検査の結果、そうでなければ最初の検査の結果。

    確かめて指摘の無い絵 → 確かめて指摘の残った絵（少ない順）→ 検査か数え上げを断られた絵 → 修正に失敗した元のラフ。
    同じ段では、元のラフを修正した絵より前にする。断られた絵は、指摘 0 件に見えても確かめていないので後ろにする
    （2026-11-26 の 120940 で、数えるのを断られたラフが清書の基準になった。検査そのものを断られた絵は
    measurements を持たないので、skipped も見る）。
    """
    fix, must = _issue_lines(final)
    count = len(fix) + len(must)
    unverified = bool(final["skipped"] or (final.get("measurements") or {}).get("error"))
    edited = int(entry["action"] in ("corrected", "regenerated"))
    if entry["action"] == "kept_after_failed_fix":
        return 3, count, edited
    if unverified:
        return 2, count, edited
    return (0 if not count else 1), count, edited


def correct_roughs(
    roughs: list[Path],
    *,
    compose: Compose,
    character: dict[str, Any],
    spec: dict[str, Any],
    layout: str,
    amount: float,
    design: dict[str, Any],
    references: list[dict[str, Any]],
    stage_dir: Path,
    aspect: str,
    generator: Generator,
    vision: Vision,
    editor: Generator | None = None,
    allow_mirror: bool = False,
) -> dict[str, Any]:
    """``{"passed", "corrected", "all", "log", "remaining", "content", "content_blocked"}`` を返す。``all`` は、
    修正した絵は再検査の結果で、問題の少なかった順（:func:`_rank`）。

    原著作者のガイドラインの禁止事項が最後の検査で残った絵と、内容を検査できなかった絵（``unchecked``）は
    ``all`` から外して ``content_blocked`` に入れる（清書にも MCP のリンクにも渡さない。#62）。``content`` は ``all`` と ``content_blocked`` の画像ごとの内容判定
    （:func:`content_policy.verdict`。検査できなかった絵は ``unchecked``）。

    ``references`` は Stage 3 でラフに添付した参照。作り直しには同じものを、ラフを起点にした修正には
    Stage 4 へ渡す役割の参照のうち、公式画像 2 枚と物品化の変形先の参考だけを添付する。
    作り直しは ``generator``、ラフを起点にした修正は ``editor``（既定は ``generator``）で行う。
    """
    stage_dir.mkdir(parents=True, exist_ok=True)
    official = [ref for ref in references if ref.get("official")]
    markup = next((ref for ref in references if ref.get("kind") == "markup"), None)
    target = next((ref for ref in references if ref.get("kind") == "object"), None)
    inspection = _inspection_prompt(character, spec, layout, amount, design, bool(official), bool(markup),
                                    bool(target))
    (stage_dir / "inspection_prompt.txt").write_text(inspection, encoding="utf-8")

    passed: list[Path] = []
    corrected: list[Path] = []
    ranked: list[tuple[tuple[int, int, int], Path]] = []
    remaining: dict[Path, list[str]] = {}
    log: list[dict[str, Any]] = []
    content: dict[Path, dict[str, Any]] = {}
    blocked: list[Path] = []
    restrictions = [character.get("content_restrictions")]
    for index, rough in enumerate(roughs, start=1):
        analysis = inspect_rough(rough, inspection, official, vision, character, layout, markup, spec, target)
        fix, must = _issue_lines(analysis)
        sides = [issue for issue in analysis["violations"] if issue.lstrip().startswith(laterality.PREFIXES)]
        issue_count = len(fix) + len(must)
        entry: dict[str, Any] = {"rough_index": index, "file": rough.name, **analysis, "action": "passed"}
        result_path = rough
        if analysis["skipped"]:
            print(f"[WARN] Stage 4: ラフ {index} を検査できませんでした: {analysis['error']}")
        elif issue_count:
            # 作り直しは形状の指摘だけで決める（GeneratorsAI も「形態として存在しない特徴」の件数だけで決める）。
            # 左右反転・番号・蛇足は部分修正で直せる。gpt-6.2-sol は 1 枚に 10 件以上を具体的に挙げ、違反まで数えると
            # ラフが全部作り直しになった（2026-11-26 の 132502。#25）
            severe = len(analysis["shape_issues"]) >= SEVERE_THRESHOLD
            if severe:
                fix = [item for item in fix if item not in sides]
            notes = []
            if fix:
                notes.append("直すこと:\n" + "\n".join(f"- {item}" for item in fix))
            if must:
                notes.append("必ず描くこと（設定どおりに）:\n" + "\n".join(f"- {item}" for item in must))
            if severe:
                action, stem = "regenerated", f"rough_{index:02d}_regen"
                refs = references
                text = ("[前回のラフで見つかった問題]\n" + "\n".join(notes)
                        + "\n上の問題を解消して、最初から描き直してください。\n\n" + compose(refs))
            else:
                # 公式画像は、検査と同じ 2 枚まで。多く渡すほど、人型の体へ引き戻される
                action, stem = "corrected", f"rough_{index:02d}_corrected"
                stage4 = for_stage(references, 4)
                refs = [{"path": rough, "rel": rough.name, "role": "修正対象のラフ", "official": False},
                        *[ref for ref in stage4 if ref.get("official")][:2],
                        *[ref for ref in stage4 if not ref.get("official")]]
                text = _fix_prompt(character, spec, layout, amount, refs, notes)
                if sides:
                    refs[0]["required"] = True
                    text += "\n" + laterality.EDIT
            try:
                draw = generator if severe else (editor or generator)
                made = draw(text, references=refs, out_dir=stage_dir, stem=stem, aspect=aspect, count=1)
                result_path = made.files[0]
                corrected.append(result_path)
                entry.update(action=action, output=result_path.name, model=made.model)
            except ProviderError as err:
                entry.update(action="kept_after_failed_fix", error=str(err))
                print(f"[WARN] Stage 4: ラフ {index} の修正に失敗したため、元のラフを使います: {err}")
        if entry["action"] in ("passed", "kept_after_failed_fix"):
            passed.append(rough)
        final = analysis
        if entry["action"] in ("corrected", "regenerated"):
            # 直した絵を同じ観点でもう一度検査し、その結果で並べる（GeneratorsAI と同じ。#25 の 3）。
            # 作り直しは最初から描いた絵なので、元のラフより悪くなることもある
            final = inspect_rough(result_path, inspection, official, vision, character, layout, markup, spec, target)
            entry["recheck"] = final
            side_edit = entry["action"] == "corrected" and bool(sides)
            if side_edit:
                eligible = (not final["skipped"] and not (final.get("measurements") or {}).get("error")
                            and not any(v.lstrip().startswith(laterality.PREFIXES) for v in final["violations"])
                            and all(len(final[k]) <= len(analysis[k]) for k in _ISSUE_KEYS))
                check = (laterality.check_edit(rough, result_path, sides, vision, allow_mirror=allow_mirror)
                         if eligible else {"accepted": False})
                entry["side_edit_check"] = check
                if not check["accepted"]:
                    corrected.remove(result_path)
                    passed.append(rough)
                    entry["action"] = "kept_after_rejected_edit"
                    result_path, final = rough, analysis
            result_note = "未確認" if final["skipped"] else f"指摘 {_rank(entry, final)[1]} 件"
            print(f"[INFO] Stage 4: ラフ {index} の再検査後に採用した画像: {result_path.name}（{result_note}）")
            if side_edit:
                entry["kept"] = result_path.name
        judged = content[result_path] = content_policy.verdict([final], restrictions)
        # 採用した画像（ラフのままなら stage3 側）と、その内容判定。MCP の記録はこれを見てリンクを作る
        entry.update(result=result_path.relative_to(stage_dir.parent).as_posix(), content=judged)
        if not content_policy.releasable(judged):
            # 禁止事項の残る絵と、内容を検査できなかった絵は、形の指摘が少なくても清書の基準にしない
            blocked.append(result_path)
            state = "禁止事項が残った" if judged["status"] == "violation" else "内容を検査できなかった"
            print(f"[WARN] Stage 4: ラフ {index} の採用画像 {result_path.name} は、ガイドラインの{state}ため、"
                  f"清書に使いません: {judged['reason']}")
            log.append(entry)
            continue
        if not final["skipped"]:
            remaining[result_path] = final_issues(final)
        ranked.append((_rank(entry, final), result_path))
        log.append(entry)
        print(f"[INFO] Stage 4: ラフ {index} → {entry['action']}（指摘 {issue_count} 件）")

    (stage_dir / "analysis_log.json").write_text(
        json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ordered = [path for _, path in sorted(ranked, key=lambda item: item[0])]
    return {"passed": [path for path in passed if path not in blocked], "corrected": corrected, "all": ordered,
            "log": log, "remaining": remaining, "content": content, "content_blocked": blocked}
