"""The referral layer adds "where to ask" only to unanswered results."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from referral import attach_referral, load_referral, load_topic_rules, topic_of  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RULES = [{'exact_path': '/elselt', 'topic_id': 'admissions'},
         {'path_prefix': '/career', 'topic_id': 'career'}]
REFERRAL = {'enabled': True, 'general': {'text_mn': 'Ресепшнээс асууна уу.', 'source': {'url': 'x'}},
            'topic_offices': {'approved': False, 'map': {'admissions': 'Сургалтын алба'}}}


class ReferralTest(unittest.TestCase):
    def test_unanswered_result_gets_general_referral_in_message(self):
        result = attach_referral({'answer': None, 'message': 'Олдсонгүй.'}, REFERRAL)
        self.assertEqual(result['message'], 'Олдсонгүй. Ресепшнээс асууна уу.')
        self.assertIsNone(result['referral']['office'])

    def test_answered_or_clarifying_results_are_unchanged(self):
        answered = {'answer': 'Тийм.', 'message': None}
        self.assertNotIn('referral', attach_referral(dict(answered), REFERRAL))
        clarifying = {'answer': None, 'clarification': {'question': 'Аль хөтөлбөр?'}, 'message': ''}
        self.assertNotIn('referral', attach_referral(dict(clarifying), REFERRAL))

    def test_office_named_only_after_school_approval(self):
        result = {'answer': None, 'message': '', 'related_sources': [{'url': 'https://nmct.edu.mn/elselt'}]}
        self.assertIsNone(attach_referral(dict(result), REFERRAL, rules=RULES)['referral']['office'])
        approved = dict(REFERRAL, topic_offices=dict(REFERRAL['topic_offices'], approved=True))
        out = attach_referral(dict(result), approved, rules=RULES, locate=lambda name: '406 өрөө, 4-р давхар')
        self.assertEqual(out['referral']['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)')
        self.assertEqual(out['referral']['office_source'], 'source_topic')
        self.assertTrue(out['message'].startswith('Лавлах газар: Сургалтын алба'))

    def test_question_words_choose_the_office_before_related_pages(self):
        # 11/17 probe: «Төлбөрөө хэсэгчлэн төлж болох уу?» retrieved the career page; the
        # question itself names the topic.
        config = load_referral(ROOT)
        rooms = {'Санхүүгийн алба': '804 өрөө, 8-р давхар', 'Номын сан': '1006 өрөө, 10-р давхар',
                 'Сургалтын алба': '406 өрөө, 4-р давхар',
                 'Гадаад харилцаа, карьер хөгжлийн төв': '1007 өрөө, 10-р давхар'}

        def refer(query, locate=rooms.get):
            result = {'answer': None, 'message': 'Олдсонгүй.', 'query': query,
                      'related_sources': [{'url': 'https://nmct.edu.mn/career-center'}]}
            return attach_referral(result, config, rules=load_topic_rules(ROOT), locate=locate)['referral']

        payment = refer('Төлбөрөө хэсэгчлэн төлж болох уу?')
        self.assertEqual(payment['office'], 'Санхүүгийн алба (804 өрөө, 8-р давхар)')
        self.assertEqual(payment['office_source'], 'question')
        self.assertIs(payment['office_reviewed'], False)
        self.assertNotIn('ресепшний ажилтнаас', payment['text'])
        self.assertIn('info@nmct.edu.mn', payment['text'])
        self.assertEqual(refer('Номын сангаас нэг удаад хэдэн ном зээлж болох вэ?')['office'],
                         'Номын сан (1006 өрөө, 10-р давхар)')
        self.assertEqual(refer('Дадлагын гэрээг хаана бүртгүүлэх вэ?')['office'],
                         'Гадаад харилцаа, карьер хөгжлийн төв (1007 өрөө, 10-р давхар)')
        self.assertEqual(refer('2-р курст шилжиж орж болох уу?')['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)')
        # 12/15, the user's seminar chat: assessment, regulations and credits got the general phone; a student's matter
        # with no other rule goes to the training office (the user: «оюутан бол сургалтын алба»).
        for query in ('оюутныг хэрхэн үнэлдэг вэ', 'үнэлгээний журам байдаг уу', 'Голч дүн хэдээс дээш байх ёстой вэ?',
                      'дэд баклавр авахад хэдэн кредит хэрэгтэй вэ', 'Оюутан чөлөөний хуудсаа хаанаас авах вэ'):
            self.assertEqual(refer(query)['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)', query)
        # the earlier rules still win: the dormitory's rules are the student office's, a fee is finance's.
        self.assertNotEqual(refer('Дотуур байрны журам ямар вэ?')['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)')
        self.assertEqual(refer('Оюутны төлбөр хэзээ төлөх вэ?')['office'], 'Санхүүгийн алба (804 өрөө, 8-р давхар)')
        # 12/04 (user): a language lesson's hours, year and level are the training office's, not the career centre's;
        # going to Japan (work, transfer, exchange, scholarship) stays with the career centre.
        for lesson in ('Япон хэл хэдэн цаг үздэг вэ', 'Япон хэл хэддүгээр курсээс үздэг вэ?',
                       'Япон хэл төгсөхдөө ямар түвшинтэй төгсдөг вэ?', 'Англи хэл хэдэн цаг үздэг вэ?'):
            self.assertEqual(refer(lesson)['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)', lesson)
        for abroad in ('Японд ажиллахад япон хэлний ямар түвшин хэрэгтэй вэ?', 'Япон хэлний тэтгэлэг байдаг уу',
                       'Японы их сургуульд дэвшихэд япон хэлний ямар түвшин хэрэгтэй вэ?',
                       'Япон руу солилцоогоор явах талаар хаанаас асуух вэ?'):
            self.assertEqual(refer(abroad)['office'], 'Гадаад харилцаа, карьер хөгжлийн төв (1007 өрөө, 10-р давхар)', abroad)
        # Job applications and interviews: the training office (the user's decision of 2026-11-18; no office
        # was named before), and the related career page is not used.
        job = refer('Ажлын байрны анкетыг хаана өгөх вэ?')
        self.assertEqual(job['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)')
        self.assertEqual(refer('Ажлын ярилцлагад ирсэн, хэдэн давхарт очих вэ?')['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)')
        # Review (round 4): the question's own office holds even if page topics are ever switched on.
        approved = dict(config, topic_offices=dict(config['topic_offices'], approved=True))
        result = {'answer': None, 'message': '', 'query': 'Ажлын байрны анкетыг хаана өгөх вэ?',
                  'related_sources': [{'url': 'https://nmct.edu.mn/career'}]}
        self.assertEqual(attach_referral(result, approved, rules=load_topic_rules(ROOT),
                                         locate=rooms.get)['referral']['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)')
        # An office missing from the school's room table is never named.
        self.assertIsNone(refer('Төлбөрөө хэсэгчлэн төлж болох уу?', locate=lambda name: None)['office'])
        self.assertIsNone(refer('Сайн байна уу')['office'])
        # «төлөв» (state) and «англи» are not «төл…»/«анги» topics.
        self.assertIsNone(refer('Бүртгэлийн төлөв?', locate=lambda name: None)['office'])
        self.assertIsNone(refer('Англи улсад хэн амьдардаг вэ?')['office'])
        # 12/04: a language lesson is the training office's (before: no office for English, the career centre for Japanese).
        self.assertEqual(refer('Англи хэлний түвшин хэд вэ?')['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)')

    def test_a_named_office_is_its_own_referral(self):
        # «Сургалтын алба хэдэн цагт ажилладаг вэ?»: hours are not recorded; the office itself is the place.
        config = load_referral(ROOT)
        result = {'answer': None, 'message': 'Цаг бүртгэгдээгүй.', 'query': 'Сургалтын алба хэдэн цагт ажилладаг вэ?'}
        referral = attach_referral(result, config, locate={'Сургалтын алба': '406 өрөө, 4-р давхар'}.get)['referral']
        self.assertEqual(referral['office'], 'Сургалтын алба (406 өрөө, 4-р давхар)')

    def test_topic_rules_and_project_config(self):
        self.assertEqual(topic_of('https://nmct.edu.mn/career/jobs?page=2', RULES), 'career')
        self.assertIsNone(topic_of('https://nmct.edu.mn/unknown', RULES))
        config = load_referral(ROOT)
        self.assertIsNotNone(config)
        self.assertIs(config['topic_offices']['approved'], False)  # related pages are unreliable
        self.assertIs(config['question_offices']['reviewed'], False)  # agent's guess, not the school's
        self.assertTrue(load_topic_rules(ROOT))
        self.assertIsNone(load_referral(ROOT / 'missing'))


class ConversationTests(unittest.TestCase):
    def test_thanks_and_who_are_you(self):
        # Round 9: «Баярлалаа» was greeted again; «Та хэн бэ?» got an internship page.
        from rag_runtime import ChatRAG

        def reply(text):
            return next((message for pattern, message in ChatRAG.CONVERSATION if pattern.fullmatch(text)), None)
        self.assertTrue(reply('баярлалаа').startswith('Зүгээр ээ!'))
        self.assertTrue(reply('их баярлалаа').startswith('Зүгээр ээ!'))
        self.assertTrue(reply('сайн байна уу').startswith('Сайн байна уу!'))
        for text in ('та хэн бэ', 'чи юу хийж чадах вэ', 'юу асууж болох вэ'):
            with self.subTest(text=text):
                self.assertTrue(reply(text).startswith('Би Шинэ Монгол технологийн коллежийн ресепшний туслах.'))
        self.assertIsNone(reply('захирал хэн бэ'))
        # A greeting gets no «where to ask» line.
        result = dict(route='D', reason_code='conversation_help', message='Зүгээр ээ!', query='Баярлалаа')
        self.assertEqual(attach_referral(dict(result), load_referral(ROOT)), result)


class OutOfScopeTests(unittest.TestCase):
    def test_clock_weather_arithmetic_and_general_knowledge(self):
        # Round 13: these were answered with a school page (an admission timeline, an aviation news item).
        from rag_runtime import ChatRAG

        def outside(text):
            return bool(ChatRAG.OUT_OF_SCOPE.fullmatch(' '.join(text.casefold().split()).strip(' ?!.')))
        for text in ('Одоо хэдэн цаг болж байна?', 'Цаг агаар ямар байна?', '2+2 хэд вэ?',
                     'Улаанбаатар хотын хүн ам хэд вэ?', 'Монгол улсын ерөнхийлөгч хэн бэ?'):
            with self.subTest(text=text):
                self.assertTrue(outside(text))
        for text in ('Хичээл хэдэн цагт эхэлдэг вэ?', 'Номын сан хэдэн цагт ажилладаг вэ?', '2-р курс хэдэн цагт хичээлтэй вэ?',
                     'Захирал хэн бэ?', 'Цаг агаарын улмаас хичээл цуцлагдах уу?', 'Дотуур байрны өрөө хэдэн хэмжээтэй вэ?',
                     'Монгол улсын Ерөнхийлөгчийн тэтгэлэгт хамрагдах боломжтой юу?', '2026-2027', '11/20'):
            with self.subTest(text=text):
                self.assertFalse(outside(text))
        result = dict(route='D', reason_code='out_of_scope', message=ChatRAG.SCOPE_MESSAGE, query='Цаг агаар ямар байна?')
        self.assertEqual(attach_referral(dict(result), load_referral(ROOT)), result)


    def test_the_school_handbook_is_a_training_office_matter(self):
        # 12/21 (board meaning-20): a student matter goes to the training office, not only the general contact.
        result = attach_referral({'answer': None, 'message': 'Олдсонгүй.', 'query': 'Сургуулийн гарын авлага хаанаас авах вэ?'},
                                 load_referral(ROOT), locate=lambda name: '4-р давхар, 406 тоот')
        self.assertEqual(result['referral']['office'], 'Сургалтын алба (4-р давхар, 406 тоот)')


    def test_the_calendar_and_a_parents_meeting_are_training_office_matters(self):
        # 12/23 (blind review): «Зуны амралт хэзээ вэ?» named no office; opening hours on a day off still name none.
        office = lambda q: attach_referral({'answer': None, 'message': 'Олдсонгүй.', 'query': q}, load_referral(ROOT),
                                           locate=lambda name: '4-р давхар')['referral']['office']
        for query in ('Зуны амралт хэзээ вэ?', '2-р улирал хэзээ эхлэх вэ?', 'Эцэг эх уулзалт хэзээ болдог вэ?'):
            self.assertEqual(office(query), 'Сургалтын алба (4-р давхар)', query)
        self.assertEqual(office('Амралтын өдөр номын сан ажилладаг уу?'), 'Номын сан (4-р давхар)')
        self.assertIsNone(office('Амралтын өдөр ажилладаг уу?'))

    def test_an_office_whose_place_the_message_tells_is_not_named_again(self):
        # 12/23 («Сургалтын албаны утас?»): the same office and room stood twice in one reply.
        told = 'Сургалтын алба — тусдаа утасны дугаар бүртгэлд алга. Сургалтын алба: 4-р давхар, 406 тоот.'
        result = attach_referral({'answer': None, 'message': told, 'query': 'Сургалтын албаны хичээлийн хуваарийн утас?'},
                                 load_referral(ROOT), locate=lambda name: '4-р давхар, 406 тоот')
        self.assertEqual(result['referral']['office'], 'Сургалтын алба (4-р давхар, 406 тоот)')
        self.assertEqual(result['message'].count('406 тоот'), 1)
        self.assertIn('Сургуулийн ерөнхий утас', result['message'])

    def test_a_scholarship_application_place_is_the_career_centre(self):
        # 12/21 (g5-followups): «Тэтгэлэг хаана өгөх вэ?» — the scholarship page is the career centre's; no invented place.
        office = lambda q: attach_referral({'answer': None, 'message': 'Олдсонгүй.', 'query': q}, load_referral(ROOT),
                                           locate=lambda name: '10-р давхар')['referral']['office']
        self.assertEqual(office('Тэтгэлэг хаана өгөх вэ?'), 'Гадаад харилцаа, карьер хөгжлийн төв (10-р давхар)')
        # Another paper stays with the training office.
        self.assertEqual(office('Чөлөөний материалаа хаана өгөх вэ?'), 'Сургалтын алба (10-р давхар)')


if __name__ == '__main__':
    unittest.main()
