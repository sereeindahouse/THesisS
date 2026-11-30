"""Ask a running server conversations the way the chat page does (each turn carries the previous answer's context).
11/30, the user: «did you analyse all my asked questions, then create something like them and test it?» — the bank
data/eval/user-style-chats-20261130.txt (local) holds the user's own chat questions and ~60 made like them.
After a change to the answer code: run it on the chat copy, read every reply, compare with the previous run.
    python tools/run_user_style_chats.py 8780 data/eval/user-style-chats-20261130.txt
Usage: chat_turns.py <port> <file>; a blank line starts a new conversation. Prints reason, seconds, answer."""
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
port, path = sys.argv[1], sys.argv[2]


def post(url, body):
    request = urllib.request.Request(url, data=json.dumps(body).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.loads(response.read().decode('utf-8'))


for block in Path(path).read_text(encoding='utf-8').split('\n\n'):
    prior = None
    pass
    for query in [line.strip() for line in block.splitlines() if line.strip()]:
        body = {'query': query}
        if prior:
            context = (prior.get('context_query') or ((prior.get('question_plan') or {}).get('followup') or {}).get('rewritten')
                       or prior.get('query') or '')
            if context.strip():
                body['context_query'] = context[:300]
        started = time.perf_counter()
        made = post(f'http://127.0.0.1:{port}/api/route', body)
        seconds = time.perf_counter() - started
        parts = made.get('parts') or [made]
        print(f'## {query}   [{seconds:.1f} s]  context={body.get("context_query")!r}')
        for part in parts:
            print('   ', part.get('reason_code'), part.get('answer_faq_id'), '|',
                  ' / '.join((part.get('answer') or part.get('message') or
                              ((part.get('clarification') or {}).get('question')) or '').split('\n'))[:400])
        prior = made
    print()
