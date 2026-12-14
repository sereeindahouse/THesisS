"""The 12/15 seminar deck (last seminar of the first semester): this week's work, the question sets used (who prepared
them; no real users' questions yet), the retrieval and answer-selection comparisons, the training office's 30 questions
(counted per question), weak points, the system in real use (website, storing questions, help, rating after use),
what was added to the ТСА text, the winter plan. Second version 12/14 after the user's review.

Drawn on the department's slide file with the v126 helpers (one font, sizes 15 / 14 / 11, named tables and figures).
Every number comes from numbers.json, which is written from the measurement files of 2026-12-13
(runtime/eval/...; development results, graded by agents, not by people).

    python tools/nmct_slides/build_seminar_20261215.py runtime/pylibs <template.pptx> - - <out.pptx> <numbers.json>
"""
import json
import pathlib
import sys

sys.path.insert(0, sys.argv[1])
SOURCE = pathlib.Path(__file__).with_name('build_exam1_v126.py').read_text(encoding='utf-8')
exec(compile(SOURCE.split('# ---- 1. cover')[0], 'build_exam1_v126.py', 'exec'))   # helpers, template, content_slide

N = json.loads(pathlib.Path(sys.argv[6]).read_text(encoding='utf-8'))
CLASS = {'зөв': ('C8E6C9', '2E7D32'), 'бүрэн бус': ('FFF9C4', 'F9A825'),
         'хэт болгоомжилсон': ('FFE0B2', 'EF6C00'), 'буруу': ('FFCDD2', 'C62828')}
GRAY, GRAY_D = 'EEEEEE', '616161'
NOTES.update(N['notes'])


def pct(part, whole):
    return f'{round(100 * part / whole)}%' if whole else '—'


def lead_and_caption(slide, lead, label):
    """Lead text, then the table caption right under it; returns the y where the table starts."""
    lead_h = height_of([lead], BODY, WIDTH)
    text(slide, LEFT, 1.0, WIDTH, lead_h, lead)
    y = 1.0 + lead_h + 0.08
    cap_h = height_of([label], SMALL, WIDTH)
    caption(slide, LEFT, y, WIDTH, label, align=PP_ALIGN.LEFT)
    return y + cap_h + 0.06


# ---- 1. cover: department layout (12/07): logo top-left, school in one line, department, topic, names -------------
named = {shape.name: shape for shape in cover.shapes}
pictures = [shape for shape in cover.shapes if shape.name.startswith('Google Shape')]
logo = pictures[1]
logo.left, logo.top, logo.width, logo.height = emu(0.55), emu(0.42), emu(0.76), emu(0.84)
for name in ('college-1', 'college-2', 'cover-title', 'cover-dates', 'cover-name', 'cover-year', 'cover-department'):
    element = named[name]._element
    element.getparent().remove(element)
text(cover, 1.42, 0.45, 8.1, 0.45, 'ШИНЭ МОНГОЛ ТЕХНОЛОГИЙН КОЛЛЕЖ', size=24, color=TITLE_BLUE, bold=True,
     align=CENTER, anchor=MIDDLE)
text(cover, 1.42, 0.92, 8.1, 0.3, 'КОМПЬЮТЕРИЙН УХААНЫ ТЭНХИМ', size=BODY, color=TEXT, bold=True, align=CENTER,
     anchor=MIDDLE)
text(cover, 1.0, 2.25, 8.0, 0.8, 'ШМТК-ийн ухаалаг туслах', size=30, color=TEXT, bold=True, align=CENTER,
     anchor=MIDDLE)
for row, (label, value) in enumerate((('Удирдагч багш:', 'Т.Хандсүрэн, Бакалавр'),
                                      ('Гүйцэтгэгч оюутан:', 'Б.Сэргэлэн'))):
    text(cover, 5.55, 4.55 + row * 0.3, 1.65, 0.28, label, size=SMALL + 1, bold=True, anchor=MIDDLE)
    text(cover, 7.2, 4.55 + row * 0.3, 2.3, 0.28, value, size=SMALL + 1, anchor=MIDDLE)
cover.notes_slide.notes_text_frame.text = NOTES['cover']

# ---- 2. rationale, goal, objectives (approved wording of the Canva exam deck, word for word) ----------------------
s = content_slide('СУДАЛГААНЫ ҮНДЭСЛЭЛ БА ЗОРИЛГО')
RATIONALE = ('Сургуулийн мэдээлэл олон газарт тархсан байдаг тул оюутан, элсэгч, эцэг эх хэрэгтэй мэдээллээ нэг дороос '
             'олж чаддаггүй, ресепшн болон ажилтнаас асууж авдаг.')
PROBLEM = 'Ресепшн болон сургуулийн ажилтнууд ижил мэдээллийг асуусан хүн болгонд давтан тайлбарладаг.'
GOAL = ('Сургуулийн албан мэдээллийг Монгол хэлээр бичиж эсвэл ярьж асуухад сургуулийн баримтаас хариулт өгч, дуугаар '
        'уншдаг систем хөгжүүлэх.')
OBJECTIVES = ['Сургуулийн албан мэдээллийг цуглуулж, хайж болох сан бүрдүүлэх',
              'Асуултад тохирох баримтыг олж, эх сурвалжтай хариулт гаргах',
              'Монгол яриаг текст болгож, хариултыг дуугаар унших',
              'Бүгдийг нэг систем болгож хөгжүүлэх']
column = 4.05
y = 1.02
for label, body in (('Үндэслэл', RATIONALE), ('Асуудал', PROBLEM), ('Зорилго', GOAL)):
    heading(s, LEFT, y, column, label)
    block = height_of([body], BODY, column)
    text(s, LEFT, y + 0.3, column, block, body)
    y += 0.3 + block + 0.14
x2 = LEFT + column + 0.45
heading(s, x2, 1.02, RIGHT - x2, 'Зорилт')
y = 1.4
for number, item in enumerate(OBJECTIVES, 1):
    block = height_of([item], BODY, RIGHT - x2 - 0.36)
    text(s, x2, y, 0.3, 0.25, f'{number}.', color=TEAL, bold=True)
    text(s, x2 + 0.36, y, RIGHT - x2 - 0.36, block, item)
    y += block + 0.2

# ---- 3. this week's work (checklist) -------------------------------------------------------------------------------
s = content_slide('ЭНЭ 7 ХОНОГТ ХИЙСЭН АЖИЛ')
text(s, LEFT, 1.0, WIDTH, 0.3, N['week_lead'])
caption(s, LEFT, 1.4, WIDTH, 'Хүснэгт 1. Төлөвлөсөн ажил ба гүйцэтгэл', align=PP_ALIGN.LEFT)
rows = [['', 'Төлөвлөсөн ажил', 'Үр дүн']] + [[mark, work, result] for mark, work, result in N['week_rows']]
fills = [None] + [[GREEN if mark == '✓' else YELLOW, None, None] for mark, _, _ in N['week_rows']]
table(s, LEFT, 1.65, [0.42, 3.35, WIDTH - 3.77], rows, aligns=[CENTER, PP_ALIGN.LEFT, PP_ALIGN.LEFT], min_row=0.3,
      fills=fills)

# ---- 4. the question sets: who prepared them; no real users' questions yet (user 12/14) ----------------------------
s = content_slide('ШАЛГАХАД АШИГЛАСАН АСУУЛТ')
top = lead_and_caption(s, N['sets_lead'], N['sets_caption'])
last = len(N['sets_rows'])
bottom = top + table(s, LEFT, top, [2.3, 2.2, 0.7, WIDTH - 5.2],
                      [['Асуултын багц', 'Хэн, хэзээ бэлдсэн', 'Тоо', 'Онцлог']] + N['sets_rows'],
                      aligns=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, CENTER, PP_ALIGN.LEFT], min_row=0.3,
                      fills=[None] + [[None] * 4 for _ in range(last - 1)] + [[BAND] * 4])
text(s, LEFT, bottom + 0.14, WIDTH, 0.7, N['sets_note'])

# ---- 5. retrieval comparison (W07) ---------------------------------------------------------------------------------
s = content_slide('ХАЙЛТЫН АРГУУДЫН ХАРЬЦУУЛАЛТ')
top = lead_and_caption(s, N['w07_lead'], N['w07_caption'])
bottom = top + table(s, LEFT, top, [2.75, 0.9, 0.9, 0.9, (WIDTH - 5.45) / 2, (WIDTH - 5.45) / 2],
                      [N['w07_header']] + N['w07_rows'], aligns=[PP_ALIGN.LEFT] + [CENTER] * 5, min_row=0.29,
                      fills=[None] + [[None] * 6 for _ in N['w07_rows'][:-1]] + [[BAND] * 6])
text(s, LEFT, bottom + 0.14, WIDTH, 0.9, N['w07_note'])

# ---- 6. answer selection: rule vs LLM (W08) -------------------------------------------------------------------------
s = content_slide('ХАРИУЛТ СОНГОХ ХОЁР АРГА: ДҮРЭМ БА LLM')
top = lead_and_caption(s, N['w08_lead'], N['w08_caption'])
w08 = N['w08_rows']
bottom = top + table(s, LEFT, top, N['w08_widths'], w08, aligns=[PP_ALIGN.LEFT] + [CENTER] * (len(w08[0]) - 1),
                      min_row=0.29)
text(s, LEFT, bottom + 0.12, WIDTH, 1.0, N['w08_note'])

# ---- 7. the training office's 30 questions, counted per question ---------------------------------------------------
s = content_slide(N['office_title'])
top = lead_and_caption(s, N['office_lead'], N['office_caption'])
orow = N['office_rows']
fills = [[None] * 6] + [[None, None] + [CLASS[k][0] for k in ('зөв', 'бүрэн бус', 'хэт болгоомжилсон', 'буруу')]
                        for _ in orow]
bottom = top + table(s, LEFT, top, [2.75, 0.75, 1.3, 1.3, 1.4, WIDTH - 7.5],
                      [['Асуултын хэлбэр', 'Асуулт', 'Зөв', 'Бүрэн бус', 'Хэт болгоомжилсон', 'Буруу']] + orow,
                      aligns=[PP_ALIGN.LEFT] + [CENTER] * 5, min_row=0.28, fills=fills)
text(s, LEFT, bottom + 0.1, WIDTH, 1.1, N['office_note'])

# ---- 8. weak points: code and system problems for the winter ---------------------------------------------------------
s = content_slide('СУЛ ТАЛ: КОД БА СИСТЕМИЙН АСУУДАЛ')
caption(s, LEFT, 1.0, WIDTH, N['weak_caption'], align=PP_ALIGN.LEFT)
table(s, LEFT, 1.25, [2.45, 3.7, WIDTH - 6.15], [['Сул тал', 'Нотолгоо (хөгжүүлэлтийн шалгалт)', 'Өвөл хийх']]
      + N['weak_rows'], aligns=[PP_ALIGN.LEFT] * 3, min_row=0.27)

# ---- 9. the system in real use: website, storing questions, help when stuck, rating after use (user 12/14) ----------
s = content_slide(N['use_title'])
top = lead_and_caption(s, N['use_lead'], N['use_caption'])
bottom = top + table(s, LEFT, top, [1.55, 3.05, 2.65, WIDTH - 7.25],
                      [['Хэсэг', 'Одоо байгаа', 'Дутуу', 'Хэзээ']] + N['use_rows'],
                      aligns=[PP_ALIGN.LEFT] * 4, min_row=0.3)
text(s, LEFT, bottom + 0.1, WIDTH, 0.5, N['use_note'])

# ---- 10. what was added to the ТСА text --------------------------------------------------------------------------------
s = content_slide('ТСА-ИЙН БИЧВЭРТ НЭМСЭН ЗҮЙЛ')
caption(s, LEFT, 1.0, 3.3, N['thesis_caption'], align=PP_ALIGN.LEFT)
table(s, LEFT, 1.25, [1.55, 0.85, 0.85], [['', '12/07', '12/10']] + N['thesis_rows'],
      aligns=[PP_ALIGN.LEFT, CENTER, CENTER], min_row=0.28)
x2 = LEFT + 3.6
heading(s, x2, 1.0, RIGHT - x2, 'Нэмсэн, зассан хэсэг')
y = 1.36
for number, item in enumerate(N['thesis_items'], 1):
    block = height_of([item], BODY, RIGHT - x2 - 0.36)
    text(s, x2, y, 0.3, 0.25, f'{number}.', color=TEAL, bold=True)
    text(s, x2 + 0.36, y, RIGHT - x2 - 0.36, block, item)
    y += block + 0.1
text(s, LEFT, 4.95, WIDTH, 0.3, N['thesis_note'], size=SMALL, color=MUTED)

# ---- 11. winter plan -----------------------------------------------------------------------------------------------------
s = content_slide('ӨВЛИЙН АЖЛЫН ТӨЛӨВЛӨГӨӨ')
caption(s, LEFT, 1.0, WIDTH, N['plan_caption'], align=PP_ALIGN.LEFT)
table(s, LEFT, 1.25, [1.75, 5.0, WIDTH - 6.75], [['Хугацаа', 'Ажил', 'Гарах үр дүн']] + N['plan_rows'],
      aligns=[PP_ALIGN.LEFT] * 3, min_row=0.27)

# ---- 12. conclusion ----------------------------------------------------------------------------------------------------
s = content_slide('ДҮГНЭЛТ')
half = (WIDTH - 0.5) / 2
for index, (label, items) in enumerate((('Хийсэн ажил', N['done']), ('Дараагийн ажил', N['next']))):
    x = LEFT + index * (half + 0.5)
    heading(s, x, 1.02, half, label)
    y = 1.4
    for number, item in enumerate(items, 1):
        block = height_of([item], BODY, half - 0.36)
        text(s, x, y, 0.3, 0.25, f'{number}.', color=TEAL, bold=True)
        text(s, x + 0.36, y, half - 0.36, block, item)
        y += block + 0.14

# ---- 13. thank you ---------------------------------------------------------------------------------------------------------
s = blank_slide(cover)
list(graft(s, cover, [node for node in cover.shapes._spTree if node.tag == qn('p:sp')][:2]))
text(s, 1.0, 2.2, 8.0, 0.8, 'БАЯРЛАЛАА', size=36, color=TITLE_BLUE, bold=True, align=CENTER, anchor=MIDDLE)
text(s, 1.0, 3.25, 8.0, 0.35, '«Өөрийн гараар улсаа бүтээнэ»', size=BODY, color=TITLE_BLUE, italic=True, align=CENTER,
     anchor=MIDDLE)
s.notes_slide.notes_text_frame.text = NOTES['thanks']

# ---- keep the cover and the new slides -----------------------------------------------------------------------------------
id_list = deck.slides._sldIdLst
for slide_id in list(id_list)[1:15]:
    deck.part.drop_rel(slide_id.rId)
    id_list.remove(slide_id)
deck.save(OUT)
print('saved', OUT, len(deck.slides), 'slides')
