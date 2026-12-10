"""Flatten the supervisor version (thesis/main_teacher.tex) into the Markdown that tools/thesis_docx/build.js reads.

Follows what main_teacher.pdf prints: `\\fullinput` files and `\\fullonly{...}` are dropped, `\\iffull` takes the
`\\else` branch, plain `\\input{Chapters/full/...}` parts are read in place. Numbers of headings, tables, figures,
equations and every `\\ref` come from thesis/main_teacher.aux; citations are resolved to the PDF's numbers
(natbib sort&compress). The glossary (Нэр томьёоны жагсаалт, from acrolist.tex) goes first, as in the PDF.

usage: python flatten_teacher.py <thesis dir> <out.md>
"""
import re
import sys
from pathlib import Path

TH = Path(sys.argv[1])
OUT = Path(sys.argv[2])
NBSP = '\u00a0'

aux = (TH / 'main_teacher.aux').read_text(encoding='utf-8')
LABELS = {m.group(1): m.group(2) for m in re.finditer(r'\\newlabel\{([^}]+)\}\{\{([^}]*)\}', aux)}
CITES = {m.group(1): int(m.group(2)) for m in re.finditer(r'\\bibcite\{([^}]+)\}\{\{(\d+)\}', aux)}
acro_src = (TH / 'Chapters' / 'acrolist.tex').read_text(encoding='utf-8')
ACRO = {}
for m in re.finditer(r'\\acro\{([^}]+)\}(?:\[([^\]]+)\])?\{', acro_src):
    ACRO[m.group(1)] = m.group(2) or m.group(1)
WARN = []


def load(rel):
    return (TH / f'{rel}.tex').read_text(encoding='utf-8')


def arg(text, start):
    """Balanced {...} beginning at text[start] == '{' -> (content, index after)."""
    assert text[start] == '{', text[start:start + 40]
    depth = 0
    for i in range(start, len(text)):
        c = text[i]
        if c == '\\':
            continue
        if c == '{' and text[i - 1] != '\\':
            depth += 1
        elif c == '}' and text[i - 1] != '\\':
            depth -= 1
            if depth == 0:
                return text[start + 1:i], i + 1
    raise ValueError('unbalanced: ' + text[start:start + 60])


def replace_macro(text, name, fn, nargs=1):
    """Replace \\name{a}{b}... (balanced) with fn(*args), innermost-safe by repeated search."""
    pat = re.compile(r'\\' + name + r'\s*(?=\{)')
    while True:
        m = pat.search(text)
        if not m:
            return text
        pos, args = m.end(), []
        for _ in range(nargs):
            a, pos = arg(text, pos)
            args.append(a)
        text = text[:m.start()] + fn(*args) + text[pos:]


def printed(tex):
    """Drop comments, \\fullinput lines, \\iffull branches (keep \\else) and \\fullonly{...}; read \\input parts."""
    tex = re.sub(r'^[ \t]*\\fullinput\{[^}]*\}[ \t]*$', '', tex, flags=re.M)
    tex = re.sub(r'^[ \t]*\\input\{(Chapters/[^}]*)\}[ \t]*$', lambda m: printed(load(m.group(1))), tex, flags=re.M)
    out, stack = [], []
    for line in tex.split('\n'):
        if line.lstrip().startswith('%'):
            continue                                   # comment-only line: no paragraph break in LaTeX
        code = re.sub(r'(?<!\\)%.*$', '', line)
        if re.match(r'\s*\\iffull\b', code):
            stack.append(False)
            continue
        if stack and re.match(r'\s*\\else\b', code):
            stack[-1] = not stack[-1]
            continue
        if stack and re.match(r'\s*\\fi\b', code):
            stack.pop()
            continue
        if not all(stack):
            continue
        out.append(code.rstrip())
    tex = '\n'.join(out)
    return replace_macro(tex, 'fullonly', lambda a: '')


def cite(keys):
    nums = sorted(CITES[k.strip()] for k in keys.split(','))
    parts, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        if j - i >= 2:
            parts.append(f'{nums[i]}–{nums[j]}')
            i = j + 1
        else:
            parts.append(str(nums[i]))
            i += 1
    return '[' + ', '.join(parts) + ']'


def ref(label):
    if label not in LABELS:
        WARN.append('unresolved ref ' + label)
        return '??'
    return LABELS[label]


def math(expr):
    e = expr.strip()
    e = e.replace('\\rightarrow', '→').replace('\\geq', '≥').replace('\\leq', '≤').replace('\\times', '×')
    e = e.replace('\\%', '%').replace('~', ' ')
    e = re.sub(r'\\mathrm\{([^}]*)\}', r'\1', e)
    e = e.replace('r_i(d)', 'rᵢ(d)')
    e = re.sub(r'\s+', ' ', e).strip()
    if '\\' in e or '_' in e or '^' in e:
        WARN.append('math left: ' + e)
    if re.fullmatch(r'[A-Za-z]', e):
        return f'${e}$'                       # build.js prints a single-letter variable in italics
    if re.fullmatch(r'rᵢ\(d\)', e):
        return f'*{e}*'
    return e


def inline(text):
    text = re.sub(r'\\(allowbreak|leavevmode|centering|noindent|small|footnotesize|scriptsize|normalsize|FloatBarrier)(?![A-Za-z])\s*', '', text)
    text = replace_macro(text, 'tref', lambda a: f'Хүснэгт{NBSP}{ref(a)}')
    text = replace_macro(text, 'fref', lambda a: f'Зураг{NBSP}{ref(a)}')
    text = replace_macro(text, 'ref', ref)
    text = replace_macro(text, 'cite', cite)
    text = replace_macro(text, 'acs', lambda a: ACRO.get(a, a))
    text = replace_macro(text, 'ac', lambda a: ACRO.get(a, a))
    text = replace_macro(text, 'label', lambda a: '')
    text = re.sub(r'\$([^$]+)\$', lambda m: math(m.group(1)), text)
    for name in ('texttt', 'mbox', 'text'):
        text = replace_macro(text, name, lambda a: a)
    text = replace_macro(text, 'textbf', lambda a: f'**{a.strip()}**')
    text = replace_macro(text, 'textit', lambda a: f'*{a.strip()}*')
    text = replace_macro(text, 'emph', lambda a: f'*{a.strip()}*')
    text = re.sub(r'\\(allowbreak|leavevmode|centering|noindent|small|footnotesize|scriptsize|normalsize|FloatBarrier)\b\s*', '', text)
    text = re.sub(r'\\quad\s*', '\u200b' + NBSP * 3, text)
    text = text.replace('---', '—').replace('--', '–')
    text = text.replace('\\%', '%').replace('\\&', '&').replace('\\_', '_').replace('\\#', '#')
    text = text.replace('\\,', '\u2009').replace('\\-', '').replace('\\ ', ' ')
    text = text.replace('``', '“').replace("''", '”')
    text = text.replace('~', NBSP)
    text = re.sub(r'[ \t]+', ' ', text)
    left = re.findall(r'\\[A-Za-z]+|\\\\|[{}]', text)
    if left:
        WARN.append(f'leak {left} in: {text[:120]}')
    return text.strip()


def table_rows(block):
    m = re.search(r'\\begin\{tabular\}', block)
    spec, pos = arg(block, m.end())                     # column spec (may hold nested braces)
    spec = re.sub(r'>\{[^{}]*\}', '', spec)
    widths = [float(w) if w else 1.4 for w in re.findall(r'p\{([\d.]+)cm\}|[lcr]', spec)]
    body = block[pos:block.index('\\end{tabular}')]
    body = re.sub(r'\\hline|\\cline\{[^}]*\}', '', body)
    rows = []
    for raw in re.split(r'\\\\', body):
        if not raw.strip():
            continue
        raw = replace_macro(raw, 'multirow', lambda n, w, t: t, nargs=3)
        raw = replace_macro(raw, 'multicolumn', lambda n, s, t: t, nargs=3)
        cells = [inline(re.sub(r'\s+', ' ', c)) for c in re.split(r'(?<!\\)&', raw)]
        rows.append(cells)
    ncol = max(len(r) for r in rows)
    if len(widths) != ncol:
        WARN.append(f'column spec {widths} vs {ncol} columns')
    # separator row with the LaTeX column widths (cm): build.js skips it as a row and uses the numbers as widths
    sep = '| ' + ' | '.join(f'--- {w:g}' for w in widths) + ' |'
    return [sep] + ['| ' + ' | '.join(r + [''] * (ncol - len(r))) + ' |' for r in rows]


def caption_and_number(block, prefix):
    cm = re.search(r'\\caption\s*(?=\{)', block)
    cap, _ = arg(block, cm.end())
    lm = re.search(r'\\label\{([^}]+)\}', block)
    num = ref(lm.group(1)) if lm else '??'
    return inline(cap), num


EQ = {
    'eq:rrf': 'RRF(d) = Σ 1 / (k + rᵢ(d)),  i = 1, …, m',
    'eq:wer': 'WER = (S + D + I) / N × 100%',
}


def convert_body(tex, out, counters):
    lines = tex.split('\n')
    para, i = [], 0
    list_mode = None
    item = None

    def flush_para():
        nonlocal para
        if para:
            text = inline(' '.join(para))
            if text:
                out.append(text)
                out.append('')
            para = []

    def flush_item():
        nonlocal item
        if item is not None:
            out.append(('1. ' if list_mode == 'enumerate' else '- ') + inline(' '.join(item)))
            item = None

    while i < len(lines):
        line = lines[i]
        s = line.strip()
        i += 1
        if not s:
            if list_mode is None:
                flush_para()
            continue
        m = re.match(r'\\(chapter|section|subsection|subsubsection)\*?\s*(?=\{)', s)
        if m:
            flush_para()
            title, _ = arg(s, m.end())
            kind = m.group(1)
            c = counters
            if kind == 'chapter':
                c['ch'] += 1; c['sec'] = c['sub'] = c['subsub'] = 0
                num, hashes = f"{c['ch']}", '##'
            elif kind == 'section':
                c['sec'] += 1; c['sub'] = c['subsub'] = 0
                num, hashes = f"{c['ch']}.{c['sec']}", '###'
            elif kind == 'subsection':
                c['sub'] += 1; c['subsub'] = 0
                num, hashes = f"{c['ch']}.{c['sec']}.{c['sub']}", '####'
            else:
                c['subsub'] += 1
                num, hashes = f"{c['ch']}.{c['sec']}.{c['sub']}.{c['subsub']}", '####'
            # cross-check with the label printed right after the heading (if any)
            nxt = next((x.strip() for x in lines[i:i + 3] if x.strip()), '')
            lm = re.match(r'\\label\{([^}]+)\}', nxt)
            if lm and LABELS.get(lm.group(1)) != num:
                WARN.append(f'heading number {num} != aux {LABELS.get(lm.group(1))} for {lm.group(1)}')
            out.append(f'{hashes} {num}. {inline(title)}')
            out.append('')
            continue
        if re.match(r'\\label\{[^}]*\}$', s) or s in ('\\FloatBarrier', '\\centering'):
            continue
        m = re.match(r'\\begin\{(table|figure|equation)\}', s)
        if m:
            flush_para() if list_mode is None else None
            env = m.group(1)
            block = [line]
            while not re.match(r'\s*\\end\{' + env + r'\}', lines[i]):
                block.append(lines[i]); i += 1
            i += 1
            block = '\n'.join(block)
            if env == 'table':
                cap, num = caption_and_number(block, 'Хүснэгт')
                out += [f'**Хүснэгт {num}. {cap}**', ''] + table_rows(block) + ['']
            elif env == 'figure':
                cap, num = caption_and_number(block, 'Зураг')
                fig = re.search(r'\\input\{Figures/([^}]+)\}', block).group(1)
                counters['figs'].append((num, fig))
                out += [f'**Зураг {num}. {cap}**', '']
            else:
                lm = re.search(r'\\label\{([^}]+)\}', block)
                out += [f'$${EQ[lm.group(1)]}$$ ({ref(lm.group(1))})', '']
            continue
        m = re.match(r'\\begin\{(enumerate|itemize)\}', s)
        if m:
            flush_para()
            list_mode = m.group(1)
            continue
        if re.match(r'\\end\{(enumerate|itemize)\}', s):
            flush_item()
            out.append('')
            list_mode = None
            continue
        if list_mode:
            m = re.match(r'\\item\s*(.*)$', s)
            if m:
                flush_item()
                item = [m.group(1)]
            else:
                item.append(s)
            continue
        para.append(s)
    flush_para()


def glossary(out):
    src = printed(acro_src)
    start = src.index('\\begin{description}')
    end = src.index('\\end{description}')
    body = src[start:end].split('\n', 1)[1]
    title = re.search(r'\\chapter\*\{(Нэр томьёоны жагсаалт)\}', src).group(1)
    out += [f'## {title}', '']
    for chunk in re.split(r'\\item(?=\[)', body)[1:]:
        # term in [...] may hold parentheses but no nested brackets
        term_end = chunk.index(']')
        term, text = chunk[1:term_end], chunk[term_end + 1:]
        definition = inline(re.sub(r'\s+', ' ', text))
        out += [f'**{inline(term)}** {definition}', '']


def main():
    info = (TH / 'Information.tex').read_text(encoding='utf-8')
    title = re.search(r'\\newcommand\{\\titlename\}\{(.*)\}', info).group(1)
    out = [f'# {title}', '']
    glossary(out)
    counters = {'ch': 0, 'sec': 0, 'sub': 0, 'subsub': 0, 'figs': []}
    for name in ['Chapter1_Introduction', 'Chapter2_Literature', 'Chapter3_Methodology',
                 'Chapter4_Results', 'Chapter5_Conclusion']:
        convert_body(printed(load('Chapters/' + name)), out, counters)
    md = re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip() + '\n'
    OUT.write_text(md, encoding='utf-8', newline='\n')
    print('figures:', counters['figs'])
    print(f'{OUT}: {len(md.split())} words')
    for w in WARN:
        print('WARN', w)


main()
