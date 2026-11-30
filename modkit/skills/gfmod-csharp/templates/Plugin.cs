// mymod 的 C# 插件。能力对标 BepInEx 插件（Harmony、ClassInjector、全部 interop 类型）；经 ctx 做的事卸载时自动撤销。
// 规则：类必须带 [GFModPlugin("mymod", "<插件 id>", "<版本>")]；OnLoad 里不读游戏表（等 ctx.Events.GameReady）；日志用 ctx.Log。
using GFMod.Api;
using HarmonyLib;
using UnityEngine;

namespace MymodPlugin;

[GFModPlugin("mymod", "main", "0.1.0")]
public sealed class Main : IGFModPlugin
{
    IGFModContext ctx;

    public void OnLoad(IGFModContext c)
    {
        ctx = c;
        c.Log.Info("loaded from " + c.ModDir);
        c.PatchAll();                                   // 本程序集里的 [HarmonyPatch] 类（逐类安装，失败记 PATCHFAIL）
        c.Events.GameReady += () => c.Log.Info("game ready");
        c.Nodes.Register("strike", () => new MyNode());   // @skill 里 node.Custom("strike", ...)；名字登记在 mod.json csharp.nodes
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
