"""Examination No.1 deck v117 -> v118 (2026-11-30). Only the data-progress figures on slides 7 and 8 change.

    python tools/nmct_slides/update_exam1_v118.py runtime/pylibs <v117.pptx> <v118.pptx>

The user (11/30) brought the career office's documents (programme briefs, posters, the table of 56 Japanese
companies); they are now stored answers in the system, so 9 of the 10 planned kinds of school information are in
(only the dormitory is left): «10 төрлийн 8, 80%» becomes «10 төрлийн 9, 90%» in the bar, the table, the plan column,
the footnote and the speaker notes. Text is replaced run by run, so the formatting stays; nothing else is redrawn.
"""
import sys

sys.path.insert(0, sys.argv[1])
sys.stdout.reconfigure(encoding='utf-8')
from pptx import Presentation                                    # noqa: E402
from pptx.util import Emu                                        # noqa: E402

BASE, OUT = sys.argv[2:4]
prs = Presentation(BASE)
slides = list(prs.slides)
results, plan = slides[6], slides[7]
changed = []


def runs(slide):
    for shape in slide.shapes:
        if shape.has_text_frame:
            for paragraph in shape.text_frame.paragraphs:
                yield from ((shape, run) for run in paragraph.runs)
        if shape.has_table:
            for row in shape.table.rows:
                for cell in row.cells:
                    for paragraph in cell.text_frame.paragraphs:
                        yield from ((shape, run) for run in paragraph.runs)


def swap(slide, old, new, *, whole=False):
    hits = 0
    for shape, run in runs(slide):
        if (run.text.strip() == old) if whole else (old in run.text):
            run.text = run.text.replace(old, new)
            hits += 1
    assert hits == 1, (old, hits)
    changed.append(f'{old} -> {new}')


# slide 7: the bar, its label and per cent, the indicator table
swap(results, '10 төрлийн 8', '10 төрлийн 9')
swap(results, '80%', '90%', whole=True)
swap(results, '8 / 10', '9 / 10', whole=True)
bar = next(shape for shape in results.shapes if shape.name == 'Bar Мэдээлэл цуглуулах')
bar.width = Emu(round(bar.width / 80 * 90))
results.notes_slide.notes_text_frame.text = results.notes_slide.notes_text_frame.text.replace(
    'арван төрлөөс найм нь орсон — карьерын төв, дотуур байрны мэдээлэл үлдсэн',
    'арван төрлөөс ес нь орсон — карьерын албаны Японд дэвшин суралцах, дадлагын мэдээлэл нэмэгдэж, дотуур байрны '
    'мэдээлэл үлдсэн').replace('мэдээлэл 80 хувь', 'мэдээлэл 90 хувь')

# slide 8: the progress column and the footnote
swap(plan, '80%', '90%', whole=True)
swap(plan, '10 төрлийн 8 (карьерын төв, дотуур байр үлдсэн)', '10 төрлийн 9 (дотуур байр үлдсэн)')
plan.notes_slide.notes_text_frame.text = plan.notes_slide.notes_text_frame.text.replace(
    'мэдээлэл 80 хувь — арван төрлөөс найм', 'мэдээлэл 90 хувь — арван төрлөөс ес')

prs.save(OUT)
print('\n'.join(changed))
print('saved', OUT)
