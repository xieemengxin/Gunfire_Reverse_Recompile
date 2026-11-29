"""gfmod export hand：只验证 CLI 接线（导出本身的测试在 modkit/assets/tests/test_hand.py）。"""
import os

from gfmod_sdk import cli


def test_export_hand_command(tmp_path, monkeypatch, capsys):
    calls, asked = [], []

    class FakeEH:
        @staticmethod
        def run(model, out, index_path, cache):
            calls.append((model, out, index_path, cache))
            os.makedirs(out, exist_ok=True)
            open(os.path.join(out, "skeleton.json"), "w").write("{}")
            return 0

    class FakePaths:
        INDEX_PATH = "IDX"
        CACHE_DIR = "CACHE"

    monkeypatch.setattr(cli, "_load_gfassets", lambda what="weapon": (asked.append(what), (FakeEH, FakePaths))[1])
    out = tmp_path / "hand101"
    assert cli.main(["export", "hand", "101", "-o", str(out)]) == 0
    assert asked == ["hand"] and calls == [("101", str(out), "IDX", "CACHE")]
    text = capsys.readouterr().out
    assert "skeleton.json" in text and "blender_skeleton.py" in text
    assert cli.main(["export", "hand", "101", "-o", str(out)]) == 1        # 非空目录拒绝覆盖
    assert len(calls) == 1
