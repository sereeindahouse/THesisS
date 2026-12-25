"""«Тус болсон уу?» and «Хариулт буруу / дутуу» under an answer, counted without any text (2026-12-21).

Board U1214-2 (the user, 12/14: no way for a visitor to say an answer was wrong or incomplete) and U1214-3 (no
rating after use). The board's own rule: «Хариултын текстийг хадгалахгүй, зөвхөн тоо».

How it works:
- When an answer is shown, `issue(result)` gives it a random one-time token kept only in this process's memory
  (never on disk), with what kind of answer it was: outcome (answered / referral / clarify / not_found), route
  and answer kind. The question and the reply text are not kept with it.
- The page sends the token back with one choice: `helpful`, `wrong`, `incomplete` or `other` (the visitor asked
  something else / the answer did not fit). `mark()` adds one to `feedback_counts(week, verdict, reason,
  outcome, route, answer_kind)` and forgets the token, so one answer counts once.
- Nothing that tells who or when within the week: no hour, no IP, no browser, no session, no question text, no
  row per vote — only a week's count per kind. A token unused for `token_minutes` is forgotten.

The question log's B2 review queue (question_log.py) is the one exception, and only when the school has switched
`review_queue` on: a question the visitor marks wrong or incomplete then goes to that queue masked, as the 12/08
research planned (3.3 «зочин «Хариулт буруу» гэж тэмдэглэсэн асуулт»). With the queue off (the default) the
question is never held, not even in memory.

config/answer-feedback.json: `enabled` (true/false), `path`, `delete_by` (YYYY-MM-DD or null; after it nothing is
written and the file is deleted). The copy for the school's web server is built with it switched off; the school
switches it on (tools/build_chat_clone.py).
"""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time

from question_log import ULAANBAATAR, _codes, _week, outcome, sensitive_topics

CONFIG_PATH = 'config/answer-feedback.json'
DEFAULTS = dict(enabled=False, path='runtime/question-log/feedback.sqlite3', delete_by=None, token_minutes=60)
# The page's four buttons -> (verdict, reason).
CHOICES = {'helpful': ('helpful', ''), 'wrong': ('not_helpful', 'wrong'),
           'incomplete': ('not_helpful', 'incomplete'), 'other': ('not_helpful', 'other')}
TOKEN = re.compile(r'[0-9a-f]{32}')
MAX_TOKENS = 5000
SCHEMA = """CREATE TABLE IF NOT EXISTS feedback_counts (
    week TEXT NOT NULL, verdict TEXT NOT NULL, reason TEXT NOT NULL, outcome TEXT NOT NULL,
    route TEXT NOT NULL, answer_kind TEXT NOT NULL, n INTEGER NOT NULL,
    PRIMARY KEY (week, verdict, reason, outcome, route, answer_kind)
)"""


def _date(value):
    if value in (None, ''):
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def load_settings(root):
    """config/answer-feedback.json over DEFAULTS, checked; raises ValueError on a wrong value."""
    settings = dict(DEFAULTS)
    file = Path(root) / CONFIG_PATH
    if file.is_file():
        settings.update(json.loads(file.read_text(encoding='utf-8-sig')))
    if not isinstance(settings.get('enabled'), bool):
        raise ValueError('answer-feedback.json: enabled is true/false.')
    minutes = settings.get('token_minutes')
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 24 * 60:
        raise ValueError('answer-feedback.json: token_minutes is 1–1440.')
    settings['delete_by'] = _date(settings.get('delete_by'))
    path = Path(settings['path'])
    settings['path'] = path if path.is_absolute() else Path(root) / path
    return settings


class AnswerFeedback:
    def __init__(self, path, enabled=True, *, delete_by=None, token_minutes=60, now=None, clock=None,
                 recording=True):
        self.path = Path(path)
        self.enabled = bool(enabled)
        self.recording = self.enabled and bool(recording)
        self.delete_by = _date(delete_by)
        self.token_seconds = int(token_minutes) * 60
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._tokens = {}                  # token -> (issued at, outcome, route, answer kind, question or None)
        # The file is made by the first rating, not here: a server that only shows answers leaves no file.
        if self.enabled and self._expired():
            self.recording = False
            self._delete_file()

    @classmethod
    def from_config(cls, root):
        settings = load_settings(root)
        return cls(settings['path'], settings['enabled'], delete_by=settings['delete_by'],
                   token_minutes=settings['token_minutes'])

    @classmethod
    def for_report(cls, root):
        """The existing file opened for counting only (never records); None when there is no file."""
        settings = load_settings(root)
        if not settings['path'].is_file():
            return None
        return cls(settings['path'], True, delete_by=settings['delete_by'], recording=False)

    def _expired(self):
        return self.delete_by is not None and self._now().astimezone(ULAANBAATAR).date() >= self.delete_by

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=5)
        connection.execute('PRAGMA secure_delete=ON')
        connection.execute('PRAGMA journal_mode=DELETE')
        return connection

    def _delete_file(self):
        for leftover in (self.path, Path(f'{self.path}-journal'), Path(f'{self.path}-wal'), Path(f'{self.path}-shm')):
            try:
                leftover.unlink()
            except OSError:
                pass

    def _forget_old(self, now):
        """Drop tokens past their time, then the oldest while there are too many (caller holds the lock)."""
        for token in [token for token, entry in self._tokens.items() if now - entry[0] > self.token_seconds]:
            del self._tokens[token]
        while len(self._tokens) >= MAX_TOKENS:
            del self._tokens[next(iter(self._tokens))]

    def issue(self, result, question=None):
        """A one-time token for this answer, or None (switched off, past delete_by, or a crisis answer).

        `question` is held in memory only when the caller passes it (the B2 review queue is on); never on disk here."""
        if not self.recording or not isinstance(result, dict):
            return None
        if self._expired():
            self.recording = False
            return None
        if result.get('reason_code') == 'safety_support':
            return None                       # a crisis reply asks for no rating
        entry = (outcome(result), str(result.get('route') or ''), str(_codes(result, 'answer_kind') or ''),
                 question if isinstance(question, str) and question.strip() else None)
        token = secrets.token_hex(16)
        with self._lock:
            now = self._clock()
            self._forget_old(now)
            self._tokens[token] = (now,) + entry
        return token

    def mark(self, token, choice):
        """Count one choice for one answer; the token is then forgotten. Returns (counted, (question, outcome) or None);
        the pair only for «буруу / дутуу» when the question was held (B2 queue on) and is not a sensitive one.

        ValueError for a malformed token or an unknown choice; (False, None) for a token that is unknown, used or old."""
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise ValueError('Үнэлгээний түлхүүр буруу.')
        if not isinstance(choice, str) or choice not in CHOICES:
            raise ValueError('Үнэлгээ нь helpful, wrong, incomplete, other-ийн нэг.')
        with self._lock:
            entry = self._tokens.pop(token, None)
            if entry is not None and self._clock() - entry[0] > self.token_seconds:
                entry = None
        if entry is None or not self.recording:
            return False, None
        if self._expired():
            self.recording = False
            self._delete_file()
            return False, None
        _, kind, route, answer_kind, question = entry
        verdict, reason = CHOICES[choice]
        week = _week(self._now().astimezone(ULAANBAATAR).date())
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock, closing(self._connect()) as connection, connection:
                connection.execute(SCHEMA)
                connection.execute(
                    'INSERT INTO feedback_counts (week, verdict, reason, outcome, route, answer_kind, n) '
                    'VALUES (?,?,?,?,?,?,1) ON CONFLICT(week, verdict, reason, outcome, route, answer_kind) '
                    'DO UPDATE SET n = n + 1', (week, verdict, reason, kind, route, answer_kind))
        except (OSError, sqlite3.Error):
            return False, None
        flagged = ((question, kind) if reason in ('wrong', 'incomplete') and question and not sensitive_topics(question)
                   else None)
        return True, flagged

    def counts(self):
        """Every week's counts (no text in them), oldest first."""
        if not self.enabled or not self.path.is_file():
            return []
        with self._lock, closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(
                'SELECT week, verdict, reason, outcome, route, answer_kind, n FROM feedback_counts '
                'ORDER BY week, verdict, reason, outcome, route, answer_kind')]

    def state(self):
        """What the page may know: whether the buttons are on."""
        return {'enabled': bool(self.recording and not self._expired())}
