// 技能的收尾秒数（纯逻辑，离线可测；与逻辑层 _skillspec.skill_timeout / _skill.timeout_of 同一规则、同一组常量，loader.tests 核对）：
// 技能一直没收到 End / Halt（技能对象被游戏直接回收、包丢了）时，客户端在这么多秒后自己收尾（ModSkills.Tick，日志 skill timeout …）。
//   @skill(timeout=秒数) 写了就是它；否则 max(max_time + Slack, Floor)，max_time 是 SDK 按节点算出写进 client.json 的最长时长；
//   max_time 为 null（时长由按住决定：continuous 的 Beam、不自动发射的 Charge）= 不超时，跟着技能对象（被别的技能占用时收尾，why=gone）；
//   旧的 client.json 没有 max_time：按 Floor（以前写死的 20 秒）。怪物技能 repeat_from 每走一遍重新计时。
// 审计 P0-4：以前客户端写死 20 秒（ModSkills.Tick）、逻辑层 30 秒；Timer 允许 30 秒 × 100 次、16 个节点，20 秒时客户端单方面收尾而逻辑层还在跑，按住超过 20 秒的光束被切断。
using System;

namespace GFMod.Loader;

public static class SkillTimeout
{
    public const double Floor = Spec.Skill.TimeoutFloor;         // _skillspec.SKILL_TIMEOUT_FLOOR
    public const double Slack = Spec.Skill.TimeoutSlack;         // _skillspec.SKILL_TIMEOUT_SLACK
    public const double MaxSeconds = Spec.Skill.MaxSeconds;      // _skillspec.SKILL_MAX_SECONDS（构建时的上限，这里只用于日志 / 核对）

    /// <summary>这一行技能的收尾秒数；null = 不超时。</summary>
    public static double? Seconds(SkillRow row)
    {
        if (row == null) return Floor;
        if (row.Timeout is double t) return t;
        if (!row.HasMaxTime) return Floor;
        return row.MaxTime is double m ? Math.Max(m + Slack, Floor) : null;
    }

    /// <summary>从 clock（施放开始 / 怪物技能这一遍开始）算起是否已超时。</summary>
    public static bool Expired(double? seconds, double clock, double now) => seconds is double s && now - clock > s;

    public static string Describe(double? seconds) => seconds is double s ? s.ToString("0.##") + "s" : "none";
}
