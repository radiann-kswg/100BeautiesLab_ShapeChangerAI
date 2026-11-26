"""左右反転を指摘された絵の部分修正と、元の構図を保ったかの比較。"""
from pathlib import Path

from .design_reference import Vision
from ..utils.provider import ProviderError


PREFIXES = ("左右反転:", "左右反転：")
INSPECT = (
    "片側の特徴が設定と逆なら violations に「左右反転: 部位、本人の正しい側、"
    "この絵の向き、現在の画面位置→正しい画面位置」を書く。耳は設定画と部位の指定を照合し、"
    "左右を特定できなければ断定しない。番号の鏡文字は「番号:」で報告する。"
)
EDIT = (
    "修正対象を起点に、指摘された部位だけ元の画面位置から消して正しい位置に一つ描く。"
    "正面・斜め前では本人の右は画面の左、背面では逆。複数の姿では姿ごとに向きを確かめる。"
    "設定画で耳の特徴と側を照合する。画面全体・顔・尾・背景・ほかの人物を反転しない。"
    "番号の文字は元の向きに読めるようにする。"
)


def check_edit(original: Path, candidate: Path, issues: list[str], vision: Vision, *, allow_mirror: bool) -> dict:
    composition = (
        "単体では、全体の鏡写しに伴う構図・尾の並び・顔の向きの反転は rest_preserved の減点にしない。"
        if allow_mirror else
        "合同や複数の姿では、構図・人物・各姿の並びと向きも rest_preserved で確認する。"
    )
    prompt = ("左右の部分修正の比較。画像1は元の絵、画像2は候補。指摘は " + " / ".join(issues)
              + "。sides_correct は指摘部位がすべて本人の正しい側にあるか。"
              "whole_mirrored は画像全体が鏡写しになったか。判別できない場合は null。"
              "text_preserved は元の番号・文字が同じ内容で正しい向きに読め、鏡文字がないか。"
              "両画像とも文字がない場合は true。rest_preserved は顔立ち・衣装など指摘部位以外の特徴が保たれたか。"
              + composition + " 各項目を独立して判定し、不明は null。"
              ' JSON で sides_correct, whole_mirrored, text_preserved, rest_preserved を返す。')
    try:
        result = vision(prompt, [("元の絵", original), ("修正候補", candidate)])
    except ProviderError as err:
        return {"accepted": False, "error": str(err)}
    if not isinstance(result, dict):
        return {"accepted": False, "error": "画像比較の回答を読み取れません。"}
    checks = {key: result.get(key) for key in ("sides_correct", "whole_mirrored", "text_preserved", "rest_preserved")}
    accepted = (checks["sides_correct"] is True and checks["text_preserved"] is True
                and checks["rest_preserved"] is True and (allow_mirror or checks["whole_mirrored"] is False))
    return {"accepted": accepted, **checks}
