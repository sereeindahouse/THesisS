"""W08 selector comparison: the pure helpers only (no model, no network, no corpus, no private data)."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / 'tools/compare_selectors_w08.py').is_file():
    # The runner is a local experiment file; an isolated public copy of the sources does not hold it.
    raise unittest.SkipTest('tools/compare_selectors_w08.py is not part of this source copy.')
sys.path.insert(0, str(ROOT / 'tools'))
import compare_selectors_w08 as w08  # noqa: E402

A = 'https://nmct.edu.mn/a'
B = 'https://nmct.edu.mn/b'
UNITS = [dict(unit_id='a1', source_id='sa', url=A, text='Элсэлтийн шалгалт бичгээр авна.'),
         dict(unit_id='a2', source_id='sa', url=A, text='Ярилцлагыг эцэг эхтэй хамт өгнө.'),
         dict(unit_id='b1', source_id='sb', url=B, text='Сургалтын төлбөр 1007 мянган төгрөг.')]
QUESTION = dict(key='w04:A1', set='w04', id='A1', kind='answerable', query='Шалгалт яаж авдаг вэ?',
                answer_mn='Бичгээр.', required_values=['бичгээр'], any_of=[], why_mn='',
                support=[dict(url=A, phrase='шалгалт  БИЧГЭЭР')])
CONTROL = dict(key='w04:U1', set='w04', id='U1', kind='control', query='Цайны газар хэдэд хаадаг вэ?',
               answer_mn='', required_values=[], any_of=[], support=[], why_mn='Сайтад алга.')


def rendered(ids):
    texts = [unit['text'] for unit in UNITS if unit['unit_id'] in ids]
    return dict(accepted=True, answer='\n\n'.join(text + ' [1]' for text in texts), selected_unit_ids=list(ids),
                reason='source_preserving_selection')


def record(question, ids, **extra):
    output = rendered(ids) if ids else dict(accepted=False, answer=None, reason='selector_abstained')
    return w08.condition_record(question, UNITS, output, ids, 1.5, extra.pop('llm_calls', 0), **extra)


class RequiredValueTests(unittest.TestCase):
    def test_every_required_value_and_one_alternative(self):
        question = dict(required_values=['бичгээр', '10'], any_of=['ярилцлага', 'сорил'])
        self.assertEqual(w08.required_values_check(question, 'Бичгээр 10 цагт, ярилцлага дараа нь.'), (True, []))
        self.assertEqual(w08.required_values_check(question, 'Бичгээр 10 цагт.'), (False, []))
        self.assertEqual(w08.required_values_check(question, 'Бичгээр 1007 цагт, сорил.'), (False, ['10']))

    def test_no_answer_or_no_promised_value_is_not_scored(self):
        self.assertEqual(w08.required_values_check(dict(required_values=['x']), ''), (None, []))
        self.assertEqual(w08.required_values_check(dict(required_values=[]), 'Хариулт'), (None, []))

    def test_a_list_value_means_any_one_wording(self):
        question = dict(required_values=[['10 давхар', '10-р давхар']])
        self.assertEqual(w08.required_values_check(question, 'Номын сан 10-р давхарт.'), (True, []))
        self.assertFalse(w08.required_values_check(question, 'Номын сан 9-р давхарт.')[0])


class GoldPhraseTests(unittest.TestCase):
    def test_phrase_needs_its_own_page(self):
        support = [dict(url=A, phrase='шалгалт  БИЧГЭЭР')]
        self.assertTrue(w08.gold_in_passages(support, UNITS))
        self.assertFalse(w08.gold_in_passages(support, [dict(url=B, text=UNITS[0]['text'])]))
        self.assertFalse(w08.gold_in_passages([], UNITS))
        self.assertEqual(w08.gold_rank(support, [dict(url=B, text='x'), dict(url=A, text=UNITS[0]['text'])]), 2)
        self.assertIsNone(w08.gold_rank(support, [dict(url=B, text='x')]))

    def test_phrase_over_two_neighbouring_units_of_one_source(self):
        support = [dict(url=A, phrase='бичгээр авна. Ярилцлагыг эцэг эхтэй')]
        self.assertFalse(w08.gold_in_passages(support, UNITS))
        self.assertTrue(w08.gold_in_passages(support, w08.joined_by_source(UNITS)))
        self.assertEqual(len(w08.joined_by_source(UNITS)), 2)


class ConditionRecordTests(unittest.TestCase):
    def test_answer_with_gold_unit(self):
        item = record(QUESTION, ['a1'])
        self.assertTrue(item['accepted'])
        self.assertEqual(item['checks'], dict(accepted=True, required_values_present=True, missing_values=[],
                                              gold_phrase_selected=True, gold_phrase_in_answer=True,
                                              answer_chars=len(item['answer'])))
        self.assertEqual((item['wall_ms'], item['llm_calls']), (1.5, 0))

    def test_answer_from_another_unit_misses_value_and_phrase(self):
        item = record(QUESTION, ['b1'])
        self.assertTrue(item['accepted'])
        self.assertIs(item['checks']['required_values_present'], False)
        self.assertEqual(item['checks']['missing_values'], ['бичгээр'])
        self.assertIs(item['checks']['gold_phrase_selected'], False)

    def test_refusal_has_empty_text_and_no_screens(self):
        item = record(QUESTION, [], reason='selection_not_relevant')
        self.assertEqual((item['accepted'], item['answer'], item['reason']), (False, '', 'selection_not_relevant'))
        self.assertIsNone(item['checks']['required_values_present'])
        self.assertIsNone(item['checks']['gold_phrase_selected'])
        self.assertEqual(item['selected_unit_ids'], [])

    def test_control_is_never_screened_for_gold(self):
        item = record(CONTROL, ['b1'])
        self.assertTrue(item['accepted'])
        self.assertIsNone(item['checks']['required_values_present'])
        self.assertIsNone(item['checks']['gold_phrase_selected'])


class FirstProposalTests(unittest.TestCase):
    def proposal(self, value):
        return w08.first_proposal(dict(selection_attempts=[dict(proposal=value), dict(proposal=dict(
            insufficient=False, unit_ids=['u3']))]), UNITS)

    def test_labels_are_positions_in_the_unit_list(self):
        found = self.proposal(dict(insufficient=False, unit_ids=['u2', 'u3']))
        self.assertEqual((found['state'], found['unit_ids']), ('selection', ['a2', 'b1']))

    def test_other_states(self):
        self.assertEqual(w08.first_proposal(dict(reason='no_evidence'), UNITS)['state'], 'none')
        self.assertEqual(self.proposal(dict(insufficient=True, unit_ids=[]))['state'], 'insufficient')
        self.assertEqual(self.proposal(dict(insufficient=True, unit_ids=['u1']))['state'], 'invalid')
        self.assertEqual(self.proposal(dict(insufficient=False, unit_ids=[]))['state'], 'invalid')
        self.assertEqual(self.proposal(dict(insufficient=False, unit_ids=['u9']))['state'], 'unknown_label')
        self.assertEqual(self.proposal(dict(insufficient='no', unit_ids=['u1']))['state'], 'invalid')


class SummaryTests(unittest.TestCase):
    def rows(self):
        first = dict(QUESTION, gold_in_candidates=True, gold_in_units=True, unit_count=3, conditions=dict(
            rule=record(QUESTION, ['a1']),
            gemma=record(QUESTION, ['a1', 'b1'], llm_calls=2, repair_calls=1, first_proposal_labels=['u3']),
            gemma_first=record(QUESTION, ['b1'], llm_calls=1)))
        second = dict(QUESTION, key='w04:A2', id='A2', gold_in_candidates=False, gold_in_units=False, unit_count=3,
                      conditions=dict(rule=record(QUESTION, []), gemma=record(QUESTION, []),
                                      gemma_first=record(QUESTION, [])))
        failed = record(CONTROL, [], llm_calls=1, provider_failure=True, own_reason='provider_or_format_failure')
        third = dict(CONTROL, gold_in_candidates=None, gold_in_units=None, unit_count=3, conditions=dict(
            rule=record(CONTROL, []), gemma=failed, gemma_first=record(CONTROL, ['b1'], llm_calls=1)))
        return [first, second, third]

    def test_strata_and_counts(self):
        rows = self.rows()
        self.assertEqual([w08.stratum(row) for row in rows],
                         ['answerable_gold_in_candidates', 'answerable_gold_not_in_candidates', 'control'])
        summary = w08.summarize_rows(rows, ('rule', 'gemma', 'gemma_first'))
        hit = summary['answerable_gold_in_candidates']['conditions']
        self.assertEqual((hit['rule']['accepted'], hit['rule']['required_values_present'],
                          hit['rule']['gold_phrase_selected'], hit['rule']['llm_calls']), (1, 1, 1, 0))
        self.assertEqual((hit['gemma']['llm_calls'], hit['gemma']['repair_calls'],
                          hit['gemma']['questions_with_repair']), (2, 1, 1))
        self.assertEqual(hit['gemma_first']['gold_phrase_selected'], 0)
        self.assertEqual(summary['answerable_gold_not_in_candidates']['conditions']['rule']['reasons_not_accepted'],
                         {'selector_abstained': 1})
        control = summary['control']['conditions']
        # A provider failure is not a refusal.
        self.assertEqual((control['gemma']['provider_failures'], control['gemma']['accepted'],
                          control['gemma']['not_accepted']), (1, 0, 0))
        self.assertEqual(control['gemma_first']['accepted'], 1)
        self.assertEqual(summary['answerable_all']['n'], 2)

    def test_time_is_taken_only_where_a_selector_ran(self):
        def timed(question, ids, wall, **extra):
            return dict(record(question, ids, **extra), wall_ms=wall)

        def control(key, units, rule_ms, gemma_ms, **gemma):
            return dict(CONTROL, key=key, gold_in_candidates=None, gold_in_units=None, unit_count=units,
                        conditions=dict(rule=timed(CONTROL, [], rule_ms), gemma=timed(CONTROL, [], gemma_ms, **gemma)))
        rows = [control('w04:U1', 4, 100.0, 1500.0, llm_calls=1), control('w04:U2', 2, 300.0, 2100.0, llm_calls=2),
                # No evidence unit: nothing ran, about 0 ms.
                control('w04:U3', 0, 0.001, 0.04), control('w04:U4', 0, 0.002, 0.02),
                # A provider failure is not timed either.
                control('w04:U5', 3, 200.0, 60000.0, llm_calls=1, provider_failure=True)]
        found = w08.summarize_rows(rows, ('rule', 'gemma'))['control']
        self.assertEqual((found['n'], found['no_units']), (5, 2))
        rule, gemma = found['conditions']['rule'], found['conditions']['gemma']
        self.assertEqual((rule['n'], rule['timed_n'], rule['median_wall_ms'], rule['max_wall_ms']),
                         (5, 3, 200.0, 300.0))
        self.assertEqual(rule['median_wall_ms_all_questions'], 100.0)
        self.assertEqual((gemma['n'], gemma['timed_n'], gemma['median_wall_ms'], gemma['max_wall_ms'],
                          gemma['questions_with_model_call'], gemma['provider_failures']),
                         (5, 2, 1800.0, 2100.0, 2, 1))
        self.assertEqual(gemma['median_wall_ms_all_questions'], 750.02)
        # Refusals with no unit are still counted as refusals.
        self.assertEqual((rule['not_accepted'], gemma['not_accepted']), (5, 4))
        empty = w08.summarize_rows(rows[2:4], ('rule',))['control']['conditions']['rule']
        self.assertEqual((empty['timed_n'], empty['median_wall_ms'], empty['max_wall_ms']), (0, None, None))

    def test_differences_skip_identical_text_and_failures(self):
        found = w08.differences(self.rows())
        self.assertEqual([(item['key'], item['difference']) for item in found],
                         [('w04:A1', 'both_answered_different_text')])
        self.assertFalse(found[0]['same_unit_ids'])

    def test_repeat_counts(self):
        rows = self.rows()
        rows[0]['repeat'] = dict(rule=w08.same_result(record(QUESTION, ['a1']), record(QUESTION, ['a1'])),
                                 gemma=w08.same_result(record(QUESTION, ['a1'], first_proposal_labels=['u1']),
                                                       record(QUESTION, ['b1'], first_proposal_labels=['u3'])))
        rows[1]['repeat'] = dict(rule=w08.same_result(record(QUESTION, []), record(QUESTION, [])), gemma=None)
        rows[2]['repeat'] = dict(rule=None, gemma=w08.same_result(
            record(CONTROL, [], provider_failure=True), record(CONTROL, [])))
        counts = w08.repeat_counts(rows)
        self.assertEqual((counts['rule']['compared'], counts['rule']['identical_both'], counts['rule']['changed']),
                         (2, 2, []))
        self.assertEqual((counts['gemma']['compared'], counts['gemma']['identical_both'], counts['gemma']['changed'],
                          counts['gemma']['identical_first_proposal'], counts['gemma']['not_compared']),
                         (1, 0, ['w04:A1'], 0, 2))

    def test_markdown_holds_every_stratum_and_no_answer_text(self):
        rows = self.rows()
        for row in rows:
            row['repeat'] = dict(rule=None, gemma=None)
        summary = dict(scope=w08.SCOPE, release_id='release-x', corpus_id='c' * 20, model='m', model_digest='d' * 64,
                       questions=dict(total=3, answerable=2, controls=1, sets=dict(w04=dict(
                           answerable_in_file=3, kept=2, dropped=['A9'], drop_reason='gone'))),
                       conditions=['rule', 'gemma', 'gemma_first'],
                       strata=w08.summarize_rows(rows, ('rule', 'gemma', 'gemma_first')),
                       repeat=w08.repeat_counts(rows), rule_vs_gemma=w08.differences(rows),
                       provider_failures=[dict(key='w04:U1', condition='gemma', reason='provider_or_format_failure')],
                       timing_note='One process; wall_ms is diagnostic.')
        text = w08.markdown(summary)
        for title in w08.STRATUM_TITLES.values():
            self.assertIn(title, text)
        self.assertIn('Timing note: One process; wall_ms is diagnostic.', text)
        self.assertIn('| timed n | median ms | max ms |', text)
        self.assertIn('| rule | 1 | 1 | 1 | 1 | 1 | 1.5 | 1.5 | 0 | 0 | 0 |', text)
        self.assertNotIn('Timing note', w08.markdown(dict(summary, timing_note=None)))
        self.assertIn('Forced selector on retrieved evidence', text)
        self.assertIn('w04:U1 [gemma: provider_or_format_failure]', text)
        self.assertIn('dropped 1 (A9)', text)
        self.assertNotIn('Элсэлтийн шалгалт бичгээр авна', text)


class GradingItemTests(unittest.TestCase):
    def test_identical_texts_become_one_item_without_condition_names(self):
        rows = SummaryTests().rows()
        rows[0]['conditions']['gemma_first'] = record(QUESTION, ['a1'], llm_calls=1)
        texts = {row['key']: {unit['unit_id']: unit['text'] for unit in UNITS} for row in rows}
        items, key = w08.grading_items(rows, texts, 'salt')
        # A1: rule = gemma_first (one text) + gemma (another); A2: three refusals = one item;
        # U1: a refusal + an answer, the provider failure gives nothing.
        self.assertEqual(len(items), 5)
        self.assertEqual(len({item['item_id'] for item in items}), 5)
        packed = json.dumps(items, ensure_ascii=False)
        for name in ('rule', 'gemma', 'gemma_first', 'bm25'):
            self.assertNotIn(name, packed)
        self.assertEqual(sorted(tuple(value['conditions']) for value in key.values()),
                         [('gemma',), ('gemma_first',), ('rule',), ('rule', 'gemma', 'gemma_first'),
                          ('rule', 'gemma_first')])
        refusal = next(item for item in items if item['qid'] == 'A2')
        self.assertEqual((refusal['answer'], refusal['selected_evidence'], refusal['kind']), ('', '', 'answerable'))
        control = next(item for item in items if item['qid'] == 'U1' and item['answer'])
        self.assertEqual((control['kind'], control['gold_answer_mn'], control['control_reason_mn']),
                         ('control', '', 'Сайтад алга.'))
        self.assertEqual(control['selected_evidence'], UNITS[2]['text'])
        again, _ = w08.grading_items(rows, texts, 'salt')
        self.assertEqual([item['item_id'] for item in items], [item['item_id'] for item in again])

    def test_private_contacts_are_masked_for_graders(self):
        text = w08.mask_private('Утас: 99112233, bat@gmail.com, info@nmct.edu.mn, сургууль 7577-7799')
        self.assertNotIn('99112233', text)
        self.assertNotIn('bat@gmail.com', text)
        self.assertIn('info@nmct.edu.mn', text)
        self.assertIn('7577-7799', text)


class SmallHelperTests(unittest.TestCase):
    def test_provider_timing_is_in_milliseconds(self):
        usage = dict(total_duration=1_500_000_000, load_duration=20_000_000, eval_duration=400_000_000, eval_count=12)
        self.assertEqual(w08.provider_timing(dict(provider_usage_by_attempt=[usage])),
                         [dict(eval_count=12, total_ms=1500.0, load_ms=20.0, eval_ms=400.0)])
        self.assertEqual(w08.provider_timing({}), [])

    def test_cached_prompt_is_recognised_by_its_reading_speed(self):
        self.assertFalse(w08.cache_assisted([dict(prompt_eval_count=4000, prompt_eval_ms=1400.0)]))
        self.assertTrue(w08.cache_assisted([dict(prompt_eval_count=4000, prompt_eval_ms=70.0)]))
        self.assertFalse(w08.cache_assisted([dict(eval_count=3)]))
        self.assertFalse(w08.cache_assisted(None))

    def test_spread_keeps_both_ends(self):
        self.assertEqual(w08.spread(list(range(10)), 3), [0, 4, 9])
        self.assertEqual(w08.spread(list(range(3)), None), [0, 1, 2])
        self.assertEqual(w08.spread(list(range(3)), 9), [0, 1, 2])

    def test_same_result_is_none_after_a_failure(self):
        self.assertIsNone(w08.same_result(record(QUESTION, ['a1'], provider_failure=True), record(QUESTION, ['a1'])))
        self.assertIsNone(w08.same_result(record(QUESTION, ['a1']), None))


if __name__ == '__main__':
    unittest.main()
