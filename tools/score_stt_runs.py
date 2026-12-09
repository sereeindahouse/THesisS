"""Score saved speech-recognition outputs of the same recordings with one rule (offline; sends nothing).

The user, 2026-12-04: the slide's «Whisper 38 %» hid two things. (1) The model as OpenAI released it was measured
here on 10/07 and got more than every word wrong; 38 % is the model after someone's extra Mongolian training
(Cafet/whisper-small-mongolian). (2) The 10/30 score counted Gemini's «2026» against the spoken «хоёр мянга хорин
зургаа» as errors. This tool scores every saved run two ways on the clips all chosen runs share:
  strict  — score.py as before (case, punctuation; numbers as written);
  numbers — the same after both the reference and the output have their spoken numbers written as digits
            (stt_text_normalization, vocabulary correction off), so only the way a number is written is forgiven.
Prints aggregates and per-clip error counts; transcripts stay in runtime/.

    .venv/Scripts/python.exe tools/score_stt_runs.py [--out runtime/stt-gemini-rerun-20261204/scores.json]
    .venv/Scripts/python.exe tools/score_stt_runs.py --whisper-rerun runtime/stt-whisper-rerun-20261209/results.jsonl --out runtime/stt-whisper-rerun-20261209/scores.json
      (12/09: the released Whisper small once more with ordinary decoding, on the audio Gemini got)
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from score import score  # noqa: E402
from stt_text_normalization import Normalizer  # noqa: E402

DIGITS = Normalizer(enabled=True, normalize_vocabulary=False)
MANIFEST = 'runtime/stt-candidate-20261029/manifest.json'


def jsonl(path):
    return [json.loads(line) for line in (ROOT / path).read_text(encoding='utf-8').splitlines() if line.strip()]


def pilot(folder, ids):
    texts = {}
    for identity in ids:
        path = ROOT / folder / f'{identity}.json'
        if path.exists():
            texts[identity] = json.loads(path.read_text(encoding='utf-8')).get('text') or ''
    return texts


def paired_1030(arm):
    texts = {}
    for run in ('paired-first-free', 'paired-remaining-free', 'paired-last-free'):
        for record in jsonl(f'runtime/stt-candidate-20261030/{run}/results.jsonl'):
            side = record.get(arm) or {}
            if record.get('kind') == 'human_speech' and isinstance(side.get('text'), str) and not side.get('error'):
                texts[record['id']] = side['text']
    return texts


def arm_of(path, arm):
    return {r['id']: r['text'] for r in jsonl(path) if r.get('arm') == arm and isinstance(r.get('text'), str)}


def digits(text):
    return DIGITS.normalize(text)['normalized_search_text']


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rerun', default='runtime/stt-gemini-rerun-20261204/results.jsonl')
    parser.add_argument('--out', default='runtime/stt-gemini-rerun-20261204/scores.json')
    parser.add_argument('--whisper-rerun', default='', help='results.jsonl of tools/rerun_whisper_small.py (arm default_clean) to add as a run.')
    args = parser.parse_args()
    rows = [row for row in json.loads((ROOT / MANIFEST).read_text(encoding='utf-8'))['human_rows']
            if row.get('reference_status') == 'eligible_speaker_confirmed']
    references = {row['id']: row['reference'] for row in rows}
    ids = list(references)
    runs = {
        'whisper_small_released_20261007': pilot('results/pilot-small-int8-t0-20261007', ids),
        'whisper_small_mongolian_cafet_20261030': paired_1030('baseline'),
        'gemini_transcribe_20261030': paired_1030('candidate'),
        'gemini_transcribe_v2_clean_20261104': arm_of('runtime/stt-gemini-v2-20261104/results.jsonl', 'vocabulary_v2_clean'),
        'gemini_transcribe_v2_clean_20261204': arm_of(args.rerun, 'vocabulary_v2_clean'),
    }
    if args.whisper_rerun:
        runs['whisper_small_released_default_20261209'] = arm_of(args.whisper_rerun, 'default_clean')
    cohorts = {'all_runs': [i for i in ids if all(i in texts for texts in runs.values())],
               'without_1104': [i for i in ids if all(i in texts for name, texts in runs.items() if '1104' not in name)]}
    report = dict(references=len(ids), available={name: sorted(texts) for name, texts in runs.items()}, cohorts={})
    for cohort, shared in cohorts.items():
        report['cohorts'][cohort] = dict(ids=shared, runs={})
        print(f'\n== {cohort}: {len(shared)} recordings {shared}')
        for name, texts in runs.items():
            if not all(i in texts for i in shared):
                continue
            strict = score([dict(id=i, reference=references[i], hypothesis=texts[i]) for i in shared])
            fair = score([dict(id=i, reference=digits(references[i]), hypothesis=digits(texts[i])) for i in shared])
            report['cohorts'][cohort]['runs'][name] = dict(strict=strict, numbers_as_digits=fair)
            print(f"{name:42} strict WER {strict['word_edit_errors']:3}/{strict['reference_words']} = "
                  f"{strict['corpus_wer']:.1%}  CER {strict['corpus_cer']:.1%} | numbers as digits WER "
                  f"{fair['word_edit_errors']:3}/{fair['reference_words']} = {fair['corpus_wer']:.1%}  CER {fair['corpus_cer']:.1%}")
    (ROOT / args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('\nsaved', args.out)


if __name__ == '__main__':
    main()
