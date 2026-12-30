"""The same answers in less time (12/27).

A timing run of 18 messages showed where the seconds went: the words of all saved passages were cut again at every search, the
same question was encoded several times within one reply, and Python forgot and rebuilt thousands of search patterns, because it
keeps only 512. Each piece of work is remembered here; what is computed stays exactly the same.
"""
from collections import OrderedDict
from datetime import date
from functools import lru_cache
import os
import pickle
import re
import threading

import project_policy
import retrieval_probe
import rule_selector
import source_fields
import sqlite_retrieval
import website_retrieval

PATTERNS, PASSAGES, QUESTIONS = 20000, 8000, 600
PACKAGES, ROUTES = 4, 800
PAIRS = 200000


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


class Kept:
    """The last ``limit`` results by key; ``None`` is never one."""

    def __init__(self, limit):
        self.limit, self._rows, self._guard = limit, OrderedDict(), threading.Lock()

    def get(self, key):
        with self._guard:
            if key in self._rows:
                self._rows.move_to_end(key)
            return self._rows.get(key)

    def put(self, key, value):
        with self._guard:
            self._rows[key] = value
            while len(self._rows) > self.limit:
                self._rows.popitem(last=False)


def _file(path):
    """A database file as it is now: written to again, it is another one."""
    state = os.stat(path)
    return str(path), state.st_mtime_ns, state.st_size


def remember_comparisons():
    """The choice among found sentences asks the same small things for every set of them: whether a word is in a text, which words a
    text has, what a question's fields need. Each is worked out once from its own arguments (12/30)."""
    if hasattr(rule_selector._has_term, 'remembered'):
        return
    compare = rule_selector._has_term
    kept = lru_cache(maxsize=PAIRS)(compare)

    def _has_term(term, words, verb_stem=False):
        # Some callers hand over a set or a list, which cannot be a key: worked out as before.
        return (kept if isinstance(words, (frozenset, tuple)) else compare)(term, words, verb_stem)
    _has_term.remembered = kept
    rule_selector._has_term = _has_term
    words = lru_cache(maxsize=PASSAGES)(lambda text, cut=retrieval_probe.terms: tuple(cut(text)))
    needs = lru_cache(maxsize=QUESTIONS)(lambda query, find=source_fields.field_evidence_requirements: pickle.dumps(find(query)))
    retrieval_probe.terms = lambda text: list(words(text))
    source_fields.field_evidence_requirements = lambda query: pickle.loads(needs(query))


def remember_stored_answers():
    """Fifteen messages read the whole package of stored answers 580 times and looked the same words up again and again: with ten
    visitors writing at once each waited 10 s (12/30). A package never changes once it is written, so it is read once; the same
    question on the same day is looked up once. A looked-up result is handed out as a copy, since the callers add to it."""
    store = sqlite_retrieval.ReadOnlyContentStore
    if hasattr(store.export, 'remembered'):
        return
    packages, routes = Kept(PACKAGES), Kept(ROUTES)
    read, look_up = store.export, project_policy.route_question

    def export(self, package_id=None):
        package_id = self.package_id(package_id)
        if not hasattr(self, '_as_opened'):     # the connection keeps the view it was opened with
            self._as_opened = _file(self.path)
        key = (*self._as_opened, package_id)
        content = packages.get(key)
        if content is None:
            content = read(self, package_id)
            packages.put(key, content)
        return dict(content)

    def route_question(db_path, query, *, allow_draft=False, package_id=None, as_of=None):
        try:
            key = (*_file(db_path), query, allow_draft, package_id, as_of or date.today())
            known = routes.get(key)
        except (OSError, TypeError):            # no such file, or an input the look-up itself refuses with its own words
            return look_up(db_path, query, allow_draft=allow_draft, package_id=package_id, as_of=as_of)
        if known is None:
            known = pickle.dumps(look_up(db_path, query, allow_draft=allow_draft, package_id=package_id, as_of=as_of))
            routes.put(key, known)
        return pickle.loads(known)
    export.remembered, route_question.remembered = packages, routes
    store.export, project_policy.route_question = export, route_question


def speed_up(retriever=None):
    """Turn the memories on for this process; the retriever's encoder too when it has one."""
    if getattr(re, '_MAXCACHE', PATTERNS) < PATTERNS:
        re._MAXCACHE = PATTERNS
    remember_words()
    remember_stored_answers()
    remember_comparisons()
    encoder = getattr(retriever, '_encoder', None)
    if encoder is not None and hasattr(encoder, 'encode') and not isinstance(encoder, RememberingEncoder):
        retriever._encoder = RememberingEncoder(encoder)
    return retriever
