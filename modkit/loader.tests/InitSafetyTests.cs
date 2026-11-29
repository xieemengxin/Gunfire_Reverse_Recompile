// 初始化期读表的静态检查（实机出过：545be5cd 给 StateManager 打诊断补丁，插件加载即崩）。插件 Load 时游戏的表还没就绪，平台只允许
// 被动的 Harmony 补丁（表的取数入口 Postfix 补行、按 ID 查表的 Postfix 兜底）和表就绪后才跑的查询（ClientTables 的时机）。两条规则：
//  1. 补丁目标的类初始化：给类型 T 的方法打补丁时，Il2CppInterop 先跑 T 的包装类型的类初始化（il2cpp_runtime_class_init → 游戏的静态构造）。
//     T 的静态构造里建游戏对象（static readonly 的游戏类字段，StateManager.defaultObject 就是）就可能读表。
//     这种目标要么在 InitAllow.ClassInitReadsTables（核对过会读表：禁止），要么在 InitAllow.ClassInitReviewed（核对过不读表，写依据）。
//  2. 初始化路径上直接读表：读插件 dll 的 IL，从初始化入口（插件 Load、各静态构造（含静态字段初始化）、Install / Init、
//     Harmony 在打补丁时调用的 Prepare / TargetMethod / TargetMethods / Cleanup）沿 call / callvirt / newobj / ldftn 走，
//     可达的方法里出现 TableData.X.GetData / GetNormalData / GetPressData、Singleton<DataHelper.X>.Instance、TableDataManager.Instance / Init、
//     反射取 "GetData" 一类方法名、或碰 ClassInitReadsTables 里的类型的，要在 InitAllow.Reads 登记并写明时机理由；Load 与静态构造本身不能登记。
//     不覆盖：AddComponent 之后游戏回调的 Awake / Update、虚调用 / 接口调用的实现（只按 IL 里写死的目标走）。
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Text.RegularExpressions;
using Emit = System.Reflection.Emit;

static class InitSafetyTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} {name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    public static int Run()
    {
        failures = 0;
        var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
        PatchTargets(modkit);
        foreach (var (dir, rel) in new[] { ("loader", "out/plugins/GFMod.Loader/GFMod.Loader.dll"), ("devconsole", "out/plugins/GFMod.DevConsole/GFMod.DevConsole.dll") })
            DirectReads(Path.Combine(modkit, dir, rel), dir);
        return failures;
    }

    // ---------------- 规则一：补丁目标的类初始化 ----------------

    static readonly Regex TargetRe = new(@"\[HarmonyPatch\(typeof\(([\w\.]+)\)|AccessTools\.\w+\(typeof\(([\w\.]+)\)");

    /// <summary>源码里的补丁目标类型（[HarmonyPatch(typeof(X)…] 与 AccessTools.Method(typeof(X), …)）。</summary>
    public static IEnumerable<string> Targets(string source)
    {
        foreach (Match m in TargetRe.Matches(source))
            yield return m.Groups[1].Success ? m.Groups[1].Value : m.Groups[2].Value;
    }

    sealed class DumpType
    {
        public string Full, Kind;
        public bool Cctor;
        public List<(string Type, string Name)> StaticReadonly = new();
    }

    static readonly Regex HeaderRe = new(@"\b(class|struct|enum|interface)\s+([\w\.`]+)");
    static readonly Regex ReadonlyRe = new(@"\bstatic readonly ([\w\.]+)(<[^;=]*>)?(\[\])? (\w+)\s*(=[^;]*)?;");

    static Dictionary<string, DumpType> LoadDump(string path)
    {
        var types = new Dictionary<string, DumpType>(StringComparer.Ordinal);
        var ns = "";
        DumpType cur = null;
        foreach (var raw in File.ReadLines(path))
        {
            if (raw.StartsWith("// Namespace: ", StringComparison.Ordinal)) { ns = raw.Substring(14).Trim(); continue; }
            if (raw.Length > 0 && raw[0] != '\t' && raw.Contains(" // TypeDefIndex: ", StringComparison.Ordinal))
            {
                var m = HeaderRe.Match(raw);
                if (!m.Success) { cur = null; continue; }
                var full = (ns.Length > 0 ? ns + "." : "") + m.Groups[2].Value.Split('`')[0];
                if (!types.TryGetValue(full, out cur)) types[full] = cur = new DumpType { Full = full, Kind = m.Groups[1].Value };
                continue;
            }

            if (cur == null || raw.Length < 2 || raw[0] != '\t') continue;
            if (raw.Contains(" .cctor()", StringComparison.Ordinal)) { cur.Cctor = true; continue; }
            if (raw.IndexOf('(') >= 0) continue;
            var f = ReadonlyRe.Match(raw);
            if (f.Success) cur.StaticReadonly.Add((f.Groups[1].Value + (f.Groups[3].Success ? "[]" : ""), f.Groups[4].Value));
        }

        return types;
    }

    static readonly string[] EngineNs = { "System", "UnityEngine", "Unity.", "Mono", "Microsoft", "TMPro", "Newtonsoft", "Il2Cpp" };

    static bool IsGameNs(string full) => !EngineNs.Any(p => full.StartsWith(p, StringComparison.Ordinal));

    static DumpType Resolve(Dictionary<string, DumpType> dump, string name)
    {
        if (dump.TryGetValue(name, out var t)) return t;
        var hits = dump.Values.Where(d => d.Full.EndsWith("." + name, StringComparison.Ordinal)).ToList();     // 源码靠 using 省了命名空间
        return hits.Count == 1 ? hits[0] : hits.FirstOrDefault(d => IsGameNs(d.Full));
    }

    /// <summary>静态构造里建游戏对象的字段（static readonly、类型是游戏里的 class，数组 / 集合 / 字符串 / 引擎类型不算）。</summary>
    static List<string> BuildsGameObjects(Dictionary<string, DumpType> dump, DumpType t)
    {
        var outList = new List<string>();
        if (!t.Cctor) return outList;
        foreach (var (type, name) in t.StaticReadonly)
        {
            if (type.EndsWith("[]", StringComparison.Ordinal)) continue;
            var ft = Resolve(dump, type);
            if (ft != null && ft.Kind == "class" && IsGameNs(ft.Full)) outList.Add($"{type} {name}");
        }

        return outList;
    }

    /// <summary>补丁目标的判定：null = 可以；否则是不可以的理由。</summary>
    static string Judge(Dictionary<string, DumpType> dump, string target)
    {
        var t = Resolve(dump, target);
        if (t == null || !IsGameNs(t.Full)) return null;           // 不是游戏的类型（引擎 / 插件自己的）
        if (InitAllow.ClassInitReadsTables.TryGetValue(t.Full, out var why)) return $"类初始化会读表，不能打补丁：{why}";
        var built = BuildsGameObjects(dump, t);
        if (built.Count == 0 || InitAllow.ClassInitReviewed.ContainsKey(t.Full)) return null;
        return $"静态构造里建游戏对象（{string.Join(", ", built)}），打补丁会在插件加载时先跑它；核对它的构造不读表后写进 InitAllow.ClassInitReviewed 并注明依据，读表就换个补丁点";
    }

    static void PatchTargets(string modkit)
    {
        var dumpPath = Path.Combine(modkit, "dev/build/stubs/work/dump/dump.cs");
        if (!File.Exists(dumpPath)) { Console.WriteLine("skip 补丁目标类初始化检查：没有 " + dumpPath + "（Il2CppDumper 的输出）"); return; }
        var dump = LoadDump(dumpPath);

        // 自检：这次实机的调用形态（545be5cd 的 StateAddDiagPatch）必须被拦下，且不靠清单也认得出（defaultObject）
        var form = "[HarmonyPatch(typeof(StateManager), nameof(StateManager.AddState),\n    new[] { typeof(int), typeof(int), typeof(int), typeof(int), typeof(float), typeof(float), typeof(int), typeof(int) })]";
        var sm = Resolve(dump, "StateManager");
        Check("补丁目标类初始化检查：认得出 545be5cd 的 StateManager 补丁（清单 + 静态构造建 defaultObject）",
              Targets(form).SequenceEqual(new[] { "StateManager" }) && Judge(dump, "StateManager") != null && sm != null &&
              BuildsGameObjects(dump, sm).Any(s => s.EndsWith(" defaultObject", StringComparison.Ordinal)),
              sm == null ? "dump 里没有 StateManager" : string.Join(", ", BuildsGameObjects(dump, sm)));

        var bad = new List<string>();
        var seen = new HashSet<string>();
        foreach (var dir in new[] { "loader", "devconsole" })
        foreach (var f in Directory.GetFiles(Path.Combine(modkit, dir), "*.cs"))
        foreach (var target in Targets(File.ReadAllText(f)))
        {
            seen.Add(target);
            var why = Judge(dump, target);
            if (why != null) bad.Add($"{Path.GetFileName(f)}: {target}：{why}");
        }

        Check($"补丁目标的类初始化不读表（核对 {seen.Count} 个目标类型）", bad.Count == 0, "\n  " + string.Join("\n  ", bad.Distinct()));
    }

    // ---------------- 规则二：初始化路径上直接读表 ----------------

    static readonly Dictionary<ushort, Emit.OperandType> Ops = typeof(Emit.OpCodes).GetFields(BindingFlags.Public | BindingFlags.Static)
        .Select(f => (Emit.OpCode)f.GetValue(null)).GroupBy(o => (ushort)o.Value).ToDictionary(g => g.Key, g => g.First().OperandType);

    static readonly HashSet<string> TableGetters = new(StringComparer.Ordinal) { "GetData", "GetNormalData", "GetPressData" };
    static readonly HashSet<string> HarmonyInitHooks = new(StringComparer.Ordinal) { "Prepare", "TargetMethod", "TargetMethods", "Cleanup" };
    static readonly Regex DataSingleton = new(@"(^|\.)Singleton<DataHelper\.\w+>$");
    static readonly Regex GuardRe = new(@"guard=([\w\.]+::\w+)");

    /// <summary>外部方法引用是不是读表：null = 不是；否则是说明。</summary>
    public static string Classify(string parent, string name)
    {
        if (parent.StartsWith("TableData.", StringComparison.Ordinal) && TableGetters.Contains(name)) return $"{parent}.{name}()";
        if (parent == "DataHelper.TableDataManager" && (name == "get_Instance" || name == "Init")) return $"{parent}.{name}";
        if (DataSingleton.IsMatch(parent) && (name == "get_Instance" || name == "get_instance" || name == "GetInstance")) return $"{parent}.Instance";
        if (InitAllow.ClassInitReadsTables.ContainsKey(parent)) return $"{parent}.{name}（类初始化读表的类型）";
        return null;
    }

    sealed class Names : ISignatureTypeProvider<string, object>
    {
        public string GetArrayType(string e, ArrayShape s) => e + "[,]";
        public string GetByReferenceType(string e) => e + "&";
        public string GetFunctionPointerType(MethodSignature<string> s) => "fnptr";
        public string GetGenericInstantiation(string g, ImmutableArray<string> a) => $"{g}<{string.Join(",", a)}>";
        public string GetGenericMethodParameter(object c, int i) => "!!" + i;
        public string GetGenericTypeParameter(object c, int i) => "!" + i;
        public string GetModifiedType(string m, string u, bool r) => u;
        public string GetPinnedType(string e) => e;
        public string GetPointerType(string e) => e + "*";
        public string GetPrimitiveType(PrimitiveTypeCode c) => c.ToString();
        public string GetSZArrayType(string e) => e + "[]";
        public string GetTypeFromDefinition(MetadataReader r, TypeDefinitionHandle h, byte k) => DefName(r, h);
        public string GetTypeFromReference(MetadataReader r, TypeReferenceHandle h, byte k) => RefName(r, h);
        public string GetTypeFromSpecification(MetadataReader r, object c, TypeSpecificationHandle h, byte k) => r.GetTypeSpecification(h).DecodeSignature(this, c);
    }

    static string Strip(string n) => n.Split('`')[0];

    static string DefName(MetadataReader md, TypeDefinitionHandle h)
    {
        var td = md.GetTypeDefinition(h);
        var decl = td.GetDeclaringType();
        if (!decl.IsNil) return DefName(md, decl) + "/" + Strip(md.GetString(td.Name));
        var ns = md.GetString(td.Namespace);
        return (ns.Length > 0 ? ns + "." : "") + Strip(md.GetString(td.Name));
    }

    static string RefName(MetadataReader md, TypeReferenceHandle h)
    {
        var tr = md.GetTypeReference(h);
        var name = Strip(md.GetString(tr.Name));
        if (tr.ResolutionScope.Kind == HandleKind.TypeReference) return RefName(md, (TypeReferenceHandle)tr.ResolutionScope) + "." + name;
        var ns = md.GetString(tr.Namespace);
        return (ns.Length > 0 ? ns + "." : "") + name;
    }

    static string ParentName(MetadataReader md, EntityHandle parent, Names prov) => parent.Kind switch
    {
        HandleKind.TypeReference => RefName(md, (TypeReferenceHandle)parent),
        HandleKind.TypeDefinition => DefName(md, (TypeDefinitionHandle)parent),
        HandleKind.TypeSpecification => md.GetTypeSpecification((TypeSpecificationHandle)parent).DecodeSignature(prov, null),
        _ => "",
    };

    static string AttrName(MetadataReader md, CustomAttribute ca)
    {
        if (ca.Constructor.Kind != HandleKind.MemberReference) return "";
        var p = md.GetMemberReference((MemberReferenceHandle)ca.Constructor).Parent;
        return p.Kind == HandleKind.TypeReference ? RefName(md, (TypeReferenceHandle)p) : "";
    }

    static void DirectReads(string dll, string label)
    {
        if (!File.Exists(dll)) { Console.WriteLine($"skip 初始化期读表检查 {label}：没有 {dll}（先跑 {label}/build.sh）"); return; }
        using var fs = File.OpenRead(dll);
        using var pe = new PEReader(fs);
        var md = pe.GetMetadataReader();
        var prov = new Names();

        var name = new Dictionary<MethodDefinitionHandle, string>();
        var edges = new Dictionary<MethodDefinitionHandle, List<MethodDefinitionHandle>>();
        var reads = new Dictionary<MethodDefinitionHandle, List<string>>();
        var fields = new Dictionary<MethodDefinitionHandle, HashSet<string>>();     // 方法里读写的本程序集字段（"类型::字段"）
        var roots = new List<(MethodDefinitionHandle M, string Why)>();
        foreach (var th in md.TypeDefinitions)
        {
            var td = md.GetTypeDefinition(th);
            var tname = DefName(md, th);
            var isPatch = td.GetCustomAttributes().Any(c => AttrName(md, md.GetCustomAttribute(c)) == "HarmonyLib.HarmonyPatch");
            var isPlugin = td.BaseType.Kind == HandleKind.TypeReference && RefName(md, (TypeReferenceHandle)td.BaseType).EndsWith("BasePlugin", StringComparison.Ordinal);
            foreach (var mh in td.GetMethods())
            {
                var m = md.GetMethodDefinition(mh);
                var mname = md.GetString(m.Name);
                name[mh] = tname + "::" + mname;
                if (isPlugin && mname == "Load") roots.Add((mh, "插件 Load"));
                else if (mname == ".cctor") roots.Add((mh, "静态构造 / 静态字段初始化"));
                else if (mname == "Install" || mname == "Init") roots.Add((mh, "初始化入口 " + mname));
                else if (isPatch && HarmonyInitHooks.Contains(mname)) roots.Add((mh, "Harmony 打补丁时调用的 " + mname));

                var e = edges[mh] = new List<MethodDefinitionHandle>();
                var r = reads[mh] = new List<string>();
                var fl = fields[mh] = new HashSet<string>(StringComparer.Ordinal);
                if (m.RelativeVirtualAddress == 0) continue;
                var il = pe.GetMethodBody(m.RelativeVirtualAddress).GetILReader();
                while (il.RemainingBytes > 0)
                {
                    ushort op = il.ReadByte();
                    if (op == 0xFE) op = (ushort)(0xFE00 | il.ReadByte());
                    switch (Ops[op])
                    {
                        case Emit.OperandType.InlineNone: break;
                        case Emit.OperandType.ShortInlineBrTarget: case Emit.OperandType.ShortInlineI: case Emit.OperandType.ShortInlineVar: il.ReadByte(); break;
                        case Emit.OperandType.InlineVar: il.ReadUInt16(); break;
                        case Emit.OperandType.InlineI8: case Emit.OperandType.InlineR: il.ReadInt64(); break;
                        case Emit.OperandType.InlineSwitch: { var n = il.ReadInt32(); for (var i = 0; i < n; i++) il.ReadInt32(); break; }
                        case Emit.OperandType.InlineField:
                        {
                            var h = MetadataTokens.EntityHandle(il.ReadInt32());
                            if (h.Kind == HandleKind.FieldDefinition)
                            {
                                var fd = md.GetFieldDefinition((FieldDefinitionHandle)h);
                                fl.Add(DefName(md, fd.GetDeclaringType()) + "::" + md.GetString(fd.Name));
                            }

                            break;
                        }
                        case Emit.OperandType.InlineString:
                        {
                            var s = md.GetUserString(MetadataTokens.UserStringHandle(il.ReadInt32() & 0xFFFFFF));
                            if (TableGetters.Contains(s)) r.Add($"反射取表方法 \"{s}\"");
                            break;
                        }
                        case Emit.OperandType.InlineMethod:
                        {
                            var h = MetadataTokens.EntityHandle(il.ReadInt32());
                            if (h.Kind == HandleKind.MethodSpecification) h = md.GetMethodSpecification((MethodSpecificationHandle)h).Method;
                            if (h.Kind == HandleKind.MethodDefinition) e.Add((MethodDefinitionHandle)h);
                            else if (h.Kind == HandleKind.MemberReference)
                            {
                                var mr = md.GetMemberReference((MemberReferenceHandle)h);
                                string parent;
                                try { parent = ParentName(md, mr.Parent, prov); }
                                catch { parent = ""; }
                                var why = Classify(parent, md.GetString(mr.Name));
                                if (why != null) r.Add(why);
                            }

                            break;
                        }
                        default: il.ReadInt32(); break;
                    }
                }
            }
        }

        // 自检：读表的调用形态认得出（Looks.EnsureRegistered 里的 TableData.weapondata.GetData()）、插件 Load 是入口
        if (label == "loader")
            Check("初始化期读表检查：认得出 TableData.X.GetData() 调用与插件 Load 入口",
                  reads.Any(kv => name[kv.Key].EndsWith("Looks::EnsureRegistered", StringComparison.Ordinal) && kv.Value.Contains("TableData.weapondata.GetData()")) &&
                  roots.Any(x => name[x.M] == "GFMod.Loader.Plugin::Load"));

        var from = new Dictionary<MethodDefinitionHandle, MethodDefinitionHandle?>();
        var rootWhy = new Dictionary<MethodDefinitionHandle, string>();
        var queue = new Queue<MethodDefinitionHandle>();
        foreach (var (m, why) in roots)
            if (!from.ContainsKey(m)) { from[m] = null; rootWhy[m] = why; queue.Enqueue(m); }
        while (queue.Count > 0)
        {
            var m = queue.Dequeue();
            foreach (var n in edges[m])
                if (!from.ContainsKey(n)) { from[n] = m; queue.Enqueue(n); }
        }

        string PathOf(MethodDefinitionHandle m)
        {
            var chain = new List<string>();
            MethodDefinitionHandle? c = m;
            MethodDefinitionHandle last = m;
            while (c != null) { chain.Add(name[c.Value]); last = c.Value; c = from[c.Value]; }
            chain.Reverse();
            return $"{rootWhy[last]}：{string.Join(" → ", chain)}";
        }

        var bad = new List<string>();
        var allowed = new List<string>();
        foreach (var m in from.Keys)
        {
            if (reads[m].Count == 0) continue;
            var key = name[m];
            var what = string.Join("、", reads[m].Distinct());
            var isLoadPhase = rootWhy.TryGetValue(m, out var rw) && (rw.StartsWith("插件 Load", StringComparison.Ordinal) || rw.StartsWith("静态构造", StringComparison.Ordinal));
            var touchesClassInit = reads[m].Any(x => x.EndsWith("（类初始化读表的类型）", StringComparison.Ordinal));
            if (InitAllow.Reads.TryGetValue(key, out var reason) && !isLoadPhase && !touchesClassInit)
            {
                // 理由里写了 guard=类型::字段（靠某个"表已就绪"标志挡住）的，方法里必须真的读了这个字段（清单不能和代码脱节）
                var guard = GuardRe.Match(reason);
                if (guard.Success && !fields[m].Contains(guard.Groups[1].Value))
                    bad.Add($"{key}：InitAllow.Reads 说靠 {guard.Groups[1].Value} 挡住，方法里却没读这个字段");
                else allowed.Add(key);
                continue;
            }

            var hint = isLoadPhase || touchesClassInit ? "这里就是加载期 / 碰了类初始化读表的类型，不能登记，挪到表就绪后（表的 Postfix 或 ClientTables 的时机）"
                                                       : "核对读表时表已就绪后写进 InitAllow.Reads 并注明时机理由，否则挪到表就绪后";
            bad.Add($"{key} 读 {what}；{PathOf(m)}；{hint}");
        }

        Check($"初始化期不直接读表 {label}：{roots.Count} 个入口、可达 {from.Count} 个方法", bad.Count == 0, "\n  " + string.Join("\n  ", bad));
        if (allowed.Count > 0) Console.WriteLine($"     （{label} 初始化路径上已核对时机的读表：{string.Join("; ", allowed.Distinct())}）");
    }
}
