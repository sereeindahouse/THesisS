"""Speech, raw audio upload and request framing on the chat server (2026-12-23, moved from the 8765 server's tests).

Invented content and fakes only: no model, no audio of a person, no network."""
from contextlib import redirect_stderr
import hashlib
import http.client
import io
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest

from chat_http import fixture, make_server
from content_store import ContentStore
from voice_runtime import MAX_AUDIO_BYTES, VoiceRuntimeError

QUERY = 'Тест үү?'


class Speech:
    def status(self):
        return dict(ready=True, configured=True, key_persisted=False, retry_after_seconds=0)


class Voice:
    def __init__(self):
        self.gemini, self.uploads, self.spoken, self.deleted = Speech(), [], [], []

    def status(self):
        return dict(stt_ready=True, tts_ready=True, gemini=self.gemini.status())

    def transcribe_gemini(self, data, mime, *, consent=False, live=False):
        if not consent:
            raise ValueError('consent')
        self.uploads.append((data, mime, live))
        return dict(id='a' * 32, text=QUERY, reference_confirmed=False)

    def synthesize(self, text, voice):
        if voice not in ('mn-MN-BataaNeural', 'mn-MN-YesuiNeural'):
            raise VoiceRuntimeError('tts_voice', 'Test-only invalid voice')
        self.spoken.append((text, voice))
        return dict(id='b' * 32, audio_url='/api/voice/audio/' + 'b' * 32)

    def audio(self, identifier):
        if identifier != 'b' * 32:
            raise FileNotFoundError('Test-only absent audio')
        return b'test-mp3', 'audio/mpeg'

    def reset(self, ids):
        self.deleted.extend(ids)
        return dict(deleted_ids=ids, original_recordings_modified=False)


class RecallingRAG:
    """A reply the server made earlier: read again by its ID, never taken from the page."""
    retriever = reception = None

    def __init__(self):
        self.routed = 0

    def status(self):
        return {}

    def route(self, *args, **kwargs):
        self.routed += 1
        raise AssertionError('Reading aloud must not answer the question again.')

    def recall(self, response_id, query, package, draft):
        if response_id != 'a' * 32 or query != QUERY or draft:
            raise ValueError('Хариулт таарахгүй')
        return dict(query=query, route='C', answer='Тестийн эхтэй хариулт', package_id=package, generated=False,
                    llm_calls=0, citations=[], message='test', answer_kind='website_excerpt')


class Case(unittest.TestCase):
    rag = None

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'runtime/content.db'
        self.db.parent.mkdir()
        with ContentStore(self.db) as store:
            store.import_content(fixture(), allow_draft=True)
            self.package = store.package_id()
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        self.voice = Voice()
        services = {} if self.rag is None else dict(rag_service=self.rag)
        self.server = make_server(self.db, project_root=self.root, port=0, voice_service=self.voice, **services)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()

        def stop():
            self.server.shutdown()
            self.server.server_close()
            thread.join(timeout=3)
            self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), before)
        self.addCleanup(stop)

    def request(self, method, path, payload=None, *, raw=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        headers = dict(headers or {})
        if payload is not None:
            raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        try:
            connection.request(method, path, body=raw, headers=headers)
            response = connection.getresponse()
            body, shown = response.read(), dict(response.getheaders())
        finally:
            connection.close()
        return (response.status,
                json.loads(body) if shown.get('Content-Type', '').startswith('application/json') else body, shown)

    def token(self):
        return self.request('GET', '/api/voice/gemini/session')[1]['csrf_token']


class SpeechTests(Case):
    def test_a_draft_answer_is_neither_shown_nor_spoken(self):
        _, shown, _ = self.request('POST', '/api/route', dict(query=QUERY))
        self.assertNotIn('Зөвхөн тестийн хариулт.', json.dumps(shown, ensure_ascii=False))
        status, result, _ = self.request('POST', '/api/voice/speak', dict(
            query=QUERY, voice='mn-MN-BataaNeural', package_id=shown['package_id']))
        self.assertEqual(status, 200)
        self.assertNotIn('Зөвхөн тестийн хариулт.', result['spoken_text'])

    def test_the_page_cannot_choose_the_words_the_voice_or_an_old_package(self):
        _, shown, _ = self.request('POST', '/api/route', dict(query=QUERY))
        base = dict(query=QUERY, voice='mn-MN-BataaNeural', package_id=shown['package_id'])
        for extra, expected in ((dict(text='client supplied'), 400), (dict(allow_draft=True), 400),
                                (dict(package_id='stale'), 409), (dict(voice='unselected'), 400),
                                (dict(release_token='another-release'), 409)):
            with self.subTest(extra=extra):
                self.assertEqual(self.request('POST', '/api/voice/speak', {**base, **extra})[0], expected)
        self.assertEqual(self.voice.spoken, [])

    def test_audio_is_served_by_its_own_id_and_to_this_page_only(self):
        path = '/api/voice/audio/' + 'b' * 32
        status, data, headers = self.request('GET', path)
        self.assertEqual((status, data, headers['Cross-Origin-Resource-Policy']), (200, b'test-mp3', 'same-origin'))
        self.assertIn("media-src 'self' blob:", headers['Content-Security-Policy'])
        self.assertEqual(self.request('GET', '/api/voice/audio/' + 'c' * 32)[0], 404)
        self.assertEqual(self.request('GET', '/api/voice/audio/../private')[0], 404)
        self.assertEqual(self.request('GET', path, headers={'Sec-Fetch-Site': 'cross-site'})[0], 403)

    def test_reset_takes_ids_only(self):
        self.assertEqual(self.request('POST', '/api/voice/reset', dict(ids=[], path='../audio'))[0], 400)
        self.assertEqual(self.request('POST', '/api/voice/reset', dict(ids=['b' * 32]))[0], 200)
        self.assertEqual(self.voice.deleted, ['b' * 32])


class RecalledSpeechTests(Case):
    def setUp(self):
        self.rag = RecallingRAG()
        super().setUp()

    def speak(self, **changes):
        return self.request('POST', '/api/voice/speak', dict(dict(
            query=QUERY, voice='mn-MN-BataaNeural', package_id=self.package, response_id='a' * 32), **changes))

    def test_the_stored_reply_is_read_without_answering_again(self):
        status, result, _ = self.speak()
        self.assertEqual((status, result['spoken_text']), (200, 'Тестийн эхтэй хариулт'))
        self.assertEqual(self.voice.spoken, [('Тестийн эхтэй хариулт', 'mn-MN-BataaNeural')])
        self.assertEqual(self.rag.routed, 0)

    def test_an_unknown_reply_or_an_old_package_is_refused_before_speech(self):
        for changes, expected in ((dict(response_id='b' * 32), 409), (dict(package_id='old'), 409),
                                  (dict(response_id='../x'), 400), (dict(text='invented'), 400)):
            with self.subTest(changes=changes):
                self.assertEqual(self.speak(**changes)[0], expected)
        self.assertEqual(self.voice.spoken, [])


class UploadTests(Case):
    def upload(self, fields, body=b'', *, path='/api/voice/transcribe', host=None, origin=None):
        """A raw request, so that a wrong length reaches the server as it is."""
        lines = [f'POST {path} HTTP/1.1', f'Host: {host or "127.0.0.1:" + str(self.port)}', 'Content-Type: audio/wav',
                 'Connection: close', *fields]
        if origin is not None:
            lines.append('Origin: ' + origin)
        with socket.create_connection(('127.0.0.1', self.port), timeout=4) as client:
            client.sendall(('\r\n'.join(lines) + '\r\n\r\n').encode('latin-1') + body)
            response = http.client.HTTPResponse(client)
            response.begin()
            return response.status, dict(response.getheaders()), json.loads(response.read())

    def test_audio_needs_the_page_token_and_the_visitors_consent(self):
        token, consent = 'X-Gemini-Token: ' + self.token(), 'X-Gemini-Audio-Consent: send-this-audio'
        length = 'Content-Length: 13'
        self.assertEqual(self.upload([length], b'fixture-audio')[0], 403)
        self.assertEqual(self.upload([length, token], b'fixture-audio')[0], 400)
        self.assertEqual(self.voice.uploads, [])
        status, _, result = self.upload([length, token, consent], b'fixture-audio')
        self.assertEqual((status, result['text'], result['reference_confirmed']), (200, QUERY, False))
        self.assertEqual(self.voice.uploads, [(b'fixture-audio', 'audio/wav', False)])
        self.assertNotIn('answer', result)

    def test_a_wrong_length_is_a_plain_error_and_never_reaches_speech(self):
        token, log = 'X-Gemini-Token: ' + self.token(), io.StringIO()
        with redirect_stderr(log):
            for value in ('²', '9' * 5000, '00000000000', '-1', '+2', '2,2', '0', str(MAX_AUDIO_BYTES + 1)):
                with self.subTest(length=value[:20]):
                    status, headers, result = self.upload(['Content-Length: ' + value, token])
                    self.assertEqual((status, headers['Connection']), (400, 'close'))
                    self.assertIn('error', result)
            for fields in (['Content-Length: 2', 'Content-Length: 2'], ['Content-Length: 2', 'Content-Length: 3'],
                           ['Content-Length: 2', 'Transfer-Encoding: chunked'], ['Content-Length: 2', 'Transfer-Encoding:']):
                with self.subTest(fields=fields):
                    self.assertEqual(self.upload([*fields, token], b'{}')[0], 400)
        self.assertEqual((log.getvalue(), self.voice.uploads), ('', []))

    def test_another_site_and_an_unknown_path_are_refused_whatever_the_length(self):
        for value in ('²', '9' * 5000, '65536'):
            for options, expected in ((dict(host='attacker.invalid'), 403), (dict(origin='https://attacker.invalid'), 403),
                                      (dict(path='/api/not-a-route'), 404)):
                with self.subTest(length=value[:20], options=options):
                    self.assertEqual(self.upload(['Content-Length: ' + value], **options)[0], expected)
        self.assertEqual(self.voice.uploads, [])


if __name__ == '__main__':
    unittest.main()
