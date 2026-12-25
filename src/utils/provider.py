"""utils/provider.py — 生成プロバイダ共通の型。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .image_io import load_reference_bytes

DEFAULT_REFERENCE_MAX_SIDE = 1536


def reference_max_side() -> int:
    """生成 API へ送る参照画像の長辺の上限。``SHAPECHANGE_REF_MAX_SIDE`` で変える（画像入力トークンの節約。#88）。"""
    try:
        value = int(os.environ.get("SHAPECHANGE_REF_MAX_SIDE") or DEFAULT_REFERENCE_MAX_SIDE)
    except ValueError:
        return DEFAULT_REFERENCE_MAX_SIDE
    return max(512, min(value, 4096))


class ProviderError(RuntimeError):
    """生成 API を呼べなかった、または画像が返らなかった。"""


@dataclass(frozen=True)
class GenerationResult:
    files: list[Path]
    model: str
    api_mode: str


def load_references(
    references: list[dict[str, Any]], *, require_all: bool = False
) -> list[tuple[dict[str, Any], bytes, str]]:
    """参照画像を読む。採番済みの生成指示に使う場合は、1枚でも読めなければ中止する。"""
    loaded: list[tuple[dict[str, Any], bytes, str]] = []
    max_side = reference_max_side()
    for ref in references:
        result = load_reference_bytes(ref["path"], max_side=max_side)
        if result is None:
            if ref.get("required"):
                raise ProviderError(f"部分修正の起点画像を読めません: {ref['rel']}")
            if require_all:
                raise ProviderError(f"添付する参照画像を読めません: {ref['rel']}")
            print(f"[WARN] 参照画像を読めないため添付しません: {ref['rel']}")
            continue
        loaded.append((ref, result[0], result[1]))
    return loaded


def require_api_key(name: str) -> str:
    key = os.environ.get(name)
    if not key:
        raise ProviderError(
            f"{name} が設定されていません。リポジトリ直下の .env を確認してください"
            "（python-dotenv が未インストールだと .env は読み込まれません: pip install -r requirements.txt）。"
        )
    return key
