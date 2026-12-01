"""Seminar deck v122 (2026-12-01): the 11/24 seminar deck v109 brought up to this week.

The user (12/01): Үзлэг №1 moved to next week, so today's seminar uses the previous seminar deck, adds some of the
teacher's points and this week's system work (knowledge tree etc.) and the problems met. Built on v109 (1920x1080,
the deck shown on 11/24); five slides come from the exam deck v121, which already carries the teacher's 11/30 fixes
(use case without «actor», system structure with the «олдоогүй» label moved and a colour legend, technical solution,
knowledge tree in 8 areas, its JSON file). Dropped: «Ресепшнд юу асуудаг вэ», the old use case / structure / tree
slides, the evaluation-set slide and the Latin-script slide (the system no longer answers «олдсонгүй» there).

    python tools/nmct_slides/update_seminar_v122.py runtime/pylibs <base v109> <donor v121> <out v122>
"""
import copy
import io
import sys

sys.path.insert(0, sys.argv[1])
from lxml import etree                                           # noqa: E402
from pptx import Presentation                                    # noqa: E402
from pptx.util import Emu, Pt                                    # noqa: E402

BASE, DONOR, OUT = sys.argv[2:5]
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
HIGHLIGHT = 'FBE3D6'

DATE_OLD, DATE_NEW = '2026.11.24', '2026.12.01'

DONE = [
    ('Хийсэн ажил', 'Үр дүн'),
    ('Үзлэг №1-ийн слайд, яриа, үзүүлэн бэлдэх', '✓ 15 слайд, чатын үзүүлэн; багшийн 11/30-ны 10 саналаар зассан'),
    ('Багшийн асуулт (11/24): программын хэсэг', '✓ Чатыг багшид үзүүлэх тусдаа хувилбар; хариултыг бүрэн болгосон'),
    ('Мэдлэгийн модыг шинэчлэх', '✓ Вэб сайтын цэсээр 8 хүрээ; нэг JSON файл; чатад модны самбар'),
    ('Карьер төвийн мэдээллийг оруулах', '✓ 10 файлаас 15 хадгалсан хариулт (Японд суралцах, тэтгэлэг г.м.)'),
    ('Төстэй системүүдийг турших (багш, 11/26)', '✓ ШМТК-ийн Facebook чатбот, гадаадын 3 их сургуулийн чатбот'),
    ('Дипломын бүлгүүдийг багшийн саналаар засах', '✓ Зураг 1.1, 3.3, 3.4; 2.4-ийн хүснэгт; яриа таних туршилт (3.7, 4.2)'),
    ('40 асуултыг сургалтын албатай тулгаж түгжих', '☐ Word файл бэлэн; албатай хараахан тулгаагүй'),
    ('Судалгаа: хайлтын дүнг нэгтгэх аргууд (Bruch нар)', '☐ Уншаагүй — дараагийн 7 хоногт'),
]

THESIS = [
    ('Бүлэг', 'Бичсэн хэсэг'),
    ('1. Удиртгал', '✓ Үндэслэл, зорилго, зорилт, хамрах хүрээ, use case диаграмм'),
    ('2. Онол, өнөөгийн түвшин', '✓ RAG, мэдлэгийн мод дээрх хайлт, Монгол хэлний яриа таних, '
                                 'ижил төрлийн системийн харьцуулалт, шинэлэг тал'),
    ('3. Арга зүй', '✓ Шаардлага, мэдээлэл цуглуулсан арга, мэдлэгийн мод (8 хүрээ), системийн бүтэц '
                    'ба 3 диаграмм, үнэлэх арга, яриа таних туршилт'),
    ('4. Үр дүн', '✓ Цуглуулсан мэдээлэл, яриа таних туршилтын дүн   ☐ Системийн үнэлгээ (2027 онд)'),
    ('5. Цаашдын ажил', '✓ Дараагийн ажлууд'),
]

PROBLEM_TITLE = 'ТУЛГАРСАН АСУУДАЛ БА ШИЙДЭЛ'
PROBLEMS = [
    ('Тулгарсан асуудал', 'Шийдэл'),
    ('Хариулт хэт богино: «Соронзонболд багш хэн бэ, хаана байдаг вэ?» → зөвхөн өрөө',
     'Хүн: албан тушаал, өрөө, сургуулийн имэйл, заадаг хичээл; алба: байршил, цаг, ажилтнууд'),
    ('Нэргүй асуулт («Захирал хаана байдаг вэ?») ажилладаггүй байсан',
     'Албан тушаал, албаар асуусныг таньж, бүртгэлтэй хүнээр нь хариулна'),
    ('Урт ярианд өмнөх хүнээ алддаг («Түүнтэй маргааш уулзаж болох уу?»)',
     'Өмнөх асуултын хүн, ангийг дараагийн асуултад дамжуулна'),
    ('Багш тухайн цагт хичээлтэй эсэхийг хэлдэггүй байсан',
     'Хуваариар: хичээлтэй бол анги, өрөө; хичээлгүй бол ажлын өрөө'),
    ('16 GB санах ойтой компьютерт хоёр сервер зэрэг ажиллахад тасарсан',
     'Нэг удаад нэг сервер; Sakura Internet-ийн cloud серверт шилжүүлэх (2 vCPU, 4 GB RAM)'),
    ('Шалгах асуултыг өөрөө бичиж, системийг засахад ашигласан',
     'Тоог хөгжүүлэлтийн дүн гэж тайлагнана; эцсийн үнэлгээ ресепшний бодит асуултаар (2027 онд)'),
]

PLAN_ROWS = {
    'W06': ('W06', '11.30–12.06', 'Үзлэг №1-д бэлдэх (үзлэг дараагийн 7 хоногт)', 'Давтлага'),
    'W07': ('W07', '12.07–12.13', 'Үзлэг №1; хайлтын аргуудыг хэрэгжүүлэх', 'Multilingual E5'),
}

NEXT = [
    'Үзлэг №1-д бэлдэх: слайд, яриа, чатын үзүүлэн',
    '40 шалгах асуултыг сургалтын албатай тулгаж түгжих',
    'Cloud серверийн хэмжээг Sakura Internet-д илгээх',
    'Судалгаа: SQuAD 2.0, Bruch нар (RRF), Монгол судалгааны 3 ажил',
]

# donor (v121) slides, 1-based: use case, system structure, technical solution, knowledge tree, JSON file
DONOR_SLIDES = [5, 6, 7, 8, 9]

deck = Presentation(BASE)
donor = Presentation(DONOR)
assert len(deck.slides) == 15, 'expected the 15-slide v109'
assert len(donor.slides) == 15, 'expected the 15-slide v121'
base = list(deck.slides)


def text_shapes(container):
    for shape in container:
        if shape.shape_type == 6:
            yield from text_shapes(shape.shapes)
        elif shape.has_text_frame:
            yield shape


def set_paragraph(paragraph, text):
    runs = paragraph.runs
    runs[0].text = text
    for run in runs[1:]:
        run.text = ''


def table_of(slide):
    return next(shape for shape in slide.shapes if getattr(shape, 'has_table', False) and shape.has_table)


def fill_table(frame, rows, size=None):
    table = frame.table
    while len(table.rows) < len(rows):
        table._tbl.append(copy.deepcopy(list(table.rows)[-1]._tr))
    while len(table.rows) > len(rows):
        table._tbl.remove(list(table.rows)[-1]._tr)
    for row, texts in zip(table.rows, rows):
        for cell, text in zip(row.cells, texts):
            set_paragraph(cell.text_frame.paragraphs[0], text)
            if size:
                for paragraph in cell.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = Pt(size)


def copy_slide(source):
    """Copy a slide (from this deck or another) to the end of the deck; images become this deck's own parts."""
    blank = next(layout for layout in deck.slide_layouts if layout.name == 'Blank')
    new = deck.slides.add_slide(blank)
    for shape in list(new.shapes):
        shape._element.getparent().remove(shape._element)
    renamed = {}
    for rel_id, rel in source.part.rels.items():
        if rel.reltype.endswith('/image'):
            _, renamed[rel_id] = new.part.get_or_add_image_part(io.BytesIO(rel.target_part.blob))
        elif rel.reltype.endswith('/hyperlink'):
            renamed[rel_id] = new.part.relate_to(rel.target_ref, rel.reltype, is_external=True)
    background = source._element.cSld.bg
    if background is not None:
        new._element.cSld.insert(0, copy.deepcopy(background))
    for shape in source.shapes:
        element = copy.deepcopy(shape._element)
        for node in element.iter():
            for attribute in ('embed', 'link', 'id'):
                key = '{%s}%s' % (R_NS, attribute)
                if node.get(key) in renamed:
                    node.set(key, renamed[node.get(key)])
        new.shapes._spTree.append(element)
    return new


def retitle(slide, old, new):
    title = next(shape for shape in text_shapes(slide.shapes) if shape.text_frame.text == old)
    set_paragraph(title.text_frame.paragraphs[0], new)
    underline = next(shape for shape in slide.shapes if shape.name == 'AutoShape 15')
    underline.width = Emu(int(underline.width * len(new) / len(old)))


def set_fill(cell, colour):
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall('{%s}solidFill' % A_NS):
        tc_pr.remove(old)
    if colour:
        fill = etree.SubElement(tc_pr, '{%s}solidFill' % A_NS)
        etree.SubElement(fill, '{%s}srgbClr' % A_NS).set('val', colour)


# 1. title slide date
date = next(shape for shape in text_shapes(base[0].shapes) if shape.text_frame.text == DATE_OLD)
set_paragraph(date.text_frame.paragraphs[0], DATE_NEW)

# 2. problems slide = a copy of the «done this week» slide, made before that slide is rewritten
problems = copy_slide(base[3])
retitle(problems, 'ЭНЭ 7 ХОНОГТ ХИЙСЭН АЖИЛ', PROBLEM_TITLE)
frame = table_of(problems)
frame.top = Emu(Pt(200))
fill_table(frame, PROBLEMS, size=16)

# 3. done this week, 4. thesis writing
frame = table_of(base[3])
frame.top = Emu(Pt(195))
fill_table(frame, DONE, size=16)
fill_table(table_of(base[4]), THESIS)

# 5. the plan: W06 is this week
plan = table_of(base[11]).table
for row in list(plan.rows)[1:]:
    week = row.cells[0].text.strip()
    if week in PLAN_ROWS:
        for cell, text in zip(row.cells, PLAN_ROWS[week]):
            set_paragraph(cell.text_frame.paragraphs[0], text)
    for cell in row.cells:
        set_fill(cell, HIGHLIGHT if week == 'W06' else None)

# 6. next week
box = next(shape for shape in base[13].shapes if shape.name == 'TextBox 16')
paragraphs = box.text_frame.paragraphs
while len(paragraphs) < len(NEXT):
    box.text_frame._txBody.append(copy.deepcopy(paragraphs[-1]._p))
    paragraphs = box.text_frame.paragraphs
for paragraph in paragraphs[len(NEXT):]:
    paragraph._p.getparent().remove(paragraph._p)
for paragraph, text in zip(box.text_frame.paragraphs, NEXT):
    set_paragraph(paragraph, text)

# 7. the teacher-corrected slides from v121
donor_slides = list(donor.slides)
borrowed = [copy_slide(donor_slides[number - 1]) for number in DONOR_SLIDES]

# 8. order: 1–5 of v109, 5 borrowed, problems, plan 1/2, plan 2/2, next week, thanks
order = base[:5] + borrowed + [problems] + base[11:15]
drop = [slide for slide in base if slide not in order]
id_list = deck.slides._sldIdLst
order_ids = [slide.slide_id for slide in order]
drop_ids = [slide.slide_id for slide in drop]
entries = {int(entry.get('id')): entry for entry in id_list}
for entry in list(id_list):
    id_list.remove(entry)
for slide_id in order_ids:
    id_list.append(entries[slide_id])
for slide_id in drop_ids:
    deck.part.drop_rel(entries[slide_id].get('{%s}id' % R_NS))

# 9. page numbers
for number, slide in enumerate(order, 1):
    for shape in text_shapes(slide.shapes):
        if shape.text_frame.text.strip().isdigit() and shape.top > Emu(Pt(650)) and shape.left > Emu(Pt(1100)):
            set_paragraph(shape.text_frame.paragraphs[0], str(number))

deck.save(OUT)
print('saved', OUT, len(deck.slides), 'slides')
