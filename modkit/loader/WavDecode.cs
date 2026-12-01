// mod 自带声音的 WAV 解码（纯托管，离线可测）。规则与 SDK 的构建期核对 gfmod_sdk/wav.py 同一套（界限取 Spec.Sound，权威来源 skillspec.WAV_*），
// 两层用同一组样本 sdk/tests/data/wav_vectors.json 核对：同一个文件要么都能用（声道 / 采样率 / 帧数相同），要么给同一个错误代号（loader.tests AudioTests）。
// 游戏没有打包 UnityWebRequestAudioModule，运行时只能自己解 WAV（docs/research/custom_audio.md 2.2 / 2.3）；解出的交错浮点交给 AudioClip.Create + SetData（ModAudio.Clip）。
using System;

namespace GFMod.Loader;

public sealed class WavInfo
{
    public int Channels, Rate, Bits, Frames, DataOffset;
    public bool Float;
    public double Seconds => Frames / (double)Rate;
}

public static class WavDecode
{
    const int FormatPcm = 1, FormatFloat = 3, FormatExtensible = 0xFFFE;

    /// <summary>
    ///     读文件头。不能用时返回 null，error 是错误代号（与 wav.py 的 ERRORS 同一组：not-riff / not-wave / no-fmt / no-data / truncated / format /
    ///     channels / rate / empty / too-long）。块按 RIFF 规则逐个走（奇数长度的块后有一个填充字节），fmt / data 先后不限，其余块跳过；判断顺序与 wav.py 相同。
    /// </summary>
    public static WavInfo Parse(byte[] b, out string error)
    {
        error = null;
        if (b.Length < 12 || !Tag(b, 0, "RIFF")) return Fail("not-riff", out error);
        if (!Tag(b, 8, "WAVE")) return Fail("not-wave", out error);
        long fmtAt = -1, fmtLen = 0, dataAt = -1, dataLen = 0;
        long pos = 12;
        while (pos + 8 <= b.Length)
        {
            long size = U32(b, pos + 4);
            var start = pos + 8;
            if (start + size > b.Length) return Fail("truncated", out error);
            if (Tag(b, pos, "fmt ") && fmtAt < 0) (fmtAt, fmtLen) = (start, size);
            else if (Tag(b, pos, "data") && dataAt < 0) (dataAt, dataLen) = (start, size);
            pos = start + size + (size & 1);
        }

        if (fmtAt < 0) return Fail("no-fmt", out error);
        if (dataAt < 0) return Fail("no-data", out error);
        if (fmtLen < 16) return Fail("format", out error);
        int tag = U16(b, fmtAt), channels = U16(b, fmtAt + 2), align = U16(b, fmtAt + 12), bits = U16(b, fmtAt + 14);
        long rate = U32(b, fmtAt + 4);
        if (tag == FormatExtensible)
        {
            if (fmtLen < 26) return Fail("format", out error);      // cbSize + validBits + channelMask + 子格式 GUID 的前两字节
            tag = U16(b, fmtAt + 24);
        }

        bool isFloat;
        int[] okBits;
        if (tag == FormatPcm) (isFloat, okBits) = (false, Spec.Sound.WavPcmBits);
        else if (tag == FormatFloat) (isFloat, okBits) = (true, Spec.Sound.WavFloatBits);
        else return Fail("format", out error);
        if (Array.IndexOf(okBits, bits) < 0) return Fail("format", out error);
        if (Array.IndexOf(Spec.Sound.WavChannels, channels) < 0) return Fail("channels", out error);
        if (align != channels * bits / 8) return Fail("format", out error);
        if (rate < Spec.Sound.WavRateMin || rate > Spec.Sound.WavRateMax) return Fail("rate", out error);
        var frames = dataLen / align;
        if (frames == 0) return Fail("empty", out error);
        if (frames / (double)rate > Spec.Sound.WavMaxSeconds) return Fail("too-long", out error);
        return new WavInfo { Channels = channels, Rate = (int)rate, Bits = bits, Float = isFloat, Frames = (int)frames, DataOffset = (int)dataAt };
    }

    /// <summary>交错的浮点采样（帧数 × 声道数）：8 位无符号 (x - 128) / 128，16 / 24 / 32 位有符号小端 x / 2^(位数 - 1)，32 位浮点原样。</summary>
    public static float[] Samples(byte[] b, WavInfo w)
    {
        var n = w.Frames * w.Channels;
        var o = new float[n];
        var step = w.Bits / 8;
        var p = w.DataOffset;
        for (var i = 0; i < n; i++, p += step)
            o[i] = w.Float ? BitConverter.ToSingle(b, p) : w.Bits switch
            {
                8 => (b[p] - 128) / 128f,
                16 => (short)(b[p] | (b[p + 1] << 8)) / 32768f,
                24 => (((b[p] | (b[p + 1] << 8) | (b[p + 2] << 16)) << 8) >> 8) / 8388608f,
                _ => (int)(b[p] | (b[p + 1] << 8) | (b[p + 2] << 16) | (b[p + 3] << 24)) / 2147483648f,
            };
        return o;
    }

    static WavInfo Fail(string code, out string error)
    {
        error = code;
        return null;
    }

    static bool Tag(byte[] b, long at, string tag) =>
        at + 4 <= b.Length && b[at] == tag[0] && b[at + 1] == tag[1] && b[at + 2] == tag[2] && b[at + 3] == tag[3];

    static int U16(byte[] b, long at) => b[at] | (b[at + 1] << 8);

    static long U32(byte[] b, long at) => (uint)(b[at] | (b[at + 1] << 8) | (b[at + 2] << 16) | (b[at + 3] << 24));
}
