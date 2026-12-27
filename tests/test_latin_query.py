"""latin_query.py: Mongolian typed in Latin letters, read in Cyrillic (2026-11-23)."""
from collections import Counter
import unittest

from latin_query import latin_question, to_cyrillic, vocabulary_from


class LatinQueryTests(unittest.TestCase):
    def test_only_mongolian_in_latin_letters_is_read(self):
        self.assertTrue(latin_question('surguuli haana bdag ve'))
        self.assertTrue(latin_question('dotuur bair bga yu'))
        # English, Cyrillic, a single word or a name, and anything that is not text are left alone.
        for text in ('where is room 508', 'Сургууль хаана байдаг вэ', 'QPay', 'ok', 508, None):
            with self.subTest(text=text):
                self.assertFalse(latin_question(text))
        self.assertIsNone(to_cyrillic('where is the library'))

    def test_shortenings_letter_groups_and_the_schools_own_spelling(self):
        self.assertEqual(to_cyrillic('surguuli haana bdag ve'), 'сургууль хаана байдаг вэ')
        words = vocabulary_from(['Дотуур байр байхгүй. Дотуур байрны журам.', 'Сургалтын төлбөр'])
        self.assertEqual(to_cyrillic('dotuur bair bga yu', words), 'дотуур байр байгаа юу')
        # «u» is у, ү or ө in chat spelling; the word the school's texts use is chosen.
        self.assertEqual(to_cyrillic('tulbur heden ve', words), 'төлбөр хэдэн вэ')

    def test_a_long_ambiguous_word_is_read_to_its_end(self):
        # 3^8 readings: the candidates are pruned at each letter group, not cut off halfway (code review 11/23 (8)).
        self.assertEqual(len(to_cyrillic('tutututututututu bdag').split()[0]), 16)

    def test_soft_sign_genitive_and_near_school_words(self):
        # 11/30, the user: «kompyuteriin uhaanii tenhimiin erhlegch hen be» was read «компютэрийн ухааний …».
        words = vocabulary_from(['Компьютерын ухааны тэнхимийн эрхлэгч', 'Компьютерын ухааны тэнхим', 'дотор'])
        self.assertEqual(to_cyrillic('kompyuteriin uhaanii tenhimiin erhlegch hen be', words),
                         'компьютерын ухааны тэнхимийн эрхлэгч хэн бэ')
        # one or two letters off a long school word: the school's word
        self.assertEqual(to_cyrillic('kompiuteriin uhaanii tenhim haana bdag ve', words),
                         'компьютерын ухааны тэнхим хаана байдаг вэ')
        # a short word is never pulled to a near school word («дотуур» is not «дотор»)
        self.assertEqual(to_cyrillic('dotuur bair bga yu', words), 'дотуур байр байгаа юу')

    def test_names_written_in_latin_letters_stay(self):
        self.assertEqual(to_cyrillic('qpay-r tulj bolno uu', Counter({'төлж': 3})), 'qpay-р төлж болно уу')

    def test_round_1220_bank_fixes(self):
        # R1: the long form the desk answers; other «хэд» stay
        self.assertEqual(to_cyrillic('kompyuteriin uhaanii hotolbor hed jil bdag ve', Counter()).split()[-4:-1],
                         ['хэдэн', 'жил', 'байдаг'])
        self.assertIn('хэдэн цагт', to_cyrillic('surguuli hed tsagt ajildag ve'))
        self.assertIn(' хэд ', to_cyrillic('tulbur hed ve') + ' ')
        # R2: clippings
        self.assertIn('ажилладаг', to_cyrillic('byamba nyam garagt ajildag uu'))
        self.assertEqual(to_cyrillic('uyutnii alba hed dugaar uruund bdag ve'), 'оюутны алба хэд дугаар өрөөнд байдаг вэ')
        self.assertEqual(to_cyrillic('tuunii imeil'), 'түүний имэйл')
        # R3: Latin words among Cyrillic ones, only when plainly Mongolian chat
        self.assertEqual(to_cyrillic('Robocon клуб haana bdag ve'), 'Robocon клуб хаана байдаг вэ')
        self.assertIsNone(to_cyrillic('Google Classroom end орох вэ'))
        self.assertIsNone(to_cyrillic('Сургууль хаана байдаг вэ'))
        # R4: a school word's beginning is the reading («хөнгөлөлт» of «хөнгөлөлттэй»)
        words = vocabulary_from(['Хөнгөлөлттэй суралцах', 'Хөнгөлөлттэй', 'Сургалтын төлбөрийн мэдээлэл'])
        self.assertEqual(to_cyrillic('tulburiin hungulult bdag uu', words), 'төлбөрийн хөнгөлөлт байдаг уу')
        # R6: vowel harmony after a name
        self.assertIn('qpay-ээр', to_cyrillic('qpay-aar tulbur tuluh bolomj bgaa yu', Counter()).casefold())


    def test_email_and_the_doctors_room_in_latin_letters(self):
        # 12/21 (board names-7, names-8, names-9)
        self.assertEqual(to_cyrillic('anujin bagshiin email'), 'анужин багшийн имэйл')
        self.assertEqual(to_cyrillic('emiin uruu haana baidag'), 'эмчийн өрөө хаана байдаг')
        self.assertIsNone(to_cyrillic('send email please'))


    def test_a_person_named_before_and_the_lesson_hour_in_latin_letters(self):
        # 12/23: «туунтэй» lost the person, «хедиид» and «цагийн» the timetable.
        self.assertEqual(to_cyrillic('tuuntei yaj uulzah ve'), 'түүнтэй яаж уулзах вэ')
        self.assertEqual(to_cyrillic('hicheel hediid ehleh ve').split()[1], 'хэдийд')

    def test_a_follow_up_too_short_to_be_a_question(self):
        # 12/24 (long conversations): «utas n», «tvvnii email» were searched as they stood.
        for said, read in (('utas n', 'утас нь'), ('tvvnii email', 'түүний имэйл'), ('oroo n?', 'өрөө нь?')):
            self.assertEqual(to_cyrillic(said), read)
        for said in ('sakura', 'gmail', 'mail address'):
            self.assertIsNone(to_cyrillic(said))

    def test_a_word_or_two_in_a_talk(self):
        # 12/26: «cahilgaan» after the companies in Japan was searched as it stood.
        words = Counter({'цахилгаан': 9, 'мэргэжлээр': 4, 'аль': 7})
        for said, read in (('cahilgaan', 'цахилгаан'), ('ali mergejleer', 'аль мэргэжлээр'), ('sags', 'сагс'), ('hed hvrtel', 'хэд хүртэл')):
            self.assertEqual(to_cyrillic(said, words, True), read)
        for said in ('sakura', 'gmail', 'library', 'aaaaaa', 'where is the library', 'tuition fee', 'computer science program', 'can i study in japan'):
            with self.subTest(said=said):
                self.assertIsNone(to_cyrillic(said, words, True))
        self.assertIsNone(to_cyrillic('sags', words))

    def test_words_written_without_their_vowels(self):
        # 12/27, five visitors: not one letter-by-letter reading of these is a word.
        words = Counter({'төлбөр': 9, 'тэнхим': 4})
        for said, read in (('hicheel heded ehldeg we', 'хичээл хэдэд эхэлдэг вэ'), ('tgd niit hed', 'тэгээд нийт хэд'),
                           ('zahirliig hen gdg ve', 'захирлыг хэн гэдэг вэ'), ('bvrtgel hed gdg bile', 'бүртгэл хэд гэдэг билээ'),
                           ('margaash ochij uzej boloh uu', 'маргааш очиж үзэж болох уу'), ('eesh ugdug um uu end', 'ЭЕШ өгдөг юм уу энд'),
                           ('ku3 angiin davaa garagiin huvaari', 'КУ-3 ангийн даваа гарагийн хуваарь'), ('KU-2 iin huvaari', 'КУ-2-ийн хуваарь'),
                           ('9 r angi tugsuud orj boloh uu', '9-р анги төгсөөд орж болох уу'), ('ter bagshiin tulbur', 'тэр багшийн төлбөр')):
            with self.subTest(said=said):
                self.assertEqual(to_cyrillic(said, words, True), read)
        self.assertEqual(to_cyrillic('yaponii dadlagand yavj boloh uu bi 2r kurs', words)[-13:], 'у би 2-р курс')

    def test_small_words_written_together_and_other_marks(self):
        # 12/27: «yaponruu», «bolhuu», «ödör», «n3», «1r kursiin bi angi» lost the matter of the question.
        words = vocabulary_from(['япон өдөр дараагийн санхүү хаана суудаг даваа гарагт'])
        for said, read in (('yaponruu yvj boloh uu', 'япон руу явж болох уу'), ('hvvhed orj bolhuu', 'хүүхэд орж болох уу'),
                           ('daraagiin ödör n', 'дараагийн өдөр нь'), ('n3 shaardah uu', 'N3 шаардах уу'),
                           ('sanhvv haana suudag we', 'санхүү хаана суудаг вэ'),
                           ('1r kursiin bi angi mandag yamar hicheeltei ve', 'БИ-1 анги даваа гарагт ямар хичээлтэй вэ')):
            with self.subTest(said=said):
                self.assertEqual(to_cyrillic(said, words, True), read)


if __name__ == '__main__':
    unittest.main()
