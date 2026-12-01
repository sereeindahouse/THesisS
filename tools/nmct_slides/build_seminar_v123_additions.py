"""Four slides to merge into the user's Canva seminar deck (2026-12-01, v123).

The user edited v122 in Canva (12 pages) and asked: the last slides as a work plan and next week's work (chosen: the
exam deck's Gantt chart + the monthly plan + «next 7 days», replacing the two 32-week tables), and one slide with
two screenshots of the working chat after the technical-solution slide. Next week: meet the training office, show
the 40 check questions, let them check how the system answers, and conclude.

    python tools/nmct_slides/build_seminar_v123_additions.py runtime/pylibs <v122> <v121> <shot1> <shot2> <out>
"""
import copy
import io
import sys

sys.path.insert(0, sys.argv[1])
from pptx import Presentation                                    # noqa: E402
from pptx.dml.color import RGBColor                              # noqa: E402
from pptx.enum.text import PP_ALIGN                              # noqa: E402
from pptx.util import Emu, Pt                                    # noqa: E402

V122, V121, SHOT1, SHOT2, OUT = sys.argv[2:7]
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'

SHOT_TITLE = 'СИСТЕМ АЖИЛЛАЖ БУЙ БАЙДАЛ'
CAPTIONS = [
    '«Соронзонболд багш хэн бэ, хаана байдаг вэ?» — албан тушаал, өрөө, имэйл, заадаг хичээл, '
    'өнөөдрийн хуваарь; доор нь мэдлэгийн модны аль хүрээнээс гарсныг заана',
    '«Номын сан хаана байдаг вэ?» — давхар, өрөө, ажлын цаг, ажилтан; эх сурвалж: сургуулиас өгсөн хүснэгт',
]
NEXT = [
    'Сургалтын албатай уулзаж 40 шалгах асуултаа үзүүлэх; систем хэрхэн хариулж буйг тэдээр шалгуулж, дүгнэлт гаргах',
    'Үзлэг №1-д бэлдэх: слайд, яриа, чатын үзүүлэн',
    'Судалгаа: SQuAD 2.0, Bruch нар (RRF), Монгол судалгааны 3 ажил',
]
PAGE_NUMBERS = [8, 10, 11, 12]          # their places in the user's deck after the merge

deck = Presentation(V122)
donor = Presentation(V121)
base = list(deck.slides)
assert len(base) == 15 and len(donor.slides) == 15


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


def copy_slide(source):
    blank = next(layout for layout in deck.slide_layouts if layout.name == 'Blank')
    new = deck.slides.add_slide(blank)
    for shape in list(new.shapes):
        shape._element.getparent().remove(shape._element)
    renamed = {}
    for rel_id, rel in source.part.rels.items():
        if rel.reltype.endswith('/image'):
            _, renamed[rel_id] = new.part.get_or_add_image_part(io.BytesIO(rel.target_part.blob))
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


next_week = base[13]                      # «ДАРААГИЙН 7 ХОНОГ» of v122

# 1. screenshots: a copy of the next-week slide, its list replaced by two pictures with captions
shots = copy_slide(next_week)
title = next(s for s in text_shapes(shots.shapes) if s.text_frame.text == 'ДАРААГИЙН 7 ХОНОГ')
set_paragraph(title.text_frame.paragraphs[0], SHOT_TITLE)
underline = next(s for s in shots.shapes if s.name == 'AutoShape 15')
underline.width = Emu(int(underline.width * len(SHOT_TITLE) / len('ДАРААГИЙН 7 ХОНОГ')))
listing = next(s for s in shots.shapes if s.name == 'TextBox 16')
listing._element.getparent().remove(listing._element)
left, top, width, gap = Pt(150), Pt(205), Pt(560), Pt(30)
for index, (picture, caption) in enumerate(zip((SHOT1, SHOT2), CAPTIONS)):
    x = left + index * (width + gap)
    shape = shots.shapes.add_picture(picture, x, top, width=width)
    shape.line.color.rgb = RGBColor(0xBF, 0xBF, 0xBF)
    box = shots.shapes.add_textbox(x, top + shape.height + Pt(12), width, Pt(80))
    frame = box.text_frame
    frame.word_wrap = True
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.LEFT
    run = paragraph.add_run()
    run.text = caption
    run.font.size = Pt(16)
    run.font.name = 'Arial'

# 2–3. Gantt chart and monthly plan from the exam deck (v121 slides 13, 14)
donor_slides = list(donor.slides)
gantt = copy_slide(donor_slides[12])
monthly = copy_slide(donor_slides[13])

# 4. next week
box = next(s for s in next_week.shapes if s.name == 'TextBox 16')
paragraphs = box.text_frame.paragraphs
while len(paragraphs) < len(NEXT):
    box.text_frame._txBody.append(copy.deepcopy(paragraphs[-1]._p))
    paragraphs = box.text_frame.paragraphs
for paragraph in paragraphs[len(NEXT):]:
    paragraph._p.getparent().remove(paragraph._p)
for paragraph, text in zip(box.text_frame.paragraphs, NEXT):
    set_paragraph(paragraph, text)
box.width = Pt(1100)

# keep only the four slides, in order
order = [shots, gantt, monthly, next_week]
order_ids = [s.slide_id for s in order]
id_list = deck.slides._sldIdLst
entries = {int(e.get('id')): e for e in id_list}
for entry in list(id_list):
    id_list.remove(entry)
for slide_id in order_ids:
    id_list.append(entries[slide_id])
for slide_id, entry in entries.items():
    if slide_id not in order_ids:
        deck.part.drop_rel(entry.get('{%s}id' % R_NS))

for number, slide in zip(PAGE_NUMBERS, order):
    for shape in text_shapes(slide.shapes):
        if shape.text_frame.text.strip().isdigit() and shape.top > Emu(Pt(650)) and shape.left > Emu(Pt(1100)):
            set_paragraph(shape.text_frame.paragraphs[0], str(number))

deck.save(OUT)
print('saved', OUT, len(deck.slides), 'slides')
