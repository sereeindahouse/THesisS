"""Examination No.1 deck v112 -> v113 (2026-11-29), after the user's own audit of chapter 3 and the deck.

    python tools/nmct_slides/update_exam1_v113.py <pylibs> <v112.pptx> <v113.pptx> <progress.json>

- slide 2: rationale, problem and solution say where each claim comes from (reception staff, training office,
  the one-off chatbot observation, Atil et al. 2024 for answers written by a language model); no unexplained «5-аас 3».
- slide 8: the knowledge tree has the 8 website areas; teachers, classes and the timetable sit under their department,
  offices under the area they serve, rooms under «Холбоо барих, байршил» (user 11/29). Redrawn as editable shapes with
  horizontal and vertical lines only (the v112 lines were slanted and crossed the boxes), no numbers in the diagram.
- slide 9: no «12/02» collection (it is next year, per the plan); «(5+ хүн)» dropped like thesis Table 3.x.
- slide 10: the real-question collection moves to February; each row gets its current progress with the basis
  written under the chart (progress.json: {row label: [percent text, basis]}).
"""
import json
import sys

sys.path.insert(0, sys.argv[1])
sys.stdout.reconfigure(encoding='utf-8')
from pptx import Presentation                                    # noqa: E402
from pptx.dml.color import RGBColor                              # noqa: E402
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE            # noqa: E402
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN                  # noqa: E402
from pptx.util import Emu, Pt                                    # noqa: E402

BASE, OUT, PROGRESS = sys.argv[2:5]
FONT = 'Times New Roman'
BLACK = RGBColor(0, 0, 0)
NAVY = RGBColor(0x1F, 0x3A, 0x93)
GREY = RGBColor(0x55, 0x55, 0x55)
BLUE_F, BLUE_D = RGBColor(0xBF, 0xDB, 0xF7), RGBColor(0x1F, 0x5F, 0xA8)
GREEN_F, GREEN_D = RGBColor(0xC8, 0xE6, 0xC9), RGBColor(0x2E, 0x7D, 0x32)
PINK_F, PINK_D = RGBColor(0xE1, 0xBE, 0xE7), RGBColor(0x7B, 0x1F, 0xA2)
M = 1_000_000

prs = Presentation(BASE)
slides = list(prs.slides)


def shape(slide, shape_id):
    return next(s for s in slide.shapes if s.shape_id == shape_id)


def set_text(box, paragraphs, size, color=BLACK, bold=False):
    """Replace a text box's text, keeping the box; paragraphs: list of str."""
    frame = box.text_frame
    for paragraph in list(frame.paragraphs)[1:]:
        paragraph._p.getparent().remove(paragraph._p)
    first = frame.paragraphs[0]
    for run in list(first.runs):
        run._r.getparent().remove(run._r)
    for k, line in enumerate(paragraphs):
        paragraph = first if k == 0 else frame.add_paragraph()
        run = paragraph.add_run()
        run.text = line
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
        paragraph.space_after = Pt(6)


def node(slide, x, y, w, h, label, fill, line, size=15, bold=False, color=BLACK):
    box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(x), Emu(y), Emu(w), Emu(h))
    box.fill.solid()
    box.fill.fore_color.rgb = fill
    box.line.color.rgb = line
    box.line.width = Pt(1.5)
    box.adjustments[0] = 0.12
    box.shadow.inherit = False
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_left = frame.margin_right = Emu(90_000)
    for k, text in enumerate(label.split('\n')):
        paragraph = frame.paragraphs[0] if k == 0 else frame.add_paragraph()
        paragraph.alignment = PP_ALIGN.CENTER
        run = paragraph.add_run()
        run.text = text
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    box.name = 'Tree ' + label.replace('\n', ' ')
    return box


def seg(slide, x1, y1, x2, y2):
    """A horizontal or vertical line only (Canva redraws rotated lines differently)."""
    assert x1 == x2 or y1 == y2
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Emu(x1), Emu(y1), Emu(x2), Emu(y2))
    c.line.color.rgb = GREY
    c.line.width = Pt(1.5)
    c.name = 'Tree line'
    return c


def text(slide, x, y, w, h, line, size, color=BLACK, bold=False, align=PP_ALIGN.LEFT, italic=False):
    box = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Emu(0)
    for k, part in enumerate(line.split('\n')):
        paragraph = frame.paragraphs[0] if k == 0 else frame.add_paragraph()
        paragraph.alignment = align
        run = paragraph.add_run()
        run.text = part
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.italic = italic
        run.font.color.rgb = color
    return box


def connect(slide, parent, children, bus_x):
    """parent's right edge -> a vertical bus -> each child's left edge."""
    py = parent.top + parent.height // 2
    seg(slide, parent.left + parent.width, py, bus_x, py)
    ys = [child.top + child.height // 2 for child in children] + [py]
    if min(ys) != max(ys):
        seg(slide, bus_x, min(ys), bus_x, max(ys))
    for child in children:
        cy = child.top + child.height // 2
        seg(slide, bus_x, cy, child.left, cy)


# ---- slide 2: rationale with its sources ------------------------------------------------------------------
s2 = slides[1]
set_text(shape(s2, 24), ['Хэнд, хаана?'], 40, NAVY, True)
set_text(shape(s2, 25), ['Ресепшнд өдөр тутам асуудаг сэдэв: төлбөр, багштай холбогдох, ажлын анкет хаана бөглөх, '
                         'ярилцлагад хаана очих, давтлага*.'], 17)
set_text(shape(s2, 26), ['Мэдээлэл вэб сайт, албадын баримтад тархсан; ажилтнууд ижил мэдээллийг давтан тайлбарладаг, '
                         '1-р давхрын цаасан мэдээллээс хүмүүс хариултаа олдоггүй**.',
                         'Facebook чатбот ерөнхий асуултад хариулсан ч өрөөний дугаар, эх сурвалж хэлээгүй***.'], 17)
set_text(shape(s2, 27), ['Монголоор бичгээр, дуугаар асуухад сургуулийн мэдээллээс эх сурвалж, огноотой хариулж, '
                         'олдоогүй бол хандах алба, өрөөг заадаг туслах.',
                         'Хариултыг загвараар зохиохгүй — ижил асуултад ижил хариулт****.'], 17, RGBColor(0xFF, 0xFF, 0xFF))
set_text(shape(s2, 30), ['* Ресепшний ажилтны мэдээлснээр (2026.11.12).   ** Сургалтын албатай уулзалт (2026.11.09).   '
                         '*** 2026.11.26-ны нэг удаагийн ажиглалт.',
                         '**** Хэлний загварын хариулт ижил асуултад давталт бүрд өөрчлөгдөж болдог (Atil нар, 2024).'], 12, GREY)

# ---- slide 5: the MUST robot as the research found it (a 2026-11-25 clip; who built it is not public) --------
s5 = slides[4]
FIX5 = {'ШУТИС-ийн оюутны робот (2IP-2026)': 'ШУТИС-ийн робот (2026.11.25-ны бичлэг)',
        'Монгол, дэлгэцтэй': 'Монгол, дуугаар (бичлэгт)',
        'ШУТИС: үзэсгэлэнгийн бичлэг (2026.11)': 'ШУТИС: 2026.11.25-ны 25 секундын бичлэг'}


def fix_runs(text_frame):
    for paragraph in text_frame.paragraphs:
        for run in paragraph.runs:
            for old, new in FIX5.items():
                run.text = run.text.replace(old, new)


for sh in s5.shapes:
    if sh.has_table:
        for row in sh.table.rows:
            for cell in row.cells:
                fix_runs(cell.text_frame)
    elif sh.has_text_frame:
        fix_runs(sh.text_frame)

# ---- slide 8: the 8-area knowledge tree ------------------------------------------------------------------
s8 = slides[7]
keep = {'Group 2', 'Group 4', 'Group 6', 'AutoShape 9', 'TextBox 10'}
for sh in list(s8.shapes):
    if sh.name not in keep:
        sh._element.getparent().remove(sh._element)
AREAS = ['Сургуулийн тухай', 'Элсэлт', 'Сургалт, тэнхимүүд', 'Оюутны амьдрал', 'Карьер, хамтын ажиллагаа',
         'Мэдээ', 'Арга хэмжээ', 'Холбоо барих, байршил']
TOP, STEP, AH = int(2.55 * M), int(0.75 * M), int(0.60 * M)
areas = [node(s8, int(4.35 * M), TOP + k * STEP, int(3.35 * M), AH, name, BLUE_F, BLUE_D, 16, True, NAVY)
         for k, name in enumerate(AREAS)]
mid = (areas[0].top + areas[-1].top + AH) // 2
root = node(s8, int(1.80 * M), mid - int(0.55 * M), int(2.0 * M), int(1.1 * M), 'Сургуулийн\nмэдээлэл',
            PINK_F, PINK_D, 16, True)
connect(s8, root, areas, int(4.075 * M))

SH = int(0.55 * M)
SX, SW = int(8.35 * M), int(3.6 * M)


def sub(center, label, school):
    return node(s8, SX, center - SH // 2, SW, SH, label, GREEN_F if school else BLUE_F,
                GREEN_D if school else BLUE_D, 15)


s_offices = sub(areas[0].top + AH // 2, 'Удирдлага, алба', True)
s_prog = sub(int(3.65 * M), 'Хөтөлбөр, сургалтын хэлбэр', False)
s_cs = sub(int(4.40 * M), 'Компьютерын ухааны тэнхим', False)
s_other = sub(int(5.15 * M), 'Бусад тэнхимүүд', False)
s_rooms = sub(areas[7].top + AH // 2, 'Барилгын давхар, өрөө', True)
connect(s8, areas[0], [s_offices], int(8.025 * M))
connect(s8, areas[2], [s_prog, s_cs, s_other], int(8.025 * M))
connect(s8, areas[7], [s_rooms], int(8.025 * M))

CH = int(0.50 * M)
items = []
for k, (label, school) in enumerate([('Мэргэжил, хөтөлбөр', False), ('Багш, ажлын өрөө, имэйл', True),
                                     ('Анги бүлэг, ангийн өрөө', True), ('Хичээлийн хуваарь', True)]):
    center = int(3.35 * M) + k * int(0.60 * M)
    items.append(node(s8, int(12.60 * M), center - CH // 2, int(3.9 * M), CH, label,
                      GREEN_F if school else BLUE_F, GREEN_D if school else BLUE_D, 14))
connect(s8, s_cs, items, int(12.275 * M))
text(s8, SX, int(2.62 * M) - int(0.42 * M), SW, int(0.35 * M), 'Дэд сэдэв (жишээ)', 13, GREY, True)
text(s8, int(12.60 * M), int(2.68 * M), int(3.9 * M), int(0.35 * M), 'Нэг тэнхимийн мэдээлэл', 13, GREY, True)
for k, (fill, line, label) in enumerate([(BLUE_F, BLUE_D, 'вэб сайтаас авсан мэдээлэл'),
                                         (GREEN_F, GREEN_D, 'сургуулийн зүгээс өгсөн мэдээлэл')]):
    x = int(4.35 * M) + k * int(4.4 * M)
    key = s8.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(x), Emu(int(8.72 * M)), Emu(int(0.30 * M)), Emu(int(0.22 * M)))
    key.fill.solid()
    key.fill.fore_color.rgb = fill
    key.line.color.rgb = line
    key.shadow.inherit = False
    key.name = 'Legend ' + label
    text(s8, x + int(0.40 * M), int(8.66 * M), int(3.8 * M), int(0.35 * M), label, 13)

# ---- slide 9: expected results ---------------------------------------------------------------------------
s9 = slides[8]
for sh in s9.shapes:
    if sh.has_table:
        for row in sh.table.rows:
            for cell in row.cells:
                for paragraph in cell.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.text = run.text.replace(' (5+ хүн)', '')
set_text(shape(s9, 25), ['* Эцсийн үнэлгээ: ресепшнд ирсэн хүмүүсийн, системийг тааруулахад ашиглаагүй бодит асуулт '
                         '(2027 онд цуглуулна). Шалгуурыг 2026.11.27-нд тогтоов.'], 12, GREY)

# ---- slide 10: plan with current progress -----------------------------------------------------------------
s10 = slides[9]
progress = json.loads(open(PROGRESS, encoding='utf-8').read())
labels = {sh.text_frame.text.strip(): sh for sh in s10.shapes if sh.has_text_frame and sh.left < 2_100_000}
# The label column narrows for the progress column: the one long label is shortened (same task).
long_label = labels.pop('Дуу: олон хүний бичлэг, сонсголын шалгалт')
long_label.text_frame.paragraphs[0].runs[0].text = 'Дуу: олон хүний шалгалт'
for extra in long_label.text_frame.paragraphs[0].runs[1:]:
    extra._r.getparent().remove(extra._r)
labels['Дуу: олон хүний шалгалт'] = long_label
# The real-question collection: February, before the final evaluation (user 11/29: «we will do it next year»).
for sh in s10.shapes:
    if sh.name.startswith('Bar Ресепшний бодит'):
        feb = next(m for m in s10.shapes if m.name == 'Month 2-р сар')
        sh.left = feb.left + 5_000
        sh.width = int(feb.width * 20 / 28)
header = text(s10, int(5.05 * M), int(2.43 * M), int(1.10 * M), int(0.35 * M), 'Гүйцэтгэл', 13, NAVY, True, PP_ALIGN.RIGHT)
for label, (value, _basis) in progress['rows'].items():
    box = labels[label]
    box.width = Emu(int(3.05 * M))
    text(s10, int(5.05 * M), box.top, int(1.10 * M), box.height, value, 14, NAVY, True, PP_ALIGN.RIGHT)
text(s10, int(1.91 * M), int(8.62 * M), int(14.4 * M), int(0.75 * M),
     'Гүйцэтгэлийн үндэслэл (2026.11.29): ' + '; '.join(f'{label} — {basis}' for label, (_v, basis) in progress['rows'].items())
     + '. ' + progress['overall'], 10, GREY, italic=True)
prs.save(OUT)
print('saved', OUT)
