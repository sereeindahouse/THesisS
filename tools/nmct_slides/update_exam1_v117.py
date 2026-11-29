"""Examination No.1 deck v116 -> v117 (2026-11-30). Only slides 2, 7 and 8 change.

    python tools/nmct_slides/update_exam1_v117.py runtime/pylibs <v116.pptx> <v117.pptx>

The user (11/30): the rationale need not rest on an outside study; a problem seen inside the school is enough, but it
must stay general and not circle one thing (11/29 it swung from «where is the room» to one study's 29%/94% to one
sentence about scattered data). The main aim stated 11/29: ease the work of the reception and the school staff.
Slide 2 therefore reads: who asks and where the information lies (rationale) -> staff explain the same thing again and
again (problem) -> the approved goal and the four approved objectives, word for word.

Slides 7 and 8 get the current progress back as bars, with numbers that can be counted and shown:
- information: 8 of 10 kinds in the system (career centre and dormitory still to come) -> 80%;
- system: 3 of 8 parts work (asking in writing; a sourced answer or where to go; asking by voice and hearing the
  answer) -> 38%. The user chose this count (11/30) because the supervisor has followed the system only since 11/27;
- theory: 12 of the 46 papers on the reading list read by the user (WEEKLY-PLAN ✅) -> 26%;
- Word report: 3 of 10 writing steps (chapters 1-3 drafted) -> 30%;
- real reception questions and the final evaluation: 0% (2027).
Measured indicators (8/10, 27/27, 0.72 s) stay in the table of slide 7. Bars are shapes, not a native chart (Canva
draws a native chart's labels over the bars).
"""
import sys

sys.path.insert(0, sys.argv[1])
sys.stdout.reconfigure(encoding='utf-8')
from pptx import Presentation                                    # noqa: E402
from pptx.dml.color import RGBColor                              # noqa: E402
from pptx.enum.shapes import MSO_SHAPE                           # noqa: E402
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN                  # noqa: E402
from pptx.util import Emu, Pt                                    # noqa: E402

BASE, OUT = sys.argv[2:4]
FONT = 'Times New Roman'
BLACK = RGBColor(0, 0, 0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
NAVY = RGBColor(0x1F, 0x3A, 0x93)
GREY = RGBColor(0x55, 0x55, 0x55)
CARD_F, CARD_D = RGBColor(0xE8, 0xEE, 0xF7), RGBColor(0xC9, 0xD3, 0xE6)
LIGHT = RGBColor(0xF3, 0xF6, 0xFB)
SKY = RGBColor(0x00, 0x9F, 0xE3)
L, R = 1_911_057, 16_300_000
TOP = 2_500_000

prs = Presentation(BASE)
cover, s_reason, s_research, s_method, s_system, s_tree, s_results, s_plan, s_thanks = list(prs.slides)


def clear_body(slide):
    """Keep the frame (logo and title groups, title underline, page number); remove the rest."""
    for item in list(slide.shapes):
        if item.shape_type == 6 or item.name in ('AutoShape 15', 'AutoShape 9', 'TextBox 17', 'TextBox 10'):
            continue
        item._element.getparent().remove(item._element)


def text(slide, x, y, w, h, lines, size=16, color=BLACK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         space=4):
    box = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = Emu(0)
    for k, line in enumerate([lines] if isinstance(lines, str) else lines):
        paragraph = frame.paragraphs[0] if k == 0 else frame.add_paragraph()
        paragraph.alignment = align
        paragraph.space_after = Pt(space)
        for part, opts in (line if isinstance(line, list) else [(line, {})]):
            run = paragraph.add_run()
            run.text = part
            run.font.name = FONT
            run.font.size = Pt(opts.get('size', size))
            run.font.bold = opts.get('bold', bold)
            run.font.color.rgb = opts.get('color', color)
    return box


def card(slide, x, y, w, h, fill, line, name, radius=0.08, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    box = slide.shapes.add_shape(shape, Emu(x), Emu(y), Emu(w), Emu(h))
    box.fill.solid()
    box.fill.fore_color.rgb = fill
    if line is None:
        box.line.fill.background()
    else:
        box.line.color.rgb = line
        box.line.width = Pt(1.25)
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        box.adjustments[0] = radius
    box.shadow.inherit = False
    box.name = name
    return box


def notes(slide, words):
    slide.notes_slide.notes_text_frame.text = words


# Progress counted from things that can be listed and shown (see the module note).
PROGRESS = [('Мэдээлэл цуглуулах', '10 төрлийн 8', 80),
            ('Систем хөгжүүлэх', '8 хэсгийн 3', 38),
            ('Word тайлан бичих', '10 алхмын 3', 30),
            ('Онол, судалгааны тойм', '46 өгүүллийн 12', 26),
            ('Ресепшний бодит асуулт', '2027 онд', 0),
            ('Эцсийн үнэлгээ', '2027 онд', 0)]

# ------------------------------------------------------------------------ slide 2: rationale and problem, general
# Only the rationale and problem cards are redrawn; the goal card, arrows and the four objectives stay as they are.
for item in list(s_reason.shapes):
    words = item.text_frame.text.strip() if item.has_text_frame else ''
    if item.name in ('Card ҮНДЭСЛЭЛ', 'Card АСУУДАЛ'):
        box = item
        continue
    if (words.startswith('29%') or words.startswith('Их сургуулийн тухай') or words.startswith('ШМТК-ийн мэдээлэл')
            or words.startswith('* Сургалтын албаны')):
        item._element.getparent().remove(item._element)
cards = {item.name: item for item in s_reason.shapes if item.name.startswith('Card ')}
reason, problem = cards['Card ҮНДЭСЛЭЛ'], cards['Card АСУУДАЛ']
pad = 260_000
x0, w0 = reason.left + pad, reason.width - 2 * pad
text(s_reason, x0, reason.top + 580_000, w0, 420_000, 'Мэдээлэл ажилтнаар дамждаг', 18, NAVY, True)
text(s_reason, x0, reason.top + 1_120_000, w0, 1_900_000,
     ['• Ирсэн оюутан, элсэгч, эцэг эх мэдээллээ ресепшн, бусад ажилтнаас асууж авдаг*',
      '• Мэдээлэл вэб сайт, сургуулийн дотоод хүснэгтэд тархсан',
      '• 1-р давхрын цаасан мэдээллээс хариултаа олдоггүй*'], 14, space=6)
text(s_reason, problem.left + pad, problem.top + 640_000, problem.width - 2 * pad, 2_400_000,
     ['Ресепшн болон сургуулийн ажилтнууд ижил мэдээллийг өөр өөр хүнд давтан тайлбарлахад ажлын цагаа '
      'зарцуулдаг*.'], 17)
objective_bottom = max(item.top + item.height for item in s_reason.shapes if item.name.startswith('Objective'))
text(s_reason, L, objective_bottom + 170_000, R - L, 400_000,
     ['* Сургалтын албаны ажилтнуудтай хийсэн уулзалт (2026.11.09), ресепшний ажилтны мэдээлэл (2026.11.12).'], 11, GREY)
notes(s_reason, 'Яагаад энэ сэдэв вэ гэвэл: сургуульд ирсэн оюутан, элсэгч, эцэг эх хэрэгтэй мэдээллээ ресепшн болон бусад '
      'ажилтнаас асууж авдаг. Мэдээлэл нэг газар биш, вэб сайт болон сургуулийн дотоод хүснэгтэд тархсан, нэгдүгээр давхрын '
      'цаасан мэдээллээс хүмүүс хариултаа олдоггүй гэж сургалтын алба хэлсэн. Иймээс шийдэх асуудал нь ресепшн, сургуулийн '
      'ажилтнууд ижил мэдээллийг давтан тайлбарлахад цагаа зарцуулдаг явдал. Зорилго: Монголоор бичиж эсвэл ярьж асуухад '
      'сургуулийн баримтаас хариулт өгч, дуугаар уншдаг систем хөгжүүлэх. Үүний тулд дөрвөн зорилт тавьсан. Зорилт бүр '
      'хүлээгдэж буй үр дүнгийн хүснэгтэд мөртэй. (60 сек)')

# ------------------------------------------------------------------------ slide 7: results table + current progress
# The table stays; the two cards lose the «room, teacher, office» focus; the right side shows the current progress.
for item in list(s_results.shapes):
    if item.has_table or item.shape_type == 6 or item.name in ('AutoShape 15', 'AutoShape 9', 'TextBox 17', 'TextBox 10'):
        continue
    words = item.text_frame.text.strip() if item.has_text_frame else ''
    if item.name.startswith('Card '):
        continue
    if words in ('БҮТЭЭГДЭХҮҮН', 'АЧ ХОЛБОГДОЛ'):
        continue
    item._element.getparent().remove(item._element)
grid = next(item for item in s_results.shapes if item.has_table)
tw = grid.width
cards7 = sorted((item for item in s_results.shapes if item.name.startswith('Card ')), key=lambda item: item.left)
gy, card_h = cards7[0].top, cards7[0].height
bodies = ('Ресепшний дэлгэц ба гар утаснаас нээгддэг, Монголоор бичгээр, дуугаар асуудаг вэб туслах ба диплом',
          'Ресепшн, сургуулийн ажилтан ижил мэдээллийг давтан тайлбарлах нь багасаж, ирсэн хүн мэдээллээ өөрөө авна')
for item, body in zip(cards7, bodies):
    text(s_results, item.left + 180_000, gy + 500_000, item.width - 360_000, 900_000, body, 14)
chart_x = L + tw + 400_000
chart_w = R - chart_x
text(s_results, chart_x, TOP, chart_w, 400_000, 'ОДООГИЙН ЯВЦ (ТООЛСОН)', 14, SKY, True)
step = (gy + card_h - TOP - 500_000) // len(PROGRESS)
label_h, bar_h = 300_000, 230_000
track_w = chart_w - 750_000
for k, (label, basis, value) in enumerate(PROGRESS):
    y = TOP + 500_000 + k * step
    text(s_results, chart_x, y, chart_w, label_h, [[(label, {'bold': True}), ('  ·  ' + basis, {'color': GREY, 'size': 12})]], 13)
    card(s_results, chart_x, y + label_h, track_w, bar_h, CARD_F, None, 'Track ' + label, shape=MSO_SHAPE.RECTANGLE)
    if value:
        card(s_results, chart_x, y + label_h, int(track_w * value / 100), bar_h, NAVY, None, 'Bar ' + label,
             shape=MSO_SHAPE.RECTANGLE)
    text(s_results, chart_x + track_w + 120_000, y + label_h - 20_000, 630_000, bar_h + 40_000, f'{value}%', 14,
         NAVY, True, anchor=MSO_ANCHOR.MIDDLE)
text(s_results, L, gy + card_h + 150_000, R - L, 600_000,
     ['* Хариултын зөв хувийг 2027 онд ресепшнд асуусан, системийг засахад ашиглаагүй бодит асуултаар хэмжинэ.   '
      '** Үндсэн систем, бичгээр асуусан 30 асуултын медиан (2026.11.29).   '
      'Систем: бичгээр асуух; эх сурвалжтай хариулт, олдоогүй бол хандах газар; дуугаар асуух, сонсох — 8 хэсгийн 3.'],
     11, GREY)
notes(s_results, 'Зорилт бүрийг тоогоор хэмжинэ. Эхний зорилтын хувьд системд оруулах сургуулийн мэдээллийн арван төрлөөс найм нь '
      'орсон — карьерын төв, дотуур байрны мэдээлэл үлдсэн; мэдлэгийн модны 27 дэд сэдэв бүгдэд мэдээлэл орсон. Хариултын зөв '
      'хувийг ресепшнд асуусан бодит асуултаар 2027 онд хэмжинэ. Бичгээр асуухад хариу одоо 0.72 секундэд гарч байна. Баруун '
      'талд ажил бүрийн одоогийн явцыг тоолж харуулав: мэдээлэл 80 хувь; систем 8 хэсгийн 3 нь ажиллаж байна — бичгээр асуух, '
      'эх сурвалжтай хариулт ба олдоогүй үед хандах газар, дуугаар асуух; аргыг харьцуулах, ажилтан мэдээлэл шинэчлэх, '
      'ресепшнд суулгах, бодит асуултаар үнэлж засах нь үлдсэн. Онол — 46 өгүүллийн 12, Word — 10 алхмын 3. (60 сек)')

# ------------------------------------------------------------------------ slide 8: the plan with a progress column
months = sorted((item for item in s_plan.shapes if item.name.startswith('Month')), key=lambda item: item.left)
gantt_x = months[0].left if months else 6_230_000
col_w = 1_000_000
col_x = gantt_x - col_w - 120_000
for item in s_plan.shapes:
    if item.has_text_frame and item.left < 2_100_000 and item.text_frame.text.strip():
        item.width = Emu(col_x - item.left - 60_000)
if months:
    text(s_plan, col_x, months[0].top, col_w, months[0].height, 'Явц', 14, NAVY, True, align=PP_ALIGN.RIGHT,
         anchor=MSO_ANCHOR.MIDDLE)
rows8 = {'Шаардлага': 80, 'Систем хөгжүүлэх': 38, 'Ресепшний бодит': 0, 'Онол': 26, 'Эцсийн үнэлгээ': 0, 'Word': 30}
labels = [item for item in s_plan.shapes if item.has_text_frame and item.left < 2_100_000]
for start, value in rows8.items():
    label = next(item for item in labels if item.text_frame.text.strip().startswith(start))
    # Same top as the label's first line (its text box keeps PowerPoint's default inner margin).
    text(s_plan, col_x, label.top + label.text_frame.margin_top, col_w, label.height, f'{value}%', 14, NAVY, True,
         align=PP_ALIGN.RIGHT)
legend_bottom = max(item.top + item.height for item in s_plan.shapes if item.top < 9_300_000 and item.top > 7_000_000)
text(s_plan, L, legend_bottom + 200_000, R - L, 500_000,
     ['Явц: мэдээлэл — 10 төрлийн 8 (карьерын төв, дотуур байр үлдсэн); систем — 8 хэсгийн 3; онол — 46 өгүүллийн 12; '
      'Word — 10 алхмын 3 (1–3-р бүлгийн ноорог).'], 11, GREY)
notes(s_plan, 'Төлөвлөгөөг 5-р сар хүртэл сар бүрээр харуулав. Ногоон нь хийгдсэн ажил, цэнхэр нь төлөвлөсөн, Word тайланг тусдаа '
      'мөрөөр, үзлэг, хамгаалалтыг улбар шар ромбоор. Зүүн талын хувь нь ажил бүрийн одоогийн явц: мэдээлэл 80 хувь — арван '
      'төрлөөс найм; систем 38 хувь — найман хэсгээс гурав нь ажиллаж байна; онол 26 хувь; Word 30 хувь. 12-р сард хайлт, '
      'хариулт сонгох аргыг харьцуулна; 2-р сард ресепшнээс бодит асуулт цуглуулж, түүний дараа эцсийн үнэлгээ; 3-р сард 40 '
      'хүртэл хуудастай бүтэн ноорог. Үзлэг, хамгаалалтын огноог тэнхим тогтооно. (50 сек)')

# v116 still carries the two removed slides as unreachable-from-the-list parts; python-pptx renumbers the listed slides
# on save, so their names would clash (a duplicate zip entry, LibreOffice refuses the file). Give them other names.
from pptx.opc.packuri import PackURI                             # noqa: E402
listed = {slide.part for slide in prs.slides}
for k, part in enumerate(list(prs.part.package.iter_parts())):
    name = str(part.partname)
    if name.startswith('/ppt/slides/slide') and part not in listed:
        part.partname = PackURI('/ppt/slides/unlisted%d.xml' % (k + 1))
prs.save(OUT)
print('saved', OUT, len(prs.slides), 'slides')
