"""Canva のトークンを Secret Manager から読む（src/canva/token_store.py）の回帰テスト。GCP は呼ばない。

    python tests/test_canva_token_store.py
    python -m pytest tests/
"""
from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.canva import token_store  # noqa: E402

ACCESS = token_store.ACCESS
REFRESH = "CANVA_REFRESH_TOKEN"
_KEYS = (ACCESS, REFRESH, "K_SERVICE", "GOOGLE_CLOUD_PROJECT", "CANVA_TOKEN_SOURCE")


class FakeClient:
    def __init__(self, values=None, fail=False):
        self.values, self.fail = dict(values or {}), fail

    def access_secret_version(self, request):
        if self.fail:
            raise PermissionError("denied")
        name = request["name"].split("/secrets/")[1].split("/")[0]
        return SimpleNamespace(payload=SimpleNamespace(data=self.values[name].encode("utf-8")))



def _never():
    raise AssertionError("Secret Manager を読まない")


@contextlib.contextmanager
def _env(**values):
    """テスト中だけ環境変数を差し替え、覚えた値も消す。"""
    saved = {key: os.environ.pop(key, None) for key in _KEYS}
    os.environ.update({"GOOGLE_CLOUD_PROJECT": "proj", **values})
    token_store._cache.clear()
    try:
        yield
    finally:
        token_store._cache.clear()
        for key in _KEYS:
            os.environ.pop(key, None)
        os.environ.update({key: value for key, value in saved.items() if value is not None})


def test_outside_cloud_run_the_env_value_is_used():
    with _env(**{ACCESS: "from-env"}):
        assert token_store.access_token(client_factory=_never) == "from-env"


def test_on_cloud_run_the_latest_secret_wins_over_the_startup_env():
    # 環境変数はインスタンス起動時の値。定期更新のあとは Secret Manager の最新版が正しい
    client = FakeClient({ACCESS: "fresh"})
    with _env(K_SERVICE="shapechanger-mcp", **{ACCESS: "stale"}):
        assert token_store.access_token(client_factory=lambda: client) == "fresh"
    with _env(K_SERVICE="shapechanger-mcp", CANVA_TOKEN_SOURCE="env", **{ACCESS: "stale"}):
        assert token_store.access_token(client_factory=_never) == "stale"


def test_the_secret_is_cached_briefly_and_fresh_rereads():
    client = FakeClient({REFRESH: "one"})
    now = [0.0]

    def read(**kw):
        return token_store.secret(REFRESH, client_factory=lambda: client, clock=lambda: now[0], **kw)

    with _env(K_SERVICE="shapechanger-mcp"):
        assert read() == "one"
        client.values[REFRESH] = "two"
        assert read() == "one"
        assert read(fresh=True) == "two"
        client.values[REFRESH] = "three"
        now[0] = token_store.CACHE_SECONDS + 1
        assert read() == "three"


def test_an_unreadable_secret_falls_back_to_the_env():
    with _env(K_SERVICE="shapechanger-mcp", **{ACCESS: "from-env"}), patch("builtins.print"):
        assert token_store.access_token(client_factory=lambda: FakeClient(fail=True)) == "from-env"
        # 読み直しの確認（strict）では環境変数に戻らない。戻ると、失効した値で「読み直せた」と答えてしまう
        assert token_store.access_token(fresh=True, strict=True, client_factory=lambda: FakeClient(fail=True)) == ""


if __name__ == "__main__":
    from _runner import run_module_tests

    run_module_tests(globals())
