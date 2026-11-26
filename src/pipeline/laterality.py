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


def check_edit(original: Path, candidate: Path, issues: list[str], vision: Vision) -> dict:
    prompt = ("左右の部分修正の比較。画像1は元の絵、画像2は候補。指摘は " + " / ".join(issues)
              + "。指摘部位が正しい側へ移ったか、対象外の構図・尾・人物などが全体反転せず保たれ、"
              "元の番号が正しい向きで読め、新たな破綻がないかを比較する。確認できた項目だけ true。"
              ' JSON {"sides_correct": true/false, "rest_preserved": true/false} を返す。')
    try:
        result = vision(prompt, [("元の絵", original), ("修正候補", candidate)])
    except ProviderError as err:
        return {"accepted": False, "error": str(err)}
    if not isinstance(result, dict):
        return {"accepted": False, "error": "画像比較の回答を読み取れません。"}
    return {"accepted": result.get("sides_correct") is True and result.get("rest_preserved") is True,
            "sides_correct": result.get("sides_correct"), "rest_preserved": result.get("rest_preserved")}
