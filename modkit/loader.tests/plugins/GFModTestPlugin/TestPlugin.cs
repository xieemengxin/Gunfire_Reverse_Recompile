// loader.tests 的测试插件：mod id 固定 "csplug"。behavior.txt（mod 目录里）：
//   （空）正常；throw = OnLoad 抛异常；skip-node = 不注册 csharp.nodes 里的节点；bad-node = 注册没登记的节点；inject = 经 ctx.RegisterType 注入类型；
//   present = 经 ctx.Camera / ctx.Crosshair 压 FOV、隐藏原版准星（卸载时由平台撤掉）。
using System;
using System.IO;
using GFMod.Api;
using HarmonyLib;

namespace GFModTestPlugin;

[GFModPlugin("csplug", "main", "1.2.3")]
public sealed class Main : IGFModPlugin
{
    IGFModContext ctx;

    public void OnLoad(IGFModContext c)
    {
        ctx = c;
        var file = Path.Combine(c.ModDir, "behavior.txt");
        var b = File.Exists(file) ? File.ReadAllText(file).Trim() : "";
        c.Log.Info($"onload behavior={b} id={c.ModId}/{c.PluginId}@{c.PluginVersion}");
        if (b == "throw") throw new InvalidOperationException("boom");
        c.Log.Info("patch-failed=" + c.PatchAll());
        c.Track(new Bye(c.Log));
        c.OnCleanup(() => c.Log.Info("cleanup-action"));
        c.Events.GameReady += () => c.Log.Info("ready");
        c.Logic.On("ping", m => c.Log.Info("ping " + m.Json));
        if (b != "skip-node") c.Nodes.Register("orbit", () => new Node());
        if (b == "bad-node") c.Nodes.Register("unlisted", () => new Node());
        if (b == "inject") c.RegisterType<Main>();
        if (b == "present")
        {
            c.Camera.PushFov("zoom", -12f, 0.2f);
            c.Crosshair.HideVanilla("zoom");
        }
    }

    public void OnUnload() => ctx.Log.Info("onunload");
}

sealed class Bye : IDisposable
{
    readonly IModLog log;
    public Bye(IModLog log) => this.log = log;
    public void Dispose() => log.Info("disposed");
}

sealed class Node : ICustomNode
{
    public void Start(INodeContext node) { }
    public void Update(INodeContext node, float dt) { }
    public void End(INodeContext node, string why) { }
}

public static class Lib
{
    public static string Hello() => "hello-from-csplug";
}

[HarmonyPatch(typeof(string), nameof(string.Trim), new Type[0])]
static class PatchOk
{
    static void Postfix() { }
}

[HarmonyPatch(typeof(string), nameof(string.ToUpperInvariant))]
static class PatchFail
{
    static void Postfix() { }
}
