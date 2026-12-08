"""Visitors' questions, stored without who asked them (2026-12-07).

The user, 12/07: «хүмүүсийн асуултыг яаж хадгалах билээ — судлаад хий». Real reception questions are the
data the final evaluation needs (2027, W18–W19) and they show which answers are missing.

Kept for each question: the minute it was asked (UTC), the question with personal identifiers masked, which
kinds were masked, typed or spoken, whether it used the previous question, what kind of reply it got
(answered / referral / clarify / not_found), the route and reason codes, the stored answer's id, the time
the reply took, and the content release.
Never kept: IP address, browser, cookies, accounts, the reply text, audio.
Masked before saving: e-mail addresses, Mongolian registration numbers (two letters and eight digits),
phone numbers (8 digits, with or without +976), card or account numbers and any other run of six or more
digits. A year range («2025-2026») is not a phone number and stays.
Records older than `retention_days` are deleted when the log opens and once a day after that; after
`delete_by` (a date) every record is deleted.
The log is off unless `config/question-log.json` switches it on; switching it on for real visitors needs
the notice on the page and the school's permission. Even then the question text is kept only with
`store_text: true` (12/08 research, reports/Асуулт хадгалах судалгаа 2026-12-08.md: a log without text by
default; the text only after the school's lawyer agrees, for 7–30 days); without it the row keeps the
codes above and the question text is empty.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
import threading

CONFIG_PATH = 'config/question-log.json'
DEFAULTS = dict(enabled=False, path='runtime/question-log/questions.sqlite3', retention_days=30, store_text=False,
                delete_by=None)

EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
# Two Cyrillic letters and eight digits (a space or hyphen may follow the letters).
REGISTER = re.compile(r'(?<![^\W\d_])[А-ЯЁӨҮа-яёөү]{2}[\s-]?\d{8}(?!\d)')
PHONE_INTL = re.compile(r'\+976[\s-]?\d{4}[\s-]?\d{4}(?!\d)')
# Nine or more digits (card, account): before the 8-digit phone, so a card is not read as two phones.
LONG_NUMBER = re.compile(r'(?<!\d)\d(?:[\s-]?\d){8,}(?!\d)')
PHONE = re.compile(r'(?<!\d)\d{4}[\s-]?\d{4}(?!\d)')
SHORT_NUMBER = re.compile(r'(?<!\d)\d(?:[\s-]?\d){5,6}(?!\d)')
YEAR_RANGE = re.compile(r'(?:19|20)\d{2}\s?[-–]\s?(?:19|20)\d{2}')
MASKS = (('email', EMAIL, '[имэйл]'), ('register', REGISTER, '[регистр]'), ('phone', PHONE_INTL, '[утас]'),
         ('number', LONG_NUMBER, '[дугаар]'), ('phone', PHONE, '[утас]'), ('number', SHORT_NUMBER, '[дугаар]'))
SCHEMA = """CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    asked_minute TEXT NOT NULL,
    question TEXT NOT NULL,
    masked TEXT NOT NULL,
    input TEXT NOT NULL,
    follow_up INTEGER NOT NULL,
    outcome TEXT NOT NULL,
    route TEXT,
    reason TEXT,
    faq_id TEXT,
    seconds REAL,
    release TEXT
)"""


def mask(text):
    """(text with identifiers replaced, sorted kinds that were replaced)."""
    found = set()
    for kind, pattern, label in MASKS:
        def replace(match, kind=kind, label=label):
            if kind in ('phone', 'number') and YEAR_RANGE.fullmatch(match.group().strip()):
                return match.group()
            found.add(kind)
            return label
        text = pattern.sub(replace, text)
    return text, sorted(found)


def outcome(result):
    """answered / referral / clarify / not_found, from the reply the page receives."""
    parts = result.get('parts') or [result]
    if any(part.get('answer') for part in parts):
        return 'answered'
    if any(part.get('clarification') for part in parts):
        return 'clarify'
    if result.get('referral') or any(part.get('referral') for part in parts):
        return 'referral'
    return 'not_found'


def _codes(result, key):
    values = [part.get(key) for part in (result.get('parts') or [result])]
    return ','.join(str(value) for value in values if value) or None


class QuestionLog:
    def __init__(self, path, retention_days=30, enabled=True, now=None, store_text=False, delete_by=None):
        self.path = Path(path)
        self.retention = timedelta(days=int(retention_days))
        self.enabled = bool(enabled)
        self.store_text = store_text is True
        self.delete_by = datetime.fromisoformat(delete_by).date() if delete_by else None
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()
        self._purged = None
        if self.enabled:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._execute(SCHEMA)
            self.purge()

    @classmethod
    def from_config(cls, root):
        settings = dict(DEFAULTS)
        file = Path(root) / CONFIG_PATH
        if file.is_file():
            settings.update(json.loads(file.read_text(encoding='utf-8')))
        if (not isinstance(settings.get('enabled'), bool) or not isinstance(settings.get('store_text'), bool)
                or int(settings.get('retention_days', 0)) < 1):
            raise ValueError('question-log.json: enabled and store_text are true/false; retention_days at least 1.')
        path = Path(settings['path'])
        return cls(path if path.is_absolute() else Path(root) / path, settings['retention_days'], settings['enabled'],
                   store_text=settings['store_text'], delete_by=settings.get('delete_by'))

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=5)
        connection.execute('PRAGMA journal_mode=WAL')
        return connection

    def _execute(self, sql, params=()):
        """One statement in its own transaction; the connection is closed again (Windows keeps open files locked)."""
        with self._lock, closing(self._connect()) as connection:
            with connection:
                return connection.execute(sql, params).rowcount

    def purge(self):
        """Delete records older than the retention period; returns how many."""
        if not self.enabled:
            return 0
        now = self._now()
        if self.delete_by and now.date() >= self.delete_by:
            cutoff = '9999'                      # the fixed deletion date has come: everything goes
        else:
            cutoff = (now - self.retention).strftime('%Y-%m-%dT%H:%M')
        removed = self._execute('DELETE FROM questions WHERE asked_minute < ?', (cutoff,))
        self._purged = now.date()
        return removed

    def record(self, question, result, *, seconds=None, input_kind='typed', follow_up=False, release=None):
        """Store one question; never raises into the reply (a full disk must not stop the chat)."""
        if not self.enabled or not isinstance(question, str) or not question.strip():
            return False
        try:
            now = self._now()
            if self._purged != now.date():
                self.purge()
            if self.delete_by and now.date() >= self.delete_by:
                return False
            text, kinds = mask(' '.join(question.split())[:1000])
            if not self.store_text:
                text = ''                       # a log without the question's words (the default)
            row = (now.strftime('%Y-%m-%dT%H:%M'), text, ','.join(kinds), input_kind if input_kind in (
                'typed', 'voice', 'edited_voice') else 'typed', int(bool(follow_up)), outcome(result),
                result.get('route'), _codes(result, 'reason_code'), _codes(result, 'answer_faq_id'),
                None if seconds is None else round(float(seconds), 2), release)
            self._execute('INSERT INTO questions (asked_minute, question, masked, input, follow_up, outcome, '
                          'route, reason, faq_id, seconds, release) VALUES (?,?,?,?,?,?,?,?,?,?,?)', row)
            return True
        except (OSError, sqlite3.Error, ValueError, TypeError):
            return False

    def rows(self, limit=1000):
        if not self.enabled or not self.path.is_file():
            return []
        with self._lock, closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(
                'SELECT * FROM questions ORDER BY id DESC LIMIT ?', (int(limit),))]
