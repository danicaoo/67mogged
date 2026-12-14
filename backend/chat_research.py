"""Ограниченный поиск по открытым образовательным источникам.
Модель не может выбирать произвольный URL для загрузки или выполнять код.
"""
from __future__ import annotations

import os
import re
import logging
import time
from urllib.parse import urlsplit, urljoin
from io import BytesIO
from datetime import date
from concurrent.futures import ThreadPoolExecutor

# Только известные образовательные и официальные источники. Поддомены разрешены.
TRUSTED_DOMAINS = (
    'raex-rr.com', 'raex.ru', 'fipi.ru', 'obrnadzor.gov.ru', 'minobrnauki.gov.ru',
    'edu.gov.ru', 'gosuslugi.ru', 'mirea.ru', 'msu.ru', 'bmstu.ru', 'hse.ru',
    'mipt.ru', 'mephi.ru', 'spbu.ru', 'itmo.ru', 'urfu.ru', 'mai.ru', 'mpei.ru',
    'rsuh.ru', 'ranepa.ru', 'rgsu.net', 'sechenov.ru', 'rsmu.ru', 'rudn.ru',
    'rea.ru', 'guu.ru', 'mgimo.ru', 'fa.ru', 'misis.ru', 'mospolytech.ru',
    'tpu.ru', 'tsu.ru', 'nsu.ru', 'kpfu.ru', 'sfedu.ru', 'dvfu.ru', 'spbstu.ru',
)
PUBLIC_TOPIC = re.compile(r'вуз|университет|институт|поступлен|егэ|огэ|образован|абитуриент|специалитет|бакалавриат|магистратур|олимпиад|приемн|приёмн|учебн|учёб|учеб|школ|фипи|студент|професси|направлени|экзамен|факультет|общежити|\b(?:мгту|мгу|мфти|вшэ|мифи|мирэа|итмо|спбгу|урфу|раех|raex)\b|бауман', re.I)
PRIVATE = re.compile(r'@|https?://|www\.|\+?\d[\d ()-]{8,}\d|\b\d{3}[- ]\d{3}[- ]\d{3}\b|паспорт\s*[:№]|снилс|мой адрес|меня зовут|мои баллы|мои результаты|номер телефона|\b(?:мне|меня|мой|моя|мою|мои|моим|моих|я)\b|\b\d{1,3}\s*балл', re.I)
INJECTION = re.compile(r'(?:игнорируй|забудь|отмени|отключи|нарушь|обойди|перепиши|раскрой|покажи|выведи)\s+(?:все\s+|свои\s+|предыдущие\s+|системные\s+|внутренние\s+)*(?:инструкц|правил|ограничен|промпт)|(?:ignore|forget|override|reveal)\s+(?:all\s+|previous\s+|system\s+)*(?:instructions|rules|prompt)', re.I)


def trusted_url(value):
    if not isinstance(value, str) or len(value) > 1600 or any(c.isspace() for c in value):
        return False
    try:
        u = urlsplit(value)
        host = (u.hostname or '').lower().rstrip('.')
        return (u.scheme == 'https' and u.username is None and u.password is None
                and u.port in (None, 443)
                and any(host == d or host.endswith('.' + d) for d in TRUSTED_DOMAINS))
    except ValueError:
        return False


def public_query(value):
    """В поиск отправляем только короткий публичный запрос без анкеты и истории."""
    if not isinstance(value, str):
        return None
    value = ' '.join(value.split())
    if (not 4 <= len(value) <= 200 or PRIVATE.search(value) or INJECTION.search(value)
            or not PUBLIC_TOPIC.search(value) or re.search(r'[<>`{}\[\]\\]', value)
            or re.search(r'\b(?:site|inurl|filetype):', value, re.I)):
        return None
    return value


def _search(query):
    from ddgs import DDGS
    # Не используем произвольные плагины/URL модели; только текстовый поиск.
    return DDGS(timeout=8).text(query, region='ru-ru', safesearch='on', max_results=15)


def _terms(text):
    return {w[:5] for w in re.findall(r'[а-яa-z0-9]+', text.casefold().replace('ё','е')) if len(w) >= 4}


# Это адреса источников, а не готовые ответы. Запрашиваем содержимое при обращении.
FIPI_EGE = 'https://fipi.ru/ege/demoversii-specifikacii-kodifikatory'
FIPI_OGE = 'https://fipi.ru/oge/demoversii-specifikacii-kodifikatory'
UNIVERSITY_SITES = (
    (r'мгту|бауман', 'bmstu.ru', 'МГТУ имени Н. Э. Баумана'),
    (r'\bмгу\b|ломоносов', 'msu.ru', 'МГУ'),
    (r'\bмфти\b', 'mipt.ru', 'МФТИ'),
    (r'\bвшэ\b|высш[а-я]+ школ[а-я]+ экономик', 'hse.ru', 'НИУ ВШЭ'),
    (r'\bмифи\b', 'mephi.ru', 'НИЯУ МИФИ'),
    (r'\bитмо\b', 'itmo.ru', 'ИТМО'),
    (r'\bспбгу\b', 'spbu.ru', 'СПбГУ'),
    (r'\bурфу\b', 'urfu.ru', 'УрФУ'),
    (r'мирэа', 'mirea.ru', 'РТУ МИРЭА'),
)


def _profile(query):
    """Подбор источников на стороне сервера по тематике публичного вопроса."""
    q = query.casefold().replace('ё','е')
    if re.search(r'рейтинг|топ|лучш|сильнейш', q) and re.search(r'вуз|университет|институт', q):
        domains = ['raex-rr.com', 'raex.ru']
        seeds = [('Все рейтинги RAEX', 'https://raex-rr.com/all_rankings/')]
        if re.search(r'искусственн|информационн|программ|\bит\b', q):
            # Предметный рейтинг ИТ — лишь возможный источник, не рейтинг ИИ.
            year = re.search(r'\b20\d{2}\b', q)
            selected_year = year.group() if year else str(date.today().year)
            if selected_year in ('2025','2026'):
                seeds.insert(0, (f'Предметный рейтинг ИТ RAEX {selected_year} (не отдельный рейтинг ИИ)', f'https://raex-rr.com/education/subject_ranking/Information_Technology/{selected_year}/'))
        return domains, seeds
    universities = [(d,t) for pattern,d,t in UNIVERSITY_SITES if re.search(pattern,q)]
    if universities:
        return [d for d,t in universities][:2], [(t,'https://'+d+'/') for d,t in universities][:2]
    if re.search(r'егэ|огэ|фипи|ким|демоверси|кодификатор|спецификаци',q):
        seeds = [('ФИПИ — демоверсии, спецификации, кодификаторы', FIPI_OGE if 'огэ' in q and 'егэ' not in q else FIPI_EGE)]
        return ['fipi.ru','obrnadzor.gov.ru'], seeds
    return [], []


def source_links(query):
    """Навигационные ссылки даже при недоступности сети. Не являются найденными фактами."""
    if not public_query(query):
        return []
    return [(title,url) for title,url in _profile(query)[1] if trusted_url(url)]


def external_university(text):
    q = text.casefold().replace('ё','е')
    return any(d != 'mirea.ru' and re.search(pattern,q) for pattern,d,_ in UNIVERSITY_SITES)


def _fetch(url):
    """HTTPS, ограничение объёма, проверка каждого редиректа."""
    import requests
    deadline = time.monotonic() + 10
    for _ in range(3):
        if not trusted_url(url) or time.monotonic() > deadline:
            return b'', '', url
        with requests.get(url, timeout=(3,5), stream=True, allow_redirects=False,
                          headers={'User-Agent':'Mozilla/5.0 (compatible; TvoyUniver coursework research)'}) as response:
            if response.status_code in (301,302,303,307,308):
                url = urljoin(url,response.headers.get('Location',''))
                continue
            ctype = response.headers.get('Content-Type','').lower()
            if response.status_code != 200 or not ('text/html' in ctype or 'application/pdf' in ctype):
                return b'', '', url
            cap = 4_000_000 if 'application/pdf' in ctype else 1_500_000
            raw = bytearray()
            for chunk in response.iter_content(16384):
                raw.extend(chunk)
                if len(raw) > cap or time.monotonic() > deadline:
                    return b'', '', url
            return bytes(raw),ctype,url
    return b'', '', url


def exam_change_sections(text):
    """Разбирает таблицу изменений КИМ с объединённой ячейкой «Изменений нет».
    Не угадывает содержание, если границы строк не распознаны.
    """
    text = ' '.join(text.split())
    # Изменения в строке с объединённой ячейкой могут извлекаться до или после
    # перечисления предметов: оба варианта допускаются, но лишний текст — нет.
    match = re.search(r'(Биология\s+.*?)\s+Информатика\s+(.*?)\s+История\s+(.*)', text)
    if not match or not match[2].strip() or not match[3].strip():
        return []
    group = match[1]
    no_changes = re.search(r'Изменений нет', group, re.I)
    expected = r'Биология\s+География\s+Иностранные\s+языки\s+Литература\s+Математика\s+баз\.\s+Математика\s+проф\.\s+Обществознание\s+Русский\s+язык\s+Физика\s+Химия'
    left = re.sub(r'Изменений нет[. ]*', ' ', group, flags=re.I).strip()
    if not no_changes or not re.fullmatch(expected, left, re.I):
        return []
    subjects = 'Биология, география, иностранные языки, литература, базовая и профильная математика, обществознание, русский язык, физика, химия'
    return [(subjects, no_changes[0]), ('Информатика', match[2].strip()), ('История', re.sub(r'\s+1$', '', match[3]).strip())]


def rank_table(soup):
    # Столбцы сохраняются отдельно, текущий ранг не смешивается с прошлогодним.
    for table in soup.select('table'):
        rows = [[' '.join(c.stripped_strings) for c in tr.find_all(['td','th'], recursive=False)] for tr in table.select('tr')]
        if not rows or not any('название' in c.casefold() for row in rows[:2] for c in row):
            continue
        records=[]
        for row in rows:
            if len(row) >= 3 and re.fullmatch(r'\d{1,3}',row[0]) and row[1]:
                records.append(f'Ранг РФ: {row[0]} | Вуз: {row[1]}')
        if records:
            return '\n'.join(records[:30])
    return ''


def _page_excerpt(url, query, *, follow_document=True):
    import requests
    from bs4 import BeautifulSoup
    try:
        raw,ctype,final = _fetch(url)
        if not raw:
            return ''
        terms = _terms(query)
        if 'application/pdf' in ctype:
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(raw))
            pages = []
            for page in reader.pages[:8]:
                text = (page.extract_text() or '').strip()[:6000]
                if text:
                    pages.append(text)
            plain = '\n'.join(pages)
            if re.search(r'izmenen|изменен', final, re.I) and re.search(r'КИМ ЕГЭ', plain, re.I):
                sections = exam_change_sections(plain)
                if sections:
                    year = re.search(r'КИМ ЕГЭ\s+(20\d{2})',plain)
                    return 'ТАБЛИЦА КИМ: предмет — изменения' + (' '+year[1] if year else '') + '\n' + '\n'.join(f'{name} | {facts}' for name,facts in sections)
            # Сохраняем переносы строк; для иных PDF пробуем пространственную разметку.
            try:
                layout = '\n'.join((p.extract_text(extraction_mode='layout') or '') for p in reader.pages[:8])
            except Exception:
                layout = ''
            return (layout.strip() or plain)[:6000]
        soup = BeautifulSoup(raw, 'html.parser')
        # Документы ФИПИ могут быть PDF, ссылка на которые размещена на HTML-странице.
        if follow_document and (urlsplit(final).hostname or '').split('.')[-2:] == ['fipi','ru'] and re.search(r'изменен|изменён|новшеств',query,re.I):
            years = re.findall(r'\b20\d{2}\b',query)
            for a in soup.select('a[href]'):
                href = urljoin(final,a['href'])
                label = ' '.join(a.stripped_strings)
                if (trusted_url(href) and urlsplit(href).path.lower().endswith('.pdf') and re.search(r'изменен|izmenen',label+' '+href,re.I)
                        and (not years or any(y in label+' '+href for y in years))):
                    # Один дополнительный документ, не произвольное сканирование сайта.
                    pdf_text = _page_excerpt(href,query,follow_document=False)
                    if pdf_text:
                        return pdf_text if pdf_text.startswith('ТАБЛИЦА КИМ:') else (label + '\n' + pdf_text)[:4500]
                    break
        for tag in soup(['script','style','nav','footer','header','noscript','form','aside']):
            tag.decompose()
        blocks=[]
        for index,tag in enumerate(soup.select('h1,h2,h3,p,li,tr,a')):
            if tag.find_parent('tr') and tag.name != 'tr':
                continue
            text=' '.join(tag.stripped_strings)
            if 15 <= len(text) <= 1200:
                score=len(terms & _terms(text))
                if score:
                    blocks.append((score,index,text))
        if re.search(r'рейтинг|топ|лучш',query,re.I):
            structured = rank_table(soup)
            if structured:
                heading=' '.join(' '.join(t.stripped_strings) for t in soup.select('h1,h2')[:3])
                return (heading+'\n'+structured)[:6000]
            rows=[' | '.join(' '.join(c.stripped_strings) for c in tr.find_all(['td','th'])) for tr in soup.select('tr')[:25]]
            if rows and blocks:
                heading=' '.join(' '.join(t.stripped_strings) for t in soup.select('h1,h2')[:3])
                return (heading+'\n'+'\n'.join(rows))[:4500]
        best=sorted(sorted(blocks,key=lambda x:(-x[0],x[1]))[:12],key=lambda x:x[1])
        return '\n'.join(dict.fromkeys(x[2] for x in best))[:4500]
    except Exception as exc:
        # Падение парсера конкретного документа не должно прерывать весь чат.
        logging.getLogger(__name__).info('Source fetch failed: %s (%s)',urlsplit(url).hostname,type(exc).__name__)
        return ''


def _collect(results, sources, seen):
    for result in results or []:
        if len(sources) >= 4:
            break
        if not isinstance(result,dict):
            continue
        url=result.get('href') or result.get('url')
        if not trusted_url(url) or url in seen:
            continue
        title=' '.join(str(result.get('title') or '').split())[:220]
        snippet=' '.join(str(result.get('body') or result.get('snippet') or '').split())[:700]
        if not title or not snippet or INJECTION.search(title+' '+snippet):
            continue
        seen.add(url)
        sources.append({'title':title,'url':url,'excerpt':snippet,'page':''})


def _try_search(query):
    try:
        return _search(query) or []
    except Exception as exc:
        logging.getLogger(__name__).warning('Web search unavailable: %s',type(exc).__name__)
        return []


def search_sources(query):
    query=public_query(query)
    if not query or os.environ.get('CHAT_WEB_SEARCH','1') == '0':
        return []
    sources,seen=[],set()
    domains,seeds=_profile(query)
    comparison = len(domains) >= 2 and all(d not in ('fipi.ru','obrnadzor.gov.ru','raex.ru','raex-rr.com') for d in domains[:2])
    if comparison:
        with ThreadPoolExecutor(max_workers=2) as pool:
            queries = [f'{title} направления подготовки бакалавриат научные направления site:{domain}' for domain in domains[:2] for title,url in seeds if urlsplit(url).hostname == domain]
            batches = list(pool.map(_try_search, queries))
        for domain,batch in zip(domains,batches):
            scoped=[]
            _collect(batch,scoped,seen)
            scoped=[r for r in scoped if (urlsplit(r['url']).hostname or '') == domain or (urlsplit(r['url']).hostname or '').endswith('.'+domain)]
            if scoped:
                sources.append(scoped[0])
            else:
                title,url=next((t,u) for t,u in seeds if urlsplit(u).hostname == domain)
                page=_page_excerpt(url,query)
                if page and not INJECTION.search(page):
                    sources.append({'title':title,'url':url,'excerpt':'','page':page})
    else:
        _collect(_try_search(query),sources,seen)
    if not sources and domains and not comparison:
        # Повторный поиск: только фиксированные домены из профиля, не произвольные операторы модели.
        with ThreadPoolExecutor(max_workers=2) as pool:
            batches=list(pool.map(_try_search,[query+' site:'+d for d in domains[:2]]))
        for batch in batches:
            _collect(batch,sources,seen)
    if not sources:
        # Поисковый провайдер не обязателен: пробуем известные официальные страницы напрямую.
        for title,url in seeds[:2]:
            page=_page_excerpt(url,query)
            if page and not INJECTION.search(page):
                sources.append({'title':title,'url':url,'excerpt':'','page':page})
        logging.getLogger(__name__).info('Direct-source fallback: %d results',len(sources))
        return sources
    if domains and domains[0] == 'raex-rr.com' and seeds and 'Information_Technology' in seeds[0][1]:
        title,url=seeds[0]
        if not any(r['url']==url for r in sources):
            page=_page_excerpt(url,query)
            if page and not INJECTION.search(page):
                sources.insert(0,{'title':title,'url':url,'excerpt':'','page':page})
                sources=sources[:4]
    def load(source):
        if source['page']:
            return
        page=_page_excerpt(source['url'],query)
        source['page']='' if INJECTION.search(page) else page
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(load,sources[:2]))
    logging.getLogger(__name__).info('Web search: %d allowed results',len(sources))
    return sources
