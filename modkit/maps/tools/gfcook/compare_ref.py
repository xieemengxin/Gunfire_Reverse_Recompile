"""对照 export_ref.py 的 .exp（原版 cooked 流）与 gfcook 产出的 .out：统计逐字节相同的比例，并对不同的给出首个差异位置。
用法：python3 compare_ref.py <ref 目录>   （目录里要有 items.txt、*.exp、out/*.out）
"""
import os
import sys


def main():
    d = sys.argv[1]
    same = tot = 0
    diffs = []
    for line in open(os.path.join(d, 'items.txt')):
        kind, base, _ = line.split()
        e = open(os.path.join(d, base + '.exp'), 'rb').read()
        o = open(os.path.join(d, 'out', base + '.out'), 'rb').read()
        tot += 1
        if e == o:
            same += 1
        else:
            k = next((i for i in range(min(len(e), len(o))) if e[i] != o[i]), min(len(e), len(o)))
            diffs.append((kind, base, len(e), len(o), k))
    print('identical %d / %d' % (same, tot))
    for x in diffs[:int(os.environ.get('N', '15'))]:
        print('  %s %s exp_len=%d out_len=%d first_diff@%d' % x)
    return 0


if __name__ == '__main__':
    sys.exit(main())
