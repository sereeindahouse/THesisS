"""A language model reads what a visitor means; it never writes an answer (2026-12-27).

The user, 12/27: hand-written rules know only the wordings they were written for, and nobody knows how the next visitor will
ask. In fresh trial talks the rules alone gave a useful reply to 48 % and, after two more days of rules, 55 % of the messages
(papers/90). So the model stands *before* the search: it gets the message and the last few turns, and gives back whole
questions in plain Mongolian (or the number of a question the school's stored answers already know). Those questions then go
through the same tables, stored answers, page search and guards as a typed question. Nothing the model writes is shown as
information: the page shows its reading as «Ингэж ойлголоо: …» and the reply in the school's own words.

What leaves this computer: the message, up to four earlier turns with the start of their answers, and the list of stored questions.
Not sent at all, in Cyrillic or Latin letters: messages about self-harm or abuse, health and other sensitive subjects, passwords,
and requests for somebody's own marks or record. Phone numbers, e-mails, register numbers, the names of staff (``Names``) and a
name the visitor gives are replaced first; the staff names come back afterwards on this computer. Without a staff list nothing
is sent.

What comes back is checked before it is used (``checked``): no class, year, grade or person that nobody has said, none that was
said left out, and the same kind of question (who, when, how much, where).

Since 12/28 the list also holds the questions the school's tables answer (table_questions.py), and the model names two more things for a
question no text answers: up to two listed questions that would still help (``near``) and the office that handles the matter
(``office``, from config/referral.json), so «олдсонгүй» comes with the right door and without questions about something else.

When the model is off, slow, out of its free daily share or says something that does not fit, ``read`` gives None and the
rules' own reply stands.
"""
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
import http.client
import json
from pathlib import Path
import re
import sys
import threading
import time
import urllib.error
import urllib.request

from latin_query import one_letter_off
import latin_words
from near_answer import _asks
from question_log import mask, sensitive_topics
from question_router import credential_value_request, personal_record_request
from talk_memory import _held, _keys, _nouns

CONFIG_PATH = 'config/question-reader.json'
CREDENTIALS = 'runtime/gemini-credentials.dpapi'
HOST = 'https://generativelanguage.googleapis.com/v1beta/models/'
MODEL = re.compile(r'[a-z0-9][a-z0-9.-]{2,60}')
KINDS = ('question', 'about_answer', 'chat', 'unclear')
# What a message about the shown answer asks for, said in words talk_memory.act_of reads.
ACTS = dict(full='Бүтнээр нь харуул', next='Цааш нь', again='Дахиад хэлээч', short='Товчхон хэл', source='Хаанаас авсан бэ',
            sure='Тийм үү', first='Эхний асуулт руугаа буцъя')
# What a message that asks nothing of the school is (12/31): small_talk.py holds the sentence each gets; the model writes none.
CHATS = ('hello', 'thanks', 'bye', 'wish', 'wait', 'praise', 'complaint', 'robot', 'abilities', 'language', 'person', 'outside')
TURNS, ANSWER_CHARS, EARLIER_CHARS, QUESTIONS, QUESTION_CHARS, HINT_CHARS, NEAR, MORE = 4, 700, 160, 4, 220, 140, 2, 2

GUIDE = '''You read messages that visitors type to the information desk of a Mongolian engineering college (ШМТК, «Шинэ Монгол технологийн коллеж», a kosen). You never answer them. You only say which question the visitor means, so that a search in the school's own texts can answer it.

Visitors are pupils, parents and students. They write short, with typing mistakes, slang, without vowels, in Latin letters (tulbur = төлбөр, hed ve = хэд вэ, bgaa = байгаа, 1r kurs = 1-р курс, ordog = ордог, IT / айти / программ хангамж = компьютерын ухаан), and they leave out what was already said in the talk.

Give back JSON:
- kind: "question" when something about the school is asked, also when it is only implied («би 9 төгсөх гэж байгаа» = may I enrol after grade 9); "about_answer" when the visitor wants the assistant's LAST answer itself shown whole, continued, repeated, shortened, its source, or asks «is that so», and names nothing else: going back to an earlier thing of the talk («нөгөө үнэмлэх, хаана очих вэ») is a question; "chat" for greetings, thanks, or talk with nothing asked about the school, for questions about you yourself, and for what is outside the school (weather, a sum, homework, sport), but a question about the school beside such talk is a question («гадаа хүйтэн байна, өнөөдөр хичээл орох уу»); "unclear" when even the talk does not show what is meant.
- act: only for about_answer: full, next, again, short, source, sure, nth (one item of the list just shown; put its number in nth), first (back to the first question of the talk). For chat, what it mostly is: hello (also «I have something to ask»), thanks, bye (also «I will come back later»), wish (a holiday or good luck), wait (a moment, I am looking), praise, complaint (about you), robot (who or what are you, your name), abilities (what can you do), language (which languages), person (wants a live person, nobody answers the phone), outside. Otherwise "none".
- questions: for kind "question" 1 to 4 items, one per thing asked, in the visitor's order. Two things asked in one message are two items, also when you think no text answers one of them: «хаана байдаг вэ, ямар автобусаар очих вэ» is the address and the bus. Never more than the visitor asked: a story, a reason or a worry around the question is no question of its own. A question of the talk that was already replied to, also with «nothing found», is not asked again unless the visitor comes back to it. Each has:
  - text: a short, complete question in correct Cyrillic Mongolian that can be understood without the talk. Keep the kind of question: who stays who, when stays when, how much stays how much, where stays where. Put in the thing the talk is about (programme, person, office, class, exam, Japan …). Keep every condition the visitor gave: grade, year, programme, class, day, amount, level. Keep today, tomorrow, weekday words as they are. «Амралтаараа», «амралтаар» is the holiday between the terms, «амралтын өдөр» is Saturday and Sunday.
  - known: the number of the question in the list KNOWN whose answer would answer exactly this. Look through the whole list, also for other words of the same thing: the stored answers are shown with their start and, after «also:», other questions they answer; the questions without one are answered from the school's tables (offices, rooms, hours, staff, lessons). 0 when none does. Of two that would do, take the one that asks just this, not a longer list with it somewhere inside. The same subject is not enough: «how much is one credit» is not «how much is the yearly fee», «when does the spring term start» is not «when does enrolment start», «sample exams» is not «which subjects are examined», a job in Mongolia is not a job in Japan, a company that wants to take students is not a student who looks for a company.
  - near: only when known is 0: up to 2 numbers of KNOWN whose answers would really help this visitor with this same matter, the better first. An empty list when none does, which is usual: most things people ask are not in the list. A shared word (library, fee, exam, Japan) is no reason, and a general description of the place or the programme is no help with a question about a rule, a price, a date or a permission.
  - office: who at the school handles this matter, by the list OFFICES, as if no text answered it.

Never add a fact, number, name or condition that is neither in the message nor in the talk. Never change what is asked into something easier. «Энд» is this school or Mongolia, «тэнд» the other place of the talk. Remember from the talk who the visitor is (a parent, a company, a graduate, somebody who looks for a job here, somebody from abroad) and say it in the question when the answer hangs on it («Манай компани … оюутныг дадлагад авч болох уу?», «Гадаад иргэн …»). If the visitor corrects the assistant («үгүй ээ, би … гэж асуусан»), ask what the visitor meant. If the visitor doubts or complains, ask the earlier question again in better words. A question that has a new subject of its own must not be mixed with the subject before it. People are written as marks such as Хүн1: keep the mark («Хүн1 багшийн өрөө хаана вэ?»).

The school's tables also answer questions such as: «Хүн1 багш хаана суудаг вэ?», «Хүн1 багшийн имэйл юу вэ?», «Хүн1 багш ямар хичээл заадаг вэ?», «Хүн1 багш мягмар гарагт хэдэн цагт хичээлтэй вэ?», «КУ-2 ангийн багш хэн бэ?», «КУ-2 анги даваа гарагт ямар хичээлтэй вэ?», «КУ-2 ангийн эхний цаг хэдэн цагт эхэлдэг вэ?», «604 тоотод юу байдаг вэ?». Classes are written with a code: МИ mechanical, ЦИ electrical, БИ civil, ХИ chemical, КУ computer science, then the year 1-5.
Rules it can tell: «Оюутныг ямар журмаар үнэлдэг вэ?», «A дүн хэдэн оноо вэ?», «Голч оноог яаж боддог вэ?», «Хичээлд унавал яах вэ?», «Элсэлтийн журмыг харуулаач».

Examples:
talk: «сургалтын төлбөр хэд вэ» → answered. message: «хувааж болох уу» → question: «Сургалтын төлбөрийг хувааж төлж болох уу?»
talk: «Япон руу дадлагаар явдаг уу» → answered. message: «хэдэн хоног» → question: «Японд хийх дадлага хэдэн хоног үргэлжилдэг вэ?»
talk: «механикийн тэнхимийн эрхлэгч хэн бэ» → Хүн1. message: «өрөө нь» → question: «Хүн1 багшийн өрөө хаана байдаг вэ?»
message: «Do you speak English? What majors do you have?» or «この学校について教えてください» → question, in Mongolian: «Ямар мэргэжлээр суралцах вэ?», «Энэ сургуулийн талаар танилцуулна уу»
message: «manai huu 10 r angi tugsuh gej bga yaj oruulah ve bas tulbur ni» → questions: «10-р анги төгссөн сурагч яаж элсэх вэ?», «Сургалтын төлбөр хэд вэ?»
talk: a long answer. message: «ойлгосонгүй товчхон» → about_answer, short
talk: «дахин шалгалт төлбөртэй юу» → not found. message: «hezee» → question: «Дахин шалгалт хэзээ болдог вэ?»
talk: «химийн анги юу заадаг вэ» → answered. message: «харин компьютерийнх» → question: «Компьютерын ухааны хөтөлбөр юу заадаг вэ?»'''

HIDDEN_NAME = "\n[нэр] in a message is a visitor's own hidden name: leave it out of the questions."

def schema(offices=()):
    """The form of the reply; ``offices``: the codes the model may name."""
    order = ['text', 'known', 'near'] + (['office'] if offices else [])
    one = dict(text=dict(type='STRING'), known=dict(type='INTEGER'), near=dict(type='ARRAY', maxItems=NEAR, items=dict(type='INTEGER')))
    if offices:
        one['office'] = dict(type='STRING', enum=list(offices))
    return dict(type='OBJECT', required=['kind', 'act', 'nth', 'questions'], propertyOrdering=['kind', 'act', 'nth', 'questions'], properties=dict(
        kind=dict(type='STRING', enum=list(KINDS)),
        act=dict(type='STRING', enum=['none', *ACTS, 'nth', *CHATS]),
        nth=dict(type='INTEGER'),
        questions=dict(type='ARRAY', maxItems=QUESTIONS, items=dict(type='OBJECT', required=order, propertyOrdering=order, properties=one))))


@dataclass(frozen=True)
class Asked:
    text: str               # the whole question, in the words the search gets
    known: str = ''         # the id of the listed question it is, when it is one
    near: tuple = ()        # ids of listed questions that would still help, when it is none
    office: str = ''        # the code of the office that handles the matter


@dataclass(frozen=True)
class Reading:
    kind: str
    act: str = ''           # for about_answer: the words that ask for it; for chat: one of CHATS
    questions: tuple = ()
    seconds: float = 0.0


class Names:
    """Staff names out of what is sent, and back into what is read: «Н.Дорж» → «Хүн1» → «Н.Дорж». A given name that two people have
    stays a given name («Дорж» → «Хүн1» → «Дорж»), so the tables ask which of them is meant."""
    _MARK = re.compile(r'(?<!\w)(?:Хүн|хүн)\s?(\d{1,2})(?:\s?-?\s?(?:ийн|ын|н|ийг|ыг|г|т|д|тай|тэй|аас|ээс))?(?!\w)')
    _ENDINGS = (r'(?:(?:г?ийн|ын|ы|н[ыи]й?|г?ийг|ыг|[дт]|нд|г?(?:аас|ээс|оос|өөс|аар|ээр|оор|өөр|аа|ээ|оо|өө)|т[аэо]й|р[уү]{2}|л[уү]{2}|г|н)'
                r'(?:аа|ээ|оо|өө|х(?:ан|эн|он|өн|ны|ний|)?)?)?')
    _LATIN_ENDINGS = ('giin', 'giig', 'gaas', 'gees', 'iin', 'iig', 'tai', 'tei', 'toi', 'aas', 'ees', 'oos', 'aar', 'eer', 'in', 'ig', 'aa', 'ee', 'd', 't', 'g', 'n', '')

    def __init__(self, people=()):
        self.given = {}                     # given name → the full names that have it, the longest given names first
        for name in dict.fromkeys(name.strip() for name in people if name and name.strip()):
            self.given.setdefault(name.split('.')[-1].strip(), []).append(name)
        self.given = dict(sorted(self.given.items(), key=lambda one: -len(one[0])))
        self.marks, self.strangers = [], set()

    def _mark(self, name):
        if name not in self.marks:
            self.marks.append(name)
        return f'Хүн{self.marks.index(name) + 1}'

    def _pattern(self, given):
        return _name_pattern(given, self._ENDINGS)

    def hide(self, text):
        for given, full in self.given.items():
            if given.casefold()[:3] not in text.casefold():
                continue

            def mark(match):
                initial = (match.group(1) or '').casefold()
                if initial:
                    same = [name for name in full if name.casefold().startswith(initial)]
                    return self._mark(same[0]) + (match.group(3) or '') if same else match.group()       # another person of that name: hidden as a stranger's name
                # «АНУ-д», «даваа гарагт», «ямар түвшин», «амгалан орчин»: names that are words as well count beside «багш», the
                # others also in a question about a person.
                word = match.group(2)
                if not match.group(3) and (len(given) < 4 and (word[0].islower() or word[:2].isupper()) or _is_word(given)
                                           or given.casefold() in _ALSO_WORDS and not _OF_A_PERSON.search(match.string.casefold())):
                    return match.group()
                return self._mark(full[0] if len(full) == 1 else given) + (match.group(3) or '')
            text = self._pattern(given).sub(mark, text)
        for stranger in sorted(self.strangers, key=len, reverse=True):
            text = _name_pattern(stranger, self._ENDINGS).sub(lambda match: '[нэр]' + (match.group(3) or ''), text)
        return re.sub(r'(?<![^\W\d_])(?:([A-Za-z])\s?\.\s?)?([A-Za-z]{3,}(?:-[A-Za-z]{3,})?)(?![^\W\d_])(\s+(?:bagsh|bgsh|bags|zahiral|erhleg)\w*)?', self._latin, text)

    def _latin(self, match):
        """«tuvshin bagsh», «Bilguungiin»: a staff name as Latin typing writes it; an everyday word that reads better is no name."""
        typed, best = match.group(2).casefold().replace('-', ''), None
        if re.match(r'\s+san(?:g|d|\W|$)', match.string[match.end():]):
            return match.group()                # «nomin san»: the library
        for ending in self._LATIN_ENDINGS:
            stem = typed[:len(typed) - len(ending)] if ending and typed.endswith(ending) else typed if not ending else ''
            if len(stem) < 3:
                continue
            for given in _by_consonants(tuple(self.given), stem):
                price = latin_words.price(stem, given.casefold().replace('-', ''), 1.6)
                if price <= (1.5 if match.group(3) else 1.0) and (best is None or price < best[0]):
                    best = price, given
        if best is None:
            return match.group()
        common = _everyday().read(typed)
        if not match.group(3) and (len(best[1]) < 4 or _is_word(best[1]) or best[1].casefold() in _ALSO_WORDS and not _OF_A_PERSON.search(match.string.casefold()) or common is not None and common[1] <= best[0]):
            return match.group()
        full = self.given[best[1]]
        return self._mark(full[0] if len(full) == 1 else best[1]) + (match.group(3) or '')

    def meet(self, text):
        """Remember the names the visitor gives, their own or a child's, so that they are hidden wherever they are written again."""
        for pattern, sure in _INTRODUCED:
            for match in pattern.finditer(text):
                for name in re.findall(r'[^\W\d_]+(?:-[^\W\d_]+)?', match.group('name')):
                    if len(name) > 2 and not _NO_NAME.match(name) and (sure or not _common(name)):
                        self.strangers.add(name)

    def show(self, text):
        """The names again, or None when a mark stands for nobody."""
        lost = []

        def name(match):
            number = int(match.group(1))
            if not 1 <= number <= len(self.marks):
                lost.append(number)
                return match.group()
            return self.marks[number - 1]
        text = self._MARK.sub(name, text)
        return None if lost else text


@lru_cache(maxsize=500)
def _name_pattern(given, endings):
    return re.compile(r'(?<!\w)(?:([^\W\d_])\s?\.\s?)?(' + re.escape(given).replace(r'\-', r'[\s-]?') + endings + r')(?!\w)(\s+багш\w*)?', re.I)


# Given names that are ordinary words too, and what makes a message one about a person.
_ALSO_WORDS = frozenset('ану уянга амгалан оргил солонго мишээл болор наран цэцэг гэрэл энх мөнх сүх төмөр алтан эрдэнэ баяр оюун тэнгэр хулан саран номин'.split())
_OF_A_PERSON = re.compile(r'(?<!\w)(?:хэн|гэж|гэдэг|имэйл|мэйл|майл|утас|уулз|өрөө|заадаг|заах|хичээл|суудаг|сууж|эрхлэгч|захирал|hen|gej|gj|gedeg|imeil|email|mail|utas|uulz|uruu|zaadag|suudag|erhleg|zahiral)')


@lru_cache(maxsize=1)
def _everyday():
    return latin_words.Words()


@lru_cache(maxsize=5000)
def _common(word):
    """Whether a word is an everyday one: «Гадаад», «Онлайн», «hudaldaa»; a name after «манай хүү» is none."""
    low = word.casefold()
    if not re.search(r'[a-z]', low):
        return any(low[:cut] in _everyday().common for cut in range(max(3, len(low) - 3), len(low) + 1))
    read = _everyday().read(low)
    return read is not None and read[1] <= 0.6


@lru_cache(maxsize=500)
def _is_word(name):
    return name.casefold() in ('даваа', 'мягмар', 'лхагва', 'пүрэв', 'баасан', 'бямба', 'ням') or name.casefold() in _everyday().common


@lru_cache(maxsize=2000)
def _by_consonants(names, typed):
    keys = set(latin_words._typed_keys(typed))
    return tuple(name for name in names if latin_words._key(name.casefold().replace('-', '')) in keys)


# A name the visitor gives. ``sure``: the words around it say it is a name; otherwise an everyday word is none («Би Гадаад оюутан»).
_NO_NAME = re.compile(r'(?:Япон|Мэдээл|Улаанбаатар|Компь?ютер|Механик|Барилг|Цахилгаан|Физик|Математик|Солонгос|Хятад|Англи|Герман|Америк|Коосэн|ШМТК|ЕБС|Сургууль|Программ|Инженер|бүртгэ|surguul|yapon|kosen|'
                      r'(?:Монгол|Шинэ|Хими|Орос|Хүн)(?:ийн|ын|ий|д|г|ийг)?(?!\w)|'
                      r'(?:хэн|юу|юун|ямар|хаана|хэзээ|хэд|хэдэн|яаж|бичих|өгөх|нь|ни|маань|минь|бол|гэж|гэдэг|энэ|тэр|одоо|бас|зөв|буруу|солих|өөр|'
                      r'hen|yu|yamar|ymar|ymr|haana|hezee|hed|yaj|bol|gej|gedeg|ene|ter|odoo|bas|end|ruu|deer|angi|jil|hun|bichih|ogoh|buruu|zov|zuv)(?!\w))', re.I)
_NAMED = r'(?P<name>[^\W\d_]{3,}(?:-[^\W\d_]{3,})?)'
_CHILD = r'(?<!\w)(?:манай|миний|манайх|manai|mnai|minii|mni)\s+(?:охин|хүү|хүүхэд|хүүхд|дүү|ах|эгч|найз|ohin|huu|huuhed|huuhd|duu|naiz)\w*(?:\s+(?:нь|маань|минь|ni|maani|mini|n))?\s+'
_GRADE = r'(?=\s+\d{1,2}\s*-?\s*(?:р|r|дугаар|дүгээр)?\s*-?\s*(?:анги|курс|angi|kurs))'
_CALLED = r'(?=\s+(?:гэдэг|гэдгийг|гэнэ|гэж\s+(?:дууд|нэр)|нэртэй|gedeg|gdg|gedgiig|gene|nertei))'
_INTRODUCED = tuple((re.compile(pattern, re.I if insensitive else 0), sure) for pattern, insensitive, sure in (
    (r'(?<!\w)(?:намайг(?:аа)?|namaig(?:aa)?)\s+' + _NAMED + _CALLED, True, True),
    (r'(?<!\w)(?:нэр|нэрийг|нэрээ|ner|neriig)(?:\s+(?:нь|маань|минь|ni|maani|mini|n))?\s*:?\s+' + _NAMED + _CALLED, True, True),
    (r'(?<!\w)(?:[Нн]эр|НЭР|[Nn]er)(?:ийг|iig)?(?:\s+(?:нь|маань|минь|ni|maani|mini|n))?\s*:?\s+(?P<name>[А-ЯӨҮЁA-Z][^\W\d_]{2,}(?:-[^\W\d_]{3,})?(?:\s+[А-ЯӨҮЁA-Z][^\W\d_]{2,})?)', False, True),
    (r'(?<!\w)(?:миний|minii|mni)\s+(?:нэр|ner)(?:\s+(?:ni|n|нь))?\s+' + _NAMED + r'(?=\s*(?:[,.!]|$|\s(?:байна|bna|bn|bol)))', True, True),
    (r'(?<!\w)(?P<name>[А-ЯӨҮЁA-Z][^\W\d_]{2,}(?:-[^\W\d_]{3,})?)(?=\s+(?:гэдэг|нэртэй|gedeg|nertei)\s+(?:манай|миний|охин|хүү|хүн|сурагч|оюутан|хүүхэд|дүү|manai|minii|ohin|huu|hun|suragch|oyutan))', False, True),
    (_CHILD + _NAMED + _CALLED, True, True),
    (_CHILD + _NAMED + _GRADE, True, False),
    (r'(?i:' + _CHILD + r')(?P<name>[А-ЯӨҮЁA-Z][^\W\d_]{2,}(?:-[^\W\d_]{3,})?)(?!\w)', False, False),
    (r'(?<!\w)(?:би|bi)\s+' + _NAMED + _GRADE, True, False),
    (r'(?<!\w)(?i:би\s+бол|bi\s+bol|my\s+name\s+is|i\s+am|i\'m|би|bi)\s+(?P<name>[А-ЯӨҮЁA-Z][^\W\d_]{2,}(?:-[^\W\d_]{3,})?)(?!\w)', False, False),
    (r'(?i:байна\s+уу|сайн\s+уу|bna\s+uu|bnu)[\s,.!]+(?P<name>[А-ЯӨҮЁA-Z][^\W\d_]{2,}(?:-[^\W\d_]{3,})?)(?=\s+(?i:байна|bna|bn)\s*(?:[,.!]|$))', False, False),
))


def cleaned(text, names):
    """A text without phone numbers, addresses, register numbers, staff names or the visitor's own name."""
    text = ' '.join(str(text or '').split())
    names.meet(text)
    text = names.hide(text)
    return mask(text)[0]


# More than the question log holds back: keeping a message here only means that the rules answer it alone.
_KEPT_HERE = re.compile(
    r'(?<!\w)(?:депресс|стресс|сэтгэл\s+гутр|аутизм|аутист|эпилеп|adhd|дауны|татаж\s+унадаг|мансуур|хар\s+тамхи|'
    r'үхчих|үхмээр|үхье|үхэхийг|үсэрм|үсэрч\s+үх|хороом|амьд\s+явах|(?:амьдр|амьдар)\w*\s+(?:\w+\s+){0,2}(?:утгагүй|яах|хэрэггүй|залхс)|ертөнцөөс\s+яв|гараа\s+(?:\w+\s+)?зүс|'
    r'гар\s+хүр|зод[оыу]?|цохи(?!лт)|дээрэлх|дарамтл|хүчирх|шоол|тохуурх|доромж|айлга|мөрдөж|мөрдөөд|сүрдүүл|харихаас\s+ай|барьж\s+авч|үнсс?[эи]|хутга|согтуу|'
    r'(?:сонсгол|сонсох|хараа|ярианы|хэл\s+ярианы|бие)\w*\s+(?:\w+\s+)?(?:бэрхшээл|муу|сул|султай|муутай)|хөгжлийн\s+бэрх|нууц\s*(?:үг|код)|парол|пин\s*-?\s*код|'
    r'(?:нууц|код|нэвтрэх|pass|nuuts|kod|code)\w*\W+(?:\w+\W+)?(?=\S*\d)(?=\S*[a-z])\S{5,}|код\w*\W+\d{4,}|'
    r'(?:миний|минии|өөрийн|манай\s+(?:хүү|охин|хүүхэд|хүүхд|дүү)\w*)\s+(?:\w+\s+){0,2}(?:дүн(?:г|гээ|гүүд|гийн)?|голч|ирц|үлдэгдэл)(?!\w)(?!\s+(?:муу|сайн|хангалт|\d))|дүнгээ(?!\w)|дүнгээс(?!\w)(?=.*(?:миний|манай)))|'
    r'(?<![a-z])(?:j[iy]?r[ei]*ms|[ou]v?w?vch(?:in|n|t)|[ou]wch(?:in|n|t)|depres|stress|autiz|autis|epilep|s\w{0,3}g\w{0,2}l\s+gutr|sthan\s+gutr|gutral|amia|uhmeer|uhchih|[uv]hvel|horoo?mo|'
    r'garaa\s+zus|zod[doshu]|zodu+l|tsohi|cohi|deerelh|daramt|h[uv]chirh|shool|ailga|gar\s+h[uv]r|nuu?ts\s*[uv]g|nuu?ts\s*kod|pass?word|passwd|pin\s*-?\s*[ck]od|dung(?:ee|uu)(?![a-z])|'
    r'(?:minii|mni|manai\s+(?:huu|ohin|duu)\w*)\s+(?:\w+\s+)?(?:dun(?:g|giig|giin)?|golch|irts|uldegdel)(?![a-z])(?!\s+(?:muu|sain|\d))|tulburiin\s+uldegdel)', re.I)


def private(text):
    """Whether a message stays on this computer whatever happens."""
    return bool(_KEPT_HERE.search(text)) or bool(sensitive_topics(text)) or personal_record_request(text) or credential_value_request(text)


_LEVEL = re.compile(r'(?<!\d)(\d{1,2})\s?-?\s?(?:р|r|дугаар|дүгээр|dugaar|dugeer|аад|ээд)?\s*-?\s*(?:анги|курс|angi|kurs)', re.I)
_CODE = re.compile(r'(?<!\w)(?!(?:би|bi)\s+\d\s*(?:курс|дугаар|дүгээр|дахь|дэх|жил|kurs|dugaar|dah|jil))'
                   r'([А-ЯӨҮЁа-яөүё]{2}|[A-Za-z]{2})\s?-?\s?([1-5])(?![\d-])(?!\s?-?\s?(?:р|r)(?!\w))', re.I)
# Each class code: how its letters are typed, and the words that name its programme.
_CODES = dict(ку=('ку|ku', 'компь?ют|comp|komp|кнп|knp|програм|program|айти|(?<![a-z])it(?![a-z])'), ми=('ми|mi', 'механик|mehan|mech'), би=('би|bi', 'барилг|baril'),
              хи=('хи|hi', 'хими|him|khim'), ци=('ци|ts?i', 'цахилгаан|электрон|ts?ah|elek|elec'))
_WRITTEN = (('нэгдүгээр', '1'), ('хоёрдугаар', '2'), ('гуравдугаар', '3'), ('дөрөвдүгээр', '4'), ('тавдугаар', '5'), ('зургаадугаар', '6'), ('долдугаар', '7'),
            ('наймдугаар', '8'), ('есдүгээр', '9'), ('аравдугаар', '10'), (r'арван\s?нэг\s?дүгээр', '11'), (r'арван\s?хоёр\s?дугаар', '12'),
            (r'нэг\s+дүгээр', '1'), (r'хоёр\s+дугаар', '2'), (r'эхний(?=\s+курс)', '1'))
# A grade said without «дугаар»: «ес төгсөөд», «арван нэгийг төгссөн», «арав төгссөн хүүхэд».
_SAID_GRADE = tuple((re.compile(r'(?<!\w)' + word + r'(?:ийг|ыг)?(?=\s+(?:анги|төгс))', re.I), digit + '-р') for word, digit in
                    ((r'арван\s?нэг(?:эн)?', '11'), (r'арван\s?хоёр', '12'), ('(?:арав|арван)', '10'), ('(?:ес|есөн)', '9')))


def _figures(text):
    for word, digit in _WRITTEN:
        text = re.sub(r'(?<!\w)' + word, digit + '-р', text, flags=re.I)
    for pattern, digit in _SAID_GRADE:
        text = pattern.sub(digit, text)
    return text


def _numbers(text):
    return set(re.findall(r'\d+', text))


def _codes(text):
    """The classes a text names: «КУ-2», «ku 2», «ми2»."""
    found = set()
    for letters, number in _CODE.findall(text):
        found.update((code, number) for code, (typed, _) in _CODES.items() if re.fullmatch(typed, letters.casefold()))
    return found


# Only «2-р курст», «2-р курсээс» goes out: «5-р курсийн оюутнууд» without its year would be about everybody, «курс рүү» would be left broken.
_ADDED_YEAR = re.compile(r'(?<!\d)([1-5])\s?-?\s?(?:р|дугаар|дүгээр)\s+курс(?:т|эд|ээс)\s+(?!(?:хойш|өмнө|эхл\w*|дээш|доош)(?!\w))')
_YEAR_IN_WORDS = re.compile(r'(?<!\w)(?:төгсөх|төгсөлтийн|ахлах|шинэ|шинээр|эхний|сүүлийн|эцсийн|дунд\s+курс|бага\s+курс|нэг|хоёр|гурав|дөрөв|тав)(?:д[уү]г[аэ][аэ]р)?(?!\w)', re.I)


def without_added_year(text, said, talk):
    """(question without a year of study that only the model put in, those numbers). «10-р ангиасаа орвол хэдэн жил сурах вэ» was read as
    «10-р анги төгсөөд 2-р курст элсвэл …»: true of the school's rule, but nobody said it, and the whole reading was thrown away (12/29).
    The grade somebody comes from is never taken out: another one than the visitor's is a wrong reading."""
    known = _numbers(_figures(said)) | {number for _, number in _codes(talk)}
    added = {number for number in _ADDED_YEAR.findall(text) if number not in known} if not _YEAR_IN_WORDS.search(said) else set()
    return _ADDED_YEAR.sub(lambda level: '' if level.group(1) in added else level.group(0), text), added


# «Билгүүн багш хэн бэ» came back as «… багш ямар хичээл заадаг вэ?»: who somebody is has an answer of its own (12/29).
_TEACHES = re.compile(r'(.{2,60}?(?<!\w)багш)\s+(?:нь\s+)?ямар\s+(?:ямар\s+)?хичээл(?:үүд)?\s+заадаг\s+(?:вэ|бэ)\s*\??', re.I)
_WHO_IS = re.compile(r'(?<!\w)хэн\s+(?:бэ|вэ|юм|болох)(?!\w)', re.I)


def who_it_is(text, message):
    """The question on who a person is, when that was asked and the model wrote what they teach, though nobody spoke of lessons."""
    taught = _TEACHES.fullmatch(text)
    return taught.group(1) + ' гэж хэн бэ?' if taught and _WHO_IS.search(message) and not re.search(r'хичээл|заа', message, re.I) else text


def fits(text, message, said, talk, stored=''):
    """Whether a question holds what the visitor said and nothing else that matters. ``message``: the new message, ``said``: all the
    visitor has written, ``talk``: also what was answered, ``stored``: the stored question it was read as."""
    # «Магадлагаа» is a doctor's note; read as an accreditation it went to the quality office (12/29).
    if re.search(r'итгэмжл', text, re.I) and not re.search(r'итгэмжл|itgemjl', f'{said} {talk}', re.I):
        return False
    text, message, said = _figures(text), _figures(message), _figures(said)
    bare = re.sub(r'Хүн\s?\d+', ' ', text)
    codes = _codes(bare)
    for code, number in codes - _codes(talk):
        if number not in _numbers(said) or not re.search(_CODES[code][1], said, re.I):
            return False
    if _codes(message) and codes - _codes(message):
        return False                        # «ми 2 …» is not about КУ-2
    levels = set(_LEVEL.findall(bare)) | {number for _, number in codes}
    if levels - _numbers(said) - {number for _, number in _codes(talk)}:
        return False
    return not _numbers(bare) - levels - _numbers(talk) - _numbers(said) - _numbers(stored)


_WHOM = {'who', 'where'}
_TIME = {'when', 'count'}


# What depends on the grade or the year of study.
# «Хөтөлбөр» (a programme) is meant here too: «12-р анги төгссөн хүнд ямар хөтөлбөр байдаг вэ» hangs on the grade.
_ON_LEVEL = re.compile(r'элс|шалгалт|төлбөр|хөнгөлөлт|тэтгэлэг|хичээл|хуваарь|дадлаг|бүртг|шаардлаг|бичиг|кредит|анги|курс|орж\s+бол|болох\s+уу', re.I)


# «Манай хүү одоо 9-р ангид сурдаг юм, …»: told about the child; only a question of who may enter, or of a class's own lessons, hangs on it.
_STORY_LEVEL = re.compile(r'(?<!\d)\d{1,2}\s?-?\s?(?:р|r|дугаар|дүгээр|dugaar|dugeer)?\s*-?\s*(?:анги|курс|angi|kurs)\w*\s+(?:сурдаг|сурч\s+бай\w*|явдаг|surdag|surj\s+bai\w*)', re.I)
# «Хөтөлбөр» holds the letters of «төлбөр» (a fee): a question on a programme was taken for one on money (12/29).
_WHO_MAY = re.compile(r'элсэж|элсэх|элсэлт\s+ав|элсэ\w*.*боломжтой|бүртгүүл|элсүүл|элсэн|орж\s+бол|болох\s+уу|шилж|шаардлаг|хуваарь|дадлаг|(?<!хө)төлбөр|ямар\s+хичээл(?!ээр)|хичээл\s+(?:хэзээ|хэдэн|хаана|үз|ор|суд)|'
                      r'(?<!элсэлтийн\s)(?<!бичгийн\s)(?<!ярилцлагын\s)шалгалт', re.I)


def same_kind(message, texts):
    """A message that asks who, where, when or how much is not read as one that asks something else. ``texts``: the questions it was read
    as, with the listed ones they were found to be."""
    asked, read = _asks(message), set().union(*map(_asks, texts))
    return all(kind not in asked or read & (_WHOM | {'which'} if kind in _WHOM else _TIME | ({'which'} if kind == 'when' else set()))
               for kind in ('who', 'where', 'when', 'count'))


def checked(value, known, names, message, said='', talk='', offices=()):
    """The model's reply as a Reading, or None when it says what nobody has said or leaves out what was."""
    if not isinstance(value, dict) or value.get('kind') not in KINDS:
        return None
    kind = value['kind']
    if kind == 'about_answer':
        act, number = value.get('act'), value.get('nth')
        if act == 'nth' and isinstance(number, int) and 1 <= number <= 30:
            return Reading(kind, act=f'{number} дахь нь юу вэ')
        return Reading(kind, act=ACTS[act]) if act in ACTS else None
    if kind != 'question':
        return Reading(kind, act=value['act'] if kind == 'chat' and value.get('act') in CHATS else '')
    questions, wordings, said = [], [], message + ' ' + said

    def listed(number):
        return known[number - 1] if isinstance(number, int) and not isinstance(number, bool) and 1 <= number <= len(known) else None
    for one in (value.get('questions') or [])[:QUESTIONS]:
        text = one_letter_off(' '.join(str((one or {}).get('text') or '').split())) if isinstance(one, dict) else ''
        stored = listed(one.get('known')) if isinstance(one, dict) else None
        if not 4 <= len(text) <= QUESTION_CHARS or not re.search(r'[а-яөүё]{2}', text, re.I) or re.search(r'https?:|\[[^\]]*\]|@', text):
            continue
        text = text if stored else who_it_is(text, message)
        if not fits(text, message, said, said + ' ' + talk, stored[1] if stored else ''):
            text, added = without_added_year(text, said, talk)
            text = text[:1].upper() + text[1:]
            if stored and added & set(_LEVEL.findall(_figures(stored[1]))):
                stored = None               # a listed question about that very year is not what was asked
            if not added or len(text.split()) < 3 or not fits(text, message, said, said + ' ' + talk, stored[1] if stored else ''):
                continue
        shown = names.show(text)
        if shown is None:
            continue
        wordings += [shown] + ([stored[1]] if stored else [])
        near = one.get('near') if not stored and isinstance(one.get('near'), list) else ()
        questions.append(Asked(shown, stored[0] if stored else '', tuple(dict.fromkeys(row[0] for row in map(listed, near) if row))[:NEAR],
                               one.get('office') if one.get('office') in offices else ''))
    if not questions:
        return None
    texts = ' '.join(_figures(one.text) for one in questions)
    # «би … гэж асуугаагүй», «9 биш 10-р анги»: what the visitor takes back need not come again.
    meant = re.sub(r'^.*(?:асуугаагүй|asuu\w*gu[iy]|хэлээгүй)', ' ', _figures(message), flags=re.I)
    meant = re.sub(r'\d+\S*(?:\s+\S+)?\s+(?:биш|bish|bsh)(?!\w)', ' ', meant, flags=re.I)
    # The year somebody finished in, or a grade told beside a question that hangs on none («… 9-р анги, дотуур байр бий юу»), is a story.
    meant = re.sub(r'20\d\d\s*(?:оны?д?|он)\s+(?:\S+\s+){0,3}төгс\w*', ' төгссөн ', meant, flags=re.I)
    if not _WHO_MAY.search(texts):
        meant = _STORY_LEVEL.sub(' ', meant)
    left_out = (set(_LEVEL.findall(meant)) if _ON_LEVEL.search(texts) else set()) | set(re.findall(r'(?<!\d)20\d\d(?!\d)', meant))
    if left_out - _numbers(texts) or not same_kind(meant, wordings):
        return None
    return Reading(kind, questions=tuple(dict.fromkeys(questions)))


@lru_cache(maxsize=1024)
def other_wordings(question, answer, aliases):
    """Up to two other questions a stored answer is kept for that say what neither its title nor the start of the answer shows
    («Охид инженерээр сурч болох уу» of the answer on transfers and grades 11–12)."""
    told, new = _keys(question + ' ' + ' '.join(answer.split())[:HINT_CHARS]), []
    for one in aliases:
        if len(new) < MORE and any(not _held(word, told) for words in _nouns(one)[:2] for word in words):
            new.append(one)
            told = told | _keys(one)
    return new


class ReaderError(RuntimeError):
    def __init__(self, code, wait=0.0):
        super().__init__(f'question reader: {code}')
        self.code, self.wait = code, wait


def gemini(key, model, body, timeout):
    """One call; the reply's text. The key goes in a header and never into a message."""
    request = urllib.request.Request(f'{HOST}{model}:generateContent', data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                                     headers={'Content-Type': 'application/json', 'x-goog-api-key': key}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            made = json.loads(response.read(1 << 20).decode('utf-8'))
    except urllib.error.HTTPError as error:
        try:
            detail = error.read(1 << 16).decode('utf-8', 'replace')
        except (OSError, http.client.HTTPException):
            detail = ''
        delay = re.search(r'"retryDelay":\s*"(\d+)', detail)
        daily = 'PerDay' in detail
        raise ReaderError(error.code, 3600.0 if daily or error.code in (400, 401, 403, 404) else float(delay.group(1)) + 1 if delay else 60.0 if error.code == 429 else 20.0) from None
    except (OSError, ValueError, http.client.HTTPException):
        raise ReaderError('network', 15.0) from None
    try:
        return ''.join(part.get('text', '') for part in made['candidates'][0]['content']['parts'] if not part.get('thought'))
    except (KeyError, IndexError, TypeError):
        raise ReaderError('empty') from None


def saved_key(path):
    """A call that gives the key as it is saved now: a key that staff remove or change is not used a moment longer."""
    kept = {}

    def key():
        try:
            mark = path.stat().st_mtime_ns
        except OSError:
            return None
        if kept.get('mark') != mark:
            try:
                from gemini_credentials import WindowsCredentialStore
                kept.update(mark=mark, key=(WindowsCredentialStore(path).load() or {}).get('api_key'))
            except Exception:
                kept.update(mark=mark, key=None)
        return kept['key']
    return key


class QuestionReader:
    """``known`` gives [(id, question, answer), …] (no answer for a question the tables answer), ``people`` the staff names and ``offices``
    {code: what it handles}, all read when a message comes. The models are asked in the order of the settings: the next one when the one
    before is busy or has used its free daily share."""

    def __init__(self, settings=None, *, key=None, known=lambda: (), people=lambda: (), offices=dict, ask=gemini, clock=time.monotonic):
        settings = settings if isinstance(settings, dict) else {}
        named = settings.get('models')
        self.models = tuple(model for model in (named if isinstance(named, list) else []) if isinstance(model, str) and MODEL.fullmatch(model))[:3]
        self.timeout = min(max(float(settings.get('timeout_seconds') or 6), 1.0), 20.0)
        self.thinking = settings.get('thinking_level') if settings.get('thinking_level') in ('minimal', 'low', 'medium', 'high') else None
        self._key, self._ask, self.clock = key if callable(key) else lambda: key, ask, clock
        self.known, self.people, self.offices = known, people, offices
        self.on = settings.get('enabled') is True and bool(self.models)      # the settings let messages go out, with or without a key
        self.quiet_until, self.last_error, self.calls = {}, '', 0
        self._kept, self._lock = OrderedDict(), threading.Lock()

    @property
    def enabled(self):
        return self.on and bool(self._key())

    @classmethod
    def from_config(cls, root, **given):
        """Off without the settings file, without a confirmed key, and in tests: no test ever calls an outside service."""
        root = Path(root)
        try:
            settings = json.loads((root / CONFIG_PATH).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            settings = {}
        return cls(settings, key=None if 'unittest' in sys.modules else saved_key(root / CREDENTIALS), **given)

    def status(self):
        return dict(enabled=self.enabled, models=list(self.models) if self.enabled else [], ready=bool(self.awake()), calls=self.calls,
                    last_error=self.last_error)

    def awake(self):
        """The models that may be asked now."""
        return [model for model in self.models if self.clock() >= self.quiet_until.get(model, 0.0)] if self.enabled else []

    def request(self, message, turns, names, plain=''):
        """(system text, visitor text, known questions, what the visitor said before, what was answered): the first two are sent."""
        known = list(self.known())
        lines, before, answers = [], [], []
        for text in (*(said for said, _ in turns[-TURNS:]), message, plain):
            names.meet(' '.join(text.split()))
        for index, (said, answered) in enumerate(turns[-TURNS:]):
            newest = index == len(turns[-TURNS:]) - 1
            said, shown = cleaned(said, names)[:300], cleaned(answered, names)
            limit = ANSWER_CHARS if newest else EARLIER_CHARS
            lines += ['VISITOR: ' + said, 'ASSISTANT: ' + (shown[:limit] + ('…' if len(shown) > limit else '') if shown else '(nothing found)')]
            before.append(said)
            answers.append(shown)
        marked = len(names.marks)
        new = cleaned(message, names)
        if plain and plain != message:
            read = cleaned(plain, names)
            if len(names.marks) > marked and not re.search(r'Хүн\d', new):
                new = read                      # a staff name that only the Cyrillic reading shows
        talk = '\n'.join(lines) or '(this is the first message)'
        listed = '\n'.join(f'{number}. {question}' + (f' — {cleaned(" ".join(answer[0].split()), names)[:HINT_CHARS]}…' if answer and answer[0] else '')
                           + (' also: ' + ' '.join(cleaned(one, names) for one in more) if len(answer) > 1 and (more := other_wordings(question, answer[0], answer[1])) else '')
                           for number, (_, question, *answer) in enumerate(known, 1))
        offices = '\n'.join(f'{code}: {what}' for code, what in self.offices().items())
        return (GUIDE + (HIDDEN_NAME if '[нэр]' in talk + new else '') + (f'\n\nOFFICES:\n{offices}' if offices else '') + f'\n\nKNOWN:\n{listed}', f'TALK SO FAR:\n{talk}\n\nNEW MESSAGE: {new}', known, ' '.join(before), ' '.join(answers))

    def read(self, message, turns=(), plain=''):
        """What the visitor means, or None. ``turns``: [(message, answer), …] of this talk, oldest first; ``plain``: the Cyrillic
        reading of a message typed in Latin letters. Never raises: without a reading the rules' reply stands."""
        try:
            return self._read(message, list(turns), plain or '')
        except Exception as error:
            self.last_error = type(error).__name__
            return None

    def _read(self, message, turns, plain):
        people = [name for name in self.people() if name]
        if not people or not self.awake() or private(message) or plain and private(plain):
            return None
        turns = [(said, answered) for said, answered in turns if not private(said)]
        names = Names(people)
        system, asked, known, before, answers = self.request(message, turns, names, plain)
        # The same marked words may speak of two people, and a new release brings other stored questions.
        same = asked, tuple(names.marks), tuple(one[0] for one in known)
        with self._lock:
            kept = self._kept.get(same)
        if kept is not None:
            return kept
        offices = tuple(self.offices())
        settings = dict(temperature=0, maxOutputTokens=600, responseMimeType='application/json', responseSchema=schema(offices))
        if self.thinking:
            settings['thinkingConfig'] = dict(thinkingLevel=self.thinking)
        body = dict(systemInstruction=dict(parts=[dict(text=system)]), contents=[dict(role='user', parts=[dict(text=asked)])], generationConfig=settings)
        started, made = time.perf_counter(), None
        for model in self.awake():
            left = self.timeout - (time.perf_counter() - started)
            if left < 1.0:
                break
            try:
                self.calls += 1
                made = checked(json.loads(self._ask(self._key(), model, body, left)), known, names, message + ' ' + plain, before, answers, offices)
            except ReaderError as error:
                self.last_error = str(error.code)
                self.quiet_until[model] = self.clock() + error.wait
                continue
            except (ValueError, TypeError):
                self.last_error = 'not json'
                continue
            except Exception as error:
                self.last_error = type(error).__name__
                self.quiet_until[model] = self.clock() + 15.0
                continue
            if made is None:
                self.last_error = 'refused'
            break
        if made is None:
            return None
        made = Reading(made.kind, made.act, made.questions, round(time.perf_counter() - started, 3))
        with self._lock:
            self._kept[same] = made
            while len(self._kept) > 500:
                self._kept.popitem(last=False)
        return made
