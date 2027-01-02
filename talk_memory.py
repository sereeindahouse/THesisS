"""The talk so far: what the chat itself answered, so that the next message can be about it (2026-12-26).

The user, 12/26: after two messages the chat had forgotten what it had said, gave information beside the point and showed
where information stands instead of giving it. The cause: only the visitor's previous *question* came with a message.
«харуул», «бүтнээр нь», «2 дахь нь», «тийм үү», «өөр юу байна» are about the previous *answer*, and with no answer at hand they
were searched as new questions and got «мэдээлэл олдсонгүй». In 196 trial messages this was the most frequent mistake.

The server therefore keeps its own replies (in memory only, one hour, never written to disk). The page sends back the
numbers of the replies it shows, never their text, so a page cannot put words into an answer. Three things use them:

``act_of``      reads a message about the previous answer (show it whole, go on, the second one, shorter, is that so, where is
                it from, what else, go back …). Such a message is never searched.
``Talk.do``     carries it out with the reply's own text and the school page or rule it was taken from.
``Talk.point``  finds the lines of the talk's own answers and sources that say what a short follow-up asks («хэдэн голч
                шаарддаг вэ» in a talk about one scholarship). Used when the search found nothing, or found again the very text
                that was just shown.

Every line shown is a line of the school's texts or of a stored answer; the module's own words only say what is shown.
No model.
"""
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import lru_cache
from math import log
import re
import threading
import time
from uuid import uuid4

from answer_types import expected_value, value_supported
from website_sections import MAX_ANSWER_CHARS, is_document, same_word, stem

LIFETIME, LIMIT, LENGTH = 3600, 3000, 12
IDENTITY = re.compile(r'[0-9a-f]{32}')
NOTHING_MORE = 'Энэ талаар байгаа мэдээлэл энэ хүртэл.'


def plain(text):
    """Lower case, without punctuation; «9-р», «Ё.Түвшин» keep their marks between letters."""
    text = re.sub(r'(?<!\w)[^\w\s]+|[^\w\s]+(?!\w)', ' ', str(text or '').casefold())
    return ' '.join(text.split())


# ---- a message about the previous answer --------------------------------------------------------------------------
@dataclass(frozen=True)
class Act:
    kind: str           # more, again, short, nth, other, sure, source, why, meaning, how, then, back, recap, reject, yes, no
    number: int = 0     # which item: 1 …; -1 the last
    rest: str = ''      # the visitor's words beside the act itself
    then: str = ''      # the question that follows it («… рүүгээ буцъя, тэр төгсөөд юу хийх вэ»)


_FILLER = frozenset('''за тэр тэрийг тэрийгээ энэ энийг энийгээ үүнийг үүнийгээ түүнийг нь надад бидэнд над миний аа даа дээ дөө л ч юу юуг юм юмаа шүү
    харин тэгвэл тэгээд тэгэхээр одоо бас нэг гүй гэж гэсэн гэсэн та чи танд уу үү вэ бэ бол байна бна бн байгаа бга бгаа бгаам өө ээ оо
    хариулт хариултаа хариултыг мэдээлэл мэдээллийг мэдээллээ текст текстийг текстээ би бидэнд өгөөч өгнө өгөх өгье өгөөрэй өгч
    хэл болох болно чадах уу юу хүсэж хүсэж гээд please плиз plz өнөөх нөгөө нөгөөх нөгөөхийг дээрх дээрхийг дээрхийгээ өмнөх сая хэлсэн
    хэлсэнээ хэлснээ хариулсан зүгээр бүр тэгээч оронд харахыг хармаар мэдмээр мэдэхийг хэрэгтэй гэхдээ нээх их маш арай
    жаахан бага ер ерөөсөө эхлээд уучлаарай шд шдээ гэсийн гсн болж байж'''.split())
_WORDS = dict(
    show=re.compile(r'харуул\w*|харий|харъ\w+|харья|харах|үзүүл\w*|үзье|үзэх|үзмээр|гарга\w*|унш(?:ъя|ья|их|маар)|дэлгэ(?:ж|эд|эж)?|'
                    r'жагса(?:аж|аагаад|аач|аагаач|ааж)|хэл(?:ээдэх|ээд|ье|ээч|ээрэй|ж|нэ|эх|чих|чээ|дээ|үүл\w*)|бич(?:ээч|ээрэй|ж)|явуул\w*|тавь\w*|тайлбарла\w*'),
    full=re.compile(r'бүтэн\w*|бүтн\w*|бүхэл\w*|бүрэн|бүгд\w*|бүх(?:ий|ийг|нийг|лийг|эл|энэ)?|гүйц\w*|дэлгэрэнгүй\w*|дэлгэрүүл\w*|нарийн\w*|'
                    r'нарийвчил\w*|нарийвчлан|тодорхой(?!лолт)\w*|задал\w*|задлан|дутуу\w*|илүү'),
    next=re.compile(r'цааш\w*|үргэлжл\w*|үргэлжилсэн|үлдс\w*|үлдэгд\w*|үлдэгсэд'),
    again=re.compile(r'дахи(?:н|ад)|ахи(?:н|ад)|давт\w*'),
    short=re.compile(r'богино\w*|богин\w*|товч\w*|товчил\w*|хураангуй\w*|хялбар\w*|энгий\w*|амархан'))
_ACT_WORDS = ('харуул', 'харуулаач', 'үзүүлээч', 'бүтнээр', 'бүтэн', 'бүгдийг', 'гүйцээ', 'гүйцээж', 'гүйцээгээд', 'дэлгэрэнгүй', 'дэлгэрүүлээч',
              'дэлгэрүүл', 'цааш', 'цаашаа', 'үргэлжлүүл', 'үргэлжлүүлээч', 'үлдсэн', 'дахиад', 'дахин', 'давтаад', 'богино', 'богиноор',
              'товчхон', 'тодорхой', 'хураангуй')
_ORDINALS = {'эхний': 1, 'эхнийх': 1, 'эхнийхийг': 1, 'эхнийхийнх': 1, 'нэгдүгээр': 1, 'нэгдэх': 1, 'нэг': 1, 'хоёрдугаар': 2, 'хоёрдахь': 2, 'хоёр': 2, 'хоердугаар': 2, 'хоер': 2,
             'гуравдугаар': 3, 'гуравдахь': 3, 'гурав': 3, 'дөрөвдүгээр': 4, 'дөрөв': 4, 'тавдугаар': 5, 'тав': 5, 'зургаа': 6, 'долоо': 7,
             'сүүлийн': -1, 'сүүлийнх': -1, 'сүүлийнхийг': -1, 'сүүлчийн': -1, 'сүүлчийнх': -1}
_LEAD = r'(?:(?:за|тэр|нөгөө|харин|тэгвэл|тэгээд|тэгэхээр|дээрх|жагсаалтын|дээрхийн|энэ|үүний|тэдний|тэднээс|үүнээс)\s+)*'
_TAIL = (r'(?:\s+(?:нь|чинь|юу|юуг|юм|ямар|гэж|гэдэг|гэсэн|үг|вэ|бэ|уу|үү|талаар|тухай|талаарх|зүйл|хариулт|байна|байсан|билээ|бол|дэлгэрэнгүй\w*|дэлгэрүүл\w*|'
         r'харуул\w*|хэлээч|хэлж|өгөөч|тайлбарла\w*|бүтнээр|мэдээлэл|надад))*')
_NTH = re.compile(_LEAD + r'(?:(\d{1,2})\s*-?\s*(?:дахь|дэх|дахийг|дэхийг|дугаар|дүгээр|дугаарх|р)?|(' + '|'.join(sorted(_ORDINALS, key=len, reverse=True))
                  + r')(?:\s+(?:дахь|дэх|дахийг|дэхийг|дугаарх))?)(\s+(?:нь|чинь|зүйл\w*|ийг|мөр|цэг|хэсэг|заалт))?' + _TAIL)
_NTH_ASKS = re.compile(r'(?:за\s+|тэгвэл\s+|тэгээд\s+)?(?:(\d{1,2})\s*-?\s*(?:дахь|дэх)|(' + '|'.join(sorted((word for word in _ORDINALS if word.endswith(('х', 'хь'))), key=len, reverse=True))
                       + r'|(?:хоёр|хоер|гурав|дөрөв|тав|зургаа|долоо)(?=\s+(?:дахь|дэх)))(?:\s+(?:дахь|дэх))?)(?:\s+нь)\s+'
                       r'((?:яг\s+)?(?:\S+\s+){0,4}?(?:ямар|хэд|хэдэн|хэзээ|хаана|яаж|хэн|юунд|юу(?=\s+(?!вэ|бэ|юм|гэ|байна|бн)\w))(?!\w).*)')
_OTHER = re.compile(r'(?:(?:за|тэгвэл|тэгээд|харин|үүнээс|тэднээс|энэнээс)\s+)*(?:өөр|бусад|үлдсэн)(?:\s+(?:юу|ямар|нэг|нь|юм|ч|илүү))*'
                    r'(?:\s+([^\W\d]{3,}))?(?:\s+(?:байна|байдаг|бий|бн|бна|бга|бгаа|байгаа|бдаг|байхгүй|байсан|хэлээч|харуулаач|гсн|гэсэн|гээд|асуусан))*'
                    r'(?:\s+(?:уу|юу|үү|вэ|бэ|юм|нь))*')
_SURE = re.compile(r'(?:за\s+)?(?:тийм\s+(?:үү|юу|биз|байх\s+нь|юм\s+уу)|нээрээ(?:\s+(?:юу|үү))?|үнэн(?:\s+(?:үү|юу))?|үнэхээр(?:\s+(?:үү|юу))?|зөв(?:\s+(?:үү|юу|биз))|'
                   r'(?:та\s+|чи\s+)?итгэлтэй\s+байна\s+уу|баттай\s+юу)')
_SOURCE = re.compile(r'(?:(?:би\s+)?(?:итгэхгүй|итгэж\s+чадахгүй)\s+(?:байна|бна|л\s+байна)\s+|(?:худлаа|үнэн\s+үү|тийм\s+үү|үнэхээр\s+үү)\s+)?'
                     r'(?:(?:(?:энэ|тэр|үүнийг|энийг|тэрийг|энэ\s+мэдээллийг|мэдээллээ)(?:\s+чинь)?\s+)?(?:та\s+|чи\s+)?(?:хаанаас|юунаас)\s+'
                     r'(?:ав|ол|мэд|гар|унш|хар)\w*(?:\s+(?:юм|вэ|бэ|мэдээлэл|хариулт|тоо|үнэ|энэ|тэр|энийг|үүнийг|чинь))*|(?:энэний\s+|үүний\s+)?эх\s+сурвалж(?:\s+(?:нь|чинь))?'
                     r'(?:\s+(?:юу|хаана|хаанаас))?(?:\s+(?:вэ|бэ))?|(?:энэ\s+|тэр\s+)?(?:(?:сургуулийн\s+)?албан(?:ы|\s+ёсны|\s+ёсоор)\s+)(?:мэдээлэл|эх\s+сурвалж)(?:\s+(?:мөн|байгаа|юм))?(?:\s+(?:үү|уу|юу))?|'
                     # «сайтаас нь авсан юм уу», «солигдоогүй юу, үнэн үү»: where it is from and how old
                     r'(?:танай\s+|сургуулийн\s+)?(?:сайт|хуудас)\w*с(?:\s+нь)?\s+(?:авсан|уншсан)(?:\s+(?:юм|мэдээлэл))*\s+(?:уу|юу)|'
                     r'(?:(?:тэр|энэ|одоо|бас)\s+)*(?:солигд|өөрчлөгд|хуучир)\w+(?:\s+(?:юу|уу|үү|юм))+(?:\s+(?:үнэн|тийм)\s+үү)?)')
# «үнэхээр 100 хувь уу, худлаа юм биш биз»: whether one thing the answer says is so.
_CLAIM = re.compile(r'(?:үнэхээр|нээрээ|үнэндээ)\s+(.{2,40}?)\s+(?:уу|үү|юу)(?:\s+(?:худлаа|үнэн|буруу)\s+.*)?')
# «дээр хэлсэн ангийн багшийн өрөөг дахиад хэлээч», «түрүүний мэргэжлүүдээ», «сая захирал гэсэн хүний имэйл»: an earlier reply of the talk.
_EARLIER = re.compile(r'(?<!\w)(?:(?:(?:хамгийн\s+)?(?:эхний|эхэнд)|түрүүн|түрүүнд|дээр|дээрээ|сая|саяхан|өмнө|өмнө\s+нь|эхэнд|эхлээд|анх)\s+(?:чиний\s+|таны\s+|миний\s+|бидний\s+)?'
                      r'(?:хэлсэн|хэлж\s+байсан|асуусан|ярьсан|бичсэн|дурдсан|гарсан|өгсөн|харуулсан|жагсаасан)\w*|түрүүний|түрүүнийх\w*|түрүүчийн|өмнө\s+нь(?=\s.*(?:гэсэн\s+билээ|гэлээ|гэсэн\s+бэ|байлаа)\s*$)|эхний\s+яриад\s+байсан|сая(?=\s+\S+\s+(?:гэсэн|гэдэг)\s))(?!\w)')
_FIELDS = (('өрөө', 'өрөө нь хаана байдаг вэ'), ('имэйл', 'имэйл нь юу вэ'), ('мэйл', 'имэйл нь юу вэ'), ('утас', 'утас нь хэд вэ'), ('утс', 'утас нь хэд вэ'),
           ('хаяг', 'хаана байдаг вэ'), ('цаг', 'хэдэн цагт ажилладаг вэ'), ('нэр', 'хэн бэ'))
_LINK = re.compile(r'(?:(?P<from>.*?)\s+)?(?:линк|холбоос|url|вэб\s*хаяг)\w*(?:\s+(?:нь|өг\w+|байна|байгаа|бий|явуул\w*|хаана|юу|уу|вэ))*')
# «тэр тоо хэдэн оных вэ»: how old the shown information is.
_DATED = re.compile(r'(?:(?:тэр|энэ|дээрх|эдгээр)\s+)?(?:тоо|хувь|мэдээлэл|статистик|судалгаа)\w*(?:\s+(?:чинь|нь))?\s+(?:хэдэн|хэддүгээр|аль)\s+(?:он|жил)\w*(?:\s+(?:вэ|бэ|мэдээлэл|юм|тоо))*')
_NAMES = re.compile(r'(?:(?:за|тэдний|тэдгээрийн|багш\s+нарын|тэр|тэгээд)\s+)*(?:нэрс|нэрсийг|нэрсийнх|нэрнүүдийг|нэр\s+нэрээр)(?:\s+(?:нь|бич\w*|хэл\w*|харуул\w*|өг\w+|жагсаа\w*|юу|хэн|вэ|бэ))*')
_HEARD = re.compile(r'(.{3,60}?)\s+(?:гэж|гэдэг|гээд)\s+(?:сонс|унш|хэл|мэд|бич|дуул)\w*(?:\s+(?:юм|шүү|дээ|л|байна|байсан))*')
# «хаанаас», «хаана нь асуух вэ», «хаана очиж төлөх вэ», «өрөө нь хаана байдаг гэсэн», «хэнд хандах юм»: the office just named.
_WHERE = re.compile(r'(?:(?:за|яахав|үүнийг|энийг|тэгвэл|тэгээд|тэр|тэрний|тэрийг|нь|чинь|энэ|талаар|яг|одоо)\s+)*(?:(?:хаана|хаанаас|хаашаа|хэнээс|хэнд|хэнтэй)(?:\s+(?:нь|очиж|очоод|вэ))*'
                    r'(?:\s+(?:асуу|ас|ав|ханд|төл|оч|уулз|яв|лавл|хэл|өг|холбогд)\w*)?|(?:тэр\s+)?(?:өрөө|алба|байршил)(?:ны|н)?(?:\s+(?:нь|чинь))?(?:\s+(?:хаана|хэд|аль|хэдэн\s+тоот))?)'
                    r'(?:\s+(?:нь|вэ|бэ|юм|байдаг|байна|болох|гэсэн|энэ|талаар|тэр|бн|бдг|билээ|ёстой))*')
# «хэд хүртэл онгорхой», «8 цагаас онгойдог уу», «804 руу хэдэн цагт очих вэ», «бямбад ажиллах уу»: the hours of the office just named.
_OPEN = re.compile(r'(?:(?:за|тэгвэл|тэгээд|тэр|нь|чинь|тэнд|маань|би|тийш\w*|\d{3,4}\s+(?:руу|рүү|тоот\w*))\s+)*(?:(?:өглөө\s+)?(?:хэд|хэдэн\s+цаг|\d{1,2}\s+цаг|хэдэн\s+цагаас\s+хэдэн\s+цаг|хэдээс\s+хэдэн\s+цаг)(?:аас|ээс)?(?:\s+хүртэл)?'
                   r'\s+(?:онгорхой|нээлттэй|ажилла\w*|ажилд\w*|онгойд\w*|нээ\w*|хаа\w*)|(?:хэдэн\s+цагт|хэдэд|хэдээс|хэзээ)\s+(?:очи\w*|оч\w*|ир\w*|онгой\w*|нээ\w*|хаа\w*|таар\w*|ажилла\w*)'
                   r'|цаг(?:ийн\s+хуваарь)?(?:\s+нь)?\s+(?:хэд|хэдээс|хэдэн\s+цаг)(?:\s+хүртэл)?|(?:бямба|ням)\w*(?:\s+гара?г\w*)?\s+(?:ажилла\w*|онгорхой|нээлттэй|очиж\s+болох)|хэд\s+хүртэл)'
                   r'(?:\s+(?:вэ|бэ|юм|уу|үү|юу|байдаг|байна|болох|нь|хэрэгтэй|ёстой|дээр|зүгээр))*')
_WHO_DOES = re.compile(r'(?:(?:за|тэгвэл|тэр|энэ)\s+)*(?:үүнийг|энийг|тэрийг|түүнийг|(?:энэ|тэр)\s+(?:асуудлыг|ажлыг)|үүнд)\s+хариуц\w+(?:\s+(?:хүн|багш|ажилтан))?(?:\s+нь)?\s+(?:хэн|аль)(?:\s+(?:вэ|бэ|юм))*')
_WHY = re.compile(r'(?:(?:за|харин|тэр|энэ|тэгээд|тэгвэл|нь)\s+)*яагаад(?:\s+(?:вэ|бэ|ийм|тийм|гэж|юм|нь|тэгдэг|ингэдэг|байдаг|байхгүй|уу))*')
_MEANING = re.compile(r'(?:би\s+)?(?:(?:монголоор|энгийнээр|өөрөөр)\s+(?:хариул|хэл|тайлбарла)\w*(?:\s+өгөөч)?\s+)?(?:сайн\s+|юу\s+ч\s+|нээх\s+)?ойлго(?:сонгүй|хгүй|дохгүй|ж\s+чадсангүй|ж\s+өгсөнгүй)\w*(?:\s+(?:байна|бна|юм|шүү|дээ|ээ|л))*(?:\s+(?:тайлбарла\w*|хэлээч))?(?:\s+өгөөч)?|'
                      r'(?:(?:энэ|тэр|дээрх|үүний|энэний)(?:\s+(?:чинь|нь))?\s+)?юу\s+гэсэн\s+(?:үг|утгатай)(?:\s+(?:вэ|бэ|юм))*')
_HOW = re.compile(r'(?:(?:за|харин|тэр|тэгээд|тэгвэл|тэгэхээр)\s+)*(?:яаж|хэрхэн)(?:\s+(?:вэ|бэ|тэгэх|ингэх|явдаг|хийх|хийдэг|болох|авах))*')
_THEN = re.compile(r'(?:(?:за|харин|тэр|тэгээд|түүний|үүний|тэрний|энэний)\s+)*(?:(?:дараа|дараагаар)(?:\s*нь)?|дараагийн\s+(?:алхам|шат)(?:\s+нь)?|(?:цаашаа|цааш)(?:\s+нь)?(?=\s+(?:юу|яах|яадаг)))'
                   r'(?:\s+(?:юу|яах|яадаг|яана|хийх|болох|болдог|хийдэг|ёстой))*(?:\s+(?:вэ|бэ|юм))*|(?:за\s+)?тэгээд(?:\s+(?:яах|яадаг|яана|юу))?(?:\s+(?:вэ|бэ))?')
_BACK = re.compile(r'(?:(?:за|харин|тэгвэл|одоо|хамгийн)\s+)*(.{3,60}?)\s*(?:рүү|руу|рүүгээ|руугаа|луу|лүү|луугаа|лүүгээ)(?:\s+(?:нь|чинь))?\s+'
                   # A wish to go back; «дотуур байр руу буцах автобус» and «эргэж орох боломжтой юу» are questions of their own (12/27).
                   r'(?:буц(?:ъя|ъё|ая|ья|аад|аж|аач|гаа\w*|маар)|эргэ(?:е|ье|ээд|н|ж\s+(?:оръё|орьё|очъё|очьё|ирье|ярья|буц\w+)))(?!\w)(?:\s+(.*))?')
_BACK_WORD = re.compile(r'(?<!\w)(?:(?:эхн|анхн|өмнө|нөгөө|түрүү|дээрх)\w*|асуулт\w*|сэдэв\w*|сэдв\w*|хариулт\w*|яриа\w*|нь)(?!\w)')
_ASKING = re.compile(r'(?<!\w)(?:вэ|бэ|уу|үү|юу|хэд|хэдэн|хэзээ|хаана|хэн|ямар|яаж|юм)(?!\w)')
_RECAP = re.compile(r'(?:бид\s+|одоо\s+)?(?:юу|юун\s+тухай|юуны\s+тухай)\s+(?:ярь|асуу)\w*(?:\s+(?:вэ|бэ|билээ|байсан))*|(?:бүгдийг\s+(?:нь\s+)?)?(?:нэгтг|дүгнэ)\w+\s+(?:хэл\w*|өг\w*|бич\w*)|'
                    r'(?:ярьсан|асуусан)\s+(?:зүйл\w*|бүх\w*)\s*(?:нэгтг|жагса|дүгнэ|товчл)\w*(?:\s+\w+)?')
_REJECT = re.compile(r'(?:(?:үгүй(?:\s+ээ)?|биш(?:\s+ээ)?|за)\s+)*(?:буруу(?=$|\s+(?:байна|бна|ойлг|хариул(?:ж|сан|лаа|аад|чих)|юм|шүү|шд|дээ|ээ|би|тэр|энэ|үгүй|харин|дахиад)(?!бал|вал))(?:\s+(?:байна|бна|ойлгож\w*|ойлгосон|ойлголоо|хариул\w*|ойлгоод|юм))*|худлаа\w*(?!\s+(?:\S+\s+){0,2}?гэж\s+(?!сонс|хэл|бич|байс))(?:\s+(?:байна|бна|хэлж|ярьж|мэдээлэл\w*|өгч))*|'
                     r'(?:би\s+)?(?:тэгж|ингэж|тэрийг|үүнийг|энийг|түүнийг|тийм\s+юм|ийм\s+юм|тэр\s+тухай|энэ\s+тухай)\s+(?:асуугаагүй|хэлээгүй|гээгүй)|'
                     r'(?:би\s+)?(?:ийм|тийм)\s+(?:юм|зүйл)\s+асуугаагүй|(?:асуусан|асуулт)\w*\s+(?:биш|хариулаагүй|хариулсангүй|хариулт\s+биш)(?:\s+байна)?|хамаагүй\s+(?:хариулт|юм)\s*\w*|'
                     r'(?:энэ|тэр)\s+(?:биш|хамаагүй)(?:\s+байна)?)(?:\s+(?:байна|шүү|шд|дээ|шүү\s+дээ|ээ|юм|би))*')
_MEANT = re.compile(r'\s*(?:гэ(?:сэн|ж\s+асуусан|ж\s+асууж|ж\s+байна|ж\s+хэлсэн|ж\s+асуусан\s+юм|эд\s+байна)|гсн)(?:\s+(?:юм|байна|шүү|дээ|асуулт|байсан|шд|юмаа))*\s*$')
_OWN_KIND = frozenset('хүн багш анги өрөө цаг өдөр долоо сургууль сургуульд'.split())      # «өөр багш» is somebody else (topic_talk.py)
_YES = frozenset(('тийм', 'тийм ээ', 'тиймээ', 'тэг', 'тэгье', 'тэгээч', 'тэгээрэй', 'за тэг', 'за тэгье', 'за тийм', 'болно', 'болно оо', 'yes', 'тэгнэ', 'тийм тийм'))
_NO = frozenset(('үгүй', 'үгүй ээ', 'үгүээ', 'хэрэггүй', 'үгүй баярлалаа', 'хэрэггүй ээ', 'no', 'өөр зүйл алга', 'алга'))


def _distance(one, other, limit):
    """Edits between two words, or ``limit`` + 1 when there are more."""
    if abs(len(one) - len(other)) > limit:
        return limit + 1
    row = list(range(len(other) + 1))
    for i, letter in enumerate(one, 1):
        above, row = row, [i]
        for j, second in enumerate(other, 1):
            row.append(min(above[j] + 1, row[j - 1] + 1, above[j - 1] + (letter != second)))
    return min(row[-1], limit + 1)


def _family(word):
    """Which act word a word is, a typing slip of one letter included («гүйээ», «харул»)."""
    for name, pattern in _WORDS.items():
        if pattern.fullmatch(word):
            return name
    if len(word) >= 5:
        near = next((one for one in _ACT_WORDS if _distance(word, one, 1) <= 1), None)
        if near:
            return _family(near)
    return None


_LATIN_LETTERS = str.maketrans(dict(zip('abdefghijklmnoprstuvwyz', 'абдэфгхижклмнопрстуввиз')))


def act_of(text):
    """What a message asks of the previous answer, or None for a message with a matter of its own."""
    said = plain(text)
    if not said or len(said) > 160:
        return None
    if re.fullmatch(r'[a-z ]{4,40}', said):     # «haruul», «delgerenguj»: a single Latin word is in no vocabulary
        said = said.replace('ts', 'ц').replace('ch', 'ч').replace('sh', 'ш').replace('kh', 'х').translate(_LATIN_LETTERS)
    if said in _YES:
        return Act('yes')
    if said in _NO:
        return Act('no')
    # «(за баярлалаа, …) үнэмлэхний юмыг дахиад товчхон хэлчих»: an earlier matter by its name, not the last reply once more (1/2).
    named = re.fullmatch(r'(?:.*?(?:баярлалаа|боллоо|ойлголоо)\s+)?(?P<matter>\S+(?:\s+\S+)?)\s+(?:юмыг|юмаа|тухай|талаар|талаарх|тухайгаа)\s+(?P<how>(?:дахиад|дахин|ахиад)\s+(?:(?:товч|богино)\w*\s+)?)хэл\w*(?:\s+өг\w*)?', said)
    if named and not any(pattern.fullmatch(word) for word in named['matter'].split() for pattern in _WORDS.values()) and not re.match(r'(?:энэ|тэр|үүний|түүний|энэний|тэрний)(?!\w)', named['matter']):
        return Act('recall', rest=named['matter'], then='short' if re.search(r'товч|богино', named['how']) else 'again')
    earlier = _EARLIER.search(said)
    if earlier:
        left, kinds, matter = (said[:earlier.start()] + ' ' + said[earlier.end():]).split(), [], []
        for index, word in enumerate(left):
            name = _family(word)
            if name:
                kinds.append(name)
            elif word not in ('гэсэн', 'гэдэг', 'хүн', 'хүний', 'хүнийг', 'нь', 'за', 'баярлалаа', 'өг', 'өгөөч', 'надад', 'нөгөө', 'тэр', 'өгөөрэй', 'чинь', 'маань',
                              'болгоод', 'болгож', 'мартчихлаа', 'мартчихаж', 'мартлаа', 'нэг', 'л', 'тэгээд', 'гэлээ', 'байлаа'):
                matter.append(word)
        if matter and matter[-1] == 'хэл' and {'again', 'short'} & set(kinds):
            matter.pop()                        # «… дахиад хэл»: the verb, not a language
        if all(word in ('юу', 'юуг', 'вэ', 'бэ', 'юм', 'билээ', 'байсан') for word in matter) and (kinds or matter):
            if re.match(r'(?:хамгийн\s+)?(?:эхний|эхэнд|анх)', earlier.group()):
                return Act('back', 1)           # «эхний асуусанаа товчхон хэл»: the first, not the last
            return Act('short' if 'short' in kinds else 'again')
        if matter:
            return Act('recall', rest=' '.join(matter), then='short' if 'short' in kinds else 'again' if kinds else '')
    claim = _CLAIM.fullmatch(re.sub(r'(?<=\S)\s+(?:худлаа|үнэн)(?:\s+(?:юм|биш|биз|байх|уу|үү|шүү|дээ))+$', '', said))     # «… худлаа юм биш биз»
    if claim and not re.search(r'(?<!\w)(?:ямар|хэд|хэдэн|хэзээ|хаана|яаж|хэн|юу)(?!\w)', claim.group(1)):
        return Act('claim', rest=claim.group(1))
    for kind, pattern in (('sure', _SURE), ('source', _SOURCE), ('why', _WHY), ('meaning', _MEANING), ('recap', _RECAP), ('dated', _DATED), ('names', _NAMES)):
        if pattern.fullmatch(said):
            return Act(kind)
    link = _LINK.fullmatch(said)
    if link and (not link.group('from') or _SOURCE.fullmatch(link.group('from')) or link.group('from') in ('тэр', 'энэ', 'за', 'надад')):
        return Act('source', rest='link')       # «хаанаас авсан юм, линк өгөөч»
    back = _BACK.fullmatch(said)
    if back:
        # «эхнийх рүү нь буцъя» · «дүгнэх журам руу буцъя» · «нөгөө мэргэжил рүүгээ буцъя тэр төгсөөд юу хийх вэ»
        named, after = ' '.join(_BACK_WORD.sub(' ', back.group(1)).split()), (back.group(2) or '').strip()
        then = after if _ASKING.search(after) else ''
        return Act('back', 1 if re.search(r'(?<!\w)(?:эхн|анхн)', back.group(1)) else 0, named or ('' if then else after), then)
    corrected = re.fullmatch(r'(?:үгүй(?:\s+ээ)?|биш(?:\s+ээ)?)\s+(?:би\s+)?(.{4,90}?)\s+(?:гэж\s+)?(?:асууж\s+байна|асуугаад\s+байна|асуусан(?:\s+(?:юм|шүү\s+дээ|шүү|юмаа))?)', said)
    if corrected:                               # «үгүй ээ, би жагсаалтын 2 дахийг асууж байна»
        return Act('reject', rest=re.sub(r'(?<!\w)(\S+)\s+биш\s+', '', corrected.group(1)))
    left, refused = said, False
    while True:
        one = _REJECT.match(left)
        if not one or not one.end() or one.end() < len(left) and left[one.end()] != ' ':
            break
        left, refused = left[one.end():].strip(), True
    if refused:
        return Act('reject', rest=_MEANT.sub('', left).strip())
    asked_of = _NTH_ASKS.fullmatch(said)
    if asked_of:                                # «эхнийх нь яг ямар шалгууртай»: a question about one thing of the list
        return Act('nth', int(asked_of.group(1)) if asked_of.group(1) else _ORDINALS[asked_of.group(2)], asked_of.group(3))
    nth = _NTH.fullmatch(said)
    if nth and (nth.group(3) or re.search(r'дахь|дэх|дахийг|дэхийг|(?<!\w)(?:эхнийх|сүүлийнх|сүүлчийнх)', said)):
        return Act('nth', int(nth.group(1)) if nth.group(1) else _ORDINALS[nth.group(2)])
    if _THEN.fullmatch(said):
        return Act('then')
    if _HOW.fullmatch(said):
        return Act('how')
    if re.search(r'(?<!\w)(?:товч|богино|энгийн|хураангуй)\w*', said) and len(said.split()) <= 8 and re.search(r'ойлго\w*гүй|(?<!\w)(?:урт|хэцүү|дэндүү|их\s+юм)(?!\w)', said):
        return Act('short')                     # «ингэж урт бичвэл ойлгохгүй, товчхон»
    kinds, outside = [], []
    for word in said.split():
        name = _family(word)
        if name:
            kinds.append(name)
        elif word not in _FILLER:
            outside.append(word)
    if kinds and not outside:
        if 'short' in kinds:
            return Act('short')
        if 'again' in kinds:
            return Act('again')
        return Act('more')
    other = _OTHER.fullmatch(said)
    if other and other.group(1) not in _OWN_KIND:
        return Act('other', rest=other.group(1) or '')
    return None


# ---- comparing words ----------------------------------------------------------------------------------------------
# Words that say nothing about which line is meant: question words, courtesy, pointing words, light verbs.
_EMPTY = frozenset('''дотор дотроос дундаас эхэлж эхлэж тэндээс тэрэнд тэрний түүний түүнд туунд тийшээ тэднийх тэднээс болгон юу юуг юунд юугаар юунаас вэ бэ уу үү юм юмаа юмуу ямар ямархуу яаж хэрхэн яагаад хэн хэнд хэнтэй хэнээс хаана хаашаа хаанаас хаагуур хэзээ
    хэдийд хэд хэдэн хэдийг хэдээр хэдээс хэдэд хэдэнд хэддүгээр аль алийг гэж гэдэг гэсэн гэвэл гэхээр гэх нь бол болох болно болдог болж болохгүй байдаг байна
    байгаа байх байсан бий байхгүй бн бна бга бгаа бдаг бдг бгаам тэр энэ тэрийг энийг үүнийг түүнийг тэнд энд тийшээ эдгээр тэдгээр тэдний тэдгээрээс тийм ийм өөр
    би бид та чи надад бидэнд миний манай танай танайд танайх манайх талаар тухай хэлж хэлээч хэлнэ өгөөч өгнө өгөх өгдөг өгч авах авдаг авч авна ав орох ордог орж
    орно хийх хийдэг хийж явах явдаг явж очих ирэх гарах гардаг үзэх үздэг заавал ёстой хэрэгтэй хэрэг ерөнхийдөө ер нэг хоёр бас ч л мөн ба болон эсвэл харин
    тэгвэл тэгээд тэгэхээр нөгөө билээ шүү дээ даа аа ээ за гүй бүр их маш арай л зүйл хүн хүмүүс мэдээлэл мэдээллийг дэлгэрэнгүй сургууль сургуулийн сургуульд
    сургуулиас коллеж коллежийн шмтк шинэ монгол технологийн танайхаас чинь минь маань одоо яг ингэж тэгж хэр хэрэв тэгэд юмдаа гсн гэсийн харуулаач харуул
    биш юмуу хүртэл байсан тэрнээс түүнээс үүнээс энэнээс тэднээс он оны онд дээр хэрэгтэй шаардлагатай боломжтой чадах чадна мэдэх мэдмээр гэхдээ бүх бүгд'''.split())
_VERB = re.compile(r'\w{2,}(?:даг|дэг|дог|дөг|сан|сэн|сон|сөн|вал|вэл|вол|вөл|аад|ээд|оод|өөд|маар|мээр|моор|мөөр|хгүй|аагүй|ээгүй|уулах|үүлэх|лах|лэх|лох|лөх|рах|рэх|рох|рөх|'
                   r'дах|дэх|тах|тэх|гах|гэх|сах|сэх|чих|жих|ших|на|нэ|но|нө)')
_CASE = re.compile(r'(?:н?ий?н?|н?ы|ын|г|ийг|ыг|н?[дт]|(?:аар|ээр|оор|аас|ээс|оос|тай|тэй|той)(?:аа|ээ|оо)?|аа|ээ|оо|[аэоуи])')
_SAME = {letter: other for letter, other in zip('үө', 'уо')}
_LATIN = str.maketrans(dict(zip('abcdefghijklmnoprstuvwyz', 'абцдефгхижклмнопрстуввиз')))


# One thing under two everyday names: how visitors say it, and how the school's texts write it.
_MEANS = tuple((re.compile(pattern), one) for pattern, one in (
    (r'шалгуур\w{0,4}', 'шаардлага'), (r'(?:онлайн|интернет|интернэт|цахим)\w{0,5}', 'цахим'), (r'хариу(?:г|гаа|ны|нь)?', 'дүн'), (r'цол(?:той|ыг|ын)?', 'зэрэг'),
    (r'сагс(?:ны|ан|анд)?', 'сагсан'), (r'гарбөмбөг\w*|воли\w*', 'волейбол'), (r'зураг|зург\w{1,4}', 'зураг')))


@lru_cache(maxsize=60000)
def _key(word):
    """What a word is compared by; «Сакүра», «Сакура» and «Sakura» are one word."""
    word = word.casefold()
    if word.startswith(('робо', 'robo', 'newrobo')):
        word = 'робот'                      # «роботын нь талаар»: the clubs are Robocon and NewRobo
    word = next((one for pattern, one in _MEANS if pattern.fullmatch(word)), word)
    if re.search(r'[a-z]', word):
        word = word.translate(_LATIN)
    word = ''.join(_SAME.get(letter, letter) for letter in word)
    return (*stem(word), word)


def _tokens(text):
    return re.findall(r'[^\W\d_]{2,}', str(text or '').casefold())


@lru_cache(maxsize=20000)
def _keys(text):
    return frozenset(_key(word) for word in _tokens(text) if word not in _EMPTY)


def _held(word, keys):
    key = _key(word)
    # Two consonants say too little: «өрөө» and «(гадаад) оронд» have the same ones, so there the written word must open the other.
    return key in keys or any((key[1] == one[1] or same_word(key, one)) and min(len(key[1]), len(one[1])) > 2
                              or _case_of(one[2], key[2]) or _case_of(key[2], one[2]) or _without_case(one[2]) == _without_case(key[2]) for one in keys)


@lru_cache(maxsize=20000)
def _without_case(word):
    """«курсээс» and «курст» are two forms of one word that neither opens the other; four letters must stay."""
    return re.sub(r'(?<=\w{4})(?:ийн|ын|ийг|ыг|[аэо]?[дт]|аар|ээр|оор|аас|ээс|оос)$', '', word)


def _case_of(longer, word):
    return longer == word or longer.startswith(word) and _CASE.fullmatch(longer[len(word):]) is not None


# «ямар түвшин», «хэмжээ нь»: what kind of value is asked, not what of. The line that holds the value need not repeat it.
_KIND_OF_VALUE = re.compile(r'(?:түвшин|түвшн|хэмжээ|хугацаа|хугацаан|тоо(?!т)|оноо|хувь|нэр|голч)\w{0,4}')
_VALUE = re.compile(r'\d|(?<!\w)N[1-5](?!\w)')
# «нэг кредит хэдэн цаг вэ»: only a line that speaks of one of them answers it.
_PER_ONE = re.compile(r'(?<!\w)(?:нэг|1)\s+([^\W\d_]{3,})\s+(?:нь\s+)?(?:хэд|хэдэн|хичнээн|ямар\s+үнэ)')
_TO_WHOM = re.compile(r'(?:(?:тэр|тэрийг|түүнийг|тэрнийг|энэ|нь|юм|ямар|хүн|хүмүүс|хүмүүст|вэ|бэ)\s+)*(?:хэн|хэнд|хүнд|хэмээн)\s+(?:(?:авч|олгож|өгч|хамрагдаж|орж)\s+)?'
                      r'(?:авдаг|авах|болдог|болох|өгдөг|олгодог|хамрагддаг|хамрагдах|чаддаг|чадах)(?:\s+(?:вэ|бэ|юм|тэр|тэрийг|түүнийг|тэрнийг|энэ))*')
_YES_NO = re.compile(r'(?<!\w)(?:уу|үү|юу|юмуу)\s*[?？.!]*\s*$')
_WHAT_IS = re.compile(r'(?<!\w)(?:гэж|гэдэг|гэдэг\s+нь|гэдэг\s+чинь)\s+(?:юу|ямар|хэн)(?!\w)|юу\s+хийдэг')
_WHEN_SAID = re.compile(r'(?<!\w)(?:өдөр|өдрийн|өдөрт|үед|үеэр|өмнө|дараа|хойш|хүртэл)(?!\w)')
STEPS = re.compile(r'(?<!\w)(?:алхам|бүртгүүл|өргөдөл|хүсэлт|материал|шалгар|ярилцлаг|хамрагд|бүрдүүл|сонгон|хандана|бичнэ)\w*')
_ENDING = re.compile(r'(?:(?:уул|үүл|гд|лц|лд)?(?:даг|дэг|дог|дөг|сан|сэн|сон|сөн|вал|вэл|вол|вөл|аад|ээд|оод|өөд|маар|мээр|моор|мөөр|хгүй|аагүй|ээгүй|'
                     r'ах|эх|ох|өх|их|на|нэ|но|нө|ж|ч))$')
# A line that only sends the visitor somewhere or names its source says nothing of what was asked.
_ASIDE = re.compile(r'^[•▪–*-]?\s*(?:лавлах\s+газар|\(?эх\s+сурвалж|дэлгэрэнгүй(?:г|\s+мэдээл))', re.I)


def _does(verb, text):
    """Whether a text says an asked act in any form of the verb («төлөх» — «төлнө», «төлөөрэй»)."""
    root = _ENDING.sub('', verb)
    if root in ('тар', 'тара'):             # «хичээл хэдэд тардаг вэ» — «16:25-д дуусна»
        return _does('дуусах', text) or re.search(r'(?<!\w)тар(?:на|даг|ах|сан)', text.casefold()) is not None
    if root in ('эхл', 'эхэл'):
        return re.search(r'(?<!\w)эх(?:л|эл)', text.casefold()) is not None
    bare = _bare(root)      # «авчрах» — «авчирна»
    return len(root) >= 2 and any((word.startswith(root) or len(bare) > 3 and _bare(word).startswith(bare)) and len(word) - len(root) <= 6
                                  for word in _tokens(text))


def _bare(word):
    return word[:1] + re.sub(r'[аэиоуөүыеёюя]', '', word[1:])


def _counted(stems, line):
    """Whether a counted thing stands before its number: «хэдэн голч» — «Голч дүн 3.2-оос дээш», «Голч дүн дундаас дээш»."""
    return bool(stems) and re.search(r'(?<!\w)(?:' + '|'.join(map(re.escape, stems)) + r')\w*\s+(?:\S+\s+){0,3}?(?:\d|дундаас|дээш)',
                                     line.casefold()) is not None


def _bare_line(line):
    """A line without its bullet or number («5.Голч дүн …»)."""
    return re.sub(r'^(?:[•▪–*-]\s*|\d{1,2}[.)]\s*(?=[^\W\d_]))', '', line.strip())


def where_to(question):
    """«хаанаас», «хэнд хандах юм», «үүнийг хариуцдаг хүн хэн бэ»: where to go with the matter of the talk."""
    return bool(_WHERE.fullmatch(plain(question)) or _WHO_DOES.fullmatch(plain(question)))


def when_open(question):
    """«хэд хүртэл онгорхой», «хэдэн цагт очих вэ»: the hours of the office the talk just named."""
    return bool(_OPEN.fullmatch(plain(question)))


def names(item, text):
    """Whether a text's opening speaks of a thing by its name."""
    first = _keys(text.split('\n')[0])
    words = _nouns(item)[0]
    return bool(words) and all(_held(word, first) for word in words)


def holds(question, text):
    """Whether a text speaks of everything a question names."""
    keys = _keys(text)
    return all(_held(word, keys) or _KIND_OF_VALUE.fullmatch(word) for word in _nouns(question)[0])


def about_item(item):
    """The question that a thing named in a list stands for."""
    if item.endswith('инженер'):
        return f'{item}ийн тэнхимийн талаар танилцуулна уу.'
    if re.fullmatch(r'компьютер(?:ын|ийн)\s+ухаан', item.casefold()):
        return 'Компьютерын ухааны тэнхимийн талаар тайлбарлана уу.'
    return f'{item} гэж юу вэ?'


def _nouns(question):
    """The words of a question that name something, and its verbs."""
    words = [word for word in dict.fromkeys(_tokens(question)) if word not in _EMPTY]
    verbs = [word for word in words if _VERB.fullmatch(word)]
    return [word for word in words if word not in verbs], verbs


def same_text(one, other):
    """Whether two replies say the same: nearly every line of the shorter stands in the longer."""
    lines = [[' '.join(_tokens(line)) for line in str(text or '').split('\n')] for text in (one, other)]
    lines = [[line for line in some if len(line) > 12] for some in lines]
    if not all(lines):
        return plain(one) == plain(other) and bool(plain(one))
    less, more = sorted(lines, key=lambda some: sum(map(len, some)))
    joined = '\n'.join(more)
    return (sum(len(line) for line in less if line in joined) >= 0.9 * sum(map(len, less))
            and sum(map(len, less)) >= 0.6 * sum(map(len, more)))


# ---- the replies kept ---------------------------------------------------------------------------------------------
@dataclass
class Entry:
    asked: str                                  # the visitor's words
    read: str                                   # the question they were read as
    text: str = ''                              # the answer shown; '' when nothing was found
    reason: str = ''
    kind: str = ''
    faq: str = ''
    citations: list = field(default_factory=list)
    context: str = ''
    focus: dict = field(default_factory=dict)
    offers: list = field(default_factory=list)  # questions offered with the reply
    whole: str = ''                             # the stored answer this reply showed only a part of
    shown: list = field(default_factory=list)   # texts of this matter already shown by «цааш»
    turn_id: str = ''
    act: str = ''                               # what the visitor did, when the message was about an earlier answer
    of: str = ''                                # the turn it was about
    item: str = ''                              # the thing of a list this reply named («2 дахь нь юу вэ»)
    office: str = ''                            # the office this reply sent the visitor to
    place: str = ''                             # that office with its floor, room and hours, as the reply wrote it
    at: float = 0.0

    @property
    def answered(self):
        return bool(self.text)

    @property
    def table(self):
        return self.reason.startswith('reception_')

    def items(self):
        """The things a list names, in order: its bullets, numbered lines, or a line's names after a colon."""
        lines = [line.strip() for line in (self.whole or self.text).split('\n') if line.strip() and not _ASIDE.match(line)]
        bullets = [re.sub(r'^(?:[•▪–*-]|\d{1,2}[.)])\s*', '', line) for line in lines if re.match(r'(?:[•▪–*-]\s|\d{1,2}[.)]\s)', line)]
        if len(bullets) > 1:
            return bullets
        for line in lines:
            named = re.search(r':\s*([^:.]{8,})\.?$', line)
            parts = re.split(r',\s+|\s+(?:болон|ба)\s+', named.group(1)) if named else []
            if len(parts) > 2:
                return [part.strip() for part in parts]
        # «Монбүшёо — Японы Засгийн газрын тэтгэлэг …» and «Мөн … олимпиадад …», a line each.
        return [re.sub(r'^Мөн\s+', '', line) for line in lines if len(line) > 40] if 1 < len(lines) <= 6 and not lines[0].endswith(':') else []


class TalkMemory:
    """This server's replies for an hour, by a number the page cannot guess. Nothing is written to disk."""

    def __init__(self, *, lifetime=LIFETIME, limit=LIMIT, clock=time.monotonic):
        self._entries, self._lock = OrderedDict(), threading.Lock()
        self._lifetime, self._limit, self._clock = lifetime, limit, clock

    def keep(self, entry):
        entry.turn_id, entry.at = uuid4().hex, self._clock()
        with self._lock:
            self._entries[entry.turn_id] = entry
            while self._entries and (len(self._entries) > self._limit
                                     or entry.at - next(iter(self._entries.values())).at > self._lifetime):
                self._entries.popitem(last=False)
        return entry.turn_id

    def talk(self, ids):
        """The replies the page shows, oldest first; numbers this server does not know are passed over."""
        if not isinstance(ids, list):
            return []
        now = self._clock()
        with self._lock:
            found = [self._entries.get(one) for one in ids[-LENGTH:] if isinstance(one, str) and IDENTITY.fullmatch(one)]
        return [entry for entry in found if entry is not None and now - entry.at <= self._lifetime]


# ---- what the chat does with them ---------------------------------------------------------------------------------
def _cut(text, limit=MAX_ANSWER_CHARS):
    """A long text in parts, each ending at a line's end."""
    parts, now = [], ''
    for line in str(text or '').split('\n'):
        while len(line) > limit:
            end = max(line.rfind('. ', 0, limit) + 1, 0) or limit
            parts, now, line = parts + ([now] if now.strip() else []) + [line[:end].strip()], '', line[end:].strip()
        if now and len(now) + len(line) + 1 > limit:
            parts.append(now)
            now = ''
        now = now + '\n' + line if now else line
    return parts + ([now] if now.strip() else [])


def _new_share(text, seen):
    """How much of a text has not been shown yet, from 0 to 1."""
    lines = [line for line in (' '.join(_tokens(line)) for line in text.split('\n')) if len(line) > 8]
    if not lines:
        return 0.0
    return sum(len(line) for line in lines if line not in seen) / sum(map(len, lines))


def _new_words(text, known):
    """How much of what a text names has not been said yet, from 0 to 1."""
    words = _keys(text)
    return sum(word not in known for word in words) / len(words) if words else 0.0


def is_document_url(citations):
    """Whether a part is a rule's own chapter (each clause says its own thing, in the same words)."""
    return any('legalinfo' in str(one.get('source_url_or_filename')) or 'juram' in str(one.get('source_url_or_filename')) for one in citations or ())


def _seen(entries):
    return '\n'.join(' '.join(_tokens(line)) for entry in entries for text in [entry.text, *entry.shown] for line in text.split('\n'))


_IF_POSSIBLE = re.compile(r'(?:тийм|ийм|тэгэх)\s+боломж\w*(?:\s+(?:байгаа|байдаг|байна|бий))?(?:\s+(?:юу|уу|үү|болов\s+уу|юм\s+уу))?')
_CAN = re.compile(r'(?<!\w)(?:боломж|болно|болдог|нээгд|явна|явдаг|хамрагд|авдаг|өгдөг|байгаа|байдаг)')
_NOT_SO = re.compile(r'(?<!үнэ)(?<!төлбөр)(?<!тасралт)гүй(?!\w)|(?<!\w)(?:үгүй|алга)(?!\w)')
_BUT = re.compile(r'(?:харин|гэхдээ)\s+', re.I)


def asks_if_possible(question):
    return _IF_POSSIBLE.fullmatch(plain(question)) is not None


def it_is_possible(text):
    """«Тийм боломж байгаа юу» after an answer: what its first line says can be done, as a yes, and where to ask; None when that line
    says of nothing that it can. The whole answer was shown a second time (the office's questions 12 and 25, 12/30).

    The line is given whole. Only a «no, but …» loses its «no» («Бүгд явахгүй. Харин аяллаар явна»): a refusal or a condition left out
    made «Тийм» of an admission that is cancelled (12/30 review). A list, or a reply that begins with a question, says no single thing."""
    lines = [line.strip() for line in str(text or '').split('\n') if line.strip()]
    if not lines or lines[0].endswith((':', '?')) or _ASIDE.match(lines[0]):
        return None
    told = [one for one in re.split(r'(?<=[а-яөүё)»%][.!])\s+', _bare_line(lines[0])) if one]
    first = next((index for index, one in enumerate(told) if not _NOT_SO.search(one.casefold())), None)
    if first is None or first and not _BUT.match(told[first]) or not any(_CAN.search(one.casefold()) for one in told[first:]):
        if not re.match(r'(?:тийм|болно|боломж\w*\s+(?:бий|байгаа|байдаг))(?!\w)', lines[0], re.I):
            return None
        first = 0
    said = re.sub(r'^(?:харин|гэхдээ|мөн)\s+', '', ' '.join(told[first:]), flags=re.I)
    said = said if re.match(r'(?:тийм|болно)(?!\w)', said, re.I) else 'Тийм. ' + said[:1].upper() + said[1:]
    where = [line for line in lines[1:] if re.match(r'•\s*Зөвлөгөө авах газар', line)]
    return '\n'.join([said, *where[:1]])


def _first_sentence(line, longest=160):
    """A line as it stands, a long one up to the end of its first sentence."""
    line = line.strip()
    end = next((match.end() for match in re.finditer(r'(?<=[а-яөүё)»%])[.!?;](?=\s|$)', line) if match.end() > 40), None)
    return line[:end].rstrip(';') if end and len(line) > longest else line


class Talk:
    """One conversation: its replies (``entries``), the saved school pages (``sections``) and the stored answers (``faqs``)."""

    def __init__(self, entries, sections=(), faqs=None):
        self.entries = list(entries)
        self.sections = list(sections)
        self.faqs = faqs or {}
        by_id = {entry.turn_id: entry for entry in self.entries}
        last = self.entries[-1] if self.entries else None
        # A message about an answer keeps that answer's matter: after «тийм үү» the talk is still about the fee.
        self.last = last
        self.about = by_id.get(last.of, last) if last is not None and last.of else last
        if self.about is not None and not self.about.answered:
            self.about = last if last.answered else self.about

    @property
    def answered(self):
        return [entry for entry in self.entries if entry.answered and not entry.act]

    def spoken(self, count=4):
        """What the talk has asked lately, as it was written and as it was read."""
        return ' '.join(' '.join((one.asked, one.read, one.item)) for one in [*self.entries[-count:], *([self.about] if self.about else [])])

    def office_of(self, question):
        """«хаанаас», «хаана очиж төлөх вэ», «өрөө нь»: the office the talk's last replies sent the visitor to, or ''."""
        if self.last is None or not (where_to(question) or when_open(question)):
            return ''
        for entry in reversed(self.entries[-3:]):
            if when_open(question) and 'номын сан' in plain(entry.asked + ' ' + entry.read):
                return 'Номын сан'              # it has hours of its own
            if entry.office or entry.place:
                return entry.office or entry.place
            if entry.table and any(entry.focus.get(kind) for kind in ('person', 'group', 'room')):
                return ''                       # a person or a class is what the room is asked of
        return ''

    def programme(self):
        """The programme the talk speaks of, said in one of its last questions: «химийн инженер …» → 'Химийн инженерийн', or ''."""
        for entry in reversed(self.entries[-8:]):
            for text in (entry.asked, entry.read):
                found = re.findall(r'(?<!\w)(компь?ютер|механик|барилг|цахилгаан|хими)(?!\w*\s+(?:лаб|анги\s+хэд))', plain(text))
                if len(set(found)) == 1:
                    return {'ком': 'Компьютерын ухааны', 'мех': 'Механик инженерийн', 'бар': 'Барилгын инженерийн', 'цах': 'Цахилгааны инженерийн',
                            'хим': 'Химийн инженерийн'}[found[0][:3]]
        return ''

    def of_its_programme(self, question):
        """«тэр мэргэжлийн хичээлүүд юу вэ», «тэнхимийн эрхлэгч нь хэн бэ», «ямар тэнхимийнх юм» (12/27): the question with the programme
        the talk is about, or None."""
        said = plain(question)
        if len(said.split()) > 9 or re.search(r'(?<!\w)(?:компь?ютер|механик|барилг|цахилгаан|хими|япон|англи|ерөнхий\s+эрдм|бүх|өөр|аль\s+ч)', said):
            return None
        rest = next((asks for pattern, asks in (
            (r'(?:(?:тэр|тэгээд|тэгвэл|харин|энэ|за)\s+)*(?:тэнхимийн\s+|мэргэжлийн\s+)?эрхлэгч(?:\s+(?:нь|багш))?\s+хэн(?:\s+(?:вэ|бэ|юм))*', 'тэнхимийн эрхлэгч хэн бэ?'),
            (r'(?:(?:тэгээд|тэгвэл|харин|за)\s+)*(?:ямар|аль)\s+тэнхимийн?х?(?:\s+(?:вэ|бэ|юм|нь))*', 'тэнхимийн талаар танилцуулна уу.'),
            (r'(?:(?:тэгээд|тэгвэл|харин|за)\s+)*(?:тэр|энэ|уг)\s+(?:тэнхим|мэргэж)\w+\s+багш\w*(?:\s+нар\w*)?\s+(?:.*(?:хэн|уулз).*)', 'тэнхимийн эрхлэгч хэн бэ?'),
            (r'(?:(?:тэгээд|тэгвэл|харин|за)\s+)*(?:(?:тэр|энэ|уг)\s+(?:анги|мэргэж|хөтөлбөр|тэнхим)\w*\s+(?:.*(?:хичээл|үз|сур|заа)\w*.*)|(?:тэнд\s+)?(?:ямар|юу\s+юу|юун)\s+хичээл\w*\s+(?:үз|ор|заа|сур)\w*)(?:\s+(?:вэ|бэ|юм))*',
             'хөтөлбөр юу заадаг вэ?')) if re.fullmatch(pattern, said)), None)
        if rest is None or re.search(r'(?<!\w)(?:хэдэн|хэзээ|хаана|элсэх|орж\s+болох)(?!\w)', said):
            return None
        name = self.programme()
        return f'{name} {rest}' if name else None

    # -- the texts an answer was taken from
    def sources(self, entry):
        """The sections an answer comes from, the most telling first; a rule's chapters in their own order from the cited one."""
        urls = {citation.get('source_url_or_filename') for citation in entry.citations}
        cited = [section for section in self.sections if section.url in urls]
        if not cited:
            return []
        documents = [section for section in cited if is_document(section)]
        if documents and len(documents) == len(cited):
            chapters = [section for section in self.sections if is_document(section) and section.title == documents[0].title]
            if entry.reason == 'school_rule_text':
                return chapters             # the rule itself was asked for
            told = self._nearest(entry, chapters)
            best = max(told, default=0)
            return [section for share, section in zip(told, chapters) if best and share == best] \
                + [section for share, section in zip(told, chapters) if 0.7 * best <= share < best]
        told = [(self._shares(entry, section), -index, section) for index, section in enumerate(cited)]
        told = [row for row in told if row[0] >= 0.34 or len(cited) == 1]
        return [section for _, _, section in sorted(told, key=lambda row: row[:2], reverse=True)]

    @staticmethod
    def _nearest(entry, chapters):
        """How much each chapter of a rule speaks of an answer: the words of the question and the answer it holds, a word that
        stands in few chapters counting more. A stored answer says a clause in other words, so no line is looked for."""
        held = [_keys(chapter.heading + ' ' + chapter.text) for chapter in chapters]
        asked = _keys(entry.asked + ' ' + entry.read)
        words = asked | _keys(entry.whole or entry.text)
        weight = {word: (2 if word in asked else 1) * log((len(chapters) + 1) / (1 + sum(word in keys for keys in held))) for word in words}
        return [sum(weight[word] for word in words if word in keys) for keys in held]

    @staticmethod
    def _shares(entry, section):
        """How much of the answer the section holds, or how fully the question names it."""
        text = ' '.join(_tokens(section.text + ' ' + section.heading))
        lines = [line for line in (' '.join(_tokens(line)) for line in (entry.whole or entry.text).split('\n')) if len(line) > 12]
        held = sum(len(line) for line in lines if line in text) / (sum(map(len, lines)) or 1)
        name, asked = _keys(section.heading), _keys(entry.asked + ' ' + entry.read)
        return max(held, 0.9 * (sum(one in asked for one in name) / len(name)) if name else 0.0)

    def parts(self, entry):
        """What can still be shown of an answer's matter, in order: the rest of the stored answer, then its sources."""
        texts = []
        if entry.whole:
            texts += [(part, entry.citations) for part in _cut(entry.whole)]
        for section in self.sources(entry):
            name = section.heading if section.heading.casefold() == section.title.casefold() or is_document(section) \
                else f'{section.heading} ({section.title})'
            citation = [dict(document_id=section.url, version=section.version, title=section.title, source_url_or_filename=section.url,
                             locator=section.heading, retrieved_at=section.retrieved_at, approval_status='draft')]
            texts += [(name + ':\n' + part, citation) for part in _cut(section.text)]
        return texts

    def rest(self, entry):
        """The next part not shown yet: (text, citations, how many follow), or None."""
        seen = _seen(self.entries + [entry])
        # A page tells again in its own lines what the stored answer has said in others (12/26: «цааш нь» gave the same three
        # programmes as crumbs): a part whose words are nearly all known already is no more.
        known = _keys(seen)
        # The answer's own text, of which the reply showed only a part, is not told again by anything: its end may be a few lines (12/29:
        # «Бүтнээр нь» under a text cut near its end said that there was no more).
        def is_new(text, citations):
            if entry.whole and citations is entry.citations:
                return _new_share(text, seen) > 0.1
            return _new_share(text, seen) > 0.3 and (is_document_url(citations) or _new_words(text, known) > 0.35)
        left = [(text, citations) for text, citations in self.parts(entry) if not text.rstrip().endswith('?') and is_new(text, citations)]
        return (*left[0], len(left) - 1) if left else None

    # -- carrying out a message about an answer
    def do(self, act):
        """dict(answer | message | ask, …) for a message about the previous answer; None when the usual reading should answer.
        ``ask``: a question to be answered instead of the message."""
        entry = self.about
        if entry is None:
            return None
        return getattr(self, '_' + act.kind)(act, entry)

    def _reply(self, entry, text, citations=None, **more):
        return dict(answer=text, citations=entry.citations if citations is None else citations, of=entry, **more)

    def _more(self, act, entry):
        if self.last.item:                  # «2 дахь нь юу вэ» → «дэлгэрүүлээч»: of that one, not of the whole list
            return dict(ask=about_item(self.last.item), of=entry)
        if entry.table:
            return dict(ask=self._table_question(entry), of=entry) if self._table_question(entry) else self._again(act, entry)
        if not entry.answered:
            earlier = next((one for one in reversed(self.answered)), None)
            if earlier is None or self.last is not entry:
                return dict(message=f'«{entry.asked}» гэсэн асуултад хариу олдоогүй тул харуулах мэдээлэл алга. Өөр үгээр асуугаад үзнэ үү.',
                            of=entry, offers=entry.offers)
            return dict(message=f'«{entry.asked}» гэсэн асуултад хариу олдоогүй. Үүнээс өмнөх «{earlier.asked}» гэдгийг үргэлжлүүлэх үү?',
                        of=entry, offers=[earlier.asked])
        found = self.rest(entry)
        if found is None:
            again = entry.text if not entry.shown and entry is not self.last else ''
            if again:
                return self._reply(entry, again)
            further = self.others(_nouns(entry.asked)[0] or _nouns(entry.read)[0])
            return self._listed(entry, further) if further else dict(message=NOTHING_MORE, of=entry, offers=self.related(entry))
        text, citations, follow = found
        return self._reply(entry, text, citations, piece=text, more='Цааш нь' if follow else '')

    @staticmethod
    def _table_question(entry):
        """The fuller question about the person, class or office a table answer was about."""
        focus = entry.focus
        kind = focus.get('main') or next((one for one in ('person', 'group', 'office', 'room') if focus.get(one)), None)
        name = focus.get(kind) if kind else None
        if not name:
            return None
        return dict(person=f'{name} багшийн талаар мэдээлэл', group=f'{name} ангийн долоо хоногийн хуваарь', office=f'{name} хаана байдаг вэ?',
                    room=f'{name} тоот ямар өрөө вэ?', dept=f'{name}ийн багш нар хэн бэ?').get(kind)

    def _again(self, act, entry):
        if entry.answered:
            return self._reply(entry, entry.text)
        return dict(ask=entry.asked, of=entry)

    def _short(self, act, entry):
        if not entry.answered:
            return None
        if entry.reason == 'programmes_compared' and '\n\n' in entry.text:
            # «товчхон» after two programmes put side by side kept only one of them (12/31).
            sides = [block.strip().split('\n')[0] for block in entry.text.split('\n\n')[1:] if block.strip()]
            if len(sides) > 1:
                return self._reply(entry, '\n'.join('• ' + _first_sentence(side) for side in sides))
        lines = [line for line in entry.text.split('\n') if line.strip() and not _ASIDE.match(line)] or entry.text.split('\n')
        hit = self.point(entry.read or entry.asked, [entry], sources=False)
        if hit:
            return self._reply(entry, _bare_line(hit['lines'][0].strip()))
        # 12/27: «товчхон хэлээч» gave «Монбүшёо — Японы Засгийн газрын тэтгэлэг», a name and nothing about it: a heading takes
        # its first points with it, and a line that says little the next one.
        if lines[0].rstrip().endswith(':') and len(lines) > 1:
            kept = [_first_sentence(line) for line in lines[1:4]]
            left = len([line for line in lines[1:] if line.lstrip().startswith('•')]) - len([line for line in lines[1:4] if line.lstrip().startswith('•')])
            return self._reply(entry, '\n'.join([lines[0].strip(), *kept, *([f'(бусад {left} зүйлийг «цааш нь» гэвэл харуулна)'] if left > 0 else [])]))
        kept = []
        for line in lines[:3]:
            kept.append(_first_sentence(line))
            if sum(map(len, kept)) >= 70:
                break
        return self._reply(entry, '\n'.join(kept) if len(kept) > 1 else _bare_line(kept[0]))

    def _meaning(self, act, entry):
        brief = self._short(act, entry)
        items = entry.items()
        return brief and dict(brief, note='Аль хэсэг нь ойлгомжгүй байгааг бичвэл тэр талаар нь хариулъя.' if len(items) > 1 else '')

    def _sure(self, act, entry):
        if not entry.answered:
            return dict(message='Энэ талаар сургуулийн мэдээллээс олдоогүй тул баталж хэлж чадахгүй.', of=entry)
        brief = self._short(act, entry)
        return dict(brief, answer='Тийм. Сургуулийн мэдээлэлд ингэж бичсэн: ' + brief['answer'])

    def _source(self, act, entry):
        if entry.table:
            return self._reply(entry, 'Сургуулиас өгсөн өрөө, ажилтан, анги, хичээлийн хуваарийн хүснэгтээс. Түүнээс хойш өөрчлөгдсөн байж болно.')
        if not entry.citations:             # a message without a source: the answer before it
            entry = next((one for one in reversed(self.answered) if one.citations or one.table), entry)
            if entry.table:
                return self._source(act, entry)
        names = list(dict.fromkeys(str(citation.get('title') or '').strip() for citation in entry.citations if citation.get('title')))
        if not names:
            return dict(message='Дээрх хариуд эх сурвалж хавсаргаагүй байна.', of=entry)
        days = sorted({str(citation.get('retrieved_at') or '')[:10] for citation in entry.citations if citation.get('retrieved_at')})
        links = list(dict.fromkeys(str(citation.get('source_url_or_filename') or '') for citation in entry.citations))
        links = [link for link in links if link.startswith('https://')][:3] if act.rest == 'link' else []
        return self._reply(entry, 'Эх сурвалж: ' + '; '.join(f'«{name}»' for name in names[:3])
                           + (f'. {days[-1].replace("-", ".")}-ний байдлаар хадгалсан.' if days else '.') + ''.join('\n' + link for link in links))

    def _dated(self, act, entry):
        if not entry.answered or entry.table:
            return None
        told = [line for line in (entry.whole or entry.text).split('\n') if not _ASIDE.match(line) and re.search(r'(?<!\d)20\d\d(?!\d)', line) and re.search(r'(?<!\w)(?:он|оны|онд|оноос)(?!\w)', line)]
        if told and len(told) <= 3:
            return self._reply(entry, '\n'.join(_bare_line(line.strip()) for line in told))
        days = sorted({str(citation.get('retrieved_at') or '')[:10] for citation in entry.citations if citation.get('retrieved_at')})
        return self._reply(entry, 'Хэдэн оных болохыг эх сурвалжид бичээгүй байна.'
                           + (f' Сургуулийн сайтаас {days[-1].replace("-", ".")}-нд хадгалсан мэдээлэл.' if days else ''))

    def _names(self, act, entry):
        if entry.table and len(re.findall(r'(?<![\w.])[А-ЯӨҮЁ]\.[А-ЯӨҮЁ][а-яөүё]+', entry.text)) > 1:
            return self._reply(entry, entry.text)
        return dict(ask=f'{entry.focus["dept"]}ийн багш нар хэн бэ?', of=entry) if entry.focus.get('dept') else None

    def _why(self, act, entry):
        for text in ([entry.whole or entry.text] if entry.answered else []) + [section.text for section in self.sources(entry)[:3]]:
            for line in re.split(r'\n|(?<=[.!?])\s+', text):
                if re.search(r'(?<!\w)(?:учраас|шалтгаан\w*|зорилгоор|зорилготой|тулд|учир\s+нь|болохоор)(?!\w)', line.casefold()) and _keys(line) & _keys(entry.asked):
                    return self._reply(entry, _bare_line(line.strip()))
        if not entry.answered:
            return dict(message=f'«{entry.asked}» гэдгийн тухай сургуулийн мэдээлэлд юу ч бичээгүй тул хариулж чадсангүй.', of=entry, refer=entry.asked)
        return dict(message='Шалтгааныг нь сургуулийн мэдээлэлд тайлбарлаагүй байна.', of=entry, refer=entry.asked)

    def _claim(self, act, entry):
        """«үнэхээр 100 хувь уу»: the line of the shown answer that says so, else the message is a question of its own."""
        shown = [entry] + [one for one in reversed(self.answered[-5:]) if one is not entry]        # said two replies ago as well
        return next((told for told in (self._heard(act.rest, one) for one in shown if one.answered and not one.table) if told), None)

    def _recall(self, act, entry):
        """An earlier reply named by its matter: said again, or asked for one thing of it (the room, the e-mail)."""
        words = act.rest.split()
        field = next((asks for word in words for name, asks in _FIELDS if word.startswith(name)), '')
        nouns = [word for word in _nouns(act.rest)[0] if not any(word.startswith(name) for name, _ in _FIELDS)]
        asking = _ASKING.search(act.rest) or 'билээ' in words
        def told(one):
            asked, text = _keys(one.asked + ' ' + one.read), _keys(one.whole or one.text)
            held = [2 if _held(word, asked) else 1 if _held(word, text) else 0 for word in nouns]
            return sum(held) if held and all(held) else 0
        every = _nouns(act.rest)[0]
        same = next((one for one in self.entries if one.answered and every and all(_held(word, _keys(one.asked + ' ' + one.read)) for word in every)), None)
        if same is not None and (asking or act.then) and len(words) <= 7 and not (act.then == 'short' and len(same.items()) > 1):
            # «өмнө нь лаб хэдэн гэсэн билээ», «анх асуусан … юу байсан»: that very question, so that very answer (12/27).
            return self._short(act, same) if act.then == 'short' else self._reply(same, same.text)
        teacher = re.search(r'(?<!\w)(ангийн\s+)?багш', act.rest)
        if field and teacher and not nouns:     # «дээр хэлсэн ангийн багшийн өрөө»: not of the last person named, of that teacher
            reason = 'reception_class_teacher' if teacher.group(1) else ('reception_teacher', 'reception_class_teacher')
            named = next((one for one in reversed(self.entries) if one.answered and one.reason.startswith(reason)), None)
            if named is not None:
                return dict(ask=field, of=named)
        found = max(((told(one), index, one) for index, one in enumerate(self.entries) if one.answered), key=lambda row: row[:2], default=None)
        found = found[2] if found and found[0] else None
        if found is None and act.then and nouns:      # «үнэмлэхний юмыг дахиад хэлчих»: nothing was found on it then, and that is said again (1/2)
            unfound = next((one for one in reversed(self.entries) if not one.answered and all(_held(word, _keys(one.asked + ' ' + one.read)) for word in nouns)), None)
            if unfound is not None:
                return dict(ask=unfound.read or unfound.asked, of=None)
        if found is None or asking and not (field and len(words) <= 5):
            return dict(ask=act.rest, of=None)          # «түрүүн асуусан барилгын тэнхимийн эрхлэгч нь хэн юм бэ» asks it whole
        if field:
            return dict(ask=field, of=found)
        if act.then == 'short' and len(found.items()) > 1:
            return self._reply(found, '\n'.join('• ' + re.split(r'\s+[—–-]\s+|:\s+|\s+\(', item)[0].strip(' .') for item in found.items()))
        return self._short(act, found) if act.then == 'short' else self._reply(found, found.text)

    def _nth(self, act, entry):
        lists = [one for one in [self.last, entry, *reversed(self.answered)] if one.answered and len(one.items()) > 1]
        named = [one for one in lists if act.then and all(_held(word, _keys(one.asked + ' ' + one.read)) for word in act.then.split())]
        holder = next(iter([one for one in named if len(one.items()) >= act.number] or named or lists), None)
        if holder is None:
            return dict(message='Дээрх хариулт дугаарласан жагсаалт биш байна. Аль зүйлийг нь асууж байгаагаа нэрээр нь бичнэ үү.', of=entry)
        items = holder.items()
        if act.number > len(items):
            return dict(message=f'Дээрх жагсаалтад {len(items)} зүйл байна.', of=holder)
        item = items[act.number - 1 if act.number > 0 else -1]
        name = re.split(r'\s+[—–-]\s+|:\s+|\s+\(', item)[0].strip(' .')
        if act.rest and 2 < len(name) <= 70:
            return dict(ask=f'{name} {act.rest}', of=None)
        told = next((section for section in self.sections if plain(section.heading) == plain(name)
                     and plain(item[len(name):].strip(' —–-:'))[:80] in plain(section.text)), None) if len(item) > len(name) + 20 else None
        if told is not None:                # a news item or a page's part named in the list: its own text
            return self._reply(holder, f'{told.heading}\n{_cut(told.text)[0]}', [dict(
                document_id=told.url, version=told.version, title=told.title, source_url_or_filename=told.url, locator=told.heading,
                retrieved_at=told.retrieved_at, approval_status='draft')])
        return self._reply(holder, item, item=name if 2 < len(name) <= 70 else '')

    def _other(self, act, entry):
        nouns = [act.rest] if act.rest else _nouns(entry.asked)[0]
        found = self.others(nouns)
        if not found:
            if act.rest and entry.answered and not _held(act.rest, _keys(entry.asked + ' ' + entry.read + ' ' + entry.text)):
                return None                 # «өөр анги» after a scholarship: a matter of its own
            left = self.rest(entry) if entry.answered and not entry.table else None
            if left:
                return self._reply(entry, left[0], left[1], piece=left[0], more='Цааш нь' if left[2] else '')
            return dict(message='Үүнээс өөр мэдээлэл олдсонгүй.' if entry.answered else 'Энэ талаар өөр мэдээлэл ч олдсонгүй.', of=entry,
                        offers=self.related(entry))
        return self._listed(entry, found)

    def _listed(self, entry, found):
        lines = [f'• {name}' + (f' — {first}' if first else '') for name, first, _ in found]
        return self._reply(entry, 'Дээр дурдаагүй нь:\n' + '\n'.join(lines), [citation for _, _, citation in found])

    def _then(self, act, entry):
        """What comes next: the chapter after the one an answer is from, or the next line of the list."""
        chapters = [section for section in self.sources(entry) if is_document(section)] if entry.answered else []
        if chapters:
            follow = self.rest(entry)
            if follow:
                return self._reply(entry, follow[0], follow[1], piece=follow[0], more='Цааш нь' if follow[2] else '')
        return dict(message='Юуны дараах тухай асууж байгаагаа нэмж бичнэ үү. Жишээ нь: «Бүртгүүлсний дараа яах вэ?»', of=entry)

    def _how(self, act, entry):
        if not entry.answered:
            return None
        steps = STEPS
        seen_first = entry.whole or entry.text
        lines = [line for line in seen_first.split('\n') if steps.search(line.casefold()) and not line.rstrip().endswith(':')]
        for section in self.sources(entry)[:3]:
            lines += [line for line in section.text.split('\n') if steps.search(line.casefold()) and len(line) > 25 and line not in lines]
        lines = [_bare_line(line.strip()) for line in lines][:4]
        return self._reply(entry, '\n'.join('• ' + line for line in lines) if len(lines) > 1 else lines[0]) if lines else None

    def _back(self, act, entry):
        # «эхнийх рүү нь буцъя» is the first question of the talk; «дүгнэх журам руу буцъя» the one that says it.
        found = None
        if act.rest:
            nouns, verbs = _nouns(act.rest)
            scored = [(sum(_held(word, _keys(one.asked + ' ' + one.read)) for word in nouns + verbs), index, one)
                      for index, one in enumerate(self.entries) if not one.act]
            # «эхнийх рүү нь буцъя, дүгнэх журам»: of two that fit, the first of the talk; otherwise the later one.
            best = max(scored, key=lambda row: (row[0], -row[1] if act.number == 1 else row[1]), default=None)
            found = best[2] if best and best[0] else None
        if found is None:
            turns = [one for one in self.entries if not one.act]
            found = turns[0] if act.number == 1 and turns else turns[-2] if len(turns) > 1 else entry
        if act.then:
            return dict(ask=act.then, of=found)
        if found.answered:
            return self._reply(found, found.text, note=f'«{found.asked}» гэсэн асуулт руу буцлаа.')
        return dict(ask=found.read or found.asked, of=found)

    def _recap(self, act, entry):
        rows = [(one.asked, self._short(act, one)['answer']) for one in self.answered[-6:]]
        if not rows:
            return dict(message='Одоогоор хариулсан зүйл алга.', of=entry)
        return self._reply(entry, 'Бидний ярьсан зүйл:\n' + '\n'.join(f'• {asked.rstrip("?？ ")}: {brief}' for asked, brief in rows))

    def _heard(self, claim, entry):
        """«худлаа, 5 жил гэж сонссон»: the line of the answer that says the same thing, with the same or another number."""
        numbers, nouns = re.findall(r'\d+', claim), _nouns(re.sub(r'\d+', ' ', claim))[0]
        lines = [unit.strip() for line in (entry.whole or entry.text).split('\n') for unit in re.split(r'(?<=[.!?;])\s+(?=[^\W\d_a-zа-яөү])', line)
                 if unit.strip() and not _ASIDE.match(unit)]
        fitting = [line for line in lines if all(_held(word, _keys(line)) for word in nouns)] if nouns else []
        same = [line for line in fitting or lines if numbers and all(re.search(rf'(?<!\d){number}(?!\d)', line) for number in numbers)]
        if same:
            return self._reply(entry, 'Тийм, сургуулийн мэдээлэлд ингэж бичсэн: ' + _bare_line(same[0]))
        return self._reply(entry, 'Сургуулийн мэдээлэлд ингэж бичсэн: ' + _bare_line(fitting[0])) if fitting else None

    def _reject(self, act, entry):
        picked = re.fullmatch(r'(?:би\s+)?(?P<of>(?:\S+\s+){0,2}?)(?:жагсаалтын\s+)?(?:(?P<n>\d{1,2})\s*-?\s*|(' + '|'.join(sorted(_ORDINALS, key=len, reverse=True)) + r')\s*)(?:дахь|дэх|дахийг|дэхийг|дахийг\s+нь)'
                              r'(?:\s+(?:нь|асууж|асуусан|асуугаад|байна|юм))*', act.rest)
        if picked:                          # «үгүй ээ, би жагсаалтын 2 дахийг асууж байна»
            number = int(picked.group('n')) if picked.group('n') else _ORDINALS[picked.group(3)]
            return self._nth(Act('nth', number, then=' '.join(_nouns(picked.group('of'))[0])), entry)
        heard = _HEARD.fullmatch(act.rest)
        told = self._heard(heard.group(1), entry) if heard and entry.answered and not entry.table else None
        if told:
            return told
        if len(_tokens(act.rest)) and (_nouns(act.rest)[0] or _nouns(act.rest)[1]):
            return dict(ask=act.rest, of=None)
        offers = [one for one in entry.offers + self.related(entry) if plain(one) != plain(entry.read)][:3]
        return dict(message='Уучлаарай, асуултыг тань буруу ойлгожээ. Юуны тухай асууснаа өөр үгээр бичнэ үү.', of=entry, offers=offers)

    def _yes(self, act, entry):
        if self.last.offers and len(self.last.offers) == 1:
            return dict(ask=self.last.offers[0], of=entry)
        return dict(message='Аль нь болохыг доороос сонгоно уу.' if self.last.offers else 'За. Өөр юу мэдэхийг хүсэж байна вэ?', of=entry,
                    offers=self.last.offers or self.related(entry))

    def _no(self, act, entry):
        return dict(message='За. Өөр асуух зүйл байвал асуугаарай.', of=entry)

    # -- what else is known of a matter
    @staticmethod
    def covers(entry, question):
        """Whether a question names nothing the earlier question did not: the same matter asked in other words."""
        nouns, verbs = _nouns(question)
        known = _keys(entry.asked + ' ' + entry.read)
        return bool(nouns) and all(_held(word, known) or word in ('ангид', 'мэргэжилд') for word in nouns)

    def strange(self, question, answer, *, any_noun=False):
        """Whether an answer found for a message that names nothing itself («тэр нь хэдэн төгрөг өгдөг вэ») never speaks of what the
        talk is about: the fee of the school, or another company's scholarship, after a question about Monbusho."""
        wanted = expected_value(question)
        nouns = [word for word in _nouns(question)[0] if not (wanted and word.startswith(tuple(wanted[1] or ()) + ('төгрөг', 'мөнгө', 'цаг')))]
        if nouns and not any_noun or self.about is None:
            return False
        subject = next((some for some in (_nouns(text)[0] for text in (self.last.asked if not self.last.act else '', self.about.asked, self.about.read))
                        if some), [])
        return bool(subject) and not any(_held(word, _keys(answer)) for word in subject)

    def subjects(self, limit=3):
        """What the talk has been about, the newest first («япон хэл», «сургалтын төлбөр»): the words an answered question opens
        with. A short follow-up that finds nothing as it stands may be about one of them."""
        found = [one.item for one in reversed(self.entries[-4:]) if one.item]
        for one in reversed(self.answered):
            words = []
            for word in _tokens(one.asked):
                if word in _EMPTY or _VERB.fullmatch(word) or word in ('долоо', 'хоногт', 'өдөр', 'өдөрт', 'сард', 'жилд'):
                    if words:
                        break
                    continue
                words.append(word)
            if words and not one.table:
                found.append(' '.join(words[:3]))
        return list(dict.fromkeys(found))[:limit]

    def related(self, entry, limit=3):
        """Stored questions on the same matter that this talk has not answered, their shortest wording."""
        nouns = [word for word in _nouns(entry.asked + ' ' + entry.read)[0] if len(word) > 3]
        asked = {plain(one.asked) for one in self.entries} | {plain(one.read) for one in self.entries}
        shown = {one.faq for one in self.entries if one.faq}
        scored = []
        for faq_id, faq in self.faqs.items():
            wordings = [faq['question'], *faq['question_aliases']]
            if faq_id in shown or any(plain(one) in asked for one in wordings):
                continue
            share = sum(_held(word, _keys(' '.join(wordings))) for word in nouns)
            if share:
                scored.append((share, -len(min(wordings, key=len)), min(wordings, key=len)))
        return [text for _, _, text in sorted(scored, reverse=True)[:limit]]

    def others(self, nouns, limit=4):
        """Sections of the pages named by the matter («тэтгэлэг») that this talk has not shown: (name, first sentence, citation)."""
        nouns = [word for word in nouns if len(word) > 3]
        if not nouns:
            return []
        seen, found, names = _seen(self.entries), [], set()
        for section in self.sections:
            if is_document(section) or not all(_held(word, _keys(section.heading + ' ' + section.label)) for word in nouns):
                continue
            if _new_share(section.text, seen) < 0.7 or plain(section.heading) in names or plain(section.heading) in seen:
                continue
            names.add(plain(section.heading))
            line = next((line.strip() for line in section.text.split('\n') if len(line.strip()) > 40), '')
            first = re.split(r'(?<=[.!?])\s+', line)[0]
            found.append((section.heading, first if len(first) <= 260 else '',
                          dict(document_id=section.url, version=section.version, title=section.title, source_url_or_filename=section.url,
                               locator=section.heading, retrieved_at=section.retrieved_at, approval_status='draft')))
        return found[:limit]

    # -- a short follow-up answered from the talk's own texts
    def point(self, question, entries=None, *, sources=True):
        """The lines of the talk's answers, or of the texts they come from, that say what is asked: dict(lines, entry,
        citations, header) or None. A line must hold every named thing of the question (or stand under it), at least one of
        them itself, and a value of the asked kind."""
        # «манай хүү 9 анги нь орж болох уу»: whose child asks is not what a line must hold.
        question = re.sub(r'(?<!\w)(?:манай|миний|манайх)\s+(?:хүү|охин|хүүхэд|хүүхд|дүү)\w*\s+(?=\S+\s+\S)', '', question, flags=re.I)
        nouns, verbs = _nouns(question)
        wanted = expected_value(question)
        valued = wanted is not None
        if entries is None and _TO_WHOM.fullmatch(plain(question)) and self.last is not None and not self.last.table:
            told = [_bare_line(line.strip()) for line in (self.last.whole or self.last.text).split('\n')
                    if not _ASIDE.match(line) and re.search(r'(?<!\w)(?:сурагч|оюутан|оюутн|төгсөгч|элсэгч)', line.casefold())]
            if told:
                return dict(lines=told[:4], entry=self.last, citations=self.last.citations, header='', note='')
        if valued and wanted[0] != 'person':      # «хэдэн төгрөг», «хэдэн цагт»: the unit is checked with the value
            nouns = [word for word in nouns if not word.startswith(tuple(wanted[1] or ()) + ('төгрөг', 'мөнгө', 'цагт', 'цагаас'))]
        if not nouns and not (valued or verbs):
            return None
        per = _PER_ONE.search(question.casefold())
        if entries is None:
            entries = [one for one in [self.about, *reversed(self.answered)] if one is not None and one.answered]
            entries = [one for index, one in enumerate(entries) if one not in entries[:index]][:6]
        for order, entry in enumerate(entries):
            if entry.table:
                continue
            if not nouns and order:
                break                       # «хэзээ вэ тэр»: only the answer just given
            blocks = [(entry.whole or entry.text, entry.asked + ' ' + entry.read, entry.citations, False)]
            if sources:
                blocks += [(section.text, section.heading + ' ' + section.title + ' ' + entry.asked, [dict(
                    document_id=section.url, version=section.version, title=section.title, source_url_or_filename=section.url,
                    locator=section.heading, retrieved_at=section.retrieved_at, approval_status='draft')], True) for section in self.sources(entry)]
            best = None
            for number, (text, above, citations, section) in enumerate(blocks):
                if per and not re.search(r'(?<!\w)(?:нэг|1)\s+' + re.escape(per.group(1)[:5]), text.casefold()):
                    continue
                hit = self._lines(question, nouns, verbs, wanted, text, above, section)
                if hit and (best is None or hit[0] > best[0]):
                    best = (hit[0], hit[1], citations, section, number)
            if best:
                header = (entry.whole or entry.text).split('\n')[0].strip()
                # «монбушо яаж авах вэ»: what the scholarship is, with no word on how it is got.
                how = re.search(r'(?<!\w)(?:яаж|хэрхэн)(?!\w)', question.casefold()) and not verbs and not STEPS.search(' '.join(best[1]).casefold())
                # «бүх оюутан явдаг уу»: the line on all of them is the answer («Бүх хүүхдүүд явахгүй», 12/29).
                everyone = re.compile(r'(?<!\w)(?:бүх|бүгд)')
                if everyone.search(question.casefold()) and not any(everyone.search(line.casefold()) for line in best[1]):
                    told = [_bare_line(line.strip()) for line in (entry.whole or entry.text).split('\n') if everyone.search(line.casefold()) and not _ASIDE.match(line)]
                    best = (best[0], told[:1] + list(best[1]), *best[2:])
                return dict(lines=best[1], entry=entry, citations=best[2], header=header if header.endswith(':') and not best[3] else '',
                            note='Яаж гэдгийг нь сургуулийн мэдээлэлд бичээгүй байна.' if how else '')
        return None

    @staticmethod
    def _lines(question, nouns, verbs, wanted, text, above, section=False):
        said, valued = question.casefold(), wanted is not None
        raw = [line.strip() for line in text.split('\n') if line.strip()]
        header, over = '', _keys(above)
        scored = []
        for index, line in enumerate(raw):
            if line.endswith(':') and len(line) < 90:
                header = line
                continue
            if _ASIDE.match(line):
                continue
            keys = _keys(line)
            # «математик нь хэдэн оноотой вэ»: «Оноо: Математик 40, Физик 20», the number right after the name.
            by_name = [unit for unit in re.split(r'(?<=[.!?;])\s+(?=[^\W\d_a-zа-яөү])', line) if any(
                _held(word, _keys(name)) for word in nouns for name in re.findall(r'([^\W\d_]{3,})(?:/[^\W\d_]+)?\s+\d{1,3}(?![\d.])', unit))] \
                if nouns and re.search(r'(?<!\w)(?:хэд|хэдэн)\s+оноо|оноо\w*\s+хэд', said) else []
            if by_name and re.search(r'(?<!\w)оноо', line.casefold()):
                scored.append(((len(nouns) + 1, 1, -index), _bare_line(by_name[0]).strip()))
                continue
            own = [word for word in nouns if _held(word, keys)]
            counted = valued and wanted[0] == 'count' and _counted(wanted[1], line)
            missing = [word for word in nouns if word not in own and not _held(word, _keys(header)) and not _held(word, over)]
            if own and _VALUE.search(line):
                missing = [word for word in missing if not _KIND_OF_VALUE.fullmatch(word)]
            acts = sum(_does(word, line) for word in verbs)
            # Two named things in one line say enough («зуны амралтаар явж болох уу»: «… зуны амралтаар хамрагдана»).
            if missing and acts > 1:        # «гадаа хэвлүүлж авчрах уу эсвэл тэнд нь бичих юм уу»: the acts say enough
                missing = []
            if missing or not (own or acts > 1 or not nouns and (valued or acts)) \
                    or verbs and not acts and not counted and not (valued and not section) and not (len(own) > 1 and (valued or _YES_NO.search(said))):
                continue
            units = [part for part in re.split(r'(?<=[.!?;])\s+(?=[^\W\d_a-zа-яөү])', line)] if len(line) > 160 else [line]
            fitting = [unit for unit in units if any(_held(word, _keys(unit)) for word in own) or not own]
            if valued:      # «Монбүшёо … тэтгэлэг. Одоогоор 12 оюутан хамрагдсан»: the value may stand in the next sentence
                sure = [unit for unit in fitting if value_supported(question, unit)] or [unit for unit in units if value_supported(question, unit)]
                # «хэн хамт орох вэ»: a parent is no name, but the line says who.
                # «хэзээ авчрах вэ»: «… бичгийн шалгалтын өдөр биечлэн авчирна» names no date, but it is the time.
                fitting = sure or (fitting if own and wanted[0] == 'person' and re.search(r'(?<!\w)хэн', said)
                                   or acts and wanted[0] == 'date' and _WHEN_SAID.search(line.casefold())
                                   or counted else [])
            if not fitting:
                continue
            best = line if _WHAT_IS.search(said) and len(line) < 700 else max(fitting, key=lambda unit: sum(_held(word, _keys(unit)) for word in own) + sum(_does(word, unit) for word in verbs))
            scored.append(((len(own), acts, -index), _bare_line(best).strip()))
        if not scored:
            return None
        top = max(score[:2] for score, _ in scored)
        lines = [line for score, line in scored if score[:2] == top]
        if len(lines) > 4 or len(' '.join(lines)) > 900 and len(lines) > 1:
            return None                     # the word stands everywhere: nothing narrower than the answer itself
        return top, lines
