"""12/27: a story and several questions in one message without question marks."""
import unittest

import message_parts


class ReadTests(unittest.TestCase):
    def read(self, text):
        found = message_parts.read(text)
        return ([], []) if found is None else (found.questions, found.story)

    def test_story_is_set_apart_from_the_questions(self):
        asked, told = self.read('сайн байна уу манай охин энэ жил 12р анги төгсөх гэж байгаа. компьютер их сонирхдог юм танайд ямар мэргэжлүүд '
                                'байдаг вэ бас төлбөр нь жилдээ хэд вэ')
        self.assertEqual(asked, ['Танайд ямар мэргэжлүүд байдаг вэ', 'Төлбөр нь жилдээ хэд вэ'])
        self.assertEqual(told, ['манай охин энэ жил 12р анги төгсөх гэж байгаа', 'компьютер их сонирхдог юм'])

    def test_a_reason_between_two_questions(self):
        asked, told = self.read('төлбөрөө хувааж төлж болдог уу манайх жаахан санхүүгийн хувьд хэцүү байгаа тэгээд хөнгөлөлт байдаг бол хэлээч')
        self.assertEqual(asked, ['Төлбөрөө хувааж төлж болдог уу', 'Хөнгөлөлт байдаг уу'])
        self.assertEqual(told, ['манайх жаахан санхүүгийн хувьд хэцүү байгаа'])

    def test_short_questions_in_a_row(self):
        self.assertEqual(self.read('тэр багшийн өрөө хаана вэ хэзээ очвол уулзах вэ')[0], ['Тэр багшийн өрөө хаана вэ', 'Хэзээ очвол уулзах вэ'])
        self.assertEqual(self.read('хүүхэд сургууль дээр аюулгүй юу камер харуул байдаг уу бас эмч байгаа юу')[0],
                         ['Хүүхэд сургууль дээр аюулгүй юу', 'Камер харуул байдаг уу', 'Эмч байгаа юу'])

    def test_two_choices_are_one_question(self):
        for text in ('төлбөрөө бэлнээр төлөх үү дансаар шилжүүлэх үү', 'танайх хувийн уу улсын уу гэж асуусан юм', 'дүнгээ эмэгтэй юм уу эрэгтэй юм уу'):
            self.assertLess(len(self.read(text)[0]), 2, text)

    def test_words_after_the_question_stay_with_it(self):
        self.assertEqual(self.read('япон явж болдог уу энэ сургуулиас'), ([], []))
        self.assertEqual(self.read('5 жилд нийт хэд болох вэ тэр нь'), ([], []))
        self.assertEqual(self.read('үнэ нь хэд вэ гэж асуусан юм шүү дээ'), ([], []))

    def test_what_is_said_before_the_matter(self):
        self.assertEqual(self.read('өө тийм үү захирлын нэр хэн билээ')[0], ['Захирлын нэр хэн билээ'])
        self.assertEqual(message_parts.opening('за ойлголоо. элсэлтэнд ямар материал бүрдүүлэх вэ'), 'элсэлтэнд ямар материал бүрдүүлэх вэ')

    def test_danger_told_between_two_questions_is_seen(self):
        from safety_support import crisis_question
        text = 'Төлбөр хэд вэ? Би дүүжлэх гэж байна хэнд хандах вэ?'
        self.assertTrue(crisis_question(text))
        self.assertTrue(any(crisis_question(clause) for clause in sum(self.read(text), [])))

    def test_how_to_write_the_answer_is_no_question(self):
        self.assertEqual(self.read('богино хэлнэ үү нийт хэд төлөх вэ')[0], ['Нийт хэд төлөх вэ'])
        self.assertEqual(message_parts.opening('за яахав, элссэн бол Япон руу заавал явах уу'), 'элссэн бол Япон руу заавал явах уу')

    def test_one_plain_question_is_left_alone(self):
        for text in ('Номын сан хэдэн цагт ажилладаг вэ?', 'элсэлтийн шалгалт хэзээ болох вэ', 'Компьютерын ухааны тэнхимийн эрхлэгч хэн бэ?', 'баярлалаа', ''):
            self.assertIsNone(message_parts.read(text), text)


class CalledTests(unittest.TestCase):
    def test_whom_the_visitor_speaks_to_is_no_question(self):
        import message_parts
        self.assertEqual(message_parts.read('Амралтын өдрүүд дуусаад хэдний өдрөөс ажиллах вэ, миний охин?').questions, ['Амралтын өдрүүд дуусаад хэдний өдрөөс ажиллах вэ'])
        self.assertEqual(len(message_parts.read('Төлбөр хэд вэ, миний охин сурч болох уу?').questions), 2)
        self.assertEqual(message_parts.opening('чи өөрөө юу гэж бодож байна, япон явах нь дээр үү'), 'япон явах нь дээр үү')
        self.assertEqual(message_parts.opening('чи юу гэж бодож байна?'), 'чи юу гэж бодож байна?')


if __name__ == '__main__':
    unittest.main()
