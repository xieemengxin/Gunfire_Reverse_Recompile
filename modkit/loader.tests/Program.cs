// ModScanner 的离线测试：dotnet run，全部通过退出码 0。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using GFMod.Loader;

// 给 mod 的 C# 插件用的被裁剪方法检查：dotnet run -- stripped <插件 dll>...（docs/csharp_plugins.md「被裁剪的方法」；gfmod csharp-check 调它）
if (args.Length > 0 && args[0] == "stripped")
{
    Environment.Exit(StrippedCheck.CheckPlugins(args.Skip(1).ToArray()));
}

var failures = 0;
void Check(string name, bool ok, string detail = "")
{
    Console.WriteLine($"{(ok ? "ok  " : "FAIL")} {name} {(ok ? "" : detail)}");
    if (!ok) failures++;
}

string NewRoot()
{
    var d = Path.Combine(Path.GetTempPath(), "gfmod-tests-" + Guid.NewGuid().ToString("N"));
    Directory.CreateDirectory(d);
    return d;
}

void Mod(string root, string folder, string id, string requires = "", string weapons = "", string version = "1.0", string extra = "x")
{
    var d = Path.Combine(root, folder);
    Directory.CreateDirectory(Path.Combine(d, "logic"));
    File.WriteAllText(Path.Combine(d, "mod.json"),
        $"{{\"id\":\"{id}\",\"version\":\"{version}\",\"requires\":[{requires}],\"modules\":[\"guns\"]}}");
    File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"weapons\":[{weapons}]}}");
    File.WriteAllText(Path.Combine(d, "logic", "guns.pyc"), extra);
}

string W(int sid) => $"{{\"sid\":{sid},\"template\":1002,\"name\":{{\"English\":\"g\"}},\"desc\":{{}}}}";

{
    var r = ModScanner.Scan(Path.Combine(NewRoot(), "missing"));
    Check("目录不存在 -> 空且无错", r.Ok && r.Mods.Count == 0 && r.Fingerprint == "");
}
{
    var root = NewRoot();
    Mod(root, "c", "c", "\"a\",\"b\""); Mod(root, "b", "b", "\"a\""); Mod(root, "a", "a"); Mod(root, "z", "z");
    var r = ModScanner.Scan(root);
    var order = string.Join(",", r.Mods.ConvertAll(m => m.Id));
    Check("依赖排序", r.Ok && order == "a,b,c,z", order + " " + r.Error);
}
{
    var root = NewRoot(); Mod(root, "a", "a", "\"nope\"");
    var r = ModScanner.Scan(root);
    Check("缺依赖", !r.Ok && r.Error.Contains("'a'") && r.Error.Contains("'nope'") && r.Mods.Count == 0, r.Error);
}
{
    var root = NewRoot(); Mod(root, "a", "a", "\"b\""); Mod(root, "b", "b", "\"a\"");
    var r = ModScanner.Scan(root);
    Check("依赖成环", !r.Ok && r.Error.Contains("成环") && r.Error.Contains("a -> b -> a"), r.Error);
}
{
    var root = NewRoot(); Mod(root, "dir1", "same"); Mod(root, "dir2", "same");
    var r = ModScanner.Scan(root);
    Check("id 重复", !r.Ok && r.Error.Contains("dir1") && r.Error.Contains("dir2"), r.Error);
}
{
    var root = NewRoot(); Mod(root, "a", "a", weapons: W(20001)); Mod(root, "b", "b", weapons: W(20001));
    var r = ModScanner.Scan(root);
    Check("跨 mod SID 冲突", !r.Ok && r.Error.Contains("20001") && r.Error.Contains("'a'") && r.Error.Contains("'b'"), r.Error);
}
{
    var root = NewRoot(); Directory.CreateDirectory(Path.Combine(root, "bad"));
    File.WriteAllText(Path.Combine(root, "bad", "mod.json"), "{not json");
    var r = ModScanner.Scan(root);
    Check("坏的 mod.json：只剔出它（解析失败，原因带目录名）", r.Ok && r.Mods.Count == 0 && r.Skipped.Count == 1 && r.Skipped[0].Error.Contains("'bad'"), r.Error);
}
{
    var r1 = NewRoot(); Mod(r1, "a", "a", weapons: W(20001)); Mod(r1, "b", "b");
    var r2 = NewRoot(); Mod(r2, "b", "b"); Mod(r2, "a", "a", weapons: W(20001));
    var r3 = NewRoot(); Mod(r3, "a", "a", weapons: W(20001)); Mod(r3, "b", "b", extra: "y");
    var r4 = NewRoot(); Mod(r4, "a", "a", weapons: W(20001)); Mod(r4, "b", "b", version: "1.1");
    var r5 = NewRoot(); Mod(r5, "a", "a", weapons: W(20001));
    string F(string root) => ModScanner.Scan(root).Fingerprint;
    Check("指纹与创建顺序无关", F(r1) == F(r2) && F(r1).Length == 64);
    Check("指纹对文件内容敏感", F(r1) != F(r3));
    Check("指纹对版本敏感", F(r1) != F(r4));
    Check("指纹对 mod 集合敏感", F(r1) != F(r5));
}
{
    var root = NewRoot(); Mod(root, "a", "a", weapons: W(20001));
    Directory.CreateDirectory(Path.Combine(root, "not_a_mod"));
    var r = ModScanner.Scan(root);
    Check("读取武器行、忽略非 mod 目录", r.Ok && r.Mods.Count == 1 && r.Mods[0].Weapons[0].Sid == 20001 &&
          r.Mods[0].Weapons[0].Name["English"] == "g" && r.Mods[0].Modules[0] == "guns", r.Error);
}

{
    var root = NewRoot(); var d = Path.Combine(root, "m"); Directory.CreateDirectory(d);
    File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\",\"modules\":[]}");
    File.WriteAllText(Path.Combine(d, "client.json"), "{\"attacks\":[],\"weapons\":[" + W(1902) + "]}");
    var r = ModScanner.Scan(root);
    Check("空的 attacks 数组照常读", r.Ok && r.Mods[0].Weapons[0].Template == 1002, r.Error);
}
{
    // 旧版本 SDK 打出的 @weapon(base=…) 克隆武器（行里没有 template）：这种写法已删除，整套不启用，指向 template=
    var root = NewRoot(); var d = Path.Combine(root, "m"); Directory.CreateDirectory(d);
    File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\",\"modules\":[]}");
    File.WriteAllText(Path.Combine(d, "client.json"),
        "{\"weapons\":[{\"sid\":1902,\"base\":1002,\"name\":{},\"desc\":{},\"skills\":{\"0\":{\"skill\":9050,\"trigger\":null}}}]}");
    var r = ModScanner.Scan(root);
    var err = r.Skipped.FirstOrDefault()?.Error ?? r.Error ?? "";
    Check("旧产物里的 @weapon(base=) 克隆武器 -> 这个 mod 不启用（解析失败），指向 template=", r.Mods.Count == 0 && r.Skipped.Count == 1 && err.Contains("1902") &&
          err.Contains("base=1002") && err.Contains("template=") && err.Contains("weapon_fire.md"), err);
}
{
    // 旧版本 SDK 打出的 @attack 派生技能：@attack 已删除，整套不启用，指向 @skill
    var root = NewRoot(); var d = Path.Combine(root, "m"); Directory.CreateDirectory(d);
    File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\",\"modules\":[]}");
    File.WriteAllText(Path.Combine(d, "client.json"), "{\"attacks\":[{\"sid\":9050,\"base\":9404,\"name\":{}}],\"weapons\":[]}");
    var r = ModScanner.Scan(root);
    var err = r.Skipped.FirstOrDefault()?.Error ?? r.Error ?? "";
    Check("旧产物里的 @attack 派生技能 -> 这个 mod 不启用（解析失败），指向 @skill", r.Mods.Count == 0 && r.Skipped.Count == 1 && err.Contains("9050") && err.Contains("@attack") &&
          err.Contains("@skill") && err.Contains("skill_from_scratch.md"), err);
}

{
    var root = NewRoot(); var d = Path.Combine(root, "m"); Directory.CreateDirectory(d);
    File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\"}");
    File.WriteAllText(Path.Combine(d, "client.json"),
        "{\"attacks\":[],\"patches\":[" +
        "{\"sid\":1002,\"name\":{\"English\":\"x\"},\"desc\":null,\"skills\":{\"0\":{\"skill\":9050,\"trigger\":null}},\"effects\":1404}," +
        "{\"sid\":1002,\"name\":null,\"desc\":null,\"skills\":{},\"effects\":null}],\"weapons\":[]}");
    var r = ModScanner.Scan(root);
    var p = r.Ok ? r.Mods[0].Patches : null;
    Check("读取对原版武器的修改", r.Ok && p.Count == 2 && p[0].Sid == 1002 && p[0].Name["English"] == "x" && p[0].Desc == null &&
          p[0].Skills[0].Skill == 9050 && p[0].EffectsFrom == 1404 && p[1].Name == null && p[1].Skills.Count == 0 && p[1].EffectsFrom == 0, r.Error);
}

// ---- 命中特效表：mod 武器有自己号的一行（照抄借用武器的行、AttID 写成自己的号），不在查表入口换号 ----
{
    var mods = new List<ModInfo>
    {
        new ModInfo { Id = "a", Weapons = { new WeaponRow { Sid = 1901, Template = 1002 }, new WeaponRow { Sid = 1902, Template = 1002, EffectsFrom = 1404 },
                                            new WeaponRow { Sid = 1903, Template = 1777 } },
                      Patches = { new PatchRow { Sid = 1205, EffectsFrom = 1404 }, new PatchRow { Sid = 1206 }, new PatchRow { Sid = 1207, EffectsFrom = 1888 } } },
    };
    var plan = HitEffectsModel.Plan(mods);
    Check("命中特效借用清单：mod 武器照抄 effects= 或模板，原版武器只有写了 effects= 的才换",
          string.Join(";", plan.Select(b => $"{b.Target}<{b.Source}{(b.Replace ? "!" : "")}")) == "1901<1002;1902<1404;1903<1777;1205<1404!;1207<1888!");
    var table = new Dictionary<int, (int AttID, string Fx)> { [1002] = (1002, "rifle"), [1404] = (1404, "boom"), [1205] = (1205, "own"), [1207] = (1207, "own7") };
    var changed = HitEffectsModel.Apply(plan, table.ContainsKey, k => table[k], (k, v) => table[k] = v, k => table.Remove(k), (row, id) => (id, row.Fx));
    Check("命中特效表：mod 武器补自己号的行（AttID 是自己的号，内容照抄），借用的武器没有行就不补",
          table[1901] == (1901, "rifle") && table[1902] == (1902, "boom") && !table.ContainsKey(1903) && table[1002] == (1002, "rifle"));
    Check("命中特效表：原版武器写了 effects= 整行换成照抄的那把，照抄的没有行就删掉原版自己的（与照它查同一结果）",
          table[1205] == (1205, "boom") && !table.ContainsKey(1207) && changed == 4, $"changed={changed}");
    var again = HitEffectsModel.Apply(plan.Where(b => !b.Replace), table.ContainsKey, k => table[k], (k, v) => table[k] = v, k => table.Remove(k),
                                      (row, id) => (id, row.Fx + "?"));
    Check("命中特效表：mod 武器的行补过就不再动（同一张表重复调用幂等）", again == 0 && table[1901] == (1901, "rifle"));
}

{
    var root = NewRoot(); var d = Path.Combine(root, "m"); Directory.CreateDirectory(d);
    File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\"}");
    File.WriteAllText(Path.Combine(d, "client.json"),
        "{\"attacks\":[],\"patches\":[],\"weapons\":[" +
        "{\"sid\":1903,\"template\":1002,\"name\":{},\"desc\":{},\"effects\":null,\"model\":{\"motion\":1002,\"icon\":\"a/icon.png\"," +
        "\"materials\":{\"1002\":{\"_MainTex\":{\"file\":\"a/c.png\",\"srgb\":true},\"_MetallicGlossMap\":{\"file\":\"a/s.png\",\"srgb\":false}}}}}," +
        "{\"sid\":1904,\"template\":1002,\"name\":{},\"desc\":{},\"effects\":null,\"model\":null}]}");
    var r = ModScanner.Scan(root);
    var w = r.Ok ? r.Mods[0].Weapons : null;
    Check("读取武器的模型声明", r.Ok && w[0].Model.Motion == 1002 && w[0].Model.Icon == "a/icon.png" &&
          w[0].Model.Materials["1002"]["_MainTex"].File == "a/c.png" && w[0].Model.Materials["1002"]["_MainTex"].Srgb &&
          !w[0].Model.Materials["1002"]["_MetallicGlossMap"].Srgb && w[1].Model == null, r.Error);
}


{
    var root = NewRoot(); var d = Path.Combine(root, "m"); Directory.CreateDirectory(d);
    File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\"}");
    File.WriteAllText(Path.Combine(d, "client.json"),
        "{\"attacks\":[],\"patches\":[],\"weapons\":[]," +
        "\"monsters\":[{\"sid\":40011,\"base\":21013,\"name\":{\"English\":\"Proto\"},\"shape\":null},{\"sid\":40021,\"base\":21013,\"name\":{},\"shape\":3083}]," +
        "\"levels\":[{\"id\":8100101,\"like\":1101177,\"layer\":1,\"name\":{\"English\":\"L\"}},{\"id\":8100102,\"like\":null,\"layer\":1,\"name\":{}}]}");
    var r = ModScanner.Scan(root);
    var m = r.Ok ? r.Mods[0] : null;
    Check("读取怪物与关卡声明", r.Ok && m.Monsters.Count == 2 && m.Monsters[0].Sid == 40011 && 
          m.Monsters[0].Base == 21013 && m.Monsters[0].Shape == 0 && m.Monsters[0].Name["English"] == "Proto" && m.Monsters[1].Shape == 3083 &&
          m.Levels.Count == 2 && m.Levels[0].Id == 8100101 && m.Levels[0].Like == 1101177 && m.Levels[0].Layer == 1 &&
          m.Levels[1].Like == 0 && m.Levels[0].Name["English"] == "L", r.Error);
}
{
    string M(string id, int sid) => $"{{\"id\":\"{id}\",\"version\":\"1\"}}|{{\"monsters\":[{{\"sid\":{sid},\"base\":21013,\"name\":{{}},\"shape\":null}}]}}";
    string L(int id) => $"{{\"levels\":[{{\"id\":{id},\"like\":null,\"layer\":1,\"name\":{{}}}}]}}";
    ScanResult Two(string a, string b)
    {
        var root = NewRoot();
        foreach (var (id, parts) in new[] { ("a", a.Split('|')), ("b", b.Split('|')) })
        {
            var d = Path.Combine(root, id); Directory.CreateDirectory(d);
            File.WriteAllText(Path.Combine(d, "mod.json"), parts[0]);
            File.WriteAllText(Path.Combine(d, "client.json"), parts[1]);
        }
        return ModScanner.Scan(root);
    }

    var r1 = Two(M("a", 40011), M("b", 40011));
    Check("跨 mod 怪物 SID 冲突", !r1.Ok && r1.Error.Contains("40011") && r1.Error.Contains("'a'") && r1.Error.Contains("'b'"), r1.Error);
    var r3 = Two(M("a", 40011), M("b", 40012));
    Check("同 SID / 10 的怪物可以共存（种类号就是各自的 sid）", r3.Ok, r3.Error);
    var r4 = Two("{\"id\":\"a\",\"version\":\"1\"}|" + L(8100101), "{\"id\":\"b\",\"version\":\"1\"}|" + L(8100101));
    Check("跨 mod 关 id 冲突", !r4.Ok && r4.Error.Contains("8100101"), r4.Error);
}

{
    // 怪物自带模型：client.json 读出 Model；模型号必须是 SID + 10000
    string One(int shape) => "{\"monsters\":[{\"sid\":40011,\"base\":21013,\"name\":{},\"shape\":" + shape + ",\"model\":{\"motion\":2101,\"icon\":null," +
        "\"materials\":{\"2101\":{\"_MainTex\":{\"file\":\"a/c.png\",\"srgb\":true}}},\"meshes\":{\"monster_body_2002_11\":\"a/b.gfmesh\"}}}]}";
    ScanResult Scan1(string client)
    {
        var root = NewRoot(); var d = Path.Combine(root, "m"); Directory.CreateDirectory(d);
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\"}");
        File.WriteAllText(Path.Combine(d, "client.json"), client);
        return ModScanner.Scan(root);
    }

    var ok = Scan1(One(50011));
    var mm = ok.Ok ? ok.Mods[0].Monsters[0] : null;
    Check("读取怪物的模型声明", ok.Ok && mm.Shape == 50011 && mm.Model.Motion == 2101 && mm.Model.Icon == null &&
          mm.Model.Materials["2101"]["_MainTex"].File == "a/c.png" && mm.Model.Meshes["monster_body_2002_11"] == "a/b.gfmesh", ok.Error);
    var bad = Scan1(One(50012));
    Check("自带模型的怪物的模型号必须是 SID + 10000", !bad.Ok && bad.Error.Contains("50011") && bad.Error.Contains("50012"), bad.Error);
    var none = Scan1("{\"monsters\":[{\"sid\":40011,\"base\":21013,\"name\":{},\"shape\":3083,\"model\":null}]}");
    Check("没有 model 的怪物不受模型号规则约束", none.Ok && none.Mods[0].Monsters[0].Model == null && none.Mods[0].Monsters[0].Shape == 3083, none.Error);
}

{
    // 路径标记：目录编号换成自己的模型号
    const string main = "Res/Characters/Monsters/Common/2101/2101";
    Check("目录编号", ModelPaths.DirNumber(main) == "2101" && ModelPaths.DirNumber("Res/Characters/Monsters/Common/2101/2101_Ragdoll") == "2101" &&
          ModelPaths.DirNumber("Res/Characters/Monsters/Common/2101/2117") == null && ModelPaths.DirNumber("Res/Characters/Hero/101/101_Body") == "101" &&
          ModelPaths.DirNumber("Res/Characters/Hero/Common/Hero") == null && ModelPaths.DirNumber("2101") == null && ModelPaths.DirNumber("") == null &&
          ModelPaths.DirNumber(null) == null);
    Check("换成自己的模型号", ModelPaths.Mark(main, 50011) == "Res/Characters/Monsters/Common/50011/50011" &&
          ModelPaths.Mark("Res/Characters/Monsters/Common/2101/2101_Slay_Ragdoll", 50011) == "Res/Characters/Monsters/Common/50011/50011_Slay_Ragdoll" &&
          ModelPaths.Mark("2101/2101_a", 50011) == "50011/50011_a" && ModelPaths.Mark("Res/X/2101/2117", 50011) == null);
    var (mine, theirs) = ModelPaths.Alias(main, 50011);
    Check("片段对与换回", mine == "/50011/50011" && theirs == "/2101/2101" &&
          ModelPaths.Unmark("Res/Characters/Monsters/Common/50011/50011_Ragdoll", mine, theirs) == "Res/Characters/Monsters/Common/2101/2101_Ragdoll" &&
          ModelPaths.Unmark("Res/Sound/x", mine, theirs) == "Res/Sound/x");
    // Mark 之后 Unmark 必得原路径
    foreach (var p in new[] { main, main + "_model", main + "_Slay_Ragdoll", "Res/Characters/Monsters/Elite/3087/3087_Unbalance_Ragdoll" })
    {
        var (m2, t2) = ModelPaths.Alias(p, 51234);
        Check("往返 " + p, ModelPaths.Unmark(ModelPaths.Mark(p, 51234), m2, t2) == p);
    }

    var plan = ModelPaths.Plan(new Dictionary<string, string>
    {
        ["ModelFile"] = main, ["GalleryModelFile"] = main + "_model", ["DeadModelFile"] = main + "_Ragdoll", ["TeamModelFile"] = "",
        ["HandModelFile"] = null, ["RagdollModelFile"] = "Res/Characters/Monsters/Common/2101/2101_Slay_Ragdoll",
        ["UnbalanceRagdollModelFile"] = "Res/Characters/Monsters/Elite/3001/3001_Unbalance_Ragdoll"
    }, 50011);
    Check("按 ModelFile 的编号规划各字段", plan.Pair == ("/50011/50011", "/2101/2101") && plan.Fields.Count == 4 &&
          plan.Fields["ModelFile"] == "Res/Characters/Monsters/Common/50011/50011" && plan.Fields["GalleryModelFile"].EndsWith("50011/50011_model") &&
          plan.Fields["DeadModelFile"].EndsWith("50011/50011_Ragdoll") && plan.Fields["RagdollModelFile"].EndsWith("50011/50011_Slay_Ragdoll") &&
          !plan.Fields.ContainsKey("UnbalanceRagdollModelFile") && plan.Problems.Count == 1 && plan.Problems[0].Contains("3001"));
    var odd = ModelPaths.Plan(new Dictionary<string, string> { ["ModelFile"] = "Res/Characters/Monsters/Common/2006/2007" }, 50011);
    Check("ModelFile 不符合约定：不换", odd.Pair == null && odd.Fields.Count == 0 && odd.Problems.Count == 1);
}

// ---- 新地图（maps） ----
string MapMod(string root, string folder, string id, string mapsJson, bool files = true)
{
    var d = Path.Combine(root, folder);
    Directory.CreateDirectory(Path.Combine(d, "logic"));
    File.WriteAllText(Path.Combine(d, "mod.json"), $"{{\"id\":\"{id}\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}}");
    File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"maps\":{mapsJson}}}");
    File.WriteAllText(Path.Combine(d, "logic", "m.pyc"), "x");
    if (files)
    {
        Directory.CreateDirectory(Path.Combine(d, "maps", "8000101"));
        File.WriteAllText(Path.Combine(d, "maps", "8000101", "scene.bundle"), "s");
        File.WriteAllText(Path.Combine(d, "maps", "8000101", "assets.bundle"), "a");
    }
    return d;
}

const string MapJson = "[{\"id\":8000101,\"like\":1230111,\"name\":{\"English\":\"Room\"},\"areas\":[1,99],\"scene\":\"maps/8000101/scene.bundle\",\"assets\":\"maps/8000101/assets.bundle\"," +
                      "\"prefabs\":[\"Res/ArtMapRootPrefab/8000101/Area1\",\"Res/ArtMapRootPrefab/8000101/Area99\",\"Res/MapRootPrefab/8000101/AirWall/AirWall\",\"Res/SceneEffects/8000101/EffectRoot\"]}]";
{
    var root = NewRoot(); MapMod(root, "a", "a", MapJson);
    var r = ModScanner.Scan(root);
    var m = r.Ok ? r.Mods[0].Maps : null;
    Check("读 client.json 的 maps", r.Ok && m.Count == 1 && m[0].Id == 8000101 && m[0].Like == 1230111 && m[0].Name["English"] == "Room" &&
          m[0].Areas.Count == 2 && m[0].Prefabs.Count == 4 && m[0].Scene == "maps/8000101/scene.bundle", r.Error);
    var mods = r.Mods;
    Check("场景包名 data<地图号> 反查", MapPaths.ByBundleName(mods, "data8000101") != null && MapPaths.ByBundleName(mods, "data8000102") == null &&
          MapPaths.ByBundleName(mods, "data1230111") == null && MapPaths.ByBundleName(mods, "data08000101") == null && MapPaths.ByBundleName(mods, "home") == null &&
          MapPaths.ByBundleName(mods, "loading") == null && MapPaths.ByBundleName(mods, "data") == null && MapPaths.ByBundleName(mods, null) == null);
    var hit = MapPaths.ByBundleName(mods, "data8000101").Value;
    Check("场景包路径在 mod 目录里", MapPaths.ScenePath(hit.Mod, hit.Map) == Path.GetFullPath(Path.Combine(hit.Mod.Dir, "maps/8000101/scene.bundle")) &&
          MapPaths.AssetsPath(hit.Mod, hit.Map).EndsWith("assets.bundle"));
    foreach (var p in new[] { "Res/ArtMapRootPrefab/8000101/Area1", "res/artmaprootprefab/8000101/area1", "Res\\ArtMapRootPrefab\\8000101\\Area1", "/Res/ArtMapRootPrefab/8000101/Area1/",
                              "Res/ArtMapRootPrefab/8000101/Area1.prefab" })
        Check("预制体路径匹配 " + p, MapPaths.ByPrefab(mods, p)?.Asset == "res/artmaprootprefab/8000101/area1");
    Check("四个预制体都能匹配", MapPaths.ByPrefab(mods, "Res/MapRootPrefab/8000101/AirWall/AirWall")?.Asset == "res/maprootprefab/8000101/airwall/airwall" &&
          MapPaths.ByPrefab(mods, "Res/SceneEffects/8000101/EffectRoot")?.Asset == "res/sceneeffects/8000101/effectroot" &&
          MapPaths.ByPrefab(mods, "Res/ArtMapRootPrefab/8000101/Area99") != null);
    Check("别的路径不匹配", MapPaths.ByPrefab(mods, "Res/ArtMapRootPrefab/1230111/Area1") == null && MapPaths.ByPrefab(mods, "Res/ArtMapRootPrefab/8000101/Area2") == null &&
          MapPaths.ByPrefab(mods, "ArtMapRootPrefab/8000101/Area1") == null && MapPaths.ByPrefab(mods, "") == null && MapPaths.ByPrefab(mods, null) == null &&
          MapPaths.ByPrefab(mods, "Res/Weapons/1002/1002") == null);
    var ids = new[] { "8000101" };
    Check("廉价预判：路径含地图号才继续", MapPaths.MayBeMapPath(ids, "Res/ArtMapRootPrefab/8000101/Area1") && !MapPaths.MayBeMapPath(ids, "Res/Characters/Monsters/Common/2101/2101") &&
          !MapPaths.MayBeMapPath(ids, null) && !MapPaths.MayBeMapPath(ids, "Res/x") && !MapPaths.MayBeMapPath(new string[0], "Res/ArtMapRootPrefab/8000101/Area1"));
    Check("廉价预判：包名", MapPaths.MayBeSceneBundle("data8000101") && !MapPaths.MayBeSceneBundle("data1230111") && !MapPaths.MayBeSceneBundle("data100001") &&
          !MapPaths.MayBeSceneBundle("home") && !MapPaths.MayBeSceneBundle(null) && !MapPaths.MayBeSceneBundle("data2815"));
    Check("按地图号取", MapPaths.ById(mods, 8000101) != null && MapPaths.ById(mods, 1) == null);
}
{
    var root = NewRoot(); MapMod(root, "a", "a", MapJson, files: false);
    var r = ModScanner.Scan(root);
    Check("缺场景包 / 资源包文件 -> 整套不启用", !r.Ok && r.Error.Contains("8000101") && r.Error.Contains("缺少"), r.Error);
}
{
    var root = NewRoot(); MapMod(root, "a", "a", MapJson.Replace("8000101\",\"like", "7999999\",\"like").Replace("\"id\":8000101", "\"id\":7999999"));
    var r = ModScanner.Scan(root);
    Check("地图号区间", !r.Ok && r.Error.Contains("7999999"), r.Error);
}
{
    var root = NewRoot(); MapMod(root, "a", "a", MapJson); MapMod(root, "b", "b", MapJson);
    var r = ModScanner.Scan(root);
    Check("地图号冲突", !r.Ok && r.Error.Contains("地图号 8000101 冲突"), r.Error);
}
{
    var root = NewRoot(); MapMod(root, "a", "a", MapJson.Replace("\"prefabs\":[", "\"prefabs\":[],\"x\":["));
    var r = ModScanner.Scan(root);
    Check("没有预制体清单 -> 不启用", !r.Ok && r.Error.Contains("预制体"), r.Error);
}

// ---- 插入关序后的客户端关卡进度显示（LevelProgress）----
{
    const string report = "{\"ok\":true,\"level_inserts\":{\"1\":{\"orig_size\":4,\"size\":5,\"inserted\":[1],\"to_orig\":{\"0\":0,\"1\":1,\"2\":1,\"3\":2,\"4\":3,\"5\":4,\"6\":5}}}}";
    var root = System.Text.Json.JsonDocument.Parse(report).RootElement;
    var parsed = LevelProgress.Parse(root);
    var l1 = parsed.GetValueOrDefault(1);
    Check("回报解析：幕号、关数、插入的关序", parsed.Count == 1 && l1 != null && l1.OrigSize == 4 && l1.Size == 5 && l1.Extra == 1 && l1.Inserted.SequenceEqual(new[] { 1 }));
    Check("回报解析：新关序 -> 原关序", l1.ToOrig[1] == 1 && l1.ToOrig[2] == 1 && l1.ToOrig[5] == 4 && l1.ToOrig[6] == 5);
    Check("没有 level_inserts / 空 / 不是对象 -> 空表", LevelProgress.Parse(System.Text.Json.JsonDocument.Parse("{\"ok\":true}").RootElement).Count == 0 &&
          LevelProgress.Parse(System.Text.Json.JsonDocument.Parse("{\"level_inserts\":{}}").RootElement).Count == 0 &&
          LevelProgress.Parse(System.Text.Json.JsonDocument.Parse("[1]").RootElement).Count == 0 &&
          LevelProgress.Parse(System.Text.Json.JsonDocument.Parse("{\"level_inserts\":[1]}").RootElement).Count == 0);
    Check("回报解析：残缺的项被忽略，插入数 0 的项被忽略", LevelProgress.Parse(System.Text.Json.JsonDocument.Parse(
        "{\"level_inserts\":{\"x\":{\"orig_size\":1,\"size\":2},\"2\":{\"orig_size\":3},\"3\":{\"orig_size\":3,\"size\":3},\"4\":{\"orig_size\":2,\"size\":3}}}").RootElement).Keys.SequenceEqual(new[] { 4 }));

    LevelProgress.Set(null);
    Check("没有回报时：任何幕都查不到，Any 为假", !LevelProgress.Any && LevelProgress.For(1) == null && LevelProgress.OriginalOf(1, 3) == 3 && LevelProgress.Describe() == "无");
    LevelProgress.Set(parsed);
    Check("设置后能查到；新关序换原关序", LevelProgress.Any && LevelProgress.For(1) == l1 && LevelProgress.For(2) == null &&
          LevelProgress.OriginalOf(1, 3) == 2 && LevelProgress.OriginalOf(1, 1) == 1 && LevelProgress.OriginalOf(2, 3) == 3 && LevelProgress.OriginalOf(1, 99) == -1);

    // 战斗内进度牌
    Check("进度牌：原版 / 对不上不动", LevelProgress.PlanHud(null, 5, 5).To == 0 && LevelProgress.PlanHud(l1, 5, 5).To == 0 && LevelProgress.PlanHud(l1, 6, 6).To == 0);
    Check("进度牌：现有 5 个、服务端关数 6 -> 补第 6 个", LevelProgress.PlanHud(l1, 5, 6) == (6, 6, "补节点"));
    Check("进度牌：现有 4 个、服务端关数 6 -> 补 5..6", LevelProgress.PlanHud(l1, 4, 6) is (5, 6, _));

    // 横幅：Fight[关序] = mapeffect 号
    var fight = new Dictionary<int, int> { [1] = 2001, [2] = 2002, [3] = 2003, [4] = 2004 };
    Check("横幅：已有的关序原样", LevelProgress.PickBanner(fight, 2006, 3, _ => true) == 2003);
    Check("横幅：缺的第 5 关取 Boss-1（图存在时）", LevelProgress.PickBanner(fight, 2006, 5, id => id == 2005) == 2005);
    Check("横幅：图不存在时沿用前一关", LevelProgress.PickBanner(new Dictionary<int, int> { [1] = 2013, [2] = 2014, [3] = 2015 }, 2018, 4, _ => false) == 2015);
    Check("横幅：值为 0 视为缺", LevelProgress.PickBanner(new Dictionary<int, int> { [1] = 0, [2] = 2008 }, 2012, 1, _ => false) == 0);
    LevelProgress.Set(null);
}

// ---- 截图诊断的纯逻辑 ----
{
    Check("截图间隔：缺省 / 空 / 非法 / 非正 / 过大 -> 2 秒", ShotPolicy.ParseInterval("") == 2f && ShotPolicy.ParseInterval(null) == 2f && ShotPolicy.ParseInterval("abc") == 2f &&
          ShotPolicy.ParseInterval("0") == 2f && ShotPolicy.ParseInterval("-3") == 2f && ShotPolicy.ParseInterval("99999") == 2f);
    Check("截图间隔：数字（含小数、空白、换行）", ShotPolicy.ParseInterval("5") == 5f && ShotPolicy.ParseInterval(" 0.5\r\n") == 0.5f);
    var names = Enumerable.Range(0, 45).Select(i => $"20261128-1200{i:00}-000.png").ToList();
    names.Add("20261128-120010-500_loading.png");
    var del = ShotPolicy.ToDelete(names.OrderByDescending(n => n));
    Check("截图清理：留最近 40 张，删最旧的 6 张", del.Count == 6 && del[0] == "20261128-120000-000.png" && del.All(d => string.CompareOrdinal(d, "20261128-120006-000.png") < 0 || d.Contains("120010-500") == false) && !del.Contains("20261128-120044-000.png"));
    Check("截图清理：不足 40 张不删", ShotPolicy.ToDelete(names.Take(40)).Count == 0 && ShotPolicy.ToDelete(new string[0]).Count == 0);
}

// ---- 自绘关卡进度条的数据模型（LevelBarModel）----
{
    string St(BarModel m) => string.Concat(m.Nodes.Select(n => n.State == BarState.Passed ? 'P' : n.State == BarState.Current ? 'C' : '.'));
    var m4 = BarModel.Build(4, true, 0, null, 928);
    Check("原版第 1 幕：准备关 + 4 小关 + Boss = 6 个节点，类型依次", m4.Nodes.Count == 6 && m4.Nodes[0].Kind == BarKind.Begin && m4.Nodes.Skip(1).Take(4).All(n => n.Kind == BarKind.Normal) && m4.Nodes[5].Kind == BarKind.Boss);
    Check("在准备关：只有 0 号是当前，其余未到；连线都不亮", St(m4) == "C....." && m4.Segments.Count == 5 && m4.Segments.All(sg => !sg.Lit));
    var m4b = BarModel.Build(4, true, 2, null, 928);
    Check("在第 2 关：0、1 已过，2 当前，其后未到", St(m4b) == "PPC..." && m4b.Current == 2);
    Check("连线：到达了的才亮（0-1、1-2 亮，2-3 起不亮）", m4b.Segments.Select(sg => sg.Lit).SequenceEqual(new[] { true, true, false, false, false }));
    Check("在 Boss：前面全部已过、连线全亮", St(BarModel.Build(4, true, 5, null, 928)) == "PPPPPC" && BarModel.Build(4, true, 5, null, 928).Segments.All(sg => sg.Lit));
    Check("当前关越界：夹到两端", BarModel.Build(4, true, 99, null, 928).Current == 5 && BarModel.Build(4, true, -3, null, 928).Current == 0);
    Check("等距：首尾离边缘 Margin，相邻间距一致", Math.Abs(m4.Nodes[0].X - BarModel.Margin) < 0.01f && Math.Abs(m4.Nodes[5].X - (928 - BarModel.Margin)) < 0.01f &&
          m4.Nodes.Zip(m4.Nodes.Skip(1), (a, b) => b.X - a.X).All(d => Math.Abs(d - m4.Pitch) < 0.01f));
    Check("原版 4 小关不缩小图标", m4.Scale == 1f && BarModel.Build(3, true, 0, null, 1094).Scale == 1f && BarModel.Build(2, true, 0, null, 825).Scale == 1f);
    Check("原版 3 / 2 小关：节点 5 / 4 个", BarModel.Build(3, true, 0, null, 1094).Nodes.Count == 5 && BarModel.Build(2, true, 0, null, 825).Nodes.Count == 4);

    // 插入：第 1 幕 5 小关，插入的新关序 1 -> 标记第 1 个小关
    var ins5 = BarModel.Build(5, true, 1, new[] { 1 }, 928);
    Check("插入后 5 小关：7 个节点，当前在第 1 关", ins5.Nodes.Count == 7 && ins5.Current == 1 && St(ins5) == "PC.....");
    Check("mod 关标记：只标插入的那一关，不标准备关 / Boss / 其它小关", ins5.Nodes.Where(n => n.Modded).Select(n => n.Index).SequenceEqual(new[] { 1 }));
    Check("mod 关标记：标记的序号越界或指向准备关 / Boss 时忽略", BarModel.Build(4, true, 0, new[] { 0, 5, 9 }, 928).Nodes.All(n => !n.Modded));
    Check("多个插入", BarModel.Build(6, true, 0, new[] { 1, 3 }, 928).Nodes.Where(n => n.Modded).Select(n => n.Index).SequenceEqual(new[] { 1, 3 }));

    // 任意关数与缩放
    var m8 = BarModel.Build(8, true, 0, null, 928);
    Check("8 小关（10 个节点）：间距 95 不缩", m8.Nodes.Count == 10 && m8.Scale >= 0.98f);
    var m12 = BarModel.Build(12, true, 3, null, 928);
    Check("12 小关：自动缩小，且小于 1、不小于下限", m12.Nodes.Count == 14 && m12.Scale < 0.85f && m12.Scale >= BarModel.MinScale);
    var m40 = BarModel.Build(40, true, 0, null, 928);
    Check("40 小关：缩到下限，仍然 42 个节点且都在宽度内", m40.Scale == BarModel.MinScale && m40.Nodes.Count == 42 && m40.Nodes.All(n => n.X >= 0 && n.X <= 928));
    Check("小关越多图标越小（单调）", Enumerable.Range(4, 30).Select(n => BarModel.Build(n, true, 0, null, 928).Scale).Zip(Enumerable.Range(5, 29).Select(n => BarModel.Build(n, true, 0, null, 928).Scale), (a, b) => b <= a).All(x => x));
    Check("更宽的进度条缩得晚", BarModel.Build(12, true, 0, null, 1400).Scale > m12.Scale);
    Check("0 小关：准备关 + Boss", BarModel.Build(0, true, 1, null, 928).Nodes.Count == 2 && St(BarModel.Build(0, true, 1, null, 928)) == "PC");
    Check("没有 Boss 的幕：末尾是小关", BarModel.Build(3, false, 3, null, 928).Nodes.Last().Kind == BarKind.Normal && BarModel.Build(3, false, 3, null, 928).Nodes.Count == 4);
    var one = BarModel.Build(0, false, 0, null, 928);
    Check("只有准备关：居中", one.Nodes.Count == 1 && one.Nodes[0].X == 464 && one.Segments.Count == 0);
    Check("Describe 写清节点数、当前位置、状态与 mod 标记", ins5.Describe().Contains("节点 7 个") && ins5.Describe().Contains("当前=1") && ins5.Describe().Contains("[P MC . . . . .]"));
    Check("图标尺寸：与原版图标一致", BarModel.BaseSize(BarKind.Normal) == (46f, 44f) && BarModel.GlowSize(BarKind.Begin) == (91f, 91f));

    // 配置与显示规则
    Check("配置解析：缺省 / 乱写 -> auto；always / off 及别名", LevelBarPolicy.ParseMode(null) == LevelBarPolicy.Mode.Auto && LevelBarPolicy.ParseMode("xx") == LevelBarPolicy.Mode.Auto &&
          LevelBarPolicy.ParseMode(" Always ") == LevelBarPolicy.Mode.Always && LevelBarPolicy.ParseMode("ON") == LevelBarPolicy.Mode.Always && LevelBarPolicy.ParseMode("off") == LevelBarPolicy.Mode.Off);
    Check("启用：auto 只在有插入 / 自定义幕时；always 总是；off 从不", !LevelBarPolicy.ShouldUse(LevelBarPolicy.Mode.Auto, false, false) && LevelBarPolicy.ShouldUse(LevelBarPolicy.Mode.Auto, true, false) &&
          LevelBarPolicy.ShouldUse(LevelBarPolicy.Mode.Auto, false, true) && LevelBarPolicy.ShouldUse(LevelBarPolicy.Mode.Always, false, false) && !LevelBarPolicy.ShouldUse(LevelBarPolicy.Mode.Off, true, true));
    Check("显示规则：幕号 <= 0 不显示", !LevelBarPolicy.Visible(0, false, 2, 1) && !LevelBarPolicy.Visible(-1, true, 2, 1));
    Check("显示规则：隐藏关（类型 3）进出不显示，结算中除外", !LevelBarPolicy.Visible(1, false, 3, 2) && !LevelBarPolicy.Visible(1, false, 2, 3) && LevelBarPolicy.Visible(1, true, 3, 3));
    Check("显示规则：准备关 / 小关 / Boss 显示", LevelBarPolicy.Visible(1, false, 1, 0) && LevelBarPolicy.Visible(1, false, 2, 1) && LevelBarPolicy.Visible(2, false, 4, 2));

    // 回报里的自定义幕
    var customReport = System.Text.Json.JsonDocument.Parse("{\"custom_layers\":[7,9,\"x\"]}").RootElement;
    LevelProgress.Set(null, LevelProgress.ParseCustomLayers(customReport));
    Check("自定义幕：回报 custom_layers 读入，Any 为真", LevelProgress.IsCustom(7) && LevelProgress.IsCustom(9) && !LevelProgress.IsCustom(1) && LevelProgress.Any);
    Check("自定义幕：没有字段 / 不是数组 -> 空", !LevelProgress.ParseCustomLayers(System.Text.Json.JsonDocument.Parse("{}").RootElement).Any() && !LevelProgress.ParseCustomLayers(System.Text.Json.JsonDocument.Parse("{\"custom_layers\":3}").RootElement).Any());
    LevelProgress.Set(null);
}

// ---- 自定义幕的客户端（ActLayers）----
{
    const string rep = "{\"act_layers\":{\"layer_count\":3,\"layers\":{\"1\":{\"mod\":false,\"orig\":1},\"2\":{\"mod\":true,\"id\":\"trial\",\"name\":{\"English\":\"Trial\",\"SimpleCN\":\"试炼之幕\"},\"like\":1,\"orig\":1,\"after\":1},\"3\":{\"mod\":false,\"orig\":2}}}}";
    var root = System.Text.Json.JsonDocument.Parse(rep).RootElement;
    var parsed = ActLayers.Parse(root, out var count);
    Check("回报解析：3 层，第 2 层是 mod 幕", count == 3 && parsed.Count == 3 && parsed[2].Mod && parsed[2].Id == "trial" && parsed[2].Like == 1 && !parsed[1].Mod && !parsed[3].Mod);
    Check("回报解析：没有 / 残缺 -> 空", ActLayers.Parse(System.Text.Json.JsonDocument.Parse("{}").RootElement, out var c0).Count == 0 && c0 == 0 &&
          ActLayers.Parse(System.Text.Json.JsonDocument.Parse("{\"act_layers\":{}}").RootElement, out _).Count == 0 &&
          ActLayers.Parse(System.Text.Json.JsonDocument.Parse("{\"act_layers\":{\"layers\":{\"1\":{\"mod\":false}}}}").RootElement, out _).Count == 0);
    Check("回报解析：名字可以是字符串", ActLayers.Parse(System.Text.Json.JsonDocument.Parse("{\"act_layers\":{\"layers\":{\"2\":{\"mod\":true,\"orig\":1,\"name\":\"T\"}}}}").RootElement, out _)[2].Name[""] == "T");
    ActLayers.Set(null, 0);
    Check("没有幕：不换、不是 mod、Any 为假", !ActLayers.Any && ActLayers.Alias(2) == 2 && !ActLayers.IsMod(2) && ActLayers.NameOf(2, "English") == null && ActLayers.AliasFields(2, 2, 2, 2) == (2, 2, 2));
    ActLayers.Set(parsed, count);
    Check("层号别名：顺延的原版幕换回原层，mod 幕换成 like，第 1 层不变", ActLayers.Alias(1) == 1 && ActLayers.Alias(2) == 1 && ActLayers.Alias(3) == 2 && ActLayers.Alias(9) == 9);
    Check("三个层字段：只换等于实际层号的", ActLayers.AliasFields(3, 3, 3, 3) == (2, 2, 2) && ActLayers.AliasFields(3, 3, 2, 3) == (2, 2, 2) && ActLayers.AliasFields(3, 3, 7, 3) == (2, 7, 2));
    Check("三个层字段：服务端已发 like 的（CurBaseLayer）不再换", ActLayers.AliasFields(2, 2, 1, 2) == (1, 1, 1) && ActLayers.AliasFields(1, 1, 1, 1) == (1, 1, 1));
    Check("幕名：当前语言 / English / SimpleCN / 幕标识", ActLayers.NameOf(2, "SimpleCN") == "试炼之幕" && ActLayers.NameOf(2, "German") == "Trial" && ActLayers.NameOf(2, null) == "Trial" && ActLayers.NameOf(1, "English") == null && ActLayers.NameOf(3, "English") == null);
    Check("幕名：没有名字时用幕标识", ActLayers.PickName(null, "English", "trial") == "trial" && ActLayers.PickName(new Dictionary<string, string>(), "English", "x") == "x" &&
          ActLayers.PickName(new Dictionary<string, string> { ["French"] = "Épreuve" }, "English", "x") == "Épreuve");
    Check("横幅文本：中文 / 英文 / Boss / 准备关与隐藏关不出", ActLayers.BannerText("试炼之幕", 2, 3, 2, "SimpleCN") == "试炼之幕 · 第 2 关" && ActLayers.BannerText("Trial", 2, 3, 2, "English") == "Trial · Stage 2" &&
          ActLayers.BannerText("Trial", 3, 3, 4, "English") == "Trial · Boss" && ActLayers.BannerText("Trial", 3, 3, 2, "English") == "Trial · Boss" &&
          ActLayers.BannerText("Trial", 0, 3, 1, "English") == null && ActLayers.BannerText("Trial", 1, 3, 3, "English") == null && ActLayers.BannerText("", 1, 3, 2, "English") == null);
    Check("横幅透明度：渐入 / 停留 / 渐出 / 结束", ActLayers.BannerAlpha(-1) == 0 && Math.Abs(ActLayers.BannerAlpha(0.2f) - 0.5f) < 1e-4 && ActLayers.BannerAlpha(1f) == 1f &&
          ActLayers.BannerAlpha(ActLayers.FadeIn + ActLayers.Hold + ActLayers.FadeOut / 2) is > 0.49f and < 0.51f && ActLayers.BannerAlpha(10f) == 0f);
    ActLayers.Set(null, 0);
}

{
    // 英雄：client.json 的 heroes 解析与校验
    string SkillJson(int sid, string key, string nodes = null, bool hold = false) =>
        $"{{\"sid\":{sid},\"key\":\"{key}\",\"name\":{{\"SimpleCN\":\"崩拳\"}},\"desc\":{{}},\"icon\":null,\"cooldown\":6.0,\"hold\":{(hold ? "true" : "false")},\"charge_time\":1.0,\"forbid_rule\":1044,\"show\":{{}}," +
        $"\"nodes\":[{nodes ?? "{\"index\":0,\"name\":\"Dash\",\"kind\":\"WinkPos\",\"params\":{\"distance\":5.0,\"radius\":1.2,\"shape\":\"sphere\",\"target\":\"enemy\",\"stop_on_hit\":false},\"charge\":{},\"show\":{}}"}]}}";
    void HeroMod(string root, string folder, string id, string heroes, string skills = null, string requires = "")
    {
        var d = Path.Combine(root, folder);
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), $"{{\"id\":\"{id}\",\"version\":\"1\",\"requires\":[{requires}],\"modules\":[\"h\"]}}");
        File.WriteAllText(Path.Combine(d, "client.json"), skills == null ? $"{{\"heroes\":[{heroes}]}}" : $"{{\"heroes\":[{heroes}],\"skills\":[{skills}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "h.pyc"), "x");
    }
    // ---- 英雄的行（只有从零的一种：client.json 不带 base / skills） ----
    const string model = ",\"model\":{\"bundles\":[{\"file\":\"assets/p/arms.bundle\",\"prefabs\":{\"hand\":\"p_hand\"}}," +
                         "{\"file\":\"assets/p/body.bundle\",\"prefabs\":{\"teammate\":\"p_tm\",\"show\":\"p_show\"}}," +
                         "{\"file\":\"assets/p/body/ybot.bundle\",\"optional\":true,\"prefabs\":{\"teammate\":\"y_tm\"}}]," +
                         "\"hand\":{\"states\":[\"Hidden\",\"FormIdle\",\"Punch\"],\"default\":\"Hidden\",\"form_idle\":\"FormIdle\"}," +
                         "\"icons\":{\"head\":\"assets/p/icons/head.png\",\"talent\":[\"a.png\",\"b.png\",\"c.png\"]}}";
    const string slots0 = "{\"Career\":9090,\"Throw\":9084,\"\":1310}";
    const string attr0 = "{\"Hp\":6500,\"Shield\":6500,\"ShieldRate\":10,\"ShieldInterval\":300,\"MoveSpeed\":500,\"Armor\":0}";
    string S(int sid, string mdl = model, int career = 0, int shape = 0, string slots = slots0, string cs = "[9090]", string attr = attr0, string extra = "[]") =>
        $"{{\"sid\":{sid},\"name\":{{\"SimpleCN\":\"拳师\"}},\"desc\":{{\"SimpleCN\":\"简介\"}},\"start_weapon\":1202,\"extra_skills\":{extra}," +
        $"\"career\":{(career == 0 ? sid : career)},\"shape\":{(shape == 0 ? sid + 10000 : shape)},\"slots\":{slots}," +
        $"\"base_attr\":{attr},\"defend\":1,\"career_skills\":{cs}{mdl}}}";
    var scratchSkills = SkillJson(9090, "X") + "," + SkillJson(9084, "V");
    var root = NewRoot();
    HeroMod(root, "a", "a", S(540), scratchSkills);
    var r = ModScanner.Scan(root);
    var h = r.Ok && r.Mods[0].Heroes.Count == 1 ? r.Mods[0].Heroes[0] : null;
    Check("英雄：解析 sid / 名字 / 简介 / 开局武器", h != null && h.Sid == 540 && h.Scratch && h.Name["SimpleCN"] == "拳师" && h.Desc["SimpleCN"] == "简介" &&
          h.StartWeapon == 1202, r.Error);
    foreach (var legacy in new[] { "\"base\":220,", "\"base\":205,\"skills\":{\"Reload\":9051}," })
    {
        root = NewRoot(); HeroMod(root, "a", "a", S(540).Replace("\"name\":", legacy + "\"name\":"), scratchSkills);
        var old = ModScanner.Scan(root);
        var err = old.Skipped.FirstOrDefault()?.Error ?? old.Error ?? "";
        Check($"英雄：旧版本 SDK 的克隆形态（{legacy.TrimEnd(',')}）-> 这个 mod 不启用（解析失败），指向从零的写法", old.Mods.Count == 0 && old.Skipped.Count == 1 && err.Contains("克隆形态") &&
              err.Contains("hero_from_scratch.md") && err.Contains("base=" + (legacy.Contains("220") ? "220" : "205")), err);
    }
    root = NewRoot(); HeroMod(root, "a", "a", S(540).Replace("\"name\":", "\"base\":null,\"name\":"), scratchSkills);
    var baseNull = ModScanner.Scan(root);
    Check("英雄：base 为 null（旧版本 SDK 的从零英雄）照常读", baseNull.Ok && baseNull.Mods.Count == 1, baseNull.Skipped.FirstOrDefault()?.Error);
    foreach (var sid in new[] { 499, 1000, 220, 0 })
    {
        root = NewRoot(); HeroMod(root, "a", "a", S(sid, career: 600, shape: 10600), scratchSkills);
        var bad = ModScanner.Scan(root);
        Check($"英雄：SID {sid} 超出 500-999 -> 整套不启用", !bad.Ok && bad.Error.Contains("500-999") && bad.Mods.Count == 0, bad.Error);
    }
    foreach (var sid in new[] { 500, 999 })
    {
        root = NewRoot(); HeroMod(root, "a", "a", S(sid), scratchSkills);
        Check($"英雄：边界 {sid} 可用", ModScanner.Scan(root).Ok);
    }
    root = NewRoot(); HeroMod(root, "a", "a", S(540), scratchSkills); HeroMod(root, "b", "b", S(540, career: 541, shape: 10541));
    var dup = ModScanner.Scan(root);
    Check("英雄：跨 mod SID 冲突", !dup.Ok && dup.Error.Contains("540") && dup.Error.Contains("'a'") && dup.Error.Contains("'b'"), dup.Error);
    root = NewRoot(); HeroMod(root, "a", "a", S(540) + "," + S(540, career: 541, shape: 10541), scratchSkills);
    Check("英雄：同一 mod 内 SID 冲突", !ModScanner.Scan(root).Ok);
    var extraSkills = scratchSkills + "," + SkillJson(9061, "X") + "," + SkillJson(9062, "Y");
    root = NewRoot(); HeroMod(root, "a", "a", S(540, extra: "[{\"key\":\"Z\",\"skill\":9061},{\"key\":\"F5\",\"skill\":9062}]"), extraSkills);
    var ex = ModScanner.Scan(root);
    Check("英雄：额外技能键解析", ex.Ok && ex.Mods[0].Heroes[0].ExtraSkills.Count == 2 && ex.Mods[0].Heroes[0].ExtraSkills[0] == ("Z", 9061) && ex.Mods[0].Heroes[0].ExtraSkills[1] == ("F5", 9062), ex.Error);
    foreach (var key in new[] { "E", "W", "z", "Space", "F13", "" })
    {
        root = NewRoot(); HeroMod(root, "a", "a", S(540, extra: $"[{{\"key\":\"{key}\",\"skill\":9061}}]"), extraSkills);
        Check($"英雄：额外技能键 '{key}' 不可用", !ModScanner.Scan(root).Ok);
    }
    root = NewRoot(); HeroMod(root, "a", "a", S(540, extra: "[{\"key\":\"Z\",\"skill\":9061},{\"key\":\"Z\",\"skill\":9062}]"), extraSkills);
    var dupKey = ModScanner.Scan(root);
    Check("英雄：额外技能键重复", !dupKey.Ok && dupKey.Error.Contains("重复"), dupKey.Error);
    Check("英雄：额外技能键判定", ModScanner.ExtraKeyOk("Z") && ModScanner.ExtraKeyOk("Mouse4") && ModScanner.ExtraKeyOk("Alpha5") && !ModScanner.ExtraKeyOk("Alpha1") && !ModScanner.ExtraKeyOk("R") && !ModScanner.ExtraKeyOk(null));
    root = NewRoot(); Mod(root, "a", "a");
    Check("英雄：没有 heroes 的 mod 英雄列表为空", ModScanner.Scan(root).Mods[0].Heroes.Count == 0);

    root = NewRoot(); HeroMod(root, "a", "a", S(540), scratchSkills);
    var sc = ModScanner.Scan(root);
    var sh = sc.Ok ? sc.Mods[0].Heroes[0] : null;
    Check("从零英雄：解析 career / shape / slots / base_attr / defend / career_skills", sh != null && sh.Scratch && sh.Career == 540 &&
          sh.Shape == 10540 && sh.Slots.Count == 3 && sh.Slots["Throw"] == 9084 && sh.Slots[""] == 1310 && sh.BaseAttr["MoveSpeed"] == 500f && sh.Defend == 1 &&
          sh.CareerSkills.Count == 1 && sh.StartWeapon == 1202, sc.Error);
    Check("从零英雄：模型目录解析", sh?.Model != null && sh.Model.Bundles.Count == 3 && sh.Model.Bundles[2].Optional && sh.Model.HandStates.Count == 3 &&
          sh.Model.HandDefault == "Hidden" && sh.Model.HandFormIdle == "FormIdle" && sh.Model.Icons["head"] == "assets/p/icons/head.png" && sh.Model.TalentIcons.Count == 3 &&
          sh.Model.Dir != null);
    var res = sh?.Model?.Resolve(f => !f.Contains("ybot"));
    var res2 = sh?.Model?.Resolve(_ => true);
    Check("从零英雄：可选包不存在时跳过、存在时覆盖同名角色", res != null && res["teammate"].Prefab == "p_tm" && res["hand"].File == "assets/p/arms.bundle" &&
          res2["teammate"].Prefab == "y_tm" && res2["show"].Prefab == "p_show");
    {
        using var shDoc = System.Text.Json.JsonDocument.Parse(
            "{\"bundles\":[{\"file\":\"a.bundle\",\"prefabs\":{\"hand\":\"h\"}}," +
            "{\"file\":\"b.bundle\",\"prefabs\":{\"teammate\":\"t\"},\"shader\":\"X/Body\",\"materials\":{\"glow\":\"X/Glow\"}}]}");
        var shSpec = HeroModelSpec.Read(shDoc.RootElement, "/m");
        var a0 = shSpec.BundleOf("a.bundle");
        var b0 = shSpec.BundleOf("B.BUNDLE");
        Check("从零英雄：材质 shader 按模型目录决定（不从断开的材质引用读）",
              HeroModelSpec.ShaderFor(a0, "pugilist_fpp") == HeroModelSpec.DefaultShader &&
              HeroModelSpec.ShaderFor(b0, "skin") == "X/Body" &&
              HeroModelSpec.ShaderFor(b0, "glow") == "X/Glow" &&
              HeroModelSpec.ShaderFor(b0, "glow (Instance)") == "X/Glow" &&
              HeroModelSpec.ShaderFor(null, null) == HeroModelSpec.DefaultShader &&
              shSpec.BundleOf("c.bundle") == null);
    }
    {
        using var srcDoc = System.Text.Json.JsonDocument.Parse(
            "{\"bundles\":[{\"file\":\"assets/p/arms.bundle\",\"prefabs\":{\"hand\":\"h\"},\"materials\":{\"g\":\"GFMod/m/Pulse\"}}]," +
            "\"shaders\":{\"Lightweight Render Pipeline/M1/Character\":{\"game\":{\"bundle\":\"data468\",\"asset\":\"assets/arts/testasset/m1character/m1character.shader\"}}," +
            "\"GFMod/m/Pulse\":{\"mod\":\"assets/p/arms.bundle\"},\"GFMod/m/Other\":{\"mod\":\"assets/p/fx.bundle\"}}}");
        var sp = HeroModelSpec.Read(srcDoc.RootElement, "/m");
        var game = sp.SourceOf(HeroModelSpec.DefaultShader);
        var mod = sp.SourceOf("GFMod/m/Pulse");
        var legacyMod = sp.SourceOf("GFMod/x/Unlisted");
        var legacyGame = sp.SourceOf("Lightweight Render Pipeline/M1/TempCharacter");
        var names = new List<string>(sp.ModShaderNames()); names.Sort(StringComparer.Ordinal);
        Check("从零英雄：shader 来源表（游戏的按包名 + 资源路径取，mod 自带的原样用）",
              !game.IsMod && game.GameBundle == "data468" && game.GameAsset.EndsWith("m1character.shader") &&
              mod.IsMod && mod.ModFile == "assets/p/arms.bundle" &&
              legacyMod.IsMod && !legacyGame.IsMod && legacyGame.GameBundle == null &&
              string.Join(",", names) == "GFMod/m/Other,GFMod/m/Pulse" &&
              string.Join(",", sp.ShaderBundlesFor("assets/p/ARMS.bundle")) == "assets/p/fx.bundle" &&
              HeroModelSpec.ShaderFor(sp.BundleOf("assets/p/arms.bundle"), "g (Instance)") == "GFMod/m/Pulse");
    }
    {
        var rules = MaterialRules.Default;
        using var owDoc = System.Text.Json.JsonDocument.Parse(
            "{\"bundles\":[{\"file\":\"a.bundle\",\"prefabs\":{\"hand\":\"h\"}}," +
            "{\"file\":\"b.bundle\",\"prefabs\":{\"hand\":\"h2\",\"teammate\":\"t\"},\"outline_width\":0}," +
            "{\"file\":\"c.bundle\",\"prefabs\":{\"teammate\":\"t\"},\"outline_width\":0.012}," +
            "{\"file\":\"d.bundle\",\"prefabs\":{\"hand\":\"h\",\"teammate\":\"t\",\"show\":\"s\"},\"outline_width\":{\"teammate\":0.015}}]}");
        var ow = HeroModelSpec.Read(owDoc.RootElement, "/m");
        MaterialDecl D(string f) => ow.BundleOf(f).Decl;
        Check("材质声明：描边（技能手缺省原版第一人称 0.004，一个数对全部角色、{角色: 数} 按角色，0 = 关，第三人称不写不动）",
              D("a.bundle").OutlineFor("hand", rules) == 0.004f && D("a.bundle").OutlineFor("teammate", rules) == null &&
              D("b.bundle").OutlineFor("hand", rules) == 0f && D("b.bundle").OutlineFor("teammate", rules) == 0f &&
              D("c.bundle").OutlineFor("show_home", rules) == 0.012f &&
              D("d.bundle").OutlineFor("hand", rules) == 0.004f && D("d.bundle").OutlineFor("teammate", rules) == 0.015f &&
              D("d.bundle").OutlineFor("show", rules) == null && MaterialDecl.Empty.OutlineFor("hand", rules) == 0.004f);
        Check("材质声明：按角色克隆（同一个包里别的角色取值不同才克隆，共享材质不改）",
              !D("a.bundle").NeedsClone("hand", new[] { "hand" }, rules) &&
              !D("b.bundle").NeedsClone("hand", new[] { "hand", "teammate" }, rules) &&              // 两个角色都是 0：改共享的
              D("d.bundle").NeedsClone("hand", new[] { "hand", "teammate", "show" }, rules) &&
              D("d.bundle").NeedsClone("teammate", new[] { "hand", "teammate", "show" }, rules) &&
              MaterialDecl.Empty.NeedsClone("hand", new[] { "hand", "teammate" }, rules));            // 手臂与身体同包：手的 0.004 用克隆
        using var mpDoc = System.Text.Json.JsonDocument.Parse(
            "{\"material_props\":{\"*\":{\"_EnableShield\":0,\"_Glossiness\":0.5,\"keywords\":{\"_EMISSION\":false}}," +
            "\"skin\":{\"_Glossiness\":0.3,\"_Color\":[1,0.5,0.5,1],\"keywords\":{\"_EMISSION\":true},\"render\":\"cutout\"}}," +
            "\"effect_textures\":\"keep\",\"normalize\":{\"shield_off\":false}}");
        var mp = MaterialDecl.Read(mpDoc.RootElement);
        var skin = mp.PropsFor("skin (Instance)");
        var other = mp.PropsFor("cloth");
        Check("材质声明：覆盖合并（\"*\" 先、材质名后，同键以材质名为准；克隆 / 实例后缀不影响匹配）",
              skin.Floats["_Glossiness"] == 0.3f && skin.Floats["_EnableShield"] == 0f && skin.Keywords["_EMISSION"] && skin.Render == "cutout" &&
              skin.Vectors["_Color"][1] == 0.5f && other.Floats["_Glossiness"] == 0.5f && !other.Keywords["_EMISSION"] && other.Render == null &&
              mp.PropsFor("skin (GFMod hand)").Render == "cutout" && MaterialDecl.Empty.PropsFor("x") == null &&
              !mp.UseGameEffectTextures(rules) && !mp.ShieldOffFor(rules) &&
              MaterialDecl.Empty.UseGameEffectTextures(rules) && MaterialDecl.Empty.ShieldOffFor(rules));
        var toMain = rules.Moves.FindAll(x => x.To == "_MainTex").ConvertAll(x => x.From);
        Check("材质规则：同义属性 -> _MainTex / _Color；目标已有值不覆盖",
              toMain.Contains("_BaseMap") && toMain.Contains("_BaseColorMap") && toMain.Contains("_Albedo") &&
              rules.Moves.Exists(x => x.From == "_BaseColor" && x.To == "_Color" && !x.Texture) &&
              MaterialRules.ShouldMove(true, false, false, false) && MaterialRules.ShouldMove(true, true, true, false) &&
              !MaterialRules.ShouldMove(true, true, false, false) && !MaterialRules.ShouldMove(true, false, false, true) &&
              !MaterialRules.ShouldMove(false, false, false, false));
        const string ch = "Lightweight Render Pipeline/M1/Character", scene = "Lightweight Render Pipeline/M1/Scene";
        Check("材质规则：接了贴图的槽开关键字（只开目标 shader 编进去了的；角色 shader 的金属光泽 / 遮蔽 / 自发光槽不按槽开，归打包贴图规则）",
              rules.KeywordsForSlots(new[] { "_EmissionMap", "_MetallicGlossMap", "_OcclusionMap", "_BumpMap" }, ch).Count == 0 &&
              string.Join(",", rules.KeywordsForSlots(new[] { "_EmissionMap", "_MetallicGlossMap", "_OcclusionMap" }, scene)) == "_EMISSION,_METALLICSPECGLOSSMAP,_OCCLUSIONMAP" &&
              rules.KeywordsForSlots(new[] { "_BumpMap" }, "Lightweight Render Pipeline/M1/TempCharacter").Contains("_NORMALMAP") &&
              rules.KeywordsForSlots(new[] { "_BumpMap" }, "Some/Unknown").Contains("_NORMALMAP"));
        var pkOnly = MaterialRules.PlanPacked(true, false, true);
        var mgOnly = MaterialRules.PlanPacked(false, true, false);
        var none = MaterialRules.PlanPacked(false, false, true);
        Check("材质规则：角色 shader 的打包贴图（_OcclusionMap：R 金属 G 遮蔽 B 自发光遮罩 A 光滑；只有 _MetallicGlossMap 时接过去、遮蔽强度 0；没有时关掉会整体自发光的 _EMISSION、金属 / 光滑走预设）",
              rules.IsPacked(ch) && !rules.IsPacked(scene) && rules.PackedSlot == "_OcclusionMap" &&
              string.Join(",", rules.PackedKeywords) == "_METALLICSPECGLOSSMAP,_OCCLUSIONMAP" &&
              pkOnly.KeywordsOn && !pkOnly.MirrorToPacked && !pkOnly.EmissionOff && !pkOnly.UseFloats &&
              mgOnly.MirrorToPacked && mgOnly.ZeroOcclusion && mgOnly.KeywordsOn && !mgOnly.UseFloats &&
              !none.KeywordsOn && none.EmissionOff && none.UseFloats && MaterialRules.PlanPacked(false, true, true).EmissionOff);
        Check("材质预设：写了的 > 按材质名猜 > default（default 取原版身体打包贴图的统计：非金属、光滑 0.5）",
              rules.ProfileFor("pugilist_body", null).Name == "skin" && rules.ProfileFor("Armor_Plate (Instance)", "auto").Name == "metal" &&
              rules.ProfileFor("cape", null).Values["_Glossiness"] == 0.3f && rules.ProfileFor("xyz", null).Name == "default" &&
              rules.ProfileFor("xyz", null).Values["_Metallic"] == 0f && rules.ProfileFor("xyz", null).Values["_Glossiness"] == 0.5f &&
              rules.ProfileFor("body", "glossy").Name == "glossy" && rules.DefaultPbr && rules.DefaultLighting == "vanilla" &&
              rules.LightingVanillaFloats["_MainLightIntensity"] == 0.83f && rules.LightingVanillaKeywords.Contains("_RECEIVE_SHADOWS_OFF"));
        using var nzDoc = System.Text.Json.JsonDocument.Parse(
            "{\"normalize\":{\"pbr_defaults\":false,\"lighting\":\"vanilla\"},\"material_props\":{\"skin\":{\"_Glossiness\":0.2,\"profile\":\"cloth\"}}}");
        var nz = MaterialDecl.Read(nzDoc.RootElement);
        const string temp = "Lightweight Render Pipeline/M1/TempCharacter";
        Func<string, bool> packedTex = slot => slot == "_OcclusionMap" || slot == "_MetallicGlossMap";
        Func<string, bool> noTex = _ => false;
        var snapTemp = rules.SnapVariant(temp, new[] { "_METALLICSPECGLOSSMAP", "_OCCLUSIONMAP" }, packedTex, null);
        var snapNormal = rules.SnapVariant(temp, new[] { "_NORMALMAP" }, noTex, null);
        var snapChOk = rules.SnapVariant(ch, new[] { "_METALLICSPECGLOSSMAP", "_OCCLUSIONMAP", "_RECEIVE_SHADOWS_OFF" }, packedTex, null);
        var snapChEm = rules.SnapVariant(ch, new[] { "_EMISSION", "_RECEIVE_SHADOWS_OFF" }, noTex, null);
        var snapDecl = rules.SnapVariant(ch, new[] { "_EMISSION", "_RECEIVE_SHADOWS_OFF" }, noTex, new Dictionary<string, bool> { ["_EMISSION"] = true, ["_RECEIVE_SHADOWS_OFF"] = true });
        var snapCut = rules.SnapVariant(scene, new[] { "_ALPHATEST_ON", "_METALLICSPECGLOSSMAP" }, packedTex, null);
        Check("关键字补齐到编进去的组合：TempCharacter 的打包贴图补 _EMISSION（_EmissionColor 写黑），没有打包贴图的法线关掉；Character 没有 _EMISSION + 不接收阴影的组合，去掉得最少的（同数按表序）；作者声明的不改；Scene 的裁剪保留",
              string.Join(",", snapTemp.Value.Add) == "_EMISSION" && snapTemp.Value.Remove.Count == 0 &&
              snapNormal.Value.Add.Count == 0 && string.Join(",", snapNormal.Value.Remove) == "_NORMALMAP" &&
              snapChOk == null && snapChEm.Value.Add.Count == 0 && string.Join(",", snapChEm.Value.Remove) == "_RECEIVE_SHADOWS_OFF" &&
              snapDecl.Value.Add.Count == 0 && snapDecl.Value.Remove.Count == 0 &&
              string.Join(",", snapCut.Value.Add) == "_EMISSION,_OCCLUSIONMAP" &&
              rules.VariantOnAdd["_EMISSION"].Vectors["_EmissionColor"][0] == 0f && rules.VariantOnAdd["_RECEIVE_SHADOWS_OFF"].Floats["_ReceiveShadows"] == 0f &&
              rules.SnapVariant("Some/Unknown", new[] { "_NORMALMAP" }, noTex, null) == null);
        var snPos = new List<(float, float, float)> { (0, 0, 0), (0, 0, 0), (1, 0, 0) };
        var snNrm = new List<(float, float, float)> { (1, 0, 0), (0, 1, 0), (0, 0, 1) };
        var snSmooth = ShadingNormals.Smooth(snPos, snNrm);
        var unityTangents = new List<(float, float, float)> { (0, 1, 0), (1, 0, 0), (1, 0, 0) };      // 与法线垂直
        using var snDoc = System.Text.Json.JsonDocument.Parse("{\"normalize\":{\"shading_normals\":\"keep\"}}");
        Check("着色法线：M1/Character 读切线、TempCharacter 读顶点色（规则 shading_normal）；没有或与法线垂直（Unity 切线）就写平滑法线，原版那样的（余弦 ≈ 0.8）保留；normalize.shading_normals=keep 不动",
              rules.ShadingChannels[ch] == "tangent" && rules.ShadingChannels["Lightweight Render Pipeline/M1/TempCharacter"] == "color" && !rules.ShadingChannels.ContainsKey(scene) &&
              ShadingNormals.MeanCos(new List<(float, float, float)>(), snNrm) == null && ShadingNormals.NeedsWrite(null, rules.ShadingKeepCos) &&
              Math.Abs(ShadingNormals.MeanCos(unityTangents, snNrm).Value) < 1e-6 && ShadingNormals.NeedsWrite(0f, rules.ShadingKeepCos) &&
              !ShadingNormals.NeedsWrite(0.805f, rules.ShadingKeepCos) &&
              Math.Abs(snSmooth[0].X - 0.7071f) < 1e-3 && Math.Abs(snSmooth[1].Y - 0.7071f) < 1e-3 && snSmooth[2] == (0f, 0f, 1f) &&
              ShadingNormals.FromColor(0.5f, 1f, 0f) == (0f, 1f, -1f) &&
              MaterialDecl.Empty.ShadingNormalsAuto(rules) && !MaterialDecl.Read(snDoc.RootElement).ShadingNormalsAuto(rules));
        using var lpDoc = System.Text.Json.JsonDocument.Parse("{\"normalize\":{\"light_probes\":\"keep\"}}");
        Check("渲染器关光照探针：缺省 off（同原版），地图不动，normalize.light_probes=keep 不动",
              MaterialDecl.Empty.LightProbesOff(rules, "hero:540") && MaterialDecl.Empty.LightProbesOff(rules, "weapon:1903") &&
              !MaterialDecl.Empty.LightProbesOff(rules, "map:9001") && !MaterialDecl.Read(lpDoc.RootElement).LightProbesOff(rules, "hero:540"));
        Check("材质声明：normalize.pbr_defaults / lighting（缺省只对英雄取原版档位）、material_props 的 profile；作者写了的属性缺省规范化不碰",
              !nz.PbrDefaultsFor(rules) && nz.VanillaLighting(rules, "monster:1") && nz.ShieldOffFor(rules) && nz.PropsFor("skin").Profile == "cloth" &&
              nz.Declares("skin (Instance)", "_Glossiness") && !nz.Declares("skin", "_Metallic") && !nz.Declares("cloth", "_Glossiness") &&
              MaterialDecl.Empty.PbrDefaultsFor(rules) && MaterialDecl.Empty.VanillaLighting(rules, "hero:540") &&
              !MaterialDecl.Empty.VanillaLighting(rules, "weapon:1903") && !MaterialDecl.Empty.VanillaLighting(rules, "map:9001"));
        var cube = new List<(float, float, float)> { (0, 0, 0), (1, 0, 0), (0, 1, 0) };
        var up = new List<(float, float, float)> { (0, 0, 1), (0, 0, 1), (0, 0, 1) };
        var md = MeshDiag.Stats(cube, up, new List<int> { 0, 1, 2 });
        var mdFlip = MeshDiag.Stats(cube, up, new List<int> { 0, 2, 1 });
        var mdZero = MeshDiag.Stats(cube, new List<(float, float, float)> { (0, 0, 0), (0, 0, 0), (0, 0, 1) }, new List<int> { 0, 1, 2 });
        Check("网格诊断：法线长度为 0 的比例、绕序与法线是否同向",
              md.Normals == 3 && md.ZeroFrac == 0 && md.WindingFrac == 1f && mdFlip.WindingFrac == 0f && Math.Abs(mdZero.ZeroFrac - 2 / 3f) < 1e-6 && mdZero.MinLen == 0);
        Check("材质规则：渲染模式（关键字 > _Surface / _AlphaClip > 渲染队列）与落到目标 shader（角色 shader 没有 alpha test：裁剪退成写深度的半透明并警告）",
              rules.Detect(new[] { "_ALPHATEST_ON" }, 2000, null, null) == MaterialRules.Mode.Cutout &&
              rules.Detect(new[] { "_ALPHAPREMULTIPLY_ON" }, 2000, null, null) == MaterialRules.Mode.Transparent &&
              rules.Detect(null, -1, 1f, null) == MaterialRules.Mode.Transparent &&
              rules.Detect(null, -1, 0f, 1f) == MaterialRules.Mode.Cutout &&
              rules.Detect(null, 2450, null, null) == MaterialRules.Mode.Cutout && rules.Detect(null, 3000, null, null) == MaterialRules.Mode.Transparent &&
              rules.Detect(null, 2000, 0f, 0f) == MaterialRules.Mode.Opaque && rules.Detect(null, -1, null, null) == MaterialRules.Mode.Unknown &&
              rules.Plan(MaterialRules.Mode.Cutout, ch) is ("transparent_cutout", { } w) && w.Contains("alpha test") &&
              rules.Plan(MaterialRules.Mode.Cutout, scene) == ("alphatest", null) &&
              rules.Plan(MaterialRules.Mode.Transparent, ch) == ("transparent", null) &&
              rules.Plan(MaterialRules.Mode.Unknown, ch) == (null, null) &&
              rules.Modes["transparent"].Queue == 3000 && rules.Modes["transparent"].Floats["_ZWrite"] == 0f &&
              rules.Modes["transparent_cutout"].Floats["_ZWrite"] == 1f && rules.Modes["alphatest"].Keyword == "_ALPHATEST_ON" &&
              rules.LooksCutout("Hair_01") && rules.LooksCutout("eyelash") && !rules.LooksCutout("body"));
        Check("材质规则：效果贴图取游戏原版那张、名字后缀",
              rules.EffectTextures["_FresnelAniTex"] == "Res/Effects/Res/materials_change/NoiseCaustic03" &&
              MaterialRules.BaseName("skin (Instance) (Instance)") == "skin" && MaterialRules.BaseName("skin (GFMod hand)") == "skin");
        using var bmDoc = System.Text.Json.JsonDocument.Parse(
            "{\"file\":\"g.bundle\",\"prefabs\":{\"1002\":\"p\",\"1002_TPP\":\"q\"},\"shader\":\"Lightweight Render Pipeline/M1/TempCharacter\"," +
            "\"materials\":{\"glow\":\"Lightweight Render Pipeline/M1/Character\"},\"shaders\":{\"Lightweight Render Pipeline/M1/TempCharacter\":" +
            "{\"game\":{\"bundle\":\"data468\",\"asset\":\"a.shader\"}}},\"outline_width\":{\"1002\":0.004}}");
        var bm = BundleMaterials.Read(bmDoc.RootElement);
        Check("武器 / 怪物资源包的材质：目标 shader（materials 按材质名 > 包的 > 没写时 null = 坏了才换成模板的）、shaders 表、按模板预制体名的描边",
              bm.TargetFor("glow (Instance)") == "Lightweight Render Pipeline/M1/Character" &&
              bm.TargetFor("body") == "Lightweight Render Pipeline/M1/TempCharacter" &&
              BundleMaterials.Empty.TargetFor("body") == null &&
              bm.SourceOf("Lightweight Render Pipeline/M1/TempCharacter").GameBundle == "data468" && bm.SourceOf("x") == null &&
              bm.Decl.OutlineFor("1002", rules) == 0.004f && bm.Decl.OutlineFor("1002_TPP", rules) == null &&
              bm.Decl.NeedsClone("1002", new[] { "1002", "1002_TPP" }, rules));
        var dif = MaterialDiag.Diff(new Dictionary<string, string> { ["_Color"] = "1/1/1/1", ["_Glossiness"] = "0.5", ["keywords"] = "" },
                                    new Dictionary<string, string> { ["_Color"] = "1/1/1/1", ["_Glossiness"] = "0", ["_OcclusionMap"] = "occ:1024x1024" });
        var uv = MaterialDiag.UvStats(new List<(float, float)> { (0.25f, 0.5f), (0.25f, 0.5f), (0.75f, 0.5f), (1.5f, -0.2f) });
        Check("运行时材质诊断：只列不同的属性（任一边没有也算）、UV 范围 / 不同值个数 / 出界比例、贴图寻址、前向 pass 读的属性、规则带 shader 属性表",
              dif.Count == 3 && dif[0] == ("_Glossiness", "0.5", "0") && dif[1] == ("_OcclusionMap", "(none)", "occ:1024x1024") && dif[2].Key == "keywords" &&
              uv.Distinct == 3 && uv.MinU == 0.25f && uv.MaxU == 1.5f && uv.MinV == -0.2f && Math.Abs(uv.Outside - 0.25f) < 1e-6 &&
              MaterialDiag.Wrap(1.25f, false) == 0.25f && MaterialDiag.Wrap(-0.25f, false) == 0.75f && MaterialDiag.Wrap(1.25f, true) == 1f &&
              MaterialDiag.LitProperties.Contains("_Glossiness") && !MaterialDiag.LitProperties.Contains("_OutlineWidth") &&
              rules.Shaders[ch].Properties.Count == 85 && rules.Shaders[ch].Properties["_MainTex"] == "Texture" && rules.Shaders[ch].Properties["_Color"] == "Color");
        var fs = new MaterialFixState();
        var retry0 = fs.ShouldRetry(0);
        fs.Record(2, 10.0);
        var r1 = fs.ShouldRetry(10.5);
        var r2 = fs.ShouldRetry(11.0);
        fs.Record(0, 11.0);
        Check("材质处理状态：缺 shader 标待修，隔 1 秒后取用时重试，取到后不再重试",
              !retry0 && !r1 && r2 && !fs.Pending && !fs.ShouldRetry(100) && fs.Attempts == 2);
    }
    {
        var mods = new HashSet<string> { "GFMod/m/Pulse" };
        Check("MaterialCtrl 白名单：原版判断不变、注册的 mod shader 按角色 shader 收",
              CharacterMaterials.Classify("Lightweight Render Pipeline/M1/Character", null) == CharacterMaterials.Kind.Character &&
              CharacterMaterials.Classify("Lightweight Render Pipeline/M1/TempCharacter", mods) == CharacterMaterials.Kind.Character &&
              CharacterMaterials.Classify("Lightweight Render Pipeline/M1/Scene", mods) == CharacterMaterials.Kind.Scene &&
              CharacterMaterials.Classify("Lightweight Render Pipeline/M1/CharacterOverlayContour", mods) == CharacterMaterials.Kind.Contour &&
              CharacterMaterials.Classify("Shader Graphs/M1FresnelShield", mods) == CharacterMaterials.Kind.Show &&
              CharacterMaterials.Classify("lightweight render pipeline/m1/character", mods) == CharacterMaterials.Kind.None &&   // 精确相等
              CharacterMaterials.Classify("GFMod/m/Pulse", null) == CharacterMaterials.Kind.None &&
              CharacterMaterials.Classify("GFMod/m/Pulse", mods) == CharacterMaterials.Kind.Character &&
              CharacterMaterials.Classify("GFMod/m/Other", mods) == CharacterMaterials.Kind.None &&
              CharacterMaterials.AddedByPatch("GFMod/m/Pulse", mods) && !CharacterMaterials.AddedByPatch("Lightweight Render Pipeline/M1/Character", mods));
        Check("MaterialCtrl 白名单：渲染队列照 Awake（溶解开 <3000 -> 2005，否则 <=2000 -> -1）",
              CharacterMaterials.RenderQueueFor(2000, false) == -1 && CharacterMaterials.RenderQueueFor(2450, false) == 2450 &&
              CharacterMaterials.RenderQueueFor(2000, true) == 2005 && CharacterMaterials.RenderQueueFor(3000, true) == 3000 &&
              CharacterMaterials.RenderQueueFor(-1, false) == -1);
    }
    Check("从零英雄：资源路径约定", HeroModelSpec.PathOf(10540, "hand") == "Res/Characters/Hero/10540/10540" &&
          HeroModelSpec.PathOf(10540, "show_home") == "Res/Characters/Hero/10540/10540_Show_Home" &&
          HeroModelSpec.RoleOf("Res/Characters/Hero/10540/10540_Selecthome", 10540) == "selecthome" &&
          HeroModelSpec.RoleOf("Assets/Res/Characters/Hero/10540/10540_teammate.prefab", 10540) == "teammate" &&
          HeroModelSpec.RoleOf("Res/Characters/Hero/10540/10540", 10540) == "hand" &&
          HeroModelSpec.RoleOf("Res/Characters/Hero/10540/10540_Ragdoll", 10540) == null &&
          HeroModelSpec.RoleOf("Res/Characters/Hero/1054/1054", 10540) == null && HeroModelSpec.RoleOf(null, 10540) == null);
    foreach (var (json, want) in new (string, string)[]
             {
                 (S(540, career: 118), "Career 118"),
                 (S(540, shape: 2101), "模型号 2101"),
                 (S(540, slots: "{\"Career\":9090,\"Throw\":9084}"), "技能位"),
                 (S(540, slots: "{\"Career\":9090,\"Throw\":1410,\"\":1310}"), "Throw 的 1410"),
                 (S(540, cs: "[1302]"), "career_skills"),
                 (S(540, attr: "{\"MoveSpeed\":0}"), "MoveSpeed"),
                 (S(540, mdl: ""), "没有 model"),
                 (S(540, mdl: ",\"model\":{\"bundles\":[{\"file\":\"a.bundle\",\"prefabs\":{\"hand\":\"h\"}}]}"), "teammate"),
                 (S(540, mdl: model.Replace("\"default\":\"Hidden\"", "\"default\":\"Nope\"")), "缺省状态"),
             })
    {
        root = NewRoot(); HeroMod(root, "a", "a", json, scratchSkills);
        var bad = ModScanner.Scan(root);
        Check($"从零英雄：非法声明（{want}）-> 整套不启用", !bad.Ok && bad.Error.Contains(want), bad.Error);
    }

    root = NewRoot(); HeroMod(root, "a", "a", S(540), scratchSkills);
    var fp0 = ModScanner.Scan(root).Fingerprint;
    Directory.CreateDirectory(Path.Combine(root, "a", "assets/p/body"));
    File.WriteAllText(Path.Combine(root, "a", "assets/p/body/ybot.bundle"), "y");
    var fp1 = ModScanner.Scan(root).Fingerprint;
    File.WriteAllText(Path.Combine(root, "a", "assets/p/arms.bundle"), "a");
    var fp2 = ModScanner.Scan(root).Fingerprint;
    Check("从零英雄：可选资源包不进指纹（有没有都能联机），必需的包进指纹", fp0 == fp1 && fp1 != fp2 && fp0 != "");

    // 觉醒与等级被动
    string Awk(int sid, int hero = 540, int max = 3, int tree = 1, string mods = "[]") =>
        $"{{\"sid\":{sid},\"hero\":{hero},\"name\":{{\"SimpleCN\":\"远拳\"}},\"desc\":{{\"SimpleCN\":[{string.Join(",", Enumerable.Repeat("\"d\"", max))}]}},\"icon\":null," +
        $"\"max_level\":{max},\"weight\":10,\"tree\":{tree},\"mods\":{mods}}}";
    const string distMod = "[{\"target\":\"skill\",\"id\":9090,\"param\":\"Dash.distance\",\"add\":[0,0,0],\"mul\":[1.1,1.2,1.3],\"type\":\"float\",\"min\":0.5,\"max\":30}]";
    const string grades = ",\"grades\":[{\"sid\":18521,\"level\":1,\"name\":{\"SimpleCN\":\"体魄\"},\"desc\":{\"SimpleCN\":[\"生命 +800\"]},\"mods\":[]}]";
    void AwkMod(string root, string awakens, string heroExtra = "")
    {
        var d = Path.Combine(root, "a");
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"h\"]}");
        File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"heroes\":[{S(540, mdl: model + heroExtra)}],\"skills\":[{scratchSkills}],\"awakens\":[{awakens}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "h.pyc"), "x");
    }
    root = NewRoot(); AwkMod(root, Awk(18501, mods: distMod) + "," + Awk(18502, max: 1, tree: 2), grades);
    var aw = ModScanner.Scan(root);
    var awr = aw.Ok ? aw.Mods[0].Awakens : null;
    Check("觉醒：解析 sid / hero / 等级 / 树 / 每级说明 / 修正；英雄的等级被动", awr != null && awr.Count == 2 && awr[0].Sid == 18501 && awr[0].Hero == 540 &&
          awr[0].MaxLevel == 3 && awr[0].Desc["SimpleCN"].Count == 3 && awr[0].Mods[0].Skill == 9090 && awr[0].Mods[0].Mul[2] == 1.3 && awr[1].Tree == 2 &&
          aw.Mods[0].Heroes[0].Grades.Count == 1 && aw.Mods[0].Heroes[0].Grades[0].GradeLevel == 1 && aw.Mods[0].Heroes[0].Grades[0].Hero == 540, aw.Error);
    foreach (var (json, want) in new (string, string)[]
             {
                 (Awk(9111), "SID 不在"),
                 (Awk(18501, max: 2), "只能是 1 或 3"),
                 (Awk(18501, tree: 4), "tree"),
                 (Awk(18501, hero: 541), "不是 mod 英雄"),
                 (Awk(9090 + 0), "SID 不在"),
                 (Awk(18501, mods: distMod.Replace("9090", "9999")), "不是 @skill"),
                 (Awk(18501) + "," + Awk(18501), "冲突"),
             })
    {
        root = NewRoot(); AwkMod(root, json);
        var bad = ModScanner.Scan(root);
        Check($"觉醒：非法声明（{want}）-> 整套不启用", !bad.Ok && bad.Error.Contains(want), bad.Error);
    }

    root = NewRoot(); HeroMod(root, "a", "a", S(540)); HeroMod(root, "b", "b", S(541, career: 540), scratchSkills);
    var dupCareer = ModScanner.Scan(root);
    Check("从零英雄：跨 mod Career 重复", !dupCareer.Ok && dupCareer.Error.Contains("Career 540"), dupCareer.Error);
}

// ---- 觉醒（@awaken）的参数修正：与 _skillspec.mod_totals / mod_value 同一套规则（sdk/tests/test_awaken.py 用同样的数核对）----
{
    AwakenRow A(int sid, params AwakenMod[] mods) { var r = new AwakenRow { Sid = sid, Hero = 540, MaxLevel = 3 }; r.Mods.AddRange(mods); return r; }
    AwakenMod M(string param, double[] add, double[] mul, bool isInt = false, double lo = 0.5, double hi = 30) =>
        new AwakenMod { Target = "skill", Skill = 9081, Param = param, Add = add, Mul = mul, Int = isInt, Min = lo, Max = hi };
    var rows = new[]
    {
        A(9500, M("Dash.distance", new[] { 0.0, 0, 0 }, new[] { 1.15, 1.3, 1.5 })),
        A(9501, M("Dash.distance", new[] { 1.0, 2, 3 }, new[] { 1.0, 1, 1 }), M("Shot.pellets", new[] { 2.0, 4, 6 }, new[] { 1.0, 1, 1 }, true, 1, 30)),
    };
    var levels = new Dictionary<int, int> { [9500] = 2, [9501] = 1 };
    var t = AwakenMath.Totals(rows, s => levels.TryGetValue(s, out var l) ? l : 0);
    Check("觉醒修正：同一参数 mul 连乘、add 相加；值 = 基础 × mul + add（12 × 1.3 + 1 = 16.6）", Math.Abs(AwakenMath.Value(12, t[(9081, "Dash.distance")]) - 16.6) < 1e-9);
    Check("觉醒修正：夹到范围（25 × 1.3 + 1 = 33.5 -> 30）", AwakenMath.Value(25, t[(9081, "Dash.distance")]) == 30);
    Check("觉醒修正：整数参数四舍六入五成双（12 + 2 = 14；0.5 -> 0 由范围夹到 1）", AwakenMath.Value(12, t[(9081, "Shot.pellets")]) == 14);
    levels[9500] = 0; levels[9501] = 5;
    var t2 = AwakenMath.Totals(rows, s => levels.TryGetValue(s, out var l) ? l : 0);
    Check("觉醒修正：等级 0 不算；等级超过表长取最后一级", !t2.ContainsKey((9081, "Dash.distance")) || Math.Abs(AwakenMath.Value(12, t2[(9081, "Dash.distance")]) - 15) < 1e-9);
    Check("觉醒修正：没有修正时原值", AwakenMath.Value(7.5, null) == 7.5);
    var g = A(9502, M("Dash.distance", new[] { 0.5 }, new[] { 1.0 }));
    var t3 = AwakenMath.Totals(new[] { (rows[0], 1), (g, 1) });
    Check("觉醒修正：觉醒与等级被动一起算（12 × 1.15 + 0.5 = 14.3）", Math.Abs(AwakenMath.Value(12, t3[(9081, "Dash.distance")]) - 14.3) < 1e-9);

    // 布尔节点参数按 0 / 1 修正（_skillspec.mod_param_spec 给 bool 参数 (0, 1) 的范围，mod_value >= 0.5 为真）：满级"贯穿"= Dash.stop_on_hit 加 -1
    var node = new SkillNodeRow { SkillSid = 9081, Name = "Dash" };
    node.Flag["stop_on_hit"] = true;
    var pierce = A(9503, new AwakenMod { Target = "skill", Skill = 9081, Param = "Dash.stop_on_hit", Add = new[] { 0.0, 0, -1 }, Mul = new[] { 1.0, 1, 1 }, Min = 0, Max = 1 });
    var saved = AwakenMods.Current;
    try
    {
        var flags = new List<bool>();
        foreach (var lvl in new[] { 0, 1, 2, 3 })
        {
            AwakenMods.Current = AwakenMath.Totals(new[] { (pierce, lvl) });
            flags.Add(SkillMath.FlagMine(node, "stop_on_hit"));
        }

        Check("觉醒修正：布尔参数 0 / 1（3 级 add -1 关掉 stop_on_hit；别人的技能、没写的参数不受影响）",
            string.Join(",", flags) == "True,True,True,False" && SkillMath.Flag(node, "stop_on_hit") && !SkillMath.FlagMine(node, "pitch"), string.Join(",", flags));
    }
    finally
    {
        AwakenMods.Current = saved;
    }

    // 从零英雄每级的行号（herogradepfdata 占位键 / sublimedata 英雄专属升华那一格）：个位 = 等级（界面按键 % 10 定格子）、各英雄各级不重、
    // 高于原版 sublimedata 的键（6531–6805）、不落进 @awaken / @grade 的被动号段
    var ids = new HashSet<int>();
    var rowOk = true;
    foreach (var hero in new[] { 1, 99, 540, 541, 999, 9999 })
        for (var k = 1; k <= 5; k++)
        {
            var id = AwakenMath.GradeRowId(hero, k);
            rowOk &= id % 10 == k && ids.Add(id) && id > 6805 && (id < AwakenMath.SidMin || id > AwakenMath.SidMax) && id >= AwakenMath.GradeRowBase;
        }

    Check("从零英雄每级行号：个位 = 等级、不重、避开原版升华键与被动号段", rowOk && AwakenMath.GradeRowId(540, 3) == 9_005_403);
}

// ---- 背包三武器版式（BagUiModel）与武器的 inscribable 声明 ----
{
    Check("背包模式解析", BagUiPolicy.ParseMode("always") == BagUiMode.Always && BagUiPolicy.ParseMode(" OFF ") == BagUiMode.Off && BagUiPolicy.ParseMode("auto") == BagUiMode.Auto && BagUiPolicy.ParseMode(null) == BagUiMode.Auto && BagUiPolicy.ParseMode("zzz") == BagUiMode.Auto);
    var sids = new HashSet<int> { 1960 };
    Check("auto：第 3 位是可带铭刻的 mod 武器才启用", BagUiPolicy.ShouldUse(BagUiMode.Auto, 1960, sids) && !BagUiPolicy.ShouldUse(BagUiMode.Auto, 1202, sids) && !BagUiPolicy.ShouldUse(BagUiMode.Auto, 0, sids) && !BagUiPolicy.ShouldUse(BagUiMode.Auto, 1960, null));
    Check("always / off 与武器无关", BagUiPolicy.ShouldUse(BagUiMode.Always, 1202, sids) && !BagUiPolicy.ShouldUse(BagUiMode.Off, 1960, sids));

    var cards = new List<BagCardData>
    {
        new() { Pos = 3, ItemId = 9, Sid = 1960, Grade = 4, Element = 1, Att = 180, CurBullet = 3, MaxBullet = 9, Inscriptions = BagCards.RealInscriptions(new[] { 4801, 0, 4802, 0, 0, 0 }), EnhanceCount = 1 },
        new() { Pos = 1, ItemId = 7, Sid = 1002, Grade = 5 },
        new() { Pos = 2 },
    };
    var text = BagCards.Describe(cards);
    Check("铭刻槽去掉 0 占位", string.Join(",", cards[0].Inscriptions) == "4801,4802");
    Check("三张卡的内容日志（按位排序，空位写空）", text.IndexOf("位1:", StringComparison.Ordinal) < text.IndexOf("位2: 空", StringComparison.Ordinal) && text.Contains("位3: SID=1960 等级=4") && text.Contains("铭刻2条[4801,4802]") && text.Contains("强化1"), text);
    Check("第 3 位有武器 -> 没有缺失", BagCards.Missing(cards).Count == 0);
    cards[0].ItemId = 0;
    Check("第 3 位没取到 -> 报缺失（1、2 位允许空）", string.Join(",", BagCards.Missing(cards)) == "3");
    Check("没有第 3 位的条目也算缺失", BagCards.Missing(new[] { new BagCardData { Pos = 1, ItemId = 1, Sid = 1 } }).Contains(3));

    var ammoB = new BagBlock("ammo", 513f, 258f, 0f, 0f);
    var spareB = new BagBlock("spare", 486f, 175f, 0.5f, 1f);
    foreach (var (w, h) in new[] { (1280f, 720f), (1920f, 1080f), (2560f, 1440f), (3840f, 2160f), (1600f, 1200f), (3440f, 1440f), (2400f, 1080f) })
    {
        var ar = BagArrange.Compute(w, h, ammoB, spareB);
        Check($"版式 {w:0}x{h:0}：三卡等宽、互不重叠、在页内、在底部两块之上；底部两块不出屏、避开中间按钮、高不超 1/6", ar.Valid() && ar.CardX.Count == 3 && ar.Ammo.Rect.H <= h / 6f + 1e-3f, ar.Describe());
        Check($"版式 {w:0}x{h:0}：卡等比缩放不放大、从左到右依次、左右对称；换枪按钮在 1、2 之间", ar.CardScale <= 1f && ar.CardX[0] < ar.CardX[1] && ar.CardX[1] < ar.CardX[2] && Math.Abs(ar.CardX[0] + ar.CardX[2]) < 1e-3f && Math.Abs(ar.ExchangeX - (ar.CardX[0] + ar.CardX[1]) / 2f) < 1e-3f, ar.Describe());
        Check($"版式 {w:0}x{h:0}：弹药块在左下、备用武器块在右下，缩放相同且不放大", ar.Ammo.Rect.X < 0 && ar.Spare.Rect.X > 0 && ar.Ammo.Scale == ar.Spare.Scale && ar.Ammo.Scale <= 1f && ar.Ammo.Rect.Bottom >= -h / 2f && ar.Spare.Rect.Bottom >= -h / 2f, ar.Describe());
    }

    var a1080 = BagArrange.Compute(1920f, 1080f, ammoB, spareB);
    Check("1920x1080：卡保持原尺寸比例（缩放 <= 1 且接近 1），上缘在原版 y=315", a1080.CardScale > 0.9f && Math.Abs(a1080.CardTop - 315f) < 3f, a1080.Describe());
    Check("枢轴换算：弹药块左下枢轴、备用武器块上缘中点枢轴", Math.Abs(a1080.Ammo.X - a1080.Ammo.Rect.Left) < 1e-3f && Math.Abs(a1080.Ammo.Y - a1080.Ammo.Rect.Bottom) < 1e-3f && Math.Abs(a1080.Spare.X - a1080.Spare.Rect.X) < 1e-3f && Math.Abs(a1080.Spare.Y - a1080.Spare.Rect.Top) < 1e-3f);
    Check("悬浮详情在备用武器块上方、不出屏", a1080.Popup.Y > a1080.Spare.Rect.Top && Math.Abs(a1080.Popup.X) + 257f <= 960f + 1e-3f);
    var small = BagArrange.Compute(1280f, 720f, ammoB, spareB);
    Check("小分辨率下整体等比缩小而不变形（卡缩放与宽高限制一致）", small.CardScale < 1f && small.CardRect(0).W / small.CardRect(0).H - BagArrange.CardW / BagArrange.CardH < 1e-3f);

    Check("元素：位标志换算", BagPage.ElementOf(1024) == Element.Fire && BagPage.ElementOf(512) == Element.Corrosion && BagPage.ElementOf(256) == Element.Thunder && BagPage.ElementOf(2048) == Element.Normal && BagPage.ElementOf(0) == Element.Normal && BagPage.ElementName(Element.Fire, true) == "火");
    Check("铭刻种类：双子 / 专属 / 稀有 / 普通 / 蚀刻", BagPage.KindOf("DoubleIns") == InsKind.Gemini && BagPage.KindOf("Exclusive") == InsKind.Exclusive && BagPage.KindOf("rare") == InsKind.Rare && BagPage.KindOf("Normal") == InsKind.Normal && BagPage.KindOf(null) == InsKind.Normal && BagPage.KindOf("Normal", true) == InsKind.Etch);
    var st = BagPage.StatRows(145f, 100, 20000, 1000, 9, 300, true);
    Check("属性换算（与原版 CalculateNum 一致）", st[0] == ("伤害", "145") && st[1] == ("暴击倍率", "2.0x") && st[2] == ("弹匣", "9"));
    Check("属性：多弹丸写成 Att x 弹丸数；射速换算；异常概率", BagPage.StatRows(30f, 500, 15000, 2500, 5, 100, true)[0].Value == "30x5" && BagPage.StatRows(1, 100, 0, 0, 1, 100, true)[3].Value == "99" && BagPage.StatRows(1, 100, 0, 2500, 1, 0, true)[3].Value == "-" && BagPage.StatRows(1, 100, 0, 2500, 1, 0, true)[4].Value == "25%");
    Check("品质色：白 / 绿 / 蓝 / 紫 / 橙互不相同", new[] { 1, 2, 3, 4, 5 }.Select(BagPage.QualityColor).Distinct().Count() == 5);
    var data = new BagPageData { HeroKey = 0, CurrentPos = 3 };
    data.Cards.Add(new BagCardData { Pos = 1, ItemId = 7, Sid = 1002, Grade = 5, EnhanceCount = 1, Inscriptions = new() { 4801 } });
    data.Cards.Add(new BagCardData { Pos = 2 });
    data.Cards.Add(new BagCardData { Pos = 3, ItemId = 9, Sid = 1960, Grade = 4 });
    data.Ammo.Add(new AmmoEntry { Sid = 4502, Amount = 120, Max = 300 });
    data.Spare.Add(new SpareSlot { Slot = 1, Pos = 11101, Sid = 1002 });
    var d1 = data.Diag(); var s1 = data.Signature();
    Check("GFDIAG bag-data：纯 ASCII、含 SID / 等级 / 铭刻条数 / 空位", d1.All(ch => ch < 128) && d1.Contains("pos1[sid=1002 grade=5+1 ins=1") && d1.Contains("pos2[empty]") && d1.Contains("pos3[sid=1960") && d1.Contains("ammo=4502:120/300") && d1.Contains("cur=3"), d1);
    data.Cards[2].Inscriptions.Add(4802);
    Check("刷新判据：内容变了签名才变", s1 != data.Signature() && data.Signature() == data.Signature());

    var root = NewRoot();
    Mod(root, "a", "a", "", W(20001).Replace("\"desc\":{}", "\"desc\":{},\"fundamental\":true,\"inscribable\":true") + "," + W(20002));
    var scan = ModScanner.Scan(root);
    Check("读取武器的 inscribable 标记（缺省为假）", scan.Ok && scan.Mods[0].Weapons[0].Inscribable && !scan.Mods[0].Weapons[1].Inscribable, scan.Error);

    string T(int sid, string extra) => $"{{\"sid\":{sid},\"template\":1002,\"name\":{{}},\"desc\":{{}},\"fire\":{{\"0\":{{\"skill\":9861,\"trigger\":\"TRIGGER_SINGLE\"}}}}{extra}}}";
    root = NewRoot();
    Mod(root, "a", "a", "", T(1960, ",\"fundamental\":true,\"inscribable\":true") + "," + T(1961, ""));
    scan = ModScanner.Scan(root);
    Check("读取 template 武器的 fundamental 标记（缺省为假）", scan.Ok && scan.Mods[0].Weapons[0].Fundamental && scan.Mods[0].Weapons[0].Inscribable &&
          !scan.Mods[0].Weapons[1].Fundamental, scan.Error);
    root = NewRoot();
    Mod(root, "a", "a", "", T(1960, ",\"inscribable\":true"));
    scan = ModScanner.Scan(root);
    Check("template 武器带铭刻却不是基础武器 -> 不启用", !scan.Ok && scan.Error.Contains("1960") && scan.Error.Contains("fundamental"), scan.Error);
}

// ---- 工匠界面第 3 个枪位（SmithThirdModel）----
{
    var opts = new[] { (0, 1, 300, 1), (1, 1, 100, 1), (2, 1, 600, 3), (3, 1, 450, 2) };
    var b = SmithThird.Buttons(opts, true);
    Check("按钮：重铸（双子）不画、隐藏的不画、灰的画成不可点", b.Count == 2 && b[0].Option == SmithOption.Upgrade && b[0].Enabled && b[0].Cost == 300 && b[1].Option == SmithOption.Etch && !b[1].Enabled && b[1].Label == "蚀刻");
    Check("按钮标签按语言", SmithThird.Buttons(new[] { (3, 1, 10, 1) }, false)[0].Label == "Reroll" && SmithThird.Label(SmithOption.Upgrade, true) == "升级");
    Check("按钮：按选项号排序、未知选项号忽略", string.Join(",", SmithThird.Buttons(new[] { (3, 1, 1, 1), (9, 1, 1, 1), (0, 1, 1, 1) }, true).Select(x => (int)x.Option)) == "0,3");
    Check("没有选项 / 空输入", SmithThird.Buttons(null, true).Count == 0 && SmithThird.Buttons(new (int, int, int, int)[0], true).Count == 0);
    Check("面板贴右缘且不出屏", SmithThird.PanelX() + SmithThird.PanelWidth / 2f <= SmithThird.RefWidth / 2f && SmithThird.PanelX() > 0);
    Check("按钮自下而上排，不越出面板", SmithThird.ButtonY(0) < SmithThird.ButtonY(1) && SmithThird.ButtonY(2) + SmithThird.ButtonHeight / 2f <= SmithThird.PanelHeight / 2f && SmithThird.ButtonsTop(3) < SmithThird.PanelHeight / 2f);
    Check("标题", SmithThird.Title("铭刻手炮", 5, true) == "铭刻手炮  等级5" && SmithThird.Title(null, 0, false) == "Starting weapon");
    Check("日志写清各按钮", SmithThird.Describe(9, 1960, 5, new[] { "A", "B" }, b).Contains("升级:300") && SmithThird.Describe(9, 1960, 5, null, b).Contains("蚀刻:600(灰)"));
}

// ---- @skill：client.json 解析与校验、节点号、蓄力插值、按键状态机、技能栏数字、击飞抛物线 ----
{
    string Node(int index, string kind, string pars, string charge = "{}", string show = "{}") =>
        $"{{\"index\":{index},\"name\":\"N{index}\",\"kind\":\"{kind}\",\"params\":{pars},\"charge\":{charge},\"show\":{show}}}";
    string SkillMod(string root, string folder, string id, string skills, string heroes = "", string requires = "")
    {
        var d = Path.Combine(root, folder);
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), $"{{\"id\":\"{id}\",\"version\":\"1\",\"requires\":[{requires}],\"modules\":[\"s\"]}}");
        File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"skills\":[{skills}],\"heroes\":[{heroes}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "s.pyc"), "x");
        return d;
    }
    string Skill(int sid, string key, string nodes, bool hold = false, string show = "{}") =>
        $"{{\"sid\":{sid},\"key\":\"{key}\",\"name\":{{\"SimpleCN\":\"崩拳\",\"English\":\"Fist\"}},\"desc\":{{\"SimpleCN\":\"d\"}},\"icon\":\"icons/a.png\",\"cooldown\":6.0,\"hold\":{(hold ? "true" : "false")},\"charge_time\":0.8,\"forbid_rule\":0,\"show\":{show},\"nodes\":[{nodes}]}}";
    string HeroJ(int sid, string extra) => $"{{\"sid\":{sid},\"name\":{{\"SimpleCN\":\"拳师\"}},\"desc\":{{}},\"extra_skills\":[{extra}]," +
        $"\"career\":{sid},\"shape\":{sid + 10000},\"slots\":{{\"Career\":9081,\"Throw\":9081,\"\":1310}},\"base_attr\":{{\"MoveSpeed\":500}},\"defend\":1,\"career_skills\":[]," +
        "\"model\":{\"bundles\":[{\"file\":\"p/a.bundle\",\"prefabs\":{\"hand\":\"h\",\"teammate\":\"t\"}}],\"hand\":{\"states\":[]}}}";

    var wink = Node(0, "WinkPos", "{\"radius\":1.4,\"shape\":\"sphere\",\"target\":\"enemy\",\"stop_on_hit\":false,\"acceleration\":1.0,\"decrease\":2.0,\"up_speed\":0.0}",
                    "{\"distance\":[4.0,12.0],\"speed\":[22.0,32.0]}", "{\"hit\":[{\"do\":\"camera_shake\",\"amp\":[0.0,0.0,3.0],\"speed\":12.0,\"time\":0.15,\"delay\":0.0}]}");
    var timer = Node(1, "Timer", "{\"time\":0.3,\"times\":2}");
    var showStart = "{\"start\":[{\"do\":\"weapon_down\",\"time\":0.1,\"delay\":0.0}],\"end\":[{\"do\":\"weapon_up\",\"time\":0.2,\"delay\":0.5}]}";
    var root = NewRoot();
    var dir = SkillMod(root, "a", "a", Skill(9081, "Z", wink + "," + timer, true, showStart), HeroJ(540, "{\"key\":null,\"skill\":9081}"));
    var scan = ModScanner.Scan(root);
    var k = scan.Ok ? scan.Mods[0].Skills[0] : null;
    Check("@skill：解析 sid / 键 / 名字 / 冷却 / 蓄力 / 图标 / 禁止规则", k != null && k.Sid == 9081 && k.Key == "Z" && k.Name["English"] == "Fist" && k.Cooldown == 6.0 && k.Hold &&
          k.ChargeTime == 0.8 && k.Icon == "icons/a.png" && k.ForbidRule == 0 && k.ModDir == dir, scan.Error);
    Check("@skill：节点图（种类、固定参数、蓄力区间、字符串与布尔参数）", k != null && k.Nodes.Count == 2 && k.Nodes[0].Kind == "WinkPos" && k.Nodes[1].Kind == "Timer" &&
          k.Nodes[0].Num["radius"] == 1.4 && k.Nodes[0].Str["shape"] == "sphere" && !k.Nodes[0].Flag["stop_on_hit"] && k.Nodes[0].Charge["distance"] == (4.0, 12.0) &&
          k.Nodes[1].Num["time"] == 0.3 && k.Nodes[1].Num["times"] == 2);
    Check("@skill：表现时间线（步骤名、参数、三元组、延时）", k != null && k.Show["start"][0].Do == "weapon_down" && k.Show["end"][0].Delay == 0.5 &&
          k.Nodes[0].Show["hit"][0].Do == "camera_shake" && k.Nodes[0].Show["hit"][0].Vec.Length == 3 && k.Nodes[0].Show["hit"][0].Vec[2] == 3.0 && k.Nodes[0].Show["hit"][0].Num["speed"] == 12.0);
    Check("@skill：英雄额外技能没写键 -> 取 @skill 的 key", scan.Ok && scan.Mods[0].Heroes[0].ExtraSkills[0] == ("Z", 9081), scan.Error);

    root = NewRoot();
    SkillMod(root, "a", "a", Skill(9081, "Z", wink.Replace("\"index\":0", "\"index\":0"), true));
    SkillMod(root, "b", "b", "", HeroJ(541, "{\"key\":null,\"skill\":9081},{\"key\":\"X\",\"skill\":9081}"), "\"a\"");
    var cross = ModScanner.Scan(root);
    Check("@skill：别的 mod 的技能也能当额外技能（键由加载器补），同一技能可在不同键上", cross.Ok && cross.Mods[1].Heroes[0].ExtraSkills[0] == ("Z", 9081) &&
          cross.Mods[1].Heroes[0].ExtraSkills[1] == ("X", 9081), cross.Error);

    void Bad(string name, string skills, string heroes = "", string contains = null)
    {
        var r0 = NewRoot();
        SkillMod(r0, "a", "a", skills, heroes);
        var res = ModScanner.Scan(r0);
        Check("@skill 校验：" + name, !res.Ok && (contains == null || res.Error.Contains(contains)), res.Error);
    }

    Bad("SID 不在 9001-9999", Skill(9000, "Z", timer.Replace("\"index\":1", "\"index\":0")), contains: "9001");
    Bad("键不可用", Skill(9081, "F", timer.Replace("\"index\":1", "\"index\":0")), contains: "按键");
    Bad("没有节点", Skill(9081, "Z", ""), contains: "节点数");
    Bad("节点编号不是按顺序", Skill(9081, "Z", timer), contains: "编号");
    Bad("不认识的节点种类", Skill(9081, "Z", Node(0, "Laser", "{}")), contains: "种类");
    Bad("冲刺缺 distance", Skill(9081, "Z", Node(0, "WinkPos", "{\"speed\":20.0}")), contains: "distance");
    Bad("不蓄力的技能有蓄力区间", Skill(9081, "Z", wink), contains: "蓄力");
    Bad("不认识的表现步骤", Skill(9081, "Z", timer.Replace("\"index\":1", "\"index\":0"), false, "{\"start\":[{\"do\":\"explode\",\"delay\":0.0}]}"), contains: "表现步骤");
    Bad("hold 时间线只对按住的技能", Skill(9081, "Z", timer.Replace("\"index\":1", "\"index\":0"), false, "{\"hold\":[{\"do\":\"hand_anim\",\"state\":\"A\",\"delay\":0.0}]}"), contains: "hold");
    Bad("hold 时间线只能用 hand_anim / fov", Skill(9081, "Z", timer.Replace("\"index\":1", "\"index\":0"), true, "{\"hold\":[{\"do\":\"camera_shake\",\"delay\":0.0}]}"), contains: "show[hold]");
    Bad("同一 mod 内重号", Skill(9081, "Z", timer.Replace("\"index\":1", "\"index\":0")) + "," + Skill(9081, "X", timer.Replace("\"index\":1", "\"index\":0")), contains: "9081");
    Bad("英雄额外技能不是 @skill", Skill(9081, "Z", timer.Replace("\"index\":1", "\"index\":0")), HeroJ(540, "{\"key\":\"X\",\"skill\":9060}"), "9060");
    root = NewRoot();
    SkillMod(root, "a", "a", Skill(9081, "Z", timer.Replace("\"index\":1", "\"index\":0")));
    SkillMod(root, "b", "b", Skill(9081, "Z", timer.Replace("\"index\":1", "\"index\":0")));
    var clash = ModScanner.Scan(root);
    Check("@skill 跨 mod 重号", !clash.Ok && clash.Error.Contains("9081") && clash.Error.Contains("'a'") && clash.Error.Contains("'b'"), clash.Error);

    Bad("第一个节点要求命中", Skill(9081, "Z", Node(0, "DirectPos", "{\"radius\":2.0,\"when\":\"after_hit\"}")), contains: "第一个节点");
    Bad("不认识的 when", Skill(9081, "Z", Node(0, "Timer", "{\"time\":0.2}") + "," + Node(1, "Timer", "{\"time\":0.2,\"when\":\"later\"}")), contains: "when");
    Check("when=after_hit 判定", SkillMath.NeedsHit(new SkillNodeRow { Str = { ["when"] = "after_hit" } }) && !SkillMath.NeedsHit(new SkillNodeRow()) &&
          !SkillMath.NeedsHit(new SkillNodeRow { Str = { ["when"] = "after" } }));

    // 节点号与插值：与逻辑层 _skillspec.node_id / node_values 用同样的数核对（SDK 测试 test_interpolation_formula）
    Check("节点号 = 声明序号 << 8", SkillMath.NodeId(0) == 0 && SkillMath.NodeId(1) == 256 && SkillMath.NodeId(2) == 512);
    var n0 = k.Nodes[0];
    Check("蓄力插值（0.25：距离 6.0、速度 24.5；固定参数不变；比例夹到 0..1）",
          Math.Abs(SkillMath.Value(n0, "distance", 0.25) - 6.0) < 1e-9 && Math.Abs(SkillMath.Value(n0, "speed", 0.25) - 24.5) < 1e-9 &&
          SkillMath.Value(n0, "radius", 0.9) == 1.4 && SkillMath.Value(n0, "distance", 2) == 12.0 && SkillMath.Value(n0, "distance", -1) == 4.0 && SkillMath.Value(n0, "nope", 0.5, 7) == 7);
    Check("蓄力比例上报（千分比，四舍六入五成双，同 Python round）", SkillMath.ToWire(0.4567) == 457 && SkillMath.ToWire(1.5) == 1000 && SkillMath.ToWire(-1) == 0 && SkillMath.ToWire(0.0005) == 0);
    Check("蓄力比例 = 按住时长 / 蓄满时长，封顶 1", SkillMath.ChargeRatio(0.4, 0.8) == 0.5 && SkillMath.ChargeRatio(3, 0.8) == 1 && SkillMath.ChargeRatio(1, 0) == 1);
    Check("技能栏读秒", SkillMath.CooldownText(0) == "" && SkillMath.CooldownText(3.42) == "3.4" && SkillMath.CooldownText(12.1) == "13" && SkillMath.CooldownText(0.04) == "");
    Check("冷却遮罩比例", SkillMath.CooldownFraction(3, 6) == 0.5 && SkillMath.CooldownFraction(9, 6) == 1 && SkillMath.CooldownFraction(1, 0) == 0);

    // 按键状态机
    var st = new SkillKeyState();
    Check("不蓄力：按下即放；不允许时不放", SkillInputLogic.Step(st, true, false, true, false, 1, 0, out var r0) == SkillDecision.Fire && r0 == 0 &&
          SkillInputLogic.Step(st, true, false, false, false, 1, 0, out _) == SkillDecision.None);
    st = new SkillKeyState();
    var a1 = SkillInputLogic.Step(st, true, false, true, true, 0.8, 10.0, out _);
    var a2 = SkillInputLogic.Step(st, false, false, true, true, 0.8, 10.2, out _);
    var mid = st.LastRatio;
    var a3 = SkillInputLogic.Step(st, false, true, true, true, 0.8, 10.4, out var r1);
    Check("蓄力：按下开始、按住累计、松开按比例放", a1 == SkillDecision.StartCharge && a2 == SkillDecision.None && Math.Abs(mid - 0.25) < 1e-9 && a3 == SkillDecision.Fire && Math.Abs(r1 - 0.5) < 1e-9 && !st.Charging);
    st = new SkillKeyState();
    SkillInputLogic.Step(st, true, false, true, true, 0.8, 0, out _);
    SkillInputLogic.Step(st, false, true, true, true, 0.8, 5, out var r2);
    Check("蓄力：超过蓄满时长封顶 1", r2 == 1);
    st = new SkillKeyState();
    SkillInputLogic.Step(st, true, false, true, true, 0.8, 0, out _);
    var c1 = SkillInputLogic.Step(st, false, false, false, true, 0.8, 0.1, out _);
    var c2 = SkillInputLogic.Step(st, false, true, true, true, 0.8, 0.2, out _);
    Check("蓄力中不允许了（死亡 / 开界面）-> 取消，之后松开不放", c1 == SkillDecision.Cancel && c2 == SkillDecision.None && !st.Charging);
    st = new SkillKeyState();
    Check("冷却中按下蓄力技能 -> 不开始蓄力", SkillInputLogic.Step(st, true, false, false, true, 0.8, 0, out _) == SkillDecision.None && !st.Charging);

    // 击飞
    var arc = LaunchArc.Start(0, 3.0, 1.0);
    var ok = arc.Height(0) == 0 && Math.Abs(arc.Height(0.4) - 3.0) < 1e-9 && arc.Height(0.5) == 3.0 && arc.Height(1.0) == 0 && arc.Height(1.5) == 0;
    var prev = -1.0; var rising = true;
    for (var t = 0.0; t <= 0.4; t += 0.02) { var hh = arc.Height(t); rising &= hh >= prev - 1e-12; prev = hh; }
    var falling = true; prev = 99;
    for (var t = 0.55; t <= 1.0; t += 0.02) { var hh = arc.Height(t); falling &= hh <= prev + 1e-12; prev = hh; }
    Check("抛物线：0 起、0.4 处到峰、滞空、按时落地；上升单调、下落单调", ok && rising && falling && !arc.Done(0.99) && arc.Done(1.0));
    Check("抛物线：上升先快后慢（前一半走完大半高度）", arc.Height(0.2) > 0.7 * 3.0);
    var re = LaunchArc.Start(0.4, 3.0, 1.0, arc);
    Check("连续击飞：从当前高度重新起抛，峰值 max(新高度, 当前 + 新高度×0.5)", Math.Abs(re.Y0 - 3.0) < 1e-9 && Math.Abs(re.Peak - 4.5) < 1e-9 && Math.Abs(re.Height(0.4) - 3.0) < 1e-9);
    var capped = LaunchArc.Start(0, 7.0, 1.0, LaunchArc.Start(-0.4, 7.0, 1.0));
    Check("连续击飞：峰值封顶 8 米", capped.Peak == LaunchArc.MaxPeak);
    var dropArc = LaunchArc.Start(0, 4.0, 2.0);
    dropArc.Drop(0.8);
    var h0 = dropArc.DropH0;
    var tLand = Math.Sqrt(2 * h0 / LaunchArc.Gravity);
    Check("抛起中死亡：从当前高度自由落体，按重力落地", h0 > 0 && !dropArc.Done(0.8 + tLand * 0.5) && dropArc.Done(0.8 + tLand + 1e-6) && dropArc.Height(0.8 + tLand + 1) == 0);
    Check("击飞消息格式（与 _fx.message 一致）", LaunchMsg.Format(3.5, 1.0) == "gfmod:launch:3.50:1.00" &&
          LaunchMsg.TryParse("gfmod:launch:3.50:1.00", out var mh, out var mt) && mh == 3.5 && mt == 1.0);
    Check("击飞消息：拒绝坏格式与越界", !LaunchMsg.TryParse("gfmod:launch:3.5", out _, out _) && !LaunchMsg.TryParse("gfmod:launch:9:1", out _, out _) &&
          !LaunchMsg.TryParse("gfmod:launch:x:1", out _, out _) && !LaunchMsg.TryParse("Attack", out _, out _) && !LaunchMsg.TryParse(null, out _, out _) &&
          !LaunchMsg.TryParse("gfmod:launch:3:0.01", out _, out _));
    var lim = new DiagLimiter();
    Check("诊断限流", lim.Allow("a", 2) && lim.Allow("a", 2) && !lim.Allow("a", 2) && lim.Allow("b", 1));

    // 示例 mod 的产物（若已打包）：解析通过、三个技能、英雄键位
    var built = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../examples/build"));
    if (Directory.Exists(Path.Combine(built, "example_brawler")))
    {
        var tmp = NewRoot();
        CopyDir(Path.Combine(built, "example_brawler"), Path.Combine(tmp, "example_brawler"));
        var ex = ModScanner.Scan(tmp);
        var slam = ex.Ok ? ex.Mods[0].Skills.Find(k => k.Sid == 9082) : null;
        Check("示例 example_brawler：砸地按住瞄准（宽扇形 + 近身圈指示器）+ 弧线突进 + cone 冲击", slam != null && slam.Aim != null && slam.Aim.Shape == "cone" && slam.Aim.Near > 1 &&
              string.Join(",", slam.Nodes.ConvertAll(n => n.Kind)) == "JumpAttack,JumpAttack,DirectPos,Timer" && slam.Nodes[2].Str["facing"] == "dash" && slam.Nodes[2].Str["shape"] == "cone", ex.Error);
        var cannon = ex.Ok ? ex.Mods[0].Skills.Find(k => k.Sid == 9091) : null;
        var fist = ex.Ok ? ex.Mods[0].Skills.Find(k => k.Sid == 9081) : null;
        Check("示例 example_brawler：手炮是 12 发霰弹（单个 RayCast 节点），崩拳带空中倍率与动量保留", cannon != null && cannon.Nodes.Count == 1 && cannon.Nodes[0].Kind == "RayCast" &&
              Math.Abs(cannon.Nodes[0].Num["pellets"] - 12) < 1e-9 && fist != null && fist.Nodes[0].Num["carry_air"] > 0.3 && fist.Nodes[0].Num["air_distance_scale"] > 1, ex.Error);
        Check("示例 example_brawler：@skill、拳法形态与英雄按键覆盖", ex.Ok && ex.Mods[0].Skills.Count >= 4 && ex.Mods[0].ModeRows.Count == 1 &&
              ex.Mods[0].Heroes[0].Modes[0] == "fist" && ex.Mods[0].Heroes[0].Keys["E"].Skill == 9090 && ex.Mods[0].ModeRows[0].Keys["LeftShift"].Fallback == "vanilla", ex.Error);
        var ult = ex.Ok ? ex.Mods[0].Skills.Find(k => k.Sid == 9084) : null;
        Check("示例 example_brawler：砸地与毁天灭地的落点指示器只画落点区域（不画指向线）", slam != null && !slam.Aim.Line && ult != null &&
              ult.Nodes.Exists(n => n.Kind == "Timer" && n.Num.TryGetValue("mark", out var mk) && mk > 0 && !SkillMath.MarkLine(n)), ex.Error);
        Check("示例 example_brawler：砸地的浮空加成（离地高度 0 -> 1 倍、5 米及以上 1.5 倍）", slam != null && slam.Gauges.TryGetValue("slam_mult", out var sm) && sm.From == "height" &&
              GaugeMath.Curve(sm.Curve, 0) == 1.0 && GaugeMath.Curve(sm.Curve, 2.5) == 1.25 && GaugeMath.Curve(sm.Curve, 20) == 1.5, ex.Error);
        var fm = ex.Ok ? ex.Mods[0].ModeRows[0] : null;
        Check("示例 example_brawler：拳法形态内可以切枪（手炮按当前那把算），开火 / 开镜 / 装填等仍禁", fm != null && ModeLogic.VanillaAllowed("switch", fm) &&
                                                                                        !ModeLogic.VanillaAllowed("fire", fm) && !ModeLogic.VanillaAllowed("secondary", fm) && !fm.Forbid.Contains("switch_weapon"), ex.Error);
        var xh = ex.Ok ? ex.Mods[0].ModeRows[0].Crosshair : null;
        Check("示例 example_brawler：拳法形态的准星是 pips（中心点 + 下方横杠上的一排充能段）、绑手炮 9091、按充能格数分段", xh != null && xh.Style == "pips" && xh.Skill == 9091 && xh.Segments == 0, ex.Error);
        Check("示例 example_brawler：pips 的尺寸（1080 画布）——段 26x10、间距 4、横杠 256 宽、在中心下方 70，中间两段拱起 5；16:9 不缩、21:9 整体缩小",
              xh != null && xh.IsPips && xh.PipShape == "chevron" && Math.Abs(xh.P("pips.width") - 26) < 1e-9 && Math.Abs(xh.P("pips.height") - 10) < 1e-9 &&
              Math.Abs(xh.P("pips.spacing") - 4) < 1e-9 && Math.Abs(xh.P("bar.length") - 256) < 1e-9 && Math.Abs(xh.P("bar.offset") - 70) < 1e-9 && Math.Abs(xh.P("pips.arc") - 5) < 1e-9 &&
              xh.Empty == "flash" && xh.PipColor["pips.lit"] != "auto" && Math.Abs(CrosshairLayout.PipsFit(xh, 4, 1920, 1080) - 1) < 1e-9 && CrosshairLayout.PipsFit(xh, 4, 3440, 1440) < 1, ex.Error);
        var xs = xh?.While.Find(s => s.Key == "9082:aim");
        var xp = xh?.While.Find(s => s.Key == "9081:charge");
        Check("示例 example_brawler：按住砸地显示浮空加成倍率（150 = 1.5 倍、每边 5 个箭头），按住崩拳显示蓄力进度，常驻的充能条变淡",
              xs != null && xs.Look.Style == "value" && xs.Look.Value == "slam_mult" && Math.Abs(xs.Look.Scale - 100) < 1e-9 && xs.Look.Ticks == 5 &&
              CrosshairModel.Format(xs.Look.Format, 1.5 * xs.Look.Scale) == "150" && xp != null && xp.Look.Style == "progress" && xs.Look.Base == "dim" && xp.Look.Base == "dim", ex.Error);
    }
    else Console.WriteLine("skip 示例 example_brawler：没有 examples/build/example_brawler（先 gfmod build）");
}

// ---- 形态与按键覆盖：解析、校验、按下的决定、原版动作放行、消息格式 ----
{
    string Sk(int sid, string key) => $"{{\"sid\":{sid},\"key\":\"{key}\",\"name\":{{}},\"desc\":{{}},\"icon\":null,\"cooldown\":1.0,\"hold\":false,\"charge_time\":1.0,\"forbid_rule\":0,\"show\":{{}},\"nodes\":[{{\"index\":0,\"name\":\"W\",\"kind\":\"Timer\",\"params\":{{\"time\":0.2}},\"charge\":{{}},\"show\":{{}}}}]}}";
    string ModeJ(string extra = "") => "{\"id\":\"fist\",\"enter\":9090,\"exit_key\":\"F\",\"keys\":{\"Mouse1\":{\"skill\":9081,\"fallback\":\"swallow\"},\"LeftShift\":{\"skill\":9083,\"fallback\":\"vanilla\"}},\"forbid\":[\"fire\",\"aim\",\"switch_weapon\"],\"show\":{\"enter\":[{\"do\":\"weapon_down\",\"time\":0.1,\"delay\":0.0}]}" + extra + "}";
    string HeroM(string keys = "{\"E\":{\"skill\":9090,\"fallback\":\"swallow\"},\"Q\":{\"skill\":null,\"fallback\":\"swallow\"}}") =>
        $"{{\"sid\":540,\"name\":{{}},\"desc\":{{}},\"extra_skills\":[],\"modes\":[\"fist\"],\"keys\":{keys}," +
        "\"career\":540,\"shape\":10540,\"slots\":{\"Career\":9090,\"Throw\":9081,\"\":1310},\"base_attr\":{\"MoveSpeed\":500},\"defend\":1,\"career_skills\":[]," +
        "\"model\":{\"bundles\":[{\"file\":\"p/a.bundle\",\"prefabs\":{\"hand\":\"h\",\"teammate\":\"t\"}}],\"hand\":{\"states\":[]}}}";
    string Write(string root, string modes, string heroes)
    {
        var d = Path.Combine(root, "a");
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}");
        File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"skills\":[{Sk(9090, "X")},{Sk(9081, "Z")},{Sk(9083, "V")}],\"modes\":[{modes}],\"heroes\":[{heroes}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "m.pyc"), "x");
        return d;
    }

    var root = NewRoot();
    Write(root, ModeJ(), HeroM());
    var r = ModScanner.Scan(root);
    var m = r.Ok ? r.Mods[0].ModeRows[0] : null;
    Check("形态：解析 id / enter / 退出键 / 按键表 / forbid / 表现", m != null && m.Id == "fist" && m.Enter == 9090 && m.ExitKey == "F" && m.Keys["Mouse1"].Skill == 9081 &&
          m.Keys["LeftShift"].Fallback == "vanilla" && string.Join(",", m.Forbid) == "fire,aim,switch_weapon" && m.Show["enter"][0].Do == "weapon_down", r.Error);
    var h = r.Ok ? r.Mods[0].Heroes[0] : null;
    Check("英雄：形态与形态外按键覆盖（Q 只吃掉）", h != null && h.Modes[0] == "fist" && h.Keys["E"].Skill == 9090 && h.Keys["Q"].Skill == null, r.Error);
    root = NewRoot(); Write(root, ModeJ().Replace("9083", "9999"), HeroM());
    Check("形态：按键绑的不是 @skill", !ModScanner.Scan(root).Ok);
    root = NewRoot(); Write(root, ModeJ().Replace("\"enter\":9090", "\"enter\":1302"), HeroM());
    Check("形态：enter 不是 @skill", !ModScanner.Scan(root).Ok);
    root = NewRoot(); Write(root, ModeJ().Replace("\"fire\",", "\"fly\","), HeroM());
    Check("形态：forbid 不认识", !ModScanner.Scan(root).Ok);
    root = NewRoot(); Write(root, ModeJ().Replace("Mouse1", "Space"), HeroM());
    Check("形态：键不可用", !ModScanner.Scan(root).Ok);
    root = NewRoot(); Write(root, ModeJ(), HeroM().Replace("[\"fist\"]", "[\"palm\"]"));
    Check("英雄：形态没声明", !ModScanner.Scan(root).Ok);
    root = NewRoot(); Write(root, ModeJ(), HeroM("{\"E\":{\"skill\":1302,\"fallback\":\"swallow\"}}"));
    Check("英雄：按键绑的不是 @skill", !ModScanner.Scan(root).Ok);
    root = NewRoot(); Write(root, ModeJ() + "," + ModeJ(), HeroM());
    Check("形态：id 重复", !ModScanner.Scan(root).Ok);

    // ---- 缺省形态（常驻形态）与没有 enter 的形态 ----
    {
        // 没有 enter 的形态：client.json 里不带 enter 键、退出键为 null；英雄带 default_mode
        string NoEnter(string m) => m.Replace("\"enter\":9090,", "").Replace("\"exit_key\":\"F\"", "\"exit_key\":null");
        string Def(string h, string id = "fist") => h.Replace("\"modes\":[\"fist\"],", $"\"modes\":[\"fist\"],\"default_mode\":\"{id}\",");
        var noKeys = "{\"Q\":{\"skill\":null,\"fallback\":\"swallow\"}}";
        root = NewRoot(); Write(root, NoEnter(ModeJ()), Def(HeroM(noKeys)));
        var dr = ModScanner.Scan(root);
        Check("缺省形态：解析（形态没有 enter / 退出键，英雄的 default_mode）", dr.Ok && dr.Mods[0].ModeRows[0].Enter == null && dr.Mods[0].ModeRows[0].ExitKey == null &&
                                                                  dr.Mods[0].Heroes[0].DefaultMode == "fist" && r.Mods[0].Heroes[0].DefaultMode == null && r.Mods[0].ModeRows[0].Enter == 9090, dr.Error);
        root = NewRoot(); Write(root, ModeJ(), Def(HeroM()));
        Check("缺省形态：带切换技能的形态也可以作缺省形态", ModScanner.Scan(root).Ok);
        root = NewRoot(); Write(root, NoEnter(ModeJ()), HeroM(noKeys));
        var e1 = ModScanner.Scan(root);
        Check("没有 enter 的形态挂在英雄上却不是它的 default_mode -> 拒绝", !e1.Ok && e1.Error.Contains("default_mode"), e1.Error);
        root = NewRoot(); Write(root, ModeJ(), Def(HeroM(), "palm"));
        var e2 = ModScanner.Scan(root);
        Check("default_mode 不在英雄的 modes 里 -> 拒绝", !e2.Ok && e2.Error.Contains("不在它的 modes 里"), e2.Error);
        root = NewRoot(); Write(root, ModeJ().Replace("\"enter\":9090,", ""), Def(HeroM(noKeys)));
        var e3 = ModScanner.Scan(root);
        Check("没有 enter 却写了退出键 -> 拒绝", !e3.Ok && e3.Error.Contains("退出键"), e3.Error);
        root = NewRoot(); Write(root, NoEnter(ModeJ()), HeroM(noKeys).Replace("\"modes\":[\"fist\"],", ""));
        var e4 = ModScanner.Scan(root);
        Check("没有 enter 的形态没有任何英雄当缺省形态 -> 拒绝", !e4.Ok && e4.Error.Contains("必须是某个英雄的 default_mode"), e4.Error);

        var modes = new Dictionary<string, ModeRow> { ["fist"] = new ModeRow { Id = "fist" }, ["palm"] = new ModeRow { Id = "palm", Enter = 9092 } };
        Check("CheckHero：缺省形态 / 没有 enter 的形态的三条规则",
              ModeLogic.CheckHero(new HeroRow { Modes = { "fist", "palm" }, DefaultMode = "fist" }, modes) == null &&
              ModeLogic.CheckHero(new HeroRow { Modes = { "palm" }, DefaultMode = "palm" }, modes) == null &&
              ModeLogic.CheckHero(new HeroRow { Modes = { "fist", "palm" }, DefaultMode = "palm" }, modes) != null &&
              ModeLogic.CheckHero(new HeroRow { Modes = { "palm" }, DefaultMode = "fist" }, modes) != null &&
              ModeLogic.CheckHero(new HeroRow { Modes = { "nope" } }, modes) != null &&
              ModeLogic.Orphan(modes["fist"], new[] { new HeroRow { Modes = { "palm" } } }) && !ModeLogic.Orphan(modes["palm"], new HeroRow[0]) &&
              !ModeLogic.Orphan(modes["fist"], new[] { new HeroRow { Modes = { "fist" }, DefaultMode = "fist" } }));

        // 生命周期点上进不进：没有缺省形态 / 英雄对象还没有 / 死着 -> 不进
        Check("缺省形态：生命周期点的进入条件", ModeLogic.DefaultSkip("fist", true, false) == null && ModeLogic.DefaultSkip(null, true, false) == "no-default" &&
                                              ModeLogic.DefaultSkip("fist", false, false) == "no-hero" && ModeLogic.DefaultSkip("fist", true, true) == "dead");
        // 切换技能：进入；退出时回到缺省形态；缺省形态自己带切换技能时退出到"不在形态里"、再放回到它
        Check("缺省形态：切换技能的本地预测（与逻辑层 toggle 相同）",
              ModeLogic.Toggle(null, "palm", null) == "palm" && ModeLogic.Toggle("palm", "palm", null) == null &&
              ModeLogic.Toggle("fist", "palm", "fist") == "palm" && ModeLogic.Toggle("palm", "palm", "fist") == "fist" &&
              ModeLogic.Toggle("fist", "fist", "fist") == null && ModeLogic.Toggle(null, "fist", "fist") == "fist");
        // 广播：on 总是生效（同状态由 Set 幂等）；off 只在本地正处在那个形态时生效并回到缺省形态；缺省形态的 off 不处理（迟到的 off 不撤掉已重新进入的缺省形态）
        string S(string cur, string id, bool on, string def) => ModeLogic.Sync(cur, id, on, def, out var t) ? "set:" + (t ?? "-") : "keep";
        Check("缺省形态：逻辑层广播的处理",
              S(null, "fist", true, "fist") == "set:fist" && S("fist", "fist", true, "fist") == "set:fist" && S("fist", "fist", false, "fist") == "keep" &&
              S("fist", "palm", true, "fist") == "set:palm" && S("palm", "palm", false, "fist") == "set:fist" && S("fist", "palm", false, "fist") == "keep" &&
              S("palm", "palm", false, null) == "set:-" && S(null, "palm", false, null) == "keep" && S("palm", "fist", false, "fist") == "keep");
        // 出生视图重建也算"武器视图已重建"：收枪持有者清空、形态内推迟的切枪丢掉
        var sb = new StanceSwitchState();
        sb.Defer(true, "fist", true, 101, 1, 1002);
        Check("缺省形态：视图重建的原因（born / relife / level / out-war）不补做切枪，其它原因补做",
              ModeLogic.ViewRebuilt("born") && ModeLogic.ViewRebuilt("relife") && ModeLogic.ViewRebuilt("level") && ModeLogic.ViewRebuilt("out-war") &&
              !ModeLogic.ViewRebuilt("die") && !ModeLogic.ViewRebuilt("predict") && !ModeLogic.ViewRebuilt("server") && sb.TakeOnExit("born") == null && sb.Pending == null);
    }

    Check("原版键 -> 动作 / 键位设置 sid", ModeLogic.ActionOf("Mouse0") == "fire" && ModeLogic.ActionOf("LeftShift") == "unit" && ModeLogic.ActionOf("F") == "interact" && ModeLogic.ActionOf("Z") == null &&
          ModeLogic.SettingSid("E") == 253 && ModeLogic.SettingSid("LeftShift") == 261 && ModeLogic.SettingSid("Z") == 0);
    Check("可绑定的键：原版键 + 额外键", ModeLogic.BindKeyOk("Mouse1") && ModeLogic.BindKeyOk("E") && ModeLogic.BindKeyOk("Z") && !ModeLogic.BindKeyOk("Space") && !ModeLogic.BindKeyOk("W"));
    Check("形态的客户端禁止类型（aim 只有开镜的 1007；冲刺按 1310 的 1022 与位移的 1033；武器技能 1014 / 1019）",
          string.Join(",", ModeLogic.ForbidTypes(m)) == "1001,1004,1007,1023,1034" &&
          string.Join(",", ModeLogic.ForbidTypes(new ModeRow { Forbid = { "dash" } })) == "1022,1033" &&
          string.Join(",", ModeLogic.ForbidTypes(new ModeRow { Forbid = { "weapon_skill" } })) == "1014,1019");
    Check("右键归类：9999 开镜 / 9997 机瞄 -> aim，其它技能 -> weapon_skill，没有 -> null",
          ModeLogic.SecondaryOf(9999) == "aim" && ModeLogic.SecondaryOf(9997) == "aim" && ModeLogic.SecondaryOf(9198) == "weapon_skill" && ModeLogic.SecondaryOf(0) == null);
    {
        var onlyAim = new ModeRow { Id = "a", Forbid = { "aim" } };
        var onlySkill = new ModeRow { Id = "s", Forbid = { "weapon_skill" } };
        Check("右键按当前武器分别查：只禁开镜时武器技能照常、只禁武器技能时开镜照常；不知道时任一禁止即拦",
              !ModeLogic.VanillaAllowed("secondary", onlyAim, "aim") && ModeLogic.VanillaAllowed("secondary", onlyAim, "weapon_skill") &&
              ModeLogic.VanillaAllowed("secondary", onlySkill, "aim") && !ModeLogic.VanillaAllowed("secondary", onlySkill, "weapon_skill") &&
              !ModeLogic.VanillaAllowed("secondary", onlyAim) && !ModeLogic.VanillaAllowed("secondary", onlySkill));
    }
    var sw = new KeyBind { Skill = 9081 };
    var fb = new KeyBind { Skill = 9083, Fallback = "vanilla" };
    Check("按下的决定：能放 -> 我们放；不能放 -> fallback；只吃掉 -> 吃掉",
          ModeLogic.Decide(sw, false, true, false) == PressDecision.Fire && ModeLogic.Decide(sw, false, false, false) == PressDecision.Swallow &&
          ModeLogic.Decide(fb, false, false, false) == PressDecision.Vanilla && ModeLogic.Decide(fb, false, true, false) == PressDecision.Fire &&
          ModeLogic.Decide(new KeyBind { Skill = null }, false, true, false) == PressDecision.Swallow && ModeLogic.Decide(null, false, true, false) == PressDecision.Vanilla);
    Check("退出键：有交互目标时交给原版交互，否则退出形态", ModeLogic.Decide(sw, true, true, true) == PressDecision.Vanilla && ModeLogic.Decide(sw, true, true, false) == PressDecision.Exit);
    Check("没有绑定时：形态外放行；形态内按 forbid；E / Q 在形态内总不放行",
          ModeLogic.VanillaAllowed("fire", null) && !ModeLogic.VanillaAllowed("fire", m) && !ModeLogic.VanillaAllowed("secondary", m) && !ModeLogic.VanillaAllowed("switch", m) &&
          ModeLogic.VanillaAllowed("reload", m) && ModeLogic.VanillaAllowed("unit", m) && !ModeLogic.VanillaAllowed("active", m) && !ModeLogic.VanillaAllowed("grenade", m) && ModeLogic.VanillaAllowed("interact", m));
    {
        // 形态不禁切枪（拳师）：原版切枪放行、客户端禁止项里没有 1004 / 1023；开火 / 右键 / 装填仍禁
        var allowSwitch = new ModeRow { Id = "fist", Forbid = { "fire", "reload", "aim", "weapon_skill", "grenade", "drop_weapon" } };
        var types = ModeLogic.ForbidTypes(allowSwitch);
        Check("形态内允许切枪、其它武器操作仍禁止", ModeLogic.VanillaAllowed("switch", allowSwitch) && !ModeLogic.VanillaAllowed("fire", allowSwitch) &&
                                                  !ModeLogic.VanillaAllowed("secondary", allowSwitch) && !ModeLogic.VanillaAllowed("reload", allowSwitch) &&
                                                  !types.Contains(1004) && !types.Contains(1023) && types.Contains(1001) && types.Contains(1002) && types.Contains(1007));

        // 切枪动作：只在属性同步触发的那次（PropCurWeaponChange 内）、形态内、收着枪时推迟；退出时补做最后一次，换关 / 复活丢掉
        var ss = new StanceSwitchState();
        Check("切枪动作：形态外 / 没收枪 / 不是属性同步触发的（出生、换关重建）照常播", !ss.Defer(true, null, true, 1, 1, 10) && !ss.Defer(true, "fist", false, 1, 1, 10) &&
                                                                              !ss.Defer(false, "fist", true, 1, 1, 10) && ss.Pending == null);
        Check("切枪动作：形态内收着枪时推迟、记下最后一次", ss.Defer(true, "fist", true, 101, 1, 1002) && ss.Defer(true, "fist", true, 102, 2, 1201) && ss.Pending == (102, 2, 1201));
        Check("退出形态：补做最后一次切枪（拔出切到的那把），取出即清空", ss.TakeOnExit("toggle") == (102, 2, 1201) && ss.TakeOnExit("toggle") == null);
        ss.Defer(true, "fist", true, 103, 1, 1002);
        Check("退出形态：死亡也补做（模型与手里的武器一致）", ss.TakeOnExit("die") == (103, 1, 1002));
        ss.Defer(true, "fist", true, 104, 1, 1002);
        var lv = ss.TakeOnExit("level");
        ss.Defer(true, "fist", true, 105, 1, 1002);
        var rl = ss.TakeOnExit("relife");
        ss.Defer(true, "fist", true, 107, 1, 1002);
        Check("退出形态：换关 / 复活由游戏重建武器视图、离开战斗时英雄视图已拆，丢掉", lv == null && rl == null && ss.TakeOnExit("out-war") == null && ss.Pending == null);
        ss.Defer(true, "fist", true, 106, 1, 1002);
        ss.Reset();
        Check("进入形态时清空上一轮的", ss.Pending == null && ss.TakeOnExit("toggle") == null);
        Check("切枪提示：淡入、停留到 1 秒、0.4 秒淡出；没显示过为 0", CrosshairModel.ToastAlpha(double.NaN) == 0 && CrosshairModel.ToastAlpha(-1) == 0 &&
                                                                 Math.Abs(CrosshairModel.ToastAlpha(0.04) - 0.5) < 1e-9 && CrosshairModel.ToastAlpha(0.5) == 1 &&
                                                                 Math.Abs(CrosshairModel.ToastAlpha(1.2) - 0.5) < 1e-9 && CrosshairModel.ToastAlpha(1.41) == 0);
    }
    Check("形态广播格式", ModeMsg.TryParse("gfmod:mode:fist:1", out var mid, out var on) && mid == "fist" && on && ModeMsg.TryParse("gfmod:mode:fist:0", out _, out var off) && !off &&
          !ModeMsg.TryParse("gfmod:mode:fist:2", out _, out _) && !ModeMsg.TryParse("gfmod:mode::1", out _, out _) && !ModeMsg.TryParse("gfmod:launch:1:1", out _, out _));
    Check("资源广播格式", ResourceMsg.TryParse("gfmod:res:rage:57:100", out var rid, out var rv, out var rm) && rid == "rage" && rv == 57 && rm == 100 &&
          !ResourceMsg.TryParse("gfmod:res:rage:101:100", out _, out _, out _) && !ResourceMsg.TryParse("gfmod:res:rage:5", out _, out _, out _) && !ResourceMsg.TryParse("gfmod:res:rage:1:0", out _, out _, out _));
}

// ---- 第②批：充能可用格数与下一格读秒 ----
{
    Check("充能：没在冷却 -> 全部可用；总剩余 1.0 秒、每格 0.8 秒 -> 用掉 2 格", SkillMath.ChargesAvailable(0, 0.8, 4) == 4 && SkillMath.ChargesAvailable(1.0, 0.8, 4) == 2 &&
          SkillMath.ChargesAvailable(0.8, 0.8, 4) == 3 && SkillMath.ChargesAvailable(9, 0.8, 4) == 0 && SkillMath.ChargesAvailable(0.5, 1, 1) == 0 && SkillMath.ChargesAvailable(0, 1, 1) == 1);
    Check("充能：下一格还要多久", Math.Abs(SkillMath.NextChargeRemaining(1.0, 0.8) - 0.2) < 1e-9 && Math.Abs(SkillMath.NextChargeRemaining(1.6, 0.8) - 0.8) < 1e-9 && SkillMath.NextChargeRemaining(0, 0.8) == 0);
    var row = new SkillRow { Sid = 9091, Charges = 4, Nodes = { new SkillNodeRow { Index = 0, Kind = "RayCast" }, new SkillNodeRow { Index = 1, Kind = "DirectPos", Str = { ["center"] = "prev_end" } } } };
    Check("射线 + 上一个节点终点：校验通过", SkillMath.Check(row) == null, SkillMath.Check(row));
    row.Nodes.RemoveAt(0); row.Nodes[0].Index = 0;
    Check("第一个节点不能以上一个节点的终点为中心", SkillMath.Check(row)?.Contains("终点") == true);
    Check("充能格数越界", SkillMath.Check(new SkillRow { Sid = 9091, Charges = 30, Nodes = { new SkillNodeRow { Index = 0, Kind = "RayCast" } } })?.Contains("charges") == true);
}

// ---- 第③批：起跳下砸的落点估算 ----
{
    var t = SkillMath.JumpFlightTime(10, 0, 20, 0);
    Check("起跳下砸：平地、无额外下落速度 -> 2·up/g", Math.Abs(t - 1.0) < 1e-9, t.ToString());
    var t2 = SkillMath.JumpFlightTime(10, 12, 20, 0);
    Check("起跳下砸：额外下落速度让落地更快", t2 < t && t2 > 0.5, t2.ToString());
    Check("起跳下砸：目标比最高点高时只算上升段", Math.Abs(SkillMath.JumpFlightTime(10, 0, 20, 5) - 0.5) < 1e-9 && SkillMath.JumpFlightTime(10, 0, 20, -5) > 1.0);
    Check("重力：读不到时按 20", SkillMath.Gravity(0) == 20 && SkillMath.Gravity(-30) == 30 && SkillMath.Gravity(double.NaN) == 20);
}

// ---- 第④批：资源够不够、落点圈拉回、朝落点圈冲刺的校验、资源与花费的解析 ----
{
    var cost = new Dictionary<string, double> { ["rage"] = -1 };
    (int, int) Have(int v, int m) => (v, m);
    Check("资源：要求满 -> 满才行；没同步过按表里上限（值 0）", SkillMath.CanPay(cost, _ => Have(100, 100), _ => 100, out _) && !SkillMath.CanPay(cost, _ => Have(99, 100), _ => 100, out var why) && why.Contains("rage") &&
          !SkillMath.CanPay(cost, _ => Have(0, 0), _ => 100, out _));
    Check("资源：按数量", SkillMath.CanPay(new Dictionary<string, double> { ["rage"] = 30 }, _ => Have(30, 100), _ => 100, out _) &&
          !SkillMath.CanPay(new Dictionary<string, double> { ["rage"] = 30 }, _ => Have(29, 100), _ => 100, out _));
    var (cx, cz) = SkillMath.ClampHorizontal(0, 0, 30, 40, 25);
    Check("落点圈：太远时水平拉回 range 以内", Math.Abs(cx - 15) < 1e-9 && Math.Abs(cz - 20) < 1e-9 && SkillMath.ClampHorizontal(0, 0, 3, 4, 25) == (3, 4));
    var row = new SkillRow { Sid = 9093, Nodes = { new SkillNodeRow { Index = 0, Kind = "Timer", Num = { ["time"] = 1, ["mark"] = 6 } },
                                                   new SkillNodeRow { Index = 1, Kind = "JumpAttack", Str = { ["toward"] = "mark" } } } };
    Check("朝落点圈冲刺：前面有 mark > 0 的 Timer", SkillMath.Check(row) == null, SkillMath.Check(row));
    row.Nodes[0].Num["mark"] = 0;
    Check("朝落点圈冲刺：前面没有落点圈时拒绝", SkillMath.Check(row)?.Contains("落点圈") == true);
    Check("资源满的提示字", SkillMath.ReadyText("SimpleCN") == "就绪" && SkillMath.ReadyText("English") == "READY");

    var root = NewRoot();
    var d = Path.Combine(root, "a");
    Directory.CreateDirectory(Path.Combine(d, "logic"));
    File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}");
    File.WriteAllText(Path.Combine(d, "logic", "m.pyc"), "x");
    string Client(string res, string cost) => "{\"skills\":[{\"sid\":9093,\"key\":null,\"name\":{},\"desc\":{},\"icon\":null,\"cooldown\":1.0,\"hold\":false,\"charge_time\":1.0," + cost +
        "\"forbid_rule\":0,\"show\":{},\"nodes\":[{\"index\":0,\"name\":\"W\",\"kind\":\"Timer\",\"params\":{\"time\":0.2},\"charge\":{},\"show\":{}}]}],\"resources\":[" + res + "]}";
    File.WriteAllText(Path.Combine(d, "client.json"), Client("{\"id\":\"rage\",\"max\":100,\"name\":{\"SimpleCN\":\"拳意\"},\"only_in_mode\":null}", "\"cost\":{\"rage\":-1},"));
    var r = ModScanner.Scan(root);
    Check("资源与花费：解析", r.Ok && r.Mods[0].ResourceRows[0].Max == 100 && r.Mods[0].Skills[0].Cost["rage"] == -1, r.Error);
    File.WriteAllText(Path.Combine(d, "client.json"), Client("", "\"cost\":{\"rage\":-1},"));
    Check("花费：资源没声明", !ModScanner.Scan(root).Ok);
    File.WriteAllText(Path.Combine(d, "client.json"), Client("{\"id\":\"rage\",\"max\":100,\"name\":{},\"only_in_mode\":\"palm\"}", ""));
    Check("资源：形态没声明", !ModScanner.Scan(root).Ok);
}

// ---- 落点指示器、到点即停、每局结果、重做的砸地 ----
{
    var (x1, z1) = SkillMath.AimPoint(0, 0, (30, 40), 0, 1, 15, false, 0.5);
    Check("落点：准星打到的点太远时拉回最远距离", Math.Abs(x1 - 9) < 1e-9 && Math.Abs(z1 - 12) < 1e-9);
    var (x2, z2) = SkillMath.AimPoint(0, 0, null, 3, 4, 15, false, 0.5);
    Check("落点：指向天空时取准星水平方向最远处", Math.Abs(x2 - 9) < 1e-9 && Math.Abs(z2 - 12) < 1e-9);
    var (x3, z3) = SkillMath.AimPoint(0, 0, (1, 1), 0, 1, 15, true, 0.5);
    Check("落点：轻点取准星方向最远距离的一半", Math.Abs(x3) < 1e-9 && Math.Abs(z3 - 7.5) < 1e-9);
    Check("落点：近处的点原样", SkillMath.AimPoint(0, 0, (2, 3), 0, 1, 15, false, 0.5) == (2, 3));
    var sec = SkillMath.SectorOutline(5, 90, 0, 4);
    Check("扇形轮廓：圆心 -> 弧 -> 圆心，两边对称", sec.Count == 7 && sec[0] == (0, 0) && sec[6] == (0, 0) && Math.Abs(sec[1].X + sec[5].X) < 1e-9 && Math.Abs(sec[3].Z - 5) < 1e-9);
    Check("冲向落点：到点即停，不超过最长时间", Math.Abs(SkillMath.DashTimeToPoint(16, 32, 0.6) - 0.56) < 1e-9 && SkillMath.DashTimeToPoint(40, 32, 0.6) == 0.6);
    Check("每局结果：失败 / 成功", RoundStatus.TryParse("{\"seq\":3,\"ok\":false,\"error\":\"ValueError: x\"}", out var sq, out var ok, out var er) && sq == 3 && !ok && er == "ValueError: x" &&
          RoundStatus.TryParse("{\"seq\":4,\"ok\":true,\"error\":\"\"}", out _, out var ok2, out _) && ok2 && !RoundStatus.TryParse("not json", out _, out _, out _));
    var aimRow = new SkillRow { Sid = 9082, Aim = new AimSpec(), Nodes = { new SkillNodeRow { Index = 0, Kind = "JumpAttack", Str = { ["toward"] = "mark" } } } };
    Check("有落点指示器的技能可以朝落点冲刺", SkillMath.Check(aimRow) == null, SkillMath.Check(aimRow));
    aimRow.Aim.Shape = "blob";
    Check("落点指示器的形状不认识", SkillMath.Check(aimRow) != null);
    // 指向线开关：aim={"line": False} 与 Timer 的可选参数 mark_line（没写 = 画，旧产物不变）
    {
        var lroot = NewRoot();
        var ld = Path.Combine(lroot, "a");
        Directory.CreateDirectory(Path.Combine(ld, "logic"));
        File.WriteAllText(Path.Combine(ld, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}");
        string LSk(int sid, string aim, string timer) => $"{{\"sid\":{sid},\"key\":\"X\",\"name\":{{}},\"desc\":{{}},\"icon\":null,\"cooldown\":1.0,\"hold\":false,\"charge_time\":1.0,\"forbid_rule\":0,\"show\":{{}}{aim}," +
                                                        $"\"nodes\":[{{\"index\":0,\"name\":\"W\",\"kind\":\"Timer\",\"params\":{{\"time\":0.2,\"mark\":7.0{timer}}},\"charge\":{{}},\"show\":{{}}}}]}}";
        File.WriteAllText(Path.Combine(ld, "client.json"), $"{{\"skills\":[{LSk(9001, ",\"aim\":{\"shape\":\"cone\",\"line\":false}", ",\"mark_line\":false")},{LSk(9002, ",\"aim\":{\"shape\":\"circle\"}", "")}]}}");
        File.WriteAllText(Path.Combine(ld, "logic", "m.pyc"), "x");
        var lr = ModScanner.Scan(lroot);
        var l1 = lr.Ok ? lr.Mods[0].Skills.Find(k => k.Sid == 9001) : null;
        var l2 = lr.Ok ? lr.Mods[0].Skills.Find(k => k.Sid == 9002) : null;
        Check("落点指示器：aim 的 line=false 不画指向线，没写照旧画", l1 != null && l2 != null && !l1.Aim.Line && l2.Aim.Line && new AimSpec().Line, lr.Error);
        Check("落点圈：Timer 的 mark_line=false 不画指向线，没写（旧产物）照旧画", l1 != null && l2 != null && !SkillMath.MarkLine(l1.Nodes[0]) && SkillMath.MarkLine(l2.Nodes[0]), lr.Error);
    }
}

// ---- 技能的仪表量（@skill(gauges=)）：与逻辑层 _skillspec.curve_value / height_from_probe 同一组数（runtime tests 的 SLAM_TABLE） ----
{
    var slamCurve = new List<(double X, double Y)> { (0, 1.0), (5.0, 1.5) };
    var table = new (double? H, double Want)[] { (0.0, 1.0), (1.25, 1.125), (2.5, 1.25), (4.0, 1.4), (5.0, 1.5), (8.0, 1.5), (null, 1.5) };
    Check("仪表量：砸地浮空加成——地面 1 倍、线性、5 米及以上封顶 1.5 倍（25 米内没有地面按最远算）",
          table.All(t => Math.Abs(GaugeMath.Curve(slamCurve, t.H ?? GaugeMath.HeightFromProbe(null)) - t.Want) < 1e-12));
    var three = new List<(double X, double Y)> { (0, 0.8), (0.5, 1.0), (1.0, 2.0) };
    Check("仪表量：多段折线、两端之外取端点", GaugeMath.Curve(three, 0.75) == 1.5 && GaugeMath.Curve(three, -3) == 0.8 && GaugeMath.Curve(three, 7) == 2.0);
    Check("离地高度：向下找到地面的距离 - 0.2，找不到按 25 米（逻辑层 GetGroundPos 同一偏移与最远）",
          new double?[] { 0.2, 5.2, 0.0, null, 99.0 }.Select(GaugeMath.HeightFromProbe).SequenceEqual(new[] { 0.0, 5.0, 0.0, 24.8, 24.8 }));
    var gs = new GaugeSpec { Name = "slam_mult", From = "height", Curve = slamCurve };
    Check("仪表量：值在曲线范围里的位置（准星刻度）", GaugeMath.Range(gs) == (1.0, 1.5) && GaugeMath.Normalized(gs, 1.25) == 0.5 && GaugeMath.Normalized(gs, 2) == 1 && GaugeMath.Normalized(gs, 0) == 0);

    var groot = NewRoot();
    var gd = Path.Combine(groot, "a");
    Directory.CreateDirectory(Path.Combine(gd, "logic"));
    File.WriteAllText(Path.Combine(gd, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}");
    string GSk(int sid, string gauges) => $"{{\"sid\":{sid},\"key\":\"X\",\"name\":{{}},\"desc\":{{}},\"icon\":null,\"cooldown\":1.0,\"hold\":false,\"charge_time\":1.0,\"forbid_rule\":0,\"show\":{{}}{gauges}," +
                                          "\"nodes\":[{\"index\":0,\"name\":\"W\",\"kind\":\"Timer\",\"params\":{\"time\":0.2},\"charge\":{},\"show\":{}}]}";
    void GWrite(string gauges) => File.WriteAllText(Path.Combine(gd, "client.json"), $"{{\"skills\":[{GSk(9001, gauges)}]}}");
    File.WriteAllText(Path.Combine(gd, "logic", "m.pyc"), "x");
    GWrite(",\"gauges\":{\"slam_mult\":{\"from\":\"height\",\"curve\":[[0.0,1.0],[5.0,1.5]]}}");
    var gr = ModScanner.Scan(groot);
    var gsk = gr.Ok ? gr.Mods[0].Skills[0] : null;
    Check("仪表量：解析 client.json 的 gauges", gsk != null && gsk.Gauges["slam_mult"].From == "height" && gsk.Gauges["slam_mult"].Curve.SequenceEqual(slamCurve), gr.Error);
    foreach (var (bad, why) in new[]
             {
                 (",\"gauges\":{\"m\":{\"from\":\"speed\",\"curve\":[[0,1],[5,1.5]]}}", "from"),
                 (",\"gauges\":{\"m\":{\"from\":\"height\",\"curve\":[[0,1]]}}", "curve"),
                 (",\"gauges\":{\"m\":{\"from\":\"height\",\"curve\":[[5,1],[0,1.5]]}}", "严格递增"),
                 (",\"gauges\":{\"m\":{\"from\":\"height\",\"curve\":[[0,1],[5]]}}", "[x, y]"),
             })
    {
        GWrite(bad);
        var br = ModScanner.Scan(groot);
        Check($"仪表量：坏的 gauges 整个 mod 不启用（{why}）", !br.Ok && br.Error.Contains(why), br.Error);
    }
}

// ---- 技能阻塞 / 打断、环扇、保活小圈、俯视镜头、特效别名 ----
{
    Check("阻塞：窗口内阻塞，窗口外可打断；True（-1）直到结束", SkillMath.Block(9083, 0.22, new List<int>(), 1, 0.1, 9081) == BlockDecision.Block &&
          SkillMath.Block(9083, 0.22, new List<int>(), 1, 0.3, 9081) == BlockDecision.Interrupt && SkillMath.Block(9081, -1, new List<int>(), 1, 99, 9082) == BlockDecision.Block);
    Check("阻塞：cancel_by 任何时候可打断；False 不阻塞；同一个充能技能连发互不影响", SkillMath.Block(9081, -1, new List<int> { 9082 }, 1, 0, 9082) == BlockDecision.Interrupt &&
          SkillMath.Block(9091, 0, new List<int>(), 4, 0, 9082) == BlockDecision.Interrupt && SkillMath.Block(9091, -1, new List<int>(), 4, 0, 9091) == BlockDecision.Ignore);
    var (outer, inner) = SkillMath.ArcRing(1.5, 6.5, 180, 0, 8);
    Check("环扇：外环 / 内环点数一致，内半径与外半径正确、两端对称", outer.Count == 9 && inner.Count == 9 &&
          Math.Abs(Math.Sqrt(outer[4].X * outer[4].X + outer[4].Z * outer[4].Z) - 6.5) < 1e-9 && Math.Abs(inner[4].Z - 1.5) < 1e-9 &&
          Math.Abs(outer[0].X + outer[8].X) < 1e-9 && Math.Abs(outer[0].Z) < 1e-9);
    var (vx0, vz0) = SkillMath.OrbitVelocity(0.03, 0.5, 0);
    double px = 0, pz = 0, maxd = 0;
    for (var k = 0; k < 500; k++) { var (vx, vz) = SkillMath.OrbitVelocity(0.03, 0.5, k * 0.001); px += vx * 0.001; pz += vz * 0.001; maxd = Math.Max(maxd, Math.Sqrt(px * px + pz * pz)); }
    Check("保活小圈：一周回到原处，最远约 2r", Math.Abs(px) < 1e-3 && Math.Abs(pz) < 1e-3 && maxd > 0.055 && maxd < 0.065 && Math.Abs(vx0) < 1e-9 && vz0 > 0);
    var cam = SkillMath.TopdownCamera(10, 0, 20, 0, 1, 16, 7);
    Check("俯视镜头：落点正上方偏后", cam == (10, 16, 13));
    Check("倒计时比例", SkillMath.Remaining01(0, 4, 1) == 0.75 && SkillMath.Remaining01(0, 4, 9) == 0 && SkillMath.Remaining01(0, 4, -1) == 1);
    Check("特效别名 -> 路径，其它原样", SkillMath.FxPath("explosion") == "Res/Effects/Prefabs/hero/1409/1409_explosion" && SkillMath.FxPath("Res/X/y") == "Res/X/y");
    Check("音效别名：205 外壳自己的爆炸 / 砸地声与通用命中声", SkillMath.FxPath("sound_explosion") == "Res/Sound/HeroSkill_1302_Explode_1p" &&
          SkillMath.FxPath("sound_slam") == "Res/Sound/HeroSkill_1410_Explode" && SkillMath.FxPath("sound_hit") == "Res/Sound/commoneffect/WeaponHit_Common_Body_1p");
    // 霰弹散布：与逻辑层 _skillspec.pellet_dirs 同一组数（runtime tests/test_control.py 断言同一个值）
    var p0 = SkillMath.PelletDir(0, 0, 2, 0, 12, 5.0);
    var p5 = SkillMath.PelletDir(0, 0, 2, 5, 12, 5.0);
    var p11 = SkillMath.PelletDir(0, 0, 2, 11, 12, 5.0);
    Check("霰弹：第 0 发在准星，第 5 发与逻辑层同值，最后一发在散布边缘", Math.Abs(p0.Z - 1) < 1e-12 &&
          Math.Abs(p5.X - 0.04961) < 1e-4 && Math.Abs(p5.Y + 0.03156) < 1e-4 && Math.Abs(p5.Z - 0.99827) < 1e-4 &&
          Math.Abs(Math.Acos(p11.Z) * 180 / Math.PI - 5.0) < 1e-6);
    Check("路径安全：挡住时夹到 命中距离 - 余量，不小于 0；没挡到原样", SkillMath.SafeDistance(18, 7.2, 0.5) == 6.7 && SkillMath.SafeDistance(18, 0.2, 0.5) == 0 &&
          SkillMath.SafeDistance(18, null, 0.5) == 18 && SkillMath.SafeDistance(5, 9, 0.5) == 5);
    Check("路径安全：可站立的面（地面 / 缓坡）不算挡，墙与顶算", SkillMath.IsFloor(0.95) && SkillMath.IsFloor(0.7) && !SkillMath.IsFloor(0.1) && !SkillMath.IsFloor(-1));
    var (tu, trest) = SkillMath.ThrustState(30, 15, 0);
    var (tu2, trest2) = SkillMath.ThrustState(30, 15, 0.5);
    Check("惯性滑行：初速 v 滑 v² / (2 × 减速度)；t 时刻速度与剩余距离（线性减速），到时为 0", Math.Abs(SkillMath.ThrustDistance(30) - 15) < 1e-9 &&
          Math.Abs(tu - 30) < 1e-4 && Math.Abs(trest - 15) < 1e-4 && Math.Abs(tu2 - 15) < 1e-4 && Math.Abs(trest2 - 3.75) < 1e-4 && SkillMath.ThrustState(30, 15, 1.0) == (0f, 0f));
    var cone = SkillMath.ConeOutline(9.5, 120, 1.8, 0, 8);
    var coneFar = cone.Max(q => Math.Sqrt(q.X * q.X + q.Z * q.Z));
    var coneBack = cone.Where(q => q.Z < -1e-6).Select(q => Math.Sqrt(q.X * q.X + q.Z * q.Z)).DefaultIfEmpty(0).Max();
    Check("cone 轮廓：前方弧半径 = 长度、身后只到近身圈；全角 360 退化为圆", cone.Count == 18 && Math.Abs(coneFar - 9.5) < 1e-9 && Math.Abs(coneBack - 1.8) < 1e-9 &&
          Math.Abs(cone[4].Z - 9.5) < 1e-9 && SkillMath.ConeOutline(9.5, 360, 1.8, 0, 8).All(q => Math.Abs(Math.Sqrt(q.X * q.X + q.Z * q.Z) - 9.5) < 1e-9));
    Check("按住减速倍数：aim 技能取 aim.move_scale，否则 hold_move_scale；夹到 [0.05, 1]",
          SkillMath.HoldMoveScale(new SkillRow { HoldMoveScale = 0.45 }) == 0.45 &&
          SkillMath.HoldMoveScale(new SkillRow { HoldMoveScale = 1, Aim = new AimSpec { MoveScale = 0.5 } }) == 0.5 &&
          SkillMath.HoldMoveScale(new SkillRow { HoldMoveScale = 0.3, Aim = new AimSpec() }) == 0.3 &&
          SkillMath.HoldMoveScale(new SkillRow { HoldMoveScale = 0.0 }) == 0.05 && SkillMath.HoldMoveScale(new SkillRow()) == 1);
    Check("位移结果原因：路径保护收短 / 撞敌即停 / 不足九成 / 满额", SkillMath.MoveShortReason(18, 6, 0, "Airwall(layer 24) safe=6.0").StartsWith("clamp:") &&
          SkillMath.MoveShortReason(18, 4, 1, null) == "hit" && SkillMath.MoveShortReason(18, 9, 0, null).StartsWith("short") && SkillMath.MoveShortReason(18, 17.5, 0, null) == "full");
    Check("眩晕消息：格式与解析互逆，0 秒 = 收起，越界不认", StunMsg.TryParse(StunMsg.Format(0.9), out var stt) && Math.Abs(stt - 0.9) < 1e-9 &&
          StunMsg.TryParse("gfmod:stun:0.00", out var st0) && st0 == 0 && !StunMsg.TryParse("gfmod:stun:-1", out _) && !StunMsg.TryParse("gfmod:launch:1:1", out _));
    var s0 = DizzyRing.Star(0, 5, 0, 0.4);
    var s1 = DizzyRing.Star(1, 5, 0, 0.4);
    var s0b = DizzyRing.Star(0, 5, 0.5, 0.4);
    Check("眩晕星星：在头顶半径上均分、随时间转动", Math.Abs(Math.Sqrt(s0.X * s0.X + s0.Z * s0.Z) - 0.4) < 1e-9 &&
          Math.Abs(Math.Atan2(s1.Z, s1.X) - Math.Atan2(s0.Z, s0.X) - 2 * Math.PI / 5) < 1e-9 && Math.Abs(s0b.X - s0.X) > 1e-3);
    Check("场景层：0/24/30/31 是场景，其它算活物", SkillMath.IsSceneLayer(0) && SkillMath.IsSceneLayer(24) && SkillMath.IsSceneLayer(31) && !SkillMath.IsSceneLayer(11) && !SkillMath.IsSceneLayer(16));
    var root = NewRoot();
    var d = Path.Combine(root, "a");
    Directory.CreateDirectory(Path.Combine(d, "logic"));
    File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}");
    File.WriteAllText(Path.Combine(d, "logic", "m.pyc"), "x");
    File.WriteAllText(Path.Combine(d, "client.json"), "{\"skills\":[{\"sid\":9083,\"key\":\"V\",\"name\":{},\"desc\":{},\"icon\":null,\"cooldown\":8.0,\"hold\":false,\"charge_time\":1.0,\"blocking\":0.22,\"cancel_by\":[9081],\"forbid_rule\":0,\"show\":{},\"nodes\":[{\"index\":0,\"name\":\"W\",\"kind\":\"Timer\",\"params\":{\"time\":0.2},\"charge\":{},\"show\":{\"end\":[{\"do\":\"effect\",\"path\":\"explosion\",\"at\":\"end\",\"time\":2.0,\"scale\":1.0,\"delay\":0.0}]}}]}]}");
    var r = ModScanner.Scan(root);
    var sk = r.Ok ? r.Mods[0].Skills[0] : null;
    Check("技能：blocking / cancel_by 与表现步骤的字符串参数", sk != null && sk.Blocking == 0.22 && sk.CancelBy[0] == 9081 && sk.Nodes[0].Show["end"][0].Str["path"] == "explosion" &&
          sk.Nodes[0].Show["end"][0].Str["at"] == "end", r.Error);
}

Check("击飞消息：击退带的低弧线带 :k", LaunchMsg.TryParse("gfmod:launch:0.60:0.50:k", out var kh, out _, out var kk) && kk && kh == 0.6 &&
      LaunchMsg.TryParse("gfmod:launch:3.00:1.00", out _, out _, out var kk2) && !kk2 && !LaunchMsg.TryParse("gfmod:launch:1:1:x", out _, out _, out _));

void CopyDir(string from, string to)
{
    Directory.CreateDirectory(to);
    foreach (var f in Directory.GetFiles(from)) File.Copy(f, Path.Combine(to, Path.GetFileName(f)));
    foreach (var d in Directory.GetDirectories(from)) CopyDir(d, Path.Combine(to, Path.GetFileName(d)));
}

// ---- 开发控制台的纯逻辑（modkit/devconsole）----
{
    Check("开发控制台：缺省关闭，配置或标记文件任一开启", !GFMod.DevConsole.DevConsolePolicy.IsEnabled(false, false) && GFMod.DevConsole.DevConsolePolicy.IsEnabled(true, false) && GFMod.DevConsole.DevConsolePolicy.IsEnabled(false, true));
    var names = new[] { "b.py", "a.py", "c.py.tmp", "x.txt", "A2.PY" };
    Check("开发控制台：投递文件只认 .py（不含 .tmp），按名字升序", string.Join(",", GFMod.DevConsole.DevConsolePolicy.PendingSources(names)) == "A2.PY,a.py,b.py");
    var m1 = GFMod.DevConsole.DevConsolePolicy.ParseMode("#gfmod:single\n1 + 1", out var b1);
    var m2 = GFMod.DevConsole.DevConsolePolicy.ParseMode("print(1)\n", out var b2);
    Check("开发控制台：模式头 #gfmod:single", m1 == GFMod.DevConsole.CompileMode.Single && b1 == "1 + 1" && m2 == GFMod.DevConsole.CompileMode.File && b2 == "print(1)\n");
    Check("开发控制台：包装代码", GFMod.DevConsole.DevConsolePolicy.WrapperSource("QUJD+/=", GFMod.DevConsole.CompileMode.Single, "n-1_x") == "import gfmod._console as _c\n_c.remote_exec('QUJD+/=', 'single', 'n-1_x')\n");
    var badName = false; try { GFMod.DevConsole.DevConsolePolicy.WrapperSource("QQ==", GFMod.DevConsole.CompileMode.File, "a'b"); } catch (ArgumentException) { badName = true; }
    var badPayload = false; try { GFMod.DevConsole.DevConsolePolicy.WrapperSource("a')\nimport os", GFMod.DevConsole.CompileMode.File, "ok"); } catch (ArgumentException) { badPayload = true; }
    Check("开发控制台：名字 / 载荷不合规则拒绝（防注入进包装代码）", badName && badPayload);
    var ok = GFMod.DevConsole.DevConsolePolicy.ParseResult("hi\n3\n=== gfmod exec done: ok ===\n");
    var er = GFMod.DevConsole.DevConsolePolicy.ParseResult("Traceback\n=== gfmod exec done: error ===\n");
    var part = GFMod.DevConsole.DevConsolePolicy.ParseResult("half written");
    Check("开发控制台：结果文本解析", ok.Output == "hi\n3" && ok.Ok && ok.Done && !er.Ok && er.Done && er.Output == "Traceback" && !part.Done);
    Check("开发控制台：结果文本格式", GFMod.DevConsole.DevConsolePolicy.ResultText("oops", false) == "oops\n=== gfmod exec done: error ===\n" && GFMod.DevConsole.DevConsolePolicy.ResultText("", true) == "=== gfmod exec done: ok ===\n");

    var syn = GFMod.DevConsole.ErrorText.Syntax("SyntaxError", "invalid syntax", "x.py", 3, 11, "    print(\"a\" b)\n");
    Check("编译错误文本：SyntaxError 格式", syn == "  File \"x.py\", line 3\n    print(\"a\" b)\n    " + new string(' ', 6) + "^\nSyntaxError: invalid syntax", syn.Replace("\n", "|"));
    Check("编译错误文本：没有行号 / 源码行", GFMod.DevConsole.ErrorText.Syntax("SyntaxError", "m", "f", 0, 0, null) == "SyntaxError: m" && GFMod.DevConsole.ErrorText.Generic("ValueError", "") == "ValueError" && GFMod.DevConsole.ErrorText.Generic("ValueError", "x") == "ValueError: x");
    var have = new HashSet<string> { "d.dll" };
    var miss = GFMod.DevConsole.LibCheck.Missing("d.dll", "lib", f => have.Contains(f));
    var noDll = GFMod.DevConsole.LibCheck.Missing("nope.dll", "lib", f => have.Contains(f));
    foreach (var rel in GFMod.DevConsole.LibCheck.Required) have.Add(Path.Combine("lib", rel));
    Check("标准库检查：缺 dll / 缺标准库给说明，齐了返回 null", noDll != null && noDll.Contains("nope.dll") && miss != null && miss.Contains("encodings") && GFMod.DevConsole.LibCheck.Missing("d.dll", "lib", f => have.Contains(f)) == null, miss);

    var m = new GFMod.DevConsole.DevPanelModel();
    m.AddHistory("a"); m.AddHistory("a"); m.AddHistory("b"); m.AddHistory("  ");
    Check("面板：历史去掉相邻重复和空白", m.History.Count == 2);
    var u1 = m.HistoryUp("draft"); var u2 = m.HistoryUp("x"); var u3 = m.HistoryUp("x");
    Check("面板：上键翻历史到头停住", u1 == "b" && u2 == "a" && u3 == "a");
    var d1 = m.HistoryDown("x"); var d2 = m.HistoryDown("x");
    Check("面板：下键回到草稿", d1 == "b" && d2 == "draft" && m.HistoryDown("y") == "y");
    var o = new GFMod.DevConsole.DevPanelModel();
    for (var i = 0; i < 300; i++) o.AddOutput($"l{i}\nm{i}");
    Check("面板：输出只留最近若干行", o.Output.Count == GFMod.DevConsole.DevPanelModel.MaxOutputLines && o.Output.Last() == "m299");
    o.ScrollBy(10);
    var vis = o.Visible(5);
    Check("面板：滚动窗口", vis.Count == 5 && vis.Last() == "m294" && o.Scroll == 10);
    o.ScrollBy(-100); o.AddOutput("new");
    Check("面板：不越界，新输出回到底部", o.Scroll == 0 && o.Visible(1)[0] == "new");
    o.SetResult("abc\ndef");
    Check("面板：最近一次输出（复制用）", o.LastOutput == "abc\ndef");
}

// ---- Harmony 补丁目标核对：读 interop 程序集的元数据，目标方法必须存在，且没写参数类型时不能有重载（否则运行时 Ambiguous match，PatchAll 中断）----
{
    var dll = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../dev/interop/Assembly-CSharp.dll"));
    var loaderDir = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../loader"));
    if (!File.Exists(dll)) Console.WriteLine("skip Harmony 补丁目标核对：没有 " + dll);
    else
    {
        using var fs = File.OpenRead(dll);
        using var pe = new System.Reflection.PortableExecutable.PEReader(fs);
        var md = System.Reflection.Metadata.PEReaderExtensions.GetMetadataReader(pe);
        var methods = new Dictionary<string, Dictionary<string, int>>();     // 类型全名 -> 方法名 -> 个数
        foreach (var h in md.TypeDefinitions)
        {
            var t = md.GetTypeDefinition(h);
            var full = (md.GetString(t.Namespace) is { Length: > 0 } ns ? ns + "." : "") + md.GetString(t.Name);
            if (t.GetDeclaringType().IsNil == false) continue;
            var d = new Dictionary<string, int>();
            foreach (var mh in t.GetMethods()) { var n = md.GetString(md.GetMethodDefinition(mh).Name); d[n] = d.GetValueOrDefault(n) + 1; }
            methods[full] = d;
        }

        var re = new System.Text.RegularExpressions.Regex(@"\[HarmonyPatch\(typeof\(([\w\.]+)\),\s*(?:""(\w+)""|nameof\(([\w\.]+)\))\s*(,[^\]]*)?\)\]");
        var bad = new List<string>(); var seen = 0;
        var devDir = Path.GetFullPath(Path.Combine(loaderDir, "../devconsole"));
        foreach (var f in Directory.GetFiles(loaderDir, "*.cs").Concat(Directory.GetFiles(devDir, "*.cs")))
            foreach (System.Text.RegularExpressions.Match m in re.Matches(File.ReadAllText(f)))
            {
                var type = m.Groups[1].Value;
                var name = m.Groups[2].Success ? m.Groups[2].Value : m.Groups[3].Value.Split('.').Last();
                var tail = m.Groups[4].Value;
                if (tail.Contains("MethodType")) continue;
                seen++;
                var where = Path.GetFileName(f) + ": " + type + "." + name;
                var key = methods.ContainsKey(type) ? type : methods.Keys.FirstOrDefault(k => k.EndsWith("." + type, StringComparison.Ordinal));   // 源码里靠 using 省略了命名空间
                if (key == null || !methods.TryGetValue(key, out var d)) { bad.Add(where + "（程序集里没有这个类型）"); continue; }
                if (!d.TryGetValue(name, out var n)) { bad.Add(where + "（没有这个方法）"); continue; }
                if (n > 1 && !tail.Contains("typeof(")) bad.Add(where + $"（有 {n} 个重载却没写参数类型）");
            }

        Check($"Harmony 补丁目标存在且不歧义（核对 {seen} 个）", bad.Count == 0, "\n  " + string.Join("\n  ", bad));
    }
}

// ---- 被裁剪方法：插件 dll 引用的 Unity / Il2Cpp 系统库方法必须在游戏实际保留的方法（dump.cs）里有对应重载 ----
{
    var modkitDir = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
    var dumpPath = Path.Combine(modkitDir, "dev/build/stubs/work/dump/dump.cs");
    if (!File.Exists(dumpPath)) Console.WriteLine("skip 被裁剪方法检查：没有 " + dumpPath + "（Il2CppDumper 的输出）");
    else
    {
        var dump = StrippedCheck.LoadDump(dumpPath);
        var interopDir = Path.Combine(modkitDir, "dev/interop");
        Check("dump.cs 可解析（Physics.SphereCastAll 在、CapsuleCastAll 不在）", dump.TryGetValue("UnityEngine.Physics", out var phys) &&
              phys.Any(m => m.Name == "SphereCastAll") && !phys.Any(m => m.Name == "CapsuleCastAll"));
        var capsule = new StrippedCheck.Ref { Assembly = "UnityEngine.PhysicsModule", Type = "UnityEngine.Physics", InteropNs = "UnityEngine", InteropName = "Physics", Name = "CapsuleCastAll",
                                             Params = new[] { "Vector3", "Vector3", "float", "Vector3", "float", "int", "QueryTriggerInteraction" } };
        var sphere = new StrippedCheck.Ref { Assembly = "UnityEngine.PhysicsModule", Type = "UnityEngine.Physics", InteropNs = "UnityEngine", InteropName = "Physics", Name = "SphereCastAll",
                                            Params = new[] { "Vector3", "float", "Vector3", "float", "int", "QueryTriggerInteraction" } };
        Check("被裁剪方法检查：实机出过的 Physics.CapsuleCastAll 认得出是必抛的桩，SphereCastAll 在游戏里", !StrippedCheck.Exists(dump, capsule, out _) &&
              StrippedCheck.IsUnstripStub(interopDir, capsule) && StrippedCheck.Exists(dump, sphere, out _));
        Check("被裁剪方法检查：游戏里的静态字段（Camera.onPreCull）按字段访问算在", StrippedCheck.Exists(dump, new StrippedCheck.Ref { Assembly = "UnityEngine.CoreModule", Type = "UnityEngine.Camera",
              InteropNs = "UnityEngine", InteropName = "Camera", Name = "get_onPreCull", Params = Array.Empty<string>() }, out _));
        foreach (var (dir, dllRel) in new[] { ("loader", "out/plugins/GFMod.Loader/GFMod.Loader.dll"), ("devconsole", "out/plugins/GFMod.DevConsole/GFMod.DevConsole.dll") })
        {
            var srcDir = Path.Combine(modkitDir, dir);
            var dll = Path.Combine(srcDir, dllRel);
            if (!File.Exists(dll)) { Console.WriteLine($"skip 被裁剪方法检查 {dir}：没有 {dll}（先跑 {dir}/build.sh）"); continue; }
            var sources = Directory.GetFiles(srcDir, "*.cs");
            var newest = sources.Max(f => File.GetLastWriteTimeUtc(f));
            Check($"被裁剪方法检查 {dir}：dll 不比源码旧（先跑 {dir}/build.sh）", File.GetLastWriteTimeUtc(dll) >= newest, $"dll {File.GetLastWriteTimeUtc(dll):u} < 源码 {newest:u}");
            var refs = StrippedCheck.Refs(dll, StrippedCheck.IsEngineAssembly);
            var bad = new List<string>();
            var unstripped = new List<string>();
            foreach (var r in refs)
            {
                if (StrippedCheck.Exists(dump, r, out var why) || StrippedCheck.InteropHelper(r) != null) continue;
                var where = string.Join(", ", StrippedCheck.Locate(sources, r).DefaultIfEmpty("?"));
                if (StrippedCheck.IsUnstripStub(interopDir, r)) bad.Add($"{r}：{why}，interop 里是补不回来的桩（调用必抛 Method unstripping failed）；源码 {where}");
                else if (!StrippedAllow.Reviewed.ContainsKey(r.ToString())) bad.Add($"{r}：{why}；interop 自己补回了，但没核对过（核对后写进 StrippedAllow.Reviewed 并注明理由）；源码 {where}");
                else unstripped.Add(r.ToString());
            }

            Check($"被裁剪方法检查 {dir}：引用的 {refs.Count} 个引擎方法都在游戏里，或已核对过", bad.Count == 0, "\n  " + string.Join("\n  ", bad.Distinct()));
            if (unstripped.Count > 0) Console.WriteLine($"     （{dir} 用到 {unstripped.Distinct().Count()} 个游戏里裁掉、interop 补回且已核对的：{string.Join("; ", unstripped.Distinct())}）");
        }
    }
}

// ---- il2cpp 委托：Il2CppSystem.Delegate.Combine / Remove 返回的是 Il2CppSystem.Delegate 包装对象，C# 强转成具体委托类型必抛 InvalidCastException
//      （实机第一轮：俯视镜头的 Camera.onPreCull 挂不上）。要写 .Cast<T>()（按 il2cpp 对象的真实类型重新包装） ----
{
    var modkitDir = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
    var castRe = new System.Text.RegularExpressions.Regex(@"\(\s*[\w\.]+\s*\)\s*Il2CppSystem\.Delegate\.(Combine|Remove|RemoveAll)\s*\(");
    var hits = new List<string>();
    foreach (var dir in new[] { "loader", "devconsole" })
        foreach (var f in Directory.GetFiles(Path.Combine(modkitDir, dir), "*.cs"))
        {
            var lines = File.ReadAllLines(f);
            for (var i = 0; i < lines.Length; i++)
                if (castRe.IsMatch(lines[i])) hits.Add($"{dir}/{Path.GetFileName(f)}:{i + 1}");
        }
    Check("il2cpp 委托合并的结果用 .Cast<T>() 而不是 C# 强转", hits.Count == 0, string.Join(", ", hits));
    Check("il2cpp 委托强转的检查认得出实机出过的写法", castRe.IsMatch("Camera.onPreCull = (Camera.CameraCallback)Il2CppSystem.Delegate.Combine(Camera.onPreCull, cb);"));
}

failures += WorkshopTests.Run(NewRoot);
failures += MarketTests.Run(NewRoot);
failures += StateTests.Run(NewRoot);
failures += InitSafetyTests.Run();
failures += FireTests.Run(NewRoot);
failures += MonsterSkillTests.Run(NewRoot);
failures += MonsterModelTests.Run(NewRoot);
failures += CrosshairTests.Run(NewRoot);
failures += ChargeTimelineTests.Run();
failures += UiTests.Run();
failures += CsharpTests.Run(NewRoot);
failures += OrderOverlapTests.Run(NewRoot);
failures += NodeObjectsTests.Run();
failures += LangTests.Run(NewRoot);
failures += VersionTests.Run(NewRoot);
failures += OwnedTests.Run();
failures += HandAnimTests.Run(NewRoot);
failures += PresentTests.Run();
failures += TimeoutTests.Run(NewRoot);
failures += AudioTests.Run(NewRoot);

// ---- 结算页：结束在 mod 幕时的文字（ActLayers.SettleText）----
{
    Check("结算文字：中文 / 英文 / Boss", ActLayers.SettleText("试炼之幕", 2, 3, 2, "SimpleCN", "龙陵墓穴-入口") == "试炼之幕 · 第 2 关" && ActLayers.SettleText("Trial", 2, 3, 2, "English", "x") == "Trial · Stage 2" &&
          ActLayers.SettleText("Trial", 3, 3, 4, "English", "x") == "Trial · Boss");
    Check("结算文字：保留原文字末尾的 [周目] 后缀", ActLayers.SettleText("试炼之幕", 2, 3, 2, "SimpleCN", "龙陵墓穴[二周目]") == "试炼之幕 · 第 2 关[二周目]" && ActLayers.SettleText("Trial", 1, 3, 2, "English", "Tomb[Cycle 2]") == "Trial · Stage 1[Cycle 2]");
    Check("结算文字：方括号在开头 / 没有收尾 -> 不当后缀", ActLayers.SettleText("Trial", 1, 3, 2, "English", "[x]") == "Trial · Stage 1" && ActLayers.SettleText("Trial", 1, 3, 2, "English", "Tomb[x") == "Trial · Stage 1");
    Check("结算文字：准备关 / 隐藏关只写幕名；没有幕名不替换", ActLayers.SettleText("Trial", 0, 3, 1, "English", "x") == "Trial" && ActLayers.SettleText("Trial", 1, 3, 3, "English", "x") == "Trial" &&
          ActLayers.SettleText("", 1, 3, 2, "English", "x") == null && ActLayers.SettleText(null, 1, 3, 2, "English", "x") == null);
    // 何时替换、取哪个名字：幕名按当前语言 -> English -> SimpleCN -> 幕标识
    const string rep = "{\"act_layers\":{\"layer_count\":3,\"layers\":{\"1\":{\"mod\":false,\"orig\":1},\"2\":{\"mod\":true,\"id\":\"trial\",\"name\":{\"English\":\"Trial\",\"SimpleCN\":\"试炼之幕\"},\"like\":1,\"orig\":1},\"3\":{\"mod\":false,\"orig\":2}}}}";
    ActLayers.Set(ActLayers.Parse(System.Text.Json.JsonDocument.Parse(rep).RootElement, out var cnt), cnt);
    Check("何时替换：真实层号是 mod 幕才有名字（顺延的原版幕 / 原版幕返回 null）", ActLayers.NameOf(2, "SimpleCN") == "试炼之幕" && ActLayers.NameOf(3, "SimpleCN") == null && ActLayers.NameOf(1, "SimpleCN") == null);
    Check("语言回退：德语没有 -> English", ActLayers.SettleText(ActLayers.NameOf(2, "German"), 2, 3, 2, "German", "x") == "Trial · Stage 2");
    ActLayers.Set(null, 0);
    Check("没有幕声明：不替换", ActLayers.NameOf(2, "SimpleCN") == null && ActLayers.SettleText(ActLayers.NameOf(2, "SimpleCN"), 2, 3, 2, "SimpleCN", "x") == null);
}

Console.WriteLine(failures == 0 ? "ALL PASSED" : $"{failures} FAILED");
return failures == 0 ? 0 : 1;
