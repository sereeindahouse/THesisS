"""Examination No.1 deck v119 -> v120a / v120b (2026-11-30): two choices for the left half of slide 8.

    python tools/nmct_slides/update_exam1_v120.py runtime/pylibs <v119.pptx> <v120a.pptx> <v120b.pptx>

The user (11/30): «МЭДЛЭГИЙН МОДНЫ ХҮРЭЭ ТУС БҮРИЙН ХАДГАЛСАН ХАРИУЛТ — what does it mean, cannot understand»; the bars
showed only one of the three places an answer comes from. The user asked to see both other choices and pick one:
  a  «ЦУГЛУУЛСАН МЭДЭЭЛЛИЙН ЭХ СУРВАЛЖ» — what was collected, by source, with its count (thesis Table 4.1; the
     prepared question-answers from Table 4.2);
  b  «ХАРИУЛТ ГАРАХ ЗАМ» — which kind of question is answered from which source, and what is shown when nothing is
     found (only horizontal and vertical lines; no numbers inside the diagram).
The right half (evaluation) and every other slide stay as in v119.
"""
import sys

sys.path.insert(0, sys.argv[1])
sys.stdout.reconfigure(encoding='utf-8')
from pptx import Presentation                                    # noqa: E402
from pptx.dml.color import RGBColor                              # noqa: E402
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE            # noqa: E402
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN                  # noqa: E402
from pptx.oxml.ns import qn                                      # noqa: E402
from pptx.util import Emu, Pt                                    # noqa: E402

BASE, OUT_A, OUT_B = sys.argv[2:5]
FONT = 'Times New Roman'
BLUE, BLUE_S, BLUE_D = 'BBDEFB', '64B5F6', '0D47A1'
GREEN, GREEN_S, GREEN_D = 'C8E6C9', '81C784', '1B5E20'
VIOLET, VIOLET_D = 'E1BEE7', '6A1B9A'
NAVY, GREY = '1F3A93', '555555'
L, TOP = 1_911_057, 2_450_000
LEFT_W = 7_300_000


def rgb(value):
    return RGBColor.from_string(value)


def node(slide, left, top, width, height, lines, fill, border, kind=MSO_SHAPE.ROUNDED_RECTANGLE, align=PP_ALIGN.CENTER):
    shape = slide.shapes.add_shape(kind, Emu(int(left)), Emu(int(top)), Emu(int(width)), Emu(int(height)))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill)
    shape.line.color.rgb = rgb(border)
    shape.line.width = Pt(1.25)
    style = shape._element.find(qn('p:style'))
    if style is not None:
        shape._element.remove(style)
    frame = shape.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_left = frame.margin_right = Emu(70000)
    frame.margin_top = frame.margin_bottom = Emu(20000)
    for index, (text, size, bold, colour) in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = align
        run = paragraph.add_run()
        run.text = text
        run.font.name, run.font.size, run.font.bold = FONT, Pt(size), bold
        run.font.color.rgb = rgb(colour)
    return shape


def line(slide, x1, y1, x2, y2, arrow=False):
    connector = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Emu(int(x1)), Emu(int(y1)), Emu(int(x2)), Emu(int(y2)))
    connector.line.color.rgb = rgb('000000')
    connector.line.width = Pt(1.25)
    style = connector._element.find(qn('p:style'))
    if style is not None:
        connector._element.remove(style)
    if arrow:
        ln = connector.line._get_or_add_ln()
        ln.append(ln.makeelement(qn('a:tailEnd'), {'type': 'triangle', 'w': 'med', 'len': 'med'}))


def label(slide, left, top, width, height, text, size=12, bold=False, colour='000000', align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(Emu(int(left)), Emu(int(top)), Emu(int(width)), Emu(int(height)))
    frame = box.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = Emu(0)
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    run.font.name, run.font.size, run.font.bold = FONT, Pt(size), bold
    run.font.color.rgb = rgb(colour)


def open_slide():
    deck = Presentation(BASE)
    slide = deck.slides[7]
    assert 'МЭДЭЭЛЛИЙН САН БА ҮНЭЛГЭЭ' in slide._element.xml
    for shape in list(slide.shapes):           # the left half (bars and their labels) goes; frame and right half stay
        if shape.shape_type != 6 and shape.left < L + LEFT_W + 300_000 and shape.top >= TOP - 50_000:
            shape._element.getparent().remove(shape._element)
    return deck, slide


def notes(slide, left_words):
    frame = slide.notes_slide.notes_text_frame
    right = frame.text[frame.text.index('Баруун талд'):]
    frame.text = left_words + ' ' + right


# ------------------------------------------------------------------ a: the sources of the collected information
deck, slide = open_slide()
label(slide, L, TOP, LEFT_W, 400_000, 'ЦУГЛУУЛСАН МЭДЭЭЛЛИЙН ЭХ СУРВАЛЖ', size=15, bold=True, colour=NAVY)
GROUPS = [
    ('Сургуулийн вэб сайт', BLUE_S, BLUE_D, BLUE, [('106', 'нийтэд нээлттэй хуудас'),
                                                    ('83', 'сайтын өгүүлбэрээс бэлдсэн асуулт-хариулт (FAQ)')]),
    ('Сургуулиас өгсөн хүснэгт', GREEN_S, GREEN_D, GREEN, [('64', 'өрөө'), ('76', 'багш, ажилтан'), ('25', 'анги бүлэг'),
                                                           ('726', 'хичээлийн хуваарийн мөр')]),
    ('Гадаад харилцаа, карьерын алба', GREEN_S, GREEN_D, GREEN, [('7', 'хөтөлбөр, зар, удирдамж'),
                                                                  ('56', 'дадлага санал болгосон Японы компани')]),
]
y = TOP + 560_000
CARD_W, CARD_H, GAP = (LEFT_W - 2 * 150_000) / 2, 880_000, 150_000
for name, strong, border, pale, items in GROUPS:
    node(slide, L, y, LEFT_W, 420_000, [(name, 14, True, '000000')], strong, border, kind=MSO_SHAPE.RECTANGLE,
         align=PP_ALIGN.LEFT)
    y += 420_000 + 120_000
    for index, (number, meaning) in enumerate(items):
        column, row = index % 2, index // 2
        node(slide, L + column * (CARD_W + GAP), y + row * (CARD_H + 120_000), CARD_W, CARD_H,
             [(number, 22, True, NAVY), (meaning, 11, False, '000000')], pale, border)
    y += ((len(items) + 1) // 2) * (CARD_H + 120_000) + 120_000
label(slide, L, y, LEFT_W, 300_000, 'Дипломын Хүснэгт 4.1, 4.2 (2026.11.30). Хариулт бүр аль эх сурвалжаас гарснаа харуулна.',
      size=11, colour=GREY)
notes(slide, 'Зүүн талд системд оруулсан мэдээллийн эх сурвалжийг харуулав: сургуулийн вэб сайтын 106 хуудас ба сайтын '
             'өгүүлбэрээс бэлдсэн 83 асуулт-хариулт; сургуулиас өгсөн өрөө, багш ба ажилтан, анги бүлэг, хичээлийн хуваарийн '
             'хүснэгт; Гадаад харилцаа, карьерын албаны 7 баримт ба 56 компани.')
deck.save(OUT_A)
print('saved', OUT_A)

# ------------------------------------------------------------------ b: the path an answer takes
deck, slide = open_slide()
label(slide, L, TOP, LEFT_W, 400_000, 'ХАРИУЛТ ГАРАХ ЗАМ', size=15, bold=True, colour=NAVY)
Q_W, Q_H = LEFT_W, 600_000
node(slide, L, TOP + 560_000, Q_W, Q_H, [('Асуулт (бичгээр эсвэл дуугаар)', 14, True, '000000')], BLUE_S, BLUE_D)
COLUMN_W, ROW_Y = (LEFT_W - 2 * 200_000) / 3, TOP + 560_000 + Q_H + 650_000
KINDS = [('Өрөө, анги, багш, хуваарь', 'Сургуулийн хүснэгтээс', GREEN, GREEN_D),
         ('Түгээмэл асуулт', 'Бэлдсэн асуулт-хариултаас (FAQ)', BLUE, BLUE_D),
         ('Бусад асуулт', 'Вэб сайтаас хайх (BM25 + E5)', BLUE, BLUE_D)]
BUS_Y = TOP + 560_000 + Q_H + 300_000
line(slide, L + LEFT_W / 2, TOP + 560_000 + Q_H, L + LEFT_W / 2, BUS_Y)
line(slide, L + COLUMN_W / 2, BUS_Y, L + LEFT_W - COLUMN_W / 2, BUS_Y)
for index, (kind, source, fill, border) in enumerate(KINDS):
    x = L + index * (COLUMN_W + 200_000)
    line(slide, x + COLUMN_W / 2, BUS_Y, x + COLUMN_W / 2, ROW_Y, arrow=True)
    node(slide, x, ROW_Y, COLUMN_W, 1_150_000, [(kind, 12, False, GREY), (source, 13, True, '000000')], fill, border)
CHECK_Y = ROW_Y + 1_150_000 + 500_000
JOIN_Y = ROW_Y + 1_150_000 + 250_000
for index in range(3):
    x = L + index * (COLUMN_W + 200_000) + COLUMN_W / 2
    line(slide, x, ROW_Y + 1_150_000, x, JOIN_Y)
line(slide, L + COLUMN_W / 2, JOIN_Y, L + LEFT_W - COLUMN_W / 2, JOIN_Y)
line(slide, L + LEFT_W / 2, JOIN_Y, L + LEFT_W / 2, CHECK_Y, arrow=True)
node(slide, L, CHECK_Y, LEFT_W, 600_000, [('Эх сурвалжтай таарч байгааг шалгах', 14, True, '000000')], 'F7F7F7', '000000')
END_Y = CHECK_Y + 600_000 + 550_000
HALF = (LEFT_W - 300_000) / 2
SPLIT_Y = CHECK_Y + 600_000 + 260_000
line(slide, L + LEFT_W / 2, CHECK_Y + 600_000, L + LEFT_W / 2, SPLIT_Y)
line(slide, L + HALF / 2, SPLIT_Y, L + LEFT_W - HALF / 2, SPLIT_Y)
line(slide, L + HALF / 2, SPLIT_Y, L + HALF / 2, END_Y, arrow=True)
line(slide, L + LEFT_W - HALF / 2, SPLIT_Y, L + LEFT_W - HALF / 2, END_Y, arrow=True)
node(slide, L, END_Y, HALF, 1_000_000, [('олдвол', 11, False, GREY), ('Эх сурвалж, огноотой хариулт', 13, True, '000000')],
     BLUE, BLUE_D)
node(slide, L + HALF + 300_000, END_Y, HALF, 1_000_000,
     [('олдохгүй бол', 11, False, GREY), ('Хэнд, хаана хандах (алба, давхар, өрөө)', 13, True, '000000')], VIOLET, VIOLET_D)
notes(slide, 'Зүүн талд хариулт гарах замыг харуулав: өрөө, анги, багш, хуваарийн асуултыг сургуулийн хүснэгтээс, түгээмэл '
             'асуултыг сайтын өгүүлбэрээс бэлдсэн асуулт-хариултаас, бусдыг вэб сайтаас хайж олно; эх сурвалжтай таарч '
             'байгааг шалгаад эх сурвалж, огноотой нь харуулна, олдохгүй бол хэнд, хаана хандахыг заана.')
deck.save(OUT_B)
print('saved', OUT_B)
