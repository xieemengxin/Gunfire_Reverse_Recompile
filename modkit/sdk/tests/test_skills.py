# modkit/skills/ 的一致性检查：前言、链接与引用的路径、引用的 CLI 子命令、号段表与 SDK 常量、fx 索引与运行时、
# 游戏内脚本能被游戏的 3.6 编译器编过、.claude/skills 软链接、gfmod skills install。
import argparse
import ast
import os
import re
import subprocess
import sys

import pytest

from gfmod_sdk import build as B, cli, effects as E, skills as SK

MODKIT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
REPO = os.path.dirname(MODKIT)
ROOT = os.path.join(MODKIT, "skills")
NAMES = sorted(n for n in os.listdir(ROOT) if os.path.isfile(os.path.join(ROOT, n, "SKILL.md")))
COMPILER = os.path.join(REPO, "tools", "m1logic_compile_custom_pyc.py")


def text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def md_files(name):
    d = os.path.join(ROOT, name)
    out = [os.path.join(d, "SKILL.md")]
    ref = os.path.join(d, "reference")
    if os.path.isdir(ref):
        out += [os.path.join(ref, f) for f in sorted(os.listdir(ref)) if f.endswith(".md")]
    return out


def all_md():
    return [p for n in NAMES for p in md_files(n)] + [os.path.join(REPO, "AGENTS.md")]


def scripts(name):
    d = os.path.join(ROOT, name, "scripts")
    return [os.path.join(d, f) for f in sorted(os.listdir(d))] if os.path.isdir(d) else []


def is_host_tool(path):
    with open(path, encoding="utf-8") as f:
        return f.readline().startswith("#!")


def game_scripts():
    return [p for n in NAMES for p in scripts(n) if p.endswith(".py") and not is_host_tool(p)]


def test_expected_skills_present():
    assert NAMES == ["gfmod-csharp", "gfmod-debug", "gfmod-effects", "gfmod-hero", "gfmod-level", "gfmod-modeling", "gfmod-monster", "gfmod-platform-dev",
                     "gfmod-skill", "gfmod-ui", "gfmod-weapon", "gfmod-workflow"]


@pytest.mark.parametrize("name", NAMES)
def test_front_matter(name):
    path = os.path.join(ROOT, name, "SKILL.md")
    fm = SK.read_front_matter(path)
    assert set(fm) == {"name", "description"}
    assert fm["name"] == name
    assert 40 <= len(fm["description"]) <= 1024
    assert ": " not in fm["description"] and not fm["description"].startswith(("'", '"', "[", "{", "&", "*", "!", "|", ">", "%", "@", "`"))
    yaml = pytest.importorskip("yaml")
    assert yaml.safe_load(re.match(r"---\n(.*?)\n---\n", text(path), re.S).group(1)) == fm     # 也是合法 YAML


@pytest.mark.parametrize("name", NAMES)
def test_skill_body_is_short(name):
    assert len(text(os.path.join(ROOT, name, "SKILL.md")).splitlines()) <= 300


LINK = re.compile(r"\]\(([^)\s]+)\)")


@pytest.mark.parametrize("path", all_md(), ids=lambda p: os.path.relpath(p, REPO))
def test_relative_links_exist(path):
    bad = []
    for target in LINK.findall(text(path)):
        if re.match(r"^[a-z]+://", target) or target.startswith("#"):
            continue
        full = os.path.normpath(os.path.join(os.path.dirname(path), target.split("#")[0]))
        if not os.path.exists(full):
            bad.append(target)
    assert bad == []


CODE = re.compile(r"`([^`\n]+)`|```[a-z]*\n(.*?)```", re.S)
REPO_PATH = re.compile(r"(?<![\w/.-])(modkit/[\w./-]+|tools/m1logic[\w./-]+|scripts/[\w.-]+|reference/[\w.-]+)")


@pytest.mark.parametrize("path", all_md(), ids=lambda p: os.path.relpath(p, REPO))
def test_paths_in_code_exist(path):
    # 代码里写的仓库路径（modkit/…、tools/m1logic…）与本 skill 的 scripts/、reference/ 都要存在（含占位符 <…>、通配与 build 产物的跳过）
    bad = []
    base = os.path.dirname(path)
    skill_dir = base if os.path.basename(base) != "reference" else os.path.dirname(base)
    for m in CODE.finditer(text(path)):
        chunk = m.group(1) or m.group(2) or ""
        for p in REPO_PATH.findall(chunk):
            p = p.rstrip(".,;:)")
            if "<" in p or "*" in p or p.endswith("/build") or "/build/" in p or "/dev/build" in p:
                continue
            full = os.path.join(skill_dir, p) if p.startswith(("scripts/", "reference/")) else os.path.join(REPO, p)
            if not os.path.exists(full):
                bad.append(p)
    assert bad == []


def subcommands():
    p = cli.make_parser()
    sub = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
    out = {}
    for name, sp in sub.choices.items():
        nested = [a for a in sp._actions if isinstance(a, argparse._SubParsersAction)]
        out[name] = set(nested[0].choices) if nested else None
    return out


GFMOD_CMD = re.compile(r"(?:^|(?<=[\s/`(]))(?<!from )(?<!import )gfmod ([a-z][a-z-]*)(?: ([a-z][a-z-]*))?", re.M)


@pytest.mark.parametrize("path", all_md(), ids=lambda p: os.path.relpath(p, REPO))
def test_referenced_cli_subcommands_exist(path):
    cmds = subcommands()
    bad = []
    for m in CODE.finditer(text(path)):
        chunk = m.group(1) or m.group(2) or ""
        for top, second in GFMOD_CMD.findall(chunk):
            if top not in cmds:
                bad.append(top)
            elif cmds[top] is not None and second and second not in cmds[top]:
                bad.append("%s %s" % (top, second))
    assert bad == []


def test_cli_has_skills_and_run_args():
    cmds = subcommands()
    assert cmds["skills"] == {"install", "list"} and {"weapon", "monster", "hand", "level"} <= cmds["export"]


def test_ids_table_matches_sdk_constants():
    doc = text(os.path.join(ROOT, "gfmod-workflow", "reference", "ids.md"))
    mods = {"build": B, "effects": E}
    rows = [l for l in doc.splitlines() if l.startswith("| ") and "`build." in l or "`effects." in l]
    assert len(rows) >= 11
    for row in rows:
        mod, const = re.search(r"`(build|effects)\.([A-Z_]+)`", row).groups()
        lo, hi = getattr(mods[mod], const)
        assert ("%d–%d" % (lo, hi)) in row, (const, row)


FX_INTERNAL = {"ctrl_of", "plan_control", "stun_start", "check_args", "message", "immune_reason", "knock_immune_reason", "check_knock_args",
               "falloff_factor", "check_hit_others", "is_hero", "hero_immune_reason", "arc", "stun_immune_reason", "stun_message", "untargetable_end"}


def test_fx_index_covers_runtime():
    tree = ast.parse(text(os.path.join(MODKIT, "runtime", "gfmod", "_fx.py")))
    public = {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")}
    doc = text(os.path.join(ROOT, "gfmod-effects", "reference", "fx_index.md"))
    listed = set(re.findall(r"(?:^\| |/ )`([a-z_]+)\(", doc, re.M))
    assert listed - public == set()                       # 索引里的都是真函数
    assert public - listed - FX_INTERNAL == set()        # 公开函数要么在索引里，要么登记为内部辅助
    assert FX_INTERNAL <= public


def test_effects_event_list_matches_sdk():
    doc = text(os.path.join(ROOT, "gfmod-effects", "SKILL.md"))
    line = next(l for l in doc.splitlines() if "**事件词表**" in l)
    i = doc.index(line)
    para = doc[i:doc.index("\n- ", i + 1)]
    listed = set(re.findall(r"`([a-z_]+)`", para.split("游戏没有")[0]))
    assert listed == set(E.EVENT_NAMES)


@pytest.mark.parametrize("path", game_scripts(), ids=os.path.basename)
def test_game_scripts_text_open_has_encoding_and_header(path):
    src = text(path)
    assert re.search(r"gfmod run modkit/skills/[\w-]+/scripts/%s" % re.escape(os.path.basename(path)), src), "文件头要写 gfmod run 的用法"
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "open":
            mode = n.args[1].value if len(n.args) > 1 and isinstance(n.args[1], ast.Constant) else "r"
            assert "b" in mode or any(k.arg == "encoding" for k in n.keywords), n.lineno


def test_game_scripts_compile_with_game_compiler(tmp_path):
    compiler = os.path.join(REPO, "tools", "m1logic_python3.6_macos")
    if not (os.path.exists(COMPILER) and os.path.exists(compiler) and sys.platform == "darwin"):
        pytest.skip("游戏的 3.6 编译器只在 macOS 开发机上")
    src = tmp_path / "src"
    src.mkdir()
    for p in game_scripts():
        (src / ("%s__%s" % (os.path.basename(os.path.dirname(os.path.dirname(p))), os.path.basename(p)))).write_bytes(open(p, "rb").read())
    r = subprocess.run([sys.executable, COMPILER, "--src", str(src), "--out", str(tmp_path / "out"), "--quiet", "--keep-going"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    assert "failed=0" in r.stdout and "compiled=%d" % len(game_scripts()) in r.stdout, r.stdout


def test_game_scripts_that_take_args_use_arg():
    for name in ("add_state.py", "grant_passive.py", "grant_awaken.py", "drop_weapon.py", "check_monster.py", "spawn_monster.py"):
        p = next(p for p in game_scripts() if os.path.basename(p) == name)
        assert re.search(r"= arg\(0, ", text(p)), name


@pytest.mark.parametrize("path", [p for n in NAMES for p in scripts(n) if p.endswith(".py") and is_host_tool(p)], ids=os.path.basename)
def test_host_tools_show_help(path):
    r = subprocess.run([sys.executable, path, "--help"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("path", [p for n in NAMES for p in scripts(n) if p.endswith(".sh")], ids=os.path.basename)
def test_shell_scripts_parse_and_are_executable(path):
    assert subprocess.run(["bash", "-n", path]).returncode == 0
    assert os.access(path, os.X_OK)


def test_claude_skills_links_point_at_every_skill():
    d = os.path.join(REPO, ".claude", "skills")
    for n in NAMES:
        link = os.path.join(d, n)
        assert os.path.islink(link) and not os.path.isabs(os.readlink(link)), n
        assert os.path.samefile(link, os.path.join(ROOT, n))


def test_agents_md_lists_every_skill():
    doc = text(os.path.join(REPO, "AGENTS.md"))
    for n in NAMES:
        assert "modkit/skills/%s/SKILL.md" % n in doc


def test_check_log_verdicts(tmp_path):
    tool = os.path.join(ROOT, "gfmod-workflow", "scripts", "check_log.py")
    run = lambda: subprocess.run([sys.executable, tool, "--dir", str(tmp_path), "--mods", "mymod"], stdout=subprocess.PIPE, universal_newlines=True)
    assert run().returncode == 2                                            # 还没有回报
    (tmp_path / "report.json").write_text('{"ok": true, "mods": ["mymod"]}', encoding="utf-8")
    (tmp_path / "LogOutput.log").write_text("[Message:GFMod Loader] ok\nGFDIAG res-miss path=x owner=othermod via=a\n", encoding="utf-8")
    (tmp_path / "runtime.log").write_text("boot ok=True\n", encoding="utf-8")
    r = run()
    assert r.returncode == 0 and "通过" in r.stdout                         # 别的 mod 的 res-miss 不算
    (tmp_path / "LogOutput.log").write_text("PATCHFAIL X: y\nGFDIAG res-miss path=p owner=mymod via=a\n", encoding="gbk")
    r = run()
    assert r.returncode == 1 and "PATCHFAIL" in r.stdout and "res-miss" in r.stdout
    (tmp_path / "report.json").write_text('{"ok": false, "stage": "boot", "error": "Traceback\\nValueError: 号被占用"}', encoding="utf-8")
    assert "号被占用" in run().stdout


def test_skills_install(tmp_path, capsys):
    target = tmp_path / "proj"
    target.mkdir()
    (target / "AGENTS.md").write_text("# 我的项目\n\n自己的说明。\n", encoding="utf-8")
    assert cli.main(["skills", "install", str(target), "--agent", "claude"]) == 0
    assert sorted(os.listdir(target / ".claude" / "skills")) == NAMES
    assert (target / ".claude" / "skills" / "gfmod-workflow" / "scripts" / "deploy.sh").is_file()
    assert not list((target / ".claude" / "skills").rglob("__pycache__"))
    assert "gfmod-skills" not in (target / "AGENTS.md").read_text(encoding="utf-8")       # claude：不动 AGENTS.md
    assert cli.main(["skills", "install", str(target)]) == 0                              # 缺省 all
    a1 = (target / "AGENTS.md").read_text(encoding="utf-8")
    assert a1.startswith("# 我的项目\n\n自己的说明。\n") and SK.BEGIN in a1 and SK.END in a1
    for n in NAMES:
        assert ".claude/skills/%s/SKILL.md" % n in a1
    (target / "AGENTS.md").write_text(a1 + "\n后来加的一行\n", encoding="utf-8")
    assert cli.main(["skills", "install", str(target), "--agent", "codex"]) == 0          # 再装：只替换那一段
    a2 = (target / "AGENTS.md").read_text(encoding="utf-8")
    assert a2.count(SK.BEGIN) == 1 and a2.endswith("后来加的一行\n") and a2.startswith("# 我的项目")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    assert cli.main(["skills", "install", str(fresh), "--agent", "all"]) == 0
    assert (fresh / "AGENTS.md").read_text(encoding="utf-8").startswith(SK.BEGIN)
    assert cli.main(["skills", "install", str(tmp_path / "missing")]) == 1
    assert cli.main(["skills", "list"]) == 0
    assert "gfmod-hero" in capsys.readouterr().out
