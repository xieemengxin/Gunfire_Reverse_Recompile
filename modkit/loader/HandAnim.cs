// 技能手动画（表现步骤 hand_anim）：从零英雄自带的技能手（modeldata.HandModelFile 实例 = HeroHandSkinCtrl.HeroHandTrans）上的 Animator 切状态。
// 状态机不靠参数，由这里 CrossFade 到状态名；一次性状态在 controller 里按 exit time 回到形态待机。
// 归属（HandOwnership，HandAnimModel.cs，建在通用的 Owned<string> 上）：施放 skill<SID>#序号 / 按住 hold<SID>#序号 切状态时压栈，栈顶说了算；
// 形态进出 mode-enter|exit / 复位 reset-<原因> 换底（比它早的全部让路）。
// 收尾归 mod：技能非正常结束写了 show["halt"]、按住取消写了 show["cancel"]（哪怕是空列表）就只执行 mod 的步骤；没写才由平台缺省复位——
// 它在栈顶才切到下一个拥有者的状态（栈空 = 形态里 hand.form_idle、形态外 hand.default），被别人压在下面就跳过（settle-skip）。
// 收尾步骤同理（在栈顶，或不在栈里且没有更新的拥有者 / 换底）。平台无条件做的只有死亡 / 复活 / 换关（形态被清掉）回到 hand.default（Reset）。
// "optional": true 的步骤：状态不在模型的 hand.states 里就跳过（skip-missing，作者自己的手臂提供的可选状态）。
// 游戏保留的 Animator 方法里没有 CrossFadeInFixedTime（被裁剪），用 CrossFade(状态, 归一化时长, 层) 按当前状态长度把秒换算成比例。
// 诊断关键字：GFDIAG hand-anim（bind / play / skip / skip-missing / inactive / settle-skip / adopt / close-by-mod）。
using System;
using System.Collections.Generic;
using UnityEngine;

namespace GFMod.Loader;

static class HandAnim
{
    static readonly Dictionary<string, int> diag = new(StringComparer.Ordinal);
    static IntPtr animPtr;
    static Animator anim;
    static readonly HandOwnership own = new();
    public static string Current { get; private set; }

    public static HandOwner NewCast(int sid) => own.Cast(sid);
    public static HandOwner NewHold(int sid) => own.Hold(sid);
    public static HandOwner NewMode(string ev) => own.Mode(ev);

    static void Diag(string key, string text, int max = 8)
    {
        diag.TryGetValue(key, out var n);
        if (n >= max) return;
        diag[key] = n + 1;
        Plugin.L.LogMessage($"GFDIAG hand-anim {text}");
    }

    static HeroModelSpec Model => HeroWar.Active?.Model;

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

    /// <summary>
    ///     切到 state。owner：这一下归谁（切成功后当前状态归它）。closing：收尾步骤（结束 / 打断时执行的 end / halt 时间线与补放的延时步骤、按住取消的 cancel 时间线）——
    ///     owner 开始以来有更新的拥有者接手了就跳过（settle-skip）。optional：状态不在模型的 hand.states 里时跳过（skip-missing），不算错。
    /// </summary>
    public static bool Play(string state, float fade, string where, HandOwner owner, bool closing = false, bool optional = false)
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
                if (optional) Diag("skip-missing-" + state, $"skip-missing state={state} at={where}: optional state, not in the hero model's hand.states (the arm rig does not provide it)", 4);
                else Diag("unknown-" + state, $"skip state={state} at={where}: not in the hero model's hand.states", 3);
                return false;
            }

            if (closing && !own.MayClose(owner))
            {
                Diag("settle-skip-" + where + "-" + state, $"settle-skip at={where} state={state} owner={owner?.ToString() ?? "-"} current-owner={Who()}", 8);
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
            Diag("play-" + where + "-" + state, $"play state={state} fade={fade:0.###}s (normalized {normalized:0.###} of {len:0.###}s) again={again} at={where} from={Current ?? "-"} owner={owner?.ToString() ?? "-"}", 6);
            Current = state;
            own.Took(owner, state);
            return true;
        }
        catch (Exception e)
        {
            Diag("error", $"error state={state} at={where}: {e.Message}", 5);
            return false;
        }
    }

    static string Who() => own.CurrentOwner?.ToString() ?? "-";

    /// <summary>
    ///     平台缺省复位（技能被打断 / 按住取消，且 mod 没写 halt / cancel）：把 who 拿掉；它在栈顶才切到下一个拥有者的状态
    ///     （栈空 = 形态里回到形态待机、形态外回到缺省状态）；被别人压在下面 / 被换底清掉就跳过（settle-skip）；没切过手什么都不做。
    /// </summary>
    public static void Settle(HandOwner who, string where, float fade = 0.12f)
    {
        var model = Model;
        if (model == null) return;
        var rest = ModeState.Current != null ? model.HandFormIdle ?? model.HandDefault : model.HandDefault;
        switch (own.Settle(who, rest, Current, out var target))
        {
            case HandSettle.Play:
                Play(target, fade, where, who);                  // who 已拿掉：不再压栈
                break;
            case HandSettle.TakenOver:
                Diag("settle-skip-" + where, $"settle-skip at={where} owner={who} current-owner={Who()}", 8);
                break;
        }
    }

    /// <summary>不再管手（施放结束、按住收尾之后）：从栈里拿掉，不动手。</summary>
    public static void Release(HandOwner who) => own.Release(who);

    /// <summary>换底（形态进出）：比 who 早开始的拥有者全部让路（它们之后的收尾跳过）。</summary>
    public static void Rebase(HandOwner who) => own.Rebase(who);

    /// <summary>按住松开成施放：这个技能的按住那一项（位置与状态）转给施放，施放被打断时由它收尾。</summary>
    public static void AdoptHold(int sid, HandOwner cast)
    {
        if (own.AdoptHold(sid, cast)) Diag("adopt-" + sid, $"adopt state={(own.Stack.TryGet(cast, out var s) ? s : "-")} to={cast} stack={own.Stack}", 4);
    }

    /// <summary>mod 写了 halt / cancel：收尾只执行它的步骤（空列表 = 什么都不做），平台不复位。</summary>
    public static void CloseByMod(string where, HandOwner who, int steps) =>
        Diag("close-by-mod-" + where, $"close-by-mod at={where} owner={who?.ToString() ?? "-"} steps={steps} current-owner={Who()}", 6);

    /// <summary>死亡 / 复活 / 换关 / 进局：换底并直接回到缺省状态（不淡入）。平台唯一无条件的复位。</summary>
    public static void Reset(string why)
    {
        var r = own.Reset(why);
        own.Rebase(r);
        var model = Model;
        if (model?.HandDefault == null) return;
        Play(model.HandDefault, 0f, "reset-" + why, r);
    }

    /// <summary>新的本地英雄 / 新的技能手实例：丢掉缓存。</summary>
    public static void Forget()
    {
        anim = null;
        animPtr = IntPtr.Zero;
        Current = null;
        own.Forget();
    }
}
