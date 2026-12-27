"""The language model that reads a question and never answers one (question_reader.py). No test calls an outside service."""
import json
import threading
import unittest
from pathlib import Path
from unittest import mock

import chat_server
import near_answer
import question_reader
from question_reader import Asked, Names, QuestionReader, Reading, ReaderError, checked, cleaned, private
from tests.test_chat_server import FakeRAG, FakeTeachers, FakeVoice, FakeQuestionLog, ROOT, ServerCase

KNOWN = [('faq.fee', 'Сургалтын төлбөр хэд вэ?', 'Жилд 8,280,000 төгрөг.'), ('faq.exam', '2026 оны элсэлтийн шалгалт хэзээ болсон бэ?', '8-р сарын 15.')]
PEOPLE = ('Ё.Саруул', 'Ж.Алтан-Очир')
ON = dict(enabled=True, models=['model-one', 'model-two'], timeout_seconds=6)


def made(kind='question', act='none', nth=0, *questions):
    return dict(kind=kind, act=act, nth=nth, questions=[dict(text=text, known=known) for text, known in questions])


class Answers:
    """Stands for the outside service: gives the replies in turn and keeps what was sent."""

    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []

    def __call__(self, key, model, body, timeout):
        self.sent.append((model, json.dumps(body, ensure_ascii=False)))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)


def reader(*replies, settings=ON, clock=lambda: 100.0):
    answers = Answers(*replies)
    return QuestionReader(settings, key='test', known=lambda: KNOWN, people=lambda: PEOPLE, ask=answers, clock=clock), answers


class WhatIsSentTests(unittest.TestCase):
    def test_names_and_numbers_stay_here(self):
        one, answers = reader(made('question', 'none', 0, ('Хүн1 багшийн өрөө хаана вэ?', 0)))
        read = one.read('саруул багшийн өрөө хаана вэ, миний утас 99112233, bat@gmail.com', [('Ё.Саруул хэн бэ', 'Ё.Саруул — багш, saruul@nmct.edu.mn')])
        self.assertEqual(read.questions, (Asked('Ё.Саруул багшийн өрөө хаана вэ?'),))
        sent = answers.sent[0][1]
        for hidden in ('Саруул', 'саруул', '99112233', 'gmail', 'saruul'):
            self.assertNotIn(hidden, sent)
        self.assertIn('Хүн1', sent)

    def test_the_visitors_own_name_is_hidden(self):
        for text, sent in (('намайг Батбаяр гэдэг, төлбөр хэд вэ', 'намайг [нэр] гэдэг, төлбөр хэд вэ'), ('Намайг Ган-Эрдэнэ гэдэг шүү', 'Намайг [нэр] гэдэг шүү'),
                           ('би Тэмүүлэн, 9-р анги', 'би [нэр], 9-р анги'), ('миний охин Анударь 9-р анги төгсөнө', 'миний охин [нэр] 9-р анги төгсөнө'),
                           ('Тэмүүлэн гэдэг хүү элсэх үү', '[нэр] гэдэг хүү элсэх үү'), ('namaig Bataa gedeg', 'namaig [нэр] gedeg'), ('minii ner Bolormaa', 'minii ner [нэр]')):
            self.assertEqual(cleaned(text, Names()), sent)
        for text in ('манай хүү Японд сурах уу', 'Би Механик инженерээр элсэх үү', 'манай охин 9-р анги', 'намайг хэн авах вэ'):
            self.assertEqual(cleaned(text, Names()), text)

    def test_a_name_given_in_other_words_is_hidden_wherever_it_stands(self):
        for text in ('манай хүүгийн нэр Ананд', 'Ананд гэдэг манай хүү', 'Сайн байна уу, Ананд байна', 'би бол Ананд', 'би ананд 12 р ангийн сурагч', 'manai huu anand 10r angi', 'manai ohin ni Anand gedeg',
                     'minii neriig Anand gedeg', 'Нэр: Ананд Бат', 'my name is Anand', 'намайг Ананд гэдэг, Ананд элсэж чадах уу'):
            sent = cleaned(text, Names())
            self.assertIn('[нэр]', sent, text)
            self.assertNotRegex(sent, '(?i)ананд|anand')
        one, answers = reader(made('question', 'none', 0, ('Элсэхэд ямар шаардлагатай вэ?', 0)))
        one.read('Тэмүүлэн элсэж чадах уу', [('Намайг Тэмүүлэн гэдэг', 'Сайн байна уу')])
        self.assertNotIn('Тэмүүлэн', answers.sent[0][1])

    def test_everyday_words_are_not_taken_for_names(self):
        for text in ('Би Мэдээллийн технологи сонирхдог', 'Би Гадаад оюутан, яаж элсэх вэ', 'манай хүүхэд Онлайн хичээл үзэж болох уу', 'би Хэдэн оноо авбал тэнцэх вэ', 'намайг элсүүлэх үү'):
            self.assertEqual(cleaned(text, Names()), text)
        for text in ('АНУ-д солилцоо бий юу', 'уянга дуу хөгжмийн дугуйлан', 'амгалан орчин бий юу', 'оргил ачааллын үед', 'anu ruu yvah uu'):
            self.assertEqual(cleaned(text, Names(('А.Ану', 'Ф.Уянга', 'В.Амгалан', 'Г.Оргил'))), text)
        self.assertEqual(cleaned('Уянга багшийн өрөө хаана вэ', Names(('Ф.Уянга',))), 'Хүн1 багшийн өрөө хаана вэ')

    def test_a_staff_name_in_any_form_is_hidden(self):
        people = ('Ё.Туяа', 'Ж.Алтан-Очир', 'Б.Оюу', 'Д.Оюу', 'Ц.Анх')
        for text, hidden in (('Туяагийн өрөө', 'Хүн1 өрөө'), ('Ё. Туяагаас асуух уу', 'Хүн1 асуух уу'), ('алтан очир багш хаана', 'Хүн1 багш хаана'), ('Алтаночир багшийн цаг', 'Хүн1 багшийн цаг'),
                             ('Анх багшийн өрөө', 'Хүн1 багшийн өрөө'), ('altanochir bagsh haana ve', 'Хүн1 bagsh haana ve'), ('tuyaagiin uruu', 'Хүн1 uruu')):
            self.assertEqual(Names(people).hide(text), hidden)
        self.assertEqual(Names(people).hide('анх хэдэн оюутантай байсан бэ'), 'анх хэдэн оюутантай байсан бэ')
        self.assertEqual(Names(people).hide('surguuli haana bdag ve, tulbur hed ve'), 'surguuli haana bdag ve, tulbur hed ve')

    def test_two_people_with_one_given_name(self):
        for text, back in (('Д.Оюу багшийн имэйл', 'Д.Оюу багшийн имэйл'), ('Б.Оюу багшийн имэйл', 'Б.Оюу багшийн имэйл'), ('Оюу багшийн имэйл', 'Оюу багшийн имэйл')):
            names = Names(('Б.Оюу', 'Д.Оюу'))
            hidden = names.hide(text)
            self.assertNotIn('Оюу', hidden)
            self.assertEqual(names.show(hidden), back)
        self.assertNotIn('Оюу', cleaned('Г.Оюу багшийн имэйл', Names(('Б.Оюу', 'Д.Оюу'))))

    def test_without_the_staff_list_nothing_is_sent(self):
        answers = Answers()
        self.assertIsNone(QuestionReader(ON, key='test', known=lambda: KNOWN, people=lambda: (), ask=answers).read('хэд вэ'))
        self.assertEqual(answers.sent, [])

    def test_some_messages_never_leave(self):
        one, answers = reader()
        self.assertIsNone(one.read('minii dun hed ve', plain='миний дүн хэд вэ'))
        for text in ('Би жирэмсэн, чөлөө авч болох уу', 'миний дүнг харуулаач', 'би амиа хорлохыг хүсэж байна', 'bi jiremsen', 'bi uvchtei bga', 'манай хүү аутизмтай', 'би эпилепситэй элсэж болох уу',
                     'би сонсголын бэрхшээлтэй', 'багш надад гар хүрдэг', 'bi setgel gutraltai', 'миний нууц үг abc123 нэвтрэхгүй байна', 'minii nuuts ug qwerty123', 'пин код 4821',
                     'үхчихвэл амар байх даа', 'дээрээс үсэрмээр байна', 'амьдраад ч яах вэ', 'garaa zusdeg bolson', 'uhvel deer', 'намайг шоолдог', 'намайг айлгаж байна', 'aav eejiig zoddog', 'гэртээ харихаас айдаг',
                     'minii dun uzmeer bn', 'dunguu harmaar bn', 'манай хүүхдийн дүн ямар байна', 'minii tulburiin uldegdel', 'pass abc123', 'миний код 4512'):
            self.assertTrue(private(text), text)
            self.assertIsNone(one.read(text))
        self.assertEqual(answers.sent, [])

    def test_rules_about_marks_may_leave(self):
        for text in ('дүнгийн журам гэж юу вэ', 'голч дүн яаж тооцдог вэ', 'ирц хэдэн хувь байх ёстой вэ', 'миний дүн муу бол хасах уу', 'цохилтот бөмбөр', 'сургуулийн код хэд вэ'):
            self.assertFalse(private(text), text)

    def test_an_earlier_private_message_is_left_out(self):
        one, answers = reader(made('question', 'none', 0, ('Сургалтын төлбөр хэд вэ?', 1)))
        one.read('төлбөр хэд вэ', [('Би жирэмсэн, чөлөө авч болох уу', 'Энэ талаар …')])
        self.assertNotIn('жирэмсэн', answers.sent[0][1])

    def test_only_the_last_turns_go(self):
        one, answers = reader(made('question', 'none', 0, ('Сургалтын төлбөр хэд вэ?', 1)))
        one.read('хэд вэ', [(f'асуулт {n}', 'хариулт') for n in range(9)])
        self.assertNotIn('асуулт 4', answers.sent[0][1])
        self.assertIn('асуулт 5', answers.sent[0][1])


class WhatIsAcceptedTests(unittest.TestCase):
    def read(self, value, message='хэд вэ', said='', talk=''):
        return checked(value, KNOWN, Names(PEOPLE), message, said, talk)

    def one(self, text, message, said='', talk='', known=0):
        return self.read(made('question', 'none', 0, (text, known)), message, said, talk)

    def test_a_known_question(self):
        self.assertEqual(self.one('Сургалтын төлбөр хэд вэ?', 'хэд вэ', known=1).questions, (Asked('Сургалтын төлбөр хэд вэ?', 'faq.fee'),))

    def test_a_number_nobody_said_is_refused(self):
        self.assertIsNone(self.one('9,000,000 төгрөгийн төлбөрийг яаж төлөх вэ?', 'яаж төлөх вэ'))
        self.assertIsNotNone(self.one('10-р анги төгсөөд элсэж болох уу?', '10 төгссөн, болох уу'))
        self.assertIsNotNone(self.one('9-р анги төгсөөд элсэж болох уу?', 'есдүгээр анги болох уу'))
        # A grade that only an answer named is not the visitor's own; an amount from an answer may be asked about.
        self.assertIsNone(self.one('10-р анги төгссөн бол элсэж болох уу?', 'би элсэх үү', talk='9-р эсвэл 10-р анги төгссөн'))
        self.assertIsNotNone(self.one('8,280,000 төгрөгийг яаж төлөх вэ?', 'яаж төлөх вэ', talk='Жилд 8,280,000 төгрөг'))
        # The year stands in the known question itself.
        self.assertIsNotNone(self.one('2026 оны элсэлтийн шалгалт хэзээ болсон бэ?', 'хэзээ', known=2))

    def test_a_class_nobody_named_is_refused(self):
        self.assertIsNone(self.one('КУ-2 анги маргааш ямар хичээлтэй вэ?', 'ми 2 маргааш ямар хичээлтэй'))
        self.assertIsNone(self.one('КУ-2 анги маргааш хичээлтэй юу?', '2р курс маргааш хичээлтэй юу'))
        for message in ('ку-2 маргааш ямар хичээлтэй', 'ku2 margaash ymar hicheeltei', 'knp 2-r kurs margaash ymar hicheeltei', 'компьютерийн 2-р курс маргааш ямар хичээлтэй'):
            self.assertIsNotNone(self.one('КУ-2 анги маргааш ямар хичээлтэй вэ?', message), message)
        self.assertIsNotNone(self.one('КУ-2 анги маргааш ямар хичээлтэй вэ?', 'маргааш ямар хичээлтэй', talk='КУ-2 анги өнөөдөр …'))

    def test_what_the_visitor_said_is_not_left_out(self):
        self.assertIsNone(self.one('Сургуульд элсэж болох уу?', '12 р анги төгсөөд элсэх үү'))
        self.assertIsNone(self.one('Элсэлтийн шалгалт хэзээ болох вэ?', '2027 онд шалгалт хэзээ вэ'))

    def test_what_the_visitor_takes_back_may_go(self):
        self.assertIsNotNone(self.one('Төлбөрийг хувааж төлж болох уу?', 'үгүй ээ би хэнтэй уулзах вэ гэж асуугаагүй, болох уу гэсэн'))
        self.assertIsNotNone(self.one('10-р анги төгсөөд элсэж болох уу?', '9-р анги биш 10-р анги төгсөөд'))

    def test_a_year_of_study_is_no_class(self):
        for message in ('би 2 курст компьютерийн ангид сурдаг маргааш ямар хичээлтэй', 'bi 2 kurst computer angid surdag margaash ymar hicheeltei'):
            self.assertIsNotNone(self.one('КУ-2 анги маргааш ямар хичээлтэй вэ?', message))

    def test_a_grade_in_words(self):
        for message, text in (('ес төгсөөд орж болох уу', '9-р анги төгсөөд элсэж болох уу?'), ('арван нэгийг төгссөн, орж болох уу', '11-р анги төгсөөд элсэж болох уу?'),
                              ('эхний курсийн төлбөр хэд вэ', '1-р курсийн төлбөр хэд вэ?')):
            self.assertIsNotNone(self.one(text, message), message)
        self.assertIsNone(self.one('10-р анги төгсөөд элсэж болох уу?', 'ес төгсөөд орж болох уу'))

    def test_a_grade_that_is_only_told_may_be_left_out(self):
        self.assertIsNotNone(self.one('Дотуур байр байдаг уу?', 'манай хүү 9-р анги, дотуур байр бий юу'))
        self.assertIsNotNone(self.one('Элсэхэд ямар бичиг баримт хэрэгтэй вэ?', '2025 онд сургууль төгссөн, бичиг баримт юу хэрэгтэй вэ'))
        self.assertIsNone(self.one('Элсэж болох уу?', '12-р анги төгсөөд элсэж болох уу'))

    def test_the_kind_of_question_stays(self):
        self.assertIsNone(self.one('Япон хэлний клуб байдаг уу?', 'япон хэлнийх нь хэнд байдаг юм'))
        self.assertIsNotNone(self.one('Клубийн талаар аль албанд, хаана хандах вэ?', 'хэнд хандах вэ'))

    def test_a_person_nobody_named_is_refused(self):
        self.assertIsNone(self.one('Хүн3 багш хэн бэ?', 'хэн бэ'))

    def test_what_is_no_question_of_ours(self):
        for value in (None, [], {}, made('answer'), made('question'), made('question', 'none', 0, ('What is the fee?', 0)), made('question', 'none', 0, ('https://x.mn үзэх үү', 0)),
                      made('about_answer', 'none'), made('about_answer', 'nth', 0)):
            self.assertIsNone(self.read(value), value)

    def test_a_wrong_known_number_is_only_a_question(self):
        self.assertEqual(self.read(made('question', 'none', 0, ('Сургалтын төлбөр хэд вэ?', 99))).questions, (Asked('Сургалтын төлбөр хэд вэ?'),))

    def test_acts_are_words_the_talk_reads(self):
        import talk_memory
        for act, words in question_reader.ACTS.items():
            self.assertEqual(self.read(made('about_answer', act)).act, words)
            self.assertIsNotNone(talk_memory.act_of(words), words)
        self.assertEqual(talk_memory.act_of(self.read(made('about_answer', 'nth', 2)).act).number, 2)


class WhenItCannotTests(unittest.TestCase):
    good = made('question', 'none', 0, ('Сургалтын төлбөр хэд вэ?', 1))

    def test_a_busy_model_hands_over_to_the_next(self):
        now = [100.0]
        one, answers = reader(ReaderError(429, 30.0), self.good, self.good, clock=lambda: now[0])
        self.assertIsNotNone(one.read('төлбөр'))
        self.assertIsNotNone(one.read('төлбөр нь'))
        self.assertEqual([model for model, _ in answers.sent], ['model-one', 'model-two', 'model-two'])
        now[0] = 131.0
        self.assertEqual(one.awake(), ['model-one', 'model-two'])

    def test_all_busy_means_the_rules_alone(self):
        one, answers = reader(ReaderError(429, 30.0), ReaderError('network', 15.0))
        self.assertIsNone(one.read('төлбөр'))
        self.assertFalse(one.status()['ready'])
        self.assertIsNone(one.read('төлбөр нь'))
        self.assertEqual(len(answers.sent), 2)

    def test_a_broken_connection_is_no_error_of_the_chat(self):
        import http.client
        one, answers = reader(http.client.IncompleteRead(b''), self.good)
        self.assertIsNotNone(one.read('төлбөр'))
        self.assertEqual(one.awake(), ['model-two'])

    def test_a_key_that_is_removed_is_not_used(self):
        kept = ['test']
        one = QuestionReader(ON, key=lambda: kept[0], known=lambda: KNOWN, people=lambda: PEOPLE, ask=Answers(self.good))
        self.assertTrue(one.enabled)
        kept[0] = None
        self.assertFalse(one.enabled)
        self.assertIsNone(one.read('төлбөр'))

    def test_words_that_are_no_json(self):
        one, _ = reader('Сургалтын төлбөр 8 сая.', 'мөн адил')
        self.assertIsNone(one.read('төлбөр'))

    def test_the_same_message_is_asked_once(self):
        one, answers = reader(self.good)
        self.assertEqual(one.read('төлбөр'), one.read('төлбөр'))
        self.assertEqual(len(answers.sent), 1)

    def test_two_people_behind_the_same_mark_are_not_mixed(self):
        where = made('question', 'none', 0, ('Хүн1 багшийн өрөө хаана вэ?', 0))
        one, answers = reader(where, where)
        self.assertEqual(one.read('Ё.Саруул өрөө').questions[0].text, 'Ё.Саруул багшийн өрөө хаана вэ?')
        self.assertEqual(one.read('Ж.Алтан-Очир өрөө').questions[0].text, 'Ж.Алтан-Очир багшийн өрөө хаана вэ?')
        self.assertEqual(len(answers.sent), 2)

    def test_off_without_settings_a_key_or_in_tests(self):
        self.assertFalse(QuestionReader().enabled)
        self.assertFalse(QuestionReader(ON).enabled)
        self.assertFalse(QuestionReader(dict(ON, enabled=False), key='test').enabled)
        self.assertFalse(QuestionReader.from_config(Path(__file__).resolve().parents[1]).enabled)


class KnowingRAG(FakeRAG):
    """Knows two questions, says «олдсонгүй» to everything else."""
    held = {'Сургалтын төлбөр хэд вэ?': 'Жилд 8,280,000 төгрөг.', 'Номын сан хаана байдаг вэ?': '10-р давхарт.'}

    def route(self, database, query, *, allow_draft=False, **options):
        made = super().route(database, query, allow_draft=allow_draft, **options)
        answer = self.held.get(query)
        made.update(answer=answer, reason_code='official_website_stored_answer' if answer else 'website_no_evidence', message='' if answer else 'Энэ талаар мэдээлэл олдсонгүй.')
        return made


class FakeReader:
    enabled, timeout = True, 1.0

    def __init__(self):
        self.readings, self.asked = {}, []

    def status(self):
        return dict(enabled=True)

    def read(self, message, turns=(), plain=''):
        self.asked.append((message, list(turns)))
        return self.readings.get(message)


class InTheChatTests(ServerCase):
    @classmethod
    def setUpClass(cls):
        cls.rag, cls.reader, cls.log = KnowingRAG(), FakeReader(), FakeQuestionLog()
        cls.server = chat_server.make_server(port=0, project_root=ROOT, voice_service=FakeVoice(), rag_service=cls.rag, teacher_service=FakeTeachers(),
                                             question_log_service=cls.log, reader_service=cls.reader)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    def setUp(self):
        self.reader.readings, self.reader.asked = {}, []

    def say(self, query, **more):
        status, body = self.request('POST', '/api/route', dict(query=query, **more))
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_the_question_that_was_meant_is_answered_from_the_school(self):
        self.reader.readings['мөнгө нь хир вэ'] = Reading('question', questions=(Asked('Сургалтын төлбөр хэд вэ?'),))
        reply = self.say('мөнгө нь хир вэ')
        self.assertEqual((reply['answer'], reply['read_as'], reply['query'], reply['understood_by'], reply['llm_calls']),
                         ('Жилд 8,280,000 төгрөг.', 'Сургалтын төлбөр хэд вэ?', 'мөнгө нь хир вэ', 'model', 1))
        self.assertFalse(reply.get('generated'))

    def test_what_the_model_writes_is_never_the_answer(self):
        self.reader.readings['дээвэр ямар өнгөтэй вэ'] = Reading('question', questions=(Asked('Сургуулийн дээвэр улаан өнгөтэй юү?'),))
        reply = self.say('дээвэр ямар өнгөтэй вэ')
        self.assertFalse(reply['answer'])
        self.assertIn('олдсонгүй', reply['message'])

    def test_a_sure_first_answer_does_not_wait_for_the_model(self):
        self.assertEqual(self.say('Сургалтын төлбөр хэд вэ?')['answer'], 'Жилд 8,280,000 төгрөг.')
        self.assertEqual(self.reader.asked, [])

    def test_a_follow_up_is_read_with_the_talk(self):
        first = self.say('Сургалтын төлбөр хэд вэ?')
        self.reader.readings['тэгээд ном хаана'] = Reading('question', questions=(Asked('Номын сан хаана байдаг вэ?'),))
        reply = self.say('тэгээд ном хаана', talk=[first['turn_id']], context_query=first['context_query'])
        self.assertEqual(reply['answer'], '10-р давхарт.')
        self.assertEqual(self.reader.asked[-1][1], [('Сургалтын төлбөр хэд вэ?', 'Жилд 8,280,000 төгрөг.')])
        self.assertTrue(reply['turn_id'])

    def test_two_questions_are_both_answered(self):
        self.reader.readings['мөнгө бас ном'] = Reading('question', questions=(Asked('Сургалтын төлбөр хэд вэ?'), Asked('Номын сан хаана байдаг вэ?')))
        reply = self.say('мөнгө бас ном')
        self.assertIn('8,280,000', reply['answer'])
        self.assertIn('10-р давхарт', reply['answer'])

    def test_the_answer_the_model_took_is_shown_as_near_even_when_it_leaves_much_unsaid(self):
        """«Олимпиадад яаж бүртгүүлэх вэ»: «олдсонгүй» stood there while last year's way was known (12/27)."""
        question = 'Коллежийн нэрэмжит байгалийн ухааны олимпиадад хаана бүртгүүлэх вэ?'
        stored = dict(answer='Өнгөрсөн жил фэйсбүүк хуудсаар бүртгэсэн.', answer_faq_id='faq.o', reason_code='official_website_stored_answer', message='',
                      unsaid=['нэрэмжит', 'байгалийн', 'ухааны'])
        KnowingRAG.stored_answer = lambda rag, database, faq_id, asked, **more: dict(rag.route(database, asked), **stored)
        KnowingRAG.unsaid = lambda rag, database, faq_id, asked, picked=False: stored['unsaid']
        KnowingRAG.NEAR_REASONS = ('website_no_evidence',)
        KnowingRAG._nearest_questions = lambda rag, database, result, asked: result
        try:
            self.reader.readings['yaj burtguuleh ve'] = Reading('question', questions=(Asked(question, 'faq.o'),))
            reply = self.say('yaj burtguuleh ve')
        finally:
            del KnowingRAG.stored_answer, KnowingRAG.unsaid, KnowingRAG.NEAR_REASONS, KnowingRAG._nearest_questions
        self.assertEqual(reply['reason_code'], 'related_answer')
        self.assertTrue(reply['answer'].startswith('Яг энэ асуултын хариу олдсонгүй.'))
        self.assertIn('фэйсбүүк', reply['answer'])

    def test_a_reply_that_was_not_shown_is_not_remembered(self):
        first = self.say('Сургалтын төлбөр хэд вэ?')
        self.reader.readings['Номын сан хаана байдаг вэ'] = Reading('chat')
        second = self.say('Номын сан хаана байдаг вэ', talk=[first['turn_id']], context_query=first['context_query'])
        self.assertFalse(second.get('turn_id'))
        self.assertIsNone(second['conversation']['clarification_id'])

    def test_no_reading_leaves_the_rules_reply(self):
        reply = self.say('ойлгомжгүй зүйл')
        self.assertIn('олдсонгүй', reply['message'])
        self.assertNotIn('understood_by', reply)

    def test_a_cry_for_help_is_never_read_by_the_model(self):
        self.say('би амиа хорлохыг хүсэж байна')
        first = self.say('Сургалтын төлбөр хэд вэ?')
        self.say('тэгээд яах вэ', talk=[first['turn_id']], context_query='би амиа хорлохыг хүсэж байна')
        self.assertEqual(self.reader.asked, [])

    def test_an_offered_question_and_a_button_are_not_read(self):
        first = self.say('Сургалтын төлбөр хэд вэ?')
        self.say('Бүтнээр нь', talk=[first['turn_id']], context_query=first['context_query'])
        self.assertEqual(self.reader.asked, [])


class NearOnlyTests(unittest.TestCase):
    fee = dict(question='Сургалтын төлбөр хэд вэ?', question_aliases=['Нэг жилийн төлбөр хэдэн төгрөг вэ?'], answer='Сургалтын төлбөр жилд 8,280,000 төгрөг.')
    discount = dict(question='Сургалтын төлбөрийн хөнгөлөлт байдаг уу?', question_aliases=[], answer='Олимпиадын I байр 50 % хөнгөлөлттэй.')

    def test_an_answer_that_never_speaks_of_it_is_only_near(self):
        self.assertEqual(near_answer.unsaid('Сургалтын төлбөр жилд хэдэн төгрөг вэ?', self.fee), [])
        self.assertEqual(near_answer.unsaid('9-р анги төгссөн сурагчийн сургалтын төлбөр хэд вэ?', self.fee), [])
        self.assertTrue(near_answer.unsaid('Хичээлийг дахин судлахад төлбөр хэд вэ?', self.fee))
        self.assertTrue(near_answer.unsaid('Орлого багатай өрхийн оюутанд хөнгөлөлт үзүүлдэг үү?', self.discount))

    def test_the_kind_that_is_asked_must_be_there(self):
        self.assertTrue(near_answer.unsaid('Сургалтын төлбөрийг хэзээ төлөх вэ?', self.fee))

    def test_a_text_about_something_else_is_not_even_near(self):
        question = 'Номын сангаас авсан номыг хугацаа хэтрүүлбэл торгууль төлдөг үү?'
        self.assertFalse(near_answer.is_near(question, ['номыг', 'хугацаа', 'хэтрүүлбэл', 'торгууль', 'төлдөг']))
        self.assertTrue(near_answer.is_near(question, ['хугацаа', 'торгууль']))
        self.assertTrue(near_answer.is_near(question, ['?']))
        self.assertFalse(near_answer.names_something(['асуудаг'], 'Элсэлтийн ярилцлагаар юу асуудаг вэ?'))
        self.assertTrue(near_answer.names_something(['дахин'], 'Дахин шалгалт төлбөртэй юу?'))
        self.assertTrue(near_answer.names_something(['шилжин'], 'Өөр сургуулиас шилжин орох сурагч шалгалт өгдөг үү?'))
        self.assertTrue(near_answer.names_something(['?'], 'Дахин шалгалт төлбөртэй юу?'))
        self.assertTrue(near_answer.asks_whom_or_where('Хөнгөлөлтийн талаар хэнтэй уулзах вэ?'))
        self.assertFalse(near_answer.asks_whom_or_where('Сургалтын төлбөр хэд вэ?'))

    def test_small_words_are_no_missing_thing(self):
        credits = dict(question='Төгсөхөд хэдэн кредит судлах вэ?', question_aliases=[], answer='Төгсөхөд 167 кредит судална.')
        self.assertEqual(near_answer.unsaid('Төгсөхийн тулд хэдэн кредит судлах ёстой вэ?', credits), [])

    def test_another_word_for_one_thing_is_enough_when_the_model_chose_the_answer(self):
        prize = dict(question='Олимпиадын амжилтаар шалгалтгүй элсэх үү?', question_aliases=[], answer='Олимпиадад амжилт үзүүлсэн хүүхэд шалгалтгүй элсэж болно.')
        self.assertEqual(near_answer.unsaid('Олимпиадад медаль авсан хүүхэд шалгалтгүй элсэх үү?', prize, picked=True), [])
        self.assertTrue(near_answer.unsaid('Олимпиадад медаль авсан хүүхэд шалгалтгүй элсэх үү?', prize))
        library = dict(question='Сургууль номын сантай юу?', question_aliases=[], answer='Номын сан 10,000 номтой.')
        self.assertTrue(near_answer.unsaid('Сургуулийн номын сан хэдэн давхарт байдаг вэ?', library, picked=True))

    def test_another_case_is_never_only_another_word(self):
        exam = dict(question='Элсэлтийн шалгалт хэрхэн авдаг вэ?', question_aliases=['Элсэлтийн шалгалт өгөх үү?'], answer='Элсэлтийн шалгалтыг бичгээр авна.')
        self.assertEqual(near_answer.unsaid('Шилжин орох сурагч элсэлтийн шалгалт өгөх үү?', exam, picked=True), ['шилжин'])


class PublicSiteTests(unittest.TestCase):
    def test_the_public_site_sends_nothing_out(self):
        site = dict(enabled=True, hosts=['x.test'], origins=['https://x.test'])
        made = FakeReader()
        for public, sends in ((None, True), (site, False)):
            with self.subTest(public=bool(public)), mock.patch.object(QuestionReader, 'from_config', return_value=made) as from_config:
                server = chat_server.make_server(port=0, project_root=ROOT, voice_service=FakeVoice(), rag_service=KnowingRAG(), teacher_service=FakeTeachers(),
                                                 public_site=public, question_log_service=FakeQuestionLog())
                server.server_close()
                self.assertEqual(from_config.called, sends)


if __name__ == '__main__':
    unittest.main()
