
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

        egeForm.addEventListener('submit', e => {

            e.preventDefault();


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


            // 7. УСПЕШНАЯ ПРОВЕРКА

            showToast(
                'Результаты заполнены!'
            );

            console.log('Результаты ЕГЭ:', {

                russian: rusValue,

                mathematics: {
                    type: mathType.value,
                    score: mathValue
                },

                electives: checks
                    .filter(check => check.checked)
                    .map(check => ({

                        subject: check.nextElementSibling.textContent,

                        score: Number(
                            check.closest('.subject')
                                .querySelector('.score').value
                        )

                    })),

                individualAchievements:
                    achievements.value === ''
                        ? 0
                        : Number(achievements.value),

                city: city.value

            });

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
    // Пока используется демонстрационный режим.
    // Позже здесь будет подключён настоящий API.

    async function getAgentReply(userMessage) {

        // Имитация ожидания ответа
        await new Promise(resolve => setTimeout(resolve, 900));

        const question = userMessage.toLowerCase();

        if (
            question.includes('привет') ||
            question.includes('здравствуй')
        ) {
            return 'Привет! 😊 Рад помочь тебе с поступлением. Расскажи, что тебя интересует?';
        }

        if (
            question.includes('егэ') ||
            question.includes('балл')
        ) {
            return 'Я помогу разобраться с баллами ЕГЭ и подбором университетов. Напиши, какие предметы ты сдаёшь и сколько баллов набрал(а).';
        }

        if (
            question.includes('университет') ||
            question.includes('вуз')
        ) {
            return 'Давай подберём университет! В каком городе ты хочешь учиться и какое направление тебя интересует?';
        }

        if (
            question.includes('поступ') ||
            question.includes('приём')
        ) {
            return 'Я помогу разобраться с поступлением. Можем обсудить проходные баллы, бюджетные места, сроки подачи документов и правила приёма.';
        }

        if (
            question.includes('специальност') ||
            question.includes('направлен')
        ) {
            return 'Расскажи, какие предметы тебе нравятся и чем ты хотел(а) бы заниматься в будущем. Я помогу определиться с направлением обучения.';
        }

        return 'Спасибо за вопрос! Сейчас я работаю в демонстрационном режиме. После подключения ИИ-модели смогу анализировать твои вопросы и давать полноценные персональные ответы.';

    }


    // ОТПРАВКА СООБЩЕНИЯ

    chatForm.addEventListener('submit', async (event) => {

        event.preventDefault();

        const userMessage = chatInput.value.trim();

        // Не отправляем пустое сообщение
        if (!userMessage) {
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
                'Не удалось получить ответ. Попробуй ещё раз.',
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
