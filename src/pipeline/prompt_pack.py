"""prompt-pack: 定額のチャット（Gemini アプリ等）で確定した構図を、パイプラインへ渡す受け渡し形式（GeneratorsAI #112）。

形式は GeneratorsAI の prompt-pack v1 と同じで、形状変化に要る指定だけを ``sc:`` 節に足す。GeneratorsAI は ``sc:``
を読まずに飛ばすので、同じファイルを両方で使える。キャラクターの見た目は創作 DB から組み立てるので、pack に
DB の特徴（耳・尻尾・髪色など）を書かない。チャットで作った画像もパイプラインには入れない。

形式 (YAML)::

    schema: prompt-pack/v1
    approved_by: radiann          # 確定した人（必須）
    tested_in: gemini-app         # 試した場所（任意）
    target:
      num: 25                     # 1 体だけ（バッジか番号。NTS-25 のような作品コード付きでもよい）
      form: humanoid              # 変形前の形態（任意。corefolder / humanoid）
    scene: "図書館で本を読んでいる"   # 必須
    composition: "斜め前から"       # 構図の言い回し（任意。追加の作画指定に入る）
    style: ""
    background: ""
    prompt_additions: |           # チャットで効いた言い回し（任意）
      午後のやわらかい自然光
    avoid: ["文字", "背景の人物"]   # 描かないもの（任意）
    sc:                           # ShapeChangerAI だけが読む節（SC では必須）
      mode: 4                     # 形状番号（--list-modes）。object とどちらか一方
      object: ""                  # 物品化の変形先の名前
      placement: showcase         # showcase（形を見せる）/ scene（場面に溶け込ませる）
      # face: none                # 物品化で顔を残すか（keep / none）。object のときだけ書ける
      amount: 1.0
      size: 1.0
      arms: fold
      legs: fold
      appendages: keep
      tail_layout: ""
      expression: ""
    run:
      rough_count: 3              # ラフの枚数（1〜5。省略時はパイプラインの既定 3）
    notes: "Gemini 試行 2026-12-12 の 1 枚目"

読み込みは :func:`load_pack`（ファイルのパスか YAML の文字列）。:meth:`PromptPack.argv` が CLI の引数に、
:meth:`PromptPack.tool_fields` が MCP の入力に写す。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = "prompt-pack/v1"
ROUGH_COUNT_MIN = 1     # SC の --rough-count と同じ範囲
ROUGH_COUNT_MAX = 5
MODE_MAX = 15           # MCP の mode と同じ上限。CLI はシェーダーの形状数でも確かめる
_FORMS = ("corefolder", "humanoid")
_PLACEMENTS = ("showcase", "scene")
_FACES = ("keep", "none")
_LIMBS = ("keep", "fold", "hide")
_APPENDAGES = ("keep", "integrate")
_TEXT_LIMITS = {"scene": 600, "composition": 200, "style": 300, "background": 200, "prompt_additions": 600}
_SC_TEXT_LIMITS = {"object": 60, "tail_layout": 200, "expression": 200}
_KNOWN_KEYS = {"schema", "approved_by", "tested_in", "target", "scene", "composition", "style", "background",
               "prompt_additions", "avoid", "run", "notes", "sc"}
_TARGET_KEYS = {"num", "form"}
_SC_KEYS = {"mode", "object", "placement", "face", "amount", "size", "arms", "legs", "appendages",
            "tail_layout", "expression"}
_RUN_KEYS = {"rough_count"}
SCENE_TEXT_MAX = 600    # 補足と描かないものを足した場面の文の上限。MCP の scene と同じ
EXTRA_TEXT_MAX = 600    # 構図の言い回しを入れた追加の作画指定の上限。MCP の extra と同じ
PACK_TEXT_MAX = 4000    # MCP で受け付ける pack の本文の上限
PACK_FIELDS = ("badge", "form", "mode", "object", "scene", "extra", "style", "composition", "face",
               "amount", "size", "arms", "legs", "appendages", "tail_layout", "expression", "rough_count")


@dataclass(frozen=True)
class PromptPack:
    """読み込んで検証した prompt-pack。"""

    badge: str
    scene: str
    approved_by: str
    mode: int | None = None
    object: str = ""
    form: str = ""
    composition: str = ""
    style: str = ""
    background: str = ""
    prompt_additions: str = ""
    avoid: tuple[str, ...] = ()
    placement: str = "showcase"
    face: str = ""
    amount: float = 1.0
    size: float = 1.0
    arms: str = ""
    legs: str = ""
    appendages: str = ""
    tail_layout: str = ""
    expression: str = ""
    rough_count: int | None = None
    tested_in: str = ""
    notes: str = ""
    source: str = ""
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def scene_text(self) -> str:
        """パイプラインへ渡す場面の文。背景・チャットで効いた言い回し・描かないものを後ろに足す（GA と同じ並び）。"""
        parts = [self.scene]
        if self.background:
            parts.append(f"背景: {self.background}")
        if self.prompt_additions:
            parts.append(f"補足: {self.prompt_additions}")
        if self.avoid:
            parts.append("描かないもの: " + "、".join(self.avoid))
        return "; ".join(parts)

    def extra_text(self) -> str:
        """追加の作画指定。SC の composition は showcase / scene の 2 択なので、構図の言い回しはここに入れる。"""
        return f"構図: {self.composition}" if self.composition else ""

    def tool_fields(self) -> dict[str, Any]:
        """MCP の shapechange_generate_character の入力に写す項目（既定値のものは入れない）。"""
        fields: dict[str, Any] = {"badge": self.badge, "scene": self.scene_text()}
        if self.mode is not None:
            fields["mode"] = self.mode
        if self.object:
            fields["object"] = self.object
        if self.placement != "showcase":
            fields["composition"] = self.placement
        if self.amount != 1.0:
            fields["amount"] = self.amount
        if self.size != 1.0:
            fields["size"] = self.size
        for key in ("form", "style", "face", "arms", "legs", "appendages", "tail_layout", "expression"):
            if getattr(self, key):
                fields[key] = getattr(self, key)
        if self.extra_text():
            fields["extra"] = self.extra_text()
        if self.rough_count is not None:
            fields["rough_count"] = self.rough_count
        return fields

    def argv(self) -> list[str]:
        """CLI の引数（``--name=value`` の形。値が ``--`` で始まっても別の引数にならない）。"""
        return [f"--{key.replace('_', '-')}={value}" for key, value in self.tool_fields().items()]

    def meta(self) -> dict[str, Any]:
        """実行記録に残す pack の要約。"""
        return {"schema": SCHEMA, "source": self.source, "approved_by": self.approved_by,
                "tested_in": self.tested_in, "notes": self.notes, "rough_count": self.rough_count}

    def meta_json(self) -> str:
        return json.dumps(self.meta(), ensure_ascii=False)


def _text(data: dict, key: str, limits: dict[str, int], name: str = "") -> str:
    label = f"{name}.{key}" if name else key
    value = data.get(key, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"prompt-pack の {label} は文字列で書いてください。")
    value = value.strip()
    limit = limits.get(key)
    if limit and len(value) > limit:
        raise ValueError(f"prompt-pack の {label} が長すぎます（{len(value)} 文字。上限 {limit}）。")
    return value


def _choice(data: dict, key: str, choices: tuple[str, ...], default: str = "") -> str:
    value = data.get(key)
    if value in (None, ""):
        return default
    if value not in choices:
        raise ValueError(f"prompt-pack の sc.{key} は {' / '.join(choices)} のどれかにしてください: {value!r}")
    return value


def _ratio(data: dict, key: str, low: float, high: float, *, low_open: bool = False) -> float:
    value = data.get(key)
    if value is None:
        return 1.0
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"prompt-pack の sc.{key} は数で書いてください: {value!r}")
    if (value <= low if low_open else value < low) or value > high or not math.isfinite(value):
        bound = f"{low} より大きく {high} 以下" if low_open else f"{low}〜{high}"
        raise ValueError(f"prompt-pack の sc.{key} は {bound} にしてください: {value!r}")
    return float(value)


def _reject_unknown(section: dict, allowed: set[str], name: str) -> None:
    """書き間違えた項目が黙って既定値に置き換わらないように止める（例: run.rough_counts でラフが既定に戻る）。"""
    unknown = sorted(str(key) for key in set(section) - allowed)
    if unknown:
        raise ValueError(f"prompt-pack の {name} に知らない項目があります: {', '.join(unknown)}")


def parse_pack(data: Any, *, source: str = "") -> PromptPack:
    """YAML を読んだ辞書を検証して :class:`PromptPack` にする。合わないところは ValueError。"""
    if not isinstance(data, dict):
        raise ValueError("prompt-pack は YAML の対応表（key: value）で書いてください。")
    if data.get("schema") != SCHEMA:
        raise ValueError(f"prompt-pack の schema は {SCHEMA!r} にしてください（今は {data.get('schema')!r}）。")
    _reject_unknown(data, _KNOWN_KEYS, "最上位")
    approved_by = _text(data, "approved_by", {})
    if not approved_by:
        raise ValueError("prompt-pack の approved_by（確定した人）が空です。確定していない案は渡さないでください。")

    target = data.get("target")
    if not isinstance(target, dict):
        raise ValueError("prompt-pack の target に num を書いてください。")
    if "nums" in target:
        raise ValueError("prompt-pack v1 は単体生成だけです。target.nums ではなく target.num に 1 体を書いてください。")
    _reject_unknown(target, _TARGET_KEYS, "target")
    num = target.get("num")
    if isinstance(num, bool) or not isinstance(num, (int, str)) or (isinstance(num, str) and not num.strip()):
        raise ValueError("prompt-pack の target.num（バッジか番号）が空です。")
    if isinstance(num, int) and num < 0:
        raise ValueError(f"prompt-pack の target.num は 0 以上にしてください: {num}")
    form = target.get("form")
    if form is None:
        form = ""
    if form != "" and form not in _FORMS:
        raise ValueError(f"prompt-pack の target.form は {' / '.join(_FORMS)} のどれかにしてください: {form!r}")

    scene = _text(data, "scene", _TEXT_LIMITS)
    if not scene:
        raise ValueError("prompt-pack の scene（場面）が空です。")

    avoid = data.get("avoid") or []
    if isinstance(avoid, str):
        avoid = [avoid]
    if not isinstance(avoid, list) or not all(isinstance(item, str) for item in avoid):
        raise ValueError("prompt-pack の avoid は文字列のリストで書いてください。")

    sc = data.get("sc")
    if not isinstance(sc, dict) or not sc:
        raise ValueError("ShapeChangerAI では prompt-pack の sc 節に mode（形状番号）か object（物の名前）を書いてください。")
    _reject_unknown(sc, _SC_KEYS, "sc")
    mode = sc.get("mode")
    if mode is not None and (isinstance(mode, bool) or not isinstance(mode, int) or not 0 <= mode <= MODE_MAX):
        raise ValueError(f"prompt-pack の sc.mode は 0〜{MODE_MAX} の整数にしてください（--list-modes で一覧）: {mode!r}")
    obj = _text(sc, "object", _SC_TEXT_LIMITS, "sc")
    if (mode is None) == (not obj):
        raise ValueError("prompt-pack の sc には mode（形状番号）か object（物の名前）の、どちらか一方を書いてください。")
    placement = _choice(sc, "placement", _PLACEMENTS, "showcase")
    face = _choice(sc, "face", _FACES)
    amount = _ratio(sc, "amount", 0.0, 1.0, low_open=True)
    size = _ratio(sc, "size", 0.2, 2.0)
    if face and not obj:
        raise ValueError("prompt-pack の sc.face は sc.object（物品化）と一緒に書いてください。")
    if obj and (amount != 1.0 or size != 1.0):
        raise ValueError("prompt-pack の sc.object（物品化）は変形完了だけに対応しています（amount と size は書かない）。")
    if placement == "scene" and amount != 1.0:
        raise ValueError("prompt-pack の sc.placement: scene は変形完了（amount 1）だけに対応しています。")

    run = data.get("run")
    if run is None:
        run = {}
    if not isinstance(run, dict):
        raise ValueError("prompt-pack の run は対応表で書いてください。")
    _reject_unknown(run, _RUN_KEYS, "run")
    rough_count = run.get("rough_count")
    if rough_count is not None:
        if isinstance(rough_count, bool) or not isinstance(rough_count, int) \
                or not ROUGH_COUNT_MIN <= rough_count <= ROUGH_COUNT_MAX:
            raise ValueError(
                f"prompt-pack の run.rough_count は {ROUGH_COUNT_MIN}〜{ROUGH_COUNT_MAX} の整数にしてください: {rough_count!r}")

    pack = PromptPack(
        badge=num.strip() if isinstance(num, str) else str(num), scene=scene, approved_by=approved_by,
        mode=mode, object=obj, form=form,
        composition=_text(data, "composition", _TEXT_LIMITS), style=_text(data, "style", _TEXT_LIMITS),
        background=_text(data, "background", _TEXT_LIMITS),
        prompt_additions=_text(data, "prompt_additions", _TEXT_LIMITS),
        avoid=tuple(item.strip() for item in avoid if item.strip()),
        placement=placement, face=face, amount=amount, size=size,
        arms=_choice(sc, "arms", _LIMBS), legs=_choice(sc, "legs", _LIMBS),
        appendages=_choice(sc, "appendages", _APPENDAGES),
        tail_layout=_text(sc, "tail_layout", _SC_TEXT_LIMITS, "sc"),
        expression=_text(sc, "expression", _SC_TEXT_LIMITS, "sc"),
        rough_count=rough_count, tested_in=_text(data, "tested_in", {}), notes=_text(data, "notes", {}),
        source=source, raw=dict(data),
    )
    if len(pack.scene_text()) > SCENE_TEXT_MAX:
        raise ValueError(
            f"prompt-pack の scene・background・prompt_additions・avoid を合わせた場面の文が長すぎます"
            f"（{len(pack.scene_text())} 文字。上限 {SCENE_TEXT_MAX}）。")
    return pack


def load_pack(path_or_text: str, *, allow_path: bool = True) -> PromptPack:
    """prompt-pack を読む。.yaml / .yml のパスならそのファイルを、そうでなければ YAML の文字列として読む。

    allow_path=False ではファイルを読まず、本文だけを受け付ける（MCP のように利用者がサーバーのパスを渡せる入口）。
    """
    import yaml

    text, source = path_or_text, "inline"
    candidate = path_or_text.strip()
    if allow_path and candidate and "\n" not in candidate and len(candidate) < 1024:
        path = Path(candidate)
        if path.suffix.lower() in (".yaml", ".yml"):
            if not path.is_file():
                raise ValueError(f"prompt-pack のファイルが見つかりません: {candidate}")
            text, source = path.read_text(encoding="utf-8"), path.as_posix()
    if len(text) > PACK_TEXT_MAX:
        raise ValueError(f"prompt-pack が長すぎます（{len(text)} 文字。上限 {PACK_TEXT_MAX}）。")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as err:
        raise ValueError(f"prompt-pack の YAML を読めません: {err}") from err
    return parse_pack(data, source=source)
