"""pytest なしでもテストを走らせる最小ランナー: ``python tests/test_xxx.py``。"""

from __future__ import annotations

import os
import sys
import traceback

# テストから本物の API を呼ばない。手元の .env の鍵は load_dotenv が読み込むが、既にある環境変数は上書きしないので、
# 先に空にしておく（2026-12-07 にローカルの実行で Tripo へ届いた）。鍵が要るテストは patch.dict で偽の値を入れる
OFFLINE_KEYS = ("TRIPO_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "CANVA_ACCESS_TOKEN", "CANVA_REFRESH_TOKEN",
                "CANVA_CLIENT_SECRET", "DRIVE_REFRESH_TOKEN", "DRIVE_CLIENT_SECRET")


def go_offline() -> None:
    for key in OFFLINE_KEYS:
        os.environ[key] = ""


def run_module_tests(namespace: dict) -> None:
    go_offline()
    tests = [(name, fn) for name, fn in namespace.items() if name.startswith("test_") and callable(fn)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception:  # noqa: BLE001
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
