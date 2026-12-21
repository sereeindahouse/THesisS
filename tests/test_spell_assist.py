import unittest
from collections import Counter

from spell_assist import SpellAssist, fix_names, has_staff_cue


class SpellAssistTests(unittest.TestCase):
    def setUp(self):
        self.spell = SpellAssist(Counter({'хэзээ': 9, 'төлбөр': 12, 'төлбөрийн': 5, 'дотуур': 6, 'байр': 7,
                                          'элсэлтийн': 8, 'шалгалт': 8, 'байдаг': 20}))

    def test_a_slipped_word_is_replaced_by_the_nearest_known_word(self):
        self.assertEqual(self.spell.correct('элсэлтийн шалгалт хэзэ вэ'), 'элсэлтийн шалгалт хэзээ вэ')
        self.assertEqual(self.spell.correct('Хэзэ эхлэх вэ'), 'хэзээ эхлэх вэ')
        self.assertEqual(self.spell.correct('дотур байр байдаг уу'), 'дотуур байр байдаг уу')

    def test_known_words_inflections_and_names_stay(self):
        self.assertIsNone(self.spell.correct('төлбөрийн шалгалт байдаг'))
        self.assertIsNone(self.spell.correct('шалгалтууд байдгийн'))
        self.assertIsNone(self.spell.correct('Хэзэ байдаг гэж Оюунжаргал асуув'.replace('Хэзэ', 'байдаг')))
        self.assertIsNone(self.spell.correct('багш Оюнцэцэг хаана байдаг'))

    def test_two_equally_near_words_are_not_guessed(self):
        spell = SpellAssist(Counter({'салбар': 3, 'санбар': 3}))
        self.assertIsNone(spell.correct('сабар'))

    def test_staff_name_slips_need_a_post_word_and_one_nearest_name(self):
        names = {'Соронзонболд', 'Батчулуун', 'Билгүүн', 'Бэлгүн'}
        self.assertEqual(fix_names('сорзонболд багш хаана байдаг вэ', names), 'соронзонболд багш хаана байдаг вэ')
        self.assertEqual(fix_names('батчулун багшийн өрөө хаана', names), 'батчулуун багшийн өрөө хаана')
        self.assertIsNone(fix_names('сорзонболд хаана байдаг вэ', names))      # no post word: not a person question
        self.assertTrue(has_staff_cue('захирал хэн бэ'))
        self.assertIsNone(fix_names('билгэн багш хэн бэ', names))               # two names equally near: no guess

    def test_a_name_that_begins_with_a_site_word_is_still_a_slipped_name(self):
        # 12/20: «алтанзол» begins with the site's word «алтан», «оюунжагал» with «оюун»; the long tail makes them names.
        names = {'Алтанзул', 'Оюунжаргал', 'Соронзонболд'}
        general = SpellAssist(Counter({'алтан': 5, 'оюун': 4, 'хаана': 9, 'байдаг': 9}))
        self.assertEqual(fix_names('алтанзол багш хаана байдаг вэ', names, general), 'алтанзул багш хаана байдаг вэ')
        self.assertEqual(fix_names('оюунжагал захирлын имэйл', names, general), 'оюунжаргал захирлын имэйл')
        # an ordinary word and its short inflection stay as they are
        self.assertIsNone(fix_names('алтан багш хаана байдаг вэ', names, general))
        self.assertIsNone(fix_names('багш хаанаас ирсэн', names, general))


    def test_a_word_listed_as_right_is_kept(self):
        # 12/21: the tables' department words are replaced one or two letters away, the staff names stay as they are.
        terms = {'компьютерын', 'тэнхимийн', 'ухааны', 'соронзонболд'}
        self.assertEqual(fix_names('Компютерын ухааны тенхимийн эрхлэгч хэн бэ', terms),
                         'компьютерын ухааны тэнхимийн эрхлэгч хэн бэ')
        self.assertIsNone(fix_names('соронзонболт багш хэн бэ', terms, keep={'соронзонболт'}))


if __name__ == '__main__':
    unittest.main()
