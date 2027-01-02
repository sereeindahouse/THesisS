"""FAKE table contracts only: no real school records, DBs, audio or APIs."""
import csv
from dataclasses import FrozenInstanceError
from datetime import datetime
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from reception_tables import (ClassGroup, Lesson, ReceptionTables, CONFIG_PATH, MAX_BYTES, ReceptionAnswerPath, normalize_wording, strip_context_clause,
    ReceptionDataError, SCHEMA, load_tables, validate_table_rows)

FIXTURE = Path(__file__).parent / 'fixtures' / 'reception_fake'


class ReceptionLoaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.csv = self.root / 'csv'
        shutil.copytree(FIXTURE, self.csv)

    def tearDown(self):
        self.temp.cleanup()

    def change(self, table, transform):
        path = self.csv / (table + '.csv')
        lines = list(csv.reader(io.StringIO(path.read_text(encoding='utf-8-sig'))))
        transform(lines)
        with path.open('w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows(lines)

    def test_csv_has_four_immutable_tables(self):
        tables = load_tables(self.csv, is_fake=True, dataset_label='FAKE only')
        self.assertEqual((len(tables.rooms), len(tables.staff), len(tables.classes), len(tables.timetable)),
                         (3, 2, 2, 3))
        self.assertTrue(tables.is_fake)
        self.assertIsInstance(tables.rooms, tuple)
        with self.assertRaises(FrozenInstanceError):
            tables.rooms[0].floor = 88

    def test_xlsx_and_csv_are_equivalent(self):
        options = dict(is_fake=True, timetable_complete=True, dataset_label='FAKE equivalence')
        self.assertEqual(load_tables(FIXTURE / 'reception_fake.xlsx', **options),
                         load_tables(self.csv, **options))

    def test_utf8_bom_and_reordered_columns_are_supported(self):
        path = self.csv / 'rooms.csv'
        path.write_text('name,floor\nFAKE-201,2\nFAKE-301,3\nFAKE-101,1\n', encoding='utf-8-sig')
        self.assertEqual(load_tables(self.csv).rooms[0].floor, 2)

    def test_missing_table_is_not_a_partial_load(self):
        (self.csv / 'staff.csv').unlink()
        with self.assertRaises(ReceptionDataError):
            load_tables(self.csv)

    def test_extra_and_duplicate_headers_rejected(self):
        for header in ['floor,name,secret', 'floor,floor']:
            with self.subTest(header=header):
                (self.csv / 'rooms.csv').write_text(header + '\n2,FAKE-201\n', encoding='utf-8')
                with self.assertRaises(ReceptionDataError):
                    load_tables(self.csv)

    def test_duplicate_names_casefolded_rejected(self):
        self.change('rooms', lambda rows: rows.append(['9', 'fake-201']))
        with self.assertRaisesRegex(ReceptionDataError, 'duplicate'):
            load_tables(self.csv)

    def test_unknown_references_rejected(self):
        for table, column, value in [('staff', 2, 'UNKNOWN'), ('classes', 1, 'UNKNOWN'),
                                     ('timetable', 2, 'UNKNOWN'), ('timetable', 3, 'UNKNOWN'),
                                     ('timetable', 4, 'UNKNOWN')]:
            with self.subTest(table=table, column=column):
                shutil.copytree(FIXTURE, self.csv, dirs_exist_ok=True)
                self.change(table, lambda rows: rows[1].__setitem__(column, value))
                with self.assertRaises(ReceptionDataError):
                    load_tables(self.csv)

    def test_invalid_times_and_overnight_rows_rejected(self):
        for value in ['09:99-10:00', '25:00-26:00', '10:00-09:00', '09:00-09:00', '9-10']:
            with self.subTest(value=value):
                self.change('timetable', lambda rows: rows[1].__setitem__(1, value))
                with self.assertRaises(ReceptionDataError):
                    load_tables(self.csv)

    def test_invalid_day_rejected(self):
        self.change('timetable', lambda rows: rows[1].__setitem__(0, 'someday'))
        with self.assertRaises(ReceptionDataError):
            load_tables(self.csv)

    def test_mongolian_weekday_canonicalized(self):
        self.change('timetable', lambda rows: rows[1].__setitem__(0, 'Даваа'))
        self.assertEqual(load_tables(self.csv).timetable[0].day, 'mon')

    def test_teacher_room_and_group_conflicts_rejected(self):
        for row in [ ['mon', '09:30-10:30', 'FAKE-B', 'FAKE-101', 'Зохиомол Наран'],
                     ['mon', '09:30-10:30', 'FAKE-B', 'FAKE-301', 'Зохиомол Сар'],
                     ['mon', '09:30-10:30', 'FAKE-A', 'FAKE-101', 'Зохиомол Сар'] ]:
            with self.subTest(row=row):
                shutil.copytree(FIXTURE, self.csv, dirs_exist_ok=True)
                self.change('timetable', lambda rows: rows.append(row))
                with self.assertRaisesRegex(ReceptionDataError, 'overlapping'):
                    load_tables(self.csv)

    def test_adjacent_periods_and_home_room_differences_are_valid(self):
        tables = load_tables(self.csv)
        self.assertNotEqual(tables.staff[0].room, tables.timetable[0].room)
        self.assertEqual(tables.timetable[0].time, '09:00-10:00')
        self.assertEqual(tables.timetable[1].time, '10:00-11:00')

    def test_blank_rows_accepted_but_blank_cells_rejected(self):
        self.change('staff', lambda rows: rows.append([]))
        self.assertEqual(len(load_tables(self.csv).staff), 2)
        # Room and hours are optional (often missing in school lists); department is not.
        self.change('staff', lambda rows: rows[1].__setitem__(1, ''))
        with self.assertRaises(ReceptionDataError):
            load_tables(self.csv)

    def test_invalid_floor_and_formula_like_cell_rejected(self):
        for floor in ['second', '100', '-6', '=2+1']:
            with self.subTest(floor=floor):
                self.change('rooms', lambda rows: rows[1].__setitem__(0, floor))
                with self.assertRaises(ReceptionDataError):
                    load_tables(self.csv)

    def test_oversized_input_rejected_before_read(self):
        (self.csv / 'rooms.csv').write_bytes(b'x' * (MAX_BYTES + 1))
        with self.assertRaises(ReceptionDataError):
            load_tables(self.csv)

    def test_malformed_workbook_rejected(self):
        path = self.root / 'bad.xlsx'
        path.write_bytes(b'not an excel file')
        with self.assertRaises(ReceptionDataError):
            load_tables(path)

    def test_workbook_formula_and_entity_declaration_rejected(self):
        raw = (FIXTURE / 'reception_fake.xlsx').read_bytes()
        for replacement in ['<f>1+1</f><v>2</v>', '<!DOCTYPE x [<!ENTITY e "x">]>']:
            with self.subTest(replacement=replacement):
                path = self.root / 'bad.xlsx'
                with zipfile.ZipFile(io.BytesIO(raw)) as original, zipfile.ZipFile(path, 'w') as changed:
                    for name in original.namelist():
                        value = original.read(name)
                        if name == 'xl/worksheets/sheet1.xml':
                            if replacement.startswith('<f>'):
                                value = value.replace(b'<is><t>2</t></is>', replacement.encode(), 1)
                            else:
                                value = replacement.encode() + value
                        changed.writestr(name, value)
                with self.assertRaises(ReceptionDataError):
                    load_tables(path)


class ReceptionAnswersTests(unittest.TestCase):
    def setUp(self):
        self.tables = load_tables(FIXTURE, timetable_complete=True, is_fake=True, dataset_label='FAKE test only')
        self.path = ReceptionAnswerPath(self.tables, enabled=True)

    def test_disabled_path_never_handles_query(self):
        path = ReceptionAnswerPath(self.tables)
        self.assertFalse(path.recognizes('FAKE-201 өрөө хаана вэ?'))
        self.assertIsNone(path.answer('FAKE-201 өрөө хаана вэ?'))

    def test_exact_room_answer_is_marked_fake(self):
        result = self.path.answer('FAKE-201 өрөө хаана байдаг вэ?')
        self.assertEqual(result['reason_code'], 'reception_room_lookup')
        self.assertIn('2-р давхар', result['answer'])
        self.assertIn('FAKE', result['answer'])
        self.assertEqual(result['reception']['source_table'], 'rooms')

    def test_english_room_and_casefolded_query(self):
        self.assertEqual(self.path.answer('Where is room fake-201?')['reason_code'], 'reception_room_lookup')

    def test_unknown_room_does_not_guess(self):
        result = self.path.answer('FAKE-20 өрөө хаана вэ?')
        self.assertIsNone(result['answer'])
        self.assertEqual(result['reason_code'], 'reception_room_not_found')

    def test_teacher_only_schedule_no_room_no_person_location_claim(self):
        result = self.path.answer('Зохиомол Наран багш хаана байна вэ даваа 09:30?')
        self.assertEqual(result['reception']['timetable_status'], 'in_class')
        self.assertIn('Хуваарийн дагуу (даваа 09:30): хичээлтэй', result['answer'])
        self.assertFalse(result['reception']['physical_location_confirmed'])
        self.assertNotIn('FAKE-201', str(result))
        self.assertNotIn('FAKE-301', str(result))
        self.assertNotIn('FAKE-A', str(result))

    def test_time_boundaries_are_start_inclusive_end_exclusive(self):
        for time, status in [('08:59', 'free'), ('09:00', 'in_class'), ('10:00', 'in_class'), ('11:00', 'free')]:
            with self.subTest(time=time):
                result = self.path.answer('Зохиомол Наран багш хаана байна вэ mon ' + time)
                self.assertEqual(result['reception']['timetable_status'], status)

    def test_requires_time_or_injected_local_datetime(self):
        query = 'Зохиомол Наран багш хаана вэ?'
        self.assertEqual(self.path.answer(query)['reason_code'], 'reception_time_required')
        result = self.path.answer(query, now=datetime(2030, 1, 7, 9, 30))  # FAKE Monday
        self.assertEqual(result['reception']['timetable_status'], 'in_class')
        self.assertIn('(даваа 09:30)', result['answer'])

    def test_every_teacher_status_keeps_its_requested_day_and_time_in_answer(self):
        for day, time, state in [('tue', '09:30', 'хичээлгүй'), ('mon', '09:30', 'хичээлтэй')]:
            with self.subTest(day=day):
                result = self.path.answer('Зохиомол Наран багш хаана вэ ' + day + ' ' + time)
                self.assertIn(('мягмар' if day == 'tue' else 'даваа') + ' ' + time, result['answer'])
                self.assertIn(state, result['answer'])
                self.assertNotIn('FAKE-201', result['answer'])
                self.assertNotIn('FAKE-301', result['answer'])

    def test_incomplete_schedule_is_unknown_outside_a_listed_lesson(self):
        path = ReceptionAnswerPath(load_tables(FIXTURE), enabled=True)
        result = path.answer('Зохиомол Наран багш хаана вэ mon 12:30')
        self.assertIsNone(result['answer'])
        self.assertEqual(result['reason_code'], 'reception_timetable_incomplete')
        self.assertEqual(path.answer('Зохиомол Наран багш хаана вэ mon 09:30')['reception']['timetable_status'], 'in_class')

    def test_unknown_teacher_not_confused_with_partial_name(self):
        self.assertEqual(self.path.answer('Наран багш хаана вэ?')['reason_code'], 'reception_teacher_not_found')

    def test_unrelated_or_compound_questions_left_for_existing_router(self):
        for query in ['Сургалтын төлбөр хэд вэ?', 'Зохиомол Наран багшийн цалин хэд вэ?',
                      'FAKE-201 болон FAKE-301 өрөө хаана вэ?',
                      'where is room FAKE-201 and what is tuition?',
                      'Зохиомол Наран багш хаана вэ мөн элсэлт хэзээ вэ?', None, '', 'a'*1001]:
            with self.subTest(query=query):
                self.assertFalse(self.path.recognizes(query))
                self.assertIsNone(self.path.answer(query))

    def test_invalid_explicit_time_does_not_guess(self):
        result = self.path.answer('Зохиомол Наран багш хаана вэ mon 29:59')
        self.assertEqual(result['reason_code'], 'reception_invalid_time')


class ReceptionConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'config').mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def config(self, **values):
        data = dict(schema_version=1, enabled=False, reviewed=False, source='', is_fake=False)
        data.update(values)
        (self.root / CONFIG_PATH).write_text(json.dumps(data), encoding='utf-8')

    def test_missing_and_default_disabled_configs_do_not_load_data(self):
        self.assertFalse(ReceptionAnswerPath.from_config(self.root).enabled)
        self.config(source='runtime/forbidden.csv')
        with patch('reception_tables.load_tables', side_effect=AssertionError('Disabled must not load')):
            self.assertFalse(ReceptionAnswerPath.from_config(self.root).enabled)

    def test_enabled_unreviewed_data_fails_closed(self):
        self.config(enabled=True)
        path = ReceptionAnswerPath.from_config(self.root)
        self.assertTrue(path.enabled)
        self.assertEqual(path.answer('FAKE-201 өрөө хаана вэ?')['reason_code'], 'reception_data_unavailable')

    def test_boolean_schema_version_is_not_integer_one(self):
        self.config(enabled=True, reviewed=True, schema_version=True, source='data/reception/fake.xlsx')
        with patch('reception_tables.load_tables', side_effect=AssertionError('Invalid schema must not load')):
            self.assertEqual(ReceptionAnswerPath.from_config(self.root).error, 'reception_data_unavailable')

    def test_broken_config_does_not_enable_a_new_answer_path(self):
        for text in ['not-json', '[]', '{"enabled": "true"}']:
            with self.subTest(text=text):
                (self.root / CONFIG_PATH).write_text(text, encoding='utf-8')
                path = ReceptionAnswerPath.from_config(self.root)
                self.assertFalse(path.enabled)
                self.assertIsNone(path.answer('FAKE-201 өрөө хаана вэ?'))

    def test_protected_escape_and_unapproved_paths_never_read(self):
        for source in ['runtime/private.xlsx', 'models/private.xlsx', 'audio/private.xlsx', '../escape.xlsx',
                       'CORE/database/website.db', 'config/arbitrary.xlsx', '/outside.xlsx',
                       'tests/fixtures/reception_fake']:
            with self.subTest(source=source):
                self.config(enabled=True, reviewed=True, source=source)
                with patch('reception_tables.load_tables', side_effect=AssertionError('Must not read rejected path')):
                    path = ReceptionAnswerPath.from_config(self.root)
                self.assertEqual(path.error, 'reception_data_unavailable')

    def test_explicit_fake_fixture_config_works(self):
        target = self.root / 'tests/fixtures/reception_fake'
        shutil.copytree(FIXTURE, target)
        self.config(enabled=True, reviewed=True, source='tests/fixtures/reception_fake', is_fake=True,
                    timetable_complete=True, dataset_label='FAKE fixture')
        path = ReceptionAnswerPath.from_config(self.root)
        self.assertIsNone(path.error)
        self.assertIn('FAKE', path.answer('FAKE-201 өрөө хаана вэ?')['answer'])

    def test_resolved_internal_symlink_cannot_escape_approved_prefix(self):
        original = Path.resolve
        # Mock resolution to an ordinary unapproved temp path. No real private
        # directory is created, inspected or read by this regression.
        for source, fake in [('data/reception/input.xlsx', False),
                             ('tests/fixtures/reception_fake', True)]:
            with self.subTest(source=source):
                self.config(enabled=True, reviewed=True, source=source, is_fake=fake)
                lexical = self.root / source
                def resolve(path, *args, **kwargs):
                    return self.root / 'unapproved_fixture' if path == lexical else original(path, *args, **kwargs)
                with patch.object(Path, 'resolve', resolve), patch('reception_tables.load_tables') as load:
                    path = ReceptionAnswerPath.from_config(self.root)
                self.assertEqual(path.error, 'reception_data_unavailable')
                load.assert_not_called()


class ImportedReceptionSafetyTests(unittest.TestCase):
    """Constructed records only; never real staff, contact details or dates."""
    def setUp(self):
        self.rows = {
            'rooms': [dict(floor='3', name='FAKE-301', purpose='Зохиомол лаборатори',
                department='Зохиомол ухаан', services=json.dumps([
                    dict(name='Зохиомол сан', office_hours='09:00-18:00', contact='fake@example.invalid'),
                    dict(name='Зохиомол алба', office_hours='10:00-17:00', contact='—')], ensure_ascii=False))],
            'staff': [dict(name='Зохиомол Хүн', department='Зохиомол ухаан', room='FAKE-301',
                           office_hours='Даваа 14:00-15:00', role='Багш')],
            'classes': [dict(group='FAKE-2', room='FAKE-301', course='2', department='Зохиомол ухаан',
                             teacher='Зохиомол Хүн')],
            'timetable': [dict(day='mon', time='09:00-10:00', group='FAKE-2', room='FAKE-301',
                               teacher='Зохиомол Хүн', subject='Зохиомол хичээл')],
        }
        self.metadata = dict(schema_version=1, timetable_complete=True, is_fake=True,
            term_start='2030-01-01', term_end='2030-01-31', holidays=[], holidays_reviewed=True,
            dataset_label='FAKE calendar')

    def tables(self, **updates):
        meta = dict(self.metadata, **updates)
        return validate_table_rows(self.rows, metadata=meta, timetable_complete=True)

    def path(self, **updates):
        return ReceptionAnswerPath(self.tables(**updates), enabled=True)

    def test_several_services_share_one_unique_immutable_room(self):
        tables = self.tables()
        self.assertEqual(len(tables.rooms), 1)
        self.assertEqual(len(tables.rooms[0].services), 2)
        self.assertTrue(tables.is_fake)
        with self.assertRaises(FrozenInstanceError):
            tables.rooms[0].services[0].contact = 'changed'

    def test_duplicate_service_across_rooms_is_rejected(self):
        self.rows['rooms'].append(dict(self.rows['rooms'][0], name='FAKE-302'))
        with self.assertRaisesRegex(ReceptionDataError, 'Duplicate service'):
            self.tables()

    def test_invalid_services_and_unknown_fields_are_rejected(self):
        original = self.rows['rooms'][0]['services']
        for value in ['not json', '{}', '[{}]', json.dumps([dict(name='x', office_hours='x', contact='=A1')])]:
            with self.subTest(value=value):
                self.rows['rooms'][0]['services'] = value
                with self.assertRaises(ReceptionDataError):
                    self.tables()
        self.rows['rooms'][0]['services'] = original
        self.rows['rooms'][0]['secret'] = 'x'
        with self.assertRaises(ReceptionDataError):
            self.tables()

    def test_unknown_class_teacher_and_invalid_course_have_row_locator(self):
        for field, value in [('teacher', 'unknown'), ('course', '2.5'), ('course', '11')]:
            with self.subTest(field=field, value=value):
                previous = self.rows['classes'][0][field]
                self.rows['classes'][0][field] = value
                with self.assertRaises(ReceptionDataError) as caught:
                    self.tables()
                self.assertEqual((caught.exception.table, caught.exception.row_index), ('classes', 0))
                self.rows['classes'][0][field] = previous

    def test_calendar_metadata_rejects_missing_review_and_invalid_dates(self):
        for update in [dict(term_start=None), dict(term_end='2029-12-31'),
                       dict(term_start='2030-02-30'), dict(holidays_reviewed=False),
                       dict(holidays=['2030-02-01']), dict(holidays=['2030-01-07'] * 2),
                       dict(schema_version=True), dict(timetable_complete='true')]:
            with self.subTest(update=update), self.assertRaises(ReceptionDataError):
                self.tables(**update)

    def test_imported_weekday_without_calendar_date_is_unknown(self):
        result = self.path().answer('Зохиомол Хүн багш хаана вэ mon 09:30')
        self.assertIsNone(result['answer'])
        self.assertEqual(result['reason_code'], 'reception_date_required')

    def test_now_question_schedule_prefix_and_no_location(self):
        result = self.path().answer('Зохиомол Хүн багш одоо хичээлтэй юу?', now=datetime(2030, 1, 7, 9, 30))
        self.assertTrue(result['answer'].startswith('Хуваариар бол'))
        self.assertIn('FAKE', result['answer'])
        self.assertEqual(result['reception']['timetable_status'], 'in_class')
        self.assertFalse(result['reception']['physical_location_confirmed'])
        self.assertNotIn('FAKE-301', result['answer'])
        self.assertNotIn('FAKE-2', result['answer'])

    def test_holiday_overrides_positive_weekly_lesson(self):
        result = self.path(holidays=['2030-01-07']).answer(
            'Зохиомол Хүн багш одоо хичээлтэй юу?', now=datetime(2030, 1, 7, 9, 30))
        self.assertIsNone(result['answer'])
        self.assertEqual(result['reason_code'], 'reception_holiday')

    def test_outside_term_never_reports_free_or_in_class(self):
        for moment in [datetime(2029, 12, 31, 9, 30), datetime(2030, 2, 4, 9, 30)]:
            with self.subTest(moment=moment):
                result = self.path().answer('Зохиомол Хүн багш одоо хичээлтэй юу?', now=moment)
                self.assertIsNone(result['answer'])
                self.assertEqual(result['reason_code'], 'reception_outside_term')

    def test_incomplete_calendar_blocks_even_positive_schedule(self):
        path = self.path(timetable_complete=False, term_start=None, term_end=None, holidays_reviewed=False)
        result = path.answer('Зохиомол Хүн багш одоо хичээлтэй юу?', now=datetime(2030, 1, 7, 9, 30))
        self.assertEqual(result['reason_code'], 'reception_calendar_unknown')

    def test_course_lists_all_groups_and_requires_complete_schedule(self):
        self.rows['rooms'].append(dict(floor='2', name='FAKE-202'))
        self.rows['staff'].append(dict(name='Зохиомол Өөр', department='Зохиомол ухаан',
            room='FAKE-202', office_hours='—'))
        self.rows['classes'].append(dict(group='FAKE-2B', room='FAKE-202', course='2'))
        self.rows['timetable'].append(dict(day='mon', time='11:00-12:00', group='FAKE-2B',
            room='FAKE-202', teacher='Зохиомол Өөр'))
        result = self.path().answer('2-р курс өнөөдөр хэдэн цагт хичээлтэй вэ?', now=datetime(2030, 1, 7, 8))
        self.assertIn('FAKE-2: 09:00-10:00', result['answer'])
        self.assertIn('FAKE-2B: 11:00-12:00', result['answer'])
        self.assertEqual(self.path(timetable_complete=False).answer(
            '2-р курс өнөөдөр хэдэн цагт хичээлтэй вэ?', now=datetime(2030, 1, 7, 8))['reason_code'],
            'reception_timetable_incomplete')

    def test_missing_staff_room_and_hours_are_reported_not_guessed(self):
        self.rows['staff'].append(dict(name='Зохиомол Шинэ', department='Зохиомол ухаан',
                                       room='', office_hours='', role='Багш'))
        self.rows['rooms'][0]['services'] = json.dumps([
            dict(name='Зохиомол сан', office_hours='', contact='—')], ensure_ascii=False)
        path = self.path()
        # Since 11/25 the person is named and the missing room is said, not guessed (no room in the answer).
        missing_room = path.answer('Зохиомол Шинэ багшийн өрөө хаана вэ?')
        self.assertEqual(missing_room['reason_code'], 'reception_teacher_office_unrecorded')
        self.assertIn('Ажлын өрөө нь бүртгэлд алга.', missing_room['answer'])
        self.assertEqual(path.answer('Зохиомол Хүн багш хэзээ оюутантай уулздаг вэ?')['reason_code'],
                         'reception_teacher_hours')
        self.assertEqual(path.answer('Зохиомол сан хэдэн цагт ажилладаг вэ?')['reason_code'],
                         'reception_hours_unknown')

    def test_plain_where_question_only_claims_recorded_offices_and_groups(self):
        path = self.path()
        self.assertEqual(path.answer('Зохиомол сан хаана байдаг вэ?')['reason_code'], 'reception_service_lookup')
        self.assertIn('FAKE-301', path.answer('FAKE-2 анги хаана вэ?')['answer'])
        self.assertIsNone(path.answer('Сургууль хаана вэ?'))
        self.assertFalse(path.recognizes('Сургууль хаана вэ?'))
        result = path.answer('Зохиомол ухааны тэнхим хаана вэ?')
        self.assertEqual(result['reason_code'], 'reception_department_rooms')

    def test_teacher_office_is_recorded_office_not_presence(self):
        result = self.path().answer('Зохиомол Хүн багшийн өрөө хаана вэ?')
        self.assertIn('FAKE-301', result['answer'])
        self.assertIn('Яг одоо өрөөндөө байгаа эсэхийг мэдэх боломжгүй', result['answer'])
        self.assertFalse(result['reception']['physical_location_confirmed'])

    def test_teacher_email_is_school_address_or_reported_missing(self):
        self.assertEqual(self.path().answer('Зохиомол Хүн багшийн имэйл юу вэ?')['reason_code'],
                         'reception_email_unknown')
        self.rows['staff'][0]['email'] = 'fake.person@example.invalid'
        result = self.path().answer('Зохиомол Хүн багшийн имэйл хаяг юу вэ?')
        self.assertEqual(result['reason_code'], 'reception_teacher_email')
        self.assertIn('fake.person@example.invalid', result['answer'])
        self.assertIn('FAKE-301', result['answer'])
        self.assertEqual(self.path().answer('Байхгүй Хүн багшийн имэйл')['reason_code'],
                         'reception_teacher_not_found')
        self.rows['staff'][0]['email'] = '99112233'
        with self.assertRaises(ReceptionDataError):
            self.tables()

    def test_department_rooms_do_not_claim_unique_headquarters(self):
        result = self.path().answer('Зохиомол ухааны тэнхим хаана вэ?')
        self.assertIn('FAKE-301', result['answer'])
        self.assertNotIn('төв байр', result['answer'])

    def test_exact_class_teacher_and_bare_question_clarify(self):
        self.assertEqual(self.path().answer('Ангийн багш хэн бэ?')['reason_code'], 'reception_group_required')
        self.assertIn('Зохиомол Хүн', self.path().answer('FAKE-2 ангийн багш хэн бэ?')['answer'])

    def test_extra_intents_reject_compound_queries_and_partial_teacher(self):
        for query in ['Зохиомол Хүн багшийн цалин хэд вэ?',
                      'Зохиомол сан болон Зохиомол алба хэддүгээр давхарт вэ?',
                      'Зохиомол Хүн багш одоо хичээлтэй юу мөн төлбөр хэд вэ?']:
            with self.subTest(query=query):
                self.assertIsNone(self.path().answer(query))
        self.assertEqual(self.path().answer('Хүн багшийн өрөө хаана вэ?')['reason_code'],
                         'reception_teacher_not_found')



class CheckSetWordingTests(unittest.TestCase):
    """11/23 check-set wordings on constructed records only (no real staff, rooms or timetable)."""
    def setUp(self):
        rows = {
            'rooms': [dict(floor='3', name='FAKE-301', purpose='Зохиомол лаборатори', department='Зохиомол ухааны тэнхим',
                           services='[]'),
                      dict(floor='3', name='FAKE-302', purpose='Багш нарын өрөө', department='Зохиомол ухааны тэнхим',
                           services='[]'),
                      dict(floor='2', name='FAKE-201', purpose='Анги', department='', services='[]')],
            'staff': [dict(name='З.Хүн', department='Зохиомол ухааны тэнхим', room='FAKE-302', office_hours='', role='Багш')],
            'classes': [dict(group='ЗУ-2', room='FAKE-201', course='2', department='Зохиомол ухааны тэнхим',
                             teacher='З.Хүн')],
            'timetable': [dict(day='tue', time='09:35-11:05', group='ЗУ-2', room='FAKE-201', teacher='З.Хүн',
                               subject='Зохиомол хичээл'),
                          dict(day='tue', time='08:00-09:30', group='ЗУ-2', room='FAKE-301', teacher='З.Хүн',
                               subject='Өөр хичээл')],
        }
        meta = dict(schema_version=1, timetable_complete=True, is_fake=True, term_start='2030-01-01',
                    term_end='2030-01-31', holidays=[], holidays_reviewed=True, dataset_label='FAKE calendar')
        self.path = ReceptionAnswerPath(validate_table_rows(rows, metadata=meta, timetable_complete=True), enabled=True)

    def ask(self, query):
        query = normalize_wording(query)
        self.assertTrue(self.path.recognizes(query), query)
        return self.path.answer(query)

    def test_shortenings_and_the_reason_before_a_place_question(self):
        self.assertEqual(normalize_wording('FAKE-301 тоот хаана бдаг вэ'), 'FAKE-301 тоот хаана байдаг вэ')
        self.assertEqual(normalize_wording('Захиралын өрөө хаана бн'), 'Захирлын өрөө хаана байна')
        self.assertEqual(strip_context_clause('Сургалтад ирсэн юм, FAKE-301 тоот хаана байдаг вэ?'),
                         'FAKE-301 тоот хаана байдаг вэ?')
        self.assertEqual(strip_context_clause('Б.Зохиомол багштай уулзъя гэсэн юм, тэр хаана суудаг вэ?'),
                         'Б.Зохиомол багш хаана суудаг вэ?')
        self.assertEqual(strip_context_clause('Сургалтад ирсэн юм. Зохиомол багштай уулзъя гэсэн юм, тэр хаана суудаг вэ?'),
                         'Зохиомол багш хаана суудаг вэ?')
        # The reason is what is asked about when the question names no place of its own (check set Q35), and a
        # pronoun is no place: the person met stays (code review 11/23 (8)).
        kept = 'Би ажлын ярилцлагад ирсэн юм аа. Хэдэн давхарт гарах вэ?'
        self.assertEqual(strip_context_clause(kept), kept)
        self.assertEqual(strip_context_clause('Зохиомол багштай уулзахаар ирсэн юм, тэр хаана байдаг вэ?'),
                         'Зохиомол багш хаана байдаг вэ?')
        self.assertIn('FAKE-301 тоот өрөө 3-р давхарт', self.ask('Сургалтад ирсэн юм, FAKE-301 тоот хаана байдаг вэ?')['answer'])

    def test_a_class_day_lists_its_lessons_from_the_first(self):
        for query in ('ЗУ-2 мягмар гарагт хэдэн цагт хичээлтэй вэ?', 'ЗУ-2 мягмар гарагт хэдэн цагаас хичээлтэй вэ?'):
            with self.subTest(query=query):
                result = self.ask(query)
                self.assertEqual(result['reason_code'], 'reception_class_day')
                self.assertIn('ЗУ-2 анги мягмар гарагт 08:00-аас хичээлтэй: 08:00-09:30 Өөр хичээл (FAKE-301 тоот); '
                              '09:35-11:05 Зохиомол хичээл (FAKE-201 тоот).', result['answer'])
        # «маргааш» in the nominative before the time (code review 11/23 (8)); 2030-01-07 is a Monday in the term.
        tomorrow = self.path.answer(normalize_wording('ЗУ-2 анги маргааш хэдэн цагт хичээлтэй вэ?'),
                                    now=datetime(2030, 1, 7, 10, 0))
        self.assertIn('ЗУ-2 анги маргааш (мягмар гараг) 08:00-аас хичээлтэй:', tomorrow['answer'])

    def test_a_departments_teachers_are_found_in_their_room(self):
        for query in ('Зохиомол ухааны тэнхимийн багш нартай уулзъя гэсэн юм, тэд хаана суудаг вэ?',
                      'Зохиомол ухааны тэнхимийн багшийн өрөө хаана вэ?'):
            with self.subTest(query=query):
                result = self.ask(query)
                self.assertIn('Зохиомол ухааны тэнхимийн багш нарын өрөө: FAKE-302 тоот, 3-р давхар', result['answer'])
                self.assertNotIn('FAKE-301', result['answer'])



class WeekdayAndMeetingWordingTests(unittest.TestCase):
    """11/28, the user's test: «1 дэхь өдөр» is Monday; a meeting asked with nobody named gets a question back."""

    def test_weekday_said_by_its_number(self):
        from reception_tables import weekday_words
        self.assertEqual(weekday_words('1 дэхь өдөр 09:00 цагт'), 'даваа гараг 09:00 цагт')
        self.assertEqual(weekday_words('Нэгдэх өдөр уулзъя'), 'Даваа гараг уулзъя')
        self.assertEqual(weekday_words('хоёрдахь өдөрт'), 'мягмар гарагт')
        self.assertEqual(weekday_words('5-р өдрийн хуваарь'), 'баасан гарагийн хуваарь')
        self.assertEqual(weekday_words('хагас сайн өдөр'), 'бямба гараг')
        # A date or the first day of something stays as said.
        for kept in ('сарын 1 дэх өдөр', 'хичээлийн 1 дэх өдөр', '8 дахь өдөр', 'Монгол хэлний өдөр'):
            self.assertEqual(weekday_words(kept), kept)

    def test_meeting_with_nobody_named(self):
        from reception_tables import asks_meeting_nobody
        for asked in ('Хэзээ уулзаж болох вэ?', 'Маргааш уулзаж болох уу?', '10 цагт завтай юу?',
                      '09:00 цагт уулзах боломжтой болов уу?', 'Даваа гарагт 9 цагт уулзах боломжтой юу?', 'Уулзаж болох уу?',
                      'Хэзээ ирэх вэ?', 'Өрөөндөө байна уу?'):
            self.assertTrue(asks_meeting_nobody(asked), asked)
        for named in ('Сэлмаа багштай уулзаж болох уу?', 'Захиралтай маргааш уулзаж болох уу?', 'Номын сан хэзээ ажилладаг вэ?',
                      'Завтай юу?', 'Элсэлтийн комисс хэзээ уулзах вэ?', 'Хурал хэзээ болох вэ?', 'Байна уу?',
                      'Ирэх арга хэмжээ хэзээ вэ?'):
            self.assertFalse(asks_meeting_nobody(named), named)



class SweepSingleQuestionTests(unittest.TestCase):
    """11/28 sweep of every single question: a post said as recorded, a room's purpose, staff without lessons."""

    def path(self):
        from reception_tables import ReceptionTables, Room, Service, Staff
        tables = ReceptionTables(
            rooms=(Room(floor=5, name='508', purpose='Захирал, захирлын туслах', services=(Service('Захирал', '', ''),)),
                   Room(floor=10, name='1007', purpose='Гадаад харилцаа, карьер хөгжлийн төв'),
                   Room(floor=-1, name='В3', purpose='Робокон клуб')),
            timetable=(),
            staff=(Staff(name='Т.Оюунжаргал', department='Захиргаа', room='508', role='Захирал', email='oyunjargal@nmct.edu.mn'),
                   Staff(name='Б.Мөнхчимэг', department='Төв', room='1007', role='Гадаад харилцаа карьерын мэргэжилтэн'),
                   Staff(name='Х.Жаргалсүрэн', department='Төв', room='1007', role='Гадаад харилцаа карьерын мэргэжилтэн'),
                   Staff(name='Ж.Уранчимэг', department='Алба', role='Дотоод хяналт, чанарын менежер'),
                   Staff(name='Ч.Дагвадулам', department='Захиргаа', role='Ресепшн')),
            classes=())
        path = ReceptionAnswerPath(tables=tables, enabled=True, complete=True)
        return path

    def test_room_purpose(self):
        path = self.path()
        self.assertTrue(path.recognizes('508 тоот ямар өрөө вэ?'))
        answer = path.answer('508 тоот ямар өрөө вэ?')['answer']
        self.assertIn('Захирал, захирлын туслах', answer)
        self.assertIn('Т.Оюунжаргал', answer)
        self.assertIn('Робокон клуб', path.answer('В3 тоот ямар өрөө вэ?')['answer'])
        self.assertIsNone(path._room_what('999 тоот ямар өрөө вэ?'))

    def test_post_said_as_recorded(self):
        path = self.path()
        people, _, placed = path._exact_post_people('Гадаад харилцаа карьерын мэргэжилтэн хэн бэ?')
        self.assertTrue(placed)
        self.assertEqual([one.name for one in people], ['Б.Мөнхчимэг', 'Х.Жаргалсүрэн'])
        self.assertEqual([one.name for one in path._exact_post_people('Дотоод хяналт, чанарын менежер хэн бэ?')[0]],
                         ['Ж.Уранчимэг'])
        # Where, with no recorded room, is not answered with a card that names no place.
        self.assertFalse(path._exact_post_people('Ресепшн хаана байдаг вэ?')[2])
        self.assertIn('Ч.Дагвадулам', path.answer('Ресепшн хаана байдаг вэ?')['message'])
        self.assertIn('бүртгэгдээгүй', path.answer('В3 тоотод хэн суудаг вэ?')['answer'])
        # Who heads a department stays with its website page.
        self.assertIsNone(path._exact_post_people('Компьютерын ухааны тэнхимийн эрхлэгч хэн бэ?'))



class DepartmentStaffTests(unittest.TestCase):
    """11/28 (2): a department's teachers from the staff table (the website shows only some); «бусад багш нар» after a
    teacher are that teacher's department colleagues."""

    def path(self):
        from reception_tables import ReceptionTables, Room, Staff
        tables = ReceptionTables(
            rooms=(Room(floor=6, name='604', purpose='Багш нарын өрөө'),),
            timetable=(),
            staff=(Staff(name='Н.Наран', department='Зохиомол ухааны тэнхим', room='604', role='Зохиомол ухааны тэнхимийн эрхлэгч',
                         email='naran@nmct.edu.mn'),
                   Staff(name='Б.Саран', department='Зохиомол ухааны тэнхим', room='604', role='Багш', email='saran@gmail.com'),
                   Staff(name='Д.Дорж', department='Механик инженерийн тэнхим', role='Багш')),
            classes=())
        return ReceptionAnswerPath(tables=tables, enabled=True, complete=True)

    def test_department_roster_and_colleagues(self):
        path = self.path()
        for query in ('Зохиомол ухааны тэнхимийн багш нар хэн бэ?', 'Зохиомол тэнхимийн багш нарын нэрсийг жагсааж өгөөч.',
                      'Зохиомол ухааны тэнхим хэдэн багштай вэ?'):
            with self.subTest(query=query):
                self.assertTrue(path.recognizes(query))
                result = path.answer(query)
                self.assertEqual(result['reason_code'], 'reception_department_staff')
                self.assertIn('Н.Наран', result['answer'])
                self.assertIn('Б.Саран', result['answer'])
                self.assertNotIn('Д.Дорж', result['answer'])
                self.assertNotIn('gmail', result['answer'])          # only a school e-mail is shown
        others = path.answer('Н.Наран багшийн тэнхимийн бусад багш нар хэн бэ?')
        self.assertEqual(others['reason_code'], 'reception_department_staff')
        self.assertIn('Б.Саран', others['answer'])
        self.assertNotIn('• Н.Наран', others['answer'])
        self.assertFalse(path.recognizes('Мэдээллийн технологийн тэнхимийн багш нар хэн бэ?'))

    def test_department_named_itself(self):
        # 12/08 (12/03 weak answers): «<тэнхим> тэнхимд хэн хэн ажилладаг вэ?» and, after a teacher, «<Нэр> багшийн тэнхимд
        # өөр хэн хэн байдаг вэ?» found nobody.
        path = self.path()
        for query in ('Зохиомол ухааны тэнхимд хэн хэн ажилладаг вэ?', 'Зохиомол ухааны тэнхимд хэн байдаг вэ?'):
            with self.subTest(query=query):
                self.assertTrue(path.recognizes(query))
                result = path.answer(query)
                self.assertEqual(result['reason_code'], 'reception_department_staff')
                self.assertIn('Н.Наран', result['answer'])
                self.assertIn('Б.Саран', result['answer'])
                self.assertNotIn('Д.Дорж', result['answer'])
        others = path.answer('Н.Наран багшийн тэнхимд өөр хэн хэн байдаг вэ?')
        self.assertEqual(others['reason_code'], 'reception_department_staff')
        self.assertIn('Б.Саран', others['answer'])
        self.assertNotIn('• Н.Наран', others['answer'])
        # A department the table does not know is not claimed.
        self.assertFalse(path.recognizes('Мэдээллийн технологийн тэнхимд хэн хэн ажилладаг вэ?'))

    def test_meeting_hours_of_an_office(self):
        # 12/08: «Сургалтын албатай хэдэн цагт уулзаж болох вэ?» said «олдсонгүй» although the office's hours are recorded;
        # an office or post without recorded hours is left to the other paths (the holder's card, a stored answer).
        from reception_tables import ReceptionTables, Room, Service, Staff
        path = ReceptionAnswerPath(tables=ReceptionTables(
            rooms=(Room(floor=4, name='406', purpose='Сургалтын алба', services=(Service('Сургалтын алба', '08:00–17:00', ''),)),
                   Room(floor=5, name='508', purpose='Захирал', services=(Service('Захирал', '', ''),))),
            timetable=(), classes=(),
            staff=(Staff(name='Т.Оюун', department='Захиргаа', room='508', role='Захирал'),)),
            enabled=True, complete=True)
        query = 'Сургалтын албатай хэдэн цагт уулзаж болох вэ?'
        self.assertTrue(path.recognizes(query))
        result = path.answer(query)
        self.assertEqual(result['reason_code'], 'reception_service_lookup')
        self.assertIn('08:00–17:00', result['answer'])
        self.assertFalse(path.recognizes('Захиралтай хэдэн цагт уулзаж болох вэ?'))
        self.assertIsNone(path.answer('Захиралтай хэдэн цагт уулзаж болох вэ?'))

    def test_labs_from_the_rooms_table(self):
        # 12/08, the user: the labs are named in the rooms table they gave; listed by department, one department's,
        # and a department without one — without saying it has none (the table may be incomplete).
        from reception_tables import ReceptionTables, Room, Staff
        path = ReceptionAnswerPath(tables=ReceptionTables(
            rooms=(Room(floor=5, name='501', purpose='Химийн лаборатори', department='Химийн инженерийн тэнхим'),
                   Room(floor=4, name='410', purpose='Компьютерын лаборатори', department='Компьютерын ухааны тэнхим'),
                   Room(floor=1, name='103Б', purpose='Туршилтын өрөө/Гагнуур лаб'),
                   Room(floor=3, name='304', purpose='Багш нарын өрөө', department='Барилгын инженерийн тэнхим')),
            timetable=(), classes=(),
            staff=(Staff(name='Д.Хими', department='Химийн инженерийн тэнхим'),
                   Staff(name='Н.Комп', department='Компьютерын ухааны тэнхим'),
                   Staff(name='Б.Барилга', department='Барилгын инженерийн тэнхим'))),
            enabled=True, complete=True)
        listed = path.answer('Ямар ямар лаборатори байдаг вэ?')
        self.assertEqual(listed['reason_code'], 'reception_lab_list')
        for value in ('501', '410', '103Б', 'Химийн инженерийн тэнхим', 'Тэнхим заагаагүй'):
            self.assertIn(value, listed['answer'])
        self.assertNotIn('304', listed['answer'])
        own = path.answer('Химийн тэнхим лабораторитой юу?')
        self.assertTrue(own['answer'].startswith('Тийм.'))
        self.assertIn('501', own['answer'])
        self.assertNotIn('410', own['answer'])
        none = path.answer('Барилгын тэнхим лабораторитой юу?')
        self.assertIn('бүртгэгдээгүй', none['answer'])
        self.assertNotIn('Тийм', none['answer'])
        self.assertIn('103Б', none['answer'])
        # A lab named by its own purpose keeps the purpose lookup.
        self.assertEqual(path.answer('Химийн лаборатори хаана байдаг вэ?')['reason_code'], 'reception_purpose_lookup')
        self.assertFalse(path.recognizes('Сансрын тэнхим ямар лабораторитой вэ?'))

    def test_office_staff_with_a_doubled_who(self):
        # 12/08: «Сургалтын алба хэн хэн ажилладаг вэ?» read «Сургалтын алба хэн» as the office.
        from reception_tables import ReceptionTables, Room, Service, Staff
        path = ReceptionAnswerPath(tables=ReceptionTables(
            rooms=(Room(floor=4, name='406', purpose='Сургалтын алба', services=(Service('Сургалтын алба', '08:00–17:00', ''),)),),
            timetable=(), classes=(),
            staff=(Staff(name='Ш.Оюун', department='Сургалтын алба', room='406', role='Менежер'),
                   Staff(name='Н.Бат', department='Сургалтын алба', room='406', role='Мэргэжилтэн'))),
            enabled=True, complete=True)
        result = path.answer('Сургалтын алба хэн хэн ажилладаг вэ?')
        self.assertEqual(result['reason_code'], 'reception_office_staff')
        self.assertIn('Ш.Оюун', result['answer'])
        self.assertIn('Н.Бат', result['answer'])

    def test_who_works_at_a_post(self):
        # 11/28 sweep: «Захирал дээр хэн ажилладаг вэ?» showed a news sentence about the director's trip.
        from reception_tables import ReceptionTables, Room, Staff
        path = ReceptionAnswerPath(tables=ReceptionTables(
            rooms=(Room(floor=5, name='508', purpose='Захирал'),), timetable=(), classes=(),
            staff=(Staff(name='Т.Оюун', department='Захиргаа', room='508', role='Захирал'),
                   Staff(name='Б.Туслах', department='Захиргаа', room='508', role='Захирлын туслах'))),
            enabled=True, complete=True)
        self.assertTrue(path.recognizes('Захирал дээр хэн ажилладаг вэ?'))
        answer = path.answer('Захирал дээр хэн ажилладаг вэ?')['answer']
        self.assertIn('Т.Оюун', answer)



class BigBankTableTests(unittest.TestCase):
    """11/28 (6): the labs asked alone, and an office by the stems of its words."""

    def test_labs_and_an_office_by_stems(self):
        from reception_tables import ReceptionTables, Room, Staff
        path = ReceptionAnswerPath(tables=ReceptionTables(
            rooms=(Room(floor=6, name='601', purpose='Физикийн лаборатори'), Room(floor=3, name='301', purpose='Химийн лаборатори'),
                   Room(floor=6, name='603', purpose='Цахилгааны лаборатори'), Room(floor=6, name='604', purpose='Компьютерын лаборатори'),
                   Room(floor=10, name='1007', purpose='Гадаад харилцаа, карьер хөгжлийн төв')),
            timetable=(), classes=(),
            staff=(Staff(name='Б.Мөнх', department='Гадаад харилцаа, карьер хөгжлийн төв', room='1007', role='Мэргэжилтэн'),)),
            enabled=True, complete=True)
        labs = path.answer('лаборатори хаана байдаг вэ')
        self.assertIsNotNone(labs)
        for room in ('301', '601', '603', '604'):
            self.assertIn(room, labs['answer'])
        self.assertIn('Б.Мөнх', path.answer('карьерын төвийн ажилтан хэн бэ')['answer'])


class FollowupContactTests(unittest.TestCase):
    """12/21 (board followup-2, -3, -4, -6): the phone, e-mail, staff and hours of an office or a post (constructed records)."""

    def setUp(self):
        from reception_tables import ReceptionTables, Room, Service, Staff
        self.path = ReceptionAnswerPath(tables=ReceptionTables(
            rooms=(Room(floor=4, name='406', services=(Service(name='Зохиомол алба', office_hours='08:00–17:00', contact=''),)),
                   Room(floor=5, name='508', services=(Service(name='Захирал', office_hours='', contact=''),)),
                   Room(floor=8, name='804', services=(Service(name='Зохиомол сан', office_hours='08:00–18:00', contact=''),))),
            timetable=(), classes=(),
            staff=(Staff(name='З.Алба', department='Зохиомол алба', room='406', role='Менежер', email='z.alba@nmct.edu.mn'),
                   Staff(name='Б.Захирал', department='Захиргаа', room='508', role='Захирал', email='b.zakhiral@nmct.edu.mn'),
                   Staff(name='С.Сан', department='Зохиомол сан', room='804', role='Номын санч')),
            school_hours='08:00–17:00'), enabled=True, complete=True)

    def ask(self, query):
        self.assertTrue(self.path.recognizes(query), query)
        return self.path.answer(query)

    def test_office_phone_is_a_note_with_the_place_not_a_mobile(self):
        result = self.ask('Зохиомол албаны утас?')
        self.assertIsNone(result['answer'])
        self.assertIn('406 тоот', result['message'])
        self.assertIn('тусдаа утасны дугаар бүртгэлд алга', result['message'])
        self.assertIn('Ажилтнуудын сургуулийн имэйл: З.Алба z.alba@nmct.edu.mn.', result['message'])
        self.assertIn('Зохиомол сан', self.ask('Зохиомол сангийн утас хэд вэ?')['message'])

    def test_office_email_lists_the_staff_school_emails_or_says_none_recorded(self):
        self.assertIn('z.alba@nmct.edu.mn', self.ask('Зохиомол албаны имэйл?')['answer'])
        self.assertIn('албаны имэйл бүртгэлд алга', self.ask('Зохиомол сангийн имэйл?')['message'])

    def test_post_room_and_genitive_post_ask_who_works_there(self):
        self.assertIn('Б.Захирал', self.ask('Захирлын өрөөнд хэн ажилладаг вэ?')['answer'])
        self.assertIn('Б.Захирал', self.ask('Захирлын хэн ажилладаг вэ?')['answer'])

    def test_working_hours_of_a_post_or_a_person_fall_back_to_the_school_hours(self):
        for query in ('Захирал хэдэн цагт ажилладаг вэ?', 'Б.Захирал багш хэдэн цагт ажилладаг вэ?'):
            text = self.ask(query)['answer']
            self.assertIn('сургуулийн ажлын цаг 08:00–17:00', text)
            self.assertIn('508', text)
        self.assertIn('08:00–18:00', self.ask('Зохиомол сан хэдэн цагт ажилладаг вэ?')['answer'])

    def test_opening_the_door_asks_the_office_hours(self):
        # 12/21 (names-8): «… хэдэн цагт хаалгаа нээдэг вэ?» is «… хэдэн цагт нээдэг вэ?»; a place with no hours stays unanswered.
        self.assertIn('08:00–18:00', self.ask('Зохиомол сан хэдэн цагт хаалгаа нээдэг вэ?')['answer'])
        self.assertIn('08:00–17:00', self.ask('Зохиомол алба хэдэн цагт хаалгаа хаадаг вэ?')['answer'])
        self.assertFalse(self.path.recognizes('Цайны газар хэдэн цагт хаалгаа нээдэг вэ?'))



class SchoolTimeTests(unittest.TestCase):
    """12/21 (board time-8 … time-12, followup-8): the school day, an hour of a class or of a day, the calendar the tables lack."""

    def setUp(self):
        from datetime import date
        from reception_tables import ClassGroup, Lesson, ReceptionTables, Room, Service
        self.path = ReceptionAnswerPath(tables=ReceptionTables(
            rooms=(Room(4, '406', services=(Service('Сургалтын алба', '08:00–17:00', ''),)), Room(5, '513')),
            staff=(), classes=(ClassGroup(group='ЗХ-1', room='513'), ClassGroup(group='ЗХ-2', room='514')),
            timetable=(Lesson('tue', '08:00-09:30', 'ЗХ-1', '513', 'А.Б', 'Геометр'),
                       Lesson('tue', '09:35-11:05', 'ЗХ-1', '513', 'А.Б', 'Физик'),
                       Lesson('tue', '13:20-14:50', 'ЗХ-2', '514', 'А.Б', 'Алгебр'),
                       Lesson('fri', '09:35-11:05', 'ЗХ-1', '513', 'А.Б', 'Физик'),
                       Lesson('fri', '14:55-16:25', 'ЗХ-2', '514', 'А.Б', 'Алгебр')),
            timetable_complete=True, calendar_bound=True, term_start=date(2026, 9, 7), term_end=date(2026, 12, 25),
            holidays_reviewed=True, school_hours='08:00–17:00'), enabled=True, complete=True)
        self.monday = datetime(2026, 12, 21, 10, 48)

    def ask(self, query, now=None):
        self.assertTrue(self.path.recognizes(query), query)
        return self.path.answer(query, now=now or self.monday)

    def test_a_class_at_an_hour_or_a_period_gives_that_lesson(self):
        text = self.ask('ЗХ-1 анги мягмар гарагт 10:00 цагт хичээлтэй юу?')['answer']
        self.assertIn('10:00-д: 09:35-11:05 Физик (513 тоот)', text)
        text = self.ask('ЗХ-1 анги мягмар гарагт 2-р цагт хичээлтэй юу?')['answer']
        self.assertIn('2-р хичээл): 09:35-11:05 Физик', text)
        self.assertIn('хуваарьт хичээлгүй', self.ask('ЗХ-1 анги мягмар гарагт 12:00 цагт хичээлтэй юу?')['answer'])
        self.assertIn('9-р цагт хуваарьт хичээлгүй', self.ask('ЗХ-1 анги мягмар гарагт 9-р цагт хичээлтэй юу?')['answer'])

    def test_a_lesson_after_the_term_is_told_from_the_ended_timetable(self):
        # 12/27: «даваа гарагийн 2 дахь цаг» in the holidays only said «outside the term».
        found = self.ask('ЗХ-1 анги мягмар гарагт 2-р цагт хичээлтэй юу?', now=datetime(2026, 12, 27, 10, 0))
        self.assertEqual(found['reason_code'], 'reception_class_at')
        self.assertIn('09:35-11:05 Физик', found['answer'])
        self.assertIn('2026-12-25-нд дууссан', found['answer'])

    def test_a_day_the_law_makes_a_holiday(self):
        # 12/31: «маргааш ажиллах уу» on New Year's Eve got the working hours of an ordinary day.
        eve = datetime(2026, 12, 31, 10, 0)
        for text in ('Маргааш ажиллах уу?', '1 сарын 1-нд ажиллах уу?', 'Маргааш амралт уу?'):
            told = self.ask(text, now=eve)['answer']
            self.assertIn('хуулиар нийтээр амрах баярын өдөр (Шинэ жил)', told, text)
            self.assertNotIn('хичээлийн улирлаас', told, text)
        self.assertNotIn('баярын өдөр', self.ask('Маргааш ажиллах уу?', now=datetime(2026, 12, 30, 10, 0))['answer'])

    def test_when_the_lessons_of_a_class_end(self):
        """«Охиноо авах гэсэн юм, хичээл хэдэн цагт тардаг вэ» got «олдсонгүй» though the timetable holds it (1/2)."""
        lessons = tuple(Lesson(day, time, 'КУ-1', '510', 'Б.Багш', 'Алгебр') for day, time in
                        (('mon', '08:00-09:30'), ('mon', '13:20-14:50'), ('thu', '14:55-16:25')))
        path = ReceptionAnswerPath(ReceptionTables(rooms=(), staff=(), classes=(ClassGroup('КУ-1', '510', '1', 'Компьютерын ухааны тэнхим', ''),),
                                                   timetable=lessons, timetable_complete=True), enabled=True)
        for text in ('КУ-1 анги хэдэн цагт тардаг вэ?', 'КУ-1 ангийн хичээл хэдэн цагт дуусдаг вэ?', 'КУ-1 хэдэн цагт тардаг вэ?'):
            self.assertIn('даваа 08:00–14:50; пүрэв 14:55–16:25', path.answer(text)['answer'], text)
        self.assertFalse((path.answer('КУ-9 анги хэдэн цагт тардаг вэ?') or {}).get('answer'))

    def test_wordings_of_a_school_day(self):
        for said, read in (('ШМТК-ийн хичээл хэдэн цагт тардаг вэ?', 'хичээл хэдэн цагт тардаг вэ?'),
                           ('Манай сургуулийн хичээл хэдэн цагт эхэлдэг вэ?', 'хичээл хэдэн цагт эхэлдэг вэ?'),
                           ('МИ-2 ангийн дараагийн хичээл юу вэ?', 'МИ-2 анги өнөөдөр хэдэн цагт хичээлтэй вэ?'),
                           ('Сургууль баярын өмнөх өдөр маргааш ажиллах уу?', 'Сургууль маргааш ажиллах уу?')):
            self.assertEqual(normalize_wording(said), read, said)

    def test_the_hours_of_a_holiday_say_the_holiday(self):
        # 1/1: «Сургууль өнөөдөр хэдэн цаг хүртэл ажилладаг вэ?» on New Year's Day got the hours alone.
        told, text = self.path.holiday_told, 'Сургууль өнөөдөр хэдэн цаг хүртэл ажилладаг вэ?'
        self.assertEqual(told(text, datetime(2027, 1, 1, 10, 0)), 'Өнөөдөр (баасан, 01/01) нь хуулиар нийтээр амрах баярын өдөр (Шинэ жил).')
        self.assertIn('Маргааш (баасан, 01/01)', told('Сургалтын алба маргааш хэдээс ажиллах вэ?', datetime(2026, 12, 31, 10, 0)))
        self.assertEqual(told('Сургалтын албанд өнөөдөр хүн байгаа юу', datetime(2027, 1, 2, 20, 0)), 'Өнөөдөр (бямба, 01/02) — амралтын өдөр; бямба, ням гарагийн ажлын цагийн мэдээлэл алга.')
        for other, now in ((text, datetime(2026, 12, 30, 10, 0)), (text, None), ('Сургууль хэдэн цагаас ажилладаг вэ?', datetime(2027, 1, 1, 10, 0))):
            self.assertEqual(told(other, now), '', other)

    def test_an_office_in_the_holidays_and_after_them(self):
        """«Амралтын дараа хэзээ ажиллаж эхлэх вэ», «амралтаар ажиллах уу» were «олдсонгүй» though hours and public holidays are known (1/2)."""
        now = datetime(2027, 1, 2, 20, 0)
        for asked in ('Сургууль хэзээ ажиллаж эхлэх вэ?', 'Амралтын дараа сургууль хэдний өдрөөс ажиллах вэ?', 'Амралтаар сургууль ажиллах уу?',
                      'Сургууль шинэ жилийн амралтаар нээлттэй юу?', 'Амралтын өдрүүд дуусаад хэдний өдрөөс ажиллах вэ?'):
            reply = self.path.answer(asked, now=now)
            self.assertEqual(reply['reason_code'], 'reception_break_hours', asked)
            self.assertIn('даваа, 01/04', reply['answer'], asked)
            self.assertIn('бүртгэгдээгүй', reply['answer'], asked)
        self.assertIn('1-р сарын 1 нь хуулиар нийтээр амрах', self.path.answer('Сургууль шинэ жилийн амралтаар нээлттэй юу?', now=now)['answer'])
        self.assertIn('Өнөөдөр (лхагва, 12/16) ажлын өдөр', self.path.answer('Сургууль хэзээ ажиллаж эхлэх вэ?', now=datetime(2026, 12, 16, 10, 0))['answer'])
        for other in ('Гал тогоо амралтаар ажиллах уу?', 'Хичээл хэзээ эхлэх вэ?'):
            self.assertNotEqual((self.path.answer(other, now=now) or {}).get('reason_code'), 'reception_break_hours', other)

    def test_wordings_of_the_break_and_of_the_doctor(self):
        for said, read in (('Сургуулийн амралт хэзээ болдог вэ?', 'улирлын амралт хэзээ болдог вэ?'), ('амралт нь хэзээ эхлэх вэ', 'улирлын амралт хэзээ эхлэх вэ'),
                           ('Сургууль дээр сэтгэл зүйч ажилладаг уу?', 'сэтгэл зүйч байдаг уу?'), ('Бие өвдсөн үед эмчтэй яаж уулзах вэ?', 'эмчтэй хэрхэн холбогдох вэ?')):
            self.assertEqual(normalize_wording(said).casefold(), read, said)
        self.assertNotIn('улирлын', normalize_wording('Зуны амралт хэзээ эхлэх вэ?'))
        self.assertEqual(normalize_wording('Япон багш байдаг уу?').casefold(), 'япон хэлний багш нар хэн бэ?')
        for said in ('Хичээл хэдний өдөр эхлэх вэ?', 'хичээл хэзээ эхлэх вэ?'):
            self.assertEqual(normalize_wording(said).casefold(), 'энэ улирлын хичээл хэзээ эхлэх вэ?')
        self.assertEqual(normalize_wording('Хичээл хэзээ эхэлдэг вэ?').casefold(), 'хичээл хэзээ эхэлдэг вэ?')       # the hour
        self.assertEqual(normalize_wording('Одоо амралтаар хичээллэж байгаа юу?').casefold(), 'улирлын амралт хэзээ дуусах вэ?')

    def test_a_reply_from_the_tables_says_when_they_were_given(self):
        path = ReceptionAnswerPath(self.path.tables, enabled=True, given_on='2026-11-12')
        self.assertEqual(path.answer('ЗХ-1 анги мягмар гарагт 12:00 цагт хичээлтэй юу?', now=datetime(2026, 12, 21, 10, 0))['reception']['given_on'], '2026-11-12')
        for wrong in (None, 'маргааш', 20261112):
            self.assertIsNone(ReceptionAnswerPath(self.path.tables, enabled=True, given_on=wrong).given_on)

    def test_there_is_no_lesson_number_nought(self):
        self.path.answer('ЗХ-1 анги өнөөдөр 0-р цагт хичээлтэй юу?', now=datetime(2026, 12, 28, 10, 0))      # raised (review 12/27)

    def test_the_classes_at_an_hour_of_a_day(self):
        text = self.ask('Маргааш 13:20-д ямар анги хичээлтэй вэ?')['answer']
        self.assertIn('хичээлтэй 1 анги: ЗХ-2 (514 тоот)', text)
        self.assertIn('мягмар, 12/22', text)

    def test_the_classes_with_a_lesson_now(self):
        tuesday = datetime(2026, 12, 22, 10, 0)
        for query in ('Одоо ямар анги хичээл дээр байна?', 'Одоо аль анги хичээлтэй байна?', 'Одоо хэдэн анги хичээлтэй вэ?'):
            text = self.ask(query, now=tuesday)['answer']
            self.assertIn('Одоо (мягмар) 10:00-д хуваарьт хичээлтэй 1 анги: ЗХ-1 (513 тоот)', text, query)
        self.assertIn('Одоо (даваа) 10:48-д хуваарьт хичээлтэй анги алга', self.ask('Одоо ямар анги хичээл дээр байна?')['answer'])
        # A holiday is not told as a lesson hour.
        self.assertNotIn('хичээлтэй 1 анги', self.ask('Одоо ямар анги хичээл дээр байна?',
                                                      now=datetime(2026, 12, 19, 10, 0))['answer'])
        # Only the lesson question: another «одоо ямар анги …» is not the timetable's.
        self.assertFalse(self.path.recognizes('Одоо ямар анги элсэлт авч байна вэ?'))

    def test_a_room_said_as_oroo_gives_its_lessons_today_or_on_the_asked_day(self):
        tuesday = datetime(2026, 12, 22, 10, 0)
        text = self.ask('513 өрөөнд ямар хичээл орох вэ?', now=tuesday)['answer']
        self.assertIn('513 тоот — өнөөдөр (мягмар) хичээл: 08:00-09:30 ЗХ-1 (Геометр); 09:35-11:05 ЗХ-1 (Физик)', text)
        text = self.ask('Маргааш 513 өрөөнд ямар хичээл байна?')['answer']
        self.assertIn('маргааш (мягмар)', text)
        self.assertIn('09:35-11:05 ЗХ-1 (Физик)', text)
        self.assertIn('баасан гарагт хичээл: 09:35-11:05 ЗХ-1 (Физик)',
                      self.ask('Баасан гарагт 513 өрөөнд ямар хичээл орох вэ?')['answer'])
        text = self.ask('513 өрөөнд одоо хичээл байна уу?', now=tuesday)['answer']
        self.assertIn('хуваариар одоо (мягмар 10:00): 09:35-11:05 ЗХ-1 (Физик)', text)
        self.assertIn('хичээл бүртгэгдээгүй (сул)', self.ask('Одоо 514 өрөөнд хичээл байна уу?', now=tuesday)['answer'])
        # A room the tables do not hold, or another thing asked about a room, is not the timetable's.
        self.assertFalse(self.path.recognizes('999 өрөөнд ямар хичээл орох вэ?'))
        self.assertFalse(self.path.recognizes('513 өрөөнд ямар төлбөр төлөх вэ?'))

    def test_the_first_lesson_of_a_day_and_the_last_of_a_weekday(self):
        text = self.ask('Маргааш хичээл хэдэн цагт эхлэх вэ?')['answer']
        self.assertIn('хамгийн эрт хичээл 08:00-д эхэлнэ', text)
        self.assertIn('2 анги', text)
        self.assertIn('16:25-д дуусна', self.ask('Баасан гарагт сургууль хэдэн цагт тардаг вэ?')['answer'])

    def test_school_open_says_hours_and_the_day_not_a_live_status(self):
        text = self.ask('Одоо сургууль нээлттэй юу?')['answer']
        self.assertIn('08:00–17:00', text)
        self.assertIn('хичээлийн өдөр', text)
        self.assertNotIn('ажлын байр', text)
        sunday = self.ask('Маргааш сургууль нээлттэй юу?', now=datetime(2026, 12, 19, 10, 0))['answer']
        self.assertIn('мэдээлэл алга', sunday)

    def test_the_day_after_the_term_is_answered_not_asked_back(self):
        # 12/26: the first Saturday after the autumn term; three of the desk's own questions.
        after = datetime(2026, 12, 26, 10, 0)
        for query in ('2-р улирлын хуваарь гарсан уу?', 'Хаврын улирлын хичээлийн хуваарь хэзээ гарах вэ?'):
            text = self.ask(query, now=after)['answer']
            self.assertIn('хараахан ирээгүй', text, query)
            self.assertIn('2026-12-25-нд дууссан', text, query)
        for query in ('Дараагийн 7 хоногт хичээл байгаа юу?', 'Ирэх долоо хоногт хичээлтэй юу?'):
            text = self.ask(query, now=after)['answer']
            self.assertIn('12/28', text, query)
            self.assertIn('хуваарьт хичээл алга', text, query)
        for query in ('Өнөөдөр сургууль ажиллаж байгаа юу?', 'Сургууль өнөөдөр ажиллаж байгаа юу?', 'Өнөөдөр сургууль хаалттай юу?'):
            text = self.ask(query, now=after)['answer']
            self.assertIn('бямба', text.casefold(), query)
            self.assertIn('08:00–17:00', text, query)

        # Resting is asked of the calendar, with a yes or a no (review 12/26).
        for query in ('Маргааш амарна уу?', 'Маргааш сургууль амрах уу?'):
            self.assertTrue(self.ask(query, now=datetime(2026, 12, 10, 10, 0))['answer'].startswith('Үгүй'), query)

    def test_weekend_question_about_the_school_names_the_hours(self):
        for query in ('Бямба гарагт сургууль ажилладаг уу?', 'Ням гарагт сургууль ажилладаг уу?'):
            text = self.ask(query)['answer']
            self.assertIn('08:00–17:00', text)
            self.assertIn('Бямба, ням гарагийн ажлын цагийн мэдээлэл алга', text)

    def test_a_calendar_the_tables_lack_says_so_with_the_term_end_and_the_office(self):
        for query in ('Хаврын улирал хэзээ эхлэх вэ?', 'Шинэ жилийн амралт хэзээ вэ?', 'Улирлын шалгалт хэзээ эхлэх вэ?'):
            text = self.ask(query)['answer']
            self.assertIn('бүртгэгдээгүй', text, query)
            self.assertIn('2026-12-25', text, query)
            self.assertIn('Сургалтын алба (4-р давхар, 406 тоот)', text, query)

class BeginsAndEndsTests(unittest.TestCase):
    def test_begins_and_ends_are_one_question(self):
        self.assertEqual(normalize_wording('Энэ улирлын хичээл хэзээ эхэлж, хэзээ дуусах вэ?').casefold(), 'энэ улирлын хичээл хэзээ дуусах вэ?')


if __name__ == '__main__':
    unittest.main()
