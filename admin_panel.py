"""The school staff's page behind a password (2026-12-24, board A1217-7, the structure the user approved on 12/20).

What it holds, all under runtime/admin/ (never in git, never in a build of the public site):
  account.json        one account: a school e-mail and a salted scrypt hash. The person sets the password in the page;
                      no default password exists and none is ever printed or logged.
  versions/<id>.json  one whole version of what staff may edit: the four tables (rooms with their offices, staff,
                      classes, timetable), the school hours and the lunch break, and staff-written answers.
  active.json         which version answers visitors; every earlier version stays and can be put back.
  history.jsonl       who published or put back which version, and when.

The imported tables stay as they are. A version remembers which import it was made from: when the school's newer import
arrives, the newer import answers again and the page says so, instead of an old copy hiding it.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from privacy_filter import MOBILE
from reception_tables import (OPTIONAL_SCHEMA, SCHEMA, ReceptionAnswerPath, ReceptionDataError, _HOURS_RANGE,
                              _range_minutes, normalize_wording, spoken_form, strip_fillers, validate_table_rows)

FOLDER = 'runtime/admin'
SCHOOL_EMAIL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@nmct\.(?:edu\.)?mn', re.I)
MIN_PASSWORD = 10
IDLE_SECONDS, SESSION_SECONDS = 30 * 60, 8 * 3600
MAX_FAILURES, LOCK_SECONDS = 5, 5 * 60
MAX_ANSWER, MAX_QUESTION, MAX_ANSWERS = 2000, 300, 500
TABLES = ('staff', 'offices', 'rooms', 'classes', 'timetable')
TABLE_NAMES = {'staff': 'Ажилтан', 'offices': 'Алба', 'rooms': 'Өрөө', 'classes': 'Анги', 'timetable': 'Хичээлийн хуваарь'}
COLUMNS = {
    'staff': (('name', 'Нэр'), ('role', 'Албан тушаал'), ('department', 'Тэнхим, алба'), ('room', 'Өрөө'),
              ('office_hours', 'Уулзах цаг'), ('email', 'Сургуулийн имэйл')),
    'offices': (('name', 'Алба, үйлчилгээ'), ('room', 'Өрөө'), ('office_hours', 'Ажлын цаг'), ('contact', 'Холбоо барих')),
    'rooms': (('name', 'Өрөө'), ('floor', 'Давхар'), ('purpose', 'Зориулалт'), ('department', 'Тэнхим, алба')),
    'classes': (('group', 'Анги'), ('room', 'Өрөө'), ('course', 'Курс'), ('department', 'Тэнхим'), ('teacher', 'Ангийн багш')),
    'timetable': (('day', 'Гараг'), ('time', 'Цаг'), ('group', 'Анги'), ('subject', 'Хичээл'), ('teacher', 'Багш'), ('room', 'Өрөө')),
}
REQUIRED = {'staff': ('name', 'department'), 'offices': ('name', 'room'), 'rooms': ('name', 'floor'),
            'classes': ('group', 'room'), 'timetable': ('day', 'time', 'group', 'teacher', 'room')}
DAYS = {'mon': 'даваа', 'tue': 'мягмар', 'wed': 'лхагва', 'thu': 'пүрэв', 'fri': 'баасан', 'sat': 'бямба', 'sun': 'ням'}
# The table checks are written for the developer; the page says the same in plain words.
PROBLEMS = (('duplicate', 'Ийм нэртэй мөр аль хэдийн байна.'),
            ('unknown room', 'Ийм өрөө «Өрөө» хүснэгтэд алга. Эхлээд өрөөг нэмнэ үү.'),
            ('class teacher is not in staff', 'Ийм нэртэй ажилтан «Ажилтан» хүснэгтэд алга.'),
            ('teacher/group is not in', 'Багш эсвэл анги хүснэгтэд алга. Хуваарьт байгаа хүн, ангийг устгах бол эхлээд хуваарийг нь засна уу.'),
            ('overlapping', 'Энэ цагт багш, анги эсвэл өрөө өөр хичээлтэй давхцаж байна.'),
            ('floor must', 'Давхрыг тоогоор бичнэ үү (хонгил бол -1).'),
            ('course must', 'Курсийг 1–10 тоогоор бичнэ үү.'),
            ('timetable day', 'Гарагийг «даваа, мягмар, лхагва, пүрэв, баасан» гэж бичнэ үү.'),
            ('email', 'Имэйл зөв бичигдээгүй байна.'),
            ('time', 'Цагийг 08:00-09:30 хэлбэрээр бичнэ үү.'))
QUESTION_WORDS = frozenset('хэд хэдэн хэдээр хаана хаанаас хаашаа хэзээ хэн хэнд хэнээс хэнтэй яаж хэрхэн яагаад ямар юу аль'.split())
FILLERS = frozenset('вэ бэ уу үү юу юм аа ээ нь энэ тэр танай танайд танайх манай энд байдаг байна байгаа бий болох болдог '
                    'хэлж өгөөч өгнө хэлнэ хэлээч мэдмээр сургууль сургуулийн сургуульд коллеж коллежийн шмтк шмтк-ийн'.split())
ENDING = re.compile(r'(?:ийнхээ|ынхаа|ийнх|ынх|ийн|ын|ний|ны|ийг|ыг|аас|ээс|оос|өөс|аар|ээр|оор|өөр|тай|тэй|той|руу|рүү|д|т)$')


# A mobile written any way («9911-2233», «99 11 22 33»): the answer filter hides a split one only after a phone word, so
# that a price range stays; a person typing here can be told instead (code review).
TYPED_MOBILE = re.compile(r'(?<![\d.])[89]\d(?:[\s.-]?\d{2}){3}(?!\d)(?!\s*(?:₮|төг))')


def has_mobile(text):
    return bool(MOBILE.search(text) or TYPED_MOBILE.search(text))


class AdminError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _now():
    return datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)


def _write(path, value):
    """The whole file or nothing: a stop halfway leaves the old one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + '.part')
    part.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(part, path)


def rows_of(tables):
    """The four tables as the validator reads them (what validate_table_rows takes back)."""
    rows = {'rooms': [], 'staff': [], 'classes': [], 'timetable': []}
    for room in tables.rooms:
        services = [dict(name=one.name, office_hours=one.office_hours, contact=one.contact) for one in room.services]
        rows['rooms'].append(dict(floor=str(room.floor), name=room.name, purpose=room.purpose, department=room.department,
                                  services=json.dumps(services, ensure_ascii=False)))
    for table, items in (('staff', tables.staff), ('classes', tables.classes), ('timetable', tables.timetable)):
        for item in items:
            rows[table].append({name: str(getattr(item, name)) for name in SCHEMA[table] + OPTIONAL_SCHEMA[table]})
    return rows


def question_key(text):
    """The words that make a question what it is: «Дотуур байрны төлбөр хэд вэ?» and «дотуур байр төлбөр нь хэд» are one.
    None when nothing but a question word is left (such a key would answer everything)."""
    plain = spoken_form(strip_fillers(normalize_wording(str(text or '')))).casefold()
    words = [word for word in re.findall(r'[0-9a-zа-яөүё-]+', plain) if word not in FILLERS]
    stems = {word if word in QUESTION_WORDS or len(word) < 5 else ENDING.sub('', word) for word in words}
    return frozenset(stems) if any(stem not in QUESTION_WORDS for stem in stems) else None


class AdminAccount:
    """One password, kept only as a salted scrypt hash."""

    def __init__(self, folder, clock=time.monotonic):
        self.path, self.clock = Path(folder) / 'account.json', clock
        self.failures, self.locked_until, self.sessions = 0, 0.0, {}
        self.lock = threading.Lock()

    @staticmethod
    def _hash(password, salt):
        return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)

    def exists(self):
        return self.path.is_file()

    def create(self, email, password, again):
        with self.lock:
            if self.exists():
                raise AdminError('Нууц үг аль хэдийн тохируулсан байна. Нэвтэрнэ үү.', 409)
            email = str(email or '').strip()
            if not SCHOOL_EMAIL.fullmatch(email):
                raise AdminError('Сургуулийн имэйлээ бичнэ үү (…@nmct.edu.mn).')
            if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= 200:
                raise AdminError(f'Нууц үг {MIN_PASSWORD}-аас доошгүй тэмдэгттэй байна.')
            if password != again:
                raise AdminError('Хоёр удаа бичсэн нууц үг таарахгүй байна.')
            salt = secrets.token_bytes(16)
            _write(self.path, dict(email=email.lower(), salt=salt.hex(), hash=self._hash(password, salt).hex()))
        return self.sign_in(email, password)

    def sign_in(self, email, password):
        with self.lock:
            if self.clock() < self.locked_until:
                raise AdminError('Олон удаа буруу оруулсан тул 5 минут хүлээнэ үү.', 429)
            if not self.exists():
                raise AdminError('Эхлээд нууц үгээ тохируулна уу.', 409)
            saved = json.loads(self.path.read_text(encoding='utf-8'))
            given = self._hash(password if isinstance(password, str) else '', bytes.fromhex(saved['salt']))
            # Both are always compared, so the time tells nothing about which one was wrong.
            right = hmac.compare_digest(given, bytes.fromhex(saved['hash']))
            known = hmac.compare_digest(str(email or '').strip().lower().encode(), saved['email'].encode())
            if not (right and known):
                self.failures += 1
                if self.failures >= MAX_FAILURES:
                    self.failures, self.locked_until = 0, self.clock() + LOCK_SECONDS
                raise AdminError('Имэйл эсвэл нууц үг буруу байна.', 401)
            self.failures = 0
            token = secrets.token_urlsafe(32)
            self.sessions = {key: one for key, one in self.sessions.items() if self._alive(one)}
            self.sessions[token] = dict(email=saved['email'], started=self.clock(), seen=self.clock(),
                                        csrf=secrets.token_urlsafe(24))
            return token

    def _alive(self, session):
        now = self.clock()
        return now - session['seen'] < IDLE_SECONDS and now - session['started'] < SESSION_SECONDS

    def session(self, token):
        with self.lock:
            one = self.sessions.get(token or '')
            if one is None or not self._alive(one):
                self.sessions.pop(token or '', None)
                return None
            one['seen'] = self.clock()
            return dict(one)

    def sign_out(self, token):
        with self.lock:
            self.sessions.pop(token or '', None)


class AdminStore:
    """The versions staff publish, over the imported tables."""

    def __init__(self, root):
        self.folder = Path(root) / FOLDER
        self.lock = threading.RLock()
        self.base = None               # the answer path built from the school's import, before any staff edit
        self.damaged = False           # the active version cannot be read: the import answers until one is restored
        self.newer_import = False      # edits made on an older import are waiting to be checked (``old_edits``)
        self.old_edits = []

    # ---- versions ------------------------------------------------------------------------------------------------
    @staticmethod
    def import_id(tables):
        """Which import a version was made from: any changed cell, hour or holiday gives another one."""
        calendar = [str(tables.term_start), str(tables.term_end), [str(day) for day in tables.holidays],
                    tables.school_hours, tables.lunch_break]
        return hashlib.sha256(json.dumps([rows_of(tables), calendar], ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()

    def _version(self, name):
        if not isinstance(name, str) or not re.fullmatch(r'\d{8}-\d{6}-[0-9a-f]{6}', name):
            raise AdminError('Ийм хувилбар алга.', 404)
        path = self.folder / 'versions' / (name + '.json')
        if not path.is_file():
            raise AdminError('Ийм хувилбар алга.', 404)
        return json.loads(path.read_text(encoding='utf-8'))

    def active_name(self):
        """The version in use, or None for the school's own file. A damaged record is said, never taken for «none»: the
        next save would then have started from the import and dropped every earlier edit and answer (12/25 review)."""
        try:
            return json.loads((self.folder / 'active.json').read_text(encoding='utf-8'))['version']
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise AdminError('Аль хувилбарыг хэрэглэж байгаа бүртгэл гэмтсэн байна. «Өмнөх хувилбар» хэсгээс сүүлийн хувилбараа '
                             '«Буцаах» товчоор сонгоно уу.', 409) from error

    def current(self):
        """What is edited next: the active version, or the import itself when there is none (or a newer import came)."""
        name = self.active_name()
        saved = self._version(name) if name else None
        base = self.base.tables if self.base is not None else None
        tables, general = (rows_of(base), dict(school_hours=base.school_hours, lunch_break=base.lunch_break)) if base else (None, {})
        if saved and base and saved.get('import') == self.import_id(base):
            tables, general = saved['tables'], saved['general']
        edits, old_edits = self._edits(saved)
        return dict(name=name, tables=tables, general=general, answers=list((saved or {}).get('answers') or []),
                    edits=edits, old_edits=old_edits)

    def _edits(self, saved):
        """(table edits made on today's import, those made on an older one): the second are not in any answer, and stay
        listed until the staff say they checked them, whatever else is saved meanwhile."""
        if not saved:
            return [], []
        edits, old_edits = list(saved.get('edits') or []), list(saved.get('old_edits') or [])
        if self.base is None or self.base.tables is None or saved.get('import') == self.import_id(self.base.tables):
            return edits, old_edits
        return [], old_edits + (edits or ([saved['note']] if saved.get('tables_changed') else []))

    def _tables(self, rows, general):
        """Checked tables from edited rows, with the import's own calendar."""
        base = self.base.tables
        metadata = dict(schema_version=1, timetable_complete=base.timetable_complete, is_fake=base.is_fake,
                        holidays_reviewed=base.holidays_reviewed, dataset_label=base.dataset_label,
                        term_start=base.term_start.isoformat() if base.term_start else None,
                        term_end=base.term_end.isoformat() if base.term_end else None,
                        holidays=[day.isoformat() for day in base.holidays]) if base.calendar_bound else None
        made = validate_table_rows(rows, timetable_complete=base.timetable_complete, dataset_label=base.dataset_label,
                                   is_fake=base.is_fake, metadata=metadata)
        return replace(made, school_hours=general.get('school_hours') or '', lunch_break=general.get('lunch_break') or '')

    def over(self, base):
        """The answer path visitors get: the import, or the active version made from it. A damaged version never
        silently answers with half its rows: the import answers and the page shows the notice."""
        with self.lock:
            self.base, self.newer_import, self.old_edits, self.damaged = base, False, [], False
            if base is None or base.tables is None:
                return base
            try:
                name = self.active_name()
                saved = self._version(name) if name else None
                if not saved:
                    return base
                self.old_edits = self._edits(saved)[1]
                self.newer_import = bool(self.old_edits)
                if saved.get('import') != self.import_id(base.tables):
                    return base
                return ReceptionAnswerPath(self._tables(saved['tables'], saved['general']), enabled=base.enabled,
                                           complete=base.complete, caveats=base.caveats)
            except (AdminError, ReceptionDataError, OSError, ValueError, KeyError, TypeError):
                self.newer_import = self.damaged = True     # the page tells the two apart
                return base

    def _history(self, email, action, name, note):
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.folder / 'history.jsonl', 'a', encoding='utf-8') as file:
            file.write(json.dumps(dict(at=_now().isoformat(timespec='seconds'), by=email, action=action, version=name,
                                       note=note), ensure_ascii=False) + '\n')

    def _publish(self, state, email, note, *, edit=False):
        base = self.base.tables
        now = _now()            # the part of the second first, so two saves in one second stay in order
        name = now.strftime('%Y%m%d-%H%M%S-') + '%05x' % now.microsecond + secrets.token_hex(1)[0]
        changed = base is not None and (state['tables'] != rows_of(base) or state['general'] != dict(
            school_hours=base.school_hours, lunch_break=base.lunch_break))
        try:
            parent = self.active_name() or ''
        except AdminError:
            parent = None           # what answered before could not be read
        _write(self.folder / 'versions' / (name + '.json'),
               dict(version=name, parent=parent, at=_now().isoformat(timespec='seconds'), by=email, note=note, tables_changed=changed,
                    **{'import': self.import_id(base) if base else None}, tables=state['tables'], general=state['general'],
                    answers=state['answers'], edits=state['edits'] + ([note] if edit else []), old_edits=state['old_edits']))
        _write(self.folder / 'active.json', dict(version=name))
        self._history(email, 'publish', name, note)
        return name

    def versions(self):
        try:
            active, rows = self.active_name(), []
        except AdminError:
            active, rows = False, []        # none is marked as in use; any of them can be put back
        for path in sorted((self.folder / 'versions').glob('*.json'), reverse=True):
            try:
                one = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            rows.append(dict(version=one['version'], at=one['at'], by=one['by'], note=one['note'], active=one['version'] == active,
                             usable=self._fits(one), parent=one.get('parent')))
        # The changes that answer now are the active one and those it was built on; the others were taken back. A change
        # saved before 12/26 does not say what it was built on: nothing is said about those older than it.
        by_name, name, in_use = {row['version']: row for row in rows}, active, set()
        while name in by_name and name not in in_use:
            in_use.add(name)
            name = by_name[name]['parent']
        known = active is not False and (name in (None, '') if not in_use else name == '')
        oldest = min(in_use) if in_use else ''
        for row in rows:
            row['undone'] = active is not False and row['version'] not in in_use and (known or row['version'] > oldest)
            if row['parent'] and not (row['parent'] in by_name and by_name[row['parent']]['usable']):
                row['parent'] = None        # nothing to go back to
        rows.append(dict(version='', at='', by='', note='Сургуулийн анхны файл (засваргүй)', active=active in (None, ''), usable=True))
        return rows

    def _fits(self, saved):
        """Whether a version's tables can answer today: made from this import, or it changed no table."""
        return (self.base is None or self.base.tables is None or not saved.get('tables_changed')
                or saved.get('import') == self.import_id(self.base.tables))

    def old_edits_checked(self, email):
        """The staff compared the edits made on the older school file with the new one: stop reminding."""
        with self.lock:
            state = self.current()
            if state['old_edits']:
                self._publish(dict(state, old_edits=[]), email, 'Өмнөх файлын засварыг шалгасан')

    def put_back(self, name, email, *, instead_of=None):
        """An earlier version, or '' for the school's own import, answers visitors again. «Буцаах» right after a save names
        the version it undoes (``instead_of``): what someone else saved meanwhile is never taken back with it."""
        with self.lock:
            if instead_of is not None and (self.active_name() or '') != instead_of:
                raise AdminError('Үүний дараа өөр засвар орсон тул шууд буцаахгүй. «Өмнөх засвар» хэсгээс сонгоно уу.', 409)
            if name:
                saved = self._version(name)
                if not self._fits(saved):
                    raise AdminError('Энэ хувилбарыг сургуулийн өмнөх файл дээр зассан тул буцаах боломжгүй. Засвараа одоогийн '
                                     'хүснэгтэд дахин оруулна уу.', 409)
                note = saved['note']
                _write(self.folder / 'active.json', dict(version=name))
            else:
                note = 'Сургуулийн анхны файл'
                _write(self.folder / 'active.json', dict(version=None))
            self._history(email, 'put_back', name or None, note)

    # ---- tables --------------------------------------------------------------------------------------------------
    def everything(self):
        """All a person may look up and change, read once: the search on the page goes over every table together."""
        with self.lock:
            state = self.current()
            base = self.base.tables if self.base is not None else None
            term = [str(base.term_start), str(base.term_end)] if base is not None and base.term_start and base.term_end else None
            return dict(version=state['name'] or '', tables={table: self.view(table, state) for table in TABLES},
                        general=state['general'], answers=state['answers'], term=term, today=_now().date().isoformat(),
                        newer_import=self.newer_import, damaged=self.damaged,
                        usable=not state['name'] or self._fits(self._version(state['name'])))

    def view(self, table, state=None):
        if table not in TABLES:
            raise AdminError('Ийм хүснэгт алга.', 404)
        state = state or self.current()
        if state['tables'] is None:
            raise AdminError('Сургуулийн хүснэгт бэлэн биш байна.', 503)
        if table == 'offices':
            rows = [dict(name=one['name'], room=room['name'], office_hours=one['office_hours'], contact=one['contact'])
                    for room in state['tables']['rooms'] for one in json.loads(room.get('services') or '[]')]
        else:
            rows = [{name: row.get(name, '') for name, _ in COLUMNS[table]} for row in state['tables'][table]]
        if table == 'timetable':
            rows = [dict(row, day=DAYS.get(row['day'], row['day'])) for row in rows]
        return dict(table=table, title=TABLE_NAMES[table], columns=[list(one) for one in COLUMNS[table]],
                    required=list(REQUIRED[table]), rows=rows, version=state['name'] or '')

    def _clean(self, table, row):
        if not isinstance(row, dict) or set(row) - {name for name, _ in COLUMNS[table]}:
            raise AdminError('Танихгүй багана байна.')
        titles = dict(COLUMNS[table])
        clean = {name: ' '.join(str(row.get(name) or '').split()) for name in titles}
        for name in REQUIRED[table]:
            if not clean[name]:
                raise AdminError('«' + titles[name] + '» хоосон байна.')
        if any(has_mobile(value) for value in clean.values()):
            raise AdminError('Гар утасны дугаар оруулахгүй. Сургуулийн имэйл эсвэл сургуулийн утсыг бичнэ үү.')
        if clean.get('email') and not SCHOOL_EMAIL.fullmatch(clean['email']):
            raise AdminError('Зөвхөн сургуулийн имэйл (…@nmct.edu.mn) оруулна.')
        if '@' in ' '.join(value for name, value in clean.items() if name != 'email') and not all(
                SCHOOL_EMAIL.fullmatch(one.strip('.,;()')) for value in clean.values() for one in value.split() if '@' in one):
            raise AdminError('Зөвхөн сургуулийн имэйл (…@nmct.edu.mn) оруулна.')
        hours = clean.get('office_hours')
        if table == 'offices' and hours and _range_minutes(hours) is None:
            raise AdminError('Ажлын цагийг 08:00–17:00 хэлбэрээр бичнэ үү.')
        return clean

    @staticmethod
    def _renamed(tables, table, old, new):
        """A corrected name follows into the other tables («А.Сарнай» in the timetable, a room in every row)."""
        for other, field in {'staff': (('classes', 'teacher'), ('timetable', 'teacher')),
                             'rooms': (('staff', 'room'), ('classes', 'room'), ('timetable', 'room')),
                             'classes': (('timetable', 'group'),)}.get(table, ()):
            for row in tables[other]:
                if row.get(field) == old:
                    row[field] = new

    @staticmethod
    def _needed(tables, table, name):
        """What still names the row about to go, and where to change it; '' when nothing does."""
        some = lambda found: ', '.join(found[:3]) + (' г.м. ' + str(len(found)) if len(found) > 3 else '')
        lessons = sorted({one['subject'] or 'нэргүй хичээл' for one in tables['timetable']
                          if one[{'staff': 'teacher', 'rooms': 'room', 'classes': 'group'}[table]] == name})
        classes = [one['group'] for one in tables['classes'] if table != 'classes' and one['teacher' if table == 'staff' else 'room'] == name]
        people = [one['name'] for one in tables['staff'] if table == 'rooms' and one['room'] == name]
        steps = []
        if people:
            steps.append('энд ' + some(people) + ' суудаг тул эхлээд тэдний өрөөг солино уу')
        if classes:
            steps.append((some(classes) + ' ангийн багш тул эхлээд ангийн багшийг нь солино уу') if table == 'staff'
                         else ('энд ' + some(classes) + ' анги байрладаг тул эхлээд ангийн өрөөг солино уу'))
        if lessons:
            steps.append('хуваарьт хичээлтэй (' + some(lessons) + ') тул эхлээд «Хичээлийн хуваарь» дээр '
                         + {'staff': 'багшийг нь солино уу', 'rooms': 'өрөөг нь солино уу', 'classes': 'хичээлүүдийг нь хасна уу'}[table])
        return '«' + name + '»-г одоо хасах боломжгүй. ' + ' '.join(one[0].upper() + one[1:] + '.' for one in steps) if steps else ''

    @staticmethod
    def _clash(lessons, row, skip):
        """Which lesson stands in the way, by name: «давхцаж байна» alone does not tell a person what to change."""
        start, end = _range_minutes(row['time']) or (0, 0)
        for at, one in enumerate(lessons):
            other = _range_minutes(one['time'])
            if (at in skip or not other or DAYS.get(one['day'], one['day']) != DAYS.get(row['day'].casefold(), row['day'].casefold())
                    or not (start < other[1] and other[0] < end)
                    or (one['time'], one['subject'].casefold()) == (row['time'], row['subject'].casefold())):
                continue
            who = [name for name in ('teacher', 'group', 'room') if one[name].casefold() == row[name].casefold()]
            if who:
                what = {'teacher': row['teacher'] + ' багш', 'group': row['group'] + ' анги', 'room': row['room'] + ' тоот өрөө'}[who[0]]
                return (f"{what} энэ цагт завгүй байна: {DAYS.get(one['day'], one['day'])} {one['time']}, «{one['subject']}» "
                        f"({one['group']}, {one['teacher']}, {one['room']} тоот). Өөр цаг, багш эсвэл өрөө сонгоно уу.")
        return None

    @staticmethod
    def _said(table, action, before, clean):
        """One line for the history: who or what, and each changed value as «өмнө → одоо»."""
        shown = clean or before
        name = ' '.join(shown[one] for one, _ in COLUMNS[table][:3 if table == 'timetable' else 1])
        if action != 'edit':
            return TABLE_NAMES[table] + ': ' + name + ' — ' + {'add': 'нэмсэн', 'delete': 'хассан'}[action]
        return TABLE_NAMES[table] + ': ' + name + ' — ' + '; '.join(
            f"{title}: {before[one] or 'хоосон'} → {clean[one] or 'хоосон'}" for one, title in COLUMNS[table] if before[one] != clean[one])

    def change(self, table, action, email, *, index=None, row=None, version='', together=False):
        """Add, edit or delete one row; the whole set is checked again before anything is saved. ``together``: a lesson
        several classes attend at once changes for all of them (moving one class alone would leave its teacher in two
        rooms, and the save would be refused)."""
        with self.lock:
            if table not in TABLES or action not in ('add', 'edit', 'delete'):
                raise AdminError('Ийм үйлдэл алга.', 404)
            state = self.current()
            if state['tables'] is None:
                raise AdminError('Сургуулийн хүснэгт бэлэн биш байна.', 503)
            if (state['name'] or '') != (version or ''):
                raise AdminError('Хүснэгтийг өөр цонхонд өөрчилсөн байна. Хуудсаа дахин ачаална уу.', 409)
            before = self.view(table)['rows']
            if action != 'add' and (not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(before)):
                raise AdminError('Ийм мөр алга.', 404)
            clean = self._clean(table, row) if action != 'delete' else None
            if action == 'edit' and clean == {name: before[index][name] for name in clean}:
                raise AdminError('Өөрчлөгдсөн зүйл алга.')
            shared = [index]
            if together and table == 'timetable' and action != 'add':
                same = lambda one: [one[name] for name in ('day', 'time', 'subject', 'teacher', 'room')]
                shared = [at for at, one in enumerate(before) if same(one) == same(before[index])]
            tables = json.loads(json.dumps(state['tables'], ensure_ascii=False))
            if table == 'offices':
                rows = [dict(one) for one in before]
                rows = (rows + [clean] if action == 'add' else rows[:index] + ([clean] if action == 'edit' else []) + rows[index + 1:])
                known = {room['name'] for room in tables['rooms']}
                if any(one['room'] not in known for one in rows):
                    raise AdminError('Ийм өрөө «Өрөө» хүснэгтэд алга. Эхлээд өрөөг нэмнэ үү.')
                for room in tables['rooms']:
                    room['services'] = json.dumps([dict(name=one['name'], office_hours=one['office_hours'], contact=one['contact'])
                                                   for one in rows if one['room'] == room['name']], ensure_ascii=False)
            elif action == 'delete':
                gone = tables[table][index]
                if table == 'rooms' and json.loads(gone.get('services') or '[]'):
                    raise AdminError('Энэ өрөөнд алба бүртгэлтэй байна. Эхлээд албаны өрөөг солино уу.')
                needed = self._needed(tables, table, gone[COLUMNS[table][0][0]]) if table != 'timetable' else ''
                if needed:
                    raise AdminError(needed)
                for at in reversed(shared):
                    tables[table].pop(at)
            elif action == 'add':
                tables[table].append(dict(clean, **({'services': '[]'} if table == 'rooms' else {})))
            else:
                key = COLUMNS[table][0][0]
                old = tables[table][index]
                if table != 'timetable' and old[key] != clean[key]:
                    self._renamed(tables, table, old[key], clean[key])
                old.update(clean)
                for at in shared:
                    if at != index:         # the other classes of the same lesson keep their own name
                        tables[table][at].update({name: value for name, value in clean.items() if name != 'group'})
            try:
                self._tables(tables, state['general'])
            except ReceptionDataError as error:
                said = str(error).casefold()
                clash = 'overlapping' in said and clean and self._clash(tables['timetable'], clean, shared if action == 'edit' else [len(tables['timetable']) - 1])
                raise AdminError(clash or next((text for part, text in PROBLEMS if part in said),
                                      'Мөрийг шалгаад дахин оруулна уу.')) from error
            note = self._said(table, action, before[index] if index is not None and action != 'add' else None, clean)
            if len(shared) > 1:
                note += ' (хамт ордог ' + str(len(shared)) + ' анги)'
            return self._publish(dict(state, tables=tables), email, note, edit=True)

    def set_hours(self, email, school_hours, lunch_break, version=''):
        with self.lock:
            state = self.current()
            if (state['name'] or '') != (version or ''):
                raise AdminError('Мэдээллийг өөр цонхонд өөрчилсөн байна. Хуудсаа дахин ачаална уу.', 409)
            general = dict(school_hours=str(school_hours or '').strip().replace('-', '–'),
                           lunch_break=str(lunch_break or '').strip().replace('-', '–'))
            if any(value and (not _HOURS_RANGE.fullmatch(value) or _range_minutes(value) is None) for value in general.values()):
                raise AdminError('Цагийг 08:00–17:00 хэлбэрээр бичнэ үү.')
            if general == {name: state['general'].get(name) or '' for name in general}:
                raise AdminError('Өөрчлөгдсөн зүйл алга.')
            note = 'Сургуулийн цаг — ' + '; '.join(
                f"{title}: {state['general'].get(name) or 'хоосон'} → {general[name] or 'хоосон'}"
                for name, title in (('school_hours', 'Ажлын цаг'), ('lunch_break', 'Цайны цаг')) if general[name] != (state['general'].get(name) or ''))
            return self._publish(dict(state, general=general), email, note, edit=True)

    # ---- answers staff write themselves ---------------------------------------------------------------------------
    def save_answer(self, email, question, answer, source, *, until='', number=None, version=''):
        with self.lock:
            state = self.current()
            if (state['name'] or '') != (version or ''):
                raise AdminError('Мэдээллийг өөр цонхонд өөрчилсөн байна. Хуудсаа дахин ачаална уу.', 409)
            wordings = [' '.join(line.split()) for line in str(question or '').splitlines() if line.strip()]
            answer, source, until = str(answer or '').strip(), ' '.join(str(source or '').split()), str(until or '').strip()
            if not wordings or len(wordings) > 12 or any(len(one) > MAX_QUESTION for one in wordings):
                raise AdminError('Асуултаа бичнэ үү (мөр бүрд нэг хувилбар, 12 хүртэл мөр).')
            if not answer or len(answer) > MAX_ANSWER:
                raise AdminError(f'Хариултаа бичнэ үү ({MAX_ANSWER} тэмдэгт хүртэл).')
            if not source or len(source) > 200:
                raise AdminError('Мэдээллийг хаанаас, хэнээс авснаа бичнэ үү (жишээ: Сургалтын алба, 2026-12-24).')
            if any(has_mobile(text) for text in [answer, source, *wordings]):
                raise AdminError('Гар утасны дугаар оруулахгүй. Сургуулийн имэйл эсвэл сургуулийн утсыг бичнэ үү.')
            if any(not SCHOOL_EMAIL.fullmatch(one) for one in re.findall(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+', answer + ' ' + source)):
                raise AdminError('Зөвхөн сургуулийн имэйл (…@nmct.edu.mn) оруулна.')
            if until:
                try:
                    date.fromisoformat(until)
                except ValueError as error:
                    raise AdminError('Хүчинтэй хугацааг 2027-06-30 хэлбэрээр бичнэ үү.') from error
            keys = [question_key(one) for one in wordings]
            if None in keys:
                raise AdminError('Асуулт хэт ерөнхий байна: «' + wordings[keys.index(None)] + '». Юуны тухай асууж байгааг нэмнэ үү.')
            for position, other in enumerate(state['answers']):
                if position != number and any(question_key(one) in keys for one in other['questions']):
                    raise AdminError('Ийм асуултад хариулт байна: «' + other['questions'][0] + '». Түүнийг засна уу.')
            entry = dict(questions=wordings, answer=answer, source=source, until=until, at=_now().date().isoformat())
            answers = list(state['answers'])
            if number is None:
                if len(answers) >= MAX_ANSWERS:
                    raise AdminError('Хариултын тоо хэтэрсэн байна.')
                answers.append(entry)
            elif isinstance(number, int) and not isinstance(number, bool) and 0 <= number < len(answers):
                answers[number] = entry
            else:
                raise AdminError('Ийм хариулт алга.', 404)
            return self._publish(dict(state, answers=answers), email, 'Хариулт: ' + wordings[0][:80] + ' — '
                                 + ('нэмсэн' if number is None else 'зассан'))

    def delete_answer(self, email, number, version=''):
        with self.lock:
            state = self.current()
            if (state['name'] or '') != (version or ''):
                raise AdminError('Мэдээллийг өөр цонхонд өөрчилсөн байна. Хуудсаа дахин ачаална уу.', 409)
            if not isinstance(number, int) or isinstance(number, bool) or not 0 <= number < len(state['answers']):
                raise AdminError('Ийм хариулт алга.', 404)
            gone = state['answers'][number]
            return self._publish(dict(state, answers=state['answers'][:number] + state['answers'][number + 1:]), email,
                                 'Хариулт: ' + gone['questions'][0][:80] + ' — устгасан')

    def answers(self):
        return self.current()['answers']


class StaffAnswers:
    """The staff-written answers visitors are given, read once per publish."""

    def __init__(self, entries, clock=_now):
        self.clock, self.by_key = clock, {}
        for entry in entries:
            for wording in entry['questions']:
                key = question_key(wording)
                if key:
                    self.by_key[key] = entry

    def find(self, question):
        """The entry whose question holds exactly the same words; never a near one."""
        if not self.by_key or not isinstance(question, str):
            return None
        entry = self.by_key.get(question_key(question))
        if entry and entry.get('until') and self.clock().date() > date.fromisoformat(entry['until']):
            return None
        return entry


def grouped(rows):
    """Not-found questions, the most asked first: [{question, wordings, n, flagged, week}] from question_log.review_rows()."""
    groups = {}
    for row in rows:
        key = question_key(row['question']) or frozenset({row['question'].casefold()})
        one = groups.setdefault(key, dict(question=row['question'], wordings=[], n=0, flagged=0, week=row['asked_week']))
        one['n'] += 1
        one['flagged'] += int(bool(row['flagged_by_visitor']))
        one['week'] = max(one['week'], row['asked_week'])
        if row['question'] not in one['wordings']:
            one['wordings'].append(row['question'])
    return sorted(groups.values(), key=lambda one: (-one['n'], -one['flagged'], one['question']))
