// 模态界面（创意工坊、开发控制台）共用的"屏蔽游戏输入 + 显示鼠标"：
//  * Push / Pop(原因)：按原因计数，任一原因在就屏蔽；同时往 CursorManager 的原因表加 / 删（显示 + 不锁定）。
//  * 屏蔽 = 跳过游戏输入管理器的按键分发（DYInputManager.KeyFunUpdate）与鼠标视角更新（MouseLook.Update）；放开后下一帧游戏自己重新读键，不会留下"卡住的键"。
// 补丁用 [HarmonyPatch] 属性写（loader.tests 的补丁目标核对覆盖），由 Install() 单独打（整套 mod 未启用时 Plugin 不会逐类打补丁，但界面仍要能屏蔽输入；
// 与 Plugin 的逐类打补丁重复打一次无害，前缀只返回 !Active）。
using System;
using System.Collections.Generic;
using HarmonyLib;

namespace GFMod.Loader;

public static class ModalInput
{
    static readonly HashSet<string> Owners = new(StringComparer.Ordinal);
    static bool installed;

    public static bool Active => Owners.Count > 0;

    public static void Push(string reason)
    {
        Owners.Add(reason);
        var cursor = CursorManager.Instance;
        if (cursor != null) { cursor.AddShowReason(reason); cursor.AddNoLockReason(reason); }
    }

    public static void Pop(string reason)
    {
        Owners.Remove(reason);
        var cursor = CursorManager.Instance;
        if (cursor != null) { cursor.RemoveShowReason(reason); cursor.RemoveNoLockReason(reason); }
    }

    /// <summary>打输入屏蔽补丁（幂等）。</summary>
    public static void Install()
    {
        if (installed) return;
        installed = true;
        try
        {
            var harmony = new Harmony("gfmod.modalinput");
            harmony.CreateClassProcessor(typeof(ModalBlockKeyFunUpdate)).Patch();
            harmony.CreateClassProcessor(typeof(ModalBlockMouseLook)).Patch();
        }
        catch (Exception e)
        {
            Plugin.L?.LogError($"GFDIAG workshop input-block-failed {e}");
        }
    }
}

[HarmonyPatch(typeof(DYInput.DYInputManager), "KeyFunUpdate")]
static class ModalBlockKeyFunUpdate
{
    static bool Prefix() => !ModalInput.Active;
}

[HarmonyPatch(typeof(MouseLook), "Update")]
static class ModalBlockMouseLook
{
    static bool Prefix() => !ModalInput.Active;
}
