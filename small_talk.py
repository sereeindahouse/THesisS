"""Messages that ask nothing of the school's texts: who writes here, what it can do, its language, a wish for a live person, nobody
answering the phone, the weather, a sum, a New Year's wish (12/31: of 24 unseen talks these were what went wrong most; «чи хүн үү
робот уу», «do you speak English» and «баяртай» in free words all got «За.»). Only recognises them: every reply is one of the
sentences written here, with the school's own phone, desk and hours. No model."""
import re

ROBOT = ('Би хүн биш, программ: Шинэ Монгол технологийн коллежийн ухаалаг туслах. Сургуулийн сайт болон сургуулиас өгсөн '
         'мэдээллээс хариулна. Хариулт олдохгүй бол хаана, хэнд хандахыг хэлнэ.')
ABILITIES = ('Би сургуулийн талаар эдгээрийг хэлж чадна:\n'
             '• Элсэлт, шалгалт, төлбөр, мэргэжил\n'
             '• Өрөө, давхар, албадын ажлын цаг\n'
             '• Анги, багшийн хичээлийн хуваарь, багшийн сургуулийн имэйл\n'
             '• Японд суралцах, дадлага хийх хөтөлбөр, клуб дугуйлан\n'
             'Хариулт олдохгүй бол хаана, хэнд хандахыг хэлнэ. Бичгээр эсвэл дуугаар асууж болно.')
LANGUAGE = ('Би монголоор хариулдаг. Асуултаа англи, япон хэлээр эсвэл латин үсгээр бичиж болно.\n'
            'I answer in Mongolian, but you can write your question in English.')

_FILLER = re.compile(r'(?<!\w)(?:сн\s+уу|sn\s+uu|за|зза|ok|okay|ок|окей|өө|аан|хаха|хэхэ|haha|hehe|hi|hello|hey|please|сайн\s+(?:байна\s+|байцгаана\s+)?уу|'
                     r'тэгвэл|бас|даа|шүү|шд|шдээ|юмаа|чинь|нь|нээрээ|уучлаарай|ер\s+нь)(?!\w)')
_SCHOOL = re.compile(r'сургууль|сургалт|коллеж|шмтк|элсэ|төлбөр|хичээл|шалгалт|багш|анги|тэнхим|мэргэж|номын|санхүү|алба|өрөө|давхар|хуваар|'
                     r'төгсөгч|хүүхэд|хүүхд|солилц|ярилцлага|дотуур|байранд|эчнээ|дадлага|оюутан|клуб|дугуйлан|захирал|тэтгэлэг|хөтөлбөр|олимпиад|эссэ|тодорхойлолт|диплом|баримт|бичиг|дүн|амар|амра|завсарла|school|college|teacher|major|exam|tuition|library|lesson')
_WHOM = re.compile(r'(?<!\w)(?:хэнд|хэнтэй|хэнээс|хаана|хаашаа|өөр\s+утас)(?!\w)')
# A second sentence in English that asks something: «Do you speak English? I want to know what majors your college has.» (1/2).
_ENGLISH_ASK = re.compile(r'\b(?:what|which|where|when|how|who|whose|want|need|tell|looking|interested|information)\b', re.I)
_ASKS = re.compile(r'(?<!\w)(?:хэзээ|хаана|хэдэн|хэд|яаж|хэрхэн|хэн|ямар|аль|юу|вэ|бэ|уу|үү|юу)(?!\w)|\?')

_WHO = re.compile(r'(?<!\w)(?:чи|та|энэ\s+чинь|нөгөө\s+талд|надтай)(?!\w)(?:\s+\w+){0,3}?\s+(?:(?:хүн|робот|бот|программ?|машин|хиймэл\s+оюун(?:\s+ухаан)?)\s+'
                  r'(?:уу|үү|мөн\s+үү|юм\s+уу|юм\s+бэ)|(?:ai|эй\s?ай)\s+(?:уу|юу|мөн\s+үү|юм\s+уу))(?!\w)|(?<!\w)энэ\s+(?:хүн|робот|бот|программ?)\s+(?:уу|үү|хариул\w*(?:\s+байна)?\s+уу)(?!\w)|(?<!\w)(?:are|r)\s+(?:you|u)\s+(?:some\s+(?:kind|sort)\s+of\s+)?(?:an?\s+)?(?:real|human|robot|bot|ai|person|machine)|'
                  r'(?<!\w)(?:чи|та)\s+(?:(?:чинь|өөрөө)\s+)?хэн\s+(?:бэ|юм|гэдэг)|(?<!\w)who\s+are\s+you|чамайг\s+хэн\s+гэдэг|чиний\s+нэр|таны\s+нэр\s+хэн|туслахын\s+нэр|your\s+name')
_ABLE = re.compile(r'(?<!\w)(?:чи|та)(?!\w)\s+(?:\w+\s+){0,2}?(?:юу(?:г|нд)?|юун\s+дээр|юугаар|ямар\s+(?:юм|зүйл))\s+(?:\w+\s+){0,2}?'
                   r'(?:чад|мэд|хийж\s+өг|хийдэг|тусал|тусла|хариул)\w*|(?<!\w)юу(?:г)?\s+асууж\s+бол|юугаар\s+тусал|(?<!\w)what\s+(?:can|do)\s+you\s+(?:do|know|help)|'
                   r'how\s+can\s+you\s+help|(?<!\w)(?:чи|та)\s+(?:бүгдийг|бүх\s+юм\w*)\s+мэд')
_TONGUE = re.compile(r'(?<!\w)(?:do|can|could)\s+(?:you|u|i)\s+(?:\w+\s+){0,2}?(?:speak|understand|know|answer|ask|write|talk|reply)\w*\s+(?:\w+\s+){0,3}?'
                     r'(?:english|japanese|russian|chinese|korean|mongolian)|(?<!\w)(?:чи|та)\s+(?:\w+\s+){0,2}?(?:англи|япон|орос|хятад|солонгос)\w*\s+(?:\w+\s+){0,2}?'
                     r'(?:ярь|ярих|мэд|чад|хариул|ойлго)\w*|(?<!\w)(?:англи|япон|орос)(?:аар|оор|ээр|\s+хэлээр)\s+(?:бичи|асуу|ярь|хариул)\w*\s+(?:бол|чад)\w*\s+(?:уу|юу)|'
                     r'(?<!\w)(?:латин|латинаар|галиг\w*|конничива|konnichiwa)(?:\s+\w+){0,4}?\s+(?:ойлго|бол|чад)\w*\s*(?:уу|юу)(?!\w)|'
                     r'(?:英語|日本語)(?:で|が|は)?\s*(?:話|わか|分か|大丈夫|いい|OK|ok|質問|できま)')
_PERSON = re.compile(r'(?<!\w)(?:амьд|жинхэнэ|бодит|жирийн)\s+(?:хүн|ажилтан)\w*|(?<!\w)(?:хүн|оператор|ажилтан)(?:тай|тэй|той)?(?:\s+нь)?\s+(?:шууд\s+)?(?:ярих|яримаар|ярья|ярьж|холбогд|холбож|холбоод)\w*|'
                     r'(?<!\w)оператортой(?!\w)|(?:talk|speak|chat)\s+(?:to|with)\s+(?:a\s+|an\s+)?(?:real\s+)?(?:human|person|someone|staff|operator)')
_NO_REPLY = re.compile(r'(?:утас|утсаа|утсыг|залга)\w*[^.?!]*?(?:авахгүй|авсангүй|авдаггүй|авч\s+өгөхгүй|өргөхгүй|холбогдохгүй|холбогдсонгүй)|'
                       r'(?:хэн\s+ч|нэг\s+ч\s+хүн)\s+(?:утас\w*\s+)?(?:авахгүй|авсангүй|өргөхгүй)')
_WEATHER = re.compile(r'(?<!\w)хэдэн\s+(?:градус|хэм)(?!\w)|цаг\s+агаар|агаарын\s+температур|(?<!\w)(?:цас|бороо)\s+(?:орох|орно|орж\s+байна)(?:\s+(?:уу|юу))?$|гадаа\s+(?:\w+\s+){0,2}(?:хүйтэн|дулаан)|(?<!\w)weather(?!\w)')
_SUM = re.compile(r'(?<![\w-])\d+(?:[.,]\d+)?\s*(?:[+*×÷]\s*|(?<=\d)\s?[xх]\s?)\d+(?=.*(?:=|(?<!\w)хэд(?!\w)|(?<!\w)бод))')
_CHORE = re.compile(r'(?<!\w)(?:онигоо|шүлэг|үлгэр|дуу|код|анекдот)\w*\s+(?:\w+\s+){0,2}?(?:хэлээд|хэлж|хэлээч|ярьж|яриад|яриач|ярьчих|бичээд|бичиж|бичээч|зохиогоод|зохиож|дуулаад|дуулж)(?!\w)|орчуул(?:аад|ж|аач|на)|'
                    r'(?:даалгав(?:ар|р)|бодлог)\w*\s+(?:\w+\s+){0,2}?(?:хийж|хийгээд|бодож|бодоод|бодоо?ч|тусал)\w*|(?<!\w)tell\s+(?:me\s+)?a\s+joke')
_WISH = re.compile(r'шинэ\s+жил\w*\s+(?:\w+\s+){0,2}?(?:мэнд|баяр|хүргэ)\w*|happy\s+(?:new\s+year|holidays?)|merry\s+christmas|(?<!\w)(?:баяр|цагаан\s+сар|сар\s+шинэ|наадм)\w*\s+(?:\w+\s+){0,2}?мэнд|明けまして|よいお年')
_BYE = re.compile(r'(?:^|\s)(?:баяртай|bayartai|bye|goodbye|дараа\s+уулзъя|сайн\s+сууж\s+байгаарай|さようなら)\s*[.!)]*\s*$')
# «за би бодъё, ээжээсээ асууя»: comes back later.
_LATER = re.compile(r'(?<!\w)(?:бодъё|бодий|бодьё|бодоод\s+үзье|бодож\s+(?:үзье|үзий|байж))(?!\w)|(?<!\w)(?:ээж|аав|эцэг|эх|хүү|охи|найз|эгч|ах|дүү)\w*(?:аас|ээс|оос|өөс)(?:аа|ээ|оо|өө)?\s+(?:асуу(?:я|й|чих\w*)|лавлая)(?!\w)')
_WANTS = re.compile(r'\w{2,}(?:аач|ээч|ооч|өөч|аарай|ээрэй|чихээч|маар|мээр|моор|мөөр)(?!\w)|(?<!\w)өгнө\s+үү')
_THANKS = re.compile(r'баярла(?:лаа|аа|лаа?шүү)|байрлаа|гялайлаа|thank|thx|ありがとう')
_HELLO = re.compile(r'(?:(?:би|танаас)\s+)?(?:(?:нэг\s+)?(?:юм|зүйл)\s+)?(?:лавлах|асуух)\s+(?:юм|зүйл)\s+(?:байна|бна|байнаа|байгаа)|(?:өглөөний|өдрийн|оройн)\s+мэнд(?:\s*ээ)?|(?:сонин\s+)?(?:юу|сонин\s+сайхан)\s+байна(?:\s+даа)?|сайн\s+(?:байна\s+|байцгаана\s+)?уу|sup|what\'?s\s+up|こんにちは|hello|hi')


# Words that may follow such a question and are a part of it: «… ярьж чаддаг уу», «… бодоод өгөөч», «45x12 хэд вэ хурдан».
_AFTER = re.compile(r'(?:чад|мэд|ойлго|хариул|хэл|байд|ярьд)(?:ах|эх|ох|х|даг|дэг|дог|аг|на|нэ|но)|бол(?:ох|но|дог|ж|оох)|уу|үү|юу|юм|вэ|бэ|ве|байна|байгаа|байх|байв|бна|бн|'
                    r'өг(?:өөч|ч|нө|өх|өөрэй)|холбо(?:ж|оод|оорой|ооч|оно)|боломж\w*|хэрэгтэй|хэн|гэдэг|гэж|яр(?:их|имаар|ья|ьж)|ямар|зүйл|асуу\w*|хийж|эхлээд|тэрийг|хэлчих|хэлээч|хэд|хурдан|шалга\w*|надад|чи|та|би|одоо|шууд|яг|л|ч|'
                    r'хүн|робот|бот|программ?|машин|эсвэл|мөн|[\d+*/=().×÷xх-]+|or|an?|the|of|staff|member|person|human|bot|robot|ai|typing|please|there|in|english|japanese|with|me|at|all|now|here')
# Whose speaking or meeting is asked about, when it is not the assistant's: «танай төгсөгчид япон хэлээр ярьж чаддаг уу», «япон хүнтэй ярих».
_OTHERS = re.compile(r'(?<!\w)(?:танай|манай|миний|охи|хүү|дүү|ажилт|хүмүүс|япон|англи|гадаад)\w*')


def _is_all(kind, pattern, said):
    """Whether the message is that and nothing more: at most four words before it, that ask or want nothing, and after it only words
    that belong to it. «Даалгавар хийж ирээгүй бол яах вэ» and «япон хүнтэй ярьж сурмаар байна» ask of the school (12/31 review)."""
    for one in pattern.finditer(said):
        before, after = said[:one.start()].strip(' ?'), said[one.end():].split()
        if len(before.split()) <= 4 and not _ASKS.search(before) and not _WANTS.search(before) and all(_AFTER.fullmatch(word.strip('?')) for word in after if word.strip('?')) \
                and not (kind in ('language', 'robot', 'person') and _OTHERS.search(before)):
            return True
    return False


def _plain(text):
    return re.sub(r'\s+', ' ', re.sub(r'[«»"“”()!,.;:…😀-🙏👍❤]+', ' ', str(text or '').casefold())).strip()


def kind_of(*texts, sure=True):
    """What such a message is, or ''. ``texts``: the message as typed and, when it was in Latin letters, as read. ``sure``: nobody
    has looked at it yet, so nothing of the school may be in it and it must be short; otherwise the question reader already said
    that nothing about the school is asked."""
    for text in texts:
        said = _plain(text)
        bare = ' '.join(_FILLER.sub(' ', said).split())
        words = len(re.findall(r'\w+', bare))
        if not said or len(said) > 200:
            continue
        # «сургуулийн утас авахгүй байна» is it too, «номын санч утсаа авахгүй байна, өөр хэнд үлдээх вэ» asks for somebody.
        if _NO_REPLY.search(said) and 'хураа' not in said and not (sure and (_SCHOOL.search(re.sub(r'(?:сургууль|сургуул|коллеж)\w*', '', bare)) or _WHOM.search(said))):
            return 'no_reply'
        if sure and (words > 12 or _SCHOOL.search(bare)):
            continue
        for kind, pattern in (('language', _TONGUE), ('robot', _WHO), ('abilities', _ABLE), ('person', _PERSON), ('outside', _WEATHER),
                              ('outside', _SUM), ('outside', _CHORE)):
            if (_is_all(kind, pattern, bare) or _is_all(kind, pattern, said)) if sure else (pattern.search(bare) or pattern.search(said)):
                return 'robot_abilities' if kind == 'robot' and re.search(r'(?<!\w)юу\s+(?:мэд|чад|хий)', said) else kind
        if words <= 8 and not _ASKS.search(said) and not _WANTS.search(re.sub(r'(?:байг|амр|сууж|явж)\w*', '', said)):
            if _WISH.search(said):
                return 'wish'
            if _BYE.search(said):
                return 'bye'
            if _LATER.search(said):
                return 'later'
            if _THANKS.search(said) and (not sure or words <= 4):
                return 'thanks'
        if _HELLO.fullmatch(bare) or _HELLO.fullmatch(said):
            return 'hello'
    # «… Та япон хэлээр ярьж чаддаг уу? Манай захирал япон хүн л дээ.»: one sentence asks it, the others ask nothing.
    for text in texts if sure else ():
        parts = [part for part in re.split(r'(?<=[.!?…])\s+', str(text or '')) if part.strip()]
        if 1 < len(parts) <= 4:
            kinds = [kind_of(part.rstrip(' ?!.')) for part in parts]
            strong = {kind for kind in kinds if kind in ('language', 'robot', 'abilities', 'robot_abilities')}
            if len(strong) == 1 and not any(not kind and (_ENGLISH_ASK.search(part) or _ASKS.search(_plain(part) + ('?' if '?' in part else '')) or _WANTS.search(_plain(part))) for kind, part in zip(kinds, parts)):
                return strong.pop()
    return ''


def asks_of_school(*texts):
    """Whether a message asks something and names a thing of the school: «гадаа хасах 30 байна, өнөөдөр хичээл орох болов уу» is no talk of the weather."""
    return any(_SCHOOL.search(_plain(text)) and _ASKS.search(_plain(text)) for text in texts)


def reply(kind, *, contact='', hours='', now='', scope=''):
    """The sentences for a kind. ``contact``: the school's phone and e-mail, ``hours``: «08:00–17:00», ``now``: what those hours say
    of this moment, said only when it explains why nobody answers, ``scope``: what this assistant is for."""
    closed = now if re.search(r'гадуур|алга|амр', now) else ''
    at = closed or ('Ажлын цаг ' + hours + '.' if hours else '')
    said = {
        'robot': ROBOT,
        'abilities': ABILITIES,
        'robot_abilities': 'Би хүн биш, программ: Шинэ Монгол технологийн коллежийн ухаалаг туслах.\n' + ABILITIES,
        'language': LANGUAGE,
        'person': f'Ажилтантай ярих бол Ресепшн (1-р давхар) дээр очих эсвэл утасдаарай. {contact} {at}',
        'no_reply': f'Уучлаарай, утас яагаад авахгүй байгааг эндээс мэдэх боломжгүй. {at} Имэйл бичих эсвэл Ресепшн (1-р давхар) дээр очиж '
                    f'асуугаарай. {contact}',
        'outside': scope,
        'wish': 'Баярлалаа! Танд ч бас сайн сайхан бүхнийг хүсье. Асуух зүйл гарвал бичээрэй.',
        'bye': 'Баяртай! Асуух зүйл гарвал дахин бичээрэй.',
        'thanks': 'Зүгээр ээ! Өөр асуух зүйл байвал асуугаарай.',
        'later': 'За, тэгээрэй. Асуух зүйл гарвал дахин бичээрэй.',
        'wait': 'За, хүлээж байя. Бэлэн болмогцоо бичээрэй.',
        'praise': 'Баярлалаа! Өөр асуух зүйл байвал бичээрэй.',
        'complaint': f'Уучлаарай. Юу хэрэгтэйгээ өөр үгээр бичээд үзээрэй, эсвэл ажилтнаас асуугаарай. {contact}',
        'hello': 'Сайн байна уу! Сургуулийн талаар юу мэдмээр байна вэ? Элсэлт, төлбөр, хуваарь, өрөө гэх мэтээс асуугаарай.',
    }.get(kind, '')
    return re.sub(r' {2,}', ' ', said).strip()
