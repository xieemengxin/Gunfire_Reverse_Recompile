// 包归属执行纯模型反例；游戏胶水只做源码接线守门，不冒充 Unity 实机生命周期验证。
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;
using GFMod.Loader;

static class HandRigHooksTests
{
    static string Part(string source,string start,string end)
    {
        var a=source.IndexOf(start,StringComparison.Ordinal);
        var b=source.IndexOf(end,a+start.Length,StringComparison.Ordinal);
        return source.Substring(a,b-a);
    }
    static bool Before(string source,string a,string b)
    {
        var x=source.IndexOf(a,StringComparison.Ordinal);var y=source.IndexOf(b,StringComparison.Ordinal);
        return x>=0 && y>x;
    }
    public static int Run()
    {
        var failures=0;
        void Check(string name,bool ok) { Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 手骨接线：{name}");if(!ok)failures++; }
        var modkit=Path.GetFullPath(Path.Combine(AppContext.BaseDirectory,"../../../.."));
        var path=Path.Combine(modkit,"assets/tests/data/hand_pose_vectors.json");
        var resource=new JsonObject { ["prefab"]="rig",["profile"]=JsonNode.Parse(File.ReadAllText(path))["profile"].DeepClone() };
        var bundles=new JsonArray {
            new JsonObject { ["file"]="base.bundle",["prefabs"]=new JsonObject { ["hand"]="base_hand",["teammate"]="body" } },
            new JsonObject { ["file"]="custom.bundle",["optional"]=true,["prefabs"]=new JsonObject { ["hand"]="custom_hand" },["hand_rig"]=resource },
            new JsonObject { ["file"]="custom.bundle",["optional"]=true,["prefabs"]=new JsonObject { ["body"]="display" } }
        };
        using var doc=JsonDocument.Parse(new JsonObject { ["bundles"]=bundles }.ToJsonString());
        var model=HeroModelSpec.Read(doc.RootElement,"unused");
        Check("可选自定义手包缺失时，角色和 rig 一起回到基础条目",model.Sources(_=>false)["hand"].HandRig==null && model.Resolve(_=>false)["hand"].Prefab=="base_hand");
        Check("同文件 body 条目不能抢走 hand 的骨架拥有者",model.Sources(_=>true)["hand"].RigPrefab=="rig" && model.Sources(_=>true)["body"].HandRig==null);
        var runtime=File.ReadAllText(Path.Combine(modkit,"loader/HandRigRuntime.cs"));
        var war=File.ReadAllText(Path.Combine(modkit,"loader/HeroWar.cs"));
        var dump=StrippedCheck.LoadDump(Path.Combine(modkit,"dev/build/stubs/work/dump/dump.cs"))["HeroHandSkinCtrl"];
        Check("Init 明确无参数，ChangeHandSkin 明确五参数，与 dump 一致",dump.Any(m=>m.Name=="Init" && m.Params.Length==0) &&
            dump.Any(m=>m.Name=="ChangeHandSkin" && m.Params.Length==5) && runtime.Contains("typeof(Il2CppReferenceArray<Transform>)") && runtime.Contains("\"Init\", new Type[] { }"));
        var begin=Part(war,"public static void Begin(","public static void End(");
        var end=Part(war,"public static void End(","public static void DiagSlots(");
        Check("换英雄引用前清理旧 rig",Before(begin,"HandRigRuntime.Clear","Active = FindMod"));
        Check("离局清理早于丢掉英雄引用",Before(end,"HandRigRuntime.Clear","Active = null"));
        var restore=Part(runtime,"public void Restore()","sealed class Binding");
        Check("显式恢复网格、骨表、材质三项原值",new[]{"Target.sharedMesh = Mesh","Target.bones = Bones","Target.sharedMaterials = Materials"}.All(restore.Contains));
        var dispose=Part(runtime,"public void Dispose()","static readonly");
        Check("资源拥有者先恢复 renderer，再销毁克隆",dispose.IndexOf("skin.Restore()",StringComparison.Ordinal)>=0 && dispose.IndexOf("skin.Restore()",StringComparison.Ordinal)<dispose.IndexOf("Object.Destroy(Clone)",StringComparison.Ordinal));
        Check("挂手共用技能手实例材质",runtime.Contains("target.sharedMaterials = sourceSkin.materials"));
        Check("LateUpdate 接入解算器",File.ReadAllText(Path.Combine(modkit,"loader/SkillInput.cs")).Contains("HandRigRuntime.Tick()"));
        Check("Init 后确定性重挂持久手",Part(runtime,"static class HandRigInitPatch", "\n}").Contains("HandRigRuntime.PersistentHands()"));
        return failures;
    }
}
