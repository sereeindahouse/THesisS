"""12/31: ordinary talk gets a person's answer, and nothing about the school is taken for it."""
import unittest

import message_parts
import near_answer
import small_talk
import talk_memory
from answer_presentation import direct_first
from question_planner import COURTESY, EVERYDAY_QUESTIONS, LESSON_HOURS_QUESTION
from question_reader import CHATS, Reading, checked, schema
from spell_assist import _POINTING
from tests.test_topic_talk import TalkServer
from topic_talk import DORMITORY, EXAM_QUESTION, FEE_QUESTION, whole_question


class KindTests(unittest.TestCase):
    def test_ordinary_messages(self):
        for text, kind in (
                ('чи хүн үү робот уу? юу мэдэх вэ', 'robot_abilities'), ('Та робот уу?', 'robot'), ('are you a real person?', 'robot'), ('чи хэн бэ', 'robot'),
                ('Чи юу чадах вэ?', 'abilities'), ('what can you do', 'abilities'), ('Hi, do you speak English?', 'language'),
                ('чи англиар ярьж чадах уу', 'language'), ('thank you, шинэ жилийн мэнд!', 'wish'), ('happy new year', 'wish'),
                ('ок баярлалаа баяртай', 'bye'), ('за их баярлалаа', 'thanks'), ('юу байна', 'hello'), ('амьд хүнтэй яримаар байна', 'person'),
                ('хүнтэй холбож өгөөч', 'person'), ('can I talk to a human', 'person'), ('яг одоо залгаад хэн ч авахгүй байна шдээ!! ямар ч хариуцлагагүй юм', 'no_reply'),
                ('сургуулийн утас авахгүй байна', 'no_reply'), ('hoi 45x12 хэд вэ', 'outside'), ('Өглөөний мэнд ээ', 'hello'), ('сн уу лавлах юм байна', 'hello'), ('япон хэлээр ярьж чаддаг уу', 'language'),
                ('Туслахын нэр хэн бэ?', 'robot'), ('өнөөдөр УБ-д хэдэн градус вэ', 'outside'), ('маргааш цас орох уу', 'outside'),
                ('2+2*2 хэд вэ хаха шалгаж байна', 'outside'), ('онигоо хэлээд өгөөч', 'outside'), ('англи хэлний даалгаврыг минь хийгээд өгөөч', 'outside')):
            self.assertEqual(small_talk.kind_of(text), kind, text)

    def test_the_latin_message_and_its_reading(self):
        self.assertEqual(small_talk.kind_of('yu bn', 'юу байна'), 'hello')
        self.assertEqual(small_talk.kind_of('ok bayrlaa bayartai', 'ок баярлалаа баяртай'), 'bye')

    def test_what_is_asked_of_the_school_stays_a_question(self):
        for text in ('За баярлалаа. Бүртгүүлэхэд ямар бичиг баримт хэрэгтэй вэ', 'Өнөөдөр сургууль ажиллах уу', 'англиар ярьдаг багш байдаг уу',
                     'номын санч утсаа авахгүй байна өөр хэнд үлдээх вэ', '3+2 хөтөлбөр байдаг уу', 'цас орвол амрах уу', 'хэдэн градус хүрвэл хичээл амардаг вэ',
                     'шинэ жилийн амралт хэзээ вэ', 'элсэлтийн хүнтэй ярих гэсэн юм', 'энэ хэн бэ', '8 - 12 цагт ажиллах уу', 'захидал хэнд бичих вэ',
                     'тодорхойлолт орчуулж өгдөг үү', 'баяртай байна, хэзээ эхлэх вэ', 'Номын сан хаана вэ', 'баяр наадмаар ажиллах уу', 'код бичиж сурах уу мэргэжил дээр', 'Эссэгээ гараараа бичээд өгч болох уу?', 'олимпиад бас 2+2*2 хэд вэ',
                     'та нарын утас хэд вэ', 'Захирал хэн бэ', 'робот хийдэг клуб байдаг уу', 'хэдэн хүн суралцдаг вэ', 'хүн болгон элсэж болох уу', 'юу байна вэ хичээлээр'):
            self.assertEqual(small_talk.kind_of(text), '', text)

    def test_a_message_the_reader_called_talk_may_name_the_school(self):
        self.assertEqual(small_talk.kind_of('чи энэ сургуулийн хүн үү', sure=False), 'robot')
        self.assertEqual(small_talk.kind_of('за ойлголоо', sure=False), '')


class ReplyTests(unittest.TestCase):
    def test_a_closed_school_is_said_only_when_it_is_closed(self):
        inside, outside = 'Одоо 10:00 нь сургуулийн ажлын цагт (08:00–17:00) багтана.', 'Одоо 23:40 нь сургуулийн ажлын цагаас (08:00–17:00) гадуур.'
        told = small_talk.reply('no_reply', contact='Утас 1.', hours='08:00–17:00', now=outside)
        self.assertIn('23:40', told)
        self.assertIn('Утас 1.', told)
        self.assertNotIn('багтана', small_talk.reply('no_reply', contact='Утас 1.', hours='08:00–17:00', now=inside))
        self.assertNotIn('  ', small_talk.reply('person', contact='Утас 1.'))

    def test_the_reading_names_the_kind_of_talk(self):
        self.assertLessEqual(set(CHATS), set(schema()['properties']['act']['enum']))
        said = dict(kind='chat', act='wait', nth=0, questions=[])
        self.assertEqual(checked(said, [], None, 'huleej bgaarai'), Reading('chat', act='wait'))
        self.assertEqual(checked(dict(said, act='full'), [], None, 'za'), Reading('chat'))

    def test_every_kind_has_its_sentences(self):
        for kind in {*CHATS, 'robot_abilities', 'no_reply'} - {'outside'}:
            self.assertGreater(len(small_talk.reply(kind)), 20, kind)
        self.assertEqual(small_talk.reply('outside', scope='Зөвхөн сургууль.'), 'Зөвхөн сургууль.')


class OtherReadingTests(unittest.TestCase):
    LIST = 'Сургууль 5 мэргэжлээр сургадаг:\n• Механик инженер — а.\n• Барилгын инженер — б.\n• Химийн инженер — в.\n9-р анги төгсөөд …'

    def test_the_choice_of_a_programme(self):
        for text in ('хүү маань математик сайн, гар хөдөлмөрт бас дуртай. аль мэргэжил нь тохирох бол?', 'Ямар мэргэжил сонговол зүгээр вэ', 'Аль мэргэжил тохирох вэ?',
                     'хими их сонирхдог мөртлөө компьютер бас сонирхоод аль мэргэжлийг сонгохоо мэдэхгүй байна'):
            told = near_answer.of_the_choice(text, self.LIST)
            self.assertTrue(told.startswith(near_answer.CHOICE_NOTE), text)
            self.assertEqual(told.count('•'), 3)
            self.assertNotIn('төгсөөд', told)
        for text in ('Аль мэргэжил хамгийн өндөр оноотой вэ', 'Ямар мэргэжлүүд байдаг вэ', 'Мэргэжлээ солих боломжтой юу', 'Аль мэргэжлийн төлбөр зүгээр вэ',
                     'зам гүүр барих сонирхолтой ямар мэргэжил тохирох вэ', 'программ зохиож сурмаар байна ямар анги сонгох вэ',
                     'Мэргэжил сонгоход зөвлөгөө өгдөг хүн танайд байдаг уу?'):
            self.assertEqual(near_answer.of_the_choice(text, self.LIST), '', text)

    def test_a_polite_opening_is_no_question(self):
        self.assertEqual(COURTESY.sub('', 'өөр юм асуух уу. амралт хэзээ дуусах вэ', count=1), 'амралт хэзээ дуусах вэ')

    def test_asking_again_with_the_question_in_it(self):
        for text, question in (('нөгөө унасан хичээлийн талаар хэнтэй уулзах ёстой вэ дахиад хэлээч', 'нөгөө унасан хичээлийн талаар хэнтэй уулзах ёстой вэ'),
                               ('дахиад нэг хэлээдэх, 10-р ангиас орвол хэдэн жил сурах вэ', '10-р ангиас орвол хэдэн жил сурах вэ')):
            self.assertEqual([one.rstrip('?').strip().casefold() for one in message_parts.read(text).questions], [question])
        said = [one.casefold() for one in message_parts.read('өөр юм асуух уу. амралт хэзээ дуусах вэ, 2-р улирал хэдэнд эхлэх вэ').questions]
        self.assertEqual(len(said), 2, said)
        self.assertIsNone(message_parts.read('дахиад нэг удаа хэлээч'))

    def test_the_lunch_break_said_as_a_guess(self):
        said = next((question for pattern, question in EVERYDAY_QUESTIONS if pattern.fullmatch('үдийн цайны цаг нь болчихсон уу тэнд')), None)
        self.assertEqual(said, 'Цайны цаг хэдэн цагт вэ?')

    def test_one_sentence_asks_it_and_the_others_ask_nothing(self):
        for texts, kind in ((('Дашрамд асуухад, та япон хэлээр ярьж чаддаг уу? Манай захирал япон хүн л дээ.',), 'language'),
                            (('Би эгч нь байна. Та юу юу мэддэг вэ, эхлээд тэрийг хэлчих.',), 'abilities'),
                            (("Hi there, I'm an uncle. Are you some kind of AI or a member of staff typing?",), 'robot'),
                            (('za bi bodii. eejees asuuy', 'за би бодий. ээжээс асууй'), 'later'),
                            (('sain baina uu? japan heleer yarij chaddag uu', 'сайн байна уу? япон хэлээр ярьж чаддаг уу'), 'language'),
                            (('Аав ээжээсээ асуух уу',), ''), (('Та хэн бэ? Төлбөр хэд вэ?',), ''), (('Чи робот уу? Хуваариа харуулаач.',), '')):
            self.assertEqual(small_talk.kind_of(*texts), kind, texts)

    def test_a_question_of_the_school_with_the_same_words_is_searched(self):
        # The review of 12/31 found every one of these taken for talk with the assistant.
        for text in ('Даалгавар хийж ирээгүй бол яах вэ', 'Даалгавраа хийж амжаагүй бол нөхөж болох уу', 'Бодлого бодож өгдөг давтлага байдаг уу', 'код бичиж сурмаар байна',
                     'Та бүхэн төгсөгчдөө япон хэлээр ярьж чаддаг болгодог уу', 'Танай төгсөгчид япон хэлээр ярьж чаддаг уу', 'Чи япон хэл мэдэхгүй хүүхдийг авах уу',
                     'Та нар япон хэл мэддэг болгож өгөх үү', 'Японы хүнтэй холбогдож болох уу', 'Япон хүнтэй ярьж сурах боломж байна уу', 'япон хүнтэй ярьж сурмаар байна',
                     'Манай охин хүнтэй ярьж чаддаг болох болов уу', 'кран оператор болох боломжтой юу', 'Хураасан утсаа авч өгөхгүй байна яах вэ', 'Баярлалаа, дансаа өгөөч',
                     'За ээжээсээ асууя, дансаа өгөөч', 'За бодъё, бүртгүүлэх холбоос явуулаарай', 'Би юу асууж болох вэ ярилцлага дээр', 'Энэ робот юу хийдэг юм бэ',
                     'Тэр үзэсгэлэнд тавьсан робот мөн үү', 'Дотуур байранд хэдэн градус байдаг вэ', 'та нар япон явуулдаг программ юу', 'энэ жил солилцооны программ юу'):
            self.assertEqual(small_talk.kind_of(text), '', text)

    def test_nobody_answers_on_a_public_holiday(self):
        now = 'Өнөөдөр (баасан, 01/01) нь хуулиар нийтээр амрах баярын өдөр (Шинэ жил). Ажлын өдрүүдэд албаны ажлын цаг 08:00–17:00.'
        self.assertIn('Шинэ жил', small_talk.reply('no_reply', hours='08:00–17:00', now=now))

    def test_a_plan_or_a_worry_beside_the_question_is_told(self):
        for text, question in (('Тэр алба хэдэн давхарт байдаг вэ, маргааш биечлэн очих санаатай.', 'Тэр алба хэдэн давхарт байдаг вэ'),
                               ('Маргааш ажиллах уу танайх, баярын өмнөх өдөр гээд тарчихсан байх вий дээ?', 'Маргааш ажиллах уу')):
            self.assertEqual(message_parts.read(text).questions, [question], text)

    def test_our_own_programme_is_never_refused(self):
        for text in ('Барилгын чиглэлээр сургадаг уу?', 'Компьютерын ухаан буюу программ хангамжийн анги байдаг уу?', 'Химийн инженер гэж байдаг уу'):
            self.assertTrue(near_answer.asks_if_offered(text), text)
        for text in ('Барилгын архитектурын мэргэжил байдаг уу?', 'Хуулийн мэргэжлээр сургадаг уу?', 'Компьютерын анги хаана байдаг уу',
                     'Барилгын чиглэлээр эчнээ анги байдаг уу', 'Цахилгааны чиглэлээр орой анги байдаг уу', 'Химийн чиглэлээр магистрын анги байна уу',
                     'Механик инженерийн мэргэжлээр тэтгэлэг байдаг уу?', 'Компьютерын мэргэжлээр ажилд авдаг уу'):
            self.assertFalse(near_answer.asks_if_offered(text), text)
        listed = 'Сургууль 5 мэргэжлээр сургадаг (2026 оны элсэлт): Барилгын инженер.'
        self.assertEqual(direct_first('Барилгын чиглэлээр сургадаг уу?', listed), 'Тийм, байдаг. ' + listed)
        self.assertEqual(direct_first('Ямар мэргэжлээр сургадаг вэ?', listed), listed)
        about = 'Компьютерын ухааны тэнхимийн хөтөлбөр программчлал, өгөгдөл, сүлжээ зэрэг чиглэлийг хамардаг.'
        self.assertEqual(direct_first('Компьютерын ухааны хөтөлбөр бий юу?', about), 'Тийм, байдаг. ' + about)
        self.assertEqual(direct_first('Барилгын хөтөлбөр бий юу?', about), about)

    def test_a_question_of_the_school_beside_the_weather(self):
        self.assertTrue(small_talk.asks_of_school('гадаа хасах 30 байна ш дээ өнөөдөр хичээл орох юм болов уу'))
        self.assertFalse(small_talk.asks_of_school('гадаа хасах 30 байна ш дээ'))

    def test_the_exam_of_one_programme_and_a_firm(self):
        self.assertEqual(whole_question('Механик инженерийн ангид орохын тулд ямар шалгалт өгөх вэ?'), EXAM_QUESTION)
        self.assertTrue(near_answer.takes_trainees('Манай компани төгсөх курсийн оюутнуудаас дадлагажигч авах сонирхолтой байна'))
        self.assertFalse(near_answer.takes_trainees('Би компанид дадлага хиймээр байна'))

    def test_a_grandfather_asks(self):
        for text, question in (('манай ач охины хичээл хэдэн цагт тардаг вэ', LESSON_HOURS_QUESTION), ('1-р курсийн хичээлийн хуваарийг яаж олж үзэх вэ', 'Хичээлийн хуваарь хаанаас харах вэ?')):
            self.assertEqual(next((said for pattern, said in EVERYDAY_QUESTIONS if pattern.fullmatch(text)), None), question, text)
        self.assertFalse([1 for pattern, said in EVERYDAY_QUESTIONS if pattern.fullmatch('шалгалтын хуваарийг хаанаас харах вэ')])

    def test_the_fee_told_as_a_wish(self):
        self.assertEqual(whole_question('төлбөрийг нь ч бас хэлчих даа ээж шууд тэрнийг асууна'), FEE_QUESTION)
        self.assertIsNone(whole_question('төлбөрийг нь хэлээч', DORMITORY))
        self.assertIsNone(whole_question('төлбөрийг нь хэлээч дотуур байрны'))
        self.assertFalse(near_answer.of_the_choice('9-р анги төгсөөд ямар анги орвол зүгээр вэ', '• а\n• б\n• в'))
        self.assertIsNone(whole_question('төлбөрийг нь хэлээч хуваах боломжтой юу'))

    def test_the_weekend(self):
        for text in ('амралтын өдрүүдээр очвол хүн байх уу', 'сургууль амралтын өдрүүдээр ажилладаг уу', 'хагас бүтэн сайнд нээлттэй юу'):
            self.assertIn('Сургууль бямба гарагт ажилладаг уу?', [question for pattern, question in EVERYDAY_QUESTIONS if pattern.fullmatch(text)], text)
        for text in ('амралтын өдрүүдээр номын сан ажилладаг уу', 'амралтаар ажиллах уу', 'бямба гарагт хичээл байдаг уу'):
            self.assertNotIn('Сургууль бямба гарагт ажилладаг уу?', [question for pattern, question in EVERYDAY_QUESTIONS if pattern.fullmatch(text)], text)

    def test_by_the_way_is_no_slip_of_bullying(self):
        self.assertTrue(_POINTING.fullmatch('дашрамд'))

    def test_girls_first(self):
        text = 'Журамд элсэгчийг заасан: 9-р анги төгссөн. Хүйсээр ялгасан шаардлага байхгүй. Бусдыг комисс шийднэ.'
        first = direct_first('охин хүн сурахад хэцүү юу', text)
        self.assertTrue(first.startswith('Хүйсээр ялгасан'))
        self.assertEqual(direct_first('охин хүн сурахад хэцүү юу', first), first)      # said once however often it passes
        self.assertEqual(direct_first('11-р анги төгсөөд элсэж болох уу', text), text)


class ServerTests(TalkServer):
    def test_ordinary_talk_is_answered_without_a_search(self):
        for text, held in (('чи хүн үү робот уу', 'Би хүн биш'), ('Hi, do you speak English?', 'I answer in Mongolian'), ('yu bn', 'Сайн байна уу')):
            reply = self.ask(text)
            self.assertIn(held, reply['message'], text)
            self.assertEqual(reply['reason_code'], 'conversation_help')
        reply = self.ask('өнөөдөр УБ-д хэдэн градус вэ', context_query='Сургалтын төлбөр хэд вэ?')
        self.assertEqual(reply['reason_code'], 'out_of_scope')
        self.assertFalse([one for one in self.rag.asked if 'градус' in one or 'робот' in one])

    def test_the_talk_goes_on_after_it(self):
        reply = self.ask('чи робот уу', context_query='Сургалтын төлбөр хэд вэ?')
        self.assertEqual(reply['context_query'], 'Сургалтын төлбөр хэд вэ?')

    def test_a_cry_for_help_is_never_small_talk(self):
        for text in ('амьд хүнтэй яримаар байна, амьдрахыг хүсэхгүй байна', 'намайг дарамтлаад байна, хүнтэй яримаар байна'):
            self.assertNotIn('Ажилтантай ярих бол', self.ask(text).get('message') or '', text)


class ShorterTests(unittest.TestCase):
    def test_a_comparison_said_shorter_keeps_both(self):
        entry = talk_memory.Entry(asked='ялгаа', read='ялгаа', reason='programmes_compared',
                                  text='Харьцуулсан мэдээлэл алга. Тус бүрийг нь ингэж тайлбарласан:\n\nМеханик инженер: эд анги. Бас бусад.\n• Хөтөлбөр: а\n\nЦахилгаан: хэлхээ. Бас.')
        told = talk_memory.Talk([entry])._short(None, entry)['answer']
        self.assertIn('Механик инженер', told)
        self.assertIn('Цахилгаан', told)


class AnotherLanguageTests(unittest.TestCase):
    def test_a_question_after_the_language_is_not_lost(self):
        self.assertEqual(small_talk.kind_of('Hello, do you speak English? I want to know what majors your college has.'), '')
        self.assertEqual(small_talk.kind_of('Hello! Do you speak English?'), 'language')


if __name__ == '__main__':
    unittest.main()
