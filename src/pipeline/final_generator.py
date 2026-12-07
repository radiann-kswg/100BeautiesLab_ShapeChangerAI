"""pipeline/final_generator.py — Stage 5: 清書と Canva 仕上げ。

Stage 4 を通ったラフ（単体は上位 2 枚、合同は各キャラクター 1 枚）と公式画像を参照に、完成画像を清書する。
ラフは作風を公式画像と比べて採点し（``select_roughs``）、点の高い順に選ぶ。公式に近いラフは色付きのまま、離れたラフは
色を抜いて形と構図だけを渡す。清書に失敗したら
Stage 4 の画像を完成画像として使う。Canva の連携が設定されていれば、完成画像を Canva の
デザインにして書き出す（省略可）。
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from beauty_review.final import FinalReview

from ..canva import generate as canva
from ..utils.provider import GenerationResult, ProviderError
from . import laterality
from .design_reference import Vision

Generator = Callable[..., GenerationResult]

#: 清書はラフの線と塗りを引き継ぐ（2026-12-02 の 4 件を GPT で見比べ、ラフと清書の作風の点が一致した）。そこで作風が公式から
#: 離れたラフだけを白黒にする。一律に白黒にした 12-02 夜の版は、作風の崩れは止まったが、装飾や模様の描き込みも消えた
_ROUGH_USE = ("色付きのラフは作風が公式に近いと判定済みで、形状・構図・ポーズと描き込み（装飾・模様・部位ごとの配色の位置）を"
              "借ります。役割に「白黒」とあるラフから借りるのは形状・構図・ポーズだけです。どちらの場合も、線の太さと強弱、"
              "影と塗り、配色は公式画像に合わせます。")
#: 部位が形のどの面にあるかを保たせる。合同（下の _JOINT_ORIENTATION）に加え、単体の 333 の長箱（2026-12-03）でも、
#: ラフで顔の上にあった両耳が清書で短辺へ移り、ラフに無い靴が箱から出た
_KEEP_SURFACES = (
    "顔・耳・前髪・番号・収納した手足の模様は、ラフで形のどの面にあるかを保ちます。"
    "場面に合わせて部位を形の別の面へ移したり、収納した手足を立体の腕や脚に戻したりしません。\n"
    "Keep the face, ears, fringe, number and stowed-limb patterns on the same surface of the shape as in the rough;"
    " do not move them to another surface or turn stowed limbs back into solid arms or legs to fit the scene.\n"
)
SINGLE_HEADER = (
    "[清書の依頼]\n"
    "先頭の参照は、清書用に選んだラフです。ラフの良い点を統合して、1 枚の完成イラストとして清書してください。\n"
    "形状とキャラクターの識別特徴は下の作画指定を守ります。" + _ROUGH_USE +
    "ラフに残っている崩れや余計な要素は引き継がないでください。\n" + _KEEP_SURFACES + "\n"
)
#: 合同では、ラフの向きと、部位が形のどの面にあるかを保たせる。36 と 63 の合同（2026-12-03）では、36 をソファの画面左に
#: 置いた清書が体ごと左右を反転し、耳下の毛束が画面左へ移った（2 回）。「ぶつかるときは置き場所の左右を入れ替える」を足すと
#: 36 の向きは直ったが、ラフで背もたれにあった 63 の顔が、清書で座面の前縁や肘掛けの先へ移った（2 回）。置き場所を動かす
#: 余地を与えると部位の割り当てごと組み直されるので、置き場所には触れず、面の割り当てを保たせる
_JOINT_ORIENTATION = (
    "各キャラクターはラフの左右の向きのまま描きます。ラフで体の画面右側にある片側だけの特徴（髪の束・尾のまとまり・リボンなど）は、"
    "清書でもその子の体の画面右側に描きます。\n"
    "Keep each character facing the same way as in its rough: a one-sided feature on the image-right of the body in"
    " the rough stays on the image-right of that body.\n" + _KEEP_SURFACES
)
JOINT_HEADER = (
    "[清書の依頼]\n"
    "先頭の参照は、キャラクターごとに選んだ清書用のラフです。それぞれの形状と識別特徴を保ったまま、"
    "全員を 1 枚の完成イラストに描いてください。" + _ROUGH_USE +
    "ラフに残っている崩れや余計な要素は引き継がないでください。\n" + _JOINT_ORIENTATION + "\n"
)


RETRY_HEADER = (
    "[清書のやり直し]\n"
    "前回の清書で、次の問題が見つかりました。指摘された部位を直し、正しい輪郭・手足の収まり・番号の個数と位置・部位ごとの配色を保ってください。\n"
)

Review = Callable[[Path], FinalReview]


@dataclass(frozen=True)
class _MixedItem:
    issue: str
    wearer: str
    owner: str
    item: str

    @property
    def preserve_owner(self) -> str:
        return f"{self.owner} 自身の{self.item}は、元の絵と同じ位置・色・見え方で保つ。"


def _mixed_items(report: FinalReview, subject_names: list[str]) -> list[_MixedItem]:
    """取り違えの指摘から、描かれた側と持ち主を一意に特定できる要素を取り出す。"""
    names = [name for name in subject_names if subject_names.count(name) == 1]
    if len(names) < 2 or not report.counts["", "取り違え"]:
        return []
    names_pattern = "|".join(re.escape(name) for name in names)
    pattern = re.compile(rf"({names_pattern})\s*に\s*({names_pattern})\s*の\s*(.+)")
    items = []
    for issue in dict.fromkeys(report.reasons):
        match = pattern.fullmatch(issue.strip())
        if match and match[1] != match[2]:
            items.append(_MixedItem(issue, match[1], match[2], match[3]))
    return items


def _check_mixing_preservation(original: Path, candidate: Path, items: list[_MixedItem], vision: Vision,
                               *, localized: bool, resolved: bool = False) -> dict[str, Any]:
    """持ち主の要素、取り違えの解消、部分修正の範囲を画像同士で比較する。"""
    criteria = {
        "owner_preserved": "挙げた要素が本来の持ち主の側にあった場合はすべて元の形と位置で残り、元から見えない場合は見え方を保ったか。",
    }
    if localized or resolved:
        criteria["targets_fixed"] = "挙げた要素が、誤って描かれていた側にどれも写っていないか。"
    if localized:
        criteria["rest_preserved"] = "変更が指摘部位に限られ、それ以外の顔・耳・尾・番号・小物、輪郭、構図、背景が保たれたか。"
    prompt = "\n".join([
        "取り違えの部分修正の比較。" if localized else "後続修正での識別要素の比較。",
        "画像1は採用中の清書、画像2は修正候補。次の指摘について比較する。",
        *(f"- {item.issue}" for item in items),
        *(f"{key} は、{description}" for key, description in criteria.items()),
        f"判定を JSON で返す。項目は {', '.join(criteria)}。判別できないときは null。",
    ])
    try:
        result = vision(prompt, [("採用中の清書", original), ("修正候補", candidate)])
    except ProviderError as err:
        return {"accepted": False, "error": str(err)}
    if not isinstance(result, dict):
        return {"accepted": False, "error": "画像比較の回答を読み取れません。"}
    verdict = {key: result.get(key) for key in criteria}
    return {"accepted": all(value is True for value in verdict.values()), **verdict}


def rough_reference(path: Path, role: str = "検査を通ったラフ") -> dict[str, Any]:
    return {"path": path, "rel": path.name, "role": role, "official": False, "kind": "rough"}


def _gray_guide(path: Path, out_dir: Path, role: str) -> dict[str, Any]:
    """ラフを色を抜いた複製にして参照にする。画像として開けないラフは元のまま渡す（清書を止めるより、作風の差が残るほうを選ぶ）。"""
    from .input_images import _grayscale

    try:
        data = _grayscale(path.read_bytes())
    except Exception:  # noqa: BLE001 — Pillow が開けない画像は種類を問わず元のまま使う
        return rough_reference(path, role)
    out_dir.mkdir(parents=True, exist_ok=True)
    gray = out_dir / f"{path.parent.parent.name}_{path.stem}_gray.png"
    gray.write_bytes(data)
    return rough_reference(gray, f"{role}（色を抜いた白黒。形と構図だけを借りる）")


def select_roughs(images: list[Path], official: list[Path], vision: Vision | None, out_dir: Path,
                  role: str = "検査を通ったラフ", count: int = 1) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """清書に渡すラフを ``count`` 枚選び、(参照, 採点の記録) を返す。参照の ``source`` は元のラフ（指摘の照合と代替の完成画像用）。

    選ぶのは Stage 4 の並び（指摘の少ない順）の先頭からで、作風の点では並べ替えない（点を優先すると、同じ人物が二体いる
    ラフが繰り上がった）。候補をまとめて 1 回で採点し（beauty_review.style）、基準に届いたラフは色付き、届かないラフは白黒、
    基準ちょうどのラフは色付きのまま役割で線と塗りを公式に合わせるよう念を押す。採点できなければ削減前と同じく色付きで渡す。
    """
    from beauty_review.style import borderline, keeps_colour, style_match

    scored = (style_match(images, official, vision) if vision is not None and len(images) > 0
              else [{"error": "Vision がありません"} for _ in images])
    picked, record = [], []
    for index, (path, row) in enumerate(zip(images, scored)):
        colour, chosen = keeps_colour(row), index < count
        if chosen:
            ref = (_gray_guide(path, out_dir, role) if not colour else
                   rough_reference(path, f"{role}（作風は公式と差があるため、線と塗りは公式画像を優先）") if borderline(row)
                   else rough_reference(path, role))
            picked.append({**ref, "source": path})
        record.append({"file": path, **row, "colour": colour, "chosen": chosen})
    return picked, record


def _partial_references(image: Path, references: list[dict[str, Any]]) -> list[dict[str, Any]]:
    original = {**rough_reference(image, "部分修正する清書"), "required": True}
    return [original, *[ref for ref in references if ref.get("official")]]


def _reference_roles(references: list[dict[str, Any]]) -> str:
    return "\n".join(f"参照{i}: {ref['role']}" for i, ref in enumerate(references, 1))


def generate_finals(
    roughs: list[dict[str, Any]],
    *,
    header: str,
    prompt: str,
    references: list[dict[str, Any]],
    stage_dir: Path,
    stem: str,
    aspect: str,
    count: int,
    generator: Generator,
    skip_canva: bool,
    title: str,
    fallback_to_rough: bool = True,
    review: Review | None = None,
    vision: Vision | None = None,
    allow_mirror: bool = False,
    joint_subject_names: list[str] | None = None,
    release: Callable[[Path], bool] | None = None,
    restrictions: list[str] | None = None,
) -> dict[str, Any]:
    """``{"synth", "canva", "all", "notes", "retries", "withheld", "sources"}`` を返す。``all`` が最終的な完成画像。

    ``release`` は清書を外へ出してよいか（原著作者のガイドラインの内容判定）を返す関数。出せない清書は
    Canva へ送らず、``all`` に入れずに ``withheld`` へ回す（#62）。``sources`` は Canva の書き出しから元の清書への対応。
    ``restrictions`` は原著作者のガイドラインの段落（``content_policy.prompt_lines``）。部分修正の指示にも足す
    （描き直しは ``header`` と ``prompt`` に含まれる。#62）。

    ``review`` を渡すと、合同の取り違えの部分修正、清書の描き直し、左右の部分修正をこの順で各 1 回まで行う。
    フォールバック画像は検査結果だけを記録する。改善を再検査できた候補を採用する。
    部分修正も清書と同じ ``generator`` で描く。完成画像を別の画像モデルで編集すると作風が変わるため
    （2026-12-02、mixed で GPT Image が清書を編集して線と塗りが清書と揃わなかった）。
    """
    stage_dir.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []
    retries: list[dict[str, Any]] = []
    drawn, model = True, None
    try:
        result = generator(
            header + prompt, references=[*roughs, *references],
            out_dir=stage_dir, stem=stem, aspect=aspect, count=count,
        )
        synth, model = result.files, result.model
    except ProviderError as err:
        if not fallback_to_rough:
            raise
        notes.append(f"清書に失敗したため、Stage 4 の画像を完成画像にしました: {err}")
        synth, drawn = [], False
        for index, source in enumerate((Path(ref.get("source", ref["path"])) for ref in roughs[:count]), start=1):
            target = stage_dir / f"{stem}_{index:02d}{source.suffix}"
            shutil.copyfile(source, target)
            synth.append(target)

    for index, image in enumerate(list(synth) if review else []):
        original_review = review(image)
        if not original_review.reasons or not drawn:
            continue
        mixed_items = (_mixed_items(original_review, joint_subject_names or [])
                       if original_review.complete and vision is not None else [])
        localized_issues = {item.issue for item in mixed_items}
        keep_owners = [item.preserve_owner for item in mixed_items]
        redrawn = mixing_resolved = False
        for method in ("mixing_edit", "redraw", "side_edit"):
            image = synth[index]
            if method == "mixing_edit":
                if not mixed_items:
                    continue
                issues = [item.issue for item in mixed_items]
                affected = {name for item in mixed_items for name in (item.owner, item.wearer)}
                retry_refs = _partial_references(image, [ref for ref in references if ref.get("owner") in affected])
                retry_prompt = "\n".join([
                    "[取り違えの部分修正]",
                    "参照1の清書を編集する。以下で誤って写った部位だけを消し、下地を周囲と自然につなぐ。",
                    *(f"- {item.wearer} に写った{item.owner} の{item.item}だけを消す。" for item in mixed_items),
                    *keep_owners,
                    "構図と背景を保ち、指摘部位以外の輪郭・顔・耳・尾・番号・小物は参照1のまま保つ。",
                    _reference_roles(retry_refs),
                    *(restrictions or []),
                ])
                retry_generator, suffix = generator, "mixing_retry"
            elif method == "redraw":
                issues = [issue for issue in original_review.reasons if issue not in localized_issues]
                if not any(issue not in original_review.side_reasons for issue in issues):
                    continue
                retry_refs = [*roughs, *references]
                findings = dict.fromkeys([*issues, *original_review.details, *keep_owners])
                retry_prompt = RETRY_HEADER + "\n".join(f"- {issue}" for issue in findings) + "\n\n" + header + prompt
                retry_generator, suffix = generator, "retry"
                redrawn = True
            else:
                issues = original_review.side_reasons
                if not issues or not original_review.complete:
                    continue
                retry_refs = _partial_references(image, references)
                retry_prompt = "\n".join([laterality.EDIT, _reference_roles(retry_refs), *issues, *keep_owners,
                                          *(restrictions or [])])
                retry_generator, suffix = generator, "side_retry" if redrawn else "retry"

            entry: dict[str, Any] = {"from": image.name, "reason": issues, "kept": image.name, "method": method}
            retries.append(entry)
            try:
                candidates = retry_generator(retry_prompt, references=retry_refs, out_dir=stage_dir,
                                             stem=f"{stem}_{index + 1:02d}_{suffix}", aspect=aspect, count=1).files
                if not candidates:
                    raise ProviderError("修正候補の画像が返りませんでした。")
                redo = candidates[0]
            except ProviderError as err:
                entry["error"] = str(err)
                notes.append(f"清書のやり直しに失敗したため、採用中の清書を使います（{image.name}）: {err}")
                continue

            entry["to"] = redo.name
            candidate_review = review(redo)
            entry["counts"] = {f"{subject}:{category}": n for (subject, category), n in candidate_review.counts.items()}
            improved = candidate_review.improves(original_review)
            if method == "mixing_edit":
                if improved and not localized_issues.intersection(candidate_review.reasons) and vision is not None:
                    comparison = _check_mixing_preservation(image, redo, mixed_items, vision, localized=True)
                else:
                    comparison = {"accepted": False, "reason": "全員の再検査で取り違えの解消と改善を確認できなかった。"}
                entry["mixing_edit_check"] = comparison
                improved = comparison["accepted"]
            elif method == "side_edit":
                eligible = (improved and vision is not None
                            and not any(category == "左右反転" for _, category in candidate_review.counts))
                comparison = (laterality.check_edit(image, redo, issues, vision, allow_mirror=allow_mirror)
                              if eligible else {"accepted": False})
                entry["side_edit_check"] = comparison
                improved = comparison["accepted"]

            if method != "mixing_edit" and improved and mixed_items and vision is not None:
                if mixing_resolved and localized_issues.intersection(candidate_review.reasons):
                    comparison = {"accepted": False, "reason": "解消した取り違えが再検査で見つかった。"}
                else:
                    comparison = _check_mixing_preservation(
                        image, redo, mixed_items, vision, localized=False, resolved=mixing_resolved,
                    )
                entry["mixing_preservation_check"] = comparison
                improved = comparison["accepted"]

            if improved:
                mixing_resolved = mixing_resolved or method == "mixing_edit"
                synth[index] = redo
                entry["kept"] = redo.name
                original_review = candidate_review
            notes.append(f"やり直しの対象の指摘があったため清書をやり直しました（{image.name} → {redo.name}）。"
                         f"完成画像にしたのは {entry['kept']}。")

    # 禁止事項が残った・内容を検査できなかった清書は、Canva（外部サービス）にも完成画像にも渡さない
    withheld = [image for image in synth if release is not None and not release(image)]
    released = [image for image in synth if image not in withheld]
    if withheld:
        notes.append("原著作者のガイドラインの内容判定により出力しない清書: " + "、".join(image.name for image in withheld))
    exported: list[Path] = []
    selected: list[Path] = []
    sources: dict[Path, Path] = {}
    if skip_canva:
        notes.append("Canva 仕上げは指定により省略しました。")
        selected = list(released)
    elif not canva.access_token():
        notes.append(f"Canva 仕上げは {canva.TOKEN_ENV} が未設定のため省略しました。")
        selected = list(released)
    else:
        for index, image in enumerate(released):
            try:
                image_exports = canva.export_via_canva(image, stage_dir / "canva", title)
                exported += image_exports
                sources.update({path: image for path in image_exports})
                if image_exports:
                    selected.extend(image_exports)
                    continue
            except canva.CanvaLimitError as err:
                notes.append(f"{err}。残りの清書は元画像を使います。")
                selected.extend(released[index:])
                break
            except ProviderError as err:
                notes.append(f"Canva 仕上げに失敗しました（{image.name}）: {err}")
            selected.append(image)
    for note in notes:
        print(f"[INFO] Stage 5: {note}")
    return {"synth": synth, "canva": exported, "all": selected, "notes": notes, "retries": retries, "model": model,
            "withheld": withheld, "sources": sources}
