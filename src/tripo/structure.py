"""tripo/structure.py — 完成画像を Tripo で 3D にして、手足が形の外へ出ていないかを確かめる（#25）。

平面の絵では、球に描き込まれた手足と、球の外へ立体として出た手足を見分けにくい。Tripo で 3D にすると、
外へ出た手足が形として現れる（2026-11-26、57 の真球のラフ・完成画像の 2 件で確認）。
キャラクターの全身を 3D にする必要はなく、生成した絵だけを送る。結果は記録するだけで、やり直しには使わない。
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from ..pipeline.design_reference import Vision
from ..utils.provider import ProviderError

# テクスチャなしの v2.5 が安く速い（1 件 20 クレジット前後、75〜100 秒）。形を見るだけなので色は要らない
MODEL = "v2.5-20250123"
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
            task_id = await client.image_to_model(str(image), model_version=MODEL, texture=False, pbr=False,
                                                  orientation="align_image")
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


def check(image: Path, *, spec: dict[str, Any], out_dir: Path, vision: Vision,
          build: Build3D | None = None) -> dict[str, Any]:
    """完成画像 1 枚の構造を確かめる。失敗しても例外にせず、``skipped`` として返す。"""
    limbs = {limb: choice for limb, choice in (spec.get("limbs") or {}).items()
             if limb in _LIMB_NAMES and choice in _EXPECT}
    if not limbs:
        return {"skipped": True, "error": "収納・非表示の手足が無いので確かめません。"}
    try:
        made = (build or build_3d)(image, out_dir)
    except Exception as err:  # noqa: BLE001 — 構造の確認で完成画像を失わない
        return {"skipped": True, "error": f"Tripo で 3D にできませんでした: {err}"}
    if not made.get("preview"):
        return {"skipped": True, "task_id": made.get("task_id"), "error": "Tripo がプレビュー画像を返しませんでした。"}
    try:
        answer = vision(_prompt(spec, limbs), [("1 枚目: イラスト", image), ("2 枚目: 3D", made["preview"])])
    except ProviderError as err:
        return {"skipped": True, "task_id": made["task_id"], "preview": made["preview"].name, "error": str(err)}
    outside = [str(item) for item in answer.get("outside") or [] if str(item).strip()]
    return {"skipped": False, "task_id": made["task_id"], "preview": made["preview"].name,
            "outside": outside, "unclear": bool(answer.get("unclear"))}
