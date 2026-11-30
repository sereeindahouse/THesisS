"""School-supplied documents that stored answers may cite next to the official website (user, 2026-11-30).

The school's offices give the project documents that are not on the website (the career office's programme briefs,
posters, company table). A stored answer may cite one only as ``school-document:<file name>`` and only when the file
is listed in ``config/school-documents.json`` and its bytes still have the recorded SHA-256. Nothing else changes:
the website rule, the draft/approved rule and every answer guard stay as they were. Without the register (a fresh
clone) or without the private file, such a source is refused.
"""
import hashlib
import json
from pathlib import Path

PREFIX = 'school-document:'
REGISTER = 'config/school-documents.json'


def _register(root):
    try:
        value = json.loads((Path(root) / REGISTER).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if (value.get('basis') != 'user_supplied_school_documents' or value.get('enabled') is not True
            or not isinstance(value.get('documents'), dict) or not isinstance(value.get('folder'), str)):
        return None
    return value


def is_reference(url):
    return isinstance(url, str) and url.startswith(PREFIX)


def accepted(root, url, _cache={}):
    """True when ``url`` names a registered school document whose file is present and unchanged."""
    if not is_reference(url):
        return False
    register = _register(root)
    if register is None:
        return False
    name = url[len(PREFIX):]
    expected = register['documents'].get(name)
    if not isinstance(expected, str) or '/' in name or '\\' in name or name in ('', '.', '..'):
        return False
    path = Path(root) / register['folder'] / name
    try:
        stat = path.stat()
    except OSError:
        return False
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    if key not in _cache:
        _cache[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    return _cache[key] == expected
