"""Question understanding before routing: split a compound question, resolve plain names.

The planner never answers and never writes answer text. It only turns one visitor
question into one to three routable questions, then every part goes through the
existing guarded route (reception tables -> stored FAQ -> website sources) on its own.
The composed reply lists each part with its own sourced answer, or says that part was
not found and where to ask. Three closed rules, each switchable in
config/question-planner.json so the thesis can report the planner off and on:

1. split_compound   — "A вэ, B уу?" with a question word on both sides becomes two parts;
                      a part without its own topic (or with the possessive "нь") inherits the
                      subject of the previous part ("…төлбөр хэд вэ, хэсэгчлэн төлж болох уу").
2. class_groups     — "Компьютерын ухааны 2-р курс" -> "КУ-2" when the reception class table
                      has exactly one group for that department and course.
3. staff_names      — "Сэлмаа багш" -> "Б.Сэлмаа багш" when exactly one person in the staff
                      or class table has that given name; only directly before "багш".
4. closed_wording   — the reception table path answers only fixed wordings (a safety design).
                      A class-group question about its room or class teacher is put into that
                      wording ("ХИ-3 анги хэдэн тоот вэ" -> "ХИ-3 анги хаана хичээллэдэг вэ"), and
                      a short office name is replaced by the unique table name it abbreviates
                      ("карьерын төв" -> "Карьер хөгжлийн төв"). Part of class_groups.
                      11/17: also a class teacher's contact ("КУ-2 ангийн багштай яаж холбогдох вэ"
                      -> "КУ-2 ангийн багшийн имэйл"), a class's weekday timetable, and an office's
                      room ("Сургалтын албаны өрөө хаана вэ" -> "Сургалтын алба хаана вэ").
5. teacher_intent   — a named teacher (in the staff table) with a contact, room or meeting
                      question goes to that wording ("Соронзонболд багштай одоо уулзаж болох уу"
                      -> "Н.Соронзонболд багш одоо хичээлтэй юу"). Part of staff_names.

No model, no network; a rule that does not match leaves the text unchanged.
"""
from copy import deepcopy
import json
from pathlib import Path
import re

from reception_tables import (MEET_OR_FREE, TIME_LEAD, NUMBER_UNITS, PERSON_NAME, teacher_asked_now, teacher_time_parts, last_vowel, normalize_wording, spoken_form, strip_context_clause,
                              strip_fillers, clock_minute, _TT_HOUR)

CONFIG_PATH = 'config/question-planner.json'
MAX_PARTS = 4
# «юм» alone ends a statement («Багштай уулзах гэсэн юм, имэйл нь юу вэ?» is one request); only
# «юм бэ» asks, and «бэ» is here already (11/17 (5)).
# For a cut inside a sentence without question marks (QuestionPlanner._unpunctuated).
WH_WORD = re.compile(r'юу|хэн\w*|хэд\w*|хаана|хаашаа|хаанаас|хэзээ|ямар|яаж|яах|яагаад|аль')
NO_SECOND_QUESTION = frozenset(('үгүй', 'эсвэл', 'эсхүл', 'гэж', 'гэдэг', 'гэдгийг', 'гэсэн', 'гээд', 'гэвэл', 'гэхээр',
                                'гэхэд', 'та', 'мэдэх', 'мэдэх', 'хэлж', 'хэлээд', 'хэлээч', 'зааж', 'заагаад'))
QUESTION_WORD = re.compile(r'(?<!\w)(?:вэ|бэ|уу|үү|юу|хэн|хэнд|хэнээс|хэд\w*|хаана|хаашаа|хаанаас|хэзээ|'
                           r'ямар|яаж|яах|аль|болох\s+уу|байдаг\s+уу)(?!\w)', re.I)
# «Төлбөр нь хэд вэ?», «Төлбөр нь?»: one noun with «нь» (its) asks about the thing just named, even when
# the noun is a topic word of its own (round 17: after «Дотуур байр байдаг уу?» it was answered with a
# scholarship's «100% / Сургалтын төлбөр …»). The question words are QUESTION_WORD's (review).
OWN_ATTRIBUTE = re.compile(r'\s*[^\W\d_]+\s+нь(?:\s+(?:' + QUESTION_WORD.pattern + r'|хэрхэн)|\s*\?*\s*$)', re.I)
# Words that carry no topic of their own; a part made only of these needs the previous subject.
FUNCTION_WORDS = frozenset('''вэ бэ уу үү юу юм хэн хэнд хэд хэдэн хэдэд хаана хаашаа хэзээ ямар яаж аль
    нь бол болох байдаг байна байх вэ? бас мөн тэгээд мөн ба болон эсвэл гэж гэх юм бэ уу? одоо
    хийж хийх авах өгөх очих төлж төлөх сурч сурах үргэлжлүүлэн хэсэгчлэн'''.split())
GROUP = re.compile(r'(?<![\w-])([А-ЯӨҮЁ]{2}-\d)(?!\d)')
# 11/30: the class table writes «ЦИ-2», «БИ-2»; people (and the career office's own lists) write «ЦЭИ-2», «БДБИ-2».
CLASS_ALIASES = {'ЦЭИ': 'ЦИ', 'БДБИ': 'БИ'}
# «хаана» as a word: «хаанаас авах» (where to get a paper) is not where a class meets (review, round 9).
LOCATION = re.compile(r'(?<!\w)хаана(?!\w)|тоот|өрөө|давхар|хичээллэ', re.I)
TIME_WORDS = re.compile(r'өнөөдөр|маргааш|одоо|цаг|гараг|даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням', re.I)
OFFICE_QUESTION = re.compile(r'(.{2,60}?)\s+(хаана|хэддүгээр\s+давхарт)(?!\w)(.*)', re.I | re.S)
# A phone question is not rewritten to e-mail: staff phones are never shown, so it goes to the
# phone wording, whose reply says so before offering the school e-mail (no silent field swap).
CONTACT = re.compile(r'холбо(?:о\s+бар|гд)|имэйл|имейл|мэйл|цахим\s+шуудан', re.I)
PHONE = re.compile(r'утас|утс[аы]|phone', re.I)
OTHER_TIME = re.compile(r'маргааш|өчигдөр|нөгөөдөр|(?<!\w)(?:даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?!\w)|'
                        r'\d{1,2}:\d{2}|цагт', re.I)
MEETING = re.compile(r'уулз|одоо|чөлөөтэй|(?<!\w)сул(?!\w)|хичээлтэй', re.I)
# The planner's own wording of «who is this person» and the questions its answer already covers.
PERSON_CARD = re.compile(PERSON_NAME + r'(?:\s+багш)?\s+гэж\s+хэн\s+бэ\s*\??', re.I)
PERSON_COVERED = re.compile(PERSON_NAME + r'\s+багш(?:ийн\s+(?:(?:ажлын\s+)?өрөө\s+хаана|и-?мэйл|имэйл|мэйл|цахим\s+шуудан)|'
                            r'\s+(?:ямар(?:\s+ямар)?|юу)\s+хичээл\s+заадаг|\s+юу\s+заадаг)', re.I)
# Right after «<нэр> багш»: «гэж хэн бэ», «хэн бэ», «-ийн талаар / тухай», «-ийг танилцуулна уу» ask who the teacher is.
# Code review 11/25: anywhere in the question it also caught «… багшийн тэнхимийн эрхлэгч хэн бэ?» and «… багшийн
# зурагтай танилцуулгыг үзье» (the website introduction with its picture), so only directly after the name.
WHO = re.compile(r'(?:\s+гэж)?\s+(?:хэн|ямар\s+хүн)\s+(?:бэ|вэ)(?!\w)|\s+гэж\s+хэн(?!\w)|(?:ийн)?\s+(?:талаар|тухай)(?!\w)|'
                 r'(?:ийг|ыг)?\s+танилцуул', re.I)
ROOM_ASK = re.compile(r'өрөө|тоот|давхар|хаана\s+(?:суудаг|байдаг|ажилладаг|байна|байрладаг)|хаашаа\s+оч', re.I)
# 11/25 (the user's example): words between a teacher's name and the question that change nothing —
# «Соронзонболд багш чинь хэн бэ?», «… багш маань …», «… гэдэг багш …».
NAME_PARTICLE = r'(?:чинь|маань|минь|гэдэг|гэгч|гэх)'
# A sentence after one that names a person, with no subject of its own, asks about that person: the room or
# floor, how or when to meet, the e-mail or phone, what they teach.
# After a named teacher: looking for them, going to them, whether they are in — all ask how to meet them.
MEET_ASK = re.compile(r'уулз|хайж|хайгаад|дээр\s+оч|руу\s+оч|очих\s+гэсэн|очмоор|өрөөндөө\s+(?:байгаа|байна)|'
                      r'одоо\s+(?:хаана|байгаа|байна|өрөөндөө)|хаана\s+байгаа|завтай|чөлөөтэй', re.I)
# 11/26 (7): the whole question after the name — «… багш байна уу», «… багш ирсэн үү», «… багшид яаж хандах вэ».
# Only the whole rest, so «… багшийн зураг байна уу» stays the website's introduction.
IN_ASK = re.compile(r'(?:(?:энд|сургууль\s+дээрээ?|ажил\s+дээрээ|ажилдаа)\s+)?(?:байна|байгаа|ирсэн)\s+(?:уу|юу|үү)|'
                    r'(?:яаж|хэрхэн)\s+ханд(?:ах|даг)(?:\s+(?:вэ|бэ))?', re.I)
LESSON_TIME_ASK = re.compile(r'(?:хэдэн\s+цагт|хэзээ)\s+хичээл|хичээл\w*\s+(?:нь\s+)?(?:хэдэн\s+цагт|хэзээ)', re.I)
LESSON_ROOM_ASK = re.compile(r'хичээл\w*\s+(?:нь\s+)?хаана|хаана\s+хичээл|аль\s+(?:анги|өрөө|танхим)\w*\s+хичээл', re.I)
OWN_CLASS_ASK = re.compile(r'(?:аль|ямар|хэддүгээр)\s+анги\w*\s+(?:багш|даа)|анги\s+даа|даасан\s+анги', re.I)
# A post said after a given name instead of «багш»: «Оюунжаргал захирал хаана суудаг вэ?»
POST_WORD = r'(?:захирал|эрхлэгч|менежер|мэргэжилтэн|эмч|нягтлан(?:\s+бодогч)?|номын\s+санч|сэтгэл\s+зүйч|ажилтан|гуай)'
PERSON_FOLLOWUP = re.compile(
    r'(?:(?:тэр|энэ)\s+(?:багш|хүн)\s+)?(?:нь\s+)?(?:'
    r'(?:хэдэн|хэддүгээр|аль|ямар)\s+(?:давхар|өрөө|тоот)|хаана\s+(?:суудаг|байдаг|ажилладаг|байна|байрладаг|вэ)|'
    r'хаашаа\s+оч|өрөө\s+нь|(?:(?:яаж|хэрхэн|хэзээ|хаана|хэдэн\s+цагт|одоо|өнөөдөр|маргааш)\s+)?(?:уулз|холбогд|холбоо\s+бар)|'
    r'(?:юу|ямар(?:\s+ямар)?\s+хичээл)\s+заадаг|(?:и-?мэйл|имэйл|мэйл|цахим\s+шуудан|утас|утасны\s+дугаар)(?!\w)|'
    r'(?:одоо|өнөөдөр|маргааш)\s+(?:хичээлтэй|чөлөөтэй|завтай|байгаа|байна))', re.I)
# 12/17 audit: «тэр хүнтэй», «түүнтэй», «тэр багшийн» in a later sentence name the person before as «тэр багш» does.
PRONOUN_LEAD = re.compile(r'^(?:(?:тэр|энэ|нөгөө)\s+(?:багш|хүн)(?:тай|тэй|той|ийн|ийг|ээс|д)?|түүн(?:тэй|ээс|д|ийг)|'
                          r'түүний)\s+', re.I)
# 11/28 (the user's test): «Соронзонболд багш гэж хэн бэ? … 1 дэхь өдөр 09:00 цагт уулзах боломжтой болов уу?» — a
# sentence that starts with a day or an hour and asks to meet, whether the person is free, has a lesson or is in, is
# about the person named before (it went to the website and showed an entrance-exam time).
TIMED_FOLLOWUP = re.compile(TIME_LEAD + MEET_OR_FREE, re.I)
# 11/28 (2), the user's test: «… бусад багш нар нь хэн бэ» after a teacher asks who else works in that teacher's
# department.
COLLEAGUES = re.compile(r'(?:нь\s+)?(?:(?:тэр|энэ)\s+тэнхимийн\s+|тэнхимийн\s+)?(?:бусад|хамт\s+ажилладаг)\s+'
                        r'(?:багш(?:\s*нар)?|ажилтн(?:ууд|ы)|хүмүүс)(?:\s+нь)?\s+'
                        r'(?:хэн(?:\s+хэн)?|хэд|хэдэн|нэрс|жагсаалт)', re.I)
# A subject carried to a later part is a noun phrase: «Маргааш 10 цагт уулзаж болох уу, имэйл нь юу вэ» carried
# «Маргааш 10 цагт уулзаж» into the e-mail part (11/28 (2)). No number, day, hour or verb form.
NOT_A_SUBJECT = re.compile(r'\d+(?![\d:.])(?!\s*(?:тоот|-?р\s+өрөө))|\d+[:.]\d|(?<!\w)(?:өнөөдөр|маргааш|нөгөөдөр|одоо|цаг\w*|гараг\w*|даваа|мягмар|лхагва|пүрэв|'
                           r'баасан|бямба|ням|уулз\w*|холбогд\w*|байх|байна|байгаа|болох|болно|ирэх|очих|маань|минь|'
                           r'\w+(?:вал|вэл|вол|вөл|бал|бэл|бол|бөл)|\w{3,}(?:аад|ээд|оод|өөд)|'
                           # 12/15, the user's seminar chat: «оюутныг хэрхэн үнэлдэг вэ» then «үнэлгээний журам байдаг уу» was
                           # shown as «оюутныг хэрхэн үнэлгээний журам байдаг уу» — a «how» question asks about an
                           # action, not a thing a follow-up can point at.
                           r'хэрхэн)(?!\w)', re.I)
# 11/28 (3), the user's chat: «… хэддүгээр ангиас ордог вэ …» then «тэгвэл очиж уулзая гэвэл хэнтэй уулзах вэ» — who to go
# to about what was just asked; «олдсонгүй» was shown.
WHO_TO_ASK = re.compile(r'(?:(?:за|тэгвэл|тэгэхээр|тэгээд|тэгэх\s+юм\s+бол)\s*,?\s+)?'
                        r'(?:(?:очиж\s+|биечлэн\s+)?(?:уулзъя|уулзая|уулзмаар|уулзах|асуух|лавлах|очъё|очих)\s+(?:гэвэл|бол|гэсэн\s+юм|гэж\s+байна)\s*,?\s+)?'
                        r'(?:хэнтэй\s+уулз\w*|хэнд\s+ханд\w*|хэнээс\s+асуу\w*|хаашаа\s+оч\w*|хаана\s+оч\w*|хаана\s+ханд\w*)'
                        r'\s+(?:вэ|бэ)\s*[?？.!]*\s*', re.I)
# 12/21 (board time-6): «Баасан гарагт?», «Маргааш?», «Харин нөгөөдөр?» after a lesson or availability question change
# only its day.
DAY_SWAP = re.compile(r'(?:харин\s+)?(?:(даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?:\s+гар[аи]г(?:т|аар)?)?|(өнөөдөр|маргааш|нөгөөдөр))'
                      r'\s*(?:ямар\s+байна|ямар\s+вэ|вэ|бэ)?\s*[?？.!]*', re.I)
DAY_IN_PREVIOUS = re.compile(r'(?<!\w)(?:(?:даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?:\s+гар[аи]гт?)?|өнөөдөр|маргааш|нөгөөдөр|одоо)(?!\w)', re.I)
LESSON_PREVIOUS = re.compile(r'хичээл|завтай|чөлөөтэй', re.I)
# 12/21 (board followup-11, -12): «Төлбөр нь хэд вэ?» after admission, a programme or an office asks the tuition.
FEE_FOLLOWUP = re.compile(r'(?:сургалтын\s+|хичээлийн\s+жилийн\s+)?(?:төлбөр|үнэ)(?:\s+нь)?\s+(?:хэд|хэдэн\s+төгрөг)(?:\s+(?:вэ|бэ))?\s*[?？.!]*', re.I)
FEE_TOPIC = re.compile(r'элсэлт|бүртгэл|тэнхим|хөтөлбөр|мэргэжил|бичиг\s+баримт|шалгалт|(?<!\w)алба(?!\w)|(?<!\w)албаны', re.I)
# 12/21 (board followup-14): «Аль нь хамгийн урт вэ?» after the programmes asks which lasts longest: the programme length
# («Хөтөлбөр хэдэн жил вэ?»: 5 years from the 1st course, 4 years for a transfer into the 2nd) — a «which» question has no
# subject of its own and was read as «Хөтөлбөрүүд аль хамгийн урт вэ?», which found a Japan-exchange page.
LENGTH_FOLLOWUP = re.compile(r'(?:аль\s+(?:нь|нэг\s+нь)\s+)?(?:хамгийн|илүү)\s+(?:урт|удаан|богино)'
                             r'(?:\s+(?:хугацаатай|хугацаагаар|үргэлжилдэг|жилтэй))?(?:\s+(?:вэ|бэ))?\s*[?？.!]*', re.I)
LENGTH_TOPIC = re.compile(r'хөтөлбөр|мэргэжл|мэргэжил|(?<!\w)курс', re.I)
# The previous question's own attribute is no part of the thing a follow-up points at («Дотуур байр төлбөр хэд вэ?»).
OWN_ATTRIBUTE_WORDS = ('төлбөр', 'утас', 'имэйл', 'хаяг', 'цаг')
OFFICE_GENITIVE = {'алба': 'албаны', 'сан': 'сангийн', 'төв': 'төвийн'}
WEEKDAY = re.compile(r'(?<!\w)(даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?!\w)', re.I)
DAY_WORD = re.compile(r'(?<!\w)(өнөөдөр|маргааш|даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?!\w)', re.I)
TEACHER = re.compile(r'(?<![\w.])([А-ЯӨҮЁ])\.\s*([А-ЯӨҮЁ][а-яөүё-]{2,})\s+багш', re.I)
# Parallel asked values sharing one predicate: «…хэдэн оюутан» + «хэдэн багш оролцсон бэ».
PARALLEL_HEAD = re.compile(r'^(?P<subject>.*?)(?P<ask>(?<!\w)(?:хэдэн|хэд|хэддүгээр|ямар)\s+[\w-]+)$', re.I)
PARALLEL_TAIL = re.compile(r'^(?P<ask>(?:хэдэн|хэд|хэддүгээр|ямар)\s+[\w-]+)\s+(?P<predicate>\S.*)$', re.I)
PARTICLES = frozenset('вэ бэ уу үү юу юм'.split())
# Finite verb endings («байна», «байдаг», «оролцсон»); a counted noun («удаа», «оюутан») keeps none.
VERB_END = re.compile(r'(?:даг|дэг|дог|дөг|на|нэ|но|нө|сан|сэн|сон|сөн|ах|эх|ох|өх)$')
# Words that ask about a property of the thing already named («Имэйл нь юу вэ?», «Хэддүгээр
# давхарт байдаг вэ?»), not a new topic, when a follow-up borrows the previous question's thing.
FOLLOWUP_ATTRIBUTES = frozenset(('утас', 'имэйл', 'цахим шуудан', 'хаяг', 'өрөө', 'давхар', 'тоот', 'байрлах',
                                 'байрладаг', 'багш', 'анги', 'бүлэг', 'хуваарь', 'уулзах', 'эрхлэгч', 'холбоо барих'))
SPOKEN_DIGITS = NUMBER_UNITS
# Round 20: a polite opening («Уучлаарай, …», «Сайн байна уу, …») or a short self-introduction («Би шинэ оюутан,
# …») before the question; its comma kept the desk's lookups from reading «номын сан хаана байдаг вэ».
COURTESY = re.compile(r'(?:\s*(?:уучлаарай|өршөөгөөрэй|сайн\s+(?:байна\s+|байцгаана\s+)?уу|байна\s+уу|надад\s+тусална\s+уу|'
                      r'туслаач|нэг\s+юм\s+асууя|асуух\s+юм\s+байна|'
                      # 12/25: «өнөөдөр нэг зүйл асуумаар байна, номын сан хаана вэ» was a question about today
                      r'(?:(?:өнөөдөр|би|танаас|та\s+бүхнээс|одоо|өөр)\s+)*(?:нэг\s+)?(?:юм|зүйл|асуулт)\s+асуу(?:я|х\s+уу|маар\s+байна|х\s+(?:гэсэн\s+)?(?:юм|байна)(?:\s+байна)?|ж\s+болох\s+уу)|'
                      r'би\s+(?:шинэ\s+)?(?:оюутан|элсэгч|эцэг\s+эх|зочин)|'
                      r'би\s+элсэх\s+гэсэн\s+юм|'
                      # 11/28 (3), long chats: an answer acknowledged before the next question («за ойлголоо, …»).
                      r'ойлголоо|ойлгосон|ойлгомжтой|баярлалаа|за\s+тэгье|тийм\s+үү|за\s+за|болж\s+байна)\s*[,!.]+|\s*(?:би\s+)?(?:нэг\s+)?(?:юм|зүйл|асуулт)\s+асууж\s+болох\s+уу\s*[?？]+|\s*сайн\s+(?:байна\s+|байцгаана\s+)?уу\s*[?？]+'
                      # 11/28 (6) sweep: «сайн байна уу Зоригт багш хаана байдаг вэ» — no comma, two words or more after it.
                      r'|\s*сайн\s+(?:байна\s+|байцгаана\s+)?уу(?=\s+\S+\s+\S))+\s*(?=\S)', re.I)


def _without_courtesy(text):
    """The question without its polite opening, and whether one was there."""
    courtesy = COURTESY.match(text) if isinstance(text, str) else None
    if not courtesy:
        return text, False
    rest = text[courtesy.end():].strip()
    return rest[:1].upper() + rest[1:], True
GREETING = re.compile(r'(?:сайн\s+(?:байна\s+|байцгаана\s+)?уу|баярлалаа|hello|hi)', re.I)
# A wish to get a paper (round 9); only papers, so «Шалгалт авах …» (an exam) and «Мэдээлэл авмаар байна»
# (broad information, which has its own clarification) stay as asked (review).
REQUEST = re.compile(r'(.{0,60}?(?:тодорхойлолт|хуудас|үнэмлэх|карт|гэрчилгээ|диплом|лавлагаа|маягт|анкет|'
                     r'гэрээ|өргөдөл|хуулбар|хуулга)\w*)\s+ав(?:ах\s+гэсэн(?:\s+юм)?|маар\s+байна|ъя|ах\s+хэрэгтэй\s+байна)'
                     r'\s*[.!?]*', re.I)
# «Дүнгийн хуулга яаж авах вэ?» gave the day the entrance results are out (12/25): it asks where the paper is issued.
PAPER_HOW = re.compile(r'(.{0,40}?(?:тодорхойлолт|лавлагаа|дүнгийн\s+(?:хуулга|хуулбар|жагсаалт))\w*)\s+(?:яаж|хэрхэн)\s+'
                       r'ав(?:ах|даг|ч\s+болох)(?:\s+(?:вэ|бэ|юм))*\s*[.!?]*', re.I)
# «Алтанзулаас асуух зүйл байна, хаана суудаг вэ»: the same as wanting to meet that person.
ASK_SOMEONE = re.compile(r'^\s*((?:[А-ЯӨҮЁ]\.)?[А-ЯӨҮЁа-яөүё-]{3,}?(?:\s+багш)?)(?:аас|ээс|оос|өөс)\s+(?:(?:нэг|юм|зүйл)\s+)*асуу(?:х|маар)'
                         r'(?:\s+(?:зүйл|юм))*(?:\s+(?:байна|байгаа|гэсэн|байсан))?(?:\s+юм)?\s*[,.]\s*(?=\S)', re.I)
COURSE = re.compile(r'(?<!\d)([1-5])\s*(?:-?\s*(?:р|дугаар|дүгээр|дахь|дэх)\b)?\s*курс\w*', re.I)


def other_time_but_clock(text):
    """A named other day («маргааш», «даваа») in a lesson-time question; «хэдэн цагт» itself is no other time."""
    return re.search(r'маргааш|өчигдөр|нөгөөдөр|(?<!\w)(?:даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?!\w)|\d{1,2}:\d{2}',
                     text, re.I) is not None


def _words(text):
    return re.findall(r'[\w.-]+', text.casefold())


def _stem(word):
    return word.casefold()[:5]


def _comitative(word):
    """«зүйч» -> «зүйчтэй», «Захирал» -> «Захиралтай», «Болд» -> «Болдтой»: the word's last vowel other
    than «и» chooses the ending (round 16)."""
    last = last_vowel(word) or 'э'
    return word + ('той' if last in 'оё' else 'тай' if last in 'аяуюы' else 'тэй')


def _office_stem(word):
    # «албаны» and «алба» meet at «алба»; a five-letter cut would not (11/17).
    from mongolian_morphology import light_stem
    return light_stem(word.casefold())


# ---- everyday wordings (2026-11-26) ---------------------------------------------------------------------------------
# The user: «энэ яадаг сургууль вэ» got «not found»; «when I ask one different question the system collapses». A sweep
# of 130 everyday questions showed the kinds below. Each maps the whole question (one sentence, casefolded, without
# punctuation) to the stored or table question that answers it; every guard of the route still applies to that one.
SCHOOL_OVERVIEW_QUESTION = 'Шинэ Монгол технологийн коллеж ямар сургууль вэ?'
# 12/04: the training office's own answer to «Сургалтын онцлог нь юу вэ» (77 + 90 credits), followed by the school's
# introduction (content v10, tools/build_content_v10.py). A package without that stored answer finds nothing here.
TRAINING_FEATURE_QUESTION = 'Сургалтын онцлог нь юу вэ?'
SCHOOL_HISTORY_QUESTION = 'Сургууль хэзээ байгуулагдсан бэ?'
ADMISSION_QUESTION = 'Элсэхэд ямар шаардлагатай вэ?'
# 12/23: what the software programme teaches, not the department's partners («Программ хангамжийн хөтөлбөр»).
COMPUTER_PROGRAMME_QUESTION = 'Компьютерын ухааны мэргэжлээр юу сурдаг вэ?'
LESSON_HOURS_QUESTION = 'Хичээл хэдэн цагт эхэлдэг вэ?'
_THIS = r'(?:(?:энэ|танай|танайх|манай|энд|ер\s+нь)\s+)?'
_END = r'(?:\s+(?:вэ|бэ|юм|юм\s+бэ|юм\s+вэ|уу|юу|үү))?'
# «Here», also in the full name the model puts for it: «Шинэ Монгол технологийн коллежид сурснаар ямар давуу талтай вэ» got news of a partner (12/29).
_HERE = r'(?:энд|танайд|манайд|(?:энэ|танай|манай|шинэ\s+монгол\s+технологийн)\s+(?:сургуульд|коллежид|коллежд)|шмтк-?\s?[дт])'
_OFFICE_NAME = r'((?:[а-яөүё,-]+\s+){0,4}?(?:алба|төв|сан))'
_ALBAN = {'н': 'гийн', 'а': 'ны', 'в': 'ийн'}
EVERYDAY_QUESTIONS = tuple((re.compile(pattern), question) for pattern, question in (
    # 12/28 (questions of the trial talks, said whole): the timetable, the offices' hours and the posts were known, these wordings were not.
    (r'(?:(?:танай|сургуулийн|коллежийн)\s+)*(?:(?:эхний|өглөөний|өдрийн)\s+(?:цагийн\s+)?)?хичээл(?:ийн|үүд)?(?:\s+(?:нь|чинь))?(?:\s+эхний\s+цаг)?'
     r'(?:\s+(?:өглөө|өглөөний|өдөр\s+бүр|өдөрт|ер\s+нь|ихэвчлэн))*\s+(?:хэдэн\s+цагт|хэдэн\s+цагаас|хэдээс|хэдэд)\s+(?:эхэл|эхл)\w*'
     r'(?:\s+(?:бас\s+)?(?:хэдэн\s+цагт|хэдэд|хэдэн\s+цаг\s+хүртэл|хэд\s+хүртэл)\s+(?:тар|дуус|үргэлж|ордог|явагд)\w*)?' + _END, LESSON_HOURS_QUESTION),
    # 12/31: «гадаа хасах 30 байна ш дээ өнөөдөр хичээл орох юм болов уу».
    (r'(?:\S+\s+){0,8}?өнөөдөр\s+хичээл\s+орох\s+(?:юм\s+)?(?:болов\s+уу|бол\s+уу|уу|бол)', 'Өнөөдөр хичээлтэй юу?'),
    (r'(?:\S+\s+){0,8}?маргааш\s+хичээл\s+орох\s+(?:юм\s+)?(?:болов\s+уу|бол\s+уу|уу|бол)', 'Маргааш хичээлтэй юу?'),
    # 12/31: a grandfather who fetches a first-year pupil: when the lessons end, and where the timetable is seen.
    (r'(?:(?:манай|миний)\s+)?(?:[а-яөүё]+\s+)?(?:охин|хүү|хүүхэд|зээ|ач|дүү)\w*\s+хичээл\w*(?:\s+нь)?\s+(?:хэдэн\s+цагт|хэдэд|хэзээ)\s+(?:тар|дуус)\w*(?:\s+(?:бол|болов))?' + _END, LESSON_HOURS_QUESTION),
    (r'(?:(?:[1-5]\s*-?\s*р|нэгдүгээр|хоёрдугаар|гуравдугаар|дөрөвдүгээр|тавдугаар)\s+курс\w*\s+)?(?:(?:хичээлийн|ангийн|цагийн)\s+)*хуваар\w*(?:\s+нь)?\s+(?:яаж|хаанаас|хаана|хэрхэн)\s+(?:олж\s+)?(?:харах|хардаг|үзэх|үздэг|олох|мэдэх)' + _END,
     'Хичээлийн хуваарь хаанаас харах вэ?'),
    # 12/31: «Амралтын өдрүүдээр очвол хүн байх уу?» and «сургууль амралтын өдрүүдээр ажилладаг уу» got «олдсонгүй», though the weekday
    # hours are known and that the weekend's are not.
    (r'(?:(?:танай|манай)\s+)?(?:(?:сургууль|коллеж)\s+)?(?:хагас\s*,?\s*бүтэн\s+сайн\w*(?:\s+өдр?\w*)?|амралтын\s+өдр?\w*|бямба\w*\s*,?\s+ням\w*(?:\s+гараг\w*)?)\s+(?:(?:сургууль|коллеж)\s+)?'
     r'(?:(?:ажилла|ажилда|нээлттэй|онгорхой)\w*(?:\s+(?:байдаг|байх))?|(?:очвол|ирвэл|очиход|очиж)\s+(?:(?:хүн|хэн\s+нэгэн|ажилтан)\s+(?:байх|байдаг)|болох|болно))(?:\s+(?:болов|бол))?' + _END,
     'Сургууль бямба гарагт ажилладаг уу?'),
    # 12/31: «үдийн цайны цаг нь болчихсон уу тэнд»
    (r'(?:одоо\s+)?(?:(?:үдийн|өдрийн)\s+)?цайны\s+цаг(?:\s+нь)?\s+(?:болчихсон|болсон|болоогүй|эхэлсэн|эхэлчихсэн|дууссан|дуусчихсан)(?:\s+(?:юм|тэнд))*\s+(?:уу|юу|үү)(?:\s+(?:тэнд|одоо|энд))?\s*[?.!]*',
     'Цайны цаг хэдэн цагт вэ?'),
    (_OFFICE_NAME + r'(?:\s+(?:нь|чинь))?\s+хэдэд\s+(?:хаа|нээ|онгой|тар|ажил)\w*' + _END, lambda one: one.group(1) + ' хэдэн цагт ажилладаг вэ?'),
    (_OFFICE_NAME + r'(?:\s+(?:нь|чинь))?\s+(?:хэдэн\s+цагаас|хэдээс)\s+(?:хэд|хэдэн\s+цаг)\s+хүртэл' + _END, lambda one: one.group(1) + ' хэдэн цагт ажилладаг вэ?'),
    (_OFFICE_NAME + r'(?:ны|гийн|ийн)\s+(?:(?:ажилтн\w*|ажилчд\w*)\s+)?цайны\s+цаг(?:\s+нь)?\s+(?:хэдээс\s+хэд(?:\s+хүртэл)?|хэзээ|хэдэд|хэдэн\s+цагт|хэдэн\s+цагаас)(?:\s+(?:байдаг|эхэлдэг))?' + _END,
     lambda one: one.group(1) + ' цайны цагаар ажилладаг уу?'),
    (r'(?:одоо\s+)?' + _OFFICE_NAME + r'(?:нд|д)\s+(?:яг\s+)?(?:одоо\s+)?(?:хүн|ажилтан|хэн\s+нэгэн)\s+(?:байгаа|байна|бий|сууж\s+байгаа)(?:\s+(?:болов|бол))?' + _END,
     lambda one: one.group(1) + ' одоо ажиллаж байгаа юу?'),
    (_OFFICE_NAME + r'(?:тай|той|тэй|ны|гийн|ийн|руу|рүү)\s+(?:холбогдох|холбоо\s+барих|залгах|ярих)\s+(?:утас|утасны\s+дугаар|дугаар)(?:\s+(?:нь|хэд|хэдэн|юу))*' + _END,
     lambda one: one.group(1) + _ALBAN[one.group(1)[-1]] + ' утас хэд вэ?'),
    (_OFFICE_NAME + r'(?:ны|гийн|ийн)\s+(?:холбогдох\s+)?(?:(?:утас|утасны\s+дугаар|дугаар)\s+(?:(?:болон|ба|эсвэл|бас)\s+)?(?:и-?мэйл|мэйл|цахим\s+шуудан)(?:\s+хаяг)?|(?:и-?мэйл|мэйл|цахим\s+шуудан)(?:\s+хаяг)?\s+(?:(?:болон|ба|эсвэл|бас)\s+)?(?:утас|утасны\s+дугаар|дугаар))(?:\s+(?:нь|хэд|хэдэн|юу))*' + _END,
     lambda one: one.group(1) + _ALBAN[one.group(1)[-1]] + ' утас хэд вэ?'),
    (r'((?:[а-яөүё,-]+\s+){1,4}?)хөтөлбөр\s+тэнхимийг\s+хэн\s+(?:хариуц|удирд)\w*' + _END, lambda one: one.group(1) + 'тэнхимийг хэн хариуцдаг вэ?'),
    (r'(?=.*(?:цаг|яаж|хэрхэн|хэнээр))(?:(?:танай|сургуулийн|коллежийн)\s+)*захиралтай\s+уулз\w*(?:\s+(?:цаг\w*|боломж\w*|болох|хүсэлт\w*|юу|уу|яаж|хэрхэн|хэнээр|дамжуулан|авах|товл\w+|тохир\w+|гэсэн|юм|байна|бол|нь))+' + _END,
     'Захиралтай яаж уулзах вэ?'),
    (r'өвлийн\s+амралт(?:\s+(?:нь|чинь))?\s+(?:хэзээнээс|хэзээ|хэдний\s+өдөр|хэдэнд)\s+(?:эхэл|эхл)\w*(?:\s+хэзээ(?:\s+хүртэл)?\s+\w+)?' + _END, 'Өвлийн амралт хэзээ эхлэх вэ?'),
    # 12/25: «Би багш болмоор байна», «Шинээр багш авах уу?», «Багшаар ажилд орох боломж байна уу?»: a job, not a teacher.
    (r'(?:(?:би|та\s+нар|танайд|танай|танай\s+сургууль|сургууль|сургуульд|шинээр|шинэ|одоо|энд)\s+)*'
     r'(?:багш\s+(?:болмоор\s+байна|болох\s+гэсэн\s+юм|авах\s+уу|авч\s+байгаа\s+юу|авдаг\s+уу)|'
     r'(?:(?:багшаар\s+|багшийн\s+)?ажилд\s+(?:орох|ормоор|орж)|багшаар\s+(?:ажиллах|ажиллаж|ажилламаар))(?:\s+(?:боломж|болох|байна|байгаа|байдаг|гэсэн|юм)){0,3}(?:\s+(?:уу|юу))?)'
     + _END, 'Ажилд орохын тулд хэнд хандах вэ?'),
    # «Ажлын байр байна уу?» gave a heading of the careers page (12/25): today's vacancies are not known here, and that is said.
    (r'(?:(?:танайд|танай|танай\s+сургуульд|сургуульд|одоо|энд|нээлттэй|сул)\s+)*ажлын\s+байр(?:\s+(?:байна|байгаа|бий|байдаг|гарсан))?'
     + _END, 'Сургуульд одоо нээлттэй ажлын байр байна уу?'),
    (_THIS + r'(?:(?:сургууль(?:\s+дээр|д)?|сургуульд)\s+)?сэтгэл\s*зүйч\s+багш\s+(?:байдаг|байгаа|бий|байна)' + _END, 'Сэтгэл зүйч хаана байдаг вэ?'),
    # What the school is: «энэ яадаг сургууль вэ», «энэ юуны сургууль вэ», «юу заадаг газар вэ», «энд юу хийдэг газар вэ».
    (_THIS + r'(?:(?:сургууль|коллеж|газар)\s+)?(?:чинь\s+)?(?:яадаг|юуны|ямар|юу\s+(?:хийдэг|заадаг|сургадаг|сурдаг))\s+'
     r'(?:сургууль|коллеж|газар)' + _END, SCHOOL_OVERVIEW_QUESTION),
    (_THIS + r'(?:сургууль|коллеж|газар)\s+(?:чинь\s+)?(?:юу|юуг)\s+(?:заадаг|хийдэг|сургадаг)' + _END, SCHOOL_OVERVIEW_QUESTION),
    (r'энд\s+(?:юу|юуг)\s+(?:сурдаг|заадаг|хийдэг|сургадаг)(?:\s+газар)?' + _END, SCHOOL_OVERVIEW_QUESTION),
    (r'(?:шмтк|коосэн|коллеж|nmct)\s+(?:гэж|гэдэг(?:\s+(?:нь|чинь))?)\s+(?:юу|ямар\s+сургууль)' + _END, SCHOOL_OVERVIEW_QUESTION),
    (r'(?:шмтк|nmct)\s+(?:юу\s+гэсэн\s+үг|гэдэг\s+(?:нь|чинь)\s+юу)' + _END, SCHOOL_OVERVIEW_QUESTION),
    # «энэ сургуулийн онцлог нь яг юу юм» (the user's chat 11/28 (3): «яг» was not read).
    (_THIS + r'(?:сургууль|сургуулийн|коллеж|коллежийн)\s+(?:гол\s+)?онцлог\w*(?:\s+нь)?(?:\s+(?:яг|гол))?(?:\s+(?:юу|ямар))?' + _END,
     SCHOOL_OVERVIEW_QUESTION),
    # 12/17: «энэ сургууль юугаараа онцлог вэ» showed an admission notice (the word «онцлог» alone matched).
    (_THIS + r'(?:сургууль|коллеж)\s+(?:чинь\s+|нь\s+)?(?:юугаараа|юугаар)\s+(?:онцлог|онцгой)(?:\s+(?:юм|бэ|вэ))*',
     TRAINING_FEATURE_QUESTION),
    (r'яагаад\s+(?:энэ\s+сургуульд|энд|танай\s+сургуульд|танайд|шмтк-д)\s+(?:сурах|суралцах|орох)(?:\s+ёстой)?' + _END,
     SCHOOL_OVERVIEW_QUESTION),
    (_THIS + r'(?:сургууль|коллеж)\s+(?:сайн|япон(?:\s+сургууль)?)' + _END, SCHOOL_OVERVIEW_QUESTION),
    # The school's age: «хэдэн онд байгуулагдсан бэ», «сургууль хэдэн жилийн настай вэ».
    (_THIS + r'(?:(?:сургууль|шмтк|коллеж)\s+)?(?:хэдэн\s+онд|хэзээ)\s+(?:байгуулагдсан|байгуулсан|нээгдсэн|үүсгэн\s+байгуулагдсан)'
     + _END, SCHOOL_HISTORY_QUESTION),
    (_THIS + r'(?:(?:сургууль|шмтк|коллеж)\s+)?хэдэн\s+(?:жилийн\s+)?настай' + _END, SCHOOL_HISTORY_QUESTION),
    # A wish to enrol and the grade of entry: «хүүхдээ оруулах гэсэн юм», «9 төгсөөд орж болох уу», «12-р анги
    # төгссөн хүүхэд орж болох уу» — the admission answer says who may register for which course.
    # «орох», «сурах» alone may be entering a room or a lesson (code review 11/26): only with a school word.
    (r'(?:хүүхдээ|охиноо|хүүгээ|дүүгээ)\s+(?:(?:энд|танайд|танай\s+сургуульд|энэ\s+сургуульд|сургуульд)\s+)?'
     r'(?:оруулах|элсүүлэх|оруулъя)\s+(?:гэсэн|гэж\s+байгаа|гэж\s+байна)(?:\s+юм)?(?:\s+аа)?', ADMISSION_QUESTION),
    (r'(?:би\s+)?(?:(?:энд|танайд|танай\s+сургуульд|энэ\s+сургуульд|сургуульд)\s+)?(?:элсэх|суралцах)\s+'
     r'(?:гэсэн|гэж\s+байгаа|гэж\s+байна)(?:\s+юм)?(?:\s+аа)?', ADMISSION_QUESTION),
    (r'(?:би\s+)?(?:танайд|танай\s+сургуульд|энэ\s+сургуульд|сургуульд)\s+(?:орох|сурах)\s+'
     r'(?:гэсэн|гэж\s+байгаа|гэж\s+байна)(?:\s+юм)?(?:\s+аа)?', ADMISSION_QUESTION),
    (r'(?:(?:хүүхэд|охин|хүү|би|миний\s+хүүхэд)\s+)?\d{1,2}(?:\s*-?\s*(?:р|дугаар|дүгээр))?(?:\s+анги)?\s+'
     r'(?:төгсөөд|төгссөн|төгсөж\s+байгаа)(?:\s+(?:хүүхэд|сурагч|хүн))?\s+(?:(?:энд|танайд|танай\s+сургуульд)\s+)?'
     r'(?:орж|элсэж|суралцаж)\s+(?:болох|болно)' + _END, ADMISSION_QUESTION),
    (r'элсэлтийн\s+шалгалт(?:\s+(?:өгөх|өгдөг|авдаг|авах|байдаг|байна))?' + _END, ADMISSION_QUESTION),
    (r'(?:элсэлтийн\s+)?бүртгэл(?:ээ)?\s+(?:хаана|яаж)\s+(?:хийдэг|хийх|явагддаг|бүртгүүлэх|өгөх)' + _END
     + r'|(?:хаана|яаж)\s+бүртгүүлэх' + _END, ADMISSION_QUESTION),
    (r'(?:элсэхэд\s+)?(?:ямар\s+(?:ямар\s+)?)?(?:бичиг\s+баримт|материал)\s+(?:бүрдүүлэх|бүрдүүлдэг|авчрах|хэрэгтэй|шаардлагатай|өгөх)'
     + _END, 'Элсэхэд ямар бичиг баримт хэрэгтэй вэ?'),
    # IT and programming: the computer science department (not a question who teaches it or where).
    # 12/21: not «програм хангамжийн хөтөлбөр хэдэн жил вэ?» (the programme's length is asked, not the department).
    # 12/25: nor installing a program, a contest, a club or an IT centre.
    (r'(?!.*(?:хэн|хаана|хэзээ|цагт|өрөө|багш|хэдэн\s+жил|суулга|тэмцээн|клуб|дугуйлан|(?<!\w)төв|засвар|индекс|(?:хөтөлбөр|мэргэжл)ийн\s+код))(?=.*(?:программист|програмист|программ\s*хангамж|програм\s*хангамж|'
     r'программчлал|програмчлал|(?<!\w)ай\s*ти(?!\w)|(?<!\w)it(?!\w)|мэдээллийн\s+технологи|кодлол|код\s+бичих))'
     r'.*(?:мэргэжил|хөтөлбөр|сурах|сурч|суралц|байна\s+уу|бий\s+юу|байдаг\s+уу|заадаг\s+уу|сургадаг\s+уу|болох\s+уу).*',
     COMPUTER_PROGRAMME_QUESTION),
    # 11/26 (2), a second sweep of 101 random questions: wordings of questions the tables and the stored answers hold.
    (r'өнөөдөр\s+хичээл(?:тэй)?(?:\s+(?:байгаа|байна|орох|ордог))?' + _END, 'Өнөөдөр хичээлтэй юу?'),
    (r'(?:нэг\s+)?(?:хичээл|цаг)\s+хэдэн\s+минут(?:\s+(?:ордог|үргэлжилдэг|байдаг))?' + _END,
     'Нэг хичээл хэдэн минут үргэлжилдэг вэ?'),
    (r'(?:эхний|1-р|нэгдүгээр)\s+(?:цаг|хичээл)\s+хэд(?:эн\s+цаг)?(?:ээс|т|аас)?(?:\s+(?:эхэлдэг|ордог))?' + _END
     + r'|хичээл\s+хэдээс\s+(?:эхэлдэг|ордог)' + _END, LESSON_HOURS_QUESTION),
    (r'(?:даваа|мягмар|лхагва|пүрэв|баасан)\s+гараг(?:т)?\s+(?:сургууль\s+)?(?:ажиллах|ажилладаг|нээлттэй)' + _END,
     'Сургууль хэдэн цагт ажилладаг вэ?'),
    (r'(?:(?:коосэн|сургуулиа|сургууль|энд|шмтк)\s+)?төгсөөд\s+юу\s+(?:болох|болдог|хийх|хийдэг)' + _END
     + r'|төгсөөд\s+(?:их\s+)?сургуульд\s+(?:орж|дэвшиж|үргэлжлүүлэн\s+суралцаж)\s+(?:болох|болно)' + _END
     # 11/28 (6) sweep: «энд сурвал ямар ажилд орох вэ»
     + r'|(?:(?:энд|танайд|энэ\s+сургуульд)\s+)?(?:сурвал|суралцвал|төгсвөл|сурснаар|төгссөнөөр)\s+(?:ямар\s+){1,2}(?:ажил(?:д|тай)?|мэргэжилтэй)\s+'
       r'(?:орох|ордог|болох|болдог|ажиллах|ажилладаг)' + _END,
     '5-р курс төгссөний дараа ямар зам байдаг вэ?'),
    (r'(?:манай|миний)\s+(?:хүүхэд|охин|хүү|дүү)\s+\d{1,2}(?:\s*-?\s*р)?\s+ангид\s+сурдаг\s+'
     r'(?:элсүүлмээр|оруулмаар|элсүүлэх|оруулах)(?:\s+(?:байна|гэсэн\s+юм|гэж\s+байна))?'
     r'|(?:хүүхдээ\s+)?(?:элсүүлмээр|элсмээр)\s+байна', ADMISSION_QUESTION),
    (r'(?:(?:танайд|энд|сургуульд)\s+)?(?:япон|англи)\s+хэл\s+(?:заадаг|ордог|үздэг|сурдаг)' + _END,
     'Япон хэл, Англи хэлний хичээл түвшингээр ордог уу?'),
    (r'хэдэн\s+төгрөгөөр\s+(?:сурах|суралцах|сурдаг)' + _END
     + r'|(?:сургалтын\s+)?төлбөр\s+(?:нь\s+)?(?:хэдэн\s+төгрөг|ямар\s+үнэтэй|үнэтэй)' + _END, 'Сургалтын төлбөр хэд вэ?'),
    (_THIS + r'(?:сургууль\s+)?хэдэн\s+(?:анги(?:\s+танхим)?|лаборатори|танхим)(?:тай|той|тэй)' + _END, 'Сургалтын орчин ямар вэ?'),
    (_THIS + r'(?:сургуулийн\s+)?барилга\s+(?:хэр\s+том|ямар)' + _END, 'Сургалтын орчин ямар вэ?'),
    (_THIS + r'(?:сургууль\s+)?япон(?:той|\s+улстай)\s+(?:холбоотой|хамааралтай)' + _END, SCHOOL_OVERVIEW_QUESTION),     # «ямар холбоотой»: the partner schools (12/31)
    # Only the admission exam named as such: a student's «шалгалт хэзээ эхлэх вэ» is about term exams (code review).
    (r'элсэлтийн\s+шалгалт\s+хэзээ\s+(?:болох|болдог|авах|авдаг|эхлэх)' + _END, 'Элсэлтийн шалгалт хэзээ болдог вэ?'),
    # 11/26 (3), the user's spoken example: «Энэ хэддүгээр ангиасаа ордог сургууль вэ? 10-р ангиасаа ордог юм уу?
    # Орохдоо юу юу бүртгүүлэх хэрэгтэй вэ?»
    (_THIS + r'(?:сургууль(?:д)?\s+)?(?:хэддүгээр|хэдэн|ямар|аль)\s+анги(?:ас|аас|иас)(?:аа)?\s+'
     r'(?:ордог|элсдэг|авдаг|орох|элсэх|элсүүлдэг|орж\s+болох|элсэж\s+болох)(?:\s+боломжтой)?(?:\s+(?:сургууль|газар))?'
     + _END, ADMISSION_QUESTION),
    (_THIS + r'\d{1,2}(?:\s*-?\s*р)?\s+анги(?:ас|аас|иас)(?:аа)?\s+(?:ордог|элсдэг|авдаг|орох|элсэх|элсүүлдэг|орж\s+болох)' + _END,
     ADMISSION_QUESTION),
    (r'(?:орохдоо|ороход|элсэхдээ|элсэхэд|бүртгүүлэхэд|бүртгүүлэхдээ)\s+(?:'
     r'юу(?:\s+юу)?\s+(?:бүртгүүлэх|бүрдүүлэх|авчрах|өгөх|авч\s+ирэх)'
     r'|ямар\s+(?:ямар\s+)?(?:бичиг\s+)?(?:баримт|материал)(?:\s+(?:бүртгүүлэх|бүрдүүлэх|авчрах|өгөх|авч\s+ирэх))?'
     r')(?:\s+(?:хэрэгтэй|шаардлагатай))?' + _END,
     'Элсэхэд ямар бичиг баримт хэрэгтэй вэ?'),
    # 11/26 (4), the user's own test: «энд сурснаар ямар давуу талуудтай вэ» found nothing.
    (r'(?:' + _HERE + r'\s+)?(?:сурснаар|сурвал|суралцсанаар|суралцвал|элсвэл|орвол)\s+'
     r'(?:ямар\s+){0,2}(?:давуу\s+тал\w*|ашиг\s*тус\w*|ашигтай|онцлог\w*)(?:\s+(?:байдаг|байна))?' + _END
     + r'|' + _THIS + r'(?:сургуулийн|коллежийн|сургууль|коллеж)\s+(?:нь\s+)?(?:ямар\s+)?давуу\s+тал\w*(?:\s+(?:нь\s+)?юу)?' + _END,
     SCHOOL_OVERVIEW_QUESTION),
    # 11/28 (5), the user: «хичээлийн онцлог нь юу вэ» found nothing — what the teaching is like is the school's own
    # introduction (Japanese kosen system, general and engineering education, five-year programme).
    (r'(?:(?:энэ\s+|танай\s+)?(?:сургуулийн|коллежийн)\s+)?(?:хичээлийн|хичээл\s+заах)\s+'
     r'(?:гол\s+)?онцлог\w*(?:\s+нь)?(?:\s+(?:яг|гол))?(?:\s+(?:юу|ямар))?' + _END, SCHOOL_OVERVIEW_QUESTION),
    # 12/04: «Сургалтын онцлог нь юу вэ» is one of the training office's 30 questions and has the office's own answer
    # (the credits of general and engineering courses), followed by the school's introduction.
    (r'(?:(?:энэ\s+|танай\s+)?(?:сургуулийн|коллежийн)\s+)?(?:сургалтын|сургалт\s+явуулах)\s+'
     r'(?:гол\s+)?онцлог\w*(?:\s+нь)?(?:\s+(?:яг|гол))?(?:\s+(?:юу|ямар))?' + _END, TRAINING_FEATURE_QUESTION),
    # 11/28 (5) sweep of school-general wordings: «энд сурах ямар ашигтай вэ», «шмткийн онцлог юу вэ», «сургалт нь ямар
    # байдаг вэ», «ямар хичээлүүд ордог вэ» found nothing or a fragment; the school's own introduction answers them.
    (_HERE + r'\s+(?:сурах|суралцах)(?:ын)?\s+(?:нь\s+)?(?:ямар\s+){0,2}'
     r'(?:ашигтай|ашиг\s*тустай|давуу\s+талтай|давуу\s+тал\w*(?:\s+нь)?(?:\s+(?:юу|ямар))?)' + _END, SCHOOL_OVERVIEW_QUESTION),
    (r'(?:шмтк|шмткийн|шмтк-ийн|коосэн\s+сургуулийн|коосэнгийн)\s+(?:гол\s+)?(?:онцлог|давуу\s+тал)\w*(?:\s+нь)?(?:\s+(?:юу|ямар))?' + _END,
     SCHOOL_OVERVIEW_QUESTION),
    (r'(?:(?:энэ\s+|танай\s+)?(?:сургуулийн|коллежийн)\s+)?(?:сургалт|хичээл)\s+(?:нь\s+)?ямар\s+(?:байдаг|байна|явагддаг|орно)' + _END,
     SCHOOL_OVERVIEW_QUESTION),
    (r'(?:энд\s+|энэ\s+сургуульд\s+)?ямар\s+(?:ямар\s+)?хичээл(?:үүд)?\s+(?:ордог|заадаг|үздэг|судалдаг|сурдаг)' + _END,
     SCHOOL_OVERVIEW_QUESTION),
    # 11/28 (6) sweep: «би шинэ оюутан» said alone showed a quality-survey line; it is a greeting that asks for help.
    (r'би\s+(?:шинэ\s+)?(?:оюутан|элсэгч|эцэг\s+эх|зочин|ажилтан)(?:\s+(?:байна|юм))?' + _END, 'Надад тусална уу?'),
    # Where the teachers sit, Wi-Fi, how to get to the school.
    (r'багш\s+нар(?:ын)?(?:\s+өрөө)?\s+хаана(?:\s+(?:суудаг|байдаг|байна|байрладаг))?' + _END, 'Багш нарын өрөө хаана вэ?'),
    (r'(?:(?:сургуульд|анги(?:\s+танхим)?д|энд)\s+)?(?:wi-?fi|вай\s*фай|утасгүй\s+интернэт|интернэт)'
     r'(?:\s+(?:байдаг|байна|бий|ашиглаж\s+болох))?' + _END, 'Сургалтын орчин ямар вэ?'),
    (r'(?:(?:сургууль(?:д|руу)|энд|танайд|танай\s+сургууль\s+руу)\s+)?(?:(?:автобусаар|машинаар|юугаар|яаж)\s+)+'
     r'(?:очих|ирэх|хүрэх|явах)' + _END, 'Сургуулийн хаяг хаана вэ?'),
    # 12/23 (40 fresh questions and the older questions, read blind): the answer was stored, the wording was not read.
    (r'(?:(?:танай|энэ|манай|сургуулийн)\s+)*төгсөгчид(?:\s+(?:нь|чинь))?(?:\s+(?:голдуу|ихэвчлэн|ихэнхдээ|голчлон))?\s+'
     r'(?:юу\s+хийдэг|хаана\s+ажилладаг|хаашаа\s+явдаг)' + _END
     + r'|(?:(?:танайхыг|танайд|энд|(?:танай|энэ|манай)\s+сургууль?(?:ийг)?|сургууль|коосэн)\s+)?төгссөн\s+(?:хүн|хүүхэд|оюутан)\s+(?:шууд\s+)?(?:их|дээд)\s+сургууль?(?:д|ийн)'
       r'(?:\s+(?:3|гурав|гуравдугаар)(?:\s*-?\s*р)?\s+курст)?\s+(?:шууд\s+)?(?:орж|элсэж|дэвшиж)\s+(?:чаддаг|чадах|болдог|болох|болно)(?:\s+юм)?' + _END,
     '5-р курс төгссөний дараа ямар зам байдаг вэ?'),
    (r'(?:одоо\s+)?элсэлт\s+(?:одоо\s+)?(?:авч|явагдаж)\s+(?:байна|байгаа)(?:\s+юм)?' + _END
     + r'|(?:(?:цахим|элсэлтийн)\s+)+бүртгэл\s+(?:хэзээ|хэдний\s+өдөр|хэдэн\s+сарын\s+хэдэн)(?:\s+хүртэл)?\s+'
       r'(?:үргэлжилсэн|үргэлжлэх|үргэлжилдэг|явагдах|болох|дуусах|дуусдаг|эхлэх|эхэлдэг)' + _END, 'Элсэлтийн бүртгэл хэзээ явагддаг вэ?'),
    (r'ярилцлагын\s+шалгалт\s+(?:хэзээ|хэдэн\s+цагт|хэдний\s+өдөр)\s+(?:болох|болдог|эхлэх|эхэлдэг)' + _END, 'Элсэлтийн шалгалт хэзээ болдог вэ?'),
    (r'(?:үдийн|өдрийн)\s+(?:цай|хоол)\s+(?:хэзээ|хэдэн\s+цагт|хэдээс)(?:\s+(?:эхэлдэг|болдог|эхлэх|ууж))?' + _END, 'Цайны цаг хэзээ вэ?'),
    (r'(?:хичээл(?:ийн|\s+хоорондын)?|хичээлүүдийн\s+хоорондын)\s+завсарлага\s+хэдэн\s+минут(?:\s+(?:үргэлжилдэг|байдаг))?' + _END
     + r'|хичээл\s+хооронд\s+хэдэн\s+минут\s+(?:завсарладаг|амардаг)' + _END, 'Завсарлага хэдэн минут вэ?'),
    (_THIS + r'(?:(?:сургууль(?:д)?|сургуулийн|коллежийн)\s+)?лабора?тор(?:ийн|ын)\s+өрөөнүүд\s+(?:хэр\s+олон|хэд(?:эн)?)(?:\s+(?:байдаг|байна))?' + _END, 'Хэдэн лабораторитой вэ?'),
    (r'(?:сургуулийн\s+)?захирал\s+(?:(?:хүн|хүмүүсийг|эцэг\s+эхийг)\s+)?(?:хэдэн\s+цагт|хэзээ)\s+(?:хүлээн\s+авдаг|хүлээж\s+авдаг|уулздаг)' + _END,
     'Захиралтай яаж уулзах вэ?'),
    (r'(?:(?:танай\s+)?(?:сургуулийн|коллежийн)\s+)?захирлын\s+нэр(?:ийг)?\s+(?:хэлнэ\s+үү|хэлээч|хэлж\s+өг(?:өөч|нө\s+үү))', 'Захирал хэн бэ?'),
    (r'захиргаа(?:ны\s+(?:байр|өрөө))?\s+(?:хэдэн|аль|хэддүгээр)\s+давхарт(?:\s+(?:байдаг|байрладаг|байна))?' + _END, 'Захиргаа хаана байдаг вэ?'),
    (r'хөнгөлөлт\s+эдлэх\s+(?:хүүхдэд|хүүхэд|оюутанд|сурагчид)\s+(?:хэдэн\s+хувийн|ямар)\s+(?:хөнгөлөлт|хөнгөлөлтийг)?.{0,30}', 'Сургалтын төлбөрийн хөнгөлөлт байдаг уу?'),
    (r'(?:коосэн|көсэн)\s+(?:гэдэг\s+(?:үг\s+)?|гэсэн\s+үг\s+)?(?:нь\s+)?(?:ямар\s+утгатай|юу\s+гэсэн\s+үг)' + _END, 'Коосэн гэж юу вэ?'),
    (r'(?:элсэлтийн\s+|сургалтын\s+)?(?:хөтөлбөрүүдийн|мэргэжлүүдийн)\s+жагсаалт(?:ыг)?(?:\s+(?:хэлнэ\s+үү|хэлээч|харуулна\s+уу|харуулаач))?', 'Ямар мэргэжлээр сургадаг вэ?'),
    (r'(?:(?:танай\s+)?(?:сургуулийн|коллежийн)\s+)?(?:байрлаж\s+буй\s+)?хаягийг\s+(?:хэлнэ\s+үү|хэлээч|хэлж\s+өг(?:өөч|нө\s+үү))', 'Сургуулийн хаяг хаана вэ?'),
    (r'(?:(?:сургууль|сургуулийн|коллежийн|шмтк)\s+)?байгуулагдсан\s+(?:он|огноо|жил)(?:\s+(?:нь\s+)?(?:хэд|хэдэн|юу))?' + _END, SCHOOL_HISTORY_QUESTION),
    # The photograph is one of the registration documents; its own answer names the file and its age.
    (r'(?:(?:элсэхэд|бүртгүүлэхэд|элсэлтийн|бүртгэлд)\s+)?цээж\s+зур(?:аг|гийн|ганд)(?:\s+(?:нь\s+)?(?:хэрэгтэй|шаардлагатай|ямар|шаардлага|байх|байдаг|өгөх|тавьдаг|тавигддаг|ёстой)){1,4}' + _END,
     'Элсэхэд ямар бичиг баримт хэрэгтэй вэ?'),
    # 12/24: the programme codes (061301 …) stand in the answer that counts the programmes; the biggest hall is the
    # «Лекцийн танхим» part of the environment page (two halls, 242 seats), not the 25 classrooms.
    (r'(?:.{2,40}\s+)?(?:хөтөлбөр|мэргэжил|мэргэжл)(?:ийн|үүдийн|ээр)\s+(?:индекс|код)(?:үүд|ууд)?(?:\s+(?:нь\s+)?(?:хэд|хэдэн|юу|ямар))?' + _END,
     'Хэдэн мэргэжлээр сургадаг вэ?'),
    (r'(?:(?:сургуулийн|танай)\s+)?(?:хамгийн\s+)?том\s+(?:лекцийн\s+)?(?:танхим|заал)(?:д|ын|ны)?(?:\s+(?:нь\s+)?(?:хэдэн|хичнээн)\s+'
     r'(?:суудалтай|хүний\s+суудалтай|хүн\s+багтдаг|хүн\s+багтах))' + _END
     + r'|лекцийн\s+(?:танхим|заал)(?:д|ын|ны)?\s+(?:нь\s+)?(?:хэдэн|хичнээн)\s+(?:суудалтай|суудал|хүний\s+суудалтай|хүн\s+багтдаг|хүн\s+багтах)' + _END,
     'Лекцийн танхим'),
    # 12/24: «Төлбөрийн асуудал» alone showed exam points; someone who names a matter asks who deals with it.
    (r'(?:(?:сургалтын|элсэлтийн)\s+)?төлбөрийн\s+(?:асуудал|асуудлаар|асуудалтай)(?:\s+(?:байна|байгаа|ирлээ))?(?:\s+(?:юм|аа))?',
     'Төлбөрийн асуудлаар хэнд хандах вэ?'),
    # A private or a state school: the pages do not say, and «улсын» alone matched a national olympiad.
    (_THIS + r'(?:сургууль|коллеж|шмтк)\s+(?:нь\s+)?(?:хувийн|улсын|төрийн)(?:\s+(?:өмчийн|сургууль|коллеж|юм))*\s*(?:уу|үү|юу)?'
     r'(?:\s+(?:эсвэл\s+)?(?:хувийн|улсын|төрийн)(?:\s+(?:өмчийн|сургууль|юм))*)?' + _END
     + r'|' + _THIS + r'(?:хувийн|улсын|төрийн\s+өмчийн)\s+(?:сургууль|коллеж)(?:\s+юм)?\s+(?:уу|юу|үү)', 'Сургуулийн өмчийн хэлбэр юу вэ?'),
    # A parent worried about a child: who to talk to. A crisis wording is answered before this list (safety_support).
    (r'(?:хүүхэд|охин|хүү)\s+(?:маань|минь)\s+(?:сэтгэлээр\s+унаад|сэтгэл\s+санаа(?:гаар)?\s+(?:тавгүй|муу)|стресстэй)\s+байна(?:\s+.{0,60})?', 'Сэтгэл зүйч хаана байдаг вэ?'),
    (r'(?:(?:танайд|энд|сургуульд)\s+)?(?:гар\s+бөмбөг|сагсан\s+бөмбөг|волейбол|хөлбөмбөг|теннис|шатар|спорт)(?:ийн|ын|гийн|ны)?\s+'
     r'(?:секц|дугуйлан|клуб)(?:\s+(?:байдаг|байна|бий))?' + _END
     + r'|(?:манай|миний)\s+(?:хүү|охин|хүүхэд|дүү)\s+(?:\S+\s+){1,3}(?:тоглодог|сонирхдог|явдаг)\s+(?:секц|дугуйлан|клуб)\s+(?:байдаг|байна|бий)' + _END
     + r'|(?:(?:танайд|энд|сургуульд|оюутнууд)\s+)?робо(?:т|кон)(?:ын|ы)?\s+(?:клуб|дугуйлан|тэмцээн(?:д)?)(?:\s+(?:байдаг|байна|бий|оролцдог|оролцож\s+байсан))?' + _END,
     'Секц, дугуйлан байдаг уу?'),
))
# A department asked what it teaches or what it is like: the stored introduction of that department.
DEPARTMENT_ABOUT = re.compile(r'(механик|хими|химийн|барилга|барилгын|цахилгаан|цахилгааны|компьютер|компьютерын|ерөнхий\s+эрдмийн)'
                              r'(?:\s+(?:инженер(?:ийн|ээр|члэл(?:ийн)?)?|ухаан(?:ы)?))?(?:\s+тэнхим(?:ийн)?)?(?:\s+(?:хөтөлбөр|мэргэжил)(?:ийн)?)?\s+'
                              r'(?:(?<=хөтөлбөр\s)(?:гэж|гэдэг(?:\s+нь)?)\s+юу|зорилго(?:\s+нь)?(?:\s+юу)?|ямар\s+мэргэжил|юу\s+(?:сурдаг|заадаг|сургадаг)|юуг\s+заадаг|тухай|талаар|онцлог(?:\s+нь)?(?:\s+юу)?)'
                              r'(?:\s+(?:вэ|бэ|хэлж\s+өгөөч|хэлнэ\s+үү))?')
DEPARTMENT_INTRO = (('механик', 'Механик инженерийн тэнхимийн талаар танилцуулна уу.'),
                    ('хими', 'Химийн инженерийн тэнхимийн талаар танилцуулна уу.'),
                    ('барилг', 'Барилга, дэд бүтцийн инженерийн тэнхимийн талаар танилцуулна уу.'),
                    ('цахилгаан', 'Цахилгаан электроникийн инженерийн тэнхимийн талаар танилцуулна уу.'),
                    ('компьютер', 'Компьютерын ухааны тэнхимийн талаар тайлбарлана уу.'),
                    ('ерөнхий', 'Ерөнхий эрдмийн тэнхимийн талаар танилцуулна уу.'))
# A department head asked by the department's short name: «цахилгааны тэнхимийн эрхлэгч» found nothing (the website
# names it «Цахилгаан электроникийн инженерийн тэнхим»); the other four short names already find their heads (11/26).
# Only before «эрхлэгч»: «Цахилгааны тэнхимийн багш нар» is answered from the tables.
# 12/24: «Цахилгааны инженерийн тэнхимийн эрхлэгч» asked back which department; the programme's own name on the website.
DEPARTMENT_HEAD = re.compile(r'(?<!\w)(?:цахилгаан(?:ы)?(?:[\s,]+электроник(?:ийн)?)?|электроник(?:ийн)?)\s+(?:инженер(?:ийн|члэлийн)?\s+)?(?=тэнхимийн\s+эрхлэгч)', re.I)
DEPARTMENT_HEAD_NAME = 'Цахилгаан электроникийн инженерийн '
# Only the whole word with a case ending, not «дарга нар» or «даргын зөвлөл», and not another school's head
# («ерөнхий боловсролын сургуулийн дарга») — code review.
SCHOOL_HEAD = re.compile(r'(?<!боловсролын\s)(?<!\w)(?:сургуулийн|коллежийн)\s+дарга(тай|д|аас|ыг)?(?!\w)(?!\s+нар)', re.I)
SCHOOL_HEAD_FORMS = {None: 'захирал', 'тай': 'захиралтай', 'д': 'захиралд', 'аас': 'захирлаас', 'ыг': 'захирлыг'}
# A question of one topic word: the question a visitor at the desk means by it.
TOPIC_WORDS = {
    'төлбөр': 'Сургалтын төлбөр хэд вэ?', 'сургалтын төлбөр': 'Сургалтын төлбөр хэд вэ?', 'төлбөр хэд': 'Сургалтын төлбөр хэд вэ?',
    'элсэлт': ADMISSION_QUESTION, 'элсэх': ADMISSION_QUESTION, 'элсэлтийн шаардлага': ADMISSION_QUESTION,
    'элсэлтийн шалгалт': ADMISSION_QUESTION, 'захирал': 'Захирал хэн бэ?', 'хаяг': 'Сургуулийн хаяг хаана вэ?',
    'сургуулийн хаяг': 'Сургуулийн хаяг хаана вэ?', 'утас': 'Сургуулийн холбоо барих мэдээллийг хэлнэ үү.',
    'утасны дугаар': 'Сургуулийн холбоо барих мэдээллийг хэлнэ үү.', 'холбоо барих': 'Сургуулийн холбоо барих мэдээллийг хэлнэ үү.',
    'имэйл': 'Сургуулийн холбоо барих мэдээллийг хэлнэ үү.', 'тэтгэлэг': 'Тэтгэлэг байдаг уу?',
    'дадлага': 'Японы компанид дадлага хийх боломжтой юу?', 'мэргэжил': 'Ямар мэргэжлээр сургадаг вэ?',
    'мэргэжлүүд': 'Ямар мэргэжлээр сургадаг вэ?', 'хөтөлбөр': 'Ямар мэргэжлээр сургадаг вэ?',
    'тэнхим': 'Сургууль хэдэн тэнхимтэй вэ?', 'тэнхимүүд': 'Сургууль хэдэн тэнхимтэй вэ?', 'дотуур байр': 'Дотуур байр байдаг уу?',
    'хоолны газар': 'Сургуульд хоолны газар бий юу?', 'гуанз': 'Сургуульд хоолны газар бий юу?',
    'спорт заал': 'Сургуульд спорт заал бий юу?', 'хичээлийн хуваарь': LESSON_HOURS_QUESTION,
    'цайны цаг': 'Цайны цаг хэзээ вэ?', 'ажлын цаг': 'Сургууль хэдэн цагт ажилладаг вэ?', 'түүх': SCHOOL_HISTORY_QUESTION,
    'сургуулийн түүх': SCHOOL_HISTORY_QUESTION, 'эрхэм зорилго': 'Сургуулийн эрхэм зорилго юу вэ?',
    'карьерын төв': 'Карьерын төв юу хийдэг вэ?', 'оюутны зөвлөл': 'Оюутны зөвлөл юу хийдэг вэ?',
    'бүртгэл': 'Элсэлтийн бүртгэл хэзээ явагддаг вэ?', 'вэбсайт': 'Сургуулийн вэбсайт юу вэ?', 'вэб сайт': 'Сургуулийн вэбсайт юу вэ?',
    'wifi': 'Сургалтын орчин ямар вэ?', 'wi-fi': 'Сургалтын орчин ямар вэ?', 'шмтк': SCHOOL_OVERVIEW_QUESTION,
    'коосэн': SCHOOL_OVERVIEW_QUESTION,
}
# 11/27: «Би элсэлтийн талаар мэдмээр байна» found nothing. A wish to know about a topic word asks the same as the word
# alone; the word is said in the genitive before «талаар / тухай». A wish verb is required: a bare «… талаар» may name
# a website page section (website_sections.py).
ABOUT_WISH = re.compile(
    r'(?:(?:би|надад|та|танаас)\s+)?(?:(?:энэ|танай|манай)\s+)?(?:(?:сургуулийн|коллежийн)\s+)?(?P<topic>.+?)\s+(?:талаар|тухай)\s+'
    r'(?:(?:дэлгэрэнгүй|илүү|сайн)\s+)?(?:мэдээлэл\s+)?(?:'
    r'мэдмээр|мэдэхийг\s+(?:хүсч|хүсэж|хүсээд)|мэдэх\s+гэсэн|асуумаар|асуух\s+гэсэн|асуух\s+юм|сонирхож|сонирхсон|'
    r'авмаар|авах\s+гэсэн|сонсмоор|хэлж\s+өгөөч|хэлж\s+өгнө\s+үү|ярьж\s+өгөөч|тайлбарлаж\s+өгөөч|өгнө\s+үү|өгөөч|хэрэгтэй)'
    r'(?:\s+(?:байна|байгаа|байсан))?(?:\s+(?:юм|аа|л))*(?:\s+(?:уу|юу))?')
# The genitive of the topic words a visitor names before «талаар».
TOPIC_GENITIVE = {
    'элсэлтийн': 'элсэлт', 'төлбөрийн': 'төлбөр', 'сургалтын төлбөрийн': 'сургалтын төлбөр', 'мэргэжлийн': 'мэргэжил',
    'мэргэжлүүдийн': 'мэргэжлүүд', 'хөтөлбөрийн': 'хөтөлбөр', 'тэтгэлгийн': 'тэтгэлэг', 'дадлагын': 'дадлага',
    'дотуур байрны': 'дотуур байр', 'тэнхимийн': 'тэнхим', 'тэнхимүүдийн': 'тэнхимүүд', 'түүхийн': 'түүх',
    'бүртгэлийн': 'бүртгэл', 'элсэлтийн шалгалтын': 'элсэлтийн шалгалт', 'элсэлтийн шаардлагын': 'элсэлтийн шаардлага',
    'карьерын төвийн': 'карьерын төв', 'оюутны зөвлөлийн': 'оюутны зөвлөл', 'хоолны газрын': 'хоолны газар',
    'спорт заалны': 'спорт заал', 'хичээлийн хуваарийн': 'хичээлийн хуваарь', 'эрхэм зорилгын': 'эрхэм зорилго',
}
# 12/24: «Сургуулийн хаяг, ажлын цагийг хэлж өгөөч», «Утас, имэйл, хаяг» — a list of topic words is as many questions.
TOPIC_LIST_END = re.compile(r'\s+(?:(?:нь\s+)?(?:хэд|юу|ямар|хаана)(?:\s+(?:вэ|бэ))?|хэлж\s+өг(?:өөч|нө\s+үү)|хэлнэ\s+үү|хэлээч|өг(?:өөч|нө\s+үү)|'
                            r'мэдмээр\s+байна|мэдэж\s+болох\s+уу|авч\s+болох\s+уу)$')
TOPIC_LIST_SEP = re.compile(r'\s*,\s*(?:бас\s+|мөн\s+)?|\s+(?:ба|болон|мөн|бас)\s+')
# A class named alone («КУ-2 анги», «КУ-2», «КУ-2 ангийн мэдээлэл»): its card.
CLASS_ALONE = re.compile(r'([А-ЯӨҮЁ]{2,3}-\d)(?:\s+анги(?:йн(?:\s+(?:тухай|талаар|мэдээлэл))?)?)?')
# «<алба/өрөө> байна уу», «… бий юу», «… байдаг уу»: whether an office exists is answered by where it is.
EXISTS_ASK = re.compile(r'(?:(?:танай|манай|энэ)\s+)?(?:сургуульд\s+|сургууль\s+дээр\s+|энд\s+)?(.+?)\s+(?:байна|байдаг|бий)\s+(?:уу|юу)')
# «гадаад харилцааны алба хаана байдаг вэ»: the office the table names «Гадаад харилцаа, карьер хөгжлийн төв».
FOREIGN_OFFICE = re.compile(r'гадаад\s+харилцаа(?:ны)?(?:\s+(?:алба|төв|хэлтэс))?\s+хаана(?:\s+(?:байдаг|байна|байрладаг))?'
                            r'(?:\s+(?:вэ|бэ))?')
BARE_ROOM = re.compile(r'([a-zа-яөүё]?\d{1,4}[a-zа-яөүё]?)\s+(?:өрөө\s+)?(?:хаана|хэддүгээр\s+давхарт)(?:\s+(?:байдаг|байна|вэ|бэ))*')

# 12/21 (board names-1..4, 11): a room code said without the word «өрөө» — «лабтор 613 хаана байдаг вэ», «613 лаб юу вэ», «103А юу
# байдаг вэ?», «В6 хаана байдаг вэ», «Багш нарын өрөө 604 хэнийх вэ» — asks what the table's room card says. The code must be a
# recorded room, so a number in another question («2 сар хэд вэ») is never read as a room.
_ROOM_WORD = r'(?:лаб\w*|кабинет\w*|өрөө\w*|тоот\w*|анги\w*)'
# 12/24: the code alone («406 тоот», «406», «406 тоот өрөө»): a recorded room, so its card.
ROOM_ALONE = re.compile(r'([a-zа-яөүё]?\d{3,4}[a-zа-яөүё]?|[a-zа-яөүё]\d{1,2}[a-zа-яөүё]?)(?:\s+(?:тоот|өрөө|тоот\s+өрөө|кабинет))?')
ROOM_CODE_ASK = re.compile(
    r'(?:(?:багш\s+нарын|багшийн)\s+)?(?:' + _ROOM_WORD + r'\s+)?(?P<code>[a-zа-яөүё]?\d{1,4}[a-zа-яөүё]?)(?:\s+' + _ROOM_WORD + r')?\s+'
    r'(?:(?P<where>(?:хаана|хэддүгээр\s+давхарт)(?:\s+(?:байдаг|байна|вэ|бэ))*)'
    r'|(?P<what>(?:юу|ямар\s+өрөө)(?:\s+(?:байдаг|байна))?(?:\s+(?:вэ|бэ))?|гэж\s+юу(?:\s+(?:вэ|бэ))?)'
    r'|(?P<who>хэнийх(?:\s+(?:вэ|бэ))?|хэний\s+өрөө(?:\s+(?:вэ|бэ))?|хэн\s+(?:суудаг|байдаг|ажилладаг)(?:\s+(?:вэ|бэ))?))')
# «Сургалтын албаны хаяг?»: an office's address is where it is.
OFFICE_ADDRESS = re.compile(r'(.+?)\s+хаяг(?:ийг|ийн)?(?:\s+нь)?(?:\s+(?:хэд|юу|хаана))?(?:\s+(?:вэ|бэ))?')
# «Ресепшн дээр хэн байдаг вэ»: who holds the post.
POST_AT = re.compile(r'(.{2,40}?)\s+дээр\s+хэн\s+(?:байдаг|суудаг|ажилладаг|байна|байгаа)(?:\s+(?:вэ|бэ))?')
# «IT лаборатори»: the computer lab.
IT_PLACE = re.compile(r'(?<![\w-])(?:it|ит|ай\s*ти)\s+(?=(?:лаб\w*|кабинет\w*|өрөө\w*)(?!\w))', re.I)

# Typing without vowels («сургалтын тлбр хэд вэ», «элслт хзэ вэ»): a word of consonants alone is read as the one known
# word with the same consonants. The first letter stays (a word may begin with a vowel: «элслт»); «й», «ь», «ъ» count as
# vowels (people drop «й» too: «бдг»). Only Cyrillic lower-case words of three letters or more; an upper-case word is an
# abbreviation («ШМТК»); a skeleton two known words share is left as typed.
VOWELS = set('аэиоуөүеёюяыйьъ')
KNOWN_WORDS = ('төлбөр төлбөрийн төлбөрөө сургалтын сургууль сургуулийн сургуульд элсэлт элсэлтийн элсэх элсэхэд бүртгэл '
               'бүртгэлийн хураамж хураамжийн шалгалт шалгалтын мэргэжил мэргэжлийн тэнхим тэнхимийн багш багшийн өрөө '
               'өрөөнд давхар давхарт хичээл хичээлийн хуваарь хуваарийн хаана хэзээ хэдэн байдаг байна байгаа байрладаг '
               'ажилладаг захирал захирлын номын сан алба албаны оюутан оюутны тэтгэлэг дадлага хаяг утас утасны имэйл '
               'цаг цагт эхэлдэг дуусдаг маргааш өнөөдөр уулзах ямар юу хоол хоолны дотуур байр түүх холбоо барих '
               'лаборатори ангийн курс курст анги шмтк коосэн').split()


def skeleton(word):
    """«төлбөр» -> «тлбр», «элсэлт» -> «элслт», «байдаг» -> «бдг»."""
    return word[:1] + ''.join(letter for letter in word[1:] if letter not in VOWELS)


class QuestionPlanner:
    def __init__(self, *, enabled=False, split_compound=False, class_groups=False, staff_names=False,
                 groups=None, given_names=None, topic_keywords=(), offices=(), staff=(), class_names=(), rooms=(),
                 posts=None, roles=None, phrases=(), compound_names=(), class_lesson=None):
        self.enabled = enabled is True
        # 12/21: two-word phrases of the tables («сэтгэл зүйч»), a visitor may write joined («сэтгэлзүйч»); a given name of two
        # parts joined by a hyphen («Номин-Эрдэнэ»), written apart («номин эрдэнэ»).
        self.joined = {}
        for phrase in phrases:
            words = re.findall(r'[а-яөүё]+', str(phrase).casefold())
            for first, second in zip(words, words[1:]):
                if len(first) >= 3 and len(second) >= 3 and len(first + second) >= 8:
                    self.joined.setdefault(first + second, first + ' ' + second)
        self.compound_names = {re.sub(r'-', ' ', str(name)).casefold(): str(name) for name in compound_names}
        # 12/08: «Захирал хэн бэ?» then «Туслах нь хэн бэ?» — each person's recorded post («б.сэлмаа» -> post), and the
        # assistant posts that are not teaching posts («Захирлын туслах»).
        self.roles = {re.sub(r'\s+', '', str(name).casefold()): str(role) for name, role in dict(roles or {}).items() if role}
        self.assistants = sorted({role for role in self.roles.values()
                                  if re.search(r'(?<!\w)туслах(?!\w)', role, re.I) and not re.search(r'багш', role, re.I)})
        # 11/26 (7): the tables' reader of a post said instead of a name («захирал маргааш 10 цагт завтай юу»).
        self.posts = posts if callable(posts) else None
        # 12/24: the tables' reader of one lesson of one class. «КУ-2 физик 2 хаана ордог вэ» was reworded into the class's own
        # room, «КУ-2 англи хэлний багш хэн бэ» into its class teacher.
        self.class_lesson = class_lesson if callable(class_lesson) else None
        self.split_compound = self.enabled and split_compound is True
        self.class_groups = self.enabled and class_groups is True
        self.staff_names = self.enabled and staff_names is True
        self.groups = dict(groups or {})            # (department stem, course) -> group code
        self.given_names = dict(given_names or {})  # given name (casefold) -> full "Б.Сэлмаа"
        self.topic_keywords = tuple(keyword.casefold() for keyword in topic_keywords)
        self.offices = tuple(offices)                # service names in the reception rooms table
        # "б.сэлмаа" -> the table's own spelling, so the rewrite matches the reception lookup.
        self.staff = {re.sub(r'\s+', '', name.casefold()): name.strip() for name in staff}
        self.class_names = frozenset(class_names)    # every class group code in the table
        self.rooms = {str(name).casefold(): str(name) for name in rooms}   # room numbers: a bare «604 хаана вэ»
        # Known words for typing without vowels: the fixed list, the topics' keywords and the offices' names.
        known = set(KNOWN_WORDS) | {word for phrase in self.topic_keywords + tuple(name.casefold() for name in self.offices)
                                     for word in re.findall(r'[а-яөүё]+', phrase)}
        shapes = {}
        for word in known:
            if len(skeleton(word)) >= 3:
                shapes.setdefault(skeleton(word), set()).add(word)
        self.known_words = frozenset(known)
        # Words sharing a skeleton read as the shortest when it begins all the others («төлбөр» / «төлбөрөө»).
        self.vowelless = {shape: min(words, key=len) for shape, words in shapes.items()
                          if all(word.startswith(min(words, key=len)) for word in words)}

    @classmethod
    def from_config(cls, root, reception=None):
        root = Path(root)
        try:
            config = json.loads((root / CONFIG_PATH).read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            return cls()
        if config.get('schema_version') != 1 or config.get('enabled') is not True:
            return cls()
        tables = getattr(reception, 'tables', None) if getattr(reception, 'enabled', False) else None
        groups, names, offices, staff, class_names, rooms, roles = {}, {}, [], [], [], [], {}
        phrases, compound = [], set()
        if tables is not None:
            seen = {}
            for group in tables.classes:
                department = (group.department or '').strip()
                if not department or not str(group.course).strip().isdigit():
                    continue
                key = (_stem(department.split()[0]), str(group.course).strip())
                seen.setdefault(key, set()).add(group.group)
            groups = {key: next(iter(values)) for key, values in seen.items() if len(values) == 1}
            owners = {}
            for full in [person.name for person in tables.staff] + [group.teacher for group in tables.classes]:
                match = re.fullmatch(r'\s*([А-ЯӨҮЁ])\.\s*([А-ЯӨҮЁа-яөүё-]{3,})\s*', full or '')
                if match:
                    owners.setdefault(match[2].casefold(), set()).add(match[1] + '.' + match[2])
            names = {given: next(iter(fulls)) for given, fulls in owners.items() if len(fulls) == 1}
            offices = [service.name for room in tables.rooms for service in room.services]
            staff = [person.name for person in tables.staff]
            roles = {person.name: person.role for person in tables.staff if person.name and person.role}
            class_names = [group.group for group in tables.classes]
            rooms = [room.name for room in tables.rooms]
            phrases = ([part for room in tables.rooms for part in re.split(r'[/,]', room.purpose or '')]
                       + [room.department for room in tables.rooms] + [person.department for person in tables.staff]
                       + [person.role for person in tables.staff] + offices)
            for person in tables.staff:
                hyphen = re.fullmatch(r'\s*[А-ЯӨҮЁ]\.\s*([А-ЯӨҮЁ][а-яөүё]+-[А-ЯӨҮЁ][а-яөүё]+)\s*', person.name or '')
                if hyphen:
                    compound.add(hyphen[1])
        keywords = []
        try:
            domains = json.loads((root / 'config/knowledge-domains.json').read_text(encoding='utf-8'))['domains']
            keywords = [word for domain in domains.values() for word in domain.get('keywords', [])]
        except (OSError, ValueError, KeyError, AttributeError):
            pass
        return cls(enabled=True, split_compound=config.get('split_compound'), class_groups=config.get('class_groups'),
                   staff_names=config.get('staff_names'), groups=groups, given_names=names, topic_keywords=keywords,
                   offices=offices, staff=staff, class_names=class_names, rooms=rooms,
                   posts=getattr(reception, 'post_question', None) if tables is not None else None, roles=roles,
                   class_lesson=getattr(reception, '_class_subject', None) if tables is not None else None,
                   phrases=phrases, compound_names=sorted(compound))

    # -- rules ---------------------------------------------------------------
    @staticmethod
    def _unpunctuated(sentence):
        """«сургуульд яаж орох вэ хэддүгээр ангиас орох боломжтой вэ» -> two questions (11/26): speech and quick
        typing leave the question marks out. A cut after a question particle only when a second question follows:
        after «вэ / бэ» three words, or two with a question word; after «уу / үү» a question word before the last
        word («хувийн уу улсын уу», «бэлнээр төлөх үү дансаар шилжүүлэх үү» are one either-or question). A tail
        («… вэ мэдэх үү», «… вэ гэвэл …», «… уу үгүй юу») is no second question (code review 11/26)."""
        # «хэдэн оюутантай хэдэн багштай вэ» (12/26): two counts of one thing.
        counts = re.fullmatch(r'(.*?)(?<!\w)((?:хэдэн|хичнээн)\s+[\w-]+(?:тай|тэй|той))\s*,?\s+((?:хэдэн|хичнээн)\s+[\w-]+(?:тай|тэй|той)(?:\s+(?:вэ|бэ|юм))*)[.!]*', sentence, re.I)
        if counts:
            before = counts[1].strip()
            whole = re.search(r'(?<!\w)(?:үү|уу|вэ|бэ|юу)$', before, re.I)
            return ([before] if whole else []) + [(before + ' ' if before and not whole else '') + counts[2] + ' вэ',
                                                  (before + ' ' if before and not whole else '') + counts[3]]
        words = sentence.split()
        # «… очиж болох вэ хаана байдаг юм», «… уулзах хэрэгтэй юу хаана суудаг»: the last question without a particle.
        open_end = (words[-1].casefold().strip('.!') == 'юм' or VERB_END.search(words[-1].casefold().strip('.!'))) and any(
            WH_WORD.fullmatch(word.casefold().strip('.!,')) for word in words[-4:-1]) if words else False
        if len(words) < 5 or words[-1].casefold().strip('.!') not in ('вэ', 'бэ', 'уу', 'үү', 'юу', 'юү') and not open_end:
            return [sentence]
        pieces, current = [], []
        for index, word in enumerate(words):
            current.append(word)
            rest = words[index + 1:]
            particle = word.casefold().rstrip('.!')
            # «… завтай юу ямар хичээл заадаг вэ» (11/28 (2) sweep): «юу» after «-тай / -гүй» asks yes or no.
            yes_no = particle == 'юу' and len(current) >= 2 and re.search(r'(?:тай|тэй|той|гүй)$', current[-2].casefold())
            if (particle not in ('вэ', 'бэ', 'уу', 'үү') and not yes_no) or len(current) < 2 or len(rest) < 2:
                continue
            if rest[0].casefold().strip('.!,') in NO_SECOND_QUESTION:
                continue
            asks = any(WH_WORD.fullmatch(other.casefold().strip('.!,')) for other in rest[:-1])
            if asks or (particle in ('вэ', 'бэ') and len(rest) >= 3):
                pieces.append(' '.join(current).rstrip('.!'))
                current = []
        if current:
            pieces.append(' '.join(current))
        return pieces

    # Two or three recorded things and one question: each is asked on its own (12/25 review: the second was dropped in
    # silence, or neither was found).
    _AND = r'\s*(?:,|(?<=\s)(?:болон|ба|бас|мөн)(?=\s))\s*'
    _UNIT = r'(?:компь?ютер|механик|барилг|цахилгаан|хими|ерөнхий\s+эрдм)\w*(?:\s+(?:ухаан|инженер|электроник|дэд|бүтц|технологи)\w*)*'
    _TWO_UNITS = re.compile(r'(?P<a>' + _UNIT + r')(?:\s+тэнхим\w*)?(?:\s+эрхлэгч)?' + _AND + r'(?P<b>' + _UNIT + r')\s+тэнхим(?P<tail>\w*\s+\S.*)', re.I)
    _TWO_CLASSES = re.compile(r'(?P<codes>[А-ЯӨҮЁа-яөүё]{2}\s?-?\s?\d(?:(?:' + _AND + r'|\s+)[А-ЯӨҮЁа-яөүё]{2}\s?-?\s?\d){1,2})(?:\s+(?:хоёр|гурав|хоёрын|гурван))?'
                              r'(?P<tail>\s+анги(?:ийн|йн|уд|удын)?\s+(?:багш|хуваарь|хаана|хэд|ямар|өнөөдөр|маргааш|даваа|мягмар|лхагва|пүрэв|баасан).*)', re.I)
    _DESK_ASK = re.compile(r'(?:өрөө\s+)?(?:нь\s+)?(?:хаана|хэд(?:дүгээр|эн)\s+(?:давхарт|тоотод)|хэд(?:эн\s+цаг(?:т|аас)|ээс)\s+(?:ажилла|нээ|хаа)\w*)', re.I)

    def _thing(self, words):
        """An office, post or room of the desk the words name («эмчийн өрөө», «захирал»), or None."""
        bare = re.sub(r'(?:\s+өрөө|\s+алба)?\s*$', '', words.strip(), flags=re.I).casefold()
        for office in self.offices:
            if office and re.fullmatch(re.escape(re.sub(r'\s+алба$', '', office.casefold())) + r'(?:ийн|ын|ны|ний|гийн)?', bare):
                return office
        known = re.fullmatch(r'(эмч|захир(?:ал|лын)|нягтлан(?:\s+бодогч)?|номын\s+сан|ресепшн|сэтгэл\s*зүйч|гуанз|санхүү(?:гийн)?|сургалтын|оюутны)(?:ийн|ын|гийн)?', bare)
        return words.strip() if known else None

    def _together(self, sentence):
        """«Компьютерын болон механикийн тэнхимийн эрхлэгч хэн бэ», «Номын сан болон эмч хаана вэ», «КУ-2 КУ-3 ангийн багш
        хэн бэ», «номын сан хаана вэ бас эмчийн өрөө»: a question for each recorded thing, or None."""
        text = sentence.strip()
        both = self._TWO_UNITS.fullmatch(text)
        if both and both['a'].casefold()[:5] != both['b'].casefold()[:5]:
            return [name + ' тэнхим' + both['tail'] for name in (both['a'], both['b'])]
        both = self._TWO_CLASSES.fullmatch(text)
        if both:
            codes = [code.group(1).upper() + '-' + code.group(2) for code in re.finditer(r'([А-ЯӨҮЁа-яөүё]{2})\s?-?\s?(\d)', both['codes'])]
            known = self.class_names or set(self.groups.values())
            if codes and all(code in known for code in codes) and len(set(codes)) == len(codes):
                tail = re.sub(r'^\s+анги(?:уд|удын)?(?=\s)', lambda one: ' ангийн' if one.group().endswith('ын') else ' анги', both['tail'])
                return [code + tail for code in codes]
        pieces = [piece for piece in re.split(r'\s+(?:бас|тэгээд|мөн)\s+', text) if piece.strip()]
        if 1 < len(pieces) <= MAX_PARTS:
            heads = [re.split(r'\s+(?=(?:хаана|хэд|хэзээ|ямар|хэн)\w*(?!\w))', piece, maxsplit=1) for piece in pieces]
            if all(self._thing(head[0]) for head in heads) and (len(heads[0]) > 1 or len(heads[-1]) > 1):
                # «… бас эмчийн өрөө»: a thing said without its own question word is asked where it is.
                return [piece if len(head) > 1 else piece.rstrip(' .!') + ' хаана байдаг вэ' for piece, head in zip(pieces, heads)]
        pair = re.fullmatch(r'(?P<a>\S.{1,40}?)\s+(?:болон|ба)\s+(?P<b>\S.{1,40}?)\s+(?P<ask>(?:хаана|хэд)\w*(?:\s+.*)?)', text, re.I)
        if pair and self._DESK_ASK.match(pair['ask']) and self._thing(pair['a']) and self._thing(pair['b']):
            return [pair['a'] + ' ' + pair['ask'], pair['b'] + ' ' + pair['ask']]
        return None

    def _split(self, query):
        sentences = [part for s in re.split(r'[?？;]+', query) if s.strip() for piece in self._unpunctuated(s.strip())
                     for part in (self._together(piece) or [re.sub(r'^(?:бас|тэгээд|мөн)\s+(?=\S+\s+\S)', '', piece, flags=re.I)])]
        parts = []
        for sentence in sentences:
            pieces = [p.strip() for p in re.split(r',\s*', sentence) if p.strip()]
            # «…, бас цайны газар байна уу»
            pieces = pieces[:1] + [re.sub(r'^(?:бас|мөн)\s+(?=\S+\s+\S+\s+\S)', '', piece, flags=re.I) for piece in pieces[1:]]
            if not pieces:
                continue      # «… вэ?,»: a comma alone after the question mark (12/09 code review #3: the connection dropped)
            listed = self._office_list(pieces)
            if listed:
                parts += listed
                continue
            current = pieces[0]
            for piece in pieces[1:]:
                # «…, бүгдийг нь», «…, дэлгэрэнгүй нь» says how to answer, it asks nothing new (12/25).
                ends_ny = (re.search(r'(?<!\w)нь\s*$', piece, re.I) and len(piece.split()) <= 3
                           and not re.match(r'(?:бүгд|бүх|дэлгэрэнгүй|товч|нэг\s*бүр|тус\s+бүр|яг)', piece, re.I))
                if QUESTION_WORD.search(current) and (QUESTION_WORD.search(piece) or ends_ny):
                    parts.append(current)
                    current = piece
                else:
                    current += ', ' + piece
            parts.append(current)
        if len(parts) < 2 or len(parts) > MAX_PARTS:
            # A comma or semicolon left after the question mark is no part of the question: «Захирал хэн бэ?,» is read
            # as «Захирал хэн бэ?» (12/09 code review #3).
            whole = query.strip()
            return [re.sub(r'(?<=[?？])[\s,;]+$', '', whole) or whole]
        return [part + '?' for part in parts]

    def _office_list(self, pieces):
        """«Номын сан, сургалтын албаны өрөө хэддүгээр давхарт байдаг вэ» -> one where-question per recorded office
        («Номын сан хэддүгээр давхарт байдаг вэ», «Сургалтын алба хэддүгээр давхарт байдаг вэ»); None otherwise. 12/09 code
        review #4: such a question found no room under the joined name. Every piece before the last must be a recorded
        office as it is («Дотоод хяналт, чанарын алба» is one office with a comma and stays as asked)."""
        names = sorted({name for name in self.offices if name}, key=len, reverse=True)
        if len(pieces) < 2 or not names:
            return None
        heads = [next((name for name in names if piece.casefold() == name.casefold()), None) for piece in pieces[:-1]]
        last = pieces[-1]
        name = next((name for name in names if last.casefold().startswith(name.casefold())), None)
        if not all(heads) or name is None:
            return None
        ask = re.sub(r'^(?:гийн|ийн|ын|ны|ний|ий)?\s+(?:өрөө\s+)?', '', last[len(name):]).strip()
        if not re.match(r'(?:хаана|хэддүгээр\s+давхарт|хэдэн\s+давхарт)(?!\w)', ask, re.I):
            return None
        return [head + ' ' + ask for head in heads] + [name + ' ' + ask]

    @staticmethod
    def _distribute(parts):
        """«X-д хэдэн оюутан, хэдэн багш оролцсон бэ?» asks two counts under one predicate: each
        part gets the shared subject (from the first) and predicate (from the last), 11/17 (5)."""
        texts = [part.rstrip('?？').strip() for part in parts]
        tail = PARALLEL_TAIL.match(texts[-1])
        heads = [PARALLEL_HEAD.match(text) for text in texts[:-1]]
        # A head must end in the asked noun («хэдэн оюутан»), not a verb or a particle: «Төлбөр
        # ямар байна?» is already a whole question (review 11/17 (5)).
        if (not tail or not all(heads) or not heads[0].group('subject').strip()
                or any(head.group('ask').split()[-1].casefold() in PARTICLES
                       or VERB_END.search(head.group('ask').split()[-1].casefold()) for head in heads)):
            return parts
        subject, predicate = heads[0].group('subject').strip(), tail.group('predicate').strip()
        return ([(head.group('subject').strip() or subject) + ' ' + head.group('ask') + ' ' + predicate + '?'
                 for head in heads] + [subject + ' ' + tail.group('ask') + ' ' + predicate + '?'])

    def _has_topic(self, text):
        words = [w for w in _words(text) if w not in FUNCTION_WORDS]
        if not words:
            return False
        lowered = text.casefold()
        if any(keyword in lowered for keyword in self.topic_keywords):
            return True
        # 12/09: a recorded office is a topic of its own — «Номын сан хаана байдаг вэ? Сургалтын алба хаана байдаг вэ?» asked
        # the second part as «Номын сан Сургалтын алба хаана …» and got the library twice.
        if any(re.search(r'(?<!\w)' + re.escape(office.casefold()) + r'\w{0,4}(?!\w)', lowered) for office in self.offices if office):
            return True
        return bool(re.search(r'[А-ЯӨҮЁA-Z]{2}-\d', text))

    @staticmethod
    def _subject(part):
        match = QUESTION_WORD.search(part)
        subject = part[:match.start()].strip(' ,') if match else ''
        # «Дотуур байр байдаг уу, хэдэн төгрөг вэ» (11/28 (3)): «байдаг» is no part of the thing asked about.
        # 12/15: a habitual verb at the end («Номын сан ажилладаг уу», «оюутныг хэрхэн үнэлдэг вэ») is no part of it either.
        return re.sub(r'(?:\s+(?:байдаг|байна|байгаа|бий|байх|болох|болдог|нь|\w{3,}(?:даг|дэг|дог|дөг)))+$', '', subject,
                      flags=re.I).strip(' ,')

    def _person(self, text):
        """The teacher or staff member a part names («Н.Соронзонболд багш»), or None."""
        coded = self._class_code(text)[0]
        group = GROUP.search(coded)
        if group and re.match(r'\s+ангийн\s+багш', coded[group.end():]):
            return group.group(1) + ' ангийн багш'          # «КУ-2 ангийн багш хэн бэ? Хаана суудаг вэ? Имэйл нь?»
        named = self._named(coded)
        if named is None and not group:
            # «Уянга багш гэж хэн бэ?» — two staff share the name: the follow-up keeps it, and the tables ask which one
            # (11/28 (2) sweep: the follow-up lost the person and was asked about nobody).
            for match in re.finditer(r'(?<![\w.])([А-ЯӨҮЁа-яөүё][а-яөүё-]{2,})(?:\s+' + NAME_PARTICLE + r')?(?=\s+багш)', coded, re.I):
                given = match.group(1).casefold()
                if sum(1 for full in self.staff.values() if full.split('.', 1)[-1].casefold() == given) > 1:
                    return given[:1].upper() + given[1:] + ' багш'
        return named if named and named.endswith(' багш') and not group else None

    def _inherit(self, parts, seed=None):
        """Later parts that name nobody take the person or thing named before. ``seed``: the visitor's previous
        question — 11/28 (2), the user's test: «Соронзонболд багш гэж хэн бэ?» then «2 дахь өдөр 11 цагийн үед уулзвал
        өрөөндөө байх уу, өрөө нь хаана байдаг вэ, бусад багш нар нь хэн бэ» lost the teacher, because only a short
        whole follow-up took the previous question's person; now every part of a longer one does."""
        result = [seed] if seed else [parts[0]]
        for part in (parts if seed else parts[1:]):
            # 11/25 (the user's example): «… соронзонболд багш чинь хэн бэ? Хэдэн давхарт байдаг вэ? Яаж уулзах
            # вэ?» — a sentence about a room, a meeting, an e-mail or lessons that names nobody is about the
            # person an earlier sentence named, also when two sentences stand between them.
            # 12/08 (12/03 weak answers): «Барилгын 2-р курсийн ангийн багш хэн бэ? Уулзах гэсэн юм, хаана суудаг вэ?» —
            # the class is said by department and course, so its code (БИ-2) is read before looking for the person.
            person = next((found for found in (self._person(self._class_group(self._class_code(earlier)[0])[0])
                                               for earlier in reversed(result)) if found), None)
            bare = strip_context_clause(part).strip()
            if person and not person.endswith(' ангийн багш') and self._named(bare) is None and COLLEAGUES.match(bare):
                result.append(person[:-len(' багш')] + ' багшийн тэнхимийн бусад багш нар хэн бэ?')
                continue
            bare = PRONOUN_LEAD.sub('', bare)
            if person and self._named(bare) is None and (PERSON_FOLLOWUP.match(bare) or TIMED_FOLLOWUP.match(bare)):
                if person.endswith(' ангийн багш'):
                    # The class teacher's own room or e-mail, in the wordings the tables read.
                    mail = re.match(r'(?:нь\s+)?(?:и-?мэйл|имэйл|мэйл|цахим|утас|(?:яаж|хэрхэн)\s+холбогд|холбоо\s+бар)', bare, re.I)
                    result.append(person + ('ийн имэйл?' if mail else 'ийн өрөө хаана вэ?'))
                else:
                    result.append(person + ' ' + bare[:1].lower() + bare[1:])
                continue
            earlier = ' '.join(result).casefold()
            if re.search(r'(?<!\w)япон', earlier) and not re.search(r'(?<!\w)япон', part.casefold()):
                part = re.sub(r'(?<!\w)тийшээ(?!\w)', 'Япон руу', part, flags=re.I)       # «…, оюутан тийшээ явж болдог уу»
            post = re.search(r'(?<!\w)((?:дэд\s+)?захирал|эмч|нягтлан|сэтгэл\s+зүйч|номын\s+санч)(?:тай|тэй|той)?(?!\w)', earlier)
            if post and not person and re.fullmatch(r'(?:тэр\s+)?хаана(?:\s+(?:суудаг|байдаг|байна|юм|вэ|бэ))*\s*[?？.!]*', part.strip(), re.I):
                result.append(post.group(1).capitalize() + ' хаана байдаг вэ?')     # «захиралтай уулзах хэрэгтэй юу хаана суудаг»
                continue
            if re.fullmatch(r'(?:тэр\s+|энэ\s+)?хаана(?:\s+(?:байдаг|байрладаг|байна|юм|вэ|бэ))*\s*[?？.!]*', part.strip(), re.I) \
                    and re.search(r'(?<!\w)(?:сургуул(?:ь|иар|ийг|ийнхаа|ьд|ьтай)|коллеж)\w*\s+(?:дээр\s+|руу\s+|рүү\s+)?(?:\S+\s+){0,2}?(?:явж|үзм|үзэж|үзэх|оч|ирж|ирэх|ирм|зочл|танилц)', earlier) and not person:
                result.append('Сургууль хаана байдаг вэ?')      # «танай сургуулиар явж үзмээр байна … хаана байдаг юм»
                continue
            if self._named(bare) is None and (PERSON_FOLLOWUP.match(bare) or TIMED_FOLLOWUP.match(bare)):
                # The same after a post or an office («Захирал хэн бэ? Хэдэн давхарт суудаг вэ?»): the follow-up
                # rule reads it against the latest earlier sentence that has a subject.
                anchor = next((earlier for earlier in reversed(result)
                               if self._named(earlier) or self._subject(earlier)), None)
                # «Хэдэн давхарт суудаг вэ?» after a post asks where its holder sits.
                asked = ('хаана суудаг вэ?' if re.match(r'(?:нь\s+)?(?:хэдэн|хэддүгээр|аль|ямар)\s+(?:давхар|өрөө|тоот)', bare, re.I)
                         else bare)
                followup = self._followup(asked, anchor) if anchor else None
                if followup:
                    result.append(followup['rewritten'])
                    continue
            # «…хэн бэ? Уулзах гэсэн юм, хаана суудаг вэ?» (11/23, check set Q32): the reason before a place question is no
            # topic of its own; without it the part asks where the person before is.
            part = strip_context_clause(part)
            own = EXISTS_ASK.fullmatch(part.strip(' ?？.!'))
            if own and len(own.group(1).split()) <= 3 and not re.search(r'(?<!\w)(?:нь|тэнд|тэр)(?!\w)', part.casefold()) \
                    or re.fullmatch(r'(?:хэдэн|хичнээн)\s+(?:оюутан|багш|ажилтан|тэнхим|лаборатори)\w*(?:тай|тэй|той)(?:\s+(?:вэ|бэ|юм))*\s*[?？.!]*', part.strip(), re.I):
                result.append(part)             # «…, цайны газар байна уу», «… хэдэн багштай вэ»: a thing of its own
                continue
            subject = self._subject(result[-1])
            if NOT_A_SUBJECT.search(subject):
                subject = ''
            if (re.fullmatch(r'(?:сургалтын\s+)?төлбөр(?:\s+нь)?\s+(?:хэд|хэдэн\s+төгрөг)(?:\s+(?:вэ|бэ|юм))?\s*[?？.!]*', part.strip(), re.I)
                    and re.search(r'(?<!\w)(?:сурсн?аар|сурвал|сурахад|сурах|элсвэл|орвол)(?!\w)', subject, re.I)):
                # «энд сурснаар ямар давуу талтай вэ, төлбөр нь хэд вэ» (the user's own question): the school's fee.
                result.append('Сургалтын төлбөр хэд вэ?')
                continue
            possessive = re.search(r'(?<!\w)нь(?!\w)', part.casefold())
            if (seed and len(result) == 1) or not subject:
                # The thing named before — the previous question or an earlier part — for a part with no subject of its
                # own: «Номын сан хаана байдаг вэ?» then «Хэдэн цагт ажилладаг вэ, хэн ажилладаг вэ» (11/28 (2) sweep:
                # the school's hours and a website search). The follow-up rule keeps its guards (a name, a topic, a
                # room number or the school of its own is a new question).
                anchor = next((earlier for earlier in reversed(result) if self._named(earlier)
                               or (self._subject(earlier) and not NOT_A_SUBJECT.search(self._subject(earlier)))), None)
                followup = (self._followup(part, anchor, max_words=10)
                            if anchor is not None and (possessive or not self._has_topic(part)) else None)
                if followup:
                    result.append(followup['rewritten'])
                    continue
                if seed and len(result) == 1:
                    result.append(part)        # «Сургуулийн хаяг хаана вэ» after a teacher is a question of its own
                    continue
            if (subject and not possessive and re.search(r'(?<!\w)(?:цай|үдийн|завсарлага|хичээл)', part.casefold())
                    and self._everyday(part, sentences_only=True) is not None):
                result.append(part)         # «…, цайны цаг хэзээ вэ» is a whole question of the school's day (12/25)
                continue
            if subject and (possessive or not self._has_topic(part)):
                # «Захирал хэн бэ, өрөө нь хаана вэ?» (round 20): the later part as a follow-up of the one before
                # («Захирал хаана вэ?»), as when it is asked on its own; one with a topic of its own («…, багш
                # нар хэн бэ?») stays as asked (review).
                followup = self._followup(part, result[-1])
                if followup:
                    result.append(followup['rewritten'])
                    continue
                subject_words = subject.split()
                first = part.split()[0].casefold() if part.split() else ''
                if subject_words and first[:4] == subject_words[-1].casefold()[:4]:
                    subject_words = subject_words[:-1]     # "КУ-2 анги" + "ангийн багш" -> "КУ-2 ангийн багш"
                part = ' '.join(subject_words + [part])
            result.append(part)
        return result[1:] if seed else result

    def _class_group(self, text):
        course = COURSE.search(text)
        # «Механик инженерт 2-р курст шилжин орвол …» asks about the transfer into the 2nd year, an
        # admission question, not class МИ-2 (round 10: W04-A06 lost its stored answer).
        if not course or re.search(r'шилж|элс', text, re.I):
            return text, None
        before = text[:course.start()]
        tokens = list(re.finditer(r'[А-ЯӨҮЁа-яөүё]+', before))
        for token in reversed(tokens[-4:]):
            group = self.groups.get((_stem(token.group()), course.group(1)))
            if group:
                rest = text[course.end():]
                label = group if re.match(r'\s*анги', rest, re.I) else group + ' анги'
                return text[:token.start()] + label + rest, dict(rule='class_group', text=text[token.start():course.end()],
                                                               value=group)
        # «2-р курсийн механик анги»: the programme said after the year (1/2).
        after = re.match(r'\s+([А-ЯӨҮЁа-яөүё]+)(?:\s+(?:инженер\w*|ухаан\w*|тэнхим\w*))*(?=\s+анги)', text[course.end():])
        group = self.groups.get((_stem(after.group(1)), course.group(1))) if after else None
        if group:
            return text[:course.start()] + group + text[course.end() + after.end():], dict(
                rule='class_group', text=text[course.start():course.end() + after.end()], value=group)
        return text, None

    def _known_group(self, text):
        match = GROUP.search(text)
        known = self.class_names or set(self.groups.values())
        return match.group(1) if match and match.group(1) in known else None

    def _class_contact(self, text):
        group = self._known_group(text)
        # 11/30, the user: «тэдэнтэй яаж холбогдох вэ манай хүүхэд КУ 2 ангид сурдаг юмаа» — «them» about a child's
        # class asks for the people of that class, the class teacher first, as «багштай нь» does.
        people = re.search(r'багш|(?<!\w)(?:тэд(?:эн)?|түүн)(?:тэй|д)(?!\w)', text, re.I)
        if not group or not people or not (CONTACT.search(text) or PHONE.search(text)):
            return text, None
        # A phone question keeps its own wording: the reply says phones are not shown, then gives
        # the school e-mail, as the reception desk does.
        canonical = group + (' ангийн багшийн утас?' if PHONE.search(text) else ' ангийн багшийн имэйл?')
        return canonical, dict(rule='closed_wording', text=text, value=canonical)

    def _class_meet(self, text):
        """«МИ-3 ангийн багштай уулзмаар байна» (11/30): a wish to meet a recorded class's teacher, said without a
        question, takes the meeting wording the desk's lookup reads."""
        group = self._known_group(text)
        if (not group or CONTACT.search(text) or PHONE.search(text)
                or not re.search(r'(?:ангийн\s+багш(?:тай|тэй)|(?<!\w)тэд(?:эн)?тэй|(?<!\w)түүнтэй)\s+(?:\w+\s+)?уулз\w*(?:маар|моор|ах\s+(?:вэ|гэсэн))', text, re.I)):
            return text, None
        canonical = group + ' ангийн багштай яаж уулзах вэ?'
        return canonical, dict(rule='closed_wording', text=text, value=canonical)

    def _class_day(self, text):
        group, day = self._known_group(text), WEEKDAY.search(text)
        # 11/25: «КУ-5 анги өнөөдөр хаана хичээлтэй вэ?», «КУ-5 анги одоо хаана байна вэ?» were refused as a question
        # about today's state; the stored timetable answers them with that day's lessons and rooms.
        # 12/24: «КУ-3 ангийн өнөөдрийн хичээл», «маргаашийн хуваарь» — the day in its genitive.
        text = re.sub(r'(?<!\w)өнөөдрийн(?=\s+(?:хичээл|хуваар))', 'өнөөдөр', re.sub(r'(?<!\w)маргаашийн(?=\s+(?:хичээл|хуваар))', 'маргааш', text))
        today = None if day else re.search(r'(?<!\w)(өнөөдөр|маргааш|одоо)(?!\w)', text, re.I)
        # «КУ-2 ангийн багш даваа гарагт хичээлтэй юу?» asks about the teacher, not the class.
        if (not group or not (day or today) or re.search(r'багш', text, re.I)
                # 12/24: «ЦИ-1 ангийн даваа гарагийн хуваарь» — a named day's timetable is that day's lessons too.
                or not re.search(r'хичээл|цаг|хуваар' + ('|хаана' if today else ''), text, re.I)):
            return text, None
        # 12/21 (time-8): an hour («10 цагт», «13:20») or a period («3-р цагт») with the day asks that one lesson.
        said_day = (today.group(1).casefold() if today else day.group(1).casefold() + ' гарагт')
        period = re.search(r'(?<![\d:])(\d{1,2})\s*-?\s*р\s+цаг', text, re.I)
        hour = next(iter(_TT_HOUR.finditer(text)), None)
        if said_day != 'одоо' and (period or hour):
            minute = None if period else clock_minute(text, hour)
            if period or minute is not None:
                at = (period.group(1) + '-р цагт') if period else '%02d:%02d цагт' % divmod(minute, 60)
                canonical = group + ' анги ' + said_day + ' ' + at + ' хичээлтэй юу?'
                return canonical, dict(rule='closed_wording', text=text, value=canonical)
        if today and today.group(1).casefold() == 'одоо':
            # «КУ-2 анги одоо хаана байна вэ?»: the lesson in progress and the next one (code review 11/25).
            if not re.search(r'хичээл|хаана', text, re.I):
                return text, None
            canonical = group + ' анги одоо хаана хичээлтэй вэ?'
        elif today:
            canonical = group + ' анги ' + today.group(1).casefold() + ' хэдэн цагт хичээлтэй вэ?'
        else:
            canonical = group + ' анги ' + day.group(1).casefold() + ' гарагт хэдэн цагт хичээлтэй вэ?'
        if canonical.rstrip('?') == text.strip().rstrip('?'):
            return text, None
        return canonical, dict(rule='closed_wording', text=text, value=canonical)

    def _topic_list(self, text):
        """One question per topic word when the whole sentence only lists them, else []."""
        plain = ' '.join(re.sub(r'[?!.;]+', ' ', text or '').casefold().split())
        if len(plain) > 120 or not TOPIC_LIST_SEP.search(plain):
            return []
        plain = re.sub(r'^(?:танай|энэ|манай)\s+', '', TOPIC_LIST_END.sub('', plain))
        questions = []
        for item in TOPIC_LIST_SEP.split(plain):
            bare = re.sub(r'^(?:сургуулийн|коллежийн)\s+', '', item.strip())
            forms = [form for one in (item.strip(), bare) for form in (one, re.sub(r'(?:ийг|ыг|г)$', '', one))]
            question = next((TOPIC_WORDS[form] for form in forms if form in TOPIC_WORDS), None)
            if question is None:
                return []
            questions.append(question)
        questions = list(dict.fromkeys(questions))
        return questions if 2 <= len(questions) <= MAX_PARTS else []

    def _class_intent(self, text):
        group = self._known_group(text)
        alone = CLASS_ALONE.fullmatch(text.strip().rstrip(' ?？.!'))
        if group and alone:
            canonical = group + ' анги хаана хичээллэдэг вэ?'      # the card: room, class teacher, today's lessons
            return canonical, dict(rule='closed_wording', text=text, value=canonical)
        if not group or TIME_WORDS.search(text):
            return text, None
        if re.search(r'багш', text, re.I) and re.search(r'(?<!\w)хэн(?!\w)', text, re.I):
            canonical = group + ' ангийн багш хэн бэ?'
        elif re.search(r'ангийн\s+багш', text, re.I) and LOCATION.search(text) and not re.search(r'хичээллэ', text, re.I):
            # «КУ-2 ангийн багшийн өрөө хаана вэ?» asks where the class teacher sits, not where the
            # class meets (round 9).
            canonical = group + ' ангийн багшийн өрөө хаана вэ?'
        elif LOCATION.search(text):
            canonical = group + ' анги хаана хичээллэдэг вэ?'
        else:
            return text, None
        if canonical.rstrip('?') == text.strip().rstrip('?'):
            return text, None
        return canonical, dict(rule='closed_wording', text=text, value=canonical)

    def _office(self, text):
        match = OFFICE_QUESTION.fullmatch(text.strip())
        if not match or not self.offices:
            return text, None
        # «Сургалтын албаны өрөө хаана вэ» asks where the office is: drop the room word.
        name = re.sub(r'\s+өрөө(?:нд|ний)?$', '', match.group(1).strip(' ,'), flags=re.I)
        lowered = name.casefold()
        if any(lowered in office.casefold() for office in self.offices):
            return text, None
        # Any form of «сургууль» names the school, not the office.
        stems = {stem for stem in (_office_stem(word) for word in re.findall(r'[А-ЯӨҮЁа-яөүё]{3,}', name))
                 if not stem.startswith('сургуул')}
        if not stems:
            return text, None
        hits = [office for office in self.offices
                if stems <= {_office_stem(word) for word in re.findall(r'[А-ЯӨҮЁа-яөүё]{3,}', office)}]
        if len(hits) != 1:
            return text, None
        short = hits[0].rsplit(',', 1)[-1].strip()
        if sum(short.casefold() in office.casefold() for office in self.offices) != 1:
            return text, None
        replaced = short[:1].upper() + short[1:] + ' ' + match.group(2) + match.group(3)
        return replaced, dict(rule='office_name', text=name, value=short)

    def _class_code(self, text):
        """«ку-2», «КУ2», «ку 2 анги» -> «КУ-2» when that class is in the table (round 8); a spaced
        code only right before «анги», so «Би 2 давхарт …» keeps its pronoun."""
        def code(match):
            digit = match.group(2) or match.group(3) or str(SPOKEN_DIGITS.get((match.group(4) or '').casefold(), ''))
            letters = match.group(1).upper()
            value = CLASS_ALIASES.get(letters, letters) + '-' + digit
            return value if digit and value in self.class_names else match.group(0)
        # «КУ хоёр анги» (speech writes the number as a word), round 13.
        # «КУ 1-р курс», «КУ-гийн 2-р курс»: how students name their own class (12/27).
        def year(match):
            value = CLASS_ALIASES.get(match.group(1).upper(), match.group(1).upper()) + '-' + match.group(2)
            return value + ' анги' + {'т': 'д', '': ''}.get(match.group(3) or '', 'йн') if value in self.class_names else match.group(0)
        fixed = re.sub(r'(?<![\w-])(ку|ми|хи|ци|би(?=-))(?:-?(?:гийн|ийн))?\s*-?\s*([1-5])\s*-?\s*(?:р|дугаар|дүгээр)\s+курс(ийн|ын|т)?(?!\w)', year, text, flags=re.I)
        fixed = re.sub(r'(?<![\w-])([А-ЯӨҮЁа-яөүё]{2,4})(?:-?(\d)(?![\w-])|\s+(\d)(?=\s+(?:анги|(?:хичээл\s+)?хэдэн\s+цагт\s+(?:тар|дуус)))|\s+(' + '|'.join(SPOKEN_DIGITS)
                       + r')(?=\s+анги))', code, fixed, flags=re.I)
        return (fixed, dict(rule='class_code', text=text, value=fixed)) if fixed != text else (text, None)

    @staticmethod
    def _desk_wording(text):
        """«604 тоотод хэн суудаг вэ?», «Програмчлал хэн заадаг вэ?», «Оюутны албаны хүн хэн бэ?» in the wordings
        the tables read (the room's card, the subject's teachers, the office's staff)."""
        stripped = text.strip()
        room = re.fullmatch(r'([A-Za-zА-ЯӨҮЁа-яөүё]?\d{2,4}[A-Za-zА-ЯӨҮЁа-яөүё]?)\s*(?:тоот(?:од|\s+өрөөнд)?|өрөөнд)\s+'
                            r'(?:хэн|юу|хэний\s+өрөө|хэн\s+хэн)\s*(?:суудаг|байдаг|ажилладаг|байна|байгаа)?\s*(?:вэ|бэ)?\s*\??',
                            stripped, re.I)
        if room:
            return room.group(1) + ' тоот хаана вэ?', dict(rule='desk_wording', text=text, value='room')
        head = re.fullmatch(r'(.{2,60}?тэнхимийн\s+эрхлэгч)\s+(?:нь\s+)?(?:хаана\s+(?:суудаг|байдаг|байна|байрладаг)|'
                            r'(?:хэдэн|хэддүгээр|аль)\s+(?:давхар|өрөө|тоот)\w*(?:\s+(?:суудаг|сууж\s+байдаг|байдаг|байрладаг|байна))?)\s*(?:вэ|бэ)?\s*\??',
                            stripped, re.I)
        if head:
            return head.group(1) + 'тэй яаж уулзах вэ?', dict(rule='desk_wording', text=text, value='department_head')
        subject = re.fullmatch(r'(.{2,40}?)(?:ийг|ыг|г)?\s+хэн\s+(?:заадаг|ордог|заах)\s+(?:вэ|бэ)\s*\??', stripped, re.I)
        if subject and not re.search(r'хичээл|(?<!\w)анги|тэнхим', subject.group(1), re.I):
            return subject.group(1) + ' хичээлийг хэн заадаг вэ?', dict(rule='desk_wording', text=text, value='subject')
        office = re.fullmatch(r'(.{2,60}?(?:алба|төв|сан|хэлтэс))(?:ны|ний|гийн|ийн|ын)\s+(?:хүн|хүмүүс|ажилчид|ажилтнууд|'
                              r'мэргэжилтнүүд)(?:\s+нь)?\s+хэн(?:\s+хэн)?\s+(?:бэ|вэ)\s*\??', stripped, re.I)
        if office is None:
            office = re.fullmatch(r'(.{2,60}?(?:алба|төв|сан|хэлтэс))(?:нд|д|т)\s+хэн(?:\s+хэн)?\s+'
                                  r'(?:ажилладаг|байдаг|суудаг)\s+(?:вэ|бэ)\s*\??', stripped, re.I)
        if office:
            name = office.group(1)
            suffix = 'гийн' if name.endswith('сан') else ('ийн' if name.endswith(('төв', 'хэлтэс')) else 'ны')
            return name + suffix + ' ажилтан хэн бэ?', dict(rule='desk_wording', text=text, value='office_staff')
        return text, None

    def _unvowelled(self, text):
        """«сургалтын тлбр хэд вэ» -> «сургалтын төлбөр хэд вэ» (typing without vowels, 2026-11-26)."""
        def restore(match):
            word = match.group(0)
            plain = word.casefold()
            # An all upper-case word is an abbreviation («ШМТК»); a capital first letter starts a sentence («Тлбр»).
            if (word.isupper() or len(word) < 3 or plain in self.known_words
                    or any(letter in VOWELS for letter in plain[1:])):
                return word
            restored = self.vowelless.get(skeleton(plain))
            if restored is None:
                return word
            return restored[:1].upper() + restored[1:] if word[:1].isupper() else restored
        changed = re.sub(r'(?<![\w.-])[а-яөүёА-ЯӨҮЁ]+(?![\w.-])', restore, text)
        return (changed, dict(rule='vowelless_typing', text=text, value=changed)) if changed != text else (text, None)

    def _wording_forms(self, text):
        """12/21 (board names-10, names-12, readable-11): «Сэтгэлзүйчийн» is «Сэтгэл зүйчийн», «номин эрдэнэ» is the
        hyphenated «Номин-Эрдэнэ» of the staff table, «IT лаборатори» is the computer lab; only for words the tables hold."""
        changed = text
        if self.joined:
            def apart(match):
                word = match.group(0)
                low = word.casefold()
                for joined, spaced in self.joined.items():
                    if low.startswith(joined) and len(low) - len(joined) <= 4 and low not in self.known_words:
                        cut = spaced.index(' ')
                        return word[:cut] + ' ' + word[cut:]
                return word
            changed = re.sub(r'(?<![\w-])[А-ЯӨҮЁа-яөүё]{8,}(?![\w-])', apart, changed)
        for spaced, name in self.compound_names.items():
            changed = re.sub(r'(?<![\w-])' + r'\s+'.join(map(re.escape, spaced.split())) + r'(?![\w-])', name, changed, flags=re.I)
        changed = IT_PLACE.sub('Компьютерын ', changed)
        return (changed, dict(rule='table_wording', text=text, value=changed)) if changed != text else (text, None)

    @staticmethod
    def _department_head(text):
        """«цахилгааны тэнхимийн эрхлэгч» -> «Цахилгаан электроникийн инженерийн тэнхимийн эрхлэгч»."""
        changed = DEPARTMENT_HEAD.sub(DEPARTMENT_HEAD_NAME, text)
        # 11/26 (7): «сургуулийн дарга» is the school's «захирал» (the recorded post).
        def head(match):
            word = SCHOOL_HEAD_FORMS[(match.group(1) or '').casefold() or None]
            return word[:1].upper() + word[1:] if match.group(0)[:1].isupper() else word
        changed = SCHOOL_HEAD.sub(head, changed)
        return (changed, dict(rule='department_head', text=text, value=changed)) if changed != text else (text, None)

    def _everyday(self, text, sentences_only=False):
        """The question an everyday wording of a whole sentence means, or None (2026-11-26). ``sentences_only``: the
        sentence patterns alone — no one-word topic, room, office or department reading."""
        plain = ' '.join(re.sub(r'[?!.,;]+', ' ', text or '').casefold().split())
        if not plain or len(plain) > 120:
            return None
        if plain in TOPIC_WORDS and not sentences_only:
            return TOPIC_WORDS[plain]
        about = ABOUT_WISH.fullmatch(plain)
        if about:
            topic = TOPIC_GENITIVE.get(about.group('topic'), about.group('topic'))
            if topic in TOPIC_WORDS:
                return TOPIC_WORDS[topic]
        for pattern, question in EVERYDAY_QUESTIONS:
            said = pattern.fullmatch(plain)
            if said:
                return question if isinstance(question, str) else question(said)
        if sentences_only:
            return None
        about = DEPARTMENT_ABOUT.fullmatch(plain)
        if about:
            if about.group(1).startswith('компьютер') and re.search(r'хөтөлбөр|мэргэжил', plain):
                return COMPUTER_PROGRAMME_QUESTION
            return next(intro for stem, intro in DEPARTMENT_INTRO if about.group(1).startswith(stem))
        room = BARE_ROOM.fullmatch(plain)
        if room and room.group(1) in self.rooms:
            return self.rooms[room.group(1)] + ' тоот хаана вэ?'
        alone = ROOM_ALONE.fullmatch(plain)
        if alone and alone.group(1) in self.rooms:
            return self.rooms[alone.group(1)] + ' тоот хаана вэ?'
        asked_room = ROOM_CODE_ASK.fullmatch(plain)
        if asked_room and asked_room['code'] in self.rooms:
            code = self.rooms[asked_room['code']]
            if asked_room['what']:
                # «613 лаб юу вэ» asks what is in the room; the wording the tables already read is left as it is.
                if re.fullmatch(r'[^\s]+\s+өрөөнд\s+юу\s+байдаг\s+вэ', plain) is None:
                    return code + ' өрөөнд юу байдаг вэ?'
            else:
                return code + ' тоот хаана вэ?'     # the room's card: where, what it is, who sits there
        bare = next((name for name in self.offices if name.casefold() == plain), None)
        if bare:
            return bare + ' хаана байдаг вэ?'
        address = OFFICE_ADDRESS.fullmatch(plain)
        if address:
            stems = [_office_stem(word) for word in re.findall(r'[а-яөүё]{3,}', address[1])]
            office = next((name for name in self.offices
                           if stems and stems == [_office_stem(word) for word in re.findall(r'[а-яөүё]{3,}', name.casefold())]), None)
            if office:
                return office + ' хаана байдаг вэ?'
        at_post = POST_AT.fullmatch(plain)
        if at_post and at_post[1] in {role.casefold() for role in self.roles.values()}:
            return at_post[1][:1].upper() + at_post[1][1:] + ' хэн бэ?'
        if FOREIGN_OFFICE.fullmatch(plain):
            office = next((name for name in self.offices if 'гадаад харилцаа' in name.casefold()), None)
            if office:
                return office + ' хаана байдаг вэ?'
        exists = EXISTS_ASK.fullmatch(plain)
        if exists:
            office = next((name for name in self.offices if name.casefold() == exists.group(1)), None)
            if office:
                return office + ' хаана байдаг вэ?'
        return None

    def _name_after_post(self, text):
        """«Англи хэлний багш А.Даваа одоо хичээлтэй юу?» -> «А.Даваа багш одоо хичээлтэй юу?» (12/21, time-1): the name written
        after its post is the same teacher, when the name is a recorded one."""
        match = re.match(r'\s*(?:[А-ЯӨҮЁа-яөүё-]+\s+){0,3}?багш\s+([А-ЯӨҮЁ])\.\s*([А-ЯӨҮЁ][а-яөүё-]{2,})(?=\s)(.*)$', text, re.S | re.I)
        if not match or (match.group(1) + '.' + match.group(2)).casefold() not in self.staff:
            return text, None
        # The table's own spelling (a Latin question is read in lower case, 12/21 names-5).
        canonical = self.staff[(match.group(1) + '.' + match.group(2)).casefold()] + ' багш' + match.group(3)
        return canonical, dict(rule='staff_name', text=text, value=canonical)

    def _post_subject(self, text):
        """«захирал маргааш 10 цагт завтай юу» -> «Т.Оюунжаргал багш маргааш 10 цагт завтай юу» (2026-11-26 (7)): a post
        one person holds, asked about a day, an hour, now or being in, is that person asked by name. A post several
        people hold stays as asked: the tables list them."""
        found = self.posts(text) if self.posts else None
        if not found or len(found[0]) != 1:
            return text, None
        people, together, rest = found[:3]
        full = people[0].name
        if re.sub(r'\s+', '', full.casefold()) not in self.staff:
            return text, None
        # «сэтгэл зүйч одоо хаана байна вэ»: the name wording has no particle («… багш одоо хаана байна»).
        canonical = full + ' багш' + ('тай ' if together else ' ') + rest
        return canonical, dict(rule='post_holder', text=text, value=canonical)

    def _staff_name(self, text):
        # A given name typed in lower case («сэлмаа багш») is the same teacher (round 8); only names in
        # the staff table are read, so ordinary words before «багш» are not.
        # 12/21 (names-5): the title said before the name — «Багш Номин-Эрдэнэ хаана суудаг вэ?» — is the same teacher as
        # «Номин-Эрдэнэ багш …»; only a given name of the staff table, so «багш нар», «багш гэж хэн бэ» are left alone.
        # Not after a name already before «багш» («Сэлмаа багш даваа гарагт …»: «даваа» is the day) and not before «гараг».
        def title_first(m):
            earlier = re.findall(r'[А-ЯӨҮЁа-яөүё-]+\.?', m.string[:m.start()])
            if earlier and self.given_names.get(earlier[-1].casefold()):
                return m.group(0)
            return (m.group(1) + ' багш') if self.given_names.get(m.group(1).casefold()) else m.group(0)
        before = re.sub(r'(?<![\w.])багш\s+([А-ЯӨҮЁа-яөүё][а-яөүё-]{2,})(?=\s)(?!\s+(?:гараг|өдөр))', title_first, text, flags=re.I)
        if before != text:
            changed, rewrite = self._staff_name(before)
            if rewrite:
                return changed, rewrite
        # 12/21 (names-5): a recorded initial and surname without the title («Н.Соронзонболд хэд дугаар тоот байдаг вэ») asked
        # a question about a person is that teacher asked, not the word «хаана» of a place.
        match = re.match(r'\s*([А-ЯӨҮЁ])\.\s*([А-ЯӨҮЁ][а-яөүё-]{2,})\s+(\S.*)$', text, re.I)
        if match and (match.group(1) + '.' + match.group(2)).casefold() in self.staff \
                and (PERSON_FOLLOWUP.match(match.group(3)) or MEET_ASK.match(match.group(3))):
            full = self.staff[(match.group(1) + '.' + match.group(2)).casefold()]
            return (full + ' багш ' + match.group(3), dict(rule='staff_name', text=match.group(0), value=full))
        for match in re.finditer(r'(?<![\w.])([А-ЯӨҮЁа-яөүё][а-яөүё-]{2,})(?:\s+' + NAME_PARTICLE + r')?(?=\s+багш)', text, re.I):
            full = self.given_names.get(match.group(1).casefold())
            if full:
                # «соронзонболд гэдэг багш» is «Н.Соронзонболд багш»: the word between goes with the given name.
                return text[:match.start()] + full + text[match.end():], dict(rule='staff_name',
                    text=match.group(1), value=full)
        # «Сэлмаагийн өрөө хаана вэ?» (a given name in the genitive, round 13) is that teacher's office.
        for match in re.finditer(r'(?<![\w.])([А-ЯӨҮЁа-яөүё][а-яөүё-]{2,}?)(?:гийн|ийн|ын)(?=\s+(?:өрөө|ажлын\s+өрөө|имэйл))',
                                 text, re.I):
            full = self.given_names.get(match.group(1).casefold())
            if full:
                return (text[:match.start()] + full + ' багшийн' + text[match.end():],
                        dict(rule='staff_name', text=match.group(0), value=full))
        # 11/25: «Оюунжаргал захирал хаана суудаг вэ?» (the post instead of «багш»), and a given name followed by a
        # question about a person («Оюунжаргал хаана суудаг вэ?», «Хандсүрэнтэй яаж уулзах вэ?»).
        match = re.match(r'\s*([А-ЯӨҮЁа-яөүё][а-яөүё-]{2,}?)(?:(тай|тэй|той)|\s+' + POST_WORD + r'(тай|тэй|той)?)?\s+(\S.*)$', text, re.I)
        full = self.given_names.get(match.group(1).casefold()) if match else None
        if full and (PERSON_FOLLOWUP.match(match.group(4)) or MEET_ASK.match(match.group(4))):
            with_them = 'тай' if (match.group(2) or match.group(3)) else ''
            return (full + ' багш' + with_them + ' ' + match.group(4),
                    dict(rule='staff_name', text=match.group(1), value=full))
        # 11/25: «Оюунжаргал гэж хэн бэ?», «Хандсүрэн гэдэг хүн хэн бэ?» or the given name alone asks who the
        # person is; a staff member who is no teacher is named without «багш».
        match = re.fullmatch(r'\s*([А-ЯӨҮЁа-яөүё][а-яөүё-]{2,})(?:\s+(?:гэж|гэдэг\s+хүн|гэдэг\s+багш|гэдэг|гуай))?'
                             r'(?:\s+(?:чинь|маань))?(?:\s+хэн\s+(?:бэ|вэ))?\s*[?.!]*\s*', text, re.I)
        full = self.given_names.get(match.group(1).casefold()) if match else None
        if full:
            return full + ' гэж хэн бэ?', dict(rule='staff_name', text=match.group(1), value=full)
        return text, None

    @staticmethod
    def _day_wording(full, day):
        word = day.group(1).casefold()
        return full + ' багш ' + (word if word in ('өнөөдөр', 'маргааш') else word + ' гарагт') + ' хичээлтэй юу?'

    def _teacher_intent(self, text):
        match = TEACHER.search(text)
        key = match and (match.group(1) + '.' + match.group(2)).casefold()
        if not match or key not in self.staff:
            return text, None
        full = self.staff[key]
        # Day and time words are looked for outside the teacher's own name («Г.Баасан», «А.Даваа»).
        rest = text[:match.start()] + ' ' + text[match.end():]
        # 11/26: a day or an hour with a lesson / free-time word is answered from the timetable for that time. The
        # tables' own parser decides (one rule for both, code review); the name goes first, every other word stays.
        said = re.sub(r'^[а-яөүё]*', '', text[match.end():], flags=re.I)        # «багш|тай», «багш|ийн», «багш|аас»
        others = ' '.join((text[:match.start()] + ' ' + said).split())
        if teacher_asked_now(others):               # «яг одоо хаана байгаа вэ»: the timetable at this minute
            canonical = full + ' багш одоо хаана байна'
            return (canonical, dict(rule='teacher_time', text=text, value=canonical)) if canonical != text else (text, None)
        if teacher_time_parts(others) is not None:
            canonical = full + ' багш ' + others
            return (canonical, dict(rule='teacher_time', text=text, value=canonical)) if canonical != text else (text, None)
        day = DAY_WORD.search(rest)
        other_time = OTHER_TIME.search(rest)
        # Already the closed wording (e.g. «…багшийн имэйл юу вэ?»): leave it as asked.
        # «…багш хаана (байна) вэ?» is the timetable-status wording; it must not become an office room.
        if re.search(r'багшийн\s+(?:и-?мэйл|имэйл|мэйл|цахим\s+шуудан|утас)|багшийн\s+өрөө\s+хаана\s+вэ|'
                     r'багш\s+одоо\s+хичээлтэй\s+юу|багш\s+хэзээ\s+оюутантай\s+уулздаг|'
                     r'багш\s+(?:одоо\s+)?хаана(?:\s+байна)?\s*(?:вэ)?\s*\??$', text, re.I):
            return text, None
        # «… багш чинь хэн бэ?», «… багш маань хаана суудаг вэ?»: the particle after «багш» changes nothing.
        after = re.sub(r'^(?:\s+' + NAME_PARTICLE + r')+(?=\s)', '', text[match.end():], flags=re.I)
        if WHO.match(after) and not re.search(r'ангийн\s+багш|зураг', text, re.I):
            # 11/25: «Соронзонболд багш гэж хэн бэ хаана байдаг вэ» asks who the teacher is; that answer holds the
            # room, the e-mail and the lessons too, so the room question after it is not asked separately.
            canonical = full + ' багш гэж хэн бэ?'
        elif OWN_CLASS_ASK.search(after):
            canonical = full + ' багш гэж хэн бэ?'       # the card names the class the teacher is in charge of
        elif LESSON_TIME_ASK.search(rest) and day and not re.search(r'\d{1,2}:\d{2}', rest):
            # 12/21: «А.Даваа багш маргааш хэдэн цагт хичээл орох вэ?» is that day's timetable, like «маргааш хичээлтэй юу».
            canonical = self._day_wording(full, day)
        elif LESSON_TIME_ASK.search(rest) and not day and not other_time_but_clock(rest):
            canonical = full + ' багш өнөөдөр хичээлтэй юу?'
        elif LESSON_ROOM_ASK.search(rest) and day and not re.search(r'\d{1,2}:\d{2}', rest):
            # 12/21: «… багш баасан гарагт хаана хичээлтэй вэ?» asks WHERE: the day's lessons with class and room.
            word = day.group(1).casefold()
            canonical = (full + ' багш ' + (word if word in ('өнөөдөр', 'маргааш') else word + ' гарагт')
                         + ' хаана хичээл заах вэ?')
        elif LESSON_ROOM_ASK.search(rest) and not day:
            canonical = full + ' багш өнөөдөр хаана хичээл заах вэ?'
        elif ((MEET_ASK.search(rest) or IN_ASK.fullmatch(others.rstrip('?？.! '))) and not day and not PHONE.search(text)
              and not CONTACT.search(text) and not re.search(r'хичээлтэй|\d{1,2}:\d{2}', rest, re.I)):
            # «… багштай яаж уулзах вэ?», «… багшийг хайж байна», «… багш одоо өрөөндөө байгаа юу?»: where the
            # teacher sits, what the timetable says now, and how to arrange a meeting.
            canonical = full + ' багштай яаж уулзах вэ?'
        elif PHONE.search(text):
            # «холбоо барих утас»: phones are never shown; the phone wording says so and gives
            # the school e-mail instead (not a silent e-mail answer).
            canonical = full + ' багшийн утас?'
        elif CONTACT.search(text):
            canonical = full + ' багшийн имэйл?'
        elif ROOM_ASK.search(text):
            # «…багш даваа гарагт хаана байна вэ?» asks where the teacher is then: that day's
            # timetable (11/17 (5)), not the office room; a clock time has no wording, so it stays.
            if (day or other_time) and not re.search(r'өрөө|тоот', text, re.I):
                if not day:
                    return text, None
                canonical = self._day_wording(full, day)
            else:
                canonical = full + ' багшийн өрөө хаана вэ?'
        elif MEETING.search(text):
            if re.search(r'(?<!\w)хэзээ(?!\w)', text, re.I):
                # «хэзээ уулзах» asks for office hours; «хэзээ хичээлтэй» asks for the teacher's
                # timetable, which has no closed wording here, so it stays as asked.
                if not re.search(r'уулз|чөлөөтэй|(?<!\w)сул(?!\w)', text, re.I):
                    return text, None
                canonical = full + ' багш хэзээ оюутантай уулздаг вэ?'
            elif day:
                # «маргааш», «өнөөдөр» or a weekday is not «now»: that day's timetable wording.
                canonical = self._day_wording(full, day)
            elif other_time:
                # A clock time has no closed wording: leave the question as asked.
                return text, None
            else:
                canonical = full + ' багш одоо хичээлтэй юу?'
        else:
            return text, None
        if canonical.rstrip('?') == text.strip().rstrip('?'):
            return text, None
        return canonical, dict(rule='teacher_intent', text=text, value=canonical)

    def _named(self, text):
        """The thing a question names — a teacher («Б.Сэлмаа багш»), a class group («КУ-2 анги»)
        or a recorded office («Номын сан») — or None."""
        teacher = TEACHER.search(text)
        if teacher:
            return teacher.group(1).upper() + '.' + teacher.group(2) + ' багш'
        if self.staff_names:
            _, rewrite = self._staff_name(text)
            if rewrite:
                return rewrite['value'] + ' багш'
        group = GROUP.search(text)
        if group:
            return group.group(1) + ' анги'
        lowered = text.casefold()
        for office in self.offices:
            short = office.rsplit(',', 1)[-1].strip()
            if short and short.casefold() in lowered:
                return short
        return None

    # 11/28 (6) sweep: «оюутны алба руу яаж очих вэ», «сургалтын албаны өрөөний дугаар хэд вэ», «эмнэлэг хаана байдаг вэ».
    _OFFICE_PLACE = re.compile(r'\s*(?P<office>.{2,60}?)(?:(?P<to>\s+(?:руу|рүү|луу|лүү))\s+(?:яаж|хэрхэн)\s+(?:очих|явах|орох)'
                               r'|(?P<gen>гийн|ийн|ний|ны|ын)\s+(?:өрөөний\s+дугаар\s+(?:хэд|хэдэн)|өрөө\s+(?:хэдэн|хэддүгээр)\s+тоот|'
                               r'өрөө\s+хаана(?:\s+(?:байдаг|байна))?))\s+(?:вэ|бэ)\s*[?？.!]*\s*', re.I)

    def _office_place(self, text):
        """«<алба> хаана байдаг вэ?» for a recorded office asked the way to or its room number; None otherwise."""
        if re.fullmatch(r'\s*эмнэлэг(?:ийн\s+өрөө)?\s+хаана(?:\s+(?:байдаг|байна))?\s+(?:вэ|бэ)\s*[?？.!]*\s*', text, re.I):
            return 'Эмч хаана байдаг вэ?'
        asked = self._OFFICE_PLACE.fullmatch(text)
        if not asked:
            return None
        said = asked['office'].strip().casefold()
        for office in self.offices:
            name = office.rsplit(',', 1)[-1].strip()
            if name and name.casefold() == said:
                return name + ' хаана байдаг вэ?'
        return None

    def _statement_about(self, original, text):
        """The class, teacher or office a sentence with no question names («хүүхэд маань КУ-2 ангид сурдаг», «Сэлмаа
        багш манай ангийн багш»), or None. A request («… харуулаач», «… өгнө үү»), a wish to meet or to get a paper, and a
        greeting or thanks are no such sentence."""
        # A greeting said without a comma («сайн байна уу хүүхэд маань …») is no question; a bare name («Номын сан», «КУ-2»)
        # keeps its own card.
        said = re.sub(r'^\s*сайн\s+(?:байна|байцгаана)\s+уу\s*[,!.?？]*\s*', '', (original or '').strip(), flags=re.I)
        if (len(said.split()) < 3 or '?' in said or '？' in said or QUESTION_WORD.search(said) or MEET_ASK.search(said)
                or REQUEST.fullmatch(text.strip()) or GREETING.fullmatch(said.casefold().strip(' !.'))
                or re.search(r'(?:аач|ээч|ооч|өөч|аарай|ээрэй|оорой|өөрэй|(?<!\w)өгнө|(?<!\w)хэлнэ|харуул\w*|'
                             r'мэдмээр|мэдэх\s+гэсэн|асуух\s+гэсэн|асуумаар|гэсэн\s+юм|байх\s+ёстой|'
                             # a wish or a thing asked for: «… холбогдмоор байна», «… хуваарь авмаар байна», «… багшийн имэйл»
                             r'маар|моор|мөөр|хүс|хэрэгтэй|имэйл|имейл|мэйл|майл|утас|утсы|өрөө|давхар|хуваар|хичээл|цаг|хаяг|тоот|байршил|'
                             # «… зурагтай танилцуулгыг үзье» (a request in the first person: -ъя, -ье, -ъё, -ая)
                             r'зураг|танилцуул|\w(?:ъя|ье|ъё|ая|оё|ёё)(?!\w))',
                             said, re.I)):
            return None
        coded = self._class_code(text)[0]
        group = GROUP.search(coded)
        if group:
            return group.group(1) + ' анги'
        person = self._person(coded)
        if person:
            return person
        named = self._named(coded)
        return named or None

    # The words of a question about where or whether something is that name nothing new.
    _NOTHING_NEW = re.compile(r'(?:нь|тэр|энэ|тэнд|нөгөө|харин|тэгвэл|тэгээд|за|одоо|өнөөдөр|маргааш|яг|өөр|бас|түүн\w*|тэдн\w*|тэдгээр\w*|манай|танай|'
                              r'өрөө\w*|тоот\w*|давхар\w*|байр(?:шил|лал)\w*|алба\w*|анги\w*|тэнхим\w*|багш\w*|хүн\w*|хичээл\w*|хуваар\w*|ажил\w*|'
                              r'утас\w*|дугаар\w*|имэйл\w*|и-?мэйл\w*|хаяг\w*|цаг\w*|эрхлэгч\w*|туслах\w*|төлбөр\w*|үнэ\w*|хөнгөлөлт\w*|уулз\w*|хэдэн|хэд\w*|аль|'
                              r'ямар|гэж|сууд?\w*|байдаг|байх|байгаа|байна|хугацаа\w*|нэр\w*|зураг\w*|лаборатор\w*|хөтөлбөр\w*|мэргэж\w*|бүртгэл\w*|шалгалт\w*)', re.I)
    _PLACE_OF = re.compile(r'(?P<thing>\S+(?:\s+\S+){0,3}?)\s+(?:хаана|хаагуур)(?:\s+(?:байдаг|байна|байрладаг|байх|байгаа|бий|бдаг))?(?:\s+(?:вэ|бэ|ве))?', re.I)
    _IS_THERE = re.compile(r'(?P<thing>\S+(?:\s+\S+){0,3}?)\s+(?:байдаг|байгаа|бий|байна|бий\s+юу)(?:\s+(?:уу|юу|юм\s+уу))?', re.I)

    def _own_thing(self, text):
        """Whether a short question names a thing of its own, so the person or office before it is not put in front:
        «захирал хэн бэ» · «принтер хаана байдаг вэ» was answered with the director's room (12/25 review)."""
        plain = ' '.join(re.sub(r'[?？!.,]+', ' ', text).split())
        if re.search(r'(?<!\w)(?:нь|тэнд|тэндээс|түүн\w*|тэдн\w*|тэр)(?!\w)', plain, re.I):
            return False
        if self._everyday(text, sentences_only=True) is not None or re.search(r'завсарлага|(?<!\w)нэг\s+(?:цаг|хичээл|пар)\w*\s+хэдэн\s+минут', plain, re.I):
            return True
        if self._staff_word is not None and self._staff_word.search(plain):
            return True
        asked = self._PLACE_OF.fullmatch(plain) or self._IS_THERE.fullmatch(plain)
        return asked is not None and any(not self._NOTHING_NEW.fullmatch(word) for word in asked['thing'].split())

    @property
    def _staff_word(self):
        """A given name of the staff with a case ending and no «багш»: «Алтанзулаас асуух зүйл байна»."""
        if not hasattr(self, '_staff_pattern'):
            names = sorted({full.split('.', 1)[-1].strip() for full in self.staff.values()} - {''}, key=len, reverse=True)
            self._staff_pattern = re.compile(r'(?<![\w.])(?:' + '|'.join(map(re.escape, names))
                                             + r')(?:аас|ээс|оос|өөс|тай|тэй|той|ийг|ыг|ийн|ын|гийн|д|т)(?!\w)') if names else None
        return self._staff_pattern

    def _followup(self, query, previous, max_words=6):
        """«Номын сан хаана вэ?» then «Хэдэн цагт ажилладаг вэ?» (round 4, 11/17): an elliptical
        follow-up takes only the previous question's named thing — a teacher, class, office or
        its short subject — never the whole history, which hurts retrieval (Lin et al. 2021;
        Voskarides et al. 2020). A question with a topic or a name of its own is a new question
        (a topic shift) and is left as asked; so is a greeting."""
        # 11/30, the user's chat: «үгүйээ наа хүнтэй уулзмаар байна» — a «no» or «then» in front only answers the reply.
        text = re.sub(r'^\s*(?:үгүй(?:ээ|гээ)?|үгүй\s+ээ|за|тийм|тэгвэл|тэгэхээр|тэгээд)(?:\s*[,.!]\s*|\s+)', '', query.strip(), flags=re.I) or query.strip()
        lowered = text.casefold()
        # «яаж холбоо барих вэ, түүнтэй уулзмаар байна өнөөдөр» (eight words) still points at the person just named.
        them = re.search(r'(?<!\w)(?:түүнтэй|тэд(?:эн)?тэй|(?:тэр|нөгөө|нөгөөх|наа|нав)\s+(?:хүн|багш)(?:тэй|тай))(?!\w)', lowered)
        if them:
            max_words = max(max_words, 12)
        # 12/01 long-chat check: «КУ-2 ангийн хуваарь маргааш ямар байна?» then «Тэр багш маргааш хичээлтэй юу?» said
        # «багш олдсонгүй» — «хичээл» made it a new question and the class was dropped. «тэр/энэ/нөгөө багш» points at
        # the previous class's teacher, or at the teacher named before; the rest of the question stays as asked.
        pointer = re.search(r'(?<!\w)(?:тэр|энэ|нөгөө|нөгөөх|наа)\s+багш(?!\w)', text, re.I)
        if (pointer and isinstance(previous, str) and previous.strip() and len(_words(text)) <= 12
                and self._named(text) is None and not GROUP.search(self._class_code(text)[0])):
            prior = self._class_code(previous.strip())[0]
            group, named = GROUP.search(prior), self._named(prior)
            who = (group.group(1) + ' ангийн багш' if group
                   else named if named and named.split()[-1].casefold() == 'багш' else None)
            if who:
                rewritten = (text[:pointer.start()] + who + text[pointer.end():]).strip()
                return dict(rule='followup_context', previous=previous.strip(), entity=who,
                            rewritten=rewritten[:1].upper() + rewritten[1:])
        # 12/08 (12/03 weak answers): «Сэлмаа багш хаана суудаг вэ?» then «Тэнхимд нь өөр хэн хэн байдаг вэ?» was taken as
        # a new question («тэнхим» is a topic word) and found nobody: it asks who else is in that teacher's department.
        if (isinstance(previous, str) and previous.strip()
                and re.fullmatch(r'\s*тэнхим(?:д|ийнхэн)?\s+(?:нь\s+)?(?:өөр\s+|бусад\s+)?хэн(?:\s+хэн)?\s+'
                                 r'(?:байдаг|байна|ажилладаг)\s+(?:вэ|бэ)\s*[?？.!]*\s*', text, re.I)):
            named = self._named(self._class_code(previous.strip())[0])
            if named and named.endswith(' багш') and not named.endswith(' ангийн багш'):
                return dict(rule='followup_context', previous=previous.strip(), entity=named,
                            rewritten=named[:-len(' багш')] + ' багшийн тэнхимд өөр хэн хэн байдаг вэ?')
        # «Захирал хэн бэ?» then «Туслах нь хэн бэ?» (read as «Т.Оюунжаргал багш туслах хэн бэ?», «олдсонгүй»): the
        # recorded assistant post of the post just named («Захирлын туслах»), by the post's first four letters.
        if (isinstance(previous, str) and previous.strip() and self.assistants
                and re.fullmatch(r'\s*(?:түүний\s+)?туслах(?:\s+ажилтан)?\s+(?:нь\s+)?хэн\s+(?:бэ|вэ)\s*[?？.!]*\s*', text, re.I)):
            named = self._named(previous.strip())
            role = (self.roles.get(re.sub(r'\s+', '', named[:-len(' багш')].casefold()))
                    if named and named.endswith(' багш') else None)
            said = (role or previous).casefold()
            posts = [post for post in self.assistants
                     if re.search(r'(?<!дэд )(?<!\w)' + re.escape(post.casefold()[:4]), said)]
            if len(posts) == 1:
                return dict(rule='followup_context', previous=previous.strip(), entity=posts[0],
                            rewritten=posts[0] + ' хэн бэ?')
        if isinstance(previous, str) and previous.strip():
            swap = DAY_SWAP.fullmatch(text.strip())
            if swap and LESSON_PREVIOUS.search(previous) and DAY_IN_PREVIOUS.search(previous):
                new_day = (swap.group(1).casefold() + ' гарагт') if swap.group(1) else swap.group(2).casefold()
                rewritten = DAY_IN_PREVIOUS.sub(new_day, previous.strip(), count=1)
                return dict(rule='followup_context', previous=previous.strip(), entity=new_day,
                            rewritten=rewritten[:1].upper() + rewritten[1:])
            if LENGTH_FOLLOWUP.fullmatch(text.strip()) and LENGTH_TOPIC.search(previous):
                return dict(rule='followup_context', previous=previous.strip(), entity='хөтөлбөрийн хугацаа',
                            rewritten='Хөтөлбөр хэдэн жил вэ?')
            if FEE_FOLLOWUP.fullmatch(text.strip()) and FEE_TOPIC.search(previous):
                return dict(rule='followup_context', previous=previous.strip(), entity='сургалтын төлбөр',
                            rewritten='Сургалтын төлбөр хэд вэ?')
        if (not isinstance(previous, str) or not previous.strip() or len(_words(text)) > max_words
                or not (QUESTION_WORD.search(text) or re.search(r'(?<!\w)нь\s*\?*$', lowered)
                        # 11/30: «тэдэнтэй уулзмаар байна» after «хүүхэд маань МИ-3 ангид сурдаг»
                        or re.search(r'(?<!\w)(?:түүнтэй|тэд(?:эн)?тэй|(?:тэр|нөгөө|нөгөөх|наа|нав)\s+(?:хүн|багш)(?:тэй|тай))(?!\w)\s+(?:\S+\s+){0,4}?(?:уулз|холбогд)', lowered))
                or GREETING.fullmatch(lowered.strip(' ?!.'))
                # 12/21 (followup-8): «Маргааш хичээл хэдэн цагт эхлэх вэ?» asks about the school's day, not the thing before it
                # — unless the previous question named a class: then it asks when that class's lessons begin (12/21 review).
                or (re.search(r'(?<!\w)хичээл\s+(?:хэдэн\s+цагт|хэдээс)\s+(?:эхлэх|эхэлнэ|эхэлдэг)', lowered)
                    and not GROUP.search(self._class_code(previous.strip())[0]))
                or GROUP.search(self._class_code(text)[0]) or self._named(text) is not None
                # a day or an hour said with «түүнтэй» («нөгөө хүнтэй маргааш 10 цагт …») is no topic of its own
                or (not them and any(keyword in lowered for keyword in self.topic_keywords if keyword not in FOLLOWUP_ATTRIBUTES)
                    and not OWN_ATTRIBUTE.match(lowered))):
            return None
        # «хичээл өглөө хэдэд эхлэх вэ» after a class's timetable or a teacher is about them, not the whole school (12/29 review).
        of_class = self._class_code(previous.strip())[0]
        if not them and self._own_thing(text) and not (self._everyday(text, sentences_only=True) == LESSON_HOURS_QUESTION
                                                       and (self._known_group(of_class) or self._class_group(of_class)[1] or self._person(of_class))):
            return None
        previous = of_class
        entity = self._named(previous)
        if entity is None:
            subject = self._subject(previous)
            # 12/21 (board followup-7): the earlier follow-up's rewrite («Захирлын утас?») has no question word, so no subject:
            # the thing is what stands before its attribute.
            bare = re.fullmatch(r'(.+?)\s+(?:утас(?:ны\s+дугаар)?|и-?мэйл|имэйл|мэйл|хаяг)\s*[?？.!]*', previous.strip(), re.I)
            if not subject and bare and len(bare.group(1).split()) <= 3:
                subject = bare.group(1)
            # 11/30: «Цахилгаан электроникийн инженерийн тэнхимийн эрхлэгч» is five words; a department head or a
            # department's people may be one word longer than other subjects.
            longest = 6 if re.search(r'тэнхим', subject or '', re.I) else 4
            if not subject or len(subject.split()) > longest or QUESTION_WORD.search(subject) or NOT_A_SUBJECT.search(subject):
                return None
            entity = subject
            # «Механик тэнхимийн багш нар хэн бэ?» then «Эрхлэгч нь хэн бэ?»: the department is the thing (11/28 (3)).
            unit = re.fullmatch(r'(.+?)\s+тэнхим(?:ийн)?(?:\s+(?:багш(?:\s*нар\w*)?|ажилтн\w*|бусад\s+багш\s*нар\w*))?', entity, re.I)
            if unit:
                entity = unit.group(1) + ' тэнхим'
        # «Танай имэйл хаяг юу вэ?» then «Хэдэн цагт ажилладаг вэ?»: the school's hours, not the address's (12/26).
        if re.fullmatch(r'(?:танай|манай|сургуулийн)\s+(?:сургуулийн\s+)?(?:и-?мэйл|имейл|мэйл|утас|утасны|хаяг)(?:\s+(?:хаяг|дугаар))?', entity, re.I):
            return None
        # «тэнд» (there) points at the previous thing, which takes its place (round 13); «энд» (here) is
        # the school itself and starts a new question (review). So does a room number or the school by name
        # («604 тоот хаана байдаг вэ», «Сургуулийн хаяг хаана вэ» after a teacher, 11/28 (2) sweep).
        if (re.search(r'(?<!\w)энд(?!\w)', text, re.I) or re.search(r'(?<!\w)(?:сургуул|коллеж|шмтк)', text, re.I)
                # 11/30: «тэгвэл хэнтэй уулзах вэ» after «энэ сургуулийн онцлог юу вэ» asks whom to see, not the school
                or (re.search(r'хэнтэй\s+(?:\w+\s+)?уулз|хэнд\s+ханд|хэнээс\s+асуу', text, re.I)
                    and re.search(r'(?<!\w)(?:сургуул|коллеж|шмтк)', entity, re.I))
                or re.search(r'(?<![\w-])[0-9]{3,4}(?:\s*(?:тоот|тоотод|тоотын|-?р\s+өрөө))?(?!\w)', text, re.I)):
            return None
        rest = re.sub(r'\s+(?=[?!.])', '', re.sub(r'(?<!\w)(?:нь|тэнд|түүний|тэдний)(?!\w)\s*', '', text, flags=re.I)).strip()
        # «Түүнтэй уулзаж болох уу?» (round 20): «түүнтэй» (with them) is the thing just named, which then takes
        # «-тай» whatever follows («Одоо түүнтэй …», «Түүнтэй утсаар холбогдож болох уу?», review).
        with_them = bool(re.search(r'(?<!\w)(?:түүнтэй|тэд(?:эн)?тэй|(?:тэр|нөгөө|нөгөөх|наа|нав)\s+(?:хүн|багш)(?:тэй|тай))(?!\w)', rest, re.I))
        rest = re.sub(r'\s*(?<!\w)(?:түүнтэй|тэд(?:эн)?тэй|(?:тэр|нөгөө|нөгөөх|наа|нав)\s+(?:хүн|багш)(?:тэй|тай))(?!\w)\s*', ' ', rest, flags=re.I).strip()
        # «тэр хэд дугаар өрөөнд байгаа вэ» (12/23): the thing takes the place of «тэр».
        rest = re.sub(r'^(?:тэр|энэ)\s+(?=(?:хэд|хаана|аль|хэзээ|одоо)\w*(?!\w))', '', rest, flags=re.I)
        rest = re.sub(r'(?<!\w)хэд\s+дугаар(?!\w)', 'хэддүгээр', rest, flags=re.I)
        rest = re.sub(r'((?:хэддүгээр|хэдэн|аль)\s+(?:өрөө|давхар|тоот)\w*)\s+байгаа(?=\s+(?:вэ|бэ))', r'\1 байдаг', rest, flags=re.I)
        rest = rest[:1].lower() + rest[1:]
        group = GROUP.search(previous)
        if group and entity == group.group(1) + ' анги' and with_them:
            entity = group.group(1) + ' ангийн багш'
        elif (group and entity == group.group(1) + ' анги' and re.match(r'\s+ангийн\s+багш', previous[group.end():])
                and (with_them or re.match(r'(?:и-?мэйл|имэйл|мэйл|цахим|өрөө|утас|утсан|байршил|давхар)', rest.casefold()))):
            # «КУ-2 ангийн багш хэн бэ?» then «Өрөө нь хаана вэ?» / «Имэйл нь?» (round 9): the class
            # teacher's room or e-mail, not the class's own room.
            entity = group.group(1) + ' ангийн багш'
        if (with_them and not GROUP.search(previous)
                and re.search(r'уулз|холбо(?:о\s+бар|гд)|и-?мэйл|имэйл', rest, re.I)
                and (len(_words(text)) > 6 or re.search(r'маар|моор|мөөр|холбо|уулзъя|уулзая', rest, re.I))):
            # 11/30: «яаж холбоо барих вэ, түүнтэй уулзмаар байна өнөөдөр», «үгүйээ наа хүнтэй уулзмаар байна» → the
            # person's meeting card (room, e-mail, today's timetable) answers both the contact and the meeting; a day
            # or an hour said («маргааш», «2 цагт») asks whether they are free then.
            words = entity.split()
            when = re.findall(r'(?<!\w)(?:маргааш|нөгөөдөр|(?:даваа|мягмар|лхагва|пүрэв|баасан)\s+гараг\w*|\d{1,2}\s*цаг\w*)', rest, re.I)
            if when:
                return dict(rule='followup_context', previous=previous, entity=entity,
                            rewritten=' '.join(words + when) + ' завтай юу?')
            words[-1] = _comitative(words[-1])
            return dict(rule='followup_context', previous=previous, entity=entity,
                        rewritten=' '.join(words) + ' яаж уулзах вэ?')
        words = entity.split()
        following = rest.split()[0].casefold() if rest.split() else ''
        # Only for a question about where, when or how to reach the thing: «Сургалтын төлбөр» + «Хэрхэн төлөх вэ?» keeps the fee.
        if (len(words) > 1 and words[-1].casefold() in OWN_ATTRIBUTE_WORDS
                and re.match(r'(?:хаана|хэдэн\s+цаг|хэзээ|байршил|давхар|өрөө|утас|и-?мэйл|имэйл|мэйл|хаяг|эрхлэгч|хэн(?:\s|$))', following)):
            words = words[:-1]
        if (len(words) > 1 and words[-1].casefold() == 'өрөө'
                and re.match(r'(?:утас|и-?мэйл|имэйл|мэйл|цахим|эрхлэгч|нэр)', following)):
            words = words[:-1]     # «Нягтлан бодогчийн өрөө» + «Утас нь?»: the post's phone, not the room's
        if words and words[-1].casefold() in OFFICE_GENITIVE and re.match(
                r'(?:утас|и-?мэйл|имэйл|мэйл|цахим|эрхлэгч|дарга|нэр)', following):
            words = words[:-1] + [OFFICE_GENITIVE[words[-1].casefold()]]     # «Сургалтын алба» + «Утас нь?» -> «Сургалтын албаны утас»
        entity = ' '.join(words)
        head = entity.split()
        # «Өрөө нь?», «Давхар нь?» alone (round 8): the whole location question about the thing.
        bare = re.fullmatch(r'(өрөө|байршил|давхар)(?:\s+(?:хаана|хэд|хэдэн|хэддүгээр|юу)(?:\s+(?:вэ|бэ))?)?\s*\??',
                            rest.casefold())
        if bare:
            if head[-1] == 'багш':
                # A teacher's room and floor are both in the recorded office.
                rewritten = ' '.join(head[:-1] + ['багшийн']) + ' өрөө хаана вэ?'
            elif bare.group(1) == 'давхар':
                rewritten = entity + ' хэддүгээр давхарт вэ?'
            else:
                rewritten = entity + ' хаана вэ?'
            return dict(rule='followup_context', previous=previous, entity=entity, rewritten=rewritten)
        first = rest.split()[0].casefold() if rest.split() else ''
        if len(head) > 1 and first[:4] == head[-1].casefold()[:4]:
            head = head[:-1]      # «КУ-2 анги» + «ангийн багш хэн бэ» -> «КУ-2 ангийн багш хэн бэ»
        elif head[-1].casefold() == 'багш' and re.match(r'(?:и-?мэйл|имэйл|мэйл|цахим|өрөө|утас|утсан)', first):
            head = head[:-1] + ['багшийн']   # -> «Б.Сэлмаа багшийн имэйл юу вэ»
        elif head[-1].casefold() == 'тэнхим' and re.match(r'(?:эрхлэгч|багш|и-?мэйл|имэйл|утас)', first):
            head = head[:-1] + ['тэнхимийн']   # round 12: -> «Механик тэнхимийн эрхлэгч хэн бэ»
        elif re.search(r'(?:эрхлэгч|захирал|дарга)$', head[-1].casefold()) and re.match(r'(?:и-?мэйл|имэйл|мэйл|өрөө|утас)',
                                                                                    first):
            # 11/30: «… тэнхимийн эрхлэгч хэн бэ» then «Түүний имэйл юу вэ» -> «… тэнхимийн эрхлэгчийн имэйл юу вэ».
            head = head[:-1] + [head[-1] + ('ын' if head[-1].casefold().endswith('л') else 'ийн')]
        elif ((with_them or re.match(r'(?:(?:яаж|хэрхэн|одоо|өнөөдөр|маргааш)\s+)?(?:уулз|холбогд)', rest.casefold())
                and not re.search(r'утас|утсан|и-?мэйл|имэйл|мэйл|хаяг|дугаар', rest.casefold()))
                and head[-1].casefold() != 'анги' and not re.search(r'(?:тай|тэй|той)$', head[-1].casefold())):
            # «Сэтгэл зүйч хаана суудаг вэ?» then «Уулзаж болох уу?» (round 16): one meets or contacts
            # someone «-тай»: «Сэтгэл зүйчтэй уулзаж болох уу?», the wording the desk's lookup reads.
            head = head[:-1] + [_comitative(head[-1])]
        return dict(rule='followup_context', previous=previous, entity=entity, rewritten=' '.join(head + [rest]))

    def _last_question(self, query):
        """The question at the end of a long story («…. Номын сан хаана байдаг вэ?») when it names a recorded thing itself
        and nothing before it is asked; anything else as written (12/25 review: a word of the story was answered)."""
        if not isinstance(query, str) or len(query) < 200:
            return query
        pieces = [piece.strip() for piece in re.split(r'(?<=[.!?？\n])\s+', query.strip()) if piece.strip()]
        last = pieces[-1]
        if (len(pieces) < 2 or any('?' in piece or '？' in piece for piece in pieces[:-1]) or not QUESTION_WORD.search(last)
                or len(last.split()) > 12 or re.search(r'(?<!\w)(?:нь|түүн\w*|тэр|энэ|үүн\w*)(?!\w)', last)):
            return query
        head = re.split(r'\s+(?=(?:хаана|хэд|хэзээ|ямар|хэн)\w*(?!\w))', last, maxsplit=1)[0]
        return last if self._thing(head) or self._named(last) or GROUP.search(self._class_code(last)[0]) else query

    def plan(self, query, previous=None):
        """Return parts to route; each keeps the visitor's original wording for the reply.
        ``previous``: the visitor's previous question, for an elliptical follow-up."""
        # Round 21: a spoken question's filler and colloquial ending first («тэгээд захирал хэн юм бэ»), so the
        # follow-up and split rules below read «захирал хэн бэ».
        stripped = spoken_form(_without_courtesy(strip_fillers(self._last_question(query)))[0])
        someone = ASK_SOMEONE.match(stripped) if self.enabled else None
        if someone and self._named(re.sub(r'\s+багш$', '', someone.group(1), flags=re.I) + ' багш'):
            stripped = _comitative(someone.group(1)) + ' уулзах гэсэн юм, ' + stripped[someone.end():]
        if self.enabled and self.class_lesson is not None:
            coded = self._class_code(stripped)[0]
            if self.class_lesson(coded):
                return dict(enabled=True, compound=False, changed=coded.strip() != (query or '').strip(),
                            parts=[dict(original=(query or '').strip(), query=coded, rewrites=[])])
        if re.search(r'(?<!\w)(?:хувийн|улсын|төрийн|захиралтай)(?!\w)', stripped, re.I) and self._everyday(stripped, sentences_only=True):
            stripped = self._everyday(stripped, sentences_only=True)     # «хувийн юм уу, улсын юм уу» is one question, not two
        # The previous question's opening is no subject either («Сайн байна уу, сэтгэл зүйч хаана суудаг вэ?»), review.
        previous = spoken_form(_without_courtesy(strip_fillers(previous))[0]) if previous else previous
        followup = (self._followup(stripped, previous)
                    if previous and not (COLLEAGUES.match(stripped.strip()) and self._person(previous))
                    and not WHO_TO_ASK.fullmatch(stripped)
                    and not (self.split_compound and len(self._split(stripped)) > 1) else None)
        if previous and WHO_TO_ASK.fullmatch(stripped) and self._named(stripped) is None:
            # Who to go to about what was just asked: the person named before, or the office of the previous question's topic.
            person = self._person(previous)
            rewritten = (person + 'тай яаж уулзах вэ?' if person
                         else previous.strip().rstrip(' ?？.!') + ' — энэ талаар хэнд хандах вэ?')
            followup = dict(rule='who_to_ask', previous=previous, entity=person, rewritten=rewritten)
        asked = followup['rewritten'] if followup else stripped
        # «… — энэ талаар хэнд хандах вэ?» carries the previous question's words as its topic: one question, not split.
        originals = (self._split(asked) if self.split_compound and not (followup and followup['rule'] == 'who_to_ask')
                     else [asked.strip()])
        # «Утас, имэйл» after a person or an office asks about them, not about the school.
        about_named = (previous and not re.search(r'(?<!\w)(?:сургуул|коллеж|шмтк)', asked, re.I)
                       and (self._person(previous) or self._named(previous)))
        listed = (self._topic_list(asked) if self.enabled and self.split_compound and not followup and not about_named else [])
        originals = listed or originals
        routed = list(originals)
        # The previous question's person or thing for a follow-up too long for the rule above (11/28 (2)); a
        # message that names someone or something of its own starts afresh.
        seed = (previous if previous and not followup and self._named(stripped) is None
                and (self._person(previous) or self._named(previous)
                     or (self._subject(previous) and len(self._subject(previous).split()) <= 4
                         and not NOT_A_SUBJECT.search(self._subject(previous)))) else None)
        if listed:
            pass                    # each is a whole question already
        elif len(originals) > 1:
            # Distributed parallel parts already carry the subject; others may inherit it.
            distributed = self._distribute(originals)
            routed = distributed if distributed != originals else self._inherit(originals, seed)
            # 12/21 review: «элсэхэд ямар бичиг баримт бүрдүүлэх вэ хэзээ бүртгэл эхлэх вэ» — a later part about
            # «бүртгэл» with no subject of its own is the admission's registration the earlier part named, not a news
            # item about another registration.
            for index in range(1, len(routed)):
                if (any(re.search(r'(?<!\w)элс', earlier, re.I) for earlier in originals[:index])
                        and not re.search(r'(?<!\w)элс', routed[index], re.I)):
                    routed[index] = re.sub(r'(?<!\w)(бүртгэл)(?!\w)', r'элсэлтийн \1', routed[index], count=1, flags=re.I)
            # 12/24: «Сургуулийн хаяг хаана вэ, хэдэн цагт ажилладаг вэ» — the hours are the school's, not the address's.
            routed = [re.sub(r'^((?:манай\s+|танай\s+)?(?:сургуул|коллеж|шмтк)[\w-]*)\s+(?:хаяг|байршил|утас|имэйл|и-?мэйл)\w*\s+(?=хэд\w*\s+цаг)',
                             r'\1 ', part, flags=re.I) if index and part != originals[index] else part
                      for index, part in enumerate(routed)]
        elif seed:
            routed = self._inherit(originals, seed)
        parts = []
        for original, text in zip(originals, routed):
            rewrites = []
            normalized = normalize_wording(text)
            if normalized != text:
                rewrites.append(dict(rule='wording', text=text, value=normalized))
                text = normalized
            if self.enabled:
                # 11/26: typing without vowels, a department head by its short name, then an everyday wording of
                # the whole sentence («энэ яадаг сургууль вэ», «төлбөр», «604 хаана байдаг вэ»).
                for rule in (self._unvowelled, self._wording_forms, self._department_head):
                    text, rewrite = rule(text)
                    rewrites += [rewrite] if rewrite else []
                # Also the part's own words when the subject it inherited is the school itself («сургуульд энд
                # сурснаар …», the user's test, 11/26). Any other inherited subject stays: «Дотуур байр байдаг уу?
                # Орохдоо юу бүрдүүлэх вэ?» asks about the dormitory (code review 11/26).
                everyday = self._everyday(text)
                if everyday is None and text != original and len(original.split()) >= 3:
                    own = set(_words(original))
                    added = [word for word in _words(text) if word not in own]
                    if added and all(word.startswith(('сургуул', 'коллеж', 'шмтк')) for word in added):
                        everyday = self._everyday(normalize_wording(original), sentences_only=True)
                if everyday is not None:
                    rewrites.append(dict(rule='everyday_wording', text=text, value=everyday))
                    parts.append(dict(original=original, query=everyday, rewrites=rewrites))
                    continue
            # «Сургуулийн тодорхойлолт авах гэсэн юм» (round 9): at the desk, a wish to get a paper
            # asks where it is issued.
            wish = REQUEST.fullmatch(text.strip()) or PAPER_HOW.fullmatch(text.strip())
            if wish and not QUESTION_WORD.search(wish.group(1)):
                rewrites.append(dict(rule='request', text=text, value=wish.group(1) + ' хаанаас авах вэ?'))
                text = wish.group(1) + ' хаанаас авах вэ?'
            # 11/28 (4), the user: «хүүхэд маань КУ-2 ангид сурдаг» (no question) got «тодруулна уу»; asking back is right, but
            # ask what the visitor wants to know about the thing they named.
            about = (self._statement_about(original, text)
                     if len(originals) == 1 and not CLASS_ALONE.fullmatch(text.strip().rstrip(' ?？.!')) else None)
            if about:
                rewrites.append(dict(rule='statement_about', text=text, value=about))
                parts.append(dict(original=original, query=about + ' — юу мэдэх вэ?', rewrites=rewrites))
                continue
            if self.class_groups:
                for rule in (self._class_code, self._class_group, self._class_contact, self._class_meet, self._class_day,
                             self._class_intent,
                             self._office):
                    text, rewrite = rule(text)
                    rewrites += [rewrite] if rewrite else []
                # 11/28 (6) sweep: «ку2 ийн хуваарь» — the ending written apart from the class code.
                joined = re.sub(r'([А-ЯӨҮЁ]{2}-\d)\s+(?:ийн|ын|ний)(?!\w)', r'\1 ангийн', text)
                if joined != text:
                    rewrites.append(dict(rule='class_ending', text=text, value=joined))
                    text = joined
            office_place = self._office_place(text)
            if office_place:
                rewrites.append(dict(rule='office_place', text=text, value=office_place))
                text = office_place
            if self.staff_names:
                for rule in (self._name_after_post, self._post_subject, self._staff_name, self._teacher_intent, self._desk_wording):
                    text, rewrite = rule(text)
                    rewrites += [rewrite] if rewrite else []
            parts.append(dict(original=original, query=text, rewrites=rewrites))
        # 11/25: «… багш гэж хэн бэ, хаана суудаг вэ?» — the answer to who a person is already holds the room, the
        # e-mail and the lessons, so a later part about the same person is not answered a second time.
        # Only what that answer holds (room, e-mail, subjects): a part about another day, a phone or a meeting is
        # still asked, and names are compared whole (code review 11/25).
        described = {match.group(1).replace(' ', '').casefold() for part in parts
                     for match in [PERSON_CARD.fullmatch(part['query'].strip())] if match}
        if described and len(parts) > 1:
            covered = [PERSON_COVERED.match(part['query'].strip()) for part in parts]
            kept = []
            for part, match in zip(parts, covered):
                name = match.group(1).replace(' ', '').casefold() if match else None
                if name in described:
                    # Answered by the card: shown as one of the questions above it, not dropped from the reply.
                    card = next(item for item in parts if (PERSON_CARD.fullmatch(item['query'].strip()) or [None, ''])[1]
                                .replace(' ', '').casefold() == name)
                    if card is not part and part['original'].strip() not in card['original']:
                        card['original'] = card['original'].strip() + ' ' + part['original'].strip()
                    continue
                kept.append(part)
            parts = kept
        result = dict(enabled=self.enabled, compound=len(parts) > 1, parts=parts,
                      changed=len(parts) > 1 or any(p['query'] != query.strip() for p in parts))
        if followup:
            result['followup'] = followup
        elif seed and routed != originals:
            result['inherited'] = seed          # read with the thing the previous question was about
        return result


def context_for(result, plan=None):
    """The question the visitor's next elliptical question («Хэдэн давхарт байдаг вэ?», «Тэр хүнтэй яаж уулзах вэ?») refers
    to. 11/28 (3), the user's long chat: after «хэнд хандах вэ» → «Сургалтын алба» the next «хэдэн давхарт» knew nothing of the
    office, and after a question of three parts the page sent all three. The office named in a referral answer, else the
    last part as the planner read it; None keeps the visitor's own question."""
    if result.get('reason_code') == 'referral_office':
        office = ((result.get('referral') or {}).get('office') or '').split(' (')[0].strip()
        if office:
            return office + ' хаана байдаг вэ?'
    # An office card answering a question that named the office another way («сургалтын төлбөрөө хаана төлөх вэ» →
    # «Санхүүгийн алба: 8-р давхар …»): the next «хэдэн цагт ажилладаг вэ» is about that office.
    card = re.match(r'(?:\[[^\]]*\]\s*)?([^:\n]{2,60}):\s*\d+-р давхар', str(result.get('answer') or ''))
    if card and result.get('reason_code') == 'reception_service_lookup':
        return card.group(1).strip() + ' хаана байдаг вэ?'
    # 11/30: «… тэнхимийн эрхлэгчийн имэйл юу вэ» → «Тэнхимийн эрхлэгч Д.Түвшин …»: the next «одоо өрөөндөө байгаа юу» is
    # about that person, not about the e-mail question.
    if result.get('reason_code') in ('reception_department_email', 'reception_department_contact', 'reception_role_holder'):
        person = re.search(r'(?<![\w.])([А-ЯӨҮЁ]\.[А-ЯӨҮЁ][а-яөүё]+(?:-[А-ЯӨҮЁа-яөүё][а-яөүё]+)?)', str(result.get('answer') or ''))
        if person:
            return person.group(1) + ' багш гэж хэн бэ?'   # the wording the follow-up rules read for any staff member
    parts = (plan or {}).get('parts') or []
    if parts and plan.get('changed'):
        # Every part, so «хэнд хандах вэ» still sees the whole topic; the follow-up rules take the thing named first.
        return ' '.join(dict.fromkeys(part['query'].strip() for part in parts))[:300]
    return None


def _source_urls(result):
    urls = []
    for item in (result.get('citations') or []) + (result.get('related_sources') or []):
        url = item.get('source_url_or_filename') or item.get('url')
        if url and url not in urls:
            urls.append(url)
    return urls


def compose(query, plan, results):
    """One reply from per-part results; never merges or rewrites their answer text."""
    answered = [bool((r.get('answer') or '').strip()) for r in results]
    base = deepcopy(results[answered.index(True)] if any(answered) else results[0])
    lines, citations, related, seen = [], [], [], set()
    previous, shown = None, {}              # a line that was shown -> the block that shows it
    for part, result, ok in zip(plan['parts'], results, answered):
        asked = part['original'].strip()
        asked = asked[:1].upper() + asked[1:]  # «…, хэсэгчлэн төлж болох уу?» was echoed in lower case
        if ok and previous is not None and result['answer'].strip() == previous:
            # Two parts answered by the same stored answer show it once, under both questions (11/23, Q14).
            header, _, body = lines[-1].partition('\n')
            lines[-1] = header + ' ' + asked + '\n' + body
        elif ok:
            # A line an earlier part already showed (the room, the e-mail, «Хуваарь өөрчлөгдөж болно.») is not
            # shown a second time under the next question (11/25); what is left is that part's own answer.
            body = result['answer'].strip().split('\n')
            # The line that answers a stored question stays though it was just shown: «Ямар хичээлүүдээр шалгалт авдаг вэ» was left with
            # the subjects of the essay alone (12/30).
            first = next((line for line in body if not line.strip().endswith(':')), None) if result.get('answer_faq_id') else None
            fresh = [line for line in body if line is first or not (len(line.strip()) >= 12 and line.strip() in shown)]
            if first is not None and first.strip() in shown and all(
                    line is first or line.strip().endswith(':') or line.strip().startswith('(Эх сурвалж') for line in fresh):
                fresh = []                      # nothing of its own to add: the question joins the block above
            while fresh and not fresh[-1].strip():
                fresh.pop()
            if any(line.strip() for line in fresh):
                lines.append(asked + '\n' + '\n'.join(fresh).strip())
            elif any(line.strip() and line.strip() in shown for line in body):
                # Everything was said above: the question joins the block that says it, which need not be the last one (12/30 review).
                own = first.strip() if first is not None and first.strip() in shown else next(
                    line.strip() for line in body if line.strip() and line.strip() in shown)
                header, _, said = lines[shown[own]].partition('\n')
                lines[shown[own]] = header + ' ' + asked + '\n' + said
            else:
                lines.append(asked + '\n' + result['answer'].strip())
            for line in result['answer'].split('\n'):
                shown.setdefault(line.strip(), len(lines) - 1)
        else:
            # The page shows no note under a compound answer, so where to ask goes with the part (11/22).
            # A part the system asks back about («Аль багштай …?») asks it here too (12/25: it said «олдсонгүй»).
            reason = str(result.get('reason_code') or '')
            back = (result.get('clarification') or {}).get('question') if isinstance(result.get('clarification'), dict) else None
            if not back and (reason.startswith('clarify') or reason in (
                    'reception_time_required', 'reception_date_required', 'reception_which_class')):
                back = result.get('message')
            where = (result.get('referral') or {}).get('office')
            lines.append(asked + '\n' + (back.strip() if back else 'Энэ талаар мэдээлэл олдсонгүй.' + (' Лавлах газар: ' + where + '.' if where else '')))
        previous = result['answer'].strip() if ok else None
        for item in result.get('citations') or []:
            key = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                citations.append(item)
        related += [item for item in result.get('related_sources') or [] if item not in related]
    referral = next((r.get('referral') for r, ok in zip(results, answered) if not ok and r.get('referral')), None)
    base.update(query=query, answer='\n\n'.join(lines) if any(answered) else None,
                citations=citations, related_sources=related[:3], clarification=None,
                route='C' if all(answered) else ('C' if any(answered) else 'E'),
                reason_code='compound_parts_all_answered' if all(answered) else
                            ('compound_parts_partly_answered' if any(answered) else 'compound_parts_not_answered'),
                answer_kind='compound_parts' if any(answered) else None,
                generated=False, llm_calls=sum(r.get('llm_calls', 0) for r in results),
                parts=[dict(original=part['original'], query=part['query'], rewrites=part['rewrites'],
                            route=result.get('route'), reason_code=result.get('reason_code'),
                            answer_kind=result.get('answer_kind'), answered=ok,
                            # The part's own reply, so the knowledge tree places a table row by its unit (11/29).
                            answer=(result.get('answer') or '') if ok else '',
                            source_urls=_source_urls(result)[:3], answer_faq_id=result.get('answer_faq_id'),
                            locators=[c.get('locator') for c in result.get('citations') or [] if c.get('locator')][:3])
                       for part, result, ok in zip(plan['parts'], results, answered)])
    base['reason_codes'] = [base['reason_code']]
    if referral:
        base['referral'] = referral
        # Nothing answered: say so before where to ask (11/23, check set Q22, Q24).
        # The office stands with the part already; under the reply only the school's own phone is left to say (12/29).
        said = 'Лавлах газар: ' + str(referral.get('office') or '') + '.'
        if any(answered) and referral.get('office') and said in base['answer'] and str(referral.get('text') or '').startswith(said):
            referral = base['referral'] = dict(referral, text=referral['text'][len(said):].strip())
        base['message'] = (('' if any(answered) else 'Энэ талаар мэдээлэл олдсонгүй. ') + referral.get('text', '')).strip()
    else:
        base.pop('referral', None)
        base['message'] = ''
    base.pop('teacher_cards', None)
    return base
