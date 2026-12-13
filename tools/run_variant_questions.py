"""Ask a running server reworded variants of known questions and save every full reply (2026-12-13).

The training office's 30 questions were used to prepare answers, so asking them in the office's own words
says little. This asks the same things the way other people would type them (other words, spoken style,
short with typos, Latin letters). Nothing is scored here: replies are saved for reading and grading.

    .venv/Scripts/python.exe tools/run_variant_questions.py 8780 <label> <variants.json>

variants.json: {"variants": [{"vid": "T01-0-latin", "base_id": "T01", "turn": 0, "style": "latin", "query": "..."}]}
Output: runtime/eval/variants-<label>.json (local only).
"""
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from run_office_questions import record  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')


def main():
    port, label, path = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    variants = json.loads(path.read_text(encoding='utf-8'))['variants']
    out = ROOT / 'runtime/eval' / f'variants-{label}.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for index, variant in enumerate(variants, 1):
        try:
            row = record(port, variant['query'])[1]
        except Exception as error:  # a failed request is a result too: keep going and show it
            row = dict(query=variant['query'], context=None, seconds=None, reason=['request_failed'],
                       faq=[None], route=None, answer='', referral=None, error=f'{type(error).__name__}: {error}')
        rows.append(dict(variant, **row))
        if index % 10 == 0 or index == len(variants):
            print(index, '/', len(variants), flush=True)
            out.write_text(json.dumps(dict(label=label, rows=rows), ensure_ascii=False, indent=1) + '\n',
                           encoding='utf-8')
    seconds = [row['seconds'] for row in rows if row['seconds'] is not None]
    if seconds:
        print('median s', statistics.median(seconds), 'max s', max(seconds),
              'over 2 s', sum(1 for value in seconds if value > 2), 'of', len(seconds))
    print('saved', out)


if __name__ == '__main__':
    main()
