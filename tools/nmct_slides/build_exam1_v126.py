"""Exam №1 deck v126 (2026-12-03): the user's latest deck rebuilt on the department's slide file.

12/07: the live deck is the user's Canva copy (DAHcrr9PsN4, 19 slides). The supervisor's 12/07 wording is copied
here (LLM, ТСА, answer classes from green to red, conclusion and plan); the title-slide layout and the speaker notes
were changed in Canva only, so a file built from this script is not the deck that is presented.

(v125 was the first import into Canva; Canva gives an oval's text the whole width, so one use-case label touched the
outline. v126 breaks that label by hand.)

The user (12/03) put the department's correctly formatted deck in «МИНИЙ-ДИПЛОМ/school's given dataset/use this
ppt.pptx» and passed on the teacher's comments on the 12/01 deck: the slide size was wrong, fonts and font sizes
differed from slide to slide (Times New Roman everywhere), too much text, every table and figure needs a name, the
screenshots were blurred, and a conclusion slide is missing. This script takes that file as the base (10 x 5.625 in,
its cover, title line, logo and colours), drops its content slides and draws the user's own slides again:

- one font (Times New Roman) and three sizes on every content slide: title 15, text 14, table/figure text 11;
- every table has «Хүснэгт N.» above it and every figure «Зураг N.» below it;
- diagrams are PowerPoint shapes with horizontal and vertical lines only (the user edits them; Canva redraws
  rotated lines), the system-structure picture included, which was a low-resolution PNG;
- chat screenshots come from tools/nmct_slides/capture_chat_shots.js (3x pixel density);
- «ХҮЛЭЭГДЭЖ БУЙ ҮР ДҮН» is back (a pass criterion of the department's guide), «ДҮГНЭЛТ» and «АШИГЛАСАН ЭХ
  СУРВАЛЖ» are new; citation numbers follow the teacher draft of the thesis of 2026-11-30.

The approved goal and objective wording is kept word for word. Numbers shown: counted data (106 pages, 64 rooms,
76 staff, 25 classes, 726 timetable rows, 7 documents, 56 companies), 9/10 data kinds, 27/27 tree sub-topics (live
tree of the chat copy, 12/03) and the response time measured on the chat copy on 12/03 (median of the 40 check
questions). No development accuracy numbers.

    python tools/nmct_slides/build_exam1_v126.py runtime/pylibs <template.pptx> <shot1.png> <shot2.png> <out.pptx> [talk.md]
"""
import copy
import sys

sys.path.insert(0, sys.argv[1])
sys.stdout.reconfigure(encoding='utf-8')
from lxml import etree                                           # noqa: E402
from PIL import ImageFont                                        # noqa: E402
from pptx import Presentation                                    # noqa: E402
from pptx.dml.color import RGBColor                              # noqa: E402
from pptx.enum.dml import MSO_LINE                               # noqa: E402
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE            # noqa: E402
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN   # noqa: E402
from pptx.opc.constants import RELATIONSHIP_TYPE as RT           # noqa: E402
from pptx.oxml.ns import qn                                      # noqa: E402
from pptx.util import Emu, Pt                                    # noqa: E402

TEMPLATE, SHOT1, SHOT2, OUT = sys.argv[2:6]

FONT = 'Times New Roman'
TITLE, BODY, SMALL = 15, 14, 11          # the only sizes on content slides
NAVY, TITLE_BLUE, TEXT, MUTED = '123585', '0E3199', '152236', '385065'
GRID, ZEBRA, BAND, TEAL, WHITE, BLACK = 'C3CFDC', 'F1F5F9', 'EEF3FF', '0B666A', 'FFFFFF', '222222'
# thesis/Figures/palette.tex
BLUE, BLUE_S, BLUE_D = 'BBDEFB', '64B5F6', '0D47A1'
ORANGE, ORANGE_L, ORANGE_D = 'FFB74D', 'FFE0B2', 'BF360C'
GREEN, GREEN_S, GREEN_D = 'C8E6C9', '81C784', '1B5E20'
VIOLET, VIOLET_D = 'E1BEE7', '6A1B9A'
YELLOW, YELLOW_D, RED, RED_D = 'FFF3C4', '9A6700', 'F8D0D0', 'B71C1C'
LEFT, RIGHT = 0.62, 9.38
WIDTH = RIGHT - LEFT
CENTER, MIDDLE, TOP = PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, MSO_ANCHOR.TOP

FACES = {False: ImageFont.truetype('C:/Windows/Fonts/times.ttf', 200),
         True: ImageFont.truetype('C:/Windows/Fonts/timesbd.ttf', 200)}


def emu(inches):
    return Emu(int(round(inches * 914400)))


def text_width(text, size, bold=False):
    return FACES[bold].getlength(text) * size / 200 / 72


def wrap(text, size, width, bold=False):
    """Greedy word wrap as PowerPoint does it; returns the lines."""
    lines = []
    for block in text.split('\n'):
        current = ''
        for word in block.split(' '):
            trial = word if not current else current + ' ' + word
            if current and text_width(trial, size, bold) > width:
                lines.append(current)
                current = word
            else:
                current = trial
        lines.append(current)
    return lines


def line_height(size):
    return size * 1.2 / 72


def plain(paragraph):
    if isinstance(paragraph, str):
        return paragraph
    runs = paragraph.get('runs') if isinstance(paragraph, dict) else paragraph
    return ''.join(run if isinstance(run, str) else run[0] for run in runs)


def height_of(paragraphs, size, width, bullet=False, gap=0.0):
    """Estimated height of a list of paragraphs in a box of the given inner width."""
    total = 0.0
    for paragraph in paragraphs:
        inner = width - (0.19 if bullet or (isinstance(paragraph, dict) and paragraph.get('bullet')) else 0)
        total += len(wrap(plain(paragraph), size, inner)) * line_height(size) + gap
    return total


def style(run, size, bold=False, italic=False, color=TEXT, sub=False):
    font = run.font
    font.size, font.bold, font.italic = Pt(size), bold, italic
    font.color.rgb = RGBColor.from_string(color)
    font.name = FONT
    properties = run._r.get_or_add_rPr()
    for tag in ('a:ea', 'a:cs'):
        node = properties.find(qn(tag))
        if node is None:
            node = etree.SubElement(properties, qn(tag))
        node.set('typeface', FONT)
    if sub:
        properties.set('baseline', '-25000')


def write(frame, paragraphs, size=BODY, color=TEXT, align=PP_ALIGN.LEFT, bold=False, italic=False, bullet=False,
          space_after=0):
    """paragraphs: str | list of runs | dict(runs=..., bullet=..., bold=..., color=..., align=...).
    A run is str or (text, dict(bold, italic, color, sub))."""
    for index, spec in enumerate(paragraphs):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        options = spec if isinstance(spec, dict) else {}
        runs = options.get('runs', spec) if isinstance(spec, dict) else spec
        if isinstance(runs, str):
            runs = [runs]
        paragraph.alignment = options.get('align', align)
        if space_after or options.get('space_after'):
            paragraph.space_after = Pt(options.get('space_after', space_after))
        properties = paragraph._p.get_or_add_pPr()
        if options.get('bullet', bullet):
            properties.set('marL', str(int(0.19 * 914400)))
            properties.set('indent', str(-int(0.19 * 914400)))
            etree.SubElement(properties, qn('a:buFont')).set('typeface', 'Arial')
            etree.SubElement(properties, qn('a:buChar')).set('char', '•')
        else:
            etree.SubElement(properties, qn('a:buNone'))
        for item in runs:
            content, extra = (item, {}) if isinstance(item, str) else item
            run = paragraph.add_run()
            run.text = content
            style(run, size, bold=extra.get('bold', options.get('bold', bold)),
                  italic=extra.get('italic', options.get('italic', italic)),
                  color=extra.get('color', options.get('color', color)), sub=extra.get('sub', False))


def prepare(frame, margins=(0.04, 0.02, 0.04, 0.02), anchor=MIDDLE):
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_left, frame.margin_top, frame.margin_right, frame.margin_bottom = (emu(value) for value in margins)
    frame.vertical_anchor = anchor


def unstyle(shape):
    """Drop the theme style python-pptx adds (accent colours, shadow): every colour here is explicit."""
    node = shape._element.find(qn('p:style'))
    if node is not None:
        shape._element.remove(node)


def text(slide, x, y, w, h, paragraphs, size=BODY, color=TEXT, align=PP_ALIGN.LEFT, bold=False, italic=False,
         anchor=TOP, bullet=False, space_after=0, name=None):
    shape = slide.shapes.add_textbox(emu(x), emu(y), emu(w), emu(h))
    if name:
        shape.name = name
    prepare(shape.text_frame, margins=(0, 0, 0, 0), anchor=anchor)
    write(shape.text_frame, paragraphs if isinstance(paragraphs, list) else [paragraphs], size=size, color=color,
          align=align, bold=bold, italic=italic, bullet=bullet, space_after=space_after)
    return shape


def box(slide, x, y, w, h, paragraphs, fill, line, kind=MSO_SHAPE.RECTANGLE, size=SMALL, color=TEXT, bold=False,
        align=CENTER, anchor=MIDDLE, line_width=0.75, dashed=False, margins=(0.04, 0.02, 0.04, 0.02), name=None):
    shape = slide.shapes.add_shape(kind, emu(x), emu(y), emu(w), emu(h))
    unstyle(shape)
    if name:
        shape.name = name
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        shape.adjustments[0] = min(0.5, 0.06 / min(w, h))
    if fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(fill)
    else:
        shape.fill.background()
    if line:
        shape.line.color.rgb = RGBColor.from_string(line)
        shape.line.width = Pt(line_width)
        if dashed:
            shape.line.dash_style = MSO_LINE.DASH
    else:
        shape.line.fill.background()
    prepare(shape.text_frame, margins=margins, anchor=anchor)
    if paragraphs:
        write(shape.text_frame, paragraphs if isinstance(paragraphs, list) else [paragraphs], size=size, color=color,
              align=align, bold=bold)
    return shape


def seg(slide, x1, y1, x2, y2, arrow=None, dashed=False, color=BLACK, width=0.75):
    """A horizontal or vertical line from (x1, y1) to (x2, y2); arrow: None | 'solid' | 'open' at (x2, y2).
    The shape is always stored left-to-right / top-to-bottom, so no flip is needed (Canva misdraws flipped lines)."""
    assert abs(x1 - x2) < 1e-6 or abs(y1 - y2) < 1e-6, 'only horizontal and vertical lines'
    forward = (x2, y2) >= (x1, y1)
    begin, end = ((x1, y1), (x2, y2)) if forward else ((x2, y2), (x1, y1))
    line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, emu(begin[0]), emu(begin[1]), emu(end[0]), emu(end[1]))
    unstyle(line)
    line.line.color.rgb = RGBColor.from_string(color)
    line.line.width = Pt(width)
    if dashed:
        line.line.dash_style = MSO_LINE.DASH
    if arrow:
        node = line.line._get_or_add_ln()
        kind = 'triangle' if arrow == 'solid' else 'arrow'
        end_node = etree.SubElement(node, qn('a:tailEnd' if forward else 'a:headEnd'))
        for key, value in (('type', kind), ('w', 'med'), ('len', 'med')):
            end_node.set(key, value)
    return line


def path(slide, points, arrow='solid', dashed=False, color=BLACK):
    """Connected horizontal/vertical segments; the arrow sits on the last one."""
    for index in range(len(points) - 1):
        last = index == len(points) - 2
        seg(slide, *points[index], *points[index + 1], arrow=arrow if last else None, dashed=dashed, color=color)


def caption(slide, x, y, w, label, align=CENTER):
    """«Зураг N. …» under a figure or «Хүснэгт N. …» above a table."""
    number, rest = label.split('.', 1)
    return text(slide, x, y, w, 0.2, [[(number + '.', {'bold': True, 'color': NAVY}), (rest, {})]], size=SMALL,
                align=align, name='caption')


def heading(slide, x, y, w, label):
    return text(slide, x, y, w, 0.28, label, size=BODY, color=NAVY, bold=True, anchor=MIDDLE, name='heading')


def legend(slide, items, y, x=LEFT, w=WIDTH):
    """items: (fills, line colour, label). One row, spread over the width."""
    widths = [0.24 * len(fills) + 0.08 + text_width(label, SMALL) for fills, _, label in items]
    gap = (w - sum(widths)) / (len(items) + 1)
    cursor = x + gap
    for (fills, line, label), item_width in zip(items, widths):
        for fill in fills:
            box(slide, cursor, y + 0.03, 0.2, 0.13, None, fill, line, name='legend')
            cursor += 0.24
        text(slide, cursor + 0.04, y, item_width, 0.19, label, size=SMALL, anchor=MIDDLE, name='legend')
        cursor += item_width - 0.24 * len(fills) + gap


def table(slide, x, y, widths, rows, aligns=None, bold_first=False, min_row=0.3, header_fill=NAVY, fills=None,
          bullets=False):
    """rows[0] is the header. A cell is str or a list of paragraphs. Returns the estimated height."""
    heights = []
    for row in rows:
        tallest = 0.0
        for cell, width in zip(row, widths):
            paragraphs = cell if isinstance(cell, list) else [cell]
            tallest = max(tallest, height_of(paragraphs, SMALL, width - 0.16, bullet=bullets and len(paragraphs) > 1))
        heights.append(max(min_row, tallest + 0.13))
    frame = slide.shapes.add_table(len(rows), len(widths), emu(x), emu(y), emu(sum(widths)), emu(sum(heights)))
    grid = frame.table
    properties = grid._tbl.tblPr
    for child in list(properties):
        properties.remove(child)
    properties.attrib.clear()
    for index, width in enumerate(widths):
        grid.columns[index].width = emu(width)
    for r, row in enumerate(rows):
        grid.rows[r].height = emu(heights[r])
        for c, cell_spec in enumerate(row):
            cell = grid.cell(r, c)
            cell.margin_left = cell.margin_right = emu(0.08)
            cell.margin_top = cell.margin_bottom = emu(0.045)
            cell.vertical_anchor = MIDDLE
            cell.fill.solid()
            shade = header_fill if r == 0 else (fills[r][c] if fills and fills[r][c] else (ZEBRA if r % 2 == 0 else WHITE))
            cell.fill.fore_color.rgb = RGBColor.from_string(shade)
            cell_properties = cell._tc.get_or_add_tcPr()
            for position, tag in enumerate(('a:lnL', 'a:lnR', 'a:lnT', 'a:lnB')):
                border = etree.Element(qn(tag))
                border.set('w', '6350')
                etree.SubElement(etree.SubElement(border, qn('a:solidFill')), qn('a:srgbClr')).set('val', GRID)
                etree.SubElement(border, qn('a:prstDash')).set('val', 'solid')
                cell_properties.insert(position, border)
            paragraphs = cell_spec if isinstance(cell_spec, list) else [cell_spec]
            write(cell.text_frame, paragraphs, size=SMALL, color=WHITE if r == 0 else TEXT,
                  bold=r == 0 or (bold_first and c == 0), align=(aligns[c] if aligns else PP_ALIGN.LEFT),
                  bullet=bullets and r > 0 and len(paragraphs) > 1)
    return sum(heights)


# Speaker notes: plain spoken Mongolian, sized for the seven minutes the department's guide gives the talk.
# Key = slide title ('cover', 'thanks' for the two picture slides); SECONDS is an estimate, not a measured time.
NOTES = {
    'cover': 'Сайн байцгаана уу. Намайг Батгэрэлийн Сэргэлэн гэдэг. Төгсөлтийн судалгааны ажлын сэдэв маань «ШМТК-ийн ухаалаг туслах». '
             'Удирдагч багш Т.Хандсүрэн.',
    'СУДАЛГААНЫ ҮНДЭСЛЭЛ БА ЗОРИЛГО':
        'Сургуулийн мэдээлэл вэб сайт, дотоод хүснэгтэд тархсан, нэгдүгээр давхрын цаасан мэдээллээс хүмүүс хариултаа '
        'олдоггүй гэж сургалтын алба хэлсэн. Тиймээс ирсэн оюутан, элсэгч, эцэг эх ресепшн, ажилтнаас асуудаг. Асуудал нь '
        'ажилтнууд ижил мэдээллийг давтан тайлбарлахад ажлын цагаа зарцуулдаг. Зорилго: Монголоор бичиж эсвэл ярьж '
        'асуухад сургуулийн баримтаас хариулт өгч, дуугаар уншдаг систем хөгжүүлэх. Үүний тулд дөрвөн зорилт тавьсан: '
        'мэдээллийн сан бүрдүүлэх, эх сурвалжтай хариулт гаргах, яриа таних ба дуугаар унших, бүгдийг нэг систем болгох.',
    'ОНОЛЫН ҮНДЭС, ИЖИЛ ТӨРЛИЙН СУДАЛГАА, СИСТЕМ':
        'Онолын үндэс нь хайлтаар баяжуулсан хариулт буюу RAG: хайгч холбогдох баримтыг олж, үүсгэгч хариулт бичдэг. '
        'Үгээр хайдаг BM25, утгаар хайдаг E5 хоёрын жагсаалтыг RRF томьёогоор нэгтгэнэ. Хүснэгт 1-д ижил төрлийн '
        'системүүдийг харьцуулав: Итали, Босни, Хятадын их сургуулийн туслахууд хариултаа хэлний загвараар бичүүлдэг, '
        'сургуулийн Facebook чатбот эх сурвалж харуулдаггүй. Монголоор бичгээр ба дуугаар асууж, эх сурвалжийн '
        'өгүүлбэрийг үгчлэн харуулдаг систем уншсан бүтээлүүдэд олдоогүй.',
    'СУДАЛГААНЫ АРГА ЗҮЙ':
        'Ажлыг Зураг 1-ийн таван алхмаар хийж байна. Сургалтын алба, ресепшний ажилтантай уулзаж шаардлагаа тодорхойлсон. '
        'Вэб сайт, сургуулиас авсан хүснэгтээс мэдээлэл цуглуулж, мэдлэгийн модоор ангилсан. Үүн дээр хайх, сонгох, '
        'шалгах, дуугаар унших системээ хийсэн. Сүүлд ресепшнд асуусан бодит асуултаар үнэлнэ; хангалтгүй бол засаад шинэ '
        'асуултаар дахин үнэлнэ. Хэрэгсэл, үнэлгээний гурван хэмжүүр баруун талд байна.',
    'АРГА ЗҮЙ: USE CASE ДИАГРАММ':
        'Зураг 2-ын use case диаграмм системийг хэн, юунд ашиглахыг харуулна. Зочин бичгээр эсвэл дуугаар асууж, эх '
        'сурвалжтай хариулт авна; хариулт олдохгүй бол хандах алба, өрөөг олно. Яриа таних, дуу үүсгэхэд гадны үйлчилгээ '
        'оролцоно. Сургуулийн ажилтан мэдээллээ оруулж, шинэчилнэ.',
    'АРГА ЗҮЙ: СИСТЕМИЙН БҮТЭЦ':
        'Зураг 3 бол системийн бүтэц. Асуулт бичгээр эсвэл дуугаар орж ирээд ангилагдана. Өрөө, анги, багш, хуваарийн '
        'асуултад сургуулийн хүснэгтээс, олон асуудаг сэдэвт хадгалсан хариултаас, бусдад вэб сайтаас BM25, E5-аар хайж '
        'RRF-ээр нэгтгээд хэсгийг дүрмээр сонгоно. Хариултыг шалгаад эх сурвалжтай нь харуулна; олдохгүй бол хандах алба, '
        'өрөөг заана. Доод хэсэг нь мэдээлэл бэлтгэх алхам.',
    'АРГА ЗҮЙ: МЭДЛЭГИЙН МОД':
        'Цуглуулсан мэдээллээ сайтын цэсээр найман хүрээ, дэд сэдэвт ангилсан нь Зураг 4-ийн мэдлэгийн мод. Мод дутуу '
        'мэдээллийг харуулж, хариулт аль хүрээнээс гарсныг дэлгэцэнд заадаг.',
    'АРГА ЗҮЙ: МЭДЭЭЛЛИЙН САН БА ҮНЭЛГЭЭ':
        'Хүснэгт 2-т цуглуулсан мэдээлэл: сайтын 106 хуудас, сургуулиас өгсөн өрөө, ажилтан, анги, хуваарийн хүснэгт, '
        'карьерын албаны 7 баримт. Зураг 5-д үнэлэх арга: хөгжүүлэлтийн шалгалтаар алдаагаа олж засна; эцсийн үнэлгээг '
        'засварт ашиглаагүй, ресепшний бодит асуултаар 2027 онд хийнэ. Хариулт бүрийг зөв, бүрэн бус, буруу, хэт '
        'болгоомжилсон гэж ангилна.',
    'ХЭРЭГЖҮҮЛЭЛТ: ТЕХНИКИЙН ШИЙДЭЛ':
        'Хүснэгт 3-т техникийн шийдлээ нэгтгэв: SQLite мэдээллийн сан, BM25 ба E5 хайлт, дүрмээр хариулт сонгох, хуваарь '
        'ба ярианы дараалал, Gemini-ээр яриа таних, Edge-ээр дуу үүсгэх, Python вэб сервер.',
    'СИСТЕМ АЖИЛЛАЖ БУЙ БАЙДАЛ':
        'Систем одоо ингэж ажиллаж байна. Зураг 6-д багшийн тухай асуухад албан тушаал, өрөө, имэйл, заадаг хичээл, '
        'хуваарийг хамт хариулж, эх сурвалж ба модны хүрээг заасан. Зураг 7-д номын сангийн байршил, ажлын цаг. «Сонсох» '
        'товчоор хариултыг дуугаар уншина.',
    'ТУЛГАРСАН АСУУДАЛ БА ШИЙДЭЛ':
        'Хүснэгт 4-т тулгарсан асуудлууд. Хэт богино хариулт, нэргүй асуулт, багш хичээлтэй эсэхийг зассан. Урт ярианд '
        'өмнөх хүнээ санадаг болсон ч зарим дараагийн асуултыг алдсаар байна. Хамгийн чухал нь: шалгах асуултаа өөрөө '
        'бичээд засварт ашигласан тул системийн зөв ажиллагааг үнэлээгүй байгаа.',
    'ХҮЛЭЭГДЭЖ БУЙ ҮР ДҮН':
        'Хүснэгт 5-д зорилт бүрийг тоогоор хэмжих үзүүлэлтийг харуулав. Мэдээллийн арван төрлөөс ес нь орсон, дотуур байр '
        'үлдсэн; модны 27 дэд сэдэв бүгд мэдээлэлтэй. Зөв хариулсан хувь, алба өрөө заасан хувь, дуугаар асуусны зөв '
        'хувийг ресепшний бодит асуултаар 2027 онд хэмжинэ. Хариу одоо дунджаар 2.4 секундэд гарч байна, шалгуур 2 секунд '
        'тул хараахан хангаагүй.',
    'АЖЛЫН ТӨЛӨВЛӨГӨӨ':
        'Зураг 8 бол төлөвлөгөө. Ногоон нь хийгдсэн, цэнхэр нь төлөвлөсөн, бараан хөх нь ТСА-ийн бичвэр. Явц: мэдээлэл '
        '90, систем 26, онол 26, бичвэр 14 хувь.',
    'АЖЛЫН ТӨЛӨВЛӨГӨӨ: САР БҮРИЙН ДЭЛГЭРЭНГҮЙ':
        'Сар бүрийн дэлгэрэнгүй Хүснэгт 6-д байна. 12-р сард хэрэгжүүлсэн хайлтын аргуудаа асуултаар хэмжиж харьцуулж, шалгах 40 асуултаа сургалтын '
        'албаар хянуулна.',
    'ДҮГНЭЛТ':
        'Дүгнэхэд: сургуулийн мэдээллийг нэг санд оруулж, мэдлэгийн модоор ангилсан; эх сурвалжтай хариулдаг, олдоогүй үед '
        'хандах газрыг заадаг чат ажиллаж байгаа; яриа таних, дуугаар унших үйлчилгээг холбосон. Системийн зөв хариулсан '
        'хувийг хараахан хэмжээгүй. Цаашид асуултаа сургалтын албаар хянуулж, хэрэгжүүлсэн хайлтын аргуудынхаа үр дүнг хэмжиж харьцуулж, олон хүний '
        'бичлэгээр яриа таних туршилт хийгээд, 2027 онд ресепшний бодит асуултаар эцсийн үнэлгээ хийнэ.',
    'АШИГЛАСАН ЭХ СУРВАЛЖ': 'Слайдад иш татсан эх сурвалжууд; асуувал үзүүлнэ. Дугаар нь ТСА-ийн бичвэрийн ном зүйн дугаар.',
    'thanks': 'Анхаарал хандуулсанд баярлалаа. Танд ямар асуулт байна вэ?',
}
SECONDS = dict(zip(NOTES, (10, 45, 45, 40, 25, 35, 20, 35, 20, 25, 30, 40, 20, 10, 35, 0, 5)))
TITLES = {'cover': 'Нүүр', 'thanks': 'Баярлалаа'}


# ---------------------------------------------------------------------------------------------------------------------
deck = Presentation(TEMPLATE)
template_slides = list(deck.slides)
assert len(template_slides) == 15, 'the department file is expected to hold 15 slides'
cover, donor = template_slides[0], template_slides[1]
BLANK = donor.slide_layout
HEADER = [node for node in donor.shapes._spTree if node.tag == qn('p:sp')][:3]      # logo, title line, title
assert HEADER[2].find(qn('p:nvSpPr')).find(qn('p:cNvPr')).get('name') == 'slide-title'


def graft(slide, source, nodes):
    for node in nodes:
        clone = copy.deepcopy(node)
        for blip in clone.iter(qn('a:blip')):
            image = source.part.related_part(blip.get(qn('r:embed')))
            blip.set(qn('r:embed'), slide.part.relate_to(image, RT.IMAGE))
        slide.shapes._spTree.append(clone)
        yield clone


def blank_slide(source):
    slide = deck.slides.add_slide(BLANK)
    for placeholder in list(slide.placeholders):
        placeholder._element.getparent().remove(placeholder._element)
    background = source._element.cSld.find(qn('p:bg'))
    if background is not None:
        slide._element.cSld.insert(0, copy.deepcopy(background))
    return slide


def content_slide(title):
    slide = blank_slide(donor)
    nodes = list(graft(slide, donor, HEADER))
    for run_text in nodes[2].iter(qn('a:t')):
        run_text.text = title
    slide.notes_slide.notes_text_frame.text = NOTES[title]
    return slide


def replace_lines(shape, lines):
    """Keep the first run's formatting of a template text shape and write new lines (one paragraph each)."""
    body = shape._element.find(qn('p:txBody'))
    paragraphs = body.findall(qn('a:p'))
    model = paragraphs[0]
    first_run = model.find(qn('a:r'))
    for extra in paragraphs[1:]:
        body.remove(extra)
    for run in model.findall(qn('a:r'))[1:]:
        model.remove(run)
    for br in model.findall(qn('a:br')):
        model.remove(br)
    properties = first_run.find(qn('a:rPr'))
    for tag in ('a:latin', 'a:ea', 'a:cs'):
        if properties.find(qn(tag)) is None:
            etree.SubElement(properties, qn(tag)).set('typeface', FONT)
    first_run.find(qn('a:t')).text = lines[0]
    for line in lines[1:]:
        clone = copy.deepcopy(model)
        clone.find(qn('a:r')).find(qn('a:t')).text = line
        body.append(clone)


# ---- 1. cover -------------------------------------------------------------------------------------------------------
named = {shape.name: shape for shape in cover.shapes}
replace_lines(named['cover-title'], ['ШМТК-ИЙН УХААЛАГ ТУСЛАХ'])
replace_lines(named['cover-dates'], ['ТСА-ийн үзлэг №1'])
replace_lines(named['cover-name'], ['Оюутан: Б.Сэргэлэн (s22c064b)', 'Удирдагч багш: Бакалавр Т.Хандсүрэн'])
replace_lines(named['cover-year'], ['2026.12.07'])
cover.notes_slide.notes_text_frame.text = NOTES['cover']

# ---- 2. rationale and goal (approved wording, word for word) ----------------------------------------------------------
s = content_slide('СУДАЛГААНЫ ҮНДЭСЛЭЛ БА ЗОРИЛГО')
RATIONALE = ('Сургуулийн мэдээлэл вэб сайт, дотоод хүснэгтэд тархсан, 1-р давхрын цаасан мэдээллээс хариулт олддоггүй тул '
             'ирсэн оюутан, элсэгч, эцэг эх мэдээллээ ресепшн, ажилтнаас асууж авдаг.')
PROBLEM = ('Ресепшн болон сургуулийн ажилтнууд ижил мэдээллийг өөр өөр хүнд давтан тайлбарлахад ажлын цагаа '
           'зарцуулдаг.')
GOAL = ('Сургуулийн албан мэдээллийг Монгол хэлээр бичиж эсвэл ярьж асуухад сургуулийн баримтаас хариулт өгч, дуугаар '
        'уншдаг систем хөгжүүлэх.')
OBJECTIVES = ['Сургуулийн албан мэдээллийг цуглуулж, хайж болох сан бүрдүүлэх',
              'Асуултад тохирох баримтыг олж, эх сурвалжтай хариулт гаргах',
              'Монгол яриаг текст болгож, хариултыг дуугаар унших',
              'Бүгдийг нэг систем болгож хөгжүүлэх']
column = 4.05
y = 1.02
for label, body in (('Үндэслэл', RATIONALE), ('Асуудал', PROBLEM)):
    heading(s, LEFT, y, column, label)
    block = height_of([body], BODY, column)
    text(s, LEFT, y + 0.33, column, block, body)
    y += 0.33 + block + 0.3
x = 5.2
heading(s, x, 1.02, RIGHT - x, 'Зорилго')
block = height_of([GOAL], BODY, RIGHT - x)
text(s, x, 1.35, RIGHT - x, block, GOAL)
y = 1.35 + block + 0.3
heading(s, x, y, RIGHT - x, 'Зорилт')
y += 0.38
for index, objective in enumerate(OBJECTIVES, 1):
    block = height_of([objective], BODY, RIGHT - x - 0.4)
    text(s, x, y, 0.3, 0.25, f'{index}.', color=TEAL, bold=True)
    text(s, x + 0.4, y, RIGHT - x - 0.4, block, objective)
    y += block + 0.17

# ---- 3. theory and similar systems ------------------------------------------------------------------------------------
s = content_slide('ОНОЛЫН ҮНДЭС, ИЖИЛ ТӨРЛИЙН СУДАЛГАА, СИСТЕМ')
column = 3.3
heading(s, LEFT, 1.02, column, 'Онолын үндэс')
RAG = ('Хайлтаар баяжуулсан хариулт (RAG) [6]: хайгч мэдээллийн сангаас холбогдох баримтыг олж, үүсгэгч түүн дээр '
       'тулгуурлан хариулт бичнэ.')
FUSION = ('BM25 [7] үгээр, E5 [8] утгаар хайсан хоёр жагсаалтыг баримт бүрийн байрын урвуу утгаар нэгтгэнэ [9]; k нь '
          'дээд байрын баримтад хэт их жин өгөхөөс сэргийлэх тогтмол.')
y = 1.36
block = height_of([RAG], BODY, column)
text(s, LEFT, y, column, block, RAG)
y += block + 0.14
text(s, LEFT, y, column, 0.3, [[('RRF(d) = Σ', {'italic': True}), ('r', {'italic': True, 'sub': True}),
                               (' 1 / (k + rank', {'italic': True}), ('r', {'italic': True, 'sub': True}),
                               ('(d))', {'italic': True})]], align=CENTER, anchor=MIDDLE, name='formula')
y += 0.44
text(s, LEFT, y, column, height_of([FUSION], BODY, column), FUSION)
x = 4.22
caption(s, x, 1.04, RIGHT - x, 'Хүснэгт 1. Ижил төрлийн судалгаа, системийн харьцуулалт', align=PP_ALIGN.LEFT)
bottom = 1.29 + table(s, x, 1.29, [1.62, 1.2, 1.16, 1.18], [
    ['Судалгаа, систем', 'Хэл, хэлбэр', 'Хариулт гаргах арга', 'Эх сурвалж харуулах'],
    ['Unimib Assistant, Итали [1]', 'Бичгээр', 'LLM үүсгэнэ', 'Холбоос; заримдаа ажилладаггүй'],
    ['Бурч их сургууль, Босни [3]', 'Бичгээр', 'LLM үүсгэнэ', 'Дурдаагүй'],
    ['ALOHA, Бээжингийн их сургууль [2]', 'Хятад, англи, франц; бичгээр', 'LLM үүсгэнэ', 'Эх баримтын нэр'],
    ['ШМТК-ийн Facebook чатбот', 'Монгол, бичгээр', '«Generated by AI» гэж тэмдэглэсэн', 'Харуулдаггүй']])
GAP = ('Судлагдсан байдал: сургуулийн баримтаас хайж хариулдаг гадаадын системүүд [1, 2, 3] хариултаа LLM-ээр '
       'үүсгэдэг. Монгол хэлээр асуухад эх сурвалжийн өгүүлбэрийг өөрчлөлгүй харуулдаг систем уншсан судалгаанд '
       'олдоогүй.')
box(s, LEFT, 4.5, WIDTH, 0.72, None, BAND, None, name='band')
text(s, LEFT + 0.12, 4.5, WIDTH - 0.24, 0.72, GAP, anchor=MIDDLE)

# ---- 4. method: steps, tools, evaluation ------------------------------------------------------------------------------
s = content_slide('СУДАЛГААНЫ АРГА ЗҮЙ')
STEPS = [('Шаардлага тодорхойлох', 'сургалтын алба, ресепшний ажилтантай уулзалт'),
         ('Мэдээлэл цуглуулах', 'вэб сайт, сургуулиас авсан хүснэгт'),
         ('Мэдлэгийн мод байгуулах', 'мэдээллийг хүрээ, дэд сэдвээр ангилах'),
         ('Систем хэрэгжүүлэх', 'хайх, сонгох, шалгах, дуугаар унших'),
         ('Туршилт, үнэлгээ', 'ресепшнд асуусан бодит асуултаар')]
flow_w, step_h, pitch = 3.55, 0.6, 0.78
for index, (name, detail) in enumerate(STEPS):
    y = 1.02 + index * pitch
    box(s, LEFT, y, flow_w, step_h, [[(name, {'bold': True})], [(detail, {'color': MUTED})]], BLUE, BLUE_D,
        kind=MSO_SHAPE.ROUNDED_RECTANGLE, name='step')
    if index:
        seg(s, LEFT + flow_w / 2, y - (pitch - step_h), LEFT + flow_w / 2, y, arrow='solid')
y4, y5 = 1.02 + 3 * pitch + step_h / 2, 1.02 + 4 * pitch + step_h / 2
path(s, [(LEFT + flow_w, y5), (LEFT + flow_w + 0.2, y5), (LEFT + flow_w + 0.2, y4), (LEFT + flow_w, y4)])
text(s, LEFT + flow_w + 0.28, y4 - 0.02, 1.15, 0.8, 'хангалтгүй бол засаж, шинэ асуултаар дахин үнэлнэ', size=SMALL,
     color=MUTED)
caption(s, LEFT, 1.02 + 4 * pitch + step_h + 0.1, flow_w, 'Зураг 1. Судалгааны ажлын алхам')
x, y = 5.75, 1.02
for label, items in (('Хандлага', ['Систем хөгжүүлэлт ба бодит асуултаар хийх туршилт']),
                     ('Хэрэгсэл', ['Python, SQLite', 'BM25, multilingual-e5-small (хайлт)',
                                   'Gemini 3.5 Transcribe (яриа таних)', 'Edge TTS (дуу үүсгэх)',
                                   'HTML, JavaScript (вэб)']),
                     ('Үнэлгээ', ['Зөв хариулсан хувь (%)', 'Алба, өрөөг зөв заасан хувь (%)',
                                  'Зөв эх сурвалж эхний 3-т орсон хувь (%)', 'Хариу гарах хугацаа (сек)'])):
    heading(s, x, y, RIGHT - x, label)
    block = height_of(items, BODY, RIGHT - x, bullet=True)
    text(s, x, y + 0.31, RIGHT - x, block, items, bullet=True)
    y += 0.31 + block + 0.17

# ---- 5. use case diagram ----------------------------------------------------------------------------------------------
s = content_slide('АРГА ЗҮЙ: USE CASE ДИАГРАММ')
ROWS = [1.58, 2.22, 2.86, 3.58, 4.22]
SYS_L, SYS_R, UC_W, UC_H = 2.45, 7.55, 2.1, 0.5
UC1, UC2 = 2.62, 5.28                                   # left edges of the two columns of use cases
ACT_W, ACT_H = 1.5, 0.7
box(s, SYS_L, 1.0, SYS_R - SYS_L, 4.58 - 1.0, None, 'F7F7F7', BLACK, name='system')
text(s, SYS_L, 1.03, SYS_R - SYS_L, 0.22, 'Сургуулийн ухаалаг туслах', size=SMALL, bold=True, align=CENTER, anchor=MIDDLE)
# associations first, so shapes cover the line ends
BUS_L, BUS_R = 2.3, 7.7
seg(s, LEFT + ACT_W, ROWS[2], BUS_L, ROWS[2])
seg(s, BUS_L, ROWS[0], BUS_L, ROWS[4])
for row in ROWS:
    seg(s, BUS_L, row, UC1, row)
seg(s, UC2 + UC_W, ROWS[1], RIGHT - ACT_W, ROWS[1])
seg(s, UC2 + UC_W, ROWS[4], RIGHT - ACT_W, ROWS[4])
staff_y = (ROWS[2] + ROWS[3]) / 2
seg(s, UC2 + UC_W, ROWS[2], BUS_R, ROWS[2])
seg(s, UC2 + UC_W, ROWS[3], BUS_R, ROWS[3])
seg(s, BUS_R, ROWS[2], BUS_R, ROWS[3])
seg(s, BUS_R, staff_y, RIGHT - ACT_W, staff_y)
actor_x = LEFT + ACT_W / 2
seg(s, actor_x, ROWS[0] + ACT_H / 2, actor_x, ROWS[2] - ACT_H / 2 - 0.14)
box(s, actor_x - 0.09, ROWS[2] - ACT_H / 2 - 0.14, 0.18, 0.14, None, WHITE, BLACK, kind=MSO_SHAPE.FLOWCHART_MERGE)
seg(s, actor_x, ROWS[4] - ACT_H / 2, actor_x, ROWS[2] + ACT_H / 2 + 0.14)
box(s, actor_x - 0.09, ROWS[2] + ACT_H / 2, 0.18, 0.14, None, WHITE, BLACK, kind=MSO_SHAPE.ISOSCELES_TRIANGLE)
seg(s, UC1 + UC_W, ROWS[1], UC2, ROWS[1], arrow='open', dashed=True)
seg(s, UC1 + UC_W, ROWS[4], UC2, ROWS[4], arrow='open', dashed=True)
seg(s, UC1 + UC_W / 2, ROWS[3] - UC_H / 2, UC1 + UC_W / 2, ROWS[2] + UC_H / 2, arrow='open', dashed=True)
middle = (UC1 + UC_W + UC2) / 2
text(s, middle - 0.45, ROWS[1] - 0.24, 0.9, 0.19, '«include»', size=SMALL, align=CENTER, anchor=MIDDLE)
text(s, middle - 0.45, ROWS[4] - 0.24, 0.9, 0.19, '«include»', size=SMALL, align=CENTER, anchor=MIDDLE)
text(s, UC1 + UC_W / 2 + 0.06, (ROWS[2] + ROWS[3]) / 2 - 0.095, 0.9, 0.19, '«extend»', size=SMALL, anchor=MIDDLE)
for row, label, fill, line in ((ROWS[0], 'Бичгээр асуух', BLUE, BLUE_D), (ROWS[1], 'Дуугаар асуух', BLUE, BLUE_D),
                               (ROWS[2], ['Эх сурвалж, огноотой', 'хариулт авах'], BLUE, BLUE_D),
                               (ROWS[3], 'Хандах алба, өрөөг олох', VIOLET, VIOLET_D),
                               (ROWS[4], 'Хариултыг дуугаар сонсох', BLUE, BLUE_D)):
    box(s, UC1, row - UC_H / 2, UC_W, UC_H, label, fill, line, kind=MSO_SHAPE.OVAL, margins=(0, 0, 0, 0), name='use case')
for row, label, fill, line in ((ROWS[1], 'Яриаг текст болгох', ORANGE_L, ORANGE_D),
                               (ROWS[2], 'Сургуулийн хүснэгт оруулах', GREEN, GREEN_D),
                               (ROWS[3], 'Мэдээллийг шалгаж шинэчлэх', GREEN, GREEN_D),
                               (ROWS[4], 'Текстийг дуу болгох', ORANGE_L, ORANGE_D)):
    box(s, UC2, row - UC_H / 2, UC_W, UC_H, label, fill, line, kind=MSO_SHAPE.OVAL, margins=(0, 0, 0, 0), name='use case')
for x, row, lines, fill, line in (
        (LEFT, ROWS[0], ['Өдөр тутмын зочин', 'оюутан, эцэг эх, ажил горилогч'], BLUE_S, BLUE_D),
        (LEFT, ROWS[2], ['Зочин'], BLUE_S, BLUE_D),
        (LEFT, ROWS[4], ['Нээлттэй өдөрлөгийн зочин', 'элсэгч, эцэг эх'], BLUE_S, BLUE_D),
        (RIGHT - ACT_W, ROWS[1], ['Яриа таних үйлчилгээ', 'Gemini 3.5 Transcribe'], ORANGE, ORANGE_D),
        (RIGHT - ACT_W, staff_y, ['Сургуулийн ажилтан'], GREEN_S, GREEN_D),
        (RIGHT - ACT_W, ROWS[4], ['Дуу үүсгэх үйлчилгээ', 'Edge TTS'], ORANGE, ORANGE_D)):
    box(s, x, row - ACT_H / 2, ACT_W, ACT_H, lines, fill, line, margins=(0.02, 0, 0.02, 0), name='actor')
legend(s, [((BLUE_S, BLUE), BLUE_D, 'зочин ба түүний үйлдэл'), ((VIOLET,), VIOLET_D, 'хариулт олдоогүй үеийн чиглүүлэлт')],
       4.67)
legend(s, [((ORANGE, ORANGE_L), ORANGE_D, 'гадны үйлчилгээ ба түүний үйлдэл'),
           ((GREEN_S, GREEN), GREEN_D, 'сургуулийн ажилтан ба түүний үйлдэл')], 4.89)
caption(s, LEFT, 5.17, WIDTH, 'Зураг 2. Системийн use case диаграмм')

# ---- 6. system structure (native shapes; was a PNG) ---------------------------------------------------------------------
s = content_slide('АРГА ЗҮЙ: СИСТЕМИЙН БҮТЭЦ')
C1, C2, C3, C4, C5 = (0.62, 1.35), (2.15, 1.30), (3.73, 1.60), (5.55, 1.45), (7.95, 1.35)
R1, R2, R3, R4, R5 = 1.39, 2.02, 2.72, 3.38, 4.01
H2, H3 = 0.42, 0.56
for (x, w), label in zip((C1, C2, C3, C4, C5), ('Асуух', 'Ангилах', 'Хайх', 'Сонгох', 'Шалгаж хариулах')):
    text(s, x, 0.94, w, 0.2, label, size=SMALL, bold=True, align=CENTER, anchor=MIDDLE)


def node(column, center, lines, fill=BLUE, line=BLUE_D, height=H2):
    paragraphs = [[(lines[0], {})]] + [[(extra, {'color': MUTED})] for extra in lines[1:]]
    box(s, column[0], center - height / 2, column[1], height, paragraphs, fill, line, kind=MSO_SHAPE.ROUNDED_RECTANGLE,
        margins=(0.02, 0, 0.02, 0), name='node')


def mid(column):
    return column[0] + column[1] / 2


def right(column):
    return column[0] + column[1]


# edges (drawn before the nodes)
seg(s, mid(C1), R1 + H2 / 2, mid(C1), R2 - H3 / 2, arrow='solid')
seg(s, mid(C1), R2 + H3 / 2, mid(C1), R3 - H2 / 2, arrow='solid')
seg(s, mid(C1), R4 - H2 / 2, mid(C1), R3 + H2 / 2, arrow='solid')
seg(s, right(C1), R3, C2[0], R3, arrow='solid')
seg(s, 3.12, R3 - H2 / 2, 3.12, R2 + H2 / 2, arrow='solid')
text(s, 2.17, R2 + H2 / 2 + 0.045, 0.9, 0.19, 'тодорхойгүй', size=SMALL, color=MUTED, align=PP_ALIGN.RIGHT, anchor=MIDDLE)
BUS = 3.59
seg(s, right(C2), R3, BUS, R3)
seg(s, BUS, R1, BUS, R4)
for row in (R1, R2, R3, R4):
    seg(s, BUS, row, C3[0], row, arrow='solid')
seg(s, right(C3), R2 - 0.08, C4[0], R2 - 0.08, arrow='solid')
path(s, [(right(C3), R3), (5.44, R3), (5.44, R2 + 0.09), (C4[0], R2 + 0.09)])
seg(s, mid(C4), R2 + H2 / 2, mid(C4), R3 - H2 / 2, arrow='solid')
seg(s, right(C4), R2, C5[0], R2, arrow='solid')
text(s, right(C4) + 0.03, R2 - 0.21, 0.7, 0.19, 'олдоогүй', size=SMALL, color=MUTED, align=CENTER, anchor=MIDDLE)
seg(s, right(C4), R3 + 0.07, C5[0], R3 + 0.07, arrow='solid')
path(s, [(right(C3), R1), (7.8, R1), (7.8, R3 - 0.09), (C5[0], R3 - 0.09)])
text(s, 5.9, R1 - 0.21, 0.9, 0.19, 'тохирвол', size=SMALL, color=MUTED, align=CENTER, anchor=MIDDLE)
CHECK = 8.42
seg(s, CHECK, R3 - H2 / 2, CHECK, R2 + H2 / 2, arrow='solid')
text(s, CHECK + 0.05, R2 + H2 / 2 + 0.045, 0.8, 0.19, 'хангаагүй', size=SMALL, color=MUTED, anchor=MIDDLE)
seg(s, CHECK, R3 + H2 / 2, CHECK, R4 - H2 / 2, arrow='solid')
text(s, CHECK + 0.05, R3 + H2 / 2 + 0.025, 0.8, 0.19, 'хангасан', size=SMALL, color=MUTED, anchor=MIDDLE)
seg(s, right(C3), R4 - 0.1, C5[0], R4 - 0.1, arrow='solid')
text(s, 5.95, R4 - 0.31, 1.0, 0.19, 'мөр олдвол', size=SMALL, color=MUTED, align=CENTER, anchor=MIDDLE)
LOOP_Y = R4 + H3 / 2 + 0.06
path(s, [(4.9, R4 + H3 / 2), (4.9, LOOP_Y), (RIGHT, LOOP_Y), (RIGHT, R2), (right(C5), R2)])
text(s, 5.95, LOOP_Y - 0.21, 1.0, 0.19, 'мөр олдоогүй', size=SMALL, color=MUTED, align=CENTER, anchor=MIDDLE)
seg(s, mid(C5), R4 + H2 / 2, mid(C5), R5 - H2 / 2, arrow='solid')
node(C1, R1, ['Дуугаар асуух'])
node(C1, R2, ['Яриа таних', 'Gemini 3.5', 'Transcribe'], ORANGE, ORANGE_D, H3)
node(C1, R3, ['Асуултын текст'])
node(C1, R4, ['Бичгээр асуух'])
node(C2, R2, ['Тодруулж асуух'])
node(C2, R3, ['Асуулт ангилагч'])
node(C3, R1, ['Хадгалсан хариулт', 'утгаар тулгах'])
node(C3, R2, ['BM25', 'үгээр хайх'])
node(C3, R3, ['E5', 'утгаар хайх'])
node(C3, R4, ['Сургуулийн хүснэгт', 'өрөө, анги, багш, хуваарь'], height=H3)
node(C4, R2, ['RRF', 'хоёр дүнг нэгтгэх'])
node(C4, R3, ['Хэсэг сонгох дүрэм'])
node(C5, R2, ['Хандах алба, өрөөг заах'], VIOLET, VIOLET_D)
node(C5, R3, ['Хариултыг шалгах'])
node(C5, R4, ['Эх сурвалжтай хариулт'])
node(C5, R5, ['Дуугаар унших', 'Edge TTS'], ORANGE, ORANGE_D)
# data preparation
FRAME_T, FRAME_B = 3.93, 5.0
box(s, LEFT, FRAME_T, 7.72 - LEFT, FRAME_B - FRAME_T, None, None, MUTED, kind=MSO_SHAPE.ROUNDED_RECTANGLE, dashed=True,
    name='data frame')
text(s, LEFT + 0.1, FRAME_T + 0.03, 2.0, 0.19, 'Мэдээлэл бэлтгэх', size=SMALL, bold=True, anchor=MIDDLE)
D1, D2, D3, D4 = (0.74, 1.9), (2.88, 1.4), (4.52, 1.9), (6.62, 1.0)
DA, DB, DM, DH = 4.38, 4.78, 4.58, 0.36
path(s, [(right(D1), DA), (2.76, DA), (2.76, DM - 0.07), (D2[0], DM - 0.07)])
path(s, [(right(D1), DB), (2.76, DB), (2.76, DM + 0.07), (D2[0], DM + 0.07)])
seg(s, right(D2), DM, 4.4, DM)
seg(s, 4.4, DA, 4.4, DB)
seg(s, 4.4, DA, D3[0], DA, arrow='solid')
seg(s, 4.4, DB, D3[0], DB, arrow='solid')
path(s, [(right(D3), DA), (6.52, DA), (6.52, DM - 0.07), (D4[0], DM - 0.07)])
path(s, [(right(D3), DB), (6.52, DB), (6.52, DM + 0.07), (D4[0], DM + 0.07)])
for column, center, lines, height in ((D1, DA, ['Сургуулийн вэб сайт'], DH),
                                      (D1, DB, ['Сургуулийн өгсөн жагсаалт, хуваарь'], DH),
                                      (D2, DM, ['Баримтын сан', 'огноотой хувилбар'], H2),
                                      (D3, DA, ['Хайлтын хэсгүүд, хадгалсан хариулт'], DH),
                                      (D3, DB, ['Сургуулийн хүснэгт'], DH), (D4, DM, ['Мэдлэгийн мод'], H2)):
    node(column, center, lines, GREEN, GREEN_D, height)
legend(s, [((BLUE,), BLUE_D, 'системийн алхам'), ((ORANGE,), ORANGE_D, 'гадны үйлчилгээ'),
           ((GREEN,), GREEN_D, 'мэдээлэл'), ((VIOLET,), VIOLET_D, 'хариулт олдоогүй үеийн чиглүүлэлт')], 5.05)
caption(s, LEFT, 5.26, WIDTH, 'Зураг 3. Системийн бүтэц: асуултад хариулах алхам ба мэдээлэл бэлтгэх хэсэг')

# ---- 7. knowledge tree --------------------------------------------------------------------------------------------------
s = content_slide('АРГА ЗҮЙ: МЭДЛЭГИЙН МОД')
text(s, LEFT, 1.0, WIDTH, 0.3, 'Цуглуулсан мэдээллийг сургуулийн вэб сайтын цэсээр найман хүрээ, тэдгээрийн дэд сэдэвт '
     'ангилсан.', anchor=MIDDLE)
T0, PITCH, NODE_H = 1.5, 0.42, 0.33
L0, L1, L2, L3 = (0.62, 1.35), (2.3, 2.1), (4.75, 2.15), (7.25, 2.13)


def row_y(index):
    return T0 + index * PITCH + NODE_H / 2


AREAS = ['Сургуулийн тухай', 'Элсэлт', 'Сургалт, тэнхимүүд', 'Оюутны амьдрал', 'Карьер, хамтын ажиллагаа', 'Мэдээ',
         'Арга хэмжээ', 'Холбоо барих, байршил']
SUBS = [(0, 'Удирдлага, алба'), (1, 'Хөтөлбөр, сургалтын хэлбэр'), (2, 'Компьютерын ухааны тэнхим'),
        (3, 'Бусад тэнхимүүд'), (7, 'Барилгын давхар, өрөө')]
LEAVES = [(1, 'Мэргэжил, хөтөлбөр'), (2, 'Багш, ажлын өрөө, имэйл'), (3, 'Анги бүлэг, ангийн өрөө'),
          (4, 'Хичээлийн хуваарь')]
root_y = (row_y(0) + row_y(7)) / 2
seg(s, right(L0), root_y, 2.1, root_y, color=MUTED)
seg(s, 2.1, row_y(0), 2.1, row_y(7), color=MUTED)
for index in range(8):
    seg(s, 2.1, row_y(index), L1[0], row_y(index), color=MUTED)
seg(s, right(L1), row_y(0), L2[0], row_y(0), color=MUTED)
seg(s, right(L1), row_y(7), L2[0], row_y(7), color=MUTED)
seg(s, right(L1), row_y(2), 4.58, row_y(2), color=MUTED)
seg(s, 4.58, row_y(1), 4.58, row_y(3), color=MUTED)
for index in (1, 2, 3):
    seg(s, 4.58, row_y(index), L2[0], row_y(index), color=MUTED)
seg(s, right(L2), row_y(2), 7.08, row_y(2), color=MUTED)
seg(s, 7.08, row_y(1), 7.08, row_y(4), color=MUTED)
for index, _ in LEAVES:
    seg(s, 7.08, row_y(index), L3[0], row_y(index), color=MUTED)
box(s, L0[0], root_y - 0.3, L0[1], 0.6, [[('Сургуулийн', {'bold': True})], [('мэдээлэл', {'bold': True})]], BLUE, BLUE_D,
    kind=MSO_SHAPE.ROUNDED_RECTANGLE, name='root')
for index, label in enumerate(AREAS):
    box(s, L1[0], row_y(index) - NODE_H / 2, L1[1], NODE_H, label, BLUE, BLUE_D, kind=MSO_SHAPE.ROUNDED_RECTANGLE,
        color=NAVY, bold=True, name='area')
for index, label in SUBS:
    box(s, L2[0], row_y(index) - NODE_H / 2, L2[1], NODE_H, label, BLUE, BLUE_D, kind=MSO_SHAPE.ROUNDED_RECTANGLE,
        name='sub-topic')
for index, label in LEAVES:
    box(s, L3[0], row_y(index) - NODE_H / 2, L3[1], NODE_H, label, BLUE, BLUE_D, kind=MSO_SHAPE.ROUNDED_RECTANGLE,
        name='sub-topic')
caption(s, LEFT, T0 + 8 * PITCH + 0.05, WIDTH, 'Зураг 4. Мэдлэгийн мод: хүрээ ба дэд сэдэв (нэг тэнхимийн жишээгээр)')

# ---- 8. data and evaluation method ---------------------------------------------------------------------------------------
s = content_slide('АРГА ЗҮЙ: МЭДЭЭЛЛИЙН САН БА ҮНЭЛГЭЭ')
caption(s, LEFT, 1.04, 3.45, 'Хүснэгт 2. Цуглуулсан мэдээллийн эх сурвалж', align=PP_ALIGN.LEFT)
table(s, LEFT, 1.29, [1.25, 2.2], [
    ['Эх сурвалж', 'Мэдээлэл'],
    ['Сургуулийн вэб сайт', ['106 нийтэд нээлттэй хуудас', 'Сайтын агуулгаас бэлдсэн асуултууд']],
    ['Сургуулиас өгсөн хүснэгт', ['64 өрөө', '76 багш, ажилтан', '25 анги бүлэг', 'Хичээлийн хуваарийн 726 мөр']],
    ['Гадаад харилцаа, карьерын алба', ['7 баримт: хөтөлбөр, зар, удирдамж', 'Дадлага санал болгосон 56 Японы компани']]],
    bold_first=True, bullets=True)
EX, EW = 4.3, RIGHT - 4.3
half = (EW - 0.2) / 2
DEV = [[('Хөгжүүлэлтийн шалгалт', {'bold': True})],
       'сургууль, өрөө, анги, багшийн тухай болон мэдээлэлд байхгүй асуултаар алдааг олж засна']
FINAL = [[('Эцсийн үнэлгээ', {'bold': True})],
         'ресепшнд ирсэн хүмүүсийн асуусан, системийг засахад ашиглаагүй асуултаар хийнэ (2027 он)']
box(s, EX, 1.04, half, 1.12, DEV, BLUE, BLUE_D, kind=MSO_SHAPE.ROUNDED_RECTANGLE, margins=(0.06, 0.02, 0.06, 0.02))
box(s, EX + half + 0.2, 1.04, half, 1.12, FINAL, GREEN, GREEN_D, kind=MSO_SHAPE.ROUNDED_RECTANGLE,
    margins=(0.06, 0.02, 0.06, 0.02))
seg(s, EX + half / 2, 2.16, EX + half / 2, 2.4, arrow='solid')
seg(s, EX + half + 0.2 + half / 2, 2.16, EX + half + 0.2 + half / 2, 2.4, arrow='solid')
box(s, EX, 2.4, EW, 0.4, 'Хариулт бүрийг урьдчилан тэмдэглэсэн зөв хариулттай тулгах', 'F7F7F7', BLACK,
    kind=MSO_SHAPE.ROUNDED_RECTANGLE, bold=True)
assert text_width('болгоомжилсон', SMALL, True) < (EW - 0.3) / 4 - 0.06, 'a class name would break'
CLASS_W = (EW - 3 * 0.1) / 4
seg(s, EX + EW / 2, 2.8, EX + EW / 2, 2.92)
seg(s, EX + CLASS_W / 2, 2.92, EX + EW - CLASS_W / 2, 2.92)
for index, (name, detail, fill, line) in enumerate((
        # 12/07, supervisor: one scale from green (best) to red (worst)
        ('Зөв', 'асуусан утга бүрэн, эх сурвалж зөв', 'C8E6C9', '2E7D32'),
        ('Бүрэн бус', 'асуусан утгын зарим нь дутуу', 'FFF9C4', 'F9A825'),
        ('Хэт болгоомжилсон', 'мэдээлэлд байсан ч хариулалгүй чиглүүлсэн', 'FFE0B2', 'EF6C00'),
        ('Буруу', 'буруу утга, асуултад хамааралгүй', 'FFCDD2', 'C62828'))):
    x = EX + index * (CLASS_W + 0.1)
    seg(s, x + CLASS_W / 2, 2.92, x + CLASS_W / 2, 3.06, arrow='solid')
    box(s, x, 3.06, CLASS_W, 1.25, [[(name, {'bold': True})], detail], fill, line, kind=MSO_SHAPE.ROUNDED_RECTANGLE,
        margins=(0, 0.02, 0, 0.02))
caption(s, EX, 4.41, EW, 'Зураг 5. Системийг үнэлэх арга')

# ---- 9. technical solution ------------------------------------------------------------------------------------------------
s = content_slide('ХЭРЭГЖҮҮЛЭЛТ: ТЕХНИКИЙН ШИЙДЭЛ')
text(s, LEFT, 1.0, WIDTH, 0.3, 'Системийн хэсэг бүрд сонгосон техникийн шийдлийг Хүснэгт 3-т нэгтгэв.', anchor=MIDDLE)
caption(s, LEFT, 1.42, WIDTH, 'Хүснэгт 3. Системийн хэсэг ба техникийн шийдэл', align=PP_ALIGN.LEFT)
table(s, LEFT, 1.67, [2.3, WIDTH - 2.3], [
    ['Хэсэг', 'Шийдэл'],
    ['Мэдээллийн сан', 'SQLite; шинэ мэдээллийг огноотой тусдаа хувилбарт оруулж, шалгаад нийтэлнэ'],
    ['Хайлт', 'BM25 (үгээр) ба multilingual-e5-small (утгаар); хоёр жагсаалтыг RRF-ээр (k = 30) нэгтгэнэ'],
    ['Асуулт ангилах, хариулт сонгох', 'Асуултыг төрлөөр нь ангилж, эх сурвалжийн хэсгийг дүрмээр сонгон үгийг '
     'өөрчлөхгүй харуулна; олдоогүй бол хандах алба, өрөөг заана'],
    ['Хуваарь ба яриа', 'Багшийн хуваарийг асуусан өдөр, цагтай тулгана; өмнөх асуултын хүн, ангийг дараагийн асуултад '
     'дамжуулна; олон хэсэгтэй асуултыг салгаж хариулна'],
    ['Дуу', 'Яриа таних: Gemini 3.5 Transcribe API; дуу үүсгэх: Edge TTS (mn-MN-BataaNeural)'],
    ['Вэб', 'Python HTTP сервер; HTML, JavaScript']], bold_first=True, min_row=0.46)

# ---- 10. the system at work -------------------------------------------------------------------------------------------------
s = content_slide('СИСТЕМ АЖИЛЛАЖ БУЙ БАЙДАЛ')
SHOTS = ((SHOT1, 4.2, 'Зураг 6. Багшийн тухай асуултын хариулт: албан тушаал, өрөө, имэйл, заадаг хичээл, хуваарь'),
         (SHOT2, 4.32, 'Зураг 7. Байршлын асуултын хариулт: давхар, өрөө, ажлын цаг, ажилтан'))
x = LEFT
for file, shot_w, label in SHOTS:
    picture = s.shapes.add_picture(file, emu(x), emu(1.02), width=emu(shot_w))
    picture.line.color.rgb = RGBColor.from_string(GRID)
    picture.line.width = Pt(0.75)
    picture.name = 'chat screenshot'
    shot_h = picture.height / 914400
    assert 1.02 + shot_h < 4.85, 'the screenshot is too tall for the slide: retake it or narrow it'
    text(s, x, 1.02 + shot_h + 0.08, shot_w, 0.4, [[(label.split('.', 1)[0] + '.', {'bold': True, 'color': NAVY}),
                                                    (label.split('.', 1)[1], {})]], size=SMALL, align=CENTER, name='caption')
    x += shot_w + 0.24

# ---- 11. problems met ----------------------------------------------------------------------------------------------------
s = content_slide('ТУЛГАРСАН АСУУДАЛ БА ШИЙДЭЛ')
text(s, LEFT, 1.0, WIDTH, 0.3, 'Хөгжүүлэлтийн явцад тулгарсан асуудал ба одоогийн байдлыг Хүснэгт 4-т үзүүлэв.',
     anchor=MIDDLE)
caption(s, LEFT, 1.42, WIDTH, 'Хүснэгт 4. Тулгарсан асуудал ба одоогийн байдал', align=PP_ALIGN.LEFT)
table(s, LEFT, 1.67, [4.2, WIDTH - 4.2], [
    ['Тулгарсан асуудал', 'Одоогийн байдал'],
    ['Хариулт хэт богино: «Соронзонболд багш хэн бэ, хаана байдаг вэ?» → зөвхөн өрөө',
     'Хүний тухай асуултад албан тушаал, өрөө, сургуулийн имэйл, заадаг хичээлийг хамт хариулна'],
    ['Нэргүй асуулт («Захирал хаана байдаг вэ?»)',
     'Албан тушаал, албаар асуусныг таньж, бүртгэлтэй хүнээр нь хариулна'],
    ['Урт ярианд өмнөх хүнээ алддаг («Түүнтэй маргааш уулзаж болох уу?»)',
     'Хэсэгчлэн шийдсэн: өмнөх асуултын хүн, ангийг дараагийн асуултад дамжуулна; зарим дараагийн асуултыг алдсаар байна'],
    ['Багш тухайн цагт хичээлтэй эсэхийг хэлдэггүй', 'Хуваариар: хичээлтэй бол анги, өрөө; хичээлгүй бол ажлын өрөө'],
    ['Шалгах асуултыг өөрөө бичиж, системийг засахад ашигласан', 'Сургалтын албанаас хүмүүсийн их асуудаг 30 асуултыг авч шалгасан; зөв хариулсан хувийг ресепшний бодит '
     'асуултаар 2027 онд хэмжинэ']],
    min_row=0.5)

# ---- 12. expected results --------------------------------------------------------------------------------------------------
s = content_slide('ХҮЛЭЭГДЭЖ БУЙ ҮР ДҮН')
caption(s, LEFT, 1.02, WIDTH, 'Хүснэгт 5. Зорилт бүрийн үзүүлэлт, шалгуур, одоогийн байдал', align=PP_ALIGN.LEFT)
bottom = 1.27 + table(s, LEFT, 1.27, [0.75, 5.0, 1.2, WIDTH - 6.95], [
    ['Зорилт', 'Үзүүлэлт', 'Шалгуур', 'Одоо'],
    ['1', 'Системд оруулах сургуулийн мэдээлэл (төрлөөр)', '10 / 10', '9 / 10'],
    ['1', 'Мэдлэгийн модны дэд сэдэвт мэдээлэл орсон', '27 / 27', '27 / 27'],
    ['2', 'Мэдээлэлд байгаа асуултад зөв хариулсан хувь', '≥ 80%', '2027 онд'],
    ['2', 'Мэдээлэлд ороогүй асуултад алба, өрөө заасан хувь', '≥ 90%', '2027 онд'],
    ['2', 'Зөв эх сурвалж эхний 3 үр дүнд орсон хувь', '≥ 80%', '2027 онд'],
    ['3', 'Дуугаар асуусан асуултын зөв хувь', '≥ 70%', '2027 онд'],
    ['3', 'Сонсоод нэр, тоо, оныг зөв ойлгосон хувь', '≥ 90%', '2027 онд'],
    ['4', 'Бичгээр асуухад хариу гарах хугацаа', '≤ 2 сек', '2.4 сек']],
    aligns=[CENTER, PP_ALIGN.LEFT, CENTER, CENTER], min_row=0.29)
# 12/07: the footnote is not in the Canva deck, so the marks in the table were removed as well.
y = bottom + 0.38
half = (WIDTH - 0.4) / 2
for index, (label, body) in enumerate((
        ('Бүтээгдэхүүн', 'Ресепшний дэлгэц ба гар утаснаас нээгддэг, Монголоор бичгээр, дуугаар асуудаг вэб туслах'),
        ('Ач холбогдол', 'Ресепшн, сургуулийн ажилтан ижил мэдээллийг давтан тайлбарлах нь багасна'))):
    x = LEFT + index * (half + 0.4)
    heading(s, x, y, half, label)
    text(s, x, y + 0.31, half, 0.5, body)

# ---- 13. plan (Gantt as shapes) ---------------------------------------------------------------------------------------------
s = content_slide('АЖЛЫН ТӨЛӨВЛӨГӨӨ')
NAME_W, PCT_W = 2.75, 0.6
M0 = LEFT + NAME_W + PCT_W
MONTH = (RIGHT - M0) / 7
HEAD_Y, ROW_H = 1.02, 0.32
box(s, M0, HEAD_Y, RIGHT - M0, 0.3, None, NAVY, None, name='months')
text(s, LEFT + NAME_W, HEAD_Y, PCT_W - 0.08, 0.3, 'Явц', size=SMALL, color=NAVY, bold=True, align=PP_ALIGN.RIGHT,
     anchor=MIDDLE)
for index, label in enumerate(('11-р сар', '12-р сар', '1-р сар', '2-р сар', '3-р сар', '4-р сар', '5-р сар')):
    text(s, M0 + index * MONTH, HEAD_Y, MONTH, 0.3, label, size=SMALL, color=WHITE, bold=True, align=CENTER, anchor=MIDDLE)
PLAN = [('Шаардлага, мэдээлэл цуглуулах', '90%', [(0, 1, 'done'), (1, 2.19, 'plan')], None, False),
        ('Систем хөгжүүлэх', '26%', [(0, 1, 'done'), (1, 3.49, 'plan')], None, False),
        ('Үзлэг №1', '', [], 1.2, True),
        ('Ресепшний бодит асуулт цуглуулах', '0%', [(3.0, 3.71, 'plan')], None, False),
        ('Онол, судалгааны тойм', '26%', [(0, 1, 'done'), (1, 3.59, 'plan')], None, False),
        ('Эцсийн үнэлгээ', '0%', [(3.5, 4.24, 'plan')], None, False),
        ('ТСА-ийн бичвэр бичих', '14%', [(0, 1, 'done'), (1, 7, 'thesis')], None, True),
        ('Бүтэн ноорог (≤ 40 хуудас)', '', [], 4.49, False),
        ('Урьдчилсан хамгаалалт', '', [], 5.44, False),
        ('Эцсийн хамгаалалт', '', [], 6.84, True)]
BAR = {'done': (GREEN, GREEN_D), 'plan': (BLUE, BLUE_D), 'thesis': (NAVY, NAVY)}
for index, (name, percent, bars, milestone, strong) in enumerate(PLAN):
    y = HEAD_Y + 0.34 + index * ROW_H
    if index % 2 == 0:
        box(s, LEFT, y, WIDTH, ROW_H, None, ZEBRA, None, name='row')
    text(s, LEFT + 0.06, y, NAME_W - 0.06, ROW_H, name, size=SMALL, bold=strong, anchor=MIDDLE)
    if percent:
        text(s, LEFT + NAME_W, y, PCT_W - 0.08, ROW_H, percent, size=SMALL, color=NAVY, bold=True,
             align=PP_ALIGN.RIGHT, anchor=MIDDLE)
    for start, end, kind in bars:
        fill, line = BAR[kind]
        box(s, M0 + start * MONTH + 0.01, y + 0.07, (end - start) * MONTH - 0.02, ROW_H - 0.14, None, fill, line,
            name='bar ' + kind)
    if milestone is not None:
        box(s, M0 + milestone * MONTH - 0.1, y + 0.06, 0.2, 0.2, None, ORANGE, ORANGE_D, kind=MSO_SHAPE.DIAMOND,
            name='milestone')
LEGEND_Y = HEAD_Y + 0.34 + len(PLAN) * ROW_H + 0.1
cursor = LEFT + 0.9
for kind, fill, line, label in ((MSO_SHAPE.RECTANGLE, GREEN, GREEN_D, 'хийгдсэн'),
                                (MSO_SHAPE.RECTANGLE, BLUE, BLUE_D, 'төлөвлөсөн'),
                                (MSO_SHAPE.RECTANGLE, NAVY, NAVY, 'ТСА-ийн бичвэр'),
                                (MSO_SHAPE.DIAMOND, ORANGE, ORANGE_D, 'үзлэг, хамгаалалт (огноог тэнхим тогтооно)')):
    diamond = kind == MSO_SHAPE.DIAMOND
    box(s, cursor, LEGEND_Y + (0.0 if diamond else 0.03), 0.19 if diamond else 0.24, 0.19 if diamond else 0.13, None,
        fill, line, kind=kind, name='legend')
    text(s, cursor + 0.3, LEGEND_Y, 3.2, 0.19, label, size=SMALL, anchor=MIDDLE, name='legend')
    cursor += 0.3 + text_width(label, SMALL) + 0.3
caption(s, LEFT, LEGEND_Y + 0.3, WIDTH, 'Зураг 8. Ажлын төлөвлөгөө ба явц (2026 оны 11-р сар – 2027 оны 5-р сар)')

# ---- 14. plan by month -----------------------------------------------------------------------------------------------------
s = content_slide('АЖЛЫН ТӨЛӨВЛӨГӨӨ: САР БҮРИЙН ДЭЛГЭРЭНГҮЙ')
caption(s, LEFT, 1.02, WIDTH, 'Хүснэгт 6. Сар бүрийн ажил', align=PP_ALIGN.LEFT)
table(s, LEFT, 1.27, [1.05, 3.05, 2.4, WIDTH - 6.5], [
    ['Сар', 'Систем, техникийн ажил', 'Туршилт, үнэлгээ', 'ТСА-ийн бичвэр'],
    ['12-р сар\nW07–W10', ['Хэрэгжүүлсэн хайлтын аргуудыг (BM25, E5, RRF) хэмжиж харьцуулах', 'Хариулт сонгох хоёр аргыг харьцуулах'],
     ['Сургалтын албаны 30 асуултад дутуу мэдээллийг нөхөж, дахин шалгах'], ['2-р бүлэг: онолын тойм', 'Завсрын дүгнэлт']],
    ['1-р сар\nW11–W14', ['Нэр, тоо, оныг дуугаар зөв уншуулах', 'Хариулт ба дуу танилтын гол алдааг засах',
                          'Мэдээлэл шинэчлэх, тасалдлыг шалгах'],
     ['Олон хүний бичлэгээр яриа таних туршилт', 'Хариултыг сонсож ойлгосныг шалгах'],
     ['3-р бүлэгт туршилтын аргыг нэмэх']],
    ['2-р сар\nW15–W18', ['Бичсэн ба ярьсан асуултыг харьцуулах', 'Өөр компьютер дээр ажиллуулах', 'Эцсийн хувилбар'],
     ['Ресепшний бодит асуулт цуглуулах'], ['4-р бүлгийн бүтэц, хүснэгтүүд']],
    ['3-р сар\nW19–W22', ['Үнэлгээний дүнгээр алдааг засах'], ['Хүний үнэлгээ', 'Алдааны шинжилгээ'],
     ['Үр дүнг бичих', 'Бүтэн ноорог (≤ 40 хуудас)']],
    ['4-р сар\nW23–W27', ['Үзүүлэн бэлдэх', 'Давтан ажиллуулах заавар'], ['Урьдчилсан хамгаалалт'],
     ['Комиссын саналаар засах']],
    ['5-р сар\nW28–W31', ['Системийг хүлээлгэн өгөх'], ['Хамгаалалтын давтлага'],
     ['Эцсийн бичвэр, хураангуй', 'Эцсийн хамгаалалт']]], bold_first=True, bullets=True, min_row=0.46)

# ---- 15. conclusion --------------------------------------------------------------------------------------------------------
s = content_slide('ДҮГНЭЛТ')
half = (WIDTH - 0.5) / 2
for index, (label, items) in enumerate((
        ('Хийсэн ажил', ['Вэб сайтын 106 хуудас, сургуулиас өгсөн 4 хүснэгт, карьерын албаны 7 баримтыг нэг мэдээллийн '
                         'санд оруулж, мэдлэгийн модоор ангилсан',
                         'Бичгээр асуухад эх сурвалжтай хариулт өгдөг, олдоогүй үед хандах алба, өрөөг заадаг чатыг '
                         'хэрэгжүүлсэн',
                         'Яриа таних, хариултыг дуугаар унших үйлчилгээг системд холбосон']),
        ('Цаашдын ажил', ['Хайлтын аргуудыг (BM25, E5, RRF) хэмжиж харьцуулах',
                          'Системийн хөгжүүлэлт',
                          'Олон хүний бичлэгээр яриа таних туршилт хийх',
                          'Ресепшний бодит асуултаар эцсийн үнэлгээ хийх (2027 он)']))):
    x = LEFT + index * (half + 0.5)
    heading(s, x, 1.02, half, label)
    y = 1.4
    for number, item in enumerate(items, 1):
        block = height_of([item], BODY, half - 0.36)
        text(s, x, y, 0.3, 0.25, f'{number}.', color=TEAL, bold=True)
        text(s, x + 0.36, y, half - 0.36, block, item)
        y += block + 0.16
LIMIT = ('Системийн зөв хариулсан хувийг хэмжээгүй байгаа: шалгах асуултыг өөрөө бичиж, системийг засахад ашигласан '
         'тул эцсийн үнэлгээг ресепшний бодит асуултаар хийнэ.')
box(s, LEFT, 4.48, WIDTH, 0.74, None, BAND, None, name='band')
text(s, LEFT + 0.12, 4.48, WIDTH - 0.24, 0.74, LIMIT, anchor=MIDDLE)

# ---- 16. references (numbers of the teacher draft, 2026-11-30) ---------------------------------------------------------------
s = content_slide('АШИГЛАСАН ЭХ СУРВАЛЖ')
REFERENCES = [
    '[1] C. Antico, S. Giordano, C. Koyuturk, D. Ognibene. Unimib Assistant: Designing a student-friendly RAG-based '
    'chatbot for all their needs. AIxHMI 2024. arXiv:2411.19554.',
    '[2] M. Tao et al. ALOHA: Empowering multilingual agent for university orientation with hierarchical retrieval, '
    '2025. arXiv:2505.08130.',
    '[3] L. Matic, S. Zajmovic. Design and implementation of a retrieval-augmented chatbot for the International Burch '
    'University website. INFOTEH-JAHORINA, 2026.',
    '[6] P. Lewis et al. Retrieval-augmented generation for knowledge-intensive NLP tasks. NeurIPS 2020, pp. 9459–9474.',
    '[7] S. Robertson, H. Zaragoza. The probabilistic relevance framework: BM25 and beyond. Foundations and Trends in '
    'Information Retrieval, 3(4):333–389, 2009.',
    '[8] L. Wang et al. Multilingual E5 text embeddings: A technical report, 2024. arXiv:2402.05672.',
    '[9] G. V. Cormack, C. L. A. Clarke, S. Büttcher. Reciprocal rank fusion outperforms Condorcet and individual rank '
    'learning methods. SIGIR 2009, pp. 758–759.']
text(s, LEFT, 1.0, WIDTH, 0.3, 'Дугаар нь ТСА-ийн бичвэрийн ном зүйн дугаар.', color=MUTED, anchor=MIDDLE)
y = 1.42
for reference in REFERENCES:
    block = height_of([reference], SMALL, WIDTH)
    text(s, LEFT, y, WIDTH, block, reference, size=SMALL)
    y += block + 0.13

# ---- 17. thank you (the cover's picture and logo) -------------------------------------------------------------------------------
s = blank_slide(cover)
list(graft(s, cover, [node for node in cover.shapes._spTree if node.tag == qn('p:sp')][:2]))
text(s, 1.0, 2.2, 8.0, 0.8, 'БАЯРЛАЛАА', size=36, color=TITLE_BLUE, bold=True, align=CENTER, anchor=MIDDLE)
text(s, 1.0, 3.25, 8.0, 0.35, '«Өөрийн гараар улсаа бүтээнэ»', size=BODY, color=TITLE_BLUE, italic=True, align=CENTER,
     anchor=MIDDLE)
s.notes_slide.notes_text_frame.text = NOTES['thanks']

# ---- drop the department file's own content slides -------------------------------------------------------------------------------
id_list = deck.slides._sldIdLst
for slide_id in list(id_list)[1:15]:
    deck.part.drop_rel(slide_id.rId)
    id_list.remove(slide_id)
deck.core_properties.title = 'ШМТК-ийн ухаалаг туслах — ТСА-ийн үзлэг №1'
deck.core_properties.author = 'Б.Сэргэлэн'
deck.save(OUT)
print('saved', OUT, len(deck.slides), 'slides')
if len(sys.argv) > 6:
    lines = ['# Үзлэг №1-ийн яриа — дек v126 (2026-12-07)', '',
             'Слайд бүрийн тэмдэглэлтэй ижил бичвэр. Хугацаа нь тооцоо (чанга уншиж хэмжээгүй); нийт '
             f'{sum(SECONDS.values()) // 60} мин {sum(SECONDS.values()) % 60} сек орчим, илтгэл 7 минут.', '']
    for number, (key, note) in enumerate(NOTES.items(), 1):
        lines += [f'## {number}. {TITLES.get(key, key)} — {SECONDS[key]} сек', '', note, '']
    with open(sys.argv[6], 'w', encoding='utf-8', newline=chr(10)) as handle:
        handle.write(chr(10).join(lines))
    print('talk', sys.argv[6], sum(len(note.split()) for note in NOTES.values()), 'words', sum(SECONDS.values()), 's')
