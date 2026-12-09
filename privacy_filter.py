"""Hide staff mobile numbers from everything the assistant shows or speaks.

The school's website prints department heads' 8-digit mobiles («Утас 9…»). The
reception gives visitors a teacher's school e-mail, not a phone, and this project never
shows, reads out or publishes staff mobiles (CLAUDE.md, 11/09). The mobiles printed on the
school's pages start with 8 or 9 (11/17 count: 12 numbers); the school's own line (+976 7577
7799) starts with 7, an office line in the older field tests with 6, and a year range
(«2025-2026») with 1 or 2, so those stay. A spaced or hyphenated number («9911-2233») is
hidden only after +976 or a phone label («Утасны дугаар:», «Холбоо барих:»), or in a list of
phone numbers that a phone word closes («7577-7799, 9911-2233, 8811-2233 утсаар лавлана»), so a
price range («8000-9000₮») stays. A value that is only a web address is left as it is.

12/09 code review #1 (the user chose «утас нуу»): the admission stored answer lists two numbers
starting with 8/9 after the school's line, closed by «утсаар»; they were shown. A case ending
(«99112233-д») and a label written without a space («Утас99112233») no longer keep a number visible.
"""
import re

HIDDEN = '[гар утсыг нуусан]'
_LABEL = r'(?:утас|утсаар|утсанд|утасны|залга\w*|холбоо\s+барих|phone|tel)'
# One 8/9 mobile, joined or split once; +976 before it belongs to it.
_ONE = r'(?:\+?976[\s-]?)?[89]\d{3}[\s-]?\d{4}'
_ONE_RE = re.compile(r'(?<!\d)' + _ONE + r'(?!\d)')
# Any 8-digit phone (the school's 7577-7799 too) and a list of them: «7577-7799, 9911-2233 ба 8811-2233».
_PHONE = r'(?:\+?976[\s-]?)?\d{4}[\s-]?\d{4}(?!\d)'
_SEP = r'(?:\s*[,;/]\s*(?:(?:ба|болон|эсвэл)\s+)?|\s+(?:ба|болон|эсвэл)\s+)'
_LIST = _PHONE + r'(?:' + _SEP + _PHONE + r')*'
# The list holds at least one 8/9 mobile (so MOBILE.search still means «a mobile is here»).
_HAS_MOBILE = r'(?=(?:' + _PHONE + _SEP + r')*' + _ONE + r'(?!\d))'
# After the number: not a letter or digit; a hyphen only before a case ending («99112233-д», «…-аас»).
_END = r'(?!\w)(?!-(?![А-ЯЁӨҮа-яёөү]))'
MOBILE = re.compile(
    # «Утас: 7577-7799, 9911-2233», «Утасны дугаар: 9900-1122», «Утас99112233»: a label, then a list of phones.
    r'(?<![\w.+-])' + _LABEL + r'[^\d\n]{0,20}' + _HAS_MOBILE + _LIST + _END
    # «…, 9911-2233, 8811-2233 утсаар лавлана»: a list of phones a phone word closes.
    + r'|(?<![\w.+-])' + _HAS_MOBILE + _LIST + r'(?=\s*[,;]?\s*(?:' + _LABEL + r'|дугаар))'
    # «+976 9911-2233», «99112233»; «99112233/88112233»: a slash may join two numbers; letters, dots, + may not.
    + r'|(?<![\w.+-])\+?976[\s-]?[89]\d{3}[\s-]?\d{4}' + _END
    + r'|(?<![\w.+-])[89]\d{7}' + _END, re.I)
_URL = re.compile(r'https?://\S*')


def _hide(match):
    # Keep the label and the other numbers of a list («Утас: 7577-7799, [гар утсыг нуусан]»); hide only the mobiles.
    return _ONE_RE.sub(HIDDEN, match.group())


def hide_mobiles(value):
    """The same value with every staff mobile number replaced; other values are unchanged."""
    if isinstance(value, str):
        if not re.search(r'[89]\d{3}', value) or _URL.fullmatch(value):
            return value
        return MOBILE.sub(_hide, value)
    if isinstance(value, dict):
        return {key: hide_mobiles(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(hide_mobiles(item) for item in value)
    return value
