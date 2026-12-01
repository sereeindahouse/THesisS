"""Three cover-slide options (2026-12-01) from the teacher's hand sketch.

The user photographed the teacher's sketch of the exam cover slide (МИНИЙ-ДИПЛОМ/school's given dataset/Page slide.jpg):
logo + «ШМТК» with a rule at the top left, the topic in the middle, «Үзлэг (…) / Дэд сэдэв» under it, the date
underlined at the bottom left and two lines (names) at the bottom right, all inside a frame. The department guide
(ТСА үзлэгийн слайд бэлдэх заавар, slide 1) lists: school, department, academic year unchanged; the topic in capitals;
student; supervisor with degree; date. Names and the department line are copied from the exam deck v121.
No subtitle: the user removed the agent-made subtitle on 11/16, so the «Дэд сэдэв» slot carries «ҮЗЛЭГ №1».

Everything is drawn as editable PowerPoint shapes (the user edits slides in Canva/PowerPoint).

    python tools/nmct_slides/build_cover_options_v124.py runtime/pylibs <out.pptx>
"""
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from pptx import Presentation                       # noqa: E402
from pptx.dml.color import RGBColor                 # noqa: E402
from pptx.enum.shapes import MSO_SHAPE              # noqa: E402
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN     # noqa: E402
from pptx.util import Emu, Inches, Pt               # noqa: E402

OUT = sys.argv[2]
ASSETS = Path(__file__).resolve().parent / 'assets'
LOGO, BUILDING = ASSETS / 'logo_wide.png', ASSETS / 'building_bg.jpg'

NAVY, RULE, BLACK, GREY = '0E3199', '05A0EA', '000000', '4A4A4A'
SOFT, WHITE = 'EEF3FB', 'FFFFFF'
FONT = 'Times New Roman'

SCHOOL = 'ШИНЭ МОНГОЛ ТЕХНОЛОГИЙН КОЛЛЕЖ'
DEPT = 'КОМПЬЮТЕРЫН УХААНЫ ТЭНХИМ   /2026–2027 оны хичээлийн жил/'
TOPIC = 'ШМТК-ИЙН УХААЛАГ ТУСЛАХ'
EXAM = 'ТӨГСӨЛТИЙН АЖЛЫН ҮЗЛЭГ №1'
DATE = '2026.12.__'
NAMES = ['Гүйцэтгэсэн: Б.Сэргэлэн (s22c064b)', 'Удирдагч: Бакалавр Т.Хандсүрэн']

W, H = 20.0, 11.25      # inches, 1920x1080 like the seminar decks


def rgb(hex_):
    return RGBColor.from_string(hex_)


def text(slide, x, y, w, h, lines, size, color=BLACK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, name=None, spacing=1.0):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        box.name = name
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for side in ('margin_left', 'margin_right', 'margin_top', 'margin_bottom'):
        setattr(tf, side, 0)
    for i, line in enumerate([lines] if isinstance(lines, str) else lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        r = p.add_run()
        r.text = line
        r.font.name, r.font.size, r.font.bold = FONT, Pt(size), bold
        r.font.color.rgb = rgb(color)
    return box


def rect(slide, x, y, w, h, fill=None, line=None, width=1.0, name=None, shape=MSO_SHAPE.RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        s.name = name
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(width)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    return s


def hline(slide, x, y, w, color, weight, name=None):
    """A thin filled rectangle: Canva draws it the same as PowerPoint (no rotated connector)."""
    return rect(slide, x, y, w, weight / 72.0, fill=color, name=name)


def logo(slide, x, y, h):
    return slide.shapes.add_picture(str(LOGO), Inches(x), Inches(y), height=Inches(h))


def option_a(prs):
    """1 · Хүрээтэй сонгодог — closest to the sketch: frame, logo + school top left, centred topic."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    rect(s, 0.35, 0.35, W - 0.7, H - 0.7, line=NAVY, width=2.25, name='frame')
    logo(s, 0.85, 0.75, 1.05)
    text(s, 3.85, 0.78, 15.0, 0.6, SCHOOL, 30, NAVY, bold=True, name='school')
    text(s, 3.85, 1.42, 15.0, 0.45, DEPT, 20, GREY, name='dept')
    hline(s, 0.85, 2.15, W - 1.7, RULE, 2.5, name='headerRule')
    text(s, 1.2, 3.55, W - 2.4, 1.3, TOPIC, 60, NAVY, bold=True, align=PP_ALIGN.CENTER,
         anchor=MSO_ANCHOR.MIDDLE, name='topic')
    hline(s, W / 2 - 1.5, 5.05, 3.0, RULE, 4, name='topicRule')
    text(s, 1.2, 5.4, W - 2.4, 0.6, EXAM, 30, BLACK, align=PP_ALIGN.CENTER, name='exam')
    text(s, 0.85, 9.15, 4.0, 0.5, DATE, 24, BLACK, name='date')
    hline(s, 0.85, 9.72, 2.6, BLACK, 1.5, name='dateRule')
    text(s, 10.6, 8.95, 8.55, 1.1, NAMES, 22, BLACK, align=PP_ALIGN.RIGHT, name='names', spacing=1.15)


def option_b(prs):
    """2 · Хөх тууз — navy header band, open white middle, soft footer band with date and names."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    rect(s, 0, 0, W, 2.3, fill=NAVY, name='headerBand')
    rect(s, 0.7, 0.45, 3.2, 1.4, fill=WHITE, name='logoCard', shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    logo(s, 0.9, 0.62, 1.05)
    text(s, 4.4, 0.62, 15.0, 0.6, SCHOOL, 30, WHITE, bold=True, name='school')
    text(s, 4.4, 1.3, 15.0, 0.45, DEPT, 20, 'DCE6FA', name='dept')
    hline(s, 0, 2.3, W, RULE, 6, name='bandRule')
    text(s, 1.2, 3.45, W - 2.4, 0.55, EXAM, 28, RULE, bold=True, align=PP_ALIGN.CENTER, name='exam')
    text(s, 1.2, 4.2, W - 2.4, 1.5, TOPIC, 64, NAVY, bold=True, align=PP_ALIGN.CENTER,
         anchor=MSO_ANCHOR.MIDDLE, name='topic')
    rect(s, 0, 8.55, W, H - 8.55, fill=SOFT, name='footerBand')
    hline(s, 0, 8.55, W, NAVY, 2, name='footerRule')
    text(s, 1.0, 9.35, 4.0, 0.5, DATE, 24, NAVY, bold=True, name='date')
    hline(s, 1.0, 9.92, 2.4, NAVY, 1.5, name='dateRule')
    text(s, 10.3, 9.15, 8.7, 1.1, NAMES, 22, BLACK, align=PP_ALIGN.RIGHT, name='names', spacing=1.15)


def option_c(prs):
    """3 · Барилгын зураг — building photo on the left third, all text on the white right side."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    pic = s.shapes.add_picture(str(BUILDING), 0, 0, height=Inches(H))
    # crop the 16:9 photo to a 7-inch-wide strip around its centre
    full_w = pic.width
    keep = Inches(7.0) / full_w
    pic.crop_left = pic.crop_right = (1 - keep) / 2
    pic.width = Inches(7.0)
    pic.name = 'building'
    rect(s, 7.0, 0, 0.18, H, fill=NAVY, name='photoEdge')
    rect(s, 0.55, 0.55, 3.2, 1.4, fill=WHITE, name='logoCard', shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    logo(s, 0.75, 0.72, 1.05)
    x = 8.0
    tw = W - x - 0.8
    text(s, x, 0.85, tw, 0.6, SCHOOL, 28, NAVY, bold=True, name='school')
    text(s, x, 1.45, tw, 0.45, DEPT, 18, GREY, name='dept')
    hline(s, x, 2.15, tw, RULE, 2.5, name='headerRule')
    text(s, x, 3.6, tw, 2.3, TOPIC, 56, NAVY, bold=True, anchor=MSO_ANCHOR.MIDDLE, name='topic')
    hline(s, x, 6.05, 3.0, RULE, 4, name='topicRule')
    text(s, x, 6.35, tw, 0.6, EXAM, 28, BLACK, name='exam')
    text(s, x, 8.75, tw, 1.1, NAMES, 22, BLACK, name='names', spacing=1.15)
    text(s, x, 10.05, 4.0, 0.5, DATE, 22, GREY, name='date')


def main():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(18288000), Emu(10287000)
    for build in (option_a, option_b, option_c):
        build(prs)
    prs.save(OUT)
    print(OUT)


if __name__ == '__main__':
    main()
