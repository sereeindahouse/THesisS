"""The staff page (2026-12-24, board A1217-7): one account, edits as versions, answers staff write. Made-up names, a
temporary folder, no model."""
import http.client
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest

import admin_panel
from admin_panel import AdminAccount, AdminError, AdminStore, StaffAnswers, grouped, question_key
from admin_site import AdminSite, COOKIE
import chat_server
from reception_tables import ReceptionAnswerPath
from tests.test_chat_server import FakeQuestionLog, FakeRAG, FakeTeachers, FakeVoice, ROOT
from tests.test_dialogue_focus import tables

EMAIL, PASSWORD = 'turshilt@nmct.edu.mn', 'zokhiomol-nuuts-ug'


def path():
    return ReceptionAnswerPath(tables(), enabled=True, complete=True)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def refused(self, status, work, *args, **options):
        with self.assertRaises(AdminError) as caught:
            work(*args, **options)
        self.assertEqual(caught.exception.status, status, str(caught.exception))
        return str(caught.exception)


class AccountTests(Case):
    def setUp(self):
        super().setUp()
        self.now = 1000.0
        self.account = AdminAccount(self.root, clock=lambda: self.now)

    def test_the_first_password_is_set_once_and_never_stored(self):
        self.refused(400, self.account.create, 'hun@gmail.com', PASSWORD, PASSWORD)
        self.refused(400, self.account.create, EMAIL, 'bogino', 'bogino')
        self.refused(400, self.account.create, EMAIL, PASSWORD, PASSWORD + 'x')
        self.assertTrue(self.account.session(self.account.create(EMAIL, PASSWORD, PASSWORD)))
        self.assertNotIn(PASSWORD, (self.root / 'account.json').read_text(encoding='utf-8'))
        self.refused(409, self.account.create, EMAIL, PASSWORD, PASSWORD)

    def test_wrong_passwords_lock_for_a_while(self):
        self.account.create(EMAIL, PASSWORD, PASSWORD)
        for _ in range(admin_panel.MAX_FAILURES):
            self.refused(401, self.account.sign_in, EMAIL, 'buruu-nuuts-ug')
        self.refused(429, self.account.sign_in, EMAIL, PASSWORD)
        self.now += admin_panel.LOCK_SECONDS + 1
        self.assertTrue(self.account.sign_in(EMAIL.upper(), PASSWORD))

    def test_a_session_ends_when_idle_or_signed_out(self):
        token = self.account.create(EMAIL, PASSWORD, PASSWORD)
        self.assertIsNone(self.account.session('oor-token'))
        self.now += admin_panel.IDLE_SECONDS + 1
        self.assertIsNone(self.account.session(token))
        token = self.account.sign_in(EMAIL, PASSWORD)
        self.account.sign_out(token)
        self.assertIsNone(self.account.session(token))


class StoreTests(Case):
    def setUp(self):
        super().setUp()
        self.store = AdminStore(self.root)
        self.base = path()
        self.assertIs(self.store.over(self.base), self.base)      # nothing edited: the import itself answers

    def index(self, table, name):
        return next(at for at, row in enumerate(self.store.view(table)['rows']) if name in row.values())

    def edit(self, table, row_name, **changes):
        view = self.store.view(table)
        at = self.index(table, row_name)
        self.store.change(table, 'edit', EMAIL, index=at, row=dict(view['rows'][at], **changes), version=view['version'])
        return self.store.over(self.base)

    def test_an_edit_answers_visitors_and_can_be_taken_back(self):
        made = self.edit('staff', 'А.Сарнай', room='406')
        self.assertIn('406', made.answer('А.Сарнай багшийн өрөө хаана вэ?')['answer'])
        self.assertIn('604', self.base.answer('А.Сарнай багшийн өрөө хаана вэ?')['answer'])       # the import is untouched
        self.assertEqual([row['active'] for row in self.store.versions()], [True, False])
        self.store.put_back('', EMAIL)
        self.assertIn('604', self.store.over(self.base).answer('А.Сарнай багшийн өрөө хаана вэ?')['answer'])

    def test_a_new_name_follows_into_the_timetable(self):
        made = self.edit('staff', 'В.Болорхон', name='В.Болормөнх')
        self.assertIn('Хими', made.answer('В.Болормөнх багш ямар хичээл заадаг вэ?')['answer'])

    def test_unfit_rows_are_refused_in_plain_words(self):
        view = self.store.view('staff')
        row = view['rows'][0]
        for change, word in ((dict(room='999'), 'Өрөө'), (dict(email='hun@gmail.com'), 'сургуулийн имэйл'),
                             (dict(role='утас 9911 2233'), 'Гар утасны'), (dict(office_hours='9911-2233'), 'Гар утасны'),
                             (dict(role='99 11 22 33'), 'Гар утасны'), (dict(name=''), 'хоосон'),
                             (dict(name=view['rows'][1]['name']), 'аль хэдийн')):
            with self.subTest(change=change):
                self.assertIn(word, self.refused(400, self.store.change, 'staff', 'edit', EMAIL, index=0,
                                                 row=dict(row, **change), version=view['version']))
        # What still needs the person or the room is named, with the place to change it.
        for table, name, words in (('staff', 'А.Сарнай', ('хасах боломжгүй', 'Алгоритм', 'багшийг нь солино уу')),
                                   ('staff', 'Б.Цэцгэн', ('КУ-2', 'ангийн багшийг нь солино уу')),
                                   ('rooms', '604', ('суудаг', 'өрөөг солино уу')), ('rooms', '406', ('алба',))):
            said = self.refused(400, self.store.change, table, 'delete', EMAIL, index=self.index(table, name), version='')
            for word in words:
                self.assertIn(word, said, name)
        self.assertIsNone(self.store.active_name())                                              # nothing was published

    def test_two_windows_do_not_overwrite_each_other(self):
        self.edit('staff', 'А.Сарнай', room='406')
        self.refused(409, self.store.change, 'rooms', 'delete', EMAIL, index=0, version='')

    def test_a_newer_school_file_wins_over_an_older_edit(self):
        from dataclasses import replace
        self.edit('staff', 'А.Сарнай', room='406')
        newer = ReceptionAnswerPath(replace(tables(), school_hours='09:00–17:00'), enabled=True, complete=True)
        self.assertIn('604', self.store.over(newer).answer('А.Сарнай багшийн өрөө хаана вэ?')['answer'])
        self.assertTrue(self.store.newer_import)
        old = self.store.active_name()
        # Saving an answer after the new file does not hide that the older edit is waiting (code review 12/24).
        self.store.save_answer(EMAIL, 'Номын санд ном яаж авах вэ?', 'Оюутны үнэмлэхээр авна.', 'Номын сан, 2026-12-24', version=old)
        self.store.over(newer)
        self.assertEqual(1, len(self.store.old_edits))
        self.assertIn('А.Сарнай', self.store.old_edits[0])
        # The older version cannot answer over the new file, and the page is told so instead of «Буцаалаа».
        self.assertIn('өмнөх файл', self.refused(409, self.store.put_back, old, EMAIL))
        usable = {one['version']: one['usable'] for one in self.store.versions()}
        self.assertEqual({old: False, self.store.active_name(): True, '': True}, usable)
        self.store.old_edits_checked(EMAIL)
        self.store.over(newer)
        self.assertFalse(self.store.newer_import)
        self.assertEqual(1, len(self.store.answers()))

    def test_undo_takes_back_only_its_own_change(self):
        before = self.store.active_name() or ''
        self.edit('staff', 'А.Сарнай', room='406')
        mine = self.store.active_name()
        self.edit('staff', 'В.Болорхон', role='Ахлах багш')
        self.refused(409, self.store.put_back, before, EMAIL, instead_of=mine)          # someone saved after it
        self.store.put_back(mine, EMAIL, instead_of=self.store.active_name())
        self.store.put_back(before, EMAIL, instead_of=mine)
        self.assertIn('604', self.store.over(self.base).answer('А.Сарнай багшийн өрөө хаана вэ?')['answer'])

    def test_the_newest_change_knows_what_it_was_made_from(self):
        # 12/26 review: after going back and saving again, the line below the newest change is one that was taken back.
        self.edit('staff', 'А.Сарнай', room='406')
        first = self.store.active_name()
        self.edit('staff', 'В.Болорхон', role='Ахлах багш')
        self.store.put_back(first, EMAIL)
        self.edit('staff', 'А.Сарнай', role='Эрхлэгч')
        rows = self.store.versions()
        self.assertEqual([(row['active'], row.get('undone', False)) for row in rows],
                         [(True, False), (False, True), (False, False), (False, False)])
        self.assertEqual(first, rows[0]['parent'])
        self.store.put_back(rows[0]['parent'], EMAIL, instead_of=rows[0]['version'])
        self.assertEqual([row.get('undone', False) for row in self.store.versions()], [True, True, False, False])
        self.assertEqual('', self.store.versions()[2]['parent'])
        # Saved before versions said so: nothing is claimed about what is older than such a one.
        file = self.root / 'runtime/admin/versions' / (first + '.json')
        old = json.loads(file.read_text(encoding='utf-8'))
        del old['parent']
        file.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
        self.assertIsNone(self.store.versions()[2]['parent'])

    def test_the_history_says_what_changed(self):
        self.edit('staff', 'А.Сарнай', room='406')
        self.assertEqual('Ажилтан: А.Сарнай — Өрөө: 604 → 406', self.store.versions()[0]['note'])
        view = self.store.view('staff')
        self.assertIn('Өөрчлөгдсөн зүйл алга', self.refused(400, self.store.change, 'staff', 'edit', EMAIL, index=0,
                                                              row=view['rows'][0], version=view['version']))

    def test_the_whole_set_is_read_at_once(self):
        self.edit('staff', 'А.Сарнай', room='406')
        whole = self.store.everything()
        self.assertEqual(self.store.active_name(), whole['version'])
        for table in admin_panel.TABLES:
            self.assertEqual(self.store.view(table)['rows'], whole['tables'][table]['rows'])
        self.assertEqual((False, False, True), (whole['newer_import'], whole['damaged'], whole['usable']))

    def joint(self):
        """«Алгоритм» of КУ-2 given to a second class at the same time, as the school's own timetable does."""
        view = self.store.view('timetable')
        at = self.index('timetable', 'Алгоритм')
        other = next(row['group'] for row in self.store.view('classes')['rows'] if row['group'] != view['rows'][at]['group'])
        self.store.change('timetable', 'add', EMAIL, row=dict(view['rows'][at], group=other), version=view['version'])
        return at, other

    def test_a_lesson_classes_share_changes_for_all_of_them(self):
        at, other = self.joint()
        view = self.store.view('timetable')
        self.store.change('timetable', 'edit', EMAIL, index=at, row=dict(view['rows'][at], room='406'),
                          version=view['version'], together=True)
        rows = [row for row in self.store.view('timetable')['rows'] if row['subject'] == 'Алгоритм']
        self.assertEqual(['406', '406'], [row['room'] for row in rows])
        self.assertEqual({view['rows'][at]['group'], other}, {row['group'] for row in rows})
        self.assertIn('хамт ордог 2 анги', self.store.versions()[0]['note'])
        self.store.change('timetable', 'delete', EMAIL, index=at, version=self.store.active_name(), together=True)
        self.assertFalse([row for row in self.store.view('timetable')['rows'] if row['subject'] == 'Алгоритм'])

    def test_a_clash_names_the_lesson_in_the_way(self):
        view = self.store.view('timetable')
        row = view['rows'][self.index('timetable', 'Алгоритм')]
        said = self.refused(400, self.store.change, 'timetable', 'add', EMAIL, row=dict(row, subject='Өөр хичээл'), version=view['version'])
        for word in ('завгүй', 'Алгоритм', row['time']):
            self.assertIn(word, said)

    def test_hours(self):
        self.refused(400, self.store.set_hours, EMAIL, 'өглөө', '12:40–13:20')
        self.store.set_hours(EMAIL, '08:30-17:30', '12:40-13:20')
        self.assertIn('08:30–17:30', self.store.over(self.base).answer('Сургууль хэдэн цагаас ажилладаг вэ?')['answer'])

    def test_a_staff_answer_is_for_the_same_words_only(self):
        self.store.save_answer(EMAIL, 'Номын сангаас хэдэн ном авч болох вэ?\nХэдэн ном зээлж болох вэ?', 'Гурван ном.', 'Номын сан')
        found = StaffAnswers(self.store.answers())
        self.assertEqual(found.find('номын сангаас хэдэн ном авч болох вэ')['answer'], 'Гурван ном.')
        self.assertEqual(found.find('Хэдэн ном зээлж болох вэ')['answer'], 'Гурван ном.')
        self.assertIsNone(found.find('Номын сангаас ном авч болох уу?'))
        version = self.store.active_name()
        self.refused(400, self.store.save_answer, EMAIL, 'хэдэн ном зээлж болох вэ', 'Өөр.', 'Номын сан', version=version)
        self.refused(400, self.store.save_answer, EMAIL, 'Утас хэд вэ?', '99112233', 'Номын сан', version=version)
        self.refused(400, self.store.save_answer, EMAIL, 'вэ?', 'Хариулт', 'Номын сан', version=version)

    def test_questions_are_grouped_by_their_words(self):
        rows = [dict(question=text, asked_week='2026-W52', flagged_by_visitor=0) for text in
                ('Хэдэн ном зээлж болох вэ?', 'хэдэн ном зээлж болох вэ', 'Гуанз хаана вэ?')]
        self.assertEqual([one['n'] for one in grouped(rows)], [2, 1])
        self.assertIsNone(question_key('вэ бэ'))


class PageTests(unittest.TestCase):
    """Through one chat server, as the browser does it."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        original, root = chat_server.AdminSite, Path(folder.name)
        (root / 'web').mkdir()
        for name in ('admin.html', 'admin.js'):
            shutil.copy(ROOT / 'web' / name, root / 'web' / name)
        cls.rag = FakeRAG()
        cls.rag.reception, cls.rag.reception_clock = path(), None
        chat_server.AdminSite = lambda _, **options: AdminSite(root, **options)
        try:
            cls.server = chat_server.make_server(port=0, project_root=ROOT, voice_service=FakeVoice(), rag_service=cls.rag,
                                                 teacher_service=FakeTeachers(), question_log_service=FakeQuestionLog())
        finally:
            chat_server.AdminSite = original
        thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(lambda: (cls.server.shutdown(), cls.server.server_close(), thread.join(5)))

    def setUp(self):
        self.cookie = self.token = None

    def ask(self, method, where, body=None, **headers):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_address[1], timeout=10)
        try:
            if self.cookie:
                headers['Cookie'] = COOKIE + '=' + self.cookie
            if self.token:
                headers.setdefault('X-Admin-Token', self.token)
            if body is not None:
                headers['Content-Type'] = 'application/json'
            connection.request(method, where, json.dumps(body).encode() if body is not None else None, headers)
            reply = connection.getresponse()
            data = reply.read()
            return reply.status, json.loads(data) if data[:1] in b'{[' else data, reply.getheader('Set-Cookie')
        finally:
            connection.close()

    def sign_in(self):
        ready = self.ask('GET', '/api/admin/state')[1]['ready']
        status, _, cookie = self.ask('POST', '/api/admin/' + ('login' if ready else 'setup'),
                                     dict(email=EMAIL, password=PASSWORD, **({} if ready else {'again': PASSWORD})))
        self.assertEqual(status, 200)
        for word in ('HttpOnly', 'SameSite=Strict', 'Path=/api/admin'):
            self.assertIn(word, cookie)
        self.cookie = cookie.split(';')[0].split('=', 1)[1]
        self.token = self.ask('GET', '/api/admin/state')[1]['token']
        return self.ask('GET', '/api/admin/hours')[1]['version']

    def test_nothing_is_shown_or_changed_before_signing_in(self):
        self.assertEqual(self.ask('GET', '/api/admin/state')[1]['signed_in'], False)
        for where in ('overview', 'all', 'speech', 'table/staff', 'answers', 'hours', 'versions'):
            self.assertEqual(self.ask('GET', '/api/admin/' + where)[0], 401)
        for where, body in (('hours', dict(school_hours='1', lunch_break='1', version='')), ('speech/clear', {}),
                            ('table', dict(table='staff', action='delete', index=0, version='')),
                            ('versions/back', dict(version='')), ('answer', dict(action='delete', number=0, version=''))):
            self.assertEqual(self.ask('POST', '/api/admin/' + where, body)[0], 401, where)

    def test_the_door_for_staff_and_the_speech_key(self):
        self.sign_in()                                                                 # the school has its account
        status = self.ask('GET', '/api/status')[1]
        self.assertEqual((status['staff_page'], status['key_box']), (True, False))
        self.assertEqual(self.ask('GET', '/logo.png')[1][1:4], b'PNG')
        session = self.ask('GET', '/api/voice/gemini/session')[1]
        for where, body in (('configure', dict(api_key='x' * 24)), ('clear', {})):
            made = self.ask('POST', '/api/voice/gemini/' + where, body, **{'X-Gemini-Token': session['csrf_token']})
            self.assertEqual(made[0], 403, where)                                          # not from a visitor's page
            self.assertIn('Админ', made[1]['error'])
        self.assertEqual(self.ask('GET', '/api/admin/speech')[1], dict(offered=True, configured=False, ready=False))

    def test_a_change_needs_the_pages_own_token(self):
        body = dict(school_hours='08:30–17:30', lunch_break='12:40–13:20', version=self.sign_in())
        self.assertEqual(self.ask('POST', '/api/admin/hours', body, **{'X-Admin-Token': 'x'})[0], 403)
        self.assertEqual(self.ask('POST', '/api/admin/hours', body)[0], 200)

    def test_the_page_and_its_sections(self):
        for where, word in (('/admin', 'Ухаалаг туслах'), ('/admin.js', 'use strict')):
            status, data, _ = self.ask('GET', where)
            self.assertEqual(status, 200)
            self.assertIn(word, data.decode('utf-8'))
        self.assertNotIn('admin', self.ask('GET', '/')[1].decode('utf-8'))           # the chat page does not name it
        self.sign_in()
        overview = self.ask('GET', '/api/admin/overview')[1]
        self.assertEqual((overview['counting'], overview['keeping'], overview['waiting']), (False, False, []))
        self.assertEqual(len(self.ask('GET', '/api/admin/table/staff')[1]['rows']), len(tables().staff))
        self.assertEqual(self.ask('GET', '/api/admin/table/oor')[0], 404)
        self.assertEqual(self.ask('POST', '/api/admin/logout', {})[0], 200)
        self.assertEqual(self.ask('GET', '/api/admin/overview')[0], 401)

    def test_a_visitor_gets_the_staff_answer_word_for_word(self):
        saved = self.ask('POST', '/api/admin/answer', dict(action='save', version=self.sign_in(), question='Хэдэн ном зээлж болох вэ?',
                                                           answer='Гурван ном.', source='Номын сан, 2026-12-24'))
        self.assertEqual(saved[0], 200, saved)
        reply = self.ask('POST', '/api/route', dict(query='хэдэн ном зээлж болох вэ'))[1]
        self.assertEqual((reply['answer'], reply['reason_code']), ('Гурван ном.', 'staff_answer'))
        self.assertEqual(reply['citations'][0]['title'], 'Номын сан, 2026-12-24')
        self.assertNotEqual(self.ask('POST', '/api/route', dict(query='ном зээлэх хугацаа'))[1]['reason_code'], 'staff_answer')

    def test_the_chat_keeps_the_talks_subject(self):
        first = self.ask('POST', '/api/route', dict(query='А.Сарнай багш хаана суудаг вэ?'))[1]
        self.assertEqual(first['focus']['person'], 'А.Сарнай')
        second = self.ask('POST', '/api/route', dict(query='имэйл нь?', focus=first['focus']))[1]
        self.assertEqual(second['question_plan']['followup']['rewritten'], 'А.Сарнай багшийн имэйл юу вэ?')
        self.assertIn('А.Сарнай багшийн имэйл юу вэ?', self.rag.asked)
        self.assertEqual(self.ask('POST', '/api/route', dict(query='имэйл нь?', focus='А.Сарнай'))[0], 400)

    def test_symbols_without_a_word_get_a_mongolian_reply(self):
        for typed in ('???', '😀'):
            status, reply, _ = self.ask('POST', '/api/route', dict(query=typed))
            self.assertEqual((status, reply['reason_code'], reply['answer']), (200, 'no_words', None))
            self.assertIn('үгээр', reply['message'])


if __name__ == '__main__':
    unittest.main()
