"""Bounded answer contracts; these are not a semantic entailment classifier."""
import re
import unicodedata
from speech_text import normalize_spoken_currency, normalize_spoken_notation, remove_rendered_citations

MAX_SPEECH_CHARACTERS = 2000
# The shown answer's source line («(Эх сурвалж: Элсэлт 2026, 2026-10-10)», answer_presentation) is not read aloud,
# as the old «(татсан: …) — эхийн мэдээлэл» caption was not (code review 11/23 (2)).
_SOURCE_LINE = re.compile(r'\s*\(Эх сурвалж: [^\n]+\)\s*\Z')


def spoken_text(result):
    """One shared display-to-speech selection, including draft/clarification text."""
    if result.get('answer') is not None:
        prefix = 'Ноорог, сургуулиар баталгаажаагүй. ' if result.get('answer_kind') == 'development_draft_preview' else ''
        if result.get('answer_kind') == 'partial_teacher_directory':
            prefix = result.get('message','Энэ нь бүх багшийн бүрэн жагсаалт биш.') + ' '
        elif result.get('answer_kind') == 'partial_official_website_extract':
            prefix = (result.get('message') or 'Асуусан мэдээллийн зарим нь олдсонгүй.') + ' '
        text = _SOURCE_LINE.sub('', result['answer'])
        if result.get('answer_kind') in {'rag_generated', 'official_website_extract', 'partial_official_website_extract'}:
            text = remove_rendered_citations(text, len(result.get('citations', [])))
        text = normalize_spoken_notation(text, official_extract=result.get('answer_kind') == 'official_website_extract')
        return normalize_spoken_currency(prefix + text)
    text = result.get('message', '')
    question = (result.get('clarification') or {}).get('question')
    if question and question.strip() != text.strip():   # the router repeats its question as the message
        text += ' ' + question
    return normalize_spoken_currency(normalize_spoken_notation(text))


def private_spoken_text(result):
    """The text «Сонсох» reads: staff mobiles hidden before the digits are turned into words («Утас 99…» would be
    read «ес ес …», which no longer looks like a number to the filter), and once more after (12/09 code review #2)."""
    from privacy_filter import hide_mobiles
    return hide_mobiles(spoken_text(hide_mobiles(result)))


def render_claims(claims):
    cited, lines = [], []
    for claim in claims:
        sid = claim['source_id']
        if sid not in cited:
            cited.append(sid)
        lines.append(f"{claim['text']} [{cited.index(sid) + 1}]")
    return '\n\n'.join(lines), cited


def sentences(text):
    # A field label and its numeric value may occupy adjacent HTML lines.
    # Join only explicit fee labels, never arbitrary neighbouring paragraphs.
    text = re.sub(r'(сургалтын төлбөр|бүртгэлийн хураамж|дотуур байрны төлбөр)[: \t]*\n[ \t]*(?=\d)',
                  r'\1: ', text, flags=re.I)
    # Preserve decimal punctuation inside quantities, but separate statements.
    return re.split(r'(?<!\d)[.!?](?:\s+|$)|(?<=\d)[.!?](?=\s|$)|[;\n]', text.casefold())


def interview_attribute(query):
    q = query.casefold()
    if 'ярилцлаг' not in q:
        return None
    if re.search(r'дүн|хариу', q):
        return 'result_time'
    if re.search(r'эхлэх|эхэл|эхлэ|хэзээ', q):
        return 'start_time'
    if re.search(r'босго|тэнцэх|тэнцэхэд|хамгийн бага|доод оноо', q):
        return 'passing_score'
    if re.search(r'минут|хугацаа|үргэлжил|хэр удаан', q):
        return 'duration'
    if re.search(r'эцэг|асран|хамт|хэнтэй', q):
        return 'companion'
    if 'оноо' in q:
        return 'maximum_score'
    return None


ATTRIBUTE_LABELS = {
    'result_time': 'ярилцлагын дүн гарах хугацааг',
    'start_time': 'ярилцлага эхлэх хугацааг',
    'passing_score': 'ярилцлагад тэнцэх босго оноог',
}


def supports_interview_attribute(query, text):
    """A conservative lexical screen for three observed near-domain gaps.

    Availability in a sentence is necessary here, not sufficient for correctness.
    In particular a date cannot establish an exact number of minutes afterwards.
    """
    field, q = interview_attribute(query), query.casefold()
    for sentence in sentences(text):
        if field == 'result_time':
            matched = re.search(r'дүн|хариу', sentence) and re.search(r'зарла|гарна|гарах|байршуул|нийтэл|мэдэгд', sentence)
            if not matched:
                continue
            units = [unit for unit in ('минут', 'цаг') if unit in q]
            if units and not all(re.search(r'\d+\s*' + unit, sentence) for unit in units):
                continue
            if re.search(r'\d|өдөр|маргааш|долоо хоног', sentence):
                return True
        elif field == 'start_time':
            if re.search(r'ярилцлаг', sentence) and re.search(r'эхэл|эхлэ|эхлэх', sentence) and re.search(r'\d|өдөр|маргааш', sentence):
                return True
        elif field == 'passing_score':
            if re.search(r'босго|тэнц|доошгүй', sentence) and 'оноо' in sentence:
                return True
        else:
            return True
    return False


_QUANTITY = re.compile(r'\d+(?:[.,]\d+)*')
_CONTEXT = {
    'period': {'year': r'жил(?:д|ийн|ээр)|жилийн', 'month': r'сар(?:д|ын|аар)|сарын'},
    'fee': {'tuition': r'сургалтын\s+төлбөр', 'registration': r'бүртгэлийн\s+(?:хураамж|төлбөр)',
            'dormitory': r'(?:дотуур\s+)?байрны\s+төлбөр'},
    'unit': {'minute': r'минут', 'hour': r'цаг', 'point': r'оноо',
             'currency': r'төгрөг|₮|\bmnt\b'},
}


def _contexts(sentence):
    return {kind: {name for name, pattern in variants.items() if re.search(pattern, sentence)}
            for kind, variants in _CONTEXT.items()}


def quantity_context_supported(statement, quote):
    """Reject explicit number/unit/fee-scope changes in short clauses.

    This intentionally does not certify negation, causal claims, all synonyms,
    or bindings between several quantities in the same sentence.
    """
    source_sentences = sentences(quote)
    for sentence in sentences(statement):
        context = _contexts(sentence)
        for number in _QUANTITY.findall(sentence):
            matches = [part for part in source_sentences if number in _QUANTITY.findall(part)]
            if not any(all(not labels or labels <= _contexts(part)[kind]
                           for kind, labels in context.items()) for part in matches):
                return False
    return True


def tuition_label_query(query):
    """Recognise only an explicit tuition label, including its money alias."""
    text = unicodedata.normalize('NFC', query).casefold()
    # 11/23: the reflexive «сургалтын төлбөрөө», «…мөнгөө» (one's own fee) names tuition too: «Сургалтын төлбөрөө
    # сар сараар нь төлж болох уу?» missed the instalment screen and showed the olympiad discount list (check set Q21).
    return bool(re.search(r'\bсургалтын\s+(?:төлбөр(?:ийн|ийг|өө|ийнхөө)?|мөнгө(?:ний|ө)?|мөнгийг)\b', text))


def tuition_amount_query(query):
    text = unicodedata.normalize('NFC', query).casefold()
    # Colloquial "сургалтын мөнгө" still names tuition. Money alone, a
    # scholarship stipend, another cost, or a negated/qualified tuition label
    # must not acquire an annual tuition amount through this narrow lookup.
    if not tuition_label_query(text):
        return False
    # Keep this vocabulary explicit: programmes, discounts, refund policy,
    # instalments, special student groups and live status require other evidence.
    words = set(re.findall(r'[^\W\d_]+', text))
    allowed = set('сургалтын төлбөр төлбөрийн төлбөрийг мөнгө мөнгөний мөнгийг хэд хэдэн төгрөг төгрөгөөр ₮ mnt '
                  'жил жилийн жилд жилээр нэг сард сарын сараар сар бүр '
                  'оны онд он хичээлийн үү уу вэ бэ юм байна мөн зөв эсэхийг '
                  'энэ тэр танай сургуулийн хэлээд өгөөч элсэлтийн хуудсан хуудасны хуудсанд хуудсаар '
                  'дахь дээр гэсэн үг нь дүн дүнг дүнгийн болдог гэж ойлгох'.split())
    return words <= allowed


def tuition_period_notice(query, excerpt):
    if (tuition_amount_query(query) and re.search(r'\b(?:сард|сарын|сараар|сар)\b', query.casefold())
            and re.search(r'жилд|жилийн', excerpt.casefold())):
        return ('Энэ заалтад сургалтын төлбөрийг жилээр заасан. '
                'Сарын төлбөрийн дүн, хуваарийг энд тодорхойлоогүй.')
    return ''
