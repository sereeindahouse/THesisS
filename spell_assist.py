"""Spelling help for a question that found nothing (12/18).

A visitor's typing slip («хэзэ», «тулбур», «лабтор») leaves the search without a word it knows. Before
the answer «олдсонгүй» is shown, the question is read once more with the slipped words replaced by the
nearest words of the school's own texts. No model is used: the word list comes from the stored website
sections and the stored question wordings, a replacement is one or two letters away, and the result is kept
only when a stored, reviewed answer or a school table answers it (chat_server decides that), then shown as
«Ингэж ойлголоо: …» so the visitor sees what was read.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re

_WORD = re.compile(r'[а-яёөү]+', re.IGNORECASE)
_SOURCES = ('runtime/website-sections.json', 'config/faq-intents.json', 'config/knowledge-topics.json')
MIN_LENGTH = 4
# 12/24: «түүнтэй уулзаж болох уу» was read as «түүхтэй …» and showed the history teacher. A pointing word is never a slip.
_POINTING = re.compile(r'(?:түүн|тэрн|тэдн|тэдгээр|үүн|эдн|энэ|тэнд|энд|манай|танай|дашрамд)\w*')


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


def _distance(a, b, limit):
    """Edit distance with swapped neighbours counted once; stops above ``limit``."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous, before = list(range(len(b) + 1)), None
    for i, ca in enumerate(a, 1):
        row = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            row[j] = min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (ca != cb))
            if before is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                row[j] = min(row[j], before[j - 2] + 1)
        if min(row) > limit:
            return limit + 1
        before, previous = previous, row
    return previous[-1]


class SpellAssist:
    def __init__(self, words):
        self.words = Counter({word: count for word, count in words.items() if len(word) >= MIN_LENGTH})
        self.by_first = {}
        for word in self.words:
            self.by_first.setdefault(word[0], []).append(word)

    @classmethod
    def from_root(cls, root):
        words = Counter()
        for name in _SOURCES:
            path = Path(root) / name
            if not path.is_file():
                continue
            try:
                data = json.loads(path.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError):
                continue
            for text in _texts(data):
                words.update(word.casefold() for word in _WORD.findall(text))
        return cls(words)

    def _known(self, token):
        """A word of the texts, or one of their inflections («байдаг» → «байдгийн»)."""
        if token in self.words:
            return True
        return any(token.startswith(stem) and len(token) - len(stem) <= 6
                   for stem in self.words if len(stem) >= MIN_LENGTH and stem[0] == token[0])

    def nearest(self, token):
        limit = 1 if len(token) < 6 else 2
        found = []
        # «Оргоо», «улирал»: о for ө and у for ү are the commonest slips, at the first letter too (12/25 review).
        twin = {'о': 'ө', 'ө': 'о', 'у': 'ү', 'ү': 'у'}.get(token[0])
        for word in [*self.by_first.get(token[0], ()), *(self.by_first.get(twin, ()) if twin else ())]:
            gap = _distance(token, word, limit)
            if gap <= limit and not _another_word(token, word):
                found.append((gap, -self.words[word], word))
        if not found:
            return None
        found.sort()
        best = found[0]
        # Two equally near and equally common words: no guess.
        if len(found) > 1 and found[1][:2] == best[:2]:
            return None
        return best[2]

    def correct(self, query):
        """The question with its unknown words replaced, or None when nothing changed."""
        changed = False
        parts = []
        first = True
        for piece in re.split(r'(\s+)', query):
            lead, first = first and bool(piece.strip()), first and not piece.strip()
            token = piece.casefold().strip('.,?!:;«»"()')
            if (len(token) >= MIN_LENGTH and _WORD.fullmatch(token) and not _POINTING.fullmatch(token) and (lead or not piece[:1].isupper())
                    and not self._known(token)):
                fix = self.nearest(token)
                if fix:
                    piece = piece.casefold().replace(token, fix)
                    changed = True
            parts.append(piece)
        return ''.join(parts) if changed else None


_ONE_SOUND = str.maketrans('өүэй', 'оуеи')


def _another_word(token, word):
    """«визийн» → «вэбийн», both changed letters in a three-letter stem: another word, not a slip (12/25)."""
    one, two = token.translate(_ONE_SOUND), word.translate(_ONE_SOUND)
    end = re.search(r'(?:иин|гиин|ын|аас|еес|оос|таи|теи|тои|аар|еер|оор|иг|ыг)$', one)
    if not end or not two.endswith(end.group()):
        return False
    one, two = one[:end.start()], two[:len(two) - len(end.group())]
    return len(one) <= 4 and len(one) == len(two) and sum(a != b for a, b in zip(one, two)) >= 2


@lru_cache(maxsize=2)
def for_root(root):
    return SpellAssist.from_root(root)


_STAFF_CUE = re.compile(r'багш|захир|эрхлэгч|менежер|ахлагч|мэргэжилтэн|ажилтан|нягтлан|номын\s+санч|сэтгэл\s+зүйч|эмч',
                        re.IGNORECASE)


def fix_names(query, names, general=None, keep=()):
    """A slipped staff name («соронзонбод», «батчулун») replaced by the staff name one or two letters away.

    Only when the question speaks of a post or person («багш», «захирал»), the word is not an ordinary word of
    the school's texts, and exactly one staff name is nearest. The caller keeps the result only when a table
    answers it, and the page shows «Ингэж ойлголоо: …». ``keep``: words that are right as they are (the staff names, when
    ``names`` holds the tables' other words).
    """
    if not _STAFF_CUE.search(query):
        return None
    words = Counter({name.casefold(): 1 for name in names if len(name) >= MIN_LENGTH})
    if not words:
        return None
    assist = SpellAssist(words)
    changed, parts, first = False, [], True
    for piece in re.split(r'(\s+)', query):
        token = piece.casefold().strip('.,?!:;«»"()')
        if (len(token) >= MIN_LENGTH and _WORD.fullmatch(token) and token not in words and token not in keep
                and not _STAFF_CUE.match(token) and not _POINTING.fullmatch(token)
                and not (general is not None and _is_plain_word(general, token))):
            fix = assist.nearest(token)
            if fix:
                piece = piece.casefold().replace(token, fix)
                changed = True
        parts.append(piece)
    return ''.join(parts) if changed else None


def _is_plain_word(general, token):
    """A word of the school's texts or its short inflection («хаанаас»): not a slipped name.

    A longer tail is no inflection: «алтанзол» begins with the site's word «алтан» and «оюунжагал» with «оюун»,
    yet both are names with a slip, so a name is looked for before the word is called known.
    """
    if token in general.words:
        return True
    return any(token.startswith(stem) and len(token) - len(stem) <= 2
               for stem in general.by_first.get(token[0], ()))


def has_staff_cue(query):
    return bool(_STAFF_CUE.search(query))
