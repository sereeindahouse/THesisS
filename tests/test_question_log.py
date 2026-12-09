"""Visitor question log (2026-12-09, reports/Асуулт хадгалах судалгаа 2026-12-08.md 3.3–3.7, 3.11 step 3).

Every sentence here is made up (3.4 «Тест»: synthetic only, no real visitor question). The masking results are
a development check of the rules, not proof that masking is complete.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from question_log import QuestionLog, load_settings, mask, outcome, sensitive_topics

# The 17 sentences of the 12/08 check (report section 1), with what the rules must now give.
REPORT_17 = {
    'Бат-Эрдэнэ багш хаана байна': ('Бат-Эрдэнэ багш хаана байна', []),     # M11: not found automatically
    'Б.Болдоос асуух уу': ('[нэр] асуух уу', ['name']),
    'Хүү маань чихрийн шижинтэй, дотуур байранд орж болох уу':
        ('Хүү маань чихрийн шижинтэй, дотуур байранд орж болох уу', []),   # M10 drops it instead (below)
    'facebook.com/bat.erdene руу бичээрэй': ('[холбоос] руу бичээрэй', ['link']),
    '@bat_erdene': ('[хаяг]', ['handle']),
    'УA12345678 регистртэй': ('[регистр] регистртэй', ['register']),
    'UA12345678 регистртэй': ('[регистр] регистртэй', ['register']),
    'УБ12345678 регистртэй': ('[регистр] регистртэй', ['register']),
    'утас 99-11-22-33': ('утас [утас]', ['phone']),
    'утас 9911 22 33': ('утас [утас]', ['phone']),
    'утас 99112233': ('утас [утас]', ['phone']),
    'Төлбөр 1 200 000 төгрөг уу': ('Төлбөр 1 200 000 төгрөг уу', []),
    'төлбөр 350000': ('төлбөр 350000', []),
    'Сургалтын төлбөр 2 400 000₮': ('Сургалтын төлбөр 2 400 000₮', []),
    'oyu@gmail.com': ('[имэйл]', ['email']),
    '+976 9911 2233': ('[утас]', ['phone']),
    '2025-2026 оны хичээл': ('2025-2026 оны хичээл', []),
}

# More synthetic sentences, rule by rule.
MORE = {
    # M1 e-mail
    'Миний имэйл bat@example.com байна': ('Миний имэйл [имэйл] байна', ['email']),
    'bold.bat+test@mail.mn руу явуул': ('[имэйл] руу явуул', ['email']),
    'захирал@nmct.edu.mn хаяг уу': ('[имэйл] хаяг уу', ['email']),
    # M2 links; the school's own site stays
    'https://bit.ly/abc?': ('[холбоос]?', ['link']),
    'http://example.org/a/b дээр байна': ('[холбоос] дээр байна', ['link']),
    'www.facebook.com/bold.b хуудас': ('[холбоос] хуудас', ['link']),
    'instagram.com/bat_99 руу': ('[холбоос] руу', ['link']),
    't.me/batbold-д бичнэ үү': ('[холбоос] бичнэ үү', ['link']),
    'https://nmct.edu.mn/news хуудас': ('https://nmct.edu.mn/news хуудас', []),
    'www.nmct.edu.mn': ('www.nmct.edu.mn', []),
    # M3 handles
    'Миний хаяг @bold.bat.': ('Миний хаяг [хаяг].', ['handle']),
    'инстаграм @сараа_99 дээр': ('инстаграм [хаяг] дээр', ['handle']),
    # M4 registers: Latin, Cyrillic, mixed, with a space or hyphen, any case
    'регистр уб 99112233': ('регистр [регистр]', ['register']),
    'Регистр УБ99112233 юм': ('Регистр [регистр] юм', ['register']),
    'рд: ЧЕ-01234567': ('рд: [регистр]', ['register']),
    'ua 12345678 гэж бичсэн': ('[регистр] гэж бичсэн', ['register']),
    'Аa12345678 регистр': ('[регистр] регистр', ['register']),
    # M5 +976
    'утас +976 9911 2233': ('утас [утас]', ['phone']),
    '+976-88112233 руу': ('[утас] руу', ['phone']),
    # M6 nine or more digits
    'карт 4400 1234 5678 9012': ('карт [дугаар]', ['number']),
    'данс 5012345678 руу шилжүүлэх үү': ('данс [дугаар] руу шилжүүлэх үү', ['number']),
    # M7 eight digits, any grouping
    'дугаар 9911-2233': ('дугаар [утас]', ['phone']),
    '99 112 233 руу залга': ('[утас] руу залга', ['phone']),
    '8811-22-33 гэсэн утас': ('[утас] гэсэн утас', ['phone']),
    # M8 six or seven digits
    'оюутны код 2024123': ('оюутны код [дугаар]', ['number']),
    'сурагчийн дугаар 123456 уу': ('сурагчийн дугаар [дугаар] уу', ['number']),
    # money exemption and its stated limit
    'Сургалтын төлбөр 8,280,000 төгрөг үү': ('Сургалтын төлбөр 8,280,000 төгрөг үү', []),
    'дотуур байр 450000 төг уу': ('дотуур байр 450000 төг уу', []),
    'тэтгэлэг 1 500 000 мянга биш': ('тэтгэлэг 1 500 000 мянга биш', []),
    '12 000 000 төгрөг': ('12 000 000 төгрөг', []),
    'төлбөрийн хэмжээ 2400000 уу': ('төлбөрийн хэмжээ 2400000 уу', []),
    'төлбөр 12000000': ('төлбөр [утас]', ['phone']),           # 3.4 limit: an 8-digit amount without a currency
    # M9 «Б.Болд» names with case endings; staff names kept only when given
    'Б.Болд багш хаана': ('[нэр] багш хаана', ['name']),
    'Б. Бат-Эрдэнэ багш': ('[нэр] багш', ['name']),
    'О.Сарантуяагаас асуу': ('[нэр] асуу', ['name']),
    # things that must stay
    '406 тоот хаана вэ': ('406 тоот хаана вэ', []),
    'КУ-2 анги': ('КУ-2 анги', []),
    'ТТ-21 ангийн хуваарь': ('ТТ-21 ангийн хуваарь', []),
    '2025–2026 онд': ('2025–2026 онд', []),
    '2024-2025 оны төгсөгчид': ('2024-2025 оны төгсөгчид', []),
    '08:00-17:00 цагт': ('08:00-17:00 цагт', []),
    '2026.04.25-нд': ('2026.04.25-нд', []),
    '3 дугаар байр': ('3 дугаар байр', []),
    'Номын сан 12:30-аас нээх үү': ('Номын сан 12:30-аас нээх үү', []),
}


# 2026-12-09 review: separators, money words, names and addresses the first rules missed (all made up).
REVIEW_1209 = {
    'Утас 9911 - 2233 руу залга': ('Утас [утас] руу залга', ['phone']),
    'Утас 9911.2233': ('Утас [утас]', ['phone']),
    'Утас 99.11.22.33': ('Утас [утас]', ['phone']),
    'Утас 9911–2233': ('Утас [утас]', ['phone']),
    'Утас 9911/2233': ('Утас [утас]', ['phone']),
    'Миний утас 99112233 саяхан солигдсон': ('Миний утас [утас] саяхан солигдсон', ['phone']),
    '99112233 мянган': ('[утас] мянган', ['phone']),
    'утас 8811 2233 мянга удаа залгасан': ('утас [утас] мянга удаа залгасан', ['phone']),
    'төлбөр төлөх 97699112233': ('төлбөр төлөх [дугаар]', ['number']),
    'б.болд хаана': ('[нэр] хаана', ['name']),
    'B.Bold багш хаана байна': ('[нэр] багш хаана байна', ['name']),
    'bat@gmail руу бичээрэй': ('[имэйл] руу бичээрэй', ['email']),
    # still kept: dates, school years, money and the «ж.нь» abbreviation
    '2026-12-09-нд ирэх үү': ('2026-12-09-нд ирэх үү', []),
    '2026.12.09': ('2026.12.09', []),
    '2025 2026 оны хичээлийн жил': ('2025 2026 оны хичээлийн жил', []),
    '2025 2026 99112233': ('2025 2026 [утас]', ['phone']),
    '350 000 мянган төгрөг': ('350 000 мянган төгрөг', []),
    '1 200 сая': ('1 200 сая', []),
    'ж.нь номын сан': ('ж.нь номын сан', []),
}


class MaskTests(unittest.TestCase):
    def test_enough_synthetic_sentences(self):
        self.assertGreaterEqual(len(REPORT_17) + len(MORE), 50)
        self.assertEqual(len(REPORT_17), 17)

    def test_report_sentences(self):
        for text, expected in REPORT_17.items():
            with self.subTest(text=text):
                self.assertEqual(mask(text), expected)

    def test_rules(self):
        for text, expected in MORE.items():
            with self.subTest(text=text):
                self.assertEqual(mask(text), expected)

    def test_review_1209(self):
        for text, expected in REVIEW_1209.items():
            with self.subTest(text=text):
                self.assertEqual(mask(text), expected)

    def test_staff_name_stays_when_known(self):
        self.assertEqual(mask('Б.Болдоос асуух уу', keep_names=['Болд']), ('Б.Болдоос асуух уу', []))
        self.assertEqual(mask('Б.Батаас асуух уу', keep_names=['Болд']), ('[нэр] асуух уу', ['name']))


class SensitiveTests(unittest.TestCase):
    def test_topics(self):
        cases = {
            'Хүү маань чихрийн шижинтэй, дотуур байранд орж болох уу': ['health'],
            'Жирэмсэн оюутан чөлөө авч болох уу': ['pregnancy'],
            'хөгжлийн бэрхшээлтэй элсэгчид хөнгөлөлт бий юу': ['disability'],
            'Шашны байгууллагаас тэтгэлэг авч болох уу': ['religion'],
            'Сэтгэлзүйн зөвлөгөө хаана авах вэ': [],          # not in the list: an accepted miss (3.4 M10)
            'шашин шүтлэгээс болж хувцас өмсөх үү': ['religion'],
            'Ял шийтгэлгүй тодорхойлолт хэрэгтэй юу': ['criminal_record'],
            'эмнэлгийн хуудас хаана өгөх вэ': ['health'],
            'ДОХ-ын шинжилгээ': ['health'],
            'Хоёр мэргэжлийн ялгаа юу вэ': [],
            'дохио өгөх үү': [],
            'Эмч мэргэжил байна уу': [],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(sensitive_topics(text), expected)


class OutcomeTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(outcome({'answer': 'Тийм.'}), 'answered')
        self.assertEqual(outcome({'parts': [{'answer': ''}, {'answer': 'Тийм.'}]}), 'answered')
        self.assertEqual(outcome({'clarification': {'question': 'Аль?'}}), 'clarify')
        self.assertEqual(outcome({'referral': {'text': 'Сургалтын алба'}}), 'referral')
        self.assertEqual(outcome({'message': 'олдсонгүй'}), 'not_found')


def _tables(path):
    with closing(sqlite3.connect(path)) as connection:
        return {table: {row[1] for row in connection.execute(f'PRAGMA table_info({table})')}
                for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _all_text(path):
    """Every stored value as one string (to prove a question's words are nowhere)."""
    with closing(sqlite3.connect(path)) as connection:
        values = []
        for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
            for row in connection.execute(f'SELECT * FROM {table}'):
                values.extend(str(value) for value in row)
    return ' '.join(values)


class LogTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.path = self.root / 'log' / 'q.sqlite3'
        # 2026-12-07 23:30 UTC = Tuesday 2026-12-08 07:30 in Ulaanbaatar.
        self.now = datetime(2026, 12, 7, 23, 30, 45, tzinfo=timezone.utc)
        self.log = QuestionLog(self.path, now=lambda: self.now, delete_by='2027-04-30')

    def tearDown(self):
        self.folder.cleanup()

    def test_main_table_has_no_text_and_hour_in_ulaanbaatar(self):
        result = {'answer': 'Сургалтын алба 406 тоотод.', 'route': 'C', 'reason_code': 'reception_service_lookup',
                  'answer_faq_id': None, 'answer_kind': 'reception_table_lookup', 'referral': None}
        self.assertTrue(self.log.record('  Миний утас 99112233,  сургалтын алба хаана вэ? ', result, seconds=1.234,
                                        input_kind='voice', follow_up=True, release='r1', notice_version='v1'))
        row = self.log.rows()[0]
        self.assertEqual((row['asked_hour'], row['weekday']), ('2026-12-08T07', 2))
        self.assertEqual((row['input'], row['follow_up'], row['outcome'], row['route']), ('voice', 1, 'answered', 'C'))
        self.assertEqual((row['reason'], row['answer_kind'], row['seconds'], row['release'], row['notice_version']),
                         ('reception_service_lookup', 'reception_table_lookup', 1.23, 'r1', 'v1'))
        columns = _tables(self.path)['questions']
        self.assertFalse(columns & {'question', 'masked', 'asked_minute', 'ip', 'address', 'user_agent', 'answer',
                                    'cookie', 'session'})
        stored = _all_text(self.path)
        self.assertNotIn('сургалтын алба', stored.lower())
        self.assertNotIn('99112233', stored)
        self.assertEqual(self.log.review_count(), 0)

    def test_store_text_alone_keeps_no_text(self):
        log = QuestionLog(self.root / 'st.sqlite3', now=lambda: self.now, store_text=True, delete_by='2027-04-30')
        self.assertTrue(log.record('Дотуур байрны төлбөр хэд вэ?', {'message': 'олдсонгүй'}))
        self.assertNotIn('Дотуур', _all_text(log.path))
        self.assertEqual(log.review_count(), 0)

    def test_review_queue_only_masked_not_found_and_unlinked(self):
        log = QuestionLog(self.root / 'b2.sqlite3', now=lambda: self.now, delete_by='2027-04-30', review_queue=True)
        log.record('Дотуур байрны төлбөрийг сараар төлж болох уу, утас 99112233', {'message': 'олдсонгүй'})
        log.record('Номын сан хэдэн цагт хаадаг вэ', {'answer': '17:00'})
        log.record('Хүү маань чихрийн шижинтэй, байранд орох уу', {'message': 'олдсонгүй'})
        rows = log.review_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['question'], 'Дотуур байрны төлбөрийг сараар төлж болох уу, утас [утас]')
        self.assertEqual((rows[0]['masked'], rows[0]['asked_week'], rows[0]['outcome']), ('phone', '2026-W50', 'not_found'))
        self.assertNotIn('id', _tables(log.path)['review_queue'])
        self.assertNotIn('asked_date', _tables(log.path)['review_queue'])     # the week only (2026-12-09)
        self.assertNotIn('шижин', _all_text(log.path))
        # Kept for at most review_days (14) days.
        self.now += timedelta(days=14)
        log.record('Шинэ асуулт', {'answer': 'x'})
        self.assertEqual(log.review_count(), 0)

    def test_an_old_by_day_review_table_is_dropped(self):
        path = self.root / 'old.sqlite3'
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute('CREATE TABLE review_queue (key TEXT PRIMARY KEY, asked_date TEXT NOT NULL, '
                               'question TEXT NOT NULL, masked TEXT NOT NULL, outcome TEXT NOT NULL, '
                               'flagged_by_visitor INTEGER NOT NULL DEFAULT 0, notice_version TEXT) WITHOUT ROWID')
            connection.execute("INSERT INTO review_queue VALUES ('k', '2026-12-07', 'Хуучин асуулт', '', 'not_found', 0, NULL)")
        log = QuestionLog(path, now=lambda: self.now, delete_by='2027-04-30', review_queue=True)
        self.assertNotIn('Хуучин', _all_text(path))
        log.record('Өөр асуулт', {'message': 'x'})
        self.assertEqual(log.review_rows()[0]['asked_week'], '2026-W50')

    def test_sensitive_question_gets_only_a_weekly_count(self):
        result = {'answer': 'Байрны журам ...'}
        self.assertTrue(self.log.record('Хүү маань чихрийн шижинтэй, дотуур байранд орж болох уу', result))
        self.assertTrue(self.log.record('Жирэмсэн оюутан чөлөө авч болох уу', {'message': 'олдсонгүй'}))
        self.assertTrue(self.log.record('Жирэмсэн бол яах вэ', {'message': 'олдсонгүй'}))
        self.assertEqual(self.log.rows(), [])
        self.assertEqual(self.log.topic_counts(), [
            dict(week='2026-W50', topic='health', outcome='answered', n=1),
            dict(week='2026-W50', topic='pregnancy', outcome='not_found', n=2)])

    def test_sensitive_word_in_the_latin_reading_counts_too(self):
        self.log.record('jiremsen oyutan', {'message': 'x', 'latin_script': {'read_as': 'жирэмсэн оюутан'}})
        self.assertEqual(self.log.rows(), [])
        self.assertEqual(self.log.topic_counts()[0]['topic'], 'pregnancy')

    def test_no_log_writes_nothing(self):
        self.assertFalse(self.log.record('Сургалтын төлбөр хэд вэ?', {'answer': 'x'}, no_log=True))
        self.assertEqual((self.log.rows(), self.log.topic_counts(), self.log.opt_out_counts()), ([], [], []))
        self.assertFalse(self.log.record('Жирэмсэн оюутан', {'answer': 'x'}, no_log=True))
        self.assertEqual(self.log.topic_counts(), [])

    def test_no_log_day_count_only_when_switched_on(self):
        log = QuestionLog(self.root / 'o.sqlite3', now=lambda: self.now, delete_by='2027-04-30', count_opt_outs=True,
                          review_queue=True)
        log.record('Сургалтын төлбөр хэд вэ?', {'message': 'x'}, no_log=True)
        log.record('Өөр асуулт', {'message': 'x'}, no_log=True)
        self.assertEqual(log.opt_out_counts(), [dict(day='2026-12-08', n=2)])
        self.assertEqual((log.rows(), log.review_count()), ([], 0))
        self.assertNotIn('Сургалтын', _all_text(log.path))

    def test_retention_purges_on_the_first_record_of_a_new_day(self):
        log = QuestionLog(self.root / 'r.sqlite3', retention_days=30, now=lambda: self.now, delete_by='2027-04-30')
        log.record('Хуучин асуулт', {'answer': 'x', 'route': 'A'})
        self.now += timedelta(days=31)
        log.record('Шинэ асуулт', {'answer': 'x', 'route': 'B'})
        self.assertEqual([row['route'] for row in log.rows()], ['B'])

    def test_without_retention_rows_stay_until_delete_by(self):
        self.log.record('Асуулт', {'answer': 'x'})
        self.now += timedelta(days=60)
        self.log.record('Асуулт', {'answer': 'x'})
        self.assertEqual(len(self.log.rows()), 2)

    def test_delete_by_stops_writing_and_removes_the_file(self):
        self.log.record('Асуулт', {'answer': 'x'})
        self.log.record('Жирэмсэн оюутан', {'answer': 'x'})
        (self.path.parent / 'access.jsonl').write_text('{}\n', encoding='utf-8')
        self.now = datetime(2026, 12, 31, 9, 0, tzinfo=timezone.utc)
        later = QuestionLog(self.path, now=lambda: self.now, delete_by='2026-12-31')   # the next open
        self.assertFalse(self.path.exists())
        self.assertFalse((self.path.parent / 'access.jsonl').exists())
        self.assertFalse(later.recording)
        self.assertFalse(later.record('Дараагийн асуулт', {'answer': 'x'}))
        self.assertFalse(self.path.exists())
        self.assertEqual(later.rows(), [])

    def test_delete_by_in_ulaanbaatar_time(self):
        # 2026-12-30 16:30 UTC is already 2026-12-31 in Ulaanbaatar.
        log = QuestionLog(self.root / 'u.sqlite3', now=lambda: self.now, delete_by='2026-12-31')
        self.now = datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        self.assertFalse(log.record('Асуулт', {'answer': 'x'}))

    def test_sqlite_settings(self):
        self.log.record('Асуулт', {'answer': 'x'})
        with closing(self.log._connect()) as connection:
            self.assertEqual(connection.execute('PRAGMA secure_delete').fetchone()[0], 1)
            self.assertEqual(connection.execute('PRAGMA journal_mode').fetchone()[0].lower(), 'delete')
        self.assertFalse(Path(f'{self.path}-wal').exists())

    def test_old_table_with_text_is_dropped(self):
        old = self.root / 'old.sqlite3'
        with closing(sqlite3.connect(old)) as connection, connection:
            connection.execute('CREATE TABLE questions (id INTEGER PRIMARY KEY, asked_minute TEXT, question TEXT)')
            connection.execute("INSERT INTO questions (asked_minute, question) VALUES ('2026-12-07T10:00', 'Хуучин')")
        log = QuestionLog(old, now=lambda: self.now, delete_by='2027-04-30')
        self.assertTrue(log.record('Асуулт', {'answer': 'x'}))
        self.assertNotIn('Хуучин', _all_text(old))

    def test_failure_never_reaches_the_reply(self):
        self.log.path = self.root                    # a folder, not a database file
        self.assertFalse(self.log.record('Асуулт', {'answer': 'x'}))
        self.assertFalse(self.log.record('Асуулт', None))

    def test_switched_off_by_default_and_needs_delete_by(self):
        log = QuestionLog.from_config(self.root)
        self.assertFalse(log.enabled)
        self.assertFalse(log.record('Асуулт', {'answer': 'x'}))
        (self.root / 'config').mkdir()
        file = self.root / 'config' / 'question-log.json'
        file.write_text(json.dumps({'enabled': True, 'path': 'q.sqlite3'}), encoding='utf-8')
        with self.assertRaises(ValueError):
            QuestionLog.from_config(self.root)
        file.write_text(json.dumps({'enabled': True, 'path': 'q.sqlite3', 'delete_by': '2099-01-01'}), encoding='utf-8')
        with self.assertRaises(ValueError):
            QuestionLog.from_config(self.root, outbound_text=True)
        on = QuestionLog.from_config(self.root)
        self.assertTrue(on.enabled and on.record('Асуулт', {'answer': 'x'}))
        self.assertTrue((self.root / 'q.sqlite3').is_file())
        file.write_text(json.dumps({'enabled': True, 'delete_by': '2099-01-01', 'review_days': 30}), encoding='utf-8')
        with self.assertRaises(ValueError):
            load_settings(self.root)

    def test_repository_config_stays_off(self):
        settings = load_settings(Path(__file__).resolve().parents[1])
        self.assertFalse(settings['enabled'])
        self.assertFalse(settings['review_queue'])
        self.assertFalse(settings['count_opt_outs'])


if __name__ == '__main__':
    unittest.main()
