// 从零的英雄（client.json heroes 项没有 base）的纯数据部分：模型目录描述与资源路径约定。不引用 Unity / 游戏类型，loader.tests 直接编译。
// 依据见 modkit/docs/hero_from_scratch.md。
using System;
using System.Collections.Generic;
using System.Text.Json;

namespace GFMod.Loader;

/// <summary>client.json heroes[].model：SDK 从模型目录（model.json kind: hero）整理出来的资源描述。路径都相对 mod 根。</summary>
public sealed class HeroModelSpec
{
    public sealed class Bundle
    {
        public string File;                                                  // 相对 mod 根
        public bool Optional;
        public Dictionary<string, string> Prefabs = new(StringComparer.Ordinal);   // 角色（hand / teammate / body / show / show_home / selecthome）-> 包里的预制体名
    }

    public List<Bundle> Bundles = new();                                     // 后面的包覆盖前面的同名角色（可选的 Y Bot 包放最后）
    public List<string> HandStates = new();                                  // 技能手 Animator 的状态名（hand_anim 只认这些）
    public string HandDefault;                                               // 进局 / 复位时的状态（Hidden）
    public string HandFormIdle;                                              // 形态内的待机状态
    public Dictionary<string, string> Icons = new(StringComparer.Ordinal);   // head / head_big / head_shop / head_locked / addition / benediction -> PNG
    public List<string> TalentIcons = new();                                 // 觉醒图标 3 张
    public string Dir;                                                       // mod 目录（绝对路径，扫描时填）

    public static readonly string[] Roles = { "hand", "teammate", "body", "show", "show_home", "selecthome" };

    /// <summary>各角色在游戏里的资源路径后缀（modeldata 行的路径 = Res/Characters/Hero/&lt;模型号&gt;/&lt;模型号&gt; + 后缀）。</summary>
    public static string Suffix(string role) => role switch
    {
        "hand" => "",
        "teammate" => "_Teammate",
        "body" => "_Body",
        "show" => "_Show",
        "show_home" => "_Show_Home",
        "selecthome" => "_Selecthome",
        _ => null
    };

    public static string Root(int shape) => $"Res/Characters/Hero/{shape}/{shape}";

    public static string PathOf(int shape, string role) => Root(shape) + Suffix(role);

    /// <summary>游戏请求的资源路径是不是某个模型号的英雄资源；是则给出角色（hand / teammate / ...），否则 null。大小写不敏感（游戏有时会改大小写）。</summary>
    public static string RoleOf(string path, int shape)
    {
        if (string.IsNullOrEmpty(path)) return null;
        var p = path.Replace('\\', '/');
        var dot = p.LastIndexOf('.');
        if (dot > p.LastIndexOf('/')) p = p.Substring(0, dot);                // 带扩展名的写法（.prefab）
        if (p.StartsWith("Assets/", StringComparison.OrdinalIgnoreCase)) p = p.Substring(7);
        var root = Root(shape);
        if (!p.StartsWith(root, StringComparison.OrdinalIgnoreCase)) return null;
        var rest = p.Substring(root.Length);
        foreach (var role in Roles)
            if (string.Equals(rest, Suffix(role), StringComparison.OrdinalIgnoreCase)) return role;
        return null;
    }

    public static HeroModelSpec Read(JsonElement m, string modDir)
    {
        var spec = new HeroModelSpec { Dir = modDir };
        if (m.TryGetProperty("bundles", out var bs) && bs.ValueKind == JsonValueKind.Array)
            foreach (var b in bs.EnumerateArray())
            {
                var bundle = new Bundle
                {
                    File = b.GetProperty("file").GetString(),
                    Optional = b.TryGetProperty("optional", out var o) && o.ValueKind == JsonValueKind.True
                };
                if (b.TryGetProperty("prefabs", out var pf) && pf.ValueKind == JsonValueKind.Object)
                    foreach (var kv in pf.EnumerateObject()) bundle.Prefabs[kv.Name] = kv.Value.GetString();
                spec.Bundles.Add(bundle);
            }

        if (m.TryGetProperty("hand", out var hand) && hand.ValueKind == JsonValueKind.Object)
        {
            if (hand.TryGetProperty("states", out var st) && st.ValueKind == JsonValueKind.Array)
                foreach (var s in st.EnumerateArray()) spec.HandStates.Add(s.GetString());
            spec.HandDefault = hand.TryGetProperty("default", out var d) && d.ValueKind == JsonValueKind.String ? d.GetString() : null;
            spec.HandFormIdle = hand.TryGetProperty("form_idle", out var f) && f.ValueKind == JsonValueKind.String ? f.GetString() : null;
        }

        if (m.TryGetProperty("icons", out var icons) && icons.ValueKind == JsonValueKind.Object)
            foreach (var kv in icons.EnumerateObject())
            {
                if (kv.Name == "talent" && kv.Value.ValueKind == JsonValueKind.Array)
                    foreach (var t in kv.Value.EnumerateArray()) spec.TalentIcons.Add(t.GetString());
                else if (kv.Value.ValueKind == JsonValueKind.String) spec.Icons[kv.Name] = kv.Value.GetString();
            }

        return spec;
    }

    /// <summary>每个角色最终由哪个包的哪个预制体提供（后面的包覆盖前面的；可选包不存在时跳过）。exists 判断包文件在不在。</summary>
    public Dictionary<string, (string File, string Prefab)> Resolve(Func<string, bool> exists)
    {
        var map = new Dictionary<string, (string, string)>(StringComparer.Ordinal);
        foreach (var b in Bundles)
        {
            if (b.Optional && !exists(b.File)) continue;
            foreach (var kv in b.Prefabs) map[kv.Key] = (b.File, kv.Value);
        }

        return map;
    }

    /// <summary>模型目录的问题（空表示没问题）：必须有 hand 与 teammate 两个角色、技能手状态里有 default。</summary>
    public string Check()
    {
        var all = Resolve(_ => true);
        foreach (var role in new[] { "hand", "teammate" })
            if (!all.ContainsKey(role)) return $"模型没有提供 {role} 预制体";
        foreach (var role in all.Keys)
            if (Suffix(role) == null) return $"不认识的预制体角色 '{role}'";
        if (HandDefault != null && !HandStates.Contains(HandDefault)) return $"技能手的缺省状态 '{HandDefault}' 不在 states 里";
        if (HandFormIdle != null && !HandStates.Contains(HandFormIdle)) return $"技能手的形态待机状态 '{HandFormIdle}' 不在 states 里";
        return null;
    }
}
