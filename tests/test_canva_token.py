"""Canva 連携のトークン取得・更新（src/tools/refresh_canva_token.py）の回帰テスト。Canva と GCP は呼ばない。

    python tests/test_canva_token.py
    python -m pytest tests/
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import urllib.error
import urllib.parse
from pathlib import Path
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.mcp_server import tools  # noqa: E402
from src.tools import refresh_canva_token as canva_token  # noqa: E402
from src.utils.provider import ProviderError  # noqa: E402

_KEYS = (*canva_token.SECRET_NAMES, "GOOGLE_CLOUD_PROJECT")
_CLIENT = {"CANVA_CLIENT_ID": "client-id", "CANVA_CLIENT_SECRET": "client-secret"}
_TOKENS = {"CANVA_ACCESS_TOKEN": "new-access", "CANVA_REFRESH_TOKEN": "new-refresh"}


@contextlib.contextmanager
def _env(**values):
    """テスト中だけ Canva 連携の環境変数を差し替える。"""
    saved = {key: os.environ.pop(key, None) for key in _KEYS}
    os.environ.update(values)
    try:
        yield
    finally:
        for key in _KEYS:
            os.environ.pop(key, None)
        os.environ.update({key: value for key, value in saved.items() if value is not None})


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _canva(calls: list, payload: dict | None = None, status: int = 200):
    """トークンのエンドポイントの偽物。受け取ったリクエストを calls に残す。"""
    body = json.dumps(payload or {"access_token": "new-access", "refresh_token": "new-refresh",
                                  "expires_in": 14400}).encode("utf-8")

    def urlopen(request, timeout=None):
        calls.append(request)
        if status != 200:
            raise urllib.error.HTTPError(request.full_url, status, "error", {}, io.BytesIO(body))
        return _Response(body)

    return patch.object(canva_token.urllib.request, "urlopen", urlopen)


def _fails(call, *args, error=canva_token.CanvaTokenError) -> str:
    try:
        call(*args)
    except error as err:
        return str(err)
    raise AssertionError(f"{call.__name__}{args} が失敗しませんでした")


def test_reload_never_calls_canva_and_rereads_secret_manager_on_cloud_run():
    # 連携は GeneratorsAI と共有。リフレッシュトークンを使うのは GeneratorsAI のワークフローだけ
    calls: list = []
    with _env(**_CLIENT, CANVA_REFRESH_TOKEN="shared-refresh"), _canva(calls), \
            patch.object(canva_token.token_store, "on_cloud_run", return_value=True), \
            patch.object(canva_token.token_store, "secret", return_value="latest-access") as secret:
        result = canva_token.reload_token()
    assert not calls and result["status"] == "ok" and "latest-access" not in json.dumps(result)
    assert "Refresh Canva token" in result["message"]
    secret.assert_called_once_with("CANVA_ACCESS_TOKEN", fresh=True, strict=True)
    with _env(), patch.object(canva_token.token_store, "on_cloud_run", return_value=True), \
            patch.object(canva_token.token_store, "secret", return_value=""):
        assert "読めませんでした" in _fails(canva_token.reload_token)


def test_mcp_tool_never_refreshes_outside_cloud_run():
    # ローカルの MCP サーバーでも、共有のリフレッシュトークンを使わない（使うと GeneratorsAI の鎖が切れる）
    calls: list = []
    with _env(**_CLIENT, CANVA_REFRESH_TOKEN="shared-refresh"), _canva(calls), \
            patch.object(canva_token.token_store, "on_cloud_run", return_value=False):
        result = tools.refresh_canva_token()
        assert os.environ["CANVA_REFRESH_TOKEN"] == "shared-refresh"
    assert not calls and result["status"] == "error" and "Refresh Canva token" in result["message"]


def test_cli_has_no_refresh_token_mode():
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            canva_token.main(["--use-refresh-token"])
        except SystemExit as exit_:
            assert exit_.code == 2
        else:
            raise AssertionError("--use-refresh-token が受け付けられました")


def test_authorization_request_and_the_checks_on_the_redirect():
    url = urllib.parse.urlparse(canva_token.authorization_url("client-id", "challenge", "state-1"))
    assert url._replace(query="").geturl() == "https://www.canva.com/api/oauth/authorize"
    assert dict(urllib.parse.parse_qsl(url.query)) == {
        "code_challenge": "challenge", "code_challenge_method": "S256", "response_type": "code",
        "client_id": "client-id", "redirect_uri": "http://127.0.0.1:3001/oauth/redirect", "state": "state-1",
        "scope": "asset:read asset:write design:content:read design:content:write design:meta:read"}
    assert canva_token._authorization_code({"code": "abc", "state": "state-1"}, "state-1") == "abc"
    for params in ({"code": "abc", "state": "other"}, {"state": "state-1"},
                   {"error": "access_denied", "state": "state-1"}):
        _fails(canva_token._authorization_code, params, "state-1")


def test_env_file_update_touches_only_the_given_keys():
    with tempfile.TemporaryDirectory() as tmp:
        env_file = Path(tmp) / ".env"
        env_file.write_bytes("GEMINI_API_KEY=keep\r\n# CANVA_ACCESS_TOKEN=説明\r\n"
                             "CANVA_ACCESS_TOKEN=old\r\n".encode("utf-8"))
        canva_token.update_env_file(env_file, {"CANVA_ACCESS_TOKEN": "a=b",
                                               "CANVA_REFRESH_TOKEN": "r"})
        assert env_file.read_bytes().decode("utf-8") == (
            "GEMINI_API_KEY=keep\r\n# CANVA_ACCESS_TOKEN=説明\r\n"
            "CANVA_ACCESS_TOKEN=a=b\r\nCANVA_REFRESH_TOKEN=r\r\n")


def test_push_secrets_creates_missing_secrets_and_passes_values_on_stdin():
    commands: list = []

    def run(command, **kwargs):
        commands.append((command[1:], kwargs.get("input")))
        missing = command[2] == "describe" and command[3] != "CANVA_CLIENT_ID"
        return types.SimpleNamespace(returncode=1 if missing else 0)

    values = {**_CLIENT, "CANVA_ACCESS_TOKEN": "access", "CANVA_REFRESH_TOKEN": "refresh"}
    with patch.object(canva_token.shutil, "which", return_value="gcloud"):
        with _env(**values):
            canva_token.push_secrets("my-project", run=run)
        writes = [(command, data) for command, data in commands if command[1] != "describe"]
        with _env(**_CLIENT):                                   # トークンが無ければ、何も登録しない
            assert "が設定されていません" in _fails(canva_token.push_secrets, "my-project", run)
    assert (["secrets", "versions", "add", "CANVA_CLIENT_ID", "--data-file=-", "--project=my-project"],
            b"client-id") in writes
    assert (["secrets", "create", "CANVA_REFRESH_TOKEN", "--replication-policy=automatic",
             "--data-file=-", "--project=my-project"], b"refresh") in writes
    assert len(writes) == 4 == len(commands) - 4
    assert not any(part in values.values() for command, _ in commands for part in command)     # 値は引数に出ない


def test_expired_access_token_points_to_the_refresh_tool():
    from src.canva import generate as canva

    def urlopen(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"{}"))

    with tempfile.TemporaryDirectory() as tmp, _env(CANVA_ACCESS_TOKEN="expired"), \
            patch.object(canva.urllib.request, "urlopen", urlopen):
        image = Path(tmp) / "final.png"
        image.write_bytes(b"image")
        message = _fails(canva.export_via_canva, image, Path(tmp) / "canva", "title", error=ProviderError)
    assert "shapechange_refresh_canva_token" in message and "Refresh Canva token" in message


def test_deploy_passes_the_canva_secrets_only_when_all_four_exist():
    spec = importlib.util.spec_from_file_location("deploy_cloud_run", _ROOT / "deploy" / "deploy_cloud_run.py")
    deploy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(deploy)
    assert sorted(deploy.CANVA_SECRETS) == sorted(canva_token.SECRET_NAMES)        # 2 か所の名前がずれない
    with contextlib.redirect_stdout(io.StringIO()):
        with patch.object(deploy, "gcloud", return_value="GEMINI_API_KEY\n" + "\n".join(deploy.CANVA_SECRETS)):
            assert deploy.canva_secrets() == deploy.CANVA_SECRETS
        with patch.object(deploy, "gcloud", return_value="GEMINI_API_KEY\nCANVA_ACCESS_TOKEN"):
            assert deploy.canva_secrets() == []


if __name__ == "__main__":
    from _runner import run_module_tests

    run_module_tests(globals())
