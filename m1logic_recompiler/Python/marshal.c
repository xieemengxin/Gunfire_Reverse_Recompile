
/* Write Python objects to files and read them back.
   This is primarily intended for writing and reading compiled Python code,
   even though dicts, lists, sets and frozensets, not commonly seen in
   code objects, are supported.
   Version 3 of this protocol properly supports circular links
   and sharing. */

#define PY_SSIZE_T_CLEAN

#include "Python.h"
#include "longintrepr.h"
#include "code.h"
#include "opcode.h"
#include "marshal.h"
#include "../Modules/hashtable.h"
#include <limits.h>

/* High water mark to determine when the marshalled object is dangerously deep
 * and risks coring the interpreter.  When the object stack gets this deep,
 * raise an exception instead of continuing.
 * On Windows debug builds, reduce this value.
 */
#if defined(MS_WINDOWS) && defined(_DEBUG)
#define MAX_MARSHAL_STACK_DEPTH 1000
#else
#define MAX_MARSHAL_STACK_DEPTH 2000
#endif

#define TYPE_NULL               '0'
#define TYPE_NONE               'N'
#define TYPE_FALSE              'F'
#define TYPE_TRUE               'T'
#define TYPE_STOPITER           'S'
#define TYPE_ELLIPSIS           '.'
#define TYPE_INT                'i'
#define TYPE_FLOAT              'f'
#define TYPE_BINARY_FLOAT       'g'
#define TYPE_COMPLEX            'x'
#define TYPE_BINARY_COMPLEX     'y'
#define TYPE_LONG               'l'
#define TYPE_STRING             's'
#define TYPE_INTERNED           't'
#define TYPE_REF                'r'
#define TYPE_TUPLE              '('
#define TYPE_LIST               '['
#define TYPE_DICT               '{'
#define TYPE_CODE               'c'
#define TYPE_UNICODE            'u'
#define TYPE_UNKNOWN            '?'
#define TYPE_SET                '<'
#define TYPE_FROZENSET          '>'
#define FLAG_REF                '\x80' /* with a type, add obj to index */

#define TYPE_ASCII              'a'
#define TYPE_ASCII_INTERNED     'A'
#define TYPE_SMALL_TUPLE        ')'
#define TYPE_SHORT_ASCII        'z'
#define TYPE_SHORT_ASCII_INTERNED 'Z'

#define WFERR_OK 0
#define WFERR_UNMARSHALLABLE 1
#define WFERR_NESTEDTOODEEP 2
#define WFERR_NOMEMORY 3

typedef struct {
    FILE *fp;
    int error;  /* see WFERR_* values */
    int depth;
    PyObject *str;
    char *ptr;
    char *end;
    char *buf;
    _Py_hashtable_t *hashtable;
    int version;
} WFILE;

#define w_byte(c, p) do {                               \
        if ((p)->ptr != (p)->end || w_reserve((p), 1))  \
            *(p)->ptr++ = (c);                          \
    } while(0)

static void
w_flush(WFILE *p)
{
    assert(p->fp != NULL);
    fwrite(p->buf, 1, p->ptr - p->buf, p->fp);
    p->ptr = p->buf;
}

static int
w_reserve(WFILE *p, Py_ssize_t needed)
{
    Py_ssize_t pos, size, delta;
    if (p->ptr == NULL)
        return 0; /* An error already occurred */
    if (p->fp != NULL) {
        w_flush(p);
        return needed <= p->end - p->ptr;
    }
    assert(p->str != NULL);
    pos = p->ptr - p->buf;
    size = PyBytes_Size(p->str);
    if (size > 16*1024*1024)
        delta = (size >> 3);            /* 12.5% overallocation */
    else
        delta = size + 1024;
    delta = Py_MAX(delta, needed);
    if (delta > PY_SSIZE_T_MAX - size) {
        p->error = WFERR_NOMEMORY;
        return 0;
    }
    size += delta;
    if (_PyBytes_Resize(&p->str, size) != 0) {
        p->ptr = p->buf = p->end = NULL;
        return 0;
    }
    else {
        p->buf = PyBytes_AS_STRING(p->str);
        p->ptr = p->buf + pos;
        p->end = p->buf + size;
        return 1;
    }
}

static void
w_string(const char *s, Py_ssize_t n, WFILE *p)
{
    Py_ssize_t m;
    if (!n || p->ptr == NULL)
        return;
    m = p->end - p->ptr;
    if (p->fp != NULL) {
        if (n <= m) {
            memcpy(p->ptr, s, n);
            p->ptr += n;
        }
        else {
            w_flush(p);
            fwrite(s, 1, n, p->fp);
        }
    }
    else {
        if (n <= m || w_reserve(p, n - m)) {
            memcpy(p->ptr, s, n);
            p->ptr += n;
        }
    }
}

static void
w_short(int x, WFILE *p)
{
    w_byte((char)( x      & 0xff), p);
    w_byte((char)((x>> 8) & 0xff), p);
}

static void
w_long(long x, WFILE *p)
{
    w_byte((char)( x      & 0xff), p);
    w_byte((char)((x>> 8) & 0xff), p);
    w_byte((char)((x>>16) & 0xff), p);
    w_byte((char)((x>>24) & 0xff), p);
}

#define SIZE32_MAX  0x7FFFFFFF

#if SIZEOF_SIZE_T > 4
# define W_SIZE(n, p)  do {                     \
        if ((n) > SIZE32_MAX) {                 \
            (p)->depth--;                       \
            (p)->error = WFERR_UNMARSHALLABLE;  \
            return;                             \
        }                                       \
        w_long((long)(n), p);                   \
    } while(0)
#else
# define W_SIZE  w_long
#endif

static void
w_pstring(const char *s, Py_ssize_t n, WFILE *p)
{
        W_SIZE(n, p);
        w_string(s, n, p);
}

static void
w_short_pstring(const char *s, Py_ssize_t n, WFILE *p)
{
    w_byte(Py_SAFE_DOWNCAST(n, Py_ssize_t, unsigned char), p);
    w_string(s, n, p);
}

/* We assume that Python ints are stored internally in base some power of
   2**15; for the sake of portability we'll always read and write them in base
   exactly 2**15. */

#define PyLong_MARSHAL_SHIFT 15
#define PyLong_MARSHAL_BASE ((short)1 << PyLong_MARSHAL_SHIFT)
#define PyLong_MARSHAL_MASK (PyLong_MARSHAL_BASE - 1)
#if PyLong_SHIFT % PyLong_MARSHAL_SHIFT != 0
#error "PyLong_SHIFT must be a multiple of PyLong_MARSHAL_SHIFT"
#endif
#define PyLong_MARSHAL_RATIO (PyLong_SHIFT / PyLong_MARSHAL_SHIFT)

#define W_TYPE(t, p) do { \
    w_byte((t) | flag, (p)); \
} while(0)

#define M1_MARKER_OPCODE 118
/* 官方产物的两条固定约定（data1~3 与服务器热更新全量统计，无一例外）：
 * 1) 每个 code object 的 op 流末尾多一个不配参数字节的 custom 106（NOP），split 计入它；
 * 2) 无参 opcode（std < HAVE_ARGUMENT）在参数流里占的那个字节恒为 1。
 * evalframe 都不读它们的值，但不照做就做不到与官方产物逐字节一致。 */
#define M1_TRAILER_OPCODE 106
#define M1_NOARG_FILLER 1
#define M1_MODE_DIRECT 0
#define M1_MODE_MARKER_DEFAULT 1
#define M1_MODE_MARKER_SPECIAL 2

typedef struct {
    int std_op;
    unsigned int raw_arg;
    int start_off;
    int size;
    int target_index;

    int custom_op;
    unsigned int arg1;
    unsigned int arg2;
    int mode;

    int op_pos;
    int arg_pos;
    int op_len;
    int arg_len;
} m1_instr;

static int
m1_std_to_custom(int std_op)
{
    switch (std_op) {
        case 1: return 84;
        case 2: return 46;
        case 3: return 45;
        case 4: return 34;
        case 5: return 103;
        case 9: return 106;    /* NOP；下面 7 条是 IDA 核对 evalframe 后补齐的 */
        case 11: return 44;
        case 10: return 24;
        case 12: return 2;
        case 15: return 73;
        case 16: return 65;
        case 17: return 109;
        case 19: return 36;
        case 20: return 43;
        case 22: return 15;
        case 23: return 32;
        case 24: return 94;
        case 25: return 51;
        case 26: return 89;
        case 27: return 86;
        case 28: return 63;
        case 29: return 93;
        case 50: return 11;    /* GET_AITER */
        case 51: return 5;     /* GET_ANEXT */
        case 52: return 69;    /* BEFORE_ASYNC_WITH */
        case 55: return 23;
        case 56: return 20;
        case 57: return 60;
        case 59: return 38;
        case 60: return 41;
        case 61: return 17;
        case 62: return 30;
        case 63: return 88;
        case 64: return 82;
        case 65: return 61;
        case 66: return 85;
        case 67: return 9;
        case 68: return 98;
        case 69: return 59;
        case 70: return 78;    /* PRINT_EXPR */
        case 71: return 47;
        case 72: return 3;
        case 73: return 107;
        case 75: return 96;
        case 76: return 97;
        case 77: return 28;
        case 78: return 105;
        case 79: return 80;
        case 80: return 29;
        case 81: return 53;
        case 82: return 40;
        case 83: return 19;
        case 84: return 72;
        case 85: return 57;    /* SETUP_ANNOTATIONS, first seen in cl_container/statecon */
        case 86: return 4;
        case 87: return 100;
        case 88: return 18;
        case 89: return 55;
        case 90: return 239;
        case 91: return 123;
        case 92: return 210;
        case 93: return 185;
        case 94: return 206;
        case 95: return 150;
        case 96: return 161;
        case 97: return 196;
        case 98: return 159;
        case 100: return 124;
        case 101: return 199;
        case 102: return 221;
        case 103: return 125;
        case 104: return 133;
        case 105: return 245;
        case 106: return 170;
        case 107: return 253;
        case 108: return 252;
        case 109: return 248;
        case 110: return 195;
        case 111: return 140;
        case 112: return 217;
        case 113: return 151;
        case 114: return 197;
        case 115: return 240;
        case 116: return 111;
        case 119: return 110;
        case 120: return 208;
        case 121: return 220;
        case 122: return 236;
        case 124: return 127;
        case 125: return 250;
        case 126: return 112;
        case 127: return 121;  /* STORE_ANNOTATION */
        case 130: return 232;
        case 131: return 149;
        case 132: return 183;
        case 133: return 184;
        case 135: return 119;
        case 136: return 167;
        case 137: return 201;
        case 138: return 222;
        case 141: return 135;
        case 142: return 238;
        case 143: return 173;
        case 144: return 118;
        case 145: return 233;
        case 146: return 188;
        case 147: return 116;
        case 148: return 224;
        case 149: return 219;
        case 150: return 215;
        case 151: return 114;
        case 152: return 113;
        case 153: return 211;  /* BUILD_SET_UNPACK */
        case 154: return 136;  /* SETUP_ASYNC_WITH */
        case 155: return 242;
        case 156: return 249;
        case 157: return 166;
        case 158: return 169;
        default:
            return -1;
    }
}

static int
m1_is_std_jabs(int op)
{
    switch (op) {
        case JUMP_IF_FALSE_OR_POP:
        case JUMP_IF_TRUE_OR_POP:
        case JUMP_ABSOLUTE:
        case POP_JUMP_IF_FALSE:
        case POP_JUMP_IF_TRUE:
        case CONTINUE_LOOP:
            return 1;
        default:
            return 0;
    }
}

static int
m1_is_std_jrel(int op)
{
    switch (op) {
        case FOR_ITER:
        case JUMP_FORWARD:
        case SETUP_LOOP:
        case SETUP_EXCEPT:
        case SETUP_FINALLY:
        case SETUP_WITH:
        case SETUP_ASYNC_WITH:
            return 1;
        default:
            return 0;
    }
}

static int
m1_custom_is_dual(int op)
{
    switch (op) {
        case 110:
        case 136:
        case 140:
        case 151:
        case 173:
        case 185:
        case 195:
        case 197:
        case 208:
        case 217:
        case 220:
        case 236:
        case 240:
            return 1;
        default:
            return 0;
    }
}

static int
m1_custom_is_dual_abs(int op)
{
    switch (op) {
        case 110:
        case 140:
        case 151:
        case 197:
        case 217:
        case 240:
            return 1;
        default:
            return 0;
    }
}

static int
m1_custom_is_dual_rel(int op)
{
    switch (op) {
        case 136:
        case 173:
        case 185:
        case 195:
        case 208:
        case 220:
        case 236:
            return 1;
        default:
            return 0;
    }
}

static int
m1_parse_std_instructions(PyCodeObject *co, m1_instr **out_instrs, Py_ssize_t *out_count)
{
    const unsigned char *code_bytes;
    Py_ssize_t code_len;
    Py_ssize_t cap;
    m1_instr *ins;
    int *offset_to_index;
    Py_ssize_t i;
    Py_ssize_t count;
    unsigned int ext;
    int instr_start;

    ins = NULL;
    offset_to_index = NULL;

    if (!PyBytes_CheckExact(co->co_code)) {
        PyErr_SetString(PyExc_TypeError, "co_code is not bytes");
        return 0;
    }

    code_bytes = (const unsigned char *)PyBytes_AS_STRING(co->co_code);
    code_len = PyBytes_GET_SIZE(co->co_code);
    if ((code_len & 1) != 0) {
        PyErr_SetString(PyExc_ValueError, "co_code length must be even");
        return 0;
    }

    cap = code_len / 2;
    if (cap > 0) {
        ins = (m1_instr *)PyMem_MALLOC(sizeof(m1_instr) * cap);
        if (ins == NULL) {
            PyErr_NoMemory();
            return 0;
        }
    }

    offset_to_index = (int *)PyMem_MALLOC(sizeof(int) * (code_len + 1));
    if (offset_to_index == NULL) {
        PyMem_FREE(ins);
        PyErr_NoMemory();
        return 0;
    }
    for (i = 0; i <= code_len; i++) {
        offset_to_index[i] = -1;
    }

    count = 0;
    ext = 0;
    instr_start = -1;
    i = 0;
    while (i < code_len) {
        int op;
        int oparg;
        m1_instr *cur;

        op = code_bytes[i];
        oparg = code_bytes[i + 1];

        if (op == EXTENDED_ARG) {
            if (instr_start < 0) {
                instr_start = (int)i;
            }
            ext = (ext << 8) | (unsigned int)oparg;
            i += 2;
            continue;
        }

        cur = &ins[count];
        memset(cur, 0, sizeof(*cur));
        cur->std_op = op;
        if (op >= HAVE_ARGUMENT) {
            cur->raw_arg = ((unsigned int)oparg) | (ext << 8);
        }
        else {
            cur->raw_arg = 0;
        }
        cur->start_off = (instr_start >= 0) ? instr_start : (int)i;
        cur->size = (int)(i + 2 - cur->start_off);
        cur->target_index = -1;
        cur->mode = M1_MODE_DIRECT;

        if (cur->start_off < 0 || cur->start_off > (int)code_len) {
            PyErr_SetString(PyExc_ValueError, "invalid instruction start offset");
            goto error;
        }
        if (offset_to_index[cur->start_off] != -1) {
            PyErr_SetString(PyExc_ValueError, "duplicate instruction start offset");
            goto error;
        }
        offset_to_index[cur->start_off] = (int)count;
        count++;

        ext = 0;
        instr_start = -1;
        i += 2;
    }

    if (instr_start >= 0) {
        PyErr_SetString(PyExc_ValueError, "truncated EXTENDED_ARG chain");
        goto error;
    }

    for (i = 0; i < count; i++) {
        int target_off;

        if (m1_is_std_jabs(ins[i].std_op)) {
            if (ins[i].raw_arg > (unsigned int)INT_MAX) {
                PyErr_SetString(PyExc_ValueError, "absolute jump argument too large");
                goto error;
            }
            target_off = (int)ins[i].raw_arg;
        }
        else if (m1_is_std_jrel(ins[i].std_op)) {
            int rel;

            if (ins[i].raw_arg > (unsigned int)INT_MAX) {
                PyErr_SetString(PyExc_ValueError, "relative jump argument too large");
                goto error;
            }
            rel = (int)ins[i].raw_arg;
            if (ins[i].start_off > INT_MAX - ins[i].size - rel) {
                PyErr_SetString(PyExc_ValueError, "relative jump target overflow");
                goto error;
            }
            target_off = ins[i].start_off + ins[i].size + rel;
        }
        else {
            continue;
        }

        if (target_off < 0 || target_off > (int)code_len ||
            offset_to_index[target_off] < 0)
        {
            PyErr_SetString(PyExc_ValueError, "jump target is not a valid instruction boundary");
            goto error;
        }
        ins[i].target_index = offset_to_index[target_off];
    }

    PyMem_FREE(offset_to_index);
    *out_instrs = ins;
    *out_count = count;
    return 1;

error:
    PyMem_FREE(offset_to_index);
    PyMem_FREE(ins);
    return 0;
}

#include "m1_peephole.h"

/* 官方编译器的流水线（对 data1 全量逐字节核对得出）：
 *
 *   CPython 3.6 compile.c  ->  汇编：在「单元模型」里求跳转坐标
 *                          ->  peephole：同一单元模型（m1_peephole.h）
 *                          ->  拆成 op 流 / 参数流
 *
 * 单元模型里每个单元对应最终参数流里的一个字节，所以一条指令占几个单元就决定了它
 * 是直接编码还是 marker 编码：普通指令 1/3，跳转 2/4。跳转参数和 lnotab 的偏移也都
 * 以单元计（照 CPython 惯例再乘 2）。
 *
 * 我们这边 compile.c 在 M1LOGIC_CUSTOM_MARSHAL 下不跑标准 peephole，到这里再按单元
 * 模型重走一遍汇编 + peephole。这样「折叠后放不下就放弃」「跳转变长就整段放弃」
 * 「lnotab 出现 255 就放弃」「跳转缩短后保留原尺寸（marker 里高字节为 0）」这些
 * 取决于指令尺寸的行为都和官方一致。 */

static int
m1_lnotab_emit(unsigned char **buf, Py_ssize_t *len, Py_ssize_t *cap, int a, int l)
{
    if (*len + 2 > *cap) {
        Py_ssize_t ncap = (*cap < 32) ? 64 : *cap * 2;
        unsigned char *nb = (unsigned char *)PyMem_REALLOC(*buf, ncap);
        if (nb == NULL) {
            PyErr_NoMemory();
            return 0;
        }
        *buf = nb;
        *cap = ncap;
    }
    (*buf)[(*len)++] = (unsigned char)a;
    (*buf)[(*len)++] = (unsigned char)(l & 0xFF);
    return 1;
}

/* 单元偏移 -> op 流位置：落在第 k 条指令的第 j 个单元上就是 op_pos[k] + min(j, op_len[k]-1)。 */
static int
m1_unit_to_op_pos(const m1_instr *ins, Py_ssize_t n, int op_total, int units)
{
    Py_ssize_t lo = 0, hi = n - 1;
    int j;

    if (n == 0 || units >= ins[n - 1].arg_pos + ins[n - 1].arg_len) {
        return op_total;
    }
    while (lo < hi) {
        Py_ssize_t mid = (lo + hi + 1) / 2;
        if (ins[mid].arg_pos <= units) {
            lo = mid;
        }
        else {
            hi = mid - 1;
        }
    }
    j = units - ins[lo].arg_pos;
    if (j > ins[lo].op_len - 1) {
        j = ins[lo].op_len - 1;
    }
    return ins[lo].op_pos + j;
}

/* 每条指令的长度（op 字节 / 参数字节）由 mode 决定；按顺序排出位置。 */
static void
m1_layout_positions(m1_instr *ins, Py_ssize_t n, int *op_total, int *arg_total)
{
    Py_ssize_t i;
    int op_pos = 0, arg_pos = 0;

    for (i = 0; i < n; i++) {
        int is_dual = m1_custom_is_dual(ins[i].custom_op);
        ins[i].op_pos = op_pos;
        ins[i].arg_pos = arg_pos;
        if (ins[i].mode == M1_MODE_MARKER_DEFAULT) {
            ins[i].op_len = 2;
            ins[i].arg_len = 3;
        }
        else if (ins[i].mode == M1_MODE_MARKER_SPECIAL) {
            ins[i].op_len = 2;
            ins[i].arg_len = 4;
        }
        else {
            ins[i].op_len = 1;
            ins[i].arg_len = is_dual ? 2 : 1;
        }
        op_pos += ins[i].op_len;
        arg_pos += ins[i].arg_len;
    }
    *op_total = op_pos;
    *arg_total = arg_pos;
}

/* 双参数跳转的两个坐标（op 流 / 参数流）。 */
static int
m1_dual_args(const m1_instr *ins, Py_ssize_t n, Py_ssize_t i,
             unsigned int *arg1, unsigned int *arg2)
{
    const m1_instr *target;

    if (ins[i].target_index < 0 || ins[i].target_index >= (int)n) {
        PyErr_SetString(PyExc_ValueError, "invalid jump target index");
        return 0;
    }
    target = &ins[ins[i].target_index];
    if (m1_custom_is_dual_abs(ins[i].custom_op)) {
        *arg1 = (unsigned int)target->op_pos;
        *arg2 = (unsigned int)target->arg_pos;
        return 1;
    }
    if (m1_custom_is_dual_rel(ins[i].custom_op)) {
        int rel_op = target->op_pos - (ins[i].op_pos + ins[i].op_len);
        int rel_arg = target->arg_pos - (ins[i].arg_pos + ins[i].arg_len);
        if (rel_op < 0 || rel_arg < 0) {
            PyErr_SetString(PyExc_ValueError,
                            "negative relative dual jump is not supported");
            return 0;
        }
        *arg1 = (unsigned int)rel_op;
        *arg2 = (unsigned int)rel_arg;
        return 1;
    }
    PyErr_SetString(PyExc_ValueError, "unknown dual jump type");
    return 0;
}

/* 官方汇编器（CPython assemble_jump_offsets 的单元模型版）：从全部直接编码出发，
 * 每轮按当前尺寸排位置、重算参数，尺寸有变就再来一轮，直到稳定。 */
static int
m1_solve_layout(m1_instr *ins, Py_ssize_t n)
{
    int iter, op_total, arg_total;
    Py_ssize_t i;

    for (i = 0; i < n; i++) {
        ins[i].mode = M1_MODE_DIRECT;
    }
    for (iter = 0; iter < 64; iter++) {
        int changed = 0;

        m1_layout_positions(ins, n, &op_total, &arg_total);
        for (i = 0; i < n; i++) {
            int new_mode;
            unsigned int arg1 = 0, arg2 = 0;

            if (m1_custom_is_dual(ins[i].custom_op)) {
                if (!m1_dual_args(ins, n, i, &arg1, &arg2)) {
                    return 0;
                }
                if (arg1 > 0xFFFFU || arg2 > 0xFFFFU) {
                    PyErr_SetString(PyExc_ValueError, "dual argument exceeds 16-bit");
                    return 0;
                }
                new_mode = (arg1 <= 0xFFU && arg2 <= M1_JUMP_DIRECT_MAX(ins[i].std_op))
                    ? M1_MODE_DIRECT : M1_MODE_MARKER_SPECIAL;
            }
            else {
                arg1 = ins[i].raw_arg;
                if (arg1 > 0xFFFFU) {
                    PyErr_SetString(PyExc_ValueError, "opcode argument exceeds 16-bit");
                    return 0;
                }
                new_mode = (arg1 <= 0xFFU) ? M1_MODE_DIRECT : M1_MODE_MARKER_DEFAULT;
            }
            if (new_mode != ins[i].mode) {
                ins[i].mode = new_mode;
                changed = 1;
            }
        }
        if (!changed) {
            m1_layout_positions(ins, n, &op_total, &arg_total);
            return 1;
        }
    }
    PyErr_SetString(PyExc_RuntimeError, "m1logic coordinate solver did not converge");
    return 0;
}

/* 布局好的指令 -> 单元模型 wordcode（跳转参数 = 单元坐标 × 2）。 */
static PyObject *
m1_unit_code(const m1_instr *ins, Py_ssize_t n)
{
    Py_ssize_t i;
    int units = n ? ins[n - 1].arg_pos + ins[n - 1].arg_len : 0;
    PyObject *code = PyBytes_FromStringAndSize(NULL, (Py_ssize_t)units * sizeof(_Py_CODEUNIT));
    _Py_CODEUNIT *cu;

    if (code == NULL) {
        return NULL;
    }
    cu = (_Py_CODEUNIT *)PyBytes_AS_STRING(code);
    for (i = 0; i < n; i++) {
        unsigned int arg;
        if (m1_custom_is_dual(ins[i].custom_op)) {
            const m1_instr *t = &ins[ins[i].target_index];
            if (m1_custom_is_dual_abs(ins[i].custom_op)) {
                arg = (unsigned int)t->arg_pos;
            }
            else {
                arg = (unsigned int)(t->arg_pos - (ins[i].arg_pos + ins[i].arg_len));
            }
            arg *= sizeof(_Py_CODEUNIT);
        }
        else {
            arg = (ins[i].std_op < HAVE_ARGUMENT) ? 0 : ins[i].raw_arg;
        }
        write_op_arg(cu + ins[i].arg_pos, (unsigned char)ins[i].std_op, arg, ins[i].arg_len);
    }
    return code;
}

/* 编译器给的标准 lnotab（标准字节偏移）-> 单元模型 lnotab。逐条目：(255,0) 是按
 * 标准偏移拆出来的地址块，到新空间要重拆；其余条目（含行差拆分块，以及 peephole
 * 删掉死代码后塌缩成的 (0,d)）保留行差，只换地址。 */
static PyObject *
m1_unit_lnotab(PyCodeObject *co, const m1_instr *ins, Py_ssize_t n)
{
    const unsigned char *t;
    Py_ssize_t tl, i;
    unsigned char *buf = NULL;
    Py_ssize_t blen = 0, bcap = 0;
    int cum_off = 0, a_off = 0;
    PyObject *res;

    if (!PyBytes_Check(co->co_lnotab)) {
        PyErr_SetString(PyExc_TypeError, "co_lnotab is not bytes");
        return NULL;
    }
    t = (const unsigned char *)PyBytes_AS_STRING(co->co_lnotab);
    tl = PyBytes_GET_SIZE(co->co_lnotab);
    for (i = 0; i + 1 < tl && n > 0; i += 2) {
        Py_ssize_t lo = 0, hi = n - 1;
        int off, d_b;

        cum_off += t[i];
        if (t[i] == 255 && t[i + 1] == 0) {
            continue;
        }
        while (lo < hi) {
            Py_ssize_t mid = (lo + hi + 1) / 2;
            if (ins[mid].start_off <= cum_off) {
                lo = mid;
            }
            else {
                hi = mid - 1;
            }
        }
        off = 2 * ins[lo].arg_pos;
        d_b = off - a_off;
        if (d_b < 0) {
            PyMem_FREE(buf);
            PyErr_SetString(PyExc_ValueError, "lnotab entries out of order");
            return NULL;
        }
        while (d_b > 255) {
            if (!m1_lnotab_emit(&buf, &blen, &bcap, 255, 0)) {
                PyMem_FREE(buf);
                return NULL;
            }
            d_b -= 255;
        }
        if (!m1_lnotab_emit(&buf, &blen, &bcap, d_b, (signed char)t[i + 1])) {
            PyMem_FREE(buf);
            return NULL;
        }
        a_off = off;
    }
    res = PyBytes_FromStringAndSize((const char *)buf, blen);
    PyMem_FREE(buf);
    return res;
}

/* peephole 之后的单元模型 wordcode -> 指令表；每条指令占的单元数就是它的编码方式。 */
static int
m1_parse_unit_code(PyObject *code, m1_instr **out_ins, Py_ssize_t *out_n)
{
    const _Py_CODEUNIT *cu = (const _Py_CODEUNIT *)PyBytes_AS_STRING(code);
    Py_ssize_t units = PyBytes_GET_SIZE(code) / sizeof(_Py_CODEUNIT);
    m1_instr *ins = NULL;
    int *unit_to_index = NULL;
    Py_ssize_t i, n = 0, start = 0;

    ins = (m1_instr *)PyMem_MALLOC(sizeof(m1_instr) * (units ? units : 1));
    unit_to_index = (int *)PyMem_MALLOC(sizeof(int) * (units + 1));
    if (ins == NULL || unit_to_index == NULL) {
        PyErr_NoMemory();
        goto error;
    }
    for (i = 0; i <= units; i++) {
        unit_to_index[i] = -1;
    }
    for (i = 0; i < units; i++) {
        unsigned int arg = _Py_OPARG(cu[i]);
        int op = _Py_OPCODE(cu[i]);
        int ilen;
        m1_instr *cur;

        while (op == EXTENDED_ARG && i + 1 < units) {
            i++;
            arg = (arg << 8) | _Py_OPARG(cu[i]);
            op = _Py_OPCODE(cu[i]);
        }
        ilen = (int)(i + 1 - start);
        cur = &ins[n];
        memset(cur, 0, sizeof(*cur));
        cur->std_op = op;
        cur->raw_arg = (op >= HAVE_ARGUMENT) ? arg : 0;
        cur->start_off = (int)start;
        cur->target_index = -1;
        cur->custom_op = m1_std_to_custom(op);
        if (cur->custom_op < 0) {
            PyErr_Format(PyExc_ValueError, "unmapped opcode %d in code object", op);
            goto error;
        }
        if (m1_custom_is_dual(cur->custom_op)) {
            if (ilen != 2 && ilen != 4) {
                PyErr_Format(PyExc_ValueError, "jump occupies %d units", ilen);
                goto error;
            }
            cur->mode = (ilen == 4) ? M1_MODE_MARKER_SPECIAL : M1_MODE_DIRECT;
            /* 暂存目标单元，下面换成指令序号 */
            if (m1_is_std_jabs(op)) {
                cur->target_index = (int)(arg / sizeof(_Py_CODEUNIT));
            }
            else {
                cur->target_index = (int)(i + 1 + arg / sizeof(_Py_CODEUNIT));
            }
        }
        else {
            if (ilen != 1 && ilen != 3) {
                PyErr_Format(PyExc_ValueError, "opcode %d occupies %d units", op, ilen);
                goto error;
            }
            cur->mode = (ilen == 3) ? M1_MODE_MARKER_DEFAULT : M1_MODE_DIRECT;
        }
        unit_to_index[start] = (int)n;
        n++;
        start = i + 1;
    }
    for (i = 0; i < n; i++) {
        if (ins[i].target_index >= 0) {
            int u = ins[i].target_index;
            if (u > units || unit_to_index[u] < 0) {
                PyErr_SetString(PyExc_ValueError, "jump target is not an instruction start");
                goto error;
            }
            ins[i].target_index = unit_to_index[u];
        }
    }
    PyMem_FREE(unit_to_index);
    *out_ins = ins;
    *out_n = n;
    return 1;

error:
    PyMem_FREE(ins);
    PyMem_FREE(unit_to_index);
    return 0;
}

/* 单元模型 lnotab -> 官方格式：逐条目把累计单元偏移映射回 op 流位置。 */
static PyObject *
m1_custom_lnotab(PyObject *unit_lnotab, const m1_instr *ins, Py_ssize_t n, int op_total)
{
    const unsigned char *t = (const unsigned char *)PyBytes_AS_STRING(unit_lnotab);
    Py_ssize_t tl = PyBytes_GET_SIZE(unit_lnotab), i;
    unsigned char *buf = NULL;
    Py_ssize_t blen = 0, bcap = 0;
    int cum = 0, prev = 0;
    PyObject *res;

    for (i = 0; i + 1 < tl; i += 2) {
        int pos;
        cum += t[i];
        pos = m1_unit_to_op_pos(ins, n, op_total, cum / 2);
        if (!m1_lnotab_emit(&buf, &blen, &bcap, pos - prev, (signed char)t[i + 1])) {
            PyMem_FREE(buf);
            return NULL;
        }
        prev = pos;
    }
    res = PyBytes_FromStringAndSize((const char *)buf, blen);
    PyMem_FREE(buf);
    return res;
}

/* 产出 co_code（op 流 + 末尾 106 + 参数流）、split、官方格式 lnotab；peephole 往常量表
 * 里追加了折叠出来的常量时，*out_consts 是新的常量元组（否则为 NULL）。 */
static int
m1_encode_code_bytes(PyCodeObject *co, PyObject **out_code, int *out_split,
                     PyObject **out_lnotab, PyObject **out_consts)
{
    m1_instr *ins = NULL, *fin = NULL;
    Py_ssize_t ins_count = 0, fin_count = 0, i;
    int op_total = 0, arg_total = 0, op_i = 0, arg_i = 0;
    PyObject *unit_code = NULL, *unit_lnotab = NULL, *opt = NULL, *consts = NULL;
    PyObject *encoded = NULL;
    unsigned char *op_stream, *arg_stream;

    *out_code = NULL;
    *out_split = 0;
    *out_lnotab = NULL;
    *out_consts = NULL;

    if (!m1_parse_std_instructions(co, &ins, &ins_count)) {
        return 0;
    }
    for (i = 0; i < ins_count; i++) {
        int mapped = m1_std_to_custom(ins[i].std_op);
        if (mapped < 0) {
            PyErr_Format(PyExc_ValueError, "unmapped opcode %d in code object",
                         ins[i].std_op);
            goto error;
        }
        ins[i].custom_op = mapped;
        if (m1_custom_is_dual(mapped) && ins[i].target_index < 0) {
            PyErr_Format(PyExc_ValueError, "dual opcode %d has no jump target", mapped);
            goto error;
        }
    }

    if (ins_count == 0) {
        *out_code = PyBytes_FromStringAndSize("", 0);
        *out_lnotab = PyBytes_FromStringAndSize(NULL, 0);
        PyMem_FREE(ins);
        if (*out_code == NULL || *out_lnotab == NULL) {
            Py_CLEAR(*out_code);
            Py_CLEAR(*out_lnotab);
            return 0;
        }
        return 1;
    }

    /* 1. 汇编：单元模型里的布局 */
    if (!m1_solve_layout(ins, ins_count)) {
        goto error;
    }
    unit_code = m1_unit_code(ins, ins_count);
    unit_lnotab = m1_unit_lnotab(co, ins, ins_count);
    consts = PySequence_List(co->co_consts);
    if (unit_code == NULL || unit_lnotab == NULL || consts == NULL) {
        goto error;
    }

    /* 2. peephole（单元模型） */
    opt = m1_code_optimize(unit_code, consts, co->co_names, unit_lnotab);
    if (opt == NULL) {
        if (!PyErr_Occurred()) {
            PyErr_SetString(PyExc_RuntimeError, "m1logic peephole failed");
        }
        goto error;
    }

    /* 3. 结果里每条指令的单元数就是最终编码方式 */
    if (!m1_parse_unit_code(opt, &fin, &fin_count)) {
        goto error;
    }
    m1_layout_positions(fin, fin_count, &op_total, &arg_total);
    for (i = 0; i < fin_count; i++) {
        if (m1_custom_is_dual(fin[i].custom_op)) {
            if (!m1_dual_args(fin, fin_count, i, &fin[i].arg1, &fin[i].arg2)) {
                goto error;
            }
            if (fin[i].mode == M1_MODE_DIRECT && (fin[i].arg1 > 0xFFU || fin[i].arg2 > 0xFFU)) {
                PyErr_SetString(PyExc_RuntimeError, "m1logic jump does not fit its slot");
                goto error;
            }
        }
        else {
            fin[i].arg1 = (fin[i].std_op < HAVE_ARGUMENT) ? M1_NOARG_FILLER : fin[i].raw_arg;
        }
    }

    /* 4. 拆流 */
    encoded = PyBytes_FromStringAndSize(NULL, (Py_ssize_t)(op_total + 1 + arg_total));
    if (encoded == NULL) {
        goto error;
    }
    op_stream = (unsigned char *)PyBytes_AS_STRING(encoded);
    arg_stream = op_stream + op_total + 1;
    for (i = 0; i < fin_count; i++) {
        if (fin[i].mode == M1_MODE_MARKER_DEFAULT) {
            op_stream[op_i++] = (unsigned char)M1_MARKER_OPCODE;
            op_stream[op_i++] = (unsigned char)fin[i].custom_op;
            arg_stream[arg_i++] = (unsigned char)((fin[i].arg1 >> 8) & 0xFFU);
            arg_stream[arg_i++] = 0;
            arg_stream[arg_i++] = (unsigned char)(fin[i].arg1 & 0xFFU);
        }
        else if (fin[i].mode == M1_MODE_MARKER_SPECIAL) {
            op_stream[op_i++] = (unsigned char)M1_MARKER_OPCODE;
            op_stream[op_i++] = (unsigned char)fin[i].custom_op;
            arg_stream[arg_i++] = (unsigned char)((fin[i].arg1 >> 8) & 0xFFU);
            arg_stream[arg_i++] = (unsigned char)((fin[i].arg2 >> 8) & 0xFFU);
            arg_stream[arg_i++] = (unsigned char)(fin[i].arg1 & 0xFFU);
            arg_stream[arg_i++] = (unsigned char)(fin[i].arg2 & 0xFFU);
        }
        else {
            op_stream[op_i++] = (unsigned char)fin[i].custom_op;
            arg_stream[arg_i++] = (unsigned char)(fin[i].arg1 & 0xFFU);
            if (m1_custom_is_dual(fin[i].custom_op)) {
                arg_stream[arg_i++] = (unsigned char)(fin[i].arg2 & 0xFFU);
            }
        }
    }
    op_stream[op_i++] = (unsigned char)M1_TRAILER_OPCODE;
    if (op_i != op_total + 1 || arg_i != arg_total) {
        PyErr_SetString(PyExc_RuntimeError, "m1logic encoder length mismatch");
        goto error;
    }

    /* 5. lnotab、常量 */
    *out_lnotab = m1_custom_lnotab(unit_lnotab, fin, fin_count, op_total);
    if (*out_lnotab == NULL) {
        goto error;
    }
    if (PyList_GET_SIZE(consts) != PyTuple_GET_SIZE(co->co_consts)) {
        *out_consts = PyList_AsTuple(consts);
        if (*out_consts == NULL) {
            Py_CLEAR(*out_lnotab);
            goto error;
        }
    }
    *out_code = encoded;
    *out_split = op_total + 1;
    Py_DECREF(unit_code);
    Py_DECREF(unit_lnotab);
    Py_DECREF(opt);
    Py_DECREF(consts);
    PyMem_FREE(ins);
    PyMem_FREE(fin);
    return 1;

error:
    Py_XDECREF(encoded);
    Py_XDECREF(unit_code);
    Py_XDECREF(unit_lnotab);
    Py_XDECREF(opt);
    Py_XDECREF(consts);
    PyMem_FREE(ins);
    PyMem_FREE(fin);
    return 0;
}

static int
m1_custom_marshal_enabled(void)
{
    static int initialized = 0;
    static int enabled = 0;
    const char *env;

    if (initialized) {
        return enabled;
    }

    initialized = 1;
    env = Py_GETENV("M1LOGIC_CUSTOM_MARSHAL");
    if (env != NULL && env[0] != '\0' && strcmp(env, "0") != 0) {
        enabled = 1;
    }
    return enabled;
}

static void
w_PyLong(const PyLongObject *ob, char flag, WFILE *p)
{
    Py_ssize_t i, j, n, l;
    digit d;

    W_TYPE(TYPE_LONG, p);
    if (Py_SIZE(ob) == 0) {
        w_long((long)0, p);
        return;
    }

    /* set l to number of base PyLong_MARSHAL_BASE digits */
    n = Py_ABS(Py_SIZE(ob));
    l = (n-1) * PyLong_MARSHAL_RATIO;
    d = ob->ob_digit[n-1];
    assert(d != 0); /* a PyLong is always normalized */
    do {
        d >>= PyLong_MARSHAL_SHIFT;
        l++;
    } while (d != 0);
    if (l > SIZE32_MAX) {
        p->depth--;
        p->error = WFERR_UNMARSHALLABLE;
        return;
    }
    w_long((long)(Py_SIZE(ob) > 0 ? l : -l), p);

    for (i=0; i < n-1; i++) {
        d = ob->ob_digit[i];
        for (j=0; j < PyLong_MARSHAL_RATIO; j++) {
            w_short(d & PyLong_MARSHAL_MASK, p);
            d >>= PyLong_MARSHAL_SHIFT;
        }
        assert (d == 0);
    }
    d = ob->ob_digit[n-1];
    do {
        w_short(d & PyLong_MARSHAL_MASK, p);
        d >>= PyLong_MARSHAL_SHIFT;
    } while (d != 0);
}

static int
w_ref(PyObject *v, char *flag, WFILE *p)
{
    _Py_hashtable_entry_t *entry;
    int w;

    if (p->version < 3 || p->hashtable == NULL)
        return 0; /* not writing object references */

    /* if it has only one reference, it definitely isn't shared */
    if (Py_REFCNT(v) == 1)
        return 0;

    entry = _Py_HASHTABLE_GET_ENTRY(p->hashtable, v);
    if (entry != NULL) {
        /* write the reference index to the stream */
        _Py_HASHTABLE_ENTRY_READ_DATA(p->hashtable, entry, w);
        /* we don't store "long" indices in the dict */
        assert(0 <= w && w <= 0x7fffffff);
        w_byte(TYPE_REF, p);
        w_long(w, p);
        return 1;
    } else {
        size_t s = p->hashtable->entries;
        /* we don't support long indices */
        if (s >= 0x7fffffff) {
            PyErr_SetString(PyExc_ValueError, "too many objects");
            goto err;
        }
        w = (int)s;
        Py_INCREF(v);
        if (_Py_HASHTABLE_SET(p->hashtable, v, w) < 0) {
            Py_DECREF(v);
            goto err;
        }
        *flag |= FLAG_REF;
        return 0;
    }
err:
    p->error = WFERR_UNMARSHALLABLE;
    return 1;
}

static void
w_complex_object(PyObject *v, char flag, WFILE *p);

static void
w_object(PyObject *v, WFILE *p)
{
    char flag = '\0';

    p->depth++;

    if (p->depth > MAX_MARSHAL_STACK_DEPTH) {
        p->error = WFERR_NESTEDTOODEEP;
    }
    else if (v == NULL) {
        w_byte(TYPE_NULL, p);
    }
    else if (v == Py_None) {
        w_byte(TYPE_NONE, p);
    }
    else if (v == PyExc_StopIteration) {
        w_byte(TYPE_STOPITER, p);
    }
    else if (v == Py_Ellipsis) {
        w_byte(TYPE_ELLIPSIS, p);
    }
    else if (v == Py_False) {
        w_byte(TYPE_FALSE, p);
    }
    else if (v == Py_True) {
        w_byte(TYPE_TRUE, p);
    }
    else if (!w_ref(v, &flag, p))
        w_complex_object(v, flag, p);

    p->depth--;
}

static void
w_complex_object(PyObject *v, char flag, WFILE *p)
{
    Py_ssize_t i, n;

    if (PyLong_CheckExact(v)) {
        long x = PyLong_AsLong(v);
        if ((x == -1)  && PyErr_Occurred()) {
            PyLongObject *ob = (PyLongObject *)v;
            PyErr_Clear();
            w_PyLong(ob, flag, p);
        }
        else {
#if SIZEOF_LONG > 4
            long y = Py_ARITHMETIC_RIGHT_SHIFT(long, x, 31);
            if (y && y != -1) {
                /* Too large for TYPE_INT */
                w_PyLong((PyLongObject*)v, flag, p);
            }
            else
#endif
            {
                W_TYPE(TYPE_INT, p);
                w_long(x, p);
            }
        }
    }
    else if (PyFloat_CheckExact(v)) {
        if (p->version > 1) {
            unsigned char buf[8];
            if (_PyFloat_Pack8(PyFloat_AsDouble(v),
                               buf, 1) < 0) {
                p->error = WFERR_UNMARSHALLABLE;
                return;
            }
            W_TYPE(TYPE_BINARY_FLOAT, p);
            w_string((char*)buf, 8, p);
        }
        else {
            char *buf = PyOS_double_to_string(PyFloat_AS_DOUBLE(v),
                                              'g', 17, 0, NULL);
            if (!buf) {
                p->error = WFERR_NOMEMORY;
                return;
            }
            n = strlen(buf);
            W_TYPE(TYPE_FLOAT, p);
            w_byte((int)n, p);
            w_string(buf, n, p);
            PyMem_Free(buf);
        }
    }
    else if (PyComplex_CheckExact(v)) {
        if (p->version > 1) {
            unsigned char buf[8];
            if (_PyFloat_Pack8(PyComplex_RealAsDouble(v),
                               buf, 1) < 0) {
                p->error = WFERR_UNMARSHALLABLE;
                return;
            }
            W_TYPE(TYPE_BINARY_COMPLEX, p);
            w_string((char*)buf, 8, p);
            if (_PyFloat_Pack8(PyComplex_ImagAsDouble(v),
                               buf, 1) < 0) {
                p->error = WFERR_UNMARSHALLABLE;
                return;
            }
            w_string((char*)buf, 8, p);
        }
        else {
            char *buf;
            W_TYPE(TYPE_COMPLEX, p);
            buf = PyOS_double_to_string(PyComplex_RealAsDouble(v),
                                        'g', 17, 0, NULL);
            if (!buf) {
                p->error = WFERR_NOMEMORY;
                return;
            }
            n = strlen(buf);
            w_byte((int)n, p);
            w_string(buf, n, p);
            PyMem_Free(buf);
            buf = PyOS_double_to_string(PyComplex_ImagAsDouble(v),
                                        'g', 17, 0, NULL);
            if (!buf) {
                p->error = WFERR_NOMEMORY;
                return;
            }
            n = strlen(buf);
            w_byte((int)n, p);
            w_string(buf, n, p);
            PyMem_Free(buf);
        }
    }
    else if (PyBytes_CheckExact(v)) {
        W_TYPE(TYPE_STRING, p);
        w_pstring(PyBytes_AS_STRING(v), PyBytes_GET_SIZE(v), p);
    }
    else if (PyUnicode_CheckExact(v)) {
        if (p->version >= 4 && PyUnicode_IS_ASCII(v)) {
            int is_short = PyUnicode_GET_LENGTH(v) < 256;
            if (is_short) {
                if (PyUnicode_CHECK_INTERNED(v))
                    W_TYPE(TYPE_SHORT_ASCII_INTERNED, p);
                else
                    W_TYPE(TYPE_SHORT_ASCII, p);
                w_short_pstring((char *) PyUnicode_1BYTE_DATA(v),
                                PyUnicode_GET_LENGTH(v), p);
            }
            else {
                if (PyUnicode_CHECK_INTERNED(v))
                    W_TYPE(TYPE_ASCII_INTERNED, p);
                else
                    W_TYPE(TYPE_ASCII, p);
                w_pstring((char *) PyUnicode_1BYTE_DATA(v),
                          PyUnicode_GET_LENGTH(v), p);
            }
        }
        else {
            PyObject *utf8;
            utf8 = PyUnicode_AsEncodedString(v, "utf8", "surrogatepass");
            if (utf8 == NULL) {
                p->depth--;
                p->error = WFERR_UNMARSHALLABLE;
                return;
            }
            if (p->version >= 3 &&  PyUnicode_CHECK_INTERNED(v))
                W_TYPE(TYPE_INTERNED, p);
            else
                W_TYPE(TYPE_UNICODE, p);
            w_pstring(PyBytes_AS_STRING(utf8), PyBytes_GET_SIZE(utf8), p);
            Py_DECREF(utf8);
        }
    }
    else if (PyTuple_CheckExact(v)) {
        n = PyTuple_Size(v);
        if (p->version >= 4 && n < 256) {
            W_TYPE(TYPE_SMALL_TUPLE, p);
            w_byte((unsigned char)n, p);
        }
        else {
            W_TYPE(TYPE_TUPLE, p);
            W_SIZE(n, p);
        }
        for (i = 0; i < n; i++) {
            w_object(PyTuple_GET_ITEM(v, i), p);
        }
    }
    else if (PyList_CheckExact(v)) {
        W_TYPE(TYPE_LIST, p);
        n = PyList_GET_SIZE(v);
        W_SIZE(n, p);
        for (i = 0; i < n; i++) {
            w_object(PyList_GET_ITEM(v, i), p);
        }
    }
    else if (PyDict_CheckExact(v)) {
        Py_ssize_t pos;
        PyObject *key, *value;
        W_TYPE(TYPE_DICT, p);
        /* This one is NULL object terminated! */
        pos = 0;
        while (PyDict_Next(v, &pos, &key, &value)) {
            w_object(key, p);
            w_object(value, p);
        }
        w_object((PyObject *)NULL, p);
    }
    else if (PyAnySet_CheckExact(v)) {
        PyObject *value, *it;

        if (PyObject_TypeCheck(v, &PySet_Type))
            W_TYPE(TYPE_SET, p);
        else
            W_TYPE(TYPE_FROZENSET, p);
        n = PyObject_Size(v);
        if (n == -1) {
            p->depth--;
            p->error = WFERR_UNMARSHALLABLE;
            return;
        }
        W_SIZE(n, p);
        it = PyObject_GetIter(v);
        if (it == NULL) {
            p->depth--;
            p->error = WFERR_UNMARSHALLABLE;
            return;
        }
        while ((value = PyIter_Next(it)) != NULL) {
            w_object(value, p);
            Py_DECREF(value);
        }
        Py_DECREF(it);
        if (PyErr_Occurred()) {
            p->depth--;
            p->error = WFERR_UNMARSHALLABLE;
            return;
        }
    }
    else if (PyCode_Check(v)) {
        PyCodeObject *co = (PyCodeObject *)v;
        PyObject *m1_code = NULL;
        PyObject *m1_lnotab = NULL;
        PyObject *m1_consts = NULL;
        int m1_split = 0;

        W_TYPE(TYPE_CODE, p);
        w_long(co->co_argcount, p);
        w_long(co->co_kwonlyargcount, p);
        w_long(co->co_nlocals, p);
        w_long(co->co_stacksize, p);
        w_long(co->co_flags, p);

        if (m1_custom_marshal_enabled()) {
            if (!m1_encode_code_bytes(co, &m1_code, &m1_split, &m1_lnotab, &m1_consts)) {
                p->depth--;
                if (PyErr_ExceptionMatches(PyExc_MemoryError)) {
                    p->error = WFERR_NOMEMORY;
                }
                else {
                    p->error = WFERR_UNMARSHALLABLE;
                }
                return;
            }

            w_long(m1_split, p);
            w_object(m1_code, p);
            Py_DECREF(m1_code);
            if (m1_consts != NULL) {
                /* peephole 折叠出的新常量：换掉 code 对象自己的常量表，而不是另外拿一份去写，
                 * 这样各常量的引用计数和官方一致，marshal 的 FLAG_REF 才对得上。 */
                Py_SETREF(co->co_consts, m1_consts);
            }
        }
        else {
            w_object(co->co_code, p);
        }

        w_object(co->co_consts, p);
        w_object(co->co_names, p);
        w_object(co->co_varnames, p);
        w_object(co->co_freevars, p);
        w_object(co->co_cellvars, p);
        w_object(co->co_filename, p);
        w_object(co->co_name, p);
        w_long(co->co_firstlineno, p);
        if (m1_lnotab != NULL) {
            /* 官方产物里 lnotab 从不带引用标记（每个都是新对象），这里直接内联写出，
             * 免得空表命中 b'' 单例被打上 FLAG_REF。 */
            w_byte(TYPE_STRING, p);
            w_pstring(PyBytes_AS_STRING(m1_lnotab), PyBytes_GET_SIZE(m1_lnotab), p);
            Py_DECREF(m1_lnotab);
        }
        else {
            w_object(co->co_lnotab, p);
        }
    }
    else if (PyObject_CheckBuffer(v)) {
        /* Write unknown bytes-like objects as a bytes object */
        Py_buffer view;
        if (PyObject_GetBuffer(v, &view, PyBUF_SIMPLE) != 0) {
            w_byte(TYPE_UNKNOWN, p);
            p->depth--;
            p->error = WFERR_UNMARSHALLABLE;
            return;
        }
        W_TYPE(TYPE_STRING, p);
        w_pstring(view.buf, view.len, p);
        PyBuffer_Release(&view);
    }
    else {
        W_TYPE(TYPE_UNKNOWN, p);
        p->error = WFERR_UNMARSHALLABLE;
    }
}

static int
w_init_refs(WFILE *wf, int version)
{
    if (version >= 3) {
        wf->hashtable = _Py_hashtable_new(sizeof(PyObject *), sizeof(int),
                                          _Py_hashtable_hash_ptr,
                                          _Py_hashtable_compare_direct);
        if (wf->hashtable == NULL) {
            PyErr_NoMemory();
            return -1;
        }
    }
    return 0;
}

static int
w_decref_entry(_Py_hashtable_t *ht, _Py_hashtable_entry_t *entry,
               void *Py_UNUSED(data))
{
    PyObject *entry_key;

    _Py_HASHTABLE_ENTRY_READ_KEY(ht, entry, entry_key);
    Py_XDECREF(entry_key);
    return 0;
}

static void
w_clear_refs(WFILE *wf)
{
    if (wf->hashtable != NULL) {
        _Py_hashtable_foreach(wf->hashtable, w_decref_entry, NULL);
        _Py_hashtable_destroy(wf->hashtable);
    }
}

/* version currently has no effect for writing ints. */
void
PyMarshal_WriteLongToFile(long x, FILE *fp, int version)
{
    char buf[4];
    WFILE wf;
    memset(&wf, 0, sizeof(wf));
    wf.fp = fp;
    wf.ptr = wf.buf = buf;
    wf.end = wf.ptr + sizeof(buf);
    wf.error = WFERR_OK;
    wf.version = version;
    w_long(x, &wf);
    w_flush(&wf);
}

void
PyMarshal_WriteObjectToFile(PyObject *x, FILE *fp, int version)
{
    char buf[BUFSIZ];
    WFILE wf;
    memset(&wf, 0, sizeof(wf));
    wf.fp = fp;
    wf.ptr = wf.buf = buf;
    wf.end = wf.ptr + sizeof(buf);
    wf.error = WFERR_OK;
    wf.version = version;
    if (w_init_refs(&wf, version))
        return; /* caller mush check PyErr_Occurred() */
    w_object(x, &wf);
    w_clear_refs(&wf);
    w_flush(&wf);
}

typedef struct {
    FILE *fp;
    int depth;
    PyObject *readable;  /* Stream-like object being read from */
    PyObject *current_filename;
    char *ptr;
    char *end;
    char *buf;
    Py_ssize_t buf_size;
    PyObject *refs;  /* a list */
} RFILE;

static const char *
r_string(Py_ssize_t n, RFILE *p)
{
    Py_ssize_t read = -1;

    if (p->ptr != NULL) {
        /* Fast path for loads() */
        char *res = p->ptr;
        Py_ssize_t left = p->end - p->ptr;
        if (left < n) {
            PyErr_SetString(PyExc_EOFError,
                            "marshal data too short");
            return NULL;
        }
        p->ptr += n;
        return res;
    }
    if (p->buf == NULL) {
        p->buf = PyMem_MALLOC(n);
        if (p->buf == NULL) {
            PyErr_NoMemory();
            return NULL;
        }
        p->buf_size = n;
    }
    else if (p->buf_size < n) {
        p->buf = PyMem_REALLOC(p->buf, n);
        if (p->buf == NULL) {
            PyErr_NoMemory();
            return NULL;
        }
        p->buf_size = n;
    }

    if (!p->readable) {
        assert(p->fp != NULL);
        read = fread(p->buf, 1, n, p->fp);
    }
    else {
        _Py_IDENTIFIER(readinto);
        PyObject *res, *mview;
        Py_buffer buf;

        if (PyBuffer_FillInfo(&buf, NULL, p->buf, n, 0, PyBUF_CONTIG) == -1)
            return NULL;
        mview = PyMemoryView_FromBuffer(&buf);
        if (mview == NULL)
            return NULL;

        res = _PyObject_CallMethodId(p->readable, &PyId_readinto, "N", mview);
        if (res != NULL) {
            read = PyNumber_AsSsize_t(res, PyExc_ValueError);
            Py_DECREF(res);
        }
    }
    if (read != n) {
        if (!PyErr_Occurred()) {
            if (read > n)
                PyErr_Format(PyExc_ValueError,
                             "read() returned too much data: "
                             "%zd bytes requested, %zd returned",
                             n, read);
            else
                PyErr_SetString(PyExc_EOFError,
                                "EOF read where not expected");
        }
        return NULL;
    }
    return p->buf;
}

static int
r_byte(RFILE *p)
{
    int c = EOF;

    if (p->ptr != NULL) {
        if (p->ptr < p->end)
            c = (unsigned char) *p->ptr++;
        return c;
    }
    if (!p->readable) {
        assert(p->fp);
        c = getc(p->fp);
    }
    else {
        const char *ptr = r_string(1, p);
        if (ptr != NULL)
            c = *(unsigned char *) ptr;
    }
    return c;
}

static int
r_short(RFILE *p)
{
    short x = -1;
    const unsigned char *buffer;

    buffer = (const unsigned char *) r_string(2, p);
    if (buffer != NULL) {
        x = buffer[0];
        x |= buffer[1] << 8;
        /* Sign-extension, in case short greater than 16 bits */
        x |= -(x & 0x8000);
    }
    return x;
}

static long
r_long(RFILE *p)
{
    long x = -1;
    const unsigned char *buffer;

    buffer = (const unsigned char *) r_string(4, p);
    if (buffer != NULL) {
        x = buffer[0];
        x |= (long)buffer[1] << 8;
        x |= (long)buffer[2] << 16;
        x |= (long)buffer[3] << 24;
#if SIZEOF_LONG > 4
        /* Sign extension for 64-bit machines */
        x |= -(x & 0x80000000L);
#endif
    }
    return x;
}

static PyObject *
r_PyLong(RFILE *p)
{
    PyLongObject *ob;
    long n, size, i;
    int j, md, shorts_in_top_digit;
    digit d;

    n = r_long(p);
    if (PyErr_Occurred())
        return NULL;
    if (n == 0)
        return (PyObject *)_PyLong_New(0);
    if (n < -SIZE32_MAX || n > SIZE32_MAX) {
        PyErr_SetString(PyExc_ValueError,
                       "bad marshal data (long size out of range)");
        return NULL;
    }

    size = 1 + (Py_ABS(n) - 1) / PyLong_MARSHAL_RATIO;
    shorts_in_top_digit = 1 + (Py_ABS(n) - 1) % PyLong_MARSHAL_RATIO;
    ob = _PyLong_New(size);
    if (ob == NULL)
        return NULL;

    Py_SIZE(ob) = n > 0 ? size : -size;

    for (i = 0; i < size-1; i++) {
        d = 0;
        for (j=0; j < PyLong_MARSHAL_RATIO; j++) {
            md = r_short(p);
            if (PyErr_Occurred()) {
                Py_DECREF(ob);
                return NULL;
            }
            if (md < 0 || md > PyLong_MARSHAL_BASE)
                goto bad_digit;
            d += (digit)md << j*PyLong_MARSHAL_SHIFT;
        }
        ob->ob_digit[i] = d;
    }

    d = 0;
    for (j=0; j < shorts_in_top_digit; j++) {
        md = r_short(p);
        if (PyErr_Occurred()) {
            Py_DECREF(ob);
            return NULL;
        }
        if (md < 0 || md > PyLong_MARSHAL_BASE)
            goto bad_digit;
        /* topmost marshal digit should be nonzero */
        if (md == 0 && j == shorts_in_top_digit - 1) {
            Py_DECREF(ob);
            PyErr_SetString(PyExc_ValueError,
                "bad marshal data (unnormalized long data)");
            return NULL;
        }
        d += (digit)md << j*PyLong_MARSHAL_SHIFT;
    }
    if (PyErr_Occurred()) {
        Py_DECREF(ob);
        return NULL;
    }
    /* top digit should be nonzero, else the resulting PyLong won't be
       normalized */
    ob->ob_digit[size-1] = d;
    return (PyObject *)ob;
  bad_digit:
    Py_DECREF(ob);
    PyErr_SetString(PyExc_ValueError,
                    "bad marshal data (digit out of range in long)");
    return NULL;
}

/* allocate the reflist index for a new object. Return -1 on failure */
static Py_ssize_t
r_ref_reserve(int flag, RFILE *p)
{
    if (flag) { /* currently only FLAG_REF is defined */
        Py_ssize_t idx = PyList_GET_SIZE(p->refs);
        if (idx >= 0x7ffffffe) {
            PyErr_SetString(PyExc_ValueError, "bad marshal data (index list too large)");
            return -1;
        }
        if (PyList_Append(p->refs, Py_None) < 0)
            return -1;
        return idx;
    } else
        return 0;
}

/* insert the new object 'o' to the reflist at previously
 * allocated index 'idx'.
 * 'o' can be NULL, in which case nothing is done.
 * if 'o' was non-NULL, and the function succeeds, 'o' is returned.
 * if 'o' was non-NULL, and the function fails, 'o' is released and
 * NULL returned. This simplifies error checking at the call site since
 * a single test for NULL for the function result is enough.
 */
static PyObject *
r_ref_insert(PyObject *o, Py_ssize_t idx, int flag, RFILE *p)
{
    if (o != NULL && flag) { /* currently only FLAG_REF is defined */
        PyObject *tmp = PyList_GET_ITEM(p->refs, idx);
        Py_INCREF(o);
        PyList_SET_ITEM(p->refs, idx, o);
        Py_DECREF(tmp);
    }
    return o;
}

/* combination of both above, used when an object can be
 * created whenever it is seen in the file, as opposed to
 * after having loaded its sub-objects.
 */
static PyObject *
r_ref(PyObject *o, int flag, RFILE *p)
{
    assert(flag & FLAG_REF);
    if (o == NULL)
        return NULL;
    if (PyList_Append(p->refs, o) < 0) {
        Py_DECREF(o); /* release the new object */
        return NULL;
    }
    return o;
}

static PyObject *
r_object(RFILE *p)
{
    /* NULL is a valid return value, it does not necessarily means that
       an exception is set. */
    PyObject *v, *v2;
    Py_ssize_t idx = 0;
    long i, n;
    int type, code = r_byte(p);
    int flag, is_interned = 0;
    PyObject *retval = NULL;

    if (code == EOF) {
        PyErr_SetString(PyExc_EOFError,
                        "EOF read where object expected");
        return NULL;
    }

    p->depth++;

    if (p->depth > MAX_MARSHAL_STACK_DEPTH) {
        p->depth--;
        PyErr_SetString(PyExc_ValueError, "recursion limit exceeded");
        return NULL;
    }

    flag = code & FLAG_REF;
    type = code & ~FLAG_REF;

#define R_REF(O) do{\
    if (flag) \
        O = r_ref(O, flag, p);\
} while (0)

    switch (type) {

    case TYPE_NULL:
        break;

    case TYPE_NONE:
        Py_INCREF(Py_None);
        retval = Py_None;
        break;

    case TYPE_STOPITER:
        Py_INCREF(PyExc_StopIteration);
        retval = PyExc_StopIteration;
        break;

    case TYPE_ELLIPSIS:
        Py_INCREF(Py_Ellipsis);
        retval = Py_Ellipsis;
        break;

    case TYPE_FALSE:
        Py_INCREF(Py_False);
        retval = Py_False;
        break;

    case TYPE_TRUE:
        Py_INCREF(Py_True);
        retval = Py_True;
        break;

    case TYPE_INT:
        n = r_long(p);
        retval = PyErr_Occurred() ? NULL : PyLong_FromLong(n);
        R_REF(retval);
        break;

    case TYPE_LONG:
        retval = r_PyLong(p);
        R_REF(retval);
        break;

    case TYPE_FLOAT:
        {
            char buf[256];
            const char *ptr;
            double dx;
            n = r_byte(p);
            if (n == EOF) {
                PyErr_SetString(PyExc_EOFError,
                    "EOF read where object expected");
                break;
            }
            ptr = r_string(n, p);
            if (ptr == NULL)
                break;
            memcpy(buf, ptr, n);
            buf[n] = '\0';
            dx = PyOS_string_to_double(buf, NULL, NULL);
            if (dx == -1.0 && PyErr_Occurred())
                break;
            retval = PyFloat_FromDouble(dx);
            R_REF(retval);
            break;
        }

    case TYPE_BINARY_FLOAT:
        {
            const unsigned char *buf;
            double x;
            buf = (const unsigned char *) r_string(8, p);
            if (buf == NULL)
                break;
            x = _PyFloat_Unpack8(buf, 1);
            if (x == -1.0 && PyErr_Occurred())
                break;
            retval = PyFloat_FromDouble(x);
            R_REF(retval);
            break;
        }

    case TYPE_COMPLEX:
        {
            char buf[256];
            const char *ptr;
            Py_complex c;
            n = r_byte(p);
            if (n == EOF) {
                PyErr_SetString(PyExc_EOFError,
                    "EOF read where object expected");
                break;
            }
            ptr = r_string(n, p);
            if (ptr == NULL)
                break;
            memcpy(buf, ptr, n);
            buf[n] = '\0';
            c.real = PyOS_string_to_double(buf, NULL, NULL);
            if (c.real == -1.0 && PyErr_Occurred())
                break;
            n = r_byte(p);
            if (n == EOF) {
                PyErr_SetString(PyExc_EOFError,
                    "EOF read where object expected");
                break;
            }
            ptr = r_string(n, p);
            if (ptr == NULL)
                break;
            memcpy(buf, ptr, n);
            buf[n] = '\0';
            c.imag = PyOS_string_to_double(buf, NULL, NULL);
            if (c.imag == -1.0 && PyErr_Occurred())
                break;
            retval = PyComplex_FromCComplex(c);
            R_REF(retval);
            break;
        }

    case TYPE_BINARY_COMPLEX:
        {
            const unsigned char *buf;
            Py_complex c;
            buf = (const unsigned char *) r_string(8, p);
            if (buf == NULL)
                break;
            c.real = _PyFloat_Unpack8(buf, 1);
            if (c.real == -1.0 && PyErr_Occurred())
                break;
            buf = (const unsigned char *) r_string(8, p);
            if (buf == NULL)
                break;
            c.imag = _PyFloat_Unpack8(buf, 1);
            if (c.imag == -1.0 && PyErr_Occurred())
                break;
            retval = PyComplex_FromCComplex(c);
            R_REF(retval);
            break;
        }

    case TYPE_STRING:
        {
            const char *ptr;
            n = r_long(p);
            if (PyErr_Occurred())
                break;
            if (n < 0 || n > SIZE32_MAX) {
                PyErr_SetString(PyExc_ValueError, "bad marshal data (bytes object size out of range)");
                break;
            }
            v = PyBytes_FromStringAndSize((char *)NULL, n);
            if (v == NULL)
                break;
            ptr = r_string(n, p);
            if (ptr == NULL) {
                Py_DECREF(v);
                break;
            }
            memcpy(PyBytes_AS_STRING(v), ptr, n);
            retval = v;
            R_REF(retval);
            break;
        }

    case TYPE_ASCII_INTERNED:
        is_interned = 1;
        /* fall through */
    case TYPE_ASCII:
        n = r_long(p);
        if (PyErr_Occurred())
            break;
        if (n < 0 || n > SIZE32_MAX) {
            PyErr_SetString(PyExc_ValueError, "bad marshal data (string size out of range)");
            break;
        }
        goto _read_ascii;

    case TYPE_SHORT_ASCII_INTERNED:
        is_interned = 1;
        /* fall through */
    case TYPE_SHORT_ASCII:
        n = r_byte(p);
        if (n == EOF) {
            PyErr_SetString(PyExc_EOFError,
                "EOF read where object expected");
            break;
        }
    _read_ascii:
        {
            const char *ptr;
            ptr = r_string(n, p);
            if (ptr == NULL)
                break;
            v = PyUnicode_FromKindAndData(PyUnicode_1BYTE_KIND, ptr, n);
            if (v == NULL)
                break;
            if (is_interned)
                PyUnicode_InternInPlace(&v);
            retval = v;
            R_REF(retval);
            break;
        }

    case TYPE_INTERNED:
        is_interned = 1;
        /* fall through */
    case TYPE_UNICODE:
        {
        const char *buffer;

        n = r_long(p);
        if (PyErr_Occurred())
            break;
        if (n < 0 || n > SIZE32_MAX) {
            PyErr_SetString(PyExc_ValueError, "bad marshal data (string size out of range)");
            break;
        }
        if (n != 0) {
            buffer = r_string(n, p);
            if (buffer == NULL)
                break;
            v = PyUnicode_DecodeUTF8(buffer, n, "surrogatepass");
        }
        else {
            v = PyUnicode_New(0, 0);
        }
        if (v == NULL)
            break;
        if (is_interned)
            PyUnicode_InternInPlace(&v);
        retval = v;
        R_REF(retval);
        break;
        }

    case TYPE_SMALL_TUPLE:
        n = (unsigned char) r_byte(p);
        if (PyErr_Occurred())
            break;
        goto _read_tuple;
    case TYPE_TUPLE:
        n = r_long(p);
        if (PyErr_Occurred())
            break;
        if (n < 0 || n > SIZE32_MAX) {
            PyErr_SetString(PyExc_ValueError, "bad marshal data (tuple size out of range)");
            break;
        }
    _read_tuple:
        v = PyTuple_New(n);
        R_REF(v);
        if (v == NULL)
            break;

        for (i = 0; i < n; i++) {
            v2 = r_object(p);
            if ( v2 == NULL ) {
                if (!PyErr_Occurred())
                    PyErr_SetString(PyExc_TypeError,
                        "NULL object in marshal data for tuple");
                Py_DECREF(v);
                v = NULL;
                break;
            }
            PyTuple_SET_ITEM(v, i, v2);
        }
        retval = v;
        break;

    case TYPE_LIST:
        n = r_long(p);
        if (PyErr_Occurred())
            break;
        if (n < 0 || n > SIZE32_MAX) {
            PyErr_SetString(PyExc_ValueError, "bad marshal data (list size out of range)");
            break;
        }
        v = PyList_New(n);
        R_REF(v);
        if (v == NULL)
            break;
        for (i = 0; i < n; i++) {
            v2 = r_object(p);
            if ( v2 == NULL ) {
                if (!PyErr_Occurred())
                    PyErr_SetString(PyExc_TypeError,
                        "NULL object in marshal data for list");
                Py_DECREF(v);
                v = NULL;
                break;
            }
            PyList_SET_ITEM(v, i, v2);
        }
        retval = v;
        break;

    case TYPE_DICT:
        v = PyDict_New();
        R_REF(v);
        if (v == NULL)
            break;
        for (;;) {
            PyObject *key, *val;
            key = r_object(p);
            if (key == NULL)
                break;
            val = r_object(p);
            if (val == NULL) {
                Py_DECREF(key);
                break;
            }
            if (PyDict_SetItem(v, key, val) < 0) {
                Py_DECREF(key);
                Py_DECREF(val);
                break;
            }
            Py_DECREF(key);
            Py_DECREF(val);
        }
        if (PyErr_Occurred()) {
            Py_DECREF(v);
            v = NULL;
        }
        retval = v;
        break;

    case TYPE_SET:
    case TYPE_FROZENSET:
        n = r_long(p);
        if (PyErr_Occurred())
            break;
        if (n < 0 || n > SIZE32_MAX) {
            PyErr_SetString(PyExc_ValueError, "bad marshal data (set size out of range)");
            break;
        }

        if (n == 0 && type == TYPE_FROZENSET) {
            /* call frozenset() to get the empty frozenset singleton */
            v = PyObject_CallFunction((PyObject*)&PyFrozenSet_Type, NULL);
            if (v == NULL)
                break;
            R_REF(v);
            retval = v;
        }
        else {
            v = (type == TYPE_SET) ? PySet_New(NULL) : PyFrozenSet_New(NULL);
            if (type == TYPE_SET) {
                R_REF(v);
            } else {
                /* must use delayed registration of frozensets because they must
                 * be init with a refcount of 1
                 */
                idx = r_ref_reserve(flag, p);
                if (idx < 0)
                    Py_CLEAR(v); /* signal error */
            }
            if (v == NULL)
                break;

            for (i = 0; i < n; i++) {
                v2 = r_object(p);
                if ( v2 == NULL ) {
                    if (!PyErr_Occurred())
                        PyErr_SetString(PyExc_TypeError,
                            "NULL object in marshal data for set");
                    Py_DECREF(v);
                    v = NULL;
                    break;
                }
                if (PySet_Add(v, v2) == -1) {
                    Py_DECREF(v);
                    Py_DECREF(v2);
                    v = NULL;
                    break;
                }
                Py_DECREF(v2);
            }
            if (type != TYPE_SET)
                v = r_ref_insert(v, idx, flag, p);
            retval = v;
        }
        break;

    case TYPE_CODE:
        {
            int argcount;
            int kwonlyargcount;
            int nlocals;
            int stacksize;
            int flags;
            PyObject *code = NULL;
            PyObject *consts = NULL;
            PyObject *names = NULL;
            PyObject *varnames = NULL;
            PyObject *freevars = NULL;
            PyObject *cellvars = NULL;
            PyObject *filename = NULL;
            PyObject *name = NULL;
            int firstlineno;
            PyObject *lnotab = NULL;

            idx = r_ref_reserve(flag, p);
            if (idx < 0)
                break;

            v = NULL;

            /* XXX ignore long->int overflows for now */
            argcount = (int)r_long(p);
            if (PyErr_Occurred())
                goto code_error;
            kwonlyargcount = (int)r_long(p);
            if (PyErr_Occurred())
                goto code_error;
            nlocals = (int)r_long(p);
            if (PyErr_Occurred())
                goto code_error;
            stacksize = (int)r_long(p);
            if (PyErr_Occurred())
                goto code_error;
            flags = (int)r_long(p);
            if (PyErr_Occurred())
                goto code_error;
            code = r_object(p);
            if (code == NULL)
                goto code_error;
            consts = r_object(p);
            if (consts == NULL)
                goto code_error;
            names = r_object(p);
            if (names == NULL)
                goto code_error;
            varnames = r_object(p);
            if (varnames == NULL)
                goto code_error;
            freevars = r_object(p);
            if (freevars == NULL)
                goto code_error;
            cellvars = r_object(p);
            if (cellvars == NULL)
                goto code_error;
            filename = r_object(p);
            if (filename == NULL)
                goto code_error;
            if (PyUnicode_CheckExact(filename)) {
                if (p->current_filename != NULL) {
                    if (!PyUnicode_Compare(filename, p->current_filename)) {
                        Py_DECREF(filename);
                        Py_INCREF(p->current_filename);
                        filename = p->current_filename;
                    }
                }
                else {
                    p->current_filename = filename;
                }
            }
            name = r_object(p);
            if (name == NULL)
                goto code_error;
            firstlineno = (int)r_long(p);
            if (firstlineno == -1 && PyErr_Occurred())
                break;
            lnotab = r_object(p);
            if (lnotab == NULL)
                goto code_error;

            v = (PyObject *) PyCode_New(
                            argcount, kwonlyargcount,
                            nlocals, stacksize, flags,
                            code, consts, names, varnames,
                            freevars, cellvars, filename, name,
                            firstlineno, lnotab);
            v = r_ref_insert(v, idx, flag, p);

          code_error:
            Py_XDECREF(code);
            Py_XDECREF(consts);
            Py_XDECREF(names);
            Py_XDECREF(varnames);
            Py_XDECREF(freevars);
            Py_XDECREF(cellvars);
            Py_XDECREF(filename);
            Py_XDECREF(name);
            Py_XDECREF(lnotab);
        }
        retval = v;
        break;

    case TYPE_REF:
        n = r_long(p);
        if (n < 0 || n >= PyList_GET_SIZE(p->refs)) {
            if (n == -1 && PyErr_Occurred())
                break;
            PyErr_SetString(PyExc_ValueError, "bad marshal data (invalid reference)");
            break;
        }
        v = PyList_GET_ITEM(p->refs, n);
        if (v == Py_None) {
            PyErr_SetString(PyExc_ValueError, "bad marshal data (invalid reference)");
            break;
        }
        Py_INCREF(v);
        retval = v;
        break;

    default:
        /* Bogus data got written, which isn't ideal.
           This will let you keep working and recover. */
        PyErr_SetString(PyExc_ValueError, "bad marshal data (unknown type code)");
        break;

    }
    p->depth--;
    return retval;
}

static PyObject *
read_object(RFILE *p)
{
    PyObject *v;
    if (PyErr_Occurred()) {
        fprintf(stderr, "XXX readobject called with exception set\n");
        return NULL;
    }
    v = r_object(p);
    if (v == NULL && !PyErr_Occurred())
        PyErr_SetString(PyExc_TypeError, "NULL object in marshal data for object");
    return v;
}

int
PyMarshal_ReadShortFromFile(FILE *fp)
{
    RFILE rf;
    int res;
    assert(fp);
    rf.readable = NULL;
    rf.fp = fp;
    rf.current_filename = NULL;
    rf.end = rf.ptr = NULL;
    rf.buf = NULL;
    res = r_short(&rf);
    if (rf.buf != NULL)
        PyMem_FREE(rf.buf);
    return res;
}

long
PyMarshal_ReadLongFromFile(FILE *fp)
{
    RFILE rf;
    long res;
    rf.fp = fp;
    rf.readable = NULL;
    rf.current_filename = NULL;
    rf.ptr = rf.end = NULL;
    rf.buf = NULL;
    res = r_long(&rf);
    if (rf.buf != NULL)
        PyMem_FREE(rf.buf);
    return res;
}

/* Return size of file in bytes; < 0 if unknown or INT_MAX if too big */
static off_t
getfilesize(FILE *fp)
{
    struct _Py_stat_struct st;
    if (_Py_fstat_noraise(fileno(fp), &st) != 0)
        return -1;
#if SIZEOF_OFF_T == 4
    else if (st.st_size >= INT_MAX)
        return (off_t)INT_MAX;
#endif
    else
        return (off_t)st.st_size;
}

/* If we can get the size of the file up-front, and it's reasonably small,
 * read it in one gulp and delegate to ...FromString() instead.  Much quicker
 * than reading a byte at a time from file; speeds .pyc imports.
 * CAUTION:  since this may read the entire remainder of the file, don't
 * call it unless you know you're done with the file.
 */
PyObject *
PyMarshal_ReadLastObjectFromFile(FILE *fp)
{
/* REASONABLE_FILE_LIMIT is by defn something big enough for Tkinter.pyc. */
#define REASONABLE_FILE_LIMIT (1L << 18)
    off_t filesize;
    filesize = getfilesize(fp);
    if (filesize > 0 && filesize <= REASONABLE_FILE_LIMIT) {
        char* pBuf = (char *)PyMem_MALLOC(filesize);
        if (pBuf != NULL) {
            size_t n = fread(pBuf, 1, (size_t)filesize, fp);
            PyObject* v = PyMarshal_ReadObjectFromString(pBuf, n);
            PyMem_FREE(pBuf);
            return v;
        }

    }
    /* We don't have fstat, or we do but the file is larger than
     * REASONABLE_FILE_LIMIT or malloc failed -- read a byte at a time.
     */
    return PyMarshal_ReadObjectFromFile(fp);

#undef REASONABLE_FILE_LIMIT
}

PyObject *
PyMarshal_ReadObjectFromFile(FILE *fp)
{
    RFILE rf;
    PyObject *result;
    rf.fp = fp;
    rf.readable = NULL;
    rf.current_filename = NULL;
    rf.depth = 0;
    rf.ptr = rf.end = NULL;
    rf.buf = NULL;
    rf.refs = PyList_New(0);
    if (rf.refs == NULL)
        return NULL;
    result = r_object(&rf);
    Py_DECREF(rf.refs);
    if (rf.buf != NULL)
        PyMem_FREE(rf.buf);
    return result;
}

PyObject *
PyMarshal_ReadObjectFromString(const char *str, Py_ssize_t len)
{
    RFILE rf;
    PyObject *result;
    rf.fp = NULL;
    rf.readable = NULL;
    rf.current_filename = NULL;
    rf.ptr = (char *)str;
    rf.end = (char *)str + len;
    rf.buf = NULL;
    rf.depth = 0;
    rf.refs = PyList_New(0);
    if (rf.refs == NULL)
        return NULL;
    result = r_object(&rf);
    Py_DECREF(rf.refs);
    if (rf.buf != NULL)
        PyMem_FREE(rf.buf);
    return result;
}

PyObject *
PyMarshal_WriteObjectToString(PyObject *x, int version)
{
    WFILE wf;

    memset(&wf, 0, sizeof(wf));
    wf.str = PyBytes_FromStringAndSize((char *)NULL, 50);
    if (wf.str == NULL)
        return NULL;
    wf.ptr = wf.buf = PyBytes_AS_STRING((PyBytesObject *)wf.str);
    wf.end = wf.ptr + PyBytes_Size(wf.str);
    wf.error = WFERR_OK;
    wf.version = version;
    if (w_init_refs(&wf, version)) {
        Py_DECREF(wf.str);
        return NULL;
    }
    w_object(x, &wf);
    w_clear_refs(&wf);
    if (wf.str != NULL) {
        char *base = PyBytes_AS_STRING((PyBytesObject *)wf.str);
        if (wf.ptr - base > PY_SSIZE_T_MAX) {
            Py_DECREF(wf.str);
            PyErr_SetString(PyExc_OverflowError,
                            "too much marshal data for a bytes object");
            return NULL;
        }
        if (_PyBytes_Resize(&wf.str, (Py_ssize_t)(wf.ptr - base)) < 0)
            return NULL;
    }
    if (wf.error != WFERR_OK) {
        Py_XDECREF(wf.str);
        if (wf.error == WFERR_NOMEMORY)
            PyErr_NoMemory();
        else
            PyErr_SetString(PyExc_ValueError,
              (wf.error==WFERR_UNMARSHALLABLE)?"unmarshallable object"
               :"object too deeply nested to marshal");
        return NULL;
    }
    return wf.str;
}

/* And an interface for Python programs... */

static PyObject *
marshal_dump(PyObject *self, PyObject *args)
{
    /* XXX Quick hack -- need to do this differently */
    PyObject *x;
    PyObject *f;
    int version = Py_MARSHAL_VERSION;
    PyObject *s;
    PyObject *res;
    _Py_IDENTIFIER(write);

    if (!PyArg_ParseTuple(args, "OO|i:dump", &x, &f, &version))
        return NULL;
    s = PyMarshal_WriteObjectToString(x, version);
    if (s == NULL)
        return NULL;
    res = _PyObject_CallMethodId(f, &PyId_write, "O", s);
    Py_DECREF(s);
    return res;
}

PyDoc_STRVAR(dump_doc,
"dump(value, file[, version])\n\
\n\
Write the value on the open file. The value must be a supported type.\n\
The file must be a writeable binary file.\n\
\n\
If the value has (or contains an object that has) an unsupported type, a\n\
ValueError exception is raised - but garbage data will also be written\n\
to the file. The object will not be properly read back by load()\n\
\n\
The version argument indicates the data format that dump should use.");

static PyObject *
marshal_load(PyObject *self, PyObject *f)
{
    PyObject *data, *result;
    _Py_IDENTIFIER(read);
    RFILE rf;

    /*
     * Make a call to the read method, but read zero bytes.
     * This is to ensure that the object passed in at least
     * has a read method which returns bytes.
     * This can be removed if we guarantee good error handling
     * for r_string()
     */
    data = _PyObject_CallMethodId(f, &PyId_read, "i", 0);
    if (data == NULL)
        return NULL;
    if (!PyBytes_Check(data)) {
        PyErr_Format(PyExc_TypeError,
                     "f.read() returned not bytes but %.100s",
                     data->ob_type->tp_name);
        result = NULL;
    }
    else {
        rf.depth = 0;
        rf.fp = NULL;
        rf.readable = f;
        rf.current_filename = NULL;
        rf.ptr = rf.end = NULL;
        rf.buf = NULL;
        if ((rf.refs = PyList_New(0)) != NULL) {
            result = read_object(&rf);
            Py_DECREF(rf.refs);
            if (rf.buf != NULL)
                PyMem_FREE(rf.buf);
        } else
            result = NULL;
    }
    Py_DECREF(data);
    return result;
}

PyDoc_STRVAR(load_doc,
"load(file)\n\
\n\
Read one value from the open file and return it. If no valid value is\n\
read (e.g. because the data has a different Python version's\n\
incompatible marshal format), raise EOFError, ValueError or TypeError.\n\
The file must be a readable binary file.\n\
\n\
Note: If an object containing an unsupported type was marshalled with\n\
dump(), load() will substitute None for the unmarshallable type.");


static PyObject *
marshal_dumps(PyObject *self, PyObject *args)
{
    PyObject *x;
    int version = Py_MARSHAL_VERSION;
    if (!PyArg_ParseTuple(args, "O|i:dumps", &x, &version))
        return NULL;
    return PyMarshal_WriteObjectToString(x, version);
}

PyDoc_STRVAR(dumps_doc,
"dumps(value[, version])\n\
\n\
Return the bytes object that would be written to a file by dump(value, file).\n\
The value must be a supported type. Raise a ValueError exception if\n\
value has (or contains an object that has) an unsupported type.\n\
\n\
The version argument indicates the data format that dumps should use.");


static PyObject *
marshal_loads(PyObject *self, PyObject *args)
{
    RFILE rf;
    Py_buffer p;
    char *s;
    Py_ssize_t n;
    PyObject* result;
    if (!PyArg_ParseTuple(args, "y*:loads", &p))
        return NULL;
    s = p.buf;
    n = p.len;
    rf.fp = NULL;
    rf.readable = NULL;
    rf.current_filename = NULL;
    rf.ptr = s;
    rf.end = s + n;
    rf.depth = 0;
    if ((rf.refs = PyList_New(0)) == NULL)
        return NULL;
    result = read_object(&rf);
    PyBuffer_Release(&p);
    Py_DECREF(rf.refs);
    return result;
}

PyDoc_STRVAR(loads_doc,
"loads(bytes)\n\
\n\
Convert the bytes-like object to a value. If no valid value is found,\n\
raise EOFError, ValueError or TypeError. Extra bytes in the input are\n\
ignored.");

static PyMethodDef marshal_methods[] = {
    {"dump",            marshal_dump,   METH_VARARGS,   dump_doc},
    {"load",            marshal_load,   METH_O,         load_doc},
    {"dumps",           marshal_dumps,  METH_VARARGS,   dumps_doc},
    {"loads",           marshal_loads,  METH_VARARGS,   loads_doc},
    {NULL,              NULL}           /* sentinel */
};


PyDoc_STRVAR(module_doc,
"This module contains functions that can read and write Python values in\n\
a binary format. The format is specific to Python, but independent of\n\
machine architecture issues.\n\
\n\
Not all Python object types are supported; in general, only objects\n\
whose value is independent from a particular invocation of Python can be\n\
written and read by this module. The following types are supported:\n\
None, integers, floating point numbers, strings, bytes, bytearrays,\n\
tuples, lists, sets, dictionaries, and code objects, where it\n\
should be understood that tuples, lists and dictionaries are only\n\
supported as long as the values contained therein are themselves\n\
supported; and recursive lists and dictionaries should not be written\n\
(they will cause infinite loops).\n\
\n\
Variables:\n\
\n\
version -- indicates the format that the module uses. Version 0 is the\n\
    historical format, version 1 shares interned strings and version 2\n\
    uses a binary format for floating point numbers.\n\
    Version 3 shares common object references (New in version 3.4).\n\
\n\
Functions:\n\
\n\
dump() -- write value to a file\n\
load() -- read value from a file\n\
dumps() -- marshal value as a bytes object\n\
loads() -- read value from a bytes-like object");



static struct PyModuleDef marshalmodule = {
    PyModuleDef_HEAD_INIT,
    "marshal",
    module_doc,
    0,
    marshal_methods,
    NULL,
    NULL,
    NULL,
    NULL
};

PyMODINIT_FUNC
PyMarshal_Init(void)
{
    PyObject *mod = PyModule_Create(&marshalmodule);
    if (mod == NULL)
        return NULL;
    PyModule_AddIntConstant(mod, "version", Py_MARSHAL_VERSION);
    return mod;
}
