"""Whole sections of the saved school pages as answers to open questions (2026-11-25).

A saved page is a small tree: the page's title, under it headings, under each heading its text. The website
path picks single sentences, which answers «how much» or «when» but not an open question such as «Hub Center
гэж юу вэ?» or «Механик инженерийн тэнхимийн оюутны үйл ажиллагааны талаар»: the visitor got one tile of a page, or
«мэдээлэл олдсонгүй», though a whole section says it (the user, 11/25: answers are too short). Here a question
that names a node of that tree is answered with the whole section in the page's own words.

It is a navigation step, not a ranking of similar text, and it is strict on purpose:

1. the question must ask for a description («… гэж юу вэ?», «…-ийн талаар», «… ямар … вэ?», «… байдаг уу?», or a
   bare name), not for a value (хэд, хэзээ, хэн, хаана …) and not whether something may be done («… болох уу?»);
2. every content word of the question must be in the section's names — page title, heading, the label printed
   above the heading, the heading it stands under. A question of four or more content words may have one of them
   in the section's text instead. So «Номын сан ямар цагаар ажилладаг вэ?» does not get the library's section;
3. the question must say at least half of the section's own heading, and a question of one word all of it; a
   section meant by the label above its heading must have that label said whole. So «Хамгаалалт байдаг уу?» is
   not «Хүүхэд хамгааллын ажил», and «Механик инженерийн тэнхимийн талаар» names a page, not one of its sections
   (the stored overview answers that);
4. of the sections that pass, the one whose own name the question says most fully is meant; when sections of two
   pages are equally named the question does not say which, and nothing is shown. A page of the site itself is
   preferred to a news item about the same thing.

Two words are the same word when both the keys of their stems and the words as written agree (same_word below):
«газрын» meets «газар», but «зөвлөгөө» is not «зөвлөл». Nothing is generated, and every question this step does
not match is left as it was.

The sections are cut by tools/build_website_sections.py from the saved HTML (its heading tags) and stored in
runtime/website-sections.json (not in Git: it is the school's page text) with the corpus ID they were cut from;
a file cut from another corpus is not used.
"""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import unicodedata

from mongolian_morphology import light_stem

SECTIONS_PATH = 'runtime/website-sections.json'
MAX_ANSWER_CHARS = 1400
# Words that say nothing about which section is meant: question words, courtesy, the school's own name.
_GENERIC = frozenset('''юу вэ бэ уу үү юм ямар яаж хэрхэн хэн хаана хэзээ хэд хэдэн аль гэж гэдэг гэсэн нь бол болох болно болдог
    байдаг байна байгаа байх бий талаар тухай хэлж хэлнэ хэлээч өгөөч өгнө өгөх танилцуулна танилцуулаач танилцуулга
    мэдээлэл мэдээллийг дэлгэрэнгүй товч тайлбарлана тайлбарлаж манай танай танайх энэ тэр ба болон мөн эсвэл их маш
    сургууль сургуулийн сургуульд сургуулиас шмтк коллеж коллежийн шинэ монгол технологийн nmct та би надад бидэнд
    уучлаарай сайн хийдэг хийх авах хэрэгтэй зэрэг гэх мэт үзье харуулна харуулаач уна юү'''.split())
# The forms of a question that asks what something is, what there is, or to be told about it.
_DESCRIBE = re.compile(
    r'(?:гэж|гэдэг|гэдэг\s+нь)\s+юу|(?<!\w)юу\s+(?:вэ|бэ|хийдэг|байдаг|юм)|(?<!\w)ямар(?!\w)|талаар|тухай|танилцуул|'
    r'(?<!\w)(?:байдаг|байгаа|байна|бий)\s+(?:уу|юу|юү|үү)(?!\w)')
_ASKS = re.compile(r'(?<!\w)(?:уу|үү|юу|юү|вэ|бэ)\s*[?.!]*\s*$|\?')
# A value is asked for: the website path and its typed checks answer that, not a section.
_VALUE = re.compile(r'(?<!\w)(?:хэд|хэдэн|хэддүгээр|хэдий|хэдийд|хэзээ|хэн|хэнд|хэнтэй|хэнээс|хаана|хаашаа|хаанаас|аль|яаж|хэрхэн)(?!\w)|'
                    r'утас|мэйл|шуудан|(?<!\w)хаяг|дугаар|\d')
_WHAT = re.compile(r'(?:гэж|гэдэг|гэдэг\s+нь)\s+юу|талаар|тухай|танилцуул')
_NEWS = re.compile(r'/(?:news|events)/')
_VOWELS = frozenset('аэиоуөүяеёюыaeiouy')


@dataclass(frozen=True)
class Section:
    url: str
    version: int
    title: str
    heading: str
    text: str
    retrieved_at: str = ''
    label: str = ''      # the small label printed above the heading («ЯПОНД АЖИЛД ОРОХ ЗАМ»)
    parent: str = ''     # the heading this one stands under


def is_document(section):
    """A rule of the school kept chapter by chapter, not a page."""
    return re.search(r'\.(?:png|jpe?g|pdf)$', section.url) is not None


def _words(text):
    return re.findall(r'[^\W\d_]{2,}', unicodedata.normalize('NFC', text or '').casefold())


def _skeleton(text):
    """The first two letters, then the consonants: a vowel falls out before an ending («газар» / «газрын»)."""
    return text[:2] + ''.join(letter for letter in text[2:] if letter not in _VOWELS)


def stem(word):
    """What a word is compared by: (key of its light stem, skeleton of the word as written)."""
    word = word.casefold()
    return _skeleton(light_stem(word))[:6], _skeleton(word)


def same_word(one, other):
    """Two forms of one word. The stem keys must be equal or, from four letters on, one must open the other
    («дадл» from «дадлагын», «дадлг» from «дадлага»; «үйл» is not «үйлдвэр»). And the words as written must
    agree the same way, because the stemmer also cuts what is no ending: «зөвлөгөө» and «зөвлөл» share the
    stem key «зөвл», but «зөвлг» and «зөвлл» do not open one another (code review, 11/25)."""
    key, other_key = one[0], other[0]
    if key != other_key and not (len(key) >= 4 and len(other_key) >= 4
                                 and (key.startswith(other_key) or other_key.startswith(key))):
        return False
    return one[1].startswith(other[1]) or other[1].startswith(one[1])


def content_stems(text):
    """What the words that name something are compared by (see stem), in order, each once."""
    return list(dict.fromkeys(stem(word) for word in _words(text) if word not in _GENERIC))


def _held(term, keys):
    return term in keys or any(same_word(term, key) for key in keys)


def _said(keys, wanted):
    """How much of a name (its keys) the question's words say, from 0 to 1."""
    return sum(_held(key, wanted) for key in keys) / len(keys) if keys else 0.0


def describes(query):
    """Whether the question asks what something is or to be told about it (or is a bare name)."""
    text = unicodedata.normalize('NFC', query or '').casefold()
    if _VALUE.search(text):
        return False
    return _DESCRIBE.search(text) is not None or _ASKS.search(text) is None


def asks_what(query):
    """«… гэж юу вэ?», «…-ийн талаар», «…-ийн тухай», or a bare name: the question is the name of a thing and
    nothing else. («… байдаг уу?» and «… ямар … вэ?» describe too, but a stored answer often answers them
    more directly — «Тийм. …».)"""
    text = unicodedata.normalize('NFC', query or '').casefold()
    return describes(query) and (_WHAT.search(text) is not None or _ASKS.search(text) is None)


class SectionIndex:
    def __init__(self, sections=(), corpus_id=None):
        # A rule's chapters are shown by school_rules.py and used in a talk about them; the search for a page's section
        # by its heading leaves them out.
        self.documents = [section for section in sections if is_document(section)]
        self.sections, self.corpus_id = [section for section in sections if not is_document(section)], corpus_id
        self._heading = [frozenset(content_stems(section.heading)) for section in self.sections]
        self._label = [frozenset(content_stems(section.label)) for section in self.sections]
        self._names = [heading | label | frozenset(content_stems(section.title + ' ' + section.parent))
                       for heading, label, section in zip(self._heading, self._label, self.sections)]
        self._body = [frozenset(content_stems(section.text)) for section in self.sections]
        self._pages = {}        # a word -> the pages that hold it (named_item)
        self._spoken = [_spoken(' '.join((section.title, section.heading, section.text))) for section in self.sections]

    def __bool__(self):
        return bool(self.sections)

    @classmethod
    def from_file(cls, root, corpus_id=None):
        """The stored sections, when they were cut from the corpus now served (``corpus_id``); otherwise none."""
        try:
            data = json.loads((Path(root) / SECTIONS_PATH).read_text(encoding='utf-8'))
            if data.get('schema_version') != 1 or (corpus_id is not None and data.get('corpus_id') != corpus_id):
                return cls()
            return cls([Section(**item) for item in data['sections']], data.get('corpus_id'))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return cls()

    def find(self, query):
        """The one section a describing question names, with why; None when it names none, or several pages'."""
        terms = content_stems(query)
        if not self.sections or not 1 <= len(terms) <= 8 or not describes(query):
            return None
        wanted, passed = frozenset(terms), []
        for index, section in enumerate(self.sections):
            names = self._names[index]
            outside = [term for term in terms if not _held(term, names)]
            if outside and (len(terms) < 4 or len(outside) > 1 or not _held(outside[0], self._body[index])):
                continue
            # How fully the question says the section's own name: its heading, or the whole label above it.
            said = max(_said(self._heading[index], wanted),
                       1.0 if self._label[index] and _said(self._label[index], wanted) == 1.0 else 0.0)
            if said < (1.0 if len(terms) == 1 else 0.5):
                continue
            passed.append((said, not outside, -len(section.text), -index))
        if not passed:
            return None
        passed.sort(reverse=True)
        best = passed[0]
        rivals = [row for row in passed if row[:2] == best[:2]]
        standing = [row for row in rivals if not _NEWS.search(self.sections[-row[3]].url)]
        if standing and len(standing) < len(rivals):
            best, rivals = standing[0], standing
        section = self.sections[-best[3]]
        series = None
        if any(self.sections[-row[3]].url != section.url for row in rivals):
            series = news_series([self.sections[-row[3]] for row in rivals])
            if series is None:
                return None
            section = series[0]
        return dict(section=section, terms=terms, said=round(best[0], 2), all_named=best[1], candidates=len(passed),
                    news=_NEWS.search(section.url) is not None,
                    whole=all(len(item.text) <= MAX_ANSWER_CHARS for item in (series or [section])),
                    intro=section.heading.casefold() == section.title.casefold(), series=series)


    def _says(self, index, word):
        return _speaks(word, self._spoken[index])

    def _pages_with(self, word):
        if word not in self._pages:
            self._pages[word] = {section.url for index, section in enumerate(self.sections) if self._says(index, word)}
        return self._pages[word]

    def named_item(self, query):
        """The one news item a question names, when picking a sentence of it failed (2026-12-23).

        A news item says one thing in several places: its title and date, a sentence, a list («1-р байр — …»). «Сагсан
        бөмбөгийн тэмцээнд хэн түрүүлсэн бэ?» or «Сейф трэк компанитай хамтран ажилладаг уу?» found the right item, but no
        single sentence held every word, so the visitor was told that nothing is known. Here the short item is shown
        whole. It must be plain which item is meant, or nothing is shown (a wrong news item is worse than «олдсонгүй»):

        1. every word of the question that names something stands in the item (a verb may be missing);
        2. one of those words is rare (at most RARE_PAGES saved pages hold it) and names the item: it stands in its title or
           is written there as a name («Текарто», “Сейф трэк”, «Фүкүяма»; not «машин» in a report on parked cars); or the
           item's title holds them all («Эцэг эхийн хурал»); or, asked about working together, one sentence of the item
           on that holds them all («… ШУА, Биологийн хүрээлэнтэй хамтын ажиллагааны санамж бичиг байгууллаа»);
        3. exactly one item passes, and no page of the site itself holds all those words;
        4. the question asks no price, amount, place, phone or future date, and not whether the school offers something
           («… байдаг уу?»): a past event does not tell that. «Хэзээ» only of something past: the item prints its date."""
        text = unicodedata.normalize('NFC', query or '').casefold()
        if not self.sections or _NOT_AN_EVENT.search(text) or (_WHEN.search(text) and not _WHEN_PAST.search(text)):
            return None
        text = _CASE_AFTER_HYPHEN.sub(' ', text)
        text = re.sub(r'(?<!\w)энэ\s+(?:хичээлийн\s+)?жил\w*', ' ', text)        # when, not what (12/25)
        wanted = []             # what the item must hold: a stem, or a pattern for a name with two spellings
        for pattern, spelling in _SAME_NAME:
            if pattern.search(text):
                wanted.append(spelling)
                text = pattern.sub(' ', text)
        words = [word for word in _words(text) if word not in _GENERIC and word not in _ASKED_ABOUT]
        named = [word for word in words if not (len(word) >= 5 and _VERB_END.search(word))]
        terms = list(dict.fromkeys(named))
        rare = [term for term in terms if 1 <= len(self._pages_with(term)) <= RARE_PAGES]
        names = [spelling for spelling in wanted if spelling is not _TOGETHER and spelling is not _COMPANY]
        if not 1 <= len(terms) + len(wanted) <= 8:
            return None
        passed = [index for index, section in enumerate(self.sections)
                  if all(self._says(index, term) for term in terms)
                  and all(spelling.search(section.title + '\n' + section.heading + '\n' + section.text) for spelling in wanted)]
        if _TOGETHER in wanted and terms:
            passed = [index for index in passed if any(
                _TOGETHER.search(part) and _held_all(terms, part) for part in _sentences(self.sections[index].text))] or passed
            certain = any(_TOGETHER.search(part) and _held_all(terms, part)
                          for index in passed for part in _sentences(self.sections[index].text))
        else:
            certain = False
        rare = [term for term in rare if any(_named_there(term, self.sections[index]) for index in passed)]
        if not (rare or names or certain):
            passed = [index for index in passed if len(terms) >= 2 and _held_all(terms, self.sections[index].title)]
        elif len(terms) + len(wanted) == 1 and (len(self._pages_with(terms[0])) != 1 if terms else True):
            return None
        if len({self.sections[index].url for index in passed}) != 1:
            return None
        section = self.sections[passed[0]]
        if not _NEWS.search(section.url) or len(section.text) > MAX_ANSWER_CHARS:
            return None
        if _WHEN.search(unicodedata.normalize('NFC', query).casefold()) and news_date(section) is None:
            return None
        if _WINNER.search(text) and not _RANKED.search(section.text):
            return None
        said = round(_said(frozenset(content_stems(section.title)), frozenset(content_stems(query))), 2)
        return dict(section=section, terms=terms, said=said, all_named=True, candidates=1, news=True, whole=True,
                    intro=section.heading.casefold() == section.title.casefold(), series=None)

    def news_list(self, query):
        """The newest news items, one line each with its date: of the whole site («Сүүлийн үеийн мэдээ юу байна?») or of
        the agreements signed with other organisations («Ямар байгууллагуудтай санамж бичиг байгуулсан бэ?»). Lines are
        the item's title and its own first sentence, or the sentence that names the agreement. None for another question."""
        text = ' '.join(unicodedata.normalize('NFC', query or '').casefold().split())
        agreements = _AGREEMENTS.search(text) is not None
        if not agreements and _LATEST_NEWS.search(text) is None:
            return None
        rows = []
        for section in self.sections:
            date = news_date(section) if re.search(r'/news/', section.url) else None
            if date is None:
                continue
            sentences = [part for part in _sentences(section.text)
                         if len(part.split()) >= 4 and not _DATE_LINE.match(part.casefold())]
            if agreements:
                sentences = [part for part in sentences if _SIGNED.search(part)]
            if sentences and len(sentences[0]) <= 320:
                rows.append((date, section, sentences[0]))
        rows.sort(key=lambda row: row[0], reverse=True)
        return [dict(section=section, date='%d.%02d.%02d' % date, sentence=sentence, agreement=agreements, total=len(rows))
                for date, section, sentence in rows[:NEWS_LIST_LIMIT]] or None


def _plain(word):
    """A short word without its case ending, two letters or more left («эхийн» → «эх», «паркаар» → «парк»)."""
    cut = _CASE_END.sub('', word)
    return cut if 2 <= len(cut) <= 5 else word


def _sentences(text):
    return [' '.join(part.split()) for part in re.split(r'(?<=[.!?])\s+|\n+', text or '') if part.strip()]


def _spoken(text):
    """The words of a text for _speaks: the stems by the first three letters, and the short words without an ending."""
    words = set(_words(text))
    opened = {}
    for word in words:
        opened.setdefault(word[:3], set()).add(stem(word))
    return opened, frozenset(map(_plain, words))


def _speaks(word, spoken):
    """Whether a text holds a word: a form of it that opens with the same three letters («билээ» shares the stem key of
    «биологийн»), or, for a short word the stemmer leaves whole («эхийн», «паркаар»), the word without its case ending
    («эх», «парк»), letter for letter."""
    opened, plain = spoken
    return _plain(word) in plain or _held(stem(word), opened.get(word[:3], frozenset()))


def _named_there(word, section):
    """Whether an item names itself with the word: in its title, or in its text as a name (in quotes, or with a capital
    letter inside a sentence)."""
    if _speaks(word, _spoken(section.title + ' ' + section.heading)):
        return True
    text = section.text or ''
    for found in re.finditer(r'[^\W\d_]{2,}', text):
        if not found.group()[0].isupper() or not _speaks(word, _spoken(found.group())):
            continue
        before = text[:found.start()].rstrip(' \t')
        if before and (before[-1] in '“"«„\'' or before[-1] not in '.!?…\n•-–—:'):
            return True
    return False


def _held_all(words, text):
    """Whether one title or sentence holds every one of the words."""
    spoken = _spoken(text)
    return all(_speaks(word, spoken) for word in words)


_CASE_END = re.compile(r'(?:(?<=и)а[рс]|ийн|ын|аар|ээр|оор|өөр|аас|ээс|оос|өөс|тай|тэй|той|ийг|ыг|р|д|т)$')
RARE_PAGES = 3
NEWS_LIST_LIMIT = 6
# Asked, but not named by the item in the same word: the reason, the results, what was talked about.
_ASKED_ABOUT = frozenset('яагаад юуны юунд дүн дүнг хэддүгээр үр зорилго шалтгаан сүүлд саяхан манайх манайд'.split())
_VERB_END = re.compile(r'(?:с[аэоө]н|д[аэоө]г|л[аэоө]{2}|[аэоөиу]?х|ж|ч)$')
_CASE_AFTER_HYPHEN = re.compile(r'-(?:т[аэо]й|ыг|ийг|ын|ийн|н[ыи]й?|д|т|[аэоө]{2}с|р[уү]{2})(?!\w)')
_NOT_AN_EVENT = re.compile(r'(?<!\w)(?:хэд|хэдэн|хэдийн|хаана|хаашаа|хаанаас|яаж|хэрхэн|ирэх|дараагийн|маргааш|өнөөдөр|одоо)(?!\w)|'
                           r'(?<!\w)(?:байдаг|байгаа|байна|бий|болох|болдог|боломжтой)\s+(?:уу|юу|юү|үү|вэ|бэ|юм)(?!\w)|'
                           r'утас|мэйл|шуудан|(?<!\w)хаяг|үнэ|(?<!хө)төлбөр|(?<!\w)элс')
_WHEN = re.compile(r'(?<!\w)(?:хэзээ|хэдийд)(?!\w)')
_WHEN_PAST = re.compile(r'(?<!\w)(?:хэзээ|хэдийд)\s+(?:\w+\s+){0,2}?\w+с[аэоө]н(?!\w)')
_WINNER = re.compile(r'түрүүл|(?<!\w)ял(?:с|ж)|аварга|хэддүгээр\s+байр')
_RANKED = re.compile(r'\d\s*-?\s*р\s+байр|түрүүл|(?<!\w)ял(?:с|ж)|аварга|шалгар|цом', re.I)
_TOGETHER = re.compile(r'хамтын\s+ажиллагаа|хамтран\s+ажилла|хамтарс|санамж\s+бичиг', re.I)
_COMPANY = re.compile(r'(?<!\w)(?:ХХК|ХК|компани)', re.I)
# A name the visitor and the page may write differently: (as asked, as it may stand on the page).
_SAME_NAME = (
    (re.compile(r'(?<!\w)(?:шутис|шинжлэх\s+ухаан\s+технологийн\s+их\s+сургууль)\w*'),
     re.compile(r'(?<!\w)ШУТИС|Шинжлэх\s+ухаан,?\s+технологийн\s+их\s+сургууль', re.I)),
    (re.compile(r'(?<!\w)(?:хааис|хөдөө\s+аж\s+ахуйн\s+их\s+сургууль)\w*'),
     re.compile(r'(?<!\w)ХААИС|Хөдөө\s+аж\s+ахуйн\s+их\s+сургууль', re.I)),
    (re.compile(r'хамтын\s+ажиллагаа\w*|хамтран\s+ажилла\w*|хамтар\w*|санамж\s+бичиг\w*'), _TOGETHER),
    (re.compile(r'(?<!\w)(?:ххк|хк|компани)\w*'), _COMPANY),
)
_LATEST_NEWS = re.compile(r'(?:сүүлийн\s+(?:үеийн|сарын|долоо\s+хоногийн|өдрүүдийн)|сүүлийн|шинэ|шинээр\s+гарсан)\s+(?:ямар\s+)?мэдээ(?!лэл|лл)|(?<!\w)(?:ямар|юу)\s+(?:шинэ\s+)?мэдээ\s+(?:байна|гарсан)|'
                          r'^\s*мэдээ\s+юу\s+байна|'
                          # 12/25: «Мэдээ байгаа юу?», «Ямар нэг мэдээ бий юу?», «Сургуулийн мэдээ».
                          r'^\s*(?:сургуулийн\s+)?(?:ямар\s+нэг\s+)?мэдээ(?:\s+(?:байна|байгаа|бий|гарсан|байдаг)\s+(?:уу|юу|юү))?\s*[?.!]*\s*$')
_AGREEMENTS = re.compile(r'^\s*хамтын\s+ажиллагааны\s+(?:мэдээ(?:лэл)?|талаар(?:\s+мэдээлэл)?|тухай)\s*[?.!]*\s*$|'
                         r'(?:ямар|аль|хэнтэй|хэдэн)\s+(?:\w+\s+){0,3}?санамж\s+бичиг|санамж\s+бичиг\s+байгуулсан\s+(?:\w+\s+)?(?:байгууллага|газр)')
_SIGNED = re.compile(r'санамж\s+бичиг[^.!?]*байгууллаа', re.I)
_MONTHS = ('нэгдүгээр', 'хоёрдугаар', 'гуравдугаар', 'дөрөвдүгээр', 'тавдугаар', 'зургадугаар', 'долдугаар',
           'наймдугаар', 'есдүгээр', 'аравдугаар', 'арван нэгдүгээр', 'арван хоёрдугаар')
_DATE_LINE = re.compile(r'(\d{4})\s+оны\s+(' + '|'.join(sorted(_MONTHS, key=len, reverse=True)) + r')\s+сарын\s+(\d{1,2})')
SERIES_LIMIT = 3


def news_date(section):
    """The date a news item prints under its title, as (year, month, day); None when it prints none."""
    found = _DATE_LINE.search(unicodedata.normalize('NFC', section.text or '').casefold())
    return (int(found.group(1)), _MONTHS.index(found.group(2)) + 1, int(found.group(3))) if found else None


def news_series(sections):
    """Equally named sections that are news items under one title («Хамтын ажиллагааны мэдээлэл», «Төгсөгчдийн
    карьерын мэдээлэл» are posted again and again): the question names the series, not one item, so the newest items
    are shown, each with its own date, newest first. Anything else that ties is still no answer (rule 4).
    None unless every tied section is a news item with the same heading and a printed date."""
    if (len(sections) < 2 or any(not _NEWS.search(item.url) for item in sections)
            or len({unicodedata.normalize('NFC', item.heading).casefold() for item in sections}) != 1
            or len({item.url for item in sections}) != len(sections)
            or any(news_date(item) is None for item in sections)):
        return None
    return sorted(sections, key=news_date, reverse=True)[:SERIES_LIMIT]


_VIEWS = re.compile(r'(?<=\d)[ \t]+\d+[ \t]+үзсэн(?=\s|$)')


def section_text(section, limit=MAX_ANSWER_CHARS):
    """The section as shown: its name and its page, then its text; a long text is cut at a line's end."""
    same = section.heading.casefold() == section.title.casefold()
    place = section.title if same else section.heading + ' (' + section.title + ')'
    # «2026 оны арван нэгдүгээр сарын 19 83 үзсэн»: the page's view counter runs into the date (12/23).
    body = _VIEWS.sub('', section.text)
    if len(body) > limit:
        cut = body.rfind('\n', 0, limit)
        body = body[:cut if cut > limit // 2 else limit].rstrip() + '\n…'
    return place + '\n' + body


def holds(section, text):
    """Whether every line of ``text`` that says something stands in the section word for word."""
    flat = ' '.join(section.text.split()).casefold()
    lines = [' '.join(line.strip(' •-–').split()).casefold() for line in str(text or '').split('\n')]
    lines = [line for line in lines if len(line) >= 20]
    return bool(lines) and all(line in flat for line in lines)
