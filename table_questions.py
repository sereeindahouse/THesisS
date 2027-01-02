"""Questions that the school's own tables answer, one of each kind, offered by number to the model that reads messages (2026-12-28).

In yesterday's trial talks the reader (question_reader.py) understood «хичээл нь хэдэд эхэлдэг юм» and wrote a good question, but the
search did not know that wording and said «олдсонгүй» though the timetable holds the hour. The stored answers have no such gap: the
model names their number. So every office, department, post and room use of the tables gets a number too. Each question is tried on the
tables first, and only the answered ones are offered; the answer itself still comes from the tables when a visitor asks.
"""
import re

PREFIX = 'table:'
# What a visitor may mean → the wording the tables answer. The left side says all that the reply holds.
SCHOOL = (
    ('Хичээл өглөө хэдэн цагт эхэлж, хэдэн цагт тардаг вэ (цагийн хуваарь, эхний цаг)?', 'Хичээл хэдэн цагт эхэлдэг вэ?'),
    ('Сургууль хэдэн цагаас хэдэн цаг хүртэл ажилладаг вэ?', 'Сургууль хэдэн цагаас хэдэн цаг хүртэл ажилладаг вэ?'),
    ('Сургууль бямба, ням гарагт ажилладаг уу?', 'Сургууль бямба гарагт ажилладаг уу?'),
    ('Цайны цаг хэдээс хэд хүртэл вэ (бүх алба, оюутнууд)?', 'Цайны цаг хэдэн цагт вэ?'),
    ('Энэ улирлын хичээл хэзээ дуусах вэ, амралт хэзээ эхлэх вэ?', 'Энэ улирлын хичээл хэзээ дуусах вэ?'),
    ('Дараагийн улирлын хичээл хэдний өдөр эхлэх вэ, амралт хэзээ дуусах вэ?', 'Хаврын улирал хэзээ эхлэх вэ?'),
    ('Сургуульд ямар ямар анги, бүлэг байдаг вэ?', 'Ямар ангиуд байдаг вэ?'),
)
OFFICE = (
    ('{0} хаана байдаг вэ (өрөө, давхар, ажилтнууд, имэйл)?', '{0} хаана байдаг вэ?'),
    ('{0} хэдэн цагт нээж, хэдэн цагт хаадаг вэ?', '{0} хэдэн цагт ажилладаг вэ?'),
    ('{0}: хэн ажилладаг вэ, хэнтэй уулзах вэ?', '{0} хэн ажилладаг вэ?'),
    ('{0} бямба, ням гарагт ажилладаг уу, хэдэн цагт вэ?', '{0} бямба гарагт ажилладаг уу?'),
    ('{0} цайны цагаар ажилладаг уу, цайны цаг нь хэдээс хэд хүртэл вэ?', '{0} цайны цагаар ажилладаг уу?'),
)
DEPARTMENT = (
    ('{0}ийг хэн хариуцдаг вэ, эрхлэгч нь хэн бэ, хаана суудаг вэ, яаж уулзах вэ?', '{0}ийн эрхлэгчтэй яаж уулзах вэ?'),
    ('{0} хаана байдаг вэ (өрөө, лаборатори)?', '{0} хаана байдаг вэ?'),
    ('{0}ийн багш нар хэн бэ?', '{0}ийн багш нар хэн бэ?'),
)
POST = (
    ('{0} хэн бэ, хаана суудаг вэ, имэйл нь юу вэ?', '{0} хэн бэ?'),
    ('{0}тай яаж уулзах, цаг товлох вэ?', '{0}тай яаж уулзах вэ?'),
)
POSTS = ('Захирал', 'Захирлын туслах', 'Нягтлан бодогч')
ALONE = ('Эмч', 'Сэтгэл зүйч')          # an office of one person
SUBJECTS = ('Математикийн', 'Физикийн', 'Япон хэлний', 'Англи хэлний', 'Монгол хэлний', 'Биеийн тамирын')
_NO_PLACE = re.compile(r'^(?:анги|багш\s+нарын\s+өрөө|туршилтын\s+өрөө|хэлний\s+кабинет)$|алба|төв|захирал|эмч|сэтгэл\s+зүй|номын\s+сан', re.I)


def wordings(tables):
    """[(what a visitor may mean, the wording the tables answer), …]"""
    offices = dict.fromkeys(service.name for room in tables.rooms for service in room.services)
    departments = dict.fromkeys(person.department for person in tables.staff if person.department.endswith('тэнхим'))
    purposes = {}                       # «Модны лаб» and «модны лаб» are one
    for part in sorted(part.strip() for room in tables.rooms for part in (room.purpose or '').split('/')):
        purposes.setdefault(part.casefold(), part[:1].upper() + part[1:])
    made = list(SCHOOL)
    for office in offices:
        if office not in ('Захирал', *ALONE):
            made += [(asked.format(office), query.format(office)) for asked, query in OFFICE]
    made += [(f'{one} хаана байдаг вэ, хэн бэ?', f'{one} хаана байдаг вэ?') for one in ALONE]
    for name in departments:
        made += [(asked.format(name), query.format(name)) for asked, query in DEPARTMENT]
    for name in POSTS:
        made += [(asked.format(name), query.format(name)) for asked, query in POST]
    made += [(f'{subject} багш нар хэн бэ?', f'{subject} багш нар хэн бэ?') for subject in SUBJECTS]
    made += [(f'{purpose} хаана байдаг вэ?', f'{purpose} хаана байдаг вэ?') for purpose in purposes.values() if purpose and not _NO_PLACE.search(purpose)]
    return made


def offered(tables, answers):
    """[(id, question), …] of the wordings that ``answers`` (a wording → whether the tables answer it) accepts."""
    return [(PREFIX + query, asked) for asked, query in wordings(tables) if answers(query)]


def copied(text):
    """The tables' wording behind an offered question that the model wrote out instead of naming its number, or '': «Энэ улирлын хичээл
    хэзээ дуусах вэ, амралт хэзээ эхлэх вэ?» was searched as written and got «олдсонгүй» (1/2)."""
    bare = lambda one: re.sub(r'\W+', ' ', one).casefold().strip()
    return next((query for asked, query in SCHOOL if bare(text) in (bare(asked), bare(re.sub(r'\([^)]*\)', ' ', asked)))), '')


def query_of(name):
    """The wording behind an id made here, or '' for any other id."""
    return name[len(PREFIX):] if str(name or '').startswith(PREFIX) else ''
