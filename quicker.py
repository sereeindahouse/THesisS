"""The same answers in less time (12/27).

A timing run of 18 messages showed where the seconds went: the words of all saved passages were cut again at every search, the
same question was encoded several times within one reply, and Python forgot and rebuilt thousands of search patterns, because it
keeps only 512. Each piece of work is remembered here; what is computed stays exactly the same.
"""
from collections import OrderedDict
from functools import lru_cache
import re
import threading

import website_retrieval

PATTERNS, PASSAGES, QUESTIONS = 20000, 8000, 600


class RememberingEncoder:
    """The local encoder; a call with the same few texts gives the vectors it gave before."""

    def __init__(self, encoder):
        self._encoder, self._known, self._guard = encoder, OrderedDict(), threading.Lock()

    def __getattr__(self, name):
        return getattr(self._encoder, name)

    def encode(self, texts, prefix):
        texts = list(texts)
        if len(texts) > 2:
            return self._encoder.encode(texts, prefix)
        key = (prefix, *texts)
        with self._guard:
            if key in self._known:
                self._known.move_to_end(key)
                return self._known[key].copy()
        made = self._encoder.encode(texts, prefix)
        with self._guard:
            self._known[key] = made
            while len(self._known) > QUESTIONS:
                self._known.popitem(last=False)
        return made.copy()


def remember_words():
    """``website_retrieval.search_terms`` with a memory; once, however often it is called."""
    if hasattr(website_retrieval.search_terms, 'remembered'):
        return
    kept = lru_cache(maxsize=PASSAGES)(lambda text, cut=website_retrieval.search_terms: tuple(cut(text)))

    def search_terms(text):
        return list(kept(text))
    search_terms.remembered = kept
    website_retrieval.search_terms = search_terms


def speed_up(retriever=None):
    """Turn the memories on for this process; the retriever's encoder too when it has one."""
    if getattr(re, '_MAXCACHE', PATTERNS) < PATTERNS:
        re._MAXCACHE = PATTERNS
    remember_words()
    encoder = getattr(retriever, '_encoder', None)
    if encoder is not None and hasattr(encoder, 'encode') and not isinstance(encoder, RememberingEncoder):
        retriever._encoder = RememberingEncoder(encoder)
    return retriever
