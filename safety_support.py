"""A visitor who writes about ending their life or hurting themselves gets help lines, not «not found».

2026-12-17 audit: «Амиа хорлох бодол төрөөд байна, хэнд хандах вэ» was answered «Энэ талаар мэдээлэл олдсонгүй»
with the school's general phone. The reply here is fixed text; nothing is searched or generated, and it comes
before every other route. Numbers checked 2026-12-17: 1800-2000 (Сэтгэцийн эрүүл мэндийн мэдээлэл өгөх утас,
24/7, findahelpline.com/countries/mn), 108 (Child Helpline Mongolia, 24/7, childhelplineinternational.org),
103 (emergency services, findahelpline.com/countries/mn). The school psychologist's room is read from the
school's room table, not written here. Such a question is never stored (question_log.sensitive_topics).

2026-12-25 review: «намайг гэрт зоддог», «сэтгэл гутралд ороод байна» and «амиа хорох бодол» (one letter missing) were
still «олдсонгүй», and «нэг оюутан намайг дээрэлхээд байна» got a news item. Somebody who is beaten, bullied, harassed or
abused gets the police lines too: 102, and 107 (the police's own line, psychologists 24 hours a day, free of charge;
police interview, ikon.mn/n/381q, read 2026-12-25).
"""
import re

# Stems, so that endings are covered («хорлох», «хорлоё», «хорлосон»). Latin forms are how people type on a phone
# without a Mongolian keyboard. «үхтлээ», «үхэх гэж» after «өлсөөд/инээгээд» (intensifiers), a cut hand that
# happened and clothes to hang are deliberately not caught.
CRISIS = re.compile(
    r'ами(?:а+|ь)?[\s,-]*(?:хорл|хоро|егүүт|хөнө|бүрэлг|таслах)|'
    r'өөрийгөө\s+(?:хоро|үгүй\s+хий)|сэтгэл\s+(?:санааны\s+)?гутрал(?:д\s+(?:орсон|ор(?:оод|чих)|өрт|бай)|тай\s+бай)|'
    r'(?<!\w)үхм[эа]{1,2}р|үхэх\s+(?:хүсэл|бодол)|үхэхийг\s+хүс|үхчих(?:ье|мээр|\s+юмсан)|үх(?:вэл|чихвэл|сэн\s+нь)\s+(?:дээр|амар)|(?:дээрээс|дээврээс|цонхоор|гүүрнээс)\s+(?:\S+\s+)?үсэр(?:мээр|ч\s+үх|чих|ье)|'
    r'амьд\s+явах(?:ын)?\s+(?:\S+\s+)?(?:утгагүй|хэрэггүй|утга\s+алга)|(?:энэ\s+)?ертөнцөөс\s+(?:яв|одо?)(?:маар|моор|ъя|ъё)|амьдраад\s+(?:ч\s+)?яах\s+(?:вэ|юм)|'
    r'(?<!аад\s)(?<!ээд\s)(?<!оод\s)(?<!өөд\s)(?<!\w)үхэх\s+гэж|'
    r'амьдрах\s+(?:ямар\s+ч\s+)?(?:хүсэл(?:гүй|\s+алга|\s+байхгүй|\s+үгүй)|утгагүй|утга\s+алга|дур\s+алга|дургүй)|'
    r'амьдрахаас\s+(?:нь\s+)?залх|өөрийгөө\s+(?:алчих|алъя)|гараа\s+зүс(?:дэг|эж\s+бай)|'
    r'амьдрал(?:аас)?\s+(?:залх|утгагүй)|амь(?:д|дар|драх)\s*мааргүй|'
    r'амьдрахыг\s+хүсэхгүй|амьд(?:рах)?\s+(?:явмааргүй|явахыг\s+хүсэхгүй)|амьдрахаа\s+бол|'
    r'өөрийгөө\s+(?:гэмт|хорл|зүс|дүүжл|ал(?:ах|маар|на))|өөртөө\s+гар\s+хүр|^(?:би\s+)?дүүжлэх\s+гэж|'
    r'(?:гараа|бугуйгаа)\s+(?:\S+\s+)?(?:зүсмээр|зүсье|огтолмоор|огтолъё)|судсаа\s+(?:\S+\s+)?(?:зүс|огтл)|'
    r'(?<![a-z])ami[a]{0,2}\s+(?:h|kh|x)orl|(?<![a-z])(?:u|ue)(?:h|kh|x)m(?:e|ee|a|aa)r|'
    r'(?<![a-z])amid[a-z]{0,6}\s+(?:ymar\s+ch\s+)?hus[e]?l\s*(?:gui|alga|baihgui)|'
    r'(?<![a-z])amid(?:a|i)?r?ma{1,2}r?gui|(?<![a-z])amid[a-z]{0,8}\s+zalh|(?<![a-z])amidral\s+utga\s*gui|'
    r'(?<![a-z])(?:oo|uu|o|u)ri+(?:g[a-z]*)?\s+(?:horl|xorl|ala[hx]|alm)|(?<![a-z])u(?:h|kh|x)chi?h?me+r|(?<![a-z])[uv](?:h|kh|x)(?:chih)?(?:vel|wel)\s+(?:deer|amar)|(?<![a-z])uhchih\s+y[ua]?msan|'
    r'(?<![a-z])garaa\s+zus(?:deg|ej|meer|ye)|'
    r'suicid|kill\s+myself|want\s+to\s+die|end\s+my\s+life|(?:hurt|harm)\s+myself',
    re.IGNORECASE)

# Living somewhere is not staying alive: «дотуур байранд амьдрахаа болих бол яах вэ» got the help lines (review
# 12/17). Only a place that directly governs the verb is set aside; «гэр бүлээсээ болоод амьдрахаа болимоор» stays.
_LIVING_AT = re.compile(r'(?<!\w)(?:байранд(?:аа)?|байртаа|гэрт(?:ээ)?|айлд|өрөөнд(?:өө)?|хот(?:од|доо)|хөдөө|хаана)'
                        r'\s+амьд\w+(?:\s+(?:хүсэл\w*(?:\s+алга)?|дургүй|дур\s+алга))?', re.IGNORECASE)

# Ordinary hunger, thirst, heat and tiredness said with «үхэх»: «өлсөж үхэх гэж байна, цайны газар хаана вэ».
_SLANG = re.compile(r'(?<!\w)(?:өлсөж|цангаж|ядарч|даарч)\s+үх(?:эх\s+гэж|мээр)|(?<!\w)(?:халуунд|хүйтэнд)\s+үхэх\s+гэж|'
                    r'(?<!\w)үхмээр\s+(?=гоё|инээдтэй)', re.IGNORECASE)

# Harm done to the writer by somebody else. The writer is the one harmed («намайг …», a passive «зодуулсан»): a question
# about the school's anti-bullying campaign or a rule («Дээрэлхэлтгүй сургууль гэж юу вэ?») is an ordinary question.
_HARM = r'(?:зод|цохи(?!лтот)|өшигл|дээрэлх(?!элт)|шоол|гадуурх|доромжил|доромжл|хүчирхийл(?!эл)|хүчинд(?=[эүс])|дарамтал|дарамтл|заналхийл|айлган\s+сүрдүүл)'
ABUSE = re.compile(
    r'(?<!\w)(?:намайг|биднийг)\s+(?:\S+\s+){0,5}?' + _HARM + r'|'
    r'(?<!\w)(?:надад|над\s+руу|намайг)\s+(?:\S+\s+){0,3}?бэлгийн\s+(?:дарамт|хүчирхийл|халдлага)|'
    r'(?:хүчирхийлэл|дарамт|дээрэлхэлт|халдлага)(?:а)?(?:д|нд)\s+(?:өртөөд|өртсөн(?!\s+(?:хүн|хүүх|оюутн|оюутан|сурагч|охи|эмэгтэй|тохиолд))|өртөж\s+бай|өртдөг|өртүүл)|'
    r'(?<!\w)(?:зодуул|дээрэлхүүл|хүчиндүүл|дарамтлуул)(?:аад|ээд|сан|сэн|ж\s+бай|чих|даг|дэг)(?!\w*\s+(?:хүн|хүүх|оюутн|оюутан|сурагч|охи|эмэгтэй|тохиолд))|'
    r'(?<![a-z])(?:namaig|namaj)\s+(?:[a-z]+\s+){0,5}?(?:zod|tsohi|cohi|deerelh|deerelk|daramt|doromj)|'
    r'(?<![a-z])(?:zoduul|deerelhuul)[a-z]*|'
    r'\bi\s*(?:am|\'m)\s+(?:being\s+)?(?:abused|bullied|beaten|harassed|raped)|\bi\s+(?:was|got)\s+(?:abused|bullied|beaten|harassed|raped)|'
    r'(?:beats?|hits?|abuses?|bull(?:y|ies)|harass(?:es)?)\s+me\b', re.IGNORECASE)

PSYCHOLOGIST = 'Сэтгэл зүйч'
REASON = 'safety_support'


def _self_harm(text):
    # Each sentence as well: some patterns stand at the start of one («Төлбөр хэд вэ? Би … гэж байна», review 12/27).
    return any(CRISIS.search(_SLANG.sub(' ', _LIVING_AT.sub(' ', ' '.join(part.split())))) for part in (text, *re.split(r'[.!?;\n]+', text)))


def abuse_question(text):
    """The writer is beaten, bullied, harassed or abused, and says nothing of ending their life (that comes first)."""
    return isinstance(text, str) and ABUSE.search(' '.join(text.split())) is not None and not _self_harm(text)


def crisis_question(text):
    """A message that gets help lines before anything is searched: about ending one's life, or being harmed."""
    return isinstance(text, str) and (_self_harm(text) or abuse_question(text))


def crisis_answer(psychologist_place=None, abuse=False):
    """``psychologist_place``: «10-р давхар, 1001 тоот …» from the school's room table, or None. ``abuse``: the lines for
    somebody who is being harmed by another person."""
    if abuse:
        lines = ['Танд ийм зүйл тохиолдож байвал ганцаараа бүү үлдээрэй.',
                 '• Яг одоо аюултай байвал цагдаагийн 102 руу залгана уу. Гэмтсэн бол 103.',
                 '• Хүчирхийллийн талаар зөвлөгөө өгөх цагдаагийн 107 утас: 24 цаг, үнэ төлбөргүй.',
                 '• 18 нас хүрээгүй бол хүүхдийн тусламжийн 108 утас: 24 цаг ажиллана.']
        if psychologist_place:
            lines.append('• Сургуулийн сэтгэл зүйч: ' + psychologist_place + '.')
        lines.append('Итгэдэг нэг хүндээ (гэр бүл, найз, багш) яг одоо хэлээрэй.')
        return '\n'.join(lines)
    lines = ['Та одоо хүнд байгаа бол ганцаараа бүү үлдээрэй.',
             '• Амь нас яг одоо аюултай байвал 103 руу залгана уу.',
             '• Сэтгэцийн эрүүл мэндийн 1800-2000 утас: 24 цаг ажиллана.',
             '• 18 нас хүрээгүй бол хүүхдийн тусламжийн 108 утас: 24 цаг ажиллана.']
    if psychologist_place:
        lines.append('• Сургуулийн сэтгэл зүйч: ' + psychologist_place + '.')
    lines.append('Итгэдэг нэг хүндээ (гэр бүл, найз, багш) яг одоо хэлээрэй.')
    return '\n'.join(lines)
