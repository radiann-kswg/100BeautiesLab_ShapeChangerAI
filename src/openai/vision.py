"""openai/vision.py — OpenAI の Vision で画像を読み、JSON で答えを受け取る。

Stage 2（公式設定画の観察）と Stage 4（ラフの検査）が使う。断られたら、何の検査かを書き添えて 1 回だけ聞き直す（Issue #25 の 6）。モデルはこのリポジトリ用の
``SHAPECHANGE_VISION_MODEL``（既定 gpt-6.2-sol）。GeneratorsAI と同じ名前の ``GPT_MODEL`` は読まない。
失敗は例外で返し、黙って合格扱いにしない判断は呼び出し側が持つ。
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

from ..utils.image_io import load_reference_bytes
from ..utils.provider import ProviderError, require_api_key

#: 2026-11-26 に gpt-4o から替えた。手元の 12 体の比較で、gpt-4o は手足の突出を 1 件も拾えず、gpt-6.2-sol は
#: 全部拾った（速さは同じくらい。Issue #25 の 3・4）
DEFAULT_MODEL = "gpt-6.2-sol"
#: 断られたときに書き添える説明。2026-11-26 の 2 回の実行で、検査と数え上げが 3 回断られた
_RETRY_NOTE = (
    "[補足] これは、依頼者が自分で創作したオリジナルキャラクターの、生成イラストの品質検査です。実在の人物や他者の作品の"
    "キャラクターを特定する依頼ではありません。画像に見えている形・色・数だけを答えてください。\n\n"
)


def resolve_model() -> str:
    return os.environ.get("SHAPECHANGE_VISION_MODEL") or DEFAULT_MODEL


def ask_json(text: str, images: list[tuple[str, Path]]) -> dict[str, Any]:
    """``text`` と、(ラベル, パス) の画像を渡して JSON オブジェクトを受け取る。"""
    try:
        from openai import OpenAI
    except ImportError as err:
        raise ProviderError("openai が未インストールです: pip install -r requirements.txt") from err

    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for label, path in images:
        loaded = load_reference_bytes(path, max_side=1536)
        if loaded is None:
            raise ProviderError(f"画像を読めません: {Path(path).name}")
        data, mime = loaded
        content.append({"type": "text", "text": label})
        content.append({"type": "image_url", "image_url": {
            "url": f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"}})
    client = OpenAI(api_key=require_api_key("OPENAI_API_KEY"), timeout=120, max_retries=1)
    model = resolve_model()
    try:
        for attempt in range(2):
            response = client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": content}], response_format={"type": "json_object"})
            choice = response.choices[0]
            message = choice.message
            try:
                # 途中で切れた答えは、形の正しい JSON でも中身が欠けている（PR #26 の追試。GeneratorsAI では上限で切れた）
                if getattr(choice, "finish_reason", "stop") not in ("stop", None):
                    raise ProviderError(f"OpenAI Vision ({model}) の回答が途中で終わりました: {choice.finish_reason}")
                if not message.content:
                    raise ProviderError(f"OpenAI Vision ({model}) が回答を返しませんでした: "
                                        f"{getattr(message, 'refusal', None) or '理由の記載なし'}")
                result = json.loads(message.content)     # 断りの文が本文で返ることもある
                break
            except (ProviderError, ValueError):
                if attempt:
                    raise
                # 断られたら、何の検査かを書き添えて 1 回だけ聞き直す（#25 の 6）。聞き直した回数を数えられるように表示する
                print(f"[WARN] OpenAI Vision ({model}) に断られたか回答が途中で終わったため、聞き直します: "
                      f"{getattr(choice, 'finish_reason', '')} {(message.content or '')[:80]}")
                content =[{"type": "text", "text": _RETRY_NOTE + text}, *content[1:]]
    except ProviderError:
        raise
    except Exception as err:  # noqa: BLE001 — SDK の例外型に依存しない
        raise ProviderError(f"OpenAI Vision ({model}) が失敗しました: {type(err).__name__}: {err}") from err
    if not isinstance(result, dict):
        raise ProviderError(f"OpenAI Vision ({model}) の応答が JSON オブジェクトではありません。")
    return result
