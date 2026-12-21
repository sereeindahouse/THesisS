"""Counts from the visitors' question log — never a question's words (2026-12-09).

Implements reports/Асуулт хадгалах судалгаа 2026-12-08.md 3.7 «Унших команд ба хандалтын бүртгэл»: AI tools and
reports see only this output (counts by day, hour, weekday, outcome, answer kind, input, sensitive-topic weeks),
never the SQLite file or the B2 review text. Every run appends who, when, why and how many rows to access.jsonl
beside the log (a note, not a protection, on a one-user laptop). `--purge` runs the daily deletion (3.6) — the
Windows Task Scheduler job calls it so old rows go even when the server is off.

    .venv/Scripts/python.exe -X utf8 tools/question_log_report.py
    .venv/Scripts/python.exe -X utf8 tools/question_log_report.py --purge --purpose "өдөр бүрийн устгал"
"""
import argparse
from datetime import datetime, timezone
import getpass
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from answer_feedback import AnswerFeedback  # noqa: E402
from question_log import ULAANBAATAR, QuestionLog  # noqa: E402

SECTIONS = (('day', 'Өдрөөр'), ('weekday', 'Гарагаар (1 = Даваа)'), ('hour', 'Цагаар (Улаанбаатар)'),
            ('outcome', 'Хариултын үр дүнгээр'), ('answer_kind', 'Хариултын төрлөөр'), ('input', 'Оруулсан аргаар'))


def _access(log, purpose, action, rows, now):
    """One line per run (3.7); skipped when the log is gone (after delete_by nothing is kept)."""
    if not log.path.is_file():
        return
    line = dict(time=now.astimezone(ULAANBAATAR).strftime('%Y-%m-%dT%H:%M'), who=getpass.getuser(), action=action,
                purpose=purpose, rows=rows)
    with open(log.path.parent / 'access.jsonl', 'a', encoding='utf-8') as file:
        file.write(json.dumps(line, ensure_ascii=False) + '\n')


VERDICTS = {'helpful': 'Тус болсон', 'not_helpful': 'Тус болоогүй'}
REASONS = {'': '', 'wrong': ' — буруу', 'incomplete': ' — дутуу', 'other': ' — асуусан зүйл биш'}


def _feedback(root, out):
    """2026-12-21 (board U1214-2, U1214-3): the «Тус болсон уу?» counts by week; they hold no text."""
    try:
        rating = AnswerFeedback.for_report(root)
    except (OSError, ValueError):
        rating = None
    rows = rating.counts() if rating is not None else []
    if not rows:
        print('\n«Тус болсон уу?» үнэлгээ: алга.', file=out)
        return
    print('\n«Тус болсон уу?» үнэлгээ, долоо хоногоор (асуулт, хариултын текстгүй):', file=out)
    totals = {}
    for row in rows:
        key = (row['week'], VERDICTS.get(row['verdict'], row['verdict']) + REASONS.get(row['reason'], ' — ' + row['reason']))
        totals[key] = totals.get(key, 0) + row['n']
    for (week, label), n in sorted(totals.items()):
        print(f'  {week} {label}: {n}', file=out)


def main(argv=None, out=None, now=None):
    out = out or sys.stdout
    parser = argparse.ArgumentParser(description='Асуултын бүртгэлийн нэгтгэсэн тоо (асуултын текстгүй).')
    parser.add_argument('--root', default=str(ROOT), help='төслийн хавтас (config/question-log.json)')
    parser.add_argument('--purge', action='store_true', help='хугацаа нь дууссан мөрийг устгана')
    parser.add_argument('--purpose', default='нэгтгэсэн тоо', help='яагаад уншиж байгаа (access.jsonl-д)')
    args = parser.parse_args(argv)
    clock = now or (lambda: datetime.now(timezone.utc))
    log = QuestionLog.for_report(args.root, now=clock)     # opening past delete_by already deletes the file
    if log is None:
        print('Бүртгэлийн файл алга (унтраалттай, эсвэл устгагдсан).', file=out)
        _feedback(args.root, out)
        return 0
    if args.purge and log.path.is_file():
        removed = log.purge()
        print(f'Устгасан мөр: {removed}', file=out)
        _access(log, args.purpose, 'purge', removed, clock())
    if not log.path.is_file():
        print('Устгах огноо өнгөрсөн тул бүртгэлийг бүхэлд нь устгалаа.', file=out)
        return 0
    total = sum(n for _, n in log.counts('outcome'))
    print(f'Нийт асуулт (эмзэг сэдэвгүй): {total}', file=out)
    for column, title in SECTIONS:
        print(f'\n{title}:', file=out)
        for value, n in log.counts(column):
            print(f'  {"—" if value is None else value}: {n}', file=out)
    topics = log.topic_counts()
    print('\nЭмзэг сэдэв, долоо хоногоор (мөр хадгалаагүй):', file=out)
    for row in topics:
        print(f'  {row["week"]} {row["topic"]} {row["outcome"]}: {row["n"]}', file=out)
    opt_outs = log.opt_out_counts()
    if opt_outs:
        print('\n«Хадгалуулахгүй» сонгосон, өдрөөр:', file=out)
        for row in opt_outs:
            print(f'  {row["day"]}: {row["n"]}', file=out)
    # B2 text is read only in the manual review, never here: only how many rows wait.
    print(f'\nХяналт хүлээж буй мөр (текстийг энд харуулахгүй): {log.review_count()}', file=out)
    _feedback(args.root, out)
    _access(log, args.purpose, 'report', total, clock())
    return 0


if __name__ == '__main__':
    sys.exit(main())
