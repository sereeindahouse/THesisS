"""Three slides to add to the user's Canva copy of the Exam 1 deck (v126), drawn with the v126 helpers and style.

The user edited v126 in Canva, so the deck is not rebuilt: these slides are imported as their own Canva design and
inserted into the user's design. Slides: the knowledge tree's JSON file beside the tree, the speech recognition trial
(Whisper and Gemini), the progress of the thesis text.

    python tools/nmct_slides/build_exam1_v127_additions.py runtime/pylibs <template.pptx> - - <out.pptx>
"""
import pathlib
import sys

sys.path.insert(0, sys.argv[1])
SOURCE = pathlib.Path(__file__).with_name('build_exam1_v126.py').read_text(encoding='utf-8')
exec(compile(SOURCE.split('# ---- 1. cover')[0], 'build_exam1_v126.py', 'exec'))   # helpers, template, content_slide

NOTES.update({
    'АРГА ЗҮЙ: МЭДЛЭГИЙН МОД — JSON ФАЙЛ':
        'Мэдлэгийн мод нэг JSON файлд хадгалагдана. Зураг 5-ын зүүн талд модны хоёр салаа, баруун талд тэдгээрийн файл '
        'дахь бичлэг байна. Зангилаа бүр гурван талбартай: нэр, дээд зангилаа, дэлгэцэнд харагдах нэр. Нийт 37 зангилаа.',
    'ЯРИА ТАНИХ АРГЫГ СОНГОХ ТУРШИЛТ':
        'Яриа таних аргаа сонгохдоо гурван зүйлийг нэг хүний 12 бичлэгээр хэмжсэн. Нэмэлт сургаагүй Whisper small загвар '
        'хэлээгүй үг нэмж бичээд 217 хувийн алдаатай гарсан; Whisper-ийн анхны өгүүлэлд ч Монгол хэлний алдаа 100 хувиас '
        'их байдаг. Тиймээс Хүснэгт 5-д Монгол яриагаар нэмэлт сургасан Whisper small ба Gemini 3.5 Transcribe-ийг '
        'харьцуулсан. Он, тоог цифрээр бичсэнийг адил тооцоход үгийн алдаа Whisper-т 42, Gemini-д 27 хувь; Gemini 12 '
        'бичлэгийн 9-д бага алдсан. Гэхдээ бичлэг цөөн, нэг хүнийх тул ялгаа батлагдаагүй — олон хүний бичлэгээр '
        'нэгдүгээр сард давтана. Gemini-г серверт загвар ажиллуулах шаардлагагүй тул сонгосон.',
    'ДИПЛОМЫН БИЧВЭРИЙН ЯВЦ':
        'Хүснэгт 7-д дипломын бичвэрийн явцыг харуулав. Одоогийн ноорог 30 хуудас, таван бүлэгтэй. Арга зүйн бүлэг '
        'хамгийн их бичигдсэн, 12 хуудас. Онолын бүлэг уншсан өгүүллийн хэрээр өснө; үр дүнгийн бүлэгт системийн '
        'үнэлгээний дүн 2027 онд орно.',
})

# ---- A. the tree's JSON file beside the tree ---------------------------------------------------------------------------
s = content_slide('АРГА ЗҮЙ: МЭДЛЭГИЙН МОД — JSON ФАЙЛ')
text(s, LEFT, 1.0, WIDTH, 0.3, 'Мэдлэгийн мод нэг JSON файлд хадгалагдана: зангилаа бүр нэр (topic_id), дээд зангилаа '
     '(parent_id), дэлгэцэнд харагдах нэр (label_mn) гэсэн гурван талбартай.')
NODES = [('academics', 'nmct', 'Сургалт, тэнхимүүд', 0),
         ('academics.computer-science', 'academics', 'Компьютерын ухааны тэнхим', 1),
         ('contact', 'nmct', 'Холбоо барих, байршил', 0),
         ('contact.rooms', 'contact', 'Барилгын давхар, өрөө', 1)]
KEY, VALUE = {'color': NAVY}, {'bold': True, 'color': BLUE_D}
lines = [['{'], ['  "topics": [']]
for topic, parent, label, _ in NODES:
    lines += [['    { ', ('"topic_id"', KEY), ': "' + topic + '",'],
              ['      ', ('"parent_id"', KEY), ': "' + parent + '",'],
              ['      ', ('"label_mn"', KEY), ': ', ('"' + label + '"', VALUE), ' },']]
lines += [['    … (нийт 37 зангилаа)'], ['  ]'], ['}']]
LINE = line_height(SMALL)
CODE_X, CODE_Y, PAD = 4.15, 1.62, 0.08
CODE_H = len(lines) * LINE + 2 * PAD
box(s, CODE_X, CODE_Y, RIGHT - CODE_X, CODE_H, [{'runs': runs} for runs in lines], ZEBRA, GRID, align=PP_ALIGN.LEFT,
    anchor=TOP, margins=(0.12, PAD, 0.08, PAD), name='json')
text(s, CODE_X, CODE_Y - 0.21, RIGHT - CODE_X, 0.2, 'config/knowledge-topics.json', size=SMALL, color=MUTED,
     align=PP_ALIGN.RIGHT, name='file-name')
NODE_W, NODE_H, INDENT = 2.3, 0.36, 0.55
centres = []
for index, (_, _, label, level) in enumerate(NODES):
    centre = CODE_Y + PAD + (2 + index * 3 + 1.5) * LINE          # middle of the node's three lines
    centres.append(centre)
    x = LEFT + level * INDENT
    if level:
        parent_bottom = centres[index - 1] + NODE_H / 2
        seg(s, LEFT + 0.22, parent_bottom, LEFT + 0.22, centre, color=MUTED)
        seg(s, LEFT + 0.22, centre, x, centre, color=MUTED)
    box(s, x, centre - NODE_H / 2, NODE_W, NODE_H, label, BLUE, BLUE_D, kind=MSO_SHAPE.ROUNDED_RECTANGLE,
        color=NAVY if not level else TEXT, bold=not level, name='area' if not level else 'sub-topic')
    seg(s, x + NODE_W, centre, CODE_X, centre, arrow='solid', dashed=True, color=MUTED)
caption(s, LEFT, CODE_Y + CODE_H + 0.08, WIDTH,
        'Зураг 5. Мэдлэгийн модны хоёр салаа (зүүн) ба JSON файл дахь тэдгээрийн бичлэг (баруун)')

# ---- B. the speech recognition trial -------------------------------------------------------------------------------------
s = content_slide('ЯРИА ТАНИХ АРГЫГ СОНГОХ ТУРШИЛТ')
# 12/04, the user: «Whisper 38 % is misleading; Whisper was really bad; try Gemini again». Checked: 38.1 % is the model
# after extra Mongolian training; the released model got 217 % on the same recordings (10/07); Gemini was measured
# again with the current settings on 12/04 (tools/rerun_gemini_stt.py, tools/score_stt_runs.py).
text(s, LEFT, 1.0, WIDTH, 0.5, 'Монгол яриагаар нэмэлт сургасан Whisper small загвар [11] ба Gemini 3.5 Transcribe '
     'үйлчилгээг нэг хэлэгчийн 12 бичлэгээр харьцуулав.')
caption(s, LEFT, 1.56, WIDTH, 'Хүснэгт 5. Яриа таних туршилтын дүн (Whisper: 2026.10.30; Gemini: 2026.12.04)', align=PP_ALIGN.LEFT)
bottom = 1.81 + table(s, LEFT, 1.81, [3.0, 2.88, WIDTH - 5.88], [
    ['Хэмжүүр', 'Whisper small (Монгол яриагаар нэмэлт сургасан)', 'Gemini 3.5 Transcribe (одоогийн тохиргоо)'],
    ['Үгийн алдаа (WER), тоог хувиргаагүй', '38.1% (67 / 176)', '34.7% (61 / 176)'],
    ['Үгийн алдаа (WER), тоог цифр болгосон', '41.7% (68 / 163)', '27.0% (44 / 163)'],
    ['Тэмдэгтийн алдаа (CER), мөн дүрмээр', '20.8%', '15.3%'],
    ['Нэг бичлэгийн хугацаа (медиан)', '3.98 сек', '11.61 сек']],
    aligns=[PP_ALIGN.LEFT, CENTER, CENTER], min_row=0.29)
y = bottom + 0.16
half = (WIDTH - 0.4) / 2
for index, (label, body) in enumerate((
        ('Тайлбар', 'Нэмэлт сургаагүй Whisper small мөн 12 бичлэгт 217% WER авсан (2026.10.07); өгүүлэлд large-v2 загварын '
                    'Монгол хэлний WER 110.5% [5]. Иймд нэмэлт сургасан загварыг харьцуулав.'),
        ('Дүгнэлт', 'Gemini 12 бичлэгийн 9-д бага алдсан. WER-ийн зөрүү −14.7 пункт, 95%-ийн интервал −30.7…0.0 тул '
                    'ялгаа батлагдаагүй; олон хүний бичлэгээр 1-р сард давтана. Gemini-г серверт загвар ажиллуулах '
                    'шаардлагагүй тул сонгосон.'))):
    x = LEFT + index * (half + 0.4)
    heading(s, x, y, half, label)
    text(s, x, y + 0.31, half, 1.3, body)

# ---- C. progress of the thesis text ---------------------------------------------------------------------------------------
s = content_slide('ДИПЛОМЫН БИЧВЭРИЙН ЯВЦ')
text(s, LEFT, 1.0, WIDTH, 0.3, 'Дипломын бичвэрийн одоогийн ноорог (2026.11.30) 30 хуудас; бүлэг бүрийн байдлыг Хүснэгт 7-д '
     'үзүүлэв.')
caption(s, LEFT, 1.56, WIDTH, 'Хүснэгт 7. Дипломын бичвэрийн явц', align=PP_ALIGN.LEFT)
bottom = 1.81 + table(s, LEFT, 1.81, [2.35, 0.8, 3.15, WIDTH - 6.3], [
    ['Бүлэг', 'Хуудас', 'Бичсэн', 'Үлдсэн'],
    ['1. Удиртгал', '3', 'Үндэслэл, зорилго, зорилт, хамрах хүрээ', 'Эцсийн үр дүнгээр шинэчлэх'],
    ['2. Онол, өнөөгийн түвшин', '4', 'RAG, мэдлэгийн мод, Монгол яриа таних, ижил төрлийн систем',
     'Онолын тоймыг гүйцээх (46 өгүүллийн 12-ыг уншсан)'],
    ['3. Судалгааны арга зүй', '12', 'Шаардлага, мэдээлэл цуглуулсан арга, мэдлэгийн мод, системийн бүтэц, үнэлэх арга, '
     'яриа таних туршилт', 'Хайлтын аргуудын харьцуулалт'],
    ['4. Судалгааны үр дүн', '4', 'Цуглуулсан мэдээлэл, яриа таних туршилтын дүн', 'Системийн үнэлгээний дүн (2027 он)'],
    ['5. Дүгнэлт, хязгаарлалт', '1', 'Одоогийн хязгаарлалт', 'Эцсийн дүгнэлт']],
    aligns=[PP_ALIGN.LEFT, CENTER, PP_ALIGN.LEFT, PP_ALIGN.LEFT], min_row=0.29)
text(s, LEFT, bottom + 0.06, WIDTH, 0.2, 'Үлдсэн 6 хуудас: нүүр, жагсаалтууд, ном зүй. Бүтэн ноорог (≤ 40 хуудас) 3-р сард.',
     size=SMALL, color=MUTED)

# ---- keep only the three new slides -----------------------------------------------------------------------------------------
id_list = deck.slides._sldIdLst
for slide_id in list(id_list)[:15]:
    deck.part.drop_rel(slide_id.rId)
    id_list.remove(slide_id)
deck.save(OUT)
print('saved', OUT, len(deck.slides), 'slides')
