"""Round g6 (2026-12-21): the newest school news reach the answer base (tools/capture_news_snapshot.py) and a named
partner is looked up in the saved pages. INVENTED pages only: no network, no school data, no model."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

import capture_news_snapshot as capture  # noqa: E402
from rag_runtime import ChatRAG  # noqa: E402
from website_sections import Section, SectionIndex, section_text  # noqa: E402

PAGE = ('<html><head><title>{title}</title></head><body><main><h1>{title}</h1>'
        '<p>Манай сургуулийн оюутнууд амжилттай оролцлоо. Баяр хүргэе.</p></main></body></html>')


def fetcher(pages):
    def fetch(url):
        if url.endswith('/robots.txt'):
            return b'User-agent: *\nAllow: /\n', dict(status=200, content_type='text/plain', charset='utf-8')
        if url not in pages:
            raise ValueError('unavailable')
        body = pages[url].encode('utf-8')
        return body, dict(status=200, final_url=url, content_type='text/html', charset='utf-8',
                          last_modified=None, etag=None)
    return fetch


class PendingTests(unittest.TestCase):
    def test_only_news_and_events_outside_the_corpus_come_oldest_first(self):
        state = {'seen': {
            'https://nmct.edu.mn/news/b': dict(kind='news', date='2026-12-03', in_corpus=False),
            'https://nmct.edu.mn/news/a': dict(kind='news', date='2026-11-20', in_corpus=False),
            'https://nmct.edu.mn/news/old': dict(kind='news', date='2026-11-01', in_corpus=True),
            'https://nmct.edu.mn/events/e': dict(kind='events', date='2026-12-01', in_corpus=False),
            'https://nmct.edu.mn/about': dict(kind='page', date='2026-12-01', in_corpus=False)}}
        self.assertEqual(capture.pending_urls(state), ['https://nmct.edu.mn/news/a', 'https://nmct.edu.mn/events/e',
                                                       'https://nmct.edu.mn/news/b'])
        self.assertEqual(capture.pending_urls({}), [])


class CaptureTests(unittest.TestCase):
    def base(self, folder):
        base = Path(folder) / 'nmct-20261117T033014Z'
        (base / 'html').mkdir(parents=True)
        (base / 'text').mkdir()
        pages = []
        for slug in ('/about', '/news/old'):
            url = 'https://nmct.edu.mn' + slug
            name = slug.strip('/').replace('/', '-')
            (base / 'html' / (name + '.html')).write_text(PAGE.format(title=name), encoding='utf-8')
            (base / 'text' / (name + '.txt')).write_text(name, encoding='utf-8')
            pages.append(dict(url=url, status='ok', html_file='html/%s.html' % name, text_file='text/%s.txt' % name))
        (base / 'manifest.json').write_text(json.dumps(dict(
            run_id=base.name, retrieved_at='2026-11-17T03:30:14+00:00', pages=pages, documents=[],
            inventory=[dict(url='https://nmct.edu.mn/x.png', kind='media', reason='m')])), encoding='utf-8')
        return base

    def test_a_capture_keeps_every_inherited_page_and_adds_the_listed_ones(self):
        with tempfile.TemporaryDirectory() as folder:
            base = self.base(folder)
            new = 'https://nmct.edu.mn/news/new'
            destination, manifest = capture.capture([new], Path(folder) / 'out', delay=0, base=base,
                                                    fetcher=fetcher({new: PAGE.format(title='Шинэ мэдээ')}))
            urls = sorted(page['url'] for page in manifest['pages'])
            self.assertEqual(urls, ['https://nmct.edu.mn/about', new, 'https://nmct.edu.mn/news/old'])
            self.assertEqual(manifest['capture_mode'], 'bounded_supplement')
            self.assertEqual(manifest['base_run_id'], base.name)
            self.assertEqual(manifest['new_fetch_count'], 1)
            self.assertTrue((destination / manifest['pages'][-1]['text_file']).is_file())
            self.assertTrue(all((destination / page['html_file']).is_file() for page in manifest['pages']))
            self.assertEqual(json.loads((destination / 'manifest.json').read_text(encoding='utf-8'))['run_id'],
                             manifest['run_id'])

    def test_a_listed_page_replaces_its_inherited_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            base = self.base(folder)
            url = 'https://nmct.edu.mn/news/old'
            _, manifest = capture.capture([url], Path(folder) / 'out', delay=0, base=base,
                                          fetcher=fetcher({url: PAGE.format(title='Шинэчилсэн')}))
            self.assertEqual([page['url'] for page in manifest['pages']].count(url), 1)
            self.assertEqual(manifest['new_fetch_count'], 1)

    def test_an_unreadable_page_is_recorded_and_never_invented(self):
        with tempfile.TemporaryDirectory() as folder:
            url = 'https://nmct.edu.mn/news/missing'
            _, manifest = capture.capture([url, 'https://example.org/x'], Path(folder), delay=0, fetcher=fetcher({}))
            self.assertEqual(manifest['pages'], [])
            self.assertEqual({row['kind'] for row in manifest['inventory']}, {'failed', 'skipped'})

    def test_without_a_base_only_the_listed_pages_are_written(self):
        with tempfile.TemporaryDirectory() as folder:
            url = 'https://nmct.edu.mn/news/a'
            _, manifest = capture.capture([url], Path(folder), delay=0, fetcher=fetcher({url: PAGE.format(title='A')}))
            self.assertEqual([page['url'] for page in manifest['pages']], [url])
            self.assertNotIn('base_run_id', manifest)

    def test_the_newest_capture_is_the_base(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, when in (('one', '2026-10-10T00:00:00+00:00'), ('two', '2026-11-17T00:00:00+00:00')):
                (Path(folder) / name).mkdir()
                (Path(folder) / name / 'manifest.json').write_text(json.dumps(dict(retrieved_at=when)), encoding='utf-8')
            (Path(folder) / 'broken').mkdir()
            (Path(folder) / 'broken' / 'manifest.json').write_text('{', encoding='utf-8')
            self.assertEqual(capture.latest_capture(folder).name, 'two')
            self.assertIsNone(capture.latest_capture(Path(folder) / 'none'))


class NamedPartnerTests(unittest.TestCase):
    def test_a_named_university_or_company_is_a_partner(self):
        for query in ('Хөдөө аж ахуйн их сургуультай ямар хамтын ажиллагаа хийсэн бэ?',
                      'Ламбда Глобал ХХК-тай хамтын ажиллагаа байгуулсан уу?',
                      'Шинжлэх ухаан технологийн их сургуультай хамтарсан уу?'):
            with self.subTest(query=query):
                self.assertTrue(ChatRAG.NAMED_PARTNER.search(query))

    def test_a_general_cooperation_question_is_still_asked_back(self):
        for query in ('Хамтын ажиллагаа', 'Хамтын ажиллагааны талаар', 'Танайх японы хэр олон сургуулиудтай хамтын ажиллагаатай вэ',
                      'Японы сургуультай хамтын ажиллагаа', 'Хамтран ажилладаг уу?'):
            with self.subTest(query=query):
                self.assertIsNone(ChatRAG.NAMED_PARTNER.search(query))


def item(slug, title, text, page='news'):
    return Section(url='https://nmct.edu.mn/' + (page + '/' if page else '') + slug, version=1, title=title, heading=title, text=text)


class NamedItemTests(unittest.TestCase):
    """12/23: a question that names one news item gets the item whole; INVENTED items."""

    def setUp(self):
        self.index = SectionIndex([
            item('a', 'ВОЛЕЙБОЛЫН ТЭМЦЭЭН', '2026 оны арван нэгдүгээр сарын 19 83 үзсэн\nВолейболын тэмцээн амжилттай боллоо.\n1-р байр — ХИ-9 анги'),
            item('b', 'Хамтын ажиллагааны мэдээлэл', '2026 оны арван хоёрдугаар сарын 11 5 үзсэн\nБид “Алтан Гүүр” ХХК-тай хамтын ажиллагааны санамж бичиг байгууллаа.'),
            item('c', 'Хамтын ажиллагааны мэдээлэл', '2026 оны арван нэгдүгээр сарын 25 9 үзсэн\nБид Далайн судлалын хүрээлэнтэй хамтын ажиллагааны санамж бичиг байгууллаа.'),
            item('d', 'ЭЦЭГ ЭХИЙН НЭГДСЭН ХУРАЛ БОЛЛОО', '2026 оны арван нэгдүгээр сарын 20 81 үзсэн\nНэгдсэн хурал боллоо. Хурлаар сурлагын талаар мэдээлэл хүргэлээ.'),
            item('e', 'Судалгааны үр дүн', '2026 оны есдүгээр сарын 1 8 үзсэн\nЭцэг эх судалгаанд оролцлоо.'),
            item('library', 'Номын сан', 'Номын сан 08:00–17:00 цагт ажиллана.', page='')])

    def named(self, query):
        found = self.index.named_item(query)
        return found and found['section'].url.rsplit('/', 1)[-1]

    def test_the_one_item_that_holds_the_named_thing_is_meant(self):
        for query, slug in (('Волейболын тэмцээнд хэн түрүүлсэн бэ?', 'a'), ('Волейболын тэмцээн хэзээ болсон бэ?', 'a'),
                            ('Алтан Гүүр компанитай хамтран ажилладаг уу?', 'b'),
                            ('Далайн судлалын хүрээлэнтэй хамтын ажиллагаатай юу?', 'c'),
                            ('Эцэг эхийн хурал хэзээ болсон бэ?', 'd'), ('Эцэг эхийн хурлаар юу ярилцсан бэ?', 'd')):
            with self.subTest(query=query):
                self.assertEqual(self.named(query), slug)

    def test_a_future_date_a_price_a_place_an_offer_or_an_unknown_name_is_not_answered_from_news(self):
        for query in ('Эцэг эхийн хурал хэзээ болох вэ?', 'Волейболын тэмцээн хаана болох вэ?', 'Волейболын секц байдаг уу?', 'Волейболын талбай байгаа юу?',
                      'Волейболын тэмцээний хураамж хэд вэ?', 'Мөнгөн Гүүр компанитай хамтран ажилладаг уу?',
                      'Шатрын тэмцээнд хэн түрүүлсэн бэ?', 'Хамтын ажиллагаа', 'Номын сан хэзээ нээгдсэн бэ?'):
            with self.subTest(query=query):
                self.assertIsNone(self.named(query))

    def test_an_ordinary_word_inside_an_item_does_not_name_it(self):
        index = SectionIndex([item('x', 'Оюутны бүтээл', '2026 оны есдүгээр сарын 1\nЗам дээр зогсоосон машин саад болдог тул “Замч” апп хийжээ.')])
        self.assertIsNone(index.named_item('Машин зогсоох газар'))
        self.assertIsNotNone(index.named_item('Замч апп гэж юу вэ?'))

    def test_a_winner_is_not_answered_by_an_item_without_a_ranking(self):
        index = SectionIndex([item('x', 'Волейболын тэмцээн', '2026 оны есдүгээр сарын 1\nВолейболын тэмцээн боллоо.')])
        self.assertIsNone(index.named_item('Волейболын тэмцээнд хэн түрүүлсэн бэ?'))
        self.assertIsNotNone(index.named_item('Волейболын тэмцээн хэзээ болсон бэ?'))

    def test_the_view_counter_is_not_shown_beside_the_date(self):
        shown = section_text(self.index.named_item('Волейболын тэмцээн хэзээ болсон бэ?')['section'])
        self.assertIn('сарын 19\nВолейболын', shown)
        self.assertNotIn('үзсэн', shown)

    def test_the_newest_news_and_the_agreements_are_listed_by_date(self):
        listed = self.index.news_list('Сүүлийн үеийн мэдээ юу байна?')
        self.assertEqual([row['date'] for row in listed][:3], ['2026.12.11', '2026.11.25', '2026.11.20'])
        agreements = self.index.news_list('Ямар байгууллагуудтай санамж бичиг байгуулсан бэ?')
        self.assertEqual([row['section'].url[-1] for row in agreements], ['b', 'c'])
        for query in ('Хамтын ажиллагаа', 'Шинэ мэдээлэл хаанаас авах вэ?', 'Элсэлтийн мэдээлэл', 'Алтан Гүүр ХХК гэж юу вэ?'):
            with self.subTest(query=query):
                self.assertIsNone(self.index.news_list(query))


if __name__ == '__main__':
    unittest.main()
