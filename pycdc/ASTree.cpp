#include <cstring>
#include <cstdint>
#include <stdexcept>
#include <unordered_set>
#include <map>
#include <set>
#include <functional>
#include "ASTree.h"
#include "FastStack.h"
#include "pyc_numeric.h"
#include "bytecode.h"

// This must be a triple quote (''' or """), to handle interpolated string literals containing the opposite quote style.
// E.g. f'''{"interpolated "123' literal"}'''    -> valid.
// E.g. f"""{"interpolated "123' literal"}"""    -> valid.
// E.g. f'{"interpolated "123' literal"}'        -> invalid, unescaped quotes in literal.
// E.g. f'{"interpolated \"123\' literal"}'      -> invalid, f-string expression does not allow backslash.
// NOTE: Nested f-strings not supported.
#define F_STRING_QUOTE "'''"

static void append_to_chain_store(const PycRef<ASTNode>& chainStore,
        PycRef<ASTNode> item, FastStack& stack, const PycRef<ASTBlock>& curblock);

/* Use this to determine if an error occurred (and therefore, if we should
 * avoid cleaning the output tree) */
static bool cleanBuild;

/* Use this to prevent printing return keywords and newlines in lambdas. */
static bool inLambda = false;

/* Use this to keep track of whether we need to print out any docstring and
 * the list of global variables that we are using (such as inside a function). */
static bool printDocstringAndGlobals = false;

/* Use this to keep track of whether we need to print a class or module docstring */
static bool printClassDocstring = true;

// shortcut for all top/pop calls
static PycRef<ASTNode> StackPopTop(FastStack& stack)
{
    const auto node(stack.top());
    stack.pop();
    return node;
}

static void append_tuple_unpack_item(ASTTuple::value_t& values, const PycRef<ASTNode>& item)
{
    if (item != nullptr && item.type() == ASTNode::NODE_TUPLE) {
        const auto tuple = item.cast<ASTTuple>();
        for (const auto& value : tuple->values())
            values.emplace_back(value);
        return;
    }

    values.emplace_back(new ASTStarred(item));
}

static void append_list_unpack_item(ASTList::value_t& values, const PycRef<ASTNode>& item)
{
    if (item != nullptr && item.type() == ASTNode::NODE_LIST) {
        const auto list = item.cast<ASTList>();
        for (const auto& value : list->values())
            values.emplace_back(value);
        return;
    }

    values.emplace_back(new ASTStarred(item));
}

static void append_set_unpack_item(ASTSet::value_t& values, const PycRef<ASTNode>& item)
{
    if (item != nullptr && item.type() == ASTNode::NODE_SET) {
        const auto set = item.cast<ASTSet>();
        for (const auto& value : set->values())
            values.emplace_back(value);
        return;
    }

    values.emplace_back(new ASTStarred(item));
}

static void append_map_unpack_item(ASTMap* map, const PycRef<ASTNode>& item)
{
    if (item != nullptr && item.type() == ASTNode::NODE_MAP) {
        const auto src = item.cast<ASTMap>();
        for (const auto& entry : src->values())
            map->add(entry.first, entry.second);
        return;
    }

    map->add_unpack(item);
}

/* A string constant usable as a keyword argument name. */
static bool is_identifier_const(const PycRef<PycObject>& k)
{
    if (k == nullptr)
        return false;
    switch (k.type()) {
    case PycObject::TYPE_STRING: case PycObject::TYPE_UNICODE:
    case PycObject::TYPE_INTERNED: case PycObject::TYPE_ASCII:
    case PycObject::TYPE_ASCII_INTERNED: case PycObject::TYPE_SHORT_ASCII:
    case PycObject::TYPE_SHORT_ASCII_INTERNED:
        break;
    default:
        return false;
    }
    std::string s = k.cast<PycString>()->strValue();
    if (s.empty())
        return false;
    for (size_t i = 0; i < s.size(); ++i) {
        unsigned char c = (unsigned char)s[i];
        bool ok = c == '_' || c >= 0x80 || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
               || (i > 0 && c >= '0' && c <= '9');
        if (!ok)
            return false;
    }
    static const char* const kw[] = {
        "False", "None", "True", "and", "as", "assert", "async", "await", "break",
        "class", "continue", "def", "del", "elif", "else", "except", "finally",
        "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal",
        "not", "or", "pass", "raise", "return", "try", "while", "with", "yield" };
    for (const char* w : kw)
        if (s == w)
            return false;
    return true;
}

/* `f(a, k=v, **x, j=w)` reaches CALL_FUNCTION_EX as one merged mapping
   (BUILD_MAP_UNPACK_WITH_CALL over const-key maps and the `**` operands).
   Spread it back into keyword arguments - a null key is a `**` operand -
   instead of printing `f(a, **{'k': v, **x, 'j': w})`, which isn't even
   valid when x is `a or b`.  False (and `out` untouched) if some key isn't
   an identifier. */
static bool expand_call_kwargs(const PycRef<ASTNode>& kw, ASTCall::kwparam_t& out)
{
    ASTCall::kwparam_t tmp;
    std::function<bool(const PycRef<ASTNode>&)> walk = [&](const PycRef<ASTNode>& n) -> bool {
        if (n == nullptr)
            return false;
        if (n.type() == ASTNode::NODE_CONST_MAP) {
            PycRef<ASTConstMap> cm = n.cast<ASTConstMap>();
            PycRef<ASTObject> ko = cm->keys().try_cast<ASTObject>();
            if (ko == nullptr || (ko->object().type() != PycObject::TYPE_TUPLE
                                  && ko->object().type() != PycObject::TYPE_SMALL_TUPLE))
                return false;
            PycTuple::value_t keys = ko->object().cast<PycTuple>()->values();
            ASTConstMap::values_t values = cm->values();   /* reversed */
            for (const auto& key : keys) {
                if (!is_identifier_const(key) || values.empty())
                    return false;
                tmp.emplace_back(new ASTObject(key), values.back());
                values.pop_back();
            }
            return true;
        }
        if (n.type() == ASTNode::NODE_MAP) {
            for (const auto& entry : n.cast<ASTMap>()->values()) {
                if (entry.first == nullptr) {
                    if (entry.second != nullptr
                            && (entry.second.type() == ASTNode::NODE_MAP
                                || entry.second.type() == ASTNode::NODE_CONST_MAP)) {
                        if (!walk(entry.second))
                            return false;
                    } else {
                        tmp.emplace_back(nullptr, entry.second);
                    }
                    continue;
                }
                PycRef<ASTObject> ko = entry.first.try_cast<ASTObject>();
                if (ko == nullptr || !is_identifier_const(ko->object()))
                    return false;
                tmp.emplace_back(entry.first, entry.second);
            }
            return true;
        }
        return false;
    };
    /* the operands of BUILD_MAP_UNPACK_WITH_CALL, each spread on its own:
       a dict with identifier keys becomes keywords, anything else stays a
       `**operand` (`f(**{'class': 1}, **x)`) */
    if (kw != nullptr && kw.type() == ASTNode::NODE_MAP) {
        bool all_unpack = true;
        for (const auto& entry : kw.cast<ASTMap>()->values())
            if (entry.first != nullptr)
                all_unpack = false;
        if (all_unpack) {
            for (const auto& entry : kw.cast<ASTMap>()->values()) {
                PycRef<ASTNode> v = entry.second;
                tmp.clear();
                if (v != nullptr && (v.type() == ASTNode::NODE_MAP
                                     || v.type() == ASTNode::NODE_CONST_MAP)
                        && walk(v)) {
                    for (const auto& p : tmp)
                        out.push_back(p);
                } else {
                    out.emplace_back(nullptr, v);
                }
            }
            return true;
        }
    }
    /* A lone mapping operand (no BUILD_MAP_UNPACK_WITH_CALL) is a literal
       `**{...}`: `f(**{'k': 1})` is CALL_FUNCTION_EX, `f(k=1)` is not. */
    (void)walk;
    return false;
}

static void append_call_ex_args(ASTCall::pparam_t& params, const PycRef<ASTNode>& args)
{
    if (args != nullptr && args.type() == ASTNode::NODE_TUPLE) {
        const auto tuple = args.cast<ASTTuple>();
        for (const auto& value : tuple->values())
            params.emplace_back(value);
        return;
    }

    params.emplace_back(new ASTStarred(args));
}

static PycRef<ASTNode> maybe_make_class(
        const PycRef<ASTNode>& func,
        const ASTCall::pparam_t& pparams,
        const ASTCall::kwparam_t& kwparams)
{
    if (func == nullptr || func->type() != ASTNode::NODE_LOADBUILDCLASS || pparams.size() < 2)
        return nullptr;

    auto it = pparams.begin();
    PycRef<ASTNode> class_body = *it++;
    PycRef<ASTNode> class_name = *it++;

    ASTTuple::value_t bases;
    for (; it != pparams.end(); ++it)
        bases.emplace_back(*it);

    PycRef<ASTNode> class_call = new ASTCall(class_body, ASTCall::pparam_t(), ASTCall::kwparam_t());
    return new ASTClass(class_call, new ASTTuple(bases), class_name,
        ASTClass::kwparam_t(kwparams.begin(), kwparams.end()));
}

/* Wrap a condition in `not` (folding away a double negation). Used when two
   short-circuit tests jump with opposite polarity and the accumulated
   condition has to be inverted before it can be combined. */
/* Number of scalar leaves in a (nested) constant tuple; -1 if it holds
   anything else that is a container. */
static int const_tuple_leaves(PycRef<PycObject> obj)
{
    if (obj.type() != PycObject::TYPE_TUPLE && obj.type() != PycObject::TYPE_SMALL_TUPLE)
        return -1;
    int n = 0;
    for (const auto& v : obj.cast<PycTuple>()->values()) {
        if (v.type() == PycObject::TYPE_TUPLE || v.type() == PycObject::TYPE_SMALL_TUPLE) {
            int k = const_tuple_leaves(v);
            if (k < 0)
                return -1;
            n += k;
        } else if (v.type() == PycObject::TYPE_FROZENSET || v.type() == PycObject::TYPE_SET
                || v.type() == PycObject::TYPE_LIST || v.type() == PycObject::TYPE_DICT
                || v.type() == PycObject::TYPE_CODE) {
            return -1;
        } else {
            ++n;
        }
    }
    return n;
}

/* top(i) as an element of a display or an argument.  LOAD_CONST None pushes
   a null node; spell it out as the constant, on the line it was loaded on. */
static PycRef<ASTNode> stack_value(const FastStack& stack, int i = 1)
{
    PycRef<ASTNode> v = stack.top(i);
    if (v == nullptr) {
        v = new ASTObject(Pyc_None);
        if (stack.nullLine(i) > 0)
            v->setLine(stack.nullLine(i));
    }
    return v;
}

static bool is_return_node(const PycRef<ASTNode>& node)
{
    PycRef<ASTReturn> ret = node.try_cast<ASTReturn>();
    return ret != nullptr && ret->rettype() == ASTReturn::RETURN;
}

/* `list` ends in a return; put everything after its last if/elif whose body
   ends in a return into an `else:` of that if.  With such an if the code is
   the same either way, except for the label at the end of the if statement
   (the target of the dead jump over the else), which survives peephole and
   keeps the code after it from being dropped as unreachable.  Works on any
   node container (ASTNodeList, ASTBlock). */
template <class List>
static bool wrap_else_after_returning_if(const PycRef<List>& list)
{
    if (list->nodes().size() < 2 || !is_return_node(list->nodes().back()))
        return false;
    std::vector<PycRef<ASTNode>> nodes(list->nodes().begin(), list->nodes().end());
    int at_if = -1;
    for (int i = (int)nodes.size() - 2; i >= 0; --i) {
        PycRef<ASTBlock> b = nodes[i].template try_cast<ASTBlock>();
        if (b == nullptr || (b->blktype() != ASTBlock::BLK_IF
                             && b->blktype() != ASTBlock::BLK_ELIF))
            continue;
        PycRef<ASTBlock> nb = nodes[i + 1].template try_cast<ASTBlock>();
        if (nb != nullptr && (nb->blktype() == ASTBlock::BLK_ELIF
                              || nb->blktype() == ASTBlock::BLK_ELSE))
            continue;       /* not the last branch of its chain */
        if (b->size() > 0 && is_return_node(b->nodes().back())) {
            at_if = i;
            break;
        }
    }
    if (at_if < 0)
        return false;
    PycRef<ASTBlock> els = new ASTBlock(ASTBlock::BLK_ELSE);
    els->setLine(0);
    for (size_t i = at_if + 1; i < nodes.size(); ++i)
        els->append(nodes[i]);
    while (list->nodes().size() > (size_t)at_if + 1)
        list->removeLast();
    list->append(els.template cast<ASTNode>());
    return true;
}

static PycRef<ASTNode> negate_condition(const PycRef<ASTNode>& node, bool negate)
{
    if (!negate || node == nullptr)
        return node;
    if (node.type() == ASTNode::NODE_UNARY
            && node.cast<ASTUnary>()->op() == ASTUnary::UN_NOT)
        return node.cast<ASTUnary>()->operand();
    return new ASTUnary(node, ASTUnary::UN_NOT);
}

/* True when this if/elif/else block has run out at a JUMP_FORWARD: either it
   lands on the jump's target, or (for an else, which can never take another
   else) it ends right at the jump. */
static bool block_ends_at_jump(const PycRef<ASTBlock>& blk, int jump_target, int pos)
{
    if (blk == nullptr)
        return false;
    switch (blk->blktype()) {
    case ASTBlock::BLK_IF:
    case ASTBlock::BLK_ELIF:
        return blk->end() == jump_target && blk->end() != pos;
    case ASTBlock::BLK_ELSE:
        return blk->end() == jump_target || blk->end() == pos;
    default:
        return false;
    }
}

static void rewrite_named_function_args(ASTCall::pparam_t& params, const PycRef<ASTBlock>& curblock)
{
    for (auto it = params.begin(); it != params.end(); ++it) {
        PycRef<ASTNode> param = *it;
        if (param == nullptr || param->type() != ASTNode::NODE_FUNCTION)
            continue;

        PycRef<ASTNode> fun_code = param.cast<ASTFunction>()->code();
        PycRef<PycCode> code_src = fun_code.cast<ASTObject>()->object().cast<PycCode>();
        PycRef<PycString> function_name = code_src->name();
        if (function_name->isEqual("<lambda>"))
            continue;

        PycRef<ASTNode> decor_name = new ASTName(function_name);
        curblock->append(new ASTStore(param, decor_name));
        *it = decor_name;
    }
}

/* rewrite_named_function_args() hoists an inline named function out of a call
   as `name = <function>` so the call can reference it. For a decorator the
   call result is then stored back into that very name, which is the shape
   `@deco def name(...)` compiles to. Undo the hoist in that case so the
   decorator can be printed as `@deco` again: re-binding the name before the
   decorator expression runs is not equivalent (it breaks `@prop.setter`) and
   it changes the emitted bytecode. */
static PycRef<ASTNode> substitute_hoisted_function(const PycRef<ASTNode>& node,
        const char* name, const PycRef<ASTNode>& fnNode)
{
    if (node == nullptr)
        return nullptr;
    if (node.type() == ASTNode::NODE_NAME) {
        return strcmp(node.cast<ASTName>()->name()->value(), name) == 0 ? fnNode : nullptr;
    }
    if (node.type() != ASTNode::NODE_CALL)
        return nullptr;
    PycRef<ASTCall> call = node.cast<ASTCall>();
    if (call->pparams().size() != 1 || !call->kwparams().empty())
        return nullptr;
    PycRef<ASTNode> inner = substitute_hoisted_function(call->pparams().front(), name, fnNode);
    if (inner == nullptr)
        return nullptr;
    ASTCall::pparam_t pparams;
    pparams.push_back(inner);
    return new ASTCall(call->func(), pparams, ASTCall::kwparam_t());
}

static void merge_decorated_function_store(const PycRef<ASTBlock>& curblock,
        PycRef<ASTNode>& value, const PycRef<ASTNode>& name)
{
    if (value == nullptr || value.type() != ASTNode::NODE_CALL)
        return;
    if (name == nullptr || name.type() != ASTNode::NODE_NAME)
        return;
    if (curblock == nullptr || curblock->size() == 0)
        return;

    PycRef<ASTStore> last = curblock->nodes().back().try_cast<ASTStore>();
    if (last == nullptr || last->src().type() != ASTNode::NODE_FUNCTION
            || last->dest().type() != ASTNode::NODE_NAME)
        return;

    const char* target = name.cast<ASTName>()->name()->value();
    if (strcmp(last->dest().cast<ASTName>()->name()->value(), target) != 0)
        return;

    PycRef<ASTNode> merged = substitute_hoisted_function(value, target, last->src());
    if (merged == nullptr)
        return;

    curblock->removeLast();
    value = merged;
}

static int import_level_from_node(const PycRef<ASTNode>& level_node)
{
    if (level_node == nullptr || level_node->type() != ASTNode::NODE_OBJECT)
        return 0;

    PycRef<PycObject> obj = level_node.cast<ASTObject>()->object();
    if (obj == nullptr)
        return 0;

    if (obj.type() == PycObject::TYPE_INT) {
        return obj.cast<PycInt>()->value();
    }

    if (obj.type() == PycObject::TYPE_LONG) {
        PycRef<PycLong> value = obj.cast<PycLong>();
        if (value->size() == 0 || value->value().empty())
            return 0;
        return value->value().front();
    }

    return 0;
}

static bool is_default_dotted_import_binding(const PycRef<ASTImport>& import, const PycRef<ASTNode>& dest)
{
    if (import == nullptr || import->fromlist() != NULL || dest == nullptr || dest->type() != ASTNode::NODE_NAME)
        return false;

    PycRef<ASTName> import_name = import->name().try_cast<ASTName>();
    PycRef<ASTName> dest_name = dest.try_cast<ASTName>();
    if (import_name == nullptr || dest_name == nullptr)
        return false;

    const char* full_name = import_name->name()->value();
    const char* bound_name = dest_name->name()->value();
    const char* dot = strchr(full_name, '.');
    if (dot == nullptr)
        return false;

    size_t bound_len = strlen(bound_name);
    return bound_len == static_cast<size_t>(dot - full_name)
        && strncmp(full_name, bound_name, bound_len) == 0;
}

static PycRef<ASTNode> recover_empty_literal_after_restore(int prev_opcode, const PycRef<ASTNode>& value)
{
    if (value.type() != PycObject::TYPE_NULL)
        return value;

    switch (prev_opcode) {
    case Pyc::BUILD_LIST_A:
        return new ASTList(ASTList::value_t());
    case Pyc::BUILD_TUPLE_A:
        return new ASTTuple(ASTTuple::value_t());
    case Pyc::BUILD_SET_A:
        return new ASTSet(ASTSet::value_t());
    case Pyc::BUILD_MAP_A:
        return new ASTMap();
    default:
        return value;
    }
}

/* compiler generates very, VERY similar byte code for if/else statement block and if-expression
 *  statement
 *      if a: b = 1
 *      else: b = 2
 *  expression:
 *      b = 1 if a else 2
 *  (see for instance https://stackoverflow.com/a/52202007)
 *  here, try to guess if just finished else statement is part of if-expression (ternary operator)
 *  if it is, remove statements from the block and put a ternary node on top of stack
 */
static void CheckIfExpr(FastStack& stack, PycRef<ASTBlock> curblock)
{
    if (stack.empty())
        return;
    if (curblock->nodes().size() < 2)
        return;
    auto rit = curblock->nodes().crbegin();
    // the last is "else" block, the one before should be "if" (could be "for", ...)
    if ((*rit)->type() != ASTNode::NODE_BLOCK ||
        (*rit).cast<ASTBlock>()->blktype() != ASTBlock::BLK_ELSE)
        return;
    ++rit;
    if ((*rit)->type() != ASTNode::NODE_BLOCK ||
        (*rit).cast<ASTBlock>()->blktype() != ASTBlock::BLK_IF)
        return;
    if ((*rit).cast<ASTBlock>()->size() != 0 || curblock->nodes().back().cast<ASTBlock>()->size() != 0)
        return;
    auto else_expr = StackPopTop(stack);
    curblock->removeLast();
    auto if_block = curblock->nodes().back();
    auto if_expr = StackPopTop(stack);
    curblock->removeLast();
    stack.push(new ASTTernary(std::move(if_block), std::move(if_expr), std::move(else_expr)));
}

static bool CollapseIfExprChain(FastStack& stack, PycRef<ASTBlock> curblock)
{
    if (stack.empty())
        return false;
    if (curblock->nodes().size() < 2)
        return false;

    std::vector<PycRef<ASTBlock>> rev_chain;
    for (auto rit = curblock->nodes().crbegin(); rit != curblock->nodes().crend(); ++rit) {
        PycRef<ASTBlock> block = (*rit).try_cast<ASTBlock>();
        if (block == nullptr)
            break;
        if ((block->blktype() != ASTBlock::BLK_IF
                && block->blktype() != ASTBlock::BLK_ELIF
                && block->blktype() != ASTBlock::BLK_ELSE)
                || block->size() != 0) {
            break;
        }
        rev_chain.push_back(block);
        if (block->blktype() == ASTBlock::BLK_IF)
            break;
    }

    if (rev_chain.size() < 2)
        return false;
    if (rev_chain.front()->blktype() != ASTBlock::BLK_ELSE)
        return false;
    if (rev_chain.back()->blktype() != ASTBlock::BLK_IF)
        return false;
    for (size_t i = 1; i + 1 < rev_chain.size(); ++i) {
        if (rev_chain[i]->blktype() != ASTBlock::BLK_ELIF)
            return false;
    }
    if (stack.size() < static_cast<int>(rev_chain.size()))
        return false;

    PycRef<ASTNode> expr = StackPopTop(stack);
    for (size_t i = 1; i < rev_chain.size(); ++i) {
        PycRef<ASTNode> branch_expr = StackPopTop(stack);
        expr = new ASTTernary(rev_chain[i].cast<ASTNode>(), branch_expr, expr);
    }
    for (size_t i = 0; i < rev_chain.size(); ++i)
        curblock->removeLast();
    stack.push(expr);
    return true;
}

static void TrimCollapsedIfExprHistory(FastStack& stack, stackhist_t& stack_hist)
{
    while (!stack_hist.empty() && stack_hist.top().size() > stack.size())
        stack_hist.pop();
}

PycRef<ASTNode> BuildFromCode(PycRef<PycCode> code, PycModule* mod)
{
    /* Nodes pick up g_ast_cur_line when constructed (see ASTNode).  Nested
       builds happen while printing, so put back whatever was there before. */
    struct LineGuard {
        int saved, saved_pos;
        LineGuard() : saved(g_ast_cur_line), saved_pos(g_ast_cur_pos) { }
        ~LineGuard() { g_ast_cur_line = saved; g_ast_cur_pos = saved_pos; }
    } line_guard;
    g_ast_cur_line = code->lineForOffset(0, mod);
    g_ast_cur_pos = 0;

    PycBuffer source(code->code()->value(), code->code()->length());

    FastStack stack((mod->majorVer() == 1) ? 20 : code->stackSize());
    stackhist_t stack_hist;

    std::stack<PycRef<ASTBlock> > blocks;
    PycRef<ASTBlock> defblock = new ASTBlock(ASTBlock::BLK_MAIN);
    defblock->init();
    PycRef<ASTBlock> curblock = defblock;
    blocks.push(defblock);

    int opcode, operand;
    int curpos = 0;
    int pos = 0;
    struct UnpackFrame {
        int remaining;
        int after;
    };
    int unpack = 0;
    int unpack_after = -1;
    std::vector<UnpackFrame> unpack_frames;
    auto sync_unpack = [&]() {
        if (unpack_frames.empty()) {
            unpack = 0;
            unpack_after = -1;
        } else {
            unpack = unpack_frames.back().remaining;
            unpack_after = unpack_frames.back().after;
        }
    };
    bool else_pop = false;
    bool need_try = false;
    bool variable_annotations = false;
    int prev_opcode = Pyc::NOP;
    bool prev_terminal_flow = false;

    /* CPython 3.6's peephole rewrites `a, b = x, y` (BUILD_TUPLE 2 +
       UNPACK_SEQUENCE 2) into ROT_TWO, and the 3-element form into
       ROT_THREE ROT_TWO.  Treating those as plain stack shuffles turns
       `a, b = b, a` into `a = b; b = a`, which is wrong.  The compiler emits
       ROT_TWO/ROT_THREE in only two other places, both recognisable here:
         - chained comparison:  DUP_TOP ROT_THREE COMPARE_OP ... ROT_TWO POP_TOP
         - augmented assignment to attr/subscript: the value on top is the
           INPLACE_* result (ROT_TWO STORE_ATTR / ROT_THREE STORE_SUBSCR)
       Everything else is a tuple assignment: rebuild the source tuple and
       enter the same unpack state UNPACK_SEQUENCE would, so the following
       stores (names, attributes, subscripts) collect into the target tuple. */
    bool rot_tuple_skip_rot_two = false;
    auto peek_opcode = [&]() -> int {
        PycBuffer next_source = source;
        int next_opcode = Pyc::NOP, next_operand = 0, next_pos = pos;
        if (!next_source.atEof())
            bc_next(next_source, mod, next_opcode, next_operand, next_pos);
        return next_opcode;
    };
    auto start_rot_tuple_assign = [&](int n) -> bool {
        if (!unpack_frames.empty())
            return false;
        std::vector<PycRef<ASTNode>> vals;      /* top of stack first */
        for (int i = 0; i < n; ++i) {
            PycRef<ASTNode> v = stack.top(i + 1);
            if (v == NULL || v.type() == ASTNode::NODE_CHAINSTORE)
                return false;
            if (v.type() == ASTNode::NODE_BINARY
                    && v.cast<ASTBinary>()->is_inplace())
                return false;
            vals.push_back(v);
        }
        for (int i = 0; i < n; ++i)
            stack.pop();
        ASTTuple::value_t src(vals.rbegin(), vals.rend());   /* source order */
        PycRef<ASTTuple> srcTuple = new ASTTuple(src);
        srcTuple->setRequireParens(false);
        stack.push(srcTuple.cast<ASTNode>());
        ASTTuple::value_t none;
        stack.push(new ASTTuple(none));
        unpack_frames.push_back({ n, -1 });
        sync_unpack();
        return true;
    };

    /* Chained comparisons (3.6 - 3.9 layout):
           <a> <b> DUP_TOP ROT_THREE COMPARE_OP op1 JUMP_IF_FALSE_OR_POP L
               <c> DUP_TOP ROT_THREE COMPARE_OP op2 JUMP_IF_FALSE_OR_POP L
               <d> COMPARE_OP op3
               JUMP_FORWARD end            (peephole turns this into
           L:  ROT_TWO                      RETURN_VALUE when `end` is one;
               POP_TOP                      then L is followed by another
           end:                             RETURN_VALUE)
       Without help this comes out as `a < b and b < c ...`, evaluating the
       middle operands twice.  Find the pattern up front, by position:
         - each DUP_TOP step folds (left, b) into a chain link and the
           ROT_THREE / COMPARE_OP / JUMP_IF_FALSE_OR_POP after it are skipped
         - the final COMPARE_OP becomes a link too, and the cleanup tail
           (JUMP_FORWARD, ROT_TWO, POP_TOP or ROT_TWO, POP_TOP, RETURN_VALUE)
           is skipped as if it did not exist. */
    /* `while <cond>` blocks (3.x) whose condition exits at their POP_BLOCK:
       block -> SETUP_LOOP's end, used for while-else and to let POP_BLOCK
       close the loop itself. */
    std::map<ASTBlock*, int> while_loop_end;
    /* Where the jump that opened an else really went (before its end was
       clamped to the enclosing block). */
    std::map<ASTBlock*, int> else_jump_target;
    /* (3.6) if blocks whose test is a folded `not (a or b)` group: such a test
       is always the whole condition of its if, so they never merge with a
       neighbouring test into and/or. */
    std::set<ASTBlock*> folded_not_blocks;

    /* Value-context and/or (see the scan below): jump pos -> (op, end), and
       the operands waiting for their right-hand side, innermost last. */
    std::map<int, std::pair<int, int>> value_boolop;
    struct PendingBool { int end; PycRef<ASTNode> left; int op; ASTBlock* block; };
    std::vector<PendingBool> pending_bool;

    /* Multi-operand conditions (see the scan below).  A region is a run of
       conditional jumps forming one boolean test; its shape is solved up
       front, the operand values are collected as the jumps go by, and the
       last jump is handed to the normal block logic as a single test. */
    /* 0 leaf, 1 and, 2 or, 3 negated group: the values of jumps [leaf, l)
       joined by r (BIN_LOG_AND / BIN_LOG_OR) form one operand */
    struct CondNode { int kind; int leaf; bool neg; int l, r; };
    struct CondRegion {
        std::vector<int> jumps;
        std::vector<CondNode> nodes;
        int root;
        bool last_true;
        int synth_target;
        std::vector<PycRef<ASTNode>> vals;
    };
    std::vector<CondRegion> cond_regions;
    std::map<int, int> cond_member;         /* jump pos -> region index */

    std::map<int, int> chain_step;          /* DUP_TOP pos -> compare op */
    std::set<int> chain_end;                /* final COMPARE_OP pos */
    std::set<int> chain_skip;               /* positions to treat as absent */

    /* One decoding pass up front, so handlers can ask what sits at a jump
       target (op_at) and pattern scans can look ahead freely. */
    struct ScanIns { int pos, op, arg, next; };
    std::vector<ScanIns> scan;
    std::map<int, size_t> at;
    {
        PycBuffer scan_src(code->code()->value(), code->code()->length());
        int scan_pos = 0;
        while (!scan_src.atEof()) {
            ScanIns s;
            s.pos = scan_pos;
            bc_next(scan_src, mod, s.op, s.arg, scan_pos);
            s.next = scan_pos;
            at[s.pos] = scan.size();
            scan.push_back(s);
        }
    }
    /* 3.6: `return a if c else b`.  Peephole turns the true arm's
       JUMP_FORWARD onto the RETURN_VALUE into a RETURN_VALUE of its own,
       which is exactly the code of `if c: return a` + `return b` - except
       for the line table: there `return a` is a statement and starts an
       entry right after the test, while an arm of an expression doesn't.
       Put the jump back (in the scan and, below, in the main loop) and the
       ternary comes out as one.  Later tests first, so a ternary nested in
       an else arm is resolved before the one around it. */
    std::map<int, int> ret_as_jump;         /* RETURN_VALUE pos -> its target */
    if (mod->verCompare(3, 6) == 0 && code->lnTable() != nullptr) {
        /* jumps in a true arm that peephole threaded through its (then still
           JUMP_FORWARD) end onto the final RETURN_VALUE: jump pos -> arm end */
        std::map<int, int> unthread;
        std::vector<int> arm_threaded;
        auto arm_ok = [&](size_t from, int end, int lo, int hi, int thru = -1) -> bool {
            for (size_t m = from; m < scan.size() && scan[m].pos < end; ++m) {
                const ScanIns& s = scan[m];
                const char* n = Pyc::OpcodeName(s.op);
                if (s.op == Pyc::RETURN_VALUE) {
                    if (!ret_as_jump.count(s.pos))
                        return false;
                    continue;
                }
                if (!strncmp(n, "STORE_", 6) || !strncmp(n, "DELETE_", 7)
                        || !strncmp(n, "SETUP_", 6) || !strncmp(n, "IMPORT_", 7)
                        || !strncmp(n, "RAISE_", 6) || !strncmp(n, "YIELD_", 6)
                        || s.op == Pyc::FOR_ITER_A || s.op == Pyc::POP_BLOCK
                        || s.op == Pyc::POP_EXCEPT || s.op == Pyc::END_FINALLY
                        || s.op == Pyc::BREAK_LOOP || s.op == Pyc::CONTINUE_LOOP_A
                        || s.op == Pyc::JUMP_ABSOLUTE_A)
                    return false;
                int t = -1;
                if (s.op == Pyc::POP_JUMP_IF_FALSE_A || s.op == Pyc::POP_JUMP_IF_TRUE_A
                        || s.op == Pyc::JUMP_IF_FALSE_OR_POP_A
                        || s.op == Pyc::JUMP_IF_TRUE_OR_POP_A)
                    t = s.arg;
                else if (s.op == Pyc::JUMP_FORWARD_A)
                    t = s.next + s.arg;
                if (t >= 0 && thru >= 0 && t == thru
                        && (s.op == Pyc::JUMP_IF_FALSE_OR_POP_A
                            || s.op == Pyc::JUMP_IF_TRUE_OR_POP_A)) {
                    arm_threaded.push_back(s.pos);
                    continue;
                }
                if (t >= 0 && (t < lo || t > hi))
                    return false;
            }
            return true;
        };
        for (size_t k = scan.size(); k-- > 0; ) {
            const ScanIns& j = scan[k];
            if (j.op != Pyc::POP_JUMP_IF_FALSE_A && j.op != Pyc::POP_JUMP_IF_TRUE_A)
                continue;
            if (j.arg <= j.next || code->startsLine(j.next, mod))
                continue;
            auto li = at.find(j.arg);
            if (li == at.end() || li->second <= k + 1)
                continue;
            const ScanIns& r1 = scan[li->second - 1];
            if (r1.op != Pyc::RETURN_VALUE || ret_as_jump.count(r1.pos))
                continue;
            int r2 = -1;
            for (size_t m = li->second; m < scan.size(); ++m) {
                if (scan[m].op == Pyc::RETURN_VALUE && !ret_as_jump.count(scan[m].pos)) {
                    r2 = scan[m].pos;
                    break;
                }
            }
            arm_threaded.clear();
            if (r2 < 0 || !arm_ok(k + 1, r1.pos, j.next, r1.pos, r2)
                    || !arm_ok(li->second, r2, j.arg, r2))
                continue;
            ret_as_jump[r1.pos] = r2;
            for (int p : arm_threaded)
                unthread[p] = r1.pos;
        }
        for (auto& rj : ret_as_jump) {
            ScanIns& s = scan[at[rj.first]];
            s.op = Pyc::JUMP_FORWARD_A;
            s.arg = rj.second - s.next;
        }
        for (auto& u : unthread) {
            scan[at[u.first]].arg = u.second;
            ret_as_jump[u.first] = -u.second - 1;   /* see the main loop */
        }
    }

    auto op_at = [&](int target) -> int {
        auto it = at.find(target);
        return it == at.end() ? -1 : scan[it->second].op;
    };
    /* `assert` compiles to <test>; POP_JUMP_IF_TRUE past; LOAD_GLOBAL
       AssertionError; ... - the body right after the test tells them apart
       from an `if`, whose test jumps away when false. */
    auto is_assert_body = [&](int p) -> bool {
        auto it = at.find(p);
        if (it == at.end() || scan[it->second].op != Pyc::LOAD_GLOBAL_A)
            return false;
        PycRef<PycString> nm = code->getName(scan[it->second].arg);
        return nm != nullptr && strcmp(nm->value(), "AssertionError") == 0;
    };
    /* Where control ends up from `t`, following unconditional jumps. */
    auto follow_uncond = [&](int t) -> int {
        for (int g = 0; g < 32; ++g) {
            auto it = at.find(t);
            if (it == at.end())
                break;
            const ScanIns& s = scan[it->second];
            if (s.op == Pyc::JUMP_FORWARD_A)
                t = s.next + s.arg;
            else if (s.op == Pyc::JUMP_ABSOLUTE_A)
                t = s.arg;
            else
                break;
        }
        return t;
    };
    /* Just past the END_FINALLY that closes the handlers starting at or
       before `from` (skipping nested try/with blocks), or -1. */
    auto handlers_end = [&](int from) -> int {
        int depth = 0;
        for (auto it = at.lower_bound(from); it != at.end(); ++it) {
            const ScanIns& s = scan[it->second];
            if (s.op == Pyc::SETUP_EXCEPT_A || s.op == Pyc::SETUP_FINALLY_A
                    || s.op == Pyc::SETUP_WITH_A || s.op == Pyc::SETUP_ASYNC_WITH_A) {
                ++depth;
            } else if (s.op == Pyc::END_FINALLY) {
                if (depth == 0)
                    return s.next;
                --depth;
            }
        }
        return -1;
    };

    /* Every position some instruction can jump to (exception handlers and
       loop exits included). */
    std::set<int> any_jump_target;
    for (const ScanIns& s : scan) {
        switch (s.op) {
        case Pyc::POP_JUMP_IF_FALSE_A: case Pyc::POP_JUMP_IF_TRUE_A:
        case Pyc::JUMP_IF_FALSE_OR_POP_A: case Pyc::JUMP_IF_TRUE_OR_POP_A:
        case Pyc::JUMP_ABSOLUTE_A: case Pyc::CONTINUE_LOOP_A:
            any_jump_target.insert(s.arg);
            break;
        case Pyc::JUMP_FORWARD_A: case Pyc::FOR_ITER_A: case Pyc::SETUP_LOOP_A:
        case Pyc::SETUP_EXCEPT_A: case Pyc::SETUP_FINALLY_A: case Pyc::SETUP_WITH_A:
        case Pyc::SETUP_ASYNC_WITH_A:
            any_jump_target.insert(s.next + s.arg);
            break;
        default:
            break;
        }
    }

    /* An else block sits in its parent right after the block it belongs
       to: an if/elif for if-else, a for/while for a loop's else clause. */
    auto else_of_if = [](const PycRef<ASTBlock>& parent) -> bool {
        if (parent == nullptr || parent->size() == 0)
            return false;
        PycRef<ASTBlock> sib = parent->nodes().back().try_cast<ASTBlock>();
        return sib != nullptr && (sib->blktype() == ASTBlock::BLK_IF
                                  || sib->blktype() == ASTBlock::BLK_ELIF);
    };

    /* SETUP_LOOP's target is threaded like any jump: when the code right
       after the loop's POP_BLOCK is an unconditional jump, SETUP_LOOP points
       at that jump's destination instead of just past POP_BLOCK, which reads
       as an else clause that isn't there. */
    auto loop_end_threaded = [&](int after_pop_block, int loop_end) -> bool {
        auto it = at.find(after_pop_block);
        if (it == at.end() || loop_end == after_pop_block)
            return false;
        const ScanIns& s = scan[it->second];
        if (s.op != Pyc::JUMP_FORWARD_A && s.op != Pyc::JUMP_ABSOLUTE_A)
            return false;
        return follow_uncond(after_pop_block) == follow_uncond(loop_end);
    };

    /* CPython 3.6's peephole threads a jump that lands on an unconditional
       jump straight to that jump's target.  An `if` whose block runs to the
       end of a loop body ends on the loop's back-edge (JUMP_ABSOLUTE head),
       so its false branch comes out as a *backward* jump to the loop head:

           for o in x:                 FOR_ITER exit
               if o:                   ...; POP_JUMP_IF_FALSE head   <- was "end of if"
                   if o.a(): g()       ...
                   h(o)                ...
                                       JUMP_ABSOLUTE head            <- back-edge
                                   exit: POP_BLOCK

       Read literally, the if block "ends" before it starts, the rest of the
       body falls out of it, and the next test gets glued on as `and`/`or`.
       Jumping to the back-edge is the same as jumping where it goes, so map
       the target back onto the back-edge: that is the unoptimized layout the
       block logic understands.  Returns -1 when `target` isn't the head of
       the innermost (non-comprehension) loop. */
    auto loop_backedge = [&](int target, int from) -> int {
        if (mod->majorVer() != 3 || mod->minorVer() < 6 || mod->minorVer() > 7)
            return -1;
        std::stack<PycRef<ASTBlock> > probe = blocks;
        PycRef<ASTBlock> loop;
        while (!probe.empty()) {
            PycRef<ASTBlock> b = probe.top();
            probe.pop();
            if (b->blktype() == ASTBlock::BLK_FOR || b->blktype() == ASTBlock::BLK_ASYNCFOR
                    || b->blktype() == ASTBlock::BLK_WHILE) {
                loop = b;
                break;
            }
        }
        if (loop == nullptr)
            return -1;
        int exit_pos = -1;
        if (loop->blktype() == ASTBlock::BLK_WHILE) {
            if (while_loop_end.count((ASTBlock*)loop))
                exit_pos = loop->end();                 /* its POP_BLOCK */
            else if (op_at(loop->end() - 2) == Pyc::POP_BLOCK)
                exit_pos = loop->end() - 2;             /* while True */
        } else {
            PycRef<ASTIterBlock> it = loop.cast<ASTIterBlock>();
            if (it->isComprehension() || it->start() != target)
                return -1;
            auto fi = at.find(target);
            if (fi == at.end() || scan[fi->second].op != Pyc::FOR_ITER_A)
                return -1;
            exit_pos = scan[fi->second].next + scan[fi->second].arg;
        }
        auto ei = at.find(exit_pos);
        auto fi = at.find(from);
        if (ei == at.end() || ei->second == 0 || fi == at.end())
            return -1;
        const ScanIns& back = scan[ei->second - 1];
        if (back.op != Pyc::JUMP_ABSOLUTE_A || back.arg != target || back.pos <= from)
            return -1;

        /* The jump was threaded from *some* unconditional jump that ends up
           at the loop head - not necessarily the final back-edge:
             if o: g(o)            the false branch went to `else: continue`
             else: continue        (dead after threading), not the loop end
           The original target is the first such jump X after `from` for which
           (from, X) is a well-formed if body: every jump inside lands inside,
           or goes back to the head, and only the last one may leap past X
           (the jump over an else). */
        auto dest_of = [&](const ScanIns& s) -> int {
            switch (s.op) {
            case Pyc::JUMP_ABSOLUTE_A: case Pyc::POP_JUMP_IF_FALSE_A:
            case Pyc::POP_JUMP_IF_TRUE_A: case Pyc::JUMP_IF_FALSE_OR_POP_A:
            case Pyc::JUMP_IF_TRUE_OR_POP_A: case Pyc::CONTINUE_LOOP_A:
                return s.arg;
            case Pyc::JUMP_FORWARD_A: case Pyc::FOR_ITER_A: case Pyc::SETUP_LOOP_A:
            case Pyc::SETUP_EXCEPT_A: case Pyc::SETUP_FINALLY_A: case Pyc::SETUP_WITH_A:
                return s.next + s.arg;
            default:
                return -1;
            }
        };
        auto leads_to_head = [&](int t) {
            for (int g = 0; g < 32; ++g) {
                if (t == target)
                    return true;
                auto it = at.find(t);
                if (it == at.end())
                    return false;
                const ScanIns& s = scan[it->second];
                if (s.op == Pyc::JUMP_FORWARD_A)
                    t = s.next + s.arg;
                else if (s.op == Pyc::JUMP_ABSOLUTE_A)
                    t = s.arg;
                else
                    return false;
            }
            return false;
        };
        for (size_t x = fi->second + 1; x + 1 < ei->second + 1; ++x) {
            const ScanIns& cand = scan[x];
            bool to_head = (cand.op == Pyc::JUMP_ABSOLUTE_A && cand.arg == target)
                        || (cand.op == Pyc::JUMP_FORWARD_A && leads_to_head(cand.next + cand.arg));
            if (!to_head)
                continue;
            /* When the body ends in its own unconditional jump (the jump
               over the else that X starts), a test whose false exit is the
               end of the body lands on that jump - and peephole sends it on
               to where the jump goes.  Such a target is still "inside". */
            int tail_dest = -1;
            if (x > fi->second + 1) {
                const ScanIns& tail = scan[x - 1];
                if (tail.op == Pyc::JUMP_FORWARD_A
                        || (tail.op == Pyc::JUMP_ABSOLUTE_A && tail.arg > tail.pos))
                    tail_dest = dest_of(tail);
            }
            bool ok = true;
            for (size_t k = fi->second + 1; k < x && ok; ++k) {
                int t = dest_of(scan[k]);
                if (t < 0)
                    continue;
                if ((t > from && t <= cand.pos) || leads_to_head(t))
                    continue;
                /* only a test: an unconditional jump there is the end of an
                   earlier branch of a chain that goes on past this body */
                if (t == tail_dest && (scan[k].op == Pyc::POP_JUMP_IF_FALSE_A
                                       || scan[k].op == Pyc::POP_JUMP_IF_TRUE_A))
                    continue;
                bool last = (k + 1 == x);
                if (last && (scan[k].op == Pyc::JUMP_FORWARD_A
                             || scan[k].op == Pyc::JUMP_ABSOLUTE_A))
                    continue;
                ok = false;
            }
            if (ok)
                return cand.pos;
        }
        return back.pos;
    };

    /* Instructions that only appear at statement level - none of them can
       sit inside an expression such as a ternary arm or a condition. */
    auto is_statement_op = [](int op) -> bool {
        const char* n = Pyc::OpcodeName(op);
        static const char* const prefixes[] = {
            "STORE_", "DELETE_", "SETUP_", "IMPORT_", "RAISE_", "RETURN_",
            "YIELD_", "WITH_", "UNPACK_", "POP_TOP", "POP_BLOCK", "POP_EXCEPT",
            "BREAK_LOOP", "CONTINUE_LOOP", "FOR_ITER", "END_FINALLY",
            "PRINT_EXPR", "JUMP_ABSOLUTE", "LIST_APPEND", "SET_ADD", "MAP_ADD",
            "GET_ITER", "LOAD_BUILD_CLASS",
        };
        for (const char* p : prefixes) {
            if (strncmp(n, p, strlen(p)) == 0)
                return true;
        }
        return false;
    };

    /* Is [from, target) the true arm of a ternary `a if c else b`?  Shape:
           c; POP_JUMP_IF_FALSE target; <a>; JUMP_FORWARD end; target: <b>; end:
       with both arms pure expressions.  Nested ternaries are allowed as long
       as their jumps stay inside the arm. */
    auto is_ternary_from = [&](int from, int target) -> bool {
        auto ki = at.find(from), ti = at.find(target);
        if (ki == at.end() || ti == at.end() || ti->second <= ki->second + 1)
            return false;
        /* forward JUMP_ABSOLUTE = peephole's rewrite of a JUMP_FORWARD */
        auto fwd_dest = [](const ScanIns& s) -> int {
            if (s.op == Pyc::JUMP_FORWARD_A)
                return s.next + s.arg;
            if (s.op == Pyc::JUMP_ABSOLUTE_A && s.arg >= s.next)
                return s.arg;
            return -1;
        };
        const ScanIns& jf = scan[ti->second - 1];
        int end = fwd_dest(jf);
        if (end < 0)
            return false;
        auto ei = at.find(end);
        if (ei == at.end() || end <= target)
            return false;
        auto pure = [&](size_t lo, size_t hi, int lo_pos, int hi_pos) -> bool {
            for (size_t k = lo; k < hi; ++k) {
                const ScanIns& s = scan[k];
                if (chain_skip.count(s.pos))
                    continue;
                if (fwd_dest(s) >= 0) {
                    int t = fwd_dest(s);
                    if ((t <= lo_pos || t > hi_pos) && t != end)
                        return false;
                    continue;
                }
                if (s.op == Pyc::POP_JUMP_IF_FALSE_A || s.op == Pyc::POP_JUMP_IF_TRUE_A
                        || s.op == Pyc::JUMP_IF_FALSE_OR_POP_A
                        || s.op == Pyc::JUMP_IF_TRUE_OR_POP_A) {
                    /* an `or`/`and` may be threaded to the ternary's end */
                    if ((s.arg <= lo_pos || s.arg > hi_pos) && s.arg != end)
                        return false;
                    continue;
                }
                if (is_statement_op(s.op))
                    return false;
            }
            return true;
        };
        return pure(ki->second, ti->second - 1, from, jf.pos)
            && pure(ti->second, ei->second, target, end);
    };

    if (mod->majorVer() == 3 && mod->minorVer() >= 6 && mod->minorVer() <= 9) {
        for (size_t k = 0; k + 3 < scan.size(); ++k) {
            if (scan[k].op != Pyc::DUP_TOP || scan[k + 1].op != Pyc::ROT_THREE
                    || scan[k + 2].op != Pyc::COMPARE_OP_A
                    || scan[k + 3].op != Pyc::JUMP_IF_FALSE_OR_POP_A)
                continue;
            auto li = at.find(scan[k + 3].arg);
            if (li == at.end())
                continue;
            size_t l = li->second;
            if (l < 2 || l + 1 >= scan.size() || scan[l].op != Pyc::ROT_TWO
                    || scan[l + 1].op != Pyc::POP_TOP
                    || scan[l - 2].op != Pyc::COMPARE_OP_A)
                continue;
            if (scan[l - 1].op == Pyc::JUMP_FORWARD_A) {
                if (scan[l - 1].next + scan[l - 1].arg != scan[l + 1].next)
                    continue;
                chain_skip.insert({ scan[l - 1].pos, scan[l].pos, scan[l + 1].pos });
            } else if (scan[l - 1].op == Pyc::RETURN_VALUE) {
                if (l + 2 >= scan.size() || scan[l + 2].op != Pyc::RETURN_VALUE)
                    continue;
                chain_skip.insert({ scan[l].pos, scan[l + 1].pos, scan[l + 2].pos });
            } else {
                continue;
            }
            chain_step[scan[k].pos] = scan[k + 2].arg;
            chain_skip.insert({ scan[k + 1].pos, scan[k + 2].pos, scan[k + 3].pos });
            chain_end.insert(scan[l - 2].pos);
        }

        /* Short-circuit `and`/`or` used as a *value* (x = a or b, f(a and b),
           not (a or b), (a or b) == c ...):
               <a> JUMP_IF_TRUE_OR_POP T  <b>  T: <consumer>
           The block logic below only knows the *condition* shape, where T
           holds the conditional jump of an if/while; for a value it turns
           out `if not a: pass` followed by the bare `b`.  A JUMP_IF_*_OR_POP
           is a value op when following its target through further
           JUMP_IF_*_OR_POPs ends somewhere that isn't a conditional jump.
           Peephole also rewrites `JUMP_IF_FALSE_OR_POP L` with L holding an
           opposite-sense JUMP_IF_TRUE_OR_POP into POP_JUMP_IF_FALSE L+1
           (the falsy value can't take the `or` jump, so skip the test).  A
           statement-level jump never lands in the middle of an expression,
           so a POP_JUMP whose target directly follows an opposite-sense
           JUMP_IF_*_OR_POP is exactly that rewrite: undo it, ending the
           operand at L instead. */
        auto is_or_pop = [](int op) {
            return op == Pyc::JUMP_IF_TRUE_OR_POP_A || op == Pyc::JUMP_IF_FALSE_OR_POP_A;
        };
        for (size_t k = 0; k < scan.size(); ++k) {
            const ScanIns& s = scan[k];
            if (chain_skip.count(s.pos))
                continue;
            int binop, end;
            if (is_or_pop(s.op)) {
                binop = (s.op == Pyc::JUMP_IF_TRUE_OR_POP_A) ? ASTBinary::BIN_LOG_OR
                                                             : ASTBinary::BIN_LOG_AND;
                end = s.arg;
            } else if (s.op == Pyc::POP_JUMP_IF_FALSE_A || s.op == Pyc::POP_JUMP_IF_TRUE_A) {
                auto ti = at.find(s.arg);
                if (ti == at.end() || ti->second == 0)
                    continue;
                const ScanIns& prev = scan[ti->second - 1];
                bool undo = (s.op == Pyc::POP_JUMP_IF_FALSE_A
                             && prev.op == Pyc::JUMP_IF_TRUE_OR_POP_A)
                         || (s.op == Pyc::POP_JUMP_IF_TRUE_A
                             && prev.op == Pyc::JUMP_IF_FALSE_OR_POP_A);
                if (!undo || prev.pos <= s.pos)
                    continue;
                binop = (s.op == Pyc::POP_JUMP_IF_FALSE_A) ? ASTBinary::BIN_LOG_AND
                                                           : ASTBinary::BIN_LOG_OR;
                end = prev.pos;
            } else {
                continue;
            }
            if (end <= s.pos)
                continue;
            int t = end, guard = 0;
            while (is_or_pop(op_at(t)) && !chain_skip.count(t) && guard++ < 64) {
                int nt = scan[at[t]].arg;
                if (nt <= t)
                    break;
                t = nt;
            }
            int top = op_at(t);
            if (top < 0 || top == Pyc::POP_JUMP_IF_FALSE_A || top == Pyc::POP_JUMP_IF_TRUE_A
                    || top == Pyc::JUMP_IF_FALSE_A || top == Pyc::JUMP_IF_TRUE_A
                    || is_or_pop(top))
                continue;
            value_boolop[s.pos] = { binop, end };
        }

        /* Peephole also follows same-sense chains: `JUMP_IF_TRUE_OR_POP L`
           with L holding another JUMP_IF_TRUE_OR_POP M becomes a jump to M.
           For a flat `b or a or c` that's harmless, but inside an enclosing
           value op that ends at L (`p and (b or a) or c`: the `and` ends at
           the outer `or`'s test) the inner op now outlives the outer one and
           the operands get mis-nested.  When the innermost op around this one
           ends at a same-sense test whose chain reaches this op's target,
           that test is where this op really ended. */
        for (auto& vb : value_boolop) {
            int s = vb.first;
            int enc_end = -1, enc_pos = -1;
            for (const auto& ob : value_boolop) {
                if (ob.first >= s)
                    break;
                if (ob.second.second > s && ob.first > enc_pos) {
                    enc_pos = ob.first;
                    enc_end = ob.second.second;
                }
            }
            if (enc_end < 0 || enc_end >= vb.second.second)
                continue;
            int same = (vb.second.first == ASTBinary::BIN_LOG_OR)
                    ? Pyc::JUMP_IF_TRUE_OR_POP_A : Pyc::JUMP_IF_FALSE_OR_POP_A;
            int t = enc_end, guard = 0;
            bool reaches = false;
            while (op_at(t) == same && guard++ < 64) {
                int nt = scan[at[t]].arg;
                if (nt == vb.second.second) {
                    reaches = true;
                    break;
                }
                if (nt <= t)
                    break;
                t = nt;
            }
            if (reaches)
                vb.second.second = enc_end;
        }

        /* Multi-operand conditions.  pycdc's block logic merges conditional
           jumps pairwise, left to right, which can't express a grouping on
           the right (`a and (b or c)`, `not r or r.x > 3 and r.y`): it gets
           nested ifs or a `while True` with the exits in the wrong place.
           Solve the whole test here instead:
             - a region is a run of conditional jumps with only expression
               code between them (nothing jumps into the middle from
               outside), all landing on the operand starts, on B (just past
               the last jump) or on one external target F
             - JUMP_IF_*_OR_POP feeding another test is read the way
               peephole would rewrite it; targets are followed through
               unconditional jumps so threaded and unthreaded exits agree
             - the tree is found by splitting the operands into a left group
               that exits to T/F directly or falls into the right group:
               `or` if its true exit is T, `and` if its false exit is F. */
        auto thread_uncond = [&](int t) -> int {
            for (int guard = 0; guard < 32; ++guard) {
                auto it = at.find(t);
                if (it == at.end())
                    break;
                const ScanIns& s = scan[it->second];
                if (chain_skip.count(s.pos))
                    break;
                if (s.op == Pyc::JUMP_FORWARD_A)
                    t = s.next + s.arg;
                else if (s.op == Pyc::JUMP_ABSOLUTE_A)
                    t = s.arg;
                else
                    break;
            }
            return t;
        };
        std::function<int(int, bool, int)> or_pop_dest = [&](int L, bool sense, int depth) -> int {
            auto it = at.find(L);
            if (it == at.end() || depth > 32)
                return -1;
            const ScanIns& s = scan[it->second];
            bool pj = s.op == Pyc::POP_JUMP_IF_FALSE_A || s.op == Pyc::POP_JUMP_IF_TRUE_A;
            if (!pj && !is_or_pop(s.op))
                return -1;
            bool s_sense = s.op == Pyc::POP_JUMP_IF_TRUE_A || s.op == Pyc::JUMP_IF_TRUE_OR_POP_A;
            if (s_sense != sense)
                return s.next;                  /* can't take it: falls past */
            return pj ? s.arg : or_pop_dest(s.arg, sense, depth + 1);
        };

        std::map<int, std::vector<int>> jump_sources;
        for (const ScanIns& s : scan) {
            switch (s.op) {
            case Pyc::POP_JUMP_IF_FALSE_A: case Pyc::POP_JUMP_IF_TRUE_A:
            case Pyc::JUMP_IF_FALSE_OR_POP_A: case Pyc::JUMP_IF_TRUE_OR_POP_A:
            case Pyc::JUMP_ABSOLUTE_A: case Pyc::CONTINUE_LOOP_A:
                jump_sources[s.arg].push_back(s.pos);
                break;
            case Pyc::JUMP_FORWARD_A: case Pyc::FOR_ITER_A: case Pyc::SETUP_LOOP_A:
            case Pyc::SETUP_EXCEPT_A: case Pyc::SETUP_FINALLY_A: case Pyc::SETUP_WITH_A:
                jump_sources[s.next + s.arg].push_back(s.pos);
                break;
            default:
                break;
            }
        }

        /* raw: where the jump lands; target: followed through unconditional
           jumps (used unless raw is one of the region's own labels) */
        struct CJ { size_t k; bool sense; int raw; int target; };
        std::vector<CJ> cands;
        for (size_t k = 0; k < scan.size(); ++k) {
            const ScanIns& s = scan[k];
            if (chain_skip.count(s.pos) || value_boolop.count(s.pos))
                continue;
            if (s.op == Pyc::POP_JUMP_IF_FALSE_A || s.op == Pyc::POP_JUMP_IF_TRUE_A) {
                cands.push_back({ k, s.op == Pyc::POP_JUMP_IF_TRUE_A, s.arg, thread_uncond(s.arg) });
            } else if (is_or_pop(s.op)) {
                bool sense = s.op == Pyc::JUMP_IF_TRUE_OR_POP_A;
                int t = or_pop_dest(s.arg, sense, 0);
                if (t >= 0)
                    cands.push_back({ k, sense, t, thread_uncond(t) });
            }
        }

        auto expr_between = [&](size_t k1, size_t k2) -> bool {
            for (size_t k = k1 + 1; k < k2; ++k) {
                const ScanIns& s = scan[k];
                if (chain_skip.count(s.pos) || value_boolop.count(s.pos)
                        || chain_step.count(s.pos))
                    continue;
                if (s.op == Pyc::POP_JUMP_IF_FALSE_A || s.op == Pyc::POP_JUMP_IF_TRUE_A
                        || is_or_pop(s.op) || s.op == Pyc::JUMP_FORWARD_A
                        || s.op == Pyc::DUP_TOP || s.op == Pyc::DUP_TOP_TWO
                        || s.op == Pyc::ROT_TWO || s.op == Pyc::ROT_THREE
                        || is_statement_op(s.op))
                    return false;
            }
            return true;
        };

        auto try_region = [&](const std::vector<size_t>& grp) -> bool {
            const int n = (int)grp.size();
            if (n < 2 || n > 12)
                return false;
            std::vector<int> start(n), tgt(n), nxt(n);
            std::vector<bool> sense(n);
            std::set<int> members;
            for (int i = 0; i < n; ++i) {
                const ScanIns& s = scan[cands[grp[i]].k];
                nxt[i] = s.next;
                sense[i] = cands[grp[i]].sense;
                start[i] = (i == 0) ? -1 : nxt[i - 1];
                members.insert(s.pos);
            }
            const int B = nxt[n - 1];
            {
                std::set<int> labels(start.begin() + 1, start.end());
                labels.insert(B);
                for (int i = 0; i < n; ++i)
                    tgt[i] = labels.count(cands[grp[i]].raw) ? cands[grp[i]].raw
                                                              : cands[grp[i]].target;
                /* When B itself is an unconditional jump (`if ...: continue`),
                   peephole sends "go to B" straight to B's destination.
                   Only a jump whose sense matches what B is can mean that
                   (jump-if-true into B as the true exit, jump-if-false into B
                   as the false exit); otherwise it is an enclosing `if` whose
                   block runs to the end of the loop body (f2-style nesting). */
                const int tB = thread_uncond(B);
                const bool b_is_true = !sense[n - 1];
                if (tB != B) {
                    for (int i = 0; i < n; ++i)
                        if (tgt[i] == tB && sense[i] == b_is_true)
                            tgt[i] = B;
                }
            }
            for (int i = 1; i < n; ++i) {
                auto js = jump_sources.find(start[i]);
                if (js == jump_sources.end())
                    continue;
                for (int src : js->second)
                    if (!members.count(src))
                        return false;
            }
            /* An or-pop hands its value to the jump it lands on; when that is
               a conditional jump, the two belong to the same test (a folded
               `not (a or b)` split across two regions reads as
               `... and not a` + `if not b:`). */
            for (int i = 0; i < n; ++i) {
                const ScanIns& s = scan[cands[grp[i]].k];
                if (!is_or_pop(s.op))
                    continue;
                int t_op = op_at(s.arg);
                if ((t_op == Pyc::POP_JUMP_IF_FALSE_A || t_op == Pyc::POP_JUMP_IF_TRUE_A)
                        && !members.count(s.arg))
                    return false;
            }
            std::set<int> internal(start.begin() + 1, start.end());
            internal.insert(B);
            std::set<int> ext;
            for (int i = 0; i < n; ++i)
                if (!internal.count(tgt[i]))
                    ext.insert(tgt[i]);
            if (ext.size() != 1 || tgt[n - 1] != *ext.begin())
                return false;
            const int F = *ext.begin();
            const bool last_true = sense[n - 1];

            CondRegion R;
            auto label = [&](int i) { return i < n ? start[i] : B; };
            /* `not (a or b)` / `not (a and b)`: CPython 3.6 compiles the inner
               chain with JUMP_IF_*_OR_POP to the UNARY_NOT, then folds that
               UNARY_NOT into the final jump, which becomes POP_JUMP_IF_TRUE.
               The or-pops were visited while their target was still the
               UNARY_NOT, so they stay or-pops pointing at it.  Read back as
               separate leaves that is `not a and not b` - equivalent, but it
               recompiles to UNARY_NOT/POP_JUMP_IF_FALSE pairs. */
            static const int NOT_GROUP_MIXED = 1000;
            auto not_group = [&](int lo, int hi) -> int {
                if (hi - lo < 2)
                    return -1;
                const ScanIns& lj = scan[cands[grp[hi - 1]].k];
                if (lj.op != Pyc::POP_JUMP_IF_TRUE_A)
                    return -1;
                const int op0 = scan[cands[grp[lo]].k].op;
                if (!is_or_pop(op0))
                    return -1;
                bool mixed = false;
                for (int i = lo; i < hi - 1; ++i) {
                    const ScanIns& s = scan[cands[grp[i]].k];
                    if (!is_or_pop(s.op) || s.arg != lj.pos)
                        return -1;
                    if (s.op != op0)
                        mixed = true;
                }
                /* Mixed or-pops all landing on the same end are a right-nested
                   chain: `a or b and c` is a; JIFTOP end; b; JIFOP end; c. */
                if (mixed)
                    return NOT_GROUP_MIXED;
                return op0 == Pyc::JUMP_IF_TRUE_OR_POP_A ? ASTBinary::BIN_LOG_OR
                                                         : ASTBinary::BIN_LOG_AND;
            };
            std::function<int(int, int, int, int)> build = [&](int lo, int hi, int T, int Fl) -> int {
                const int group_op = not_group(lo, hi);
                /* 3.6 folds that UNARY_NOT only when `not (...)` is the whole
                   test of an if; one combined with other operands is a
                   nested if instead. */
                if (group_op >= 0 && mod->verCompare(3, 6) == 0
                        && (lo != 0 || hi != n) && !is_assert_body(B))
                    return -1;
                if (group_op >= 0) {
                    /* the whole chain is one operand, tested by the last jump */
                    int other = label(hi);
                    const int last = hi - 1;
                    if (tgt[last] == other)
                        return -1;
                    bool jump_to_true;
                    if (tgt[last] == T && other == Fl)
                        jump_to_true = true;
                    else if (tgt[last] == Fl && other == T)
                        jump_to_true = false;
                    else
                        return -1;
                    bool neg = jump_to_true ? !sense[last] : (bool)sense[last];
                    R.nodes.push_back({ 3, lo, neg, hi, group_op });
                    return (int)R.nodes.size() - 1;
                }
                if (hi - lo == 1) {
                    int other = label(lo + 1);
                    if (tgt[lo] == other)
                        return -1;
                    bool jump_to_true;
                    if (tgt[lo] == T && other == Fl)
                        jump_to_true = true;
                    else if (tgt[lo] == Fl && other == T)
                        jump_to_true = false;
                    else
                        return -1;
                    /* 3.6 only folds `not x` into POP_JUMP_IF_TRUE when x is the
                       whole test of an `if`; inside and/or a label sits between
                       the UNARY_NOT and its jump.  A POP_JUMP_IF_TRUE that exits
                       the test is therefore a nested `if not x:`. */
                    if (mod->verCompare(3, 6) == 0 && !jump_to_true
                            && scan[cands[grp[lo]].k].op == Pyc::POP_JUMP_IF_TRUE_A
                            && !is_assert_body(B))
                        return -1;
                    /* the jump fires when the value's truth == sense */
                    bool neg = jump_to_true ? !sense[lo] : (bool)sense[lo];
                    R.nodes.push_back({ 0, lo, neg, -1, -1 });
                    return (int)R.nodes.size() - 1;
                }
                for (int m = lo + 1; m < hi; ++m) {
                    int mid = start[m];
                    int l = build(lo, m, T, mid);
                    if (l >= 0) {
                        int r = build(m, hi, T, Fl);
                        if (r >= 0) {
                            R.nodes.push_back({ 2, -1, false, l, r });
                            return (int)R.nodes.size() - 1;
                        }
                    }
                    l = build(lo, m, mid, Fl);
                    if (l >= 0) {
                        int r = build(m, hi, T, Fl);
                        if (r >= 0) {
                            R.nodes.push_back({ 1, -1, false, l, r });
                            return (int)R.nodes.size() - 1;
                        }
                    }
                }
                return -1;
            };
            /* Build the condition for entering B, the way CPython compiles
               `if <cond>:` (value, then POP_JUMP_IF_FALSE to F); the final
               jump is replaced by that single POP_JUMP_IF_FALSE.  Leaf
               negations then sit where 3.6 folds them (`not x` before a
               jump-if-false), and the text reads like the source did. */
            const int T = B;
            const int Fl = F;
            R.root = build(0, n, T, Fl);
            if (R.root < 0)
                return false;
            const ScanIns& last = scan[cands[grp[n - 1]].k];
            bool last_pj = last.op == Pyc::POP_JUMP_IF_FALSE_A || last.op == Pyc::POP_JUMP_IF_TRUE_A;
            R.synth_target = last_pj ? last.arg : F;
            R.last_true = last_true;
            for (int i = 0; i < n; ++i)
                R.jumps.push_back(scan[cands[grp[i]].k].pos);
            int idx = (int)cond_regions.size();
            for (int p : R.jumps)
                cond_member[p] = idx;
            cond_regions.push_back(std::move(R));
            return true;
        };

        /* Jumps that aren't part of the test make the whole run unsolvable:
           a leading one (an empty `if a:` right before it) or trailing ones
           (the body opens with `if c:` - only expression code in between).
           Try the longest contiguous run first, at each length the one
           nearest the end first, then solve what's left on either side. */
        std::function<void(std::vector<size_t>)> try_suffixes = [&](std::vector<size_t> g) {
            const int n = (int)g.size();
            for (int len = std::min(n, 12); len >= 2; --len) {
                for (int i = n - len; i >= 0; --i) {
                    std::vector<size_t> sub(g.begin() + i, g.begin() + i + len);
                    if (try_region(sub)) {
                        try_suffixes(std::vector<size_t>(g.begin(), g.begin() + i));
                        try_suffixes(std::vector<size_t>(g.begin() + i + len, g.end()));
                        return;
                    }
                }
            }
        };
        std::vector<size_t> grp;
        for (size_t c = 0; c < cands.size(); ++c) {
            if (!grp.empty() && !expr_between(cands[grp.back()].k, cands[c].k)) {
                try_suffixes(grp);
                grp.clear();
            }
            grp.push_back(c);
        }
        try_suffixes(grp);
    }
    auto collapse_empty_comprehension_condition_blocks = [&]() {
        bool has_comprehension_parent = false;
        std::stack<PycRef<ASTBlock> > probe = blocks;
        while (probe.size() > 1) {
            PycRef<ASTBlock> block = probe.top();
            probe.pop();
            if (block->blktype() == ASTBlock::BLK_FOR
                    && block.cast<ASTIterBlock>()->isComprehension()) {
                has_comprehension_parent = true;
                break;
            }
        }

        if (!has_comprehension_parent)
            return;

        while ((curblock->blktype() == ASTBlock::BLK_IF
                || curblock->blktype() == ASTBlock::BLK_ELIF
                || curblock->blktype() == ASTBlock::BLK_ELSE)
                && curblock->size() == 0
                && blocks.size() > 1) {
            blocks.pop();
            if (!stack_hist.empty())
                stack_hist.pop();
            curblock = blocks.top();
        }
    };

    while (!source.atEof()) {
#if defined(BLOCK_DEBUG) || defined(STACK_DEBUG)
        fprintf(stderr, "%-7d", pos);
    #ifdef STACK_DEBUG
        fprintf(stderr, "%-5d", (unsigned int)stack_hist.size() + 1);
    #endif
    #ifdef BLOCK_DEBUG
        for (unsigned int i = 0; i < blocks.size(); i++)
            fprintf(stderr, "    ");
        fprintf(stderr, "%s (%d)", curblock->type_str(), curblock->end());
    #endif
        fprintf(stderr, "\n");
#endif

        curpos = pos;
        bc_next(source, mod, opcode, operand, pos);
        g_ast_cur_line = code->lineForOffset(curpos, mod);
        g_ast_cur_pos = curpos;
        {
            auto rj = ret_as_jump.find(curpos);
            if (rj != ret_as_jump.end()) {
                if (rj->second < 0) {           /* an or-pop to un-thread */
                    operand = -rj->second - 1;
                } else {
                    opcode = Pyc::JUMP_FORWARD_A;
                    operand = rj->second - pos;
                }
            }
        }

        /* try/except as the last statement of an if branch (or anything
           followed by an unconditional jump): the try body's jump past the
           handlers and each handler's jump to the end are threaded through
           that jump.  Put back the JUMP_FORWARD to just past the handlers'
           END_FINALLY, which is where they went before threading - read as
           a plain jump elsewhere they lose the enclosing if's else. */
        if (opcode == Pyc::JUMP_ABSOLUTE_A && mod->majorVer() == 3
                && mod->minorVer() >= 6 && mod->minorVer() <= 9 && operand >= pos
                && ((prev_opcode == Pyc::POP_BLOCK
                     && curblock->blktype() == ASTBlock::BLK_CONTAINER
                     && curblock.cast<ASTContainerBlock>()->hasExcept()
                     && curblock.cast<ASTContainerBlock>()->except() == pos)
                    || (prev_opcode == Pyc::POP_EXCEPT
                        && curblock->blktype() == ASTBlock::BLK_EXCEPT))) {
            int t_end = handlers_end(pos);
            if (t_end > pos && t_end < operand
                    && follow_uncond(t_end) == follow_uncond(operand)) {
                opcode = Pyc::JUMP_FORWARD_A;
                operand = t_end - pos;
            }
        }

        /* `return (a if c2 else b) if c1 else d`: peephole turns the outer
           true arm's jump to the RETURN_VALUE into a RETURN_VALUE, and the
           inner true arm (threaded first) jumps straight to the final one.
           Taken at face value, b's RETURN_VALUE returns b and drops a.  A
           statement-level if arm can't jump onto a RETURN_VALUE (the value
           has to be loaded first), so an else opened by a jump to one is a
           value arm: put the jump peephole removed back. */
        if (opcode == Pyc::RETURN_VALUE && mod->majorVer() == 3
                && mod->minorVer() >= 6 && mod->minorVer() <= 9
                && curblock->blktype() == ASTBlock::BLK_ELSE
                && curblock->size() == 0 && !stack_hist.empty()
                && stack.size() > stack_hist.top().size()) {
            auto ej = else_jump_target.find((ASTBlock*)curblock);
            if (ej != else_jump_target.end() && ej->second > curpos
                    && op_at(ej->second) == Pyc::RETURN_VALUE) {
                opcode = Pyc::JUMP_FORWARD_A;
                operand = ej->second - pos;
            }
        }

        /* A forward JUMP_ABSOLUTE is peephole's rewrite of a JUMP_FORWARD
           whose target was an unconditional jump: handle it as the
           JUMP_FORWARD it was.  (The JUMP_ABSOLUTE path only knows loop
           back-edges; it rewinds the stack, dropping the value a ternary's
           true arm left there, and never opens the else this jump skips.) */
        if (opcode == Pyc::JUMP_ABSOLUTE_A && mod->majorVer() == 3
                && mod->minorVer() >= 6 && mod->minorVer() <= 9 && operand >= pos
                /* only as the end of an if/elif/else branch: inside try/except
                   the JUMP_ABSOLUTE path is what pairs the handlers up */
                && (curblock->blktype() == ASTBlock::BLK_IF
                    || curblock->blktype() == ASTBlock::BLK_ELIF
                    || curblock->blktype() == ASTBlock::BLK_ELSE)) {
            opcode = Pyc::JUMP_FORWARD_A;
            operand -= pos;
        }

        /* `if a: (if b: X else: Y) elif c: Z` as the last statement of a loop
           body: the jump ending Y is a's "skip the elif" jump, threaded to the
           loop head.  Read as a plain back-edge it closes Y's else and leaves
           a's if without its elif, so c gets tested after Y as well.  When it
           isn't the loop's last back-edge, an inner else finishes here and an
           enclosing if/elif ends here too, it's the JUMP_FORWARD to that last
           back-edge it was. */
        if (opcode == Pyc::JUMP_ABSOLUTE_A && mod->majorVer() == 3
                && mod->minorVer() >= 6 && mod->minorVer() <= 9 && operand < pos
                && curblock->blktype() == ASTBlock::BLK_ELSE
                && curblock->size() > 0 && curblock->end() >= pos
                && blocks.size() > 2) {
            /* A for/while's else clause ending in `continue` is just that -
               unless the loop statement itself ends here: SETUP_LOOP's target
               threaded through this very jump runs past the enclosing if
               (`if a: for ...: ... / else: ... / elif b: ...`). */
            std::stack<PycRef<ASTBlock> > probe = blocks;
            probe.pop();
            bool if_elses = else_of_if(probe.top())
                    ? curblock->end() == pos
                    : curblock->end() > pos;
            while (if_elses && probe.size() > 1
                    && probe.top()->blktype() == ASTBlock::BLK_ELSE
                    && probe.top()->end() == pos) {
                probe.pop();
                if_elses = else_of_if(probe.top());
            }
            PycRef<ASTBlock> outer = probe.top();
            if (if_elses
                    && (outer->blktype() == ASTBlock::BLK_IF
                        || outer->blktype() == ASTBlock::BLK_ELIF)
                    && outer->end() == pos) {
                int be = loop_backedge(operand, curpos);
                if (be > pos) {
                    opcode = Pyc::JUMP_FORWARD_A;
                    operand = be - pos;
                }
            }
        }

        /* Peephole threads a JUMP_IF_*_OR_POP that lands on an unconditional
           jump to that jump's target: in `(a or b) if c else d` the `or`
           jumps straight past the else branch.  When the true branch's own
           JUMP_FORWARD/JUMP_ABSOLUTE heads for the same place, the operand
           opened inside this block ends here. */
        if (!pending_bool.empty()
                && (opcode == Pyc::JUMP_FORWARD_A || opcode == Pyc::JUMP_ABSOLUTE_A)
                && mod->majorVer() == 3 && mod->minorVer() <= 9) {
            int target = (opcode == Pyc::JUMP_FORWARD_A) ? pos + operand : operand;
            while (!pending_bool.empty() && pending_bool.back().end == target
                    && pending_bool.back().block == (ASTBlock*)curblock
                    && pending_bool.back().end != curpos
                    && !stack.empty()) {
                PycRef<ASTNode> right = stack.top();
                stack.pop();
                PendingBool pb = pending_bool.back();
                pending_bool.pop_back();
                stack.push(new ASTBinary(pb.left, right, pb.op));
            }
        }

        /* Close value-context and/or whose right operand ends here, before
           any block bookkeeping looks at the stack. */
        while (!pending_bool.empty() && pending_bool.back().end == curpos
                && !stack.empty()) {
            PycRef<ASTNode> right = stack.top();
            stack.pop();
            PendingBool pb = pending_bool.back();
            pending_bool.pop_back();
            stack.push(new ASTBinary(pb.left, right, pb.op));
        }

        if (chain_skip.count(curpos)) {
            /* Part of a chained comparison's plumbing: act as if it isn't
               there, but keep the if/else end bookkeeping in step with pos. */
            else_pop = ( (curblock->blktype() == ASTBlock::BLK_ELSE)
                         || (curblock->blktype() == ASTBlock::BLK_IF)
                         || (curblock->blktype() == ASTBlock::BLK_ELIF) )
                    && (curblock->end() == pos);
            continue;
        }

        bool except_cleanup_or_handler =
            opcode == Pyc::LOAD_CONST_A
            || opcode == Pyc::STORE_FAST_A
            || opcode == Pyc::DELETE_FAST_A
            || opcode == Pyc::END_FINALLY
            || opcode == Pyc::POP_BLOCK
            || opcode == Pyc::DUP_TOP
            || opcode == Pyc::POP_TOP;
        bool prev_except_end_flow =
            prev_opcode == Pyc::RETURN_VALUE ||
            prev_opcode == Pyc::RETURN_CONST_A ||
            prev_opcode == Pyc::INSTRUMENTED_RETURN_VALUE_A ||
            prev_opcode == Pyc::INSTRUMENTED_RETURN_CONST_A ||
            prev_opcode == Pyc::BREAK_LOOP ||
            prev_opcode == Pyc::CONTINUE_LOOP_A ||
            prev_opcode == Pyc::JUMP_ABSOLUTE_A ||
            prev_opcode == Pyc::JUMP_BACKWARD_A ||
            prev_opcode == Pyc::JUMP_BACKWARD_NO_INTERRUPT_A;

        /* A handler that ends in return/break/continue loses its dead
           POP_EXCEPT tail, so the next code is past the handler - but only if
           that statement sits in the handler itself.  When it closed a nested
           block (`except: if c: return`), the code after it is still the
           handler's: the nested if's false exit lands there. */
        auto handler_ends_here = [&]() {
            if (curblock->size() == 0)
                return true;
            PycRef<ASTNode> last = curblock->nodes().back();
            return last == nullptr || last->type() != ASTNode::NODE_BLOCK;
        };
        while (curblock->blktype() == ASTBlock::BLK_EXCEPT
                && curblock->end() != 0
                && (curblock->end() < curpos
                    || (curblock->end() == curpos && prev_except_end_flow)
                    || (prev_except_end_flow
                        && curblock->end() > curpos
                        && !except_cleanup_or_handler
                        && handler_ends_here()))
                && blocks.size() > 1) {
            if (!stack_hist.empty()) {
                bool preserve_current_stack = !stack.empty()
                    && stack.top().type() != PycObject::TYPE_NULL;
                if (!preserve_current_stack && stack.size() <= stack_hist.top().size())
                    stack = stack_hist.top();
                stack_hist.pop();
            }
            PycRef<ASTBlock> done = curblock;
            blocks.pop();
            curblock = blocks.top();
            curblock->append(done.cast<ASTNode>());
        }

        while (curblock->blktype() == ASTBlock::BLK_WHILE
                && curblock->end() != 0
                && curblock->end() <= curpos
                /* A `while <cond>` block ends at its own POP_BLOCK; leave it
                   to that handler (it trims the synthesized trailing
                   `continue` and opens a while-else). */
                && !(curblock->end() == curpos && opcode == Pyc::POP_BLOCK
                     && while_loop_end.count((ASTBlock*)curblock))
                && blocks.size() > 1) {
            if (!stack_hist.empty()) {
                stack = stack_hist.top();
                stack_hist.pop();
            }
            PycRef<ASTBlock> done = curblock;
            blocks.pop();
            curblock = blocks.top();
            curblock->append(done.cast<ASTNode>());
        }

        while (curblock->blktype() == ASTBlock::BLK_CONTAINER
                && curblock->end() != 0
                && curblock->end() <= curpos
                && blocks.size() > 1) {
            /* (a try statement that ends with its else clause has no entry
               left: the else clause took it and popped it when it closed) */
            bool else_took_it = curblock->size() > 0
                    && curblock->nodes().back().try_cast<ASTBlock>() != nullptr
                    && curblock->nodes().back().cast<ASTBlock>()->blktype() == ASTBlock::BLK_ELSE;
            if (!stack_hist.empty() && !else_took_it) {
                stack = stack_hist.top();
                stack_hist.pop();
            }
            PycRef<ASTBlock> done = curblock;
            blocks.pop();
            curblock = blocks.top();
            curblock->append(done.cast<ASTNode>());
        }

        while ((curblock->blktype() == ASTBlock::BLK_IF
                || curblock->blktype() == ASTBlock::BLK_ELIF
                || curblock->blktype() == ASTBlock::BLK_ELSE)
                && curblock->end() != 0
                && curblock->end() < curpos
                && curblock->size() > 0
                && blocks.size() > 1) {
            bool loop_local_filter = false;
            std::stack<PycRef<ASTBlock> > probe = blocks;
            probe.pop();
            while (!probe.empty()) {
                PycRef<ASTBlock> parent = probe.top();
                if (parent->blktype() == ASTBlock::BLK_IF
                        || parent->blktype() == ASTBlock::BLK_ELIF
                        || parent->blktype() == ASTBlock::BLK_ELSE) {
                    probe.pop();
                    continue;
                }
                if ((parent->blktype() == ASTBlock::BLK_FOR
                        || parent->blktype() == ASTBlock::BLK_ASYNCFOR)
                        && curblock->end() <= parent.cast<ASTIterBlock>()->start()) {
                    loop_local_filter = true;
                }
                break;
            }
            if (loop_local_filter)
                break;

            if (!stack_hist.empty()) {
                stack = stack_hist.top();
                stack_hist.pop();
            }

            PycRef<ASTBlock> done = curblock;
            blocks.pop();
            curblock = blocks.top();
            curblock->append(done.cast<ASTNode>());
            CheckIfExpr(stack, curblock);
        }

        while ((curblock->blktype() == ASTBlock::BLK_IF
                || curblock->blktype() == ASTBlock::BLK_ELIF)
                && curblock->end() != 0
                && curblock->end() == curpos
                && curblock->size() == 0
                && blocks.size() > 1
                && !stack_hist.empty()
                && stack.size() > stack_hist.top().size()) {
            PycRef<ASTBlock> done = curblock;
            blocks.pop();
            curblock = blocks.top();
            curblock->append(done.cast<ASTNode>());
            CheckIfExpr(stack, curblock);
        }

        while (curblock->blktype() == ASTBlock::BLK_ELSE
                && curblock->end() != 0
                && curblock->end() == curpos
                && curblock->size() == 0
                && blocks.size() > 1
                && !stack_hist.empty()
                && stack.size() > stack_hist.top().size()) {
            PycRef<ASTBlock> done = curblock;
            blocks.pop();
            curblock = blocks.top();
            curblock->append(done.cast<ASTNode>());
            if (!CollapseIfExprChain(stack, curblock))
                break;
            /* The else's own history entry was taken with the true arm's
               value on the stack, so it is exactly as deep as the stack is
               after folding and the trim below never drops it.  Left over,
               it is what a later POP_BLOCK pops instead of the try's own
               entry, and the except handler starts on a stale stack. */
            if (!stack_hist.empty() && stack_hist.top().size() >= stack.size())
                stack_hist.pop();
            TrimCollapsedIfExprHistory(stack, stack_hist);
        }

        if (curblock->blktype() == ASTBlock::BLK_CONTAINER
                && curblock.cast<ASTContainerBlock>()->hasFinally()
                && !curblock.cast<ASTContainerBlock>()->hasExcept()
                && curblock.cast<ASTContainerBlock>()->finally() == curpos) {
            stack_hist.push(stack);

            PycRef<ASTBlock> final = new ASTBlock(ASTBlock::BLK_FINALLY, 0, true);
            blocks.push(final);
            curblock = blocks.top();
        }

        // Enter a bare finally suite as soon as control reaches its target.
        // Waiting until POP_BLOCK is too late for Python 3.6 patterns like
        // "with ...: try: return ... finally: cleanup()", because the cleanup
        // bytecode would already have been appended to the try block.
        if (curblock->blktype() == ASTBlock::BLK_TRY
                && curblock->end() == curpos
                && blocks.size() > 1) {
            PycRef<ASTBlock> tryblock = curblock;
            blocks.pop();
            PycRef<ASTBlock> parent = blocks.top();
            if (parent->blktype() == ASTBlock::BLK_CONTAINER) {
                PycRef<ASTContainerBlock> cont = parent.cast<ASTContainerBlock>();
                if (cont->hasExcept()
                        && cont->except() == curpos) {
                    parent->append(tryblock.cast<ASTNode>());

                    PycRef<ASTBlock> except = new ASTCondBlock(ASTBlock::BLK_EXCEPT, 0, NULL, false);
                    except->init();
                    blocks.push(except);
                    curblock = blocks.top();
                } else if (cont->hasFinally()
                        && !cont->hasExcept()
                        && cont->finally() == curpos) {
                    parent->append(tryblock.cast<ASTNode>());
                    stack_hist.push(stack);

                    PycRef<ASTBlock> final = new ASTBlock(ASTBlock::BLK_FINALLY, 0, true);
                    blocks.push(final);
                    curblock = blocks.top();
                } else {
                    blocks.push(tryblock);
                    curblock = blocks.top();
                }
            } else {
                blocks.push(tryblock);
                curblock = blocks.top();
            }
        }

        /* SETUP_FINALLY always opens a try of its own, also when the first
           thing in it is a SETUP_EXCEPT: `try: A except: B finally: D` is by
           definition `try: (try: A except: B) finally: D`, and treating the
           two SETUPs as one statement loses the finally whenever more
           statements follow the inner try.  The printer folds the two back
           into one statement when the inner try is all there is. */
        if (need_try) {
            need_try = false;

            /* Store the current stack for the except/finally statement(s) */
            stack_hist.push(stack);
            int try_end = curblock->end();
            if (curblock->blktype() == ASTBlock::BLK_CONTAINER) {
                PycRef<ASTContainerBlock> cont = curblock.cast<ASTContainerBlock>();
                if (cont->hasExcept()) {
                    try_end = cont->except();
                } else if (cont->hasFinally()) {
                    try_end = cont->finally();
                }
            }
            PycRef<ASTBlock> tryblock = new ASTBlock(ASTBlock::BLK_TRY, try_end, true);
            blocks.push(tryblock);
            curblock = blocks.top();
        } else if ((curblock->blktype() == ASTBlock::BLK_IF
                    || curblock->blktype() == ASTBlock::BLK_ELIF
                    || curblock->blktype() == ASTBlock::BLK_ELSE)
                && curblock->end() != 0
                && curblock->end() == curpos
                && curblock->size() > 0
                && blocks.size() > 1) {
          for (bool closed_container = true; closed_container; ) {
            closed_container = false;
            while ((curblock->blktype() == ASTBlock::BLK_IF
                    || curblock->blktype() == ASTBlock::BLK_ELIF
                    || curblock->blktype() == ASTBlock::BLK_ELSE)
                    && curblock->end() != 0
                    && curblock->end() == curpos
                    && curblock->size() > 0
                    && blocks.size() > 1) {
                if (!stack_hist.empty()) {
                    stack = stack_hist.top();
                    stack_hist.pop();
                }

                PycRef<ASTBlock> prev = curblock;
                blocks.pop();
                curblock = blocks.top();
                curblock->append(prev.cast<ASTNode>());
                CheckIfExpr(stack, curblock);
            }
            /* A try statement whose else clause ended with these blocks
               ends here too (the container check above ran while they
               were still open).  Its stack history entry went to the else
               clause, which has just popped it.  Blocks around it may end
               here as well: go round again. */
            while (curblock->blktype() == ASTBlock::BLK_CONTAINER
                    && curblock->end() != 0 && curblock->end() <= curpos
                    && !curblock.cast<ASTContainerBlock>()->hasFinally()
                    && blocks.size() > 1) {
                PycRef<ASTBlock> done = curblock;
                blocks.pop();
                curblock = blocks.top();
                curblock->append(done.cast<ASTNode>());
                closed_container = true;
            }
          }
        } else if (else_pop
                && opcode != Pyc::POP_BLOCK
                && opcode != Pyc::JUMP_FORWARD_A
                && opcode != Pyc::JUMP_IF_FALSE_A
                && opcode != Pyc::JUMP_IF_FALSE_OR_POP_A
                && opcode != Pyc::POP_JUMP_IF_FALSE_A
                && opcode != Pyc::POP_JUMP_FORWARD_IF_FALSE_A
                && opcode != Pyc::JUMP_IF_TRUE_A
                && opcode != Pyc::JUMP_IF_TRUE_OR_POP_A
                && opcode != Pyc::POP_JUMP_IF_TRUE_A
                && opcode != Pyc::POP_JUMP_FORWARD_IF_TRUE_A) {
            else_pop = false;

            PycRef<ASTBlock> prev = curblock;
            while (prev->end() < pos
                    && prev->blktype() != ASTBlock::BLK_MAIN) {
                if (prev->blktype() != ASTBlock::BLK_CONTAINER) {
                    if (prev->end() == 0) {
                        break;
                    }

                    /* We want to keep the stack the same, but we need to pop
                     * a level off the history. */
                    //stack = stack_hist.top();
                    if (!stack_hist.empty())
                        stack_hist.pop();
                }
                blocks.pop();

                if (blocks.empty())
                    break;

                curblock = blocks.top();
                curblock->append(prev.cast<ASTNode>());

                prev = curblock;

                CheckIfExpr(stack, curblock);
            }
        }

        /* 3.6: an if/elif chain that ends a loop body.  Each branch's jump
           past the rest of the chain lands on the loop's back-edge, and
           peephole threads it straight to the loop head - the same code as
           `if a: X; continue`.  Only the line table tells them apart: a
           written `continue` is a statement and starts a co_lnotab entry, the
           compiler's jump doesn't.  Put that jump back the way it was, a
           JUMP_FORWARD to where it went before threading, and the chain
           comes out as if/elif/else. */
        /* 3.6: a jump back to the loop head that starts a line, right before
           the loop's own back-edge: a `continue` written as the last
           statement of the body (the compiler's jumps never start a line). */
        auto written_last_continue = [&](int target) -> bool {
            if (mod->verCompare(3, 6) != 0 || !code->startsLine(curpos, mod))
                return false;
            auto nx = at.find(pos);
            return nx != at.end() && scan[nx->second].op == Pyc::JUMP_ABSOLUTE_A
                    && scan[nx->second].arg == target;
        };
        /* (The same jump right after a return, when that return has already
           closed the if: the JUMP_FORWARD handler reopens it.) */
        auto closed_returning_if = [&]() -> bool {
            if (prev_opcode != Pyc::RETURN_VALUE || curblock->size() == 0
                    || any_jump_target.count(curpos))
                return false;
            PycRef<ASTBlock> last = curblock->nodes().back().try_cast<ASTBlock>();
            return last != nullptr && (last->blktype() == ASTBlock::BLK_IF
                                       || last->blktype() == ASTBlock::BLK_ELIF)
                    && last->end() == pos && last->size() > 0
                    && is_return_node(last->nodes().back());
        };
        if (opcode == Pyc::JUMP_ABSOLUTE_A && mod->verCompare(3, 6) == 0
                && operand < curpos && prev_opcode != Pyc::RAISE_VARARGS_A
                && (((curblock->blktype() == ASTBlock::BLK_IF
                      || curblock->blktype() == ASTBlock::BLK_ELIF)
                     && curblock->end() == pos)
                    || closed_returning_if())
                && !code->startsLine(curpos, mod)) {
            int back = loop_backedge(operand, curpos);
            if (back > pos) {
                opcode = Pyc::JUMP_FORWARD_A;
                operand = back - pos;
            }
        }

        switch (opcode) {
        case Pyc::BINARY_OP_A:
            {
                ASTBinary::BinOp op = ASTBinary::from_binary_op(operand);
                if (op == ASTBinary::BIN_INVALID)
                    fprintf(stderr, "Unsupported `BINARY_OP` operand value: %d\n", operand);
                PycRef<ASTNode> right = stack.top();
                stack.pop();
                PycRef<ASTNode> left = stack.top();
                stack.pop();
                stack.push(new ASTBinary(left, right, op));
            }
            break;
        case Pyc::BINARY_ADD:
        case Pyc::BINARY_AND:
        case Pyc::BINARY_DIVIDE:
        case Pyc::BINARY_FLOOR_DIVIDE:
        case Pyc::BINARY_LSHIFT:
        case Pyc::BINARY_MODULO:
        case Pyc::BINARY_MULTIPLY:
        case Pyc::BINARY_OR:
        case Pyc::BINARY_POWER:
        case Pyc::BINARY_RSHIFT:
        case Pyc::BINARY_SUBTRACT:
        case Pyc::BINARY_TRUE_DIVIDE:
        case Pyc::BINARY_XOR:
        case Pyc::BINARY_MATRIX_MULTIPLY:
        case Pyc::INPLACE_ADD:
        case Pyc::INPLACE_AND:
        case Pyc::INPLACE_DIVIDE:
        case Pyc::INPLACE_FLOOR_DIVIDE:
        case Pyc::INPLACE_LSHIFT:
        case Pyc::INPLACE_MODULO:
        case Pyc::INPLACE_MULTIPLY:
        case Pyc::INPLACE_OR:
        case Pyc::INPLACE_POWER:
        case Pyc::INPLACE_RSHIFT:
        case Pyc::INPLACE_SUBTRACT:
        case Pyc::INPLACE_TRUE_DIVIDE:
        case Pyc::INPLACE_XOR:
        case Pyc::INPLACE_MATRIX_MULTIPLY:
            {
                ASTBinary::BinOp op = ASTBinary::from_opcode(opcode);
                if (op == ASTBinary::BIN_INVALID)
                    throw std::runtime_error("Unhandled opcode from ASTBinary::from_opcode");
                PycRef<ASTNode> right = stack.top();
                stack.pop();
                PycRef<ASTNode> left = stack.top();
                stack.pop();
                stack.push(new ASTBinary(left, right, op));
            }
            break;
        case Pyc::BINARY_SUBSCR:
            {
                PycRef<ASTNode> subscr = stack.top();
                stack.pop();
                PycRef<ASTNode> src = stack.top();
                stack.pop();
                stack.push(new ASTSubscr(src, subscr));
            }
            break;
        case Pyc::BREAK_LOOP:
            curblock->append(new ASTKeyword(ASTKeyword::KW_BREAK));
            break;
        case Pyc::BUILD_CLASS:
            {
                PycRef<ASTNode> class_code = stack.top();
                stack.pop();
                PycRef<ASTNode> bases = stack.top();
                stack.pop();
                PycRef<ASTNode> name = stack.top();
                stack.pop();
                stack.push(new ASTClass(class_code, bases, name));
            }
            break;
        case Pyc::BUILD_FUNCTION:
            {
                PycRef<ASTNode> fun_code = stack.top();
                stack.pop();
                stack.push(new ASTFunction(fun_code, {}, {}));
            }
            break;
        case Pyc::BUILD_LIST_A:
            {
                ASTList::value_t values;
                for (int i=0; i<operand; i++) {
                    values.push_front(stack_value(stack));
                    stack.pop();
                }
                stack.push(new ASTList(values));
            }
            break;
        case Pyc::BUILD_LIST_UNPACK_A:
            {
                ASTList::value_t values;
                std::vector<PycRef<ASTNode>> items;
                items.reserve(operand);
                for (int i = 0; i < operand; ++i) {
                    items.emplace_back(stack.top());
                    stack.pop();
                }
                for (auto it = items.rbegin(); it != items.rend(); ++it)
                    append_list_unpack_item(values, *it);
                stack.push(new ASTList(values));
            }
            break;
        case Pyc::BUILD_SET_A:
            {
                ASTSet::value_t values;
                for (int i=0; i<operand; i++) {
                    values.push_front(stack_value(stack));
                    stack.pop();
                }
                stack.push(new ASTSet(values));
            }
            break;
        case Pyc::BUILD_SET_UNPACK_A:
            {
                ASTSet::value_t values;
                std::vector<PycRef<ASTNode>> items;
                items.reserve(operand);
                for (int i = 0; i < operand; ++i) {
                    items.emplace_back(stack.top());
                    stack.pop();
                }
                for (auto it = items.rbegin(); it != items.rend(); ++it)
                    append_set_unpack_item(values, *it);
                stack.push(new ASTSet(values));
            }
            break;
        case Pyc::BUILD_MAP_A:
            if (mod->verCompare(3, 5) >= 0) {
                auto map = new ASTMap;
                /* Entries come off the stack in reverse source order; a dict
                   literal keeps insertion order in 3.6+, so restore it. */
                std::vector<std::pair<PycRef<ASTNode>, PycRef<ASTNode>>> entries;
                entries.reserve(operand);
                for (int i=0; i<operand; ++i) {
                    /* LOAD_CONST None pushes a null node, which the printer
                       reads as a `**` unpack ({None: v} came out {**v});
                       `**` items come from BUILD_MAP_UNPACK, never here. */
                    PycRef<ASTNode> value = stack_value(stack);
                    stack.pop();
                    PycRef<ASTNode> key = stack_value(stack);
                    stack.pop();
                    entries.emplace_back(key, value);
                }
                for (auto it = entries.rbegin(); it != entries.rend(); ++it)
                    map->add(it->first, it->second);
                stack.push(map);
            } else {
                if (stack.top().type() == ASTNode::NODE_CHAINSTORE) {
                    stack.pop();
                }
                stack.push(new ASTMap());
            }
            break;
        case Pyc::BUILD_MAP_UNPACK_A:
        case Pyc::BUILD_MAP_UNPACK_WITH_CALL_A:
            {
                auto map = new ASTMap;
                const int unpackCount = (opcode == Pyc::BUILD_MAP_UNPACK_WITH_CALL_A && mod->verCompare(3, 6) < 0)
                    ? (operand & 0xFF)
                    : operand;
                std::vector<PycRef<ASTNode>> items;
                items.reserve(unpackCount);
                for (int i = 0; i < unpackCount; ++i) {
                    items.emplace_back(stack.top());
                    stack.pop();
                }
                for (auto it = items.rbegin(); it != items.rend(); ++it) {
                    /* keep a call's `**` operands apart: CALL_FUNCTION_EX
                       turns them back into keywords / `**operand` each */
                    if (opcode == Pyc::BUILD_MAP_UNPACK_WITH_CALL_A)
                        map->add_unpack(*it);
                    else
                        append_map_unpack_item(map, *it);
                }
                stack.push(map);
            }
            break;
        case Pyc::BUILD_CONST_KEY_MAP_A:
            // Top of stack will be a tuple of keys.
            // Values will start at TOS - 1.
            {
                PycRef<ASTNode> keys = stack.top();
                stack.pop();

                ASTConstMap::values_t values;
                values.reserve(operand);
                for (int i = 0; i < operand; ++i) {
                    PycRef<ASTNode> value = stack_value(stack);
                    stack.pop();
                    values.push_back(value);
                }

                stack.push(new ASTConstMap(keys, values));
            }
            break;
        case Pyc::STORE_MAP:
            {
                PycRef<ASTNode> key = stack.top();
                stack.pop();
                PycRef<ASTNode> value = stack.top();
                stack.pop();
                PycRef<ASTMap> map = stack.top().cast<ASTMap>();
                map->add(key, value);
            }
            break;
        case Pyc::BUILD_SLICE_A:
            {
                if (operand == 2) {
                    PycRef<ASTNode> end = stack.top();
                    stack.pop();
                    PycRef<ASTNode> start = stack.top();
                    stack.pop();

                    if (start.type() == ASTNode::NODE_OBJECT
                            && start.cast<ASTObject>()->object() == Pyc_None) {
                        start = NULL;
                    }

                    if (end.type() == ASTNode::NODE_OBJECT
                            && end.cast<ASTObject>()->object() == Pyc_None) {
                        end = NULL;
                    }

                    if (start == NULL && end == NULL) {
                        stack.push(new ASTSlice(ASTSlice::SLICE0));
                    } else if (start == NULL) {
                        stack.push(new ASTSlice(ASTSlice::SLICE2, start, end));
                    } else if (end == NULL) {
                        stack.push(new ASTSlice(ASTSlice::SLICE1, start, end));
                    } else {
                        stack.push(new ASTSlice(ASTSlice::SLICE3, start, end));
                    }
                } else if (operand == 3) {
                    PycRef<ASTNode> step = stack.top();
                    stack.pop();
                    PycRef<ASTNode> end = stack.top();
                    stack.pop();
                    PycRef<ASTNode> start = stack.top();
                    stack.pop();

                    if (start.type() == ASTNode::NODE_OBJECT
                            && start.cast<ASTObject>()->object() == Pyc_None) {
                        start = NULL;
                    }

                    if (end.type() == ASTNode::NODE_OBJECT
                            && end.cast<ASTObject>()->object() == Pyc_None) {
                        end = NULL;
                    }

                    if (step.type() == ASTNode::NODE_OBJECT
                            && step.cast<ASTObject>()->object() == Pyc_None) {
                        step = NULL;
                    }

                    /* We have to do this as a slice where one side is another slice */
                    /* [[a:b]:c] */

                    if (start == NULL && end == NULL) {
                        stack.push(new ASTSlice(ASTSlice::SLICE0));
                    } else if (start == NULL) {
                        stack.push(new ASTSlice(ASTSlice::SLICE2, start, end));
                    } else if (end == NULL) {
                        stack.push(new ASTSlice(ASTSlice::SLICE1, start, end));
                    } else {
                        stack.push(new ASTSlice(ASTSlice::SLICE3, start, end));
                    }

                    PycRef<ASTNode> lhs = stack.top();
                    stack.pop();

                    if (step == NULL) {
                        stack.push(new ASTSlice(ASTSlice::SLICE1, lhs, step));
                    } else {
                        stack.push(new ASTSlice(ASTSlice::SLICE3, lhs, step));
                    }
                }
            }
            break;
        case Pyc::BUILD_STRING_A:
            {
                // Nearly identical logic to BUILD_LIST
                ASTList::value_t values;
                for (int i = 0; i < operand; i++) {
                    values.push_front(stack.top());
                    stack.pop();
                }
                stack.push(new ASTJoinedStr(values));
            }
            break;
        case Pyc::BUILD_TUPLE_A:
            {
                // if class is a closure code, ignore this tuple
                PycRef<ASTNode> tos = stack.top();
                if (tos && tos->type() == ASTNode::NODE_LOADBUILDCLASS) {
                    break;
                }

                ASTTuple::value_t values;
                values.resize(operand);
                for (int i=0; i<operand; i++) {
                    values[operand-i-1] = stack_value(stack);
                    stack.pop();
                }
                stack.push(new ASTTuple(values));
            }
            break;
        case Pyc::BUILD_TUPLE_UNPACK_A:
        case Pyc::BUILD_TUPLE_UNPACK_WITH_CALL_A:
            {
                ASTTuple::value_t values;
                std::vector<PycRef<ASTNode>> items;
                items.reserve(operand);
                for (int i = 0; i < operand; ++i) {
                    items.emplace_back(stack.top());
                    stack.pop();
                }
                for (auto it = items.rbegin(); it != items.rend(); ++it)
                    append_tuple_unpack_item(values, *it);
                stack.push(new ASTTuple(values));
            }
            break;
        case Pyc::KW_NAMES_A:
            {

                int kwparams = code->getConst(operand).cast<PycTuple>()->size();
                ASTKwNamesMap kwparamList;
                std::vector<PycRef<PycObject>> keys = code->getConst(operand).cast<PycSimpleSequence>()->values();
                for (int i = 0; i < kwparams; i++) {
                    kwparamList.add(new ASTObject(keys[kwparams - i - 1]), stack.top());
                    stack.pop();
                }
                stack.push(new ASTKwNamesMap(kwparamList));
            }
            break;
        case Pyc::CALL_A:
        case Pyc::CALL_FUNCTION_A:
        case Pyc::INSTRUMENTED_CALL_A:
            {
                int kwparams = (operand & 0xFF00) >> 8;
                int pparams = (operand & 0xFF);
                ASTCall::kwparam_t kwparamList;
                ASTCall::pparam_t pparamList;

                /*
                KW_NAMES(i)
                    Stores a reference to co_consts[consti] into an internal variable for use by CALL.
                    co_consts[consti] must be a tuple of strings.
                    New in version 3.11.
                */
                if (mod->verCompare(3, 11) >= 0) {
                    PycRef<ASTNode> object_or_map = stack.top();
                    if (object_or_map.type() == ASTNode::NODE_KW_NAMES_MAP) {
                        stack.pop();
                        PycRef<ASTKwNamesMap> kwparams_map = object_or_map.cast<ASTKwNamesMap>();
                        for (ASTKwNamesMap::map_t::const_iterator it = kwparams_map->values().begin(); it != kwparams_map->values().end(); it++) {
                            kwparamList.push_front(std::make_pair(it->first, it->second));
                            pparams -= 1;
                        }
                    }
                }
                else {
                    for (int i = 0; i < kwparams; i++) {
                        PycRef<ASTNode> val = stack_value(stack);
                        stack.pop();
                        PycRef<ASTNode> key = stack.top();
                        stack.pop();
                        kwparamList.push_front(std::make_pair(key, val));
                    }
                }
                for (int i=0; i<pparams; i++) {
                    pparamList.push_front(stack_value(stack));
                    stack.pop();
                }
                PycRef<ASTNode> func = stack.top();
                stack.pop();
                if ((opcode == Pyc::CALL_A || opcode == Pyc::INSTRUMENTED_CALL_A) &&
                        stack.top() == nullptr) {
                    stack.pop();
                }

                PycRef<ASTNode> class_node = maybe_make_class(func, pparamList, kwparamList);
                if (class_node != nullptr) {
                    stack.push(class_node);
                    break;
                }

                rewrite_named_function_args(pparamList, curblock);
                stack.push(new ASTCall(func, pparamList, kwparamList));
            }
            break;
        case Pyc::CALL_FUNCTION_VAR_A:
            {
                PycRef<ASTNode> var = stack.top();
                stack.pop();
                int kwparams = (operand & 0xFF00) >> 8;
                int pparams = (operand & 0xFF);
                ASTCall::kwparam_t kwparamList;
                ASTCall::pparam_t pparamList;
                for (int i=0; i<kwparams; i++) {
                    PycRef<ASTNode> val = stack.top();
                    stack.pop();
                    PycRef<ASTNode> key = stack.top();
                    stack.pop();
                    kwparamList.push_front(std::make_pair(key, val));
                }
                for (int i=0; i<pparams; i++) {
                    pparamList.push_front(stack.top());
                    stack.pop();
                }
                PycRef<ASTNode> func = stack.top();
                stack.pop();

                PycRef<ASTNode> call = new ASTCall(func, pparamList, kwparamList);
                call.cast<ASTCall>()->setVar(var);
                stack.push(call);
            }
            break;
        case Pyc::CALL_FUNCTION_KW_A:
            {
                PycRef<ASTNode> kw = stack.top();
                stack.pop();
                ASTCall::kwparam_t kwparamList;
                ASTCall::pparam_t pparamList;
                if (mod->verCompare(3, 6) >= 0
                        && kw.type() == ASTNode::NODE_OBJECT
                        && (kw.cast<ASTObject>()->object().type() == PycObject::TYPE_TUPLE
                            || kw.cast<ASTObject>()->object().type() == PycObject::TYPE_SMALL_TUPLE)) {
                    PycRef<PycTuple> names = kw.cast<ASTObject>()->object().cast<PycTuple>();
                    int kwparams = names->size();
                    int pparams = operand - kwparams;

                    for (int i = 0; i < kwparams; i++) {
                        PycRef<ASTNode> val = stack_value(stack);
                        stack.pop();
                        kwparamList.push_front(std::make_pair(new ASTObject(names->get(kwparams - i - 1)), val));
                    }
                    for (int i = 0; i < pparams; i++) {
                        pparamList.push_front(stack_value(stack));
                        stack.pop();
                    }
                } else {
                    int kwparams = (operand & 0xFF00) >> 8;
                    int pparams = (operand & 0xFF);
                    for (int i=0; i<kwparams; i++) {
                        PycRef<ASTNode> val = stack_value(stack);
                        stack.pop();
                        PycRef<ASTNode> key = stack.top();
                        stack.pop();
                        kwparamList.push_front(std::make_pair(key, val));
                    }
                    for (int i=0; i<pparams; i++) {
                        pparamList.push_front(stack_value(stack));
                        stack.pop();
                    }
                }
                PycRef<ASTNode> func = stack.top();
                stack.pop();

                PycRef<ASTNode> class_node = maybe_make_class(func, pparamList, kwparamList);
                if (class_node != nullptr) {
                    stack.push(class_node);
                    break;
                }

                rewrite_named_function_args(pparamList, curblock);
                PycRef<ASTNode> call = new ASTCall(func, pparamList, kwparamList);
                stack.push(call);
            }
            break;
        case Pyc::CALL_FUNCTION_VAR_KW_A:
            {
                PycRef<ASTNode> kw = stack.top();
                stack.pop();
                PycRef<ASTNode> var = stack.top();
                stack.pop();
                int kwparams = (operand & 0xFF00) >> 8;
                int pparams = (operand & 0xFF);
                ASTCall::kwparam_t kwparamList;
                ASTCall::pparam_t pparamList;
                for (int i=0; i<kwparams; i++) {
                    PycRef<ASTNode> val = stack.top();
                    stack.pop();
                    PycRef<ASTNode> key = stack.top();
                    stack.pop();
                    kwparamList.push_front(std::make_pair(key, val));
                }
                for (int i=0; i<pparams; i++) {
                    pparamList.push_front(stack.top());
                    stack.pop();
                }
                PycRef<ASTNode> func = stack.top();
                stack.pop();

                PycRef<ASTNode> call = new ASTCall(func, pparamList, kwparamList);
                call.cast<ASTCall>()->setKW(kw);
                call.cast<ASTCall>()->setVar(var);
                stack.push(call);
            }
            break;
        case Pyc::CALL_FUNCTION_EX_A:
            {
                PycRef<ASTNode> kw;
                if (operand & 0x1) {
                    kw = stack.top();
                    stack.pop();
                }

                PycRef<ASTNode> args = stack.top();
                stack.pop();
                PycRef<ASTNode> func = stack.top();
                stack.pop();

                ASTCall::pparam_t pparamList;
                append_call_ex_args(pparamList, args);

                PycRef<ASTNode> class_node = maybe_make_class(func, pparamList, ASTCall::kwparam_t());
                if (class_node != nullptr) {
                    stack.push(class_node);
                    break;
                }

                rewrite_named_function_args(pparamList, curblock);
                ASTCall::kwparam_t kwList;
                if (kw != nullptr && expand_call_kwargs(kw, kwList))
                    kw = nullptr;
                PycRef<ASTNode> call = new ASTCall(func, pparamList, kwList);
                if (kw != nullptr)
                    call.cast<ASTCall>()->setKW(kw);
                stack.push(call);
            }
            break;
        case Pyc::CALL_METHOD_A:
            {
                ASTCall::pparam_t pparamList;
                for (int i = 0; i < operand; i++) {
                    PycRef<ASTNode> param = stack_value(stack);
                    stack.pop();
                    if (param.type() == ASTNode::NODE_FUNCTION) {
                        PycRef<ASTNode> fun_code = param.cast<ASTFunction>()->code();
                        PycRef<PycCode> code_src = fun_code.cast<ASTObject>()->object().cast<PycCode>();
                        PycRef<PycString> function_name = code_src->name();
                        if (function_name->isEqual("<lambda>")) {
                            pparamList.push_front(param);
                        } else {
                            // Decorator used
                            PycRef<ASTNode> decor_name = new ASTName(function_name);
                            curblock->append(new ASTStore(param, decor_name));

                            pparamList.push_front(decor_name);
                        }
                    } else {
                        pparamList.push_front(param);
                    }
                }
                PycRef<ASTNode> func = stack.top();
                stack.pop();
                stack.push(new ASTCall(func, pparamList, ASTCall::kwparam_t()));
            }
            break;
        case Pyc::CONTINUE_LOOP_A:
            curblock->append(new ASTKeyword(ASTKeyword::KW_CONTINUE));
            break;
        case Pyc::COMPARE_OP_A:
            {
                PycRef<ASTNode> right = stack.top();
                stack.pop();
                PycRef<ASTNode> left = stack.top();
                stack.pop();
                auto arg = operand;
                if (mod->verCompare(3, 12) == 0)
                    arg >>= 4; // changed under GH-100923
                else if (mod->verCompare(3, 13) >= 0)
                    arg >>= 5;
                PycRef<ASTCompare> cmp = new ASTCompare(left, right, arg);
                if (chain_end.count(curpos))
                    cmp->setChainLink(true);
                stack.push(cmp.cast<ASTNode>());
            }
            break;
        case Pyc::CONTAINS_OP_A:
            {
                PycRef<ASTNode> right = stack.top();
                stack.pop();
                PycRef<ASTNode> left = stack.top();
                stack.pop();
                // The operand will be 0 for 'in' and 1 for 'not in'.
                stack.push(new ASTCompare(left, right, operand ? ASTCompare::CMP_NOT_IN : ASTCompare::CMP_IN));
            }
            break;
        case Pyc::DELETE_ATTR_A:
            {
                PycRef<ASTNode> name = stack.top();
                stack.pop();
                curblock->append(new ASTDelete(new ASTBinary(name, new ASTName(code->getName(operand)), ASTBinary::BIN_ATTR)));
            }
            break;
        case Pyc::DELETE_GLOBAL_A:
            code->markGlobal(code->getName(operand));
            /* Fall through */
        case Pyc::DELETE_NAME_A:
            {
                PycRef<PycString> varname = code->getName(operand);

                if (varname->length() >= 2 && varname->value()[0] == '_'
                        && varname->value()[1] == '[') {
                    /* Don't show deletes that are a result of list comps. */
                    break;
                }

                PycRef<ASTNode> name = new ASTName(varname);
                curblock->append(new ASTDelete(name));
            }
            break;
        case Pyc::DELETE_FAST_A:
            {
                PycRef<ASTNode> name;

                if (mod->verCompare(1, 3) < 0)
                    name = new ASTName(code->getName(operand));
                else
                    name = new ASTName(code->getLocal(operand));

                if (name.cast<ASTName>()->name()->value()[0] == '_'
                        && name.cast<ASTName>()->name()->value()[1] == '[') {
                    /* Don't show deletes that are a result of list comps. */
                    break;
                }

                curblock->append(new ASTDelete(name));
            }
            break;
        case Pyc::DELETE_DEREF_A:
            /* `del x` where x is a cell (closed over by an inner function) */
            curblock->append(new ASTDelete(new ASTName(code->getCellVar(mod, operand))));
            break;
        case Pyc::DELETE_SLICE_0:
            {
                PycRef<ASTNode> name = stack.top();
                stack.pop();

                curblock->append(new ASTDelete(new ASTSubscr(name, new ASTSlice(ASTSlice::SLICE0))));
            }
            break;
        case Pyc::DELETE_SLICE_1:
            {
                PycRef<ASTNode> upper = stack.top();
                stack.pop();
                PycRef<ASTNode> name = stack.top();
                stack.pop();

                curblock->append(new ASTDelete(new ASTSubscr(name, new ASTSlice(ASTSlice::SLICE1, upper))));
            }
            break;
        case Pyc::DELETE_SLICE_2:
            {
                PycRef<ASTNode> lower = stack.top();
                stack.pop();
                PycRef<ASTNode> name = stack.top();
                stack.pop();

                curblock->append(new ASTDelete(new ASTSubscr(name, new ASTSlice(ASTSlice::SLICE2, NULL, lower))));
            }
            break;
        case Pyc::DELETE_SLICE_3:
            {
                PycRef<ASTNode> lower = stack.top();
                stack.pop();
                PycRef<ASTNode> upper = stack.top();
                stack.pop();
                PycRef<ASTNode> name = stack.top();
                stack.pop();

                curblock->append(new ASTDelete(new ASTSubscr(name, new ASTSlice(ASTSlice::SLICE3, upper, lower))));
            }
            break;
        case Pyc::DELETE_SUBSCR:
            {
                PycRef<ASTNode> key = stack.top();
                stack.pop();
                PycRef<ASTNode> name = stack.top();
                stack.pop();

                curblock->append(new ASTDelete(new ASTSubscr(name, key)));
            }
            break;
        case Pyc::DUP_TOP:
            {
                auto step = chain_step.find(curpos);
                if (step != chain_step.end()) {
                    PycRef<ASTNode> right = stack.top();
                    stack.pop();
                    PycRef<ASTNode> left = stack.top();
                    stack.pop();
                    PycRef<ASTCompare> link = new ASTCompare(left, right, step->second);
                    link->setChainLink(true);
                    stack.push(link.cast<ASTNode>());
                    break;
                }
                if (stack.empty() && curblock->blktype() == ASTBlock::BLK_EXCEPT) {
                    stack.push(new ASTObject(Pyc_None));
                    stack.push(new ASTObject(Pyc_None));
                }

                PycBuffer next_source = source;
                int next_opcode = 0, next_operand = 0, next_pos = pos;
                if (!next_source.atEof())
                    bc_next(next_source, mod, next_opcode, next_operand, next_pos);

                if (next_opcode == Pyc::ROT_THREE) {
                    stack.push(stack.top());
                    break;
                }

                /* `a = b = None`: the null node is LOAD_CONST None, a real
                   value - chain it like any other (it came out as two
                   separate `= None` statements) */
                if (stack.top() == nullptr && prev_opcode == Pyc::LOAD_CONST_A) {
                    stack.pop();
                    stack.push(new ASTObject(Pyc_None));
                }

                /* `x.a op= v`: <x> DUP_TOP LOAD_ATTR a <v> INPLACE_op ROT_TWO
                   STORE_ATTR a.  A plain copy - the chained-assignment marker
                   pushed below is never consumed here and left `x` on the
                   stack, which an except handler further down then started
                   with (a stray `self` statement).  A chained assignment
                   follows DUP_TOP with a store or with loading a target,
                   never with LOAD_ATTR. */
                if (next_opcode == Pyc::LOAD_ATTR_A && stack.top() != nullptr
                        && stack.top().type() != ASTNode::NODE_CHAINSTORE) {
                    stack.push(stack.top());
                    break;
                }

                if (stack.top().type() == PycObject::TYPE_NULL) {
                    stack.push(stack.top());
                } else if (stack.top().type() == ASTNode::NODE_CHAINSTORE) {
                    auto chainstore = stack.top();
                    stack.pop();
                    stack.push(stack.top());
                    stack.push(chainstore);
                } else {
                    stack.push(stack.top());
                    ASTNodeList::list_t targets;
                    stack.push(new ASTChainStore(targets, stack.top()));
                }
            }
            break;
        case Pyc::DUP_TOP_TWO:
            {
                PycRef<ASTNode> first = stack.top();
                stack.pop();
                PycRef<ASTNode> second = stack.top();

                stack.push(first);
                stack.push(second);
                stack.push(first);
            }
            break;
        case Pyc::DUP_TOPX_A:
            {
                std::stack<PycRef<ASTNode> > first;
                std::stack<PycRef<ASTNode> > second;

                for (int i = 0; i < operand; i++) {
                    PycRef<ASTNode> node = stack.top();
                    stack.pop();
                    first.push(node);
                    second.push(node);
                }

                while (first.size()) {
                    stack.push(first.top());
                    first.pop();
                }

                while (second.size()) {
                    stack.push(second.top());
                    second.pop();
                }
            }
            break;
        case Pyc::END_FINALLY:
            {
                /* the tail of a `with` statement's cleanup
                   (WITH_CLEANUP_START / WITH_CLEANUP_FINISH / END_FINALLY):
                   the with block is already closed, and whatever encloses it
                   (an except handler, a try body) doesn't end here */
                if (prev_opcode == Pyc::WITH_CLEANUP_FINISH)
                    break;
                bool isFinally = false;
                if (curblock->blktype() == ASTBlock::BLK_FINALLY) {
                    PycRef<ASTBlock> final = curblock;
                    blocks.pop();

                    stack = stack_hist.top();
                    stack_hist.pop();

                    curblock = blocks.top();
                    curblock->append(final.cast<ASTNode>());
                    isFinally = true;
                } else if (curblock->blktype() == ASTBlock::BLK_EXCEPT) {
                    blocks.pop();
                    PycRef<ASTBlock> prev = curblock;

                    bool isUninitAsyncFor = false;
                    if (blocks.top()->blktype() == ASTBlock::BLK_CONTAINER) {
                        auto container = blocks.top();
                        blocks.pop();
                        auto asyncForBlock = blocks.top();
                        isUninitAsyncFor = asyncForBlock->blktype() == ASTBlock::BLK_ASYNCFOR && !asyncForBlock->inited();
                        if (isUninitAsyncFor) {
                            auto tryBlock = container->nodes().front().cast<ASTBlock>();
                            if (!tryBlock->nodes().empty() && tryBlock->blktype() == ASTBlock::BLK_TRY) {
                                auto store = tryBlock->nodes().front().try_cast<ASTStore>();
                                if (store) {
                                    asyncForBlock.cast<ASTIterBlock>()->setIndex(store->dest());
                                }
                            }
                            curblock = blocks.top();
                            stack = stack_hist.top();
                            stack_hist.pop();
                            if (!curblock->inited())
                                fprintf(stderr, "Error when decompiling 'async for'.\n");
                        } else {
                            blocks.push(container);
                        }
                    }

                    if (!isUninitAsyncFor) {
                        if (curblock->size() != 0) {
                            blocks.top()->append(curblock.cast<ASTNode>());
                        }

                        curblock = blocks.top();
                        /* try/except/else: the try body jumps just past this
                           END_FINALLY (the container's end), the handlers jump
                           further (the except block's end) - the else clause
                           lies in between. */
                        const bool try_else = curblock->end() == pos
                                && prev->blktype() == ASTBlock::BLK_EXCEPT
                                && prev->end() > pos;
                        /* Turn it into an else statement. */
                        /* (end 0: the try body never jumped past the
                           handlers - it ended in return/raise - so there is
                           no else clause to place) */
                        if ((curblock->end() != pos && curblock->end() != 0) || try_else
                                || curblock.cast<ASTContainerBlock>()->hasFinally()) {
                            /* the container lasts as long as its else clause,
                               or it stays open past it */
                            if (try_else)
                                curblock->setEnd(prev->end());
                            PycRef<ASTBlock> elseblk = new ASTBlock(ASTBlock::BLK_ELSE, prev->end());
                            elseblk->init();
                            blocks.push(elseblk);
                            curblock = blocks.top();
                        }
                        else {
                            stack = stack_hist.top();
                            stack_hist.pop();
                        }
                    }
                }

                if (curblock->blktype() == ASTBlock::BLK_CONTAINER) {
                    /* This marks the end of the except block(s). */
                    PycRef<ASTContainerBlock> cont = curblock.cast<ASTContainerBlock>();
                    if (!cont->hasFinally() || isFinally) {
                        /* If there's no finally block, pop the container. */
                        blocks.pop();
                        curblock = blocks.top();
                        curblock->append(cont.cast<ASTNode>());
                    }
                }
            }
            break;
        case Pyc::EXEC_STMT:
            {
                if (stack.top().type() == ASTNode::NODE_CHAINSTORE) {
                    stack.pop();
                }
                PycRef<ASTNode> loc = stack.top();
                stack.pop();
                PycRef<ASTNode> glob = stack.top();
                stack.pop();
                PycRef<ASTNode> stmt = stack.top();
                stack.pop();

                curblock->append(new ASTExec(stmt, glob, loc));
            }
            break;
        case Pyc::FOR_ITER_A:
        case Pyc::INSTRUMENTED_FOR_ITER_A:
            {
                PycRef<ASTNode> iter = stack.top(); // Iterable
                if (mod->verCompare(3, 12) < 0) {
                    // Do not pop the iterator for py 3.12+
                    stack.pop();
                }
                /* Pop it? Don't pop it? */

                int end;
                bool comprehension = false;

                // before 3.8, there is a SETUP_LOOP instruction with block start and end position,
                //    the operand is usually a jump to a POP_BLOCK instruction
                // after 3.8, block extent has to be inferred implicitly; the operand is a jump to a position after the for block
                if (mod->majorVer() == 3 && mod->minorVer() >= 8) {
                    end = operand;
                    if (mod->verCompare(3, 10) >= 0)
                        end *= sizeof(uint16_t); // // BPO-27129
                    end += pos;
                    comprehension = strcmp(code->name()->value(), "<listcomp>") == 0;
                } else {
                    PycRef<ASTBlock> top = blocks.top();
                    end = top->end(); // block end position from SETUP_LOOP
                    if (top->blktype() == ASTBlock::BLK_WHILE) {
                        blocks.pop();
                    } else {
                        comprehension = true;
                    }
                }

                PycRef<ASTIterBlock> forblk = new ASTIterBlock(ASTBlock::BLK_FOR, curpos, end, iter);
                forblk->setComprehension(comprehension);
                blocks.push(forblk.cast<ASTBlock>());
                curblock = blocks.top();

                stack.push(NULL);
            }
            break;
        case Pyc::FOR_LOOP_A:
            {
                PycRef<ASTNode> curidx = stack.top(); // Current index
                stack.pop();
                PycRef<ASTNode> iter = stack.top(); // Iterable
                stack.pop();

                bool comprehension = false;
                PycRef<ASTBlock> top = blocks.top();
                if (top->blktype() == ASTBlock::BLK_WHILE) {
                    blocks.pop();
                } else {
                    comprehension = true;
                }
                PycRef<ASTIterBlock> forblk = new ASTIterBlock(ASTBlock::BLK_FOR, curpos, top->end(), iter);
                forblk->setComprehension(comprehension);
                blocks.push(forblk.cast<ASTBlock>());
                curblock = blocks.top();

                /* Python Docs say:
                      "push the sequence, the incremented counter,
                       and the current item onto the stack." */
                stack.push(iter);
                stack.push(curidx);
                stack.push(NULL); // We can totally hack this >_>
            }
            break;
        case Pyc::GET_AITER:
            {
                // Logic similar to FOR_ITER_A
                PycRef<ASTNode> iter = stack.top(); // Iterable
                stack.pop();

                PycRef<ASTBlock> top = blocks.top();
                if (top->blktype() == ASTBlock::BLK_WHILE) {
                    blocks.pop();
                    PycRef<ASTIterBlock> forblk = new ASTIterBlock(ASTBlock::BLK_ASYNCFOR, curpos, top->end(), iter);
                    blocks.push(forblk.cast<ASTBlock>());
                    curblock = blocks.top();
                    stack.push(nullptr);
                } else {
                     fprintf(stderr, "Unsupported use of GET_AITER outside of SETUP_LOOP\n");
                }
            }
            break;
        case Pyc::GET_ANEXT:
            break;
        case Pyc::FORMAT_VALUE_A:
            {
                auto conversion_flag = static_cast<ASTFormattedValue::ConversionFlag>(operand);
                PycRef<ASTNode> format_spec = nullptr;
                if (conversion_flag & ASTFormattedValue::HAVE_FMT_SPEC) {
                    format_spec = stack.top();
                    stack.pop();
                }
                auto val = stack.top();
                stack.pop();
                stack.push(new ASTFormattedValue(val, conversion_flag, format_spec));
            }
            break;
        case Pyc::GET_AWAITABLE:
            {
                PycRef<ASTNode> object = stack.top();
                stack.pop();
                stack.push(new ASTAwaitable(object));
            }
            break;
        case Pyc::GET_ITER:
        case Pyc::GET_YIELD_FROM_ITER:
            /* We just entirely ignore this */
            break;
        case Pyc::IMPORT_NAME_A:
            if (mod->majorVer() == 1) {
                stack.push(new ASTImport(new ASTName(code->getName(operand)), NULL));
            } else {
                PycRef<ASTNode> fromlist = stack.top();
                stack.pop();
                int level = 0;
                if (mod->verCompare(2, 5) >= 0) {
                    level = import_level_from_node(stack.top());
                    stack.pop();
                }
                stack.push(new ASTImport(new ASTName(code->getName(operand)), fromlist, level));
            }
            break;
        case Pyc::IMPORT_FROM_A:
            stack.push(new ASTName(code->getName(operand)));
            break;
        case Pyc::IMPORT_STAR:
            {
                PycRef<ASTNode> import = stack.top();
                stack.pop();
                curblock->append(new ASTStore(import, NULL));
            }
            break;
        case Pyc::IS_OP_A:
            {
                PycRef<ASTNode> right = stack.top();
                stack.pop();
                PycRef<ASTNode> left = stack.top();
                stack.pop();
                // The operand will be 0 for 'is' and 1 for 'is not'.
                stack.push(new ASTCompare(left, right, operand ? ASTCompare::CMP_IS_NOT : ASTCompare::CMP_IS));
            }
            break;
        case Pyc::JUMP_IF_FALSE_A:
        case Pyc::JUMP_IF_TRUE_A:
        case Pyc::JUMP_IF_FALSE_OR_POP_A:
        case Pyc::JUMP_IF_TRUE_OR_POP_A:
        case Pyc::POP_JUMP_IF_FALSE_A:
        case Pyc::POP_JUMP_IF_TRUE_A:
        case Pyc::POP_JUMP_FORWARD_IF_FALSE_A:
        case Pyc::POP_JUMP_FORWARD_IF_TRUE_A:
        case Pyc::INSTRUMENTED_POP_JUMP_IF_FALSE_A:
        case Pyc::INSTRUMENTED_POP_JUMP_IF_TRUE_A:
            {
                auto vb = value_boolop.find(curpos);
                if (vb != value_boolop.end() && !stack.empty()) {
                    PycRef<ASTNode> left = stack.top();
                    stack.pop();
                    pending_bool.push_back({ vb->second.second, left, vb->second.first,
                                             (ASTBlock*)curblock });
                    break;
                }
                bool region_folded_not = false;
                auto cm = cond_member.find(curpos);
                if (cm != cond_member.end() && !stack.empty()) {
                    CondRegion& R = cond_regions[cm->second];
                    R.vals.push_back(stack.top());
                    stack.pop();
                    if (curpos != R.jumps.back())
                        break;
                    if (R.vals.size() == R.jumps.size()) {
                        std::function<PycRef<ASTNode>(int)> mk = [&](int ni) -> PycRef<ASTNode> {
                            const CondNode& nd = R.nodes[ni];
                            if (nd.kind == 0)
                                return negate_condition(R.vals[nd.leaf], nd.neg);
                            if (nd.kind == 3) {
                                PycRef<ASTNode> chain;
                                if (nd.r == 1000 /* NOT_GROUP_MIXED */) {
                                    chain = R.vals[nd.l - 1];
                                    for (int v = nd.l - 2; v >= nd.leaf; --v) {
                                        int op = scan[at[R.jumps[v]]].op;
                                        chain = new ASTBinary(R.vals[v], chain,
                                                op == Pyc::JUMP_IF_TRUE_OR_POP_A
                                                        ? ASTBinary::BIN_LOG_OR
                                                        : ASTBinary::BIN_LOG_AND);
                                    }
                                } else {
                                    chain = R.vals[nd.leaf];
                                    for (int v = nd.leaf + 1; v < nd.l; ++v)
                                        chain = new ASTBinary(chain, R.vals[v], nd.r);
                                }
                                return negate_condition(chain, nd.neg);
                            }
                            return new ASTBinary(mk(nd.l), mk(nd.r),
                                    nd.kind == 1 ? ASTBinary::BIN_LOG_AND : ASTBinary::BIN_LOG_OR);
                        };
                        stack.push(mk(R.root));
                    } else {
                        stack.push(R.vals.back());
                    }
                    /* From here on it is one plain test. */
                    opcode = Pyc::POP_JUMP_IF_FALSE_A;
                    operand = R.synth_target;
                    region_folded_not = R.vals.size() == R.jumps.size()
                            && R.nodes[R.root].kind == 3;
                }
                PycRef<ASTNode> cond = stack.top();
                PycRef<ASTCondBlock> ifblk;
                int popped = ASTCondBlock::UNINITED;

                if (opcode == Pyc::POP_JUMP_IF_FALSE_A
                        || opcode == Pyc::POP_JUMP_IF_TRUE_A
                        || opcode == Pyc::POP_JUMP_FORWARD_IF_FALSE_A
                        || opcode == Pyc::POP_JUMP_FORWARD_IF_TRUE_A
                        || opcode == Pyc::INSTRUMENTED_POP_JUMP_IF_FALSE_A
                        || opcode == Pyc::INSTRUMENTED_POP_JUMP_IF_TRUE_A) {
                    /* Pop condition before the jump */
                    stack.pop();
                    popped = ASTCondBlock::PRE_POPPED;
                }

                bool prev_hist_top_empty = stack_hist.empty() || stack_hist.top().empty();
                /* Store the current stack for the else statement(s) */
                stack_hist.push(stack);

                if (opcode == Pyc::JUMP_IF_FALSE_OR_POP_A
                        || opcode == Pyc::JUMP_IF_TRUE_OR_POP_A) {
                    /* Pop condition only if condition is met */
                    stack.pop();
                    popped = ASTCondBlock::POPPED;
                }

                /* "Jump if true" means "Jump if not false" */
                bool neg = opcode == Pyc::JUMP_IF_TRUE_A
                        || opcode == Pyc::JUMP_IF_TRUE_OR_POP_A
                        || opcode == Pyc::POP_JUMP_IF_TRUE_A
                        || opcode == Pyc::POP_JUMP_FORWARD_IF_TRUE_A
                        || opcode == Pyc::INSTRUMENTED_POP_JUMP_IF_TRUE_A;

                int offs = operand;
                if (mod->verCompare(3, 10) >= 0)
                    offs *= sizeof(uint16_t); // // BPO-27129
                if (mod->verCompare(3, 12) >= 0
                        || opcode == Pyc::JUMP_IF_FALSE_A
                        || opcode == Pyc::JUMP_IF_TRUE_A
                        || opcode == Pyc::POP_JUMP_FORWARD_IF_TRUE_A
                        || opcode == Pyc::POP_JUMP_FORWARD_IF_FALSE_A) {
                    /* Offset is relative in these cases */
                    offs += pos;
                }

                {
                    /* A test exiting to the loop head - directly (backward) or
                       via an unconditional jump that goes there (forward, e.g.
                       the final back-edge) - left the end of some if body that
                       peephole threaded away: find which one. */
                    int head = offs;
                    for (int g = 0; g < 32 && head >= curpos; ++g) {
                        auto it = at.find(head);
                        if (it == at.end())
                            break;
                        const ScanIns& s = scan[it->second];
                        if (s.op == Pyc::JUMP_FORWARD_A)
                            head = s.next + s.arg;
                        else if (s.op == Pyc::JUMP_ABSOLUTE_A)
                            head = s.arg;
                        else
                            break;
                    }
                    if (head < curpos) {
                        int backedge = loop_backedge(head, curpos);
                        if (backedge > 0 && (offs < curpos || backedge <= offs))
                            offs = backedge;
                    }
                }

                /* A test can't skip past the end of the if/elif/else it sits
                   in except through the jump that ends that block, so a target
                   beyond it was threaded through that jump.  Jump targets are
                   never short of the real end, so stopping at the enclosing
                   end is always safe - and when that end is preceded by a
                   forward jump, the jump is the enclosing branch's own "skip
                   the else" and the child stops before it (ending exactly at
                   the parent's end would make the child claim that jump and
                   grow a bogus else).  Not clamping lets the child outlive its
                   parent; when peephole could not thread the parent's own
                   closing jump (EXTENDED_ARG wouldn't fit), nothing closes the
                   child there and the parent's elif lands inside it.
                   An if with no statements yet may be the first half of an
                   `a or b` / `a and b` test, which the merge below recognises
                   by comparing targets: leave the target alone when it has
                   that shape (same test as the merge). */
                const bool merge_shape = curblock->size() == 0
                        && (curblock->blktype() == ASTBlock::BLK_IF
                            || curblock->blktype() == ASTBlock::BLK_ELIF
                            || curblock->blktype() == ASTBlock::BLK_WHILE)
                        && (curblock->end() == offs
                            || curblock->end() == curpos
                            || curblock->end() == pos
                            || (curblock->end() < curpos && offs > curpos
                                && !curblock.cast<ASTCondBlock>()->negative()
                                && !neg));
                auto clamp_to_parent = [&](int target, const PycRef<ASTBlock>& parent) -> int {
                    if (!(mod->majorVer() == 3 && mod->minorVer() >= 6 && mod->minorVer() <= 9)
                            || target <= curpos || parent == nullptr
                            || !(parent->blktype() == ASTBlock::BLK_IF
                                 || parent->blktype() == ASTBlock::BLK_ELIF
                                 || parent->blktype() == ASTBlock::BLK_ELSE)
                            || parent->end() <= curpos || target <= parent->end())
                        return target;
                    int lim = parent->end();
                    auto li = at.find(lim);
                    if (li != at.end() && li->second > 0) {
                        const ScanIns& pv = scan[li->second - 1];
                        int d = -1;
                        if (pv.op == Pyc::JUMP_FORWARD_A)
                            d = pv.next + pv.arg;
                        else if (pv.op == Pyc::JUMP_ABSOLUTE_A && pv.arg >= pv.next)
                            d = pv.arg;
                        if (d >= lim && pv.pos > curpos)
                            lim = pv.pos;
                    }
                    return lim;
                };
                if (!merge_shape)
                    offs = clamp_to_parent(offs, curblock);

                if (cond.type() == ASTNode::NODE_COMPARE
                        && cond.cast<ASTCompare>()->op() == ASTCompare::CMP_EXCEPTION) {
                    if (curblock->blktype() == ASTBlock::BLK_EXCEPT
                            && curblock.cast<ASTCondBlock>()->cond() == NULL) {
                        blocks.pop();
                        curblock = blocks.top();

                        stack_hist.pop();
                    }

                    ifblk = new ASTCondBlock(ASTBlock::BLK_EXCEPT, offs, cond.cast<ASTCompare>()->right(), false);
                } else if (curblock->blktype() == ASTBlock::BLK_ELSE
                           && curblock->size() == 0) {
                    bool can_collapse_to_elif = false;
                    bool building_outer_else_value_chain = !stack.empty() && prev_hist_top_empty;
                    if (blocks.size() > 1) {
                        std::stack<PycRef<ASTBlock> > probe = blocks;
                        probe.pop();
                        PycRef<ASTBlock> parent = probe.top();
                        if (parent->size() > 0) {
                            PycRef<ASTNode> prev = parent->nodes().back();
                            PycRef<ASTBlock> prev_block = prev.try_cast<ASTBlock>();
                            if (prev_block != nullptr
                                    && (prev_block->blktype() == ASTBlock::BLK_IF
                                        || prev_block->blktype() == ASTBlock::BLK_ELIF))
                                can_collapse_to_elif = true;
                        }
                    }
                    if (building_outer_else_value_chain)
                        can_collapse_to_elif = false;
                    /* `else: x = a if c else b` starts exactly like an elif
                       (empty else block, empty stack, then a test).  Only
                       a ternary has pure expressions in both arms. */
                    if (can_collapse_to_elif && is_ternary_from(pos, offs))
                        can_collapse_to_elif = false;
                    /* `else: if c: return` followed by more statements of the
                       same else is not an elif: collapsing moves those
                       statements out of the else, so they run for the if
                       branch too.  It is an elif only when the inner test
                       exits straight to the else's end, or its body jumps
                       there (an elif with its own else). */
                    if (can_collapse_to_elif && mod->majorVer() == 3
                            && mod->minorVer() >= 6 && mod->minorVer() <= 9
                            && curblock->end() > 0 && offs != curblock->end()) {
                        auto follow = [&](int t) {
                            for (int g = 0; g < 32; ++g) {
                                auto it = at.find(t);
                                if (it == at.end())
                                    break;
                                const ScanIns& s = scan[it->second];
                                if (s.op == Pyc::JUMP_FORWARD_A)
                                    t = s.next + s.arg;
                                else if (s.op == Pyc::JUMP_ABSOLUTE_A)
                                    t = s.arg;
                                else
                                    break;
                            }
                            return t;
                        };
                        auto jump_dest = [&](int p) -> int {
                            auto it = at.find(p);
                            if (it == at.end() || it->second == 0)
                                return -1;
                            const ScanIns& pv = scan[it->second - 1];
                            if (pv.op == Pyc::JUMP_FORWARD_A)
                                return pv.next + pv.arg;
                            if (pv.op == Pyc::JUMP_ABSOLUTE_A)
                                return pv.arg;
                            return -1;
                        };
                        /* Where "the end of this else" is reached: its end
                           position, or - when the enclosing branch closes
                           with a jump right there - that jump's destination
                           (pycdc may give the else the parent's end). */
                        std::set<int> else_end = { follow(curblock->end()) };
                        int pe = jump_dest(curblock->end());
                        if (pe >= 0)
                            else_end.insert(follow(pe));
                        int body_end = jump_dest(offs);
                        bool body_jumps_to_end = body_end >= 0 && else_end.count(follow(body_end));
                        /* ...but not when that jump goes back to the loop
                           head: as the elif's own "skip the else" it reads as
                           a `continue`, which closes the elif and drops its
                           else (the code before this else's end) after the
                           whole chain.  `else: if c: ... continue` + the rest
                           stays correct. */
                        if (body_end >= 0 && body_end < curpos) {
                            /* (on 3.6 a jump without a line of its own is
                               put back as the forward jump it was - see the
                               rewrite before the opcode switch) */
                            auto bj = at.find(offs);
                            bool restored = mod->verCompare(3, 6) == 0
                                    && bj != at.end() && bj->second > 0
                                    && !code->startsLine(scan[bj->second - 1].pos, mod);
                            if (!restored)
                                body_jumps_to_end = false;
                        }
                        if (!body_jumps_to_end && !else_end.count(follow(offs)))
                            can_collapse_to_elif = false;
                    }

                    if (can_collapse_to_elif) {
                        /* Collapse into elif statement */
                        blocks.pop();
                        stack = stack_hist.top();
                        stack_hist.pop();
                        ifblk = new ASTCondBlock(ASTBlock::BLK_ELIF, offs, cond, neg);
                    } else {
                        ifblk = new ASTCondBlock(ASTBlock::BLK_IF, offs, cond, neg);
                    }
                } else if (curblock->size() == 0 && !curblock->inited()
                           && curblock->blktype() == ASTBlock::BLK_WHILE
                           && (offs >= curblock->end()
                               /* 3.x: the false branch lands on the loop's
                                  POP_BLOCK, just inside SETUP_LOOP's end.
                                  The first `if` in a `while True:` body
                                  never jumps there - its false branch goes
                                  back to the loop head. */
                               || op_at(offs) == Pyc::POP_BLOCK)) {
                    /* The condition for a while loop */
                    PycRef<ASTBlock> top = blocks.top();
                    blocks.pop();
                    ifblk = new ASTCondBlock(top->blktype(), offs, cond, neg);
                    if (offs < top->end())
                        while_loop_end[(ASTBlock*)ifblk] = top->end();

                    /* We don't store the stack for loops! Pop it! */
                    stack_hist.pop();
                /* Two conditional jumps in a row only form a short-circuit
                   `and`/`or` in these shapes:
                     - both bail out to the same target        -> and / not(or)
                     - the first lands on the second jump      -> JUMP_IF_*_OR_POP chain
                     - the first lands just past the second    -> or
                   Anything else (the first jump aims somewhere further ahead)
                   was a nested `if` in the source, and merging it into a
                   boolean op silently inverts the logic.
                   Note the `or` shape has to be checked independently of where
                   the *second* jump goes: inside a loop its false branch is a
                   backward `continue`, so offs < end(). */
                } else if (curblock->size() == 0
                           && (curblock->blktype() == ASTBlock::BLK_IF
                           || curblock->blktype() == ASTBlock::BLK_ELIF
                           || curblock->blktype() == ASTBlock::BLK_WHILE)
                           /* 3.6: two tests leaving through the same exit with a
                              folded `not` (POP_JUMP_IF_TRUE) on either one were
                              nested ifs - `a and not b` keeps its UNARY_NOT. */
                           && !(mod->verCompare(3, 6) == 0 && curblock->end() == offs
                                && (curblock.cast<ASTCondBlock>()->negative() || neg
                                    || region_folded_not
                                    || folded_not_blocks.count((ASTBlock*)curblock))
                                && !is_assert_body(pos))
                           && (curblock->end() == offs
                               || curblock->end() == curpos
                               || curblock->end() == pos
                               /* The first test leaves backwards (to the
                                  loop head) and this one forwards: the same
                                  exit only if the forward jump ends up at
                                  that loop head too (it lands on a jump back
                                  that peephole did not thread it through).
                                  Going anywhere else it is a nested if - with
                                  an else on the outer one the two readings
                                  even differ in what they do. */
                               || (curblock->end() < curpos && offs > curpos
                                   && !curblock.cast<ASTCondBlock>()->negative()
                                   && !neg
                                   && follow_uncond(offs) == follow_uncond(curblock->end())))) {
                    PycRef<ASTNode> newcond;
                    PycRef<ASTCondBlock> top = curblock.cast<ASTCondBlock>();
                    PycRef<ASTNode> cond1 = top->cond();
                    blocks.pop();

                    if (curblock->blktype() == ASTBlock::BLK_WHILE) {
                        stack_hist.pop();
                    } else {
                        FastStack s_top = stack_hist.top();
                        stack_hist.pop();
                        stack_hist.pop();
                        stack_hist.push(s_top);
                    }

                    /* How the two tests combine depends on where the first
                       one jumps AND on the polarity of both jumps. Mixing the
                       polarities up drops the negation of the first operand
                       and silently flips the condition. */
                    bool newneg = neg;
                    if (curblock->end() == offs) {
                        /* Both tests bail out to the same target. */
                        if (top->negative() && neg) {
                            /* if not (blah or blah) */
                            newcond = new ASTBinary(cond1, cond, ASTBinary::BIN_LOG_OR);
                            newneg = true;
                        } else {
                            /* if <a> and <b>, each negated as its jump demands */
                            newcond = new ASTBinary(negate_condition(cond1, top->negative()),
                                                    negate_condition(cond, neg),
                                                    ASTBinary::BIN_LOG_AND);
                            newneg = false;
                        }
                    } else if (curblock->end() == curpos) {
                        /* JUMP_IF_*_OR_POP: the first test feeds its value
                           into the second one, so they form one expression. */
                        newcond = new ASTBinary(cond1, cond,
                                top->negative() ? ASTBinary::BIN_LOG_OR
                                                : ASTBinary::BIN_LOG_AND);
                        newneg = neg;
                    } else if (curblock->end() == pos) {
                        /* The first test jumps straight into the body: taking
                           that jump, or passing the second test, runs it. */
                        newcond = new ASTBinary(negate_condition(cond1, !top->negative()),
                                                negate_condition(cond, neg),
                                                ASTBinary::BIN_LOG_OR);
                        newneg = false;
                    } else if (curblock->end() < curpos && offs > curpos
                            && !top->negative() && !neg) {
                        /*
                         * Mixed-direction short-circuit guards can show up as
                         * a backward/loop-local condition followed by a forward
                         * condition guarding the same block. Collapsing these to
                         * "or" produces incorrect output such as:
                         *     if oEquip or oEquip.IsInitWeapon():
                         * Preserve the guard semantics with a conservative "and".
                         */
                        newcond = new ASTBinary(cond1, cond, ASTBinary::BIN_LOG_AND);
                    } else {
                        /* if blah or blah */
                        newcond = new ASTBinary(cond1, cond, ASTBinary::BIN_LOG_OR);
                    }
                    /* the merged test answers to the block around it now */
                    if (top->blktype() != ASTBlock::BLK_WHILE)
                        offs = clamp_to_parent(offs, blocks.top());
                    ifblk = new ASTCondBlock(top->blktype(), offs, newcond, newneg);
                    auto wle = while_loop_end.find((ASTBlock*)top);
                    if (wle != while_loop_end.end())
                        while_loop_end[(ASTBlock*)ifblk] = wle->second;
                } else if (curblock->blktype() == ASTBlock::BLK_FOR
                            && curblock.cast<ASTIterBlock>()->isComprehension()
                            && mod->verCompare(2, 7) >= 0
                            && offs <= curpos) {
                    /* Comprehension condition.  A POP_JUMP_IF_TRUE back to the
                       loop means `if not <cond>` (peephole folds the
                       UNARY_NOT into the jump), and several `if` clauses -
                       or one `if a and b` - arrive as one jump each: AND
                       them together instead of keeping only the last. */
                    PycRef<ASTIterBlock> comp = curblock.cast<ASTIterBlock>();
                    PycRef<ASTNode> test = negate_condition(cond, neg);
                    if (comp->condition() != nullptr)
                        test = new ASTBinary(comp->condition(), test, ASTBinary::BIN_LOG_AND);
                    comp->setCondition(test);
                    stack_hist.pop();
                    // TODO: Handle older python versions, where condition
                    // is laid out a little differently.
                    break;
                } else {
                    /* Plain old if statement */
                    ifblk = new ASTCondBlock(ASTBlock::BLK_IF, offs, cond, neg);
                }

                if (popped)
                    ifblk->init(popped);

                if (region_folded_not)
                    folded_not_blocks.insert((ASTBlock*)ifblk);
                blocks.push(ifblk.cast<ASTBlock>());
                curblock = blocks.top();
            }
            break;
        case Pyc::JUMP_ABSOLUTE_A:
        // bpo-47120: Replaced JUMP_ABSOLUTE by the relative jump JUMP_BACKWARD.
        case Pyc::JUMP_BACKWARD_A:
        case Pyc::JUMP_BACKWARD_NO_INTERRUPT_A:
            {
                if (prev_opcode == Pyc::RAISE_VARARGS_A) {
                    break;
                }
                int offs = operand;
                if (mod->verCompare(3, 10) >= 0)
                    offs *= sizeof(uint16_t); // // BPO-27129 

                if (offs < pos) {
                    /* Up to 3.7 a `continue` inside an except handler is
                       CONTINUE_LOOP (the handler body runs under a
                       FINALLY_TRY frame).  POP_EXCEPT followed by a jump back
                       to the loop head is the handler falling off its end,
                       threaded through the jump past the try statement when
                       that statement ends the loop body - not a `continue`.
                       Same after the END_FINALLY of the implicit cleanup an
                       `except X as e:` handler ends with. */
                    if (mod->majorVer() == 3 && mod->minorVer() <= 7
                            && (prev_opcode == Pyc::POP_EXCEPT
                                || prev_opcode == Pyc::END_FINALLY)
                            && curblock->blktype() == ASTBlock::BLK_EXCEPT) {
                        /* Finish this handler the way the unthreaded
                           JUMP_FORWARD past the other handlers does: file it
                           (even with an empty body - `except: pass`) and open
                           a placeholder for a following handler; END_FINALLY
                           drops the placeholder if none comes. */
                        PycRef<ASTBlock> handler = curblock;
                        if (!stack_hist.empty()) {
                            if (stack.empty())
                                stack = stack_hist.top();
                            stack_hist.pop();
                        }
                        blocks.pop();
                        blocks.top()->append(handler.cast<ASTNode>());
                        stack_hist.push(stack);
                        int hend = handlers_end(pos);
                        PycRef<ASTBlock> next = new ASTCondBlock(ASTBlock::BLK_EXCEPT,
                                                                 hend > pos ? hend : handler->end(),
                                                                 NULL, false);
                        next->init();
                        blocks.push(next);
                        curblock = blocks.top();
                        break;
                    }
                    /* `if c: ... else: continue` (the if body's JUMP_FORWARD
                       opened this else) or `for ...: ... else: continue` (the
                       loop's POP_BLOCK did): the else starts by going back to
                       the enclosing loop's head.  loop_backedge() is -1 when
                       this jump is that loop's own final back-edge. */
                    if (curblock->blktype() == ASTBlock::BLK_ELSE
                            && curblock->size() == 0 && curblock->end() >= pos
                            && loop_backedge(offs, curpos) > 0) {
                        curblock->append(new ASTKeyword(ASTKeyword::KW_CONTINUE));
                        break;
                    }
                    /* `if c: continue / else: ...`: the jump skipping the
                       else follows the `continue` and nothing reaches it, but
                       read as a second `continue` it closes the enclosing if
                       early.  It is that if's own jump when the if (just
                       closed by the `continue`) ends right after it.  Other
                       unreachable jumps are kept: after `if c: return` a
                       threaded-away `continue` is still the next statement,
                       and an `else: continue` (case above) is what its
                       block ends at. */
                    if (mod->majorVer() == 3 && mod->minorVer() >= 6 && mod->minorVer() <= 9
                            && (prev_opcode == Pyc::JUMP_ABSOLUTE_A
                                || prev_opcode == Pyc::JUMP_FORWARD_A
                                || prev_opcode == Pyc::CONTINUE_LOOP_A)
                            && !any_jump_target.count(curpos)
                            && curblock->size() > 0) {
                        PycRef<ASTBlock> last = curblock->nodes().back().try_cast<ASTBlock>();
                        if (last != nullptr
                                && (last->blktype() == ASTBlock::BLK_IF
                                    || last->blktype() == ASTBlock::BLK_ELIF)
                                && last->end() == pos)
                            break;
                    }
                    if (prev_opcode == Pyc::JUMP_FORWARD_A
                            || prev_opcode == Pyc::INSTRUMENTED_JUMP_FORWARD_A) {
                        break;
                    }
                    /* The try body's jump past the handlers, threaded back to
                       the loop head (the try statement ends the loop body).
                       As a JUMP_FORWARD it would open the except block for a
                       bare `except:` (typed ones open from their test); do
                       that here, ending it past the handlers' END_FINALLY,
                       which is where the jump went before threading. */
                    if (curblock->blktype() == ASTBlock::BLK_CONTAINER
                            && mod->majorVer() == 3 && mod->minorVer() >= 6
                            && mod->minorVer() <= 9
                            && prev_opcode == Pyc::POP_BLOCK) {
                        PycRef<ASTContainerBlock> cont = curblock.cast<ASTContainerBlock>();
                        if (cont->hasExcept() && cont->except() == pos
                                && op_at(pos) != Pyc::DUP_TOP) {
                            int end = handlers_end(pos);
                            if (end > pos) {
                                stack_hist.push(stack);
                                curblock->setEnd(end);
                                PycRef<ASTBlock> except = new ASTCondBlock(ASTBlock::BLK_EXCEPT, end, NULL, false);
                                except->init();
                                blocks.push(except);
                                curblock = blocks.top();
                                break;
                            }
                        }
                    }
                    if (curblock->blktype() == ASTBlock::BLK_CONTAINER) {
                        break;
                    } else if (curblock->blktype() == ASTBlock::BLK_FOR) {
                        bool is_jump_to_start = offs == curblock.cast<ASTIterBlock>()->start();
                        if (is_jump_to_start && !curblock.cast<ASTIterBlock>()->isComprehension()
                                && written_last_continue(offs))
                            curblock->append(new ASTKeyword(ASTKeyword::KW_CONTINUE));
                        bool should_pop_for_block = curblock.cast<ASTIterBlock>()->isComprehension();
                        // in v3.8, SETUP_LOOP is deprecated and for blocks aren't terminated by POP_BLOCK, so we add them here
                        bool should_add_for_block = mod->majorVer() == 3 && mod->minorVer() >= 8 && is_jump_to_start && !curblock.cast<ASTIterBlock>()->isComprehension();

                        if (should_pop_for_block || should_add_for_block) {
                            PycRef<ASTNode> top = stack.top();

                            if (top.type() == ASTNode::NODE_COMPREHENSION) {
                                PycRef<ASTComprehension> comp = top.cast<ASTComprehension>();

                                comp->addGenerator(curblock.cast<ASTIterBlock>());
                            }

                            PycRef<ASTBlock> tmp = curblock;
                            blocks.pop();
                            curblock = blocks.top();
                            if (should_add_for_block) {
                                curblock->append(tmp.cast<ASTNode>());
                            }
                        }
                    } else if (curblock->blktype() == ASTBlock::BLK_ELSE) {
                        /* An else that ends by going back to the loop head
                           before the loop's last back-edge ends in `continue`
                           (the case where an enclosing if/elif also ends here
                           was turned into a JUMP_FORWARD above). */
                        if (mod->majorVer() == 3 && mod->minorVer() >= 6
                                && mod->minorVer() <= 9
                                && curblock->end() == pos && curblock->size() > 0
                                && loop_backedge(offs, curpos) > 0) {
                            curblock->append(new ASTKeyword(ASTKeyword::KW_CONTINUE));
                        }
                        stack = stack_hist.top();
                        stack_hist.pop();

                        blocks.pop();
                        blocks.top()->append(curblock.cast<ASTNode>());
                        curblock = blocks.top();

                        if (curblock->blktype() == ASTBlock::BLK_CONTAINER
                                && !curblock.cast<ASTContainerBlock>()->hasFinally()) {
                            blocks.pop();
                            blocks.top()->append(curblock.cast<ASTNode>());
                            curblock = blocks.top();
                        }
                    } else {
                        bool collapse_loop_filter = false;
                        if ((curblock->blktype() == ASTBlock::BLK_IF
                                || curblock->blktype() == ASTBlock::BLK_ELIF
                                || curblock->blktype() == ASTBlock::BLK_ELSE)
                                && curblock->end() == offs) {
                            std::stack<PycRef<ASTBlock> > probe = blocks;
                            while (probe.size() > 1) {
                                probe.pop();
                                PycRef<ASTBlock> parent = probe.top();
                                if ((parent->blktype() == ASTBlock::BLK_IF
                                        || parent->blktype() == ASTBlock::BLK_ELIF
                                        || parent->blktype() == ASTBlock::BLK_ELSE)
                                        && parent->end() == offs) {
                                    continue;
                                }
                                if (parent->blktype() == ASTBlock::BLK_FOR
                                        || parent->blktype() == ASTBlock::BLK_WHILE
                                        || parent->blktype() == ASTBlock::BLK_ASYNCFOR) {
                                    collapse_loop_filter = true;
                                }
                                break;
                            }
                        }

                        if (collapse_loop_filter) {
                            if (written_last_continue(offs))
                                curblock->append(new ASTKeyword(ASTKeyword::KW_CONTINUE));
                            while ((curblock->blktype() == ASTBlock::BLK_IF
                                    || curblock->blktype() == ASTBlock::BLK_ELIF
                                    || curblock->blktype() == ASTBlock::BLK_ELSE)
                                    && curblock->end() == offs
                                    && blocks.size() > 1) {
                                PycRef<ASTBlock> child = curblock;
                                blocks.pop();
                                PycRef<ASTBlock> parent = blocks.top();
                                parent->append(child.cast<ASTNode>());

                                if (!stack_hist.empty()) {
                                    stack = stack_hist.top();
                                    stack_hist.pop();
                                }

                                curblock = parent;
                            }
                            break;
                        }

                        bool skip_dead_continue = false;
                        if (curblock->size() > 0) {
                            PycRef<ASTNode> last = curblock->nodes().back();
                            if (last != nullptr && last->type() == ASTNode::NODE_KEYWORD
                                    && last.cast<ASTKeyword>()->key() == ASTKeyword::KW_BREAK) {
                                skip_dead_continue = true;
                            }
                        }

                        /* `if a: ... continue / else: ...`: the if's own
                           jump past the else still follows the `continue`
                           (dead, but it's what opens the else).  Leave the
                           if open for it instead of closing it here, or the
                           else's statements land after the whole if. */
                        bool skip_jump_follows = false;
                        if (mod->majorVer() == 3 && mod->minorVer() >= 6
                                && mod->minorVer() <= 9
                                && (curblock->blktype() == ASTBlock::BLK_IF
                                    || curblock->blktype() == ASTBlock::BLK_ELIF)
                                && curblock->end() > pos) {
                            auto ni = at.find(pos);
                            if (ni != at.end()) {
                                const ScanIns& nx = scan[ni->second];
                                bool fwd = nx.op == Pyc::JUMP_FORWARD_A
                                        || (nx.op == Pyc::JUMP_ABSOLUTE_A && nx.arg > nx.pos);
                                /* 3.6: or that jump threaded back to this loop's
                                   head (the if/elif ends the loop body).  With no
                                   line of its own it is no `continue`; the rewrite
                                   before the opcode switch puts it back. */
                                bool threaded = mod->verCompare(3, 6) == 0
                                        && nx.op == Pyc::JUMP_ABSOLUTE_A && nx.arg == offs
                                        && !code->startsLine(nx.pos, mod)
                                        && !any_jump_target.count(nx.pos)
                                        && loop_backedge(nx.arg, nx.pos) > nx.next;
                                skip_jump_follows = (fwd || threaded) && nx.next == curblock->end();
                            }
                        }

                        if (!skip_dead_continue && skip_jump_follows) {
                            curblock->append(new ASTKeyword(ASTKeyword::KW_CONTINUE));
                        } else if (!skip_dead_continue) {
                            curblock->append(new ASTKeyword(ASTKeyword::KW_CONTINUE));

                            while ((curblock->blktype() == ASTBlock::BLK_IF
                                    || curblock->blktype() == ASTBlock::BLK_ELIF
                                    || curblock->blktype() == ASTBlock::BLK_ELSE)
                                    && blocks.size() > 1) {
                                PycRef<ASTBlock> child = curblock;
                                blocks.pop();
                                PycRef<ASTBlock> parent = blocks.top();
                                parent->append(child.cast<ASTNode>());

                                if (!stack_hist.empty()) {
                                    stack = stack_hist.top();
                                    stack_hist.pop();
                                }

                                curblock = parent;
                                /* The enclosing if ending at the same place only
                                   "continues" too if that place goes straight
                                   back to the loop head; otherwise more of the
                                   loop body follows it (`if fMaxDis: ...` then
                                   `lstHero.append(...)` - a cascaded continue
                                   would skip the append). */
                                if ((curblock->blktype() == ASTBlock::BLK_IF
                                        || curblock->blktype() == ASTBlock::BLK_ELIF
                                        || curblock->blktype() == ASTBlock::BLK_ELSE)
                                        && curblock->end() == child->end()
                                        && (mod->majorVer() != 3 || mod->minorVer() < 6
                                            || mod->minorVer() > 9
                                            || follow_uncond(child->end()) == offs)) {
                                    curblock->append(new ASTKeyword(ASTKeyword::KW_CONTINUE));
                                    continue;
                                }

                                break;
                            }
                        }
                    }

                    /* We're in a loop, this jumps back to the start */
                    /* I think we'll just ignore this case... */
                    break; // Bad idea? Probably!
                }

                if (curblock->blktype() == ASTBlock::BLK_CONTAINER) {
                    PycRef<ASTContainerBlock> cont = curblock.cast<ASTContainerBlock>();
                    if (cont->hasExcept() && pos < cont->except()) {
                        PycRef<ASTBlock> except = new ASTCondBlock(ASTBlock::BLK_EXCEPT, 0, NULL, false);
                        except->init();
                        blocks.push(except);
                        curblock = blocks.top();
                    }
                    break;
                }

                if (!stack_hist.empty()) {
                    stack = stack_hist.top();
                    stack_hist.pop();
                } else {
                    fprintf(stderr, "Warning: Stack history is empty, something wrong might have happened\n");
                }

                PycRef<ASTBlock> prev = curblock;
                PycRef<ASTBlock> nil;
                bool push = true;

                do {
                    blocks.pop();

                    blocks.top()->append(prev.cast<ASTNode>());

                    if (prev->blktype() == ASTBlock::BLK_IF
                            || prev->blktype() == ASTBlock::BLK_ELIF) {
                        if (push) {
                            stack_hist.push(stack);
                        }
                        PycRef<ASTBlock> next = new ASTBlock(ASTBlock::BLK_ELSE, blocks.top()->end());
                        if (prev->inited() == ASTCondBlock::PRE_POPPED) {
                            next->init(ASTCondBlock::PRE_POPPED);
                        }

                        blocks.push(next.cast<ASTBlock>());
                        prev = nil;
                    } else if (prev->blktype() == ASTBlock::BLK_EXCEPT) {
                        if (push) {
                            stack_hist.push(stack);
                        }
                        PycRef<ASTBlock> next = new ASTCondBlock(ASTBlock::BLK_EXCEPT, blocks.top()->end(), NULL, false);
                        next->init();

                        blocks.push(next.cast<ASTBlock>());
                        prev = nil;
                    } else if (prev->blktype() == ASTBlock::BLK_ELSE) {
                        /* Special case */
                        prev = blocks.top();
                        if (!push) {
                            stack = stack_hist.top();
                            stack_hist.pop();
                        }
                        push = false;

                        if (prev->blktype() == ASTBlock::BLK_MAIN) {
                            prev = nil;
                        }
                    } else {
                        prev = nil;
                    }

                } while (prev != nil);

                curblock = blocks.top();
            }
            break;
        case Pyc::JUMP_FORWARD_A:
        case Pyc::INSTRUMENTED_JUMP_FORWARD_A:
            {
                int offs = operand;
                if (mod->verCompare(3, 10) >= 0)
                    offs *= sizeof(uint16_t); // // BPO-27129

                int jump_target = pos + offs;

                /* 3.6: `if a: <if/elif chain, every branch returning> else: ...`.
                   The inner chain's end label is this very jump, the outer
                   if's jump over its else - dead after the return, but kept
                   because it starts a block.  The return has already closed
                   the outer if: reopen it, and give the inner chain the else
                   that put the label there. */
                if (mod->verCompare(3, 6) == 0 && prev_terminal_flow && offs >= 0
                        && curblock->size() > 0 && !any_jump_target.count(curpos)
                        && !code->startsLine(curpos, mod)) {
                    PycRef<ASTBlock> last = curblock->nodes().back().try_cast<ASTBlock>();
                    /* compile.c only ever puts a JUMP_FORWARD after an if body
                       to skip that if's else: the jump being there means the
                       else is there, whether the body ended in a return or a
                       raise, and even when the else is just `pass`
                       (offs == 0). */
                    if (last != nullptr
                            && (last->blktype() == ASTBlock::BLK_IF
                                || last->blktype() == ASTBlock::BLK_ELIF)
                            && last->end() == pos && last->size() > 0
                            && (is_return_node(last->nodes().back())
                                || last->nodes().back().type() == ASTNode::NODE_RAISE)) {
                        curblock->removeLast();
                        wrap_else_after_returning_if(last);
                        stack_hist.push(stack);
                        blocks.push(last);
                        curblock = last;
                    }
                }

                /* A finished else can't take another else.  When the else
                   ending here sits in an if/elif that ends here as well, this
                   jump is that if's "skip the else" (`if a: (if b: X else: Y)
                   elif c: ...`): close the else(s), as the loop top would at
                   `pos`, and handle the jump for the if. */
                if (offs != 0 && curblock->blktype() == ASTBlock::BLK_ELSE
                        && curblock->end() == pos && curblock->size() > 0
                        && blocks.size() > 2) {
                    std::stack<PycRef<ASTBlock> > probe = blocks;
                    bool if_elses = true;
                    while (probe.size() > 1
                            && probe.top()->blktype() == ASTBlock::BLK_ELSE
                            && probe.top()->end() == pos) {
                        probe.pop();
                        if (!else_of_if(probe.top()))
                            if_elses = false;
                    }
                    PycRef<ASTBlock> owner = probe.top();
                    if (if_elses
                            && (owner->blktype() == ASTBlock::BLK_IF
                                || owner->blktype() == ASTBlock::BLK_ELIF)
                            && owner->end() == pos) {
                        while (curblock != owner && blocks.size() > 1) {
                            if (!stack_hist.empty()) {
                                stack = stack_hist.top();
                                stack_hist.pop();
                            }
                            PycRef<ASTBlock> done = curblock;
                            blocks.pop();
                            curblock = blocks.top();
                            curblock->append(done.cast<ASTNode>());
                        }
                    }
                }

                /* block_ends_at_jump(), but also when peephole threaded this
                   jump: an if whose false exit is an unconditional jump X
                   ending up where this one ends up (X was this jump's real
                   target) is finished here too. */
                const bool threading_era = mod->majorVer() == 3
                        && mod->minorVer() >= 6 && mod->minorVer() <= 9;
                const int jt_final = threading_era ? follow_uncond(jump_target) : jump_target;
                auto ends_here = [&](const PycRef<ASTBlock>& blk) -> bool {
                    if (block_ends_at_jump(blk, jump_target, pos))
                        return true;
                    if (!threading_era || blk == nullptr)
                        return false;
                    if ((blk->blktype() == ASTBlock::BLK_IF
                            || blk->blktype() == ASTBlock::BLK_ELIF)
                            && blk->end() > pos
                            && follow_uncond(blk->end()) == jt_final)
                        return true;
                    return false;
                };

                /* Does this jump close out finished if/else blocks and hand an
                   else to an enclosing if that ends right here? */
                bool closes_finished_ifs = false;
                if (blocks.size() > 1 && curblock->end() != pos
                        && ends_here(curblock)) {
                    std::stack<PycRef<ASTBlock> > probe = blocks;
                    while (probe.size() > 1
                            && ends_here(probe.top())) {
                        probe.pop();
                    }
                    PycRef<ASTBlock> outer = probe.empty() ? nullptr : probe.top();
                    closes_finished_ifs = outer != nullptr
                            && (outer->blktype() == ASTBlock::BLK_IF
                                || outer->blktype() == ASTBlock::BLK_ELIF)
                            && outer->end() == pos;
                }

                /* A jump right after a return is usually dead code - unless it
                   is the "skip the else" jump of an if whose body happened to
                   end in a return; dropping it there loses the whole else. */
                const bool introduces_else = closes_finished_ifs
                        || (offs != 0 && curblock->end() == pos
                            && (curblock->blktype() == ASTBlock::BLK_IF
                                || curblock->blktype() == ASTBlock::BLK_ELIF));
                (void)introduces_else;

                bool collapse_loop_common_tail = false;
                /* Not while an expression is being built (a ternary chain in
                   `for x in range(0, a if c else b)` sits between SETUP_LOOP
                   and FOR_ITER, inside the provisional loop block): closing
                   the arms here throws their values away. */
                const bool value_in_flight = !stack_hist.empty()
                        && stack.size() > stack_hist.top().size();
                if ((curblock->blktype() == ASTBlock::BLK_IF
                        || curblock->blktype() == ASTBlock::BLK_ELIF
                        || curblock->blktype() == ASTBlock::BLK_ELSE)
                        && !value_in_flight
                        && blocks.size() > 1) {
                    std::stack<PycRef<ASTBlock> > probe = blocks;
                    PycRef<ASTBlock> child = probe.top();
                    probe.pop();
                    bool saw_same_end_parent = false;
                    while (!probe.empty()) {
                        PycRef<ASTBlock> parent = probe.top();
                        if ((parent->blktype() == ASTBlock::BLK_IF
                                || parent->blktype() == ASTBlock::BLK_ELIF
                                || parent->blktype() == ASTBlock::BLK_ELSE)
                                && parent->end() == child->end()) {
                            saw_same_end_parent = true;
                            child = parent;
                            probe.pop();
                            continue;
                        }
                        if (saw_same_end_parent
                                && (parent->blktype() == ASTBlock::BLK_FOR
                                    || parent->blktype() == ASTBlock::BLK_WHILE
                                    || parent->blktype() == ASTBlock::BLK_ASYNCFOR)
                                && jump_target < parent->end()) {
                            collapse_loop_common_tail = true;
                        }
                        break;
                    }
                }

                if (collapse_loop_common_tail) {
                    int chain_end = curblock->end();
                    while ((curblock->blktype() == ASTBlock::BLK_IF
                            || curblock->blktype() == ASTBlock::BLK_ELIF
                            || curblock->blktype() == ASTBlock::BLK_ELSE)
                            && curblock->end() == chain_end
                            && blocks.size() > 1) {
                        PycRef<ASTBlock> child = curblock;
                        blocks.pop();
                        PycRef<ASTBlock> parent = blocks.top();
                        parent->append(child.cast<ASTNode>());

                        if (!stack_hist.empty()) {
                            stack = stack_hist.top();
                            stack_hist.pop();
                        }

                        curblock = parent;
                    }
                    break;
                }

                if ((curblock->blktype() == ASTBlock::BLK_FOR
                        || curblock->blktype() == ASTBlock::BLK_ASYNCFOR
                        || curblock->blktype() == ASTBlock::BLK_WHILE)
                        && jump_target < curblock->end()) {
                    break;
                }

                if (curblock->blktype() == ASTBlock::BLK_CONTAINER) {
                    PycRef<ASTContainerBlock> cont = curblock.cast<ASTContainerBlock>();
                    if (cont->hasExcept()) {
                        stack_hist.push(stack);

                        curblock->setEnd(pos+offs);
                        PycRef<ASTBlock> except = new ASTCondBlock(ASTBlock::BLK_EXCEPT, pos+offs, NULL, false);
                        except->init();
                        blocks.push(except);
                        curblock = blocks.top();
                    }
                    break;
                }

                /* A JUMP_FORWARD can sit at the end of several nested
                   blocks at once: the inner if/else chains simply run out
                   here (they land on the jump target), while the `else` this
                   jump introduces belongs to the enclosing if that ends at
                   this very instruction. Close the finished ones first, or the
                   else gets hung off the innermost block and the branch bodies
                   end up under the wrong condition. */
                if (closes_finished_ifs) {
                    while (blocks.size() > 1
                            && ends_here(curblock)) {
                        PycRef<ASTBlock> done = curblock;
                        if (!stack_hist.empty()) {
                            /* An empty arm holding a value is a ternary arm
                               (`(a if c2 else b) if c1 else d`): keep the
                               value and let CheckIfExpr fold the pair. */
                            if (done->size() > 0 || stack.empty())
                                stack = stack_hist.top();
                            stack_hist.pop();
                        }
                        blocks.pop();
                        curblock = blocks.top();
                        curblock->append(done.cast<ASTNode>());
                        CheckIfExpr(stack, curblock);
                    }
                }

                if (!stack_hist.empty()) {
                    if (stack.empty()) // if it's part of if-expression, TOS at the moment is the result of "if" part
                        stack = stack_hist.top();
                    stack_hist.pop();
                }

                PycRef<ASTBlock> prev = curblock;
                PycRef<ASTBlock> nil;
                bool push = true;

                do {
                    blocks.pop();

                    if (!blocks.empty())
                        blocks.top()->append(prev.cast<ASTNode>());

                    if (prev->blktype() == ASTBlock::BLK_IF
                            || prev->blktype() == ASTBlock::BLK_ELIF) {
                        if (offs == 0) {
                            /* A jump over nothing is still the jump over an
                               else: `else: pass`.  (Not while a value is
                               being built - there it is an empty ternary /
                               boolean arm.) */
                            if (mod->verCompare(3, 6) == 0 && !blocks.empty()
                                    && prev->size() > 0 && stack.empty()) {
                                PycRef<ASTBlock> empty_else = new ASTBlock(ASTBlock::BLK_ELSE, pos);
                                empty_else->init();
                                empty_else->append(new ASTKeyword(ASTKeyword::KW_PASS));
                                blocks.top()->append(empty_else.cast<ASTNode>());
                            }
                            prev = nil;
                            continue;
                        }

                        if (push) {
                            stack_hist.push(stack);
                        }
                        /* An else can't outlive the block around it.  Peephole
                           threads the jump at the end of a nested if/ternary
                           that lands on the enclosing branch's own closing jump
                           straight to that jump's target, e.g.
                               x = (a if c2 else b) if c1 else d
                           sends a's jump past d.  Clamp to the enclosing end. */
                        int else_end = pos + offs;
                        if (!blocks.empty()) {
                            PycRef<ASTBlock> outer = blocks.top();
                            if ((outer->blktype() == ASTBlock::BLK_IF
                                    || outer->blktype() == ASTBlock::BLK_ELIF
                                    || outer->blktype() == ASTBlock::BLK_ELSE)
                                    && outer->end() > pos && outer->end() < else_end)
                                else_end = outer->end();
                        }
                        PycRef<ASTBlock> next = new ASTBlock(ASTBlock::BLK_ELSE, else_end);
                        else_jump_target[(ASTBlock*)next] = pos + offs;
                        if (prev->inited() == ASTCondBlock::PRE_POPPED) {
                            next->init(ASTCondBlock::PRE_POPPED);
                        }

                        blocks.push(next.cast<ASTBlock>());
                        prev = nil;
                    } else if (prev->blktype() == ASTBlock::BLK_EXCEPT) {
                        if (offs == 0) {
                            prev = nil;
                            continue;
                        }

                        if (push) {
                            stack_hist.push(stack);
                        }
                        PycRef<ASTBlock> next = new ASTCondBlock(ASTBlock::BLK_EXCEPT, pos+offs, NULL, false);
                        next->init();

                        blocks.push(next.cast<ASTBlock>());
                        prev = nil;
                    } else if (prev->blktype() == ASTBlock::BLK_ELSE) {
                        /* Special case */
                        /* The else just finished may be the false arm of a
                           ternary nested in the enclosing if's true arm
                           (`(a if c2 else b) if c1 else d`): fold that pair
                           now, before the enclosing if grows its own else. */
                        size_t nodes_before = blocks.top()->size();
                        CheckIfExpr(stack, blocks.top());
                        bool folded = blocks.top()->size() < nodes_before;
                        prev = blocks.top();
                        if (!push) {
                            /* ...and don't throw the folded value away by
                               rewinding to the stack the if started with. */
                            if (!folded)
                                stack = stack_hist.top();
                            stack_hist.pop();
                        }
                        push = false;

                        if (prev->blktype() == ASTBlock::BLK_MAIN) {
                            /* Something went out of control! */
                            prev = nil;
                        }
                    } else if (prev->blktype() == ASTBlock::BLK_TRY
                            && prev->end() < pos+offs) {
                        /* Need to add an except/finally block */
                        stack = stack_hist.top();
                        stack_hist.pop();

                        if (blocks.top()->blktype() == ASTBlock::BLK_CONTAINER) {
                            PycRef<ASTContainerBlock> cont = blocks.top().cast<ASTContainerBlock>();
                            if (cont->hasExcept()) {
                                if (push) {
                                    stack_hist.push(stack);
                                }

                                PycRef<ASTBlock> except = new ASTCondBlock(ASTBlock::BLK_EXCEPT, pos+offs, NULL, false);
                                except->init();
                                blocks.push(except);
                            }
                        } else {
                            fprintf(stderr, "Something TERRIBLE happened!!\n");
                        }
                        prev = nil;
                    } else {
                        prev = nil;
                    }

                } while (prev != nil);

                if (!blocks.empty()) {
                    curblock = blocks.top();
                    if (curblock->blktype() == ASTBlock::BLK_EXCEPT)
                        curblock->setEnd(pos+offs);
                }
            }
            break;
        case Pyc::LIST_APPEND:
        case Pyc::LIST_APPEND_A:
            {
                collapse_empty_comprehension_condition_blocks();
                PycRef<ASTNode> value = stack.top();
                stack.pop();

                PycRef<ASTNode> list = stack.top();


                if (curblock->blktype() == ASTBlock::BLK_FOR
                        && curblock.cast<ASTIterBlock>()->isComprehension()) {
                    stack.pop();
                    stack.push(new ASTComprehension(value));
                } else {
                    stack.push(new ASTSubscr(list, value)); /* Total hack */
                }
            }
            break;
        case Pyc::SET_ADD_A:
            {
                collapse_empty_comprehension_condition_blocks();
                PycRef<ASTNode> value = stack.top();
                stack.pop();

                PycRef<ASTNode> set = stack.top();

                if (curblock->blktype() == ASTBlock::BLK_FOR
                        && curblock.cast<ASTIterBlock>()->isComprehension()) {
                    stack.pop();
                    ASTSet::value_t values;
                    values.push_back(value);
                    stack.push(new ASTComprehension(new ASTSet(values)));
                } else {
                    stack.push(new ASTSubscr(set, value)); /* Total hack */
                }
            }
            break;
        case Pyc::MAP_ADD_A:
            {
                collapse_empty_comprehension_condition_blocks();
                /* Before 3.8 MAP_ADD takes the key on TOS and the value below
                   it; 3.8 swapped them when dict comprehensions started
                   evaluating the key first. */
                PycRef<ASTNode> key, value;
                if (mod->verCompare(3, 8) >= 0) {
                    value = stack.top();
                    stack.pop();
                    key = stack.top();
                    stack.pop();
                } else {
                    key = stack.top();
                    stack.pop();
                    value = stack.top();
                    stack.pop();
                }

                PycRef<ASTNode> map = stack.top();

                if (curblock->blktype() == ASTBlock::BLK_FOR
                        && curblock.cast<ASTIterBlock>()->isComprehension()) {
                    stack.pop();
                    PycRef<ASTMap> dict = new ASTMap();
                    dict->add(key, value);
                    stack.push(new ASTComprehension(dict.cast<ASTNode>()));
                } else {
                    stack.push(new ASTSubscr(map, key)); /* Total hack */
                }
            }
            break;
        case Pyc::SET_UPDATE_A:
            {
                PycRef<ASTNode> rhs = stack.top();
                stack.pop();
                PycRef<ASTSet> lhs = stack.top().cast<ASTSet>();
                stack.pop();

                if (rhs.type() != ASTNode::NODE_OBJECT) {
                    fprintf(stderr, "Unsupported argument found for SET_UPDATE\n");
                    break;
                }

                // I've only ever seen this be a TYPE_FROZENSET, but let's be careful...
                PycRef<PycObject> obj = rhs.cast<ASTObject>()->object();
                if (obj->type() != PycObject::TYPE_FROZENSET) {
                    fprintf(stderr, "Unsupported argument type found for SET_UPDATE\n");
                    break;
                }

                ASTSet::value_t result = lhs->values();
                for (const auto& it : obj.cast<PycSet>()->values()) {
                    result.push_back(new ASTObject(it));
                }

                stack.push(new ASTSet(result));
            }
            break;
        case Pyc::LIST_EXTEND_A:
            {
                PycRef<ASTNode> rhs = stack.top();
                stack.pop();
                PycRef<ASTList> lhs = stack.top().cast<ASTList>();
                stack.pop();

                if (rhs.type() != ASTNode::NODE_OBJECT) {
                    fprintf(stderr, "Unsupported argument found for LIST_EXTEND\n");
                    break;
                }

                // I've only ever seen this be a SMALL_TUPLE, but let's be careful...
                PycRef<PycObject> obj = rhs.cast<ASTObject>()->object();
                if (obj->type() != PycObject::TYPE_TUPLE && obj->type() != PycObject::TYPE_SMALL_TUPLE) {
                    fprintf(stderr, "Unsupported argument type found for LIST_EXTEND\n");
                    break;
                }

                ASTList::value_t result = lhs->values();
                for (const auto& it : obj.cast<PycTuple>()->values()) {
                    result.push_back(new ASTObject(it));
                }

                stack.push(new ASTList(result));
            }
            break;
        case Pyc::LOAD_ATTR_A:
            {
                PycRef<ASTNode> name = stack.top();
                /* LOAD_CONST None pushes a null node; `None.__new__` is real
                   source (enum.py), not a lost object. */
                if (name == nullptr && prev_opcode == Pyc::LOAD_CONST_A) {
                    stack.pop();
                    name = new ASTObject(Pyc_None);
                    stack.push(name);
                }
                if (name.type() != ASTNode::NODE_IMPORT) {
                    stack.pop();

                    if (mod->verCompare(3, 12) >= 0) {
                        if (operand & 1) {
                            /* Changed in version 3.12:
                            If the low bit of name is set, then a NULL or self is pushed to the stack
                            before the attribute or unbound method respectively. */
                            stack.push(nullptr);
                        }
                        operand >>= 1;
                    }

                    stack.push(new ASTBinary(name, new ASTName(code->getName(operand)), ASTBinary::BIN_ATTR));
                }
            }
            break;
        case Pyc::LOAD_BUILD_CLASS:
            stack.push(new ASTLoadBuildClass(new PycObject()));
            break;
        case Pyc::LOAD_CLOSURE_A:
            stack.push(new ASTName(code->getCellVar(mod, operand)));
            break;
        case Pyc::LOAD_CONST_A:
            {
                PycRef<ASTObject> t_ob = new ASTObject(code->getConst(operand));

                if ((t_ob->object().type() == PycObject::TYPE_TUPLE ||
                        t_ob->object().type() == PycObject::TYPE_SMALL_TUPLE) &&
                        !t_ob->object().cast<PycTuple>()->values().size()) {
                    ASTTuple::value_t values;
                    stack.push(new ASTTuple(values));
                } else if (t_ob->object().type() == PycObject::TYPE_NONE) {
                    stack.push(NULL);
                } else {
                    /* A tuple folded from a display written one element per
                       line: the elements' line entries all end up here. */
                    if ((t_ob->object().type() == PycObject::TYPE_TUPLE
                            || t_ob->object().type() == PycObject::TYPE_SMALL_TUPLE)
                            && mod->verCompare(3, 6) >= 0 && mod->verCompare(3, 10) < 0) {
                        std::vector<int> lines = code->linesAt(curpos, mod);
                        if (lines.size() >= 2
                                && const_tuple_leaves(t_ob->object()) == (int)lines.size()) {
                            t_ob->setLine(lines.front());
                            t_ob->setLeafLines(std::move(lines));
                        }
                    }
                    stack.push(t_ob.cast<ASTNode>());
                }
            }
            break;
        case Pyc::LOAD_DEREF_A:
        case Pyc::LOAD_CLASSDEREF_A:
            stack.push(new ASTName(code->getCellVar(mod, operand)));
            break;
        case Pyc::LOAD_FAST_A:
            if (mod->verCompare(1, 3) < 0)
                stack.push(new ASTName(code->getName(operand)));
            else
                stack.push(new ASTName(code->getLocal(operand)));
            break;
        case Pyc::LOAD_FAST_LOAD_FAST_A:
            stack.push(new ASTName(code->getLocal(operand >> 4)));
            stack.push(new ASTName(code->getLocal(operand & 0xF)));
            break;
        case Pyc::LOAD_GLOBAL_A:
            if (mod->verCompare(3, 11) >= 0) {
                // Loads the global named co_names[namei>>1] onto the stack.
                if (operand & 1) {
                    /* Changed in version 3.11: 
                    If the low bit of "NAMEI" (operand) is set, 
                    then a NULL is pushed to the stack before the global variable. */
                    stack.push(nullptr);
                }
                operand >>= 1;
            }
            stack.push(new ASTName(code->getName(operand)));
            break;
        case Pyc::LOAD_LOCALS:
            stack.push(new ASTNode(ASTNode::NODE_LOCALS));
            break;
        case Pyc::STORE_LOCALS:
            stack.pop();
            break;
        case Pyc::LOAD_METHOD_A:
            {
                // Behave like LOAD_ATTR
                PycRef<ASTNode> name = stack.top();
                stack.pop();
                stack.push(new ASTBinary(name, new ASTName(code->getName(operand)), ASTBinary::BIN_ATTR));
            }
            break;
        case Pyc::LOAD_NAME_A:
            stack.push(new ASTName(code->getName(operand)));
            break;
        case Pyc::MAKE_CLOSURE_A:
        case Pyc::MAKE_FUNCTION_A:
            {
                PycRef<ASTNode> fun_code = stack.top();
                stack.pop();

                /* Test for the qualified name of the function (at TOS) */
                int tos_type = fun_code.cast<ASTObject>()->object().type();
                if (tos_type != PycObject::TYPE_CODE &&
                    tos_type != PycObject::TYPE_CODE2) {
                    fun_code = stack.top();
                    stack.pop();
                }

                ASTFunction::defarg_t defArgs, kwDefArgs;
                ASTFunction::annot_t annotations;
                if (mod->verCompare(3, 6) >= 0) {
                    if (operand & 0x08) {
                        // Closure tuple.
                        stack.pop();
                    }
                    if (operand & 0x04) {
                        /* Annotations dict {param: expr, 'return': expr}, built
                           by BUILD_CONST_KEY_MAP (values kept in reverse
                           stack order) or a plain BUILD_MAP.  Dropping it
                           loses `-> T` / `x: T` from the def line. */
                        PycRef<ASTNode> ann = stack.top();
                        stack.pop();
                        if (ann.type() == ASTNode::NODE_CONST_MAP) {
                            PycRef<ASTConstMap> cm = ann.cast<ASTConstMap>();
                            PycRef<ASTNode> keys = cm->keys();
                            const auto& vals = cm->values();
                            if (keys.type() == ASTNode::NODE_OBJECT) {
                                PycRef<PycObject> kobj = keys.cast<ASTObject>()->object();
                                if (kobj.type() == PycObject::TYPE_TUPLE
                                        || kobj.type() == PycObject::TYPE_SMALL_TUPLE) {
                                    const auto& kv = kobj.cast<PycTuple>()->values();
                                    size_t nk = kv.size();
                                    if (nk == vals.size()) {
                                        for (size_t i = 0; i < nk; ++i)
                                            annotations[kv[i].cast<PycString>()->strValue()]
                                                = vals[nk - 1 - i];
                                    }
                                }
                            }
                        } else if (ann.type() == ASTNode::NODE_MAP) {
                            for (const auto& entry : ann.cast<ASTMap>()->values()) {
                                if (entry.first != nullptr && entry.first.type() == ASTNode::NODE_OBJECT) {
                                    PycRef<PycObject> k = entry.first.cast<ASTObject>()->object();
                                    if (k.type() == PycObject::TYPE_STRING
                                            || k.type() == PycObject::TYPE_UNICODE
                                            || k.type() == PycObject::TYPE_INTERNED
                                            || k.type() == PycObject::TYPE_ASCII
                                            || k.type() == PycObject::TYPE_ASCII_INTERNED
                                            || k.type() == PycObject::TYPE_SHORT_ASCII
                                            || k.type() == PycObject::TYPE_SHORT_ASCII_INTERNED)
                                        annotations[k.cast<PycString>()->strValue()] = entry.second;
                                }
                            }
                        }
                    }
                    if (operand & 0x02) {
                        PycRef<ASTNode> kwdefaults = stack.top();
                        stack.pop();
                        if (kwdefaults.type() == ASTNode::NODE_MAP) {
                            for (const auto& entry : kwdefaults.cast<ASTMap>()->values()) {
                                if (entry.first != nullptr)
                                    kwDefArgs.push_back(entry.second);
                            }
                        } else if (kwdefaults.type() == ASTNode::NODE_CONST_MAP) {
                            /* ASTConstMap keeps the values in stack (reverse)
                               order; the keyword tuple is in source order. */
                            const auto& kwvalues = kwdefaults.cast<ASTConstMap>()->values();
                            for (auto it = kwvalues.rbegin(); it != kwvalues.rend(); ++it)
                                kwDefArgs.push_back(*it);
                        }
                    }
                    if (operand & 0x01) {
                        PycRef<ASTNode> defaults = stack.top();
                        stack.pop();
                        if (defaults.type() == ASTNode::NODE_TUPLE) {
                            for (const auto& value : defaults.cast<ASTTuple>()->values())
                                defArgs.push_back(value);
                        } else if (defaults.type() == ASTNode::NODE_OBJECT
                                && (defaults.cast<ASTObject>()->object().type() == PycObject::TYPE_TUPLE
                                    || defaults.cast<ASTObject>()->object().type() == PycObject::TYPE_SMALL_TUPLE)) {
                            for (const auto& value : defaults.cast<ASTObject>()->object().cast<PycTuple>()->values())
                                defArgs.push_back(new ASTObject(value));
                        } else {
                            defArgs.push_back(defaults);
                        }
                    } else {
                        sync_unpack();
                    }
                } else {
                    const int defCount = operand & 0xFF;
                    const int kwDefCount = (operand >> 8) & 0xFF;
                    for (int i = 0; i < defCount; ++i) {
                        defArgs.push_front(stack.top());
                        stack.pop();
                    }
                    for (int i = 0; i < kwDefCount; ++i) {
                        kwDefArgs.push_front(stack.top());
                        stack.pop();
                    }
                }
                PycRef<ASTFunction> fn = new ASTFunction(fun_code, defArgs, kwDefArgs);
                if (!annotations.empty())
                    fn->setAnnotations(std::move(annotations));
                stack.push(fn.cast<ASTNode>());
            }
            break;
        case Pyc::NOP:
            break;
        case Pyc::POP_BLOCK:
            {
                PycRef<ASTBlock> popblock_start = curblock;
                while (curblock->blktype() == ASTBlock::BLK_IF
                        || curblock->blktype() == ASTBlock::BLK_ELIF
                        || curblock->blktype() == ASTBlock::BLK_ELSE) {
                    if (curblock->end() == 0 || curblock->end() > pos || blocks.size() <= 1)
                        break;

                    if (!stack_hist.empty()) {
                        stack = stack_hist.top();
                        stack_hist.pop();
                    }

                    PycRef<ASTBlock> prev = curblock;
                    blocks.pop();
                    curblock = blocks.top();
                    curblock->append(prev.cast<ASTNode>());
                }

                if (curblock->blktype() == ASTBlock::BLK_CONTAINER
                        && curblock != popblock_start
                        && popblock_start->blktype() == ASTBlock::BLK_ELSE
                        && curblock.cast<ASTContainerBlock>()->hasFinally()) {
                    stack_hist.push(stack);

                    PycRef<ASTBlock> final = new ASTBlock(ASTBlock::BLK_FINALLY, 0, true);
                    blocks.push(final);
                    curblock = blocks.top();
                    break;
                }

                if ((curblock->blktype() == ASTBlock::BLK_CONTAINER ||
                        curblock->blktype() == ASTBlock::BLK_FINALLY)
                        && curblock == popblock_start) {
                    /* These should only be popped by an END_FINALLY */
                    break;
                }

                if (curblock->blktype() == ASTBlock::BLK_WITH
                        && curblock == popblock_start) {
                    // This should only be popped by a WITH_CLEANUP
                    break;
                }

                if (curblock->blktype() != ASTBlock::BLK_TRY
                        && curblock->blktype() != ASTBlock::BLK_EXCEPT
                        && curblock->blktype() != ASTBlock::BLK_FINALLY
                        && curblock->nodes().size()
                        && curblock->nodes().back().type() == ASTNode::NODE_KEYWORD
                        /* A trailing `continue`/`pass` here is the synthesized
                           loop-back and can go, but a trailing `break` is real
                           code - dropping it changes what the loop does. */
                        && curblock->nodes().back().cast<ASTKeyword>()->key()
                               != ASTKeyword::KW_BREAK
                        /* (3.6: a `continue` whose jump starts a line was
                           written in the source - keep it) */
                        && !(mod->verCompare(3, 6) == 0
                             && curblock->nodes().back().cast<ASTKeyword>()->key()
                                    == ASTKeyword::KW_CONTINUE
                             && curblock->nodes().back()->pos() > 0
                             && code->startsLine(curblock->nodes().back()->pos(), mod))) {
                    curblock->removeLast();
                }

                if (curblock->blktype() == ASTBlock::BLK_IF
                        || curblock->blktype() == ASTBlock::BLK_ELIF
                        || curblock->blktype() == ASTBlock::BLK_ELSE
                        || curblock->blktype() == ASTBlock::BLK_TRY
                        || curblock->blktype() == ASTBlock::BLK_EXCEPT
                        || curblock->blktype() == ASTBlock::BLK_FINALLY) {
                    if (!stack_hist.empty()) {
                        stack = stack_hist.top();
                        stack_hist.pop();
                    } else {
                        fprintf(stderr, "Warning: Stack history is empty, something wrong might have happened\n");
                    }
                }
                PycRef<ASTBlock> tmp = curblock;
                blocks.pop();

                if (!blocks.empty())
                    curblock = blocks.top();

                if (!(tmp->blktype() == ASTBlock::BLK_ELSE
                        && tmp->nodes().size() == 0)) {
                    curblock->append(tmp.cast<ASTNode>());
                }

                /* (end == pos: the else range is empty, there's no else
                   clause - an empty one left here gets popped by the next
                   POP_BLOCK in place of the block that POP_BLOCK belongs to,
                   e.g. a `with` around the loop) */
                if (tmp->blktype() == ASTBlock::BLK_FOR && tmp->end() > pos
                        && !(mod->majorVer() == 3 && loop_end_threaded(pos, tmp->end()))) {
                    stack_hist.push(stack);

                    /* A loop's else clause has no leading POP_TOP to "init" it
                       (that is Python 2's conditional-jump leftover); left
                       uninited, its first expression statement is swallowed
                       as that POP_TOP - `for ...: else: g()` lost the g(). */
                    PycRef<ASTBlock> blkelse = new ASTBlock(ASTBlock::BLK_ELSE, tmp->end(),
                                                            mod->majorVer() >= 3);
                    blocks.push(blkelse);
                    curblock = blocks.top();
                }

                /* while <cond>: ... else: ... - the condition's false branch
                   lands on POP_BLOCK and the else clause runs up to
                   SETUP_LOOP's end. */
                if (tmp->blktype() == ASTBlock::BLK_WHILE) {
                    auto wle = while_loop_end.find((ASTBlock*)tmp);
                    if (wle != while_loop_end.end() && wle->second > pos
                            && !loop_end_threaded(pos, wle->second)) {
                        stack_hist.push(stack);

                        PycRef<ASTBlock> blkelse = new ASTBlock(ASTBlock::BLK_ELSE, wle->second, true);
                        blocks.push(blkelse);
                        curblock = blocks.top();
                    }
                }

                if (curblock->blktype() == ASTBlock::BLK_TRY
                        && tmp->blktype() != ASTBlock::BLK_FOR
                        && tmp->blktype() != ASTBlock::BLK_ASYNCFOR
                        && tmp->blktype() != ASTBlock::BLK_WHILE) {
                    stack = stack_hist.top();
                    stack_hist.pop();

                    tmp = curblock;
                    blocks.pop();
                    curblock = blocks.top();

                    if (!(tmp->blktype() == ASTBlock::BLK_ELSE
                            && tmp->nodes().size() == 0)) {
                        curblock->append(tmp.cast<ASTNode>());
                    }
                }

                if (curblock->blktype() == ASTBlock::BLK_CONTAINER) {
                    PycRef<ASTContainerBlock> cont = curblock.cast<ASTContainerBlock>();

                    if (tmp->blktype() == ASTBlock::BLK_ELSE && !cont->hasFinally()) {

                        /* Pop the container */
                        blocks.pop();
                        curblock = blocks.top();
                        curblock->append(cont.cast<ASTNode>());

                    } else if ((tmp->blktype() == ASTBlock::BLK_ELSE && cont->hasFinally())
                            || (tmp->blktype() == ASTBlock::BLK_TRY && !cont->hasExcept())) {

                        /* Add the finally block */
                        stack_hist.push(stack);

                        PycRef<ASTBlock> final = new ASTBlock(ASTBlock::BLK_FINALLY, 0, true);
                        blocks.push(final);
                        curblock = blocks.top();
                    }
                }

                if ((curblock->blktype() == ASTBlock::BLK_FOR || curblock->blktype() == ASTBlock::BLK_ASYNCFOR)
                        && curblock->end() == pos) {
                    blocks.pop();
                    blocks.top()->append(curblock.cast<ASTNode>());
                    curblock = blocks.top();
                }
            }
            break;
        case Pyc::POP_EXCEPT:
            /* Do nothing. */
            break;
        case Pyc::END_FOR:
            {
                stack.pop();

                if ((opcode == Pyc::END_FOR) && (mod->majorVer() == 3) && (mod->minorVer() == 12)) {
                    // one additional pop for python 3.12
                    stack.pop();
                }

                // end for loop here
                /* TODO : Ensure that FOR loop ends here. 
                   Due to CACHE instructions at play, the end indicated in
                   the for loop by pycdas is not correct, it is off by
                   some small amount. */
                if (curblock->blktype() == ASTBlock::BLK_FOR) {
                    PycRef<ASTBlock> prev = blocks.top();
                    blocks.pop();

                    curblock = blocks.top();
                    curblock->append(prev.cast<ASTNode>());
                }
                else {
                    fprintf(stderr, "Wrong block type %i for END_FOR\n", curblock->blktype());
                }
            }
            break;
        case Pyc::POP_TOP:
            {
                PycRef<ASTNode> value = stack.top();
                stack.pop();

                if (curblock->blktype() == ASTBlock::BLK_FOR
                        && curblock.cast<ASTIterBlock>()->isComprehension()
                        && value.type() == ASTNode::NODE_COMPREHENSION) {
                    stack.push(value);
                    break;
                }

                if (!curblock->inited()) {
                    if (curblock->blktype() == ASTBlock::BLK_WITH) {
                        curblock.cast<ASTWithBlock>()->setExpr(value);
                        break;
                    } else if (curblock->size() == 0) {
                        curblock->init();
                        break;
                    }
                    curblock->init();
                }

                if (value == nullptr || value->processed()) {
                    break;
                }

                curblock->append(value);

                if (curblock->blktype() == ASTBlock::BLK_FOR
                        && curblock.cast<ASTIterBlock>()->isComprehension()) {
                    /* This relies on some really uncertain logic...
                     * If it's a comprehension, the only POP_TOP should be
                     * a call to append the iter to the list.
                     */
                    if (value.type() == ASTNode::NODE_CALL) {
                        auto& pparams = value.cast<ASTCall>()->pparams();
                        if (!pparams.empty()) {
                            PycRef<ASTNode> res = pparams.front();
                            stack.push(new ASTComprehension(res));
                        }
                    }
                }
            }
            break;
        case Pyc::PRINT_ITEM:
            {
                PycRef<ASTPrint> printNode;
                if (curblock->size() > 0 && curblock->nodes().back().type() == ASTNode::NODE_PRINT)
                    printNode = curblock->nodes().back().try_cast<ASTPrint>();
                if (printNode && printNode->stream() == nullptr && !printNode->eol())
                    printNode->add(stack.top());
                else
                    curblock->append(new ASTPrint(stack.top()));
                stack.pop();
            }
            break;
        case Pyc::PRINT_ITEM_TO:
            {
                PycRef<ASTNode> stream = stack.top();
                stack.pop();

                PycRef<ASTPrint> printNode;
                if (curblock->size() > 0 && curblock->nodes().back().type() == ASTNode::NODE_PRINT)
                    printNode = curblock->nodes().back().try_cast<ASTPrint>();
                if (printNode && printNode->stream() == stream && !printNode->eol())
                    printNode->add(stack.top());
                else
                    curblock->append(new ASTPrint(stack.top(), stream));
                stack.pop();
                if (stream)
                    stream->setProcessed();
            }
            break;
        case Pyc::PRINT_NEWLINE:
            {
                PycRef<ASTPrint> printNode;
                if (curblock->size() > 0 && curblock->nodes().back().type() == ASTNode::NODE_PRINT)
                    printNode = curblock->nodes().back().try_cast<ASTPrint>();
                if (printNode && printNode->stream() == nullptr && !printNode->eol())
                    printNode->setEol(true);
                else
                    curblock->append(new ASTPrint(nullptr));
                stack.pop();
            }
            break;
        case Pyc::PRINT_NEWLINE_TO:
            {
                PycRef<ASTNode> stream = stack.top();
                stack.pop();

                PycRef<ASTPrint> printNode;
                if (curblock->size() > 0 && curblock->nodes().back().type() == ASTNode::NODE_PRINT)
                    printNode = curblock->nodes().back().try_cast<ASTPrint>();
                if (printNode && printNode->stream() == stream && !printNode->eol())
                    printNode->setEol(true);
                else
                    curblock->append(new ASTPrint(nullptr, stream));
                stack.pop();
                if (stream)
                    stream->setProcessed();
            }
            break;
        case Pyc::RAISE_VARARGS_A:
            {
                ASTRaise::param_t paramList;
                for (int i = 0; i < operand; i++) {
                    paramList.push_front(stack.top());
                    stack.pop();
                }
                curblock->append(new ASTRaise(paramList));

                /* Peephole drops dead code after a return but not after a
                   raise: `if c: raise E / return None` keeps the return
                   inside the if.  Closing the if here puts it at the outer
                   level, where it hides everything after it.  If the next
                   instruction isn't a jump and nothing jumps to it, it is
                   still this block's - leave the closing to the block end. */
                const bool dead_tail = mod->majorVer() == 3
                        && mod->minorVer() >= 6 && mod->minorVer() <= 9
                        && curblock->end() > pos
                        && !any_jump_target.count(pos)
                        && op_at(pos) != Pyc::JUMP_FORWARD_A
                        && op_at(pos) != Pyc::JUMP_ABSOLUTE_A
                        && op_at(pos) >= 0;
                if ((curblock->blktype() == ASTBlock::BLK_IF
                        || curblock->blktype() == ASTBlock::BLK_ELSE)
                        && !dead_tail
                        && stack_hist.size()
                        && blocks.size() > 1
                        && (mod->verCompare(2, 6) >= 0)) {
                    stack = stack_hist.top();
                    stack_hist.pop();

                    PycRef<ASTBlock> prev = curblock;
                    blocks.pop();
                    curblock = blocks.top();
                    curblock->append(prev.cast<ASTNode>());
                }
            }
            break;
        case Pyc::RETURN_VALUE:
        case Pyc::INSTRUMENTED_RETURN_VALUE_A:
            {
                PycRef<ASTNode> value = stack.top();
                stack.pop();
                bool is_genexpr_sentinel = value == nullptr;
                if (!is_genexpr_sentinel && value.type() == ASTNode::NODE_OBJECT
                        && value.cast<ASTObject>()->object().type() == PycObject::TYPE_NONE) {
                    is_genexpr_sentinel = true;
                }
                if (code->name() != nullptr
                        && strcmp(code->name()->value(), "<genexpr>") == 0
                        && is_genexpr_sentinel
                        && !stack.empty()
                        && stack.top().type() == ASTNode::NODE_COMPREHENSION) {
                    value = stack.top();
                    stack.pop();
                }
                /* The code object's last two instructions being a
                   `LOAD_CONST None; RETURN_VALUE` without a line of its own
                   is the return compile.c appends to every body.  At the top
                   level BuildFromCode's caller strips it; when the last
                   statement is a block that runs to the very end (an except
                   handler, say) it lands inside that block instead. */
                if (mod->verCompare(3, 6) == 0 && value == nullptr
                        && source.atEof() && prev_opcode == Pyc::LOAD_CONST_A
                        && curblock->blktype() != ASTBlock::BLK_MAIN
                        && curpos >= 2) {
                    const unsigned char* bc = (const unsigned char*)code->code()->value();
                    int p = curpos - 2;
                    if (p >= 2 && bc[p - 2] == 144 /* EXTENDED_ARG */)
                        p -= 2;
                    if (!code->startsLine(p, mod) && !any_jump_target.count(p))
                        break;
                }
                curblock->append(new ASTReturn(value));

                if ((curblock->blktype() == ASTBlock::BLK_IF
                        || curblock->blktype() == ASTBlock::BLK_ELSE)
                        && stack_hist.size()
                        && blocks.size() > 1
                        && (mod->verCompare(2, 6) >= 0)) {
                    stack = stack_hist.top();
                    stack_hist.pop();

                    PycRef<ASTBlock> prev = curblock;
                    blocks.pop();
                    curblock = blocks.top();
                    curblock->append(prev.cast<ASTNode>());
                }
            }
            break;
        case Pyc::RETURN_CONST_A:
        case Pyc::INSTRUMENTED_RETURN_CONST_A:
            {
                PycRef<ASTObject> value = new ASTObject(code->getConst(operand));
                curblock->append(new ASTReturn(value.cast<ASTNode>()));
            }
            break;
        case Pyc::ROT_TWO:
            {
                if (rot_tuple_skip_rot_two) {
                    /* second half of ROT_THREE ROT_TWO, already handled */
                    rot_tuple_skip_rot_two = false;
                    break;
                }
                if (peek_opcode() != Pyc::POP_TOP && start_rot_tuple_assign(2))
                    break;
                PycRef<ASTNode> one = stack.top();
                stack.pop();
                if (stack.top().type() == ASTNode::NODE_CHAINSTORE) {
                    stack.pop();
                }
                PycRef<ASTNode> two = stack.top();
                stack.pop();

                stack.push(one);
                stack.push(two);
            }
            break;
        case Pyc::ROT_THREE:
            {
                if (peek_opcode() == Pyc::ROT_TWO && start_rot_tuple_assign(3)) {
                    rot_tuple_skip_rot_two = true;
                    break;
                }
                PycRef<ASTNode> one = stack.top();
                stack.pop();
                PycRef<ASTNode> two = stack.top();
                stack.pop();
                if (stack.top().type() == ASTNode::NODE_CHAINSTORE) {
                    stack.pop();
                }
                PycRef<ASTNode> three = stack.top();
                stack.pop();
                stack.push(one);
                stack.push(three);
                stack.push(two);
            }
            break;
        case Pyc::ROT_FOUR:
            {
                PycRef<ASTNode> one = stack.top();
                stack.pop();
                PycRef<ASTNode> two = stack.top();
                stack.pop();
                PycRef<ASTNode> three = stack.top();
                stack.pop();
                if (stack.top().type() == ASTNode::NODE_CHAINSTORE) {
                    stack.pop();
                }
                PycRef<ASTNode> four = stack.top();
                stack.pop();
                stack.push(one);
                stack.push(four);
                stack.push(three);
                stack.push(two);
            }
            break;
        case Pyc::SET_LINENO_A:
            // Ignore
            break;
        case Pyc::SETUP_WITH_A:
        case Pyc::WITH_EXCEPT_START:
            {
                PycRef<ASTBlock> withblock = new ASTWithBlock(pos+operand);
                blocks.push(withblock);
                curblock = blocks.top();
            }
            break;
        case Pyc::WITH_CLEANUP:
        case Pyc::WITH_CLEANUP_START:
            {
                // Stack top should be a None. Ignore it.
                PycRef<ASTNode> none = stack.top();
                stack.pop();

                if (none != NULL) {
                    fprintf(stderr, "Something TERRIBLE happened!\n");
                    break;
                }

                if (curblock->blktype() == ASTBlock::BLK_WITH
                        && curblock->end() == curpos) {
                    PycRef<ASTBlock> with = curblock;
                    blocks.pop();
                    curblock = blocks.top();
                    curblock->append(with.cast<ASTNode>());
                }
                else {
                    fprintf(stderr, "Something TERRIBLE happened! No matching with block found for WITH_CLEANUP at %d\n", curpos);
                }
            }
            break;
        case Pyc::WITH_CLEANUP_FINISH:
            /* Ignore this */
            break;
        case Pyc::SETUP_EXCEPT_A:
            {
                if (curblock->blktype() == ASTBlock::BLK_CONTAINER) {
                    curblock.cast<ASTContainerBlock>()->setExcept(pos+operand);
                } else {
                    PycRef<ASTBlock> next = new ASTContainerBlock(0, pos+operand);
                    blocks.push(next.cast<ASTBlock>());
                }

                /* Store the current stack for the except/finally statement(s) */
                stack_hist.push(stack);
                PycRef<ASTBlock> tryblock = new ASTBlock(ASTBlock::BLK_TRY, pos+operand, true);
                blocks.push(tryblock.cast<ASTBlock>());
                curblock = blocks.top();

                need_try = false;
            }
            break;
        case Pyc::SETUP_FINALLY_A:
            {
                PycRef<ASTBlock> next = new ASTContainerBlock(pos+operand);
                blocks.push(next.cast<ASTBlock>());
                curblock = blocks.top();

                need_try = true;
            }
            break;
        case Pyc::SETUP_LOOP_A:
            {
                PycRef<ASTBlock> next = new ASTCondBlock(ASTBlock::BLK_WHILE, pos+operand, NULL, false);
                blocks.push(next.cast<ASTBlock>());
                curblock = blocks.top();
            }
            break;
        case Pyc::SLICE_0:
            {
                PycRef<ASTNode> name = stack.top();
                stack.pop();

                PycRef<ASTNode> slice = new ASTSlice(ASTSlice::SLICE0);
                stack.push(new ASTSubscr(name, slice));
            }
            break;
        case Pyc::SLICE_1:
            {
                PycRef<ASTNode> lower = stack.top();
                stack.pop();
                PycRef<ASTNode> name = stack.top();
                stack.pop();

                PycRef<ASTNode> slice = new ASTSlice(ASTSlice::SLICE1, lower);
                stack.push(new ASTSubscr(name, slice));
            }
            break;
        case Pyc::SLICE_2:
            {
                PycRef<ASTNode> upper = stack.top();
                stack.pop();
                PycRef<ASTNode> name = stack.top();
                stack.pop();

                PycRef<ASTNode> slice = new ASTSlice(ASTSlice::SLICE2, NULL, upper);
                stack.push(new ASTSubscr(name, slice));
            }
            break;
        case Pyc::SLICE_3:
            {
                PycRef<ASTNode> upper = stack.top();
                stack.pop();
                PycRef<ASTNode> lower = stack.top();
                stack.pop();
                PycRef<ASTNode> name = stack.top();
                stack.pop();

                PycRef<ASTNode> slice = new ASTSlice(ASTSlice::SLICE3, lower, upper);
                stack.push(new ASTSubscr(name, slice));
            }
            break;
        case Pyc::STORE_ATTR_A:
            {
                if (unpack) {
                    PycRef<ASTNode> name = stack.top();
                    stack.pop();
                    PycRef<ASTNode> attr = new ASTBinary(name, new ASTName(code->getName(operand)), ASTBinary::BIN_ATTR);
                    if (unpack_after >= 0 && unpack == unpack_after + 1)
                        attr = new ASTStarred(attr);

                    PycRef<ASTNode> tup = stack.top();
                    if (tup.type() == ASTNode::NODE_TUPLE)
                        tup.cast<ASTTuple>()->add(attr);
                    else
                        fputs("Something TERRIBLE happened!\n", stderr);

                    if (--unpack_frames.back().remaining <= 0) {
                        stack.pop();
                        unpack_frames.pop_back();
                        sync_unpack();
                        if (unpack_frames.empty()) {
                            PycRef<ASTNode> seq = stack.top();
                            stack.pop();
                            if (seq.type() == ASTNode::NODE_CHAINSTORE) {
                                append_to_chain_store(seq, tup, stack, curblock);
                            } else {
                            curblock->append(new ASTStore(seq, tup));
                        }
                    } else {
                        sync_unpack();
                        }
                    } else {
                        sync_unpack();
                    }
                } else {
                    PycRef<ASTNode> name = stack.top();
                    stack.pop();
                    PycRef<ASTNode> value = stack.top();
                    stack.pop();
                    PycRef<ASTNode> attr = new ASTBinary(name, new ASTName(code->getName(operand)), ASTBinary::BIN_ATTR);
                    if (value.type() == ASTNode::NODE_CHAINSTORE) {
                        append_to_chain_store(value, attr, stack, curblock);
                    } else {
                        curblock->append(new ASTStore(value, attr));
                    }
                }
            }
            break;
        case Pyc::STORE_DEREF_A:
            {
                if (unpack) {
                    PycRef<ASTNode> name = new ASTName(code->getCellVar(mod, operand));
                    PycRef<ASTNode> target = name;
                    if (unpack_after >= 0 && unpack == unpack_after + 1)
                        target = new ASTStarred(name);

                    PycRef<ASTNode> tup = stack.top();
                    if (tup.type() == ASTNode::NODE_TUPLE)
                        tup.cast<ASTTuple>()->add(target);
                    else
                        fputs("Something TERRIBLE happened!\n", stderr);

                    if (--unpack_frames.back().remaining <= 0) {
                        stack.pop();
                        unpack_frames.pop_back();
                        sync_unpack();
                        if (unpack_frames.empty()) {
                            PycRef<ASTNode> seq = stack.top();
                            stack.pop();

                            if (curblock->blktype() == ASTBlock::BLK_FOR
                                    && !curblock->inited()) {
                                PycRef<ASTTuple> tuple = tup.try_cast<ASTTuple>();
                                if (tuple != NULL)
                                    tuple->setRequireParens(false);
                                curblock.cast<ASTIterBlock>()->setIndex(tup);
                            } else if (seq.type() == ASTNode::NODE_CHAINSTORE) {
                                append_to_chain_store(seq, tup, stack, curblock);
                            } else {
                            curblock->append(new ASTStore(seq, tup));
                        }
                    } else {
                        sync_unpack();
                    }
                    }
                } else {
                    PycRef<ASTNode> value = stack.top();
                    stack.pop();
                    PycRef<ASTNode> name = new ASTName(code->getCellVar(mod, operand));

                    if (curblock->blktype() == ASTBlock::BLK_FOR
                            && !curblock->inited()) {
                        curblock.cast<ASTIterBlock>()->setIndex(name);
                    } else if (!stack.empty() && stack.top().type() == ASTNode::NODE_IMPORT) {
                        PycRef<ASTImport> import = stack.top().cast<ASTImport>();
                        import->add_store(new ASTStore(value, name));
                    } else if (value.type() == ASTNode::NODE_CHAINSTORE) {
                        append_to_chain_store(value, name, stack, curblock);
                    } else {
                        curblock->append(new ASTStore(value, name));
                    }
                }
            }
            break;
        case Pyc::STORE_FAST_A:
            {
                if (unpack) {
                    PycRef<ASTNode> name;

                    if (mod->verCompare(1, 3) < 0)
                        name = new ASTName(code->getName(operand));
                    else
                        name = new ASTName(code->getLocal(operand));
                    PycRef<ASTNode> target = name;
                    if (unpack_after >= 0 && unpack == unpack_after + 1)
                        target = new ASTStarred(name);

                    PycRef<ASTNode> tup = stack.top();
                    if (tup.type() == ASTNode::NODE_TUPLE)
                        tup.cast<ASTTuple>()->add(target);
                    else
                        fputs("Something TERRIBLE happened!\n", stderr);

                    if (--unpack_frames.back().remaining <= 0) {
                        stack.pop();
                        unpack_frames.pop_back();
                        sync_unpack();
                        while (!unpack_frames.empty() && unpack_frames.back().remaining <= 0) {
                            tup = stack.top();
                            stack.pop();
                            unpack_frames.pop_back();
                            sync_unpack();
                        }
                        if (unpack_frames.empty()) {
                            PycRef<ASTNode> seq = stack.top();
                            stack.pop();

                            if (curblock->blktype() == ASTBlock::BLK_FOR
                                    && !curblock->inited()) {
                                PycRef<ASTTuple> tuple = tup.try_cast<ASTTuple>();
                                if (tuple != NULL)
                                    tuple->setRequireParens(false);
                                curblock.cast<ASTIterBlock>()->setIndex(tup);
                            } else if (seq.type() == ASTNode::NODE_CHAINSTORE) {
                                append_to_chain_store(seq, tup, stack, curblock);
                            } else {
                                curblock->append(new ASTStore(seq, tup));
                            }
                        }
                    }
                    sync_unpack();
                } else {
                    PycRef<ASTNode> value = stack.top();
                    stack.pop();
                    value = recover_empty_literal_after_restore(prev_opcode, value);
                    PycRef<ASTNode> name;

                    if (mod->verCompare(1, 3) < 0)
                        name = new ASTName(code->getName(operand));
                    else
                        name = new ASTName(code->getLocal(operand));

                    if (name.cast<ASTName>()->name()->value()[0] == '_'
                            && name.cast<ASTName>()->name()->value()[1] == '[') {
                        /* Don't show stores of list comp append objects. */
                        break;
                    }

                    if (curblock->blktype() == ASTBlock::BLK_FOR
                            && !curblock->inited()) {
                        curblock.cast<ASTIterBlock>()->setIndex(name);
                    } else if (curblock->blktype() == ASTBlock::BLK_WITH
                                   && !curblock->inited()) {
                        curblock.cast<ASTWithBlock>()->setExpr(value);
                        curblock.cast<ASTWithBlock>()->setVar(name);
                    } else if (!stack.empty() && stack.top().type() == ASTNode::NODE_IMPORT) {
                        PycRef<ASTImport> import = stack.top().cast<ASTImport>();
                        import->add_store(new ASTStore(value, name));
                    } else if (value.type() == ASTNode::NODE_CHAINSTORE) {
                        append_to_chain_store(value, name, stack, curblock);
                    } else {
                        merge_decorated_function_store(curblock, value, name);
                        curblock->append(new ASTStore(value, name));
                    }
                }
            }
            break;
        case Pyc::STORE_GLOBAL_A:
            {
                PycRef<ASTNode> name = new ASTName(code->getName(operand));

                if (unpack) {
                    PycRef<ASTNode> target = name;
                    if (unpack_after >= 0 && unpack == unpack_after + 1)
                        target = new ASTStarred(name);
                    PycRef<ASTNode> tup = stack.top();
                    if (tup.type() == ASTNode::NODE_TUPLE)
                        tup.cast<ASTTuple>()->add(target);
                    else
                        fputs("Something TERRIBLE happened!\n", stderr);

                    if (--unpack_frames.back().remaining <= 0) {
                        stack.pop();
                        unpack_frames.pop_back();
                        sync_unpack();
                        if (unpack_frames.empty()) {
                            PycRef<ASTNode> seq = stack.top();
                            stack.pop();

                            if (curblock->blktype() == ASTBlock::BLK_FOR
                                    && !curblock->inited()) {
                                PycRef<ASTTuple> tuple = tup.try_cast<ASTTuple>();
                                if (tuple != NULL)
                                    tuple->setRequireParens(false);
                                curblock.cast<ASTIterBlock>()->setIndex(tup);
                            } else if (seq.type() == ASTNode::NODE_CHAINSTORE) {
                                append_to_chain_store(seq, tup, stack, curblock);
                            } else {
                                curblock->append(new ASTStore(seq, tup));
                            }
                        }
                    } else {
                        sync_unpack();
                    }
                } else {
                    PycRef<ASTNode> value = stack.top();
                    stack.pop();
                    if (value.type() == ASTNode::NODE_CHAINSTORE) {
                        append_to_chain_store(value, name, stack, curblock);
                    } else if (!stack.empty() && stack.top() != nullptr
                               && stack.top().type() == ASTNode::NODE_IMPORT) {
                        /* `from m import a, g` after `global g`: the IMPORT_FROM
                           value goes into g with STORE_GLOBAL, same as the
                           STORE_NAME entries - keep it in the import list
                           instead of a stray `g = g` ahead of the import. */
                        stack.top().cast<ASTImport>()->add_store(new ASTStore(value, name));
                    } else {
                        merge_decorated_function_store(curblock, value, name);
                        curblock->append(new ASTStore(value, name));
                    }
                }

                /* Mark the global as used */
                code->markGlobal(name.cast<ASTName>()->name());
            }
            break;
        case Pyc::STORE_NAME_A:
            {
                if (unpack) {
                    PycRef<ASTNode> name = new ASTName(code->getName(operand));
                    PycRef<ASTNode> target = name;
                    if (unpack_after >= 0 && unpack == unpack_after + 1)
                        target = new ASTStarred(name);

                    PycRef<ASTNode> tup = stack.top();
                    if (tup.type() == ASTNode::NODE_TUPLE)
                        tup.cast<ASTTuple>()->add(target);
                    else
                        fputs("Something TERRIBLE happened!\n", stderr);

                    if (--unpack_frames.back().remaining <= 0) {
                        stack.pop();
                        unpack_frames.pop_back();
                        sync_unpack();
                        if (unpack_frames.empty()) {
                            PycRef<ASTNode> seq = stack.top();
                            stack.pop();

                            if (curblock->blktype() == ASTBlock::BLK_FOR
                                    && !curblock->inited()) {
                                PycRef<ASTTuple> tuple = tup.try_cast<ASTTuple>();
                                if (tuple != NULL)
                                    tuple->setRequireParens(false);
                                curblock.cast<ASTIterBlock>()->setIndex(tup);
                            } else if (seq.type() == ASTNode::NODE_CHAINSTORE) {
                                append_to_chain_store(seq, tup, stack, curblock);
                            } else {
                                curblock->append(new ASTStore(seq, tup));
                            }
                        }
                    } else {
                        sync_unpack();
                    }
                } else {
                    PycRef<ASTNode> value = stack.top();
                    stack.pop();

                    PycRef<PycString> varname = code->getName(operand);
                    if (varname->length() >= 2 && varname->value()[0] == '_'
                            && varname->value()[1] == '[') {
                        /* Don't show stores of list comp append objects. */
                        break;
                    }

                    // Return private names back to their original name
                    const std::string class_prefix = std::string("_") + code->name()->strValue();
                    if (varname->startsWith(class_prefix + std::string("__")))
                        varname->setValue(varname->strValue().substr(class_prefix.size()));

                    PycRef<ASTNode> name = new ASTName(varname);

                    if (curblock->blktype() == ASTBlock::BLK_FOR
                            && !curblock->inited()) {
                        curblock.cast<ASTIterBlock>()->setIndex(name);
                    } else if (stack.top().type() == ASTNode::NODE_IMPORT) {
                        PycRef<ASTImport> import = stack.top().cast<ASTImport>();

                        import->add_store(new ASTStore(value, name));
                    } else if (curblock->blktype() == ASTBlock::BLK_WITH
                               && !curblock->inited()) {
                        curblock.cast<ASTWithBlock>()->setExpr(value);
                        curblock.cast<ASTWithBlock>()->setVar(name);
                    } else if (value.type() == ASTNode::NODE_CHAINSTORE) {
                        append_to_chain_store(value, name, stack, curblock);
                    } else {
                        merge_decorated_function_store(curblock, value, name);
                        curblock->append(new ASTStore(value, name));

                        if (value.type() == ASTNode::NODE_INVALID)
                            break;
                    }
                }
            }
            break;
        case Pyc::STORE_SLICE_0:
            {
                PycRef<ASTNode> dest = stack.top();
                stack.pop();
                PycRef<ASTNode> value = stack.top();
                stack.pop();

                curblock->append(new ASTStore(value, new ASTSubscr(dest, new ASTSlice(ASTSlice::SLICE0))));
            }
            break;
        case Pyc::STORE_SLICE_1:
            {
                PycRef<ASTNode> upper = stack.top();
                stack.pop();
                PycRef<ASTNode> dest = stack.top();
                stack.pop();
                PycRef<ASTNode> value = stack.top();
                stack.pop();

                curblock->append(new ASTStore(value, new ASTSubscr(dest, new ASTSlice(ASTSlice::SLICE1, upper))));
            }
            break;
        case Pyc::STORE_SLICE_2:
            {
                PycRef<ASTNode> lower = stack.top();
                stack.pop();
                PycRef<ASTNode> dest = stack.top();
                stack.pop();
                PycRef<ASTNode> value = stack.top();
                stack.pop();

                curblock->append(new ASTStore(value, new ASTSubscr(dest, new ASTSlice(ASTSlice::SLICE2, NULL, lower))));
            }
            break;
        case Pyc::STORE_SLICE_3:
            {
                PycRef<ASTNode> lower = stack.top();
                stack.pop();
                PycRef<ASTNode> upper = stack.top();
                stack.pop();
                PycRef<ASTNode> dest = stack.top();
                stack.pop();
                PycRef<ASTNode> value = stack.top();
                stack.pop();

                curblock->append(new ASTStore(value, new ASTSubscr(dest, new ASTSlice(ASTSlice::SLICE3, upper, lower))));
            }
            break;
        case Pyc::STORE_SUBSCR:
            {
                if (unpack) {
                    PycRef<ASTNode> subscr = stack.top();
                    stack.pop();
                    PycRef<ASTNode> dest = stack.top();
                    stack.pop();

                    PycRef<ASTNode> save = new ASTSubscr(dest, subscr);
                    if (unpack_after >= 0 && unpack == unpack_after + 1)
                        save = new ASTStarred(save);

                    PycRef<ASTNode> tup = stack.top();
                    if (tup.type() == ASTNode::NODE_TUPLE)
                        tup.cast<ASTTuple>()->add(save);
                    else
                        fputs("Something TERRIBLE happened!\n", stderr);

                    if (--unpack_frames.back().remaining <= 0) {
                        stack.pop();
                        unpack_frames.pop_back();
                        sync_unpack();
                        if (unpack_frames.empty()) {
                            PycRef<ASTNode> seq = stack.top();
                            stack.pop();
                            if (seq.type() == ASTNode::NODE_CHAINSTORE) {
                                append_to_chain_store(seq, tup, stack, curblock);
                            } else {
                                curblock->append(new ASTStore(seq, tup));
                            }
                        }
                    } else {
                        sync_unpack();
                    }
                } else {
                    PycRef<ASTNode> subscr = stack.top();
                    stack.pop();
                    PycRef<ASTNode> dest = stack.top();
                    stack.pop();
                    PycRef<ASTNode> src = stack.top();
                    stack.pop();

                    // If variable annotations are enabled, we'll need to check for them here.
                    // Python handles a varaible annotation by setting:
                    // __annotations__['var-name'] = type
                    const bool found_annotated_var = (variable_annotations && dest->type() == ASTNode::Type::NODE_NAME
                                                      && dest.cast<ASTName>()->name()->isEqual("__annotations__"));

                    if (found_annotated_var) {
                        // Annotations can be done alone or as part of an assignment.
                        // In the case of an assignment, we'll see a NODE_STORE on the stack.
                        if (!curblock->nodes().empty() && curblock->nodes().back()->type() == ASTNode::Type::NODE_STORE) {
                            // Replace the existing NODE_STORE with a new one that includes the annotation.
                            PycRef<ASTStore> store = curblock->nodes().back().cast<ASTStore>();
                            curblock->removeLast();
                            curblock->append(new ASTStore(store->src(),
                                                          new ASTAnnotatedVar(subscr, src)));
                        } else {
                            curblock->append(new ASTAnnotatedVar(subscr, src));
                        }
                    } else {
                        if (dest.type() == ASTNode::NODE_MAP) {
                            dest.cast<ASTMap>()->add(subscr, src);
                        } else if (src.type() == ASTNode::NODE_CHAINSTORE) {
                            append_to_chain_store(src, new ASTSubscr(dest, subscr), stack, curblock);
                        } else {
                            curblock->append(new ASTStore(src, new ASTSubscr(dest, subscr)));
                        }
                    }
                }
            }
            break;
        case Pyc::UNARY_CALL:
            {
                PycRef<ASTNode> func = stack.top();
                stack.pop();
                stack.push(new ASTCall(func, ASTCall::pparam_t(), ASTCall::kwparam_t()));
            }
            break;
        case Pyc::UNARY_CONVERT:
            {
                PycRef<ASTNode> name = stack.top();
                stack.pop();
                stack.push(new ASTConvert(name));
            }
            break;
        case Pyc::UNARY_INVERT:
            {
                PycRef<ASTNode> arg = stack.top();
                stack.pop();
                stack.push(new ASTUnary(arg, ASTUnary::UN_INVERT));
            }
            break;
        case Pyc::UNARY_NEGATIVE:
            {
                PycRef<ASTNode> arg = stack.top();
                stack.pop();
                stack.push(new ASTUnary(arg, ASTUnary::UN_NEGATIVE));
            }
            break;
        case Pyc::UNARY_NOT:
            {
                PycRef<ASTNode> arg = stack.top();
                stack.pop();
                stack.push(new ASTUnary(arg, ASTUnary::UN_NOT));
            }
            break;
        case Pyc::UNARY_POSITIVE:
            {
                PycRef<ASTNode> arg = stack.top();
                stack.pop();
                stack.push(new ASTUnary(arg, ASTUnary::UN_POSITIVE));
            }
            break;
        case Pyc::UNPACK_LIST_A:
        case Pyc::UNPACK_TUPLE_A:
        case Pyc::UNPACK_SEQUENCE_A:
            {
                if (operand > 0) {
                    ASTTuple::value_t vals;
                    PycRef<ASTNode> tup = new ASTTuple(vals);
                    if (!unpack_frames.empty()) {
                        PycRef<ASTNode> parent = stack.top();
                        if (parent.type() == ASTNode::NODE_TUPLE)
                            parent.cast<ASTTuple>()->add(tup);
                        else
                            fputs("Something TERRIBLE happened!\n", stderr);
                        --unpack_frames.back().remaining;
                    }
                    stack.push(tup);
                    unpack_frames.push_back({ operand, -1 });
                    sync_unpack();
                } else {
                    // Unpack zero values and assign it to top of stack or for loop variable.
                    // E.g. [] = TOS / for [] in X
                    ASTTuple::value_t vals;
                    auto tup = new ASTTuple(vals);
                    if (curblock->blktype() == ASTBlock::BLK_FOR
                        && !curblock->inited()) {
                        tup->setRequireParens(true);
                        curblock.cast<ASTIterBlock>()->setIndex(tup);
                    } else if (stack.top().type() == ASTNode::NODE_CHAINSTORE) {
                        auto chainStore = stack.top();
                        stack.pop();
                        append_to_chain_store(chainStore, tup, stack, curblock);
                    } else {
                        curblock->append(new ASTStore(stack.top(), tup));
                        stack.pop();
                    }
                }
            }
            break;
        case Pyc::UNPACK_EX_A:
            {
                int before = operand & 0xFF;
                ASTTuple::value_t vals;
                PycRef<ASTNode> tup = new ASTTuple(vals);
                if (!unpack_frames.empty()) {
                    PycRef<ASTNode> parent = stack.top();
                    if (parent.type() == ASTNode::NODE_TUPLE)
                        parent.cast<ASTTuple>()->add(tup);
                    else
                        fputs("Something TERRIBLE happened!\n", stderr);
                    --unpack_frames.back().remaining;
                }
                stack.push(tup);
                unpack_frames.push_back({ before + (operand >> 8) + 1, operand >> 8 });
                sync_unpack();
            }
            break;
        case Pyc::YIELD_FROM:
            {
                PycRef<ASTNode> dest = stack.top();
                stack.pop();
                // TODO: Support yielding into a non-null destination
                PycRef<ASTNode> value = stack.top();
                /* The result of `await x` / `yield from x` is an expression.
                   A POP_TOP after it makes it a statement (below); the async
                   with / for protocols consume it themselves; anything else
                   uses the value. */
                {
                    int two_back = -1;
                    auto here = at.find(curpos);
                    if (here != at.end() && here->second >= 2)
                        two_back = scan[here->second - 2].op;
                    int next_op = peek_opcode();
                    if (mod->verCompare(3, 6) == 0 && value != nullptr
                            && (two_back == Pyc::GET_AWAITABLE || two_back == Pyc::GET_YIELD_FROM_ITER)
                            && next_op != Pyc::POP_TOP && next_op != Pyc::SETUP_ASYNC_WITH_A
                            && next_op != Pyc::WITH_CLEANUP_FINISH) {
                        stack.pop();
                        PycRef<ASTReturn> expr = new ASTReturn(value, ASTReturn::YIELD_FROM);
                        expr->setAsExpression(true);
                        stack.push(expr.cast<ASTNode>());
                        break;
                    }
                }
                if (value) {
                    value->setProcessed();
                    curblock->append(new ASTReturn(value, ASTReturn::YIELD_FROM));
                }
            }
            break;
        case Pyc::YIELD_VALUE:
        case Pyc::INSTRUMENTED_YIELD_VALUE_A:
            {
                collapse_empty_comprehension_condition_blocks();
                PycRef<ASTNode> value = stack.top();
                stack.pop();
                if (curblock->blktype() == ASTBlock::BLK_FOR
                        && curblock.cast<ASTIterBlock>()->isComprehension()) {
                    stack.push(new ASTComprehension(value, true));
                } else {
                    curblock->append(new ASTReturn(value, ASTReturn::YIELD));
                }
            }
            break;
        case Pyc::SETUP_ANNOTATIONS:
            variable_annotations = true;
            break;
        case Pyc::STORE_ANNOTATION_A:
            {
                /* Python 3.6 only (3.7 lowered it to __annotations__[...] = T,
                   handled in STORE_SUBSCR above).  `x: T` compiles to
                   `T; STORE_ANNOTATION x`, and `x: T = v` to
                   `v; STORE_NAME x; T; STORE_ANNOTATION x` -- so a preceding
                   plain store to the same name folds into one annotated
                   assignment.  Either spelling recompiles to the same bytes. */
                PycRef<ASTNode> annotation = stack.top();
                stack.pop();

                PycRef<PycString> varname = code->getName(operand);
                const std::string class_prefix = std::string("_") + code->name()->strValue();
                if (varname->startsWith(class_prefix + std::string("__")))
                    varname->setValue(varname->strValue().substr(class_prefix.size()));
                PycRef<ASTNode> target = new ASTObject(varname.cast<PycObject>());

                if (!curblock->nodes().empty()
                        && curblock->nodes().back().type() == ASTNode::NODE_STORE) {
                    PycRef<ASTStore> store = curblock->nodes().back().cast<ASTStore>();
                    PycRef<ASTNode> dest = store->dest();
                    if (dest.type() == ASTNode::NODE_NAME
                            && dest.cast<ASTName>()->name()->isEqual(varname->strValue())) {
                        curblock->removeLast();
                        curblock->append(new ASTStore(store->src(),
                                                      new ASTAnnotatedVar(target, annotation)));
                        break;
                    }
                }
                curblock->append(new ASTAnnotatedVar(target, annotation));
            }
            break;
        case Pyc::PRECALL_A:
        case Pyc::RESUME_A:
        case Pyc::INSTRUMENTED_RESUME_A:
            /* We just entirely ignore this / no-op */
            break;
        case Pyc::CACHE:
            /* These "fake" opcodes are used as placeholders for optimizing
               certain opcodes in Python 3.11+.  Since we have no need for
               that during disassembly/decompilation, we can just treat these
               as no-ops. */
            break;
        case Pyc::PUSH_NULL:
            stack.push(nullptr);
            break;
        case Pyc::GEN_START_A:
            stack.pop();
            break;
        case Pyc::SWAP_A:
            {
                unpack = operand;
                ASTTuple::value_t values;
                ASTTuple::value_t next_tuple;
                values.resize(operand);
                for (int i = 0; i < operand; i++) {
                    values[operand - i - 1] = stack.top();
                    stack.pop();
                }
                auto tup = new ASTTuple(values);
                tup->setRequireParens(false);
                auto next_tup = new ASTTuple(next_tuple);
                next_tup->setRequireParens(false);
                stack.push(tup);
                stack.push(next_tup);
            }
            break;
        case Pyc::BINARY_SLICE:
            {
                PycRef<ASTNode> end = stack.top();
                stack.pop();
                PycRef<ASTNode> start = stack.top();
                stack.pop();
                PycRef<ASTNode> dest = stack.top();
                stack.pop();

                if (start.type() == ASTNode::NODE_OBJECT
                        && start.cast<ASTObject>()->object() == Pyc_None) {
                    start = NULL;
                }

                if (end.type() == ASTNode::NODE_OBJECT
                        && end.cast<ASTObject>()->object() == Pyc_None) {
                    end = NULL;
                }

                PycRef<ASTNode> slice;
                if (start == NULL && end == NULL) {
                    slice = new ASTSlice(ASTSlice::SLICE0);
                } else if (start == NULL) {
                    slice = new ASTSlice(ASTSlice::SLICE2, start, end);
                } else if (end == NULL) {
                    slice = new ASTSlice(ASTSlice::SLICE1, start, end);
                } else {
                    slice = new ASTSlice(ASTSlice::SLICE3, start, end);
                }
                stack.push(new ASTSubscr(dest, slice));
            }
            break;
        case Pyc::STORE_SLICE:
            {
                PycRef<ASTNode> end = stack.top();
                stack.pop();
                PycRef<ASTNode> start = stack.top();
                stack.pop();
                PycRef<ASTNode> dest = stack.top();
                stack.pop();
                PycRef<ASTNode> values = stack.top();
                stack.pop();

                if (start.type() == ASTNode::NODE_OBJECT
                        && start.cast<ASTObject>()->object() == Pyc_None) {
                    start = NULL;
                }

                if (end.type() == ASTNode::NODE_OBJECT
                        && end.cast<ASTObject>()->object() == Pyc_None) {
                    end = NULL;
                }

                PycRef<ASTNode> slice;
                if (start == NULL && end == NULL) {
                    slice = new ASTSlice(ASTSlice::SLICE0);
                } else if (start == NULL) {
                    slice = new ASTSlice(ASTSlice::SLICE2, start, end);
                } else if (end == NULL) {
                    slice = new ASTSlice(ASTSlice::SLICE1, start, end);
                } else {
                    slice = new ASTSlice(ASTSlice::SLICE3, start, end);
                }

                curblock->append(new ASTStore(values, new ASTSubscr(dest, slice)));
            }
            break;
        case Pyc::COPY_A:
            {
                PycRef<ASTNode> value = stack.top(operand);
                stack.push(value);
            }
            break;
        default:
            fprintf(stderr, "Unsupported opcode: %s (%d)\n", Pyc::OpcodeName(opcode), opcode);
            cleanBuild = false;
            return new ASTNodeList(defblock->nodes());
        }

        prev_terminal_flow =
            opcode == Pyc::RETURN_VALUE ||
            opcode == Pyc::RETURN_CONST_A ||
            opcode == Pyc::INSTRUMENTED_RETURN_VALUE_A ||
            opcode == Pyc::INSTRUMENTED_RETURN_CONST_A ||
            opcode == Pyc::RAISE_VARARGS_A ||
            opcode == Pyc::BREAK_LOOP ||
            opcode == Pyc::CONTINUE_LOOP_A ||
            opcode == Pyc::JUMP_ABSOLUTE_A ||
            opcode == Pyc::JUMP_BACKWARD_A ||
            opcode == Pyc::JUMP_BACKWARD_NO_INTERRUPT_A;
        prev_opcode = opcode;

        else_pop =  ( (curblock->blktype() == ASTBlock::BLK_ELSE)
                      || (curblock->blktype() == ASTBlock::BLK_IF)
                      || (curblock->blktype() == ASTBlock::BLK_ELIF) )
                 && (curblock->end() == pos);
    }

    while (blocks.size() > 1) {
        curblock = blocks.top();
        if ((curblock->blktype() == ASTBlock::BLK_IF
                || curblock->blktype() == ASTBlock::BLK_ELIF
                || curblock->blktype() == ASTBlock::BLK_ELSE
                || curblock->blktype() == ASTBlock::BLK_TRY
                || curblock->blktype() == ASTBlock::BLK_EXCEPT
                || curblock->blktype() == ASTBlock::BLK_FINALLY)
                && !stack_hist.empty()) {
            stack = stack_hist.top();
            stack_hist.pop();
        }

        PycRef<ASTBlock> tmp = blocks.top();
        blocks.pop();
        blocks.top()->append(tmp.cast<ASTNode>());
        curblock = blocks.top();
        CheckIfExpr(stack, curblock);
    }

    if (blocks.empty()) {
        blocks.push(defblock);
    }
    if (stack_hist.size()) {
        if (blocks.size() == 1) {
            while (stack_hist.size()) {
                stack_hist.pop();
            }
        } else {
            fprintf(stderr, "Warning: Stack history is not empty! [%s]\n", code->name()->value());

            while (stack_hist.size()) {
                stack_hist.pop();
            }
        }
    }

    cleanBuild = true;
    return new ASTNodeList(defblock->nodes());
}

static void append_to_chain_store(const PycRef<ASTNode> &chainStore,
        PycRef<ASTNode> item, FastStack& stack, const PycRef<ASTBlock>& curblock)
{
    stack.pop();    // ignore identical source object.
    chainStore.cast<ASTChainStore>()->append(item);
    if (stack.top().type() == PycObject::TYPE_NULL) {
        curblock->append(chainStore);
    } else {
        stack.push(chainStore);
    }
}

static int bin_prec(int op)
{
    /* Python operator precedence, tightest first. The ASTBinary enum order is
       close but not exact (e.g. `%` sits below `//`, `@` sits at the end), and
       comparing raw enum values mis-parenthesizes same-level operators. */
    switch (op) {
    case ASTBinary::BIN_ATTR:           return 0;
    case ASTBinary::BIN_POWER:          return 1;
    case ASTBinary::BIN_MULTIPLY:
    case ASTBinary::BIN_MAT_MULTIPLY:
    case ASTBinary::BIN_DIVIDE:
    case ASTBinary::BIN_FLOOR_DIVIDE:
    case ASTBinary::BIN_MODULO:         return 2;
    case ASTBinary::BIN_ADD:
    case ASTBinary::BIN_SUBTRACT:       return 3;
    case ASTBinary::BIN_LSHIFT:
    case ASTBinary::BIN_RSHIFT:         return 4;
    case ASTBinary::BIN_AND:            return 5;
    case ASTBinary::BIN_XOR:            return 6;
    case ASTBinary::BIN_OR:             return 7;
    /* 8 is reserved for comparisons, which are their own node type. */
    case ASTBinary::BIN_LOG_AND:        return 9;
    case ASTBinary::BIN_LOG_OR:         return 10;
    default:                            return 11;  /* in-place ops etc. */
    }
}

static int cmp_prec(PycRef<ASTNode> parent, PycRef<ASTNode> child)
{
    /* Determine whether the parent has higher precedence than therefore
       child, so we don't flood the source code with extraneous parens.
       Else we'd have expressions like (((a + b) + c) + d) when therefore
       equivalent, a + b + c + d would suffice. */

    if (parent.type() == ASTNode::NODE_UNARY && parent.cast<ASTUnary>()->op() == ASTUnary::UN_NOT) {
        // Always parenthesize not(x), except for attribute access which binds
        // tighter than anything and only gets noisy: not (a.b) -> not a.b
        if (child.type() == ASTNode::NODE_BINARY
                && child.cast<ASTBinary>()->op() == ASTBinary::BIN_ATTR)
            return -1;
        return 1;
    }
    if (child.type() == ASTNode::NODE_BINARY) {
        PycRef<ASTBinary> binChild = child.cast<ASTBinary>();
        if (parent.type() == ASTNode::NODE_BINARY) {
            PycRef<ASTBinary> binParent = parent.cast<ASTBinary>();
            const int childPrec = bin_prec(binChild->op());
            const int parentPrec = bin_prec(binParent->op());
            if (childPrec != parentPrec)
                return childPrec > parentPrec ? 1 : -1;
            /* Same precedence level: everything except ** is left-associative,
               so a right operand has to be parenthesized to survive a
               round-trip (`a * (b * c)` is not `a * b * c` for floats). */
            if (binParent->op() == ASTBinary::BIN_POWER)
                return (binParent->right() == child) ? -1 : 1;
            /* `a or (b or c)` compiles exactly like `a or b or c`. */
            if ((binParent->op() == ASTBinary::BIN_LOG_AND
                    || binParent->op() == ASTBinary::BIN_LOG_OR)
                    && binChild->op() == binParent->op())
                return -1;
            return (binParent->right() == child) ? 1 : -1;
        }
        else if (parent.type() == ASTNode::NODE_COMPARE)
            return (binChild->op() == ASTBinary::BIN_LOG_AND ||
                    binChild->op() == ASTBinary::BIN_LOG_OR) ? 1 : -1;
        else if (parent.type() == ASTNode::NODE_UNARY)
            return (binChild->op() == ASTBinary::BIN_POWER) ? -1 : 1;
    } else if (child.type() == ASTNode::NODE_UNARY) {
        PycRef<ASTUnary> unChild = child.cast<ASTUnary>();
        if (parent.type() == ASTNode::NODE_BINARY) {
            PycRef<ASTBinary> binParent = parent.cast<ASTBinary>();
            if (binParent->op() == ASTBinary::BIN_LOG_AND ||
                binParent->op() == ASTBinary::BIN_LOG_OR)
                return -1;
            else if (unChild->op() == ASTUnary::UN_NOT)
                return 1;
            else if (binParent->op() == ASTBinary::BIN_POWER)
                return 1;
            else
                return -1;
        } else if (parent.type() == ASTNode::NODE_COMPARE) {
            return (unChild->op() == ASTUnary::UN_NOT) ? 1 : -1;
        } else if (parent.type() == ASTNode::NODE_UNARY) {
            return unChild->op() - parent.cast<ASTUnary>()->op();
        }
    } else if (child.type() == ASTNode::NODE_COMPARE) {
        PycRef<ASTCompare> cmpChild = child.cast<ASTCompare>();
        if (parent.type() == ASTNode::NODE_BINARY)
            return (parent.cast<ASTBinary>()->op() == ASTBinary::BIN_LOG_AND ||
                    parent.cast<ASTBinary>()->op() == ASTBinary::BIN_LOG_OR) ? -1 : 1;
        else if (parent.type() == ASTNode::NODE_COMPARE)
            /* Comparisons don't nest in Python source: `a < b < c` is a
               chain, not `(a < b) < c`.  Chain links print their left link
               themselves (see NODE_COMPARE in print_src); every other nested
               compare needs parentheses. */
            return 1;
        else if (parent.type() == ASTNode::NODE_UNARY)
            return (parent.cast<ASTUnary>()->op() == ASTUnary::UN_NOT) ? -1 : 1;
    }

    /* For normal nodes, don't parenthesize anything */
    return -1;
}

static bool is_negative_literal(const PycRef<ASTNode>& node)
{
    PycRef<ASTObject> obj = node.try_cast<ASTObject>();
    if (obj == nullptr)
        return false;
    PycRef<PycObject> value = obj->object();
    if (value == nullptr)
        return false;
    switch (value.type()) {
    case PycObject::TYPE_INT:
    case PycObject::TYPE_INT64:
        return value.cast<PycInt>()->value() < 0;
    case PycObject::TYPE_BINARY_FLOAT:
        return value.cast<PycCFloat>()->value() < 0.0;
    case PycObject::TYPE_FLOAT:
        return value.cast<PycFloat>()->value()[0] == '-';
    case PycObject::TYPE_LONG:
        return value.cast<PycLong>()->size() < 0;
    default:
        return false;
    }
}

static void print_ordered(PycRef<ASTNode> parent, PycRef<ASTNode> child,
                          PycModule* mod, std::ostream& pyc_output)
{
    /* `**` binds tighter than unary minus, so a negative literal base has to
       keep its parentheses: `-1 ** i` means `-(1 ** i)`. */
    if (parent.type() == ASTNode::NODE_BINARY
            && parent.cast<ASTBinary>()->op() == ASTBinary::BIN_POWER
            && parent.cast<ASTBinary>()->left() == child
            && is_negative_literal(child)) {
        pyc_output << "(";
        print_src(child, mod, pyc_output);
        pyc_output << ")";
        return;
    }
    if (child.type() == ASTNode::NODE_BINARY ||
        child.type() == ASTNode::NODE_COMPARE) {
        if (cmp_prec(parent, child) > 0) {
            pyc_output << "(";
            print_src(child, mod, pyc_output);
            pyc_output << ")";
        } else {
            print_src(child, mod, pyc_output);
        }
    } else if (child.type() == ASTNode::NODE_UNARY) {
        if (cmp_prec(parent, child) > 0) {
            pyc_output << "(";
            print_src(child, mod, pyc_output);
            pyc_output << ")";
        } else {
            print_src(child, mod, pyc_output);
        }
    } else if (child.type() == ASTNode::NODE_TERNARY) {
        pyc_output << "(";
        print_src(child, mod, pyc_output);
        pyc_output << ")";
    } else {
        print_src(child, mod, pyc_output);
    }
}

static bool needs_attr_parens(const PycRef<ASTNode>& node)
{
    PycRef<ASTObject> obj = node.try_cast<ASTObject>();
    if (obj == nullptr)
        return false;

    int type = obj->object().type();
    return type == PycObject::TYPE_INT
        || type == PycObject::TYPE_INT64
        || type == PycObject::TYPE_LONG
        || type == PycObject::TYPE_FLOAT
        || type == PycObject::TYPE_BINARY_FLOAT
        || type == PycObject::TYPE_COMPLEX
        || type == PycObject::TYPE_BINARY_COMPLEX;
}

/* The object of a subscript or call binds tighter than any operator:
   `(a + b)[0]`, `(x or y)()`, `(f if c else g)(x)` lose their meaning
   without the parentheses. */
static void print_postfix_operand(const PycRef<ASTNode>& node, PycModule* mod,
                                  std::ostream& pyc_output)
{
    bool paren = false;
    if (node != nullptr) {
        switch (node.type()) {
        case ASTNode::NODE_BINARY:
            paren = node.cast<ASTBinary>()->op() != ASTBinary::BIN_ATTR;
            break;
        case ASTNode::NODE_COMPARE:
        case ASTNode::NODE_UNARY:
        case ASTNode::NODE_TERNARY:
        case ASTNode::NODE_FUNCTION:
            paren = true;
            break;
        default:
            break;
        }
    }
    if (paren)
        pyc_output << "(";
    print_src(node, mod, pyc_output);
    if (paren)
        pyc_output << ")";
}

static bool negation_needs_parens(const PycRef<ASTNode>& node)
{
    /* `not` binds tighter than `and`/`or` and than a conditional expression,
       so a negated short-circuit condition has to be parenthesized or the
       meaning flips: `not (a or b)` is not `not a or b`. */
    if (node == nullptr)
        return false;
    if (node.type() == ASTNode::NODE_TERNARY)
        return true;
    if (node.type() == ASTNode::NODE_BINARY) {
        int op = node.cast<ASTBinary>()->op();
        return op == ASTBinary::BIN_LOG_AND || op == ASTBinary::BIN_LOG_OR;
    }
    return false;
}

static void print_negated_condition(const PycRef<ASTNode>& cond, PycModule* mod,
                                    std::ostream& pyc_output)
{
    if (negation_needs_parens(cond)) {
        pyc_output << "(";
        print_src(cond, mod, pyc_output);
        pyc_output << ")";
    } else {
        print_src(cond, mod, pyc_output);
    }
}

/* Line markers: in-band "\x01<kind><line>\x02" tags written in front of
   leaf expressions and statement headers.  shape_source_lines() (see
   lineshape.cpp) turns them into a layout where every statement lands on the
   line the original source had it on, which is what makes co_lnotab - and with
   it the peephole optimizer's behaviour - come out identical on recompile.
     B  first token of an expression; may force a line break before it
     A  only anchors the statement's line (store targets, block headers, def) */
bool g_line_markers = false;
static int g_marker_mode = 0;   // 0: as given, 1: demote B to A, 2: no markers

static void emit_line_marker(std::ostream& out, char kind, int line)
{
    if (!g_line_markers || line <= 0 || g_marker_mode >= 2)
        return;
    if (kind == 'B' && g_marker_mode == 1)
        kind = 'A';
    out << '\x01' << kind << line << '\x02';
}

/* print_const() for a constant tuple, with each leaf on its source line. */
static void print_const_tuple_lines(std::ostream& out, PycRef<PycObject> obj, PycModule* mod,
                                    const std::vector<int>& lines, size_t& li)
{
    if (obj.type() != PycObject::TYPE_TUPLE && obj.type() != PycObject::TYPE_SMALL_TUPLE) {
        if (li < lines.size())
            emit_line_marker(out, 'B', lines[li++]);
        print_const(out, obj, mod);
        return;
    }
    const PycTuple::value_t& values = obj.cast<PycTuple>()->values();
    out << "(";
    for (size_t i = 0; i < values.size(); ++i) {
        if (i > 0)
            out << ", ";
        print_const_tuple_lines(out, values[i], mod, lines, li);
    }
    out << (values.size() == 1 ? ",)" : ")");
}

struct MarkerMode {
    int saved;
    explicit MarkerMode(int mode) : saved(g_marker_mode)
    {
        if (mode > g_marker_mode)
            g_marker_mode = mode;
    }
    ~MarkerMode() { g_marker_mode = saved; }
};

/* Assignment targets are evaluated after the value, so their nodes carry the
   value's last line: they may anchor the statement but never break it. */
static void print_target(PycRef<ASTNode> node, PycModule* mod, std::ostream& pyc_output)
{
    MarkerMode mm(1);
    print_src(node, mod, pyc_output);
}

static void start_line(int indent, std::ostream& pyc_output)
{
    if (inLambda)
        return;
    for (int i=0; i<indent; i++)
        pyc_output << "    ";
}

static void end_line(std::ostream& pyc_output)
{
    if (inLambda)
        return;
    pyc_output << "\n";
}

static void print_block(PycRef<ASTBlock> blk, PycModule* mod,
                        std::ostream& pyc_output);

int cur_indent = -1;
static PycRef<ASTNode> condition_with_negation(const PycRef<ASTCondBlock>& blk)
{
    if (blk == nullptr)
        return nullptr;

    PycRef<ASTNode> cond = blk->cond();
    if (blk->negative())
        return new ASTUnary(cond, ASTUnary::UN_NOT);
    return cond;
}

static bool is_terminal_statement(const PycRef<ASTNode>& node);

static bool is_none_like_node(const PycRef<ASTNode>& node)
{
    if (node == nullptr)
        return true;

    PycRef<ASTObject> obj = node.try_cast<ASTObject>();
    return obj != nullptr && obj->object().type() == PycObject::TYPE_NONE;
}

static bool is_named_node(const PycRef<ASTNode>& node, const char* name)
{
    PycRef<ASTName> named = node.try_cast<ASTName>();
    return named != nullptr && strcmp(named->name()->value(), name) == 0;
}

static bool is_synthetic_except_marker(const PycRef<ASTNode>& node)
{
    return node == nullptr || node->type() == ASTNode::NODE_NAME;
}

struct ExceptRenderInfo {
    ASTBlock::list_t lines;
    PycRef<ASTName> alias;
};

static bool is_cleanup_for_name(const PycRef<ASTNode>& node, const char* alias_name)
{
    if (node != nullptr && node->type() == ASTNode::NODE_DELETE)
        return is_named_node(node.cast<ASTDelete>()->value(), alias_name);

    PycRef<ASTStore> cleanup_store = node.try_cast<ASTStore>();
    return cleanup_store != nullptr
        && cleanup_store->dest().type() == ASTNode::NODE_NAME
        && is_named_node(cleanup_store->dest(), alias_name)
        && is_none_like_node(cleanup_store->src());
}

static ExceptRenderInfo normalize_except_block(const PycRef<ASTBlock>& blk, PycModule* mod)
{
    ExceptRenderInfo info;
    info.lines = blk->nodes();

    if (blk == nullptr || blk->blktype() != ASTBlock::BLK_EXCEPT || info.lines.empty())
        return info;

    ASTBlock::list_t trimmed = info.lines;
    bool removed_cleanup = false;
    PycRef<ASTName> alias;
    const char* alias_name = nullptr;

    while (!trimmed.empty() && is_none_like_node(trimmed.front())) {
        trimmed.pop_front();
        removed_cleanup = true;
    }

    if (!trimmed.empty()) {
        PycRef<ASTStore> bind = trimmed.front().try_cast<ASTStore>();
        /* In 3.x `except X as e:` is always followed by its implicit
           `try: ... finally: e = None; del e`.  Without that it is a plain
           first statement that happens to store None (`except X: d = None`)
           - taking it for the binding printed `except X as d: pass`. */
        bool has_cleanup = true;
        if (bind != nullptr && mod != nullptr && mod->majorVer() >= 3
                && bind->dest().type() == ASTNode::NODE_NAME) {
            const char* nm = bind->dest().cast<ASTName>()->name()->value();
            has_cleanup = false;
            auto it = std::next(trimmed.begin());
            while (it != trimmed.end() && is_none_like_node(*it))
                ++it;
            PycRef<ASTBlock> cont = it != trimmed.end() ? (*it).try_cast<ASTBlock>() : nullptr;
            if (cont != nullptr && cont->blktype() == ASTBlock::BLK_CONTAINER) {
                for (const auto& inner : cont->nodes()) {
                    PycRef<ASTBlock> fin = inner.try_cast<ASTBlock>();
                    if (fin == nullptr || fin->blktype() != ASTBlock::BLK_FINALLY)
                        continue;
                    for (const auto& ln : fin->nodes())
                        if (is_cleanup_for_name(ln, nm))
                            has_cleanup = true;
                }
            }
        }
        if (bind != nullptr && has_cleanup
                && bind->dest().type() == ASTNode::NODE_NAME && is_none_like_node(bind->src())) {
            alias = bind->dest().cast<ASTName>();
            alias_name = alias->name()->value();
            trimmed.pop_front();
            removed_cleanup = true;
        }
    }

    /* 3.x binds with POP_TOP / STORE name / POP_TOP: the second POP_TOP
       leaves a None placeholder between the binding and the implicit
       `try: ... finally: name = None; del name` it guards. */
    while (alias_name != nullptr && !trimmed.empty() && is_none_like_node(trimmed.front()))
        trimmed.pop_front();

    if (!trimmed.empty()) {
        PycRef<ASTBlock> cleanup_container = trimmed.front().try_cast<ASTBlock>();
        if (cleanup_container != nullptr && cleanup_container->blktype() == ASTBlock::BLK_CONTAINER) {
            ASTBlock::list_t flattened;
            for (const auto& inner : cleanup_container->nodes()) {
                PycRef<ASTBlock> inner_try = inner.try_cast<ASTBlock>();
                if (inner_try != nullptr && inner_try->blktype() == ASTBlock::BLK_TRY) {
                    for (const auto& try_line : inner_try->nodes()) {
                        flattened.push_back(try_line);
                        if (is_terminal_statement(try_line))
                            break;
                    }
                    continue;
                }

                if (inner_try != nullptr && (inner_try->blktype() == ASTBlock::BLK_FINALLY
                        || (inner_try->blktype() == ASTBlock::BLK_ELSE && inner_try->size() == 0))) {
                    removed_cleanup = true;
                    continue;
                }

                if (is_cleanup_for_name(inner, alias_name))
                    continue;

                PycRef<ASTReturn> ret = inner.try_cast<ASTReturn>();
                if (ret != nullptr && is_none_like_node(ret->value()))
                    continue;

                flattened.push_back(inner);
                if (is_terminal_statement(inner))
                    break;
            }

            trimmed.pop_front();
            for (auto it = flattened.rbegin(); it != flattened.rend(); ++it)
                trimmed.push_front(*it);
            removed_cleanup = true;
        }
    }

    ASTBlock::list_t filtered;
    for (const auto& line : trimmed) {
        if (is_none_like_node(line)) {
            removed_cleanup = true;
            continue;
        }
        if (alias_name != nullptr && is_cleanup_for_name(line, alias_name)) {
            removed_cleanup = true;
            continue;
        }

        filtered.push_back(line);
    }

    if (!removed_cleanup)
        return info;

    if (!filtered.empty()) {
        PycRef<ASTBlock> inner_try = filtered.front().try_cast<ASTBlock>();
        if (inner_try != nullptr && inner_try->blktype() == ASTBlock::BLK_TRY) {
            ASTBlock::list_t flattened = inner_try->nodes();
            for (auto it = std::next(filtered.begin()); it != filtered.end(); ++it)
                flattened.push_back(*it);
            filtered = flattened;
        }
    }

    info.lines = filtered;
    info.alias = alias;
    return info;
}

static bool block_is_effectively_empty(const PycRef<ASTBlock>& blk)
{
    if (blk == nullptr)
        return true;

    if (blk->size() == 0)
        return true;

    if (blk->size() == 1) {
        PycRef<ASTNode> only = blk->nodes().front();
        if (only != nullptr && only->type() == ASTNode::NODE_KEYWORD
                && only.cast<ASTKeyword>()->key() == ASTKeyword::KW_PASS) {
            return true;
        }
    }

    return false;
}

static bool try_print_collapsed_compare_chain(ASTBlock::list_t::const_iterator& it,
                                              const ASTBlock::list_t& lines,
                                              PycModule* mod,
                                              std::ostream& pyc_output)
{
    /* Disabled: it printed `if a: pass / elif b: X` as `if a and b: X`,
       which is a different condition (it stood in for chained comparisons,
       which are now recognised from the bytecode up front). */
    (void)mod; (void)pyc_output; (void)lines;
    if (it == lines.end() || true)
        return false;
    PycRef<ASTBlock> first = (*it).try_cast<ASTBlock>();
    if (first == nullptr
            || (first->blktype() != ASTBlock::BLK_IF && first->blktype() != ASTBlock::BLK_ELIF)
            || !block_is_effectively_empty(first)) {
        return false;
    }

    PycRef<ASTCondBlock> first_cond = first.try_cast<ASTCondBlock>();
    if (first_cond == nullptr)
        return false;

    auto scan = std::next(it);
    if (scan == lines.end())
        return false;

    PycRef<ASTNode> merged = condition_with_negation(first_cond);
    auto body_it = lines.end();
    while (scan != lines.end()) {
        PycRef<ASTBlock> next = (*scan).try_cast<ASTBlock>();
        if (next == nullptr || next->blktype() != ASTBlock::BLK_ELIF)
            break;

        PycRef<ASTCondBlock> next_cond = next.try_cast<ASTCondBlock>();
        if (next_cond == nullptr)
            break;

        merged = new ASTBinary(merged, condition_with_negation(next_cond), ASTBinary::BIN_LOG_AND);
        if (!block_is_effectively_empty(next)) {
            body_it = scan;
            break;
        }
        ++scan;
    }

    if (body_it == lines.end())
        return false;

    pyc_output << first->type_str() << " ";
    print_src(merged, mod, pyc_output);
    pyc_output << ":\n";

    cur_indent++;
    print_block((*body_it).cast<ASTBlock>(), mod, pyc_output);
    cur_indent--;

    it = body_it;
    return true;
}

static bool is_terminal_statement(const PycRef<ASTNode>& node)
{
    if (node == nullptr)
        return false;

    if (node->type() == ASTNode::NODE_RETURN)
        return true;

    if (node->type() == ASTNode::NODE_KEYWORD) {
        ASTKeyword::Word key = node.cast<ASTKeyword>()->key();
        return key == ASTKeyword::KW_BREAK || key == ASTKeyword::KW_CONTINUE;
    }

    return false;
}

static void rewrite_lambda_blocks(PycRef<ASTNodeList> clean)
{
    if (clean == nullptr || clean->nodes().size() != 2)
        return;

    PycRef<ASTBlock> first = clean->nodes().front().try_cast<ASTBlock>();
    PycRef<ASTReturn> tail = clean->nodes().back().try_cast<ASTReturn>();
    if (first == nullptr || tail == nullptr)
        return;

    if (first->blktype() != ASTBlock::BLK_IF && first->blktype() != ASTBlock::BLK_ELIF)
        return;

    PycRef<ASTCondBlock> cond = first.try_cast<ASTCondBlock>();
    if (cond == nullptr || cond->cond() == nullptr)
        return;

    PycRef<ASTNode> expr;
    if (first->size() == 0) {
        expr = new ASTBinary(cond->cond(), tail->value(),
            cond->negative() ? ASTBinary::BIN_LOG_OR : ASTBinary::BIN_LOG_AND);
    } else if (first->size() == 1) {
        PycRef<ASTReturn> if_ret = first->nodes().front().try_cast<ASTReturn>();
        if (if_ret == nullptr)
            return;
        expr = new ASTTernary(first.cast<ASTNode>(), if_ret->value(), tail->value());
    } else {
        return;
    }

    while (clean->nodes().size() > 0)
        clean->removeFirst();
    clean->append(new ASTReturn(expr));
}

static void print_block_lines(const ASTBlock::list_t& lines, PycModule* mod,
                              std::ostream& pyc_output, bool emit_pass_if_empty = true)
{
    if (lines.empty()) {
        if (!emit_pass_if_empty)
            return;
        PycRef<ASTNode> pass = new ASTKeyword(ASTKeyword::KW_PASS);
        start_line(cur_indent, pyc_output);
        print_src(pass, mod, pyc_output);
        return;
    }

    for (auto ln = lines.cbegin(); ln != lines.cend();) {
        if ((*ln).type() != ASTNode::NODE_NODELIST)
            start_line(cur_indent, pyc_output);
        if (!try_print_collapsed_compare_chain(ln, lines, mod, pyc_output))
            print_src(*ln, mod, pyc_output);
        /* Statements after a return / break / continue are unreachable, but
           they are in the bytecode (peephole only removes them when it runs
           and only up to the next jump target), so they belong in the source. */
        if (++ln != lines.end())
            end_line(pyc_output);
    }
}

static void print_block(PycRef<ASTBlock> blk, PycModule* mod,
                        std::ostream& pyc_output)
{
    ASTBlock::list_t lines = blk->blktype() == ASTBlock::BLK_EXCEPT
        ? normalize_except_block(blk, mod).lines
        : blk->nodes();

    if (blk->blktype() == ASTBlock::BLK_EXCEPT) {
        auto nested_except = lines.end();
        for (auto it = lines.begin(); it != lines.end(); ++it) {
            PycRef<ASTBlock> child = (*it).try_cast<ASTBlock>();
            if (child != nullptr && child->blktype() == ASTBlock::BLK_EXCEPT) {
                nested_except = it;
                break;
            }
        }

        if (nested_except != lines.end() && nested_except != lines.begin()) {
            ASTBlock::list_t try_lines(lines.begin(), nested_except);
            auto scan = nested_except;
            while (scan != lines.end()) {
                PycRef<ASTBlock> child = (*scan).try_cast<ASTBlock>();
                if (child == nullptr || child->blktype() != ASTBlock::BLK_EXCEPT)
                    break;
                ++scan;
            }
            ASTBlock::list_t tail_lines(scan, lines.end());

            start_line(cur_indent, pyc_output);
            pyc_output << "try:\n";
            cur_indent++;
            print_block_lines(try_lines, mod, pyc_output, true);
            cur_indent--;

            for (auto it = nested_except; it != scan; ++it) {
                end_line(pyc_output);
                start_line(cur_indent, pyc_output);
                print_src(*it, mod, pyc_output);
            }

            if (!tail_lines.empty()) {
                end_line(pyc_output);
                print_block_lines(tail_lines, mod, pyc_output, true);
            }
            return;
        }
    }

    if (blk->blktype() == ASTBlock::BLK_CONTAINER && !lines.empty()) {
        PycRef<ASTBlock> tryblk = lines.front().try_cast<ASTBlock>();
        PycRef<ASTContainerBlock> contblk = blk.try_cast<ASTContainerBlock>();
        bool direct_cleanup = false;
        bool nested_try_after_first = false;
        bool has_handler = false;
        for (auto it = std::next(lines.begin()); it != lines.end(); ++it) {
            if ((*it) != nullptr && ((*it)->type() == ASTNode::NODE_STORE || (*it)->type() == ASTNode::NODE_DELETE))
                direct_cleanup = true;
            PycRef<ASTBlock> child = (*it).try_cast<ASTBlock>();
            if (child != nullptr) {
                if (child->blktype() == ASTBlock::BLK_EXCEPT || child->blktype() == ASTBlock::BLK_FINALLY)
                    has_handler = true;
                else if (child->blktype() == ASTBlock::BLK_TRY)
                    nested_try_after_first = true;
            }
        }

        if (tryblk != nullptr && tryblk->blktype() == ASTBlock::BLK_TRY
                && !has_handler && lines.size() >= 2
                && ((contblk != nullptr && contblk->hasExcept()) || nested_try_after_first)) {
            ASTBlock::list_t except_lines(std::next(lines.begin()), lines.end());
            while (!except_lines.empty()
                    && (is_synthetic_except_marker(except_lines.front())
                        || is_none_like_node(except_lines.front()))) {
                except_lines.pop_front();
            }

            start_line(cur_indent, pyc_output);
            print_src(tryblk.cast<ASTNode>(), mod, pyc_output);
            end_line(pyc_output);
            start_line(cur_indent, pyc_output);
            pyc_output << "except:\n";
            cur_indent++;
            print_block_lines(except_lines, mod, pyc_output, true);
            cur_indent--;
            return;
        }

        if (tryblk != nullptr && tryblk->blktype() == ASTBlock::BLK_TRY
                && lines.size() >= 2) {
            auto marker = std::next(lines.begin());
            if (is_synthetic_except_marker(*marker)) {
                ASTBlock::list_t except_lines(std::next(marker), lines.end());
                while (!except_lines.empty() && is_synthetic_except_marker(except_lines.front()))
                    except_lines.pop_front();

                start_line(cur_indent, pyc_output);
                print_src(tryblk.cast<ASTNode>(), mod, pyc_output);
                end_line(pyc_output);
                start_line(cur_indent, pyc_output);
                pyc_output << "except:\n";
                cur_indent++;
                print_block_lines(except_lines, mod, pyc_output, true);
                cur_indent--;
                return;
            }
        }

        if (tryblk != nullptr && tryblk->blktype() == ASTBlock::BLK_TRY
                && has_handler && nested_try_after_first && !direct_cleanup) {
            ASTBlock::list_t except_lines(std::next(lines.begin()), lines.end());

            start_line(cur_indent, pyc_output);
            print_src(tryblk.cast<ASTNode>(), mod, pyc_output);
            end_line(pyc_output);
            start_line(cur_indent, pyc_output);
            pyc_output << "except:\n";
            cur_indent++;
            print_block_lines(except_lines, mod, pyc_output, true);
            cur_indent--;
            return;
        }

        if (tryblk != nullptr && tryblk->blktype() == ASTBlock::BLK_TRY
                && has_handler && !direct_cleanup && !nested_try_after_first) {
            ASTBlock::list_t excepts;
            ASTBlock::list_t finals;
            ASTBlock::list_t else_lines;

            for (auto it = std::next(lines.begin()); it != lines.end(); ++it) {
                PycRef<ASTBlock> child = (*it).try_cast<ASTBlock>();
                if (child != nullptr && child->blktype() == ASTBlock::BLK_EXCEPT) {
                    excepts.push_back(*it);
                } else if (child != nullptr && child->blktype() == ASTBlock::BLK_FINALLY) {
                    finals.push_back(*it);
                } else if (child != nullptr && child->blktype() == ASTBlock::BLK_ELSE) {
                    if (child->size() == 0)
                        continue;
                    for (const auto& else_line : child->nodes())
                        else_lines.push_back(else_line);
                } else {
                    else_lines.push_back(*it);
                }
            }

            start_line(cur_indent, pyc_output);
            print_src(tryblk.cast<ASTNode>(), mod, pyc_output);

            for (auto it = excepts.begin(); it != excepts.end(); ++it) {
                PycRef<ASTBlock> exblk = (*it).try_cast<ASTBlock>();
                PycRef<ASTCondBlock> excond = exblk.try_cast<ASTCondBlock>();
                if (excond != nullptr && excond->cond() == nullptr && std::next(it) != excepts.end()) {
                    ASTBlock::list_t ex_lines = normalize_except_block(exblk, mod).lines;
                    if (ex_lines.size() == 1) {
                        PycRef<ASTNode> only = ex_lines.front();
                        PycRef<ASTReturn> ret = only.try_cast<ASTReturn>();
                        if (ret != nullptr && ret->rettype() == ASTReturn::RETURN && ret->value() == nullptr) {
                            PycRef<ASTBlock> nextblk = (*std::next(it)).try_cast<ASTBlock>();
                            PycRef<ASTCondBlock> nextcond = nextblk.try_cast<ASTCondBlock>();
                            if (nextcond != nullptr && nextcond->cond() == nullptr)
                                continue;
                        }
                    }
                }
                end_line(pyc_output);
                start_line(cur_indent, pyc_output);
                print_src(*it, mod, pyc_output);
            }

            if (!else_lines.empty()) {
                end_line(pyc_output);
                start_line(cur_indent, pyc_output);
                pyc_output << "else:\n";
                cur_indent++;
                print_block_lines(else_lines, mod, pyc_output, true);
                cur_indent--;
            }

            for (const auto& fin : finals) {
                end_line(pyc_output);
                start_line(cur_indent, pyc_output);
                print_src(fin, mod, pyc_output);
            }
            return;
        }

        if (tryblk != nullptr && tryblk->blktype() == ASTBlock::BLK_TRY
                && !has_handler && lines.size() >= 3) {
            auto it = std::next(lines.begin());
            PycRef<ASTNode> maybe_name = *it++;
            if (maybe_name != nullptr && maybe_name->type() == ASTNode::NODE_NAME && it != lines.end()) {
                PycRef<ASTReturn> except_ret = (*it).try_cast<ASTReturn>();
                if (except_ret != nullptr) {
                    ASTBlock::list_t tail_lines(std::next(it), lines.end());
                    start_line(cur_indent, pyc_output);
                    print_src(tryblk.cast<ASTNode>(), mod, pyc_output);
                    end_line(pyc_output);
                    start_line(cur_indent, pyc_output);
                    pyc_output << "except:\n";
                    cur_indent++;
                    ASTBlock::list_t except_lines;
                    except_lines.push_back(except_ret.cast<ASTNode>());
                    print_block_lines(except_lines, mod, pyc_output, true);
                    cur_indent--;
                    if (!tail_lines.empty()) {
                        end_line(pyc_output);
                        print_block_lines(tail_lines, mod, pyc_output, true);
                    }
                    return;
                }
            }
        }

    }

    print_block_lines(lines, mod, pyc_output, true);
}

void print_formatted_value(PycRef<ASTFormattedValue> formatted_value, PycModule* mod,
                           std::ostream& pyc_output)
{
    pyc_output << "{";
    print_src(formatted_value->val(), mod, pyc_output);

    switch (formatted_value->conversion() & ASTFormattedValue::CONVERSION_MASK) {
    case ASTFormattedValue::NONE:
        break;
    case ASTFormattedValue::STR:
        pyc_output << "!s";
        break;
    case ASTFormattedValue::REPR:
        pyc_output << "!r";
        break;
    case ASTFormattedValue::ASCII:
        pyc_output << "!a";
        break;
    }
    if (formatted_value->conversion() & ASTFormattedValue::HAVE_FMT_SPEC) {
        pyc_output << ":" << formatted_value->format_spec().cast<ASTObject>()->object().cast<PycString>()->value();
    }
    pyc_output << "}";
}

static std::unordered_set<ASTNode *> node_seen;
static std::vector<std::pair<std::string, PycRef<ASTNode>>> name_substitutions;

static bool is_inline_comprehension_name(const PycRef<PycString>& name)
{
    if (name == nullptr)
        return false;

    const char* value = name->value();
    return strcmp(value, "<listcomp>") == 0
        || strcmp(value, "<setcomp>") == 0
        || strcmp(value, "<dictcomp>") == 0
        || strcmp(value, "<genexpr>") == 0;
}

static bool try_print_inline_comprehension_call(PycRef<ASTCall> call, PycModule* mod,
                                                std::ostream& pyc_output)
{
    if (call == nullptr || call->func().type() != ASTNode::NODE_FUNCTION
            || !call->kwparams().empty() || call->hasVar() || call->hasKW()
            || call->pparams().empty()) {
        return false;
    }

    PycRef<ASTFunction> func = call->func().cast<ASTFunction>();
    if (func->code().type() != ASTNode::NODE_OBJECT)
        return false;

    PycRef<PycObject> obj = func->code().cast<ASTObject>()->object();
    if (obj.type() != PycObject::TYPE_CODE)
        return false;

    PycRef<PycCode> code = obj.cast<PycCode>();
    if (!is_inline_comprehension_name(code->name()) || code->argCount() < 1)
        return false;

    name_substitutions.emplace_back(code->getLocal(0)->value(), call->pparams().front());
    inLambda = true;
    print_src(func->code(), mod, pyc_output);
    inLambda = false;
    name_substitutions.pop_back();
    return true;
}

static bool extract_decorated_class(
        const PycRef<ASTNode>& node,
        PycRef<ASTClass>& klass,
        std::list<PycRef<ASTNode>>& decorators)
{
    if (node == nullptr)
        return false;

    PycRef<ASTClass> direct_class = node.try_cast<ASTClass>();
    if (direct_class != nullptr) {
        klass = direct_class;
        return true;
    }

    PycRef<ASTCall> call = node.try_cast<ASTCall>();
    if (call == nullptr || call->hasVar() || call->hasKW()
            || !call->kwparams().empty() || call->pparams().size() != 1) {
        return false;
    }

    if (!extract_decorated_class(call->pparams().front(), klass, decorators))
        return false;

    decorators.push_front(call->func());
    return true;
}

static void print_class_definition(
        const PycRef<ASTNode>& dest,
        const PycRef<ASTClass>& klass,
        const std::list<PycRef<ASTNode>>& decorators,
        PycModule* mod,
        std::ostream& pyc_output)
{
    for (const auto& decorator : decorators) {
        pyc_output << "\n";
        start_line(cur_indent, pyc_output);
        pyc_output << "@";
        print_src(decorator, mod, pyc_output);
    }

    pyc_output << "\n";
    start_line(cur_indent, pyc_output);
    {
        PycRef<ASTNode> body = klass->code().cast<ASTCall>()->func().cast<ASTFunction>()->code();
        emit_line_marker(pyc_output, 'A', body.cast<ASTObject>()->object().cast<PycCode>()->firstLine());
    }
    pyc_output << "class ";
    print_target(dest, mod, pyc_output);

    PycRef<ASTTuple> bases = klass->bases().cast<ASTTuple>();
    const auto& keywords = klass->kwparams();
    if (!bases->values().empty() || !keywords.empty()) {
        pyc_output << "(";
        bool first = true;
        for (const auto& val : bases->values()) {
            if (!first)
                pyc_output << ", ";
            print_src(val, mod, pyc_output);
            first = false;
        }
        for (const auto& kw : keywords) {
            if (!first)
                pyc_output << ", ";
            if (kw.first.type() == ASTNode::NODE_NAME) {
                pyc_output << kw.first.cast<ASTName>()->name()->value();
            } else {
                pyc_output << kw.first.cast<ASTObject>()->object().cast<PycString>()->value();
            }
            pyc_output << " = ";
            print_src(kw.second, mod, pyc_output);
            first = false;
        }
        pyc_output << "):\n";
    } else {
        pyc_output << ":\n";
    }

    printClassDocstring = true;
    PycRef<ASTNode> code = klass->code().cast<ASTCall>()->func().cast<ASTFunction>()->code();
    print_src(code, mod, pyc_output);
}

/* A decorated function shows up as `name = deco(<function name>)`. Printing it
   back that way is not equivalent: the def rebinds the name before the
   decorator expression is evaluated, which breaks idioms like `@prop.setter`,
   and it loses the original bytecode shape. Peel the decorator calls off and
   report them so they can be printed as `@deco` lines instead. */
static bool extract_decorated_function(PycRef<ASTNode>& src,
        const PycRef<ASTNode>& dest, std::list<PycRef<ASTNode>>& decorators)
{
    if (dest == nullptr || dest.type() != ASTNode::NODE_NAME)
        return false;

    PycRef<ASTNode> probe = src;
    while (probe.type() == ASTNode::NODE_CALL) {
        PycRef<ASTCall> call = probe.cast<ASTCall>();
        if (call->pparams().size() != 1 || !call->kwparams().empty())
            return false;
        PycRef<ASTNode> inner = call->pparams().front();
        if (inner.type() != ASTNode::NODE_CALL && inner.type() != ASTNode::NODE_FUNCTION)
            return false;
        decorators.push_back(call->func());
        probe = inner;
    }

    if (decorators.empty() || probe.type() != ASTNode::NODE_FUNCTION)
        return false;

    PycRef<ASTObject> codeObj = probe.cast<ASTFunction>()->code().try_cast<ASTObject>();
    if (codeObj == nullptr)
        return false;
    PycRef<PycCode> fnCode = codeObj->object().try_cast<PycCode>();
    if (fnCode == nullptr || fnCode->name() == nullptr)
        return false;

    /* Only a decorator if the function keeps its own name. */
    if (strcmp(fnCode->name()->value(), dest.cast<ASTName>()->name()->value()) != 0)
        return false;

    src = probe;
    return true;
}

static void print_function_decorators(const std::list<PycRef<ASTNode>>& decorators,
        PycModule* mod, std::ostream& pyc_output)
{
    for (const auto& decorator : decorators) {
        pyc_output << "\n";
        start_line(cur_indent, pyc_output);
        pyc_output << "@";
        print_src(decorator, mod, pyc_output);
    }
}

void print_src(PycRef<ASTNode> node, PycModule* mod, std::ostream& pyc_output)
{
    if (node == NULL) {
        pyc_output << "None";
        cleanBuild = true;
        return;
    }

    if (node_seen.find((ASTNode *)node) != node_seen.end()) {
        fputs("WARNING: Circular reference detected\n", stderr);
        return;
    }
    node_seen.insert((ASTNode *)node);

    if (node->type() == ASTNode::NODE_NAME
            || (node->type() == ASTNode::NODE_OBJECT
                && node.cast<ASTObject>()->object().type() != PycObject::TYPE_CODE)
            /* an empty display is built by its own (first) instruction */
            || (node->type() == ASTNode::NODE_MAP && node.cast<ASTMap>()->values().empty())
            || (node->type() == ASTNode::NODE_LIST && node.cast<ASTList>()->values().empty())
            || (node->type() == ASTNode::NODE_SET && node.cast<ASTSet>()->values().empty())
            || (node->type() == ASTNode::NODE_TUPLE && node.cast<ASTTuple>()->values().empty()))
        emit_line_marker(pyc_output, 'B', node->line());

    switch (node->type()) {
    case ASTNode::NODE_BINARY:
    case ASTNode::NODE_COMPARE:
        {
            PycRef<ASTBinary> bin = node.cast<ASTBinary>();
            if (bin->op() == ASTBinary::BIN_ATTR && bin->left() == nullptr) {
                /* `None.attr` is never real source - the value stack was
                   mis-tracked and the emitted code would crash at runtime. */
                fputs("Warning: missing object for attribute access, emitting None.<attr>\n", stderr);
                cleanBuild = false;
            }
            if (bin->op() == ASTBinary::BIN_ATTR && needs_attr_parens(bin->left())) {
                pyc_output << "(";
                print_src(bin->left(), mod, pyc_output);
                pyc_output << ")";
            } else if (node->type() == ASTNode::NODE_COMPARE
                    && node.cast<ASTCompare>()->chainLink()
                    && bin->left().type() == ASTNode::NODE_COMPARE
                    && bin->left().cast<ASTCompare>()->chainLink()) {
                print_src(bin->left(), mod, pyc_output);
            } else {
                print_ordered(node, bin->left(), mod, pyc_output);
            }
            pyc_output << bin->op_str();
            print_ordered(node, bin->right(), mod, pyc_output);
        }
        break;
    case ASTNode::NODE_UNARY:
        {
            PycRef<ASTUnary> un = node.cast<ASTUnary>();
            pyc_output << un->op_str();
            print_ordered(node, un->operand(), mod, pyc_output);
        }
        break;
    case ASTNode::NODE_CALL:
        {
            PycRef<ASTCall> call = node.cast<ASTCall>();
            if (call->func() == nullptr) {
                fputs("Warning: missing callee, emitting None(...)\n", stderr);
                cleanBuild = false;
            }
            if (try_print_inline_comprehension_call(call, mod, pyc_output))
                break;
            print_postfix_operand(call->func(), mod, pyc_output);
            pyc_output << "(";
            bool first = true;
            for (const auto& param : call->pparams()) {
                if (!first)
                    pyc_output << ", ";
                print_src(param, mod, pyc_output);
                first = false;
            }
            for (const auto& param : call->kwparams()) {
                if (!first)
                    pyc_output << ", ";
                if (param.first == nullptr) {
                    /* `**operand` among the keyword arguments; a call takes
                       any expression there */
                    pyc_output << "**";
                    print_src(param.second, mod, pyc_output);
                    first = false;
                    continue;
                }
                if (param.first.type() == ASTNode::NODE_NAME) {
                    pyc_output << param.first.cast<ASTName>()->name()->value() << " = ";
                } else {
                    PycRef<PycString> str_name = param.first.cast<ASTObject>()->object().cast<PycString>();
                    pyc_output << str_name->value() << " = ";
                }
                print_src(param.second, mod, pyc_output);
                first = false;
            }
            if (call->hasVar()) {
                if (!first)
                    pyc_output << ", ";
                pyc_output << "*";
                print_src(call->var(), mod, pyc_output);
                first = false;
            }
            if (call->hasKW()) {
                if (!first)
                    pyc_output << ", ";
                pyc_output << "**";
                print_src(call->kw(), mod, pyc_output);
                first = false;
            }
            pyc_output << ")";
        }
        break;
    case ASTNode::NODE_DELETE:
        {
            pyc_output << "del ";
            print_src(node.cast<ASTDelete>()->value(), mod, pyc_output);
        }
        break;
    case ASTNode::NODE_EXEC:
        {
            PycRef<ASTExec> exec = node.cast<ASTExec>();
            pyc_output << "exec ";
            print_src(exec->statement(), mod, pyc_output);

            if (exec->globals() != NULL) {
                pyc_output << " in ";
                print_src(exec->globals(), mod, pyc_output);

                if (exec->locals() != NULL
                        && exec->globals() != exec->locals()) {
                    pyc_output << ", ";
                    print_src(exec->locals(), mod, pyc_output);
                }
            }
        }
        break;
    case ASTNode::NODE_FORMATTEDVALUE:
        {
        MarkerMode no_markers(2);
        pyc_output << "f" F_STRING_QUOTE;
        print_formatted_value(node.cast<ASTFormattedValue>(), mod, pyc_output);
        pyc_output << F_STRING_QUOTE;
        }
        break;
    case ASTNode::NODE_JOINEDSTR:
        {
        MarkerMode no_markers(2);
        pyc_output << "f" F_STRING_QUOTE;
        for (const auto& val : node.cast<ASTJoinedStr>()->values()) {
            switch (val.type()) {
            case ASTNode::NODE_FORMATTEDVALUE:
                print_formatted_value(val.cast<ASTFormattedValue>(), mod, pyc_output);
                break;
            case ASTNode::NODE_OBJECT:
                // When printing a piece of the f-string, keep the quote style consistent.
                // This avoids problems when ''' or """ is part of the string.
                print_const(pyc_output, val.cast<ASTObject>()->object(), mod, F_STRING_QUOTE);
                break;
            default:
                fprintf(stderr, "Unsupported node type %d in NODE_JOINEDSTR\n", val.type());
            }
        }
        pyc_output << F_STRING_QUOTE;
        }
        break;
    case ASTNode::NODE_KEYWORD:
        /* (`pass` nodes made while printing have no line; see decompyle) */
        emit_line_marker(pyc_output, 'A', node->line());
        pyc_output << node.cast<ASTKeyword>()->word_str();
        break;
    case ASTNode::NODE_LIST:
        {
            pyc_output << "[";
            bool first = true;
            cur_indent++;
            for (const auto& val : node.cast<ASTList>()->values()) {
                if (first)
                    pyc_output << "\n";
                else
                    pyc_output << ",\n";
                start_line(cur_indent, pyc_output);
                print_src(val, mod, pyc_output);
                first = false;
            }
            cur_indent--;
            pyc_output << "]";
        }
        break;
    case ASTNode::NODE_SET:
        {
            pyc_output << "{";
            bool first = true;
            cur_indent++;
            for (const auto& val : node.cast<ASTSet>()->values()) {
                if (first)
                    pyc_output << "\n";
                else
                    pyc_output << ",\n";
                start_line(cur_indent, pyc_output);
                print_src(val, mod, pyc_output);
                first = false;
            }
            cur_indent--;
            pyc_output << "}";
        }
        break;
    case ASTNode::NODE_STARRED:
        pyc_output << "*";
        print_src(node.cast<ASTStarred>()->value(), mod, pyc_output);
        break;
    case ASTNode::NODE_COMPREHENSION:
        {
            PycRef<ASTComprehension> comp = node.cast<ASTComprehension>();
            PycRef<ASTNode> result = comp->result();
            bool is_set = false;
            bool is_dict = false;

            if (!comp->isGenerator() && result != nullptr) {
                PycRef<ASTSet> set = result.try_cast<ASTSet>();
                if (set != nullptr && set->values().size() == 1) {
                    is_set = true;
                    pyc_output << "{ ";
                    print_src(set->values().front(), mod, pyc_output);
                } else {
                    PycRef<ASTMap> map = result.try_cast<ASTMap>();
                    if (map != nullptr && map->values().size() == 1
                            && map->values().front().first != nullptr) {
                        is_dict = true;
                        pyc_output << "{ ";
                        print_src(map->values().front().first, mod, pyc_output);
                        pyc_output << ": ";
                        print_src(map->values().front().second, mod, pyc_output);
                    }
                }
            }

            if (!is_set && !is_dict) {
                pyc_output << (comp->isGenerator() ? "(" : "[ ");
                print_src(result, mod, pyc_output);
            }

            for (const auto& gen : comp->generators()) {
                pyc_output << " for ";
                print_src(gen->index(), mod, pyc_output);
                pyc_output << " in ";
                print_src(gen->iter(), mod, pyc_output);
                if (gen->condition()) {
                    pyc_output << " if ";
                    print_src(gen->condition(), mod, pyc_output);
                }
            }
            if (comp->isGenerator())
                pyc_output << ")";
            else if (is_set || is_dict)
                pyc_output << " }";
            else
                pyc_output << " ]";
        }
        break;
    case ASTNode::NODE_MAP:
        {
            pyc_output << "{";
            bool first = true;
            cur_indent++;
            for (const auto& val : node.cast<ASTMap>()->values()) {
                if (first)
                    pyc_output << "\n";
                else
                    pyc_output << ",\n";
                start_line(cur_indent, pyc_output);
                if (val.first == nullptr) {
                    /* a dict display's `**` takes only a bitwise-or level
                       expression: `{**(a or b)}` */
                    bool paren = false;
                    if (val.second != nullptr) {
                        switch (val.second.type()) {
                        case ASTNode::NODE_COMPARE: case ASTNode::NODE_TERNARY:
                        case ASTNode::NODE_FUNCTION:
                            paren = true;
                            break;
                        case ASTNode::NODE_BINARY: {
                            int op = val.second.cast<ASTBinary>()->op();
                            paren = op == ASTBinary::BIN_LOG_AND || op == ASTBinary::BIN_LOG_OR;
                            break;
                        }
                        case ASTNode::NODE_UNARY:
                            paren = val.second.cast<ASTUnary>()->op() == ASTUnary::UN_NOT;
                            break;
                        default:
                            break;
                        }
                    }
                    pyc_output << (paren ? "**(" : "**");
                    print_src(val.second, mod, pyc_output);
                    if (paren)
                        pyc_output << ")";
                } else {
                    print_src(val.first, mod, pyc_output);
                    pyc_output << ": ";
                    print_src(val.second, mod, pyc_output);
                }
                first = false;
            }
            cur_indent--;
            pyc_output << " }";
        }
        break;
    case ASTNode::NODE_CONST_MAP:
        {
            PycRef<ASTConstMap> const_map = node.cast<ASTConstMap>();
            PycTuple::value_t keys = const_map->keys().cast<ASTObject>()->object().cast<PycTuple>()->values();
            ASTConstMap::values_t values = const_map->values();

            auto map = new ASTMap;
            for (const auto& key : keys) {
                // Values are pushed onto the stack in reverse order.
                PycRef<ASTNode> value = values.back();
                values.pop_back();

                map->add(new ASTObject(key), value);
            }

            print_src(map, mod, pyc_output);
        }
        break;
    case ASTNode::NODE_LOADBUILDCLASS:
        pyc_output << "__build_class__";
        break;
    case ASTNode::NODE_NAME:
        {
            const char* name = node.cast<ASTName>()->name()->value();
            bool substituted = false;
            for (auto it = name_substitutions.rbegin(); it != name_substitutions.rend(); ++it) {
                if (it->first == name) {
                    print_src(it->second, mod, pyc_output);
                    substituted = true;
                    break;
                }
            }
            if (!substituted)
                pyc_output << name;
        }
        break;
    case ASTNode::NODE_NODELIST:
        {
            cur_indent++;
            const auto& lines = node.cast<ASTNodeList>()->nodes();
            for (auto ln = lines.cbegin(); ln != lines.cend();) {
                if ((*ln).type() != ASTNode::NODE_NODELIST) {
                    start_line(cur_indent, pyc_output);
                }
                if (!try_print_collapsed_compare_chain(ln, lines, mod, pyc_output))
                    print_src(*ln, mod, pyc_output);
                end_line(pyc_output);
                ++ln;
            }
            cur_indent--;
        }
        break;
    case ASTNode::NODE_BLOCK:
        {
            PycRef<ASTBlock> blk = node.cast<ASTBlock>();
            if (blk->blktype() == ASTBlock::BLK_ELSE && blk->size() == 0)
                break;

            /* try: (try: A except: B [else: C]) finally: D, the inner try
               being the whole body, is written as one statement. */
            if (blk->blktype() == ASTBlock::BLK_CONTAINER && blk->size() >= 2) {
                std::vector<PycRef<ASTNode>> parts(blk->nodes().begin(), blk->nodes().end());
                PycRef<ASTBlock> body = parts.front().try_cast<ASTBlock>();
                PycRef<ASTBlock> fin = parts[1].try_cast<ASTBlock>();
                if (body != nullptr && fin != nullptr && parts.size() == 2
                        && body->blktype() == ASTBlock::BLK_TRY
                        && fin->blktype() == ASTBlock::BLK_FINALLY && body->size() == 1) {
                    PycRef<ASTBlock> inner = body->nodes().front().try_cast<ASTBlock>();
                    bool plain = inner != nullptr && inner->blktype() == ASTBlock::BLK_CONTAINER
                              && inner->size() >= 2;
                    if (plain) {
                        for (const auto& n : inner->nodes()) {
                            PycRef<ASTBlock> b = n.try_cast<ASTBlock>();
                            if (b == nullptr || b->blktype() == ASTBlock::BLK_FINALLY)
                                plain = false;
                        }
                    }
                    if (plain) {
                        blk->removeLast();
                        blk->removeLast();
                        for (const auto& n : inner->nodes())
                            blk->append(n);
                        blk->append(fin.cast<ASTNode>());
                    }
                }
            }

            if (blk->blktype() == ASTBlock::BLK_CONTAINER
                    || blk->blktype() == ASTBlock::BLK_MAIN) {
                end_line(pyc_output);
                print_block(blk, mod, pyc_output);
                end_line(pyc_output);
                break;
            }

            switch (blk->blktype()) {
            case ASTBlock::BLK_IF: case ASTBlock::BLK_ELIF: case ASTBlock::BLK_WHILE:
            case ASTBlock::BLK_FOR: case ASTBlock::BLK_ASYNCFOR: case ASTBlock::BLK_TRY:
            case ASTBlock::BLK_WITH: case ASTBlock::BLK_EXCEPT:
                emit_line_marker(pyc_output, 'A', blk->line());
                break;
            default:
                break;
            }
            pyc_output << blk->type_str();
            if (blk->blktype() == ASTBlock::BLK_IF
                    || blk->blktype() == ASTBlock::BLK_ELIF
                    || blk->blktype() == ASTBlock::BLK_WHILE) {
                PycRef<ASTNode> cond = blk.cast<ASTCondBlock>()->cond();
                if (blk->blktype() == ASTBlock::BLK_WHILE && cond == nullptr) {
                    pyc_output << " True";
                } else {
                    if (blk.cast<ASTCondBlock>()->negative()) {
                        pyc_output << " not ";
                        print_negated_condition(cond, mod, pyc_output);
                    } else {
                        pyc_output << " ";
                        print_src(cond, mod, pyc_output);
                    }
                }
            } else if (blk->blktype() == ASTBlock::BLK_FOR || blk->blktype() == ASTBlock::BLK_ASYNCFOR) {
                pyc_output << " ";
                print_target(blk.cast<ASTIterBlock>()->index(), mod, pyc_output);
                pyc_output << " in ";
                print_src(blk.cast<ASTIterBlock>()->iter(), mod, pyc_output);
            } else if (blk->blktype() == ASTBlock::BLK_EXCEPT &&
                    blk.cast<ASTCondBlock>()->cond() != NULL) {
                pyc_output << " ";
                print_src(blk.cast<ASTCondBlock>()->cond(), mod, pyc_output);
                PycRef<ASTName> alias = normalize_except_block(blk, mod).alias;
                if (alias != nullptr) {
                    pyc_output << " as ";
                    print_target(alias.cast<ASTNode>(), mod, pyc_output);
                }
            } else if (blk->blktype() == ASTBlock::BLK_WITH) {
                pyc_output << " ";
                print_src(blk.cast<ASTWithBlock>()->expr(), mod, pyc_output);
                PycRef<ASTNode> var = blk.try_cast<ASTWithBlock>()->var();
                if (var != NULL) {
                    pyc_output << " as ";
                    print_target(var, mod, pyc_output);
                }
            }
            pyc_output << ":\n";

            cur_indent++;
            print_block(blk, mod, pyc_output);
            cur_indent--;
        }
        break;
    case ASTNode::NODE_OBJECT:
        {
            PycRef<PycObject> obj = node.cast<ASTObject>()->object();
            const std::vector<int>& leaf_lines = node.cast<ASTObject>()->leafLines();
            if (obj.type() == PycObject::TYPE_CODE) {
                PycRef<PycCode> code = obj.cast<PycCode>();
                decompyle(code, mod, pyc_output);
            } else if (!leaf_lines.empty() && g_line_markers) {
                size_t li = 0;
                print_const_tuple_lines(pyc_output, obj, mod, leaf_lines, li);
            } else {
                print_const(pyc_output, obj, mod);
            }
        }
        break;
    case ASTNode::NODE_PRINT:
        {
            pyc_output << "print ";
            bool first = true;
            if (node.cast<ASTPrint>()->stream() != nullptr) {
                pyc_output << ">>";
                print_src(node.cast<ASTPrint>()->stream(), mod, pyc_output);
                first = false;
            }

            for (const auto& val : node.cast<ASTPrint>()->values()) {
                if (!first)
                    pyc_output << ", ";
                print_src(val, mod, pyc_output);
                first = false;
            }
            if (!node.cast<ASTPrint>()->eol())
                pyc_output << ",";
        }
        break;
    case ASTNode::NODE_RAISE:
        {
            PycRef<ASTRaise> raise = node.cast<ASTRaise>();
            emit_line_marker(pyc_output, 'A', node->line());
            pyc_output << "raise";
            const auto& params = raise->params();
            if (!params.empty()) {
                pyc_output << " ";
                if (mod->verCompare(3, 0) >= 0 && params.size() == 2) {
                    auto it = params.cbegin();
                    print_src(*it++, mod, pyc_output);
                    pyc_output << " from ";
                    print_src(*it, mod, pyc_output);
                } else {
                    bool first = true;
                    for (const auto& param : params) {
                        if (!first)
                            pyc_output << ", ";
                        print_src(param, mod, pyc_output);
                        first = false;
                    }
                }
            }
        }
        break;
    case ASTNode::NODE_RETURN:
        {
            PycRef<ASTReturn> ret = node.cast<ASTReturn>();
            PycRef<ASTNode> value = ret->value();
            if (ret->asExpression()) {
                if (value.type() == ASTNode::NODE_AWAITABLE) {
                    pyc_output << "await ";
                    print_src(value.cast<ASTAwaitable>()->expression(), mod, pyc_output);
                } else {
                    pyc_output << "(yield from ";
                    print_src(value, mod, pyc_output);
                    pyc_output << ")";
                }
                break;
            }
            if (!inLambda) {
                emit_line_marker(pyc_output, 'A', node->line());
                switch (ret->rettype()) {
                case ASTReturn::RETURN:
                    pyc_output << "return ";
                    break;
                case ASTReturn::YIELD:
                    pyc_output << "yield ";
                    break;
                case ASTReturn::YIELD_FROM:
                    if (value.type() == ASTNode::NODE_AWAITABLE) {
                        pyc_output << "await ";
                        value = value.cast<ASTAwaitable>()->expression();
                    } else {
                        pyc_output << "yield from ";
                    }
                    break;
                }
            }
            print_src(value, mod, pyc_output);
        }
        break;
    case ASTNode::NODE_SLICE:
        {
            PycRef<ASTSlice> slice = node.cast<ASTSlice>();

            if (slice->op() & ASTSlice::SLICE1) {
                print_src(slice->left(), mod, pyc_output);
            }
            pyc_output << ":";
            if (slice->op() & ASTSlice::SLICE2) {
                print_src(slice->right(), mod, pyc_output);
            }
        }
        break;
    case ASTNode::NODE_IMPORT:
        {
            PycRef<ASTImport> import = node.cast<ASTImport>();
            if (import->stores().size()) {
                ASTImport::list_t stores = import->stores();
                bool has_module_name = true;

                pyc_output << "from ";
                for (int i = 0; i < import->level(); ++i)
                    pyc_output << ".";
                if (import->name().type() == ASTNode::NODE_IMPORT) {
                    print_src(import->name().cast<ASTImport>()->name(), mod, pyc_output);
                } else {
                    if (import->name().type() == ASTNode::NODE_NAME
                            && strlen(import->name().cast<ASTName>()->name()->value()) == 0) {
                        has_module_name = false;
                    }
                    if (has_module_name) {
                        print_src(import->name(), mod, pyc_output);
                    }
                }
                if (!has_module_name && import->level() == 0) {
                    print_src(import->name(), mod, pyc_output);
                }
                pyc_output << " import ";

                if (stores.size() == 1) {
                    auto src = stores.front()->src();
                    auto dest = stores.front()->dest();
                    print_src(src, mod, pyc_output);

                    if (src.cast<ASTName>()->name()->value() != dest.cast<ASTName>()->name()->value()) {
                        pyc_output << " as ";
                        print_src(dest, mod, pyc_output);
                    }
                } else {
                    bool first = true;
                    for (const auto& st : stores) {
                        if (!first)
                            pyc_output << ", ";
                        print_src(st->src(), mod, pyc_output);
                        first = false;

                        if (st->src().cast<ASTName>()->name()->value() != st->dest().cast<ASTName>()->name()->value()) {
                            pyc_output << " as ";
                            print_src(st->dest(), mod, pyc_output);
                        }
                    }
                }
            } else {
                pyc_output << "import ";
                print_src(import->name(), mod, pyc_output);
            }
        }
        break;
    case ASTNode::NODE_FUNCTION:
        {
            /* Actual named functions are NODE_STORE with a name */
            PycRef<ASTNode> code = node.cast<ASTFunction>()->code();
            PycRef<PycCode> code_src = code.cast<ASTObject>()->object().cast<PycCode>();
            /* co_firstlineno of a lambda is the line of its `lambda` */
            emit_line_marker(pyc_output, 'B', code_src->firstLine());
            pyc_output << "(lambda ";
            ASTFunction::defarg_t defargs = node.cast<ASTFunction>()->defargs();
            ASTFunction::defarg_t kwdefargs = node.cast<ASTFunction>()->kwdefargs();
            auto da = defargs.cbegin();
            int narg = 0;
            for (int i=0; i<code_src->argCount(); i++) {
                if (narg)
                    pyc_output << ", ";
                pyc_output << code_src->getLocal(narg++)->value();
                if ((code_src->argCount() - i) <= (int)defargs.size()) {
                    pyc_output << " = ";
                    print_src(*da++, mod, pyc_output);
                }
            }
            int kwonly_start = code_src->argCount();
            int vararg_index = code_src->argCount() + code_src->kwOnlyArgCount();
            int varkw_index = vararg_index + ((code_src->flags() & PycCode::CO_VARARGS) ? 1 : 0);
            if (code_src->flags() & PycCode::CO_VARARGS) {
                if (narg)
                    pyc_output << ", ";
                pyc_output << "*" << code_src->getLocal(vararg_index)->value();
                narg++;
            } else if (code_src->kwOnlyArgCount() != 0) {
                pyc_output << (narg == 0 ? "*" : ", *");
            }
            da = kwdefargs.cbegin();
            if (code_src->kwOnlyArgCount() != 0) {
                for (int i = 0; i < code_src->kwOnlyArgCount(); i++) {
                    pyc_output << ", ";
                    pyc_output << code_src->getLocal(kwonly_start + i)->value();
                    narg++;
                    if ((code_src->kwOnlyArgCount() - i) <= (int)kwdefargs.size()) {
                        pyc_output << " = ";
                        print_src(*da++, mod, pyc_output);
                    }
                }
            }
            if (code_src->flags() & PycCode::CO_VARKEYWORDS) {
                if (narg)
                    pyc_output << ", ";
                pyc_output << "**" << code_src->getLocal(varkw_index)->value();
            }
            pyc_output << ": ";

            inLambda = true;
            print_src(code, mod, pyc_output);
            inLambda = false;

            pyc_output << ")";
        }
        break;
    case ASTNode::NODE_STORE:
        {
            PycRef<ASTNode> src = node.cast<ASTStore>()->src();
            PycRef<ASTNode> dest = node.cast<ASTStore>()->dest();
            PycRef<ASTClass> klass;
            std::list<PycRef<ASTNode>> decorators;
            std::list<PycRef<ASTNode>> fnDecorators;
            extract_decorated_function(src, dest, fnDecorators);
            if (extract_decorated_class(src, klass, decorators)) {
                print_class_definition(dest, klass, decorators, mod, pyc_output);
            } else if (src.type() == ASTNode::NODE_FUNCTION) {
                print_function_decorators(fnDecorators, mod, pyc_output);
                PycRef<ASTNode> code = src.cast<ASTFunction>()->code();
                PycRef<PycCode> code_src = code.cast<ASTObject>()->object().cast<PycCode>();
                bool isLambda = false;

                if (strcmp(code_src->name()->value(), "<lambda>") == 0) {
                    pyc_output << "\n";
                    start_line(cur_indent, pyc_output);
                    print_target(dest, mod, pyc_output);
                    pyc_output << " = ";
                    emit_line_marker(pyc_output, 'B', code_src->firstLine());
                    pyc_output << "lambda ";
                    isLambda = true;
                } else {
                    pyc_output << "\n";
                    start_line(cur_indent, pyc_output);
                    emit_line_marker(pyc_output, 'A', code_src->firstLine());
                    if (code_src->flags() & PycCode::CO_COROUTINE)
                        pyc_output << "async ";
                    pyc_output << "def ";
                    print_target(dest, mod, pyc_output);
                    pyc_output << "(";
                }

                ASTFunction::defarg_t defargs = src.cast<ASTFunction>()->defargs();
                ASTFunction::defarg_t kwdefargs = src.cast<ASTFunction>()->kwdefargs();
                const ASTFunction::annot_t& annots = src.cast<ASTFunction>()->annotations();
                auto print_annot = [&](const char* name) {
                    auto an = annots.find(name);
                    if (an != annots.end()) {
                        pyc_output << ": ";
                        print_src(an->second, mod, pyc_output);
                    }
                };
                auto da = defargs.cbegin();
                int narg = 0;
                for (int i = 0; i < code_src->argCount(); ++i) {
                    if (narg)
                        pyc_output << ", ";
                    pyc_output << code_src->getLocal(narg)->value();
                    print_annot(code_src->getLocal(narg)->value());
                    narg++;
                    if ((code_src->argCount() - i) <= (int)defargs.size()) {
                        pyc_output << " = ";
                        print_src(*da++, mod, pyc_output);
                    }
                }
                int kwonly_start = code_src->argCount();
                int vararg_index = code_src->argCount() + code_src->kwOnlyArgCount();
                int varkw_index = vararg_index + ((code_src->flags() & PycCode::CO_VARARGS) ? 1 : 0);
                if (code_src->flags() & PycCode::CO_VARARGS) {
                    if (narg)
                        pyc_output << ", ";
                    pyc_output << "*" << code_src->getLocal(vararg_index)->value();
                    print_annot(code_src->getLocal(vararg_index)->value());
                    narg++;
                } else if (code_src->kwOnlyArgCount() != 0) {
                    pyc_output << (narg == 0 ? "*" : ", *");
                }
                da = kwdefargs.cbegin();
                if (code_src->kwOnlyArgCount() != 0) {
                    for (int i = 0; i < code_src->kwOnlyArgCount(); ++i) {
                        pyc_output << ", ";
                        pyc_output << code_src->getLocal(kwonly_start + i)->value();
                        print_annot(code_src->getLocal(kwonly_start + i)->value());
                        narg++;
                        if ((code_src->kwOnlyArgCount() - i) <= (int)kwdefargs.size()) {
                            pyc_output << " = ";
                            print_src(*da++, mod, pyc_output);
                        }
                    }
                }
                if (code_src->flags() & PycCode::CO_VARKEYWORDS) {
                    if (narg)
                        pyc_output << ", ";
                    pyc_output << "**" << code_src->getLocal(varkw_index)->value();
                    print_annot(code_src->getLocal(varkw_index)->value());
                }

                if (isLambda) {
                    pyc_output << ": ";
                } else {
                    pyc_output << ")";
                    {
                        auto ret = annots.find("return");
                        if (ret != annots.end()) {
                            pyc_output << " -> ";
                            print_src(ret->second, mod, pyc_output);
                        }
                    }
                    pyc_output << ":\n";
                    printDocstringAndGlobals = true;
                }

                bool preLambda = inLambda;
                inLambda |= isLambda;

                print_src(code, mod, pyc_output);

                inLambda = preLambda;
            } else if (src.type() == ASTNode::NODE_IMPORT) {
                PycRef<ASTImport> import = src.cast<ASTImport>();
                if (import->fromlist() != NULL) {
                    PycRef<PycObject> fromlist = import->fromlist().cast<ASTObject>()->object();
                    if (fromlist != Pyc_None) {
                        pyc_output << "from ";
                        for (int i = 0; i < import->level(); ++i)
                            pyc_output << ".";
                        if (import->name().type() == ASTNode::NODE_IMPORT)
                            print_src(import->name().cast<ASTImport>()->name(), mod, pyc_output);
                        else
                            print_src(import->name(), mod, pyc_output);
                        pyc_output << " import ";
                        if (fromlist.type() == PycObject::TYPE_TUPLE ||
                                fromlist.type() == PycObject::TYPE_SMALL_TUPLE) {
                            bool first = true;
                            for (const auto& val : fromlist.cast<PycTuple>()->values()) {
                                if (!first)
                                    pyc_output << ", ";
                                pyc_output << val.cast<PycString>()->value();
                                first = false;
                            }
                        } else {
                            pyc_output << fromlist.cast<PycString>()->value();
                        }
                    } else {
                        pyc_output << "import ";
                        print_src(import->name(), mod, pyc_output);
                    }
                } else {
                    pyc_output << "import ";
                    PycRef<ASTNode> import_name = import->name();
                    print_src(import_name, mod, pyc_output);
                    if (!is_default_dotted_import_binding(import, dest)
                            && !dest.cast<ASTName>()->name()->isEqual(import_name.cast<ASTName>()->name().cast<PycObject>())) {
                        pyc_output << " as ";
                        print_target(dest, mod, pyc_output);
                    }
                }
            } else if (src.type() == ASTNode::NODE_BINARY
                    && src.cast<ASTBinary>()->is_inplace()) {
                print_src(src, mod, pyc_output);
            } else {
                print_target(dest, mod, pyc_output);
                pyc_output << " = ";
                print_src(src, mod, pyc_output);
            }
        }
        break;
    case ASTNode::NODE_CHAINSTORE:
        {
            for (auto& dest : node.cast<ASTChainStore>()->nodes()) {
                print_target(dest, mod, pyc_output);
                pyc_output << " = ";
            }
            print_src(node.cast<ASTChainStore>()->src(), mod, pyc_output);
        }
        break;
    case ASTNode::NODE_SUBSCR:
        {
            print_postfix_operand(node.cast<ASTSubscr>()->name(), mod, pyc_output);
            pyc_output << "[";
            print_src(node.cast<ASTSubscr>()->key(), mod, pyc_output);
            pyc_output << "]";
        }
        break;
    case ASTNode::NODE_CONVERT:
        {
            pyc_output << "`";
            print_src(node.cast<ASTConvert>()->name(), mod, pyc_output);
            pyc_output << "`";
        }
        break;
    case ASTNode::NODE_TUPLE:
        {
            PycRef<ASTTuple> tuple = node.cast<ASTTuple>();
            ASTTuple::value_t values = tuple->values();
            if (tuple->requireParens())
                pyc_output << "(";
            bool first = true;
            for (const auto& val : values) {
                if (!first)
                    pyc_output << ", ";
                print_src(val, mod, pyc_output);
                first = false;
            }
            if (values.size() == 1)
                pyc_output << ',';
            if (tuple->requireParens())
                pyc_output << ')';
        }
        break;
    case ASTNode::NODE_ANNOTATED_VAR:
        {
            PycRef<ASTAnnotatedVar> annotated_var = node.cast<ASTAnnotatedVar>();
            PycRef<ASTObject> name = annotated_var->name().cast<ASTObject>();
            PycRef<ASTNode> annotation = annotated_var->annotation();

            pyc_output << name->object().cast<PycString>()->value();
            pyc_output << ": ";
            print_src(annotation, mod, pyc_output);
        }
        break;
    case ASTNode::NODE_TERNARY:
        {
            /* parenthesis might be needed
             * 
             * when if-expr is part of numerical expression, ternary has the LOWEST precedence
             *     print(a + b if False else c)
             * output is c, not a+c (a+b is calculated first)
             * 
             * but, let's not add parenthesis - to keep the source as close to original as possible in most cases
             */
            PycRef<ASTTernary> ternary = node.cast<ASTTernary>();
            /* The conditional expression is right-associative: a ternary (or
               lambda) in the true arm or the condition must be parenthesized,
               or `(a if c2 else b) if c1 else d` reads as
               `a if c2 else (b if c1 else d)`.  The else arm needs none. */
            auto print_arm = [&](const PycRef<ASTNode>& e) {
                bool paren = e.type() == ASTNode::NODE_TERNARY
                          || e.type() == ASTNode::NODE_FUNCTION;
                if (paren)
                    pyc_output << "(";
                print_src(e, mod, pyc_output);
                if (paren)
                    pyc_output << ")";
            };
            print_arm(ternary->if_expr());
            const auto if_block = ternary->if_block().cast<ASTCondBlock>();
            pyc_output << " if ";
            if (if_block->negative()) {
                pyc_output << "not ";
                print_negated_condition(if_block->cond(), mod, pyc_output);
            } else {
                print_arm(if_block->cond());
            }
            pyc_output << " else ";
            print_src(ternary->else_expr(), mod, pyc_output);
            //pyc_output << ")";
        }
        break;
    default:
        pyc_output << "<NODE:" << node->type() << ">";
        fprintf(stderr, "Unsupported Node type: %d\n", node->type());
        cleanBuild = false;
        node_seen.erase((ASTNode *)node);
        return;
    }

    cleanBuild = true;
    node_seen.erase((ASTNode *)node);
}

bool print_docstring(PycRef<PycObject> obj, int indent, PycModule* mod,
                     std::ostream& pyc_output)
{
    // docstrings are translated from the bytecode __doc__ = 'string' to simply '''string'''
    auto doc = obj.try_cast<PycString>();
    if (doc != nullptr) {
        start_line(indent, pyc_output);
        doc->print(pyc_output, mod, true);
        pyc_output << "\n";
        return true;
    }
    return false;
}

static std::unordered_set<PycCode *> code_seen;

static bool is_name_node(const PycRef<ASTNode>& node, const char* name)
{
    return node != nullptr
        && node->type() == ASTNode::NODE_NAME
        && strcmp(node.cast<ASTName>()->name()->value(), name) == 0;
}

static bool is_classcell_cleanup_assignment(const PycRef<ASTNode>& node)
{
    if (node == nullptr)
        return false;

    PycRef<ASTStore> store = node.try_cast<ASTStore>();
    if (store != nullptr) {
        return is_name_node(store->src(), "__class__")
            && is_name_node(store->dest(), "__classcell__");
    }

    PycRef<ASTChainStore> chain = node.try_cast<ASTChainStore>();
    if (chain == nullptr || chain->nodes().size() != 1)
        return false;

    return is_name_node(chain->nodes().front(), "__classcell__")
        && is_name_node(chain->src(), "__class__");
}

static bool is_classcell_cleanup_store(const PycRef<ASTNode>& node)
{
    return is_classcell_cleanup_assignment(node);
}

static bool is_classcell_cleanup_return(const PycRef<ASTNode>& node)
{
    PycRef<ASTReturn> ret = node.try_cast<ASTReturn>();
    if (ret == nullptr)
        return false;

    return is_classcell_cleanup_assignment(ret->value());
}

/* Does the code end in `RETURN_VALUE; LOAD_CONST None; RETURN_VALUE` where
   the last two are dead - nothing jumps there and they have no line? */
static bool has_dead_return_tail(PycRef<PycCode> code, PycModule* mod)
{
    struct Ins { int pos, op, arg, next; };
    std::vector<Ins> ins;
    std::set<int> targets;
    PycBuffer src(code->code()->value(), code->code()->length());
    int pos = 0;
    while (!src.atEof()) {
        Ins s;
        s.pos = pos;
        bc_next(src, mod, s.op, s.arg, pos);
        s.next = pos;
        ins.push_back(s);
        switch (s.op) {
        case Pyc::JUMP_ABSOLUTE_A: case Pyc::CONTINUE_LOOP_A:
        case Pyc::POP_JUMP_IF_FALSE_A: case Pyc::POP_JUMP_IF_TRUE_A:
        case Pyc::JUMP_IF_FALSE_OR_POP_A: case Pyc::JUMP_IF_TRUE_OR_POP_A:
            targets.insert(s.arg);
            break;
        case Pyc::JUMP_FORWARD_A: case Pyc::FOR_ITER_A: case Pyc::SETUP_LOOP_A:
        case Pyc::SETUP_EXCEPT_A: case Pyc::SETUP_FINALLY_A: case Pyc::SETUP_WITH_A:
        case Pyc::SETUP_ASYNC_WITH_A:
            targets.insert(s.next + s.arg);
            break;
        default:
            break;
        }
    }
    const size_t n = ins.size();
    if (n < 3 || ins[n - 1].op != Pyc::RETURN_VALUE || ins[n - 3].op != Pyc::RETURN_VALUE
            || ins[n - 2].op != Pyc::LOAD_CONST_A)
        return false;
    PycRef<PycObject> c = code->getConst(ins[n - 2].arg);
    if (c == nullptr || c->type() != PycObject::TYPE_NONE)
        return false;
    return !targets.count(ins[n - 2].pos) && !targets.count(ins[n - 1].pos)
            && !code->startsLine(ins[n - 2].pos, mod);
}

/* The innermost if/elif closing the statement before the last one in
   `list`, if its body is empty (it will print as `pass`). */
static PycRef<ASTBlock> trailing_empty_if(const PycRef<ASTNodeList>& list)
{
    if (list->nodes().size() < 2)
        return nullptr;
    PycRef<ASTNode> node = *std::prev(list->nodes().end(), 2);
    for (;;) {
        PycRef<ASTBlock> b = node.try_cast<ASTBlock>();
        if (b == nullptr || (b->blktype() != ASTBlock::BLK_IF
                             && b->blktype() != ASTBlock::BLK_ELIF))
            return nullptr;
        if (b->size() == 0)
            return b;
        node = b->nodes().back();
    }
}


void decompyle(PycRef<PycCode> code, PycModule* mod, std::ostream& pyc_output)
{
    if (code_seen.find((PycCode *)code) != code_seen.end()) {
        fputs("WARNING: Circular reference detected\n", stderr);
        return;
    }
    code_seen.insert((PycCode *)code);

    PycRef<ASTNode> source = BuildFromCode(code, mod);

    PycRef<ASTNodeList> clean = source.cast<ASTNodeList>();
    if (cleanBuild) {
        // The Python compiler adds some stuff that we don't really care
        // about, and would add extra code for re-compilation anyway.
        // We strip these lines out here, and then add a "pass" statement
        // if the cleaned up code is empty
        if (clean->nodes().front().type() == ASTNode::NODE_STORE) {
            PycRef<ASTStore> store = clean->nodes().front().cast<ASTStore>();
            if (store->src().type() == ASTNode::NODE_NAME
                    && store->dest().type() == ASTNode::NODE_NAME) {
                PycRef<ASTName> src = store->src().cast<ASTName>();
                PycRef<ASTName> dest = store->dest().cast<ASTName>();
                if (src->name()->isEqual("__name__")
                        && dest->name()->isEqual("__module__")) {
                    // __module__ = __name__
                    // Automatically added by Python 2.2.1 and later
                    clean->removeFirst();
                }
            }
        }
        if (clean->nodes().front().type() == ASTNode::NODE_STORE) {
            PycRef<ASTStore> store = clean->nodes().front().cast<ASTStore>();
            if (store->src().type() == ASTNode::NODE_OBJECT
                    && store->dest().type() == ASTNode::NODE_NAME) {
                PycRef<ASTObject> src = store->src().cast<ASTObject>();
                PycRef<PycString> srcString = src->object().try_cast<PycString>();
                PycRef<ASTName> dest = store->dest().cast<ASTName>();
                if (dest->name()->isEqual("__qualname__")) {
                    // __qualname__ = '<Class Name>'
                    // Automatically added by Python 3.3 and later
                    clean->removeFirst();
                }
            }
        }

        // Class and module docstrings may only appear at the beginning of their source
        if (printClassDocstring && clean->nodes().front().type() == ASTNode::NODE_STORE) {
            PycRef<ASTStore> store = clean->nodes().front().cast<ASTStore>();
            if (store->dest().type() == ASTNode::NODE_NAME &&
                    store->dest().cast<ASTName>()->name()->isEqual("__doc__") &&
                    store->src().type() == ASTNode::NODE_OBJECT) {
                if (print_docstring(store->src().cast<ASTObject>()->object(),
                        cur_indent + (code->name()->isEqual("<module>") ? 0 : 1), mod, pyc_output))
                    clean->removeFirst();
            }
        }
        while (clean->nodes().size() > 0) {
            PycRef<ASTNode> last = clean->nodes().back();
            if (is_classcell_cleanup_store(last) || is_classcell_cleanup_return(last)) {
                clean->removeLast();
                continue;
            }

            PycRef<ASTReturn> ret = last.try_cast<ASTReturn>();
            if (ret != nullptr) {
                PycRef<ASTObject> retObj = ret->value().try_cast<ASTObject>();
                /* The compiler's own `return None` carries no line number; one
                   that starts a line in co_lnotab was written in the source. */
                if (ret->value() == NULL && ret->rettype() == ASTReturn::RETURN
                        && ret->pos() >= 2) {
                    /* LOAD_CONST None pushes NULL; find it right before the
                       RETURN_VALUE (3.6 - 3.9 wordcode, maybe EXTENDED_ARG'd) */
                    const unsigned char* bc = (const unsigned char*)code->code()->value();
                    int p = ret->pos() - 2;
                    if (p >= 2 && bc[p - 2] == 144 /* EXTENDED_ARG */)
                        p -= 2;
                    if (p > 0 && code->startsLine(p, mod)) {
                        /* A line of its own: the source's `return`, or - when
                           the last statement compiles to nothing (`pass`) -
                           that statement's line handed on to the implicit
                           return.  `return` is only legal in functions.
                           After an if with an empty body it is that body's
                           `pass` (which emits no code, so its line only
                           decides where the implicit return says it is). */
                        PycRef<ASTBlock> empty_if = trailing_empty_if(clean);
                        if (empty_if != nullptr) {
                            PycRef<ASTNode> pass = new ASTKeyword(ASTKeyword::KW_PASS);
                            pass->setLine(code->lineForOffset(p, mod));
                            empty_if->append(pass);
                            clean->removeLast();
                            break;
                        }
                        if (code->flags() & PycCode::CO_NEWLOCALS)
                            break;
                        PycRef<ASTNode> pass = new ASTKeyword(ASTKeyword::KW_PASS);
                        pass->setLine(code->lineForOffset(p, mod));
                        clean->removeLast();
                        clean->append(pass);
                        break;
                    }
                }
                if (ret->value() == NULL || ret->value().type() == ASTNode::NODE_LOCALS ||
                        (retObj && retObj->object().type() == PycObject::TYPE_NONE)) {
                    clean->removeLast();  // Always an extraneous return statement
                    continue;
                }
            }
            break;
        }
    }
    /* (3.6) An if/else ending the function with every branch returning:
       the jump over the else follows a return, so peephole drops it, but
       where it went - the implicit `return None` - is a block of its own and
       stays, dead.  Without the `else` the recompiled code loses that tail.
       After an if whose body ends in a return, the code is the same with or
       without the `else` otherwise, so put it back around everything after
       the last such if. */
    if (mod->verCompare(3, 6) == 0 && (code->flags() & PycCode::CO_NEWLOCALS)
            && has_dead_return_tail(code, mod))
        wrap_else_after_returning_if(clean);
    if (printClassDocstring)
        printClassDocstring = false;
    // This is outside the clean check so a source block will always
    // be compilable, even if decompylation failed.
    if (code->name() != nullptr && code->name()->isEqual("<lambda>"))
        rewrite_lambda_blocks(clean);
    /* A module that is nothing but a `pass` (or a docstring-less `...`
       statement that compiles away) on some later line: its implicit return
       carries that line. */
    if (clean->nodes().size() == 0 && code.isIdent(mod->code())
            && code->startsLine(0, mod) && code->lineForOffset(0, mod) > code->firstLine()) {
        PycRef<ASTNode> pass = new ASTKeyword(ASTKeyword::KW_PASS);
        pass->setLine(code->lineForOffset(0, mod));
        clean->append(pass);
    }
    if (clean->nodes().size() == 0 && !code.isIdent(mod->code())) {
        if (code->name() != nullptr && code->name()->isEqual("<lambda>")) {
            clean->append(new ASTObject(Pyc_None));
        } else {
            /* The implicit return takes the line of the statement before it,
               i.e. of the `pass` we are putting back (`def f(): pass` on one
               line leaves co_lnotab empty). */
            PycRef<ASTNode> pass = new ASTKeyword(ASTKeyword::KW_PASS);
            pass->setLine(code->lineForOffset(0, mod));
            clean->append(pass);
        }
    }

    bool part1clean = cleanBuild;

    if (printDocstringAndGlobals) {
        if (code->consts()->size())
            print_docstring(code->getConst(0), cur_indent + 1, mod, pyc_output);

        PycCode::globals_t globs = code->getGlobals();
        if (globs.size()) {
            start_line(cur_indent + 1, pyc_output);
            pyc_output << "global ";
            bool first = true;
            for (const auto& glob : globs) {
                if (!first)
                    pyc_output << ", ";
                pyc_output << glob->value();
                first = false;
            }
            pyc_output << "\n";
        }
        printDocstringAndGlobals = false;
    }

    /* Module level needs the `global` declarations too.  The block above only
       fires for function bodies (printDocstringAndGlobals is set right after a
       `def` line), so a module that stores to a name with STORE_GLOBAL used to
       come back out as a plain assignment -- which recompiles to STORE_NAME.
       Harmless at module scope (globals() is locals()), but it makes byte-level
       round-trip verification impossible.  getGlobals() is only populated by
       STORE_GLOBAL / DELETE_GLOBAL, so this is exactly the set that needs it. */
    if (code.isIdent(mod->code())) {
        PycCode::globals_t globs = code->getGlobals();
        if (globs.size()) {
            /* `from __future__ import ...` has to stay the first statement in the
               file, so drain any leading future imports out ahead of the `global`
               line -- otherwise the emitted source is a SyntaxError. */
            while (!clean->nodes().empty()) {
                PycRef<ASTNode> firstNode = clean->nodes().front();
                if (firstNode.type() != ASTNode::NODE_IMPORT)
                    break;
                PycRef<ASTNode> impName = firstNode.cast<ASTImport>()->name();
                if (impName.type() != ASTNode::NODE_NAME
                        || strcmp(impName.cast<ASTName>()->name()->value(), "__future__") != 0)
                    break;
                start_line(cur_indent + 1, pyc_output);
                print_src(firstNode, mod, pyc_output);
                end_line(pyc_output);
                clean->removeFirst();
            }

            start_line(cur_indent + 1, pyc_output);
            pyc_output << "global ";
            bool first = true;
            for (const auto& glob : globs) {
                if (!first)
                    pyc_output << ", ";
                pyc_output << glob->value();
                first = false;
            }
            pyc_output << "\n";
        }
    }

    print_src(source, mod, pyc_output);

    if (!cleanBuild || !part1clean) {
        start_line(cur_indent, pyc_output);
        pyc_output << "# WARNING: Decompyle incomplete\n";
    }

    code_seen.erase((PycCode *)code);
}
