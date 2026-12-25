"""Visitors' questions, counted without the question's words or who asked (2026-12-07; text-free 2026-12-09).

The user, 12/07: «хүмүүсийн асуултыг яаж хадгалах билээ — судлаад хий». The 12/08 research
(reports/Асуулт хадгалах судалгаа 2026-12-08.md, 3.1–3.11) chose a log without text (B1) for public
visitors; the question text is kept only in a separate queue (B2) after the school's lawyer agrees.

Main table `questions` (B1, 3.3), one row per question:
    asked_hour (Ulaanbaatar time, YYYY-MM-DDTHH; never minutes), weekday (1 = Monday … 7), input (typed /
    voice / edited_voice), follow_up, outcome (answered / referral / clarify / not_found), route, reason,
    faq_id, answer_kind, seconds, release, notice_version.
Never kept anywhere: IP, browser, cookies, session or chat IDs, minutes, the reply text, audio.
Not kept in the main table: the question text and which identifiers it held (3.3: «үндсэн хүснэгтээс хасна»).

Sensitive topics (3.4 M10: health, pregnancy, disability, religion, criminal record, sexual life, origin)
never get a row; only `topic_counts(week, topic, outcome, n)` grows (3.3 «Эмзэг сэдэв»).

`review_queue` (B2, 3.3) gets the masked text, the masked kinds, the ISO week and the outcome — only when
`review_queue: true` in config/question-log.json, only for not_found questions, never for sensitive ones, with
no ID that links it to the main table, and for at most `review_days` (≤ 14) days (3.6). `store_text` (the
12/07 switch) no longer puts text anywhere.
2026-12-09 (3.3 «холбох ID байхгүй»): the week, not the day, so a review row cannot be lined up with a main-table
row by its date. This only holds when a week has several not_found questions: in a week with a single one, the
masked text still points to that week's one not_found row (its hour, weekday, input). Rows are deleted by week,
never later than review_days after the week began.

`no_log=True` (the visitor's «Хадгалуулахгүй», 3.5 a) writes nothing; only with `count_opt_outs: true` is a
day's opt-out count kept, without text (3.3 leaves that choice to the student).

`delete_by` (3.6): switching the log on needs this date; after it `record()` writes nothing and the next
open deletes every row and the file. Old rows are purged when the log opens, on the first record of each new
day and by `tools/question_log_report.py --purge` (a daily Task Scheduler job, 3.6). SQLite runs with
secure_delete=ON and journal_mode=DELETE so deleted rows are overwritten and no WAL copy stays (3.6).

The log is not switched on together with an optional step the school has not reviewed (3.7 «Гадагш урсгал»):
`from_config(..., outbound_text=True)` refuses to switch the log on.

`mask()` implements 3.4 M1–M9; M11 (a lone personal name such as «Бат-Эрдэнэ») cannot be found reliably and
is left for the B2 manual review — B1 keeps no text, so it is not a problem there.
"""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading

from safety_support import crisis_question

CONFIG_PATH = 'config/question-log.json'
DEFAULTS = dict(enabled=False, path='runtime/question-log/questions.sqlite3', retention_days=None, delete_by=None,
                review_queue=False, review_days=14, count_opt_outs=False, store_text=False)
# Mongolia has kept UTC+8 all year since 2017; a fixed offset needs no tz database on Windows.
ULAANBAATAR = timezone(timedelta(hours=8))
INPUT_KINDS = ('typed', 'voice', 'edited_voice')
MAX_REVIEW_DAYS = 14   # 3.6: B2 text at most 14 days

# --- 3.4 masking rules (2026-12-09) -------------------------------------------------------------------------
LETTER = 'A-Za-zА-ЯЁӨҮа-яёөү'
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')                                              # M1
# 2026-12-09 (3.4 M1): «bat@gmail» with no domain ending is an address too; a full one is already replaced above.
EMAIL_BARE = re.compile(r'[\w.+-]+@[\w-]+(?!\w|\.\w)')
URL = re.compile(r'(?:https?://\S+|www\.\S+|(?<![\w@.])(?:[\w-]+\.)+(?:com|mn|net|org|io|me)\b(?:/\S*)?)',
                 re.IGNORECASE)                                                                # M2
HANDLE = re.compile(r'(?<![\w.])@[\w.]{2,}')                                                     # M3
# M4: two letters, Cyrillic or Latin or mixed («УA12345678»), then eight digits; before the phone rules.
REGISTER = re.compile(rf'(?<![^\W\d_])[{LETTER}]{{2}}[\s-]?\d{{8}}(?!\d)')
# 2026-12-09 (3.4 M5–M8): digits may be joined by a space, or by «-», «–», «.» or «/» with optional spaces
# («9911 - 2233», «99.11.22.33», «9911/2233»).
SEP = r'(?:\s?[-–./]\s?|\s)?'
PHONE_INTL = re.compile(rf'\+976{SEP}\d{{4}}{SEP}\d{{4}}(?!\d)')                                     # M5
LONG_NUMBER = re.compile(rf'(?<!\d)\d(?:{SEP}\d){{8,}}(?!\d)')                                     # M6: 9+ digits
# M7: exactly eight digits in any grouping («99-11-22-33», «9911 22 33», «99 112 233») — all of it.
PHONE = re.compile(rf'(?<!\d)\d(?:{SEP}\d){{7}}(?!\d)')
SHORT_NUMBER = re.compile(rf'(?<!\d)\d(?:{SEP}\d){{5,6}}(?!\d)')                                   # M8: 6–7 digits
# M9: «Б.Болд», «Б.Болдоос», «Б. Бат-Эрдэнэ», also «б.болд» and «B.Bold» (2026-12-09) — an initial, a dot and a
# name with its case ending. «ж.нь» («жишээ нь») is an abbreviation, not a name.
NAME_LETTER = 'А-ЯЁӨҮA-Zа-яёөүa-z'
INITIAL_NAME = re.compile(rf'(?<![^\W\d_])(?![жЖ]\.\s?нь(?![а-яёөү]))[{NAME_LETTER}]\.\s?'
                          rf'([{NAME_LETTER}][а-яёөүa-z]+(?:-[{NAME_LETTER}][а-яёөүa-z]+)?)')
# 2026-12-09: a school year («2025-2026», «2025 2026») and a full date («2026-12-09», «2026.12.09») are not phones.
# They are set aside before the number rules run, so «2026-12-09» is not cut into «2026-12» and «09» either.
DATE_SPAN = re.compile(r'(?<!\d)(?:(?:19|20)\d{2}([-./])(?:0?[1-9]|1[0-2])\1(?:0?[1-9]|[12]\d|3[01])'
                       r'|((?:19|20)\d{2})(\s?[-–/]\s?|\s)((?:19|20)\d{2}))(?!\d)')
# M5–M8 money exemption: a currency word right after the number, or «төлбөр» up to two words before it.
# 2026-12-09: «сая»/«мянга» only as whole words («саяхан» is "recently"), and never for exactly eight digits —
# «99112233 сая» is far likelier a phone number than 99 trillion.
CURRENCY_AFTER = re.compile(r'\s?(?:төгрөг|төг(?![а-яёөүa-z])|₮)', re.IGNORECASE)
AMOUNT_AFTER = re.compile(r'\s?(?:сая(?![а-яёөү])|мянга(?:н)?(?![а-яёөү]))', re.IGNORECASE)
FEE_BEFORE = re.compile(r'төлбөр\S*(?:\s+\S+){0,2}\s*$', re.IGNORECASE)
TRAILING = '.,!?;:)»"\''
SCHOOL_DOMAIN = 'nmct.edu.mn'
MASKS = (('email', EMAIL, '[имэйл]'), ('email', EMAIL_BARE, '[имэйл]'), ('link', URL, '[холбоос]'),
         ('handle', HANDLE, '[хаяг]'), ('register', REGISTER, '[регистр]'), ('phone', PHONE_INTL, '[утас]'), ('number', LONG_NUMBER, '[дугаар]'),
         ('phone', PHONE, '[утас]'), ('number', SHORT_NUMBER, '[дугаар]'))

# M10 sensitive topics: word starts (lower case), matched at the start of a word so «ялгаа» is not «ял»;
# a trailing $ means the whole word («дох» but not «дохио»).
SENSITIVE = {
    'health': ('эрүүл мэнд', 'өвчин', 'өвчн', 'өвчт', 'өвдсөн', 'өвдөж', 'өвддөг', 'эмчилгээ', 'эмчлүүл', 'эмнэлэг',
               'эмнэлг', 'шижин', 'хавдар', 'сэтгэцийн', 'сэтгэл гутрал', 'хдхв', 'дох$', 'сүрьеэ', 'астма',
               'харшилтай', 'мэс засал', 'хагалгаа'),
    'pregnancy': ('жирэмсэн', 'жирэмслэ', 'төрөх амралт', 'хүүхэд тээ', 'үр хөндөлт'),
    'disability': ('хөгжлийн бэрхшээл', 'тахир дутуу', 'тэргэнцэр', 'сонсголгүй', 'хараагүй хүн', 'хараагүй оюутан'),
    'religion': ('шашин', 'шашны', 'христ', 'лалын', 'мусульман', 'сүм хийд', 'бурхны шашин', 'намаз', 'библи'),
    'criminal_record': ('ял шийтгэл', 'ялтай', 'ял эдэл', 'шорон', 'хорих анги', 'гэмт хэрэг', 'яллагдагч',
                        'цагдаад баривчл'),
    'sexual_life': ('бэлгийн', 'ижил хүйс', 'лгбт'),
    'origin': ('үндэс угсаа', 'яс үндэс', 'арьсны өнгө'),
}
_SENSITIVE_PATTERNS = {topic: re.compile('|'.join(
    rf'(?<![{LETTER}]){re.escape(stem[:-1])}(?![{LETTER}])' if stem.endswith('$') else rf'(?<![{LETTER}]){re.escape(stem)}'
    for stem in stems)) for topic, stems in SENSITIVE.items()}

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY,
        asked_hour TEXT NOT NULL,
        weekday INTEGER NOT NULL,
        input TEXT NOT NULL,
        follow_up INTEGER NOT NULL,
        outcome TEXT NOT NULL,
        route TEXT,
        reason TEXT,
        faq_id TEXT,
        answer_kind TEXT,
        seconds REAL,
        release TEXT,
        notice_version TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS topic_counts (
        week TEXT NOT NULL, topic TEXT NOT NULL, outcome TEXT NOT NULL, n INTEGER NOT NULL,
        PRIMARY KEY (week, topic, outcome)
    )""",
    # A random key, not a rowid: insertion order must not line up with the main table (3.3 «холбох ID байхгүй»).
    """CREATE TABLE IF NOT EXISTS review_queue (
        key TEXT PRIMARY KEY,
        asked_week TEXT NOT NULL,
        question TEXT NOT NULL,
        masked TEXT NOT NULL,
        outcome TEXT NOT NULL,
        flagged_by_visitor INTEGER NOT NULL DEFAULT 0,
        notice_version TEXT
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS opt_out_counts (day TEXT PRIMARY KEY, n INTEGER NOT NULL)""",
)
TABLES = ('questions', 'topic_counts', 'review_queue', 'opt_out_counts')


def _money(text, start, end, digits):
    """3.4 M5–M8 exemption: «1 200 000 төгрөг», «2 400 000₮», «350 мянган», «төлбөр 350000» stay.

    2026-12-09: eight digits stay only before the currency itself; «төлбөр» before a number exempts 6–7 digits only
    («төлбөр төлөх 97699112233» is a phone with the country code)."""
    if CURRENCY_AFTER.match(text, end):
        return True
    if digits == 8:
        return False
    if AMOUNT_AFTER.match(text, end):
        return True
    return digits < 8 and bool(FEE_BEFORE.search(text[:start]))


def _date_like(match):
    """A full date, or a school year («2025-2026»; «2025 2026» only when at most ten years apart) — 2026-12-09."""
    if match.group(1) or (match.group(3) or '').strip():
        return True
    return 0 < int(match.group(4)) - int(match.group(2)) <= 10


def _split_trailing(value):
    stripped = value.rstrip(TRAILING)
    return stripped, value[len(stripped):]


def mask(text, keep_names=()):
    """(text with identifiers replaced, sorted kinds that were replaced) — 3.4 M1–M9.

    keep_names: name starts from the staff table (M9: a staff member's «Б.Болд» stays); empty masks them all.
    """
    found = set()
    kept = []                                          # dates set aside; a private-use mark holds their place

    def set_aside(match):
        if not _date_like(match):
            return match.group()
        kept.append(match.group())
        return chr(0xE000 + len(kept) - 1)
    text = DATE_SPAN.sub(set_aside, text)
    for kind, pattern, label in MASKS:
        def replace(match, kind=kind, label=label):
            value = match.group()
            if kind == 'link':
                value, tail = _split_trailing(value)
                host = re.sub(r'^(?:https?://)?(?:www\.)?', '', value, flags=re.IGNORECASE).split('/')[0].lower()
                if host == SCHOOL_DOMAIN or host.endswith('.' + SCHOOL_DOMAIN):
                    return match.group()                  # the school's own site stays (M2)
                found.add(kind)
                return label + tail
            if kind == 'handle':
                value, tail = _split_trailing(value)
                found.add(kind)
                return label + tail
            if kind in ('phone', 'number'):
                digits = sum(ch.isdigit() for ch in value)
                if not value.startswith('+') and _money(match.string, match.start(), match.end(), digits):
                    return value
            found.add(kind)
            return label
        text = pattern.sub(replace, text)
    for index, value in enumerate(kept):
        text = text.replace(chr(0xE000 + index), value)
    keep = tuple(name.lower() for name in keep_names if name)

    def name(match):
        if keep and match.group(1).lower().startswith(keep):
            return match.group()
        found.add('name')
        return '[нэр]'
    text = INITIAL_NAME.sub(name, text)
    return text, sorted(found)


def sensitive_topics(*texts):
    """Sorted M10 topics found in any of the texts (lower-cased, spaces collapsed)."""
    joined = ' '.join(' '.join(text.split()).lower() for text in texts if isinstance(text, str)) + ' '
    found = [topic for topic, pattern in _SENSITIVE_PATTERNS.items() if pattern.search(joined)]
    return sorted(found + ['self_harm'] if crisis_question(joined) else found)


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
    return ','.join(dict.fromkeys(str(value) for value in values if value)) or None


def _week(day):
    """ISO week label «2026-W50»; labels sort in time order."""
    year, week, _ = day.isocalendar()
    return f'{year}-W{week:02d}'


def _date(value):
    if value in (None, ''):
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def load_settings(root):
    """config/question-log.json over DEFAULTS, checked; raises ValueError on a wrong value."""
    settings = dict(DEFAULTS)
    file = Path(root) / CONFIG_PATH
    if file.is_file():
        settings.update(json.loads(file.read_text(encoding='utf-8')))
    for key in ('enabled', 'review_queue', 'count_opt_outs', 'store_text'):
        if not isinstance(settings.get(key), bool):
            raise ValueError(f'question-log.json: {key} is true/false.')
    retention = settings.get('retention_days')
    if retention is not None and (isinstance(retention, bool) or int(retention) < 1):
        raise ValueError('question-log.json: retention_days is null or at least 1.')
    if not 1 <= int(settings.get('review_days') or 0) <= MAX_REVIEW_DAYS:
        raise ValueError('question-log.json: review_days is 1–14.')
    settings['delete_by'] = _date(settings.get('delete_by'))
    path = Path(settings['path'])
    settings['path'] = path if path.is_absolute() else Path(root) / path
    return settings


class QuestionLog:
    def __init__(self, path, retention_days=None, enabled=True, now=None, store_text=False, delete_by=None, *,
                 review_queue=False, review_days=MAX_REVIEW_DAYS, count_opt_outs=False, recording=True):
        self.path = Path(path)
        self.retention = timedelta(days=int(retention_days)) if retention_days else None
        self.enabled = bool(enabled)
        self.recording = self.enabled and bool(recording)
        # store_text is the 12/07 switch: kept as an argument so old callers work, but it adds no text (3.3).
        self.review_queue = review_queue is True
        self.review_days = max(1, min(int(review_days), MAX_REVIEW_DAYS))
        self.count_opt_outs = count_opt_outs is True
        self.delete_by = _date(delete_by)
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()
        self._purged = None
        if self.enabled:
            if self._expired():
                self.recording = False
                self.purge()                           # past delete_by: remove everything, create nothing
            else:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self._lock, closing(self._connect()) as connection, connection:
                    columns = {row[1] for row in connection.execute('PRAGMA table_info(questions)')}
                    if 'question' in columns:      # a 12/07 table that could hold text: dropped, not migrated (3.3)
                        connection.execute('DROP TABLE questions')
                    review = {row[1] for row in connection.execute('PRAGMA table_info(review_queue)')}
                    if 'asked_date' in review:     # 2026-12-09: a by-day B2 table (≤ 14 days of rows) is dropped
                        connection.execute('DROP TABLE review_queue')
                    for statement in SCHEMA:
                        connection.execute(statement)
                self.purge()

    @classmethod
    def from_config(cls, root, *, outbound_text=False):
        """The log as config/question-log.json sets it; refuses to switch on without delete_by or while an optional
        step the school has not reviewed is on (3.6, 3.7)."""
        settings = load_settings(root)
        if settings['enabled']:
            if settings['delete_by'] is None:
                raise ValueError('question-log.json: delete_by (YYYY-MM-DD) is needed to switch the log on.')
            if outbound_text:
                raise ValueError('question-log.json: the log stays off while an optional unreviewed step is on (report 3.7).')
        return cls(settings['path'], settings['retention_days'], settings['enabled'], delete_by=settings['delete_by'],
                   review_queue=settings['review_queue'], review_days=settings['review_days'],
                   count_opt_outs=settings['count_opt_outs'])

    @classmethod
    def for_report(cls, root, now=None):
        """The existing log file opened for counting and purging only (never records); None when there is no file."""
        settings = load_settings(root)
        if not settings['path'].is_file():
            return None
        return cls(settings['path'], settings['retention_days'], True, now=now, delete_by=settings['delete_by'],
                   review_queue=settings['review_queue'], review_days=settings['review_days'], recording=False)

    def _local_now(self):
        return self._now().astimezone(ULAANBAATAR)

    def _expired(self, local=None):
        return self.delete_by is not None and (local or self._local_now()).date() >= self.delete_by

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=5)
        # Per connection (3.6): deleted rows are overwritten, and no WAL file keeps a copy after a delete.
        connection.execute('PRAGMA secure_delete=ON')
        connection.execute('PRAGMA journal_mode=DELETE')
        return connection

    def _write(self, statements):
        """Statements in one transaction; the connection is closed again (Windows keeps open files locked)."""
        with self._lock, closing(self._connect()) as connection:
            with connection:
                return sum(max(connection.execute(sql, params).rowcount, 0) for sql, params in statements)

    def purge(self):
        """Delete rows past their time; after delete_by every row and the file itself. Returns rows removed."""
        if not self.enabled:
            return 0
        local = self._local_now()
        self._purged = local.date()
        if self._expired(local):
            return self._delete_everything()
        if not self.path.is_file():
            return 0
        statements = []
        if self.retention:
            cutoff = (local - self.retention).strftime('%Y-%m-%dT%H')
            statements.append(('DELETE FROM questions WHERE asked_hour < ?', (cutoff,)))
            statements.append(('DELETE FROM topic_counts WHERE week < ?', (_week(local - self.retention),)))
            statements.append(('DELETE FROM opt_out_counts WHERE day < ?', ((local - self.retention).date().isoformat(),)))
        # A week goes once review_days have passed since it began, so no row stays longer than review_days (3.6).
        statements.append(('DELETE FROM review_queue WHERE asked_week <= ?',
                           (_week(local.date() - timedelta(days=self.review_days)),)))
        return self._write(statements)

    def _delete_everything(self):
        removed = 0
        if self.path.is_file():
            try:
                removed = self._write([(f'DELETE FROM {table}', ()) for table in TABLES])
            except sqlite3.Error:
                pass
            for leftover in (self.path, Path(f'{self.path}-journal'), Path(f'{self.path}-wal'),
                             Path(f'{self.path}-shm'), self.path.parent / 'access.jsonl'):
                try:
                    leftover.unlink()
                except OSError:
                    pass
        return removed

    def record(self, question, result, *, seconds=None, input_kind='typed', follow_up=False, release=None,
               no_log=False, notice_version=None, flagged_by_visitor=False):
        """Count one question; never raises into the reply (a full disk must not stop the chat). True if written."""
        if not self.recording or not isinstance(question, str) or not question.strip() or not isinstance(result, dict):
            return False
        try:
            local = self._local_now()
            if self._purged != local.date():
                self.purge()
            if self._expired(local):
                self.recording = False                # 3.1 (5): after delete_by nothing is written
                return False
            kind = outcome(result)
            if no_log:                                # 3.5 a «Хадгалуулахгүй»: nothing, unless the count is switched on
                if not self.count_opt_outs:
                    return False
                self._write([('INSERT INTO opt_out_counts (day, n) VALUES (?, 1) '
                              'ON CONFLICT(day) DO UPDATE SET n = n + 1', (local.date().isoformat(),))])
                return True
            question = ' '.join(question.split())[:1000]
            read_as = (result.get('latin_script') or {}).get('read_as')
            topics = sensitive_topics(question, read_as)
            if result.get('reason_code') == 'safety_support' and 'self_harm' not in topics:
                topics = sorted(topics + ['self_harm'])
            if topics:                                # 3.3 «Эмзэг сэдэв»: no row, only the week's count
                label = _week(local)
                self._write([('INSERT INTO topic_counts (week, topic, outcome, n) VALUES (?, ?, ?, 1) '
                              'ON CONFLICT(week, topic, outcome) DO UPDATE SET n = n + 1', (label, topic, kind))
                             for topic in topics])
                return True
            statements = [(
                'INSERT INTO questions (asked_hour, weekday, input, follow_up, outcome, route, reason, faq_id, '
                'answer_kind, seconds, release, notice_version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                (local.strftime('%Y-%m-%dT%H'), local.isoweekday(),
                 input_kind if input_kind in INPUT_KINDS else 'typed', int(bool(follow_up)), kind,
                 result.get('route'), _codes(result, 'reason_code'), _codes(result, 'answer_faq_id'),
                 _codes(result, 'answer_kind'), None if seconds is None else round(float(seconds), 2), release,
                 notice_version))]
            if self.review_queue and (kind == 'not_found' or flagged_by_visitor):
                text, kinds = mask(question)
                statements.append(('INSERT INTO review_queue (key, asked_week, question, masked, outcome, '
                                   'flagged_by_visitor, notice_version) VALUES (?,?,?,?,?,?,?)',
                                   (secrets.token_hex(12), _week(local), text, ','.join(kinds), kind,
                                    int(bool(flagged_by_visitor)), notice_version)))
            self._write(statements)
            return True
        except (OSError, sqlite3.Error, ValueError, TypeError):
            return False

    def flag(self, question, kind):
        """A question the visitor marked «Хариулт буруу / дутуу» (answer_feedback.py), masked into the B2 queue only;
        no main-table row (the question was counted when asked). Nothing unless review_queue is on. True if written."""
        if not self.recording or not self.review_queue or not isinstance(question, str) or not question.strip():
            return False
        try:
            local = self._local_now()
            if self._expired(local):
                self.recording = False
                return False
            question = ' '.join(question.split())[:1000]
            if sensitive_topics(question):
                return False
            text, kinds = mask(question)
            self._write([('INSERT INTO review_queue (key, asked_week, question, masked, outcome, flagged_by_visitor, '
                          'notice_version) VALUES (?,?,?,?,?,1,NULL)',
                          (secrets.token_hex(12), _week(local), text, ','.join(kinds), str(kind or 'not_found')))])
            return True
        except (OSError, sqlite3.Error, ValueError, TypeError):
            return False

    def _read(self, sql, params=()):
        if not self.enabled or not self.path.is_file():
            return []
        with self._lock, closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(sql, params)]

    def rows(self, limit=1000):
        """Main-table rows, newest first (they hold no question text)."""
        return self._read('SELECT * FROM questions ORDER BY id DESC LIMIT ?', (int(limit),))

    def topic_counts(self):
        return self._read('SELECT week, topic, outcome, n FROM topic_counts ORDER BY week, topic, outcome')

    def opt_out_counts(self):
        return self._read('SELECT day, n FROM opt_out_counts ORDER BY day')

    def review_rows(self):
        """B2 rows — for the local review only; the report tool never prints them. A row past its time is not shown even
        when no question has come since to purge it (12/25 review)."""
        return self._read('SELECT asked_week, question, masked, outcome, flagged_by_visitor FROM review_queue '
                          'WHERE asked_week > ? ORDER BY asked_week',
                          (_week(self._local_now().date() - timedelta(days=self.review_days)),))

    def forget_review(self, questions):
        """Delete these waiting questions (the staff page: answered, or not needed). Returns rows removed."""
        if not self.enabled or not self.path.is_file() or not questions:
            return 0
        return self._write([('DELETE FROM review_queue WHERE question = ?', (str(question),)) for question in questions])

    def forget_all_review(self):
        """Delete every waiting question, also one past its time that ``review_rows`` no longer shows."""
        if not self.enabled or not self.path.is_file():
            return 0
        return self._write([('DELETE FROM review_queue', ())])

    def review_count(self):
        """How many B2 rows wait for review, without reading their text."""
        rows = self._read('SELECT COUNT(*) AS n FROM review_queue')
        return rows[0]['n'] if rows else 0

    def counts(self, column):
        """[(value, n)] over the main table for one text-free column."""
        allowed = {'day': 'substr(asked_hour, 1, 10)', 'hour': 'substr(asked_hour, 12, 2)', 'weekday': 'weekday',
                   'outcome': 'outcome', 'answer_kind': 'answer_kind', 'input': 'input', 'route': 'route',
                   'notice_version': 'notice_version', 'follow_up': 'follow_up'}
        expression = allowed[column]
        return [(row['value'], row['n']) for row in self._read(
            f'SELECT {expression} AS value, COUNT(*) AS n FROM questions GROUP BY value ORDER BY value')]
