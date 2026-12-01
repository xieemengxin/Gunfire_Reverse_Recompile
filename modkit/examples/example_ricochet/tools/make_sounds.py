"""生成示例的声音（只用标准库合成，不含任何外部素材）：光球射线的枪口"嗞"声 = 1400 Hz 指数滑到 380 Hz 的正弦（叠一点二次谐波），3 毫秒起音、指数衰减，0.22 秒。
16 位单声道 44.1 kHz WAV。运行：python3 modkit/examples/example_ricochet/tools/make_sounds.py（输出到 ../sounds/，已入库，改了参数再跑）。"""
import math
import os
import struct
import wave

RATE = 44100
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sounds")


def zap(seconds=0.22, f0=1400.0, f1=380.0, peak=0.5):
    n = int(RATE * seconds)
    phase = 0.0
    out = []
    for i in range(n):
        t = i / RATE
        f = f0 * (f1 / f0) ** (t / seconds)            # 指数滑音
        phase += 2 * math.pi * f / RATE
        env = min(1.0, t / 0.003) * math.exp(-t / (seconds * 0.35))
        x = (math.sin(phase) + 0.3 * math.sin(2 * phase)) / 1.3
        out.append(int(round(max(-1.0, min(1.0, peak * env * x)) * 32767)))
    return out


def write(name, samples):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(struct.pack("<%dh" % len(samples), *samples))
    print("已写 %s（%.2f 秒）" % (os.path.normpath(path), len(samples) / RATE))


if __name__ == "__main__":
    write("orb_zap.wav", zap())
