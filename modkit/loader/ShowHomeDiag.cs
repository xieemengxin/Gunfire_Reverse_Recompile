// 从零英雄在大厅 / 主界面 / 选人界面的展示模型的材质诊断（只读，不改游戏行为）。
//
// 实机：主界面模型整体发白（像一层剪影）。IDA 核对过游戏对这些模型不做任何"剪影 / 未拥有 / 加载中"的材质处理：
//   主界面 PC3DModeTransManager.ShowCurHeroModel（0x180cc6650）只实例化 HandModelFile + "_Show_Home" 并 SetActive；
//   组队大厅 UIModelCtrl.CreateTeamHero3DModel（0x1811c56f0）实例化 ModelFile（_Body）、整树设第 9 层；
//   PCTeamerInfo_Logic.ShowPreTeamerInfo（0x180c30d30）对"预备队友"MaterialCtrl.AddAlphaReason(0.5)，ShowTeamerInfo（0x180c310c0）RemoveAlphaReason，
//   最终 SetAlpha（0x1807de200）只改 _Color 的 alpha；MaterialCtrl 的边缘光 / 护盾 / 菲涅尔 / 状态效果的调用方全是战斗里的（OCMat / Weapon / Bolt 行为）。
// 所以白色来自材质自己的取值（M1/Character 前向 pass：底色 _MainTex × _Color，_EnableShield ≠ 0 时整体叠加 _EdgeColor，开 _EMISSION 时加自发光），
// 这里把模型显示出来那一刻实例材质上的这些值写进日志（GFDIAG hero-scratch show-home / team-body），对照 gfmod build 的离线提示。
using System;
using System.Collections.Generic;
using System.Globalization;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Loader;

static class ShowHomeDiag
{
    static readonly HashSet<string> done = new(StringComparer.Ordinal);

    static string F(float v) => v.ToString("0.###", CultureInfo.InvariantCulture);

    static string C(Color c) => $"{F(c.r)}/{F(c.g)}/{F(c.b)}/{F(c.a)}";

    /// <summary>一个材质里会让模型发白的取值：shader、底色贴图（名字 / 尺寸 / 格式）、_Color、_EnableShield 与 _EdgeColor、自发光、关键字、透明、渲染队列。</summary>
    public static string Describe(Material m)
    {
        if (m == null) return "null";
        var parts = new List<string> { $"material={m.name}", $"shader={(m.shader != null ? m.shader.name : "null")}" };
        try
        {
            if (m.HasProperty("_MainTex"))
            {
                var t = m.GetTexture("_MainTex");
                var t2 = t?.TryCast<Texture2D>();
                parts.Add(t == null ? "main=none" : $"main={t.name}:{t.width}x{t.height}{(t2 != null ? ":" + t2.format : "")}");
            }
            if (m.HasProperty("_Color")) parts.Add("color=" + C(m.GetColor("_Color")));
            if (m.HasProperty("_EnableShield")) parts.Add("shield=" + F(m.GetFloat("_EnableShield")));
            if (m.HasProperty("_EdgeColor")) parts.Add("edge=" + C(m.GetColor("_EdgeColor")));
            if (m.HasProperty("_EmissionColor")) parts.Add("emission=" + C(m.GetColor("_EmissionColor")));
            if (m.HasProperty("_EmissionMap")) parts.Add("emission_map=" + (m.GetTexture("_EmissionMap")?.name ?? "none"));
            if (m.HasProperty("_Surface")) parts.Add("surface=" + F(m.GetFloat("_Surface")));
            parts.Add("kw=" + string.Join(",", (string[])m.shaderKeywords ?? Array.Empty<string>()));
            parts.Add("rq=" + m.renderQueue);
        }
        catch (Exception e) { parts.Add("error=" + e.Message); }
        return string.Join(" ", parts);
    }

    /// <summary>某个展示模型（实例）上全部渲染器的材质；同一英雄同一场景只记一次。</summary>
    public static void Dump(string key, int sid, GameObject go)
    {
        if (go == null || !done.Add(key + "/" + sid + "/" + go.GetInstanceID())) return;
        var rs = go.GetComponentsInChildren<Renderer>(true);
        HeroScratch.Diag(key, $"hero={sid} model={go.name} active={go.activeInHierarchy} layer={go.layer} renderers={rs.Length}", 8);
        foreach (var r in rs)
        foreach (var m in r.sharedMaterials)
            HeroScratch.Diag(key, $"hero={sid} renderer={r.name} enabled={r.enabled} {Describe(m)}", 24);
    }
}

[HarmonyPatch(typeof(PC3DModeTransManager), nameof(PC3DModeTransManager.ShowCurHeroModel))]
static class ShowHomeDiagPatch
{
    static void Postfix(PC3DModeTransManager __instance, int sid)
    {
        if (!Plugin.Active || HeroScratch.Find(sid) == null) return;
        try { ShowHomeDiag.Dump("show-home", sid, __instance.CurrentActiveHeroModel); }
        catch (Exception e) { HeroScratch.Diag("show-home-error", e.Message, 3); }
    }
}

[HarmonyPatch(typeof(UIModelCtrl), nameof(UIModelCtrl.CreateTeamHero3DModel))]
static class TeamBodyDiagPatch
{
    static void Postfix(DataHelper.herodataclass heroData, Transform __result)
    {
        if (!Plugin.Active || heroData == null || __result == null || HeroScratch.Find(heroData.ID) == null) return;
        try { ShowHomeDiag.Dump("team-body", heroData.ID, __result.gameObject); }
        catch (Exception e) { HeroScratch.Diag("team-body-error", e.Message, 3); }
    }
}
