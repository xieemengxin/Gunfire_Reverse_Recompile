// 诊断：存在 BepInEx/gfmod/trace_switch 文件时，记录切枪相关调用与主手持握状态。
using System;
using System.IO;
using HarmonyLib;

namespace GFMod.Loader;

[HarmonyPatch]
static class SwitchTrace
{
    static bool? on;
    static bool On => on ??= File.Exists(Path.Combine(Plugin.StateDir, "trace_switch"));

    static string N(UnityEngine.Transform t) => t == null ? "null" : t.name + (t.gameObject.activeSelf ? "" : "(隐藏)");

    static string Hold(HeroMotionCtrl ctrl)
    {
        try
        {
            var h = ctrl.GetWeaponHold("MainWeapon");
            if (h == null) return "hold=null";
            return $"外形 {h.LastShape}/{h.CurShape}/{h.NewShape} 位置 {h.LastWeaponPos}/{h.CurWeaponPos}/{h.NewWeaponPos} ID {h.LastWeaponID}/{h.CurWeaponID}/{h.NewWeaponID} " +
                   $"cur={N(h.CurWeapon)} real={N(h.CurRealWeapon)} last={N(h.LastWeapon)} lastReal={N(h.LastRealWeapon)} 收起中={h.InPutDown} 拿出中={h.InPullOut}";
        }
        catch (Exception e)
        {
            return "hold 读取失败: " + e.Message;
        }
    }

    [HarmonyPrefix, HarmonyPatch(typeof(HeroAttackCtrl), nameof(HeroAttackCtrl.OnSwitchWeapon))]
    static void OnSwitch(int serverpos, bool addflag)
    {
        if (On) Plugin.L.LogInfo($"切枪跟踪 OnSwitchWeapon(serverpos={serverpos}, addflag={addflag})");
    }

    [HarmonyPrefix, HarmonyPatch(typeof(HeroMotionCtrl), nameof(HeroMotionCtrl.SwitchCurWeapon))]
    static void Switch(HeroMotionCtrl __instance, int curWeaponID, int curWeaponPos, int shape)
    {
        if (On) Plugin.L.LogInfo($"切枪跟踪 SwitchCurWeapon(id={curWeaponID}, pos={curWeaponPos}, shape={shape}) 之前：{Hold(__instance)}");
    }

    [HarmonyPrefix, HarmonyPatch(typeof(HeroMotionCtrl), nameof(HeroMotionCtrl.SetCurWeapon))]
    static void SetPre(HeroMotionCtrl __instance, int curWeaponID, int curWeaponPos, int shape, float putDownTime, float pullOutTime, bool forceSet)
    {
        if (On) Plugin.L.LogInfo($"切枪跟踪 SetCurWeapon(id={curWeaponID}, pos={curWeaponPos}, shape={shape}, down={putDownTime}, out={pullOutTime}, force={forceSet}) 之前：{Hold(__instance)}");
    }

    [HarmonyPostfix, HarmonyPatch(typeof(HeroMotionCtrl), nameof(HeroMotionCtrl.SetCurWeapon))]
    static void SetPost(HeroMotionCtrl __instance)
    {
        if (On) Plugin.L.LogInfo($"切枪跟踪 SetCurWeapon 之后：{Hold(__instance)}");
    }

    [HarmonyPostfix, HarmonyPatch(typeof(HeroMotion.CurQieQiangState), nameof(HeroMotion.CurQieQiangState.finish))]
    static void Finish(HeroMotion.CurQieQiangState __instance)
    {
        if (!On) return;
        Plugin.L.LogInfo($"切枪跟踪 切枪状态结束(type={__instance.type})：{Hold(__instance.hmCtrl)}");
        try
        {
            var real = __instance.hmCtrl.GetWeaponHold("MainWeapon")?.CurRealWeapon;
            if (real != null) Plugin.L.LogInfo("切枪跟踪 " + Describe(real));
        }
        catch (Exception e)
        {
            Plugin.L.LogInfo("切枪跟踪 描述手持节点失败: " + e.Message);
        }
    }

    /// <summary>手持节点的动画控制器（及其中各片段实际播放的是谁）与 Home 下各子节点的当前局部姿态。</summary>
    public static string Describe(UnityEngine.Transform real)
    {
        var sb = new System.Text.StringBuilder($"手持节点 {real.name}：");
        var animator = real.GetComponent<UnityEngine.Animator>();
        var rc = animator == null ? null : animator.runtimeAnimatorController;
        if (rc == null) sb.Append("无动画控制器");
        else
        {
            var aoc = rc.TryCast<UnityEngine.AnimatorOverrideController>();
            sb.Append($"控制器 {rc.name}#{rc.GetInstanceID()} {(aoc != null ? "覆盖型，基础=" + aoc.runtimeAnimatorController?.name : "普通")}；片段：");
            if (aoc != null && aoc.runtimeAnimatorController != null)
                foreach (var o in aoc.runtimeAnimatorController.animationClips)
                    sb.Append($"{o.name}=>{aoc[o]?.name}({aoc[o]?.length:F2}s) ");
        }

        var home = real.Find("Home");
        if (home != null)
        {
            sb.Append("；Home 下：");
            for (var i = 0; i < home.childCount; i++)
            {
                var c = home.GetChild(i);
                var p = c.localPosition;
                var q = c.localRotation;
                sb.Append($"{c.name} pos=({p.x:R},{p.y:R},{p.z:R}) rot=({q.x:R},{q.y:R},{q.z:R},{q.w:R}) ");
            }
        }

        return sb.ToString();
    }

    [HarmonyPostfix, HarmonyPatch(typeof(OC1stPlayer), nameof(OC1stPlayer.PropCurWeaponChange))]
    static void Prop(OC1stPlayer __instance)
    {
        if (On) Plugin.L.LogInfo($"切枪跟踪 PropCurWeaponChange：CurWeaponPos={__instance.CurWeaponPos} SID={__instance.CurWeaponSID} ID={__instance.CurWeaponID}");
    }
}
