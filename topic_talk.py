"""Short questions whose meaning is the subject of the talk, and matters the school's data does not hold (2026-12-24).

The same reading of 143 mistakes as dialogue_focus.py found two more causes.

1. «бүртгэл хэзээ эхлэх вэ», «шалгалт нь юу вэ», «хэдэн хувь» are whole questions to a person who has been talking about
   admission or the olympiad; the search took any page with the same words (a training course's start, an olympiad's rooms).
   ``whole_question`` gives the full wording the stored answers and tables already answer.
2. Retaking an examination, a leave, changing class, how long a book may be kept: none of the school's texts says anything
   about them, and the search showed admission results or a programme's aims instead. ``Gaps`` says that nothing was found
   and which office to ask. Each row carries the words its facts would be written with; a row whose words appear in the
   loaded texts switches itself off, so new information from the school is never hidden behind it.

No model and no facts here: only wordings.
"""
from pathlib import Path
import re
import sqlite3

ADMISSION, OLYMPIAD, SCHOLARSHIP, CLUB, CANTEEN, DORMITORY, STUDY, PAPER, FEE = (
    'admission', 'olympiad', 'scholarship', 'club', 'canteen', 'dormitory', 'study', 'paper', 'fee')
SUBJECTS = (ADMISSION, OLYMPIAD, SCHOLARSHIP, CLUB, CANTEEN, DORMITORY, STUDY, PAPER, FEE)
RETAKE = (r'дахин\s+(?:шалгалт|суралц|үзэх|өгөх|өгч|сурах)|нөхөн\s+шалгалт|(?<![\w-])[fф]\s+(?:ав|үнэлгээ|дүн)|'
          r'(?:шалгалт|хичээл)(?:ад|анд|д|т)?\s+(?:уна(?:ч|в|с|х|л|г|ж|ад|\b)|тэнц(?:эх)?гүй|тэнцээгүй)|^\s*(?:хэрэв\s+)?уна(?:вал|чихвал|сан\s+бол)')
LEAVE = (r'(?:жилийн|эрүүл\s+мэндийн)\s+чөлөө|(?<!\w)чөлөө\s+(?:ав|хүс)|сургуулиас\s+(?:гар(?:ах|вал|ъя)|хас)|'
         r'анги(?:а|аа|ийг|ийгээ)?\s+(?:соли|сольж)')
# The subject a message opens; the first that fits. A message with none keeps the subject before it.
TOPICS = tuple((name, re.compile(pattern)) for name, pattern in (
    (STUDY, RETAKE + '|' + LEAVE),
    (PAPER, r'тодорхойлолт|лавлагаа|дүнгийн\s+(?:хуулга|жагсаалт)'),
    (OLYMPIAD, r'олимпиад'), (SCHOLARSHIP, r'тэтгэл(?:эг|г)'), (DORMITORY, r'дотуур\s+байр|оюутны\s+байр'),
    (CLUB, r'(?<!\w)клуб|дугуйлан|робокон|секц'), (CANTEEN, r'гуанз|(?<!\w)хоол|цайны\s+газар|буфет|кафе'),
    (ADMISSION, r'(?<!\w)эссэ|элс(?:эх|элт|эж|ье|ээд|вэл)|бүртгүүл|бүртгэл|2\s*-?\s*р\s+курст|шилжиж\s+(?:орж|сурч)|анги\s+төгс|инженерт?\s+(?:орох|орж|оръё)'),
    (FEE, r'(?<!хө)төлбөр|хөнгөлөлт')))      # not the end of «хөтөлбөр» (12/25)
END = r'(?:\s+(?:вэ|бэ|уу|үү|юу|юм|бол|гэж|байна))*'
_THEN = r'(?:(?:за|харин|тэгвэл|тэгээд|нөгөө|тэгэхээр)\s+)*'
PROGRAMMES = (('механик', 'Механик инженерийн тэнхимийн талаар танилцуулна уу.'),
              ('хими', 'Химийн инженерийн тэнхимийн талаар танилцуулна уу.'),
              ('барилг', 'Барилгын инженерийн тэнхимийн талаар танилцуулна уу.'),
              ('цахилгаа', 'Цахилгаан электроникийн инженерийн тэнхимийн талаар танилцуулна уу.'),
              ('компьютер', 'Компьютерын ухааны тэнхимийн талаар тайлбарлана уу.'))
_NAME = r'(механик|хими|барилг|цахилгаа|компь?ютер)\w{0,6}'
_KIND = r'(?:\s+(?:инженер|ухаан|электроник|дэд|бүтц)\w*)*'
ABOUT_PROGRAMME = re.compile(_THEN + _NAME + _KIND + r'(?:\s+(?:тэнхим|хөтөлбөр|мэргэжил|мэргэжл|анги)\w*)?\s+(?:нь\s+)?'
                             r'(?:ямар(?:\s+(?:юм|байдаг|мэргэжил|хөтөлбөр))?|(?:талаар|тухай)(?:\s+(?:дэлгэрэнгүй|мэдээлэл))?(?:\s+(?:өгөөч|хэлээч|хэлж\s+өгөөч))?)' + END)
DIFFERENCE = re.compile(_THEN + _NAME + _KIND + r'(?:\s*,\s*|\s+(?:болон|ба|хоёр|эсвэл)?\s*)' + _NAME + _KIND
                        + r'(?:\s+(?:хоёр|хоёрын|мэргэжл|хөтөлбөр)\w*)*\s+(?:ялгаа\w*|юугаараа\s+ялгаатай|аль\s+нь\s+(?:дээр|сайн|тохир)\w*(?:\s+\w+)?)(?:\s+нь)?(?:\s+юу)?' + END)
FEE_QUESTION = 'Сургалтын төлбөр хэд вэ?'
EXAM_QUESTION = 'Элсэлтийн шалгалт ямар байдаг вэ?'
SECOND_COURSE = '10-р анги төгссөн бол 2-р курст элсэж болох уу?'
DISCOUNT = 'Олимпиадад байр эзэлбэл төлбөрийн хөнгөлөлт хэдэн хувь вэ?'
SCHOLARSHIP_HOW = 'Монбүшёо тэтгэлэгт яаж хамрагдах вэ?'
CANTEEN_QUESTION = 'Сургууль дээр гуанз бий юу?'
WHOM = r'хэнд\s+(?:ханд|хэл)\w+|(?:хаана|хаашаа)\s+ханд\w+|хэнтэй\s+(?:уулз|холбогд|ярь)\w+|хэн\s+хариуцдаг'
# (the subjects it needs, or None for any; the whole message; the question it means)
WHOLE = tuple((topics, re.compile(_THEN + '(?:' + pattern + ')' + END), question) for topics, pattern, question in (
    (None, r'(?:онлайн\s+|цахим\s+|элсэлтийн\s+)?бүртгэл(?:\s+нь)?\s+(?:хэзээ|хэдийд|хэдэн\s+сард)(?:\s+(?:эхл|бол|дуус|хаагд|нээгд)\w*)?', 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'),
    ((ADMISSION, FEE, None), r'(?:хэзээ|хэдийд|хэдэн\s+сард)\s+бүртгүүл\w*|бүртгүүлэх\s+хугацаа(?:\s+нь)?(?:\s+хэзээ)?', 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'),
    # «тэтгэлэг нь?», «дотуур байр байгаа юу» after a discount and «ярилцлага нь?» after the essay repeated the earlier
    # answer (12/25): a subject said alone is asked by itself.
    (None, r'(?:дотуур|оюутны)\s+байр(?:\s+(?:нь|чинь))?(?:\s+(?:байдаг|байгаа|бий))?', 'Дотуур байр байдаг уу?'),
    (None, r'тэтгэлэг(?:\s+(?:нь|чинь))?(?:\s+(?:байдаг|байгаа|бий))?', 'Ямар тэтгэлэг байдаг вэ?'),
    ((ADMISSION, FEE), r'ярилцлага(?:\s+(?:нь|чинь))?(?:\s+(?:ямар|яадаг|яах))?', 'Элсэлтийн ярилцлага ямар байдаг вэ?'),
    ((ADMISSION, FEE), r'(?:онлайн\s+|цахим\s+)?бүртгэл(?:\s+(?:нь|чинь))', 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'),
    ((ADMISSION, FEE), r'(?:төлбөрийн\s+)?хөнгөлөлт(?:\s+(?:нь|чинь))?(?:\s+(?:байдаг|байгаа|бий))?', 'Сургалтын төлбөрийн хөнгөлөлт байдаг уу?'),
    (None, r'номын\s+сан(?:\s+(?:нь|чинь))', 'Номын сан хаана байдаг вэ?'),
    (None, r'байр(?:\s+нь)?\s+(?:байдаг|байгаа|бий|байна|өгдөг|гаргаж\s+өгдөг)', 'Дотуур байр байдаг уу?'),
    # «танай сургуульд сурмаар байна», «би оюутан болох гэсэн юм»: a wish, not a question; how to apply is what is meant.
    (None, r'(?:(?:би|бид|хүү|охин|хүүхэд|дүү|маань|минь|манай|хүүхдээ|хүүгээ|охиноо|танайд|энд|(?:танай\s+|энэ\s+)?(?:сургуульд|коллежид|шмтк-?д))\s+)*'
           r'(?:элс(?:эхийг|эх|ье|мээр|үүлэх|үүлье)|сур(?:ахыг|ах|ъя|маар|гах|гая)|оюутан\s+бол(?:ох(?:ыг)?|моор|ъё)|(?:элсэхийн|оюутан\s+болохын|сурахын)\s+тулд)'
           r'(?:\s+(?:хүсэж|хүсэлтэй|гэсэн|гэж|бодож|байна|байгаа|юм|юмаа|яах|яадаг|яаж|вэ))*', 'Сургуульд яаж элсэх вэ?'),
    (None, r'дэд\s+захирал(?:\s+нь)?(?:\s+хэн)?', 'Дэд захирал хэн бэ?'),
    ((CLUB,), r'(?:(?:манай|танай)\s+)?(?:сургууль|коллеж|оюутнууд|оюутан)(?:\s+нь)?\s+(?:оролцдог|ордог|явдаг)', 'Сургууль дээр ямар клуб байдаг вэ?'),
    ((FEE,), WHOM, 'Сургалтын төлбөрийн талаар хэнд хандах вэ?'),
    ((SCHOLARSHIP,), WHOM, 'Тэтгэлгийн талаар хэнд хандах вэ?'), ((CLUB,), WHOM, 'Клубийн талаар хэнд хандах вэ?'),
    ((DORMITORY,), WHOM, 'Дотуур байрны талаар хэнд хандах вэ?'), ((ADMISSION,), WHOM, 'Элсэлтийн талаар хэнд хандах вэ?'),
    (None, r'(?:шилжиж\s+|шилжин\s+)?2\s*-?\s*р\s+курст\s+(?:шилжиж\s+|шилжин\s+|шууд\s+)?(?:орж|элсэж|сурч|суралцаж)\s+(?:болох|болно)', SECOND_COURSE),
    ((ADMISSION, None), r'10\s*-?\s*(?:р|дугаар)?\s+анги(?:а|ийг)?\s+төгс\w+(?:\s+бол)?\s+(?:(?:орж|элсэж|сурч)\s+)?(?:болох|болно)', SECOND_COURSE),
    ((ADMISSION,), r'шалгалт(?:\s+нь)?\s+(?:юу|ямар|өөр|юунаас)(?:\s+(?:юу|байдаг|хичээлээс))?', EXAM_QUESTION),
    (None, r'(?:\w+\s+){1,7}шалгалт\s+нь\s+өөр', EXAM_QUESTION),
    ((ADMISSION,), r'шалгалт(?:\s+нь)?\s+хэзээ(?:\s+(?:болох|болдог|авах))?', 'Элсэлтийн шалгалт хэзээ болдог вэ?'),
    ((ADMISSION,), r'(?:ямар\s+)?(?:бичиг(?:\s+баримт)?|материал)\s+(?:бүрдүүлэх|хэрэгтэй|шаардлагатай|өгөх)', 'Элсэхэд ямар бичиг баримт хэрэгтэй вэ?'),
    (None, r'олимпиад\w*\s+(?:түрүүл|байр\s+эзэл|байр\s+эзл|медаль\s+ав|амжилт\s+гарга)\w*(?:\s+бол)?(?:\s+(?:яах|хөнгөлөлт\w*|ямар\s+хөнгөлөлт\w*)\w*(?:\s+\w+)?)?', DISCOUNT),
    ((OLYMPIAD, FEE), r'хэдэн\s+(?:хувь|процент)\w*(?:\s+хөнгөлөлт\w*)?|хөнгөлөлт(?:\s+нь)?\s+(?:хэд|хэдэн\s+хувь)', DISCOUNT),
    ((SCHOLARSHIP,), r'(?:яаж|хэрхэн)\s+(?:авах|авдаг|хамрагд\w+|өргөдөл\s+гарга\w+)|хэдэн\s+(?:хувь|процент)\w*|хэн\s+(?:авах|авдаг|хамрагд\w+)(?:\s+боломжтой)?', SCHOLARSHIP_HOW),
    (None, r'(?:сургуулийн\s+)?(?:гуанз|хоолны\s+газар|цайны\s+газар|буфет|хоолны\s+танхим)(?:\s+нь)?\s+(?:хаана|хэдэн\s+давхарт|хэддүгээр\s+давхарт)(?:\s+(?:байдаг|байрладаг|байна))?', CANTEEN_QUESTION),
    ((CANTEEN,), r'(?:хэдэн|хэддүгээр)\s+давхарт(?:\s+(?:байдаг|байна))?|хаана(?:\s+(?:байдаг|байна))?', CANTEEN_QUESTION),
    (None, r'(?:үдийн\s+)?цайны\s+(?:цаг|завсарлага)(?:\s+нь)?\s+(?:хэзээ|хэдэн\s+цагт|хэдээс|хэдэд)(?:\s+(?:эхл|дуус|бол)\w*)?', 'Үдийн цайны цаг хэзээ вэ?'),
    (None, r'(?:өвлийн\s+|зуны\s+|улирлын\s+)?амралт(?:\s+нь)?\s+(?:хэзээ|хэдний\s+өдөр|хэдэнд)(?:\s+(?:эхл|бол|ав|дуус|тар)\w*)?', 'Улирал хэзээ дуусах вэ?'),
    (None, r'(?:англи|япон|гадаад)\s+хэлний\s+(?:кабинет|өрөө|танхим)(?:\s+нь)?\s+(?:хаана|хэдэн\s+давхарт|хэд)(?:\s+(?:байдаг|байна|байрладаг))?', 'Хэлний кабинет хаана байдаг вэ?'),
))
FEE_WORDS = frozenset('''нь нөгөө энэ тэр мэргэжилд мэргэжлийн мэргэжлээс коллежийн сургуулийн сургалтын инженерийн ангид ангийн жилийн жилд нэг хэд хэдэн
 төгрөг вэ бэ уу үү юу адил ижил ялгаатай өөр байдаг харин тэгвэл за юм бол хэдийг төлөх төлдөг'''.split())
UNCLEAR = frozenset(('цаг', 'үнэ', 'хаана', 'хэзээ', 'хэн', 'хэд', 'яаж', 'яагаад', 'юу', 'ямар', 'өөр', 'тэгээд', 'дараа нь', 'аль нь',
                     'яах вэ', 'юу вэ', 'гэж юу', 'гэж юу вэ', 'үнэ нь', 'цаг нь', 'хэдэн цагт', 'хэд вэ', 'хаана вэ', 'хэзээ вэ', 'хэн бэ',
                     'нөгөө нь', 'эхнийх нь', 'хэдэн хувь', 'тодорхойлолт', 'шалгалт', 'багш хаана байдаг вэ', 'багш хаана вэ',
                     'багш хаана байна'))
CLASS_CODE = re.compile(r'(?<![\w-])([а-яөү]{2})\s?-?\s?([1-9])(?![\w-])')

WHICH_CLASS = re.compile(r'([1-5])\s*-?\s*(?:р|дугаар|дүгээр)\s+курс(?:ийнхэн|ийнхан|ынхан|ийн|ын|т)?(?:\s+(?:оюутн|сурагч)\w*)?'
                         r'(?:\s+(?:өнөөдөр|маргааш|нөгөөдөр|одоо|(?:даваа|мягмар|лхагва|пүрэв|баасан)(?:\s+гар(?:а|и)г)?(?:т|ийн)?))?'
                         r'(?:\s+(?:ямар|хэдэн\s+цагт|хэдээс|хэдэд|хаана))?\s+(?:хичээл(?:тэй|лэдэг|ийн\s+хуваарь)?|хуваарь)(?:\s+(?:ордог|орох|байгаа|ямар|хаана))?' + END)


def _plain(text):
    return ' '.join(re.sub(r'[?？!.;:…«»"“”()]+', ' ', text or '').casefold().split())


def topic_of(text, before=None):
    """The subject a message is about; without words of its own, the one before."""
    plain = _plain(text)
    own = next((name for name, pattern in TOPICS if pattern.search(plain)), None)
    # «төлбөр нь хэд вэ» in a talk about admission or a dormitory asks about that; the subject stays.
    return before if own is None or (own == FEE and before not in (None, OLYMPIAD, CANTEEN)) else own


def other_subject(text, before, answer):
    """Whether a message names a subject of its own that the answer found together with the question before never speaks of:
    «дотуур байр» shares only the word «байр» with «I байр 50%» (12/25)."""
    own = topic_of(text)
    if own not in (OLYMPIAD, SCHOLARSHIP, CLUB, CANTEEN, DORMITORY, PAPER) or own == topic_of(before):
        return False
    return not dict(TOPICS)[own].search((answer or '').casefold())


_POINTS_BACK = re.compile(r'(?<!\w)(?:нь|тэнд|тэндээс|тэндхийн|түүн\w*|тэдн?\w*|тэдгээр\w*|үүн\w*|тэр|энэ|нөгөө\w*)(?!\w)')
# What the thing before has of its own: a teacher's e-mail, a scholarship's documents, a programme's length.
_ITS_ADDRESS = re.compile(r'(?<!\w)(?:утас|утсан|и-?мэйл|имейл|мэйл|хаяг|өрөө|тоот|давхар|цаг|хуваарь|эрхлэгч|уулз|холбоо\s+бар|холбогд)\w*')
_ITS_CONDITIONS = re.compile(r'(?<!\w)(?:бичиг|баримт|материал|шаардлага|хугацаа|гэрээ|сонголт|хөнгөлөлт|тэнц|бүрдүүл|бүртг|элс|орж|орох|авдаг|авах|үнэгүй|хэнд)\w*')
_ITS_STUDY = re.compile(r'(?<!\w)(?:жил|төгс|ажил|сур|үздэг|үзэх|хичээл|лаборатор|онцлог|орчин|диплом|зэрэг|боловсрол|боломж|цалин|дадлага|кредит)\w*')
_THE_SCHOOLS = re.compile(r'(?<!\w)(?:танай|танайд|манай|сургуул|коллеж|шмтк)\w*')
_PROGRAMME = re.compile(r'(?<!\w)' + _NAME)


def stands_alone(text, before=None, previous=None):
    """Whether a message that names a stored answer of its own is asked as typed, not with the thing before it (12/26):
    «Ямар ямар мэргэжлээр сургадаг вэ?» after the fee was read as «Сургалтын төлбөр ямар ямар мэргэжлээр …» and got the fee
    again; 54 of the 94 stored wordings joined this way lost their answer. What the thing before may have of its own stays
    with it: «имэйл хаяг» after a teacher, «ямар бичиг баримт» after a scholarship, «төгсөөд хаана ажиллах вэ» after a
    programme. ``before``: the subject of the talk; ``previous``: the question just before."""
    plain = _plain(text)
    if _THE_SCHOOLS.search(plain):
        return True
    if _POINTS_BACK.search(re.sub(r'^\S+\s+\S+\s+нь(?!\w)', '', plain)) or _ITS_ADDRESS.search(plain):
        return False            # «сургалтын онцлог нь юу вэ» names its thing before «нь»; «онцлог нь юу вэ» does not
    if before in (OLYMPIAD, SCHOLARSHIP, CLUB, DORMITORY, PAPER, STUDY) and topic_of(text) in (None, FEE, before) and _ITS_CONDITIONS.search(plain):
        return False
    return not (_PROGRAMME.search(_plain(previous)) and not _PROGRAMME.search(plain)
                and _ITS_STUDY.search(plain) and not re.search(r'(?<!\w)мэргэж', plain))


def whole_question(text, topic=None, previous=None):
    """The full question a short or everyday message means, or None. ``topic``: what the talk was about before it;
    ``previous``: the question just before."""
    plain = _plain(text)
    if topic == ADMISSION and previous and topic_of(previous) == FEE and re.fullmatch(_THEN + '(?:' + WHOM + ')' + END, plain):
        topic = FEE         # admission, then «хувааж төлж болох уу» · «хэнтэй уулзах вэ»: the office of the fee, not of admission
    if not plain or len(plain) > 120:
        return None
    words = plain.replace(',', ' ').split()
    if (any(word.startswith('төлбөр') for word in words) and topic not in (STUDY, PAPER, DORMITORY, CLUB)
            and all(word in FEE_WORDS or word.startswith('төлбөр') for word in words)
            and (len(words) > 1 or topic) and not {'төлөх', 'төлдөг'} & set(words)):
        # Someone about to apply pays two things: the registration first, then the year's fee.
        return FEE_QUESTION + ' Бүртгэлийн хураамж хэд вэ?' if topic == ADMISSION else FEE_QUESTION
    if topic == FEE and re.fullmatch(_THEN + r'(?:инженерийн|\w+\s+инженерийн|\w+)\s+анги(?:д|ийн)' + END, plain):
        return FEE_QUESTION
    for topics, pattern, question in WHOLE:
        if (topics is None or topic in topics) and pattern.fullmatch(plain):
            return question
    about = ABOUT_PROGRAMME.fullmatch(plain)
    if about:
        return next(question for stem, question in PROGRAMMES if _stem(about.group(1)) == stem)
    pair = DIFFERENCE.fullmatch(plain)
    if pair and _stem(pair.group(1)) != _stem(pair.group(2)):
        return ' '.join(question.rstrip('.') + '?' for name in pair.groups() for stem, question in PROGRAMMES if _stem(name) == stem)
    return None


def _stem(name):
    return 'компьютер' if name.startswith('комп') else name


class Gaps:
    """Matters no text of the school speaks of: an honest «not found» with the right office instead of a look-alike page."""
    # (what is asked, the subjects a bare wording needs, the office rule's own words, the words its facts would hold)
    ROWS = tuple((re.compile(pattern), topics, hint, evidence) for pattern, topics, hint, evidence in (
        (RETAKE, None, 'шалгалт', ('дахин шалгалт', 'нөхөн шалгалт', 'дахин суралц')),
        (LEAVE, None, 'чөлөө авах', ('жилийн чөлөө', 'чөлөө авах', 'анги солих', 'сургуулиас гарах')),
        (r'(?<!\w)ном\w*\s+(?:хэд(?:эн)?|хэр)\s+(?:хоног|удаан|өдөр)|(?:хэд|хэдэн)\s+ном\s+(?:авч|зээл)|(?<!\w)ном\s+(?:буцаа|хоцр)', None,
         'номын сан', ('ном зээл', 'ном буцаа')),
        (r'(?:жишиг|жишээ)\s+(?:даалгавар|тест|шалгалт)|даалгаврын\s+сан|(?:өмнөх|өнгөрсөн)\s+(?:жил|он)\w*\s+(?:даалгавар|тест)', None,
         'шалгалт', ('жишиг даалгавар', 'даалгаврын сан')),
        (r'^(?:тэр\s+|энэ\s+|үүнд\s+)?(?:төлбөртэй(?:\s+юу)?|төлбөр(?:\s+нь)?(?:\s+хэд)?|үнэ(?:\s+нь)?(?:\s+хэд)?)(?:\s+(?:вэ|бэ|юу))?$', (STUDY, PAPER), 'төлбөр', ()),
        (r'^(?:ямар\s+)?(?:бичиг(?:\s+баримт)?|материал)\s+(?:хэрэгтэй|бүрдүүлэх|өгөх)(?:\s+(?:вэ|бэ))?$', (STUDY,), 'чөлөө авах', ()),
        (r'^(?:би\s+|бид\s+|тэнд\s+)?(?:яаж|хэрхэн|хаана)\s+(?:элсэх|орох|бүртгүүлэх|нэгдэх)(?:\s+(?:вэ|бэ))?$', (CLUB,), 'клуб', ()),
        (r'клуб\w*\s+(?:яаж|хэрхэн|хаана)\s+(?:элсэх|орох|бүртгүүлэх|нэгдэх)', None, 'клуб', ('клубт элсэх', 'клубт бүртгүүлэх')),
    ))
    TERM_EXAM = re.compile(r'(?:улирлын\s+)?(?:(?:математик|физик|хими|биологи|(?:англи|япон|монгол)\s+хэл)(?:ийн|ний|ын)\s+)?шалгалт(?:\s+нь)?\s+'
                           r'(?:хэзээ|хэдэнд|хаана|хэдний\s+өдөр)(?:\s+(?:болох|эхлэх|дуусах|авах|болдог))?' + END)
    # «дүн хэзээ гарах вэ», «унавал яах вэ» in a talk about lessons gave the entrance results (12/25).
    TERM_MARK = re.compile(r'(?:(?:улирлын|шалгалтын|миний)\s+)*(?:дүн(?:\s+нь)?\s+(?:хэзээ|хэдэнд)\s+(?:гарах|гардаг|гарна)|(?:шалгалтад\s+)?унавал\s+яа(?:х|даг))' + END)

    def __init__(self, texts=(), tables=None):
        joined = '\n'.join(text.casefold() for text in texts if isinstance(text, str))
        self.rows = [row for row in self.ROWS if not any(words in joined for words in row[3])]
        self.groups = sorted(one.group for one in tables.classes) if tables is not None else []
        self.vice_known = tables is not None and any('дэд захирал' in person.role.casefold() for person in tables.staff)
        self.tables = tables

    def find(self, text, topic=None):
        """dict(message, hint) when nothing in the school's data can answer this, else None."""
        plain = _plain(text)
        if not plain or len(plain) > 200:
            return None
        for pattern, topics, hint, _ in self.rows:
            if (topics is None or topic in topics) and pattern.search(plain):
                return dict(message='Энэ талаар мэдээлэл олдсонгүй.', hint=hint)
        if topic != ADMISSION and self.TERM_EXAM.fullmatch(plain):
            return dict(message='Улирлын шалгалтын хуваарь энд алга. Элсэлтийн шалгалтын тухай бол «Элсэлтийн шалгалт хэзээ болдог '
                                'вэ?» гэж асууна уу.', hint='шалгалт')
        if topic != ADMISSION and self.TERM_MARK.fullmatch(plain):
            return dict(message='Хичээлийн шалгалт, дүнгийн тухай мэдээлэл энд алга. Элсэлтийн шалгалтын тухай бол «Элсэлтийн шалгалтын '
                                'дүн хэзээ гарах вэ?» гэж асууна уу.', hint='шалгалт')
        if self.tables is None:
            return None
        if not self.vice_known and re.search(r'(?<!\w)дэд\s+захир(?:а)?л', plain):
            return dict(message='Ажилтны жагсаалтад «дэд захирал» гэсэн албан тушаал алга.', hint='')
        course = WHICH_CLASS.fullmatch(plain)
        if course:
            of = sorted(one.group for one in self.tables.classes if str(one.course) == course.group(1))
            if len(of) > 1:             # «1-р курс өнөөдөр хичээлтэй юу»: five classes, five timetables
                return dict(message=f'{course.group(1)}-р курс {len(of)} ангитай: ' + ', '.join(of) + '. Аль ангийг асууж байна вэ?',
                            hint='', reason='reception_which_class')
        code = CLASS_CODE.search(plain)
        if code and self.groups and (re.fullmatch(CLASS_CODE.pattern, plain) or re.search(r'(?<!\w)анги|хуваарь|хичээл', plain)):
            name = code.group(1).upper() + '-' + code.group(2)
            known = {group.split('-')[0] for group in self.groups}
            # Two letters and a digit that is no class: a near miss of a real code, not a word of the question. «анги нь
            # 4 жил», «би 9 анги төгссөн»: a space alone does not make a code, except the whole message or a real head
            # that is no everyday word (code review).
            joined = ' ' not in code.group() or len(plain) <= 5
            if name not in self.groups and (joined or code.group(1) != 'би') and (
                    code.group(1).upper() in known or joined and (re.search(r'(?<!\w)анги', plain) or len(plain) <= 5)):
                return dict(message=f'{name} гэсэн анги хуваарьт алга. Ангийн кодууд: ' + ', '.join(self._codes()) + '.', hint='анги')
        return None

    def _codes(self):
        letters = {}
        for group in self.groups:
            head, _, number = group.partition('-')
            letters.setdefault(head, []).append(number)
        return [f'{head}-{min(numbers)}…{head}-{max(numbers)}' if len(numbers) > 1 else f'{head}-{numbers[0]}'
                for head, numbers in letters.items()]


def about_term_exams(text, topic=None):
    """«дүн хэзээ гарах вэ» after a teacher's card is no question about that teacher (12/25)."""
    return topic != ADMISSION and any(one.fullmatch(_plain(text)) for one in (Gaps.TERM_EXAM, Gaps.TERM_MARK))


def somebody_else(text):
    """«үгүй, өөр хүн», «биш ээ өөр багш»: not the one just shown, and no name of the right one."""
    return re.fullmatch(r'(?:(?:үгүй|биш|буруу)(?:\s*ээ)?,?\s+)*(?:өөр|тэр\s+биш,?\s+өөр)\s+(?:хүн|багш|анги)(?:ийг|ний|ийн|аас|ийнх)?'
                        r'(?:\s+(?:асуу\w+|хэлсэн|гэсэн|байна|юм|шүү|дээ))*', _plain(text)) is not None


def unclear(text, talk=False):
    """A crumb with no subject before it («цаг», «дараа нь»): any page would fit it, so the visitor is asked to say more.
    ``talk``: whether something was talked about before; then only what no talk explains."""
    plain = _plain(text)
    if re.fullmatch(r'(?:үгүй\s+)?(?:тэр|энэ)\s+биш(?:\s+(?:ээ|шүү|шүү\s+дээ|дээ))?|\d{1,2}', plain):
        return True         # «4» was the fourth-years' greeting, «тэр биш» any page (12/25 review)
    return not talk and (plain in UNCLEAR or re.fullmatch(r'[1-5]\s*-?\s*(?:р|дугаар|дүгээр)\s+курс', plain) is not None)


def texts_of(database):
    """Every text a content or website database holds, for ``Gaps``."""
    connection = sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)
    try:
        found = []
        for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE '%fts%'").fetchall():
            columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")') if 'TEXT' in (row[2] or '').upper()]
            for column in columns:
                found += [row[0] for row in connection.execute(f'SELECT "{column}" FROM "{table}" WHERE length("{column}") > 20')]
        return found
    finally:
        connection.close()
