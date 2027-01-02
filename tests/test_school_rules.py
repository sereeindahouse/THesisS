"""A rule shown in the chat itself, and how students are graded (2026-12-26)."""
import unittest

from rule_selector import relevant_to_question
from school_rules import Rules, _config
from website_sections import Section, SectionIndex

URL = _config()['rules'][0]['urls'][0]
CHAPTERS = [Section(url=URL, title='Элсүүлэх журам', label='', version=1, retrieved_at='2026-12-01', heading=heading, text=text)
            for heading, text in (('Нэг. Ерөнхий зүйл', 'Журмын зорилго.'), ('Хоёр. Бүртгэл', 'Бүртгэл цахимаар явагдана.'))]


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.rules = Rules(SectionIndex(CHAPTERS).documents)

    def test_a_rule_by_its_name_is_shown_whole(self):
        for said in ('элсэлтийн журам харуулаач', 'элсэлтийн журмыг бүтнээр нь харуул', 'элсэлтийн журам'):
            with self.subTest(said=said):
                told = self.rules.find(said)
                self.assertEqual(told['reason'], 'school_rule_text')
                self.assertIn('Хоёр. Бүртгэл\nБүртгэл цахимаар явагдана.', told['whole'])

    def test_how_students_are_graded_says_whose_rule_it_is(self):
        for said in ('оюутныг ямар журмаар үнэлдэг вэ', 'дүн яаж гаргадаг юм', 'голч дүнг яаж бодох вэ', '85 оноо ямар дүн вэ'):
            with self.subTest(said=said):
                told = self.rules.find(said, office='Сургалтын алба')
                self.assertEqual(told['reason'], 'grading_rule')
                self.assertIn('нийтлээгүй', told['answer'])
                self.assertIn('Сургалтын алба', told['answer'])
        self.assertIn('85 оноо бол B дүн', self.rules.find('85 оноо ямар дүн вэ')['answer'])

    def test_other_gradings_are_other_questions(self):
        for said in ('элсэлтийн шалгалтыг яаж дүгнэдэг вэ', 'багшийг яаж үнэлдэг вэ', 'хоолны чанарыг үнэлдэг үү', 'номын сан хаана вэ', 'унавал яах вэ'):
            with self.subTest(said=said):
                self.assertIsNone(self.rules.find(said))
        self.assertIn('0–59', self.rules.find('унавал яах вэ', graded=True)['answer'])

    def test_that_rule_is_the_one_the_talk_is_about(self):
        self.assertEqual(self.rules.find('тэр журмыг нь харуулаач', cited=[URL])['reason'], 'school_rule_text')
        self.assertIn('2.2', self.rules.find('журам харуул', graded=True)['whole'])
        told = self.rules.find('ирцийн журам харуулаач')
        self.assertEqual(told['reason'], 'rule_not_published')
        self.assertTrue(told['offers'])
        for how in ('Чөлөөг хэрхэн авах журамтай вэ?', 'чөлөөний хүсэлтийг журмаар яаж гаргах вэ'):       # how to get leave is the office's matter (1/2)
            self.assertIsNone(self.rules.find(how), how)

    def test_a_letter_a_retake_and_a_missed_lesson(self):
        self.assertIn('A дүн бол 90–94 оноо', self.rules.find('A авахад хэдэн оноо хэрэгтэй')['answer'])
        self.assertIn('90–94', self.rules.find('C дүнг сайжруулж A авахад хэдэн оноо хэрэгтэй', graded=True)['answer'])     # the talk before is said too
        self.assertIn('нийтлээгүй', self.rules.find('C дүнг сайжруулж болох уу')['answer'])
        self.assertTrue(self.rules.find('дахин өгч болох уу', graded=True)['answer'].startswith('Дахин шалгалт'))
        self.assertTrue(self.rules.find('Математикийн хичээлийн дахин шалгалтыг өгч болох уу?')['answer'].startswith('Дахин шалгалт'))
        self.assertTrue(self.rules.find('Дахин шалгалтад бас унавал яах вэ?')['answer'].startswith('Дахин шалгалт'))
        self.assertNotIn('F буюу', self.rules.find('Нөхөн шалгалт хэзээ авдаг вэ?')['answer'].split('\n')[0])
        for other in ('Ерөнхий шалгалтын нөхөн шалгалт хэзээ авдаг вэ?', 'Элсэлтийн шалгалтад дахин шалгалт өгч болох уу?', 'ЭЕШ дахин шалгалт байдаг уу', 'JLPT дахин шалгалт байдаг уу'):
            self.assertIsNone(self.rules.find(other), other)
        self.assertTrue(self.rules.find('тэгээд дахиад үзэж болох уу', graded=True)['answer'].startswith('Дахин шалгалт'))
        self.assertIn('ирц', self.rules.find('3 удаа тасалвал яах вэ')['answer'])
        self.assertIn('0–59', self.rules.find('шалгалтад унсан бол яах вэ')['answer'])
        self.assertIsNone(self.rules.find('шалгалтад унсан бол яах вэ', admission=True))

    def test_whose_rule_it_is(self):
        self.assertTrue(self.rules.find('тэр чинь танай сургуулийн журам юм уу', graded=True)['answer'].startswith('Үгүй'))
        self.assertEqual(self.rules.find('тэр чинь танай сургуулийн журам юм уу')['reason'], 'rule_not_published')


class AnswerTests(unittest.TestCase):
    def test_a_sentence_that_only_points_elsewhere_is_no_answer(self):
        text = 'Оюутан элсүүлэх журмын бүрэн эхийг доорх хуудсуудаас үзнэ үү.'
        self.assertFalse(relevant_to_question('оюутныг ямар журмаар үнэлдэг вэ', text))
        self.assertFalse(relevant_to_question('Элсэхэд ямар бичиг баримт бүрдүүлэх вэ?', text))

    def test_the_asked_act_must_be_spoken_of(self):
        self.assertFalse(relevant_to_question('Оюутныг хэрхэн үнэлдэг вэ?', 'Оюутныг Японд дадлагад хэрхэн явуулахыг журамд заасан.'))
        self.assertTrue(relevant_to_question('Оюутныг хэрхэн үнэлдэг вэ?', 'Оюутныг ирц, шалгалтын оноогоор үнэлдэг.'))

    def test_one_credit_is_not_a_table_of_credits(self):
        self.assertFalse(relevant_to_question('Нэг кредит хэд вэ?', 'Улирлын кредит 42 кредит, жилийн дундаж 35.4 кредит.'))


if __name__ == '__main__':
    unittest.main()
