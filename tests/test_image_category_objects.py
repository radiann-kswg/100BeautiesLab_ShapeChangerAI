"""images.* の文字列種別が {path, ...} へ広がっても画像パスを読めることの回帰テスト (課金なし)。

2026-11-26 (CreationsDB#75): 上流は Images_Appearance を arts / design_alt 以外の種別
(new_year 等) へも投影し、対応表にある画像は文字列から {path, form, ..., characters} になる。
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.utils import dataset  # noqa: E402


def test_category_paths_accepts_strings_and_objects():
    entries = [
        "data/a.png",
        {"path": "data/b.png", "form": "corefolder", "characters": ["1"]},
        {"path": "data/c.png", "reference_only": True},
        {"form": "corefolder"},
        "",
        None,
    ]
    assert dataset._category_paths(entries) == ["data/a.png", "data/b.png"]


def test_category_paths_handles_missing_category():
    assert dataset._category_paths(None) == []


if __name__ == "__main__":
    from tests._runner import run_module_tests

    run_module_tests(globals())
