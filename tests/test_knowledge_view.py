"""The knowledge tree beside the chat (knowledge_view.py, 2026-11-26).

Uses the project's own tree configuration; every reply and table below is INVENTED. No server, no model.
"""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from knowledge_view import KnowledgeView, url_topic
from reception_tables import ClassGroup, Lesson, ReceptionTables, Room, Service, Staff

ROOT = Path(__file__).resolve().parents[1]


def tables():
    return ReceptionTables(
        rooms=(Room(floor=4, name='406', purpose='Алба', services=(Service(name='Оюутны алба', office_hours='', contact='—'),)),
               Room(floor=6, name='604', purpose='Багш нарын өрөө', department='Механик инженерийн тэнхим')),
        staff=(Staff(name='З.Наран', department='Механик инженерийн тэнхим', room='604'),
               Staff(name='З.Саран', department='Механик инженерийн тэнхим'),
               Staff(name='З.Туяа', department='Сургалтын алба', room='406')),
        classes=(ClassGroup(group='ЗА-1', room='604', department='Химийн инженерийн тэнхим'),),
        timetable=(Lesson(day='mon', time='08:00-09:30', group='ЗА-1', room='604', teacher='З.Наран', subject='Алгоритм'),),
        timetable_complete=True, dataset_label='FAKE only')


class TreeTests(unittest.TestCase):
    def setUp(self):
        self.view = KnowledgeView(ROOT, tables=tables())

    def test_eight_domains_with_their_sub_sections(self):
        """11/29: the 8 website areas; the school's tables sit inside them, not in areas of their own."""
        tree = self.view.tree()
        self.assertEqual([domain['id'] for domain in tree],
                         ['school', 'admissions', 'academics', 'student', 'career', 'news', 'events', 'contact'])
        contact = next(domain for domain in tree if domain['id'] == 'contact')
        self.assertEqual(contact['label'], 'Холбоо барих, байршил')
        self.assertEqual([child['id'] for child in contact['children']], ['contact.rooms'])
        self.assertNotIn('review-needed', [domain['id'] for domain in tree])

    def test_school_tables_are_counted_in_their_units_sub_section(self):
        tree = {domain['id']: domain for domain in self.view.tree()}
        children = {child['id']: child for domain in tree.values() for child in domain['children']}
        self.assertEqual(children['contact.rooms']['counts']['rows'], 2)               # rooms by floor
        self.assertEqual(children['student.services']['counts']['rows'], 1)           # the student office
        self.assertEqual(children['academics.mechanical']['counts']['rows'], 2)       # two teachers
        self.assertEqual(children['academics.chemical']['counts']['rows'], 1 + 1)     # the class and its lesson
        self.assertEqual(children['school.offices']['counts']['rows'], 1)             # the training office's person

    def test_the_data_sets_say_what_they_hold_in_counts_only(self):
        sets = {item['kind']: item for item in self.view.datasets()}
        school = ' '.join(sets['school']['lines'])
        self.assertIn('2 өрөө', school)
        self.assertIn('3 ажилтан', school)
        self.assertNotIn('Наран', json.dumps(self.view.datasets(), ensure_ascii=False))     # no person leaves the view
        self.assertEqual(sets['tree']['lines'][0], '8 хүрээ, 27 дэд хэсэг')

    def test_website_pages_are_placed_by_the_trees_url_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / 'website.db'
            connection = sqlite3.connect(database)       # closed before the folder is removed (Windows)
            connection.execute('create table pages (url text, version integer, retrieved_at text)')
            connection.executemany('insert into pages values (?, 1, ?)', [
                ('https://nmct.edu.mn/about/history', '2026-11-17'), ('https://nmct.edu.mn/news/a', '2026-11-17')])
            connection.commit()
            connection.close()
            view = KnowledgeView(ROOT, website_database=database)
            tree = {domain['id']: domain for domain in view.tree()}
            self.assertEqual(tree['school']['counts']['pages'], 1)
            self.assertEqual(tree['news']['counts']['pages'], 1)
        self.assertEqual(url_topic('https://nmct.edu.mn/departments/mechanical', view.config), 'academics.mechanical')
        self.assertEqual(url_topic('https://example.org/x', view.config), 'review-needed')


class PlaceTests(unittest.TestCase):
    def setUp(self):
        self.view = KnowledgeView(ROOT, tables=tables())

    def place(self, query='', **result):
        result.setdefault('answer', 'Хариулт.')
        result.setdefault('citations', [])
        return self.view.place(result, query)

    def test_a_table_reply_is_placed_in_the_unit_of_the_row_it_names(self):
        place = self.place('Наран багштай яаж уулзах вэ?', reason_code='reception_teacher_meet', answer_kind='reception_table_lookup',
                           answer='З.Наран — ажлын өрөө: 604, 6-р давхар.')
        self.assertEqual(place['places'][0]['domain_id'], 'academics')
        self.assertEqual(place['places'][0]['topic_id'], 'academics.mechanical')
        self.assertEqual(place['places'][0]['source'], 'table')
        office = self.place(reason_code='reception_service_lookup', answer='Оюутны алба: 4-р давхар, 406 тоот.')
        self.assertEqual(office['places'][0]['topic_id'], 'student.services')
        group = self.place(reason_code='reception_class_day', answer='ЗА-1 анги даваа гарагт: 08:00 Алгоритм.')
        self.assertEqual(group['places'][0]['topic_id'], 'academics.chemical')
        office_person = self.place(reason_code='reception_role_holder', answer='З.Туяа — Сургалтын алба.')
        self.assertEqual(office_person['places'][0]['topic_id'], 'school.offices')
        room = self.place(reason_code='reception_room_lookup', answer='406 тоот: 4-р давхар.')
        self.assertEqual(room['places'][0]['topic_id'], 'contact.rooms')
        # A reply naming no known row: the kind of row decides.
        self.assertEqual(self.place(reason_code='reception_person', answer='Хэн ч биш.')['places'][0]['topic_id'], None)
        self.assertEqual(self.place(reason_code='reception_person', answer='Хэн ч биш.')['places'][0]['domain_id'], 'academics')

    def test_a_section_with_a_labelled_heading_is_its_sub_section(self):
        place = self.place(reason_code='website_section', answer_kind='website_section', citations=[
            dict(source_url_or_filename='https://nmct.edu.mn/about/environment', locator='Номын сан')])
        self.assertEqual((place['places'][0]['topic_id'], place['places'][0]['source']), ('student.library', 'section'))

    def test_every_part_of_a_composed_reply_is_placed(self):
        place = self.place(reason_code='compound_parts_all_answered', parts=[
            dict(reason_code='reception_service_lookup', answer_kind='reception_table_lookup', answered=True, source_urls=[],
                 answer='Оюутны алба: 406 тоот.'),
            dict(reason_code='website_section', answer_kind='website_section', answered=True,
                 source_urls=['https://nmct.edu.mn/about/history'], locators=['Түүх'])])
        self.assertEqual([item['domain_id'] for item in place['places']], ['student', 'school'])

    def test_nothing_found_names_the_domains_the_question_asked_at_the_start_of_a_word(self):
        place = self.place('Номын сангийн талаар', answer=None, reason_code='website_no_evidence')
        self.assertFalse(place['found'])
        self.assertEqual([item['domain_id'] for item in place['asked']], ['student'])     # «анги» inside «сангийн» is no class



class FullDataSetTests(unittest.TestCase):
    """11/28: «Бүгдийг харах» — every row of a data set; no mobile, only school e-mails."""

    def test_school_tables_in_full(self):
        made = KnowledgeView(ROOT, tables=ReceptionTables(
            rooms=(Room(floor=-1, name='В3', purpose='Клуб'), Room(floor=4, name='406', purpose='Алба')),
            staff=(Staff(name='З.Наран', department='Тэнхим', room='406', role='Багш', email='naran@nmct.edu.mn'),
                   Staff(name='З.Саран', department='Тэнхим', role='Багш', email='saran@gmail.com')),
            classes=(ClassGroup(group='ЗА-1', room='406', teacher='З.Наран'),),
            timetable=(Lesson(day='mon', time='08:00-09:30', group='ЗА-1', room='406', teacher='З.Наран', subject='Алгоритм'),),
            timetable_complete=True, dataset_label='FAKE only')).full('school')
        names = [table['name'] for table in made['tables']]
        self.assertEqual(len(names), 4)
        rooms, staff = made['tables'][0]['rows'], made['tables'][1]['rows']
        self.assertEqual(rooms[0][:3], ['хонгил', 'В3', 'Клуб'])
        self.assertIn('naran@nmct.edu.mn', staff[0])
        self.assertEqual(staff[1][4], '')                      # a private e-mail is not shown
        self.assertEqual(made['tables'][3]['rows'][0][0], 'Даваа')
        self.assertEqual(made['tables'][3]['rows'][0][-1], 'Алгоритм')

    def test_unknown_kind_and_mobiles(self):
        view = KnowledgeView(ROOT, tables=ReceptionTables(
            rooms=(Room(floor=4, name='406', purpose='Утас 99112233'),), staff=(), classes=(), timetable=(),
            timetable_complete=True, dataset_label='FAKE only'))
        self.assertIsNone(view.full('anything'))
        self.assertNotIn('99112233', json.dumps(view.full('school'), ensure_ascii=False))
        self.assertEqual(len(view.full('tree')['tables'][0]['rows']), 27)


if __name__ == '__main__':
    unittest.main()
