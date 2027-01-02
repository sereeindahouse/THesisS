"""Short questions that mean the subject of the talk, and matters no text of the school speaks of (2026-12-24)."""
import http.client
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from chat_server import make_server
from clarification_context import ClarificationContext
from dialogue_focus import DialogueFocus
from question_planner import QuestionPlanner
from reception_tables import ReceptionAnswerPath
from tests.test_chat_server import FakeQuestionLog, FakeRAG, FakeTeachers, FakeVoice, ROOT
from tests.test_dialogue_focus import tables
from topic_talk import (ADMISSION, CANTEEN, CLUB, DISCOUNT, DORMITORY, EXAM_QUESTION, FEE, FEE_QUESTION, Gaps, OLYMPIAD, PAPER,
                        SCHOLARSHIP, SCHOLARSHIP_HOW, SECOND_COURSE, STUDY, stands_alone, texts_of, topic_of, unclear, whole_question)


class SubjectTests(unittest.TestCase):
    def test_the_subject_stays_until_another_is_named(self):
        talk, before = [], None
        for said in ('элсэлтийн бүртгэл хэзээ вэ', 'төлбөр нь хэд вэ', 'имэйл нь', 'олимпиадад түрүүлсэн бол', 'дотуур байр бий юу',
                     'төлбөр нь хэд вэ', 'дахин шалгалт өгөх үү'):
            before = topic_of(said, before)
            talk.append(before)
        self.assertEqual(talk, [ADMISSION, ADMISSION, ADMISSION, OLYMPIAD, DORMITORY, DORMITORY, STUDY])

    def test_a_short_question_means_the_subject(self):
        for topic, said, meant in (
                (None, 'бүртгэл хэзээ эхлэх вэ?', 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'), (ADMISSION, 'шалгалт нь юу вэ', EXAM_QUESTION),
                (ADMISSION, '10-р анги төгссөн бол болох уу', SECOND_COURSE), (None, '2-р курст шилжиж орж болох уу', SECOND_COURSE),
                (OLYMPIAD, 'хэдэн хувь', DISCOUNT), (SCHOLARSHIP, 'яаж авах вэ', SCHOLARSHIP_HOW),
                (CANTEEN, 'үдийн цайны цаг хэзээ', 'Үдийн цайны цаг хэзээ вэ?'), (ADMISSION, 'төлбөр нь хэд вэ', FEE_QUESTION),
                (ADMISSION, 'хэзээ бүртгүүлэх вэ', 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'), (ADMISSION, 'байр байгаа юу', 'Дотуур байр байдаг уу?'),
                (FEE, 'хэнтэй уулзах вэ', 'Сургалтын төлбөрийн талаар хэнд хандах вэ?'),
                (SCHOLARSHIP, 'хэнд хандах вэ', 'Тэтгэлгийн талаар хэнд хандах вэ?'), (CLUB, 'хэн хариуцдаг вэ', 'Клубийн талаар хэнд хандах вэ?'),
                (CLUB, 'манай сургууль оролцдог уу', 'Сургууль дээр ямар клуб байдаг вэ?'), (None, 'харин дэд захирал', 'Дэд захирал хэн бэ?'),
                (None, 'танай сургуульд сурмаар байна', 'Сургуульд яаж элсэх вэ?'), (None, 'би оюутан болох гэсэн юм', 'Сургуульд яаж элсэх вэ?'),
                (None, 'Оюутан болохын тулд яах вэ?', 'Сургуульд яаж элсэх вэ?'),
                (FEE, 'инженерийн ангид', FEE_QUESTION), (None, 'амралт хэзээ', 'Улирал хэзээ дуусах вэ?'),
                (None, 'химийн инженерийн анги ямар вэ', 'Химийн инженерийн тэнхимийн талаар танилцуулна уу.')):
            with self.subTest(said=said, topic=topic):
                self.assertEqual(whole_question(said, topic), meant)
        both = whole_question('компьютер болон барилгын ялгаа')
        self.assertIn('Компьютерын', both)
        self.assertIn('Барилгын', both)
        self.assertEqual(both.count('?'), 2)          # two questions, so both programmes are answered

    def test_who_to_see_about_the_fee_inside_an_admission_talk(self):
        asked = 'Сургалтын төлбөр хувааж төлж болох уу'
        self.assertEqual(whole_question('хэнтэй уулзах вэ', ADMISSION, asked), 'Сургалтын төлбөрийн талаар хэнд хандах вэ?')
        self.assertEqual(whole_question('хэнтэй уулзах вэ', ADMISSION, 'Элсэлтийн шалгалт хэзээ болдог вэ?'), 'Элсэлтийн талаар хэнд хандах вэ?')

    def test_a_stored_question_is_not_about_the_thing_before(self):
        # 12/26, seen on the live page: the majors asked after the fee were answered with the fee.
        fee, library, programme = 'Сургалтын төлбөр хэд вэ?', 'Номын сан хаана байдаг вэ?', 'Механик инженерийн тэнхимийн талаар танилцуулна уу.'
        for said, topic, before in (('Ямар ямар мэргэжлээр сургадаг вэ?', FEE, fee), ('Ямар ямар мэргэжлээр сургадаг вэ?', None, programme),
                                    ('Сургалтын онцлог нь юу вэ', None, library), ('Танай имэйл хаяг юу вэ?', None, library),
                                    ('Ямар бичиг баримт хэрэгтэй вэ?', FEE, fee), ('Оюутны холбоо гэж юу вэ?', FEE, fee), ('Дугуйланд яаж орох вэ?', SCHOLARSHIP, 'Тэтгэлэг')):
            with self.subTest(said=said, before=before):
                self.assertTrue(stands_alone(said, topic, before))
        for said, topic, before in (('Онцлог нь юу вэ?', None, programme), ('Имэйл хаяг юу вэ?', None, library), ('тэнд юу сурах вэ', None, programme),
                                    ('Ямар бичиг баримт хэрэгтэй вэ?', SCHOLARSHIP, 'Монбүшёо тэтгэлэг'), ('Төгсөөд хаана ажиллах вэ?', None, programme)):
            with self.subTest(said=said, before=before):
                self.assertFalse(stands_alone(said, topic, before))

    def test_where_graduates_work_is_not_where_the_department_is(self):
        talk = DialogueFocus(QuestionPlanner.from_config(ROOT, ReceptionAnswerPath(tables(), enabled=True, complete=True)), tables())
        department = tables().staff[0].department
        read = talk.resolve('төгсөөд хаана ажиллах вэ', dict(main='dept', dept=department))
        self.assertNotIn('хаана байдаг', (read or {}).get('question', ''))

    def test_other_questions_are_left_as_asked(self):
        for topic, said in ((None, 'хэдэн хувь'), (None, 'шалгалт нь юу вэ'), (DORMITORY, 'төлбөр нь хэд вэ'), (STUDY, 'төлбөртэй юу'),
                            (None, 'төлбөрөө хаана төлөх вэ'), (None, 'химийн багш нар хэн бэ'), (None, 'химийн лаборатори хаана вэ'),
                            (None, 'КУ-2 анги ямар вэ'), (None, ''),
                            (None, 'химийн инженерээр сурах гэсэн юм'), (None, 'Японд сурах боломж бий юу')):
            with self.subTest(said=said, topic=topic):
                self.assertIsNone(whole_question(said, topic))

    def test_a_crumb_says_nothing_by_itself(self):
        self.assertTrue(unclear('Цаг?') and unclear('дараа нь') and unclear('үнэ'))
        self.assertFalse(unclear('төлбөр') or unclear('номын сан') or unclear('КУ-2'))


class GapTests(unittest.TestCase):
    def setUp(self):
        self.gaps = Gaps(tables=tables())

    def test_a_matter_with_no_text_is_not_found_and_has_an_office(self):
        for topic, said, office in ((None, 'дахин шалгалт өгөх төлбөр хэд вэ', 'шалгалт'), (None, 'F авбал яах вэ', 'шалгалт'),
                                    (None, 'ангиа солих гэсэн юм', 'чөлөө авах'), (None, 'сургуулиас гарах бол', 'чөлөө авах'),
                                    (None, 'ном хэд хоног авч болдог вэ', 'номын сан'), (STUDY, 'төлбөртэй юу', 'төлбөр'),
                                    (PAPER, 'төлбөр нь хэд вэ', 'төлбөр'), (CLUB, 'яаж элсэх вэ', 'клуб')):
            with self.subTest(said=said):
                self.assertEqual(self.gaps.find(said, topic)['hint'], office)

    def test_what_the_data_holds_is_searched(self):
        for topic, said in ((None, 'номын сан хаана вэ'), (ADMISSION, 'шалгалт хэзээ вэ'), (None, 'элсэлтийн шалгалт хэзээ болдог вэ'),
                            (ADMISSION, 'төлбөр нь хэд вэ'), (None, 'яаж элсэх вэ'), (None, 'КУ-2 ангийн хуваарь'), (None, 'захирал хэн бэ')):
            with self.subTest(said=said):
                self.assertIsNone(self.gaps.find(said, topic))

    def test_a_new_text_of_the_school_switches_the_rule_off(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'texts.db'
            connection = sqlite3.connect(path)
            connection.execute('CREATE TABLE pages (body TEXT, size INTEGER)')
            connection.execute('INSERT INTO pages VALUES (?, 1)', ('Дахин шалгалтыг улирлын эцэст авна. (зохиомол)',))
            connection.commit()
            connection.close()
            gaps = Gaps(texts_of(path), tables())
        self.assertIsNone(gaps.find('дахин шалгалт хэзээ вэ'))
        self.assertIsNotNone(gaps.find('жилийн чөлөө авъя'))

    def test_a_post_or_class_the_tables_do_not_have(self):
        self.assertIn('дэд захирал', self.gaps.find('дэд захирал хэн бэ')['message'])
        for said in ('ХУ-1', 'КУ-7 ангийн хуваарь'):
            self.assertIn('хуваарьт алга', self.gaps.find(said)['message'])


class TalkServer(unittest.TestCase):
    """One server for a class of tests: starting it takes seconds, and only its fakes change between tests."""
    @classmethod
    def setUpClass(cls):
        cls.rag = FakeRAG()
        cls.rag.reception, cls.rag.reception_clock = ReceptionAnswerPath(tables(), enabled=True, complete=True), None
        cls.server = make_server(port=0, project_root=ROOT, voice_service=FakeVoice(), rag_service=cls.rag,
                                 teacher_service=FakeTeachers(), question_log_service=FakeQuestionLog())
        thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(lambda: (cls.server.shutdown(), cls.server.server_close(), thread.join(5)))

    def setUp(self):
        self.rag.asked.clear()
        self.rag.__dict__.pop('names_stored_answer', None)

    def ask(self, query, **more):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_address[1], timeout=20)
        try:
            connection.request('POST', '/api/route', json.dumps(dict(query=query, **more)).encode(), {'Content-Type': 'application/json'})
            return json.loads(connection.getresponse().read())
        finally:
            connection.close()


class ServerTests(TalkServer):
    def test_a_firm_that_asks_whom_to_contact_is_read_whole(self):
        """«Манай компани … авах сонирхолтой байна. Хэнтэй холбогдох вэ?»: its last words alone got the school's phone (1/2)."""
        reply = self.ask('Сайн байна уу. Манай компани танай оюутнуудаас дадлагажигч авах сонирхолтой байна. Хэнтэй холбогдох вэ?')
        self.assertIn(reply['reason_code'], ('not_recorded', 'referral_office'))

    def test_one_question_with_two_choices_is_not_split(self):
        """«Улсын сургууль уу, хувийн уу?»: its second half alone got a soil mechanics olympiad (1/2)."""
        reply = self.ask('Улсын сургууль уу, хувийн уу?')
        self.assertEqual(reply['reason_code'], 'not_recorded')
        self.assertFalse(reply.get('parts'))

    def test_the_subject_travels_with_the_page(self):
        first = self.ask('Олимпиадад хэн орох вэ?')
        self.assertEqual(first['focus']['topic'], OLYMPIAD)
        second = self.ask('хэдэн хувь', focus=first['focus'], context_query=first['context_query'])
        self.assertIn(DISCOUNT, self.rag.asked)
        self.assertEqual(second['query'], 'хэдэн хувь')

    def test_a_stored_question_after_another_is_asked_as_typed(self):
        self.rag.names_stored_answer = lambda database, query: 'мэргэжлээр' in query
        second = self.ask('Ямар ямар мэргэжлээр сургадаг вэ?', context_query='Сургалтын төлбөр хэд вэ?')
        self.assertEqual(self.rag.asked[-1], 'Ямар ямар мэргэжлээр сургадаг вэ?')
        self.assertNotIn('followup', second.get('question_plan') or {})
        # Longer than a follow-up, and the thing before is put in front of it all the same (12/30).
        self.rag.names_stored_answer = lambda database, query: True
        self.ask('Танай төгсөгчид төгсөөд голдуу яадаг юм бэ', context_query='Япон руу бүх хүүхдэдээ явуулдаг уу')
        self.assertEqual(self.rag.asked[-1], 'Танай төгсөгчид төгсөөд голдуу яадаг юм бэ')
        self.assertTrue(stands_alone('Холбоо барих утас хэд вэ', None, 'Сургалтын төлбөр хэд вэ?', owner=False))
        self.assertTrue(stands_alone('Сургалт нь юугаараа онцлог вэ', None, 'Сургалтын төлбөр хэд вэ?'))
        self.assertFalse(stands_alone('Холбоо барих утас хэд вэ', None, 'Санхүүгийн алба хаана байдаг вэ?'))
        # The same between the parts of one message.
        self.rag.wording_of = lambda database, query: {'faq.help'} if query.startswith('Сургуулийн дэмжлэг') else frozenset()
        self.addCleanup(self.rag.__dict__.pop, 'wording_of', None)
        self.ask('Дэвшин суралцах үед хүүхдүүдэд сургууль ямар оролцоотой вэ, Сургуулийн дэмжлэг байгаа болов уу')
        self.assertIn('Сургуулийн дэмжлэг байгаа болов уу?', self.rag.asked)
        self.rag.wording_of = lambda database, query: frozenset()
        self.rag.asked.clear()
        self.ask('Дэвшин суралцах үед хүүхдүүдэд сургууль ямар оролцоотой вэ, Сургуулийн дэмжлэг байгаа болов уу')
        self.assertNotIn('Сургуулийн дэмжлэг байгаа болов уу?', self.rag.asked)
        # After the school's own address, the hours asked are the school's.
        self.ask('Хэдэн цагт ажилладаг вэ?', context_query='Танай имэйл хаяг юу вэ?')
        self.assertNotIn('имэйл', ' '.join(self.rag.asked[-1:]))
        # One that no stored answer knows is still read with the thing before it.
        self.rag.names_stored_answer = lambda database, query: False
        self.ask('Ямар ямар мэргэжлээр сургадаг вэ?', context_query='Сургалтын төлбөр хэд вэ?')
        self.assertIn('Сургалтын төлбөр', self.rag.asked[-1])

    def test_a_department_s_introduction_keeps_the_department(self):
        first = self.ask('химийн инженерийн анги ямар вэ')
        self.assertIn('Химийн инженерийн тэнхимийн талаар танилцуулна уу.', self.rag.asked)
        self.assertEqual(first['focus']['dept'], 'Химийн инженерийн тэнхим')

    def test_no_look_alike_answer_for_a_matter_without_data(self):
        reply = self.ask('дахин шалгалт өгөх төлбөр хэд вэ')
        self.assertEqual((reply['answer'], reply['reason_code'], reply['query']), (None, 'not_recorded', 'дахин шалгалт өгөх төлбөр хэд вэ'))
        self.assertIn('олдсонгүй', reply['message'])
        self.assertEqual(self.rag.asked, [])
        self.assertEqual(self.ask('цаг')['reason_code'], 'no_words')


class RememberTests(TalkServer):
    """Follow-ups that got a sure answer about something else (12/26). Made-up names and answers."""
    def talk(self, answers, *turns):
        """The replies of one talk as the page sends it; ``answers``: {part of the question: the stored answer}."""
        from unittest.mock import patch
        route, replies, ids, last = self.rag.route, [], [], None

        def stored(database, query, **options):
            table = self.rag.reception.answer(query)
            if (table or {}).get('answer'):
                return dict(route(database, query, **options), **table)
            found = next((answer for part, answer in answers.items() if part in query), None)
            if found == '':
                return dict(route(database, query, **options), answer=None, message='Мэдээлэл олдсонгүй.', reason_code='website_no_evidence')
            return dict(route(database, query, **options), **(dict(answer=found, reason_code='official_website_stored_answer') if found else {}))
        with patch.object(self.rag, 'route', stored):
            for said in turns:
                more = dict(context_query=last['context_query'], focus=last['focus'], talk=ids) if last else {}
                last = self.ask(said, **more)
                ids = ids + [last['turn_id']]
                replies.append(last)
        return replies

    def test_every_year_is_about_the_fee_just_said(self):
        reply = self.talk({'төлбөр': 'Төлбөрийн мэдээлэл:\n• Сургалтын төлбөр жилд 1,000 төгрөг.\n• Хөнгөлөлт бий.'},
                          'сургалтын төлбөр хэд вэ', 'жил болгон тийм үү тэр')[1]
        self.assertEqual((reply['reason_code'], reply['answer']), ('talk_answer', 'Сургалтын төлбөр жилд 1,000 төгрөг.'))

    def test_the_picked_one_is_the_subject(self):
        replies = self.talk({'мэргэжл': 'Мэргэжлүүд:\n• Компьютерийн ухаан\n• Химийн инженер\n• Бусад'},
                            'Ямар мэргэжлүүд байдаг вэ', '2 дахь нь юу вэ', 'тэнхмийн эрхлэгч нь хэн бэ', 'өрөө нь хаана бн')
        self.assertIn('Химийн инженер', replies[1]['answer'])
        self.assertIn('В.Болорхон', replies[2]['answer'])
        self.assertIn('306', replies[3]['answer'])

    def test_what_is_not_published_of_a_person(self):
        replies = self.talk({'зэрэг': 'Сургууль зохиомол зэрэг олгоно.'}, 'захирал нь нэр', 'ямар зэрэг цолтой вэ')
        self.assertIn('Е.Номхон', replies[0]['answer'])
        self.assertEqual((replies[1]['reason_code'], replies[1]['answer']), ('person_not_recorded', None))
        self.assertIn('Е.Номхон', replies[1]['message'])
        # The degree the school gives is still answered.
        self.assertNotEqual(self.ask('Оюутан төгсөөд ямар зэрэг авах вэ', **{key: replies[0][key] for key in ('context_query', 'focus')})['reason_code'], 'person_not_recorded')

    def test_the_dormitory_s_fee_is_not_the_tuition(self):
        reply = self.talk({'байр': '', 'төлбөр': 'Сургалтын төлбөр жилд 1,000 төгрөг.'}, 'дотуур байр байдаг уу', 'түүний сарын төлбөр хэд вэ')[1]
        self.assertFalse(reply.get('answer'))
        self.assertNotIn('1,000', reply.get('message') or '')

    def test_the_same_programme_as_the_other_school(self):
        self.assertEqual(whole_question('Ижил хөтөлбөртэй юу', None, 'Шинэ монгол сургуулиас юугаараа ялгаатай вэ'),
                         'Шинэ Монгол сургуультай ижил хөтөлбөртэй юу?')
        self.assertIsNone(whole_question('Ижил хөтөлбөртэй юу', None, 'Номын сан хаана байдаг вэ'))

    def test_a_wrong_mark_is_no_question_about_entrance_papers(self):
        reply = self.talk({'дүнгээ': 'Дүнгээ өөрөө харна.'}, 'дүнгээ хаанаас харах вэ', 'буруу байвал яах вэ')[1]
        self.assertEqual(reply['reason_code'], 'not_recorded')


class ThanksTests(TalkServer):
    def test_thanks_and_a_post_are_not_read_with_the_question_before(self):
        from unittest.mock import patch
        help_ = dict(answer=None, reason_code='conversation_help', message='Зүгээр ээ!', route='D')
        route, seen = self.rag.route, []
        def thanks(database, query, **options):
            seen.append(query)
            return dict(route(database, query, **options), **(help_ if query.endswith('баярлалаа') else {}))
        with patch.object(self.rag, 'route', thanks):
            reply = self.ask('за баярлалаа', context_query='Сургалтын төлбөр хэд вэ?')
        self.assertEqual(reply['reason_code'], 'conversation_help')
        self.assertFalse([one for one in seen if 'төлбөр' in one])             # the fee is not asked again


class OrderTests(unittest.TestCase):
    def test_an_offered_option_by_its_place(self):
        result = dict(query='Платформтой хамтын ажиллагаа хэзээ эхэлсэн бэ?', route='D', answer=None, package_id='p', rag={'corpus_id': 'c'},
                      suggestions=[], clarification=dict(kind='missing_cooperation_entity', options=[
                          dict(question='Sakura Internet', entity='Sakura Internet'), dict(question='ARC', entity='ARC')]))
        for said, partner in (('эхнийх нь', 'Sakura Internet'), ('2 дахь', 'ARC'), ('гурав дахь', None)):
            context = ClarificationContext()
            read = context.resolve(context.issue(result), said, allow_draft=False, package_id='p', corpus_id='c')
            self.assertEqual(read['applied'], partner is not None)
            if partner:
                self.assertTrue(read['resolved_query'].endswith(partner))


class MemoryTests(unittest.TestCase):
    def test_only_a_known_subject_is_taken_from_the_page(self):
        path = ReceptionAnswerPath(tables(), enabled=True, complete=True)
        memory = DialogueFocus(QuestionPlanner(enabled=True), path.tables)
        self.assertEqual(memory.checked({'topic': ADMISSION}), {'topic': ADMISSION})
        self.assertEqual(memory.checked({'topic': '<b>'}), {})


class ReviewFindings1224(unittest.TestCase):
    """Code review 12/24: words and numbers that only look like a class code; rooms that look like a debt."""

    def test_a_word_and_a_number_are_no_class_code(self):
        gaps = Gaps((), tables())
        for text in ('Химийн анги нь 4 жил үү', 'Компьютерын ангид ээ 2 ээлжтэй юу', 'би 9 анги төгссөн'):
            with self.subTest(text=text):
                self.assertIsNone(gaps.find(text))
        self.assertIn('КУ-9', gaps.find('КУ-9 ангийн хуваарь')['message'])

    def test_a_course_has_several_classes(self):
        from dataclasses import replace
        from reception_tables import ClassGroup
        made = tables()
        gaps = Gaps((), replace(made, classes=made.classes + (ClassGroup('ХИ-2', '501', '2', 'Химийн инженерийн тэнхим', 'Д.Цэцгэн'),)))
        found = gaps.find('2-р курс өнөөдөр хичээлтэй юу')
        self.assertEqual(found['reason'], 'reception_which_class')
        self.assertIn('КУ-2, ХИ-2', found['message'])
        self.assertIsNone(gaps.find('1-р курс өнөөдөр хичээлтэй юу'))           # one class only: nothing to ask back
        self.assertIsNone(gaps.find('2-р курст ямар хичээл үздэг вэ'))

    def test_the_hours_are_the_schools_not_the_addresss(self):
        planner = QuestionPlanner(enabled=True, split_compound=True)
        parts = [part['query'] for part in planner.plan('Сургуулийн хаяг хаана вэ, хэдэн цагт ажилладаг вэ?')['parts']]
        self.assertEqual(parts, ['Сургуулийн хаяг хаана вэ?', 'Сургуулийн хэдэн цагт ажилладаг вэ?'])

    def test_a_room_is_no_private_debt(self):
        from question_router import personal_record_request
        for text in ('А.Сарнай өрөө нь хэд вэ', 'Түүний өрөө хэд вэ', 'Оюутны зөвлөлийн өрөө хэд вэ', 'Надад номын сангийн өрөө хэлээч'):
            with self.subTest(text=text):
                self.assertFalse(personal_record_request(text))
        for text in ('Миний өр хэд вэ?', 'Миний төлбөрийн үлдэгдэл хэд вэ?', 'Түүний төлбөр хэд вэ?'):
            with self.subTest(text=text):
                self.assertTrue(personal_record_request(text))


class RealTalks1227(unittest.TestCase):
    """12/27: follow-ups five testers typed in long conversations, and the question each one means."""

    def test_the_follow_up_means(self):
        japan = 'Японд сурах боломж байгаа юу?'
        for said, topic, before, meant in (
                ('ямар хичээлээр', ADMISSION, 'элсэлтийн шалгалт байдаг юм уу', EXAM_QUESTION),
                ('хэзээнээс', ADMISSION, 'хэрхэн бүртгүүлэх вэ', 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'),
                ('хэн хариуцдаг юм', CLUB, None, 'Клубийн талаар хэнд хандах вэ?'),
                ('олимпиадад орсон бол', FEE, None, DISCOUNT),
                ('тэгээд 2 дахь байрных нь', FEE, None, 'Олимпиадын хөнгөлөлттэй бол хэдэн төгрөг төлөх вэ?'),
                ('үнэтэй юмаа', FEE, None, 'Сургалтын төлбөрийн хөнгөлөлт байдаг уу?'),
                ('тэгээд хэддүгээр курсээс', None, japan, 'Япон руу хэддүгээр курсээс явдаг вэ?'),
                ('тэгээд 9 анги төгссөн хүн шууд явчихдаг юм уу', None, japan, 'Япон руу хэддүгээр курсээс явдаг вэ?'),
                ('мөнгө нь хэд вэ явахад', None, japan, 'Японы их сургуульд дэвшин суралцах төлбөр хэд вэ?'),
                ('хэд хүртэл', None, 'хичээл хэдэд эхэлдэг вэ', 'Хичээл хэдэн цагт тардаг вэ?'),
                ('КУ 1-р курс юм', None, 'ангийн багштай нь холбогдмоор байна', 'КУ-1 ангийн багш хэн бэ?')):
            with self.subTest(said=said, before=before):
                self.assertEqual(whole_question(said, topic, before), meant)

    def test_after_the_answer_was_read(self):
        for said, topic, before, meant in (
                ('ууу үнтэймаа', FEE, None, 'Сургалтын төлбөрийн хөнгөлөлт байдаг уу?'),
                ('аан бусад мэргэжилтэй адилхан уу', FEE, None, 'Бүх мэргэжлийн сургалтын төлбөр адилхан уу?'),
                ('хэдэн хүн тэнцсэн юм бэ', SCHOLARSHIP, None, 'Монбүшёо тэтгэлэгт хэдэн оюутан хамрагдсан бэ?'),
                ('цагаа биш спорт', CLUB, None, 'Спортын ямар клуб байдаг вэ?'),
                ('элссэн бол япон руу заавал явах уу', None, None, 'Япон руу бүх хүүхдээ явуулдаг уу?'),
                ('тэгээд одоо хэдэн настай гэсэн үг вэ', None, 'сургууль хэзээ байгуулагдсан бэ', 'Сургууль хэдэн жилийн түүхтэй вэ?')):
            with self.subTest(said=said):
                self.assertEqual(whole_question(said, topic, before), meant)
        self.assertIsNone(whole_question('хэдэн настай вэ', None, 'захирал хэн бэ'))
        self.assertIsNone(whole_question('япон хэл хэдэн жил үздэг вэ', None, None))

    def test_the_same_words_without_that_talk(self):
        for said, topic, before in (('хэзээнээс', None, None), ('хэд хүртэл', None, 'номын сан хаана вэ'), ('КУ 1-р курс юм', None, 'төлбөр хэд вэ'),
                                    ('мөнгө нь хэд вэ явахад', None, 'номын сан хаана вэ'), ('ямар хичээлээр', None, None)):
            with self.subTest(said=said):
                self.assertIsNone(whole_question(said, topic, before))

    def test_whole_questions_in_everyday_words(self):
        for said, meant in (('нягтлан бодогч анги бий юу', 'Эмч, нягтлан, хуульч, архитектур зэрэг мэргэжлээр сургадаг уу?'),
                            ('маргааш очиж үзэж болох уу', 'Сургуультай танилцаж болох уу?'),
                            ('тэгвэл хэдэн цагт очиж болох вэ', 'Сургуулийн ерөнхий ажлын цаг хэд вэ?'),
                            ('хоол нь ямар вэ', 'Сургууль дээр гуанз бий юу?'),
                            ('та нарт хөдөлгөөний багш байдаг уу', 'Биеийн тамирын багш нар хэн бэ?'),
                            ('цэргийн алба яах вэ суралцаж байх хугацаанд', 'Оюутан цэрэгт хамрагддаг уу?')):
            with self.subTest(said=said):
                self.assertEqual(whole_question(said, None), meant)

    def test_not_published_is_said_at_once(self):
        gaps = Gaps()
        for said in ('нэг кредит нь хэдэн төгрөг вэ', 'хэзээнээс хойш захирал хийж байгаа юм', 'өөр сургуульд шилжиж болох уу', 'дунд шалгалт нь хэзээ вэ'):
            with self.subTest(said=said):
                self.assertIn('олдсонгүй', gaps.find(said)['message'])
        for said in ('1 кредит хэдэн цаг вэ', 'элсэлтийн шалгалт хэзээ вэ', 'төгсөхөд хэдэн кредит хэрэгтэй вэ'):
            with self.subTest(said=said):
                self.assertIsNone(gaps.find(said))


class SecondVisitors1227(unittest.TestCase):
    """12/27: what five further testers typed; the question each follow-up means, and what stays a question of its own."""

    def test_the_follow_up_means(self):
        japan = 'Японд дадлагад явдаг уу?'
        for said, topic, before, meant in (
                ('ямар шалгалт', ADMISSION, None, EXAM_QUESTION), ('сагс тоглодог уу', None, None, 'Сургууль дээр ямар клуб байдаг вэ?'),
                ('тэр клубт 1 курс орж болох уу', CLUB, None, 'Клубт яаж элсэх вэ?'), ('аан хэзээ', CLUB, None, 'Клубт яаж элсэх вэ?'),
                ('тэгвэл барилгынхтай харьцуулаад хэл дээ', FEE, None, 'Бүх мэргэжлийн сургалтын төлбөр адилхан уу?'),
                ('N3 шаардах уу', None, japan, 'Япон явахад япон хэлний ямар түвшин хэрэгтэй вэ?'),
                ('цалин нь хэд орчим', None, japan, 'Японд дадлага хийвэл цалин өгдөг үү?'),
                ('хэдэн оюутантай вэ', None, None, None), ('N3 шаардах уу', None, 'Төлбөр хэд вэ?', None),
                ('цалин нь хэд орчим', None, 'Төлбөр хэд вэ?', None), ('хэзээ', None, None, None)):
            with self.subTest(said=said, before=before):
                self.assertEqual(whole_question(said, topic, before), meant)

    def test_the_talk_is_wider_than_the_question_before(self):
        self.assertEqual(whole_question('хэдэн хоног', None, 'цалин өгдөг уу', talk='япон руу дадлагаар явж болох уу'), 'Дадлага хэдэн хоног үргэлжилдэг вэ?')

    def test_how_one_goes_to_japan_follows_the_talk(self):
        # After «Япон руу бүх хүүхдээ явуулдаг уу» the office answers short programmes; the reply was the terms of further study.
        for before, asked in (('Япон руу бүх хүүхдэдээ явуулдаг уу', 'Япон руу яаж явдаг вэ?'),
                              ('Япон руу дадлагаар явдаг уу', 'Японд дадлагад яаж хамрагдах вэ?'),
                              ('Японд дэвшин суралцаж болох уу', 'Японд дэвшин суралцахад ямар шаардлага тавьдаг вэ?')):
            self.assertEqual(whole_question('яаж явах вэ', None, before), asked, before)

    def test_a_floor_of_nothing_is_asked_back(self):
        self.assertTrue(unclear('Хэддүгээр курсээс үздэг вэ'))
        # «би ажлын ярилцлагад ирсэн. Хэдэн давхарт гарах вэ?» got the floor of the Hub Center.
        self.assertTrue(unclear('Хэдэн давхарт гарах вэ?'))
        self.assertFalse(unclear('хэдэн давхарт вэ', talk=True))
        self.assertFalse(unclear('номын сан хэдэн давхарт вэ'))

    def test_a_code_unlike_any_class(self):
        gaps = Gaps((), tables())
        self.assertIn('C-22 гэсэн анги хуваарьт алга', gaps.find('C-22 ийн хуваарийг хаанаас харах вэ')['message'])
        for other in ('N-2 ангийн япон хэл', 'В-6 өрөөний хуваарь'):
            self.assertNotIn('гэсэн анги', str(gaps.find(other)), other)

    def test_what_the_school_has_not_published(self):
        gaps = Gaps((), None)
        self.assertIsNone(gaps.find('Өөр сургуулиас шилжиж ирж болох уу?'))        # coming here, which the rules speak of
        for asked, hint in (('ном авч болох уу', 'номын сан'), ('энэ улирлын дүн хэзээ гарах вэ', 'дүн'), ('Намрын улирлын дүн нь гарсан уу', 'дүн'), ('улирлын дүнг хаанаас харах вэ', 'дүн'), ('Улсын сургууль уу, хувийн уу?', 'сургуулийн өмч'), ('Хувийн сургууль уу?', 'сургуулийн өмч'), ('Манай компани оюутан дадлагаар авч болох уу?', 'дадлага'), ('Японы компанид дадлага хийх боломжтой юу?', None), ('оюутны үнэмлэхээ хаячихсан дахин яаж авах вэ', 'оюутны үнэмлэх')):
            with self.subTest(asked=asked):
                self.assertEqual((gaps.find(asked) or {}).get('hint'), hint)


if __name__ == '__main__':
    unittest.main()
