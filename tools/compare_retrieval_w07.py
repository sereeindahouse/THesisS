"""W07 (2026-12-07): compare search methods on the same locked question sets and the same corpus.

For every arm (search method + setting) count how often the right passage -- a result
from the promised URL whose text contains the promised phrase -- is among the first
1, 3, 5 and 10 results. Search only: no answers, no LLM, network limited to localhost,
the E5 model loaded once, every arm on the same indexed passages.

Development ranks on assistant-labelled sets, not answer accuracy and not a
statistical test.

    .venv-modeltools/Scripts/python.exe -X utf8 tools/compare_retrieval_w07.py --export-rows runtime/eval/w07-retrieval/rows.jsonl
    .venv-modeltools/Scripts/python.exe -X utf8 tools/compare_retrieval_w07.py --run runtime/eval/w07-retrieval/run.json \
        --set data/rag-locked-questions-20261102.json --set data/rag-locked-questions-20261104b.json
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
from evaluate_locked_questions import normalize, require_locked  # noqa: E402

LIMIT = 10
# domain_boost is always explicit so a later config change cannot alter an arm silently.
ARMS = (
    dict(name='bm25', mode='bm25', rrf_k=None, domain_boost=False,
         about='BM25 only (word match, Mongolian normalised terms)'),
    dict(name='e5', mode='e5', rrf_k=None, domain_boost=False,
         about='E5 only (multilingual-e5-small meaning vectors)'),
    dict(name='rrf_k30', mode='rrf', rrf_k=30, domain_boost=False,
         about='BM25 + E5 fused by RRF, k=30; no boosts, no gates'),
    dict(name='rrf_k60', mode='rrf', rrf_k=60, domain_boost=False,
         about='BM25 + E5 fused by RRF, k=60; no boosts, no gates'),
    dict(name='rrf_boosted_k30', mode='rrf_boosted', rrf_k=30, domain_boost=False,
         about='RRF k=30 + word-form channel + key-word coverage and category bonuses; no gates'),
    dict(name='production_k30', mode='production', rrf_k=30, domain_boost=False,
         about='The running system: rrf_boosted + topic/key-word gates, k=30'),
    dict(name='production_k60', mode='production', rrf_k=60, domain_boost=False,
         about='The running system with k=60'),
    dict(name='production_k30_tree', mode='production', rrf_k=30, domain_boost=True,
         about='The running system + knowledge-tree domain bonus (config weight), k=30'),
)
ARM_NAMES = tuple(arm['name'] for arm in ARMS)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def support_rank(question, candidates):
    """First rank whose URL and text match one promised (url, phrase); None if absent."""
    for rank, candidate in enumerate(candidates, 1):
        for item in question['support']:
            if candidate['url'] == item['url'] and normalize(item['phrase']) in normalize(candidate['text']):
                return rank
    return None


def reachable(question, rows):
    """True when some indexed passage carries a promised (url, phrase); else no method can find it."""
    return any(row['url'] == item['url'] and normalize(item['phrase']) in normalize(row['text'])
               for item in question.get('support', []) for row in rows)


def split_reachable(questions, rows):
    """Answerable questions whose promised passage is in the index, and the ids of those that are not.

    Decided before any arm runs: a site change after a set was locked can remove the
    promised passage; such a question is listed, not scored, for every arm alike.
    """
    answerable = [q for q in questions if q.get('kind') == 'answerable' and q.get('support')]
    if rows is None:
        return answerable, []
    scored = [q for q in answerable if reachable(q, rows)]
    return scored, [q['id'] for q in answerable if q not in scored]


def summarize(ranks):
    """ranks: {question id: rank or None} for answerable questions only."""
    values = list(ranks.values())
    cases = len(values)
    out = dict(cases=cases)
    for k in (1, 3, 5, 10):
        out[f'top_{k}'] = sum(rank is not None and rank <= k for rank in values)
    out['mrr_at_10'] = round(sum(1 / rank for rank in values if rank) / cases, 4) if cases else None
    return out


def brief(candidate):
    text = ' '.join(candidate.get('text', '').split())
    return dict(url=candidate.get('url'), title=candidate.get('title'), text=text[:160])


def run_sets(sets, search, arms=ARMS, set_rrf_k=None, limit=LIMIT, rows=None):
    """Score every arm on every set with one search function.

    ``search(query, mode, limit, domain_boost)`` returns the result dict of
    ``WebsiteRetriever.search``; ``set_rrf_k(k)`` changes the RRF constant and
    returns the previous one (``None`` arms leave it untouched). With ``rows``
    (the indexed passages) answerable questions whose promised passage is not
    in the index are listed in ``coverage`` and left out of every arm's score.
    """
    results, coverage = {}, {}
    for name, data in sets.items():
        questions = data['questions']
        all_answerable = [q for q in questions if q.get('kind') == 'answerable' and q.get('support')]
        answerable, unreachable = split_reachable(questions, rows)
        others = [q for q in questions if q not in all_answerable]
        coverage[name] = dict(answerable=len(all_answerable), scored=len(answerable), unreachable=unreachable,
                              others=len(others))
        per_arm = {}
        for arm in arms:
            previous = set_rrf_k(arm['rrf_k']) if (set_rrf_k and arm['rrf_k'] is not None) else None
            try:
                ranks, misses, latencies, top_urls = {}, [], [], {}
                for q in answerable:
                    found = search(q['query'], arm['mode'], limit, arm['domain_boost'])
                    candidates = found['candidates']
                    latencies.append(found.get('latency_seconds'))
                    rank = support_rank(q, candidates)
                    ranks[q['id']] = rank
                    top_urls[q['id']] = [c['url'] for c in candidates[:5]]
                    if rank is None or rank > 5:
                        misses.append(dict(id=q['id'], query=q['query'], rank=rank,
                            expected=[dict(url=s['url'], phrase=s['phrase']) for s in q['support']],
                            got=[brief(c) for c in candidates[:3]],
                            predicted_domain=found.get('predicted_domain')))
                no_answer = {}
                for q in others:
                    found = search(q['query'], arm['mode'], limit, arm['domain_boost'])
                    latencies.append(found.get('latency_seconds'))
                    no_answer[q['id']] = len(found['candidates'])
            finally:
                if previous is not None:
                    set_rrf_k(previous)
            timed = [value for value in latencies if isinstance(value, (int, float))]
            per_arm[arm['name']] = dict(summary=summarize(ranks), ranks=ranks, misses=misses, top_urls=top_urls,
                no_answer_questions=len(others),
                no_answer_with_candidates=sum(count > 0 for count in no_answer.values()),
                no_answer_candidate_counts=no_answer,
                median_latency_seconds=round(statistics.median(timed), 4) if timed else None)
        results[name] = per_arm
    return results, coverage


def pooled(results, arm_names=ARM_NAMES):
    """Sum counts over sets (each question counted once in its own set)."""
    out = {}
    for arm in arm_names:
        ranks = {}
        for set_name, per_arm in results.items():
            for qid, rank in per_arm[arm]['ranks'].items():
                ranks[f'{set_name}:{qid}'] = rank
        out[arm] = summarize(ranks)
    return out


def load_set(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    require_locked(data)
    return data


def guard_network():
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    real_connect = socket.socket.connect

    def guarded(self, address):
        if isinstance(address, tuple) and address[0] not in ('127.0.0.1', 'localhost', '::1'):
            raise OSError('network blocked by W07 retrieval comparison')
        return real_connect(self, address)
    socket.socket.connect = guarded


def shown_path(path):
    path = Path(path).resolve()
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def default_database():
    """The website database the running system searches: the active content release, else the legacy file."""
    from content_release import ContentReleaseManager
    active = ContentReleaseManager(ROOT).resolve()
    if active:
        return Path(active['website_database']), dict(release_id=active['release_id'], label=active.get('label'))
    return ROOT / 'CORE/database/website.db', None


def export_rows(output, database=None):
    """Write the indexed passages (no model) so a labeller can find URL + phrase."""
    from website_retrieval import WebsiteRetriever
    retriever = WebsiteRetriever(root=ROOT, database=database or default_database()[0], use_dense=False)
    with retriever._lock:
        retriever._refresh()
        rows = list(retriever._rows)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('w', encoding='utf-8', newline='\n') as handle:
        for row in rows:
            handle.write(json.dumps(dict(url=row['url'], title=row.get('title'), source_id=row.get('source_id'),
                text_scope=row.get('text_scope'), source_locator=row.get('source_locator'),
                text=row.get('text')), ensure_ascii=False) + '\n')
    return len(rows)


CHECK40_SOURCE = ROOT / 'data/eval/system-questions-draft-20261122.json'
# Quotes written with «…» or « · » joins are not one substring of a passage; for these two the
# passage's own words were taken from the indexed text (labelled without looking at any ranking).
CHECK40_PHRASES = {'Q05': ['сургалтын төлбөрийн 10-50%-ийн хөнгөлөлттэй'],
                   'Q20': ['ЕБС-ийн 9-р ангийн сурагчдыг урьж байна']}
LOCKED_BY = 'Claude (агент), хэрэглэгчийн W07 төлөвлөгөөгөөр'


def check40_phrases(question, rows):
    """Promised phrases for one check-set question: the quote, its « · » parts, longer any_of values; only those in the index."""
    url = question.get('source_url')
    if not url:
        return []
    quote = question.get('gold_quote') or ''
    wanted = list(CHECK40_PHRASES.get(question['id'], []))
    # Parts shorter than 12 characters are labels such as «1-р курс», not answers.
    wanted += [quote] + [part for part in quote.split(' · ') if len(part) >= 12]
    wanted += [value for value in (question.get('any_of') or []) if len(value) >= 5]
    found = []
    for phrase in wanted:
        phrase = phrase.strip()
        if phrase and phrase not in found and reachable(dict(support=[dict(url=url, phrase=phrase)]), rows):
            found.append(phrase)
    return [dict(url=url, phrase=phrase) for phrase in found]


def build_check40(rows, output, source=CHECK40_SOURCE):
    """Retrieval copy of the 40-question check set (agent-written 11/22; development since 11/23)."""
    data = json.loads(Path(source).read_text(encoding='utf-8'))
    questions = []
    for q in data['questions']:
        item = dict(id=q['id'], kind=q['kind'], query=q['query'], form=q.get('form'), domain=q.get('domain'))
        if q['kind'] == 'answerable':
            item.update(answer_mn=q.get('gold_quote') or '', support=check40_phrases(q, rows),
                        required_values=q.get('required_values') or q.get('any_of') or [q.get('gold_quote', '')[:40]])
            if not item['support']:  # keep the shape valid; the run lists it as not in the index
                item['support'] = [dict(url=q.get('source_url') or 'table', phrase=q.get('gold_quote') or q['query'])]
        elif q['kind'] == 'unanswerable':
            item['why_mn'] = q.get('note') or 'Өгөгдөлд алга (11/22 багц).'
        else:
            item['note_mn'] = q.get('note')
        questions.append(item)
    out = dict(schema_version=1, status='draft', source=shown_path(source),
               label_scope=('Retrieval copy of the agent-written 40-question check set (11/22), used to develop the system since 11/23. '
                            'One source page per question (not exhaustive relevance). Development ranks only.'),
               expected_counts={kind: sum(q['kind'] == kind for q in questions) for kind in ('answerable', 'unanswerable', 'reception')},
               questions=questions)
    return write_and_lock(out, output)


def build_office(labels_path, output):
    """Locked retrieval set from the merged office-30 labels (questions and sample answers: the training office;
    passage labels: agents, checked by a second agent; not human-reviewed)."""
    cases = json.loads(Path(labels_path).read_text(encoding='utf-8'))['cases']
    questions, seen, duplicates = [], {}, {}
    for case in cases:
        if case.get('skip'):
            continue
        # Two office questions open with the same words (T02-2 and T05-2): one search, counted once.
        same = seen.get(normalize(case['query']))
        if same:
            duplicates[case['id']] = same
            continue
        seen[normalize(case['query'])] = case['id']
        item = dict(id=case['id'], office_id=case['office_id'], turn=case['turn'], kind=case['kind'], query=case['query'],
                    context_joined=case['context_joined'])
        if case['kind'] == 'answerable':
            item.update(answer_mn=case.get('answer_mn') or '', support=[dict(url=s['url'], phrase=s['phrase']) for s in case['support']],
                        required_values=case.get('required_values') or [])
        else:
            item.update(why_mn=case.get('why_mn') or 'Сайтад алга.', searched_terms=case.get('searched_terms') or [])
        questions.append(item)
    out = dict(schema_version=1, status='draft', source=shown_path(labels_path),
               label_scope=('Training office 30 questions (2026-12-04, wording as written) split into turns; '
                            'passage labels by agents from the indexed passages, each checked by a second agent; '
                            'not human-reviewed. The system was fixed on these questions on 12/04. Development ranks only.'),
               expected_counts={kind: sum(q['kind'] == kind for q in questions) for kind in ('answerable', 'unanswerable')},
               same_query_counted_once=duplicates, questions=questions)
    return write_and_lock(out, output)


def write_and_lock(data, output):
    from evaluate_locked_questions import lock, validate_shape
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(f'{output} exists; a changed set needs a new file.')
    problems = validate_shape(data)
    if problems:  # checked before writing, so a refused set leaves no draft file behind
        raise ValueError('; '.join(problems))
    output.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    return lock(output, LOCKED_BY, assistant=True)


def markdown(report):
    lines = ['# W07 хайлтын харьцуулалт — түүхий дүн', '',
             f"Үүсгэсэн: {report['created_utc']} · git {report['git_head'][:7]} · корпус {report['corpus']['corpus_id'][:12]}", '',
             'Зөв хэсэг эхний 1 / 3 / 5 / 10-д орсон тоо, MRR@10 (асуултын багц бүрээр).', '']
    for set_name, per_arm in report['results'].items():
        cover = report['coverage'][set_name]
        missing = ', '.join(cover['unreachable']) or 'байхгүй'
        lines += [f"## {set_name} — тоолсон {cover['scored']} (хариутай {cover['answerable']}; зөв хэсэг корпуст алга: {missing}), "
                  f"хариугүй/бусад {cover['others']}", '',
                  '| Арга | 1 | 3 | 5 | 10 | MRR@10 | Хариугүйд үр дүн буцаасан | Медиан хугацаа (сек) |',
                  '|---|---|---|---|---|---|---|---|']
        for arm in ARM_NAMES:
            r = per_arm[arm]
            s = r['summary']
            lines.append(f"| {arm} | {s['top_1']} | {s['top_3']} | {s['top_5']} | {s['top_10']} | {s['mrr_at_10']} | "
                         f"{r['no_answer_with_candidates']}/{r['no_answer_questions']} | {r['median_latency_seconds']} |")
        lines.append('')
    lines += ['## Нийлбэр (бүх багц)', '', '| Арга | Асуулт | 1 | 3 | 5 | 10 | MRR@10 |', '|---|---|---|---|---|---|---|']
    for arm, s in report['pooled'].items():
        lines.append(f"| {arm} | {s['cases']} | {s['top_1']} | {s['top_3']} | {s['top_5']} | {s['top_10']} | {s['mrr_at_10']} |")
    return '\n'.join(lines) + '\n'


def run(set_paths, output, database=None):
    output = Path(output)
    release = None
    if database is None:
        database, release = default_database()
    sets = {}
    meta = {}
    for path in set_paths:
        data = load_set(path)
        name = Path(path).stem
        sets[name] = data
        questions = data['questions']
        answerable = sum(q.get('kind') == 'answerable' and bool(q.get('support')) for q in questions)
        meta[name] = dict(path=Path(path).as_posix(), questions_sha256=data['questions_sha256'],
            locked_by=data.get('locked_by'), lock_kind=data.get('lock_kind', 'person'),
            label_scope=data.get('label_scope'), answerable=answerable, others=len(questions) - answerable)
    guard_network()
    import website_retrieval
    from website_retrieval import WebsiteRetriever, load_domains, load_morphology
    retriever = WebsiteRetriever(root=ROOT, database=database)
    status = retriever.status()
    if not status.get('available'):
        raise RuntimeError('Local corpus unavailable.')
    configured_k = website_retrieval.RRF_K

    def set_rrf_k(k):
        previous = website_retrieval.RRF_K
        website_retrieval.RRF_K = k
        return previous

    def search(query, mode, limit, domain_boost):
        return retriever.search(query, limit=limit, mode=mode, domain_boost=domain_boost)

    # Warm-up: loads E5 and embeds the corpus once, so no arm pays for it.
    search('сургуулийн хаяг', 'rrf', LIMIT, False)
    with retriever._lock:
        rows = list(retriever._rows)
    rows_sha = sha256_bytes(json.dumps([r['source_id'] for r in rows]).encode())
    results, coverage = run_sets(sets, search, ARMS, set_rrf_k, rows=rows)
    if website_retrieval.RRF_K != configured_k:
        raise RuntimeError('RRF constant was not restored.')
    domains = load_domains(ROOT) or {}
    morph = load_morphology(ROOT)
    report = dict(created_utc=datetime.now(timezone.utc).isoformat(),
        scope='Development ranks on assistant-labelled sets (URL + phrase); not answer accuracy, not exhaustive relevance, not a statistical test.',
        git_head=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        code_sha256_lf={name: sha256_bytes((ROOT / name).read_text(encoding='utf-8').encode())
                        for name in ('website_retrieval.py', 'tools/compare_retrieval_w07.py')},
        model_catalog=json.loads((ROOT / 'config/model-catalog/intfloat--multilingual-e5-small.json').read_text(encoding='utf-8-sig')),
        corpus=dict(database=shown_path(database), content_release=release,
                    corpus_id=status.get('corpus_id'), counts=status.get('counts'),
                    database_sha256=sha256_bytes(retriever.database.read_bytes()), indexed_source_ids_sha256=rows_sha),
        settings=dict(limit=LIMIT, configured_rrf_k=configured_k,
                      domain_boost_config=dict(enabled=domains.get('enabled'), weight=domains.get('weight')),
                      morphology=dict(method=morph[0], weight=morph[1]) if morph else None,
                      network='localhost_only', llm_calls=0,
                      latency_note='Diagnostic only: one process, E5 warmed up before the first arm.'),
        arms=[dict(arm) for arm in ARMS], sets=meta, coverage=coverage, results=results, pooled=pooled(results))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=1)
    output.with_suffix('.md').write_text(markdown(report), encoding='utf-8', newline='\n')
    return report


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--export-rows', type=Path, metavar='JSONL', help='write the indexed passages; loads no model')
    action.add_argument('--run', type=Path, metavar='OUTPUT', help='score every arm on every --set; needs .venv-modeltools')
    action.add_argument('--build-check40', type=Path, metavar='OUTPUT', help='write and lock the retrieval copy of the check set')
    action.add_argument('--build-office', type=Path, metavar='OUTPUT', help='write and lock the office-30 set from --labels')
    parser.add_argument('--labels', type=Path, help='merged office-30 labels (JSON with "cases")')
    parser.add_argument('--set', action='append', default=[], help='a locked question file (repeatable)')
    parser.add_argument('--database', type=Path, help='website database; default: the active content release')
    args = parser.parse_args()
    if args.export_rows:
        print(export_rows(args.export_rows, args.database))
    elif args.build_check40 or args.build_office:
        from website_retrieval import WebsiteRetriever
        if args.build_office:
            if not args.labels:
                parser.error('--build-office needs --labels')
            locked = build_office(args.labels, args.build_office)
        else:
            retriever = WebsiteRetriever(root=ROOT, database=args.database or default_database()[0], use_dense=False)
            with retriever._lock:
                retriever._refresh()
                rows = list(retriever._rows)
            locked = build_check40(rows, args.build_check40)
        print(json.dumps({k: v for k, v in locked.items() if k != 'questions'}, ensure_ascii=False))
    else:
        if not args.set:
            parser.error('--run needs at least one --set')
        report = run(args.set, args.run, args.database)
        print(json.dumps(report['pooled'], ensure_ascii=False))
