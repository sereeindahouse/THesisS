"""The chat server serves the chat and nothing else (2026-11-25). Fakes only: no model, no network, no audio."""
import contextlib
from datetime import date
import http.client
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

import chat_server
import question_log

ROOT = Path(__file__).resolve().parents[1]


class FakeSpeech:
    def __init__(self, ready=False):
        self.ready = ready

    def status(self):
        return {'configured': self.ready, 'ready': self.ready, 'key_persisted': self.ready, 'retry_after_seconds': 0}


class FakeVoice:
    def __init__(self, ready=False):
        self.gemini = FakeSpeech(ready)

    def status(self):
        return {'tts_ready': self.gemini.ready, 'tts_package_version': 'x', 'gemini': self.gemini.status()}

    def reset(self, ids):
        return {'removed': len(ids)}


class FakeRAG:
    reception = None
    retriever = None
    normalizer = None

    def __init__(self):
        self.asked = []

    def status(self):
        return {'retrieval': {'backend': 'fake', 'retrieved_at': '2026-11-20T03:15:00Z'}}

    def route(self, database, query, *, allow_draft=False, **options):
        self.asked.append(query)
        return dict(query=query, route='A', answer='Зохиомол хариулт.', message='', reason_code='fake_answer',
                    answer_kind='fake', citations=[], package_id='fake-package', suggestions=[], clarification=None)

    def _remember(self, result, draft):
        return result


class FakeTeachers:
    def profile(self, query):
        return None

    def attach(self, query, result):
        return []

    def status(self):
        return {'available': False}


class FakeQuestionLog:
    """Records what the server hands to question_log.record (2026-12-09 contract: no_log, notice_version)."""
    def __init__(self, enabled=False):
        self.enabled = enabled
        self.review_queue = False
        self.delete_by = date(2027, 3, 31) if enabled else None
        self.calls = []

    def record(self, question, result, **options):
        self.calls.append((question, options))
        return self.enabled and not options.get('no_log')


class ServerCase(unittest.TestCase):
    public_site = None
    voice_ready = False
    log_enabled = False

    @classmethod
    def setUpClass(cls):
        cls.rag = FakeRAG()
        cls.log = FakeQuestionLog(cls.log_enabled)
        cls.server = chat_server.make_server(port=0, project_root=ROOT, voice_service=FakeVoice(cls.voice_ready),
                                             rag_service=cls.rag, teacher_service=FakeTeachers(),
                                             public_site=cls.public_site, question_log_service=cls.log)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def exchange(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            payload = json.dumps(body).encode('utf-8') if body is not None else None
            connection.request(method, path, body=payload,
                               headers={**({'Content-Type': 'application/json'} if body is not None else {}), **(headers or {})})
            response = connection.getresponse()
            return response.status, response.read(), response
        finally:
            connection.close()

    def request(self, method, path, body=None, headers=None):
        return self.exchange(method, path, body, headers)[:2]


class ChatServerTests(ServerCase):

    def test_the_chat_page_is_served(self):
        status, body = self.request('GET', '/')
        self.assertEqual(status, 200)
        page = body.decode('utf-8')
        self.assertIn('ШМТК · Ухаалаг туслах', page)
        for other in ('/work', '/admin', '/reader', '/seminar', '/reports', '/data', '/kiosk', '/code-map'):
            self.assertNotIn('"' + other, page)

    def test_only_the_chat_is_reachable(self):
        for path in ('/work', '/admin', '/admin.js', '/reader', '/reader/RAG01', '/seminar', '/reports', '/data',
                     '/kiosk', '/code-map', '/api/work', '/api/admin/state', '/api/explorer', '/api/explorer/tree',
                     '/api/review', '/api/code-map', '/api/teachers', '/demo/audio/q01.wav', '/listening'):
            with self.subTest(path=path):
                self.assertEqual(self.request('GET', path)[0], 404)
        for path in ('/api/search', '/api/preview', '/api/website-search', '/api/voice/correct', '/api/work/item',
                     '/api/admin/stage', '/api/review/stt-confirm'):
            with self.subTest(path=path):
                self.assertEqual(self.request('POST', path, {'query': 'x'})[0], 404)

    def test_the_knowledge_tree_and_the_data_sets_are_served(self):
        # 11/26: the tree beside the chat — its domains (8 since 11/29) with their sub-sections, and the data sets in counts.
        status, body = self.request('GET', '/api/knowledge')
        self.assertEqual(status, 200)
        value = json.loads(body)
        self.assertEqual(len(value['tree']), 8)
        self.assertTrue(all(domain['children'] is not None for domain in value['tree']))
        self.assertIn('tree', {item['kind'] for item in value['datasets']})
        result = json.loads(self.request('POST', '/api/route', {'query': 'Зохиомол асуулт юу вэ?'})[1])
        self.assertIn('places', result['knowledge'])

    def test_a_question_is_answered_through_the_route(self):
        status, body = self.request('POST', '/api/route', {'query': 'Зохиомол асуулт юу вэ?'})
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertEqual(result['answer'], 'Зохиомол хариулт.')
        self.assertEqual(result['input_lineage']['kind'], 'typed')
        self.assertIn('Зохиомол асуулт юу вэ?', self.rag.asked)

    def test_bad_requests_are_refused(self):
        self.assertEqual(self.request('POST', '/api/route', {'query': ''})[0], 400)
        self.assertEqual(self.request('POST', '/api/route', {'query': 'x', 'allow_draft': True})[0], 400)
        self.assertEqual(self.request('POST', '/api/route', {'query': 'x'}, {'Origin': 'https://example.org'})[0], 403)
        self.assertEqual(self.request('POST', '/api/route', {'query': 'x'}, {'Sec-Fetch-Site': 'cross-site'})[0], 403)
        self.assertEqual(self.request('GET', '/api/status', headers={'Host': 'example.org'})[0], 403)
        self.assertEqual(self.request('PUT', '/api/route', {'query': 'x'})[0], 405)

    def test_status_names_no_other_feature(self):
        status, body = self.request('GET', '/api/status')
        self.assertEqual(status, 200)
        value = json.loads(body)
        self.assertEqual(value['service'], 'nmct-assistant-chat')
        self.assertEqual(set(value), {'service', 'voice', 'content', 'reception_tables', 'retrieval', 'generated', 'llm_calls',
                                      'content_updated', 'public', 'question_log'})
        # 2026-12-09: the public profile and the question log are off by default; the page then shows nothing new.
        self.assertEqual(value['public'], {'enabled': False})
        self.assertEqual(value['question_log'], {'enabled': False})
        self.assertEqual(value['content_updated'], '2026-11-20')          # «Мэдээллийг шинэчилсэн: <огноо>»
        self.assertIn('configured', value['voice']['gemini'])            # the local chat keeps its key setup

    def test_the_page_script_is_its_own_file_and_the_csp_has_no_inline_script(self):
        # 2026-12-09 (website report 3.4-8).
        status, body, response = self.exchange('GET', '/app.js')
        self.assertEqual(status, 200)
        self.assertEqual(response.getheader('Content-Type'), 'application/javascript; charset=utf-8')
        self.assertIn('async function api(', body.decode('utf-8'))
        status, body, response = self.exchange('GET', '/')
        page = body.decode('utf-8')
        self.assertIn('<script src="/app.js"></script>', page)
        self.assertEqual(page.count('<script'), 1)
        self.assertNotRegex(page, r'\son[a-z]+=')                         # no inline event handlers either
        policy = response.getheader('Content-Security-Policy')
        self.assertIn("script-src 'self';", policy)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", policy)
        self.assertIn("style-src 'self' 'unsafe-inline'", policy)        # the page's inline styles keep working
        self.assertEqual(response.getheader('Referrer-Policy'), 'no-referrer')

    def test_the_local_chat_keeps_its_old_routes(self):
        self.assertEqual(self.request('GET', '/index.html')[0], 200)
        status, body = self.request('GET', '/api/voice/gemini/session')
        self.assertEqual(status, 200)
        self.assertIn('configured', json.loads(body))
        self.assertEqual(self.request('POST', '/api/route', {'query': 'x'})[0], 200)   # no Origin: allowed as before
        self.assertEqual(self.server.server_address[0], '127.0.0.1')

    def test_no_log_is_passed_to_the_question_log(self):
        self.log.calls.clear()
        self.assertEqual(self.request('POST', '/api/route', {'query': 'Номын сан хаана вэ?', 'no_log': True})[0], 200)
        self.assertEqual(self.request('POST', '/api/route', {'query': 'Номын сан хаана вэ?'})[0], 200)
        self.assertEqual([options['no_log'] for _, options in self.log.calls], [True, False])
        self.assertTrue(all(options['notice_version'] == '2026-12-09-draft' for _, options in self.log.calls))
        self.assertEqual(self.request('POST', '/api/route', {'query': 'x', 'no_log': 'yes'})[0], 400)

    def test_a_failed_request_is_logged_without_the_address(self):
        # 2026-12-09 (question log report 3.11 step 3): no IP, no port, no visitor words in the server's error line.
        output = io.StringIO()
        try:
            raise RuntimeError('Миний регистр УБ99112233')
        except RuntimeError:
            with contextlib.redirect_stderr(output):
                self.server.handle_error(None, ('203.0.113.7', 54321))
        line = output.getvalue()
        self.assertIn('RuntimeError', line)
        for secret in ('203.0.113.7', '54321', 'УБ99112233'):
            self.assertNotIn(secret, line)


PUBLIC = dict(enabled=True, hosts=['assistant.example.mn'], origins=['https://assistant.example.mn'], voice=False,
              listen=False, teacher_media=False, dataset_tab=False, knowledge_panel=True, notice_version='test-v1')
SITE = {'Host': 'assistant.example.mn'}
FROM_SITE = {'Host': 'assistant.example.mn', 'Origin': 'https://assistant.example.mn'}


class ClarifyingRAG(FakeRAG):
    """Asks back on «Багш» with one offered question; answers everything else (the content package of the database)."""
    question_reader = None            # no optional reader in tests: nothing is sent anywhere

    class retriever:
        @staticmethod
        def status():
            return {}

    def route(self, database, query, *, allow_draft=False, **options):
        from sqlite_retrieval import ReadOnlyContentStore
        self.asked.append(query)
        with ReadOnlyContentStore(database) as store:
            package = store.package_id()
        if query == 'Багш':
            return dict(query=query, route='D', answer=None, message='Аль багшийн талаар мэдэх вэ?',
                        reason_code='teacher_scope_required', answer_kind=None, citations=[], package_id=package,
                        suggestions=['Математикийн багш хэн бэ?'], clarification=None)
        return dict(query=query, route='A', answer='Зохиомол хариулт.', message='', reason_code='fake_answer',
                    answer_kind='fake', citations=[], package_id=package, suggestions=[], clarification=None)


class ClarificationReplyTests(ServerCase):
    """12/09 code review #12: a new question typed while the assistant's clarification waited skipped the Latin reading
    and the split into parts; a reply that is one of the offered choices still answers that choice."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.rag = ClarifyingRAG()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        cls.server = chat_server.make_server(port=0, project_root=ROOT, voice_service=FakeVoice(), rag_service=cls.rag,
                                             teacher_service=FakeTeachers(), question_log_service=cls.log)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    def clarification(self):
        status, body = self.request('POST', '/api/route', {'query': 'Багш'})
        self.assertEqual(status, 200, body)
        token = json.loads(body)['conversation']['clarification_id']
        self.assertTrue(token)
        return token

    def ask(self, query, token):
        status, body = self.request('POST', '/api/route', {'query': query, 'clarification_id': token})
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_a_new_question_is_read_and_split(self):
        result = self.ask('surguuli haana bdag ve', self.clarification())
        self.assertEqual(result['latin_script']['read_as'], 'сургууль хаана байдаг вэ')
        self.assertEqual(self.rag.asked[-1], 'сургууль хаана байдаг вэ')
        token = self.clarification()
        self.rag.asked.clear()
        result = self.ask('Номын сан хаана байдаг вэ? Захирал хэн бэ?', token)
        self.assertTrue(result['question_plan']['compound'])
        self.assertEqual(len(self.rag.asked), 2)
        self.assertEqual(result['reason_code'], 'compound_parts_all_answered')

    def test_an_offered_choice_is_answered_as_offered(self):
        result = self.ask('Математикийн багш хэн бэ?', self.clarification())
        self.assertTrue(result['conversation']['applied'])
        self.assertNotIn('latin_script', result)
        self.assertNotIn('question_plan', result)


class PublicProfileTests(ServerCase):
    """config/public-site.json enabled (website report 3.4-2, 3.4-5, 3.4-6, 3.4-7)."""
    public_site = PUBLIC
    log_enabled = True

    def test_only_named_hosts_are_served(self):
        self.assertEqual(self.request('GET', '/', headers=SITE)[0], 200)
        self.assertEqual(self.request('GET', '/', headers={'Host': 'ASSISTANT.example.mn'})[0], 200)
        self.assertEqual(self.request('GET', '/')[0], 200)                                   # 127.0.0.1:port
        self.assertEqual(self.request('GET', '/', headers={'Host': 'evil.example'})[0], 403)
        self.assertEqual(self.request('GET', '/api/status', headers={'Host': 'assistant.example.mn.evil.example'})[0], 403)

    def test_a_post_needs_an_allowed_origin_or_referer(self):
        question = {'query': 'Номын сан хаана вэ?'}
        self.assertEqual(self.request('POST', '/api/route', question, SITE)[0], 403)        # neither Origin nor Referer
        self.assertEqual(self.request('POST', '/api/route', question, FROM_SITE)[0], 200)
        self.assertEqual(self.request('POST', '/api/route', question, {**SITE, 'Origin': 'https://evil.example'})[0], 403)
        self.assertEqual(self.request('POST', '/api/route', question, {**SITE, 'Origin': 'null'})[0], 403)
        self.assertEqual(self.request('POST', '/api/route', question,
                                      {**SITE, 'Referer': 'https://assistant.example.mn/?q=x'})[0], 200)
        self.assertEqual(self.request('POST', '/api/route', question, {**SITE, 'Referer': 'https://evil.example/'})[0], 403)
        self.assertEqual(self.request('POST', '/api/route', question,
                                      {'Origin': f'http://127.0.0.1:{self.port}'})[0], 200)  # local origins always
        self.assertEqual(self.request('POST', '/api/conversation/reset', {'clarification_ids': []}, FROM_SITE)[0], 200)

    def test_never_public_routes_are_404(self):
        for path in ('/api/dataset/staff', '/api/teacher-media/teacher-0123456789abcdef01234567', '/index.html',
                     '/api/voice/gemini/session', '/api/voice/audio/abc'):
            with self.subTest(path=path):
                self.assertEqual(self.request('GET', path, headers=SITE)[0], 404)
        for path in ('/api/voice/gemini/configure', '/api/voice/gemini/clear', '/api/voice/transcribe',
                     '/api/voice/speak', '/api/voice/reset'):
            with self.subTest(path=path):
                self.assertEqual(self.request('POST', path, {}, FROM_SITE)[0], 404)
        for path in ('/', '/app.js', '/api/status', '/api/knowledge'):
            with self.subTest(path=path):
                self.assertEqual(self.request('GET', path, headers=SITE)[0], 200)

    def test_status_tells_the_page_what_to_hide(self):
        status, body, response = self.exchange('GET', '/api/status', headers=SITE)
        value = json.loads(body)
        self.assertEqual(value['public'], dict(enabled=True, key_box=False, voice=False, listen=False,
                                               teacher_media=False, dataset_tab=False, knowledge_panel=True))
        self.assertNotIn('configured', value['voice']['gemini'])          # nothing about the key
        self.assertNotIn('tts_package_version', value['voice'])
        self.assertFalse(value['voice']['gemini']['ready'])
        self.assertEqual(value['question_log'], dict(enabled=True, review_queue=False, review_days=None,
                                                     delete_by='2027-03-31', notice_version='test-v1'))
        self.assertEqual(response.getheader('Referrer-Policy'), 'same-origin')
        self.assertNotIn('unsafe-inline', response.getheader('Content-Security-Policy').split('style-src')[0])

    def test_no_log_and_the_notice_version_reach_the_log(self):
        self.log.calls.clear()
        self.request('POST', '/api/route', {'query': 'Номын сан хаана вэ?', 'no_log': True}, FROM_SITE)
        self.assertEqual(self.log.calls[-1][1]['no_log'], True)
        self.assertEqual(self.log.calls[-1][1]['notice_version'], 'test-v1')

    def test_the_server_stays_on_loopback(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')     # website report 3.4-14


class PublicVoiceTests(ServerCase):
    """voice and listen switched on: the session gives readiness and the token, never the key setup (3.4-3)."""
    public_site = dict(PUBLIC, voice=True, listen=True)
    voice_ready = True

    def test_the_session_gives_readiness_and_the_token_only(self):
        status, body = self.request('GET', '/api/voice/gemini/session', headers=SITE)
        self.assertEqual(status, 200)
        self.assertEqual(set(json.loads(body)), {'ready', 'retry_after_seconds', 'csrf_token'})
        self.assertEqual(self.request('POST', '/api/voice/gemini/configure', {}, FROM_SITE)[0], 404)
        self.assertEqual(self.request('POST', '/api/voice/reset', {'ids': []}, FROM_SITE)[0], 200)
        value = json.loads(self.request('GET', '/api/status', headers=SITE)[1])
        self.assertTrue(value['voice']['gemini']['ready'])
        self.assertTrue(value['voice']['tts_ready'])


class PastDeleteByTests(ServerCase):
    """2026-12-09: after delete_by the log is still enabled (purge runs) but records nothing; the page is told it is off."""
    log_enabled = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.log.recording = False

    def test_the_notice_goes_once_nothing_is_recorded(self):
        value = json.loads(self.request('GET', '/api/status')[1])
        self.assertEqual(value['question_log'], {'enabled': False})


class OutboundGateTests(unittest.TestCase):
    """Question log report 3.7: the log stays off while the optional outbound module is on, even if its config says on."""

    def status_with(self, outbound):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = question_log.load_settings(folder.name)
        settings.update(enabled=True, delete_by=date(2099, 1, 1), path=Path(folder.name) / 'q.sqlite3')
        with mock.patch('question_log.load_settings', return_value=settings), \
                mock.patch.object(chat_server, 'outbound_text_on', return_value=outbound):
            server = chat_server.make_server(port=0, project_root=ROOT, voice_service=FakeVoice(),
                                             rag_service=FakeRAG(), teacher_service=FakeTeachers())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            connection = http.client.HTTPConnection('127.0.0.1', server.server_address[1], timeout=10)
            connection.request('GET', '/api/status')
            return json.loads(connection.getresponse().read())['question_log']
        finally:
            connection.close()
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_the_log_stays_off_while_questions_leave_the_machine(self):
        self.assertEqual(self.status_with(True), {'enabled': False})
        self.assertTrue(self.status_with(False)['enabled'])         # the gate, not the config, turned it off


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class PageScriptTests(unittest.TestCase):
    """web/app.js on a stub page (tests/page_script_harness.js, 2026-12-09 review): profile and log off change nothing,
    money and school years are not warned about, the server's own 429 text is shown, the public page hides the key
    box, the microphone and the full data-set view."""

    def test_page_script_scenarios(self):
        for scenario in ('local', 'public', 'log', 'errors'):
            with self.subTest(scenario=scenario):
                done = subprocess.run([shutil.which('node'), str(ROOT / 'tests/page_script_harness.js'),
                                       str(ROOT / chat_server.SCRIPT), scenario],
                                      capture_output=True, text=True, encoding='utf-8', timeout=60)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(done.stdout.strip(), 'ok')


class PublicSettingsTests(unittest.TestCase):
    def test_the_shipped_profile_is_off(self):
        settings = chat_server.load_public_site(ROOT)
        self.assertFalse(settings['enabled'])
        self.assertFalse(settings['voice'] or settings['listen'] or settings['teacher_media'] or settings['dataset_tab'])

    def test_a_damaged_profile_stops_the_server(self):
        for bad in (dict(enabled='yes'), dict(hosts='assistant.example.mn'), dict(origins=['assistant.example.mn']),
                    dict(hosts=['evil.example/path']), dict(voice=1), dict(notice_version=''),
                    dict(origins=['javascript://x'])):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    chat_server.load_public_site(ROOT, bad)

    def test_the_route_policy(self):
        closed = chat_server.load_public_site(ROOT, dict(enabled=True, knowledge_panel=False))
        self.assertFalse(chat_server.public_allows('GET', '/api/knowledge', closed))
        self.assertTrue(chat_server.public_allows('POST', '/api/route', closed))
        self.assertFalse(chat_server.public_allows('POST', '/api/voice/reset', closed))
        listen = chat_server.load_public_site(ROOT, dict(enabled=True, listen=True))
        self.assertTrue(chat_server.public_allows('POST', '/api/voice/speak', listen))
        self.assertTrue(chat_server.public_allows('GET', '/api/voice/audio/abc_1', listen))
        self.assertFalse(chat_server.public_allows('POST', '/api/voice/transcribe', listen))
        self.assertFalse(chat_server.public_allows('POST', '/api/voice/gemini/clear', listen))


if __name__ == '__main__':
    unittest.main()
