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
from talk_memory import STEPS, _KIND_OF_VALUE, _does, _held, _key, _keys, _nouns, plain

# Who asks and small words of talk: they name no matter («манай хүү барилгын инженер гэж байна тэр ямар вэ»).
_ASIDE = frozenset('''заавал хүү хүүд хүүгээ хүүхэд хүүхдээ хүүхдийг хүүхдэд хүүхдүүд охин охиноо охинд дүү дүүгээ ээж аав эцэг эх маань минь огт ерөөсөө эсвэл
    эсхүл гадаа сайн уучлаарай сонирхдог сонирхож сонирхоод сонссон сонсоод очоод ирээд гэвэл гээд байж юмсан жишээ жишээлбэл хамаагүй зүгээр
    энд тэнд тийшээ ийшээ тэндээс тэрний түүнд тэрэнд тэрнээс түүний тэдний тэдэнд тэгвэл одоогоор ойрд ядаж танайд манайд танайхан сургууль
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
    count=r'(?<!\w)(?:хэд|хэдэн|хэддүгээр|хичнээн)(?!\w)', when=r'(?<!\w)(?:хэзээ|хэдийд|хэдэд|хэдээс)(?!\w)', where=r'(?<!\w)(?:хаана|хаанаас|хаашаа)(?!\w)',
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
    (r'(?<!\w)(?:хэзээ|хэдийд|хэдэнд)(?!\w)', r'(?<!\w)(?:хэзээ|хэдийд|хэдэн\s+сард|хугацаа|өдөр)'),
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
    for asked, told in _FORMS:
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
_WHO_ASKS = frozenset(map(_key, 'анги төгссөн төгсөөд төгсөх төгсвөл төгсөж сурагч хүүхэд тоглох одоо ирэх танай манай'.split()))
# Words that name nothing a stored answer could speak of: «төгсөхийн тулд», «таван удаа», «… инженерийн тэнхим» beside the field itself.
_NAMES_NOTHING = re.compile(r'(?:тулд|цааш|цаашид|ёстой|буй|буюу|хамаатай|инженер\w*|тэнхим\w*|нэг|хоёр|гурван?|дөрөв|дөрвөн|таван?|зургаан?|долоон?|найман?|есөн|арав|арван)')


# These make it another case with another rule: «шилжин орох сурагч», «дахин өгөх».
_ANOTHER_CASE = re.compile(r'(?:шилж|дахи)\w*')


def unsaid(question, faq, picked=False):
    """The words a question names or asks about that a stored answer never speaks of: «дахин судлахад хэдэн төгрөг вэ» and the yearly
    fee. The question comes from the model that reads messages (question_reader.py), so its words are the visitor's meaning. ``picked``:
    the model itself took this answer for the question; then another word for the act («чөлөөлөгдөх», «шалгалтгүй элсэх») is enough."""
    wordings = ' '.join(text for text in [faq.get('question', ''), *(faq.get('question_aliases') or ())] if text)
    told = wordings + ' ' + (faq.get('answer') or '')
    keys, (nouns, verbs) = _keys(told), words_of(question)
    verbs += [word for word in nouns if re.fullmatch(r'\w{3,}[аэоө]х', word)]
    nouns = [word for word in nouns if word not in verbs]
    missing = [word for word in nouns if not (_held(word, keys) or _held(word, _GENERAL) or _held(word, _WHO_ASKS) or _KIND_OF_VALUE.fullmatch(word)
                                                or _NAMES_NOTHING.fullmatch(word))]
    acts = [word for word in verbs if not (_does(word, told) or _held(word, _GENERAL) or _held(word, _WHO_ASKS) or _BEGINS.fullmatch(word))]
    # Chosen by the model: another word for one thing or act will do («медаль авсан» for «амжилт үзүүлсэн»), never for the thing asked («хэдэн давхарт»).
    if picked and len(missing) <= 1 and sum(_held(word, keys) for word in nouns) > 1 \
            and not (missing and _ANOTHER_CASE.fullmatch(missing[0])) \
            and not (missing and re.search(r'(?:хэд|хэдэн|ямар|аль|хэддүгээр|\d+)\s+' + re.escape(missing[0]), question.casefold())):
        missing = acts = []
    missing = missing + acts
    return missing or ([] if _same_kind(question, wordings.casefold(), faq.get('answer') or '') else ['?'])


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
