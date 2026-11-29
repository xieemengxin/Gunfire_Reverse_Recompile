// gfcook: 用 PhysX 4.x 官方源码把三角网格 / 凸包 cook 成游戏兼容的 cooked 流（NXS MESH / CVXM）。
// 默认参数 = 对照原版 150 张地图里三角网格 cooked 流逐字节相同的那组：PhysX 4.0、BVH33(RTree)、eFORCE_32BIT_INDICES、其余默认。
// 用法：
//   gfcook --pipe [选项]       标准输入/输出的二进制管道：请求 = u32 kind(1 mesh,2 convex) u32 长度 载荷；应答 = u32 状态(0 成功) u32 长度 数据；EOF 结束
//   gfcook <manifest.txt> [--midphase bvh33|bvh34] [--meshflags N] [--weld F] [--noremap] [--adj]
//          [--convexflags N] [--vlimit N]
// manifest 每行：<mesh|convex> <输入文件> <输出文件>
//   mesh   输入：u32 顶点数, u32 三角形数, f32[3*nv], u32[3*nt]（小端）
//   convex 输入：u32 顶点数, f32[3*nv]
// 输出文件即 cooked 流原样字节（可直接放进 .pxsc 的 sdata）。成功返回 0；任何一项失败返回 2 并在 stderr 说明。
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include <io.h>
#include <fcntl.h>
#include "PxPhysicsAPI.h"
#include "cooking/PxCooking.h"

using namespace physx;

static PxDefaultAllocator gAlloc;
struct ErrCb : PxErrorCallback {
    void reportError(PxErrorCode::Enum code, const char* msg, const char* file, int line) override {
        fprintf(stderr, "PhysX[%d] %s (%s:%d)\n", (int)code, msg, file, line);
    }
};
static ErrCb gErr;

struct MemOut : PxOutputStream {
    std::vector<unsigned char> buf;
    PxU32 write(const void* src, PxU32 count) override {
        const unsigned char* p = (const unsigned char*)src;
        buf.insert(buf.end(), p, p + count);
        return count;
    }
};

static bool readAll(const char* path, std::vector<unsigned char>& out) {
    FILE* f = fopen(path, "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    out.resize(n);
    size_t r = fread(out.data(), 1, n, f);
    fclose(f);
    return (long)r == n;
}

int main(int argc, char** argv) {
    if (argc < 2) { fprintf(stderr, "usage: gfcook manifest.txt|--pipe [options]\n"); return 1; }
    PxFoundation* fnd = PxCreateFoundation(PX_PHYSICS_VERSION, gAlloc, gErr);
    if (!fnd) { fprintf(stderr, "PxCreateFoundation failed\n"); return 1; }
    PxCookingParams params((PxTolerancesScale()));
    params.midphaseDesc = PxMeshMidPhase::eBVH33;
    params.meshPreprocessParams = PxMeshPreprocessingFlags((PxU32)PxMeshPreprocessingFlag::eFORCE_32BIT_INDICES);
    PxU32 convexFlags = PxConvexFlag::eCOMPUTE_CONVEX;
    PxU32 vlimit = 255;
    for (int i = 2; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--midphase" && i + 1 < argc) {
            std::string v = argv[++i];
            params.midphaseDesc = v == "bvh34" ? PxMeshMidPhase::eBVH34 : PxMeshMidPhase::eBVH33;
        } else if (a == "--meshflags" && i + 1 < argc) {
            params.meshPreprocessParams = PxMeshPreprocessingFlags((PxU32)atoi(argv[++i]));
        } else if (a == "--weld" && i + 1 < argc) {
            params.meshWeldTolerance = (PxF32)atof(argv[++i]);
        } else if (a == "--noremap") {
            params.suppressTriangleMeshRemapTable = true;
        } else if (a == "--adj") {
            params.buildTriangleAdjacencies = true;
        } else if (a == "--convexflags" && i + 1 < argc) {
            convexFlags = (PxU32)atoi(argv[++i]);
        } else if (a == "--vlimit" && i + 1 < argc) {
            vlimit = (PxU32)atoi(argv[++i]);
        } else { fprintf(stderr, "unknown option %s\n", a.c_str()); return 1; }
    }
    PxCooking* cooking = PxCreateCooking(PX_PHYSICS_VERSION, *fnd, params);
    if (!cooking) { fprintf(stderr, "PxCreateCooking failed\n"); return 1; }

    bool pipeMode = !strcmp(argv[1], "--pipe");
    auto cookOne = [&](int kind, const unsigned char* p, size_t len, MemOut& out, std::string& err) -> bool {
        bool ok = false;
        if (kind == 1) {
            if (len < 8) { err = "mesh payload too short"; return false; }
            PxU32 nv, nt;
            memcpy(&nv, p, 4); memcpy(&nt, p + 4, 4);
            if (len != 8 + 12ull * nv + 12ull * nt) { err = "mesh size mismatch"; return false; }
            PxTriangleMeshDesc desc;
            desc.points.count = nv; desc.points.stride = 12; desc.points.data = p + 8;
            desc.triangles.count = nt; desc.triangles.stride = 12; desc.triangles.data = p + 8 + 12ull * nv;
            ok = cooking->cookTriangleMesh(desc, out);
        } else if (kind == 2) {
            if (len < 4) { err = "convex payload too short"; return false; }
            PxU32 nv;
            memcpy(&nv, p, 4);
            if (len != 4 + 12ull * nv) { err = "convex size mismatch"; return false; }
            PxConvexMeshDesc desc;
            desc.points.count = nv; desc.points.stride = 12; desc.points.data = p + 4;
            desc.flags = PxConvexFlags((PxU16)convexFlags);
            desc.vertexLimit = (PxU16)vlimit;
            ok = cooking->cookConvexMesh(desc, out);
        } else { err = "bad kind"; return false; }
        if (!ok) err = "cooking returned false";
        return ok;
    };

    if (pipeMode) {
        _setmode(_fileno(stdin), _O_BINARY);
        _setmode(_fileno(stdout), _O_BINARY);
        for (;;) {
            PxU32 hdr[2];
            if (fread(hdr, 4, 2, stdin) != 2) break;
            std::vector<unsigned char> d(hdr[1]);
            if (hdr[1] && fread(d.data(), 1, hdr[1], stdin) != hdr[1]) break;
            MemOut out; std::string err;
            bool ok = cookOne((int)hdr[0], d.data(), d.size(), out, err);
            PxU32 resp[2] = { ok ? 0u : 1u, ok ? (PxU32)out.buf.size() : (PxU32)err.size() };
            fwrite(resp, 4, 2, stdout);
            if (ok) fwrite(out.buf.data(), 1, out.buf.size(), stdout); else fwrite(err.data(), 1, err.size(), stdout);
            fflush(stdout);
        }
        cooking->release();
        fnd->release();
        return 0;
    }

    FILE* mf = fopen(argv[1], "r");
    if (!mf) { fprintf(stderr, "cannot open manifest %s\n", argv[1]); return 1; }
    char kind[32], inp[1024], outp[1024];
    int fails = 0, n = 0;
    while (fscanf(mf, "%31s %1023s %1023s", kind, inp, outp) == 3) {
        n++;
        std::vector<unsigned char> d;
        if (!readAll(inp, d) || d.size() < 4) { fprintf(stderr, "FAIL %s: cannot read\n", inp); fails++; continue; }
        MemOut out; std::string err;
        int k = !strcmp(kind, "mesh") ? 1 : !strcmp(kind, "convex") ? 2 : 0;
        if (!cookOne(k, d.data(), d.size(), out, err)) { fprintf(stderr, "FAIL %s: %s\n", inp, err.c_str()); fails++; continue; }
        FILE* of = fopen(outp, "wb");
        if (!of) { fprintf(stderr, "FAIL %s: cannot write\n", outp); fails++; continue; }
        fwrite(out.buf.data(), 1, out.buf.size(), of);
        fclose(of);
    }
    fclose(mf);
    printf("gfcook: %d items, %d failed\n", n, fails);
    cooking->release();
    fnd->release();
    return fails ? 2 : 0;
}
