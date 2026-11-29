// 被裁剪方法检查的核对清单：游戏里没有、但 interop 自己补回来了（方法体不是"Method unstripping failed"桩）且核对过的调用，逐条写理由。
// 新出现的"游戏里没有"的调用不在这里就会让测试失败，逼着人去看一眼；补不回来的桩（必抛）不能加进来。
// 能换成游戏里保留的写法就换（LineRenderer.loop、CanvasGroup.interactable、LightmapSettings 等已换掉），换不了的才留在这里。
using System.Collections.Generic;

static class StrippedAllow
{
    const string MeshOk = "GfMesh 读蒙皮网格的权重；实机日志\"模型 50011：… 的蒙皮网格 monster_body_2002_11 已替换\"证明补回的写法可用（结构体字段写入）";

    public static readonly Dictionary<string, string> Reviewed = new()
    {
        ["UnityEngine.BoneWeight.set_weight0(float)"] = MeshOk,
        ["UnityEngine.BoneWeight.set_weight1(float)"] = MeshOk,
        ["UnityEngine.BoneWeight.set_weight2(float)"] = MeshOk,
        ["UnityEngine.BoneWeight.set_weight3(float)"] = MeshOk,
        ["UnityEngine.SkinnedMeshRenderer.set_localBounds(Bounds)"] = "Looks.ReplaceMeshes 里在\"蒙皮网格 … 已替换\"那行日志之前执行，实机走通",
        ["UnityEngine.Material.GetTexturePropertyNames()"] = "Looks.ReplaceTextures；实机日志\"模型 50011（动作模板 2101）：替换贴图 5 处\"走通",
        // 下面四个是怪物自带动画的覆盖（Looks.ApplyAnimations）：游戏里 AnimatorOverrideController 只剩一个内部回调，没有可替代的保留写法。
        // 补回走的是 icall；示例模型没有自带动画，这条路径还没实机走到——出错时 ApplyAnimations 自己 catch 并记"覆盖动画控制器 … 失败"。
        ["UnityEngine.AnimatorOverrideController.get_runtimeAnimatorController()"] = "无保留替代；未实机验证（见上），失败有 catch 与日志",
        ["UnityEngine.AnimatorOverrideController.set_runtimeAnimatorController(RuntimeAnimatorController)"] = "同上",
        ["UnityEngine.AnimatorOverrideController.get_Item(AnimationClip)"] = "同上",
        ["UnityEngine.AnimatorOverrideController.set_Item(AnimationClip, AnimationClip)"] = "同上",
    };
}
