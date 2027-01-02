"""The stored answer a message means, when nothing else answered it (2026-12-26).

Six testers held 48 untidy talks with the chat. Of the 98 replies they were unhappy with, 37 said «мэдээлэл олдсонгүй» although the
school's texts hold the answer, and under many of them the chat itself offered the very question it had not understood («Япон хэл
мэдэхгүй орж болох уу?» under «япон хэл огт мэдэхгүй бол яах вэ»). The nearest stored questions were only offered, because closeness
of meaning alone says too little in short Mongolian sentences. ``best`` therefore asks for evidence in words, both ways:

* everything the message names, and every act it asks about, stands in the stored question or its answer;
* everything the stored wording names stands in the message or was spoken of in this talk, so «хэддүгээр курсээс» is Japanese only
  in a talk about Japanese;
* the kind of question is the same: a value asked for (a day, a sum, a number) is in the answer, «яаж» gets steps, «хаана» a place.

The visitor sees how the message was read («Ингэж ойлголоо: …»). ``slang`` writes out students' short words. No model, no text of its
own: it only chooses among the stored questions.
"""
import re

from answer_types import expected_value, value_supported
from talk_memory import STEPS, _KIND_OF_VALUE, _does, _held, _key, _keys, _nouns, _tokens, plain

# Who asks and small words of talk: they name no matter («манай хүү барилгын инженер гэж байна тэр ямар вэ»).
_ASIDE = frozenset('''заавал хүү хүүд хүүгээ хүүхэд хүүхдээ хүүхдийг хүүхдэд хүүхдүүд охин охиноо охинд дүү дүүгээ ээж аав эцэг эх маань минь огт ерөөсөө эсвэл
    эсхүл гадаа сайн уучлаарай сонирхдог сонирхож сонирхоод сонссон сонсоод очоод ирээд гэвэл гээд байж юмсан жишээ жишээлбэл хамаагүй зүгээр
    энд тэнд тийшээ ийшээ тэндээс тэрний түүнд тэрэнд тэрнээс түүний тэдний тэдэнд тэгвэл одоогоор ойрд ядаж танайд манайд танайхан сургууль коллеж коллежид коллежийн шмтк
    яах яадаг яана яасан дараа сургуульд сургуулийн сургуулиас орох ороход орохын орж ороод элсэх элсээд гэхээр үеэр үед байвал болвол болдог чухал гол голдуу ихэвчлэн'''.split())
# What a stored wording may add without having been said: it is true of any question to this school.
_GENERAL = frozenset(map(_key, '''оюутан оюутны сургалт хичээл элсэлт элсэх суралцах сурах боломж онцлог тухай танилцуулах тайлбарлах
    шаардлага журам жил нийт өдөр үздэг заах хийх олгох авах өгөх үргэлжлэх'''.split()))
# And only when the message or the talk is about a field of study: «эмч байдаг уу» is no question about a profession taught here.
_FIELD = frozenset(map(_key, 'мэргэжил хөтөлбөр тэнхим чиглэл инженер'.split()))
_OF_FIELD = re.compile(r'(?<!\w)(?:анги|мэргэж|хөтөлбөр|тэнхим|чиглэл|инженер|сур[ад]|суралц|заа|курс|компьютер|механик|барилг|цахилгаан|хими|электрон)')
_ACT_FORM = re.compile(r'(\w*[аэоө]х)(?:[аэоө]д|[аэоө][аэоө]р|ийн|ын|ийг|ыг|тай|тэй|той)|(\w{3,}[жч])')
_BEGINS = re.compile(r'(?:эхл|эхэл|дуус|болох|болдог|явагд|зохион)\w*')
_ASKS = {name: re.compile(pattern) for name, pattern in dict(
    count=r'(?<!\w)(?:хэд|хэдэн|хэддүгээр|хичнээн)(?!\w)', when=r'(?<!\w)(?:хэзээ|хэдийд|хэдэд|хэдээс|(?:хэддүгээр|хэдэн|аль)\s+сар\w*)(?!\w)', where=r'(?<!\w)(?:хаана|хаанаас|хаашаа)(?!\w)',
    who=r'(?<!\w)(?:хэн|хэнд|хэнтэй|хэнээс)(?!\w)', which=r'(?<!\w)(?:ямар|аль)(?!\w)',
    how=r'(?<!\w)(?:яаж|хэрхэн)(?!\w)', why=r'(?<!\w)яагаад(?!\w)').items()}
_WORTH = re.compile(r'(?<!\w)(?:цалин|төлбөр|хураамж|үнэ|хөнгөлөлт)')
_WHAT = re.compile(r'(?<!\w)(?:юу|юуг)\s+(?!вэ|бэ|юу)(\w{3,})')
_NEEDS = re.compile(r'(?<!\w)(?:хэрэгтэй|шаард)')
_YES_NO = re.compile(r'(?<!\w)(?:уу|үү|юу|юмуу)\s*[?？.!]*\s*$')
_FORMS = tuple((re.compile(asked), re.compile(told)) for asked, told in (
    (r'(?<!\w)(?:яаж|хэрхэн)(?!\w)', r'(?<!\w)(?:яаж|хэрхэн)(?!\w)'),
    (r'(?<!\w)(?:хаана|хаашаа|хаанаас)(?!\w)', r'(?<!\w)(?:хаана|хаашаа|хаанаас|байршил|хаяг)'),
    (r'(?<!\w)(?:хэн|хэнд|хэнтэй|хэнээс)(?!\w)', r'(?<!\w)(?:хэн|хэнд|хэнтэй|хэнээс)(?!\w)'),
    (r'(?<!\w)яагаад(?!\w)', r'(?<!\w)яагаад(?!\w)'),
    (r'(?<!\w)(?:хэзээ|хэдийд|хэдэнд)(?!\w)', r'(?<!\w)(?:хэзээ|хэдийд|(?:хэддүгээр|хэдэн|аль)\s+сар|хугацаа|өдөр)'),
))
_SUM = re.compile(r'(?<!\w)(?:төлбөр|хураамж|үнэ|цалин|мөнгө)\w*\s+(?:нь\s+)?(?:хэд|хэдэн\s+төгрөг|хэр)(?!\w)')
_MONEY = re.compile(r'\d[\d\s,.]*\s*(?:төгрөг|₮|¥|иен|мянга|сая)|\d\s*%')

_PROGRAMME_WORD = r'(?:мэргэжил|мэргэжл|анги|чиглэл|хөтөлбөр|тэнхим|инженер|оюутн|сур(?:д|а|ч)|[1-5]\s*-?\s*(?:р|дугаар|дүгээр)?\s+курс)'
_SLANG = tuple((re.compile(pattern, re.I), full) for pattern, full in (
    (r'(?<!\w)т[эе]нх[эи]?м(?=(?:ийн|д|ээс|т|чинь)?(?!\w))', 'тэнхим'), (r'(?<!\w)б(?:н|на|йна)(?!\w)', 'байна'), (r'(?<!\w)б(?:г|йг)а(?:а)?(?!\w)', 'байгаа'), (r'(?<!\w)бд(?:а)?г(?!\w)', 'байдаг'),
    (r'(?<!\w)комп(?:ю|у|ьу)т[еэ]р', 'компьютер'), (r'(?<!\w)хд(?!\w)', 'хэд'), (r'(?<!\w)бх(?!\w)', 'байх'), (r'(?<!\w)хдэн(?!\w)', 'хэдэн'), (r'(?<!\w)хз(?!\w)', 'хэзээ'),
    (r'(?<!\w)чна(?!\w)', 'чинь'), (r'(?<!\w)(?:club|klub|цлуб)', 'клуб'), (r'(?<!\w)(?:хэдээ|хэзэ|хзээ)(?=\s+(?:вэ|бэ|юм|эхл|бол))', 'хэзээ'),
    # What Latin typing leaves («tuund», «yahav», «hhaana», «um»).
    (r'(?<!\w)туунд(?!\w)', 'түүнд'), (r'(?<!\w)яха[вб](?!\w)', 'яах вэ'), (r'(?<!\w)(?:ым|ум)(?!\w)', 'юм'), (r'(?<!\w)([хбтд])\1(?=[аэиоуөүя])', r'\1'),
    # Who the visitor is, or what was heard, before the question itself.
    (r'^(?:сайн\s+(?:уу|байна\s+уу)\W+)?(?:(?:би|бид)\s+)?(?:сэтгүүлч|хандивлагч|эцэг\s+эх|судлаач|оюутан|сурагч)\s+байна\s*[.,!]+\s*(?=\S+\s+\S)', ''),
    # Only what the visitor is writing: «имэйл бичье гэсэн юм, хаяг нь юу вэ» asks of what stands before the comma.
    (r'^[^,.?]{0,30}?(?<!\w)(?:мэдээ|нийтлэл|сурвалжлага|репортаж|илтгэл)\w*(?:\s+\S+){0,2}?\s+(?:бичих|бэлтгэх|хийх|гаргах)\s+гэсэн\s+юм\s*,\s*(?!.*(?<!\w)(?:нь|тэр|тэд|тэнд|түүн\w*|тэдн\w*)(?!\w))(?=\S+(?:\s+\S+){2})', ''),
    (r'^(?!худлаа|буруу)[^,?]{8,70}?\s+гэж\s+сонссон\s*,?\s+(?!.*(?<!\w)(?:нь|тэр|тэд|тэнд|түүн\w*|тэдн\w*)(?!\w))(?=\S+(?:\s+\S+){2})', ''),
    (r'\s+(?:нэг\s+)?(?:товч(?:хон)?|товчоор)\s+(?:танилцуул|тайлбарл|хэл)\w*(?:\s+өгөөч)?\s*[.!?]*$', ''),
    (r'(?<!\w)одоо\s+(?=(?:захирал|эрхлэгч|дарга|менежер)\w*(?:\s+нь)?\s+хэн(?!\w))', ''),
    # «захирал нь нэр»: a name is asked, not «what would you like to know of the director».
    (r'^((?:(?:танай|сургуулийн)\s+)*(?:захирал|эрхлэгч|дарга|менежер|эмч|нягтлан|сэтгэл\s+зүйч))\w*(?:\s+(?:нь|чинь))?\s+нэр(?:\s+(?:нь|хэн|юу|вэ|бэ))*\s*[?？.!]*$', r'\1 хэн бэ'),
    # «хэдэд тардаг вэ тэгээд», «… цагт хичээл эхлэх вэ тэнд»
    (r'(?<=\s)(вэ|бэ|юм|уу|үү)\s+(?:тэгээд|тэгвэл|тэгэхээр)\s*[?？.!]*$', r'\1'),
    (r'^(.*(?<!\w)(?:цагт|цагаас|хэдэд|хэдээс)\s.*(?:эхл|эхэл|тар|дуус)\w*(?:\s+(?:вэ|бэ|юм))?)\s+(?:тэнд|тэр)\s*[?？.!]*$', r'\1'),
    (r'^(?:(?:тэр|нь)\s+)?эрэгтэй\s+(?:юу|юм\s+уу|уу)\s*,?\s*эмэгтэй\s+(?:юу|юм\s+уу|уу)\s*,?\s*(?:гэхдээ\s+)?(?:гол\s+нь\s+)?(?=\S+\s+\S)', ''), (r'(?<!\w)robot(?!\w)', 'робот'),
    (r'(?<!\w)[жЖ]апон', 'япон'), (r'(?<!\w)бол(?:о)?х(?:уу|үү)(?!\w)', 'болох уу'), (r'(?<!\w)хэд[уү]+л(?=\s+(?:вэ|байдаг|бий))', 'хэд'),
    # The programme's other everyday name (12/27: three visitors asked of «программ хангамж»).
    (r'(?<!\w)програм{1,2}\s+хангамж(?:ийн|ийнх|ын)?\s+(?!хөтөлбөр\W*$)(?=(?:' + _PROGRAMME_WORD + r'|багш|эрхлэг|оюут|лаб))', 'компьютерын ухааны '),
    (r'(?<!\w)компь?ютерын\s+ухааны\s+(?=багш)', 'компьютерын ухааны тэнхимийн '), (r'(?<!\w)ном\s+сан(?=\w{0,4}(?!\w))', 'номын сан'),
    (r'(?<!\w)(анги\w*)\s+даа(?:мал|сан)(?:\s+багш)?(?!\w)', 'ангийн багш'),
    # «найз маань барилга сонгоно гээд байгаа, барилгынхан юу сурдаг юм»
    (r'^.*?(?<!\w)(компь?ютер|механик|барилг|цахилгаан|хими)\w*нх[аэ]н\s+(?:юу|юу\s+юу|ямар\s+хичээл)\s+(?:сур|үз)\w*(?:\s+(?:вэ|бэ|юм))*\s*[?？.!]*$',
     lambda one: {'комп': 'Компьютерын ухааны', 'меха': 'Механик инженерийн', 'бари': 'Барилгын инженерийн', 'цахи': 'Цахилгааны инженерийн',
                  'хими': 'Химийн инженерийн'}[one.group(1).casefold()[:4]] + ' хөтөлбөр юу заадаг вэ?'),
    (r'(?<!\w)(?:матем|мат)(?=(?:\s|$|ийн(?!\w)|аас(?!\w)|аар(?!\w)|ын(?!\w)))', 'математик'), (r'(?<!\w)матин(?!\w)', 'математик'),
    (r'(?<!\w)математик(?:ын|аас|аар)(?!\w)', 'математикийн'),
    (r'(?<!\w)(?:it|айти|ай\s+ти|мэдээллийн\s+технологи(?:йн|оор|ор|ийн)?)(?:ийн|гийн)?\s+(?=' + _PROGRAMME_WORD + ')', 'компьютерын ухааны '),
    (r'(?<!\w)(?:it|айти|ай\s+ти)(?!\w)', 'компьютерын ухаан'),
    # «барилгын ангид ямар хичээл ордог юм»: what the programme teaches; «БИ-1 ангид ямар хичээлүүд ордог вэ»: the class's lessons.
    (r'(?<!\w)(компь?ютер|механик|барилг|цахилгаан|хими)\w*(?:\s+(?:ухааны|инженер(?:ийн|члэлийн)?|инженерчлэлийн))?\s+(?:анги(?:д|йнхан|йнханд)?|мэргэжил|мэргэжлээр|мэргэжилд|чиглэлээр)\s+'
     r'(?:ямар(?:\s+ямар)?|юун)\s+хичээл\w*\s+(?:ордог|орох|үздэг|үзэх|заадаг|сурдаг|байдаг)(?:\s+(?:вэ|бэ|юм))*',
     lambda one: {'комп': 'Компьютерын ухааны', 'меха': 'Механик инженерийн', 'бари': 'Барилгын инженерийн', 'цахи': 'Цахилгааны инженерийн',
                  'хими': 'Химийн инженерийн'}[one.group(1).casefold()[:4]] + ' хөтөлбөр юу заадаг вэ'),
    (r'(?<!\w)([а-яөүё]{2,3}-\d)\s+анги(?:д|йнхан|йнханд)\s+ямар\s+хичээл\w*', r'\1 анги ямар хичээл'),
    # «механик инженерийн тэнхимийн багш нарыг харуул», «… ажилтнуудыг жагсаа»: who they are.
    (r'(тэнхим\w*)\s+(?:багш|ажилтн)\w*(?:\s+нар\w*)?(?:\s+(?:нэрс?|жагсаалт)\w*)?(?:\s+(?:нь|надад))?\s+(?:харуул|жагса|бич|хэл|үзүүл|өг)\w*(?:\s+өгөөч)?\s*[?？.!]*$', r'\1 багш нар хэн бэ?'),
    # «сургалтын асуудал хариуцсан хүн нь хэн бэ»: the staff of that office.
    (r'(?:^|(?<=\s))(сургалт|санхүү|оюутны)(?:ын|гийн)?\s+(?:(?:асуудал|асуудлыг|ажил|ажлыг|үйл\s+ажиллагаа|үйл\s+ажиллагааг)\s+)хариуц\w+\s+(?:хүн|ажилтан|багш|менежер)\w*(?:\s+нь)?\s+хэн(?!\w)',
     lambda one: dict(сургалт='Сургалтын албанд', санхүү='Санхүүгийн албанд', оюутны='Оюутны албанд')[one.group(1).casefold()] + ' хэн ажилладаг'),
    # «эмэгтэй юм уу эрэгтэй юм уу хамаагүй, имэйлийг нь»: only what comes after is asked.
    (r'^.{3,80}?(?<!\w)хамаагүй\s*,\s*(?=\S)', ''),
    # «компьютерийн анги байгаа юу», «химийн анги бий юу»: whether the field is taught.
    (r'(?<!\w)((?:компь?ютер|механик|барилг|цахилгаан|хими)\w*(?:\s+(?:ухаан|инженер)\w*)?)\s+анги(?=\s+(?:байгаа|байдаг|байна|бга|бий|бн|бдаг|бдг|бна)(?!\w))', r'\1 мэргэжил'),
))


def slang(text):
    """Students' short words written out: «төлбөр нь хд вэ», «мат нь хэдэн оноо», «it нь юу заадаг юм»."""
    for pattern, full in _SLANG:
        text = pattern.sub(full, text)
    return text


def words_of(question):
    """What a message names and what acts it asks about, without the people and small words of talk."""
    nouns, verbs = _nouns(question)
    named, acts = [], list(verbs)
    for word in nouns:
        act = _ACT_FORM.fullmatch(word)
        if act:                             # «юу бүрдүүлж очих вэ», «элсэхэд»
            acts.append(act.group(1) or act.group(2))
        else:
            named.append(word)
    return [word for word in named if word not in _ASIDE], [word for word in acts if word not in _ASIDE]


def _asks(text):
    return {name for name, pattern in _ASKS.items() if pattern.search(text.casefold())}


def _same_kind(question, wordings, answer):
    said = plain(question)
    # «I–II сар: Бүртгэл» is a time too: a stored question that asks «хэзээ» itself is taken at its word.
    if expected_value(question) is not None and not value_supported(question, answer) and not (_asks(question) & {'when', 'where', 'who'} & _asks(wordings)):
        return False
    if _SUM.search(said) and not _MONEY.search(answer):
        return False
    if _HOW_MANY.search(said) and not (_HOW_MANY.search(wordings) or 'count' in _asks(wordings)):
        return False
    for asked, told in _FORMS:
        # «Бүртгэл … 4-р сарын 23-ны 18:00 хүртэл» says when it ends, whatever the stored question asks (12/29).
        if asked.pattern.startswith(r'(?<!\w)(?:хэзээ') and re.search(r'(?<!\w)(?:дуус|хаа|эхэл|эхл)', said) and re.search(r'сарын\s+\d+\S*\s+(?:\S+\s+){0,6}?хүртэл', answer.casefold()):
            continue
        if asked.search(said) and not (told.search(wordings) or asked.pattern.startswith(r'(?<!\w)(?:яаж') and STEPS.search(answer.casefold())):
            return False
    return True


def best(question, faqs, close, talk=''):
    """(faq_id, wording) of the stored answer that says what is asked, or None. ``close``: [(faq_id, similarity)], the nearest first;
    ``talk``: what this talk has asked lately."""
    nouns, verbs = words_of(question)
    if not nouns and not verbs or len(question) > 200:
        return None
    if not _asks(question) and all(_held(word, _GENERAL) for word in nouns + verbs):
        return None                         # «жил болгон тийм үү тэр» is no question about the school's history
    asks, spoken = _asks(question), question + ' ' + talk
    if 'when' in asks:
        verbs = [word for word in verbs if not _BEGINS.fullmatch(word)] or verbs
    around = _keys(spoken)
    field = _OF_FIELD.search(spoken.casefold()) is not None

    def granted(word):
        return word in _ASIDE or _held(word, _GENERAL) or field and _held(word, _FIELD)
    found = []
    for faq_id, similarity in close:
        faq = faqs.get(faq_id)
        if faq is None:
            continue
        wordings = list(dict.fromkeys(text for text in [faq.get('question', ''), *(faq.get('question_aliases') or ())] if text))
        joined, answer = ' '.join(wordings), faq.get('answer') or ''
        asked, told = _keys(joined), _keys(answer)
        if not all(_held(word, asked) or _held(word, told) for word in nouns) or not all(
                _does(word, joined + ' ' + answer) or _BEGINS.fullmatch(word) and 'when' in asks for word in verbs):
            continue
        if not _same_kind(question, joined.casefold(), answer):
            continue
        for wording in wordings:
            named, acts = words_of(wording)
            more = [word for word in named if not _held(word, _keys(question))] + [word for word in acts if not _does(word, question)]
            if not all(granted(word) or _held(word, around) or _does(word, spoken) for word in more):
                continue
            asked_there = _asks(wording)
            if not asks and asked_there & {'count', 'when'} and _YES_NO.search(question) and not _WORTH.search(question.casefold()) \
                    and not (verbs and nouns and all(_does(word, wording) for word in verbs)):
                continue                    # «… мэргэжил бий юу» is no question of how many years it takes
            what = _WHAT.search(wording.casefold())
            if what and not asks and _YES_NO.search(question) and not _held(what.group(1), _keys(question)) and not _does(what.group(1), question):
                continue                    # «шалгалтанд орж болох уу» is no question of what to bring
            if asks and not asked_there and _NEEDS.search(question.casefold()):
                continue                    # «ямар түвшин хэрэгтэй» is no question of whether lessons go by levels
            own = _keys(wording)
            shared = sum(_held(word, own) for word in nouns) + sum(_does(word, wording) for word in verbs)
            if shared > (1 if asks and asked_there and not asks & asked_there else 0):      # «хэддүгээр курсээс» is no question of which programmes
                found.append((shared, asks == asked_there, -len(more), similarity, -len(wording), faq_id, wording))
    if not found:
        return None
    return max(found)[-2:]


# Who asks («9-р анги төгссөн сурагч …»; the grade itself is checked with the numbers) and «гитар тоглох дугуйлан».
_WHO_ASKS = frozenset(map(_key, 'анги төгссөн төгсөөд төгсөх төгсвөл төгсөж сурагч хүүхэд тоглох одоо ирэх танай манай сурагчид хүүхдүүд оюутнууд'.split()))
# Words that name nothing a stored answer could speak of: «төгсөхийн тулд», «таван удаа», «… инженерийн тэнхим» beside the field itself.
_NAMES_NOTHING = re.compile(r'(?:тулд|алх[аа]?м\w*|цааш|цаашид|ёстой|буй|буюу|хамаатай|инженер\w*|тэнхим\w*|нэг|хоёр|гурван?|дөрөв|дөрвөн|таван?|зургаан?|долоон?|найман?|есөн|арав|арван)')


# These make it another case with another rule: «шилжин орох сурагч», «дахин өгөх».
_ANOTHER_CASE = re.compile(r'(?:шилж|дахи)\w*')
# The field of study a question names. Enrolment, papers and work after graduation are the same for every field.
FIELD_NAME = re.compile(r'(?:компь?ютер|ухаан|механик|барилг|цахилгаан|хими|электрон|инженер|хөтөлбөр|тэнхим|мэргэжил|мэргэжл|чиглэл)\w*')
# What is left of «ШМТК-ийг», and small words that name nothing.
_LEFT_OVER = re.compile(r'(?:ийн|ийг|ын|ыг|ийнх|руу|рүү|шууд|ер|нийт|нэгэн|зэрэг|үнэн|улс|нэрэмжит|байгалийн|ухааны|сан(?:д|г|гийн|гаас|гаар|тай)?)')
_WHICH_DAY = re.compile(r'(?<!\w)(?:хэдэн|аль|ямар)\s+гар[аи]г')
_FIELDS = tuple(re.compile(r'(?<!\w)' + name) for name in ('компь?ютер', 'механик', 'барилг', 'цахилгаан', 'хими', 'электрон'))
_IS_THERE = re.compile(r'(?<!\w)(?:байдаг|байгаа|байна|бий)\s*(?:уу|юу|юм\s+уу)\W*$')
_WHICH_ONES = re.compile(r'(?:сургууль\w*\s+)?(?:ямар|хэдэн)(?!\w)')
_LISTED = ('клуб', 'дугуйлан', 'мэргэж', 'тэнхим', 'лаборатор')
# A paper the school gives out: what is brought for another one is no help («үнэмлэх авахад зураг авч очих уу» and the entrance papers).
_PAPERS = tuple(re.compile(r'(?<!\w)' + name) for name in (r'оюутны\s+(?:\S+\s+)?үнэмлэх', 'тодорхойлолт', r'(?:дүнгийн\s+)?хуулга', 'лавлагаа'))
_ONLINE = re.compile(r'(?<!\w)(?:онлайн|цахим(?!\s+шуудан))')
_HOW_MANY = re.compile(r'(?<!\w)хэр\s+(?:олон|их\s+(?:сурдаг|суралцдаг))(?!\w)')
# A fine, a room or a meal is not paid by the rules on tuition; a job is not got at the entrance interview (12/29 review).
_OTHER_PAY = re.compile(r'(?<!\w)(?:номын\s+сан|торгуул|дотуур\s+байр|хоол)')
_WORK = re.compile(r'(?<!\w)(?:ажил|ажлын|компани|дадлаг|тэтгэлэг|виз)')
_ENTRANCE = re.compile(r'(?<!\w)элс\w*\s+(?:\S+\s+){0,4}?(?:шалгалт|бичиг\s+баримт|материал|бүртг|ярилцлаг|эссэ)')
_SIGN_UP = re.compile(r'(?<!\w)(?:бүртг|элсэлт)')
_INTERVIEW = re.compile(r'(?<!\w)ярилцлаг')
_RELIEF = re.compile(r'(?<!\w)(?:хөнгөлөлт|тэтгэл[эг])')


# A firm that wants to take students, not a student who looks for one.
_FIRM = re.compile(r'(?<!\w)(?:манай|манайх|бидний)\s+(?:(?!аав|ээж|эцэг|эх(?!\w)|нөхөр|эхнэр|хамаат|өвөө|эмээ|хүү|охин|охи|дүү|ах|эгч|найз|анги|оюут|сурагч|сургууль|төгс|япон|аймаг|сум(?:ын|анд|аас)?(?!\w)|хот|ойр|тосгон|нутаг|нутг|гэр(?!\w))\S+\s+){0,2}?(?:компани|байгууллаг|үйлдвэр|фирм)(?!\w*\s+(?:их|олон|байдаг|бий|байгаа|ажилладаг)(?!\w))')
# Who asks of getting in or paying asks for themselves or a child, whoever sends them there (12/29 review).
_STUDIES = re.compile(r'(?<!\w)(?:элс|намайг|суралц|сурах|сургалтын\s+төлбөр|бичиг\s+баримт|шалгалт)')
# What a firm asks, said without the firm: «оюутнуудаас зуны дадлагад авах боломжтой юу».
_TAKES = re.compile(r'(?<!\w)(?:дадлаг(?:ад|аар|ат)\s+ав|дадлагажигч\w*\s+(?:\S+\s+)?(?:ав|хүс)|дадлага\w*\s+хийлгэ|оюутн\w*(?:аас|ыг)(?:\s+\S+){0,5}?\s+(?:ав(?:ах|ч|маар|ъя)(?!\w)|хийлгэ))')
# And how the model words it: «Барилгын компани сургуультай хамтран ажиллах хүсэлтэй бол …».
_WISHES = re.compile(r'(?<!\w)(?:компани|байгууллага|үйлдвэр)\w*\s+(?:\S+\s+)?(?:сургууль|коллеж)\w*\s+хамтран')
_TRANSFER = re.compile(r'(?<!\w)шилж\w*\s+(?:элс|суралц)|(?:сургуулиас|коллежоос|коллежээс)(?:\s+\S+){0,6}?\s+шилж')
# Leaving this school, or another programme of it, is no transfer from another school (12/29 review).
_AWAY = re.compile(r'анги\w*\s+(?:руу|рүү)|(?:танай|манай|энэ)\s+(?:сургуулиас|коллежоос|коллежээс)|өөр\s+(?:\S+\s+)?(?:сургууль|коллеж)\s+(?:руу|рүү)|өөр\s+(?:тийш|сургуульд)'
                   r'|их\s+сургуул(?:ьд|ь\s+(?:руу|рүү))\s+(?:\S+\s+)?шилж|мэргэжил\w*\s+(?:руу|рүү|солих)')


_OURS = re.compile(r'(?<!\w)(?:цахилгаан|механик|барилг|хими|компь?ютер|програм+(?=\s+хангамж|члал|ч))')
_NOT_OURS = re.compile(r'архитект|дизайн|эдийн\s+засаг|бизнес|менежмент|санхүү|нягтлан|анагаах|(?<!\w)эмч|хуульч|хуулийн|эм\s+зүй|уул\s+уурхай|геолог|(?<!\w)(?:зам|гүүр)|мехатроник|робот')
_OFFERED = re.compile(r'(?:чиглэл|мэргэж|анги|хөтөлбөр|инженер)\w*(?:\s+(?:гэж|чинь|нь|танайд|танайх|сургууль\w*|коллеж\w*|ч|бас))*\s+(?:сургадаг|байдаг|байгаа|байна|бий|заадаг|элсүүлдэг|авдаг|бэлтгэдэг)(?:\s+(?:уу|үү|юу))(?:\s+(?:та\s+нар|танай\w*))?\W*$')


def asks_if_offered(question):
    """Whether one of the school's five programmes is asked for («барилгын чиглэлээр сургадаг уу»). The model took the stored «Үгүй. … зөвхөн
    5 мэргэжлээр» for it, whose list names that very programme (12/31)."""
    said = question.casefold()
    return bool(_OURS.search(said) and _OFFERED.search(said)) and not _NOT_OURS.search(said) \
        and not re.search(r'(?<!\w)(?:багш|хаана|хэдэн|ямар|төлбөр|өрөө|клуб|дугуйлан|эчнээ|орой(?!\w)|оройн|магистр|доктор|бакалавр|онлайн|цахим|зайн|англи|япон|түр|богино|курс|сургалт)', said)


def offers(question, answer):
    """Whether a stored answer shows that the asked programme is there: the list of the five, or a text that opens with that programme."""
    first = answer.strip().split('\n')[0].casefold()
    named = {one.group()[:5] for one in _OURS.finditer(question.casefold())}
    return first.startswith('сургууль 5 мэргэжлээр сургадаг') or bool(re.match(r'(?:цахил|механ|барил|хими|компь)\w*(?:\s+\w+){0,3}\s+(?:тэнхим|хөтөлбөр)', first)) and any(first.startswith(one) for one in named)


def asks_as_firm(question):
    # «… чиглэлээр суралцаж буй оюутнуудыг … авч болох уу»: whom the firm wants, not the one who asks (1/2).
    said = re.sub(r'(?:суралц|сур)\w*\s+(?:буй|байгаа|байсан)\s+(?=оюут)', '', question.casefold())
    return bool(_FIRM.search(said)) and not _STUDIES.search(said)


def takes_trainees(question):
    """«Манай компани … дадлагажигч авах сонирхолтой байна»: the career office's matter, not the students' own practice (12/31)."""
    return asks_as_firm(question) and bool(_TAKES.search(question.casefold()))


def for_firm(question, talk):
    """The question with the firm the visitor said they come from («Манайх барилгын компани, …»), when the model left it out."""
    said = question.casefold()
    if _TAKES.search(said) and not _FIRM.search(said) and any(asks_as_firm(one) or _WISHES.search(one.casefold()) for one in talk):
        return 'Манай компани ' + question[:1].lower() + question[1:]
    return question


def of_transfer(question, faqs):
    """(id, sentence) of the stored answer that says how a transfer from another school is decided, for a question about one: the
    general papers and exams never speak of it (12/29)."""
    if _TRANSFER.search(question.casefold()) and not _AWAY.search(question.casefold()):
        for faq_id, faq in sorted(faqs.items()):
            if 'шилж' in faq['question'].casefold() and 'сургуул' in faq['question'].casefold():
                said = next((one.strip() for one in re.split(r'(?<=[.!?])\s+|\n', faq['answer']) if 'шилж' in one.casefold()), '')
                if said:
                    return faq_id, said
    return '', ''


def _another_case(question, told):
    """Whether a question is of a case («шилжин орох», «дахин өгөх») that a text never speaks of, in any form of the word."""
    return any(re.search(r'(?<!\w)' + root, question.casefold()) and not re.search(r'(?<!\w)' + root, told.casefold()) for root in (r'шилж(?!үүл)', 'дахи'))


def spoken_of(question, faq):
    """How much of what a question names and asks a stored answer speaks of; what is done counts twice («хичээллэдэг» beside «клуб»)."""
    told = f"{faq.get('question') or ''} {faq.get('answer') or ''}"
    keys, (nouns, verbs) = _keys(told), words_of(question)
    return sum(_held(word, keys) for word in dict.fromkeys(nouns)) + 2 * sum(_does(word, told) for word in dict.fromkeys(verbs))


def by_what_they_say(question, ids, faqs):
    """The ids in the model's own order, but one that speaks of clearly more of what is asked (two things or more) before the others."""
    said = {one: spoken_of(question, faqs[one]) for one in ids}
    first = next((one for one in ids if said[one] >= said[ids[0]] + 2 and said[one] == max(said.values())), None)
    return ids if first is None else [first] + [one for one in ids if one != first]


def helps(question, faq):
    """Whether a stored answer the model only holds to be of use says something about what is asked, beyond the subject both share:
    the library's size is no help with «оюутны үнэмлэхгүй бол номын санд сууж болох уу», nor the entrance exam with a retake (12/29)."""
    title, answer = faq.get('question') or '', faq.get('answer') or ''
    if 'олдсонгүй' in answer.split('\n')[0].casefold():
        return False                        # «олдсонгүй» twice is no help
    if any(name.search(question.casefold()) and not name.search((title + ' ' + answer).casefold()) for name in _PAPERS):
        return False
    keys, own = _keys(title + ' ' + answer), _keys(title)
    nouns, verbs = words_of(question)
    fields = [name for name in _FIELDS if name.search(question.casefold())]
    if _another_case(question, title + ' ' + answer) or fields and any(name.search(title.casefold()) for name in _FIELDS) \
            and not any(name.search(title.casefold()) for name in fields):
        return False
    if _RELIEF.search(question.casefold()) and _RELIEF.search(title.casefold()) and not _OTHER_PAY.search(question.casefold()):
        return True                         # what discounts there are helps whoever asks of one more
    if _ONLINE.search(question.casefold()) and _ONLINE.search(title.casefold()) and _SIGN_UP.search(question.casefold()):
        return True                         # «онлайнаар бүртгүүлэх үү» and the steps of the «цахим бүртгэл»
    if _INTERVIEW.search(question.casefold()) and _INTERVIEW.search(title.casefold()) and 'асуу' in question.casefold() and not _WORK.search(question.casefold()):
        return True                         # what is asked at the interview: how it goes and what is looked at there
    if _IS_THERE.search(question.casefold()) and _WHICH_ONES.match(title.casefold()) and any(root in question.casefold() and root in title.casefold() for root in _LISTED):
        return True                         # and the list of clubs whoever asks for one («анимэ клуб байдаг уу»)
    rest = [word for word in nouns if not (FIELD_NAME.fullmatch(word) or _LEFT_OVER.fullmatch(word) or _held(word, own) or _held(word, _GENERAL)
                                            or _held(word, _WHO_ASKS) or _KIND_OF_VALUE.fullmatch(word) or _NAMES_NOTHING.fullmatch(word))]
    # «Бэлтгэл курс байдаг уу» is not helped by a text on the years of study, which are called курс too (12/29).
    rest = [word for word in rest if not re.fullmatch(r'курс\w*', word)] or rest
    if _WHICH_DAY.search(question.casefold()):
        rest = [word for word in rest if not re.fullmatch(r'гар[аи]г\w*', word)]
    if rest:
        return any(_held(word, keys) and not _ANOTHER_CASE.fullmatch(word) for word in rest)
    acts = [word for word in verbs if not (_does(word, title) or _held(word, _WHO_ASKS) or _BEGINS.fullmatch(word))]
    if any(_does(word, answer) for word in acts):
        return True
    # Nothing is asked beyond the subject («Барилгын мэргэжил байдаг уу»): then the text must speak of that very field.
    told = (title + ' ' + answer).casefold()
    return (any(_does(word, told) for word in verbs) or (all(name.search(told) for name in fields) if fields else any(_held(word, keys) for word in nouns))) \
        and all(_held(word, _GENERAL) for word in acts) and unsaid(question, faq) != ['?']


def unsaid(question, faq, picked=False):
    """The words a question names or asks about that a stored answer never speaks of: «дахин судлахад хэдэн төгрөг вэ» and the yearly
    fee. The question comes from the model that reads messages (question_reader.py), so its words are the visitor's meaning. ``picked``:
    the model itself took this answer for the question; then another word for the act («чөлөөлөгдөх», «шалгалтгүй элсэх») is enough."""
    wordings = ' '.join(text for text in [faq.get('question', ''), *(faq.get('question_aliases') or ())] if text)
    told = wordings + ' ' + (faq.get('answer') or '')
    keys, (nouns, verbs) = _keys(told), words_of(question)
    if asks_as_firm(question) and not _FIRM.search(told.casefold()):
        return ['компани']
    verbs += [word for word in nouns if re.fullmatch(r'\w{3,}[аэоө]х', word)]
    nouns = [word for word in nouns if word not in verbs]
    cases = re.compile('шилж(?!үүл)|дахи') if not _another_case(question, told) else None
    # What holds for every field of study answers a question that names one («Барилгаар төгсөөд Монголд ажиллаж болох уу»), but not
    # how many, who or where there.
    others = [word for word in nouns if not (FIELD_NAME.fullmatch(word) or _LEFT_OVER.fullmatch(word) or _held(word, _GENERAL) or _held(word, _WHO_ASKS))]
    every_field = picked and (any(_held(word, keys) for word in others) or any(_does(word, told) and not _held(word, _GENERAL) for word in verbs)) and not _asks(question) & {'count', 'who', 'where'} and not any(name.search(told.casefold()) for name in _FIELDS)
    # The exam, its papers and the registration are one for all five programmes («Компьютерын ухааны хөтөлбөрт элсэхэд ямар шалгалт өгөх вэ», 1/2).
    every_field = every_field or bool(_ENTRANCE.search(question.casefold()) and _ENTRANCE.search(wordings.casefold()) and len(others) > 0 and any(_held(word, keys) for word in others))
    missing = [word for word in nouns if not (_LEFT_OVER.fullmatch(word) or cases and cases.match(word) or every_field and FIELD_NAME.fullmatch(word) or _held(word, keys) or _held(word, _GENERAL) or _held(word, _WHO_ASKS) or _KIND_OF_VALUE.fullmatch(word)
                                                or _NAMES_NOTHING.fullmatch(word))]
    acts = [word for word in verbs if not (_does(word, told) or _held(word, _GENERAL) or _held(word, _WHO_ASKS) or _BEGINS.fullmatch(word))]
    # Chosen by the model: another word for one thing or act will do («медаль авсан» for «амжилт үзүүлсэн»), never for the thing asked («хэдэн давхарт»).
    if picked and len(missing) <= 1 and sum(_held(word, keys) for word in nouns) > 1 \
            and not (missing and _ANOTHER_CASE.fullmatch(missing[0])) \
            and not (missing and re.search(r'(?:хэд|хэдэн|ямар|аль|хэддүгээр|\d+)\s+' + re.escape(missing[0]), question.casefold())):
        missing = acts = []
    missing = missing + acts
    return missing or ([] if _same_kind(question, wordings.casefold(), faq.get('answer') or '') else ['?'])


def same_kind(question, faq):
    """Whether a text gives the kind of thing a question asks for: an hour for «хэзээ», a place for «хаана»."""
    return _same_kind(question, (faq.get('question') or '').casefold(), faq.get('answer') or '')


_DIFFER = re.compile(r'(?<!\w)(?:ялгаа(?!гүй)|харьцуул|юугаараа\s+(?:өөр|онцлог))')
# Nothing else may be asked about the two: «… дотуур байрны төлбөрт ялгаа бий юу», the points, the pay or another school is another question.
_ONLY_THEM = re.compile(r'(?:компь?ютер|механик|барилг|цахилгаан|электрон|хими|инженер|ухаан|мэргэж|анги|хөтөлбөр|тэнхим|чиглэл|ялга|харьцуул|онцлог|заа|үзэ|үздэг|суда|сура|сурда|хичээл|хооронд|хоёр|гурв|юугаар|тайлбарла)\w*'
                        r'|\d+(?:ын|ийн)?|өөр|өөрөөр|юу|юун|ямар|вэ|бэ|нь|юм|бол|гэж|гэдэг|байна|байдаг|бий|ба|болон|мөн|талаар|хэлээд|хэлж|өгөөч|өгнө|үү|уу')
# Each programme: how it is named and the stored answers that say what is learnt there, the fuller first.
_PROGRAMMES = (('Компьютерын ухаан', r'компь?ютер', ('faq.cs.program', 'faq.cs.department')), ('Механик инженер', 'механик', ('faq.mechanical.department',)),
               ('Барилгын инженер', 'барилг', ('faq.civil.department',)), ('Цахилгаан электроникийн инженер', 'цахилгаан|электрон', ('faq.electrical.department',)),
               ('Химийн инженер', 'хими', ('faq.chemical.department',)))
_LEARNT = re.compile(r'\s*•\s*(?:Хөтөлбөр|Онцлог)\s*:')


def of_programme(question, ids, programmes):
    """The ids of answers that may help, with what the school says of one programme in place of the list of all five (``programmes``) when the
    question names that one: «барилгын ангид зураг их зурдаг уу» got the five programmes' codes (1/1)."""
    named = [own for _, pattern, own in _PROGRAMMES if re.search(r'(?<!\w)(?:' + pattern + ')', question.casefold())]
    if len(named) != 1 or programmes not in ids:
        return ids
    return tuple(dict.fromkeys(other for one in ids for other in (named[0] if one == programmes else (one,))))


def compared(question, faqs):
    """(text, ids of the stored answers it is made of) when somebody asks how two or three programmes differ, else ('', ()). The school has
    published no comparison, but it tells what each one teaches: «олдсонгүй» stood there (12/29). Only the stored answers' own lines."""
    asked = question.casefold()
    if not _DIFFER.search(asked) or not all(_ONLY_THEM.fullmatch(word) for word in re.findall(r'\w+', asked)):
        return '', ()
    lines, used = [], []
    for name, pattern, ids in _PROGRAMMES:
        held = next((one for one in ids if one in faqs), None) if re.search(r'(?<!\w)(?:' + pattern + ')', asked) else None
        if held is None:
            continue
        told = [line.strip() for line in str(faqs[held].get('answer') or '').split('\n') if line.strip()]
        first = re.split(r'\s*Дэлгэрэнгүй\s*:', told[0])[0].strip() if told else ''
        if first and not first.endswith(':'):
            lines.append(first if re.match(pattern, first.casefold()) else f'{name}: {first}')
        lines += ([f'{name}:'] if not first or first.endswith(':') else []) + [line for line in told[1:] if _LEARNT.match(line)]
        lines.append('')
        used.append(held)
    if not 2 <= len(used) <= 3:
        return '', ()
    return 'Эдгээр мэргэжлийг харьцуулсан мэдээллийг сургууль нийтлээгүй. Тус бүрийг нь ингэж тайлбарласан:\n\n' + '\n'.join(lines).strip(), tuple(used)


# «аль мэргэжил нь тохирох бол», «ямар мэргэжил сонговол зүгээр вэ»: about the choice itself, not its fee, points or a contest.
_WHICH_ONE = re.compile(r'(?<!\w)(?:аль|ямар)\s+(?:нэг\s+)?(?:мэргэж|анги|хөтөлбөр|чиглэл|инженер)\w*(?:\s+\w+){0,5}?\s+(?:тохир|таар|сонгох|сонговол|сонгосон\s+нь|зүгээр|дээр\s+(?:вэ|бол|юм))\w*|'
                        r'(?<!\w)мэргэж\w*\s+(?:сонгоход|сонгоход\s+нь|сонголтод|сонгож\s+чадахгүй|сонгох\s+гээд)')
_NOT_THE_CHOICE = re.compile(r'анги\w*\s+төгс|төгсөөд\s+ямар\s+анги|төлбөр|оноо|шалгалт|тэтгэлэг|солих|шилж|хэзээ|хаана|хэд(?!\w*\s+нь)|япон|дадлага|цалин|ажлын\s+байр|зөвлөгөө|зөвлөмж|хэцүү|байдаг\s+уу')
# What somebody likes names one programme: «зам гүүр барих сонирхолтой», «программ зохиож сурмаар байна» are answered with that one.
_LIKES = tuple(re.compile(pattern) for pattern in (r'компь?ютер|программ|код\s+бич|тоглоом\s+хийх', r'механик|машин|мотор', r'барилг|гүүр|зам(?!\w)|байшин', r'цахилгаан|электрон', r'хими|био'))
CHOICE_NOTE = 'Аль нь тохирохыг би шийдэж өгөх боломжгүй. Мэргэжил бүр юу бэлтгэдгийг харьцуулаад сонгоорой:'


def of_the_choice(question, answer):
    """The programmes with the school's own line about each, for «аль мэргэжил тохирох вэ»; '' for another question. ``answer``: the
    stored list of programmes (12/31: «олдсонгүй» stood there though every programme is described)."""
    asked = str(question or '').casefold()
    if not _WHICH_ONE.search(asked) or _NOT_THE_CHOICE.search(asked) or sum(bool(one.search(asked)) for one in _LIKES) == 1:
        return ''
    lines = [line.strip() for line in str(answer or '').split('\n') if line.strip().startswith('•')]
    return CHOICE_NOTE + '\n' + '\n'.join(lines) if len(lines) > 2 else ''


def asks_whom_or_where(question):
    return bool(_asks(question) & {'who', 'where'})


def names_something(missing, question):
    """Whether what a stored answer leaves unsaid is a thing, a condition («шилжин орох сурагч») or the kind of answer, not only
    another word for the act the question ends with («юу асуудаг вэ»)."""
    verbs = words_of(question)[1]
    return bool(set(missing) - set(verbs[-1:]))


def is_near(question, missing):
    """Whether a stored answer that leaves ``missing`` of a question unsaid (``unsaid``) is still about its subject: at least half of it."""
    return missing == ['?'] or len(missing) * 2 <= sum(map(len, words_of(question)))


def no_act(question, answer):
    """Whether sentences of the site never speak of what the question's own verb asks: «ямар материал бүрдүүлэх вэ» got a sentence on
    textbooks made together with another school (12/29)."""
    acts = [word for word in words_of(question)[1] if not (_held(word, _GENERAL) or _held(word, _WHO_ASKS) or _BEGINS.fullmatch(word))]
    return bool(acts) and not any(_does(word, answer) for word in acts)


# «Аль давхар дээр» asks on which floor, and «сайн дурын» is a volunteer: only «аль нь дээр», «аль … нь дээр» weighs.
_BETTER = re.compile(r'(?<!\w)аль(?:\s+\w+){0,2}\s+(?:(?:(?<=аль\s)|(?<=\sнь\s))дээр|сайн(?!\s+дур)|амар|амархан|хэцүү|тохиромжтой|тохирох|ашигтай)(?!\w)')
_WEIGHS = re.compile(r'(?<!\w)(?:илүү|хамгийн|тохиром|тохирох|дээр\s+(?:нь|байдаг))')


def weighs_nothing(question, answer):
    """Whether sentences of the site only list what the question wants weighed: «охинд аль мэргэжил нь дээр вэ» got the programmes' codes (12/29)."""
    return bool(_BETTER.search(question.casefold())) and not _WEIGHS.search(answer.casefold())


def thin(question, answer):
    """Whether sentences found on the site say too little of what was asked: «хаана очиж төлөх вэ» got the director's journey, «гар
    утсыг нь өгөөч» an application for phones. All of one or two named things, most of a longer message."""
    nouns, verbs = words_of(question)
    words = nouns + verbs
    if not words:
        return True
    keys = _keys(answer)
    held = sum(_held(word, keys) or _KIND_OF_VALUE.fullmatch(word) is not None for word in nouns) + sum(_does(word, answer) for word in verbs)
    return held < (len(words) if len(words) <= 2 else -(-len(words) * 6 // 10))
