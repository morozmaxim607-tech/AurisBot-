import asyncio
import os
import random
from datetime import datetime, timedelta, timezone

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
DB_PATH = os.getenv("DATABASE_PATH", "auris.db")
CURRENCY = os.getenv("CURRENCY_NAME", "aura coins")

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN / TELEGRAM_BOT_TOKEN в переменных FadeHost.")
if OWNER_ID <= 0:
    raise RuntimeError("Не задан OWNER_ID: укажи числовой Telegram ID владельца в FadeHost.")

bot = Bot(token=TOKEN)
dp = Dispatcher()


def utc_now():
    return datetime.now(timezone.utc).isoformat()


async def init_db():
    # Не использовать `await aiosqlite.connect(...)` перед `async with`:
    # это запускает worker thread дважды и вызывает RuntimeError.
    async with aiosqlite.connect(DB_PATH) as con:
        await con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                coins INTEGER NOT NULL DEFAULT 100,
                xp INTEGER NOT NULL DEFAULT 0,
                partner_id INTEGER,
                created_at TEXT NOT NULL
            )
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS cooldowns (
                user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                used_at TEXT NOT NULL,
                PRIMARY KEY(user_id, action)
            )
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS promo_codes (
                code TEXT PRIMARY KEY,
                reward INTEGER NOT NULL,
                max_uses INTEGER NOT NULL,
                uses INTEGER NOT NULL DEFAULT 0,
                expires_at TEXT,
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS promo_activations (
                code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                activated_at TEXT NOT NULL,
                PRIMARY KEY(code, user_id)
            )
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS marriages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                user_a INTEGER NOT NULL,
                user_b INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            )
        """)
        await con.commit()


async def ensure_user(user):
    async with aiosqlite.connect(DB_PATH) as con:
        await con.execute("""
            INSERT INTO users(user_id, username, first_name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name
        """, (user.id, user.username, user.first_name or "Игрок", utc_now()))
        await con.commit()


async def get_user(user_id):
    async with aiosqlite.connect(DB_PATH) as con:
        cur = await con.execute(
            "SELECT user_id, username, first_name, coins, xp, partner_id FROM users WHERE user_id=?",
            (user_id,)
        )
        return await cur.fetchone()


async def add_coins(user_id, amount):
    async with aiosqlite.connect(DB_PATH) as con:
        await con.execute(
            "UPDATE users SET coins=MAX(0, coins+?), xp=xp+? WHERE user_id=?",
            (amount, max(1, abs(amount) // 5), user_id)
        )
        await con.commit()


async def is_owner(user_id):
    return user_id == OWNER_ID


async def target_from_reply(message: Message):
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Ответь на сообщение пользователя этой командой.")
        return None
    return message.reply_to_message.from_user


@dp.message(Command("start"))
async def start(message: Message):
    if not message.from_user:
        return
    await ensure_user(message.from_user)
    await message.answer(
        "🌌 <b>AURIS BOT</b>\n\n"
        "Бот запущен! Здесь есть экономика, игры, отношения и промокоды.\n"
        "Напиши /help, чтобы увидеть команды.",
        parse_mode="HTML"
    )


@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "<b>🌌 AURIS BOT — команды</b>\n\n"
        "<b>Экономика</b>\n"
        "/profile — профиль\n/balance — баланс\n/daily — ежедневная награда\n"
        "/work — заработать\n/pay сумма — перевод (ответом на сообщение)\n/top — топ игроков\n\n"
        "<b>Промокоды</b>\n"
        "/promo КОД — активировать промокод\n\n"
        "<b>Игры</b>\n"
        "/dice — кубик\n/guess число — угадать число от 1 до 5\n"
        "/rps камень|ножницы|бумага — игра с ботом\n/quiz — викторина\n\n"
        "<b>Отношения</b>\n"
        "/marry — предложение брака (ответом на сообщение)\n"
        "/couple — посмотреть пару\n/divorce — развод\n/love — совместимость\n"
        "/kiss и /hug — действие (ответом на сообщение)\n\n"
        "<b>Команды владельца</b>\n"
        "/promo_create КОД СУММА КОЛИЧЕСТВО [ЧАСЫ] — создать промокод\n"
        "/promo_list — список промокодов\n/promo_delete КОД — удалить промокод\n"
        "/give СУММА — выдать монеты (ответом на сообщение)",
        parse_mode="HTML"
    )


@dp.message(Command("profile"))
async def profile(message: Message):
    await ensure_user(message.from_user)
    u = await get_user(message.from_user.id)
    partner_name = "нет"
    if u[5]:
        p = await get_user(u[5])
        partner_name = p[2] if p else "пользователь"
    await message.answer(
        f"👤 <b>{u[2]}</b>\n🆔 <code>{u[0]}</code>\n"
        f"💰 Баланс: <b>{u[3]}</b> {CURRENCY}\n⭐ Опыт: <b>{u[4]}</b>\n"
        f"❤️ Пара: <b>{partner_name}</b>",
        parse_mode="HTML"
    )


@dp.message(Command("balance"))
async def balance(message: Message):
    await ensure_user(message.from_user)
    u = await get_user(message.from_user.id)
    await message.answer(f"💰 Баланс: <b>{u[3]}</b> {CURRENCY}", parse_mode="HTML")


@dp.message(Command("daily"))
async def daily(message: Message):
    await ensure_user(message.from_user)
    now_dt = datetime.now(timezone.utc)
    async with aiosqlite.connect(DB_PATH) as con:
        cur = await con.execute(
            "SELECT used_at FROM cooldowns WHERE user_id=? AND action='daily'",
            (message.from_user.id,)
        )
        row = await cur.fetchone()
        if row and datetime.fromisoformat(row[0]) > now_dt - timedelta(hours=24):
            await message.answer("⏳ Ежедневная награда уже получена. Попробуй позже.")
            return
        await con.execute("""
            INSERT INTO cooldowns(user_id, action, used_at) VALUES (?, 'daily', ?)
            ON CONFLICT(user_id, action) DO UPDATE SET used_at=excluded.used_at
        """, (message.from_user.id, utc_now()))
        await con.execute(
            "UPDATE users SET coins=coins+100, xp=xp+10 WHERE user_id=?",
            (message.from_user.id,)
        )
        await con.commit()
    await message.answer(f"🎁 Ты получил 100 {CURRENCY} и 10 XP!")


@dp.message(Command("work"))
async def work(message: Message):
    await ensure_user(message.from_user)
    amount = random.randint(20, 80)
    await add_coins(message.from_user.id, amount)
    await message.answer(f"🧰 Ты поработал и заработал {amount} {CURRENCY}!")


@dp.message(Command("pay"))
async def pay(message: Message, command: CommandObject):
    await ensure_user(message.from_user)
    target = await target_from_reply(message)
    if not target:
        return
    if target.id == message.from_user.id:
        await message.answer("Нельзя переводить монеты самому себе.")
        return
    try:
        amount = int((command.args or "").strip())
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Использование: ответь на сообщение командой /pay 50")
        return
    await ensure_user(target)
    async with aiosqlite.connect(DB_PATH) as con:
        cur = await con.execute("SELECT coins FROM users WHERE user_id=?", (message.from_user.id,))
        row = await cur.fetchone()
        if not row or row[0] < amount:
            await message.answer("Недостаточно средств.")
            return
        await con.execute("UPDATE users SET coins=coins-? WHERE user_id=?", (amount, message.from_user.id))
        await con.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (amount, target.id))
        await con.commit()
    await message.answer(f"💸 Перевод {amount} {CURRENCY} пользователю {target.first_name} выполнен.")


@dp.message(Command("top"))
async def top(message: Message):
    async with aiosqlite.connect(DB_PATH) as con:
        cur = await con.execute("SELECT first_name, coins FROM users ORDER BY coins DESC LIMIT 10")
        rows = await cur.fetchall()
    if not rows:
        await message.answer("Пока игроков нет. Напиши /start.")
        return
    result = "🏆 <b>Топ игроков AURIS</b>\n\n"
    result += "\n".join(
        f"{i}. {name or 'Игрок'} — {coins} {CURRENCY}"
        for i, (name, coins) in enumerate(rows, 1)
    )
    await message.answer(result, parse_mode="HTML")


@dp.message(Command("dice"))
async def dice(message: Message):
    await ensure_user(message.from_user)
    sent = await bot.send_dice(message.chat.id, emoji="🎲")
    result = sent.dice.value
    if result >= 5:
        await add_coins(message.from_user.id, 20)
        await message.answer(f"🎉 Выпало {result}! Ты получил 20 {CURRENCY}.")
    else:
        await message.answer(f"🎲 Выпало {result}. Повезёт в следующий раз!")


@dp.message(Command("guess"))
async def guess(message: Message, command: CommandObject):
    await ensure_user(message.from_user)
    try:
        n = int((command.args or "").strip())
        if n not in range(1, 6):
            raise ValueError
    except ValueError:
        await message.answer("Напиши /guess число от 1 до 5.")
        return
    answer = random.randint(1, 5)
    if n == answer:
        await add_coins(message.from_user.id, 50)
        await message.answer(f"🎯 Верно! Было {answer}. +50 {CURRENCY}.")
    else:
        await message.answer(f"Не угадал! Было {answer}.")


@dp.message(Command("rps"))
async def rps(message: Message, command: CommandObject):
    await ensure_user(message.from_user)
    choice = (command.args or "").strip().lower()
    options = ["камень", "ножницы", "бумага"]
    if choice not in options:
        await message.answer("Использование: /rps камень, /rps ножницы или /rps бумага")
        return
    bot_choice = random.choice(options)
    if choice == bot_choice:
        result = "Ничья!"
    elif (choice, bot_choice) in [
        ("камень", "ножницы"), ("ножницы", "бумага"), ("бумага", "камень")
    ]:
        result = f"Ты победил! +30 {CURRENCY}."
        await add_coins(message.from_user.id, 30)
    else:
        result = "Я победил!"
    await message.answer(f"Ты: {choice}\nAURIS: {bot_choice}\n\n{result}")


QUIZ = [
    ("Сколько будет 7 × 8?", ["54", "56", "64"], 1),
    ("Какая планета известна как Красная планета?", ["Венера", "Марс", "Юпитер"], 1),
    ("Сколько дней в високосном году?", ["365", "366", "367"], 1),
]


@dp.message(Command("quiz"))
async def quiz(message: Message):
    await ensure_user(message.from_user)
    q, opts, correct = random.choice(QUIZ)
    kb = InlineKeyboardBuilder()
    for i, opt in enumerate(opts):
        kb.button(text=opt, callback_data=f"quiz:{i}:{correct}:{message.from_user.id}")
    kb.adjust(1)
    await message.answer(f"🧠 <b>Викторина</b>\n{q}", reply_markup=kb.as_markup(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("quiz:"))
async def quiz_answer(call: CallbackQuery):
    _, chosen, correct, owner = call.data.split(":")
    if call.from_user.id != int(owner):
        await call.answer("Этот вопрос предназначен другому игроку.", show_alert=True)
        return
    if chosen == correct:
        await add_coins(call.from_user.id, 25)
        await call.message.edit_text("✅ Правильно! +25 монет.")
    else:
        await call.message.edit_text("❌ Неправильно. Попробуй ещё раз в следующий раз.")
    await call.answer()


@dp.message(Command("love"))
async def love(message: Message):
    await message.answer(f"💘 Совместимость сегодня: {random.randint(1, 100)}%")


@dp.message(Command("kiss"))
async def kiss(message: Message):
    target = await target_from_reply(message)
    if target:
        await message.answer(f"💋 {message.from_user.first_name} отправляет поцелуй {target.first_name}!")


@dp.message(Command("hug"))
async def hug(message: Message):
    target = await target_from_reply(message)
    if target:
        await message.answer(f"🤗 {message.from_user.first_name} обнимает {target.first_name}!")


@dp.message(Command("marry"))
async def marry(message: Message):
    await ensure_user(message.from_user)
    target = await target_from_reply(message)
    if not target:
        return
    if target.id == message.from_user.id:
        await message.answer("Нельзя заключить брак с самим собой 🙂")
        return
    await ensure_user(target)
    a, b = sorted([message.from_user.id, target.id])
    async with aiosqlite.connect(DB_PATH) as con:
        cur = await con.execute("SELECT partner_id FROM users WHERE user_id IN (?, ?)", (a, b))
        rows = await cur.fetchall()
        if any(row[0] for row in rows):
            await message.answer("Один из пользователей уже состоит в отношениях.")
            return
        cur = await con.execute(
            "SELECT id FROM marriages WHERE chat_id=? AND user_a=? AND user_b=? AND status='pending'",
            (message.chat.id, a, b)
        )
        if await cur.fetchone():
            await message.answer("Предложение этой паре уже отправлено.")
            return
        await con.execute(
            "INSERT INTO marriages(chat_id,user_a,user_b,status,created_at) VALUES(?,?,?,'pending',?)",
            (message.chat.id, a, b, utc_now())
        )
        await con.commit()
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="💍 Да, согласен(на)", callback_data=f"marry_yes:{a}:{b}"),
        InlineKeyboardButton(text="❌ Нет", callback_data=f"marry_no:{a}:{b}")
    ]])
    await message.answer(
        f"💍 {target.first_name}, пользователь {message.from_user.first_name} предлагает тебе виртуальный брак!",
        reply_markup=kb
    )


@dp.callback_query(F.data.startswith("marry_"))
async def marry_callback(call: CallbackQuery):
    action, a_s, b_s = call.data.split(":")
    a, b = int(a_s), int(b_s)
    if call.from_user.id not in (a, b):
        await call.answer("Это предложение не для тебя.", show_alert=True)
        return
    async with aiosqlite.connect(DB_PATH) as con:
        cur = await con.execute(
            "SELECT status FROM marriages WHERE user_a=? AND user_b=? AND status='pending' ORDER BY id DESC LIMIT 1",
            (a, b)
        )
        if not await cur.fetchone():
            await call.answer("Предложение уже неактивно.", show_alert=True)
            return
        if action == "marry_no":
            await con.execute(
                "UPDATE marriages SET status='rejected' WHERE user_a=? AND user_b=? AND status='pending'",
                (a, b)
            )
            await con.commit()
            await call.message.edit_text("💔 Предложение отклонено.")
        else:
            if call.from_user.id != b:
                await call.answer("Принять предложение может только тот, кому его отправили.", show_alert=True)
                return
            cur = await con.execute("SELECT partner_id FROM users WHERE user_id IN (?, ?)", (a, b))
            rows = await cur.fetchall()
            if any(row[0] for row in rows):
                await call.answer("Кто-то уже состоит в отношениях.", show_alert=True)
                return
            await con.execute("UPDATE users SET partner_id=? WHERE user_id=?", (b, a))
            await con.execute("UPDATE users SET partner_id=? WHERE user_id=?", (a, b))
            await con.execute(
                "UPDATE marriages SET status='accepted' WHERE user_a=? AND user_b=? AND status='pending'",
                (a, b)
            )
            await con.commit()
            await call.message.edit_text("💞 Поздравляем! Теперь вы виртуальная пара AURIS.")
    await call.answer()


@dp.message(Command("couple"))
async def couple(message: Message):
    await ensure_user(message.from_user)
    u = await get_user(message.from_user.id)
    if not u[5]:
        await message.answer("❤️ У тебя пока нет пары. Ответь на сообщение пользователя командой /marry.")
        return
    p = await get_user(u[5])
    await message.answer(f"💞 Ваша пара: {p[2] if p else 'пользователь'}")


@dp.message(Command("divorce"))
async def divorce(message: Message):
    await ensure_user(message.from_user)
    u = await get_user(message.from_user.id)
    if not u[5]:
        await message.answer("Ты не состоишь в отношениях.")
        return
    partner = u[5]
    async with aiosqlite.connect(DB_PATH) as con:
        await con.execute(
            "UPDATE users SET partner_id=NULL WHERE user_id IN (?, ?)",
            (message.from_user.id, partner)
        )
        await con.commit()
    await message.answer("💔 Вы больше не состоите в виртуальном браке.")


@dp.message(Command("promo"))
async def promo_redeem(message: Message, command: CommandObject):
    if not message.from_user:
        return
    await ensure_user(message.from_user)
    code = (command.args or "").strip().upper()
    if not code:
        await message.answer("Использование: /promo КОД")
        return
    async with aiosqlite.connect(DB_PATH) as con:
        cur = await con.execute(
            "SELECT reward, max_uses, uses, expires_at FROM promo_codes WHERE code=?",
            (code,)
        )
        row = await cur.fetchone()
        if not row:
            await message.answer("❌ Такой промокод не найден.")
            return
        reward, max_uses, uses, expires_at = row
        if uses >= max_uses:
            await message.answer("❌ Лимит активаций этого промокода исчерпан.")
            return
        if expires_at and datetime.fromisoformat(expires_at) <= datetime.now(timezone.utc):
            await message.answer("⌛ Срок действия промокода истёк.")
            return
        cur = await con.execute(
            "SELECT 1 FROM promo_activations WHERE code=? AND user_id=?",
            (code, message.from_user.id)
        )
        if await cur.fetchone():
            await message.answer("Ты уже активировал этот промокод.")
            return
        await con.execute(
            "INSERT INTO promo_activations(code,user_id,activated_at) VALUES(?,?,?)",
            (code, message.from_user.id, utc_now())
        )
        await con.execute("UPDATE promo_codes SET uses=uses+1 WHERE code=?", (code,))
        await con.execute(
            "UPDATE users SET coins=coins+?, xp=xp+? WHERE user_id=?",
            (reward, max(1, reward // 10), message.from_user.id)
        )
        await con.commit()
    await message.answer(f"🎉 Промокод активирован! Начислено {reward} {CURRENCY}.")


@dp.message(Command("promo_create"))
async def promo_create(message: Message, command: CommandObject):
    if not await is_owner(message.from_user.id):
        await message.answer("⛔ Команда доступна только владельцу.")
        return
    parts = (command.args or "").split()
    if len(parts) not in (3, 4):
        await message.answer("Формат: /promo_create КОД НАГРАДА КОЛИЧЕСТВО [СРОК_В_ЧАСАХ]")
        return
    code = parts[0].upper()
    if not code.isalnum() or len(code) > 32:
        await message.answer("Код должен содержать до 32 латинских букв или цифр без пробелов.")
        return
    try:
        reward = int(parts[1])
        max_uses = int(parts[2])
        hours = int(parts[3]) if len(parts) == 4 else 0
        if reward <= 0 or max_uses <= 0 or hours < 0:
            raise ValueError
    except ValueError:
        await message.answer("Награда и количество должны быть положительными числами; часы — 0 или больше.")
        return
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat() if hours else None
    try:
        async with aiosqlite.connect(DB_PATH) as con:
            await con.execute(
                "INSERT INTO promo_codes(code,reward,max_uses,expires_at,created_by,created_at) VALUES(?,?,?,?,?,?)",
                (code, reward, max_uses, expires_at, OWNER_ID, utc_now())
            )
            await con.commit()
    except aiosqlite.IntegrityError:
        await message.answer("Такой промокод уже существует.")
        return
    await message.answer(
        f"✅ Промокод <code>{code}</code> создан.\n"
        f"Награда: {reward} {CURRENCY}\nАктиваций: {max_uses}\n"
        f"Срок: {'без ограничения' if not hours else str(hours) + ' ч.'}",
        parse_mode="HTML"
    )


@dp.message(Command("promo_list"))
async def promo_list(message: Message):
    if not await is_owner(message.from_user.id):
        await message.answer("⛔ Команда доступна только владельцу.")
        return
    async with aiosqlite.connect(DB_PATH) as con:
        cur = await con.execute(
            "SELECT code,reward,uses,max_uses,expires_at FROM promo_codes ORDER BY created_at DESC LIMIT 30"
        )
        rows = await cur.fetchall()
    if not rows:
        await message.answer("Промокодов пока нет.")
        return
    lines = []
    for code, reward, uses, maximum, expiry in rows:
        lines.append(f"• <code>{code}</code> — {reward} {CURRENCY}, {uses}/{maximum}" +
                     (f", до {expiry[:16]}" if expiry else ""))
    await message.answer("🎟 <b>Промокоды</b>\n\n" + "\n".join(lines), parse_mode="HTML")


@dp.message(Command("promo_delete"))
async def promo_delete(message: Message, command: CommandObject):
    if not await is_owner(message.from_user.id):
        await message.answer("⛔ Команда доступна только владельцу.")
        return
    code = (command.args or "").strip().upper()
    if not code:
        await message.answer("Использование: /promo_delete КОД")
        return
    async with aiosqlite.connect(DB_PATH) as con:
        await con.execute("DELETE FROM promo_activations WHERE code=?", (code,))
        cur = await con.execute("DELETE FROM promo_codes WHERE code=?", (code,))
        await con.commit()
        deleted = cur.rowcount
    await message.answer("✅ Промокод удалён." if deleted else "Такой промокод не найден.")


@dp.message(Command("give"))
async def give(message: Message, command: CommandObject):
    if not await is_owner(message.from_user.id):
        await message.answer("⛔ Команда доступна только владельцу.")
        return
    target = await target_from_reply(message)
    if not target:
        return
    try:
        amount = int((command.args or "").strip())
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Использование: ответь на сообщение командой /give 500")
        return
    await ensure_user(target)
    await add_coins(target.id, amount)
    await message.answer(f"✅ Выдано {amount} {CURRENCY} пользователю {target.first_name}.")


async def main():
    await init_db()
    print("AURIS is running...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
