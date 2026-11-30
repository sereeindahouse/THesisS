"""Examination No.1 deck v118 -> v119 (2026-11-30): two more methodology slides.

    python tools/nmct_slides/update_exam1_v119.py runtime/pylibs <v118.pptx> <v119.pptx>

The user (11/30): «add use case diagram in ppt, we more focus on section 3 арга зүй, so add graphs and other». Two
slides are added; nothing else is redrawn:
  5  «USE CASE ДИАГРАММ» — the thesis's Figure 1.1 (thesis/Figures/usecase_diagram.tex) with the same words and the
     same colours (thesis/Figures/palette.tex): visitor blue, referral violet, outside services orange, staff green;
     «actor» rectangles, equal ovals on a grid, only horizontal and vertical lines (Canva shows rotated lines
     differently, 11/16), every shape editable (the user, 11/20: «диаграммыг би өөрөө засдаг болмоор байна»);
  8  «АРГА ЗҮЙ: МЭДЭЭЛЛИЙН САН БА ҮНЭЛГЭЭ» — left, stored answers per knowledge-tree area as bars drawn with shapes
     (a native chart's labels are drawn over the bars in Canva, 11/30), values from thesis Table 4.2 (2026.11.30);
     right, the two levels of evaluation of thesis 3.6 and the four classes every answer is put in (no numbers
     inside the diagram, the teacher 11/23).
The new slides copy the frame (logo, title, underline, page number) of the knowledge-tree slide; the page numbers of
all slides are renumbered.
"""
import copy
import sys

sys.path.insert(0, sys.argv[1])
sys.stdout.reconfigure(encoding='utf-8')
from pptx import Presentation                                    # noqa: E402
from pptx.dml.color import RGBColor                              # noqa: E402
from pptx.enum.dml import MSO_LINE                               # noqa: E402
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE            # noqa: E402
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN                  # noqa: E402
from pptx.oxml.ns import qn                                      # noqa: E402
from pptx.util import Emu, Pt                                    # noqa: E402

BASE, OUT = sys.argv[2:4]
FONT = 'Times New Roman'
# thesis/Figures/palette.tex
BLUE, BLUE_S, BLUE_D = 'BBDEFB', '64B5F6', '0D47A1'
ORANGE, ORANGE_L, ORANGE_D = 'FFB74D', 'FFE0B2', 'BF360C'
GREEN, GREEN_S, GREEN_D = 'C8E6C9', '81C784', '1B5E20'
VIOLET, VIOLET_D = 'E1BEE7', '6A1B9A'
NAVY, GREY = '1F3A93', '555555'
L, R, TOP, BOTTOM = 1_911_057, 16_300_000, 2_450_000, 9_300_000

deck = Presentation(BASE)
slides = list(deck.slides)
assert len(slides) == 9, 'expected the 9-slide v118'
tree = slides[5]
assert 'МЭДЛЭГИЙН МОД' in tree._element.xml


def rgb(value):
    return RGBColor.from_string(value)


def node(slide, kind, left, top, width, height, lines, fill, border, colour='000000', name=None):
    """One editable shape with centred text; lines = [(text, point size, bold)]."""
    shape = slide.shapes.add_shape(kind, Emu(int(left)), Emu(int(top)), Emu(int(width)), Emu(int(height)))
    if name:
        shape.name = name
    if fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = rgb(fill)
    else:
        shape.fill.background()
    if border:
        shape.line.color.rgb = rgb(border)
        shape.line.width = Pt(1.25)
    else:
        shape.line.fill.background()
    style = shape._element.find(qn('p:style'))        # theme style brings a shadow and white text; all is explicit
    if style is not None:
        shape._element.remove(style)
    frame = shape.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_left = frame.margin_right = Emu(40000)
    frame.margin_top = frame.margin_bottom = Emu(10000)
    for index, (text, size, bold) in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = PP_ALIGN.CENTER
        run = paragraph.add_run()
        run.text = text
        run.font.name, run.font.size, run.font.bold = FONT, Pt(size), bold
        run.font.color.rgb = rgb(colour)
    return shape


def line(slide, x1, y1, x2, y2, dashed=False, arrow=False, colour='000000', width=1.25):
    connector = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Emu(int(x1)), Emu(int(y1)), Emu(int(x2)), Emu(int(y2)))
    connector.line.color.rgb = rgb(colour)
    connector.line.width = Pt(width)
    if dashed:
        connector.line.dash_style = MSO_LINE.DASH
    style = connector._element.find(qn('p:style'))
    if style is not None:
        connector._element.remove(style)
    if arrow:
        ln = connector.line._get_or_add_ln()
        ln.append(ln.makeelement(qn('a:tailEnd'), {'type': 'triangle', 'w': 'med', 'len': 'med'}))
    return connector


def label(slide, left, top, width, height, text, size=12, bold=False, colour='000000', align=PP_ALIGN.CENTER,
          anchor=MSO_ANCHOR.MIDDLE):
    box = slide.shapes.add_textbox(Emu(int(left)), Emu(int(top)), Emu(int(width)), Emu(int(height)))
    frame = box.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = Emu(0)
    frame.vertical_anchor = anchor
    frame.word_wrap = True
    for index, part in enumerate(text.split('\n')):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = align
        run = paragraph.add_run()
        run.text = part
        run.font.name, run.font.size, run.font.bold = FONT, Pt(size), bold
        run.font.color.rgb = rgb(colour)
    return box


def legend(slide, left, top, entries, gap=330000):
    """Colour keys with their meaning, so colour is never the only carrier; `fills` lists every fill of an entry."""
    x = left
    for fills, border, text, width in entries:
        for fill in fills:
            node(slide, MSO_SHAPE.RECTANGLE, x, top + 40000, 240000, 170000, [], fill, border)
            x += 290000
        label(slide, x + 20000, top, width, 250000, text, size=12, align=PP_ALIGN.LEFT)
        x += 20000 + width + gap


def framed_slide(title, notes):
    """A new slide with the knowledge-tree slide's frame (logo, title group, underline, page number)."""
    slide = deck.slides.add_slide(tree.slide_layout)
    for shape in list(slide.shapes):                       # the layout's empty placeholders, if any
        shape._element.getparent().remove(shape._element)
    keep = [shape for shape in tree.shapes if shape.shape_type == 6 or shape.name in ('AutoShape 9', 'TextBox 10')]
    for shape in keep:
        element = copy.deepcopy(shape._element)
        for item in element.iter():                        # pictures in the frame point at the tree slide's images
            for attribute in (qn('r:embed'), qn('r:id'), qn('r:link')):
                old = item.get(attribute)
                if old:
                    relation = tree.part.rels[old]
                    item.set(attribute, slide.part.relate_to(relation.target_part, relation.reltype))
        slide.shapes._spTree.append(element)
    title_box = next(inner for shape in slide.shapes if shape.shape_type == 6 for inner in shape.shapes
                     if inner.has_text_frame and inner.text_frame.text.strip())
    runs = title_box.text_frame.paragraphs[0].runs
    runs[0].text = title
    for run in runs[1:]:
        run.text = ''
    slide.notes_slide.notes_text_frame.text = notes
    return slide


# ------------------------------------------------------------------ slide 5: the use case diagram (thesis Figure 1.1)
usecase = framed_slide(
    'USE CASE ДИАГРАММ',
    'Use case диаграммаар системийг хэн, юунд ашиглахыг харуулав. Зочин буюу оюутан, эцэг эх, ажил горилогч, нээлттэй '
    'өдөрлөгийн зочин бичгээр эсвэл дуугаар асууж, эх сурвалж, огноотой хариулт авна; хариулт олдохгүй бол хэнд, хаана '
    'хандахыг мэдэнэ; хариултыг дуугаар сонсож болно. Дуугаар асуухад яриа таних үйлчилгээ, сонсоход дуу үүсгэх үйлчилгээ '
    'оролцоно. Сургуулийн ажилтан хүснэгт оруулж, мэдээллийг шалгаж шинэчилнэ. (40 сек)')
X0, X1, Y0, Y1 = L, R, TOP, BOTTOM
ACTOR_W, ACTOR_H, UC_W, UC_H = 2_250_000, 1_050_000, 3_300_000, 800_000
BOX_L, BOX_R = X0 + ACTOR_W + 700_000, X1 - ACTOR_W - 700_000
BOX_B = Y1 - 520_000
PITCH = (BOX_B - Y0 - 480_000 - 120_000) / 5
ROW = [Y0 + 480_000 + PITCH * (index + 0.5) for index in range(5)]
UC1_L, UC2_L = BOX_L + 300_000, BOX_R - 300_000 - UC_W
UC1_R, UC2_R = UC1_L + UC_W, UC2_L + UC_W
LEFT_R, RIGHT_L = X0 + ACTOR_W, X1 - ACTOR_W
BUS_L, BUS_R = LEFT_R + 350_000, UC2_R + 180_000
ACTOR_X = X0 + ACTOR_W / 2
STAFF_Y = (ROW[2] + ROW[3]) / 2
node(usecase, MSO_SHAPE.RECTANGLE, BOX_L, Y0, BOX_R - BOX_L, BOX_B - Y0, [], 'F7F7F7', '000000', name='System boundary')
label(usecase, BOX_L, Y0 + 80_000, BOX_R - BOX_L, 320_000, 'Сургуулийн ухаалаг туслах', size=16, bold=True)
# associations: one vertical bus per side, horizontal stubs to each use case
line(usecase, LEFT_R, ROW[2], BUS_L, ROW[2])
line(usecase, BUS_L, ROW[0], BUS_L, ROW[4])
for y in ROW:
    line(usecase, BUS_L, y, UC1_L, y)
line(usecase, UC2_R, ROW[1], RIGHT_L, ROW[1])
line(usecase, UC2_R, ROW[4], RIGHT_L, ROW[4])
line(usecase, BUS_R, STAFF_Y, RIGHT_L, STAFF_Y)
line(usecase, BUS_R, ROW[2], BUS_R, ROW[3])
line(usecase, UC2_R, ROW[2], BUS_R, ROW[2])
line(usecase, UC2_R, ROW[3], BUS_R, ROW[3])
# generalisation: both visitor groups are a «Зочин» (hollow triangles at the general actor)
line(usecase, ACTOR_X, ROW[0] + ACTOR_H / 2, ACTOR_X, ROW[2] - ACTOR_H / 2 - 180_000)
line(usecase, ACTOR_X, ROW[4] - ACTOR_H / 2, ACTOR_X, ROW[2] + ACTOR_H / 2 + 180_000)
node(usecase, MSO_SHAPE.FLOWCHART_MERGE, ACTOR_X - 110_000, ROW[2] - ACTOR_H / 2 - 180_000, 220_000, 180_000, [],
     'FFFFFF', '000000')
node(usecase, MSO_SHAPE.ISOSCELES_TRIANGLE, ACTOR_X - 110_000, ROW[2] + ACTOR_H / 2, 220_000, 180_000, [], 'FFFFFF', '000000')
# «include» / «extend»
line(usecase, UC1_R, ROW[1], UC2_L, ROW[1], dashed=True, arrow=True)
line(usecase, UC1_R, ROW[4], UC2_L, ROW[4], dashed=True, arrow=True)
UC1_X = UC1_L + UC_W / 2
line(usecase, UC1_X, ROW[3] - UC_H / 2, UC1_X, ROW[2] + UC_H / 2, dashed=True, arrow=True)
GAP = UC2_L - UC1_R
label(usecase, UC1_R + (GAP - 900_000) / 2, ROW[1] - 330_000, 900_000, 240_000, '«include»', size=12)
label(usecase, UC1_R + (GAP - 900_000) / 2, ROW[4] - 330_000, 900_000, 240_000, '«include»', size=12)
label(usecase, UC1_X + 80_000, (ROW[2] + ROW[3]) / 2 - 120_000, 900_000, 240_000, '«extend»', size=12, align=PP_ALIGN.LEFT)
for index, text, fill, border in (
        (0, 'Бичгээр асуух', BLUE, BLUE_D), (1, 'Дуугаар асуух', BLUE, BLUE_D),
        (2, 'Эх сурвалж, огноотой хариулт авах', BLUE, BLUE_D),
        (3, 'Хэнд, хаана хандахыг мэдэх', VIOLET, VIOLET_D), (4, 'Хариултыг дуугаар сонсох', BLUE, BLUE_D)):
    node(usecase, MSO_SHAPE.OVAL, UC1_L, ROW[index] - UC_H / 2, UC_W, UC_H, [(text, 15, False)], fill, border,
         name='Use case ' + text)
for index, text, fill, border in (
        (1, 'Яриаг текст болгох', ORANGE_L, ORANGE_D), (2, 'Сургуулийн хүснэгт оруулах', GREEN, GREEN_D),
        (3, 'Мэдээллийг шалгаж шинэчлэх', GREEN, GREEN_D), (4, 'Текстийг дуу болгох', ORANGE_L, ORANGE_D)):
    node(usecase, MSO_SHAPE.OVAL, UC2_L, ROW[index] - UC_H / 2, UC_W, UC_H, [(text, 15, False)], fill, border,
         name='Use case ' + text)
ACTOR = ('«actor»', 11, False)
for y, lines, fill, border, left in (
        (ROW[0], [ACTOR, ('Өдөр тутмын зочин', 14, False), ('оюутан, эцэг эх, ажил горилогч', 11, False)], BLUE_S, BLUE_D, X0),
        (ROW[2], [ACTOR, ('Зочин', 14, False)], BLUE_S, BLUE_D, X0),
        (ROW[4], [ACTOR, ('Нээлттэй өдөрлөгийн зочин', 14, False), ('элсэгч, эцэг эх', 11, False)], BLUE_S, BLUE_D, X0),
        (ROW[1], [ACTOR, ('Яриа таних үйлчилгээ', 14, False), ('Gemini 3.5 Transcribe', 11, False)], ORANGE, ORANGE_D,
         RIGHT_L),
        (STAFF_Y, [ACTOR, ('Сургуулийн ажилтан', 14, False)], GREEN_S, GREEN_D, RIGHT_L),
        (ROW[4], [ACTOR, ('Дуу үүсгэх үйлчилгээ', 14, False), ('Edge TTS', 11, False)], ORANGE, ORANGE_D, RIGHT_L)):
    node(usecase, MSO_SHAPE.RECTANGLE, left, y - ACTOR_H / 2, ACTOR_W, ACTOR_H, lines, fill, border,
         name='Actor ' + lines[1][0])
legend(usecase, X0 + 600_000, Y1 - 300_000, [
    ([BLUE_S, BLUE], BLUE_D, 'зочин, зочны үйлдэл', 2_000_000),
    ([VIOLET], VIOLET_D, 'хэнд, хаана хандахыг мэдэх', 2_600_000),
    ([ORANGE, ORANGE_L], ORANGE_D, 'гадны үйлчилгээ, үйлдэл', 2_400_000),
    ([GREEN_S, GREEN], GREEN_D, 'ажилтан, мэдээлэл шинэчлэх', 2_500_000)])

# ------------------------------------------- slide 8: the information collected and how the system will be evaluated
data = framed_slide(
    'АРГА ЗҮЙ: МЭДЭЭЛЛИЙН САН БА ҮНЭЛГЭЭ',
    'Зүүн талд мэдлэгийн модны хүрээ тус бүрд хэдэн хадгалсан хариулт байгааг харуулав: хамгийн их нь карьер, хамтын '
    'ажиллагаа ба элсэлтийн хүрээ, арга хэмжээний хүрээнд одоогоор хадгалсан хариулт алга. Баруун талд үнэлгээний арга: '
    'хөгжүүлэлтийн шалгалтын асуултаар системийг засна; эцсийн үнэлгээг ресепшнд ирсэн хүмүүсийн бодит асуултаар, засахад '
    'ашиглаагүй асуултаар 2027 онд хийнэ. Хариулт бүрийг зөв, хагас зөв, буруу, хэт болгоомжилсон гэж ангилна. (40 сек)')
# left: stored answers per knowledge-tree area (thesis Table 4.2, 2026.11.30), bars drawn with shapes
AREAS = [('Сургуулийн тухай', 4), ('Элсэлт', 24), ('Сургалт, тэнхимүүд', 14), ('Оюутны амьдрал', 6),
         ('Карьер, хамтын ажиллагаа', 27), ('Мэдээ', 3), ('Арга хэмжээ', 0), ('Холбоо барих, байршил', 5)]
CHART_L, CHART_W = L, 7_300_000
label(data, CHART_L, TOP, CHART_W, 400_000, 'МЭДЛЭГИЙН МОДНЫ ХҮРЭЭ ТУС БҮРИЙН ХАДГАЛСАН ХАРИУЛТ', size=15, bold=True,
      colour=NAVY, align=PP_ALIGN.LEFT)
NAME_W, VALUE_W = 2_900_000, 520_000
TRACK_L = CHART_L + NAME_W + 120_000
TRACK_W = CHART_W - NAME_W - 120_000 - VALUE_W - 80_000
ROW_H, BAR_H = 690_000, 400_000
peak = max(value for _, value in AREAS)
for index, (area, value) in enumerate(AREAS):
    y = TOP + 620_000 + index * ROW_H
    label(data, CHART_L, y, NAME_W, BAR_H, area, size=14, align=PP_ALIGN.RIGHT)
    node(data, MSO_SHAPE.RECTANGLE, TRACK_L, y, TRACK_W, BAR_H, [], 'EEF2F8', None, name='Track ' + area)
    if value:
        node(data, MSO_SHAPE.RECTANGLE, TRACK_L, y, int(TRACK_W * value / peak), BAR_H, [], NAVY, None, name='Bar ' + area)
    label(data, TRACK_L + TRACK_W + 80_000, y, VALUE_W, BAR_H, str(value), size=14, bold=True, colour=NAVY,
          align=PP_ALIGN.LEFT)
label(data, CHART_L, TOP + 620_000 + len(AREAS) * ROW_H + 40_000, CHART_W, 520_000,
      'Нийт 83 хадгалсан хариулт; вэб сайтын 106 хуудас, сургуулийн хүснэгтийн 900 мөр мөн модны хүрээнд оноогдсон '
      '(дипломын Хүснэгт 4.2, 2026.11.30).', size=11, colour=GREY, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP)

# right: the two levels of evaluation (thesis 3.6) and the four classes of an answer
RX = L + CHART_W + 700_000
RW = R - RX
label(data, RX, TOP, RW, 400_000, 'СИСТЕМИЙГ ҮНЭЛЭХ АРГА', size=15, bold=True, colour=NAVY, align=PP_ALIGN.LEFT)
BOX_W, BOX_H = (RW - 500_000) / 2, 1_350_000
left_box = node(data, MSO_SHAPE.ROUNDED_RECTANGLE, RX, TOP + 600_000, BOX_W, BOX_H,
                [('Хөгжүүлэлтийн шалгалт', 15, True), ('сургуулийн мэдээллийн, өрөө, анги, багшийн', 12, False),
                 ('болон хариултгүй асуултаар системийг засах', 12, False)], BLUE, BLUE_D, name='Eval development')
right_box = node(data, MSO_SHAPE.ROUNDED_RECTANGLE, RX + BOX_W + 500_000, TOP + 600_000, BOX_W, BOX_H,
                 [('Эцсийн үнэлгээ', 15, True), ('ресепшнд ирсэн хүмүүсийн бодит асуулт,', 12, False),
                  ('засахад ашиглаагүй', 12, False)], GREEN, GREEN_D, name='Eval final')
line(data, RX + BOX_W, TOP + 600_000 + BOX_H / 2, RX + BOX_W + 500_000, TOP + 600_000 + BOX_H / 2, arrow=True)
# the answer of every question is compared with the marked correct answer and put in one of four classes
MID_Y = TOP + 600_000 + BOX_H + 250_000
step = node(data, MSO_SHAPE.ROUNDED_RECTANGLE, RX, MID_Y + 250_000, RW, 800_000,
            [('Хариулт бүрийг урьдчилан тэмдэглэсэн зөв хариулттай тулгах', 14, True)], 'F7F7F7', '000000',
            name='Eval compare')
for box_x in (RX, RX + BOX_W + 500_000):     # both levels compare every answer the same way
    line(data, box_x + BOX_W / 2, TOP + 600_000 + BOX_H, box_x + BOX_W / 2, MID_Y + 250_000, arrow=True)
CLASSES = [('Зөв', 'асуусан утга бүрэн, эх сурвалж зөв', BLUE, BLUE_D),
           ('Хагас зөв', 'асуусан утгын зарим нь дутуу', 'FFF3C4', 'B08800'),
           ('Буруу', 'буруу утга, асуултад хамааралгүй', 'F8D0D0', 'B71C1C'),
           ('Хэт болгоомжилсон', 'мэдээлэлд байсан ч хариулалгүй чиглүүлсэн', VIOLET, VIOLET_D)]
CY = MID_Y + 250_000 + 800_000 + 450_000
CW = (RW - 3 * 200_000) / 4
BUS_Y = CY - 220_000
line(data, RX + RW / 2, MID_Y + 250_000 + 800_000, RX + RW / 2, BUS_Y)
line(data, RX + CW / 2, BUS_Y, RX + RW - CW / 2, BUS_Y)
for index, (name, meaning, fill, border) in enumerate(CLASSES):
    x = RX + index * (CW + 200_000)
    line(data, x + CW / 2, BUS_Y, x + CW / 2, CY, arrow=True)
    node(data, MSO_SHAPE.ROUNDED_RECTANGLE, x, CY, CW, 1_450_000, [(name, 12, True), (meaning, 11, False)], fill, border,
         name='Class ' + name)
label(data, RX, CY + 1_450_000 + 150_000, RW, 700_000,
      'Хариулт нь мэдээлэлд ороогүй асуултад хариулт зохиолгүй, хэнд, хаана хандахыг заасан эсэхийг тусад нь тэмдэглэнэ; '
      'тоон шалгуур — дараагийн слайдад.', size=11, colour=GREY, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP)


# ------------------------------------------------------------------ order and page numbers
def place(slide, index):
    ids = deck.slides._sldIdLst
    entry = next(item for item in ids if deck.part.related_part(item.rId) is slide.part)
    ids.remove(entry)
    ids.insert(index, entry)


place(usecase, 4)     # after «Судалгааны арга зүй»
place(data, 7)        # after the knowledge tree
for number, slide in enumerate(deck.slides, 1):
    for shape in slide.shapes:
        if (shape.has_text_frame and shape.text_frame.text.strip().isdigit() and shape.left > 15_000_000
                and shape.top > 9_000_000):
            runs = shape.text_frame.paragraphs[0].runs
            runs[0].text = str(number)
            for run in runs[1:]:
                run.text = ''
titles = []
for slide in deck.slides:
    found = [inner.text_frame.text.strip() for shape in slide.shapes if shape.shape_type == 6 for inner in shape.shapes
             if inner.has_text_frame and inner.text_frame.text.strip()]
    titles.append(found[0][:40] if found else '—')
deck.save(OUT)
print('\n'.join(f'{number}. {title}' for number, title in enumerate(titles, 1)))
print('saved', OUT)
