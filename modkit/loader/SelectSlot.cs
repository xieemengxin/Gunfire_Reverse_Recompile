// 选人（切换英雄）界面的 3D 模型：从零英雄的座位与镜头目标。
// 选人界面就是主界面场景（home.unity）的同一个酒馆：所有英雄同时摆在 HeroAndCM/CharaterHeroModel_3D/<sid> 槽位上，选中某个英雄只是把镜头飞到
// CM_NewRoot 下名为 Hero<sid> 的目标点（SmoothCameraMovement.SetTarget；名字表是 CM_NewRoot 上的 UGUILink）。新 SID 缺这两样：
//   * 槽位：PCCharaterPanel_Logic.InitHeroList 只在 <sid> 子节点存在且为空时实例化 {HandModelFile}_Selecthome（挂在槽位下、保留预制体局部变换）；
//   * 镜头：名字表里没有 Hero<sid> 时 SetTarget 什么也不做（不报错，镜头不动）。
// 这里在 InitHeroList 之前建槽位、在 SetTarget 之前建镜头目标（从 Hero221 克隆，SmoothCameraData 的字段逐个照抄）。
// 座位：酒馆 T6 桌（原版 222 / 223 预留、当前没有英雄）上照搬 T3 桌 221 的座位（纯平移，取景与原版一致）。多个从零英雄共用这个座位，按当前选择切换显隐。
// 都是场景节点的子节点，随场景销毁；每次先查再建，进出选人多次不会重复。依据：modkit/dev/build/select_slot/NOTES.md（调研）、docs/hero_from_scratch.md。
// 诊断：GFDIAG hero-scratch select-slot …
using System;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Loader;

static class SelectSlot
{
    const string SlotRoot = "CharaterHeroModel_3D";
    const string CameraTemplate = "Hero221";
    // 槽位 = 身体脚点（凳面 y 2.01），朝向镜头；selecthome 预制体的根是单位变换、脚底在原点。真人比例（缩放 1，与主界面 _Show_Home 一致）
    static readonly Vector3 SeatPos = new(12.455f, 2.01f, 9.533f);
    static readonly Quaternion SeatRot = new(0f, 0.76148f, 0f, 0.64819f);
    // 镜头目标（221 的镜头点平移到 T6）
    static readonly Vector3 CamPos = new(14.893f, 2.903f, 9.139f);
    static readonly Quaternion CamRot = new(0f, -0.65621f, 0f, 0.75458f);

    static int shownSid;           // 共用座位上当前显示的从零英雄

    public static void EnsureSlots()
    {
        var root = SceneObjectBinder.GetSceneObj(SlotRoot);
        if (root == null)
        {
            HeroScratch.Diag("select-slot-noroot", $"select-slot: scene object {SlotRoot} not found", 2);
            return;
        }

        var t = root.transform;
        foreach (var (_, h) in HeroScratch.All())
        {
            var name = h.Sid.ToString();
            if (t.Find(name) != null) continue;
            var slot = new GameObject(name);
            slot.transform.SetParent(t, false);
            slot.transform.localPosition = SeatPos;
            slot.transform.localRotation = SeatRot;
            slot.transform.localScale = Vector3.one;
            if (shownSid == 0) shownSid = h.Sid;
            slot.SetActive(h.Sid == shownSid);
            HeroScratch.Diag("select-slot-create-" + h.Sid, $"select-slot create slot={name} pos={SeatPos} active={slot.activeSelf}", 3);
        }
    }

    /// <summary>选中从零英雄时：共用座位上只显示它（选中原版英雄时不动）。</summary>
    public static void OnSelect(int sid)
    {
        if (HeroScratch.Find(sid) == null || sid == shownSid) return;
        var root = SceneObjectBinder.GetSceneObj(SlotRoot);
        if (root == null) return;
        shownSid = sid;
        foreach (var (_, h) in HeroScratch.All())
        {
            var slot = root.transform.Find(h.Sid.ToString());
            if (slot != null) slot.gameObject.SetActive(h.Sid == sid);
        }

        HeroScratch.Diag("select-slot-show-" + sid, $"select-slot show sid={sid}", 3);
    }

    public static int SidOfTarget(string targetName)
    {
        if (targetName == null || !targetName.StartsWith("Hero", StringComparison.Ordinal) || targetName.Length <= 4) return 0;
        return int.TryParse(targetName.Substring(4), out var sid) && HeroScratch.Find(sid) != null ? sid : 0;
    }

    public static void EnsureCameraTarget(SmoothCameraMovement cam, string targetName)
    {
        var link = cam.link;
        if (link == null || link.GetLinkGameObject(targetName) != null) return;
        var tpl = link.GetLinkGameObject(CameraTemplate);
        var cmRoot = cam.CM_Root;
        if (tpl == null || cmRoot == null)
        {
            HeroScratch.Diag("select-slot-cam-notpl", $"select-slot camera: template {CameraTemplate} or CM_Root missing (target {targetName} not created)", 2);
            return;
        }

        var clone = UnityEngine.Object.Instantiate(tpl, cmRoot.transform, false).Cast<GameObject>();
        clone.name = targetName;
        clone.transform.localPosition = CamPos;
        clone.transform.localRotation = CamRot;
        var src = tpl.GetComponent<SmoothCameraData>();
        var dst = clone.GetComponent<SmoothCameraData>();
        if (src != null && dst != null)
        {
            // Odin 序列化的字段在 Instantiate 时不一定带过来：引用逐个照抄（exitAniName 丢了的话离开选人时选人模型不会被关掉）
            dst.rotateSpeed = src.rotateSpeed;
            dst.moveRecovery = src.moveRecovery;
            dst.enterPlayInterim = src.enterPlayInterim;
            dst.exitPlayInterim = src.exitPlayInterim;
            dst.enterInterimWaitTime = src.enterInterimWaitTime;
            dst.exitInterimWaitTime = src.exitInterimWaitTime;
            dst.enterMiddlePos = src.enterMiddlePos;
            dst.exitMiddlePos = src.exitMiddlePos;
            dst.activeObjs = src.activeObjs;
            dst.disableObjs = src.disableObjs;
            dst.enterAniName = src.enterAniName;
            dst.exitAniName = src.exitAniName;
            dst.ignoreNextTarget = src.ignoreNextTarget;
            dst.m_Lens = src.m_Lens;
        }

        var entry = new UGUIBase.UGUILink.UILink();
        entry.name = targetName;
        entry.go = clone;
        link.links.Add(entry);
        link.ReBuildLinkMap();
        HeroScratch.Diag("select-slot-cam-" + targetName, $"select-slot camera target {targetName} created from {CameraTemplate} data={(src != null && dst != null)}", 3);
    }
}

[HarmonyPatch(typeof(UIScript.PCCharaterPanel_Logic), "InitHeroList")]
static class SelectSlotInitPatch
{
    static void Prefix()
    {
        if (!Plugin.Active) return;
        try { SelectSlot.EnsureSlots(); }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG hero-scratch select-slot error: {e}"); }
    }
}

[HarmonyPatch(typeof(SmoothCameraMovement), nameof(SmoothCameraMovement.SetTarget))]
static class SelectSlotCameraPatch
{
    static void Prefix(SmoothCameraMovement __instance, string targetName)
    {
        if (!Plugin.Active) return;
        try
        {
            if (SelectSlot.SidOfTarget(targetName) != 0) SelectSlot.EnsureCameraTarget(__instance, targetName);
        }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG hero-scratch select-slot camera error: {e}"); }
    }
}

[HarmonyPatch(typeof(CharaterData), nameof(CharaterData.SetCurSelectHeroSID))]
static class SelectSlotChoosePatch
{
    static void Postfix(int heroID)
    {
        if (!Plugin.Active) return;
        try { SelectSlot.OnSelect(heroID); }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG hero-scratch select-slot select error: {e}"); }
    }
}
