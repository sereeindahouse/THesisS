"""A message written the way people tell things: what is told and what is asked.

12/27: «төлбөрөө хувааж төлж болдог уу манайх жаахан санхүүгийн хувьд хэцүү байгаа тэгээд хөнгөлөлт байдаг бол хэлээч» was
searched as one question and nothing was found, although each of its questions has an answer. People write without question
marks and tell their story in between. Here the message is cut into clauses by the words that end a Mongolian sentence; the
story is set apart and every question is asked on its own, in turn, like the next message of the same talk (chat_server).

No model and no search is used here; the cuts are fixed rules over the visitor's own words.
"""
from dataclasses import dataclass, field
import re

MAX_QUESTIONS = 4
_ASK = frozenset('вэ бэ ве уу үү билээ биз'.split())
_WH = re.compile(r'юу|юуг|юугаар|юугаараа|юунд|юутай|хэн|хэнд|хэнтэй|хэнээс|хэний|хэд|хэдэд|хэдэн|хэдээс|хэдээр|хэдтэй|хэддүгээр|хэдийд|хичнээн|хаана|хаашаа|хаанаас|хаагуур|'
                 r'хэзээ|хэзээнээс|ямар|ямархуу|яаж|хэрхэн|яах|яадаг|яана|яагаад|аль|алин|хэр')
# After these words the sentence goes on: «… вэ гэж бодоод», «… уу эсвэл …», «байна уу», «юм бол».
_GOES_ON = frozenset('''гэж гэдэг гэдгийг гэсэн гэсийн гэнэ гээд гэвэл гэхээр гэхэд гэхийг гэх эсвэл эсхүл үгүй вэ бэ ве уу үү юу бол билээ байна бна бн бий биз биш шүү дээ даа доо дөө
    юм шд шдээ л ч тул учраас болохоор болохоороо бөгөөд боловч мөртлөө хирнээ байх байсан мэдэх хэлж зааж'''.split())
# «сурч байгаа хүүхэд», «төгссөн газар»: the word describes the next one.
_DESCRIBED = frozenset('үед газар хүн хүмүүс хүүхэд хүүхдүүд сурагч сурагчид оюутан оюутнууд анги мэргэжил зүйл'.split())
# «… байдаг уу тэр чиглэлээр», «… хэд болох вэ 5 жилд»: said after the question, a part of it.
_ADDED = re.compile(r'(?:\S+\s+){0,2}\S+')
_DOUBT = re.compile(r'(?:энэ\s+|тэр\s+)?(?:худлаа|үнэн|буруу)(?:\s+(?:юм|биш|байх|биз|уу|үү|юу))*', re.I)
# A new sentence may begin with these although the one before has no closing word of its own.
_BEGINS = frozenset('''тэгээд гэхдээ харин бас тэгвэл тэгэхээр манай манайх танай танайх танайд би бид миний энэ тэр одоо мөн яг хэрэв хэрвээ сургууль
    ямар яаж хэрхэн хэд хэдэн хэзээ хаана хэн яагаад'''.split())
_REQUEST = re.compile(r'(?:хэл|өг|харуул|үзүүл|бич|тайлбарла|зааж?|тусла|жагсаа|явуул|илгээ|тодруул|танилцуул|сануул)\w*?(?:аач|ээч|ооч|өөч|аарай|ээрэй|оорой|өөрэй|дэх|даач|дээч|нө\s*үү|'
                      r'на\s*уу|нэ\s*үү)|өг')
_WISH = re.compile(r'\w{2,}(?:маар|мээр|моор|мөөр)')
_CLOSED = re.compile(r'\w{2,}(?:даг|дэг|дог|дөг|сан|сэн|сон|сөн|лаа|лээ|лоо|лөө|на|нэ|но|нө)')
# «өө тийм үү», «за ойлголоо», «аан тэгвэл», «сайн байна уу»: said before the matter itself.
_OPENING = re.compile(r'(?:(?:(?:за\s+)?(?:яахав|яах\s*вэ)(?=\s*,)|а+н?|аа+н?|өө+|оо+|за+|зза|ок|ok|okay|хм+|байз|сайн\s+(?:байна|байцгаана)\s+(?:уу|үү)|сайн\s*(?:уу|уу\s+та)|мэнд(?:\s+(?:үү|мэдье))?|'
                      r'ойлголоо|ойлгочихлоо|баярлалаа|гоё|зүгээр|тийм\s+(?:үү|юм\s+уу|байна|шүү)|нээрээ\s+юу|үнэхээр\s+(?:үү|юу)|итгэхгүй\s+байна|уучлаарай|'
                      r'өөр\s+(?:нэг\s+)?(?:юм|зүйл|асуулт)\s+асуу(?:х\s+уу|я|маар\s+байна)(?=\s*[,.!])|дахиад\s+(?:нэг\s+)?(?:удаа\s+)?хэлээ(?:дэх|ч|рэй)(?=\s*[,.!]|\s+\S+\s+\S+\s+\S)|'
                      r'үгүй\s+ээ|үгүй\s+(?=би\s))(?:\s+(?:тэгвэл|тэгээд|тэгэхээр|харин))?[\s,.!]+)+', re.I)
# 12/31: «… хэнтэй уулзах ёстой вэ дахиад хэлээч» is that question, not the last reply once more.
_AGAIN = re.compile(r'(?<=\s(?:вэ|бэ|уу|үү|юу))[\s,.?!]+дахиад\s+(?:нэг\s+)?(?:удаа\s+)?хэл(?:ээч|ээдэх|ээрэй|ээд\s+өг\w*|ж\s+өг\w*)\s*[?.!]*$', re.I)
# «богино хэлнэ үү», «товчхон хэлээч» before a question: how to answer, no matter of its own.
_STYLE = re.compile(r'(?:(?:маш|илүү|жаахан|арай|надад)\s+)*(?:богино|товч|энгийн|ойлгомжтой|хялбар|тодорхой)\w*\s+(?:хэл|бич|хариул|тайлбарл)\w*(?:\s+(?:үү|уу|өг\w*))*', re.I)
# «… манай хүү химид сайн»: told after the question, without a closing word.
_ABOUT_US = re.compile(r'(?:манай|миний|би|бид)\s+\S+\s+\S+.*', re.I)
# 12/31: «…, маргааш биечлэн очих санаатай», «…, баяр гээд тарчихсан байх вий дээ»: a plan or a worry beside the question.
_PLANS = re.compile(r'(?:санаатай|бодолтой|төлөвлөгөөтэй)(?:\s+(?:байна|байгаа))?(?:\s+(?:юм|даа|дээ|л))*$|(?<!\w)вий(?:\s+дээ)?$')
_BARE = re.compile(r'^[^\w]+|[^\w]+$')


@dataclass(frozen=True)
class Message:
    questions: list                                   # each a question of its own, in the visitor's words
    story: list = field(default_factory=list)         # what was only told


# «чи өөрөө юу гэж бодож байна, 5 жил сураад япон явах нь дээр үү»: the question is what follows (1/2).
_WHAT_YOU_THINK = re.compile(r'^(?:чи|та)\s+(?:өөрөө\s+)?(?:юу\s+гэж|яаж|ямар)\s+бод(?:ож\s+байна|дог|ох)(?:\s+(?:вэ|бэ|даа))?[\s,.?!]+(?=\S+\s+\S+)', re.I)


def opening(text):
    """The message without «өө тийм үү», «за ойлголоо», when a question is left after it."""
    text = _WHAT_YOU_THINK.sub('', str(text or '').strip())
    cut = _OPENING.match(text)
    left = text[cut.end():].strip() if cut else text
    return left if len(left.split()) >= 2 else text


def _word(token):
    return _BARE.sub('', token).casefold()


def _has_wh(words):
    """Whether a question word is asked in the clause («юу ч», «хэзээ ч» and «хэд хэдэн» ask nothing)."""
    for index, word in enumerate(words):
        if _WH.fullmatch(word) and (index + 1 == len(words) or words[index + 1] not in ('ч', 'хэдэн')):
            return True
    return False


def _yes_no(words):
    """Whether the «юу» that ends ``words`` asks yes or no («байгаа юу», «үнэтэй юу»), not what («юу хийдэг»)."""
    before = words[-2] if len(words) > 1 else ''
    return bool(re.search(r'(?:тай|тэй|той|гүй|аа|ээ|оо|өө|үү)$', before) or before in ('бий', 'болно', 'хэцүү', 'мөн', 'зөв', 'амархан', 'ёстой', 'боломжтой'))


def _either_or(words, rest):
    """«бэлнээр төлөх үү дансаар шилжүүлэх үү», «хувийн уу улсын уу»: one question with two choices."""
    if words[-1] not in ('уу', 'үү', 'юу'):
        return False
    end = next((index for index, word in enumerate(rest) if word in _ASK or word == 'юу'), None)
    if end is None or _has_wh([word for word in rest[:end + 1] if word != 'юу']):
        return False
    here = words[-2] if len(words) > 1 else ''
    if here == 'юм' and len(words) > 2:
        here = words[-3]
    there = rest[end - 1] if end else ''
    if there == 'юм' and end > 1:
        there = rest[end - 2]
    infinitive = re.compile(r'\w+(?:ах|эх|ох|өх|их|лэх|лах)')
    return bool(infinitive.fullmatch(here) and infinitive.fullmatch(there)) or (len(words) <= 2 or len(words) <= 3 and 'юм' in words or 'юм' in words and 'юм' in rest[:end]) and end <= (2 if 'юм' in rest[:end] else 1) \
        or not _CLOSED.fullmatch(here) and end <= 1 and not re.search(r'(?:байгаа|бий|тай|тэй|той|гүй)$', here)


# «… хэдний өдрөөс ажиллах вэ, миний охин?»: whom the visitor speaks to, no second question (1/2: it was answered with the fee's discount).
_CALLED = re.compile(r'(?:миний|хонгор)\s+(?:охин|хүү|дүү|хүүхэд)|(?:охин|хүү|дүү|хүүхэд)\s+(?:минь|мину)')


def clauses(text):
    """[(words as written, kind)] with kind 'question', 'request' or 'told'."""
    tokens = str(text or '').split()
    bare = [_word(token) for token in tokens]
    found, start = [], 0

    def close(end, kind=None):
        nonlocal start
        words = bare[start:end]
        if not any(words):
            start = end
            return
        asks = _has_wh(words) or words[-1] in _ASK or words[-1] == 'юу' and _yes_no(words)
        kind = kind or ('question' if asks else 'told')
        found.append((' '.join(tokens[start:end]).strip(' ,.!'), kind))
        start = end

    for index, (token, word) in enumerate(zip(tokens, bare)):
        rest = bare[index + 1:]
        here = bare[start:index + 1]
        if not word:
            continue
        if re.search(r'[?？]\W*$', token):
            close(index + 1, 'told' if found and not _has_wh(here) and (_PLANS.search(' '.join(here)) or _CALLED.fullmatch(' '.join(here))) else 'question')
            continue
        if re.search(r'[.!…]\W*$', token) and len(word) >= 3 and rest and not word.isdigit() and not re.fullmatch(r'[a-zа-яөүё]\.[a-zа-яөүё-]+', word):
            close(index + 1)
            continue
        if len(rest) < 2 or len(here) < 2:
            continue                                    # «хэд вэ тэр»: a word or two after the end belong to it
        follows = rest[0]
        if word in _ASK or word == 'юу' and _yes_no(here):
            if follows in _GOES_ON and not token.endswith(',') or _either_or(here, rest):
                continue
            close(index + 1, 'question')
        elif word == 'юм' or word in ('шүү', 'шд', 'шдээ', 'дээ', 'даа', 'гэнэ', 'байлаа'):
            if follows not in _GOES_ON:
                close(index + 1)
        elif word in ('байна', 'бна', 'бн', 'байгаа', 'бгаа', 'бга', 'байсан', 'гэсэн', 'гэсийн', 'болсон'):
            wish = any(_WISH.fullmatch(one) for one in here[-3:-1])
            if follows in _GOES_ON or follows in _DESCRIBED or word not in ('байна', 'бна', 'бн') and follows not in _BEGINS and not wish:
                continue
            close(index + 1, 'request' if wish else None)
        elif _REQUEST.fullmatch(word) and follows not in ('нь', 'үү', 'уу', 'гэж'):
            close(index + 1, 'request')
        elif follows in ('тэгээд', 'гэхдээ', 'харин') and _CLOSED.fullmatch(word):
            close(index + 1)
    if start < len(tokens):
        words = bare[start:]
        ending = words[-1]
        wish = any(_WISH.fullmatch(one) for one in words[-3:])
        kind = 'request' if _REQUEST.fullmatch(ending) or wish else None
        if found and not _has_wh(words) and _PLANS.search(' '.join(words)):
            kind = 'told'
        if kind is None and not _has_wh(words) and ending not in _ASK and not (
                ending in ('юм', 'байна', 'бна', 'байгаа', 'гэсэн', 'шүү', 'дээ', 'байсан') or _CLOSED.fullmatch(ending) and len(words) > 3):
            if found and found[-1][1] == 'question' and _ADDED.fullmatch(' '.join(words)) and (
                    ending != 'нь' or words[0] in ('тэр', 'энэ')) and not words[0] in ('харин', 'бас', 'тэгвэл', 'тэгээд'):
                before, _ = found.pop()
                found.append((before + ' ' + ' '.join(tokens[start:]), 'question'))
                return found
            kind = 'question'                           # «төлбөр нь», «харин хөнгөлөлт»: named without a question word
        close(len(tokens), kind)
    return found


def _asked(clause):
    """The clause as a question: without the words that only join it to the sentence before."""
    text = re.sub(r'^(?:(?:бас|тэгээд|мөн|гэхдээ|тэгвэл|тэгэхээр|харин|за|аан|өө|би)\s+)+(?=\S+\s+\S)', '', opening(clause), flags=re.I).strip(' ,.!')
    text = re.sub(r'\s+(?:байдаг|байгаа|болдог|бий)\s+бол\s+(?:надад\s+)?хэл\w*$', lambda one: ' ' + one.group().split()[0] + (' юу' if one.group().split()[0] in ('байгаа', 'бий') else ' уу'), text)
    return text[:1].upper() + text[1:]


def read(text):
    """The questions of a message, or None when it is one plain question already."""
    written, text = str(text or ''), _AGAIN.sub('', opening(text))
    if len(written.split()) < 5:
        return None
    parts = clauses(text)
    asked = [clause for clause, kind in parts if kind != 'told']
    told = [clause for clause, kind in parts if kind == 'told' and len(clause.split()) > 1]
    if any(kind == 'question' for _, kind in parts):    # «… , хэлээч» beside a real question only asks to answer
        wishes = [clause for clause, kind in parts if kind == 'request' and _WISH.search(clause)]
        told = [clause for clause, kind in parts if (kind == 'told' or clause in wishes) and len(clause.split()) > 1]
        asked = [clause for clause, kind in parts if kind == 'question' and not _DOUBT.fullmatch(clause)
                 or kind == 'request' and clause not in wishes and len(clause.split()) > 2 and _word(clause.split()[-1]) not in ('танилцуулаад',)]
    plain_told = [clause for clause in asked if len(asked) > 1 and _ABOUT_US.fullmatch(clause) and not _has_wh([_word(one) for one in clause.split()])
                  and not {_word(one) for one in clause.split()} & (_ASK | {'юу'}) and not _WISH.search(clause) and not _REQUEST.fullmatch(_word(clause.split()[-1]))]
    asked, told = [clause for clause in asked if clause not in plain_told], told + plain_told
    asked = [clause for clause in asked if not _STYLE.fullmatch(clause)] or asked
    questions = list(dict.fromkeys(one for one in map(_asked, asked) if re.search(r'\w{3}', one)))
    if not questions or len(questions) > MAX_QUESTIONS or len(questions) == 1 and not told and questions[0].strip(' ,.!?？').casefold() == written.strip(' ,.!?？').casefold():
        return None
    return Message(questions, told)
