"""tripo/structure.py — 完成画像を Tripo で 3D にして、手足が形の外へ出ていないかを確かめる（#25）。

平面の絵では、球に描き込まれた手足と、球の外へ立体として出た手足を見分けにくい。Tripo で 3D にすると、
外へ出た手足が形として現れる（2026-11-26、57 の真球のラフ・完成画像の 2 件で確認）。
キャラクターの全身を 3D にする必要はなく、生成した絵だけを送る。結果は記録するだけで、やり直しには使わない。
"""
from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from ..pipeline.design_reference import Vision
from ..utils.provider import ProviderError

# H3.1（#39）。旧 v2.5-20250123 は 2026-12-01 に廃止され、400 / 2015 で断られる。形を見るだけなのでテクスチャなし
# （公表料金は 1 回 $0.20、所要時間は未測定）。廃止済みの旧モデルや別モデルへの自動フォールバックはしない（再送・重複課金になる）
MODEL = "v3.1-20260211"
_LIMB_NAMES = {"arms": "腕", "legs": "脚"}
_EXPECT = {"fold": "胴体へ収納（形の面に袖・手や靴底が色として見えるだけ）", "hide": "描かない"}

Build3D = Callable[[Path, Path], dict[str, Any]]


def build_3d(image: Path, out_dir: Path) -> dict[str, Any]:
    """``image`` を Tripo で 3D にし、タスク ID とプレビュー画像（PNG）を返す。"""
    key = os.getenv("TRIPO_API_KEY", "").strip()
    if not key:
        raise ProviderError("TRIPO_API_KEY がありません。")
    try:
        from tripo3d import TaskStatus, TripoClient
    except ImportError as err:
        raise ProviderError("tripo3d が未インストールです: pip install -r requirements.txt") from err

    async def run() -> dict[str, Any]:
        async with TripoClient(api_key=key) as client:
            try:
                wallet = await client.get_balance()
            except Exception as err:
                raise ProviderError(f"Tripo の残高を確認できません ({type(err).__name__})") from err
            if wallet.balance < 20:
                raise ProviderError("Tripo の利用可能残高が3D検査1回に必要な20クレジット未満です。")
            # H 系ではテクスチャなしの align_image が効かないので向きは指定しない。正面が原画と合う前提は置かない
            task_id = await client.image_to_model(str(image), model_version=MODEL, texture=False, pbr=False)
            task = await client.wait_for_task(task_id, polling_interval=5, timeout=600)
            if task.status != TaskStatus.SUCCESS:
                raise ProviderError(f"Tripo のタスク {task_id} が {task.status} で終わりました: {task.error_msg}")
            preview = await client.download_rendered_image(task, str(out_dir))
            return {"task_id": task_id, "preview": Path(preview) if preview else None}

    out_dir.mkdir(parents=True, exist_ok=True)
    # パイプラインはコネクタのワーカースレッドか CLI で動き、どちらにも走っているイベントループは無い
    made = asyncio.run(run())
    if made["preview"]:     # Tripo のプレビューは WebP。検査役へ渡しやすい PNG にそろえる
        png = out_dir / f"{image.stem}_tripo.png"
        Image.open(made["preview"]).convert("RGB").save(png)
        made["preview"].unlink()
        made["preview"] = png
    return made


def _prompt(spec: dict[str, Any], limbs: dict[str, str]) -> str:
    expected = "、".join(f"{_LIMB_NAMES[limb]}は{_EXPECT[choice]}" for limb, choice in limbs.items())
    return (
        f"1 枚目は、依頼者のオリジナルキャラクターを「{spec.get('name_ja', '')}」の形に変えたイラスト。"
        "2 枚目は、そのイラストを 3D モデルにして描画したもの（色は無い）。"
        f"指定は、{expected}。耳・尾・髪は形の外へ出てよい。\n"
        "2 枚目の立体の形を見て、指定に反して形の外へ立体として出ている腕・手・脚・足（靴）を答えて。"
        "面に描かれただけの袖・手・靴底は、出ているものに数えない。1 枚目で見えない部分を想像で補わない。\n"
        'JSON で答える: {"outside": ["出ている部位と位置の短い文", ...], "unclear": true/false}。'
        "出ているものが無ければ outside は空。3D が崩れていて判断できなければ unclear を true にする。"
    )


def _limbs(spec: dict[str, Any]) -> dict[str, str]:
    return {limb: choice for limb, choice in (spec.get("limbs") or {}).items()
            if limb in _LIMB_NAMES and choice in _EXPECT}


def _reason(err: Exception) -> str:
    """例外の文面には署名付き URL が混じりうるので、記録に残す前に伏せる。"""
    return re.sub(r"https?://\S+", "<URL>", str(err)) or type(err).__name__


def _preview(image: Path, out_dir: Path, build: Build3D | None) -> dict[str, Any]:
    try:
        made = (build or build_3d)(image, out_dir)
    except Exception as err:  # noqa: BLE001 — 構造の確認で完成画像を失わない。廃止・タイムアウトも未確認として記録する
        return {"skipped": True, "error": f"Tripo で 3D にできませんでした: {_reason(err)}"}
    if not made.get("preview"):
        return {"skipped": True, "task_id": made.get("task_id"), "error": "Tripo がプレビュー画像を返しませんでした。"}
    return {"task_id": made["task_id"], "preview": made["preview"]}


def _inspect(prompt: str, images: list[tuple[str, Path]], vision: Vision) -> dict[str, Any]:
    try:
        answer = vision(prompt, images)
    except ProviderError as err:
        return {"skipped": True, "error": str(err)}
    if (not isinstance(answer, dict) or not isinstance(answer.get("unclear"), bool)
            or not isinstance(answer.get("outside"), list)
            or not all(isinstance(x, str) and x.strip() for x in answer["outside"])):
        return {"skipped": True, "error": "部位または判定可否が検査回答にありません。"}
    return {"skipped": False, "outside": answer["outside"], "unclear": answer["unclear"]}


def check(image: Path, *, spec: dict[str, Any], out_dir: Path, vision: Vision,
          build: Build3D | None = None) -> dict[str, Any]:
    limbs = _limbs(spec)
    if not limbs:
        return {"skipped": True, "error": "収納・非表示の手足が無いので確かめません。"}
    made = _preview(image, out_dir, build)
    if made.get("skipped"):
        return made
    preview = made["preview"]
    found = _inspect(_prompt(spec, limbs), [("1 枚目: イラスト", image), ("2 枚目: 3D", preview)], vision)
    return {"task_id": made["task_id"], "preview": preview.name, **found}


def check_joint(image: Path, members: list[tuple[str, dict[str, Any], Path]], out_dir: Path,
                vision: Vision, build: Build3D | None = None) -> dict[str, Any]:
    """合同清書を一度だけ3D化し、清書に採用した各ラフを手掛かりに対象を区別する。"""
    reports = {}
    targets = []
    for index, (name, spec, rough) in enumerate(members, 1):
        key = f"{index}: {name}"
        limbs = _limbs(spec)
        if limbs:
            targets.append((key, spec, limbs, rough))
        else:
            reports[key] = {"skipped": True, "error": "収納・非表示の手足が無いので対象外です。"}
    if not targets:
        return {"skipped": True, "error": "検査対象の手足がありません。", "members": reports}
    made = _preview(image, out_dir, build)
    if made.get("skipped"):
        for key, _, _, _ in targets:
            reports[key] = {"skipped": True, "error": made["error"]}
        return {**made, "members": reports}
    preview = made["preview"]
    outside = []
    unclear = False
    for key, spec, limbs, rough in targets:
        prompt = (_prompt(spec, limbs) + "\n1 枚目は合同清書。3 枚目は対象1体の採用ラフ。"
                  "3 枚目を手掛かりに原画と3Dの同じ1体を対応付け、その体の手足だけを判定する。"
                  "別の体と融合・欠落・遮蔽して区別できない、または帰属が不明なら unclear=true。"
                  "無着色の3Dから番号や配色を推定しない。")
        found = _inspect(prompt, [("1 枚目: 合同清書", image), ("2 枚目: 3D", preview),
                                  ("3 枚目: 対象1体のラフ", rough)], vision)
        reports[key] = found
        outside.extend(f"{key}: {issue}" for issue in found.get("outside", []))
        unclear = unclear or found["skipped"] or found["unclear"]
    if all(report["skipped"] for report in reports.values()):
        return {"skipped": True, "task_id": made["task_id"], "preview": preview.name, "members": reports,
                "error": "対象を1体も検査できませんでした。"}
    return {"skipped": False, "task_id": made["task_id"], "preview": preview.name,
            "members": reports, "outside": outside, "unclear": unclear}
