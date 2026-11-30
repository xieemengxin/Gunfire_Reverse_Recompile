// 被裁剪方法的静态检查：插件 dll 里引用的 Unity / Il2Cpp 系统库方法，必须在游戏实际保留的方法（Il2CppDumper 的 dump.cs）里有对应重载。
// interop 程序集是按 Unity 的完整托管库生成的，游戏打包时被裁掉的方法在 interop 里照样能编译通过，运行时才抛
// "System.NotSupportedException: Method unstripping failed"（实机出过：Physics.CapsuleCastAll，节点 InitSuccess 里异常，位移技能全部失效）。
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.IO;
using System.Linq;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Text;

static class StrippedCheck
{
    public sealed class Method
    {
        public string Name;
        public string[] Params;
    }

    /// <summary>dump.cs：类型全名（命名空间.类型，嵌套用 .）-> 方法列表。同名类型（不同程序集）合并。</summary>
    public static Dictionary<string, List<Method>> LoadDump(string path)
    {
        var types = new Dictionary<string, List<Method>>(StringComparer.Ordinal);
        var ns = "";
        List<Method> cur = null;
        foreach (var raw in File.ReadLines(path))
        {
            if (raw.StartsWith("// Namespace: ", StringComparison.Ordinal))
            {
                ns = raw.Substring(14).Trim();
                continue;
            }

            if (raw.Length > 0 && raw[0] != '\t' && raw.Contains(" // TypeDefIndex: ", StringComparison.Ordinal))
            {
                var name = TypeNameOfHeader(raw);
                if (name == null) { cur = null; continue; }
                var full = ns.Length > 0 ? ns + "." + name : name;
                if (!types.TryGetValue(full, out cur)) types[full] = cur = new List<Method>();
                continue;
            }

            if (cur == null || raw.Length < 2 || raw[0] != '\t') continue;
            var semi = raw.IndexOf(';');
            if (semi > 0 && raw.IndexOf('(') < 0 && !raw.TrimStart().StartsWith("//", StringComparison.Ordinal))
            {
                // 字段：interop 把字段做成 get_X / set_X 属性（字段访问，不是游戏里的方法）
                var decl = raw.Substring(0, semi);
                var eq = decl.IndexOf('=');
                if (eq > 0) decl = decl.Substring(0, eq);
                decl = decl.TrimEnd();
                var sp = decl.LastIndexOf(' ');
                if (sp > 0) cur.Add(new Method { Name = "field:" + decl.Substring(sp + 1), Params = Array.Empty<string>() });
                continue;
            }

            string body = null;
            if (raw.EndsWith(") { }", StringComparison.Ordinal)) body = raw.Substring(1, raw.Length - 1 - 4);
            else if (raw.EndsWith(");", StringComparison.Ordinal)) body = raw.Substring(1, raw.Length - 2);       // abstract / extern：没有方法体
            if (body == null) continue;
            var m = ParseMethod(body);
            if (m != null) cur.Add(m);
        }

        return types;
    }

    static string TypeNameOfHeader(string line)
    {
        var head = line.Substring(0, line.IndexOf(" // TypeDefIndex: ", StringComparison.Ordinal));
        foreach (var kw in new[] { " class ", " struct ", " interface ", " enum " })
        {
            var i = (" " + head).IndexOf(kw, StringComparison.Ordinal);
            if (i < 0) continue;
            var rest = (" " + head).Substring(i + kw.Length);
            var end = rest.IndexOfAny(new[] { ' ', '<', ':' });
            return end < 0 ? rest : rest.Substring(0, end);
        }

        return null;
    }

    /// <summary>"public static bool Foo&lt;T&gt;(Vector3 a, out RaycastHit b, float c = 1)" -> Foo, [Vector3, RaycastHit, float]。</summary>
    public static Method ParseMethod(string s)
    {
        s = s.TrimEnd();
        if (!s.EndsWith(")", StringComparison.Ordinal)) return null;
        var depth = 0;
        var open = -1;
        for (var k = s.Length - 1; k >= 0; k--)
        {
            if (s[k] == ')') depth++;
            else if (s[k] == '(' && --depth == 0) { open = k; break; }
        }

        if (open <= 0) return null;
        var before = s.Substring(0, open).TrimEnd();
        before = StripTrailingGeneric(before);
        var sp = before.LastIndexOf(' ');
        var name = sp < 0 ? before : before.Substring(sp + 1);
        var args = s.Substring(open + 1, s.Length - open - 2);
        var list = new List<string>();
        foreach (var p in SplitTop(args))
        {
            var t = p.Trim();
            if (t.Length == 0) continue;
            while (t.StartsWith("[", StringComparison.Ordinal) && t.IndexOf(']') > 0) t = t.Substring(t.IndexOf(']') + 1).TrimStart();
            var eq = TopIndexOf(t, '=');
            if (eq > 0) t = t.Substring(0, eq).TrimEnd();
            foreach (var mod in new[] { "out ", "ref ", "in ", "params ", "this " })
                if (t.StartsWith(mod, StringComparison.Ordinal)) t = t.Substring(mod.Length);
            var last = t.LastIndexOf(' ');
            list.Add(Norm(last < 0 ? t : t.Substring(0, last)));
        }

        return new Method { Name = name, Params = list.ToArray() };
    }

    static string StripTrailingGeneric(string s)
    {
        if (!s.EndsWith(">", StringComparison.Ordinal)) return s;
        var depth = 0;
        for (var k = s.Length - 1; k >= 0; k--)
        {
            if (s[k] == '>') depth++;
            else if (s[k] == '<' && --depth == 0) return s.Substring(0, k);
        }

        return s;
    }

    static IEnumerable<string> SplitTop(string s)
    {
        var depth = 0;
        var start = 0;
        for (var k = 0; k < s.Length; k++)
        {
            var c = s[k];
            if (c is '<' or '[' or '(') depth++;
            else if (c is '>' or ']' or ')') depth--;
            else if (c == ',' && depth == 0)
            {
                yield return s.Substring(start, k - start);
                start = k + 1;
            }
        }

        yield return s.Substring(start);
    }

    static int TopIndexOf(string s, char ch)
    {
        var depth = 0;
        for (var k = 0; k < s.Length; k++)
        {
            var c = s[k];
            if (c is '<' or '[' or '(') depth++;
            else if (c is '>' or ']' or ')') depth--;
            else if (c == ch && depth == 0) return k;
        }

        return -1;
    }

    /// <summary>参数类型的比较形式：去掉泛型实参、命名空间（嵌套取最后一段），保留数组后缀；可空 T? 当 T。</summary>
    public static string Norm(string t)
    {
        t = t.Trim();
        var arr = "";
        while (t.EndsWith("[]", StringComparison.Ordinal)) { arr += "[]"; t = t.Substring(0, t.Length - 2); }
        if (t.EndsWith("?", StringComparison.Ordinal)) t = t.Substring(0, t.Length - 1);
        var lt = t.IndexOf('<');
        if (lt >= 0) t = t.Substring(0, lt);
        var dot = t.LastIndexOf('.');
        if (dot >= 0) t = t.Substring(dot + 1);
        return t + arr;
    }

    static readonly HashSet<string> GenericLike = new(StringComparer.Ordinal);

    /// <summary>dump 一侧的泛型参数名（T、TKey、TResult…）当通配。</summary>
    static bool IsGenericParamName(string t)
    {
        var b = t.Replace("[]", "");
        return b == "T" || (b.Length >= 2 && b[0] == 'T' && char.IsUpper(b[1]) && !b.Contains("Type", StringComparison.Ordinal) && b != "TextAsset" && b != "Texture" && b != "Texture2D" && b != "Transform" && b != "TrailRenderer" && b != "TimeSpan" && b != "TouchPhase");
    }

    public sealed class Ref
    {
        public string Assembly, Type, Name, InteropNs, InteropName;
        public string[] Params;
        public override string ToString() => $"{Type}.{Name}({string.Join(", ", Params)})";
    }

    /// <summary>dll 里引用的、属于这些程序集的方法（MemberReference，含属性访问器、构造函数、泛型方法）。</summary>
    public static List<Ref> Refs(string dll, Func<string, bool> assemblyFilter)
    {
        var outList = new List<Ref>();
        using var fs = File.OpenRead(dll);
        using var pe = new PEReader(fs);
        var md = pe.GetMetadataReader();
        var prov = new SigProvider(md);
        foreach (var h in md.MemberReferences)
        {
            var mr = md.GetMemberReference(h);
            if (mr.GetKind() != MemberReferenceKind.Method) continue;
            var (asm, type, ins, iname) = ParentOf(md, mr.Parent);
            if (asm == null || !assemblyFilter(asm)) continue;
            MethodSignature<string> sig;
            try { sig = mr.DecodeMethodSignature(prov, null); }
            catch { continue; }
            outList.Add(new Ref { Assembly = asm, Type = type, InteropNs = ins, InteropName = iname, Name = md.GetString(mr.Name), Params = sig.ParameterTypes.ToArray() });
        }

        return outList;
    }

    static (string Asm, string Type, string InteropNs, string InteropName) ParentOf(MetadataReader md, EntityHandle parent)
    {
        if (parent.Kind == HandleKind.TypeReference) return TypeRefName(md, (TypeReferenceHandle)parent);
        if (parent.Kind == HandleKind.TypeSpecification)
        {
            var spec = md.GetTypeSpecification((TypeSpecificationHandle)parent);
            var br = md.GetBlobReader(spec.Signature);
            if (br.ReadSignatureTypeCode() != SignatureTypeCode.GenericTypeInstance) return (null, null, null, null);
            br.ReadSignatureTypeCode();                          // Class / ValueType
            var th = br.ReadTypeHandle();
            if (th.Kind == HandleKind.TypeReference) return TypeRefName(md, (TypeReferenceHandle)th);
        }

        return (null, null, null, null);
    }

    static (string Asm, string Type, string InteropNs, string InteropName) TypeRefName(MetadataReader md, TypeReferenceHandle h)
    {
        var tr = md.GetTypeReference(h);
        var name = StripArity(md.GetString(tr.Name));
        var rawName = md.GetString(tr.Name);
        var ns = md.GetString(tr.Namespace);
        var scope = tr.ResolutionScope;
        while (scope.Kind == HandleKind.TypeReference)
        {
            var outer = md.GetTypeReference((TypeReferenceHandle)scope);
            name = StripArity(md.GetString(outer.Name)) + "." + name;
            rawName = md.GetString(outer.Name) + "/" + rawName;
            ns = md.GetString(outer.Namespace);
            scope = outer.ResolutionScope;
        }

        if (scope.Kind != HandleKind.AssemblyReference) return (null, null, null, null);
        var asm = md.GetString(md.GetAssemblyReference((AssemblyReferenceHandle)scope).Name);
        var ins = ns;
        if (ns.StartsWith("Il2CppSystem", StringComparison.Ordinal)) ns = "System" + ns.Substring("Il2CppSystem".Length);     // Il2Cppmscorlib 的命名空间 -> 游戏里的 System.*
        return (asm, ns.Length > 0 ? ns + "." + name : name, ins, rawName);
    }

    static readonly Dictionary<string, (PEReader Pe, MetadataReader Md, int StubToken)> interops = new(StringComparer.Ordinal);

    /// <summary>
    ///     interop 里这个方法的实现是不是"补不回来"的桩：Il2CppInterop 生成 interop 时，游戏里被裁掉的方法会试着从 Unity 的托管库补回（转写 IL / 走 icall）；
    ///     补不回来的，方法体就是 throw new NotSupportedException("Method unstripping failed")（实机 CapsuleCastAll 就是）。
    ///     返回 true = 调用必抛；false = 补回来了（或找不到定义）。
    /// </summary>
    public static bool IsUnstripStub(string interopDir, Ref r)
    {
        if (!interops.TryGetValue(r.Assembly, out var a))
        {
            var path = Path.Combine(interopDir, r.Assembly + ".dll");
            if (!File.Exists(path)) return false;
            var pe = new PEReader(File.OpenRead(path));
            var md = pe.GetMetadataReader();
            var token = 0;
            var h = MetadataTokens.UserStringHandle(1);
            while (!h.IsNil)
            {
                if (md.GetUserString(h) == "Method unstripping failed") { token = 0x70000000 | MetadataTokens.GetHeapOffset(h); break; }
                h = md.GetNextHandle(h);
            }

            interops[r.Assembly] = a = (pe, md, token);
        }

        if (a.StubToken == 0) return false;
        var prov = new SigProvider(a.Md);
        foreach (var th in a.Md.TypeDefinitions)
        {
            var td = a.Md.GetTypeDefinition(th);
            if (FullDefName(a.Md, td) != (r.InteropNs.Length > 0 ? r.InteropNs + "." : "") + r.InteropName) continue;
            foreach (var mh in td.GetMethods())
            {
                var mdef = a.Md.GetMethodDefinition(mh);
                if (a.Md.GetString(mdef.Name) != r.Name) continue;
                MethodSignature<string> sig;
                try { sig = mdef.DecodeSignature(prov, null); }
                catch { continue; }
                if (!sig.ParameterTypes.SequenceEqual(r.Params)) continue;
                if (mdef.RelativeVirtualAddress == 0) return false;
                var il = a.Pe.GetMethodBody(mdef.RelativeVirtualAddress).GetILBytes();
                var t = BitConverter.GetBytes(a.StubToken);
                for (var k = 0; k + 4 < il.Length; k++)
                    if (il[k] == 0x72 && il[k + 1] == t[0] && il[k + 2] == t[1] && il[k + 3] == t[2] && il[k + 4] == t[3]) return true;
                return false;
            }
        }

        return false;
    }

    static string FullDefName(MetadataReader md, TypeDefinition td)
    {
        var name = md.GetString(td.Name);
        var decl = td.GetDeclaringType();
        while (!decl.IsNil)
        {
            var o = md.GetTypeDefinition(decl);
            name = md.GetString(o.Name) + "/" + name;
            td = o;
            decl = o.GetDeclaringType();
        }

        var ns = md.GetString(td.Namespace);
        return ns.Length > 0 ? ns + "." + name : name;
    }

    static string StripArity(string n)
    {
        var i = n.IndexOf('`');
        return i < 0 ? n : n.Substring(0, i);
    }

    sealed class SigProvider : ISignatureTypeProvider<string, object>
    {
        readonly MetadataReader md;
        public SigProvider(MetadataReader md) => this.md = md;

        public string GetPrimitiveType(PrimitiveTypeCode c) => c switch
        {
            PrimitiveTypeCode.Boolean => "bool", PrimitiveTypeCode.Byte => "byte", PrimitiveTypeCode.SByte => "sbyte", PrimitiveTypeCode.Char => "char",
            PrimitiveTypeCode.Int16 => "short", PrimitiveTypeCode.UInt16 => "ushort", PrimitiveTypeCode.Int32 => "int", PrimitiveTypeCode.UInt32 => "uint",
            PrimitiveTypeCode.Int64 => "long", PrimitiveTypeCode.UInt64 => "ulong", PrimitiveTypeCode.Single => "float", PrimitiveTypeCode.Double => "double",
            PrimitiveTypeCode.String => "string", PrimitiveTypeCode.Object => "object", PrimitiveTypeCode.Void => "void",
            PrimitiveTypeCode.IntPtr => "IntPtr", PrimitiveTypeCode.UIntPtr => "UIntPtr", _ => c.ToString(),
        };

        static string Short(string n) => n switch
        {
            "Object" => "Object", "String" => "string", "Il2CppStringArray" => "string[]", _ => n,
        };

        public string GetTypeFromDefinition(MetadataReader r, TypeDefinitionHandle h, byte k) => Short(StripArity(r.GetString(r.GetTypeDefinition(h).Name)));

        public string GetTypeFromReference(MetadataReader r, TypeReferenceHandle h, byte k)
        {
            var tr = r.GetTypeReference(h);
            var n = StripArity(r.GetString(tr.Name));
            var ns = r.GetString(tr.Namespace);
            if (ns == "Il2CppSystem" && n == "Object") return "object";
            if (ns == "Il2CppSystem" && n == "String") return "string";
            return Short(n);
        }

        public string GetTypeFromSpecification(MetadataReader r, object ctx, TypeSpecificationHandle h, byte k) => r.GetTypeSpecification(h).DecodeSignature(this, ctx);
        public string GetSZArrayType(string e) => e + "[]";
        public string GetArrayType(string e, ArrayShape s) => e + "[" + new string(',', s.Rank - 1) + "]";
        public string GetByReferenceType(string e) => e;
        public string GetPointerType(string e) => e + "*";
        public string GetPinnedType(string e) => e;
        public string GetModifiedType(string m, string u, bool req) => u;
        public string GetFunctionPointerType(MethodSignature<string> s) => "fnptr";
        public string GetGenericMethodParameter(object ctx, int i) => "*";
        public string GetGenericTypeParameter(object ctx, int i) => "*";

        public string GetGenericInstantiation(string g, ImmutableArray<string> args) =>
            g is "Il2CppStructArray" or "Il2CppReferenceArray" or "Il2CppArrayBase" ? args[0] + "[]" : g;
    }

    static bool SameParam(string a, string dump)
    {
        if (a == "*" || a == "*[]" || IsGenericParamName(dump)) return true;
        if (a == dump) return true;
        if ((a == "object" && dump == "Object") || (a == "Object" && dump == "object")) return true;
        return false;
    }

    /// <summary>引用在 dump 里有没有对应重载；没有时 why 说明（类型都没有 / 同名但参数不对 / 没有这个名字）。</summary>
    public static bool Exists(Dictionary<string, List<Method>> dump, Ref r, out string why)
    {
        why = null;
        if (!dump.TryGetValue(r.Type, out var ms) && !(r.InteropName.Contains('/') && dump.TryGetValue(NestedKey(r.InteropName), out ms)))   // 嵌套类型在 dump 里没有命名空间
        {
            why = "游戏里没有这个类型";
            return false;
        }

        if ((r.Name.StartsWith("get_", StringComparison.Ordinal) || r.Name.StartsWith("set_", StringComparison.Ordinal)) && ms.Any(m => m.Name == "field:" + r.Name.Substring(4)))
            return true;                                     // 字段访问（interop 的字段属性）
        var same = ms.Where(m => m.Name == r.Name).ToList();
        if (same.Count == 0)
        {
            why = "游戏里没有这个方法（被裁剪）";
            return false;
        }

        if (same.Any(m => m.Params.Length == r.Params.Length && m.Params.Zip(r.Params).All(p => SameParam(p.Second, p.First)))) return true;
        why = "这个重载被裁剪；游戏保留的: " + string.Join(" | ", same.Select(m => $"{r.Name}({string.Join(", ", m.Params)})").Distinct().Take(6));
        return false;
    }

    static string NestedKey(string interopName) => string.Join(".", interopName.Split('/').Select(StripArity));

    /// <summary>interop 自己生成的辅助成员（不是游戏里的方法，也不是"补回"的）：指针构造、取 il2cpp 类型、托管委托 -> il2cpp 委托的隐式转换。返回理由或 null。</summary>
    public static string InteropHelper(Ref r)
    {
        if (r.Name == ".ctor" && r.Params.Length == 1 && r.Params[0] == "IntPtr") return "interop 的指针构造（注入类型的基类构造）";
        if (r.Name == "GetIl2CppType" && r.Params.Length == 0) return "interop 自带：取对象的 il2cpp 类型";
        if (r.Name == "op_Implicit" && r.Params.Length == 1 && (r.Params[0] == "Action" || r.Params[0] == "Func" || r.Params[0] == "Predicate")) return "interop 自带：托管委托 -> il2cpp 委托";
        return null;
    }

    /// <summary>源码里大概的调用位置（文件:行），帮着定位。</summary>
    public static List<string> Locate(IEnumerable<string> files, Ref r)
    {
        string needle;
        if (r.Name.StartsWith("get_", StringComparison.Ordinal) || r.Name.StartsWith("set_", StringComparison.Ordinal)) needle = "." + r.Name.Substring(4);
        else if (r.Name == ".ctor") needle = "new " + r.Type.Split('.').Last();
        else needle = r.Name;
        var hits = new List<string>();
        foreach (var f in files)
        {
            var n = 0;
            foreach (var line in File.ReadLines(f))
            {
                n++;
                var i = line.IndexOf(needle, StringComparison.Ordinal);
                if (i < 0) continue;
                var after = i + needle.Length < line.Length ? line[i + needle.Length] : ' ';
                if (char.IsLetterOrDigit(after) || after == '_') continue;
                if (line.TrimStart().StartsWith("//", StringComparison.Ordinal)) continue;
                hits.Add($"{Path.GetFileName(f)}:{n}");
                if (hits.Count >= 4) return hits;
            }
        }

        return hits;
    }

    public static bool IsEngineAssembly(string asm) =>
        asm.StartsWith("UnityEngine", StringComparison.Ordinal) || asm == "Il2Cppmscorlib" || asm.StartsWith("Il2CppSystem", StringComparison.Ordinal);

    /// <summary>
    ///     mod 的 C# 插件：引用的每个 Unity / Il2Cpp 系统库方法是否在游戏里（dump.cs）；interop 补不回来的桩（调用必抛 Method unstripping failed）报错，
    ///     interop 补回了的提示核对。返回退出码（0 = 没有必抛的引用）。dump.cs / interop 按 modkit/dev 下的位置找（由使用者在自己机器上生成）。
    /// </summary>
    public static int CheckPlugins(string[] dlls)
    {
        var modkitDir = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
        var dumpPath = Path.Combine(modkitDir, "dev/build/stubs/work/dump/dump.cs");
        var interopDir = Path.Combine(modkitDir, "dev/interop");
        if (!File.Exists(dumpPath)) { Console.WriteLine("没有 " + dumpPath + "（Il2CppDumper 的输出），无法检查"); return 2; }
        if (dlls.Length == 0) { Console.WriteLine("用法：dotnet run -- stripped <插件 dll>..."); return 2; }
        var dump = LoadDump(dumpPath);
        var bad = 0;
        foreach (var dll in dlls)
        {
            var refs = Refs(dll, IsEngineAssembly);
            var stubs = new List<string>();
            var review = new List<string>();
            foreach (var r in refs)
            {
                if (Exists(dump, r, out var why) || InteropHelper(r) != null) continue;
                if (IsUnstripStub(interopDir, r)) stubs.Add($"{r}：{why}（interop 里是补不回来的桩，调用必抛 Method unstripping failed）");
                else review.Add($"{r}：{why}（interop 自己补回了，实机核对过再用）");
            }

            Console.WriteLine($"{Path.GetFileName(dll)}：引用引擎方法 {refs.Count} 个，必抛 {stubs.Distinct().Count()} 个，需核对 {review.Distinct().Count()} 个");
            foreach (var x in stubs.Distinct()) Console.WriteLine("  ERROR " + x);
            foreach (var x in review.Distinct()) Console.WriteLine("  WARN  " + x);
            bad += stubs.Count;
        }

        return bad == 0 ? 0 : 1;
    }
}
