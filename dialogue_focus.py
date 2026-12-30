"""What a conversation is about: the person, class, office, department or room, the day and the thing asked (2026-12-24).

Six readers held long conversations with the chat and found 143 mistakes; about half had one cause. The chat kept only the
words of the question before, so «имэйл нь?», «маргааш бол», «харин химийнх» lost whom or what they were about. This module
keeps that as named slots (frame-based dialogue state: Bobrow et al. 1977, GUS; Williams et al. 2016), each a name from
the school's own tables, and turns a short message into the full question the tables already answer:

    «КУ-2 ангийн багш хэн бэ?» · «имэйл нь» -> «Б.Цэцгэн багшийн имэйл юу вэ?»

A message is read here only when every word of it is understood (a name, a day, a thing asked, a pointing word). One
unknown word and the message goes the usual way as typed, so a new topic is never bent to the old one. No model, no text
of its own: it only words a question.
"""
import re
from collections import OrderedDict

from question_planner import GROUP, _stem
from reception_tables import spoken_form, strip_fillers
from topic_talk import SUBJECTS as TALK_SUBJECTS

KINDS = ('person', 'group', 'office', 'dept', 'room')
MAX_PEOPLE = 12
# A department's word -> (the word that finds it in the table, its wording before «лаборатори»).
DEPARTMENT_WORDS = (('хими', 'хими', 'Химийн'), ('компь?ютер', 'компьютер', 'Компьютерын'), ('механик', 'механик', 'Механикийн'),
                    ('барилг', 'барилг', 'Барилгын'), ('цахилгаа|электроник', 'цахилгаан', 'Цахилгааны'),
                    (r'ерөнхий\s+эрд', 'ерөнхий эрд', 'Ерөнхий эрдмийн'))
OFFICE_WORDS = (('сургалтын алба', r'сургалтын\s+алба?'), ('оюутны алба', r'оюутны\s+алба?'),
                ('санхүүгийн алба', r'санхүү\w*(?:\s+алба?)?'), ('чанарын алба', r'(?:дотоод\s+хяналт\w*,?\s+)?чанарын\s+алба?'),
                ('карьер', r'(?:гадаад\s+харилцаа\w*,?\s+)?карьер\w*(?:\s+хөгжлийн)?\s+төв|гадаад\s+харилцаа\w*(?:\s+(?:төв|алба?))?'),
                ('номын сан', r'номын\s+сан'), ('эмч', r'эмч|эмнэлэг|эрүүл\s+мэндийн\s+өрөө'),
                ('сэтгэл зүйч', r'сэтгэл\s*зүйч'), ('ресепшн', r'ресепшн|ресепшин'))
SUBJECT_WORDS = (('Англи хэл', r'англи\s+хэл'), ('Япон хэл', r'япон\s+хэл'), ('Монгол хэл', r'монгол\s+хэл'),
                 ('Математик', r'математик'), ('Физик', r'физик'), ('Биеийн тамир', r'биеийн\s+тамир'), ('Хими', r'хими'))
DAYS = 'даваа|мягмар|лхагва|пүрэв|баасан'
DAY = re.compile(r'(?<!\w)(?:(?P<near>өнөөдөр|өнөөдр(?=ийн)|маргааш|нөгөөдөр|нөгөөдр(?=ийн))(?:ийнх|ийн|ын)?|(?P<week>' + DAYS + r')(?:\s+гар(?:а|и)г(?:т|ийн|ийнх)?|д|т|ийнх|ийн|гийнх|гийн)?)(?!\w)')
NUMBERS = {'нэг': 1, 'эхний': 1, 'анхны': 1, 'хоёр': 2, 'гурав': 3, 'гурван': 3, 'дөрөв': 4, 'тав': 5}
NTH = re.compile(r'(?<!\w)(?:(?P<n>[1-6])\s*(?:-?\s*(?:р|дугаар|дүгээр|дахь|дэх))|(?P<w>' + '|'.join(NUMBERS) + r')\s*(?:дугаар|дүгээр|дахь|дэх)?)'
                 r'\s+(?:хичээл|цаг)(?:т|ийн|ийг|т\s+нь)?(?!\w)')
CLOCK = re.compile(r'(?<![\w-])(?P<h>[01]?\d|2[0-3])(?::(?P<m>[0-5]\d))?\s*цаг(?:т|ийн\s+үед)?(?!\w)')
WHICH = re.compile(r'(?<!\w)(?:(?P<first>эхний(?:х|й\s+хүн)?(?:ийн|ийнх)?|нэг\s*дэх|1\s*дэх)|(?P<second>хоёр\s*дахь|2\s*дахь|хоёр\s*дугаар)|'
                   r'(?P<third>гурав\s*дахь|3\s*дахь)|(?P<last>(?:хамгийн\s+)?(?:сүүлийнх|сүүлчийнх|сүүлийн\s+хичээл|сүүлчийн\s+хичээл)))(?:\s*(?:нь|хүн|багш)(?:ийн|ийг|ий)?)?(?!\w)')
BOTH = re.compile(r'(?<!\w)(?:(?:тэр|энэ)\s+(?:хоёр(?:ын|ынх)?|хүмүүс\w*|багш\s+нар\w*)|тэд|хоёулан\w*|хоёулаа|тэдний|тэдгээр\w*)(?!\w)')
# What is asked, the longest wording first. A relation («эрхлэгч нь») names another person and may stand with one more ask.
RELATIONS = (('assistant', r'(?:захирлын\s+)?туслах(?:\s+(?:багш|ажилтан))?(?:ийн|ынх|ын)?|нарийн\s+бичиг\w*(?:\s+дарга\w*)?'),
             ('head', r'эрхлэгч\w{0,6}'),
             ('class_teacher', r'анги(?:йн|йг|ийг)?\s+(?:удирдсан|удирддаг|даасан|даадаг|хариуцсан|хариуцдаг)\s+багш(?:ийнх|ийн|тай|д)?|(?:ангийн\s+)?багш(?:ийнх|ийн|тай|д)?(?=\s+нь(?!\w))|ангийн\s+багш(?!\s+(?:юм|мөн))(?:ийнх|ийн|тай)?'))
ASKS = (
    ('email', r'(?:цахим\s+)?(?:и-?мэйл|имейл|мэйл|майл|емайл|эмайл|емэйл|жимэйл|g-?mail|e-?mail)\w*(?:\s+хаяг\w*)?|цахим\s+(?:шуудан|хаяг)\w*'),
    ('phone', r'(?:гар(?:ын)?\s+)?утас\w*(?:\s+дугаар\w*)?|(?:гар(?:ын)?\s+)?утсы\w*(?:\s+дугаар\w*)?|(?:гар(?:ын)?\s+)?утсаар'),
    ('homeroom', r'(?:ямар|аль)\s+анги(?:йг)?\s+даа\w+|(?:ямар|аль)\s+ангийн\s+багш|даасан\s+анги\w*|ангийн\s+багш\s+(?:юм\s+)?(?:уу|мөн)'),
    ('subjects', r'заа(?:даг|ж\s+байгаа|на)\s+(?:уу|юу)(?!\w)|(?:өөр\s+)?(?:ямар|аль|хэдэн)\s+анги(?:уд)?(?:д|ийг)?\s+(?:хичээл\s+)?(?:заа|ор)\w+|(?:ямар|юун)\s+хичээл\w*\s+заа\w+|'
                 r'юу\s+заа\w+|заадаг\s+хичээл\w*'),
    ('next', r'(?:дараагийн\s+(?:хичээл|цаг)\w*|дараагийнх|дараа\s+нь|түүний\s+дараа)(?:\s+нь)?(?:\s+(?:хэдэд|хэзээ|хаана|юу|хэдэн\s+цагт))?'),
    ('taught_by', r'(?:тэр\s+|энэ\s+)?(?:хичээлийг\s+)?(?:хэн(?:\s+багш)?|ямар\s+багш)\s+(?:заа|ор)\w+'),
    ('end', r'(?:хэдэн\s+цагт|хэдэд|хэзээ)\s+(?:тар|дуус)\w+'),
    ('start', r'(?:хэдэн\s+цагт|хэд|хэдэд|хэдээс|хэзээ|хэдэн\s+цагаас)\s+(?:эхэл|эхлэ|ирэ|ирд)\w*|хэдээс(?!\s+хэд)'),
    ('free', r'(?:хэзээ|хэдэн\s+цагт|хэдэд)?\s*(?:завтай|чөлөөтэй)(?:\s+(?:байх|байна|байдаг))?|ир(?:эх|дэг|нэ)(?!\w)|сул(?:\s+(?:цаг\w*|байгаа|байна|байх))?(?!\w)'),
    ('whom', r'хэнтэй\s+(?:уулз|холбогд|ярь)\w+|хэнд\s+(?:ханд|хэл)\w+'),
    ('meet', r'(?:яаж|хэрхэн|хэзээ|хэдэн\s+цагт)?\s*(?:уулз(?:аж|ах|маар|ъя|вал)?(?:\s+(?:болох|гэвэл|байна))?|холбогд\w+|холбоо\s+бар\w+)|'
             r'цаг\s+ав\w+|оч(?:вол|иж|их)(?:\s+(?:болох|байх|уулзах))?'),
    ('hours', r'хэзээ\s+ажилла\w*(?:\s+байдаг)?|хэдээс\s+хэд(?:эн)?(?:\s+цаг\w*)?(?:\s+хүртэл)?(?:\s+(?:ажил|нээлттэй|онгорхой)\w*)?|(?:ажлын|ажиллах|ажилладаг)\s+цаг\w*(?:\s+хуваарь\w*)?|цагийн\s+хуваарь|хэдэн\s+цагаас\s+хэдэн\s+цаг\w*(?:\s+хүртэл)?(?:\s+ажил\w+)?|'
              r'хэд(?:эн\s+цаг)?\s+хүртэл(?:\s+(?:ажил|байд|байх|нээлттэй)\w*)?|хэдэн\s+цаг(?:т|аас)\s+(?:ажил|нээ|хаа|онгой|байд)\w+|хэдэн\s+цагт|хэдэд(?!\w)|цаг(?:\s+нь)?$'),
    ('floor', r'(?:хэдэн|хэддүгээр|аль)\s+давхар\w*(?:\s+(?:байд|байрл)\w+)?'),
    ('lab', r'лаборатор\w*|лаб(?:ын|д)?(?!\w)|туршилтын\s+өрөө\w*'),
    ('schedule', r'(?:долоо\s+хоногийн\s+)?хуваарь\w*|ямар\s+анги\s+(?:байна|байгаа|байдаг|хичээллэ\w+)|(?:ямар\s+)?хичээлтэй|(?:ямар|юу)\s+(?:хичээл\s+)?(?:орох|орно|ордог|орж)|хичээл(?:\s+(?:хэзээ|орох|байх|ордог))?'),
    ('count', r'хэдэн\s+(?:багш|хүн)(?:тай|тэй)?(?:\s+(?:байд|ажил|заа)\w+)?'),
    ('staff', r'багш\s*нар\w*|(?:өөр\s+)?хэн(?:\s+хэн)?\s+(?:байд|байна|байгаа|ажил|суу)\w*|ажилтн\w*|ажилтан\w*|ажилчид\w*|мэргэжилтэн\w*'),
    ('where', r'нэг\s+өрөөнд(?:\s+(?:суу|байд)\w+)?|(?:өрөө(?:ний|г)?(?:\s+дугаар)?|байршил)(?:\s+нь)?(?:\s+(?:хаана|хэд|хэдэн\s+тоот|аль))?|хэдэн\s+(?:тоот|өрөөн)\w*|'
              r'хаана(?:\s+(?:суу|байд|байрл|хичээллэ|ордог|орох|байх|байна|байгаа)\w*(?:\s+байгаа)?)?'),
    ('years', r'хэдэн\s+жил(?:ийн)?(?:\s+(?:сур|үргэлж)\w+)?'), ('credits', r'(?:хэдэн\s+)?кредит\w*(?:\s+хэд)?'),
    ('jobs', r'төгс(?:өөд|вөл)(?:\s+(?:юу|хаана|ямар\s+ажил))?(?:\s+(?:хий|ажилла)\w+)?|ажлын\s+байр\w*|ямар\s+ажил(?:\s+хий\w+)?|ажилд\s+орох\w*(?:\s+боломж\w*)?'),
    ('fee', r'(?:сургалтын\s+)?төлбөр\w*(?:\s+нь)?(?:\s+(?:жилдээ\s+)?хэд)?'),
    ('about', r'(?:юу|юуг)\s+(?:сур|судал)\w+|дэлгэрэнгүй|танилцуулга|(?:тухай|талаар)(?:\s+мэдээлэл)?'),
    ('open', r'(?:(?:бямба|ням)(?:\s+гар(?:а|и)г\w*)?|амралтын\s+өдр?\w*)(?:\s+(?:ажилла|нээлттэй|онгорхой)\w*)?|(?:ажилладаг|ажиллах|нээлттэй|онгорхой)(?!\s+хүн)'),
    ('who', r'(?:гэж\s+)?хэн(?:\s+хэн)?(?!\w)'),
)
WEBSITE_ASKS = frozenset(('years', 'credits', 'jobs', 'fee', 'about'))
DAY_ASKS = frozenset(('free', 'meet', 'schedule', 'start', 'end', 'next', 'hours', 'where', 'now', 'subjects'))
PARTICLES = frozenset('''нь хэрэгтэй адил ижил ялгаатай хэлбэл гэвэл очих очиж ямар бий бол вэ бэ ве уу үү юу юм л ч бас харин тэгвэл тэгээд тэгэхээр за нөгөө нөгөөх багшийг хүнийг ангийг багшаас хүнээс тэр тэрний түүний түүнтэй
 түүнийг түүнд тэнд тэндхийн энэ энэний тэдэнтэй багш багшийн багштай багшид хүн хүний хүнтэй гэж гэдэг гэсэн нэр хэлээч хэлээдэх хэлээдээч өгөөч өгөөдөх хэлж
 хэлнэ өгнө байна байдаг байгаа болох байх маань минь манай өөр түүнийх тэрнийх ийн ийнх ын үгүй ээ үгүйээ өрөөнд тэгэд вд гарагт
 яах яасан анги ангийн ангид ангийнх ангийнхан тэнхим тэнхимийн тэнхимд албанд албаны алба төв мэргэжил мэргэжлээр мэргэжлийн хөтөлбөр хөтөлбөрийн
 инженер инженерийн инженерт талаар дээр руу рүү нөгөөдөх зэрэг хамт сууж суудаг тоот тоотод хаяг хаягийг тэрэн'''.split())
CARRY = re.compile(r'(?<!\w)(?:харин|яах|яасан|бол|бас|тэгвэл|нөгөө|нөгөөх|үгүй)(?!\w)|\w(?:ийн|ын|гийн|н|ы)х(?!\w)|(?<!\w)нь(?!\w)')
PERSON_POINTER = re.compile(r'(?<!\w)(?:түүн\w*|тэрний|тэр\s+(?:багш|хүн)\w*|энэ\s+(?:багш|хүн)\w*)(?!\w)')
# 12/25 review: «биш, Болорцэцэг», «буруу байна, КУ-4 гэж асуусан», «андуурчихлаа ХИ-2»: one word nothing here knew («биш»)
# and the correction was read as a new question. The words that only correct are taken off; what is left names the
# right thing, and the ask before it goes on.
CORRECTION = re.compile(r'^\s*(?:(?:үгүй|биш)(?:\s*ээ)?|буруу(?:\s+(?:байна|ойлго\w+|хэл\w+))?|(?:би\s+)?андуур\w+|уучлаарай|өө)(?:[\s,.!…–-]+(?=\S)|$)', re.I)
CORRECTION_END = re.compile(r'[\s,]*(?:(?:гэж|гэсэн)\s+)?(?:асуу(?:сан|гаад|ж\s+байна|ж\s+байгаа|х\s+гэсэн)|хэлсэн|гэсэн)(?:\s+(?:юм|шүү|дээ|байна))*\s*[.!]*$', re.I)
# «түрүүчийн багш», «өмнөх хүний имэйл»: the person before the one the talk is about now.
BEFORE = re.compile(r'(?<!\w)(?:түрүүчийн|түрүүний|өмнөх(?=\s+(?:багш|хүн|нь)(?!\w)))(?:\s+(?:багш|хүн)(?:ийн|ийг|тай|ий)?(?!\w))?')
CLASS_POINTER = re.compile(r'(?<!\w)(?:тэр|энэ|нөгөө|манай)\s+анги\w*(?!\w)|(?<!\w)анги\w*\s+(?:маань|нь)(?!\w)')
FULL_NAME = re.compile(r'(?<![\w.])[А-ЯӨҮЁ]\.[А-ЯӨҮЁ][а-яөүё]+(?:-[А-ЯӨҮЁа-яөүё][а-яөүё]+)?')
CASE_ENDING = (r'(?:ийнх|ынх|гийнх|гийн|ийн|ын|ий|ы|ийг|ыг|г|тай|тэй|той|аас|ээс|оос|өөс|наас|нээс|д|т|нд|руу|рүү|н|ны|ний|'
               r'ныхан|нхан)?')
# Given names that are ordinary words: «япон хэлний ямар түвшин хэрэгтэй» made the talk about a teacher called Түвшин (12/27).
WORD_NOT_NAME = re.compile(r'(?:(?<!\w)(?:ямар|хэлний|хэлнийх|мэдлэгийн|хэдэн|n\s?[1-5])\s+түвшин|(?<!\w)түвшин\w*\s+(?:нь\s+)?(?:хэрэгтэй|шаард\w*|хүр\w*|тогтоо\w*|ямар)|(?<!\w)оргил\s+(?:үе|цаг))')
PEOPLE_ANSWERS = frozenset(('reception_office_staff', 'reception_department_staff', 'reception_service_lookup',
                            'reception_subject_teachers', 'reception_subject_teacher_rooms', 'reception_office_email',
                            'reception_name_shared', 'reception_room_lookup'))
ONE_PERSON_ANSWERS = frozenset(('reception_person', 'reception_role_holder', 'reception_role_room', 'reception_role_email',
                                'reception_role_meet', 'reception_department_email', 'reception_department_contact',
                                'reception_class_teacher', 'reception_class_teacher_email', 'reception_teacher_email',
                                'reception_teacher_office', 'reception_teacher_at', 'reception_teacher_day',
                                'reception_teacher_subjects', 'reception_teacher_meet', 'reception_teacher_phone',
                                'reception_teacher_week'))


def _plain(text):
    return ' '.join(re.sub(r'[?？!.,;:…«»"“”()]+(?=\s|$)|(?<=\s)[«"“(]+|^[«"“(]+', ' ', text or '').casefold().split())


class DialogueFocus:
    """Reads a short message against what the conversation was about; built from the tables and the planner's class codes."""

    def __init__(self, planner, tables):
        self.planner, self.tables = planner, tables
        self.staff = {person.name: person for person in tables.staff}
        self.groups = {one.group: one for one in tables.classes}
        self.rooms = {room.name.casefold(): room for room in tables.rooms}
        self.subjects = {lesson.subject for lesson in tables.timetable if lesson.subject}
        self.given = OrderedDict()
        for name in self.staff:
            self.given.setdefault(name.split('.')[-1].casefold(), []).append(name)
        names = sorted(self.given, key=len, reverse=True)
        self.name_pattern = re.compile(r'(?<![\w.-])(?:(?P<initial>[а-яөүё])\.\s*)?(?P<given>' + '|'.join(map(re.escape, names)) + ')'
                                       + CASE_ENDING + r'(?:\s+(?P<title>багш(?!\s*нар)(?:ийнх|ийн|тай|ид|аас|ийг)?))?(?![\w-])') if names else None
        offices = [service.name for room in tables.rooms for service in room.services]
        offices += [person.department for person in tables.staff if person.department.casefold() == 'ресепшн']
        self.offices = []
        for key, pattern in OFFICE_WORDS:
            name = next((one for one in dict.fromkeys(offices) if key in one.casefold()), None)
            if name:
                self.offices.append((name, re.compile(r'(?<!\w)(?:' + pattern + ')' + CASE_ENDING + r'(?!\w)')))
        departments = list(dict.fromkeys(person.department for person in tables.staff if 'тэнхим' in person.department.casefold()))
        self.departments = []
        for word, key, short in DEPARTMENT_WORDS:
            name = next((one for one in departments if key in one.casefold()), None)
            if name:
                self.departments.append((name, short, re.compile(
                    r'(?<!\w)(?:' + word + r')\w{0,7}(?:\s+(?:технологи|инженер|ухаан|электроник|дэд|бүтц)\w*)*'
                    r'(?:\s+(?:тэнхим|мэргэж|хөтөлбөр)\w*)?(?!\w)')))
        self.posts = []             # a post only one person holds: «захирал», «нягтлан»
        for word, key in ((r'(?<!дэд\s)захирал(?:ын|тай|д|аас)?|(?<!дэд\s)захирлын(?!\s+туслах)', 'захирал'),
                          (r'нягтлан(?:\s+бодогч)?\w{0,3}', 'нягтлан бодогч'), (r'номын\s+санч\w{0,3}', 'номын санч')):
            holders = [person.name for person in tables.staff if person.role.casefold() == key]
            if len(holders) == 1:
                self.posts.append((holders[0], re.compile(r'(?<!\w)(?:' + word + r')(?!\w)')))

    # ---- the slots a page may send back --------------------------------------------------------------------------
    def checked(self, focus):
        """Only names the tables hold and words this module knows; anything else is dropped, never trusted."""
        if not isinstance(focus, dict):
            return {}
        known = dict(person=self.staff, group=self.groups, office={name for name, _ in self.offices},
                     dept={name for name, _, _ in self.departments}, room={room.name for room in self.rooms.values()})
        clean = {kind: focus[kind] for kind in KINDS if isinstance(focus.get(kind), str) and focus[kind] in known[kind]}
        if isinstance(focus.get('main'), str) and focus['main'] in clean:
            clean['main'] = focus['main']
        asks = {name for name, _ in ASKS} | {'now', 'nth', 'clock'}
        if isinstance(focus.get('ask'), str) and focus['ask'] in asks:
            clean['ask'] = focus['ask']
        if isinstance(focus.get('relation'), str) and focus['relation'] in ('head', 'assistant'):
            clean['relation'] = focus['relation']
        if isinstance(focus.get('day'), str) and DAY.fullmatch(focus['day'].casefold()):
            clean['day'] = focus['day']
        if isinstance(focus.get('clock'), str) and re.fullmatch(r'\d{1,2}(?::\d\d)?', focus['clock']):
            clean['clock'] = focus['clock']
        if isinstance(focus.get('past_group'), str) and focus['past_group'] in self.groups:
            clean['past_group'] = focus['past_group']       # the class the talk was about before another thing
        if isinstance(focus.get('nth'), int) and not isinstance(focus['nth'], bool) and 1 <= focus['nth'] <= 8:
            clean['nth'] = focus['nth']
        if isinstance(focus.get('subject'), str) and focus['subject'] in self.subjects:
            clean['subject'] = focus['subject']
        if isinstance(focus.get('topic'), str) and focus['topic'] in TALK_SUBJECTS:
            clean['topic'] = focus['topic']     # admission, olympiad … (topic_talk.py)
        for name in ('people', 'recent'):
            if isinstance(focus.get(name), list):
                people = [one for one in focus[name][:MAX_PEOPLE] if isinstance(one, str) and one in self.staff]
                if people:
                    clean[name] = people
        return clean

    # ---- reading a message ---------------------------------------------------------------------------------------
    def _read(self, text):
        """Slots found in a message and the words left over that nothing here explains."""
        coded = self.planner._class_code(spoken_form(strip_fillers(text)))[0]
        coded = re.sub(r'(?<!\w)(тэр|энэ|уг)\s+(?:хичээл|цаг)(?:ийн|ийг|т)?\s+(?:заадаг\s+|ордог\s+)?(?=багш)', r'\1 ', coded, flags=re.I)     # the teacher of that lesson
        found, rest = {}, _plain(coded)

        def take(match, mark=' '):
            nonlocal rest
            rest = (rest[:match.start()] + mark + rest[match.end():])
        group = re.search(r'(?<![\w-])([а-яөүё]{2})-?([1-5])(?:\s*-?\s*(?:ийнх|ийн|ын|д|т|тай|аас))?(?:\s+анги\w*)?(?!\w)', rest)
        if group and (group.group(1).upper() + '-' + group.group(2)) in self.groups:
            found['group'] = group.group(1).upper() + '-' + group.group(2)
            teacher = re.search(r'ангийн(?=\s+багш)', group.group())
            take(group, ' ангийн ' if teacher or rest[group.end():].startswith(' багш') else ' ')
        floor = re.search(r'(?<![\w-])(-?\d{1,2})(?:\s*-?\s*р)?\s*(?:давхар(?:т|ын)?|-?д)(?!\w)', rest)
        if floor and int(floor.group(1)) in {room.floor for room in self.tables.rooms}:
            found['floor'] = int(floor.group(1))
            take(floor)
        for match in re.finditer(r'(?<![\w-])([0-9]{3,4}[а-я]?|в\d{1,2}[а-я]?)(?:\s*(?:тоот|өрөө)\w*)*(?!\w)', rest):
            if match.group(1) in self.rooms:
                found['room'] = self.rooms[match.group(1)].name
                take(match)
                break
        nth = NTH.search(rest)
        if nth:
            found['nth'] = int(nth.group('n')) if nth.group('n') else NUMBERS[nth.group('w')]
            take(nth)
        clock = CLOCK.search(rest)
        if clock:
            found['clock'] = clock.group('h') + (':' + clock.group('m') if clock.group('m') else '')
            take(clock)
        for holder, pattern in self.posts:
            match = pattern.search(rest)
            if match:
                found['person'] = holder
                take(match)
                break
        for name, pattern in self.offices:
            match = pattern.search(rest)
            if match and 'person' not in found:
                found['office'] = name
                take(match)
                break
        people = []
        while self.name_pattern is not None:
            match = next((one for one in self.name_pattern.finditer(rest)
                          # «даваа» is a day, «Даваа багш» a person.
                          if one.group('title') or one.group('initial') or not DAY.fullmatch(one.group())
                          and not any(word.start() <= one.start() < word.end() for word in WORD_NOT_NAME.finditer(rest))), None)
            if match is None:
                break
            holders = [name for name in self.given[match.group('given')]
                       if not match.group('initial') or name.casefold().startswith(match.group('initial') + '.')]
            people.append(holders)
            take(match)
        if people:
            found['people'] = people
        subject = next(((name, match) for name, pattern in SUBJECT_WORDS
                        for match in [re.search(r'(?<!\w)' + pattern + r'(?:ний|ийнх|ийн|ний?х|ны|д)?(?!\w)', rest)] if match), None)
        # «химийн багш» may mean the subject, «химийнх» the department: the department word wins below.
        if subject and subject[0] != 'Хими':
            found['subject'] = subject[0]
            take(subject[1])
        departments = []
        for name, short, pattern in self.departments:
            match = pattern.search(rest)
            if match:
                departments.append(name)
                take(match)
        if departments:
            found['dept'] = departments[0]
            if len(set(departments)) > 1:
                rest += ' ?several'
        day = DAY.search(rest)
        if day:
            found['day'] = re.sub(r'др$', 'дөр', day.group('near') or '') or day.group('week') + ' гараг'     # «өнөөдрийн»
            take(day)
        found['carry'] = bool(CARRY.search(_plain(coded)))
        if re.search(r'(?<!\w)тэнхим\w*', rest) and 'dept' not in found:
            found['dept_pointer'] = True
        found['person_pointer'] = bool(PERSON_POINTER.search(rest))
        if CLASS_POINTER.search(rest) and 'group' not in found:
            found['class_pointer'] = True
        before = BEFORE.search(rest)
        if before:
            found['before'] = True
            take(before)
        both = BOTH.search(rest)
        if both:
            found['both'] = True
            take(both)
        which = WHICH.search(rest)
        if which:
            found['which'] = 0 if which.group('first') else 1 if which.group('second') else 2 if which.group('third') else -1
            take(which)
        now = re.search(r'(?<!\w)(?:яг\s+)?одоо(?!\w)', rest)
        if now:
            found['now'] = True
            take(now)
        homeroom = re.search(r'(?<!\w)(?:' + dict(ASKS)['homeroom'] + r')(?!\w)', rest)
        if homeroom:
            found['asks'] = ['homeroom']
            take(homeroom)
        for name, pattern in RELATIONS:
            match = re.search(r'(?<!\w)(?:' + pattern + r')(?!\w)', rest)
            if match:
                found['relation'] = name
                take(match)
                break
        for name, pattern in ASKS:
            match = re.search(r'(?<!\w)(?:' + pattern + r')(?!\w)', rest.strip())
            if match and match.group().strip():
                rest = rest.strip()
                found.setdefault('asks', []).append(name)
                take(match)
        found['raw'] = _plain(coded).split()
        found['left'] = [word for word in rest.split() if word not in PARTICLES and not re.fullmatch(r'[-–—]+', word)]
        return found

    @staticmethod
    def _corrected(text):
        """(the message without the words that only correct the reply before it, whether there were any)."""
        rest, count = CORRECTION.subn('', text)
        while count and CORRECTION.match(rest):
            rest = CORRECTION.sub('', rest)
        ended = CORRECTION_END.sub('', rest)
        if ended != rest and re.search(r'\w', ended):
            rest, count = re.sub(r'(?<=\w)\s+гэж$', '', ended), count + 1
        rest = re.sub(r'^\s*би\s+(?=\S)', '', rest) if count else rest
        return (rest, True) if count and re.search(r'\w', rest) else (text, False)

    def _namesake(self, person, subject):
        """The one other person with this given name who teaches the subject."""
        if not person:
            return None
        fitting = [name for name in self.given.get(person.split('.')[-1].casefold(), []) if name != person and (
            subject.casefold()[:5] in self.staff[name].role.casefold()
            or any(lesson.teacher == name and subject.casefold() in lesson.subject.casefold() for lesson in self.tables.timetable))]
        return fitting[0] if len(fitting) == 1 else None

    @staticmethod
    def _past(focus, now=None):
        """The people the talk was about before the present one, the latest first."""
        past = ([focus['person']] if focus.get('person') else []) + list(focus.get('recent') or [])
        return [name for name in dict.fromkeys(past) if name != now][:4]

    # ---- people the tables tie to a thing -------------------------------------------------------------------------
    def _head(self, department):
        return next((person.name for person in self.tables.staff
                     if person.department == department and 'тэнхимийн эрхлэгч' in person.role.casefold()), None)

    def _director_assistant(self):
        found = [person.name for person in self.tables.staff if person.role.casefold() == 'захирлын туслах']
        return found[0] if len(found) == 1 else None

    def _homeroom(self, person):
        return next((one.group for one in self.tables.classes if one.teacher == person), None)

    def which_one(self, text, focus):
        """(names, ask) when «тэр багш» may be any of the many people the last answer named; else None."""
        focus = self.checked(focus)
        people = focus.get('people') or []
        if len(people) <= 3 or focus.get('main') or focus.get('person'):
            return None
        found = self._read(text)
        if not found.get('person_pointer') or found.get('left') or any(name in found for name in ('people', 'person', 'relation', 'office', 'group')):
            return None
        return people, (found.get('asks') or [None])[0]

    def _pick(self, found, focus):
        """One of the people the last answer named: by order, by department or by subject."""
        people = focus.get('people') or []
        if 'which' in found:
            index = found['which']
            return people[index] if people and -len(people) <= index < len(people) else None
        word = found.get('subject') or ''
        if focus.get('main') == 'choice' or (people and not focus.get('main')):
            fitting = [name for name in people if (found.get('dept') and self.staff[name].department == found['dept'])
                       or (word and word.casefold()[:5] in self.staff[name].role.casefold())]
            fitting = fitting or [name for name in people if word and any(
                lesson.teacher == name and word.casefold() in lesson.subject.casefold() for lesson in self.tables.timetable)]
            return fitting[0] if len(fitting) == 1 else None
        return None

    def item(self, name):
        """(question, focus) for one thing picked from a list of the talk: a staff member or a programme's department; else None."""
        name = (name or '').strip()
        if name in self.staff:
            return name + ' багш гэж хэн бэ?', self.checked(dict(person=name, main='person', ask='who'))
        stem = re.match(r'(компь?ютер|механик|барилг|цахилгаан|хими)\w*(?:\s+(?:инженер|ухаан)\w*)?(?=\s|$)', name.casefold())
        if stem is None or len(name.split()) > 4:
            return None
        depts = sorted({one.department for one in self.tables.staff if one.department.casefold().startswith(stem.group(1)[:5]) and 'тэнхим' in one.department.casefold()})
        return (depts[0] + 'ийн талаар танилцуулна уу.', self.checked(dict(dept=depts[0], main='dept', ask='about'))) if len(depts) == 1 else None

    def resolve(self, text, focus):
        """dict(question, focus, alone) for a message this module understands whole, else None. ``alone``: the message
        names its own thing and what it asks, so it needed no conversation."""
        if not isinstance(text, str) or not text.strip() or len(text) > 160 or len(text.split()) > 12:
            return None
        focus = self.checked(focus)
        course = re.fullmatch(r'(?:(?:тэгээд|тэгвэл|харин|за)\s+)?(\d)\s*-?\s*р?\s+курс\w*(?:\s+(?:нь|бол|чинь|яах|вэ))*', _plain(text))
        if course and focus.get('main') in ('dept', 'group') and focus.get('ask') in ('schedule', 'subjects'):
            # «барилгад ямар хичээл ордог вэ» → «1-р курст нь»: that department's class of the year.
            dept = focus.get('dept') or next((one.department for one in self.tables.classes if one.group == focus.get('group')), None)
            of = [one.group for one in self.tables.classes if one.department == dept and str(one.course) == course.group(1)]
            if len(of) == 1:
                return dict(question=of[0] + ' ангийн хуваарь ямар вэ?', focus=dict(dept=dept, group=of[0], main='group', ask='subjects'), alone=False)
        plain, corrected = self._corrected(text)
        found = self._read(plain)
        if corrected and any(name in found for name in ('people', 'person', 'group', 'office', 'dept', 'room', 'subject', 'which', 'before')):
            found['carry'] = True
            if 'subject' in found:      # «үгүй, физикийн багшийг асууж байна» after «И.Уянга»: the Уянга who teaches it
                namesake = self._namesake(focus.get('person'), found['subject'])
                if namesake:
                    found.pop('subject')
                    found['people'] = [[namesake]]
        elif corrected:
            found = self._read(text)
        asks = list(found.get('asks') or [])
        if 'jobs' in asks:
            asks = [ask for ask in asks if ask != 'where']      # «төгсөөд хаана ажиллах вэ» is no question about rooms (12/26)
        if found.get('now'):
            asks = ['now'] + [ask for ask in asks if ask not in ('where', 'schedule', 'staff', 'meet', 'free')]
        if (found['left'] and len(found.get('people') or []) < 2) or len([ask for ask in asks if ask not in ('where', 'meet', 'free', 'hours', 'who')]) > 2:
            return None
        people = found.get('people') or []
        posts = r'(мэргэжилтэн|менежер|нягтлан|дарга|мастер)'
        post = re.search(r'(?<!\w)хэн\s+нь\s+' + posts, _plain(text)) or re.fullmatch(posts + r'\s+нь(?:\s+хэн)?(?:\s+(?:бэ|вэ|юм))*', _plain(text))
        if post and focus.get('main') in ('office', 'room', 'dept') and not people:
            # «хэн нь мэргэжилтэн бэ» of an office just named: the one person there with that post
            named_there = focus.get('people') or [one.name for one in self.tables.staff if one.department == focus.get(focus['main'])]
            fitting = [name for name in named_there if post.group(1) in self.staff[name].role.casefold()]
            if len(fitting) == 1:
                return dict(question=fitting[0] + ' багш гэж хэн бэ?', focus=dict(focus, main='person', person=fitting[0], ask='who'), alone=False)
        several = [holders[0] for holders in people] if 1 < len(people) <= 3 and all(len(one) == 1 for one in people) else None
        if several:
            found['left'] = [word for word in found['left'] if word not in ('хоёр', 'хоёрын', 'хоёулаа', 'болон', 'ба', 'гурвын')]
        if several is None and (len(people) > 1 or any(len(holders) != 1 for holders in people)):
            holders = people[0] if len(people) == 1 else []
            known = [name for name in holders if name in (focus.get('people') or []) or name == focus.get('person')]
            if len(known) != 1:
                return None
            people = [known]
        entity = None
        if found['left']:
            return None
        if several:
            entity = ('people', several)
        elif people:
            entity = ('person', people[0][0])
        else:
            for kind in ('person', 'group', 'office', 'room'):
                if found.get(kind):
                    entity = (kind, found[kind])
                    break
        if entity is None and found.get('before'):
            past = [name for name in focus.get('recent') or [] if name != focus.get('person')] or [focus.get('person')]
            if past[0] is None:
                return None
            entity = ('person', past[0])
        elif found.get('before'):
            return None                     # «өмнөх захирал»: somebody the tables do not hold
        if 'subject' in found and asks[:1] == ['subjects'] and (entity is None and focus.get('person') or entity and entity[0] == 'person'):
            found.pop('subject')            # «тэр бас математик заадаг уу»: what that teacher teaches says it
            entity = entity or ('person', focus['person'])
        named = entity is not None or 'dept' in found or 'floor' in found or 'subject' in found
        ask = 'where' if 'where' in asks and asks[0] in ('meet', 'free', 'hours') else asks[0] if asks else None
        if found.get('relation') == 'class_teacher' and ask in (None, 'who') and focus.get('ask') == 'nth' and focus.get('subject') \
                and not named and not any(word.startswith('анги') for word in found['raw']):
            found.pop('relation')         # «2 дахь хичээл нь юу вэ» · «багш нь хэн бэ»: who teaches that lesson
            ask = 'taught_by'
        if found.get('relation') == 'head' and ask is None and not named and focus.get('main') == 'person' \
                and found['raw'][0] in ('тэр', 'энэ') and found['raw'][-1] in ('уу', 'үү', 'юм') and len(found['raw']) <= 4:
            found.pop('relation')         # «тэр эрхлэгч үү»: is this person the head; the person's own post says it
            ask = 'who'
        if ask == 'whom' and not named and focus.get('main') == 'office' and 'хэнтэй' in found['raw']:
            ask = 'staff'                 # «тэнд хэнтэй уулзах вэ»: the people of that office
        elif ask == 'whom':
            if not named or entity is None or entity[0] == 'group':
                return None               # «хэнд хандах вэ» alone asks about the topic before it (question_planner)
            ask = 'meet'
        if 'nth' in found:
            ask = 'nth'
        elif 'clock' in found and ask in (None, 'meet', 'free', 'now', 'schedule'):
            ask = 'clock'
        # «Физикийнх нь» after «Цэцгэн багш» (two people): the one it fits; «эхнийх нь», «хоёр дахь нь» by order.
        if entity is None:
            picked = self._pick(found, focus)
            if corrected and found.get('which') == 0 and focus.get('recent') and re.search(r'(?<!\w)(?:багш|хүн)', _plain(text)):
                picked = focus['recent'][-1]        # «үгүй, эхний багшийг»: the talk's first, not the last list's
            if picked:
                entity, named, ask = ('person', picked), False, ask or focus.get('ask') or 'who'
                found.pop('subject', None)      # it told the two apart; not a question about the subject's teachers
            elif 'which' in found and focus.get('main') == 'group' and found['which'] < 0:
                ask = 'end'                                          # «сүүлийнх нь хэдэд дуусах вэ»: that day's lessons
            elif 'which' in found and focus.get('main') == 'group' and found['which'] >= 0:
                found['nth'], ask = found['which'] + 1, 'nth'       # «эхнийх нь хэдэн цагт» of a class's day: its first lesson
            elif 'which' in found and found['which'] == 0 and re.search(r'(?<!\w)(?:багш|хүн)', _plain(text)) and focus.get('recent'):
                entity, named, ask = ('person', focus['recent'][-1]), False, ask or focus.get('ask') or 'who'      # the talk's first
            elif 'which' in found:
                return None
        if entity is None and 'dept' in found:
            entity = ('dept', found['dept'])
        if 'floor' in found and entity is None:
            if ask not in (None, 'staff', 'where') and not (focus and ask is None):
                return None
            return dict(question=f"{found['floor']}-р давхарт юу байдаг вэ?", focus=dict(focus), alone='floor')
        if 'subject' in found and (entity is None or entity[0] != 'group'):
            if found.get('relation') == 'class_teacher' or ask in ('staff', 'who') or re.search(r'багш', _plain(text)):
                return dict(question=self._subject_word(found['subject']) + ' багш нар хэн бэ?', focus={}, alone=True)
            if focus.get('group') and entity is None:
                entity = ('group', focus['group'])
            else:
                return None
        if entity is None and ask == 'next' and focus.get('nth') and focus.get('main') == 'group':
            found['nth'], ask = min(focus['nth'] + 1, 6), 'nth'
        if entity is None and ask == 'where' and focus.get('nth') and focus.get('ask') == 'nth' and focus.get('main') == 'group' \
                and not any(word.startswith('багш') for word in found['raw']):
            found['nth'], ask = focus['nth'], 'nth'         # «эхний хичээл нь юу вэ» · «хаана орох вэ»: that lesson's room
        if ask == 'where' and focus.get('ask') == 'lab' and entity and entity[0] == 'dept':
            ask = 'lab'                                     # «лаборатори хэд байдаг вэ» · «химийнх нь хаана вэ»
        if entity is None and ask == 'schedule' and focus.get('main') != 'person' and not focus.get('group') and len(_plain(text).split()) <= 4 and not found.get('person_pointer'):
            return dict(question='Ангийн хуваарийг хаанаас харах вэ?', focus=dict(focus, ask='schedule'), alone=True)
        alone = named and not (entity and entity[0] == 'group' and 'subject' in found) and (bool(asks) or 'relation' in found or 'nth' in found or 'clock' in found or 'day' in found)
        if entity is None:
            if (found.get('person_pointer') and found.get('relation') is None and not focus.get('person') and not focus.get('recent')
                    and focus.get('main') != 'dept' and (focus.get('group') or focus.get('past_group'))
                    and any(word.startswith('багш') for word in found['raw'])
                    and not (focus.get('ask') == 'taught_by' and focus.get('people'))):
                # «ЦИ-1» · «тэр багш хаана суудаг» gave the class's room (12/25): the one teacher a class has is its own.
                found['relation'] = 'class_teacher'
                focus = dict(focus, group=focus.get('group') or focus['past_group'])
            entity = self._pointed(found, focus, ask)
        if entity is None:
            return None
        if alone and ask in WEBSITE_ASKS and not found['carry']:
            return None                     # a whole question of its own: the stored answers read it as typed
        # A thing with no ask: the ask before it («харин Сарнай багш», «химийнх нь бол»), only when the wording carries on
        # or the chat had asked back; a bare name keeps the card it always had.
        relation = found.get('relation')
        day = found.get('day')
        if ask is None and relation is None:
            if day and focus.get('ask') in DAY_ASKS:
                ask = focus['ask']
            elif day:
                ask = 'schedule'
            elif found['carry'] or focus.get('main') in (None, 'choice'):
                ask, relation = focus.get('ask'), focus.get('relation')
                was = focus.get('person')
                if relation is None and focus.get('main') == 'person' and was:
                    # 12/25 review: «тэнхимийн эрхлэгч нь хэн бэ» · «хаана суудаг вэ» · «харин механик?» is the other
                    # department's head; «КУ-2 ангийн багш» · «үгүй КУ-3» the other class's teacher.
                    if entity[0] == 'dept' and entity[1] != self.staff[was].department and self._head(self.staff[was].department) == was:
                        relation = 'head'
                    elif entity[0] == 'group' and focus.get('group') and self.groups[focus['group']].teacher == was \
                            and ask in (None, 'who', 'email', 'phone', 'where', 'meet', 'floor'):
                        relation = 'class_teacher'
                if ask in ('nth', 'clock') and ask not in found:
                    if focus.get(ask) and entity[0] in ('group', 'person'):
                        found[ask] = focus[ask]         # «КУ-2 2-р цагт юу ордог вэ» · «харин КУ-3 бол»: the same hour
                    else:
                        ask = 'schedule'
                if entity[0] != 'dept' and relation == 'head':
                    relation = None
                day = focus.get('day') if ask in DAY_ASKS else None
                if ask is None and relation is None:
                    if not named or found['carry'] or not (entity[0] == 'person' or entity[0] == 'office' and 'тэнд' in found['raw']):
                        return None
                    ask, alone = 'who' if entity[0] == 'person' else None, True       # «тэнд сургалтын алба байдаг уу»
            elif named and entity[0] in ('person', 'office', 'room') and not day:
                ask, alone = 'who' if entity[0] == 'person' else None, True     # «нягтлан»: only when nothing else answers it
            else:
                return None
        elif not named and day is None and focus.get('day') and ('where' not in asks or ask in ('nth', 'clock')) and ask in ('free', 'meet', 'schedule', 'start', 'end', 'nth', 'clock', 'next', 'hours'):
            day = focus['day']
        made = self._words(entity, relation, ask, day, found, focus)
        if made is None:
            return None
        question, slots = made
        kept = {kind: focus[kind] for kind in KINDS if kind in focus}
        if slots.get('main') == 'group' and focus.get('main') in ('office', 'room'):
            kept.pop('person', None)        # the librarian goes with the library: «түүний имэйл» is now the class teacher's
        past = self._past(focus, slots.get('person'))
        if past:
            kept['recent'] = past
        new = dict(kept, **slots)
        if ask == 'nth' and 'nth' in found:
            new['nth'] = found['nth']
        if ask == 'clock' and 'clock' in found:
            new['clock'] = found['clock']
        if ask == 'taught_by' and focus.get('subject'):
            new['subject'] = focus['subject']
        if focus.get('people') and 'people' not in slots:
            new['people'] = focus['people']
        for name, value in (('ask', ask), ('relation', relation if relation in ('head', 'assistant') else None), ('day', day)):
            new.pop(name, None)
            if value:
                new[name] = value
        return dict(question=question, focus=new, alone=bool(alone))

    def _pointed(self, found, focus, ask):
        """What «тэр», «нь», «тэнд» or nothing at all points at."""
        relation = found.get('relation')
        if found.get('both') and focus.get('main') == 'group':
            return ('group', focus['group'])      # «тэд хаана хичээллэдэг вэ»
        if found.get('both') and relation != 'head':
            people = list(dict.fromkeys((focus.get('recent') or [])[:1] + ([focus['person']] if focus.get('person') else []))) or focus.get('people') or []
            if focus.get('main') == 'office' and ask in ('where', 'floor'):
                return ('office', focus['office'])
            if len(people) > 3:           # more than fit in one reply: the department's own list has their rooms and e-mails
                units = {self.staff[name].department for name in people}
                listed = len(units) == 1 and 'тэнхим' in min(units).casefold() and ask in (None, 'email', 'staff', 'who', 'where')
                return ('dept', min(units)) if listed else None
            return ('people', people) if len(people) > 1 else ('person', people[0]) if people else None
        if found.get('class_pointer') and relation != 'class_teacher' and (focus.get('group') or focus.get('past_group')):
            return ('group', focus.get('group') or focus['past_group'])
        if relation == 'class_teacher':
            if focus.get('main') == 'dept':
                return ('dept', focus['dept'])
            return ('group', focus['group']) if focus.get('group') else None
        if found.get('person_pointer'):
            if focus.get('ask') == 'taught_by' and focus.get('main') == 'group' and len(focus.get('people') or []) > 1:
                # «хэн заадаг вэ» named several teachers; «түүний имэйл» is none of them, least of all the class teacher.
                return ('people', focus['people']) if len(focus['people']) <= 3 else None
            if focus.get('main') == 'office' and focus.get('person') not in (focus.get('people') or [focus.get('person')]):
                return ('office', focus['office'])
            if focus.get('person'):
                return ('person', focus['person'])
            if 1 < len(focus.get('people') or []) <= 3 and not focus.get('main'):
                return ('people', focus['people'])      # «биеийн тамирын багш хэн бэ» named two → «тэр багшийн имэйл»
            if len(focus.get('people') or []) > 3 and not focus.get('main'):
                return None                             # «япон хэлний багш нар» named eight: which_one asks back
            if focus.get('group'):
                return ('group', focus['group'])
            if focus.get('recent'):
                # 12/25 review: «Б.Болормаа багш» · «номын сан хэдэн цагт …» · «тэр багшийн имэйл» gave the library's.
                return ('person', focus['recent'][0])
            if focus.get('past_group'):
                return ('group', focus['past_group'])
        if relation == 'head' or found.get('dept_pointer') or ask in ('count', 'lab', 'years', 'credits', 'jobs', 'about'):
            department = focus.get('dept') if focus.get('main') == 'dept' or not focus.get('person') else None
            department = department or (self.staff[focus['person']].department if focus.get('person') else None)
            department = department or (self.groups[focus['group']].department if focus.get('group') else None)
            return ('dept', department) if department and 'тэнхим' in department.casefold() else None
        main = focus.get('main')
        group = focus.get('group')
        if main == 'person' and re.search(r'(?<!\w)(?:тэр|энэ)\s+(?:алба|төв)', ' '.join(found['raw'])):
            unit = self.staff[focus['person']].department
            if any(unit == name for name, _ in self.offices):
                return ('office', unit)     # «албаны дарга хэн бэ» · «тэр албаны утас»
        if main == 'person' and group and ask == 'nth' and focus.get('ask') in ('taught_by', 'nth', 'where', 'email', 'who'):
            return ('group', group)     # «хэн багш ордог юм» · «даваа гарагийн 2 дахь цаг»: lessons are numbered for a class
        if main == 'person' and group and self.groups[group].teacher == focus['person'] and ask in (
                'schedule', 'start', 'end', 'nth', 'next') and 'тэр' not in found['raw'] \
                and focus.get('ask') not in ('schedule', 'free', 'start', 'end', 'now', 'subjects', 'next'):
            return ('group', group)     # «ангийн багш нь хэн бэ» · «маргааш хичээл хэдэн цагт эхлэх вэ»: the class's lessons
        return (main, focus[main]) if main in KINDS and focus.get(main) else None

    @staticmethod
    def _subject_word(subject):
        return subject + ('ний' if subject.endswith('хэл') else 'ийн')

    def _words(self, entity, relation, ask, day, found, focus):
        """(the full question, the new slots) or None when the tables have no such question."""
        kind, value = entity
        day_of = {'өнөөдөр': 'өнөөдөр', 'маргааш': 'маргааш', 'нөгөөдөр': 'нөгөөдөр'}
        when = day_of.get(day, (day + 'т') if day else None)
        if kind == 'people':
            made = [self._words(('person', name), None, ask or 'who', day, found, focus) for name in value]
            if None in made:
                return None
            return ' '.join(question for question, _ in made), dict(main='person', person=value[-1], people=list(value))
        # «эрхлэгч нь», «ангийн багш нь», «туслах нь»: the person first, then what is asked about them.
        if relation == 'head':
            department = (value if kind == 'dept' else self.staff[value].department if kind == 'person'
                          else self.groups[value].department if kind == 'group' else None)
            head = self._head(department)
            if head is None:
                return None
            question, slots = self._words(('person', head), None, ask or 'who', day, found, focus) or (None, None)
            return (question, dict(slots, dept=department)) if question else None
        if relation == 'assistant':
            if kind == 'person' and self.staff[value].role.casefold() in ('захирал', 'захирлын туслах'):
                name = self._director_assistant()
                return self._words(('person', name), None, ask or 'who', day, found, focus) if name else None
            department = value if kind == 'dept' else self.staff[value].department if kind == 'person' else None
            helpers = [person.name for person in self.tables.staff
                       if person.department == department and 'туслах багш' in person.role.casefold()]
            if len(helpers) == 1:
                made = self._words(('person', helpers[0]), None, ask or 'who', day, found, focus)
                return (made[0], dict(made[1], dept=department)) if made else None
            return self._words(('dept', department), None, 'staff', day, found, focus) if helpers else None
        if relation == 'class_teacher' and kind == 'group':
            teacher = self.groups[value].teacher
            if teacher not in self.staff:
                return None
            if ask in (None, 'who'):
                return value + ' ангийн багш хэн бэ?', dict(main='person', person=teacher, group=value)
            made = self._words(('person', teacher), None, ask, day, found, focus)
            return (made[0], dict(made[1], group=value)) if made else None
        if relation == 'class_teacher' and kind == 'dept':
            ask = ask or 'staff'
        if kind == 'person':
            return self._person_words(value, ask, when, found)
        if kind == 'group':
            return self._group_words(value, ask, when, found, focus)
        if kind == 'office':
            return self._office_words(value, ask, when, found)
        if kind == 'dept':
            return self._department_words(value, ask)
        if kind == 'room':
            slots = dict(main='room', room=value)
            offices = [service.name for service in self.rooms[value.casefold()].services if any(service.name == name for name, _ in self.offices)]
            if ask == 'hours' and len(offices) == 1:
                return self._office_words(offices[0], ask)[0], dict(slots, office=offices[0])     # «406» · «цаг»: the office there
            if ask in ('schedule', 'now', 'free', 'subjects', 'next', 'hours') or (when and ask is None):
                return f"{value} тоот {when or ('одоо' if ask == 'now' else 'өнөөдөр')} сул уу?", slots
            return (f'{value} тоот хаана вэ?', slots) if ask in (None, 'where', 'floor', 'staff', 'who', 'about') else None
        return None

    def _person_words(self, name, ask, when, found):
        teacher, slots = name + ' багш', dict(main='person', person=name)
        unit = self.staff[name].department
        if ask == 'hours' and any(unit == office for office, _ in self.offices):
            return self._office_words(unit, 'hours')[0], slots      # the librarian works while the library is open
        if ask == 'where' and re.search(r'өөр', ' '.join(found.get('raw') or [])):
            ask = 'staff'
        if ask in ('count', 'lab'):
            department = self.staff[name].department
            return self._department_words(department, ask) if 'тэнхим' in department.casefold() else None
        if ask == 'staff':              # who else sits there: the room's own card names them
            room = self.staff[name].room
            return (f'{room} тоот хаана вэ?', dict(slots, room=room)) if room.casefold() in self.rooms else None
        if ask == 'clock':
            return f"{teacher} {when or 'өнөөдөр'} {found['clock']} цагт завтай юу?", slots
        if ask == 'nth':
            return f"{teacher} {when or 'өнөөдөр'} хэзээ завтай вэ?", slots
        if ask == 'homeroom':
            group = self._homeroom(name)
            return teacher + ' гэж хэн бэ?', dict(slots, **({'group': group} if group else {}))
        if ask == 'schedule' and not when:
            return teacher + 'ийн хуваарь ямар вэ?', slots
        if ask in ('free', 'schedule', 'start', 'end', 'meet', 'hours', 'where', 'now', 'subjects') and when:
            return f'{teacher} {when} ' + ('хаана байх вэ?' if ask in ('where', 'now') else 'хэзээ завтай вэ?'), slots
        words = {'email': 'ийн имэйл юу вэ?', 'phone': 'ийн утас хэд вэ?', 'where': 'ийн өрөө хаана вэ?',
                 'floor': 'ийн өрөө хаана вэ?', 'now': ' одоо хаана байна вэ?', 'next': ' өнөөдөр хичээлтэй юу?',
                 'free': ' хэзээ завтай вэ?', 'hours': ' хэзээ завтай вэ?', 'start': ' өнөөдөр хичээлтэй юу?',
                 'end': ' өнөөдөр хичээлтэй юу?', 'meet': 'тай яаж уулзах вэ?', 'subjects': ' ямар хичээл заадаг вэ?',
                 'who': ' гэж хэн бэ?', 'about': ' гэж хэн бэ?', None: ' гэж хэн бэ?'}
        return (teacher + words[ask], slots) if ask in words else None

    def _group_words(self, group, ask, when, found, focus):
        slots = dict(main='group', group=group)
        if found.get('subject') and ask in (None, 'where', 'schedule', 'hours', 'start', 'free', 'who', 'staff'):
            return f"{group} ангийн {found['subject'].lower()} хэзээ ордог вэ?", slots
        if ask == 'nth':
            return f"{group} анги {when or 'өнөөдөр'} {found['nth']}-р цагт ямар хичээлтэй вэ?", slots
        if ask == 'clock':
            return f"{group} анги {when or 'өнөөдөр'} {found['clock']} цагт ямар хичээлтэй вэ?", slots
        if ask in ('email', 'phone', 'meet'):
            made = self._words(('group', group), 'class_teacher', ask, None, found, {})
            return (made[0], dict(made[1], group=group)) if made else None
        if ask == 'taught_by':
            subject = focus.get('subject')
            return (f'{group} ангийн {subject} хэзээ ордог вэ?', slots) if subject else None
        if ask in ('now', 'next') and when in (None, 'өнөөдөр'):
            return group + ' анги одоо ямар хичээлтэй вэ?', slots
        if ask in ('schedule', 'start', 'end', 'free', 'where', 'now', 'next', 'hours', 'subjects') and when:
            return f'{group} анги {when} ямар хичээлтэй вэ?', slots
        if ask in ('start', 'end', 'free', 'hours'):
            return group + ' анги өнөөдөр ямар хичээлтэй вэ?', slots
        if ask in ('schedule', 'subjects'):
            return group + ' ангийн хуваарь ямар вэ?', slots
        if ask is None and focus.get('main') == 'dept' and focus.get('ask') in ('schedule', 'subjects'):
            return group + ' ангийн хуваарь ямар вэ?', dict(slots, ask='subjects')     # «барилгад ямар хичээл ордог вэ» → «1-р курст нь»
        if ask in (None, 'where', 'floor', 'who', 'about'):
            return group + ' анги хаана хичээллэдэг вэ?', slots
        return None

    def _office_words(self, office, ask, when=None, found=None):
        slots = dict(main='office', office=office)
        short = office.rsplit(',', 1)[-1].strip()
        short = short[:1].upper() + short[1:]
        last = short.split()[-1].casefold()
        of = short + ('ны' if last == 'алба' else 'гийн' if last == 'сан' else 'ийн')
        said = ' '.join((found or {}).get('raw') or [])
        weekend = re.search(r'(?<!\w)(?:бямба|ням(?!\w|\.)|амралтын\s+өд)', said)
        if ask == 'open' or weekend and ask in (None, 'where', 'about', 'free', 'meet', 'now') or ask in ('hours', 'start', 'end', 'schedule') and (weekend or when in ('маргааш', 'нөгөөдөр')):
            # «Бямба гарагт номын сан хэдэн цагт ажилладаг вэ?» lost its day and got the weekday's hours (12/25 review).
            return short + (' бямба гарагт' if weekend else ' ' + when if when else ' өнөөдөр') + ' ажилладаг уу?', slots
        if ask in ('hours', 'free', 'start', 'end', 'schedule', 'clock', 'now', 'nth'):
            return short + ' хэдэн цагт ажилладаг вэ?', slots
        if ask in ('staff', 'who', 'count'):
            return (short + 'нд' if last == 'алба' else short + 'д') + ' хэн ажилладаг вэ?', slots
        if ask == 'email':
            return of + ' имэйл юу вэ?', slots
        if ask == 'phone':
            return of + ' утас хэд вэ?', slots
        return (short + ' хаана байдаг вэ?', slots) if ask in (None, 'where', 'floor', 'meet', 'about') else None

    def _department_words(self, department, ask):
        slots = dict(main='dept', dept=department)
        short = next((short for name, short, _ in self.departments if name == department), None)
        if short is None:               # a department the staff added under a new name: the tables find it, no short word yet
            return (department + 'ийн багш нар хэн бэ?', slots) if ask in ('staff', 'count', 'who') else None
        if ask == 'lab':
            return short + ' лаборатори хаана байдаг вэ?', slots
        if ask in ('staff', 'count', 'who', 'assistant', 'email'):
            return department + 'ийн багш нар хэн бэ?', slots
        if ask in ('where', 'floor', 'meet'):
            return department + ' хаана байдаг вэ?', slots
        programme = {'Химийн': 'Химийн инженер', 'Компьютерын': 'Компьютерын ухаан', 'Механикийн': 'Механик инженер',
                     'Барилгын': 'Барилгын инженер', 'Цахилгааны': 'Цахилгааны инженер'}.get(short)
        if programme is None:
            return None
        of = programme + ('ы' if programme.endswith('ухаан') else 'ийн')
        words = {'years': of + ' хөтөлбөр хэдэн жил суралцдаг вэ?', 'credits': of + ' хөтөлбөр хэдэн кредит вэ?',
                 'jobs': programme + (' мэргэжлээр' if programme.endswith('ухаан') else '') + ' төгсөөд ямар ажил хийдэг вэ?',
                 'fee': 'Сургалтын төлбөр хэд вэ?', 'about': of + ' хөтөлбөр юу заадаг вэ?',
                 'subjects': of + ' хөтөлбөр юу заадаг вэ?'}
        return (words[ask], slots) if ask in words else None

    # ---- after the answer ----------------------------------------------------------------------------------------
    def after(self, result, focus, read=None, asked=''):
        """The slots the next message is read against."""
        focus = self.checked(focus)
        answer = str(result.get('answer') or '')
        reason = str(result.get('reason_code') or '')
        people = [name for name in dict.fromkeys(FULL_NAME.findall(answer)) if name in self.staff]
        if read:
            new = dict(read['focus'])
        else:
            new = self._from_question(result, asked, focus)
            if new is None:
                return focus if focus else {}
        if reason in PEOPLE_ANSWERS and people:
            new['people'] = people[:MAX_PEOPLE]
            if len(people) == 1 and reason == 'reception_subject_teachers':
                new.update(main='person', person=people[0])     # «цахилгаан хэлхээний онол хэн ордог вэ» → «өрөө нь»
            if len(people) == 1 and new.get('main') in ('office', 'room'):
                new['person'] = people[0]
            elif new.get('main') in ('office', 'room') and new.get('person') not in people:
                new.pop('person', None)         # «сургалтын албаны хүн» · «тэр хүний имэйл» is nobody named before that office
            unit = self.staff[people[0]].department
            if not new.get('main') and any(unit == name for name, _ in self.offices):
                new.update(main='office', office=unit, person=people[0])     # «дотоод хяналт хэн хариуцдаг вэ»
                if len(people) > 1:
                    new.pop('person')
        elif reason in ONE_PERSON_ANSWERS and people and not read:
            new.update(main='person', person=people[0])
        if reason == 'reception_class_subject' and new.get('ask') == 'taught_by' and people:
            new.update(dict(main='person', person=people[0]) if len(people) == 1 else dict(people=people[:MAX_PEOPLE]))   # «хэн заадаг вэ»
        if reason in ('reception_class_now', 'reception_class_at') and new.get('group'):
            named = [(answer.index(subject), -len(subject), subject) for subject in self.subjects if subject in answer]
            if named:
                new['subject'] = min(named)[2]          # the lesson the next «хэн заадаг вэ» is about
                teachers = {lesson.teacher for lesson in self.tables.timetable if lesson.group == new['group'] and lesson.subject == new['subject']}
                if len(teachers) == 1 and teachers <= set(self.staff):
                    new['person'] = teachers.pop()      # «эхний цаг нь юу вэ» · «тэр багш хаана суудаг вэ»
        if reason == 'reception_purpose_lookup' and not read:
            rooms = [name for name in re.findall(r'(?<!\w)([0-9]{3,4}[А-Я]?|В\d{1,2}[А-Я]?)\s+тоот', answer) if name.casefold() in self.rooms]
            if len(set(rooms)) == 1:
                new.update(room=rooms[0], main=new.get('main') or 'room')
        if 'recent' not in new:
            past = self._past(focus, new.get('person'))
            if past:
                new['recent'] = past
        if not new.get('group') and (focus.get('group') or focus.get('past_group')):
            new['past_group'] = focus.get('group') or focus['past_group']
        card = re.match(r'([^:\n]{2,60}):\s*\d+-р давхар', answer)
        office = card.group(1).strip() if card and reason == 'reception_service_lookup' else None
        if reason == 'referral_office':
            office = str((result.get('referral') or {}).get('office') or '').split(' (')[0].strip()
        if office and any(name == office for name, _ in self.offices):
            new.update(main='office', office=office)
        return self.checked(new) or {}

    def _from_question(self, result, asked, focus):
        """Slots of a question answered the usual way; None keeps the old ones (nothing was found or understood)."""
        parts = [part.get('query') or '' for part in ((result.get('question_plan') or {}).get('parts') or [])] or [asked]
        found = self._read(parts[-1])
        first = self._read(asked)
        for name in ('person', 'group', 'office', 'dept', 'room', 'people', 'day', 'relation', 'asks', 'now'):
            if name not in found and name in first:
                found[name] = first[name]
        new = {}
        people = [holders for holders in found.get('people') or []]
        if found.get('dept'):
            new.update(main='dept', dept=found['dept'])
        for kind in ('room', 'office', 'group', 'person'):
            if found.get(kind):
                new.update({'main': kind, kind: found[kind]})
        if len(people) == 1:
            if len(people[0]) == 1:
                new.update(main='person', person=people[0][0])
            else:
                new.update(main='choice', people=people[0])
        asks = found.get('asks') or []
        if found.get('now'):
            asks = ['now'] + asks
        if new.get('main') == 'group' and found.get('relation') == 'class_teacher' and self.groups[new['group']].teacher in self.staff:
            new.update(main='person', person=self.groups[new['group']].teacher)
        if new.get('main') == 'dept' and found.get('relation') == 'head' and self._head(new['dept']):
            new.update(main='person', person=self._head(new['dept']))
        if new or not result.get('answer') or asks[:1] == ['lab']:       # «Тэнхимийн эрхлэгчийн имэйл»: the chat asks which department
            if asks:
                new['ask'] = asks[0]
            if found.get('relation') in ('head', 'assistant'):
                new['relation'] = found['relation']
            if found.get('day'):
                new['day'] = found['day']
        if not result.get('answer') and new.get('main') in KINDS and new['main'] == focus.get('main') and new[new['main']] == focus[new['main']]:
            return None                 # the same thing, nothing found: what was asked before stays
        if not any(kind in new for kind in KINDS) and new.get('main') != 'choice':
            # Nothing named: the chat asked back («Аль тэнхимийн …?») keeps what was asked; an answer about something else
            # ends the old subject; nothing found keeps it.
            if new.get('ask') == 'lab' or not result.get('answer') and not focus.get('main') and (new.get('ask') or new.get('relation')):
                return new
            return {} if result.get('answer') else None
        return new
