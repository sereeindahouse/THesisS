"""Measure the released Whisper small once more, with the library's ordinary decoding (offline; sends nothing).

The 2026-12-09 fact check of the thesis (papers/76, Stage 2.5) found that the 10/07 pilot
(results/pilot-small-int8-t0-20261007: temperature 0 only, no fallback, 4-8 s of trailing silence) produced
no Cyrillic at all — every output is one repeated non-Mongolian symbol until the token limit — so Table 4.3
may describe a stuck decoder rather than the model. The user chose «1а» (re-measure). This tool:

  * reads the same 13 confirmed development recordings (sha256 checked against the manifest);
  * loads the same released model (models/faster-whisper-small, Systran revision, int8 on CPU) once;
  * decodes with faster-whisper's default settings (beam 5, temperature fallback 0.0-1.0, compression-ratio
    and log-prob checks, previous-text conditioning), language «mn»;
  * arm «default_clean»: the same trimmed/levelled audio Gemini 3.5 Transcribe received (audio_preprocess.clean_wav);
    arm «default_raw»: the original recording, to see what the fallback alone changes.

Measurement only: Whisper is not put back into the system (rule of 11/30). Raw text stays under runtime/;
score offline with tools/score_stt_runs.py --whisper-rerun <folder>/results.jsonl.

    .venv-modeltools/Scripts/python.exe -X utf8 tools/rerun_whisper_small.py
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio_preprocess import clean_wav  # noqa: E402
from tools.compare_stt_candidate import capture_manifest  # noqa: E402

MANIFEST = 'runtime/stt-candidate-20261029/manifest.json'
MODEL_DIR = ROOT / 'models' / 'faster-whisper-small'
MODEL_SHA256 = '3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671'  # same file as the 10/07 pilot
ARMS = ('default_clean', 'default_raw')


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', type=Path, default=ROOT / 'runtime/stt-whisper-rerun-20261209')
    parser.add_argument('--arms', default=','.join(ARMS), help='Comma-separated arms to run (default: both).')
    args = parser.parse_args()
    arms = [arm for arm in args.arms.split(',') if arm]
    if not arms or any(arm not in ARMS for arm in arms):
        sys.exit('--arms: ' + ', '.join(ARMS))
    if args.output.exists():
        sys.exit(f'{args.output} байна; өмнөх raw-ийг дарахгүй.')
    model_sha = sha256_file(MODEL_DIR / 'model.bin')
    if model_sha != MODEL_SHA256:
        sys.exit('models/faster-whisper-small/model.bin 10/07-ны файлтай таарахгүй байна.')
    captured = capture_manifest(MANIFEST, root=ROOT)
    manifest = json.loads((ROOT / MANIFEST).read_text(encoding='utf-8'))
    ids = [row['id'] for row in manifest['human_rows'] if row.get('reference_status') == 'eligible_speaker_confirmed']

    import faster_whisper
    import ctranslate2
    from faster_whisper import WhisperModel

    started = time.perf_counter()
    model = WhisperModel(str(MODEL_DIR), device='cpu', compute_type='int8')
    load_seconds = time.perf_counter() - started
    args.output.mkdir(parents=True)
    run = dict(model='Systran/faster-whisper-small', model_source='models/faster-whisper-small',
               verified_model_sha256=model_sha, device='cpu', compute_type='int8',
               decoding=dict(language='mn', task='transcribe', note='faster-whisper defaults: beam_size 5, '
                             'temperature fallback (0.0, 0.2, 0.4, 0.6, 0.8, 1.0), compression_ratio_threshold 2.4, '
                             'log_prob_threshold -1.0, no_speech_threshold 0.6, condition_on_previous_text True, '
                             'vad_filter False'),
               arms_run=arms, arms=dict(default_clean='audio_preprocess.clean_wav — the same input Gemini 3.5 Transcribe got on 12/04',
                         default_raw='original recording'),
               versions={'faster-whisper': faster_whisper.__version__, 'ctranslate2': ctranslate2.__version__},
               manifest_sha256=captured['manifest_sha256'], ids=ids, model_load_seconds=round(load_seconds, 3),
               created_utc=datetime.now(timezone.utc).isoformat(),
               scope='Нэг хэлэгчийн хөгжүүлэлтийн бичлэг; ерөнхий нарийвчлал биш. Зөвхөн хэмжилт — системд оруулаагүй.')
    out = (args.output / 'results.jsonl').open('w', encoding='utf-8')
    for identity in ids:
        original = captured['audio_bytes'][identity]
        cleaned, report = clean_wav(original)
        for arm in arms:
            audio = cleaned if arm == 'default_clean' else original
            began = time.perf_counter()
            segments, info = model.transcribe(io.BytesIO(audio), language='mn', task='transcribe')
            segments = list(segments)
            seconds = time.perf_counter() - began
            text = ''.join(segment.text for segment in segments).strip()
            record = dict(id=identity, arm=arm, audio_sha256=hashlib.sha256(audio).hexdigest(),
                          cleanup=report if arm == 'default_clean' else None, text=text,
                          segments=[dict(start=round(s.start, 2), end=round(s.end, 2), temperature=s.temperature,
                                         avg_logprob=round(s.avg_logprob, 4), compression_ratio=round(s.compression_ratio, 3),
                                         no_speech_prob=round(s.no_speech_prob, 4)) for s in segments],
                          duration=round(info.duration, 3), elapsed_seconds=round(seconds, 3))
            out.write(json.dumps(record, ensure_ascii=False) + '\n')
            out.flush()
            cyrillic = sum(1 for ch in text if 'Ѐ' <= ch <= 'ӿ')
            print(f'{identity} {arm}: {seconds:.2f} s, {len(text)} тэмдэгт, кирилл {cyrillic}')
    out.close()
    run['finished_utc'] = datetime.now(timezone.utc).isoformat()
    (args.output / 'run.json').write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
