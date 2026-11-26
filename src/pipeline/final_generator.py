"""pipeline/final_generator.py — Stage 5: 清書と Canva 仕上げ。

Stage 4 を通ったラフ（単体は上位 2 枚、合同は各キャラクター 1 枚）と公式画像を参照に、完成画像を清書する。清書に失敗したら
Stage 4 の画像を完成画像として使う。Canva の連携が設定されていれば、完成画像を Canva の
デザインにして書き出す（省略可）。
"""

from __future__ import annotations

import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import laterality
from .design_reference import Vision
from ..canva import generate as canva
from ..utils.provider import GenerationResult, ProviderError

Generator = Callable[..., GenerationResult]

SINGLE_HEADER = (
    "[清書の依頼]\n"
    "先頭の参照は、清書用に選んだラフです。ラフの良い点を統合して、1 枚の完成イラストとして清書してください。\n"
    "形状とキャラクターの識別特徴は下の作画指定を守り、線と塗りは公式画像に合わせます。"
    "ラフに残っている崩れや余計な要素は引き継がないでください。\n\n"
)
JOINT_HEADER = (
    "[清書の依頼]\n"
    "先頭の参照は、キャラクターごとに選んだ清書用のラフです。それぞれの形状と識別特徴を保ったまま、"
    "全員を 1 枚の完成イラストに描いてください。線と塗りは公式画像に合わせます。"
    "ラフに残っている崩れや余計な要素は引き継がないでください。\n\n"
)


RETRY_HEADER = (
    "[清書のやり直し]\n"
    "前回の清書で、次の問題が見つかりました。指摘された部位を直し、正しい輪郭・手足の収まり・番号の個数と位置・部位ごとの配色を保ってください。\n"
)

@dataclass
class FinalReview:
    reasons: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    counts: Counter[tuple[str, str]] = field(default_factory=Counter)
    complete: bool = True
    side_reasons: list[str] = field(default_factory=list)

    def add(self, subject: str, category: str, issue: str) -> None:
        self.reasons.append(f"{subject}: {issue}" if subject else issue)
        self.counts[subject, category] += 1
        if category == "左右反転":
            self.side_reasons.append(self.reasons[-1])

    def improves(self, original: FinalReview) -> bool:
        # 57 の真球では、手足の指摘が減ったやり直しで両袖に番号が増えた。
        return (self.complete and len(self.reasons) < len(original.reasons)
                and self.counts <= original.counts)


Review = Callable[[Path], FinalReview]


def rough_reference(path: Path, role: str = "検査を通ったラフ") -> dict[str, Any]:
    return {"path": path, "rel": path.name, "role": role, "official": False, "kind": "rough"}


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
    editor: Generator | None = None,
    vision: Vision | None = None,
    allow_mirror: bool = False,
) -> dict[str, Any]:
    """``{"synth", "canva", "all", "notes", "retries"}`` を返す。``all`` が最終的な完成画像。

    ``review`` を渡すと、清書の描き直しと、採用画像に残った左右の部分修正を各 1 回まで行う。フォールバック画像も検査するが、
    自動のやり直しは行わない。やり直した絵の指摘が減ったときだけ、そちらを完成画像にする（2026-11-21 の 58 のカードで、
    同じ指定でも清書ごとに「体がカードになった絵」と「絵の描かれたカード」に分かれた）。
    """
    stage_dir.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []
    retries: list[dict[str, Any]] = []
    drawn = True
    try:
        synth = generator(
            header + prompt, references=[*roughs, *references],
            out_dir=stage_dir, stem=stem, aspect=aspect, count=count,
        ).files
    except ProviderError as err:
        if not fallback_to_rough:
            raise
        notes.append(f"清書に失敗したため、Stage 4 の画像を完成画像にしました: {err}")
        synth, drawn = [], False
        for index, source in enumerate((Path(ref["path"]) for ref in roughs[:count]), start=1):
            target = stage_dir / f"{stem}_{index:02d}{source.suffix}"
            shutil.copyfile(source, target)
            synth.append(target)

    for index, image in enumerate(list(synth) if review else []):
        original_review = review(image)
        issues = original_review.reasons
        if not issues or not drawn:
            continue
        categories = {category for _, category in original_review.counts}
        methods = []
        if categories != {"左右反転"}:
            methods.append("redraw")
        if "左右反転" in categories:
            methods.append("side_edit")
        for attempt, method in enumerate(methods, 1):
            image = synth[index]
            side_edit = method == "side_edit"
            issues = original_review.side_reasons if side_edit else original_review.reasons
            if not issues or (side_edit and not original_review.complete):
                continue
            entry: dict[str, Any] = {"from": image.name, "reason": issues, "kept": image.name, "method": method}
            retries.append(entry)
            if side_edit:
                retry_generator = editor or generator
                retry_refs = [rough_reference(image, "部分修正する清書"), *[r for r in references if r.get("official")]]
                retry_refs[0]["required"] = True
                roles = "\n".join(f"参照{i}: {ref['role']}" for i, ref in enumerate(retry_refs, 1))
                retry_prompt = "\n".join([laterality.EDIT, roles, *issues])
            else:
                retry_generator = generator
                retry_refs = [*roughs, *references]
                findings = dict.fromkeys([*issues, *original_review.details])
                retry_prompt = RETRY_HEADER + "\n".join(f"- {issue}" for issue in findings) + "\n\n" + header + prompt
            suffix = "retry" if attempt == 1 else "side_retry"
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
            improved = candidate_review.improves(original_review)
            if side_edit:
                eligible = (improved and original_review.complete and vision is not None
                            and not any(category == "左右反転" for _, category in candidate_review.counts))
                comparison = (laterality.check_edit(image, redo, issues, vision, allow_mirror=allow_mirror)
                              if eligible else {"accepted": False})
                entry["side_edit_check"] = comparison
                improved = comparison["accepted"]
            if improved:
                synth[index] = redo
                entry["kept"] = redo.name
                original_review = candidate_review
            notes.append(f"やり直しの対象の指摘があったため清書をやり直しました（{image.name} → {redo.name}）。"
                         f"完成画像にしたのは {entry['kept']}。")

    exported: list[Path] = []
    selected: list[Path] = []
    if skip_canva:
        notes.append("Canva 仕上げは指定により省略しました。")
        selected = synth
    elif not canva.access_token():
        notes.append(f"Canva 仕上げは {canva.TOKEN_ENV} が未設定のため省略しました。")
        selected = synth
    else:
        for index, image in enumerate(synth):
            try:
                image_exports = canva.export_via_canva(image, stage_dir / "canva", title)
                exported += image_exports
                if image_exports:
                    selected.extend(image_exports)
                    continue
            except canva.CanvaLimitError as err:
                notes.append(f"{err}。残りの清書は元画像を使います。")
                selected.extend(synth[index:])
                break
            except ProviderError as err:
                notes.append(f"Canva 仕上げに失敗しました（{image.name}）: {err}")
            selected.append(image)
    for note in notes:
        print(f"[INFO] Stage 5: {note}")
    return {"synth": synth, "canva": exported, "all": selected, "notes": notes, "retries": retries}
