"""pipeline/shape_pipeline.py — 形状変化イラスト生成パイプライン（CLI と実行本体）。

入力:
  - キャラクター: ``_creations-ai/ai-dataset/manifest.jsonl``（AI 利用が許可されたレコードのみ）
  - 形状と体格: ``VRCShader_ShapeChange`` のシェーダー（寸法）と ``src/shape/mode_descriptions.json``（記述）

5 段階（GeneratorsAI の画像パイプラインと同じ区切り）:
  Stage 1  キャラクターと形状の仕様からプロンプトを組み立てる（LLM は使わない）
  Stage 2  公式設定画を Vision で観察する（失敗時は続行／中止を確認）
  Stage 3  ラフを生成する
  Stage 4  ラフを検査し、問題のあるものを修正または作り直す
  Stage 5  検査を通ったラフから完成画像を清書し、Canva で仕上げる

``--object`` は、形状番号の代わりに家具や道具などの物の名前を指定する物品化（寸法を持たない。layout は single だけ）。
``--part 部位=物の部分`` で、体の部位を物の部分に当てる（物品化だけ）。合同（``--joint`` / ``--subjects``）では、
キャラクターごとに形状か物を選べる。
``--quick`` は Stage 1 のプロンプトで 1 回だけ生成し、出力前に内容だけ検査する。加筆の起点があれば、その画像の
編集 1 回になる。``--images`` は依頼者の入力画像（加筆の起点・赤入れ・構図参考・参考画像）で、役割ごとに
渡すステージが決まっている（``input_images.py``）。

使い方:
    python -m src.pipeline.shape_pipeline --badge 57 --mode 4 --dry-run
    python -m src.pipeline.shape_pipeline --badge 57 --mode 4
    python -m src.pipeline.shape_pipeline --badge 57 --mode 4 --quick
    python -m src.pipeline.shape_pipeline --badge 57 --object "シャチ型の浮き輪" --dry-run
    python -m src.pipeline.shape_pipeline --badge 63 --object ソファ --part arms=肘掛け --part legs=前脚 --dry-run
    python -m src.pipeline.shape_pipeline --joint 85:0,73:3
    python -m src.pipeline.shape_pipeline --joint 26:ベッド,63:ソファ --composition scene --scene "寝室" --dry-run
    python -m src.pipeline.shape_pipeline --natural "85(ハッコ)が箱化している様子"
    python -m src.pipeline.shape_pipeline --badge 57 --mode 4 --iterate-from <実行フォルダー名> --revisions "尾を 7 本に"
    python -m src.pipeline.shape_pipeline --badge 57 --mode 4 --images references/images.json --dry-run
    python -m src.pipeline.shape_pipeline --from-pack _ideas/approved/20261212_25-cube.yaml --dry-run
    python -m src.pipeline.shape_pipeline --list-modes

課金を伴うため、先に ``--dry-run`` でプロンプトと参照画像を確認してから本番実行する。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..shape import cues as cue_rules
from ..shape.modes import APPENDAGE_CHOICES, LIMB_CHOICES, build_shape_spec, from_corefolder
from ..shape.objects import FACE_CHOICES, PARTS, apply_details, build_object_spec, is_object, parse_parts, shape_label
from ..shape.vrc_source import MODE_COUNT, ShaderSource, ShapeSourceError, load_shader_source, shapechange_root
from ..openai.vision import retries as vision_retries
from ..utils import content_policy, dataset
from ..utils.image_io import load_reference_bytes
from ..utils.paths import build_run_dir, default_output_base, git_commit, project_root, references_dir
from ..utils.provider import GenerationResult, ProviderError, reference_max_side
from ..utils.run_log import finalize_run_logs, initialize_run_logs
from . import input_images
from .correction_generator import (
    _marking_text, correct_roughs, final_issues, inspect_final, inspect_joint_member, inspect_joint_mixing,
    retry_issues,
)
from .design_reference import Confirm, ReferenceCancelled, Vision, observation_block, observe_design
from beauty_review.measure import joint_tail_counts, measure

from . import laterality
from .final_generator import JOINT_HEADER, SINGLE_HEADER, FinalReview, generate_finals, select_roughs
from .input_images import for_stage
from .prompt_builder import ITERATE_ROLE, LAYOUT_ASPECT, LAYOUTS, build_joint_prompt, build_prompt

PROVIDERS = ("gemini", "openai", "mixed")
#: 合同の --subjects で、キャラクターごとに指定できる項目。
SUBJECT_KEYS = ("id", "mode", "object", "form", "state", "face", "arms", "legs", "appendages", "parts", "expression",
                "tail_layout")
Generator = Callable[..., GenerationResult]
#: ステージ完了の通知。(ステージ名, 画像パス, 実行フォルダー) を受け取る。
StageCallback = Callable[[str, list[Path], Path], None]

QUICK_EDIT_HEADER = (
    "[軽い加筆の依頼]\n"
    "加筆の起点の画像を、構図・画風・問題の無い部分はそのまま保ち、指示された点だけを最小限の変更で直してください。\n\n"
)


class PipelineInputError(ValueError):
    """キャラクター・形状・参照などの指定が実行できない内容だった。

    生成前の内容判定で止めたときは ``screening`` に判定の記録（作品・ポリシーの版・聞き直しの回数・当たった項目）を持つ。
    依頼の文面は残さない（#62）。
    """

    def __init__(self, message: str, screening: dict[str, Any] | None = None):
        super().__init__(message)
        self.screening = screening


class ContentBlocked(RuntimeError):
    """原著作者のガイドラインの禁止事項が残り、先の段へ渡せる画像が無い（清書や外部出力をしない）。"""


def _load_env() -> None:
    env_file = project_root() / ".env"
    try:
        from dotenv import load_dotenv
    except ImportError:
        if env_file.is_file():
            print("[WARN] python-dotenv が未インストールのため .env を読み込めません: pip install -r requirements.txt")
        return
    load_dotenv(env_file)


def _with_fallback(primary: Generator, backup: Generator) -> Generator:
    def generate(prompt: str, **kwargs: Any) -> GenerationResult:
        try:
            return primary(prompt, **kwargs)
        except ProviderError as err:
            print(f"[WARN] GPT Image での修正に失敗したため、Gemini で直します: {err}")
            return backup(prompt, **kwargs)
    return generate


def _draw_roughs(generator: Generator, rougher: Generator, prompt: str, *, count: int, **kwargs: Any) -> GenerationResult:
    """Stage 3 のラフを描く。生成器が分かれていれば（mixed）、1 枚を清書と同じ生成器、残りをラフの生成器で描く。

    清書はラフの描き込みを引き継ぐので、清書と同じモデルのラフを候補に必ず 1 枚入れる。どちらかが失敗しても、描けた分で続ける。
    """
    if generator is rougher or count < 2:
        return rougher(prompt, stem="rough", count=count, **kwargs)
    parts: list[GenerationResult] = []
    errors: list[str] = []
    for draw, stem, n in ((generator, "rough_main", 1), (rougher, "rough", count - 1)):
        try:
            parts.append(draw(prompt, stem=stem, count=n, **kwargs))
        except ProviderError as err:
            errors.append(str(err))
    if not parts:
        raise ProviderError("ラフを描けませんでした: " + " / ".join(errors))
    return GenerationResult([path for part in parts for path in part.files],
                            " + ".join(dict.fromkeys(part.model for part in parts)), parts[0].api_mode)


def _provider(name: str) -> tuple[Generator, Generator, str]:
    """(清書を描く生成器, ラフを描いて直す生成器, 記録するモデル名) を返す。

    ``openai``（既定）は、ラフから清書までを GPT Image だけで描き、失敗しても Gemini へは回さない。
    ``mixed`` は、ラフ（Stage 3）の 1 体あたり 1 枚と清書とその描き直し・部分修正（Stage 5）を Gemini、残りのラフ・
    Stage 4 の作り直しと部分修正・加筆の起点の編集（--quick の改稿）を GPT Image が描く。GPT Image が失敗したら Gemini で描く。
    2026-12-02: 同じ指示で描き比べ、ラフの役目である形は GPT Image のほうが正確だった。完成画像を GPT Image で編集すると
    線と塗りが清書と揃わなかった。2026-12-03: ラフを全部 GPT Image にした版で作風と描き込みが落ちたため、Gemini のラフを
    1 枚残し、清書へは Stage 4 の並びの先頭のラフを、作風の採点で色付きか白黒にして渡す（final_generator.select_roughs）。
    """
    from ..openai import generate as openai
    if name == "openai":
        return openai.generate_images, openai.generate_images, openai.resolve_model()
    from ..gemini import generate as gemini
    if name == "gemini":
        return gemini.generate_images, gemini.generate_images, gemini.resolve_model()
    return (gemini.generate_images, _with_fallback(openai.generate_images, gemini.generate_images),
            f"{gemini.resolve_model()}（清書） + {openai.resolve_model()}（ラフと修正）")


def _locate(raw: str, output_base: Path, flag: str = "--ref") -> Path:
    """手元の画像の置き場所を確かめて返す。置き場所は references/ か outputs/ に限る。

    AI へ渡す素材は権利条件を確認して選ぶ（AGENTS.md「著作物の扱い」）。確認済みの素材の
    置き場である references/ と、自分の生成結果である outputs/ 以外は受け付けない。
    VRCShader_ShapeChange 配下（第三者のモデルやその描画を含む）は場所を問わず拒否する。
    """
    path = Path(raw).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"{flag} のファイルが見つかりません: {raw}")
    if path.is_relative_to(shapechange_root().resolve()):
        raise ValueError(
            f"{flag} に VRCShader_ShapeChange 配下のファイルは使えません: {raw}\n"
            "  第三者のモデル・テクスチャ・描画画像はローカルでの閲覧にとどめます。"
        )
    if not (path.is_relative_to(output_base.resolve()) or path.is_relative_to(references_dir().resolve())):
        raise ValueError(
            f"{flag} は references/ か outputs/ の中のファイルを指定してください: {raw}\n"
            "  出典・作者・権利条件を確認した素材を references/ に置いてから指定します。"
        )
    return path


def _base_reference(path: Path) -> dict[str, Any]:
    """以前の生成結果を、加筆の起点（役割 base）の参照にする。"""
    return {"path": path, "rel": str(path), "role": ITERATE_ROLE, "official": False,
            "kind": "base", "stages": input_images.ROLES["base"][2]}


def resolve_extra_references(paths: list[str], output_base: Path) -> list[dict[str, Any]]:
    """``--ref`` の追加参照を検証する。outputs/ の中は加筆の起点、references/ の中は手元の追加資料として扱う。

    どちらもラフ（Stage 3）と清書（Stage 5）に渡し、検査と修正（Stage 4）には渡さない。
    """
    refs: list[dict[str, Any]] = []
    for raw in paths:
        path = _locate(raw, output_base)
        if load_reference_bytes(path, max_side=reference_max_side()) is None:   # 送る直前に外れると、プロンプトの「参照N」と添付がずれる
            raise ValueError(f"--ref の画像を読めません: {raw}")
        if path.is_relative_to(output_base.resolve()):
            refs.append(_base_reference(path))
        else:
            refs.append({"path": path, "rel": str(path), "role": "手元の追加資料", "official": False,
                         "kind": "extra", "stages": (3, 5)})
    return refs


def _fetch_object(key: str) -> bytes:
    """コネクタが GCS に受け取った入力画像を読む（自分の接頭辞の下だけ。出力シンクが確かめる）。"""
    from ..mcp_server import output_sink

    return output_sink.read_object(key, input_images.MAX_BYTES)


def _source_meta(source: ShaderSource) -> dict[str, Any]:
    header = next((r for r in dataset.load_manifest() if r.get("_type") == "dataset_header"), {})
    return {
        "creations_ai": {
            "manifest": "_creations-ai/ai-dataset/manifest.jsonl",
            "commit": git_commit(dataset.creations_ai_root()),
            "generated_at": header.get("generated_at"),
            "creations_db_commit": header.get("submodule_commit"),
        },
        "shapechange": {"commit": source.commit, "files": source.files},
    }


def _pad(text: str, width: int) -> str:
    """全角を 2 桁として数えて右側を空白で埋める。"""
    used = sum(2 if unicodedata.east_asian_width(ch) in "WFA" else 1 for ch in text)
    return text + " " * max(width - used, 1)


def _print_modes(source: ShaderSource) -> None:
    print(f"番号  {_pad('形状', 24)}幅 × 高さ × 奥行き（変形前の身長を 1 とした比）")
    for mode in range(MODE_COUNT):
        spec = build_shape_spec(mode, source)
        dims = spec["dimensions"]
        width = f"{dims['width']:g}" if dims["width"] is not None else f"輪郭の {dims['width_factor']:g} 倍"
        print(f"{mode:>4}  {_pad(spec['name_ja'], 24)}{width} × {dims['height']:g} × {dims['depth']:g}")


def _print_characters(work_key: str | None) -> None:
    work = dataset.normalize_work_key(work_key)
    for record in dataset.get_characters():
        if work and record.get("work_key") != work:
            continue
        print(f"{record.get('work_key')}\t{dataset.full_badge(record)}\t{dataset.identity_label(record)}"
              f"\t{dataset.display_name(record)}")


def build_parser(*, allow_abbrev: bool = True) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.pipeline.shape_pipeline",
        description="創作キャラクターの形状変化イラストを生成する。",
        allow_abbrev=allow_abbrev,
    )
    who = parser.add_argument_group("キャラクター")
    who.add_argument("--badge", help="バッジ（例: 57, 2B, EZ1, ENE）。作品コード付き（NTS-57, SAR-EZ1）なら --work は不要。"
                                     "番号と作品内の識別子（2-alt, Mouse）も使える")
    who.add_argument("--name", help="名前の一部（例: スフィリア）")
    who.add_argument("--work", help="作品キー（例: NumberTales, SinisterChangingGirls）")
    who.add_argument("--form", choices=dataset.FORMS,
                     help="変形前の形態（形態を持つ作品のみ。既定 humanoid）。合同では全員の既定になり、"
                          "--subjects の form がキャラクターごとに優先する（形態を持たない作品の子には効かない）")
    who.add_argument("--height-cm", type=float, help="身長（cm）を上書きする。DB に身長が無いキャラクター向け")
    who.add_argument("--state", default="", help="変形前の姿の状態。DB の状態名（afterChanged, beasted など。--dry-run に一覧）か、"
                                                 "体型と着用物を変える自由な文")
    who.add_argument("--costume", default="", help="変形前の姿の衣装。DB の衣装名（miko など。--dry-run に一覧）か、衣装を変える自由な文")
    who.add_argument("--states", default="", metavar="状態;状態", help="--joint の各キャラクターの状態（--joint と同じ順に ; 区切り。空欄は既定）")
    who.add_argument("--joint", metavar="ID:形状,ID:形状",
                     help="複数キャラクターを 1 枚に描く（例: 85:0,73:3。2〜4 体）。形状番号の代わりに物の名前を書くと物品化"
                          "（例: 26:ベッド,63:ソファ。名前に , と : は使えない）")
    who.add_argument("--subjects", default="", metavar="JSON|FILE",
                     help="合同の指定を、キャラクターごとの JSON の配列（か、それを書いた .json）で渡す: "
                          '[{"id": "26", "object": "ベッド", "parts": {"arms": "枕"}, "expression": "…", '
                          '"tail_layout": "…", "face": "keep", "state": "…"}, {"id": "42", "mode": 0, "form": "corefolder"}]。'
                          f"使える項目: {', '.join(SUBJECT_KEYS)}")
    who.add_argument("--natural", metavar="依頼文", help="自然文の依頼からキャラクターと形状を読み取る")

    shape = parser.add_argument_group("形状")
    shape.add_argument("--mode", type=int, help=f"形状番号 0〜{MODE_COUNT - 1}（--list-modes で一覧）")
    shape.add_argument("--object", default="", metavar="物の名前",
                       help="物品化: --mode の代わりに、変形先の物の名前を指定する（例: シャチ型の浮き輪、ソファ、花瓶）。"
                            "1 体・1 枚絵（--layout single）だけ。変形先の参考画像は --images の役割 object で渡せる")
    shape.add_argument("--face", choices=FACE_CHOICES,
                       help="物品化で顔を残すか（既定 keep: 物の表面に顔を描く / none: 描かない）")
    shape.add_argument("--amount", type=float, default=1.0, help="変形量 0〜1。1 未満は途中の姿（layout=single のみ）")
    shape.add_argument("--size", type=float, default=1.0, help="形状の大きさ 0.2〜2（シェーダーの _SCSize）")
    shape.add_argument("--arms", choices=LIMB_CHOICES, help="腕の扱い（既定はシェーダーの既定値。物品化は fold）")
    shape.add_argument("--legs", choices=LIMB_CHOICES, help="脚の扱い（既定はシェーダーの既定値。物品化は fold）")
    shape.add_argument("--appendages", choices=APPENDAGE_CHOICES, help="耳と尾の扱い（既定 keep: 形を保つ）")
    shape.add_argument("--part", action="append", default=[], metavar="部位=物の部分",
                       help="物品化で、体の部位を物の部分に当てる（例: arms=肘掛け。繰り返して指定）。部位は "
                            + " / ".join(f"{key}（{label}）" for key, label in PARTS.items())
                            + "。--arms・--legs・--appendages より優先する")
    shape.add_argument("--tail-layout", default="", metavar="文",
                       help="尾の配置（例: 背もたれの左右から 3 本ずつ）。プロンプトと検査の両方に渡す")

    picture = parser.add_argument_group("絵作り")
    picture.add_argument("--layout", choices=LAYOUTS, default="single",
                         help="single: 1 体 / sequence: 変形前→途中→完了 / five-view: 五方向図")
    picture.add_argument("--scene", default="", help="場面・背景の指定")
    picture.add_argument("--composition", choices=cue_rules.COMPOSITIONS, default="showcase",
                         help="showcase: 形が分かるように見せる（既定）/ scene: --scene の場面に溶け込ませる"
                              "（ほかの物と重なる・一部が隠れる。1 体・--layout single・変形完了だけ）")
    picture.add_argument("--cues", default="", metavar="語,語",
                         help="見分ける手がかり（" + " / ".join(cue_rules.CUES) + "）。カンマ区切り。既定は顔・配色と、"
                              "形を保つ耳・尾。number を選んだときだけ、番号を読める位置に出す")
    picture.add_argument("--cue-note", default="", help="手がかりの補足（例: 前髪のハート）")
    picture.add_argument("--style", default="", help="画風の指定（既定は参照画像に合わせる）")
    picture.add_argument("--extra", default="", help="追加の作画指定")
    picture.add_argument("--expression", default="", metavar="文",
                         help="表情の指定（例: 困り眉でおちょくりながら甘やかす）。[表現の約束] の「穏やかか楽しげ」の"
                              "代わりにこの指定に従う（全年齢の範囲は保つ）")
    picture.add_argument("--ref", action="append", default=[], metavar="PATH",
                         help="追加の参照画像（references/ か outputs/ の中。複数指定可）")
    picture.add_argument("--images", default="", metavar="JSON|FILE",
                         help="入力画像の指定。JSON の配列か、それを書いた .json ファイル: "
                              '[{"role": "base|markup|composition|reference|object", "path": "…", '
                              '"provenance": "own_generated|own_work|own_photo", "note": "…"}]。'
                              "役割 object（物品化の変形先の参考）に限り、出所 cc0 / public_domain も使える"
                              "（source_url と license が必要）")
    picture.add_argument("--no-refs", action="store_true", help="公式画像を参照に添付しない")
    picture.add_argument("--permit", action="append", default=[], metavar="[対象:]項目",
                         help="原著作者のガイドラインで「許可が必要」な項目のうち、原著作者の許可を得たもの（項目名。"
                              "繰り返して指定）。生成前の判定とプロンプトの禁止事項から外す。禁止の項目は外せない。"
                              "許可を得た作品・キャラクターに限るときは「対象:項目」（対象は作品コード NTS か"
                              "作品コード-バッジ NTS-78）。作品をまたぐ合同で複数の作品が要許可にしている項目は、対象が要る")

    run = parser.add_argument_group("実行")
    run.add_argument("--provider", choices=PROVIDERS, default="openai")
    run.add_argument("--count", type=int, default=1, help="完成画像の枚数（1〜4）")
    run.add_argument("--rough-count", type=int, help="Stage 3 のラフの枚数（1〜5。既定は単体 3、合同は 1 体あたり 2）")
    run.add_argument("--iterate-from", default="", metavar="実行フォルダー|画像",
                     help="以前の生成結果を起点に改稿する（outputs/ の実行フォルダー名か、その中の画像）")
    run.add_argument("--quick", action="store_true",
                     help="1 回だけ生成し、出力前に内容を検査する（加筆の起点があれば、その編集 1 回）")
    run.add_argument("--skip-canva", action="store_true", help="Stage 5 の Canva 仕上げを省く")
    run.add_argument("--tripo-check", action=argparse.BooleanOptionalAction, default=True,
                     help="完成画像を Tripo で 3D にし、収納・非表示の手足が形の外へ出ていないかを記録する"
                          "（合同も清書単位。H3.1 のテクスチャなしで 1 枚 $0.20（公表料金）、所要時間は未測定。やり直しには使わない）")
    run.add_argument("--revisions", default="", help="再生成で変えた点（; 区切り）")
    run.add_argument("--retry-of", default="", help="再生成元の実行フォルダー（記録用）")
    run.add_argument("--overrides", default="", help=argparse.SUPPRESS)   # 改稿で上書きした指定（記録用。コネクタが渡す）
    run.add_argument("--from-pack", metavar="YAML",
                     help="チャットで確定した構図の prompt-pack（docs/usage-prompt-pack.md）からキャラクター・形状・場面を埋める")
    run.add_argument("--pack-meta", default="", help=argparse.SUPPRESS)   # pack の要約（記録用。--from-pack とコネクタが渡す）
    run.add_argument("--out", help="出力ベース（既定 outputs/）")
    run.add_argument("--dry-run", action="store_true", help="生成せず、プロンプトと参照画像を表示する")
    run.add_argument("--list-modes", action="store_true", help="形状の一覧と寸法を表示する")
    run.add_argument("--list-characters", action="store_true", help="AI 利用が許可されたキャラクターを表示する")
    return parser


@dataclass
class Subject:
    """描く対象 1 体ぶんの入力。"""

    record: dict[str, Any]
    gate: dict[str, Any]
    character: dict[str, Any]
    spec: dict[str, Any]
    references: list[dict[str, Any]]
    prompt: str                                        # Stage 3 の参照で組んだプロンプト（--dry-run が表示する）
    build: Callable[[list[dict[str, Any]]], str]       # 添付する参照の並びから、同じ指定のプロンプトを組み直す

    @property
    def key(self) -> str:
        """以前の実行の観察を引き当てるキー（キャラクターと形態）。"""
        return json.dumps(
            [self.record.get("work_key"), self.record.get("db_key"), self.record.get("record_identity"),
             self.character.get("form") or ""],
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        )

    @property
    def label(self) -> str:
        return f"{self.character['name_ja']} → {shape_label(self.spec)}"

    @property
    def slug(self) -> str:
        prefix = "object" if is_object(self.spec) else f"mode{self.spec['mode']:02d}"
        return f"{prefix}_{self.character['slug']}"


@dataclass
class Plan:
    """実行前に決まること一式（--dry-run はここまでを表示する）。"""

    args: argparse.Namespace
    argv: list[str]
    source: ShaderSource
    subjects: list[Subject]
    shared_references: list[dict[str, Any]]            # 公式画像以外の参照（加筆の起点・--ref・入力画像）
    revisions: list[str]
    output_base: Path
    retry_of: str | None
    images: list[dict[str, Any]]                       # --images の入力画像（実行時に inputs/ へ書き出す）
    observations: dict[str, str]                       # --quick の改稿で使い回す、起点の実行の観察

    @property
    def joint(self) -> bool:
        return len(self.subjects) > 1

    @property
    def tripo_note(self) -> str | None:
        if not self.args.tripo_check:
            return None
        if self.args.quick:
            return "--quick では Tripo の構造検査を省きます。"
        if self.joint:
            return "合同清書1枚につき残高20クレジット以上で1回3D化し、対象ごとにラフと照合します。"
        return "対象清書ごとに利用可能残高20クレジット以上で3D化・画像検査を行います。"

    @property
    def aspect(self) -> str:
        return "3:2" if self.joint else LAYOUT_ASPECT[self.args.layout]

    @property
    def label(self) -> str:
        return " / ".join(subject.label for subject in self.subjects)

    @property
    def iteration(self) -> int:
        """加筆の起点があれば、何回目の改稿か（起点の実行名の ``_iterN`` に 1 を足す）。無ければ 0。"""
        if not any(ref.get("kind") == "base" for ref in self.shared_references):
            return 0
        match = re.search(r"_iter(\d+)(?:_\d+)?$", self.retry_of or "")
        return int(match.group(1)) + 1 if match else 1

    @property
    def run_label(self) -> str:
        label = self.subjects[0].slug
        if self.joint:
            label = "joint_" + "_".join(subject.character["slug"] for subject in self.subjects)
        return f"{label}_iter{self.iteration}" if self.iteration else label

    @property
    def max_generated_images(self) -> int:
        """この実行で生成しうる画像の枚数の上限（ラフ + その修正 + 完成）。"""
        if self.args.quick:
            return self.args.count
        # 清書 1 枚につき、描き直しと左右の部分修正を各 1 回、合同は取り違えの部分修正も 1 回。
        final_attempts = 4 if self.joint else 3
        return len(self.subjects) * self.rough_count * 2 + self.args.count * final_attempts

    @property
    def rough_count(self) -> int:
        return self.args.rough_count or (2 if self.joint else 3)


def _joint_references(plan: Plan, final: bool = False) -> list[dict[str, Any]]:
    """合同の 1 枚に添付する、入力画像と、各キャラクターの公式画像 1 枚ずつと変形先の参考。

    公式画像と変形先の参考の役割には、誰の画像かを書く（持ち主の分からない画像から、識別記号が別のキャラクターへ
    写るのを防ぐ）。``final`` は 5 段階の清書で、赤入れがあれば加筆の起点を渡さない（``input_images.without_final`` と同じ理由）。
    合同は入力画像を清書でしか使わないので、赤入れは清書に渡す（単体はラフだけに渡す）。
    """
    shared = plan.shared_references
    if final and any(ref.get("kind") == "markup" for ref in shared):
        shared = [ref for ref in shared if ref.get("kind") != "base"]
    return shared + [
        {**ref, "role": f"{ref['role']}（{subject.character['name_ja']}）", "owner": subject.character["name_ja"]}
        for subject in plan.subjects
        for ref in [ref for ref in subject.references if ref.get("official")][:1]
        + [ref for ref in subject.references if ref.get("kind") == "object"]
    ]


def _build_joint_prompt(plan: Plan, references: list[dict[str, Any]],
                        observations: dict[str, str]) -> str:
    return build_joint_prompt(
        [(subject.character, subject.spec, observations.get(subject.key, "")) for subject in plan.subjects],
        references=references, scene=plan.args.scene, style=plan.args.style, extra=plan.args.extra,
        revisions=plan.revisions, composition=plan.args.composition,
    )


def joint_subjects(joint: str, states: str, subjects: str) -> list[dict[str, Any]]:
    """合同の指定（``--joint`` と ``--states``、または ``--subjects``）を、キャラクターごとの辞書の並びにする。"""
    if subjects:
        text = subjects.strip()
        if not text.startswith("["):
            file = Path(text).expanduser()
            if not file.is_file():
                raise ValueError(f"--subjects は JSON の配列か、それを書いたファイルを指定してください: {subjects}")
            text = file.read_text(encoding="utf-8-sig")
        try:
            items = json.loads(text)
        except json.JSONDecodeError as err:
            raise ValueError(f"--subjects を JSON として読めません: {err}") from err
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValueError('--subjects は [{"id": "26", "object": "ベッド"}, …] の形で指定してください。')
        for number, item in enumerate(items, start=1):
            unknown = sorted(set(item) - set(SUBJECT_KEYS))
            if unknown:
                raise ValueError(f"--subjects の {number} 体目に使えない項目があります: {', '.join(unknown)}"
                                 f"（使える項目: {', '.join(SUBJECT_KEYS)}）")
    else:
        pairs = [item.strip().rsplit(":", 1) for item in joint.split(",") if item.strip()]
        if any(len(pair) != 2 or not pair[0].strip() or not pair[1].strip() for pair in pairs):
            raise ValueError("--joint は「ID:形状番号」か「ID:物の名前」を、カンマ区切りで指定してください（例: 85:0,73:ソファ）。")
        state_list = [item.strip() for item in states.split(";")] if states else []
        if len(state_list) > len(pairs):
            raise ValueError("--states の件数が --joint のキャラクター数より多くなっています。")
        state_list += [""] * (len(pairs) - len(state_list))
        items = [{"id": token.strip(), **({"mode": int(value)} if value.strip().isdigit() else {"object": value.strip()}),
                  "state": state} for (token, value), state in zip(pairs, state_list)]
    if not 2 <= len(items) <= 4:
        raise ValueError("合同は 2〜4 体で指定してください。")
    for number, item in enumerate(items, start=1):
        has_mode = isinstance(item.get("mode"), int) and not isinstance(item.get("mode"), bool)
        if not str(item.get("id") or "").strip() or has_mode == bool(str(item.get("object") or "").strip()):
            raise ValueError(f"合同の {number} 体目には、id と、mode（形状番号）か object（物の名前）のどちらか一方が必要です。")
        # JSON 経由でも、CLI の choices と同じ値だけを通す（知らない値はプロンプトを組む途中で KeyError になる）
        if has_mode and not 0 <= item["mode"] < MODE_COUNT:
            raise ValueError(f"合同の {number} 体目の mode は 0〜{MODE_COUNT - 1} で指定してください: {item['mode']}")
        for key, choices in (("face", FACE_CHOICES), ("arms", LIMB_CHOICES), ("legs", LIMB_CHOICES),
                             ("appendages", APPENDAGE_CHOICES)):
            if item.get(key) not in (None, "", *choices):
                raise ValueError(f"合同の {number} 体目の {key} は {' / '.join(choices)} のいずれかです: {item[key]}")
        if item.get("form") not in (None, "", *dataset.FORMS):
            raise ValueError(f"合同の {number} 体目の form は {' / '.join(dataset.FORMS)} のいずれかです: {item['form']}")
        for key in ("id", "object", "state", "expression", "tail_layout"):
            if not isinstance(item.get(key, ""), (str, int)) or isinstance(item.get(key), bool):
                raise ValueError(f"合同の {number} 体目の {key} は文字列で指定してください。")
        if not isinstance(item.get("parts") or {}, dict):
            raise ValueError(f'合同の {number} 体目の parts は {{"arms": "肘掛け"}} の形で指定してください。')
    return items


def _subject_form(record: dict[str, Any], entry: dict[str, Any], common: str | None, joint: bool) -> str | None:
    """合同の共通形態と、キャラクターごとに指定された形態を解決する。"""
    explicit = entry.get("form") or None
    forms = (record.get("ai_hints") or {}).get("forms") or {}
    if not joint or any(form in forms for form in dataset.FORMS):
        return explicit or common
    # 豹変前後などの状態だけを持つキャラクターは、個別の humanoid 指定でも通常の姿を使う。
    return None if explicit == "humanoid" else explicit


def parse_args(argv: list[str]) -> argparse.Namespace:
    # pack の引数を展開した後は、省略形から別の値で上書きできないようにする。
    parser = build_parser(allow_abbrev=not _given(argv, "--pack-meta"))
    args = parser.parse_args(argv)
    if args.from_pack is not None:
        parser.error("prompt-pack は正式名の --from-pack で指定してください。")
    if args.list_modes or args.list_characters:
        return args
    args.subject_list = []
    if args.joint and args.subjects:
        parser.error("--joint と --subjects は、どちらか一方で指定してください。")
    if args.joint or args.subjects:
        if args.badge or args.name or args.mode is not None or args.object:
            parser.error("合同（--joint / --subjects）は --badge / --name / --mode / --object と一緒に指定できません。"
                         "形状や物はキャラクターごとに指定します。")
        if args.layout != "single" or args.amount != 1.0:
            parser.error("合同は --layout single・変形完了だけに対応しています。")
        if args.state or args.costume:
            parser.error("合同では、状態をキャラクターごとに指定してください（--states か --subjects。--costume は単体だけ）。")
        if args.cues or args.cue_note:
            parser.error("--cues・--cue-note は、まだ 1 体の生成だけに対応しています。")
        if args.face or args.part or args.expression or args.tail_layout:
            parser.error("合同では、--face・--part・--expression・--tail-layout を --subjects でキャラクターごとに指定してください。")
        if args.subjects and args.states:
            parser.error("--subjects では、状態を各キャラクターの state に書いてください（--states は --joint 用）。")
        try:
            args.subject_list = joint_subjects(args.joint or "", args.states, args.subjects)
        except ValueError as err:
            parser.error(str(err))
    elif args.states:
        parser.error("--states は --joint と組み合わせてください（単体は --state）。")
    elif args.object:
        if args.mode is not None:
            parser.error("--object（物品化）と --mode（形状）は、どちらか一方を指定してください。")
        if args.layout != "single" or args.amount != 1.0 or args.size != 1.0:
            parser.error("--object（物品化）は --layout single・変形完了だけに対応しています（--amount と --size は使えません）。")
    elif args.mode is None:
        parser.error("--mode か --object を指定してください（形状は --list-modes で一覧）。")
    if args.face and not args.object and not args.subject_list:
        parser.error("--face は --object（物品化）と組み合わせてください。")
    if args.composition == "scene":
        if args.layout != "single" or args.amount != 1.0:
            parser.error("--composition scene は --layout single・変形完了だけに対応しています。")
        if not args.scene.strip():
            parser.error("--composition scene には --scene（溶け込ませる場面）が必要です。")
    try:
        args.cue_list = cue_rules.parse_cues(args.cues)
    except ValueError as err:
        parser.error(str(err))
    if not 0.0 < args.amount <= 1.0:
        parser.error("--amount は 0 より大きく 1 以下で指定してください。")
    if args.amount < 1.0 and args.layout != "single":
        parser.error("--amount は --layout single と組み合わせてください。")
    if not 1 <= args.count <= 4:
        parser.error("--count は 1〜4 で指定してください。")
    if args.rough_count is not None and not 1 <= args.rough_count <= 5:
        parser.error("--rough-count は 1〜5 で指定してください。")
    return args


_PACK_EXCLUSIVE = ("--from-pack", "--pack-meta", "--natural", "--joint", "--subjects", "--states",
                   "--iterate-from", "--quick", "--images", "--ref", "--name")


def _given(argv: list[str], flag: str) -> bool:
    return any(arg == flag or arg.startswith(flag + "=") for arg in argv)


def expand_pack(argv: list[str]) -> list[str]:
    """``--from-pack YAML`` を、pack に書いた指定の引数に置き換える。無ければそのまま返す。"""
    index = next((i for i, arg in enumerate(argv) if arg == "--from-pack" or arg.startswith("--from-pack=")), None)
    if index is None:
        return argv
    if argv[index] == "--from-pack":
        if index + 1 >= len(argv):
            raise PipelineInputError("--from-pack に prompt-pack の YAML ファイルを指定してください。")
        value, rest = argv[index + 1], argv[:index] + argv[index + 2:]
    else:
        value, rest = argv[index].split("=", 1)[1], argv[:index] + argv[index + 1:]
    from .prompt_pack import PACK_FIELDS, load_pack

    try:
        pack = load_pack(value)
    except ValueError as err:
        raise PipelineInputError(str(err)) from err
    clashes = [flag for flag in _PACK_EXCLUSIVE if _given(rest, flag)]
    pack_flags = (f"--{field.replace('_', '-')}" for field in PACK_FIELDS)
    clashes.extend(flag for flag in pack_flags if _given(rest, flag))
    if clashes:
        raise PipelineInputError(f"--from-pack と一緒に指定できない引数があります: {', '.join(clashes)}"
                                 "（pack に書くか、pack を使わずに指定してください）")
    return pack.argv() + [f"--pack-meta={pack.meta_json()}"] + rest


def expand_natural(argv: list[str], ask: Callable[..., dict[str, Any]] | None = None
                   ) -> tuple[list[str], dict[str, Any] | None]:
    """``--natural 依頼文`` を、読み取った引数に置き換える。無ければそのまま返す。"""
    if "--natural" not in argv:
        return argv, None
    from .natural_parser import parse_request

    index = argv.index("--natural")
    if index + 1 >= len(argv):
        raise PipelineInputError("--natural に依頼文を指定してください。")
    rest = argv[:index] + argv[index + 2:]
    work = None                                   # CLI は「--work X」、MCP ツールは「--work=X」で渡す
    for position, arg in enumerate(rest):
        if arg == "--work" and position + 1 < len(rest):
            work = rest[position + 1]
        elif arg.startswith("--work="):
            work = arg.split("=", 1)[1]
    try:
        parsed = parse_request(argv[index + 1], ask, work)
    except (ValueError, ProviderError, dataset.CharacterLookupError) as err:
        raise PipelineInputError(f"自然文の依頼を読み取れませんでした: {err}") from err
    return parsed["argv"] + rest, parsed["interpretation"]


def _iterate_source(value: str, output_base: Path) -> tuple[Path, str, dict[str, Any]]:
    """``--iterate-from`` を (起点の画像, 実行フォルダー名, その実行の run_meta) に解決する。"""
    path = Path(value)
    if not path.is_absolute() and not path.exists():
        path = output_base / value
    path = path.resolve()
    if not path.is_relative_to(output_base.resolve()):
        raise ValueError(f"--iterate-from は outputs/ の中の実行フォルダーか画像を指定してください: {value}")
    if path.is_file():
        run_dir = next((parent for parent in path.parents if (parent / "run_meta.json").is_file()), None)
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8")) if run_dir else {}
        return path, (run_dir or path.parent).name, meta
    meta_file = path / "run_meta.json"
    if not meta_file.is_file():
        raise ValueError(f"--iterate-from の実行フォルダーが見つかりません: {value}")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    results = meta.get("results") or []
    if not results:
        raise ValueError(f"--iterate-from の実行には完成画像がありません: {value}")
    return path / results[0]["file"], path.name, meta


def build_plan(args: argparse.Namespace, argv: list[str] | None = None, *,
               fetch: input_images.Fetch | None = None) -> Plan:
    """Stage 1: キャラクターと形状を確定し、参照画像とプロンプトを組み立てる。生成 API は呼ばない。

    ``fetch`` は ``--images`` の ``object_key`` の中身を返す関数（既定は GCS の自分の接頭辞から読む）。
    """
    try:
        source = load_shader_source()
        output_base = Path(args.out).resolve() if args.out else default_output_base()
        revisions = [item.strip() for item in args.revisions.split(";") if item.strip()]
        shared = resolve_extra_references(args.ref, output_base)
        retry_of = args.retry_of or None
        iterate_image, previous = None, {}
        if args.iterate_from:
            iterate_image, run_name, previous = _iterate_source(args.iterate_from, output_base)
            retry_of = retry_of or run_name
        images = input_images.resolve(
            input_images.parse_spec(args.images),
            locate=lambda raw: _locate(raw, output_base, "--images の path"),
            fetch=fetch or _fetch_object, iterate_base=iterate_image,
        )
        joint = bool(getattr(args, "subject_list", None))
        if joint:
            entries = [dict(item) for item in args.subject_list]
        else:
            entries = [{"mode": args.mode, "object": args.object, "state": args.state, "face": args.face,
                        "parts": args.part, "expression": args.expression, "tail_layout": args.tail_layout}]
        object_images = [image for image in images if image["kind"] == "object"]
        for image in object_images:
            index = image.get("subject") or (None if joint else 1)
            if index is None or index > len(entries) or not entries[index - 1].get("object"):
                raise ValueError("役割 object（変形先の参考）の画像は、物品化するキャラクターのものだけ使えます"
                                 + ("（合同では subject に何体目かを書く）。" if joint else "（--object のとき）。"))
        if iterate_image and not any(image["kind"] == "base" for image in images):
            if load_reference_bytes(iterate_image, max_side=reference_max_side()) is None:
                raise ValueError(f"--iterate-from の画像を読めません: {args.iterate_from}")
            base = _base_reference(iterate_image)               # 役割 base の画像があれば、そちらを起点にする
            if any(image["kind"] == "markup" for image in images):
                base["stages"] = input_images.without_final(base["stages"])
            shared.insert(0, base)
        # 合同の変形先の参考は、そのキャラクターのラフ・検査と清書に渡す（ほかの入力画像は清書だけ）
        shared = input_images.arrange(shared + [image for image in images if not (joint and image["kind"] == "object")], [])
        if joint and args.quick and not any(ref.get("kind") == "base" for ref in shared):
            raise ValueError("合同の --quick は、加筆の起点（--iterate-from か、役割 base の画像）があるときだけ使えます。")
        observations = previous.get("design_observations") if args.quick else None

        if joint:
            targets = [(dataset.find_any(str(entry["id"]).strip(), args.work), entry) for entry in entries]
        else:
            targets = [(dataset.find_character(badge=args.badge, name=args.name, work_key=args.work), entries[0])]

        subjects: list[Subject] = []
        policy = content_policy.load()
        content_policy.check_permits(args.permit, [record for record, _ in targets], policy)
        # 対象の無い許可は、いま決まる作品に固定して記録する（改稿で引き継いでも別の作品へ移らない。#62）
        qualified = content_policy.qualify_permits(args.permit, [record for record, _ in targets], policy)
        if qualified != list(args.permit or []):
            argv = [*_without_permits(argv or []), *(f"--permit={permit}" for permit in qualified)]
            args.permit = qualified
        for number, (record, entry) in enumerate(targets, start=1):
            character = dataset.summarize_character(record, _subject_form(record, entry, args.form, joint),
                                                    state=entry.get("state") or "",
                                                    costume=args.costume)
            character["content_restrictions"] = content_policy.for_work(record["work_key"], args.permit, policy, record)
            if args.height_cm and not joint:
                character.update(height_cm=args.height_cm, height_note="実行時の指定")
            limbs = {key: entry.get(key) or getattr(args, key) for key in ("arms", "legs", "appendages")}
            if entry.get("object"):
                spec = build_object_spec(entry["object"], face=entry.get("face"), height_cm=character["height_cm"],
                                         **limbs)
            else:
                if entry.get("face"):
                    raise ValueError(f"{character['name_ja']}: face は物品化（object）のキャラクターだけに指定できます。")
                spec = build_shape_spec(int(entry["mode"]), source, height_cm=character["height_cm"], size=args.size,
                                        **limbs)
                if character["form"] == "corefolder":
                    from_corefolder(spec)
            apply_details(spec, parts=parse_parts(entry.get("parts")), tail_layout=entry.get("tail_layout") or "",
                          expression=entry.get("expression") or "")
            # 合同の 1 体ずつのラフは場面なしで並べる構図で描くので、構図と検査にも場面を渡さない（場面は清書で使う）
            cue_rules.apply(spec, "showcase" if joint else args.composition, getattr(args, "cue_list", None),
                            args.cue_note,
                            requested="" if joint else " / ".join(t for t in (args.scene, args.extra) if t))
            cue_rules.drop_absent_number(spec, character)
            official = [] if args.no_refs else dataset.collect_reference_images(record, character["form"],
                                                                                 state=character["state"])
            if joint:       # 1 体ずつのラフは場面なしで描き、場面と入力画像は合同の清書で使う
                mine = [image for image in object_images if image.get("subject") == number]
                references = input_images.arrange(mine, official)

                # 画風も清書だけで使う。ラフは清書で外見の基準になるので、公式画像の線と塗りで描く。2026-11-26 の
                # 合同では「ゆるいちびキャラ風」がラフにも効き、脚を出して座る 42 やハートを描き足した 24 が出た
                def build(refs: list[dict[str, Any]], character=character, spec=spec) -> str:
                    return build_prompt(character, spec, references=refs)
            else:
                references = input_images.arrange(shared, official)

                def build(refs: list[dict[str, Any]], character=character, spec=spec) -> str:
                    return build_prompt(
                        character, spec, layout=args.layout, amount=args.amount, references=refs,
                        scene=args.scene, style=args.style, extra=args.extra, revisions=revisions,
                    )
            subjects.append(Subject(record=record, gate=dataset.generation_gate(record), character=character,
                                    spec=spec, references=references, prompt=build(for_stage(references, 3)),
                                    build=build))
    except (dataset.CharacterLookupError, ShapeSourceError, FileNotFoundError, ValueError) as err:
        raise PipelineInputError(str(err)) from err
    argv = list(argv or [])
    if args.subjects and not args.subjects.strip().startswith("["):
        # 改稿は記録した argv を使い回すので、ファイルの名前ではなく読み込んだ中身を残す（あとで編集・削除されても変わらない）
        argv = [arg for index, arg in enumerate(argv) if not (
            arg.startswith("--subjects=") or arg == "--subjects" or (index and argv[index - 1] == "--subjects"))]
        argv.append("--subjects=" + json.dumps(args.subject_list, ensure_ascii=False))
    return Plan(args=args, argv=argv, source=source, subjects=subjects, shared_references=shared,
                revisions=revisions, output_base=output_base, retry_of=retry_of, images=images,
                observations=observations if isinstance(observations, dict) else {})


MANUAL_FIX_DIR = "manual_fix"


def _escalate_to_manual(run_dir: Path, images: list[Path], issues: dict[str, list[str]]) -> dict[str, Any]:
    """自動のやり直しの上限（Stage 5 の各修正 1 回）を使い切っても指摘が残った清書を、手作業の修正用に退避する。

    API へ再投入せず、``manual_fix/`` の写しと指摘一覧を Gemini のチャットなどで部分修正する（#88）。
    禁止事項が残った清書（withheld）は渡さない。
    """
    target = run_dir / MANUAL_FIX_DIR
    target.mkdir(parents=True, exist_ok=True)
    entries = []
    for image in images:
        shutil.copyfile(image, target / image.name)
        entries.append({"image": image.name, "source": _relative([image], run_dir)[0], "issues": issues[image.name]})
    (target / "issues.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[INFO] 自動修正の上限に達したため、{len(entries)} 枚を手作業の修正用に退避しました: {target}")
    return {"dir": MANUAL_FIX_DIR, "images": [entry["image"] for entry in entries]}


def _relative(paths: list[Path], run_dir: Path) -> list[str]:
    return [path.relative_to(run_dir).as_posix() for path in paths]


def _subject_meta(subject: Subject) -> dict[str, Any]:
    character, spec = subject.character, subject.spec
    return {
        "character": {k: character[k] for k in
                      ("name_ja", "name_en", "work_key", "db_key", "identity", "form", "height_cm", "height_note",
                       "state", "state_note", "costume", "costume_note")},
        "ai_training_gate": subject.gate,
        "content_restrictions": subject.character.get("content_restrictions"),
        "shape": {
            "kind": spec.get("kind", "mode"), "label": shape_label(spec),
            "mode": spec["mode"], "key": spec["key"], "name_ja": spec["name_ja"], "size": spec["size"],
            "limbs": spec["limbs"], "appendages": spec["appendages"], "dimensions": spec["dimensions"],
            "dimensions_cm": spec["dimensions_cm"], "face": spec["face"], "before": spec["before"],
            "composition": spec["composition"], "cues": spec["cues"], "cue_note": spec["cue_note"],
            "parts": spec.get("parts") or {}, "tail_layout": spec.get("tail_layout") or "",
            "expression": spec.get("expression") or "",
        },
        "reference_images": [{"path": ref["rel"], "role": ref["role"]} for ref in subject.references],
    }


def _request_lines(plan: Plan) -> list[str]:
    """ガイドラインの判定に渡す、依頼の内容（何を描かせるか）の一覧。"""
    args, lines = plan.args, []
    for subject in plan.subjects:
        character, spec = subject.character, subject.spec
        name = character["name_ja"]
        lines.append(f"{name}（{character['work_key']}）: {shape_label(spec)}")
        parts = "、".join(f"{key}={value}" for key, value in (spec.get("parts") or {}).items())
        for label, value in (("変形前の状態", character["state"] or character["state_note"]),
                             ("衣装", character["costume"] or character["costume_note"]), ("部位の割り当て", parts),
                             ("表情", spec.get("expression")), ("尾の配置", spec.get("tail_layout"))):
            if value:
                lines.append(f"{name} の{label}: {value}")
    for label, value in (("場面", args.scene), ("追加の指定", args.extra), ("画風", args.style),
                         ("手がかりの補足", args.cue_note)):
        if value:
            lines.append(f"{label}: {value}")
    lines += [f"前回からの変更点: {item}" for item in plan.revisions]
    lines += [f"入力画像の説明: {image['note']}" for image in plan.images if image.get("note")]
    return lines


def _without_permits(argv: list[str]) -> list[str]:
    kept, skip = [], False
    for arg in argv:
        if skip or arg.startswith("--permit="):
            skip = False
            continue
        skip = arg == "--permit"
        if not skip:
            kept.append(arg)
    return kept


def screen_content(plan: Plan, vision: Vision) -> dict[str, Any] | None:
    """生成の前に、依頼の内容が原著作者のガイドラインの禁止事項に当たらないかを判定する。

    当たる、または判定できなければ PipelineInputError（判定できないものを許可として扱わない）。
    上流に宣言が無い版では何もしない。
    """
    # 同じ作品でも、キャラクター宛ての許可で制限が人物ごとに違うことがあるので、制限の中身でまとめる
    restrictions: list[dict[str, Any]] = []
    for subject in plan.subjects:
        restriction = subject.character.get("content_restrictions")
        if not restriction:
            continue
        same = next((r for r in restrictions if {**r, "target": ""} == {**restriction, "target": ""}), None)
        if same is None:
            restrictions.append({**restriction, "target": subject.character["name_ja"]})
        elif subject.character["name_ja"] not in same["target"].split("、"):
            same["target"] += "、" + subject.character["name_ja"]
    if not restrictions:
        return None
    requests = _request_lines(plan)
    mark = len(vision_retries())
    works = sorted({restriction["work_key"] for restriction in restrictions})

    def stopped(status: str, items: list[str]) -> dict[str, Any]:
        # 生成前に止めた実行でも、判定に使った作品・版・聞き直しの回数を追えるようにする（#62）
        record = {"status": status, "items": items, "works": works, "policy": content_policy.version(),
                  "retries": len(vision_retries()) - mark}
        print("[INFO] 生成前の内容判定: " + json.dumps(record, ensure_ascii=False), file=sys.stderr)
        return record

    try:
        hits = content_policy.screen(requests, restrictions, vision)
    except (ProviderError, ValueError) as err:
        raise PipelineInputError(f"原著作者のガイドラインに当たるかを判定できなかったため、生成しません: {err}",
                                 stopped("unchecked", [])) from err
    if hits:
        permit = any(item["kind"] != "prohibited" for restriction in restrictions for item in restriction["restricted"])
        raise PipelineInputError(
            "原著作者のガイドラインに当たるため、生成しません: "
            + " / ".join(f"{hit['item']}（{hit['reason']}）" for hit in hits)
            + ("。「許可が必要」の項目で原著作者の許可を得ている場合は、--permit（コネクタは permits）に項目名を指定してください。"
               if permit else ""), stopped("violation", [hit["item"] for hit in hits]))
    return {"requests": requests, "hits": [],
            "permitted": sorted({name for restriction in restrictions for name in restriction["permitted"]}),
            "works": works,
            "policy": content_policy.version(), "retries": len(vision_retries()) - mark,
            # 生成前の判定は依頼の文面だけを見る。入力画像そのもの（加筆の起点・赤入れ・参考）は、生成後の画像の
            # 内容検査（Stage 4・5、--quick の出力前の検査）で確かめる
            "scope": "依頼の文面（形状・状態・衣装・場面・追加の指定・変更点・入力画像の説明）。画像そのものは生成後の検査で見る"}


def execute(
    plan: Plan,
    *,
    generate: Generator | None = None,
    vision: Vision | None = None,
    confirm: Confirm | None = None,
    on_stage: StageCallback | None = None,
) -> dict[str, Any]:
    """生成して記録を残し、結果の要約を返す。

    ``generate`` / ``vision`` はテスト用の差し替え口。``confirm`` は Stage 2 の観察失敗時に
    続行可否を返す関数（既定は端末で尋ねる）。``on_stage`` は Stage 3・4 の完了通知。
    """
    args = plan.args
    generator, rougher, model = (generate, generate, "injected") if generate else _provider(args.provider)
    if vision is None:
        from ..openai import vision as vision_module
        vision, vision_model = vision_module.ask_json, vision_module.resolve_model()
    else:
        vision_model = "injected"

    retry_mark = len(vision_retries())
    screening = screen_content(plan, vision)
    if screening is None:
        print("[WARN] 上流（CreationsAI）にガイドラインの宣言が無い版のため、内容の判定をしません。"
              "完成画像は従来どおり出し、記録の content_review に no_policy と残します。")
    run_dir = build_run_dir(args.provider, plan.run_label, plan.output_base)
    first = plan.subjects[0]
    stem = first.slug if not plan.joint else "joint"
    meta = {
        "run_id": run_dir.name,
        "pipeline": "quick" if args.quick else "five-stage",
        "iteration": plan.iteration or None,
        "argv": plan.argv,
        "service": args.provider,
        "model": model,
        # --quick でも、ガイドラインの宣言がある版では完成画像の禁止事項だけを検査する
        "inspection_model": vision_model if not args.quick or screening else None,
        "subjects": [_subject_meta(subject) for subject in plan.subjects],
        "layout": args.layout,
        "composition": args.composition,
        "amount": args.amount,
        "aspect": plan.aspect,
        "count": args.count,
        "rough_count": None if args.quick else plan.rough_count,
        "prompt_pack": json.loads(args.pack_meta) if args.pack_meta else None,
        "scene": args.scene,
        "style": args.style,
        "extra": args.extra,
        "revisions": plan.revisions,
        "retry_of": plan.retry_of,
        "overrides": _overrides(args),
        "shared_reference_images": [{"path": ref["rel"], "role": ref["role"]} for ref in plan.shared_references],
        "input_images": input_images.materialize(plan.images, run_dir),
        "sources": _source_meta(plan.source),
        "content_screening": screening,
        "prompt_file": "prompt.txt",
    }
    initialize_run_logs(
        run_dir, prompt_text=first.prompt, meta=meta,
        character="、".join(subject.character["name_ja"] for subject in plan.subjects),
        shape="、".join(shape_label(subject.spec) for subject in plan.subjects),
        layout=args.layout,
    )
    print(f"[INFO] 実行フォルダー: {run_dir}")
    summary: dict[str, Any] = {"run_id": run_dir.name, "run_dir": str(run_dir), "label": plan.label,
                               "status": "failed", "finals": [], "errors": [], "stages": {}}

    def finish(status: str, finals: list[Path], errors: list[str], extra: dict[str, Any]) -> dict[str, Any]:
        # Vision に断られて聞き直した回数と目的（内容判定・画像の検査）。判定の追跡用（#62）
        extra = {**extra, "vision_retries": vision_retries()[retry_mark:]}
        finalize_run_logs(run_dir, status=status, errors=errors,
                          results=[{"file": name, "status": "ok"} for name in _relative(finals, run_dir)],
                          extra=extra)
        summary.update(status=status, finals=[str(path) for path in finals], errors=errors)
        if extra.get("issues"):
            summary["issues"] = extra["issues"]
            summary["message"] = ("完成画像に検査の指摘が残っています。画像を見て、必要なら赤入れか revisions で改稿してください: "
                                  + " / ".join(f"{name}: {'、'.join(items)}" for name, items in extra["issues"].items()))
        return summary

    def notify(stage: str, paths: list[Path]) -> None:
        summary["stages"].setdefault(stage, []).extend(str(path) for path in paths)
        if on_stage:
            try:
                on_stage(stage, paths, run_dir)
            except Exception as err:  # noqa: BLE001 — 通知の失敗で生成を止めない
                print(f"[WARN] {stage} の通知に失敗しました: {err}")

    def with_block(text: str, block: str) -> str:
        return text + ("\n" + block + "\n" if block else "")

    stages: dict[str, Any] = {"stage2": [], "stage3": [], "stage4": []}
    try:
        if args.quick:
            # 観察と形の検査を省く。加筆の起点が以前の実行なら、その実行が残した観察を使い回す
            blocks = {subject.key: plan.observations.get(subject.key) or "" for subject in plan.subjects}
            if plan.joint:
                references = _joint_references(plan)
                prompt = _build_joint_prompt(plan, references, blocks)
            else:
                references = for_stage(first.references, 3)
                prompt = with_block(first.build(references), blocks[first.key])
            if plan.iteration:
                prompt = QUICK_EDIT_HEADER + prompt
            (run_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
            result = (rougher if plan.iteration else generator)(prompt, references=references, out_dir=run_dir,
                                                               stem=stem, aspect=plan.aspect, count=args.count)
            missing = args.count - len(result.files)
            errors = [f"{missing} 枚が生成されませんでした。"] if missing > 0 else []
            # 形の検査は省くが、外へ出す前に禁止事項だけは検査する（上流に宣言が無い版では Vision を呼ばない）
            restrictions = [subject.character.get("content_restrictions") for subject in plan.subjects]
            # 合同では、制限ごとに当てはめる人物を名前と番号で示す（キャラクター宛ての許可を別の子に効かせない）
            labels = [subject.character["name_ja"]
                      + (f"（番号 {mark}）" if (mark := _marking_text(subject.character)) else "")
                      for subject in plan.subjects]
            content_review = {_relative([path], run_dir)[0]: content_policy.inspect_image(path, restrictions, vision,
                                                                                         labels)
                              for path in result.files}
            finals = [path for path in result.files
                      if content_policy.releasable(content_review[_relative([path], run_dir)[0]])]
            withheld = {name: judged for name, judged in content_review.items() if not content_policy.releasable(judged)}
            if withheld:
                errors.append(f"{len(withheld)} 枚は原著作者のガイドラインの内容判定により出力しません: "
                              + " / ".join(f"{name}（{judged['status']}: {judged['reason']}）"
                                           for name, judged in withheld.items()))
            summary["content_review"] = content_review
            summary["withheld"] = {name: judged["reason"] for name, judged in withheld.items()}
            return finish("failed" if not finals else "partial" if errors else "ok", finals, errors,
                          {"model": result.model, "api_mode": result.api_mode,
                           "content_review": content_review, "withheld": summary["withheld"],
                           "design_observations": {key: block for key, block in blocks.items() if block}})

        # (対象, 観察ブロック, Stage 4 を通った画像, 参照の並びからプロンプトを組む関数)
        best: list[tuple[Subject, str, list[Path], Callable[[list[dict[str, Any]]], str]]] = []
        designs: dict[str, dict[str, Any]] = {}
        rough_findings: dict[Path, list[str]] = {}
        allow_mirror = not plan.joint and args.layout == "single"
        for index, subject in enumerate(plan.subjects, start=1):
            root = run_dir / f"char_{subject.character['slug']}_{index:02d}" if plan.joint else run_dir
            name = subject.character["name_ja"]
            print(f"[INFO] Stage 2: {name} の公式設定画を観察します。")
            design = observe_design(subject.character, subject.references, root / "stage2_reference",
                                    vision=vision, confirm=confirm)
            block = observation_block(design, subject.character)
            designs[subject.key] = design

            def compose(refs: list[dict[str, Any]], subject=subject, block=block) -> str:
                return with_block(subject.build(refs), block)

            rough_references = for_stage(subject.references, 3)
            print(f"[INFO] Stage 3: {name} のラフを {plan.rough_count} 枚生成します。")
            rough = _draw_roughs(generator, rougher, compose(rough_references), references=rough_references,
                                 out_dir=root / "stage3_rough", aspect=LAYOUT_ASPECT[args.layout], count=plan.rough_count)
            rough_model, api_mode = rough.model, rough.api_mode
            notify("stage3", rough.files)

            print(f"[INFO] Stage 4: {name} のラフを検査します。")
            stage4 = correct_roughs(
                rough.files, compose=compose, character=subject.character, spec=subject.spec, layout=args.layout,
                amount=args.amount, design=design, references=rough_references,
                stage_dir=root / "stage4_correct", aspect=LAYOUT_ASPECT[args.layout],
                generator=rougher, editor=rougher, vision=vision, allow_mirror=allow_mirror,
            )
            rough_findings.update(stage4["remaining"])
            # リンクを返すのは、内容検査を通ったラフだけ（禁止事項が残った・検査できなかったラフは all に入らない）
            notify("stage4", [path for path in stage4["all"]
                              if content_policy.releasable(stage4["content"].get(path))])
            best.append((subject, block, stage4["all"], compose))
            stages["stage2"].append({"character": name, "fallback": design["fallback"],
                                     "observations": len(design["observations"]),
                                     "conflicts": design["conflicts"], "sources": design["sources"]})
            stages["stage3"] += _relative(rough.files, run_dir)
            stages["stage4"].append({"character": name, "files": _relative(stage4["all"], run_dir),
                                     "content_blocked": _relative(stage4["content_blocked"], run_dir),
                                     "actions": [entry["action"] for entry in stage4["log"]],
                                     "log": (root / "stage4_correct" / "analysis_log.json")
                                     .relative_to(run_dir).as_posix()})
            if not stage4["all"]:
                raise ContentBlocked(f"{name} のラフすべてで、原著作者のガイドラインの禁止事項が残ったか内容を"
                                     "検査できなかったため、清書しません: "
                                     + " / ".join(stage4["content"][path]["reason"]
                                                  for path in stage4["content_blocked"]))

        # 清書はラフの線と塗りを引き継ぐ。Stage 4 の並びで選んだラフのうち、作風が公式から離れたものは白黒にして形と構図だけを渡す
        guide_dir = run_dir / "stage5_final" / "rough_guides"
        style_gate: list[dict[str, Any]] = []

        def pick(subject: Subject, images: list[Path], role: str, count: int) -> list[dict[str, Any]]:
            official = [Path(ref["path"]) for ref in subject.references if ref.get("official")][:2]
            picked, record = select_roughs(images, official, vision, guide_dir, role, count)
            style_gate.extend({**row, "character": subject.character["name_ja"],
                               "file": _relative([row["file"]], run_dir)[0]} for row in record)
            return picked

        if plan.joint:
            roughs = [ref for subject, _, images, _ in best
                      for ref in pick(subject, images, f"検査を通ったラフ: {subject.character['name_ja']}", 1)]
            references = _joint_references(plan, final=True)
            final_prompt = _build_joint_prompt(
                plan, roughs + references, {subject.key: block for subject, block, _, _ in best}
            )
            header = JOINT_HEADER
            title = "ShapeChange " + " + ".join(subject.character["name_ja"] for subject in plan.subjects)
        else:
            roughs = pick(first, best[0][2], "検査を通ったラフ", 2)
            references, header = for_stage(first.references, 5), SINGLE_HEADER
            final_prompt = best[0][3](roughs + references)
            title = (f"ShapeChange {first.character['name_ja']} "
                     + (f"Object {first.spec['name_ja']}" if is_object(first.spec) else f"Mode {first.spec['mode']:02d}"))
        stages["style_gate"] = style_gate
        corrections = [f"- 参照{i}: {issue}" for i, ref in enumerate(roughs, 1)
                       for issue in rough_findings.get(ref["source"], [])]
        if corrections:
            final_prompt += "\n\n[参照ラフに残った指摘 — 清書で直す部位]\n" + "\n".join(corrections)
        (run_dir / "prompt.txt").write_text(final_prompt, encoding="utf-8")

        # 清書で入った破綻は、ラフの検査（Stage 4）では見つけられない。1 体の清書は、ラフと同じ観点で検査して記録する。
        # 形状の指摘（「絵の描かれた板」など）が出た清書は、generate_finals が描き直し、残る左右反転を部分修正する
        inspected: dict[str, dict[str, Any]] = {}

        all_restrictions = [subject.character.get("content_restrictions") for subject in plan.subjects]

        def content_of(image: Path) -> dict[str, Any]:
            """清書の内容判定（Stage 5 の検査の結果から。検査が無い・できなかった清書は unchecked）。"""
            found = inspected.get(image.name)
            analyses = [] if found is None else list(found.values()) if plan.joint else [found]
            return content_policy.verdict(analyses, all_restrictions)

        mixing: dict[str, dict[str, Any]] = {}
        joint_measurements: dict[str, dict[str, Any]] = {}
        names = [subject.character["name_ja"] for subject in plan.subjects]

        def joint_review(image: Path) -> FinalReview:
            """合同の清書を 1 体ずつ検査する。ラフで通った特徴が清書で崩れたら、やり直し候補を検査する。"""
            members: dict[str, dict[str, Any]] = {}
            report = FinalReview()
            labels = [f"{name}（{index}体目）" if names.count(name) > 1 else name
                      for index, name in enumerate(names, start=1)]
            for index, (name, subject) in enumerate(zip(labels, plan.subjects)):
                found = inspect_joint_member(image, character=subject.character, spec=subject.spec,
                                             design=designs[subject.key], references=subject.references,
                                             others=names[:index] + names[index + 1:], vision=vision)
                members[name] = found
                if found["skipped"]:
                    report.complete = False
                    print(f"[WARN] Stage 5: {image.name} の {name} を検査できませんでした: {found.get('error', '')}")
                    continue
                if final_issues(found):
                    print(f"[WARN] Stage 5: {image.name} の {name} に指摘がありました: {' / '.join(final_issues(found))}")
                _record_final_issues(report, found, name)
            inspected[image.name] = members
            joint_measurements[image.name] = measure(image, vision, joint=True)
            mix = inspect_joint_mixing(image, [s.character for s in plan.subjects], vision,
                                       [images[0] for _, _, images, _ in best])
            mixing[image.name] = mix
            if mix["skipped"]:
                report.complete = False
            for issue in mix["mixed"]:
                report.add("", "配色" if issue.startswith("配色") else "取り違え", issue)
            return report

        def review(image: Path) -> FinalReview:
            found = inspect_final(image, character=first.character, spec=first.spec, layout=args.layout,
                                  amount=args.amount, design=design, references=rough_references, vision=vision)
            inspected[image.name] = found
            if found["skipped"]:
                print(f"[WARN] Stage 5: {image.name} を検査できませんでした: {found.get('error', '')}")
                return FinalReview(complete=False)
            if final_issues(found):
                print(f"[WARN] Stage 5: {image.name} の検査で指摘がありました: {' / '.join(final_issues(found))}")
            # 数えられなかった絵は、数えられなかった分だけ指摘が少なく見える。判定できないものとして扱う
            report = FinalReview(complete=not found["unverified"])
            if report.complete:
                _record_final_issues(report, found)
            return report

        print(f"[INFO] Stage 5: 完成画像を {args.count} 枚清書します。")
        stage5 = generate_finals(
            roughs, header=header, prompt=final_prompt, references=references,
            stage_dir=run_dir / "stage5_final", stem=stem, aspect=plan.aspect, count=args.count,
            generator=generator, skip_canva=args.skip_canva, title=title,
            vision=vision, fallback_to_rough=not plan.joint, review=joint_review if plan.joint else review,
            allow_mirror=allow_mirror, joint_subject_names=names if plan.joint else None,
            release=lambda image: content_policy.releasable(content_of(image)),
            restrictions=list(dict.fromkeys(
                line for subject in plan.subjects for line in content_policy.prompt_lines(
                    subject.character.get("content_restrictions"), subject.character["name_ja"] if plan.joint else ""))),
        )
    except ReferenceCancelled as err:
        return finish("cancelled", [], [str(err)], {})
    except ContentBlocked as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        return finish("failed", [], [str(err)], {"stages": stages})
    except ProviderError as err:
        print(f"[ERROR] {err}\n  プロンプトと条件は {run_dir} に残しました。", file=sys.stderr)
        return finish("failed", [], [str(err)], {})

    finals: list[Path] = stage5["all"]
    errors = [note for note in stage5["notes"] if "失敗" in note]
    # 採用しなかったやり直しの判定も記録する（なぜ採らなかったかを後から追えるように）
    judged_images = [*stage5["synth"], *(run_dir / "stage5_final" / entry["to"] for entry in stage5["retries"]
                                         if entry.get("to"))]
    content_review = {_relative([path], run_dir)[0]: content_of(path) for path in dict.fromkeys(judged_images)}
    for export, source in stage5["sources"].items():      # Canva の書き出しは、元の清書の判定を引き継ぐ
        origin = _relative([source], run_dir)[0]
        content_review[_relative([export], run_dir)[0]] = {**content_review[origin], "source": origin}
    withheld = {_relative([path], run_dir)[0]: content_review[_relative([path], run_dir)[0]]
                for path in stage5["withheld"]}
    if withheld:
        errors.append(f"{len(withheld)} 枚は原著作者のガイドラインの内容判定により出力しません: "
                      + " / ".join(f"{name}（{judged['status']}: {judged['reason']}）" for name, judged in withheld.items()))
    if len(finals) + len(withheld) < args.count:
        errors.append(f"完成画像が {args.count - len(finals) - len(withheld)} 枚足りません。")
    released = [path for path in stage5["synth"] if path not in stage5["withheld"]]
    summary["content_review"] = content_review
    summary["withheld"] = {name: judged["reason"] for name, judged in withheld.items()}
    stages["stage5"] = {"synth": _relative(stage5["synth"], run_dir),
                        "canva": _relative(stage5["canva"], run_dir), "notes": stage5["notes"]}
    if plan.joint:      # 1 体ずつの検査（Stage 4）では見つけられない、キャラクターどうしの取り違えを見る
        selected_mixing = {path.name: mixing[path.name] for path in stage5["synth"]}
        for name, inspection in selected_mixing.items():
            if inspection["mixed"]:
                print(f"[WARN] Stage 5: {name} で識別記号の取り違えが見つかりました: "
                      f"{' / '.join(inspection['mixed'])}")
        stages["stage5"]["mixing"] = mixing
        summary["mixing"] = selected_mixing
        stages["stage5"]["measurements"] = joint_measurements
        counts = {path.name: joint_tail_counts(joint_measurements[path.name]) for path in stage5["synth"]}
        summary["tail_counts"] = stages["stage5"]["tail_counts"] = {name: rows for name, rows in counts.items() if rows}
        summary["tail_count_unverified"] = stages["stage5"]["tail_count_unverified"] = {
            path.name: joint_measurements[path.name]["error"] for path in stage5["synth"]
            if "error" in joint_measurements[path.name]
        }
        issues = {}
        for path in released:
            mix = mixing[path.name]
            found = list(mix["mixed"])
            if mix["skipped"]:
                found.append("未確認: キャラクター間の取り違えを検査できませんでした。")
            for name, member in inspected[path.name].items():
                if member["skipped"]:
                    found.append(f"{name}: 未確認: このキャラクターを検査できませんでした。")
                found.extend(f"{name}: {item}" for item in final_issues(member))
            if found:
                issues[path.name] = found
    else:
        issues = {path.name: final_issues(inspected[path.name]) for path in released
                  if path.name in inspected and final_issues(inspected[path.name])}
        # 尾の本数は検査の指摘にしない（数え上げが当てにならない。#25）。数えた結果は依頼者が画像で確かめる
        counts = {path.name: inspected[path.name]["tail_counts"] for path in stage5["synth"]
                  if inspected.get(path.name, {}).get("tail_counts")}
        if counts:
            summary["tail_counts"] = counts
            print("[INFO] 尾の本数は自動では判断しません。数え上げの記録（当てにならないことがあります）: "
                  + " / ".join(f"{name}: {'、'.join(items)}" for name, items in counts.items()))
    stages["stage5"]["inspection"] = summary["final_inspection"] = inspected
    if issues:
        summary["manual_fix"] = stages["stage5"]["manual_fix"] = _escalate_to_manual(
            run_dir, [path for path in released if path.name in issues], issues)
    if stage5["retries"]:
        stages["stage5"]["retries"] = summary["final_retries"] = stage5["retries"]
    if args.tripo_check:
        stages["stage5"]["structure"] = summary["structure_check"] = _structure_check(
            plan, released, run_dir / "stage5_final" / "structure", vision,
            [(subject.character["name_ja"], subject.spec, files[0]) for subject, _, files, _ in best] if plan.joint else [])
    # 指摘が残った完成画像は、完成画像として返しつつ ok と分ける（一覧だけで気付けるように）。
    # 禁止事項の指摘は issues に残らない（その清書は withheld に回り、完成画像として返さない）
    return finish("failed" if not finals else "partial" if errors else "ok_with_issues" if issues else "ok",
                  finals, errors,
                  {"model": stage5["model"] or rough_model, "rough_model": rough_model, "api_mode": api_mode,
                   "stages": stages, "issues": issues, "content_review": content_review,
                   "withheld": summary["withheld"],
                   "design_observations": {subject.key: block for subject, block, _, _ in best if block}})


def _structure_check(plan: Plan, finals: list[Path], out_dir: Path, vision: Vision,
                     members: list[tuple[str, dict[str, Any], Path]]) -> dict[str, Any]:
    """採用された清書ごとに構造を記録する。再生成や完成ステータスには使わない。"""
    from ..tripo import structure
    results: dict[str, Any] = {}
    for path in finals:
        print(f"[INFO] Tripo: {path.name} を 3D にして、手足が形の外へ出ていないかを確かめます。")
        if plan.joint:
            found = structure.check_joint(path, members, out_dir, vision)
        else:
            found = structure.check(path, spec=plan.subjects[0].spec, out_dir=out_dir, vision=vision)
        results[path.name] = found
        if found["skipped"]:
            print(f"[WARN] Tripo: {path.name} を確かめられませんでした: {found['error']}")
        elif found["outside"] or found["unclear"]:
            print(f"[WARN] Tripo: {path.name} — " + (" / ".join(found["outside"]) or "3D が崩れて判断できませんでした"))
    return results


def _overrides(args: argparse.Namespace) -> dict[str, Any]:
    """改稿で上書きした指定（コネクタの shapechange_iterate が --overrides で渡す。「前回 → 今回」の記録）。"""
    try:
        value = json.loads(args.overrides) if args.overrides else {}
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _plan_warnings(plan: Plan) -> list[str]:
    warnings: list[str] = []
    for subject in plan.subjects:
        warnings += subject.spec["warnings"]
        if subject.character["height_cm"] is None and not is_object(subject.spec):
            warnings.append(f"{subject.character['name_ja']} は身長が DB に無いため、寸法は比率だけで指定します。")
        if not subject.references:
            warnings.append(f"{subject.character['name_ja']} は参照画像なしで生成します。")
    if plan.joint and any(image["kind"] == "markup" for image in plan.images):
        warnings.append("合同生成では、入力画像を清書（Stage 5）でだけ使います。赤入れが反映されたかの検査は行いません。")
    return warnings


def _stage_note(ref: dict[str, Any], joint: bool) -> str:
    """その画像を渡すステージ。合同の入力画像は清書だけ（変形先の参考はそのキャラクターの全ステージ）。"""
    stages = ref.get("stages", input_images.ALL_STAGES)
    if joint and not ref.get("official") and ref.get("kind") != "object":
        stages = (5,)
    return "Stage " + "・".join(str(stage) for stage in stages)


def describe_plan(plan: Plan) -> dict[str, Any]:
    """生成せずに、実行される内容（プロンプトと、役割の付いた画像の一覧）を返す。コネクタの dry_run が使う。"""
    args = plan.args
    listed = lambda refs: [{"role": ref["role"], "source": ref["rel"], "stages": _stage_note(ref, plan.joint)}  # noqa: E731
                           for ref in refs]
    summary = {
        "status": "dry_run",
        "message": "生成していません。内容を利用者に示し、承認を得てから dry_run なしで呼んでください。",
        "label": plan.label,
        "pipeline": "quick" if args.quick else "five-stage",
        "provider": args.provider, "layout": args.layout, "composition": args.composition, "aspect": plan.aspect,
        "retry_of": plan.retry_of, "iteration": plan.iteration or None, "revisions": plan.revisions,
        "max_generated_images": plan.max_generated_images,
        "rough_count": None if args.quick else plan.rough_count,
        "scene": args.scene, "extra": args.extra,
        "prompt_pack": json.loads(args.pack_meta) if args.pack_meta else None,
        "tripo_check": bool(args.tripo_check and not args.quick),
        "tripo_note": plan.tripo_note,
        "warnings": _plan_warnings(plan),
        "subjects": [{"character": subject.character["name_ja"],
                      "shape": shape_label(subject.spec),
                      "cues": subject.spec["cues"], "cue_note": subject.spec["cue_note"],
                      "parts": subject.spec.get("parts") or {}, "tail_layout": subject.spec.get("tail_layout") or "",
                      "expression": subject.spec.get("expression") or "",
                      "form": subject.character["form"],
                      "selectable_forms": [form for form in dataset.FORMS
                                           if form in ((subject.record.get("ai_hints") or {}).get("forms") or {})],
                      "state": subject.character["state"] or subject.character["state_note"] or "既定",
                      "costume": subject.character["costume"] or subject.character["costume_note"] or "usual",
                      "selectable_states": subject.character["states"],
                      "selectable_costumes": subject.character["costumes"],
                      "content_restrictions": subject.character.get("content_restrictions"),
                      "references": listed(subject.references), "prompt": subject.prompt}
                     for subject in plan.subjects],
        "shared_references": listed(plan.shared_references),
        "input_images": [input_images.describe(image) for image in plan.images],
    }
    if _overrides(args):
        summary["overrides"] = _overrides(args)
    if plan.joint:
        references = _joint_references(plan, final=not args.quick)
        if args.quick:
            attachments = references
            joint_prompt = _build_joint_prompt(plan, attachments, plan.observations)
            if plan.iteration:
                joint_prompt = QUICK_EDIT_HEADER + joint_prompt
        else:
            roughs = [{
                "kind": "rough", "role": f"検査を通ったラフ: {subject.character['name_ja']}",
                "rel": f"Stage 4 ラフ（{subject.character['name_ja']}、実行時に生成）",
            } for subject in plan.subjects]
            attachments = roughs + references
            joint_prompt = JOINT_HEADER + _build_joint_prompt(plan, attachments, {})
        summary["joint_preview"] = {
            "prompt": joint_prompt,
            "attachments": [{"role": ref["role"], "source": ref["rel"],
                             "stage": "quick edit" if args.quick else "Stage 5"}
                            for ref in attachments],
            "observations": ("reused" if plan.observations else "not available")
            if args.quick else "generated during Stage 2",
        }
    return summary


def _plan_from(argv: list[str], ask: Callable[..., dict[str, Any]] | None,
               fetch: input_images.Fetch | None) -> tuple[Plan, dict[str, Any] | None]:
    _load_env()
    argv, interpretation = expand_natural(expand_pack(list(argv)), ask)
    try:
        args = parse_args(argv)
    except SystemExit as err:
        raise PipelineInputError("引数を解釈できません。") from err
    return build_plan(args, argv, fetch=fetch), interpretation


def preview(argv: list[str], *, ask: Callable[..., dict[str, Any]] | None = None,
            fetch: input_images.Fetch | None = None) -> dict[str, Any]:
    """引数リストから計画だけを立てて返す。画像は生成しない（``--natural`` は依頼文の読み取りに LLM を呼ぶ）。"""
    plan, interpretation = _plan_from(argv, ask, fetch)
    summary = describe_plan(plan)
    if interpretation:
        summary["interpretation"] = interpretation
    return summary


def _record_final_issues(report: FinalReview, found: dict[str, Any], name: str = "") -> None:
    reasons = retry_issues(found)
    for issue in reasons:
        # 禁止事項は品質の指摘と別に、項目ごとに数える（同じ「その他」に入れると、装飾の指摘が禁止事項に入れ替わった
        # やり直しが、形の改善で採用された。1 つのカテゴリにまとめると、禁止事項 A が B に入れ替わったやり直しが通った。#62）
        if content_policy.is_violation(issue):
            category = issue.strip()
        elif issue in found["shape_issues"]:
            category = "手足" if issue.lstrip().startswith(("手足:", "手足：")) else "形状"
        elif issue.lstrip().startswith(("番号", "重複")):
            duplicate = "重複" in issue or re.search(r"「[^」]+」が\s*\d+\s*(?:か所|箇所)", issue)
            category = "番号の重複" if duplicate else "番号"
        elif issue.lstrip().startswith(laterality.PREFIXES):
            category = "左右反転"
        elif issue.lstrip().startswith("配色"):
            category = "配色"
        else:
            category = "その他"
        report.add(name, category, issue)
    # 旧式の検査回答では袖の色違いなどが部位名付きの missing に入る。
    # やり直し時に具体的な修正点として渡す。尾の本数は final_issues に含まない。
    report.details.extend(f"{name}: {issue}" if name else issue for issue in final_issues(found)
                          if issue not in reasons)


def run_pipeline(argv: list[str], *, ask: Callable[..., dict[str, Any]] | None = None,
                 fetch: input_images.Fetch | None = None, **hooks: Any) -> dict[str, Any]:
    """引数リストから計画を立てて実行する（MCP サーバーなど、プログラムからの入口）。

    ``--natural`` を読み替えた場合は、要約の ``interpretation`` に読み取り結果を入れる。
    """
    plan, interpretation = _plan_from(argv, ask, fetch)
    summary = execute(plan, **hooks)
    if interpretation:
        summary["interpretation"] = interpretation
    return summary


def run(argv: list[str] | None = None, *, ask: Callable[..., dict[str, Any]] | None = None, **hooks: Any) -> int:
    """CLI の入口。終了コード: 0 = 生成できた / 1 = 失敗・中止 / 2 = 指定の誤り・利用不可。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    _load_env()
    try:
        argv, interpretation = expand_natural(expand_pack(list(sys.argv[1:] if argv is None else argv)), ask)
        args = parse_args(argv)
        if args.list_characters:
            _print_characters(args.work)
            return 0
        if args.list_modes:
            _print_modes(load_shader_source())
            return 0
        plan = build_plan(args, argv, fetch=hooks.pop("fetch", None))
    except (PipelineInputError, ShapeSourceError) as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        return 2

    if interpretation:
        for item in interpretation["subjects"]:
            shape = item['shape'] if item['mode'] is None else f"Mode {item['mode']:02d} {item['shape']}"
            print(f"[INFO] 依頼文の読み取り: {item['character']} → {shape}")
        print(f"[INFO] {interpretation['note']}")
    for warning in _plan_warnings(plan):
        print(f"[WARN] {warning}")
    if args.dry_run and plan.tripo_note:
        print(f"[INFO] Tripo: {plan.tripo_note}")
    model = "injected" if hooks.get("generate") else _provider(args.provider)[2]
    print(f"[INFO] {plan.label}（{args.layout} / {args.provider} / {model}）")
    if args.quick:
        print(f"[INFO] 単発生成（--quick）: {args.count} 枚" + ("（加筆の起点の編集）" if plan.iteration else ""))
    else:
        per = "1 体あたり " if plan.joint else ""
        print(f"[INFO] 5 段階: ラフ {per}{plan.rough_count} 枚 → 検査と修正 → 完成 {args.count} 枚"
              f"（Canva 仕上げ: {'しない' if args.skip_canva else '連携が設定されていれば行う'}）")
    for subject in plan.subjects:
        character = subject.character
        if character["states"] or character["costumes"]:
            print(f"[INFO] {character['name_ja']} の選べる状態: {', '.join(character['states']) or 'なし'}"
                  f" / 選べる衣装: {', '.join(character['costumes']) or 'なし'}")
        for index, ref in enumerate(subject.references, start=1):
            stages = "" if ref.get("official") else f"（{_stage_note(ref, plan.joint)}）"
            print(f"[INFO] {subject.character['name_ja']} 参照{index}: {ref['role']}{stages} — {ref['rel']}")
    if plan.joint:
        for ref in plan.shared_references:
            print(f"[INFO] 合同の清書に渡す画像: {ref['role']} — {ref['rel']}")
    for image in plan.images:
        print(f"[INFO] 入力画像: 役割 {image['kind']} / 出所 {image['provenance']}"
              f"（{({**input_images.PROVENANCES, **input_images.OBJECT_PROVENANCES})[image['provenance']]}）"
              f" / {image['width']}×{image['height']}"
              + (f" / {image['license']} — {image['source_url']}" if image.get("source_url") else ""))
    for subject in plan.subjects:
        restriction = subject.character.get("content_restrictions")
        if restriction:
            print(f"[INFO] {subject.character['name_ja']} のガイドラインの制限（{restriction['group_ja']}）: "
                  + ("、".join(f"{item['label_ja']}（{item['kind']}）" for item in restriction["restricted"]) or "なし")
                  + (f" / 許可を明示: {'、'.join(restriction['permitted'])}" if restriction["permitted"] else ""))
    if args.dry_run:
        print("[INFO] --dry-run のため生成しません。以下が Stage 1 のプロンプトです。\n")
        for subject in plan.subjects:
            print(subject.prompt)
        return 0

    try:
        summary = execute(plan, **hooks)
    except PipelineInputError as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        return 2
    for path in summary["finals"]:
        print(f"[OK] 保存: {path}")
    for error in summary["errors"]:
        print(f"[WARN] {error}")
    if summary.get("message"):
        print(f"[WARN] {summary['message']}")
    if summary["status"] in ("ok", "ok_with_issues", "partial"):
        print("[INFO] 元設定と見比べて notes.md に確認結果を記入してください。")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(run())
