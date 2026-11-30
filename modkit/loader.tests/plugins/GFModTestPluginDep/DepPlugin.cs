using GFMod.Api;

namespace GFModTestPluginDep;

[GFModPlugin("csdep", "dep", "1.0.0")]
public sealed class Dep : IGFModPlugin
{
    IGFModContext ctx;

    public void OnLoad(IGFModContext c)
    {
        ctx = c;
        c.Log.Info("dep-sees " + GFModTestPlugin.Lib.Hello());       // 引用依赖的 mod（csplug）的程序集：按 requires 解析到它已加载的那一份
    }

    public void OnUnload() => ctx.Log.Info("dep-onunload");
}
