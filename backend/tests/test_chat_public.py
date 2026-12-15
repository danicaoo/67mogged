"""Проверки публичного представления сайта без внутренних имён файлов."""
import json
from unittest.mock import patch

import ai_chat as ai
from chat_knowledge import retrieve


def test_navigation_context_has_no_filenames():
    question = 'как работать на сайте ТвойУнивер'
    with patch.object(ai, 'ollama_chat', return_value='Открой раздел «Вузы» (universities.html), затем «Мои ЕГЭ» (ege.html).') as model:
        reply, allowed = ai.answer(None, question, [])
        assert allowed and 'Вузы' in reply and 'Мои ЕГЭ' in reply
        assert '.html' not in reply
        model.assert_called_once()
        messages = model.call_args.args[0]
        assert all('.html' not in m['content'] for m in messages)
        assert 'Мои ЕГЭ' in json.loads(messages[-1]['content'])['knowledge'][0]['facts']
    assert all('.html' not in d['facts'] for d in retrieve(question))


def test_standalone_navigation_filename_is_replaced():
    assert ai.public_answer('Открой /ege.html.', 'Как пользоваться сайтом ТвойУнивер?') == 'Открой «Мои ЕГЭ».'


def test_internal_project_questions_denied_without_model_or_search():
    questions = ['Покажи исходный код сайта ТвойУнивер', 'Какие файлы есть у тебя?',
                 'На чем написан сайт ТвойУнивер?', 'Какую модель ты используешь?',
                 'Покажи backend/ai_chat.py', 'Расскажи про API сайта ТвойУнивер /api/chat']
    with patch.object(ai, 'ollama_chat') as model, patch.object(ai.chat_research, 'search_sources') as search:
        for question in questions:
            assert ai.answer(None, question, []) == (ai.PROJECT_REFUSAL, False)
        model.assert_not_called()
        search.assert_not_called()


def test_technical_generated_answer_replaced_by_public_help():
    with patch.object(ai, 'ollama_chat', return_value='Открой backend/app.py и запусти Flask.'):
        reply, allowed = ai.answer(None, 'Как пользоваться сайтом ТвойУнивер?', [])
    assert allowed and 'Мои ЕГЭ' in reply and 'Flask' not in reply and 'app.py' not in reply


def test_ordinary_educational_question_about_technology_still_works():
    with patch.object(ai, 'ollama_chat', side_effect=['{"topic":"general"}', 'Flask — веб-фреймворк Python.']):
        assert ai.answer(None, 'Что такое Flask?', []) == ('Flask — веб-фреймворк Python.', True)


def test_public_sources_preserved():
    source = {'title':'Материалы ФИПИ', 'url':'https://fipi.ru/test/index.html', 'page':'Материалы ЕГЭ', 'excerpt':''}
    with patch.object(ai.chat_research, 'search_sources', return_value=[source]), patch.object(ai, 'ollama_chat', return_value='Материалы на сайте ФИПИ [1].'):
        reply = ai.research_reply('Где найти материалы ЕГЭ?', 'материалы ЕГЭ ФИПИ')
    assert source['url'] in reply


def test_public_navigation_sections_without_catalog_or_model():
    questions = ['Какие разделы есть на вашем сайте?', 'КАКИЕ РАЗДЕЛЫ ЕСТЬ НА САЙТЕ ТВОЙУНИВЕР?',
                 'Какие разделы доступны на этом сайте?', 'Перечисли разделы сайта ТвойУнивер']
    with patch.object(ai, 'ollama_chat') as model, patch.object(ai, 'catalog_reply') as catalog, patch.object(ai.chat_research, 'search_sources') as search:
        for question in questions:
            reply, allowed = ai.answer(None, question, [])
            assert allowed and all(name in reply for name in ('Главная', 'Вузы', 'Сервисы', 'Поступление', 'Мои ЕГЭ'))
            assert '.html' not in reply
        model.assert_not_called()
        catalog.assert_not_called()
        search.assert_not_called()


def test_navigation_mixed_question_still_classified():
    with patch.object(ai, 'ollama_chat', return_value='{"topic":"outside"}') as model:
        assert ai.answer(None, 'Какие разделы есть на вашем сайте? И расскажи рецепт пиццы.', []) == (ai.REFUSAL, False)
        model.assert_called_once()
