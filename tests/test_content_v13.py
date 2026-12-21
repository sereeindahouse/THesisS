"""Content v13 (12/21, g4-readable): the staff-count answer keeps only the office's count lines."""
import json
import unittest
from pathlib import Path

from validate_content import validate_content

ROOT = Path(__file__).resolve().parents[1]


DRAFT = ROOT / 'data' / 'content-draft-v13-20261221.json'   # local, not in git (like the earlier drafts)


@unittest.skipUnless(DRAFT.is_file(), 'the local content draft is not in this checkout')
class StaffCountAnswerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = json.loads((ROOT / 'data' / 'content-draft-v13-20261221.json').read_text(encoding='utf-8'))
        cls.faqs = {faq['faq_id']: faq for faq in cls.content['faqs']}
        cls.facts = {fact['fact_id']: fact for fact in cls.content['facts']}

    def test_the_content_is_valid(self):
        self.assertEqual(validate_content(self.content), [])

    def test_only_the_count_lines_of_the_office_answer_stay(self):
        faq = self.faqs['faq.school.staff_count']
        clauses = self.facts['v11.staff_count.1']['value']['published_clauses']
        bullets = [line.lstrip('• ').strip() for line in faq['answer'].split('\n') if line.startswith('•')]
        self.assertEqual(bullets, clauses)
        self.assertNotIn('ЕЭТ', faq['answer'])
        self.assertEqual(faq['fact_ids'], ['v11.staff_count.1'])
        self.assertTrue(all(ref['document_id'] == 'nmct-training-office-answers-20261204' for ref in faq['source_refs']))

    def test_no_other_stored_answer_changed(self):
        old = {faq['faq_id']: faq for faq in json.loads(
            (ROOT / 'data' / 'content-draft-v12c-20261210.json').read_text(encoding='utf-8'))['faqs']}
        changed = [faq_id for faq_id, faq in self.faqs.items() if old.get(faq_id) != faq]
        self.assertEqual(changed, ['faq.school.staff_count'])
        self.assertEqual(set(old), set(self.faqs))


if __name__ == '__main__':
    unittest.main()
