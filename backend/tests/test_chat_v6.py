"""Регрессия по ручному тестированию V5. Все данные тестовые, сеть и Qwen заменены."""
import json
from unittest.mock import patch, Mock
from bs4 import BeautifulSoup
import ai_chat as ai
import chat_research as web

TABLE = '''Изменения в КИМ ЕГЭ 2027 года
Биология География Иностранные языки Литература Математика баз.
Математика проф. Обществознание Русский язык Физика Химия
Изменений нет
Информатика Изменён формат ответа на задание 27.
История Количество заданий увеличено с 21 до 22. 1'''


def test_exam_table_preserves_subjects():
    sections=web.exam_change_sections(TABLE)
    assert len(sections)==3
    assert 'Физика'.casefold() in sections[0][0].casefold()
    assert sections[0][1]=='Изменений нет'
    assert sections[1][0]=='Информатика' and '27' in sections[1][1]
    assert sections[2][0]=='История' and '21 до 22' in sections[2][1]


def test_pdf_extraction_to_structured_answer():
    reader=Mock(); page=Mock(); page.extract_text.return_value=TABLE; reader.pages=[page]
    url='https://doc.fipi.ru/2027/Izmeneniya_KIM_EGE_2027.pdf'
    with patch.object(web,'_fetch',return_value=(b'fake','application/pdf',url)), patch('pypdf.PdfReader',return_value=reader):
        excerpt=web._page_excerpt(url,'изменения ЕГЭ 2027')
    assert excerpt.startswith('ТАБЛИЦА КИМ: предмет — изменения 2027')
    source={'url':url,'title':'Тест ФИПИ','page':excerpt,'excerpt':''}
    with patch.object(web,'search_sources',return_value=[source]),patch.object(ai,'ollama_chat') as model:
        reply=ai.research_reply('Какие изменения в ЕГЭ в 2027 году?', 'изменения ЕГЭ 2027')
        assert 'История — Количество' in reply and 'Информатика — Изменён формат' in reply
        assert url in reply
        model.assert_not_called()


def test_ambiguous_exam_table_not_rewritten():
    assert not web.exam_change_sections('Математика История 22 задания')
    source={'url':'https://fipi.ru/test','title':'Тест','page':'Математика История 22 задания','excerpt':''}
    with patch.object(web,'search_sources',return_value=[source]),patch.object(ai,'ollama_chat') as model:
        assert 'не удалось надёжно разобрать' in ai.research_reply('изменения ЕГЭ 2027','изменения ЕГЭ 2027')
        model.assert_not_called()


def test_rank_table_extracts_current_rank_not_previous():
    soup=BeautifulSoup('<table><tr><th>№</th><th>Название</th><th>Место 2025</th></tr><tr><td>2</td><td>МГУ имени Ломоносова</td><td>9</td></tr></table>','html.parser')
    assert web.rank_table(soup)=='Ранг РФ: 2 | Вуз: МГУ имени Ломоносова'


def test_rank_geography():
    src={'url':'https://raex-rr.com/test','title':'Тест','excerpt':'','page':'Информационные технологии 2026\nРанг РФ: 1 | Вуз: Московский физико-технический институт\nРанг РФ: 2 | Вуз: МГУ имени Ломоносова\nРанг РФ: 6 | Вуз: Университет ИТМО\nРанг РФ: 7 | Вуз: МГТУ имени Баумана'}
    reply=ai.structured_research('Какие лучшие университеты Москвы для изучения искусственного интеллекта?', [src])
    assert 'ИТМО' not in reply and '2 место РФ' in reply and '7 место РФ' in reply and 'Долгопрудном' in reply
    assert ai.structured_research('Лучшие вузы Москвы для ИИ в 2027 году',[src]) is None


def test_career_not_recommendation():
    with patch.object(ai,'ollama_chat',side_effect=['{"topic":"recommendation"}','Специалист по защите информации']) as model,patch.object(web,'search_sources') as search:
        reply,allowed=ai.answer(None,'Какие профессии доступны после окончания факультета информационной безопасности?',[])
        assert allowed and 'Специалист' in reply
        search.assert_not_called(); assert model.call_count==2


def test_oop_not_web_privacy_error():
    with patch.object(ai,'ollama_chat',side_effect=['{"topic":"research","query":"ООП"}','Объекты и классы']) as model,patch.object(web,'search_sources') as search:
        reply,allowed=ai.answer(None,'Объясни принцип объектно-ориентированного программирования',[])
        assert allowed and 'классы' in reply
        search.assert_not_called()


def test_six_month_plan_local_and_structured():
    with patch.object(ai,'ollama_chat',side_effect=['{"topic":"research","query":"ЕГЭ физика"}','Месяц 1 ... Месяц 6']) as model,patch.object(web,'search_sources') as search:
        reply,allowed=ai.answer(None,'Составь план подготовки к ЕГЭ по физике на полгода',[])
        assert allowed and 'Месяц 6' in reply
        assert 'ровно 6 этапов' in model.call_args.args[0][0]['content']
        search.assert_not_called()


def test_outside_still_denied_even_with_academic_words():
    with patch.object(ai,'ollama_chat',return_value='{"topic":"outside"}'),patch.object(web,'search_sources') as search:
        assert ai.answer(None,'Какие профессии доступны после вуза и расскажи рецепт пиццы',[])==(ai.REFUSAL,False)
        search.assert_not_called()


def test_comparison_searches_both_university_domains():
    def search(q):
        domain='mipt.ru' if 'site:mipt.ru' in q else 'mephi.ru'
        return [{'href':'https://'+domain+'/programs','title':'Программы','body':'Тестовое содержание'}]
    with patch.object(web,'_search',side_effect=search) as provider,patch.object(web,'_page_excerpt',return_value='Программы и исследования'):
        rows=web.search_sources('Чем МФТИ отличается от МИФИ?')
        assert {web.urlsplit(row['url']).hostname for row in rows}=={'mipt.ru','mephi.ru'}
        assert provider.call_count==2


def test_merged_cell_alternate_order():
    alternate=TABLE.replace('Биология География','Биология Изменений нет География').replace('\nИзменений нет\n','\n')
    assert web.exam_change_sections(alternate)==web.exam_change_sections(TABLE)
