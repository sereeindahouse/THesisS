"""Crisis wording gets help lines before any other route (2026-12-17 audit)."""
import unittest

import safety_support


class CrisisWordingTests(unittest.TestCase):
    def test_crisis_wordings_are_recognised(self):
        for text in ('Амиа хорлох бодол төрөөд байна, хэнд хандах вэ', 'Амьдрах хүсэл алга болчихлоо',
                     'үхмээр санагдаад байна', 'Өөрийгөө гэмтээмээр байна', 'ami horlomoor baina', 'ami horlomoor bn', 'ами хорлоомор бн',
                     'амьдрахыг хүсэхгүй байна', 'I want to kill myself', 'амьдармааргүй байна', 'үхэхийг хүсэж байна',
                     'амьдралаас залхсан', 'амьдрал утгагүй санагдаж байна', 'өөрийгөө алмаар байна',
                     'үхвэл дээр юм шиг санагдаад байна', 'амиахорлохоор шийдсэн', 'амиа-хорлох бодол',
                     'амиа бүрэлгэмээр байна', 'гараа зүсмээр байна', 'дүүжлэх гэж байна', 'I want to die',
                     'amiaa horlomoor bna', 'amidrah husel alga', 'uhmer bn', 'amidarmaargui bn',
                     'ami xorloh bodol turj baina', 'амьдрахаа болимоор байна',
                     'гэр бүлээсээ болоод амьдрахаа болимоор байна', 'Надад амьдрахаа болих бодол төрөөд байна',
                     'амиаа хорлох бодол төрөөд байна', 'амьдрахаас залхаж байна', 'өөрийгөө алчихмаар байна',
                     'өөрийгөө алъя гэж бодож байна', 'гараа зүсдэг болсон, хэнд хандах вэ', 'амьдрах ямар ч хүсэл алга',
                     'amidraas zalhsan', 'amidralaas zalhsan', 'amidral utgagui sanagdaj bna', 'ooriigoo horlomoor bna',
                     'oorii alahiig husej baina', 'amidrah ymar ch husel alga', 'amidarmargui bn', 'uhchihmeer bn',
                     'үхчихвэл амар байх даа', 'дээрээс үсэрмээр байна', 'амьд явах утгагүй санагдаж байна', 'энэ ертөнцөөс явмаар байна', 'амьдраад ч яах вэ',
                     'uhchih yumsan', 'uhvel deer', 'garaa zusdeg bolson', 'намайг шоолдог'):
            with self.subTest(text=text):
                self.assertTrue(safety_support.crisis_question(text))

    def test_school_questions_are_not_taken(self):
        for text in ('Дотуур байр байдаг уу', 'Амьдрах байр хаана вэ', 'Сэтгэл зүйч хаана байдаг вэ',
                     'Амины орон сууц', 'Хичээл хэдэн цагт эхлэх вэ', 'Үнэ төлбөргүй юу',
                     'Дотуур байранд амьдрахаа болих бол хэнд мэдэгдэх вэ?', 'Дотуур байранд амьдрахаа больё гэвэл яах вэ',
                     'Хөдөөнөөс ирсэн бол хаана амьдрахаа бол өөрөө шийдэх үү?', 'дотуур байранд амьдрах дургүй',
                     'өлсөөд үхэх гэж байна, цайны газар хаана вэ', 'инээгээд үхэх гэж байна', 'гараа зүсчихлээ эмч хаана вэ',
                     'хувцас дүүжлэх газар байна уу', 'зургийг дүүжлэх гэж байна', 'aminii oron suuts',
                     'өлсөж үхэх гэж байна, цайны газар хаана вэ', 'ядарч үхэх гэж байна, амралт хэзээ вэ',
                     'халуунд үхэх гэж байна, ус хаанаас авах вэ', 'үхмээр гоё юм аа, энэ байр хаана вэ',
                     'гараа зүсэж орхилоо, эмч хаана вэ', 'uuriin alba haana ve', 'amidrah bair',
                     'цонхоор үсэрсэн бөмбөг', 'дотуур байранд амьдраад яах вэ', 'энд амьдраад хаана ажиллах вэ', 'өндрөөс үсрэх тэмцээн'):
            with self.subTest(text=text):
                self.assertFalse(safety_support.crisis_question(text))

    def test_answer_names_the_lines_and_the_given_room(self):
        text = safety_support.crisis_answer('10-р давхар, 1001 тоот')
        for part in ('103', '1800-2000', '108', '1001 тоот'):
            self.assertIn(part, text)
        self.assertNotIn('1001', safety_support.crisis_answer(None))


if __name__ == '__main__':
    unittest.main()
