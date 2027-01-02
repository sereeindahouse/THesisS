"""Rules shown in the chat itself: the school's own ones whole, and how a student is graded (2026-12-26).

The user, 12/26: «оюутныг ямар журмаар үнэлдэг вэ» was answered «… элсүүлэх журмын бүрэн эхийг доорх хуудсуудаас үзнэ үү»: another
rule, and only the place where it stands. A visitor comes for the information.

``Rules.find`` answers three kinds of question, from texts only (config/school-rules.json; no model):

1. A rule asked for by its name («элсэлтийн журам», «олимпиадын удирдамжийг харуул»): its full text, part by part. The text is
   the transcription kept with the school's pages (CORE/document_corpus.py), cut into chapters by ``chapters``.
2. How students are graded. The school publishes no rule of its own for this. Every college writes its own on the basis of the
   national model rule (А/144, 2024), so the asked part of that rule is told, and it is said that it is the national one.
3. A rule the school has not published: said plainly, with the rules that can be shown here.
"""
import json
from pathlib import Path
import re

from talk_memory import _FILLER, _family, _nouns, plain

CONFIG = 'config/school-rules.json'
ROOT = Path(__file__).resolve().parent
_RULE = re.compile(r'(?<!\w)(?:журам|журм|дүрэм(?!т)|дүрм(?!т)|удирдамж)\w*')
# Words beside a rule's name that ask to see it, not something it says.
_SHOW = frozenset('''байдаг бий байна бн бна бга бгаа байгаа байх уу үү юу вэ бэ юм ямар нь гэж гэдэг талаар тухай сургууль сургуулийн танай манай коллеж коллежийн
    шмтк оюутан оюутны авах хаана хаанаас үзэх олох уншиж унших үзэж болох болно хэрэгтэй бүх бүтэн эх эхийг эхээр нийтэлсэн журмаа 2026 2027 2026-2027 оны
    хичээлийн жилийн жилд аль ба болон шинэ монгол технологийн дагуу мөрддөг'''.split())
# «тэр чинь танай сургуулийн журам юм уу» about the grading just told.
_OWN = re.compile(r'(?:(?:тэр|энэ|дээрх|тэгвэл|харин|үнэхээр)\s+)*(?:(?:чинь|нь)\s+)?(?:танай|манай|шмтк|сургуулийн|коллежийн)\S*(?:\s+(?:сургуулийн|коллежийн|өөрийн|чинь))*\s+'
                  r'(?:журам|дүрэм)\w*(?:\s+(?:юм|мөн|байна|гэсэн|үг))*\s+(?:уу|үү|юу)')
_LETTERS = str.maketrans('авсдф', 'abcdf')
_LETTER = re.compile(r'(?<![\w+-])([+-]?)([a-dfавсдф])([+-]?)\s+(?:дүн\w*|үнэлгээ\w*|авах\w*|авбал|авъя|авмаар|болохын|гаргах\w*)(?!\w)')
_STUDENT = r'(?:оюутн|оюутан|сурагч|суралцагч|сурлаг|мэдлэг|хичээл|шалгалт|биднийг|намайг|дүн)\w*'
_GRADES = r'(?<!\w)(?:үнэл(?!эмл|эм)|дүгн)\w*'
_GRADING = re.compile('|'.join((
    r'(?<!\w)' + _STUDENT + r'\s+(?:\S+\s+){0,5}?' + _GRADES,
    _GRADES + r'\s+(?:журам|журм|дүрэм|дүрм|систем|аргачлал|шалгуур|арга)\w*',
    r'(?<!\w)дүн(?:г|гээ|гийн|гийг|гүүд|гүүдийг)?\s+(?:яаж|хэрхэн|юугаар|ямар\s+\w+)\s*(?:гар|тав|бод|тооц|өг)\w*',
    r'(?<!\w)(?:яаж|хэрхэн)\s+дүн\w*\s+(?:гар|тав|бод|тооц|өг)\w*',
    r'(?<!\w)дүнгийн\s+(?:систем|журам|журм|шалгуур|хуваарь)\w*',
    r'(?<!\w)үсгэн\s+(?:үнэлгээ|дүн)', r'(?<!\w)голч\w*(?:\s+(?:дүн|оноо)\w*)?\s+(?:нь\s+)?(?:(?:яаж|хэрхэн)\s+)?(?:бод|тооц|гар)\w*',
    r'(?<!\w)голч\w*(?:\s+(?:дүн|оноо)\w*)?\s+(?:гэж|гэдэг)\s+', r'(?<!\w)(?:wf|вф|f|ф)\s+(?:үнэлгээ|дүн|гэж|гэдэг|авбал|авсан)',
    r'(?<![\w+-])[+-]?[a-dfавсд][+-]?\s+(?:дүн\w*|үнэлгээ\w*|авах\w*|авбал|авъя|авмаар)(?!\w)', r'(?<!\w)gpa\w*',
    r'(?:шалгалт(?:ад|анд|д|т|аа)|хичээл(?:д|дээ|ээ))\s+(?:(?:бас|мөн|дахиад|ахиад|дахин)\s+)?(?:ун(?:а)?(?:вал|чихвал|сан|аад)|тэнцэхгүй)', r'(?<!\w)ирц\w*\s+(?:\S+\s+){0,2}?(?:шаардлага|хувь|хэд|яаж)',
    r'(?:\d+|хэд(?:эн)?|олон)\s+удаа\s+(?:тасал|хоцор|хоцр|таслал)\w*', r'(?<!\w)хичээл(?:ээ|ээсээ|ийг|д)?\s+(?:тасал|таслаад|таслах|суухгүй|явахгүй)\w*',
    r'(?<!\w)дүн\w*\s+(?:\S+\s+){0,4}?(?:тэнц|унах|унана|давах)\w*', r'(?<!\w)(?:дахин|нөхөн)\s+шалгалт\w*\s+(?:\S+\s+)?(?:өг\w*\s+(?:болох|болдог|болно|боломж)|байдаг|байгаа|бий|авдаг|авах\s+уу|яаж|хэрхэн)', r'(?<!\w)ирц\w*\s+(?:\S+\s+)?хүрэхгүй', r'(?<!\w)голч\w*.{0,25}\s(?:төгс|хас)\w*',
    r'(?<!\w)\d{2,3}\s*(?:оноо|хувь)\w*\s+(?:авбал\s+|авсан\s+бол\s+|бол\s+|нь\s+)?(?:ямар|аль|хэдэн)\s+(?:дүн|үнэлгээ|үсэг|голч)',
)))
# Entrance exams, teachers, the school's own accreditation and whatever is asked in Japan are graded by other rules.
_OTHER = re.compile(r'элс(?:элт|эх|эн|үүл)|ярилцлаг|олимпиад|эсс[эе]|багш(?:ийг|\s+нарыг|ийн\s+(?:ажл|үнэл|ур))|чанар|итгэмжл|сургуул(?:ийг|ийн\s+(?:үнэл|үйл))|компани|'
                    r'хөтөлбөрийг|төслийг|хоол|тэтгэлэг|тэтгэлг|япон|дадлаг|эеш|jlpt|eju|жолоо|ерөнхий\s+шалгалт|тоёохаши|нагаока|чиба|анги\s+танхим')
# Said of an entrance exam as often as of a lesson's: only outside a talk about admission.
_EITHER = re.compile(r'шалгалт\w*\s+(?:(?:бас|мөн|дахиад|ахиад|дахин)\s+)?(?:уна|унса|тэнцэхгүй)|(?:дахин|нөхөн)\s+шалгалт')
_PARTS = (      # what of grading is asked, the first that fits
    # «F авбал яах вэ» asks what follows, not which points it is (12/27).
    ('fail', re.compile(r'(?<!\w)[fф]\s+(?:дүн\s+)?ав\w*\s+(?:бол\s+|тохиолдолд\s+)?(?:яа|юу\s+бол|дахин|хас|хичээл)')),
    ('letter', re.compile(_LETTER.pattern + r'.*(?<!\w)(?:хэд|хэдэн)(?!\w)')),
    ('better', re.compile(r'(?:сайжруул|ахиул|өсгө|нэмэгдүүл)\w*')),
    ('excused', re.compile(r'(?<!\w)(?:өвч|өвд|хүндэтгэн|чөлөөтэй|цэрэг|цэргий)\w*|шалгалт\w*\s+(?:\S+\s+)?(?:ороогүй|орж\s+чад|орохгүй|суугаагүй|амжаагүй)|^(?!.*(?:уна|(?<!\w)[fф]\s)).*нөхөн\s+шалгалт')),
    ('letter', _LETTER),
    ('fail', re.compile(r'хэд(?:эн)?\s+удаа$|хэд\s+хэд\s+удаа|унавал|уна?сан|унаад|унахаар|уначих|дахин|дахиж|дахиад\s+(?:үз|өг|суд|шалг)|нөхөн|хангалтгүй|(?<!\w)[fф]\s+(?:ав|дүн|үнэл|гэ)|тэнцэхгүй|тэнцээгүй')),
    ('absent', re.compile(r'(?<!\w)(?:wf|вф)(?!\w)|(?<!\w)ирц|(?<!\w)тас(?:ал|л)\w*|(?:суухгүй|явахгүй|очихгүй|ирэхгүй|суугаагүй|яваагүй)|(?<!\w)хоц(?:ор|р)\w*|оролцоо|идэвх')),
    ('degree', re.compile(r'(?:голч|gpa).{0,30}(?:төгс|хас)|(?:төгс|хас).{0,30}(?:голч|gpa)')),
    ('gpa', re.compile(r'(?<!\w)(?:голч|gpa)')),
    ('pass', re.compile(r'(?<!\w)унах|(?<!\w)унана|унадаг|тэнцэ|тэнцд|тооцов|доош|доод|босго|давах')),
    ('scale', re.compile(r'үсг|үсэг|(?<!\w)оноо|хувь(?!\w)|дүнгийн\s+хуваарь|(?<!\w)a\+?\s+(?:дүн|ав)|(?<!\w)а\+?\s+(?:дүн|ав)')),
    ('method', re.compile(r'(?:бичгээр|аман|бичгийн|тестээр)|шалгалт(?:аар|ыг|ын)?\s+(?:яаж|хэрхэн|ямар)')),
)

# The words a short question may hold and still be about the grades just told («хэдээс доош бол унах вэ», «голч нь?»).
_OF_GRADING = re.compile(r'[a-fавсдф][+-]?|[+-]?[a-fавсдф]|wf|вф|gpa|\d+|(?:дүн|оноо|голч|үнэлгээ|босго|үсэг|үсг|хувь|шалгалт|хичээл|ирц|оролцоо|идэвх|удаа|унал|доод|доош|дээш|дээд|муу|'
                         r'сайн|онц|хангалтгүй|хангалттай|дахин|дахиж|дахиад|нөхөн|нөхөж|журам|журм|дүрэм|дүрм|систем|бичгээр|аман|тест|улирал|улирл|жил|тасал|тасл|таслал|хоцор|хоцр|оюутан|оюутн|'
                         r'сурагч|багш|сургууль|манай|танай|тооцо|голчоо|кредит|нийт|тухайн|ямарваа|нэг|хоёр|гурав|уна|хас|ахиул|сайжруул|өсг|төгс|авах|авбал|авсан|үзэж|үзэх|яах|шалтгаан|өвч|чөлөө|цэрэг|цэрг)\w*')


def _config():
    try:
        return json.loads((ROOT / CONFIG).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def chapters(url, passages):
    """A rule's saved passages under its chapters' names: [(heading, text)], in the rule's own order."""
    names = next((rule['chapters'] for rule in _config().get('rules', ()) if url in rule['urls']), {})
    found = {}
    for passage in passages:
        place = passage['locator']
        mark = re.search(r'(?<!\w)([IVX]+)\.\d', place)
        name = names.get(mark.group(1) if mark else place.split(',')[0]) or re.sub(r'^х\.\d+,\s*', '', re.sub(r'\s*\(.*\)$', '', place))
        found.setdefault(name, []).append(passage['text'].strip())
    return [(name, '\n'.join(texts)) for name, texts in found.items()]


class Rules:
    def __init__(self, documents=(), config=None):
        self.config = config if config is not None else _config()
        self.grading = self.config.get('grading') or {}
        self.rules = []
        for rule in self.config.get('rules', ()):
            parts = [section for url in rule['urls'] for section in documents if section.url == url]
            if parts:
                self.rules.append(dict(rule, sections=parts))

    def find(self, question, *, graded=False, office='', cited=(), admission=False):
        """dict(answer, citations, whole, reason) or dict(message, offers, reason), or None for another question.
        ``graded``: the talk is about grading already («хэдээс доош бол унах вэ», «голч нь?»); ``office``: where the school's
        own rule is asked for; ``cited``: the pages the talk's last answers came from, for «тэр журмыг нь харуулаач»."""
        said = plain(question)
        if not said or len(said) > 200:
            return None
        if graded and re.fullmatch(r'(?:тэгвэл\s+|харин\s+)?[+-]?[a-dfавсдф][+-]?\s+(?:нь\s+)?(?:хэд|хэдэн\s+\w+)(?:\s+(?:вэ|бэ|юм))*', re.sub(r'[?？.!]+', '', question.casefold()).strip()):
            return self._graded(*[re.sub(r'(?<=[a-dfавсдф+-])\s', ' дүн ', question.casefold(), count=1)] * 2, graded, office)      # «B+ hed ve»
        if not _RULE.search(said) and re.search(r'(?<!\w)ирц\w*\s+(?:\S+\s+){0,3}?(?:мэд|хар|шалга|үз|хяна|ав|асуу)\w*', said):
            return None                     # a parent asking how to see it: an office, not the grading rule
        if re.search(r"(?<!\w)(?:дахин|дахиж|дахиад)\s+(?:хэл|харуул|бич|тайлбарл|асуу)", said):
            return None
        if admission and not graded and _EITHER.search(said):
            return self._named(said, graded, cited)
        if graded and self.grading and _OWN.fullmatch(said):
            return dict(answer=f'Үгүй, энэ нь улсын журам: {self.grading["title"]} ({self.grading["order"]}). Сургууль бүр үүнд үндэслэн өөрийн '
                               'журмаа гаргадаг. ШМТК өөрийн үнэлгээний журмаа сайтдаа нийтлээгүй' + (f'; асуух газар: {office}.' if office else '.'),
                        whole=self._law(), citations=[self._cite()], reason='grading_rule')
        return self._graded(said, question, graded, office) or self._named(said, graded, cited)

    # -- a rule by its name
    def _named(self, said, graded=False, cited=()):
        if not _RULE.search(said) or not self.rules:
            return None
        rest = [word for word in _RULE.sub(' ', said).split() if word not in _SHOW and word not in _FILLER and word not in ('чинь', 'минь', 'юм') and not _family(word)]
        for rule in self.rules:
            named = re.compile('(?:' + rule['named'] + r')\w*')
            if named.search(said) and all(named.fullmatch(word) or word == 'оюутан' for word in rest):
                return self._whole(rule)
        if len(rest) > 2 or re.search(r'зөвл|хүсэлт|(?<!\w)(?:хэрхэн|яаж)(?!\w)', said) or any(re.search(rule['named'], said) for rule in self.rules):
            return None
        name = ' '.join(rest)
        if not name and graded:             # «буруу байна, журам байгаа, харуул» after how students are graded
            return dict(whole='ШМТК оюутнаа үнэлэх өөрийн журмыг сайтдаа нийтлээгүй. Үндэслэх ёстой улсын журам нь:\n' + self._law(),
                        citations=[self._cite()], reason='grading_rule')
        if not name:
            for url in cited:
                rule = next((rule for rule in self.rules if url in rule['urls']), None)
                if rule:
                    return self._whole(rule)
        return dict(message=(f'«{name[:1].upper() + name[1:]}» дүрэм, журмыг сургууль сайтдаа нийтлээгүй байна. ' if name else 'Оюутны дотоод дүрэм, журмыг сургууль сайтдаа '
                             'нийтлээгүй байна. ') + 'Дараах дүрмийг эндээс бүтнээр нь уншиж болно:',
                    offers=[rule['ask'] for rule in self.rules] + list(self.config.get('elsewhere', ())), reason='rule_not_published')

    @staticmethod
    def _whole(rule):
        title = rule['sections'][0].title
        text = '\n'.join(f'{section.heading}\n{section.text}' for section in rule['sections'])
        return dict(whole=f'{title}\n{text}', reason='school_rule_text',
                    citations=[dict(document_id=section.url, version=section.version, title=section.title, source_url_or_filename=section.url,
                                    locator=section.heading, retrieved_at=section.retrieved_at, approval_status='draft')
                               for section in rule['sections']])

    # -- how a student is graded
    def _graded(self, said, question, within, office):
        if not self.grading or _OTHER.search(said):
            return None
        part = next((name for name, pattern in _PARTS if pattern.search(said)), None)
        if not _GRADING.search(said) and not (within and part and all(_OF_GRADING.fullmatch(word) for word in _nouns(said)[0])):
            return None                     # «төлбөрийн хөнгөлөлт хэдэн хувь вэ» after the grades is no question of grades
        clause, scale = self.grading['clauses'], self.grading['scale']
        rows = ['• ' + ' · '.join(f'{points}: {letter} ({number})' for points, letter, number in scale[start:start + 3])
                for start in range(0, len(scale), 3)]
        asked = [int(number) for number in re.findall(r'(?<!\d)(\d{1,3})(?=\s*(?:оноо|хувь|%))', question.casefold()) if int(number) <= 100]
        band = next((row for row in scale for points in asked[:1]
                     if int(row[0].split('–')[0]) <= points <= int(row[0].split('–')[1])), None)
        if band and part not in ('fail', 'absent'):
            lines = [f'{asked[0]} оноо бол {band[1]} дүн, голч оноо {band[2]}.', *rows]
        elif part in ('letter', 'better'):
            named = next(reversed(list(_LETTER.finditer(question.casefold()))), None)   # the last one said: the talk before may name another
            letter = named.group(2).translate(_LETTERS).upper() if named else ''
            fitting = [row for row in scale if letter and row[1].strip('+-') == letter]
            exact = [row for row in fitting if row[1] == (named.group(1) or named.group(3)) + letter] if named and part == 'letter' else []
            exact = exact + [row for row in fitting if row not in exact] if exact else fitting
            lines = [f'{exact[0][1]} дүн бол {exact[0][0]} оноо, голч оноо {exact[0][2]}.'] if exact else ['60 ба түүнээс дээш оноо авбал тэнцэнэ.']
            lines += [f'• {letter_} — {points} оноо, голч оноо {number}' for points, letter_, number in exact[1:]]
            if part == 'better':
                lines = [clause['Хавсралт, R'].replace('. (Repeat)', '.').replace('боломжоор хангах тэмдэглэгээ', 'боломжоор хангана (R тэмдэглэгээ)'),
                         'Үүнийг ШМТК хэрхэн хийдгийг сайтдаа нийтлээгүй байна.']
        elif part == 'excused':
            lines = ['Хүндэтгэн үзэх шалтгаанаар явцын үнэлгээ дутуу, эсвэл шалгалтад ороогүй бол багш I тэмдэглэнэ. Нөхөн шалгуулах хугацаанд шалгуулж дүнгээ гаргуулна.',
                     'Нөхөн шалгалтын хугацаа, ямар шалтгааныг хүндэтгэхийг сургууль бүр өөрөө тогтооно. ШМТК үүнийг сайтдаа нийтлээгүй байна.']
        elif part == 'fail':
            lines = ['0–59 оноо авбал F буюу хангалтгүй дүн; тэр хичээл судалсанд тооцогдохгүй.',
                     'Дахин шалгалт өгөх, хичээлээ дахин үзэхийг улсын журам тогтоодоггүй, сургууль өөрийн журамдаа заах ёстой (2.12). ШМТК энэ '
                     'журмаа сайтдаа нийтлээгүй байна.']
        elif part == 'absent':
            lines = ['Хичээлийн аль нэг хэлбэрийн 1/3-ээс илүүд суугаагүй бол багш WF тавина: F дүнтэй адил тооцож, тэр хичээлийг дахин судална.',
                     'Хэдэн удаа тасалвал ямар арга хэмжээ авахыг ШМТК сайтдаа нийтлээгүй байна.', clause['2.2']]
        elif part == 'degree':
            lines = ['Төгсөх, эсвэл хасагдахад хамаарах голч онооны босгыг сургууль бүр өөрөө тогтооно (3.5).',
                     'ШМТК ийм босгыг сайтдаа нийтлээгүй байна. Төгсөлтийн голч оноонд зөвхөн амжилттай дүгнэгдсэн хичээл орно.']
        elif part == 'gpa':
            lines = ['Голч оноо: хичээл бүрийн голч оноог багц цагаар (кредитээр) нь үржүүлж нэмээд, нийт багц цагт хуваана (3.2).',
                     'Голч дүн: мөн адил, голч онооны оронд 100 онооны дүнг авна (3.3).', *rows]
        elif part == 'pass':
            lines = ['60 ба түүнээс дээш оноо авбал тэнцэнэ. 0–59 оноо бол F буюу хангалтгүй.', 'Зарим хичээлд сургууль үүнээс өндөр доод оноо тогтоож болно (2.7).']
        elif part == 'method':
            lines = [clause['2.11'], clause['2.2']]
        else:
            lines = ['Оюутныг хичээл бүрээр 100 хүртэл оноогоор үнэлж, үсгэн дүн, голч оноо тавина.', *rows, '• 60-аас доош оноо бол тэнцэхгүй (F).',
                     '• ' + clause['2.2'], '• Үнэлэх үндсэн арга нь бичгийн шалгалт; сургууль өөр арга хослуулж болно.']
        # What was asked stands first, already named as the national rule; that the school's own is not published comes after it.
        first = 'Улсын журмаар ' + (lines[0] if re.match(r'[+-]?[A-F]\s', lines[0]) else lines[0][:1].lower() + lines[0][1:])
        if part == 'fail' and re.search(r'дахин|дахиад|нөхөн|хэд(?:эн)?\s+удаа', said):
            first, lines = lines[1], ['', 'Улсын журмаар ' + lines[0]]
        own = 'Энэ нь сургууль бүрийн үндэслэдэг улсын үлгэрчилсэн журам. ШМТК өөрийн журмаа сайтдаа нийтлээгүй' + (f'; асуух газар: {office}.' if office else '.')
        if part == 'fail':
            own = f'Асуух газар: {office}.' if office else ''
        return dict(answer='\n'.join(line for line in [first, *lines[1:], own] if line), whole=self._law(), citations=[self._cite()], reason='grading_rule')

    def _law(self):
        return (f'{self.grading["title"]} ({self.grading["order"]}):\n'
                + '\n'.join(f'{number}. {text}' for number, text in self.grading['clauses'].items()))

    def _cite(self):
        return dict(document_id='national-grading-rule', version=1, title=f'{self.grading["title"]} ({self.grading["order"]})',
                    source_url_or_filename=self.grading['url'], locator='', retrieved_at=self.grading['retrieved_at'], approval_status='draft')
