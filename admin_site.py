"""The staff page's requests (2026-12-24, board A1217-7): GET /admin, /admin.js and /api/admin/* of the chat server.

Only on the local server (the public profile answers 404 to every path here, and a public build does not carry the
page). Everything but the state, the first password and the sign-in needs the session cookie; every change also needs
the page's own token, so another page open in the same browser cannot post for the signed-in person.
"""
import json
import re
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from admin_panel import AdminAccount, AdminError, AdminStore, FOLDER, MIN_PASSWORD, StaffAnswers, grouped

PAGE, SCRIPT = 'web/admin.html', 'web/admin.js'
COOKIE = 'shmtk_admin'
MAX_BODY = 32768
KINDS = {'answered': 'Хариулсан', 'referral': 'Хаана хандахыг хэлсэн', 'clarify': 'Тодруулга асуусан', 'not_found': 'Олдсонгүй'}


class AdminSite:
    """``reload`` puts the published version in front of visitors; ``log`` and ``feedback`` are the chat's own counts;
    ``speech`` is the speech-recognition service whose key only staff may change."""

    def __init__(self, root, *, log=None, feedback=None, reload=None, account=None, store=None, speech=None):
        self.root = Path(root)
        self.account = account or AdminAccount(self.root / FOLDER)
        self.store = store or AdminStore(self.root)
        self.log, self.feedback, self.reload, self.speech = log, feedback, reload or (lambda: None), speech
        self.answers = StaffAnswers([])
        self.refresh_answers()

    def refresh_answers(self):
        """A damaged version file gives no staff answers rather than stopping the chat."""
        try:
            self.answers = StaffAnswers(self.store.answers())
        except (AdminError, OSError, ValueError, KeyError, TypeError):
            self.answers = StaffAnswers([])

    def present(self):
        return (self.root / PAGE).is_file()

    def owns(self, path):
        return path in ('/admin', '/admin.js') or path.startswith('/api/admin/')

    @staticmethod
    def token(headers):
        try:
            morsel = SimpleCookie(headers.get('Cookie') or '').get(COOKIE)
        except CookieError:
            return None
        return morsel.value if morsel else None

    def file(self, path):
        """(bytes, content type) of the page or its script."""
        name, kind = (PAGE, 'text/html') if path == '/admin' else (SCRIPT, 'application/javascript')
        file = self.root / name
        if not file.is_file():
            raise AdminError('Хуудас алга.', 404)
        return file.read_bytes(), kind + '; charset=utf-8'

    def _signed_in(self, headers, *, change=False):
        session = self.account.session(self.token(headers))
        if session is None:
            raise AdminError('Нэвтрэх хугацаа дууссан. Дахин нэвтэрнэ үү.', 401)
        if change and headers.get('X-Admin-Token') != session['csrf']:
            raise AdminError('Хуудсаа дахин ачаална уу.', 403)
        return session

    def get(self, path, headers):
        """The JSON body of one GET."""
        if path == '/api/admin/state':
            session = self.account.session(self.token(headers))
            return dict(ready=self.account.exists(), signed_in=session is not None, min_password=MIN_PASSWORD,
                        email=session['email'] if session else None, token=session['csrf'] if session else None)
        self._signed_in(headers)
        if path == '/api/admin/overview':
            return self.overview()
        table = re.fullmatch(r'/api/admin/table/([a-z]{1,20})', path)
        if table:
            return self.store.view(table.group(1))
        if path == '/api/admin/all':
            return self.store.everything()
        if path == '/api/admin/speech':
            return self.speech_state()
        if path == '/api/admin/answers':
            state = self.store.current()
            return dict(answers=state['answers'], version=state['name'] or '')
        if path == '/api/admin/hours':
            state = self.store.current()
            return dict(state['general'], version=state['name'] or '')
        if path == '/api/admin/versions':
            return dict(versions=self.store.versions(), newer_import=self.store.newer_import)
        raise AdminError('Ийм хуудас алга.', 404)

    def speech_state(self):
        state = self.speech.status() if self.speech is not None else {}
        return dict(offered=self.speech is not None, configured=bool(state.get('configured')), ready=bool(state.get('ready')))

    def overview(self):
        """What visitors asked and did not get, and the counts; no question text beyond the masked waiting list."""
        log = self.log
        recording = bool(getattr(log, 'recording', False))
        queue = recording and getattr(log, 'review_queue', False) is True
        until = getattr(log, 'delete_by', None)
        votes = {'helped': 0, 'not_helped': 0}
        for row in (self.feedback.counts() if self.feedback is not None else []):
            votes['helped' if row['verdict'] == 'helpful' else 'not_helped'] += row['n']
        return dict(counting=recording, keeping=queue, days=getattr(log, 'review_days', None),
                    delete_by=until.isoformat() if hasattr(until, 'isoformat') else None,
                    waiting=grouped(log.review_rows()) if queue else [],
                    kinds=[[KINDS.get(kind, kind), n] for kind, n in (log.counts('outcome') if recording else [])],
                    by_day=[[day, n] for day, n in (log.counts('day') if recording else [])][-14:],
                    votes=votes, newer_import=self.store.newer_import, old_edits=self.store.old_edits,
                    damaged=self.store.damaged)

    def _keep_questions(self, on):
        """The waiting list of unanswered questions on or off, in the settings file too, so a restart keeps it. Off
        also deletes what was kept."""
        if on and not getattr(self.log, 'recording', False):
            raise AdminError('Асуултын тоолол унтраалттай байна. Эхлээд түүнийг асаана.', 409)
        path = self.root / 'config/question-log.json'
        settings = json.loads(path.read_text(encoding='utf-8'))
        settings['review_queue'] = on
        path.write_text(json.dumps(settings, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        if not on:
            self.log.review_queue = False       # first: a question asked meanwhile is not kept after all were deleted
            self.log.forget_all_review()
        self.log.review_queue = on

    def post(self, path, headers, body):
        """(JSON body, cookie to set or None) of one POST."""
        def fields(*names, optional=()):
            if set(names) - set(body) or set(body) - set(names) - set(optional):
                raise AdminError('Хүсэлт дутуу байна. Хуудсаа дахин ачаална уу.')
            return [body.get(name) for name in names + tuple(optional)]
        if path == '/api/admin/setup':
            email, password, again = fields('email', 'password', 'again')
            return {'ok': True}, self.account.create(email, password, again)
        if path == '/api/admin/login':
            email, password = fields('email', 'password')
            return {'ok': True}, self.account.sign_in(email, password)
        session = self._signed_in(headers, change=True)
        email = session['email']
        if path == '/api/admin/logout':
            self.account.sign_out(self.token(headers))
            return {'ok': True}, ''
        if path == '/api/admin/questions/keep':
            on, = fields('on')
            if not isinstance(on, bool):
                raise AdminError('Хүсэлт буруу байна.')
            self._keep_questions(on)
            return self.overview(), None
        if path == '/api/admin/questions/remove':
            wordings, = fields('wordings')
            if not isinstance(wordings, list) or not all(isinstance(one, str) for one in wordings) or len(wordings) > 500:
                raise AdminError('Хүсэлт буруу байна.')
            self.log.forget_review(wordings)
            return self.overview(), None
        if path == '/api/admin/speech':
            key, free, terms = fields('api_key', 'free_tier_confirmed', 'data_terms_confirmed')
            if self.speech is None:
                raise AdminError('Дуу таних үйлчилгээ алга.', 404)
            self.speech.configure(dict(api_key=key, free_tier_confirmed=free, data_terms_confirmed=terms, max_attempts=0,
                                       remember=True, continuous_use=True))
            return self.speech_state(), None
        if path == '/api/admin/speech/clear':
            fields()
            if self.speech is None:
                raise AdminError('Дуу таних үйлчилгээ алга.', 404)
            self.speech.clear()
            return self.speech_state(), None
        if path == '/api/admin/table':
            table, action, version, index, row, together = fields('table', 'action', 'version', optional=('index', 'row', 'together'))
            self.store.change(table, action, email, index=index, row=row, version=version, together=together is True)
            done = lambda: self.store.view(table)
        elif path == '/api/admin/answer':
            action, version, number, question, answer, source, until = fields(
                'action', 'version', optional=('number', 'question', 'answer', 'source', 'until'))
            if action == 'delete':
                self.store.delete_answer(email, number, version)
            elif action == 'save':
                self.store.save_answer(email, question, answer, source, until=until, number=number, version=version)
            else:
                raise AdminError('Ийм үйлдэл алга.', 404)
            done = lambda: dict(answers=self.store.answers(), version=self.store.active_name() or '')
        elif path == '/api/admin/hours':
            school_hours, lunch_break, version = fields('school_hours', 'lunch_break', 'version')
            self.store.set_hours(email, school_hours, lunch_break, version)
            done = lambda: dict(self.store.current()['general'], version=self.store.active_name() or '')
        elif path == '/api/admin/import/checked':
            fields()
            self.store.old_edits_checked(email)
            done = self.overview
        elif path == '/api/admin/versions/back':
            version, instead_of = fields('version', optional=('instead_of',))
            self.store.put_back(version, email, instead_of=instead_of)
            done = lambda: dict(versions=self.store.versions(), newer_import=self.store.newer_import)
        else:
            raise AdminError('Ийм үйлдэл алга.', 404)
        self.reload()
        self.refresh_answers()
        return done(), None
