// 控制台打开时屏蔽游戏的键盘 / 鼠标视角输入：跳过游戏输入管理器的按键分发和鼠标视角更新（鼠标指针另由 CursorManager 的原因表解锁并显示，见 DevPanel）。
// 关掉后下一帧游戏按自己的方式重新读键，不会留下"卡住的键"。
using HarmonyLib;

namespace GFMod.DevConsole;

[HarmonyPatch(typeof(DYInput.DYInputManager), "KeyFunUpdate")]
static class BlockKeyFunUpdate
{
    static bool Prefix() => !DevPanel.Open;
}

[HarmonyPatch(typeof(MouseLook), "Update")]
static class BlockMouseLookUpdate
{
    static bool Prefix() => !DevPanel.Open;
}
