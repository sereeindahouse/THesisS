"""Make one readable PDF of the reading list from the weekly plan's «Унших дараалал» table.

    python tools/build_reading_list_pdf.py [out.pdf]

Unread rows come first (rows the supervisor draft cites are marked), read rows after. The status
column is copied from the plan as it is: a row is «read» only where the plan says the user said so.
Nothing is sent anywhere; xelatex runs in a temporary folder.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / 'CORE/WEEKLY-PLAN-2026-2027.mn.md'
DEFAULT_OUT = ROOT / 'reports/Заавал унших өгүүллийн жагсаалт.pdf'
SPECIAL = {'&': r'\&', '%': r'\%', '$': r'\$', '#': r'\#', '_': r'\_', '{': r'\{', '}': r'\}',
           '~': r'\textasciitilde{}', '^': r'\textasciicircum{}', '\\': r'\textbackslash{}'}


def tex(text):
    return ''.join(SPECIAL.get(char, char) for char in text)


def plain(cell):
    """Markdown cell -> (text without links or marks, first outside link)."""
    urls = re.findall(r'\]\((https?://[^)\s]+)\)', cell)
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', cell)
    text = text.replace('🆕', '').replace('**', '').replace('*', '')
    return re.sub(r'\s+', ' ', text).strip(), (urls[0] if urls else None)


def rows():
    lines = PLAN.read_text(encoding='utf-8').splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith('| 7 хоног | Өгүүлэл'))
    found = []
    for line in lines[start + 2:]:
        if not line.startswith('|'):
            break
        cells = [cell.strip() for cell in line.strip().strip('|').split(' | ')]
        if len(cells) < 4:
            continue
        week, (title, url), (how, _), (state, _) = cells[0], plain(cells[1]), plain(cells[2]), plain(' | '.join(cells[3:]))
        how = re.sub(r'\s*·\s*(хөтөч|дэлгэрэнгүй хөтөч|дэлгэрэнгүй|богино хөтөч)\b', '', how)
        found.append(dict(week=week, title=title, url=url, how=how, state=state, read=state.startswith('✅')))
    return found


def cited_names():
    """(author word, year) pairs of the works the supervisor draft cites, from its bibliography file."""
    # the supervisor draft's own bibliography when it has been built, else the full draft's
    bbl = next((path for path in (ROOT / 'thesis/main_teacher.bbl', ROOT / 'thesis/main.bbl') if path.is_file()), None)
    if bbl is None:
        return set()
    pairs = set()
    for entry in re.split(r'\\bibitem', bbl.read_text(encoding='utf-8', errors='replace'))[1:]:
        authors = entry.split('}', 1)[-1].split('\\newblock')[0].replace('~', ' ')
        years = set(re.findall(r'(?<![0-9])(?:19|20)[0-9]{2}(?![0-9])', entry))
        for word in re.findall(r'[A-Za-zА-Яа-яӨөҮүЁё-]{3,}', authors):
            pairs.update((word.casefold(), year) for year in years)
    return pairs


def first_author(title):
    """«RAG16: Bruch, Gai … (2023)» or «MON03: Б. Батням, … (2023)» -> (first author's surname, year)."""
    match = re.match(r'[A-ZА-Я]+[0-9]+:\s*(?:[А-ЯӨҮЁ]\.\s*)?([A-Za-zА-Яа-яӨөҮүЁё-]{3,})', title)
    year = re.search(r'\(((?:19|20)[0-9]{2})\)', title)
    return (match.group(1).casefold(), year.group(1)) if match and year else None


def table(items, cited):
    out = [r'\begin{longtable}{|L{1.0cm}|L{7.6cm}|L{4.3cm}|L{3.0cm}|}', r'\hline',
           r'\textbf{7 хоног} & \textbf{Өгүүлэл} & \textbf{Яаж унших} & \textbf{Төлөв} \\ \hline', r'\endhead']
    for item in items:
        title = tex(item['title'])
        if first_author(item['title']) in cited:
            title = r'\textbf{[иш татсан]} ' + title
        if item['url']:
            title += r' \href{' + item['url'].replace('%', r'\%').replace('#', r'\#') + r'}{\underline{эх}}'
        state = tex(item['state'].replace('✅', '').strip()) or 'Үлдсэн'
        out.append(f"{tex(item['week'])} & {title} & {tex(item['how'])} & {state} \\\\ \\hline")
    out.append(r'\end{longtable}')
    return '\n'.join(out)


def build(target):
    items, cited = rows(), cited_names()
    unread = [item for item in items if not item['read']]
    read = [item for item in items if item['read']]
    body = '\n'.join([
        r'\documentclass[10pt]{article}', r'\usepackage[a4paper,margin=1.5cm]{geometry}', r'\usepackage{fontspec}',
        r'\setmainfont{Times New Roman}', r'\usepackage{array,longtable}', r'\usepackage[hidelinks]{hyperref}',
        r'\newcolumntype{L}[1]{>{\raggedright\arraybackslash}p{#1}}', r'\renewcommand{\arraystretch}{1.2}',
        r'\setlength{\parindent}{0pt}\setlength{\parskip}{5pt}\sloppy', r'\begin{document}',
        r'{\Large\bfseries Заавал унших өгүүллийн жагсаалт}', '',
        'Эх: ' + tex('CORE/WEEKLY-PLAN-2026-2027.mn.md') + ' — «Унших дараалал ба төлөв» хүснэгт. '
        r'Нийт ' + str(len(items)) + ' мөр: уншаагүй ' + str(len(unread)) + ', уншсан ' + str(len(read)) + '. '
        r'«Уншсан» гэдгийг зөвхөн таны өөрийн хэлснээр тэмдэглэсэн. \textbf{[иш татсан]} = ТСА-ийн бичвэрийн ном зүйд '
        r'байгаа ажил — эдгээрийг түрүүлж унш. «эх» дээр дарвал өгүүлэл нээгдэнэ. Монгол хөтөч: '
        + tex('МИНИЙ-ДИПЛОМ/04_Унших/') + '.', '',
        r'\section*{Уншаагүй (' + str(len(unread)) + ')}', table(unread, cited),
        r'\section*{Уншсан (' + str(len(read)) + ')}', table(read, cited), r'\end{document}'])
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / 'list.tex').write_text(body, encoding='utf-8')
        for _ in range(2):
            run = subprocess.run(['xelatex', '-interaction=nonstopmode', '-halt-on-error', 'list.tex'], cwd=work,
                                 capture_output=True, check=False)
        if run.returncode != 0 or not (work / 'list.pdf').is_file():
            raise SystemExit('xelatex failed: ' + run.stdout.decode('utf-8', 'replace')[-600:])
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work / 'list.pdf', target)
    return dict(rows=len(items), unread=len(unread), read=len(read), cited_names=len(cited), out=str(target))


if __name__ == '__main__':
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT))
