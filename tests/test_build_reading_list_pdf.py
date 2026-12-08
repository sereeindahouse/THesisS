import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_reading_list_pdf as reading_list     # noqa: E402


class ReadingListTests(unittest.TestCase):
    def test_a_cell_loses_its_links_and_keeps_the_first_address(self):
        text, url = reading_list.plain('🆕 RAG16: Bruch, Gai (2023) — *Fusion* ([эх](https://arxiv.org/abs/2210.11934)) · [хөтөч](../papers/x.md)')
        self.assertEqual(text, 'RAG16: Bruch, Gai (2023) — Fusion (эх) · хөтөч')
        self.assertEqual(url, 'https://arxiv.org/abs/2210.11934')

    def test_first_author_needs_a_code_a_name_and_a_year(self):
        self.assertEqual(reading_list.first_author('RAG16: Bruch, Gai, Ingber (2023) — An Analysis'), ('bruch', '2023'))
        self.assertEqual(reading_list.first_author('MON03: Б. Батням, Ц. Лхамролом (2023) — Программ'), ('батням', '2023'))
        self.assertEqual(reading_list.first_author('CAMP03: Tao et al. (2025) — ALOHA'), ('tao', '2025'))
        self.assertIsNone(reading_list.first_author('Whisper (STT01)'))

    def test_tex_escapes_the_characters_latex_reads_as_commands(self):
        self.assertEqual(reading_list.tex('50% & a_b #1'), r'50\% \& a\_b \#1')

    def test_the_real_plan_has_read_and_unread_rows(self):
        rows = reading_list.rows()
        self.assertGreaterEqual(len(rows), 40)
        self.assertTrue(any(row['read'] for row in rows))
        self.assertTrue(any(not row['read'] for row in rows))
        self.assertTrue(all(row['week'] and row['title'] for row in rows))


if __name__ == '__main__':
    unittest.main()
