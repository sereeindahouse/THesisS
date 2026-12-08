"""Stored visitor questions: identifiers masked, nothing about the visitor kept, old records removed."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from question_log import QuestionLog, mask, outcome


class MaskTests(unittest.TestCase):
    def test_identifiers_are_masked(self):
        cases = {
            'Миний имэйл bat@example.com байна': ('Миний имэйл [имэйл] байна', ['email']),
            'Регистр УБ99112233 юм': ('Регистр [регистр] юм', ['register']),
            'регистр уб 99112233': ('регистр [регистр]', ['register']),
            'Утас 99112233 руу залга': ('Утас [утас] руу залга', ['phone']),
            'утас +976 9911 2233': ('утас [утас]', ['phone']),
            'дугаар 9911-2233': ('дугаар [утас]', ['phone']),
            'карт 4400 1234 5678 9012': ('карт [дугаар]', ['number']),
            'оюутны код 2024123': ('оюутны код [дугаар]', ['number']),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(mask(text), expected)

    def test_ordinary_numbers_stay(self):
        for text in ('2025-2026 оны элсэлт', '2025–2026 онд', '406 тоот хаана вэ', 'КУ-2 анги',
                     'Сургалтын төлбөр 8,280,000 төгрөг үү', '08:00-17:00 цагт', '2026.04.25-нд'):
            with self.subTest(text=text):
                self.assertEqual(mask(text), (text, []))


class OutcomeTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(outcome({'answer': 'Тийм.'}), 'answered')
        self.assertEqual(outcome({'parts': [{'answer': ''}, {'answer': 'Тийм.'}]}), 'answered')
        self.assertEqual(outcome({'clarification': {'question': 'Аль?'}}), 'clarify')
        self.assertEqual(outcome({'referral': {'text': 'Сургалтын алба'}}), 'referral')
        self.assertEqual(outcome({'message': 'олдсонгүй'}), 'not_found')


class LogTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / 'log' / 'q.sqlite3'
        self.now = datetime(2026, 12, 7, 12, 30, 45, tzinfo=timezone.utc)
        self.log = QuestionLog(self.path, retention_days=30, now=lambda: self.now, store_text=True)

    def tearDown(self):
        self.folder.cleanup()

    def test_record_keeps_only_the_masked_question_and_codes(self):
        result = {'answer': 'Сургалтын алба 406 тоотод.', 'route': 'C', 'reason_code': 'reception_service_lookup',
                  'answer_faq_id': None, 'referral': None}
        self.assertTrue(self.log.record('  Миний утас 99112233,  сургалтын алба хаана вэ? ', result, seconds=1.234,
                                        input_kind='voice', follow_up=True, release='r1'))
        row = self.log.rows()[0]
        self.assertEqual(row['question'], 'Миний утас [утас], сургалтын алба хаана вэ?')
        self.assertEqual((row['masked'], row['input'], row['follow_up'], row['outcome']), ('phone', 'voice', 1, 'answered'))
        self.assertEqual((row['asked_minute'], row['seconds'], row['release']), ('2026-12-07T12:30', 1.23, 'r1'))
        self.assertEqual(row['reason'], 'reception_service_lookup')
        with closing(sqlite3.connect(self.path)) as connection:
            columns = {name for (_, name, *_rest) in connection.execute('PRAGMA table_info(questions)')}
        self.assertFalse(columns & {'ip', 'address', 'user_agent', 'answer', 'cookie'})

    def test_old_records_are_removed(self):
        self.log.record('Хуучин асуулт', {'answer': 'x'})
        self.now = self.now + timedelta(days=31)
        self.log.record('Шинэ асуулт', {'answer': 'x'})
        self.assertEqual([row['question'] for row in self.log.rows()], ['Шинэ асуулт'])

    def test_without_store_text_the_words_are_not_kept(self):
        log = QuestionLog(Path(self.folder.name) / 'b1.sqlite3', now=lambda: self.now)
        self.assertTrue(log.record('Сургалтын төлбөр хэд вэ?', {'answer': 'x', 'route': 'B'}))
        row = log.rows()[0]
        self.assertEqual((row['question'], row['outcome'], row['route']), ('', 'answered', 'B'))

    def test_fixed_deletion_date_removes_everything(self):
        log = QuestionLog(Path(self.folder.name) / 'd.sqlite3', now=lambda: self.now, store_text=True, delete_by='2026-12-31')
        log.record('Асуулт', {'answer': 'x'})
        self.now = datetime(2026, 12, 31, 9, 0, tzinfo=timezone.utc)
        self.assertFalse(log.record('Дараагийн асуулт', {'answer': 'x'}))
        self.assertEqual(log.rows(), [])

    def test_failure_never_reaches_the_reply(self):
        self.log.path = Path(self.folder.name)  # a folder, not a database file
        self.assertFalse(self.log.record('Асуулт', {'answer': 'x'}))

    def test_switched_off_by_default(self):
        root = Path(self.folder.name)
        log = QuestionLog.from_config(root)
        self.assertFalse(log.enabled)
        self.assertFalse(log.record('Асуулт', {'answer': 'x'}))
        (root / 'config').mkdir()
        (root / 'config' / 'question-log.json').write_text(json.dumps({'enabled': True, 'path': 'q.sqlite3',
                                                                      'retention_days': 10}), encoding='utf-8')
        on = QuestionLog.from_config(root)
        self.assertTrue(on.enabled and on.record('Асуулт', {'answer': 'x'}))
        self.assertTrue((root / 'q.sqlite3').is_file())


if __name__ == '__main__':
    unittest.main()
