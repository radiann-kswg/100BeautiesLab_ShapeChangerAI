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
from typing import Any, Callable, Iterable

from .dataset import creations_ai_root

Ask = Callable[[str, list], dict[str, Any]]
#: 一覧の「変形」などを、依頼した形状変化そのものの禁止と読ませない断り（形状変化の可否は生成前の判定で見る）。
_SHAPE_CHANGE_NOTE = "依頼した形状変化・物品化そのものは、この一覧に当たらない（生成前に確認済み）。"
_RESTRICTED = ("prohibited", "permit_required", "see_notes")
_IDEOLOGY_LABEL = "思想／政治／宗教への関与"


def load() -> dict[str, Any] | None:
    path = creations_ai_root() / "ai-dataset" / "policy.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8")).get("content_policy")


def _label(item: dict[str, Any]) -> str:
    return f"{item['label_ja']}（{item['label_en']}）"


def _work(work_key: str, policy: dict[str, Any]) -> dict[str, Any]:
    work = (policy.get("by_work") or {}).get(work_key)
    if work is None:            # by_work に無い作品は、原ガイドラインの「その他」列に従う
        work = next((entry for entry in (policy.get("by_work") or {}).values()
                     if str(entry.get("group_ja", "")).startswith("その他")), {})
    return work


def _wanted(permits: list[str]) -> set[str]:
    return {" ".join(name.split()) for name in permits if name.strip()}


def check_permits(permits: list[str], work_keys: list[str], policy: dict[str, Any] | None) -> None:
    """``permits`` の名前が、描く作品のどれかで外せる項目（要許可・注釈で条件が決まる）かを確かめる。

    どの作品でも外せない名前（禁止だけの項目、どこにも無い項目）は ValueError にする（黙って無視すると、許可した
    つもりの項目が制限のまま残り、逆に禁止の項目を許可したつもりになる）。作品をまたぐ合同では、許可はその項目が
    要許可の作品にだけ効き、ほかの作品の禁止は残る（:func:`for_work`）。
    """
    if not policy:
        return
    works = [_work(key, policy) for key in work_keys]
    for name in _wanted(permits):
        kinds = {kind for work in works for kind in _RESTRICTED for item in work.get(kind) or []
                 if name in (item["label_ja"], item["label_en"])}
        if kinds - {"prohibited"}:
            continue
        if kinds:
            raise ValueError(f"「{name}」は描く作品で禁止の項目のため、許可で外せません。")
        choices = sorted({_label(item) for work in works for kind in ("permit_required", "see_notes")
                          for item in work.get(kind) or []})
        raise ValueError(f"--permit の「{name}」は、描く作品の要許可の項目にありません。指定できる項目: "
                         + ("、".join(choices) or "なし"))


def for_work(work_key: str, permits: list[str], policy: dict[str, Any] | None) -> dict[str, Any] | None:
    """作品の制限を返す。``permits`` は依頼者が許可を明示した項目名（日本語か英語。先に :func:`check_permits`）。

    許可は、その作品で要許可か注釈で条件が決まる項目にだけ効く。禁止の項目は外さない。
    """
    if not policy:
        return None
    work = _work(work_key, policy)
    wanted = _wanted(permits)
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


def _ideology_scope(items: Iterable[dict[str, Any]]) -> str:
    """制限の段階を保ったまま、原著作者が示した項目の適用範囲を伝える。"""
    if any(item["label_ja"] == _IDEOLOGY_LABEL for item in items):
        return (
            f"- 「{_IDEOLOGY_LABEL}」は、特定の思想・政治的立場・宗教の宣伝、勧誘、"
            "支持や信仰の強制など、具体的な過剰な関与の描写に適用する。"
            "趣味や娯楽としてのタロット占いは通常の創作場面として扱う。"
            "タロットを使う場面でも、入信の勧誘などの描写があれば、その描写を判定する。"
        )
    return ""


def prompt_lines(restriction: dict[str, Any] | None, subject: str = "") -> list[str]:
    """生成のプロンプトに足す行（制限が無ければ空）。注釈で条件が決まる項目も、描かない側に倒す。

    ``subject`` は合同で、作品ごとの制限をどのキャラクターに当てるかを示す名前（作品をまたぐ合同で、ある作品の
    制限がほかの子まで縛ったり、許可した項目が別の作品の禁止で打ち消されたりしないように）。共通の違反行為の行は同じ。
    """
    if not restriction:
        return []
    restricted = restriction["restricted"]
    items = [_label(item) for item in restricted]
    scope = f"{subject}（{restriction['group_ja']}）について" if subject else "この作品で"
    lines = [f"- 原著作者のガイドラインで禁止の内容は描かない: {'；'.join(restriction['violations'])}"]
    if items:
        lines.append(f"- {scope}描かない表現: {'、'.join(items)}。{_SHAPE_CHANGE_NOTE}")
    if ideology_scope := _ideology_scope(restricted):
        lines.append(ideology_scope)
    return lines


def inspection_line(restriction: dict[str, Any] | None) -> str:
    """検査の指示に足す段落（violations に「禁止事項: 〜」で入れさせる）。"""
    if not restriction:
        return ""
    restricted = restriction["restricted"]
    items = "、".join(_label(item) for item in restricted) or "なし"
    ideology_scope = _ideology_scope(restricted)
    return ("[原著作者のガイドライン]\n- 全作品共通の違反行為（" + "；".join(restriction["violations"]) + "）か、"
            "この作品で描かない表現（" + items + "）に当たる描写があれば、violations に「禁止事項: 〜」として入れる。"
            + _SHAPE_CHANGE_NOTE
            + (f"\n{ideology_scope}" if ideology_scope else ""))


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
    ideology_scope = _ideology_scope(item for restriction in restrictions for item in restriction["restricted"])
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
        + (f"{ideology_scope}\n" if ideology_scope else "")
        + "- 当たる項目ごとに、item に項目名か違反行為の文、reason に依頼のどの部分が当たるかを日本語で短く書く。\n"
        '次の JSON だけを返してください（当たらなければ空配列）: {"hits": [{"item": "", "reason": ""}]}'
    )
    hits = ask(text, []).get("hits")
    # 形の崩れた回答を「当たらない」と読み替えない（項目名だけの文字列の並びなども、判定できなかったものとして止める）
    if not isinstance(hits, list) or not all(
            isinstance(hit, dict) and isinstance(hit.get("item"), str) and hit["item"].strip() for hit in hits):
        raise ValueError("ガイドラインの判定の回答を読めませんでした。")
    return [{"item": hit["item"].strip(), "reason": str(hit.get("reason") or "")} for hit in hits]
