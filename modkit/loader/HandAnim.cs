// 技能手动画（表现步骤 hand_anim）：从零英雄自带的技能手（modeldata.HandModelFile 实例 = HeroHandSkinCtrl.HeroHandTrans）上的 Animator 切状态。
// 状态机不靠参数，由这里 CrossFade 到状态名；一次性状态在 controller 里按 exit time 回到形态待机。
// 复位：技能结束 / 被打断时，在形态里回到 hand.form_idle、不在形态里回到 hand.default；死亡 / 复活 / 换关（形态被清掉）回到 hand.default。
// 游戏保留的 Animator 方法里没有 CrossFadeInFixedTime（被裁剪），用 CrossFade(状态, 归一化时长, 层) 按当前状态长度把秒换算成比例。
// 诊断关键字：GFDIAG hand-anim。
using System;
using System.Collections.Generic;
using UnityEngine;

namespace GFMod.Loader;

static class HandAnim
{
    static readonly Dictionary<string, int> diag = new(StringComparer.Ordinal);
    static IntPtr animPtr;
    static Animator anim;
    public static string Current { get; private set; }

    static void Diag(string key, string text, int max = 8)
    {
        diag.TryGetValue(key, out var n);
        if (n >= max) return;
        diag[key] = n + 1;
        Plugin.L.LogMessage($"GFDIAG hand-anim {text}");
    }

    static HeroModelSpec Model => HeroWar.Active != null && HeroWar.Active.Scratch ? HeroWar.Active.Model : null;

    static Animator Find()
    {
        var t = HeroHandSkinCtrl.HeroHandTrans;
        if (t == null) return null;
        if (anim != null && animPtr == t.Pointer) return anim;
        anim = t.GetComponent<Animator>();
        if (anim == null)
        {
            var all = t.GetComponentsInChildren<Animator>(true);
            if (all != null && all.Length > 0) anim = all[0];
        }

        animPtr = t.Pointer;
        Diag("bind-" + t.name, $"bind hand={t.name} animator={(anim != null ? anim.name : "-")} active={t.gameObject.activeInHierarchy}", 4);
        return anim;
    }

    public static bool Play(string state, float fade, string where)
    {
        try
        {
            var model = Model;
            if (model == null)
            {
                Diag("skip-no-model", $"skip state={state} at={where}: the local hero has no own skill hand", 3);
                return false;
            }

            if (!model.HandStates.Contains(state))
            {
                Diag("unknown-" + state, $"skip state={state} at={where}: not in the hero model's hand.states", 3);
                return false;
            }

            var a = Find();
            if (a == null)
            {
                Diag("no-animator", $"skip state={state} at={where}: skill hand {(HeroHandSkinCtrl.HeroHandTrans == null ? "not created" : "has no Animator")}", 5);
                return false;
            }

            if (!a.isActiveAndEnabled)
            {
                Diag("inactive", $"state={state} at={where}: skill hand Animator inactive (hand object active={a.gameObject.activeInHierarchy})", 5);
                return false;
            }

            var info = a.GetCurrentAnimatorStateInfo(0);
            var len = info.length;
            var normalized = fade <= 0 ? 0f : len > 0.01f ? Math.Min(fade / len, 1f) : 0f;
            // 同一个状态再来一次（手炮连发）：从头播；否则交叉淡入，目标状态从 0 开始
            var again = info.IsName(state);
            if (again || normalized <= 0f) a.Play(state, 0, 0f);
            else a.CrossFade(state, normalized, 0, 0f);
            Diag("play-" + where + "-" + state, $"play state={state} fade={fade:0.###}s (normalized {normalized:0.###} of {len:0.###}s) again={again} at={where} from={Current ?? "-"}", 6);
            Current = state;
            return true;
        }
        catch (Exception e)
        {
            Diag("error", $"error state={state} at={where}: {e.Message}", 5);
            return false;
        }
    }

    /// <summary>技能结束 / 打断后的复位：形态里回到形态待机，否则回到缺省状态。只在这个技能确实切过手部状态时调用。</summary>
    public static void Settle(string where, float fade = 0.12f)
    {
        var model = Model;
        if (model == null) return;
        var target = ModeState.Current != null ? model.HandFormIdle ?? model.HandDefault : model.HandDefault;
        if (target != null && target != Current) Play(target, fade, where);
    }

    /// <summary>死亡 / 复活 / 换关 / 进局：直接回到缺省状态（不淡入）。</summary>
    public static void Reset(string why)
    {
        var model = Model;
        if (model?.HandDefault == null) return;
        Play(model.HandDefault, 0f, "reset-" + why);
    }

    /// <summary>新的本地英雄 / 新的技能手实例：丢掉缓存。</summary>
    public static void Forget()
    {
        anim = null;
        animPtr = IntPtr.Zero;
        Current = null;
    }
}
