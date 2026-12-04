"""Send the confirmed development recordings to Gemini 3.5 Transcribe once more, the way the chat sends them now.

The user, 2026-12-04: «try Gemini again» — the 10/30 comparison (Gemini 40.3 % word errors) was made before the
school word list (v2) and the audio clean-up were switched on (11/04), and it counted «2026» against a spoken year.
One arm only: the current setting (config/stt-vocabulary.json + audio_preprocess.clean_wav). One call per recording
(13), no automatic retry, the first HTTP 429 stops the run, free-tier key. A recording that got a passing service
error (HTTP 503 on 12/04: q03, q08) is sent once more only by name with --retry-ids; the new record is appended and
run.json lists it (the scorer takes a recording's last text). Raw output stays under runtime/; transcripts and the
key are never printed. Score offline with tools/score_stt_runs.py.

    .venv/Scripts/python.exe tools/rerun_gemini_stt.py --dry-run
    .venv/Scripts/python.exe tools/rerun_gemini_stt.py --output runtime/stt-gemini-rerun-20261204
    .venv/Scripts/python.exe tools/rerun_gemini_stt.py --retry-ids q03,q08
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio_preprocess import clean_wav  # noqa: E402
from tools.compare_stt_candidate import (  # noqa: E402
    MODEL, CandidateError, GeminiTransport, capture_manifest, validate_vocabulary)

MANIFEST = 'runtime/stt-candidate-20261029/manifest.json'
VOCABULARY = 'config/stt-vocabulary.json'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'runtime/stt-gemini-rerun-20261204')
    parser.add_argument('--dry-run', action='store_true', help='Validate inputs; send nothing.')
    parser.add_argument('--pause', type=float, default=5.0, help='Seconds between calls (free-tier rate).')
    parser.add_argument('--retry-ids', default='', help='Comma-separated recordings of an existing run to send once more.')
    args = parser.parse_args()
    retry = [identity for identity in args.retry_ids.split(',') if identity]
    captured = capture_manifest(MANIFEST, root=ROOT)
    manifest = json.loads((ROOT / MANIFEST).read_text(encoding='utf-8'))
    ids = [row['id'] for row in manifest['human_rows'] if row.get('reference_status') == 'eligible_speaker_confirmed']
    terms = validate_vocabulary(json.loads((ROOT / VOCABULARY).read_text(encoding='utf-8'))['terms'])
    plan = dict(model=MODEL, clips=len(ids), ids=ids, arm='vocabulary_v2_clean', max_calls=len(ids),
                manifest_sha256=captured['manifest_sha256'], vocabulary_terms=len(terms))
    if args.dry_run:
        print(json.dumps(dict(plan, dry_run=True), ensure_ascii=False))
        return
    if retry:
        saved_rows = [json.loads(line) for line in (args.output / 'results.jsonl').read_text(encoding='utf-8').splitlines()]
        last = {row['id']: row for row in saved_rows}
        unknown = [identity for identity in retry if identity not in ids or 'error' not in last.get(identity, {})]
        if unknown:
            sys.exit('Зөвхөн алдаа авсан бичлэгийг дахин илгээнэ: ' + ', '.join(unknown))
        ids = retry
    elif args.output.exists():
        sys.exit(f'{args.output} байна; өмнөх raw-ийг дарахгүй.')
    from gemini_credentials import WindowsCredentialStore
    saved = WindowsCredentialStore(ROOT / 'runtime/gemini-credentials.dpapi').load()
    if not saved:
        sys.exit('Хадгалсан Gemini түлхүүр алга.')
    args.output.mkdir(parents=True, exist_ok=bool(retry))
    results, stopped = [], None
    with (args.output / 'results.jsonl').open('a', encoding='utf-8') as handle:
        for identity in ids:
            if stopped:
                break
            if args.pause and results:
                time.sleep(args.pause)
            audio, report = clean_wav(captured['audio_bytes'][identity])
            record = dict(id=identity, arm=plan['arm'], audio_sha256=hashlib.sha256(audio).hexdigest(), cleanup=report)
            if retry:
                record['second_attempt'] = True
            started = time.perf_counter()
            try:
                result = GeminiTransport(saved['api_key'], vocabulary=terms).transcribe(
                    audio, display_name=f'clip-{identity}-rerun')
                record.update(text=result['text'], model=result.get('model'), usage=result.get('usage'))
            except CandidateError as error:
                record.update(error=error.code, partial=bool(error.partial_result))
                if error.code == 'http_429':
                    stopped = 'http_429'
            record['elapsed_seconds'] = round(time.perf_counter() - started, 3)
            results.append(record)
            handle.write(json.dumps(record, ensure_ascii=False) + '\n')
            handle.flush()
    summary = dict(plan, created_utc=datetime.now(timezone.utc).isoformat(), calls=len(results),
                   errors=sum('error' in r for r in results), stopped=stopped, automatic_retry=False,
                   scope='Нэг хэлэгчийн хөгжүүлэлтийн бичлэг; ерөнхий нарийвчлал биш.')
    if retry:
        first = json.loads((args.output / 'run.json').read_text(encoding='utf-8'))
        first.setdefault('second_attempts', []).append(dict(ids=retry, calls=len(results), created_utc=summary['created_utc'],
                                                            errors=summary['errors']))
        summary = first
    (args.output / 'run.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ('calls', 'errors', 'stopped')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
