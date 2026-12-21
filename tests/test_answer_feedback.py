"""«Тус болсон уу?» / «Хариулт буруу, дутуу» (2026-12-21, board U1214-2, U1214-3): a week's count, never text."""
from contextlib import closing
from datetime import date, datetime, timezone
import http.client
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

import answer_feedback
from answer_feedback import AnswerFeedback
import chat_server
from question_log import QuestionLog
from tests.test_chat_server import FakeQuestionLog, FakeRAG, FakeTeachers, FakeVoice

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 21, 4, 0, tzinfo=timezone.utc)          # Monday 12:00 in Ulaanbaatar, ISO week 52
ANSWER = dict(route='A', answer='Номын сан 3 давхарт.', answer_kind='stored_faq', reason_code='x')


class Clock:
    def __init__(self):
        self.value = 1000.0

    def __call__(self):
        return self.value


class FeedbackUnit(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / 'log' / 'feedback.sqlite3'
        self.clock = Clock()
        self.rating = AnswerFeedback(self.path, now=lambda: NOW, clock=self.clock)

    def tearDown(self):
        self.dir.cleanup()

    def test_no_file_until_the_first_rating(self):
        token = self.rating.issue(ANSWER)
        self.assertRegex(token, r'^[0-9a-f]{32}$')
        self.assertFalse(self.path.exists())
        self.assertEqual(self.rating.mark(token, 'helpful'), (True, None))
        self.assertTrue(self.path.exists())

    def test_counts_hold_no_text_and_one_vote_per_answer(self):
        token = self.rating.issue(dict(ANSWER), 'Номын сан хаана байдаг вэ?')
        self.assertEqual(self.rating.mark(token, 'wrong')[0], True)
        self.assertEqual(self.rating.mark(token, 'helpful'), (False, None))     # the token is used up
        for choice in ('helpful', 'helpful', 'incomplete', 'other'):
            self.rating.mark(self.rating.issue(ANSWER), choice)
        rows = self.rating.counts()
        self.assertEqual({(r['verdict'], r['reason']): r['n'] for r in rows},
                         {('helpful', ''): 2, ('not_helpful', 'wrong'): 1, ('not_helpful', 'incomplete'): 1,
                          ('not_helpful', 'other'): 1})
        self.assertEqual({r['week'] for r in rows}, {'2026-W52'})
        self.assertEqual({r['outcome'] for r in rows}, {'answered'})
        raw = self.path.read_bytes()
        self.assertNotIn('Номын сан'.encode('utf-8'), raw)
        self.assertNotIn('давхарт'.encode('utf-8'), raw)
        with closing(sqlite3.connect(self.path)) as connection:
            columns = [row[1] for row in connection.execute('PRAGMA table_info(feedback_counts)')]
        self.assertEqual(columns, ['week', 'verdict', 'reason', 'outcome', 'route', 'answer_kind', 'n'])

    def test_wrong_returns_the_held_question_only_when_one_was_held(self):
        held = self.rating.issue(ANSWER, 'Номын сан хаана байдаг вэ?')
        self.assertEqual(self.rating.mark(held, 'incomplete'), (True, ('Номын сан хаана байдаг вэ?', 'answered')))
        held = self.rating.issue(ANSWER, 'Номын сан хаана байдаг вэ?')
        self.assertEqual(self.rating.mark(held, 'helpful'), (True, None))
        self.assertEqual(self.rating.mark(self.rating.issue(ANSWER), 'wrong'), (True, None))
        sensitive = self.rating.issue(ANSWER, 'Жирэмсэн оюутан чөлөө авч болох уу?')
        self.assertEqual(self.rating.mark(sensitive, 'wrong'), (True, None))

    def test_old_tokens_are_forgotten(self):
        token = self.rating.issue(ANSWER)
        self.clock.value += 61 * 60
        self.assertEqual(self.rating.mark(token, 'helpful'), (False, None))
        self.assertEqual(self.rating.counts(), [])

    def test_bad_input_is_refused(self):
        with self.assertRaises(ValueError):
            self.rating.mark('not-a-token', 'helpful')
        with self.assertRaises(ValueError):
            self.rating.mark(self.rating.issue(ANSWER), 'great')
        self.assertEqual(self.rating.mark('0' * 32, 'helpful'), (False, None))

    def test_no_token_for_a_crisis_reply_or_when_off(self):
        self.assertIsNone(self.rating.issue(dict(ANSWER, reason_code='safety_support')))
        off = AnswerFeedback(self.path, enabled=False)
        self.assertIsNone(off.issue(ANSWER))
        self.assertEqual(off.state(), {'enabled': False})

    def test_past_delete_by_writes_nothing_and_removes_the_file(self):
        self.rating.mark(self.rating.issue(ANSWER), 'helpful')
        self.assertTrue(self.path.exists())
        late = AnswerFeedback(self.path, delete_by=date(2026, 12, 21), now=lambda: NOW)
        self.assertFalse(self.path.exists())
        self.assertIsNone(late.issue(ANSWER))
        self.assertEqual(late.state(), {'enabled': False})

    def test_settings_are_checked(self):
        root = Path(self.dir.name)
        (root / 'config').mkdir()
        self.assertFalse(answer_feedback.load_settings(root)['enabled'])     # no file -> off
        (root / 'config/answer-feedback.json').write_text('{"enabled": "yes"}', encoding='utf-8')
        with self.assertRaises(ValueError):
            answer_feedback.load_settings(root)
        (root / 'config/answer-feedback.json').write_text('{"enabled": true, "token_minutes": 0}', encoding='utf-8')
        with self.assertRaises(ValueError):
            answer_feedback.load_settings(root)

    def test_the_repository_switches_it_on_without_text(self):
        settings = answer_feedback.load_settings(ROOT)
        self.assertTrue(settings['enabled'])
        self.assertTrue(str(settings['path']).replace('\\', '/').endswith('runtime/question-log/feedback.sqlite3'))


class FlagToReviewQueue(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def test_flag_goes_to_the_masked_queue_only_when_it_is_on(self):
        path = Path(self.dir.name) / 'q.sqlite3'
        off = QuestionLog(path, delete_by=date(2027, 6, 30), now=lambda: NOW)
        self.assertFalse(off.flag('Утас 99112233 юу вэ?', 'answered'))
        on = QuestionLog(path, delete_by=date(2027, 6, 30), now=lambda: NOW, review_queue=True)
        self.assertTrue(on.flag('Миний утас 99112233, номын сан хаана вэ?', 'answered'))
        self.assertFalse(on.flag('Жирэмсэн бол чөлөө авах уу?', 'answered'))
        rows = on.review_rows()
        self.assertEqual(len(rows), 1)
        self.assertNotIn('99112233', rows[0]['question'])
        self.assertEqual(rows[0]['flagged_by_visitor'], 1)
        self.assertEqual(on.rows(), [])                     # no main-table row: the question was counted when asked


class FeedbackServer(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.rating = AnswerFeedback(Path(self.dir.name) / 'feedback.sqlite3', now=lambda: NOW)
        self.log = FakeQuestionLog(True)
        self.server = chat_server.make_server(port=0, project_root=ROOT, voice_service=FakeVoice(), rag_service=FakeRAG(),
                                              teacher_service=FakeTeachers(), question_log_service=self.log,
                                              feedback_service=self.rating)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.dir.cleanup()

    def post(self, path, body):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            connection.request('POST', path, body=json.dumps(body).encode('utf-8'), headers={'Content-Type': 'application/json'})
            response = connection.getresponse()
            return response.status, json.loads(response.read() or b'null')
        finally:
            connection.close()

    def test_an_answer_carries_a_token_and_the_rating_is_counted_once(self):
        status, result = self.post('/api/route', {'query': 'Номын сан хаана байдаг вэ?'})
        self.assertEqual(status, 200)
        token = result['feedback_token']
        self.assertEqual(self.post('/api/feedback', {'token': token, 'choice': 'incomplete'}), (200, {'counted': True}))
        self.assertEqual(self.post('/api/feedback', {'token': token, 'choice': 'helpful'}), (200, {'counted': False}))
        self.assertEqual([(r['verdict'], r['reason'], r['n']) for r in self.rating.counts()],
                         [('not_helpful', 'incomplete', 1)])

    def test_no_log_means_no_rating_either(self):
        status, result = self.post('/api/route', {'query': 'Номын сан хаана байдаг вэ?', 'no_log': True})
        self.assertEqual(status, 200)
        self.assertNotIn('feedback_token', result)

    def test_bad_requests_are_refused(self):
        self.assertEqual(self.post('/api/feedback', {'token': 'x', 'choice': 'helpful'})[0], 400)
        self.assertEqual(self.post('/api/feedback', {'token': '0' * 32, 'choice': 'helpful', 'question': 'x'})[0], 400)

    def test_status_tells_the_page_whether_the_buttons_are_on(self):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        connection.request('GET', '/api/status')
        status = json.loads(connection.getresponse().read())
        connection.close()
        self.assertEqual(status['feedback'], {'enabled': True})

    def test_public_profile_allows_the_rating_route(self):
        public = dict(chat_server.PUBLIC_DEFAULTS, enabled=True)
        self.assertTrue(chat_server.public_allows('POST', '/api/feedback', public))


class PublicCopyStartsOff(unittest.TestCase):
    def test_build_forces_the_counts_off_in_the_schools_copy(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('build_chat_clone', ROOT / 'tools/build_chat_clone.py')
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        self.assertIn('answer-feedback.json', build.CONFIG)
        self.assertEqual(build.FEEDBACK_FORCED['enabled'], False)


class ReportShowsCounts(unittest.TestCase):
    def test_report_prints_the_weeks_counts(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('question_log_report', ROOT / 'tools/question_log_report.py')
        report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'config').mkdir()
            (root / 'config/answer-feedback.json').write_text(json.dumps({'enabled': True}), encoding='utf-8')
            rating = AnswerFeedback.from_config(root)
            rating.mark(rating.issue(ANSWER), 'helpful')
            rating.mark(rating.issue(ANSWER), 'wrong')
            out = io.StringIO()
            self.assertEqual(report.main(['--root', str(root)], out=out), 0)
        text = out.getvalue()
        self.assertIn('Тус болсон: 1', text)
        self.assertIn('Тус болоогүй — буруу: 1', text)


if __name__ == '__main__':
    unittest.main()
