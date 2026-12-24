"""Single questions that got a wrong or empty answer in the 2026-12-24 reading. Made-up names, no model, no server."""
import json
import re
import unittest

from answer_presentation import direct_first
from question_router import personal_record_request
from rag_runtime import ChatRAG
from spell_assist import fix_names
from tests.test_chat_server import ROOT
from tests.test_dialogue_focus import NOW, Talk


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.talk = Talk()
        self.talk.planner.rooms = {room.name.casefold(): room.name for room in self.talk.path.tables.rooms}

    def read(self, text, **options):
        return [part['query'] for part in self.talk.planner.plan(text, **options)['parts']]

    def answer(self, text):
        return self.talk.path.answer(self.read(text)[0], now=NOW) or {}

    def test_a_room_or_class_named_alone_gives_its_card(self):
        for said, shown in (('406 тоот', 'Сургалтын алба'), ('406', 'Сургалтын алба'), ('КУ-2 анги', 'Б.Цэцгэн'), ('КУ-2', '612')):
            with self.subTest(said=said):
                self.assertIn(shown, self.answer(said).get('answer') or '')

    def test_a_named_day_s_timetable_is_that_day_s_lessons(self):
        reply = self.answer('КУ-2 ангийн даваа гарагийн хуваарь')
        self.assertIn('Математик', reply['answer'])
        self.assertNotIn('Алгоритм', reply['answer'])

    def test_a_teacher_s_whole_week(self):
        reply = self.answer('А.Сарнай багшийн хуваарь ямар вэ?')
        self.assertEqual(reply['reason_code'], 'reception_teacher_week')
        self.assertIn('Пүрэв: 08:00-09:30 КУ-2 Алгоритм', reply['answer'])

    def test_a_list_of_topics_is_as_many_questions(self):
        self.assertEqual(len(self.read('Сургуулийн хаяг, ажлын цагийг хэлж өгөөч')), 2)
        self.assertEqual(len(self.read('Утас, имэйл, хаяг')), 2)          # one contact answer holds the phone and the e-mail
        # After a person the same words are about that person.
        self.assertEqual(len(self.read('Утас, имэйл, хаяг', previous='А.Сарнай багш хэн бэ?')), 1)

    def test_everyday_wordings(self):
        for said, meant in (('Төлбөрийн асуудал', 'Төлбөрийн асуудлаар хэнд хандах вэ?'),
                            ('Программ хангамжийн хөтөлбөрийн индекс хэд вэ?', 'Хэдэн мэргэжлээр сургадаг вэ?'),
                            ('Хамгийн том танхим хэдэн суудалтай вэ?', 'Лекцийн танхим')):
            with self.subTest(said=said):
                self.assertEqual(self.read(said), [meant])
        self.assertIn('Цахилгаан электроникийн инженерийн тэнхимийн эрхлэгч',
                      self.read('Цахилгааны инженерийн тэнхимийн эрхлэгч хэн бэ?')[0])


class RouterTests(unittest.TestCase):
    def test_a_fee_is_public_and_a_person_s_payment_is_not(self):
        for said in ('Оюутны дотуур байрны төлбөр хэд вэ?', 'Надад төлбөр хэд болохыг хэлээч', 'Оюутны сургалтын төлбөр хэд вэ?'):
            with self.subTest(said=said):
                self.assertFalse(personal_record_request(said))
        for said in ('Миний төлбөр хэд вэ?', 'Б.Бат оюутны төлбөр төлсөн үү?', 'Би өртэй юу, төлбөрийн үлдэгдэл хэд вэ?'):
            with self.subTest(said=said):
                self.assertTrue(personal_record_request(said))


class TextTests(unittest.TestCase):
    def test_programmes_are_counted_by_the_page_s_own_word(self):
        text = 'Сургалтын мэдээлэл:\n• Мэргэжлийн лаборатори олон бий.\n• Сургууль 5 хөтөлбөрөөр сургадаг.\n• Хичээл өдөр бүр орно.'
        self.assertTrue(direct_first('Хэдэн мэргэжлээр сургадаг вэ?', text).split('\n')[0].startswith(('• Сургууль 5', 'Сургууль 5')))

    def test_a_pointing_word_is_never_a_slip(self):
        self.assertIsNone(fix_names('түүнтэй багштай уулзаж болох уу', ['Түүхтэй', 'Сарнай']))
        self.assertIsNotNone(fix_names('Сарнаа багш хаана вэ', ['Сарнай']))

    def test_farewell(self):
        said = next(text for pattern, text in ChatRAG.CONVERSATION if pattern.fullmatch('за баяртай'))
        self.assertTrue(said.startswith('Баяртай'))
        self.assertFalse([text for pattern, text in ChatRAG.CONVERSATION if pattern.fullmatch('баяртай байна уу номын сан')])

    def test_scholarship_words_have_their_office(self):
        rules = json.loads((ROOT / 'config/referral.json').read_text(encoding='utf-8'))
        found = []

        def walk(node):
            if isinstance(node, dict):
                if isinstance(node.get('pattern'), str) and 'тэтгэл' in node['pattern']:
                    found.append(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(rules)
        self.assertTrue(any(re.search(node['pattern'], 'тэтгэлгийн тухай') for node in found))


if __name__ == '__main__':
    unittest.main()
