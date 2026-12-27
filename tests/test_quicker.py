"""12/27: remembered work gives what the work itself gives."""
import re
import unittest

import quicker
import website_retrieval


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


if __name__ == '__main__':
    unittest.main()
