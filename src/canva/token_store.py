"""canva/token_store.py — Canva のトークンを Secret Manager から読み書きする。

Cloud Run の環境変数のシークレットはインスタンスの起動時に読まれるので、起動したあとで Secret Manager の
トークンが更新されても、環境変数は古いまま残る。Canva のリフレッシュトークンは 1 回しか使えず、
更新のたびに新しい値が返るため、古い値で更新すると鎖が切れる。

トークンは GeneratorsAI の GitHub Actions の定期ワークフロー（refresh-canva-token.yml）が Secret Manager で
更新する（連携は GeneratorsAI と共有。このリポジトリは更新しない）。Cloud Run の中では、使うたびに Secret Manager の最新版を読む（短い時間だけ覚えておく）。
手元（Cloud Run の外）では従来どおり環境変数（.env）を使う。
"""

from __future__ import annotations

import os
import time
from typing import Any, Callable

ACCESS = "CANVA_ACCESS_TOKEN"
REFRESH = "CANVA_REFRESH_TOKEN"
#: Secret Manager から読んだ値を覚えておく秒数。アクセストークンは約 4 時間、定期更新は 3 時間おき
CACHE_SECONDS = 300

_cache: dict[str, tuple[float, str]] = {}


def on_cloud_run() -> bool:
    """Cloud Run の中なら True（Cloud Run が K_SERVICE を設定する）。CANVA_TOKEN_SOURCE=env なら常に False。"""
    return bool(os.environ.get("K_SERVICE")) and os.environ.get("CANVA_TOKEN_SOURCE", "").lower() != "env"


def project_id() -> str:
    """GCP のプロジェクト ID。Cloud Run は GOOGLE_CLOUD_PROJECT を設定しないので、資格情報から引く。"""
    project = (os.environ.get("GOOGLE_CLOUD_PROJECT") or "").strip()
    if project:
        return project
    import google.auth  # type: ignore

    return google.auth.default()[1] or ""


def _client() -> Any:
    from google.cloud import secretmanager  # type: ignore

    return secretmanager.SecretManagerServiceClient()


def secret(name: str, *, fresh: bool = False, client_factory: Callable[[], Any] = _client,
           clock: Callable[[], float] = time.monotonic) -> str:
    """``name`` の値。Cloud Run の中では Secret Manager の最新版、外では環境変数。

    Secret Manager から読めなければ環境変数に戻る（読めなかった理由は表示する）。``fresh`` は覚えた値を使わない。
    """
    fallback = (os.environ.get(name) or "").strip()
    if not on_cloud_run():
        return fallback
    cached = _cache.get(name)
    if cached and not fresh and clock() - cached[0] < CACHE_SECONDS:
        return cached[1]
    try:
        project = project_id()
        response = client_factory().access_secret_version(
            request={"name": f"projects/{project}/secrets/{name}/versions/latest"})
        value = response.payload.data.decode("utf-8").strip()
    except Exception as err:  # noqa: BLE001 — 権限・ネットワーク・シークレットの有無など
        print(f"[WARN] Secret Manager から {name} を読めませんでした（{type(err).__name__}）。環境変数を使います。")
        return fallback
    if value:
        _cache[name] = (clock(), value)
        os.environ[name] = value
    return value or fallback


def access_token(**kwargs: Any) -> str:
    """Canva のアクセストークン。"""
    return secret(ACCESS, **kwargs)


def store(values: dict[str, str], *, client_factory: Callable[[], Any] = _client) -> str:
    """新しいトークンを Secret Manager に足し、1 つ前の版を消す。足せなかったときは理由を返す（足せたら空文字）。

    更新用トークンを先に保存する（こちらを失うと、ブラウザでの取り直しが必要になる）。
    """
    try:
        project = project_id()
        if not project:
            return "GCP のプロジェクトが分かりません"
        client = client_factory()
        for name in sorted(values, key=lambda name: name != REFRESH):
            version = client.add_secret_version(request={
                "parent": f"projects/{project}/secrets/{name}",
                "payload": {"data": values[name].encode("utf-8")}})
            _destroy_previous_version(client, version.name)
            _cache.pop(name, None)
    except Exception as err:  # noqa: BLE001
        return type(err).__name__
    return ""


def _destroy_previous_version(client: Any, new_version: str) -> None:
    """1 つ前の版を消す。入れ替わる前のトークンはもう使えず、版は残っているだけで課金されるため。"""
    secret_name, _, number = new_version.rpartition("/versions/")
    if number.isdigit() and int(number) > 1:
        try:
            client.destroy_secret_version(request={"name": f"{secret_name}/versions/{int(number) - 1}"})
        except Exception:  # noqa: BLE001 — 消す権限が無くても、新しい版の保存はできている
            pass
