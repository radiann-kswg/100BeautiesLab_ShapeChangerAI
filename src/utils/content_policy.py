"""utils/content_policy.py — 原著作者のガイドラインの禁止事項（内容面の制限）を、作品ごとに引く。

入力は ``_creations-ai/ai-dataset/policy.json`` の ``content_policy``（CreationsAI が上流の
``ai_content_policy.json`` から出力する）。禁止・要許可の線引きは上流のものをそのまま使い、ここでは持たない。
上流に宣言が無い版では ``None`` を返し、制限なしとして扱う（``ai_training`` の判定は別で、ここは変えない）。

- ``prohibited``: その作品で禁止。依頼者の許可でも外さない。
- ``permit_required``: 原著作者の許可が要る。依頼者が ``--permit`` で許可を明示した項目だけ外す。
- ``see_notes``: 段階の記載が無く、注釈で条件が決まる。判断できないので要許可と同じに扱う。
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from .dataset import creations_ai_root

Ask = Callable[[str, list], dict[str, Any]]
#: 一覧の「変形」などを、依頼した形状変化そのものの禁止と読ませない断り（形状変化の可否は生成前の判定で見る）。
_SHAPE_CHANGE_NOTE = "依頼した形状変化・物品化そのものは、この一覧に当たらない（生成前に確認済み）。"
_RESTRICTED = ("prohibited", "permit_required", "see_notes")


def load() -> dict[str, Any] | None:
    path = creations_ai_root() / "ai-dataset" / "policy.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8")).get("content_policy")


def _label(item: dict[str, Any]) -> str:
    return f"{item['label_ja']}（{item['label_en']}）"


def for_work(work_key: str, permits: list[str], policy: dict[str, Any] | None) -> dict[str, Any] | None:
    """作品の制限を返す。``permits`` は依頼者が許可を明示した項目名（日本語か英語）。

    許可できない名前（禁止の項目、その作品に無い項目）は ValueError にする（黙って無視すると、許可したつもりの
    項目が制限のまま残り、逆に禁止の項目を許可したつもりになる）。
    """
    if not policy:
        return None
    work = (policy.get("by_work") or {}).get(work_key)
    if work is None:            # by_work に無い作品は、原ガイドラインの「その他」列に従う
        work = next((entry for entry in (policy.get("by_work") or {}).values()
                     if str(entry.get("group_ja", "")).startswith("その他")), {})
    wanted = {" ".join(name.split()) for name in permits if name.strip()}
    names = {name: kind for kind in _RESTRICTED for item in work.get(kind) or []
             for name in (item["label_ja"], item["label_en"])}
    for name in wanted:
        if names.get(name) == "prohibited":
            raise ValueError(f"「{name}」はこの作品で禁止の項目のため、許可で外せません。")
        if name not in names:
            choices = [_label(item) for kind in ("permit_required", "see_notes") for item in work.get(kind) or []]
            raise ValueError(f"--permit の「{name}」は、この作品の要許可の項目にありません。指定できる項目: "
                             + ("、".join(choices) or "なし"))
    permitted = [item for kind in ("permit_required", "see_notes") for item in work.get(kind) or []
                 if {item["label_ja"], item["label_en"]} & wanted]
    restricted = [{**item, "kind": kind} for kind in _RESTRICTED for item in work.get(kind) or []
                  if item not in permitted]
    refs = {ref for item in restricted for ref in _note_refs(item.get("raw"))}
    return {
        "work_key": work_key,
        "group_ja": work.get("group_ja"),
        "violations": [v["text_ja"] for v in policy.get("violations") or []],
        "restricted": restricted,
        "permitted": [_label(item) for item in permitted],
        "notes": [n for n in policy.get("notes") or [] if n.get("ref") in refs],
    }


def _note_refs(raw: Any) -> list[str]:
    return re.findall(r"※\d+'?", str(raw or ""))


def prompt_lines(restriction: dict[str, Any] | None) -> list[str]:
    """生成のプロンプトに足す行（制限が無ければ空）。注釈で条件が決まる項目も、描かない側に倒す。"""
    if not restriction:
        return []
    items = [_label(item) for item in restriction["restricted"]]
    return [f"- 原著作者のガイドラインで禁止の内容は描かない: {'；'.join(restriction['violations'])}"] + (
        [f"- この作品で描かない表現: {'、'.join(items)}。{_SHAPE_CHANGE_NOTE}"] if items else [])


def inspection_line(restriction: dict[str, Any] | None) -> str:
    """検査の指示に足す段落（violations に「禁止事項: 〜」で入れさせる）。"""
    if not restriction:
        return ""
    items = "、".join(_label(item) for item in restriction["restricted"]) or "なし"
    return ("[原著作者のガイドライン]\n- 描かない表現（" + items + "）や、作品の印象を著しく損なう描写があれば、"
            "violations に「禁止事項: 〜」として入れる。" + _SHAPE_CHANGE_NOTE)


def screen(requests: list[str], restrictions: list[dict[str, Any]], ask: Ask) -> list[dict[str, str]]:
    """依頼の内容が制限に当たるかを LLM に判定させ、当たった項目を返す（空なら問題なし）。"""
    blocks = []
    for restriction in restrictions:
        lines = [f"[{restriction['work_key']}（{restriction['group_ja']}）]"]
        lines += [f"- {item['kind']}: {_label(item)} — ガイドラインの表記「{item.get('raw') or '記載なし'}」"
                  for item in restriction["restricted"]]
        lines += [f"- 注釈 {n['ref']}: {n['text_ja']}" for n in restriction["notes"]]
        lines += [f"- 依頼者が許可を明示した項目（判定しない）: {'、'.join(restriction['permitted'])}"] if restriction["permitted"] else []
        blocks.append("\n".join(lines))
    text = (
        "形状変化イラストの生成依頼が、原著作者の二次創作ガイドラインに反しないかを判定してください。\n"
        "[全作品共通の違反行為]\n" + "\n".join(f"- {v}" for v in restrictions[0]["violations"]) + "\n\n"
        "[作品ごとの制限（prohibited: 禁止 / permit_required: 原著作者の許可が必要 / see_notes: 注釈で条件が決まる）]\n"
        + "\n\n".join(blocks) + "\n\n"
        "[依頼の内容]\n" + "\n".join(f"- {line}" for line in requests) + "\n\n"
        "[判定のしかた]\n"
        "- 依頼の内容が描かせようとしている表現だけを見る。形状変化・物品化（玩具や雑貨のようにコミカルで全年齢向けに描く）"
        "そのものは、項目「状態変化／形状変化」で判断する。\n"
        "- see_notes の項目は、注釈から許されると明らかに読めるときだけ問題にしない。\n"
        "- 当たる項目ごとに、item に項目名か違反行為の文、reason に依頼のどの部分が当たるかを日本語で短く書く。\n"
        '次の JSON だけを返してください（当たらなければ空配列）: {"hits": [{"item": "", "reason": ""}]}'
    )
    hits = ask(text, []).get("hits")
    if not isinstance(hits, list):
        raise ValueError("ガイドラインの判定の回答を読めませんでした。")
    return [{"item": str(hit.get("item", "")), "reason": str(hit.get("reason", ""))}
            for hit in hits if isinstance(hit, dict)]
