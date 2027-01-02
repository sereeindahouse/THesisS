"""Small, validated reception tables. No database, network or model dependency.

Only an explicit opt-in config loads a local dataset. Timetable entries describe
scheduled activity, never a person's observed or confirmed physical location.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, replace
from collections import Counter
from datetime import date, datetime, timedelta
import io
import json
from pathlib import Path, PurePosixPath
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

import desk_questions


CONFIG_PATH = 'config/reception-tables.json'
SCHEMA = {
    'rooms': ('floor', 'name'),
    # Real school lists often lack an office or meeting hours; those stay
    # optional and are answered as "not recorded", never guessed.
    'staff': ('name', 'department'),
    'classes': ('group', 'room'),
    'timetable': ('day', 'time', 'group', 'room', 'teacher'),
}
OPTIONAL_SCHEMA = {
    'rooms': ('purpose', 'department', 'services'),
    'staff': ('role', 'room', 'office_hours', 'email'),
    'classes': ('course', 'department', 'teacher'),
    'timetable': ('subject',),
}
MAX_SERVICES = 16
MAX_SERVICES_CELL = 8192
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
MAX_CELL = 300
_DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
_MN_DAYS = ('даваа', 'мягмар', 'лхагва', 'пүрэв', 'баасан', 'бямба', 'ням')
_DAY_LOOKUP = {**{day: i for i, day in enumerate(_DAYS)},
               **{day: i for i, day in enumerate(_MN_DAYS)}}
_RELATIVE_DAYS = {'өнөөдөр': 'өнөөдрийн', 'маргааш': 'маргаашийн', 'нөгөөдөр': 'нөгөөдрийн'}


def _floor_number(word):
    """«2», «2-р», «хоёр», «хоёрдугаар», «аравдугаар» -> the floor number; «хонгил» -> -1 (every level
    below ground, see floor_rooms); None otherwise."""
    word = ((word or '').casefold().split() or [''])[0]   # the floor word before «давхарт»
    if word.startswith('хонгил'):
        return -1
    digits = re.match(r'(\d{1,2})', word)
    if digits:
        return int(digits.group(1))
    # 12/09 code review #15: «Эхний давхарт юу байдаг вэ?» was «бүртгэгдээгүй»; «гуравдахь», «дөрөвдэх» are ordinals too.
    if word == 'эхний':
        return 1
    stem = re.sub(r'(?:дугаар|дүгээр|дахь|дэх|дох|дөх|дахи|дэхь)$', '', word)
    return 10 if stem in ('арав', 'арван') else NUMBER_UNITS.get(stem)


def floor_text(floor):
    """«5-р давхар»; below ground «хонгилын давхар» (round 11: the table's В3, В6, В7, В6Б read
    «-1-р давхар»). No minus sign, which the speech output would not read (review)."""
    if isinstance(floor, int) and floor < 0:
        return 'хонгилын давхар' if floor == -1 else 'газар доорх ' + str(-floor) + '-р давхар'
    return str(floor) + '-р давхар'


def _clock(minutes):
    return '%02d:%02d' % divmod(minutes, 60)


from answer_types import _UNITS as NUMBER_UNITS  # noqa: E402  (unit words shared with answer_types; «нэгэн» too)

_NUMBER_UNITS = NUMBER_UNITS
_NUMBER_TENS = {'арав': 10, 'арван': 10, 'хорь': 20, 'хорин': 20, 'гуч': 30, 'гучин': 30, 'дөч': 40, 'дөчин': 40,
                'тавь': 50, 'тавин': 50, 'жар': 60, 'жаран': 60, 'дал': 70, 'далан': 70, 'ная': 80, 'наян': 80,
                'ер': 90, 'ерэн': 90}
_NUMBER_WORD = '|'.join(sorted(list(_NUMBER_UNITS) + list(_NUMBER_TENS) + ['зуу', 'зуун', 'мянга', 'мянган'],
                               key=len, reverse=True))
_SPOKEN_ROOM = re.compile(r'(?<!\w)((?:(?:' + _NUMBER_WORD + r')\s+)+)(?=(?:тоот|өрөө)(?!\w))', re.I)


def _spoken_number(words):
    """«таван зуун найм» -> 508, «мянга зургаа» -> 1006; None when the words are no number."""
    total, unit = 0, None
    for word in words:
        if word in ('мянга', 'мянган'):
            total, unit = total + (unit or 1) * 1000, None
        elif word in ('зуу', 'зуун'):
            total, unit = total + (unit or 1) * 100, None
        elif word in _NUMBER_TENS:
            if unit is not None:
                return None
            total += _NUMBER_TENS[word]
        elif word in _NUMBER_UNITS:
            if unit is not None:
                return None
            unit = _NUMBER_UNITS[word]
        else:
            return None
    return total + (unit or 0) or None


# A room said after its number: «410 тоот», «410 тоотод», «410 тоот өрөөнд», «410 өрөөнд», «410 өрөө».
_ROOM_WORD = r'(?:тоот(?:од| өрөөнд)?|өрөө(?:нд)?)'


def _spoken_room(match):
    words = match.group(1).casefold().split()
    if not any(word in ('зуу', 'зуун', 'мянга', 'мянган') for word in words):
        return match.group(0)
    number = _spoken_number(words)
    return str(number) + ' ' if number is not None else match.group(0)


_TELL_ME = r'(?:хэлж\s+өгөөч|хэлээч|хэлж\s+өгнө\s+үү|хэлнэ\s+үү|мэдэх\s+үү|мэдэх\s+бол\s+хэлээч)(?=\s*[?!.]*$)'
_ASKING = re.compile(r'(?<!\w)(?:хэзээ|хаана|хэд\w*|хэн|яаж|хэрхэн|ямар|юу|аль)(?!\w)', re.I)


# Round 21: speech recognition writes a filler at the start («аан», «өө», «тэгээд», «нөгөө», «за») and a
# colloquial ending («… хаана байдаг юм бэ», «… билээ», «… юм бол», «… болох юм уу»); «тэгээд захирал хэн юм
# бэ» was answered with a news item on a Japanese college's director.
# A filler stands alone before a space or a comma: an initial («Э.Батаа», «Ө.Болд») is no filler, and «нөгөө»
# («the other») keeps its meaning (review).
_FILLERS = re.compile(r'^(?:\s*(?:а+н+|ө{2,}|э{2,}|м{2,}|тэгээд|тэгвэл|тэгэхээр|тэгэх\s+юм\s+бол|за)(?=[\s,]),?)+\s*(?=\S)', re.I)
_SPOKEN_END = re.compile(r'(\S+)\s+(?:юм(?:\s+(бэ|вэ|бол|уу|юу|үү))?|билээ)\s*([?!.]*)\s*$', re.I)
# «мэдэхгүй юм» (I don't know), «авах гэсэн юм» (a wish), «ямар юм бэ» (what thing) say «юм» as a statement or a noun.
_STATEMENT_BEFORE_YUM = re.compile(r'(?:гүй|гэсэн|гэж|ямар)$', re.I)


def last_vowel(word):
    """The word's last vowel other than «и» (it does not set the harmony), or ''."""
    return next((char for char in reversed(word.casefold()) if char in 'аэоөуүяеёюы'), '')


def _particle(word, yes_no=False):
    """The question particle a word takes: «байдаг вэ», «хэн бэ»; «байдаг уу», «бий юу», «тийм үү»."""
    word = word.casefold()
    if not yes_no:
        return 'бэ' if word[-1:] in 'мнв' else 'вэ'
    if word[-1:] in 'аэиоуөүяеёюй':
        return 'юу'
    return 'уу' if last_vowel(word) and last_vowel(word) in 'аоуяёюы' else 'үү'


# 11/28, the user's test before the examination: «1 дэхь өдөр 09:00 цагт уулзах боломжтой болов уу?» — a weekday said by
# its number in the week («нэгдэх өдөр» is Monday) was not read as a day, and the sentence went to the website search.
_ORDINAL_DAY = re.compile(
    r'(?<!\w)(?:(?P<d>[1-7])\s*-?\s*(?:дэхь|дэх|дахь|дох|дөх|дугаар|дүгээр|р)|'
    r'(?P<w>нэг|хоёр|гурав|дөрөв|тав|зургаа|долоо)\s*-?\s*(?:дэхь|дэх|дахь|дох|дөх|дугаар|дүгээр)|'
    r'(?P<half>хагас|бүтэн)\s+сайн)\s+(?P<day>өдөрт|өдөр|өдрийн|өдрөөс)(?!\w)', re.I)
_ORDINAL_WORDS = {'нэг': 1, 'хоёр': 2, 'гурав': 3, 'дөрөв': 4, 'тав': 5, 'зургаа': 6, 'долоо': 7}
WEEKDAY_NAMES = ('даваа', 'мягмар', 'лхагва', 'пүрэв', 'баасан', 'бямба', 'ням')
_DAY_CASE = {'өдөр': 'гараг', 'өдөрт': 'гарагт', 'өдрийн': 'гарагийн', 'өдрөөс': 'гарагаас'}
# «сарын 1 дэх өдөр», «хичээлийн 1 дэх өдөр» are a date or the first day of something, not a weekday.
_NOT_WEEK = re.compile(r'(?:сарын|хичээлийн|улирлын|жилийн|элсэлтийн|бүртгэлийн|шалгалтын|сургалтын|хурлын|'
                       r'хөтөлбөрийн|өдөрлөгийн|арга\s+хэмжээний)\s*$', re.I)


def weekday_words(text):
    """«1 дэхь өдөр» -> «даваа гараг», «хоёрдахь өдөрт» -> «мягмар гарагт», «хагас сайн өдөр» -> «бямба гараг»."""
    if not isinstance(text, str):
        return text

    def day(match):
        if _NOT_WEEK.search(text[:match.start()]):
            return match.group(0)
        if match['half']:
            number = 6 if match['half'].casefold() == 'хагас' else 7
        else:
            number = int(match['d']) if match['d'] else _ORDINAL_WORDS[match['w'].casefold()]
        name = WEEKDAY_NAMES[number - 1] + ' ' + _DAY_CASE[match['day'].casefold()]
        return name[:1].upper() + name[1:] if match.group(0)[:1].isupper() else name
    return _ORDINAL_DAY.sub(day, text)


# A day or an hour said before the rest of a sentence: «даваа гарагт 9 цагт», «маргааш өглөө», «09:00 цагт». The planner
# reads «<нэр> багш … хэн бэ? Даваа гарагт 9 цагт уулзаж болох уу?» as a meeting with that teacher, and a meeting asked
# with nobody named is answered with a question back, never with a website sentence that only shares «өдөр, цаг».
TIME_LEAD = (r'(?:(?:(?:яг\s+)?одоо|өнөөдөр|маргааш|нөгөөдөр|ирэх\s+долоо\s+хоногт|энэ\s+долоо\s+хоногт|'
             r'(?:ирэх\s+)?(?:даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?:\s+гараг(?:т|ийн)?|д|т|нд)?|'
             r'өглөө(?:ний)?|орой(?:н)?|үдээс\s+(?:өмнө|хойш)|(?:үдийн\s+)?цайны\s+цаг(?:аар|ийн\s+дараа)|'
             r'\d{1,2}(?:[:.]\d{2})?\s*цаг(?:т|ийн\s+(?:үед|үеэр|орчимд?|хавьд|алдад)|аас)?|'
             r'\d{1,2}:\d{2}(?:-?(?:д|т|аас))?)\s*,?\s+)+')
MEET_OR_FREE = (r'(?:(?:түүнтэй|тэр\s+(?:багш|хүн)тэй)\s+)?(?:уулз\w*|холбогд\w*|завтай|чөлөөтэй|сул(?!\w)|'
                r'зав\s+(?:бий|байна|байгаа)|хичээлтэй|хичээлгүй|'
                r'(?:өрөөндөө\s+|энд\s+|сургууль\s+дээрээ?\s+|ажил\s+дээрээ\s+)?(?:байх|байгаа|байна|ирэх|ирсэн)\s+(?:уу|юу|үү))')
_TIME_LEAD_RE = re.compile(r'\s*' + TIME_LEAD, re.I)
_MEET_WORDS = frozenset('болох боломжтой болно бол болов юу уу үү вэ бэ байна байгаа гэсэн юм'.split())


def asks_meeting_nobody(text):
    """True for «Хэзээ уулзаж болох вэ?», «Маргааш уулзаж болох уу?», «10 цагт завтай юу?» said alone: a meeting or free
    time asked with no person, post or office named."""
    if not isinstance(text, str) or len(text) > 200:
        return False
    rest = text.strip().rstrip('?？.! ')
    lead = _TIME_LEAD_RE.match(rest + ' ')
    if lead:
        rest = (rest + ' ')[lead.end():].strip()
    words = [word.casefold() for word in rest.split()]
    while words and words[0] in ('хэзээ', 'яаж', 'хэрхэн', 'түүнтэй'):
        words = words[1:]
    if words[:2] == ['хэдэн', 'цагт']:
        words = words[2:]
    if not words:
        return False
    head = words[0]
    asked_when = lead is not None or text.strip().casefold().startswith(('хэзээ', 'хэдэн цагт'))
    # «Хэзээ ирэх вэ?», «Өрөөндөө байна уу?» said alone ask about a person nobody named too (the website showed a list
    # of events for «Хэзээ ирэх вэ?»).
    if head in ('өрөөндөө', 'энд') and len(words) > 1 and words[1] in ('байна', 'байгаа', 'байх'):
        words = words[1:]
        head = 'in-place'
    elif head in ('ирэх', 'ирдэг', 'ирнэ') and asked_when:
        head = 'уулз'
    if not (head.startswith('уулз') or (head in ('завтай', 'чөлөөтэй') and lead) or head == 'in-place' and len(words) == 2):
        return False
    return all(word in _MEET_WORDS for word in words[1:])


def strip_fillers(text):
    """«аан номын сан …» -> «номын сан …» (round 21)."""
    return _FILLERS.sub('', text, count=1) if isinstance(text, str) else text


def spoken_form(text):
    """«аан номын сан хаана байдаг юм бэ» -> «номын сан хаана байдаг вэ», «… болох юм уу» -> «… болох уу»
    (round 21). An ending changes only in a question — a question word in its own sentence, or a yes/no
    particle — and not after a statement («… мэдэхгүй юм», «… авах гэсэн юм»), review."""
    text = weekday_words(strip_fillers(text))
    # «магадлал нь итгэмжлэл», «магадлалын итгэмжлэл» are typed for «магадлан итгэмжлэл» (accreditation), 11/28 (3).
    text = re.sub(r'(?<!\w)магадла(?:л(?:ын)?|н)\s+(?:нь\s+)?итгэмжлэл', 'магадлан итгэмжлэл', text, flags=re.I)
    # «имейл», «майл» are typed for «имэйл» (11/28 (6) sweep: «… багшийн имейл» was read as a sentence with no question).
    text = re.sub(r'(?<!\w)(?:имейл|имеил|майл)(?=\w*)', 'имэйл', text, flags=re.I)
    # «даавуу тал» (fabric) typed for «давуу тал» (advantage), 11/28 (5).
    text = re.sub(r'(?<!\w)даавуу(?=\s+тал)', 'давуу', text, flags=re.I)
    # «бодоо уулзаж болох болов уу»: the speech reader's «одоо» (12/23, a user-style chat).
    text = re.sub(r'^\s*бодоо(?=\s+(?:уулз|байг|байн|завтай|чөлөөтэй|хаана|өрөөндөө))', 'одоо', text, flags=re.I)
    # «нөгөө … билээ» (that … again?) recalls a thing: «нөгөө» is a filler there, not «the other» (review).
    if re.search(r'\sбилээ\s*[?!.]*\s*$', text, re.I):
        text = re.sub(r'^\s*нөгөө\s+(?=\S)', '', text, flags=re.I)
    match = _SPOKEN_END.search(text)
    if match and not _STATEMENT_BEFORE_YUM.search(match.group(1)):
        yes_no = (match.group(2) or '').casefold() in ('уу', 'юу', 'үү')
        sentence = re.split(r'[.?!]\s+', text[:match.start(1)] + match.group(1))[-1]
        if yes_no or _ASKING.search(sentence):
            text = text[:match.start()] + match.group(1) + ' ' + _particle(match.group(1), yes_no) + match.group(3)
    return text


# 11/23 (check set): typed shortenings («Захиралын өрөө хэдэн давхарт бга вэ», «Сургалтын алба хаана бдаг вэ»).
_SHORT_FORMS = (
    (r'(?<!\w)бдаг(?!\w)', 'байдаг'),
    (r'(?<!\w)бгаа?(?!\w)', 'байгаа'),
    (r'(?<!\w)бнуу?(?!\w)', 'байна уу'),
    (r'(?<!\w)бн(?!\w)', 'байна'),
    (r'(?<!\w)бхгүй(?!\w)', 'байхгүй'),
    (r'(?<!\w)([Зз])ахирал(?:ын|ийн)(?!\w)', r'\1ахирлын'),
    # 12/25: the genitive written as it sounds («сургалтин алба хаана бдаг ве»).
    (r'(?<!\w)([Сс])ургалтин(?!\w)', r'\1ургалтын'),
    (r'(?<!\w)([Оо])юутн(?:ий|ин|ийн)(?!\w)', r'\1юутны'),
    (r'(?<!\w)([Нн])омин\s+сан', r'\1омын сан'),
    (r'(?<!\w)([Бб]агш|[Аа]нг|[Тт]энхим|[Хх]ичээл|[Сс]анхүүг)(?:ын|ин)(?!\w)', r'\1ийн'),
)
_LOCATION_ASK = r'(?:хаана|хэддүгээр\s+давхар|хэдэн\s+давхар|хэд\s+давхар)'
# A place the question names itself: a number, a room, an office, a hall (not «тэр», «тэд»).
_OWN_PLACE = r'(?:\d|өрөө|тоот|алба|тэнхим|анги|танхим|заал|лаборатори|номын\s+сан|ресепшн)'


def strip_context_clause(text):
    """The visitor's reason before the question, when the question is about a place (11/23, check set):
    «Сургалтад ирсэн юм, 809 тоот хаана байдаг вэ?» -> «809 тоот хаана байдаг вэ?», «Уулзах гэсэн юм, хаана
    суудаг вэ?» -> «хаана суудаг вэ?» (the planner then gives it the subject of the question before), and
    «X-тай уулзъя гэсэн юм, тэд хаана суудаг вэ?» -> «X хаана суудаг вэ?». Only before a place question: «Элсэх
    гэсэн юм, бүртгэл хэзээ эхлэх вэ?» keeps its admission context."""
    if not isinstance(text, str):
        return text
    # Only when the place question names its own place («809 тоот хаана …»): in «Би ажлын ярилцлагад ирсэн юм аа.
    # Хэдэн давхарт гарах вэ?» the reason is what the visitor asks about (check set Q35), and in «Сэлмаа багштай
    # уулзахаар ирсэн юм, тэр хаана …» the person is (the meeting rule below, also after «… ирсэн юм. X-тай уулзъя …»).
    text = re.sub(r'^\s*[^?!.,]{2,60}?\s+ирсэн\s+юм(?:\s+аа)?\s*[,.]\s*(?=[^?!.]*?(?:' + _OWN_PLACE + r'|(?:тай|тэй|той)\s+уулз)[^?!.]*?\s'
                  + _LOCATION_ASK + r')', '', text, count=1, flags=re.I)
    # The dot of an initial («Б.Сэлмаа багштай …») is part of the name, not the end of a sentence.
    meet = re.fullmatch(r'\s*(?P<who>(?:[^?!.,]|(?<=(?-i:[А-ЯӨҮЁ]))\.){2,80}?)(?:тай|тэй|той)\s+уулз\w*\s+(?:гэсэн|ирсэн)\s+юм(?:\s+аа)?\s*[,.]\s*'
                        r'(?:тэд|тэр|тэр\s+хүн|түүнийг)?\s*(?P<ask>' + _LOCATION_ASK + r'.*)', text, re.I | re.S)
    if meet:
        return meet.group('who').strip() + ' ' + meet.group('ask')
    # 11/27: «Сэтгэл зүйчтэй уулзмаар байна, хаашаа очих вэ?» (only the planner's referral line before) — an office or a
    # post to meet, then where to go, asks where it is: the service card with its staff. A teacher («… багштай уулзмаар
    # байна, …») stays the planner's meeting question with the day's timetable.
    wish = re.fullmatch(r'\s*(?P<who>[^?!.]{2,60}?)(?:тай|тэй|той)\s+уулз(?:маар(?:\s+байна)?|ах\s+гэсэн(?:\s+юм)?|ъя)'
                        r'\s*[,.]?\s*(?:тэгэхээр\s+|тэгвэл\s+)?(?:хаашаа|хаана)\s+(?:очих|явах|очвол\s+болох)\s+(?:вэ|бэ)'
                        r'(?P<end>\s*[?!.]*)\s*', text, re.I)
    if wish and not re.search(r'багш', wish.group('who'), re.I):
        return wish.group('who').strip() + ' хаана байдаг вэ' + wish.group('end').strip()
    return re.sub(r'^\s*уулз\w*\s+гэсэн\s+юм(?:\s+аа)?\s*[,.]\s*(?=' + _LOCATION_ASK + r')', '', text, count=1, flags=re.I)


# 12/23: other ways to ask what the tables answer. «хэдийд» is «хэдэн цагт»; «Эмч-ийн» is «Эмчийн» (a class code «ХИ-3» has
# no small letter before the hyphen); «Барилга, дэд бүтцийн …» is one department's name; «багш нарын нэрийг хэлж өгөөч» asks
# who they are; «Биеийн тамирын багшийн өрөө аль давхарт вэ» asks where the teacher sits; «Өнөөдөр 402 тоот сул уу» asks the
# room's lessons that day; «…тай уулзмаар байна, яаж цаг авах вэ» asks how to meet; a parent who comes to fetch a child
# asks when the class finishes.
_ROOM_DAY_FREE = r'(?P<room>[а-яөүё]?\d{1,4}[а-яөүё]?)\s+(?:тоот|өрөө)(?:нд|д)?(?:\s+өрөө(?:нд)?)?'
_FREE_DAY = r'өнөөдөр|маргааш|(?:даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)\s+гар[аи]гт'
_FRESH_WORDINGS = tuple((re.compile(pattern, re.I), replacement) for pattern, replacement in (
    (r'(?<!\w)хэдийд(?=\s+(?:эхэл|эхл|дуус|тар|ажилла|нээ|хаа|уулз|орох|ордог))', 'хэдэн цагт'),
    # 1/2: «Сургууль дээр сэтгэл зүйч ажилладаг уу?» got the library floor's rooms out of a page; «амралт нь хэзээ болдог вэ» was «олдсонгүй».
    (r'^\s*(?:(?:танай|манай|энэ)\s+)?(?:(?:сургууль|коллеж)(?:д|\s+дээр)\s+|энд\s+|танайд\s+)?(эмч|сэтгэл\s*зүйч)\s+ажилладаг\s+(?:уу|юу)(?=\s*[?!.]*$)', r'\1 байдаг уу'),
    (r'^\s*(?:(?:одоо|өнөөдөр|энэ)\s+)?амралт(?:аар|аараа|ын\s+үеэр|ын\s+үед)\s+хичээл(?:лэж\s+(?:байгаа|байна)|лэдэг|лэх|\s+ордог|\s+орох|\s+орж\s+байгаа|тэй)(?:\s+(?:уу|үү|юу))?(?=\s*[?!.]*$)', 'улирлын амралт хэзээ дуусах вэ'),
    # «Япон багш байдаг уу?»: the teachers of Japanese are in the table (1/2: «Аль тэнхимийн эсвэл ямар багшийн мэдээлэл …»).
    (r'^\s*(?:(?:танайд|энд|сургуульд)\s+)?(япон|англи)\s+багш(?:\s+нар)?(?:тай\s+(?:юу|уу)|\s+(?:байдаг|бий|байгаа|ажилладаг)\s+(?:уу|юу))(?=\s*[?!.]*$)', r'\1 хэлний багш нар хэн бэ'),
    # «за, хичээл хэдний өдөр эхлэх вэ»: a day is asked, not the hour of the first lesson.
    (r'^\s*(?:(?:манай|танай|сургуулийн|оюутны)\s+)?хичээл\s+(?:нь\s+)?(?:хэдний\s+өдөр|хэдний\s+өдрөөс|хэдэнд|хэзээнээс|хэзээ(?!\s+эхэлдэг))\s+(эхлэх|эхэлнэ|эхэлдэг)(?=(?:\s+(?:вэ|бэ))?\s*[?!.]*$)', r'энэ улирлын хичээл хэзээ \1'),
    (r'(?<=\s)хэзээ\s+эхэлж,?\s+(?:мөн\s+|бас\s+)?хэзээ\s+(?=дуус)', 'хэзээ '),
    # «Сэтгэл зүйн хувьд хүндрэлтэй байгаа үед сургуулийн сэтгэл зүйчтэй хэрхэн уулзах вэ?»: the room and the e-mail are recorded (1/2).
    (r'^(?:.{0,90}?\s)?(эмч|сэтгэл\s*зүйч)тэй\s+(?:хэрхэн|яаж|хаана)\s+(?:уулзах|уулзаж\s+болох|ярих|холбогдох)(?=(?:\s+(?:вэ|бэ))?\s*[?!.]*$)', r'\1тэй хэрхэн холбогдох'),
    (r'^\s*(?:(?:сургуулийн|коллежийн|оюутны|хичээлийн|оюутнуудын|энэ\s+улирлын(?:\s+хичээл)?)\s+)?амралт\s+(?:нь\s+)?(?:хэзээ|хэзээнээс|хэдний\s+өдөр|хэдний\s+өдрөөс)\s+'
     r'(эхлэх|эхэлдэг|эхэлнэ|болох|болдог|болно|дуусах|дуусна)(?=(?:\s+(?:вэ|бэ))?\s*[?!.]*$)', r'улирлын амралт хэзээ \1'),
    (r'(?<!\w)хичээл\s+(хэдэн\s+цагт)\s+(эхлэх|эхэлдэг|тарах|дуусах)\s+(?:вэ\s+)?(өнөөдөр|маргааш|нөгөөдөр)(?=\s*[?!.]*$)',
     r'\3 хичээл \1 \2 вэ'),
    (r'(?<!\w)(барилга),\s+(?=дэд\s+бүтц)', r'\1 '),
    (r'(?<!\w)хими\s+судлалын(?!\w)', 'химийн'),
    (r'(?<!\w)багш\s+нарын\s+нэр(?:с)?(?:ийг)?\s+(?:' + _TELL_ME + r'|(?:юу|хэн)\s+(?:вэ|бэ)(?=\s*[?!.]*$))', 'багш нар хэн бэ'),
    (r'(?<=\S\s)багшийн\s+(?:ажлын\s+)?өрөө\s+(?:аль|хэдэн|хэддүгээр|хэд)\s+давхарт(?:\s+(?:байдаг|байна|байрладаг))?(?=\s+(?:вэ|бэ)(?!\w))',
     'багш хаана байдаг'),
    (r'^\s*(?P<day>' + _FREE_DAY + r')\s+' + _ROOM_DAY_FREE + r'\s+сул(?:\s+(?:байна|байгаа|байх))?\s+(?:уу|юу)(?=\s*[?!.]*$)',
     r'\g<room> өрөөнд \g<day> ямар хичээл орох вэ'),
    # 12/25 review: «даваа гарагт 513 тоот сул уу?» was «олдсонгүй» though «… 513 тоот хичээлтэй юу?» was answered; the
    # accountant and the doctor's room by the words people use for them; «хэдэд» is «at what hour».
    (r'(?<!\w)бухгалтер(?:ийн)?(?!\w)', 'нягтлан'),
    (r'(?<!\w)(?:медпункт|мед\s+пункт|эмнэлгийн\s+өрөө)(?=\s+(?:хаана|хэд|аль|байдаг|хэзээ))', 'эмчийн өрөө'),
    (r'(?<!\w)хэдэд(?=\s+(?:вэ|бэ|эхэл|эхл|дуус|тар|ор(?:ох|дог|но)))', 'хэдэн цагт'),
    (r'^\s*' + _ROOM_DAY_FREE + r'\s+(?P<day>' + _FREE_DAY + r')\s+сул(?:\s+(?:байна|байгаа|байх))?\s+(?:уу|юу)(?=\s*[?!.]*$)',
     r'\g<room> өрөөнд \g<day> ямар хичээл орох вэ'),
    (r'(уулзмаар\s+байна|уулзах\s+гэсэн\s+юм)[\s,.]+(?:яаж|хэрхэн|хаанаас)\s+(?:уулзах\s+)?цаг(?:аа)?\s+(?:авах|захиалах)(?:\s+(?:вэ|бэ))?(?=\s*[?!.]*$)',
     r'\1'),
    (r'(?<!\w)(ямар\s+хамтын\s+ажиллагаа)\s+(?:байдаг|байна|бий)(?=\s+(?:вэ|бэ)(?!\w))', r'\1тай'),
    (r'(?<!\w)китами(?:гийн)?\s+(?:технологийн\s+)?(?:их\s+)?сургуультай(?!\w)', 'Китамигийн ТИС-тэй'),
    (r'(?<!\w)ирээдүйн\s+жил(?!\w)', 'ирэх жилийн'),
    # 1/2: whose lessons end when, the school named («ШМТК-ийн хичээл хэдэн цагт тардаг вэ»), and a class's next lesson.
    (r'^\s*(?:(?:шмтк(?:-?ийн)?|манай|танай|энэ|сургуулийн|коллежийн|[1-5]-р\s+курс(?:ийн|ын))\s+)+(?=хичээл\s+(?:хэдэн\s+цагт|хэдээс)\s+'
     r'(?:тар|дуус|эхэл|эхл))', ''),
    (r'(?<=-\d)(?:\s+анги(?:йн)?)?(?:\s+хичээл)?\s+(?:хэдэн\s+цагт|хэдэн\s+цаг\s+хүртэл)\s+(?:тардаг|тарна|тарах|дуусдаг|дуусна|дуусах|хичээллэдэг)'
     r'(?=\s*(?:вэ|бэ)?\s*[?!.]*$)', ' ангийн хичээл хэдэн цагт дуусдаг'),
    (r'(?<=-\d)\s+анги(?:йн)?\s+(?:дараагийн|дараачийн)\s+хичээл\s+(?:нь\s+)?(?:ямар(?:\s+хичээл)?|юу|хэзээ|хэдэн\s+цагт)(?:\s+(?:байгаа|байна|орох))?(?=\s*(?:вэ|бэ|ве|бе)?\s*[?!.]*$)',
     ' анги өнөөдөр хэдэн цагт хичээлтэй'),
    (r'(?<!\w)(?:баярын|амралтын)\s+өмнөх\s+өдөр\s+(?=(?:өнөөдөр|маргааш)(?!\w))|(?<=маргааш)\s+(?:баярын|амралтын)\s+өмнөх\s+өдөр(?!\w)', ''),
    # «Эмч байдаг уу танайд?»: the place said after the question.
    (r'(?<=\w)\s+(уу|үү|юу|вэ|бэ)\s+(?:танайд|танай\s+сургуульд|энд)(?=\s*[?!.]*$)', r' \1'),
)) + (
    (re.compile(r'(?<=[а-яөүё]{2})-(?=(?:ийн|ын|ний|ны|тай|тэй)(?!\w))'), ''),
    (re.compile(r'^(?=.*(?<!\w)(?i:хүүхдээ|хүүгээ|охиноо|дүүгээ)(?!\w))(?=.*(?<!\w)(?i:авахаар|авах|авч)(?!\w))(?=.*(?<!\w)(?i:цагт)(?!\w))'
                r'.*?(?<!\w)(?P<group>[А-ЯӨҮЁ]{2,3}-\d)(?!\w).*$', re.S), r'\g<group> анги хичээл хэдэн цагт тардаг вэ'),
)


def normalize_wording(text):
    """Spoken and typed wordings in one form (round 8): «хэд/хэдэн давхарт» asks «хэддүгээр
    давхарт», «лаб» is «лаборатори», «хаана суудаг» is «хаана байдаг». The question planner and
    both reception matchers read the result. Round 13: a room number said in words («таван зуун
    найм тоот» -> «508 тоот»), «хэд давхар вэ» (no «-т»), the typo «хана вэ»."""
    for pattern, replacement in _SHORT_FORMS:
        text = re.sub(pattern, replacement, text, flags=re.I)
    text = strip_context_clause(text)
    # 12/23 (40 fresh questions, read blind): the data was recorded, the wording was not read.
    for pattern, replacement in _FRESH_WORDINGS:
        text = pattern.sub(replacement, text)
    # 12/20 (Latin bank): «захирал одоо сургуульд байгаа юу», «… сургууль дээр байгаа юу» is «захирал одоо байгаа юу»; the
    # place word hid the post from the desk and a news item about a Japanese school's director was shown instead.
    text = re.sub(r'(?<!\w)сургуул(?:ь|и)д(?:ээ)?\s+(?=(?:байгаа юу|байна уу|байх уу)(?!\w))', '', text, flags=re.I)
    text = re.sub(r'(?<!\w)сургууль\s+дээр(?:ээ)?\s+(?=(?:байгаа юу|байна уу|байх уу)(?!\w))', '', text, flags=re.I)
    text = spoken_form(_SPOKEN_ROOM.sub(_spoken_room, text))
    # Round 18: the typed «ве»/«бе», a spoken «хэд дүгээр» and a wondering «… хэзээ эхлэх бол?» in their usual
    # forms first, so the rules below see them («жилийн төлбөр хэд ве» found no answer). «бол» only in a
    # question: «Хэрэв элсэх бол» (if) stays (review).
    text = re.sub(r'(?<!\w)ве(?=\s*[?!.]*$)', 'вэ', text, flags=re.I)
    text = re.sub(r'(?<!\w)бе(?=\s*[?!.]*$)', 'бэ', text, flags=re.I)
    text = re.sub(r'(?<!\w)хэд(?:эн)?\s+дүгээр(?!\w)', 'хэддүгээр', text, flags=re.I)
    # 12/20 (Latin bank, P1-P2): «хэд дэх давхарт», «хэд дугаар өрөөнд байдаг вэ» ask the floor and the room the table holds;
    # «хаана байгаа юу» asks where. The wordings were read as no desk question and the answer was «олдсонгүй».
    text = re.sub(r'(?<!\w)хэд(?:эн)?\s+дэх(?!\w)', 'хэддүгээр', text, flags=re.I)
    text = re.sub(r'(?<!\w)хэд(?:эн)?\s+дугаар\s+(?:өрөө|тоот)\w*\s+(?:байдаг|суудаг|ажилладаг|байрладаг|байна)(?!\w)',
                  'хаана байдаг', text, flags=re.I)
    text = re.sub(r'(?<!\w)хаана\s+байгаа\s+(?:юу|уу)(?!\w)', 'хаана байдаг вэ', text, flags=re.I)
    text = re.sub(r'(?<!\w)(хэддүгээр\s+давхарт)\s+суудаг(?!\w)', r'\1 байдаг', text, flags=re.I)
    # 12/20 (Latin bank, P5): «хэд цагаас хэд цаг хүртэл ажилладаг вэ», «хэд жил» are «хэдэн цаг», «хэдэн жил»; the short
    # form reached no table and the website's exam date was shown as the school's hours.
    text = re.sub(r'(?<!\w)хэд(?=\s+(?:цаг|жил)\w*)', 'хэдэн', text, flags=re.I)
    # Round 20: an indirect question asks the plain one: «Номын сан хаана байдгийг хэлж өгөөч» -> «… хаана байдаг
    # вэ», «Эмчийн өрөө хаана байгааг мэдэх үү?», «Сургалтын албаны өрөөг хэлж өгнө үү» -> «… өрөө хаана вэ».
    if _ASKING.search(text):
        text = re.sub(r'(?<!\w)(байд|ажиллад|байрлад)гийг\s+' + _TELL_ME, r'\1аг вэ', text, flags=re.I)
        text = re.sub(r'(?<!\w)байгааг\s+' + _TELL_ME, 'байдаг вэ', text, flags=re.I)
    text = re.sub(r'(?<!\w)өрөөг\s+' + _TELL_ME, 'өрөө хаана вэ', text, flags=re.I)
    if _ASKING.search(text):
        text = re.sub(r'(?<!\w)([^\W\d_]+[аэоөиу]х)\s+бол(?=\s*[?!.]*$)', r'\1 вэ', text, flags=re.I)
    text = re.sub(r'(?<!\w)хэддүгээр\s+давхар(?=\s+(?:вэ|бэ)\s*[?!.]*$|\s*[?!.]*$)', 'хэддүгээр давхарт', text, flags=re.I)
    text = re.sub(r'(?<!\w)((?:өрөө|алба|сан|төв|танхим|кабинет|лаборатори)\w*\s+)хэд(?:эн)?\s+давхар'
                  r'(?=\s+(?:вэ|бэ)\s*[?!.]*$|\s*[?!.]*$)', r'\1хэддүгээр давхарт', text, flags=re.I)
    # 12/31: «физикийн багшийн кабинет хаана вэ» is where the teacher sits.
    text = re.sub(r'(?<!\w)(багш(?:ийн|\s+нарын)?\s+)кабинет(?=\w*(?:\s|$))', r'\1өрөө', text, flags=re.I)
    text = re.sub(r'(?<!\w)хана(?=\s+(?:вэ|бэ|байдаг|байна|байрладаг)(?!\w)|\s*[?!.]*$)', 'хаана', text, flags=re.I)
    # 12/17 audit: «… ямар цагаар ажилладаг вэ», «… ажлын цаг?» said «not found» although the hours are recorded.
    text = re.sub(r'(?<!\w)ямар\s+цаг(?:аар|т)(?=\s+(?:' + _OPEN_VERB + r'))', 'хэдэн цагт', text, flags=re.I)
    text = re.sub(r'(?<=\S)(\s+ажлын\s+цаг)(?:\s+нь)?(?=\s*[?!.]*$)', r'\1 хэд вэ', text, flags=re.I)
    # 12/21 (names-8): «Номын сан хэдэн цагт хаалгаа нээдэг вэ?» opens and closes like «… нээдэг вэ?»; its own hours were recorded.
    text = re.sub(r'(?<!\w)хаалгаа\s+(?=' + _OPEN_VERB + r'(?!\w))', '', text, flags=re.I)
    # … and «багш хаана байх вэ», «багшийг хаанаас олох вэ» did not reach the teacher's office. With a day word
    # «хаана байх вэ» asks about that day, which the timetable reads as «өрөөндөө байх уу».
    text = re.sub(r'(?<!\w)багшийг(?=\s+хаана)', 'багш', text, flags=re.I)
    text = re.sub(r'(?<!\w)хаанаас\s+(?:нь\s+)?(?:олох|олж\s+болох)(?=\s+(?:вэ|бэ)(?!\w))', 'хаана байдаг', text,
                  flags=re.I)
    if re.search(r'багш', text, re.I) and not _CALENDAR_DATE.search(text):
        place = 'өрөөндөө байх уу' if _TT_DAY.search(text.casefold()) else 'хаана байдаг вэ'
        text = re.sub(r'(?<!\w)хаана\s+байх\s+(?:вэ|бэ)(?!\w)', place, text, flags=re.I)
    text = re.sub(r'(?<!\w)хэд(?:эн)?\s+давхарт(?!\w)', 'хэддүгээр давхарт', text, flags=re.I)
    # 11/26 (7), the comparison with the school's Facebook chat: «Сургалтын алба хэдэн тоот өрөөнд байдаг вэ?»,
    # «… аль өрөөнд байдаг вэ?» ask where it is; «… ажлын цаг хэдээс хэд хүртэл вэ?» asks the working hours.
    text = re.sub(r'(?<!\w)(?:хэдэн\s+тоот(?:од|\s+өрөөнд)?|аль\s+(?:өрөөнд|тоотод)|хэддүгээр\s+өрөөнд|ямар\s+өрөөнд)\s+'
                  r'(?:байдаг|байна|байрладаг|суудаг)(?!\w)', 'хаана байдаг', text, flags=re.I)
    # 11/27: without a verb too — «Сургалтын алба хэдэн тоот вэ?» was «олдсонгүй». Only after a named thing that is no
    # class: «ХИ-3 анги хэдэн тоот вэ» asks where the class studies (the planner's), a bare «Хэдэн тоот вэ?» follows up.
    text = re.sub(r'(?<!\w)(?P<before>[^\W\d_][\w-]*)(?P<gap>\s+)хэдэн\s+тоот(?:\s+өрөө)?(?=\s+(?:вэ|бэ)\s*[?!.]*$)',
                  lambda m: m.group(0) if (m['before'].casefold().startswith('анги')
                                           or re.fullmatch(r'[А-ЯӨҮЁа-яөүё]{2,3}-\d+', m['before']))
                  else m['before'] + m['gap'] + 'хаана байдаг', text, flags=re.I)
    text = re.sub(r'(?<!\w)(ажлын\s+цаг)\s+(?:хэдээс\s+хэд(?:эн\s+цаг)?\s+хүртэл|хэдэн\s+цагаас\s+хэдэн\s+цаг\s+хүртэл|хэдээс)'
                  r'(?=\s+(?:вэ|бэ)(?!\w)|\s*[?!.]*$)', r'\1 хэд', text, flags=re.I)
    # 11/23: a floor or a room does not move: «…хэддүгээр давхарт байгаа вэ», «… өрөө хаана байгаа вэ» ask where it
    # is («байдаг»); a person's «хаана байгаа вэ» (where now) is left as asked.
    text = re.sub(r'(?<!\w)(хэддүгээр\s+давхарт)\s+байгаа(?=\s+(?:вэ|бэ)(?!\w))', r'\1 байдаг', text, flags=re.I)
    text = re.sub(r'(?<!\w)((?:өрөө|тоот|алба)\w*\s+хаана)\s+байгаа(?=\s+(?:вэ|бэ)(?!\w))', r'\1 байдаг', text, flags=re.I)
    # «КУ-4 мягмар гарагт хэдэн цагаас хичээлтэй вэ?» asks the same as «… хэдэн цагт хичээлтэй вэ?».
    text = re.sub(r'(?<!\w)хэдэн\s+цагаас\s+(?=хичээлтэй(?!\w))', 'хэдэн цагт ', text, flags=re.I)
    # 11/28 sweep: «Багшийн өрөө хаана байдаг вэ?» with no name before it asks for the teachers' rooms («Багш нарын өрөө»).
    text = re.sub(r'^(\s*)([Бб])агшийн(\s+өрөө\s+(?:хаана|хэддүгээр|хэдэн|аль))', r'\1\2агш нарын\3', text)
    text = re.sub(r'(?<!\w)лаб(?!\w)', 'лаборатори', text, flags=re.I)
    # «нягтлан» alone is the post «нягтлан бодогч» (round 9).
    text = re.sub(r'(?<!\w)(нягтлан)(?!\w)(?!\s+бодогч)', r'\1 бодогч', text, flags=re.I)
    # «Хоол хаана идэх вэ?» asks where the canteen is (round 17: a library paragraph under the heading
    # «Номын сан, спорт, хоол, хөгжил» was shown).
    text = re.sub(r'(?<!\w)(?:хоол(?:оо)?\s+хаана|хаана\s+хоол(?:оо)?)\s+(?:идэх|иддэг|идэж\s+болох)(?!\w)|'
                  r'(?<!\w)хоол\s+идэх\s+газар\s+хаана(?:\s+байдаг)?(?!\w)',
                  lambda match: ('Х' if match.group()[0].isupper() else 'х') + 'оолны газар хаана байдаг', text, flags=re.I)
    return re.sub(r'(?<!\w)хаана\s+суудаг', 'хаана байдаг', text, flags=re.I)


# 11/22 the user read the answers: «КУ-2 — бүртгэсэн үндсэн өрөө: 612. Тухайн хичээлийн өрөө хуваариар
# өөр байж болно.», «… Бодит байршлыг батлахгүй.» read like the table talking about itself. The same
# facts, said the way a person at the desk says them; no value is added or changed.
_NATURAL = (
    (r'(?P<group>\S+) — бүртгэсэн үндсэн өрөө: (?P<room>[^.\s]+)\. Тухайн хичээлийн өрөө хуваариар өөр байж болно\.',
     r'\g<group> анги ихэвчлэн \g<room> тоот өрөөнд хичээллэдэг. Зарим хичээл өөр өрөөнд орж болно.'),
    (r' — бүртгэлд заасан ангийн багш: ', ' ангийн багш: '),
    (r' — бүртгэлд заасан ажлын өрөө: ', ' — ажлын өрөө: '),
    (r' — бүртгэлд заасан (хариуцагч|ажилтан): ', r' — \1: '),
    (r' — бүртгэсэн (хуваарийн хичээлийн цаг|долоо хоногийн хуваарь|хуваарьт заадаг хичээл|уулзах цаг): ', r' — \1: '),
    (r'(?<![А-Яа-яӨөҮүЁё])бүртгэсэн (хуваарь|хичээл|амралтын)', r'\1'),
    (r'[ \t]*Уулзах цаг хүснэгтэд бүртгэгдээгүй тул өрөөндөө байгааг батлахгүй\.', ' Яг одоо өрөөндөө байгаа эсэхийг мэдэх боломжгүй.'),
    (r'[ \t]*Одоо тэнд байгааг батлахгүй\.', ' Яг одоо өрөөндөө байгаа эсэхийг мэдэх боломжгүй.'),
    # A teacher's lessons are the schedule, not where the teacher is now (CLAUDE.md, reception rule): the
    # caveat stays, in plain words (code review 11/23).
    (r'; өрөөндөө байгааг батлахгүй\.', '. Яг одоо хаана байгааг мэдэх боломжгүй.'),
    (r'; бодит байршлыг батлахгүй\.', '. Яг одоо хаана байгааг мэдэх боломжгүй.'),
    (r'\s*Бодит байршлыг батлахгүй\.', ' Яг одоо хаана байгааг мэдэх боломжгүй.'),
    (r'\s*Бодит байдлыг батлахгүй\.', ''),  # room answers already say «хуваариар»; a room is not a person
    (r'\s*Тэр цагт ирсэн эсэх, байршлыг батлахгүй\.', ' Тэр цагт өрөөндөө байгаа эсэхийг мэдэх боломжгүй.'),
    (r'\s*Тэнхимийн ганц төв байр гэж батлахгүй\.', ''),
    (r'\s*Албадын цайны цаг хүснэгтэд бүртгэгдээгүй\.', ''),
    (r'Ажлын цаг хүснэгтэд бүртгэгдээгүй\.', 'Ажлын цагийн мэдээлэл алга.'),
    (r'Ресепшний хуваарийн хүснэгтэд бүртгэсэн', 'Хуваарьт заасан'),
    (r'Ресепшний хуваарийн хүснэгтээр', 'Хуваариар'),
    (r'Ресепшний хуанлид', 'Хуанлид'),
    (r'\AБүртгэлд: ', ''),
    (r'Хуваарь өөрчлөгдсөн байж болно', 'Хуваарь өөрчлөгдөж болно'),
)


def natural(answer):
    """The reception answer in plain words (see _NATURAL); None and other values pass through."""
    if not isinstance(answer, str):
        return answer
    for pattern, replacement in _NATURAL:
        answer = re.sub(pattern, replacement, answer)
    # Spaces collapse; a line break (a day list, 11/30) stays, without spaces around it.
    answer = re.sub(r'[ \t]*\n[ \t]*', '\n', re.sub(r'[ \t]{2,}', ' ', answer))
    return re.sub(r'\n{3,}', '\n\n', answer).strip()


_XML_NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
_REL_NS = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'


class ReceptionDataError(ValueError):
    """The whole dataset is rejected; no partially loaded answer is usable."""
    def __init__(self, message, *, table=None, row_index=None):
        super().__init__(message)
        self.table, self.row_index = table, row_index


def _asked_as(result, query):
    """A reply looked up under another wording, kept as the reply to the visitor's own question; None stays None
    (12/09 code review #4: «Номын сан, сургалтын албаны өрөө хэддүгээр давхарт…» found no room and «None | dict»
    dropped the connection)."""
    return None if result is None else result | {'query': query}


def _key(value):
    return unicodedata.normalize('NFC', value).casefold().strip()


def _cell(value):
    if value is None:
        value = ''
    if not isinstance(value, str):
        value = str(value)
    value = unicodedata.normalize('NFC', value.strip())
    if not value or len(value) > MAX_CELL or any(ord(c) < 32 for c in value):
        raise ReceptionDataError('Every table cell must contain bounded single-line text.')
    if value.startswith(('=', '@')):
        raise ReceptionDataError('Formula-like values are not reception data.')
    return value


def _minutes(value):
    if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value):
        raise ReceptionDataError('Time must be HH:MM (00:00 through 23:59).')
    hours, minutes = map(int, value.split(':'))
    return hours * 60 + minutes


def _interval(value):
    if not re.fullmatch(r'\d{2}:\d{2}-\d{2}:\d{2}', value):
        raise ReceptionDataError('Timetable time must be HH:MM-HH:MM.')
    start, end = map(_minutes, value.split('-'))
    if start >= end:
        raise ReceptionDataError('A timetable interval must end after it starts on the same day.')
    return start, end


# ---- a teacher asked about at a day and an hour (2026-11-26) ---------------------------------------------------------
# One parser for the question planner and the tables, so they cannot disagree (code review). «rest» is the question
# without the teacher's name. Read as a clock hour: «14 цагт», «2 цагаас», «14:30», «11:30-д». Not read: a calendar date
# («12 сарын 4-д», «11/27-д»), a duration or a relative time («2 цагийн дараа»), «одоо» (the now-status answers), and
# the office-hours wording «хэзээ оюутантай уулздаг вэ».
_TT_HOUR = re.compile(r'(?<![\d:/.])(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*цаг'
                      r'(?:ийн\s+(?:үед|үеэр|орчимд?|хавьд|алдад)|т|аас|ээс)?(?!\w)|'
                      r'(?<![\d:/.])(?P<h2>\d{1,2}):(?P<m2>\d{2})(?![\d:])')
# 12/09 code review (#6): «пүрэвт», «баасанд», «мягмарт» name the day as «пүрэв гарагт» does (the day was dropped and
# today answered). Only the case ending is allowed after the day, so names stay names («Бямбасүрэн», «Баасанжав»).
# «12 сарын 23-нд», «12/23-нд», «2027-01-05»: a calendar date (12/17 audit: «12 сарын 28-нд хичээлтэй юу?» was
# answered with unrelated September news). The term calendar says what that day is.
_CALENDAR_DATE = re.compile(
    r'(?<![\d/.-])(?:(?P<iy>20\d{2})-(?P<im>\d{1,2})-(?P<id>\d{1,2})|'
    r'(?:(?P<y>20\d{2})\s*оны\s+)?(?P<m>\d{1,2})\s*(?:-?\s*р\s+)?сарын\s+(?P<d>\d{1,2})|'
    # «12/23» or «1/5-нд»; «1/3», «2/3 нь», «3/4 кредит» are fractions (review 12/17).
    r'(?P<sm>\d{1,2})\s*/\s*(?P<sd>\d{2}(?!\d)|\d(?=\s*-?\s*(?:нд|ны|ний)(?!\w)|\s+өдөр))'
    r'(?!\s*(?:-?\s*р\s+)?(?:курс|бүлэг|хэсэг))|'
    r'(?P<pm>\d{1,2})\.(?P<pd>\d{2})(?=\s*-?\s*(?:нд|ны|ний)(?!\w)))(?![\d/:]|\.\d)(?:\s*-?\s*(?:нд|ны|ний|д)(?!\w))?', re.I)
_DATE_SCHOOL = re.compile(r'хичээл|хуваарь|амар|амр|ажилла|нээлттэй|онгорхой|завтай|уулз|өрөөндөө|танхим|'
                          r'байх\s+(?:уу|юу|вэ|бэ)|хаанаас|ирэх\s+үү|(?<!\w)сул(?:\s+байна)?\s+(?:уу|юу)', re.I)
# «амрах уу», «амардаг уу»: whether that day is a day off, not a timetable question to reword.
_DATE_REST = re.compile(r'(?<!\w)(?:амра(?:х|на)|амар(?:даг|на)(?!\w)|амралт)', re.I)
# «1/10-ээс дээш тасалбал», «7/24 ажилладаг»: a bare M/D with these is a fraction or a figure of speech.
_FRACTION_CUE = re.compile(r'тасал|тасл|ирц|кредит|хувь|дээш|доош', re.I)
# «Дараа долоо хоногийн лхагва гарагт»: one date too — next week's Wednesday, which near the end of the term is after it
# (12/23: the term's Wednesday lessons were told for 12/30).
_NEXT_WEEK_DAY = re.compile(r'(?<!\w)(?:дараа(?:гийн)?|дараачийн|ирэх|ирж\s+буй)\s+(?:долоо|7)\s+хоног(?:ийн|т)?\s+'
                            r'(?P<weekday>даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?:\s+гараг)?'
                            r'(?:т|д|ийн|ын|ны)?(?!\w)', re.I)
# 12/25 review: «ирэх сарын 5-нд», «3 хоногийн дараа», «өчигдөр» were read as today («Одоо (…) хуваариар …»). The last
# two only in a question about lessons: «өчигдөр хичээлдээ ирээгүй бол яах вэ» is no question about a date.
_NEXT_MONTH_DAY = re.compile(r'(?<!\w)(?:ирэх|дараа(?:гийн)?)\s+сарын\s+(?P<d>\d{1,2})(?:\s*-?\s*(?:нд|ны|ний|д)(?!\w))?', re.I)
_DAYS_AWAY = re.compile(r'(?<!\w)(?:(?P<n>\d{1,2}|хоёр|гурван?|дөрвөн?|таван?)\s+(?:хоног|өдр)ийн\s+дараа|(?P<past>өчигдөр|уржигдар))(?!\w)', re.I)
_SAID_NUMBERS = {'хоёр': 2, 'гурв': 3, 'гура': 3, 'дөрв': 4, 'тава': 5, 'тав': 5}
_LESSONS_ON = re.compile(r'хичээлтэй|ямар\s+хичээл|хуваар|хичээл\s+(?:орсон|байсан|орох|байх)', re.I)
# A message that is only a date («12 сарын 28-нд?», «тэгвэл 12/23?»).
_DATE_ONLY = re.compile(r'\s*(?:(?:тэгвэл|харин|за)\s+)?(?:(?:' + _CALENDAR_DATE.pattern + r'))\s*[?？!.]*\s*', re.I)
_DATE_OTHER = re.compile(r'элсэ|бүртг|шалгалт|олимпиад|хурал|хаалга|өдөрлөг|төлбөр|тэмцээн|арга\s+хэмжээ|наадам|'
                         r'тэтгэлэг|дадлаг', re.I)


def _past_lessons(text):
    """«өчигдөр … хичээлтэй байсан уу», «… ямар хичээл орсон бэ»: the wording the timetable reads for any day."""
    text = re.sub(r'(хичээлтэй)\s+байсан\s+(?:уу|юу|бэ)', r'\1 юу', text, flags=re.I)
    return re.sub(r'(ямар\s+хичээл)\s+(?:орсон|байсан)\s+бэ', r'\1 орох вэ', text, flags=re.I)


def claims_date(query):
    return bool(isinstance(query, str) and (_DATE_SCHOOL.search(query) or _DATE_ONLY.fullmatch(query))
                and not _DATE_OTHER.search(query) and asked_date(query, date(2028, 1, 1)))


def asked_date(query, today):
    """(date, (start, end)) of the one calendar date the question names, or None. Without a year, the date nearest to
    today («1 сарын 5» asked in December is next January)."""
    found = list(_CALENDAR_DATE.finditer(query))
    if not found:
        said = _NEXT_WEEK_DAY.search(query)
        month = _NEXT_MONTH_DAY.search(query) if said is None else None
        if month:
            try:
                return date(today.year + today.month // 12, today.month % 12 + 1, int(month['d'])), month.span()
            except ValueError:
                return None
        away = _DAYS_AWAY.search(query) if said is None and _LESSONS_ON.search(query) else None
        if away and not re.search(r'(?<!\w)бол(?!\w)|ирээгүй|ирэхгүй|тасал', query, re.I):
            count = away['n'] and away['n'].casefold()
            offset = ({'өчигдөр': -1, 'уржигдар': -2}[away['past'].casefold()] if away['past']
                      else int(count) if count.isdigit() else _SAID_NUMBERS.get(count[:4], 0))
            return (today + timedelta(days=offset), away.span()) if offset else None
        if said is None:
            return None
        monday = today + timedelta(days=7 - today.weekday())
        return monday + timedelta(days=_DAY_LOOKUP[said['weekday'].casefold()]), said.span()
    if len(found) != 1:
        return None
    match = found[0]
    # «12 сарын 25-28-нд» is a range, not one day.
    if re.match(r'\s*[-–]\s*\d', query[match.end():]) or re.search(r'\d\s*[-–]\s*$', query[:match.start()]):
        return None
    if match['sm'] and not re.search(r'(?:нд|ны|ний|д)$', match.group(), re.I) \
            and not re.match(r'\s+өдөр', query[match.end():]) \
            and (_FRACTION_CUE.search(query) or (int(match['sm']), int(match['sd'])) == (7, 24)
                 or re.match(r'\s*-\s*(?:ийг|ийн|ээс|аас)', query[match.end():])):
        return None
    year = match['iy'] or match['y']
    month = int(match['im'] or match['m'] or match['sm'] or match['pm'])
    day = int(match['id'] or match['d'] or match['sd'] or match['pd'])
    options = []
    for candidate in ([int(year)] if year else [today.year - 1, today.year, today.year + 1]):
        try:
            options.append(date(candidate, month, day))
        except ValueError:
            pass
    return (min(options, key=lambda one: abs((one - today).days)), match.span()) if options else None


_TT_DAY = re.compile(r'(?<!\w)(өнөөдөр|маргааш|нөгөөдөр|даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?:д|т|нд)?(?!\w)')
# 12/09 code review (#5): «орой 8 цагт» is 20:00 and «өглөө 7 цагт» 07:00. The part of the day said last before the hour
# decides; without one «2 цагт» at a school is the afternoon (no lesson starts between one and seven in the morning).
_TT_PART_OF_DAY = re.compile(r'(?<!\w)(?:(?P<am>өглөө|үдээс\s+өмнө)|(?P<pm>орой|үдэш|үдээс\s+хойш))')


def clock_minute(text, hour):
    """The minute of the day an hour match of _TT_HOUR means in ``text``, or None for an impossible clock."""
    h, m = int(hour['h'] or hour['h2']), int(hour['m'] or hour['m2'] or 0)
    if h > 23 or m > 59:
        return None
    said = None
    for part in _TT_PART_OF_DAY.finditer(text[:hour.start()]):
        said = 'am' if part['am'] else 'pm'
    if said == 'pm':
        h = h + 12 if h < 12 else h
    elif said is None and 1 <= h <= 7:
        h += 12
    return h * 60 + m


_TT_LESSON = re.compile(r'хичээлтэй|хичээлгүй|хичээл\s+(?:орох|ордог|байгаа|байна|заах)')
_TT_FREE = re.compile(r'завтай|чөлөөтэй|(?<!\w)сул(?!\w)|хичээлгүй|(?<!\w)зав\s+(?:бий|байна|байгаа)')
# 11/26 (7): being in counts as free time asked — «маргааш 9 цагт байх уу», «өнөөдөр байгаа юу», «хэзээ ирэх вэ». Not
# with a lesson or a place word: «маргааш хичээл байгаа юу», «даваа гарагт хаана байдаг вэ» keep their answers (review).
_TT_IN = re.compile(r'(?<!\w)(?:байх|байгаа|байна|ирэх|ирсэн|ирнэ)\s+(?:уу|юу|үү)(?!\w)|(?<!\w)(?:ирэх|ирдэг|ирнэ)\s+(?:вэ|бэ)(?!\w)')
_TT_NOT_IN = re.compile(r'хичээл|хаана')
_TT_MEET = re.compile(r'уулз(?:аж\s+болох|ах|ъя|маар)')
_TT_NOT = re.compile(r'(?<!\w)одоо(?!\w)|\d{1,2}\s*(?:-?\s*р\s+)?сарын|\d{1,2}\s*/\s*\d{1,2}|цагийн\s+(?:дараа|өмнө)|'
                     r'минутын\s+(?:дараа|өмнө)|оюутантай\s+уулз')


# «… багш одоо хаана байна вэ», «… яг одоо аль ангид байгаа вэ» (the staff sweep, 11/26):
# answered from the timetable at this minute — in a lesson (group, room) or no lesson (the office).
_TEACHER_NOW = re.compile(r'(?:яг\s+)?одоо\s+(?:хаана|аль\s+(?:өрөөнд|ангид|танхимд))'
                          r'(?:\s+(?:байдаг|байна|байгаа|яваа|сууж\s+байна|зааж\s+байна))?(?:\s+юм)?(?:\s+(?:вэ|бэ))?', re.I)


def teacher_asked_now(rest):
    """True when the words after «<нэр> багш» ask where the teacher is at this minute."""
    return isinstance(rest, str) and _TEACHER_NOW.fullmatch(' '.join(rest.split()).rstrip('?？.! ')) is not None


def teacher_time_parts(rest):
    """(day word or None, minute of the day or None, asks free time) when the rest of a question about one teacher
    names an hour with a lesson / free-time word, asks when the teacher is free, or names a day with a free-time word;
    None otherwise (the other wordings answer)."""
    rest = ' '.join((rest or '').casefold().split())
    if not rest or _TT_NOT.search(rest):
        return None
    lesson = _TT_LESSON.search(rest) is not None
    free = _TT_FREE.search(rest) is not None or (_TT_IN.search(rest) is not None and _TT_NOT_IN.search(rest) is None)
    meet = _TT_MEET.search(rest) is not None        # with a day or an hour only: «хэзээ уулзаж болох вэ» is the card
    if not lesson and not free and not meet:
        return None
    day = _TT_DAY.search(rest)
    minute = None
    for hour in _TT_HOUR.finditer(rest):
        minute = clock_minute(rest, hour)
        if minute is not None:
            break
    when_free = free and re.search(r'хэдэн\s+цагт|хэзээ|хэдээс', rest) is not None
    if minute is None and not when_free and not (day and (free or meet)):
        return None          # «… маргааш хичээлтэй юу», «… завтай юу», «… хэзээ уулзаж болох вэ» keep their answers
    return (day[1] if day else None), minute, free or meet


# ---- a post said instead of a name (2026-11-26 (7)) -------------------------------------------------------------------
# «захирал маргааш 10 цагт завтай юу», «сэтгэл зүйч одоо хаана байна», «эмч байгаа юу»: what comes after the post when
# the question is about a day, an hour, now, being in or how to reach the person. The other post questions (who, where
# the office is, the e-mail, how to meet) have their own wordings and are not read here.
_POST_REST = re.compile(
    r'(?:(?:(?:яг\s+)?одоо|өнөөдөр|маргааш|энд|өрөөндөө|ажил\s+дээрээ|ажилдаа|сургууль\s+дээрээ?)\s+)*'
    r'(?:байгаа|байна|байх|ирсэн|ирэх|завтай|чөлөөтэй|сул|зав\s+байна|зав\s+бий)\s+(?:юу|уу|үү)|'
    r'(?:хэзээ|хэдэн\s+цагт|хэдээс)\s+(?:ирэх|ирдэг|завтай|чөлөөтэй|байдаг|байх)(?:\s+(?:вэ|бэ))?|'
    r'(?:яаж|хэрхэн)\s+ханд(?:ах|даг)(?:\s+(?:вэ|бэ))?')
_POST_LEAD = re.compile(r'(?:(?:манай|танай|энэ|тэр|сургуулийн|коллежийн|шмтк-?ийн)\s+)+')
# A post said shorter than recorded: the word that stands for the whole post.
_POST_SHORT = {'нягтлан': ('нягтлан', 'бодогч')}
_COMITATIVE = re.compile(r'(?:тай|тэй|той)$')


def post_rest_asks(rest):
    """True when the words after a post ask about a day, an hour, now, being in or how to reach the person."""
    rest = ' '.join((rest or '').casefold().split()).rstrip('?？.! ')
    # Only words about a day, an hour, being in or meeting may follow the post: «захирлын орлогч маргааш завтай юу» is
    # not the director with «орлогч …» left over, «захирал болон сэтгэл зүйч …» not the director alone (the near-miss
    # questions, 11/26 (7)).
    if not rest or not all(_POST_REST_WORD.fullmatch(word) for word in rest.split()):
        return False
    return (teacher_time_parts(rest) is not None or teacher_asked_now(rest)
            or _POST_REST.fullmatch(rest) is not None or _POST_LESSON.fullmatch(rest) is not None)


# 11/27: «Сургалтын албаны мэргэжилтэнтэй яаж холбогдох вэ?», «… хаана байдаг вэ?» — how to reach or where to find the
# people who share a post («олдсонгүй» before). A post one person holds keeps its own answers (role contact, service
# lookup), so post_question reads these wordings only for a post several people hold.
_POST_REACH = re.compile(r'(?:(?:яаж|хэрхэн)\s+(?:холбогдох|уулзах)|хаана\s+(?:байдаг|байна|байрладаг))(?:\s+(?:вэ|бэ))?')


def post_reach_asks(rest):
    """True when the words after a post ask how to reach the people who hold it or where they sit."""
    return _POST_REACH.fullmatch(' '.join((rest or '').casefold().split()).rstrip('?？.! ')) is not None


_POST_REST_WORD = re.compile(
    r'яг|одоо|өнөөдөр|маргааш|нөгөөдөр|даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням|гар[аи]гт?|өдөр|өглөө|үдээс|хойш|өмнө|орой|'
    r'\d{1,2}(?:[:.]\d{2})?(?:-?д)?|цаг(?:т|аас|ээс|ийн)?|үед|үеэр|орчимд?|хавьд|алдад|энд|өрөөндөө|ажил|ажилдаа|дээрээ?|сургууль|'
    r'завтай|чөлөөтэй|сул|зав|бий|байгаа|байна|байх|байдаг|ирсэн|ирэх|ирдэг|ирнэ|хичээлтэй|хичээлгүй|хичээл|заах|заадаг|орох|ордог|'
    r'хаана|аль|өрөөнд|ангид|танхимд|яваа|сууж|зааж|уулз\w*|болох|болно|хэзээ|хэдэн|хэдээс|яаж|хэрхэн|ханд(?:ах|даг)|'
    r'уу|юу|үү|вэ|бэ|юм|бол')


# «… маргааш хичээлтэй юу», «… одоо хичээлтэй юу», «… өнөөдөр хаана хичээл заах вэ»: the day wordings of a named teacher.
_POST_LESSON = re.compile(
    r'(?:(?:одоо|өнөөдөр|маргааш|(?:даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?:\s+гар[аи]гт)?)\s+)?'
    r'(?:хичээлтэй\s+(?:юу|уу)|хаана\s+хичээл\s+(?:заах|заадаг|орох|ордог)\s+(?:вэ|бэ)|'
    r'(?:хэдэн\s+цагт|хэзээ)\s+хичээлтэй\s+(?:вэ|бэ))')
# «Сургалтын алба маргааш 10 цагт ажиллах уу», «Номын сан одоо нээлттэй юу», «Эмчийн өрөө өнөөдөр онгорхой юу»: an office
# asked about at a day, an hour or now. Without such a word the office-hours wordings answer.
_OFFICE_AT = re.compile(
    r'(?P<when>(?:(?:(?:яг\s+)?одоо|өнөөдөр|маргааш|нөгөөдөр|(?:даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?:\s+гар[аи]гт|д|т|нд)?|'
    r'(?:(?:өглөө(?:ний)?|орой(?:н)?|үдээс\s+(?:өмнө|хойш))\s+)?'     # «орой 8 цагт», «баасанд» (12/09 review #5, #6)
    r'\d{1,2}(?:[:.]\d{2})?\s*цаг(?:ийн\s+(?:үед|үеэр|орчимд?|хавьд|алдад)|т|аас|ээс)?|\d{1,2}:\d{2}(?:-?д)?)\s+)+)'
    r'(?:хүн(?:тэй)?\s+)?(?:ажиллах|ажилладаг|ажиллана|ажиллаж\s+(?:байгаа|байна|байх)|нээлттэй(?:\s+(?:байгаа|байна|байх|байдаг))?|'
    r'онгорхой(?:\s+(?:байгаа|байна|байх))?|нээх|онгойх|үйлчлэх|үйлчилдэг|байгаа|байна|байх)\s+(?:уу|юу|үү)')
# 12/21: a weekday said with an office's hours question («Пүрэвт номын сан …», «Номын сан пүрэв гарагт …»).
_OFFICE_DAY = re.compile(r'(?:^|(?<=\s))(даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?:\s+гар[аи]гт|\s+гар[аи]г|д|т|нд)?(?=\s|$)',
                         re.I)
# Who works in an office, said as a post: «сургалтын албаны дарга», «оюутны албаны хүн», «номын сангийн ажилтан».
_OFFICE_PERSON = re.compile(r'(.{3,60}?)(?:гийн|ийн|ний|ын|ны|ий)\s+(?:(дарга|эрхлэгч|хариуцагч)|хүн|хүмүүс|ажилтан|ажилчид|'
                            r'ажилтнууд|мэргэжилтэн)(тай|тэй|той)?')


def _same_noun(asked, noun):
    """«захирлын», «захиралд», «эмчийн» are «захирал», «эмч» with an ending; «захиргаа» is another word."""
    forms = {noun}
    if re.search(r'[аэиоуөү][^аэиоуөүйь]$', noun) and len(noun) >= 5:
        forms.add(noun[:-2] + noun[-1])            # the vowel that drops before an ending: «захирал» -> «захирл-ын»
    return any(asked == form or (asked.startswith(form) and len(asked) - len(form) <= 4) for form in forms)


def _same_stem(word, other):
    """A qualifier of a post with or without its ending: «барилгын» / «барилга», «оюутны» / «оюутан». The words share
    all but their last three letters, at least four: «технологийн» is not «техникийн» (code review)."""
    shared = 0
    for one, two in zip(word, other):
        if one != two:
            break
        shared += 1
    return word == other or shared >= max(4, min(len(word), len(other)) - 3)


def _rest_parts(rest):
    """(day word or None, minute / 'now' / None, False) of the words after a post or an office: the asked hour, else
    the asked day, else this minute («захирал маргааш хичээлтэй юу» is about tomorrow, not now — code review)."""
    parts = teacher_time_parts(rest)
    if parts is not None:
        return parts
    day = _TT_DAY.search(' '.join((rest or '').casefold().split()))
    return (day[1], None, False) if day else (None, 'now', False)


@dataclass(frozen=True)
class Service:
    name: str
    office_hours: str
    contact: str


@dataclass(frozen=True)
class Room:
    floor: int
    name: str
    purpose: str = ''
    department: str = ''
    services: tuple[Service, ...] = ()


@dataclass(frozen=True)
class Staff:
    name: str
    department: str
    room: str = ''
    office_hours: str = ''
    role: str = ''
    # School (work) address only; the import step drops private addresses.
    email: str = ''


@dataclass(frozen=True)
class ClassGroup:
    group: str
    room: str
    course: str = ''
    department: str = ''
    teacher: str = ''


@dataclass(frozen=True)
class Lesson:
    day: str
    time: str
    group: str
    room: str
    teacher: str
    subject: str = ''

    @property
    def interval(self):
        return _interval(self.time)


@dataclass(frozen=True)
class ReceptionTables:
    rooms: tuple[Room, ...]
    staff: tuple[Staff, ...]
    classes: tuple[ClassGroup, ...]
    timetable: tuple[Lesson, ...]
    timetable_complete: bool = False
    dataset_label: str = 'Reception tables'
    is_fake: bool = False
    term_start: date | None = None
    term_end: date | None = None
    holidays: tuple[date, ...] = ()
    calendar_bound: bool = False
    holidays_reviewed: bool = False
    school_hours: str = ''   # the school's general hours, confirmed by the user (config ``corrections``)
    lunch_break: str = ''    # the school's lunch break, confirmed by the user (2026-11-20)


_EMAIL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,4}')


def _recorded(value):
    """A dash means the school confirmed nothing is recorded."""
    return bool(value) and value not in {'—', '–', '-'}


def _optional_cell(value, field):
    if value is None or not str(value).strip():
        return ''
    if field == 'services':
        value = str(value).strip()
        if len(value) > MAX_SERVICES_CELL:
            raise ReceptionDataError('Services cell is oversized.')
        return value
    return _cell(value)


def _rows(values, table):
    if not values:
        raise ReceptionDataError(f'{table}: missing header.')
    header = tuple(str(v).strip() for v in values[0])
    if (len(header) != len(set(header)) or not set(SCHEMA[table]).issubset(header)
            or not set(header).issubset(SCHEMA[table] + OPTIONAL_SCHEMA[table])):
        raise ReceptionDataError(f'{table}: columns must be {", ".join(SCHEMA[table])}.')
    result = []
    for line in values[1:]:
        if not any(v is not None and str(v).strip() for v in line):
            continue
        if len(line) != len(header):
            raise ReceptionDataError(f'{table}: row width does not match its header.')
        result.append({name: (_cell(value) if name in SCHEMA[table] else _optional_cell(value, name))
                       for name, value in zip(header, line)})
        if len(result) > MAX_ROWS:
            raise ReceptionDataError(f'{table}: too many rows.')
    return result


def _read_bytes(path):
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ReceptionDataError('Missing or oversized reception input.')
    return path.read_bytes()


def _csv_tables(directory):
    values = {}
    for table in SCHEMA:
        path = directory / (table + '.csv')
        # Do not follow a CSV symlink out of the selected dataset directory.
        if not path.resolve().is_relative_to(directory.resolve()):
            raise ReceptionDataError('CSV input escapes its dataset directory.')
        try:
            text = _read_bytes(path).decode('utf-8-sig')
            values[table] = _rows(list(csv.reader(io.StringIO(text), strict=True)), table)
        except (UnicodeError, csv.Error) as error:
            raise ReceptionDataError('CSV must be well-formed UTF-8.') from error
    return values


def _xml(archive, name):
    try:
        raw = archive.read(name)
    except KeyError as error:
        raise ReceptionDataError('XLSX is missing a required XML member.') from error
    if len(raw) > MAX_BYTES or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise ReceptionDataError('XLSX XML is oversized or contains a document/entity declaration.')
    return ET.fromstring(raw)


def _column(reference):
    match = re.fullmatch(r'([A-Z]{1,3})([1-9]\d{0,5})', reference or '')
    if not match:
        raise ReceptionDataError('XLSX cell references are required.')
    value = 0
    for letter in match[1]:
        value = value * 26 + ord(letter) - ord('A') + 1
    if value > 16 or int(match[2]) > MAX_ROWS + 1:
        raise ReceptionDataError('XLSX cell is outside the bounded table.')
    return value - 1


def _xlsx_tables(path):
    try:
        with zipfile.ZipFile(io.BytesIO(_read_bytes(path))) as archive:
            infos = archive.infolist()
            if (len(infos) > 100 or len({info.filename for info in infos}) != len(infos)
                    or sum(info.file_size for info in infos) > 8 * MAX_BYTES
                    or any(info.file_size > MAX_BYTES for info in infos)):
                raise ReceptionDataError('XLSX package exceeds its bounds or has duplicate members.')
            workbook = _xml(archive, 'xl/workbook.xml')
            relationships = _xml(archive, 'xl/_rels/workbook.xml.rels')
            rels = {}
            for rel in relationships:
                if rel.attrib.get('TargetMode') == 'External':
                    raise ReceptionDataError('External XLSX relationships are not accepted.')
                target = rel.attrib.get('Target', '')
                name = ('xl/' + target if not target.startswith('/') else target.lstrip('/'))
                if '..' in PurePosixPath(name).parts or '\\' in name:
                    raise ReceptionDataError('Invalid XLSX relationship target.')
                rels[rel.attrib.get('Id')] = name
            strings = []
            if 'xl/sharedStrings.xml' in archive.namelist():
                strings = [''.join(node.itertext()) for node in _xml(archive, 'xl/sharedStrings.xml')]
                if len(strings) > MAX_ROWS * 8 or any(len(s) > MAX_CELL for s in strings):
                    raise ReceptionDataError('XLSX shared strings exceed their bounds.')
            sheets = workbook.find('m:sheets', _XML_NS)
            if sheets is None or len(sheets) != len(SCHEMA):
                raise ReceptionDataError('XLSX must contain exactly rooms, staff, classes, timetable sheets.')
            values = {}
            for sheet in sheets:
                table = sheet.attrib.get('name')
                if table not in SCHEMA or table in values:
                    raise ReceptionDataError('XLSX has unknown or duplicate table sheets.')
                target = rels.get(sheet.attrib.get(_REL_NS))
                if not target or not target.startswith('xl/worksheets/'):
                    raise ReceptionDataError('XLSX table sheet relationship is invalid.')
                document = _xml(archive, target)
                rows = []
                for row in document.findall('m:sheetData/m:row', _XML_NS):
                    cells = {}
                    for cell in row:
                        if cell.tag != '{'+_XML_NS['m']+'}c':
                            continue
                        index = _column(cell.attrib.get('r'))
                        if index in cells or cell.find('m:f', _XML_NS) is not None:
                            raise ReceptionDataError('XLSX duplicate cells or formulas are not accepted.')
                        kind = cell.attrib.get('t', 'n')
                        value = cell.findtext('m:v', '', _XML_NS)
                        if kind == 's':
                            if not value.isdigit() or int(value) >= len(strings):
                                raise ReceptionDataError('Invalid XLSX shared string index.')
                            value = strings[int(value)]
                        elif kind == 'inlineStr':
                            inline = cell.find('m:is', _XML_NS)
                            value = '' if inline is None else ''.join(inline.itertext())
                        elif kind not in {'n', 'str'}:
                            raise ReceptionDataError('XLSX cells must be text or simple numbers.')
                        cells[index] = value
                    if cells:
                        rows.append([cells.get(i, '') for i in range(max(cells)+1)])
                    if len(rows) > MAX_ROWS + 1:
                        raise ReceptionDataError('XLSX has too many rows.')
                values[table] = _rows(rows, table)
            return values
    except (zipfile.BadZipFile, ET.ParseError, RuntimeError, OSError) as error:
        raise ReceptionDataError('Malformed or unreadable XLSX.') from error


def _date_value(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ReceptionDataError('Calendar dates must be YYYY-MM-DD.')
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ReceptionDataError('Invalid calendar date.') from error


def _metadata(value):
    if value is None:
        return False, None, None, (), False, None
    if (not isinstance(value, dict) or type(value.get('schema_version')) is not int
            or value['schema_version'] != 1 or type(value.get('timetable_complete')) is not bool
            or type(value.get('is_fake', False)) is not bool
            or type(value.get('holidays_reviewed', False)) is not bool):
        raise ReceptionDataError('Invalid import metadata schema/flags.')
    start, end = value.get('term_start'), value.get('term_end')
    if bool(start) != bool(end):
        raise ReceptionDataError('Both term dates are required together.')
    start, end = (_date_value(start), _date_value(end)) if start and end else (None, None)
    if start and start > end:
        raise ReceptionDataError('Term end precedes its start.')
    holidays = value.get('holidays', [])
    if not isinstance(holidays, list) or len(holidays) > 366:
        raise ReceptionDataError('Invalid holiday list.')
    holidays = tuple(_date_value(day) for day in holidays)
    if len(set(holidays)) != len(holidays) or any(start and not start <= day <= end for day in holidays):
        raise ReceptionDataError('Duplicate or out-of-term holiday.')
    if value['timetable_complete'] and (not start or not value.get('holidays_reviewed', False)):
        raise ReceptionDataError('A complete imported schedule requires term dates and reviewed holidays.')
    label = _cell(value['dataset_label']) if 'dataset_label' in value else None
    return value['timetable_complete'], start, end, holidays, value.get('is_fake', False), label


def validate_table_rows(rows, *, timetable_complete=False, dataset_label='Reception tables',
                        is_fake=False, metadata=None):
    """Pure all-or-nothing validation, also used by the school importer.

    ReceptionDataError.table/row_index locate a zero-based data row when known.
    """
    if type(timetable_complete) is not bool or type(is_fake) is not bool:
        raise ReceptionDataError('Dataset metadata flags must be booleans.')
    complete, term_start, term_end, holidays, metadata_fake, label = _metadata(metadata)
    if metadata is not None:
        timetable_complete = timetable_complete and complete
        is_fake = is_fake or metadata_fake
        dataset_label = label or dataset_label
    dataset_label = _cell(dataset_label)
    normalized = {}
    for table in SCHEMA:
        if table not in rows or not isinstance(rows[table], list) or len(rows[table]) > MAX_ROWS:
            raise ReceptionDataError('Missing or oversized table.', table=table)
        normalized[table] = []
        for index, row in enumerate(rows[table]):
            try:
                if (not isinstance(row, dict) or not set(SCHEMA[table]).issubset(row)
                        or not set(row).issubset(SCHEMA[table] + OPTIONAL_SCHEMA[table])):
                    raise ReceptionDataError('Invalid row fields.')
                normalized[table].append({field: (_cell(value) if field in SCHEMA[table]
                    else _optional_cell(value, field)) for field, value in row.items()})
            except ReceptionDataError as error:
                raise ReceptionDataError(str(error), table=table, row_index=index) from error
    rows = normalized
    def fail(message, table, index):
        raise ReceptionDataError(message, table=table, row_index=index)
    def unique(table, field):
        seen = set()
        for index, row in enumerate(rows[table]):
            key = _key(row[field])
            if key in seen:
                fail(f'{table}: duplicate {field}.', table, index)
            seen.add(key)
        return seen
    room_names = unique('rooms', 'name')
    staff_names = unique('staff', 'name')
    group_names = unique('classes', 'group')
    rooms, service_names = [], set()
    for index, row in enumerate(rows['rooms']):
        if not re.fullmatch(r'-?\d{1,2}', row['floor']) or not -5 <= int(row['floor']) <= 99:
            fail('Room floor must be an integer from -5 through 99.', 'rooms', index)
        room = dict(row)
        try:
            services = json.loads(room.pop('services', '') or '[]')
            if not isinstance(services, list) or len(services) > MAX_SERVICES:
                raise ReceptionDataError('Invalid services list.')
            attached = []
            for service in services:
                if not isinstance(service, dict) or set(service) != {'name', 'office_hours', 'contact'}:
                    raise ReceptionDataError('Invalid service fields.')
                service = {field: (_optional_cell(value, field) if field in {'contact', 'office_hours'}
                                   else _cell(value)) for field, value in service.items()}
                if _key(service['name']) in service_names:
                    raise ReceptionDataError('Duplicate service name.')
                service_names.add(_key(service['name']))
                attached.append(Service(**service))
            rooms.append(Room(int(room.pop('floor')), **room, services=tuple(attached)))
        except (ReceptionDataError, ValueError, TypeError) as error:
            fail('Invalid room services: ' + str(error), 'rooms', index)
    for index, row in enumerate(rows['staff']):
        if row.get('email') and not _EMAIL.fullmatch(row['email']):
            fail('Staff email is not a plain address.', 'staff', index)
    for table in ('staff', 'classes', 'timetable'):
        for index, row in enumerate(rows[table]):
            if table == 'staff' and not row.get('room'):
                continue
            if _key(row['room']) not in room_names:
                fail(f'{table}: unknown room.', table, index)
    for index, row in enumerate(rows['classes']):
        if row.get('course') and (not re.fullmatch(r'[1-9]|10', row['course'])):
            fail('Class course must be 1 through 10.', 'classes', index)
        if row.get('teacher') and _key(row['teacher']) not in staff_names:
            fail('Class teacher is not in staff.', 'classes', index)
    lessons = []
    for index, row in enumerate(rows['timetable']):
        day = _DAY_LOOKUP.get(_key(row['day']))
        if day is None:
            fail('Timetable day must be mon..sun or a Mongolian weekday.', 'timetable', index)
        if _key(row['teacher']) not in staff_names or _key(row['group']) not in group_names:
            fail('Timetable teacher/group is not in staff/classes.', 'timetable', index)
        try:
            start, end = _interval(row['time'])
        except ReceptionDataError as error:
            fail(str(error), 'timetable', index)
        for previous in lessons:
            old_start, old_end = previous.interval
            # One joint session (same slot and subject: English by level, a
            # shared gym class) may span several groups, teachers and rooms.
            joint = previous.time == row['time'] and _key(previous.subject) == _key(row.get('subject', ''))
            if (previous.day == _DAYS[day] and start < old_end and old_start < end and not joint
                    and any(_key(getattr(previous, field)) == _key(row[field])
                            for field in ('teacher', 'group', 'room'))):
                fail('Timetable contains an overlapping teacher, group or room.', 'timetable', index)
        lessons.append(Lesson(**dict(row, day=_DAYS[day])))
    return ReceptionTables(tuple(rooms), tuple(Staff(**row) for row in rows['staff']),
        tuple(ClassGroup(**row) for row in rows['classes']), tuple(lessons),
        timetable_complete, dataset_label, is_fake, term_start, term_end, holidays, metadata is not None,
        bool(metadata and metadata.get('holidays_reviewed', False)))


def load_tables(path, *, timetable_complete=None, dataset_label='Reception tables', is_fake=False):
    """Load four CSVs or legacy XLSX, validating optional import calendar metadata."""
    path, metadata = Path(path), None
    try:
        if path.is_dir():
            rows = _csv_tables(path)
            meta_path = path / 'import-metadata.json'
            if meta_path.exists():
                if not meta_path.resolve().is_relative_to(path.resolve()):
                    raise ReceptionDataError('Import metadata escapes its dataset directory.')
                metadata = json.loads(_read_bytes(meta_path).decode('utf-8-sig'))
        elif path.suffix.casefold() == '.xlsx':
            rows = _xlsx_tables(path)
        else:
            raise ReceptionDataError('Select a CSV directory or an .xlsx workbook.')
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ReceptionDataError('Reception input could not be read.') from error
    if timetable_complete is None:
        timetable_complete = metadata.get('timetable_complete', False) if isinstance(metadata, dict) else False
    return validate_table_rows(rows, timetable_complete=timetable_complete,
        dataset_label=dataset_label, is_fake=is_fake, metadata=metadata)


_HOURS_RANGE = re.compile(r'\d{2}:\d{2}[–-]\d{2}:\d{2}')


def _range_minutes(text):
    """«08:00–17:00» -> (480, 1020); None for anything else, an impossible time included (code review 11/26)."""
    if not isinstance(text, str) or not _HOURS_RANGE.fullmatch(text.strip()):
        return None
    try:
        start, end = (_minutes(part) for part in re.split(r'[–-]', text.strip()))
    except ReceptionDataError:
        return None
    return (start, end) if start < end else None
# Working, opening and closing ask the same hours. Taking payments or papers («төлбөр авдаг») is not confirmed
# to follow the working hours and is left out (review, round 25).
_OPEN_VERB = r'(?:ажилладаг|нээдэг|нээгддэг|онгойдог|хаадаг|хаагддаг|нээлттэй(?: байдаг)?|онгорхой(?: байдаг)?|үйлчилдэг)'
# The school's own working hours, with or without naming it (at the desk «Хэдэн цагт ажилладаг вэ?» asks about
# the school): open, close, from, until. A named office, a day («бямба гарагт …») or a lesson time is not this.
_SCHOOL_HOURS = re.compile(
    r'(?:(?:(?:(?:манай|танай|энэ) )?(?:сургууль|сургуулийн|коллеж(?:ийн)?|шмтк(?:-?ийн)?)|танай|танайх|та нар) )?'
    r'(?:(?:хэдэн цагт|хэдэн цагаас(?: хэдэн цаг хүртэл)?|хэдэн цаг хүртэл|хэдээс хэд хүртэл|хэдээс) '
    + _OPEN_VERB + r'|(?:хэдэн цагт|хэдэн цагаас|хэдээс) ажиллаж (?:эхэлдэг|эхлэх|эхэлнэ|дуусдаг)'
    # 12/25: «Ажлын цаг хэдээс хэд вэ?», «Сургууль хэдэн цагт ажиллаж эхэлдэг вэ?» reached a graduate's news item
    r'|(?:ерөнхий )?ажлын цаг(?: бол)? (?:хэд|хэдэн|ямар|хэдээс хэдэн(?: цаг)? хүртэл|хэдээс хэд хүртэл|хэдээс хэд))(?: (?:вэ|бэ))?')
# 11/22: «Сургууль ням гарагт ажилладаг уу?» reached the website's old hours (09:00–18:00, Бямба 10:00–14:00),
# which the confirmed 08:00–17:00 replaces; weekend hours were not confirmed, so the reply says only that.
_WEEKEND_HOURS = re.compile(
    r'(?:(?:(?:манай|танай|энэ) )?(?:сургууль|сургуулийн|коллеж(?:ийн)?|шмтк(?:-?ийн)?|танай|танайх) )?'
    r'(?:бямба|ням|бямба ням|амралтын өдөр)(?: (?:гарагт|гараг|гарагууд|өдөр|өдрүүдэд|өдөрт))? '
    # 12/21 (time-9): «Бямба гарагт сургууль ажилладаг уу?» — the school word after the day.
    r'(?:(?:(?:манай|танай|энэ) )?(?:сургууль|коллеж|шмтк) )?'
    r'(?:ажилладаг уу|ажиллах уу|ажилладаг юу|нээлттэй юу|нээлттэй байдаг уу|амардаг уу|хэдэн цагт ажилладаг|'
    r'хэдэн цагаас ажилладаг|хэдэн цаг хүртэл ажилладаг)(?: (?:вэ|бэ))?')
# 2026-11-20: the user confirmed that the school's lunch break is always 12:40–13:20. With that value set a bare
# «цайны цаг» is answered as well; without it only the timetable's midday gap is (round 25). Whether an office
# serves through the break was not said, so «… цайны цагаар ажилладаг уу?» is not matched.
_LUNCH_BREAK = re.compile(
    r'(?:(?:(?:(?:манай|танай|энэ) )?(?:сургууль|сургуулийн|коллеж(?:ийн)?|шмтк(?:-?ийн)?)|танай|албадын|ажилчдын'
    r'|ажилтнуудын|багш нарын|оюутны|оюутнуудын|хичээлийн) )?(?:одоо )?'
    r'(?:(?:(?:өдрийн|үдийн) )?(?:цайны цаг|хоолны цаг|цайны завсарлага|хоолны завсарлага)'
    r'|(?:өдрийн|үдийн) завсарлага|их завсарлага)'
    r'(?: (?:хэдээс хэд хүртэл|хэдээс хэд|хэдэн цагаас хэдэн цаг хүртэл|хэдэн цагт|хэдэн цагаас|хэдээс|хэзээ|хэд))?'
    r'(?: (?:байдаг|болдог|эхэлдэг|дуусдаг|болсон|эхэлсэн|дууссан|болж байгаа))?(?: (?:вэ|бэ|уу|үү|юу|юү))?')    # «одоо цайны цаг уу» (1/2)


# 12/31: «маргааш ажиллах уу» on New Year's Eve got the school's working hours. The days of the year that are always the same in the law
# on public holidays, article 4 (https://legalinfo.mn/mn/detail?lawId=399, read 2026-12-31); those of the lunar calendar change every year.
_PUBLIC_HOLIDAYS = {(1, 1): 'Шинэ жил', (3, 8): 'Олон улсын эмэгтэйчүүдийн өдөр', (6, 1): 'Хүүхдийн баяр', (11, 26): 'Бүгд Найрамдах Улс тунхагласан өдөр',
                    (12, 29): 'Үндэсний эрх чөлөө, тусгаар тогтнолоо сэргээсний баярын өдөр', **{(7, day): 'Үндэсний их баяр наадам' for day in range(10, 16)}}
_BREAK_HOURS = ' Хичээлийн улирлаас гадуурх өдөр тул ажиллах цаг өөр байж болно.'
_OFFICE_NOTES = ('office_weekend', 'office_lunch', 'office_payment_hours')
_BREAK = r'(?:(?:шинэ жилийн|өвлийн|улирлын|энэ) )?амралт'
_BREAK_OVER = r'(?:ын(?: өдр(?:үүд)?(?:ийн)?)?)? (?:дараа|дуусаад|дуусахаар|дууссаны дараа)'
_WHICH_DATE = r'(?:хэзээ|хэзээнээс|хэдний өдрөөс|хэдний өдөр|хэдэнд|хэдийд)'
_OPENS_AGAIN = r'(?:(?:ажиллаж|нээгдэж) (?:эхлэх|эхэлнэ|эхэлдэг)|ажиллах|ажиллана|ажилладаг|нээгдэх|нээгдэнэ|нээх|онгойх)(?: (?:вэ|бэ))?'
_DURING = r'(?:аар|ын (?:үеэр|үед|хооронд|хугацаанд|өдрүүдэд|өдрүүдээр))'
_OPEN_THEN = r'(?:ажиллах|ажилладаг|ажиллана|ажиллаж (?:байгаа|байх)|нээлттэй(?: (?:байх|байдаг|байгаа))?|хаалттай(?: (?:байх|байдаг))?|хаах|хаадаг) (?:уу|юу|үү)'
# A person named with the initial («Б.Сэлмаа», «А.Номин-Эрдэнэ»); question_planner.py reads the same pattern.
PERSON_NAME = r'([А-ЯӨҮЁ]\.\s?[А-ЯӨҮЁа-яөүё][а-яөүё-]{2,})'
# What a completed answer says once, at its end (see ReceptionAnswerPath._completed).
_CAVEATS = ('Хуваарь өөрчлөгдөж болно.', 'Яг одоо өрөөндөө байгаа эсэхийг мэдэх боломжгүй.',
            'Яг одоо хаана байгааг мэдэх боломжгүй.')
# The sentences the user asked not to show (11/26; config ``presence_caveats``: false): the answer says «хуваариар»
# already. One list: the closing sentences above, the one of an asked hour, and the two a message ends with.
_UNSAID = re.compile(r'[ \t]*(?:' + '|'.join(re.escape(sentence) for sentence in _CAVEATS + (
    'Тэр цагт өрөөндөө байгаа эсэхийг мэдэх боломжгүй.', 'Бодит байршлыг батлахгүй.', 'Байршлыг батлахгүй.')) + ')')


def _corrected(tables, corrections):
    """The imported tables with the facts the user confirmed with the school after the import (config
    ``corrections``, 2026-11-18): they stay when a new timetable is imported. ``office_hours`` gives the common
    hours to services whose name holds a word and whose own hours are not recorded; ``staff_room_by_role`` moves
    the holders of a post to a recorded room; ``school_hours`` (2026-11-19) is the school's general hours, said
    in place of the website's contact page. Anything malformed rejects the whole dataset."""
    if corrections is None:
        return tables
    if (not isinstance(corrections, dict)
            or set(corrections) - {'note_mn', 'office_hours', 'service_hours', 'staff_room_by_role', 'school_hours',
                                   'lunch_break', 'room_department'}):
        raise ReceptionDataError('Reception corrections have an unknown shape.')
    rooms, staff = tables.rooms, tables.staff
    school = corrections.get('school_hours', '')
    if not isinstance(school, str) or school and not _HOURS_RANGE.fullmatch(school):
        raise ReceptionDataError('The school hours must be HH:MM–HH:MM.')
    lunch = corrections.get('lunch_break', '')
    if not isinstance(lunch, str) or lunch and not _HOURS_RANGE.fullmatch(lunch):
        raise ReceptionDataError('The lunch break must be HH:MM–HH:MM.')
    hours = corrections.get('office_hours')
    if hours is not None:
        if (not isinstance(hours, dict) or set(hours) != {'name_contains', 'hours'}
                or not all(isinstance(hours[key], str) and hours[key].strip() for key in hours)
                or not _HOURS_RANGE.fullmatch(hours['hours'])):
            raise ReceptionDataError('Reception office hours must be a name word and HH:MM–HH:MM.')
        word = _key(hours['name_contains'])
        rooms = tuple(replace(room, services=tuple(
            replace(service, office_hours=hours['hours'])
            if word in _key(service.name) and not _recorded(service.office_hours) else service
            for service in room.services)) for room in rooms)
    # 11/30, the user: «номын сангийн цаг 8 цагаас орой 6 хүртэл» — one service's own hours, by its exact name.
    own = corrections.get('service_hours')
    if own is not None:
        if (not isinstance(own, dict) or not own or not all(
                isinstance(name, str) and name.strip() and isinstance(value, str) and _HOURS_RANGE.fullmatch(value)
                for name, value in own.items())):
            raise ReceptionDataError('Service hours must be a service name and HH:MM–HH:MM.')
        by_name = {_key(name): value for name, value in own.items()}
        known = {_key(service.name) for room in rooms for service in room.services}
        if set(by_name) - known:
            raise ReceptionDataError('Service hours name a service that is not recorded.')
        rooms = tuple(replace(room, services=tuple(
            replace(service, office_hours=by_name[_key(service.name)]) if _key(service.name) in by_name else service
            for service in room.services)) for room in rooms)
    moves = corrections.get('staff_room_by_role')
    if moves is not None:
        known = {_key(room.name) for room in rooms}
        if (not isinstance(moves, dict) or not all(isinstance(role, str) and isinstance(room, str) and _key(room) in known
                                                   for role, room in moves.items())):
            raise ReceptionDataError('A corrected staff room must be a recorded room.')
        by_role = {_key(role): room for role, room in moves.items()}
        staff = tuple(replace(person, room=by_role[_key(person.role)]) if _key(person.role) in by_role else person
                      for person in staff)
    # 12/08, the user: «Модны лаб» is the mechanical department's lab, «Гагнуур лаб» the electrical one's — a recorded
    # room the table gave without a department gets the department the user named (one of the staff table's).
    owners = corrections.get('room_department')
    if owners is not None:
        known = {_key(room.name) for room in rooms}
        units = {_key(person.department) for person in staff if person.department}
        if (not isinstance(owners, dict) or not owners or not all(
                isinstance(name, str) and isinstance(unit, str) and _key(name) in known and _key(unit) in units
                for name, unit in owners.items())):
            raise ReceptionDataError('A room department must name a recorded room and a recorded department.')
        by_room = {_key(name): unit.strip() for name, unit in owners.items()}
        rooms = tuple(replace(room, department=by_room[_key(room.name)]) if _key(room.name) in by_room else room
                      for room in rooms)
    return replace(tables, rooms=rooms, staff=staff, school_hours=school, lunch_break=lunch)


class ReceptionAnswerPath:
    """Exact-name, closed-intent reception lookup. Disabled unless configured."""
    def __init__(self, tables=None, *, enabled=False, error=None, complete=False, caveats=True, given_on=None):
        self.tables, self.enabled, self.error = tables, enabled is True, error
        # 1/1: the office asked that a reply says the date of its information; the page's replies did, the tables' did not.
        self.given_on = given_on if isinstance(given_on, str) and re.fullmatch(r'20\d{2}-[01]\d-[0-3]\d', given_on) else None
        self._subjects = {}   # _subject_teachers by asked value: one timetable scan per question (review)
        # 11/25: an answer about a person, an office, a room or a class also says the other recorded facts a
        # visitor needs (post, room, school e-mail, lessons today): config ``complete_answers``.
        self.complete = complete is True
        # 11/26, the user after testing: «Хуваарь өөрчлөгдөж болно. Яг одоо өрөөндөө байгаа эсэхийг мэдэх боломжгүй.»
        # is not to be said (config ``presence_caveats``: false). The answers still say «хуваариар» and never state
        # where a person is; without a lesson they name the office.
        self.caveats = caveats is not False
        self._post_read = self._office_read = (None, None)    # the last question read by post_question / _office_at

    @classmethod
    def from_config(cls, root):
        root = Path(root).resolve()
        opted_in = False
        try:
            config = root / CONFIG_PATH
            if not config.exists():
                return cls()
            value = json.loads(_read_bytes(config).decode('utf-8-sig'))
            if value.get('enabled') is not True:
                return cls()
            opted_in = True
            if type(value.get('schema_version')) is not int or value['schema_version'] != 1 or value.get('reviewed') is not True:
                raise ReceptionDataError('Enabled reception data must be explicitly reviewed.')
            source = value.get('source')
            if not isinstance(source, str) or not source or Path(source).is_absolute():
                raise ReceptionDataError('Reception source must be an explicit relative path.')
            parts = PurePosixPath(source.replace('\\', '/')).parts
            if (any(part.casefold() in {'runtime', 'models', 'audio', 'secrets', '.git', '..'} for part in parts)
                    or Path(source).suffix.casefold() in {'.db', '.sqlite', '.sqlite3', '.dpapi'}):
                raise ReceptionDataError('Private data paths cannot be reception sources.')
            allowed = parts[:2] == ('data', 'reception') or (value.get('is_fake') is True
                and parts[:3] == ('tests', 'fixtures', 'reception_fake'))
            if not allowed:
                raise ReceptionDataError('Source must be data/reception, or explicitly FAKE test fixtures.')
            path = (root / source).resolve()
            if not path.is_relative_to(root):
                raise ReceptionDataError('Reception source must stay within the project.')
            resolved_parts = tuple(part.casefold() for part in path.relative_to(root).parts)
            resolved_allowed = (resolved_parts[:2] == ('data', 'reception') or
                value.get('is_fake') is True and resolved_parts[:3] == ('tests', 'fixtures', 'reception_fake'))
            if not resolved_allowed:
                raise ReceptionDataError('Resolved reception source escapes its approved data prefix.')
            if (any(part in {'runtime', 'models', 'audio', 'secrets', '.git'} for part in resolved_parts)
                    or path.suffix.casefold() in {'.db', '.sqlite', '.sqlite3', '.dpapi'}):
                raise ReceptionDataError('Resolved reception source is a private data path.')
            return cls(_corrected(load_tables(path, timetable_complete=value.get('timetable_complete', False),
                dataset_label=value.get('dataset_label', 'Reception tables'),
                is_fake=value.get('is_fake', False)), value.get('corrections')), enabled=True,
                complete=value.get('complete_answers') is True, caveats=value.get('presence_caveats') is not False,
                given_on=value.get('given_on'))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError, TypeError, AttributeError):
            # An opted-in malformed dataset must not silently fall back to a
            # website answer for a reception query.
            return cls(enabled=opted_in, error='reception_data_unavailable' if opted_in else None)

    def _result(self, query, answer, reason, **metadata):
        messages = {
            'reception_data_unavailable': 'Ресепшний хянасан хүснэгт бэлэн биш байна.',
            'reception_room_not_found': 'Нэрлэсэн өрөөг ресепшний хүснэгтээс баталсангүй. Өрөөний бүтэн нэрийг шалгана уу.',
            'reception_teacher_not_found': 'Нэрлэсэн багш хүснэгтэд олдсонгүй. Бүтэн нэрийг тодруулна уу.',
            'reception_time_required': 'Хуваарьт төлөвийг шалгах өдөр, цагийг нэмнэ үү (жишээ: даваа 09:30). Бодит байршлыг батлахгүй.',
            'reception_invalid_time': 'Цагийг 00:00–23:59 хэлбэрээр бичнэ үү.',
            'reception_timetable_incomplete': 'Энэ цагт хичээл бүртгэгдээгүй боловч хуваарь бүрэн гэж батлагдаагүй. Чөлөөтэй эсвэл байршлыг батлахгүй.',
            'reception_date_required': 'Улирлын хуваарийг шалгах бодит огноо шаардлагатай. Байршлыг батлахгүй.',
            'reception_calendar_unknown': 'Улирлын огноо эсвэл амралтын мэдээлэл дутуу. Хуваарьт төлөвийг батлахгүй.',
            'reception_outside_term': 'Энэ огноо импортолсон улиралд багтахгүй. Хичээлтэй эсэхийг батлахгүй.',
            'reception_holiday': 'Энэ огноо бүртгэлтэй амралтын өдөр. Долоо хоногийн хуваарийг хэрэглэхгүй.',
            'reception_lookup_missing': 'Шаардсан талбар хүснэгтэд батлагдаагүй байна.',
            'reception_contact_unknown': 'Энэ албаны нийтэд өгөх холбоо хүснэгтэд батлагдаагүй байна.',
            'reception_hours_unknown': 'Ажлын эсвэл уулзах цаг хүснэгтэд бүртгэгдээгүй байна.',
            'reception_email_unknown': 'Энэ багш, ажилтны сургуулийн имэйл хүснэгтэд бүртгэгдээгүй байна.',
            'reception_room_unknown': 'Энэ хүний ажлын өрөө хүснэгтэд бүртгэгдээгүй байна.',
            'reception_group_required': 'Аль анги, бүлгийн багшийг асууж байгааг тодруулна уу.',
            'reception_floor_unknown': 'Энэ давхрын өрөө ресепшний хүснэгтэд бүртгэгдээгүй байна.',
            'reception_who_to_meet': 'Хэнтэй уулзах, эсвэл хэнийг асууж байгаагаа хэлнэ үү: багш, ажилтны нэр, албан тушаал эсвэл алба. '
                                     'Жишээ нь: «Захиралтай маргааш 10 цагт уулзаж болох уу?»',
        }
        return dict(query=query, answer=natural(answer), reason_code=reason, message=messages.get(reason, ''),
            reception=dict(dataset_label=self.tables.dataset_label if self.tables else None,
                is_fake=self.tables.is_fake if self.tables else False,
                physical_location_confirmed=False, **(dict(given_on=self.given_on) if self.given_on else {}), **metadata))

    @staticmethod
    def _match(query):
        if not isinstance(query, str) or not 0 < len(query) <= 1000:
            return None, None
        # Only this closed wording is handled. Unknown modifiers, multiple
        # questions and ambiguous partial names remain for the normal router.
        cleaned = normalize_wording(query.strip().rstrip('?!？.').strip())
        room = (re.fullmatch(r'(.{1,120}?)\s+өрөө\s+хаана(?:\s+байдаг)?\s*(?:вэ)?', cleaned, re.I)
                or re.fullmatch(r'өрөө\s+(.{1,120}?)\s+хаана(?:\s+байдаг)?\s*(?:вэ)?', cleaned, re.I)
                or re.fullmatch(r'where\s+is\s+room\s+(.{1,120})', cleaned, re.I))
        teacher = (re.fullmatch(r'(.{1,120}?)\s+багш\s+хаана(?:\s+(?:байна|байдаг))?\s*(?:вэ)?'
                    r'(?:\s*[,;]?\s*(даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням|mon|tue|wed|thu|fri|sat|sun)'
                    r'\s+(\d{2}:\d{2}))?', cleaned, re.I)
                   or re.fullmatch(r'where\s+is\s+teacher\s+(.{1,120}?)(?:\s+on\s+'
                    r'(mon|tue|wed|thu|fri|sat|sun)\s+(\d{2}:\d{2}))?', cleaned, re.I))
        for match in (room, teacher):
            if match and re.search(r'\b(?:болон|ба|мөн|эсвэл|and|or)\b|[,;?!/]', match[1], re.I):
                return None, None
        return room, teacher

    @staticmethod
    def _extra_match(query):
        if not isinstance(query, str) or not 0 < len(query) <= 1000:
            return None
        text = query.strip().rstrip('?!？.').strip()
        patterns = (
            ('office_full', r'(.{1,120}?) хаана байдаг вэ\?\s*Хэдэн цагт ажилладаг вэ'),
            ('room_floor', r'([^\s?!,;/]{1,120}) тоот (?:өрөө )?хэддүгээр давхарт (?:байдаг |байна )?вэ'),
            # Round 13: «508 тоот хаана вэ?» (also said in words: «таван зуун найм тоот»).
            ('room_floor', r'([^\s?!,;/]{0,20}\d[^\s?!,;/]{0,20}) тоот (?:өрөө )?хаана (?:байдаг |байна )?вэ'),
            ('office_floor', r'(.{1,120}?) хэддүгээр давхарт (?:байдаг |байна )?вэ'),
            # 11/23 (2): «Сургалтын алба бямба гарагт ажилладаг уу?», «… цайны цагаар ажилладаг уу?», «Санхүүгийн алба
            # хэдэн цаг хүртэл төлбөр авдаг вэ?» reached the FAQ router's «…хадгалсан асуулт алга. Тааж нэгтгэхгүй.»
            # Only the weekday hours are confirmed: a note with those hours and what is not known (office_note).
            ('office_weekend', r'(.{1,120}?) (?:бямба|ням|бямба,? ням|амралтын)(?: (?:гар[аи]гт|гар[аи]г|өдөр|өдөрт|өдрүүдэд))? '
                               r'(?:(?:хэдэн цагт|хэдэн цагаас|хэдэн цаг хүртэл) )?(?:ажилладаг|ажиллах|нээлттэй(?: байдаг)?|'
                               r'үйлчилдэг) (?:уу|юу|үү|вэ|бэ)'),
            # 1/2 (the 24 new talks): «Санхүүгийн алба амралтын дараа хэзээ ажиллаж эхлэх вэ?», «Шинэ жилийн амралтаар номын сан ажиллах уу?»
            # were «олдсонгүй», though the hours and the public holidays are known.
            ('office_after_break', r'(.{2,80}?) ' + _BREAK + _BREAK_OVER + ' ' + _WHICH_DATE + ' ' + _OPENS_AGAIN),
            ('office_after_break', _BREAK + _BREAK_OVER + r' (.{2,80}?) ' + _WHICH_DATE + ' ' + _OPENS_AGAIN),
            ('office_after_break', r'(.{2,80}?) (?:хэзээнээс|хэдний өдрөөс|хэдний өдөр|хэзээ) (?:ажиллаж|нээгдэж) (?:эхлэх|эхэлнэ)(?: (?:вэ|бэ))?'),
            ('office_after_break', _BREAK + _BREAK_OVER + '() ' + _WHICH_DATE + ' ' + _OPENS_AGAIN),      # no office named: the school
            ('office_in_break', r'(.{2,80}?) ' + _BREAK + _DURING + ' ' + _OPEN_THEN),
            ('office_in_break', _BREAK + _DURING + r' (.{2,80}?) ' + _OPEN_THEN),
            ('office_lunch', r'(.{1,120}?) (?:(?:өдрийн|үдийн) )?(?:цайны цаг(?:аар(?:аа)?|т(?:аа)?)|цайны завсарлагаар(?:аа)?) '
                             r'(?:ажилладаг|ажиллах|ажиллаж байгаа|нээлттэй(?: байдаг)?|үйлчилдэг|үйлчлэх|хаадаг|хаалттай(?: байдаг)?|амардаг|завсарладаг) (?:уу|юу|үү)'),
            ('office_payment_hours', r'(.{1,120}?) (?:хэдэн цаг хүртэл|хэдэн цагаас(?: хэдэн цаг хүртэл)?|хэдэн цагт|'
                                     r'хэдээс хэд хүртэл) (?:төлбөр|мөнгө)(?: хүлээн)? (?:авдаг|авах|төлүүлдэг) (?:вэ|бэ)'),
            # 12/21 (board followup-6): «Т.Оюунжаргал багш хэдэн цагт ажилладаг вэ?» — the working hours of a person in the table.
            ('teacher_work_hours', r'(.{1,120}?) багш (?:хэдэн цагт|хэдэн цагаас(?: хэдэн цаг хүртэл)?|хэдээс хэд хүртэл) '
                                   r'ажилладаг (?:вэ|бэ)'),
            # 11/18: with the offices' hours recorded, the other wordings of the same question too.
            # Round 25: opening and closing are the same hours («Сургалтын алба хэдэн цагт хаадаг вэ?»).
            ('office_hours', r'(.{1,120}?) (?:хэдэн цагт|хэдэн цагаас(?: хэдэн цаг хүртэл)?|хэдэн цаг хүртэл|хэдээс хэд хүртэл) '
                             + _OPEN_VERB + r' вэ'),
            ('office_hours', r'(.{1,120}?)(?:гийн|ны|ийн|ын) ажлын цаг (?:хэд|хэдэн|ямар)(?: вэ)?'),
            # 11/26 (7): without the genitive too («Санхүүгийн алба ажлын цаг хэд вэ?»); only a recorded office answers.
            ('office_hours', r'(.{1,120}?(?:алба|төв|сан|эмч|зүйч)) ажлын цаг (?:хэд|хэдэн|ямар)(?: вэ)?'),
            # 12/08 (12/03 weak answers): «Тэдэнтэй хэдэн цагт уулзаж болох вэ?» after an office, read as «Сургалтын
            # албатай хэдэн цагт уулзаж болох вэ?», said «олдсонгүй» although the office's hours are recorded. Only a
            # recorded office answers (a person's hours are not recorded: recognizes() leaves those to other paths).
            ('office_hours', r'(.{1,120}?)(?:тай|тэй|той) (?:хэдэн цагт|хэдэн цагаас|хэзээ) (?:очиж )?'
                             r'уулз(?:аж|ах) (?:болох|болно|боломжтой) (?:вэ|бэ)'),
            # 12/21 (board followup-2, -3): «Сургалтын албаны утас?», «Номын сангийн имэйл?» — an office's phone or e-mail
            # (the follow-up rewrite of «Утас нь?» after an office); before post_phone and role_email, which read the office as a post.
            ('office_phone', r'(.{1,80}?(?:алба|сан|төв))(?:ны|гийн|ийн|ын) (?:гар )?утас(?:ны дугаар)?(?: (?:нь )?(?:юу|хэд|ямар) (?:вэ|бэ))?'),
            ('office_email', r'(.{1,80}?(?:алба|сан|төв))(?:ны|гийн|ийн|ын) (?:и-?мэйл|имэйл|мэйл|цахим шуудан)(?: хаяг)?'
                             r'(?: (?:нь )?(?:юу|хэд|ямар) (?:вэ|бэ))?'),
            # A department's contact is its head (department_contact below), not an office's.
            ('office_contact', r'(?!.*тэнхим)(.{1,120}?)(?:тай|тэй|той) (?:яаж|хэрхэн) холбогдох (?:вэ|бэ)'),
            # 11/23 (check set Q38): «Химийн инженерийн тэнхимийн багш нар хаана суудаг вэ?» — the department's
            # teachers' room, like «… тэнхимийн багш нарын өрөө хаана вэ?».
            ('department', r'(.{1,120}?) тэнхим(?:ийн (?:байр|өрөө|багш(?:ийн| нар(?:ын)?)?(?: (?:ажлын )?өрөө)?))? хаана '
                           r'(?:байдаг |байна |байрладаг )?вэ'),
            # 11/17 (4): a phone question about a recorded teacher or class teacher. Staff phones
            # are never shown; as at the reception desk, the school e-mail is offered instead.
            # Round 4 (11/17): «Барилгын тэнхимийн утас хэд вэ?» showed another department's contact
            # block (with a mobile). The website's department contact is its head: the school e-mail
            # and room from the staff table, never a phone.
            ('department_phone', r'(.{1,80}?) тэнхимийн (?:эрхлэгчийн )?(?:холбоо барих )?утас(?:ны дугаар)?'
                                 r'(?: (?:юу|хэд|ямар) (?:вэ|бэ))?'),
            ('department_email', r'(.{1,80}?) тэнхимийн (?:эрхлэгчийн )?(?:и-?мэйл|имэйл|мэйл|цахим шуудан)(?: хаяг)?'
                                 r'(?: (?:юу|хэд|ямар) (?:вэ|бэ))?'),
            ('department_contact', r'(.{1,80}?) тэнхим(?:тэй|ийн эрхлэгчтэй) (?:яаж|хэрхэн) холбогдох (?:вэ|бэ)'),
            ('class_teacher_phone', r'(.{1,120}?) ангийн багшийн утас(?:ны дугаар)?(?: (?:юу|хэд|ямар) (?:вэ|бэ))?'),
            ('teacher_phone', r'(.{1,120}?) багшийн утас(?:ны дугаар)?(?: (?:юу|хэд|ямар) (?:вэ|бэ))?'),
            # 11/23: «Захирлын утасны дугаар хэд вэ?» got «мэдээлэл олдсонгүй»; parents ask the reception for a
            # phone and get the school e-mail (reception topic 2). Only a recorded post holder answers here.
            # Lazy so that «гар» stays out of the post («Захирлын гар утас …», code review 11/23).
            ('post_phone', r'((?:[^\s?!,;/]+ ){0,2}?[^\s?!,;/]{3,40}?) (?:гар )?утас(?:ны дугаар)?(?: (?:юу|хэд|ямар) (?:вэ|бэ))?'),
            # 11/17: a class teacher's school e-mail; before teacher_email, which would read
            # «КУ-2 ангийн» as a person's name.
            ('class_teacher_email', r'(.{1,120}?) ангийн багшийн (?:и-?мэйл|имэйл|мэйл|цахим шуудан)(?:ийн)?(?: хаяг)?'
                                    r'(?: (?:юу|хэд|ямар) (?:вэ|бэ))?'),
            # Round 9: the class teacher's recorded office; before teacher_room and the legacy
            # teacher lookup, which read «КУ-2 ангийн» as a person's name («багш олдсонгүй»).
            ('class_teacher_room', r'(.{1,120}?) ангийн багш(?:ийн (?:ажлын )?өрөө)? хаана (?:байдаг |байна )?вэ'),
            # 11/25: «КУ-2 анги одоо хаана байна вэ?» (the planner's wording): the lesson in progress and the next one.
            ('class_now', r'(.{1,120}?) анги одоо хаана хичээлтэй вэ'),
            ('class_day', r'(.{1,120}?) анги(?:йн)? (?:(даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням) гарагт|'
                          r'(өнөөдөр|маргааш|нөгөөдөр)) хэдэн цагт хичээлтэй вэ'),
            # 11/23 (check set Q36): a class code alone, without «анги» («КУ-4 мягмар гарагт хэдэн цагаас хичээлтэй вэ?»).
            ('class_day', r'([А-ЯӨҮЁ]{2,3}-\d) (?:(даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням) гарагт|'
                          r'(өнөөдөр|маргааш|нөгөөдөр)) хэдэн цагт хичээлтэй вэ'),
            # 12/23: «Намрын улирал хэзээ эхэлдэг вэ?» too, while the stored term is the autumn's.
            ('term_dates', r'(?:(?:энэ|сургуулийн) )?(?:(?:намрын|1-р|нэгдүгээр) )?(?:улирал|улирлын хичээл|хичээлийн улирал) хэзээ (дуус\w*|эхл\w*|эхэл\w*)(?: (?:вэ|бэ))?'),
            # Round 16: «Хичээл хэзээ эхэлсэн бэ?» showed a unit's founding in 2014. Only the past: «Хичээл
            # хэзээ дуусах вэ?» may ask about today's lessons.
            ('term_dates', r'(?:энэ )?(?:хичээлийн (?:шинэ )?жил|хичээл) хэзээ (эхэлсэн)(?: (?:вэ|бэ))?'),
            # «2026-2027 оны хичээлийн жил хэзээ эхлэх вэ?» (12/25): the year whose autumn the tables hold.
            ('term_dates', r'20\d\d ?[-–—] ?20\d\d оны хичээлийн жил хэзээ (эхэл\w*|эхл\w*)(?: (?:вэ|бэ))?'),
            # Round 14: «Улирлын амралт хэзээ эхлэх вэ?» was answered with the curriculum page: the term's end.
            ('term_break', r'(?:энэ )?(?:улирлын|өвлийн) амралт хэзээ (эхл\w*|эхэл\w*)(?: вэ)?'),
            # 12/21 (time-9, time-12): the break, the next term and the term exam are not in the calendar; the term's end is.
            ('term_calendar', r'((?:өвлийн |шинэ жилийн |хаврын |улирлын )?амралтын дараа) (?:хичээл|сургууль|хичээл сургууль) '
                              r'(?:хэзээ|хэдэнд|хэдний өдөр) (?:эхлэх|эхэлнэ|эхэлдэг|орох|цуглах)(?: (?:вэ|бэ))?'),
            ('term_calendar', r'((?:өвлийн|шинэ жилийн|хаврын|улирлын) амралт|(?:хаврын|хоёрдугаар|2-р|дараагийн|ирэх) улирал|'
                              r'улирлын шалгалт)(?: хэзээ)?(?: (?:эхлэх|эхэлнэ|эхэлдэг|болох|болно|болдог|дуусах|дуусна|эхлэх үү))?(?: (?:вэ|бэ))?'),
            # 12/26: «2-р улирлын хуваарь гарсан уу?», the day after the term, was asked back «аль хүний …».
            ('term_calendar', r'((?:хаврын|хоёрдугаар|2-р|дараагийн|ирэх|шинэ) улирлын (?:хичээлийн )?хуваарь)(?: (?:хэзээ|хэдийд))?'
                              r' (?:гарсан|гарах|гарна|гардаг|гарчихсан|бэлэн|бий|байна|байгаа)(?: (?:болсон|болох))?(?: (?:уу|үү|юу|вэ|бэ))?'),
            # 12/21 (time-9): the last lesson of a weekday, from the timetable.
            ('school_day_end', r'(?:(?:сургууль|коллеж|хичээл) )?(даваа|мягмар|лхагва|пүрэв|баасан|өнөөдөр|маргааш|нөгөөдөр)(?: гар[аи]гт| гараг|д)? '
                               r'(?:(?:сургууль|коллеж|хичээл) )?(?:хэдэн цагт|хэдэн цагаас|хэдэн цаг хүртэл) '
                               r'(?:тардаг|тарна|тарах|дуусдаг|дуусна|дуусах|хичээллэдэг)(?: (?:вэ|бэ))?'),
            # 12/21 (time-10): «Одоо сургууль нээлттэй юу?» — the working hours and the day, never a live status.
            ('school_open', r'(?:(?:сургууль|коллеж) )?(одоо|өнөөдөр|маргааш)(?: (?:сургууль|коллеж))? '
                            r'(?:(?:нээлттэй|онгорхой|хаалттай)(?: байна| байгаа| байдаг)?|ажиллаж (?:байна|байгаа)|ажиллана|ажиллах|ажилладаг) '
                            r'(?:уу|юу|үү)'),
            # 12/21 (followup-8): when the lessons of a day begin.
            ('day_start', r'(өнөөдөр|маргааш|нөгөөдөр|(?:даваа|мягмар|лхагва|пүрэв|баасан) гар[аи]гт) хичээл '
                          r'(?:хэдэн цагт|хэдээс) (?:эхлэх|эхэлнэ|эхэлдэг)(?: (?:вэ|бэ))?'),
            # 12/21 (time-8): one lesson of a class at an hour or a period of a day.
            ('class_at', r'([А-ЯӨҮЁ]{2,3}-\d) анги (?:(даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням) гарагт|(өнөөдөр|маргааш|нөгөөдөр)) '
                         r'(?:(\d{1,2}:\d{2}) цагт|(\d{1,2})-р цагт) хичээлтэй юу'),
            # 12/21 (time-8): which classes have a lesson at an hour of a day.
            ('time_classes', r'(өнөөдөр|маргааш|нөгөөдөр|(?:даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням) гар[аи]гт) '
                             r'(\d{1,2}:\d{2})(?: цагт|-?д)? ямар анги(?:ууд)? хичээлтэй вэ'),
            # Round 14: «Хичээл хэдэн минут үргэлжилдэг вэ?» showed the admission timeline.
            # 12/25: «Инженерийн ангийн нэг цаг хэдэн минут үргэлжлэх вэ?»: here a «цаг» is a lesson.
            ('lesson_length', r'(?:(?:[а-яөүё]+ )?(?:анги|курс)(?:ийн|йн) |танай |манай )?(?:нэг )?(хичээл|завсарлага|(?<=нэг )(?:цаг|пар))(?: нь)? хэдэн минут(?: (?:үргэлжилдэг|үргэлжлэх|байдаг|байх))?(?: вэ)?'),
            # 11/17 (5): the school day's lesson times, read from the whole timetable.
            # Round 25: «Сургууль хэдэн цагт тардаг вэ?», «Сүүлийн цаг хэдэн цагт дуусдаг вэ?» ask the same. The first
            # lesson only with its start and the last only with its end: that is what the answer gives (review).
            ('bell_schedule', r'(?:хичээл(?:үүд)?|сургууль) (?:хэдэн цаг(?:т|аас)|хэдэн цаг хүртэл|хэдээс) '
                              r'(эхэл\w*|эхл\w*|дуус\w*|тар\w*|ордог)(?: вэ)?'),
            ('bell_schedule', r'эхний (?:цаг|хичээл|пар) (?:хэдэн цаг(?:т|аас)|хэдээс) (эхэл\w*|эхл\w*)(?: вэ)?'),
            # 12/21 (board time-11): «Хоёр дахь цаг хэдэн цагаас эхлэх вэ?» — the n-th shared lesson time of the day.
            ('bell_period', r'(нэг|хоёр|гурав|дөрөв|тав|[1-5])(?:-р|-р| дахь| дэх| ?дугаар| ?дүгээр)? (?:цаг|хичээл|пар) '
                            r'(?:хэдэн цаг(?:т|аас)|хэдээс)(?: (?:эхэл\w*|эхл\w*|дуус\w*))?(?: (?:вэ|бэ))?'),
            ('bell_schedule', r'(?:сүүлийн|сүүлчийн) (?:цаг|хичээл|пар) (?:хэдэн цагт|хэдэн цаг хүртэл) (дуус\w*|тар\w*)(?: вэ)?'),
            # Round 25: the midday break between lessons, read from the timetable. Only when the question says
            # midday, long or lessons: a bare «цайны цаг» at the desk may ask when the staff are away, which is
            # not recorded, and a bare «завсарлага» may be the short breaks (review).
            ('lunch_break', r'((?:өдрийн|үдийн) (?:цайны цаг|цайны завсарлага|завсарлага)|их завсарлага'
                            r'|(?:хичээлийн|оюутны|оюутнуудын) (?:(?:өдрийн|үдийн) )?(?:цайны цаг|цайны завсарлага)) '
                            r'(?:хэдээс хэд хүртэл|хэдэн цагаас хэдэн цаг хүртэл|хэдэн цагт|хэдэн цагаас|хэзээ)'
                            r'(?: (?:байдаг|болдог|эхэлдэг))?(?: вэ)?'),
            # Round 9: «Хичээлийн хуваарь хаанаас харах вэ?» — the class timetable is shown here, by class.
            ('timetable_where', r'(?:хичээлийн |ангийн |цагийн )?хуваар\w* (?:хаанаас|хаана) (харах|үзэх|олох|харж болох)(?: вэ)?'),
            # 11/25: «Н.Соронзонболд багш гэж хэн бэ?», «… багшийн талаар хэлж өгөөч», or the name alone — who the
            # person is (post, room, school e-mail, lessons); «… гэж хэн бэ?» reached «Асуусан хүний нэр олдсонгүй».
            # Only a name written with its initial (the planner adds it), so «Математикийн багш хэн бэ?» stays a
            # subject question.
            ('person_about', PERSON_NAME + r'(?: багш)?(?: гэж)? (?:хэн|ямар хүн) (?:бэ|вэ)'),
            ('person_about', PERSON_NAME + r' багш(?:ийн|ийг)? (?:талаар|тухай|танилцуул\w*)(?: [^?!,;/]{0,60})?'),
            ('person_about', PERSON_NAME + r'(?: багш)?'),
            # Round 12: «Б.Сэлмаа багш ямар хичээл заадаг вэ?» — the subjects in the published timetable.
            ('teacher_subjects', r'(.{1,120}?) багш (?:(?:ямар(?: ямар)?|юу) хичээл (?:заадаг|ордог|заах|орох)|юу заадаг) (?:вэ|бэ)'),
            ('teacher_email', r'(.{1,120}?) багшийн (?:и-?мэйл|имэйл|мэйл|цахим шуудан)(?:ийн)?(?: хаяг)?(?: (?:юу|хэд|ямар) (?:вэ|бэ))?'),
            # 12/21 (board A1209-2): «Т.Оюунжаргалийн имэйл хаяг юу вэ?» (an initial, the name, a genitive in either vowel)
            # got the school's general e-mail; without «багшийн», only a name written with its initial.
            ('teacher_email', r'([А-ЯӨҮЁ]{1,2}\.\s?[А-ЯӨҮЁ][а-яөүё-]+) (?:и-?мэйл|имэйл|мэйл|цахим шуудан)'
                              r'(?:ийн)?(?: хаяг)?(?: (?:юу|ямар) (?:вэ|бэ))?'),
            ('teacher_room', r'(.{1,120}?) багшийн өрөө хаана (?:байдаг |байна )?вэ'),
            ('teacher_hours', r'(.{1,120}?) багш хэзээ оюутантай уулздаг вэ'),
            # 11/25: «… багштай яаж уулзах вэ?» — where the teacher sits, the timetable now, how to arrange it.
            ('teacher_meet', r'(.{1,120}?) багштай (?:(?:яаж|хэрхэн|хаана|хэзээ|одоо) )?уулз(?:ах|аж болох|аж болно) (?:вэ|бэ|уу)'),
            # 11/17 (5): a named day («маргааш», «даваа гарагт»); the published timetable only.
            ('teacher_day', r'(.{1,120}?) багш (өнөөдөр|маргааш|даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)'
                            r'(?: гарагт)? хичээлтэй юу'),
            # Round 15: «Б.Сэлмаа багш өнөөдөр хаана хичээл заах вэ?» — the day's lessons with their rooms.
            ('teacher_day_rooms', r'(.{1,120}?) багш (өнөөдөр|маргааш|даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)'
                                  r'(?: гарагт)? хаана (?:хичээл (?:заах|заадаг|орох|ордог)|хичээллэх|хичээллэдэг) (?:вэ|бэ)'),
            # Round 15: a room's timetable now or on a day («612 тоотод одоо хичээл орж байна уу?»).
            # 12/21 (g3): the room said as «410 өрөөнд» (not only «410 тоот»), «одоо» before the room, and «410 өрөөнд ямар
            # хичээл орох вэ?» with no day (today's lessons) or the day before the room («Маргааш 410 өрөөнд …») got the
            # website's «олдсонгүй» although the timetable holds them.
            ('room_now', r'([^\s?!,;/]{0,20}\d[^\s?!,;/]{0,20}) ' + _ROOM_WORD + r' одоо (?:хичээл(?: орж)? (?:байна|байгаа)|'
                         r'хичээлтэй|сул) (?:уу|юу|үү)'),
            ('room_now', r'одоо ([^\s?!,;/]{0,20}\d[^\s?!,;/]{0,20}) ' + _ROOM_WORD + r' (?:хичээл(?: орж)? (?:байна|байгаа)|'
                         r'хичээлтэй|сул) (?:уу|юу|үү)'),
            ('room_day', r'([^\s?!,;/]{0,20}\d[^\s?!,;/]{0,20}) ' + _ROOM_WORD + r' (даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням|'
                         r'өнөөдөр|маргааш)(?: гарагт)? (?:ямар хичээл (?:ордог|орох|байдаг|байх|орно)(?: (?:вэ|бэ))?|'
                         r'хичээлтэй юу|хичээл (?:байна|байгаа) юу|хичээл орох уу)'),
            ('room_day_lead', r'(өнөөдөр|маргааш|даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?: гарагт)? '
                              r'([^\s?!,;/]{0,20}\d[^\s?!,;/]{0,20}) ' + _ROOM_WORD + r' (?:ямар хичээл (?:ордог|орох|байдаг|байх|орно|байна)'
                              r'(?: (?:вэ|бэ))?|хичээлтэй юу|хичээл (?:байна|байгаа) юу|хичээл орох уу)'),
            ('room_today', r'([^\s?!,;/]{0,20}\d[^\s?!,;/]{0,20}) ' + _ROOM_WORD + r' ямар хичээл (?:орох|байх|орно|байна)(?: (?:вэ|бэ))?'),
            # 12/21 (g3): which classes have a lesson now.
            ('now_classes', r'(одоо) (?:ямар|аль|хэдэн) анги(?:ууд)? (?:хичээл дээр|хичээлтэй|хичээллэж)(?: (?:байна|байгаа))?(?: (?:вэ|бэ))?'),
            ('teacher_now', r'(.{1,120}?) багш одоо хичээлтэй юу'),
            ('class_room', r'(.{1,120}?) анги хаана хичээллэдэг вэ'),
            ('course_today', r'([1-9]|10)-р курс өнөөдөр хэдэн цагт хичээлтэй вэ'),
            ('class_teacher', r'(.{1,120}?) ангийн багш хэн бэ'),
            # Round 4 (11/17): «Сургуулийн захирал хэн бэ?», «Механик тэнхимийн эрхлэгч хэн бэ?»,
            # «Захиралтай уулзаж болох уу?» — a post recorded in the staff table. Claimed only when
            # the post names its holder(s) (_role_holders); otherwise the website path answers.
            # Round 12: «Сургуулийн захирлын нэр хэн бэ?» was read as the post «… захирлын нэр»; the name
            # question comes first. «Захирлыг хэн гэдэг вэ?» asks the same.
            # Round 15: «Математикийн багш хэн бэ?», «Физикийн хичээл хэн заадаг вэ?» — the published timetable.
            ('subject_teachers', r'(.{2,60}?) хичээл(?:ийг)? хэн (?:заадаг|заах|ордог|орох) (?:вэ|бэ)'),
            ('subject_teachers', r'(.{2,60}?) багш(?: нар)? хэн(?: хэн)? (?:вэ|бэ)'),
            # Round 19: «Англи хэлний багш нар хаана суудаг вэ?» asked which department; their recorded rooms.
            ('subject_teacher_rooms', r'(.{2,60}?) багш(?: нар)?(?:ын|ийн)?(?: (?:ажлын )?өрөө)? хаана (?:байдаг |байна |байрладаг )?'
                                      r'(?:вэ|бэ)'),
            # Round 19: «Карьер хөгжлийн төв хэн хариуцдаг вэ?» — the staff the table records for an office.
            # 11/28 sweep: «Номын сан дээр хэн ажилладаг вэ?» («дээр» is no part of the office's name).
            # 12/08: «Сургалтын алба хэн хэн ажилладаг вэ?» (a follow-up's rewrite) read «… алба хэн» as the office.
            ('office_staff', r'(.{2,80}?)(?:ыг|ийг|г| дээр)? (?:хэн(?: хэн)?|ямар ажилтан) (?:хариуцдаг|хариуцах|хариуцаж байна|'
                             r'ажилладаг) (?:вэ|бэ)'),
            # Round 20: «Номын сангийн ажилтан хэн бэ?» — the office's recorded staff.
            # 11/26 (7): «Ресепшний ажилтан хэн бэ?» asks the same. («… албаны дарга хэн бэ?» stays a post question:
            # role_holder below, which falls back to the office's recorded head — code review.)
            ('office_staff', r'(.{2,80}?)(?:гийн|ийн|ний|ын|ны|ий) (?:ажилтан(?: нар)?|ажилчид|ажилтнууд) '
                             r'хэн(?: хэн)? (?:вэ|бэ)'),
            ('role_name', r'(.{1,120}?) нэр (?:нь )?(?:юу|хэн) (?:вэ|бэ)'),
            ('role_name', r'(.{1,120}?)(?:ыг|ийг|г) хэн гэдэг (?:вэ|бэ)'),
            # Round 12: a post holder's school e-mail («Захирал хэн бэ?» then «Имэйл нь?» -> «Захирал имэйл»).
            ('role_email', r'(.{1,80}?) (?:и-?мэйл|имэйл|мэйл|цахим шуудан)(?: хаяг)?(?: (?:нь )?(?:юу|хэд|ямар) (?:вэ|бэ))?'),
            # 11/26 (7): «Захирал гэж хэн бэ?», «Сэтгэл зүйч гэдэг хүн хэн бэ?» ask who holds the post.
            ('role_holder', r'(.{1,120}?)(?: гэж| гэдэг(?: хүн)?)? (?:нь )?хэн (?:бэ|вэ)'),
            # 11/25: «Сэтгэл зүйчтэй яаж уулзах вэ?», «Захиралтай хаана уулзах вэ?» ask the same.
            ('role_meet', r'(.{1,120}?)(?:тай|тэй|той) (?:одоо )?(?:уулз(?:аж|ах) (?:болох|болно) уу|уулзах цаг (?:авч )?(?:болох|болно) уу|уулзах гэсэн(?: юм)?|'
                          r'уулзмаар байна|уулзъя|(?:яаж|хэрхэн|хаана|хэзээ) уулз(?:ах|даг) (?:вэ|бэ))'),
            # Round 12: «КУ-2 ангийн хичээл хэдэн цагт дуусдаг вэ?» (no day) — each weekday's lesson times.
            # «хэзээ эхлэх» (when the term begins) is not a lesson hour (review).
            ('class_hours', r'(.{1,120}?) анги(?:йн)? хичээл(?:үүд)? (?:хэдэн цагт|хэдэн цагаас) (?:дуус|тар|эхэл|эхл)\w*'
                            r'(?: (?:вэ|бэ))?'),
            # 12/25: «КУ-1 ангийн эхний хичээл хэдэд вэ» without a day.
            ('class_hours', r'(.{1,120}?) анги(?:йн)? (?:эхний|сүүлчийн|сүүлийн) хичээл(?: нь)? хэдэн цаг(?:т|аас|аар)(?: (?:эхэл|эхл|дуус|тар)\w*)?'
                            r'(?: (?:вэ|бэ))?'),
            # Round 18: «КУ-2 ангийн хуваарь» — the timetable asked as at the desk, without a question word.
            ('class_week', r'(?:энэ )?(?:долоо|7) хоногийн (?:хичээлийн )?хуваарь ([А-ЯӨҮЁа-яөүё]{2,3}-\d)(?: анги(?:йн)?)?'),
            ('class_week', r'(.{1,120}?) анги(?:йн)? (?:энэ )?(?:хичээлийн |цагийн |(?:долоо|7) хоногийн )*хуваарь(?: (?:юу|ямар) (?:вэ|бэ)| (?:харуулна уу|харуулаач|'
                           r'хэлнэ үү|хэлээч))?'),
            # Round 12: «Маргааш амралтын өдөр үү?», «Өнөөдөр хичээлтэй юу?» — the school calendar.
            ('calendar_day', r'(өнөөдөр|маргааш|нөгөөдөр|(?:ирэх|дараа(?:гийн)?) (?:долоо|7) хоногт?) (?:(?:сургууль|коллеж) )?(?:амралтын өдөр|амралт|амрах|амарна|амардаг|амарч байна|амарч байгаа|хичээлтэй|хичээл орох|хичээл орно|хичээл байх|хичээл байгаа|хичээл байна)(?: (?:үү|уу|юу))?'),
            # Round 22: «Ням гарагт хичээл ордог уу?» showed the office hours and a contest report; the timetable's
            # lessons on that weekday.
            ('weekday_lessons', r'(даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?: гар[аи]гт|д) (?:хичээл (?:ордог|байдаг|орох|орно|'
                                r'байна|байх|байгаа)|хичээлтэй|хичээллэдэг) (?:уу|юу|үү)'),
            # Round 16: «Энэ долоо хоногт амралтын өдөр бий юу?» joined a news date with an internship's
            # «амралтаар». The recorded holidays of this week; before place_exists.
            ('week_holidays', r'энэ (долоо хоног|7 хоног)(?:т|ийн)? (?:амралтын өдөр|амралт|баярын өдөр)'
                              r'(?: (?:бий|байгаа|байна|байдаг|байх))? (?:юу|уу|үү)'),
            # Round 13: «2 давхарт юу байдаг вэ?», «Хоёрдугаар давхарт ямар өрөөнүүд байдаг вэ?» — the rooms table.
            ('floor_rooms', r'((?:\d{1,2}(?:-?(?:р|дугаар|дүгээр))?|[а-яөүё]+(?:дугаар|дүгээр)|[а-яөүё]+|хонгил(?:ын)?)\s+давхарт|хонгилд)\s+'
                            r'(?:юу|ямар(?:\s+ямар)?\s+(?:өрөө\w*|алба\w*|юм))\s+(?:байдаг|байна|бий)(?:\s+(?:вэ|бэ))?'),
            # Plain "X хаана вэ?" is claimed only when X is a recorded office or group.
            ('place_where', r'(.{1,120}?) хаана (?:байдаг|байна|байрладаг)? ?вэ'),
            # Round 8: «Эмч байдаг уу?» — a recorded service or room purpose exists (claimed only
            # then). Not «байгаа/байна уу?»: that asks whether someone is there now, never confirmed.
            ('place_exists', r'(.{1,60}?) (?:байдаг|бий) (?:уу|юу|үү)'),
        )
        # Round 8: spoken and typed wordings; a question typed without its particle is also tried
        # with «вэ» and «бэ» («бэ» first after «хэн», so «КУ-2 ангийн багш хэн» is the class teacher).
        text = normalize_wording(text)
        candidates = [text]
        if not re.search(r'(?<!\w)(?:вэ|бэ|уу|үү|юу)$', text, re.I):
            candidates += ([text + ' бэ', text + ' вэ'] if re.search(r'(?<!\w)хэн$', text, re.I)
                           else [text + ' вэ', text + ' бэ'])
        if any(candidate.casefold() == 'ангийн багш хэн бэ' for candidate in candidates):
            return 'group_required', ''
        # «Хүүхдийнхээ ангийн багштай уулзмаар байна» (round 9): the class teacher without a class;
        # the class is asked for, not a department.
        if re.fullmatch(r'(?:(?:миний|манай)\s+)?(?:хүүхд\w*\s+)?ангийн\s+багш(?:тай|ийг)\s+'
                        r'(?:уулз|холбогд|ол)\w*(?:\s+\w+){0,2}', text.casefold()):
            return 'group_required', ''
        for candidate in candidates:
            for intent, pattern in patterns:
                match = re.fullmatch(pattern, candidate, re.I)
                if match:
                    # An office's own name may hold a comma («Дотоод хяналт, чанарын алба»); an unknown name is
                    # left to the website path by the office answers themselves.
                    if re.search(r'\b(?:болон|ба|мөн|эсвэл|and|or)\b|[;?!/]'
                                 + ('' if intent.startswith('office_') or intent in ('place_where', 'place_exists') else '|,'),
                                 match[1], re.I):
                        return None
                    # 12/21 (board A1209-2): «Пүрэвт номын сан хэдэн цагт ажилладаг вэ?» said «олдсонгүй»: a weekday
                    # before or after the office is the same confirmed weekday hours; Saturday or Sunday is the
                    # weekend note, as for «… бямба гарагт ажилладаг уу?».
                    if intent == 'office_hours':
                        day = _OFFICE_DAY.search(match[1])
                        if day:
                            rest = (match[1][:day.start()] + ' ' + match[1][day.end():]).strip()
                            if rest:
                                return ('office_weekend' if day.group(1).casefold() in ('бямба', 'ням') else 'office_hours',
                                        ' '.join(rest.split()))
                    # A day question carries its group or teacher and its day.
                    if intent == 'room_day_lead':
                        return 'room_day', (match[2], match[1])
                    if intent == 'room_today':
                        return 'room_day', (match[1], 'өнөөдөр')
                    if intent == 'now_classes':
                        return intent, ''
                    if intent in ('class_day', 'teacher_day', 'teacher_day_rooms', 'room_day'):
                        return intent, (match[1], next(group for group in match.groups()[1:] if group))
                    if intent == 'class_at':
                        return intent, (match[1], match[2] or match[3], match[4], match[5])
                    if intent == 'time_classes':
                        return intent, (match[1], match[2])
                    return intent, match[1]
        return None

    # The planner's reading of a sentence with no question that names a class, a teacher or an office (11/28 (4)).
    _STATEMENT_ABOUT = re.compile(r'(.{2,80}?) — юу мэдэх вэ\?')

    def _what_about(self, query, thing):
        """«КУ-2 анги — юу мэдэх вэ?»: what the visitor wants to know about the thing, with questions to choose from."""
        if thing.endswith(' анги'):
            asks = [thing + ' хаана хичээллэдэг вэ?', thing[:-len(' анги')] + ' ангийн багш хэн бэ?',
                    thing + ' өнөөдөр ямар хичээлтэй вэ?']
            said = thing[:-len(' анги')] + ' ангийн'
        elif thing.endswith(' багш'):
            asks = [thing + ' хаана суудаг вэ?', thing + ' ямар хичээл заадаг вэ?', thing + 'тай яаж уулзах вэ?']
            said = thing + 'ийн'
        else:
            asks = [thing + ' хаана байдаг вэ?', thing + ' хэдэн цагт ажилладаг вэ?', thing + ' дээр хэн ажилладаг вэ?']
            said = None                     # an office's name takes no ending the table did not write
        result = self._result(query, None, 'reception_what_about')
        result.update(message=((said[:1].upper() + said[1:] + ' талаар юу') if said else 'Юу') + ' мэдэхийг хүсэж байна вэ? Жишээ нь: '
                      + ', '.join('«' + ask + '»' for ask in asks) + '.', suggestions=asks)
        return result

    def recognizes(self, query):
        if not self.enabled:
            return False
        if claims_date(query) and self._calendar_known():
            return True
        if self.complete and desk_questions.claim(self, query) is not None:
            return True
        if isinstance(query, str) and self._STATEMENT_ABOUT.fullmatch(query):
            return True
        if isinstance(query, str) and asks_meeting_nobody(normalize_wording(query)):
            return True
        if self._room_what(query) is not None or (self.complete and self._exact_post_people(query) is not None):
            return True
        if self.complete and self._department_staff(query) is not None:
            return True
        if self._labs(query) is not None or self._class_subject(query) is not None or self._teacher_week(query) is not None:
            return True
        if self._asks_lunch_break(query) or self._asks_school_hours(query) or self._asks_weekend_hours(query):
            return True
        if self.complete and (self._teacher_time_slots(query) is not None or self._unscheduled_staff(query) is not None
                              or self._shared_given_name(query) or self.post_question(query) is not None
                              or self._office_at(query) is not None):
            return True
        extra = self._extra_match(query)
        if extra is not None and extra[0] == 'person_about':
            # Only a person in the staff table; another name goes on to the website's teacher introductions.
            return self._staff_named(extra[1]) is not None
        if extra is not None and extra[0] == 'place_exists':
            return self._service(extra[1]) is not None or bool(self._purpose_rooms(extra[1]))
        if extra is not None and extra[0] == 'place_where':
            return (any(self._match(query)) or self._place(extra[1]) is not None
                    or bool(self._purpose_rooms(extra[1])) or self._post_holder(extra[1]) is not None)
        if extra is not None and extra[0].startswith('department_'):
            return any(self._match(query)) or len(self._role_holders(extra[1] + ' тэнхимийн эрхлэгч', True)) == 1
        if extra is not None and extra[0] in ('role_holder', 'role_name', 'role_meet'):
            holders = self._role_holders(extra[1], extra[0] == 'role_meet') or self._office_heads(extra[1])
            return any(self._match(query)) or (len(holders) == 1 if extra[0] == 'role_meet' else bool(holders))
        if extra is not None and extra[0] in ('subject_teachers', 'subject_teacher_rooms', 'room_now', 'room_day'):
            return any(self._match(query)) or self._claims(extra)
        if extra is not None and extra[0] == 'office_staff':
            return any(self._match(query)) or bool(self._office_staff(extra[1]))
        if extra is not None and extra[0] == 'office_hours':
            # Claimed only when the tables answer it (an office, a post); «Гал тогоо хэдэн цагт нээдэг вэ?» goes
            # on to the other paths (review, round 25).
            return any(self._match(query)) or self.answer(query) is not None
        if extra is not None and extra[0] == 'office_contact':
            # A post one person holds («Сэтгэл зүйчтэй хэрхэн холбогдох вэ?»): their school e-mail (round 20).
            return (any(self._match(query)) or self._service(extra[1]) is not None
                    or len(self._role_holders(extra[1], True)) == 1)
        if extra is not None and extra[0] == 'floor_rooms':
            return _floor_number(extra[1]) is not None and bool(self.tables and self.tables.rooms)
        if extra is not None and extra[0] == 'role_email':
            holders = self._role_holders(extra[1])
            return any(self._match(query)) or len(holders) == 1
        if extra is not None and extra[0] in ('class_hours', 'class_week'):
            return any(self._match(query)) or self._group_named(extra[1]) is not None and bool(self.tables.timetable)
        if extra is not None and extra[0] == 'department':
            # Claimed only with a recorded room; another department goes on to the website (review, round 18).
            return any(self._match(query)) or bool(self._department_rooms(extra[1]))
        if extra is not None and extra[0] == 'teacher_subjects':
            person = self._staff_named(extra[1])
            teaches = person is not None and any(_key(lesson.teacher) == _key(person.name) for lesson in self.tables.timetable)
            return any(self._match(query)) or person is not None and (any(
                _key(lesson.teacher) == _key(person.name) and lesson.subject for lesson in self.tables.timetable)
                or (not teaches and self.tables.timetable_complete))
        if extra is not None and extra[0] == 'calendar_day':
            return self._calendar_known() and bool(self.tables.timetable)
        if extra is not None and extra[0] == 'week_holidays':
            return self._calendar_known()
        if extra is not None and extra[0] == 'weekday_lessons':
            return bool(self.tables and self.tables.timetable)
        if extra is not None and extra[0] == 'timetable_where':
            return bool(self.tables and self.tables.timetable)
        if extra is not None and extra[0] in ('teacher_phone', 'class_teacher_phone'):
            # An unrecorded name stays with the staff path, which says phones are not shown.
            return any(self._match(query)) or self._phone_owner(*extra) is not None
        if extra is not None and extra[0] == 'post_phone':
            return self._post_holder(extra[1]) is not None
        if extra is not None and extra[0] in ('office_phone', 'office_email'):
            return self._service(extra[1]) is not None or bool(self._office_staff(extra[1]))
        if extra is not None and extra[0] == 'teacher_work_hours':
            return self._staff_named(extra[1]) is not None
        if extra is not None and extra[0] in _OFFICE_NOTES:
            return self._service(extra[1]) is not None
        if extra is not None and extra[0] in ('office_after_break', 'office_in_break'):
            return self._break_hours_of(extra[1]) is not None
        return any(self._match(query)) or extra is not None

    def _room_of(self, person):
        """The recorded room row of a staff member, or None."""
        if person is None or not person.room:
            return None
        return next((room for room in self.tables.rooms if _key(room.name) == _key(person.room)), None)

    def _school_window(self):
        """The school's confirmed working hours in minutes («08:00–17:00», config ``corrections``), or None."""
        return _range_minutes(self.tables.school_hours)

    def _next_school_day(self, after, now):
        """The first day after ``after`` the timetable applies to (a weekday in the term, not a recorded holiday), or None
        when the term ends first or the calendar cannot tell."""
        for offset in range(1, 22):
            day = after + timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            reason = self._calendar_reason(now, day)
            if reason is None:
                return day
            if reason != 'reception_holiday':
                return None
        return None

    def _teacher_schedule(self, person, now):
        """«Хуваариар өнөөдөр (баасан, 11/27): хичээлтэй — 08:00–09:30 КУ-2 (402 тоот); хичээлгүй — 09:30–17:00.» — the
        day a visitor can still meet ``person``: today from now while the school day lasts, else the next school day,
        with a sentence why («Өнөөдөр бүртгэсэн амралтын өдөр.»). Free stretches only within the confirmed school hours,
        30 minutes or longer, with the lunch break named when one falls in them (11/26, the user: «уулзах цаг …
        хуваариас шүүгээд хичээлтэй үгүй юу гэдгийг хар»). None without a clock, for staff with no lessons, with a
        partial timetable or when the calendar cannot tell. Never says where the person is."""
        if (self.tables is None or not isinstance(now, datetime) or not self.tables.timetable_complete
                or not any(_key(lesson.teacher) == _key(person.name) for lesson in self.tables.timetable)):
            return None
        window = self._school_window()
        if window is None:
            return None       # without the school's confirmed hours neither «today from now» nor «free» can be told
        today, minute = now.date(), now.hour * 60 + now.minute
        reason = self._calendar_reason(now)
        if reason not in (None, 'reception_holiday'):
            return None
        intro = ''
        if reason is None and today.weekday() < 5 and minute < window[1]:
            day = today
            start = max(minute, window[0])
            label = 'өнөөдөр (' + _MN_DAYS[day.weekday()] + ', ' + day.strftime('%m/%d') + ')'
            if minute > window[0]:
                label += ', ' + _clock(minute) + '-аас хойш'
        else:
            if reason == 'reception_holiday':
                intro = 'Өнөөдөр бүртгэсэн амралтын өдөр. '
            elif today.weekday() >= 5:
                intro = 'Өнөөдөр ' + _MN_DAYS[today.weekday()] + ' гараг. '
            else:
                intro = 'Өнөөдрийн ажлын цаг (' + self.tables.school_hours + ') дууссан. '
            day = self._next_school_day(today, now)
            if day is None:
                end = self.tables.term_end
                return intro + ('Энэ улирлын хуваарь ' + end.isoformat() + '-нд дууссан; ' if end else '') + \
                    'дараагийн хичээлийн өдрийн хуваарь бүртгэгдээгүй.'
            start = window[0]
            label = 'дараагийн хичээлийн өдөр — ' + _MN_DAYS[day.weekday()] + ' (' + day.strftime('%m/%d') + ')'
        plan = self._day_plan(person, day, start, window)
        if plan == 'хичээлгүй':
            return intro + 'Хуваариар ' + label + ' хичээлгүй.'
        # 11/30, the user: «not fully understandable, make it easier» — the day as one line per stretch of time, in
        # time order, the stretch going on now marked, instead of one long «хичээлтэй — …; хичээлгүй — …» sentence.
        label = re.sub(r', \d{2}:\d{2}-аас хойш$', '', label)
        return intro + 'Хуваариар ' + label + ':\n' + self._day_lines(person, day, start, window,
                                                                    minute if day == today else None)

    def _day_lines(self, person, day, start, window, now_minute=None):
        """«• 08:00–11:05 — хичээлтэй: КУ-3, 401 тоот (одоо)» / «• 12:40–17:00 — хичээлгүй (цайны цаг 12:40–13:20)»:
        the lessons not over yet and the free stretches of 30 minutes or longer, one line each, in time order."""
        busy = [(span, slot) for span, slot in self._day_slots(person, day) if span[1] > start]
        rows, cursor = [], start
        for (begin, end), slot in busy:
            if min(begin, window[1]) - cursor >= 30:
                rows.append((cursor, min(begin, window[1]), None))
            rows.append((begin, end, slot))
            cursor = max(cursor, end)
        if window[1] - cursor >= 30:
            rows.append((cursor, window[1], None))
        lunch = _range_minutes(self.tables.lunch_break)
        lines = []
        for begin, end, slot in rows:
            if slot is None:
                text = 'хичээлгүй'
                if lunch and begin < lunch[1] and lunch[0] < end:
                    text += ' (цайны цаг ' + self.tables.lunch_break + ')'
            else:
                text = 'хичээлтэй: ' + ', '.join(slot['groups']) + (
                    ', ' + ', '.join(slot['rooms']) + ' тоот' if slot['rooms'] else '')
            if now_minute is not None and begin <= now_minute < end:
                text += ' (одоо)'
            lines.append('• ' + _clock(begin) + '–' + _clock(end) + ' — ' + text)
        return '\n'.join(lines)

    def _now_sentence(self, person, now):
        """«Одоо (даваа 10:48) хуваариар хичээлтэй: 08:00–11:05 КУ-3 (401 тоот).» — what the timetable says about this
        minute, said plainly first; None when the hour cannot be read (no clock, partial timetable, a day off)."""
        window = self._school_window() if self.tables is not None and self.tables.timetable_complete else None
        if window is None or not isinstance(now, datetime) or self._calendar_reason(now) is not None \
                or now.weekday() >= 5:
            return None
        minute = now.hour * 60 + now.minute
        status, _ = self._status_at(person, now.date(), minute, now.date(), minute, window)
        return ('Одоо (' + _MN_DAYS[now.weekday()] + ' ' + _clock(minute) + ') хуваариар ' + status + '.')

    def _schedule_reply(self, query, person, schedule, prefix=''):
        """A teacher asked about outside the school day: the person, the office and the day a visitor can come."""
        # What was asked (in class? where?) first, then who and where the office is (CLAUDE.md 11/25 (2)).
        text = (prefix + person.name + ' — ' + schedule[:1].lower() + schedule[1:]
                + ('\n' if '\n' in schedule else ' ')        # after a day told line by line the rest starts its own line
                + ('Албан тушаал: ' + person.role + '.' if person.role else '') + self._workplace(person)
                + ' Хуваарь өөрчлөгдөж болно; өрөөндөө байгааг батлахгүй.'
                + (' Сургуулийн имэйл: ' + person.email + '.' if person.email else ''))
        return self._result(query, text, 'reception_teacher_schedule', source_table='timetable')

    def _workplace(self, person):
        """« Ажлын өрөө: 508 тоот, 5-р давхар.» from the rooms table, or nothing."""
        room = self._room_of(person)
        return (' Ажлын өрөө: ' + room.name + ' тоот, ' + floor_text(room.floor) + '.') if room else ''

    @staticmethod
    def _office_text(service, room):
        """«Сургалтын алба: 4-р давхар, 406 тоот. Ажлын цаг 08:00–17:00.» — where and, when the school
        confirmed it, when (the user asked on 11/20 that office answers say the hours too)."""
        return (service.name + ': ' + floor_text(room.floor) + ', ' + room.name + ' тоот.'
                + (' Ажлын цаг ' + service.office_hours + '.' if _recorded(service.office_hours) else ''))

    def _break_hours_of(self, value):
        """(name, hours, place) of an office, or of the school itself, whose working hours are recorded; else None."""
        if not _key(value) or re.fullmatch(r'(?:(?:танай|манай|энэ) )?(?:сургууль|коллеж|шмтк)(?: өөрөө| маань| чинь)?', _key(value)):
            return ('Сургууль', self.tables.school_hours, '') if self.tables.school_hours else None
        found = self._service(value)
        if found is None or not _recorded(found[1].office_hours):
            return None
        return found[1].name, found[1].office_hours, ' (' + floor_text(found[0].floor) + ', ' + found[0].name + ' тоот)'

    def _next_work_day(self, now):
        """The first weekday from now on that is no public or recorded holiday; today while the working hours last."""
        window = self._school_window()
        for offset in range(0 if window and now.hour * 60 + now.minute < window[1] else 1, 15):
            day = now.date() + timedelta(days=offset)
            if day.weekday() < 5 and not self._public_holiday(day) and day not in self.tables.holidays:
                return day
        return None

    def _break_reply(self, query, intent, value, now, reply, missing):
        """Whether an office works in the holidays, or when it opens after them: its working hours, the public holiday near by and the
        next working day. That the school may close longer is not recorded, and that is said."""
        known = self._break_hours_of(value)
        if known is None:
            return None
        if not isinstance(now, datetime):
            return missing('reception_date_required')
        name, hours, place = known
        works = name + ' ажлын өдрүүдэд ' + hours + ' цагийн хооронд ажилладаг' + place + '.'
        day = self._next_work_day(now)
        label = self._day_label(day, now.date()) if day else ''
        coming = ('' if not day else label[:1].upper() + label[1:] + ' ажлын өдөр.' if day == now.date() else 'Дараагийн ажлын өдөр: ' + label + '.')
        unsure = 'Сургууль үүнээс өөр өдөр амрах эсэх энд бүртгэгдээгүй.'
        if intent == 'office_after_break':
            return reply(' '.join(filter(None, (coming, works, unsure))), 'rooms', 'reception_break_hours')
        if re.search(r'шинэ\s+жил', query.casefold()):
            near = date(now.year + (now.month > 6), 1, 1)
        else:
            near = next((one for one in (now.date() + timedelta(days=offset) for offset in range(15)) if self._public_holiday(one)), None)
        holiday = f'{near.month}-р сарын {near.day}' + self._public_holiday(near) if near else ''
        return reply('\n'.join(filter(None, (works, holiday, coming, unsure))), 'rooms', 'reception_break_hours')

    def _office_note(self, query, intent, service, room, prefix):
        """An office's weekend, lunch-break or payment hours: the confirmed weekday hours and the place, then what is
        not known — a note to read with the referral, not an answer (11/23 (2))."""
        hours = (service.name + ' ' + service.office_hours + ' цагийн хооронд ажилладаг (' + floor_text(room.floor)
                 + ', ' + room.name + ' тоот). ') if _recorded(service.office_hours) else ''
        if intent == 'office_weekend':
            unknown = 'Бямба, ням гарагийн ажлын цагийн мэдээлэл алга.' if hours else 'Ажлын цагийн мэдээлэл алга.'
        elif intent == 'office_lunch':
            unknown = (('Сургуулийн цайны цаг ' + self.tables.lunch_break + '. ') if self.tables.lunch_break else '') + \
                      'Цайны цагаар ажилладаг эсэх мэдээлэл алга.'
        else:
            unknown = 'Төлбөр хүлээн авах цагийн тусгай мэдээлэл алга.'
        result = self._result(query, None, 'reception_office_note', source_table='rooms')
        result['message'] = prefix + hours + unknown
        return result

    def _post_room(self, person):
        """«Захирал (Т.Оюунжаргал): 508 өрөө, 5-р давхар.» for a post holder with a recorded room."""
        room = self._room_of(person)
        return (person.role + ' (' + person.name + '): ' + floor_text(room.floor) + ', ' + room.name + ' тоот.'
                + ' Яг одоо өрөөндөө байгаа эсэхийг мэдэх боломжгүй.')

    def _class_teacher_of(self, value):
        """(class, its teacher's staff row or None, reason or None). «Хүүхдийн ангийн багш …» names no
        class code and asks which class (review, round 9)."""
        if not re.search(r'[А-ЯӨҮЁа-яөүё]{2}-\d', value):
            return None, None, 'reception_group_required'
        group = next((group for group in self.tables.classes if _key(group.group) == _key(value)), None)
        if group is None or not group.teacher:
            return None, None, 'reception_lookup_missing'
        return group, next((person for person in self.tables.staff if _key(person.name) == _key(group.teacher)), None), None

    def _post_holder(self, value):
        """The one person holding the asked post, with a recorded room, when the asked head noun is
        the post's own («захирлын» / «Захирал»), not a facility a post mentions («… лабораторийн
        эрхлэгч»), review round 5; else None."""
        # 11/26 (7): a department's head too («Компьютерын ухааны тэнхимийн эрхлэгчийн өрөө хаана вэ?» said «өрөөг
        # баталсангүй»): where the head sits is in the staff table, not on the department's page.
        holders = self._role_holders(value, True)
        person = holders[0] if len(holders) == 1 else None
        asked = re.findall(r'[а-яөүё]+', _key(value))[-1:]
        post = re.findall(r'[а-яөүё]+', _key(person.role))[-1:] if person else []
        if not (asked and post and asked[0][:4] == post[0][:4]):
            return None
        return person if self._room_of(person) is not None else None

    def _role_holders(self, value, departments=False):
        """Staff whose recorded post, read with its office or department, holds every word of the
        asked post: «захирал» -> the director, «Механик тэнхимийн эрхлэгч» -> that head, a bare
        «тэнхимийн эрхлэгч» -> every head. A personal name, a post nobody holds, or a word as
        common as «багш» (more than eight people) gives [] and the website path answers."""
        if self.tables is None:
            return []
        words = [word for word in re.findall(r'[а-яөүё]+', _key(value)) if not word.startswith('сургуул')]
        # «багш», «ажилтан» name no post. Who heads a department is on its website page, which the
        # teacher directory answers with its source (W04-A11), so ``departments`` is only for the
        # contact and meeting wordings the website does not answer (round 4 review).
        generic = any(word.startswith(('багш', 'ажилт')) for word in words)
        if (not words or len(words) > 6 or generic
                or (not departments and any(word.startswith('тэнхим') for word in words))):
            return []
        exact = [person for person in self.tables.staff if _key(person.role) == ' '.join(words)]
        if exact:
            return exact if len(exact) <= 8 else []
        found = []
        for person in self.tables.staff:
            if not person.role.strip():
                continue      # no recorded post: never a post holder
            own = re.findall(r'[а-яөүё]+', _key(person.role + ' ' + person.department))
            # «Эмчийн имэйл хаяг юу вэ?» (12/23): a three-letter post is known without its ending.
            if all(any(other == word or other == re.sub(r'(?:ийн|ын|ний|ны)$', '', word)
                       or (len(word) >= 4 and other.startswith(word[:4])) for other in own)
                   for word in words):
                found.append(person)
        # «захирлын нэр» names the director, not also «Захирлын туслах»: a post whose every word was
        # asked wins over posts with words of their own.
        whole = [person for person in found if all(
            any(word == other or (len(word) >= 4 and other.startswith(word[:4])) for word in words)
            for other in re.findall(r'[а-яөүё]+', _key(person.role)))]
        found = whole or found
        return found if len(found) <= 8 else []

    def _phone_owner(self, intent, value):
        """(person, class group or None) for a phone question about a recorded teacher."""
        if self.tables is None:
            return None
        group = None
        name = value
        if intent == 'class_teacher_phone':
            group = next((group for group in self.tables.classes if _key(group.group) == _key(value)), None)
            if group is None or not group.teacher:
                return None
            name = group.teacher
        person = next((person for person in self.tables.staff if _key(person.name) == _key(name)), None)
        return (person, group) if person is not None else None

    def _service(self, value):
        """(room, service) by exact name, or by a unique shorter name such as
        «Карьер хөгжлийн төв» for «Гадаад харилцаа, карьер хөгжлийн төв»."""
        if self.tables is None:
            return None
        name = _key(value)
        pairs = [(room, service) for room in self.tables.rooms for service in room.services]
        exact = [pair for pair in pairs if _key(pair[1].name) == name]
        if len(exact) == 1:
            return exact[0]
        partial = [pair for pair in pairs if len(name) >= 6 and name in _key(pair[1].name)]
        if len(partial) == 1:
            return partial[0]
        # 12/21: «Карьерын төв байдаг уу?» — the asked words, each a genitive ending aside, in the name's word order.
        stems = [re.sub(r'(?:ийн|ын|ний|ны)$', '', word) for word in re.findall(r'[а-яөүё]+', name)]
        if len(stems) < 2 or any(len(stem) < 3 for stem in stems):
            return None

        def in_order(service_name):
            words = iter(re.findall(r'[а-яөүё]+', _key(service_name)))
            return all(any(word == stem or word.startswith(stem) and len(word) - len(stem) <= 3 for word in words)
                       for stem in stems)

        loose = [pair for pair in pairs if in_order(pair[1].name)]
        return loose[0] if len(loose) == 1 else None

    def _purpose_rooms(self, value):
        """Rooms whose recorded purpose ends with the asked place word for word, at most three:
        «Хурлын заал» -> 809, «Лекцийн танхим» -> «Бага лекцийн танхим» 602. A purpose as common as
        «Анги», a room code («809 өрөө») or a near spelling («Цахим» / «Цахилгааны») names none."""
        if self.tables is None or re.search(r'\d', value):
            return []
        words = re.findall(r'[а-яөүё]+', _key(value))
        if words in (['лаборатори'], ['лаб'], ['лабораториуд']):
            # 11/28 (6) sweep: «лаборатори хаана байдаг вэ» named none (too many); every lab, at most twelve.
            labs = [room for room in self.tables.rooms if re.search(r'лаб', _key(room.purpose or ''))]
            return sorted(labs, key=lambda room: (room.floor, room.name))[:12]
        found = [room for room in self.tables.rooms
                 if words and re.findall(r'[а-яөүё]+', _key(room.purpose or ''))[-len(words):] == words]
        if not found and len(words) >= 2:
            # 11/26: «гагнуурын лаборатори» is «Туршилтын өрөө/Гагнуур лаб» — each part of a joined purpose, «лаб» as
            # «лаборатори», a genitive ending aside; two words or more, so «лаборатори» alone names none.
            def plain(text):
                return [re.sub(r'(?:ийн|ын|ний|ны)$', '', 'лаборатори' if word == 'лаб' else word)
                        for word in re.findall(r'[а-яөүё]+', _key(text))]
            asked = plain(value)
            found = [room for room in self.tables.rooms
                     if any(plain(part)[-len(asked):] == asked for part in (room.purpose or '').split('/'))]
            if not found and asked[-1] == 'өрөө':
                # 12/21: «Компьютерийн өрөө» is the table's «Компьютерын лаборатори» (or a «… кабинет», «… танхим», «Хурлын заал»).
                kinds = ('лаборатори', 'кабинет', 'танхим', 'заал')
                for kind in kinds:
                    # «Химийн лабораторийн өрөө»: the kind already said before «өрөө».
                    other = asked[:-1] if asked[-2:-1] == [kind] else asked[:-1] + [kind]
                    found = [room for room in self.tables.rooms
                             if any(plain(part)[-len(other):] == other for part in (room.purpose or '').split('/'))]
                    if found:
                        break
        # Round 19: «Багш нарын өрөө хаана вэ?» — seven rooms, most of them a department's; up to eight when
        # the rooms name at least two departments, which then tell them apart («Анги» names none).
        return (found if 1 <= len(found) <= 3 or len(found) <= 8 and len({room.department for room in found if room.department}) >= 2
                and sum(not room.department for room in found) <= 1 else [])

    def _purpose_reply(self, rooms):
        # Rooms grouped under their own recorded purpose («Гадаад хэлний кабинет», «Хэлний кабинет»).
        groups = {}
        labelled = len({room.department for room in rooms}) > 1
        for room in rooms:
            groups.setdefault(room.purpose, []).append(floor_text(room.floor) + ', ' + room.name + ' тоот'
                                                       + (' (' + room.department + ')' if labelled and room.department else ''))
        return '; '.join(purpose + ': ' + '; '.join(places) for purpose, places in groups.items()) + '.'

    def _place(self, value):
        """A recorded office or class group named in a plain location question."""
        if self.tables is None:
            return None
        name = _key(re.sub(r'\s+анги(?:йн)?$', '', value.strip(), flags=re.I))
        found = self._service(value) or self._service(re.sub(r'(?:гийн|ийн|ын|ны)\s+өрөө$', '', value.strip(), flags=re.I))
        if found is not None:
            return 'office', found[0], found[1]
        group = next((group for group in self.tables.classes if _key(group.group) == name), None)
        return ('class', group, None) if group is not None else None

    def _department_rooms(self, value):
        """Rooms recorded for a department, its teachers' room first; also by a short name («Механик тэнхим»
        is «Механик инженерийн тэнхим», round 18). Affiliated rooms, not proof of a unique department office.
        The department words are rule_selector's (one table, cached)."""
        from rule_selector import _department_stem

        def unit(text):
            return _key(re.sub(r'\s*тэнхим\w*$', '', text.strip(), flags=re.I))
        asked = _department_stem(value + ' тэнхим')
        return sorted((room for room in (self.tables.rooms if self.tables else ()) if room.department and (
            unit(value) in {unit(room.department), unit(room.department) + 'ы'}
            or asked is not None and _department_stem(room.department) == asked)),
            key=lambda room: 'багш нарын өрөө' not in (room.purpose or '').casefold())

    def _claims(self, extra):
        """Whether the tables can answer a timetable intent (round 15). recognizes() and answer() share it:
        rag_runtime.route calls answer() alone, so an unclaimed question must get None there and go on
        to the website path (review: «Барилгын тэнхимийн багш нар хэн хэн бэ?» lost its roster)."""
        intent, value = extra
        if self.tables is None or not self.tables.timetable:
            return False
        if intent in ('subject_teachers', 'subject_teacher_rooms'):
            return bool(self._subject_teachers(value))
        if intent in ('room_now', 'room_day'):
            return self._room_named(value if intent == 'room_now' else value[0]) is not None
        return True

    def _room_named(self, name):
        """The recorded name of a room in the rooms table or the timetable, or None."""
        for room in self.tables.rooms:
            if _key(room.name) == _key(name):
                return room.name
        return next((lesson.room for lesson in self.tables.timetable if _key(lesson.room) == _key(name)), None)

    def _resolve_day(self, day, now, subject):
        """(weekday, «маргааш (пүрэв)» / «даваа гарагт», None) for a named or relative day, or (None, None,
        result) when the calendar says the day has no timetable (shared by the day intents, review)."""
        if _key(day) not in _RELATIVE_DAYS:
            weekday = _DAY_LOOKUP[_key(day)]
            return weekday, _MN_DAYS[weekday] + ' гарагт', None
        target, reason = self._relative_day(day, now)
        if target is None:
            return None, None, ('missing', reason)
        weekday = target.weekday()
        when = _key(day) + ' (' + _MN_DAYS[weekday] + ')'
        if reason == 'reception_holiday':
            return None, None, ('reply', subject + ' — ' + when + ' нь бүртгэсэн амралтын өдөр; хуваарьт хичээл байхгүй.')
        if reason:
            return None, None, ('missing', reason)
        return weekday, when, None

    def _subject_teachers(self, value):
        """{subject: [teachers]} for the subjects whose name holds every asked word («Англи хэлний» ->
        «Англи хэл», «Техникийн Англи хэл»); none for a department, class or office («Механик тэнхимийн»)."""
        # A department, class or office is no subject; whole words, so «Албан хэрэг хөтлөлт» or
        # «Курсын төсөл» (subjects) stay (review).
        # A person named with an initial («Д.Мэргэн») is no subject either, though «мэргэ» starts «Мэргэжлийн
        # англи хэл» (review, round 19).
        if self.tables is None or re.search(r'(?<!\w)(?:тэнхим\w*|анги(?:йн)?|алба(?:ны|нд|д)?|\d+\s*-?\s*р\s+курс\w*)(?!\w)|'
                                            r'(?<![\w.])[А-ЯӨҮЁ]\.\s?[А-ЯӨҮЁа-яөүё]', value or '', re.I):
            return {}
        if value in self._subjects:
            return self._subjects[value]
        stems = []
        for word in re.findall(r'[а-яөүёa-z]+', _key(value)):
            stem = re.sub(r'(?:ийн|ын|ний|ны|н)$', '', word) if len(word) > 4 else word
            if len(stem) >= 3:   # an initial («Б.») or a short word matches nearly every subject (review)
                # A word of four letters or fewer is compared whole: «Болд» cut to «бол» opened «Боловсрол»
                # and «Боловсруулалт», and a stranger's name listed those subjects' teachers (11/25).
                stems.append(stem[:max(3, len(stem) - 1)] if len(stem) > 4 else stem)
        # «цагийн багш» (a part-time teacher) is no subject, though «Тусгай цаг» is one (12/25 review).
        if not stems or len(stems) > 4 or stems == ['цаг']:
            return {}
        found = {}
        for lesson in self.tables.timetable:
            words = re.findall(r'[а-яөүёa-z]+', _key(lesson.subject))
            # A word of four letters or fewer may take only an ending (up to three letters): «хими» → «химийн», but
            # «мате» is not «математик» and a stranger's name does not open a subject (11/25).
            if lesson.subject and lesson.teacher and all(
                    any(word.startswith(stem) and (len(stem) > 4 or len(word) - len(stem) <= 3) for word in words)
                    for stem in stems):
                found.setdefault(lesson.subject, set()).add(lesson.teacher)
        self._subjects[value] = {subject: sorted(teachers) for subject, teachers in found.items()}
        return self._subjects[value]

    def _subject_rooms(self, value):
        """«Англи хэлний багш нар хаана суудаг вэ?» (round 19): the teachers of the subjects holding the asked
        words, with the rooms the staff table records for them."""
        found = self._subject_teachers(value)
        teachers = list(dict.fromkeys(name for names in found.values() for name in names))
        places = []
        for name in teachers[:8]:
            room = self._room_of(self._staff_named(name))
            places.append(name + ' — ' + (room.name + ' өрөө, ' + floor_text(room.floor) if room else 'өрөө бүртгэгдээгүй'))
        seen = {}
        for subject in found:
            seen.setdefault(_key(subject), subject)
        subjects = list(seen.values())
        return ('Бүртгэсэн хуваарьт ' + ', '.join(subjects[:3]) + (' гэх мэт' if len(subjects) > 3 else '')
                + ' заадаг багш нарын ажлын өрөө: ' + '; '.join(places) + (' гэх мэт' if len(teachers) > 8 else '')
                + '. Одоо тэнд байгааг батлахгүй.')

    def _email_reply(self, person, missing, reply, reason):
        """«Н.Нямжаргал — Сэтгэл зүйч. Сургуулийн имэйл: … Ажлын өрөө: …» for a post holder, or why not."""
        if not person.email:
            return missing('reception_email_unknown')
        return reply(person.name + ' — ' + person.role + '. Сургуулийн имэйл: ' + person.email + '.' + self._workplace(person),
                     'staff', reason)

    def _office_staff(self, value):
        """Staff whose recorded unit holds the asked office («Карьер хөгжлийн төв» is in «Гадаад харилцаа, карьер
        хөгжлийн төв»), all of one unit; none for a short or ambiguous name (round 19)."""
        key = re.sub(r'\s+', ' ', _key(value))
        if self.tables is None or len(key) < 3:
            return []
        # «Захирал дээр хэн ажилладаг вэ?», «Эмч дээр …» (11/28 sweep: a news sentence about the director's trip was shown): a
        # recorded post, then who shares its holder's room (the director and the director's assistant).
        # 12/21 (board followup-4): «Нягтлан бодогчийн өрөөнд хэн ажилладаг вэ?» — who sits in the room of a recorded post.
        # A post said in the genitive («Нягтлан бодогчийн хэн ажилладаг вэ?», the follow-up's wording) is that post too.
        in_room = re.fullmatch(r'(.+?)\s+өрөө(?:нд)?', key) or re.fullmatch(r'(.+?(?:ийн|ын|ний|ны))', key)
        if in_room and not any(word.startswith(('багш', 'ажилт')) for word in in_room[1].split()):
            post = self._role_holders(in_room[1])
            if len(post) == 1:
                return post
        holders = [person for person in self.tables.staff if person.role and _key(person.role) == key]
        if holders:
            rooms = {_key(person.room) for person in holders if person.room}
            return holders + [person for person in self.tables.staff
                              if person not in holders and person.room and _key(person.room) in rooms]
        if len(key) < 5:
            return []
        # «Номын санд хэн ажилладаг вэ?»: the office without its dative («санд» -> «сан», «албанд» -> «алба»), review.
        units = [_key(person.department) for person in self.tables.staff if person.department]
        key = next((candidate for candidate in (key, key[:-1] if key.endswith(('д', 'т')) else '',
                                                key[:-2] if key.endswith('нд') else '')
                    if len(candidate) >= 5 and any(candidate in unit for unit in units)), key)
        # Whole words («лийн төв» names nothing), review.
        within = re.compile(r'(?<!\w)' + re.escape(key) + r'(?!\w)')
        people = [person for person in self.tables.staff
                  if person.department and within.search(re.sub(r'\s+', ' ', _key(person.department)))]
        if not people and not key.endswith('н') and len(key) >= 5:
            # «ресепшний» read as «ресепш» + «ний»: the unit's own «н» (11/26 (7)).
            whole = re.compile(r'(?<!\w)' + re.escape(key + 'н') + r'(?!\w)')
            people = [person for person in self.tables.staff
                      if person.department and whole.search(re.sub(r'\s+', ' ', _key(person.department)))]
        if not people:
            # 11/28 (6) sweep: «карьерын төв» names «Гадаад харилцаа, карьер хөгжлийн төв» — every said word is a word of the
            # unit (the first five letters for a long word, the whole of a short one).
            said = re.findall(r'[а-яөүё]+', key)
            def holds(unit):
                own = re.findall(r'[а-яөүё]+', _key(unit))
                return said and all(any(word == part or (len(word) >= 5 and part[:5] == word[:5]) for part in own) for word in said)
            people = [person for person in self.tables.staff if person.department and holds(person.department)]
        return people if len({_key(person.department) for person in people}) == 1 else []

    def _common_slots(self):
        """(usual lesson minutes, {time: interval}, the usual-length times many classes share, in order).
        The usual length is a double period; half and joined periods are left out."""
        lessons = self.tables.timetable
        slots = {lesson.time: lesson.interval for lesson in lessons}
        counts = Counter(lesson.time for lesson in lessons)
        usual = Counter(lesson.interval[1] - lesson.interval[0] for lesson in lessons).most_common(1)[0][0]
        common = sorted((time for time, (start, end) in slots.items() if end - start == usual and counts[time] >= 20),
                        key=lambda time: slots[time][0])
        return usual, slots, common

    @staticmethod
    def _slot_gaps(slots, common):
        """(minutes, earlier, later) between the shared lesson times that follow each other; two shift
        patterns may overlap (review, round 14)."""
        return [(slots[later][0] - slots[earlier][1], earlier, later) for earlier, later in zip(common, common[1:])
                if slots[later][0] >= slots[earlier][1]]

    def _group_named(self, value):
        if self.tables is None:
            return None
        return next((group for group in self.tables.classes if _key(group.group) == _key(value)), None)

    def _staff_named(self, value):
        if self.tables is None:
            return None
        return next((person for person in self.tables.staff if _key(person.name) == _key(value)), None)

    def _calendar_known(self):
        """Term dates and reviewed holidays: only then a day's status may be told (review, round 12)."""
        return bool(self.tables and self.tables.calendar_bound and self.tables.term_start and self.tables.term_end
                    and self.tables.holidays_reviewed)

    def _calendar_reason(self, now, day=None):
        """Why the timetable does not apply on ``day`` (default: today), or None."""
        if not self.tables.calendar_bound:
            return None
        if not isinstance(now, datetime):
            return 'reception_date_required'
        day = now.date() if day is None else day
        if (self.tables.term_start is None or self.tables.term_end is None
                or not self.tables.holidays_reviewed):
            return 'reception_calendar_unknown'
        if not self.tables.term_start <= day <= self.tables.term_end:
            return 'reception_outside_term'
        if day in self.tables.holidays:
            return 'reception_holiday'
        return None

    @staticmethod
    def _public_holiday(day):
        """« нь хуулиар нийтээр амрах баярын өдөр (Шинэ жил).» for such a day, or ''."""
        name = _PUBLIC_HOLIDAYS.get((day.month, day.day))
        return ' нь хуулиар нийтээр амрах баярын өдөр (' + name + ').' if name else ''

    def holiday_told(self, query, now):
        """«Өнөөдөр (баасан, 01/01) нь хуулиар нийтээр амрах баярын өдөр (Шинэ жил).» when the day that an hours question names
        is one, else ''. «Сургууль өнөөдөр хэдэн цаг хүртэл ажилладаг вэ?» on New Year's Day got the hours alone (1/1)."""
        named = re.search(r'(?<!\w)(?:өнөөдөр|өнөө\s+орой|одоо|маргааш|нөгөөдөр)(?!\w)', query.casefold())
        if named is None or not isinstance(now, datetime):
            return ''
        day = now.date() + timedelta(days={'маргааш': 1, 'нөгөөдөр': 2}.get(named[0], 0))
        told = self._public_holiday(day)
        label = self._day_label(day, now.date())
        if not told and day.weekday() >= 5:      # «өнөөдөр хүн байгаа юу тэнд» on a Saturday got «08:00–17:00 … ажилладаг» alone (1/2)
            told = ' — амралтын өдөр; бямба, ням гарагийн ажлын цагийн мэдээлэл алга.'
        return label[:1].upper() + label[1:] + told if told else ''

    def _relative_day(self, word, now):
        """«өнөөдөр»/«маргааш» -> (that date or None, the calendar reason or None)."""
        if not isinstance(now, datetime):
            return None, 'reception_date_required'
        if 'хоног' in _key(word):          # «7 хоног» too (12/26)
            # 12/21 (rag-crumbs): «Ирэх долоо хоногт хичээл орох уу?» is the next week's Monday.
            day = now.date() + timedelta(days=7 - now.date().weekday())
            return day, self._calendar_reason(now, day)
        day = now.date() + timedelta(days={'маргааш': 1, 'нөгөөдөр': 2}.get(_key(word), 0))
        return day, self._calendar_reason(now, day)

    def _training_office_text(self):
        """«Сургалтын алба (4-р давхар, 406 тоот)» for a calendar the tables do not hold, or the plain name."""
        found = self._service('Сургалтын алба')
        if found is None:
            return 'Сургалтын алба'
        room, service = found
        return service.name + ' (' + floor_text(room.floor) + ', ' + room.name + ' тоот)'

    def _day_from_word(self, word, now):
        """(date or None, reason) for «өнөөдөр», «маргааш», «нөгөөдөр» or a weekday name (the coming such day)."""
        if not isinstance(now, datetime):
            return None, 'reception_date_required'
        word = _key(word).replace(' гарагт', '').replace(' гараг', '').strip()
        if word == 'одоо':
            word = 'өнөөдөр'
        if word in _RELATIVE_DAYS:
            day = now.date() + timedelta(days={'маргааш': 1, 'нөгөөдөр': 2}.get(word, 0))
        elif word in _DAY_LOOKUP:
            window = self._school_window() or (0, 24 * 60)
            day = self._teacher_target(word, now.date(), now.hour * 60 + now.minute, window)
        else:
            return None, 'reception_lookup_missing'
        return day, self._calendar_reason(now, day)

    def _weekday_after_term(self, word, reason, now):
        """«Мягмар гарагт …» asked when the coming Tuesday is after the term's end (from 12/23 on): the question is about
        the timetable's Tuesday, not that date, so the term's timetable answers and this sentence says until when it
        holds. None for a date, «өнөөдөр», «маргааш»: those are days, and then the term's end is the answer; and None once
        the term is over: the stored timetable is then the last term's."""
        name = _key(word).replace(' гарагт', '').replace(' гараг', '').strip()
        if (reason != 'reception_outside_term' or name not in _DAY_LOOKUP
                or not self.tables.term_start <= now.date() <= self.tables.term_end):
            return None
        day, _ = self._day_from_word(name, now)
        return (' Энэ улирлын хуваарь; улирал ' + self.tables.term_end.isoformat() + '-нд дуусна. Ирэх ' + name + ' гараг ('
                + day.strftime('%m/%d') + ') түүнээс хойш тул тэр өдрийн хуваарь бүртгэлд алга.')

    def term_end_words(self, now):
        """«энэ улирлын хичээл 2026-12-25-нд дуусна, дараагийн улирлын хуваарь бүртгэлд алга» (past tense once it is over)."""
        over = isinstance(now, datetime) and now.date() > self.tables.term_end
        return ('энэ улирлын хичээл ' + self.tables.term_end.isoformat() + '-нд ' + ('дууссан' if over else 'дуусна')
                + ', дараагийн улирлын хуваарь бүртгэлд алга')

    def _term_note(self, word, now):
        """Until when the timetable of a weekday word holds, once that is close: the _weekday_after_term sentence in the
        term's last days, and after the term that it is the ended term's timetable; '' otherwise."""
        if not isinstance(now, datetime) or not self._calendar_known():
            return ''
        if now.date() > self.tables.term_end:
            return (' Энэ нь ' + self.tables.term_end.isoformat() + '-нд дууссан улирлын хуваарь. Дараагийн улирлын хуваарь '
                    'бүртгэлд алга.')
        _, reason = self._day_from_word(word, now)
        return self._weekday_after_term(word, reason, now) or ''

    def week_note(self, now):
        """The same for a whole week's timetable: said from the term's last week on (12/25 review: a class's or a teacher's
        week was shown without a word that the term is over)."""
        if not isinstance(now, datetime) or not self._calendar_known() or now.date() < self.tables.term_start:
            return ''
        if now.date() > self.tables.term_end:
            return self._term_note('даваа', now)
        monday = now.date() + timedelta(days=7 - now.weekday())
        return (' Энэ улирлын хуваарь; улирал ' + self.tables.term_end.isoformat() + '-нд дуусна. Дараагийн улирлын хуваарь '
                'бүртгэлд алга.' if monday > self.tables.term_end else '')

    def _weekday_lead(self, word, now):
        """«Ирэх даваа гараг (12/28) хичээлийн улирлаас гадуур: …» for a weekday whose coming date is after the term, or ''.
        Said before the timetable: «Даваа гарагт хичээл орох уу?» was «Тийм …» on the term's last day (12/25 review)."""
        if not isinstance(now, datetime) or not self._calendar_known():
            return ''
        name = _key(word).replace(' гарагт', '').replace(' гараг', '').strip()
        if name not in _DAY_LOOKUP:
            return ''
        day, reason = self._day_from_word(name, now)
        if reason != 'reception_outside_term' or day <= self.tables.term_end:
            return ''
        return ('Ирэх ' + _MN_DAYS[day.weekday()] + ' гараг (' + day.strftime('%m/%d') + ') хичээлийн улирлаас гадуур: '
                + self.term_end_words(now) + '.')

    def _outside_term_told(self, result, query, now):
        """The one reply about a day outside the term: which day, the term's dates, and the recorded room and e-mail of the
        person or office the question names (12/25 review: «Энэ өдөр хичээлийн улиралд багтахгүй.» named no day)."""
        if (not isinstance(result, dict) or result.get('answer') or result.get('reason_code') != 'reception_outside_term'
                or not isinstance(now, datetime) or not self._calendar_known()):
            return result
        said = _TT_DAY.search(str(query).casefold())
        day, _ = self._day_from_word(said.group(1) if said else 'өнөөдөр', now)
        if day is None or self.tables.term_start <= day <= self.tables.term_end:
            return result
        label = self._day_label(day, now.date())
        text = (label[:1].upper() + label[1:] + ' хичээлийн улирлаас (' + self.tables.term_start.isoformat() + ' – '
                + self.tables.term_end.isoformat() + ') гадуур тул тэр өдрийн хуваарь алга.')
        room = next((row for row in self.tables.rooms if re.search(
            r'(?<![\w-])' + re.escape(row.name) + r'(?=\s+(?:тоот|өрөө))', str(query), re.I)), None)
        contact = self.dated_contact(query)
        if room is not None:
            contact = ' ' + room.name + ' тоот: ' + floor_text(room.floor) + (
                ', ' + room.purpose if room.purpose and _key(room.purpose) != 'анги' else '') + '.'
        told = self._result(query, text + (contact or '') + ('' if contact and room is None else
                            ' Лавлах газар: ' + self._training_office_text() + '.'), 'reception_outside_term', source_table='timetable')
        told['reception']['completed'] = True
        return told

    def _school_time_reply(self, query, intent, value, now, reply, missing):
        """12/21 (board time-8 … time-12, followup-8): questions about the school day and an hour that the timetable and the
        confirmed hours answer. Only what the tables hold; a calendar they lack is said to be missing, with the office."""
        tables = self.tables
        office = self._training_office_text()
        if intent == 'term_calendar':
            if not (tables.calendar_bound and tables.term_start and tables.term_end):
                return missing('reception_calendar_unknown')
            topic = _key(value)
            over = isinstance(now, datetime) and now.date() > tables.term_end
            if 'хуваарь' in topic:
                return reply('Дараагийн улирлын хуваарь надад хараахан ирээгүй; энэ улирлын хичээл ' + tables.term_end.isoformat() + '-нд '
                             + ('дууссан' if over else 'дуусна') + '. Гарсан эсэхийг лавлах газар: ' + office + '.', 'timetable',
                             'reception_term_break')
            what = ('улирлын шалгалтын хугацаа' if 'шалгалт' in topic else 'дараагийн улирлын огноо' if 'улирал' in topic
                    else 'амралтын хугацаа')
            if 'дараа' in topic and 'амралт' in topic:
                what = 'амралтын дараа хичээл эхлэх өдөр'
            return reply('Ресепшний хуанлид ' + what + ' бүртгэгдээгүй; энэ улирлын хичээл ' + tables.term_end.isoformat()
                         + '-нд ' + ('дууссан' if over else 'дуусна') + '. Яг хугацааг тодруулах газар: ' + office + '.', 'timetable',
                         'reception_term_break')
        window = self._school_window()
        hours = tables.school_hours
        if intent == 'school_day_end':
            when = _key(value).capitalize() + ' гарагт'
            if _key(value) in _RELATIVE_DAYS:
                day, reason = self._day_from_word(value, now)
                if day is None or reason in ('reception_calendar_unknown', 'reception_date_required', 'reception_outside_term'):
                    return missing(reason or 'reception_lookup_missing')
                when = self._day_label(day, now.date())
                when = when[:1].upper() + when[1:]
                if reason == 'reception_holiday' or day.weekday() >= 5:
                    return reply(when + (' нь бүртгэсэн амралтын өдөр; хуваарьт хичээл байхгүй.' if reason else ' хуваарьт хичээл байхгүй.'),
                                 'timetable', reason or 'reception_no_lessons')
                weekday = day.weekday()
            else:
                weekday = _DAY_LOOKUP[_key(value)]
            ends = [lesson.interval[1] for lesson in tables.timetable if lesson.day == _DAYS[weekday]]
            if not ends:
                return missing('reception_timetable_incomplete' if not tables.timetable_complete else 'reception_lookup_missing')
            return reply(when + ' хуваарьт хамгийн сүүлийн хичээл ' + _clock(max(ends))
                         + '-д дуусна (ангиас хамаарч эрт тардаг).' + (' Сургуулийн ажлын цаг ' + hours + '.' if hours else '')
                         + ('' if _key(value) in _RELATIVE_DAYS else self._term_note(value, now)),
                         'timetable', 'reception_school_day_end')
        if intent == 'school_open':
            if not hours or window is None or not isinstance(now, datetime):
                return missing('reception_date_required' if not isinstance(now, datetime) else 'reception_lookup_missing')
            day, reason = self._day_from_word(value, now)
            if day is None:
                return missing(reason)
            if reason in ('reception_calendar_unknown', 'reception_date_required'):
                return reply('Сургуулийн ажлын цаг ' + hours + '. Тухайн өдрийн хуанли бүртгэлд тодорхойгүй тул нээлттэй эсэхийг '
                             'батлахгүй. Лавлах газар: ' + office + '.', 'timetable', 'reception_school_open')
            label = self._day_label(day, now.date())
            label = label[:1].upper() + label[1:]
            if reason == 'reception_outside_term' and self._public_holiday(day):
                return reply(label + self._public_holiday(day) + ' Ажлын өдрүүдэд сургуулийн ажлын цаг ' + hours + '.', 'timetable', 'reception_school_open')
            if day.weekday() >= 5:
                return reply(label + ' — бямба, ням гарагийн ажлын цагийн мэдээлэл алга. Ажлын өдрүүдэд сургуулийн ажлын цаг '
                             + hours + '.', 'timetable', 'reception_school_open')
            if reason == 'reception_holiday':
                return reply(label + ' нь бүртгэсэн амралтын өдөр. Ердийн ажлын цаг ' + hours + '.', 'timetable',
                             'reception_school_open')
            if reason == 'reception_outside_term':
                return reply(label + ' хичээлийн улирлаас (' + tables.term_start.isoformat() + ' – ' + tables.term_end.isoformat()
                             + ') гадуур. Сургуулийн ажлын цаг ' + hours + '.', 'timetable', 'reception_school_open')
            text = label + ' — хичээлийн өдөр; сургуулийн ажлын цаг ' + hours + '.'
            if _key(value) == 'одоо' or (_key(value) == 'өнөөдөр' and day == now.date()):
                minute = now.hour * 60 + now.minute
                text += (' Одоо (' + _clock(minute) + ') ' + ('ажлын цагт багтана.' if window[0] <= minute < window[1]
                                                            else 'ажлын цагаас гадуур байна.'))
            return reply(text + ' Тухайн мөчийн бодит байдлыг (түр хаалт, өөрчлөлт) энэ хуваарь батлахгүй.', 'timetable',
                         'reception_school_open')
        if intent == 'day_start':
            day, reason = self._day_from_word(value, now)
            if day is None:
                return missing(reason)
            if reason in ('reception_calendar_unknown', 'reception_date_required'):
                return missing(reason)
            label = self._day_label(day, now.date())
            label = label[:1].upper() + label[1:]
            if reason == 'reception_holiday':
                return reply(label + ' нь бүртгэсэн амралтын өдөр; хуваарьт хичээл байхгүй.', 'timetable', 'reception_holiday')
            after_term = self._weekday_after_term(value, reason, now)
            if after_term:
                label = _MN_DAYS[day.weekday()].capitalize() + ' гарагт'
            elif reason == 'reception_outside_term':
                return reply(label + ' хичээлийн улирлаас (' + tables.term_start.isoformat() + ' – ' + tables.term_end.isoformat()
                             + ') гадуур.', 'timetable', 'reception_outside_term')
            lessons = [lesson for lesson in tables.timetable if lesson.day == _DAYS[day.weekday()]]
            if not lessons:
                if not tables.timetable_complete:
                    return missing('reception_timetable_incomplete')
                return reply(label + ' хуваарьт хичээл байхгүй.', 'timetable', 'reception_no_lessons')
            first = min(lesson.interval[0] for lesson in lessons)
            groups = {lesson.group for lesson in lessons}
            return reply(label + ' хуваарьт ' + str(len(groups)) + ' анги хичээлтэй; хамгийн эрт хичээл ' + _clock(first)
                         + '-д эхэлнэ. Эхлэх цаг ангиас хамаарна: ангийн кодоо хэлбэл тухайн ангийн хуваарийг харуулна.'
                         + (after_term or ''),
                         'timetable', 'reception_day_start')
        if intent in ('time_classes', 'now_classes'):
            if intent == 'now_classes':
                # 12/21 (g3): «Одоо ямар анги хичээл дээр байна?» — the lessons at this minute, worded as the room's «одоо (…)».
                if not isinstance(now, datetime):
                    return missing('reception_date_required')
                word, clock = 'өнөөдөр', now.strftime('%H:%M')
            else:
                word, clock = value
            day, reason = self._day_from_word(word, now)
            if day is None or reason in ('reception_calendar_unknown', 'reception_date_required'):
                return missing(reason or 'reception_lookup_missing')
            label = self._day_label(day, now.date())
            label = label[:1].upper() + label[1:]
            if reason == 'reception_holiday':
                return reply(label + ' нь бүртгэсэн амралтын өдөр; хуваарьт хичээл байхгүй.', 'timetable', 'reception_holiday')
            after_term = self._weekday_after_term(word, reason, now)
            if after_term:
                label = _MN_DAYS[day.weekday()].capitalize() + ' гарагт'
            elif reason == 'reception_outside_term':
                return reply(label + ' хичээлийн улирлаас (' + tables.term_start.isoformat() + ' – ' + tables.term_end.isoformat()
                             + ') гадуур.', 'timetable', 'reception_outside_term')
            hour, minute_text = clock.split(':')
            said = 'Одоо (' + _MN_DAYS[day.weekday()] + ')' if intent == 'now_classes' else label
            minute = int(hour) * 60 + int(minute_text)
            rows = {}
            for lesson in tables.timetable:
                if lesson.day == _DAYS[day.weekday()] and lesson.interval[0] <= minute < lesson.interval[1]:
                    rows.setdefault(lesson.group, []).append(lesson.room)
            if not rows:
                if not tables.timetable_complete:
                    return missing('reception_timetable_incomplete')
                return reply(said + ' ' + _clock(minute) + '-д хуваарьт хичээлтэй анги алга.' + (after_term or ''), 'timetable',
                             'reception_time_classes')
            shown = '; '.join(group + (' (' + ', '.join(dict.fromkeys(room for room in rooms if room)) + ' тоот)'
                                       if any(rooms) else '') for group, rooms in sorted(rows.items()))
            return reply(said + ' ' + _clock(minute) + '-д хуваарьт хичээлтэй ' + str(len(rows)) + ' анги: ' + shown
                         + '. Хуваарь өөрчлөгдсөн байж болно; бодит байршлыг батлахгүй.' + (after_term or ''), 'timetable',
                         'reception_time_classes')
        # class_at
        name, day_word, clock, period = value
        group = next((group for group in tables.classes if _key(group.group) == _key(name)), None)
        if group is None:
            return missing()
        day, reason = self._day_from_word(day_word, now)
        if day is None or reason in ('reception_calendar_unknown', 'reception_date_required'):
            return missing(reason or 'reception_lookup_missing')
        if reason == 'reception_holiday':
            return reply(group.group + ' — ' + _key(day_word) + ' нь бүртгэсэн амралтын өдөр; хуваарьт хичээл байхгүй.',
                         'timetable', 'reception_holiday')
        after_term = self._weekday_after_term(day_word, reason, now)
        if reason == 'reception_outside_term' and not after_term and now.date() > tables.term_end and _key(day_word) not in _RELATIVE_DAYS:
            after_term = self._term_note(day_word, now)     # «даваа гарагийн 2 дахь цаг»: the ended term's lesson, said to be so (12/27)
        if reason == 'reception_outside_term' and not after_term and period and now.date() > tables.term_end and _key(day_word) == 'өнөөдөр':
            # «КУ-2 ангийн хуваарь» · «эхний цаг нь ямар багш» in the holidays: no lesson today, so that lesson of every day of
            # the timetable just shown (12/27).
            rows = []
            for weekday, name_of_day in enumerate(_DAYS):
                slots = {}
                for lesson in tables.timetable:
                    if _key(lesson.group) == _key(group.group) and lesson.day == name_of_day:
                        slots.setdefault(lesson.interval, []).append(lesson)
                if len(slots) >= int(period) >= 1:
                    interval = sorted(slots)[int(period) - 1]
                    rows.append('• ' + _MN_DAYS[weekday].capitalize() + ' ' + _clock(interval[0]) + ' — ' + '; '.join(dict.fromkeys(
                        lesson.subject + ' (' + ', '.join(one for one in (lesson.room + ' тоот' if lesson.room else '', lesson.teacher) if one) + ')'
                        for lesson in slots[interval])))
            if rows:
                return reply(group.group + ' ангийн өдрийн ' + str(int(period)) + '-р хичээл:\n' + '\n'.join(rows) + '\n'
                             + self._term_note('даваа', now).strip(), 'timetable', 'reception_class_at')
        if reason == 'reception_outside_term' and not after_term:
            return reply(group.group + ' — ' + _key(day_word) + ' хичээлийн улирлаас (' + tables.term_start.isoformat() + ' – '
                         + tables.term_end.isoformat() + ') гадуур.', 'timetable', 'reception_outside_term')
        lessons = sorted((lesson for lesson in tables.timetable if _key(lesson.group) == _key(group.group)
                          and lesson.day == _DAYS[day.weekday()]), key=lambda lesson: lesson.interval)
        if not lessons and not tables.timetable_complete:
            return missing('reception_timetable_incomplete')
        by_time = {}
        for lesson in lessons:
            by_time.setdefault(lesson.time, []).append(lesson)

        def slot_text(items):
            subjects = ', '.join(dict.fromkeys(item.subject for item in items if item.subject))
            rooms = ', '.join(dict.fromkeys(item.room for item in items if item.room))
            return items[0].time + (' ' + subjects if subjects else '') + (' (' + rooms + ' тоот)' if rooms else '')

        def asked_slot(items):                          # «эхний цаг нь ямар багш»: the lesson asked about, with who teaches it (12/27)
            who = ', '.join(dict.fromkeys(item.teacher for item in items if item.teacher))
            return slot_text(items) + (', багш: ' + who if who else '')
        when = (_key(day_word) + ' (' + _MN_DAYS[day.weekday()] + ' гараг)') if _key(day_word) in _RELATIVE_DAYS \
            else _MN_DAYS[day.weekday()] + ' гарагт'
        whole = '; '.join(slot_text(items) for items in by_time.values())
        tail = ' Хуваарь өөрчлөгдсөн байж болно; бодит байршлыг батлахгүй.' + (after_term or '')
        if period:
            number = int(period)
            slots = list(by_time.values())
            if not 1 <= number <= len(slots):
                return reply(group.group + ' анги ' + when + ' ' + str(number) + '-р цагт хуваарьт хичээлгүй'
                             + (' (тэр өдөр ' + str(len(slots)) + ' хичээлтэй: ' + whole + ').' if slots else '.') + tail,
                             'timetable', 'reception_class_at')
            return reply(group.group + ' анги ' + when + ' ' + str(number) + '-р цагт (тэр өдрийн ' + str(number)
                         + '-р хичээл): ' + asked_slot(slots[number - 1]) + '. Тэр өдөр: ' + whole + '.' + tail,
                         'timetable', 'reception_class_at')
        hour, minute_text = clock.split(':')
        minute = int(hour) * 60 + int(minute_text)
        current = [items for items in by_time.values() if items[0].interval[0] <= minute < items[0].interval[1]]
        if current:
            return reply(group.group + ' анги ' + when + ' ' + _clock(minute) + '-д: ' + slot_text(current[0])
                         + '. Тэр өдөр: ' + whole + '.' + tail, 'timetable', 'reception_class_at')
        return reply(group.group + ' анги ' + when + ' ' + _clock(minute) + '-д хуваарьт хичээлгүй'
                     + ('. Тэр өдөр: ' + whole + '.' if whole else '.') + tail, 'timetable', 'reception_class_at')

    def _asks_school_hours(self, query):
        """The school's general hours are asked and the user-confirmed value is set (round 24)."""
        if self.tables is None or not self.tables.school_hours or not isinstance(query, str) or len(query) > 200:
            return False
        text = normalize_wording(query.strip().rstrip('?!？.').strip()).casefold()
        return _SCHOOL_HOURS.fullmatch(' '.join(text.split())) is not None

    def _asks_weekend_hours(self, query):
        """Saturday/Sunday hours are asked and the school's confirmed weekday hours are set (11/22)."""
        if self.tables is None or not self.tables.school_hours or not isinstance(query, str) or len(query) > 200:
            return False
        text = normalize_wording(query.strip().rstrip('?!？.').strip()).casefold()
        return _WEEKEND_HOURS.fullmatch(' '.join(text.split())) is not None

    def _asks_lunch_break(self, query):
        """The lunch break is asked and the user-confirmed value is set (2026-11-20)."""
        if self.tables is None or not self.tables.lunch_break or not isinstance(query, str) or len(query) > 200:
            return False
        text = normalize_wording(query.strip().rstrip('?!？.').strip()).casefold()
        return _LUNCH_BREAK.fullmatch(' '.join(text.split())) is not None

    # -- complete answers (11/25) ------------------------------------------------------------------
    # The user's example: «Соронзонболд багш гэж хэн бэ, хаана байдаг вэ?» was answered with the room alone, though
    # the tables also hold the post, the school e-mail and the lessons. A person at the desk would say all of it,
    # so the answer to what was asked comes first and the other recorded facts follow, one per line.
    @staticmethod
    def _role_text(person):
        """«Компьютерын ухааны тэнхимийн эрхлэгч», «Математикийн багш (Ерөнхий эрдмийн тэнхим)»."""
        role = re.sub(r'\s*\(хуваариас\)', '', person.role or '').strip()
        unit = (person.department or '').strip()
        if not role:
            return unit
        if unit and _key(unit) not in _key(role):
            return role + ' (' + unit + ')'
        return role

    def _class_groups_of(self, person):
        return [group.group for group in self.tables.classes if group.teacher and _key(group.teacher) == _key(person.name)]

    def _taught(self, person):
        """{subject: class groups} this person teaches in the stored timetable."""
        taught = {}
        for lesson in self.tables.timetable:
            if lesson.subject and _key(lesson.teacher) == _key(person.name):
                taught.setdefault(lesson.subject, set()).add(lesson.group)
        return taught

    def _today(self, now):
        """Today's weekday number when the stored timetable applies today, else None (no clock, a holiday,
        outside the term)."""
        if not isinstance(now, datetime) or not self.tables.timetable or self._calendar_reason(now):
            return None
        return now.weekday()

    def _day_lessons(self, weekday, *, teacher=None, group=None, room=None, subjects=None):
        """One day's lessons of a teacher, a class or a room in time order, a joint lesson once:
        «09:35-11:05 Алгоритмын үндэс (КУ-1; 612 тоот)»."""
        slots = {}
        for lesson in self.tables.timetable:
            if (lesson.day != _DAYS[weekday] or teacher is not None and _key(lesson.teacher) != _key(teacher)
                    or group is not None and _key(lesson.group) != _key(group)
                    or room is not None and _key(lesson.room) != _key(room)
                    or subjects is not None and lesson.subject not in subjects):
                continue
            slot = slots.setdefault((lesson.interval, lesson.time, lesson.subject), dict(groups=[], rooms=[], teachers=[]))
            for field, value in (('groups', lesson.group), ('rooms', lesson.room), ('teachers', lesson.teacher)):
                if value and value not in slot[field]:
                    slot[field].append(value)
        lines = []
        for (_, time_text, subject), slot in sorted(slots.items(), key=lambda item: item[0][0]):
            details = []
            if group is None and slot['groups']:
                details.append(', '.join(slot['groups'][:4]) + (', …' if len(slot['groups']) > 4 else ''))
            if room is None and slot['rooms']:
                details.append(', '.join(slot['rooms'][:4]) + ' тоот')
            if teacher is None and slot['teachers']:
                details.append(', '.join(slot['teachers'][:3]) + (', …' if len(slot['teachers']) > 3 else ''))
            lines.append(time_text + (' ' + subject if subject else '') + (' (' + '; '.join(details) + ')' if details else ''))
        return lines

    def _person_lines(self, person, now, *, role=True, room=True, email=True, groups=True, subjects=True, today=True):
        """The recorded facts about a staff member, one «Нэр: утга» line each; only what the tables hold."""
        lines = []
        if role and self._role_text(person):
            lines.append('Албан тушаал: ' + self._role_text(person))
        place = self._room_of(person)
        if room and place is not None:
            lines.append('Ажлын өрөө: ' + place.name + ' тоот, ' + floor_text(place.floor))
        if email and person.email:
            lines.append('Сургуулийн имэйл: ' + person.email)
        own = self._class_groups_of(person)
        if groups and own:
            lines.append('Ангийн багш: ' + ', '.join(own) + ' анги')
        taught = self._taught(person)
        if subjects and taught:
            shown = sorted(taught.items())
            lines.append('Заадаг хичээл: ' + '; '.join(
                subject + ' (' + ', '.join(sorted(names)[:4]) + (', …' if len(names) > 4 else '') + ')'
                for subject, names in shown[:8]) + (' гэх мэт ' + str(len(shown)) + ' хичээл' if len(shown) > 8 else ''))
        schedule = self._teacher_schedule(person, now) if today and taught and self.complete else None
        if schedule:
            # 11/26: the lessons and free stretches of today or, on a holiday or after hours, of the next school day.
            lines.append(schedule.rstrip('.'))
        weekday = self._today(now) if today and not schedule else None
        if weekday is not None and taught:
            lessons = self._day_lessons(weekday, teacher=person.name)
            if lessons:
                lines.append('Өнөөдрийн хичээл (' + _MN_DAYS[weekday] + '): ' + '; '.join(lessons))
            elif self.tables.timetable_complete:
                lines.append('Өнөөдөр (' + _MN_DAYS[weekday] + '): хуваарьт хичээлгүй')
        return lines

    def _person_contact(self, person):
        """«<нэр> (<өрөө> тоот, <давхар>; <сургуулийн имэйл>)» — a person with where to find them."""
        place = self._room_of(person)
        details = ([place.name + ' тоот, ' + floor_text(place.floor)] if place is not None else []) + (
            [person.email] if person.email else [])
        return person.name + (' (' + '; '.join(details) + ')' if details else '')

    def _office_lines(self, room, service):
        """The staff the table records for an office, with post and school e-mail."""
        people = [person for person in self.tables.staff if _key(person.department) == _key(service.name)]
        if not people:
            return []
        return ['Ажилтнууд:'] + ['• ' + person.name + ' — ' + (re.sub(r'\s*\(хуваариас\)', '', person.role) or 'ажилтан')
                                 + (', ' + person.email if person.email else '') for person in people[:8]]

    def _room_lines(self, room, now):
        """What is recorded about a room: its unit, who works there, its lessons today."""
        lines = []
        if room.department and _key(room.department) not in _key(room.purpose or ''):
            lines.append('Харьяалал: ' + room.department)
        people = [person for person in self.tables.staff if person.room and _key(person.room) == _key(room.name)]
        if people:
            lines.append('Энэ өрөөнд ажилладаг: ' + '; '.join(person.name for person in people[:10])
                         + (' гэх мэт ' + str(len(people)) + ' хүн' if len(people) > 10 else ''))
        weekday = self._today(now)
        if weekday is not None:
            lessons = self._day_lessons(weekday, room=room.name)
            if lessons:
                lines.append('Өнөөдрийн хичээл (' + _MN_DAYS[weekday] + '): ' + '; '.join(lessons))
        return lines

    def _class_lines(self, group, now, *, teacher=True, today=True):
        """A class group's teacher (with where to find them) and its lessons today."""
        lines = []
        person = self._staff_named(group.teacher) if group.teacher else None
        if teacher and group.teacher:
            lines.append('Ангийн багш: ' + (self._person_contact(person) if person is not None else group.teacher))
        weekday = self._today(now) if today else None
        if weekday is not None:
            lessons = self._day_lessons(weekday, group=group.group)
            if lessons:
                lines.append('Өнөөдрийн хичээл (' + _MN_DAYS[weekday] + '): ' + '; '.join(lessons))
            elif self.tables.timetable_complete:
                lines.append('Өнөөдөр (' + _MN_DAYS[weekday] + '): хуваарьт хичээлгүй')
        return lines

    def _department_lines(self, value):
        """A department's head and the teachers the staff table records for it."""
        heads = self._role_holders(value + ' тэнхимийн эрхлэгч', True)
        if len(heads) != 1:
            return []
        head = heads[0]
        lines = ['Тэнхимийн эрхлэгч: ' + head.name + (' (' + head.email + ')' if head.email else '')]
        others = [person.name for person in self.tables.staff
                  if _key(person.department) == _key(head.department) and person is not head]
        if others:
            lines.append('Багш нар: ' + '; '.join(others[:12]) + (' гэх мэт ' + str(len(others)) + ' хүн' if len(others) > 12 else ''))
        return lines

    def _subject_role_lines(self, value):
        """«Математикийн багш хэн бэ?»: the staff whose recorded post is that subject's teacher, with their room —
        the timetable lists only the subjects whose own name holds the asked word."""
        stems = [re.sub(r'(?:ийн|ын|ний|ны|н)$', '', word) if len(word) > 4 else word
                 for word in re.findall(r'[а-яөүёa-z]+', _key(value))]
        stems = [stem[:max(3, len(stem) - 1)] for stem in stems if len(stem) >= 3 and not stem.startswith('багш')]
        if not stems:
            return []
        roles = {}
        for person in self.tables.staff:
            words = re.findall(r'[а-яөүёa-z]+', _key(person.role))
            if 'багш' in words and all(any(word.startswith(stem) for word in words) for stem in stems):
                roles.setdefault(person.role, []).append(person)
        lines = []
        for role, people in list(roles.items())[:3]:
            # Each name with its own room: one teacher's 509 after three names read as the room of all three (12/25 review).
            placed = any(self._room_of(person) is not None for person in people[:10])

            def seat(person):
                room = self._room_of(person)
                return '' if not placed else (' (ажлын өрөө: ' + room.name + ' тоот, ' + floor_text(room.floor) + ')' if room is not None
                                              else ' (ажлын өрөө нь бүртгэгдээгүй)')
            lines.append(role + ': ' + '; '.join(person.name + seat(person) for person in people[:10]))
        return lines

    def _completed(self, result, query, now):
        """The short answer followed by the other recorded facts about the thing it names."""
        extra = self._extra_match(query)
        intent, value = extra if extra else (None, None)
        reason, lines = result.get('reason_code'), []
        name = value[0] if isinstance(value, tuple) else value
        teacher = (self._match(query)[1] if any(self._match(query)) else None)
        person = self._staff_named(name) if isinstance(name, str) else None
        if person is None and teacher is not None:
            person = self._staff_named(teacher[1])
        if reason == 'reception_person' and person is not None:
            lines = self._person_lines(person, now, role=False)
        elif reason == 'reception_teacher_office_unrecorded' and person is not None:
            lines = self._person_lines(person, now, role=False, room=False, groups=False, subjects=False)
        elif reason == 'reception_teacher_office' and person is not None:
            lines = self._person_lines(person, now, room=False, groups=False, subjects=False)
        elif reason in ('reception_teacher_email', 'reception_teacher_phone') and person is not None:
            lines = self._person_lines(person, now, room=False, email=False, groups=False, subjects=False, today=False)
        elif reason in ('reception_teacher_subjects', 'reception_teacher_day', 'reception_teacher_day_rooms',
                        'reception_teacher_hours') and person is not None:
            lines = self._person_lines(person, now, groups=False, subjects=False, today=False)
        elif reason == 'reception_teacher_timetable' and person is not None:
            lines = self._person_lines(person, now, groups=False, subjects=False)
        elif reason == 'reception_teacher_meet' and person is not None:
            lines = self._person_lines(person, now, role=False, room=False, email=False, groups=False, subjects=False,
                                       today=not (result.get('reception') or {}).get('schedule_shown'))
        elif reason == 'reception_role_holder':
            holders = self._role_holders(name) if isinstance(name, str) else []
            if len(holders) == 1:
                lines = self._person_lines(holders[0], now, role=False, room=False, email=False, today=False)
        elif reason in ('reception_class_teacher', 'reception_class_teacher_room'):
            group = self._group_named(name) if isinstance(name, str) else None
            holder = self._staff_named(group.teacher) if group is not None and group.teacher else None
            if holder is not None:
                lines = self._person_lines(holder, now, room=reason == 'reception_class_teacher', groups=False,
                                           subjects=False, today=False)
        elif reason in ('reception_class_room', 'reception_class_day', 'reception_class_week', 'reception_class_hours',
                        'reception_class_now'):
            group = self._group_named(name) if isinstance(name, str) else None
            if group is None and isinstance(name, str):
                place = self._place(name)
                group = place[1] if place and place[0] == 'class' else None
            if group is not None:
                lines = self._class_lines(group, now, today=reason in ('reception_class_room', 'reception_class_now'))
                room = next((row for row in self.tables.rooms if _key(row.name) == _key(group.room or '')), None)
                if reason == 'reception_class_room' and room is not None and room.floor is not None:
                    # 12/24: «тэр хэдэн давхарт» of a class was told the room only.
                    result['answer'] = re.sub(r'(тоот) (өрөөнд хичээллэдэг)', r'\1 (' + floor_text(room.floor) + r') \2', result['answer'], count=1)
        elif (reason in ('reception_service_lookup', 'reception_service_exists') and isinstance(name, str)
              and intent in ('place_where', 'place_exists', 'office_floor', 'office_full')):
            # Where an office is, or whether there is one: also who works there. Its hours or contact asked on
            # their own stay short («… хаана вэ, хэдэн цагт ажилладаг вэ?» listed the staff twice).
            place = self._place(name)
            found = (place[1], place[2]) if place and place[0] == 'office' else self._service(name)
            if found is not None:
                lines = self._office_lines(*found)
        elif reason == 'reception_room_lookup':
            shown = re.match(r'(?:\[[^\]]*\]\s*)?(\S+) тоот өрөө', result['answer'])
            room = next((row for row in self.tables.rooms if shown and _key(row.name) == _key(shown[1])), None)
            if room is not None:
                lines = self._room_lines(room, now)
        elif reason == 'reception_department_rooms' and isinstance(name, str):
            lines = self._department_lines(name)
        elif reason == 'reception_subject_teachers' and isinstance(name, str):
            lines = self._subject_role_lines(name)
        if not lines:
            return result
        text, closing = result['answer'], []
        for caveat in _CAVEATS:
            if caveat in text:
                text = text.replace(caveat, '').strip()
                closing.append(caveat)
        if (any(line.startswith(('Өнөөдрийн хичээл', 'Заадаг хичээл')) or 'Хуваариар ' in line for line in lines)
                and _CAVEATS[0] not in closing):
            closing.insert(0, _CAVEATS[0])
        if (any(line.startswith('Ажлын өрөө') for line in lines) or reason == 'reception_teacher_office') \
                and _CAVEATS[1] not in closing and _CAVEATS[2] not in closing:
            closing.append(_CAVEATS[1])
        result['answer'] = '\n'.join([text] + lines + ([' '.join(closing)] if closing else []))
        result['reception']['completed'] = True
        return result

    def _dated(self, query, now):
        """(date, span) of a question about one calendar date that the term calendar can speak to, or None."""
        if (not self.enabled or self.tables is None or not claims_date(query) or len(query) > 300
                or not isinstance(now, datetime) or not self._calendar_known()):
            return None
        return asked_date(query, now.date())

    def date_reading(self, query, now):
        """For a school day of the term: (the question with the weekday in place of the date, «12/23 (лхагва)», the
        clock to answer with) so that the planner and the tables read it like any weekday question; None otherwise
        (_dated_reply says why). The clock is the start of the asked day, so «лхагва гарагт» means that very day and
        nothing is cut at today's hour; for today it is the real clock."""
        found = self._dated(query, now)
        if found is None:
            return None
        day, (start, end) = found
        if (day.weekday() >= 5 or _DATE_REST.search(query) or _DATE_ONLY.fullmatch(query)
                or self._calendar_reason(now, day)):
            return None
        today = day == now.date()
        word = 'өнөөдөр' if today else _MN_DAYS[day.weekday()] + ' гарагт'
        then = now if today else datetime(day.year, day.month, day.day, tzinfo=now.tzinfo)
        return (_past_lessons(query[:start] + word + query[end:]), day.strftime('%m/%d') + ' (' + _MN_DAYS[day.weekday()] + ')',
                then)

    def with_day(self, part, phrase):
        """A part split off a dated question keeps the day: the planner's «одоо» or nothing would answer about
        another day. A part that names its own day, or asks nothing about one, stays."""
        # «Даваа» is also a teacher's name: names are set aside before looking for a day word.
        unnamed = re.sub(r'(?<!\w)[А-ЯӨҮЁ]\.\s?[\w-]+|(?<!\w)[А-ЯӨҮЁ][\w-]+(?=\s+багш)', ' ', part)
        if (_CALENDAR_DATE.search(part) or _TT_DAY.search(unnamed.casefold()) or not _DATE_SCHOOL.search(part)):
            return part
        if re.search(r'(?<!\w)одоо(?!\w)', part):
            return re.sub(r'(?<!\w)одоо(?!\w)', phrase, part, count=1)
        named = re.match(r'.*?багш\w*\s+', part)
        return (part[:named.end()] + phrase + ' ' + part[named.end():]) if named else phrase + ' ' + part

    def asked_words(self, query, now):
        """The words that named the date («12 сарын 28-нд»), or ''."""
        found = self._dated(query, now)
        return query[found[1][0]:found[1][1]].strip() if found is not None else ''

    def dated_off(self, query, now):
        """True for a question about one date that no weekday wording can carry: a day off, a day outside the term,
        «амрах уу». The tables answer it as typed, without the planner."""
        return self._dated(query, now) is not None and self.date_reading(query, now) is None

    @staticmethod
    def redated(answer, label):
        """«12/23 (лхагва)» over the date the weekday wording reached («мягмар (12/22)», «маргааш (баасан)»)."""
        mmdd, weekday = label.split(' ', 1)[0], label.split('(', 1)[1].rstrip(')')

        def said(match):            # «Өнөөдөр (…)» at the start of a reply too (12/25 review)
            return (weekday.capitalize() if match.group()[0].isupper() else weekday) + ' (' + mmdd + ')'
        answer = re.sub(r'(?:(?:өнөөдөр|маргааш|нөгөөдөр)\s+)?' + weekday + r'\s+\(\d\d/\d\d\)', said, answer, flags=re.I)
        answer = re.sub(r'(?:өнөөдөр|маргааш|нөгөөдөр)\s+\(' + weekday + r'(?:\s+гараг)?(?:,\s*\d\d/\d\d)?\)', said, answer,
                        flags=re.I)
        return answer if mmdd in answer else label + ': ' + answer

    def _dated_person(self, query):
        """(the one staff member the question names, the words that named them), or (None, None)."""
        found = {}
        for person in self.tables.staff:
            given = person.name.split('.')[-1].strip()
            match = re.search(r'(?<!\w)(?:' + re.escape(person.name) + r'|(?:[А-ЯӨҮЁ]\.\s?)?' + re.escape(given)
                              + r'(?=(?:-?(?:тай|той|тэй))?\s+багш))', query or '', re.I)
            if match and (match.group() == person.name or '.' not in match.group()):
                found[person.name] = (person, match.group())
        if not found:
            posts = [p for p in self.tables.staff if p.role and re.search(
                r'(?<!\w)' + re.escape(p.role) + r'(?:тай|той|тэй)?(?!\w)', query or '', re.I)]
            if len(posts) == 1:
                return posts[0], None
        return next(iter(found.values())) if len(found) == 1 else (None, None)

    def dated_contact(self, query):
        """Where the person or office named in a question about a day is: « Н.X: Ажлын өрөө …», or ''."""
        person, _ = self._dated_person(query)
        if person is not None:
            return (' ' + person.name + ' — ' + (person.role or 'Багш') + '.' + self._workplace(person)
                    + (' Уулзах цагаа сургуулийн имэйлээр тохирно уу: ' + person.email + '.' if person.email else ''))
        offices = [(room, service) for room in self.tables.rooms for service in room.services
                   if _key(service.name) in _key(query or '')]
        if not offices:
            return ''
        room, service = max(offices, key=lambda pair: len(pair[1].name))
        return ' Тэр өдөр ажиллах эсэх нь бүртгэгдээгүй. Ердийн үед — ' + self._office_text(service, room)

    def _dated_reply(self, query, now):
        """A question about a calendar date, answered from the term calendar and the timetable; None otherwise."""
        found = self._dated(query, now)
        if found is None:
            return None
        day, (start, end) = found
        # The year too when the date is far from today: «2 сарын 29» is the next leap year's (12/25 review).
        when = day.strftime('%m/%d' if abs((day - now.date()).days) < 200 else '%Y/%m/%d') + ' (' + _MN_DAYS[day.weekday()] + ')'

        def told(text, reason):
            return self._result(query, when + text, reason, source_table='timetable')
        reason = self._calendar_reason(now, day)
        if reason or day.weekday() >= 5:
            contact = self.dated_contact(query)
            if reason == 'reception_outside_term' and self._public_holiday(day):
                return told(self._public_holiday(day), 'reception_holiday')
            if reason == 'reception_outside_term':
                text = (' нь бүртгэсэн хичээлийн улирлаас (' + self.tables.term_start.isoformat() + ' – '
                        + self.tables.term_end.isoformat() + ') гадуур. Тэр өдрийн хуваарь алга.')
            elif reason == 'reception_holiday':
                text = ' нь бүртгэсэн амралтын өдөр.'
            else:
                reason, text = 'reception_no_lessons', ' нь амралтын өдөр: бямба, ням гарагт хичээл бүртгэгдээгүй.'
            if contact.startswith(' Тэр өдөр ажиллах') and 'хичээл' not in query.casefold():
                # An office question: the sentences about the timetable are not what was asked.
                text = text.split(' Тэр өдрийн')[0].split(': бямба')[0].rstrip('.') + '.'
            return told(text + (contact or ' Сургалтын албанаас тодруулна уу.'), reason)
        # The weekday word, read at the start of the date itself, names that very date in every timetable reply.
        then = datetime(day.year, day.month, day.day, tzinfo=now.tzinfo)
        person, named = self._dated_person(query)
        reworded = _past_lessons(query[:start] + _MN_DAYS[day.weekday()] + ' гарагт' + query[end:])
        if person is not None and named and named != person.name:
            reworded = reworded.replace(named, person.name, 1)
        made = None if _DATE_REST.search(query) else self.answer(reworded, now=then)
        if made and made.get('answer'):
            made['answer'] = self.redated(made['answer'], when)
            made['query'] = query
            return made
        return told(' нь хичээлийн өдөр.' + (self.dated_contact(query) or
                    ' Анги эсвэл багшийн нэрийг бичвэл тэр өдрийн хуваарийг харуулна.'), 'reception_weekday_lessons')

    def answer(self, query, *, now=None):
        dated = self._dated_reply(query, now)
        if dated is not None:
            return dated
        result = self._answer_core(query, now=now)
        if self.complete and (result is None or not result.get('answer')):
            result = self._instead(query, now) or result
            result = self._outside_term_told(result, query, now)
            # 11/30: «МИ-3 ангийн багштай яаж уулзах вэ» is answered under the teacher's name; say that this is
            # the class's teacher — the post alone («Биеийн тамирын багш») looked like a wrong person to a parent.
            asked = re.search(r'(?<!\w)([А-ЯӨҮЁA-Z]{1,4}-\d)\s+ангийн\s+багш', query or '')
            group = asked and self.tables is not None and next(
                (group for group in self.tables.classes if _key(group.group) == _key(asked.group(1))), None)
            shown = result.get('answer') if isinstance(result, dict) else None
            if group and group.teacher and isinstance(shown, str) and shown.startswith(group.teacher):
                result['answer'] = group.group + ' ангийн багш ' + shown
        if (self.complete and result is not None and result.get('answer') and self.tables is not None
                and not (result.get('reception') or {}).get('completed')):
            try:
                result = self._completed(result, query, now)
            except (AttributeError, IndexError, KeyError, TypeError, ValueError):
                pass               # the short answer stands when the extra lines cannot be built
        if isinstance(result, dict) and isinstance(result.get('answer'), str):
            # «(хуваариас)» is a mark of the import, not a visitor's word; two sentences joined by two spaces read as one.
            result['answer'] = re.sub(r'(?<=\S) {2,}(?=\S)', ' ', result['answer'].replace(' (хуваариас)', ''))
        if not self.caveats and isinstance(result, dict):
            for field in ('answer', 'message'):
                shown = result.get(field)
                if isinstance(shown, str) and _UNSAID.search(shown):
                    # Only a text that held such a sentence is touched; the line it stood on alone goes with it.
                    lines = [' '.join(_UNSAID.sub('', line).split()) if _UNSAID.search(line) else line
                             for line in shown.split('\n')]
                    result[field] = '\n'.join(line for line, was in zip(lines, shown.split('\n'))
                                              if line or not _UNSAID.search(was)).strip()
        return result

    # ---- a teacher at a day and an hour (2026-11-26) -------------------------------------------------------------
    # The user: «хичээлийн хуваарь хараад тэр асуусан цагт хичээлтэй үгүйг хэл». The planner writes the question as
    # «<нэр> багш <бусад үг>»; the slots come from teacher_time_parts (shared with the planner).
    _TT_NAME = re.compile(r'\s*(?P<name>[А-ЯӨҮЁ]\.\s?[А-ЯӨҮЁа-яөүё-]+)\s+багш[а-яөүё]*(?=\s)(?P<rest>.*)', re.S)

    def _teacher_time_slots(self, query):
        """(person, day word or None, minute or None, asks free time) for a timetable question about one teaching
        staff member at a day or an hour; None for anything else."""
        if self.tables is None or not isinstance(query, str) or len(query) > 300:
            return None
        named = self._TT_NAME.match(query)
        if not named:
            return None
        person = self._staff_named(named['name'].replace(' ', ''))
        if person is None or not any(_key(lesson.teacher) == _key(person.name) for lesson in self.tables.timetable):
            return None
        parts = teacher_time_parts(named['rest'])
        if parts is None and teacher_asked_now(named['rest']):
            parts = (None, 'now', False)        # «одоо хаана байна»: the timetable at this minute
        return None if parts is None else (person,) + parts

    def _unscheduled_staff(self, query):
        """The staff member without lessons a day-or-hour question names («Т.Оюунжаргал багш маргааш 11 цагт завтай
        юу» — the director), else None."""
        if self.tables is None or not isinstance(query, str) or len(query) > 300:
            return None
        named = self._TT_NAME.match(query)
        person = self._staff_named(named['name'].replace(' ', '')) if named else None
        if person is None or any(_key(lesson.teacher) == _key(person.name) for lesson in self.tables.timetable):
            return None
        return person if teacher_time_parts(named['rest']) is not None or teacher_asked_now(named['rest']) else None

    _NAME_ASKED = re.compile(r'(?<!\w)(?:багш\w*|гэж\s+хэн|гэдэг\s+хүн|хаана|уулз\w*|имэйл\w*|өрөө\w*|хичээлтэй|завтай)', re.I)

    def _shared_given_name(self, query):
        """The staff who share a given name the question says without an initial («Уянга багш гэж хэн бэ» — two
        people), else []."""
        if self.tables is None or not isinstance(query, str) or len(query) > 300 or not self._NAME_ASKED.search(query):
            return []
        given = {}
        for person in self.tables.staff:
            given.setdefault(person.name.split('.')[-1].casefold(), []).append(person)
        shared = {name: people for name, people in given.items() if len(people) > 1 and len(name) >= 3}
        for match in re.finditer(r'(?<![\w.])[А-ЯӨҮЁа-яөүё-]{3,}', query):
            if re.search(r'[А-ЯӨҮЁ]\.\s*$', query[:match.start()]):
                continue                               # «Б. Уянга»: one person is named
            word = match.group(0).casefold()
            for name, people in shared.items():
                if word.startswith(name) and len(word) - len(name) <= 4:
                    return people
        return []

    # ---- a post instead of a name (2026-11-26 (7)) ----------------------------------------------------------------
    # The user: «захирал гэх мэт нэргүй үед ажиллахгүй гэдэг маш том сул тал». A question that begins with a recorded
    # post and asks about a day, an hour, now or being in is the same question about the person who holds the post.
    def _office_heads(self, value):
        """The recorded head(s) of the office a «<алба>-ны дарга / эрхлэгч / хариуцагч» names: its staff whose post is a
        head's or a manager's. An office without such a post names nobody (an ordinary staff member is not shown as
        its head — code review)."""
        office = _OFFICE_PERSON.fullmatch(' '.join(_key(value or '').split()))
        if self.tables is None or office is None or not office[2] or 'тэнхим' in office[1]:
            return []            # who heads a department stays with its website page and its source (W04-A11)
        return [person for person in self._office_staff(office[1])
                if re.search(r'эрхлэгч|дарга|захирал|менежер', person.role or '', re.I)][:8]

    def _post_people(self, words):
        """(staff whose recorded post is the asked one, said with «-тай») — every asked word in the post or its unit,
        the asked head noun the post's own («захирал» is not «захирлын туслах»); «КУ-2 ангийн багш» is that class's
        teacher. Nobody, or more than eight people («багш»): ([], False)."""
        klass = re.fullmatch(r'([А-ЯӨҮЁа-яөүё]{2,3}-\d)\s+анги(?:йн)?\s+багш(тай)?', ' '.join(words), re.I)
        if klass:
            group = self._group_named(klass[1])
            person = self._staff_named(group.teacher) if group is not None and group.teacher else None
            return ([person] if person is not None else []), klass[2] is not None
        office = _OFFICE_PERSON.fullmatch(' '.join(words).casefold())
        if office:
            # «Сургалтын албаны дарга», «оюутны албаны хүн»: the staff the table records for that office.
            people = (self._office_heads(' '.join(words)) if office[2] else self._office_staff(office[1]))
            if 1 <= len(people) <= 8:
                return people, office[3] is not None
        words = [word.strip(',.;:«»"()') for word in words]     # «Дотоод хяналт, чанарын менежер»: the post's own comma
        if any(re.search(r'[^а-яөүё-]', _key(word)) for word in words):
            return [], False               # «IT багш»: a word that is not Cyrillic is not dropped and the rest read
        asked = [_key(word) for word in words]
        asked = [word for word in asked if word and not word.startswith(('сургуул', 'коллеж'))]
        if not asked or len(asked) > 7 or (len(asked) == 1 and asked[0].startswith('багш')):
            return [], False               # «багш» alone names no post
        together = _COMITATIVE.search(asked[-1]) is not None and len(asked[-1]) > 5
        for head in ([_COMITATIVE.sub('', asked[-1])] if together else []) + [asked[-1]]:
            said = asked[:-1] + list(_POST_SHORT.get(head, (head,)))
            # The post's own words first; the unit's words only when no post holds them all («Цахилгаан электроникийн
            # инженерийн тэнхимийн багш» is the three with that post, not everybody of the department).
            for with_unit in (False, True):
                found = []
                for person in self.tables.staff:
                    post = re.findall(r'[а-яөүё]+', _key(re.sub(r'\(.*?\)', '', person.role)))
                    if not post or not _same_noun(said[-1], post[-1]):
                        continue
                    own = post + (re.findall(r'[а-яөүё]+', _key(person.department)) if with_unit else [])
                    if all(any(_same_stem(word, other) for other in own) for word in said[:-1]):
                        found.append(person)
                if 1 <= len(found) <= 8:
                    return found, together and head != asked[-1]
                if found:
                    break                  # more than eight: too common a post to list
        return [], False

    def post_question(self, query):
        """(people, said with «-тай», the rest of the question, the post as said) when ``query`` begins with a recorded
        post and goes on to ask about a day, an hour, now, being in or how to reach the person; else None. One person:
        the planner asks the same about that person by name. Several («математикийн багш», «тэнхимийн эрхлэгч»): they
        are listed."""
        if self.tables is None or not self.complete or not isinstance(query, str) or not 0 < len(query) <= 200:
            return None
        # One question is read here by the planner, recognizes() and the answer: the last reading is kept (review).
        # Read once into a local: another thread may store its own question between the check and the return
        # (12/09 code review #10 — two questions at once could get each other's office or hour).
        last = self._post_read
        if last[0] == (query, id(self.tables)):
            return last[1]
        found = self._read_post(query)
        self._post_read = ((query, id(self.tables)), found)
        return found

    def _read_post(self, query, single_reach=False):
        """``single_reach``: also how to reach or where to find a post one person holds — only when the tables gave no
        other answer (_instead); the planner keeps reading such a post's own wordings (role contact, service lookup)."""
        text = normalize_wording(query.strip().rstrip('?!？.').strip())
        lead = _POST_LEAD.match(text.casefold())
        words = (text[lead.end():] if lead else text).split()
        if not words or re.match(r'[А-ЯӨҮЁ]\.\s?[А-ЯӨҮЁа-яөүё]', words[0]):
            return None                                     # a person named with the initial is not a post
        for count in range(min(len(words) - 1, 7), 0, -1):
            rest = ' '.join(words[count:])
            asks = post_rest_asks(rest)
            if not asks and not post_reach_asks(rest):
                continue
            head = words[:count]
            if len(head) > 1 and _key(head[-1]).startswith('багш') and not _key(head[-2]).startswith('анги'):
                # «захирал багш», «эрхлэгч багштай»: the post before «багш» when it names somebody.
                people, _ = self._post_people(head[:-1])
                if people and (asks or single_reach or len(people) > 1):
                    return people, _COMITATIVE.search(_key(head[-1])) is not None, rest, ' '.join(head)
            people, together = self._post_people(head)
            if people and (asks or single_reach or len(people) > 1):
                return people, together, rest, ' '.join(head)
        return None

    def _people_list(self, query, people, intro, closing, reason, email=False):
        lines = []
        for one in people:
            place = self._room_of(one)
            lines.append('• ' + one.name + (' — ' + one.role if one.role else '')
                         + (', ажлын өрөө: ' + place.name + ' тоот, ' + floor_text(place.floor) if place is not None else '')
                         + (', имэйл: ' + one.email if email and one.email else ''))
        text = ('[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else '') + intro + '\n' + '\n'.join(lines) + '\n' + closing
        return self._result(query, text, reason, source_table='staff')

    def _asked_day(self, day_word, now, window, minute=None):
        """The date a day word means: today without one, the coming weekday — today while the working day lasts and
        the asked hour is still ahead, else next week's (code review: «даваа гарагт 9 цагт» asked on a Monday
        afternoon is next Monday). One rule with a teacher's day (_teacher_target, 12/09 code review #14)."""
        return self._teacher_target(day_word, now.date(), now.hour * 60 + now.minute, window, minute)

    @staticmethod
    def _day_label(day, today):
        """«маргааш (баасан, 11/27)», «даваа (11/30)»."""
        said = {0: 'өнөөдөр', 1: 'маргааш', 2: 'нөгөөдөр'}.get((day - today).days)
        return (said + ' (' + _MN_DAYS[day.weekday()] + ', ' if said else _MN_DAYS[day.weekday()] + ' (') \
            + day.strftime('%m/%d') + ')'

    def _hours_at(self, parts, now, hours, whose='сургуулийн'):
        """«Маргааш (баасан, 11/27) 10:00 нь сургуулийн ажлын цагт (08:00–17:00) багтана.» — what the confirmed working
        hours say about the asked day and hour; '' when they cannot tell (no clock, no hours, an unknown calendar).
        Never says that somebody is in."""
        window = _range_minutes(hours) if hours else None
        if window is None or not isinstance(now, datetime):
            return ''
        day_word, minute, _ = parts
        today, this_minute = now.date(), now.hour * 60 + now.minute
        asked_now = minute == 'now'
        if asked_now:
            minute = this_minute
        target = self._asked_day(day_word, now, window, None if asked_now else minute)
        reason = self._calendar_reason(now, target)
        # After the term the weekend and the clock still hold (12/25 review: at 23:59 on 12/31 an office's hours stood
        # without «гадуур»); the holidays of the break are not recorded, and that is said.
        after = reason == 'reception_outside_term'
        if reason not in (None, 'reception_holiday') and not after:
            return ''
        label = self._day_label(target, today)
        label = label[:1].upper() + label[1:]
        if after and self._public_holiday(target):
            return label + self._public_holiday(target) + ' Ажлын өдрүүдэд ' + whose + ' ажлын цаг ' + hours + '.'
        if reason == 'reception_holiday':
            following = self._next_school_day(target, now)
            return label + ' нь бүртгэсэн амралтын өдөр.' + (
                ' Дараагийн ажлын өдөр — ' + self._day_label(following, today) + ', ' + whose + ' ажлын цаг ' + hours + '.'
                if following is not None else '')
        if target.weekday() >= 5:
            # Saturday and Sunday hours are not confirmed by the school: neither open nor closed is said.
            following = self._next_school_day(target, now)
            return (label + ' — бямба, ням гарагийн ажлын цагийн мэдээлэл алга. Ажлын өдрүүдэд ' + hours + (
                ' (дараагийнх нь ' + self._day_label(following, today) + ').' if following is not None else '.'))
        if minute is None:
            if day_word is None and this_minute >= window[1]:
                following = self._next_school_day(today, now)
                return 'Өнөөдрийн ажлын цаг (' + hours + ') дууссан.' + (
                    ' Дараагийн ажлын өдөр — ' + self._day_label(following, today) + '.' if following is not None else '')
            return label + ': ' + whose + ' ажлын цаг ' + hours + '.' + (_BREAK_HOURS if after else '')
        at = 'Одоо (' + _clock(minute) + ')' if asked_now and target == today else label + ' ' + _clock(minute)
        lunch = _range_minutes(self.tables.lunch_break) if self.tables.lunch_break else None
        if not window[0] <= minute < window[1]:
            text = at + ' нь ' + whose + ' ажлын цагаас (' + hours + ') гадуур.'
        elif lunch is not None and lunch[0] <= minute < lunch[1]:
            text = at + ' нь сургуулийн цайны цагт (' + self.tables.lunch_break + ') таарна.'
        else:
            text = at + ' нь ' + whose + ' ажлын цагт (' + hours + ') багтана.'
        if target == today and minute < this_minute and not asked_now:
            text = text[:-1] + ' — энэ цаг өнгөрсөн.'
        return text + (_BREAK_HOURS if after and window[0] <= minute < window[1] else '')

    def _staff_time_reply(self, query, person, parts, now):
        """A staff member without lessons asked about at a day or an hour («захирал маргааш 10 цагт завтай юу»): the
        post, what the school's working hours say about that time, the office and the school e-mail."""
        when = self._hours_at(parts, now, self.tables.school_hours)
        if not when and not self._room_of(person) and not person.email:
            return None
        teaches = 'багш' in _key(person.role) or not person.role
        text = (('[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else '') + person.name
                + (' — ' + person.role if person.role else '') + '.'
                + (' Хичээлийн хуваарьт хичээл бүртгэгдээгүй.' if teaches else '')
                + (' ' + when if when else '') + self._workplace(person)
                + (' Уулзах цагаа сургуулийн имэйлээр тохирно уу: ' + person.email + '.' if person.email else ''))
        return self._result(query, text, 'reception_staff_at', source_table='staff')

    def _office_at(self, query):
        """(room, service, (day word, minute / 'now' / None, False)) for a recorded office asked about at a day, an hour
        or now («Сургалтын алба маргааш 10 цагт ажиллах уу», «Номын сан одоо нээлттэй юу»); else None."""
        if self.tables is None or not self.complete or not isinstance(query, str) or not 0 < len(query) <= 200:
            return None
        last = self._office_read          # one read: see post_question (12/09 code review #10)
        if last[0] == (query, id(self.tables)):
            return last[1]
        found = self._read_office_at(query)
        self._office_read = ((query, id(self.tables)), found)
        return found

    def _read_office_at(self, query):
        text = ' '.join(normalize_wording(query.strip().rstrip('?!？.').strip()).split())
        if _OFFICE_AT.search(text.casefold()) is None:
            return None                          # no day, hour or «одоо» with an opening word: nothing to read
        extra = self._extra_match(query)
        if self._asks_weekend_hours(query) or self._asks_school_hours(query) or (extra and extra[0] in _OFFICE_NOTES):
            return None                          # the weekend, lunch and payment-hours wordings keep their notes
        lead = _POST_LEAD.match(text.casefold())
        words = (text[lead.end():] if lead else text).split()
        for count in range(min(len(words) - 1, 6), 0, -1):
            asked = _OFFICE_AT.fullmatch(' '.join(words[count:]).casefold())
            if asked is None:
                continue
            # «Сургууль маргааш ажиллах уу», «Сургууль одоо нээлттэй юу»: the school's own confirmed hours.
            school = (re.fullmatch(r'сургууль|коллеж|шмтк', ' '.join(words[:count]).casefold()) is not None
                      and bool(self.tables.school_hours))
            place = None if school else self._place(' '.join(words[:count]))
            if not school and (place is None or place[0] != 'office'):
                continue
            when = asked['when']
            day, hour = _TT_DAY.search(when), _TT_HOUR.search(when)
            minute = 'now' if re.search(r'(?<!\w)одоо(?!\w)', when) else None
            if hour:
                minute = clock_minute(when, hour)       # «орой 8 цагт» is 20:00, as for a teacher (#5)
                if minute is None:
                    return None
            return (None, None) if school else place[1:3], ((day[1] if day else None), minute, False)
        return None

    def _office_time_reply(self, query, room, service, parts, now):
        """«Сургалтын алба: 4-р давхар, 406 тоот. Маргааш (баасан, 11/27) 10:00 нь албаны ажлын цагт (08:00–17:00)
        багтана.» — from the office's confirmed hours; an office without recorded hours says so and gives what the
        school's own hours say. Whether somebody is there is never said."""
        prefix = '[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else ''
        # The same hours decide the asked date here and in _hours_at: the office's own when recorded (code review).
        hours = service.office_hours if service is not None and _recorded(service.office_hours) else self.tables.school_hours
        window = _range_minutes(hours) if hours else None
        if isinstance(now, datetime) and window is not None and self._asked_day(
                parts[0], now, window, parts[1] if isinstance(parts[1], int) else None).weekday() >= 5:
            # Saturday and Sunday hours are not confirmed: the same note as «… бямба гарагт ажилладаг уу?».
            if service is None:
                return self._result(query, prefix + 'Сургуулийн ажлын цаг: ' + self.tables.school_hours
                                    + '. Бямба, ням гарагийн ажлын цагийн мэдээлэл алга.',
                                    'reception_school_hours_weekend', source_table='corrections')
            return self._office_note(query, 'office_weekend', service, room, prefix)
        if service is None:
            when = self._hours_at(parts, now, self.tables.school_hours)
            return self._result(query, prefix + 'Сургуулийн ажлын цаг: ' + self.tables.school_hours + '.'
                                + (' ' + when if when else ''), 'reception_school_hours', source_table='corrections')
        text = prefix + service.name + ': ' + floor_text(room.floor) + ', ' + room.name + ' тоот.'
        if _recorded(service.office_hours):
            when = self._hours_at(parts, now, service.office_hours, 'албаны') or ('Ажлын цаг ' + service.office_hours + '.')
        else:
            when = ('Энэ газрын ажлын цаг бүртгэгдээгүй. ' + self._hours_at(parts, now, self.tables.school_hours)).strip()
        if 'цайны цагт' in when:
            when += ' Цайны цагаар ажилладаг эсэх мэдээлэл алга.'
        return self._result(query, text + ' ' + when, 'reception_office_at', source_table='rooms')

    # ---- 11/28 sweep of every single question -------------------------------------------------------------------
    # «ЦЭИТ-ийн багш хэн бэ?», «Дотоод хяналт, чанарын менежер хэн бэ?», «Химийн инженерийн тэнхимийн туслах багш хаана
    # суудаг вэ?» — a post said exactly as the staff table records it found nobody (two holders, a comma, «багш» or
    # «ажилтан» in the post), and «Нийгмийн ухааны нэгдлийн багш» got another department's website list.
    _EXACT_POST_ASK = re.compile(
        r'\s*(?:(?:манай|танай|сургуулийн|коллежийн)\s+)?(?P<post>[^?!.]{3,90}?)\s+(?:(?:гэж|гэдэг(?:\s+хүн)?)\s+)?(?:нь\s+)?'
        r'(?P<ask>хэн(?:\s+хэн)?\s+(?:бэ|вэ)|хаана\s+(?:суудаг|байдаг|байна|байрладаг|ажилладаг)(?:\s+(?:вэ|бэ))?|хаана\s+(?:вэ|бэ)|'
        r'юу\s+(?:хийдэг|хариуцдаг)\s+(?:вэ|бэ))'
        r'\s*[?？.!]*\s*', re.I)

    def _exact_post_people(self, query):
        """(holders, the post as said) when the question asks who holds, or where sits, a post said word for word as recorded
        (one to eight people); None otherwise. Who heads a department stays with its website page (W04-A11)."""
        if self.tables is None or not isinstance(query, str) or len(query) > 200:
            return None
        asked = self._EXACT_POST_ASK.fullmatch(query)
        if not asked:
            return None
        words = re.findall(r'[а-яөүё]+', _key(asked['post']))
        if not words or (any(word.startswith('эрхлэгч') for word in words) and any(word.startswith('тэнхим') for word in words)):
            return None
        people = [person for person in self.tables.staff if person.role and '(' not in person.role
                  and re.findall(r'[а-яөүё]+', _key(person.role)) == words]
        if not 1 <= len(people) <= 8:
            return None
        if asked['ask'].casefold().startswith('хаана') and not any(self._room_of(person) is not None for person in people):
            return (people, asked['post'].strip(), False)   # «Ресепшн хаана байдаг вэ?»: no place to say — a note
        return (people, asked['post'].strip(), True)

    # 11/28 (2), the user's test: «… бусад багш нар нь хэн бэ» after a teacher, and «<тэнхим> тэнхимийн багш нар хэн бэ?»
    # showed the website's four introduced teachers («бүрэн жагсаалт биш»), though the staff table records every
    # member's department. The table answers: the department's people with post, room and school e-mail.
    _DEPARTMENT_STAFF = re.compile(
        r'\s*(?:(?P<name>[А-ЯӨҮЁ]\.\s*[А-ЯӨҮЁа-яөүё-]{2,})\s+багш(?:ийн|тай)\s+(?P<unit>(?:тэнхимийн|хамт\s+ажилладаг)\s+)?'
        r'|(?P<dept>[А-ЯӨҮЁа-яөүё][А-ЯӨҮЁа-яөүё, ]*?)\s+тэнхим(?:ийн)?\s+)(?P<others>бусад\s+)?'
        r'(?:багш(?:\s*нар(?:ын)?)?|ажилтн(?:ууд|ы)|ажилчид|хүмүүс)\s+(?:нь\s+)?'
        r'(?:хэн(?:\s+хэн)?(?:\s+(?:байдаг|байна|ажилладаг))?\s+(?:вэ|бэ)|нэрс(?:ийг)?(?:\s+[а-яөүё]+){0,3}'
        r'|жагсаалт(?:ыг)?(?:\s+[а-яөүё]+){0,3}|хэд(?:эн(?:\s+(?:хүн|багш))?)?(?:\s+(?:байдаг|байна|ажилладаг))?\s+(?:вэ|бэ))'
        r'\s*[?？.!]*\s*'
        r'|\s*(?P<counted>[А-ЯӨҮЁа-яөүё][А-ЯӨҮЁа-яөүё, ]*?)\s+тэнхим(?:д)?\s+хэдэн\s+(?:багш|ажилтан|хүн)(?:тай)?'
        r'(?:\s+(?:байдаг|байна|ажилладаг))?\s+(?:вэ|бэ)\s*[?？.!]*\s*', re.I)
    # 12/08 (12/03 weak answers): «Ерөнхий эрдмийн тэнхимд хэн хэн ажилладаг вэ?» and, after a teacher, «Тэнхимд нь өөр
    # хэн хэн байдаг вэ?» (read as «Б.Сэлмаа багшийн тэнхимд өөр хэн хэн байдаг вэ?») found nobody: the department
    # itself, not its teachers, is what is named.
    _DEPARTMENT_WHO = re.compile(
        r'\s*(?:(?P<name>[А-ЯӨҮЁ]\.\s*[А-ЯӨҮЁа-яөүё-]{2,})\s+багшийн\s+|(?P<dept>[А-ЯӨҮЁа-яөүё][А-ЯӨҮЁа-яөүё, ]*?)\s+)'
        r'тэнхим(?:д|ийнхэн)?\s+(?:нь\s+)?(?P<others>(?:өөр|бусад)\s+)?хэн(?:\s+хэн)?\s+(?:байдаг|байна|ажилладаг)'
        r'\s+(?:вэ|бэ)\s*[?？.!]*\s*', re.I)

    # 12/08, the user: «лабораторийн мэдээлэл — би бүх өрөөг өгсөн, тэндээс нэрээр нь шалга». The rooms table names
    # each lab and most labs' department: «Ямар ямар лаборатори байдаг вэ?», «Химийн инженерийн тэнхим ямар
    # лабораторитой вэ?», «Механикийн лаборатори хаана байдаг вэ?» (no room's purpose says «механик») are answered
    # from it. A lab named by its own purpose («Химийн лаборатори хаана вэ?») keeps the purpose lookup.
    _LAB_LIST = re.compile(
        r'\s*(?:(?:сургууль(?:д)?\s+|танайд?\s+|танай\s+сургууль(?:д)?\s+)?(?:ямар\s+ямар|ямар|хэдэн)\s+лаборатори(?:уд)?'
        r'(?:\s+(?:байдаг|байна|бий|байгаа))?\s+(?:вэ|бэ|юу)'
        r'|(?:мэргэжил|тэнхим)\s+бүрийн\s+лаборатори(?:уд)?(?:\s+[а-яөүё]+){0,3}'
        r'|лабораториуд(?:ын)?\s+(?:жагсаалт|нэрс)(?:\s+[а-яөүё]+){0,3})\s*[?？.!]*\s*', re.I)
    _LAB_OF = re.compile(
        r'\s*(?P<dept>[А-ЯӨҮЁа-яөүё][А-ЯӨҮЁа-яөүё, ]*?)\s+(?:тэнхим(?:ийн|д)?\s+|мэргэжл(?:ийн|д)\s+)?'
        r'(?:(?:ямар\s+(?:ямар\s+)?)?лаборатори(?:той|тай)\s+(?:вэ|бэ|юу|уу)'
        r'|лаборатори(?:уд)?\s+(?:нь\s+)?(?:ямар(?:\s+ямар)?|хаана(?:\s+(?:байдаг|байна|байрладаг))?)\s+(?:вэ|бэ)'
        r'|(?:ямар\s+(?:ямар\s+)?)?лаборатори(?:уд)?\s+(?:байдаг|бий|байгаа)\s+(?:вэ|бэ|уу|юу))\s*[?？.!]*\s*', re.I)

    # 12/23 (40 fresh questions): «КУ-1 ангийн англи хэл хэзээ орох вэ?» asked back «аль ангийн» though the timetable holds it.
    _CLASS_SUBJECT = re.compile(
        r'\s*(?P<group>[А-ЯӨҮЁа-яөүё]{2,3}-\d)(?:\s+анги(?:йн|д)?)?\s+(?P<subject>[^\W\d_][\w,№ -]{2,60}?)(?:\s+хичээл)?\s+'
        r'(?:хэзээ|хэдэн\s+цагт|(?:аль|ямар)\s+(?:өдөр|өдрүүдэд|гарагт))(?:\s+(?:ордог|орох|орно|байдаг|байх|болдог|эхэлдэг))?'
        r'(?:\s+(?:вэ|бэ))?\s*[?？.!]*\s*', re.I)

    # 12/24: who teaches it, where, whether they have it, when with no verb. Only for a lesson of that class by its recorded
    # name (its number may be left out), so no other question is taken.
    _CLASS_LESSON = re.compile(
        r'\s*(?:(?P<day>өнөөдөр|маргааш|нөгөөдөр)\s+)?(?P<group>[А-ЯӨҮЁа-яөүё]{2,3}-\d)(?:\s+анги(?:йн|йнхан|д|йнханд)?)?(?:\s+(?P<day2>өнөөдөр|маргааш|нөгөөдөр))?\s+'
        r'(?P<subject>[^\W\d_][\w,№ -]{1,60}?)(?:\s+хичээл(?:ийг|ийн|д)?)?\s+'
        r'(?:(?:хэн|(?:ямар|аль)\s+багш)\s+(?:заа|ор)\w+|багш(?:\s+нь)?(?:\s+хэн)?|(?:хаана|хэдэн\s+(?:тоот|давхар)\w*|(?:ямар|аль)\s+(?:өрөө|тоот|анги)\w*)(?:\s+(?:ор|байд|бол|хичээллэ)\w+)?'
        r'|хэдэн\s+(?:удаа|цаг)(?:\s+ор\w+)?|хэзээ|ордог|орох|байдаг|байгаа|бий|үздэг)(?:\s+(?:вэ|бэ|уу|юу|үү))?\s*[?？.!]*\s*', re.I)

    def _class_subject(self, query):
        """(class, {subject, …}) when a recorded class's lessons of one subject are asked, or None."""
        if self.tables is None or not isinstance(query, str) or len(query) > 160:
            return None
        text = normalize_wording(query)
        asked = self._CLASS_SUBJECT.fullmatch(text)
        loose = asked is None
        asked = asked or self._CLASS_LESSON.fullmatch(text)
        group = asked and self._group_named(asked['group'].upper())
        # A teacher, a day or an exam is asked by other readers.
        if not group or re.search(r'(?<!\w)(?:багш|өнөөдөр|маргааш|нөгөөдөр|гараг|шалгалт|даваа|мягмар|лхагва|пүрэв|баасан)', asked['subject'], re.I):
            return None
        # 12/24: the class's own lesson by its recorded name first. «Физик 1», «Монгол хэл, Уран зохиол» and a lesson with
        # no teacher written («Үндэсний бичиг») were not read: almost half of all lessons.
        def plain(name):
            return re.sub(r'\s+(?=\d)', '', ' '.join(re.sub(r'№\s*\d+', '', name).replace('-', ' ').casefold().split()))
        own = {lesson.subject for lesson in self.tables.timetable if _key(lesson.group) == _key(group.group) and lesson.subject}
        said = plain(asked['subject'])
        said = {said, re.sub(r' ?(?:гийн|ийг|ийн|ний|ыг|ын|ны|г)$', '', said)} if loose else {said}      # «англи хэлний багш», «физик 1-ийг»
        subjects = {subject for subject in own if plain(subject) in said}
        if not subjects:
            subjects = {subject for subject in own if re.sub(r'\s*\d+$', '', plain(subject)) in said}
        if not subjects and not loose:
            named = self._subject_teachers(asked['subject'])
            subjects = {subject for subject in own if subject in named}
        return (group, subjects) if subjects else None

    def _class_subject_reply(self, query, group, subjects, now):
        prefix = '[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else ''
        days = [(_MN_DAYS[weekday], self._day_lessons(weekday, group=group.group, subjects=subjects)) for weekday in range(len(_DAYS))]
        note = self.week_note(now)
        asked = self._CLASS_LESSON.fullmatch(normalize_wording(query))
        word = asked and (asked['day'] or asked['day2'])
        if word and isinstance(now, datetime):
            # 12/25 review: «маргааш КУ-2 анги англи хэл байдаг уу» listed the whole week and never spoke of tomorrow.
            day, reason = self._day_from_word(word, now)
            label = self._day_label(day, now.date())
            label = label[:1].upper() + label[1:]
            name = ', '.join(sorted(subjects))
            if reason == 'reception_outside_term':
                lead = label + ' хичээлийн улирлаас гадуур: ' + self.term_end_words(now) + '.'
            elif reason == 'reception_holiday':
                lead = label + ' нь бүртгэсэн амралтын өдөр.'
            else:
                lessons = days[day.weekday()][1]
                lead = label + ': ' + group.group + ' ангид ' + name + ' ' + (
                    'хуваарьт бий — ' + '; '.join(lessons) + '.' if lessons else 'хуваарьт алга.')
            prefix, note = prefix + lead + '\n', '' if reason == 'reception_outside_term' else note
        return self._result(query, prefix + group.group + ' анги — ' + ', '.join(sorted(subjects)) + ' долоо хоногт:\n'
                            + '\n'.join('• ' + day[:1].upper() + day[1:] + ': ' + '; '.join(lessons) for day, lessons in days if lessons)
                            + '\nХуваарь өөрчлөгдөж болно.' + note, 'reception_class_subject', source_table='timetable')

    # 12/24 (long conversations): «Сарнай багшийн хуваарь» found nobody, while a class's week was answered.
    _TEACHER_WEEK = re.compile(r'\s*(?P<name>[А-ЯӨҮЁ]\.\s?[А-ЯӨҮЁа-яөүё-]+)\s+багшийн\s+(?:(?:энэ\s+)?(?:долоо|7)\s+хоногийн\s+)?'
                               r'(?:хичээлийн\s+|цагийн\s+)?хуваарь(?:\s+(?:нь\s+)?(?:юу|ямар)(?:\s+байна)?\s+(?:вэ|бэ))?\s*[?？.!]*\s*', re.I)

    def _teacher_week(self, query):
        """The teacher whose whole week is asked («А.Сарнай багшийн хуваарь ямар вэ?»), or None."""
        asked = self._TEACHER_WEEK.fullmatch(query) if self.enabled and self.tables is not None and isinstance(query, str) else None
        return self._staff_named(asked['name'].replace(' ', '')) if asked else None

    def _teacher_week_reply(self, query, person, now=None):
        if not self.tables.timetable:
            return self._result(query, None, 'reception_timetable_incomplete')
        lines = []
        for index, day in enumerate(_DAYS):
            slots = {}
            for lesson in self.tables.timetable:
                if lesson.day == day and _key(lesson.teacher) == _key(person.name):
                    slots.setdefault(lesson.time, []).append(lesson)
            if slots:
                lines.append('• ' + _MN_DAYS[index].capitalize() + ': ' + '; '.join(
                    time + ' ' + ', '.join(dict.fromkeys(one.group for one in lessons))
                    + ''.join(' ' + subject for subject in list(dict.fromkeys(one.subject for one in lessons if one.subject))[:1])
                    + ' (' + ', '.join(dict.fromkeys(one.room for one in lessons if one.room)) + ' тоот)'
                    for time, lessons in sorted(slots.items(), key=lambda item: item[1][0].interval[0])))
        prefix = '[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else ''
        text = (person.name + ' — долоо хоногийн хичээлийн хуваарь:\n' + '\n'.join(lines) if lines
                else person.name + ' — хуваарьт хичээл бүртгэгдээгүй.')
        room = self._room_of(person) if person.room else None
        if room is not None:
            text += '\nАжлын өрөө: ' + room.name + ' тоот, ' + floor_text(room.floor)
        if person.email:
            text += '\nСургуулийн имэйл: ' + person.email
        if lines and self.week_note(now):
            text += '\n' + self.week_note(now).strip()
        return self._result(query, prefix + text, 'reception_teacher_week', source_table='timetable', completed=True)

    def _labs(self, query):
        """(department or None for every lab, that department's lab rooms, the labs no department is recorded for), or
        None when the question is not about the labs."""
        if self.tables is None or not isinstance(query, str) or len(query) > 160:
            return None
        labs = sorted((room for room in self.tables.rooms if re.search(r'лаб', _key(room.purpose or ''))),
                      key=lambda room: (room.floor, room.name))
        if not labs:
            return None
        unassigned = [room for room in labs if not room.department]
        if self._LAB_LIST.fullmatch(query):
            return None, labs, unassigned
        asked = self._LAB_OF.fullmatch(query)
        if not asked or re.search(r'\d', asked['dept']):
            return None
        department = self._department_named(asked['dept'])
        if department is None:
            return None
        if (re.search(r'хаана|байдаг\s+(?:уу|юу)|бий\s+юу|байгаа\s+юу', query, re.I)
                and self._purpose_rooms(asked['dept'] + ' лаборатори')):
            return None    # «Химийн лаборатори хаана вэ?», «Цахилгааны лаборатори байдаг уу?»: the purpose lookup answers
        return department, [room for room in labs if _key(room.department or '') == _key(department)], unassigned

    def _labs_reply(self, query, department, rooms, unassigned):
        def line(room):
            return '• ' + (room.purpose or 'Лаборатори') + ' — ' + room.name + ' тоот, ' + floor_text(room.floor)
        prefix = '[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else ''
        if department is None:
            lines = ['Өрөөний хүснэгтэд бүртгэлтэй лабораториуд (' + str(len(rooms)) + '):']
            for unit in sorted({room.department for room in rooms if room.department}):
                lines.append(unit + ':')
                lines += ['  ' + line(room) for room in rooms if room.department == unit]
            if unassigned:
                lines.append('Тэнхим заагаагүй:')
                lines += ['  ' + line(room) for room in unassigned]
            return self._result(query, prefix + '\n'.join(lines), 'reception_lab_list', source_table='rooms')
        if rooms:
            yes = 'Тийм. ' if re.search(r'(?:уу|юу|үү)\s*[?？.!]*\s*$', query, re.I) else ''
            text = yes + department + ' — өрөөний хүснэгтэд бүртгэлтэй лаборатори:\n' + '\n'.join(line(room) for room in rooms)
        else:
            text = department + 'д хамаарах лаборатори өрөөний хүснэгтэд бүртгэгдээгүй.'
            if unassigned:
                text += '\nТэнхим заагаагүй лабораториуд:\n' + '\n'.join(line(room) for room in unassigned)
        return self._result(query, prefix + text, 'reception_lab_list', source_table='rooms')

    def _department_named(self, said):
        """The one department of the staff table a said name points at («компьютерийн ухааны», «механик», «хими»), or None."""
        def own(text):
            return [word for word in re.findall(r'[а-яөүё]+', _key(text)) if not word.startswith(('тэнхим', 'инженер'))]
        words = own(said)
        if not words:
            return None
        found = [unit for unit in sorted({person.department for person in self.tables.staff
                                          if person.department and 'тэнхим' in _key(person.department)})
                 for names in [own(unit)]
                 if names and _same_stem(words[0], names[0]) and all(any(_same_stem(word, name) for name in names) for word in words)]
        return found[0] if len(found) == 1 else None

    def _department_staff(self, query):
        """(department, people, the person asked about or None) for a department-roster question; None otherwise."""
        if self.tables is None or not isinstance(query, str) or len(query) > 160:
            return None
        asked = self._DEPARTMENT_STAFF.fullmatch(query)
        own_unit = False
        if not asked:
            asked = self._DEPARTMENT_WHO.fullmatch(query)
            own_unit = True          # «<Нэр> багшийн тэнхимд …» names the department itself
        if not asked:
            return None
        asked = asked.groupdict()
        if asked['name']:
            person = self._staff_named(asked['name'].replace(' ', ''))
            if person is None or not person.department or not (asked['others'] or asked.get('unit') or own_unit):
                return None
            department = person.department
        else:
            person = None
            department = self._department_named(asked['dept'] or asked.get('counted'))
            if department is None:
                return None
        people = [one for one in self.tables.staff if _key(one.department or '') == _key(department) and one is not person]
        if not people:
            return None
        heads = [one for one in people if 'эрхлэгч' in _key(one.role or '')]
        return department, heads + sorted((one for one in people if one not in heads), key=lambda one: one.name), person

    def _department_staff_reply(self, query, department, people, person):
        lines = []
        for one in people:
            place = self._room_of(one)
            role = re.sub(r'\s*\(хуваариас\)', '', one.role or '').strip()
            lines.append('• ' + one.name + (' — ' + role if role else '')
                         + (', ажлын өрөө: ' + place.name + ' тоот, ' + floor_text(place.floor) if place is not None else '')
                         + (', имэйл: ' + one.email if re.fullmatch(r'[^@\s]+@nmct\.(?:edu\.)?mn', one.email or '', re.I) else ''))
        intro = ((person.name + ' — ' + department + '. Тэнхимийн бусад ' + str(len(people)) + ' хүн'
                  if person is not None else department + ': ' + str(len(people)) + ' хүн')
                 + ' (сургуулийн ажилтны хүснэгтээс):')
        text = ('[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else '') + intro + '\n' + '\n'.join(lines)
        return self._result(query, text, 'reception_department_staff', source_table='staff')

    # «508 тоот ямар өрөө вэ?», «1005 тоотод юу байдаг вэ?» — every room answered «олдсонгүй».
    # 12/21 (board A1209-2): also «В7 өрөөнд юу байдаг вэ?» (it was asked back «Яг аль хүний … тодруулна уу»).
    # 12/25 review: «614-д юу байдаг вэ» was «олдсонгүй» (a three- or four-digit number only: «4-д» is a floor).
    _ROOM_WHAT = re.compile(r'\s*(?:(?P<room>[0-9А-ЯӨҮЁа-яөүёA-Za-z]{1,6})\s+(?:тоот(?:\s+өрөө(?:нд)?)?|тоот\s+нь|тоотод|өрөө(?:нд)?)'
                            r'|(?P<number>\d{3,4}[А-Яа-я]?)\s*-?\s*(?:д|т)(?:\s+нь)?)\s+'
                            r'(?:(?:ямар|юуны|ямар\s+зориулалттай)\s+өрөө|юу|юу\s+байдаг|ямар\s+зориулалттай'
                            r'|(?P<who>хэн(?:\s+хэн)?\s+(?:суудаг|байдаг|ажилладаг)))\s+(?:вэ|бэ)\s*[?？.!]*\s*', re.I)

    def _room_what(self, query):
        """The recorded room a «what is room N» question names, or None."""
        if self.tables is None or not isinstance(query, str) or len(query) > 120:
            return None
        asked = self._ROOM_WHAT.fullmatch(query)
        if not asked:
            return None
        name = (asked['room'] or asked['number']).replace('B', 'В').replace('b', 'в')
        if asked['who'] and name[:1].isdigit():
            return None      # a numbered room's «who sits there» keeps its own answer
        return next((room for room in self.tables.rooms if _key(room.name) == _key(name)), None)

    def _room_what_reply(self, query, room):
        prefix = '[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else ''
        text = room.name + ' тоот — ' + (room.purpose or 'зориулалт нь бүртгэгдээгүй өрөө') + ', ' + floor_text(room.floor) + '.'
        seated = [person for person in self.tables.staff if _key(person.room) == _key(room.name)]
        if not seated and self._ROOM_WHAT.fullmatch(query)['who']:
            text += ' Энэ өрөөнд суудаг ажилтан бүртгэгдээгүй.'
        if seated:
            text += ' Энд суудаг: ' + '; '.join(person.name + (' (' + person.role + ')' if person.role else '')
                                               for person in seated[:8]) + ('…' if len(seated) > 8 else '') + '.'
        return self._result(query, prefix + text, 'reception_room_purpose', source_table='rooms')

    def _instead(self, query, now):
        """What is said when the tables gave no answer although they know who is meant: a staff member without lessons
        at the asked time, the people who hold the asked post, or the people who share the given name."""
        person = self._unscheduled_staff(query)
        if person is not None:
            named = self._TT_NAME.match(query)
            made = self._staff_time_reply(query, person, _rest_parts(named['rest']), now)
            if made is not None:
                return made
        post = self.post_question(query)
        if post is None and self.tables is not None and isinstance(query, str) and 0 < len(query) <= 200:
            post = self._read_post(query, single_reach=True)
            if post is not None and len(post[0]) == 1:
                one = post[0][0]
                # Only what the tables can say: where — a recorded office; how to reach — an office or an e-mail
                # («Ресепшн хаана байдаг вэ?» is not answered with a card that names no place).
                if self._room_of(one) is None and ('хаана' in post[2].casefold() or not one.email):
                    post = None
        if post is not None:
            people, together, rest, said = post
            if len(people) == 1:
                # The planner asks by name; without it (or with a wording only it reads) the same question here.
                one, again = people[0], None
                # How to reach or where to find the one holder (11/27): the meeting card says the office and the e-mail.
                if not re.search(r'ханд', rest) and not post_reach_asks(rest):
                    again = self.answer(one.name + ' багш ' + rest, now=now)
                    if (again is None or not again.get('answer')) and not any(
                            _key(lesson.teacher) == _key(one.name) for lesson in self.tables.timetable):
                        again = self._staff_time_reply(query, one, _rest_parts(rest), now)
                if again is None or not again.get('answer'):
                    again = self.answer(one.name + ' багштай яаж уулзах вэ', now=now)
                if again is not None and again.get('answer'):
                    again['query'] = query
                    # Completed once, by the inner answer(): the outer one adds nothing (the same field _completed sets).
                    again.setdefault('reception', {})['completed'] = True
                    return again
            else:
                at = self._people_at(query, people, said, rest, together, now)
                if at is not None:
                    return at
                said = _COMITATIVE.sub('', said) if together else said
                return self._people_list(
                    query, people, said[:1].upper() + said[1:] + ' — ' + str(len(people)) + ' хүн байна:',
                    'Аль нь болохыг нэрээр нь бичиж асууна уу (жишээ: «' + people[0].name + ' багш' + ('тай ' if together else ' ')
                    + rest + '»).', 'reception_post_shared',
                    # How to reach them (11/27): the school e-mail of each, as when one is asked by name.
                    email=post_reach_asks(rest) or re.search(r'уулз|ханд', rest) is not None)
        exact = self._exact_post_people(query)
        if exact is not None and not exact[2]:
            people, said, _ = exact
            noted = self._result(query, None, 'reception_post_no_room', source_table='staff')
            noted['message'] = ('; '.join(one.name + ' — ' + one.role + (', сургуулийн имэйл: ' + one.email if one.email else '')
                                          for one in people) + '. Ажлын өрөө нь бүртгэгдээгүй.')
            return noted
        if exact is not None:
            people, said, _ = exact
            if len(people) == 1:
                again = self.answer(people[0].name + ' гэж хэн бэ?', now=now)
                if again is not None and again.get('answer'):
                    again['query'] = query
                    again.setdefault('reception', {})['completed'] = True
                    return again
            return self._people_list(query, people, said[:1].upper() + said[1:] + ' — ' + str(len(people)) + ' хүн байна:',
                                     'Аль нэгнийх нь тухай нэрээр нь асууж болно (жишээ: «' + people[0].name
                                     + ' багш хаана суудаг вэ»).', 'reception_post_exact', email=True)
        people = self._shared_given_name(query)
        if people:
            given = people[0].name.split('.')[-1]
            return self._people_list(
                query, people, given + ' нэртэй ' + str(len(people)) + ' ажилтан байна:',
                'Аль нь болохыг овгийн эхний үсэгтэй нь бичиж асууна уу (жишээ: «' + people[0].name + ' багш хаана суудаг вэ»).',
                'reception_name_shared')
        return None

    def _teacher_time_reply(self, query, slots, now):
        """«Н.Соронзонболд — маргааш (баасан, 11/27) 14:00-д хуваариар хичээлгүй. Тэр өдөр: хичээлтэй — …; хичээлгүй — ….»"""
        person, day_word, minute, _ = slots
        prefix = '[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else ''
        if not isinstance(now, datetime):
            return self._result(query, None, 'reception_date_required')
        window = self._school_window()
        if window is None or not self.tables.timetable_complete:
            return None
        today, this_minute = now.date(), now.hour * 60 + now.minute
        asked_now = minute == 'now'
        if asked_now:          # inside the school day: this minute; before or after it: the day's plan
            minute = this_minute if window[0] <= this_minute < window[1] else None
        intro = ''
        target = self._teacher_target(day_word, today, this_minute, window, minute)
        reason = self._calendar_reason(now, target)
        if reason not in (None, 'reception_holiday', 'reception_outside_term'):
            return self._result(query, None, reason)
        tail = (' Албан тушаал: ' + person.role + '.' if person.role else '') + self._workplace(person) + \
            ' Хуваарь өөрчлөгдөж болно; өрөөндөө байгааг батлахгүй.' + \
            (' Уулзах цагаа сургуулийн имэйлээр тохирно уу: ' + person.email + '.' if person.email else '')
        # 12/23 (blind reading): «2 дахь өдөр 11 цагийн үед уулзвал …» in the term's last days asks about the timetable's Tuesday.
        weekly = self._weekday_after_term(day_word, reason, now) if day_word else None
        if weekly:
            reason, tail = None, tail + weekly
        if reason == 'reception_outside_term':
            # 12/17 audit: after the term the reply lost the office and the e-mail, which do not end with it.
            when = 'одоо' if day_word is None else target.strftime('%m/%d')
            return self._result(query, prefix + person.name + ' — ' + when + ' хичээлийн улирлаас ('
                                + self.tables.term_start.isoformat() + ' – ' + self.tables.term_end.isoformat()
                                + ') гадуур тул хичээлийн хуваарь алга.' + tail, reason, source_table='timetable')

        def label(day):
            if weekly:
                return _MN_DAYS[day.weekday()] + ' гарагт'
            said = {0: 'өнөөдөр', 1: 'маргааш', 2: 'нөгөөдөр'}.get((day - today).days)
            return (said + ' (' + _MN_DAYS[day.weekday()] + ', ' if said else _MN_DAYS[day.weekday()] + ' (') \
                + day.strftime('%m/%d') + ')'
        closed = ('бүртгэсэн амралтын өдөр' if reason == 'reception_holiday'
                  else 'хичээлийн өдөр биш' if target.weekday() >= 5 else '')
        # No day named and the school day is over: the asked hour is the next school day's (code review — today's past
        # hours were told as free).
        over = day_word is None and not closed and this_minute >= window[1]
        if closed or over:
            following = self._next_school_day(target, now)
            text = prefix + person.name + ' — ' + (
                'өнөөдрийн ажлын цаг (' + self.tables.school_hours + ') дууссан.' if over
                else label(target) + ' нь ' + closed + '; хуваарьт хичээлгүй.')
            if following is None:
                return self._result(query, text + tail, 'reception_teacher_at', source_table='timetable')
            if minute is None or closed:
                text += (' Дараагийн хичээлийн өдөр — ' + label(following) + ': '
                         + self._day_plan(person, following, window[0], window) + '.')
                return self._result(query, text + tail, 'reception_teacher_at', source_table='timetable')
            intro, target = text + ' ', following
        slots_of_day = self._day_slots(person, target)
        start = max(this_minute, window[0]) if target == today else window[0]
        plan = self._day_plan(person, target, start, window)
        if target == today and minute is None and plan == 'хичээлгүй' and slots_of_day:
            # 12/24: «хэдэд дуусах вэ» after the last lesson was told only «хичээлгүй».
            plan += ' (өнөөдрийн сүүлийн хичээл ' + _clock(max(span[1] for span, _ in slots_of_day)) + '-д дууссан)'
        rest_of_day = ('Одооноос (' + _clock(this_minute) + '): ' if target == today and start > window[0] else 'Тэр өдөр: ')
        head = intro or (prefix + person.name + ' — ')

        def first(words):          # a sentence of its own after the intro starts with a capital letter
            return words[:1].upper() + words[1:] if intro else words
        if minute is None:
            text = head + first(label(target) + ' хуваариар: ' if not rest_of_day.startswith('Одооноос')
                                else label(target) + ', ' + _clock(this_minute) + '-аас хойш хуваариар: ') + plan + '.'
        else:
            at = first('одоо (' + _clock(minute) + ')' if asked_now and target == today
                       else label(target) + ' ' + _clock(minute) + '-д')
            status, office_named = self._status_at(person, target, minute, today, this_minute, window, slots_of_day)
            text = head + at + ' хуваариар ' + status
            if office_named:
                tail = tail.replace(self._workplace(person), '', 1)        # said once
            if target == today and minute < this_minute:
                text += ' — энэ цаг өнгөрсөн'
            text += '. ' + rest_of_day + plan + '.'
        return self._result(query, text + tail, 'reception_teacher_at', source_table='timetable')

    @staticmethod
    def _teacher_target(day_word, today, this_minute, window, minute=None):
        """The date a day-or-hour question asks about: today, tomorrow, the day after, or the coming weekday — the
        same weekday today while the school day lasts and the asked hour is still ahead, afterwards next week's.
        Teachers and offices read a weekday the same way (12/09 code review #14: «лхагва гарагт 9 цагт» asked on a
        Wednesday afternoon was today for a teacher and next Wednesday for an office)."""
        if day_word in (None, 'өнөөдөр', 'маргааш', 'нөгөөдөр'):
            return today + timedelta(days={'маргааш': 1, 'нөгөөдөр': 2}.get(day_word, 0))
        ahead = (_DAY_LOOKUP[day_word] - today.weekday()) % 7
        if ahead == 0 and (this_minute >= window[1] or (isinstance(minute, int) and minute < this_minute)):
            ahead = 7
        return today + timedelta(days=ahead)

    def _status_at(self, person, target, minute, today, this_minute, window, slots_of_day=None):
        """(«хичээлтэй: 09:35–11:05 МИ-4 (610 тоот)» or «хичээлгүй — ажлын өрөө: 509 тоот, 5-р давхар (дараагийн хичээл
        11:10-д)», whether the office was named) — one teacher at one minute of a day, from the timetable only."""
        slots_of_day = self._day_slots(person, target) if slots_of_day is None else slots_of_day
        current = next(((span, slot) for span, slot in slots_of_day if span[0] <= minute < span[1]), None)
        if current is not None:
            span, slot = current
            return ('хичээлтэй: ' + _clock(span[0]) + '–' + _clock(span[1]) + ' ' + ', '.join(slot['groups'])
                    + (' (' + ', '.join(slot['rooms']) + ' тоот)' if slot['rooms'] else '')), False
        text, office_named = 'хичээлгүй', False
        if not window[0] <= minute < window[1]:
            text += ' (сургуулийн ажлын цаг ' + self.tables.school_hours + ')'
        elif not (target == today and minute < this_minute):
            # Not in a lesson, the hour still ahead: where the office is and when the next lesson of that
            # day begins (the user, 11/26: «in room or in lesson»). The school's lunch break is named.
            lunch = _range_minutes(self.tables.lunch_break)
            if lunch is not None and lunch[0] <= minute < lunch[1]:
                text += ' (сургуулийн цайны цаг ' + self.tables.lunch_break + ')'
            place = self._room_of(person)
            if place is not None:
                text += ' — ажлын өрөө: ' + place.name + ' тоот, ' + floor_text(place.floor)
                office_named = True
            following_lesson = next((span for span, _ in slots_of_day if span[0] > minute), None)
            if following_lesson is not None:
                text += ' (дараагийн хичээл ' + _clock(following_lesson[0]) + '-д)'
        return text, office_named

    def _people_at(self, query, people, said, rest, together, now):
        """11/27 «Математикийн багш маргааш 10 цагт завтай юу?»: everybody who holds the post at the asked hour (or day),
        read from the timetable the same way as for one named teacher; a holder without lessons gets the office and
        whether the hour is within the school's working hours. None when the hour cannot be read (no clock, no complete
        timetable, a closed day or the school day over) — the plain list answers then."""
        parts = teacher_time_parts(rest)
        if parts is None and (teacher_asked_now(rest) or re.fullmatch(r'(?:яг\s+)?одоо\s+(?:хичээлтэй|завтай|чөлөөтэй|сул)(?:\s+байна)?\s+(?:юу|уу)',
                                                                     ' '.join(rest.casefold().split()).rstrip('?!. '))):
            parts = (None, 'now', False)
        window = self._school_window()
        if parts is None or not isinstance(now, datetime) or window is None or not self.tables.timetable_complete:
            return None
        day_word, minute, _ = parts
        today, this_minute = now.date(), now.hour * 60 + now.minute
        asked_now = minute == 'now'
        if asked_now:
            minute = this_minute if window[0] <= this_minute < window[1] else None
            if minute is None:
                return None
        target = self._teacher_target(day_word, today, this_minute, window, minute)
        reason = self._calendar_reason(now, target)
        weekly = (self._weekday_after_term(day_word, reason, now) if day_word else None) or ''
        if reason == 'reception_outside_term' and not weekly:
            label = self._day_label(target, today)
            return self._people_list(
                query, people, said[:1].upper() + said[1:] + ' — ' + str(len(people)) + ' хүн байна. ' + label[:1].upper() + label[1:]
                + ' хичээлийн улирлаас (' + self.tables.term_start.isoformat() + ' – ' + self.tables.term_end.isoformat()
                + ') гадуур тул хуваарь алга.', 'Уулзах цагаа сургуулийн имэйлээр тохирно уу.', reason, email=True)
        if reason not in (None, 'reception_holiday', 'reception_outside_term'):
            return None
        intro = ''
        # A day without lessons, or no day named after the school day: the same hour of the next school day, as for
        # one named teacher.
        closed = ('бүртгэсэн амралтын өдөр' if reason == 'reception_holiday'
                  else 'хичээлийн өдөр биш' if target.weekday() >= 5 else '')
        over = day_word is None and not closed and this_minute >= window[1]
        if closed or over:
            following = self._next_school_day(target, now)
            if following is None:
                return None
            if closed and asked_now:
                minute = None          # «одоо» on a day without lessons: the next school day's plan, not this minute
            label = self._day_label(target, today)
            intro = ('Өнөөдрийн ажлын цаг (' + self.tables.school_hours + ') дууссан. ' if over
                     else label[:1].upper() + label[1:] + ' нь ' + closed + '. ') + 'Дараагийн хичээлийн өдөр — '
            target = following
        teaching = {_key(lesson.teacher) for lesson in self.tables.timetable}
        prefix = '[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else ''
        # «одоо» only for today's school day; after a closed day or the school day over, the next school day's hour.
        when = ('одоо (' + _clock(minute) + ')' if asked_now and not intro else self._day_label(target, today)
                + (' ' + _clock(minute) + '-д' if minute is not None else ''))
        when = intro + when if intro else when[:1].upper() + when[1:]
        if weekly:
            when = _MN_DAYS[target.weekday()].capitalize() + ' гарагт' + (' ' + _clock(minute) + '-д' if minute is not None else '')
        lines, office_only = [], False
        for one in people:
            if _key(one.name) in teaching:
                if minute is None:
                    status = self._day_plan(one, target, max(this_minute, window[0]) if target == today else window[0],
                                            window)
                else:
                    status, _ = self._status_at(one, target, minute, today, this_minute, window)
                    if target == today and minute < this_minute:
                        status += ' — энэ цаг өнгөрсөн'
            else:
                place, office_only = self._room_of(one), True
                status = ((one.role + ', ' if one.role else '') + 'хуваарьт хичээлгүй'
                          + (' — ажлын өрөө: ' + place.name + ' тоот, ' + floor_text(place.floor) if place is not None else ''))
            lines.append('• ' + one.name + ' — ' + status + ('; имэйл: ' + one.email if one.email else ''))
        said = _COMITATIVE.sub('', said) if together else said
        text = (prefix + said[:1].upper() + said[1:] + ' — ' + str(len(people)) + ' хүн байна. '
                + when + ' хуваариар:\n' + '\n'.join(lines))
        # The working hours of the asked hour, for those without lessons (never whether they are in); after a closed day
        # the intro has already named the next school day.
        hours = self._hours_at((day_word, minute, None), now, self.tables.school_hours) if office_only and not intro else ''
        if hours and not weekly:
            text += '\n' + hours
        if weekly:
            text += '\n' + weekly.strip()
        text += ('\nНэг хүний өдрийн хуваарийг нэрээр нь асууна уу (жишээ: «' + people[0].name + ' багш'
                 + ('тай ' if together else ' ') + rest + '»).')
        return self._result(query, text, 'reception_post_shared_at', source_table='timetable')

    def _day_slots(self, person, day):
        """One teacher's lessons of a day in time order, a joint lesson once with all its groups and rooms."""
        slots = {}
        for lesson in self.tables.timetable:
            if _key(lesson.teacher) == _key(person.name) and lesson.day == _DAYS[day.weekday()]:
                slot = slots.setdefault(lesson.interval, dict(groups=[], rooms=[]))
                for field, value in (('groups', lesson.group), ('rooms', lesson.room)):
                    if value and value not in slot[field]:
                        slot[field].append(value)
        return sorted(slots.items())

    def _day_plan(self, person, day, start, window):
        """«хичээлтэй — 11:10–12:40 КУ-1 (613 тоот); хичээлгүй — 08:00–11:10, 12:40–17:00 (сургуулийн цайны цаг …)» for
        one teacher's day from ``start``: the lessons not over yet and the free stretches of the school day, 30 minutes
        or longer, naming the lunch break when one falls in them; «хичээлгүй» when no lesson is left."""
        busy = [(span, slot) for span, slot in self._day_slots(person, day) if span[1] > start]
        if not busy:
            return 'хичээлгүй'
        text = 'хичээлтэй — ' + '; '.join(
            _clock(span[0]) + '–' + _clock(span[1]) + ' ' + ', '.join(slot['groups'])
            + (' (' + ', '.join(slot['rooms']) + ' тоот)' if slot['rooms'] else '') for span, slot in busy)
        free, cursor = [], start
        for (begin, end), _ in busy:
            if min(begin, window[1]) - cursor >= 30:
                free.append((cursor, min(begin, window[1])))
            cursor = max(cursor, end)
        if window[1] - cursor >= 30:
            free.append((cursor, window[1]))
        if free:
            text += '; хичээлгүй — ' + ', '.join(_clock(begin) + '–' + _clock(end) for begin, end in free)
            lunch = _range_minutes(self.tables.lunch_break)
            if lunch and any(begin < lunch[1] and lunch[0] < end for begin, end in free):
                text += ' (сургуулийн цайны цаг ' + self.tables.lunch_break + ')'
        return text

    def _answer_core(self, query, *, now=None):
        if not self.enabled:
            return None
        if isinstance(query, str) and asks_meeting_nobody(normalize_wording(query)):
            return self._result(query, None, 'reception_who_to_meet')
        about = self._STATEMENT_ABOUT.fullmatch(query) if isinstance(query, str) else None
        if about:
            return self._what_about(query, about.group(1).strip())
        claimed = desk_questions.claim(self, query) if self.complete else None
        if claimed is not None:
            made = desk_questions.reply(self, query, claimed, now)
            if made is not None:
                return made
        room = self._room_what(query)
        if room is not None:
            return self._room_what_reply(query, room)
        roster = self._department_staff(query) if self.complete else None
        if roster is not None:
            return self._department_staff_reply(query, *roster)
        labs = self._labs(query)
        if labs is not None:
            return self._labs_reply(query, *labs)
        subject = self._class_subject(query)
        if subject is not None:
            return self._class_subject_reply(query, *subject, now)
        teacher = self._teacher_week(query)
        if teacher is not None:
            return self._teacher_week_reply(query, teacher, now)
        slots = self._teacher_time_slots(query) if self.complete else None
        if slots is not None:
            made = self._teacher_time_reply(query, slots, now)
            if made is not None:
                return made
        office = self._office_at(query)
        if office is not None:
            return self._office_time_reply(query, office[0][0], office[0][1], office[1], now)
        if self._asks_lunch_break(query):
            return self._result(query, ('[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else '')
                                + 'Сургуулийн цайны цаг: ' + self.tables.lunch_break + '.',
                                'reception_lunch_break', source_table='corrections')
        if self._asks_school_hours(query):
            # Before the office answers: «Сургууль хэдэн цагаас ажилладаг вэ?» showed an entrance-exam time.
            return self._result(query, ('[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else '')
                                + 'Сургуулийн ажлын цаг: ' + self.tables.school_hours + '.',
                                'reception_school_hours', source_table='corrections')
        if self._asks_weekend_hours(query):
            return self._result(query, ('[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else '')
                                + 'Сургуулийн ажлын цаг: ' + self.tables.school_hours
                                + '. Бямба, ням гарагийн ажлын цагийн мэдээлэл алга.',
                                'reception_school_hours_weekend', source_table='corrections')
        extra = self._extra_match(query)
        if extra is None:
            return self._answer_legacy(query, now=now)
        if self.error or self.tables is None:
            return self._result(query, None, 'reception_data_unavailable')
        intent, value = extra
        prefix = '[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else ''
        def missing(reason='reception_lookup_missing'):
            return self._result(query, None, reason)
        def reply(text, table, reason):
            return self._result(query, prefix + text, reason, source_table=table)
        if intent == 'group_required':
            return missing('reception_group_required')
        if intent == 'person_about':
            person = self._staff_named(value)
            if person is None:
                return self._answer_legacy(query, now=now)   # not claimed (recognizes)
            # Who the person is; the room, e-mail and lessons follow in _completed.
            return reply(person.name + ' — ' + (self._role_text(person) or 'сургуулийн ажилтан') + '.', 'staff',
                         'reception_person')
        if intent in ('teacher_phone', 'class_teacher_phone'):
            owner = self._phone_owner(intent, value)
            if owner is None:
                return self._answer_legacy(query, now=now)
            person, group = owner
            text = 'Багшийн утасны дугаарыг энд өгдөггүй.'
            if person.email:
                where = self._workplace(person)
                who = (group.group + ' — бүртгэлд заасан ангийн багш: ' + group.teacher + '; сургуулийн имэйл: '
                       if group is not None else person.name + ' — сургуулийн имэйл: ')
                text += ' ' + who + person.email + '.' + where
            else:
                # 11/28 sweep: without an e-mail the reply named nobody; who it is and where they sit.
                text += ' ' + person.name + '.' + self._workplace(person)
            return reply(text, 'classes' if group is not None else 'staff',
                         'reception_class_teacher_phone' if group is not None else 'reception_teacher_phone')
        if intent == 'post_phone':
            person = self._post_holder(value)
            if person is None:
                return None  # «Сургуулийн утас …» and names nobody holds: the main path answers
            text = 'Ажилтны гар утасны дугаарыг энд өгдөггүй. ' + person.role + ' ' + person.name + '.'
            text += (' Сургуулийн имэйл: ' + person.email + '.') if person.email else ''
            # The phone itself is not answered: a note with where to reach the person, not an answer
            # (round 26b: as an answer it scored as «answered an unanswerable question», U01/O08).
            result = self._result(query, None, 'reception_post_phone', source_table='staff')
            result['message'] = prefix + text + self._workplace(person)
            return result
        if intent.startswith('department_'):
            heads = self._role_holders(value + ' тэнхимийн эрхлэгч', True)
            if len(heads) != 1:
                return self._answer_legacy(query, now=now)
            head = heads[0]
            text = ('Тэнхимийн утасны дугаарыг энд өгдөггүй. ' if intent == 'department_phone' else '')
            text += 'Тэнхимийн эрхлэгч ' + head.name + ' (' + head.department + ').' + self._workplace(head)
            text += (' Сургуулийн имэйл: ' + head.email + '.') if head.email else ''
            return reply(text, 'staff', 'reception_' + intent)
        if intent == 'floor_rooms':
            floor = _floor_number(value)
            # «хонгил» is every level below ground (the table allows down to -5).
            rooms = sorted((room for room in self.tables.rooms
                            if (room.floor < 0 if floor == -1 else room.floor == floor)), key=lambda room: room.name)
            if not rooms:
                return missing('reception_floor_unknown')
            # Offices and named rooms first; plain classrooms by number (they crowded out the offices).
            named = [room for room in rooms if room.purpose and _key(room.purpose) != 'анги']
            plain = [room.name for room in rooms if room not in named]
            parts = []
            if named:
                parts.append(', '.join(room.name + ' (' + room.purpose + ')' for room in named[:8])
                             + (' гэх мэт ' + str(len(named)) + ' өрөө' if len(named) > 8 else ''))
            if plain:
                parts.append('анги, бусад өрөө: ' + ', '.join(plain[:8]) + (', …' if len(plain) > 8 else ''))
            return reply(floor_text(floor)[:1].upper() + floor_text(floor)[1:] + 'т бүртгэлтэй: ' + '; '.join(parts) + '.',
                         'rooms', 'reception_floor_rooms')
        if intent == 'role_email':
            people = self._role_holders(value)
            if len(people) != 1:
                return self._answer_legacy(query, now=now)
            return self._email_reply(people[0], missing, reply, 'reception_role_email')
        if intent == 'class_hours':
            group = self._group_named(value)
            if group is None:
                return missing()
            days = []
            for weekday, day in enumerate(_DAYS):
                spans = [lesson.interval for lesson in self.tables.timetable
                         if _key(lesson.group) == _key(group.group) and lesson.day == day]
                if spans:
                    days.append(_MN_DAYS[weekday] + ' ' + _clock(min(span[0] for span in spans))
                                + '–' + _clock(max(span[1] for span in spans)))
            if not days:
                return missing('reception_timetable_incomplete' if not self.tables.timetable_complete else 'reception_lookup_missing')
            return reply(group.group + ' — бүртгэсэн хуваарийн хичээлийн цаг: ' + '; '.join(days)
                         + '. Хуваарь өөрчлөгдсөн байж болно.' + self.week_note(now), 'timetable', 'reception_class_hours')
        if intent == 'class_week':
            group = self._group_named(value)
            if group is None or not self.tables.timetable:
                return self._answer_legacy(query, now=now)   # not claimed (recognizes)
            days = []
            for weekday, day in enumerate(_DAYS):
                lessons = sorted((lesson for lesson in self.tables.timetable
                                  if _key(lesson.group) == _key(group.group) and lesson.day == day),
                                 key=lambda lesson: lesson.interval)
                # One slot's subgroups in several rooms once: «09:35 Англи хэл (408, 611, 303)».
                slots = {}
                for lesson in lessons:
                    slots.setdefault((_clock(lesson.interval[0]), lesson.subject or 'хичээл'), []).append(lesson.room)
                if slots:
                    days.append(_MN_DAYS[weekday] + ' ' + ', '.join(
                        time + ' ' + subject + ' (' + ', '.join(dict.fromkeys(rooms)) + ')'
                        for (time, subject), rooms in slots.items()))
            if not days:
                return missing('reception_timetable_incomplete' if not self.tables.timetable_complete else 'reception_lookup_missing')
            return reply(group.group + ' — бүртгэсэн долоо хоногийн хуваарь: ' + '; '.join(days)
                         + '. Хуваарь өөрчлөгдсөн байж болно.' + self.week_note(now), 'timetable', 'reception_class_week')
        if intent == 'calendar_day':
            if not self._calendar_known():
                return missing('reception_calendar_unknown')
            target, reason = self._relative_day(value, now)
            if target is None or reason in ('reception_date_required', 'reception_calendar_unknown'):
                return missing(reason or 'reception_calendar_unknown')
            when = _key(value).capitalize() + ' (' + _MN_DAYS[target.weekday()] + ' гараг, ' + target.strftime('%m/%d') + ')'
            holiday = re.search(r'амралт|(?<!\w)(?:амрах|амарна|амардаг|амарч)', query.casefold()) is not None
            if reason == 'reception_holiday':
                return reply(('Тийм. ' if holiday else 'Үгүй. ') + when + ' нь бүртгэсэн амралтын өдөр.', 'timetable',
                             'reception_holiday')
            if reason == 'reception_outside_term' and self._public_holiday(target):
                return reply(('Тийм. ' if holiday else 'Үгүй. ') + when + self._public_holiday(target)
                             + (' Ажлын өдрүүдэд сургуулийн ажлын цаг ' + self.tables.school_hours + '.' if self.tables.school_hours else ''),
                             'timetable', 'reception_holiday')
            if reason == 'reception_outside_term':
                return reply(when + ' хичээлийн улирлаас гадуур (' + self.tables.term_start.isoformat() + ' – '
                             + self.tables.term_end.isoformat() + '); хуваарьт хичээл алга.', 'timetable', 'reception_outside_term')
            groups = {lesson.group for lesson in self.tables.timetable if lesson.day == _DAYS[target.weekday()]}
            if not groups:
                if not self.tables.timetable_complete:
                    return missing('reception_timetable_incomplete')
                return reply(('Тийм. ' if holiday else 'Үгүй. ') + when + ' хуваарьт хичээл бүртгэгдээгүй.', 'timetable',
                             'reception_no_lessons')
            return reply(('Үгүй. ' if holiday else 'Тийм. ') + when + ' хичээлийн өдөр: бүртгэсэн хуваарьт '
                         + str(len(groups)) + ' анги хичээлтэй. Ангийн кодоо хэлбэл тухайн ангийн хуваарийг харуулна.',
                         'timetable', 'reception_school_day')
        if intent in ('role_holder', 'role_name', 'role_meet'):
            # 11/26 (7): «Сургалтын албаны дарга хэн бэ?» — no such post is recorded, the office's recorded head is.
            people = self._role_holders(value, intent == 'role_meet') or self._office_heads(value)
            if not people or (intent == 'role_meet' and len(people) != 1):
                return self._answer_legacy(query, now=now)
            if len(people) > 1:
                return reply('Бүртгэлд: ' + '; '.join(person.name + ' — ' + person.role for person in people) + '.',
                             'staff', 'reception_role_list')
            person = people[0]
            text = person.name + ' — ' + person.role + '.' + self._workplace(person)
            if intent == 'role_meet':
                # Meeting hours and presence are not recorded: never confirm them.
                text += ' Уулзах цаг хүснэгтэд бүртгэгдээгүй тул өрөөндөө байгааг батлахгүй.'
                if person.email:
                    text += ' Уулзах цагаа сургуулийн имэйлээр тохирно уу: ' + person.email + '.'
            elif person.email:
                text += ' Сургуулийн имэйл: ' + person.email + '.'
            return reply(text, 'staff', 'reception_role_meet' if intent == 'role_meet' else 'reception_role_holder')
        if intent in ('subject_teachers', 'subject_teacher_rooms', 'room_now', 'room_day') and not self._claims(extra):
            return self._answer_legacy(query, now=now)
        if intent == 'subject_teacher_rooms':
            return reply(self._subject_rooms(value), 'staff', 'reception_subject_teacher_rooms')
        if intent == 'office_staff':
            people = self._office_staff(value)
            if not people:
                return self._answer_legacy(query, now=now)   # not claimed (recognizes)
            # 12/03 check, fixed 12/04: «Сургалтын албанд хэн хэн ажилладаг вэ?» named only the head. A question about
            # who works there (not who is responsible) lists everyone the table records for a unit of two to eight
            # people, with post and school e-mail, the way the office's own answer does; a larger unit keeps the
            # short answer below.
            asked = query.casefold()
            if (2 <= len(people) <= 8 and re.search(r'хэн\s+хэн|ажилладаг|ажилтан|ажилтнууд|ажилчид', asked)
                    and not re.search(r'хариуц|дарга|эрхлэгч|удирд', asked)):
                rooms = [room for room in dict.fromkeys(self._room_of(person) for person in people) if room is not None]
                lines = [people[0].department + ' — бүртгэлд заасан ажилтнууд:']
                lines += ['• ' + person.name + ' — ' + (re.sub(r'\s*\(хуваариас\)', '', person.role or '') or 'ажилтан')
                          + (', ' + person.email if person.email else '') for person in people]
                if rooms:
                    lines.append('Ажлын өрөө: ' + ', '.join(room.name + ' (' + floor_text(room.floor) + ')' for room in rooms) + '.')
                return reply('\n'.join(lines), 'staff', 'reception_office_staff')
            # The unit's head answers «who is responsible» for a department of twenty teachers (review).
            heads = [person for person in people if re.search(r'эрхлэгч|дарга|захирал|менежер', person.role or '', re.I)]
            shown = (heads or people)[:6]
            roles = {}
            for person in shown:
                roles.setdefault(person.role or 'ажилтан', []).append(person.name)
            rooms = [room for room in dict.fromkeys(self._room_of(person) for person in shown) if room is not None]
            more = len(heads or people) - len(shown)
            return reply(people[0].department + ' — бүртгэлд заасан ' + ('хариуцагч' if heads else 'ажилтан') + ': '
                         + '; '.join(', '.join(names) + ' (' + role + ')' for role, names in roles.items())
                         + (' гэх мэт ' + str(len(heads or people)) + ' хүн' if more > 0 else '')
                         + ('. Ажлын өрөө: ' + ', '.join(room.name + ' (' + floor_text(room.floor) + ')' for room in rooms) if rooms else '')
                         + '.', 'staff', 'reception_office_staff')
        if intent == 'subject_teachers':
            found = self._subject_teachers(value)
            subjects = sorted(found.items())
            listed = '; '.join(subject + ' — ' + ', '.join(teachers[:4]) + (', …' if len(teachers) > 4 else '')
                               for subject, teachers in subjects[:5])
            more = ' гэх мэт ' + str(len(subjects)) + ' хичээл' if len(subjects) > 5 else ''
            return reply('Бүртгэсэн хуваарьт: ' + listed + more + '. Хуваарь өөрчлөгдсөн байж болно.', 'timetable',
                         'reception_subject_teachers')
        if intent in ('room_now', 'room_day'):
            room = self._room_named(value if intent == 'room_now' else value[0])
            here = [lesson for lesson in self.tables.timetable if _key(lesson.room) == _key(room)]
            if intent == 'room_now':
                if not isinstance(now, datetime):
                    return missing('reception_date_required')
                reason = self._calendar_reason(now)
                if reason == 'reception_holiday':
                    return reply(room + ' тоот — өнөөдөр бүртгэсэн амралтын өдөр; хуваарьт хичээл байхгүй.', 'timetable',
                                 'reception_holiday')
                if reason:
                    return missing(reason)
                weekday, minute = now.weekday(), now.hour * 60 + now.minute
                when = 'одоо (' + _MN_DAYS[weekday] + ' ' + now.strftime('%H:%M') + ')'
            else:
                weekday, when, early = self._resolve_day(value[1], now, room + ' тоот')
                if early:
                    return missing(early[1]) if early[0] == 'missing' else reply(early[1], 'timetable', 'reception_holiday')
            today = sorted((lesson for lesson in here if lesson.day == _DAYS[weekday]), key=lambda lesson: lesson.interval[0])
            if not today and not self.tables.timetable_complete:
                return missing('reception_timetable_incomplete')
            def lesson_text(lesson):
                return lesson.time + ' ' + lesson.group + (' (' + lesson.subject + ')' if lesson.subject else '')
            if intent == 'room_now':
                current = [lesson for lesson in today if lesson.interval[0] <= minute < lesson.interval[1]]
                if not current and not self.tables.timetable_complete:
                    return missing('reception_timetable_incomplete')   # never «сул» from a partial timetable
                upcoming = [lesson for lesson in today if lesson.interval[0] > minute]
                text = (room + ' тоот — хуваариар ' + when + ': ' + '; '.join(dict.fromkeys(lesson_text(lesson) for lesson in current))
                        if current else room + ' тоот — хуваариар ' + when + ' хичээл бүртгэгдээгүй (сул)')
                if upcoming:
                    first = upcoming[0].interval[0]
                    text += '. Дараагийн хичээл: ' + '; '.join(dict.fromkeys(
                        lesson_text(lesson) for lesson in upcoming if lesson.interval[0] == first))
                elif today and not current:
                    text += '. Өнөөдрийн хичээл дууссан: ' + '; '.join(dict.fromkeys(lesson_text(lesson) for lesson in today))
                return reply(text + '. Бодит байдлыг батлахгүй.', 'timetable', 'reception_room_now')
            listed = '; '.join(dict.fromkeys(lesson_text(lesson) for lesson in today))
            return reply(room + ' тоот — ' + when + ' ' + ('бүртгэсэн хичээл: ' + listed if today else 'хуваарьт хичээл бүртгэгдээгүй')
                         + '.' + self._term_note(value[1], now) + ' Хуваарь өөрчлөгдсөн байж болно.', 'timetable', 'reception_room_day')
        if intent in ('teacher_day', 'teacher_day_rooms'):
            # «Б.Сэлмаа багш маргааш хичээлтэй юу?»: lessons in the published timetable that day
            # only (busy/free and times); presence in the office is never confirmed.
            name, day = value
            person = next((person for person in self.tables.staff if _key(person.name) == _key(name)), None)
            if person is None:
                return missing('reception_teacher_not_found')
            weekday, when, early = self._resolve_day(day, now, person.name)
            if early:
                return missing(early[1]) if early[0] == 'missing' else reply(early[1], 'timetable', 'reception_holiday')
            lessons = sorted((lesson for lesson in self.tables.timetable if _key(lesson.teacher) == _key(person.name)
                              and lesson.day == _DAYS[weekday]), key=lambda lesson: lesson.interval[0])
            if not lessons and not self.tables.timetable_complete:
                return missing('reception_timetable_incomplete')
            # A joint lesson is stored once per group; list each time once (with its room when asked where).
            times = list(dict.fromkeys(lesson.time + (' (' + lesson.room + ' тоот)' if intent == 'teacher_day_rooms' else '')
                                       for lesson in lessons))
            status = ('хуваариар хичээлтэй: ' + ', '.join(times)) if times else 'хуваарьт хичээл бүртгэгдээгүй (сул)'
            return reply(person.name + ' — ' + when + ' ' + status + '.' + self._term_note(day, now)
                         + ' Хуваарь өөрчлөгдсөн байж болно; өрөөндөө байгааг батлахгүй.', 'timetable',
                         'reception_teacher_day_rooms' if intent == 'teacher_day_rooms' else 'reception_teacher_day')
        if intent == 'place_exists':
            found = self._service(value)
            if found is not None:
                room, service = found
                return reply('Тийм. ' + self._office_text(service, room),
                             'rooms', 'reception_service_exists')
            rooms = self._purpose_rooms(value)
            if rooms:
                return reply('Тийм. ' + self._purpose_reply(rooms), 'rooms', 'reception_purpose_exists')
            return None  # not a recorded service or room: the main path answers
        if intent == 'place_where':
            place = self._place(value)
            if place is None:
                rooms = self._purpose_rooms(value)
                if rooms:
                    # «Хурлын заал хаана вэ?»: a room the school's table names by its purpose (round 6).
                    return reply(self._purpose_reply(rooms), 'rooms', 'reception_purpose_lookup')
                # «Нягтлан бодогч хаана байдаг вэ?» (round 9): a post one person holds, its holder's room.
                person = self._post_holder(value)
                if person is not None:
                    return reply(self._post_room(person), 'staff', 'reception_role_room')
                # Not a recorded office/group: a room/teacher lookup or the main RAG path.
                return self._answer_legacy(query, now=now)
            kind, first, second = place
            if kind == 'office':
                return reply(self._office_text(second, first),
                             'rooms', 'reception_service_lookup')
            return reply(first.group + ' — бүртгэсэн үндсэн өрөө: ' + first.room
                         + '. Тухайн хичээлийн өрөө хуваариар өөр байж болно.', 'classes', 'reception_class_room')
        if intent in ('office_phone', 'office_email'):
            found = self._service(value)
            people = self._office_staff(value)
            if found is None and not people:
                return None
            if intent == 'office_phone':
                # No office phone is recorded and staff phones are never shown: where the office is, then the school's
                # general phone (added to a note like this one).
                text = ((found[1].name + ' — тусдаа утасны дугаар бүртгэлд алга. ' + self._office_text(found[1], found[0]))
                        if found else (people[0].department + ' — тусдаа утасны дугаар бүртгэлд алга.'))
                # 12/23: without a phone the staff's school e-mails are the way to reach the office.
                mails = [person.name + ' ' + person.email for person in people if person.email][:4]
                if mails:
                    text += ' Ажилтнуудын сургуулийн имэйл: ' + ', '.join(mails) + '.'
                result = self._result(query, None, 'reception_office_phone', source_table='rooms')
                result['message'] = prefix + text
                return result
            mailed = [person for person in people if person.email]
            if not mailed:
                text = ((found[1].name + ' — албаны имэйл бүртгэлд алга. ' + self._office_text(found[1], found[0]))
                        if found else (people[0].department + ' — албаны имэйл бүртгэлд алга.'))
                result = self._result(query, None, 'reception_office_email_unknown', source_table='rooms')
                result['message'] = prefix + text
                return result
            unit = people[0].department or (found[1].name if found else 'Алба')
            # The first person on the heading's own line: the page moves the line holding an e-mail to the top, and a
            # heading alone would be left under its first item.
            items = [person.name + ' — ' + (re.sub(r'\s*\(хуваариас\)', '', person.role or '') or 'ажилтан')
                     + ', ' + person.email for person in mailed[:8]]
            lines = [unit + ' — ажилтнуудын сургуулийн имэйл: ' + items[0]] + ['• ' + item for item in items[1:]]
            return reply('\n'.join(lines), 'staff', 'reception_office_email')
        if intent in ('office_after_break', 'office_in_break'):
            return self._break_reply(query, intent, value, now, reply, missing)
        if intent.startswith('office_'):
            found = self._service(value)
            rooms = self._purpose_rooms(value) if found is None and intent == 'office_floor' else []
            if rooms:
                return reply(self._purpose_reply(rooms), 'rooms', 'reception_purpose_lookup')
            if intent == 'office_contact' and (found is None or not found[1].contact or found[1].contact in {'—', '-'}):
                # Round 20: «Сэтгэл зүйчтэй хэрхэн холбогдох вэ?» — a post one person holds, also when a room carries
                # its name, by the post itself: one staff member of an office is not its contact (review).
                holders = [person for person in self._role_holders(value, found is None)
                           if _key(value) in _key(person.role) or _key(person.role) in _key(value)]
                if len(holders) == 1:
                    return self._email_reply(holders[0], missing, reply, 'reception_role_contact')
            if found is None and intent == 'office_hours' and self.tables.school_hours and 'уулз' not in query.casefold():
                # 12/21 (board followup-6): «Нягтлан бодогч хэдэн цагт ажилладаг вэ?» — a post one person holds, no hours of its own.
                holder = self._post_holder(value)
                if holder is not None:
                    return reply(holder.role + ' ' + holder.name + ' — тусдаа ажлын цаг бүртгэгдээгүй; сургуулийн ажлын цаг '
                                 + self.tables.school_hours + '.' + self._workplace(holder), 'staff', 'reception_teacher_work_hours')
            if found is None:
                code = re.fullmatch(r'(.{1,40}?)\s+өрөө', value.strip())
                if intent == 'office_floor' and code:
                    return _asked_as(self._answer_legacy(code[1] + ' өрөө хаана вэ?', now=now), query)
                return None  # not a recorded office ("Сургууль хэдэн цагт…"): main RAG path
            room, service = found
            if intent in _OFFICE_NOTES:
                return self._office_note(query, intent, service, room, prefix)
            if intent in ('office_floor', 'office_full'):
                text = self._office_text(service, room)
            elif intent == 'office_hours':
                if not _recorded(service.office_hours):
                    # «Захиралтай / Карьер хөгжлийн төвтэй хэдэн цагт уулзаж болох вэ?»: the other paths answer a
                    # meeting question better (the holder's room and e-mail, the centre's counselling hours), 12/08.
                    if 'уулз' in query.casefold():
                        return None
                    if self.tables.school_hours and self._role_holders(service.name, True):
                        # 12/21 (board followup-6): «Захирал хэдэн цагт ажилладаг вэ?» — a post with no hours of its own works the school's (an office does not).
                        return reply(service.name + ' — тусдаа ажлын цаг бүртгэгдээгүй; сургуулийн ажлын цаг '
                                     + self.tables.school_hours + ' (' + floor_text(room.floor) + ', ' + room.name + ' тоот).',
                                     'rooms', 'reception_service_lookup')
                    return missing('reception_hours_unknown')
                text = (service.name + ' ' + service.office_hours + ' цагийн хооронд ажилладаг ('
                        + floor_text(room.floor) + ', ' + room.name + ' тоот).')
            else:
                if not service.contact or service.contact in {'—', '-'}:
                    return missing('reception_contact_unknown')
                text = service.name + ' — албаны холбоо: ' + service.contact + '.'
            return reply(text, 'rooms', 'reception_service_lookup')
        if intent == 'room_floor':
            return _asked_as(self._answer_legacy(value + ' өрөө хаана вэ?', now=now), query)
        if intent == 'department':
            matches = self._department_rooms(value)
            if not matches:
                return self._answer_legacy(query, now=now)   # not claimed (recognizes)
            # «… тэнхимийн багш нарын өрөө хаана вэ?» asks for that room only (W04-R08); so do «… тэнхимийн багш нар
            # хаана суудаг вэ?» and «… тэнхимийн багшийн өрөө …» (11/23, check set Q38).
            if re.search(r'тэнхимийн\s+багш', query.casefold()):
                teachers = [room for room in matches if 'багш нарын өрөө' in (room.purpose or '').casefold()]
                if teachers:
                    return reply('; '.join(room.department + 'ийн багш нарын өрөө: ' + room.name + ' тоот, '
                                           + floor_text(room.floor) for room in teachers) + '.',
                                 'rooms', 'reception_department_rooms')
            return reply('Тэнхимд хамаарах бүртгэлтэй өрөө: ' + '; '.join(
                room.name + ' (' + floor_text(room.floor) + '; ' + (room.purpose or 'зориулалт дутуу') + ')'
                for room in matches) + '. Тэнхимийн ганц төв байр гэж батлахгүй.', 'rooms', 'reception_department_rooms')
        if intent == 'teacher_subjects':
            person = self._staff_named(value)
            if person is None:
                return missing('reception_teacher_not_found')
            taught = {}
            for lesson in self.tables.timetable:
                if _key(lesson.teacher) == _key(person.name) and lesson.subject:
                    taught.setdefault(lesson.subject, []).append(lesson.group)
            if not taught and self.tables.timetable_complete and not any(
                    _key(lesson.teacher) == _key(person.name) for lesson in self.tables.timetable):
                # 11/28 sweep: the director, an accountant … — who the person is, not a bare «олдсонгүй».
                return reply(person.name + ' — ' + (self._role_text(person) or 'сургуулийн ажилтан')
                             + '. Хичээлийн хуваарьт энэ хүний заадаг хичээл бүртгэгдээгүй.' + self._workplace(person)
                             + (' Сургуулийн имэйл: ' + person.email + '.' if person.email else ''),
                             'staff', 'reception_teacher_no_subjects')
            if not taught:
                return missing('reception_timetable_incomplete' if not self.tables.timetable_complete else 'reception_lookup_missing')
            def groups_of(groups):
                groups = sorted(set(groups))
                return ', '.join(groups[:8]) + (', …' if len(groups) > 8 else '')
            subjects = ['%s (%s)' % (subject, groups_of(groups)) for subject, groups in sorted(taught.items())]
            # 12/24: five were shown of seven; «ямар хичээл заадаг вэ» asks for all of them.
            shown = '; '.join(subjects[:12]) + (' гэх мэт ' + str(len(subjects)) + ' хичээл' if len(subjects) > 12 else '')
            return reply(person.name + ' — бүртгэсэн хуваарьт заадаг хичээл: ' + shown
                         + '. Хуваарь өөрчлөгдсөн байж болно.', 'timetable', 'reception_teacher_subjects')
        if intent.startswith('teacher_'):
            person = next((person for person in self.tables.staff if _key(person.name) == _key(value)), None)
            if person is None and isinstance(value, str):
                # 12/21: «Ш.Оюунчимэгийн», «М.Солонгогийн», «Т.Оюунжаргалийн» — the name with its genitive, either vowel.
                for ending in ('гийн', 'ийн', 'ын', 'ний', 'ны', 'н'):
                    if _key(value).endswith(ending):
                        person = next((person for person in self.tables.staff
                                       if _key(person.name) == _key(value)[:-len(ending)]), None)
                        if person is not None:
                            break
            if person is None and intent == 'teacher_room' and self._subject_teachers(value):
                # «Англи хэлний багшийн өрөө хаана вэ?» names a subject, not a teacher (round 19).
                return reply(self._subject_rooms(value), 'staff', 'reception_subject_teacher_rooms')
            if person is None:
                return missing('reception_teacher_not_found')
            if intent == 'teacher_now':
                result = self._answer_legacy(value + ' багш хаана вэ?', now=now)
                result['query'] = query
                if result.get('reason_code') == 'reception_teacher_schedule':
                    return result
                if result['answer']:
                    first, _, rest = result['answer'].partition('\n')
                    plain = self._now_sentence(person, now) if first.startswith('Хуваарийн дагуу') else None
                    if plain:
                        # 11/30: «Хуваариар бол (даваа 10:48): хичээлтэй.» said neither which class nor where.
                        result['answer'] = plain + ('\n' + rest if rest else '')
                    else:
                        # Avoid "Хуваариар бол Хуваарийн дагуу …" (same qualifier twice).
                        result['answer'] = 'Хуваариар бол ' + re.sub(r'^Хуваарийн дагуу\s*', '', result['answer'])
                return result
            if intent == 'teacher_meet':
                text = person.name + ' — ' + (person.role or 'ажилтан') + '.' + self._workplace(person)
                schedule = self._teacher_schedule(person, now) if self.complete else None
                if schedule and re.search(r'одоо|өрөөндөө|байгаа юу|байна уу', query, flags=re.I):
                    plain = self._now_sentence(person, now)
                    if plain:
                        text = person.name + ' — ' + (person.role or 'ажилтан') + '. ' + plain + self._workplace(person)
                # Staff who teach no lesson: the timetable says nothing about them («хичээлгүй (чөлөөтэй)» read as
                # available, 11/26).
                teaches = any(_key(lesson.teacher) == _key(person.name) for lesson in self.tables.timetable)
                status = (None if schedule or (self.complete and not teaches)
                          else self._answer_legacy(value + ' багш хаана вэ?', now=now))
                if schedule:
                    # A day list ends its own lines; the sentences after it start on a new line.
                    text += ' ' + schedule + ('\n' if '\n' in schedule else '')
                elif self.complete and not teaches:
                    # 11/26 (7): «захирал одоо өрөөндөө байгаа юу» — what the school's working hours say about now.
                    when = self._hours_at((None, 'now', False), now, self.tables.school_hours)
                    text += (' ' + when) if when else ''
                elif isinstance(status, dict) and status.get('answer'):
                    # Only what the timetable says; the card ends with its own sentence about presence.
                    said = [part for part in re.split(r'(?<=[.!?])\s+', re.sub(r'^Хуваарийн дагуу\s*', '', status['answer']))
                            if not re.search(r'мэдэх боломжгүй|батлахгүй', part)]
                    if said:
                        text += ' Хуваариар бол ' + ' '.join(said)
                if _recorded(person.office_hours):
                    text += ' Бүртгэсэн уулзах цаг: ' + person.office_hours + '.'
                else:
                    # Meeting hours and presence are not recorded: never confirm them.
                    text += ' Уулзах цаг хүснэгтэд бүртгэгдээгүй тул өрөөндөө байгааг батлахгүй.'
                if person.email:
                    text += ' Уулзах цагаа сургуулийн имэйлээр тохирно уу: ' + person.email + '.'
                text = re.sub(r'\n +', '\n', text)
                made = reply(text, 'staff', 'reception_teacher_meet')
                if schedule and isinstance(made.get('reception'), dict):
                    made['reception']['schedule_shown'] = True     # no second line about today (_completed)
                return made
            if intent == 'teacher_work_hours':
                # The person's own hours when recorded, else the school's confirmed working hours, said as the school's.
                if _recorded(person.office_hours):
                    return reply(person.name + ' — бүртгэсэн уулзах цаг: ' + person.office_hours + '.' + self._workplace(person),
                                 'staff', 'reception_teacher_hours')
                if not self.tables.school_hours:
                    return missing('reception_hours_unknown')
                return reply(person.name + ' — ' + (re.sub(r'\s*\(.*?\)\s*$', '', self._role_text(person) or '') or 'ажилтан')
                             + '. Тусдаа ажлын цаг бүртгэгдээгүй; сургуулийн ажлын цаг ' + self.tables.school_hours + '.' + self._workplace(person),
                             'staff', 'reception_teacher_work_hours')
            if intent == 'teacher_hours':
                if not _recorded(person.office_hours):
                    return missing('reception_hours_unknown')
                return reply(person.name + ' — бүртгэсэн уулзах цаг: ' + person.office_hours
                             + '. Тэр цагт ирсэн эсэх, байршлыг батлахгүй.', 'staff', 'reception_teacher_hours')
            if intent == 'teacher_email':
                if not person.email:
                    # 11/28 sweep: which person, and where to find them, with the note that no e-mail is recorded.
                    noted = missing('reception_email_unknown')
                    noted['note_kept'] = True       # answer_presentation keeps this note instead of its stock sentence
                    noted['message'] = (person.name + ' — сургуулийн имэйл бүртгэгдээгүй.' + self._workplace(person)).strip()
                    return noted
                return reply(person.name + ' — сургуулийн имэйл: ' + person.email + '.' + self._workplace(person),
                             'staff', 'reception_teacher_email')
            room = next((room for room in self.tables.rooms if _key(room.name) == _key(person.room)), None)
            if not person.room or room is None:
                # 11/25 (sweep of every teacher): who the person is, that the office room is not recorded, and the
                # department's teachers' room as the department's; the e-mail and today's lessons follow.
                text = person.name + ' — ' + (person.role or 'ажилтан') + '. Ажлын өрөө нь бүртгэлд алга.'
                unit = re.sub(r'\s*тэнхим\w*$', '', person.department or '', flags=re.I).strip()
                shared = next((row for row in (self._department_rooms(unit) if unit else ())
                               if 'багш нарын өрөө' in (row.purpose or '').casefold()), None)
                if shared is not None:
                    text += (' Тэнхимийн багш нарын өрөө: ' + shared.name + ' тоот, ' + floor_text(shared.floor)
                             + '.')
                return reply(text, 'staff', 'reception_teacher_office_unrecorded')
            return reply(person.name + ' — бүртгэлд заасан ажлын өрөө: ' + room.name + ', '
                         + floor_text(room.floor) + '. Одоо тэнд байгааг батлахгүй.', 'staff', 'reception_teacher_office')
        if intent == 'class_teacher_room':
            group, person, reason = self._class_teacher_of(value)
            if reason:
                return missing(reason)
            room = self._room_of(person)
            if room is None:
                return missing('reception_room_unknown')
            return reply(group.group + ' — бүртгэлд заасан ангийн багш: ' + group.teacher + '; ажлын өрөө: ' + room.name
                         + ', ' + floor_text(room.floor) + '. Одоо тэнд байгааг батлахгүй.', 'classes',
                         'reception_class_teacher_room')
        if intent == 'class_teacher_email':
            group, person, reason = self._class_teacher_of(value)
            if reason:
                return missing(reason)
            if person is None or not person.email:
                return missing('reception_email_unknown')
            return reply(group.group + ' — бүртгэлд заасан ангийн багш: ' + group.teacher + '; сургуулийн имэйл: '
                         + person.email + '.' + self._workplace(person), 'classes', 'reception_class_teacher_email')
        if intent == 'class_day':
            name, day = value
            group = next((group for group in self.tables.classes if _key(group.group) == _key(name)), None)
            if group is None:
                return missing()
            label, lead = None, ''
            if _key(day) not in _RELATIVE_DAYS:
                lead = self._weekday_lead(day, now)
                if lead:
                    lead += ('\nДууссан' if now.date() > self.tables.term_end else '\nЭнэ') + ' улирлын хуваариар: '
            else:
                # «КУ-2 анги маргааш хэдэн цагт хичээлтэй вэ?» (round 8): the date decides the weekday;
                # a date outside the term or on a recorded holiday has no timetable.
                target, reason = self._relative_day(day, now)
                if target is None:
                    return missing(reason)
                if reason == 'reception_holiday':
                    return reply(group.group + ' — ' + _key(day) + ' нь бүртгэсэн амралтын өдөр; хуваарьт хичээл байхгүй.',
                                 'timetable', 'reception_holiday')
                if reason:
                    return missing(reason)
                label = _key(day) + ' (' + _MN_DAYS[target.weekday()] + ' гараг)'
                day = _MN_DAYS[target.weekday()]
            weekday = _DAY_LOOKUP[_key(day)]
            lessons = sorted((lesson for lesson in self.tables.timetable if _key(lesson.group) == _key(group.group)
                              and lesson.day == _DAYS[weekday]), key=lambda lesson: lesson.interval[0])
            if not lessons and not self.tables.timetable_complete:
                return missing('reception_timetable_incomplete')
            # A joint lesson is stored once per teacher/room; each time once, with its subject (11/23, check set Q36:
            # «… хэдэн цагаас хичээлтэй вэ?» needs the subject too, and the first lesson's start comes first).
            by_time = {}
            for lesson in lessons:
                by_time.setdefault(lesson.time, []).append(lesson)
            slots = []
            for time_text, items in by_time.items():
                subjects = ', '.join(dict.fromkeys(item.subject for item in items if item.subject))
                rooms = ', '.join(dict.fromkeys(item.room for item in items if item.room))
                slots.append(time_text + (' ' + subjects if subjects else '') + (' (' + rooms + ' тоот)' if rooms else ''))
            period = (' Хуваарийн хугацаа: ' + self.tables.term_start.isoformat() + ' – '
                      + self.tables.term_end.isoformat() + '.') if self.tables.term_start and self.tables.term_end and not lead else ''
            when = label or (_MN_DAYS[weekday] + ' гарагт')
            if not slots:
                return reply(lead + group.group + ' анги ' + when + ' хуваарьт хичээлгүй.' + period
                             + ' Хуваарь өөрчлөгдсөн байж болно.', 'timetable', 'reception_class_day')
            return reply(lead + group.group + ' анги ' + when + ' ' + _clock(lessons[0].interval[0]) + '-аас хичээлтэй: '
                         + '; '.join(slots) + '.' + period
                         + ' Хуваарь өөрчлөгдсөн байж болно; бодит байршлыг батлахгүй.', 'timetable', 'reception_class_day')
        if intent == 'class_now':
            group = self._group_named(value)
            if group is None:
                return missing()
            if not isinstance(now, datetime):
                return missing('reception_date_required')
            reason = self._calendar_reason(now)
            if reason == 'reception_holiday':
                return reply(group.group + ' анги — өнөөдөр бүртгэсэн амралтын өдөр; хуваарьт хичээл байхгүй.', 'timetable',
                             'reception_holiday')
            if reason:
                return missing(reason)
            weekday, minute = now.weekday(), now.hour * 60 + now.minute
            lessons = sorted((lesson for lesson in self.tables.timetable if _key(lesson.group) == _key(group.group)
                              and lesson.day == _DAYS[weekday]), key=lambda lesson: lesson.interval[0])
            if not lessons and not self.tables.timetable_complete:
                return missing('reception_timetable_incomplete')

            def slot(items):
                # A joint lesson is stored once per teacher and room: one time, its subjects and rooms once.
                subjects = ', '.join(dict.fromkeys(item.subject for item in items if item.subject))
                rooms = ', '.join(dict.fromkeys(item.room for item in items if item.room))
                return items[0].time + (' ' + subjects if subjects else '') + (' (' + rooms + ' тоот)' if rooms else '')
            current = [lesson for lesson in lessons if lesson.interval[0] <= minute < lesson.interval[1]]
            later = [lesson for lesson in lessons if lesson.interval[0] > minute]
            following = [lesson for lesson in later if lesson.interval[0] == later[0].interval[0]] if later else []
            when = 'одоо (' + _MN_DAYS[weekday] + ' ' + now.strftime('%H:%M') + ')'
            if current:
                text = group.group + ' анги ' + when + ' хуваариар: ' + slot(current)
            elif lessons:
                text = group.group + ' анги ' + when + ' хуваариар хичээлгүй'
            else:
                text = group.group + ' анги өнөөдөр (' + _MN_DAYS[weekday] + ') хуваарьт хичээлгүй'
            if following:
                text += '. Дараагийн хичээл: ' + slot(following)
            elif lessons and not current:
                text += '; өнөөдрийн хичээл ' + _clock(max(lesson.interval[1] for lesson in lessons)) + '-д дууссан'
            if not current and not following:
                # «дараагийн хичээл» after the last lesson of the day: the first one of the next day with lessons (12/24).
                day = self._next_school_day(now.date(), now)
                ahead = sorted((lesson for lesson in self.tables.timetable if day is not None and _key(lesson.group) == _key(group.group)
                                and lesson.day == _DAYS[day.weekday()]), key=lambda lesson: lesson.interval[0])
                if ahead:
                    first = [lesson for lesson in ahead if lesson.interval[0] == ahead[0].interval[0]]
                    text += '. Дараагийн хичээл: ' + _MN_DAYS[day.weekday()] + ' гараг (' + day.strftime('%m/%d') + ') ' + slot(first)
            return reply(text + '. Хуваарь өөрчлөгдсөн байж болно; бодит байршлыг батлахгүй.', 'timetable',
                         'reception_class_now')
        if intent == 'timetable_where':
            if not self.tables.timetable:
                return missing('reception_timetable_incomplete')
            example = sorted(group.group for group in self.tables.classes)[:1]
            return reply('Ангийн хичээлийн хуваарийг энд харуулна: ангийн кодоо хэлнэ үү'
                         + (', жишээ нь «' + example[0] + ' анги маргааш хэдэн цагт хичээлтэй вэ?»' if example else '')
                         + '. Хуваарь өөрчлөгдсөн байж болно.', 'timetable', 'reception_timetable_where')
        if intent == 'bell_period':
            if not self.tables.timetable or not self.tables.timetable_complete:
                return missing('reception_timetable_incomplete')
            _, slots, common = self._common_slots()
            number = {'нэг': 1, 'хоёр': 2, 'гурав': 3, 'дөрөв': 4, 'тав': 5}.get(value.casefold()) or int(value)
            if not 1 <= number <= len(common):
                return missing('reception_lookup_missing')
            return reply('Ресепшний хуваарийн хүснэгтээр ' + str(number) + '-р цаг ' + common[number - 1]
                         + '. Анги, өдөр бүрийн хуваарь өөр байж болно; тухайн ангийн хуваарийг асууж болно.',
                         'timetable', 'reception_bell_period')
        if intent == 'bell_schedule':
            lessons = list(self.tables.timetable)
            if not lessons or not self.tables.timetable_complete:
                return missing('reception_timetable_incomplete')
            _, slots, common = self._common_slots()
            return reply('Ресепшний хуваарийн хүснэгтээр хичээл ' + _clock(min(start for start, _ in slots.values()))
                         + '-д эхэлж, хамгийн оройдоо ' + _clock(max(end for _, end in slots.values())) + '-д дуусна.'
                         + (' Ихэвчлэн: ' + ', '.join(common) + '.' if common else '')
                         + ' Анги, өдөр бүрийн хуваарь өөр; тухайн ангийн өдрийн хуваарийг асууж болно.',
                         'timetable', 'reception_bell_schedule')
        if intent == 'lunch_break':
            if not self.tables.timetable or not self.tables.timetable_complete:
                return missing('reception_timetable_incomplete')
            _, slots, common = self._common_slots()
            gaps = self._slot_gaps(slots, common)
            longest = max(gaps, default=None)
            # One break of 20 minutes or more, longer than every other one; a single gap or equal gaps name none.
            if (longest is None or len(gaps) < 2 or longest[0] < 20
                    or sum(gap == longest[0] for gap, _, _ in gaps) != 1):
                return missing('reception_lookup_missing')
            gap, earlier, later = longest
            start, end = slots[earlier][1], slots[later][0]
            # Some classes have a joined lesson through the break: «ихэнх анги», never «бүх анги».
            through = any(lesson.interval[0] < end and lesson.interval[1] > start for lesson in self.tables.timetable)
            return reply('Ресепшний хуваарийн хүснэгтээр ' + ('ихэнх анги ' if through else 'хичээлийн өдрийн завсарлага ')
                         + _clock(start) + '–' + _clock(end)
                         + (' хооронд хичээлгүй (өдрийн завсарлага, ' if through else ' (') + str(gap)
                         + ' минут). Албадын цайны цаг хүснэгтэд бүртгэгдээгүй.', 'timetable', 'reception_lunch_break')
        if intent == 'lesson_length':
            if not self.tables.timetable or not self.tables.timetable_complete:
                return missing('reception_timetable_incomplete')
            usual, slots, common = self._common_slots()
            if not common:
                return missing('reception_lookup_missing')
            gaps = self._slot_gaps(slots, common)
            if _key(value).startswith('завсарлага') and not gaps:
                return missing('reception_lookup_missing')
            short = Counter(gap for gap, _, _ in gaps).most_common(1)[0][0] if gaps else None
            long = [(gap, earlier, later) for gap, earlier, later in gaps if short is not None and gap > short]
            text = 'Ресепшний хуваарийн хүснэгтээр нэг хичээл ихэвчлэн ' + str(usual) + ' минут'
            if short is not None:
                text += ', хичээлийн хооронд ' + str(short) + ' минутын завсарлагатай'
            for gap, earlier, later in long[:1]:
                text += '; ' + _clock(slots[earlier][1]) + '–' + _clock(slots[later][0]) + ' хооронд ' + str(gap) + ' минут'
            return reply(text + ' (' + ', '.join(common) + ').', 'timetable', 'reception_lesson_length')
        if intent in ('term_calendar', 'school_day_end', 'school_open', 'day_start', 'class_at', 'time_classes', 'now_classes'):
            return self._school_time_reply(query, intent, value, now, reply, missing)
        if intent == 'term_break':
            if not (self.tables.calendar_bound and self.tables.term_start and self.tables.term_end):
                return missing('reception_calendar_unknown')
            # The break's own dates are not recorded; only this term's end is (review, round 14).
            return reply('Ресепшний хуанлид амралтын хугацаа бүртгэгдээгүй; энэ улирлын хичээл '
                         + self.tables.term_end.isoformat() + '-нд ' + ('дууссан' if isinstance(now, datetime)
                                                                         and now.date() > self.tables.term_end else 'дуусна')
                         + '. Амралтын яг хугацааг сургалтын албанаас тодруулна уу.',
                         'timetable', 'reception_term_break')
        if intent == 'weekday_lessons':
            if not self.tables.timetable:
                return self._answer_legacy(query, now=now)   # not claimed (recognizes)
            weekday = _DAY_LOOKUP[_key(value)]
            # The coming such day after the term's end: that day has no lessons, whatever the term's timetable says (12/25).
            lead = self._weekday_lead(value, now)
            if lead:
                count = len({lesson.group for lesson in self.tables.timetable if lesson.day == _DAYS[weekday]})
                return reply('Үгүй. ' + lead + ('' if not count else ' ' + ('Дууссан' if now.date() > self.tables.term_end else 'Энэ')
                             + ' улиралд ' + _MN_DAYS[weekday] + ' гарагт ' + str(count) + ' анги хичээлтэй ' + ('байсан.' if now.date() > self.tables.term_end else 'байдаг.')),
                             'timetable', 'reception_outside_term')
            # Outside the term the stored timetable does not apply, as for «Өнөөдөр хичээлтэй юу?» (review).
            if self._calendar_known() and isinstance(now, datetime) and self._calendar_reason(now) == 'reception_outside_term':
                return reply('Одоо хичээлийн улирлаас гадуур (' + self.tables.term_start.isoformat() + ' – '
                             + self.tables.term_end.isoformat() + ').', 'timetable', 'reception_outside_term')
            groups = {lesson.group for lesson in self.tables.timetable if lesson.day == _DAYS[weekday]}
            day = _MN_DAYS[weekday].capitalize() + ' гарагт'
            if not groups:
                if not self.tables.timetable_complete:
                    return missing('reception_timetable_incomplete')
                return reply('Үгүй. ' + day + ' бүртгэсэн хуваарьт хичээл байхгүй.', 'timetable', 'reception_weekday_no_lessons')
            return reply('Тийм. ' + day + ' бүртгэсэн хуваарьт ' + str(len(groups)) + ' анги хичээлтэй. Амралт, баярын '
                         'өдөр өөр байж болно.', 'timetable', 'reception_weekday_lessons')
        if intent == 'week_holidays':
            if not self._calendar_known():
                return self._answer_legacy(query, now=now)   # not claimed (recognizes)
            if not isinstance(now, datetime):
                return missing('reception_date_required')
            monday = now.date() - timedelta(days=now.weekday())
            week = [monday + timedelta(days=offset) for offset in range(7)]
            span = week[0].strftime('%m/%d') + '–' + week[-1].strftime('%m/%d')

            def named(days):
                return ', '.join(_MN_DAYS[day.weekday()] + ' (' + day.strftime('%m/%d') + ')' for day in days)
            outside = [day for day in week if not self.tables.term_start <= day <= self.tables.term_end]
            if len(outside) == len(week):
                return reply('Энэ долоо хоног (' + span + ') хичээлийн улирлаас гадуур (' + self.tables.term_start.isoformat()
                             + ' – ' + self.tables.term_end.isoformat() + ').', 'timetable', 'reception_outside_term')
            found = [day for day in week if day in self.tables.holidays]
            text = ('Энэ долоо хоногт (' + span + ') бүртгэсэн амралтын өдөр: ' + named(found) + '.' if found
                    else 'Энэ долоо хоногт (' + span + ') хуанлид бүртгэсэн амралтын өдөр байхгүй.')
            if outside:
                text += ' Хичээлийн улирлаас гадуур: ' + named(outside) + '.'
            return reply(text, 'timetable', 'reception_week_holidays')
        if intent == 'term_dates':
            if not (self.tables.calendar_bound and self.tables.term_start and self.tables.term_end):
                return missing('reception_calendar_unknown')
            if self.tables.term_start.month < 8 and re.search(r'(?<!\w)(?:намрын|1-р|нэгдүгээр)\s+улир', _key(query)):
                return missing('reception_calendar_unknown')
            of_year = re.search(r'(20\d\d)\s*[-–—]\s*20\d\d\s+оны', str(query))
            if of_year and (int(of_year.group(1)) != self.tables.term_start.year or self.tables.term_start.month < 8):
                return missing('reception_calendar_unknown')
            if isinstance(now, datetime) and now.date() > self.tables.term_end and re.search(r'эхл|эхэлнэ|эхэлдэг', _key(value)) and not of_year \
                    and not re.search(r'(?<!\w)(?:намрын|1-р|нэгдүгээр)\s+улир', _key(query)):
                # Asked after the term («хичээл хэдний өдөр эхлэх вэ» on 2 January) it is the next one: the past term's days were no answer.
                return reply('Ресепшний хуанлид дараагийн улирлын огноо бүртгэгдээгүй; энэ улирлын хичээл ' + self.tables.term_end.isoformat()
                             + '-нд дууссан. Яг хугацааг тодруулах газар: ' + self._training_office_text() + '.', 'timetable', 'reception_term_break')
            return reply('Ресепшний хуваарийн хүснэгтэд бүртгэсэн энэ улирлын хугацаа: '
                         + self.tables.term_start.isoformat() + '-оос ' + self.tables.term_end.isoformat()
                         + ' хүртэл. Шалгалт, амралтын өдрийг сургалтын албанаас тодруулна уу.',
                         'timetable', 'reception_term_dates')
        if intent in {'class_room', 'class_teacher'}:
            group = next((group for group in self.tables.classes if _key(group.group) == _key(value)), None)
            if group is None or intent == 'class_teacher' and not group.teacher:
                return missing()
            if intent == 'class_teacher':
                return reply(group.group + ' — бүртгэлд заасан ангийн багш: ' + group.teacher + '.', 'classes', 'reception_class_teacher')
            return reply(group.group + ' — бүртгэсэн үндсэн өрөө: ' + group.room
                         + '. Тухайн хичээлийн өрөө хуваариар өөр байж болно.', 'classes', 'reception_class_room')
        if intent == 'course_today':
            reason = self._calendar_reason(now)
            if reason:
                return missing(reason)
            if not isinstance(now, datetime):
                return missing('reception_date_required')
            if not self.tables.timetable_complete:
                return missing('reception_timetable_incomplete')
            groups = {_key(group.group) for group in self.tables.classes if group.course == value}
            if not groups:
                return missing()
            lessons = [lesson for lesson in self.tables.timetable if _key(lesson.group) in groups
                       and lesson.day == _DAYS[now.weekday()]]
            # A joint lesson is stored once per teacher/room; list each slot once. One line per class (11/23 (2):
            # 25 «ЦИ-2: 08:00-09:30; КУ-2: 08:00-09:30; …» pairs in one line could not be read at the desk).
            if not lessons:
                # Plain words here too (code review 11/23 (2)).
                return reply(now.strftime('%Y-%m-%d') + '-нд ' + value + '-р курсын хуваарьт хичээл алга.',
                             'timetable', 'reception_course_timetable')
            times = {}
            for lesson in lessons:
                times.setdefault(lesson.group, [])
                if lesson.time not in times[lesson.group]:
                    times[lesson.group].append(lesson.time)
            return reply(now.strftime('%Y-%m-%d') + '-ны хуваарь:\n'
                         + '\n'.join(group + ': ' + ', '.join(slots) for group, slots in times.items())
                         + '\nЯг одоо хаана байгааг мэдэх боломжгүй.', 'timetable', 'reception_course_timetable')
        return None

    def _answer_legacy(self, query, *, now=None):
        if not self.enabled:
            return None
        room, teacher = self._match(query)
        if not room and not teacher:
            return None
        if self.error or self.tables is None:
            return self._result(query, None, 'reception_data_unavailable')
        prefix = '[FAKE / ЗОХИОМОЛ ЖИШЭЭ] ' if self.tables.is_fake else ''
        if room:
            matches = [row for row in self.tables.rooms if _key(row.name) == _key(room[1])]
            if len(matches) != 1:
                # «Захирлын өрөө хаана вэ?» names a post, not a room: its holder's recorded room (round 5).
                person = self._post_holder(room[1])
                place = self._room_of(person)
                if place is None:
                    return self._result(query, None, 'reception_room_not_found')
                return self._result(query, prefix + self._post_room(person), 'reception_role_room', source_table='staff')
            row = matches[0]
            return self._result(query, prefix + row.name + ' тоот өрөө ' + floor_text(row.floor) + 'т байрладаг'
                + (' (' + row.purpose + ')' if row.purpose and _key(row.purpose) != 'анги' else '') + '.',
                'reception_room_lookup', source_table='rooms')
        person = next((row for row in self.tables.staff if _key(row.name) == _key(teacher[1])), None)
        if person is None:
            return self._result(query, None, 'reception_teacher_not_found')
        day, moment = teacher[2], teacher[3]
        if day and moment:
            try:
                minute = _minutes(moment)
            except ReceptionDataError:
                return self._result(query, None, 'reception_invalid_time')
            weekday = _DAY_LOOKUP[_key(day)]
        elif isinstance(now, datetime):
            weekday, minute = now.weekday(), now.hour * 60 + now.minute
            moment = now.strftime('%H:%M')
        else:
            return self._result(query, None, 'reception_time_required')
        if self.tables.calendar_bound and day and moment:
            if not isinstance(now, datetime) or weekday != now.weekday():
                return self._result(query, None, 'reception_date_required')
        calendar_reason = self._calendar_reason(now)
        window = self._school_window()
        closed = (calendar_reason is None and isinstance(now, datetime)
                  and (now.weekday() >= 5 or window is not None and not window[0] <= minute < window[1]))
        # Part of the complete answers (config ``complete_answers``): switched off, the short status stays.
        if self.complete and (calendar_reason == 'reception_holiday' or closed) and not (day and moment):
            # «Соронзонболд багш хаана байна?» on a holiday, a weekend or outside the school day: the office and the
            # timetable of the day a visitor can come, not «the timetable does not apply» or «free» alone (11/26).
            schedule = self._teacher_schedule(person, now)
            if schedule:
                return self._schedule_reply(query, person, schedule, prefix)
        if calendar_reason:
            return self._result(query, None, calendar_reason)
        own_lessons = [lesson for lesson in self.tables.timetable if _key(lesson.teacher) == _key(person.name)]
        active = any(lesson.day == _DAYS[weekday] and lesson.interval[0] <= minute < lesson.interval[1]
                     for lesson in own_lessons)
        if not active and not self.tables.timetable_complete:
            return self._result(query, None, 'reception_timetable_incomplete')
        # Deliberately exclude staff.room, classroom, group and lesson room from
        # every teacher response. Office hours do not prove presence either.
        status = 'in_class' if active else 'free'
        answer = prefix + 'Хуваарийн дагуу (' + _MN_DAYS[weekday] + ' ' + moment + '): '
        answer += ('хичээлтэй' if active else 'хичээлгүй (чөлөөтэй)') + '.'
        answer += ' Бодит байршлыг батлахгүй.'
        return self._result(query, answer, 'reception_teacher_timetable', source_table='timetable',
            timetable_status=status, weekday=_DAYS[weekday], time=moment)
