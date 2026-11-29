"""gfmod skills：把 modkit/skills/ 下的 agent skills 装进一个项目。
- 复制到 <项目>/.claude/skills/<名字>/（Claude Code 从这里发现 skill）；同名目录整个替换，别的 skill 不动。
- --agent codex / all：在 <项目>/AGENTS.md 里写一段指向这些 SKILL.md 的说明（读 AGENTS.md 的代理按任务去读对应的 SKILL.md）；
  这一段夹在标记行之间，重复安装只替换这一段，文件里其余内容原样保留。"""
import os
import re
import shutil

from .errors import BuildError

BEGIN = "<!-- gfmod-skills:begin -->"
END = "<!-- gfmod-skills:end -->"
AGENTS = ("claude", "codex", "all")


def skills_root():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "skills"))


def read_front_matter(path):
    """SKILL.md 的 YAML 前言 -> {键: 值}（只认单行的 键: 值，skill 前言只用这一种）。没有前言抛 BuildError。"""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        raise BuildError("%s 没有 YAML 前言（--- 之间的 name / description）" % path)
    out = {}
    for line in m.group(1).split("\n"):
        if not line.strip():
            continue
        k, sep, v = line.partition(":")
        if not sep:
            raise BuildError("%s 的前言行不是 键: 值：%r" % (path, line))
        out[k.strip()] = v.strip()
    return out


def list_skills(root=None):
    """-> [(名字, 描述, 目录)]，按名字排序。"""
    root = root or skills_root()
    if not os.path.isdir(root):
        raise BuildError("找不到 skills 目录 %s" % root)
    out = []
    for name in sorted(os.listdir(root)):
        d = os.path.join(root, name)
        md = os.path.join(d, "SKILL.md")
        if os.path.isdir(d) and os.path.isfile(md):
            fm = read_front_matter(md)
            out.append((fm.get("name", name), fm.get("description", ""), d))
    if not out:
        raise BuildError("%s 下没有 skill" % root)
    return out


def agents_block(skills, rel_dir=".claude/skills"):
    lines = [BEGIN, "## GFMod skills", "",
             "做 GFMod 相关的事时，先按任务读对应的 SKILL.md（再按里面的链接读参考文件），照它的规则做：", ""]
    for name, desc, _ in skills:
        lines.append("- `%s/%s/SKILL.md` — %s" % (rel_dir, name, desc))
    lines += ["", "（由 `gfmod skills install` 生成；重新安装会替换这一段。）", END]
    return "\n".join(lines) + "\n"


def update_agents_md(path, block):
    old = ""
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
    if BEGIN in old and END in old:
        head, _, rest = old.partition(BEGIN)
        _, _, tail = rest.partition(END)
        new = head + block.rstrip("\n") + tail
    else:
        new = old + ("\n" if old and not old.endswith("\n") else "") + ("\n" if old else "") + block
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)


def _ignore(_dir, names):
    return [n for n in names if n == "__pycache__" or n.endswith(".pyc") or n == ".DS_Store"]


def install(target, agent="all", root=None):
    """-> (复制到的目录, 装了哪些 skill, 改过的 AGENTS.md 或 None)。"""
    if agent not in AGENTS:
        raise BuildError("--agent 只能是 %s" % " / ".join(AGENTS))
    if not os.path.isdir(target):
        raise BuildError("目标项目目录不存在：%s" % target)
    skills = list_skills(root)
    dest_root = os.path.join(target, ".claude", "skills")
    os.makedirs(dest_root, exist_ok=True)
    for name, _, src in skills:
        dest = os.path.join(dest_root, name)
        if os.path.islink(dest) or os.path.isfile(dest):
            os.remove(dest)
        elif os.path.isdir(dest):
            shutil.rmtree(dest)
        shutil.copytree(src, dest, ignore=_ignore)
    agents_md = None
    if agent in ("codex", "all"):
        agents_md = os.path.join(target, "AGENTS.md")
        update_agents_md(agents_md, agents_block(skills))
    return dest_root, [s[0] for s in skills], agents_md
