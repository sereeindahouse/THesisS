"""One Mongolian word typed in Latin letters, found among the words people and the school use (12/27).

Chat spelling is not a letter-for-letter script: «heded», «hdd», «heddvgeer», «ochod», «uunteimaa» leave vowels out, write
«v», «u», «w» for ү and «o», «u» for ө. Reading the letters one by one (latin_query.py) gives words that do not exist, and one
such word is enough for the whole question to be «олдсонгүй». Here the typed word is compared with the words themselves: the
everyday words below in their usual forms, and the words of the school's own texts. The price of each letter pair says how
often people write it so; the cheapest known word wins, a commoner one before a rarer one. When no word is near, None.

No model and no outside service: a list of words, a table of prices and one alignment (the noisy-channel idea of spelling
correction, Kernighan, Church and Gale 1990; Byambadorj et al. 2020 for Mongolian written in Latin letters).
"""
import math
import re
from functools import lru_cache

# Words that do not change, the commonest first: they weigh most when two readings cost the same.
FIXED = '''вэ бэ уу үү юу юм нь бол гэж энэ тэр би та чи бид тэд надад танд бидэнд манай танай миний таны чиний түүний тэдний хэн хэнд хэнээс хэнтэй хэний
 хэзээ хэзээнээс хаана хаанаас хаашаа ямар аль алинд алийг хэд хэдэн хэддүгээр хэдээс хэдэд хэдийд хэдээр хичнээн яаж яагаад яах яавал яана
 тийм үгүй ийм тиймээ зүгээр болно болохгүй болох болж болдог болсон байна байгаа байдаг байсан байх байхгүй байвал байгаад бий алга
 одоо өнөөдөр маргааш нөгөөдөр өчигдөр дараа дараагийн өмнө өмнөх энд тэнд эндээс тэндээс ийшээ тийшээ бас мөн ба болон эсвэл харин гэхдээ
 тэгээд тэгвэл тэгэхээр тэгэх тэгнэ тэгсэн ингээд яг их бага маш арай хамгийн илүү нэг хоёр гурав дөрөв тав зургаа долоо найм ес арав
 нэгдүгээр хоёрдугаар гуравдугаар дөрөвдүгээр тавдугаар даваа мягмар лхагва пүрэв баасан бямба ням гараг гарагт гарагийн өдөр сар жил цаг минут
 сайн байна сайнуу баярлалаа баяртай уучлаарай за аан өө тийшээ гэсэн гэдэг гэхээр гэвэл гэх талаар тухай хүртэл хойш дээр доор дотор гадна
 дээш доош хамт хувь хувийн бүх бүгд бүр болгон ганц зарим өөр өөрөө өөрийн ер ерөнхийдөө үнэхээр яалаа ёстой хэрэгтэй хэрэг шаардлагатай
 заавал болов боловуу магадгүй шүү дээ биз даа шд бн ээ билээ вэ дээ цайны намрын хаврын өвлийн зуны өглөөний оройн ёсны хамтын нэрс нэрсийг онлайн клубын мэргэжлүүд мэргэжлээр цэргийн өөрөөр тулд эеш эш нийт нийтдээ бүгдээрээ захирлын захирлыг захирлаас захиралтай захиралд үнтэй юмаа ямаа ашгүй сонгоё явъя хөөрхөн манайд танайд манайх танайх манайхан болбол цагт цагаас өглөө орой үдээс амралтын
 товчхон товч дэлгэрэнгүй дахиад дахин бүтэн бүтнээр гээд гэхдээ хүүе хөөе мэдээж ойлголоо мэдэхгүй алинаас юугаар юуг юунд юунаас юутай
 надаас надтай түүнд түүнээс түүнийг түүнтэй тэднийг тэдэнд тэдэнтэй тэрний тэрийг энийг энэний үүнийг үүний үүнд түүгээр ингэж тэгж ингэхэд
 нөгөө нөгөөх түрүүн түрүүний саяын сая аваад эхний эхлээд эцэст сүүлийн сүүлд сүүлчийн дунд дундаж хооронд оронд болтол хүмүүс хүн хүний хүнд
 хүнтэй хүнээс хүүхэд хүүхдийн хүүхдэд хүүхдээ хүүхдүүд хүү охин хүүгээ охиноо найз найзтай найзынхаа ээж аав эцэг эх ах эгч дүү'''.split()

# Verb stems; the endings are added by the vowel of the stem (see _verb_forms).
VERBS = '''яв ор ол ав өг ир оч сур үз төл гар тав тат суу хий хэл сонс сонго асуу хариул уулз ярь бич унш заа мэд мэдэ- сана бод бодо- хүс
 төгс элс эл элсүүл бүртгүүл бүртгэ бүрдүүл бүрд эхэл эхлэ- дуус дууса- тэнц уна ун тасал тасла- хоцор хоцро- чөлөөл ажилла амьдар байрла
 хэрэглэ ашигла ханда холбогд холбогдо- холбо залга илгээ явуул хүргэ хүлээ хүр хүрэ- нээ нээгд нээгдэ- хаа хаагд хаагда- эхлүүл шилж шилжи- дэвш
 дэвши- гүйц гүйцээ хөнгөл хөнгөлө- хуваа хуваарил үнэл дүгнэ тооц тооцо- нэм хас тогло тоглуул сонирх сонирхо- тусла дэмж дэмжи- хамрагд
 хамрагда- оролц оролцо- байгуул зээл буцаа соли солигд өөрчил өөрчлө- засвар зас худалд худалдаа зар зарла гарга шалга
 шалгар шалгаруул баталга үзүүл харуул хар хара- хай ойлго тайлбарла танилц танилцуул эргэ буц хөдөл хөдлө- сууж буу хоолло ид идэ- уу
 унт унта- төр төрүүл өс өсө- ажиллуул төлүүл хөтөл хөтлө- хариуц хариуца- удирд удирда- зохио бүтээ үйлдвэрлэ суралц суралца- эзэмш эзэмши-
 даа даалга гэрээл болго олго үлд үлдэ- үлдээ алд алда- март марта- тохир тохиро- таар таара- зөвшөөр хориг хоригло итгэ ай
 инээ уйла баярла гомд гомдо- чад чада- эзл эзлэ- нэвтэр нэвтрэ- суулга ачаалла хэвлэ бөглө зур зура-
 дууд дуудуул залра зогс зогсо- зогсоо давт давта- дав дава- хичээ хичээллэ тарх тар тара- хура цугла ури- зочил зочло- айлчил айлчла- хэтэр ойлгуул
 хас хасагд хасагда- хөөгд хөөгдө- нийл бай бол боло- яа гэ тэг ингэ хийгд хийгдэ- заагд заагда- үргэлжил үргэлжлэ- дэлгэрүүл товчил бэлтгэ сануул нэвтрүүл зогсоо сэтгэ зохиогд зохицуул мөрдө дага'''.split()

# Nouns, adjectives; case endings are added (see _noun_forms).
NOUNS = '''сургууль коллеж тэнхим анги танхим өрөө давхар байр байшин хаяг утас дугаар имэйл сайт хуудас мэдээ мэдээлэл зураг бичиг баримт материал журам дүрэм
 дүн оноо голч үнэлгээ шалгалт хичээл хуваарь кредит курс семестр улирал амралт завсарлага үд хоол гуанз цай номын сан ном лаборатори лаб заал спорт
 багш захирал эрхлэгч менежер ажилтан мэргэжилтэн эмч нягтлан сэтгэлзүйч оюутан сурагч төгсөгч элсэгч зөвлөл клуб дугуйлан секц тэмцээн олимпиад уралдаан
 төлбөр үнэ мөнгө төгрөг иен зардал хураамж хөнгөлөлт тэтгэлэг зээл данс гэрээ цалин урьдчилгаа хувь элсэлт бүртгэл өргөдөл анкет эссэ ярилцлага тодорхойлолт
 гэрчилгээ диплом бакалавр магистр зэрэг мэргэжил хөтөлбөр инженер механик барилга хими цахилгаан компьютер программ программчлал програмчлал хангамж сүлжээ
 математик физик химийн алгебр геометр хэл англи япон монгол орос дэд дизайн зураг архитектур робот робокон төсөл судалгаа туршилт дадлага ажил компани байгууллага
 үйлдвэр карьер төв алба санхүү сургалт удирдлага захиргаа хамгаалалт жижүүр цэрэг виз паспорт төлөвлөгөө арга хэмжээ өдөрлөг нээлттэй хаалга автобус буудал зогсоол
 машин зам дүүрэг хороо хот хөдөө аймаг орон дотуур байр орчин аюулгүй байдал тусламж эрүүл мэнд өвчин өвчтэй вакцин хувцас дүрэмт форм гутал сахилга ирц таслалт
 чөлөө шалтгаан асуудал асуулт хариулт хариу жишээ даалгавар бодлого түвшин шаардлага нөхцөл боломж эрх үүрэг насан нас эрэгтэй эмэгтэй хүйс нэр овог хүсэлт
 гомдол санал сэтгэгдэл зөвлөгөө сар долоо хоног хугацаа эхлэл төгсгөл намар хавар өвөл зун их дээд бага дунд ахлах
 хэцүү амархан гоё муу сайн том жижиг хямд үнэтэй үнэгүй төлбөргүй төлбөртэй цалинтай чухал хурдан удаан хол ойр шинэ хуучин зөв буруу худлаа үнэн завтай завгүй
 сагс сагсан бөмбөг волейбол хөлбөмбөг теннис бүжиг дуу хөгжим гитар иог шатар кибер тоглоом анхан сонирхолтой хүнд хөнгөн онцгой ерөнхий тусгай албан  коосэн монбүшёо стипенд ажлын байр аюул дарга туслах сантехник нярав номын санч номч эдийн засаг үйлчилгээ цэс уулзалт өнгө туршлага ур чадвар давуу тал сул тал
 тоног төхөөрөмж принтер интернет вайфай нууц үг үнэмлэх хэлхээ хөдөлгөөн анхаарал ангийнхан мэргэжлийн туслалцаа бүртгүүлэгч магадлан итгэмжлэл стандарт дипломын төгсөлт гадаад дотоод харилцаа солилцоо хандив ажиллагаа'''.split()

_BACK, _ROUND = set('аоуяёыюА'), set('о ё'.split())


def _harmony(stem):
    """The vowel of an ending: а, о, э or ө."""
    first = next((letter for letter in stem if letter in 'аоуяёюэөүеи'), 'э')
    strong = [letter for letter in stem if letter in 'аоуяёэөү']
    if any(letter in 'аоуяё' for letter in strong) or first == 'ю':
        return 'о' if strong and strong[0] in 'оё' and not any(letter in 'ау' for letter in strong) else 'а'
    return 'ө' if strong and strong[0] == 'ө' else 'э'


def _verb_forms(stem):
    if stem.endswith('-'):      # «эхлэ-» beside «эхэл»: only the endings that make the vowel move («эхлэх», «эхлээд»)
        stem, vowel = stem[:-1], _harmony(stem)
        root = stem[:-1]
        return [stem + end.replace('а', vowel) for end in ('х', 'хад', 'хгүй', 'хаар', 'гч', 'на', 'хдаа')] + [
            stem + ('хын' if vowel in 'ао' else 'хийн'), root + vowel * 2 + 'д', root + vowel * 2 + 'ч']
    vowel, ends = _harmony(stem), stem[-1] in 'аоуэөүиыйь'
    link = '' if ends else 'и' if stem[-1] in 'жчш' else vowel
    short = '' if ends or stem[-1] in 'лрнмбвг' and stem[-2] in 'аоуэөүиеяёй' else link      # «эхэлдэг», but «төгсдөг», «уулзаж»
    long = ('г' if stem[-2:] in ('аа', 'оо', 'уу', 'ээ', 'өө', 'үү') or stem[-1] in 'йи' else '') + vowel * 2
    root = stem[:-1] if ends and long[0] != 'г' else stem
    forms = [stem + link + 'х', stem + 'ж', stem + 'ч', stem + short + 'ж', stem + 'даг'.replace('а', vowel), stem + short + 'даг'.replace('а', vowel),
             stem + 'сан'.replace('а', vowel), stem + short + 'сан'.replace('а', vowel), stem + 'на'.replace('а', vowel), stem + short + 'на'.replace('а', vowel),
             root + long + 'д', stem + short + 'вал'.replace('а', vowel), stem + ('бал' if stem[-1] in 'влмн' else 'вал').replace('а', vowel),
             stem + 'маар'.replace('а', vowel), stem + short + 'маар'.replace('а', vowel), root + long + 'ч', stem + link + 'хад'.replace('а', vowel),
             stem + link + 'хгүй', stem + 'даггүй'.replace('а', vowel), stem + 'сангүй'.replace('а', vowel), stem + link + 'хаар'.replace('а', vowel),
             stem + link + 'хын' if vowel in 'ао' else stem + link + 'хийн', stem + 'лаа'.replace('а', vowel), stem + link + 'гч',
             stem + 'сны'.replace('а', vowel) if vowel in 'ао' else stem + 'сний', stem + 'санд'.replace('а', vowel), stem + link + 'хдаа'.replace('а', vowel),
             stem + ('ъя' if vowel == 'а' else 'ъё' if vowel == 'о' else 'ье')]
    return forms + ([stem + ('уул' if vowel in 'ао' else 'үүл') + ending.replace('а', vowel) for ending in ('ах', 'даг', 'ж', 'сан', 'на')] if not ends else [])


def _noun_forms(stem):
    vowel, back = _harmony(stem), _harmony(stem) in 'ао'
    ends = stem[-1] in 'аоуэөүиыйь'
    long = stem[-2:] in ('аа', 'оо', 'уу', 'ээ', 'өө', 'үү', 'ой', 'ай', 'эй')
    soft = stem[-1] in 'жчшгкиь'
    base = stem[:-1] if stem[-1] in 'ьи' else stem
    of = [stem + 'гийн', stem + 'н'] if long else [(stem[:-1] if ends else stem) + ('ын' if back and not soft else 'ийн'), base + 'ийн']
    forms = [stem, *of, stem + 'г', stem + 'д', stem + 'т', stem + ('т' if ends else vowel + 'нд'), base + ('ыг' if back and not soft else 'ийг'),
             stem + ('тай' if vowel == 'а' else 'той' if vowel == 'о' else 'тэй')]
    root = stem if long else (stem[:-1] if stem[-1] in 'аоэөьи' else stem)
    link = 'г' if long else ''
    forms += [root + link + vowel * 2 + 'с', root + link + vowel * 2 + 'р', root + link + vowel * 2, stem + 'гүй',
              root + link + ('ууд' if back else 'үүд'), root + link + ('уудын' if back else 'үүдийн')]
    if long:
        forms += [stem + 'нд', stem + 'ний', stem + 'ны', stem + 'нээс', stem + 'нөөс', stem + 'наас']
    return forms


@lru_cache(maxsize=1)
def everyday():
    """{word: how common} of the everyday words in their usual forms."""
    words = {}
    for number, word in enumerate(FIXED):
        words[word] = max(words.get(word, 0), 400 - number)
    for stems, forms in ((VERBS, _verb_forms), (NOUNS, _noun_forms)):
        for stem in stems:
            for order, form in enumerate(forms(stem)):
                if re.fullmatch('[а-яөүё]+', form):
                    words[form] = max(words.get(form, 0), 40 if order == 0 else 12)
    return words


# (typed letters, letters meant): price. What is not here costs a full mistake.
_PAIRS = {}
for entry in '''
a а 0|b б 0|v б .6|w б .6|b в .6|c ц .1|c с .5|c ч .6|d д 0|d т .8|e э 0|e е 0|e и .7|e ө .6|f ф 0|f п .8|g г 0|h х 0|h к .8|i и 0|i й .05|i ы .1|i ь .05|i э .8|i я .8
j ж 0|j з .9|k к 0|k х .4|l л 0|m м 0|n н 0|o о 0|o ө 0|o у .4|o ү .6|p п 0|p б .8|p ф .7|q ө .1|q ү .3|r р 0|s с 0|s ш .8|s ц .8|t т 0|t д .7|t ц .9
u у 0|u ү 0|u ө .1|u о .5|v в 0|v ү .05|v у .4|v ө .6|w в .05|w ү .5|w у .6|x х 0|y й .05|y ы .05|y ү .3|y ь .15|y я .4|y ю .5|y и .3|z з 0|z ж .8|a я .5|u ю .4
sh ш 0|ch ч 0|ts ц 0|kh х 0|zh ж 0|dj ж .1|ck к .2|ph ф .2|ya я 0|yu ю 0|yo ё 0|ye е 0|ia я .2|iu ю .3|io ё .4|yv ю .1|yy ы .2|ee э .3|ie е .4|ai ай 0
oi өй .05|e ай .7|ae ай .3|ii ий 0|ii ы 0|y ий .2|i ий .15|uu уу 0|vv үү 0|uu үү 0|uu өө .1|oo өө 0|oo оо 0|ww үү .4|v үү .2|u уу .2|u үү .2|o оо .2|o өө .2|a аа .15|e ээ .15'''.replace('\n', '|').strip('|').split('|'):
    _typed, _meant, _price = entry.split()
    _PAIRS.setdefault(_typed, {})[_meant] = float(_price)
_VOWELS = set('аоуэөүиеёюяыйьъ')


def price(typed, word, limit=9.0):
    """What it costs to say that ``word`` was typed ``typed``: 0 for the plain spelling."""
    rows, columns = len(typed), len(word)
    best = [[math.inf] * (columns + 1) for _ in range(rows + 1)]
    best[0][0] = 0.0
    for i in range(rows + 1):
        for j in range(columns + 1):
            here = best[i][j]
            if here > limit:
                continue
            if j < columns:                                         # a letter of the word was left out
                letter = word[j]
                left = (.1 if letter in 'ьъ' else .2 if letter == 'й' else .15 if j and letter == word[j - 1] else .4 if 0 < j < columns - 1 else .7) \
                    if letter in _VOWELS else (.6 if j and letter == word[j - 1] else .7 if letter == 'н' and j == columns - 1 else 1.4)
                if i == rows and j < columns and rows:
                    left = max(left, .45)                           # the ending changes the meaning: «анги», «ангийн»
                best[i][j + 1] = min(best[i][j + 1], here + left)
            if i < rows:                                            # a letter too many
                extra = .3 if i and typed[i] == typed[i - 1] else 1.0 if typed[i] in 'aeiouyvw' else 1.4
                best[i + 1][j] = min(best[i + 1][j], here + extra)
                for take in (1, 2):
                    for meant, cost in _PAIRS.get(typed[i:i + take], {}).items() if i + take <= rows else ():
                        if word.startswith(meant, j):
                            best[i + take][j + len(meant)] = min(best[i + take][j + len(meant)], here + cost)
                if j < columns:
                    both = typed[i] in 'aeiouy' and word[j] in _VOWELS
                    best[i + 1][j + 1] = min(best[i + 1][j + 1], here + (.9 if both else 1.5))
    return best[rows][columns]


_KEYS = str.maketrans({'к': 'х', 'ц': 'c', 'с': 's', 'ш': 's', 'ч': 'c', 'б': 'b', 'в': 'b', 'г': 'g', 'д': 'd', 'т': 't', 'ж': 'j', 'з': 'j', 'л': 'l',
                       'м': 'm', 'н': 'n', 'п': 'p', 'ф': 'p', 'р': 'r', 'х': 'х', 'щ': 's'})


def _key(word):
    """The consonants of a Cyrillic word, near ones alike and doubled ones once: how the words are looked up."""
    return re.sub(r'(.)\1+', r'\1', ''.join(letter for letter in word if letter not in _VOWELS).translate(_KEYS))


def _typed_keys(typed):
    """The same of a typed word; «v», «w» and «y» may be vowels, «c» is ц, ч or с."""
    text = typed.replace('sh', 'S').replace('ch', 'C').replace('ts', 'C').replace('kh', 'H').replace('zh', 'J').replace('ck', 'k')
    keys = ['']
    for letter in text:
        one = {'S': 's', 'C': 'c', 'H': 'х', 'J': 'j', 'h': 'х', 'k': 'х', 'x': 'х', 'z': 'j', 'j': 'j', 'f': 'p', 'c': 'cs'}.get(letter, letter)
        if letter in 'aeiouyq':
            continue
        adds = ['b', ''] if letter in 'vw' else list(one)
        keys = [key + add for key in keys for add in adds][:16]
    return list(dict.fromkeys(re.sub(r'(.)\1+', r'\1', key) for key in keys))


class Words:
    """The known words, looked up by their consonants."""
    def __init__(self, counts=None):
        self.common = dict(everyday())
        for word, count in (counts or {}).items():
            if len(word) > 1:
                self.common[word] = self.common.get(word, 0) + count
        self.by_key, self.near_key = {}, {}
        for word in self.common:
            self.by_key.setdefault(_key(word), []).append(word)
        for key in self.by_key:
            if len(key) >= 4:
                for index in range(len(key)):
                    self.near_key.setdefault(key[:index] + key[index + 1:], set()).add(key)
        self._read = {}

    def read(self, typed):
        """(the word meant, its price) or None when no known word is near."""
        typed = typed.casefold()
        if typed not in self._read:
            if len(self._read) > 20000:
                self._read.clear()
            self._read[typed] = self._find(typed)
        return self._read[typed]

    def _find(self, typed):
        keys = [key for key in _typed_keys(typed)]
        found = {word for key in keys for word in self.by_key.get(key, ())}
        best = self._best(typed, found)
        allowed = .25 + .17 * len(typed)
        if best is None or best[1] > min(allowed, 1.0):
            near = set()
            for key in keys:                                        # one consonant left out, one too many, one mistyped
                if len(key) >= 3:
                    near |= self.near_key.get(key, set())
                    for index in range(len(key)):
                        shorter = key[:index] + key[index + 1:]
                        if len(shorter) >= 3:
                            near |= ({shorter} & self.by_key.keys()) | self.near_key.get(shorter, set())
            other = self._best(typed, {word for key in near for word in self.by_key[key]})
            best = min((one for one in (best, other) if one), key=lambda one: one[2], default=None)
        return best[:2] if best and best[1] <= min(allowed, 2.1) else None

    def _best(self, typed, words):
        ranked = []
        for word in words:
            if abs(len(word) - len(typed)) <= 6:
                cost = price(typed, word, 3.0)
                if cost < 3.0:
                    ranked.append((word, cost, cost - .09 * math.log(1 + self.common[word])))
        return min(ranked, key=lambda one: (one[2], one[0]), default=None)
