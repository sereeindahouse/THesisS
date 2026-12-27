"""Short questions whose meaning is the subject of the talk, and matters the school's data does not hold (2026-12-24).

The same reading of 143 mistakes as dialogue_focus.py found two more causes.

1. «бүртгэл хэзээ эхлэх вэ», «шалгалт нь юу вэ», «хэдэн хувь» are whole questions to a person who has been talking about
   admission or the olympiad; the search took any page with the same words (a training course's start, an olympiad's rooms).
   ``whole_question`` gives the full wording the stored answers and tables already answer.
2. Retaking an examination, a leave, changing class, how long a book may be kept: none of the school's texts says anything
   about them, and the search showed admission results or a programme's aims instead. ``Gaps`` says that nothing was found
   and which office to ask. Each row carries the words its facts would be written with; a row whose words appear in the
   loaded texts switches itself off, so new information from the school is never hidden behind it.

No model and no facts here: only wordings.
"""
from pathlib import Path
import re
import sqlite3

ADMISSION, OLYMPIAD, SCHOLARSHIP, CLUB, CANTEEN, DORMITORY, STUDY, PAPER, FEE = (
    'admission', 'olympiad', 'scholarship', 'club', 'canteen', 'dormitory', 'study', 'paper', 'fee')
LIBRARY = 'library'
SUBJECTS = (ADMISSION, OLYMPIAD, SCHOLARSHIP, CLUB, CANTEEN, DORMITORY, STUDY, PAPER, FEE, LIBRARY)
RETAKE = (r'дахин\s+(?:шалгалт|суралц|үзэх|өгөх|өгч|сурах)|нөхөн\s+шалгалт|(?<![\w-])[fф]\s+(?:ав|үнэлгээ|дүн)|'
          r'(?:шалгалт|хичээл)(?:ад|анд|д|т)?\s+(?:уна(?:ч|в|с|х|л|г|ж|ад|\b)|тэнц(?:эх)?гүй|тэнцээгүй)|^\s*(?:хэрэв\s+)?уна(?:вал|чихвал|сан\s+бол)')
LEAVE = (r'(?:жилийн|эрүүл\s+мэндийн)\s+чөлөө|(?<!\w)чөлөө\s+(?:ав|хүс)|сургуулиас\s+(?:гар(?:ах|вал|ъя)|хас)|'
         r'анги(?:а|аа|ийг|ийгээ)?\s+(?:соли|сольж)')
# The subject a message opens; the first that fits. A message with none keeps the subject before it.
TOPICS = tuple((name, re.compile(pattern)) for name, pattern in (
    (STUDY, RETAKE + '|' + LEAVE),
    (PAPER, r'тодорхойлолт|лавлагаа|дүнгийн\s+(?:хуулга|жагсаалт)'),
    (OLYMPIAD, r'олимпиад'), (SCHOLARSHIP, r'тэтгэл(?:эг|г)'), (DORMITORY, r'дотуур\s+байр|оюутны\s+байр'),
    (LIBRARY, r'номын\s+сан|(?<!\w)ном(?:ыг|оо|уудаа)?\s+(?:зээл|ав|хэд|буцаа|хоц)'),
    (CLUB, r'(?<!\w)клуб|дугуйлан|робокон|секц'), (CANTEEN, r'гуанз|(?<!\w)хоол|цайн\w*\s+газар|буфет|кафе'),
    (ADMISSION, r'(?<!\w)эссэ|элс(?:эх|элт|эж|ье|ээд|вэл)|бүртгүүл|бүртгэл|2\s*-?\s*р\s+курст|шилжиж\s+(?:орж|сурч)|анги\s+төгс|инженерт?\s+(?:орох|орж|оръё)'),
    (FEE, r'(?<!хө)төлбөр|хөнгөлөлт')))      # not the end of «хөтөлбөр» (12/25)
END = r'(?:\s+(?:вэ|бэ|уу|үү|юу|юм|бол|гэж|байна|тэр|энэ))*'
_THEN = r'(?:(?:за|харин|тэгвэл|тэгээд|нөгөө|тэгэхээр)\s+)*'
PROGRAMMES = (('механик', 'Механик инженерийн тэнхимийн талаар танилцуулна уу.'),
              ('хими', 'Химийн инженерийн тэнхимийн талаар танилцуулна уу.'),
              ('барилг', 'Барилгын инженерийн тэнхимийн талаар танилцуулна уу.'),
              ('цахилгаа', 'Цахилгаан электроникийн инженерийн тэнхимийн талаар танилцуулна уу.'),
              ('компьютер', 'Компьютерын ухааны тэнхимийн талаар тайлбарлана уу.'))
_NAME = r'(механик|хими|барилг|цахилгаа|компь?ютер|комп(?!\w)(?:[\s-]*(?:ийн|ын)(?!\w))?)\w{0,6}'
_KIND = r'(?:\s+(?:инженер|ухаан|электроник|дэд|бүтц)\w*)*'
ABOUT_PROGRAMME = re.compile(_THEN + _NAME + _KIND + r'(?:\s+(?:тэнхим|хөтөлбөр|мэргэжил|мэргэжл|анги)\w*)?\s+(?:нь\s+)?'
                             r'(?:ямар(?:\s+(?:юм|байдаг|мэргэжил|хөтөлбөр))?|юу\s+(?:хийдэг|заадаг|сурдаг|судалдаг|үздэг)|(?:талаар|тухай)(?:\s+(?:дэлгэрэнгүй|мэдээлэл))?(?:\s+(?:өгөөч|хэлээч|хэлж\s+өгөөч))?)' + END)
# «харин химийн анги», «тэгвэл барилга»: the next programme of the talk, named alone (12/27).
THAT_PROGRAMME = re.compile(r'(?:за\s+)?(?:харин|тэгвэл|тэгээд|тэгэхээр|бас)\s+' + _NAME + _KIND + r'(?:\s+(?:тэнхим|хөтөлбөр|мэргэжил|мэргэжл|анги)\w*)?(?:\s+нь)?' + END)
# The lessons of one year of a programme: its class's timetable is the only list there is.
_CLASS_OF = dict(механик='МИ', хими='ХИ', барилг='БИ', цахилгаа='ЦИ', компьютер='КУ')
YEAR_LESSONS = re.compile(r'(?:(?:харин|тэгвэл|тэгээд|би|бид|тэнд)\s+)*(?:' + _NAME.replace('(механик', '(?P<name>механик', 1) + _KIND + r'(?:\s+(?:тэнхим|хөтөлбөр|мэргэжил|мэргэжл|анги)\w*)?\s+)?'
                          r'(?P<year>[1-5])\s*-?\s*(?:р|дугаар|дүгээр)\s+курс(?:т|ийнхэн|ийнхан|ын|ийн)?\s+(?:нь\s+)?(?:ямар(?:\s+ямар)?\s+хичээл\w*|юу|хичээл\w*\s+(?:нь\s+)?(?:юу|ямар))'
                          r'(?:\s+(?:үздэг|үзэх|үзнэ|ордог|орох|заадаг|заах|сурдаг|судалдаг|байдаг|байгаа))?' + END)
WEEK_OF = re.compile(r'([а-яөү]{2})\s?-?\s?([1-5])(?:\s+анги\w*)?\s+(?:\S+\s+)?(?:7|долоо)\s+хоног\w*\s+(?:хичээл|хуваарь)\w*(?:\s+(?:ямар|нь))?' + END)
# «япон хэл заадаг багш хэн бэ», «python заадаг багш байгаа юу»: the tables know subjects by their genitive.
_TAUGHT = ((r'япон\s+хэл', 'Япон хэлний'), (r'англи\s+хэл', 'Англи хэлний'), (r'монгол\s+хэл', 'Монгол хэлний'), (r'математик|матем', 'Математикийн'),
           (r'физик', 'Физикийн'), (r'биологи', 'Биологийн'), (r'алгебр', 'Алгебрын'), (r'геометр', 'Геометрийн'), (r'биеийн\s+тамир|хөдөлгөөн', 'Биеийн тамирын'),
           (r'хими', 'Химийн'), (r'програм+(?:члал|\s+хангамж|чилал)?|кодинг|код|python|питон|java|c\+\+', 'Програмчлалын'))
SUBJECT_TEACHER = re.compile(r'(?:(?:харин|тэгвэл|тэгээд|танайд|тэнд|та\s+нарт)\s+)*(?P<subject>' + '|'.join(f'(?:{stem})' for stem, _ in _TAUGHT) + r')(?:ийг|ыг|ийн|ын|ний|нд|ий)?(?:\s+хичээл\w*)?\s+'
                             r'(?:хэн\s+(?:заа|ор)\w+|(?:заадаг|ордог|заах)\s+багш\w*(?:\s+(?:нар|нь))?(?:\s+(?:хэн|байгаа|байдаг|бий|хаана))+|багш(?:\s+нар)?\s+(?:хэн|байдаг|байгаа|бий))' + END)
DIFFERENCE = re.compile(_THEN + _NAME + _KIND + r'(?:\s*,\s*|\s+(?:болон|ба|хоёр|эсвэл)?\s*)' + _NAME + _KIND
                        + r'(?:\s+(?:хоёр|хоёрын|мэргэжл|хөтөлбөр)\w*)*\s+(?:ялгаа\w*|юугаараа\s+ялгаатай|аль\s+нь\s+(?:дээр|сайн|тохир)\w*(?:\s+\w+)?)(?:\s+нь)?(?:\s+юу)?' + END)
FEE_QUESTION = 'Сургалтын төлбөр хэд вэ?'
SAME_FEE = 'Бүх мэргэжлийн сургалтын төлбөр адилхан уу?'
EXAM_QUESTION = 'Элсэлтийн шалгалт ямар байдаг вэ?'
SECOND_COURSE = '10-р анги төгссөн бол 2-р курст элсэж болох уу?'
DISCOUNT = 'Олимпиадад байр эзэлбэл төлбөрийн хөнгөлөлт хэдэн хувь вэ?'
SCHOLARSHIP_HOW = 'Монбүшёо тэтгэлэгт яаж хамрагдах вэ?'
CLUB_JOIN = 'Клубт яаж элсэх вэ?'
CLUB_DAYS = 'Клуб долоо хоногт хэдэн удаа хичээллэдэг вэ?'
OLYMPIAD_SUMS = 'Олимпиадын хөнгөлөлттэй бол хэдэн төгрөг төлөх вэ?'
CANTEEN_QUESTION = 'Сургууль дээр гуанз бий юу?'
WHOM = r'хэнд\s+(?:ханд|хэл)\w+|(?:хаана|хаашаа)\s+ханд\w+|хэнтэй\s+(?:уулз|холбогд|ярь)\w+|хэн\s+хариуцдаг'
# (the subjects it needs, or None for any; the whole message; the question it means)
WHOLE = tuple((topics, re.compile(_THEN + '(?:' + pattern + ')' + END), question) for topics, pattern, question in (
    (None, r'(?:онлайн\s+|цахим\s+|элсэлтийн\s+)?бүртгэл(?:\s+нь)?\s+(?:хэзээ|хэдийд|хэдэн\s+сард)(?:\s+(?:эхл|бол|дуус|хаагд|нээгд)\w*)?', 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'),
    ((ADMISSION, FEE, None), r'(?:хэзээ|хэдийд|хэдэн\s+сард)\s+бүртгүүл\w*|бүртгүүлэх\s+хугацаа(?:\s+нь)?(?:\s+хэзээ)?', 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'),
    # «тэтгэлэг нь?», «дотуур байр байгаа юу» after a discount and «ярилцлага нь?» after the essay repeated the earlier
    # answer (12/25): a subject said alone is asked by itself.
    (None, r'(?:дотуур|оюутны)\s+байр(?:\s+(?:нь|чинь))?(?:\s+(?:байдаг|байгаа|бий))?', 'Дотуур байр байдаг уу?'),
    (None, r'тэтгэлэг(?:\s+(?:нь|чинь))?(?:\s+(?:байдаг|байгаа|бий))?', 'Ямар тэтгэлэг байдаг вэ?'),
    ((ADMISSION, FEE), r'ярилцлага(?:\s+(?:нь|чинь))?(?:\s+(?:ямар|яадаг|яах))?', 'Элсэлтийн ярилцлага ямар байдаг вэ?'),
    ((ADMISSION, FEE), r'(?:онлайн\s+|цахим\s+)?бүртгэл(?:\s+(?:нь|чинь))', 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'),
    ((ADMISSION, FEE), r'(?:төлбөрийн\s+)?хөнгөлөлт(?:\s+(?:нь|чинь))?(?:\s+(?:байдаг|байгаа|бий))?', 'Сургалтын төлбөрийн хөнгөлөлт байдаг уу?'),
    (None, r'номын\s+сан(?:\s+(?:нь|чинь))', 'Номын сан хаана байдаг вэ?'),
    (None, r'байр(?:\s+нь)?\s+(?:байдаг|байгаа|бий|байна|өгдөг|гаргаж\s+өгдөг)', 'Дотуур байр байдаг уу?'),
    # «танай сургуульд сурмаар байна», «би оюутан болох гэсэн юм»: a wish, not a question; how to apply is what is meant.
    (None, r'(?:(?:би|бид|хүү|охин|хүүхэд|дүү|маань|минь|манай|хүүхдээ|хүүгээ|охиноо|танайд|энд|(?:танай\s+|энэ\s+)?(?:сургуульд|коллежид|шмтк-?д))\s+)*'
           r'(?:элс(?:эхийг|эх|ье|мээр|үүлэх|үүлье)|сур(?:ахыг|ах|ъя|маар|гах|гая)|оюутан\s+бол(?:ох(?:ыг)?|моор|ъё)|(?:элсэхийн|оюутан\s+болохын|сурахын)\s+тулд)'
           r'(?:\s+(?:хүсэж|хүсэлтэй|гэсэн|гэж|бодож|байна|байгаа|юм|юмаа|яах|яадаг|яаж|вэ))*', 'Сургуульд яаж элсэх вэ?'),
    (None, r'дэд\s+захирал(?:\s+нь)?(?:\s+хэн)?', 'Дэд захирал хэн бэ?'),
    ((CLUB,), r'(?:(?:би|бид|тэнд|түүнд|тэр)\s+)*(?:яаж|хэрхэн|хаана)\s+(?:элсэх|орох|бүртгүүлэх|нэгдэх)(?:\s+(?:вэ|бэ|түүнд|тэнд|тэр))*', CLUB_JOIN),
    (None, r'(?:\w+\s+){0,2}(?:клуб|дугуйлан)\w*(?:\s+(?:нь|чинь|рүү|руу))?\s+(?:яаж|хэрхэн|хаана)\s+(?:элсэх|орох|бүртгүүлэх|нэгдэх)', CLUB_JOIN),
    ((CLUB,), r'(?:(?:манай|танай)\s+)?(?:сургууль|коллеж|оюутнууд|оюутан)(?:\s+нь)?\s+(?:оролцдог|ордог|явдаг)', 'Сургууль дээр ямар клуб байдаг вэ?'),
    ((CLUB,), r'(?:(?:долоо\s+хоногт|клуб\w*|тэд|тэр)\s+)*(?:хэд\s+хоногт|хэд(?:эн)?\s+(?:удаа|өдөр)|хэзээ|ямар\s+өдөр|хэдэн\s+цагт)\s+(?:хичээллэ|болд|цугл|явагд|бэлтгэл)\w*', CLUB_DAYS),
    # The hours of the lessons are the same for everybody: after a department this was looked for among its texts.
    (None, r'хичээл(?:\s+нь)?\s+(?:хэдэн\s+цагт|хэдэд|хэдээс|хэдэн\s+цагаас)\s+эх\w+|(?:хэдэн\s+цагт|хэдэд|хэдээс|хэдэн\s+цагаас)\s+хичээл(?:\s+нь)?\s+эх\w+', 'Хичээл хэдэн цагт эхэлдэг вэ?'),
    (None, r'(?:япон\w*\s+)?дадлага(?:д)?(?:\s+нь)?\s+(?:хэзээ|хэдийд|хэдэн\s+сард)\s+(?:эхл|эхэл|болд|болох|яв|хий|гар)\w*', 'Өвлийн болон зуны дадлага хэдэн сард болдог вэ?'),
    ((ADMISSION,), r'(?:аль|ямар)\s+мэргэжл(?:ээр|үүдээр)(?:\s+(?:нь|элсэх|орох|сурах|болох))*', 'Ямар мэргэжлээр элсэх вэ?'),
    (None, r'(?:бид\s+|тэнд\s+)?япон\s+хэл(?:ийг|ний\s+хичээл)?\s+(?:заавал|албан\s+журмаар)\s+(?:үзэх|үздэг|сурах|сурдаг|судлах)(?:\s+(?:ёстой|хэрэгтэй|шаардлагатай))?', 'Япон хэлийг хэддүгээр курсээс үздэг вэ?'),
    (None, r'(?:япон(?:ы)?\s+)?(?:коосэн|косэн|коосен|косен|kosen)\w*(?:\s+(?:сургууль|тогтолцоо|систем|боловсрол))?(?:\s+(?:нь|чинь|гэдэг|гэж|гээд))*\s+(?:юу|ямар)(?:\s+(?:сургууль|юм|гэсэн\s+үг|хэрэг))?', 'Коосэн гэж юу вэ?'),
    (None, r'(?:\S+\s+){0,4}?(?:хөнгөлөлт|олимпиад)\w*\s+(?:\S+\s+){0,4}?байр\w*\s+(?:\S+\s+){0,3}?(?:хэдэн\s+төгрөг\w*|хэд)\s+(?:төл|хасагд|хөнгөл|хэмнэ|бол)\w*(?:\s+вэ)?', OLYMPIAD_SUMS),
    # 12/27: a programme named with the fee found nothing, though every programme has the same published fee.
    (None, r'(?:' + _NAME + _KIND + r'(?:\s+(?:мэргэж|хөтөлбөр|анги|тэнхим)\w*)?|(?:энэ|тэр|бүх|бусад|аль\s+ч|өөр)\s+мэргэж\w+)\s+(?:(?:сургалтын|жилийн)\s+)?төлбөр\w*'
           r'(?:\s+(?:нь|жилдээ|жилд|хэд|хэдэн|төгрөг|ямар|адил\w*|ижил\w*|өөр|ялгаатай))*', FEE_QUESTION),
    ((FEE,), r'(?:(?:өмнөх|нөгөө|тэр)\s+)*(?:' + _NAME + _KIND + r'(?:\s+мэргэж\w+)?|(?:бусад|бүх|өөр)\s+мэргэж\w+)(?:\s+(?:нь|ч|бас|бодвол|хувьд))*'
             r'(?:\s+(?:аль\s+нь|илүү))*\s+(?:адил\w*|ижил\w*|өөр|ялгаатай|үнэтэй|хямд)', SAME_FEE),
    ((FEE,), r'(?:нийт|бүгд|нийлээд|нийтдээ|[45]\s+жилд)(?:\s+(?:нийт|нийтдээ))?\s+(?:хэд|хэдэн\s+төгрөг)(?:\s+(?:болох|төлөх|болдог|төлбөр\w*))*', '5 жилийн сургалтын төлбөр нийтдээ хэд вэ?'),
    ((FEE,), r'(?:аль\s+мэргэжил|аль\s+нь)\s+(?:илүү\s+|хамгийн\s+)?(?:үнэтэй|хямд)|(?:бүгд|бүх\s+мэргэжил)\s+(?:адил\w*|ижил\w*)(?:\s+(?:үнэтэй|төлбөртэй))?', SAME_FEE),
    ((FEE,), r'(?:(?:яасан|их|нэлээн|дэндүү|арай|жаахан)\s+)*(?:үнэ?тэй(?:маа|юмаа)|(?:үнэ?тэй|өндөр)(?:\s+(?:юмаа|юм|байна|санагд\w+|шүү|дээ|аа|нь))+)|(?:яаж\s+)?хямдруул\w*(?:\s+болох)?',
     'Сургалтын төлбөрийн хөнгөлөлт байдаг уу?'),
    ((None, SCHOLARSHIP, FEE, STUDY, ADMISSION), r'(?:сургалтын\s+)?тэтгэл(?:эг|гийг|гээ|эгийг|эгт|эгээ)\s+(?:нь\s+)?(?:яаж|хэрхэн)\s+(?:авах|авдаг|авч|хамрагд)\w*(?:\s+(?:болох|болдог))?', SCHOLARSHIP_HOW),
    ((OLYMPIAD, FEE), r'(?:(?:тэгээд|тэр|нь|би|хүү|охин|олимпиадад|[1-3]\s*-?\s*р|нэгдүгээр|эхний|хоёрдугаар|гуравдугаар|тусгай)\s+){0,4}байр\w*(?:\s+(?:ав|эзэл|эзл|орвол|ороход|бол)\w*)*'
                      r'(?:\s+(?:жилд|нийт|хөнгөлөлт\w*|төлбөр\w*))*\s+(?:хэдэн\s+төгрөг\w*|хэд)\s+(?:төл|хасагд|хөнгөл|хэмнэ|бол)\w*(?:\s+вэ)?', OLYMPIAD_SUMS),
    ((OLYMPIAD, FEE), r'(?:[1-5]0\s*(?:%|хувь)\w*)(?:\s+(?:нь|гэвэл|гэдэг|гэхээр|бол|хөнгөлөлт\w*|хөнгөлүүлбэл))*\s+(?:хэдэн\s+төгрөг\w*|хэд)(?:\s+(?:төл|хасагд|хөнгөл|бол|гэсэн)\w*)*', OLYMPIAD_SUMS),
    ((CLUB,), r'(?:(?:клуб\w*|түүнийг|үүнийг)\s+)?хэн(?:\s+нь)?\s+(?:хариуц|удирд)\w+', 'Клубийн талаар хэнд хандах вэ?'),
    (None, r'(?:танайд\s+|тэнд\s+)?(?:нягтлан(?:\s+бодо\w+)?|хууль\w*|хуульч|эмч|анагаах\w*|сувилагч|эдийн\s+засаг\w*|маркетинг|архитектур\w*|аялал\s+жуулчлал\w*|бизнес\w*|менежмент\w*|уул\s+уурхай\w*|геологи\w*|тогооч|үсчин)'
           r'\s+(?:\S+\s+)?(?:анги|мэргэж|хөтөлбөр)\w*(?:\s+(?:нь|чинь))?\s+(?:байдаг|байгаа|бий|байна)', 'Эмч, нягтлан, хуульч, архитектур зэрэг мэргэжлээр сургадаг уу?'),
    (None, r'(?:(?:маргааш|өнөөдөр|нөгөөдөр|бид|би|шууд|хүүхэдтэйгээ|танайд|энд|(?:танай\s+)?(?:сургууль\w*|кампус\w*|коллеж\w*))\s+)*(?:очиж|ирж|очоод|ирээд)\s+(?:үз|танилц|сонирх)\w*\s+(?:болох|болно|болдог)', 'Сургуультай танилцаж болох уу?'),
    (None, r'(?:(?:танай\s+)?(?:сургууль\w*|кампус\w*)\s+)+(?:үзэх|үзэж\s+сонирхох|танилцах)\s+(?:боломж\w*|болох)(?:\s+(?:байдаг|байгаа|бий))?', 'Сургуультай танилцаж болох уу?'),
    ((ADMISSION,), r'(?:ямар|юун|юуны)\s+хичээл(?:ээр|ээс|үүдээр|үүдээс|ийн)(?:\s+(?:авдаг|авах|өгдөг|өгөх|болдог|шалгалт\w*))?', EXAM_QUESTION),
    ((FEE, SCHOLARSHIP), r'олимпиад\w*\s+(?:ор|оролц|байр)\w*(?:\s+(?:бол|яах))*', DISCOUNT),
    (None, r'(?:(?:тэр|энэ|уг|' + _NAME + _KIND + r')\s+(?:тэнхим|анги|мэргэж|хөтөлбөр)\w*\s+(?:нийт\s+)?хэдэн\s+(?:оюутан|хүүхэд|сурагч|хүн)\w*(?:\s+(?:сур|байд|суралц|бий)\w*)*)', 'Тэнхимүүд хэдэн оюутантай вэ?'),
    ((SCHOLARSHIP,), r'(?:тэнд\s+|нийт\s+|одоогоор\s+)*хэдэн\s+(?:хүн|оюутан|хүүхэд)\s+(?:тэнц|хамрагд|ав|яв|шалгар)\w*', 'Монбүшёо тэтгэлэгт хэдэн оюутан хамрагдсан бэ?'),
    ((CLUB,), r'(?:\S+\s+биш\s+)?(?:спорт(?:ын|оор)?|сагс(?:ан\s+бөмбөг)?|волейбол|теннис|иог)(?:\s+(?:клуб|дугуйлан|секц)\w*)?(?:\s+(?:нь|байдаг|байгаа|бий|ямар))*', 'Спортын ямар клуб байдаг вэ?'),
    (None, r'(?:(?:тэнд|тэр|энд|танайд|бид|би)\s+)*робот\s+(?:хийх|хийдэг|хийж|бүтээх|бүтээдэг)(?:\s+(?:болох|болдог|боломжтой))?', 'Робот хийдэг клуб байдаг уу?'),
    (None, r'(?:элссэн\s+бол\s+|төгсөөд\s+)?(?:заавал\s+)?япон(?:д|\s+руу|\s+улс\w*(?:\s+руу)?)\s+(?:заавал|бүгд|бүгдээрээ|бүх\s+(?:хүүхэд|оюутан|хүн)|хүн\s+бүр)\s+яв\w*(?:\s+(?:ёстой|хэрэгтэй))?', 'Япон руу бүх хүүхдээ явуулдаг уу?'),
    (None, r'хэдэн\s+жил\s+(?:сураад|сурч\s+байж|сурсны\s+дараа|суралцаад|болоод)\s+япон(?:д|\s+руу)?\s+(?:яв|оч)\w*(?:\s+(?:болох|болдог|боломжтой))?', 'Япон руу хэддүгээр курсээс явдаг вэ?'),
    (None, r'(?:төгсөөд\s+|заавал\s+)?монгол(?:д|доо|доог)\s+(?:үлдэж\s+|бас\s+)?ажилл\w*(?:\s+(?:болох|болдог|боломжтой))?', 'Төгсөөд Монголдоо ажиллаж болох уу?'),
    ((FEE, OLYMPIAD), r'(?:[1-3]\s*-?\s*(?:р|дахь|дэх|дугаар)|нэгдүгээр|хоёрдугаар|гуравдугаар|хоёр\s*дахь|гурав\s*дахь|эхний|тусгай)\s+байр(?:ынх|ных|ийнх)?(?:ын|ны)?(?:\s+(?:нь|бол|авбал|эзэлбэл|тэгвэл))*', OLYMPIAD_SUMS),
    (None, r'(?!.*(?:хаасан|элс))(?:\S+\s+){0,4}?(?:цэргийн\s+алба\w*|цэрэгт(?=\s+(?:яв|тат|ор|авах))|цэрэг\s+(?:болох|яах))(?:\s+\S+){0,5}', 'Оюутан цэрэгт хамрагддаг уу?'),
    (None, r'(?:хэдэн\s+цагт|хэдэн\s+цагаас|хэзээ)\s+(?:очиж|ирж|очвол|ирвэл)\s+(?:болох|болдог|зүгээр|дээр)', 'Сургуулийн ерөнхий ажлын цаг хэд вэ?'),
    (None, r'(?:\S+\s+){0,5}?(?:эргэж\s+)?залгах\s+(?:дугаар|утас)\w*(?:\s+(?:байгаа|бий|байна|хэд))*', 'Сургуулийн утасны дугаар хэд вэ?'),
    (None, r'(?:\S+\s+){0,4}?дадлаг\w*\s+(?:\S+\s+){0,5}?хэдэн\s+(?:иен|йен|ен|yen)\w*(?:\s+(?:өгдөг|авах|авдаг|билээ|гэсэн))*', 'Японд дадлага хийвэл цалин өгдөг үү?'),
    (None, r'(?:тэнд\s+|танайд\s+)?хоол(?:\s+(?:нь|чинь))?\s+(?:ямар|яаж|сайн|амттай)(?:\s+(?:байдаг|юм))?', CANTEEN_QUESTION),
    ((CLUB,), r'хэн\s+(?:хариуц|удирд)\w+(?:\s+(?:юм|вэ))?(?:\s+клуб\w*)?', 'Клубийн талаар хэнд хандах вэ?'),
    ((FEE,), WHOM, 'Сургалтын төлбөрийн талаар хэнд хандах вэ?'),
    ((SCHOLARSHIP,), WHOM, 'Тэтгэлгийн талаар хэнд хандах вэ?'), ((CLUB,), WHOM, 'Клубийн талаар хэнд хандах вэ?'),
    ((DORMITORY,), WHOM, 'Дотуур байрны талаар хэнд хандах вэ?'), ((ADMISSION,), WHOM, 'Элсэлтийн талаар хэнд хандах вэ?'),
    (None, r'(?:шилжиж\s+|шилжин\s+)?2\s*-?\s*р\s+курст\s+(?:шилжиж\s+|шилжин\s+|шууд\s+)?(?:орж|элсэж|сурч|суралцаж)\s+(?:болох|болно)', SECOND_COURSE),
    ((ADMISSION, None), r'10\s*-?\s*(?:р|дугаар)?\s+анги(?:а|ийг)?\s+төгс\w+(?:\s+бол)?\s+(?:(?:орж|элсэж|сурч)\s+)?(?:болох|болно)', SECOND_COURSE),
    ((ADMISSION,), r'шалгалт(?:\s+нь)?\s+(?:юу|ямар|өөр|юунаас)(?:\s+(?:юу|байдаг|хичээлээс))?', EXAM_QUESTION),
    (None, r'(?:\w+\s+){1,7}шалгалт\s+нь\s+өөр', EXAM_QUESTION),
    ((ADMISSION,), r'шалгалт(?:\s+нь)?\s+хэзээ(?:\s+(?:болох|болдог|авах))?', 'Элсэлтийн шалгалт хэзээ болдог вэ?'),
    ((ADMISSION,), r'(?:ямар\s+)?(?:бичиг(?:\s+баримт)?|материал)\s+(?:бүрдүүлэх|хэрэгтэй|шаардлагатай|өгөх)', 'Элсэхэд ямар бичиг баримт хэрэгтэй вэ?'),
    (None, r'олимпиад\w*\s+(?:түрүүл|байр\s+эзэл|байр\s+эзл|медаль\s+ав|амжилт\s+гарга)\w*(?:\s+бол)?(?:\s+(?:яах|хөнгөлөлт\w*|ямар\s+хөнгөлөлт\w*)\w*(?:\s+\w+)?)?', DISCOUNT),
    ((OLYMPIAD, FEE), r'хэдэн\s+(?:хувь|процент)\w*(?:\s+хөнгөлөлт\w*)?|хөнгөлөлт(?:\s+нь)?\s+(?:хэд|хэдэн\s+хувь)', DISCOUNT),
    ((SCHOLARSHIP,), r'(?:яаж|хэрхэн)\s+(?:авах|авдаг|хамрагд\w+|өргөдөл\s+гарга\w+)|хэдэн\s+(?:хувь|процент)\w*|хэн\s+(?:авах|авдаг|хамрагд\w+)(?:\s+боломжтой)?', SCHOLARSHIP_HOW),
    (None, r'(?:сургуулийн\s+)?(?:гуанз|хоолны\s+газар|цайны\s+газар|буфет|хоолны\s+танхим)(?:\s+нь)?\s+(?:хаана|хэдэн\s+давхарт|хэддүгээр\s+давхарт)(?:\s+(?:байдаг|байрладаг|байна))?', CANTEEN_QUESTION),
    ((CANTEEN,), r'(?:хэдэн|хэддүгээр)\s+давхарт(?:\s+(?:байдаг|байна))?|хаана(?:\s+(?:байдаг|байна))?', CANTEEN_QUESTION),
    (None, r'(?:үдийн\s+)?цайны\s+(?:цаг|завсарлага)(?:\s+нь)?\s+(?:хэзээ|хэдэн\s+цагт|хэдээс|хэдэд)(?:\s+(?:эхл|дуус|бол)\w*)?', 'Үдийн цайны цаг хэзээ вэ?'),
    (None, r'(?:өвлийн\s+|зуны\s+|улирлын\s+)?амралт(?:\s+нь)?\s+(?:хэзээ|хэдний\s+өдөр|хэдэнд)(?:\s+(?:эхл|бол|ав|дуус|тар)\w*)?', 'Улирал хэзээ дуусах вэ?'),
    (None, r'(?:англи|япон|гадаад)\s+хэлний\s+(?:кабинет|өрөө|танхим)(?:\s+нь)?\s+(?:хаана|хэдэн\s+давхарт|хэд)(?:\s+(?:байдаг|байна|байрладаг))?', 'Хэлний кабинет хаана байдаг вэ?'),
))
FEE_WORDS = frozenset('''нь нөгөө энэ тэр мэргэжилд мэргэжлийн мэргэжлээс коллежийн сургуулийн сургалтын инженерийн ангид ангийн жилийн жилд нэг хэд хэдэн
 төгрөг вэ бэ уу үү юу адил ижил ялгаатай өөр байдаг харин тэгвэл за юм бол хэдийг төлөх төлдөг'''.split())
UNCLEAR = frozenset(('цаг', 'үнэ', 'хаана', 'хэзээ', 'хэн', 'хэд', 'яаж', 'яагаад', 'юу', 'ямар', 'өөр', 'тэгээд', 'дараа нь', 'аль нь',
                     'яах вэ', 'юу вэ', 'гэж юу', 'гэж юу вэ', 'үнэ нь', 'цаг нь', 'хэдэн цагт', 'хэд вэ', 'хаана вэ', 'хэзээ вэ', 'хэн бэ',
                     'нөгөө нь', 'эхнийх нь', 'хэдэн хувь', 'тодорхойлолт', 'шалгалт', 'багш хаана байдаг вэ', 'багш хаана вэ',
                     'багш хаана байна'))
CLASS_CODE = re.compile(r'(?<![\w-])([а-яөү]{2})\s?-?\s?([1-9])(?![\w-])')

WHICH_CLASS = re.compile(r'([1-5])\s*-?\s*(?:р|дугаар|дүгээр)\s+курс(?:ийнхэн|ийнхан|ынхан|ийн|ын|т)?(?:\s+(?:оюутн|сурагч)\w*)?'
                         r'(?:\s+(?:өнөөдөр|маргааш|нөгөөдөр|одоо|(?:даваа|мягмар|лхагва|пүрэв|баасан)(?:\s+гар(?:а|и)г)?(?:т|ийн)?))?'
                         r'(?:\s+(?:ямар|хэдэн\s+цагт|хэдээс|хэдэд|хаана))?\s+(?:хичээл(?:тэй|лэдэг|ийн\s+хуваарь)?|хуваарь)(?:\s+(?:ордог|орох|байгаа|ямар|хаана))?' + END)


def _plain(text):
    return ' '.join(re.sub(r'[?？!.;:…«»"“”()]+', ' ', text or '').casefold().split())


def topic_of(text, before=None):
    """The subject a message is about; without words of its own, the one before."""
    plain = _plain(text)
    own = next((name for name, pattern in TOPICS if pattern.search(plain)), None)
    # «төлбөр нь хэд вэ» in a talk about admission or a dormitory asks about that; the subject stays.
    if before == CLUB and own == ADMISSION and re.fullmatch(r'(?:яаж|хэрхэн|хаана)\s+(?:элсэх|орох|бүртгүүлэх)' + END, plain):
        return before
    return before if own is None or (own == FEE and before not in (None, OLYMPIAD, CANTEEN)) else own


def other_subject(text, before, answer):
    """Whether a message names a subject of its own that the answer found together with the question before never speaks of:
    «дотуур байр» shares only the word «байр» with «I байр 50%» (12/25)."""
    own = topic_of(text)
    if own not in (OLYMPIAD, SCHOLARSHIP, CLUB, CANTEEN, DORMITORY, PAPER) or own == topic_of(before):
        return False
    return not dict(TOPICS)[own].search((answer or '').casefold())


_POINTS_BACK = re.compile(r'(?<!\w)(?:нь|тэнд|тэндээс|тэндхийн|түүн\w*|тэдн?\w*|тэдгээр\w*|үүн\w*|тэр|энэ|нөгөө\w*)(?!\w)')
# What the thing before has of its own: a teacher's e-mail, a scholarship's documents, a programme's length.
_ITS_ADDRESS = re.compile(r'(?<!\w)(?:утас|утсан|и-?мэйл|имейл|мэйл|хаяг|өрөө|тоот|давхар|цаг|хуваарь|эрхлэгч|уулз|холбоо\s+бар|холбогд)\w*')
_ITS_CONDITIONS = re.compile(r'(?<!\w)(?:бичиг|баримт|материал|шаардлага|хугацаа|гэрээ|сонголт|хөнгөлөлт|тэнц|бүрдүүл|бүртг|элс|орж|орох|авдаг|авах|үнэгүй|хэнд)\w*')
_ITS_STUDY = re.compile(r'(?<!\w)(?:жил|төгс|ажил|сур|үздэг|үзэх|хичээл|лаборатор|онцлог|орчин|диплом|зэрэг|боловсрол|боломж|цалин|дадлага|кредит)\w*')
_THE_SCHOOLS = re.compile(r'(?<!\w)(?:танай|танайд|манай|сургуул|коллеж|шмтк)\w*')
_PROGRAMME = re.compile(r'(?<!\w)' + _NAME)


def stands_alone(text, before=None, previous=None):
    """Whether a message that names a stored answer of its own is asked as typed, not with the thing before it (12/26):
    «Ямар ямар мэргэжлээр сургадаг вэ?» after the fee was read as «Сургалтын төлбөр ямар ямар мэргэжлээр …» and got the fee
    again; 54 of the 94 stored wordings joined this way lost their answer. What the thing before may have of its own stays
    with it: «имэйл хаяг» after a teacher, «ямар бичиг баримт» after a scholarship, «төгсөөд хаана ажиллах вэ» after a
    programme. ``before``: the subject of the talk; ``previous``: the question just before."""
    plain = _plain(text)
    if _THE_SCHOOLS.search(plain):
        return True
    if _POINTS_BACK.search(re.sub(r'^\S+\s+\S+\s+нь(?!\w)', '', plain)) or _ITS_ADDRESS.search(plain):
        return False            # «сургалтын онцлог нь юу вэ» names its thing before «нь»; «онцлог нь юу вэ» does not
    if before in (OLYMPIAD, SCHOLARSHIP, CLUB, DORMITORY, PAPER, STUDY) and topic_of(text) in (None, FEE, before) and _ITS_CONDITIONS.search(plain):
        return False
    return not (_PROGRAMME.search(_plain(previous)) and not _PROGRAMME.search(plain)
                and _ITS_STUDY.search(plain) and not re.search(r'(?<!\w)мэргэж', plain))


def whole_question(text, topic=None, previous=None):
    """The full question a short or everyday message means, or None. ``topic``: what the talk was about before it;
    ``previous``: the question just before."""
    plain = _plain(text)
    if topic == ADMISSION and previous and topic_of(previous) == FEE and re.fullmatch(_THEN + '(?:' + WHOM + ')' + END, plain):
        topic = FEE         # admission, then «хувааж төлж болох уу» · «хэнтэй уулзах вэ»: the office of the fee, not of admission
    if not plain or len(plain) > 120:
        return None
    plain = re.sub(r'^(?:(?:аан|ааан|өө+|у{2,}|пөөх|вау|ёо|хм+|яахав|яах\s*вэ)\s+)+(?=\S+\s+\S|үн|өндөр)', '', plain)
    if previous and 'шинэ монгол' in previous.casefold() and re.fullmatch(
            _THEN + r'(?:(?:ижил|адил(?:хан)?)\s+хөтөлбөртэй|хөтөлбөр(?:\s+нь)?\s+(?:ижил(?:хэн)?|адил(?:хан)?))(?:\s+(?:байдаг|байна))?' + END, plain):
        return 'Шинэ Монгол сургуультай ижил хөтөлбөртэй юу?'       # «юугаараа ялгаатай вэ» → «Ижил хөтөлбөртэй юу»
    words = plain.replace(',', ' ').split()
    if (any(word.startswith('төлбөр') for word in words) and topic not in (STUDY, PAPER, DORMITORY, CLUB, LIBRARY)
            and all(word in FEE_WORDS or word.startswith('төлбөр') for word in words)
            and (len(words) > 1 or topic) and not {'төлөх', 'төлдөг'} & set(words)):
        # Someone about to apply pays two things: the registration first, then the year's fee.
        return FEE_QUESTION + ' Бүртгэлийн хураамж хэд вэ?' if topic == ADMISSION else FEE_QUESTION
    if topic == FEE and re.fullmatch(_THEN + r'(?:инженерийн|\w+\s+инженерийн|\w+)\s+анги(?:д|ийн)' + END, plain):
        return FEE_QUESTION
    for topics, pattern, question in WHOLE:
        if (topics is None or topic in topics) and pattern.fullmatch(plain):
            if question.startswith('Монбүшёо') and previous and re.search(r'саку|кисо|никкен|nikken|лайсэнс|jenesys|женесис|дадлаг', previous.casefold()):
                break                   # how many went is known of Monbusho; the talk is about another programme
            return question
    subject = SUBJECT_TEACHER.fullmatch(plain)
    if subject:
        return next(name for stem, name in _TAUGHT if re.fullmatch(stem, subject.group('subject'))) + ' багш нар хэн бэ?'
    week = WEEK_OF.fullmatch(plain)
    if week and week.group(1).upper() in _CLASS_OF.values():
        return f'{week.group(1).upper()}-{week.group(2)} ангийн хуваарь ямар вэ?'
    year = YEAR_LESSONS.fullmatch(plain)
    if year:
        named = year.group('name') or next((one.group(1) for one in re.finditer(r'(?<!\w)' + _NAME, _plain(previous))), None)
        if named:
            return f'{_CLASS_OF[_stem(named)]}-{year.group("year")} ангийн хуваарь ямар вэ?'
    code = re.fullmatch(r'(?:(?:за|манай|хүү|охин|маань|нь)\s+)*(ку|ми|хи|ци|би)(?:-?([1-5])(?:\s+анги\w*)?|\s*-?\s*([1-5])\s*-?\s*р\s+курс\w*)(?:\s+(?:юм|байгаа|байна|шүү|дээ|сурдаг))*' + END, plain)
    if code and previous and re.search(r'анг\w*\s+багш', previous.casefold()):      # «ангийн багштай нь холбогдмоор байна» · «КУ 1-р курс юм»
        return f'{code.group(1).upper()}-{code.group(2) or code.group(3)} ангийн багш хэн бэ?'
    if previous and re.search(r'бүртг', previous.casefold()) and re.fullmatch(_THEN + r'(?:хэзээ|хэзээнээс|хэдийд|хэдийнээс|хэдэн\s+сард)(?:\s+(?:эхл\w*|хүртэл|дуус\w*))?' + END, plain):
        return 'Элсэлтийн бүртгэл хэзээ эхлэх вэ?'
    if previous and re.search(r'хичээл\w*\s+(?:нь\s+)?(?:хэдэд|хэдээс|хэдэн\s+цаг|хэзээ)|хэдэн\s+цаг\w*\s+хичээл', previous.casefold()) and re.fullmatch(
            _THEN + r'(?:хэд(?:эн\s+цаг)?\s+хүртэл|(?:хэдэд|хэдэн\s+цагт)\s+(?:тар|дуус)\w+)' + END, plain):
        return 'Хичээл хэдэн цагт тардаг вэ?'
    if previous and re.search(r'байгуулагд|үүсгэн\s+байгуул', previous.casefold()) and re.fullmatch(
            _THEN + r'(?:одоо\s+|сургууль\s+|танай\s+)*хэдэн\s+(?:настай|жил\s+болсон|жилийн\s+(?:настай|түүхтэй))(?:\s+(?:гэсэн|үг|болж|байгаа|болсон))*' + END, plain):
        return 'Сургууль хэдэн жилийн түүхтэй вэ?'
    if previous and re.search(r'хэдэн\s+(?:оюутан|хүүхэд)|олон\s+оюутан', previous.casefold()) and re.fullmatch(
            r'(?:\S+\s+){0,2}?(?:харьцуул\w*\s+|бодвол\s+)?аль\s+(?:нь|мэргэжил|тэнхим)\w*\s+(?:илүү\s+|хамгийн\s+)?(?:олон|их|цөөн)(?:\s+(?:оюутантай|хүүхэдтэй|хүнтэй))?' + END, plain):
        return 'Тэнхимүүд хэдэн оюутантай вэ?'
    if previous and 'япон' in previous.casefold():
        if re.fullmatch(_THEN + r'(?:яаж|хэрхэн)(?:\s+(?:явах|явдаг|орох))?' + END, plain):
            return 'Японд дэвшин суралцахад ямар шаардлага тавьдаг вэ?'
        if re.fullmatch(_THEN + r'(?:(?:9\s*-?\s*(?:р\s+)?анги(?:а|ийг)?\s+төгс\w+\s+(?:хүн\s+|хүүхэд\s+)?)?шууд\s+(?:яв|оч)\w+(?:\s+(?:болох|болдог))?|(?:хэддүгээр|аль|хэдэн)\s+курс\w*(?:\s+яв\w+)?)' + END, plain):
            return 'Япон руу хэддүгээр курсээс явдаг вэ?'
        if re.fullmatch(_THEN + r'(?:(?:явах|явахад|сурах|сурахад)\s+)?(?:мөнгө|төлбөр|зардал)(?:\s+нь)?\s+(?:хэд|хэдэн\s+\S+)(?:\s+(?:вэ|орчим|болох|явахад|сурахад|төлөх))*|(?:хэд|хэдэн\s+\S+)\s+төлж\s+(?:явах|явдаг|сурах|сурдаг)' + END, plain):
            return 'Японы их сургуульд дэвшин суралцах төлбөр хэд вэ?'
    if previous and re.search(r'япон\w*\s+(?:\S+\s+){0,3}?(?:яв|ажил|дадлаг|дэвш|сургуул)', previous.casefold()) and re.fullmatch(
            _THEN + r'(?:япон\s+)?хэл(?:ийг)?(?:\s+нь)?\s+(?:заавал\s+)?(?:мэдэх|мэддэг|сурах|сурсан)(?:\s+(?:байх|ёстой|хэрэгтэй|шаардлагатай))*' + END, plain):
        return 'Япон явахад япон хэлний ямар түвшин хэрэгтэй вэ?'
    if previous and 'япон' in previous.casefold() and re.fullmatch(
            _THEN + r'(?:ямар|аль|хэддүгээр)\s+(?:анги|курс)\w*\s+(?:нь\s+)?(?:явж|явах|явдаг|явна)(?:\s+(?:болох|болдог|боломжтой))?' + END, plain):
        return 'Япон руу хэддүгээр курсээс явдаг вэ?'
    told = re.match(r'(?:(?:за|баярлалаа|нөгөө|миний|би)\s+)*(?:түрүүн(?:ий)?|сая|өмнө(?:\s+нь)?)\s+(?:асуусан|асуугаад|ярьсан)\s+(?=\S+\s+\S)', plain)
    if told and re.search(r'(?<!\w)(?:хэн|хаана|хэд|хэдэн|хэзээ|ямар|юу|яаж)(?!\w)', plain[told.end():]):
        return plain[told.end():told.end() + 1].upper() + plain[told.end() + 1:] + '?'       # «түрүүн асуусан барилгын тэнхимийн эрхлэгч нь хэн юм бэ»
    about = ABOUT_PROGRAMME.fullmatch(plain) or THAT_PROGRAMME.fullmatch(plain)
    if about:
        return next(question for stem, question in PROGRAMMES if _stem(about.group(1)) == stem)
    pair = DIFFERENCE.fullmatch(plain)
    if pair and _stem(pair.group(1)) != _stem(pair.group(2)):
        return ' '.join(question.rstrip('.') + '?' for name in pair.groups() for stem, question in PROGRAMMES if _stem(name) == stem)
    return None


def _stem(name):
    return 'компьютер' if name.startswith('комп') else name


class Gaps:
    """Matters no text of the school speaks of: an honest «not found» with the right office instead of a look-alike page."""
    # (what is asked, the subjects a bare wording needs, the office rule's own words, the words its facts would hold)
    ROWS = tuple((re.compile(pattern), topics, hint, evidence) for pattern, topics, hint, evidence in (
        (RETAKE, None, 'шалгалт', ('дахин шалгалт', 'нөхөн шалгалт', 'дахин суралц')),
        (r'хэзээнээс(?:\s+хойш)?\s+(?:\S+\s+){0,2}?(?:захирал|эрхлэгч|багш|менежер|дарга)\w*\s+(?:хийж|болсон|ажил)|хэдэн\s+жил\s+(?:захирал|эрхлэгч)\w*\s+(?:хийж|ажил)', None, 'захирал', ()),
        (r'(?:өөр|бусад)\s+(?:их\s+|дээд\s+)?сургуул\w*(?:\s+(?:руу|рүү|луу))?\s+шилж', None, 'анги солих', ('өөр сургуульд шилжих',)),
        (r'дунд(?:ын|\s+улирлын)?\s+шалгалт|явцын\s+шалгалт', None, 'шалгалт', ('явцын шалгалтын хуваарь',)),
        (r'(?<!\w)ном\w*\s+(?:ав|зээл)\w*\s+(?:(?:тулд|бол|гэвэл|гэхээр)\s+)?(?:юу|ямар\s+(?:бичиг|баримт|карт)\w*)\s+(?:хэрэгтэй|шаард\w+|авчрах)|номын\s+сангийн\s+(?:карт|гишүүн)', None,
         'номын сан', ('ном зээл', 'уншигчийн карт', 'номын сангийн карт')),
        (r'(?<!\w)(?:голч|gpa)', (SCHOLARSHIP,), 'тэтгэлэг', ()),
        (r'(?<!\w)ном\w*\s+(?:авах|зээлэх)\s+(?:журам|журм|дүрэм|дүрм|заавар)', None, 'номын сан', ('ном зээл',)),
        (r'(?:нэг|1)\s+(?:багц\s+цаг|кредит)\w*\s+(?:нь\s+)?(?:үнэ|хэд(?!\s*(?:эн)?\s+(?:цаг|минут))|хэдэн\s+төгрөг|ямар\s+үнэ)|кредит\w*\s+(?:үнэ|төлбөр)', None, 'төлбөр', ('кредитийн үнэ', 'нэг кредит')),
        (LEAVE, None, 'чөлөө авах', ('жилийн чөлөө', 'чөлөө авах', 'анги солих', 'сургуулиас гарах')),
        (r'(?<!\w)ном\w*\s+(?:хэд(?:эн)?|хэр)\s+(?:хоног|удаан|өдөр)|(?:хэд|хэдэн)\s+ном\s+(?:авч|зээл)|(?<!\w)ном\s+(?:буцаа|хоцр)', None,
         'номын сан', ('ном зээл', 'ном буцаа')),
        # A mark thought to be wrong, asked after one's own marks.
        (r'^(?:(?:тэгээд|хэрэв|тэр|дүн)\s+)*(?:дүн\w*\s+)?(?:буруу|алдаатай)(?:\s+(?:байвал|гарвал|гарсан|байсан|тавьсан|тавибал|бол|нь))+\s+(?:яа|хэнд|хаана)\w*', None,
         'дүн', ('дүнгийн гомдол', 'дүнтэй холбоотой гомдол')),
        # «тэнд байр олж өгдөг үү»: living quarters, in other words.
        (r'(?<!\w)байр(?:аар|ыг)?\s+(?:олж|гаргаж|түрээслэж|хангаж|хангадаг|өгдөг|олгодог)(?!\w)', None, 'дотуур байр', ('дотуур байранд',)),
        (r'^(?:номын\s+сан\s+)?(?:(?:тэгээд|хэрэв)\s+)?(?:хугацаа(?:наас)?(?:\s+нь)?\s+)?(?:хэтэр|хэтр|хоцор|хоцр)\w*(?:\s+(?:бол|яах|яана|торгууль\w*))*(?:\s+(?:вэ|бэ|уу|юу))?$', (LIBRARY,), 'номын сан', ('ном буцаа',)),
        (r'(?:хугацаандаа|цагт\s+нь|хугацаанд\s+нь)\s+төл(?:өхгүй|ж\s+чадахгүй|ж\s+чадаагүй|өөгүй)|төлбөр\w*\s+(?:хоцор|хоцр|хожимд)', None, 'төлбөр', ('төлбөр хоцор', 'хугацаандаа төлөөгүй')),
        (r'(?:жишиг|жишээ)\s+(?:даалгавар|тест|шалгалт)|даалгаврын\s+сан|(?:өмнөх|өнгөрсөн)\s+(?:жил|он)\w*\s+(?:даалгавар|тест)', None,
         'шалгалт', ('жишиг даалгавар', 'даалгаврын сан')),
        (r'^(?:тэр\s+|энэ\s+|үүнд\s+)?(?:төлбөртэй(?:\s+юу)?(?:\s+(?:тэр|энэ))?|төлбөр(?:\s+нь)?(?:\s+хэд)?|үнэ(?:\s+нь)?(?:\s+хэд)?)(?:\s+(?:вэ|бэ|юу))?$', (STUDY, PAPER), 'төлбөр', ()),
        (r'^(?:ямар\s+)?(?:бичиг(?:\s+баримт)?|материал)\s+(?:хэрэгтэй|бүрдүүлэх|өгөх)(?:\s+(?:вэ|бэ))?$', (STUDY,), 'чөлөө авах', ()),
        (r'^(?:би\s+|бид\s+|тэнд\s+|түүнд\s+)?(?:яаж|хэрхэн|хаана)\s+(?:элсэх|орох|бүртгүүлэх|нэгдэх)(?:\s+(?:вэ|бэ|уу|юм|түүнд|тэнд|тэр))*$', (CLUB,), 'клуб', ('клубт элсэх',)),
        (r'клуб\w*(?:\s+(?:нь|чинь|рүү|руу))?\s+(?:яаж|хэрхэн|хаана)\s+(?:элсэх|орох|бүртгүүлэх|нэгдэх)', None, 'клуб', ('клубт элсэх', 'клубт бүртгүүлэх')),
    ))
    TERM_EXAM = re.compile(r'(?:улирлын\s+)?(?:(?:математик|физик|хими|биологи|(?:англи|япон|монгол)\s+хэл)(?:ийн|ний|ын)\s+)?шалгалт(?:\s+нь)?\s+'
                           r'(?:хэзээ|хэдэнд|хаана|хэдний\s+өдөр)(?:\s+(?:болох|эхлэх|дуусах|авах|болдог))?' + END)
    # «дүн хэзээ гарах вэ», «унавал яах вэ» in a talk about lessons gave the entrance results (12/25).
    TERM_MARK = re.compile(r'(?:(?:улирлын|шалгалтын|миний)\s+)*(?:дүн(?:\s+нь)?\s+(?:хэзээ|хэдэнд)\s+(?:гарах|гардаг|гарна)|(?:шалгалтад\s+)?унавал\s+яа(?:х|даг))' + END)

    def __init__(self, texts=(), tables=None):
        joined = '\n'.join(text.casefold() for text in texts if isinstance(text, str))
        self.rows = [row for row in self.ROWS if not any(words in joined for words in row[3])]
        self.groups = sorted(one.group for one in tables.classes) if tables is not None else []
        self.vice_known = tables is not None and any('дэд захирал' in person.role.casefold() for person in tables.staff)
        self.tables = tables

    def find(self, text, topic=None):
        """dict(message, hint) when nothing in the school's data can answer this, else None."""
        plain = _plain(text)
        if not plain or len(plain) > 200:
            return None
        for pattern, topics, hint, _ in self.rows:
            if (topics is None or topic in topics) and pattern.search(plain):
                return dict(message='Энэ талаар мэдээлэл олдсонгүй.', hint=hint)
        if topic != ADMISSION and self.TERM_EXAM.fullmatch(plain):
            return dict(message='Улирлын шалгалтын хуваарь энд алга. Элсэлтийн шалгалтын тухай бол «Элсэлтийн шалгалт хэзээ болдог '
                                'вэ?» гэж асууна уу.', hint='шалгалт')
        if topic != ADMISSION and self.TERM_MARK.fullmatch(plain):
            return dict(message='Хичээлийн шалгалт, дүнгийн тухай мэдээлэл энд алга. Элсэлтийн шалгалтын тухай бол «Элсэлтийн шалгалтын '
                                'дүн хэзээ гарах вэ?» гэж асууна уу.', hint='шалгалт')
        if self.tables is None:
            return None
        if not self.vice_known and re.search(r'(?<!\w)дэд\s+захир(?:а)?л', plain):
            return dict(message='Ажилтны жагсаалтад «дэд захирал» гэсэн албан тушаал алга.', hint='')
        course = WHICH_CLASS.fullmatch(plain)
        if course:
            of = sorted(one.group for one in self.tables.classes if str(one.course) == course.group(1))
            if len(of) > 1:             # «1-р курс өнөөдөр хичээлтэй юу»: five classes, five timetables
                return dict(message=f'{course.group(1)}-р курс {len(of)} ангитай: ' + ', '.join(of) + '. Аль ангийг асууж байна вэ?',
                            hint='', reason='reception_which_class')
        code = CLASS_CODE.search(plain)
        if code and self.groups and (re.fullmatch(CLASS_CODE.pattern, plain) or re.search(r'(?<!\w)анги|хуваарь|хичээл', plain)):
            name = code.group(1).upper() + '-' + code.group(2)
            known = {group.split('-')[0] for group in self.groups}
            # Two letters and a digit that is no class: a near miss of a real code, not a word of the question. «анги нь
            # 4 жил», «би 9 анги төгссөн»: a space alone does not make a code, except the whole message or a real head
            # that is no everyday word (code review).
            joined = ' ' not in code.group() or len(plain) <= 5
            if name not in self.groups and (joined or code.group(1) != 'би') and (
                    code.group(1).upper() in known or joined and (re.search(r'(?<!\w)анги', plain) or len(plain) <= 5)):
                return dict(message=f'{name} гэсэн анги хуваарьт алга. Ангийн кодууд: ' + ', '.join(self._codes()) + '.', hint='анги')
        return None

    def _codes(self):
        letters = {}
        for group in self.groups:
            head, _, number = group.partition('-')
            letters.setdefault(head, []).append(number)
        return [f'{head}-{min(numbers)}…{head}-{max(numbers)}' if len(numbers) > 1 else f'{head}-{numbers[0]}'
                for head, numbers in letters.items()]


def about_term_exams(text, topic=None):
    """«дүн хэзээ гарах вэ» after a teacher's card is no question about that teacher (12/25)."""
    return topic != ADMISSION and any(one.fullmatch(_plain(text)) for one in (Gaps.TERM_EXAM, Gaps.TERM_MARK))


def somebody_else(text):
    """«үгүй, өөр хүн», «биш ээ өөр багш»: not the one just shown, and no name of the right one."""
    return re.fullmatch(r'(?:(?:үгүй|биш|буруу)(?:\s*ээ)?,?\s+)*(?:өөр|тэр\s+биш,?\s+өөр)\s+(?:хүн|багш|анги)(?:ийг|ний|ийн|аас|ийнх)?'
                        r'(?:\s+(?:асуу\w+|хэлсэн|гэсэн|байна|юм|шүү|дээ))*', _plain(text)) is not None


def unclear(text, talk=False):
    """A crumb with no subject before it («цаг», «дараа нь»): any page would fit it, so the visitor is asked to say more.
    ``talk``: whether something was talked about before; then only what no talk explains."""
    plain = _plain(text)
    if re.fullmatch(r'(?:үгүй\s+)?(?:тэр|энэ)\s+биш(?:\s+(?:ээ|шүү|шүү\s+дээ|дээ))?|\d{1,2}', plain):
        return True         # «4» was the fourth-years' greeting, «тэр биш» any page (12/25 review)
    return not talk and (plain in UNCLEAR or re.fullmatch(r'[1-5]\s*-?\s*(?:р|дугаар|дүгээр)\s+курс', plain) is not None)


def texts_of(database):
    """Every text a content or website database holds, for ``Gaps``."""
    connection = sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)
    try:
        found = []
        for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE '%fts%'").fetchall():
            columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")') if 'TEXT' in (row[2] or '').upper()]
            for column in columns:
                found += [row[0] for row in connection.execute(f'SELECT "{column}" FROM "{table}" WHERE length("{column}") > 20')]
        return found
    finally:
        connection.close()
