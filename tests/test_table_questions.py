"""Questions the school's tables answer, offered by number to the model that reads messages (table_questions.py)."""
import unittest
from types import SimpleNamespace as Row

import table_questions
from question_planner import EVERYDAY_QUESTIONS


def tables():
    office = Row(name='Санхүүгийн алба', office_hours='08:00–17:00')
    return Row(rooms=[Row(name='804', purpose='Санхүүгийн алба', services=(office,)), Row(name='401', purpose='Анги', services=()),
                      Row(name='103А', purpose='Туршилтын өрөө/Модны лаб', services=()), Row(name='607', purpose='Эмчийн өрөө', services=(Row(name='Эмч', office_hours=''),))],
               staff=[Row(department='Химийн инженерийн тэнхим', role='Химийн инженерийн тэнхимийн багш'), Row(department='Санхүүгийн алба', role='Нягтлан бодогч')])


class OfferedTests(unittest.TestCase):
    def test_offices_departments_and_rooms_get_a_question_each(self):
        asked = dict(table_questions.offered(tables(), lambda query: True))
        for query in ('Санхүүгийн алба хэдэн цагт ажилладаг вэ?', 'Санхүүгийн алба хаана байдаг вэ?', 'Химийн инженерийн тэнхимийн эрхлэгчтэй яаж уулзах вэ?', 'Модны лаб хаана байдаг вэ?',
                      'Эмч хаана байдаг вэ?', 'Хичээл хэдэн цагт эхэлдэг вэ?', 'Захиралтай яаж уулзах вэ?'):
            self.assertIn('table:' + query, asked)
        self.assertFalse([query for query in asked if 'Анги хаана' in query or 'Эмч бямба' in query])
        self.assertIn('хариуцдаг', asked['table:Химийн инженерийн тэнхимийн эрхлэгчтэй яаж уулзах вэ?'])

    def test_one_purpose_written_two_ways_is_offered_once(self):
        held = tables()
        held.rooms.append(Row(name='103Б', purpose='модны лаб', services=()))
        self.assertEqual([query for _, query in table_questions.wordings(held) if 'модны лаб' in query.casefold()], ['Модны лаб хаана байдаг вэ?'])

    def test_what_the_tables_do_not_answer_is_not_offered(self):
        self.assertEqual(table_questions.offered(tables(), lambda query: 'хаана' in query and 'Санхүү' in query),
                         [('table:Санхүүгийн алба хаана байдаг вэ?', 'Санхүүгийн алба хаана байдаг вэ (өрөө, давхар, ажилтнууд, имэйл)?')])

    def test_the_wording_behind_an_id(self):
        self.assertEqual(table_questions.query_of('table:Эмч хаана байдаг вэ?'), 'Эмч хаана байдаг вэ?')
        self.assertEqual((table_questions.query_of('faq.fee'), table_questions.query_of('')), ('', ''))


def everyday(text):
    plain = ' '.join(''.join(' ' if one in '?!.,;' else one for one in text).casefold().split())
    for pattern, question in EVERYDAY_QUESTIONS:
        said = pattern.fullmatch(plain)
        if said:
            return question if isinstance(question, str) else question(said)
    return None


class WordingTests(unittest.TestCase):
    """12/28: the tables held the answer, the wording was not read."""

    def test_when_lessons_begin(self):
        for text in ('Хичээл өдөр бүр хэдэн цагаас эхэлдэг вэ?', 'Коллежийн хичээл өглөө хэдэн цагаас эхэлдэг вэ?', 'Хичээл нь өглөө хэдэд эхлээд хэдэд тардаг вэ?',
                     'Эхний цагийн хичээл хэдэн цагт эхэлдэг вэ?', 'Хичээлийн эхний цаг хэдэн цагт эхэлдэг вэ?'):
            self.assertEqual(everyday(text), 'Хичээл хэдэн цагт эхэлдэг вэ?', text)
        for text in ('КУ-2 ангийн хичээл хэдэн цагт эхэлдэг вэ?', 'Маргааш хичээл хэдэн цагт эхлэх вэ?', 'Элсэлтийн шалгалт хэдэн цагт эхлэх вэ?', 'Дараагийн улирлын хичээл хэзээ эхлэх вэ?'):
            self.assertIsNone(everyday(text), text)

    def test_the_offices_hours_and_phone(self):
        for text, query in (('номын сан хэдэд хаадаг вэ', 'номын сан хэдэн цагт ажилладаг вэ?'), ('Номын сан хэдэн цагаас хэд хүртэл вэ?', 'номын сан хэдэн цагт ажилладаг вэ?'),
                            ('Сургалтын албаны цайны цаг хэдээс хэд хүртэл вэ?', 'сургалтын алба цайны цагаар ажилладаг уу?'),
                            ('Санхүүгийн албатай холбогдох утасны дугаар хэд вэ?', 'санхүүгийн албаны утас хэд вэ?'),
                            ('Номын сантай холбогдох утас', 'номын сангийн утас хэд вэ?')):
            self.assertEqual(everyday(text), query)

    def test_the_director_and_the_break(self):
        self.assertEqual(everyday('Захиралтай уулзах боломжтой юу, яаж цаг товлох вэ?'), 'Захиралтай яаж уулзах вэ?')
        self.assertIsNone(everyday('Захиралтай уулзах гэсэн юм, хэдэн давхарт суудаг вэ?'))
        self.assertEqual(everyday('Өвлийн амралт хэзээнээс эхэлж, хэзээ хүртэл үргэлжлэх вэ?'), 'Өвлийн амралт хэзээ эхлэх вэ?')


if __name__ == '__main__':
    unittest.main()
