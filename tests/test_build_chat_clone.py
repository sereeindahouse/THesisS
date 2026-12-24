"""tools/build_chat_clone.py: the normal chat copy and the public profile (2026-12-09, website report 3.4-1).

Built from a small temporary source tree into temporary folders; nothing is sent anywhere and no model is read."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import build_chat_clone as clone  # noqa: E402

TEACHER_FILE = clone.TEACHER_MEDIA_TREE + '/manifest.json'
KEYS = ('runtime/gemini-credentials.dpapi', 'runtime/other-credentials.dpapi')


def _write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding='utf-8')


class BuildChatCloneTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.src = base / 'project'
        # No development-only file exists today; the public profile's refusal is tested with a stand-in.
        for name, value in (('PRIVATE_FILES', ('local_extra.py', 'config/local-extra.json')),
                            ('PRIVATE_MODULES', frozenset({'local_extra'}))):
            patch = mock.patch.object(clone, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(clone, 'OPTIONAL_FILES', clone.OPTIONAL_FILES + clone.PRIVATE_FILES)
        patch.start()
        self.addCleanup(patch.stop)
        self.private_module = 'local_extra'
        _write(self.src / 'chat_server.py',
               'import helper\nimport urllib.request\n'
               f'try:\n    from {self.private_module} import Reader\nexcept ImportError:\n    Reader = None\n')
        _write(self.src / 'helper.py', '# the server answers requests in threads\nimport socket\n')
        for name in clone.PRIVATE_FILES:
            _write(self.src / name, '{}' if name.endswith('.json') else 'class Reader:\n    pass\n')
        _write(self.src / 'web/index.html', '<!doctype html><script src="/app.js"></script>')
        _write(self.src / 'web/app.js', 'console.log(1);\n')
        for name in clone.CONFIG:
            _write(self.src / 'config' / name, {'enabled': False, 'note': 'development note'})
        _write(self.src / 'config/public-site.json',
               dict(clone.PUBLIC_SITE_DEFAULTS, hosts=['dev.example'], voice=True, note_mn='тэмдэглэл'))
        _write(self.src / 'config/voice-limits.json', {'enabled': False, 'stt_per_day': 0, 'tts_per_day': 0})
        _write(self.src / 'runtime/website-sections.json', '{}')
        _write(self.src / 'requirements.txt', 'numpy\n')
        _write(self.src / 'runtime/content.db', b'content')
        _write(self.src / 'CORE/database/website.db', b'website')
        _write(self.src / TEACHER_FILE, '{}')
        _write(self.src / 'runtime/question-log/questions.sqlite3', b'log')
        for key in KEYS:
            _write(self.src / key, b'encrypted')
        self.normal = base / 'copy'
        self.public = base / 'public'

    def tearDown(self):
        self.tmp.cleanup()

    def files(self, folder):
        return set(clone.files_in(folder))

    def test_normal_build_copies_the_new_files(self):
        report = clone.build(self.normal, root=self.src, with_model=False)
        files = self.files(self.normal)
        for name in ('web/app.js', 'config/public-site.json', 'config/voice-limits.json', 'chat_server.py',
                     'helper.py', 'runtime/content.db', TEACHER_FILE):
            self.assertIn(name, files)
        site = json.loads((self.normal / 'config/public-site.json').read_text(encoding='utf-8'))
        self.assertFalse(site['enabled'])
        self.assertNotIn('note_mn', site)
        # Unchanged behaviour of the local copy: its optional files and keys are still copied.
        self.assertTrue(set(clone.PRIVATE_FILES) <= files)
        self.assertTrue(set(KEYS) <= files)
        self.assertTrue(report['key_copied'])
        self.assertFalse(report['public'])
        self.assertNotIn(clone.OUTBOUND_FILE, files)

    def test_public_build_holds_no_private_file(self):
        report = clone.build(self.public, root=self.src, with_model=False, public=True)
        files = self.files(self.public)
        self.assertEqual(clone.private_paths(files), [])
        for name in (*clone.PRIVATE_FILES, *KEYS, TEACHER_FILE, 'runtime/question-log/questions.sqlite3'):
            self.assertNotIn(name, files)
        for name in ('chat_server.py', 'helper.py', 'web/index.html', 'web/app.js', 'runtime/content.db',
                     'CORE/database/website.db', 'runtime/website-sections.json', 'requirements.txt'):
            self.assertIn(name, files)
        self.assertFalse(report['key_copied'])
        site = json.loads((self.public / 'config/public-site.json').read_text(encoding='utf-8'))
        self.assertTrue(site['enabled'])
        self.assertEqual((site['hosts'], site['origins']), ([], []))
        for switch in ('voice', 'listen', 'teacher_media', 'dataset_tab'):
            self.assertIs(site[switch], False)
        self.assertTrue(site['knowledge_panel'])
        self.assertNotIn('note_mn', site)
        limits = json.loads((self.public / 'config/voice-limits.json').read_text(encoding='utf-8'))
        self.assertEqual(limits['stt_per_day'], 0)
        # Every module that can reach another computer is listed, from its import lines, not from comments.
        outbound = json.loads((self.public / clone.OUTBOUND_FILE).read_text(encoding='utf-8'))['modules']
        self.assertEqual(outbound, {'chat_server.py': [{'line': 2, 'module': 'urllib.request'}],
                                    'helper.py': [{'line': 2, 'module': 'socket'}]})
        readme = (self.public / 'README.md').read_text(encoding='utf-8')
        self.assertIn('1-р шат: зөвхөн бичгээр', readme)
        self.assertIn('`helper.py`: socket', readme)
        # The launcher names no folder of this computer.
        self.assertNotIn(str(self.src).replace('/', '\\'), (self.public / 'start.cmd').read_text(encoding='utf-8'))

    def test_the_staff_page_is_only_in_the_local_copy(self):
        for name in clone.STAFF_FILES:
            _write(self.src / name, '<!-- staff page -->')
        clone.build(self.normal, root=self.src, with_model=False)
        published = self.normal / 'runtime/admin/versions/1.json'
        _write(published, '{}')                                     # what the school's staff published in this copy
        clone.build(self.normal, root=self.src, with_model=False)
        self.assertTrue(set(clone.STAFF_FILES) <= self.files(self.normal))
        self.assertTrue(published.is_file())
        clone.build(self.public, root=self.src, with_model=False, public=True)
        self.assertFalse(set(clone.STAFF_FILES) & self.files(self.public))
        self.assertEqual(clone.private_paths(['web/admin.js', 'runtime/admin/account.json', 'web/app.js']),
                         ['runtime/admin/account.json', 'web/admin.js'])

    def test_public_build_switches_the_question_log_off(self):
        # 2026-12-09: a developer's local test settings never reach the school's copy.
        _write(self.src / 'config/question-log.json',
               dict(enabled=True, review_queue=True, count_opt_outs=True, delete_by='2027-01-15', review_days=7))
        _write(self.src / 'tools/question_log_report.py', '# counts only\n')
        clone.build(self.public, root=self.src, with_model=False, public=True)
        log = json.loads((self.public / 'config/question-log.json').read_text(encoding='utf-8'))
        self.assertEqual((log['enabled'], log['review_queue'], log['count_opt_outs'], log['delete_by']),
                         (False, False, False, None))
        self.assertEqual(log['review_days'], 7)
        self.assertIn('tools/question_log_report.py', self.files(self.public))
        clone.build(self.normal, root=self.src, with_model=False)
        local = json.loads((self.normal / 'config/question-log.json').read_text(encoding='utf-8'))
        self.assertTrue(local['enabled'])                       # the local copy keeps the developer's settings

    def test_a_local_copy_built_again_keeps_its_own_question_count(self):
        # 12/23: switched on in the copy on 12/18, and every later build switched it off again.
        clone.build(self.normal, root=self.src, with_model=False)
        path = self.normal / 'config/question-log.json'
        _write(path, dict(enabled=True, delete_by='2027-06-30', review_queue=False))
        _write(self.src / 'config/question-log.json', dict(enabled=False, delete_by=None, review_days=9))
        clone.build(self.normal, root=self.src, with_model=False)
        log = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual((log['enabled'], log['delete_by'], log['review_days']), (True, '2027-06-30', 9))
        _write(self.public / 'config/question-log.json', dict(enabled=True, delete_by='2027-06-30'))
        clone.build(self.public, root=self.src, with_model=False, public=True)      # the school's copy: always off
        log = json.loads((self.public / 'config/question-log.json').read_text(encoding='utf-8'))
        self.assertEqual((log['enabled'], log['delete_by']), (False, None))

    def test_public_build_carries_the_current_search_cache(self):
        cache = 'runtime/website-e5-' + 'a' * 64 + '.npz'
        _write(self.src / cache, b'npz')
        _write(self.src / ('runtime/website-e5-' + 'b' * 64 + '.npz'), b'old')
        with mock.patch.object(clone, 'e5_cache_file', return_value=cache):
            clone.build(self.public, root=self.src, with_model=False, public=True)
        files = self.files(self.public)
        self.assertIn(cache, files)
        self.assertNotIn('runtime/website-e5-' + 'b' * 64 + '.npz', files)
        self.assertIsNone(clone.e5_cache_file(self.src))        # an unreadable website copy: nothing, no error

    def test_public_build_stops_when_a_private_file_is_planned(self):
        forced = clone.PUBLIC_OPTIONAL_FILES + clone.PRIVATE_FILES
        with mock.patch.object(clone, 'PUBLIC_OPTIONAL_FILES', forced):
            with self.assertRaises(SystemExit) as stopped:
                clone.build(self.public, root=self.src, with_model=False, public=True)
        self.assertIn('Public build stopped', str(stopped.exception.code))
        self.assertFalse(self.public.exists())          # stopped before anything was written

    def test_public_build_stops_on_a_key_or_compiled_module_left_in_the_target(self):
        for leftover in (KEYS[0], f'__pycache__/{self.private_module}.cpython-311.pyc'):
            with self.subTest(leftover=leftover):
                _write(self.public / leftover, b'x')
                with self.assertRaises(SystemExit) as stopped:
                    clone.build(self.public, root=self.src, with_model=False, public=True)
                self.assertIn(leftover, str(stopped.exception.code))
                self.assertEqual(self.files(self.public), {leftover})
                (self.public / leftover).unlink()

    def test_public_build_over_an_earlier_local_copy_removes_its_listed_files(self):
        clone.build(self.normal, root=self.src, with_model=False, with_key=False)
        clone.build(self.normal, root=self.src, with_model=False, public=True)
        self.assertEqual(clone.private_paths(self.files(self.normal)), [])

    def test_dry_run_lists_without_copying(self):
        for public in (False, True):
            with self.subTest(public=public):
                report = clone.build(self.public, root=self.src, with_model=False, dry_run=True, public=public)
                self.assertFalse(self.public.exists())
                self.assertIn('chat_server.py', report['copied'])
                self.assertIn('web/app.js', report['copied'])
                self.assertEqual('config/public-site.json' in report['copied'], True)
                self.assertEqual(bool(clone.private_paths(report['copied'])), not public)


if __name__ == '__main__':
    unittest.main()
