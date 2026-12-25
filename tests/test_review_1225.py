"""12/25 review: the faults found by comparing this system with other schools' and offices' assistants.

Every name is made up, the clock is fixed, no model and no server."""
from datetime import datetime
import unittest

import safety_support
import topic_talk
from answer_types import NEWS_DATE, _told_by_old_news
from latin_query import same_looking
from privacy_filter import hide_mobiles
from question_planner import QuestionPlanner
from reception_tables import ReceptionAnswerPath
from spell_assist import _another_word
from tests.test_dialogue_focus import Talk, tables
from topic_talk import ADMISSION, Gaps, about_term_exams, somebody_else, unclear

FRIDAY = datetime(2026, 12, 25, 10, 0)          # the last day of the term


def path():
    return ReceptionAnswerPath(tables(), enabled=True, complete=True)


def said(query, now=FRIDAY):
    result = path().answer(query, now=now) or {}
    return result.get('answer') or result.get('message') or ''


class SafetyTests(unittest.TestCase):
    def test_being_harmed_gets_its_own_lines(self):
        for text in ('Намайг ангийнхан дээрэлхээд байна', 'namaig zodood baina'):
            with self.subTest(text=text):
                self.assertTrue(safety_support.abuse_question(text))
                self.assertTrue(safety_support.crisis_question(text))
        lines = safety_support.crisis_answer('10-р давхар, 1001 тоот', abuse=True)
        for held in ('102', '107', '108', '1001'):
            self.assertIn(held, lines)

    def test_school_words_are_no_harm(self):
        for text in ('Зодоон гаргавал ямар арга хэмжээ авдаг вэ?', 'Сахилгын шийтгэл гэж юу вэ?', 'Дээрэлхэлтийн эсрэг дүрэм бий юу?',
                     'Намайг бүртгэл хүчинд байгаа юу', 'намайг ирц тасалсан бол дүн хүчинд тооцох уу'):
            with self.subTest(text=text):
                self.assertFalse(safety_support.abuse_question(text))


class AfterTermTests(unittest.TestCase):
    """A calendar that runs out (Azure 2012, Exchange 2022): a weekday after the term is not answered as if lessons went on."""

    def test_the_coming_weekday_is_outside_the_term(self):
        text = said('КУ-2 анги даваа гарагт хэдэн цагт хичээлтэй вэ?')
        self.assertIn('12/28', text)
        self.assertIn('улирлаас гадуур', text)
        self.assertIn('Энэ улирлын хуваариар', text)

    def test_inside_the_term_nothing_is_added(self):
        text = said('КУ-2 анги даваа гарагт хэдэн цагт хичээлтэй вэ?', datetime(2026, 12, 17, 10, 0))
        self.assertIn('08:00', text)
        self.assertNotIn('гадуур', text)

    def test_tomorrow_names_the_day_and_the_term(self):
        text = said('Б.Цэцгэн багш маргааш хичээлтэй юу?')
        for held in ('Маргааш', '12/26', '2026-12-25', '604'):
            self.assertIn(held, text)

    def test_the_school_year_starts_with_the_recorded_term(self):
        self.assertIn('2026-09-07', said('2026-2027 оны хичээлийн жил хэзээ эхлэх вэ?'))
        self.assertNotIn('2026-09-07', said('2027-2028 оны хичээлийн жил хэзээ эхлэх вэ?'))


class ClassListTests(unittest.TestCase):
    def test_letters_alone_list_the_classes_and_every_kind_has_a_reply(self):
        import dataclasses
        from reception_tables import ClassGroup
        held = tables()
        held = dataclasses.replace(held, classes=held.classes + (ClassGroup('КУ-3', '612', '3', 'Компьютерын ухааны тэнхим', 'З.Даваа'),))
        desk = ReceptionAnswerPath(held, enabled=True, complete=True)
        text = desk.answer('КУ ангийн багш хэн бэ?', now=FRIDAY)['answer']
        for one in ('КУ-2', 'Б.Цэцгэн', 'КУ-3', 'З.Даваа'):
            self.assertIn(one, text)
        whole = desk.answer('Сургуульд ямар ангиуд байдаг вэ?', now=FRIDAY)['answer']
        for one in ('КУ-2', 'КУ-3', 'ХИ-1'):
            self.assertIn(one, whole)


class TalkTests(unittest.TestCase):
    def test_that_teacher_in_a_talk_about_a_class_is_the_class_teacher(self):
        talk = Talk()
        talk.say('КУ-2 ангийн хуваарь')
        self.assertIn('604', talk.say('тэр багш хаана суудаг')[1])

    def test_the_teacher_named_before_an_office_is_kept(self):
        talk = Talk()
        talk.say('З.Даваа багш хаана суудаг вэ')
        talk.say('номын сан хэдэн цагт ажилладаг вэ')
        self.assertIn('davaa.z@nmct.edu.mn', talk.say('тэр багшийн имэйл')[1])

    def test_a_term_exam_is_no_question_about_the_teacher(self):
        for text in ('шалгалт хэзээ вэ', 'дүн хэзээ гарах вэ', 'унавал яах вэ', 'физикийн шалгалт хаана болох вэ'):
            with self.subTest(text=text):
                self.assertTrue(about_term_exams(text))
                self.assertFalse(about_term_exams(text, ADMISSION))
                self.assertIsNotNone(Gaps().find(text))
        self.assertFalse(about_term_exams('Элсэлтийн шалгалтын дүн хэзээ гарах вэ?'))

    def test_a_failed_exam_is_a_retake(self):
        import re
        from topic_talk import RETAKE
        for text in ('шалгалтад унаад яах вэ', 'шалгалтад унаад байна', 'шалгалтад унасан'):
            with self.subTest(text=text):
                self.assertIsNotNone(re.search(RETAKE, text))
        self.assertIsNone(re.search(RETAKE, 'хичээлд унаагаар ирж болох уу'))

    def test_another_person_and_crumbs(self):
        self.assertTrue(somebody_else('үгүй, өөр хүн'))
        self.assertFalse(somebody_else('өөр багш Б.Цэцгэн'))
        self.assertTrue(unclear('тэр биш', talk=True))
        self.assertFalse(unclear('имэйл нь', talk=True))


class WordingTests(unittest.TestCase):
    def test_a_job_wish_is_not_a_question_about_a_graduate(self):
        planner = QuestionPlanner(enabled=True)
        self.assertIn('Ажилд орохын тулд', planner._everyday('багшаар ажиллах боломж байна уу') or '')
        self.assertIsNone(planner._everyday('ажиллаж байна уу'))

    def test_the_fee_after_an_advantage_is_the_school_fee(self):
        planner = QuestionPlanner(enabled=True, split_compound=True)
        parts = [part['query'] for part in planner.plan('энд сурснаар ямар давуу талуудтай вэ, төлбөр нь хэд вэ')['parts']]
        self.assertEqual(parts[-1], 'Сургалтын төлбөр хэд вэ?')
        self.assertEqual(planner._everyday('лаборторын өрөөнүүд хэр олон бэ'), 'Хэдэн лабораторитой вэ?')

    def test_a_subject_said_alone_is_asked_by_itself(self):
        for text, before, question in (('тэтгэлэг нь?', 'fee', 'Ямар тэтгэлэг байдаг вэ?'), ('дотуур байр байгаа юу', 'fee', 'Дотуур байр байдаг уу?'),
                                       ('ярилцлага нь?', 'admission', 'Элсэлтийн ярилцлага ямар байдаг вэ?'), ('ярилцлага нь?', None, None)):
            with self.subTest(text=text, before=before):
                self.assertEqual(topic_talk.whole_question(text, before), question)
        discount = 'Сургалтын төлбөрийн хөнгөлөлт: I байр 50%, II байр 30%'
        self.assertTrue(topic_talk.other_subject('дотуур байр байгаа юу', 'Төлбөрийн хөнгөлөлт байдаг уу?', discount))
        self.assertFalse(topic_talk.other_subject('хэдэн хувь вэ', 'Төлбөрийн хөнгөлөлт байдаг уу?', discount))

    def test_a_paper_and_a_job_go_to_the_office(self):
        planner = QuestionPlanner(enabled=True, split_compound=True)
        self.assertEqual(planner.plan('Дүнгийн хуулга яаж авах вэ?')['parts'][0]['query'], 'Дүнгийн хуулга хаанаас авах вэ?')
        self.assertEqual(planner.plan('Дүнгийн хуулга авмаар байна')['parts'][0]['query'], 'Дүнгийн хуулга хаанаас авах вэ?')
        self.assertNotIn('хаанаас', planner.plan('Дипломын ажлаа яаж бичих вэ?')['parts'][0]['query'])
        self.assertEqual(planner._everyday('Ажлын байр байна уу?'), 'Сургуульд одоо нээлттэй ажлын байр байна уу?')

    def test_look_alike_letters(self):
        self.assertEqual(same_looking('КU-4'), 'КУ-4')
        self.assertEqual(same_looking('МИ-З'), 'МИ-3')
        self.assertEqual(same_looking('EJU шалгалт'), 'EJU шалгалт')

    def test_a_slip_is_not_another_word(self):
        self.assertTrue(_another_word('визийн', 'вэбийн'))
        self.assertFalse(_another_word('номинсан', 'номын'))

    def test_a_programme_is_no_payment(self):
        from source_fields import ambiguity
        self.assertNotIn('Аль төлбөрийг', str(ambiguity('Гүүр хөтөлбөрт яаж хамрагдах вэ?', []) or ''))
        self.assertIn('Аль төлбөрийг', str(ambiguity('Төлбөрөө яаж төлөх вэ?', []) or ''))


class PrivacyTests(unittest.TestCase):
    def test_every_way_a_mobile_is_written(self):
        for text in ('(976) 9900-0000', '99.00.00.00', '+976 99000000', 'Утас: 7577-7799, 9900-0000'):
            with self.subTest(text=text):
                shown = hide_mobiles(text)
                self.assertNotRegex(shown.replace('.', '').replace('-', '').replace(' ', ''), '99000000')
        self.assertEqual(hide_mobiles('+976 75777799'), '+976 75777799')
        self.assertEqual(hide_mobiles('8,280,000 төгрөг'), '8,280,000 төгрөг')


class WaitingQuestionTests(unittest.TestCase):
    def test_turning_the_list_off_deletes_expired_rows_too(self):
        import sqlite3
        import tempfile
        from contextlib import closing
        from pathlib import Path
        from question_log import QuestionLog
        with tempfile.TemporaryDirectory() as folder:
            log = QuestionLog(Path(folder) / 'log.sqlite', enabled=True, review_queue=True)
            with closing(log._connect()) as connection, connection:
                names = [row[1] for row in connection.execute('PRAGMA table_info(review_queue)')]
                row = dict(key='k', asked_week='2020-W01', question='хуучин асуулт', masked=0, outcome='not_found', flagged_by_visitor=0)
                held = [name for name in names if name in row]
                connection.execute('INSERT INTO review_queue (' + ','.join(held) + ') VALUES (' + ','.join('?' * len(held)) + ')',
                                   [row[name] for name in held])
            self.assertEqual(log.review_rows(), [])
            log.forget_all_review()
            self.assertEqual(log.review_count(), 0)


class OldNewsTests(unittest.TestCase):
    def test_a_month_and_day_of_an_old_item_is_past(self):
        self.assertTrue(_told_by_old_news('Аялал 9-р сарын 18-нд болно.', '\n' + NEWS_DATE % (2026, 9, 11)))
        self.assertFalse(_told_by_old_news('Аялал 9-р сарын 18-нд болно.', ''))


if __name__ == '__main__':
    unittest.main()
