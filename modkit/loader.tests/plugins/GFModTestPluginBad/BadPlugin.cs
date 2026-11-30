using GFMod.Api;

namespace GFModTestPluginBad;

public sealed class NoAttribute : IGFModPlugin
{
    public void OnLoad(IGFModContext c) { }
    public void OnUnload() { }
}
