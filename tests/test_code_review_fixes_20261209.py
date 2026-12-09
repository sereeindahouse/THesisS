"""The 12/09 code review (papers/77-code-review-20261209.md): one test per finding fixed outside its own test file.

FAKE records only: invented names (test_complete_answers fixture), synthetic numbers, no real school data, no model,
no network.
"""
from datetime import datetime
import os
from pathlib import Path
import tempfile
import time
import unittest

from answer_contract import private_spoken_text, spoken_text
from answer_presentation import present
from latin_query import to_cyrillic
from privacy_filter import HIDDEN
from question_router import credential_value_request, personal_identifier_request
from reception_tables import _TT_DAY, _floor_number, teacher_time_parts
from test_complete_answers import calendar_path, planner, path as fixture_path

WEDNESDAY_AFTERNOON = datetime(2026, 11, 25, 16, 0)     # З.Наран teaches Wed 09:35–11:05 and Fri 13:30–15:00


def ask(question, now):
    asked = planner().plan(question)['parts'][0]['query']
    return calendar_path().answer(asked, now=now)


class SpeechHidesMobilesFirstTests(unittest.TestCase):
    """#2: «Сонсох» turned «99001122» into «ес ес …» before the filter, which then found no number."""

    def test_the_mobile_is_hidden_before_it_becomes_words(self):
        result = dict(answer='Тэнхимийн эрхлэгч. Утас 99001122.', answer_kind='official_website_snapshot', citations=[])
        self.assertIn('ес ес', spoken_text(result))                  # the hazard: the speech form has no digits
        spoken = private_spoken_text(result)
        self.assertIn(HIDDEN, spoken)
        self.assertNotIn('ес ес', spoken)
        self.assertEqual(result['answer'], 'Тэнхимийн эрхлэгч. Утас 99001122.')     # the input is not changed


class TrailingCommaTests(unittest.TestCase):
    """#3: «…вэ?,» left an empty piece and the planner raised IndexError (the connection dropped)."""

    def test_a_comma_after_the_question_mark(self):
        made = planner()
        for asked, expected in (('Зохиомол алба хаана байдаг вэ?,', 'Зохиомол алба хаана байдаг вэ?'),
                                ('Зохиомол алба хаана байдаг вэ?;', 'Зохиомол алба хаана байдаг вэ?'), (',', ','),
                                ('?,', '?')):
            with self.subTest(asked=asked):
                self.assertEqual([part['query'] for part in made.plan(asked)['parts']], [expected])
        two = made.plan('Зохиомол алба хаана байдаг вэ?, З.Наран багш хэн бэ?')
        self.assertTrue(two['compound'])
        self.assertEqual(len(two['parts']), 2)


class CommaOfficeTests(unittest.TestCase):
    """#4: «Номын сан, сургалтын албаны өрөө хэддүгээр давхарт…» found no room and «None | dict» raised TypeError."""

    def test_offices_listed_with_a_comma_are_asked_one_by_one(self):
        from question_planner import QuestionPlanner
        made = QuestionPlanner(enabled=True, split_compound=True, offices=['Номын сан', 'Зохиомол алба',
                                                                           'Дотоод хяналт, чанарын алба'])
        parts = [part['query'] for part in made.plan('Номын сан, зохиомол албаны өрөө хэддүгээр давхарт байдаг вэ?')['parts']]
        self.assertEqual(parts, ['Номын сан хэддүгээр давхарт байдаг вэ?', 'Зохиомол алба хэддүгээр давхарт байдаг вэ?'])
        # One office whose own name holds a comma stays one question.
        self.assertFalse(made.plan('Дотоод хяналт, чанарын албаны өрөө хэддүгээр давхарт байдаг вэ?')['compound'])
        # A second sentence that names its own office does not take the first one's (it was «Номын сан Зохиомол алба …»).
        parts = [part['query'] for part in made.plan('Номын сан хаана байдаг вэ? Зохиомол алба хаана байдаг вэ?')['parts']]
        self.assertEqual(parts, ['Номын сан хаана байдаг вэ?', 'Зохиомол алба хаана байдаг вэ?'])

    def test_no_error_and_no_claim(self):
        made = fixture_path()
        for question in ('Номын сан, зохиомол албаны өрөө хэддүгээр давхарт байдаг вэ?', 'Хаалга, шат өрөө хэддүгээр давхарт вэ?'):
            with self.subTest(question=question):
                result = made.answer(question, now=WEDNESDAY_AFTERNOON)
                self.assertTrue(result is None or isinstance(result, dict))


class PartOfDayTests(unittest.TestCase):
    """#5: «орой 8 цагт» was read 08:00 and «өглөө 7 цагт» 19:00."""

    def test_the_said_part_of_the_day_decides(self):
        self.assertEqual(teacher_time_parts('орой 8 цагт хичээлтэй юу'), (None, 20 * 60, False))
        self.assertEqual(teacher_time_parts('оройн 7 цагт завтай юу'), (None, 19 * 60, True))
        self.assertEqual(teacher_time_parts('өглөө 7 цагт завтай юу'), (None, 7 * 60, True))
        self.assertEqual(teacher_time_parts('өглөөний 9 цагт хичээлтэй юу'), (None, 9 * 60, False))
        self.assertEqual(teacher_time_parts('үдээс хойш 3 цагт завтай юу'), (None, 15 * 60, True))
        # Without one, «2 цагт» at a school is still the afternoon and «10 цагт» the morning.
        self.assertEqual(teacher_time_parts('2 цагт завтай юу'), (None, 14 * 60, True))
        self.assertEqual(teacher_time_parts('маргааш 10 цагт хичээлтэй юу'), ('маргааш', 600, False))

    def test_teacher_and_office_answers(self):
        evening = ask('З.Наран багш маргааш орой 8 цагт хичээлтэй юу', datetime(2026, 11, 24, 9, 0))['answer']
        self.assertIn('20:00-д', evening)
        office = calendar_path().answer('Зохиомол алба орой 8 цагт ажиллах уу', now=datetime(2026, 11, 24, 9, 0))
        self.assertEqual(office['reason_code'], 'reception_office_at')
        self.assertIn('20:00 нь албаны ажлын цагаас (08:00–17:00) гадуур', office['answer'])


class DayWithCaseEndingTests(unittest.TestCase):
    """#6: «пүрэвт», «баасанд» dropped the day and today was answered."""

    def test_the_day_is_read(self):
        self.assertEqual(teacher_time_parts('пүрэвт завтай юу'), ('пүрэв', None, True))
        self.assertEqual(teacher_time_parts('баасанд 2 цагт хичээлтэй юу'), ('баасан', 14 * 60, False))
        for name in ('бямбасүрэн', 'баасанжав', 'пүрэвдорж', 'даваасүрэн'):
            self.assertIsNone(_TT_DAY.search(name), name)
        friday = ask('З.Наран багш баасанд 2 цагт хичээлтэй юу', datetime(2026, 11, 25, 8, 30))['answer']
        self.assertTrue(friday.startswith('З.Наран — нөгөөдөр (баасан, 11/27) 14:00-д хуваариар хичээлтэй'), friday)
        office = calendar_path().answer('Зохиомол алба баасанд ажиллах уу', now=datetime(2026, 11, 25, 8, 30))
        self.assertEqual(office['reason_code'], 'reception_office_at')
        self.assertIn('баасан, 11/27', office['answer'])


class SameWeekdayTests(unittest.TestCase):
    """#14: «лхагва гарагт 9 цагт» asked on a Wednesday afternoon was today for a teacher, next Wednesday for an office."""

    def test_teacher_and_office_get_the_same_date(self):
        teacher = ask('З.Наран багш лхагва гарагт 9 цагт завтай юу', WEDNESDAY_AFTERNOON)['answer']
        office = calendar_path().answer('Зохиомол алба лхагва гарагт 9 цагт ажиллах уу', now=WEDNESDAY_AFTERNOON)['answer']
        self.assertIn('12/02', teacher)
        self.assertNotIn('энэ цаг өнгөрсөн', teacher)
        self.assertIn('12/02', office)
        # «өнөөдөр 9 цагт» still means today, and says the hour has passed.
        today = ask('З.Наран багш өнөөдөр 9 цагт завтай юу', WEDNESDAY_AFTERNOON)['answer']
        self.assertIn('11/25', today)
        self.assertIn('энэ цаг өнгөрсөн', today)
        # The hour still ahead today: today.
        later = ask('З.Наран багш лхагва гарагт 10 цагт хичээлтэй юу', datetime(2026, 11, 25, 8, 30))['answer']
        self.assertIn('11/25', later)


class FloorWordTests(unittest.TestCase):
    """#15: «Эхний давхарт юу байдаг вэ?» was «бүртгэгдээгүй»."""

    def test_floor_words(self):
        for word, floor in (('эхний', 1), ('гуравдахь', 3), ('дөрөвдэх', 4), ('хоёрдугаар', 2), ('2-р', 2), ('хонгил', -1)):
            self.assertEqual(_floor_number(word), floor, word)
        self.assertIsNone(_floor_number('доод'))
        answer = fixture_path().answer('Дөрөвдэх давхарт юу байдаг вэ?')
        self.assertEqual(answer['reason_code'], 'reception_floor_rooms')
        self.assertIn('406', answer['answer'])


class SharedReadingTests(unittest.TestCase):
    """#10: the last question read was kept on the object; another thread could store its own between the check and the
    return, and a question got the other question's office or hour."""

    def test_the_kept_reading_is_read_once(self):
        made = calendar_path()
        question = 'Зохиомол алба маргааш 10 цагт ажиллах уу'
        mine = made._office_at(question)
        self.assertIsNotNone(mine)
        key = (question, id(made.tables))

        class SwitchedAfterTheCheck(tuple):
            """The other thread stores its reading right after this one's key was compared."""
            def __getitem__(self, index):
                value = tuple.__getitem__(self, index)
                if index == 0:
                    made._office_read = (('other question', id(made.tables)), 'the other reading')
                return value
        made._office_read = SwitchedAfterTheCheck((key, mine))
        self.assertEqual(made._office_at(question), mine)
        made._post_read = SwitchedAfterTheCheck(((question, id(made.tables)), 'my post reading'))
        self.assertEqual(made.post_question(question), 'my post reading')


class UnderstoodNoticeTests(unittest.TestCase):
    """#11: «Таны асуултыг «…» гэж ойлгож хариуллаа.» was moved out of sight by present()."""

    def test_the_notice_stays_and_other_notes_still_go(self):
        notice = 'Таны асуултыг «Хоолны газар байдаг уу?» гэж ойлгож хариуллаа.'
        kept = present(dict(answer='Тийм.', message=notice, answer_kind='official_website_stored_answer',
                            query='Хоолны газар байгаа юу'))
        self.assertEqual(kept['message'], notice)
        hidden = present(dict(answer='Тийм.', message='Хамгаалалтын тайлбар.', answer_kind='official_website_stored_answer',
                              query='Хоолны газар байгаа юу'))
        self.assertEqual(hidden['message'], '')
        self.assertEqual(hidden['audit_message'], 'Хамгаалалтын тайлбар.')


class LatinPrivateWordsTests(unittest.TestCase):
    """#13: «nuuts ug», «register», «utas» were read so that the refusals did not see them."""

    def test_the_refusals_see_the_latin_questions(self):
        vocabulary = {'уг': 50, 'үг': 2, 'нөөц': 40, 'нууц': 3}       # the school's texts prefer the other spellings
        self.assertEqual(to_cyrillic('nuuts ug hed ve', vocabulary), 'нууц үг хэд вэ')
        self.assertTrue(credential_value_request(to_cyrillic('wifi nuuts ug yu ve', vocabulary)))
        self.assertTrue(personal_identifier_request(to_cyrillic('bagshiin registeriin dugaar hed ve', vocabulary)))
        self.assertTrue(personal_identifier_request(to_cyrillic('bagshiin gar utasnii dugaar hed ve', vocabulary)))
        # An English sentence is still not read as Mongolian.
        self.assertIsNone(to_cyrillic('how to register online'))
        self.assertIsNone(to_cyrillic('register online'))


class StaleVoiceSessionTests(unittest.TestCase):
    """#9: recordings and raw transcripts of earlier runs stayed in their session folders for good."""

    def test_old_sessions_go_new_and_foreign_folders_stay(self):
        import voice_runtime
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory) / 'runtime' / 'voice-demo'
            old, recent, foreign, mixed = (parent / ('a' * 32), parent / ('b' * 32), parent / 'notes', parent / ('c' * 32))
            for folder in (old, recent, foreign, mixed):
                folder.mkdir(parents=True)
            (old / 'x.audio').write_bytes(b'old voice')
            (old / 'x.json').write_text('{}', encoding='utf-8')
            (recent / 'y.audio').write_bytes(b'recent voice')
            (foreign / 'keep.txt').write_text('mine', encoding='utf-8')
            (mixed / 'z.audio').write_bytes(b'old voice')
            (mixed / 'other.txt').write_text('not a session file', encoding='utf-8')
            hours_ago = time.time() - 3 * 3600
            for path in (old, old / 'x.audio', old / 'x.json', mixed, mixed / 'z.audio', mixed / 'other.txt',
                         foreign, foreign / 'keep.txt'):
                os.utime(path, (hours_ago, hours_ago))
            runtime = voice_runtime.VoiceRuntime(directory)
            self.assertFalse(old.exists())
            self.assertTrue(recent.exists())
            self.assertTrue((foreign / 'keep.txt').exists())
            self.assertTrue((mixed / 'other.txt').exists())
            # A later sweep removes the recent one once it is old, never the running session's own folder.
            saved = runtime._save(b'question', 'audio/wav', dict(kind='stt', text='асуулт'))
            later = time.time() + 2 * 3600
            removed = runtime._sweep_stale_sessions(now=later)
            self.assertIn('b' * 32, removed)
            self.assertTrue((runtime._session / (saved['id'] + '.audio')).exists())


if __name__ == '__main__':
    unittest.main()
