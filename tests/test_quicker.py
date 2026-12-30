"""12/27: remembered work gives what the work itself gives."""
import re
import unittest
from unittest import mock

import project_policy
import quicker
import retrieval_probe
import rule_selector
import source_fields
import sqlite_retrieval
import website_retrieval
from content_store import ContentStore
from test_project_policy import OfficialPolicyTests as Official


class Encoder:
    dimension = 3

    def __init__(self):
        self.asked = []

    def encode(self, texts, prefix):
        import numpy as np
        self.asked.append((prefix, *texts))
        return np.array([[len(text), len(prefix), 1.0] for text in texts])


class QuickerTests(unittest.TestCase):
    def test_words_are_the_same_and_a_reply_may_change_its_list(self):
        plain = website_retrieval.search_terms
        texts = ['Сургалтын төлбөр хэд вэ?', 'Номын сангийн ажлын цаг', '']
        before = [plain(text) for text in texts]
        quicker.remember_words()
        website_retrieval.search_terms(texts[0]).append('нэмсэн')
        self.assertEqual([website_retrieval.search_terms(text) for text in texts], before)

    def test_the_same_question_is_encoded_once(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest('numpy')
        inner = Encoder()
        encoder = quicker.RememberingEncoder(inner)
        first = encoder.encode(['асуулт'], 'query: ')
        first[0, 0] = 99
        self.assertTrue(np.array_equal(encoder.encode(['асуулт'], 'query: '), inner.encode(['асуулт'], 'query: ')))
        encoder.encode(['асуулт'], 'passage: ')
        self.assertEqual(len(inner.asked), 3)               # once, the check itself, and the other prefix
        self.assertEqual(encoder.dimension, 3)

    def test_patterns_are_kept(self):
        quicker.speed_up(None)
        self.assertGreaterEqual(getattr(re, '_MAXCACHE', quicker.PATTERNS), quicker.PATTERNS)


class StoredAnswersTests(unittest.TestCase):
    """12/30: ten visitors at once each waited 10 s, because every message read all stored answers dozens of times."""
    asked = 'Сургуулийн утас хэд вэ?'

    def setUp(self):
        Official.setUp(self)
        self.reads, self.looks = [], []
        plain_read, plain_look = ContentStore.export, project_policy.route_question

        def export(store, package_id=None):
            self.reads.append(package_id)
            return plain_read(store, package_id)

        def look(db, query, **options):
            self.looks.append(query)
            return plain_look(db, query, **options)
        for patch in (mock.patch.object(sqlite_retrieval.ReadOnlyContentStore, 'export', export), mock.patch.object(project_policy, 'route_question', look)):
            patch.start()
            self.addCleanup(patch.stop)
        self.plain = lambda: self.policy.route(self.db, self.asked)

    tearDown, import_data = Official.tearDown, Official.import_data

    def test_the_same_answer_from_one_reading(self):
        self.import_data()
        before = self.plain()
        quicker.remember_stored_answers()
        self.reads.clear(), self.looks.clear()
        first = self.plain()
        first['citations'].clear()                  # a caller may change what it was given
        first['answer'] = 'өөр'
        again = self.plain()
        for reply in (before, again):
            reply.pop('latency_ms', None)
        self.assertEqual(again, before)
        self.assertEqual((len(self.reads), self.looks), (1, [self.asked]))

    def test_new_stored_answers_are_read(self):
        self.import_data()
        quicker.remember_stored_answers()
        self.assertEqual(self.plain()['answer'], '75777799')
        self.data['facts'][0]['value'] = self.data['faqs'][0]['answer'] = '75770000'
        self.import_data()
        self.assertEqual(self.plain()['answer'], '75770000')

    def test_a_missing_file_says_so_as_before(self):
        quicker.remember_stored_answers()
        with self.assertRaises(FileNotFoundError):
            self.plain()


class ComparisonsTests(unittest.TestCase):
    def test_the_same_comparisons(self):
        plain = [getattr(module, name) for module, name in self.names]
        words, ask = ('төлбөрийн', 'хэмжээ'), 'Сургалтын төлбөр болон бүртгэлийн хураамж хэд вэ?'
        before = [plain[0]('төлбөр', frozenset(words)), plain[1](ask), plain[2](ask)]
        with mock.patch.multiple(rule_selector, _has_term=plain[0]), mock.patch.multiple(retrieval_probe, terms=plain[1]), \
                mock.patch.multiple(source_fields, field_evidence_requirements=plain[2]):
            quicker.remember_comparisons()
            for words_as in (frozenset, set, list, tuple):          # a set or a list cannot be remembered: the chat gave an error 500
                self.assertEqual(rule_selector._has_term('төлбөр', words_as(words)), before[0])
            retrieval_probe.terms(ask).append('нэмсэн')
            source_fields.field_evidence_requirements(ask).append('нэмсэн')
            self.assertEqual([retrieval_probe.terms(ask), source_fields.field_evidence_requirements(ask)], before[1:])
    names = ((rule_selector, '_has_term'), (retrieval_probe, 'terms'), (source_fields, 'field_evidence_requirements'))


if __name__ == '__main__':
    unittest.main()
