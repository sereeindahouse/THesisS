"""Content v20 (12/30): the answers to the training office's 30 questions say first what was asked, and nothing of another question."""
import json
import re
import unittest
from pathlib import Path

from validate_content import validate_content

ROOT = Path(__file__).resolve().parents[1]
DRAFT, BEFORE = ROOT / 'data' / 'content-draft-v20-20261230.json', ROOT / 'data' / 'content-draft-v19-20261227.json'   # local, not in git


@unittest.skipUnless(DRAFT.is_file() and BEFORE.is_file(), 'the local content drafts are not in this checkout')
class OfficeAnswersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = json.loads(DRAFT.read_text(encoding='utf-8'))
        before = {faq['faq_id']: faq for faq in json.loads(BEFORE.read_text(encoding='utf-8'))['faqs']}
        cls.faqs = {faq['faq_id']: faq for faq in cls.content['faqs']}
        cls.changed = {faq_id: faq for faq_id, faq in cls.faqs.items() if before.get(faq_id, {}).get('answer') != faq['answer']}
        cls.before = before

    def test_the_content_is_valid_and_nothing_was_lost(self):
        self.assertEqual(validate_content(self.content), [])
        self.assertLessEqual(set(self.before), set(self.faqs))
        self.assertGreaterEqual(len(self.changed), 40)

    def test_the_answer_comes_first_and_no_line_lost_its_subject(self):
        for faq_id, faq in self.changed.items():
            lines = faq['answer'].split('\n')
            with self.subTest(faq_id):
                self.assertFalse(lines[0].startswith('•'))
                self.assertTrue(not lines[0].endswith(':') or re.search(r'\d+ (?:мэргэжлээр|тэнхимтэй)', lines[0]), lines[0])
                self.assertIsNone(re.search(r'(?m)^•\s*(?:Энэ нь|Төв нь|Сургууль тухайн|Дээрх)(?!\w)', faq['answer']))
                self.assertNotIn('элсүүлсэн', faq['answer'])

    def test_what_belongs_to_another_question_is_gone(self):
        self.assertNotIn('гэрчилгээ', self.faqs['faq.study.general_entrance_exam']['answer'])
        self.assertNotIn('ЭЕШ', self.faqs['faq.admission.degree.2026_2027']['answer'])
        self.assertNotIn('спорт заал', self.faqs['faq.school.versus_shine_mongol_school']['answer'])
        self.assertNotIn('заах аргын нэгдэл', self.faqs['faq.office.japanese_hours']['answer'])

    def test_the_laboratories_stand_by_profession(self):
        answer = self.faqs['faq.office.professional_labs']['answer']
        for profession in ('Цахилгаан', 'Механик', 'Барилга', 'Хими', 'Компьютерын ухаан'):
            self.assertRegex(answer, rf'(?m)^• {profession}[^\n]*:')


if __name__ == '__main__':
    unittest.main()
