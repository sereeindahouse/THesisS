"""Watch the school's news for new items a person should check; never answer, publish or send.

Each run (daily at 09:00, see tools/register_news_watch.ps1):

1. reads the «Мэдээ» (/news) and «Арга хэмжээ» (/events) lists of nmct.edu.mn. The pages are
   server-rendered (Next.js), so the cards are in the HTML. Requests go through the corpus
   collector's own fetch, URL rules, user agent and robots check (CORE/website_corpus.py);
2. compares the listed items with runtime/school-news/state.json and with every URL the website
   corpus has already captured, so an item counts as new only if the answer base never saw it;
3. reads each new item's page and saves its text under runtime/school-news/articles/ (staff
   mobiles hidden: privacy_filter plus a stricter pass, so a «8000-9000» range may be hidden too
   in the saved copy; the link opens the original);
4. flags an item when its words are ones visitors ask the reception about (open day, admission,
   registration, exam, JLPT, timetable, fee, scholarship, change, meeting, event). Every new event
   that is not under «Өнгөрсөн» (past) is flagged: the events list is where an open day would appear;
5. checks whether the website footer's Facebook link opens a page (12/2026: facebook.com/nmct
   shows «Энэ хуудас боломжгүй»; the school's page is facebook.com/NMkosen);
6. appends what is new to «reports/Сургуулийн шинэ мэдээ.md» and adds one open «audit» item per
   flagged item to CORE/workboard.json.

Nothing goes into the answer base: a person reads each item and decides. The only requests are
GETs to nmct.edu.mn and to the footer's Facebook link. A Facebook page cannot be read here (it
needs the user's login); a supervised Claude task reads it in Chrome once a week and hands the
posts over with --facebook-inbox FILE, where they get the same filter, flags, report and item.

Exit codes: 0 nothing new; 10 new items recorded (with --dry-run: found, nothing written);
2 the site could not be read or its list layout changed (no cards found).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import html as html_lib
from html.parser import HTMLParser
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from CORE.website_corpus import (ORIGIN, USER_AGENT, PageParser, canonical_url,  # noqa: E402
                                 fetch as site_fetch, known_urls, sha256)
from privacy_filter import HIDDEN, hide_mobiles  # noqa: E402
import work_board  # noqa: E402

STATE_DIR = Path('runtime/school-news')
STATE_FILE = STATE_DIR / 'state.json'
ARTICLES = STATE_DIR / 'articles'
FACEBOOK_LOG = STATE_DIR / 'facebook.jsonl'
REPORT = Path('reports/Сургуулийн шинэ мэдээ.md')
CORPUS = Path('CORE/database/website.db')
LISTINGS = (('news', '/news'), ('events', '/events'))
FACEBOOK_PAGE = 'https://www.facebook.com/NMkosen'
LINK_CHECK_AGENT = 'Mozilla/5.0 (compatible; THesisS-link-check/1.0)'
EXIT_NOTHING_NEW, EXIT_NEW, EXIT_UNREADABLE = 0, 10, 2
MAX_NEW_PER_RUN = 40
KEEP_RUNS = 60
FROM_MN = 'Агент (сургуулийн мэдээний ажиглагч)'
CHECK_MN = 'Хариултын санд нэмэх эсэхийг шалгах.'

# Words the reception is asked about. Patterns are stems, because Mongolian endings change the
# word itself: хуваарь → хуваарийн, тэтгэлэг → тэтгэлгийн, хурал → хурлын, өөрчлөх → өөрчилсөн.
_W = r'(?<!\w)'
KEYWORDS = tuple((word, re.compile(pattern, re.I)) for word, pattern in (
    ('өдөрлөг', _W + r'өдөрлөг'),
    ('нээлттэй хаалга', _W + r'нээлттэй\s+(?:хаалга|өдөр)|' + _W + r'open\s*day'),
    ('элсэлт', _W + r'элсэлт|' + _W + r'элсэгч'),
    ('бүртгэл', _W + r'бүртг'),
    ('шалгалт', _W + r'шалгалт'),
    ('JLPT', _W + r'jlpt(?!\w)'),
    ('цагийн хуваарь', _W + r'цагийн\s+хуваар(?:ь|ий)'),
    ('хуваарь', _W + r'хуваар(?:ь|ий)'),
    ('төлбөр', _W + r'төлбөр'),
    ('тэтгэлэг', _W + r'тэтгэл(?:эг|г)'),
    ('өөрчлөлт', _W + r'өөрчл|' + _W + r'өөрчил'),
    ('хурал', _W + r'хурал|' + _W + r'хурл[ауы]'),
    ('арга хэмжээ', _W + r'арга\s+хэмжээ'),
))

MONTHS = {'нэгдүгээр': 1, 'хоёрдугаар': 2, 'гуравдугаар': 3, 'дөрөвдүгээр': 4, 'тавдугаар': 5,
          'зургадугаар': 6, 'зургаадугаар': 6, 'долдугаар': 7, 'долоодугаар': 7, 'наймдугаар': 8,
          'есдүгээр': 9, 'аравдугаар': 10, 'арван нэгдүгээр': 11, 'арван хоёрдугаар': 12}
_MN_DATE = re.compile(r'(\d{4})\s*оны\s+((?:арван\s+)?[а-яөүё]+|\d{1,2}(?:\s*-?\s*р)?)\s+сарын\s+(\d{1,2})', re.I)
_NUM_DATE = re.compile(r'(?<!\d)(\d{4})[./-](\d{1,2})[./-](\d{1,2})(?!\d)')
_ITEM_PATH = re.compile(r'^/(news|events)/[^/]+$')
_HEADINGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
_SKIP = {'script', 'style', 'noscript', 'svg', 'template'}
_VIEWS = re.compile(r'\s*(?<!\d)\d+\s+үзсэн$')
_NAVIGATION = {'Бүх мэдээ', 'Бүх арга хэмжээ', 'Буцах', 'Дэлгэрэнгүй', 'Дэлгэрэнгүй унших'}
# Any 8/9 eight-digit number, spaced or not: stored copies keep no mobile even without a phone word.
_STRICT_MOBILE = re.compile(r'(?<![\w.+/-])(?:\+?976[\s-]?)?[89]\d{3}[\s-]?\d{4}(?![\w])')
_POST_DATE = re.compile(r'\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?')


class Unreadable(RuntimeError):
    """The site could not be read; nothing was written."""


def _today(today=None):
    if isinstance(today, str):
        return work_board._iso_date(today).isoformat()
    return work_board._today(today).isoformat()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def private(text):
    """Text safe to store: no staff mobile, normal spacing."""
    text = hide_mobiles(text or '')
    return _STRICT_MOBILE.sub(HIDDEN, text)


def _one_line(value):
    return ' '.join(str(value or '').split())


def parse_date(text):
    """«2026 оны арван хоёрдугаар сарын 7» or «2026.12.07» → «2026-12-07»; '' when absent."""
    text = ' '.join((text or '').split())
    match = _MN_DATE.search(text)
    if match:
        word = match.group(2).casefold()
        digits = re.match(r'\d{1,2}', word)
        month = int(digits.group()) if digits else MONTHS.get(word)
        try:
            return datetime(int(match.group(1)), month, int(match.group(3))).date().isoformat()
        except (TypeError, ValueError):
            pass
    match = _NUM_DATE.search(text)
    if match:
        try:
            return datetime(*(int(part) for part in match.groups())).date().isoformat()
        except ValueError:
            pass
    return ''


def _is_facebook(host):
    host = (host or '').casefold()
    return host in {'facebook.com', 'fb.com', 'fb.me'} or host.endswith('.facebook.com')


class ListingParser(HTMLParser):
    """Cards of a list page: one link to /news/<slug> or /events/<slug> with a heading and a date."""

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.items, self.facebook_links = [], []
        self.skip = 0
        self.card = None
        self.card_heading = self.card_paragraph = 0
        self.heading = None
        self.section = ''

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        if self.skip:
            return
        values = dict(attrs)
        if tag == 'a' and values.get('href'):
            href = values['href'].strip()
            if _is_facebook(urlsplit(href).hostname):
                self.facebook_links.append(href)
            url = canonical_url(href, self.base)
            if url and self.card is None and _ITEM_PATH.match(urlsplit(url).path):
                kind = 'news' if urlsplit(url).path.startswith('/news/') else 'events'
                self.card = dict(url=url, kind=kind, section=self.section, title=[], excerpt=[], other=[])
                # A link inside a heading («<h3><a href=…>Гарчиг</a></h3>») is the title itself.
                self.card_heading, self.card_paragraph = int(self.heading is not None), 0
                return
        if self.card is not None:
            if tag in _HEADINGS:
                self.card_heading += 1
            elif tag == 'p':
                self.card_paragraph += 1
        elif tag in {'h1', 'h2', 'h3'}:
            self.heading = []

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if self.card is not None:
            if tag == 'a':
                self._close_card()
            elif tag in _HEADINGS:
                self.card_heading = max(0, self.card_heading - 1)
            elif tag == 'p':
                self.card_paragraph = max(0, self.card_paragraph - 1)
        elif tag in {'h1', 'h2', 'h3'} and self.heading is not None:
            self.section = _one_line(' '.join(self.heading)) or self.section
            self.heading = None

    def handle_data(self, data):
        if self.skip:
            return
        if self.card is not None:
            part = ('title' if self.card_heading else 'excerpt' if self.card_paragraph else 'other')
            self.card[part].append(data)
        elif self.heading is not None:
            self.heading.append(data)

    def _close_card(self):
        card, self.card = self.card, None
        title = _one_line(' '.join(card['title']))
        excerpt = _one_line(' '.join(card['excerpt']))
        other = _one_line(' '.join(card['other']))
        if not title or any(item['url'] == card['url'] for item in self.items):
            return
        # The list page's words reach the report and the board, as the article's do: no staff mobile in them (12/25 review).
        self.items.append(dict(url=card['url'], kind=card['kind'], title=private(title), excerpt=private(excerpt),
                               date=parse_date(other) or parse_date(excerpt), section=private(card['section'])))


def parse_listing(html, base):
    parser = ListingParser(base)
    parser.feed(html)
    parser.close()
    return parser.items, parser.facebook_links


def article_text(html):
    """The page's main text without its navigation words and view counter, mobiles hidden."""
    parser = PageParser()
    parser.feed(html)
    parser.close()
    lines = []
    for line in parser.result()['text'].splitlines():
        line = _VIEWS.sub('', line).strip()
        if line and line not in _NAVIGATION:
            lines.append(line)
    return private('\n'.join(lines))


def _quote(text, match, width=180):
    start = text.rfind('\n', 0, match.start()) + 1
    end = text.find('\n', match.end())
    line = text[start:len(text) if end < 0 else end]
    if len(line) <= width:
        return line
    left = max(0, match.start() - start - width // 2)
    return ('…' if left else '') + line[left:left + width] + ('…' if left + width < len(line) else '')


def keyword_flags(*texts, title=''):
    """Each listed word found, with the line it is in; a body line is quoted before the title line."""
    lines = []
    for part in texts:
        for line in (part or '').splitlines():
            line = line.strip()
            if line and line not in lines:
                lines.append(line)
    lines.sort(key=lambda line: line == title)
    found = []
    for word, pattern in KEYWORDS:
        for line in lines:
            match = pattern.search(line)
            if match:
                found.append(dict(word=word, quote=_quote(line, match)))
                break
    return found


class _FacebookOnly(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        target = urlsplit(new_url)
        if target.scheme != 'https' or not _is_facebook(target.hostname):
            raise ValueError('Redirect left Facebook; not followed.')
        return super().redirect_request(request, response, code, message, headers, new_url)


def fetch_link(url, max_bytes=4_000_000):
    """GET a Facebook link without login: (status, final URL, body). Sends nothing else."""
    request = Request(url, headers={'User-Agent': LINK_CHECK_AGENT, 'Accept': 'text/html',
                                    'Accept-Language': 'mn,en;q=0.8'})
    try:
        with build_opener(_FacebookOnly()).open(request, timeout=20) as response:
            return response.status, response.url, response.read(max_bytes)
    except HTTPError as error:
        return error.code, error.url, error.read(max_bytes)


def _meta(text, name):
    for tag in re.findall(r'<meta\b[^>]*>', text, re.I):
        if re.search(r'property\s*=\s*["\']' + re.escape(name) + r'["\']', tag, re.I):
            content = re.search(r'content\s*=\s*"([^"]*)"|content\s*=\s*\'([^\']*)\'', tag, re.I)
            if content:
                return _one_line(html_lib.unescape(content.group(1) or content.group(2) or ''))
    return ''


def link_state(status, body):
    """«works» when the page names itself; «broken» for an error or the bare «Facebook» page."""
    text = body.decode('utf-8', 'replace') if isinstance(body, bytes) else str(body or '')
    title_match = re.search(r'<title[^>]*>(.*?)</title>', text, re.I | re.S)
    title = _one_line(html_lib.unescape(title_match.group(1))) if title_match else ''
    og_title = _meta(text, 'og:title')
    if status >= 400:
        return 'broken', title
    if og_title and og_title.casefold() != 'facebook':
        return 'works', og_title
    if title.casefold() == 'facebook':
        return 'broken', title
    return 'unknown', title


def check_facebook_link(links, fetch=fetch_link):
    """State of the footer's Facebook link: works, broken, missing (no link) or unknown (no answer)."""
    links = list(dict.fromkeys(links))
    if not links:
        return dict(url='', state='missing', title='', checked_at=_now())
    url = links[0]
    try:
        status, final_url, body = fetch(url)
        state, title = link_state(status, body)
        return dict(url=url, final_url=final_url, status=status, state=state, title=title[:200], checked_at=_now())
    except (URLError, TimeoutError, OSError, ValueError, HTTPException) as error:
        return dict(url=url, state='unknown', title='', error=type(error).__name__, checked_at=_now())


def read_robots(fetch):
    robots = RobotFileParser()
    try:
        body, _ = fetch(ORIGIN + '/robots.txt')
        robots.parse(body.decode('utf-8', errors='replace').splitlines())
    except HTTPError as error:
        if error.code not in {404, 410}:
            raise Unreadable(f'robots.txt: HTTP {error.code}') from error
        robots.parse([])
    except (URLError, TimeoutError, OSError, ValueError, HTTPException) as error:
        raise Unreadable(f'robots.txt: {type(error).__name__}') from error
    return robots


def load_state(root):
    path = Path(root) / STATE_FILE
    if path.is_file():
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        if data.get('schema_version') == 1 and isinstance(data.get('seen'), dict):
            data.setdefault('runs', [])
            return data
        raise ValueError('Unsupported school-news state file.')
    return dict(schema_version=1, seen={}, facebook_link={}, runs=[])


def _write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(text, encoding='utf-8', newline='\n')
    os.replace(temporary, path)


def save_state(root, state):
    state['runs'] = state.get('runs', [])[-KEEP_RUNS:]
    _write_text(Path(root) / STATE_FILE, json.dumps(state, ensure_ascii=False, indent=1) + '\n')


def _slug(url):
    name = urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1]
    return re.sub(r'[^A-Za-z0-9-]+', '-', name).strip('-')[:80] or sha256(url.encode())[:12]


def _save_article(root, item, text, today):
    path = ARTICLES / f"{(item['date'] or today).replace('-', '')}-{item['kind']}-{_slug(item['url'])}.txt"
    words = ', '.join(flag['word'] for flag in item['flags']) or '—'
    header = (f"Гарчиг: {item['title']}\nОгноо: {item['date'] or 'тодорхойгүй'}\nХолбоос: {item['url']}\n"
              f"Татсан: {_now()}\nТүлхүүр үг: {words}\n\n")
    _write_text(Path(root) / path, header + text + '\n')
    return path.as_posix()


def add_board_items(root, entries, today):
    """One open «audit» item per flagged entry; an entry whose link is already on the board is skipped."""
    path = Path(root) / work_board.BOARD
    created = {}
    with work_board._LOCK:
        data = work_board.load(root)
        on_board = '\n'.join(str(item.get('source_mn', '')) for item in data['items'])
        stem = f"{work_board.ID_PREFIX['audit']}{today[5:7]}{today[8:10]}-"
        used = [int(item['id'][len(stem):]) for item in data['items']
                if item['id'].startswith(stem) and item['id'][len(stem):].isdigit()]
        number = max(used, default=0)
        for entry in entries:
            if entry['link'] in on_board:
                continue
            number += 1
            item = dict(id=f'{stem}{number}', kind='audit', track='report', date=today, about='system',
                        from_mn=FROM_MN,
                        source_mn=work_board._clean(f"{entry['where_mn']} {entry['date'] or ''}: {entry['link']}", 400, 'Эх'),
                        said_mn=work_board._clean(entry['said_mn'], 1200, 'Юу гэж'),
                        action_mn='Хийгээгүй. Хариултын санд автоматаар юу ч нэмээгүй; хүн уншиж шийднэ.',
                        status='open',
                        evidence=[dict(text_mn='Сургуулийн шинэ мэдээ', path=REPORT.as_posix())]
                        + ([dict(text_mn='Хадгалсан бичвэр', path=entry['file'])] if entry.get('file') else []),
                        log=[dict(date=today, by='agent', text_mn='бүртгэв')])
            data['items'].append(item)
            on_board += '\n' + item['source_mn']
            created[entry['link']] = item['id']
        if created:
            work_board._write(root, path, data)
    return created


REPORT_HEAD = """# Сургуулийн шинэ мэдээ

Сургуулийн сайтын «Мэдээ», «Арга хэмжээ» хуудас ба Facebook хуудсанд шинээр гарсан зүйл.
Сайтыг `tools/watch_school_news.py` өдөр бүр шалгаж энд нэмнэ; Facebook-ийн постыг Claude Chrome-оор уншиж нэмнэ (долоо хоног бүрийн ажлыг асаасан бол).
Хариултын санд автоматаар юу ч нэмэхгүй: «Анхаарах» мөр бүрийг хүн уншиж, нэмэх эсэхийг шийднэ.
Ажилтны гар утасны дугаарыг хадгалахгүй.
"""


def _why(entry):
    words = ', '.join(f"«{flag['word']}»" for flag in entry['flags'])
    quotes = list(dict.fromkeys(flag['quote'] for flag in entry['flags'] if flag['quote']))[:2]
    return words + (' — ' + ' / '.join(f'«{quote}»' for quote in quotes) if quotes else '')


def report_section(today, where_mn, entries, board, link_line=''):
    """Plain Mongolian lines for one run; '' when there is nothing to say."""
    flagged = [entry for entry in entries if entry['flags']]
    other = [entry for entry in entries if not entry['flags']]
    if not entries and not link_line:
        return ''
    lines = [f'## {today} · {where_mn}', '']
    if flagged:
        lines += [f'**Анхаарах ({len(flagged)}):**', '']
        for entry in flagged:
            lines.append(f"- **{entry['date'] or 'огноо тодорхойгүй'} · {entry['title']}** ({entry['kind_mn']})")
            lines.append(f"  - Холбоос: {entry['link']}")
            lines.append(f'  - Яагаад: {_why(entry)}')
            if entry.get('error'):
                lines.append(f"  - Бичвэр уншигдсангүй ({entry['error']}): гарчиг, товчоор шалгасан; холбоосыг нээж уншина уу.")
            board_id = board.get(entry['link'])
            lines.append(f'  - {CHECK_MN}' + (f' Самбарт: {board_id}.' if board_id else ''))
        lines.append('')
    if other:
        lines += [f'**Бусад шинэ ({len(other)}, түлхүүр үггүй):**', '']
        lines += [f"- {entry['date'] or 'огноо тодорхойгүй'} · {entry['title']} — {entry['link']}" for entry in other]
        lines.append('')
    if link_line:
        lines += [link_line, '']
    return '\n'.join(lines) + '\n'


def append_report(root, section):
    path = Path(root) / REPORT
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding='utf-8-sig') if path.is_file() else REPORT_HEAD
    _write_text(path, existing.rstrip('\n') + '\n\n' + section)


def _link_line(previous, current):
    """A report line only when the footer link's state changes (first check included)."""
    state = current.get('state')
    if state == 'unknown' or state == (previous or {}).get('state'):
        return ''
    url = current.get('url', '')
    if state == 'broken':
        verb = 'ажиллахгүй болсон' if (previous or {}).get('state') == 'works' else 'ажиллахгүй байна'
        return (f'**Сайтын Facebook холбоос:** доод хэсгийн холбоос ({url}) {verb} — Facebook хуудасны нэр гарахгүй. '
                f'Сургуулийн жинхэнэ хуудас: {FACEBOOK_PAGE}. Сайтын админд мэдэгдэх эсэхийг та шийднэ.')
    if state == 'works':
        return f"**Сайтын Facebook холбоос:** доод хэсгийн холбоос ({url}) одоо ажиллаж байна: «{current.get('title', '')}»."
    return '**Сайтын Facebook холбоос:** сайтын доод хэсэгт Facebook холбоос алга болсон.'


def _said_site(entry):
    kind = 'мэдээ' if entry['kind'] == 'news' else 'арга хэмжээ'
    return (f"Сургуулийн сайтад шинэ {kind}: «{entry['title']}» ({entry['date'] or 'огноо тодорхойгүй'}). "
            f"Яагаад: {_why(entry)}. {CHECK_MN}")


def run_site(root=ROOT, *, dry_run=False, max_pages=3, delay=1.0, today=None,
             fetch=site_fetch, link_fetch=fetch_link, database=None, sleep=time.sleep):
    """One check of /news and /events; returns a summary. With dry_run nothing is written."""
    root, today = Path(root), _today(today)
    state = load_state(root)
    robots = read_robots(fetch)
    known = set(state['seen']) | set(known_urls(database or root / CORPUS))
    errors, listed, footer_links = [], [], []
    for kind, path in LISTINGS:
        cards = 0
        for page in range(1, max_pages + 1):
            url = ORIGIN + path + ('' if page == 1 else f'?page={page}')
            if not robots.can_fetch(USER_AGENT, url):
                errors.append(f'{url}: robots.txt хориглосон')
                break
            try:
                body, headers = fetch(url)
            except (HTTPError, URLError, TimeoutError, OSError, ValueError, HTTPException) as error:
                errors.append(f'{url}: {type(error).__name__}')
                break
            finally:
                sleep(delay)
            items, links = parse_listing(body.decode(headers.get('charset') or 'utf-8', 'replace'), url)
            footer_links += links
            cards += len(items)
            fresh = [item for item in items if item['url'] not in known]
            listed += [item for item in items if all(item['url'] != seen['url'] for seen in listed)]
            # The next page only when every card on this one is new (a burst of posts since the last run).
            if not items or len(fresh) < len(items):
                break
        # The news list always has cards; none means the page layout changed and the parser needs a look.
        # The events list may be empty for a while (past events removed), so it is not checked this way.
        if kind == 'news' and cards == 0 and not any(entry.startswith(ORIGIN + path) for entry in errors):
            errors.append(f'{ORIGIN + path}: жагсаалтаас нэг ч мэдээ олдсонгүй — хуудасны бүтэц өөрчлөгдсөн байж магадгүй')
    if not listed:
        raise Unreadable('; '.join(errors) or 'Жагсаалт уншигдсангүй.')

    entries = []
    for item in [item for item in listed if item['url'] not in known][:MAX_NEW_PER_RUN]:
        text, error = '', ''
        if robots.can_fetch(USER_AGENT, item['url']):
            try:
                body, headers = fetch(item['url'])
                if headers.get('content_type', 'text/html') != 'text/html':
                    raise ValueError('not HTML')
                text = article_text(body.decode(headers.get('charset') or 'utf-8', 'replace'))
            except (HTTPError, URLError, TimeoutError, OSError, ValueError, HTTPException) as failure:
                error = type(failure).__name__
            finally:
                sleep(delay)
        else:
            error = 'robots.txt хориглосон'
        flags = keyword_flags(text, item['excerpt'], item['title'], title=item['title'])
        # A new upcoming event is flagged by itself (an open day appears there); a past one only by its words.
        if item['kind'] == 'events' and 'өнгөрсөн' not in item['section'].casefold():
            flags.insert(0, dict(word='удахгүй болох арга хэмжээ', quote=item['section']))
        entries.append(dict(item, link=item['url'], text=text, error=error, flags=flags,
                            kind_mn='мэдээ' if item['kind'] == 'news' else 'арга хэмжээ',
                            where_mn='nmct.edu.mn ' + ('мэдээ' if item['kind'] == 'news' else 'арга хэмжээ')))

    link = check_facebook_link(footer_links, link_fetch)
    link_line = _link_line(state.get('facebook_link'), link)
    flagged = [entry for entry in entries if entry['flags']]
    board = {}
    if not dry_run:
        for entry in entries:
            if entry['text']:
                entry['file'] = _save_article(root, entry, entry['text'], today)
        for entry in flagged:
            entry['said_mn'] = _said_site(entry)
        board = add_board_items(root, flagged, today) if flagged else {}
    section = report_section(today, 'Сургуулийн сайт', entries, board, link_line)
    if not dry_run:
        if section:
            append_report(root, section)
        for item in listed:
            if item['url'] in state['seen']:
                continue
            entry = next((entry for entry in entries if entry['url'] == item['url']), None)
            if entry is None and item['url'] not in known:
                continue            # new but over MAX_NEW_PER_RUN: left for the next run
            state['seen'][item['url']] = dict(
                kind=item['kind'], title=item['title'], date=item['date'], first_seen=today,
                in_corpus=entry is None,
                **(dict(flags=[flag['word'] for flag in entry['flags']], text_sha256=sha256(entry['text'].encode()),
                        file=entry.get('file', ''), board_id=board.get(entry['url'], ''), error=entry['error'])
                   if entry else {}))
        if link.get('state') != 'unknown':
            state['facebook_link'] = link
        state['runs'].append(dict(at=_now(), new=len(entries), flagged=len(flagged), errors=errors,
                                  facebook_link=link.get('state')))
        save_state(root, state)
    return dict(today=today, dry_run=dry_run, listed=len(listed), already_known=len(listed) - len(entries),
                new=[dict(date=entry['date'], kind=entry['kind'], title=entry['title'], url=entry['url'],
                          flags=[flag['word'] for flag in entry['flags']], error=entry['error'],
                          board_id=board.get(entry['url'], ''), file=entry.get('file', ''))
                     for entry in entries],
                flagged=len(flagged), facebook_link=link, errors=errors,
                report_preview=section if dry_run else '', report=REPORT.as_posix() if section and not dry_run else '',
                exit_code=EXIT_NEW if entries else EXIT_UNREADABLE if errors else EXIT_NOTHING_NEW)


_POST_IDS = ('fbid', 'v', 'story_fbid', 'id')


def _post_link(link):
    """https://www.facebook.com/<path>; of the query only what names the post («/photo/?fbid=…», «/watch/?v=…»).

    12/25 review: the query was kept for .php paths only, so every photo and video post had one and the same link and
    all but the first were dropped as duplicates."""
    parts = urlsplit((link or '').strip())
    if parts.scheme != 'https' or not _is_facebook(parts.hostname) or not parts.path.strip('/'):
        raise ValueError('Facebook-ийн https холбоос биш.')
    path = parts.path.rstrip('/')
    query = (parts.query if path.endswith(('permalink.php', 'story.php', 'photo.php'))
             else urlencode([(key, value) for key, value in parse_qsl(parts.query) if key in _POST_IDS]))
    return urlunsplit(('https', 'www.facebook.com', path, query, ''))


def _read_facebook_log(root):
    path = Path(root) / FACEBOOK_LOG
    rows = []
    if path.is_file():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


def import_facebook(root=ROOT, inbox=None, *, dry_run=False, today=None):
    """Posts read in Chrome (a JSON list of {date, link, text}) → facebook.jsonl, report, board.

    The inbox file holds the raw text only until this import: it is deleted after a real import. Posts that were not
    taken (a wrong date, no text) stay in it to be corrected (12/25 review: they were deleted with the rest).
    """
    root, today = Path(root), _today(today)
    inbox = Path(inbox)
    posts = json.loads(inbox.read_text(encoding='utf-8-sig'))
    if isinstance(posts, dict):
        posts = posts.get('posts', [])
    if not isinstance(posts, list):
        raise ValueError('The inbox must hold a JSON list of posts.')
    rows = _read_facebook_log(root)
    links = {row['link'] for row in rows}
    digests = {row['text_sha256'] for row in rows}
    entries, skipped, left = [], [], []
    for number, post in enumerate(posts, 1):
        try:
            if not isinstance(post, dict):
                raise ValueError('мөр нь объект биш')
            link = _post_link(post.get('link'))
            day = str(post.get('date', '')).strip()
            if not _POST_DATE.fullmatch(day):
                raise ValueError('огноо YYYY-MM-DD эсвэл YYYY-MM-DD HH:MM биш')
            text = private('\n'.join(_one_line(line) for line in str(post.get('text', '')).splitlines() if line.strip()))
            if not text or len(text) > 20000:
                raise ValueError('бичвэр хоосон эсвэл хэт урт')
        except ValueError as error:
            skipped.append(f'{number}: {error}')
            left.append(dict(post, text=private(str(post.get('text', '')))) if isinstance(post, dict) else post)
            continue
        digest = sha256(text.encode())
        if link in links or digest in digests:
            continue
        links.add(link)
        digests.add(digest)
        flags = keyword_flags(text)
        first = text.splitlines()[0][:120]
        entries.append(dict(date=day, link=link, url=link, text=text, text_sha256=digest, flags=flags, kind='facebook',
                            kind_mn='Facebook', title=first, error='', where_mn='Facebook (NMkosen)',
                            said_mn=(f'Сургуулийн Facebook хуудсанд шинэ пост ({day}): «{first}». '
                                     f'Яагаад: {_why(dict(flags=flags))}. {CHECK_MN}')))
    flagged = [entry for entry in entries if entry['flags']]
    board = {}
    section = ''
    if not dry_run:
        board = add_board_items(root, flagged, today) if flagged else {}
        section = report_section(today, 'Facebook (NMkosen)', entries, board)
        if entries:
            path = root / FACEBOOK_LOG
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a', encoding='utf-8', newline='\n') as handle:
                for entry in entries:
                    handle.write(json.dumps(dict(date=entry['date'], link=entry['link'], text=entry['text'],
                                                 text_sha256=entry['text_sha256'], saved_at=_now(),
                                                 flags=[flag['word'] for flag in entry['flags']],
                                                 board_id=board.get(entry['link'], '')), ensure_ascii=False) + '\n')
        if section:
            append_report(root, section)
        if left:
            inbox.write_text(json.dumps(left, ensure_ascii=False, indent=1), encoding='utf-8')
        else:
            inbox.unlink()
    else:
        section = report_section(today, 'Facebook (NMkosen)', entries, board)
    return dict(today=today, dry_run=dry_run, posts=len(posts), skipped=skipped,
                new=[dict(date=entry['date'], link=entry['link'], flags=[flag['word'] for flag in entry['flags']],
                          board_id=board.get(entry['link'], '')) for entry in entries],
                flagged=len(flagged), notify=bool(flagged) and not dry_run,
                report_preview=section if dry_run else '',
                exit_code=EXIT_NEW if entries else EXIT_NOTHING_NEW)


def main(argv=None):
    if sys.stdout is not None:
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--dry-run', action='store_true', help='Read and print what is new; write nothing.')
    parser.add_argument('--max-pages', type=int, default=3, help='News list pages to read when every card is new.')
    parser.add_argument('--delay', type=float, default=1.0, help='Seconds between requests to the site.')
    parser.add_argument('--facebook-inbox', type=Path,
                        help='Import Facebook posts read in Chrome (JSON list of {date, link, text}) instead of reading the site.')
    parser.add_argument('--root', type=Path, default=ROOT, help=argparse.SUPPRESS)
    parser.add_argument('--today', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not 1 <= args.max_pages <= 10 or not 0.2 <= args.delay <= 10:
        parser.error('--max-pages 1–10, --delay 0.2–10.')
    try:
        if args.facebook_inbox:
            summary = import_facebook(args.root, args.facebook_inbox, dry_run=args.dry_run, today=args.today)
        else:
            summary = run_site(args.root, dry_run=args.dry_run, max_pages=args.max_pages, delay=args.delay,
                               today=args.today)
    except Unreadable as error:
        print(json.dumps(dict(error=str(error), exit_code=EXIT_UNREADABLE), ensure_ascii=False, indent=1))
        return EXIT_UNREADABLE
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary['exit_code']


if __name__ == '__main__':
    sys.exit(main())
