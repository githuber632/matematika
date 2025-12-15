import asyncio
import logging
import datetime
import calendar
import random
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
import aiosqlite

# --- КОНФИГУРАЦИЯ ---
# ! ОБЯЗАТЕЛЬНО ЗАМЕНИТЕ ЭТИ ЗНАЧЕНИЯ !
BOT_TOKEN = '8208618838:AAFqxNGbUWGOLW6ojFS5Y_y6T_N_Az2f5y8'
ADMIN_ID = 197188411  # ЗАМЕНИ НА СВОЙ ЦИФРОВОЙ ID (INT)
# ! --------------------------------- !

# Имя базы данных
DB_NAME = 'school_bot.db'

# Настройка логирования
logging.basicConfig(level=logging.INFO)

# --- ИНТЕРАКТИВНЫЕ ОТВЕТЫ (ТРИГГЕРЫ) ---

# Строка 31 (в вашем коде)
# Словарь с триггерами и возможными ответами (текст или стикер ID)
TRIGGERS = {
    # Ключевые слова (регистр не важен) : [Ответ 1, Ответ 2, ...]
    "асад": [  # <<< ИСПРАВЛЕНИЕ: ПЕРЕВЕДЕНО В НИЖНИЙ РЕГИСТР
        "Субо братик асаду будет👿",
        "Асад дз сделал?",
        "Ну Асад😒"
    ],
    "?": [
        "Что не понятного?",
        "дз сделал?",
        "понятно"
    ],
    "привет": [
        "Привет-привет! 👋",
        "И тебе не болеть! 😊",
        "Рад тебя слышать! 🥳"
    ],
    "спасибо": [
        "Пожалуйста! Рад помочь! 👍",
        "Всегда к вашим услугам! 🫡",
        "Обращайся! 😊"
    ],
    # Если хотите добавить ответ стикером, используйте его ID:
    # "огонь": ["CAACAgIA..."]
}


# --- СОСТОЯНИЯ (FSM) ---
class Registration(StatesGroup):
    waiting_for_name = State()
    waiting_for_new_name = State()


class Homework(StatesGroup):
    waiting_for_photo = State()


# --- ИНИЦИАЛИЗАЦИЯ ---
dp = Dispatcher()
router = Router()
dp.include_router(router)


# --- БАЗА ДАННЫХ (DB HELPER FUNCTIONS) ---

async def init_db():
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                name TEXT,
                score INTEGER DEFAULT 0,
                hw_done INTEGER DEFAULT 0,
                is_active INTEGER DEFAULT 1 
            )
        ''')
        # Гарантируем наличие столбца is_active для бан/разбан
        try:
            await db.execute("SELECT is_active FROM users LIMIT 1")
        except aiosqlite.OperationalError:
            await db.execute("ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1")
        await db.commit()


async def reset_all_scores():
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute('UPDATE users SET score = 0')
        await db.commit()


async def reset_all_hw():
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute('UPDATE users SET hw_done = 0')
        await db.commit()


async def set_hw_done(user_id, status=1):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute('UPDATE users SET hw_done = ? WHERE user_id = ?', (status, user_id))
        await db.commit()


async def set_user_status(user_id, status):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute('UPDATE users SET is_active = ? WHERE user_id = ?', (status, user_id))
        await db.commit()


async def get_user(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        # Возвращает (name, score, hw_done, is_active)
        async with db.execute('SELECT name, score, hw_done, is_active FROM users WHERE user_id = ?',
                              (user_id,)) as cursor:
            return await cursor.fetchone()


async def register_user(user_id, name):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            'INSERT OR IGNORE INTO users (user_id, name, score, hw_done, is_active) VALUES (?, ?, 0, 0, 1)',
            (user_id, name))
        await db.commit()


async def update_user_name(user_id, new_name):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute('UPDATE users SET name = ? WHERE user_id = ?', (new_name, user_id))
        await db.commit()


async def get_leaderboard():
    async with aiosqlite.connect(DB_NAME) as db:
        # Исключаем учителя (ADMIN_ID) из списка лидеров
        async with db.execute('SELECT name, score FROM users WHERE is_active = 1 AND user_id != ? ORDER BY score DESC',
                              (ADMIN_ID,)) as cursor:
            return await cursor.fetchall()


async def update_score(user_id, points):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute('UPDATE users SET score = score + ? WHERE user_id = ?', (points, user_id))
        await db.commit()
        async with db.execute('SELECT score FROM users WHERE user_id = ?', (user_id,)) as cursor:
            return (await cursor.fetchone())[0]


async def get_all_users(active_only=False):
    async with aiosqlite.connect(DB_NAME) as db:
        query = 'SELECT user_id, name, score, hw_done, is_active FROM users'
        if active_only:
            query += ' WHERE is_active = 1'
        # Возвращает (user_id, name, score, hw_done, is_active)
        async with db.execute(query) as cursor:
            return await cursor.fetchall()


# --- КЛАВИАТУРЫ ---

# Inline-клавиатура для Профиля
def get_profile_inline_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Сменить имя", callback_data="change_name_request")]
    ])


# Меню для УЧЕНИКА
def student_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="👤 Мой профиль"), KeyboardButton(text="🏆 Таблица лидеров"),
             KeyboardButton(text="📤 Сдать ДЗ")],
            [KeyboardButton(text="ℹ️ Приз месяца (Premium)"), KeyboardButton(text="⏳ Дней до приза")]
        ],
        resize_keyboard=True
    )


# Меню для УЧИТЕЛЯ
def admin_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Проверить ДЗ 📝"), KeyboardButton(text="Админ-панель баллов 💰")],
            [KeyboardButton(text="Мониторинг учеников 👥"), KeyboardButton(text="🏆 Таблица лидеров")]
        ],
        resize_keyboard=True
    )


# --- СЛУЖЕБНЫЕ ФУНКЦИИ ---

async def get_user_profile_data(user_id):
    """Формирует текст профиля и клавиатуру."""
    user = await get_user(user_id)
    if not user:
        return None, None

    name, score, hw_done, is_active = user

    if user_id == ADMIN_ID:
        text = (
            "👑 **ПРОФИЛЬ УЧИТЕЛЯ**\n\n"
            f"Имя: **{name}**\n"
            "Статус: **Администратор (∞)**\n"
            "Домашнее задание: *Не требуется*"
        )
        keyboard = None
    else:
        hw_status_text = "✅ Сдано" if hw_done == 1 else "❌ Не сдано"
        status_line = "🟢 Активен" if is_active == 1 else "🔴 Заблокирован"

        text = (
            "👤 **МОЙ ПРОФИЛЬ**\n\n"
            f"Имя: **{name}**\n"
            f"Баллы: **{score}** 💰\n"
            f"Статус ДЗ: **{hw_status_text}**\n"
            f"Аккаунт: *{status_line}*"
        )
        keyboard = get_profile_inline_kb()
    return text, keyboard


def format_leaderboard_text(users, is_admin=False):
    """Форматирует текст для таблицы лидеров (используется и в ЛС, и в чате)."""
    text = "<b>📊 РЕЙТИНГ УЧЕНИКОВ:</b>\n\n"

    if is_admin:
        # Учитель всегда выше всех учеников
        # Используем заглушку, так как в чате нельзя вызвать get_user_profile_data
        text += "👑 **УЧИТЕЛЬ (Администратор)** — ∞\n"
        text += "---------------------------------------\n"

    if not users:
        text += "Список учеников пока пуст."
        return text

    for idx, (name, score) in enumerate(users, start=1):
        medal = "🥇" if idx == 1 else "🥈" if idx == 2 else "🥉" if idx == 3 else "👤"
        text += f"{medal} <b>{idx}. {name}</b> — {score} очков\n"

    return text


# --- ОСНОВНЫЕ ФУНКЦИИ ПАНЕЛЕЙ АДМИНА ---

async def redraw_score_panel(message_or_query: Message | CallbackQuery, bot: Bot):
    """Строит и обновляет интерактивную панель админа с кнопками +/- и функцией сброса баллов."""
    users = await get_all_users(active_only=True)
    kb = InlineKeyboardMarkup(inline_keyboard=[])

    if not users:
        text = "👨‍🏫 **Админ-панель баллов**\nАктивные ученики пока не зарегистрированы."
    else:
        text = "👨‍🏫 **Админ-панель баллов (Быстрая корректировка)**\nНажмите ➕ / ➖ для управления баллами:"

        for u_id, name, score, _, _ in users:
            # Пропускаем админа в панели баллов, чтобы избежать случайного начисления
            if u_id == ADMIN_ID:
                continue

            kb.inline_keyboard.append([
                InlineKeyboardButton(text=f"{name} ({score})", callback_data=f"ignore_{u_id}"),
                InlineKeyboardButton(text="➕", callback_data=f"fastadd_{u_id}"),
                InlineKeyboardButton(text="➖", callback_data=f"fastsub_{u_id}")
            ])

        kb.inline_keyboard.append([
            InlineKeyboardButton(text="🧹 Сброс баллов (Новый Сезон)", callback_data="reset_score_confirm")
        ])

    if isinstance(message_or_query, Message):
        await message_or_query.answer(text, reply_markup=kb, parse_mode="Markdown")
    else:
        await bot.edit_message_text(
            chat_id=message_or_query.message.chat.id,
            message_id=message_or_query.message.message_id,
            text=text,
            reply_markup=kb,
            parse_mode="Markdown"
        )


async def redraw_hw_check_panel(message_or_query: Message | CallbackQuery, bot: Bot):
    """Строит и обновляет панель проверки ДЗ."""
    users = await get_all_users(active_only=True)
    kb = InlineKeyboardMarkup(inline_keyboard=[])

    if not users:
        text = "👨‍🏫 **Проверка ДЗ**\nАктивные ученики пока не зарегистрированы."
    else:
        text = "👨‍🏫 **Проверка ДЗ**\nНажмите ✅, чтобы отметить ДЗ как принятое.\nТекущий статус (✅ - сдано, ❌ - не сдано):"

        for u_id, name, score, hw_done, _ in users:
            if u_id == ADMIN_ID:
                continue

            status_text = "✅ Сдано" if hw_done == 1 else "❌ Не сдано"

            action_button = InlineKeyboardButton(
                text="❌ Отменить" if hw_done == 1 else "✅ Принять ДЗ",
                callback_data=f"check_hw_{u_id}_{0 if hw_done == 1 else 1}"
            )

            kb.inline_keyboard.append([
                InlineKeyboardButton(text=f"{name} ({status_text})", callback_data=f"ignore_hw_{u_id}"),
                action_button
            ])

        kb.inline_keyboard.append([
            InlineKeyboardButton(text="🔄 Сбросить статистику ДЗ", callback_data="reset_hw_confirm")
        ])

    if isinstance(message_or_query, Message):
        await message_or_query.answer(text, reply_markup=kb, parse_mode="Markdown")
    else:
        await bot.edit_message_text(
            chat_id=message_or_query.message.chat.id,
            message_id=message_or_query.message.message_id,
            text=text,
            reply_markup=kb,
            parse_mode="Markdown"
        )


async def draw_monitoring_panel(message_or_query: Message | CallbackQuery, bot: Bot):
    """Строит и обновляет панель мониторинга для блокировки/разблокировки."""
    users = await get_all_users(active_only=False)
    kb = InlineKeyboardMarkup(inline_keyboard=[])

    if not users:
        text = "👨‍🏫 **Мониторинг учеников**\nУченики пока не зарегистрированы."
    else:
        text = "👨‍🏫 **Мониторинг учеников (Управление доступом)**\nНажмите для смены статуса:"

        for u_id, name, score, hw_done, is_active in users:
            if u_id == ADMIN_ID:
                continue

            status_text = "🟢 Активен" if is_active == 1 else "🔴 Заблокирован"

            action_button = InlineKeyboardButton(
                text="❌ Заблокировать" if is_active == 1 else "🔓 Разблокировать",
                callback_data=f"monitor_toggle_{u_id}_{0 if is_active == 1 else 1}"
            )

            kb.inline_keyboard.append([
                InlineKeyboardButton(text=f"{name} ({status_text})", callback_data=f"ignore_monitor_{u_id}"),
                action_button
            ])

    if isinstance(message_or_query, Message):
        await message_or_query.answer(text, reply_markup=kb, parse_mode="Markdown")
    else:
        await bot.edit_message_text(
            chat_id=message_or_query.message.chat.id,
            message_id=message_or_query.message.message_id,
            text=text,
            reply_markup=kb,
            parse_mode="Markdown"
        )


# --- ХЕНДЛЕРЫ: ЗАПУСК И ОБЩИЕ ---

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, bot: Bot):
    user_id = message.from_user.id
    user = await get_user(user_id)

    if message.chat.type != 'private':
        # Игнорируем команду /start в группах
        return

    if user_id == ADMIN_ID:
        await message.answer("С возвращением, Учитель! 🧑‍🎓", reply_markup=admin_menu_kb())
        await redraw_score_panel(message, bot)  # Автоматически показываем Админ-панель баллов

    elif user and user[3] == 0:  # is_active находится по индексу 3
        await message.answer("❌ **Ваш доступ к боту заблокирован Учителем.**", parse_mode="Markdown")
        return

    elif not user:
        await message.answer("Привет! Как тебя зовут? (Напиши Фамилию и Имя)")
        await state.set_state(Registration.waiting_for_name)
    else:
        # При старте сразу показываем профиль
        profile_text, profile_kb = await get_user_profile_data(user_id)
        await message.answer(profile_text, reply_markup=student_menu_kb(), parse_mode="Markdown")

        # Отправляем дополнительно Inline-кнопку, если это профиль ученика
        if profile_kb:
            await message.answer("Управление профилем:", reply_markup=profile_kb)


# --- ХЕНДЛЕРЫ: ГРУППОВЫЕ КОМАНДЫ ---

@router.message(Command("stats"))
async def cmd_group_stats(message: Message):
    """Выводит статистику участников в любом чате (группа или ЛС)."""
    users = await get_leaderboard()

    # В группе всегда показываем только рейтинг учеников
    # В ЛС показываем рейтинг с пометкой Учителя
    is_admin_in_private = (message.from_user.id == ADMIN_ID) and (message.chat.type == 'private')

    text = format_leaderboard_text(users, is_admin=is_admin_in_private)

    await message.answer(text, parse_mode="HTML")


# --- ХЕНДЛЕРЫ: АДМИН-ПАНЕЛЬ (КНОПКИ МЕНЮ) ---

@router.message(F.text == "Админ-панель баллов 💰", lambda message: message.from_user.id == ADMIN_ID)
async def open_score_panel_handler(message: Message, bot: Bot):
    """Вызывает интерактивную панель для начисления баллов."""
    await redraw_score_panel(message, bot)


@router.message(F.text == "Проверить ДЗ 📝", lambda message: message.from_user.id == ADMIN_ID)
async def open_hw_check_panel_handler(message: Message, bot: Bot):
    """Вызывает интерактивную панель для проверки ДЗ."""
    await redraw_hw_check_panel(message, bot)


@router.message(F.text == "Мониторинг учеников 👥", lambda message: message.from_user.id == ADMIN_ID)
async def open_monitoring_panel_handler(message: Message, bot: Bot):
    """Вызывает интерактивную панель для управления доступом (бан/разбан)."""
    await draw_monitoring_panel(message, bot)


# ХЕНДЛЕР: Ограничивает срабатывание при произвольном тексте, не мешая кнопкам.
@router.message(
    F.text.not_in(["Проверить ДЗ 📝", "Админ-панель баллов 💰", "Мониторинг учеников 👥", "🏆 Таблица лидеров", "Отмена",
                   "👤 Мой профиль", "📤 Сдать ДЗ", "ℹ️ Приз месяца (Premium)", "⏳ Дней до приза"]),
    F.text,
    lambda message: message.from_user.id == ADMIN_ID and message.chat.type == 'private'  # Только в ЛС
)
async def admin_message_trigger(message: Message, bot: Bot):
    """Триггер для повторного вывода Админ-панели баллов при любом произвольном тексте от админа."""
    current_state = await dp.fsm.get_context(bot, message.from_user.id, message.chat.id).get_state()

    if current_state is None:
        await redraw_score_panel(message, bot)


# --- ХЕНДЛЕРЫ: ОБЩЕЕ МЕНЮ (ДЛЯ УЧЕНИКА И УЧИТЕЛЯ) ---

@router.message(F.text == "👤 Мой профиль", F.chat.type == 'private')  # Только в ЛС
async def show_user_profile(message: Message):
    """Выводит профиль текущего пользователя."""
    profile_text, profile_kb = await get_user_profile_data(message.from_user.id)
    if profile_text:
        await message.answer(profile_text, parse_mode="Markdown")
        if profile_kb:
            # Отправляем дополнительно Inline-кнопку, если это профиль ученика
            await message.answer("Управление профилем:", reply_markup=profile_kb)
    else:
        await message.answer("Ваш профиль не найден. Пожалуйста, начните с команды /start.")


@router.message(F.text == "🏆 Таблица лидеров", F.chat.type == 'private')  # Только в ЛС
async def show_leaderboard(message: Message):
    """Выводит читаемый список рейтинга для ученика и учителя (в ЛС)."""

    users = await get_leaderboard()
    is_admin = message.from_user.id == ADMIN_ID

    text = format_leaderboard_text(users, is_admin)

    await message.answer(text, parse_mode="HTML")


@router.message(F.text == "ℹ️ Приз месяца (Premium)")
async def show_prize_info(message: Message):
    text = (
        "<b>🌟 БИТВА ЗА ПРЕМИУМ! 🌟</b>\n\n"
        "Правила просты:\n"
        "1. Решай задачи на уроке.\n"
        "2. Сдавай домашку вовремя.\n"
        "3. Получай баллы от учителя.\n\n"
        "🎁 Ученик, набравший БОЛЬШЕ ВСЕХ очков в конце месяца, получит <b>Telegram Premium</b> на 1 месяц!\n\n"
        "Вперед к победе! 🚀"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(F.text == "⏳ Дней до приза")
async def cmd_prize_countdown(message: Message):
    """Показывает отсчет дней до конца месяца."""
    now = datetime.datetime.now()
    year = now.year
    month = now.month

    last_day = calendar.monthrange(year, month)[1]
    deadline = datetime.datetime(year, month, last_day, 23, 59, 59)
    remaining = deadline - now

    if remaining.total_seconds() < 0:
        # Если время уже прошло (конкурс закончился)
        response = "Конкурс этого месяца завершен! Жди объявления победителя и старта нового сезона. 🏆"
    else:
        days = remaining.days
        hours = remaining.seconds // 3600
        minutes = (remaining.seconds // 60) % 60

        response = (
            "⏳ **ОТСЧЕТ ДО ПРИЗА МЕСЯЦА!** ⏳\n\n"
            f"До конца ежемесячного конкурса осталось:\n"
            f"**{days}** дней, **{hours}** часов и **{minutes}** минут!\n\n"
            "Продолжай зарабатывать баллы, чтобы победить! 🚀"
        )

    await message.answer(response, parse_mode="Markdown")


# --- ХЕНДЛЕРЫ: РЕГИСТРАЦИЯ И СМЕНА ИМЕНИ ---

@router.message(Registration.waiting_for_name)
async def process_name(message: Message, state: FSMContext):
    if len(message.text) < 3:
        await message.answer("Пожалуйста, введи нормальное имя.")
        return
    await register_user(message.from_user.id, message.text)
    await state.clear()

    # После регистрации показываем профиль
    profile_text, profile_kb = await get_user_profile_data(message.from_user.id)
    await message.answer(profile_text, reply_markup=student_menu_kb(), parse_mode="Markdown")
    if profile_kb:
        await message.answer("Управление профилем:", reply_markup=profile_kb)


@router.callback_query(F.data == "change_name_request")
async def start_change_name_handler(callback: CallbackQuery, state: FSMContext):
    await callback.answer()  # Убираем "часики"
    user = await get_user(callback.from_user.id)

    if not user:
        await callback.message.answer("Сначала нужно зарегистрироваться! Нажми /start")
        return

    await callback.message.answer("Введи новое Имя и Фамилию:",
                                  reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Отмена")]],
                                                                   resize_keyboard=True))
    await state.set_state(Registration.waiting_for_new_name)


@router.message(Registration.waiting_for_new_name)
async def process_new_name(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        await message.answer("Смена имени отменена.", reply_markup=student_menu_kb())
        profile_text, profile_kb = await get_user_profile_data(message.from_user.id)
        if profile_kb:
            await message.answer("Управление профилем:", reply_markup=profile_kb)
        return

    if len(message.text) < 3:
        await message.answer("Слишком короткое имя. Попробуй еще раз.")
        return

    await update_user_name(message.from_user.id, message.text)
    await state.clear()

    profile_text, profile_kb = await get_user_profile_data(message.from_user.id)
    await message.answer(f"✅ Готово! Имя обновлено.\n{profile_text}", reply_markup=student_menu_kb(),
                         parse_mode="Markdown")
    if profile_kb:
        await message.answer("Управление профилем:", reply_markup=profile_kb)


# --- ХЕНДЛЕРЫ: СДАЧА ДЗ ---

@router.message(F.text == "📤 Сдать ДЗ")
async def start_homework(message: Message, state: FSMContext):
    await state.set_state(Homework.waiting_for_photo)
    await message.answer(
        "📸 Отправь фото домашнего задания.\nМожно отправить несколько фото по очереди.\nКогда закончишь, нажми 'Завершить'.",
        reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Завершить")]], resize_keyboard=True))


@router.message(Homework.waiting_for_photo, F.photo)
async def process_homework_photo(message: Message, bot: Bot):
    user = await get_user(message.from_user.id)
    name = user[0] if user else "Неизвестный"

    caption = f"📩 <b>ДЗ от ученика: {name} (ID: {message.from_user.id})</b>"
    try:
        await bot.send_photo(chat_id=ADMIN_ID, photo=message.photo[-1].file_id, caption=caption, parse_mode="HTML")
        await message.answer("Фото отправлено! Еще одно или жми 'Завершить'.")
    except Exception as e:
        await message.answer(f"Ошибка при отправке: {e}\nВозможно, у админа не запущен бот.")


@router.message(Homework.waiting_for_photo, F.text == "Завершить")
async def finish_homework(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("✅ Домашнее задание успешно отправлено учителю!", reply_markup=student_menu_kb())


# --- ХЕНДЛЕРЫ: АДМИН-ПАНЕЛЬ (CALLBACKS) ---

async def handle_fast_point_change(callback: CallbackQuery, bot: Bot, points: int):
    await callback.answer()
    user_id = int(callback.data.split("_")[1])
    new_score = await update_score(user_id, points)

    try:
        msg_text = f"🌟 Счет обновлен: **{points:+}** балл(а/ов)! 🎉\nТекущий счет: **{new_score}** 💥"
        await bot.send_message(user_id, msg_text, parse_mode="Markdown")
    except Exception:
        pass

    await redraw_score_panel(callback, bot)


@router.callback_query(F.data.startswith("fastadd_"))
async def fast_add_points_handler(callback: CallbackQuery, bot: Bot):
    await handle_fast_point_change(callback, bot, 1)


@router.callback_query(F.data.startswith("fastsub_"))
async def fast_subtract_points_handler(callback: CallbackQuery, bot: Bot):
    await handle_fast_point_change(callback, bot, -1)


@router.callback_query(F.data == "reset_score_confirm")
async def confirm_reset_score(callback: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="ДА, ОБНУЛИТЬ ВСЕ БАЛЛЫ", callback_data="reset_score_final")],
        [InlineKeyboardButton(text="Отмена", callback_data="score_cancel_reset")]
    ])
    await callback.message.edit_text(
        "⚠️ **ВНИМАНИЕ!** Вы уверены, что хотите обнулить баллы у всех учеников и начать новый сезон?", reply_markup=kb,
        parse_mode="Markdown")


@router.callback_query(F.data == "reset_score_final")
async def final_reset_score(callback: CallbackQuery, bot: Bot):
    await reset_all_scores()
    await callback.answer("Баллы сброшены!", show_alert=True)
    await redraw_score_panel(callback, bot)


@router.callback_query(F.data == "score_cancel_reset")
async def cancel_reset_score(callback: CallbackQuery, bot: Bot):
    await callback.answer("Сброс отменен.")
    await redraw_score_panel(callback, bot)


@router.callback_query(F.data == "reset_hw_confirm")
async def confirm_reset_hw(callback: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="ДА, СБРОСИТЬ СТАТУС ДЗ", callback_data="reset_hw_final")],
        [InlineKeyboardButton(text="Отмена", callback_data="hw_cancel_reset")]
    ])
    await callback.message.edit_text(
        "⚠️ **ВНИМАНИЕ!** Вы уверены, что хотите сбросить статус 'Сдано' у всех учеников?", reply_markup=kb,
        parse_mode="Markdown")


@router.callback_query(F.data == "reset_hw_final")
async def final_reset_hw(callback: CallbackQuery, bot: Bot):
    await reset_all_hw()
    await callback.answer("Статус ДЗ сброшен!", show_alert=True)
    await redraw_hw_check_panel(callback, bot)


@router.callback_query(F.data == "hw_cancel_reset")
async def cancel_reset_hw(callback: CallbackQuery, bot: Bot):
    await callback.answer("Сброс отменен.")
    await redraw_hw_check_panel(callback, bot)


@router.callback_query(F.data.startswith("check_hw_"))
async def handle_hw_check(callback: CallbackQuery, bot: Bot):
    await callback.answer()

    try:
        _, _, user_id, status = callback.data.split("_")
        user_id = int(user_id)
        status = int(status)
    except ValueError:
        return

    await set_hw_done(user_id, status)

    if status == 1:
        try:
            await bot.send_message(user_id, "✅ **Ваше ДЗ проверено и принято Учителем!**", parse_mode="Markdown")
        except Exception:
            pass

    await redraw_hw_check_panel(callback, bot)


@router.callback_query(F.data.startswith("monitor_toggle_"))
async def handle_user_status_toggle(callback: CallbackQuery, bot: Bot):
    await callback.answer()

    try:
        _, _, user_id, status = callback.data.split("_")
        user_id = int(user_id)
        status = int(status)
    except ValueError:
        return

    await set_user_status(user_id, status)

    if status == 0:
        try:
            await bot.send_message(user_id, "❌ **Ваш доступ к боту заблокирован Учителем.**", parse_mode="Markdown")
        except Exception:
            pass

    await draw_monitoring_panel(callback, bot)


# --- ХЕНДЛЕР: ИНТЕРАКТИВНЫЕ ОТВЕТЫ (ВСЕ СООБЩЕНИЯ) ---

@router.message(F.text)
async def handle_text_triggers(message: Message):
    """Отвечает на ключевые слова в сообщениях."""
    # Игнорируем ответы в ЛС админу, чтобы не мешать FSM или панелям
    if message.chat.type == 'private' and message.from_user.id == ADMIN_ID:
        return

    text = message.text.lower()

    for trigger, responses in TRIGGERS.items():
        if trigger in text:
            response = random.choice(responses)

            # Определяем тип ответа (текст или стикер)
            if response.startswith('CA'):
                await message.answer_sticker(sticker=response)
            else:
                await message.answer(response)

            # Отвечаем только на один триггер за раз и прекращаем
            break

        # --- ЗАПУСК ---


async def main():
    await init_db()
    # Указываем, что бот должен работать в ЛС и в группах
    bot = Bot(token=BOT_TOKEN)
    dp.allowed_updates = ['message', 'callback_query']
    try:
        print("Бот запущен!")
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())