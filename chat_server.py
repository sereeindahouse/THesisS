"""ШМТК-ийн ухаалаг туслах — the chat server: one page, typed and spoken questions, sourced answers.

Loopback only (127.0.0.1). The page asks /api/route; every answer is taken from the stored school
sources (the website copy, the school's tables) by rag_runtime.ChatRAG, which writes no text of its
own. Speech goes through voice_runtime (Gemini transcription, online text-to-speech).

    python chat_server.py            ->  http://127.0.0.1:8780
"""
import argparse
import dataclasses
import json
import re
import secrets
import sqlite3
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from admin_panel import AdminError
from admin_site import MAX_BODY as ADMIN_BODY, AdminSite, COOKIE as ADMIN_COOKIE
from answer_contract import private_spoken_text
from answer_feedback import AnswerFeedback
from clarification_context import ClarificationConflict, ClarificationContext
from knowledge_view import KnowledgeView
from faq_intent import _topic_stems
from latin_query import same_looking, to_cyrillic, vocabulary_from
from privacy_filter import hide_mobiles
from project_policy import ContentUsePolicy
from question_log import QuestionLog
from dialogue_focus import DialogueFocus
from question_planner import SCHOOL_OVERVIEW_QUESTION, QuestionPlanner, compose as compose_parts, context_for
from question_router import credential_value_request, personal_record_request
from rag_runtime import ChatRAG
from referral import attach_referral, reader_offices
from safety_support import abuse_question, crisis_question
from spell_assist import fix_names, for_root, has_staff_cue
from sqlite_retrieval import ReadOnlyContentStore
from teacher_media import TeacherMedia, TeacherMediaError
import school_rules
import small_talk
import message_parts
import near_answer
import question_reader
import quicker
import table_questions
import talk_memory
import topic_talk
from voice_runtime import MAX_AUDIO_BYTES, VoiceRuntime, VoiceRuntimeError
from website_retrieval import WebsiteRetriever
import threading

ROUTE_SLOTS = threading.BoundedSemaphore(1)
READERS_LOCK = threading.Lock()
# Replies the question reader never looks at again: help lines, the staff's own words, one's own record, thanks.
SETTLED = frozenset(('safety_support', 'staff_answer', 'conversation_help', 'out_of_scope', 'credential_not_shared', 'person_not_recorded'))
QUICK_ACTS = frozenset(('бүтнээр нь', 'цааш нь'))      # the page's own buttons under an answer
# A table's reply that hangs on no person, class or day: a short message in a talk may mean another thing by the same words («хэзээ»
# after the retake got the office's hours, «харин компьютерийнх» after a programme the computer room, 12/28).
OFFICE_LOOKUPS = frozenset(('reception_service_lookup', 'reception_purpose_lookup', 'reception_office_staff', 'reception_office_note', 'reception_office_phone',
                            'reception_school_hours', 'reception_school_hours_weekend', 'reception_bell_schedule', 'reception_lunch_break',
                            'reception_term_dates', 'reception_term_break', 'reception_department_rooms', 'reception_post_no_room'))
# «Not found» replies that say something of their own about the matter; the others give way to the office and the near answers of a reading.
TELLS_WHY = frozenset(('clarify_staff_contact', 'rule_not_published', 'future_admission_round_not_published', 'foreign_applicant_admission_not_published'))
NOT_FOUND = 'Энэ талаар мэдээлэл олдсонгүй.'
NEAR_CHARS = 420             # of a stored answer that only helps
# «… хэнтэй холбогдож ярих вэ», «… хаана өгөх вэ»: the office that handles the matter is the answer.
WHOM_TO_SEE = re.compile(r'(?<!\w)(?:хэнтэй|хэнд|хэнээс|хаана|хаашаа|хаанаас|(?:аль|ямар)\s+(?:алба|албан|өрөө|хэлтэс|газар|ажилтан|ажилтн|хүн|хүмүүс)\w*|хэн\s+гэдэг\s+\w+)'
                         r'(?:[\s,]+\w+){0,3}?[\s,]+(?:уулз|ханд|өгөх|өгдөг|өгч|явуул|асуу|ярих|ярилц|холбогд|холбоо|очих|очиж|төлөх|төлдөг|бүртгүүл|авах|авдаг|гуйх|илгээх|мэдэгд|'
                         r'хүлээлгэ|хүргэ|тавих|хүсэх|гаргуул|үлдээ|хэлэх)\w*(?:[\s,]+\w+){0,4}\s*[?？.!]*$|(?<!\w)хэн\s+хариуц\w+(?:\s+\w+){0,2}\s*[?？.!]*$', re.I)
ASKS_MAIL = re.compile(r'(?<!\w)(?:и-?\s?мэйл|имэйл|мэйл|e-?mail|цахим\s+шуудан)', re.I)
# A day or a class a question names, that the tables' general wording of it does not hold («КУ-2 анги маргааш хэдэн цагт тардаг вэ»).
HOURS_TOLD = re.compile(r'(?:[Аа]жлын\s+цаг|цагийн\s+хооронд\s+ажилладаг)')
OWN_DAY = re.compile(r'(?<!\w)(?:өнөөдөр|маргааш|нөгөөдөр|өчигдөр|одоо|даваа|мягмар|лхагва|пүрэв|баасан|бямба|ням)', re.I)
# A holiday or an evening class is not what the tables' opening hours and timetable are about (12/29 review).
OTHER_TIME = re.compile(r'(?<!\w)(?:амралт|шинэ\s+жил|цагаан\s+сар|наад[аа]?м|баяр(?:ын|аар)?(?!\w)|оройн\s+(?:анги|хичээл|сургалт)|хэлний\s+курс|эчнээ|дамжаа|зуны\s+(?:анги|хичээл|сургалт)|мартын\s*8)', re.I)
OWN_CLASS = re.compile(r'(?<!\w)[а-яөүё]{2,3}\s?-\s?\d(?!\d)|(?<!\d)[1-5]\s?-?\s?(?:р|дугаар|дүгээр)\s+курс', re.I)
EXTRACTS = ('rag_generated', 'website_excerpt', 'official_website_extract')
ROSTERS = ('department_email_extract', 'department_roster_extract')
CRUMB = re.compile(r'(?:Ингэснээр|Ингэхдээ|Ингэж|Ийнхүү|Үүний|Үүнтэй|Үүнд|Түүнчлэн|Иймд|Тиймээс|Мөн)(?!\w)')      # a sentence out of the middle of a page
YES_FIRST = re.compile(r'^(?:Тийм|Болно|Үгүй|Болохгүй|Байна|Байгаа)[.!,]\s+(?=\S)')      # said of the stored question, not of the visitor's
# Replies sure enough to stand for a message read without the talk it is in (within_talk).
SURE_ANSWERS = frozenset(('official_website_stored_answer', 'source_bound_teacher_profile', 'website_section', 'grading_rule', 'school_rule_text'))
# A short message that only asks what to do, whom or where to call, after the help lines.
AFTER_CRISIS = re.compile(r'(?:(?:тэгээд|тэгвэл|за)\s+)?(?:(?:би|одоо)\s+){0,2}(?:(?:яах|юу\s+хийх)\s*'
                          r'(?:(?:ёстой|хэрэгтэй)(?:\s+юм)?\s*)?(?:вэ|бэ|уу)(?:\s+дээ)?|(?:утас\w*|дугаар)(?:\s+нь)?'
                          r'(?:\s+(?:хэд|юу)(?:\s+вэ)?)?|хэн\s+р[үу]{1,2}\s+залгах\s*вэ|хаашаа\s+залгах\s*вэ|'
                          r'хэнд(?:\s+(?:хандах|хэлэх))?\s*вэ|хаана(?:\s+очих)?\s*вэ|yaa?h\s*(?:ve|we|uu)|'
                          # 12/25: «би ганцаараа байна», «хэнтэй ярих вэ» after the lines were «олдсонгүй»
                          r'хэнтэй\s+(?:ярих|ярилцах|уулзах)\s*(?:вэ|бэ)|(?:би\s+)?ганцаараа\s+(?:байна|байгаа)(?:\s+(?:аа|шүү\s+дээ))?|'
                          r'(?:надад\s+)?тусла(?:ач|аарай|на\s+уу)|(?:би\s+)?айж\s+байна)\W*', re.I)
CRISIS_CONTEXT = 'амиа хорлох'
ABUSE_CONTEXT = 'намайг дээрэлхдэг'
# 12/25 review: «имэйл нь🙏» was one unknown word, so the talk's person was lost and the school's own e-mail shown.
EMOJI = re.compile('[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u20E3]+')


def without_emoji(text):
    """The words of a message without its emoji; a message of nothing else stays as it is."""
    words = ' '.join(re.sub(r'\s+(?=[?？!.,])', '', EMOJI.sub(' ', text)).split(' ')).strip()
    return re.sub(r' {2,}', ' ', words) if re.search(r'\w', words) else text


def shown_error(error, otherwise):
    """An error's own Mongolian text, or ``otherwise``: a library's English words mean nothing to a visitor (12/25)."""
    return str(error) if re.search('[А-Яа-яӨҮөү]', str(error)) else otherwise


# The day a question named, for the tables' clock while that question is answered (one thread per request).
ASKED_DAY = threading.local()


def school_clock():
    """Ulaanbaatar time, or the start of the day the question being answered asked about."""
    return getattr(ASKED_DAY, 'now', None) or datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)


def _day_word(label):
    """«12/23 (лхагва)» -> «лхагва гарагт»."""
    return label.split('(', 1)[1].rstrip(')') + ' гарагт'

ROOT = Path(__file__).resolve().parent
PORT = 8780
MAX_BODY = 8192
PAGE = 'web/index.html'
# 2026-12-09 (website report 3.4-8): the page script lives in its own file so the CSP can drop 'unsafe-inline'.
SCRIPT = 'web/app.js'
LOGO = 'web/logo.png'        # the school's own mark (12/26), on the entrance and both pages' headers
POST_PATHS = frozenset({'/api/route', '/api/conversation/reset', '/api/voice/transcribe', '/api/voice/speak',
                        '/api/voice/reset', '/api/voice/gemini/configure', '/api/voice/gemini/clear',
                        '/api/feedback'})


def _content_length(headers):
    """One bounded ASCII decimal Content-Length, or None."""
    lengths = headers.get_all('Content-Length', [])
    if len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,10}', lengths[0]):
        return None
    return int(lengths[0])


# 2026-12-09 (website report 3.4-2, 3.4-5, 3.4-6, 3.4-7): the public profile, off unless config/public-site.json
# enables it. Off: the local chat exactly as before. On: named hosts and origins only, and only the routes a visitor needs.
PUBLIC_CONFIG = 'config/public-site.json'
PUBLIC_FLAGS = ('voice', 'listen', 'teacher_media', 'dataset_tab', 'knowledge_panel')
PUBLIC_DEFAULTS = dict(enabled=False, hosts=[], origins=[], voice=False, listen=False, teacher_media=False,
                       dataset_tab=False, knowledge_panel=True, notice_version=None)
HOST_NAME = re.compile(r'[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?(?::[0-9]{1,5})?')
ORIGIN_NAME = re.compile(r'https?://[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?(?::[0-9]{1,5})?')


def load_public_site(root, override=None):
    """The public profile's settings; a damaged file stops the server instead of opening it wider (fail closed)."""
    settings = dict(PUBLIC_DEFAULTS)
    if override is not None:
        settings.update(override)
    else:
        file = Path(root) / PUBLIC_CONFIG
        if file.is_file():
            settings.update(json.loads(file.read_text(encoding='utf-8-sig')))
    if not all(isinstance(settings.get(key), bool) for key in ('enabled',) + PUBLIC_FLAGS):
        raise ValueError('public-site.json: enabled, voice, listen, teacher_media, dataset_tab, knowledge_panel are true/false.')
    hosts, origins = settings.get('hosts'), settings.get('origins')
    if not isinstance(hosts, list) or not all(isinstance(host, str) and HOST_NAME.fullmatch(host.lower()) for host in hosts):
        raise ValueError('public-site.json: hosts is a list of host names (optionally with :port).')
    if not isinstance(origins, list) or not all(isinstance(origin, str) and ORIGIN_NAME.fullmatch(origin.lower().rstrip('/'))
                                                for origin in origins):
        raise ValueError('public-site.json: origins is a list like "https://name.example".')
    notice = settings.get('notice_version')
    if notice is not None and (not isinstance(notice, str) or not 0 < len(notice) <= 64):
        raise ValueError('public-site.json: notice_version is a short text or null.')
    return dict(enabled=settings['enabled'], hosts=frozenset(host.lower() for host in hosts),
                origins=frozenset(origin.lower().rstrip('/') for origin in origins), notice_version=notice,
                **{key: settings[key] for key in PUBLIC_FLAGS})


def public_allows(method, path, public):
    """The public route policy (shared contract, 2026-12-09): key setup, data sets and teacher pictures never;
    the microphone, «Сонсох» and the knowledge panel only when the profile switches them on."""
    if method == 'GET':
        if path in {'/', '/app.js', '/logo.png', '/api/status'}:
            return True
        if path == '/api/knowledge':
            return public['knowledge_panel']
        if path == '/api/voice/gemini/session':
            return public['voice']
        if re.fullmatch(r'/api/voice/audio/[A-Za-z0-9_-]{1,64}', path):
            return public['listen']             # the spoken reply «Сонсох» plays
        return False
    if path in {'/api/route', '/api/conversation/reset', '/api/feedback'}:
        return True
    if path == '/api/voice/transcribe':
        return public['voice']
    if path == '/api/voice/speak':
        return public['listen']
    if path == '/api/voice/reset':
        return public['voice'] or public['listen']   # the page drops its own recordings and spoken replies
    return False


def _date_only(value):
    """«2026-11-20T…» -> «2026-11-20»; anything else -> None."""
    match = re.match(r'(\d{4}-\d{2}-\d{2})', value) if isinstance(value, str) else None
    return match.group(1) if match else None


class ChatHTTPServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        """2026-12-09 (question log report 3.11 step 3, website report 3.5): the standard handler prints the
        visitor's IP address and port with the traceback; «IP хадгалахгүй» must hold for this log too. One short
        line: the error's kind and where it happened, without the address and without the error text (it may quote
        the visitor's words)."""
        kind, _, trace = sys.exc_info()
        frames = traceback.extract_tb(trace) if trace is not None else []
        where = f' at {Path(frames[-1].filename).name}:{frames[-1].lineno}' if frames else ''
        try:
            sys.stderr.write(f'chat_server: a request failed ({kind.__name__ if kind else "error"}{where})\n')
        except (OSError, ValueError):
            pass


def beside_the_point(question, result, understood):
    """Whether sentences found on the site say too little of what was asked to be its answer. ``understood``: a whole question the model gave."""
    return (bool(result.get('answer')) and result.get('answer_kind') in EXTRACTS and result.get('reason_code') not in ROSTERS
            and (near_answer.thin(question, result['answer'])
                 or (understood or bool(CRUMB.match(result['answer']))) and near_answer.no_act(question, result['answer'])
                 or near_answer.weighs_nothing(question, result['answer'])))


SAY_AGAIN = re.compile(r'(?:дахи|давт|хэл|товч|богин|хураанг|энгийн|юм|гэ(?:л|э|ж|сэн)|ойлго|түрүүн|нөгөө|одоо|тайлбарл|бич)\w*|\?')


def of_another_matter(said, question, answer):
    """Whether «… дахиад хэлээч» names something that the reply just before never spoke of: «нөгөө унасан хичээлийн талаар хэнтэй уулзах вэ
    дахиад хэлээч» got the library's hours a second time (1/2)."""
    left = near_answer.unsaid(said, dict(question=question, answer=answer))
    return any(not SAY_AGAIN.fullmatch(word) for word in left)


def with_holiday(result, said, rag):
    """The opening hours told for a day that the law makes a holiday say so: «өнөөдөр сургууль хэдэн цаг хүртэл» on New Year's Day got
    «08:00–17:00» alone (1/1), because the tables are asked without the day."""
    told, answer = getattr(getattr(rag, 'reception', None), 'holiday_told', None), result.get('answer')
    clock = getattr(rag, 'reception_clock', None)
    if told is None or clock is None or not isinstance(answer, str) or re.search(r'баярын өдөр|(?<!\w)бямба,? \d|\(бямба|\(ням|ажлын өдөр:', answer) or not HOURS_TOLD.search(answer):
        return result
    holiday = told(said, clock())
    if 'ням гарагийн ажлын цагийн мэдээлэл алга' in answer:      # said already; that today is such a day is not
        holiday = holiday.replace('; бямба, ням гарагийн ажлын цагийн мэдээлэл алга.', '.')
    return dict(result, answer=answer.rstrip() + '\n' + holiday) if holiday else result


def tells_why(result):
    """Whether a reply without an answer says something about the matter itself, not only that nothing was found."""
    reason = str(result.get('reason_code') or '')
    return (reason in SETTLED or reason in TELLS_WHY or reason.startswith(('reception_', 'personal_'))
            or reason == 'not_recorded' and not str(result.get('message') or '').startswith(NOT_FOUND)
            # «Сургалтын төлбөрийг сараар хувааж төлөх хуваарь олдсонгүй», but not the lines about what this search found
            or reason == 'requested_attribute_not_supported' and 'энэ хайлтаар' not in str(result.get('message') or '').casefold())


def content_databases(root):
    """(school content database, website database, release token or None).

    A published content release, when the project keeps one, is the source; otherwise the two
    databases stored with the project (the chat-only copy holds just these two). Read once, when the
    server starts: after a release is published or rolled back, restart this server. A damaged
    active release is not replaced by something else — resolve() raises and the server does not start."""
    root = Path(root)
    if (root / 'runtime/content-releases/active.json').is_file():
        from content_release import ContentReleaseManager
        active = ContentReleaseManager(root).resolve()
        if active is not None:
            return Path(active['content_database']), Path(active['website_database']), active['activation_token']
    return root / 'runtime/content.db', root / 'CORE/database/website.db', None


PROGRAMMES_LIST = 'faq.admission.programs.2026'
# Table replies that found nothing; any other without an «answer» says what is known (an office's e-mails for its phone).
TABLES_FAILED = frozenset({'reception_lookup_missing', 'reception_timetable_where', 'reception_teacher_not_found', 'reception_room_not_found',
                           'reception_room_unknown', 'reception_group_required', 'reception_what_about', 'reception_data_unavailable'})


def make_server(*, port=PORT, project_root=None, voice_service=None, rag_service=None, teacher_service=None,
                public_site=None, question_log_service=None, feedback_service=None, clarification_service=None, reader_service=None):
    """Bind loopback only, also with the public profile (website report 3.4-14: a proxy in front, never 0.0.0.0);
    the content databases are opened read-only for each request."""
    root = Path(project_root or ROOT).resolve()
    public = load_public_site(root, public_site)
    database, website_database, release_token = content_databases(root)
    voice = voice_service if voice_service is not None else VoiceRuntime(root)
    content_policy = ContentUsePolicy(root)
    # The school is in Ulaanbaatar (UTC+8, no DST): timetable answers need the real date and time.
    rag = rag_service if rag_service is not None else ChatRAG(
        root, content_policy, retriever=quicker.speed_up(WebsiteRetriever(root=root, database=website_database)),
        reception_clock=school_clock)
    clarification_context = clarification_service if clarification_service is not None else ClarificationContext()
    talks = talk_memory.TalkMemory()
    teachers = teacher_service if teacher_service is not None else TeacherMedia(root)
    gemini_token = secrets.token_urlsafe(32)
    # The knowledge tree beside the chat (11/26): counts and placement only; it never changes an answer.
    def knowledge_of(reception):
        try:
            view = KnowledgeView(root, website_database, database,
                                 getattr(reception, 'tables', None) if getattr(reception, 'enabled', False) else None)
            return view, dict(tree=view.tree(), datasets=view.datasets())
        except Exception:
            return None, dict(tree=[], datasets=[])
    # 2026-12-27, the user's decision: a language model may read what a visitor means; it writes no answer (question_reader.py).
    def known_questions():
        """The stored questions with their answers, then those the school's tables answer (table_questions.py), without one."""
        try:
            stored = [(faq_id, faq['question'], faq['answer'], tuple(faq.get('question_aliases') or ())) for faq_id, faq in sorted(rag._stored_faqs(database, None).items())]
        except (AttributeError, sqlite3.Error, OSError, ValueError, KeyError, TypeError):
            stored = []
        return stored + table_offers()

    def table_offers():
        source = getattr(rag, 'reception', None)
        tables, planner = getattr(source, 'tables', None), getattr(rag, 'question_planner', None)
        if tables is None or not getattr(source, 'enabled', False):
            return []
        kept = getattr(rag, '_table_offers', None)
        if kept is not None:
            return kept
        if planner is None:
            planner = keep_reader('question_planner', QuestionPlanner.from_config(root, source), source)

        def answers(query):
            plan = planner.plan(query) if planner.enabled else dict(changed=False)
            told = source.answer(plan['parts'][0]['query'] if plan['changed'] and not plan['compound'] else query,
                                 now=rag.reception_clock() if rag.reception_clock else None) or {}
            return bool(told.get('answer')) or told.get('reason_code') == 'reception_office_note'
        return keep_reader('_table_offers', table_questions.offered(tables, answers), source)

    def staff_names():
        return [person.name for person in getattr(getattr(getattr(rag, 'reception', None), 'tables', None), 'staff', None) or ()]
    if reader_service is not None:
        reader = reader_service
    elif public['enabled']:
        reader = question_reader.QuestionReader()       # the public site sends nothing out until the school agrees
    else:
        reader = question_reader.QuestionReader.from_config(root)
    reader.known, reader.people, reader.offices = known_questions, staff_names, lambda: reader_offices(getattr(rag, 'referral', None))
    # Visitors' questions without who asked them (question_log.py); off unless config/question-log.json enables it.
    if question_log_service is not None:
        question_log = question_log_service
    else:
        try:
            question_log = QuestionLog.from_config(root, outbound_text=getattr(reader, 'on', reader.enabled))
        except (OSError, ValueError):
            question_log = QuestionLog(root / 'runtime/question-log/questions.sqlite3', enabled=False)
    # 2026-12-21 (board U1214-2, U1214-3): «Тус болсон уу?» and «буруу / дутуу» under an answer, a week's count only.
    if feedback_service is not None:
        feedback = feedback_service
    else:
        try:
            feedback = AnswerFeedback.from_config(root)
        except (OSError, ValueError, sqlite3.Error):
            feedback = AnswerFeedback(root / 'runtime/question-log/feedback.sqlite3', enabled=False)

    # 2026-12-24 (board A1217-7): the staff page. Its published tables stand in for the imported ones, and its answers
    # come first. The public profile gives the same answers but has no staff page (public_allows).
    imported = getattr(rag, 'reception', None)
    admin = AdminSite(root, log=question_log, feedback=feedback, speech=getattr(voice, 'gemini', None))

    def keep_reader(name, reader, source):
        """Keep what was read from the tables for the next question, unless newer ones were published meanwhile."""
        with READERS_LOCK:
            if getattr(rag, 'reception', None) is source:
                setattr(rag, name, reader)
        return reader

    publishing = threading.Lock()

    def use_published():
        nonlocal knowledge, knowledge_payload
        # One at a time from reading to showing: of two saves made together the later one is what stays (12/25 review).
        with publishing:
            made = admin.store.over(imported)
            view, payload = knowledge_of(made)
            with ROUTE_SLOTS:                       # between two questions, never in the middle of one
                if made is not None:
                    rag.reception = made
                with READERS_LOCK:
                    rag.question_planner = rag._latin_vocabulary = rag._dialogue_focus = rag._gaps = rag._table_offers = None      # all hold names from the tables
                knowledge, knowledge_payload = view, payload
    knowledge, knowledge_payload = None, None
    if not hasattr(imported, 'tables'):
        knowledge, knowledge_payload = knowledge_of(imported)
    else:
        use_published()
    admin.reload = use_published

    def question_log_state():
        """What the page needs for its notice line (question log report 3.5 (a)); nothing when the log is off."""
        # 2026-12-09: after delete_by the log stays enabled (so purge runs) but records nothing; the page must not
        # go on saying questions are counted.
        if not getattr(question_log, 'recording', getattr(question_log, 'enabled', False)):
            return {'enabled': False}
        delete_by = getattr(question_log, 'delete_by', None)
        review = getattr(question_log, 'review_queue', False) is True
        return {'enabled': True, 'review_queue': review,
                'review_days': getattr(question_log, 'review_days', None) if review else None,
                'delete_by': delete_by.isoformat() if hasattr(delete_by, 'isoformat') else None,
                'notice_version': public['notice_version']}

    def public_state():
        """The small block the page reads to hide what the public profile does not offer."""
        if not public['enabled']:
            return {'enabled': False}
        return dict(enabled=True, key_box=False, **{key: public[key] for key in PUBLIC_FLAGS})

    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = 'nmct', ''        # which server and Python this is, is nobody's business (12/25)
        timeout = 30        # a client that stops mid-request is dropped (12/17 audit: held open past 35 s)
        protocol_version = 'HTTP/1.1'

        def log_message(self, *args):
            pass

        def send_data(self, code, body, content_type, cookie=None):
            self.send_response(code)
            self.send_header('Content-Type', content_type)
            if self.close_connection:
                self.send_header('Connection', 'close')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            if cookie is not None:
                self.send_header('Set-Cookie', cookie)
            self.send_header('X-Content-Type-Options', 'nosniff')
            # Public profile (website report 3.4-6): the page's own requests carry a Referer, the check's fallback when
            # a request has no Origin; links to other sites still get none.
            self.send_header('Referrer-Policy', 'same-origin' if public['enabled'] else 'no-referrer')
            self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
            # 2026-12-09 (website report 3.4-8): no inline script any more (web/app.js), so script-src is 'self' only.
            self.send_header('Content-Security-Policy',
                             "default-src 'self'; script-src 'self'; "
                             "style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
                             "media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, code, value):
            # Staff mobiles printed on the website never leave the server. A visitor's own transcript
            # goes back unchanged: its lineage is checked against it later.
            if urlsplit(self.path).path != '/api/voice/transcribe':
                value = hide_mobiles(value)
            self.send_data(code, json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8'),
                           'application/json; charset=utf-8')

        def error(self, code, message):
            self.close_connection = True
            # A close with unread incoming bytes can lose the JSON response through a TCP reset
            # (seen on Windows): discard a small, explicitly framed remainder, never parse it.
            length = _content_length(self.headers)
            if (self.command == 'POST' and length is not None
                    and not self.headers.get_all('Transfer-Encoding', [])):
                remaining = length - getattr(self, '_body_bytes_read', 0)
                if 0 < remaining <= 65536:
                    try:
                        self.connection.settimeout(0.25)
                        self.rfile.read(remaining)
                    except (OSError, TimeoutError):
                        pass
            self.send_json(code, {'error': message})

        def local_request(self, *, navigation=False):
            """Only this machine's own page may call the server (public profile: also the named site's page)."""
            port_number = self.server.server_address[1]
            origins = {f'http://127.0.0.1:{port_number}', f'http://localhost:{port_number}'}
            hosts = {origin[len('http://'):] for origin in origins}
            if not public['enabled']:
                if self.headers.get('Host') not in hosts:
                    return False
                if self.headers.get('Sec-Fetch-Site') == 'cross-site' and not navigation:
                    return False
                origin = self.headers.get('Origin')
                return not origin or origin in origins
            # 2026-12-09, public profile (website report 3.4-5, 3.4-6): the Host allow-list keeps DNS rebinding out;
            # a POST must show where it came from: its Origin, or its Referer when a browser sent no Origin.
            if (self.headers.get('Host') or '').lower() not in hosts | public['hosts']:
                return False
            if self.headers.get('Sec-Fetch-Site') == 'cross-site' and not navigation:
                return False
            allowed = origins | public['origins']
            origin = self.headers.get('Origin')
            if origin is not None:
                return origin.lower().rstrip('/') in allowed
            if self.command != 'POST':
                return True
            referer = urlsplit(self.headers.get('Referer') or '')
            return bool(referer.scheme and referer.netloc) and f'{referer.scheme}://{referer.netloc}'.lower() in allowed

        def admin_reply(self, path, body=None):
            """One request of the staff page; ``body`` is None for a GET."""
            try:
                if body is None and not path.startswith('/api/'):
                    data, kind = admin.file(path)
                    return self.send_data(200, data, kind)
                if body is None:
                    value, token = admin.get(path, self.headers), None
                else:
                    value, token = admin.post(path, self.headers, body)
            except AdminError as error:
                return self.error(error.status, str(error))
            cookie = None if token is None else (f'{ADMIN_COOKIE}={token}; Path=/api/admin; HttpOnly; SameSite=Strict; '
                                                 f'Max-Age={8 * 3600 if token else 0}')
            return self.send_data(200, json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8'),
                                  'application/json; charset=utf-8', cookie)

        def staff_answer(self, query):
            """What the school's staff wrote for exactly this question (admin_panel.StaffAnswers), or None."""
            entry = None if crisis_question(query) or personal_record_request(query) or credential_value_request(query) \
                else admin.answers.find(query)
            if entry is None:
                return None
            result = content_policy.route(database, query, allow_draft=False)
            result.update(query=query, route='A', answer=entry['answer'], message='', generated=False, llm_calls=0,
                          answer_kind='staff_answer', reason_code='staff_answer', related_sources=[], suggestions=[],
                          clarification=None, referral=None,
                          citations=[dict(document_id='staff-answer', version=1, title=entry['source'],
                                          source_url_or_filename='school-document:staff-answer', locator='',
                                          retrieved_at=entry['at'], approval_status='approved')])
            return rag._remember(result, False)

        def not_recorded(self, query, topic):
            """A matter none of the school's texts speaks of (topic_talk.Gaps, 12/24): «not found» and the office to ask."""
            gaps = getattr(rag, '_gaps', None)
            if gaps is None:
                texts = []
                for path in (database, website_database):
                    try:
                        texts += topic_talk.texts_of(path)
                    except (sqlite3.Error, TypeError):
                        pass
                source = getattr(rag, 'reception', None)
                gaps = keep_reader('_gaps', topic_talk.Gaps(texts, getattr(source, 'tables', None)), source)
            gap = gaps.find(query, topic)
            if gap is None:
                return None
            if gap['hint'] and re.search(r'(?:(?:хэнд|хаана|хаашаа)\s+ханд|хэнтэй\s+(?:уулз|холбогд|ярих|ярилц))', query.casefold()) and hasattr(rag, '_who_to_ask'):
                office = rag._who_to_ask(database, query, gap['hint'], False, pattern=re.compile(''))
                if office is not None:
                    return office
            result = content_policy.route(database, 'асуулт', allow_draft=False)
            result.update(query=gap['hint'], route='E', answer=None, generated=False, llm_calls=0, reason_code=gap.get('reason') or 'not_recorded',
                          message=gap['message'], suggestions=[], citations=[], related_sources=[], exact_matches=[],
                          clarification=None, referral=None)
            if getattr(rag, 'referral', None):
                result = attach_referral(result, rag.referral, locate=rag._office_place)
            result['query'] = query
            return rag._remember(result, False)

        def wordless(self, query, message='Асуултаа үгээр бичнэ үү. Жишээ нь: «Сургалтын алба хаана байдаг вэ?»'):
            """«???», an emoji: the retriever refuses it with an English error; the visitor is asked to write words (12/24).
            Also «цаг», «дараа нь» with nothing before it."""
            result = content_policy.route(database, 'асуулт', allow_draft=False)
            result.update(query=query, route='D', answer=None, generated=False, llm_calls=0, reason_code='no_words',
                          message=message, suggestions=[],
                          citations=[], related_sources=[], exact_matches=[], clarification=None, referral=None)
            return rag._remember(result, False)

        def talk_so_far(self, ids):
            """The replies this page shows, with the texts they were taken from (talk_memory.py); None before the first."""
            entries = talks.talk(ids)
            if not entries:
                return None
            index = getattr(rag, '_section_index', lambda: None)()
            try:
                faqs = rag._stored_faqs(database, None)
            except (AttributeError, sqlite3.Error, ValueError, TypeError):
                faqs = {}
            return talk_memory.Talk(entries, list(getattr(index, 'sections', ()) or ()) + list(getattr(index, 'documents', ()) or ()), faqs)

        def rule_answer(self, query, said):
            """A rule asked for by its name, whole, or how students are graded (school_rules.py); None for another question."""
            if personal_record_request(query):
                return None
            index = getattr(rag, '_section_index', lambda: None)()
            rules = getattr(rag, '_school_rules', None)
            if rules is None or getattr(rules, 'of', None) is not index:
                rules = school_rules.Rules(getattr(index, 'documents', ()) or ())
                rules.of, rag._school_rules = index, rules
            place = rag._office_place('Сургалтын алба') if hasattr(rag, '_office_place') else None
            graded = said is not None and said.about is not None and said.about.reason == 'grading_rule'
            cited = [citation.get('source_url_or_filename') for entry in ([said.about, *reversed(said.answered[-3:])] if said is not None else ())
                     if entry is not None for citation in entry.citations]
            told = None if re.search(r'(?<!\w)дүн\w*\s+(?:нь\s+)?(?:хаанаас|хаана|яаж)\s+(?:хар|үз|мэд)|(?<!\w)(?:буруу|алдаатай)\s+(?:байвал|гарвал|гарсан|тавьсан)', query.casefold()) else rules.find(query, graded=graded, office=f'Сургалтын алба ({place})' if place else 'Сургалтын алба', cited=cited,
                               admission=said is not None and said.last is not None and said.last.focus.get('topic') == 'admission')
            if told is None:
                return None
            whole = told.get('whole') or ''
            answer = told.get('answer') or (talk_memory._cut(whole)[0] if whole else None)
            result = content_policy.route(database, 'асуулт', allow_draft=False)
            result.update(query=query, route='B' if answer else 'D', answer=answer, message=told.get('message') or '', generated=False, llm_calls=0,
                          reason_code=told['reason'], answer_kind='rule_text' if answer else None, citations=told.get('citations') or [],
                          related_sources=[], exact_matches=[], clarification=None, referral=None, suggestions=told.get('offers') or [])
            if whole:
                result['talk_whole'] = whole
                result['more'] = 'Бүтнээр нь' if told.get('answer') else 'Цааш нь' if len(whole) > len(answer) else None
            return rag._remember(result, False)

        def small_reply(self, kind, query):
            """The reply to a message that asks nothing of the school's texts (small_talk.py), with the school's own phone and hours."""
            tables, clock = getattr(getattr(rag, 'reception', None), 'tables', None), getattr(rag, 'reception_clock', None)
            hours = str(getattr(tables, 'school_hours', '') or '') if tables is not None else ''
            now = rag.reception._hours_at((None, 'now', False), clock(), hours) if hours and clock is not None and hasattr(rag.reception, '_hours_at') else ''
            general = (getattr(rag, 'referral', None) or {}).get('general') or {}
            text = small_talk.reply(kind, contact=general.get('with_office_mn', ''), hours=hours, now=now, scope=ChatRAG.SCOPE_MESSAGE)
            result = self.wordless(query, text)
            result['reason_code'] = 'out_of_scope' if kind == 'outside' else 'conversation_help'
            if kind in ('hello', 'abilities', 'robot_abilities', 'outside'):
                result['suggestions'] = list(ChatRAG.SUGGESTIONS)
            return rag._remember(result, False)

        def named_place(self, result, question):
            """The card of the office a message names itself, when it only asks whether there is one («хүүхэд өвдвөл эмч байдаг уу») or which
            room it is («бичиг санхүүд өгөх ёстой, ямар өрөө вэ»): both got «олдсонгүй» with that very office behind it (12/31)."""
            referral = result.get('referral') or {}
            office = str(referral.get('office') or '')
            if result.get('answer') or not office or referral.get('office_source') != 'question':
                return None
            named = r'(?<!\w)' + re.escape(office.split()[0][:5].casefold()) + r'\w*'
            if not re.search(named + r'(?:\s+(?:алба|төв|сан|зүйч)\w*)?\s+(?:гэж\s+)?(?:байдаг|бий|байгаа)\s+(?:уу|юу)\s*[?.!]*$|'
                             + named + r'.*(?<!\w)(?:ямар|аль|хэдэн|хэддүгээр)\s+(?:өрөө|давхар|тоот)\w*(?:\s+байдаг)?(?:\s+(?:вэ|бэ))?\s*[?.!]*$', question.casefold()):
                return None
            told, _ = self.one_message(dict(query=office.split(' (')[0] + ' хаана байдаг вэ?', no_log=True))
            if not told.get('answer') or not str(told.get('reason_code')).startswith('reception_'):
                return None
            return rag._remember(dict(told, query=question), False)

        def which_programme(self, query):
            """The five programmes in the school's own words for «аль мэргэжил тохирох вэ» (near_answer.of_the_choice); None for another question."""
            if not near_answer.of_the_choice(query, '• а\n• б\n• в'):
                return None
            told = rag.stored_answer(database, 'faq.admission.programs.2026', query)
            text = near_answer.of_the_choice(query, (told or {}).get('answer'))
            return rag._remember(dict(told, query=query, answer=text, reason_code='programmes_compared'), False) if text else None

        def two_programmes(self, query):
            """What the school says of each of two programmes, for «… хоёрын ялгаа юу вэ» (near_answer.compared); None for another question."""
            try:
                stored = rag._stored_faqs(database, None)
            except (AttributeError, sqlite3.Error, OSError, ValueError, KeyError):
                return None
            text, used = near_answer.compared(query, stored)
            told = [rag.stored_answer(database, faq_id, query) for faq_id in used]
            if not text or not all(told):
                return None
            result = dict(told[0], answer=text, answer_faq_id=None, reason_code='programmes_compared',
                          citations=[citation for one in told for citation in one.get('citations') or ()])
            result.pop('unsaid', None)
            return rag._remember(result, False)

        def talk_reply(self, query, done, said):
            """What a message about an earlier answer gets: that answer's own text or its source's, never a search."""
            about, answer = done.get('of'), done.get('answer')
            if answer and done.get('item'):
                # «2 дахь нь юу вэ»: the item, and what the school's texts say of it when it has an answer of its own.
                with ROUTE_SLOTS:
                    told = rag.route(database, talk_memory.about_item(done['item']), allow_draft=False)
                if (told.get('answer') and told.get('reason_code') in ('official_website_stored_answer', 'website_section')
                        and talk_memory.names(done['item'], told['answer']) and not talk_memory.same_text(told['answer'], about.whole or about.text)):
                    answer = answer + '\n\n' + told['answer']
                    done = dict(done, citations=(done.get('citations') or []) + (told.get('citations') or []))
            result = content_policy.route(database, 'асуулт', allow_draft=False)
            result.update(query=query, route='B' if answer else 'D', answer=answer or None, message=done.get('note') or done.get('message') or '',
                          generated=False, llm_calls=0, reason_code='talk_answer' if answer else 'talk_message',
                          answer_kind='talk_answer' if answer else None, citations=done.get('citations') or [], related_sources=[],
                          exact_matches=[], clarification=None, referral=None, suggestions=list(done.get('offers') or [])[:3])
            if done.get('refer') and getattr(rag, 'referral', None):
                result['query'] = done['refer']
                result = attach_referral(result, rag.referral, rules=rag.topic_rules, locate=rag._office_place)
                result['query'] = query
            if about is not None:
                result['talk_about'] = about
                if done.get('piece'):
                    about.shown.append(done['piece'])
            if done.get('more'):
                result['more'] = done['more']
            return rag._remember(result, False)

        def within_talk(self, result, question, said, apart=None):
            """A follow-up the search could not answer, or answered with the very text just shown: the lines of the talk's own
            answers and sources that say what is asked. Nothing narrower than the same text: said plainly, not repeated."""
            reason, answer = str(result.get('reason_code') or ''), result.get('answer')
            office = said.office_of(question)
            if office and apart is not None:
                weekend = re.search(r'(?<!\w)(?:бямба|ням)', question.casefold())      # the hours of an office are of weekdays
                place = apart('Сургууль бямба гарагт ажилладаг уу?' if weekend and talk_memory.when_open(question)
                              else f'{office} хэдэн цагт ажилладаг вэ?' if talk_memory.when_open(question) else f'{office} хаана байдаг вэ?')
                if place is not None and place.get('answer'):
                    place['query'] = question
                    return place
            told = self.of_the_talk(result, question, said)
            if told is not None:
                told['settled'] = True
                return told
            named = next((item for item in (re.sub(r'\s*\(.*', '', one.item) for one in reversed(said.entries[-4:])) if item.endswith('инженер')), None)
            if named and apart is not None and re.search(r'эрхлэгч|(?<!\w)багш', question.casefold()) and re.search(r'(?<!\w)хэн(?!\w)', question.casefold()):
                # «2 дахь нь юу вэ» → «тэнхимийн эрхлэгч нь хэн бэ»: the head of that one, with the room for the next question.
                alone = apart(f'{named}ийн тэнхимийн ' + re.sub(r'(?<!\w)(?:тэнх\w*|нь|харин|тэгвэл|тэгээд)(?!\w)\s*', '', question.casefold()).strip())
                if alone is not None and alone.get('answer'):
                    alone['query'] = question
                    return alone
            if reason in ('safety_support', 'conversation_help', 'out_of_scope', 'staff_answer', 'talk_answer', 'talk_message', 'no_words',
                          'grading_rule', 'school_rule_text', 'rule_not_published') \
                    or reason.startswith('personal_') or reason.startswith('reception_') and (answer or reason not in TABLES_FAILED):
                return result
            again = next((one for one in reversed(said.answered[-6:]) if answer and talk_memory.same_text(one.whole or one.text, answer)), None)
            weak = result.get('answer_kind') in ('rag_generated', 'official_website_extract', 'website_excerpt') and len(question.split()) <= 7
            if answer and again is None and not weak:
                return result
            if again is not None and (talk_memory.plain(question) in (talk_memory.plain(again.asked), talk_memory.plain(again.read))
                                      or talk_memory.asks_if_possible(question)
                                      or result.get('answer_faq_id') and getattr(rag, 'names_stored_answer', lambda *_: False)(database, question)):
                return result                   # «Ижил хөтөлбөртэй юу» is a wording of that very answer
            hit = said.point(question)
            if hit is not None:
                lines = hit['lines']
                text = '\n'.join(([hit['header']] if hit['header'] else []) + (lines if len(lines) == 1 else ['• ' + line for line in lines]))
                narrowed = self.talk_reply(question, dict(answer=text, citations=hit['citations'], of=hit['entry'], note=hit['note']), said)
                narrowed['talk_whole'] = hit['entry'].whole or hit['entry'].text
                return narrowed
            if again is not None and not said.covers(again, question):
                # The talk's subject pulled the search back to the same text: the message alone may be a question of its own
                # («дараагийн улирал хэзээ эхлэх вэ» after the credits).
                alone = self.read_apart(question, said, apart)
                if alone is not None:
                    return alone
                return self.talk_reply(question, dict(message='Дээрх хариултад байгаагаас өөр мэдээлэл олдсонгүй.', of=again,
                                                      refer=question if talk_memory._nouns(question)[0] else again.read or again.asked), said)
            if answer and weak and said.strange(question, answer):
                # «тэр нь хэдэн төгрөг өгдөг вэ» after Monbusho found the amount of another company's scholarship.
                about = said.about if said.last.act else said.last
                alone = self.read_apart(question, said, apart)
                if alone is not None:
                    return alone
                return self.talk_reply(question, dict(message=(f'«{about.asked.rstrip("?？ ")}» гэдэгтэй холбоотой энэ' if about.answered else 'Энэ')
                                                      + ' асуултын хариу сургуулийн мэдээлэлд алга.', of=about, refer=about.asked), said)
            if not answer and reason not in ('no_words', 'clarify_topic'):
                return self.read_apart(question, said, apart) or result
            return result

        def of_the_talk(self, result, question, said):
            """Follow-ups whose words alone find a sure answer about something else (12/26): «олимпиадаар бол хэдэн хувь» after the
            discounts, «механик нь» after the internships in Japan, «төлбөртэй юу тэр» after the psychologist."""
            last, plain = said.last, talk_memory.plain(question)
            if last is not None and not last.answered and last.focus.get('topic') == 'dormitory' and result.get('answer') and re.search(
                    r'(?<!\w)(?:тэр|тэрний|түүний|тэдний|тэнд|нь)(?!\w)', plain) and 'дотуур байр' not in result['answer'].casefold():
                return self.nothing_found(question, office='дотуур байр')      # «түүний сарын төлбөр» of the dormitory is not the tuition
            if last is None or not last.answered or len(plain.split()) > 9:
                return None
            body = last.whole or last.text
            # A reply to two questions, or one that said the exact thing was not found, says no «Тийм» (12/30 review).
            plainly = not last.table and not last.reason.startswith('compound_parts') and last.reason != 'related_answer'
            possible = talk_memory.it_is_possible(body) if plainly and talk_memory.asks_if_possible(question) else None
            if possible:                        # «Япон руу бүх хүүхдээ явуулдаг уу» → «тийм боломж байгаа юу»
                return dict(self.talk_reply(question, dict(answer=possible, citations=last.citations, of=last), said), talk_whole=body)
            grade = re.search(r'(?<!\w)(\d{1,2})\s*-?\s*(?:р|дугаар|дүгээр)?\s*анги', plain)
            if grade and not last.table and re.search(r'(?<!\w)(?:оролц|орж|орох|болох)', plain) and last.focus.get('topic') == 'olympiad':
                lines = [talk_memory._bare_line(line) for line in body.split('\n') if re.search(r'\d{1,2}\s*-?\s*р\s+анг\w+\s+сурагч', line.casefold())]
                if lines:                       # «10р анги оролцож болох уу» after «… 9-р ангийн сурагчдад зориулж …»
                    return self.talk_reply(question, dict(answer=lines[0], citations=last.citations, of=last), said)
            if len(plain.split()) > 7:
                return None
            if not last.table and re.search(r'(?<!\w)хувь', plain) and '%' in body:
                hit = said.point(question, [last], sources=False)
                if hit is not None and any('%' in line for line in hit['lines']):
                    return self.talk_reply(question, dict(answer='\n'.join(hit['lines']), citations=hit['citations'], of=last), said)
            every = re.fullmatch(r'(?:тэр\s+)?(?:нэг\s+|жил\s+(?:болгон|бүр)|жилдээ|сар\s+(?:болгон|бүр)|сардаа|улирал\s+(?:болгон|бүр)|улиралдаа)(?:\w+\s*)?(?:\s+(?:тийм|төлөх|төлдөг|уу|үү|юу|юм|тэр|нь))*', plain)
            if every and not last.table:        # «жил болгон тийм үү тэр» after the fee
                lines = [talk_memory._bare_line(line) for line in body.split('\n') if re.search(r'(?<!\w)(?:жилд|жилийн|сард|сарын|улирл\w*)(?!\w)', line.casefold())
                         and re.search(r'\d[\d,. ]*\s*(?:төгрөг|₮|¥|ам\.?\s*доллар)', line)]
                if lines:
                    return self.talk_reply(question, dict(answer='\n'.join(lines[:2]), citations=last.citations, of=last), said)
            if re.fullmatch(r'(?:тэр\s+)?(?:хаана|хаашаа|аль\s+сургуульд|аль\s+сургууль)(?:\s+(?:вэ|бэ|юм))*', plain) and not last.table:
                lines = [talk_memory._bare_line(line) for line in body.split('\n') if re.search(r'(?<!\w)(?:их|дээд)\s+сургуул', line.casefold())]
                if lines:                       # «дараа нь бакалавр болж болох уу» → «хаана»
                    return self.talk_reply(question, dict(answer='\n'.join(lines[:3]), citations=last.citations, of=last), said)
            field = re.fullmatch(r'(?:харин\s+|тэгвэл\s+)?((?:компь?ютер|механик|барилг|цахилгаан|хими)\w*)(?:\s+(?:нь|чна|бол|чинь|яах|юу|байна|байгаа|гэсэн|үг|вэ|бэ|юм))*', plain)
            if field and re.search(r'дадлаг|компани|тэтгэлэг|(?<!\w)япон', ' '.join(one.asked + ' ' + one.read for one in said.answered[-2:]).casefold()) and hasattr(rag, 'nearest_stored'):
                unit = next((name for key, name in (('комп', 'компьютерын'), ('меха', 'механикийн'), ('бари', 'барилгын'), ('цахи', 'цахилгааны'), ('хими', 'химийн'))
                             if field.group(1).startswith(key)), '')
                for reading in (f'{unit} ангийн оюутан Японы ямар компанид дадлага хийх вэ', f'{unit} {last.asked}'):
                    with ROUTE_SLOTS:
                        found = rag.nearest_stored(database, reading, said.spoken())
                    if found is not None and not talk_memory.same_text(body, found['answer']):
                        found['query'] = question
                        return found
            if not re.search(r'(?<!\w)(?:тэр|тэрний|тэрийг|тэрэнд|тэнд|түүнд|түүний|тэдний|тэднийх)(?!\w)', plain) or not result.get('answer') \
                    or str(result.get('reason_code') or '').startswith(('reception_', 'talk_', 'grading', 'school_rule')):
                return None
            owner = last.focus.get('office') if last.focus.get('main') == 'office' else {'club': 'клуб', 'dormitory': 'дотуур байр'}.get(last.focus.get('topic'))
            if not owner or talk_memory.holds(owner, result['answer']) or len(near_answer.words_of(question)[0]) > 1:
                return None
            return self.nothing_found(question, office=owner)

        def of_a_person(self, result, question, said):
            """«ямар зэрэг цолтой вэ» of the director got the degree the school gives, «ямар судалгаа хийдэг вэ» of a teacher «no such
            teacher» (12/26). What the school does not publish of its staff is said so, with that person's own address; else None."""
            staff = getattr(getattr(getattr(rag, 'reception', None), 'tables', None), 'staff', None) or ()
            asks = re.search(r'(?<!\w)(?:(зэрэг|цол)\w*|(судалгаа)\w*|(хэдэн\s+настай|нас\s+нь)|(хаана\s+(?:төгссөн|сурсан)|ямар\s+сургууль\s+төгссөн)'
                             r'|(намтар)\w*|(туршлага)\w*)', question.casefold())
            if asks is None or not staff:
                return None
            written = question.casefold().replace(' ', '')
            named = next((one for one in staff if one.name.casefold().replace(' ', '') in written), None)
            if named is None and said is not None and said.last is not None and said.last.focus.get('person') \
                    and not re.search(r'(?<!\w)(?:оюутан|оюутн|төгс(?:өөд|өгч|вөл)|сургуул|хөтөлбөр|мэргэжил|мэргэжл|диплом|бакалавр|магистр|доктор|жил|олго|элс|танай|энд)\w*', question.casefold()):
                named = next((one for one in staff if one.name == said.last.focus['person']), None)
            if named is None or result.get('answer') and named.name.split('.')[-1].casefold() in result['answer'].casefold():
                return None
            what = next(name for name, held in zip(('эрдмийн зэрэг, цолыг', 'судалгааны ажлыг', 'насыг', 'төгссөн сургуулийг', 'намтрыг', 'ажлын туршлагыг'),
                                                   asks.groups()) if held)
            told = content_policy.route(database, 'асуулт', allow_draft=False)
            place = ', '.join(part for part in (f'{named.room} тоот' if named.room else '', named.email) if part)
            told.update(query=question, route='E', answer=None, generated=False, llm_calls=0, reason_code='person_not_recorded', answer_kind=None,
                        message=f'{named.name} ({named.role or named.department}): {what} нь сургууль нийтлээгүй байна.' + (f' Өөрөөс нь лавлах: {place}.' if place else ''),
                        citations=[], related_sources=[], exact_matches=[], clarification=None, referral=None, suggestions=[])
            return rag._remember(told, False)

        def talk_office(self, result, said, topic):
            """Where to ask, by the matter of the talk: «хэдэн хоног авч болох вэ» after a leave named only the general phone, «гадаад оюутан ч
            тэнд сууж болох уу» after the dormitory another office. An office the message itself speaks of stays."""
            referral = result.get('referral') or {}
            if result.get('answer') or said is None or said.last is None or not referral.get('text') or referral.get('office_source') == 'question' and topic not in ('dormitory', 'club') \
                    or result.get('reason_code') in ('safety_support', 'conversation_help', 'out_of_scope') or str(result.get('reason_code')).startswith('personal_'):
                return result
            word = {'club': 'клуб', 'dormitory': 'дотуур байр', 'fee': 'төлбөр', 'library': 'номын сан', 'scholarship': 'тэтгэлэг', 'study': 'хичээл',
                    'paper': 'тодорхойлолт', 'admission': 'элсэлт'}.get(topic)
            base = str(result.get('message') or '').replace(referral['text'], '').strip() or 'Энэ талаар мэдээлэл олдсонгүй.'
            if word:
                asked = attach_referral(dict(query=word, answer=None, message=base, reason_code=result.get('reason_code')), rag.referral, locate=rag._office_place)
                if (asked.get('referral') or {}).get('office'):
                    result.update(message=asked['message'], referral=asked['referral'])
                    return result
            place = next((one.place for one in reversed(said.entries[-3:]) if one.place), '')
            if place and not referral.get('office'):
                text = f'Лавлах газар: {place}. ' + rag.referral['general'].get('with_office_mn', '')
                result.update(message=f'{base} {text}'.strip(), referral=dict(referral, text=text.strip(), office=place, office_source='talk'))
            return result

        def nothing_found(self, question, office='', meant=None):
            """«олдсонгүй» with where to ask and the nearest stored questions, in place of sentences beside the point. ``meant``: the
            reading of the question (question_reader.Asked): its office, and only the questions it holds to be of use."""
            result = content_policy.route(database, 'асуулт', allow_draft=False)
            result.update(query=question, route='E', answer=None, generated=False, llm_calls=0, reason_code='website_no_evidence', answer_kind=None,
                          message='Энэ талаар мэдээлэл олдсонгүй.', citations=[], related_sources=[], exact_matches=[], clarification=None,
                          referral=None, suggestions=[])
            if getattr(rag, 'referral', None):
                result['query'] = office or question
                result = attach_referral(result, rag.referral, rules=rag.topic_rules, locate=rag._office_place, read_office=meant.office if meant is not None else '')
                result['query'] = question
            if meant is not None:
                result['suggestions'] = self.offers_of(meant.near)
                return rag._remember(result, False)
            return rag._remember(result if office else rag._nearest_questions(database, result, question), False)

        def of_use(self, ids, asked):
            """(id, stored answer) of the first listed question that would help and says something about what was asked, or ('', None).
            Questions of the tables are only offered: an office's card is no answer to «хэдэн хоногт гардаг вэ» (12/29)."""
            stored = rag._stored_faqs(database, None) if ids else {}
            ids = near_answer.of_programme(asked, ids, PROGRAMMES_LIST)
            for faq_id in near_answer.by_what_they_say(asked, [one for one in ids if one in stored], stored):
                if near_answer.helps(asked, stored[faq_id]):
                    told = rag.stored_answer(database, faq_id, asked)
                    if told is not None and told.get('answer'):
                        return faq_id, told
            return '', None

        def offers_of(self, ids):
            """The questions behind the ids a reading gives, in the words a visitor may press."""
            held = {row[0]: row[1] for row in known_questions()} if ids else {}
            return [table_questions.query_of(one) or held[one] for one in ids if one in held]

        def whom_to_see(self, question, meant):
            """The office that handles the matter with its place and people, for a question that asks whom to see or where to go; None
            when the reading names no office of the school's tables, or when a listed question answers it. Also for «баримтаа имэйлээр явуулж болох
            уу»: the office's card holds its people's school e-mails (1/1)."""
            if meant is None or not meant.office or not (WHOM_TO_SEE.search(question) or ASKS_MAIL.search(question)):
                return None
            missing = self.nothing_found(question, meant=meant)
            office = str((missing.get('referral') or {}).get('office') or '')
            if not office:
                return None
            told, _ = self.one_message(dict(query=office.split(' (')[0] + ' хаана байдаг вэ?', no_log=True))
            answer = told['answer'] if told.get('answer') and str(told.get('reason_code')).startswith('reception_') else office + '.'
            result = dict(told if answer != office + '.' else missing, query=question, route='C', answer='Энэ асуудлаар хандах газар:\n' + answer,
                          answer_kind='referral_office', reason_code='referral_office', referral=missing.get('referral'), suggestions=[],
                          message=rag.referral['general'].get('with_office_mn', '') if answer == office + '.' else '')
            return rag._remember(result, False)

        def last_look(self, result, question, said=None, meant=None):
            """Before «олдсонгүй», or sentences found on the site that say too little of what was asked: the stored answer the message
            means (near_answer.py), read alone or with the subject of the talk."""
            if result.pop('settled', None):
                return result
            personal = self.of_a_person(result, question, said) or self.named_place(result, question)
            if personal is not None:
                return personal
            reason, kind = str(result.get('reason_code') or ''), result.get('answer_kind')
            extract = bool(result.get('answer')) and kind in EXTRACTS
            if not hasattr(rag, 'nearest_stored') or not (
                    extract or not result.get('answer') and (reason in rag.NEAR_REASONS or reason == 'talk_message') or reason == 'reception_timetable_where'):
                return result
            words = near_answer.words_of(question)
            readings = [question]
            if said is not None and len(question.split()) <= 8:
                with_talk = [f'{subject} {question}' for subject in said.subjects(2)]
                readings = with_talk[:1] + readings + with_talk[1:] if len(words[0]) + len(words[1]) < 2 else readings + with_talk
            for reading in readings:
                with ROUTE_SLOTS:
                    told = rag.nearest_stored(database, reading, said.spoken() if said is not None else '')
                # «түүний сарын төлбөр хэд вэ» after the dormitory: the tuition is no answer.
                owner = said is not None and said.last is not None and {'club': 'клуб', 'dormitory': 'дотуур байр', 'canteen': 'хоол', 'library': 'номын сан'}.get(
                    said.last.focus.get('topic'))
                if told is not None and owner and owner not in told['answer'].casefold() and 'сургалтын төлбөр' not in question.casefold() \
                        and re.search(r'(?<!\w)(?:төлбөр|үнэ|хураамж|мөнгө)', question.casefold()):
                    continue
                if told is not None and not any(talk_memory.same_text(one.whole or one.text, told['answer']) for one in (said.answered[-3:] if said else ())):
                    told['query'] = question
                    return told
            beside = beside_the_point(question, result, meant is not None) or (
                extract and reason not in ROSTERS and said is not None and len(words[0]) + len(words[1]) <= 2 and said.strange(question, result['answer'], any_noun=True))
            # «Яг аль хүний, аль хөтөлбөрийн … мэдээлэл хэрэгтэйг тодруулна уу» in the middle of a talk asks what the talk has said.
            vague = said is not None and not result.get('answer') and reason == 'constrained_wording_not_exact'
            return self.nothing_found(question, meant=meant) if beside or vague else result

        def read_apart(self, question, said, apart):
            """A sure answer to a follow-up read alone, then with each earlier subject of the talk («япон хэл» + «төгсөхдөө ямар
            түвшинтэй болох вэ»); one already shown in this talk does not count."""
            if apart is None or len(question.split()) > 9:
                return None
            for reading in [question] + ([f'{subject} {question}' for subject in said.subjects()] if len(question.split()) <= 6 else []):
                found = apart(reading)
                # «барилгын нь хичээлүүд юу вэ» read with «компьютер» is a question about computers.
                if found is not None and found.get('answer') and (reading == question or talk_memory.holds(question, found['answer'])) and not any(
                        talk_memory.same_text(one.whole or one.text, found['answer']) for one in said.answered):
                    found['query'] = question
                    return found
            return None

        def latin_reading(self, query, in_talk=False):
            """The Cyrillic reading of a question typed in Latin letters, or None (switch: planner config
            `latin_script`). An ambiguous letter is spelled as in the school's own texts."""
            try:
                settings = json.loads((root / 'config/question-planner.json').read_text(encoding='utf-8'))
            except (OSError, ValueError):
                return None
            if settings.get('latin_script') is not True:
                return None
            vocabulary = getattr(rag, '_latin_vocabulary', None)
            if vocabulary is None:
                retriever = getattr(rag, 'retriever', None)
                try:
                    retriever.status()          # loads the website texts on the first request
                except Exception:
                    pass
                rows = getattr(retriever, '_rows', None) or ()
                texts = [row.get('text', '') for row in rows]
                source = getattr(rag, 'reception', None)
                tables = getattr(source, 'tables', None)
                for room in getattr(tables, 'rooms', ()) or ():
                    texts += [room.purpose or '', room.department or '']
                for person in getattr(tables, 'staff', ()) or ():
                    texts += [person.name or '', person.role or '', person.department or '']
                vocabulary = vocabulary_from(texts)
                if rows:                        # never keep a vocabulary built without the website texts
                    keep_reader('_latin_vocabulary', vocabulary, source)
            return to_cyrillic(query, vocabulary, in_talk)

        def teacher_answer(self, query):
            """A teacher's introduction from the school website, with its picture when the site has one."""
            if not content_policy.enabled:
                return None
            match = teachers.profile(query)
            if match is None:
                return None
            result = content_policy.route(database, query, allow_draft=False)
            result.update(query=query, answer=None, citations=[], generated=False, llm_calls=0,
                          related_sources=[], suggestions=[], clarification=None,
                          teacher_media_bundle_id=match['bundle_id'])

            def citation(card):
                return dict(document_id=card['teacher_id'], version=1,
                            title=card['name'] + ' — багшийн албан танилцуулга',
                            source_url_or_filename=card['source_url'], locator=card['source_locator'],
                            retrieved_at=card['captured_utc'], source_html_sha256=card['source_html_sha256'],
                            source_accepted_for_project=True, school_staff_approval=False,
                            approval_status='draft', extraction_method='official_structured_teacher_record')
            if match['status'] == 'staff_scope_required':
                result.update(route='D', answer_kind='teacher_scope_clarification', reason_code='teacher_scope_required',
                              message='Аль тэнхимийн эсвэл ямар багшийн талаар мэдэх вэ? Нэр, тэнхим, багшийн тоо эсвэл '
                                      'танилцуулга гэдгээ тодруулна уу.',
                              suggestions=['Компьютерын ухааны багш нарын нэрсийг харуулна уу.',
                                           'Механик инженерийн тэнхим хэдэн багштай вэ?',
                                           'Химийн инженерийн тэнхимийн эрхлэгч хэн бэ?'])
            elif match['status'] == 'partial_directory':
                cards = match['profiles']
                if not cards:
                    return None
                result.update(route='A', answer_kind='partial_teacher_directory',
                              reason_code='captured_partial_teacher_directory',
                              answer='\n\n'.join(card['source_quote'] for card in cards),
                              message=match['department'] + ': сайтад танилцуулгатай ' + str(len(cards))
                                      + ' багшийг доор харуулав. Энэ нь бүх багшийн бүрэн жагсаалт биш.',
                              teacher_cards=cards, coverage='partial_captured_profiles', full_staff_roster=False,
                              citations=[citation(card) for card in cards])
            elif match['status'] == 'ambiguous':
                result.update(route='D', answer_kind='teacher_profile_clarification', reason_code='teacher_name_required',
                              message='Аль багшийн танилцуулгыг үзэх вэ? Сайтад танилцуулгатай зарим багшийг доор харуулав.',
                              suggestions=[name + ' багшийн зурагтай танилцуулгыг үзье.' for name in match['candidates'][:6]])
            else:
                card = match['profile']
                result.update(route='A', answer_kind='official_teacher_profile',
                              reason_code='source_bound_teacher_profile', answer=card['source_quote'],
                              message=('' if card.get('image_url') else
                                       'Багшийн зураг сайтад байхгүй тул нэр, танилцуулгыг нь харууллаа.'),
                              teacher_cards=[card], citations=[citation(card)])
            return rag._remember(result, False)

        def do_GET(self):
            path = unquote(urlsplit(self.path).path)
            page = path in {'/', '/index.html', '/admin'}
            navigation = (page and self.headers.get('Sec-Fetch-Mode') == 'navigate'
                          and self.headers.get('Sec-Fetch-Dest') == 'document')
            if not self.local_request(navigation=navigation):
                return self.error(403, 'Зөвхөн энэ компьютерын хуудаснаас нээнэ.')
            if public['enabled'] and not public_allows('GET', path, public):
                return self.error(404, 'Ийм хуудас алга.')
            if admin.owns(path):
                return self.admin_reply(path)
            if path == '/app.js':
                file = (root / SCRIPT).resolve()
                if not file.is_relative_to(root) or not file.is_file():
                    return self.error(404, 'Хуудасны скрипт олдсонгүй.')
                return self.send_data(200, file.read_bytes(), 'application/javascript; charset=utf-8')
            if path == '/logo.png':
                file = (root / LOGO).resolve()
                if not file.is_relative_to(root) or not file.is_file():
                    return self.error(404, 'Зураг олдсонгүй.')
                return self.send_data(200, file.read_bytes(), 'image/png')
            if page:            # «/admin» was answered above
                file = (root / PAGE).resolve()
                if not file.is_relative_to(root) or not file.is_file():
                    return self.error(404, 'Чатын хуудас олдсонгүй.')
                return self.send_data(200, file.read_bytes(), 'text/html; charset=utf-8')
            if path == '/api/status':
                voice_state = voice.status()
                cloud = voice_state.get('gemini', {})
                voice_state.update(active_stt_provider='gemini', model='gemini-3.5-transcribe',
                                   stt_ready=cloud.get('ready', False))
                counts = {}
                try:
                    with ReadOnlyContentStore(database) as store:
                        counts = store.counts()
                except (OSError, sqlite3.Error, ValueError, KeyError):
                    pass
                if public['enabled']:
                    # The public page learns only whether speech works, never the key setup (website report 3.4-2).
                    voice_state = dict(active_stt_provider='gemini', model='gemini-3.5-transcribe',
                                       stt_ready=bool(public['voice'] and cloud.get('ready')),
                                       tts_ready=bool(public['listen'] and voice_state.get('tts_ready')),
                                       gemini=dict(ready=bool(public['voice'] and cloud.get('ready')),
                                                   retry_after_seconds=cloud.get('retry_after_seconds', 0)
                                                   if public['voice'] else 0))
                reception = getattr(rag, 'reception', None)
                retrieval = rag.status().get('retrieval', {})
                return self.send_json(200, {
                    'service': 'nmct-assistant-chat', 'voice': voice_state, 'content': {'counts': counts},
                    'reception_tables': bool(getattr(reception, 'enabled', False) and getattr(reception, 'tables', None)),
                    'retrieval': retrieval, 'generated': False, 'llm_calls': 0, 'reader': reader.status(),
                    # 2026-12-09 (website report 3.4-12): «Мэдээллийг шинэчилсэн: <огноо>» — when the website copy was taken.
                    'content_updated': _date_only(retrieval.get('retrieved_at') if isinstance(retrieval, dict) else None),
                    # 12/26: the entrance offers the staff door only where the staff page is; once the school has its
                    # own account, a visitor's page has no key box (the server refuses it too).
                    **({} if public['enabled'] else {'staff_page': admin.present(), 'key_box': not admin.account.exists()}),
                    'public': public_state(), 'question_log': question_log_state(), 'feedback': feedback.state()})
            if path == '/api/knowledge':
                return self.send_json(200, knowledge_payload)
            if path.startswith('/api/dataset/'):
                # 11/28: every row of one data set for the «Бүгдийг харах» view (read-only; no mobiles).
                made = knowledge.full(path.removeprefix('/api/dataset/')) if knowledge is not None else None
                if made is None:
                    return self.error(404, 'Ийм мэдээллийн сан алга.')
                return self.send_json(200, made)
            if path == '/api/voice/gemini/session':
                if public['enabled']:
                    # Website report 3.4-3: readiness and the token only, no key configuration.
                    cloud = voice.gemini.status()
                    return self.send_json(200, dict(ready=bool(cloud.get('ready')),
                                                    retry_after_seconds=cloud.get('retry_after_seconds', 0),
                                                    csrf_token=gemini_token))
                return self.send_json(200, dict(**voice.gemini.status(), csrf_token=gemini_token))
            if path.startswith('/api/teacher-media/'):
                try:
                    data, mime = teachers.media(path.removeprefix('/api/teacher-media/'))
                    return self.send_data(200, data, mime)
                except KeyError:
                    return self.error(404, 'Багшийн зураг олдсонгүй.')
                except (TeacherMediaError, ValueError, OSError):
                    return self.error(409, 'Зургийг шалгаж чадсангүй. Танилцуулгыг дахин нээнэ үү.')
            media = re.fullmatch(r'/api/voice/audio/([A-Za-z0-9_-]{1,64})', path)
            if media:
                try:
                    data, mime = voice.audio(media.group(1))
                    return self.send_data(200, data, mime)
                except (ValueError, FileNotFoundError):
                    return self.error(404, 'Энэ дуу олдсонгүй.')
                except OSError:
                    return self.error(503, 'Дууг уншиж чадсангүй.')
            self.error(404, 'Ийм хуудас алга.')

        def read_body(self, maximum):
            if self.headers.get_all('Transfer-Encoding', []):
                raise ValueError('Content-Length бүхий хүсэлт шаардлагатай.')
            length = _content_length(self.headers)
            if length is None:
                raise ValueError('Хүчинтэй Content-Length шаардлагатай.')
            if not 0 < length <= maximum:
                raise ValueError(f'Өгөгдлийн хэмжээ 1–{maximum} byte байна.')
            self.connection.settimeout(15)
            encoded = self.rfile.read(length)
            self._body_bytes_read = len(encoded)
            if len(encoded) != length:
                raise ValueError('Хүсэлтийн өгөгдөл дутуу ирлээ.')
            return encoded

        def read_json(self, maximum=MAX_BODY):
            encoded = self.read_body(maximum)
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('Content-Type нь application/json байх ёстой.')
            try:
                body = json.loads(encoded.decode('utf-8'))
            except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
                raise ValueError('JSON өгөгдөл буруу.') from error
            if not isinstance(body, dict):
                raise ValueError('JSON object шаардлагатай.')
            return body

        def gemini_authorized(self):
            supplied = self.headers.get('X-Gemini-Token', '')
            if not supplied.isascii() or not secrets.compare_digest(supplied, gemini_token):
                raise PermissionError('Хуудсаа дахин ачаалж, дуу таних үйлчилгээг дахин нээнэ үү.')

        def answer_question(self, body):
            """One message -> one reply, recorded once. A message with a story or several questions in it is read as a small talk of
            its own when that finds more (message_parts.py, 12/27)."""
            started = time.perf_counter()
            reading = self.start_reading(body)
            result, written = self.one_message(body)
            if written['typed']:
                result = self.in_turn(result, body, written['read'])
            if reading is not None:
                result = self.as_understood(result, body, written, reading)
            result = with_holiday(result, ' '.join(str(text or '') for text in (body['query'], result.get('read_as'))), rag)
            raw_query, no_log = body['query'].strip(), body.get('no_log', False)
            try:
                question_log.record(raw_query, result, seconds=time.perf_counter() - started, input_kind=written['kind'],
                                    follow_up=bool(body.get('context_query')), release=result.get('package_id'),
                                    no_log=no_log, notice_version=public['notice_version'])
            except TypeError:
                pass    # a log without the no_log switch records nothing rather than ignore a visitor's «Хадгалуулахгүй»
            # A visitor who chose «Хадгалуулахгүй» is not asked for a rating either. The question itself is held (in
            # memory, until the rating or token_minutes) only for the school's B2 review queue when that is on.
            shown = any(isinstance(value, str) and value.strip() for value in (
                result.get('answer'), (result.get('clarification') or {}).get('question'), result.get('message')))
            if not no_log and shown and not (result.get('clarification') or {}).get('options'):
                held = raw_query if getattr(question_log, 'review_queue', False) is True else None
                token = feedback.issue(result, held)
                if token:
                    result['feedback_token'] = token
            return result

        def start_reading(self, body):
            """A call that gives what the message means (question_reader.Reading) or None, never later than the reader's own time
            limit. In a talk the model is asked at once, beside the rules, so the visitor waits for the slower of the two; a first
            message is only sent when no table and none of a stored question's own words answered it."""
            query, before = body.get('query'), body.get('context_query')
            if not reader.enabled or not isinstance(query, str) or not re.search(r'[^\W\d_]{2}', query) or len(query) > 1000 or 'clarification_id' in body \
                    or crisis_question(query) or isinstance(before, str) and crisis_question(before) or talk_memory.plain(query) in QUICK_ACTS:
                return None
            ids = body.get('talk')
            entries = talks.talk(ids) if isinstance(ids, list) and len(ids) <= 60 else []
            # In a talk only a question that was offered and pressed is surely the listed one: «япон хэл заавал мэдэх ёстой юу» of somebody
            # who wants to teach here got what a pupil is told (12/29).
            pressed = {talk_memory.plain(str(one)) for entry in entries for one in entry.offers}
            try:
                if (not entries or talk_memory.plain(query) in pressed) and rag.faq_intents.written(query, rag._stored_faqs(database, None)):
                    return None                 # an offered question that was pressed, or its own words
            except (AttributeError, sqlite3.Error, OSError, ValueError, KeyError, TypeError):
                pass
            turns, made = [(entry.asked, entry.text) for entry in entries], []
            plain = self.latin_reading(query, bool(turns)) if re.search(r'[A-Za-z]{2}', query) else None
            thread = threading.Thread(target=lambda: made.append(reader.read(query, turns, plain or '')), daemon=True)
            if turns:
                thread.start()

            def wait():
                if not turns:
                    thread.start()
                thread.join(reader.timeout + 1)
                return made[0] if made else None
            return wait

        def as_understood(self, result, body, written, reading):
            """The reply to what the message means, when the rules did not surely answer it. The model gives only questions; each
            is asked here like a typed one, and what it finds is the school's own text. No answer to the whole question means
            that a rule's stored answer to the bare words was beside the point."""
            reason, answered, first = str(result.get('reason_code') or ''), bool(result.get('answer')), not body.get('talk')
            # «амралт хэзээ дуусах вэ»: that the calendar holds no such day, and the day the term ended, is all that is known (1/2).
            # A firm that wants trainees was sent to the career office; the reading gave it the students' own practice again (1/2).
            if reason in ('not_recorded', 'referral_office') and near_answer.takes_trainees(body['query']):
                return result
            if reason in SETTLED or reason == 'reception_term_break' or reason.startswith('personal_') or answered and reason.startswith('reception_') and (first or reason not in OFFICE_LOOKUPS):
                return result
            read = reading()
            if read is None:
                return result
            said = self.talk_so_far(body.get('talk'))
            if read.kind == 'chat':
                if reason == 'reception_what_about':      # «манай хүүхэд БИ 4 ангид сурдаг»: what can be asked of that class, not «За.» (1/2)
                    return result
                if answered and (first or small_talk.asks_of_school(body['query'], str(result.get('query') or ''))) and result.get('answer_kind') not in EXTRACTS:
                    return result       # «лавлах юм байна» got the exam's points out of a page (12/31)
                kind = small_talk.kind_of(body['query'], str(result.get('query') or ''), sure=False) or read.act
                reply = self.small_reply(kind, body['query'].strip()) if kind else self.wordless(body['query'].strip(), 'За. Сургуулийн талаар асуух зүйл байвал бичээрэй.')
                reply['reason_code'] = reply['reason_code'] if kind else 'conversation_help'
            elif read.kind == 'unclear':
                if answered or result.get('clarification') or reason.startswith('reception_') or reason in ('not_recorded', 'rule_not_published', 'talk_message'):
                    return result
                kind = small_talk.kind_of(body['query'], str(result.get('query') or ''), sure=False)
                reply = self.small_reply(kind, body['query'].strip()) if kind else self.wordless(
                    body['query'].strip(), 'Юуны тухай асууж байгаагаа нэмж бичнэ үү. Жишээ нь: «Номын сан хэдэн цагт ажилладаг вэ?»')
            elif read.kind == 'about_answer':
                # «хэрхэн төлдөг вэ» after «яаж төлдөг вэ» was read as «дахиад хэлээч»: the lines that say it, not the whole text again (12/30)
                last = said.entries[-1] if said is not None else None
                if said is None or talk_memory.act_of(read.act) in (talk_memory.act_of('Дахиад хэлээч'), talk_memory.act_of('Товчхон хэлээч')) and of_another_matter(body['query'], last.read or last.asked, last.text):
                    return result
                if answered and (written['acted'] or self.of_its_own(result, body['query'].strip())
                                                 or reason == 'talk_answer' and talk_memory.act_of(read.act) == talk_memory.act_of('Дахиад хэлээч')):
                    return result
                reply, _ = self.one_message({**{key: body[key] for key in ('talk', 'context_query', 'focus') if key in body}, 'query': read.act, 'no_log': True})
                if not reply.get('answer') and str(reply.get('reason_code')) != 'talk_message':
                    return result
            else:
                reply = self.asked_whole(result, body, written, read, said)
                if reply is None:
                    return result
            reply['query'] = body['query'].strip()
            reply = rag._remember(reply, False)
            for name in ('input_lineage', 'content_release'):
                if name in result:
                    reply[name] = result[name]
            # Choices offered under the reply that is shown, never those of the reply it replaced.
            reply['conversation'] = dict(result.get('conversation') or {}, clarification_id=clarification_context.issue(reply, allow_draft=False))
            if 'context_query' not in reply:    # thanks or «юуны тухай вэ» leaves the talk where it was
                reply['context_query'], reply['focus'] = body.get('context_query') or reply['query'], body.get('focus') or {}
            reply.update(understood_by='model', llm_calls=1)
            return reply

        @staticmethod
        def says_all(reply, question):
            """Whether a rule's reply speaks of everything the model understood by the message."""
            faq_id, told = reply.get('answer_faq_id'), dict(question=str(reply.get('original') or ''), answer=str(reply.get('answer') or ''))
            left = rag.unsaid(database, faq_id, question) if faq_id else near_answer.unsaid(question, told)
            # «Номын сан хэзээ хаадаг вэ» is not answered by the floor it is on, though only the verb is left (12/29 review).
            return not near_answer.names_something(left, question) and (bool(faq_id) and not left or near_answer.same_kind(question, told))

        @staticmethod
        def of_its_own(result, asked):
            """Whether the rules' reply is to these very words: the short yes to «тийм боломж байгаа юу», or the stored answer they name.
            Read as «тийм үү» or «дахиад хэлээч», both got the long text before them a second time (the office's questions 3, 12, 13, 25; 12/30)."""
            if result.get('reason_code') == 'talk_answer':
                return talk_memory.asks_if_possible(asked)
            return bool(result.get('answer_faq_id')) and getattr(rag, 'names_stored_answer', lambda *_: False)(database, asked)

        @staticmethod
        def in_stored_words(result):
            """Whether every part of a message got the stored answer whose very wording it is."""
            parts = result.get('parts') or ()
            return bool(parts) and all(part.get('answered') and part.get('answer_faq_id') and rag.names_stored_answer(database, str(part.get('original') or ''))
                                       for part in parts)

        def told_before(self, result, replies, questions):
            """The replies, with a part the rules had answered in place of one that found nothing about the same question."""
            parts = [part for part in result.get('parts') or () if part.get('answered') and part.get('answer')]
            for place, (reply, one) in enumerate(zip(replies, questions)):
                part = next((part for part in parts if self.says_all(part, one.text)), None) if not reply.get('answer') or reply.get('reason_code') == 'related_answer' else None
                if part is not None:
                    parts.remove(part)          # one part answers one question
                    urls = set(part.get('source_urls') or ())
                    replies[place] = dict(reply, answer=part['answer'], route='C', reason_code=part.get('reason_code'), answer_kind=part.get('answer_kind'),
                                          answer_faq_id=part.get('answer_faq_id'), message='', referral=None, suggestions=[], more=None, read_as=None,
                                          citations=[one for one in result.get('citations') or () if one.get('source_url_or_filename') in urls])
            return replies

        def asked_whole(self, result, body, written, read, said):
            """The questions the model read, asked in order; None when the rules' reply is at least as good."""
            reason, answered = str(result.get('reason_code') or ''), bool(result.get('answer'))
            # What the tables told of the message, alone or in one of its parts, is not dropped for a question that finds nothing.
            by_table = answered and (reason.startswith('reception_') or any(
                part.get('answered') and str(part.get('reason_code') or '').startswith('reception_') for part in result.get('parts') or ()))
            asked = result.get('parts') or ()
            # Each part found in the tables («соронзонболд багш гэж хэн бэ хаана байдаг вэ» was read as «… ямар хичээл заадаг вэ», 12/29).
            whole = bool(asked) and all(part.get('answered') and str(part.get('reason_code') or '').startswith('reception_')
                                        and (said is None or part.get('reason_code') not in OFFICE_LOOKUPS) for part in asked)
            if by_table and len(read.questions) < len(asked) + whole:
                return None                     # a question the tables answered is not dropped
            heard = [*(entry.asked for entry in said.entries), body['query']] if said is not None else [body['query']]
            read = dataclasses.replace(read, questions=tuple(dataclasses.replace(one, text=said, office=one.office or ('career' if near_answer.asks_as_firm(said) else ''))
                                                                    for one in read.questions for said in [near_answer.for_firm(one.text, heard)]))
            replies = self.told_before(result, [self.asked_one(one) for one in read.questions], read.questions)
            if any(reply.get('reason_code') == 'safety_support' for reply in replies):
                return None
            found = sum(bool(reply.get('answer')) for reply in replies)
            # The model has seen every stored question. One it took for none of this and named as no help either is not what was asked unless
            # it says every word of it and nothing else was found: «номын хугацаа хэтэрсэн бол» got the school's rooms, for the library among them (12/29).
            named = {one.known for one in read.questions} | {faq_id for one in read.questions for faq_id in one.near}
            if len(replies) > 1:
                # As many answers as the rules gave to their own parts, when those speak of what the parts asked. In a talk a part's bare
                # words («хоцорвол яадаг юм» after the fee) say too little: there it is held against the questions the model read.
                parts = [part for part in result.get('parts') or () if part.get('answered') and part.get('answer')]
                bare = said is not None and len(read.questions) >= len(result.get('parts') or ())

                def told_part(part):
                    faq_id = part.get('answer_faq_id')
                    if faq_id and faq_id not in named:
                        return not found and not all(rag.unsaid(database, faq_id, asked) for asked in [one.text for one in read.questions] + ([] if bare else [str(part.get('original') or '')]))
                    return any(self.says_all(part, one.text) for one in read.questions) or (
                        (not bare or bool(faq_id) or str(part.get('reason_code') or '').startswith('reception_')) and self.says_all(part, str(part.get('original') or '')))
                told = sum(map(told_part, parts))
                if not found and by_table or sum(bool(reply.get('answer')) and reply.get('reason_code') != 'related_answer' for reply in replies) < told:
                    return None
                return self.composed(body['query'].strip(), [one.text for one in read.questions], replies, body.get('talk') or [])
            reply, text = replies[0], read.questions[0].text
            faq_id = result.get('answer_faq_id')
            if answered and faq_id and faq_id != reply.get('answer_faq_id') and len(body['query'].split()) > 4 \
                    and faq_id in getattr(rag, 'wording_of', lambda *_: ())(database, body['query']) and self.says_all(result, text):
                return None                     # word for word the stored question, and its answer speaks of all that was read («… сургууль ямар оролцоотой вэ», 12/30)
            if (reply.get('reason_code') == 'related_answer' or len(result.get('parts') or ()) > 1) and self.in_stored_words(result):
                # «Төлбөрөө яаж төлдөг вэ, Хэрхэн төлдөг вэ» read as «ямар аргаар төлөх вэ» found nothing; «… ямар оролцоотой вэ, дэмжлэг байгаа болов уу»
                # read as one question lost the first (12/30)
                return None
            if (not found or reply.get('reason_code') == 'related_answer') and answered and (faq_id in named or faq_id and not found) and self.says_all(result, text) \
                    and (faq_id == read.questions[0].known or not rag.unsaid(database, faq_id, text)):
                return None                     # the rules' stored answer speaks of all that the model understood
            if not found:
                # What a rule says of a missing thing («… сургууль нийтлээгүй»), a table's own reply, or a line of the talk stays;
                # an office's hours only when the reading is of no other office's matter («хэзээ» after the retake) or asks for that very
                # office («манай сургуульд эмч байдаг уу, толгой өвдөөд байна» lost the doctor's room, 12/29).
                place = talk_memory.plain(str((reply.get('referral') or {}).get('office') or '').split(' (')[0])
                asks_for_it = bool(place) and place in talk_memory.plain(text) and place in talk_memory.plain(str(result.get('answer') or ''))
                kept = (reason in ('grading_rule', 'school_rule_text') or answered and (reason == 'referral_office' or reason in SURE_ANSWERS and not result.get('answer_faq_id')
                                                                                         and self.says_all(result, text)) or tells_why(result) and not reason.startswith('reception_') or written['acted'] and answered and not faq_id
                        or reason.startswith('reception_') and not (answered and reason in OFFICE_LOOKUPS and read.questions[0].office and not asks_for_it)
                        or reason.startswith('compound_parts') and by_table)
                return None if kept else dict(reply, read_as=text)       # the visitor sees what was looked for, and may take it to the office
            if answered and talk_memory.same_text(result['answer'], reply['answer']):
                return None
            again = next((one for one in reversed(said.answered[-3:]) if talk_memory.same_text(one.whole or one.text, reply['answer'])), None) if said else None
            if again is not None and answered and faq_id != reply.get('answer_faq_id') and self.of_its_own(result, body['query'].strip()) \
                    and not any(talk_memory.same_text(one.whole or one.text, result['answer']) for one in said.answered[-3:]):
                return None                     # the short yes, or another stored answer in the visitor's own words, not the text just shown
            if again is not None and talk_memory.plain(text) != talk_memory.plain(again.asked):
                hit = said.point(text, sources=False)       # the lines that say it, not the same long text a second time
                if hit is not None and not str(hit['lines'][-1]).rstrip().endswith(':'):     # «… гурван чиглэлээр дэмждэг:» alone says nothing
                    lines, where = hit['lines'], str((reply.get('referral') or {}).get('text') or '') if reply.get('reason_code') == 'related_answer' else ''
                    reply = self.talk_reply(text, dict(answer='\n'.join(([hit['header']] if hit['header'] else []) + (lines if len(lines) == 1 else ['• ' + line for line in lines]) + (['', where] if where else [])),
                                                       citations=hit['citations'], of=hit['entry'], note=hit['note']), said)
                    about = reply.pop('talk_about', None)
                    reply['context_query'], reply['focus'] = text[:300], about.focus if about is not None else {}
                    reply['turn_id'] = talks.keep(talk_memory.Entry(asked=text, read=text, text=reply['answer'], reason=reply['reason_code'], citations=hit['citations'],
                                                                    context=text, focus=reply['focus'], whole=hit['entry'].whole or hit['entry'].text))
            reply['read_as'] = text
            return reply

        def asked_one(self, one):
            """The reply to one question of a reading: a listed table question in the tables' own wording, any other as it was written."""
            offered = table_questions.copied(one.text)      # the very wording of the list, holidays and all
            wording = offered or table_questions.query_of(one.known)
            if wording:
                of_class = not offered and any(own.search(one.text) and not own.search(wording) for own in (OWN_CLASS, OTHER_TIME))
                if of_class or OWN_DAY.search(one.text) and not OWN_DAY.search(wording):
                    reply, _ = self.one_message(dict(query=one.text, no_log=True), meant=question_reader.Asked(one.text, '', one.near, one.office))
                    if of_class or reply.get('answer') or str(reply.get('reason_code') or '').startswith('reception_'):
                        return reply
                reply, _ = self.one_message(dict(query=wording, no_log=True))
                if reply.get('answer') or str(reply.get('reason_code') or '').startswith('reception_'):
                    return reply
                one = question_reader.Asked(one.text, '', one.near, one.office)
            return self.one_message(dict(query=one.text, no_log=True), meant=one)[0]

        def composed(self, text, questions, replies, talk):
            """One reply out of the replies to the questions of one message; the talk goes on from the last."""
            plan = dict(compound=True, changed=True, in_turn=True,
                        parts=[dict(original=question, query=str(reply.get('read_as') or question), rewrites=[]) for question, reply in zip(questions, replies)])
            before, focus = replies[-1].get('context_query'), replies[-1].get('focus')
            result = compose_parts(text, plan, replies)
            kept = [next(iter(talks.talk([reply['turn_id']])), None) if reply.get('more') and reply.get('turn_id') else None for reply in replies]
            whole = compose_parts(text, plan, [dict(reply, answer=entry.whole) if entry is not None and entry.whole else reply
                                               for reply, entry in zip(replies, kept)])['answer'] if any(entry is not None and entry.whole for entry in kept) else ''
            for name in ('read_as', 'more', 'suggestions', 'latin_script', 'understood_as', 'answer_faq_id'):
                result.pop(name, None)
            result['question_plan'] = plan
            if whole:
                result['more'] = 'Бүтнээр нь'
            result['context_query'], result['focus'] = before, focus or {}
            result['turn_id'] = talks.keep(talk_memory.Entry(
                asked=text, read=text, text=result.get('answer') or '', reason=result['reason_code'], kind=str(result.get('answer_kind') or ''),
                citations=result.get('citations') or [], context=before or '', focus=focus or {}, offers=[], whole=whole,
                office=next((entry.office for entry in reversed(talks.talk(talk)) if entry.office), ''),
                place=str((result.get('referral') or {}).get('office') or '')))
            return result

        def story_start(self, story):
            """(question before, focus) from what a message told: its class («механикийн 3-р курст сурдаг»), else its programme."""
            planner, dialogue = getattr(rag, 'question_planner', None), getattr(rag, '_dialogue_focus', None)
            told = ' '.join(story)
            if not told or planner is None or dialogue is None:
                return None
            _, group = planner._class_group(told)
            code = group['value'] if group else planner._known_group(told)
            if code:
                return f'{code} ангийн багш хэн бэ?', dialogue.checked(dict(group=code, main='group'))
            programme = re.search(r'(?<!\w)(компь?ютер|программ?\s+(?:хангамж|зохио)|механик|барилг|цахилгаан|хими)', told.casefold())
            if programme is None:
                return None
            return dialogue.item({'про': 'Компьютер', 'ком': 'Компьютер', 'мех': 'Механик', 'бар': 'Барилга', 'цах': 'Цахилгаан', 'хим': 'Хими'}[programme.group(1)[:3]])

        def in_turn(self, whole, body, text):
            """The questions of one message asked one after another, each with the replies before it; ``whole`` (the message read as
            one) stays when that is no better."""
            reason = str(whole.get('reason_code') or '')
            if reason in ('safety_support', 'staff_answer', 'conversation_help', 'talk_answer', 'talk_message') or reason.startswith('personal_') \
                    or whole.get('settled') or crisis_question(text):
                return whole
            if reason in ('not_recorded', 'referral_office') and near_answer.takes_trainees(text):
                return whole                    # «… дадлагажигч авах сонирхолтой. Хэнтэй холбогдох вэ?»: the last words alone got the school's phone (1/2)
            message = message_parts.read(text)
            if message is None:
                return whole
            danger = next((clause for clause in [*message.story, *message.questions] if crisis_question(clause)), None)
            if danger:                          # «Төлбөр хэд вэ? Би … гэж байна»: the help lines, whatever else was asked (review 12/27)
                reply, _ = self.one_message(dict(query=danger, no_log=True))
                reply['query'] = text
                return rag._remember(reply, False)
            answered = bool(whole.get('answer'))
            sure = answered and (reason in SURE_ANSWERS or reason.startswith('reception_')) and reason != 'grading_rule'
            many = len(message.questions) > 1
            if reason == 'compound_parts_all_answered' and not message.story or sure and not many:
                return whole
            before, focus = body.get('context_query'), body.get('focus')
            seeded = self.story_start(message.story)
            if seeded:
                before, focus = seeded
            replies, talk = [], list(body.get('talk') or [])
            for question in message.questions:
                part = dict(query=question, no_log=True, talk=talk[-60:])
                if before:
                    part['context_query'] = before[:300]
                if focus:
                    part['focus'] = focus
                reply, _ = self.one_message(part)
                if reply.get('reason_code') == 'safety_support':
                    return whole
                replies.append(reply)
                before, focus = reply.get('context_query') or before, reply.get('focus') or focus
                if reply.get('turn_id'):
                    talk.append(reply['turn_id'])
            found = sum(bool(reply.get('answer')) for reply in replies)
            told = sum(bool(part.get('answered')) for part in whole.get('parts') or ()) if reason.startswith('compound_parts') else int(answered)
            whole_parts = len(whole.get('parts') or ()) if reason.startswith('compound_parts') else 1
            if not found or found < told or found == told and (sure or reason.startswith('compound_parts') and found / len(replies) <= told / whole_parts):
                return whole
            if not many:
                result = replies[0]
            else:
                replies[-1].update(context_query=before, focus=focus or {})
                result = self.composed(text, message.questions, replies, talk)
            result['query'] = text
            result = rag._remember(result, False)
            for name in ('conversation', 'input_lineage', 'content_release', 'latin_script'):
                if name in whole:
                    result[name] = whole[name]
            return result

        def one_message(self, body, meant=None):
            """One question -> its reply and how it was written: every part goes through the guarded route on its own.
            ``meant``: the question as the model that reads messages gave it (question_reader.Asked), with the id of the stored
            answer it was read as, the ids that would help and the office; None for a visitor's own words."""
            stored = None if meant is None else meant.known
            if meant is not None and near_answer.asks_if_offered(meant.text) and {'faq.admission.not_offered', PROGRAMMES_LIST} & {stored, *meant.near}:
                stored = PROGRAMMES_LIST
            if set(body) - {'query', 'clarification_id', 'transcription_id', 'context_query', 'focus', 'talk', 'no_log'}:
                raise ValueError('Зөвшөөрөөгүй талбар байна.')
            # 2026-12-09 (question log report 3.5 (a), 3.11): «Хадгалуулахгүй» — this question is not logged at all.
            no_log = body.get('no_log', False)
            if not isinstance(no_log, bool):
                raise ValueError('no_log нь true эсвэл false байна.')
            query = body.get('query')
            if not isinstance(query, str) or not query.strip() or len(query) > 1000:
                raise ValueError('Асуулт 1–1000 тэмдэгттэй байна.')
            context_started = time.perf_counter()
            # The page's previous question, only for an elliptical follow-up («Имэйл нь?»).
            context_query = body.get('context_query')
            if context_query is not None and (not isinstance(context_query, str)
                                              or not context_query.strip() or len(context_query) > 300):
                raise ValueError('context_query нь 1–300 тэмдэгттэй байна.')
            # 2026-12-24: whom, which class, office or day the talk is about; only names the tables hold are used
            # (dialogue_focus.checked), so the page cannot put words into an answer.
            focus = body.get('focus')
            if focus is not None and not isinstance(focus, dict):
                raise ValueError('focus нь бүтэц (object) байна.')
            # 12/26: the numbers of the replies the page shows (talk_memory.py); their text is this server's own.
            if body.get('talk') is not None and (not isinstance(body['talk'], list) or len(body['talk']) > 60):
                raise ValueError('talk нь жагсаалт байна.')
            raw_query = query.strip()
            input_lineage = ({'kind': 'typed', 'submitted_text': raw_query, 'manual_verification_claimed': False}
                             if 'transcription_id' not in body else
                             voice.transcription_lineage(body['transcription_id'], raw_query))
            plain_query = same_looking(without_emoji(raw_query))
            conversation = dict(raw_query=raw_query, resolved_query=plain_query, applied=False,
                                reason='fresh_query', clarification_id=None)
            package_id = corpus_id = None
            if crisis_question(raw_query):
                # A waiting or expired choice never stands between such a message and the help lines.
                body = {key: value for key, value in body.items() if key != 'clarification_id'}
            if 'clarification_id' in body:
                token = body['clarification_id']
                if not isinstance(token, str) or not re.fullmatch(r'[0-9a-f]{32}', token):
                    raise ValueError('Тодруулгын ID буруу.')
                # The stored content is read again for the short reply: neither the page's text nor a
                # cached clarification is an answer.
                with ReadOnlyContentStore(database) as store:
                    package_id = store.package_id()
                corpus_id = rag.retriever.status().get('corpus_id')
                try:
                    conversation = clarification_context.resolve(token, plain_query, allow_draft=False,
                                                                 package_id=package_id, corpus_id=corpus_id)
                except ClarificationConflict:
                    # 12/24: an old choice never refuses a whole new question; a short reply to it is still refused.
                    if len(re.findall(r'\w+', raw_query)) < 3:
                        raise
                    body = {key: value for key, value in body.items() if key != 'clarification_id'}
            # 12/09 code review #12: a reply that is none of the offered choices is a new question the visitor typed while
            # the clarification waited; it is read (Latin letters) and split like any other new question.
            fresh = not conversation['applied']
            # «яах вэ», «утас нь хэд вэ» right after the help lines is still about them (review 12/17).
            crisis_followup = (not crisis_question(raw_query) and crisis_question(context_query)
                               and bool(AFTER_CRISIS.fullmatch(raw_query.strip())))
            if crisis_question(raw_query) or crisis_followup:
                # As typed: no Latin reading, no splitting and no waiting choice comes before the help lines.
                conversation['resolved_query'], fresh = (context_query if crisis_followup else raw_query), False
            latin = self.latin_reading(plain_query, bool(body.get('talk'))) if input_lineage['kind'] == 'typed' and fresh else None
            if latin:
                conversation.update(resolved_query=latin, latin_script=dict(original=raw_query, read_as=latin))
            # «харуул», «2 дахь нь», «тийм үү», «өөр юу байна»: about the previous answer, never searched (12/26).
            said, done, acted = self.talk_so_far(body.get('talk')) if fresh and not crisis_followup else None, None, None
            if said is not None:
                acted = talk_memory.act_of(conversation['resolved_query'])
                done = said.do(acted) if acted else None
                if done and done.get('ask'):
                    # The question that is really asked: the refused one said again, the offered one accepted …
                    about = done.get('of')
                    conversation['resolved_query'] = done['ask']
                    context_query, focus = (about.context or None, about.focus or None) if about is not None else (None, None)
                    done = None
            if fresh and not crisis_followup and stored is None:
                conversation['resolved_query'] = near_answer.slang(conversation['resolved_query'])      # «төлбөр нь хд вэ», «it нь …»
            context_elapsed = time.perf_counter() - context_started

            # «12 сарын 23-нд КУ-2 …» on a school day is read as that weekday's question; the reply names the date.
            dated, off_day, day_phrase = None, False, ''
            tables = getattr(rag, 'reception', None)
            asked = conversation['resolved_query']
            if (not stored and hasattr(tables, 'date_reading') and rag.reception_clock is not None
                    and not crisis_question(asked)):
                dated = tables.date_reading(asked, rag.reception_clock())
                off_day = dated is None and tables.dated_off(asked, rag.reception_clock())
                if dated is not None:
                    conversation['resolved_query'] = dated[0]
                    day_phrase = ('өнөөдөр' if dated[2].date() == rag.reception_clock().date()
                                  else _day_word(dated[1]))
                elif off_day:
                    day_phrase = tables.asked_words(asked, rag.reception_clock())

            def answer_read(text):
                """A question the model wrote: a stored answer that never speaks of what was asked is shown as near, not as the answer."""
                safe = not crisis_question(text) and self.staff_answer(text) is None
                named = rag.stored_answer(database, stored, text) if stored and safe else None
                if named is not None and not named['unsaid']:
                    return named
                if safe and planner.enabled and re.search(r'давуу\s+тал|ашиг\s*тус|ашигтай|онцлог', text, re.I) \
                        and [part['query'] for part in planner.plan(text)['parts']] == [SCHOOL_OVERVIEW_QUESTION]:
                    # What the school is like is told by its own introduction; the search found «давуу тал» in news of a partner (12/29).
                    told = answer_plain(SCHOOL_OVERVIEW_QUESTION)
                    if told.get('answer'):
                        return told
                room = planner.plan(text)['parts'][0]['query'] if safe and planner.enabled and not OWN_DAY.search(text) else ''
                if room.endswith(' багшийн өрөө хаана вэ?') and room != text:
                    # «… багш хаана суудаг вэ» asks for the room; as it stands the tables take it for today's timetable (all 76 of the staff, 12/29).
                    told = answer_plain(room)
                    if told.get('answer') and str(told.get('reason_code') or '').startswith('reception_teacher_office'):
                        return told
                one = answer_plain(text)
                beside = bool(one.get('answer_faq_id')) and bool(rag.unsaid(database, one['answer_faq_id'], text))      # the school's phone for an office's
                if (not one.get('answer') or beside) and safe and planner.enabled:
                    # The tables know the planner's wording of it («… хаана суудаг вэ» → «… яаж уулзах вэ»); nothing else is taken from it.
                    worded = planner.plan(text)
                    if worded['changed'] and not worded['compound']:
                        again = answer_plain(worded['parts'][0]['query'])
                        # An office without its own phone is told with its people's school e-mails, in a note.
                        if again.get('answer') and str(again.get('reason_code') or '').startswith('reception_') \
                                or again.get('message') and again.get('reason_code') in ('reception_office_phone', 'reception_office_note'):
                            return again
                reason = str(one.get('reason_code') or '')
                if one.get('answer') and reason in ('grading_rule', 'school_rule_text') and near_answer.asks_whom_or_where(text) \
                        or not one.get('answer') and reason in ('clarify_staff_scope', 'constrained_wording_not_exact'):
                    one = self.nothing_found(text, meant=meant)     # a rule is nobody to go to, and a whole question is not asked back
                if one.get('answer') and not (one.get('answer_faq_id') and (beside or rag.unsaid(database, one['answer_faq_id'], text))) \
                        and not beside_the_point(text, one, True):
                    return one                  # sentences beside the point leave room for a stored answer that is near
                if not one.get('answer') and tells_why(one):
                    return one
                seen = self.whom_to_see(text, meant) if safe else None
                if seen is not None:
                    return seen
                missing = self.nothing_found(text, meant=meant)
                near, helps = named, stored
                if near is None and safe and 'who' not in near_answer._asks(text):
                    helps, near = self.of_use(meant.near, text)
                    held = str(one.get('answer_faq_id') or '')
                    if near is None and one.get('answer') and held in meant.near and near_answer.is_near(text, rag.unsaid(database, held, text)):
                        helps, near = held, one     # the search and the model both hold it to be of use, in other words than the visitor's (12/29 review)
                # Of a transfer the rules say one thing, whatever is asked about it: the commission decides (12/29).
                case, said = near_answer.of_transfer(text, rag._stored_faqs(database, None)) if safe else ('', '')
                told = rag.stored_answer(database, case, text) if case and 'шилж' not in str((near or {}).get('answer') or '').casefold() else None
                if near is None and told is not None:
                    helps, near, told = case, told, None
                if near is None:
                    return missing              # the office to ask says more than a text about something else
                if told is not None:
                    near = dict(near, citations=[*(told.get('citations') or ()), *(near.get('citations') or ())])
                where, whole = str((missing.get('referral') or {}).get('text') or ''), YES_FIRST.sub('', near['answer'])
                # What only helps is shown in short, the rest behind «Бүтнээр нь» (12/28: four of the trial's readers found it too long).
                short = whole if len(whole) <= NEAR_CHARS else talk_memory._cut(whole, NEAR_CHARS)[0] + ' …'
                if told is not None:
                    short, whole = said + '\n\n' + short, said + '\n\n' + whole
                # The whole keeps saying that it is only near, and whom to ask: «Бүтнээр нь» showed the bare text as the answer (12/29 review).
                short, whole = ('Яг энэ асуултын хариу олдсонгүй. Ойролцоо мэдээлэл:\n' + one + ('\n\n' + where if where else '') for one in (short, whole))
                near = dict(near, answer=short,
                            reason_code='related_answer', message='', suggestions=self.offers_of([one_id for one_id in meant.near if one_id != helps]),
                            more='Бүтнээр нь' if short != whole else None, referral=missing.get('referral'))
                if short != whole:
                    near['talk_whole'] = whole
                return rag._remember(near, False)

            def answer_one(text):
                return answer_plain(text) if stored is None else answer_read(text)

            def answer_plain(text):
                # The school's tables (rooms, staff, classes, timetable) come before the website's
                # teacher introductions; neither claims where a person is right now.
                if not re.search(r'\w', text):
                    return self.wordless(text)
                written = self.staff_answer(text)
                if written is not None:
                    return written
                ruled = None if crisis_question(text) else self.rule_answer(text, said)
                if ruled is not None:
                    return ruled
                both = None if crisis_question(text) else self.two_programmes(text) or self.which_programme(text)
                if both is not None:
                    return both
                gap = None if crisis_question(text) else self.not_recorded(text, before_topic)
                if gap is not None:
                    return gap
                reception = getattr(rag, 'reception', None)
                one = (None if crisis_question(text) or (reception is not None and reception.recognizes(text))
                       else self.teacher_answer(text))
                if one is None:
                    stt_options = ({'stt_text': True} if input_lineage['kind'] in {'raw_stt', 'edited_stt'}
                                   and getattr(getattr(rag, 'normalizer', None), 'enabled', False) else {})
                    # 12/04, measured (tools/measure_chat_load.py): with 5–20 questions at once the threads fought
                    # over the interpreter and every reply took longer than answering them in turn. The route's
                    # own computing (search, selection) therefore runs for one question at a time (also the parts
                    # of one compound question); waiting on outside services (speech) stays
                    # outside this limit. Measured: 10 at once 7.0 -> 3.3 s median, 20 at once 14.9 -> 6.5 s.
                    with ROUTE_SLOTS:
                        ASKED_DAY.now = dated[2] if dated is not None else None
                        try:
                            one = rag.route(database, text, allow_draft=False, **stt_options)
                        finally:
                            ASKED_DAY.now = None
                    # «мягмар (12/22)» or «маргааш (баасан)» in a reply about the asked date says that date.
                    if (dated is not None and one.get('answer')
                            and str(one.get('reason_code') or '').startswith('reception_')
                            and (_day_word(dated[1]) in text or 'өнөөдөр' in text)):
                        one['answer'] = tables.redated(one['answer'], dated[1])
                        one = rag._remember(one, False)
                    cards = [] if one.get('answer_kind') == 'reception_table_lookup' else teachers.attach(text, one)
                    if cards:
                        one['teacher_cards'] = cards
                        one['teacher_media_bundle_id'] = cards[0]['bundle_id']
                        one = rag._remember(one, False)
                return one

            # Question understanding: a compound question is split, plain class and staff names are
            # resolved; every part keeps all the guards of the route.
            planner = getattr(rag, 'question_planner', None)
            if planner is None:
                source = getattr(rag, 'reception', None)
                planner = keep_reader('question_planner', QuestionPlanner.from_config(root, source), source)
            readable = planner.enabled and fresh and stored is None and not crisis_question(conversation['resolved_query'])
            # «имэйл нь?», «маргааш бол», «харин химийнх»: the full question about the person, class, office or day the
            # talk is about (dialogue_focus.py). A message that names its own thing keeps its own reading when the tables
            # answer that.
            dialogue = getattr(rag, '_dialogue_focus', None)
            if dialogue is None and planner.enabled and getattr(tables, 'enabled', False) and getattr(tables, 'tables', None):
                dialogue = keep_reader('_dialogue_focus', DialogueFocus(planner, tables.tables), tables)
            read = dialogue.resolve(conversation['resolved_query'], focus) if dialogue and readable and not off_day else None
            before_topic = (dialogue.checked(focus).get('topic') if dialogue else None) or topic_talk.topic_of(context_query)
            if read is None and readable and not off_day:
                # «бүртгэл хэзээ эхлэх вэ», «шалгалт нь юу вэ», «хэдэн хувь»: the full question in this talk (topic_talk.py).
                whole = topic_talk.whole_question(conversation['resolved_query'], before_topic, context_query,
                                                  talk=said.spoken(3) if said is not None else '') \
                    or (said.of_its_programme(conversation['resolved_query']) if said is not None else None)
                if whole:
                    read = dict(question=whole, focus=dialogue.checked(focus) if dialogue else {}, alone=True, topic=True)
            own = planner.plan(conversation['resolved_query']) if (read and read['alone'] or read is None and readable
                                                                   and topic_talk.about_term_exams(conversation['resolved_query'],
                                                                                                   before_topic)) else None
            if read and own is not None and (own['compound'] or hasattr(tables, 'answer') and (tables.answer(
                    own['parts'][0]['query'], now=rag.reception_clock() if rag.reception_clock else None) or {}).get('answer')):
                read = None
            if read is None and own is None and readable and context_query and getattr(tables, 'enabled', False):
                # «сургалтын менежер хэн бэ» in a talk about a teacher names its own post; read with the teacher's name
                # before it, it found nobody (12/24).
                bare = planner.plan(conversation['resolved_query'])
                found = None if bare['compound'] else tables.answer(
                    bare['parts'][0]['query'], now=rag.reception_clock() if rag.reception_clock else None)
                # One holder only, and no «нь»: «менежер нь хэн бэ» after an office is that office's manager.
                if (found or {}).get('reason_code') == 'reception_role_holder' and found.get('answer') \
                        and not re.search(r'(?<!\w)нь(?!\w)', conversation['resolved_query']):
                    own = bare
            if read:
                plan = planner.plan(read['question'])
                plan['changed'] = True
                if not read['alone']:
                    plan['followup'] = dict(rule='conversation_focus', previous=context_query, rewritten=read['question'])
            else:
                plan = own or (planner.plan(conversation['resolved_query'], previous=context_query) if readable else None)
                if (own is None and plan is not None and ((plan.get('followup') or {}).get('rule') == 'followup_context' or plan.get('inherited'))
                        and topic_talk.stands_alone(conversation['resolved_query'], before_topic, context_query, owner=bool((focus or {}).get('main')))
                        and getattr(rag, 'names_stored_answer', lambda *_: False)(database, conversation['resolved_query'])):
                    plan = planner.plan(conversation['resolved_query'])     # a question of its own, not about the thing before
            if read is None and own is None and plan is not None and (plan.get('followup') or {}).get('rule') == 'followup_context' \
                    and not crisis_question(asked) and self.not_recorded(asked, before_topic) is not None:
                plan = None                     # «буруу байвал яах вэ» after one's own marks: joined with them it found the entrance papers
            if read is None and plan is not None and plan['compound'] and len(plan['parts']) == 2 and len(plan['parts'][1]['original'].split()) <= 2 \
                    and not crisis_question(asked) and self.not_recorded(asked, before_topic) is not None:
                plan = None                     # «улсын сургууль уу, хувийн уу»: one question with two choices (1/2)
            for place, part in enumerate(plan['parts'] if plan is not None and plan['compound'] else ()):
                # «… сургууль ямар оролцоотой вэ, сургуулийн дэмжлэг байгаа болов уу»: a stored question of its own does not take the words before it (12/30)
                said_part, first = part['original'].strip(), plan['parts'][0]['original']
                if place and len(said_part.split()) > 3 and part['query'].strip() != said_part and part['query'].strip().casefold().endswith(said_part.casefold()) \
                        and getattr(rag, 'wording_of', lambda *_: ())(database, said_part) \
                        and topic_talk.stands_alone(said_part, topic_talk.topic_of(first), first, owner=bool((focus or {}).get('main'))):
                    part['query'] = said_part
            if fresh and plan is not None and admin.answers.find(asked):
                plan = read = None              # the staff's answer is to the question as asked, not to a reading of it
                conversation['resolved_query'] = asked
            hint = ''
            if off_day and (plan is None or not plan['compound']):
                # The planner would reword a day off into «яаж уулзах вэ» and answer about another day; its wording
                # only tells whom a follow-up means.
                hint = plan['parts'][0]['query'] if plan is not None and plan['changed'] else ''
                plan = None
            if day_phrase and plan is not None and plan['compound']:
                for part in plan['parts']:
                    part['query'] = tables.with_day(part['query'], day_phrase)
            def with_context(result, asked):
                """A short follow-up that found nothing («Ажилладаг юм уу» after a question about graduates) is asked
                again with the question before it; kept only when a stored, reviewed answer answers it, and then
                shown with «Таны асуултыг … гэж ойлголоо». The first answer stays otherwise (12/17: it was the
                outside reader's work before)."""
                nothing = (not result.get('answer') or result.get('answer_kind') in ('rag_generated', 'website_excerpt')
                           or result.get('reason_code') in ('selection_not_relevant', 'website_no_evidence',
                                                            'website_fragment_withheld'))
                name_missed = result.get('reason_code') in ('reception_teacher_not_found', 'unsupported_person')
                # Thanks, a greeting or a matter outside the school is no follow-up: «за баярлалаа» after a fee question
                # repeated the fee (12/24).
                if not re.search(r'\w', asked) or result.get('reason_code') in (
                        'not_recorded', 'staff_answer', 'reception_which_class', 'conversation_help', 'out_of_scope'):
                    return result
                # Not for a question the model wrote (``stored``): its words are no slips («бямба гарагт» became «бямба гаргах»).
                if (nothing or name_missed) and fresh and stored is None and not crisis_question(asked):
                    # A typing slip («хэзэ», «тулбур»): the unknown word is replaced by the nearest word of the school's
                    # own texts (spell_assist.py, no model); kept only when a stored answer or a table answers it.
                    general = for_root(root)
                    fixed = asked
                    by_terms = False
                    tables_ = getattr(getattr(rag, 'reception', None), 'tables', None)
                    if tables_ is not None:
                        # A staff name written with a slip: the name of the school's staff one or two letters away.
                        names = {part for person in tables_.staff for part in re.split(r'[.\s]+', person.name) if part}
                        fixed = fix_names(fixed, names, general) or fixed
                        # 12/21 (board names-6): a slipped department, post or room word («Компютерын … тенхимийн эрхлэгч»):
                        # the table's own word one or two letters away.
                        terms = {word.casefold() for text in ([room.purpose for room in tables_.rooms]
                                                              + [room.department for room in tables_.rooms]
                                                              + [person.department for person in tables_.staff]
                                                              + [person.role for person in tables_.staff]
                                                              # «сургалтин алба хаана бдаг ве» (12/25): an office's name.
                                                              + [service.name for room in tables_.rooms for service in room.services])
                                 for word in re.findall(r'[А-ЯӨҮЁа-яөүё]+', text or '')}
                        before_terms = fixed
                        fixed = fix_names(fixed, terms, general, keep={name.casefold() for name in names}) or fixed
                        by_terms = fixed != before_terms
                    if not has_staff_cue(asked):
                        fixed = general.correct(fixed) or fixed
                    if fixed != asked:
                        # Planned again like any question: a plain staff name is resolved by the planner.
                        again_plan = (planner.plan(fixed, previous=context_query)
                                      if planner.enabled and not crisis_question(fixed) else None)
                        again = answer_one(again_plan['parts'][0]['query']
                                           if again_plan is not None and again_plan['changed'] and not again_plan['compound']
                                           else fixed)
                        # A department head asked with slipped department words is answered as the correct spelling is (the
                        # website's grounded reading), but only when the slip was in the tables' own words (12/21, names-6).
                        if again.get('answer') and (again.get('reason_code') in ('official_website_stored_answer',
                                                                                 'source_bound_teacher_profile')
                                                    or (by_terms and again.get('reason_code') == 'source_grounded_generation')
                                                    or str(again.get('reason_code') or '').startswith('reception_')):
                            again['query'] = asked
                            again['read_as'] = fixed
                            return rag._remember(again, False)
                before = context_query.strip() if isinstance(context_query, str) else ''
                if (nothing and before and fresh and len(re.findall(r'\w+', asked)) <= 6 and not crisis_question(before)):
                    combined = ' '.join((before + ' ' + asked).split()[-40:])
                    with ROUTE_SLOTS:
                        again = rag.route(database, combined, allow_draft=False)
                    # 12/25: «дотуур байр нь?» after the years of study repeated the years of study: the stored answer the
                    # two messages find together must speak of what the new one names. A person or a room («тэр багш хаана
                    # суудаг вэ») is no part of a stored answer about something else.
                    # «харин химийнх» after the way to a job in Japan: the same facts hold for every programme.
                    # «компьютер байхгүй юм уу» after the list of programmes likewise.
                    named = _topic_stems(asked) - {'хари', 'тэгв', 'тэгэ', 'нөгө'}
                    programme = any(stem.startswith(key) or key.startswith(stem) for stem in named for key, _ in topic_talk.PROGRAMMES)
                    person = re.search(r'(?<!\w)(?:багш|хүн|өрөө|захирал|эрхлэгч)', asked.casefold())
                    held = ' '.join([str(again.get('answer') or ''), str(again.get('understood_as') or '')]).casefold()
                    if (again.get('answer') and again.get('reason_code') == 'official_website_stored_answer'
                            and not topic_talk.other_subject(asked, before, again['answer'])
                            and (programme and not person or any(stem in held for stem in named) if named else not person)):
                        again['query'] = asked
                        again['follow_up_context'] = combined
                        return rag._remember(again, False)
                    # «Танай төгсөгчид … яадаг юм бэ» · «Ажилладаг юм уу» · «Сурдаг юм уу»: only a verb is said, so it is about the
                    # talk's own subject; an extract found for the verb alone («Сайн инженер … хэрэгжүүлж сурдаг») is no answer.
                    lead = re.match(r'\s*(?:(?:танай|манай|энэ)\s+)?(\w{4,})', before, re.I)
                    if lead and re.fullmatch(r'\s*\w{2,}(?:даг|дэг|дог|дөг)\s+(?:юм\s+)?(?:уу|үү)\s*[?？.!]*\s*', asked, re.I):
                        combined = lead.group().strip() + ' ' + asked.strip()
                        with ROUTE_SLOTS:
                            again = rag.route(database, combined, allow_draft=False)
                        if again.get('answer') and lead.group(1).casefold()[:5] in again['answer'].casefold():
                            again['query'] = asked
                            again['follow_up_context'] = combined
                            return rag._remember(again, False)
                        return self.wordless(asked, 'Юуны тухай асууж байгаагаа нэмж бичнэ үү. Жишээ нь: '
                                             '«Номын сан хэдэн цагт ажилладаг вэ?»')
                return result

            said_as = (body['query'], conversation['resolved_query'])
            small = small_talk.kind_of(*said_as) if fresh and stored is None and not done and not any(map(question_reader.private, said_as)) else ''
            if small:
                read = plan = dated = None
                hint = ''
                result = dict(self.small_reply(small, conversation['resolved_query']), settled=True)
            elif done:
                read = plan = dated = None
                hint = ''
                result = self.talk_reply(conversation['resolved_query'], done, said)
            elif readable and topic_talk.somebody_else(conversation['resolved_query']):
                # «үгүй, өөр хүн» repeated the same person's card (12/25 review).
                read = None
                result = self.wordless(conversation['resolved_query'], 'Хэний тухай асууж байгаагаа нэрээр нь бичнэ үү. Жишээ нь: '
                                       '«Б.Болормаа багш». Албан тушаал, анги, хичээлээр нь ч асууж болно.')
            elif readable and read is None and dialogue and dialogue.which_one(conversation['resolved_query'], focus):
                # «япон хэлний багш нар» named eight · «тэр багш хаана суудаг вэ»: asked back, never guessed (12/27).
                names, wanted = dialogue.which_one(conversation['resolved_query'], focus)
                focus = dict(focus, ask=wanted) if wanted else focus
                result = self.wordless(conversation['resolved_query'], 'Аль багшийг асууж байна вэ? Нэрийг нь бичээрэй: ' + ', '.join(names) + '.')
            elif (readable and read is None and topic_talk.unclear(conversation['resolved_query'], talk=bool(context_query or focus))):
                result = self.wordless(conversation['resolved_query'], 'Юуны тухай асууж байгаагаа нэмж бичнэ үү. Жишээ нь: '
                                       '«Номын сан хэдэн цагт ажилладаг вэ?»')
            elif read and not plan['compound']:
                result = answer_one(plan['parts'][0]['query'])
                result['query'] = conversation['resolved_query']
                if read['alone']:
                    result['read_as'] = read['question']
                result = rag._remember(result, False)
            elif plan is None or not plan['changed']:
                result = with_context(answer_one(conversation['resolved_query']), conversation['resolved_query'])
            elif not plan['compound']:
                result = with_context(answer_one(plan['parts'][0]['query']), conversation['resolved_query'])
                result['query'] = conversation['resolved_query']
                if isinstance(result.get('answer'), str) and result.get('answer_kind') != 'rag_generated':
                    # 12/21: the planner's wording («Сургалтын орчин ямар вэ?» for «Сургуульд wifi байдаг уу?») lost the asked
                    # thing; the line that holds it (the wireless internet, an e-mail, a phone) comes first again.
                    from answer_presentation import asked_line_first, direct_first
                    result['answer'] = direct_first(result['query'], result['answer'])
                    if result.get('answer_faq_id'):
                        result['answer'] = asked_line_first(result['query'], result['answer'])
                # Stored again under the visitor's own wording, which the page sends back to be spoken.
                result = rag._remember(result, False)
            else:
                answers = [self.last_look(answer_one(part['query']), part['query'], said) if fresh else answer_one(part['query']) for part in plan['parts']]
                result = compose_parts(conversation['resolved_query'], plan, answers)
                if not result.get('answer') and not result.get('referral'):
                    result = attach_referral(result, rag.referral, rules=rag.topic_rules, locate=rag._office_place)
                result = rag._remember(result, False)
            if said is not None and not done and not small:
                def apart(text):
                    """The message read without the talk; only a sure answer counts (a stored one, a table, a rule)."""
                    bare = planner.plan(text) if readable else None
                    one = answer_one(bare['parts'][0]['query'] if bare is not None and bare['changed'] and not bare['compound'] else text)
                    reason = str(one.get('reason_code') or '')
                    one['query'] = text
                    return one if reason in SURE_ANSWERS or reason.startswith('reception_') else None

                if not (read and read.get('topic') and result.get('answer')):
                    # A message a rule has read whole is answered: «хэдэн давхарт» after the canteen went on to be read by
                    # itself and got the floor of another room (12/27).
                    result = self.within_talk(result, asked, said, apart)
            if not done and fresh and dated is None and (plan is None or not plan['compound']):
                result = self.last_look(result, asked, said, meant)
                if meant is None and near_answer.asks_as_firm(asked) and not question_reader.private(asked) and result.get('answer_faq_id') and (
                        rag.unsaid(database, result['answer_faq_id'], asked) == ['компани'] or near_answer.takes_trainees(asked)
                        or result['answer_faq_id'] == 'faq.contact' and WHOM_TO_SEE.search(asked)):
                    # «манай компани дээр хийлгэж болох уу» got the students' own practice as its answer when the model did not reply (12/29).
                    result, _ = self.one_message(dict(query=asked, no_log=True), meant=question_reader.Asked(asked, '', () if near_answer.takes_trainees(asked) else (result['answer_faq_id'],), 'career'))
                result = self.talk_office(result, said, topic_talk.topic_of(asked, before_topic))
                if said is not None and not result.get('answer') and result.get('suggestions') and len(asked.split()) <= 6:
                    # Questions offered under «олдсонгүй» must be about the talk («чөлөө авах» got «Япон хэл хэдэн цаг үздэг вэ»).
                    known = talk_memory._keys(asked + ' ' + said.spoken())
                    result['suggestions'] = [one for one in result['suggestions'] if any(talk_memory._held(word, known) for word in near_answer.words_of(one)[0])]
            if dated is not None:
                conversation['resolved_query'] = result['query'] = asked
                result = rag._remember(result, False)
            elif hint and result.get('answer') and not tables.dated_contact(asked) and tables.dated_contact(hint):
                result['answer'] = (result['answer'].replace(' Сургалтын албанаас тодруулна уу.', '')
                                    + tables.dated_contact(hint))
                result = rag._remember(result, False)
            if crisis_followup:
                result['query'] = raw_query
                result = rag._remember(result, False)
            if plan is not None and plan['changed']:
                result['question_plan'] = plan
            # What the next short question refers to (question_planner.context_for, 11/28 (3)).
            result['context_query'] = context_for(result, plan) or result.get('query')
            # 12/04: a short follow-up answered as a fuller question («Тийм боломж байгаа юу» after a question about
            # Japan) keeps that fuller question as the context, so the next short one («Яаж явдаг вэ») still has it.
            # Only when the reply itself names no person or office to carry on with: context_for found nothing, or
            # only the visitor's own short words again (review, 12/04).
            if read and read['question'].startswith(topic_talk.FEE_QUESTION):
                result['context_query'] = topic_talk.FEE_QUESTION      # the year's fee stays the subject, not the registration's
            carried = context_for(result, plan)
            own_words = {(result.get('query') or '').strip(), conversation['resolved_query'].strip()}
            if ((carried is None or carried.strip() in own_words) and result.get('answer')
                    and isinstance(result.get('read_as'), str) and result['read_as'].strip()):
                result['context_query'] = result['read_as'].strip()
            if (not result.get('answer') and context_query and read is None and result.get('route') != 'D'
                    and len(re.findall(r'\w+', raw_query)) <= 3):
                result['context_query'] = context_query     # «маргааш бол» that found nothing does not end the subject
            if dialogue:
                crisis = result.get('reason_code') == 'safety_support'
                result['focus'] = {} if crisis else dialogue.after(
                    result, focus, None if read and read.get('topic') else read, conversation['resolved_query'])
                topic = topic_talk.topic_of(conversation['resolved_query'], before_topic)
                if topic and not crisis:
                    result['focus']['topic'] = topic
            if result.get('follow_up_context'):
                result['context_query'] = result['follow_up_context'][:300]
            if (small or result.get('reason_code') == 'no_words') and context_query:
                # «👍», «???», «чи робот уу» between two questions: the talk goes on from where it was (12/25 review).
                result['context_query'] = context_query
                if dialogue:
                    result['focus'] = dialogue.checked(focus)
            if result.get('reason_code') == 'safety_support':
                # Not the visitor's words: a long message cut at 300 characters lost the crisis sentence.
                result['context_query'] = ABUSE_CONTEXT if abuse_question(conversation['resolved_query']) else CRISIS_CONTEXT
            about = result.pop('talk_about', None)
            if about is not None:
                # An answer given again, in part or in full leaves the talk where that answer was.
                result['context_query'], result['focus'] = about.context or about.asked, about.focus
                of_item = dialogue.item((done or {}).get('item')) if dialogue else None
                if of_item:                     # «2 дахь нь юу вэ»: the talk is about that one now («эрхлэгч нь хэн бэ»)
                    result['context_query'], result['focus'] = of_item
            if latin:
                result['latin_script'] = dict(original=raw_query, read_as=latin)   # «Ингэж ойлголоо: …»
            if result.get('reason_code') != 'safety_support':
                result['turn_id'] = talks.keep(talk_memory.Entry(
                    asked=raw_query if not latin else latin, read=str(result.get('read_as') or conversation['resolved_query']),
                    text=result.get('answer') or '', reason=str(result.get('reason_code') or ''), kind=str(result.get('answer_kind') or ''),
                    faq=str(result.get('answer_faq_id') or ''), citations=result.get('citations') or [], context=result.get('context_query') or '',
                    focus=result.get('focus') or {}, offers=list(result.get('suggestions') or []), whole=result.pop('talk_whole', ''),
                    act=acted.kind if done else '', of=about.turn_id if about is not None else '', item=(done or {}).get('item') or '',
                    office=re.sub(r'\s*\(.*', '', str((result.get('referral') or {}).get('office') or (result.get('focus') or {}).get('office') or '')),
                    place=str((result.get('referral') or {}).get('office') or '')))
                if str(result.get('answer') or '').rstrip().endswith('…'):
                    result['more'] = 'Бүтнээр нь'
            context_started = time.perf_counter()
            if 'clarification_id' in body:
                result_corpus = (result.get('rag') or {}).get('corpus_id')
                if result['package_id'] != package_id or (result_corpus is not None and result_corpus != corpus_id):
                    raise ClarificationConflict('Тодруулах үед мэдээлэл шинэчлэгдсэн. Бүтэн асуултаа дахин илгээнэ үү.')
            conversation['clarification_id'] = clarification_context.issue(result, allow_draft=False)
            conversation['context_latency_ms'] = round((context_elapsed + time.perf_counter() - context_started) * 1000, 3)
            result['conversation'] = conversation
            result['input_lineage'] = input_lineage
            result['content_release'] = {'activation_token': release_token}
            if knowledge is not None:
                try:
                    result['knowledge'] = knowledge.place(result, conversation['resolved_query'])
                except Exception:
                    pass
            return result, dict(kind={'raw_stt': 'voice', 'edited_stt': 'edited_voice'}.get(input_lineage['kind'], 'typed'), read=latin or plain_query,
                                acted=bool(acted),
                                typed='clarification_id' not in body and not acted and not done and dated is None)

        def rate_answer(self, body):
            """«Тус болсон уу?» / «буруу / дутуу» for one shown answer: a week's count, no text (answer_feedback.py)."""
            if set(body) != {'token', 'choice'}:
                raise ValueError('Зөвхөн token, choice өгнө.')
            counted, flagged = feedback.mark(body['token'], body['choice'])
            if flagged:
                question_log.flag(*flagged)
            return self.send_json(200, {'counted': counted})

        def speak(self, body):
            """The reply the page shows, read aloud; the stored answer is looked up again, not trusted from the page."""
            if set(body) - {'query', 'voice', 'package_id', 'response_id', 'release_token'}:
                raise ValueError('Зөвшөөрөөгүй талбар байна.')
            if body.get('release_token') != release_token:
                return self.error(409, 'Мэдээлэл шинэчлэгдсэн. Асуултаа дахин илгээнэ үү.')
            query = body.get('query')
            if not isinstance(query, str) or not query.strip() or len(query) > 1000:
                raise ValueError('Асуулт буруу.')
            current = content_policy.route(database, query.strip(), allow_draft=False)
            if body.get('package_id') != current['package_id']:
                return self.error(409, 'Мэдээлэл шинэчлэгдсэн. Асуултаа дахин илгээнэ үү.')
            response_id = body.get('response_id')
            if response_id is not None:
                if not isinstance(response_id, str) or not re.fullmatch(r'[0-9a-f]{32}', response_id):
                    raise ValueError('Хариултын ID буруу.')
                try:
                    current = rag.recall(response_id, query.strip(), current['package_id'], False)
                except ValueError as error:
                    return self.error(409, str(error))
            teacher_bundle = current.get('teacher_media_bundle_id')
            if teacher_bundle is not None:
                teacher_state = teachers.status()
                if not teacher_state.get('available') or teacher_bundle != teacher_state.get('bundle_id'):
                    return self.error(409, 'Багшийн танилцуулга шинэчлэгдсэн. Асуултаа дахин илгээнэ үү.')
            spoken = private_spoken_text(current)     # no staff mobile is read aloud (12/09 code review #2)
            result = voice.synthesize(spoken, body.get('voice'))
            if teacher_bundle is not None:
                # The teacher's source page changed while the sound was made: old words are not played (12/23, from 8765).
                teacher_state = teachers.status()
                if not teacher_state.get('available') or teacher_bundle != teacher_state.get('bundle_id'):
                    voice.reset([result['id']])
                    return self.error(409, 'Багшийн танилцуулга шинэчлэгдсэн. Асуултаа дахин илгээнэ үү.')
            result.update(route=current['route'], package_id=current['package_id'], spoken_text=spoken,
                          citations=current['citations'], answer_kind=current.get('answer_kind'))
            return self.send_json(200, result)

        def do_POST(self):
            self._body_bytes_read = 0
            if not self.local_request():
                return self.error(403, 'Зөвхөн энэ компьютерын хуудаснаас дуудна.')
            path = unquote(urlsplit(self.path).path)
            staff = not public['enabled'] and path.startswith('/api/admin/')
            if not staff and (path not in POST_PATHS or (public['enabled'] and not public_allows('POST', path, public))):
                return self.error(404, 'Ийм үйлдэл алга.')
            try:
                if path == '/api/voice/transcribe':
                    audio = self.read_body(MAX_AUDIO_BYTES)
                    self.gemini_authorized()
                    return self.send_json(200, voice.transcribe_gemini(
                        audio, self.headers.get_content_type(),
                        consent=self.headers.get('X-Gemini-Audio-Consent') == 'send-this-audio', live=False))
                body = self.read_json(ADMIN_BODY if staff else MAX_BODY)
                if staff:
                    return self.admin_reply(path, body)
                if path.startswith('/api/voice/gemini/'):
                    self.gemini_authorized()
                    if admin.account.exists():      # 12/26: visitors change nothing; the key moved behind the sign-in
                        raise PermissionError('Дуу таних түлхүүрийг зөвхөн сургуулийн ажилтан «Админ» хэсгээс солино.')
                    if path.endswith('/clear'):
                        if body != {}:
                            raise ValueError('Түлхүүр арилгах хүсэлт хоосон object байна.')
                        return self.send_json(200, voice.gemini.clear())
                    return self.send_json(200, voice.gemini.configure(body))
                if path == '/api/conversation/reset':
                    if set(body) != {'clarification_ids'}:
                        raise ValueError('Зөвхөн clarification_ids жагсаалт өгнө.')
                    return self.send_json(200, clarification_context.reset(body['clarification_ids']))
                if path == '/api/voice/reset':
                    if set(body) != {'ids'}:
                        raise ValueError('Зөвхөн ids жагсаалт өгнө.')
                    return self.send_json(200, voice.reset(body['ids']))
                if path == '/api/voice/speak':
                    return self.speak(body)
                if path == '/api/feedback':
                    return self.rate_answer(body)
                return self.send_json(200, self.answer_question(body))
            except VoiceRuntimeError as error:
                self.close_connection = True
                return self.send_json(error.status, {'error': str(error), 'code': error.code})
            except TeacherMediaError:
                return self.error(503, 'Багшийн танилцуулгыг шалгаж чадсангүй. Түр хүлээгээд дахин оролдоно уу.')
            except PermissionError as error:
                return self.error(403, str(error))
            except ClarificationConflict as error:
                return self.error(409, str(error))
            except ValueError as error:
                return self.error(400, shown_error(error, 'Хүсэлтийг уншиж чадсангүй. Асуултаа дахин бичнэ үү.'))
            except KeyError:
                return self.error(404, 'Хадгалсан мэдээлэл олдсонгүй.')
            except (OSError, sqlite3.Error):
                return self.error(503, 'Мэдээллийн сан бэлэн биш байна.')
            except RuntimeError as error:
                return self.error(503, shown_error(error, 'Одоо хариулж чадсангүй. Түр хүлээгээд дахин оролдоно уу.'))
            except Exception as error:
                # The connection was dropped without a word. Where it happened goes to the console, never what was asked.
                frame = error.__traceback__
                while frame.tb_next is not None:
                    frame = frame.tb_next
                print('500', type(error).__name__, Path(frame.tb_frame.f_code.co_filename).name, frame.tb_lineno, file=sys.stderr)
                return self.error(500, 'Дотоод алдаа гарлаа. Асуултаа өөрөөр бичиж дахин оролдоно уу.')

        def do_PUT(self):
            self.error(405, 'Энэ сервер PUT дэмжихгүй.')

        def do_DELETE(self):
            self.error(405, 'Энэ сервер DELETE дэмжихгүй.')

        def do_OPTIONS(self):
            self.error(405, 'Энэ сервер зөвхөн GET, POST дэмжинэ.')
        do_PATCH = do_TRACE = do_OPTIONS

    made = ChatHTTPServer(('127.0.0.1', port), Handler)
    made.prepare = lambda: getattr(rag, 'prepare_stored', lambda *_: 0)(database)
    return made


def already_running(port):
    """Whether this chat server already answers on the port (started twice: open the page, do not fail)."""
    import urllib.request
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f'http://127.0.0.1:{port}/api/status', timeout=3) as response:
            return json.loads(response.read(65536)).get('service') == 'nmct-assistant-chat'
    except (OSError, ValueError, AttributeError):
        return False


WARM_UP_QUESTIONS = ('Сургалтын төлбөр хэд вэ?', 'Номын сан хаана байдаг вэ?', 'Сургуулийн түүхийн талаар')


def warm_up(url, prepare=None):
    """11/30, the user: the first question after a start took 21 s (the search models load on first use). Ask a few
    ordinary questions in the background once the server listens, so a visitor's first question does not wait.
    ``prepare``: the stored questions are read into the search too; the first visitor nothing answered at once waited 35 s for
    that, and everybody behind them (12/30)."""
    import threading
    import urllib.request

    def ask_all():
        for query in WARM_UP_QUESTIONS:
            # 2026-12-09: own Origin (the public profile needs one on a POST) and no_log (not a visitor's question).
            request = urllib.request.Request(url + '/api/route', data=json.dumps({'query': query, 'no_log': True}).encode('utf-8'),
                                             headers={'Content-Type': 'application/json', 'Origin': url}, method='POST')
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    response.read()
            except Exception:
                return
        if prepare is not None:
            prepare()

    threading.Thread(target=ask_all, name='warm-up', daemon=True).start()


def main():
    parser = argparse.ArgumentParser(description='ШМТК-ийн ухаалаг туслах — чатын сервер')
    parser.add_argument('--port', type=int, default=PORT)
    parser.add_argument('--open', action='store_true', help='хуудсыг хөтчөөр нээнэ')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('--port must be between 1 and 65535')
    url = f'http://127.0.0.1:{args.port}'
    if already_running(args.port):
        print(f'ШМТК-ийн ухаалаг туслах аль хэдийн ажиллаж байна: {url}', flush=True)
        if args.open:
            import webbrowser
            webbrowser.open(url)
        return
    with make_server(port=args.port) as server:
        print(f'ШМТК-ийн ухаалаг туслах: {url}  (зогсоох: Ctrl+C)', flush=True)
        warm_up(url, server.prepare)
        if args.open:
            import webbrowser
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
