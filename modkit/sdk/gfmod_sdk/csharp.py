"""mod 的 C# 插件（docs/csharp_plugins.md）的 SDK 一侧：
  * mod.json 的 csharp 段校验（与加载器 loader/CSharpPlugins.cs 的 CsharpRules 同一套规则：程序集名、与平台同名的拒绝、csharp/ 下只放登记的程序集）；
  * gfmod build 把 csharp/*.dll 复制进产物、核对 node.Custom 的名字都在 csharp.nodes 里；
  * gfmod new --csharp 的插件模板工程；gfmod sdk-refs 收集编译用的引用程序集；gfmod csharp-reload 开发期重载；gfmod csharp-check 被裁剪方法检查。
"""
import json
import os
import re
import shutil
import subprocess
import time

from .errors import BuildError

DIR = "csharp"
MIN_LOADER = "0.2.0"          # 与 CsharpRules.MinCsharpLoader 同值
ASM_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*\.dll$")
NODE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
# 与 loader/CSharpPlugins.cs 的 ReservedExact / ReservedPrefix 同值（tests/test_csharp.py 核对）
RESERVED_EXACT = (
    "GFMod.Loader", "GFMod.Api", "GFMod.DevConsole", "0Harmony", "Assembly-CSharp", "Assembly-CSharp-firstpass", "mscorlib", "netstandard", "System",
    "Newtonsoft.Json", "SemanticVersioning", "Iced", "Cpp2IL.Core", "LibCpp2IL", "Disarm", "StableNameDotNet", "WasmDisassembler", "Gee.External.Capstone",
)
RESERVED_PREFIX = (
    "GFMod.", "BepInEx", "Il2Cpp", "UnityEngine", "Unity.", "Mono.", "MonoMod", "System.", "Microsoft.", "AsmResolver", "AssetRipper", "Sirenix", "DOTween", "TMPro",
)

HERE = os.path.dirname(os.path.abspath(__file__))
MODKIT = os.path.dirname(os.path.dirname(HERE))


def reserved(name):
    """与平台同名返回原因，否则 None。"""
    low = name.lower()
    for r in RESERVED_EXACT:
        if low == r.lower():
            return "'%s' 是平台 / 游戏 / 运行时自带的程序集名" % name
    for p in RESERVED_PREFIX:
        if low.startswith(p.lower()):
            return "'%s' 以 %s 开头（这个前缀留给平台 / BepInEx / interop / 运行时）" % (name, p)
    return None


def assembly_name(path):
    """读 .NET 程序集的简单名（元数据 Assembly 表的 Name；dotnet_meta.py，纯标准库），不是 .NET 程序集抛 BuildError。"""
    from .dotnet_meta import Metadata, MetadataError
    try:
        with open(path, "rb") as f:
            return Metadata(f.read()).assembly_name()
    except (MetadataError, OSError) as e:
        raise BuildError("%s 不是 .NET 程序集（%s）" % (path, e))


def check(meta, src_dir):
    """校验 mod.json 的 csharp 段并核对 src_dir/csharp/。返回规范化后的 dict（没有 csharp 段返回 None）。"""
    cs_dir = os.path.join(str(src_dir), DIR)
    files = []
    if os.path.isdir(cs_dir):
        for root, _dirs, names in os.walk(cs_dir):
            for n in names:
                files.append(os.path.relpath(os.path.join(root, n), cs_dir).replace(os.sep, "/"))
    spec = meta.get("csharp")
    if spec is None:
        dlls = [f for f in files if f.lower().endswith(".dll")]
        if dlls:
            raise BuildError("csharp/ 下有程序集（%s），但 mod.json 没有 csharp 段（\"csharp\": {\"assemblies\": [...]}）" % ", ".join(sorted(dlls)[:5]))
        return None
    if not isinstance(spec, dict):
        raise BuildError("mod.json: csharp 必须是对象 {\"assemblies\": [...], \"nodes\": [...], \"min_loader\": \"x.y\"}")
    for k in spec:
        if k not in ("assemblies", "nodes", "min_loader"):
            raise BuildError("mod.json: csharp 没有键 %r（可用 assemblies / nodes / min_loader）" % k)
    asms = spec.get("assemblies") or []
    nodes = spec.get("nodes") or []
    if not isinstance(asms, list) or not all(isinstance(a, str) for a in asms) or not asms:
        raise BuildError("mod.json: csharp.assemblies 必须是非空的文件名列表（csharp/ 下的 .dll）")
    if not isinstance(nodes, list) or not all(isinstance(n, str) for n in nodes):
        raise BuildError("mod.json: csharp.nodes 必须是字符串列表")
    if len(set(a.lower() for a in asms)) != len(asms) or len(set(nodes)) != len(nodes):
        raise BuildError("mod.json: csharp.assemblies / csharp.nodes 有重复")
    for n in nodes:
        if not NODE_RE.match(n):
            raise BuildError("mod.json: csharp.nodes 的 %r 必须匹配 ^[a-z][a-z0-9_]*$" % n)
    min_loader = spec.get("min_loader", MIN_LOADER)
    if not isinstance(min_loader, str) or not re.match(r"^\d+(\.\d+)*$", min_loader):
        raise BuildError("mod.json: csharp.min_loader 必须是点分数字版本，如 \"%s\"" % MIN_LOADER)
    names = {}
    for a in asms:
        if not ASM_RE.match(a):
            raise BuildError("mod.json: csharp.assemblies 的 %r 必须是 csharp/ 下的 .dll 文件名（不带目录）" % a)
        full = os.path.join(cs_dir, a)
        if not os.path.isfile(full):
            raise BuildError("csharp.assemblies 登记的 csharp/%s 不存在（先 dotnet build 插件工程，产物输出到 csharp/）" % a)
        simple = assembly_name(full)
        if simple != a[:-4]:
            raise BuildError("csharp/%s 的程序集名是 %r，文件名必须与它一致（%s.dll）" % (a, simple, simple))
        why = reserved(simple)
        if why:
            raise BuildError("csharp/%s：不能携带与平台同名的程序集——%s（插件只引用平台提供的那一份，构建时设 Private=false）" % (a, why))
        names[a] = simple
    extra = sorted(f for f in files if f.lower() not in set(x.lower() for x in asms))
    if extra:
        raise BuildError("csharp/ 里只能放 csharp.assemblies 登记的程序集，多出 %s（.pdb / 依赖的平台程序集不要放进来）" % ", ".join(extra[:5]))
    return {"assemblies": list(asms), "nodes": list(nodes), "min_loader": min_loader, "names": names}


def obfuscation_hits(cs_dir, assemblies):
    """对 csharp/ 下的程序集做混淆检测（obfuscation.py，规则在 data/csharp_obfuscation_rules.json）。返回 [(文件名, [(规则, 说明, 证据)])]，只列命中的。"""
    from . import obfuscation
    rules = obfuscation.load_rules()
    out = []
    for a in assemblies:
        hits = obfuscation.check(os.path.join(cs_dir, a), rules)
        if hits:
            out.append((a, hits))
    return out


SOURCE_EXT = (".cs", ".csproj", ".props", ".targets")
_SKIP_DIRS = {"obj", "bin", "build", DIR, ".git", ".vs", "node_modules"}


def stale_assemblies(src_dir, assemblies):
    """csharp/*.dll 比 mod 目录里的插件工程源码（*.cs / *.csproj / *.props / *.targets，跳过 obj、bin、build、csharp）旧的列表：[(程序集, 最新的源文件相对路径)]。
    gfmod build 只复制现成的 dll，不会替你编译——源码改了没重新 dotnet build，装进去的就是旧插件。"""
    newest, newest_path = 0.0, None
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        for f in files:
            if f.endswith(SOURCE_EXT):
                p = os.path.join(root, f)
                try:
                    m = os.path.getmtime(p)
                except OSError:
                    continue
                if m > newest:
                    newest, newest_path = m, p
    if newest_path is None:
        return []
    out = []
    for a in assemblies:
        dll = os.path.join(src_dir, DIR, a)
        try:
            if os.path.getmtime(dll) < newest:
                out.append((a, os.path.relpath(newest_path, src_dir).replace(os.sep, "/")))
        except OSError:
            continue
    return out


def obfuscation_report(found):
    lines = []
    for a, hits in found:
        for rid, desc, ev in hits:
            lines.append("  csharp/%s：[%s] %s（%s）" % (a, rid, desc, ev))
    return "\n".join(lines)


def check_custom_nodes(mod_id, spec, decls):
    """@skill 里 node.Custom 的名字都要在 csharp.nodes 里；登记了却没有技能用的只提示。"""
    used = []
    for d in decls:
        if d.get("kind") != "skill":
            continue
        for n in d.get("nodes") or ():
            if n.get("kind") == "Custom":
                used.append((d, n))
    declared = set((spec or {}).get("nodes") or ())
    for d, n in used:
        if spec is None:
            raise BuildError("%s:%s: skill %s 的节点 %s 用了 node.Custom(%r)，但 mod.json 没有 csharp 段（自定义节点由本 mod 的 C# 插件实现）"
                             % (d.get("rel"), n.get("lineno"), d["sid"], n["name"], n["custom"]))
        if n["custom"] not in declared:
            raise BuildError("%s:%s: skill %s 的节点 %s 用了 node.Custom(%r)，但它不在 mod.json 的 csharp.nodes 里（登记的：%s）"
                             % (d.get("rel"), n.get("lineno"), d["sid"], n["name"], n["custom"], ", ".join(sorted(declared)) or "无"))
    return sorted(set(n["custom"] for _, n in used))


# ---- gfmod new --csharp ----
CSPROJ = '''<Project Sdk="Microsoft.NET.Sdk">
  <!-- %(id)s 的 C# 插件（docs/csharp_plugins.md）。dotnet build 的产物直接输出到 mod 的 csharp/（gfmod build 再把它复制进构建产物）。
       引用程序集由 gfmod sdk-refs <目录> 在你自己的机器上生成（interop 是从你本机的游戏生成的，不要分发）；
       位置用 -p:GFModRefs=<目录> 或环境变量 GFMOD_REFS 指定，缺省 ../../gfmod-refs。 -->
  <PropertyGroup>
    <TargetFramework>net6.0</TargetFramework>
    <AssemblyName>%(asm)s</AssemblyName>
    <RootNamespace>%(asm)s</RootNamespace>
    <LangVersion>latest</LangVersion>
    <Nullable>disable</Nullable>
    <AppendTargetFrameworkToOutputPath>false</AppendTargetFrameworkToOutputPath>
    <OutputPath>../csharp/</OutputPath>
    <GenerateDependencyFile>false</GenerateDependencyFile>
    <DebugType>none</DebugType>
    <GFModRefs Condition="'$(GFModRefs)' == '' and '$(GFMOD_REFS)' != ''">$(GFMOD_REFS)</GFModRefs>
    <GFModRefs Condition="'$(GFModRefs)' == ''">$(MSBuildProjectDirectory)/../../gfmod-refs</GFModRefs>
  </PropertyGroup>
  <ItemGroup>
    <!-- 平台提供的程序集：Private=false（不复制进 csharp/，加载器拒绝与平台同名的程序集） -->
    <Reference Include="$(GFModRefs)/GFMod.Api.dll" Private="false" />
    <Reference Include="$(GFModRefs)/core/BepInEx.Core.dll" Private="false" />
    <Reference Include="$(GFModRefs)/core/BepInEx.Unity.IL2CPP.dll" Private="false" />
    <Reference Include="$(GFModRefs)/core/Il2CppInterop.Runtime.dll" Private="false" />
    <Reference Include="$(GFModRefs)/core/0Harmony.dll" Private="false" />
    <Reference Include="$(GFModRefs)/interop/Il2Cppmscorlib.dll" Private="false" />
    <Reference Include="$(GFModRefs)/interop/UnityEngine.CoreModule.dll" Private="false" />
    <Reference Include="$(GFModRefs)/interop/UnityEngine.PhysicsModule.dll" Private="false" />
    <Reference Include="$(GFModRefs)/interop/UnityEngine.AssetBundleModule.dll" Private="false" />
    <Reference Include="$(GFModRefs)/interop/Assembly-CSharp.dll" Private="false" />
  </ItemGroup>
</Project>
'''

PLUGIN_CS = '''// %(id)s 的 C# 插件。能力对标 BepInEx 插件（Harmony、ClassInjector、全部 interop 类型）；经 ctx 做的事卸载时自动撤销。
// 规则：类必须带 [GFModPlugin("%(id)s", "<插件 id>", "<版本>")]；OnLoad 里不读游戏表（等 ctx.Events.GameReady）；日志用 ctx.Log。
using GFMod.Api;
using HarmonyLib;
using UnityEngine;

namespace %(asm)s;

[GFModPlugin("%(id)s", "main", "0.1.0")]
public sealed class Main : IGFModPlugin
{
    IGFModContext ctx;

    public void OnLoad(IGFModContext c)
    {
        ctx = c;
        c.Log.Info("loaded from " + c.ModDir);
        c.PatchAll();                                   // 本程序集里的 [HarmonyPatch] 类（逐类安装，失败记 PATCHFAIL）
        c.Events.GameReady += () => c.Log.Info("game ready");
        c.Nodes.Register("%(node)s", () => new MyNode());   // @skill 里 node.Custom("%(node)s", ...)；名字登记在 mod.json csharp.nodes
    }

    public void OnUnload() => ctx.Log.Info("unloaded");
}

/// <summary>自定义节点：载体 Timer 存活期间每帧 Update；命中用 node.ReportHit 上报，逻辑层核对后调节点类的 Hit。</summary>
sealed class MyNode : ICustomNode
{
    public void Start(INodeContext node) => node.Log.Info($"node start sid={node.SkillSid} local={node.IsLocal}");

    public void Update(INodeContext node, float dt)
    {
        if (!node.IsLocal || node.Elapsed < 0.3f) return;
        var p = node.AimPoint;
        if (node.OverlapCreatures(p, 1.5f).Length > 0) node.ReportHit(p, 1.5f);
        node.Finish();
    }

    public void End(INodeContext node, string why) { }
}
'''

SKILL_PY = '''from gfmod import node, skill


# 自定义节点：客户端由 C# 插件（plugin/Plugin.cs 的 MyNode）驱动，命中由插件上报、这里核对后结算
@skill(sid=9852, key="Z", cooldown=3.0, name={"SimpleCN": "插件技能", "English": "Plugin Skill"})
class PluginSkill:
    class Strike(node.Custom("%(node)s", power=1.0)):
        time = 1.0
        max_hits = 3

        @classmethod
        def Hit(cls, skill):
            cls.deal(skill, int(30000 * cls.args(skill)["power"]))
'''


def new_plugin(target, mod_id):
    """gfmod new --csharp：在 mod 目录里加 plugin/ 工程、csharp/ 输出目录、技能示例，并给 mod.json 写 csharp 段。"""
    asm = "".join(p.capitalize() for p in mod_id.split("_")) + "Plugin"
    node = "strike"
    plug = os.path.join(target, "plugin")
    os.makedirs(plug, exist_ok=True)
    os.makedirs(os.path.join(target, DIR), exist_ok=True)
    with open(os.path.join(plug, asm + ".csproj"), "w", encoding="utf-8") as f:
        f.write(CSPROJ % {"id": mod_id, "asm": asm})
    with open(os.path.join(plug, "Plugin.cs"), "w", encoding="utf-8") as f:
        f.write(PLUGIN_CS % {"id": mod_id, "asm": asm, "node": node})
    with open(os.path.join(target, "logic", "plugin_skill.py"), "w", encoding="utf-8") as f:
        f.write(SKILL_PY % {"node": node})
    with open(os.path.join(target, ".gitignore"), "a", encoding="utf-8") as f:
        f.write("csharp/\nplugin/bin/\nplugin/obj/\n")
    path = os.path.join(target, "mod.json")
    with open(path, encoding="utf-8") as f:
        meta = json.load(f)
    meta["csharp"] = {"assemblies": [asm + ".dll"], "nodes": [node]}     # min_loader 不写：gfmod build 按功能表推算（插件引用的 GFMod.Api 版本、用到的接口）
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return asm


# ---- gfmod sdk-refs ----
CORE_REFS = ("BepInEx.Core.dll", "BepInEx.Unity.IL2CPP.dll", "BepInEx.Unity.Common.dll", "Il2CppInterop.Runtime.dll", "Il2CppInterop.Common.dll", "0Harmony.dll")
REFS_README = """GFMod C# 插件的编译用引用程序集（gfmod sdk-refs 生成）。

  GFMod.Api.dll    平台的公共接口（随加载器分发）
  core/            BepInEx 核心、Il2CppInterop、Harmony
  interop/         Il2CppInterop 从你本机游戏生成的 interop 程序集

这些文件只给编译用，不要随 mod 分发、不要放进 mod 的 csharp/ 目录：
interop 程序集是由使用者在自己机器上、从自己购买的游戏生成的；加载器拒绝与平台同名的程序集。
"""


def sdk_refs(out_dir, game_dir=None):
    """收集编译用引用：game_dir（装了 BepInEx 与 GFMod 的游戏目录）或仓库的 modkit/dev（dist、interop）+ 已构建的加载器。返回复制的文件数。"""
    if game_dir:
        core = os.path.join(game_dir, "BepInEx", "core")
        interop = os.path.join(game_dir, "BepInEx", "interop")
        api = os.path.join(game_dir, "BepInEx", "plugins", "GFMod.Loader", "GFMod.Api.dll")
    else:
        core = os.path.join(MODKIT, "dev", "dist", "BepInEx-Unity.IL2CPP-win-x64", "BepInEx", "core")
        interop = os.path.join(MODKIT, "dev", "interop")
        api = os.path.join(MODKIT, "loader", "out", "plugins", "GFMod.Loader", "GFMod.Api.dll")
        if not os.path.isfile(api):
            api = os.path.join(MODKIT, "api", "bin", "Release", "GFMod.Api.dll")
    for what, path in (("BepInEx/core", core), ("interop", interop)):
        if not os.path.isdir(path):
            raise BuildError("找不到 %s 目录 %s（%s）" % (what, path, "游戏要先装好 BepInEx 并启动过一次（生成 interop）" if game_dir else "modkit/dev 下没有；或用 --game <游戏目录>"))
    if not os.path.isfile(api):
        raise BuildError("找不到 GFMod.Api.dll（%s）：先 modkit/loader/build.sh，或用 --game 指向装了加载器的游戏目录" % api)
    os.makedirs(os.path.join(out_dir, "core"), exist_ok=True)
    os.makedirs(os.path.join(out_dir, "interop"), exist_ok=True)
    n = 0
    shutil.copyfile(api, os.path.join(out_dir, "GFMod.Api.dll"))
    xml = os.path.splitext(api)[0] + ".xml"
    if os.path.isfile(xml):
        shutil.copyfile(xml, os.path.join(out_dir, "GFMod.Api.xml"))
    n += 1
    for name in CORE_REFS:
        src = os.path.join(core, name)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(out_dir, "core", name))
            n += 1
    for name in sorted(os.listdir(interop)):
        if name.lower().endswith(".dll"):
            shutil.copyfile(os.path.join(interop, name), os.path.join(out_dir, "interop", name))
            n += 1
    with open(os.path.join(out_dir, "README.txt"), "w", encoding="utf-8") as f:
        f.write(REFS_README)
    return n


# ---- gfmod csharp-reload / csharp-check ----
def request_reload(game_dir, mod_ids, timeout=10.0):
    """写标记文件 BepInEx/gfmod/csharp_reload（加载器每秒看一次），等 csharp_reload.result。返回结果文本；超时返回 None。"""
    state = os.path.join(game_dir, "BepInEx", "gfmod")
    if not os.path.isdir(state):
        raise BuildError("找不到 %s（游戏目录不对，或加载器没跑过）" % state)
    result = os.path.join(state, "csharp_reload.result")
    if os.path.exists(result):
        os.remove(result)
    with open(os.path.join(state, "csharp_reload"), "w", encoding="utf-8") as f:
        f.write("\n".join(mod_ids) + "\n")
    end = time.time() + timeout
    while time.time() < end:
        if os.path.isfile(result):
            time.sleep(0.2)
            with open(result, encoding="utf-8") as f:
                return f.read()
        time.sleep(0.25)
    return None


def obfuscation_check(dlls):
    """gfmod csharp-check --obfuscation：只做混淆检测。返回退出码（有命中 = 1）。"""
    from . import obfuscation
    rules = obfuscation.load_rules()
    bad = 0
    for d in dlls:
        hits = obfuscation.check(d, rules)
        if hits:
            bad += 1
            print("%s：命中 %d 条混淆规则（市场不收混淆的插件）" % (d, len(hits)))
            print(obfuscation.format_hits(d, hits))
        else:
            print("%s：没有发现混淆" % d)
    return 1 if bad else 0


def stripped_check(dlls):
    """被裁剪方法检查（loader.tests 的 StrippedCheck，对照 Il2CppDumper 的 dump.cs）。返回退出码。"""
    proj = os.path.join(MODKIT, "loader.tests")
    return subprocess.call(["dotnet", "run", "--project", proj, "--", "stripped"] + [os.path.abspath(d) for d in dlls])
