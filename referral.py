"""Tell a visitor where to get information the system cannot give.

The training office asked (2026-11-09) that the reception assistant must not
stop at "not found": it should say where the information can be obtained.
This layer only adds a sentence to an unanswered result. It never writes an
answer, never guesses a fact, and only names a responsible office after the
school has approved the topic -> office table (`topic_offices.approved`).
"""
import json
import re
from pathlib import Path

CONFIG_PATH = 'config/referral.json'


def load_referral(root):
    """Return the referral settings, or None when missing, invalid or disabled."""
    try:
        data = json.loads((Path(root) / CONFIG_PATH).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    general = data.get('general') if isinstance(data, dict) else None
    if not data.get('enabled') or not isinstance(general, dict) or not general.get('text_mn'):
        return None
    return data


def load_topic_rules(root):
    """URL -> topic rules from the knowledge tree (same rules the data atlas uses)."""
    try:
        data = json.loads((Path(root) / 'config/knowledge-topics.json').read_text(encoding='utf-8'))
        return data.get('url_rules', [])
    except (OSError, ValueError):
        return []


def topic_of(url, rules):
    path = re.sub(r'^https?://[^/]+', '', str(url or '')).split('?')[0].rstrip('/') or '/'
    for rule in rules:
        if rule.get('exact_path') == path:
            return rule.get('topic_id')
    best = None
    for rule in rules:
        prefix = rule.get('path_prefix')
        if prefix and path.startswith(prefix) and (best is None or len(prefix) > len(best[0])):
            best = (prefix, rule.get('topic_id'))
    return best[1] if best else None


def _office(result, referral, rules, locate):
    offices = referral.get('topic_offices') or {}
    if offices.get('approved') is not True:
        return None
    for source in result.get('related_sources') or []:
        topic = topic_of(source.get('url'), rules)
        while topic:
            name = (offices.get('map') or {}).get(topic)
            if name:
                place = locate(name) if locate else None
                return name + (' (' + place + ')' if place else '')
            topic = topic.rpartition('.')[0]
    return None


def _question_rule(query, referral):
    """The first question_offices rule the question's own words match, or None."""
    offices = referral.get('question_offices') or {}
    if offices.get('enabled') is not True:
        return None
    text = str(query or '').lower()
    return next((rule for rule in offices.get('rules') or () if re.search(rule['pattern'], text)), None)


def _question_office(query, referral, locate):
    """Office named by the question's own words, e.g. «төлбөр» -> finance office.

    An unanswered result's related pages are often the wrong ones (a payment
    question retrieves the career page), so the question decides the topic.
    The first matching rule wins; a rule without an office (job applications)
    stops the search. An office is named only when the school's room table
    places it, so a missing table names nothing.
    """
    rule = _question_rule(query, referral) if locate else None
    if rule is None:
        return None
    # A place the room table does not hold may be written on the rule (11/23: «Ресепшн», 1-р давхар).
    place = (locate(rule['office']) or rule.get('place_mn')) if rule.get('office') else None
    # '' = the question's topic was found but names no office here: no page-topic guess.
    return rule['office'] + ' (' + place + ')' if place else ''


def reader_offices(referral):
    """{code: what it handles}: the offices the model that reads questions may name for a matter no text answers (12/28)."""
    rows = ((referral or {}).get('reader_offices') or {}).get('offices') or ()
    return {row['code']: (row['office'] + '. ' if row.get('office') else '') + row['handles'] for row in rows}


def _read_office(code, referral, locate):
    """The office behind a code of ``reader_offices`` with its place, '' for the general phone, None for no such code."""
    row = next((row for row in (referral.get('reader_offices') or {}).get('offices') or () if code and row['code'] == code), None)
    if row is None or not row['office']:
        return None if row is None else ''
    place = (locate(row['office']) if locate else None) or row.get('place_mn')
    return row['office'] + ' (' + place + ')' if place else None


def attach_referral(result, referral, *, rules=(), locate=None, read_office=''):
    """Add "where to ask" to a result that has no answer; answered results are unchanged, and so
    is a greeting, a thank-you or «Та хэн бэ?» (round 9: «Баярлалаа» got «ресепшний ажилтнаас асууна уу»).
    ``read_office``: the code of the office the reading of the question names; the words of the question decide without one."""
    if (not referral or result.get('answer') or result.get('clarification')
            or result.get('reason_code') in ('conversation_help', 'out_of_scope', 'reception_what_about', 'reception_which_class')):
        return result
    office = _read_office(read_office, referral, locate)
    if office is None:
        office = _question_office(result.get('query'), referral, locate)
    source = 'question' if office else None
    if office is None:
        office = _office(result, referral, rules, locate)
        source = 'source_topic' if office else None
    office = office or None
    general = referral['general']
    # A rule's own advice after the office («Ангийн багшдаа мөн мэдэгдээрэй.», 11/23).
    rule = (_question_rule(result.get('query'), referral) or {}) if source == 'question' else {}
    note = rule.get('note_mn') if office and office.startswith(str(rule.get('office') or '\0')) else None
    # «Лавлах газар: Санхүүгийн алба (8-р давхар, 804 тоот, ажлын цаг 08:00–17:00).» — the office name
    # stays in the nominative, so no case ending is guessed for a name the school wrote (11/22).
    text = ('Лавлах газар: ' + office + '. ' + (note.rstrip('.') + '. ' if note else '')
            + general.get('with_office_mn', general['text_mn']) if office else general['text_mn'])
    reviewed = bool(office) and ((referral.get('question_offices') or {}).get('reviewed') is True
                                 if source == 'question' else True)
    result['referral'] = dict(text=text, office=office, office_source=source, office_reviewed=reviewed,
                              source=general.get('source'))
    message = (result.get('message') or '').strip()
    if office and message.startswith(office.split(' (')[0]) and ' тоот' in message:
        # 12/23: «Сургалтын алба — тусдаа утасны дугаар бүртгэлд алга. Сургалтын алба: 4-р давхар, 406 тоот …» already
        # says where that office is; only the school's general phone and e-mail are added.
        text = general.get('with_office_mn', general['text_mn'])
        result['referral']['text'] = text       # the page shows it under the message: the office twice (12/25 review)
    result['message'] = (message + ' ' + text).strip()
    return result
