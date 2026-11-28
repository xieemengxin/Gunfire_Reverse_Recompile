// typedump：用 Mono.Cecil 读 Il2CppDumper 生成的 dummy 程序集（或任意托管程序集），
// 把"游戏自有"程序集里全部类型的字段信息写成 JSON，供 gen_stubs.py 使用。
// 用法：typedump <dll 目录> <输出 json> [--all]   （--all 也输出 UnityEngine/System 等程序集）
using System.Text.Json;
using Mono.Cecil;

static object Spec(TypeReference t)
{
    switch (t)
    {
        case ArrayType a: return new Dictionary<string, object> { ["arr"] = a.Rank, ["e"] = Spec(a.ElementType) };
        case GenericInstanceType g:
            return new Dictionary<string, object> { ["n"] = g.ElementType.FullName, ["asm"] = AsmOf(g.ElementType), ["g"] = g.GenericArguments.Select(Spec).ToList() };
        case GenericParameter p: return new Dictionary<string, object> { ["gp"] = p.Name };
        case ByReferenceType r: return new Dictionary<string, object> { ["ref"] = Spec(r.ElementType) };
        default: return new Dictionary<string, object> { ["n"] = t.FullName, ["asm"] = AsmOf(t) };
    }
}
static string AsmOf(TypeReference t)
{
    var s = t.Scope;
    return s is ModuleDefinition m ? m.Assembly.Name.Name : s?.Name;
}

var dir = args[0];
var all = args.Contains("--all");
var types = new List<object>();
var skip = new[] { "UnityEngine", "System", "mscorlib", "netstandard", "Mono.", "I18N", "Il2Cpp", "Unity.RenderPipelines", "Unity.Postprocessing", "Unity.TextMeshPro" };
foreach (var f in Directory.GetFiles(dir, "*.dll").OrderBy(x => x))
{
    var asmName = Path.GetFileNameWithoutExtension(f);
    if (!all && skip.Any(s => asmName.StartsWith(s))) continue;
    ModuleDefinition mod;
    try { mod = ModuleDefinition.ReadModule(f); } catch { continue; }
    foreach (var t in mod.GetTypes())
    {
        var fields = new List<object>();
        foreach (var fd in t.Fields)
        {
            if (fd.IsStatic && t.IsEnum == false && fd.IsLiteral == false && false) continue;
            fields.Add(new Dictionary<string, object>
            {
                ["name"] = fd.Name,
                ["type"] = Spec(fd.FieldType),
                ["public"] = fd.IsPublic,
                ["static"] = fd.IsStatic,
                ["literal"] = fd.IsLiteral,
                ["readonly"] = fd.IsInitOnly,
                ["notserialized"] = fd.IsNotSerialized,
                ["attrs"] = fd.CustomAttributes.Select(a => a.AttributeType.FullName).ToList(),
                ["const"] = fd.IsLiteral ? Convert.ToString(fd.Constant, System.Globalization.CultureInfo.InvariantCulture) : null,
            });
        }
        types.Add(new Dictionary<string, object>
        {
            ["full"] = t.FullName,
            ["token"] = t.CustomAttributes.Where(a => a.AttributeType.Name == "TokenAttribute").Select(a => a.Fields.Select(x => x.Argument.Value?.ToString()).FirstOrDefault()).FirstOrDefault(),
            ["ns"] = t.Namespace,
            ["name"] = t.Name,
            ["asm"] = asmName,
            ["decl"] = t.DeclaringType?.FullName,
            ["base"] = t.BaseType == null ? null : Spec(t.BaseType),
            ["enum"] = t.IsEnum,
            ["interface"] = t.IsInterface,
            ["valuetype"] = t.IsValueType,
            ["abstract"] = t.IsAbstract,
            ["sealed"] = t.IsSealed,
            ["serializable"] = t.IsSerializable,
            ["nested_vis"] = t.IsNested ? (t.IsNestedPublic ? "public" : "private") : null,
            ["gparams"] = t.GenericParameters.Select(p => p.Name).ToList(),
            ["attrs"] = t.CustomAttributes.Select(a => a.AttributeType.FullName).ToList(),
            ["fields"] = fields,
        });
    }
}
File.WriteAllText(args[1], JsonSerializer.Serialize(types));
Console.WriteLine($"{types.Count} types");
