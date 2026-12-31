"""mcp_server/tools.py — MCP ツールの中身（MCP SDK に依存しない部分）。

ツールの入力をパイプラインの引数リストへ変換し、ジョブとして実行して、完成画像を出力シンクへ
公開する。引数リストは CLI と同じ検証を通るので、利用可否のゲートや値の範囲はここで再実装しない。
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any, Callable

from ..pipeline import shape_pipeline
from ..shape.modes import build_shape_spec
from ..shape.vrc_source import MODE_COUNT, load_shader_source
from ..utils import content_policy, dataset
from ..utils.paths import default_output_base
from . import output_sink
from .jobs import MANAGER

DRIVE_LABEL_PREFIX = "shapechange_"       # Drive / GCS 上で形状変化の出力だと分かるようにする
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _option(name: str, value: Any) -> list[str]:
    """値を ``--name=value`` の 1 要素で渡す（値が ``--`` で始まっても別の引数として解釈されない）。"""
    if value is None or value == "" or value is False:
        return []
    return [f"--{name}"] if value is True else [f"--{name}={value}"]


def _clean(value: Any) -> Any:
    """空の値（None・空文字・空の辞書）を落とす。部位の割り当て（parts）の中も同じ。"""
    if isinstance(value, dict):
        cleaned = {key: _clean(item) for key, item in value.items()}
        return {key: item for key, item in cleaned.items() if item not in (None, "", {}, [])}
    return value


def _subjects_argv(subjects: list[dict[str, Any]]) -> list[str]:
    """合同の指定。id・形状・物・状態だけなら短い ``--joint``、ほかの項目があれば ``--subjects`` の JSON にする。"""
    items = [_clean(item) for item in subjects]
    if all(set(item) <= {"id", "mode", "object", "state"} and not re.search(r"[,:]", str(item.get("object", "")))
           for item in items):
        states = [" ".join(str(item.get("state") or "").replace(";", "、").split()) for item in items]
        return (_option("states", ";".join(states) if any(states) else None)
                + _option("joint", ",".join(f"{item['id']}:{item.get('mode', item.get('object'))}" for item in items)))
    return _option("subjects", json.dumps(items, ensure_ascii=False))


def build_argv(params: dict[str, Any]) -> list[str]:
    """ツール入力（キーは CLI の引数名のアンダースコア表記）を引数リストにする。"""
    argv: list[str] = []
    for key, value in params.items():
        if key == "tripo_check" and value is False:
            argv.append("--no-tripo-check")
            continue
        if key == "subjects":            # [{"id": "85", "mode": 0}, {"id": "26", "object": "ベッド", "parts": {…}}]
            argv += _subjects_argv(value) if value else []
            continue
        if key == "permits":             # ["性転換"] → --permit=性転換（項目ごとに 1 つ）
            argv += [f"--permit={name}" for name in value or []]
            continue
        if key == "parts":               # {"arms": "肘掛け"} → --part=arms=肘掛け（部位ごとに 1 つ）
            argv += [f"--part={part}={name}" for part, name in (_clean(value or {})).items()]
            continue
        elif key == "cues":              # ["face", "number"] → --cues=face,number
            value = ",".join(value) if value else None
        elif key == "composition" and value == "showcase":
            value = None                 # 既定は引数に出さない（以前の実行の記録と同じ形に保つ）
        elif key == "revisions" and isinstance(value, list):
            value = "; ".join(str(item) for item in value)
        elif key == "images":            # [{"object_key", "role", "note", "provenance"}, ...] → --images=<JSON>
            value = json.dumps([{k: v for k, v in item.items() if v not in (None, "")} for item in value],
                               ensure_ascii=False) if value else None
        argv += _option(key.replace("_", "-"), value)
    return argv


def _without(argv: list[str], flags: tuple[str, ...], options: tuple[str, ...]) -> list[str]:
    """引数リストから、指定のフラグと、値を取るオプション（``--x=値`` と ``--x 値`` の両方）を除く。"""
    kept: list[str] = []
    skip = False
    for argument in argv:
        if skip:
            skip = False
            continue
        name = argument.split("=", 1)[0]
        if name in options:
            skip = "=" not in argument
        elif name not in flags:
            kept.append(argument)
    return kept


#: 改稿で上書きできる描き方の指定（何を描くか＝キャラクター・形状・物・layout は変えられない）。
CHANGEABLE = ("arms", "legs", "appendages", "face", "parts", "tail_layout", "expression", "cues", "cue_note",
              "extra", "scene", "style", "composition", "form", "state", "costume")
#: 合同の改稿で、キャラクターごとに上書きできる指定。
SUBJECT_CHANGEABLE = ("form", "state", "face", "arms", "legs", "appendages", "parts", "expression", "tail_layout")


def _empty(value: Any) -> bool:
    return value in ("", [], {}) or (isinstance(value, dict) and not _clean(value))


def apply_changes(previous: list[str], changes: dict[str, Any],
                  subject_changes: list[dict[str, Any]] | None = None) -> tuple[list[str], dict[str, Any]]:
    """前回の引数リストの描き方の指定を上書きし、(引数リスト, 「前回 → 今回」の記録) を返す。

    省いた指定（None）は引き継ぐ。渡した指定は前回の値と丸ごと入れ替え、空（""・[]・{}）なら消す。
    ``subject_changes`` は合同のキャラクターごとの上書き（``index`` は 1 始まり）。
    """
    unknown = sorted(set(changes) - set(CHANGEABLE))
    if unknown:
        raise ValueError(f"改稿で変えられない指定です: {', '.join(unknown)}（キャラクター・形状・物・layout は新しく生成し直す）")
    before = shape_pipeline.build_parser().parse_known_args(previous)[0]
    record: dict[str, Any] = {}
    argv = list(previous)
    for key, value in changes.items():
        if value is None:
            continue
        option = "--part" if key == "parts" else "--" + key.replace("_", "-")
        old = (shape_pipeline.parse_parts(before.part) if key == "parts"
               else getattr(before, key.replace("-", "_"), None))
        argv = _without(argv, flags=(), options=(option,))
        if not _empty(value):
            argv += build_argv({key: value})
        record[key] = {"before": old, "after": None if _empty(value) else _clean(value)}
    if subject_changes:
        if not (before.joint or before.subjects):
            raise ValueError("subjects（キャラクターごとの上書き）は、合同の実行を改稿するときだけ使えます。")
        subjects = shape_pipeline.joint_subjects(before.joint or "", before.states, before.subjects)
        for change in subject_changes:
            index = change.get("index")
            if not isinstance(index, int) or not 1 <= index <= len(subjects):
                raise ValueError(f"subjects の index は 1〜{len(subjects)} で指定してください: {index}")
            entry = subjects[index - 1]
            for key, value in change.items():
                if key == "index" or value is None:
                    continue
                if key not in SUBJECT_CHANGEABLE:
                    raise ValueError(f"合同の改稿で、キャラクターごとに変えられない指定です: {key}")
                record[f"subjects[{index}].{key}"] = {"before": entry.get(key),
                                                      "after": None if _empty(value) else _clean(value)}
                if _empty(value):
                    entry.pop(key, None)
                else:
                    entry[key] = _clean(value)
        argv = _without(argv, flags=(), options=("--joint", "--states", "--subjects")) + _subjects_argv(subjects)
    return argv, record


def iterate_argv(run_id: str, revisions: list[str], overrides: dict[str, Any],
                 changes: dict[str, Any] | None = None,
                 subject_changes: list[dict[str, Any]] | None = None) -> list[str]:
    """以前の実行と同じ指定に、改稿の起点と変更点を足した引数リストを作る。

    起点の実行が手元に無ければ（サーバーが止まって ``outputs/`` が消えたあと）、GCS から戻す。
    前回の入力画像・変更点・単発の指定は引き継がない（前回の起点や赤入れは、前回の絵に対するもの）。
    許可（``overrides["permits"]``）は、None なら前回のまま引き継ぎ、リストなら入れ替え、[] なら外す。
    ``changes`` / ``subject_changes`` は描き方の指定の上書き（:func:`apply_changes`）。上書きは ``--overrides`` で記録する。
    前回の画像モデルが ``mixed``（2026-12-31 までの既定）なら ``openai`` に読み替え、同じ記録に残す。
    """
    name = Path(run_id).name
    meta_file = default_output_base() / name / "run_meta.json"
    if not meta_file.is_file() and not (_keeps_runs_remotely()
                                        and output_sink.restore_run(name, default_output_base())):
        raise ValueError(f"実行 {run_id} が見つかりません。shapechange_list_runs で確認してください。")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    previous = meta.get("argv") or []
    if not previous:
        raise ValueError(f"実行 {run_id} には元の指定が記録されていないため、改稿の起点にできません。")
    # --tripo-check は課金を伴うので、前回の指定を黙って引き継がない（毎回 tripo_check で選ぶ）
    previous = _without(previous, flags=("--quick", "--dry-run", "--tripo-check", "--no-tripo-check"),
                        options=("--images", "--iterate-from", "--revisions", "--retry-of", "--overrides"))
    previous, record = apply_changes(previous, changes or {}, subject_changes)
    # CLI で --provider が省略された実行も、現在の既定値ではなく当時の送り先を使う。
    parsed = shape_pipeline.build_parser().parse_known_args(previous)[0]
    provider = meta.get("service")
    if provider not in shape_pipeline.PROVIDERS:
        provider = parsed.provider
    target_provider = "openai" if provider == "mixed" else provider
    if target_provider != provider:
        record["provider"] = {"before": provider, "after": target_provider}
    if target_provider != provider or target_provider != parsed.provider:
        previous = _without(previous, flags=(), options=("--provider",)) + [f"--provider={target_provider}"]
    # 許可は、省けば前回のものをそのまま引き継ぎ（対象もそのまま。範囲を広げない）、渡せば入れ替える。[] は明示の解除
    overrides = dict(overrides)
    permits = overrides.pop("permits", None)
    if permits is not None:
        before = list(parsed.permit)
        previous = _without(previous, flags=(), options=("--permit",))
        overrides["permits"] = permits
        if sorted(before) != sorted(permits):
            record["permits"] = {"before": before, "after": list(permits)}
    return previous + build_argv({"iterate_from": name, "revisions": revisions, **overrides,
                                  "overrides": json.dumps(record, ensure_ascii=False) if record else None})


def dry_run(argv: list[str]) -> dict[str, Any]:
    """生成せずに、プロンプトと役割の付いた画像の一覧を返す（画像の生成は呼ばない）。"""
    try:
        return shape_pipeline.preview(argv)
    except shape_pipeline.PipelineInputError as err:
        return {"status": "error", "message": str(err)}


def create_upload_slot(content_type: str) -> dict[str, Any]:
    """入力画像 1 枚の置き場を作り、アップロードのしかたを添えて返す。"""
    slot = output_sink.create_upload_slot(content_type)
    if slot["note"]:
        return {"status": "error", "message": slot.pop("note"),
                "hint": "GCS を使わない環境では、画像を references/ か outputs/ に置いて CLI の --images で渡します。"}
    headers = " ".join(f'-H "{name}: {value}"' for name, value in slot["headers"].items())
    slot.pop("note")
    return {"status": "ok", **slot,
            "upload_command": f'curl -sS -X PUT {headers} --upload-file <画像ファイル> "<upload_url>"',
            "message": "upload_url へ headers を付けて PUT したあと、object_key を生成ツールの images に渡してください。"
                       "受け付けるのは、このパイプラインの生成結果と依頼者自身の作品だけです。画像は 7 日で消えます。"}


def _keeps_runs_remotely() -> bool:
    """実行の記録を GCS にも置く設定か（手元だけで動かす ``OUTPUT_SINK=local`` では GCS に触れない）。"""
    return output_sink.current_sink() != "local"


#: Stage 3 のラフは、ガイドラインの内容検査より前の画像。リンクを作らず、枚数だけを返す。
PRE_INSPECTION_NOTE = "内容検査前のラフのため、リンクを返しません（内容検査を通ったラフは stage4 に載ります）"


def _released_finals(summary: dict[str, Any]) -> list[str]:
    """完成画像のうち、内容判定が外へ出してよいもの（content_policy.releasable）だけを返す。

    パイプラインが外した画像は ``finals`` に入らないが、念のため判定の無い画像もここで止める（#62）。
    """
    review = summary.get("content_review") or {}
    run_dir = Path(summary.get("run_dir") or "")
    released = []
    for path in summary.get("finals") or []:
        key = Path(path).relative_to(run_dir).as_posix() if run_dir.parts and Path(path).is_relative_to(run_dir) else path
        if content_policy.releasable(review.get(key)):
            released.append(path)
        else:
            summary.setdefault("withheld", {})[key] = "内容判定の記録がありません"
    return released


def _publish(summary: dict[str, Any]) -> dict[str, Any]:
    label = DRIVE_LABEL_PREFIX + summary["run_id"]
    summary["finals"] = _released_finals(summary)
    summary["outputs"] = output_sink.publish(summary["finals"], run_label=label)
    summary["sink"] = output_sink.current_sink()
    return summary


def submit(kind: str, argv: list[str], *, pipeline: Callable[..., dict[str, Any]] | None = None) -> dict[str, Any]:
    """生成ジョブを登録して、すぐに ``{"job_id", "status"}`` を返す。"""
    run = pipeline or shape_pipeline.run_pipeline
    job_id = uuid.uuid4().hex[:12]

    def on_stage(stage: str, paths: list[Path], run_dir: Path) -> None:
        # Stage 4 はパイプラインが内容検査を通ったラフだけを渡す。Stage 3 のラフは検査前なのでリンクを作らない
        if stage == "stage3":
            MANAGER.update_partial_result(job_id, stage, {"count": len(paths), "intermediate": [],
                                                          "note": PRE_INSPECTION_NOTE}, str(run_dir))
            return
        published = output_sink.publish_intermediate(
            [str(path) for path in paths], run_label=f"{DRIVE_LABEL_PREFIX}{run_dir.name}_{stage}")
        MANAGER.update_partial_result(job_id, stage, {"count": len(paths), "intermediate": published}, str(run_dir))

    def work() -> dict[str, Any]:
        summary = run(argv, confirm=lambda warning: MANAGER.confirm_reference(job_id, warning), on_stage=on_stage)
        summary = _publish(summary)
        if _keeps_runs_remotely():                     # 改稿の起点を、サーバーが止まったあとも使えるように残す
            summary["stored"] = output_sink.store_run(summary["run_dir"])
        return summary

    job = MANAGER.submit(kind, {"argv": argv}, work, job_id=job_id)
    return {"job_id": job.job_id, "status": job.status, "kind": kind,
            "message": "ジョブを登録しました。shapechange_job_status で進捗と完成画像のリンクを確認してください。"}


def job_status(job_id: str) -> dict[str, Any]:
    job = MANAGER.get(job_id)
    if job is None:
        return {"status": "not_found",
                "message": "この job_id の記録はありません。shapechange_list_runs で実行結果を確認してください。"}
    return job.snapshot()


def _run_entry(run_id: str, meta: dict[str, Any], location: str) -> dict[str, Any]:
    return {
        "run_id": run_id, "status": meta.get("status"), "pipeline": meta.get("pipeline"),
        "created_at": meta.get("created_at"), "retry_of": meta.get("retry_of"),
        "subjects": [f"{s['character']['name_ja']} → "
                     + (s["shape"].get("label") or f"Mode {s['shape']['mode']:02d} {s['shape']['name_ja']}")
                     for s in meta.get("subjects") or []],
        "results": [item["file"] for item in meta.get("results") or []],
        "location": location,
    }


def list_runs(limit: int = 20) -> list[dict[str, Any]]:
    """実行を新しい順に返す。手元の outputs/ に加えて、GCS に残した実行（``location: gcs``）も並べる。

    GCS だけに残っている実行も、``shapechange_iterate`` の起点にできる（そのときに手元へ戻す）。
    """
    base = default_output_base()
    runs: dict[str, dict[str, Any]] = {}
    for folder in sorted((p for p in base.iterdir() if p.is_dir()), reverse=True) if base.is_dir() else []:
        meta_file = folder / "run_meta.json"
        if not meta_file.is_file():
            continue
        runs[folder.name] = _run_entry(folder.name, json.loads(meta_file.read_text(encoding="utf-8")), "local")
        if len(runs) >= limit:
            break
    if _keeps_runs_remotely():
        for meta in output_sink.list_stored_runs(limit):
            runs.setdefault(meta["run_id"], _run_entry(meta["run_id"], meta, "gcs"))
    return sorted(runs.values(), key=lambda run: run["run_id"], reverse=True)[:limit]


def run_logs(run_id: str) -> dict[str, Any]:
    """実行 1 件の記録（プロンプト・条件・検査ログ・中間画像）を返す。"""
    run_dir = default_output_base() / Path(run_id).name
    meta_file = run_dir / "run_meta.json"
    if not meta_file.is_file() and _keeps_runs_remotely():      # 手元に無ければ、GCS に残した記録と完成画像を戻す
        output_sink.restore_run(run_dir.name, default_output_base())
    if not meta_file.is_file():
        return {"status": "not_found", "message": f"実行 {run_id} が見つかりません。"}
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    read = lambda path: path.read_text(encoding="utf-8") if path.is_file() else None  # noqa: E731
    inspections = [json.loads(path.read_text(encoding="utf-8"))
                   for path in sorted(run_dir.rglob("stage4_correct/analysis_log.json"))]
    return {
        "run_id": run_dir.name,
        "meta": meta,
        "prompt": read(run_dir / "prompt.txt"),
        "notes": read(run_dir / "notes.md"),
        "observations": [json.loads(path.read_text(encoding="utf-8"))
                         for path in sorted(run_dir.rglob("stage2_reference/observation.json"))],
        "inspections": inspections,
        "intermediate": output_sink.publish_intermediate(
            _released_roughs(run_dir), run_label=f"{DRIVE_LABEL_PREFIX}{run_dir.name}_logs"),
        "intermediate_note": "内容検査を通ったラフだけのリンクです（検査前のラフ・禁止事項が残ったラフは出しません）",
    }


def _released_roughs(run_dir: Path) -> list[str]:
    """Stage 4 の内容検査を通ったラフ（検査の記録に判定がある画像）だけを返す。検査前・禁止事項・未検査の画像は出さない。"""
    released = []
    for log in sorted(run_dir.rglob("stage4_correct/analysis_log.json")):
        root = log.parent.parent
        for entry in json.loads(log.read_text(encoding="utf-8")):
            path = root / str(entry.get("result") or "")
            if (entry.get("result") and content_policy.releasable(entry.get("content"))
                    and path.resolve().is_relative_to(run_dir.resolve()) and path.suffix.lower() in _IMAGE_SUFFIXES
                    and path.is_file()):
                released.append(str(path))
    return sorted(dict.fromkeys(released))


def refresh_canva_token() -> dict[str, Any]:
    """Secret Manager の最新の Canva のアクセストークンを読み直す（更新はしない。トークンの値は返さない）。"""
    from ..tools import refresh_canva_token as canva_token

    try:
        return canva_token.reload_token()
    except canva_token.CanvaTokenError as err:
        return {"status": "error", "message": str(err)}


def list_modes() -> list[dict[str, Any]]:
    source = load_shader_source()
    modes = []
    for mode in range(MODE_COUNT):
        spec = build_shape_spec(mode, source)
        modes.append({"mode": mode, "name": spec["name_ja"], "silhouette": spec["silhouette_ja"],
                      "dimensions": spec["dimensions"], "limbs": spec["limbs"]["control"]})
    return modes


def list_characters(work: str | None = None) -> list[dict[str, Any]]:
    work_key = dataset.normalize_work_key(work)
    characters = []
    for record in dataset.get_characters():
        if work_key and record.get("work_key") != work_key:
            continue
        entry = {"work": record.get("work_key"), "badge": dataset.full_badge(record),
                 "id": dataset.identity_label(record), "name": dataset.display_name(record)}
        if forms := [form for form in dataset.FORMS if form in ((record.get("ai_hints") or {}).get("forms") or {})]:
            entry["forms"] = forms                         # 選べる形態（form に渡す）
        if states := dataset.state_names(record):          # 名前で選べる状態（state に渡す）
            entry["states"] = states
        if '"Costume"' in json.dumps((record.get("data") or {}).get("AppearanceDetail") or []):
            costumes = dataset.costume_names(record)       # 名前で選べる衣装（costume に渡す）。通常衣装だけなら出さない
            if costumes not in ([], ["usual"]):
                entry["costumes"] = costumes
        characters.append(entry)
    return characters
