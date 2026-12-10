"""Open the public copy to the internet through a free temporary tunnel (localhost.run), run by the user.

2026-12-10. The user asked for the assistant to be reachable on the internet now. A permanent site needs the
school's subdomain and a server (docs/deploy/README.mn.md); until then this gives a temporary https link that
works only while this computer and this window stay on. Run it yourself, in your own terminal:

    cd C:/Users/sekba/Downloads/nmct-thesis-start/nmct-thesis-start
    .venv-modeltools/Scripts/python.exe -X utf8 tools/public_link.py

What it does: (1) opens an SSH reverse tunnel (Windows' own ssh.exe, no install, no account) to localhost.run,
(2) reads the https address it gets, (3) writes that address into the public copy's config/public-site.json
(hosts, origins), (4) starts the public copy (../../shmtk-assistant-public, built with
tools/build_chat_clone.py --public: text questions only, no microphone, no «Сонсох», no key setup, no data
sets, no teacher pictures, no question log) on 127.0.0.1:PORT, (5) prints the
link. Ctrl+C stops both. The free address changes each time; give people the new link.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT.parent.parent / 'shmtk-assistant-public'
PYTHON = ROOT / '.venv-modeltools/Scripts/python.exe'
SSH = Path('C:/Windows/System32/OpenSSH/ssh.exe')
LINK = re.compile(r'https://[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:lhr\.life|localhost\.run)\b')


def set_hosts(config_path, link):
    """Allow only the tunnel's own host name (the server keeps refusing any other Host header)."""
    site = json.loads(config_path.read_text(encoding='utf-8'))
    if site.get('enabled') is not True or site.get('voice') or site.get('listen') or site.get('dataset_tab'):
        raise SystemExit('config/public-site.json is not the public text-only profile; rebuild with --public.')
    host = link.split('://', 1)[1]
    site['hosts'], site['origins'] = [host], [link]
    config_path.write_text(json.dumps(site, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--port', type=int, default=8791)
    args = parser.parse_args()
    config_path = PUBLIC / 'config/public-site.json'
    if not config_path.exists():
        raise SystemExit(f'{PUBLIC} not built: run tools/build_chat_clone.py --public first.')
    tunnel = subprocess.Popen(
        [str(SSH), '-T', '-o', 'StrictHostKeyChecking=accept-new', '-o', 'ServerAliveInterval=30',
         '-o', 'ExitOnForwardFailure=yes', '-R', f'80:127.0.0.1:{args.port}', 'nokey@localhost.run'],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        text=True, encoding='utf-8', errors='replace')
    link, started = None, time.time()
    while link is None and time.time() - started < 60:
        line = tunnel.stdout.readline()
        if not line and tunnel.poll() is not None:
            raise SystemExit('Tunnel closed before giving an address (no internet, or localhost.run is down).')
        found = LINK.findall(line)
        link = next((item for item in found if 'admin.localhost.run' not in item), None)
    if link is None:
        tunnel.terminate()
        raise SystemExit('No address from localhost.run within 60 s.')
    set_hosts(config_path, link)
    server = subprocess.Popen([str(PYTHON), '-X', 'utf8', 'chat_server.py', '--port', str(args.port)], cwd=PUBLIC)
    print(f'\nНийтийн холбоос: {link}\n(Энэ цонх, компьютер асаалттай үед л ажиллана. Зогсоох: Ctrl+C)\n', flush=True)
    try:
        while tunnel.poll() is None and server.poll() is None:
            line = tunnel.stdout.readline()
            if line and LINK.search(line) and link not in line:
                print('Tunnel address changed; restart this script for a new link.', flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        for process in (server, tunnel):
            if process.poll() is None:
                process.terminate()
        print('Зогсоосон.', flush=True)


if __name__ == '__main__':
    sys.exit(main())
