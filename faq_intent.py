"""Map a visitor's own wording to one stored FAQ (2026-11-23).

The FAQ router (question_router.py) answers only a stored question or alias word for word. People ask the
same thing their own way («Манай хүү энэ жил 9-р анги төгсөнө, танай сургуульд орж болох уу?» for the stored
«…1-р курст ямар анги төгссөн сурагч бүртгүүлэх вэ?»), and such questions fell through to the website
search, which refused most of them (the user, 11/23: the answers are too short and useless; 2 of 20 school
questions of the check set were answered). This layer maps a question to ONE stored FAQ; the router then
answers that FAQ's own question, so every FAQ guard (acceptance, validity, year) still decides.

A match needs all of:
  1. the intent's concept words (config/faq-intents.json): each `require` group has a word in the question
     (a word beginning with the stem, or the phrase), and no `exclude` stem or phrase is in it;
  2. the question's years and other numbers in the FAQ's own text (or the intent's `allow_numbers`), so
     «2027 оны төлбөр» is never mapped to the 2026 fee;
  3. with the encoder, a close meaning: the multilingual E5 cosine of the question and the FAQ's question,
     aliases or examples is at least `threshold`. Without the encoder only a single gated intent maps.
Nothing is generated: the visitor sees the stored answer, and the stored question it answers stays with the
result (`understood_as`, `faq_intent`) for the audit. The page shows that question above the answer («Таны асуултыг «…»
гэж ойлгож хариуллаа.», kept by answer_presentation.present since the 12/09 code review #11), so a wrong reading is
seen at once.
"""
import json
import re
import threading
from pathlib import Path

import numpy as np

from answer_types import value_supported

CONFIG_PATH = 'config/faq-intents.json'
_YEAR = re.compile(r'(?<!\d)(?:19|20)\d{2}(?!\d)')
_NUMBER = re.compile(r'(?<!\d)\d+(?!\d)')
_SCHOOL_YEAR = re.compile(r'(?<!\d)((?:19|20)\d{2})\s*[-–—/]\s*((?:19|20)\d{2})(?!\d)')
# The year a stored question is about, as its own name says: «…annual_tuition.2026» and «….2026_2027» begin in 2026.
_OWN_YEAR = re.compile(r'\.((?:19|20)\d{2})(?:_(?:19|20)\d{2})?$')
_WORD = re.compile(r'[^\W_]+')


def _flat(text):
    return ' '.join(re.sub(r'[^\w\s%-]', ' ', str(text or '').casefold()).split())


def _has(term, words, flat):
    """A stem begins a word («төгс» -> «төгсөнө»); a term with a space is a phrase of whole-word starts."""
    term = term.casefold()
    if ' ' in term:
        return re.search(r'(?<!\w)' + r'\s+'.join(map(re.escape, term.split())), flat) is not None
    return any(word.startswith(term) for word in words)


# Question words, particles, pronouns and words every school question shares («газар», «сургууль»): no topic of
# their own (nearest stored questions, 11/26: «бие засах газар» was offered «хоолны газар»).
_FORM_WORDS = frozenset(('вэ бэ уу юу үү юм хаана хаанаас хэзээ хэн хэнд хэнээс хэд хэдэн хэддүгээр ямар яаж яах '
                         'юуг юунд байна байдаг байгаа бий болох болно гэж гэсэн гэдэг энэ тэр эдгээр танай танайх манай '
                         'миний би та чинь нь бол ч л хэлнэ хэлж өгөөч өгнө газар хүн хүмүүс зүйл талаар тухай '
                         'мэдээлэл асуулт сургууль сургуулийн сургуульд коллеж коллежийн шмтк '
                         # where and how one goes (code review 11/26: «байрладаг» shared «байр» with the dormitory)
                         'байрладаг байрлах байрлалтай байрлаж суудаг сууж ажилладаг ажиллаж очих ирэх явах '
                         'багш багшийн багшаас өрөө өрөөнд өрөөний энд тэнд '
                         # 12/15, the user's seminar chat: «оюутныг хэрхэн үнэлдэг вэ» was offered «Hub Center гэж юу вэ?»
                         # and «Оюутны зөвлөл гэж юу вэ?» — «how» and «student» name no topic in a school.
                         'хэрхэн оюутан оюутны оюутныг оюутанд оюутнууд оюутнуудыг').split())

# What a question asks ABOUT a thing, which a stored answer about the same thing may not hold (12/15, the user's
# seminar chat: «компьютерийн ухааны мэргэжлийн тэнхмийн зорилго юу вэ» got the program's «what you study» answer).
# When the question names one of these, the stored question or answer must name it too.
# Each pair: what the question names -> what the stored question or answer must name. 12/17 audit: «дадлага үнэгүй
# юу», «цалинтай дадлага байдаг уу», «дадлага заавал уу» got the internship answer, which says none of these.
_ASKED_ASPECTS = ((('зорил',), ('зорил',)), (('алсын хараа',), ('алсын хараа',)), (('үнэт зүйл',), ('үнэт зүйл',)),
                  (('зарчим',), ('зарчим',)), (('үнэгүй', 'төлбөргүй'), ('үнэгүй', 'төлбөр')),
                  (('цалин',), ('цалин',)), (('заавал',), ('заавал',)),
                  # 12/25: «Компьютерийн ангийн төлбөр бусдаасаа үнэтэй юу?» got what the programme teaches.
                  (('төлбөр', 'үнэтэй', 'төгрөг'), ('төлбөр', 'үнэтэй', 'үнэгүй', 'төгрөг', 'хураамж', 'санхүүж', '₮', 'иен')),
                  # 12/21 (wrong-value plan R8): the fee answer for «Ах дүү хоёр хамт сурвал … хэдэн хувь хөнгөлөх вэ?»,
                  # «Хоёр дахь хүүхэдд …», «… урьдчилгаа хэд хувь вэ?»; the programme's credit total for «Нэг хичээл
                  # хэдэн кредиттэй вэ?»; the graduates' answer for «Японы эзэн хааны төрсөн өдөр …?».
                  # Not a bare «дүү» (it begins «дүүрэг», «дүүргэх») nor «хүүхэд» («Миний хүүхэд …» asks about admission).
                  (('ах дүү', 'эгч дүү', 'дүүгээ', 'дүүтэй', 'хоёр дахь хүүх', '2 дахь хүүх'),
                   ('ах дүү', 'эгч дүү', 'дүүгээ', 'дүүтэй', 'хоёр дахь хүүх', '2 дахь хүүх')),
                  (('урьдчилгаа', 'урьдчил'), ('урьдчилгаа', 'урьдчил')),
                  (('нэг хичээл', 'хичээл бүр'), ('нэг хичээл', 'хичээл бүр')),
                  (('эзэн хаан', 'төрсөн өдөр'), ('эзэн хаан', 'төрсөн өдөр')))
# «нэгдүгээр курс» is a number too (the number check read digits only and said yes to first-year students).
_ORDINALS = (('нэгдүгээр', '1'), ('хоёрдугаар', '2'), ('гуравдугаар', '3'), ('дөрөвдүгээр', '4'), ('тавдугаар', '5'))


def _topic_stems(text):
    """The first four letters of each topic word: «Төлбөрөө хуваан төлж болох уу?» -> {«төлб», «хува», «төлж»}."""
    return {word[:4] for word in _WORD.findall(_flat(text)) if len(word) >= 3 and word.isalpha() and word not in _FORM_WORDS}


class FaqIntents:
    def __init__(self, intents=(), *, threshold=0.84, enabled=True, encoder=None, lock=None):
        self.intents = [dict(intent) for intent in intents]
        self.threshold = float(threshold)
        self.enabled = bool(enabled) and bool(self.intents)
        self.encoder = encoder
        self._vectors = {}
        self._ready = {}          # a stored wording -> its vector, made before anybody asked (prepare())
        self._stems = {}          # a stored question's wordings -> their topic stems (nearest())
        # The retriever's own lock when the encoder is the retriever's: one tokenizer must not run in two threads.
        self._lock = lock or threading.Lock()

    @classmethod
    def from_config(cls, root, encoder=None, lock=None):
        try:
            data = json.loads((Path(root) / CONFIG_PATH).read_text(encoding='utf-8'))
            intents = data['intents']
            if not isinstance(intents, list) or any(not isinstance(item.get('faq_id'), str)
                                                     or not item.get('require') for item in intents):
                raise ValueError('invalid intents')
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return cls(enabled=False)
        return cls(intents, threshold=data.get('threshold', 0.84), enabled=data.get('enabled', False) is True,
                   encoder=encoder, lock=lock)

    def gated(self, query):
        """Intents whose concept words the question holds, with the words that matched."""
        flat = _flat(query)
        words = _WORD.findall(flat)
        found = []
        for intent in self.intents:
            if any(_has(term, words, flat) for term in intent.get('exclude', ())):
                continue
            if intent.get('whole') and flat not in intent['whole']:
                continue            # the bare wording only: «Хураамж хэд вэ?», not «Дипломын хураамж хэд вэ?» (12/25)
            hits = []
            for group in intent['require']:
                hit = next((term for term in group if _has(term, words, flat)), None)
                if hit is None:
                    break
                hits.append(hit)
            else:
                found.append((intent, hits))
        return found

    @staticmethod
    def _numbers_fit(query, faq_text, allowed=(), faq_id=''):
        # 12/25: «2025-2026 оны хичээлийн жилийн төлбөр хэд байсан бэ?» got the fee of 2026–2027, whose text also names
        # 2025–2026 (an olympiad): a school year is one value, and it must be the stored question's own.
        own = _OWN_YEAR.search(faq_id)
        asked = {first for first, second in _SCHOOL_YEAR.findall(query) if int(second) == int(first) + 1}
        if own and asked and asked != {own.group(1)}:
            return False
        for word, digit in _ORDINALS:
            query = re.sub(word, digit, query, flags=re.I)
            faq_text = re.sub(word, digit, faq_text, flags=re.I)
        years = set(_YEAR.findall(query))
        if years - set(_YEAR.findall(faq_text)):
            return False
        numbers = set(_NUMBER.findall(_YEAR.sub(' ', query)))
        return numbers <= set(_NUMBER.findall(faq_text)) | set(map(str, allowed))

    def _closest_wording(self, query_vector, faq):
        """The stored question or alias closest to the question, shown as «Таны асуултыг «…» гэж ойлгож хариуллаа.»
        (12/15, the user's seminar chat: «… дэд баклавр авахад хэдэн кредит …» was shown as «Сургалтын онцлог нь юу
        вэ?» while the same stored answer also holds «Нийт хэдэн кредит судалдаг вэ?»)."""
        variants = tuple(text for text in [faq.get('question', '')] + list(faq.get('question_aliases') or []) if text)
        if len(variants) < 2:
            return faq.get('question')
        try:
            if variants not in self._vectors:
                self._vectors[variants] = self._embed(variants)
            scores = self._vectors[variants] @ query_vector
        except Exception:
            return faq.get('question')
        return variants[int(scores.argmax())]

    @staticmethod
    def _aspects_fit(query, faq_text):
        """Every aspect the question asks about (a goal, a vision …) is named in the stored question or answer."""
        asked_flat, stored_flat = _flat(query), _flat(faq_text)
        asked_words, stored_words = _WORD.findall(asked_flat), _WORD.findall(stored_flat)
        return all(not any(_has(term, asked_words, asked_flat) for term in asked)
                   or any(_has(term, stored_words, stored_flat) for term in named)
                   for asked, named in _ASKED_ASPECTS)

    def _embed(self, texts):
        texts = list(texts)
        missing = [text for text in texts if text not in self._ready]
        if len(missing) == len(texts):
            with self._lock:
                return self.encoder.encode(texts, 'query: ')
        made = iter(())
        if missing:
            with self._lock:
                made = iter(self.encoder.encode(missing, 'query: '))
        return np.stack([self._ready[text] if text in self._ready else next(made) for text in texts])

    def prepare(self, texts, *, batch=16):
        """Reads the stored wordings into the search before a visitor needs them; how many were new. A few at a time, those of one
        length together, so a question asked meanwhile waits for one small group and not for all of them (12/30)."""
        if self.encoder is None:
            return 0
        new = sorted((text for text in dict.fromkeys(texts) if text and text not in self._ready), key=len)
        for start in range(0, len(new), batch):
            some = new[start:start + batch]
            with self._lock:
                made = self.encoder.encode(some, 'query: ')
            self._ready.update(zip(some, made))
        return len(new)

    def _similarity(self, query_vector, intent, faq):
        variants = [faq.get('question', '')] + list(faq.get('question_aliases') or []) + list(intent.get('examples', ()))
        key = tuple(text for text in variants if text)   # a changed stored question is encoded again
        if key not in self._vectors:
            self._vectors[key] = self._embed(key)
        return float((self._vectors[key] @ query_vector).max())

    def nearest(self, query, faqs, *, floor=0.83, limit=3):
        """The stored questions closest in meaning to a question nothing answered (2026-11-26): for each FAQ its
        shortest wording (the question or an alias) with the E5 cosine of the closest wording, best first, at least
        ``floor``, at most ``limit``; [] without the encoder. Offered to choose from, never answered by itself.
        E5-small scores short Mongolian questions of the same form close together (0.88–0.93 for «дүрэмт
        хувцастай юу» and «Тэтгэлэг байдаг уу?», measured 11/26), so a stored question must also share a topic
        word with the question (its first four letters); the closeness only orders them."""
        if self.encoder is None or not isinstance(query, str) or not query.strip():
            return []
        asked = _topic_stems(query)
        if not asked:
            return []
        candidates = []
        for faq in faqs.values():
            variants = tuple(text for text in [faq.get('question', '')] + list(faq.get('question_aliases') or []) if text)
            if variants and variants not in self._stems:
                self._stems[variants] = set().union(*map(_topic_stems, variants))
            if variants and asked & self._stems[variants]:
                candidates.append(variants)
        if not candidates:
            return []
        # The question and every wording not encoded yet in one call (code review 11/26: one call per stored
        # question held the retriever's lock for each on a cold start).
        missing = [variants for variants in dict.fromkeys(candidates) if variants not in self._vectors]
        vectors = self._embed([query] + [text for variants in missing for text in variants])
        query_vector, start = vectors[0], 1
        for variants in missing:
            self._vectors[variants] = vectors[start:start + len(variants)]
            start += len(variants)
        scored = []
        for variants in candidates:
            similarity = float((self._vectors[variants] @ query_vector).max())
            if similarity >= floor:
                # The shortest wording: 34 of the 36 shortest aliases reach their own stored answer, the other two a
                # correct one by another way (measured 11/26).
                scored.append((similarity, min(variants, key=len)))
        shown, result = {query.strip().casefold()}, []
        for similarity, text in sorted(scored, key=lambda row: -row[0]):
            if text.strip().casefold() not in shown:
                shown.add(text.strip().casefold())
                result.append((text, round(similarity, 4)))
            if len(result) == limit:
                break
        return result

    def closest(self, query, faqs, *, floor=0.8, limit=12):
        """[(faq_id, similarity)] of the stored answers nearest to a question, the nearest first, among those that share a topic
        word with it. For near_answer.best, which asks for evidence in words before one of them is shown (12/26)."""
        asked = _topic_stems(query) if self.encoder is not None and isinstance(query, str) else set()
        variants = {}
        for faq_id, faq in faqs.items() if asked else ():
            wordings = tuple(text for text in [faq.get('question', '')] + list(faq.get('question_aliases') or []) if text)
            if wordings and wordings not in self._stems:
                self._stems[wordings] = set().union(*map(_topic_stems, wordings))
            if wordings and asked & (self._stems[wordings] | _topic_stems(faq.get('answer', ''))):
                variants[faq_id] = wordings
        if not variants:
            return []
        missing = [one for one in dict.fromkeys(variants.values()) if one not in self._vectors]
        vectors = self._embed([query] + [text for one in missing for text in one])
        start = 1
        for one in missing:
            self._vectors[one] = vectors[start:start + len(one)]
            start += len(one)
        scored = [(faq_id, float((self._vectors[one] @ vectors[0]).max())) for faq_id, one in variants.items()]
        return sorted((row for row in scored if row[1] >= floor), key=lambda row: -row[1])[:limit]

    def written(self, query, faqs):
        """Whether the question is word for word one of a stored answer's own wordings."""
        flat = _flat(query)
        return self.enabled and bool(flat) and any(
            intent['faq_id'] in faqs and any(_flat(example) == flat for example in intent.get('examples', ())) for intent in self.intents)

    def match(self, query, faqs):
        """The FAQ a question maps to, or None. ``faqs``: faq_id -> stored record (question, aliases, answer)."""
        if not self.enabled or not isinstance(query, str) or not query.strip():
            return None
        candidates = []
        for intent, hits in self.gated(query):
            faq = faqs.get(intent['faq_id'])
            if not faq:
                continue
            text = ' '.join([faq.get('question', ''), *faq.get('question_aliases', []), faq.get('answer', '')])
            # A stated grade or course («Голч 2.5 бол …») gets the stored requirement itself, which the visitor compares.
            if not intent.get('any_number') and not self._numbers_fit(query, text, intent.get('allow_numbers', ()), intent['faq_id']):
                continue
            # A value the question asks for (a count, a date, a time …) must be in the stored answer: «Номын сан Koha-г
            # хэдэн оноос ашиглаж байна вэ?» is not answered by the campus FAQ, which has no year (answer_types.py).
            if not value_supported(query, faq.get('answer', '')):
                continue
            if not intent.get('any_aspect') and not self._aspects_fit(query, text):
                continue
            candidates.append((intent, hits, faq))
        if not candidates:
            return None
        scored = []
        if self.encoder is not None:
            try:
                query_vector = self._embed([query])[0]
                scored = sorted(((self._similarity(query_vector, intent, faq), intent, hits, faq)
                                 for intent, hits, faq in candidates), key=lambda row: -row[0])
            except Exception:       # no encoder at run time: only a single gated intent maps
                scored = []
        if scored:
            best, intent, hits, faq = scored[0]
            if best < self.threshold:
                return None
            return dict(faq_id=intent['faq_id'], question=faq['question'], similarity=round(best, 4),
                        shown_as=self._closest_wording(query_vector, faq),
                        concept_words=hits, method='concept_words+e5',
                        others=[dict(faq_id=row[1]['faq_id'], similarity=round(row[0], 4)) for row in scored[1:4]])
        if len(candidates) != 1:
            return None
        intent, hits, faq = candidates[0]
        return dict(faq_id=intent['faq_id'], question=faq['question'], similarity=None, concept_words=hits,
                    method='concept_words_only', others=[])
