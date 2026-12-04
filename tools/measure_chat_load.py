"""How many visitors can ask a running chat server at once (2026-12-04, the user: «what about the server load?»).

Sends the same small set of typed questions from N threads at the same time and reports, per N, the median and
slowest reply time, replies per second and failures. Typed questions only: no audio, nothing new leaves the
computer beyond what the server itself does for a question. One computer, one run: a development measurement.

    .venv/Scripts/python.exe tools/measure_chat_load.py 8780 [--rounds 40] [--levels 1,5,10,20]
"""
import argparse
import json
import statistics
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

QUESTIONS = ['Сургалтын алба хаана байдаг вэ?', '409 тоот хаана байдаг вэ?', 'КУ-2 ангийн хуваарь', 'Сургалтын төлбөр хэд вэ?',
             'Хэдэн тэнхимтэй вэ', 'Номын сан хаана байдаг вэ?']


def ask(port, query):
    request = urllib.request.Request(f'http://127.0.0.1:{port}/api/route', data=json.dumps({'query': query}).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            made = json.loads(response.read().decode('utf-8'))
        return time.perf_counter() - started, bool(made.get('answer') or made.get('message'))
    except Exception:
        return time.perf_counter() - started, False


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('port')
    parser.add_argument('--rounds', type=int, default=40, help='questions per level')
    parser.add_argument('--levels', default='1,5,10,20')
    args = parser.parse_args()
    for query in QUESTIONS:                       # once each first, so every level starts from the same warm state
        ask(args.port, query)
    report = []
    for level in [int(value) for value in args.levels.split(',')]:
        queries = [QUESTIONS[index % len(QUESTIONS)] for index in range(args.rounds)]
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=level) as pool:
            results = list(pool.map(lambda query: ask(args.port, query), queries))
        wall = time.perf_counter() - started
        seconds = sorted(result[0] for result in results)
        row = dict(at_once=level, questions=len(results), failed=sum(not result[1] for result in results),
                   median_s=round(statistics.median(seconds), 2), slowest_s=round(seconds[-1], 2),
                   p90_s=round(seconds[int(len(seconds) * 0.9) - 1], 2), per_second=round(len(results) / wall, 2))
        report.append(row)
        print(row)
    print(json.dumps(report))


if __name__ == '__main__':
    main()
