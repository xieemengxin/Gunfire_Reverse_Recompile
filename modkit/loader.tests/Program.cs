// ModScanner 的离线测试：dotnet run，全部通过退出码 0。
using System;
using System.Collections.Generic;
using System.IO;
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
    Check("读取怪物与关卡声明", r.Ok && m.Monsters.Count == 2 && m.Monsters[0].Sid == 40011 && m.Monsters[0].DataSid == 4001 &&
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
    var r2 = Two(M("a", 40011), M("b", 40012));
    Check("跨 mod 怪物 DataSID 冲突", !r2.Ok && r2.Error.Contains("DataSID 4001"), r2.Error);
    var r3 = Two(M("a", 40011), M("b", 40021));
    Check("不同 DataSID 的怪物可以共存", r3.Ok, r3.Error);
    var r4 = Two("{\"id\":\"a\",\"version\":\"1\"}|" + L(8100101), "{\"id\":\"b\",\"version\":\"1\"}|" + L(8100101));
    Check("跨 mod 关 id 冲突", !r4.Ok && r4.Error.Contains("8100101"), r4.Error);
}

Console.WriteLine(failures == 0 ? "ALL PASSED" : $"{failures} FAILED");
return failures == 0 ? 0 : 1;
