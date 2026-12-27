"""Whole questions the school's tables can answer but no wording rule read (2026-12-25 review).

Found by asking the chat what had gone wrong in similar assistants (papers/88-…): a date or a clock question answered with
a vacancy notice, «ирэх долоо хоногт …» answered with today's lessons, «физикийн хичээл хэзээ ордог вэ» with an exam's
news item, «Т.Оюунжаргал захирал мөн үү» with «олдсонгүй». Every rule here is a full match on a closed wording and says
only what the staff table, the timetable and the term calendar hold; anything else is left to the other rules.

``claim(desk, query)`` gives (kind, value) or None, ``reply(desk, query, claimed, now)`` the answer; ``desk`` is the
ReceptionAnswerPath.
"""
import calendar
import re
from datetime import date, datetime, timedelta

_DAY_NAMES = ('даваа', 'мягмар', 'лхагва', 'пүрэв', 'баасан', 'бямба', 'ням')
_END = r'(?:\s+(?:вэ|бэ))?'
_ORDINAL_MONTHS = ('нэгдүгээр', 'хоёрдугаар', 'гуравдугаар', 'дөрөвдүгээр', 'тавдугаар', 'зургадугаар', 'долдугаар',
                   'наймдугаар', 'есдүгээр', 'аравдугаар', 'арван нэгдүгээр', 'арван хоёрдугаар')

_DATE = re.compile(
    r'(?:(?P<day>өнөөдөр|маргааш|нөгөөдөр|өчигдөр)\s+(?:бол\s+)?'
    r'(?:хэд(?:эн)?(?:\s+өдөр)?|хэдний(?:\s+өдөр)?|хэдэн\s+сарын\s+хэдэн|ямар\s+(?:гараг|өдөр)|хэддүгээр\s+(?:гараг|өдөр))'
    r'(?:\s+(?:билээ|байна|болж\s+байна))?' + _END
    + r'|(?:өнөөдрийн\s+)?(?:огноо|он\s+сар\s+өдөр)(?:\s+(?:хэд|юу|ямар))?' + _END + r')')
_MONTH = re.compile(r'(?:(?:одоо|өнөөдөр)\s+)?(?:хэдэн|ямар|хэддүгээр)\s+сар(?:\s+(?:болж\s+байна|билээ))?' + _END)
_CLOCK = re.compile(r'(?:яг\s+)?(?:одоо\s+)?(?:цаг\s+хэд(?:эн)?|хэд(?:эн)?\s+цаг)\s+болж\s+(?:байна|байгаа)' + _END
                    + r'|(?:яг\s+)?одоо\s+(?:цаг\s+хэд|хэд(?:эн)?\s+цаг)' + _END)
_WEEK = re.compile(r'(?:(?:одоо|энэ|өнөөдөр)\s+)?(?:хичээлийн\s+)?(?:хэддүгээр|хэд\s+дэх|хэд\s+дахь)\s+(?:долоо|7)\s+хоног(?:т)?'
                   r'(?:\s+(?:болж\s+байна|явж\s+байна|билээ))?' + _END)

# A stretch of time that is no single day. A weekday or a date said with it is read by the date rules before this one.
_PERIOD = re.compile(
    r'(?<!\w)(?:(?P<week>(?P<which>ирэх|дараа(?:гийн)?|дараачийн|энэ)\s+(?:долоо|7)\s+хоног(?:т|ийн|ийнх)?)'
    r'|(?P<month>(?P<that>ирэх|дараа(?:гийн)?|энэ)\s+сар(?:д|ын)?|(?P<number>\d{1,2})\s*-?\s*р\s+сар(?:д|ын)'
    r'|(?P<named>' + '|'.join(sorted(_ORDINAL_MONTHS, key=len, reverse=True)) + r')\s+сар(?:д|ын))'
    r'|(?P<term>(?:хаврын|дараагийн|ирэх|2-р|хоёрдугаар)\s+улир(?:ал|алд|лын)|(?:(?:өвлийн|улирлын)\s+)?амралтын\s+дараа)'
    r'|(?P<weekly>долоо\s+хоногт))(?!\w)', re.I)
_LESSONS = re.compile(r'хичээлтэй|хичээл\s+(?:ор|бай|заа)|ямар\s+хичээл|хуваар|хичээллэ|хэдэн\s+цагт\s+(?:хичээл|эхл|эхэл|тар|дуус)', re.I)
_OTHER = re.compile(r'элсэ|бүртг|шалгалт|олимпиад|хурал|төлбөр|тэмцээн|тэтгэлэг|дадлаг|чөлөө|тасал|хоцор|өөрчл|багш\s+хэн|хэн\s+заа', re.I)
_GROUP = re.compile(r'(?<![\w-])([А-ЯӨҮЁа-яөүё]{2,3}-\d)(?!\w)')
_NAMES_A_DAY = re.compile(r'(?<!\w)(?:өнөөдөр|маргааш|нөгөөдөр|өчигдөр|одоо|(?:даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)(?:\s+гар[аи]г\w*|д|т)?)(?!\w)', re.I)

_SUBJECT_TIME = re.compile(
    r'(?:(?P<subject>[^\W\d_][\w -]{2,45}?)(?:\s+хичээл(?:ийг|үүд)?|(?<=\w)(?:ийн|ын|ний)\s+багш)|(?P<of>[^\W\d_][\w -]{2,45}?)\s+хичээл(?:ийг)?\s+нь)\s+'
    r'(?P<ask>хэзээ|хаана|хэдэн\s+(?:цагт|тоотод)|(?:аль|ямар)\s+(?:өдөр|өдрүүдэд|гарагт|өрөөнд|ангид))\s+'
    r'(?:ордог|орох|орно|болдог|байдаг|заадаг|үздэг)' + _END, re.I)
MAX_SUBJECT_CLASSES = 10

_CONFIRM = re.compile(r'(?P<said>[^?!;]{4,160}?)\s+(?:мөн\s+)?(?:үү|уу|юу|юү)', re.I)
_UNIT_OF = re.compile(r'(?P<name>[А-ЯӨҮЁ]\.\s?[А-ЯӨҮЁа-яөүё-]{3,})(?:\s+багш)?\s+(?:ямар|аль)\s+(?:тэнхим|алб)\w*(?:\s+(?:хүн|ажилладаг|харьяалагддаг|багш))?' + _END, re.I)
_INITIAL_NAME = re.compile(r'(?<!\w)([А-ЯӨҮЁ]\.\s?[А-ЯӨҮЁа-яөүё][а-яөүё-]{2,})', re.I)
_SCHOOL_WORDS = re.compile(r'(?<!\w)(?:шинэ\s+монгол\s+технологийн\s+коллеж\w*|шмтк\w*|(?:танай\s+|манай\s+)?сургуул\w*|коллеж\w*)\s*', re.I)


# «ХИ анги», «ХИ ангийн багш» with no year: five classes, listed with their teachers and rooms. Capitals only: «би анги …».
_CLASS_LETTERS = re.compile(r'(?:(?:үгүй|биш)[\s,]+)?(?P<code>[А-ЯӨҮЁ]{2})\s+анги(?:уд)?(?:ийн|йн)?(?:\s+(?:багш\w*|хуваарь|өрөө|нар|нь|бүгд)){0,2}'
                            r'(?:\s+(?:хэн(?:\s+хэн)?|хаана|ямар|аль))?(?:\s+(?:байдаг|хичээллэдэг|байна))?(?:\s+(?:вэ|бэ))?')


def _plain(query):
    from reception_tables import normalize_wording
    return ' '.join(re.sub(r'[?？!.]+\s*$', '', normalize_wording(query.strip())).split())


def clock_question(query):
    """(kind, day word) of a question about today's date, the hour or the week's number, or None."""
    if not isinstance(query, str) or not 0 < len(query) <= 80:
        return None
    text = ' '.join(re.sub(r'[?？!.,]+', ' ', query).casefold().split())
    for kind, pattern in (('clock', _CLOCK), ('week', _WEEK), ('month', _MONTH), ('date', _DATE)):
        found = pattern.fullmatch(text)
        if found:
            return kind, (found.groupdict().get('day') or 'өнөөдөр')
    return None


def _person_in(desk, text):
    """The one staff member a wording names with the initial, or by a given name before «багш»."""
    person, _ = desk._dated_person(text)
    return person


def _period(desk, query):
    text = _plain(query)
    said = _PERIOD.search(text)
    if said is None or not _LESSONS.search(text) or _OTHER.search(text) or _NAMES_A_DAY.search(text[:said.start()] + ' ' + text[said.end():]):
        return None
    if re.search(r'\d\s*[-–/]\s*\d|\d\s*(?:-?\s*р\s+)?сарын\s+\d', text.replace(said.group(), ' ')) and not _GROUP.search(text):
        return None
    code = _GROUP.search(text)
    group = desk._group_named(code[1].upper()) if code else None
    if group is not None:
        return ('group', group.group, said)
    person = _person_in(desk, text) if code is None else None
    return ('person', person.name, said) if person is not None else None


def _subject_time(desk, query):
    text = _plain(query)
    found = _SUBJECT_TIME.fullmatch(text)
    if found is None or _GROUP.search(text) or _INITIAL_NAME.search(text) or _OTHER.search(text):
        return None
    if re.search(r'багш|өрөө|давхар', text, re.I):      # «Биеийн тамирын багшийн өрөө аль давхарт вэ?» is about the teacher
        return None
    subject = found['subject'] or found['of']
    if re.search(r'(?<!\w)(?:эхний|сүүлийн|дараагийн|өдрийн|манай|танай|энэ|тэр|зуны|нэмэлт|онлайн|курс\w*|анги\w*)(?!\w)', subject, re.I):
        return None
    subjects = desk._subject_teachers(subject)
    return (subject, found['ask'], tuple(sorted(subjects))) if subjects else None


def _confirm(desk, query):
    """The staff member, or the post, a yes-or-no question about who holds a post names («Т.Оюунжаргал захирал мөн үү?»)."""
    text = _plain(query)
    unit = _UNIT_OF.fullmatch(text)
    if unit:
        person = desk._staff_named(unit['name'].replace(' ', ''))
        return ('person', person.name) if person is not None else None
    asked = _CONFIRM.fullmatch(text)
    if asked is None or re.search(r'завтай|чөлөөтэй|хичээл|байна|байгаа|байх|байдаг|уулз|бий|ирсэн|ирэх|сул(?!\w)|болох|болно|боломж', text, re.I):
        return None
    said = _SCHOOL_WORDS.sub('', asked['said']).strip()
    stranger = _INITIAL_NAME.search(said)
    if stranger is not None and desk._staff_named(stranger[1].replace(' ', '')) is not None:
        stranger = None
    person = _person_in(desk, said) if stranger is None else None
    words = lambda value: [word for word in re.findall(r'[а-яөүё]+', value.casefold()) if len(word) > 2]
    if person is None:
        given = [one for one in desk.tables.staff if re.search(
            r'(?<![\w.])' + re.escape(one.name.split('.')[-1].strip()) + r'(?!\w)', said, re.I)]
        person = given[0] if len(given) == 1 and stranger is None else None
    posts = {word[:4] for one in desk.tables.staff for word in words((one.role or '') + ' ' + (one.department or ''))}
    if person is not None:
        rest = [word for word in words(said) if word not in words(person.name)]
        return ('person', person.name) if rest and all(word[:4] in posts for word in rest) else None
    if stranger is None:
        return None
    post = ' '.join((said[:stranger.start()] + ' ' + said[stranger.end():]).split())
    post = re.sub(r'\s*(?<!\w)багш$', '', post, flags=re.I).strip()
    if not post or not all(word[:4] in posts for word in words(post)):
        return None
    holders = desk._role_holders(post)
    return ('post', post) if len(holders) == 1 else None


def claim(desk, query):
    """(kind, value) of a question this module answers, or None."""
    if not isinstance(query, str) or not 0 < len(query) <= 300 or desk.tables is None:
        return None
    clock = clock_question(query)
    if clock:
        return clock
    if desk._calendar_known() and desk.tables.timetable:
        period = _period(desk, query)
        if period:
            return 'period', period
    if desk.tables.timetable and desk.tables.timetable_complete:
        subject = _subject_time(desk, query)
        if subject:
            return 'subject', subject
    if _ALL_CLASSES.fullmatch(' '.join(re.sub(r'[?？!.]+\s*$', '', query.strip()).casefold().split())) and desk.tables.classes:
        return 'all_classes', None
    letters = _CLASS_LETTERS.fullmatch(' '.join(re.sub(r'[?？!.]+\s*$', '', query.strip()).split()))
    if letters:
        classes = [one for one in desk.tables.classes if one.group.split('-')[0] == letters['code']]
        if len(classes) > 1:
            return 'classes', classes
    confirm = _confirm(desk, query)
    return ('confirm', confirm) if confirm else None


# 12/25: «Сургуульд ямар ангиуд байдаг вэ?» got a news line about free places in two classes.
_ALL_CLASSES = re.compile(r'(?:(?:сургуульд|сургууль|сургуулийн|танайд|танай|танайх|танай\s+сургууль|танай\s+сургуульд|манайд|энд)\s+)?(?:нийт\s+)?'
                          r'(?:ямар(?:\s+ямар)?|хэдэн)\s+анги(?:уд|ууд|тай)?'
                          r'(?:\s+(?:байдаг|байна|бий|байгаа))?(?:\s+(?:вэ|бэ|юм\s+бэ))?')


def _all_classes_reply(desk, query):
    held = {}
    for one in desk.tables.classes:
        held.setdefault(one.group.split('-')[0], []).append(one.group)
    lines = ['• ' + ', '.join(sorted(codes)) for _, codes in sorted(held.items())]
    return desk._result(query, 'Хуваарьт бүртгэлтэй ' + str(sum(map(len, held.values()))) + ' анги:\n' + '\n'.join(lines)
                        + '\nАнгийн багш, хуваарийг нь кодоор асууна уу, жишээ нь «' + sorted(desk.tables.classes, key=lambda one: one.group)[0].group
                        + ' ангийн багш хэн бэ?».', 'reception_class_list', source_table='classes', completed=True)


def _classes_reply(desk, query, classes):
    classes = sorted(classes, key=lambda one: one.group)
    lines = ['• ' + one.group + (' — багш ' + one.teacher if one.teacher else '') + (', ' + one.room + ' тоот' if one.room else '')
             for one in classes]
    return desk._result(query, classes[0].group.split('-')[0] + ' ' + str(len(classes)) + ' ангитай:\n' + '\n'.join(lines)
                        + '\nХуваарийг нь ангийн кодоор асууна уу, жишээ нь «' + classes[0].group + ' ангийн хуваарь».',
                        'reception_class_list', source_table='classes', completed=True)


def _date_reply(desk, query, kind, word, now):
    if not isinstance(now, datetime):
        return desk._result(query, None, 'reception_date_required')
    day = now.date() + timedelta(days={'маргааш': 1, 'нөгөөдөр': 2, 'өчигдөр': -1}.get(word, 0))
    told = str(day.year) + ' оны ' + str(day.month) + ' сарын ' + str(day.day) + ', ' + _DAY_NAMES[day.weekday()] + ' гараг'
    if kind == 'clock':
        text = 'Одоо ' + now.strftime('%H:%M') + ' (' + told + ').'
    elif kind == 'week':
        text = 'Өнөөдөр ' + told + '. Хичээлийн хэддүгээр долоо хоног болох нь бүртгэлд алга.'
    else:
        text = word.capitalize() + ' ' + told + '.'
    return desk._result(query, text, 'reception_clock', source_table='clock', completed=True)


def _span(said, today):
    """(first day, last day, the words for the reply) of the period; days are None for the next term."""
    if said['term']:
        words = said['term'].casefold()
        return None, None, ('Амралтын дараах хугацаа' if 'амралт' in words else 'Хаврын улирал' if 'хавр' in words else 'Дараагийн улирал')
    if said['week']:
        monday = today - timedelta(days=today.weekday())
        this = said['which'].casefold() == 'энэ'
        monday += timedelta(days=0 if this else 7)
        friday = monday + timedelta(days=4)
        return monday, friday, ('Энэ' if this else 'Ирэх') + ' долоо хоног (' + monday.strftime('%m/%d') + '–' + friday.strftime('%m/%d') + ')'
    if said['weekly']:
        return today, today, ''
    if said['that']:
        this = said['that'].casefold() == 'энэ'
        year, month = (today.year, today.month) if this else (today.year + today.month // 12, today.month % 12 + 1)
    else:
        month = int(said['number']) if said['number'] else _ORDINAL_MONTHS.index(' '.join(said['named'].casefold().split())) + 1
        if not 1 <= month <= 12:
            return today, today, ''
        year = min((today.year - 1, today.year, today.year + 1), key=lambda one: abs((date(one, month, 15) - today).days))
        this = (year, month) == (today.year, today.month)
    first = today if this else date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    return first, last, str(year) + ' оны ' + str(month) + '-р сар'


def _period_reply(desk, query, value, now):
    kind, name, said = value
    if not isinstance(now, datetime):
        return desk._result(query, None, 'reception_date_required')
    tables, today = desk.tables, now.date()
    first, last, label = _span(said, today)
    if label and (first is None or first > tables.term_end or last < tables.term_start):
        person = desk._staff_named(name) if kind == 'person' else None
        text = (label + ' — ' + name + (' багшийн' if kind == 'person' else ' ангийн') + ' хуваарь алга: ' + desk.term_end_words(now) + '.')
        if person is not None:
            text += ' ' + (desk._workplace(person).strip() + (' Сургуулийн имэйл: ' + person.email + '.' if person.email else '')).strip()
        text = text.rstrip() + ' Лавлах газар: ' + desk._training_office_text() + '.'
        return desk._result(query, text, 'reception_outside_term', source_table='timetable', completed=True)
    made = (desk.answer(name + ' ангийн хуваарь', now=now) if kind == 'group'
            else desk._teacher_week_reply(query, desk._staff_named(name), now))
    if not made or not made.get('answer'):
        return made
    if label:
        days = [day for day in sorted(tables.holidays) if first <= day <= last]
        lead = label + ': долоо хоногийн хуваариар явна.'
        if days:
            lead += ' Бүртгэсэн амралтын өдөр: ' + ', '.join(day.strftime('%m/%d') for day in days) + '.'
        made['answer'] = lead + '\n' + made['answer']
    made['query'] = query
    made.setdefault('reception', {})['completed'] = True
    return made


def _subject_reply(desk, query, value, now):
    subject, _, names = value
    rows = {}
    order = {name: index for index, name in enumerate(('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'))}
    for lesson in desk.tables.timetable:
        if lesson.subject in names:
            rows.setdefault((lesson.subject, lesson.group), {}).setdefault((order[lesson.day], lesson.interval, lesson.time), []).append(lesson.room)
    lines = []
    for (name, group), slots in sorted(rows.items(), key=lambda item: (item[0][0], item[0][1])):
        lines.append('• ' + name + ', ' + group + ': ' + '; '.join(
            _DAY_NAMES[day] + ' ' + time + (' (' + ', '.join(dict.fromkeys(room for room in rooms if room)) + ' тоот)' if any(rooms) else '')
            for (day, _, time), rooms in sorted(slots.items())))
    shown = lines[:MAX_SUBJECT_CLASSES]
    text = 'Хуваарьт ' + str(len(lines)) + ' ангид орж байна' + (' (эхний ' + str(len(shown)) + ')' if len(lines) > len(shown) else '') + ':\n' + '\n'.join(shown)
    if len(lines) > len(shown):
        text += '\nАнгийн кодоо хэлбэл (жишээ: «' + sorted({group for _, group in rows})[0] + ' ангийн ' + subject.casefold() + ' хэзээ ордог вэ») зөвхөн тэр ангийнхыг харуулна.'
    return desk._result(query, text + '\nХуваарь өөрчлөгдөж болно.' + desk.week_note(now), 'reception_subject_lessons',
                        source_table='timetable', completed=True)


def reply(desk, query, claimed, now):
    """The answer to a claimed question."""
    kind, value = claimed
    if kind in ('clock', 'date', 'month', 'week'):
        return _date_reply(desk, query, kind, value, now)
    if kind == 'period':
        return _period_reply(desk, query, value, now)
    if kind == 'subject':
        return _subject_reply(desk, query, value, now)
    if kind == 'classes':
        return _classes_reply(desk, query, value)
    if kind == 'all_classes':
        return _all_classes_reply(desk, query)
    what, name = value
    # The recorded fact itself, not «тийм» or «үгүй»: the card says who holds the post, or what post the person holds.
    made = desk.answer(name + (' гэж хэн бэ?' if what == 'person' else ' хэн бэ?'), now=now)
    if made and made.get('answer'):
        made['query'] = query
        made.setdefault('reception', {})['completed'] = True
        return made
    return None
