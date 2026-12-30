"""Mongolian typed in Latin letters, read in Cyrillic before the question is planned (2026-11-23).

People type Mongolian in Latin letters on a phone («surguuli haana bdag ve», «dotuur bair bga yu»); the system
answered none of them (papers/52, 11/23 test: 0 of 9). The user asked on 11/23 evening that the 40 check
questions work, two of which are in Latin letters (Q19, Q23); papers/52 §5 keeps the full study (Byambadorj et
al., 2020, a trained model) as future work. This is the small rule-based part of proposal (1)+(2):

  * the usual shortenings first («bdag» байдаг, «bga» байгаа, «bn» байна, «ve» вэ …);
  * letter groups by the usual chat spelling (sh ш, ch ч, ts ц, kh х, ya я, yu ю …);
  * an ambiguous letter (o о/ө, u у/ү/ө, e э/е, i и/ь/ий) is chosen by the words the school's own texts use
    (the most frequent spelling found there), otherwise the first reading.

Only a question written entirely in Latin letters is converted, and not an English one («where is room 508»,
which the reception path reads as it is). The visitor is shown how it was read («Ингэж ойлголоо: …»).
"""
import re
from collections import Counter

from latin_words import Words

SHORT = {
    'bdag': 'байдаг', 'bgaa': 'байгаа', 'bga': 'байгаа', 'bn': 'байна', 'bnu': 'байна уу', 'bnuu': 'байна уу',
    'bhgui': 'байхгүй', 'bhq': 'байх', 've': 'вэ', 'be': 'бэ', 'yu': 'юу', 'yuu': 'юу', 'uu': 'уу', 'vv': 'үү',
    'yum': 'юм', 'ene': 'энэ', 'ter': 'тэр', 'end': 'энд', 'tend': 'тэнд', 'haana': 'хаана', 'hezee': 'хэзээ',
    'heden': 'хэдэн', 'hed': 'хэд', 'hen': 'хэн', 'yamar': 'ямар', 'yaj': 'яаж', 'bagsh': 'багш', 'surguuli': 'сургууль',
    'surguuliin': 'сургуулийн', 'tanai': 'танай', 'manai': 'манай', 'ni': 'нь', 'bol': 'бол', 'gej': 'гэж',
    'bolomj': 'боломж', 'bolno': 'болно', 'boloh': 'болох', 'hereg': 'хэрэг', 'tsag': 'цаг', 'davhar': 'давхар',
    'davhart': 'давхарт', 'oroo': 'өрөө', 'uruu': 'өрөө', 'too': 'тоо', 'toot': 'тоот',
}
# 12/20 (papers: runtime/eval/latin-r1220-plan.md R2): clippings seen in a 120-question Latin bank, one reading each.
SHORT.update({
    # 12/27: five visitors' talks (runtime/eval/talk-memory-20261226/round3.json).
    'esh': 'ЭЕШ', 'eesh': 'ЭЕШ', 'eyesh': 'ЭЕШ', 'we': 'вэ', 'bee': 'бэ', 'bdgu': 'байдаг уу', 'bdg': 'байдаг', 'bdag': 'байдаг', 'bna': 'байна', 'bsan': 'байсан', 'bsn': 'байсан',
    'bh': 'байх', 'baih': 'байх', 'ym': 'юм', 'um': 'юм', 'yumu': 'юм уу', 'umu': 'юм уу', 'gdg': 'гэдэг', 'gsn': 'гэсэн', 'gj': 'гэж', 'gwl': 'гэвэл', 'gvl': 'гэвэл', 'gd': 'гээд',
    'tgd': 'тэгээд', 'tged': 'тэгээд', 'tgeed': 'тэгээд', 'tgvl': 'тэгвэл', 'tgwl': 'тэгвэл', 'tegvel': 'тэгвэл', 'hd': 'хэд', 'hdn': 'хэдэн', 'hden': 'хэдэн', 'hnd': 'хэнд', 'hn': 'хэн',
    'hzee': 'хэзээ', 'hzeenees': 'хэзээнээс', 'ymr': 'ямар', 'yr': 'ер', 'ylgaa': 'ялгаа', 'sn': 'сайн', 'sain': 'сайн', 'sb': 'сайн байна', 'snu': 'сайн уу', 'sbnu': 'сайн байна уу', 'bnau': 'байна уу',
    'yv': 'юу', 'yw': 'юу', 'v': 'вэ', 'w': 'вэ', 'n': 'нь', 'ny': 'нь', 'iin': 'ийн', 'mni': 'минь', 'chini': 'чинь', 'hvvj': 'хувааж', 'hvvh': 'хуваах', 'bnshd': 'байна шүү дээ',
    'r': 'р', 'aan': 'аан', 'yahv': 'яах вэ', 'yahav': 'яах вэ', 'yahw': 'яах вэ', 'japan': 'япон', 'club': 'клуб', 'kosen': 'коосэн', 'koosen': 'коосэн', 'online': 'онлайн',
    'unsan': 'унасан', 'math': 'математик', 'mat': 'математик', 'matematik': 'математик', 'komp': 'компьютер', 'kompi': 'компьютер', 'kompiig': 'компьютерийг',
    'teneh': 'тэнцэх', 'nii': 'нийт', 'bay': 'баяртай', 'unteimaa': 'үнэтэй юмаа', 'proga': 'программ', 'nmct': 'ШМТК', 'baidgiim': 'байдаг юм', 'bdgiin': 'байдаг юм', 'bdgiim': 'байдаг юм', 'uuruu': 'өөрөө', 'bich': 'бич', 'monbusho': 'монбүшё', 'tuund': 'түүнд',
    'emchiin': 'эмчийн', 'ajildag': 'ажилладаг', 'ajilladag': 'ажилладаг', 'uruund': 'өрөөнд', 'oroond': 'өрөөнд',
    'oyutan': 'оюутан', 'oyutnii': 'оюутны', 'uyutnii': 'оюутны', 'surguuld': 'сургуульд',
    'tolboroo': 'төлбөрөө', 'tulburuu': 'төлбөрөө', 'ymar': 'ямар', 'hrhn': 'хэрхэн', 'hrgtei': 'хэрэгтэй',
    'huu': 'хүү', 'heddugeer': 'хэддүгээр', 'hedduger': 'хэддүгээр', 'heddvgeer': 'хэддүгээр', 'bdg': 'байдаг', 'bolh': 'болох', 'tuunii': 'түүний', 'imeil': 'имэйл', 'emeil': 'имэйл', 'hayag': 'хаяг',
    'bagshiin': 'багшийн',
    # 12/23 (blind reading): «tuuntei yaj uulzah ve» was read «туунтэй», so the person just named was lost.
    'tuuntei': 'түүнтэй', 'tvvntei': 'түүнтэй', 'hediid': 'хэдийд', 'cagiin': 'цагийн', 'huwaari': 'хуваарь',
    'zurgiin': 'зургийн', 'tsee': 'цээж', 'tseej': 'цээж',
    # 12/27, the second five visitors (round4.json).
    'japond': 'японд', 'japand': 'японд', 'ongorhoi': 'онгорхой', 'onghorhoi': 'онгорхой', 'ongoid': 'онгойдог', 'ongoidog': 'онгойдог', 'dugliin': 'дугуйлангийн',
    'hunguluit': 'хөнгөлөлт', 'hongololt': 'хөнгөлөлт', 'heduul': 'хэд', 'tnd': 'тэнд', 'bymbad': 'бямбад', 'bymba': 'бямба', 'sangiin': 'сангийн', 'inj': 'инженер',
    'tenhimiinh': 'тэнхимийнх', 'praktik': 'дадлага', 'uneteimaa': 'үнэтэй юмаа', 'thx': 'баярлалаа', 'mandag': 'даваа гарагт', 'gert': 'гэрт', 'yavuuldag': 'явуулдаг',
    'cantin': 'гуанз', 'kantin': 'гуанз', 'hasagddag': 'хасагддаг', 'aas': 'аас', 'erhleg': 'эрхлэгч',
})
# 12/21 (board names-9): «emiin uruu» (the doctor's room) — «эмийн» (of a medicine) is no room.
# 12/24: follow-ups too short to be recognised as a Latin question («utas n», «tvvnii email»).
FOLLOW_UP = re.compile(r'(?:(?:t(?:uu|vv)n(?:ii|iig)|ter\s+bagshiin|bagshiin|ter|ene)\s+)?(?:e?mail|utas|oroo|tsag|hayag|hicheel)'
                       r'(?:\s+(?:n|ni|ny))?\s*[?.!]*', re.I)
FOLLOW_WORDS = {'n': 'нь', 'ni': 'нь', 'ny': 'нь', 'mail': 'имэйл', 'tvvnii': 'түүний', 'tvvniig': 'түүнийг', 'hayag': 'хаяг'}
DOCTOR_ROOM = re.compile(r'(?<![a-z])emiin(?=\s+(?:uruu|oroo|uruund|oroond)(?![a-z]))', re.I)
# 11/30, the user: «kompyuteriin uhaanii tenhimiin erhlegch hen be» was read «компютэрийн ухааний …»: chat spelling
# writes the soft sign before я, ю, е as nothing («pyu» = «пью») and «-ын» like «-ийн» («ii»), so those readings
# must be among the candidates for the school's own words to pick «компьютерын», «ухааны».
UNITS = (('sh', ['ш']), ('ch', ['ч']), ('ts', ['ц']), ('kh', ['х']), ('zh', ['ж']), ('ya', ['я', 'ья']),
         ('yu', ['ю', 'ью']), ('ye', ['е', 'ье']), ('yo', ['ё']), ('ai', ['ай']), ('ei', ['эй']), ('oi', ['ой', 'өй']),
         ('ui', ['уй', 'үй']), ('ii', ['ий', 'ы']), ('aa', ['аа']), ('ee', ['ээ']), ('oo', ['оо', 'өө']), ('uu', ['уу', 'үү', 'өө']),
         ('a', ['а']), ('b', ['б']), ('c', ['ц', 'с']), ('d', ['д']), ('e', ['э', 'е']), ('f', ['ф']), ('g', ['г']),
         ('h', ['х']), ('i', ['и', 'ь', 'ий']), ('j', ['ж']), ('k', ['к', 'х']), ('l', ['л']), ('m', ['м']), ('n', ['н']),
         ('o', ['о', 'ө']), ('p', ['п']), ('q', ['ө']), ('r', ['р']), ('s', ['с']), ('t', ['т']), ('u', ['у', 'ү', 'ө']),
         ('v', ['в', 'ү']), ('w', ['в']), ('x', ['х']), ('y', ['ы', 'й', 'ү']), ('z', ['з']))
# «tulbur» is «төлбөр»: «u» stands for у, ү and ө in chat spelling (the school's words decide).
ENGLISH = frozenset('''where is the what when who how room teacher are you do does can i a an of in on at to for and my me your we our it its
 this that there was were will would should could have has had not no yes with from about many much long which whose why cost fee
 fees tuition school college student students library open opens close closes time today tomorrow please tell show need want get
 give help find contact phone number address office principal director class classes schedule exam exams admission apply register
 registration program course english japanese dormitory scholarship hello hi thanks thank good morning lesson lessons start starts
 or if so late next week year day'''.split())
# 12/25 review: «when does the term end» was read as Mongolian for its «end» (энд). These decide only with no English word.
WEAK = frozenset(('be', 'end', 'too', 'hen', 'bol', 'ter', 'yum', 'tend'))
# A message of only such words is Mongolian however short: «margaash», «za bayarlalaa».
ALONE = {'margaash': 'маргааш', 'unuudur': 'өнөөдөр', 'onoodor': 'өнөөдөр', 'unuuder': 'өнөөдөр', 'nuguudur': 'нөгөөдөр',
         'bayarlalaa': 'баярлалаа', 'bayrlalaa': 'баярлалаа', 'bayrlaa': 'баярлалаа', 'bayartai': 'баяртай', 'bayarllaa': 'баярлалаа', 'za': 'за', 'odoo': 'одоо', 'sain': 'сайн',
         'baina': 'байна', 'daavaa': 'даваа', 'davaa': 'даваа', 'myagmar': 'мягмар', 'lhagva': 'лхагва', 'purev': 'пүрэв',
         'baasan': 'баасан', 'garagt': 'гарагт', 'garigt': 'гарагт', 'zahiral': 'захирал', 'huvaari': 'хуваарь'}
# Latin letters that look like Cyrillic ones, typed or copied inside a Cyrillic word («Hучит», «КU-4», «нoмын»).
_LOOKS = str.maketrans('aoecpxyAOECPXYHKMTBU', 'аоесрхуАОЕСРХУНКМТВУ')
_MIXED = re.compile(r'[A-Za-zА-Яа-яӨөҮүЁё]+')


def same_looking(text):
    """The text with look-alike Latin letters inside a Cyrillic word written in Cyrillic, and «МИ-З» read «МИ-3»."""
    def word(match):
        piece = match.group()
        latin = re.sub(r'[^A-Za-z]', '', piece)
        return (piece.translate(_LOOKS) if latin and len(latin) < len(piece) and latin.translate(_LOOKS).isascii() is False
                and not re.search(r'[A-Za-z]', piece.translate(_LOOKS)) else piece)
    return re.sub(r'(?<![\w-])([А-ЯӨҮЁ]{2}-?)[ЗзO](?![\w])', lambda code: code.group(1) + ('3' if code.group()[-1] in 'Зз' else '0'),
                  _MIXED.sub(word, text))


_SOUNDS = str.maketrans('abdeghiklmnoprstuvzABDEGHIKLMNOPRSTUVZ', 'абдегхиклмнопрстувзАБДЕГХИКЛМНОПРСТУВЗ')


def one_letter_off(text):
    """A text the language model wrote, with a stray Latin letter inside a Cyrillic word written in Cyrillic: «алbаны» found no office (12/29)."""
    def word(match):
        piece = match.group()
        latin = len(re.findall(r'[A-Za-z]', piece))
        return piece.translate(_SOUNDS) if 0 < latin <= 2 and len(piece) - latin >= 3 else piece
    return _MIXED.sub(word, same_looking(text))


# Names written in Latin letters on the school's own pages stay as they are («QPay» is no «өпаы»).
KEEP = frozenset('qpay sakura internet arc jica nmct it moodle facebook messenger zoom gmail email google python java robocon naprock '
                 'wifi password pin'.split())
# 12/09 code review #13: the words the privacy refusals look for are read one way only. The school's texts chose «нууц уг»
# for «nuuts ug» («уг» is commoner there than «үг»), «регистер» and «утасний», and the questions passed without the
# refusal for a password, a register number or a mobile. These readings are not used to tell Mongolian from English.
PRIVATE_WORDS = {
    'nuuts': 'нууц', 'nuuc': 'нууц', 'ug': 'үг', 'ugee': 'үгээ', 'ugiig': 'үгийг', 'ugiin': 'үгийн',
    'register': 'регистр', 'registr': 'регистр', 'regestr': 'регистр', 'registeriin': 'регистрийн',
    'registriin': 'регистрийн', 'registeree': 'регистрээ', 'registree': 'регистрээ',
    'pasport': 'паспорт', 'passport': 'паспорт', 'pasportiin': 'паспортын', 'passportiin': 'паспортын',
    'utas': 'утас', 'utasnii': 'утасны', 'utasny': 'утасны', 'utasni': 'утасны', 'utsaar': 'утсаар',
    'utsiig': 'утсыг', 'utsig': 'утсыг', 'gar': 'гар', 'dugaar': 'дугаар', 'dugaariig': 'дугаарыг',
    'dugaaryg': 'дугаарыг', 'dugaarig': 'дугаарыг', 'kod': 'код',
}
_LATIN_WORD = re.compile(r'[a-z]+')
MAX_CANDIDATES = 512


def _options(word):
    """Readings of each letter group, longest group first."""
    options, position = [], 0
    while position < len(word):
        for unit, readings in UNITS:
            if word.startswith(unit, position):
                options.append(readings)
                position += len(unit)
                break
        else:
            return None
    return options


def _spellings(options):
    spellings = ['']
    for readings in options:
        # Pruned at each letter group, so a long word is still read to its end (code review 11/23 (8)).
        spellings = [prefix + reading for prefix in spellings for reading in dict.fromkeys(readings)][:MAX_CANDIDATES]
    return spellings


# «KU-3», «ku3», «tsi 4», «KU-2 iin»: the code of a class, and «H.Ganchimeg»: the first letter of a name.
_CODE = re.compile(r'(?<![A-Za-z])(ku|qu|mi|ci|tsi|bi|xi|hi)(?:-?|\s(?=\d\s+ang))([1-5])(?![0-9A-Za-z]*[0-9])(?=[A-Za-z]{0,4}(?![A-Za-z]))', re.I)
_CODES = {'ku': 'КУ', 'qu': 'КУ', 'mi': 'МИ', 'ci': 'ЦИ', 'tsi': 'ЦИ', 'bi': 'БИ', 'xi': 'ХИ', 'hi': 'ХИ'}
# «1r kursiin bi angi»: the class БИ-1, not «би» (I).
_YEAR_CODE = re.compile(r'(?<![0-9A-Za-z])([1-5])\s*-?\s*r?\s+kurs(?:iin)?\s+(ku|qu|mi|ci|tsi|bi|xi|hi)\s+(?=ang)', re.I)
_INITIAL = re.compile(r'(?<![A-Za-z.])(kh|ts|ch|sh|yu|ya|[a-z])\.\s?(?=[A-Za-z]{3})', re.I)
_FIRST = {'kh': 'Х', 'ts': 'Ц', 'ch': 'Ч', 'sh': 'Ш', 'yu': 'Ю', 'ya': 'Я', 'a': 'А', 'b': 'Б', 'c': 'Ц', 'd': 'Д', 'e': 'Э', 'f': 'Ф', 'g': 'Г', 'h': 'Х', 'i': 'И',
          'j': 'Ж', 'k': 'К', 'l': 'Л', 'm': 'М', 'n': 'Н', 'o': 'О', 'p': 'П', 'q': 'Ө', 'r': 'Р', 's': 'С', 't': 'Т', 'u': 'У', 'v': 'В', 'w': 'В', 'x': 'Х', 'y': 'Е', 'z': 'З'}


def codes_and_initials(text):
    """The class codes and the initials of a Latin message in Cyrillic: «KU-3 angiin» → «КУ-3 angiin»."""
    text = _YEAR_CODE.sub(lambda code: _CODES[code.group(2).casefold()] + '-' + code.group(1) + ' ', text)
    text = _CODE.sub(lambda code: _CODES[code.group(1).casefold()] + '-' + code.group(2) + ' ', text)
    return re.sub(r'\s{2,}', ' ', _INITIAL.sub(lambda name: _FIRST[name.group(1).casefold()] + '.', text)).strip()


def reads_as_mongolian(text, words, in_talk=False):
    """Whether a message in Latin letters is Mongolian though none of the usual shortenings stands in it («hicheel heded ehldeg»,
    «robot hiih ym uu ter»): most of its words are near a known one and few are English. In a talk one word is enough («sags»)."""
    typed = _LATIN_WORD.findall(codes_and_initials(text).casefold())
    if not typed or re.search(r'[А-Яа-яӨөҮүЁё]{3}', text):
        return False
    english = sum(word in ENGLISH and word not in SHORT for word in typed)
    if english * 2 >= len(typed) or all(word in KEEP for word in typed):
        return False
    near = [word in SHORT or word in ALONE or word in FOLLOW_WORDS or len(word) > 2 and (words.read(word) or ('', 9))[1] <= .12 * len(word) + .15 for word in typed]
    return sum(near) * 3 >= len(typed) * 2 and (len(typed) > 1 or in_talk or len(typed[0]) >= 6)


def latin_question(text):
    """True for a question written only in Latin letters (no Cyrillic), not an English one."""
    if not isinstance(text, str):
        return False
    words = _LATIN_WORD.findall(text.casefold())
    if re.search(r'[А-Яа-яӨөҮүЁё]', text):
        # 12/20: «Robocon клуб haana bdag ve» — Latin words among Cyrillic ones are read only when they are plainly
        # Mongolian chat: at least three, two or more of them shortenings, and four in five shortenings or names.
        known = sum(word in SHORT or word in KEEP for word in words)
        return (len(words) >= 3 and sum(word in SHORT for word in words) >= 2 and known * 5 >= len(words) * 4
                and sum(word in ENGLISH for word in words) * 2 < len(words))
    if words and any(word in ALONE for word in words) and all(word in ALONE or word in SHORT for word in words):
        return True
    if len(words) < 2 or len(''.join(words)) < 3:
        return False
    # A Mongolian sentence has its small words («haana», «ve», «yu», «bdag»); a name or an English question has none.
    english = sum(word in ENGLISH for word in words)
    return any(word in SHORT and (word not in WEAK or not english) for word in words) and english * 2 < len(words)


_WORDS = []         # [(the word counts, the Words made of them)]: the last two, for they take a moment to make


def words_of(counts):
    """The words a typed one may be: the everyday ones and those of ``counts`` (latin_words.py)."""
    for known, words in _WORDS:
        if known is counts:
            return words
    words = Words(counts)
    _WORDS[:] = [(counts, words), *_WORDS[:1]]
    return words


def to_cyrillic(text, vocabulary=None, in_talk=False):
    """The Cyrillic reading of a Latin-letter question, or None when it is not one (see latin_question)."""
    if isinstance(text, str) and not re.search(r'[А-Яа-яӨөҮүЁё]', text):
        # «ödör», «yaponruu», «bolhuu», «orhuu»: other marks, and small words written together with the one before (12/27).
        text = text.translate(str.maketrans('öüÖÜ', 'ouOU'))
        text = re.sub(r'(?<![A-Za-z])([a-z]{4,}?)((?:r|l)(?:uu|vv))(?![A-Za-z])', r'\1 \2', text, flags=re.I)
        text = re.sub(r'(?<![A-Za-z])(?!sanh)([a-z]{2,}h)(uu|vv)(?![A-Za-z])', r'\1 \2', text, flags=re.I)
    follow_up = FOLLOW_UP.fullmatch((text or '').strip()) is not None
    counts = vocabulary or Counter()
    if not isinstance(text, str) or not follow_up and not latin_question(text) and not (vocabulary and reads_as_mongolian(text, words_of(counts), in_talk)):
        return None
    text = codes_and_initials(text)

    def word(match):
        latin = match.group(0)
        lower = latin.casefold()
        if lower == 'email':
            return 'имэйл'      # 12/21 (board names-7, names-8): «anujin bagshiin email»
        if lower == 'n' and re.match(r'[1-5](?!\d)', match.string[match.end():]):
            return 'N'          # «n3 shaardah uu»: the level of Japanese
        if lower in FOLLOW_WORDS:
            return FOLLOW_WORDS[lower]
        if lower in KEEP:
            return latin
        if lower in SHORT:
            return SHORT[lower]
        if lower in ALONE:
            return ALONE[lower]
        if lower in PRIVATE_WORDS:
            return PRIVATE_WORDS[lower]
        options = _options(lower)
        if options is None:
            return latin
        meant = words_of(counts).read(lower) if len(lower) > 2 or lower in ('hd', 'nm', 'ym', 'tr', 'hn') else None
        if meant:
            return meant[0]
        spellings = _spellings(options)
        known = [spelling for spelling in spellings if counts.get(spelling)]
        if known:
            return max(known, key=lambda spelling: counts[spelling])
        return _stem_of(spellings, counts) or _nearest(spellings, counts) or spellings[0]
    return _plain_wording(re.sub(r'[A-Za-z]+', word, DOCTOR_ROOM.sub('emchiin', text)))


def _plain_wording(text):
    """The standard wording after the letters are read: «хэд цагт» → «хэдэн цагт», «хэд жил» → «хэдэн жил» (the
    desk answers the long form; 12/20 bank: 4 of 4 questions that differed improved), «QPay-аар» → «QPay-ээр»."""
    text = re.sub(r'(?<![\w-])(\d{1,2})\s?р(?= )', r'\1-р', text)                                          # «9 r angi», «2r kurs»
    text = re.sub(r'(?<=[А-ЯӨҮ]-[1-5])\s(?=(?:ийн|ын|д|т)(?!\w))', '-', text)                            # «KU-2 iin»
    text = re.sub(r'(?<=[а-яөүё]{3})\s(?=(?:ийн|ын|ийг|ыг)(?!\w))', '', text)                             # «komp iin angi»
    text = re.sub(r'(?<=[а-яөүё]{3})д д(?!\w)', 'дад', text)
    text = re.sub(r'(?<![\wА-Яа-яӨөҮүЁё])(хэд)(?= (?:цаг|жил|минут|оноо|кредит|хоног|төгрөг|хувь|сар|хүн|удаа|тэнхим|анги|иен|давхар|кр)\w*)', 'хэдэн', text)
    return re.sub(r'(?i)(qpay-)аар', lambda match: match.group(1) + 'ээр', text)


def _stem_of(spellings, counts, extra=3):
    """A reading of six letters or more that begins a school word with at most three more letters («хөнгөлөлт» of
    «хөнгөлөлттэй»): the most frequent such school word's stem, i.e. the reading itself. None when no reading is."""
    long = tuple(spelling for spelling in spellings if len(spelling) >= 6)
    if not counts or not long:
        return None
    best = None
    for known, count in counts.items():
        if known.startswith(long):
            for spelling in long:
                if known.startswith(spelling) and len(known) - len(spelling) <= extra:
                    if best is None or count > best[0]:
                        best = (count, spelling)
                    break
    return best[1] if best else None


def _distance(a, b, limit):
    """Edit distance of two words, or limit + 1 once it is clearly larger."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        if min(current) > limit:
            return limit + 1
        previous = current
    return previous[-1]


def _nearest(spellings, counts, limit=2):
    """A word of the school's own texts one or two letters from a reading («kompiuteriin» → «компьютерын»), the
    most frequent of the closest; None when no school word is that close or the word is short (a near short word is
    often another word)."""
    if not counts or len(spellings[0]) < 8:   # «дотуур» (dormitory, not in the texts) must not become «дотор»
        return None
    heads = {spelling[:2] for spelling in spellings}
    best = None
    for known, count in counts.items():
        if known[:2] not in heads or abs(len(known) - len(spellings[0])) > limit:
            continue
        distance = min(_distance(spelling, known, limit) for spelling in spellings[:64])
        if distance <= limit and (best is None or (distance, -count) < best[:2]):
            best = (distance, -count, known)
    return best[2] if best else None


def vocabulary_from(texts):
    """Word counts of the school's own texts (website chunks, FAQ answers, the reception tables)."""
    counts = Counter()
    for text in texts:
        counts.update(re.findall(r'[а-яөүё]+', str(text or '').casefold()))
    return counts
