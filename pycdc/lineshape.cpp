/* Line-preserving layout for decompiled source.
 *
 * The printer (ASTree.cpp) writes in-band markers "\x01<kind><line>\x02" in
 * front of leaf expressions and statement headers, carrying the source line
 * that co_lnotab gives for the instruction that produced them.  This pass
 * strips them and re-flows the text so that, when recompiled, every
 * statement and every line-starting sub-expression lands on its original
 * line:
 *
 *   - blank lines are inserted in front of a statement whose line lies ahead;
 *   - inside a statement, a marker whose line lies ahead gets a backslash
 *     continuation in front of it;
 *   - a statement that belongs on the line the previous one ended on is
 *     joined to it (`a = 1; b = 2`, or `if x: return y` for a one-line suite);
 *   - inside brackets, physical lines the printer broke on its own (dict
 *     entries) are joined back or spread out to match.
 *
 * Getting the lines right is what makes co_lnotab identical after recompiling,
 * and CPython 3.6's peephole optimizer bails out on some line tables - so it
 * also decides whether the bytecode comes out identical.
 */

#include "ASTree.h"
#include <cctype>
#include <string>
#include <vector>

namespace {

struct Mark {
    size_t pos;     // offset into PLine::text
    int line;
    char kind;      // 'A' anchor only, 'B' anchor + may break
    int depth;      // bracket depth there (a break inside brackets needs no '\\')
};

struct ScanState {
    int depth = 0;
    char quote = 0;      // inside a string literal when non-zero
    bool triple = false;
    bool raw = false;
};

struct PLine {
    std::string text;            // marker-free physical line
    std::vector<Mark> marks;
    ScanState start;             // lexer state at the start of the line
    ScanState end;               // ... and at the end
    int anchor = 0;              // smallest marked line, 0 if none
    int stmt_anchor = 0;         // statement starts: smallest line over the
                                 // whole logical line (incl. bracket continuations)
    size_t indent = 0;
};

void scan_line(const std::string& s, ScanState& st)
{
    size_t i = 0;
    const size_t n = s.size();
    while (i < n) {
        char c = s[i];
        if (st.quote) {
            if (!st.raw && c == '\\') {
                i += 2;
                continue;
            }
            if (c == st.quote) {
                if (!st.triple) {
                    st.quote = 0;
                } else if (i + 2 < n && s[i + 1] == st.quote && s[i + 2] == st.quote) {
                    st.quote = 0;
                    i += 3;
                    continue;
                }
            }
            ++i;
            continue;
        }
        if (c == '#')
            return;
        if (c == '\'' || c == '"') {
            bool raw = false;
            for (size_t j = i; j > 0; --j) {
                char p = s[j - 1];
                if (p == 'r' || p == 'R')
                    raw = true;
                else if (!(p == 'b' || p == 'B' || p == 'u' || p == 'U' || p == 'f' || p == 'F'))
                    break;
            }
            st.quote = c;
            st.raw = raw;
            st.triple = (i + 2 < n && s[i + 1] == c && s[i + 2] == c);
            i += st.triple ? 3 : 1;
            continue;
        }
        if (c == '(' || c == '[' || c == '{')
            ++st.depth;
        else if ((c == ')' || c == ']' || c == '}') && st.depth > 0)
            --st.depth;
        ++i;
    }
}

std::vector<PLine> parse(const std::string& marked)
{
    std::vector<PLine> lines;
    ScanState st;
    size_t i = 0;
    while (i <= marked.size()) {
        PLine pl;
        while (i < marked.size() && marked[i] != '\n') {
            if (marked[i] == '\x01') {
                size_t j = i + 1;
                char kind = (j < marked.size()) ? marked[j] : 'A';
                ++j;
                int line = 0;
                while (j < marked.size() && isdigit((unsigned char)marked[j]))
                    line = line * 10 + (marked[j++] - '0');
                if (j < marked.size() && marked[j] == '\x02')
                    ++j;
                pl.marks.push_back({pl.text.size(), line, kind, 0});
                i = j;
                continue;
            }
            pl.text += marked[i++];
        }
        pl.start = st;
        for (auto& m : pl.marks) {
            ScanState at = pl.start;
            scan_line(pl.text.substr(0, m.pos), at);
            m.depth = at.depth;
        }
        scan_line(pl.text, st);
        pl.end = st;
        pl.indent = 0;
        while (pl.indent < pl.text.size() && pl.text[pl.indent] == ' ')
            ++pl.indent;
        for (auto& m : pl.marks) {
            if (m.pos < pl.indent)
                m.pos = pl.indent;
            if (m.line > 0 && (pl.anchor == 0 || m.line < pl.anchor))
                pl.anchor = m.line;
        }
        lines.push_back(std::move(pl));
        if (i >= marked.size())
            break;
        ++i;  // '\n'
    }
    // The printer always ends with a newline; drop the empty tail it leaves.
    while (!lines.empty() && lines.back().text.empty() && lines.back().marks.empty()
           && lines.back().start.quote == 0)
        lines.pop_back();

    // A statement's line is its earliest token: the printer may put an
    // assignment target (carrying the last line) first and the values on
    // continuation lines.
    size_t stmt = lines.size();
    for (size_t k = 0; k < lines.size(); ++k) {
        PLine& pl = lines[k];
        if (pl.start.quote == 0 && pl.start.depth == 0) {
            stmt = k;
            pl.stmt_anchor = pl.anchor;
        } else if (stmt < lines.size() && pl.anchor > 0
                   && (lines[stmt].stmt_anchor == 0 || pl.anchor < lines[stmt].stmt_anchor)) {
            lines[stmt].stmt_anchor = pl.anchor;
        }
    }
    return lines;
}

bool at_statement_start(const PLine& pl)
{
    return pl.start.quote == 0 && pl.start.depth == 0;
}

bool is_blank(const PLine& pl)
{
    return pl.indent == pl.text.size();
}

std::string first_word(const PLine& pl)
{
    size_t i = pl.indent;
    std::string w;
    while (i < pl.text.size() && (isalnum((unsigned char)pl.text[i]) || pl.text[i] == '_'))
        w += pl.text[i++];
    return w;
}

bool is_header(const PLine& pl)
{
    if (!at_statement_start(pl) || pl.end.quote != 0 || pl.end.depth != 0)
        return false;
    size_t e = pl.text.size();
    while (e > 0 && pl.text[e - 1] == ' ')
        --e;
    return e > 0 && pl.text[e - 1] == ':';
}

/* A complete simple statement on one physical line, safe to put after "; ". */
bool is_simple(const PLine& pl)
{
    if (!at_statement_start(pl) || pl.end.quote != 0 || pl.end.depth != 0 || is_blank(pl))
        return false;
    char c = pl.text[pl.indent];
    if (c == '@' || c == '#' || c == '\'' || c == '"')
        return false;
    static const char* compound[] = {
        "if", "elif", "else", "for", "while", "try", "except", "finally",
        "with", "def", "class", "async", nullptr
    };
    std::string w = first_word(pl);
    for (const char** k = compound; *k; ++k) {
        if (w == *k)
            return false;
    }
    return !is_header(pl);
}

class Shaper {
public:
    explicit Shaper(int first_line) : m_cur(first_line) { }

    std::string run(const std::vector<PLine>& lines)
    {
        size_t i = 0;
        while (i < lines.size()) {
            const PLine& pl = lines[i];
            if (pl.start.quote != 0) {
                // inside a multi-line string literal: copy verbatim
                put_raw(pl.text);
                m_last = Last::Other;
                ++i;
                continue;
            }
            if (is_blank(pl) && pl.marks.empty()) {
                ++i;  // the printer's own blank lines; we place statements ourselves
                continue;
            }
            if (!at_statement_start(pl)) {
                continuation(pl);
                ++i;
                continue;
            }
            i = statement(lines, i);
        }
        return m_out;
    }

private:
    enum class Last { None, Simple, Header, Other };

    std::string m_out;
    int m_cur;                 // line number the next physical line will get
    Last m_last = Last::None;  // kind of the last statement emitted
    size_t m_last_indent = 0;
    bool m_last_open = false;  // last physical line ended inside brackets

    void put_raw(const std::string& text)
    {
        m_out += text;
        m_out += '\n';
        ++m_cur;
    }

    void pad_to(int line)
    {
        while (m_cur < line) {
            m_out += '\n';
            ++m_cur;
        }
    }

    /* Append text (marks relative to it) assuming the cursor is on `line`;
       insert continuations in front of marks that belong further down.
       Returns the line the text ends on. */
    int append(const std::string& text, const std::vector<Mark>& marks, size_t from,
               int line, size_t cont_indent)
    {
        size_t last = from;
        for (const auto& m : marks) {
            if (m.kind != 'B' || m.pos <= from || m.line <= line)
                continue;
            // never break between a token and the following ".", "(" etc.:
            // markers sit in front of whole expressions only
            m_out.append(text, last, m.pos - last);
            while (!m_out.empty() && m_out.back() == ' ')
                m_out.pop_back();
            while (line < m.line) {
                m_out += m.depth > 0 ? "\n" : " \\\n";
                ++line;
            }
            m_out.append(cont_indent, ' ');
            last = m.pos;
        }
        m_out.append(text, last, std::string::npos);
        return line;
    }

    void continuation(const PLine& pl)
    {
        // Physical line the printer broke inside brackets (dict entries ...).
        if (pl.anchor > 0 && pl.anchor < m_cur && !m_out.empty() && m_out.back() == '\n') {
            // belongs on the previous line: join it back
            m_out.pop_back();
            --m_cur;
            m_out += ' ';
            int end = append(pl.text, pl.marks, pl.indent, m_cur, pl.indent + 4);
            m_out += '\n';
            m_cur = end + 1;
        } else if (pl.anchor == 0 && !m_out.empty() && m_out.back() == '\n') {
            // nothing pins it down: keep it with the previous line
            m_out.pop_back();
            --m_cur;
            m_out += ' ';
            int end = append(pl.text, pl.marks, pl.indent, m_cur, pl.indent + 4);
            m_out += '\n';
            m_cur = end + 1;
        } else {
            pad_to(pl.anchor);
            m_out.append(pl.text, 0, pl.indent);
            int end = append(pl.text, pl.marks, pl.indent, m_cur, pl.indent + 4);
            m_out += '\n';
            m_cur = end + 1;
        }
        m_last_open = pl.end.depth > 0 || pl.end.quote != 0;
    }

    size_t statement(const std::vector<PLine>& lines, size_t i)
    {
        const PLine& pl = lines[i];
        int want = pl.stmt_anchor;

        if (want > 0 && want < m_cur && want == m_cur - 1 && !m_out.empty()
                && m_out.back() == '\n' && !m_last_open) {
            // belongs on the line the previous statement ended on
            if (m_last == Last::Simple && is_simple(pl) && pl.indent == m_last_indent) {
                m_out.pop_back();
                --m_cur;
                m_out += "; ";
                int end = append(pl.text, pl.marks, pl.indent, m_cur, pl.indent + 4);
                m_out += '\n';
                m_cur = end + 1;
                m_last_open = pl.end.depth > 0;
                return i + 1;
            }
            if (m_last == Last::Header && pl.indent > m_last_indent) {
                size_t j = inline_suite_end(lines, i, want);
                if (j > i) {
                    m_out.pop_back();
                    --m_cur;
                    m_out += ' ';
                    for (size_t k = i; k < j; ++k) {
                        if (is_blank(lines[k]))
                            continue;
                        if (k > i)
                            m_out += "; ";
                        m_out.append(lines[k].text, lines[k].indent, std::string::npos);
                    }
                    m_out += '\n';
                    ++m_cur;
                    m_last = Last::Simple;  // a further `; stmt` would join the suite
                    m_last_indent = pl.indent;
                    return j;
                }
            }
        }

        pad_to(want);
        m_out.append(pl.text, 0, pl.indent);
        int end = append(pl.text, pl.marks, pl.indent, m_cur, pl.indent + 4);
        m_out += '\n';
        m_cur = end + 1;
        m_last = is_header(pl) ? Last::Header : (is_simple(pl) ? Last::Simple : Last::Other);
        m_last_indent = pl.indent;
        m_last_open = pl.end.depth > 0 || pl.end.quote != 0;
        return i + 1;
    }

    /* The suite starting at lines[i] can go on its header's line if every
       statement in it is simple, single-line and belongs on that line. */
    size_t inline_suite_end(const std::vector<PLine>& lines, size_t i, int line)
    {
        size_t indent = lines[i].indent;
        size_t j = i;
        while (j < lines.size()) {
            const PLine& pl = lines[j];
            if (is_blank(pl) && pl.marks.empty() && pl.start.quote == 0) {
                ++j;
                continue;
            }
            if (!at_statement_start(pl) || pl.indent < indent)
                break;
            if (pl.indent != indent || !is_simple(pl))
                return i;
            if (pl.stmt_anchor != 0 && pl.stmt_anchor != line)
                break;
            for (const auto& m : pl.marks) {
                if (m.kind == 'B' && m.line > line)
                    return i;
            }
            ++j;
        }
        // the statements after the inline part must leave the suite
        if (j < lines.size() && at_statement_start(lines[j]) && lines[j].indent >= indent
                && !is_blank(lines[j]))
            return i;
        return j;
    }
};

}  // namespace

std::string shape_source_lines(const std::string& marked, int first_line)
{
    return Shaper(first_line).run(parse(marked));
}

int first_marked_line(const std::string& marked)
{
    for (const auto& pl : parse(marked)) {
        if (pl.stmt_anchor > 0 && at_statement_start(pl))
            return pl.stmt_anchor;
    }
    return 0;
}

std::string strip_line_markers(const std::string& marked)
{
    std::string out;
    out.reserve(marked.size());
    for (size_t i = 0; i < marked.size(); ++i) {
        if (marked[i] == '\x01') {
            while (i < marked.size() && marked[i] != '\x02')
                ++i;
            continue;
        }
        out += marked[i];
    }
    return out;
}
