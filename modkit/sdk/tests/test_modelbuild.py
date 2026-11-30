import pytest

from gfmod_sdk import cli, modelbuild, skeleton
from gfmod_sdk.errors import BuildError


def test_build_model_cli_delegates_without_running_unity_in_the_parser(monkeypatch, capsys):
    called = []
    def build(*args, **kwargs):
        called.append((args, kwargs))
        return {"output": "out", "work": "work", "views": ["fpp"], "prepared": True}
    monkeypatch.setattr(modelbuild, "build_model", build)
    assert cli.main(["build-model", "assets/source", "-o", "out", "--career", "599", "--hero-sid", "599", "--name", "avatar", "--prepare-only"]) == 0
    assert called == [(("assets/source", "out"), {"name": "avatar", "career": 599, "hero_sid": 599, "blender": None, "prepare_only": True})]
    assert "准备完毕" in capsys.readouterr().out


def test_build_model_cli_reports_input_error(monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise BuildError("skeleton.map.r_hand 缺失")
    monkeypatch.setattr(modelbuild, "build_model", fail)
    assert cli.main(["build-model", "source", "-o", "out"]) == 1
    assert "skeleton.map.r_hand" in capsys.readouterr().err


def test_separate_view_sources_and_build_descriptions_are_source_only(tmp_path):
    for file in ("body.fbx", "arms.fbx", "hand.json"):
        (tmp_path / file).write_text("source", encoding="utf-8")
    doc = {"skeleton": {"source": "body.fbx"}, "fpp": {"mode": "rebind", "source": "arms.fbx", "build": "hand.json"}}
    result = skeleton.parse(doc, model_dir=str(tmp_path))
    assert result["fpp"]["source"] == "arms.fbx" and result["fpp"]["build"] == "hand.json"
    doc["fpp"]["source"] = "../elsewhere.fbx"
    with pytest.raises(skeleton.SkeletonError, match="fpp.source"):
        skeleton.parse(doc, model_dir=str(tmp_path))
