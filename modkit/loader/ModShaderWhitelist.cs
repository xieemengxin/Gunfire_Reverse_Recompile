// 注册的 mod shader 进游戏 MaterialCtrl 的角色材质名单。
//
// MaterialCtrl.Awake（IDA 0x1807d8c30）遍历序列化的 renderList，按 shader.name 精确相等收材质：M1/Character 与 M1/TempCharacter
// 进 matList（并记 outLines / shieldColor、按溶解开关定渲染队列），M1/Scene 进 matList 并置 isSceneMat，CharacterOverlayContour 进 contourMatList，
// M1FresnelShield 进 showMatList。之后受击 / 状态 / 护盾 / 透明 / 描边等角色特效都只改 matList 里的材质（全部是改参数 / 关键字 / pass，
// 不换 shader，见 modkit/docs/character_shader_interface.md）。mod 自带的 shader 名字不同，原版不收，这些效果在它上面全部不生效。
// 补法（按名字补进判断，不改原版行为）：
//   - Awake 之后：renderList 里用注册 mod shader 的材质，按角色 shader 那一支补进 matList / outLines / shieldColor 与渲染队列
//     （Awake 已经取过 renderer.materials，这里拿到的是同一批实例）；
//   - 武器上的手（HeroHandSkinCtrl.ChangeWeaponHand -> AddRenderedByOne）与 AddRender 按静态名单 matnamelst（.cctor 0x1807e2270：Character、Scene）收：
//     把注册的名字补进这张名单。
// 没有注册 mod shader 时两个补丁什么都不做。诊断：GFDIAG hero-scratch matctrl-mod go=… added=…、matctrl-names …。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Loader;

static class ModShaderWhitelist
{
    static HashSet<string> names;
    static bool listPatched;

    /// <summary>所有从零英雄注册的 mod shader 名（第一次用到时从 client.json 的模型描述收集）。</summary>
    public static HashSet<string> Names()
    {
        if (names != null) return names;
        var set = new HashSet<string>(StringComparer.Ordinal);
        foreach (var (_, h) in HeroScratch.All())
            if (h.Model != null)
                foreach (var n in h.Model.ModShaderNames()) set.Add(n);
        return names = set;
    }

    public static void EnsureNameList()
    {
        if (listPatched) return;
        var set = Names();
        if (set.Count == 0) { listPatched = true; return; }
        var lst = MaterialCtrl.matnamelst;
        if (lst == null) return;                               // 静态构造还没跑：下次再补
        foreach (var n in set)
            if (!lst.Contains(n)) lst.Add(n);
        listPatched = true;
        HeroScratch.Diag("matctrl-names", $"MaterialCtrl.matnamelst += {string.Join(", ", set)}", 1);
    }

    public static void AfterAwake(MaterialCtrl mc)
    {
        var set = Names();
        if (set.Count == 0 || mc == null) return;
        EnsureNameList();
        var rl = mc.renderList;
        if (rl == null) return;
        var added = 0;
        for (var i = 0; i < rl.Count; i++)
        {
            var go = rl[i];
            var r = go == null ? null : go.GetComponent<Renderer>();
            if (r == null) continue;
            var mats = r.materials;                          // Awake 已实例化过：同一批实例
            for (var j = 0; j < mats.Length; j++)
            {
                var m = mats[j];
                var sh = m == null ? null : m.shader;
                if (sh == null || !CharacterMaterials.AddedByPatch(sh.name, set) || mc.matList.Contains(m)) continue;
                mc.outLines.Add(m.GetColor("_OutlineColor"));
                mc.shieldColor = m.GetColor("_EdgeColor");
                mc.matList.Add(m);
                m.renderQueue = CharacterMaterials.RenderQueueFor(m.renderQueue, m.GetInt("_ENABLE_DISSOLVE") != 0);
                added++;
            }
        }

        if (added > 0) HeroScratch.Diag("matctrl-mod", $"go={mc.gameObject.name} added={added} matList={mc.matList.Count}", 10);
    }
}

/// <summary>MaterialCtrl.Awake 之后补收注册 mod shader 的材质。</summary>
[HarmonyPatch]
static class ModShaderAwakePatch
{
    static MethodBase TargetMethod() => AccessTools.Method(typeof(MaterialCtrl), "Awake", Type.EmptyTypes);

    static void Postfix(MaterialCtrl __instance)
    {
        try { ModShaderWhitelist.AfterAwake(__instance); }
        catch (Exception e) { HeroScratch.Diag("matctrl-error", $"Awake postfix: {e.Message}", 3); }
    }
}

/// <summary>武器上的手 / AddRender 用静态名单 matnamelst：补进注册的名字。</summary>
[HarmonyPatch]
static class ModShaderNameListPatch
{
    static IEnumerable<MethodBase> TargetMethods()
    {
        yield return AccessTools.Method(typeof(MaterialCtrl), nameof(MaterialCtrl.AddRenderedByOne), new[] { typeof(GameObject) });
        yield return AccessTools.Method(typeof(MaterialCtrl), nameof(MaterialCtrl.AddRender), new[] { typeof(Transform) });
    }

    static void Prefix()
    {
        try { ModShaderWhitelist.EnsureNameList(); }
        catch (Exception e) { HeroScratch.Diag("matctrl-error", $"name list: {e.Message}", 3); }
    }
}
