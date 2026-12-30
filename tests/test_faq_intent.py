"""faq_intent.py: a visitor's own wording mapped to one stored FAQ; nothing generated (2026-11-23)."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from faq_intent import FaqIntents

ROOT = Path(__file__).resolve().parents[1]
FAQS = {
    'faq.fee': dict(question='Сургалтын төлбөр хэд вэ?', question_aliases=['Жилийн төлбөр хэд вэ?'],
                    answer='2026 оны сургалтын төлбөр жилд 8,280,000 төгрөг.'),
    'faq.canteen': dict(question='Хоолны газар байдаг уу?', question_aliases=[],
                        answer='Тийм. Нийтийн хоолны газар 360 хүний суудалтай.'),
}
INTENTS = [
    dict(faq_id='faq.fee', require=[['төлбөр'], ['хэд', 'хэдэн']], exclude=['дотуур', 'байр']),
    dict(faq_id='faq.canteen', require=[['хоол'], ['газар']], examples=['Хоол идэх газар бий юу?']),
]


class FakeEncoder:
    """Bag-of-stems vectors: enough to rank the fake FAQs, no model."""
    STEMS = ('төлбөр', 'хэд', 'хоол', 'газар', 'сургалт', 'жил')

    def __init__(self):
        self.calls = 0

    def encode(self, texts, prefix):
        self.calls += 1
        rows = []
        for text in texts:
            words = text.casefold().split()
            row = np.array([float(any(word.startswith(stem) for word in words)) for stem in self.STEMS]) + 0.01
            rows.append(row / np.linalg.norm(row))
        return np.vstack(rows)


class ConceptWordTests(unittest.TestCase):
    def test_required_groups_stems_phrases_and_excludes(self):
        intents = FaqIntents(INTENTS + [dict(faq_id='faq.tea', require=[['цайны газар']])])
        self.assertEqual([i['faq_id'] for i, _ in intents.gated('Сургалтын төлбөр хэдэн төгрөг вэ?')], ['faq.fee'])
        # Another fee is not the tuition: the exclude word stops it before any meaning score.
        self.assertEqual(intents.gated('Дотуур байранд амьдрах төлбөр хэд вэ?'), [])
        # A term with a space is a phrase of whole-word starts.
        self.assertEqual([i['faq_id'] for i, _ in intents.gated('Цайны газар хаана вэ?')], ['faq.tea'])
        self.assertEqual(intents.gated('Цай уух газар байна уу?'), [])

    def test_years_and_numbers_must_be_in_the_stored_text(self):
        text = ' '.join([FAQS['faq.fee']['question'], FAQS['faq.fee']['answer']])
        self.assertFalse(FaqIntents._numbers_fit('2027 оны сургалтын төлбөр хэд вэ?', text))
        self.assertTrue(FaqIntents._numbers_fit('2026 оны сургалтын төлбөр хэд вэ?', text))
        self.assertFalse(FaqIntents._numbers_fit('10 мэргэжлийн төлбөр хэд вэ?', text))
        self.assertTrue(FaqIntents._numbers_fit('10 мэргэжлийн төлбөр хэд вэ?', text, allowed=[10]))
        self.assertIsNone(FaqIntents(INTENTS).match('2027 оны сургалтын төлбөр хэд вэ?', FAQS))

    def test_the_asked_value_must_be_in_the_stored_answer(self):
        intents = FaqIntents(INTENTS)
        # «хэдэн цагт» asks for a time; the canteen answer has none, so it is not this question's answer.
        self.assertIsNone(intents.match('Хоолны газар хэдэн цагт нээгддэг вэ?', FAQS))
        self.assertEqual(intents.match('Хоолны газар байгаа юу', FAQS)['faq_id'], 'faq.canteen')


class PreparedTests(unittest.TestCase):
    """12/30: the first visitor nothing answered at once waited 35 s while every stored question was read into the search."""

    def test_a_prepared_search_finds_the_same_without_reading_the_stored_questions_again(self):
        ask = 'Сургалтын төлбөр хэд вэ?'
        plain, ready = FaqIntents(INTENTS, encoder=FakeEncoder()), FaqIntents(INTENTS, encoder=FakeEncoder())
        texts = [text for faq in FAQS.values() for text in [faq['question'], *(faq.get('question_aliases') or [])]]
        self.assertEqual(ready.prepare(texts + texts, batch=2), len(set(texts)))
        self.assertEqual(ready.prepare(texts), 0)
        read = []
        encode = ready.encoder.encode
        ready.encoder.encode = lambda some, prefix: read.extend(some) or encode(some, prefix)
        self.assertEqual(ready.closest(ask, FAQS), plain.closest(ask, FAQS))
        self.assertEqual(ready.nearest(ask, FAQS), plain.nearest(ask, FAQS))
        self.assertEqual(ready.match(ask, FAQS), plain.match(ask, FAQS))
        self.assertFalse(set(read) & set(texts) - {ask})

    def test_nothing_to_prepare_without_the_search_model(self):
        self.assertEqual(FaqIntents(INTENTS).prepare(['Асуулт']), 0)


class SeminarTests(unittest.TestCase):
    """12/15, the user's seminar chat."""
    PROGRAM = {'faq.cs.program': dict(question='Компьютерын ухааны хөтөлбөрт юу сурдаг вэ?', question_aliases=[],
                                      answer='Компьютерын ухааны хөтөлбөрт программчлал, алгоритм … суралцана.')}
    PROGRAM_INTENT = [dict(faq_id='faq.cs.program', require=[['компьютер'], ['юу', 'хөтөлбөр']], exclude=['тэнхим', 'тэнхм'])]

    def test_a_goal_question_is_not_answered_by_a_faq_without_a_goal(self):
        intents = FaqIntents([dict(faq_id='faq.cs.program', require=[['компьютер'], ['юу']])])
        self.assertIsNone(intents.match('компьютерийн ухааны мэргэжлийн зорилго юу вэ', self.PROGRAM))
        self.assertEqual(intents.match('компьютерийн ухаанд юу сурдаг вэ', self.PROGRAM)['faq_id'], 'faq.cs.program')

    def test_spoken_department_spelling_is_excluded_like_the_written_one(self):
        intents = FaqIntents(self.PROGRAM_INTENT)
        self.assertIsNone(intents.match('компьютерийн ухааны тэнхмийн хөтөлбөр юу вэ', self.PROGRAM))

    def test_the_closest_stored_wording_is_shown(self):
        faqs = {'faq.fee': dict(FAQS['faq.fee'], question='Сургалтын онцлог юу вэ?',
                                question_aliases=['Жилийн төлбөр хэд вэ?'])}
        mapped = FaqIntents(INTENTS, threshold=0.5, encoder=FakeEncoder()).match('Жилийн төлбөр хэд вэ?', faqs)
        self.assertEqual(mapped['question'], 'Сургалтын онцлог юу вэ?')
        self.assertEqual(mapped['shown_as'], 'Жилийн төлбөр хэд вэ?')

    def test_how_and_student_are_no_topic_for_suggestions(self):
        from faq_intent import _topic_stems
        self.assertEqual(_topic_stems('оюутныг хэрхэн үнэлдэг вэ'), {'үнэл'})


class MatchTests(unittest.TestCase):
    def test_the_closest_meaning_above_the_threshold(self):
        encoder = FakeEncoder()
        mapped = FaqIntents(INTENTS, threshold=0.8, encoder=encoder).match('Сургалтын төлбөр хэд вэ?', FAQS)
        self.assertEqual((mapped['faq_id'], mapped['method']), ('faq.fee', 'concept_words+e5'))
        self.assertEqual(mapped['question'], 'Сургалтын төлбөр хэд вэ?')
        self.assertGreaterEqual(mapped['similarity'], 0.8)
        self.assertIsNone(FaqIntents(INTENTS, threshold=1.01, encoder=FakeEncoder()).match('Сургалтын төлбөр хэд вэ?', FAQS))

    def test_without_the_encoder_only_one_gated_intent_maps(self):
        self.assertEqual(FaqIntents(INTENTS).match('Сургалтын төлбөр хэд вэ?', FAQS)['method'], 'concept_words_only')
        twice = [dict(INTENTS[0]), dict(INTENTS[0], faq_id='faq.fee2')]
        faqs = dict(FAQS, **{'faq.fee2': FAQS['faq.fee']})
        self.assertIsNone(FaqIntents(twice).match('Сургалтын төлбөр хэд вэ?', faqs))

    def test_an_encoder_failure_falls_back_to_the_concept_words(self):
        class Broken:
            def encode(self, texts, prefix):
                raise RuntimeError('no model')
        self.assertEqual(FaqIntents(INTENTS, encoder=Broken()).match('Сургалтын төлбөр хэд вэ?', FAQS)['faq_id'], 'faq.fee')

    def test_nothing_maps_when_off_empty_or_missing(self):
        self.assertIsNone(FaqIntents(INTENTS, enabled=False).match('Сургалтын төлбөр хэд вэ?', FAQS))
        self.assertIsNone(FaqIntents(INTENTS).match('Сургалтын төлбөр хэд вэ?', {}))
        self.assertIsNone(FaqIntents(INTENTS).match('', FAQS))
        self.assertIsNone(FaqIntents(INTENTS).match(None, FAQS))


class ConfigTests(unittest.TestCase):
    def config(self, data):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / 'config').mkdir()
        if data is not None:
            (root / 'config/faq-intents.json').write_text(
                data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return FaqIntents.from_config(root)

    def test_missing_invalid_or_not_switched_on_is_off(self):
        self.assertFalse(self.config(None).enabled)
        self.assertFalse(self.config('not json').enabled)
        self.assertFalse(self.config(dict(enabled=True, intents=[dict(faq_id='x')])).enabled)
        self.assertFalse(self.config(dict(enabled='yes', intents=INTENTS)).enabled)
        on = self.config(dict(enabled=True, threshold=0.9, intents=INTENTS))
        self.assertTrue(on.enabled)
        self.assertEqual(on.threshold, 0.9)

    def test_project_config_keeps_near_questions_off_the_stored_answers(self):
        intents = FaqIntents.from_config(ROOT)
        self.assertTrue(intents.enabled)

        def gated(query):
            return {intent['faq_id'] for intent, _ in intents.gated(query)}
        # Close in meaning, not the same question (11/23 check of every question bank); own wording here.
        self.assertNotIn('faq.admission.annual_tuition.2026', gated('Дотуур байранд амьдрах төлбөр хэд вэ?'))
        self.assertNotIn('faq.campus.facilities', gated('Номын сангаас хэдэн ном зээлүүлж болдог вэ?'))
        self.assertNotIn('faq.campus.facilities', gated('Барилгын тэнхим хэдэн лабораторитой вэ?'))
        self.assertNotIn('faq.cs.program', gated('Компьютерын ухааны тэнхимд одоо хэдэн оюутан байна?'))
        # The wordings the stored answers are for still reach them.
        self.assertIn('faq.campus.cafeteria', gated('Хоолны газар байгаа юу'))
        exemption = gated('Шалгалтгүй элсэх боломж бий юу?')
        self.assertIn('faq.admission.olympiad_exemption.2026_2027', exemption)
        self.assertNotIn('faq.admission.writing_exam.2026', exemption)
        # 12/09 code review #7: a dormitory or canteen fee is not the admission registration fee.
        for query in ('Дотуур байрны хураамж хэд вэ?', 'Байрны хураамж хэдэн төгрөг вэ?', 'Хоолны хураамж хэд вэ?'):
            self.assertNotIn('faq.admission.registration_fee.2026', gated(query))
        for query in ('Элсэлтийн бүртгэлийн хураамж хэд вэ?', 'Бүртгүүлэхэд хураамж хэд вэ?'):
            self.assertIn('faq.admission.registration_fee.2026', gated(query))

    def test_project_config_maps_reworded_questions_to_their_stored_answers(self):
        # 12/21 (board stored-wording): the wordings that missed the stored partnership, department, admission-rule and
        # programme answers.
        intents = FaqIntents.from_config(ROOT)

        def gated(query):
            return {intent['faq_id'] for intent, _ in intents.gated(query)}
        for query, faq_id in (
                ('Sakura-тай хамтарч юу хийдэг юм бэ?', 'faq.sakura'),
                ('Сакура Интернэттэй хамтын ажиллагаа гэж юу вэ?', 'faq.sakura'),
                ('ARC-тай хамтраад ямар хичээл заадаг вэ?', 'faq.arc.courses'),
                ('Тэнхимүүдийн нэрийг хэлээч', 'faq.departments.list'),
                ('Гадаадад дунд сургууль төгссөн бол ямар бичиг өгөх вэ?', 'faq.admission.foreign_school.2026_2027'),
                ('Хоёр дахь сонголт заавал хийх үү?', 'faq.admission.second_choice.2026_2027'),
                ('Элсэх эрхээ найздаа өгч болох уу?', 'faq.admission.transfer_right.2026_2027'),
                ('Гэрээ байгуулахгүй бол юу болох вэ?', 'faq.admission.missed_contract.2026_2027'),
                ('Цахилгааны мэргэжил байдаг уу?', 'faq.admission.programs.2026')):
            with self.subTest(query=query):
                self.assertIn(faq_id, gated(query))
        # A foreign-school graduate's documents are not the Japan study answer; a retake is not the admission steps.
        self.assertNotIn('faq.career.study_in_japan', gated('Гадаадад дунд сургууль төгссөн бол ямар бичиг өгөх вэ?'))
        self.assertNotIn('faq.admission.overview', gated('Давтан суралцах хэрхэн бүртгүүлэх вэ?'))
        # Another question about the same partner or department is not mapped to the stored answer.
        self.assertNotIn('faq.sakura', gated('Sakura-д бүртгүүлж болох уу?'))
        # «Сакура Сайэнс» is the Japan study programme, not the Sakura Internet partnership.
        self.assertNotIn('faq.sakura', gated('Сакура хөтөлбөр гэж юу вэ?'))
        self.assertNotIn('faq.sakura', gated('Sakura Science хөтөлбөр гэж юу вэ?'))
        self.assertNotIn('faq.departments.list', gated('Механик тэнхимийн нэрийг хэн өгсөн бэ?'))
        self.assertNotIn('faq.admission.programs.2026', gated('Цахилгааны мэргэжлийн төлбөр хэд вэ?'))


class OlympiadExemptionConfigTests(unittest.TestCase):
    def test_a_free_week_is_not_an_exemption_from_the_exam(self):
        # 12/21 (wrong news): «Шалгалтын чөлөөт долоо хоног хэзээ вэ?» was answered with the olympiad exemption.
        intents = FaqIntents.from_config(ROOT)
        ids = lambda q: [i['faq_id'] for i, _ in intents.gated(q)]
        self.assertNotIn('faq.admission.olympiad_exemption.2026_2027', ids('Шалгалтын чөлөөт долоо хоног хэзээ вэ?'))
        self.assertIn('faq.admission.olympiad_exemption.2026_2027', ids('Элсэлтийн шалгалтаас чөлөөлөгдөх боломж бий юу?'))


class AdmissionExamPlaceAndTimeTests(unittest.TestCase):
    def test_the_exams_hour_and_place_reach_the_stored_schedule(self):
        # 12/21 (g4-readable): «Элсэлтийн шалгалт хэдэн цагт, хаана болох вэ?» printed a stage card and an olympiad rule.
        intents = FaqIntents.from_config(ROOT)
        ids = lambda q: [i['faq_id'] for i, _ in intents.gated(q)]
        for query in ('Элсэлтийн шалгалт хэдэн цагт, хаана болох вэ?', 'Элсэлтийн шалгалт хаана болох вэ?',
                      'Элсэлтийн шалгалт хэдэн цагт вэ?'):
            with self.subTest(query=query):
                self.assertIn('faq.admission.timeline.2026', ids(query))

    def test_other_hours_and_places_do_not_reach_the_schedule(self):
        intents = FaqIntents.from_config(ROOT)
        ids = lambda q: [i['faq_id'] for i, _ in intents.gated(q)]
        for query in ('Элсэлтийн алба хэдэн цагт нээгдэх вэ?', 'Элсэлтийн шалгалт хэдэн минут үргэлжлэх вэ?',
                      'Сургалтын алба хаана байдаг вэ?', 'Шалгалтын чөлөөт долоо хоног хэзээ вэ?'):
            with self.subTest(query=query):
                self.assertNotIn('faq.admission.timeline.2026', ids(query))


class FollowupFaqConfigTests(unittest.TestCase):
    def test_a_grade_named_with_an_admission_verb_and_a_where_to_hand_in_reach_their_answers(self):
        # 12/21 (g5-followups): «9-р ангиар элсэж болох уу?» and «Материалаа хаана өгөх вэ?» had no stored answer.
        intents = FaqIntents.from_config(ROOT)
        ids = lambda q: [i['faq_id'] for i, _ in intents.gated(q)]
        for query in ('9-р ангиар элсэж болох уу?', '10-р ангиас элсэж болох уу?'):
            with self.subTest(query=query):
                self.assertIn('faq.admission.qualification.2026_2027', ids(query))
        for query in ('Материалаа хаана өгөх вэ?', 'Бичиг баримтаа хаана өгөх вэ?'):
            with self.subTest(query=query):
                self.assertIn('faq.admission.documents', ids(query))

    def test_other_papers_grades_and_scholarship_where_do_not_reach_them(self):
        intents = FaqIntents.from_config(ROOT)
        ids = lambda q: [i['faq_id'] for i, _ in intents.gated(q)]
        for query in ('Хичээлийн материалаа хаана өгөх вэ?', 'Чөлөөний бичиг баримтаа хаана өгөх вэ?',
                      'Тодорхойлолтын материалаа хаана өгөх вэ?'):
            with self.subTest(query=query):
                self.assertNotIn('faq.admission.documents', ids(query))
        # A where-to-apply question is not the scholarship description: it has no place in it.
        self.assertNotIn('faq.career.scholarship', ids('Тэтгэлэг хаана өгөх вэ?'))
        self.assertIn('faq.career.scholarship', ids('Тэтгэлэг байдаг уу?'))
        self.assertNotIn('faq.admission.qualification.2026_2027', ids('Давтлагын ангиар элсэж болох уу?'))


if __name__ == '__main__':
    unittest.main()
