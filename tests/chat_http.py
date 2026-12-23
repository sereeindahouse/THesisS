"""Shared by the HTTP tests of the chat server (2026-12-23): an invented content package and a server over it.

The tests were written for demo_server.py (port 8765), which was removed on 12/23; the parts the chat keeps are now
checked on chat_server.py. Nothing here reads school data, a model, audio or the network."""
import copy
import shutil
from pathlib import Path

import chat_server


def fixture(state='draft'):
    metadata = {'approval_status': state,
                'approved_by': 'test-only reviewer' if state == 'approved' else None,
                'approved_at': '2026-10-10T09:00:00+08:00' if state == 'approved' else None,
                'valid_from': '2020-01-01', 'valid_until': '2099-12-31'}
    ref = {'document_id': 'test.source', 'version': 1, 'locator': 'invented paragraph'}
    return {'schema_version': 1,
            'sources': [{'document_id': 'test.source', 'version': 1, 'title': 'Invented fixture',
                         'source_url_or_filename': 'https://example.org/test-only',
                         'retrieved_at': '2026-10-10', 'source_updated_at': None, 'scope': 'test only',
                         'content_capture': 'selected_fact_extract', 'notes': '', **metadata}],
            'facts': [{'fact_id': 'test.fact', 'entity_id': 'test.entity', 'key': 'name',
                       'value': 'Тест', 'source_refs': [copy.deepcopy(ref)], 'scope': 'test only',
                       'notes': '', **metadata}],
            'faqs': [{'faq_id': 'test.faq', 'question': 'Тест үү?', 'answer': 'Зөвхөн тестийн хариулт.',
                      'question_aliases': ['Тест мөн үү?'], 'fact_ids': ['test.fact'],
                      'source_refs': [copy.deepcopy(ref)], 'scope': 'test only',
                      'answer_status': 'complete_in_scope', 'notes': '', **metadata}]}


def make_server(database, *, project_root, **services):
    """The chat server over a test's own content database: it reads runtime/content.db of its project folder."""
    place = Path(project_root) / 'runtime/content.db'
    if Path(database) != place and Path(database).is_file():
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(database, place)
    return chat_server.make_server(project_root=project_root, **services)
