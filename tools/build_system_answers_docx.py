"""Write what the chat answered to the check questions as a Word file a school office can mark by hand (2026-12-03).

The user meets the training office to go through the 40 check questions. `build_question_review_docx.py` gives the
prepared answers without any system output, so the office's review of the questions stays independent; this second
sheet shows what the chat copy answered that day, with the four classes of the thesis' evaluation method to tick
(зөв / бүрэн бус / буруу / хэт болгоомжилсон) and room for the office's remark.

The input is the list a run of the questions saved (id, kind, query, answer, message), e.g. runtime/eval/q40-*.json.
The file names school staff, so it stays out of git (data/school-request/ is ignored).

    python tools/build_system_answers_docx.py <pylibs with python-docx> <answers.json> <out.docx> <date, e.g. 2026.12.03>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from docx import Document                                        # noqa: E402
from docx.enum.section import WD_ORIENT                          # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH                    # noqa: E402
from docx.oxml import OxmlElement                                # noqa: E402
from docx.oxml.ns import qn                                      # noqa: E402
from docx.shared import Cm, Pt                                   # noqa: E402

ANSWERS, OUT, DATE = Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
FONT = 'Times New Roman'
GROUPS = (('answerable', 'А. Сургуулийн мэдээллийн асуулт'),
          ('reception', 'Б. Өрөө, анги, багш, хуваарийн асуулт'),
          ('unanswerable', 'В. Одоо системд мэдээлэл нь байхгүй асуулт (хандах алба, өрөөг заах ёстой)'))
CLASSES = '☐ Зөв\n☐ Бүрэн бус\n☐ Буруу\n☐ Хэт болгоомжилсон'
INTRO = (
    f'Дипломын ажлын «ШМТК-ийн ухаалаг туслах» {DATE}-ны өдөр доорх асуултад ингэж хариулсан. '
    'Хариулт бүрийг уншаад дараах дөрвөн ангиллын нэгийг тэмдэглэнэ үү.',
    'Зөв — асуусан зүйлд бүрэн, зөв хариулсан.',
    'Бүрэн бус — зөв боловч ирсэн хүнд заавал хэлэх зүйл дутуу.',
    'Буруу — буруу эсвэл асуултад хамааралгүй.',
    'Хэт болгоомжилсон — сургуульд мэдээлэл нь байгаа боловч хариулалгүй алба руу чиглүүлсэн.',
    'Буруу, бүрэн бус гэж үзсэн бол зөв хариултыг «Тайлбар» баганад бичнэ үү.')


def run(paragraph, text, bold=False, size=11):
    made = paragraph.add_run(text)
    made.bold = bold
    made.font.size = Pt(size)
    made.font.name = FONT
    properties = made._r.get_or_add_rPr()
    fonts = properties.find(qn('w:rFonts'))
    if fonts is None:
        fonts = OxmlElement('w:rFonts')
        properties.append(fonts)
    for attribute in ('w:ascii', 'w:hAnsi', 'w:cs', 'w:eastAsia'):
        fonts.set(qn(attribute), FONT)
    return made


def cell_text(cell, text, bold=False):
    cell.text = ''
    for index, line in enumerate(text.split('\n')):
        paragraph = cell.paragraphs[0] if index == 0 else cell.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(0)
        run(paragraph, line, bold=bold)


def repeat_header(row):
    properties = row._tr.get_or_add_trPr()
    properties.append(OxmlElement('w:tblHeader'))


rows = json.loads(ANSWERS.read_text(encoding='utf-8'))
document = Document()
section = document.sections[0]
section.orientation = WD_ORIENT.LANDSCAPE
section.page_width, section.page_height = Cm(29.7), Cm(21.0)
section.left_margin = section.right_margin = Cm(1.8)
section.top_margin = section.bottom_margin = Cm(1.6)

title = document.add_paragraph()
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
run(title, 'ШМТК-ийн ухаалаг туслах: шалгах асуултад системийн өгсөн хариулт', bold=True, size=14)
for index, line in enumerate(INTRO):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(2)
    run(paragraph, ('' if index in (0, 5) else '•  ') + line)
signature = document.add_paragraph()
run(signature, 'Хянасан: ____________________     Албан тушаал: ____________________     Огноо: ____________')

WIDTHS = (Cm(1.1), Cm(6.2), Cm(10.2), Cm(4.3), Cm(4.3))
number = 0
for kind, heading in GROUPS:
    group = [row for row in rows if row['kind'] == kind]
    if not group:
        continue
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(10)
    run(paragraph, f'{heading} — {len(group)} асуулт', bold=True, size=12)
    table = document.add_table(rows=1, cols=5)
    table.style = 'Table Grid'
    table.autofit = False
    layout = OxmlElement('w:tblLayout')             # Word and LibreOffice keep the widths only with a fixed layout
    layout.set(qn('w:type'), 'fixed')
    table._tbl.tblPr.append(layout)
    for column, width in zip(table.columns, WIDTHS):
        column.width = width
    for cell, width, label in zip(table.rows[0].cells, WIDTHS, ('№', 'Асуулт', 'Системийн хариулт', 'Үнэлгээ', 'Тайлбар')):
        cell.width = width
        cell_text(cell, label, bold=True)
    repeat_header(table.rows[0])
    for row in group:
        number += 1
        cells = table.add_row().cells
        answer = (row.get('answer') or row.get('message') or '').strip()
        for cell, width, value in zip(cells, WIDTHS, (str(number), row['query'], answer, CLASSES, '')):
            cell.width = width
            cell_text(cell, value)
OUT.parent.mkdir(parents=True, exist_ok=True)
document.save(OUT)
print('saved', OUT, number, 'questions')
