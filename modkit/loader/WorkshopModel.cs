// 游戏内"创意工坊"（本地部分）的纯逻辑：mod 元数据、启用 / 禁用状态判定（含依赖传播）、启用状态配置、待生效变更、
// 内容清单汇总、逻辑层回报的归因与截尾。不引用 Unity / 游戏类型，loader.tests 直接编译（见 docs/workshop_ui.md）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;

namespace GFMod.Loader;

/// <summary>一个 mod 在列表里的状态。除 Enabled 外都不会被加载。</summary>
public enum ModStatus
{
    Enabled,            // 已启用（本次启动会加载）
    Disabled,           // 使用者在工坊里禁用了它
    LoadError,          // 逻辑层加载时报了错（report.json 归因到它）
    DependencyMissing,  // requires 里有没装的 mod（或依赖的依赖没装）
    DependencyDisabled, // 它依赖的 mod 被禁用了
    Conflict,           // 与其它 mod 冲突（SID / id 重复、依赖成环…）
    ParseError,         // 扫描阶段解析失败（mod.json / client.json 读不了、必填字段缺失、旧写法…）：只剔出它与依赖它的 mod
    DependencyBroken,   // 它依赖的 mod 在扫描阶段被剔出（解析失败 / 需要更新的加载器）
    LoaderTooOld,       // mod.json 的 min_loader 高于本加载器（或结构版本 gfmod 太新）："需要加载器 ≥ x.y"，同样只剔出它与依赖它的 mod
}

/// <summary>mod.json 里供界面显示的元数据。name / description 可以是字符串，也可以是 {语言: 文本}（字符串记在键 "" 下）。</summary>
public sealed class ModMeta
{
    public string Folder;
    public string Id;
    public Dictionary<string, string> Name = new();
    public string Version = "";
    public string Author = "";
    public Dictionary<string, string> Description = new();
    public string Homepage = "";
    public string Preview = "";          // mod 目录内的图片（缺省 preview.png），不存在则不显示
    public List<string> Requires = new();
    public List<string> LoadAfter = new();
    public List<string> LoadBefore = new();
    public List<string> Conflicts = new();
    public List<string> Modules = new();
    public string Error;                 // mod.json 无法解析时的原因（此时 Id 为文件夹名）

    public string DisplayName(string lang) => ActLayers.PickName(Name, lang, Id);
    public string DisplayDesc(string lang) => ActLayers.PickName(Description, lang, "");

    /// <summary>读 mod.json 的元数据；坏文件不抛异常，记在 Error 里。</summary>
    public static ModMeta Read(string dir)
    {
        var folder = Path.GetFileName(dir.TrimEnd('/', '\\'));
        var meta = new ModMeta { Folder = folder, Id = folder };
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(Path.Combine(dir, "mod.json")));
            Fill(meta, doc.RootElement);
        }
        catch (Exception e)
        {
            meta.Error = $"mod.json 无法解析: {e.Message}";
        }

        return meta;
    }

    public static void Fill(ModMeta meta, JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object) { meta.Error = "mod.json 必须是 JSON 对象"; return; }
        meta.Id = Str(root, "id") ?? meta.Id;
        meta.Version = Str(root, "version") ?? "";
        meta.Author = Str(root, "author") ?? "";
        meta.Homepage = Str(root, "homepage") ?? "";
        meta.Preview = Str(root, "preview") ?? "preview.png";
        meta.Name = Loc(root, "name");
        meta.Description = Loc(root, "description");
        meta.Requires = List(root, "requires");
        meta.LoadAfter = List(root, "load_after");
        meta.LoadBefore = List(root, "load_before");
        meta.Conflicts = List(root, "conflicts");
        meta.Modules = List(root, "modules");
    }

    static string Str(JsonElement e, string name) => e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;

    static Dictionary<string, string> Loc(JsonElement e, string name)
    {
        var map = new Dictionary<string, string>();
        if (!e.TryGetProperty(name, out var v)) return map;
        if (v.ValueKind == JsonValueKind.String) map[""] = v.GetString();
        else if (v.ValueKind == JsonValueKind.Object)
            foreach (var p in v.EnumerateObject())
                if (p.Value.ValueKind == JsonValueKind.String) map[p.Name] = p.Value.GetString();
        return map;
    }

    static List<string> List(JsonElement e, string name) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Array
            ? v.EnumerateArray().Where(x => x.ValueKind == JsonValueKind.String).Select(x => x.GetString()).ToList()
            : new List<string>();
}

/// <summary>依赖传播与冲突判定的结果。</summary>
public sealed class Resolution
{
    public List<ModInfo> Order = new();                                            // 参与加载的 mod，依赖在前（无错时即加载顺序）
    public Dictionary<string, ModInfo> ById = new(StringComparer.Ordinal);         // id -> 登记的那一份（同 id 有被禁用的另一份时是启用的那份）
    public Dictionary<string, ModStatus> Status = new(StringComparer.Ordinal);     // mod id -> 状态
    public Dictionary<string, string> Message = new(StringComparer.Ordinal);       // mod id -> 原因（状态不是 Enabled / Disabled 时有）
    public string Error;                                                           // 非空：整套 mod 不启用（现有规则：任一 mod 出错整套不启用）
}

public static class ModResolver
{
    /// <summary>禁用集按 mod id 或 mods/ 下的目录名认（解析失败的 mod 读不到可靠的 id，工坊按目录名禁用它）。</summary>
    public static bool IsDisabled(ISet<string> disabled, ModInfo mod) => disabled != null && (disabled.Contains(mod.Id) || disabled.Contains(mod.Folder));

    /// <summary>
    ///     all：扫描读到的全部 mod（含被禁用的）；disabled：使用者禁用的 id / 目录名；skipped：扫描阶段被剔出的 mod（解析失败）。
    ///     规则：被禁用的不加载，其冲突 / 校验不再计入；依赖了被禁用（或依赖链上有被禁用 / 缺失）的 mod 随之不加载；
    ///     依赖了被剔出的 mod 的随之不加载（DependencyBroken），不影响其它 mod（扫描阶段的单个 mod 出错只剔出它与依赖它的）；
    ///     其余的按依赖排序后对整套校验，出错时把冲突标给错误文本里提到的、加载顺序最靠后的 mod，整套 Error 置位（校验冲突仍是"整套不启用"）。
    /// </summary>
    public static Resolution Resolve(IReadOnlyList<ModInfo> all, ISet<string> disabled, IReadOnlyList<SkippedMod> skipped = null)
    {
        var res = new Resolution();
        disabled ??= new HashSet<string>();
        var byId = res.ById;
        // 启用的先登记：被禁用的那一份不参与 id 重复判定（同 id 的另一份按目录名禁用后不再算冲突；它在列表里显示为已禁用）
        foreach (var mod in all.OrderBy(m => IsDisabled(disabled, m) ? 1 : 0).ThenBy(m => m.Id, StringComparer.Ordinal).ThenBy(m => m.Folder, StringComparer.Ordinal))
        {
            var off = IsDisabled(disabled, mod);
            if (byId.TryGetValue(mod.Id, out var first))
            {
                if (off) continue;
                var why = $"mod id 重复: '{mod.Id}' 同时出现在 {first.Folder} 和 {mod.Folder}";
                res.Error ??= why;
                res.Status[mod.Id] = ModStatus.Conflict;
                res.Message[mod.Id] = why;
                continue;
            }

            byId[mod.Id] = mod;
            res.Status[mod.Id] = off ? ModStatus.Disabled : ModStatus.Enabled;
        }

        // 被剔出的 mod（同 id 已有能读的 mod 时以能读的为准）：依赖它的 mod 随之不加载
        var broken = new Dictionary<string, SkippedMod>(StringComparer.Ordinal);
        foreach (var sk in skipped ?? Array.Empty<SkippedMod>())
            if (!byId.ContainsKey(sk.Id) && !broken.ContainsKey(sk.Id)) broken[sk.Id] = sk;

        // 缺失 / 被剔出 / 被禁用的依赖沿 requires 传播（不动点迭代；直接依赖了被剔出的 mod 就剔出、不再计较它的其它依赖；其余缺失优先于被剔出，被剔出优先于被禁用）
        var changed = true;
        while (changed)
        {
            changed = false;
            foreach (var mod in byId.Values.OrderBy(m => m.Id, StringComparer.Ordinal))
            {
                var st = res.Status[mod.Id];
                if (st != ModStatus.Enabled && st != ModStatus.DependencyDisabled && st != ModStatus.DependencyBroken) continue;
                foreach (var dep in mod.Requires)
                {
                    if (broken.TryGetValue(dep, out var bad))
                    {
                        if (res.Status[mod.Id] != ModStatus.DependencyBroken)
                        {
                            res.Status[mod.Id] = ModStatus.DependencyBroken;
                            var badLabel = bad.Status == ModStatus.LoaderTooOld ? new LoaderNeed { Need = bad.NeedLoader ?? "" }.Label(true) : StatusText.Label(bad.Status, true);
                            res.Message[mod.Id] = $"依赖的 '{dep}' 未加载（{badLabel}）：{bad.Error}";
                            changed = true;
                        }

                        break;
                    }

                    if (!byId.TryGetValue(dep, out _))
                    {
                        var why = $"mod '{mod.Id}' 依赖的 '{dep}' 未安装";
                        res.Status[mod.Id] = ModStatus.DependencyMissing;
                        res.Message[mod.Id] = why;
                        res.Error ??= why;
                        changed = true;
                        break;
                    }

                    var ds = res.Status[dep];
                    if (ds == ModStatus.DependencyMissing && res.Status[mod.Id] != ModStatus.DependencyMissing)
                    {
                        res.Status[mod.Id] = ModStatus.DependencyMissing;
                        res.Message[mod.Id] = $"依赖的 '{dep}' 缺少它自己的依赖";
                        changed = true;
                        break;
                    }

                    if (ds == ModStatus.DependencyBroken && res.Status[mod.Id] != ModStatus.DependencyBroken)
                    {
                        res.Status[mod.Id] = ModStatus.DependencyBroken;
                        res.Message[mod.Id] = $"依赖的 '{dep}' 未加载（它依赖的 mod 被剔出）";
                        changed = true;
                        break;
                    }

                    if ((ds == ModStatus.Disabled || ds == ModStatus.DependencyDisabled) && res.Status[mod.Id] == ModStatus.Enabled)
                    {
                        res.Status[mod.Id] = ModStatus.DependencyDisabled;
                        res.Message[mod.Id] = $"依赖的 '{dep}' 已被禁用";
                        changed = true;
                    }
                }
            }
        }

        var candidates = byId.Values.Where(m => res.Status[m.Id] == ModStatus.Enabled).ToList();
        // mod.json 的 conflicts：声明的两个 mod 同时启用 -> 两个都标冲突、整套不启用（全有或全无）；说明是谁声明的
        foreach (var mod in candidates.OrderBy(m => m.Id, StringComparer.Ordinal))
        foreach (var other in mod.Conflicts.Distinct().OrderBy(x => x, StringComparer.Ordinal))
        {
            if (other == mod.Id || !byId.ContainsKey(other) || res.Status[other] != ModStatus.Enabled && res.Status[other] != ModStatus.Conflict) continue;
            var why = $"mod '{mod.Id}' 声明与 '{other}' 冲突（mod.json 的 conflicts），两者不能同时启用：禁用其中一个";
            res.Error ??= why;
            foreach (var id in new[] { mod.Id, other })
            {
                res.Status[id] = ModStatus.Conflict;
                res.Message[id] = res.Message.TryGetValue(id, out var prev) && prev != why ? prev + "\n" + why : why;
            }
        }

        if (candidates.Any(m => res.Status[m.Id] == ModStatus.Conflict))
        {
            res.Order = candidates.Where(m => res.Status[m.Id] == ModStatus.Enabled).OrderBy(m => m.Id, StringComparer.Ordinal).ToList();
            return res;
        }

        var cycle = SortByDependency(candidates, out var sorted);
        if (cycle != null)
        {
            res.Error ??= cycle;
            var ids = cycle.Substring(cycle.IndexOf(':') + 1).Split(new[] { "->" }, StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
            foreach (var id in ids)
                if (res.Status.TryGetValue(id, out var s) && s == ModStatus.Enabled) { res.Status[id] = ModStatus.Conflict; res.Message[id] = cycle; }
            res.Order = candidates.OrderBy(m => m.Id, StringComparer.Ordinal).ToList();
            return res;
        }

        res.Order = sorted;
        // 校验必须对整套做（技能 / 英雄 / 觉醒会跨 mod 引用，单独一个 mod 的前缀集合会误报）。出错时把冲突标给错误文本里提到的 mod 中加载顺序最靠后的一个。
        var err = ModScanner.ValidateSet(sorted);
        if (err != null)
        {
            res.Error ??= err;
            var culprit = RuntimeReport.Attribute(err, sorted).LastOrDefault();
            if (culprit != null)
            {
                res.Status[culprit.Id] = ModStatus.Conflict;
                res.Message[culprit.Id] = err;
            }
        }

        return res;
    }

    /// <summary>
    ///     加载顺序：依赖在前；mod.json 的 load_after / load_before 再加先后约束（只在两个 mod 都参与加载时生效，目标未安装 / 未启用时忽略）；
    ///     其余按 id 排（所有机器上顺序一致）。成环返回 "mod 依赖成环: a -> b -> a"（只有 requires 就成环）或 "mod 加载顺序成环（load_after / load_before）: …"。
    ///     candidates 的依赖必须都在 candidates 里。
    /// </summary>
    public static string SortByDependency(List<ModInfo> candidates, out List<ModInfo> sorted)
    {
        var pure = Topo(candidates, false, out sorted);
        if (pure != null) return "mod 依赖成环: " + pure;
        var withOrder = Topo(candidates, true, out sorted);
        return withOrder == null ? null : "mod 加载顺序成环（load_after / load_before）: " + withOrder;
    }

    /// <summary>按"前驱"深度优先的拓扑排序；返回成环的路径（"a -> b -> a"）或 null。</summary>
    static string Topo(List<ModInfo> candidates, bool useOrder, out List<ModInfo> sorted)
    {
        var order = new List<ModInfo>();
        sorted = order;
        var byId = candidates.ToDictionary(m => m.Id, StringComparer.Ordinal);
        var state = new Dictionary<string, int>(StringComparer.Ordinal);
        var before = new Dictionary<string, HashSet<string>>(StringComparer.Ordinal);      // id -> 必须排在它前面的 mod
        foreach (var m in candidates)
        {
            var set = new HashSet<string>(m.Requires, StringComparer.Ordinal);
            if (useOrder) foreach (var a in m.LoadAfter) if (byId.ContainsKey(a) && a != m.Id) set.Add(a);
            before[m.Id] = set;
        }

        if (useOrder)
            foreach (var m in candidates)
            foreach (var b in m.LoadBefore)
                if (byId.ContainsKey(b) && b != m.Id) before[b].Add(m.Id);

        string Visit(ModInfo mod, List<string> trail)
        {
            state.TryGetValue(mod.Id, out var s);
            if (s == 2) return null;
            trail.Add(mod.Id);
            if (s == 1) return string.Join(" -> ", trail.Skip(trail.IndexOf(mod.Id)));
            state[mod.Id] = 1;
            foreach (var dep in before[mod.Id].OrderBy(d => d, StringComparer.Ordinal))
            {
                var err = Visit(byId[dep], trail);
                if (err != null) return err;
            }

            trail.RemoveAt(trail.Count - 1);
            state[mod.Id] = 2;
            order.Add(mod);
            return null;
        }

        foreach (var mod in candidates.OrderBy(m => m.Id, StringComparer.Ordinal))
        {
            var err = Visit(mod, new List<string>());
            if (err != null) return err;
        }

        return null;
    }
}

/// <summary>
///     启用状态配置 BepInEx/gfmod/mods_enabled.json：{"disabled": ["mod_id", ...]}。缺文件 = 全部启用。
///     带 C# 插件的 mod 也是缺省启用（自动信任）；旧版本写的 csharp_trusted 等其它键读到时忽略，写回时去掉。
/// </summary>
public static class ModsEnabledConfig
{
    public const string FileName = "mods_enabled.json";

    /// <summary>解析配置内容；无法解析时返回空集合并给出原因（调用方记日志，不让坏配置拦住游戏）。</summary>
    public static HashSet<string> Parse(string json, out string warning)
    {
        warning = null;
        var set = new HashSet<string>(StringComparer.Ordinal);
        if (string.IsNullOrWhiteSpace(json)) return set;
        try
        {
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.ValueKind == JsonValueKind.Object && doc.RootElement.TryGetProperty("disabled", out var arr) && arr.ValueKind == JsonValueKind.Array)
                foreach (var e in arr.EnumerateArray())
                    if (e.ValueKind == JsonValueKind.String && !string.IsNullOrEmpty(e.GetString())) set.Add(e.GetString());
        }
        catch (Exception e)
        {
            warning = $"{FileName} 无法解析（按全部启用处理）: {e.Message}";
        }

        return set;
    }

    public static string Serialize(IEnumerable<string> disabled) =>
        JsonSerializer.Serialize(new { disabled = disabled.Distinct().OrderBy(s => s, StringComparer.Ordinal).ToArray() }, new JsonSerializerOptions { WriteIndented = true });

    public static HashSet<string> Load(string stateDir, out string warning)
    {
        warning = null;
        var path = Path.Combine(stateDir, FileName);
        try { return File.Exists(path) ? Parse(File.ReadAllText(path), out warning) : new HashSet<string>(StringComparer.Ordinal); }
        catch (Exception e) { warning = $"读 {FileName} 失败: {e.Message}"; return new HashSet<string>(StringComparer.Ordinal); }
    }

    /// <summary>先写临时文件再替换；失败返回原因。</summary>
    public static string Save(string stateDir, IEnumerable<string> disabled)
    {
        try
        {
            Directory.CreateDirectory(stateDir);
            var path = Path.Combine(stateDir, FileName);
            File.WriteAllText(path + ".tmp", Serialize(disabled), new UTF8Encoding(false));
            File.Move(path + ".tmp", path, true);
            return null;
        }
        catch (Exception e)
        {
            return e.Message;
        }
    }

    /// <summary>
    ///     把 key 设为启用 / 禁用。key 是 mod id，或解析失败的 mod 的目录名（读不到可靠的 id，按目录名禁用：下次启动不再解析它）。
    ///     启用会连带启用它依赖的所有 mod（否则它会因"依赖被禁用"仍不加载），id 与目录名两种写法都去掉；禁用只禁它自己，依赖它的 mod 显示为"依赖被禁用"。
    /// </summary>
    public static HashSet<string> SetEnabled(ISet<string> disabled, string key, bool enable, IReadOnlyList<ModInfo> all)
    {
        var result = new HashSet<string>(disabled, StringComparer.Ordinal);
        if (!enable) { result.Add(key); return result; }
        var byId = all.GroupBy(m => m.Id).ToDictionary(g => g.Key, g => g.First(), StringComparer.Ordinal);
        var byFolder = all.GroupBy(m => m.Folder).ToDictionary(g => g.Key, g => g.First(), StringComparer.Ordinal);
        var todo = new Stack<string>();
        todo.Push(key);
        var seen = new HashSet<string>(StringComparer.Ordinal);
        while (todo.Count > 0)
        {
            var cur = todo.Pop();
            if (!seen.Add(cur)) continue;
            result.Remove(cur);
            if (byId.TryGetValue(cur, out var mod) || byFolder.TryGetValue(cur, out mod))
            {
                result.Remove(mod.Id);
                result.Remove(mod.Folder);
                foreach (var dep in mod.Requires) todo.Push(dep);
            }
        }

        return result;
    }

    /// <summary>全部启用 / 全部禁用；skipped：扫描阶段被剔出的 mod，全部禁用时按目录名一并禁用。</summary>
    public static HashSet<string> SetAll(bool enable, IReadOnlyList<ModInfo> all, IEnumerable<SkippedMod> skipped = null) =>
        enable
            ? new HashSet<string>(StringComparer.Ordinal)
            : new HashSet<string>(all.Select(m => m.Id).Concat((skipped ?? Array.Empty<SkippedMod>()).Select(s => s.Folder)), StringComparer.Ordinal);
}

public sealed class PendingChange
{
    public string Id;
    public bool WillLoad;   // 下次启动后是否会加载（假 = 将不再加载）
}

public static class WorkshopPending
{
    /// <summary>本次启动时的禁用集与现在的禁用集（解析依赖后）相比，哪些 mod 的"是否加载"会变。</summary>
    public static List<PendingChange> Compute(IReadOnlyList<ModInfo> all, ISet<string> startupDisabled, ISet<string> nowDisabled, IReadOnlyList<SkippedMod> skipped = null)
    {
        var before = ModResolver.Resolve(all, startupDisabled, skipped);
        var after = ModResolver.Resolve(all, nowDisabled, skipped);
        var list = new List<PendingChange>();
        foreach (var mod in all.OrderBy(m => m.Id, StringComparer.Ordinal))
        {
            var b = before.Status.TryGetValue(mod.Id, out var sb) && sb == ModStatus.Enabled;
            var a = after.Status.TryGetValue(mod.Id, out var sa) && sa == ModStatus.Enabled;
            if (a != b) list.Add(new PendingChange { Id = mod.Id, WillLoad = a });
        }

        return list;
    }
}

public sealed class ContentGroup
{
    public string Kind;                       // 武器 / 技能 / 英雄 …
    public List<string> Items = new();        // "编号 名称"
}

public static class ContentSummary
{
    // client.json 顶层键 -> 显示名（顺序即显示顺序）。不认识的数组键原样显示键名，新增内容类型不会被漏掉。
    static readonly (string Key, string Label)[] Known =
    {
        ("weapons", "武器"), ("attacks", "武器攻击"), ("patches", "修改原版武器"), ("skills", "主动技能"), ("modes", "形态"), ("resources", "资源条"),
        ("heroes", "英雄"), ("awakens", "觉醒"), ("monsters", "怪物"), ("levels", "关卡"), ("maps", "地图"), ("acts", "幕"),
    };

    /// <summary>从 client.json 文本汇总它新增 / 修改的内容。解析失败返回空列表。</summary>
    public static List<ContentGroup> FromClientJson(string json, string lang)
    {
        var groups = new List<ContentGroup>();
        if (string.IsNullOrWhiteSpace(json)) return groups;
        try
        {
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.ValueKind != JsonValueKind.Object) return groups;
            var done = new HashSet<string>();
            foreach (var (key, label) in Known)
            {
                done.Add(key);
                Add(groups, doc.RootElement, key, label, lang);
            }

            foreach (var p in doc.RootElement.EnumerateObject())
                if (!done.Contains(p.Name)) Add(groups, doc.RootElement, p.Name, p.Name, lang);
        }
        catch (Exception)
        {
            groups.Clear();
        }

        return groups;
    }

    static void Add(List<ContentGroup> groups, JsonElement root, string key, string label, string lang)
    {
        if (!root.TryGetProperty(key, out var arr) || arr.ValueKind != JsonValueKind.Array || arr.GetArrayLength() == 0) return;
        var group = new ContentGroup { Kind = label };
        foreach (var item in arr.EnumerateArray()) group.Items.Add(ItemLabel(item, lang));
        groups.Add(group);
    }

    static string ItemLabel(JsonElement item, string lang)
    {
        if (item.ValueKind != JsonValueKind.Object) return item.ToString();
        string id = null;
        foreach (var k in new[] { "sid", "id" })
            if (item.TryGetProperty(k, out var v) && (v.ValueKind == JsonValueKind.Number || v.ValueKind == JsonValueKind.String)) { id = v.ToString(); break; }
        string name = null;
        if (item.TryGetProperty("name", out var n) && n.ValueKind == JsonValueKind.Object)
        {
            var map = new Dictionary<string, string>();
            foreach (var p in n.EnumerateObject()) if (p.Value.ValueKind == JsonValueKind.String) map[p.Name] = p.Value.GetString();
            name = ActLayers.PickName(map, lang, null);
        }

        if (id != null && name != null) return $"{id}  {name}";
        return id ?? name ?? "(无编号)";
    }

    /// <summary>mod 目录里的内容：逻辑层模块、assets/ 下的文件数（资源按顶层子目录分组）。</summary>
    public static List<ContentGroup> FromDirectory(string dir, IList<string> modules)
    {
        var groups = new List<ContentGroup>();
        if (modules != null && modules.Count > 0) groups.Add(new ContentGroup { Kind = "逻辑层模块", Items = modules.ToList() });
        var assets = Path.Combine(dir, "assets");
        if (Directory.Exists(assets))
        {
            var files = Directory.GetFiles(assets, "*", SearchOption.AllDirectories);
            var g = new ContentGroup { Kind = "资源" };
            foreach (var top in files.GroupBy(f => Path.GetRelativePath(assets, f).Replace('\\', '/').Split('/')[0]).OrderBy(x => x.Key, StringComparer.Ordinal))
                g.Items.Add($"{top.Key}  ({top.Count()} 个文件)");
            if (g.Items.Count > 0) groups.Add(g);
        }

        return groups;
    }

    public static List<ContentGroup> Of(string dir, IList<string> modules, string lang)
    {
        var clientPath = Path.Combine(dir, "client.json");
        var groups = File.Exists(clientPath) ? FromClientJson(File.ReadAllText(clientPath), lang) : new List<ContentGroup>();
        groups.AddRange(FromDirectory(dir, modules));
        return groups;
    }
}

public static class RuntimeReport
{
    /// <summary>逻辑层回报（report.json）：是否成功与失败原文。</summary>
    public static bool Parse(string json, out string error)
    {
        error = null;
        try
        {
            using var doc = JsonDocument.Parse(json);
            var root = doc.RootElement;
            if (root.TryGetProperty("ok", out var ok) && ok.ValueKind == JsonValueKind.True) return true;
            error = root.TryGetProperty("error", out var e) && e.ValueKind == JsonValueKind.String ? e.GetString() : root.ToString();
            return false;
        }
        catch (Exception e)
        {
            error = "回报无法解析: " + e.Message;
            return false;
        }
    }

    /// <summary>错误原文的末尾几行（traceback 的有用信息在最后）。</summary>
    public static string Tail(string text, int lines)
    {
        if (string.IsNullOrEmpty(text)) return "";
        var all = text.Replace("\r", "").Split('\n').Where(l => l.Trim().Length > 0).ToArray();
        return string.Join("\n", all.Skip(Math.Max(0, all.Length - lines)));
    }

    /// <summary>错误文本里提到了哪些 mod（按 id 或 mods 下的目录名，整词匹配）。一个都没提到时返回空：属于整体错误，不归到某个 mod。</summary>
    public static List<ModInfo> Attribute(string error, IEnumerable<ModInfo> mods)
    {
        var hits = new List<ModInfo>();
        if (string.IsNullOrEmpty(error)) return hits;
        foreach (var mod in mods)
        {
            var folder = Path.GetFileName(mod.Dir);
            if (Mentions(error, mod.Id) || Mentions(error, folder)) hits.Add(mod);
        }

        return hits;
    }

    static bool Mentions(string text, string word)
    {
        if (string.IsNullOrEmpty(word)) return false;
        var i = 0;
        while ((i = text.IndexOf(word, i, StringComparison.Ordinal)) >= 0)
        {
            var before = i == 0 ? ' ' : text[i - 1];
            var after = i + word.Length >= text.Length ? ' ' : text[i + word.Length];
            if (!IsWord(before) && !IsWord(after)) return true;
            i += word.Length;
        }

        return false;
    }

    static bool IsWord(char c) => char.IsLetterOrDigit(c) || c == '_';
}

/// <summary>列表里的一行（视图直接用）。</summary>
public sealed class WorkshopEntry
{
    public ModMeta Meta;
    public ModInfo Info;              // 扫描阶段被剔出的（解析失败）为 null；按目录名禁用、没解析的是 Parsed = false 的占位
    public string Dir = "";           // mod 目录（预览图 / 内容清单；被剔出的也有）
    public string Folder = "";        // mods/ 下的目录名
    public int Index;                 // 加载顺序（从 1 起）；不参与加载的为 0
    public ModStatus Status;
    public string Message = "";
    public string NeedLoader = "";    // LoaderTooOld：需要的加载器版本
    public bool UserEnabled;          // 配置里是否启用（与 Status 不同：依赖被禁用时它自己仍是"启用"）
    public bool PendingChange;        // 与本次启动时相比，下次启动后"是否加载"会变
    public bool PendingWillLoad;
    public string Id => Meta.Id;
    /// <summary>勾选框切换启用时写进禁用集的键：能解析的按 mod id，被剔出的按目录名（读不到可靠的 id；下次启动按目录名跳过、不再解析）。</summary>
    public string ToggleKey => Info != null ? Info.Id : Folder;
    public bool Skipped => Info == null;
}

public sealed class WorkshopSnapshot
{
    public List<WorkshopEntry> Entries = new();
    public int Total => Entries.Count;
    public int EnabledCount => Entries.Count(e => e.Status == ModStatus.Enabled);
    public int SkippedCount => Entries.Count(e => e.Skipped && e.UserEnabled);   // 扫描阶段被剔出（且没被禁用）的个数：整套照常生效，状态条提示
    public string Fingerprint = "";
    public bool GlobalOk;             // 本次启动整套 mod 是否生效（单个 mod 在扫描阶段被剔出不影响）
    public string GlobalMessage = ""; // 不生效的原因 / 逻辑层错误
    public List<PendingChange> Pending = new();

    public string SummaryLine() => $"共 {Total} 个，启用 {EnabledCount} 个";
}

public static class StatusText
{
    public static string Label(ModStatus s, bool zh) => s switch
    {
        ModStatus.Enabled => zh ? "已启用" : "Enabled",
        ModStatus.Disabled => zh ? "已禁用" : "Disabled",
        ModStatus.LoadError => zh ? "加载出错" : "Load error",
        ModStatus.DependencyMissing => zh ? "依赖缺失" : "Missing dependency",
        ModStatus.DependencyDisabled => zh ? "依赖被禁用" : "Dependency disabled",
        ModStatus.Conflict => zh ? "与其它 mod 冲突" : "Conflict",
        ModStatus.ParseError => zh ? "解析失败" : "Parse error",
        ModStatus.DependencyBroken => zh ? "依赖未加载" : "Dependency not loaded",
        ModStatus.LoaderTooOld => zh ? "需要更新加载器" : "Needs newer loader",
        _ => "?",
    };

    /// <summary>列表里的状态：需要更新加载器的写出版本（"需要加载器 ≥ 0.4.0"），其它同 Label。</summary>
    public static string Label(WorkshopEntry e, bool zh) =>
        e.Status == ModStatus.LoaderTooOld ? new LoaderNeed { Need = e.NeedLoader ?? "" }.Label(zh) : Label(e.Status, zh);

    /// <summary>详情 / 日志里的完整状态："解析失败：&lt;原因&gt;"、"需要加载器 ≥ x.y：&lt;原因&gt;"；其它状态与 Label 相同（原因另列）。</summary>
    public static string Describe(WorkshopEntry e, bool zh) =>
        (e.Status == ModStatus.ParseError || e.Status == ModStatus.LoaderTooOld) && !string.IsNullOrEmpty(e.Message)
            ? $"{Label(e, zh)}{(zh ? "：" : ": ")}{e.Message}"
            : Label(e, zh);

    /// <summary>不加载的原因要不要列出来（详情页的"原因"一节）。</summary>
    public static bool HasReason(ModStatus s) => s != ModStatus.Enabled && s != ModStatus.Disabled;
}

public static class WorkshopBuilder
{
    /// <summary>
    ///     由扫描结果、当前禁用集、本次启动时的禁用集、逻辑层回报拼出界面用的快照。
    ///     runtimeError：逻辑层回报的失败原文（null = 成功或还没回报）；归因到被它提到的 mod，没提到的只显示在状态条。
    /// </summary>
    public static WorkshopSnapshot Build(ScanResult scan, ISet<string> nowDisabled, ISet<string> startupDisabled, string runtimeError, string lang)
    {
        var snap = new WorkshopSnapshot { Fingerprint = scan.Fingerprint };
        var infos = scan.All;
        var res = ModResolver.Resolve(infos, nowDisabled, scan.Skipped);
        var pending = WorkshopPending.Compute(infos, startupDisabled, nowDisabled, scan.Skipped);
        snap.Pending = pending;
        var attributed = RuntimeReport.Attribute(runtimeError, scan.Mods).Select(m => m.Id).ToHashSet(StringComparer.Ordinal);

        // 顺序：先是本次启动实际加载的（加载顺序），其余按 id
        var shown = new HashSet<string>(StringComparer.Ordinal);       // 按目录认（同 id 的两份各占一行）
        void AddInfo(ModInfo info)
        {
            if (!shown.Add(info.Dir ?? info.Id)) return;
            var meta = info.Meta ?? new ModMeta { Id = info.Id, Folder = info.Folder, Version = info.Version };
            var e = new WorkshopEntry { Meta = meta, Info = info, Dir = info.Dir ?? "", Folder = info.Folder, UserEnabled = !ModResolver.IsDisabled(nowDisabled, info) };
            // 状态按"现在的配置"算：这样切换开关后列表立即反映依赖传播；"本次启动是否加载"另由 Pending 标注
            res.Status.TryGetValue(info.Id, out e.Status);
            res.Message.TryGetValue(info.Id, out var msg);
            e.Message = msg ?? "";
            if (res.ById.TryGetValue(info.Id, out var owner) && !ReferenceEquals(owner, info))      // 同 id 的另一份（被禁用的那份不登记）
            {
                e.Status = e.UserEnabled ? ModStatus.Conflict : ModStatus.Disabled;
                e.Message = e.UserEnabled ? e.Message : "";
            }
            var idx = scan.Mods.IndexOf(info);
            e.Index = idx >= 0 ? idx + 1 : 0;
            var p = pending.FirstOrDefault(x => x.Id == info.Id);
            if (p != null) { e.PendingChange = true; e.PendingWillLoad = p.WillLoad; }
            if (runtimeError != null && attributed.Contains(info.Id) && e.Status == ModStatus.Enabled)
            {
                e.Status = ModStatus.LoadError;
                e.Message = RuntimeReport.Tail(runtimeError, 8);
            }

            snap.Entries.Add(e);
        }

        foreach (var m in scan.Mods) AddInfo(m);
        foreach (var info in infos.OrderBy(m => m.Id, StringComparer.Ordinal).ThenBy(m => m.Folder, StringComparer.Ordinal)) AddInfo(info);
        // 扫描阶段被剔出的（解析失败）：照样列出、勾选框可用（按目录名禁用）；整套照常生效
        foreach (var sk in scan.Skipped)
        {
            var meta = sk.Meta ?? new ModMeta { Id = sk.Id, Folder = sk.Folder };
            if (meta.Error != null || string.IsNullOrEmpty(meta.Id)) meta.Id = sk.Folder;
            snap.Entries.Add(new WorkshopEntry
            {
                Meta = meta,
                Dir = sk.Dir ?? "",
                Folder = sk.Folder,
                Status = sk.Status,
                Message = sk.Error ?? "",
                NeedLoader = sk.NeedLoader ?? "",
                UserEnabled = !(nowDisabled != null && (nowDisabled.Contains(sk.Folder) || nowDisabled.Contains(sk.Id))),
            });
        }

        if (scan.Error != null) { snap.GlobalOk = false; snap.GlobalMessage = scan.Error; }
        else if (runtimeError != null) { snap.GlobalOk = false; snap.GlobalMessage = RuntimeReport.Tail(runtimeError, 8); }
        else snap.GlobalOk = true;
        return snap;
    }
}
