"""Build the chat-only copy of the assistant in a folder of its own.

The copy holds what the chat needs and nothing else: chat_server.py, the page (web/index.html), the
Python modules chat_server imports, their settings, the two content databases as now published, the
school's tables, the teacher pictures taken from the school website, and the retrieval model. Run it
again after any change; only files that differ are copied, and files an earlier build put there and
this one no longer needs are removed.

    .venv/Scripts/python.exe tools/build_chat_clone.py                 # -> ../../shmtk-assistant
    .venv/Scripts/python.exe tools/build_chat_clone.py --target D:/x   # another folder
    .venv/Scripts/python.exe tools/build_chat_clone.py --dry-run       # list, copy nothing
    .venv/Scripts/python.exe tools/build_chat_clone.py --public        # -> ../../shmtk-assistant-public

Nothing is sent anywhere. The speech-service key stays an encrypted file readable only by this Windows
user; it is copied only when the copy has none (--no-key leaves it out).

--public (2026-12-09, reports/Вэбсайт болгох судалгаа 2026-12-08.md 3.4-1, criterion 0.4): the copy for the
school's web server, stage 1 (text only). Only an explicit list of files is copied; no key file, no teacher
pictures, no development-only extra file. config/public-site.json is written switched on with voice, listening,
teacher pictures and the data tab off and the host/origin lists empty for the school to fill. Every module that
can call outside the server is listed in outbound-modules.json. If a forbidden file is planned or already sits
in the target folder, the build stops with an error and a non-zero exit.
"""
import argparse
import ast
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ENTRY = 'chat_server'
# The chat reads the published databases directly, so the release tooling is not part of the copy.
EXCLUDED_MODULES = frozenset({'content_release'})
CONFIG = ('answer-feedback.json', 'answer-selection.json', 'content-use.json', 'faq-intents.json', 'knowledge-domains.json',
          'knowledge-topics.json', 'question-log.json', 'question-planner.json', 'reception-tables.json', 'referral.json',
          'retrieval-morphology.json', 'stt-audio-cleanup.json', 'stt-development.json',
          'school-rules.json', 'stt-text-normalization.json', 'stt-vocabulary.json',
          'model-catalog/intfloat--multilingual-e5-small.json')
# runtime/website-sections.json: the saved pages cut into sections (website_sections.py); main() cuts it again
# for the release being copied before the files are listed.
OPTIONAL_FILES = ('data/stt-model-choice.json', 'requirements.txt', 'requirements-modeltools.txt',
                  'runtime/website-sections.json')
TREES = ('models/multilingual-e5-small', 'runtime/quality-media-20261021/teacher-media')
KEY_FILE = 'runtime/gemini-credentials.dpapi'
KEY_PATTERN = '*-credentials.dpapi'     # every saved service key (Windows-protected), never a .previous one
MANIFEST = '.build-files.json'
# 2026-12-09 (website report 3.4-1, 3.4-8): the page script moved out of index.html, the public-site switch and
# the daily voice limits. New files, so a source without them still builds; copied when present.
# tools/question_log_report.py (2026-12-09, question log report 3.6, 3.7): the counts and the daily --purge job
# must run where the log lives.
NEW_FILES = ('web/app.js', 'web/logo.png', 'tools/question_log_report.py')
# question-reader.json (2026-12-27): which language model may read a question; a public copy never gets it, so nothing is sent.
NEW_CONFIG = ('public-site.json', 'voice-limits.json', 'question-reader.json')
# 2026-12-24 (board A1217-7): the staff page, in the local copy only. What staff publish (runtime/admin) belongs to the
# copy where it was written: no build carries or removes it.
STAFF_FILES = ('web/admin.html', 'web/admin.js')

# 2026-12-09, public profile (website report 3.4-1, criterion 0.4). The optional files a public copy may hold;
# every other optional file is development-only and is forbidden there, with its module.
PUBLIC_OPTIONAL_FILES = ('data/stt-model-choice.json', 'requirements.txt', 'requirements-modeltools.txt',
                         'runtime/website-sections.json')
PRIVATE_FILES = tuple(name for name in OPTIONAL_FILES if name not in PUBLIC_OPTIONAL_FILES)
PRIVATE_MODULES = frozenset(name[:-3] for name in PRIVATE_FILES if name.endswith('.py') and '/' not in name)
TEACHER_MEDIA_TREE = 'runtime/quality-media-20261021/teacher-media'
# Teacher pictures (3.4-7) and the development machine's question log (question report 3.6) never go public.
PRIVATE_PREFIXES = (TEACHER_MEDIA_TREE + '/', 'runtime/question-log/', 'runtime/admin/')
KEY_MARK = '-credentials.dpapi'          # also catches «.previous» copies of a key
PUBLIC_TARGET_NAME = 'shmtk-assistant-public'
PUBLIC_SITE_DEFAULTS = {'enabled': False, 'hosts': [], 'origins': [], 'voice': False, 'listen': False,
                        'teacher_media': False, 'dataset_tab': False, 'knowledge_panel': True,
                        'notice_version': '2026-12-09-draft'}
# Stage 1 is text only: these stay off whatever the development settings say; the school fills hosts/origins.
PUBLIC_SITE_FORCED = {'enabled': True, 'hosts': [], 'origins': [], 'voice': False, 'listen': False,
                      'teacher_media': False, 'dataset_tab': False}
VOICE_LIMITS_DEFAULTS = {'enabled': False, 'stt_per_day': 0, 'tts_per_day': 0}
LOG_SWITCHES = ('enabled', 'delete_by', 'retention_days', 'review_queue', 'review_days', 'count_opt_outs')
QUESTION_LOG_FORCED = {'enabled': False, 'review_queue': False, 'count_opt_outs': False, 'delete_by': None}
# 2026-12-21 (board U1214-2, U1214-3): the «Тус болсон уу?» counts, too, start off in the school's copy.
FEEDBACK_FORCED = {'enabled': False, 'delete_by': None}
# Libraries that open a connection to another computer (website report 3.4-1: «grep urllib.request ...»).
OUTBOUND_MODULES = ('urllib.request', 'http.client', 'websockets', 'edge_tts', 'requests', 'socket', 'httpx',
                    'aiohttp', 'urllib3', 'smtplib')
OUTBOUND_FILE = 'outbound-modules.json'
# Development notes kept beside the settings; no code reads them (a referral rule's own `note_mn` is
# shown to the visitor and stays).
NOTE_KEYS = frozenset({'note', 'purpose_mn', 'latin_note_mn', 'reviewed_note_mn', 'note_mn_rule'})
NOTE_PARENTS = frozenset({None, 'corrections', 'question_offices', 'topic_offices', 'reader_offices'})

START_CMD = '''@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY={python}"
if not exist "%PY%" set "PY=python"
echo ШМТК-ийн ухаалаг туслах асаж байна. Хөтөч өөрөө нээгдэнэ: http://127.0.0.1:{port}
echo Зогсоохдоо энэ цонхыг хаана уу.
"%PY%" -X utf8 chat_server.py --port {port} --open
pause
'''

README = '''# ШМТК-ийн ухаалаг туслах — чат

Шинэ Монгол технологийн коллежийн талаарх асуултад Монголоор, бичгээр болон дуугаар хариулдаг туслах.

## Асаах

`start.cmd` файлыг хоёр товшино. Хөтөч дээр `http://127.0.0.1:{port}` хуудас нээгдэнэ.
Зогсоохдоо хар цонхыг хаана.

## Яаж ажилладаг вэ

1. Асуултыг бичнэ эсвэл микрофоноор хэлнэ. Яриаг Gemini 3.5 Transcribe үйлчилгээ текст болгоно.
2. Асуултыг ойлгоно: нийлмэл асуултыг хэсэглэнэ, «Сэлмаа багш», «Компьютерын 2-р курс» гэх мэт нэрийг
   хүснэгтийн бүтэн нэртэй нь холбоно (`question_planner.py`). Хүснэгтээс хариулагдаагүй эхний асуулт, мөн ярианы
   дундах мессежийг Google-ийн Gemini загвар бүтэн асуулт болгож, аль алба хариуцахыг жагсаалтаас сонгоно. Загвар хариулт зохиохгүй (`question_reader.py`; унтраах: `config/question-reader.json`).
3. Хариултыг гурван газраас хайна (`rag_runtime.py`):
   - сургуулиас өгсөн хүснэгт — өрөө, ажилтан, анги, хичээлийн хуваарь (`reception_tables.py`);
   - хадгалсан асуулт, хариулт (`question_router.py`);
   - сургуулийн вэб сайтын хуулбар — түлхүүр үгийн (BM25) ба утгын (E5) хайлтыг нэгтгэнэ
     (`website_retrieval.py`), олдсон хэсгээс хариултыг дүрмээр сонгоно (`rule_selector.py`).
4. Хариултыг эх сурвалжийн үгээр, эх сурвалж ба огноотой нь харуулна. Систем өөрөө текст зохиодоггүй.
5. Хариулт олдоогүй бол аль албанд, хэдэн давхрын хэдэн тоотод хандахыг хэлнэ (`referral.py`).
6. «Сонсох» товчоор хариултыг дуугаар уншина (`voice_runtime.py`).

## Хавтасны бүтэц

| Хавтас, файл | Агуулга |
|---|---|
| `chat_server.py` | Сервер: хуудас ба `/api/route` (асуулт), `/api/voice/*` (дуу) |
| `web/index.html` | Чатын хуудас |
| `config/` | Тохиргоо: хариулт сонгох, асуулт ойлгох, хаана хандахыг заах, дуу таних үгийн жагсаалт |
| `CORE/database/website.db` | Сургуулийн вэб сайтын хуулбар (хуудас, хэсэг) |
| `runtime/content.db` | Хадгалсан асуулт, хариулт, баримт |
| `runtime/website-sections.json` | Сайтын хуудсыг гарчгаар нь хэсэглэсэн хуулбар (нээлттэй асуултад бүтэн хэсгээр хариулна) |
| `data/reception/` | Сургуулиас өгсөн хүснэгт: өрөө, ажилтан, анги, хуваарь |
| `models/multilingual-e5-small/` | Утгын хайлтын загвар (multilingual-e5-small) |

Ажилтны гар утасны дугаарыг систем харуулдаггүй (`privacy_filter.py`); сургуулийн имэйлийг л өгнө.
'''

# 2026-12-09 (website report 3.4-1, 3.3): what the school reads first in the public copy.
README_PUBLIC = '''# ШМТК-ийн ухаалаг туслах — вэб сайтад тавих хуулбар (1-р шат: зөвхөн бичгээр)

Энэ хавтас бол сургуулийн вэб серверт тавих хуулбар. 1-р шатанд зочин зөвхөн бичгээр асууна.
Микрофон, «Сонсох», багшийн зураг, «Мэдээллийн сан» хэсэг унтраалттай.

## Нийтлэхээс өмнө сургууль бөглөнө

- `config/public-site.json` — `hosts`: сайтын нэр (жишээ нь `assistant.nmct.edu.mn`); `origins`: сайтын
  бүтэн хаяг (`https://…`). Одоо хоёулаа хоосон.
- Сервер зөвхөн энэ компьютерийн дотор (127.0.0.1) ажиллана. Гаднаас хандахдаа HTTPS-тэй урд талын
  сервер (nginx) дамжуулна.

## Асаах

`python -X utf8 chat_server.py --port {port}`

## Энэ хавтсанд юу байхгүй вэ

- Ямар ч түлхүүрийн файл (`*-credentials.dpapi`).
- Багшийн зураг, хөгжүүлэлтийн нэмэлт файл, хөгжүүлэгчийн компьютер дээрх асуултын бүртгэл.

Эдгээрийн аль нэг нь хавтсанд байвал хуулбар хийх үед алдаа өгч зогсоно.

## Гадагш холбогдож чадах код

Интернэт рүү холбогдож чадах сан ашигладаг файл бүрийг `outbound-modules.json`-д мөрийн дугаартай нь
жагсаасан. 1-р шатанд дуу унтраалттай. Аль нь бодитоор ажилладгийг сургууль шалгаж, мэдэгдэлд бичнэ.

{outbound}
'''


def local_modules(entry=ENTRY, root=ROOT, excluded=EXCLUDED_MODULES):
    """{module name: path} for the project modules ``entry`` imports, directly or through others."""
    def path_of(name):
        parts = name.split('.')
        for candidate in (root.joinpath(*parts).with_suffix('.py'), root.joinpath(*parts, '__init__.py')):
            if candidate.is_file():
                return candidate
        return None
    found, todo = {}, [entry]
    while todo:
        name = todo.pop()
        if name in found or name in excluded:
            continue
        path = path_of(name)
        if path is None:
            continue
        found[name] = path
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8-sig'))):
            if isinstance(node, ast.Import):
                todo += [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                todo += [node.module] + [node.module + '.' + alias.name for alias in node.names]
    return found


def without_notes(value, parent=None):
    """The settings without their development notes."""
    if isinstance(value, dict):
        return {key: without_notes(item, key) for key, item in value.items()
                if not (key in NOTE_KEYS or key.endswith('_note_mn') or key == 'note_mn' and parent in NOTE_PARENTS)}
    if isinstance(value, list):
        return [without_notes(item, 'list') for item in value]
    return value


def settings_bytes(value):
    return (json.dumps(without_notes(value), ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def read_settings(path, defaults):
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else dict(defaults)


def private_paths(paths):
    """The paths (relative, /-separated) a public copy must not hold (website report 3.4-1, 2026-12-09)."""
    found = []
    for relative in paths:
        name = relative.rsplit('/', 1)[-1]
        # A compiled copy (__pycache__/<module>.cpython-311.pyc) is the same module.
        if (relative in PRIVATE_FILES + STAFF_FILES or relative.startswith(PRIVATE_PREFIXES) or KEY_MARK in name
                or (name.split('.', 1)[0] in PRIVATE_MODULES and name.endswith(('.py', '.pyc')))):
            found.append(relative)
    return sorted(found)


def files_in(folder):
    folder = Path(folder)
    return [path.relative_to(folder).as_posix() for path in folder.rglob('*') if path.is_file()] if folder.is_dir() else []


def outbound_calls(items):
    """{file: [{line, module}]} for every copied module that imports a library able to reach another computer.

    2026-12-09 (website report 3.4-1): listed so the school sees every outbound flow; read from the import
    statements (and «urllib.request.…» / «http.client.…» after a bare «import urllib»), not from comments."""
    def outbound(name):
        return next((module for module in OUTBOUND_MODULES if name == module or name.startswith(module + '.')), None)
    flows = {}
    for relative, source in sorted(items.items()):
        if not relative.endswith('.py'):
            continue
        text = source.decode('utf-8') if isinstance(source, bytes) else Path(source).read_text(encoding='utf-8-sig')
        hits = set()
        for node in ast.walk(ast.parse(text)):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module] + [node.module + '.' + alias.name for alias in node.names]
            elif (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in ('urllib', 'http')):
                names = [node.value.id + '.' + node.attr]
            for name in names:
                module = outbound(name)
                if module:
                    hits.add((node.lineno, module))
        if hits:
            flows[relative] = [dict(line=line, module=module) for line, module in sorted(hits)]
    return flows


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def same_file(source, target):
    if not target.is_file() or source.stat().st_size != target.stat().st_size:
        return False
    # A large file with the same size and time is not read again (the 470 MB model).
    if source.stat().st_size > 8 << 20 and int(source.stat().st_mtime) == int(target.stat().st_mtime):
        return True
    return sha256(source) == sha256(target)


def e5_cache_file(root):
    """runtime/website-e5-<key>.npz for the website copy being built, when this machine has it; otherwise None.

    The key is website_retrieval.WebsiteRetriever._dense's: sha256(corpus_id + E5 revision). The corpus is read
    without the model. A different day's validity dates can change the corpus, and with it the key."""
    try:
        from chat_server import content_databases
        from website_retrieval import WebsiteRetriever
        _, website, _ = content_databases(root)
        retriever = WebsiteRetriever(root=root, database=website, use_dense=False)
        corpus = retriever.status().get('corpus_id')
        catalog = json.loads((Path(root) / 'config/model-catalog/intfloat--multilingual-e5-small.json')
                             .read_text(encoding='utf-8-sig'))
        if not corpus:
            return None
        key = hashlib.sha256((corpus + str(catalog['revision'])).encode()).hexdigest()
    except Exception:
        return None
    relative = 'runtime/website-e5-' + key + '.npz'
    return relative if (Path(root) / relative).is_file() else None


def plan(root=ROOT, *, with_model=True, public=False):
    """[(path in the copy, source path or bytes)] — everything the copy holds.

    public: the explicit list for the school's web server (website report 3.4-1, 2026-12-09)."""
    from chat_server import content_databases
    from reception_tables import CONFIG_PATH as RECEPTION_CONFIG
    items = {}
    excluded = EXCLUDED_MODULES | PRIVATE_MODULES if public else EXCLUDED_MODULES
    for name, path in sorted(local_modules(root=root, excluded=excluded).items()):
        relative = path.relative_to(root).as_posix()
        items[relative] = path
        package = path.parent
        while package != root:                      # a package's __init__.py, when it has one
            init = package / '__init__.py'
            if init.is_file():
                items[init.relative_to(root).as_posix()] = init
            package = package.parent
    items['web/index.html'] = root / 'web/index.html'
    for name in NEW_FILES + (() if public else STAFF_FILES):
        if (root / name).is_file():
            items[name] = root / name
    for name in CONFIG:
        path = root / 'config' / name
        items['config/' + name] = settings_bytes(json.loads(path.read_text(encoding='utf-8-sig')))
    if public:
        # Always written, even without a source file: the public server must start in the public profile.
        site = read_settings(root / 'config/public-site.json', PUBLIC_SITE_DEFAULTS)
        items['config/public-site.json'] = settings_bytes({**PUBLIC_SITE_DEFAULTS, **site, **PUBLIC_SITE_FORCED})
        items['config/voice-limits.json'] = settings_bytes(read_settings(root / 'config/voice-limits.json',
                                                                         VOICE_LIMITS_DEFAULTS))
        # 2026-12-09 (question log report 3.6, 3.11): the school's copy stores nothing until the school itself
        # switches the log on — a developer's local test settings (log, B2 queue, opt-out counts, delete_by) never
        # travel with it.
        log = read_settings(root / 'config/question-log.json', {})
        items['config/question-log.json'] = settings_bytes({**log, **QUESTION_LOG_FORCED})
        rating = read_settings(root / 'config/answer-feedback.json', {})
        items['config/answer-feedback.json'] = settings_bytes({**rating, **FEEDBACK_FORCED})
        # 2026-12-09 (website report 3.3 H): the web server's release folder is read-only, so the semantic search
        # cannot write its cache there; the current one goes with the copy.
        cache = e5_cache_file(root)
        if cache is not None:
            items[cache] = root / cache
    else:
        for name in NEW_CONFIG:
            path = root / 'config' / name
            if path.is_file():
                items['config/' + name] = settings_bytes(json.loads(path.read_text(encoding='utf-8-sig')))
    for name in PUBLIC_OPTIONAL_FILES if public else OPTIONAL_FILES:
        if (root / name).is_file():
            items[name] = root / name
    # School-supplied documents that stored answers cite (school_documents.py): the register, pointed at the copy's
    # own folder, and every registered file, so the copy accepts exactly the same sources.
    register_path = root / 'config/school-documents.json'
    if register_path.is_file():
        register = json.loads(register_path.read_text(encoding='utf-8-sig'))
        if register.get('enabled') is True:
            for name in register.get('documents', {}):
                items['school-documents/' + name] = root / register['folder'] / name
            register = dict(without_notes(register), folder='school-documents')
            items['config/school-documents.json'] = (json.dumps(register, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    content, website, _ = content_databases(root)
    items['runtime/content.db'] = content
    items['CORE/database/website.db'] = website
    reception = json.loads((root / RECEPTION_CONFIG).read_text(encoding='utf-8-sig'))
    if reception.get('enabled') is True:
        source = root / reception['source']
        for path in sorted(source.rglob('*') if source.is_dir() else [source]):
            if path.is_file():
                items[path.relative_to(root).as_posix()] = path
    for tree in TREES:
        if (tree.startswith('models/') and not with_model) or (public and tree == TEACHER_MEDIA_TREE):
            continue
        for path in sorted((root / tree).rglob('*')):
            if path.is_file():
                items[path.relative_to(root).as_posix()] = path
    return items


def stop_if_private(paths, where):
    bad = private_paths(paths)
    if bad:
        shown = '\n  '.join(bad[:20]) + (f'\n  … {len(bad) - 20} more' if len(bad) > 20 else '')
        raise SystemExit(f'Public build stopped: {where} holds files a public copy must not have '
                         f'(keys, teacher pictures, development-only files, question log):\n  {shown}\n'
                         'Remove them, or build into a new empty folder.')


def kept_log_settings(target, source):
    """config/question-log.json for a local copy built again (2026-12-23): the copy's own switches stay.

    The text-free question count was switched on in the 8780 copy on 12/18 (delete_by set); every later build wrote the
    repository's file over it, and the count stopped without a word. The repository's file stays switched off, and
    the public build never gets here: it always writes QUESTION_LOG_FORCED."""
    path = Path(target) / 'config/question-log.json'
    try:
        own = json.loads(path.read_text(encoding='utf-8-sig'))
        settings = json.loads(source)
    except (OSError, ValueError):
        return source
    if not isinstance(own, dict) or not isinstance(settings, dict):
        return source
    return settings_bytes({**settings, **{key: own[key] for key in LOG_SWITCHES if key in own}})


def build(target, *, root=ROOT, with_model=True, with_key=True, port=8780, dry_run=False, python=None,
          public=False):
    target = Path(target).resolve()
    root = Path(root).resolve()
    if target == root or root.is_relative_to(target) or target.is_relative_to(root):
        raise SystemExit('The copy must live outside the project folder.')
    items = plan(root, with_model=with_model, public=public)
    outbound = {}
    if not public and isinstance(items.get('config/question-log.json'), bytes):
        items['config/question-log.json'] = kept_log_settings(target, items['config/question-log.json'])
    if public:
        # 2026-12-09 (website report 3.4-1): no key ever, and no path of this computer in the launcher.
        with_key = False
        python = python or 'python'
        outbound = outbound_calls(items)
        items[OUTBOUND_FILE] = (json.dumps(dict(
            note_mn='Интернэт рүү холбогдож чадах сан ашигладаг файл ба мөр. Аль нь бодитоор ажилладгийг '
                    'сургууль шалгаж, мэдэгдэлд бичнэ (1-р шатанд дуу унтраалттай).',
            modules=outbound), ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    python = python or next((str(path) for path in (root / '.venv-modeltools/Scripts/python.exe',
                                                    root / '.venv/Scripts/python.exe') if path.is_file()), 'python')
    # CRLF so cmd.exe reads the launcher; UTF-8 text is shown through «chcp 65001».
    items['start.cmd'] = START_CMD.format(python=python.replace('/', '\\'), port=port).replace('\n', '\r\n').encode('utf-8')
    if public:
        listed = '\n'.join(f'- `{name}`: ' + ', '.join(sorted({hit["module"] for hit in hits}))
                           for name, hits in outbound.items()) or '- (байхгүй)'
        items['README.md'] = README_PUBLIC.format(port=port, outbound=listed).encode('utf-8')
    else:
        items['README.md'] = README.format(port=port).encode('utf-8')
    manifest = target / MANIFEST
    try:
        previous = json.loads(manifest.read_text(encoding='utf-8')) if manifest.is_file() else []
    except ValueError:
        previous = []
    if public:
        # Checked before anything is written: the plan itself, then what would stay in the folder (an earlier
        # build's leftovers this one removes do not count; a key or a compiled module left there does).
        stop_if_private(items, 'the build plan')
        leaving = set(previous) - set(items)
        stop_if_private([name for name in files_in(target) if name not in leaving], str(target))
    copied, kept = [], 0
    for relative, source in items.items():
        destination = target / relative
        if isinstance(source, bytes):
            if destination.is_file() and destination.read_bytes() == source:
                kept += 1
                continue
            copied.append(relative)
            if not dry_run:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(source)
            continue
        if same_file(source, destination):
            kept += 1
            continue
        copied.append(relative)
        if not dry_run:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    key_copied = False
    keys = sorted((root / 'runtime').glob(KEY_PATTERN)) if with_key else []
    for key in keys:
        relative = 'runtime/' + key.name
        if (target / relative).exists():
            continue
        key_copied = True                 # the encrypted file as it is; never read or printed
        if not dry_run:
            (target / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(key, target / relative)
    # Files an earlier build wrote and this one does not: removed. Anything else in the folder stays.
    # With --skip-model the model already in the copy stays: the switch means «do not copy it now», not «remove
    # it» (code review 11/25).
    removed, kept_files = [], []
    protected = () if with_model else tuple(tree + '/' for tree in TREES if tree.startswith('models/'))
    for relative in previous:
        if protected and relative.startswith(protected):
            kept_files.append(relative)
            continue
        stale = (target / relative).resolve()
        if relative not in items and stale.is_relative_to(target) and stale.is_file():
            removed.append(relative)
            if not dry_run:
                stale.unlink()
    if not dry_run:
        target.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps(sorted(set(items) | set(kept_files)), ensure_ascii=False, indent=0), encoding='utf-8')
        if public:
            stop_if_private(files_in(target), str(target))      # the folder as it is now, after the copy
    return dict(target=str(target), files=len(items), copied=copied, kept=kept, removed=removed,
                key_copied=key_copied, python=python, public=public, outbound=sorted(outbound),
                megabytes=round(sum(len(source) if isinstance(source, bytes) else source.stat().st_size
                                    for source in items.values()) / 1e6, 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--target', type=Path, default=None,
                        help=f'default ../../shmtk-assistant (with --public ../../{PUBLIC_TARGET_NAME})')
    parser.add_argument('--port', type=int, default=8780)
    parser.add_argument('--skip-model', action='store_true', help='leave the retrieval model out (keyword search only)')
    parser.add_argument('--no-key', action='store_true', help='do not copy the encrypted speech-service key')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--public', action='store_true',
                        help='the web-server copy, stage 1 text only: explicit file list, no keys, fails on private files')
    args = parser.parse_args()
    if args.target is None:
        args.target = ROOT.parent.parent / (PUBLIC_TARGET_NAME if args.public else 'shmtk-assistant')
    sys.stdout.reconfigure(encoding='utf-8')
    if not args.dry_run:
        # The page sections belong to one website release: cut them from the release that is copied now.
        try:
            import build_website_sections
            _, sections, _, corpus = build_website_sections.write(ROOT)
            print(f'page sections: {len(sections)} (corpus {str(corpus)[:12]})')
        except Exception as error:      # the copy still answers, only without whole-section answers
            print('page sections were not cut:', type(error).__name__, error)
    report = build(args.target, with_model=not args.skip_model, with_key=not args.no_key, port=args.port,
                   dry_run=args.dry_run, public=args.public)
    print(('Would build' if args.dry_run else 'Built') + (' public copy' if args.public else '')
          + f" {report['target']}: {report['files']} files, "
          f"{report['megabytes']} MB; copied {len(report['copied'])}, unchanged {report['kept']}, "
          f"removed {len(report['removed'])}; key copied: {report['key_copied']}")
    for name in report['copied'][:60]:
        print('  +', name)
    if len(report['copied']) > 60:
        print('  …', len(report['copied']) - 60, 'more')
    for name in report['removed']:
        print('  -', name)
    if args.public:
        print(f"modules that can call outside the server ({OUTBOUND_FILE}): {len(report['outbound'])}")
        for name in report['outbound']:
            print('  ->', name)


if __name__ == '__main__':
    main()
