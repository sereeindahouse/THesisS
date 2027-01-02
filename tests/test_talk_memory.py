"""What the chat remembers of its own answers (2026-12-26): «харуул», «2 дахь нь», «тийм үү» and short follow-ups."""
import unittest

from talk_memory import _held, _keys, Act, Entry, Talk, TalkMemory, act_of, asks_if_possible, it_is_possible, same_text
from website_sections import Section, SectionIndex

LIST = ('Элсэлтэд бүрдүүлэх зүйл:\n• Цээж зураг — сүүлийн 6 сарын дотор авхуулсан.\n• Эссэ — бичгийн шалгалтын өдөр биечлэн авчирна.\n'
        '• Бүртгэлийн хураамж: 30,000 төгрөг.')
PAGE = dict(url='https://example.test/scholarship', title='Тэтгэлэг', label='', version=1, retrieved_at='2026-12-01')
RULE = 'https://example.test/rule.png'
SECTIONS = [
    Section(**PAGE, heading='Сарнай тэтгэлэг', text='Сарнай тэтгэлэг нь 2 оюутанд олгоно.\nГолч дүн 3.2-оос дээш байх шаардлагатай.\n'
         'Материалыг 2026 оны 9-р сарын 8-ныг дуустал хүлээн авна.'),
    Section(**PAGE, heading='Цацаг тэтгэлэг', text='Цацаг компани жил бүр нэг оюутанд тэтгэлэг олгож, дадлагад урьдаг уламжлалтай.')]
CHAPTERS = [Section(url=RULE, title='Жишээ журам', label='', version=1, retrieved_at='2026-12-01', heading=heading, text=text)
            for heading, text in (('Нэг. Ерөнхий зүйл', 'Энэ журмын зорилго нь үйл ажиллагааг зохицуулахад оршино.'),
                                  ('Хоёр. Эссэ', 'Эссэ 500 үгтэй байна. Эссэг цаасан дээр хэвлэж ирүүлнэ.'),
                                  ('Гурав. Ярилцлага', 'Ярилцлага 15 минут үргэлжилнэ.'))]


def talk(*entries, faqs=None, documents=()):
    index = SectionIndex(SECTIONS + list(documents))
    memory = TalkMemory()
    ids = [memory.keep(entry) for entry in entries]
    return Talk(memory.talk(ids), list(index.sections) + list(index.documents), faqs)


def entry(asked, text='', url=None, **more):
    return Entry(asked=asked, read=asked, text=text, citations=[dict(source_url_or_filename=url, title='Жишээ')] if url else [], **more)


class ReadingTests(unittest.TestCase):
    def test_a_message_about_the_answer(self):
        for said, kind in (('гүйээ надад харуул', 'more'), ('бүтнээр нь', 'more'), ('цааш нь', 'more'), ('гүйцээгээд харуулаач', 'more'),
                           ('дахиад хэлээч', 'again'), ('богиноор хэлээч', 'short'), ('тийм үү', 'sure'), ('хаанаас авсан юм', 'source'),
                           ('яагаад', 'why'), ('юу гэсэн үг вэ', 'meaning'), ('өөр юу байна', 'other'), ('дараа нь яах вэ', 'then'),
                           ('эхнийх рүү нь буцъя', 'back')):
            with self.subTest(said=said):
                self.assertEqual(getattr(act_of(said), 'kind', None), kind)
        self.assertEqual(act_of('2 дахь нь юу вэ'), Act('nth', 2))
        self.assertEqual(act_of('буруу байна журам харуул').rest, 'журам харуул')

    def test_short_when_a_reason_is_said_first(self):
        for said in ('ингэж урт бичвэл ойлгохгүй байна товчхон', 'дэндүү урт байна богиноор'):
            with self.subTest(said=said):
                self.assertEqual(getattr(act_of(said), 'kind', None), 'short')
        self.assertEqual(act_of('үнэхээр 100 хувь уу худлаа юм биш биз').kind, 'claim')

    def test_an_earlier_question_is_named_in_other_words(self):
        # 12/27: «эхний асуусан …», «өмнө нь … гэсэн билээ», «… урт байна» found nothing.
        for said, kind, rest in (('эхний асуусан төлбөр хэд билээ', 'recall', 'төлбөр хэд билээ'), ('өмнө нь лаб хэдэн гэсэн билээ', 'recall', 'лаб хэдэн билээ'),
                                 ('түрүүний захирлын нэр дахиад хэлээч мартчихлаа', 'recall', 'захирлын нэр'), ('товчхон хэл урт байна', 'short', ''),
                                 ('түрүүнийхийг богино болгоод хэл', 'short', ''), ('итгэхгүй байна сайтаас нь авсан юм уу', 'source', ''),
                                 ('солигдоогүй юу үнэн үү', 'source', '')):
            with self.subTest(said=said):
                act = act_of(said)
                self.assertEqual((act.kind, act.rest), (kind, rest))
        self.assertIsNone(act_of('эхний хичээл хэдэд вэ'))
        self.assertEqual(act_of('эхний асуусанаа товчхон хэл'), Act('back', 1))

    def test_the_hours_of_the_office_just_named(self):
        talk = Talk([entry('төлбөрөө хаана төлөх вэ', 'Санхүүгийн алба: 8-р давхар', office='Санхүүгийн алба')])
        for asked in ('хэд хүртэл онгорхой', 'тэгвэл 804 руу хэдэн цагт очих вэ', 'хаана байдаг вэ'):
            with self.subTest(asked=asked):
                self.assertEqual(talk.office_of(asked), 'Санхүүгийн алба')
        self.assertEqual(talk.office_of('элсэлт хэзээ эхлэх вэ'), '')
        library = Talk([*talk.entries, entry('номын сангаас ном авч болох уу', 'Дүрэм нийтлээгүй.')])
        self.assertEqual(library.office_of('хэд хүртэл онгорхой'), 'Номын сан')

    def test_the_programme_of_the_talk(self):
        talk = Talk([entry('химийн инженер гэж юу хийдэг юм', 'Химийн инженерийн тэнхим …'), entry('физик муу бол яах вэ', '')])
        self.assertEqual(talk.of_its_programme('тэнхимийн эрхлэгч нь хэн бэ'), 'Химийн инженерийн тэнхимийн эрхлэгч хэн бэ?')
        self.assertEqual(talk.of_its_programme('тэгээд ямар тэнхимийнх юм'), 'Химийн инженерийн тэнхимийн талаар танилцуулна уу.')
        self.assertIsNone(talk.of_its_programme('механикийн эрхлэгч нь хэн бэ'))
        self.assertIsNone(Talk([entry('төлбөр хэд вэ', '8')]).of_its_programme('тэнхимийн эрхлэгч нь хэн бэ'))

    def test_a_question_that_only_opens_like_a_complaint(self):
        # Review 12/27: the condition was cut off and another question was answered.
        for said in ('буруу дүн гарвал яах вэ', 'буруу хариулбал оноо хасах уу', 'худлаа өвчтэй гэж чөлөө авбал яах вэ',
                     'дотуур байр руу буцах автобус байдаг уу', 'сургууль руу эргэж орох боломжтой юу'):
            with self.subTest(said=said):
                self.assertIsNone(act_of(said))
        self.assertEqual(act_of('дүгнэх журам руу буцъя').kind, 'back')

    def test_a_question_of_its_own(self):
        for said in ('оюутныг ямар журмаар үнэлдэг вэ', 'номын сан хаана вэ', 'элсэлтийн журам харуулаач', 'төлбөр хэд вэ', 'өөр багш', ''):
            with self.subTest(said=said):
                self.assertIsNone(act_of(said))

    def test_two_consonants_do_not_make_one_word(self):
        self.assertFalse(_held('өрөө', _keys('Гадаад оронд ерөнхий боловсрол')))
        for word, text in (('өрөө', 'өрөөний хаалга'), ('ном', 'номын сан'), ('японд', 'Японы их сургууль'), ('роботын', 'Робокон клуб'),
                           ('сакура', 'Сакүра Сайэнс')):
            with self.subTest(word=word):
                self.assertTrue(_held(word, _keys(text)))


class MemoryTests(unittest.TestCase):
    def test_two_forms_neither_of_which_opens_the_other(self):
        self.assertTrue(_held('курсээс', _keys('2–5-р курст ордог')))
        self.assertTrue(_held('олимпиадаар', _keys('Олимпиадад байр эзэлсэн')))
        self.assertFalse(_held('сараар', _keys('сайт')))

    def test_a_wrong_thing_is_not_a_wrong_answer(self):
        self.assertIsNone(act_of('буруу байвал яах вэ'))        # one's mark, not the chat's reply
        self.assertIsNotNone(act_of('буруу байна'))

    def test_only_this_servers_numbers_for_an_hour(self):
        now = [0.0]
        memory = TalkMemory(lifetime=10, limit=2, clock=lambda: now[0])
        first, second = memory.keep(entry('а', 'б')), memory.keep(entry('в', 'г'))
        self.assertEqual([one.asked for one in memory.talk([first, 'f' * 32, 5, second])], ['а', 'в'])
        self.assertEqual(memory.talk('no list'), [])
        third = memory.keep(entry('д', 'е'))
        self.assertEqual([one.asked for one in memory.talk([first, second, third])], ['в', 'д'])      # the oldest left
        now[0] = 11.0
        self.assertEqual(memory.talk([second, third]), [])


class ActTests(unittest.TestCase):
    def test_show_goes_on_with_the_answers_own_source(self):
        made = talk(entry('Сарнай тэтгэлэг гэж юу вэ', 'Сарнай тэтгэлэг нь 2 оюутанд олгоно.', PAGE['url']))
        self.assertIn('Голч дүн 3.2', made.do(act_of('гүйцээ харуул'))['answer'])

    def test_a_rules_nearest_chapter_not_its_first(self):
        made = talk(entry('эссэ гэж юу бичих юм', 'Эссэ 500 үгтэй.', RULE), documents=CHAPTERS)
        self.assertTrue(made.do(act_of('харуулаач'))['answer'].startswith('Хоёр. Эссэ'))

    def test_nothing_found_is_not_shown_as_something(self):
        told = talk(entry('дотуур байр байгаа юу')).do(act_of('надад харуул'))
        self.assertNotIn('answer', told)
        self.assertIn('дотуур байр байгаа юу', told['message'])

    def test_the_second_thing_and_more_of_it(self):
        made = talk(entry('юу бүрдүүлэх вэ', LIST))
        told = made.do(act_of('2 дахь нь юу вэ'))
        self.assertTrue(told['answer'].startswith('Эссэ'))
        self.assertEqual(told['item'], 'Эссэ')
        first = made.entries[0]
        made = Talk([first, Entry(asked='2 дахь нь юу вэ', read='', text=told['answer'], act='nth', of=first.turn_id, item='Эссэ', turn_id='a' * 32)])
        self.assertEqual(made.do(act_of('дэлгэрүүлээч'))['ask'], 'Эссэ гэж юу вэ?')
        self.assertIn('3 зүйл', made.do(act_of('7 дахь нь юу вэ'))['message'])

    def test_a_doubt_about_something_said_two_replies_ago(self):
        made = talk(entry('Сарнай тэтгэлэг гэж юу вэ', 'Сарнай тэтгэлэг зардлыг 100% хариуцна.', PAGE['url']), entry('хэдэн хүн авсан бэ', '2 оюутан авсан.'))
        told = made.do(act_of('үнэхээр 100 хувь уу худлаа юм биш биз'))
        self.assertTrue(told['answer'].startswith('Тийм'), told)
        self.assertIn('100%', told['answer'])

    def test_back_to_the_first_and_what_else(self):
        made = talk(entry('Сарнай тэтгэлэг гэж юу вэ', SECTIONS[0].text, PAGE['url']), entry('хаана вэ', 'Энд.'), entry('утас', '70000000'))
        self.assertEqual(made.do(act_of('эхнийх рүү нь буцъя'))['answer'], SECTIONS[0].text)
        made = talk(entry('ямар тэтгэлэг байдаг вэ', SECTIONS[0].text, PAGE['url']))
        self.assertIn('Цацаг тэтгэлэг', made.do(act_of('өөр тэтгэлэг бий юу'))['answer'])


class PointTests(unittest.TestCase):
    def ask(self, question, *entries, **more):
        found = talk(*(entries or [entry('юу бүрдүүлэх вэ', LIST)]), **more).point(question)
        return found and found['lines']

    def test_a_question_of_all_gets_the_line_on_all(self):
        told = 'Япон руу явах:\n• Бүх хүүхдүүд явахгүй.\n• Ахлах курсийн оюутнууд Япон руу дадлагаар явна.\n• Сүүлийн 3 жилд 178+ оюутан Япон руу явсан.'
        found = talk(entry('япон явдаг уу', told)).point('Япон руу бүх оюутан явдаг уу?')
        self.assertTrue(found['lines'][0].startswith('Бүх хүүхдүүд явахгүй'), found['lines'])

    def test_the_line_that_says_it(self):
        self.assertEqual(self.ask('хураамж нь хэд вэ'), ['Бүртгэлийн хураамж: 30,000 төгрөг.'])
        self.assertEqual(self.ask('хэзээ авчрах вэ'), ['Эссэ — бичгийн шалгалтын өдөр биечлэн авчирна.'])
        scholarship = entry('Сарнай тэтгэлэг гэж юу вэ', 'Сарнай тэтгэлэг нь 2 оюутанд олгоно.', PAGE['url'])
        self.assertEqual(self.ask('хэдэн голч шаарддаг вэ', scholarship), ['Голч дүн 3.2-оос дээш байх шаардлагатай.'])

    def test_a_thing_the_talk_never_named(self):
        for question in ('дотуур байр бий юу', 'өрөө нь хаана вэ', 'автобус явдаг уу'):
            with self.subTest(question=question):
                self.assertIsNone(self.ask(question))

    def test_one_credit_is_not_all_the_credits(self):
        self.assertIsNone(self.ask('нэг кредит хэдэн цаг вэ', entry('хэдэн кредит', 'Нийт 167 кредит (багц цаг).')))

    def test_how_is_not_answered_with_what(self):
        found = talk(entry('тэтгэлэг бий юу', 'Сарнай тэтгэлэг нь төлбөрийг бүтэн хариуцна.')).point('сарнай яаж авах вэ')
        self.assertIn('бичээгүй', found['note'])

    def test_another_matters_amount_is_strange(self):
        made = talk(entry('сарнай тэтгэлэг яаж авах вэ', 'Сарнай тэтгэлэг нь 2 оюутанд олгоно.'))
        self.assertTrue(made.strange('тэр нь хэдэн төгрөг өгдөг вэ', 'Сургалтын төлбөр 1,000 төгрөг.'))
        self.assertFalse(made.strange('тэр нь хэдэн төгрөг өгдөг вэ', 'Сарнай тэтгэлэг 1,000 төгрөг.'))
        self.assertFalse(made.strange('номын сан хэдэн цагт хаадаг вэ', 'Номын сан 18:00.'))

    def test_is_that_possible_gets_a_short_yes(self):
        # The office's questions 12 and 25: «Тийм боломж байгаа юу» got the whole answer a second time (12/30).
        self.assertTrue(all(asks_if_possible(text) for text in ('Тийм боломж байгаа юу', 'тийм боломж бий юу?', 'Тэгэх боломжтой юу')))
        self.assertFalse(any(asks_if_possible(text) for text in ('Япон явах боломж байгаа юу?', 'тийм үү', 'боломж')))
        told = 'Бүх сурагч явахгүй. Харин аяллаар явна; 2-р курсээс нээгдэнэ.\n• Аялал — 7 хоног.\n• Зөвлөгөө авах газар: Сарны алба.\n(Эх сурвалж: сайт.)'
        self.assertEqual(it_is_possible(told), 'Тийм. Аяллаар явна; 2-р курсээс нээгдэнэ.\n• Зөвлөгөө авах газар: Сарны алба.')
        self.assertEqual(it_is_possible('Тийм боломж байгаа. 18 нас хүрэхээр нээгдэнэ.\n• Нэг.'), 'Тийм боломж байгаа. 18 нас хүрэхээр нээгдэнэ.')
        for text in ('Энэ тоог сургууль нийтлээгүй.', 'Төлбөр жилд 5 төгрөг.', '', 'Лавлах газар: Сарны алба.'):
            with self.subTest(text=text):
                self.assertIsNone(it_is_possible(text))

    def test_no_yes_over_a_refusal_or_a_condition(self):
        # The review of 12/30: the refusal, or the condition, was left out and «Тийм.» stood before the rest.
        for text in ('Гэрээ байгуулаагүй бол элсэх эрхийг хүчингүй болгоно. Дараагийн хүнийг элсүүлж болно.',
                     'Дотуур байр байхгүй. Ойролцоо түрээсийн байр байдаг.',
                     'Гурван аялал бий:\n• Сарнай — явж болно.\n• Цацаг — 7 хоног.',
                     'Дотуур байр байдаг уу?\nДотуур байр байхгүй.\n\nНомын сан хаана вэ?\n10-р давхарт.',
                     'Яг энэ асуултын хариу олдсонгүй. Ойролцоо мэдээлэл:\nОюутнууд дадлагад явдаг.'):
            with self.subTest(text=text):
                self.assertIsNone(it_is_possible(text))
        whole = 'Боломж бий: олимпиадад тасралтгүй амжилт үзүүлсэн бол ярилцлагад орно. Тэнцвэл элсэх эрх олгож болно.'
        self.assertEqual(it_is_possible(whole), 'Тийм. ' + whole)
        later = 'Болно. Нээлттэй өдөр 4-р сард болсон. Дараагийн өдөр зарлагдаагүй байна.'
        self.assertEqual(it_is_possible(later), later)

    def test_the_same_text(self):
        self.assertTrue(same_text(LIST, LIST + '\n'))
        self.assertFalse(same_text(LIST, SECTIONS[0].text))


class PlainWordsTests(unittest.TestCase):
    def test_not_understood_after_a_request_in_mongolian(self):
        # After an answer: «монголоор хариулаач, сайн ойлгосонгүй» was looked up as a question of its own (1/2).
        self.assertEqual(act_of('монголоор хариулаач, сайн ойлгосонгүй').kind, 'meaning')
        self.assertIsNone(act_of('Гэрээгээ ойлгосонгүй, хэнээс асуух вэ?'))

    def test_an_earlier_matter_by_its_name(self):
        act = act_of('за баярлалаа, жоохон гайгүй боллоо. үндсэн үнэмлэхний юмыг дахиад товчхон хэлчих')
        self.assertEqual((act.kind, act.rest, act.then), ('recall', 'үндсэн үнэмлэхний', 'short'))
        self.assertEqual(act_of('үнэмлэхний талаар дахиад хэлээч').then, 'again')
        talk = Talk([Entry(asked='оюутны үнэмлэхээ гээчихлээ яах вэ', read='Оюутны үнэмлэхээ гээгдүүлсэн бол яах вэ?'), entry('номын сан хэдэн цагт хаадаг вэ', 'Номын сан 08:00–18:00.')])
        self.assertEqual(talk._recall(act, talk.entries[-1])['ask'], 'Оюутны үнэмлэхээ гээгдүүлсэн бол яах вэ?')       # not found then: said again, not the library
        for own in ('Сургуулийн тухай товчхон хэлээч', 'элсэлтийн талаар хэлээч', 'тэр юмыг дахиад хэлээч'):
            self.assertNotEqual(getattr(act_of(own), 'kind', None), 'recall', own)


if __name__ == '__main__':
    unittest.main()
