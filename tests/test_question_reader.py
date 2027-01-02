"""The language model that reads a question and never answers one (question_reader.py). No test calls an outside service."""
import json
import threading
import unittest
from pathlib import Path
from unittest import mock

import chat_server
import near_answer
import question_reader
from latin_query import one_letter_off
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
        story = 'Манай хүү одоо 9-р ангид сурдаг юм. Элсэлтийн шалгалт хэзээ болдог вэ'
        self.assertIsNotNone(self.one('Элсэлтийн шалгалт хэзээ болдог вэ?', story))
        self.assertIsNone(self.one('Элсэж болох уу?', 'Манай хүү одоо 9-р ангид сурдаг юм, элсэж болох уу'))

    def test_a_grade_the_answer_hangs_on_is_not_left_out(self):
        """12/29 review: a child's grade beside «яаж элсэх вэ», a student's year beside «шалгалт хэзээ» were dropped as a story."""
        self.assertIsNone(self.one('Коллежид яаж элсэх вэ?', 'Манай хүү 11-р ангид сурдаг, яаж элсэх вэ'))
        self.assertIsNone(self.one('Шалгалт хэзээ болдог вэ?', 'би 3-р курст сурдаг, шалгалт хэзээ вэ'))
        self.assertIsNone(self.one('Ямар хичээл үздэг вэ?', 'би 2-р курст сурдаг, ямар хичээл үзэх вэ'))

    def test_a_programme_is_no_fee(self):
        """«Хөтөлбөр» holds the letters of «төлбөр»: a story about a daughter in grade 10 threw away the reading of a question on a programme (12/29)."""
        self.assertIsNotNone(self.one('Химийн инженерийн хөтөлбөрт охид хэр суралцдаг вэ?', 'манай охин 10-р ангид сурдаг, химийн ангид охид хэр сурдаг вэ'))
        self.assertIsNone(self.one('Сургалтын төлбөр хэд вэ?', 'манай охин 10-р ангид сурдаг, төлбөр нь хэд вэ'))

    def test_who_somebody_is_stays_the_question(self):
        """«Билгүүн багш хэн бэ» came back as what they teach (12/29)."""
        for message, given, taken in (('бат багш хэн бэ хаана байдаг вэ', 'Бат багш ямар хичээл заадаг вэ?', 'Бат багш гэж хэн бэ?'),
                                      ('бат багш хэн бэ, юу заадаг вэ', 'Бат багш ямар хичээл заадаг вэ?', 'Бат багш ямар хичээл заадаг вэ?')):
            self.assertEqual(question_reader.who_it_is(given, message), taken)

    def test_a_year_only_the_model_added_is_taken_out(self):
        read = self.one('10-р анги төгсөөд 2-р курст элсвэл хэдэн жил суралцах вэ?', '10-р ангиасаа орвол хэдэн жил сурах вэ')
        self.assertEqual(read.questions[0].text, '10-р анги төгсөөд элсвэл хэдэн жил суралцах вэ?')
        self.assertIsNone(self.one('10-р анги төгсөөд элсэж болох уу?', '9-р анги төгсөөд орж болох уу'))       # another grade is another question
        self.assertIsNone(self.one('3-р курст ямар хичээл үздэг вэ?', '2-р курст юу үздэг вэ'))
        for wrong, message in (('3-р курс рүү шилжиж орж болох уу?', 'шилжиж орж болох уу'), ('5-р курсийн оюутнууд дадлага хэзээ хийх вэ?', 'дадлага хэзээ хийх вэ'),
                               ('5-р курст дадлага хэзээ хийх вэ?', 'төгсөх ангийнхан дадлага хэзээ хийх вэ'), ('Ямар хөтөлбөрүүд байдаг вэ?', '12-р анги төгссөн хүнд ямар хөтөлбөр байдаг вэ')):
            self.assertIsNone(self.one(wrong, message), wrong)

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
    faq_intents = mock.Mock(written=lambda query, faqs: query in KnowingRAG.held)

    def _stored_faqs(self, database, package):
        return {}

    def route(self, database, query, *, allow_draft=False, **options):
        made = super().route(database, query, allow_draft=allow_draft, **options)
        answer = self.held.get(query)
        made.update(answer=answer, reason_code='official_website_stored_answer' if answer else 'website_no_evidence', message='' if answer else 'Энэ талаар мэдээлэл олдсонгүй.')
        return made


class HelpfulReadingTests(unittest.TestCase):
    """12/28: what would still help and who handles the matter, for a question no text answers."""
    offices = dict(finance='Санхүүгийн алба. paying', general='the phone')

    def read(self, **one):
        given, answers = reader(dict(kind='question', act='none', nth=0, questions=[dict(dict(text='Төлбөрөө хувааж төлж болох уу?', known=0, near=[], office='finance'), **one)]))
        given.offices = lambda: self.offices
        return given.read('хувааж болох уу').questions[0], answers.sent[0][1]

    def test_the_office_and_the_questions_that_help(self):
        asked, sent = self.read(near=[1, 1, 2, 9])
        self.assertEqual(asked, Asked('Төлбөрөө хувааж төлж болох уу?', '', ('faq.fee', 'faq.exam'), 'finance'))
        self.assertIn('finance: Санхүүгийн алба. paying', sent)

    def test_nothing_near_beside_an_answer_that_was_found(self):
        self.assertEqual(self.read(known=1, near=[2])[0], Asked('Төлбөрөө хувааж төлж болох уу?', 'faq.fee', (), 'finance'))

    def test_what_is_no_office_of_ours_is_left_out(self):
        self.assertEqual(self.read(office='kitchen', near='1')[0], Asked('Төлбөрөө хувааж төлж болох уу?'))

    def test_the_listed_wording_counts_for_the_kind_of_question(self):
        """«цайны цаг нь хэд хүртэл юм» was read as the office's lunch hour and refused: the model's own words asked for no number."""
        lunch = ('table:Сургалтын алба цайны цагаар ажилладаг уу?', 'Сургалтын алба цайны цагаар ажилладаг уу, цайны цаг нь хэдээс хэд хүртэл вэ?')
        for known, taken in ((3, True), (0, False)):
            given, _ = reader(made('question', 'none', 0, ('Сургалтын алба цайны цагаар ажилладаг уу?', known)))
            given.known = lambda: KNOWN + [lunch]
            self.assertEqual(given.read('цайны цаг нь хэд хүртэл юм') is not None, taken)

    def test_a_question_of_the_tables_is_listed_without_an_answer(self):
        given, answers = reader(made('question', 'none', 0, ('Номын сан хэдэн цагт хаадаг вэ?', 3)))
        given.known = lambda: KNOWN + [('table:Номын сан хэдэн цагт ажилладаг вэ?', 'Номын сан хэдэн цагт нээж, хаадаг вэ?')]
        self.assertEqual(given.read('номын сан хэд хүртэл').questions[0].known, 'table:Номын сан хэдэн цагт ажилладаг вэ?')
        self.assertIn('3. Номын сан хэдэн цагт нээж, хаадаг вэ?"', answers.sent[0][1].replace('\\n', '"').replace('"}', '"'))


class OtherWordingsTests(unittest.TestCase):
    def test_only_what_the_title_and_the_answer_do_not_show(self):
        """The model saw «Өөр сургуулиас шилжиж …» and never knew that the same answer speaks of girls (12/29)."""
        told = question_reader.other_wordings('Сургалтын төлбөр хэд вэ?', 'Жилд 8,280,000 төгрөг.', ('Төлбөр жилд хэд вэ?', 'Охид инженерээр сурч болох уу?', 'Хоолны мөнгө орсон уу?', 'Эмч болох уу?'))
        self.assertEqual(told, ['Охид инженерээр сурч болох уу?', 'Хоолны мөнгө орсон уу?'])

    def test_they_are_sent_beside_the_question(self):
        given, answers = reader(made('question', 'none', 0, ('Сургалтын төлбөр хэд вэ?', 1)))
        given.known = lambda: [('faq.fee', 'Сургалтын төлбөр хэд вэ?', 'Жилд 8,280,000 төгрөг.', ('Охид инженерээр сурч болох уу?',))]
        self.assertEqual(given.read('төлбөр нь').questions[0].known, 'faq.fee')
        self.assertIn('also: Охид инженерээр сурч болох уу?', answers.sent[0][1])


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

    def test_is_that_possible_is_not_the_same_text_again(self):
        asked, told = 'Сарны аялалд бүх хүүхэд явдаг уу?', 'Бүх хүүхэд явахгүй. Харин богино аяллаар явна; 2-р курсээс нээгдэнэ.\n• Аялал долоо хоног үргэлжилнэ, зардлыг нь сургууль даана.'
        with mock.patch.dict(KnowingRAG.held, {asked: told}):
            first = self.say(asked)
            reply = self.say('Тийм боломж байгаа юу', talk=[first['turn_id']], context_query=first['context_query'])
        self.assertEqual(reply['answer'], 'Тийм. Богино аяллаар явна; 2-р курсээс нээгдэнэ.')

    def test_no_short_yes_after_two_answers_or_a_near_one(self):
        # A reply to two questions, or one that said the exact thing was not found, affirms nothing (12/30 review).
        asked, told = 'Сарны аялалд бүх хүүхэд явдаг уу?', 'Аялалд бүх хүүхэд явдаг.'
        for reason, short in (('official_website_stored_answer', True), ('compound_parts_all_answered', False), ('related_answer', False)):
            plain_route = KnowingRAG.route

            def route(rag, database, query, **options):
                made = plain_route(rag, database, query, **options)
                return dict(made, reason_code=reason) if query == asked else made
            with self.subTest(reason=reason), mock.patch.dict(KnowingRAG.held, {asked: told}), mock.patch.object(KnowingRAG, 'route', route):
                first = self.say(asked)
                reply = self.say('Тийм боломж байгаа юу', talk=[first['turn_id']], context_query=first['context_query'])
                self.assertEqual((reply.get('answer') or '').startswith('Тийм. Аялалд'), short)

    def test_a_short_yes_and_an_own_stored_answer_are_not_replaced_by_the_text_before(self):
        asked, told = 'Сарны аялалд бүх хүүхэд явдаг уу?', 'Бүх хүүхэд явахгүй. Харин богино аяллаар явна; 2-р курсээс нээгдэнэ.\n• Аялал долоо хоног үргэлжилнэ, зардлыг нь сургууль даана.'
        self.reader.readings['Тийм боломж байгаа юу'] = Reading('about_answer', 'Тийм үү')
        self.reader.readings['Номын сан хаана байдаг вэ?'] = Reading('about_answer', 'Дахиад хэлээч')
        self.reader.readings['Тэгэх боломжтой юу'] = Reading('question', questions=(Asked(asked),))      # the same message, read another way
        plain_route, library = KnowingRAG.route, 'Номын сан хаана байдаг вэ?'

        def route(rag, database, query, **options):
            made = plain_route(rag, database, query, **options)
            return dict(made, answer_faq_id={library: 'faq.library', asked: 'faq.trip'}[query]) if query in (library, asked) else made
        with mock.patch.dict(KnowingRAG.held, {asked: told}), mock.patch.multiple(
                KnowingRAG, create=True, route=route, names_stored_answer=lambda rag, database, text: text == library, unsaid=lambda *_, **more: []):
            first = self.say(asked)
            reply = self.say('Тийм боломж байгаа юу', talk=[first['turn_id']], context_query=first['context_query'])
            again = self.say('Тэгэх боломжтой юу', talk=[first['turn_id']], context_query=first['context_query'])
            other = self.say('Номын сан хаана байдаг вэ?', talk=[first['turn_id']], context_query=first['context_query'])
        self.assertEqual(reply['answer'], 'Тийм. Богино аяллаар явна; 2-р курсээс нээгдэнэ.')
        self.assertEqual(again['answer'], reply['answer'])
        self.assertEqual(other['answer'], '10-р давхарт.')

    def test_a_stored_question_word_for_word_is_not_given_to_its_neighbour(self):
        # «Дэвшин суралцах үед хүүхдүүдэд сургууль ямар оролцоотой вэ» got the short «Тийм. … дэмждэг» of the question beside it (12/30).
        asked, meant = 'Аялалд явах үед сургууль ямар оролцоотой вэ', 'Аялалд цалинтай багш авахад сургууль дэмждэг үү?'
        plain_route, ids = KnowingRAG.route, {asked: 'faq.part', meant: 'faq.help'}

        def route(rag, database, query, **options):
            made = plain_route(rag, database, query, **options)
            return dict(made, answer_faq_id=ids[query]) if query in ids else made
        self.reader.readings[asked] = Reading('question', questions=(Asked(meant),))
        for left, told in (([], 'Замын зардлыг даана.'), (['цалинтай', 'багш'], 'Тийм.')):       # the reading may add what the stored answer never says
            with self.subTest(left=left), mock.patch.dict(KnowingRAG.held, {asked: 'Замын зардлыг даана.', meant: 'Тийм.'}), mock.patch.multiple(
                    KnowingRAG, create=True, route=route, wording_of=lambda rag, database, text: {ids.get(text)}, unsaid=lambda rag, database, faq_id, text, picked=False: left if faq_id == 'faq.part' else []):
                first = self.say('Номын сан хаана байдаг вэ?')
                self.assertEqual(self.say(asked, talk=[first['turn_id']], context_query=first['context_query'])['answer'], told)

    def test_which_replies_are_to_the_very_words(self):
        own = self.server.RequestHandlerClass.of_its_own
        with mock.patch.object(KnowingRAG, 'names_stored_answer', lambda rag, database, text: text == 'Ажилладаг юм уу', create=True):
            self.assertTrue(own(dict(reason_code='talk_answer'), 'Тийм боломж байгаа юу'))
            self.assertFalse(own(dict(reason_code='talk_answer'), 'Яаж явдаг вэ'))
            self.assertTrue(own(dict(reason_code='official_website_stored_answer', answer_faq_id='faq.work'), 'Ажилладаг юм уу'))
            self.assertFalse(own(dict(reason_code='official_website_stored_answer', answer_faq_id='faq.work'), 'Өөр үг'))
            self.assertFalse(own(dict(reason_code='website_section'), 'Ажилладаг юм уу'))

    def test_an_answer_in_the_visitors_own_words_is_kept_when_the_reading_finds_nothing(self):
        """The office's question 29: «Төлбөрөө яаж төлдөг вэ, Хэрхэн төлдөг вэ» was read as «ямар аргаар төлөх вэ» and got «олдсонгүй» (12/30)."""
        made = self.server.RequestHandlerClass.in_stored_words
        part = dict(answered=True, answer_faq_id='faq.pay', original='Төлбөрөө яаж төлдөг вэ?')
        with mock.patch.object(KnowingRAG, 'names_stored_answer', lambda rag, database, text: text == part['original'], create=True):
            self.assertTrue(made(dict(parts=[part, part])))
            self.assertFalse(made(dict(parts=[part, dict(part, original='Хувааж болох уу?')])))
            self.assertFalse(made(dict(parts=[part, dict(part, answered=False)])))
            self.assertFalse(made(dict(parts=[])))

    def test_two_stored_questions_read_as_one_keep_both_answers(self):
        one, two = 'Сургалтын төлбөр хэд вэ?', 'Номын сан хаана байдаг вэ?'
        plain_route = KnowingRAG.route

        def route(rag, database, query, **options):
            made = plain_route(rag, database, query, **options)
            return dict(made, answer_faq_id='faq.' + str(len(query))) if query in KnowingRAG.held else made
        self.reader.readings[f'{one} {two}'] = Reading('question', questions=(Asked(two),))
        with mock.patch.multiple(KnowingRAG, create=True, route=route, names_stored_answer=lambda rag, database, text: text in KnowingRAG.held,
                                 unsaid=lambda *_, **more: []):
            reply = self.say(f'{one} {two}')
        self.assertIn('8,280,000', reply['answer'])
        self.assertIn('10-р давхарт', reply['answer'])

    def with_offices(self):
        """The rag of this test with a referral config and an office that has a place."""
        referral = dict(general=dict(text_mn='Утас 75777799.', with_office_mn='Утас 75777799.'), reader_offices=dict(offices=[
            dict(code='finance', office='Санхүүгийн алба', handles='paying'), dict(code='general', office='', handles='the rest')]))
        return mock.patch.multiple(KnowingRAG, create=True, referral=referral, topic_rules=(), NEAR_REASONS=('website_no_evidence',),
                                   _office_place=lambda rag, name: '8-р давхар, 804 тоот' if name == 'Санхүүгийн алба' else None)

    def test_not_found_names_the_office_of_the_reading_and_offers_only_what_helps(self):
        self.reader.readings['huvaaj boloh uu'] = Reading('question', questions=(Asked('Төлбөрөө хувааж төлж болох уу?', '', (), 'finance'),))
        self.reader.readings['zaal turees'] = Reading('question', questions=(Asked('Заал түрээслэх боломжтой юу?', '', (), 'general'),))
        with self.with_offices():
            paying, renting = self.say('huvaaj boloh uu'), self.say('zaal turees')
        self.assertFalse(paying['answer'])
        self.assertIn('Лавлах газар: Санхүүгийн алба (8-р давхар, 804 тоот)', paying['message'])
        self.assertEqual((paying['suggestions'], renting['suggestions']), ([], []))
        self.assertNotIn('Лавлах газар', renting['message'])

    def test_a_firm_is_not_answered_as_a_student_when_the_model_is_silent(self):
        practice = dict(question='Японы компанид дадлага хийх боломжтой юу?', question_aliases=[], answer='Оюутнууд хүсэлтээ гаргаж, хамтын ажиллагаатай компаниудад дадлага хийнэ.')
        asked, plain_route = 'манай компани дээр хийлгэж болох уу', KnowingRAG.route

        def route(rag, database, query, **options):
            made = plain_route(rag, database, query, **options)
            if query == asked:
                made.update(answer=practice['answer'], reason_code='official_website_stored_answer', message='', answer_faq_id='faq.practice')
            return made
        with self.with_offices(), mock.patch.multiple(
                KnowingRAG, create=True, route=route, _stored_faqs=lambda rag, database, package: {'faq.practice': practice}, nearest_stored=lambda *_: None,
                unsaid=lambda rag, database, faq_id, text, picked=False: near_answer.unsaid(text, practice, picked) if faq_id else [],
                stored_answer=lambda rag, database, faq_id, text: dict(query=text, answer=practice['answer'], answer_faq_id=faq_id, citations=[], unsaid=['компани'])):
            reply = self.say(asked)
        self.assertEqual(reply['reason_code'], 'related_answer')
        self.assertTrue(reply['answer'].startswith('Яг энэ асуултын хариу олдсонгүй. Ойролцоо мэдээлэл:'), reply['answer'])

    def test_a_sentence_beside_the_point_leaves_room_for_a_near_answer(self):
        calendar = dict(question='Дадлагын хөтөлбөр ямар хуваарьтай вэ?', question_aliases=[], answer='VI–VIII сар: зуны дадлага, танилцах хөтөлбөр.')
        meant, plain_route = 'Манай компани оюутнуудыг зуны дадлагад авах хуваарь хэзээ вэ?', KnowingRAG.route

        def route(rag, database, query, **options):
            made = plain_route(rag, database, query, **options)
            if query == meant:
                made.update(answer='Ингэснээр хоёр сургуулийн багш нар семинарт оролцоно.', reason_code='source_grounded_generation', answer_kind='rag_generated', message='')
            return made
        self.reader.readings['дадлага нь хэзээ гардаг юм'] = Reading('question', questions=(Asked(meant, 'faq.calendar', (), 'finance'),))
        with self.with_offices(), mock.patch.multiple(
                KnowingRAG, create=True, route=route, _stored_faqs=lambda rag, database, package: {'faq.calendar': calendar}, nearest_stored=lambda *_: None,
                unsaid=lambda rag, database, faq_id, text, picked=False: near_answer.unsaid(text, calendar, picked) if faq_id else [],
                stored_answer=lambda rag, database, faq_id, text: dict(query=text, answer=calendar['answer'], answer_faq_id=faq_id, citations=[], unsaid=['компани'])):
            reply = self.say('дадлага нь хэзээ гардаг юм')
        self.assertEqual(reply['reason_code'], 'related_answer')
        self.assertIn('VI–VIII сар', reply['answer'])

    def test_what_to_name_for_a_teachers_address_is_said(self):
        self.assertTrue(chat_server.tells_why(dict(reason_code='clarify_staff_contact', message='Аль багштай холбогдох вэ? Ангийн кодыг хэлбэл имэйлийг нь харуулна.')))

    def test_whom_to_see_is_answered_with_the_office(self):
        self.reader.readings['hentei yarih ve'] = Reading('question', questions=(Asked('Төлбөрийн талаар хэнтэй уулзаж ярих вэ?', '', (), 'finance'),))
        with self.with_offices():
            reply = self.say('hentei yarih ve')
        self.assertEqual(reply['reason_code'], 'referral_office')
        self.assertTrue(reply['answer'].startswith('Энэ асуудлаар хандах газар:\nСанхүүгийн алба (8-р давхар, 804 тоот).'))

    def test_sending_by_mail_gets_the_offices_card(self):
        """«баримтаа имэйлээр явуулж болох уу» after the fee got «олдсонгүй» without the office's school e-mails (1/1)."""
        self.reader.readings['barimtaa maileer'] = Reading('question', questions=(Asked('Төлбөрийн баримтыг имэйлээр илгээж болох уу?', '', (), 'finance'),))
        with self.with_offices():
            self.assertEqual(self.say('barimtaa maileer')['reason_code'], 'referral_office')

    def test_what_is_asked_is_told_to_the_model_in_full(self):
        for told in ('Two things asked in one message are two items', '«амралтаар» is the holiday between the terms', 'not a longer list with it'):
            self.assertIn(told, question_reader.GUIDE)

    def test_who_is_in_charge_is_answered_with_the_office(self):
        self.reader.readings['hen hariutsdag ve'] = Reading('question', questions=(Asked('Олимпиадад бэлтгэх ажлыг хэн хариуцдаг вэ?', '', (), 'finance'),))
        with self.with_offices():
            self.assertEqual(self.say('hen hariutsdag ve')['reason_code'], 'referral_office')

    def test_whom_to_see_in_other_words(self):
        for asked in ('Төлбөрийн талаар хэнтэй уулзаж, ярилцах вэ?', 'Төлбөрийн талаар Санхүүгийн албаны хэн гэдэг ажилтантай уулзаж ярилцах вэ?', 'Төлбөрийн талаар аль ажилтантай холбогдох вэ?'):
            self.assertTrue(chat_server.WHOM_TO_SEE.search(asked), asked)
        for asked in ('Сургалтын төлбөр хэд вэ?', 'Хэн гэдэг багш заадаг вэ?', 'Номын сан хаана байдаг вэ?'):
            self.assertFalse(chat_server.WHOM_TO_SEE.search(asked), asked)

    def test_a_day_or_a_class_is_not_lost_in_the_tables_wording(self):
        """«КУ-2 анги маргааш хэдэн цагт тардаг вэ» read as the table's «Хичээл хэдэн цагт эхэлдэг вэ?» got the whole school's hours (12/29 review)."""
        lost = 'КУ-2 анги маргааш хэдэн цагт тардаг вэ?'
        self.reader.readings['margaash hed'] = Reading('question', questions=(Asked(lost, 'table:Номын сан хаана байдаг вэ?'),))
        self.reader.readings['margaash nom'] = Reading('question', questions=(Asked('Номын сан маргааш хаана байдаг вэ?', 'table:Номын сан хаана байдаг вэ?'),))
        self.assertFalse(self.say('margaash hed')['answer'])
        self.assertEqual(self.say('margaash nom')['answer'], '10-р давхарт.')       # a day alone: the tables' own wording when nothing else is found

    def test_say_again_about_something_else_is_no_repeat(self):
        last = ('Амралтаар номын сан ажиллах уу?', 'Номын сан 10-р давхарт.')
        for said, other in (('нөгөө унасан хичээлийн талаар хэнтэй уулзах ёстой вэ дахиад хэлээч', True), ('шалгалтын өдрийг дахиад хэлээч', True),
                            ('дахиад хэлээч', False), ('ойлгосонгүй ээ, дахиад хэлээд өгөөч', False), ('номын сангийн тухай дахиад хэлээч', False), ('товчхон хэлээч', False), ('үнэмлэхний юмыг товчхон хэлчих', True)):
            self.assertEqual(chat_server.of_another_matter(said, *last), other, said)

    def test_the_hours_of_a_holiday_say_the_holiday(self):
        """«өнөөдөр сургууль хэдэн цаг хүртэл» on New Year's Day got the ordinary hours alone (1/1)."""
        rag = mock.Mock(reception_clock=lambda: 'now')
        rag.reception.holiday_told = lambda said, now: 'Өнөөдөр нь баярын өдөр.' if 'өнөөдөр' in said else ''
        hours = dict(answer='Сургуулийн ажлын цаг: 08:00–17:00.')
        self.assertEqual(chat_server.with_holiday(hours, 'өнөөдөр хэдэн цаг хүртэл вэ', rag)['answer'], 'Сургуулийн ажлын цаг: 08:00–17:00.\nӨнөөдөр нь баярын өдөр.')
        for reply, said in ((hours, 'хэдэн цаг хүртэл вэ'), (dict(answer='Жилд 8,280,000 төгрөг.'), 'өнөөдөр төлбөр хэд вэ'), (dict(answer=None), 'өнөөдөр'),
                            (dict(answer='Өнөөдөр баярын өдөр. Ажлын цаг 08:00–17:00.'), 'өнөөдөр')):
            self.assertEqual(chat_server.with_holiday(reply, said, rag), reply, said)

    def test_a_holiday_is_not_lost_in_the_tables_wording(self):
        for name, asked in (('shine jil', 'Номын сан шинэ жилийн амралтаар хаана байдаг вэ?'), ('naadam', 'Наадмаар номын сан хаана байдаг вэ?')):
            self.reader.readings[name] = Reading('question', questions=(Asked(asked, 'table:Номын сан хаана байдаг вэ?'),))
            self.assertFalse(self.say(name)['answer'], asked)
        for told in ('Мартын 8-нд сургууль ажиллах уу?', 'Эчнээ ангийн хичээл хэдэд эхлэх вэ?', 'Зуны сургалт хэдэд эхлэх вэ?'):
            self.assertTrue(chat_server.OTHER_TIME.search(told), told)
        for told in ('Баярмаа багш хаана байдаг вэ?', 'Номын сан орой хэд хүртэл ажилладаг вэ?'):
            self.assertFalse(chat_server.OTHER_TIME.search(told), told)

    def test_a_complaint_about_a_firm_is_no_offer_of_one(self):
        with mock.patch.object(self.reader, 'enabled', False), mock.patch.object(KnowingRAG, 'unsaid', lambda *_, **__: ['компани'], create=True):
            self.assertNotIn('карьер', str(self.say('манай компани дээр дарамтлаад байна')).casefold())
        self.assertTrue(chat_server.question_reader.private('манай компани дээр дарамтлаад байна'))

    def test_what_the_rules_told_of_two_questions_is_not_lost(self):
        """The first question was answered, the model's wording of it found nothing: «олдсонгүй» stood in place of the fee (12/29 review)."""
        told = dict(answer='Сургалтын төлбөр жилд 8,280,000 төгрөг.', reason_code='compound_parts_all_answered', answer_kind='compound_parts', message='', parts=[
            dict(original='төлбөр хэд вэ', answered=True, answer='Сургалтын төлбөр жилд 8,280,000 төгрөг.', reason_code='official_website_answer', source_urls=[]),
            dict(original='ном хаана', answered=True, answer='Номын сан 10-р давхарт байдаг.', reason_code='official_website_answer', source_urls=[])])
        questions = (Asked('Сургалтын төлбөр жилд хэдэн төгрөг вэ?'), Asked('Номын сан хаана байдаг вэ?'))
        self.reader.readings['tulbur bolon nom'] = Reading('question', questions=questions)
        real = KnowingRAG.route
        with mock.patch.object(KnowingRAG, 'route', lambda rag, database, query, **more: dict(real(rag, database, query, **more), **(told if query == 'tulbur bolon nom' else {}))):
            reply = self.say('tulbur bolon nom')
        self.assertIn('8,280,000', reply['answer'])
        self.assertIn('10-р давхарт', reply['answer'])
        self.assertNotIn('олдсонгүй', reply['answer'])

    def rules_say(self, message, *parts, reason='official_website_answer'):
        """The rules answered both parts of a message: [(what was asked, the answer), …]."""
        told = dict(answer='\n\n'.join(answer for _, answer in parts), reason_code='compound_parts_all_answered', answer_kind='compound_parts', message='', parts=[
            dict(original=asked, answered=True, answer=answer, reason_code=reason, source_urls=[]) for asked, answer in parts])
        real = KnowingRAG.route
        return mock.patch.object(KnowingRAG, 'route', lambda rag, database, query, **more: dict(real(rag, database, query, **more), **(told if query == message else {})))

    def test_a_part_is_not_put_under_a_question_of_another_kind(self):
        """«Номын сан хэзээ хаадаг вэ?» got «Номын сан 10-р давхарт байдаг.» (12/29 review)."""
        questions = (Asked('Сургалтын төлбөр хэд вэ?'), Asked('Номын сан хэзээ хаадаг вэ?'))
        self.reader.readings['tulbur bas nom hezee'] = Reading('question', questions=questions)
        with self.rules_say('tulbur bas nom hezee', ('Номын сан хаана вэ', 'Номын сан 10-р давхарт байдаг.')):
            reply = self.say('tulbur bas nom hezee')
        self.assertIn('8,280,000', reply['answer'])
        self.assertNotIn('10-р давхарт', reply['answer'])

    def test_fewer_answers_than_the_rules_gave_never_replace_them(self):
        questions = (Asked('Сургалтын нэг жилийн үнэ хир вэ?'), Asked('Уншлагын танхим аль давхарт вэ?'))
        self.reader.readings['une bas tanhim'] = Reading('question', questions=questions)
        with self.rules_say('une bas tanhim', ('Сургалтын төлбөр хэд вэ', 'Сургалтын төлбөр жилд 8,280,000 төгрөг.'), ('Номын сан хаана вэ', 'Номын сан 10-р давхарт байдаг.')):
            reply = self.say('une bas tanhim')
        self.assertEqual(reply['reason_code'], 'compound_parts_all_answered')
        self.assertIn('8,280,000', reply['answer'])

    def test_the_whole_of_a_shortened_part_can_be_asked_for(self):
        """A near answer cut in a reply to two questions had no «Бүтнээр нь», so its end was lost (12/29 review)."""
        long = '\n'.join('• ' + line for line in (
            'Бүртгэл жил бүрийн хавар фэйсбүүк хуудсаар зарлагдаж, есдүгээр ангийн сурагчид цахимаар нэрээ өгдөг.', 'Хураамж таван мянган төгрөг бөгөөд гүйлгээний утганд овог, нэр, сургуулиа бичнэ.',
            'Эхний шат зургаан аймагт зэрэг болж, хоёр цаг үргэлжилнэ.', 'Хоёрдугаар шатанд физик, хими, математикийн даалгавар гардаг.', 'Дүнг долоо хоногийн дотор зарлаж, шалгарсан хүүхдэд захидал илгээнэ.',
            'Гурван байранд орсон хүүхэд медаль, өргөмжлөл гардан авна.', 'Замын зардлыг оролцогч өөрөө хариуцаж, үдийн хоолыг зохион байгуулагч бэлдэнэ.')) + '\n• Асуудал гарвал ажлын хэсгийн даргад мэдэгдээрэй.'
        stored = dict(answer=long, answer_faq_id='faq.o', reason_code='official_website_stored_answer', message='', unsaid=['нэрэмжит', 'байгалийн', 'ухааны'])
        questions = (Asked('Сургалтын төлбөр хэд вэ?'), Asked('Нэрэмжит байгалийн ухааны олимпиадад яаж бүртгүүлэх вэ?', 'faq.o'))
        self.reader.readings['tulbur bas burtgel'] = Reading('question', questions=questions)
        with mock.patch.multiple(KnowingRAG, create=True, stored_answer=lambda rag, database, faq_id, asked, **more: dict(rag.route(database, asked), **stored),
                                 unsaid=lambda rag, database, faq_id, asked, picked=False: stored['unsaid'], NEAR_REASONS=('website_no_evidence',),
                                 _nearest_questions=lambda rag, database, result, asked: result):
            first = self.say('tulbur bas burtgel')
            whole = self.say('Бүтнээр нь', talk=[first['turn_id']])
        self.assertEqual(first.get('more'), 'Бүтнээр нь')
        self.assertNotIn('даргад мэдэгдээрэй', first['answer'])
        self.assertIn('даргад мэдэгдээрэй', whole['answer'])
        self.assertIn('Яг энэ асуултын хариу олдсонгүй.', whole['answer'])      # still only near, in full too

    def test_a_question_of_the_tables_is_asked_in_their_own_wording(self):
        self.reader.readings['nom hezee'] = Reading('question', questions=(Asked('Номын сан аль давхарт байрладаг вэ?', 'table:Номын сан хаана байдаг вэ?'),))
        reply = self.say('nom hezee')
        self.assertEqual((reply['answer'], reply['read_as']), ('10-р давхарт.', 'Номын сан аль давхарт байрладаг вэ?'))

    def test_an_offered_wording_written_out_is_still_the_tables_question(self):
        import table_questions
        self.assertEqual(table_questions.copied('Энэ улирлын хичээл хэзээ дуусах вэ, амралт хэзээ эхлэх вэ?'), 'Энэ улирлын хичээл хэзээ дуусах вэ?')
        self.assertEqual(table_questions.copied('Дараагийн улирлын хичээл хэдний өдөр эхлэх вэ, амралт хэзээ дуусах вэ?'), 'Хаврын улирал хэзээ эхлэх вэ?')
        self.assertEqual(table_questions.copied('Номын сан хаана байдаг вэ?'), '')

    def test_a_reply_that_was_not_shown_is_not_remembered(self):
        first = self.say('Сургалтын төлбөр хэд вэ?')
        self.reader.readings['Номын сан хаана байдаг вэ'] = Reading('chat')
        second = self.say('Номын сан хаана байдаг вэ', talk=[first['turn_id']], context_query=first['context_query'])
        self.assertFalse(second.get('turn_id'))
        self.assertIsNone(second['conversation']['clarification_id'])

    def test_a_class_that_is_only_told_keeps_what_can_be_asked_of_it(self):
        """«манай хүүхэд БИ 4 ангид сурдаг» got «За. Сургуулийн талаар асуух зүйл байвал бичээрэй.» (1/2)."""
        said = 'манай хүүхэд БИ 4 ангид сурдаг'
        told = dict(answer='', message='БИ-4 ангийн талаар юу мэдэхийг хүсэж байна вэ?', reason_code='reception_what_about')
        self.reader.readings[said] = Reading('chat')
        real = KnowingRAG.route
        with mock.patch.object(KnowingRAG, 'route', lambda rag, database, query, **options: dict(real(rag, database, query, **options), **(told if query == said else {}))):
            self.assertIn('БИ-4 ангийн талаар', self.say(said)['message'])

    def test_no_reading_leaves_the_rules_reply(self):
        reply = self.say('ойлгомжгүй зүйл')
        self.assertIn('олдсонгүй', reply['message'])
        self.assertNotIn('understood_by', reply)

    def in_a_talk(self, message, answer, stored_id, *questions, **more):
        """The reply in a talk to a message the rules answered with a stored answer, when the model read ``questions``."""
        first = self.say('Сургалтын төлбөр хэд вэ?')
        told = dict(dict(answer=answer, reason_code='official_website_stored_answer', message='', answer_faq_id=stored_id), **more)
        self.reader.readings[message] = Reading('question', questions=questions)
        real = KnowingRAG.route
        with self.with_offices(), mock.patch.multiple(
                KnowingRAG, create=True, route=lambda rag, database, query, **options: dict(real(rag, database, query, **options), **(told if query == message else {})),
                unsaid=lambda rag, database, faq_id, asked, picked=False: near_answer.unsaid(asked, dict(question='', answer=answer), picked), stored_answer=lambda *_, **__: None):
            return self.say(message, talk=[first['turn_id']], context_query=first['context_query'])

    ROOMS = 'Сургуулийн орчин: 25 анги танхим, 13 лаборатори, номын сантай цогц орон зай.'

    def test_a_stored_answer_the_model_did_not_name_gives_way(self):
        """«Номын хугацаа хэтэрсэн бол» got the list of the school's rooms, for the library in it (12/29)."""
        meant = Asked('Номын санд номын хугацаа хэтэрсэн бол яах вэ?', '', (), 'finance')
        reply = self.in_a_talk('ном хэтэрсэн бол', self.ROOMS, 'faq.rooms', meant)
        self.assertFalse(reply['answer'])
        self.assertIn('Лавлах газар: Санхүүгийн алба', reply['message'])
        self.assertEqual(reply['read_as'], meant.text)

    def test_a_stored_answer_that_says_every_word_stays_without_the_model(self):
        """The model named no stored question and its wording found nothing: a right answer is not lost for that (12/29 review)."""
        reply = self.in_a_talk('лаборатори хэд вэ', self.ROOMS, 'faq.rooms', Asked('Лаборатори хэд байдаг вэ?', '', (), 'finance'))
        self.assertEqual(reply['answer'], self.ROOMS)

    def test_a_near_answer_the_model_named_goes_before_one_it_did_not(self):
        """«Ажилд зуучилдаг юм байдаг уу»: the career centre the model named helps more than the graduates' numbers (12/29)."""
        numbers = dict(question='Төгсөгчдийн ажил', question_aliases=[], answer='Төгсөгчдийн 31 хувь дотоодын компанид ажилд зуучлагдсан.')
        centre = dict(question='Карьерын төв ажилд зуучилдаг уу?', question_aliases=[], answer='Карьерын төв төгсөх оюутныг компанийн ажилд зуучилна.')
        held, plain_route = {'faq.numbers': numbers, 'faq.centre': centre}, KnowingRAG.route

        def route(rag, database, query, **options):
            made = plain_route(rag, database, query, **options)
            if query == 'ажилд зуучилдаг юм байдаг уу':
                made.update(answer=numbers['answer'], reason_code='official_website_stored_answer', message='', answer_faq_id='faq.numbers')
            return made
        for near, shown in ((('faq.centre',), centre), ((), numbers)):
            self.reader.readings['ажилд зуучилдаг юм байдаг уу'] = Reading('question', questions=(Asked('Төгсөөд ажилд зуучилдаг уу?', '', near, 'finance'),))
            with self.with_offices(), mock.patch.multiple(
                    KnowingRAG, create=True, route=route, _stored_faqs=lambda rag, database, package: held, nearest_stored=lambda *_: None,
                    unsaid=lambda rag, database, faq_id, text, picked=False: [] if faq_id == 'faq.numbers' else ['зуучил'],
                    stored_answer=lambda rag, database, faq_id, text: dict(query=text, answer=held[faq_id]['answer'], answer_faq_id=faq_id, citations=[], unsaid=['зуучил'])):
                self.assertIn(shown['answer'], self.say('ажилд зуучилдаг юм байдаг уу')['answer'])

    def test_a_stored_answer_the_model_named_stays(self):
        reply = self.in_a_talk('ямар орчинтой вэ', self.ROOMS, 'faq.rooms', Asked('Сургууль хэдэн анги танхимтай вэ?', 'faq.rooms', (), 'finance'))
        self.assertEqual((reply['answer'], reply['answer_faq_id']), (self.ROOMS, 'faq.rooms'))

    def test_the_office_that_was_asked_for_is_not_lost(self):
        """«Эмч байдаг уу, толгой өвдөөд байна»: the doctor's room gave way to «олдсонгүй» because the model named the same office (12/29)."""
        card = 'Санхүүгийн алба: 8-р давхар, 804 тоот.'
        for message, meant, kept in (('санхүү байдаг уу', 'Санхүүгийн алба байдаг уу, мөнгөө төлөх гэсэн юм?', True), ('хэзээ вэ', 'Төлбөрөө хэзээ төлөх вэ?', False)):
            reply = self.in_a_talk(message, card, None, Asked(meant, '', (), 'finance'), reason_code='reception_service_lookup')
            self.assertEqual(reply['answer'] == card, kept, message)

    def test_a_part_of_a_talk_is_held_against_what_was_meant(self):
        """«Хоцорвол яадаг юм» after the fee: the rule on coming late to a meeting stood in place of the office for the fee (12/29)."""
        first = self.say('Сургалтын төлбөр хэд вэ?')
        questions = (Asked('Сургалтын төлбөрөө хоцроож төлвөл яах вэ?', '', (), 'finance'), Asked('Төлбөрөө төлөөгүй бол шалгалтад оруулахгүй юү?', '', (), 'finance'))
        self.reader.readings['хоцорвол яадаг юм, шалгалт яах вэ'] = Reading('question', questions=questions)
        with self.with_offices(), self.rules_say('хоцорвол яадаг юм, шалгалт яах вэ', ('хоцорвол яадаг юм', 'Хуралд 5 удаа хоцорвол анхааруулга өгнө.')):
            reply = self.say('хоцорвол яадаг юм, шалгалт яах вэ', talk=[first['turn_id']], context_query=first['context_query'])
        self.assertNotIn('анхааруулга', str(reply['answer']) + reply['message'])
        self.assertIn('Санхүүгийн алба', str(reply['answer']) + reply['message'])

    def test_the_words_of_a_listed_question_are_read_with_the_talk(self):
        """«Номын сан хаана байдаг вэ?» typed in a talk is read by the model too, unless it was offered there and pressed."""
        first = self.say('Сургалтын төлбөр хэд вэ?')
        self.say('Номын сан хаана байдаг вэ?', talk=[first['turn_id']], context_query=first['context_query'])
        self.assertEqual([one[0] for one in self.reader.asked], ['Номын сан хаана байдаг вэ?'])

    def test_two_programmes_side_by_side(self):
        held = {'faq.cs.program': dict(question='КУ', answer='Компьютерын ухааны хөтөлбөрт программчлал, сүлжээ үзнэ. Дэлгэрэнгүй: https://nmct.edu.mn/x'),
                'faq.chemical.department': dict(question='Хими', answer='Химийн инженерийн тэнхим (эрхлэгч Д.Алтанзул):\n• Хөтөлбөр: 55 төрлийн хичээл үзнэ.\n• Багш: 5 үндсэн багш.')}
        text, used = near_answer.compared('компьютер, хими 2ын ялгаа юу вэ', held)
        self.assertEqual(used, ('faq.cs.program', 'faq.chemical.department'))
        self.assertIn('харьцуулсан мэдээллийг сургууль нийтлээгүй', text)
        self.assertIn('программчлал, сүлжээ үзнэ.\n\nХимийн инженер:\n• Хөтөлбөр: 55 төрлийн хичээл үзнэ.', text)
        self.assertNotIn('https', text)
        for other in ('Компьютерын ухаан юу заадаг вэ?', 'Шинэ Монгол сургуулиас юугаараа ялгаатай вэ?', 'химийн анги юугаараа ялгаатай вэ',
                      'Компьютер, химийн дотуур байрны төлбөрт ялгаа бий юу?', 'компьютер, химиас өөр юу байдаг вэ', 'компьютер хими аль нь ч ялгаагүй',
                      'Компьютер, химийн элсэлтийн онооны ялгаа хэд вэ?', 'ШУТИС-ийн компьютер танай хими хоёрын ялгаа юу вэ'):
            self.assertEqual(near_answer.compared(other, held), ('', ()), other)

    def test_the_advantages_are_told_by_the_schools_introduction(self):
        """«Энд сурснаар ямар давуу талтай вэ» (the user's own question) got news of a partner company, for «давуу тал» in it (12/29)."""
        meant = 'Шинэ Монгол технологийн коллежид суралцахын давуу тал юу вэ?'
        self.reader.readings['энд сурах ямар сайхан юм бэ'] = Reading('question', questions=(Asked(meant),))
        with mock.patch.dict(KnowingRAG.held, {chat_server.SCHOOL_OVERVIEW_QUESTION: 'Японы коосэн тогтолцоотой сургууль.', meant: 'Компанитай санамж бичиг байгуулав.'}):
            reply = self.say('энд сурах ямар сайхан юм бэ')
        self.assertEqual(reply['answer'], 'Японы коосэн тогтолцоотой сургууль.')

    def test_where_a_teacher_sits_is_the_room_not_todays_timetable(self):
        """The model writes «… багш хаана суудаг вэ?»; the tables took that for today and began with the end of the term (12/29)."""
        meant, room = 'Б.Болд багш хаана суудаг вэ?', 'Б.Болд багшийн өрөө хаана вэ?'
        self.reader.readings['болд гуайг олмоор байна аа'] = Reading('question', questions=(Asked(meant),))
        told = {room: dict(answer='Б.Болд — ажлын өрөө: 604.', reason_code='reception_teacher_office'),
                meant: dict(answer='Өнөөдөр улирлаас гадуур.', reason_code='reception_outside_term')}
        plan, route = chat_server.QuestionPlanner.plan, KnowingRAG.route
        with mock.patch.object(chat_server.QuestionPlanner, 'plan', lambda planner, query, previous=None: dict(
                enabled=True, compound=False, changed=True, parts=[dict(original=query, query=room, rewrites=[])]) if query == meant else plan(planner, query, previous)), \
                mock.patch.object(KnowingRAG, 'route', lambda rag, database, query, **more: dict(route(rag, database, query, **more), **told.get(query, {}))):
            self.assertEqual(self.say('болд гуайг олмоор байна аа')['answer'], 'Б.Болд — ажлын өрөө: 604.')

    def test_parts_the_tables_answered_stay(self):
        """«Соронзонболд багш гэж хэн бэ хаана байдаг вэ» (the user's own example): the model's «ямар хичээл заадаг вэ» took the place of who it is (12/29)."""
        message = 'бас нэг хүний тухай, өрөө нь'
        room, fee = Asked('Номын сан хаана байдаг вэ?', '', (), 'finance'), Asked('Сургалтын төлбөр хэд вэ?', '', (), 'finance')
        for questions, kept in (((room, fee), True), ((room, fee, room), False)):       # a question the rules missed is still asked
            self.reader.readings[message] = Reading('question', questions=questions)
            with self.with_offices(), self.rules_say(message, ('хэн бэ', 'Б.Болд — багш.'), ('хаана байдаг вэ', 'Б.Болд: 604 тоот.'), reason='reception_person'):
                self.assertEqual('604 тоот' in self.say(message)['answer'], kept)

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

    def test_what_only_shares_the_subject_is_no_help(self):
        """12/29: the library's size for «оюутны үнэмлэхгүй бол … сууж болох уу», the entrance exam for a retake."""
        library = dict(question='Сургууль номын сантай юу?', answer='Номын сан: 10 давхарт 593 м² талбайтай, 3270 номтой.')
        exam = dict(question='Ямар элсэлтийн шалгалтаар авдаг вэ?', answer='Элсэлтийн шалгалт бичгийн ба ярилцлагын хэлбэртэй.')
        club = dict(question='Робот хийдэг клуб байдаг уу?', answer='Байдаг: Робокон клуб. Долоо хоног бүр хуваарийн дагуу хичээллэнэ.')
        self.assertFalse(near_answer.helps('Оюутны үнэмлэхгүй бол номын санд сууж болох уу?', library))
        self.assertFalse(near_answer.helps('Математикийн хичээлийн дахин шалгалтыг өгч болох уу?', exam))
        self.assertTrue(near_answer.helps('Робот хийдэг клуб хэдэн гарагт хичээллэдэг вэ?', club))
        self.assertTrue(near_answer.helps('Хоёр хүүхэд зэрэг суралцвал сургалтын төлбөрийн хөнгөлөлт эдлэх боломжтой юу?', self.discount))

    def test_the_firm_of_the_talk_is_not_left_out(self):
        talk = ['Сайн байна уу. Манайх барилгын компани, танай сургуультай хамтран ажиллах сонирхолтой байна.', 'Барилгын ангийн оюутнуудаас зуны дадлагад авах боломжтой юу']
        asked = 'Барилгын инженерийн ангийн оюутнуудыг зуны дадлагад авах боломжтой юу?'
        self.assertEqual(near_answer.for_firm(asked, talk), 'Манай компани барилгын инженерийн ангийн оюутнуудыг зуны дадлагад авах боломжтой юу?')
        self.assertEqual(near_answer.for_firm(asked, talk[1:]), asked)
        self.assertTrue(near_answer.for_firm(asked, ['Барилгын компани сургуультай хамтран ажиллах хүсэлтэй бол хэнтэй холбогдох вэ?']).startswith('Манай компани'))
        self.assertEqual(near_answer.for_firm(asked, ['Сургууль ямар компанитай хамтран ажилладаг вэ?']), asked)
        self.assertEqual(near_answer.for_firm('Сургалтын төлбөр хэд вэ?', talk), 'Сургалтын төлбөр хэд вэ?')
        self.assertFalse(near_answer._FIRM.search('манай хүү японы компанид дадлага хийж болох уу'))
        for told in ('Манай аав компанид ажилладаг, төлбөрийн хөнгөлөлт байдаг уу?', 'Миний аав үйлдвэрт ажилладаг', 'Төгсөөд өөрийн компани байгуулж болох уу?', 'Манай аймагт үйлдвэр байхгүй'):
            self.assertFalse(near_answer.asks_as_firm(told), told)
        for own in ('Оюутнууд тэтгэлэг авах боломжтой юу?', 'Оюутны үнэмлэх яаж авах вэ?', 'Оюутнууд цалин авах уу?'):
            self.assertEqual(near_answer.for_firm(own, talk), own)

    def test_leaving_this_school_is_no_transfer_to_it(self):
        faqs = {'faq.cases': dict(question='Өөр сургуулиас шилжиж болох уу?', answer='Өөр сургуулиас шилжих тухай тусгай заалт алга.')}
        for away in ('Танай сургуулиас Японы их сургуульд шилжиж болох уу?', 'Механик ангиас компьютерын анги руу шилжиж суралцах боломжтой юу?',
                     'Танай сургуулиас өөр сургууль руу шилжиж суралцах боломжтой юу?'):
            self.assertEqual(near_answer.of_transfer(away, faqs), ('', ''), away)
        for here in ('Өөр сургуулиас танай сургууль руу шилжиж болох уу?', 'Шилжиж элсэхэд ямар материал бүрдүүлэх вэ?'):
            self.assertEqual(near_answer.of_transfer(here, faqs)[0], 'faq.cases', here)

    def test_the_grade_stays_in_a_question_of_enrolment(self):
        for read in ('Танай сургуульд элсэлт авах уу?', 'Элсэлтэд яаж бүртгүүлэх вэ?'):
            given, _ = reader(made('question', 'none', 0, (read, 0)))
            self.assertIsNone(given.read('Манай хүү 11-р ангид сурдаг, элсэлт авах уу'), read)

    def test_when_it_ends_is_said_by_a_date_until(self):
        registration = dict(question='Олимпиадын бүртгэлийн хураамж, нөхцөл юу вэ?', question_aliases=[], answer='Хураамж 5000 төгрөг. Бүртгэл 2026 оны 04-р сарын 2-ноос 04-р сарын 23-ны 18:00 хүртэл явагдсан.')
        self.assertEqual(near_answer.unsaid('Сургуулийн нэрэмжит олимпиадын бүртгэл хэзээ дуусах вэ?', registration, picked=True), [])
        self.assertTrue(near_answer.unsaid('Олимпиадын дүн хэзээ гарах вэ?', registration, picked=True))

    def test_a_sentence_that_never_speaks_of_the_act(self):
        crumb = 'Ингэснээр манай хоёр сургуулийн багш, оюутнууд сургалтын материал хамтран боловсруулах, судалгааны ажилд оролцоно.'
        self.assertTrue(near_answer.no_act('Багшийн ажилд ороход ямар материал бүрдүүлэх вэ?', crumb))
        self.assertFalse(near_answer.no_act('Багш, оюутнууд судалгааны ажилд оролцдог уу?', crumb))

    def test_a_list_weighs_nothing(self):
        codes = 'Дараах хөтөлбөрүүдэд оюутан элсүүлнэ: 071309 Цахилгааны инженер, 061301 Компьютерын ухаан'
        self.assertTrue(near_answer.weighs_nothing('Охин хүүхдэд компьютер, цахилгааны аль мэргэжил нь дээр вэ?', codes))
        self.assertFalse(near_answer.weighs_nothing('Аль мэргэжил нь дээр вэ?', 'Цахилгаан электроникийн мэргэжил илүү эрэлттэй.'))
        for other in ('Аль мэргэжлүүдээр элсэлт авдаг вэ?', 'Номын сан аль давхар дээр байдаг вэ?', 'Аль сайт дээр бүртгүүлэх вэ?', 'Аль клуб сайн дурын ажил хийдэг вэ?'):
            self.assertFalse(near_answer.weighs_nothing(other, codes), other)

    def test_a_list_helps_whoever_asks_for_one_of_its_kind(self):
        clubs = dict(question='Ямар клуб, дугуйлан байдаг вэ?', answer='Волейбол, сагсан бөмбөг, япон хэлний клуб.')
        self.assertTrue(near_answer.helps('Сургуульд анимэ клуб байдаг уу?', clubs))
        self.assertFalse(near_answer.helps('Клубын төлбөр хэд вэ?', clubs))

    def test_the_text_that_speaks_of_more_of_it(self):
        asked = 'Японд дэвшин суралцахад сургалтын болон амьжиргааны зардлаа өөрөө даах уу?'
        fees = dict(question='Тоёохаши ТИС-ийн төлбөр хэд вэ?', answer='Сургалтын нийт төлбөр 847,800 иен.')
        needs = dict(question='Японд дэвшин суралцахад ямар шаардлага тавьдаг вэ?', answer='Сургалтын төлбөр, амьжиргааны зардлаа хариуцах боломжтой байх.')
        self.assertEqual(near_answer.by_what_they_say(asked, ['fees', 'needs'], dict(fees=fees, needs=needs)), ['needs', 'fees'])

    def test_when_a_club_meets_is_told_by_how_it_meets(self):
        asked = 'Робокон клуб хэдэн цагт, ямар өдөр хичээллэдэг вэ?'
        clubs = dict(question='Ямар клуб, дугуйлан байдаг вэ?', answer='Номын клуб, Робокон клуб.')
        joining = dict(question='Клубт яаж элсэх вэ?', answer='Долоо хоног бүр тогтмол хуваарийн дагуу хичээллэнэ.')
        self.assertGreater(near_answer.spoken_of(asked, joining), near_answer.spoken_of(asked, clubs))
        held = dict(clubs=clubs, joining=joining)
        self.assertEqual(near_answer.by_what_they_say('Робокон клуб хаана цуглардаг вэ?', ['joining', 'clubs'], held), ['joining', 'clubs'])
        self.assertEqual(near_answer.by_what_they_say(asked, [], held), [])

    def test_a_latin_letter_the_model_let_slip_in(self):
        given, _ = reader(made('question', 'none', 0, ('Санхүүгийн алbаны утас хэд вэ?', 0)))
        self.assertEqual(given.read('утас нь хэд вэ тэднийх').questions[0].text, 'Санхүүгийн албаны утас хэд вэ?')
        self.assertEqual(one_letter_off('JLPT-ийн N2, Facebook хуудас, КУ-2'), 'JLPT-ийн N2, Facebook хуудас, КУ-2')

    def test_a_doctors_note_is_no_accreditation(self):
        for said, taken in (('ter magadlagaag hend ugch yvuulah ve', False), ('итгэмжлэлийн бичгийг хэнд өгөх вэ', True)):
            given, _ = reader(made('question', 'none', 0, ('Магадлан итгэмжлэлийн бичгийг хэнд өгөх вэ?', 0)))
            self.assertEqual(given.read(said) is not None, taken, said)

    def test_a_course_is_no_year_of_study(self):
        years = dict(question='Хэдэн жил суралцдаг вэ?', answer='1-р курс 5 жил, 2-р курс 4 жил суралцана.')
        self.assertFalse(near_answer.helps('Танай сургуульд бэлтгэл курс байдаг уу?', years))

    def test_what_is_asked_at_the_interview_is_helped_by_how_it_goes(self):
        interview = dict(question='Ярилцлагын шалгалт ямар хэлбэрээр авдаг вэ?', answer='Багш нар инженерийн мэргэжлээр суралцах сонирхол, хүсэл эрмэлзлийг харна.')
        self.assertTrue(near_answer.helps('Ярилцлагын шалгалтаар ямар асуулт асуудаг вэ?', interview))
        self.assertFalse(near_answer.helps('Бичгийн шалгалтад ямар асуулт асуудаг вэ?', interview))

    def test_how_many_girls_is_a_count(self):
        rule = dict(question='Охид элсэж болох уу?', question_aliases=['Охид сурдаг уу'], answer='Хүйсээр ялгасан шаардлага байхгүй.')
        self.assertTrue(near_answer.unsaid('Охид хэр их сурдаг вэ?', rule))
        self.assertEqual(near_answer.unsaid('Охид сурч болох уу?', rule), [])

    def test_whoever_studies_is_no_firm(self):
        for told in ('Манай суманд үйлдвэр их, элсэлтийн шалгалт хэзээ болдог вэ?', 'Манай ойролцоо үйлдвэр байдаг, сургалтын төлбөр хэд вэ?',
                     'Манай тосгонд үйлдвэр ажилладаг, номын сан бий юу?', 'Манай нутагт том үйлдвэр ажилладаг, дотуур байр бий юу?',
                     'Манай байгууллагаас намайг сургах гэж байгаа, элсэхэд ямар бичиг баримт хэрэгтэй вэ?'):
            self.assertFalse(near_answer.asks_as_firm(told), told)
        self.assertTrue(near_answer.asks_as_firm('Манай барилгын компани танай оюутнуудыг дадлагад авч болох уу?'))

    def test_help_stays_within_its_own_matter(self):
        interview = dict(question='Ярилцлагын шалгалт ямар хэлбэрээр авдаг вэ?', answer='Багш нар суралцах сонирхлыг харна.')
        steps = dict(question='Элсэлтийн цахим бүртгэлийн алхмууд юу вэ?', answer='Цээж зураг, мэдээллээ оруулна.')
        relief = dict(question='Төлбөрийн хөнгөлөлт байдаг уу?', answer='Оюутны сургалтын төлбөрийн журмын дагуу үзүүлнэ.')
        for question, faq in (('Танайд ажилд орох ярилцлагад юу асуудаг вэ?', interview), ('Японы компанийн ярилцлагад юу асуудаг вэ?', interview),
                              ('Цахим номын сан байдаг уу?', steps), ('Онлайнаар хичээл үзэж болох уу?', steps),
                              ('Номын сангийн торгуульд хөнгөлөлт байдаг уу?', relief)):
            self.assertFalse(near_answer.helps(question, faq), question)

    def test_online_and_electronic_are_one(self):
        steps = dict(question='Элсэлтийн цахим бүртгэлийн алхмууд юу вэ?', answer='Цээж зураг, мэдээллээ оруулж, формоо бөглөнө.')
        self.assertTrue(near_answer.helps('Элсэлтийн бүртгэлийг онлайнаар хийх үү, эсвэл заавал биеэр очих уу?', steps))

    def test_another_papers_photo_is_no_help(self):
        entrance = dict(question='Элсэлтэд ямар материал бүрдүүлэх вэ?', answer='Цээж зураг, иргэний үнэмлэхийн хуулбар авчирна.')
        self.assertFalse(near_answer.helps('Оюутны үнэмлэхийг шинээр авахад зураг авч очих уу?', entrance))
        self.assertTrue(near_answer.helps('Элсэлтийн бүртгэлд ямар зураг өгөх вэ?', entrance))

    def test_what_says_that_nothing_was_found_is_no_help(self):
        level = dict(question='Төгсөхдөө япон хэлний ямар түвшинтэй болдог вэ?', answer='Төгсөхдөө хүрэх түвшин (JLPT) хадгалсан эх сурвалжаас олдсонгүй.\n• 5-р курс: 180 минут.')
        self.assertFalse(near_answer.helps('JLPT-ийн бэлтгэл явуулдаг уу?', level))

    def test_a_text_about_something_else_is_no_answer_for_every_field(self):
        """«Барилгын мэргэжил байдаг уу» passed 114 of the stored answers, the yearly fee among them (12/29 review)."""
        self.assertTrue(near_answer.unsaid('Электроникийн мэргэжил байдаг уу?', self.fee, picked=True))
        self.assertFalse(near_answer.helps('Электроникийн мэргэжил байдаг уу?', self.fee))
        fields = dict(question='Ямар мэргэжлээр сургадаг вэ?', answer='Цахилгаан, электроникийн инженер, механик инженер.')
        self.assertTrue(near_answer.helps('Электроникийн мэргэжил байдаг уу?', fields))

    def test_a_day_is_not_answered_by_a_text_without_one(self):
        library = dict(question='Сургууль номын сантай юу?', question_aliases=[], answer='Номын сан: 10 давхарт 593 м² талбайтай, 3270 номтой.')
        self.assertTrue(near_answer.unsaid('Бямба гарагт номын сан ажилладаг уу?', library, picked=True))

    def test_money_sent_by_a_bank_is_no_transfer_of_a_student(self):
        banks = dict(question='Бүртгэлийн хураамжийг ямар банкаар төлөх вэ?', answer='Хаан банк, Голомт банкны аппликейшнаар төлнө.')
        self.assertFalse(near_answer._another_case('Хураамжийг банкаар шилжүүлж болох уу?', banks['answer']))
        self.assertTrue(near_answer._another_case('Өөр сургуулиас шилжиж болох уу?', banks['answer']))

    def test_a_firm_that_takes_students_is_no_student(self):
        internship = dict(question='Японы компанид дадлага хийх боломжтой юу?', question_aliases=[], answer='Оюутнууд хамтын ажиллагаатай компаниудад дадлага хийнэ. Зуны амралтаар оюутныг авдаг.')
        self.assertTrue(near_answer.unsaid('Манай компани барилгын оюутныг зуны дадлагад авч болох уу?', internship, picked=True))
        self.assertEqual(near_answer.unsaid('Оюутан зуны амралтаар компанид дадлага хийх үү?', internship, picked=True), [])

    def test_the_line_on_transfers(self):
        faqs = {'faq.docs': dict(question='Элсэхэд ямар бичиг баримт хэрэгтэй вэ?', answer='Гэрчилгээ, зураг.'),
                'faq.other': dict(question='Өөр сургуулиас шилжиж элсэж болох уу?', answer='1-р курст 9-р анги төгссөн сурагч элсэнэ. Шилжих хүний тухай заалт алга; элсэлтийн комисс шийднэ.')}
        for asked in ('Шилжин элсэхэд ямар бичиг баримт бүрдүүлэх вэ?', 'Өөр сургуулиас хэзээ шилжиж болох вэ?'):
            self.assertEqual(near_answer.of_transfer(asked, faqs), ('faq.other', 'Шилжих хүний тухай заалт алга; элсэлтийн комисс шийднэ.'))
        self.assertEqual(near_answer.of_transfer('Танай сургуульд өөр мэргэжил рүү шилжиж болох уу?', faqs), ('', ''))

    def test_what_holds_for_every_field_answers_a_question_that_names_one(self):
        work = dict(question='Төгсөөд Монголдоо ажиллаж болох уу?', question_aliases=[], answer='Болно. Төгсөгчид Монголын компаниудад ажиллаж болно.')
        self.assertEqual(near_answer.unsaid('Барилгын мэргэжлээр төгсөөд Монголд ажиллаж болох уу?', work, picked=True), [])
        self.assertTrue(near_answer.unsaid('Барилгын мэргэжлээр төгсөөд хаана ажиллах вэ?', work, picked=True))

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
