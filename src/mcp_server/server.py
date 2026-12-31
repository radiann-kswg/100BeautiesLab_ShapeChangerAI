"""形状変化イラスト生成パイプラインの MCP サーバー (FastMCP)。

ツール:
- shapechange_generate_character     単体キャラクターの生成（5 段階、または quick）
- shapechange_generate_joint         複数キャラクターを 1 枚に（キャラクターごとに形状を指定）
- shapechange_generate_from_natural  自然文の依頼から生成
- shapechange_iterate                以前の実行を起点にした改稿（赤入れ画像、軽い加筆の quick）
- shapechange_create_upload_slot     入力画像（加筆の起点・赤入れ・構図参考・参考画像）の受け取り口
- shapechange_job_status             ジョブの進捗と完成画像のリンク
- shapechange_answer_reference_warning  Stage 2 の観察失敗に対する続行／中止の回答
- shapechange_list_runs / shapechange_get_run_logs  実行の一覧と記録
- shapechange_list_gcs_logs / shapechange_get_gcs_image  GCS に残っている画像の一覧と取得
- shapechange_refresh_canva_token    Canva のアクセストークンの読み直し
- shapechange_list_modes / shapechange_list_characters  指定できる形状とキャラクター

生成は数分かかるため、生成系のツールはジョブを登録してすぐ job_id を返す。生成系のツールに
``dry_run`` を付けると、ジョブを登録せず、プロンプトと役割の付いた画像の一覧をその場で返す。

起動:
    python -m src.mcp_server                                    # ローカル (stdio)
    MCP_TRANSPORT=streamable-http PORT=8001 python -m src.mcp_server   # リモート
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager, redirect_stdout
from typing import Any, Literal, Optional

from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..pipeline.shape_pipeline import _load_env
from . import output_sink, state_store, tools
from .auth import SimpleOAuthProvider, register_consent_route
from .jobs import MANAGER

_load_env()

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "").strip() or "8001")
# HTTP で公開する場合の URL（Cloud Run ではサービスの URL）。設定すると OAuth が有効になる。
# 認可は合言葉（MCP_AUTH_PASSPHRASE）の確認画面を通す。合言葉が未設定なら、認可をすべて断る。
ISSUER_URL = os.getenv("MCP_ISSUER_URL", "").rstrip("/")
# サインインの状態とジョブの記録は、HTTP で公開するときだけ GCS にも置く（インスタンスが入れ替わっても残すため）。
# 手元の stdio やテストでは置かない
_state = state_store.default_store() if ISSUER_URL else None
_oauth_provider = SimpleOAuthProvider(ISSUER_URL, store=_state) if ISSUER_URL else None
MANAGER.use_store(_state)


@asynccontextmanager
async def _lifespan(server):
    # パイプラインの print が stdio の通信に混ざらないよう、標準出力を標準エラーへ向ける
    with redirect_stdout(sys.stderr):
        yield {}


mcp = FastMCP(
    "shapechange_mcp",
    host=HOST,
    port=PORT,
    auth_server_provider=_oauth_provider,
    auth=AuthSettings(issuer_url=ISSUER_URL, resource_server_url=None,
                      client_registration_options=ClientRegistrationOptions(enabled=True)) if ISSUER_URL else None,
    lifespan=_lifespan,
)
if _oauth_provider:
    register_consent_route(mcp, _oauth_provider, "100BeautiesLab. ShapeChangerAI")

Limb = Literal["keep", "fold", "hide"]
Appendages = Literal["keep", "integrate"]
Provider = Literal["gemini", "openai", "mixed"]
_PROVIDER = ("画像モデル。openai（既定。ラフから清書まで GPT Image）。gemini と mixed も指定できるが、Gemini API が要る"
             "（mixed は、ラフの 1 体あたり 1 枚と清書とその描き直し・部分修正を Gemini、残りを GPT Image が描く）")
ImageRole = Literal["base", "markup", "composition", "reference", "object"]
Provenance = Literal["own_generated", "own_work", "own_photo", "cc0", "public_domain"]
_TRIPO_CHECK = ("true にすると、完成画像を Tripo で 3D にし、収納・非表示の手足が形の外へ出ていないかを記録する"
                "（合同は清書1枚を1回3D化し、対象ごとに照合。H3.1 のテクスチャなしで 1 枚 $0.20（公表料金）、所要時間は未測定。記録だけで、やり直しには使わない）")
_DRY_RUN = "true にすると生成せず、プロンプトと役割の付いた画像の一覧を返す（画像の生成は呼ばない）。生成の前に必ず確かめる"
_WRITE = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}
_READ = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class InputImage(_Base):
    object_key: str = Field(..., min_length=1, max_length=1024,
                            description="shapechange_create_upload_slot で上げた画像、または shapechange_list_gcs_logs の object_key")
    role: ImageRole = Field(..., description="base: 加筆の起点（1 枚）/ markup: base に赤で指示を描き込んだ画像（1 枚。base か起点の実行が必要）"
                                             "/ composition: 構図参考（1 枚。ポーズ・配置・画角だけを借りる。色は自動で抜く）"
                                             "/ reference: 生成画像と関係のない参考（3 枚まで。note が必須）"
                                             "/ object: 物品化の変形先の参考（1 枚。object を指定した生成だけ。形・構造・素材感だけを借りる）")
    note: str = Field("", max_length=200, description="何の参考にするか。role が reference のときは必須")
    provenance: Provenance = Field(..., description="画像の出所。own_generated: このパイプラインの生成結果 / own_work: 利用者自身の作品"
                                                    " / own_photo: 利用者自身が撮った写真。利用者に確かめた値を入れる（推測しない）。"
                                                    "第三者の作品は渡せない。role が object の画像に限り、cc0 / public_domain も使える"
                                                    "（source_url と license が必須）")
    source_url: str = Field("", max_length=500, description="provenance が cc0 / public_domain のときの、出典の URL")
    license: str = Field("", max_length=200, description="provenance が cc0 / public_domain のときの、ライセンスの表記（例: CC0 1.0）")
    subject: Optional[int] = Field(None, ge=1, le=4, description="合同の物品化で、role: object の画像が何体目のキャラクターの"
                                                                 "変形先の参考か（1 始まり。1 体につき 1 枚まで）")


_PART = "物の部分の名前（40 文字まで）"
Form = Literal["humanoid", "corefolder"]
_FORM = ("変形前の形態（ナンバーテールズなど、形態を持つ作品だけ。humanoid: ヒューマノイド / corefolder: コアフォルダ。"
         "省くと humanoid。shapechange_list_characters の forms にある形態から選ぶ）")


class Parts(_Base):
    """物品化で、体の部位を物の部分に当てる指定。指定した部位は arms・legs・appendages より優先する。"""

    head: Optional[str] = Field(None, max_length=40, description=f"頭 → {_PART}")
    face: Optional[str] = Field(None, max_length=40, description=f"顔を描く物の部分（face: none とは同時に指定できない）")
    chest: Optional[str] = Field(None, max_length=40, description=f"胸 → {_PART}")
    torso: Optional[str] = Field(None, max_length=40, description=f"胴 → {_PART}（例: 背もたれ）")
    waist: Optional[str] = Field(None, max_length=40, description=f"腰 → {_PART}（例: 座面）")
    hips: Optional[str] = Field(None, max_length=40, description=f"尻 → {_PART}")
    arms: Optional[str] = Field(None, max_length=40, description=f"腕 → {_PART}（例: 肘掛け）")
    legs: Optional[str] = Field(None, max_length=40, description=f"脚 → {_PART}（例: 前脚）")
    ears: Optional[str] = Field(None, max_length=40, description=f"耳 → {_PART}")
    tail: Optional[str] = Field(None, max_length=40, description=f"尾 → {_PART}（tail_layout とは同時に指定できない）")


_PARTS = "物品化で、体の部位を物の部分に当てる（例: {\"arms\": \"肘掛け\", \"legs\": \"前脚\", \"torso\": \"背もたれ\"}）。object のときだけ"
_EXPRESSION = ("表情の指定（例: 困り眉でおちょくりながら甘やかす）。[表現の約束] の「穏やかか楽しげ」の代わりにこれに従う"
               "（全年齢の範囲は保つ）。face: none とは同時に指定できない")
_TAIL_LAYOUT = "尾の配置（例: 背もたれの左右から 3 本ずつ）。プロンプトと検査の両方に渡る"


_PERMITS = ("原著作者のガイドラインで「許可が必要」な項目のうち、原著作者の許可を得たもの（項目名。dry_run の "
            "subjects[].content_restrictions.restricted に一覧）。利用者が許可を得たと明言した項目だけを入れ、推測で入れない。"
            "禁止（prohibited）の項目は外せない。許可を得た作品・キャラクターに限るときは「対象:項目名」"
            "（対象は作品コード NTS か、作品コード-バッジ NTS-78）。作品をまたぐ合同で複数の作品が要許可にしている項目は、"
            "対象を付けないとエラー")


def _permits_field() -> Any:
    return Field(default_factory=list, max_length=20, description=_PERMITS)


def _images_field() -> Any:
    return Field(default_factory=list, max_length=7,
                 description="入力画像。キャラクターの外見は公式画像と設定資料が優先される")


class _Common(_Base):
    images: list[InputImage] = _images_field()
    permits: list[str] = _permits_field()
    dry_run: bool = Field(False, description=_DRY_RUN)
    scene: str = Field("", max_length=600, description="場面・背景の指定")
    style: str = Field("", max_length=300, description="画風の指定（既定は公式画像に合わせる）")
    extra: str = Field("", max_length=600, description="追加の作画指定")
    count: int = Field(1, ge=1, le=4, description="完成画像の枚数")
    rough_count: Optional[int] = Field(None, ge=1, le=5, description="ラフの枚数（既定は単体 3、合同は 1 体あたり 2）")
    skip_canva: bool = Field(False, description="Canva 仕上げを省く")
    tripo_check: bool = Field(True, description=_TRIPO_CHECK)
    provider: Provider = Field("openai", description=_PROVIDER)
    work: Optional[str] = Field(None, description="作品キー（例: NumberTales, SinisterChangingGirls）")


class GenerateCharacterInput(_Common):
    model_config = ConfigDict(json_schema_extra={"oneOf": [
        {"required": ["pack"], "properties": {"pack": {"pattern": r"\S"}}},
        {"anyOf": [
            {"required": [field], "properties": {field: {"type": "string", "pattern": r"\S"}}}
            for field in ("badge", "name")
        ]},
    ]})

    badge: Optional[str] = Field(None, description="バッジ（例: 57, 2B, EZ1, ENE）。作品コード付き（NTS-57, SAR-EZ1）なら work は不要。"
                                                   "番号と作品内の識別子（2-alt, Mouse）も使える")
    name: Optional[str] = Field(None, description="名前の一部（badge の代わりに指定）")
    mode: Optional[int] = Field(None, ge=0, le=15, description="形状番号（shapechange_list_modes で一覧）。object とどちらか一方を指定する")
    object: str = Field("", max_length=60, description="物品化: mode の代わりに、変形先の物の名前を指定する（例: シャチ型の浮き輪、ソファ、花瓶）。"
                                                       "寸法を持たない変形で、layout は single、amount と size は既定のまま。"
                                                       "変形先の参考画像は images の role: object で渡せる")
    face: Optional[Literal["keep", "none"]] = Field(None, description="物品化で顔を残すか（既定 keep: 物の表面に顔を描く / none: 描かない）。object のときだけ")
    form: Optional[Form] = Field(None, description=_FORM)
    state: str = Field("", max_length=200, description="変形前の姿の状態。shapechange_list_characters の states にある名前"
                                                       "（afterChanged, beasted など）か、体型と着用物だけを変える自由な文。省くと既定の状態")
    costume: str = Field("", max_length=200, description="変形前の姿の衣装。shapechange_list_characters の costumes にある名前"
                                                         "（miko など）か、衣装を変える自由な文。省くと通常衣装")
    layout: Literal["single", "sequence", "five-view"] = "single"
    composition: Literal["showcase", "scene"] = Field(
        "showcase", description="構図。showcase: 形が分かるように見せる（既定）/ scene: scene に書いた場面へ溶け込ませる"
                                "（場面の物と重なる・一部が隠れる・浮かぶなど。scene の指定が必須で、layout は single、変形完了だけ）")
    cues: list[Literal["face", "palette", "number", "ears", "tail", "hair", "outfit"]] = Field(
        default_factory=list, max_length=7,
        description="見分ける手がかり（この絵で、どこを見ればその子だと分かるか）。省くと顔・配色と、形を保つ耳・尾。"
                    "number を選んだときだけ番号を読める位置に出し、選ばなければ設定の位置と大きさのまま")
    cue_note: str = Field("", max_length=120, description="手がかりの補足（例: 前髪のハート）")
    amount: float = Field(1.0, gt=0, le=1, description="変形量。1 未満は途中の姿（layout=single のみ）")
    size: float = Field(1.0, ge=0.2, le=2.0, description="形状全体の大きさ")
    arms: Optional[Limb] = None
    legs: Optional[Limb] = None
    appendages: Optional[Appendages] = None
    parts: Optional[Parts] = Field(None, description=_PARTS)
    expression: str = Field("", max_length=200, description=_EXPRESSION)
    tail_layout: str = Field("", max_length=200, description=_TAIL_LAYOUT)
    quick: bool = Field(False, description="1 回だけ生成し、出力前にガイドラインの禁止事項を検査する")
    pack: str = Field(
        "", max_length=4000,
        description="定額のチャットで確定した構図の prompt-pack（YAML の本文。schema: prompt-pack/v1、形状は sc 節）。"
                    "渡すと badge・form・mode/object・scene・extra・style・形状の細目・rough_count を pack から埋める"
                    "（これらの個別指定や画像との併用は不可）。形式は docs/usage-prompt-pack.md。確定していない案は渡さない")

    @model_validator(mode="before")
    @classmethod
    def _apply_pack(cls, data: Any) -> Any:
        """pack があれば、その中身で badge などを埋める。pack と別の指定が重なったら止める。"""
        if not isinstance(data, dict):
            return data
        pack_text = data.get("pack")
        if not isinstance(pack_text, str) or not pack_text.strip():
            return data
        from ..pipeline.prompt_pack import PACK_FIELDS, load_pack

        pack = load_pack(pack_text, allow_path=False)
        clashes = [key for key in ("images", "quick") if data.get(key)]
        for key in ("name", *PACK_FIELDS):
            value = data.get(key)
            if isinstance(value, str):
                value = value.strip()
            if value not in (None, ""):
                clashes.append(key)
        if clashes:
            raise ValueError(f"{', '.join(clashes)} は pack と一緒に渡せません（pack に書くか、pack を使わずに指定してください）。")
        return data | pack.tool_fields()

    @model_validator(mode="after")
    def _one_target(self) -> "GenerateCharacterInput":
        if not (self.badge or self.name):
            raise ValueError("キャラクターの badge、name、または pack を指定してください。")
        if (self.mode is None) == (not self.object):
            raise ValueError("mode（形状番号）か object（物品化の変形先の名前）の、どちらか一方を指定してください。")
        if self.parts and self.parts.model_dump(exclude_none=True) and not self.object:
            raise ValueError("parts は object（物品化）と一緒に指定してください。")
        if self.object and (self.layout != "single" or self.amount != 1.0 or self.size != 1.0):
            raise ValueError("object（物品化）は layout: single・変形完了だけに対応しています（amount と size は既定のまま）。")
        if self.face and not self.object:
            raise ValueError("face は object（物品化）と一緒に指定してください。")
        if self.composition == "scene":
            if self.layout != "single" or self.amount != 1.0:
                raise ValueError("composition: scene は layout: single・変形完了だけに対応しています。")
            if not self.scene.strip():
                raise ValueError("composition: scene には、溶け込ませる場面（scene）の指定が必要です。")
        return self


class JointSubject(_Base):
    id: str = Field(..., description="番号・バッジ、または名前の一部。作品をまたぐ合同では作品コード付きバッジ（NTS-78、SCG-NNE など）")
    mode: Optional[int] = Field(None, ge=0, le=15, description="形状番号。object とどちらか一方を指定する")
    object: str = Field("", max_length=60, description="物品化の変形先の名前（例: ベッド）。mode とどちらか一方を指定する")
    form: Optional[Form] = Field(None, description=_FORM + "。全員共通の form より優先する。選べる形態がない場合の humanoid は既定の姿を使う")
    state: str = Field("", max_length=200, description="このキャラクターの変形前の状態（単体生成の state と同じ）")
    face: Optional[Literal["keep", "none"]] = Field(None, description="物品化で顔を残すか。object のときだけ")
    arms: Optional[Limb] = Field(None, description="このキャラクターの腕の扱い（省くと全員の arms）")
    legs: Optional[Limb] = Field(None, description="このキャラクターの脚の扱い（省くと全員の legs）")
    appendages: Optional[Appendages] = Field(None, description="このキャラクターの耳と尾の扱い（省くと全員の appendages）")
    parts: Optional[Parts] = Field(None, description=_PARTS)
    expression: str = Field("", max_length=200, description=_EXPRESSION)
    tail_layout: str = Field("", max_length=200, description=_TAIL_LAYOUT)

    @model_validator(mode="after")
    def _one_target(self) -> "JointSubject":
        if (self.mode is None) == (not self.object):
            raise ValueError(f"{self.id}: mode（形状番号）か object（物の名前）の、どちらか一方を指定してください。")
        return self


class GenerateJointInput(_Common):
    subjects: list[JointSubject] = Field(..., min_length=2, max_length=4,
                                         description="キャラクターごとの形状（mode）か物（object）。混ぜてもよい")
    form: Optional[Form] = Field(None, description=_FORM + "。全員共通の既定で、subjects[].form が優先する"
                                                         "（形態を持たない作品の子には効かない）")
    composition: Literal["showcase", "scene"] = Field(
        "showcase", description="showcase: 全員を同じ床に並べる（既定）/ scene: scene に書いた場面へ全員を溶け込ませる"
                                "（置き方とキャラクターどうしの関係は scene に書く。scene が必須）")
    arms: Optional[Limb] = None
    legs: Optional[Limb] = None
    appendages: Optional[Appendages] = None

    @model_validator(mode="after")
    def _scene(self) -> "GenerateJointInput":
        if self.composition == "scene" and not self.scene.strip():
            raise ValueError("composition: scene には、溶け込ませる場面（scene）の指定が必要です。")
        return self


class GenerateFromNaturalInput(_Base):
    request: str = Field(..., min_length=2, max_length=600, description="例: 85(ハッコ)が箱化している様子")
    work: Optional[str] = None
    provider: Provider = Field("openai", description=_PROVIDER)
    skip_canva: bool = False
    tripo_check: bool = Field(True, description=_TRIPO_CHECK)
    permits: list[str] = _permits_field()
    dry_run: bool = Field(False, description="true にすると画像を生成せず、依頼文の読み取り結果とプロンプトを返す"
                                             "（依頼文の読み取りには OpenAI の API を使う）")


_KEEP = "省くと前回の値を引き継ぎ、渡すと前回の値と入れ替える。空文字で前回の指定を消す"


class SubjectChange(_Base):
    index: int = Field(..., ge=1, le=4, description="何体目のキャラクターか（1 始まり。前回の subjects の順）")
    form: Optional[Literal["humanoid", "corefolder", ""]] = Field(None, description="このキャラクターの変形前の形態")
    state: Optional[str] = Field(None, max_length=200)
    face: Optional[Literal["keep", "none", ""]] = None
    arms: Optional[Literal["keep", "fold", "hide", ""]] = None
    legs: Optional[Literal["keep", "fold", "hide", ""]] = None
    appendages: Optional[Literal["keep", "integrate", ""]] = None
    parts: Optional[Parts] = Field(None, description="部位の割り当てを丸ごと入れ替える（{} で消す）")
    expression: Optional[str] = Field(None, max_length=200)
    tail_layout: Optional[str] = Field(None, max_length=200)


class IterateInput(_Base):
    run_id: str = Field(..., description="起点にする実行（shapechange_list_runs の run_id）")
    revisions: list[str] = Field(default_factory=list, description="前回から変える点。赤入れ画像（role: markup）か、"
                                                                   "下の描き方の指定の上書きだけで直す場合は省ける")
    images: list[InputImage] = _images_field()
    permits: Optional[list[str]] = Field(
        None, max_length=20,
        description=_PERMITS + "。省くと前回の許可をそのまま引き継ぐ。渡すと前回の許可と入れ替え、[] なら前回の許可をすべて外す")
    quick: bool = Field(False, description="true にすると、起点の画像の編集 1 回だけで仕上げる（観察・造形の検査・Canva を省く。出力前にガイドラインの禁止事項を検査する）")
    dry_run: bool = Field(False, description=_DRY_RUN + "。上書きした指定は overrides に「前回 → 今回」で出る")
    count: Optional[int] = Field(None, ge=1, le=4)
    skip_canva: bool = False
    tripo_check: bool = Field(True, description=_TRIPO_CHECK + "。前回の指定は引き継がない")
    # 描き方の指定の上書き（キャラクター・形状・物・layout は変えられない）
    arms: Optional[Literal["keep", "fold", "hide", ""]] = Field(None, description=_KEEP)
    legs: Optional[Literal["keep", "fold", "hide", ""]] = Field(None, description=_KEEP)
    appendages: Optional[Literal["keep", "integrate", ""]] = Field(None, description=_KEEP)
    face: Optional[Literal["keep", "none", ""]] = Field(None, description=_KEEP)
    parts: Optional[Parts] = Field(None, description=_PARTS + "。" + _KEEP + "（{} で消す）")
    expression: Optional[str] = Field(None, max_length=200, description=_EXPRESSION + "。" + _KEEP)
    tail_layout: Optional[str] = Field(None, max_length=200, description=_TAIL_LAYOUT + "。" + _KEEP)
    cues: Optional[list[Literal["face", "palette", "number", "ears", "tail", "hair", "outfit"]]] = Field(
        None, max_length=7, description="見分ける手がかり。" + _KEEP + "（[] で消す）")
    cue_note: Optional[str] = Field(None, max_length=120, description=_KEEP)
    extra: Optional[str] = Field(None, max_length=600, description=_KEEP)
    scene: Optional[str] = Field(None, max_length=600, description=_KEEP)
    style: Optional[str] = Field(None, max_length=300, description=_KEEP)
    composition: Optional[Literal["showcase", "scene"]] = Field(None, description=_KEEP)
    form: Optional[Literal["humanoid", "corefolder", ""]] = Field(
        None, description="変形前の形態。合同では全員共通の既定。" + _KEEP)
    state: Optional[str] = Field(None, max_length=200, description="単体の状態。" + _KEEP)
    costume: Optional[str] = Field(None, max_length=200, description="単体の衣装。" + _KEEP)
    subjects: list[SubjectChange] = Field(default_factory=list, max_length=4,
                                          description="合同の改稿で、キャラクターごとに上書きする指定")

    def changes(self) -> dict[str, Any]:
        data = self.model_dump(include=set(tools.CHANGEABLE), exclude_none=True)
        if "parts" in data:
            data["parts"] = {key: value for key, value in data["parts"].items() if value}
        return data

    def subject_changes(self) -> list[dict[str, Any]]:
        return [{**item.model_dump(exclude_none=True),
                 **({"parts": {k: v for k, v in item.parts.model_dump().items() if v}} if item.parts else {})}
                for item in self.subjects]


class UploadSlotInput(_Base):
    content_type: Literal["image/png", "image/jpeg", "image/webp"] = Field(..., description="上げる画像の形式")


class JobInput(_Base):
    job_id: str


class ReferenceDecisionInput(_Base):
    job_id: str
    request_id: str = Field(..., description="job_status の confirmation.request_id")
    proceed: bool = Field(..., description="true: 画像観察なしで続行 / false: 中止")


class ListRunsInput(_Base):
    limit: int = Field(20, ge=1, le=100)


class RunInput(_Base):
    run_id: str


class ListGcsLogsInput(_Base):
    limit: int = Field(50, ge=1, le=2000, description="返す最大件数（既定 50）")
    since_days: int = Field(49, ge=1, le=3650, description="この日数以内に作られた画像を対象にする（既定 49 日）")


class GcsImageInput(_Base):
    object_key: str = Field(..., min_length=1, max_length=1024,
                            description="shapechange_list_gcs_logs の object_key（ファイル名だけでもよい）")


class ListCharactersInput(_Base):
    work: Optional[str] = None


def _json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


async def _generate(kind: str, argv: list[str], dry_run: bool) -> str:
    """``dry_run`` なら計画だけを返し、そうでなければジョブを登録する。"""
    if dry_run:
        return _json(await asyncio.to_thread(tools.dry_run, argv))
    return _json(await asyncio.to_thread(tools.submit, kind, argv))


@mcp.tool(name="shapechange_generate_character", annotations={"title": "形状変化イラストを生成（単体）", **_WRITE})
async def shapechange_generate_character(params: GenerateCharacterInput) -> str:
    """キャラクター 1 体が指定の形状（mode）か物（object。物品化）へ変化した姿を生成する。課金を伴う。ジョブを登録して job_id を返す。
    先に dry_run: true で内容を確かめ、利用者の承認を得てから呼ぶ。images で入力画像を渡せる。"""
    data = params.model_dump()
    dry_run = data.pop("dry_run")
    pack = data.pop("pack")
    if pack:
        from ..pipeline.prompt_pack import load_pack
        data["pack_meta"] = load_pack(pack, allow_path=False).meta_json()
    return await _generate("generate_character", tools.build_argv(data), dry_run)


@mcp.tool(name="shapechange_generate_joint", annotations={"title": "形状変化イラストを生成（合同）", **_WRITE})
async def shapechange_generate_joint(params: GenerateJointInput) -> str:
    """2〜4 体を 1 枚に描く。キャラクターごとに別の形状と形態（コアフォルダ姿など。subjects[].form）を指定できる。課金を伴う。
    images の入力画像は、全員を描く清書でだけ使う（赤入れが反映されたかの検査は行わない）。"""
    data = params.model_dump()
    dry_run = data.pop("dry_run")
    return await _generate("generate_joint", tools.build_argv(data), dry_run)


@mcp.tool(name="shapechange_generate_from_natural", annotations={"title": "自然文から形状変化イラストを生成", **_WRITE})
async def shapechange_generate_from_natural(params: GenerateFromNaturalInput) -> str:
    """自然文の依頼からキャラクターと形状を読み取って生成する。複数に読める形状語は代表の形状に決め、
    読み取り結果は job_status の result.interpretation に入る。課金を伴う。入力画像は渡せない。"""
    data = params.model_dump()
    dry_run = data.pop("dry_run")
    return await _generate("generate_from_natural", ["--natural", data.pop("request")] + tools.build_argv(data), dry_run)


@mcp.tool(name="shapechange_iterate", annotations={"title": "以前の生成結果を改稿", **_WRITE})
async def shapechange_iterate(params: IterateInput) -> str:
    """以前の実行と同じ指定で、その完成画像を起点に Stage 3〜5 をやり直す。課金を伴う。
    変える点は revisions の文か、起点の画像に赤で描き込んだ画像（images の role: markup）で伝える。両方あれば両方使う。
    腕・脚・表情・parts・tail_layout・形態（form）などの描き方の指定は、同じ名前の引数で上書きできる（合同は subjects に index を添える）。
    quick: true は起点の画像の編集 1 回だけ。サーバーが止まったあとの実行も、GCS に残っていれば起点にできる。
    画像モデルは前回の指定を引き継ぐ。mixed だけは openai に読み替え、overrides に出す。"""
    changes, subject_changes = params.changes(), params.subject_changes()
    if not (params.revisions or changes or subject_changes or any(image.role == "markup" for image in params.images)):
        return _json({"status": "error", "message": "revisions（変える点）、赤入れ画像（images の role: markup）、"
                                                     "描き方の指定の上書きのどれかを指定してください。"})
    overrides = {"images": [image.model_dump() for image in params.images], "permits": params.permits,
                 "quick": params.quick,
                 "count": params.count or (1 if params.quick else None), "skip_canva": params.skip_canva,
                 "tripo_check": params.tripo_check}
    try:
        argv = await asyncio.to_thread(tools.iterate_argv, params.run_id, params.revisions, overrides,
                                       changes, subject_changes)
    except ValueError as err:
        return _json({"status": "error", "message": str(err)})
    return await _generate("iterate", argv, params.dry_run)


@mcp.tool(name="shapechange_create_upload_slot", annotations={"title": "入力画像の受け取り口を作る", **_WRITE})
async def shapechange_create_upload_slot(params: UploadSlotInput) -> str:
    """入力画像 1 枚ぶんの署名付き PUT URL（15 分有効）と object_key を返す。1 枚 10MB まで、PNG・JPEG・WebP。
    返ってきた upload_command のとおりに画像を上げ、object_key を生成ツールの images に渡す。
    上げてよいのは、このパイプラインの生成結果と利用者自身の作品だけ。出所は 1 枚ずつ利用者に確かめる。"""
    return _json(await asyncio.to_thread(tools.create_upload_slot, params.content_type))


@mcp.tool(name="shapechange_job_status", annotations={"title": "ジョブの進捗", **_READ})
async def shapechange_job_status(params: JobInput) -> str:
    """ジョブの状態を返す。status が awaiting_confirmation のときは confirmation の理由と質問を
    利用者に示し、回答を得てから shapechange_answer_reference_warning を呼ぶ（回答を推測しない）。
    status が interrupted のときは、サーバーの入れ替わりでジョブが中断された可能性がある。note を利用者に伝え、
    少し待って照会し直しても変わらなければ、shapechange_list_runs で結果を確かめるか、登録し直す。"""
    return _json(await asyncio.to_thread(tools.job_status, params.job_id))


@mcp.tool(name="shapechange_answer_reference_warning",
          annotations={"title": "画像観察の失敗への回答", **_WRITE, "openWorldHint": False})
async def shapechange_answer_reference_warning(params: ReferenceDecisionInput) -> str:
    """Stage 2 の画像観察が失敗したジョブに、利用者の続行／中止の回答を伝える。無回答は 30 分で中止になる。"""
    try:
        MANAGER.answer_reference(params.job_id, params.request_id, params.proceed)
    except ValueError as err:
        return _json({"status": "error", "message": str(err)})
    return _json({"status": "ok", "proceed": params.proceed})


@mcp.tool(name="shapechange_list_runs", annotations={"title": "実行の一覧", **_READ})
async def shapechange_list_runs(params: ListRunsInput) -> str:
    """これまでの実行を新しい順に返す。"""
    return _json(tools.list_runs(params.limit))


@mcp.tool(name="shapechange_get_run_logs", annotations={"title": "実行の記録", **_READ})
async def shapechange_get_run_logs(params: RunInput) -> str:
    """実行 1 件のプロンプト・条件・観察・検査ログ・中間画像を返す。"""
    return _json(tools.run_logs(params.run_id))


@mcp.tool(name="shapechange_list_gcs_logs", annotations={"title": "GCS に残っている画像の一覧", **_READ})
async def shapechange_list_gcs_logs(params: ListGcsLogsInput) -> str:
    """GCS に残っている中間画像を、新しい順に署名付き URL と一緒に返す。バケットを直接見るので、
    サーバーが再起動してジョブや実行の記録が消えたあとも使える。"""
    return _json(await asyncio.to_thread(output_sink.list_gcs_logs, params.limit, params.since_days))


@mcp.tool(name="shapechange_get_gcs_image", annotations={"title": "GCS の画像を取得", **_READ})
async def shapechange_get_gcs_image(params: GcsImageInput) -> str:
    """GCS の画像 1 件を base64 で返す。署名付き URL を開けない環境で使う。"""
    result = await asyncio.to_thread(output_sink.fetch_gcs_image_b64, params.object_key)
    return json.dumps(result, ensure_ascii=False)


@mcp.tool(name="shapechange_refresh_canva_token", annotations={"title": "Canva のアクセストークンを読み直す", **_READ})
async def shapechange_refresh_canva_token() -> str:
    """Secret Manager の最新の Canva のアクセストークンを読み直す（Canva は呼ばない）。トークンの更新は
    GeneratorsAI の Actions「Refresh Canva token」だけが行う（連携は GeneratorsAI と共有）。Canva 仕上げが
    401 で失敗したら、そのワークフローを手動で実行してから呼ぶ。"""
    return _json(await asyncio.to_thread(tools.refresh_canva_token))


@mcp.tool(name="shapechange_list_modes", annotations={"title": "形状の一覧", **_READ})
async def shapechange_list_modes() -> str:
    """指定できる 16 形状と寸法（変形前の身長を 1 とした比）を返す。"""
    return _json(tools.list_modes())


@mcp.tool(name="shapechange_list_characters", annotations={"title": "キャラクターの一覧", **_READ})
async def shapechange_list_characters(params: ListCharactersInput) -> str:
    """AI 利用が許可されたキャラクターを返す。名前で選べる状態（states）と衣装（costumes）があれば添える。"""
    return _json(tools.list_characters(params.work))


def main() -> None:
    raw = (os.getenv("MCP_TRANSPORT") or "stdio").strip().lower()
    transport = "streamable-http" if raw in ("http", "streamable", "streamable-http") else "sse" if raw == "sse" else "stdio"
    if transport != "stdio" and not ISSUER_URL and os.getenv("MCP_ALLOW_UNAUTHENTICATED") != "1":
        # MCP_ISSUER_URL が無いと OAuth が無効になり、認証なしで公開されてしまう
        raise SystemExit(
            "[ERROR] HTTP で動かすには MCP_ISSUER_URL（公開 URL）と MCP_AUTH_PASSPHRASE（合言葉）が必要です。"
            "手元の検証で認証なしにする場合だけ MCP_ALLOW_UNAUTHENTICATED=1 を指定してください。"
        )
    mcp.run(transport=transport)


if __name__ == "__main__":
    main()
