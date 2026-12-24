"""The knowledge tree and the data behind it, shown beside the chat (2026-11-26).

The user, 11/26: «show our used knowledge tree on the right side; when a question is asked show the exact search
field — 11 sections divided into mini sections — so everyone can understand; and show all our data sets, everything
used in the knowledge tree and others».

Read-only, no search, no model, no change to any answer:

- tree():      the domains (хүрээ; 8 since 11/29) of config/knowledge-topics.json with their sub-sections (дэд хэсэг), and for
               each how many saved pages and page sections, stored answers and school-table rows it holds;
- datasets():  every data set the chat answers from, in plain words, with its size and the domains it feeds;
- place():     for one reply, the domain and sub-section it came from and from which data set; for a reply that
               found nothing, the domain the question named.

Pages, sections, stored answers and facts are placed by the tree's own rules (URL rules, fact rules, labelled
references — the same rules as tools/build_knowledge_tree.py); the school's tables by what they hold (rooms,
offices, staff, classes, timetable): each row in the sub-section of its department or office, a room under
«Холбоо барих, байршил» (11/29). tree(), datasets() and place() carry counts only.

- full(kind):  11/28, the user: «show our all dataset … now it's just their names, I want to see it full» — every row of
               one data set for the «Бүгдийг харах» view: the school's tables (rooms, staff with post, office and school
               e-mail, classes, the timetable), the stored questions and answers with their sources, the saved website
               pages with their text, and the tree. Staff mobiles never leave it (privacy_filter.hide_mobiles); a staff
               e-mail is shown only on the school's own domain.
"""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import unquote, urlsplit

TOPICS_PATH = 'config/knowledge-topics.json'
DOMAINS_PATH = 'config/knowledge-domains.json'
SECTIONS_PATH = 'runtime/website-sections.json'
ROOT_TOPIC, REVIEW_TOPIC = 'nmct', 'review-needed'
WEEKDAYS_MN = dict(mon='Даваа', tue='Мягмар', wed='Лхагва', thu='Пүрэв', fri='Баасан', sat='Бямба', sun='Ням')

# A reply from the school's tables: its reason code names what kind of row was looked up. Where the row sits in the
# tree depends on the row (11/29, the user: the tree has the 8 website areas; a teacher, a class and its timetable
# belong to their department, an office to the area it serves, a room by floor to «Холбоо барих, байршил»).
PERSON, CLASS, OFFICE, ROOM, DEPARTMENT, HOURS = 'person', 'class', 'office', 'room', 'department', 'hours'
REASON_KINDS = {
    'reception_person': PERSON, 'reception_name_shared': PERSON, 'reception_role_holder': PERSON,
    'reception_role_list': PERSON, 'reception_role_name': PERSON,
    'reception_post_shared': PERSON, 'reception_post_shared_at': PERSON, 'reception_staff_at': PERSON,
    'reception_subject_teachers': PERSON, 'reception_teacher_subjects': PERSON,
    'reception_office_staff': OFFICE, 'reception_class_teacher': CLASS,
    'reception_teacher_office': PERSON, 'reception_teacher_office_unrecorded': PERSON,
    'reception_teacher_meet': PERSON, 'reception_teacher_schedule': PERSON, 'reception_teacher_at': PERSON,
    'reception_role_meet': PERSON, 'reception_role_room': PERSON,
    'reception_teacher_email': PERSON, 'reception_teacher_phone': PERSON,
    'reception_role_email': PERSON, 'reception_teacher_hours': PERSON,
    'reception_subject_teacher_rooms': PERSON, 'reception_class_teacher_room': CLASS,
    'reception_class_teacher_email': CLASS,
    'reception_teacher_day': PERSON, 'reception_teacher_day_rooms': PERSON,
    'reception_teacher_timetable': PERSON,
    'reception_office_at': OFFICE, 'reception_service_lookup': OFFICE, 'reception_service_exists': OFFICE,
    'reception_room_lookup': ROOM, 'reception_floor_rooms': ROOM,
    'reception_purpose_lookup': ROOM, 'reception_department_rooms': DEPARTMENT,
    'reception_class_room': CLASS, 'reception_class_now': CLASS,
    'reception_class_day': CLASS, 'reception_class_week': CLASS,
    'reception_class_hours': CLASS, 'reception_school_hours': HOURS,
}
# Where a kind of row goes when the reply names no known person, class or office.
KIND_FALLBACK = {PERSON: 'academics', CLASS: 'academics', OFFICE: 'school.offices', ROOM: 'contact.rooms',
                 DEPARTMENT: 'academics', HOURS: 'contact'}
# A department's sub-section, by a word of its name (the school's table spells «Барилга, дэд бүтцийн …»).
DEPARTMENT_WORDS = (('компьютер', 'academics.computer-science'), ('механик', 'academics.mechanical'),
                    ('цахилгаан', 'academics.electrical'), ('хими', 'academics.chemical'),
                    ('барилга', 'academics.civil'), ('ерөнхий эрдэм', 'academics.general'))
# An office or service of the school's tables, by a word of its name, to the area it serves.
OFFICE_WORDS = (('карьер', 'career.centre'), ('номын сан', 'student.library'), ('оюутны алба', 'student.services'),
                ('эмч', 'student.services'), ('сэтгэл зүйч', 'student.services'), ('сургалтын алба', 'school.offices'),
                ('санхүү', 'school.offices'), ('чанарын алба', 'school.offices'), ('захирал', 'school.offices'),
                ('захиргаа', 'school.offices'), ('ресепшн', 'school.offices'))


def unit_topic(unit):
    """The tree's sub-section for a department or office name of the school's tables, or None."""
    text = (unit or '').casefold()
    if 'тэнхим' in text:
        return next((topic for word, topic in DEPARTMENT_WORDS if word in text), 'academics')
    return next((topic for word, topic in OFFICE_WORDS if word in text), None)


# The website's own teacher introductions, and fixed replies about the school itself.
KIND_TOPICS = {'official_teacher_profile': 'academics', 'partial_teacher_directory': 'academics',
               'school_website': 'contact'}
SOURCE_LABELS = {'table': 'Сургуулиас өгсөн хүснэгт', 'stored': 'Сайтын үгээр бэлдсэн хариулт',
                 'section': 'Сайтын хуудасны хэсэг', 'page': 'Сайтын хуудас', 'site': 'Сургуулийн вэб сайт'}


def url_topic(url, config):
    """The tree's URL rule: the longest explicit path wins; prefixes match whole path segments only."""
    fallback = config.get('fallback_topic_id', REVIEW_TOPIC)
    try:
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.hostname != 'nmct.edu.mn':
            return fallback
        path = unquote(parts.path).rstrip('/') or '/'
    except (ValueError, TypeError, AttributeError):
        return fallback
    matches = []
    for rule in config.get('url_rules', []):
        exact, prefix = rule.get('exact_path'), rule.get('path_prefix')
        if exact == path or (prefix is not None and (path == prefix or path.startswith(prefix.rstrip('/') + '/'))):
            matches.append((len(exact if exact is not None else prefix), exact is not None, rule['topic_id']))
    return max(matches)[2] if matches else fallback


def _path(url):
    try:
        return unquote(urlsplit(url).path).rstrip('/') or '/'
    except (ValueError, TypeError, AttributeError):
        return ''


class KnowledgeView:
    def __init__(self, root, website_database=None, content_database=None, tables=None):
        self.root = Path(root)
        self.config = json.loads((self.root / TOPICS_PATH).read_text(encoding='utf-8-sig'))
        try:
            domains = json.loads((self.root / DOMAINS_PATH).read_text(encoding='utf-8-sig')).get('domains', {})
        except (OSError, ValueError):
            domains = {}
        self.keywords = {key: [word.casefold() for word in value.get('keywords', [])] for key, value in domains.items()}
        self.topics = {topic['topic_id']: topic for topic in self.config['topics']}
        self.parent = {topic['topic_id']: topic.get('parent_id') for topic in self.config['topics']}
        self.counts = {identifier: Counter() for identifier in self.topics}
        self.sizes = Counter()
        self.as_of = ''
        self.faq_topics, self.fact_topics = {}, {}
        self.website_database, self.content_database, self.tables = website_database, content_database, tables
        self._faqs, self._sources = [], {}
        self._staff, self._groups, self._services = [], [], []
        self._pages(website_database)
        self._sections()
        self._content(content_database)
        self._tables(tables)

    # -- placing the data -------------------------------------------------------------------------------------
    def domain_of(self, topic_id):
        current = topic_id
        while current is not None and self.parent.get(current) not in (ROOT_TOPIC, None):
            current = self.parent.get(current)
        return current if current in self.topics and current not in (ROOT_TOPIC, REVIEW_TOPIC) else None

    def _add(self, topic_id, kind, amount=1):
        if topic_id in self.counts:
            self.counts[topic_id][kind] += amount

    def _labelled(self, url, label, topic):
        """A labelled reference of the tree («Номын сан» on the environment page) names a sub-section."""
        for rule in self.config.get('source_reference_rules', []):
            if rule.get('exact_path') == _path(url) and rule.get('literal_label', '').casefold() == (label or '').casefold():
                return rule['topic_id']
        return topic

    def _pages(self, website_database):
        if website_database is None or not Path(website_database).is_file():
            return
        uri = 'file:' + Path(website_database).resolve().as_posix() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            rows = connection.execute('select p.url, max(p.version), max(p.retrieved_at) from pages p group by p.url').fetchall()
        for url, _, retrieved_at in rows:
            self._add(url_topic(url, self.config), 'pages')
            self.sizes['pages'] += 1
            if re.search(r'/(?:news|events)/', url or ''):
                self.sizes['news'] += 1
            self.as_of = max(self.as_of, str(retrieved_at or '')[:10])

    def _sections(self):
        try:
            data = json.loads((self.root / SECTIONS_PATH).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        for section in data.get('sections', []):
            self._add(self._labelled(section.get('url'), section.get('heading'), url_topic(section.get('url'), self.config)),
                      'sections')
            self.sizes['sections'] += 1

    def _content(self, content_database):
        if content_database is None or not Path(content_database).is_file():
            return
        try:
            from sqlite_retrieval import ReadOnlyContentStore
            with ReadOnlyContentStore(Path(content_database)) as store:
                content = store.export(store.package_id())
        except Exception:
            return
        fallback = self.config.get('fallback_topic_id', REVIEW_TOPIC)
        sources = {(item['document_id'], item['version']): url_topic(item.get('source_url_or_filename'), self.config)
                   for item in content.get('sources', [])}

        def first_known(topics):
            return next((topic for topic in topics if topic != fallback), fallback)

        for fact in content.get('facts', []):
            refs = [sources.get((ref['document_id'], ref['version'])) for ref in fact.get('source_refs') or []]
            matches = [(len(prefix), rule['topic_id']) for rule in self.config.get('fact_rules', [])
                       if fact.get('entity_id') == rule['entity_id']
                       for prefix in rule['key_prefixes'] if (fact.get('key') or '').startswith(prefix)]
            self.fact_topics[fact['fact_id']] = max(matches)[1] if matches else first_known([t for t in refs if t])
            self._add(self.fact_topics[fact['fact_id']], 'facts')
        self._faqs = list(content.get('faqs', []))
        self._sources = {(item['document_id'], item['version']): item for item in content.get('sources', [])}
        for faq in content.get('faqs', []):
            linked = [self.fact_topics[f] for f in faq.get('fact_ids') or [] if f in self.fact_topics]
            refs = [sources.get((ref['document_id'], ref['version'])) for ref in faq.get('source_refs') or []]
            self.faq_topics[faq['faq_id']] = first_known(linked + [t for t in refs if t])
            self._add(self.faq_topics[faq['faq_id']], 'answers')
        self.sizes.update(answers=len(content.get('faqs', [])), facts=len(content.get('facts', [])),
                          sources=len({item['document_id'] for item in content.get('sources', [])}))

    def _tables(self, tables):
        if tables is None:
            return
        rooms, staff = list(getattr(tables, 'rooms', ())), list(getattr(tables, 'staff', ()))
        classes, lessons = list(getattr(tables, 'classes', ())), list(getattr(tables, 'timetable', ()))
        services = [service for room in rooms for service in getattr(room, 'services', ())]
        # Every row in the sub-section of the unit it belongs to (11/29).
        self._add('contact.rooms', 'rows', len(rooms))
        for room in rooms:
            for service in getattr(room, 'services', ()):
                self._add(unit_topic(service.name) or 'school.offices', 'rows')
        department_of = {}
        for person in staff:
            topic = unit_topic(getattr(person, 'department', '')) or 'school.offices'
            department_of[person.name] = topic
            self._add(topic, 'rows')
        for group in classes:
            self._add(unit_topic(getattr(group, 'department', '')) or 'academics', 'rows')
        group_topic = {group.group: unit_topic(getattr(group, 'department', '')) or 'academics' for group in classes}
        for lesson in lessons:
            self._add(group_topic.get(lesson.group) or department_of.get(lesson.teacher) or 'academics', 'rows')
        self._staff = [(person.name, department_of[person.name]) for person in staff]
        self._groups = sorted(group_topic.items(), key=lambda item: -len(item[0]))
        self._services = sorted({service.name for room in rooms for service in getattr(room, 'services', ())}, key=len, reverse=True)
        self.sizes.update(rooms=len(rooms), services=len(services), staff=len(staff), classes=len(classes),
                          lessons=len(lessons))

    # -- views ----------------------------------------------------------------------------------------------------
    def _total(self, topic_id):
        total = Counter(self.counts.get(topic_id, ()))
        for child, parent in self.parent.items():
            if parent == topic_id:
                total.update(self._total(child))
        return total

    def tree(self):
        domains = []
        for identifier, topic in self.topics.items():
            if self.parent.get(identifier) != ROOT_TOPIC or identifier == REVIEW_TOPIC:
                continue
            children = [dict(id=child, label=self.topics[child]['label_mn'], counts=dict(self._total(child)))
                        for child, parent in self.parent.items() if parent == identifier]
            domains.append(dict(id=identifier, label=topic['label_mn'], counts=dict(self._total(identifier)),
                                children=children))
        return domains

    def datasets(self):
        """The data sets in plain words; the domains each one feeds."""
        def feeding(*kinds):
            return [domain['label'] for domain in self.tree() if any(domain['counts'].get(kind) for kind in kinds)]
        sizes = self.sizes
        sets = [dict(kind='site', title='Сургуулийн вэб сайт (nmct.edu.mn)',
                     lines=[f"{sizes['pages']} хуудас хадгалсан" + (f" ({self.as_of}-ны байдлаар)" if self.as_of else ''),
                            f"Үүнээс {sizes['news']} нь мэдээ, арга хэмжээ",
                            f"{sizes['sections']} гарчигтай хэсэгт хуваасан — «… гэж юу вэ?» асуултад бүтэн хэсгээр хариулна"],
                     feeds=feeding('pages', 'sections')),
                dict(kind='stored', title='Сайтын үгээр бэлдсэн асуулт, хариулт',
                     lines=[f"{sizes['answers']} хариулт, {sizes['facts']} баримт, {sizes['sources']} эх сурвалж",
                            'Хариулт бүрийг сайтын хуудас, сургуулийн өгсөн баримтаас бэлдсэн'],
                     feeds=feeding('answers', 'facts')),
                dict(kind='school', title='Сургуулиас өгсөн хүснэгт',
                     lines=[f"{sizes['rooms']} өрөө, үүнээс {sizes['services']} алба, үйлчилгээ",
                            f"{sizes['staff']} ажилтан (албан тушаал, ажлын өрөө, сургуулийн имэйл)",
                            f"{sizes['classes']} анги, {sizes['lessons']} мөр хичээлийн хуваарь"],
                     feeds=feeding('rows')),
                dict(kind='tree', title='Мэдлэгийн мод',
                     lines=[f"{len(self.tree())} хүрээ, {sum(len(d['children']) for d in self.tree())} дэд хэсэг",
                            'Асуулт бүрийг аль хүрээ, аль дэд хэсгээс хайхыг заана'],
                     feeds=[])]
        return [item for item in sets if item['kind'] == 'tree' or any(sizes[key] for key in (
            {'site': ('pages',), 'stored': ('answers',), 'school': ('rooms', 'staff')}[item['kind']]))]

    # -- the whole data set, for reading (11/28) -------------------------------------------------------------------
    FULL_KINDS = ('school', 'stored', 'site', 'tree')

    def _label(self, topic_id):
        domain = self.domain_of(topic_id)
        if domain is None:
            return ''
        topic = self.topics.get(topic_id, {})
        return self.topics[domain]['label_mn'] + (' › ' + topic['label_mn'] if topic_id != domain and topic else '')

    def full(self, kind):
        """{title, note, tables: [{name, columns, rows, long}]} for one data set; None for an unknown kind."""
        from privacy_filter import hide_mobiles
        if kind not in self.FULL_KINDS:
            return None
        if kind == 'school':
            made = self._full_school()
        elif kind == 'stored':
            made = self._full_stored()
        elif kind == 'site':
            made = self._full_site()
        else:
            made = dict(title='Мэдлэгийн мод', note='Сургуулийн мэдээллийг зохион байгуулсан ' + str(len(self.tree())) + ' хүрээ ба дэд хэсгүүд.',
                        tables=[dict(name='Хүрээ ба дэд хэсэг', columns=['Хүрээ', 'Дэд хэсэг', 'Сайтын хуудас', 'Хэсэг',
                                                                          'Бэлэн хариулт', 'Хүснэгтийн мөр'],
                                     rows=[[domain['label'], child['label']] + [child['counts'].get(key, 0) for key in
                                                                                 ('pages', 'sections', 'answers', 'rows')]
                                           for domain in self.tree() for child in domain['children']])])
        return hide_mobiles(made)

    def _full_school(self):
        tables = self.tables
        if tables is None:
            return dict(title='Сургуулиас өгсөн хүснэгт', note='Хүснэгт ачаалагдаагүй.', tables=[])
        school_mail = re.compile(r'^[^@\s]+@nmct\.(?:edu\.)?mn$', re.I)
        rooms = sorted(getattr(tables, 'rooms', ()), key=lambda room: (room.floor, room.name))
        floor = lambda value: 'хонгил' if value < 0 else str(value)
        return dict(
            title='Сургуулиас өгсөн хүснэгт',
            note='Сургуулийн ажилтнуудаас авсан өрөө, ажилтан, анги, хичээлийн хуваарь. Ажилтны гар утас энд байхгүй, '
                 'зөвхөн сургуулийн имэйл.',
            tables=[
                dict(name='Өрөө (' + str(len(rooms)) + ')', columns=['Давхар', 'Өрөө', 'Зориулалт', 'Тэнхим, алба'],
                     rows=[[floor(room.floor), room.name, room.purpose, room.department] for room in rooms]),
                dict(name='Ажилтан (' + str(len(tables.staff)) + ')',
                     columns=['Нэр', 'Албан тушаал', 'Тэнхим, алба', 'Ажлын өрөө', 'Сургуулийн имэйл'],
                     rows=[[person.name, person.role, person.department, person.room,
                            person.email if school_mail.match(person.email or '') else '']
                           for person in sorted(tables.staff, key=lambda one: (one.department, one.name))]),
                dict(name='Анги (' + str(len(tables.classes)) + ')',
                     columns=['Анги', 'Курс', 'Тэнхим', 'Үндсэн өрөө', 'Ангийн багш'],
                     rows=[[group.group, group.course, group.department, group.room, group.teacher]
                           for group in sorted(tables.classes, key=lambda one: one.group)]),
                dict(name='Хичээлийн хуваарь (' + str(len(tables.timetable)) + ')',
                     columns=['Гараг', 'Цаг', 'Анги', 'Өрөө', 'Багш', 'Хичээл'],
                     rows=[[WEEKDAYS_MN.get(lesson.day, lesson.day), lesson.time, lesson.group, lesson.room, lesson.teacher,
                            lesson.subject] for lesson in tables.timetable]),
            ])

    def _full_stored(self):
        rows = []
        for faq in sorted(self._faqs, key=lambda one: (self._label(self.faq_topics.get(one['faq_id'], '')), one['question'])):
            urls = []
            for ref in faq.get('source_refs') or []:
                source = self._sources.get((ref.get('document_id'), ref.get('version')))
                if source and source.get('source_url_or_filename') not in urls:
                    urls.append(source.get('source_url_or_filename'))
            rows.append([self._label(self.faq_topics.get(faq['faq_id'], '')), faq['question'],
                         str(faq.get('answer') or ''), '\n'.join(url for url in urls if url)])
        return dict(title='Сайтын үгээр бэлдсэн асуулт, хариулт',
                    note='Хариулт бүрийг сайтын хуудас, сургуулийн өгсөн баримтаас бэлдсэн; эх сурвалжийг хамт харуулав.',
                    tables=[dict(name='Асуулт, хариулт (' + str(len(rows)) + ')',
                                 columns=['Модны хүрээ', 'Асуулт', 'Хариулт', 'Эх сурвалж'], rows=rows, long=[2])])

    def _full_site(self):
        rows = []
        database = self.website_database
        if database is not None and Path(database).is_file():
            uri = 'file:' + Path(database).resolve().as_posix() + '?mode=ro'
            with closing(sqlite3.connect(uri, uri=True)) as connection:
                found = connection.execute(
                    'select p.url, p.title, p.text, p.retrieved_at from pages p join '
                    '(select url, max(version) as version from pages group by url) last '
                    'on p.url = last.url and p.version = last.version order by p.url').fetchall()
            for url, title, text, retrieved_at in found:
                rows.append([self._label(url_topic(url, self.config)), title, url, str(retrieved_at or '')[:10], text or ''])
        return dict(title='Сургуулийн вэб сайт (nmct.edu.mn)',
                    note='Хадгалсан хуудас бүр, хадгалсан өдөр ба хуудасны текст.',
                    tables=[dict(name='Хуудас (' + str(len(rows)) + ')',
                                 columns=['Модны хүрээ', 'Гарчиг', 'Хаяг', 'Хадгалсан', 'Текст'], rows=rows, long=[4])])

    def asked(self, query):
        """The domains whose words the question uses."""
        text = (query or '').casefold()
        # At the start of a word: «анги» is also inside «сангийн».
        return [key for key, words in self.keywords.items() if key in self.topics
                and any(re.search(r'(?<!\w)' + re.escape(word), text) for word in words)]

    def _table_topic(self, kind, text):
        """The sub-section of the first person, class or office the reply names, by its unit in the school's tables."""
        if kind in (PERSON, OFFICE, CLASS, DEPARTMENT):
            found = []
            if kind in (PERSON, OFFICE):
                found += [(text.find(name), topic) for name, topic in self._staff if name and name in text]
            if kind in (CLASS, PERSON):
                found += [(match.start(), topic) for group, topic in self._groups
                          for match in [re.search(r'(?<![\w-])' + re.escape(group) + r'(?![\w-])', text)] if match]
            if kind in (OFFICE, DEPARTMENT, PERSON):
                lowered = text.casefold()
                found += [(lowered.find(name.casefold()), unit_topic(name)) for name in self._services
                          if name.casefold() in lowered and unit_topic(name)]
                if kind == DEPARTMENT:
                    found += [(lowered.find(word), topic) for word, topic in DEPARTMENT_WORDS if word in lowered]
            found = [item for item in found if item[0] >= 0 and item[1]]
            if found:
                return min(found)[1]
        return KIND_FALLBACK.get(kind, 'academics')

    def _one(self, reason, kind, faq_id, urls, locators, text=''):
        """(topic, data set) of one answered reply, or (None, None)."""
        if reason in REASON_KINDS or (reason or '').startswith('reception_'):
            row = REASON_KINDS.get(reason) or (CLASS if 'class' in (reason or '') or 'timetable' in (reason or '') else ROOM)
            return self._table_topic(row, text or ''), 'table'
        if kind in KIND_TOPICS:
            return KIND_TOPICS[kind], 'site'
        if faq_id and faq_id in self.faq_topics:
            return self.faq_topics[faq_id], 'stored'
        for url in urls:
            topic = url_topic(url, self.config)
            if kind == 'website_section':
                topic = self._labelled(url, next(iter(locators), ''), topic)
            if topic != self.config.get('fallback_topic_id', REVIEW_TOPIC):
                return topic, ('section' if kind == 'website_section' else 'stored' if 'stored' in (reason or '') else 'page')
        return None, None

    def place(self, result, query=''):
        """Where one reply came from in the tree, in plain words."""
        if not isinstance(result, dict):
            return None
        parts = result.get('parts') or [dict(result, source_urls=[c.get('source_url_or_filename') for c in result.get('citations') or []],
                                             locators=[c.get('locator') for c in result.get('citations') or [] if c.get('locator')],
                                             answered=bool((result.get('answer') or '').strip()))]
        places, seen = [], set()
        for part in parts:
            if not part.get('answered', bool((part.get('answer') or '').strip())):
                continue
            topic, source = self._one(part.get('reason_code'), part.get('answer_kind'), part.get('answer_faq_id'),
                                      [url for url in part.get('source_urls') or [] if url], part.get('locators') or [],
                                      part.get('answer') or '')
            if topic is None or (topic, source) in seen:
                continue
            seen.add((topic, source))
            domain = self.domain_of(topic) or topic
            places.append(dict(domain_id=domain, domain=self.topics.get(domain, {}).get('label_mn', ''),
                               topic_id=topic if topic != domain else None,
                               topic=self.topics[topic]['label_mn'] if topic != domain and topic in self.topics else None,
                               source=source, source_label=SOURCE_LABELS.get(source, '')))
        asked = [dict(domain_id=key, domain=self.topics[key]['label_mn']) for key in self.asked(query or result.get('query'))]
        return dict(places=places, asked=asked, found=bool(places))
