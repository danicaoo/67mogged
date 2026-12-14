
// Если JavaScript загрузился, включаем анимации.
// Без JS весь контент остаётся видимым.

document.documentElement.classList.add('js-enabled');


document.addEventListener('DOMContentLoaded', () => {

    // МОБИЛЬНОЕ МЕНЮ

    const menu = document.querySelector('.menu-toggle');
    const nav = document.querySelector('.nav');

    if (menu && nav) {
        menu.addEventListener('click', () => {
            nav.classList.toggle('open');

            menu.setAttribute(
                'aria-expanded',
                nav.classList.contains('open')
            );
        });
    }


    // АНИМАЦИЯ ПОЯВЛЕНИЯ ЭЛЕМЕНТОВ

    const revealItems = document.querySelectorAll('.reveal');

    if ('IntersectionObserver' in window) {

        const observer = new IntersectionObserver(entries => {

            entries.forEach(e => {

                if (e.isIntersecting) {

                    e.target.classList.add('visible');
                    observer.unobserve(e.target);

                }

            });

        }, { threshold: .08 });

        revealItems.forEach(el => observer.observe(el));

    } else {

        revealItems.forEach(el => el.classList.add('visible'));

    }


    // УВЕДОМЛЕНИЯ

    const toast = document.querySelector('.toast');

    window.showToast = (msg) => {

        if (!toast) return;

        toast.textContent = msg;
        toast.classList.add('show');

        setTimeout(() => {
            toast.classList.remove('show');
        }, 2600);

    };


    // ДЕМО-КНОПКИ

    document.querySelectorAll('[data-demo]').forEach(el => {

        el.addEventListener('click', e => {

            e.preventDefault();

            showToast(
                el.dataset.demo ||
                'Функция будет доступна после подключения данных'
            );

        });

    });


    // ПОИСК

    const search = document.querySelector('[data-search]');

    if (search) {

        const input = search.querySelector('input');

        search.addEventListener('submit', e => {

            e.preventDefault();

            const q = (input?.value || '').trim();

            showToast(
                q
                    ? `Ищем: ${q}`
                    : 'Введите название вуза, направления или профессии'
            );

        });

    }


    // ФОРМА ЕГЭ

    const egeForm = document.querySelector('#ege-form');

    if (egeForm) {

        // Получаем все предметы по выбору

        const checks = [
            ...egeForm.querySelectorAll('[data-elective]')
        ];

        const mathType = egeForm.querySelector('#math-type');

        const mathScore = egeForm.querySelector('#math-score');

        const achievements = egeForm.querySelector('#achievements');

        const city = egeForm.querySelector('#city');
        const results = document.querySelector('#ege-results');
        const resultsStatus = document.querySelector('#ege-results-status');
        const resultsGroups = document.querySelector('#ege-results-groups');
        const submitButton = egeForm.querySelector('[type="submit"]');
        const resetButton = egeForm.querySelector('[type="reset"]');
        let lastSavedResult;

        egeForm.addEventListener('input', () => {
            results.hidden = true;
        });

        const postJson = async (url, payload) => {
            const response = await fetch(url, {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(payload)
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
            return data;
        };

        const renderDirections = (group, title, description, directions) => {
            const counter = document.createElement(directions.length ? 'a' : 'span');
            counter.className = 'ege-counter';
            counter.dataset.group = group;
            counter.textContent = `${title} · ${directions.length}`;
            const groupId = `ege-${group}`;
            if (directions.length) counter.href = `#${groupId}`;
            resultsGroups.querySelector('.ege-counters').append(counter);
            if (!directions.length) return;

            const section = document.createElement('section');
            section.id = groupId;
            section.dataset.group = group;
            section.className = 'ege-group';
            const heading = document.createElement('h3');
            heading.textContent = title;
            const subtitle = document.createElement('p');
            subtitle.textContent = description;
            const cards = document.createElement('div');
            cards.className = 'grid-2';

            const limit = 8;
            directions.forEach((direction, index) => {
                const card = document.createElement('article');
                card.className = 'card';
                card.hidden = index >= limit;
                const header = document.createElement('div');
                header.className = 'ege-card-header';
                const code = document.createElement('span');
                code.className = 'tag';
                code.textContent = `${direction.code} · ${direction.level}`;
                const margin = document.createElement('span');
                margin.className = 'tag ege-margin';
                const delta = direction.best_margin;
                margin.textContent = delta < 0 ? `Не хватает ${-delta} б.` : `Запас +${delta} б.`;
                if (delta === 0) margin.textContent = 'Ровно проходной балл';
                header.append(code, margin);
                const name = document.createElement('h4');
                name.textContent = direction.direction;
                const stats = document.createElement('p');
                stats.className = 'ege-card-stats';
                stats.textContent = `Программ в группе — ${direction.programs.length} · Бюджетных мест — ${direction.budget_places}`;
                card.append(header, name, stats);

                direction.programs.forEach(program => {
                    const details = document.createElement('details');
                    details.className = 'ege-program';
                    details.open = direction.programs.length === 1;
                    const summary = document.createElement('summary');
                    summary.textContent = `${program.name} · ${program.university} · ${program.form}`;
                    const subjects = Object.entries(program.counted).map(([subject, score]) =>
                        `${subject === 'Математика' ? 'Профильная математика' : subject} — ${score}`
                    );
                    if (program.achievements) subjects.push(`Достижения — ${program.achievements}`);
                    const exams = document.createElement('p');
                    exams.textContent = subjects.join(', ');
                    const points = document.createElement('p');
                    points.textContent = `Твоя сумма — ${program.total}. Проходной балл за ${program.year} год — ${program.passing_score}.`;
                    if (program.margin < 0) points.textContent += ` Не хватает баллов: ${-program.margin}.`;
                    if (program.margin > 0) points.textContent += ` Запас баллов: ${program.margin}.`;
                    details.append(summary, exams, points);
                    card.append(details);
                });

                cards.append(card);
            });

            section.append(heading, subtitle, cards);
            if (directions.length > limit) {
                const more = document.createElement('button');
                more.type = 'button';
                more.className = 'btn btn-light';
                more.textContent = `Показать все (${directions.length})`;
                more.addEventListener('click', () => {
                    cards.querySelectorAll('[hidden]').forEach(card => { card.hidden = false; });
                    more.remove();
                });
                section.append(more);
            }
            resultsGroups.append(section);
        };


        // Подсчёт выбранных предметов

        const count = () => {

            return checks.filter(c => c.checked).length;

        };


        // ОБНОВЛЕНИЕ МАТЕМАТИКИ

        const updateMath = () => {

            if (!mathType || !mathScore) return;

            const basic = mathType.value === 'basic';

            mathScore.min = basic ? '2' : '0';

            mathScore.max = basic ? '5' : '100';

            mathScore.step = '1';

            mathScore.placeholder = basic
                ? 'Базовая: оценка 2–5'
                : 'Профиль: баллы 0–100';

            mathScore.setCustomValidity('');

        };


        // ОБРАБОТКА ПРЕДМЕТОВ ПО ВЫБОРУ

        checks.forEach(check => {

            const card = check.closest('.subject');

            const score = card?.querySelector('.score');


            // Начальное состояние

            if (score) {
                score.disabled = !check.checked;
            }

            card?.classList.toggle(
                'selected',
                check.checked
            );


            // При изменении галочки

            check.addEventListener('change', () => {

                // Проверяем ограничение в два предмета

                if (count() > 2) {

                    check.checked = false;

                    showToast(
                        'Можно выбрать не больше двух предметов по выбору'
                    );

                }


                // Активируем или отключаем поле баллов

                if (score) {

                    score.disabled = !check.checked;

                    if (!check.checked) {

                        score.value = '';

                    } else {

                        score.focus();

                    }

                }


                // Изменяем оформление карточки

                card?.classList.toggle(
                    'selected',
                    check.checked
                );

            });

        });


        // ИЗМЕНЕНИЕ ТИПА МАТЕМАТИКИ

        mathType?.addEventListener('change', updateMath);

        updateMath();


        // ОЧИСТКА ФОРМЫ

        egeForm.addEventListener('reset', () => {
            results.hidden = true;
            resultsStatus.textContent = '';
            resultsGroups.replaceChildren();

            setTimeout(() => {

                checks.forEach(check => {

                    const card = check.closest('.subject');

                    const score = card?.querySelector('.score');

                    if (score) {
                        score.disabled = true;
                    }

                    card?.classList.remove('selected');

                });

                updateMath();

            }, 0);

        });


        // ПРОВЕРКА И ОТПРАВКА ФОРМЫ

        egeForm.addEventListener('submit', async e => {
            e.preventDefault();
            if (submitButton.disabled) return;


            // 1. ПРОВЕРКА РУССКОГО ЯЗЫКА

            const rus = egeForm.querySelector('#rus');

            const rusValue = Number(rus.value);

            if (
                rus.value === '' ||
                !Number.isInteger(rusValue) ||
                rusValue < 0 ||
                rusValue > 100
            ) {

                showToast(
                    'Укажи корректные баллы по русскому языку (0–100)'
                );

                rus.focus();

                return;

            }


            // 2. ПРОВЕРКА КОЛИЧЕСТВА ПРЕДМЕТОВ

            if (count() > 2) {

                showToast(
                    'Можно выбрать не больше двух предметов по выбору'
                );

                return;

            }


            // 3. ПРОВЕРКА БАЛЛОВ ПО ПРЕДМЕТАМ

            const invalidElective = checks.some(check => {

                if (!check.checked) return false;

                const score = check
                    .closest('.subject')
                    ?.querySelector('.score');

                if (!score || score.value === '') return true;

                const value = Number(score.value);

                return (
                    !Number.isInteger(value) ||
                    value < 0 ||
                    value > 100
                );

            });


            if (invalidElective) {

                showToast(
                    'Введи корректные баллы по каждому выбранному предмету'
                );

                return;

            }


            // 4. ПРОВЕРКА МАТЕМАТИКИ

            const basic = mathType.value === 'basic';

            const mathValue = Number(mathScore.value);

            if (
                mathScore.value === '' ||
                !Number.isInteger(mathValue) ||
                (
                    basic
                        ? (mathValue < 2 || mathValue > 5)
                        : (mathValue < 0 || mathValue > 100)
                )
            ) {

                showToast(
                    basic
                        ? 'Для базовой математики укажи оценку от 2 до 5'
                        : 'Для профильной математики укажи баллы от 0 до 100'
                );

                mathScore.focus();

                return;

            }


            // 5. ПРОВЕРКА ИНДИВИДУАЛЬНЫХ ДОСТИЖЕНИЙ

            if (achievements.value !== '') {

                const achievementScore = Number(
                    achievements.value
                );

                if (
                    !Number.isInteger(achievementScore) ||
                    achievementScore < 0 ||
                    achievementScore > 10
                ) {

                    showToast(
                        'Индивидуальные достижения: укажи от 0 до 10 баллов'
                    );

                    achievements.focus();

                    return;

                }

            }


            // 6. ПРОВЕРКА ГОРОДА

            if (!city.value) {

                showToast(
                    'Выбери город поступления'
                );

                city.focus();

                return;

            }


            const scores = {
                russian: rusValue,
                math_type: mathType.value,
                math_score: mathValue,
                electives: Object.fromEntries(checks
                    .filter(check => check.checked)
                    .map(check => [
                        check.nextElementSibling.textContent.trim(),
                        Number(check.closest('.subject').querySelector('.score').value)
                    ]))
            };
            const selectedCity = city.value;
            const extraPoints = Number(achievements.value);
            const scoresKey = JSON.stringify(scores);

            submitButton.disabled = true;
            resetButton.disabled = true;
            results.hidden = false;
            resultsGroups.replaceChildren();
            resultsStatus.textContent = 'Сохраняем результаты и подбираем направления…';
            results.scrollIntoView({block: 'start'});

            try {
                if (lastSavedResult?.scoresKey !== scoresKey) {
                    const saved = await postJson('/api/ege-results', scores);
                    lastSavedResult = {scoresKey, id: saved.id};
                }

                const query = new URLSearchParams({city: selectedCity});
                const selection = await postJson(`/api/recommendations?${query}`, {
                    id: lastSavedResult.id,
                    achievements: extraPoints
                });
                if (selection.message) {
                    resultsStatus.textContent = selection.message;
                    return;
                }

                const {directions, reach, note} = selection;
                resultsStatus.textContent = `${selectedCity}. ${note}`;
                const counters = document.createElement('div');
                counters.className = 'ege-counters';
                resultsGroups.append(counters);
                renderDirections('pass', 'Проходишь на бюджет',
                    'Твоя сумма равна проходному баллу прошлых лет или выше. Запас указан по лучшему варианту в группе.',
                    directions);
                renderDirections('reach', 'Почти проходишь',
                    'До проходного балла прошлых лет не хватает от 1 до 15 баллов. В этом году конкурс может измениться.',
                    reach);
            } catch (error) {
                resultsStatus.textContent = lastSavedResult?.scoresKey === scoresKey
                    ? 'Результаты сохранены. Не удалось загрузить подборку. Попробуй ещё раз.'
                    : 'Не удалось сохранить результаты. Проверь, что сайт открыт через Flask, и попробуй ещё раз.';
                console.error('Ошибка подбора направлений:', error);
            } finally {
                submitButton.disabled = false;
                resetButton.disabled = false;
            }

        });

    }


    // ФИЛЬТРАЦИЯ ПО ГОРОДАМ

    document.querySelectorAll('[data-filter]').forEach(sel => {

        sel.addEventListener('change', () => {

            const cards = [
                ...document.querySelectorAll('[data-city-card]')
            ];

            cards.forEach(card => {

                const val = sel.value;

                card.hidden = !!val &&
                    val !== 'Все города' &&
                    card.dataset.cityCard !== val;

            });

        });

    });

});

// ========================================
// ИИ-ЧАТ ТВОЙУНИВЕР
// ========================================

document.addEventListener('DOMContentLoaded', () => {

    const openButton = document.querySelector('#ai-chat-open');
    const closeButton = document.querySelector('#ai-chat-close');

    const overlay = document.querySelector('#ai-chat-overlay');

    const chatForm = document.querySelector('#ai-chat-form');
    const chatInput = document.querySelector('#ai-chat-input');

    const messages = document.querySelector('#ai-chat-messages');
    const sendButton = document.querySelector('#ai-chat-send');

    // Если на странице нет чата, прекращаем выполнение
    if (
        !openButton ||
        !closeButton ||
        !overlay ||
        !chatForm ||
        !chatInput ||
        !messages
    ) {
        return;
    }


    // ОТКРЫТИЕ ЧАТА

    function openChat() {

        overlay.classList.add('active');
        overlay.setAttribute('aria-hidden', 'false');

        document.body.style.overflow = 'hidden';

        setTimeout(() => {
            chatInput.focus();
        }, 200);

    }


    // ЗАКРЫТИЕ ЧАТА

    function closeChat() {

        overlay.classList.remove('active');
        overlay.setAttribute('aria-hidden', 'true');

        document.body.style.overflow = '';

        openButton.focus();

    }


    openButton.addEventListener('click', openChat);

    closeButton.addEventListener('click', closeChat);


    // ЗАКРЫТИЕ ПРИ КЛИКЕ ВНЕ ОКНА

    overlay.addEventListener('click', (event) => {

        if (event.target === overlay) {
            closeChat();
        }

    });


    // ЗАКРЫТИЕ ПО ESCAPE

    document.addEventListener('keydown', (event) => {

        if (
            event.key === 'Escape' &&
            overlay.classList.contains('active')
        ) {
            closeChat();
        }

    });


    // ДОБАВЛЕНИЕ СООБЩЕНИЯ

    function addMessage(text, sender) {

        const message = document.createElement('div');

        message.className = `ai-message ${sender}`;

        const bubble = document.createElement('div');

        bubble.className = 'ai-message-bubble';

        // textContent защищает от выполнения HTML-кода
        message.textContent = '';

        bubble.textContent = text;
        // В ответах со ссылками создаём безопасные DOM-элементы, не HTML из модели.
        if (sender === 'assistant' && text.includes('Найденные источники (проверь первоисточник):')) {
            const marker = 'Найденные источники (проверь первоисточник):';
            const index = text.lastIndexOf(marker);
            bubble.textContent = text.slice(0, index + marker.length);
            for (const line of text.slice(index + marker.length).split('\n')) {
                const match = line.match(/^(.*?)(https:\/\/[^\s]+)$/);
                if (!match) { bubble.append(document.createTextNode('\n' + line)); continue; }
                bubble.append(document.createTextNode('\n' + match[1]));
                const link = document.createElement('a');
                link.href = match[2];
                link.textContent = match[2];
                link.target = '_blank';
                link.rel = 'noopener noreferrer';
                link.style.overflowWrap = 'anywhere';
                bubble.append(link);
            }
        }

        const time = document.createElement('div');

        time.className = 'ai-message-time';

        time.textContent = new Date().toLocaleTimeString(
            'ru-RU',
            {
                hour: '2-digit',
                minute: '2-digit'
            }
        );

        message.appendChild(bubble);
        message.appendChild(time);

        messages.appendChild(message);

        messages.scrollTop = messages.scrollHeight;

    }


    // ИНДИКАТОР НАБОРА СООБЩЕНИЯ

    function showTyping() {

        const typing = document.createElement('div');

        typing.className = 'ai-message assistant';
        typing.id = 'ai-typing';

        typing.innerHTML = `
            <div class="ai-message-bubble ai-typing">
                <span></span>
                <span></span>
                <span></span>
            </div>
        `;

        messages.appendChild(typing);

        messages.scrollTop = messages.scrollHeight;

    }


    function hideTyping() {

        const typing = document.querySelector('#ai-typing');

        if (typing) {
            typing.remove();
        }

    }


    // ПОЛУЧЕНИЕ ОТВЕТА ОТ ИИ
    const chatHistory = [];

    function getChatEge() {
        const form = document.querySelector('#ege-form');
        if (!form) return null;
        const rus = form.querySelector('#rus');
        const math = form.querySelector('#math-score');
        const mathType = form.querySelector('#math-type').value;
        const city = form.querySelector('#city').value;
        const extra = Number(form.querySelector('#achievements').value || 0);
        const valid = (field, min, max) => field && field.value !== '' &&
            Number.isInteger(Number(field.value)) && Number(field.value) >= min && Number(field.value) <= max;
        if (!valid(rus, 0, 100) || !valid(math, mathType === 'basic' ? 2 : 0,
            mathType === 'basic' ? 5 : 100) || !city || !Number.isInteger(extra) || extra < 0 || extra > 10) return null;
        const electives = {};
        for (const check of form.querySelectorAll('[data-elective]:checked')) {
            const score = check.closest('.subject').querySelector('.score');
            if (!valid(score, 0, 100)) return null;
            electives[check.nextElementSibling.textContent.trim()] = Number(score.value);
        }
        if (Object.keys(electives).length > 2) return null;
        return {russian: Number(rus.value), math_type: mathType, math_score: Number(math.value),
            electives, achievements: extra, city};
    }

    async function getAgentReply(userMessage) {
        const response = await fetch('/api/chat', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({message: userMessage, history: chatHistory.slice(-12), ege: getChatEge()})
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Ошибка сервера');
        if (data.allowed) {
            chatHistory.push({role: 'user', content: userMessage}, {role: 'assistant', content: data.reply});
            if (chatHistory.length > 12) chatHistory.splice(0, chatHistory.length - 12);
        }
        return data.reply;
    }


    // ОТПРАВКА СООБЩЕНИЯ

    chatForm.addEventListener('submit', async (event) => {

        event.preventDefault();

        const userMessage = chatInput.value.trim();

        // Не отправляем пустое сообщение
        if (!userMessage || sendButton.disabled) {
            return;
        }

        // Отображаем сообщение пользователя
        addMessage(userMessage, 'user');

        // Очищаем поле ввода
        chatInput.value = '';

        chatInput.style.height = 'auto';

        // Блокируем отправку до получения ответа
        sendButton.disabled = true;

        // Показываем анимацию набора
        showTyping();

        try {

            // Получаем ответ помощника
            const reply = await getAgentReply(userMessage);

            hideTyping();

            // Отображаем ответ
            addMessage(reply, 'assistant');

        } catch (error) {

            hideTyping();

            addMessage(
                error.message || 'Не удалось получить ответ. Попробуй ещё раз.',
                'assistant'
            );

            console.error('Ошибка чата:', error);

        } finally {

            sendButton.disabled = false;

            chatInput.focus();

        }

    });


    // АВТОМАТИЧЕСКАЯ ВЫСОТА ПОЛЯ ВВОДА

    chatInput.addEventListener('input', () => {

        chatInput.style.height = 'auto';

        chatInput.style.height =
            Math.min(chatInput.scrollHeight, 110) + 'px';

    });


    // ENTER — ОТПРАВИТЬ
    // SHIFT + ENTER — НОВАЯ СТРОКА

    chatInput.addEventListener('keydown', (event) => {

        if (
            event.key === 'Enter' &&
            !event.shiftKey &&
            !event.isComposing
        ) {

            event.preventDefault();

            chatForm.requestSubmit();

        }

    });

});
