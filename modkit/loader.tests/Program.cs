// ModScanner 的离线测试：dotnet run，全部通过退出码 0。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using GFMod.Loader;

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

string W(int sid) => $"{{\"sid\":{sid},\"base\":1002,\"name\":{{\"English\":\"g\"}},\"desc\":{{}}}}";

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
    Check("坏的 mod.json", !r.Ok && r.Error.Contains("bad"), r.Error);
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
    File.WriteAllText(Path.Combine(d, "client.json"),
        "{\"attacks\":[{\"sid\":9050,\"base\":9404,\"name\":{\"English\":\"b\"}}]," +
        "\"weapons\":[{\"sid\":1902,\"base\":1002,\"name\":{},\"desc\":{}," +
        "\"skills\":{\"1\":{\"skill\":9050,\"trigger\":null},\"0\":{\"skill\":9050,\"trigger\":\"TRIGGER_SINGLE\"}}}]}");
    var r = ModScanner.Scan(root);
    var w = r.Ok ? r.Mods[0].Weapons[0] : null;
    Check("读取技能与武器攻击槽", r.Ok && r.Mods[0].Attacks.Count == 1 && r.Mods[0].Attacks[0].Base == 9404 &&
          w.Skills.Count == 2 && w.Skills[0].Trigger == "TRIGGER_SINGLE" && w.Skills[1].Trigger == null && w.Skills[1].Skill == 9050, r.Error);
}
{
    string A(int sid) => $"{{\"attacks\":[{{\"sid\":{sid},\"base\":9404,\"name\":{{}}}}],\"weapons\":[]}}";
    var root = NewRoot();
    foreach (var id in new[] { "a", "b" })
    {
        var d = Path.Combine(root, id); Directory.CreateDirectory(d);
        File.WriteAllText(Path.Combine(d, "mod.json"), $"{{\"id\":\"{id}\",\"version\":\"1\"}}");
        File.WriteAllText(Path.Combine(d, "client.json"), A(9050));
    }
    var r = ModScanner.Scan(root);
    Check("跨 mod 技能 SID 冲突", !r.Ok && r.Error.Contains("9050") && r.Error.Contains("'a'") && r.Error.Contains("'b'"), r.Error);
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

{
    var root = NewRoot(); var d = Path.Combine(root, "m"); Directory.CreateDirectory(d);
    File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\"}");
    File.WriteAllText(Path.Combine(d, "client.json"),
        "{\"attacks\":[],\"patches\":[],\"weapons\":[" +
        "{\"sid\":1903,\"base\":1002,\"name\":{},\"desc\":{},\"skills\":{},\"effects\":null,\"model\":{\"motion\":1002,\"icon\":\"a/icon.png\"," +
        "\"materials\":{\"1002\":{\"_MainTex\":{\"file\":\"a/c.png\",\"srgb\":true},\"_MetallicGlossMap\":{\"file\":\"a/s.png\",\"srgb\":false}}}}}," +
        "{\"sid\":1904,\"base\":1002,\"name\":{},\"desc\":{},\"skills\":{},\"effects\":null,\"model\":null}]}");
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
    Check("同 SID / 10 的怪物可以共存（沿用各自 base 的 DataSID）", r3.Ok, r3.Error);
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

    // 加载界面：原版 6 个节点（准备关 + 4 小关 + Boss），服务端关数 5；插入后服务端关数 6
    Check("原版：节点数 = 关数+1 -> 不动", LevelProgress.PlanNodes(null, 6, 5).Extra == 0 && LevelProgress.PlanNodes(l1, 6, 5).Extra == 0 && LevelProgress.PlanNodes(l1, 7, 6).Extra == 0);
    Check("插入后：6 个节点 + 服务端关数 6 -> 补 1 个", LevelProgress.PlanNodes(l1, 6, 6) == (1, "补节点"));
    Check("对不上不动：差 2 / 差负数 / 节点太少", LevelProgress.PlanNodes(l1, 6, 7).Extra == 0 && LevelProgress.PlanNodes(l1, 8, 6).Extra == 0 && LevelProgress.PlanNodes(l1, 2, 1).Extra == 0);
    Check("没有这一幕的回报 -> 不动", LevelProgress.PlanNodes(LevelProgress.For(2), 6, 6).Extra == 0);

    // 位置：lay_1 的现有节点 x（准备关 368，小关 544..1055，Boss 1234）
    var xs = new float[] { 368, 544, 715, 885, 1055, 1234 };
    var r = LevelProgress.Spread(xs, 1);
    Check("位置：节点数 +1，准备关与 Boss 不动", r.Length == 7 && r[0] == 368 && r[6] == 1234);
    Check("位置：小关等距，首尾不变（总长度不变）", r[1] == 544 && r[5] == 1055 && Math.Abs((r[2] - r[1]) - (r[3] - r[2])) < 0.01f && Math.Abs((r[4] - r[3]) - (r[5] - r[4])) < 0.01f && r[1] < r[2] && r[4] < r[5]);
    Check("位置：补 0 个等于原样", LevelProgress.Spread(new float[] { 31, 292, 545, 800, 1064 }, 0).SequenceEqual(new float[] { 31, 292, 545, 800, 1064 }) );
    var two = LevelProgress.Spread(new float[] { 31, 292, 545, 800, 1064 }, 2);
    Check("位置：补 2 个，小关 5 个等距且不越过 Boss", two.Length == 7 && two[1] == 292 && two[5] == 800 && two[6] == 1064 && two[5] < two[6]);
    var single = LevelProgress.Spread(new float[] { 0, 100, 400 }, 1);
    Check("位置：只有一个小关时在它与 Boss 之间等分", single.Length == 4 && single[1] == 100 && single[2] == 250 && single[3] == 400);

    // 高亮位置：服务端 CurLevel 已是插入后的编号，节点序号与它一一对应；补完节点后每个编号都有节点
    var nodesAfter = 6 + LevelProgress.PlanNodes(l1, 6, 6).Extra;
    Check("高亮：补完后 准备关 0 .. Boss 6 每个 CurLevel 都有节点", nodesAfter == 7 && Enumerable.Range(0, 7).All(cur => cur < nodesAfter));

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

// ---- 加载界面进度条背景图（图里自带图标；列计数来自游戏里导出的 bar_bg_loading_shenhe* 六张图）----
{
    var cols = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, int[]>>(File.ReadAllText(Path.Combine(Directory.GetCurrentDirectory(), "fixtures", "loading_bar_columns.json")));
    // (图名, 对应预制体的节点数, 图里的图标数, Boss 是否画在图里)
    var cases = new (string, int, int, bool)[] { ("bar_bg_loading_shenhe0", 6, 6, true), ("bar_bg_loading_shenhe1", 6, 5, false), ("bar_bg_loading_shenhe2_0", 5, 5, true),
                                                 ("bar_bg_loading_shenhe3", 5, 4, false), ("bar_bg_loading_shenhe3_0", 5, 5, true), ("bar_bg_loading_shenhe4", 4, 3, false) };
    foreach (var (name, nodes, icons, boss) in cases)
    {
        var found = LevelProgress.FindIcons(cols[name], nodes);
        Check($"背景图 {name}：{icons} 个图标，Boss{(boss ? "" : "不")}在图里", found != null && found.Segs.Count == icons && found.BossBaked == boss && found.NormalCount == nodes - 2);
        Check($"背景图 {name}：节点数对不上时不认", LevelProgress.FindIcons(cols[name], nodes + 2) == null);
    }

    var shenhe0 = cols["bar_bg_loading_shenhe0"];
    Check("背景图 shenhe0：图标中心与导出的图一致", LevelProgress.FindIcons(shenhe0, 6).Segs.Select(sg => (sg.Start + sg.End) / 2).SequenceEqual(new[] { 25, 202, 372, 543, 714, 892 }));

    // 用列计数造一张位图（每列从中间往两边填 counts 个像素），重画后再找图标
    uint[] Bitmap(int[] c, int h)
    {
        var px = new uint[c.Length * h];
        for (var x = 0; x < c.Length; x++)
            for (var k = 0; k < c[x]; k++) px[((h - c[x]) / 2 + k) * c.Length + x] = 0xFF000000u | (uint)(x * 7 + 1);
        return px;
    }
    var w0 = shenhe0.Length; const int h0 = 59;
    var src = Bitmap(shenhe0, h0);
    Check("位图往返：列计数一致", LevelProgress.ColumnCounts(src, w0, h0).SequenceEqual(shenhe0));
    var icons0 = LevelProgress.FindIcons(shenhe0, 6);
    var dst = LevelProgress.Recompose(src, w0, h0, icons0, 1);
    var cnt = LevelProgress.ColumnCounts(dst, w0, h0);
    var again = LevelProgress.FindIcons(cnt, 7);
    Check("重画：图尺寸不变，图标数 +1 且仍认得出（准备关 + 5 小关 + Boss）", dst.Length == src.Length && again != null && again.Segs.Count == 7 && again.BossBaked && again.NormalCount == 5);
    var mid = again.Segs.Select(sg => (sg.Start + sg.End) / 2f).ToArray();
    Check("重画：准备关与 Boss 图标原位", again.Segs[0] == icons0.Segs[0] && again.Segs[6] == icons0.Segs[5]);
    Check("重画：小关图标首尾原位、中间等距", Math.Abs(mid[1] - 202) <= 1 && Math.Abs(mid[5] - 714) <= 1 && Math.Abs((mid[2] - mid[1]) - (mid[3] - mid[2])) <= 1.5f && Math.Abs((mid[4] - mid[3]) - (mid[5] - mid[4])) <= 1.5f);
    var tile = Enumerable.Range(icons0.Segs[1].Start, icons0.Segs[1].End - icons0.Segs[1].Start + 1).Select(x => src[(h0 / 2) * w0 + x]).ToArray();
    var placed = Enumerable.Range(again.Segs[3].Start, again.Segs[3].End - again.Segs[3].Start + 1).Select(x => dst[(h0 / 2) * w0 + x]).ToArray();
    Check("重画：贴回去的小关图标像素取自原来的小关图标", placed.SequenceEqual(tile));
    Check("重画：新图标之间是连线（与原连线列同形）", cnt[800] == shenhe0[100] && cnt[120] == shenhe0[100] && cnt[260] == shenhe0[100]);

    // Boss 不画在图里（shenhe1）：整条线铺到右端，小关 +1
    var shenhe1 = cols["bar_bg_loading_shenhe1"];
    var src1 = Bitmap(shenhe1, h0); var ic1 = LevelProgress.FindIcons(shenhe1, 6);
    var cnt1 = LevelProgress.ColumnCounts(LevelProgress.Recompose(src1, shenhe1.Length, h0, ic1, 1), shenhe1.Length, h0);
    var again1 = LevelProgress.FindIcons(cnt1, 7);
    Check("重画（Boss 不在图里）：图标 5 -> 6，仍不含 Boss", again1 != null && again1.Segs.Count == 6 && !again1.BossBaked && again1.NormalCount == 5);
    Check("EvenCenters：首尾固定、等距", LevelProgress.EvenCenters(10, 50, 5).SequenceEqual(new float[] { 10, 20, 30, 40, 50 }) && LevelProgress.EvenCenters(7, 9, 1).Single() == 7);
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

Console.WriteLine(failures == 0 ? "ALL PASSED" : $"{failures} FAILED");
return failures == 0 ? 0 : 1;
