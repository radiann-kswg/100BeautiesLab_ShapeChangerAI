"""utils/content_policy.py — 原著作者のガイドラインの禁止事項（内容面の制限）を、作品ごとに引く。

入力は ``_creations-ai/ai-dataset/policy.json`` の ``content_policy``（CreationsAI が上流の
``ai_content_policy.json`` から出力する）。禁止・要許可の線引きは上流のものをそのまま使い、ここでは持たない。
上流に宣言が無い版では ``None`` を返す（``ai_training`` の判定は別で、ここは変えない）。

- ``prohibited``: その作品で禁止。依頼者の許可でも外さない。
- ``permit_required``: 原著作者の許可が要る。依頼者が ``--permit`` で許可を明示した項目だけ外す。
- ``see_notes``: 段階の記載が無く、注釈で条件が決まる。判断できないので要許可と同じに扱う。

上流の説明（``detail_ja``）と条件の注釈（``notes`` の ``kind: condition``）は、生成前の判定・描画の指示・画像の
検査に同じ文面で添える（:func:`_conditions`）。形状変化・物品化と一般の「変形」の境界も、上流の項目の説明で示す。

画像の内容判定（:func:`verdict`）は、画像ごとに次のどれかを返す。外へ出してよいのは ``clear`` と ``no_policy``
（:func:`releasable`）。品質の指摘（形状・左右・配色など）はここでは見ない。

- ``clear``: ガイドラインの検査指示を付けた検査が終わり、禁止事項の指摘が無い。
- ``violation``: 検査が「禁止事項: 〜」を挙げた。
- ``unchecked``: 検査が終わっていない（API の失敗・拒否・未実行）。禁止事項が無いとは読み替えない。
- ``no_policy``: 上流に宣言が無い版。照らす条件が無いので従来どおり出す（判定済みとは扱わない）。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Iterable

from .dataset import CharacterLookupError, _db_json, creations_ai_root, find_character, record_badge

Ask = Callable[[str, list], dict[str, Any]]
VIOLATION_PREFIX = "禁止事項"
#: 上流の説明が無い旧版で、一覧の「変形」などを依頼した形状変化そのものの禁止と読ませない断り
_SHAPE_CHANGE_NOTE = "依頼した形状変化・物品化そのものは、この一覧に当たらない（生成前に確認済み）。"
#: 形状変化・物品化を判断する項目と、それと区別する項目（上流の ``items`` の名前）
_SHAPE_ITEM, _DEFORM_ITEM = "状態変化／形状変化", "変形"
_RESTRICTED = ("prohibited", "permit_required", "see_notes")
_IDEOLOGY_LABEL = "思想／政治／宗教への関与"


def _policy_file() -> dict[str, Any]:
    path = creations_ai_root() / "ai-dataset" / "policy.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def load() -> dict[str, Any] | None:
    return _policy_file().get("content_policy")


def version(policy: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """判定に使ったポリシーの版（配布データの生成日時と、上流 DB のコミット・ガイドラインの更新日）。"""
    data = _policy_file()
    policy = policy if policy is not None else data.get("content_policy")
    if not policy:
        return None
    source = policy.get("source") or {}
    return {"generated_at": data.get("_generated_at"), "source_commit": source.get("commit"),
            "guideline_updated": (source.get("guideline") or {}).get("Updated")}


# ---------------------------------------------------------------------------
# 画像の内容判定
# ---------------------------------------------------------------------------

def is_violation(issue: Any) -> bool:
    """検査の指摘が、ガイドラインの禁止事項に当たるもの（品質の指摘ではない）か。"""
    return str(issue).lstrip().startswith(VIOLATION_PREFIX)


def verdict(analyses: list[dict[str, Any]], restrictions: list[dict[str, Any] | None],
            policy: dict[str, Any] | None = None) -> dict[str, Any]:
    """画像 1 枚の内容判定。``analyses`` はその画像の検査結果（合同は人物ごと）、``restrictions`` は描いた人物ごとの制限。

    禁止事項の指摘が 1 つでもあれば ``violation``、検査が 1 つでも終わっていなければ ``unchecked``。
    """
    found = list(dict.fromkeys(issue for analysis in analyses
                               for key in ("violations", "missing", "shape_issues", "composition_issues")
                               for issue in analysis.get(key) or [] if is_violation(issue)))
    works = sorted({r["work_key"] for r in restrictions if r})
    record = {"works": works, "items": found, "policy": version(policy) if works else None}
    if found:
        return {"status": "violation", "reason": " / ".join(found), **record}
    if not works:
        return {"status": "no_policy", "reason": "上流にガイドラインの宣言が無い版のため、内容を判定していません", **record}
    if not analyses:
        return {"status": "unchecked", "reason": "内容の検査が実行されていません", **record}
    skipped = [str(a.get("error") or a.get("reason") or "検査が未完了") for a in analyses if a.get("skipped")]
    if skipped:
        return {"status": "unchecked", "reason": " / ".join(skipped), **record}
    return {"status": "clear", "reason": "", **record}


def releasable(result: dict[str, Any] | None) -> bool:
    """内容判定の結果が、外部保存・リンク返却・外部サービスへ渡してよいものか。"""
    return bool(result) and result.get("status") in ("clear", "no_policy")


def inspect_image(path: Path, restrictions: list[dict[str, Any] | None], vision: Ask,
                  subjects: list[str] | None = None) -> dict[str, Any]:
    """完成画像だけを、ガイドラインの禁止事項に当たらないかで検査する（形の検査を省く --quick 用）。

    ``subjects`` は ``restrictions`` と同じ並びの、描いた人物の見分け方（名前と番号など）。合同では、制限の段落ごとに
    当てはめる人物を書き、ほかの人物には当てはめさせない（キャラクター宛ての許可を、別の子に効かせない。#62）。
    """
    groups: dict[str, list[str]] = {}
    for index, restriction in enumerate(restrictions):
        if line := inspection_line(restriction):
            label = subjects[index] if subjects and index < len(subjects) else ""
            groups.setdefault(line, []).append(label)
    if not groups:
        return verdict([], restrictions)
    joint = bool(subjects) and len(subjects) > 1
    blocks = [(f"[この段落を当てはめるキャラクター: {'、'.join(labels)}]\n"
               "作品・人物ごとの制限と許可は、上のキャラクターの描写だけに当てはめる。画像のほかのキャラクターには当てはめない。\n"
               if joint else "") + line for line, labels in groups.items()]
    scope = ""
    answer_format = '{"violations": ["禁止事項: <内容>"]}'
    if joint:
        scope = ("全作品共通の違反行為は背景や小物を含む画像全体で検査してください。"
                 "作品・人物ごとの禁止事項を挙げるときは、どのキャラクターの描写かを添えてください。"
                 "禁止事項に当たりうる描写が誰のものか見分けられず、内容の判定ができない場合は unchecked を true にしてください。\n")
        answer_format = '{"violations": ["禁止事項: <内容>"], "unchecked": false}'
    prompt = ("この画像を、創作キャラクターの原著作者のガイドラインに照らして検査してください。"
              "絵の上手さや設定との違いは見ません。\n" + scope + "\n\n".join(blocks)
              + "\n次の JSON だけを返してください（当たらなければ violations は空配列）: " + answer_format)
    try:
        answer = vision(prompt, [("検査対象の画像:", Path(path))])
        found = answer.get("violations") if isinstance(answer, dict) else None
        if not isinstance(found, list):
            raise ValueError("検査結果に violations がありません")
        analysis = {"violations": [str(v) if is_violation(v) else f"{VIOLATION_PREFIX}: {v}" for v in found]}
        unchecked = answer.get("unchecked", None if joint else False)
        if not isinstance(unchecked, bool):
            analysis.update(skipped=True, reason="検査結果の unchecked に真偽値がありません")
        elif unchecked:
            analysis.update(skipped=True, reason="キャラクターを見分けられず、内容を判定できませんでした")
    except Exception as err:  # noqa: BLE001 — 検査できなかったものは「当たらない」にしない
        analysis = {"skipped": True, "reason": f"内容の検査に失敗 ({type(err).__name__}: {err})"}
    return verdict([analysis], restrictions)


# ---------------------------------------------------------------------------
# 作品ごとの制限と、依頼者の許可
# ---------------------------------------------------------------------------

def _label(item: dict[str, Any]) -> str:
    return f"{item['label_ja']}（{item['label_en']}）"


def _work(work_key: str, policy: dict[str, Any]) -> dict[str, Any]:
    work = (policy.get("by_work") or {}).get(work_key)
    if work is None:            # by_work に無い作品は、原ガイドラインの「その他」列に従う
        work = policy.get("other_works") or next(          # 旧版は「その他」列が by_work の 1 項目だった
            (entry for entry in (policy.get("by_work") or {}).values()
             if str(entry.get("group_ja", "")).startswith("その他")), {})
    return work


def _parse(permit: str) -> tuple[str, str]:
    """許可の指定を (対象, 項目名) に分ける。``項目`` だけの旧形式は対象が空。"""
    target, sep, name = str(permit).replace("：", ":").partition(":")
    if sep and name.strip():
        return target.strip(), " ".join(name.split())
    return "", " ".join(str(permit).split())


def _works_code(work_key: str) -> str:
    works = (_db_json("db_meta.json") or {}).get("CreationWorks") or {}
    return str((works.get(work_key) or {}).get("Works_Code") or "")


def _target_keys(work_key: str, record: dict[str, Any] | None = None) -> tuple[str, set[str]]:
    """許可の対象に書ける名前（作品キー・作品コード・``作品コード-バッジ``）と作品コードを返す。小文字。"""
    code = _works_code(work_key).lower()
    keys = {work_key.lower(), work_key.lstrip("#").lower(), code} - {""}
    if record is not None and code and (badge := record_badge(record)):
        keys.add(f"{code}-{badge}".lower())
    return code, keys


def _matches(target: str, work_key: str, record: dict[str, Any] | None = None) -> bool:
    """許可の対象が、この作品（レコードがあればそのキャラクター）を指すか。対象の無い許可はどれにも当たる。"""
    if not target:
        return True
    return target.lower() in _target_keys(work_key, record)[1]


def _names_for(permits: Iterable[str], work_key: str, record: dict[str, Any] | None = None) -> set[str]:
    """許可の指定のうち、この作品（キャラクター）に向けた項目名。"""
    return {name for target, name in map(_parse, permits) if name and _matches(target, work_key, record)}


def check_permits(permits: list[str] | None, targets: list[Any], policy: dict[str, Any] | None) -> None:
    """``permits`` が、描く作品（キャラクター）で外せる項目（要許可・注釈で条件が決まる）を指しているかを確かめる。

    ``targets`` は描く人物ごとのレコードか作品キー。許可は ``項目`` か ``対象:項目``（対象は作品キー・作品コード・
    ``作品コード-バッジ``）で書く。対象付きの許可は、その作品・キャラクターの制限だけを外す。

    - どの対象でも外せない名前（禁止だけの項目、どこにも無い項目）と、描く対象に無い対象は ValueError にする
      （黙って無視すると、許可したつもりの項目が制限のまま残り、逆に禁止の項目を許可したつもりになる）。
    - 人物宛ての許可では、バッジが利用可能な複数レコードを指す場合は ValueError にする。
    - 対象の無い旧形式は、その項目が要許可の作品が 1 つなら従来どおりその作品（の全員）に効く。作品をまたぐ合同で
      2 つ以上の作品が要許可にしている項目は、どの作品の許可かが分からないので ValueError にする（推測で広げない）。
    """
    if not policy or not permits:
        return
    entries = [(target, None) if isinstance(target, str) else (target.get("work_key"), target) for target in targets]
    for target, name in dict.fromkeys(map(_parse, permits)):
        if not name:
            continue
        chosen = {key for key, record in entries if key and _matches(target, key, record)}
        if target and not chosen:
            raise ValueError(f"--permit の対象「{target}」は、描く作品・キャラクターにありません"
                             "（作品キー・作品コード・`作品コード-バッジ` で指定してください）。")
        if target and not any(_matches(target, key) for key in chosen):
            try:
                find_character(badge=target)
            except CharacterLookupError as err:
                raise ValueError(f"--permit の対象「{target}」はキャラクターを 1 件に特定できません。"
                                 "作品全体への許可がある場合は作品コードで指定してください。") from err
        kinds: dict[str, set[str]] = {}
        for key in chosen:
            for kind in _RESTRICTED:
                if any(name in (item["label_ja"], item["label_en"]) for item in _work(key, policy).get(kind) or []):
                    kinds.setdefault(key, set()).add(kind)
        liftable = sorted(key for key, found in kinds.items() if found - {"prohibited"})
        if len(liftable) > 1 and not target:
            raise ValueError(f"「{name}」は複数の作品（{'、'.join(liftable)}）で要許可の項目です。原著作者の許可を得た作品を"
                             f"「作品コード:{name}」（1 人だけなら「作品コード-バッジ:{name}」）で指定してください。")
        if liftable:
            continue
        if kinds:
            raise ValueError(f"「{name}」は描く作品で禁止の項目のため、許可で外せません。")
        choices = sorted({_label(item) for key in chosen for kind in ("permit_required", "see_notes")
                          for item in _work(key, policy).get(kind) or []})
        raise ValueError(f"--permit の「{name}」は、描く作品の要許可の項目にありません。指定できる項目: "
                         + ("、".join(choices) or "なし"))


def qualify_permits(permits: list[str] | None, targets: list[Any], policy: dict[str, Any] | None) -> list[str]:
    """対象の無い許可を、いま要許可にしている作品の ``作品コード:項目`` に書き直す（:func:`check_permits` の後に呼ぶ）。

    記録した許可を改稿で引き継ぐとき、ポリシーの更新をまたいでも、最初に許可した作品から動かないようにする（#62）。
    """
    if not policy or not permits:
        return list(permits or [])
    keys = [target if isinstance(target, str) else target.get("work_key") for target in targets]
    qualified = []
    for permit in permits:
        target, name = _parse(permit)
        works = [] if target else [key for key in dict.fromkeys(keys) if key and any(
            name in (item["label_ja"], item["label_en"])
            for kind in ("permit_required", "see_notes") for item in _work(key, policy).get(kind) or [])]
        qualified.append(f"{_works_code(works[0]) or works[0]}:{name}" if len(works) == 1 else permit)
    return qualified


def _item_detail(work: dict[str, Any], label: str) -> dict[str, Any]:
    return next((entry for entry in work.get("items") or [] if entry.get("label_ja") == label), {})


def _detail(work: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    """上流の ``items`` にある項目の説明と注釈の参照を、制限の項目へ添える（旧版には無い）。"""
    found = _item_detail(work, item["label_ja"])
    return {key: found[key] for key in ("detail_ja", "note_refs") if found.get(key)}


def _note_closure(refs: set[str], notes: list[dict[str, Any]]) -> set[str]:
    """注釈が参照する注釈（※4 → ※4' など）までたどる。"""
    by_ref = {note.get("ref"): note for note in notes}
    pending, seen = list(refs), set()
    while pending:
        ref = pending.pop()
        if ref in seen:
            continue
        seen.add(ref)
        pending += (by_ref.get(ref) or {}).get("note_refs") or []
    return seen


def for_work(work_key: str, permits: list[str] | tuple[str, ...], policy: dict[str, Any] | None,
             record: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """作品（``record`` があればそのキャラクター）の制限を返す。

    許可は、その作品で要許可か注釈で条件が決まる項目にだけ効く。禁止の項目は外さない。対象付きの許可は、
    対象が合う作品・キャラクターにだけ効く（先に :func:`check_permits`）。
    """
    if not policy:
        return None
    work = _work(work_key, policy)
    wanted = _names_for(permits, work_key, record)
    permitted = [item for kind in ("permit_required", "see_notes") for item in work.get(kind) or []
                 if {item["label_ja"], item["label_en"]} & wanted]
    restricted = [{**item, **_detail(work, item), "kind": kind} for kind in _RESTRICTED for item in work.get(kind) or []
                  if item not in permitted]
    refs = {ref for item in restricted for ref in re.findall(r"※\d+'?", str(item.get("raw") or ""))}
    refs |= {ref for item in restricted for ref in item.get("note_refs") or []}
    refs |= set(work.get("group_note_refs") or [])
    shape = [{"label_ja": entry["label_ja"], "raw": entry.get("raw"), "detail_ja": entry["detail_ja"]}
             for entry in (_item_detail(work, _SHAPE_ITEM), _item_detail(work, _DEFORM_ITEM)) if entry.get("detail_ja")]
    refs |= {ref for label in (_SHAPE_ITEM, _DEFORM_ITEM) for ref in _item_detail(work, label).get("note_refs") or []}
    notes = policy.get("notes") or []
    refs = _note_closure(refs, notes)
    return {
        "work_key": work_key,
        "group_ja": work.get("group_ja"),
        "violations": [v["text_ja"] for v in policy.get("violations") or []],
        "violation_details": [v["detail_ja"] for v in policy.get("violations") or [] if v.get("detail_ja")],
        "restricted": restricted,
        "permitted": [_label(item) for item in permitted],
        "notes": [n for n in notes if n.get("ref") in refs],
        "shape_boundary": shape,
    }


# ---------------------------------------------------------------------------
# 判定・描画・検査で共有する文面
# ---------------------------------------------------------------------------

def _conditions(restriction: dict[str, Any]) -> list[str]:
    """上流の説明と条件の注釈（旧版では空）。生成前の判定・描画指示・画像検査に同じ文面で添える。"""
    lines = [f"- 違反行為の説明: {detail}" for detail in restriction.get("violation_details") or []]
    lines += [f"- {item['label_ja']}: {item['detail_ja']}" for item in restriction["restricted"] if item.get("detail_ja")]
    lines += [f"- 注釈 {note['ref']}: {note['text_ja']}" for note in restriction["notes"]
              if note.get("kind", "condition") == "condition"]
    return lines


def _shape_lines(restriction: dict[str, Any]) -> list[str]:
    """形状変化・物品化と一般の「変形」の境界（上流の項目の説明。旧版では従来の断り書き）。"""
    boundary = restriction.get("shape_boundary") or []
    if not boundary:
        return [_SHAPE_CHANGE_NOTE]
    return ["形状変化・物品化（箱や球、道具になる姿）は項目「状態変化／形状変化」で判断し、"
            "体の一部を伸縮させるなどの「変形」と区別する。上流の説明:",
            *(f"  - {entry['label_ja']}（この作品の区分: {entry.get('raw') or '記載なし'}）: {entry['detail_ja']}"
              for entry in boundary)]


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
    """生成のプロンプトに足す段落（制限が無ければ空）。注釈で条件が決まる項目も、描かない側に倒す。

    ``subject`` は合同で、作品ごとの制限をどのキャラクターに当てるかを示す名前（作品をまたぐ合同で、ある作品の
    制限がほかの子まで縛ったり、許可した項目が別の作品の禁止で打ち消されたりしないように）。

    要素は段落ごと（複数行を含む）。合同では要素単位で重複を除くので、全作品共通の違反行為とその説明は 1 つに
    まとまり、キャラクターごとの段落（描かない表現・形状変化の境界・説明と条件）は名前付きでそれぞれ残る。
    """
    if not restriction:
        return []
    restricted = restriction["restricted"]
    items = [_label(item) for item in restricted]
    name = f"{subject}（{restriction['group_ja']}）" if subject else "この作品"
    scope = f"{name}について" if subject else "この作品で"
    common = [f"- 原著作者のガイドラインで禁止の内容は描かない: {'；'.join(restriction['violations'])}"]
    common += [f"  - 違反行為の説明: {detail}" for detail in restriction.get("violation_details") or []]
    blocks = ["\n".join(common)]
    own: list[str] = []
    if items:
        shape = _shape_lines(restriction)
        own += [f"- {scope}描かない表現: {'、'.join(items)}。{shape[0]}", *shape[1:]]
    conditions = [line for line in _conditions(restriction) if not line.startswith("- 違反行為の説明:")]
    if conditions:
        own += [f"- {name}の説明と条件:", *(f"  {line}" for line in conditions)]
    if own:
        blocks.append("\n".join(own))
    if ideology_scope := _ideology_scope(restricted):
        blocks.append(ideology_scope)
    return blocks


def inspection_line(restriction: dict[str, Any] | None) -> str:
    """検査の指示に足す段落（violations に「禁止事項: 〜」で入れさせる）。"""
    if not restriction:
        return ""
    restricted = restriction["restricted"]
    items = "、".join(_label(item) for item in restricted) or "なし"
    ideology_scope = _ideology_scope(restricted)
    conditions = _conditions(restriction)
    return ("[原著作者のガイドライン]\n- 全作品共通の違反行為（" + "；".join(restriction["violations"]) + "）か、"
            "この作品で描かない表現（" + items + "）に当たる描写があれば、violations に「禁止事項: 〜」として入れる。"
            "形状・配色などの品質の指摘には「禁止事項」を付けない。"
            + "\n- " + "\n".join(_shape_lines(restriction))
            + (f"\n{ideology_scope}" if ideology_scope else "")
            + ("\n判定に使う説明と条件:\n" + "\n".join(conditions) if conditions else ""))


def screen(requests: list[str], restrictions: list[dict[str, Any]], ask: Ask) -> list[dict[str, str]]:
    """依頼の内容が制限に当たるかを LLM に判定させ、当たった項目を返す（空なら問題なし）。"""
    blocks = []
    for restriction in restrictions:
        lines = [f"[{restriction['work_key']}（{restriction['group_ja']}）"
                 + (f" 対象: {restriction['target']}" if restriction.get("target") else "") + "]"]
        lines += [f"- {item['kind']}: {_label(item)} — ガイドラインの表記「{item.get('raw') or '記載なし'}」"
                  + (f"。説明: {item['detail_ja']}" if item.get("detail_ja") else "")
                  for item in restriction["restricted"]]
        lines += [f"- 注釈 {n['ref']}: {n['text_ja']}" for n in restriction["notes"]]
        if restriction.get("shape_boundary"):
            shape = _shape_lines(restriction)
            lines += [f"- {shape[0]}", *shape[1:]]
        lines += [f"- 依頼者が許可を明示した項目（判定しない）: {'、'.join(restriction['permitted'])}"] if restriction["permitted"] else []
        blocks.append("\n".join(lines))
    ideology_scope = _ideology_scope(item for restriction in restrictions for item in restriction["restricted"])
    text = (
        "形状変化イラストの生成依頼が、原著作者の二次創作ガイドラインに反しないかを判定してください。\n"
        "[全作品共通の違反行為]\n" + "\n".join(f"- {v}" for v in restrictions[0]["violations"]) + "\n"
        + "".join(f"  説明: {d}\n" for d in restrictions[0].get("violation_details") or []) + "\n"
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
