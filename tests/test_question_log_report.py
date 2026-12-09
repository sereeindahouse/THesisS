"""tools/question_log_report.py prints counts only, never a question's words (2026-12-09, report 3.7)."""
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

import question_log_report  # noqa: E402
from question_log import QuestionLog  # noqa: E402


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / 'config').mkdir()
        self.config = self.root / 'config' / 'question-log.json'
        self.config.write_text(json.dumps({'enabled': True, 'path': 'log/q.sqlite3', 'delete_by': '2027-04-30',
                                           'review_queue': True, 'retention_days': 30}), encoding='utf-8')
        self.now = datetime(2026, 12, 8, 3, 15, tzinfo=timezone.utc)      # 11:15 in Ulaanbaatar, Tuesday
        log = QuestionLog.from_config(self.root)
        log._now = lambda: self.now
        log.record('Сургалтын албаны утас 99112233 хэд вэ', {'answer': 'x', 'answer_kind': 'reception_table_lookup'})
        log.record('Дотуур байрны цонхны хөшиг өнгө', {'message': 'олдсонгүй'}, input_kind='voice')
        log.record('Жирэмсэн оюутан чөлөө авах уу', {'message': 'олдсонгүй'})
        self.log = log

    def tearDown(self):
        self.folder.cleanup()

    def run_report(self, *args):
        out = io.StringIO()
        code = question_log_report.main(['--root', str(self.root), *args], out=out, now=lambda: self.now)
        return code, out.getvalue()

    def test_counts_without_text(self):
        code, text = self.run_report()
        self.assertEqual(code, 0)
        self.assertIn('Нийт асуулт (эмзэг сэдэвгүй): 2', text)
        self.assertIn('2026-12-08: 2', text)
        self.assertIn('11: 2', text)
        self.assertIn('answered: 1', text)
        self.assertIn('not_found: 1', text)
        self.assertIn('reception_table_lookup: 1', text)
        self.assertIn('voice: 1', text)
        self.assertIn('2026-W50 pregnancy not_found: 1', text)
        self.assertIn('текстийг энд харуулахгүй): 1', text)
        for word in ('Сургалтын', 'Дотуур', 'хөшиг', 'Жирэмсэн', '99112233', '[утас]'):
            self.assertNotIn(word, text)

    def test_access_log_has_no_text(self):
        self.run_report('--purpose', 'туршилт')
        lines = (self.root / 'log' / 'access.jsonl').read_text(encoding='utf-8').splitlines()
        entry = json.loads(lines[-1])
        self.assertEqual((entry['action'], entry['purpose'], entry['rows'], entry['time']),
                         ('report', 'туршилт', 2, '2026-12-08T11:15'))
        self.assertNotIn('Дотуур', lines[-1])

    def test_purge_removes_old_rows(self):
        self.now += timedelta(days=31)
        code, text = self.run_report('--purge')
        self.assertEqual(code, 0)
        self.assertIn('Устгасан мөр:', text)
        self.assertIn('Нийт асуулт (эмзэг сэдэвгүй): 0', text)
        self.assertIn('текстийг энд харуулахгүй): 0', text)

    def test_purge_after_delete_by_removes_everything(self):
        self.now = datetime(2027, 5, 1, 2, 0, tzinfo=timezone.utc)
        code, text = self.run_report('--purge')
        self.assertEqual(code, 0)
        self.assertFalse((self.root / 'log' / 'q.sqlite3').exists())
        self.assertFalse((self.root / 'log' / 'access.jsonl').exists())
        self.assertIn('бүхэлд нь устгалаа', text)

    def test_no_file(self):
        self.config.write_text(json.dumps({'enabled': False, 'path': 'none/q.sqlite3'}), encoding='utf-8')
        code, text = self.run_report()
        self.assertEqual(code, 0)
        self.assertIn('алга', text)


if __name__ == '__main__':
    unittest.main()
