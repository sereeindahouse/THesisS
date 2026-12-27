"""Long conversations (2026-12-24): short follow-ups keep the person, class, office, department, room and day the talk is
about. Every name here is made up; the clock is fixed; no model, no server."""
from datetime import date, datetime
import unittest

from dialogue_focus import DialogueFocus
from question_planner import QuestionPlanner
from reception_tables import ClassGroup, Lesson, ReceptionAnswerPath, ReceptionTables, Room, Service, Staff

NOW = datetime(2026, 12, 24, 11, 0)         # a Thursday
CHEMISTRY, COMPUTING = 'Химийн инженерийн тэнхим', 'Компьютерын ухааны тэнхим'


def tables():
    staff = (Staff('А.Сарнай', COMPUTING, '604', role='Компьютерын ухааны тэнхимийн эрхлэгч', email='sarnai@nmct.edu.mn'),
             Staff('Б.Цэцгэн', COMPUTING, '604', role='Компьютерын ухааны тэнхимийн багш', email='tsetsgen.b@nmct.edu.mn'),
             Staff('Д.Цэцгэн', CHEMISTRY, '306', role='Химийн инженерийн тэнхимийн багш', email='tsetsgen.d@nmct.edu.mn'),
             Staff('В.Болорхон', CHEMISTRY, '306', role='Химийн инженерийн тэнхимийн эрхлэгч', email='bolorkhon@nmct.edu.mn'),
             Staff('Г.Зулхан', CHEMISTRY, '306', role='Химийн инженерийн тэнхимийн туслах багш', email='zulkhan@nmct.edu.mn'),
             Staff('Е.Номхон', 'Захиргаа', '508', role='Захирал', email='nomkhon@nmct.edu.mn'),
             Staff('Ж.Уянгат', 'Захиргаа', '508', role='Захирлын туслах', email='uyangat@nmct.edu.mn'),
             Staff('З.Даваа', COMPUTING, '604', role='Компьютерын ухааны тэнхимийн багш', email='davaa.z@nmct.edu.mn'),
             Staff('Л.Номинх', 'Номын сан', '1006', role='Номын санч', email='nominkh@nmct.edu.mn'),
             Staff('К.Гэрэлт', 'Сургалтын алба', '406', role='Сургалтын албаны мэргэжилтэн', email='gerelt@nmct.edu.mn'))
    rooms = (Room(4, '406', 'Сургалтын алба', services=(Service('Сургалтын алба', '08:00–17:00', ''),)),
             Room(10, '1006', 'Номын сан', services=(Service('Номын сан', '08:00–18:00', ''),)),
             Room(5, '508', 'Захирал'), Room(6, '604', 'Багш нарын өрөө', COMPUTING), Room(3, '306', 'Багш нарын өрөө', CHEMISTRY),
             Room(6, '612', 'Лекцийн танхим'), Room(5, '501', 'Химийн лаборатори', CHEMISTRY),
             Room(4, '410', 'Компьютерын лаборатори', COMPUTING))
    classes = (ClassGroup('КУ-2', '612', '2', COMPUTING, 'Б.Цэцгэн'), ClassGroup('ХИ-1', '501', '1', CHEMISTRY, 'Д.Цэцгэн'))
    timetable = (Lesson('thu', '08:00-09:30', 'КУ-2', '612', 'А.Сарнай', 'Алгоритм'),
                 Lesson('thu', '11:10-12:40', 'КУ-2', '410', 'Б.Цэцгэн', 'Програмчлал'),
                 Lesson('fri', '08:00-09:30', 'КУ-2', '612', 'Б.Цэцгэн', 'Програмчлал'),
                 Lesson('fri', '09:35-11:05', 'ХИ-1', '501', 'В.Болорхон', 'Хими'),
                 Lesson('mon', '08:00-09:30', 'КУ-2', '612', 'З.Даваа', 'Математик'))
    return ReceptionTables(rooms, staff, classes, timetable, timetable_complete=True, dataset_label='зохиомол',
                           term_start=date(2026, 9, 7), term_end=date(2026, 12, 25), holidays=(), calendar_bound=True,
                           holidays_reviewed=True, school_hours='08:00–17:00', lunch_break='12:40–13:20')


class Talk:
    """One visitor's conversation, wired as chat_server.answer_question does it, tables only."""

    def __init__(self):
        self.path = ReceptionAnswerPath(tables(), enabled=True, complete=True)
        self.planner = QuestionPlanner(enabled=True, split_compound=True, class_groups=True, staff_names=True,
            given_names={'сарнай': 'А.Сарнай', 'болорхон': 'В.Болорхон', 'зулхан': 'Г.Зулхан', 'номхон': 'Е.Номхон'},
            offices=['Номын сан', 'Сургалтын алба', 'Захирал'], topic_keywords=['имэйл', 'өрөө', 'анги', 'багш'],
            staff=[one.name for one in self.path.tables.staff], class_names=['КУ-2', 'ХИ-1'])
        self.memory = DialogueFocus(self.planner, self.path.tables)
        self.focus = {}

    def say(self, text):
        """The question the message was read as (None: the usual way), and the last reply."""
        read = self.memory.resolve(text, self.focus)
        plan = self.planner.plan(read['question'] if read else text)
        results = [self.path.answer(part['query'], now=NOW) or {} for part in plan['parts']]
        result = dict(results[-1], question_plan=plan if plan['changed'] else None)
        self.focus = self.memory.after(result, self.focus, read, text)
        return read and read['question'], '\n'.join(one.get('answer') or '' for one in results)


class DialogueFocusTests(unittest.TestCase):
    def talk(self, *turns):
        """[(said, part of the expected reply)] in one conversation."""
        talk = Talk()
        for said, expected in turns:
            question, reply = talk.say(said)
            with self.subTest(said=said, read=question):
                self.assertIn(expected, reply)
        return talk

    def test_a_person_stays_the_person(self):
        self.talk(('А.Сарнай багш хаана суудаг вэ?', '604'), ('имэйл нь?', 'sarnai@nmct.edu.mn'),
                  ('тэр ямар хичээл заадаг вэ', 'Алгоритм'), ('маргааш хэзээ завтай вэ', 'А.Сарнай'),
                  ('харин Болорхон багш', 'В.Болорхон'), ('имэйл', 'bolorkhon@nmct.edu.mn'))

    def test_he_after_the_class_teacher_is_the_teacher_not_the_class(self):
        talk = self.talk(('КУ-2 ангийн багш хэн бэ?', 'Б.Цэцгэн'))
        question, reply = talk.say('тэр маргааш хэдэн цагт завтай вэ')
        self.assertIn('Б.Цэцгэн багш маргааш', question)
        self.assertIn('Б.Цэцгэн', reply)
        self.assertIn('604', talk.say('хаана суудаг вэ')[1])
        self.assertIn('КУ-2', talk.say('тэр анги хаана хичээллэдэг вэ')[0])

    def test_the_department_and_its_head(self):
        self.talk(('химийн тэнхимийн эрхлэгч хэн бэ', 'В.Болорхон'), ('түүний өрөө', '306'),
                  ('тэнхимийн багш нар нь', 'Г.Зулхан'), ('харин компьютерийнх', 'А.Сарнай'),
                  ('эрхлэгч нь', 'А.Сарнай'), ('туслах багш нь', ''))

    def test_a_thing_picked_from_a_list(self):
        # «2 дахь нь юу вэ» → «эрхлэгч нь хэн бэ» → «өрөө нь»: the talk is about the picked one (12/26).
        talk = Talk()
        question, talk.focus = talk.memory.item('Химийн инженер')
        self.assertIn(CHEMISTRY, question)
        self.assertIn('В.Болорхон', talk.say('тэнхимийн эрхлэгч нь хэн бэ')[1])
        self.assertIn('306', talk.say('өрөө нь хаана байна')[1])
        self.assertEqual(talk.memory.item('А.Сарнай')[1]['person'], 'А.Сарнай')
        self.assertIsNone(talk.memory.item('Шатрын клуб'))

    def test_the_class_of_a_department(self):
        talk = Talk()
        talk.focus = dict(dept=CHEMISTRY, main='dept', ask='subjects')
        self.assertEqual(talk.say('1р курст нь')[0], 'ХИ-1 ангийн хуваарь ямар вэ?')

    def test_the_assistant_is_the_asked_unit_s(self):
        self.assertIn('Г.Зулхан', self.talk(('В.Болорхон багш гэж хэн бэ?', 'В.Болорхон')).say('туслах багш нь хэн бэ')[1])
        self.assertIn('Ж.Уянгат', self.talk(('Е.Номхон гэж хэн бэ?', 'Захирал')).say('туслах нь')[1])

    def test_the_answer_to_the_chats_own_question(self):
        talk = Talk()
        talk.focus = {'ask': 'email', 'relation': 'head'}       # «Аль тэнхимийн …?»
        self.assertIn('sarnai@nmct.edu.mn', talk.say('компьютерийнх')[1])

    def test_day_and_lesson_follow_the_class(self):
        self.talk(('КУ-2 маргааш', '08:00-09:30'), ('харин өнөөдөр', 'Алгоритм'), ('2-р цаг', 'Програмчлал'),
                  ('маргааш бол', '08:00-09:30'), ('харин хи-1', 'ХИ-1'))

    def test_one_of_two_people_with_the_same_name(self):
        talk = Talk()
        talk.focus = {'main': 'choice', 'people': ['Б.Цэцгэн', 'Д.Цэцгэн'], 'ask': 'email'}
        self.assertIn('tsetsgen.d@nmct.edu.mn', talk.say('химийнх нь')[1])
        talk.focus = {'main': 'choice', 'people': ['Б.Цэцгэн', 'Д.Цэцгэн'], 'ask': 'email'}
        self.assertIn('tsetsgen.b@nmct.edu.mn', talk.say('эхнийх нь')[1])

    def test_the_class_s_lessons_after_its_teacher(self):
        self.talk(('КУ-2 ангийн багш хэн бэ?', 'Б.Цэцгэн'), ('түүнтэй яаж уулзах вэ', '604'),
                  ('маргааш хичээл хэдэн цагт эхлэх вэ', 'КУ-2 анги маргааш'), ('тэр маргааш хичээлтэй юу', 'Б.Цэцгэн'))

    def test_a_post_alone_and_two_people_together(self):
        self.talk(('номын санч', 'Л.Номинх'))
        self.talk(('А.Сарнай багш хаана суудаг вэ?', '604'), ('харин Болорхон', '306'), ('хоёулаа нэг өрөөнд үү', 'А.Сарнай'))

    def test_an_office_and_the_people_in_it(self):
        self.talk(('Сургалтын алба хаана байдаг вэ?', '406'), ('хэдэн цаг хүртэл', '08:00–17:00'),
                  ('тэнд хэн ажилладаг вэ', 'К.Гэрэлт'), ('харин номын сан', 'Л.Номинх'))

    def test_a_name_that_is_also_a_day(self):
        talk = Talk()
        self.assertIn('З.Даваа', talk.say('Даваа багш хаана суудаг вэ')[1])
        talk = self.talk(('А.Сарнай багш хаана суудаг вэ?', '604'))
        self.assertIn('даваа гарагт', talk.say('даваад')[0])

    def test_words_it_does_not_know_go_the_usual_way(self):
        focus = {'main': 'person', 'person': 'А.Сарнай', 'ask': 'where'}
        memory = Talk().memory
        for said in ('элсэлтийн шалгалт хэзээ вэ', 'дотуур байр байдаг уу', 'баярлалаа', 'сайн байна уу', 'тэр', 'хэнд хандах вэ',
                     'түүний гэрийн утас', 'миний дүн хэд вэ', 'олимпиад хэзээ болох вэ', ''):
            with self.subTest(said=said):
                self.assertIsNone(memory.resolve(said, focus))

    def test_without_a_conversation_a_short_word_stays_as_typed(self):
        memory = Talk().memory
        for said in ('имэйл нь', 'маргааш', 'тэр хаана байгаа вэ', 'эхнийх нь', 'багш нь хэн бэ'):
            with self.subTest(said=said):
                self.assertIsNone(memory.resolve(said, {}))

    def test_only_names_from_the_tables_are_taken_from_the_page(self):
        checked = Talk().memory.checked
        self.assertEqual(checked({'main': 'person', 'person': 'Х.Байхгүй', 'ask': 'email', 'day': 'хэзээ ч', 'x': 1}), {'ask': 'email'})
        self.assertEqual(checked({'main': 'person', 'person': 'А.Сарнай', 'people': ['Х.Байхгүй', 'Б.Цэцгэн', 3], 'nth': True}),
                         {'main': 'person', 'person': 'А.Сарнай', 'people': ['Б.Цэцгэн']})
        for bad in (None, 'А.Сарнай', ['А.Сарнай'], 5):
            self.assertEqual(checked(bad), {})

    def test_an_answer_about_something_else_ends_the_subject(self):
        memory, focus = Talk().memory, {'main': 'person', 'person': 'А.Сарнай', 'ask': 'where'}
        # Only «тэр багш» may still reach back to the person (12/25); no subject carries on by itself.
        self.assertEqual(memory.after({'answer': 'Элсэлтийн бүртгэл 8-р сард.', 'route': 'A'}, focus, None, 'элсэлт хэзээ вэ'),
                         {'recent': ['А.Сарнай']})
        # Nothing found: the talk is still about that person.
        self.assertEqual(memory.after({'answer': None, 'route': 'C'}, focus, None, 'ямар машинтай вэ'), focus)

    def test_the_lesson_just_asked(self):
        self.talk(('КУ-2 ангийн өнөөдрийн хичээл', 'Алгоритм'), ('маргааш бол', 'Програмчлал'), ('анхны хичээл нь хаана ордог вэ', '1-р цагт'),
                  ('хаана орох вэ', '612'), ('хэн заадаг вэ', 'Б.Цэцгэн'), ('түүний имэйл', 'tsetsgen.b@nmct.edu.mn'))

    def test_the_day_in_its_genitive(self):
        self.talk(('КУ-2 анги хаана хичээллэдэг вэ?', '612'), ('өнөөдрийн хичээл', 'Алгоритм'), ('маргаашийнх нь', 'Програмчлал'))

    def test_everyday_ways_to_go_on(self):
        memory = Talk().memory
        for focus, said, question in (
                ({'main': 'room', 'room': '306'}, 'одоо сул уу', '306 тоот одоо сул уу?'),
                ({'main': 'dept', 'dept': CHEMISTRY}, 'төлбөр нь хэд вэ', 'Сургалтын төлбөр хэд вэ?'),
                ({'main': 'person', 'person': 'К.Гэрэлт'}, 'тэр албаны утас', 'Сургалтын албаны утас хэд вэ?'),
                ({'main': 'person', 'person': 'А.Сарнай'}, 'маргааш ирэх үү', 'А.Сарнай багш маргааш хэзээ завтай вэ?'),
                ({'main': 'person', 'person': 'А.Сарнай'}, 'өрөөг нь хэлээч', 'А.Сарнай багшийн өрөө хаана вэ?'),
                ({'main': 'person', 'person': 'Б.Цэцгэн'}, 'тэдний эрхлэгч хэн бэ', 'А.Сарнай багш гэж хэн бэ?'),
                ({'main': 'office', 'office': 'Номын сан'}, 'хэдэн цагаас ажиллах вэ', 'Номын сан хэдэн цагт ажилладаг вэ?'),
                ({'main': 'room', 'room': '306', 'people': ['Д.Цэцгэн', 'В.Болорхон']}, 'тэр хүмүүсийн имэйл',
                 'Д.Цэцгэн багшийн имэйл юу вэ? В.Болорхон багшийн имэйл юу вэ?'),
                ({'main': 'group', 'group': 'КУ-2', 'ask': 'schedule', 'day': 'маргааш'}, 'хамгийн сүүлийнх нь хэдэд дуусах вэ',
                 'КУ-2 анги маргааш ямар хичээлтэй вэ?'),
                ({'main': 'person', 'person': 'А.Сарнай'}, 'өнөөдөр хэд хүртэл байх вэ', 'А.Сарнай багш өнөөдөр хэзээ завтай вэ?'),
                ({'main': 'group', 'group': 'ХИ-1', 'ask': 'schedule', 'day': 'маргааш'}, 'КУ-2 яах вэ', 'КУ-2 анги маргааш ямар хичээлтэй вэ?'),
                ({'main': 'group', 'group': 'КУ-2', 'ask': 'nth', 'nth': 2, 'subject': 'Програмчлал'}, 'багш нь хэн бэ', 'КУ-2 ангийн Програмчлал хэзээ ордог вэ?'),
                ({'main': 'group', 'group': 'КУ-2', 'ask': 'nth', 'nth': 2, 'subject': 'Програмчлал'}, 'ангийн багш нь хэн бэ', 'КУ-2 ангийн багш хэн бэ?')):
            with self.subTest(said=said):
                self.assertEqual((memory.resolve(said, focus) or {}).get('question'), question)

    def test_that_person_after_an_office_is_nobody_named_before_it(self):
        # 12/27: «тэр хүний имэйл» after the training office gave a teacher the talk had named earlier.
        talk = Talk()
        for said in ('А.Сарнай багш хаана суудаг вэ', 'сургалтын албаны хүнтэй хэзээ уулзах вэ'):
            talk.say(said)
        self.assertNotEqual(talk.focus.get('person'), 'А.Сарнай')
        self.assertNotIn('sarnai@', talk.say('тэр хүний имэйл')[1])
        self.talk(('А.Сарнай багш хаана суудаг вэ', '604'), ('номын сан хэдэн цагт ажилладаг вэ', '08:00–18:00'), ('хэн байдаг вэ', 'Л.Номинх'))

    def test_the_teacher_of_the_lesson_just_asked(self):
        # 12/27: «эхний цаг нь ямар багш» → «тэр багш хаана суудаг вэ» named another teacher.
        self.talk(('КУ-2 ангийн даваа гарагийн хуваарь', 'Математик'), ('эхний цаг нь ямар багш', 'З.Даваа'),
                  ('тэр багш хаана суудаг вэ', 'З.Даваа — ажлын өрөө: 604'), ('имэйл нь', 'davaa.z@nmct.edu.mn'),
                  ('ангийн удирдсан багш хэн бэ', 'Б.Цэцгэн'), ('тэр багшийн имэйл', 'tsetsgen.b@nmct.edu.mn'))

    def test_many_named_and_one_meant_is_asked_back(self):
        memory = Talk().memory
        focus = {'people': ['А.Сарнай', 'Б.Цэцгэн', 'Д.Цэцгэн', 'Г.Зулхан'], 'recent': ['Е.Номхон']}
        self.assertIsNone(memory.resolve('тэр багш хаана суудаг вэ', focus))
        self.assertEqual(memory.which_one('тэр багш хаана суудаг вэ', focus), (focus['people'], 'where'))
        self.assertEqual(memory.resolve('Зулхан', dict(focus, ask='where'))['question'], 'Г.Зулхан багшийн өрөө хаана вэ?')
        self.assertIsNone(memory.which_one('тэр багш хаана суудаг вэ', dict(focus, people=focus['people'][:2])))
        self.assertIsNone(memory.which_one('номын сан хаана вэ', focus))

    def test_a_name_that_is_also_a_word(self):
        from dataclasses import replace
        made = tables()
        path = ReceptionAnswerPath(replace(made, staff=made.staff + (Staff('Ё.Түвшин', COMPUTING, '604', role='Компьютерын ухааны тэнхимийн багш'),)), enabled=True, complete=True)
        memory = DialogueFocus(Talk().planner, path.tables)
        for said in ('япон хэлний ямар түвшин хэрэгтэй вэ', 'N3 түвшин хэрэгтэй юу'):
            with self.subTest(said=said):
                self.assertNotIn('people', memory._read(said))
        for said in ('Түвшин багш хаана суудаг вэ', 'Түвшин хаана суудаг вэ'):
            with self.subTest(said=said):
                self.assertEqual(memory._read(said)['people'], [['Ё.Түвшин']])

    def test_two_heads_named_one_after_the_other(self):
        talk = self.talk(('химийн тэнхимийн эрхлэгч хэн бэ', 'В.Болорхон'), ('компьютерийн эрхлэгч нь хэн', 'А.Сарнай'))
        rooms = talk.say('аан тэгвэл хоёулангийнх нь өрөөг хэлээч')[1]
        self.assertIn('306', rooms)
        self.assertIn('604', rooms)

    def test_several_teachers_of_one_lesson_are_not_the_class_teacher(self):
        memory = Talk().memory
        focus = {'main': 'group', 'group': 'КУ-2', 'ask': 'taught_by', 'people': ['А.Сарнай', 'В.Болорхон']}
        self.assertEqual(memory.resolve('түүний имэйл', focus)['question'], 'А.Сарнай багшийн имэйл юу вэ? В.Болорхон багшийн имэйл юу вэ?')
        many = dict(focus, people=['А.Сарнай', 'В.Болорхон', 'З.Даваа', 'Г.Зулхан'])
        self.assertIsNone(memory.resolve('түүний имэйл', many))

    def test_an_offices_days_and_people(self):
        memory = Talk().memory
        library = {'main': 'office', 'office': 'Номын сан'}
        for said, question in (('бямба гарагт ажилладаг уу', 'Номын сан бямба гарагт ажилладаг уу?'), ('маргааш ажилладаг уу', 'Номын сан маргааш ажилладаг уу?'),
                               ('имэйл нь', 'Номын сангийн имэйл юу вэ?'), ('тэнд хэнтэй уулзах вэ', 'Номын санд хэн ажилладаг вэ?')):
            with self.subTest(said=said):
                self.assertEqual(memory.resolve(said, library)['question'], question)

    def test_a_department_the_staff_added_and_broken_slots(self):
        from dataclasses import replace
        mining = 'Уул уурхайн тэнхим'
        made = tables()
        made = replace(made, staff=made.staff + (Staff('М.Тэмүүлэнх', mining, '306', role=mining + 'ийн багш', email='temuulenkh@nmct.edu.mn'),))
        memory = DialogueFocus(Talk().planner, made)
        focus = {'main': 'person', 'person': 'М.Тэмүүлэнх'}
        self.assertEqual(memory.resolve('тэр тэнхимд хэдэн багш байдаг вэ', focus)['question'], mining + 'ийн багш нар хэн бэ?')
        for broken in ({'main': []}, {'main': {}}, {'topic': []}, {'relation': {}}, {'ask': []}):       # a hand-made request, never a crash
            with self.subTest(broken=broken):
                self.assertEqual(memory.checked(broken), {})

    def test_one_person_there_and_whose_day(self):
        memory = Talk().memory
        office = {'main': 'office', 'office': 'Сургалтын алба'}
        read = memory.resolve('хэн нь мэргэжилтэн бэ', office)
        self.assertEqual((read['question'], read['focus']['main']), ('К.Гэрэлт багш гэж хэн бэ?', 'person'))
        self.assertEqual(memory.resolve('мэргэжилтэн нь хэн бэ', office)['question'], 'К.Гэрэлт багш гэж хэн бэ?')
        teacher = {'main': 'person', 'person': 'Б.Цэцгэн', 'group': 'КУ-2', 'ask': 'schedule', 'day': 'өнөөдөр'}
        self.assertEqual(memory.resolve('хэдэд дуусах вэ', teacher)['question'], 'Б.Цэцгэн багш өнөөдөр хэзээ завтай вэ?')
        self.assertEqual(memory.resolve('хэдэд дуусах вэ', dict(teacher, ask='who'))['question'], 'КУ-2 анги өнөөдөр ямар хичээлтэй вэ?')
        self.assertEqual(memory.resolve('тэр эрхлэгч үү', {'main': 'person', 'person': 'Б.Цэцгэн'})['question'], 'Б.Цэцгэн багш гэж хэн бэ?')
        self.assertEqual(memory.resolve('цаг', {'main': 'room', 'room': '406'})['question'], 'Сургалтын алба хэдэн цагт ажилладаг вэ?')

    def test_an_office_named_alone_keeps_its_own_answer(self):
        memory = Talk().memory
        talking = {'main': 'person', 'person': 'А.Сарнай', 'ask': 'who'}
        self.assertIsNone(memory.resolve('Номын сантай юу', {}))      # the library's own description, not a table row
        self.assertTrue(memory.resolve('тэнд номын сан байдаг уу', talking)['alone'])

    def test_the_next_lesson_after_the_last_one(self):
        reply = ReceptionAnswerPath(tables(), enabled=True, complete=True).answer('КУ-2 анги одоо хаана хичээлтэй вэ?', now=NOW.replace(hour=15))
        self.assertIn('Дараагийн хичээл: баасан гараг (12/25) 08:00-09:30 Програмчлал (612 тоот)', reply['answer'])

    def test_a_lesson_with_a_number_or_no_teacher(self):
        from dataclasses import replace
        made = tables()
        extra = (Lesson('mon', '09:35-11:05', 'КУ-2', '612', 'А.Сарнай', 'Физик 1'), Lesson('mon', '11:10-12:40', 'КУ-2', '612', '', 'Үндэсний бичиг'),
                 Lesson('mon', '13:20-14:50', 'КУ-2', '612', 'А.Сарнай', 'Монгол хэл, Уран зохиол'), Lesson('mon', '14:55-16:25', 'КУ-2', '612', 'А.Сарнай', 'Физик 2'))
        path = ReceptionAnswerPath(replace(made, timetable=made.timetable + extra), enabled=True, complete=True)
        for asked, subject, other in (('Физик 1', 'Физик 1', 'Физик 2'), ('физик 2 хичээл', 'Физик 2', 'Физик 1'), ('Үндэсний бичиг', 'Үндэсний бичиг', 'Физик'),
                                      ('Монгол хэл, Уран зохиол', 'Монгол хэл, Уран зохиол', 'Физик')):
            with self.subTest(asked=asked):
                reply = path.answer(f'КУ-2 ангийн {asked} хэзээ ордог вэ?', now=NOW)
                self.assertEqual(reply['reason_code'], 'reception_class_subject')
                self.assertIn(subject, reply['answer'])
                self.assertNotIn(other, reply['answer'])
        for asked in ('КУ-2 ангид Физик 1 хичээлийг хэн заадаг вэ?', 'маргааш КУ-2 физик 1 ордог уу', 'КУ-2 анги физик ордог уу', 'КУ-2 ангийн физик хаана ордог вэ',
                      'КУ-2 алгоритм хэзээ вэ', 'КУ-2 физикийн багш хэн бэ', 'КУ-2 физик 1-ийг хэн заадаг вэ'):
            with self.subTest(asked=asked):
                self.assertEqual(path.answer(asked, now=NOW)['reason_code'], 'reception_class_subject')
        planner = QuestionPlanner(enabled=True, class_groups=True, class_names=['КУ-2'], class_lesson=path._class_subject)
        self.assertEqual(planner.plan('ку2 физик хаана ордог вэ')['parts'][0]['query'], 'КУ-2 физик хаана ордог вэ')
        self.assertNotIn('ангийн багш хэн', planner.plan('КУ-2 физикийн багш хэн бэ')['parts'][0]['query'])
        for asked in ('КУ-2 ангийн багш хэн бэ?', 'КУ-2 анги хаана байдаг вэ?', 'КУ-2 анги өнөөдөр хичээлтэй юу?', 'КУ-2 ангийн биологи хаана ордог вэ'):
            with self.subTest(asked=asked):
                self.assertNotEqual((path.answer(asked, now=NOW) or {}).get('reason_code'), 'reception_class_subject')

    def test_what_is_over_is_said(self):
        path = ReceptionAnswerPath(tables(), enabled=True, complete=True)
        late = NOW.replace(hour=16, minute=30)
        self.assertIn('өнөөдрийн сүүлийн хичээл 12:40-д дууссан', path.answer('Б.Цэцгэн багш өнөөдөр хэзээ завтай вэ?', now=late)['answer'])
        self.assertIn('Өнөөдрийн хичээл дууссан', path.answer('410 тоот одоо сул уу?', now=late)['answer'])
        self.assertRegex(path.answer('КУ-2 анги хаана хичээллэдэг вэ?', now=NOW)['answer'], r'612 тоот \(6-р давхар\) өрөөнд')

    def test_a_teachers_week(self):
        reply = ReceptionAnswerPath(tables(), enabled=True, complete=True).answer('Б.Цэцгэн багшийн хуваарь ямар вэ?', now=NOW)
        self.assertEqual(reply['reason_code'], 'reception_teacher_week')
        self.assertIn('Пүрэв: 11:10-12:40 КУ-2 Програмчлал (410 тоот)', reply['answer'])
        self.assertIn('Баасан: 08:00-09:30 КУ-2', reply['answer'])


if __name__ == '__main__':
    unittest.main()
