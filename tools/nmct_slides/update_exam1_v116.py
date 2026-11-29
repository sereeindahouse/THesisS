"""Examination No.1 deck v113 -> v116 (2026-11-29). v115 plus: slide 7 shows only measured indicators against their
   targets (the guide's «Одоо / Зорилт» chart); the plan slide drops the guessed per-task percentages. Earlier notes:
- rationale no longer about «where is the room»: Tao et al. 2025 (ALOHA, read in full): a general chatbot answered
  29% of 100 real campus questions, a system searching the school's own documents 94%;
- slide 3 gap and table without the room focus, ALOHA row added;
- knowledge tree in one colour, no legend (user's choice, told that the teacher on 11/17 wanted distinct colours);
- progress counted from the plan (WEEKLY-PLAN) items: data 9/11, system 7/16, Word 3/10, reading 12/46.

v114:

    python tools/nmct_slides/update_exam1_v114.py <pylibs> <v113.pptx> <v114.pptx>

The user (11/29, after reading v113 against «ТСА үзлэгийн слайд бэлдэх заавар»): do it in the guide's exact format;
the separate «ЗОРИЛГО» and «ЗОРИЛТ» slides go into the guide's slide 2 (rationale → problem → goal, objectives below);
the rationale must not rest on one list of reception topics (tutoring, interviews are rarely asked); the loop arrow on
the method slide was broken; use charts and the current progress instead of raw text; drop the long text under the plan.

- slide 2: «СУДАЛГААНЫ ҮНДЭСЛЭЛ БА ЗОРИЛГО» — three cards with block arrows, four objective boxes. The approved goal
  and objective wording (CLAUDE.md 11/15 (5)) is kept word for word; only the layout changes.
- slide 3 (was 5): the MUST robot row leaves the table, as in thesis Table 2.x (no public description of it).
- slide 4 (was 6): steps as the guide draws them, one freeform loop arrow (one path, horizontal/vertical only).
- slide 6 (was 8): the column captions «Дэд сэдэв (жишээ)», «Нэг тэнхимийн мэдээлэл» go (the thesis text explains).
- slide 7 (was 9): table «Үзүүлэлт | Шалгуур | Одоо» per objective + progress bars drawn as shapes (Canva drew a
  native chart's labels over the bars).
  Objective 1 is measured by what was asked from the school and by the knowledge tree, not by the reception list.
  Response time 0.72 s = median of 30 written questions on the main server, 2026-11-29 (scratch latency.py).
- slide 8 (was 10): the long basis text under the plan goes to the speaker notes; row 1 rebased on the school tables.
"""
import sys

sys.path.insert(0, sys.argv[1])
sys.stdout.reconfigure(encoding='utf-8')
from lxml import etree                                           # noqa: E402
from pptx import Presentation                                    # noqa: E402

from pptx.dml.color import RGBColor                              # noqa: E402

from pptx.enum.shapes import MSO_SHAPE                           # noqa: E402
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN                  # noqa: E402
from pptx.oxml.ns import qn                                      # noqa: E402
from pptx.util import Emu, Pt                                    # noqa: E402

BASE, OUT = sys.argv[2:4]
FONT = 'Times New Roman'
BLACK = RGBColor(0, 0, 0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
NAVY = RGBColor(0x1F, 0x3A, 0x93)
GREY = RGBColor(0x55, 0x55, 0x55)
CARD_F, CARD_D = RGBColor(0xE8, 0xEE, 0xF7), RGBColor(0xC9, 0xD3, 0xE6)
SKY = RGBColor(0x00, 0x9F, 0xE3)
BLUE_F, BLUE_D = RGBColor(0xBF, 0xDB, 0xF7), RGBColor(0x1F, 0x5F, 0xA8)
GREEN_F, GREEN_D = RGBColor(0xC8, 0xE6, 0xC9), RGBColor(0x2E, 0x7D, 0x32)
PINK_F, PINK_D = RGBColor(0xE1, 0xBE, 0xE7), RGBColor(0x7B, 0x1F, 0xA2)
M = 1_000_000
L, R = 1_911_057, 16_300_000

prs = Presentation(BASE)
slides = list(prs.slides)
cover, s_reason, s_goal, s_objectives, s_research, s_method, s_system, s_tree, s_results, s_plan, s_thanks = slides


# ------------------------------------------------------------------------------------------------ helpers
def walk(shapes):
    for item in shapes:
        yield item
        if item.shape_type == 6:
            yield from walk(item.shapes)


def clear_body(slide):
    """Keep the frame (logo and title groups, title underline, page number); remove the rest."""
    for item in list(slide.shapes):
        if item.shape_type == 6 or item.name in ('AutoShape 15', 'AutoShape 9', 'TextBox 17', 'TextBox 10'):
            continue
        item._element.getparent().remove(item._element)


def set_title(slide, title):
    box = next(s for s in walk(slide.shapes) if s.has_text_frame and s.text_frame.text.strip()
               and s.text_frame.text.isupper() and len(s.text_frame.text) > 5)
    box.text_frame.paragraphs[0].runs[0].text = title
    for extra in box.text_frame.paragraphs[0].runs[1:]:
        extra._r.getparent().remove(extra._r)
    line = next(s for s in slide.shapes if s.name in ('AutoShape 15', 'AutoShape 9'))
    line.width = Emu(min(13_000_000, 285_000 * len(title)))


def set_number(slide, number):
    for item in slide.shapes:
        if item.has_text_frame and item.left > 16_000_000 and item.top > 9_000_000 and item.text_frame.paragraphs[0].runs:
            item.text_frame.paragraphs[0].runs[0].text = str(number)


def text(slide, x, y, w, h, lines, size=16, color=BLACK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         name=None, space=4):
    box = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = frame.margin_right = Emu(0)
    frame.margin_top = frame.margin_bottom = Emu(0)
    if isinstance(lines, str):
        lines = [lines]
    for k, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if k == 0 else frame.add_paragraph()
        paragraph.alignment = align
        paragraph.space_after = Pt(space)
        parts = line if isinstance(line, list) else [(line, {})]
        for part, opts in parts:
            run = paragraph.add_run()
            run.text = part
            run.font.name = FONT
            run.font.size = Pt(opts.get('size', size))
            run.font.bold = opts.get('bold', bold)
            run.font.italic = opts.get('italic', False)
            run.font.color.rgb = opts.get('color', color)
    if name:
        box.name = name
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


def labelled(slide, x, y, w, h, lines, fill, line, name, size=16, color=BLACK, bold_first=True):
    box = card(slide, x, y, w, h, fill, line, name, radius=0.10)
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_left = frame.margin_right = Emu(120_000)
    for k, line_text in enumerate(lines):
        paragraph = frame.paragraphs[0] if k == 0 else frame.add_paragraph()
        paragraph.alignment = PP_ALIGN.CENTER
        run = paragraph.add_run()
        run.text = line_text
        run.font.name = FONT
        run.font.size = Pt(size if k == 0 else size - 3)
        run.font.bold = bold_first and k == 0
        run.font.color.rgb = color
    return box


def block_arrow(slide, x, y, w, h, direction, color, name):
    shape = MSO_SHAPE.RIGHT_ARROW if direction == 'right' else MSO_SHAPE.DOWN_ARROW
    arrow = slide.shapes.add_shape(shape, Emu(x), Emu(y), Emu(w), Emu(h))
    arrow.fill.solid()
    arrow.fill.fore_color.rgb = color
    arrow.line.fill.background()
    arrow.shadow.inherit = False
    arrow.name = name
    return arrow


def table(slide, x, y, w, rows, widths, size=14, row_h=440_000, header_fill=NAVY, center_cols=()):
    shape = slide.shapes.add_table(len(rows), len(rows[0]), Emu(x), Emu(y), Emu(w), Emu(row_h * len(rows)))
    tbl = shape.table
    tbl.first_row = True
    for c, width in enumerate(widths):
        tbl.columns[c].width = Emu(width)
    for r, row in enumerate(rows):
        tbl.rows[r].height = Emu(row_h)
        for c, value in enumerate(row):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = header_fill if r == 0 else (CARD_F if r % 2 == 0 else WHITE)
            cell.margin_left = cell.margin_right = Emu(70_000)
            cell.margin_top = cell.margin_bottom = Emu(20_000)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            paragraph = cell.text_frame.paragraphs[0]
            paragraph.alignment = PP_ALIGN.CENTER if c in center_cols else PP_ALIGN.LEFT
            run = paragraph.add_run()
            run.text = value
            run.font.name = FONT
            run.font.size = Pt(size)
            run.font.bold = r == 0
            run.font.color.rgb = WHITE if r == 0 else BLACK
    tbl_pr = shape._element.graphic.graphicData.tbl.tblPr
    tbl_pr.set('bandRow', '0')
    for tc in shape._element.iter(qn('a:tc')):
        tc_pr = tc.get_or_add_tcPr()
        for side in ('a:lnL', 'a:lnR', 'a:lnT', 'a:lnB'):
            ln = etree.SubElement(tc_pr, qn(side), w='9525')
            fill = etree.SubElement(ln, qn('a:solidFill'))
            etree.SubElement(fill, qn('a:srgbClr'), val='C9D3E6')
        for child in [child for child in tc_pr if child.tag == qn('a:solidFill')]:
            tc_pr.remove(child)
            tc_pr.append(child)
    return shape


def loop_arrow(slide, points, color, name):
    """One open path through horizontal/vertical points with an arrow head at the last point."""
    builder = slide.shapes.build_freeform(Emu(points[0][0]), Emu(points[0][1]), scale=1.0)
    builder.add_line_segments([(Emu(x), Emu(y)) for x, y in points[1:]], close=False)
    path = builder.convert_to_shape()
    path.fill.background()
    path.line.color.rgb = color
    path.line.width = Pt(2.25)
    ln = path.line._get_or_add_ln()
    tail = etree.SubElement(ln, qn('a:tailEnd'))
    tail.set('type', 'triangle')
    tail.set('w', 'med')
    tail.set('len', 'med')
    path.shadow.inherit = False
    path.name = name
    return path


def notes(slide, words):
    slide.notes_slide.notes_text_frame.text = words


TOP = 2_500_000

# ------------------------------------------------------------------------ slide 2: rationale, problem, goal, objectives
clear_body(s_reason)
set_title(s_reason, 'СУДАЛГААНЫ ҮНДЭСЛЭЛ БА ЗОРИЛГО')
cw, arrow_gap, ch = 4_250_000, 820_000, 3_150_000
xs = [L, L + cw + arrow_gap, L + 2 * (cw + arrow_gap)]
card(s_reason, xs[0], TOP, cw, ch, CARD_F, None, 'Card ҮНДЭСЛЭЛ')
card(s_reason, xs[1], TOP, cw, ch, CARD_F, None, 'Card АСУУДАЛ')
card(s_reason, xs[2], TOP, cw, ch, NAVY, None, 'Card ЗОРИЛГО')
pad = 260_000
text(s_reason, xs[0] + pad, TOP + 200_000, cw - 2 * pad, 380_000, 'ҮНДЭСЛЭЛ', 15, SKY, True)
text(s_reason, xs[0] + pad, TOP + 560_000, cw - 2 * pad, 700_000, '29% ба 94%', 36, NAVY, True)
text(s_reason, xs[0] + pad, TOP + 1_330_000, cw - 2 * pad, 1_750_000,
     ['Их сургуулийн тухай бодит 100 асуултад сургуулийн баримтгүй ерөнхий чатбот 29%-д, сургуулийн '
      'баримтаас хайдаг систем 94%-д зөв хариулсан [1]. Шинэ элсэгчид мэдээллээ хаанаас хайхаа мэддэггүй [1].'], 14)
text(s_reason, xs[1] + pad, TOP + 200_000, cw - 2 * pad, 380_000, 'АСУУДАЛ', 15, SKY, True)
text(s_reason, xs[1] + pad, TOP + 640_000, cw - 2 * pad, 2_400_000,
     ['ШМТК-ийн мэдээлэл вэб сайт, сургуулийн дотоод хүснэгтэд тархсан тул ерөнхий чатбот мэдэхгүй; '
      'ирсэн хүн ажилтнаас асууж, ажилтнууд ижил мэдээллийг давтан тайлбарладаг*.'], 16)
text(s_reason, xs[2] + pad, TOP + 200_000, cw - 2 * pad, 380_000, 'ЗОРИЛГО', 15, WHITE, True)
text(s_reason, xs[2] + pad, TOP + 640_000, cw - 2 * pad, 2_400_000,
     ['Сургуулийн албан мэдээллийг Монгол хэлээр бичиж эсвэл ярьж асуухад сургуулийн баримтаас хариулт өгч, '
      'дуугаар уншдаг систем хөгжүүлэх.'], 17, WHITE)
for k in range(2):
    block_arrow(s_reason, xs[k] + cw + 170_000, TOP + ch // 2 - 220_000, arrow_gap - 340_000, 440_000, 'right', SKY,
                f'Arrow {k + 1}')
oy = TOP + ch + 300_000
text(s_reason, L, oy, 4_000_000, 380_000, 'ЗОРИЛТ', 15, SKY, True)
objectives = ['1. Сургуулийн албан мэдээллийг цуглуулж, хайж болох сан бүрдүүлэх',
              '2. Асуултад тохирох баримтыг олж, эх сурвалжтай хариулт гаргах',
              '3. Монгол яриаг текст болгож, хариултыг дуугаар унших',
              '4. Бүгдийг нэг систем болгож хөгжүүлэх']
ow, ogap = (R - L - 3 * 300_000) // 4, 300_000
for k, objective in enumerate(objectives):
    x = L + k * (ow + ogap)
    card(s_reason, x, oy + 450_000, ow, 1_250_000, RGBColor(0xF3, 0xF6, 0xFB), CARD_D, f'Objective {k + 1}', radius=0.06)
    text(s_reason, x + 180_000, oy + 450_000 + 150_000, ow - 360_000, 1_000_000, objective, 15, anchor=MSO_ANCHOR.MIDDLE)
text(s_reason, L, oy + 1_870_000, R - L, 600_000,
     ['* Сургалтын албаны ажилтнуудтай хийсэн уулзалт (2026.11.09).   '
      '[1] Tao нар, 2025 — Бээжингийн их сургууль, хятад хэл дээрх асуулт, ChatGPT (gpt-4o).'], 11, GREY)
notes(s_reason, 'Яагаад энэ сэдэв вэ гэвэл: Бээжингийн их сургуульд хийсэн судалгаагаар их сургуулийн тухай бодит 100 асуултад '
      'сургуулийн баримтгүй ерөнхий чатбот 29 хувьд, сургуулийн баримтаас хайдаг систем 94 хувьд зөв хариулсан. Өөрөөр хэлбэл ерөнхий '
      'чатбот тухайн сургуулийн мэдээллийг мэддэггүй. Манай сургуулийн мэдээлэл ч вэб сайт, дотоод хүснэгтэд тархсан тул ажилтнууд '
      'ижил мэдээллийг давтан тайлбарладаг гэж сургалтын алба хэлсэн. '
      'Тиймээс зорилго: Монголоор бичиж эсвэл ярьж асуухад сургуулийн баримтаас хариулж, дуугаар уншдаг систем хөгжүүлэх. '
      'Үүний тулд дөрвөн зорилт тавьсан: мэдээлэл цуглуулж сан бүрдүүлэх, эх сурвалжтай хариулт гаргах, дуу, бүгдийг нэг систем болгох. '
      'Зорилт бүр хүлээгдэж буй үр дүнгийн хүснэгтэд мөртэй. (60 сек)')

# ------------------------------------------------------------------------ slide 3: state of research (robot row out)
for item in list(s_research.shapes):
    if item.has_table:
        box = (item.left, item.top, item.width)
        item._element.getparent().remove(item._element)
    elif item.has_text_frame and item.text_frame.text.startswith('[1] Antico'):
        paragraph = item.text_frame.paragraphs[0]
        paragraph.runs[0].text = ('[1] Antico нар, 2024 · [2] Matic, Zajmovic, 2026 · [5] Lewis нар, 2020 · '
                                  '[6] Robertson, Zaragoza, 2009 · [7] Wang нар, 2024 · [8] Cormack нар, 2009 · '
                                  '[9] Tao нар, 2025 · Facebook чатбот: 2026.11.26-ны нэг удаагийн ажиглалт')
        for extra in paragraph.runs[1:]:
            extra._r.getparent().remove(extra._r)
    elif item.has_text_frame and item.text_frame.text.startswith('Судалгааны цоорхой'):
        runs = item.text_frame.paragraphs[0].runs
        runs[-1].text = ('сургуулийн өөрийн баримтаас хайж хариулдаг систем бусад хэлэнд бий [1, 2, 9] боловч хариултаа '
                         'хэлний загвараар бичүүлдэг; Монгол хэлээр, эх сурвалжийн өгүүлбэрийг үгчлэн харуулж, олдоогүй үед '
                         'хандах албыг заадаг систем уншсан бүтээлүүдэд олдсонгүй.')
        for extra in runs[1:-1]:
            extra._r.getparent().remove(extra._r)
rows3 = [['Систем', 'Хэл, хэлбэр', 'Хариулт гаргах арга', 'Эх сурвалж'],
         ['Unimib Assistant, Итали [1]', 'Бичгээр', 'Хэлний загвар бичнэ', 'Холбоос; заримдаа ажилладаггүй'],
         ['Бурч их сургууль [2]', 'Бичгээр', 'Хэлний загвар бичнэ', 'Дурдаагүй'],
         ['ALOHA, Бээжингийн их сургууль [9]', 'Хятад, англи, франц; бичгээр', 'Хэлний загвар бичнэ', 'Эх баримтын нэр'],
         ['ШМТК-ийн Facebook чатбот', 'Монгол, бичгээр', '«Generated by AI»', 'Харуулдаггүй'],
         ['Энэ ажил', 'Монгол, бичгээр ба дуугаар', 'Эх сурвалжийн өгүүлбэрийг үгчлэн', 'Эх сурвалж, огноо']]
table(s_research, box[0], box[1], box[2], rows3, [2_500_000, 2_000_000, 2_200_000, box[2] - 6_700_000], size=12,
      row_h=560_000)
notes(s_research, 'Онолын хувьд хайлтаар баяжуулсан хариултын (RAG) хайгч хэсгийг ашигладаг, харин хариултыг хэлний загвараар '
      'бичүүлэхгүй, эх сурвалжийн өгүүлбэрийг сонгоно. Үгээр хайдаг BM25, утгаар хайдаг E5 хоёрын жагсаалтыг RRF томьёогоор нэгтгэнэ. '
      'Төстэй системүүд: Итали, Босни, Хятадын их сургуулиудын туслах сургуулийн баримтаас хайгаад хариултаа хэлний загвараар '
      'бичдэг; манай сургуулийн Facebook чатбот эх сурвалж харуулдаггүй. Монгол хэлээр, эх сурвалжийн өгүүлбэрийг үгчлэн харуулж, '
      'олдоогүй үед хандах албыг заадаг систем уншсан бүтээлүүдэд олдсонгүй. (60 сек)')

# ------------------------------------------------------------------------ slide 4: method (guide's flow, one loop path)
clear_body(s_method)
set_title(s_method, 'СУДАЛГААНЫ АРГА ЗҮЙ')
steps = [('Шаардлага тодорхойлох', 'сургалтын алба, ресепшний ажилтантай уулзалт', BLUE_F, BLUE_D),
         ('Мэдээлэл цуглуулах', 'вэб сайт, сургуулиас авсан хүснэгт', GREEN_F, GREEN_D),
         ('Мэдлэгийн мод байгуулах', 'мэдээллийг хүрээ, дэд сэдвээр ангилах', GREEN_F, GREEN_D),
         ('Систем хэрэгжүүлэх', 'хайх, сонгох, шалгах, дуугаар унших', BLUE_F, BLUE_D),
         ('Туршилт, үнэлгээ', 'ресепшнд асуусан бодит асуултаар', PINK_F, PINK_D)]
sw, sh, sgap = 6_000_000, 880_000, 330_000
sy = TOP
for k, (head, sub, fill, line) in enumerate(steps):
    y = sy + k * (sh + sgap)
    labelled(s_method, L, y, sw, sh, [head, sub], fill, line, 'Step ' + head, size=18)
    if k:
        block_arrow(s_method, L + sw // 2 - 130_000, y - sgap + 50_000, 260_000, sgap - 100_000, 'down', GREY,
                    f'Down arrow {k}')
y4 = sy + 3 * (sh + sgap) + sh // 2
y5 = sy + 4 * (sh + sgap) + sh // 2
loop_x = L + sw + 420_000
loop_arrow(s_method, [(L + sw, y5), (loop_x, y5), (loop_x, y4), (L + sw + 40_000, y4)], PINK_D, 'Loop back to step 4')
text(s_method, loop_x + 120_000, y4 + 120_000, 1_900_000, 900_000,
     ['хангалтгүй бол засаж,', 'шинэ асуултаар', 'дахин үнэлнэ'], 12, PINK_D, space=0)
cx = L + sw + 2_500_000
cw2 = R - cx
blocks = [('ХАНДЛАГА', ['Систем хөгжүүлэлт ба бодит асуултаар хийх туршилт']),
          ('ХЭРЭГСЭЛ', ['Python, SQLite (огноотой мэдээллийн хувилбар)', 'BM25 ба multilingual-e5-small (хайлт)',
                        'Gemini 3.5 Transcribe (яриа таних), edge-tts (дуу)', 'HTML, JavaScript (ресепшний дэлгэц, гар утас)']),
          ('ҮНЭЛГЭЭ', ['Зөв хариулсан хувь (%)', 'Хариулт олдоогүй үед алба, өрөөг зөв заасан хувь (%)',
                       'Зөв эх сурвалж эхний 3 үр дүнд орсон хувь (%)', 'Хариу гарах хугацаа (сек)'])]
by = sy
for head, items in blocks:
    text(s_method, cx, by, cw2, 400_000, head, 16, SKY, True)
    text(s_method, cx, by + 430_000, cw2, 380_000 * len(items), ['• ' + item for item in items], 15)
    by += 430_000 + 380_000 * len(items) + 300_000
notes(s_method, 'Ажлыг таван алхмаар хийж байна. Эхлээд сургалтын алба, ресепшний ажилтантай уулзаж шаардлагыг тодорхойлсон. '
      'Дараа нь вэб сайт болон сургуулиас авсан хүснэгтээс мэдээлэл цуглуулж, мэдлэгийн модоор хүрээ, дэд сэдэвт ангилсан. '
      'Үүн дээр систем хийсэн: хайх, тохирох хариултыг сонгох, шалгах, дуугаар унших. Сүүлд ресепшнд асуусан бодит асуултаар '
      'үнэлнэ; хангалтгүй бол засаад, шинэ асуултаар дахин үнэлнэ — засварт ашигласан асуултаар дүнгээ хэлэхгүй. '
      'Хэрэгсэл, үнэлгээний хэмжүүр баруун талд. (70 сек)')

# ------------------------------------------------------------------------ slide 6: knowledge tree without column captions
for item in list(s_tree.shapes):
    label = item.text_frame.text.strip() if item.has_text_frame else ''
    if label in ('Дэд сэдэв (жишээ)', 'Нэг тэнхимийн мэдээлэл', 'вэб сайтаас авсан мэдээлэл',
                 'сургуулийн зүгээс өгсөн мэдээлэл') or item.name.startswith('Legend'):
        item._element.getparent().remove(item._element)
    elif item.name.startswith('Tree') and item.shape_type == 1:
        item.fill.solid()
        item.fill.fore_color.rgb = BLUE_F
        item.line.color.rgb = BLUE_D

# ------------------------------------------------------------------------ slide 7: expected results (table + chart)
clear_body(s_results)
set_title(s_results, 'ХҮЛЭЭГДЭЖ БУЙ ҮР ДҮН')
rows = [['Зорилт', 'Үзүүлэлт', 'Шалгуур', 'Одоо'],
        ['1', 'Системд оруулах сургуулийн мэдээлэл (төрлөөр)', '10 / 10', '8 / 10'],
        ['1', 'Мэдлэгийн модны дэд сэдэвт мэдээлэл орсон', '27 / 27', '27 / 27'],
        ['2', 'Мэдээлэлд байгаа асуултад зөв хариулсан хувь', '≥ 80%', '2027 онд*'],
        ['2', 'Мэдээлэлд ороогүй асуултад алба, өрөө заасан хувь', '≥ 90%', '2027 онд*'],
        ['2', 'Зөв эх сурвалж эхний 3 үр дүнд орсон хувь', '≥ 80%', '2027 онд*'],
        ['3', 'Дуугаар асуусан асуултын зөв хувь', '≥ 70%', '2027 онд*'],
        ['3', 'Сонсоод нэр, тоо, оныг зөв ойлгосон хувь', '≥ 90%', '2027 онд*'],
        ['4', 'Бичгээр асуухад хариу гарах хугацаа', '≤ 2 сек', '0.72 сек**']]
tw = 9_300_000
table(s_results, L, TOP, tw, rows, [850_000, 5_050_000, 1_250_000, 2_150_000], size=13, row_h=430_000,
      center_cols=(0, 2))
gy = TOP + 9 * 430_000 + 250_000
half = (tw - 250_000) // 2
for k, (head, body) in enumerate((('БҮТЭЭГДЭХҮҮН', 'Ресепшний дэлгэц ба гар утаснаас нээгддэг, Монголоор бичгээр, '
                                                  'дуугаар асуудаг вэб туслах ба диплом'),
                                  ('АЧ ХОЛБОГДОЛ', 'Ирсэн хүн өрөө, багш, албыг нэг газраас олж, ажилтан ижил мэдээллийг '
                                                  'давтан тайлбарлах нь багасна'))):
    x = L + k * (half + 250_000)
    card(s_results, x, gy, half, 1_450_000, RGBColor(0xF3, 0xF6, 0xFB), CARD_D, 'Card ' + head, radius=0.06)
    text(s_results, x + 180_000, gy + 120_000, half - 360_000, 350_000, head, 14, SKY, True)
    text(s_results, x + 180_000, gy + 500_000, half - 360_000, 900_000, body, 14)
# «Одоо ба зорилт» as the department guide draws it (slide 5 of the guide): only MEASURED indicators, each with its
# target. No guessed work-progress percentages (user 11/29: «систем 44% гэвэл хүмүүс итгэх үү»). Bars are shapes:
# Canva drew a native chart's labels over the bars.
chart_x = L + tw + 400_000
chart_w = R - chart_x
text(s_results, chart_x, TOP, chart_w, 400_000, 'ОДОО БА ЗОРИЛТ (ХЭМЖСЭН)', 14, SKY, True)
measured = [('Системд орсон сургуулийн мэдээлэл', 8, 10, '8 төрөл', '10'),
            ('Мэдлэгийн модны дэд сэдэв, мэдээлэлтэй', 27, 27, '27', '27'),
            ('Хариу гарах хугацаа (бага нь сайн)', 0.72, 2.0, '0.72 сек', '≤ 2 сек')]
group_h = (gy + 1_450_000 - TOP - 650_000) // len(measured)
bar_h = 260_000
track_w = chart_w - 1_150_000
for k, (label, now, goal, now_text, goal_text) in enumerate(measured):
    y = TOP + 550_000 + k * group_h
    text(s_results, chart_x, y, chart_w, 330_000, label, 13, BLACK, True)
    scale = max(now, goal)
    for j, (name, value, value_text, fill) in enumerate((('Одоо', now, now_text, NAVY), ('Зорилт', goal, goal_text, SKY))):
        by_ = y + 380_000 + j * (bar_h + 90_000)
        text(s_results, chart_x, by_, 700_000, bar_h, name, 12, GREY, anchor=MSO_ANCHOR.MIDDLE)
        card(s_results, chart_x + 720_000, by_, int((track_w - 720_000) * value / scale), bar_h, fill, None,
             f'Bar {label} {name}', shape=MSO_SHAPE.RECTANGLE)
        text(s_results, chart_x + track_w + 100_000, by_, 1_050_000, bar_h, value_text, 13, NAVY, True,
             anchor=MSO_ANCHOR.MIDDLE)
text(s_results, L, gy + 1_600_000, R - L, 600_000,
     ['* Хариултын зөв хувийг 2027 онд ресепшнд асуусан, системийг засахад ашиглаагүй бодит асуултаар хэмжинэ.   '
      '** Үндсэн систем, бичгээр асуусан 30 асуултын медиан (2026.11.29).'], 11, GREY)
notes(s_results, 'Зорилт бүрийг тоогоор хэмжинэ. Одоо хэмжиж болох гурван зүйлийг баруун талд зорилттой нь харьцуулав: системд оруулах '
      'сургуулийн мэдээллийн арван төрлөөс найм нь орсон — карьерын төв, дотуур байрны мэдээлэл үлдсэн; мэдлэгийн модны 27 дэд сэдэв '
      'бүгдэд мэдээлэл орсон; бичгээр асуухад хариу 0.72 секундэд гарч байна, зорилт 2 секунд. Хариултын зөв хувийг ресепшнд асуусан '
      'бодит асуултаар 2027 онд хэмжинэ: мэдээлэлд байгаа асуултын 80-аас доошгүй хувьд зөв хариулах, байхгүй асуултын 90-ээс '
      'доошгүй хувьд алба, өрөөг заах. (60 сек)')

# ------------------------------------------------------------------------ slide 8: plan — status colours, no percentages
for item in list(s_plan.shapes):
    if not item.has_text_frame:
        continue
    words = item.text_frame.text.strip()
    if words.startswith('Гүйцэтгэлийн үндэслэл') or words == 'Гүйцэтгэл' or (
            words.endswith('%') and 4_900_000 < item.left < 6_300_000):
        item._element.getparent().remove(item._element)
    elif item.left < 2_100_000 and words:
        item.width = Emu(4_150_000)
# The voice-check row goes (user 11/29: «олон хүний шалгалт гэдгийг арилга, ямар ч хэрэггүй»): remove its label and bar,
# move every row below it up by one row height, and redo the alternating row bands below it.
voice = next(item for item in s_plan.shapes if item.has_text_frame and item.text_frame.text.strip().startswith('Дуу:'))
row_top, row_h = voice.top, 470_000
for item in list(s_plan.shapes):
    if item._element is voice._element or item.name.startswith('Bar Дуу:'):
        item._element.getparent().remove(item._element)
# Row bands stay where they are (the stripes keep alternating); only the last band, now below the last row, goes.
bands = sorted((item for item in s_plan.shapes if item.name == 'Row band'), key=lambda item: item.top)
for item in list(s_plan.shapes):
    if item.name != 'Row band' and row_top + 100_000 < item.top < 9_300_000 and not item.name.startswith('Month'):
        item.top = Emu(item.top - row_h)
bands[-1]._element.getparent().remove(bands[-1]._element)
notes(s_plan, 'Төлөвлөгөөг 5-р сар хүртэл сар бүрээр харуулав. Ногоон нь хийгдсэн ажил, цэнхэр нь төлөвлөсөн, Word тайланг тусдаа '
      'мөрөөр, үзлэг, хамгаалалтыг улбар шар ромбоор. 12-р сард хайлт, хариулт сонгох аргыг харьцуулна; 2-р сард ресепшнээс '
      'бодит асуулт цуглуулж, түүний дараа эцсийн үнэлгээ; 3-р сард 40 хүртэл хуудастай бүтэн ноорог. Үзлэг, хамгаалалтын '
      'огноог тэнхим тогтооно. (50 сек)')

# ------------------------------------------------------------------------ order and numbers
for slide in (s_goal, s_objectives):
    sld_ids = prs.slides._sldIdLst
    for sld_id in list(sld_ids):
        if prs.part.related_part(sld_id.rId) is slide.part:
            sld_ids.remove(sld_id)
            prs.part.drop_rel(sld_id.rId)
for k, slide in enumerate(prs.slides, 1):
    set_number(slide, k)
prs.save(OUT)
print('saved', OUT, len(prs.slides), 'slides')
