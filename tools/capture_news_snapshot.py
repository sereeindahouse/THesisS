"""Capture only the school-news pages the answer base has not seen, as a small website snapshot.

`tools/watch_school_news.py` records new /news and /events items in `runtime/school-news/state.json`
(`in_corpus: false`) and by design adds nothing to the answer base. The full crawler
(`CORE/website_corpus.py collect`) would re-read the whole site and change many unrelated pages at once.
This tool reads exactly the listed pages (or every state item still outside the corpus) with the crawler's own
fetch, URL rules, user agent and robots check, and writes a snapshot in the crawler's format:

    .venv/Scripts/python.exe tools/capture_news_snapshot.py --from-state
    .venv/Scripts/python.exe tools/capture_news_snapshot.py URL [URL ...]

The website base reads only the newest crawl run, so a snapshot of a few pages alone would hide every other page.
The snapshot therefore inherits the newest full capture (pages, files, linked documents, inventory), exactly like the
2026-10-14 «bounded supplement», and adds or replaces only the listed pages (`capture_mode: bounded_supplement`,
`base_run_id`); `--no-inherit` writes the listed pages alone. After `import-website`, the document and client-tab
excerpts (bound to a run) are carried over inside the staged release's database:

    .venv/Scripts/python.exe tools/capture_news_snapshot.py --carry-extractions DB --from-run OLD --to-run NEW

The snapshot lands in `CORE/website/snapshots/nmct-news-<time>/` (git-ignored school data). It is then imported into
a staged release (`tools/manage_content_release.py import-website`), validated and published like any capture;
pages stay `draft` like every other page. Only GET requests to nmct.edu.mn; nothing is answered, sent or approved.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from CORE import client_tab_corpus, document_corpus  # noqa: E402
from CORE.website_corpus import (ORIGIN, USER_AGENT, PageParser, canonical_url,  # noqa: E402
                                 fetch, now, sha256)

SNAPSHOTS = ROOT / 'CORE' / 'website' / 'snapshots'
STATE = ROOT / 'runtime' / 'school-news' / 'state.json'


def pending_urls(state):
    """News and event pages the watcher saw that no capture holds yet, oldest first."""
    items = [(item.get('date') or '', url) for url, item in (state.get('seen') or {}).items()
             if isinstance(item, dict) and item.get('in_corpus') is False and item.get('kind') in {'news', 'events'}]
    return [url for _, url in sorted(items)]


def latest_capture(root=SNAPSHOTS):
    """The newest earlier capture directory (by its manifest's retrieval time) that holds a manifest."""
    found = []
    for manifest_file in Path(root).glob('*/manifest.json'):
        try:
            found.append((json.loads(manifest_file.read_text(encoding='utf-8'))['retrieved_at'], manifest_file.parent))
        except (OSError, ValueError, KeyError):
            continue
    return max(found)[1] if found else None


def inherit(base, destination, manifest, skip_urls):
    """Copy `base` pages (not in `skip_urls`), their files, linked documents and inventory into the new capture."""
    base = Path(base)
    old = json.loads((base / 'manifest.json').read_text(encoding='utf-8'))
    for page in old.get('pages', []):
        if page['url'] in skip_urls or page.get('status') != 'ok':
            continue
        for key in ('html_file', 'text_file'):
            shutil.copyfile(base / page[key], destination / page[key])
        manifest['pages'].append(page)
    for asset in old.get('documents', []):
        target = destination / asset['file']
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / asset['file'], target)
        manifest['documents'].append(asset)
    manifest['inventory'].extend(old.get('inventory', []))
    manifest.update(capture_mode='bounded_supplement', base_run_id=old['run_id'],
                    base_manifest_sha256=sha256((base / 'manifest.json').read_bytes()),
                    inherited_page_count=len(manifest['pages']))
    return old


def capture(urls, destination=SNAPSHOTS, *, delay=0.5, fetcher=fetch, base=None):
    """Write one snapshot of exactly `urls`; a page that cannot be read is recorded as failed, never invented."""
    run_id = 'nmct-news-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    destination = Path(destination) / run_id
    (destination / 'html').mkdir(parents=True)
    (destination / 'text').mkdir()
    manifest = {'run_id': run_id, 'origin': ORIGIN, 'retrieved_at': now(), 'user_agent': USER_AGENT, 'pages': [],
                'inventory': [], 'robots': {}, 'sitemaps': [], 'documents': [], 'automatic_approval': False,
                'authenticated_endpoints_visited': False, 'scope': 'listed news and event pages only'}
    if base is not None:
        inherit(base, destination, manifest, set(urls))
    robots = RobotFileParser()
    try:
        body, _ = fetcher(ORIGIN + '/robots.txt')
        robots.parse(body.decode('utf-8', errors='replace').splitlines())
        manifest['robots'] = dict(status='retrieved', sha256=sha256(body))
    except HTTPError as error:
        if error.code not in {404, 410}:
            raise RuntimeError('Robots retrieval failed; capture stopped.') from error
        robots.parse([])
        manifest['robots'] = dict(status=error.code, rules='no robots file published')
    for url in urls:
        if canonical_url(url) != url:
            manifest['inventory'].append({'url': url, 'kind': 'skipped', 'reason': 'outside the official public scope'})
            continue
        if not robots.can_fetch(USER_AGENT, url):
            manifest['inventory'].append({'url': url, 'kind': 'skipped', 'reason': 'robots disallow'})
            continue
        try:
            body, headers = fetcher(url)
            if headers['content_type'] != 'text/html':
                manifest['inventory'].append({'url': url, 'kind': 'skipped', 'reason': 'not HTML'})
                continue
            parser = PageParser()
            parser.feed(body.decode(headers['charset'], errors='replace'))
            extracted = parser.result()
            if not extracted['text'].strip():
                manifest['inventory'].append({'url': url, 'kind': 'failed', 'reason': 'no visible server-rendered text'})
                continue
            identity = sha256(url.encode('utf-8'))[:20]
            html_file, text_file = 'html/' + identity + '.html', 'text/' + identity + '.txt'
            (destination / html_file).write_bytes(body)
            (destination / text_file).write_text(extracted['text'], encoding='utf-8', newline='')
            manifest['pages'].append({'url': url, 'status': 'ok', 'title': extracted['title'], 'retrieved_at': now(),
                                      'html_file': html_file, 'text_file': text_file, 'html_sha256': sha256(body),
                                      'text_sha256': sha256(extracted['text'].encode('utf-8')),
                                      'characters': len(extracted['text']), 'http': headers,
                                      'text_scope': extracted['text_scope'],
                                      'published_dates': extracted['published_dates']})
            print(f'Captured {url} ({len(extracted["text"])} characters)', flush=True)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
            manifest['inventory'].append({'url': url, 'kind': 'failed', 'reason': str(error)[:250]})
            print(f'Unavailable: {url} ({type(error).__name__})', flush=True)
        time.sleep(delay)
    manifest['new_fetch_count'] = len(manifest['pages']) - manifest.get('inherited_page_count', 0)
    manifest['completed_at'] = now()
    (destination / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
                                               encoding='utf-8')
    return destination, manifest


def carry_extractions(database, base_run, new_run):
    """Re-import the document and client-tab excerpts of `base_run` for `new_run` through the normal importers.

    The excerpts are bound to a capture run; a supplement that inherits the pages and linked documents must carry them,
    or the document passages and department tab fields vanish from the answer base. Each payload is re-validated
    against the inherited bytes (same checks as the first import); nothing is rewritten.
    """
    result = {}
    with sqlite3.connect(database) as db:
        documents = [json.loads(row[0]) for row in db.execute(
            'SELECT payload_json FROM document_extractions WHERE run_id=? ORDER BY url,version', (base_run,))]
        tabs = [json.loads(row[0]) for row in db.execute(
            'SELECT payload_json FROM client_tab_extractions WHERE run_id=? ORDER BY url,version', (base_run,))] \
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='client_tab_extractions'").fetchone() else []
    with tempfile.TemporaryDirectory() as folder:
        if documents:
            bundle = Path(folder) / 'documents.json'
            bundle.write_text(json.dumps({'schema_version': 1, 'run_id': new_run, 'review_date': now()[:10],
                                          'notes': 'Carried over from ' + base_run, 'documents': documents,
                                          'inherited_from_run_id': base_run}, ensure_ascii=False), encoding='utf-8')
            result['documents'] = document_corpus.import_excerpts(database, bundle)
        if tabs:
            bundle = Path(folder) / 'tabs.json'
            bundle.write_text(json.dumps({'schema_version': 1, 'method': tabs[0]['method'], 'run_id': new_run,
                                          'pages': tabs}, ensure_ascii=False), encoding='utf-8')
            result['client_tabs'] = client_tab_corpus.import_excerpts(database, bundle)
    return result


def main(argv=None):
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('urls', nargs='*')
    parser.add_argument('--carry-extractions', metavar='DATABASE', type=Path,
                        help='instead of capturing: copy the excerpts of --from-run to --to-run in this website.db')
    parser.add_argument('--from-run')
    parser.add_argument('--to-run')
    parser.add_argument('--from-state', action='store_true', help='every watched item not yet in the corpus')
    parser.add_argument('--delay', type=float, default=0.5)
    parser.add_argument('--base', type=Path, default=None, help='capture to inherit (default: the newest one)')
    parser.add_argument('--no-inherit', action='store_true')
    args = parser.parse_args(argv)
    if args.carry_extractions:
        if not (args.from_run and args.to_run):
            parser.error('--carry-extractions needs --from-run and --to-run.')
        print(json.dumps(carry_extractions(args.carry_extractions, args.from_run, args.to_run), indent=2))
        return 0
    urls = list(args.urls)
    if args.from_state:
        urls += [url for url in pending_urls(json.loads(STATE.read_text(encoding='utf-8'))) if url not in urls]
    if not urls:
        parser.error('No pages to capture.')
    base = None if args.no_inherit else (args.base or latest_capture())
    destination, manifest = capture(urls, delay=max(0.3, args.delay), base=base)
    print(destination, len(manifest['pages']), 'pages (base', manifest.get('base_run_id'), ');', len(manifest['inventory']), 'not captured')
    return 0 if manifest['pages'] else 2


if __name__ == '__main__':
    sys.exit(main())
