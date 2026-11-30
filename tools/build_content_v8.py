"""Content v8 (2026-11-30): four stored answers for topics the saved pages state but no stored answer covered.

The user, 11/30: prepare new answers from the website for topics without one. The saved pages were read section by
section against the 64 stored answers; most topics were already covered. Four were not:

- faq.campus.hub_center      — the 10th-floor open space and what it holds («Суралцахад төгс орчин» page);
- faq.student.clubs          — the clubs and activities the pages name (mechanical department, student council,
                               sports hall); the site has no full club list, the answer says which pages name them;
- faq.cs.partners            — the Computer Science department's partner organisations (department page);
- faq.career.internship_schedule — the year plan of the internship programme for 4th–5th year (career centre).

Every clause is copied word for word from the saved page and checked against it here. All records stay `draft`:
assistant-curated from saved official text, not approved by the school.

    .venv/Scripts/python.exe tools/build_content_v8.py data/content-draft-v7-20261125.json \
        data/content-draft-v8-20261130.json --website-db <active release>/data/CORE/database/website.db
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validate_content import validate_content  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_content_v4 import _flat, saved_texts  # noqa: E402
from build_content_v5 import SITE, _fact, _faq  # noqa: E402

NOTE = ('Assistant-curated FAQ (v8, 2026-11-30) from facts whose clauses are copied word for word from the saved '
        'official pages; not human gold or school staff approval; current validity unknown.')
ENVIRONMENT = 'nmct-environment-web-20261014'
CAREER = 'nmct-career-center-web-20261109'
CS = 'nmct-cs-web-20261007'
MECHANICAL = 'nmct-mechanical-web-20261125'
COUNCIL = 'nmct-student-council-web-20261125'
URLS = {ENVIRONMENT: 'https://nmct.edu.mn/about/environment', CAREER: 'https://nmct.edu.mn/career-center',
        CS: 'https://nmct.edu.mn/departments/computer-science', MECHANICAL: 'https://nmct.edu.mn/departments/mechanical',
        COUNCIL: 'https://nmct.edu.mn/student'}

HUB_ROOMS = ['Номын сан', 'Номын фонд', 'Эрдэм шинжилгээний танхим', 'Багаар ажиллах өрөө', 'Хурлын өрөө',
             'Уншлагын танхим', 'Карьер хөгжлийн төв', 'Сэтгэл зүйчийн өрөө', 'Техникийн өрөө']
CS_PARTNERS = ['Nasha Tech', 'Sakura Internet Co., Ltd.', 'Голомт банк', 'Легал дата ХХК', 'Интерактив ХХК',
               'IT Zone Mongolia']
SCHEDULE = ['4, 5-р курсийн оюутнуудад зориулсан бүтэн жилийн хуваарь', 'I–II сар', 'Бүртгэл, сонгон шалгаруулалт',
            'III–V сар', 'Өвлийн дадлага, JLPT/EJU шалгалт', 'VI–VIII сар', 'Зуны дадлага, танилцах хөтөлбөр',
            'IX–X сар', 'XI–XII сар', 'JLPT/EJU шалгалт, бэлтгэл']

FACTS = [
    _fact('campus.hub_center', 'nmct.campus', 'hub_center', ENVIRONMENT, 'Hub Center',
          ['Сургуулийн 10 давхарт байрлах 593.11 м² талбай бүхий open space орчин — оюутнууд бие даан суралцах, '
           'багаар ажиллах, хөгжих бүх боломжийг нэг дор.', *HUB_ROOMS],
          'Hub Center-ийн байршил, талбай, доторх өрөөнүүд; сайтын «Суралцахад төгс орчин» хуудас.'),
    _fact('student.clubs.mechanical', 'nmct.student', 'clubs_mechanical', MECHANICAL, 'Оюутны үйл ажиллагаа',
          ['Оюутнууд мэргэжлийн клуб, нэмэлт сургалт, өдөрлөг, уулзалт зэрэг үйл ажиллагаанд идэвхтэй оролцож байна.',
           'Үүнд Robocon клуб, номын өдөрлөг, Сэнпай–Коохай арга хэмжээ, ганцаарчилсан уулзалтууд багтана.',
           'Robocon чиглэлийн NewRobo клуб', 'CAD CAM нэмэлт сургалт',
           'Мэргэжлийн клубийн үйл ажиллагаанд 13 оюутан хамрагдаж байна.'],
          'Механик инженерийн тэнхимийн хуудсанд нэрлэсэн клуб, үйл ажиллагаа.'),
    _fact('student.clubs.council', 'nmct.student', 'clubs_council', COUNCIL, 'Оюутны Зөвлөл',
          ['Оюутны зөвлөл нь оюутнуудын эрх ашгийг төлөөлөн хамгаалж, клуб дугуйлангийн үйл ажиллагааг идэвхтэй '
           'явуулан, суралцах арга барил, манлайлах чадавхыг хөгжүүлж ажилладаг.'],
          'Клуб, дугуйлангийн үйл ажиллагааг оюутны зөвлөл явуулдаг; сайтын «Оюутны Зөвлөл» хуудас.'),
    _fact('student.clubs.sports', 'nmct.student', 'clubs_sports', ENVIRONMENT, 'Биеийн тамирын заал',
          ['Шинэ Монгол ЕБС-ийн дундын ашиглалтын 2 спорт заал (644.7 м²) болон 360 м² бүжгийн танхимд биеийн '
           'тамирын хичээл, дугуйлан секц, тэмцээн зохион байгуулдаг.'],
          'Спорт заалд дугуйлан секц хичээллэдэг; сайтын «Суралцахад төгс орчин» хуудас.'),
    _fact('cs.partners', 'nmct.cs', 'partners', CS, 'Хамтын ажиллагаатай байгууллагууд',
          [*CS_PARTNERS,
           'Компьютерын ухааны тэнхим нь тус компанитай 2024 оны 3-р сараас эхлэн хамтын ажиллагааны суурийг тавьж, '
           'онлайн сургалт, оюутны дадлага, мөн оюутны уралдаан тэмцээнд ашиглах үүлэн серверийн дэмжлэг зэрэг олон '
           'чиглэлээр хамтран ажиллаж байна.',
           'Мөн 2025 оны зуны улиралд КУ-5 ангийн 3 оюутан Сакура Интернэт компанид богино хугацааны үйлдвэрлэлийн '
           'дадлага амжилттай хийсэн.'],
          'Компьютерын ухааны тэнхимийн хамтрагч байгууллагууд; тэнхимийн хуудас.'),
    _fact('career.internship_schedule', 'nmct.career', 'internship_schedule', CAREER, 'Дадлага хөтөлбөрийн процесс',
          SCHEDULE, 'Дадлагын хөтөлбөрийн жилийн хуваарь; Карьер хөгжлийн төвийн хуудас.'),
]

FAQS = [
    _faq('faq.campus.hub_center', 'Hub Center гэж юу вэ?',
         ['Hub Center хаана байдаг вэ?', 'Сургуулийн 10-р давхарт юу байдаг вэ?', 'Оюутнууд бие даан хаана суралцах вэ?'],
         'Hub Center нь сургуулийн 10 давхарт байрлах 593.11 м² талбай бүхий open space орчин — оюутнууд бие даан '
         'суралцах, багаар ажиллах, хөгжих бүх боломжийг нэг дор.\n'
         'Дотор нь: ' + ', '.join(HUB_ROOMS) + '.\n' + SITE.format(page='Суралцахад төгс орчин'),
         ['campus.hub_center'], 'Hub Center-ийн байршил, талбай, доторх өрөөнүүд.'),
    _faq('faq.student.clubs', 'Ямар клуб, дугуйлан байдаг вэ?',
         ['Сургуульд клуб байдаг уу?', 'Дугуйлан хичээллэдэг үү?', 'Робот клуб байдаг уу?'],
         'Сайтын хуудсуудад нэрлэсэн клуб, дугуйлан:\n'
         '• Оюутны зөвлөл нь оюутнуудын эрх ашгийг төлөөлөн хамгаалж, клуб дугуйлангийн үйл ажиллагааг идэвхтэй '
         'явуулан, суралцах арга барил, манлайлах чадавхыг хөгжүүлж ажилладаг.\n'
         '• Механик инженерийн тэнхим: Robocon чиглэлийн NewRobo клуб, CAD CAM нэмэлт сургалт. Мэргэжлийн клубийн '
         'үйл ажиллагаанд 13 оюутан хамрагдаж байна.\n'
         '• Спорт заал: 2 спорт заал (644.7 м²) болон 360 м² бүжгийн танхимд биеийн тамирын хичээл, дугуйлан секц, '
         'тэмцээн зохион байгуулдаг.\n'
         'Бусад клуб, дугуйлангийн талаар оюутны зөвлөл, Оюутны албанаас лавлана уу.\n'
         '(Эх сурвалж: сургуулийн сайтын «Оюутны Зөвлөл», «Механик инженерийн тэнхим», «Суралцахад төгс орчин» хуудас.)',
         ['student.clubs.council', 'student.clubs.mechanical', 'student.clubs.sports'],
         'Сайтад нэрлэсэн клуб, дугуйлан; бүх клубын жагсаалт сайтад алга.'),
    _faq('faq.cs.partners', 'Компьютерын ухааны тэнхим ямар байгууллагуудтай хамтран ажилладаг вэ?',
         ['Компьютерын ухааны тэнхимийн хамтрагч компаниуд аль вэ?', 'Компьютерын ухааны оюутнууд хаана дадлага хийдэг вэ?'],
         'Компьютерын ухааны тэнхимийн хамтын ажиллагаатай байгууллагууд: ' + ', '.join(CS_PARTNERS) + '.\n'
         '• Sakura Internet: тэнхим тус компанитай 2024 оны 3-р сараас эхлэн хамтын ажиллагааны суурийг тавьж, онлайн '
         'сургалт, оюутны дадлага, мөн оюутны уралдаан тэмцээнд ашиглах үүлэн серверийн дэмжлэг зэрэг олон чиглэлээр '
         'хамтран ажиллаж байна. 2025 оны зуны улиралд КУ-5 ангийн 3 оюутан Сакура Интернэт компанид богино '
         'хугацааны үйлдвэрлэлийн дадлага амжилттай хийсэн.\n' + SITE.format(page='Компьютерын ухааны тэнхим'),
         ['cs.partners'], 'Компьютерын ухааны тэнхимийн хамтрагч байгууллагууд.'),
    _faq('faq.career.internship_schedule', 'Дадлагын хөтөлбөр ямар хуваарьтай вэ?',
         ['Дадлагад хэзээ бүртгүүлэх вэ?', 'Өвлийн болон зуны дадлага хэдэн сард болдог вэ?'],
         'Дадлагын хөтөлбөр — 4, 5-р курсийн оюутнуудад зориулсан бүтэн жилийн хуваарь:\n'
         '• I–II сар: Бүртгэл, сонгон шалгаруулалт\n'
         '• III–V сар: Өвлийн дадлага, JLPT/EJU шалгалт\n'
         '• VI–VIII сар: Зуны дадлага, танилцах хөтөлбөр\n'
         '• IX–X сар: Бүртгэл, сонгон шалгаруулалт\n'
         '• XI–XII сар: JLPT/EJU шалгалт, бэлтгэл\n' + SITE.format(page='Карьер хөгжлийн төв'),
         ['career.internship_schedule'], 'Дадлагын хөтөлбөрийн жилийн хуваарь.'),
]


def main(argv=None):
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('--website-db', type=Path, required=True)
    args = parser.parse_args(argv)
    content = json.loads(args.source.read_text(encoding='utf-8'))
    versions = {}
    for source in content['sources']:        # the newest stored version of each source
        versions[source['document_id']] = max(source['version'], versions.get(source['document_id'], 0))
    unknown = [document for document in URLS if document not in versions]
    if unknown:
        raise SystemExit('Unknown sources: ' + ', '.join(unknown))
    saved = saved_texts(args.website_db, URLS.values())
    problems = []
    for fact in FACTS:
        ref = fact['source_refs'][0]
        ref['version'] = versions[ref['document_id']]
        fact['notes'] = 'Exact published clause(s) copied from the saved page (v8 build checks them).'
        page = saved.get(URLS[ref['document_id']], '')
        problems += [f"{fact['fact_id']}: not in the saved text of {URLS[ref['document_id']]}: {clause}"
                     for clause in fact['value']['published_clauses'] if _flat(clause) not in page]
    if problems:
        raise SystemExit('Clauses not found word for word:\n' + '\n'.join(problems))
    known = {fact['fact_id'] for fact in content['facts']} | {faq['faq_id'] for faq in content['faqs']}
    duplicates = [item for item in [fact['fact_id'] for fact in FACTS] + [faq['faq_id'] for faq in FAQS] if item in known]
    if duplicates:
        raise SystemExit('Already present: ' + ', '.join(duplicates))
    content['facts'].extend(FACTS)
    facts = {fact['fact_id']: fact for fact in content['facts']}
    missing = [fact_id for faq in FAQS for fact_id in faq['fact_ids'] if fact_id not in facts]
    if missing:
        raise SystemExit('Unknown facts: ' + ', '.join(missing))
    for faq in FAQS:
        faq['notes'] = NOTE
        refs = {}
        for fact_id in faq['fact_ids']:
            for ref in facts[fact_id]['source_refs']:
                refs[(ref['document_id'], ref['version'], ref['locator'])] = dict(ref)
        faq['source_refs'] = list(refs.values())
    content['faqs'].extend(FAQS)
    errors = validate_content(content)
    if errors:
        raise SystemExit('Invalid content:\n' + '\n'.join(errors))
    args.target.write_text(json.dumps(content, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{args.target}: +{len(FACTS)} facts, +{len(FAQS)} FAQs; every new clause found word for word; validation OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
