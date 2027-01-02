"""The stored answer a visitor means, and students' short words (near_answer.py, 12/26). Made-up answers only."""
import unittest

import near_answer
from near_answer import best, slang, thin
from question_planner import QuestionPlanner

FAQS = {
    'pay': dict(question='Дадлагын үеэр цалин өгдөг үү?', question_aliases=['Дадлагын цалин хэд вэ?'],
                answer='Тийм. Дадлага цалинтай: цагийн 1,000 төгрөг.'),
    'papers': dict(question='Элсэлтэд юу бүрдүүлэх вэ?', question_aliases=['Ямар материал бүрдүүлэх вэ?'],
                   answer='Цээж зураг, гэрчилгээ, эссэ бүрдүүлнэ.'),
    'result': dict(question='Элсэлтийн дүн хэзээ гарах вэ?', question_aliases=[], answer='Дүнг 8-р сарын 15-нд зарлана.'),
}


def ranked(*names):
    return [(name, 0.9 - index / 100) for index, name in enumerate(names)]


class NearestTests(unittest.TestCase):
    def test_the_answer_that_says_what_is_asked(self):
        self.assertEqual(best('юу бүрдүүлж очих вэ', FAQS, ranked('result', 'papers', 'pay'), 'элсэлтийн шалгалт хэзээ вэ')[0], 'papers')
        self.assertEqual(best('хариу хэзээ гарах вэ', FAQS, ranked('papers', 'result'), 'элсэлтийн шалгалт')[0], 'result')

    def test_closeness_alone_is_no_answer(self):
        for said in ('Дотуур байрны үнэ хэд вэ', 'Автобусны зогсоол хаана байдаг вэ', 'Багш нарын цалин нэмэгдсэн үү'):
            with self.subTest(said=said):
                self.assertIsNone(best(said, FAQS, ranked('pay', 'papers', 'result')))

    def test_another_kind_of_question_with_one_word_in_common(self):
        self.assertIsNone(best('Дадлага хэддүгээр курсээс вэ', FAQS, ranked('pay', 'papers'), ''))

    def test_an_extract_that_says_too_little(self):
        self.assertTrue(thin('дотуур байрны үнэ хэд вэ', 'Дэлгэрэнгүйг сайтаас үзнэ үү.'))


    def test_a_yes_or_no_question_is_not_what_to_bring(self):
        faqs = dict(FAQS, papers=dict(FAQS['papers'], question_aliases=['Шалгалтанд юу авч ирэх вэ?']))
        self.assertIsNone(best('шалгалтанд орж болох уу', faqs, ranked('papers')))
        self.assertIsNone(best('жил болгон тийм үү тэр', dict(h=dict(question='Танай сургууль хэдэн жил болж байгаа вэ?', question_aliases=[], answer='12 жил.')), ranked('h')))


class SpokenFormTests(unittest.TestCase):
    def test_short_words_are_written_out(self):
        for said, full in (('төлбөр нь хд вэ', 'төлбөр нь хэд вэ'), ('мат нь хэдэн оноо', 'математик нь хэдэн оноо'),
                           ('робот цлуб нь яаж элсэх вэ', 'робот клуб нь яаж элсэх вэ'), ('бүртгэл нь хэдээ вэ', 'бүртгэл нь хэзээ вэ'),
                           ('хичээл хэдэд тардаг вэ тэгээд', 'хичээл хэдэд тардаг вэ')):
            with self.subTest(said=said):
                self.assertEqual(slang(said), full)

    def test_which_steps_to_take_is_how(self):
        # «Яаж явдаг вэ» of Japan, read as «… ямар алхам хийх ёстой вэ», got «Яг энэ асуултын хариу олдсонгүй» over the very answer (12/30).
        how = dict(question='Япон руу яаж явдаг вэ?', question_aliases=[], answer='Дадлага эсвэл богино хугацааны хөтөлбөрөөр явна.')
        for question in ('Япон руу явахын тулд ямар алхам хийх ёстой вэ?', 'Япон руу явахад ямар алхмууд хийх вэ?'):
            with self.subTest(question=question):
                self.assertEqual(near_answer.unsaid(question, how, True), [])
        self.assertTrue(near_answer.unsaid('Япон руу явахад ямар бичиг баримт бүрдүүлэх вэ?', how, True))

    def test_who_asks_is_no_part_of_the_question(self):
        self.assertEqual(slang('Сайн уу, сэтгүүлч байна. Захирал нь хэн бэ нэг товч танилцуулаад өгөөч'), 'Захирал нь хэн бэ')
        self.assertEqual(slang('мэдээ бичих гэсэн юм, оюутнууд ямар амжилт гаргасан бэ'), 'оюутнууд ямар амжилт гаргасан бэ')
        self.assertEqual(slang('худлаа, 5 жил гэж сонссон'), 'худлаа, 5 жил гэж сонссон')       # it is about the answer
        self.assertEqual(slang('Захирал одоо өрөөндөө байна уу'), 'Захирал одоо өрөөндөө байна уу')

    def test_what_the_question_is_about_is_not_cut(self):
        # «… гэсэн юм, … нь»: what stands before the comma is the subject (12/27).
        for said in ('Сэлмаа багштай уулзах гэсэн юм, өрөө нь хаана вэ?', 'Сургууль руу имэйл бичье гэсэн юм, хаяг нь юу вэ?',
                     'Багшийн ажлын байранд анкет өгөх гэсэн юм, хаана очих вэ?', 'Дүнгийн тодорхойлолт авах гэсэн юм, хэнд хандах вэ?'):
            with self.subTest(said=said):
                self.assertEqual(slang(said), said)
        self.assertEqual(slang('мэдээ нийтлэл бичих гэсэн юм, танай оюутнууд ямар амжилт гаргасан бэ'), 'танай оюутнууд ямар амжилт гаргасан бэ')

    def test_a_misspelt_programme(self):
        self.assertEqual(slang('Компютерын ухааны тенхимийн эрхлэгч хэн бэ'), 'компьютерын ухааны тэнхимийн эрхлэгч хэн бэ')

    def test_a_staff_list_and_a_programme(self):
        self.assertEqual(slang('химийн инженерийн тэнхимийн багш нарыг жагсаа'), 'химийн инженерийн тэнхимийн багш нар хэн бэ?')
        self.assertIn('хөтөлбөр юу заадаг', slang('барилгын ангид ямар хичээл ордог юм'))
        self.assertIn('Сургалтын албанд хэн ажилладаг', slang('сургалтын асуудал хариуцсан хүн нь хэн бэ'))

    def test_slips_and_a_bare_name(self):
        self.assertEqual(slang('тэнхмийн эрхлэгч нь хэн бэ'), 'тэнхимийн эрхлэгч нь хэн бэ')
        self.assertEqual(slang('өрөө нь хаана бн'), 'өрөө нь хаана байна')
        self.assertEqual(slang('захирал нь нэр'), 'захирал хэн бэ')

    def test_acts_are_told_from_names(self):
        self.assertIn('дадлага', near_answer.words_of('дадлага хэзээ эхлэх вэ')[0])


class TwoQuestionTests(unittest.TestCase):
    def setUp(self):
        self.planner = QuestionPlanner(enabled=True, split_compound=True)

    def parts(self, said):
        return [part['query'] for part in self.planner.plan(said)['parts']]

    def test_the_second_question_without_a_particle(self):
        self.assertEqual(self.parts('захиралтай уулзах хэрэгтэй юу хаана суудаг')[1], 'Захирал хаана байдаг вэ?')
        self.assertEqual(self.parts('танай сургуулиар явж үзмээр байна хэзээ очиж болох вэ хаана байдаг юм')[1], 'Сургууль хаана байдаг вэ?')

    def test_two_counts(self):
        self.assertEqual(self.parts('хэдэн оюутантай хэдэн багштай вэ'), ['хэдэн оюутантай вэ?', 'хэдэн багштай вэ?'])

    def test_a_thing_of_its_own_takes_no_subject(self):
        self.assertEqual(self.parts('номын сан гадны хүнд нээлттэй юу, бас цайны газар байна уу')[1], 'цайны газар байна уу?')
        self.assertIn('Япон руу', self.parts('японы ямар сургуультай хамтардаг вэ, оюутан тийшээ явж болдог уу')[1])


class OneProgramme(unittest.TestCase):
    """«барилгын ангид зураг их зурдаг уу» got the list of all five programmes as the near answer (1/1)."""
    def test_the_list_gives_way_to_the_named_programme(self):
        ids = near_answer.of_programme('Барилгын ангид зураг их зурдаг уу?', ('faq.list', 'faq.exam'), 'faq.list')
        self.assertEqual(ids, ('faq.civil.department', 'faq.exam'))

    def test_the_list_stays_for_none_or_two_programmes(self):
        for asked in ('Ямар мэргэжил байдаг вэ?', 'Барилга, механик хоёрын аль нь дээр вэ?'):
            self.assertEqual(near_answer.of_programme(asked, ('faq.list',), 'faq.list'), ('faq.list',))
        self.assertEqual(near_answer.of_programme('Барилгын анги', ('faq.exam',), 'faq.list'), ('faq.exam',))


class EntranceTests(unittest.TestCase):
    def test_the_entrance_exam_is_one_for_every_programme(self):
        faq = dict(question='Ямар элсэлтийн шалгалтаар авдаг вэ?', question_aliases=['Элсэхэд ямар шалгалт өгөх вэ?'], answer='Бичиг болон ярилцлагаар авна. Математик 40, Физик 20 оноо.')
        self.assertEqual(near_answer.unsaid('Компьютерын ухааны хөтөлбөрт элсэхэд ямар шалгалт өгөх вэ?', faq), [])
        self.assertTrue(near_answer.unsaid('Компьютерын ухааны хөтөлбөр юу заадаг вэ?', faq))

    def test_a_firm_takes_trainees_in_other_cases_too(self):
        self.assertTrue(near_answer.takes_trainees('Манай компани цахилгааны чиглэлээр суралцаж буй оюутнуудыг дадлагаар авч болох уу?'))
        self.assertFalse(near_answer.takes_trainees('Би танайд суралцаж байгаа, манай компани дээр дадлагаар ирж болох уу?'))
        self.assertTrue(near_answer.takes_trainees('Манай компани төгсөхөөс нь өмнө дадлагаар авч болох уу?'))


if __name__ == '__main__':
    unittest.main()
