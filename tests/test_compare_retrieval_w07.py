"""W07 search comparison: scoring rules only, with a fake search (no model, no corpus)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import compare_retrieval_w07 as w07  # noqa: E402

A = 'https://nmct.edu.mn/a'
B = 'https://nmct.edu.mn/b'
ROWS = [dict(url=A, text='Элсэлтийн шалгалт бичгээр авна.'),
        dict(url=B, text='Сургалтын төлбөр 3 сая төгрөг.')]
QUESTIONS = [
    dict(id='A1', kind='answerable', query='элсэлт', support=[dict(url=A, phrase='шалгалт  БИЧГЭЭР')]),
    dict(id='A2', kind='answerable', query='төлбөр', support=[dict(url=B, phrase='3 сая')]),
    dict(id='A3', kind='answerable', query='хуучин', support=[dict(url='https://nmct.edu.mn/gone', phrase='алга')]),
    dict(id='U1', kind='unanswerable', query='цайны газар', why_mn='алга'),
]


def candidate(url):
    return dict(url=url, title=url[-1], text=next(r['text'] for r in ROWS if r['url'] == url))


class FakeSearch:
    """Records every call; bm25 puts B first, every other mode puts A first; production finds nothing for U1."""

    def __init__(self):
        self.k = 30
        self.calls = []

    def set_rrf_k(self, k):
        previous, self.k = self.k, k
        return previous

    def __call__(self, query, mode, limit, domain_boost):
        self.calls.append(dict(query=query, mode=mode, limit=limit, domain_boost=domain_boost, k=self.k))
        if mode == 'production' and query == 'цайны газар':
            return dict(candidates=[], latency_seconds=0.01)
        order = [B, A] if mode == 'bm25' else [A, B]
        return dict(candidates=[candidate(url) for url in order], latency_seconds=0.02)


class RankTests(unittest.TestCase):
    def test_phrase_match_ignores_case_and_spacing(self):
        self.assertEqual(w07.support_rank(QUESTIONS[0], [candidate(B), candidate(A)]), 2)

    def test_phrase_must_be_on_the_promised_page(self):
        moved = dict(QUESTIONS[0], support=[dict(url=B, phrase='шалгалт бичгээр')])
        self.assertIsNone(w07.support_rank(moved, [candidate(A)]))

    def test_promised_passage_missing_from_index_is_listed_not_scored(self):
        scored, missing = w07.split_reachable(QUESTIONS, ROWS)
        self.assertEqual([q['id'] for q in scored], ['A1', 'A2'])
        self.assertEqual(missing, ['A3'])

    def test_summary_counts_and_mrr(self):
        summary = w07.summarize({'a': 1, 'b': 3, 'c': None, 'd': 7})
        self.assertEqual((summary['top_1'], summary['top_3'], summary['top_5'], summary['top_10']), (1, 2, 2, 3))
        self.assertAlmostEqual(summary['mrr_at_10'], round((1 + 1 / 3 + 1 / 7) / 4, 4))


class RunTests(unittest.TestCase):
    def setUp(self):
        self.search = FakeSearch()
        self.results, self.coverage = w07.run_sets({'set': dict(questions=QUESTIONS)}, self.search,
                                                   set_rrf_k=self.search.set_rrf_k, rows=ROWS)

    def test_rrf_constant_is_set_per_arm_and_restored(self):
        self.assertEqual(self.search.k, 30)
        seen = {(c['mode'], c['k']) for c in self.search.calls}
        self.assertIn(('rrf', 60), seen)
        self.assertIn(('production', 60), seen)
        self.assertIn(('rrf', 30), seen)

    def test_domain_bonus_is_always_explicit(self):
        self.assertTrue(all(isinstance(c['domain_boost'], bool) for c in self.search.calls))
        boosted = {c['mode'] for c in self.search.calls if c['domain_boost']}
        self.assertEqual(boosted, {'production'})
        self.assertTrue(all(c['limit'] == w07.LIMIT for c in self.search.calls))

    def test_every_arm_scores_the_same_reachable_questions(self):
        self.assertEqual(self.coverage['set'], dict(answerable=3, scored=2, unreachable=['A3'], others=1))
        for arm in w07.ARM_NAMES:
            self.assertEqual(set(self.results['set'][arm]['ranks']), {'A1', 'A2'})
        self.assertEqual(self.results['set']['bm25']['ranks'], {'A1': 2, 'A2': 1})
        self.assertEqual(self.results['set']['e5']['ranks'], {'A1': 1, 'A2': 2})

    def test_no_answer_questions_count_returned_results(self):
        self.assertEqual(self.results['set']['production_k30']['no_answer_with_candidates'], 0)
        self.assertEqual(self.results['set']['bm25']['no_answer_with_candidates'], 1)

    def test_pooled_counts_each_question_once(self):
        results = {'x': self.results['set'], 'y': self.results['set']}
        self.assertEqual(w07.pooled(results)['e5']['cases'], 4)
        self.assertEqual(w07.pooled(results)['e5']['top_1'], 2)

    def test_markdown_lists_every_arm(self):
        report = dict(created_utc='t', git_head='abcdef0', corpus=dict(corpus_id='c' * 20),
                      coverage=self.coverage, results=self.results, pooled=w07.pooled(self.results))
        text = w07.markdown(report)
        for arm in w07.ARM_NAMES:
            self.assertIn(f'| {arm} |', text)
        self.assertIn('A3', text)


class BuildTests(unittest.TestCase):
    def test_check_phrases_keep_only_indexed_answer_parts(self):
        rows = [dict(url=A, text='1-р курс · ЕБС-ийн 9 дүгээр ангиа төгссөн сурагч элсэнэ.')]
        question = dict(id='Q99', source_url=A, gold_quote='1-р курс · ЕБС-ийн 9 дүгээр ангиа төгссөн сурагч · 3 жил',
                        any_of=['9 дүгээр', 'байхгүй хэлц'])
        phrases = [s['phrase'] for s in w07.check40_phrases(question, rows)]
        self.assertNotIn('1-р курс', phrases)  # a label, shorter than 12 characters
        self.assertIn('ЕБС-ийн 9 дүгээр ангиа төгссөн сурагч', phrases)
        self.assertIn('9 дүгээр', phrases)
        self.assertNotIn('байхгүй хэлц', phrases)

    def test_office_build_drops_skipped_turns_and_locks(self):
        cases = [dict(id='T01-1', office_id='T01', turn=1, query='Төлбөр хэд вэ', context_joined=False, skip=False,
                      kind='answerable', answer_mn='3 сая', required_values=['3 сая'], support=[dict(url=B, phrase='3 сая')]),
                 dict(id='T01-2', office_id='T01', turn=2, query='Хэд вэ', context_joined=False, skip=True,
                      skip_reason='давталт', kind='answerable', support=[dict(url=B, phrase='3 сая')]),
                 dict(id='T02-1', office_id='T02', turn=1, query='Цайны газар бий юу', context_joined=False, skip=False,
                      kind='unanswerable', why_mn='Сайтад алга.'),
                 dict(id='T03-1', office_id='T03', turn=1, query='цайны  газар бий юу', context_joined=False, skip=False,
                      kind='unanswerable', why_mn='Сайтад алга.')]
        with tempfile.TemporaryDirectory() as folder:
            labels = Path(folder) / 'labels.json'
            labels.write_text(json.dumps(dict(cases=cases), ensure_ascii=False), encoding='utf-8')
            locked = w07.build_office(labels, Path(folder) / 'office.json')
            self.assertEqual(locked['status'], 'locked')
            self.assertEqual(locked['lock_kind'], 'assistant_at_user_instruction')
            self.assertEqual([q['id'] for q in locked['questions']], ['T01-1', 'T02-1'])
            self.assertEqual(locked['same_query_counted_once'], {'T03-1': 'T02-1'})
            self.assertEqual(locked['expected_counts'], dict(answerable=1, unanswerable=1))
            self.assertEqual(w07.load_set(Path(folder) / 'office.json')['questions_sha256'], locked['questions_sha256'])
            with self.assertRaises(FileExistsError):
                w07.build_office(labels, Path(folder) / 'office.json')


class SetTests(unittest.TestCase):
    def test_unlocked_set_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'set.json'
            path.write_text(json.dumps(dict(status='draft', questions=QUESTIONS), ensure_ascii=False), encoding='utf-8')
            with self.assertRaises(ValueError):
                w07.load_set(path)


if __name__ == '__main__':
    unittest.main()
