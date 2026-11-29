// @skill 的按键与技能栏。完全不进原版输入体系：自己的 MonoBehaviour 每帧读键（按下 / 按住 / 松开），
// 本地先查（活着、没开界面、鼠标锁定在游戏里、冷却好了、没有别的 mod 技能在放），蓄力技能本地计算蓄力比例，
// 松开（或按下即放）时调通用入口 SkillManager.InitSkill(英雄ID, 客户端动作号, SID, 技能实例号, true, …)；
// 它同步执行技能委托（ModSkills 的解释器）再发开始包。其余禁止（眩晕、沉默等）由 InitSkill 内部的 IsCanUseSkill 兜底（返回 null）。
// 技能栏：自绘一排图标（或名字首字）、键名、冷却遮罩与读秒、蓄力进度条，跟随战内 HUD 显隐。日志关键字 GFDIAG skill。
using System;
using System.Collections.Generic;
using System.IO;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using SkillBolt;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

public class SkillTicker : MonoBehaviour
{
    public SkillTicker(IntPtr ptr) : base(ptr) { }

    static readonly List<(float At, Action Fn)> later = new();

    public static void Later(float seconds, Action fn) => later.Add((Time.time + seconds, fn));

    void Update()
    {
        if (!Plugin.Active) return;
        try
        {
            SkillInput.Tick();
            ModSkills.Tick(Time.time);
            for (var k = later.Count - 1; k >= 0; k--)
            {
                if (later[k].At > Time.time) continue;
                var fn = later[k].Fn;
                later.RemoveAt(k);
                fn();
            }
        }
        catch (Exception e)
        {
            SkillDiag.Error("tick", e);
        }
    }

    void LateUpdate()
    {
        if (!Plugin.Active) return;
        try
        {
            FovTween.LateTick();
            HitStop.Tick();
            LaunchFx.LateTick();
            SkillBar.Tick();
        }
        catch (Exception e)
        {
            SkillDiag.Error("late-tick", e);
        }
    }
}

sealed class SkillBinding
{
    public SkillRow Row;
    public KeyCode Key;
    public string KeyName;
    public readonly SkillKeyState State = new();
}

static class SkillInput
{
    static readonly Dictionary<int, double> pendingCharge = new();
    public static readonly List<SkillBinding> Bindings = new();
    static int boundHero = -1;

    public static void Reset()
    {
        Bindings.Clear();
        boundHero = -1;
        pendingCharge.Clear();
        SkillBar.Rebuild();
    }

    /// <summary>InitSkill 同步执行技能委托时，解释器从这里取这次的蓄力比例（只取一次）。</summary>
    public static double TakePendingCharge(int sid)
    {
        if (!pendingCharge.TryGetValue(sid, out var r)) return 0;
        pendingCharge.Remove(sid);
        return r;
    }

    static void Rebind(HeroRow hero)
    {
        Bindings.Clear();
        boundHero = hero.Sid;
        foreach (var (key, sid) in hero.ExtraSkills)
        {
            var row = ModSkills.Find(sid);
            if (row == null || key == null) continue;
            if (!Enum.TryParse<KeyCode>(key, out var code))
            {
                SkillDiag.Log("skill-key-bad-" + key, $"skill key-bad hero={hero.Sid} sid={sid} key={key}", 3);
                continue;
            }

            Bindings.Add(new SkillBinding { Row = row, Key = code, KeyName = key });
        }

        SkillDiag.Log("skill-bind-" + hero.Sid, $"skill bind hero={hero.Sid} keys={string.Join(",", Bindings.ConvertAll(b => b.KeyName + "=" + b.Row.Sid))}", 5);
        SkillBar.Rebuild();
    }

    /// <summary>此刻本地允许操作（与具体技能无关的部分）；不允许时返回原因。</summary>
    static string Blocked()
    {
        var obj = HeroCtrlMgr.HeroObj;
        if (obj == null) return "no-hero";
        var prop = obj.playerProp;
        if (prop != null && prop.Dead != 0) return "dead";
        if (PCWarPanelManager.HadPanelShow()) return "panel";
        if (Cursor.lockState != CursorLockMode.Locked) return "cursor";
        return null;
    }

    public static double Remaining(SkillRow row)
    {
        try { return CoolDownManager.Get?.GetCD(HeroCtrlMgr.HeroID, row.Sid, 0) ?? 0; }
        catch { return 0; }
    }

    public static double Total(SkillRow row)
    {
        try
        {
            var t = CoolDownManager.Get?.GetSumTime(HeroCtrlMgr.HeroID, row.Sid, 0) ?? 0;
            return t > 0 ? t : row.Cooldown;
        }
        catch { return row.Cooldown; }
    }

    public static void Tick()
    {
        var hero = HeroWar.Active;
        if (hero == null || hero.ExtraSkills.Count == 0)
        {
            if (Bindings.Count > 0 || boundHero >= 0) Reset();
            return;
        }

        if (boundHero != hero.Sid) Rebind(hero);
        if (Bindings.Count == 0) return;
        var blocked = Blocked();
        var busy = ModSkills.BusyLocal;
        var now = Time.time;
        foreach (var b in Bindings)
        {
            var down = Input.GetKeyDown(b.Key);
            var up = Input.GetKeyUp(b.Key);
            var cooling = Remaining(b.Row) > 0.01;
            var can = blocked == null && !cooling && !busy;
            var d = SkillInputLogic.Step(b.State, down, up, can, b.Row.Hold, b.Row.ChargeTime, now, out var ratio);
            if (down && !can)
                SkillDiag.Log($"skill-key-refused-{b.Row.Sid}-{blocked}-{cooling}-{busy}", $"skill key refused sid={b.Row.Sid} key={b.KeyName} blocked={blocked ?? "-"} cooling={cooling} busy={busy}", 10);
            switch (d)
            {
                case SkillDecision.StartCharge:
                    SkillDiag.Log("skill-charge-" + b.Row.Sid, $"skill charge-start sid={b.Row.Sid} key={b.KeyName}", 10);
                    break;
                case SkillDecision.Cancel:
                    SkillDiag.Log("skill-cancel-" + b.Row.Sid, $"skill charge-cancel sid={b.Row.Sid} reason={blocked ?? (cooling ? "cooling" : "busy")}", 10);
                    break;
                case SkillDecision.Fire:
                    Fire(b, ratio);
                    break;
            }
        }
    }

    static void Fire(SkillBinding b, double ratio)
    {
        var sid = b.Row.Sid;
        try
        {
            var pc = HeroCtrlMgr.HeroObj?.PlayerCom;
            var map = pc?.Sid2Id;
            if (map == null || !map.ContainsKey(sid))
            {
                // 逻辑层没把这个技能加给英雄（英雄声明里没有它，或 mod 没在逻辑层启用）
                SkillDiag.Log("skill-not-owned-" + sid, $"skill fire-refused sid={sid} reason=not-owned (Sid2Id has no entry)", 5);
                return;
            }

            var performId = map[sid];
            pendingCharge[sid] = ratio;
            var actNum = SkillManager.GetClientActNum();
            var skill = SkillManager.InitSkill(HeroCtrlMgr.HeroID, actNum, sid, performId, true, null, new SkillCusData(), 0, false, 0, false);
            pendingCharge.Remove(sid);
            SkillDiag.Log("skill-init-" + sid, $"skill InitSkill sid={sid} performId={performId} act={actNum} charge={ratio:0.000} result={(skill != null ? "ok" : "null (IsCanUseSkill refused: forbid / Enable / energy)")}", 20);
        }
        catch (Exception e)
        {
            pendingCharge.Remove(sid);
            SkillDiag.Error($"fire sid={sid}", e);
        }
    }
}

/// <summary>自绘技能栏：屏幕下方一排格子（位置见配置 SkillBar.*），不碰原版 HUD。</summary>
static class SkillBar
{
    const float Size = 64f, Gap = 10f;
    static Canvas canvas;
    static readonly List<Slot> slots = new();
    public static float AnchorX = 0.5f, OffsetX = 330f, OffsetY = 110f;

    sealed class Slot
    {
        public SkillBinding B;
        public RectTransform Mask;
        public Text Count, Key;
        public RectTransform Bar;
        public GameObject BarBack;
    }

    public static void Rebuild()
    {
        try
        {
            if (canvas != null) UiKit.Clear(canvas.transform);
            slots.Clear();
            if (SkillInput.Bindings.Count == 0)
            {
                if (canvas != null) canvas.gameObject.SetActive(false);
                return;
            }

            if (canvas == null) canvas = UiKit.NewOverlayCanvas("gfmod_skillbar", 5);
            var lang = ClientTables.CurrentLanguageCode();
            for (var i = 0; i < SkillInput.Bindings.Count; i++)
            {
                var b = SkillInput.Bindings[i];
                var root = UiKit.NewRect(canvas.transform, "slot" + b.Row.Sid, new Vector2(Size, Size), Vector2.zero);
                root.anchorMin = root.anchorMax = new Vector2(AnchorX, 0f);
                root.pivot = new Vector2(0f, 0f);
                root.anchoredPosition = new Vector2(OffsetX + i * (Size + Gap), OffsetY);
                UiKit.NewImage(root, "back", null, new Color(0f, 0f, 0f, 0.55f), new Vector2(Size, Size), Vector2.zero);
                var icon = LoadIcon(b.Row);
                if (icon != null) UiKit.NewImage(root, "icon", icon, Color.white, new Vector2(Size - 8, Size - 8), Vector2.zero);
                else
                {
                    var name = ModSkills.Text(b.Row.Name, lang) ?? b.Row.Sid.ToString();
                    UiKit.NewTmp(root, "glyph", name.Length > 0 ? name.Substring(0, 1) : "?", 34f, new Color(1f, 0.93f, 0.78f), new Vector2(Size, Size), Vector2.zero);
                }

                var mask = UiKit.NewImage(root, "cd", null, new Color(0f, 0f, 0f, 0.6f), new Vector2(Size, Size), Vector2.zero).rectTransform;
                mask.pivot = new Vector2(0.5f, 0f);
                mask.anchoredPosition = new Vector2(0, -Size / 2);
                var count = UiKit.NewText(root, "count", "", 22, Color.white, new Vector2(Size, Size), Vector2.zero);
                var key = UiKit.NewText(root, "key", b.KeyName, 14, new Color(1f, 0.85f, 0.4f), new Vector2(Size - 6, 18), new Vector2(0, Size / 2 - 10), TextAnchor.UpperLeft);
                var barBack = UiKit.NewImage(root, "chargeback", null, new Color(0f, 0f, 0f, 0.6f), new Vector2(Size, 6), new Vector2(0, -Size / 2 - 7));
                var bar = UiKit.NewImage(barBack.transform, "charge", null, new Color(1f, 0.75f, 0.2f, 0.95f), new Vector2(Size, 6), Vector2.zero).rectTransform;
                bar.pivot = new Vector2(0f, 0.5f);
                bar.anchoredPosition = new Vector2(-Size / 2, 0);
                barBack.gameObject.SetActive(false);
                slots.Add(new Slot { B = b, Mask = mask, Count = count, Key = key, Bar = bar, BarBack = barBack.gameObject });
            }

            canvas.gameObject.SetActive(false);
        }
        catch (Exception e)
        {
            SkillDiag.Error("skillbar build", e);
        }
    }

    static Sprite LoadIcon(SkillRow row)
    {
        if (string.IsNullOrEmpty(row.Icon) || row.ModDir == null) return null;
        try
        {
            var path = Path.Combine(row.ModDir, row.Icon);
            if (!File.Exists(path)) return null;
            var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false);
            if (!ImageConversion.LoadImage(tex, (Il2CppStructArray<byte>)File.ReadAllBytes(path))) return null;
            return Sprite.Create(tex, new Rect(0, 0, tex.width, tex.height), new Vector2(0.5f, 0.5f), 100f, 0);
        }
        catch (Exception e)
        {
            SkillDiag.Error("icon " + row.Icon, e);
            return null;
        }
    }

    /// <summary>战内 HUD 可见时才显示：有 mod 英雄、没开界面、鼠标锁定在游戏里。</summary>
    public static void Tick()
    {
        if (canvas == null || slots.Count == 0) return;
        var show = HeroWar.Active != null && HeroCtrlMgr.HeroObj != null && !PCWarPanelManager.HadPanelShow() && Cursor.lockState == CursorLockMode.Locked;
        if (canvas.gameObject.activeSelf != show) canvas.gameObject.SetActive(show);
        if (!show) return;
        foreach (var s in slots)
        {
            var rem = SkillInput.Remaining(s.B.Row);
            var frac = (float)SkillMath.CooldownFraction(rem, SkillInput.Total(s.B.Row));
            s.Mask.sizeDelta = new Vector2(Size, Size * frac);
            s.Count.text = SkillMath.CooldownText(rem);
            var charging = s.B.State.Charging;
            if (s.BarBack.activeSelf != charging) s.BarBack.SetActive(charging);
            if (charging) s.Bar.sizeDelta = new Vector2(Size * (float)s.B.State.LastRatio, 6);
        }
    }
}
