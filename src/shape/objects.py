"""shape/objects.py — 物品化（家具や道具などの「物」への変形）の仕様。

形状番号（Mode）の変形と違い、シェーダーの寸法を持たない。変形先は名前で指定し、変形先の参考画像
（入力画像の役割 ``object``）は任意。同じキャラクターだと分かる手がかりは、配色と模様（必須）、
顔（``keep`` か ``none``）、耳と尾、腕と脚の扱いで残す。

仕様の辞書は ``modes.build_shape_spec`` と同じキーを持ち、``kind`` が ``"object"`` になる。
寸法（``dimensions``）は None。
"""

from __future__ import annotations

from typing import Any

from .modes import APPENDAGE_CHOICES, LIMB_CHOICES
from .vrc_source import ShapeSourceError

FACE_CHOICES = ("keep", "none")
MAX_NAME = 60

_FACE_TEXT = {
    "keep": (
        "顔（目・口・表情）を、物の正面として自然な位置の表面に 1 つ描く。顔立ちと瞳の色は元のまま。",
        "Draw one face (eyes, mouth, expression) on the surface where the object's front naturally is,"
        " keeping the original facial features and eye colour.",
    ),
    "none": (
        "顔は描かない。配色・模様・識別記号で同じキャラクターだと分かるようにする。",
        "Draw no face; the colours, patterns and markings alone must identify the character.",
    ),
}
_LIMB_TEXT = {
    "keep": ("元の太さのまま物の外へ出す。", "kept at their original thickness, extending outside the object."),
    "fold": ("物の中へ収める。表面には袖や手、靴の色が模様として見える。",
             "folded into the object; the sleeves, hands or shoes show only as colour on its surface."),
    "hide": ("描かない。", "not drawn."),
}
_APPENDAGE_TEXT = {
    "keep": (
        "耳と尾は元の形と本数のまま物の外側へ出し、付け根を物の表面につなぐ。",
        "Ears and tail keep their original form and count, protruding from the object with their bases"
        " attached to its surface.",
    ),
    "integrate": (
        "耳と尾は物の表面へ統合し、面に沿った絵柄として描く。種類と本数が数えられるように描く。",
        "Ears and tail are merged into the object and drawn as artwork lying on its surface, still countable"
        " and recognisable.",
    ),
}


def is_object(spec: dict[str, Any]) -> bool:
    return spec.get("kind") == "object"


def shape_label(spec: dict[str, Any]) -> str:
    """変形先の呼び名（記録と一覧に使う）。形状は「Mode 04 真球」、物品化は「物品化「名前」」。"""
    if is_object(spec):
        return f"物品化「{spec['name_ja']}」"
    return f"Mode {spec['mode']:02d} {spec['name_ja']}"


def build_object_spec(
    name: str,
    *,
    face: str | None = None,
    arms: str | None = None,
    legs: str | None = None,
    appendages: str | None = None,
    height_cm: float | None = None,
) -> dict[str, Any]:
    """物品化 1 つぶんの仕様を組み立てる。腕と脚の既定は収納（fold）、耳と尾の既定は形を保つ（keep）。"""
    label = " ".join(str(name or "").split())
    if not label:
        raise ShapeSourceError("--object には、変形先の物の名前を指定してください（例: シャチ型の浮き輪）。")
    if len(label) > MAX_NAME:
        raise ShapeSourceError(f"--object の名前は {MAX_NAME} 文字までです。細かい指定は --extra に書いてください。")
    for value, choices, flag in ((face, FACE_CHOICES, "--face"), (arms, LIMB_CHOICES, "--arms"),
                                 (legs, LIMB_CHOICES, "--legs"), (appendages, APPENDAGE_CHOICES, "--appendages")):
        if value is not None and value not in choices:
            raise ShapeSourceError(f"{flag} は {' / '.join(choices)} のいずれかを指定してください: {value}")
    return {
        "kind": "object",
        "mode": None,
        "key": "object",
        "name_ja": label,
        "name_en": label,
        "size": 1.0,
        "limbs": {"control": "selectable", "arms": arms or "fold", "legs": legs or "fold"},
        "appendages": appendages or "keep",
        "dimensions": None,
        "dimensions_cm": None,
        "face": {"rule": "object", "mode": face or "keep"},
        "before": {"height_cm": height_cm},
        "parts": {}, "tail_layout": "", "expression": "",
        "warnings": [],
    }


#: 物の部分に当てられる体の部位（``--part 部位=物の部分``）。並びはプロンプトに書く順。
PARTS: dict[str, str] = {
    "head": "頭", "face": "顔", "chest": "胸", "torso": "胴", "waist": "腰", "hips": "尻",
    "arms": "腕", "legs": "脚", "ears": "耳", "tail": "尾",
}
MAX_PART = 40
MAX_DETAIL = 200


def parse_parts(items: list[str] | dict[str, str] | None) -> dict[str, str]:
    """``["arms=肘掛け", …]`` か ``{"arms": "肘掛け"}`` を、PARTS の並びの辞書にする。知らない部位は ValueError。"""
    pairs = list(items.items()) if isinstance(items, dict) else [
        tuple(item.split("=", 1)) if "=" in item else (item, "") for item in items or []]
    parts: dict[str, str] = {}
    for key, value in pairs:
        key, value = key.strip(), " ".join(str(value).split())
        if key not in PARTS:
            raise ShapeSourceError(f"--part の部位は {' / '.join(PARTS)} のいずれかです（例: arms=肘掛け）: {key}")
        if not value or len(value) > MAX_PART:
            raise ShapeSourceError(f"--part {key} には、物の部分の名前を {MAX_PART} 文字以内で指定してください。")
        parts[key] = value
    return {key: parts[key] for key in PARTS if key in parts}


def apply_details(spec: dict[str, Any], *, parts: dict[str, str] | None = None, tail_layout: str = "",
                  expression: str = "") -> dict[str, Any]:
    """部位の割り当て（物品化だけ）、尾の配置、表情を仕様に書き足す。矛盾する組み合わせは ShapeSourceError。"""
    parts = parts or {}
    tail_layout, expression = " ".join(tail_layout.split()), " ".join(expression.split())
    for value, flag in ((tail_layout, "--tail-layout"), (expression, "--expression")):
        if len(value) > MAX_DETAIL:
            raise ShapeSourceError(f"{flag} は {MAX_DETAIL} 文字までです。")
    if parts and not is_object(spec):
        raise ShapeSourceError("--part（体の部位を物の部分に当てる指定）は、物品化（--object）のときだけ使えます。")
    no_face = (spec.get("face") or {}).get("mode") == "none"
    if no_face and "face" in parts:
        raise ShapeSourceError("--face none と --part face=… は同時に指定できません（顔を描かない指定と、顔を描く場所の指定）。")
    if no_face and expression:
        raise ShapeSourceError("--face none と --expression は同時に指定できません（顔を描かないので表情を描けません）。")
    if "tail" in parts and tail_layout:
        raise ShapeSourceError("--part tail=… と --tail-layout は同時に指定できません（尾が物の部分になるので、尾の配置はありません）。")
    spec.update(parts=parts, tail_layout=tail_layout, expression=expression)
    return spec


def _part(spec: dict[str, Any], key: str) -> str:
    return (spec.get("parts") or {}).get(key, "")


def part_lines(spec: dict[str, Any]) -> list[str]:
    """頭・胸・胴・腰・尻の割り当て（顔・腕・脚・耳・尾は、それぞれの行で扱う）。"""
    lines = []
    for key in ("head", "chest", "torso", "waist", "hips"):
        if part := _part(spec, key):
            label = PARTS[key]
            lines.append(f"- {label}: {spec['name_ja']}の「{part}」になる。{label}の色・柄・形の特徴を「{part}」へ移し、"
                         f"物の外に人の{label}は描かない。")
    return lines


def assigned_note(spec: dict[str, Any]) -> str:
    """検査に渡す、割り当てた部位の一覧（無ければ空）。"""
    parts = spec.get("parts") or {}
    return "、".join(f"{PARTS[key]}→「{value}」" for key, value in parts.items())


def face_text(spec: dict[str, Any]) -> tuple[str, str]:
    if part := _part(spec, "face"):
        return (f"顔（目・口・表情）を「{part}」の表面に 1 つ描く。顔立ちと瞳の色は元のまま。",
                f"Draw one face (eyes, mouth, expression) on the \"{part}\", keeping the original facial features"
                " and eye colour.")
    return _FACE_TEXT[spec["face"]["mode"]]


def limb_text(spec: dict[str, Any], limb: str) -> tuple[str, str]:
    if part := _part(spec, limb):
        label = PARTS[limb]
        wear, extra = ("袖と手", "手") if limb == "arms" else ("脚の衣装と靴", "靴")
        banned = "arms or hands" if limb == "arms" else "legs or shoes"     # 割り当てた側の部位だけを禁じる
        return (f"{spec['name_ja']}の「{part}」になる。{wear}の色と柄を「{part}」へ移す。"
                f"物の外に人の{label}・{extra}は描かない。左右の対は「{part}」の左右 1 つずつで数える。",
                f"they become the object's \"{part}\": carry their colours and patterns onto it, and draw no human"
                f" {banned} outside the object.")
    return _LIMB_TEXT[spec["limbs"][limb]]


#: 耳か尾の一方だけを割り当てたときの、もう一方の英語の説明。
_OTHER_APPENDAGE_EN = {
    "keep": "{other}: kept in their original form and count, protruding from the object with their bases attached"
            " to its surface.",
    "integrate": "{other}: merged into the object and drawn as countable artwork lying on its surface.",
}


def appendage_text(spec: dict[str, Any]) -> tuple[str, str]:
    """耳と尾の扱い。物の部分に割り当てた側は専用の説明、割り当てていない側だけに keep / integrate の説明を使う。"""
    base = _APPENDAGE_TEXT[spec["appendages"]]
    ears, tail = _part(spec, "ears"), _part(spec, "tail")
    if not (ears or tail):
        return base
    pairs = (("耳", "Ears", ears), ("尾", "Tail", tail))
    ja = [f"{label}は「{part}」になる。{label}の色と毛並み・種類と本数が読み取れるように「{part}」へ移し、"
          f"物の外に動物の{label}は出さない。" for label, _, part in pairs if part]
    en = [f"{name}: they become the object's \"{part}\", carrying their colour and fur onto it; draw no animal"
          f" {name.lower()} outside the object." for _, name, part in pairs if part]
    if not (ears and tail):
        ja.append(("尾" if ears else "耳") + "は" + base[0].split("は", 1)[1])
        en.append(_OTHER_APPENDAGE_EN[spec["appendages"]].format(other="Tail" if ears else "Ears"))
    return " ".join(ja), " ".join(en)
