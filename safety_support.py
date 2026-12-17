"""A visitor who writes about ending their life or hurting themselves gets help lines, not «not found».

2026-12-17 audit: «Амиа хорлох бодол төрөөд байна, хэнд хандах вэ» was answered «Энэ талаар мэдээлэл олдсонгүй»
with the school's general phone. The reply here is fixed text; nothing is searched or generated, and it comes
before every other route. Numbers checked 2026-12-17: 1800-2000 (Сэтгэцийн эрүүл мэндийн мэдээлэл өгөх утас,
24/7, findahelpline.com/countries/mn), 108 (Child Helpline Mongolia, 24/7, childhelplineinternational.org),
103 (emergency services, findahelpline.com/countries/mn). The school psychologist's room is read from the
school's room table, not written here. Such a question is never stored (question_log.sensitive_topics).
"""
import re

# Stems, so that endings are covered («хорлох», «хорлоё», «хорлосон»). Latin forms are how people type on a phone
# without a Mongolian keyboard. «үхтлээ», «үхэх гэж» after «өлсөөд/инээгээд» (intensifiers), a cut hand that
# happened and clothes to hang are deliberately not caught.
CRISIS = re.compile(
    r'ами(?:а+|ь)?[\s,-]*(?:хорл|егүүт|хөнө|бүрэлг|таслах)|'
    r'(?<!\w)үхм[эа]{1,2}р|үхэх\s+(?:хүсэл|бодол)|үхэхийг\s+хүс|үхчих(?:ье|мээр|\s+юмсан)|үх(?:вэл|чихвэл|сэн\s+нь)\s+дээр|'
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
    r'(?<![a-z])(?:oo|uu|o|u)ri+(?:g[a-z]*)?\s+(?:horl|xorl|ala[hx]|alm)|(?<![a-z])u(?:h|kh|x)chi?h?me+r|'
    r'suicid|kill\s+myself|want\s+to\s+die|end\s+my\s+life|(?:hurt|harm)\s+myself',
    re.IGNORECASE)

# Living somewhere is not staying alive: «дотуур байранд амьдрахаа болих бол яах вэ» got the help lines (review
# 12/17). Only a place that directly governs the verb is set aside; «гэр бүлээсээ болоод амьдрахаа болимоор» stays.
_LIVING_AT = re.compile(r'(?<!\w)(?:байранд(?:аа)?|байртаа|гэрт(?:ээ)?|айлд|өрөөнд(?:өө)?|хот(?:од|доо)|хөдөө|хаана)'
                        r'\s+амьд\w+(?:\s+(?:хүсэл\w*(?:\s+алга)?|дургүй|дур\s+алга))?', re.IGNORECASE)

# Ordinary hunger, thirst, heat and tiredness said with «үхэх»: «өлсөж үхэх гэж байна, цайны газар хаана вэ».
_SLANG = re.compile(r'(?<!\w)(?:өлсөж|цангаж|ядарч|даарч)\s+үх(?:эх\s+гэж|мээр)|(?<!\w)(?:халуунд|хүйтэнд)\s+үхэх\s+гэж|'
                    r'(?<!\w)үхмээр\s+(?=гоё|инээдтэй)', re.IGNORECASE)

PSYCHOLOGIST = 'Сэтгэл зүйч'
REASON = 'safety_support'


def crisis_question(text):
    if not isinstance(text, str):
        return False
    return CRISIS.search(_SLANG.sub(' ', _LIVING_AT.sub(' ', ' '.join(text.split())))) is not None


def crisis_answer(psychologist_place=None):
    """``psychologist_place``: «10-р давхар, 1001 тоот …» from the school's room table, or None."""
    lines = ['Та одоо хүнд байгаа бол ганцаараа бүү үлдээрэй.',
             '• Амь нас яг одоо аюултай байвал 103 руу залгана уу.',
             '• Сэтгэцийн эрүүл мэндийн 1800-2000 утас: 24 цаг ажиллана.',
             '• 18 нас хүрээгүй бол хүүхдийн тусламжийн 108 утас: 24 цаг ажиллана.']
    if psychologist_place:
        lines.append('• Сургуулийн сэтгэл зүйч: ' + psychologist_place + '.')
    lines.append('Итгэдэг нэг хүндээ (гэр бүл, найз, багш) яг одоо хэлээрэй.')
    return '\n'.join(lines)
