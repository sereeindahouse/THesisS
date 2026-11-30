"""A stored answer may cite a school-supplied document only when it is registered and unchanged (2026-11-30)."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import school_documents
from project_policy import ContentUsePolicy


def _root(documents, *, enabled=True, basis='user_supplied_school_documents'):
    root = Path(tempfile.mkdtemp())
    folder = root / 'given'
    folder.mkdir()
    register = {}
    for name, data in documents.items():
        (folder / name).write_bytes(data)
        register[name] = hashlib.sha256(data).hexdigest()
    (root / 'config').mkdir()
    (root / 'config/school-documents.json').write_text(json.dumps(
        dict(enabled=enabled, basis=basis, folder='given', documents=register)), encoding='utf-8')
    return root


class SchoolDocumentsTest(unittest.TestCase):
    def test_registered_unchanged_file_is_accepted(self):
        root = _root({'Танилцуулга.pdf': b'one'})
        self.assertTrue(school_documents.accepted(root, 'school-document:Танилцуулга.pdf'))

    def test_changed_missing_or_unlisted_file_is_refused(self):
        root = _root({'a.pdf': b'one'})
        self.assertFalse(school_documents.accepted(root, 'school-document:b.pdf'))
        (root / 'given/a.pdf').write_bytes(b'two!')
        self.assertFalse(school_documents.accepted(root, 'school-document:a.pdf'))
        (root / 'given/a.pdf').unlink()
        self.assertFalse(school_documents.accepted(root, 'school-document:a.pdf'))

    def test_path_tricks_and_other_schemes_are_refused(self):
        root = _root({'a.pdf': b'one'})
        for url in ('school-document:../a.pdf', 'school-document:given/a.pdf', 'school-document:',
                    'a.pdf', 'https://example.com/a.pdf', None):
            self.assertFalse(school_documents.accepted(root, url), url)

    def test_disabled_or_missing_register_refuses_everything(self):
        self.assertFalse(school_documents.accepted(_root({'a.pdf': b'x'}, enabled=False), 'school-document:a.pdf'))
        self.assertFalse(school_documents.accepted(_root({'a.pdf': b'x'}, basis='other'), 'school-document:a.pdf'))
        self.assertFalse(school_documents.accepted(Path(tempfile.mkdtemp()), 'school-document:a.pdf'))

    def test_policy_still_refuses_other_websites(self):
        root = _root({'a.pdf': b'one'})
        policy = ContentUsePolicy(root)
        self.assertTrue(policy._accepted_source('https://nmct.edu.mn/career-center'))
        self.assertTrue(policy._accepted_source('school-document:a.pdf'))
        self.assertFalse(policy._accepted_source('https://nmct.edu.mn.example.com/'))
        self.assertFalse(policy._accepted_source('school-document:missing.pdf'))


if __name__ == '__main__':
    unittest.main()
