"""--tripo-check（完成画像を Tripo で 3D にして手足を確かめる）の回帰テスト。Tripo も Vision も呼ばない。

    python tests/test_tripo_check.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from PIL import Image

_ROOT = Path(__file__).resolve().parents[1]
for path in (_ROOT, Path(__file__).resolve().parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from src.tripo import structure  # noqa: E402
from src.utils import content_policy  # noqa: E402

# ガイドラインの禁止事項（生成前の判定など）は tests/test_content_policy.py で確かめる。ここでは上流に宣言が無い版として流す
content_policy.load = lambda: None
from test_pipeline import _OK, _FakeGenerator, _fake_vision, _run  # noqa: E402

_SPHERE = {"name_ja": "真球", "limbs": {"arms": "fold", "legs": "fold"}}


def _fake_build(calls):
    def build(image, out_dir):
        out_dir.mkdir(parents=True, exist_ok=True)
        preview = out_dir / f"{image.stem}_tripo.png"
        preview.write_bytes(b"\x89PNG\r\n\x1a\n")
        calls.append(image.name)
        return {"task_id": "task-1", "preview": preview}
    return build


def _with_tripo(vision, answer):
    """3D との見比べの問いにだけ ``answer`` を返し、ほかはパイプライン用の偽の Vision に渡す。"""
    asked = []

    def wrapped(text, images):
        if "3D モデルにして描画" in text:
            asked.append({"text": text, "labels": [label for label, _ in images]})
            return answer
        return vision(text, images)
    wrapped.asked = asked
    return wrapped


def test_tripo_check_records_limbs_outside_without_changing_the_result():
    calls, original = [], structure.build_3d
    structure.build_3d = _fake_build(calls)
    try:
        vision = _with_tripo(_fake_vision([_OK, _OK, _OK]), {"outside": ["球の下に足が 2 つ出ている"], "unclear": False})
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva"],
                                generate=_FakeGenerator(), vision=vision)
            (run_dir,) = Path(tmp).iterdir()
            meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
            preview = run_dir / "stage5_final" / "structure" / "mode04_NumberTales-57_01_tripo.png"
            assert preview.is_file()
    finally:
        structure.build_3d = original
    assert code == 0 and meta["status"] == "ok"      # 記録だけ。状態もやり直しも変えない
    assert calls == ["mode04_NumberTales-57_01.png"]
    found = meta["stages"]["stage5"]["structure"]["mode04_NumberTales-57_01.png"]
    assert found == {"skipped": False, "task_id": "task-1", "preview": "mode04_NumberTales-57_01_tripo.png",
                     "outside": ["球の下に足が 2 つ出ている"], "unclear": False}
    assert "球の下に足が 2 つ出ている" in out
    (asked,) = vision.asked
    assert asked["labels"] == ["1 枚目: イラスト", "2 枚目: 3D"]
    assert "腕は胴体へ収納" in asked["text"] and "脚は胴体へ収納" in asked["text"] and "イズナ" not in asked["text"]


def test_no_tripo_check_skips_the_task():
    calls, original = [], structure.build_3d
    structure.build_3d = _fake_build(calls)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = _run(["--badge", "57", "--mode", "4", "--out", tmp, "--skip-canva", "--no-tripo-check"],
                              generate=_FakeGenerator(), vision=_fake_vision([_OK, _OK, _OK]))
            (run_dir,) = Path(tmp).iterdir()
            meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    finally:
        structure.build_3d = original
    assert code == 0 and calls == [] and "structure" not in meta["stages"]["stage5"]


def test_check_skips_kept_limbs_and_survives_tripo_failures():
    def vision(text, images):
        raise AssertionError("呼ばれないはず")

    def broken(image, out_dir):
        raise RuntimeError("401 Unauthorized")

    with tempfile.TemporaryDirectory() as tmp:
        image, out_dir = Path(tmp) / "final.png", Path(tmp) / "structure"
        kept = structure.check(image, spec={"limbs": {"arms": "keep", "legs": "keep"}}, out_dir=out_dir,
                               vision=vision, build=broken)
        failed = structure.check(image, spec=_SPHERE, out_dir=out_dir, vision=vision, build=broken)
    assert kept["skipped"] is True and "収納・非表示の手足が無い" in kept["error"]
    assert failed["skipped"] is True and "401 Unauthorized" in failed["error"]


def test_dry_run_explains_that_quick_runs_skip_the_tripo_check():
    code, out, _ = _run(["--badge", "57", "--mode", "4", "--quick", "--tripo-check", "--dry-run"])
    assert code == 0 and "[INFO] Tripo: --quick では Tripo の構造検査を省きます" in out


def test_low_balance_skips_model_and_vision():
    from unittest.mock import AsyncMock, Mock, patch

    client = AsyncMock()
    client.get_balance.return_value.balance = 19
    client.get_balance.return_value.frozen = 10
    client.__aenter__.return_value = client
    vision = Mock()
    with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"TRIPO_API_KEY": "test-only"}), patch("tripo3d.TripoClient", return_value=client):
        result = structure.check(Path(tmp) / "final.png", spec=_SPHERE, out_dir=Path(tmp), vision=vision)
    assert result["skipped"] and "20" in result["error"]
    client.image_to_model.assert_not_awaited()
    vision.assert_not_called()


def test_frozen_credits_are_not_deducted_from_available_balance_twice():
    from unittest.mock import AsyncMock, patch
    from tripo3d import TaskStatus

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_balance.return_value.balance = 25
    client.get_balance.return_value.frozen = 10
    client.wait_for_task.return_value.status = TaskStatus.SUCCESS
    client.download_rendered_image.return_value = None
    with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"TRIPO_API_KEY": "test-only"}), patch("tripo3d.TripoClient", return_value=client):
        folder = Path(tmp)
        structure.build_3d(folder / "final.png", folder)
    client.image_to_model.assert_awaited_once()


def test_joint_42_58_uses_one_model_and_checks_each_selected_rough():
    from unittest.mock import patch

    calls, roughs = [], []
    base = _fake_vision([_OK, _OK])

    def inspect(prompt, images):
        if "3 枚目は対象1体の採用ラフ" in prompt:
            roughs.append(images[2][1])
            if len(roughs) == 1:
                return {"outside": ["手"], "unclear": False}
            return {}  # 58を判定できなかった場合も42の結果は残す
        return base(prompt, images)

    with tempfile.TemporaryDirectory() as tmp, patch.object(structure, "build_3d", _fake_build(calls)):
        code, out, _ = _run(["--joint=42:0,58:0", "--rough-count=1", "--out", tmp, "--skip-canva"],
                            generate=_FakeGenerator(), vision=inspect)
        assert code == 0, out
        (run_dir,) = Path(tmp).iterdir()
        report = json.loads((run_dir / "run_meta.json").read_text("utf-8"))["stages"]["stage5"]["structure"]
        entry = report["joint_01.png"]
    assert calls == ["joint_01.png"] and len(roughs) == 2
    assert "char_NumberTales-42_01" in roughs[0].parts and "char_NumberTales-58_02" in roughs[1].parts
    first, second = entry["members"].values()
    assert first["outside"] == ["手"] and second["skipped"] and entry["unclear"]


def test_joint_with_no_target_limbs_spends_no_credits():
    from unittest.mock import Mock

    build = Mock()
    kept = {"limbs": {"arms": "keep", "legs": "keep"}}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        report = structure.check_joint(path, [("42", kept, path), ("58", kept, path)], path, Mock(), build)
    assert report["skipped"] and len(report["members"]) == 2
    build.assert_not_called()



def _tripo_client(balance=25):
    from unittest.mock import AsyncMock
    from tripo3d import TaskStatus

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_balance.return_value.balance = balance
    client.image_to_model.return_value = "task-h31"
    client.wait_for_task.return_value.status = TaskStatus.SUCCESS
    return client


def test_build_3d_sends_h31_without_texture_or_orientation_and_saves_png():
    """#39: 廃止された v2.5 ではなく H3.1 を、テクスチャなし・向きの指定なしで送る。"""
    from unittest.mock import patch

    client = _tripo_client()

    async def download(task, out_dir):
        path = Path(out_dir) / "task-h31_rendered.webp"
        Image.new("RGB", (4, 4)).save(path, "WEBP")
        return str(path)
    client.download_rendered_image.side_effect = download
    with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"TRIPO_API_KEY": "test-only"}), \
            patch("tripo3d.TripoClient", return_value=client):
        folder = Path(tmp)
        made = structure.build_3d(folder / "final.png", folder / "structure")
        assert made["preview"].name == "final_tripo.png" and made["preview"].is_file()
        assert not list((folder / "structure").glob("*.webp"))
    assert structure.MODEL == "v3.1-20260211"
    (args, kwargs), = [(c.args, c.kwargs) for c in client.image_to_model.await_args_list]
    assert kwargs == {"model_version": "v3.1-20260211", "texture": False, "pbr": False}


def test_retired_model_timeout_and_missing_preview_keep_the_final_image():
    """#39: 400/2015・タイムアウト・プレビュー欠落は、単体も合同も未確認（skipped）にして完成画像を残す。"""
    from unittest.mock import Mock, patch
    from tripo3d.exceptions import TripoAPIError, TripoPollTimeoutError

    def retired(client):
        client.image_to_model.side_effect = TripoAPIError(
            2015, "model version deprecated https://signed.example/x?Signature=secret")

    def timeout(client):
        client.wait_for_task.side_effect = TripoPollTimeoutError("task-h31", 600)

    def no_preview(client):
        client.download_rendered_image.return_value = None

    for name, break_it, expected in (("retired", retired, "2015"), ("timeout", timeout, "600"),
                                     ("no_preview", no_preview, "プレビュー画像を返しませんでした")):
        client = _tripo_client()
        break_it(client)
        vision = Mock()
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"TRIPO_API_KEY": "test-only"}), \
                patch("tripo3d.TripoClient", return_value=client):
            folder = Path(tmp)
            image = folder / "final.png"
            Image.new("RGB", (4, 4)).save(image)
            solo = structure.check(image, spec=_SPHERE, out_dir=folder / "structure", vision=vision)
            joint = structure.check_joint(image, [("42", _SPHERE, image), ("58", _SPHERE, image)],
                                          folder / "structure", vision)
            assert image.is_file(), name
        for report in (solo, joint, *joint["members"].values()):
            assert report["skipped"] is True and expected in report["error"], (name, report)
        text = json.dumps([solo, joint], ensure_ascii=False)
        assert "https://" not in text and "Signature" not in text and "test-only" not in text, name
        vision.assert_not_called()


if __name__ == "__main__":
    from _runner import run_module_tests

    run_module_tests(globals())
