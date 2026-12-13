"""W08 (2026-12-13): the rule selector versus the Gemma (LLM) selector on the same frozen evidence.

FORCED SELECTOR ON RETRIEVED EVIDENCE. In the running system most answers come from the school's
tables and stored answers, so the passage selector is rarely reached. This tool therefore gives
BOTH selectors the production retriever's first five passages for every question, whatever the
running system would have done with that question. The numbers describe "what each selector
picks from the retrieved passages", not what a visitor sees.

    freeze     retrieval, scoped sources and evidence units for every question, before any selector runs
    run        rule / gemma / gemma_first / bm25_top1 / bm25_top3 on the frozen units; then every
               question a second time for rule and gemma (resumable: saved after every question)
    summarize  counts per condition, repeat-run counts, rule-vs-gemma differences, blind grading items

    .venv-modeltools/Scripts/python.exe -X utf8 tools/compare_selectors_w08.py freeze --out runtime/eval/w08-selectors/run-20261213
    .venv-modeltools/Scripts/python.exe -X utf8 tools/compare_selectors_w08.py run --out runtime/eval/w08-selectors/run-20261213
    .venv-modeltools/Scripts/python.exe -X utf8 tools/compare_selectors_w08.py summarize --out runtime/eval/w08-selectors/run-20261213

The automatic checks are literal screens (a value or phrase is present), never accuracy. The
question sets are assistant-written development sets. No existing file is edited; the answer
selection configuration is read, not changed. Outputs stay under runtime/ (local only).
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import re
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
for _path in (ROOT, ROOT / 'tools'):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from evaluate_locked_questions import normalize  # noqa: E402
from evaluate_system import present  # noqa: E402

SCOPE = ('Forced selector on retrieved evidence: every selector receives the production retriever\'s first five '
         'passages for every question. In the running system most of these questions are answered from school '
         'tables and stored answers before any selector runs, so these counts are not what a visitor sees. '
         'Assistant-written development questions; literal screens, not accuracy.')
ANSWERABLE_SETS = (('w04', 'data/rag-locked-questions-20261102.json'),
                   ('w04b', 'data/rag-locked-questions-20261104b.json'),
                   ('check40', 'data/eval/w07-check40-retrieval-20261207.json'),
                   ('office30', 'data/eval/w07-office30-retrieval-20261207.json'))
CHECK40_ORIGINAL = 'data/eval/system-questions-draft-20261122.json'
CONTROLS = (('w04', 'data/rag-locked-questions-20261102.json', tuple(f'U{n:02d}' for n in range(1, 10))),
            ('w04b', 'data/rag-locked-questions-20261104b.json', tuple(f'BU{n:02d}' for n in range(1, 9))),
            ('check40', CHECK40_ORIGINAL, tuple(f'Q{n}' for n in range(21, 31))))
TRACKED = ('rule_selector.py', 'rag_runtime.py', 'evidence_contract.py', 'answer_contract.py', 'source_fields.py',
           'answer_types.py', 'tools/evaluate_llm_selection.py', 'config/answer-selection.json',
           'runtime/rag-model.json')
RUNNER = 'tools/compare_selectors_w08.py'
PROVIDER_FAILURES = frozenset({'provider_unavailable', 'provider_busy', 'provider_or_format_failure',
                               'incomplete_generation', 'generation_deadline_exceeded'})
MAX_PROVIDER_FAILURES = 3
WARM_UP_QUERY = 'Сургуулийн хаяг хаана байдаг вэ?'
CONDITIONS = ('rule', 'gemma', 'gemma_first', 'bm25_top1', 'bm25_top3')
GRADED = ('rule', 'gemma', 'gemma_first')
STRATA = ('answerable_gold_in_candidates', 'answerable_gold_not_in_candidates', 'control')
STRATUM_TITLES = {
    'answerable_gold_in_candidates': 'Answerable, gold passage among the 5 retrieved',
    'answerable_gold_not_in_candidates': 'Answerable, gold passage NOT among the 5 retrieved',
    'control': 'Controls that must be refused (no answer on the website)'}
HIDDEN_EMAIL = '[имэйл нуусан]'
_OTHER_EMAIL = re.compile(r'[\w.+-]+@(?!nmct\.edu\.mn\b)[\w-]+(?:\.[\w-]+)+', re.I)


# ---------------------------------------------------------------- pure helpers (tested)

def utc():
    return datetime.now(timezone.utc).isoformat()


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def value_present(value, text):
    """A list means any one wording counts (W04 A19); a plain number matches only as a whole number."""
    if isinstance(value, list):
        return any(value_present(item, text) for item in value)
    return present(value, text)


def required_values_check(question, answer):
    """(ok, missing): every required value and one of any_of is in the answer; ok is None when
    nothing was rendered or the question promises no value. A literal screen, not correctness."""
    required, any_of = question.get('required_values') or [], question.get('any_of') or []
    if not answer or not (required or any_of):
        return None, []
    missing = [value for value in required if not value_present(value, answer)]
    return (not missing and (not any_of or any(value_present(value, answer) for value in any_of))), missing


def joined_by_source(units):
    """One text per source, its units in order: a promised phrase may run over two neighbouring units."""
    groups = {}
    for unit in units:
        groups.setdefault((unit.get('source_id'), unit.get('url')), []).append(unit.get('text') or '')
    return [dict(url=url, text='\n'.join(texts)) for (_, url), texts in groups.items()]


def gold_in_passages(supports, passages):
    """Some promised (url, phrase) is in a passage of that URL (the W07 rule)."""
    return any(passage.get('url') == item['url'] and normalize(item['phrase']) in normalize(passage.get('text') or '')
               for item in supports or [] for passage in passages)


def gold_rank(supports, candidates):
    for rank, candidate in enumerate(candidates, 1):
        if gold_in_passages(supports, [candidate]):
            return rank
    return None


def phrase_in_text(supports, text):
    """Some promised phrase is in the text, whatever page it came from."""
    return any(normalize(item['phrase']) in normalize(text or '') for item in supports or [])


def stratum(row):
    if row['kind'] == 'control':
        return 'control'
    return 'answerable_gold_in_candidates' if row.get('gold_in_candidates') else 'answerable_gold_not_in_candidates'


def condition_record(question, units, output, root_ids, wall_ms, llm_calls, reason=None, **extra):
    """One condition's result for one question, with the automatic literal screens."""
    output = output or {}
    accepted = bool(output.get('accepted') and output.get('answer'))
    answer = output.get('answer') if accepted else ''
    selected_ids = list(output.get('selected_unit_ids') or []) if accepted else []
    lookup = {unit['unit_id']: unit for unit in units}
    selected = [lookup[unit_id] for unit_id in selected_ids if unit_id in lookup]
    answerable = question.get('kind') == 'answerable'
    ok, missing = required_values_check(question, answer) if answerable else (None, [])
    checks = dict(accepted=accepted, required_values_present=ok, missing_values=missing,
                  gold_phrase_selected=(gold_in_passages(question.get('support'), joined_by_source(selected))
                                        if answerable and accepted else None),
                  gold_phrase_in_answer=(phrase_in_text(question.get('support'), answer)
                                         if answerable and accepted else None),
                  answer_chars=len(answer))
    return dict(root_ids=list(root_ids or []), selected_unit_ids=selected_ids, accepted=accepted,
                reason=reason or output.get('reason') or 'selector_abstained', answer=answer, checks=checks,
                wall_ms=round(wall_ms, 3), llm_calls=llm_calls, **extra)


def first_proposal(result, units):
    """Gemma's first reply (before any repair call) as stable unit ids.

    state: 'none' (no model call was made), 'invalid', 'unknown_label', 'insufficient' or 'selection'.
    The labels u1..uN are positions in the frozen unit list, as GroundedGenerator.generate numbers them.
    """
    attempts = result.get('selection_attempts') or []
    proposal = attempts[0].get('proposal') if attempts and isinstance(attempts[0], dict) else None
    if not isinstance(proposal, dict):
        return dict(state='none', labels=[], unit_ids=[])
    labels = proposal.get('unit_ids')
    if (type(proposal.get('insufficient')) is not bool or not isinstance(labels, list)
            or any(not isinstance(label, str) for label in labels)):
        return dict(state='invalid', labels=[], unit_ids=[])
    by_label = {f'u{number + 1}': unit['unit_id'] for number, unit in enumerate(units)}
    if any(label not in by_label for label in labels):
        return dict(state='unknown_label', labels=labels, unit_ids=[])
    if proposal['insufficient']:
        return dict(state='invalid' if labels else 'insufficient', labels=labels, unit_ids=[])
    if not labels:
        return dict(state='invalid', labels=[], unit_ids=[])
    return dict(state='selection', labels=labels, unit_ids=[by_label[label] for label in labels])


def provider_timing(result):
    """Provider durations per call in milliseconds (Ollama reports nanoseconds)."""
    rows = []
    for usage in result.get('provider_usage_by_attempt') or []:
        row = {key: usage[key] for key in ('prompt_eval_count', 'eval_count') if key in usage}
        for key in ('total_duration', 'load_duration', 'prompt_eval_duration', 'eval_duration'):
            if key in usage:
                row[key.replace('_duration', '_ms')] = round(usage[key] / 1e6, 2)
        rows.append(row)
    return rows


def cache_assisted(provider_rows, limit_ms_per_token=0.15):
    """A call whose prompt was read much faster than a cold read: the provider reused a cached prompt."""
    return any(row.get('prompt_eval_count') and 'prompt_eval_ms' in row
               and row['prompt_eval_ms'] / row['prompt_eval_count'] < limit_ms_per_token for row in provider_rows or [])


def same_result(first, second):
    """Whether a repeated run gave the same selection and the same text; None when either run failed."""
    if first is None or second is None or first.get('provider_failure') or second.get('provider_failure'):
        return None
    out = dict(same_unit_ids=(first['root_ids'] == second['root_ids']
                              and first['selected_unit_ids'] == second['selected_unit_ids']),
               same_answer=first['answer'] == second['answer'] and first['accepted'] == second['accepted'])
    if 'first_proposal_labels' in first or 'first_proposal_labels' in second:
        out['same_first_proposal'] = first.get('first_proposal_labels') == second.get('first_proposal_labels')
    return out


def mask_private(text):
    """Staff mobiles and non-school e-mail addresses are not shown to graders (project rule)."""
    from privacy_filter import hide_mobiles
    return _OTHER_EMAIL.sub(HIDDEN_EMAIL, hide_mobiles(text or ''))


def middle(values):
    return round(statistics.median(values), 2) if values else None


TIMING_SCOPE = ('median_wall_ms and max_wall_ms cover only the questions with at least one selectable evidence unit '
                '(timed_n), where a selector actually ran. With no unit nothing runs and wall_ms is about 0; '
                'median_wall_ms_all_questions keeps the figure that includes those questions.')


def summarize_rows(rows, conditions=CONDITIONS):
    """Counts per stratum and condition. Provider failures are counted apart, never as refusals.

    Times are taken only where a selector ran (the question has at least one evidence unit): a
    question with no unit returns at once, and its near-zero wall_ms would pull the median down.
    """
    out = {}
    groups = {name: [row for row in rows if stratum(row) == name] for name in STRATA}
    groups['answerable_all'] = [row for row in rows if row['kind'] == 'answerable']
    for name, members in groups.items():
        block = dict(n=len(members), gold_in_units=sum(bool(row.get('gold_in_units')) for row in members),
                     no_units=sum(not row.get('unit_count') for row in members), conditions={})
        for condition in conditions:
            pairs = [(row, row['conditions'][condition]) for row in members if condition in row.get('conditions', {})]
            items = [item for _, item in pairs]
            valid = [item for item in items if not item.get('provider_failure')]
            accepted = [item for item in valid if item['accepted']]
            walls = [item['wall_ms'] for row, item in pairs if not item.get('provider_failure') and row.get('unit_count')]
            block['conditions'][condition] = dict(
                n=len(items), provider_failures=len(items) - len(valid), accepted=len(accepted),
                not_accepted=len(valid) - len(accepted),
                required_values_present=sum(item['checks']['required_values_present'] is True for item in accepted),
                gold_phrase_selected=sum(item['checks']['gold_phrase_selected'] is True for item in accepted),
                gold_phrase_in_answer=sum(item['checks']['gold_phrase_in_answer'] is True for item in accepted),
                timed_n=len(walls), median_wall_ms=middle(walls), max_wall_ms=round(max(walls), 2) if walls else None,
                median_wall_ms_all_questions=middle([item['wall_ms'] for item in valid]),
                questions_with_model_call=sum(bool(item.get('llm_calls')) for item in valid),
                median_answer_chars=middle([item['checks']['answer_chars'] for item in accepted]),
                llm_calls=sum(item.get('llm_calls', 0) for item in items),
                repair_calls=sum(item.get('repair_calls', 0) for item in items),
                questions_with_repair=sum(bool(item.get('repair_calls')) for item in items),
                reasons_not_accepted=dict(Counter(item['reason'] for item in valid if not item['accepted'])))
        out[name] = block
    return out


def repeat_counts(rows):
    """How many questions gave the identical selection and the identical text on the second run."""
    out = {}
    for name in ('rule', 'gemma'):
        compared = [(row['key'], row['repeat'][name]) for row in rows if (row.get('repeat') or {}).get(name)]
        block = dict(compared=len(compared),
                     not_compared=sum(1 for row in rows if not (row.get('repeat') or {}).get(name)),
                     identical_unit_ids=sum(item['same_unit_ids'] for _, item in compared),
                     identical_answer=sum(item['same_answer'] for _, item in compared),
                     identical_both=sum(item['same_unit_ids'] and item['same_answer'] for _, item in compared),
                     changed=[key for key, item in compared if not (item['same_unit_ids'] and item['same_answer'])])
        if any('same_first_proposal' in item for _, item in compared):
            block['identical_first_proposal'] = sum(item.get('same_first_proposal') is True for _, item in compared)
        out[name] = block
    return out


def differences(rows, left='rule', right='gemma'):
    """Questions where the two conditions do not show the same text."""
    out = []
    for row in rows:
        a, b = row.get('conditions', {}).get(left), row.get('conditions', {}).get(right)
        if a is None or b is None or a.get('provider_failure') or b.get('provider_failure'):
            continue
        if a['accepted'] == b['accepted'] and a['answer'] == b['answer']:
            continue
        kind = ('both_answered_different_text' if a['accepted'] and b['accepted'] else
                f'only_{left}_answered' if a['accepted'] else f'only_{right}_answered')
        entry = dict(key=row['key'], stratum=stratum(row), difference=kind,
                     same_unit_ids=a['selected_unit_ids'] == b['selected_unit_ids'])
        for name, item in ((left, a), (right, b)):
            entry[name] = dict(accepted=item['accepted'], reason=item['reason'],
                               answer_chars=item['checks']['answer_chars'], units=len(item['selected_unit_ids']),
                               required_values_present=item['checks']['required_values_present'],
                               gold_phrase_selected=item['checks']['gold_phrase_selected'])
        out.append(entry)
    return out


def grading_items(rows, unit_texts, salt, conditions=GRADED, seed=20261213):
    """One blind item per distinct (question, answer text); the key maps item ids to conditions.

    ``unit_texts``: {question key: {unit id: text}}. Items carry no condition name and are shuffled.
    A provider failure is neither an answer nor a refusal and gives no item.
    """
    items, key = [], {}
    for row in rows:
        distinct = {}
        for condition in conditions:
            item = row.get('conditions', {}).get(condition)
            if item is None or item.get('provider_failure'):
                continue
            distinct.setdefault(item['answer'] or '', []).append((condition, item))
        for answer, group in distinct.items():
            item_id = hashlib.sha256(f"{salt}|{row['key']}|{answer}".encode('utf-8')).hexdigest()[:16]
            texts = unit_texts.get(row['key'], {})
            evidence = '\n\n'.join(texts[unit_id] for unit_id in group[0][1]['selected_unit_ids'] if unit_id in texts)
            phrases = list(dict.fromkeys(item['phrase'] for item in row.get('support') or []))[:3]
            items.append(dict(item_id=item_id, qid=row['id'], set=row['set'], kind=row['kind'], query=row['query'],
                              gold_answer_mn=row.get('answer_mn') or '',
                              required_values=(row.get('required_values') or []) + (
                                  [dict(any_one_of=row['any_of'])] if row.get('any_of') else []),
                              gold_phrases=phrases, control_reason_mn=row.get('why_mn') or '',
                              answer=mask_private(answer), selected_evidence=mask_private(evidence)[:1500]))
            key[item_id] = dict(key=row['key'], conditions=[condition for condition, _ in group])
    random.Random(seed).shuffle(items)
    return items, key


def markdown(summary):
    lines = ['# W08: rule selector vs Gemma selector on the same frozen evidence (raw run)', '',
             summary['scope'], '',
             f"Release {summary['release_id']} · corpus {str(summary['corpus_id'])[:12]} · model {summary['model']} "
             f"({str(summary['model_digest'])[:19]}) · questions {summary['questions']['total']} "
             f"(answerable {summary['questions']['answerable']}, controls {summary['questions']['controls']})", '',
             *([f"SMOKE SAMPLE of {summary['questions']['total']} questions only; not the experiment.", '']
               if summary['questions'].get('sample_limit') else []),
             'Columns: "answered" = a text was rendered; "values" = every required value is in that text; '
             '"gold phrase" = a promised phrase of the promised page is inside the selected units. '
             'These are literal screens, not correctness; a refusal on a control is the wanted result.', '',
             'Time: "timed n" = the questions with at least one selectable unit, where the selector actually ran; '
             '"median ms" and "max ms" are over those questions only. A question with no selectable unit returns '
             'at once (about 0 ms, no model call) and is left out of the time, though it is counted in "n".', '',
             *([f"Timing note: {summary['timing_note']}", ''] if summary.get('timing_note') else [])]
    for name in STRATA:
        block = summary['strata'][name]
        lines += [f"## {STRATUM_TITLES[name]} (n = {block['n']}; gold phrase inside a selectable unit: "
                  f"{block['gold_in_units']}; no selectable unit at all: {block['no_units']})", '',
                  '| Condition | n | answered | values | gold phrase | timed n | median ms | max ms | LLM calls | repair calls | provider failures |',
                  '|---|---|---|---|---|---|---|---|---|---|---|']
        for condition in summary['conditions']:
            c = block['conditions'][condition]
            screens = ('— | —' if name == 'control' else f"{c['required_values_present']} | {c['gold_phrase_selected']}")
            lines.append(f"| {condition} | {c['n']} | {c['accepted']} | {screens} | {c['timed_n']} | "
                         f"{c['median_wall_ms']} | {c['max_wall_ms']} | {c['llm_calls']} | {c['repair_calls']} | "
                         f"{c['provider_failures']} |")
        lines.append('')
    lines += ['## Repeat run (the same frozen input a second time)', '',
              '| Condition | compared | identical unit ids | identical answer text | identical both | changed |',
              '|---|---|---|---|---|---|']
    for name, block in summary['repeat'].items():
        lines.append(f"| {name} | {block['compared']} | {block['identical_unit_ids']} | {block['identical_answer']} | "
                     f"{block['identical_both']} | {', '.join(block['changed']) or '—'} |")
    counts = Counter(item['difference'] for item in summary['rule_vs_gemma'])
    lines += ['', f"## Questions where rule and gemma differ ({len(summary['rule_vs_gemma'])})", '',
              ' · '.join(f'{name}: {count}' for name, count in sorted(counts.items())) or 'none', '',
              '| Question | group | difference | rule (answered / chars / values / gold) | gemma (answered / chars / values / gold) |',
              '|---|---|---|---|---|']

    def cell(item):
        return f"{item['accepted']} / {item['answer_chars']} / {item['required_values_present']} / {item['gold_phrase_selected']}"
    for item in summary['rule_vs_gemma']:
        lines.append(f"| {item['key']} | {item['stratum']} | {item['difference']} | {cell(item['rule'])} | {cell(item['gemma'])} |")
    lines += ['', f"Rule vs the second gemma run: {summary.get('rule_vs_gemma_run2_count')} questions differ. "
              f"Model calls that reused a cached prompt (timing not cold): "
              f"{', '.join(summary.get('prompt_cache_assisted') or []) or 'none'}."]
    lines += ['', '## Provider failures (not refusals)', '',
              ', '.join(f"{item['key']} [{item['condition']}: {item['reason']}]" for item in summary['provider_failures']) or 'none', '',
              '## Questions left out', '']
    for name, block in summary['questions']['sets'].items():
        lines.append(f"- {name}: answerable in file {block['answerable_in_file']}, kept {block['kept']}, dropped "
                     f"{len(block['dropped'])} ({', '.join(block['dropped']) or '—'}): {block['drop_reason']}")
    lines.append('')
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- questions

def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, value, indent=1):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=indent) + '\n', encoding='utf-8', newline='\n')
    os.replace(temporary, path)


def load_questions(rows, root=ROOT):
    """Answerable questions whose promised passage is in the index (the W07 split), plus the controls."""
    import compare_retrieval_w07 as w07
    root = Path(root)
    original = {q['id']: q for q in read_json(root / CHECK40_ORIGINAL)['questions']}
    questions, sets = [], {}
    for name, path in ANSWERABLE_SETS:
        data = w07.load_set(root / path)
        every = [q for q in data['questions'] if q.get('kind') == 'answerable' and q.get('support')]
        kept, dropped = w07.split_reachable(data['questions'], rows)
        sets[name] = dict(path=path, questions_sha256=data['questions_sha256'], answerable_in_file=len(every),
                          kept=len(kept), dropped=dropped,
                          drop_reason='no indexed passage of the active release carries a promised (url, phrase)')
        for q in kept:
            required, any_of = q.get('required_values') or [], []
            if name == 'check40':
                # The retrieval copy merged «one of these» values into required_values; the original
                # file keeps them apart, and tools/evaluate_system.score reads them that way.
                source = original[q['id']]
                if source['query'] != q['query']:
                    raise ValueError('check40 copy and original differ: ' + q['id'])
                if source.get('required_values') or source.get('any_of'):
                    required, any_of = source.get('required_values') or [], source.get('any_of') or []
            questions.append(dict(key=f"{name}:{q['id']}", set=name, id=q['id'], kind='answerable', query=q['query'],
                                  answer_mn=q.get('answer_mn') or '', required_values=required, any_of=any_of,
                                  support=[dict(url=s['url'], phrase=s['phrase']) for s in q['support']], why_mn=''))
    control_sets = {}
    for name, path, ids in CONTROLS:
        by_id = {q['id']: q for q in read_json(root / path)['questions']}
        for qid in ids:
            q = by_id[qid]
            if q.get('kind') != 'unanswerable':
                raise ValueError('Not a must-refuse question: ' + qid)
            questions.append(dict(key=f"{name}:{qid}", set=name, id=qid, kind='control', query=q['query'],
                                  answer_mn='', required_values=[], any_of=[], support=[],
                                  why_mn=q.get('why_mn') or q.get('distractor') or ''))
        control_sets[name] = dict(path=path, ids=list(ids))
    keys = [q['key'] for q in questions]
    if len(set(keys)) != len(keys):
        raise ValueError('Duplicate question keys.')
    return questions, sets, control_sets


def spread(items, limit):
    """An evenly spaced sample for a smoke test (keeps the first and the last item)."""
    if not limit or limit >= len(items):
        return list(items)
    if limit == 1:
        return [items[0]]
    return [items[round(i * (len(items) - 1) / (limit - 1))] for i in range(limit)]


# ---------------------------------------------------------------- freeze

def code_hashes(root=ROOT):
    return {name: sha_file(Path(root) / name) for name in TRACKED + (RUNNER,)}


def model_identity(generator):
    """The configured model's entry in the local provider's inventory (name and digest)."""
    tags = generator._request('GET', '/api/tags', None, 5)
    matches = [item for item in tags.get('models') or [] if isinstance(item, dict)
               and generator.model in (item.get('name'), item.get('model'))]
    if len(matches) != 1 or not matches[0].get('digest'):
        raise RuntimeError('The configured model is not installed exactly once in the local provider.')
    return dict(model=generator.model, digest=matches[0]['digest'], details=matches[0].get('details'),
                size=matches[0].get('size'), base_url=generator.base_url)


def freeze(out, limit=None, root=ROOT):
    import compare_retrieval_w07 as w07
    from content_release import ContentReleaseManager
    from evidence_contract import evidence_units
    from rag_runtime import GroundedGenerator
    from tools.evaluate_llm_selection import scoped_sources
    from website_retrieval import WebsiteRetriever
    root, out = Path(root), Path(out)
    target = out / 'frozen.json'
    if target.exists():
        raise FileExistsError(f'{target} exists; a new freeze needs a new directory.')
    w07.guard_network()
    active = ContentReleaseManager(root).resolve()
    if not active or not active.get('release_id') or not active.get('website_database'):
        raise RuntimeError('No active content release resolves; the legacy database is not used here.')
    database = Path(active['website_database'])
    retriever = WebsiteRetriever(root, database)
    if not retriever.status().get('available'):
        raise RuntimeError('The release corpus is unavailable.')
    warm = retriever.search('сургуулийн хаяг', limit=5)
    status = retriever.status()
    if warm['backend'] != 'bm25+e5_rrf' or status.get('dense_status') != 'ready':
        raise RuntimeError('The retriever is BM25-only here (no E5); run under .venv-modeltools.')
    with retriever._lock:
        rows = list(retriever._rows)
    questions, sets, control_sets = load_questions(rows, root)
    questions = spread(questions, limit)
    generator = GroundedGenerator(root)
    provider_status = generator.status()
    if not provider_status.get('available'):
        raise RuntimeError('The local model is not available: ' + str(provider_status.get('reason')))
    identity = model_identity(generator)
    cases = []
    for number, question in enumerate(questions, 1):
        retrieval = retriever.search(question['query'], limit=5)
        if retrieval['backend'] != 'bm25+e5_rrf' or retrieval['corpus_id'] != status['corpus_id']:
            raise RuntimeError('Retrieval fell back or the corpus changed at ' + question['key'])
        candidates = retrieval['candidates']
        sources = scoped_sources(question['query'], candidates)
        units = evidence_units(sources, max_characters=900)
        case = dict(question, retrieval=retrieval, sources=sources, units=units,
                    candidate_count=len(candidates), source_count=len(sources), unit_count=len(units),
                    candidate_sha256=digest(sources), evidence_units_sha256=digest(units))
        if question['kind'] == 'answerable':
            case.update(gold_rank=gold_rank(question['support'], candidates),
                        gold_in_candidates=gold_in_passages(question['support'], candidates),
                        gold_in_scoped_sources=gold_in_passages(question['support'], sources),
                        gold_in_units=gold_in_passages(question['support'], joined_by_source(units)))
        else:
            case.update(gold_rank=None, gold_in_candidates=None, gold_in_scoped_sources=None, gold_in_units=None)
        cases.append(case)
        print(f"freeze {number}/{len(questions)} {question['key']} candidates={len(candidates)} "
              f"sources={len(sources)} units={len(units)} gold_in_candidates={case['gold_in_candidates']} "
              f"gold_in_units={case['gold_in_units']}", flush=True)
    frozen = dict(schema_version=1, frozen_utc=utc(), scope=SCOPE,
                  protocol=('retrieval = WebsiteRetriever(active release).search(query, limit=5); '
                            'sources = scoped_sources(query, candidates); units = evidence_units(sources, 900). '
                            'No selector had run when this file was written.'),
                  human_reference_review=False, held_out_evaluation=False, sample_limit=limit,
                  release_id=active['release_id'], release_label=active.get('label'),
                  database_sha256=sha_file(database), corpus_id=status['corpus_id'], corpus_counts=status.get('counts'),
                  indexed_passages=len(rows), retrieval_backend=warm['backend'], dense_status=status['dense_status'],
                  model=identity, model_status=provider_status,
                  answer_selection=read_json(root / 'config/answer-selection.json'),
                  code_sha256=code_hashes(root), answerable_sets=sets, control_sets=control_sets,
                  counts=dict(total=len(cases), answerable=sum(c['kind'] == 'answerable' for c in cases),
                              controls=sum(c['kind'] == 'control' for c in cases),
                              gold_in_candidates=sum(bool(c['gold_in_candidates']) for c in cases),
                              gold_in_units=sum(bool(c['gold_in_units']) for c in cases),
                              no_candidates=sum(not c['candidate_count'] for c in cases),
                              no_units=sum(not c['unit_count'] for c in cases)),
                  cases=cases)
    write_json(target, frozen)
    print('frozen', json.dumps(frozen['counts']), sha_file(target), flush=True)
    return frozen


# ---------------------------------------------------------------- run

class Runner:
    def __init__(self, out, root=ROOT):
        from llm_runtime import _http_json
        from rag_runtime import GroundedGenerator
        from rule_selector import RULE_SELECTOR, RuleSelectionGenerator, answer_selection
        self.root, self.out = Path(root), Path(out)
        self.frozen_path = self.out / 'frozen.json'
        self.results_path = self.out / 'results.json'
        self.exchange_path = self.out / 'provider-exchanges.jsonl'
        self.frozen = read_json(self.frozen_path)
        self.frozen_sha = sha_file(self.frozen_path)
        self.config = answer_selection(self.root)
        if self.config['selector'] != RULE_SELECTOR or self.config != {
                key: self.frozen['answer_selection'][key] for key in self.config}:
            raise RuntimeError('config/answer-selection.json is not the frozen rule configuration.')
        self.rule_generator = RuleSelectionGenerator(single_unit_coverage=self.config['single_unit_coverage'],
                                                     typed_value_check=self.config['typed_value_check'])
        self.exchanges = []

        def transport(method, url, payload, timeout, max_bytes):
            record = dict(method=method, url=url, payload=deepcopy(payload), requested_utc=utc())
            self.exchanges.append(record)
            started = time.perf_counter()
            try:
                response = _http_json(method, url, payload, timeout, max_bytes)
                record.update(response=deepcopy(response), http_ms=round((time.perf_counter() - started) * 1000, 2))
                return response
            except Exception as error:
                record.update(error=type(error).__name__ + ': ' + str(error),
                              http_ms=round((time.perf_counter() - started) * 1000, 2))
                raise

        self.generator = GroundedGenerator(self.root, transport=transport)

    # -- checks before any selector runs
    def verify(self):
        from evidence_contract import evidence_units
        from tools.evaluate_llm_selection import scoped_sources
        changed = [name for name, expected in self.frozen['code_sha256'].items()
                   if name != RUNNER and sha_file(self.root / name) != expected]
        if changed:
            raise RuntimeError('Code or configuration differs from the frozen protocol: ' + ', '.join(changed))
        identity = model_identity(self.generator)
        if identity['digest'] != self.frozen['model']['digest'] or identity['model'] != self.frozen['model']['model']:
            raise RuntimeError('The local model differs from the frozen one.')
        for case in self.frozen['cases']:
            if (digest(case['sources']) != case['candidate_sha256']
                    or digest(case['units']) != case['evidence_units_sha256']):
                raise RuntimeError('Frozen sources or units changed: ' + case['key'])
            if evidence_units(scoped_sources(case['query'], case['sources']), max_characters=900) != case['units']:
                raise RuntimeError('Source preprocessing no longer gives the frozen units: ' + case['key'])

    # -- conditions
    def rule(self, case):
        from answer_contract import render_claims
        from rule_selector import bounded_lexical_selection
        from source_fields import source_bound_field_requirements
        query, sources, units = case['query'], case['sources'], case['units']
        started = time.perf_counter()
        selection = (bounded_lexical_selection(query, units, sources=sources,
                                               requirements=source_bound_field_requirements(query, sources),
                                               single_unit=self.config['single_unit_coverage'],
                                               typed=self.config['typed_value_check'])
                     if units else dict(selected_unit_ids=[], output=None, checked_subsets=[], ranked_top8=[]))
        wall = (time.perf_counter() - started) * 1000
        output = selection['output']
        # Not timed: the generator the running system builds, on the same sources. It must agree.
        production = self.rule_generator.generate(query, deepcopy(sources))
        accepted = bool(output and output.get('accepted'))
        equivalent = production['generated'] == accepted and (not accepted or (
            production.get('proposed_unit_ids') == selection['selected_unit_ids']
            and render_claims(production['claims'])[0] == output['answer']))
        return condition_record(case, units, output, selection['selected_unit_ids'], wall, 0,
                                reason=production['reason'], production_equivalent=equivalent,
                                production_latency_ms=production.get('latency_ms'),
                                checked_subsets=len(selection['checked_subsets']),
                                ranked_units=len(selection['ranked_top8']))

    def baseline(self, case, count):
        from tools.evaluate_llm_selection import common_render, lexical_selection
        started = time.perf_counter()
        selection = lexical_selection(case['query'], case['units'], count)
        output = common_render(case['query'], selection['selected_unit_ids'], case['units'],
                               abstained=selection['abstained'], sources=case['sources'])
        return condition_record(case, case['units'], output, selection['selected_unit_ids'],
                                (time.perf_counter() - started) * 1000, 0)

    def gemma_once(self, case, label):
        from answer_contract import render_claims
        from tools.evaluate_llm_selection import common_render
        query, sources, units = case['query'], case['sources'], case['units']
        before = len(self.exchanges)
        started = time.perf_counter()
        result = self.generator.generate(query, deepcopy(sources))
        generate_ms = (time.perf_counter() - started) * 1000
        if result.get('evidence_units'):
            keys = ('unit_id', 'source_id', 'text', 'start', 'end', 'context_unit_ids', 'page_span')
            if result['evidence_units'] != [{key: unit.get(key) for key in keys} for unit in units]:
                raise RuntimeError('Gemma saw different units: ' + case['key'])
        canonical = result.get('marker_repair_context_equivalence', {}).get('canonical_root_ids')
        roots = canonical if canonical is not None else result.get('proposed_unit_ids', [])
        output = common_render(query, roots, units, abstained=not result.get('generated'), sources=sources)
        wall = (time.perf_counter() - started) * 1000
        chats = [item for item in self.exchanges[before:] if item['url'].endswith('/api/chat')]
        if len(chats) != result.get('llm_calls', 0):
            raise RuntimeError('Recorded model calls differ from llm_calls: ' + case['key'])
        with self.exchange_path.open('a', encoding='utf-8', newline='\n') as handle:
            handle.write(json.dumps(dict(key=case['key'], run=label, reason=result.get('reason'), exchanges=chats),
                                    ensure_ascii=False) + '\n')
        own_answer = render_claims(result['claims'])[0] if result.get('generated') else ''
        proposal = first_proposal(result, units)
        calls = result.get('llm_calls', 0)
        # A refusal by the generator keeps the generator's reason; a selection the shared renderer
        # rejects keeps the renderer's reason.
        reason = result.get('reason') if not result.get('generated') else None
        record = condition_record(
            case, units, output, roots if result.get('generated') else [], wall, calls, reason=reason,
            generate_ms=round(generate_ms, 2), own_generated=bool(result.get('generated')),
            own_reason=result.get('reason'),
            own_answer_equals_common=(own_answer == (output.get('answer') or '')) if result.get('generated') else None,
            repair_calls=max(0, calls - 1), repair_reason=result.get('selection_repair_reason'),
            attempt_statuses=[attempt.get('status') for attempt in result.get('selection_attempts') or []],
            first_proposal_labels=proposal['labels'], first_proposal_state=proposal['state'],
            provider=provider_timing(result), provider_failure=result.get('reason') in PROVIDER_FAILURES)
        return record, result, proposal

    def gemma(self, case, label):
        record, result, proposal = self.gemma_once(case, label)
        if record['provider_failure']:
            first_reason = record['own_reason']
            print(f"  provider failure {first_reason} at {case['key']}; one retry in 10 s", flush=True)
            time.sleep(10)
            self.generator._cached_status = None  # probe the provider again rather than trust a failed status
            record, result, proposal = self.gemma_once(case, label + '-retry')
            record.update(retried=True, first_failure_reason=first_reason)
        return record, result, proposal

    def gemma_first(self, case, result, proposal, gemma_record):
        """The first proposal through the same shared renderer; no extra model call."""
        from tools.evaluate_llm_selection import common_render
        attempts = result.get('selection_attempts') or []
        first_ms = attempts[0].get('latency_ms') if attempts else None
        started = time.perf_counter()
        state = proposal['state']
        if state == 'selection':
            output, reason = common_render(case['query'], proposal['unit_ids'], case['units'],
                                           sources=case['sources']), None
        else:
            output = None
            reason = {'none': gemma_record['own_reason'], 'insufficient': 'insufficient_evidence',
                      'unknown_label': 'unknown_evidence_unit'}.get(state, 'invalid_generation')
        render_ms = (time.perf_counter() - started) * 1000
        return condition_record(case, case['units'], output, proposal['unit_ids'], (first_ms or 0) + render_ms,
                                1 if attempts else 0, reason=reason, derived_from='gemma',
                                wall_ms_note='first model call as timed inside the generator + shared render',
                                first_call_ms=first_ms, first_proposal_state=state,
                                # A failure after a complete first reply leaves the first proposal usable.
                                provider_failure=gemma_record['provider_failure'] and state == 'none')

    # -- loop
    def load_results(self):
        if self.results_path.exists():
            results = read_json(self.results_path)
            if results['frozen_sha256'] != self.frozen_sha:
                raise RuntimeError('results.json belongs to another frozen file.')
            return results
        return dict(schema_version=1, scope=SCOPE, frozen_sha256=self.frozen_sha, started_utc=utc(),
                    release_id=self.frozen['release_id'], corpus_id=self.frozen['corpus_id'],
                    model=self.frozen['model'], answer_selection=self.config,
                    timing_note=('One process, the E5 retriever loaded, another measurement running on this machine; '
                                 'wall_ms is diagnostic. The order of rule and gemma alternates by question. '
                                 'The second run of rule has warm caches.'),
                    invocations=[], questions=[])

    def failures(self, results):
        return [dict(key=row['key'], condition=name, reason=item.get('own_reason'))
                for row in results['questions'] for name, item in row.get('conditions', {}).items()
                if name in ('gemma', 'gemma_run2') and item.get('provider_failure')]

    def save(self, results):
        write_json(self.results_path, results)

    def check_failures(self, results):
        remaining = self.failures(results)
        if len(remaining) > MAX_PROVIDER_FAILURES:
            results['aborted'] = dict(utc=utc(), reason='more than 3 provider failures remain', failures=remaining)
            self.save(results)
            raise SystemExit('ABORT: more than 3 provider failures remain: ' + json.dumps(remaining, ensure_ascii=False))

    def warm_up(self):
        """One uncounted model call that loads the model. Its question is none of the measured ones,
        so the provider's prompt cache holds no measured prompt when the loop starts."""
        for case in self.frozen['cases']:
            if not case['unit_count']:
                continue
            before = len(self.exchanges)
            started = time.perf_counter()
            result = self.generator.generate(WARM_UP_QUERY, deepcopy(case['sources']))
            info = dict(sources_of=case['key'], query=WARM_UP_QUERY,
                        wall_ms=round((time.perf_counter() - started) * 1000, 2), reason=result.get('reason'),
                        llm_calls=result.get('llm_calls'), provider=provider_timing(result), counted=False)
            del self.exchanges[before:]
            if result.get('reason') in PROVIDER_FAILURES:
                raise RuntimeError('Warm-up call failed: ' + str(result.get('reason')))
            if result.get('llm_calls'):
                return info
        return None

    def run(self):
        self.verify()
        results = self.load_results()
        results.pop('aborted', None)
        rows = {row['key']: row for row in results['questions']}
        invocation = dict(started_utc=utc(), runner_sha256=sha_file(self.root / RUNNER),
                          runner_sha256_at_freeze=self.frozen['code_sha256'][RUNNER], python=sys.version.split()[0])
        invocation['warm_up'] = self.warm_up()
        results['invocations'].append(invocation)
        print('warm-up', json.dumps(invocation['warm_up'], ensure_ascii=False), flush=True)
        cases = self.frozen['cases']
        gold_fields = ('key', 'set', 'id', 'kind', 'query', 'answer_mn', 'required_values', 'any_of', 'support',
                       'why_mn', 'gold_rank', 'gold_in_candidates', 'gold_in_scoped_sources', 'gold_in_units',
                       'candidate_count', 'source_count', 'unit_count', 'candidate_sha256', 'evidence_units_sha256')
        for index, case in enumerate(cases):
            if case['key'] in rows and 'bm25_top3' in rows[case['key']].get('conditions', {}):
                continue
            row = {name: deepcopy(case.get(name)) for name in gold_fields}
            order = ('rule', 'gemma') if index % 2 == 0 else ('gemma', 'rule')
            row.update(order=list(order), conditions={})
            for name in order:
                if name == 'rule':
                    row['conditions']['rule'] = self.rule(case)
                else:
                    record, result, proposal = self.gemma(case, 'run1')
                    row['conditions']['gemma'] = record
                    row['conditions']['gemma_first'] = self.gemma_first(case, result, proposal, record)
            row['conditions']['bm25_top1'] = self.baseline(case, 1)
            row['conditions']['bm25_top3'] = self.baseline(case, 3)
            if case['key'] in rows:
                results['questions'][[r['key'] for r in results['questions']].index(case['key'])] = row
            else:
                results['questions'].append(row)
            rows[case['key']] = row
            self.save(results)
            c = row['conditions']
            print(f"run1 {index + 1}/{len(cases)} {case['key']} [{row['kind']}] "
                  + ' '.join(f"{name}={'A' if c[name]['accepted'] else 'F' if c[name].get('provider_failure') else '-'}"
                             for name in CONDITIONS)
                  + f" gemma_calls={c['gemma']['llm_calls']} rule_ms={c['rule']['wall_ms']:.0f} "
                    f"gemma_ms={c['gemma']['wall_ms']:.0f}", flush=True)
            self.check_failures(results)
        for index, case in enumerate(cases):
            row = rows[case['key']]
            if 'gemma_run2' in row['conditions'] and 'rule_run2' in row['conditions']:
                continue
            order = ('gemma', 'rule') if index % 2 == 0 else ('rule', 'gemma')
            for name in order:
                if name == 'rule':
                    row['conditions']['rule_run2'] = self.rule(case)
                else:
                    row['conditions']['gemma_run2'] = self.gemma(case, 'run2')[0]
            row['repeat'] = dict(rule=same_result(row['conditions']['rule'], row['conditions']['rule_run2']),
                                 gemma=same_result(row['conditions']['gemma'], row['conditions']['gemma_run2']))
            self.save(results)
            print(f"run2 {index + 1}/{len(cases)} {case['key']} rule={row['repeat']['rule']} "
                  f"gemma={row['repeat']['gemma']}", flush=True)
            self.check_failures(results)
        results['finished_utc'] = utc()
        self.save(results)
        return results


# ---------------------------------------------------------------- summarize

def summarize(out, root=ROOT):
    out = Path(out)
    frozen, results = read_json(out / 'frozen.json'), read_json(out / 'results.json')
    frozen_sha = sha_file(out / 'frozen.json')
    if results['frozen_sha256'] != frozen_sha:
        raise RuntimeError('results.json belongs to another frozen file.')
    rows = results['questions']
    if len(rows) != len(frozen['cases']) or any('repeat' not in row for row in rows):
        raise RuntimeError('The run is not complete; run it again to resume.')
    conditions = CONDITIONS + ('rule_run2', 'gemma_run2')
    failures = [dict(key=row['key'], condition=name, reason=item.get('own_reason'),
                     first_failure_reason=item.get('first_failure_reason'))
                for row in rows for name, item in row['conditions'].items()
                if name in ('gemma', 'gemma_run2') and item.get('provider_failure')]
    retried = [dict(key=row['key'], condition=name, first_failure_reason=item.get('first_failure_reason'),
                    final_reason=item.get('own_reason'))
               for row in rows for name, item in row['conditions'].items() if item.get('retried')]
    by_set = {}
    for name in dict.fromkeys(row['set'] for row in rows):
        by_set[name] = summarize_rows([row for row in rows if row['set'] == name], CONDITIONS)
    summary = dict(
        schema_version=1, created_utc=utc(), scope=SCOPE, frozen_sha256=frozen_sha,
        results_sha256=sha_file(out / 'results.json'), release_id=frozen['release_id'], corpus_id=frozen['corpus_id'],
        model=frozen['model']['model'], model_digest=frozen['model']['digest'],
        answer_selection=frozen['answer_selection'], code_sha256=frozen['code_sha256'],
        runner_sha256_now=sha_file(Path(root) / RUNNER),
        runner_sha256_by_invocation=[item.get('runner_sha256') for item in results.get('invocations', [])],
        warm_ups=[item.get('warm_up') for item in results.get('invocations', [])],
        questions=dict(total=len(rows), answerable=sum(row['kind'] == 'answerable' for row in rows),
                       controls=sum(row['kind'] == 'control' for row in rows), sets=frozen['answerable_sets'],
                       control_sets=frozen['control_sets'], sample_limit=frozen.get('sample_limit'),
                       kept_by_set=dict(Counter(row['set'] for row in rows if row['kind'] == 'answerable')),
                       controls_by_set=dict(Counter(row['set'] for row in rows if row['kind'] == 'control'))),
        conditions=list(conditions), strata=summarize_rows(rows, conditions), by_set=by_set,
        repeat=repeat_counts(rows), rule_vs_gemma=differences(rows, 'rule', 'gemma'),
        gemma_vs_gemma_first=differences(rows, 'gemma', 'gemma_first'),
        rule_production_equivalent=dict(
            checked=sum('production_equivalent' in row['conditions']['rule'] for row in rows),
            equivalent=sum(row['conditions']['rule'].get('production_equivalent') is True for row in rows),
            not_equivalent=[row['key'] for row in rows if row['conditions']['rule'].get('production_equivalent') is not True]),
        gemma_calls=dict(Counter(str(row['conditions']['gemma']['llm_calls']) for row in rows)),
        gemma_repair_reasons=dict(Counter(str(row['conditions']['gemma'].get('repair_reason')) for row in rows
                                          if row['conditions']['gemma'].get('repair_calls'))),
        gemma_own_answer_differs_from_common=[row['key'] for row in rows
                                              if row['conditions']['gemma'].get('own_answer_equals_common') is False],
        rule_vs_gemma_run2_count=len(differences(rows, 'rule', 'gemma_run2')),
        # Added after the run finished (summary only): which timed model calls reused a cached prompt.
        prompt_cache_assisted=[f"{row['key']} [{name}]" for row in rows for name in ('gemma', 'gemma_run2')
                               if cache_assisted(row['conditions'][name].get('provider'))],
        model_reloads=[row['key'] for row in rows for name in ('gemma', 'gemma_run2')
                       if any(call.get('load_ms', 0) > 1000 for call in row['conditions'][name].get('provider') or [])],
        provider_failures=failures, provider_retries=retried, timing_note=results.get('timing_note'),
        # Changed after the run finished (summary only, review fix): times exclude the no-unit questions.
        timing_scope=TIMING_SCOPE,
        no_unit_questions=[row['key'] for row in rows if not row.get('unit_count')],
        limits=['Assistant-written development questions, already used to develop the system; not held out.',
                'The automatic checks are literal screens; surplus and wrong content need reading (grading-items.json).',
                'Gemma is the production pipeline with at most one repair call, not the bare model.',
                'The rule has relevance guards that are not applied to Gemma (by design of the two pipelines).'])
    write_json(out / 'summary.json', summary)
    (out / 'summary.md').write_text(markdown(summary), encoding='utf-8', newline='\n')
    unit_texts = {case['key']: {unit['unit_id']: unit['text'] for unit in case['units']} for case in frozen['cases']}
    items, key = grading_items(rows, unit_texts, frozen_sha)
    write_json(out / 'grading-items.json', dict(
        schema_version=1, instructions=('Blind items: one per distinct (question, answer text). "answer" is the full '
                                        'text a selector rendered, or "" when it returned no answer. Staff mobiles '
                                        'and non-school e-mails are masked. No condition names here.'),
        frozen_sha256=frozen_sha, count=len(items), items=items))
    write_json(out / 'grading-key.private.json', dict(frozen_sha256=frozen_sha, conditions=list(GRADED), mapping=key))
    print(json.dumps(dict(questions=summary['questions']['total'], grading_items=len(items),
                          provider_failures=len(failures), rule_vs_gemma=len(summary['rule_vs_gemma']),
                          repeat={name: (block['identical_both'], block['compared'])
                                  for name, block in summary['repeat'].items()}), ensure_ascii=False), flush=True)
    return summary


def main(argv=None):
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('freeze', 'run', 'summarize'):
        p = sub.add_parser(name)
        p.add_argument('--out', type=Path, required=True)
        if name == 'freeze':
            p.add_argument('--limit', type=int, help='an evenly spaced sample, for a smoke test only')
    args = parser.parse_args(argv)
    if args.command == 'freeze':
        freeze(args.out, args.limit)
    elif args.command == 'run':
        import compare_retrieval_w07 as w07
        w07.guard_network()
        Runner(args.out).run()
    else:
        summarize(args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
