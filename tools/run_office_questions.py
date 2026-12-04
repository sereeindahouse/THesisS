"""Ask a running server the questions the training office gave (2026-12-04) and save every full reply for reading.

Each question row is one conversation: a later turn carries the previous answer's context the way the chat page
does. Every turn is also asked alone (no context), because people ask these as first questions too. Nothing is
scored here: the office's sample answer is saved beside the reply and a person reads the two.

    .venv/Scripts/python.exe tools/run_office_questions.py 8780 <label> [questions.json]
Output: runtime/eval/office30-<label>.json and .md (local only).
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding='utf-8')


def post(port, body):
    request = urllib.request.Request(f'http://127.0.0.1:{port}/api/route', data=json.dumps(body).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read().decode('utf-8'))


def shown(made):
    """What the asker reads: every part's answer, or message, or the clarifying question."""
    texts = []
    for part in made.get('parts') or [made]:
        texts.append(part.get('answer') or part.get('message')
                     or ((part.get('clarification') or {}).get('question')) or '')
    return '\n---\n'.join(text for text in texts if text)


def record(port, query, context=None):
    body = {'query': query}
    if context:
        body['context_query'] = context[:300]
    started = time.perf_counter()
    made = post(port, body)
    seconds = round(time.perf_counter() - started, 2)
    parts = made.get('parts') or [made]
    referral = made.get('referral')
    return made, dict(query=query, context=context, seconds=seconds,
                      reason=[part.get('reason_code') for part in parts],
                      faq=[part.get('answer_faq_id') for part in parts],
                      route=made.get('route'), answer=shown(made), referral=referral)


def main():
    port, label = sys.argv[1], sys.argv[2]
    path = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / 'data/eval/training-office-30-20261204.json'
    rows = []
    for question in json.loads(path.read_text(encoding='utf-8'))['questions']:
        prior, turns, alone = None, [], []
        for index, query in enumerate(question['turns']):
            context = None
            if prior:
                context = (prior.get('context_query')
                           or ((prior.get('question_plan') or {}).get('followup') or {}).get('rewritten')
                           or prior.get('query') or '').strip() or None
            prior, row = record(port, query, context)
            turns.append(row)
            if index:
                alone.append(record(port, query)[1])
        rows.append(dict(id=question['id'], office_answer=question.get('office_answer', ''), turns=turns, alone=alone))
        print(question['id'], [turn['seconds'] for turn in turns])
    out = ROOT / 'runtime/eval' / f'office30-{label}.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(label=label, rows=rows), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    lines = []
    for row in rows:
        lines.append(f"## {row['id']} — алба: {row['office_answer'] or '(жишээ хариулт бичээгүй)'}")
        for kind, items in (('яриа', row['turns']), ('дангаар', row['alone'])):
            for item in items:
                lines.append(f"\n**[{kind}] {item['query']}**  ({item['seconds']} с; {item['reason']}; {item['faq']})\n")
                lines.append(item['answer'] or '(хоосон)')
        lines.append('')
    out.with_suffix('.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('saved', out)


if __name__ == '__main__':
    main()
