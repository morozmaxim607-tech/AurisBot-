import asyncio
import os
import random
from datetime import datetime, timedelta, timezone

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
DB_PATH = os.getenv("DATABASE_PATH", "auris.db")
CURRENCY = os.getenv("CURRENCY_NAME", "aura coins")

if not TOKEN or TOKEN.startswith("PASTE_"):
    raise RuntimeError("Set BOT_TOKEN in your .env file. Never share your token publicly.")

bot = Bot(TOKEN)
dp = Dispatcher()

TIERS = {
    "0": ("Aura 0", "Free", 0),
    "99": ("Aura 99", "Premium", 99),
    "999": ("Aura 999", "Elite", 999),
    "9999": ("Aura 9999", "GOD", 9999),
}

async def db():
    return await aiosqlite.connect(DB_PATH)

async def init_db():
    async with await db() as con:
        await con.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            coins INTEGER NOT NULL DEFAULT 100,
            xp INTEGER NOT NULL DEFAULT 0,
            tier TEXT NOT NULL DEFAULT '0',
            tier_until TEXT,
            partner_id INTEGER,
            created_at TEXT NOT NULL
        )""")
        await con.execute("""
        CREATE TABLE IF NOT EXISTS warnings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            admin_id INTEGER NOT NULL,
            reason TEXT,
            created_at TEXT NOT NULL
        )""")
        await con.execute("""
        CREATE TABLE IF NOT EXISTS marriages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            user_a INTEGER NOT NULL,
            user_b INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            UNIQUE(chat_id, user_a, user_b)
        )""")
        await con.execute("""
        CREATE TABLE IF NOT EXISTS game_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            game TEXT NOT NULL,
            result TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")
        await con.commit()

def now():
    return datetime.now(timezone.utc).isoformat()

async def ensure_user(user):
    async with await db() as con:
        await con.execute("""
        INSERT INTO users(user_id, username, first_name, created_at)
        VALUES(?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET
          username=excluded.username, first_name=excluded.first_name
        """, (user.id, user.username, user.first_name, now()))
        await con.commit()

async def get_user(user_id):
    async with await db() as con:
        cur = await con.execute("SELECT user_id, username, first_name, coins, xp, tier, tier_until, partner_id, created_at FROM users WHERE user_id=?", (user_id,))
        return await cur.fetchone()

async def change_coins(user_id, amount):
    async with await db() as con:
        await con.execute("UPDATE users SET coins=MAX(0, coins+?), xp=MAX(0, xp+?) WHERE user_id=?", (amount, max(1, abs(amount)//5), user_id))
        await con.commit()

async def is_admin(message: Message):
    if message.from_user and message.from_user.id == OWNER_ID:
        return True
    if not message.chat or message.chat.type == "private":
        return False
    try:
        member = await bot.get_chat_member(message.chat.id, message.from_user.id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False

async def target_from_reply(message: Message):
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Ответь на сообщение пользователя этой командой.")
        return None
    return message.reply_to_message.from_user

@dp.message(Command("start"))
async def start(message: Message):
    await ensure_user(message.from_user)
    await message.answer(
        "🌌 <b>AURA X</b>\n\n"
        "Универсальный бот: модерация, игры, экономика и отношения.\n"
        "Напиши /help, чтобы увидеть команды.",
        parse_mode="HTML"
    )

@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "<b>🌌 AURA X — команды</b>\n\n"
        "<b>Профиль и экономика</b>\n"
        "/profile — профиль\n/balance — баланс\n/daily — ежедневный бонус\n"
        "/work — заработать\n/pay сумма — перевод (ответом на сообщение)\n"
        "/top — богатейшие игроки\n\n"
        "<b>Игры</b>\n/dice — кубик\n/guess число — угадай число от 1 до 5\n"
        "/rps камень|ножницы|бумага — дуэль с ботом\n/quiz — вопрос-викторина\n\n"
        "<b>Отношения</b>\n/marry — предложить брак (ответом на сообщение)\n"
        "/couple — посмотреть пару\n/divorce — развод\n/love — случайная совместимость\n"
        "/kiss и /hug — виртуальные действия (ответом на сообщение)\n\n"
        "<b>Модерация (админы групп)</b>\n"
        "/ban /unban /kick /mute /unmute /warn /warnings /rules\n\n"
        "<b>Подписки</b>\n/subscriptions — тарифы\n\n"
        "Команды модерации требуют прав администратора. Боту также нужны соответствующие права.",
        parse_mode="HTML"
    )

@dp.message(Command("profile"))
async def profile(message: Message):
    await ensure_user(message.from_user)
    u = await get_user(message.from_user.id)
    tier = TIERS.get(u[5], TIERS["0"])[0]
    partner = "нет"
    if u[7]:
        p = await get_user(u[7])
        partner = (p[2] if p else "пользователь")
    await message.answer(
        f"👤 <b>{u[2]}</b>\n"
        f"🆔 <code>{u[0]}</code>\n"
        f"💰 Баланс: <b>{u[3]}</b> {CURRENCY}\n"
        f"⭐ Опыт: <b>{u[4]}</b>\n"
        f"👑 Подписка: <b>{tier}</b>\n"
        f"❤️ Пара: <b>{partner}</b>",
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
    # A simple per-user daily cooldown stored in a separate table.
    async with await db() as con:
        await con.execute("""CREATE TABLE IF NOT EXISTS cooldowns(user_id INTEGER, action TEXT, used_at TEXT, PRIMARY KEY(user_id, action))""")
        cur = await con.execute("SELECT used_at FROM cooldowns WHERE user_id=? AND action='daily'", (message.from_user.id,))
        row = await cur.fetchone()
        if row and datetime.fromisoformat(row[0]) > datetime.now(timezone.utc) - timedelta(hours=24):
            await message.answer("⏳ Ежедневный бонус уже получен. Попробуй позже.")
            return
        await con.execute("INSERT INTO cooldowns VALUES(?,?,?) ON CONFLICT(user_id,action) DO UPDATE SET used_at=excluded.used_at", (message.from_user.id, "daily", now()))
        await con.execute("UPDATE users SET coins=coins+100, xp=xp+10 WHERE user_id=?", (message.from_user.id,))
        await con.commit()
    await message.answer(f"🎁 Ты получил 100 {CURRENCY} и 10 XP!")

@dp.message(Command("work"))
async def work(message: Message):
    await ensure_user(message.from_user)
    amount = random.randint(20, 80)
    await change_coins(message.from_user.id, amount)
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
    async with await db() as con:
        cur = await con.execute("SELECT coins FROM users WHERE user_id=?", (message.from_user.id,))
        row = await cur.fetchone()
        if not row or row[0] < amount:
            await message.answer("Недостаточно средств.")
            return
        await con.execute("UPDATE users SET coins=coins-? WHERE user_id=?", (amount, message.from_user.id))
        await con.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (amount, target.id))
        await con.commit()
    await message.answer(f"💸 Перевод выполнен: {amount} {CURRENCY} пользователю {target.first_name}.")

@dp.message(Command("top"))
async def top(message: Message):
    async with await db() as con:
        cur = await con.execute("SELECT first_name, coins FROM users ORDER BY coins DESC LIMIT 10")
        rows = await cur.fetchall()
    text = "🏆 <b>Топ богачей AURIS</b>\n\n"
    text += "\n".join(f"{i}. {name or 'Игрок'} — {coins} {CURRENCY}" for i, (name, coins) in enumerate(rows, 1))
    await message.answer(text, parse_mode="HTML")

@dp.message(Command("dice"))
async def dice(message: Message):
    await ensure_user(message.from_user)
    result = random.randint(1, 6)
    await bot.send_dice(message.chat.id, emoji="🎲")
    if result >= 5:
        await change_coins(message.from_user.id, 20)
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
        await change_coins(message.from_user.id, 50)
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
    elif (choice, bot_choice) in [("камень", "ножницы"), ("ножницы", "бумага"), ("бумага", "камень")]:
        result = "Ты победил! +30 монет."
        await change_coins(message.from_user.id, 30)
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
        await change_coins(call.from_user.id, 25)
        await call.message.edit_text("✅ Правильно! +25 монет.")
    else:
        await call.message.edit_text("❌ Неправильно. Попробуй ещё раз в следующий раз.")
    await call.answer()

@dp.message(Command("love"))
async def love(message: Message):
    await message.answer(f"💘 Совместимость сегодня: {random.randint(1,100)}%")

@dp.message(Command("kiss"))
async def kiss(message: Message):
    target = await target_from_reply(message)
    if target:
        await message.answer(f"💋 {message.from_user.first_name} отправляет воздушный поцелуй {target.first_name}!")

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
    async with await db() as con:
        cur = await con.execute("SELECT partner_id FROM users WHERE user_id IN (?,?)", (a, b))
        rows = await cur.fetchall()
        if any(r[0] for r in rows):
            await message.answer("Один из пользователей уже состоит в отношениях.")
            return
        await con.execute("INSERT OR IGNORE INTO marriages(chat_id,user_a,user_b,status,created_at) VALUES(?,?,?,'pending',?)", (message.chat.id, a, b, now()))
        await con.commit()
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="💍 Да, согласен(на)", callback_data=f"marry_yes:{a}:{b}:{message.chat.id}"),
        InlineKeyboardButton(text="❌ Нет", callback_data=f"marry_no:{a}:{b}")
    ]])
    await message.answer(f"💍 {target.first_name}, пользователь {message.from_user.first_name} предлагает тебе заключить виртуальный брак!", reply_markup=kb)

@dp.callback_query(F.data.startswith("marry_"))
async def marry_callback(call: CallbackQuery):
    parts = call.data.split(":")
    action, a, b = parts[0], int(parts[1]), int(parts[2])
    if call.from_user.id not in (a, b):
        await call.answer("Это предложение не для тебя.", show_alert=True)
        return
    if action == "marry_no":
        async with await db() as con:
            await con.execute("UPDATE marriages SET status='rejected' WHERE user_a=? AND user_b=? AND status='pending'", (a,b))
            await con.commit()
        await call.message.edit_text("💔 Предложение отклонено.")
    else:
        if call.from_user.id not in (a,b):
            return
        async with await db() as con:
            cur = await con.execute("SELECT partner_id FROM users WHERE user_id IN (?,?)", (a,b))
            rows = await cur.fetchall()
            if any(r[0] for r in rows):
                await call.answer("Кто-то уже состоит в отношениях.", show_alert=True)
                return
            await con.execute("UPDATE users SET partner_id=? WHERE user_id=?", (b,a))
            await con.execute("UPDATE users SET partner_id=? WHERE user_id=?", (a,b))
            await con.execute("UPDATE marriages SET status='accepted' WHERE user_a=? AND user_b=? AND status='pending'", (a,b))
            await con.commit()
        await call.message.edit_text("💞 Поздравляем! Теперь вы виртуальная пара AURIS.")
    await call.answer()

@dp.message(Command("couple"))
async def couple(message: Message):
    await ensure_user(message.from_user)
    u = await get_user(message.from_user.id)
    if not u[7]:
        await message.answer("❤️ У тебя пока нет пары. Ответь на сообщение пользователя командой /marry.")
        return
    p = await get_user(u[7])
    await message.answer(f"💞 Ваша пара: {p[2] if p else 'пользователь'}")

@dp.message(Command("divorce"))
async def divorce(message: Message):
    await ensure_user(message.from_user)
    u = await get_user(message.from_user.id)
    if not u[7]:
        await message.answer("Ты не состоишь в отношениях.")
        return
    partner = u[7]
    async with await db() as con:
        await con.execute("UPDATE users SET partner_id=NULL WHERE user_id IN (?,?)", (message.from_user.id, partner))
        await con.commit()
    await message.answer("💔 Вы больше не состоите в виртуальном браке.")

@dp.message(Command("subscriptions"))
async def subscriptions(message: Message):
    text = (
        "👑 <b>Подписки AURIS</b>\n\n"
        "🆓 <b>Aura 0</b> — бесплатно: базовые функции.\n"
        "💎 <b>Aura 99</b> — Premium: дополнительные бонусы и оформление.\n"
        "🔥 <b>Aura 999</b> — Elite: расширенные возможности.\n"
        "🌌 <b>Aura 9999</b> — GOD: максимальный статус.\n\n"
        "Цены, валюта и срок действия настраиваются владельцем. "
        "Покупка пока не подключена: для реальных платежей нужно настроить платёжного провайдера."
    )
    await message.answer(text, parse_mode="HTML")

@dp.message(Command("setsub"))
async def setsub(message: Message, command: CommandObject):
    if not message.from_user or message.from_user.id != OWNER_ID:
        await message.answer("⛔ Команда доступна только владельцу.")
        return
    target = await target_from_reply(message)
    if not target:
        return
    tier = (command.args or "").strip()
    if tier not in TIERS:
        await message.answer("Использование: ответь на пользователя /setsub 0|99|999|9999")
        return
    await ensure_user(target)
    async with await db() as con:
        await con.execute("UPDATE users SET tier=? WHERE user_id=?", (tier, target.id))
        await con.commit()
    await message.answer(f"✅ Пользователю установлен тариф {TIERS[tier][0]}.")

@dp.message(Command("rules"))
async def rules(message: Message):
    await message.answer("📜 Правила группы: уважайте участников, не спамьте и соблюдайте правила администрации.")

@dp.message(Command("warn"))
async def warn(message: Message, command: CommandObject):
    if not await is_admin(message):
        await message.answer("⛔ Только администраторы группы могут использовать эту команду.")
        return
    target = await target_from_reply(message)
    if not target:
        return
    reason = command.args or "Причина не указана"
    async with await db() as con:
        await con.execute("INSERT INTO warnings(chat_id,user_id,admin_id,reason,created_at) VALUES(?,?,?,?,?)", (message.chat.id,target.id,message.from_user.id,reason,now()))
        cur = await con.execute("SELECT COUNT(*) FROM warnings WHERE chat_id=? AND user_id=?", (message.chat.id,target.id))
        count = (await cur.fetchone())[0]
        await con.commit()
    await message.answer(f"⚠️ {target.first_name} получил предупреждение ({count}/3).\nПричина: {reason}")
    if count >= 3:
        try:
            await bot.ban_chat_member(message.chat.id, target.id)
            await message.answer("🔨 Автоматический бан: достигнут лимит 3 предупреждений.")
        except Exception:
            await message.answer("Не удалось автоматически заблокировать пользователя. Проверь права бота.")

@dp.message(Command("warnings"))
async def warnings(message: Message):
    target = await target_from_reply(message)
    if not target:
        return
    if not await is_admin(message):
        await message.answer("⛔ Только администраторы.")
        return
    async with await db() as con:
        cur = await con.execute("SELECT reason, created_at FROM warnings WHERE chat_id=? AND user_id=? ORDER BY id DESC LIMIT 10", (message.chat.id,target.id))
        rows = await cur.fetchall()
    if not rows:
        await message.answer("Предупреждений нет.")
    else:
        await message.answer("⚠️ Предупреждения:\n" + "\n".join(f"• {r[0]} ({r[1][:10]})" for r in rows))

@dp.message(Command("ban"))
async def ban(message: Message):
    if not await is_admin(message):
        await message.answer("⛔ Только администраторы.")
        return
    target = await target_from_reply(message)
    if not target:
        return
    try:
        await bot.ban_chat_member(message.chat.id, target.id)
        await message.answer(f"🔨 {target.first_name} заблокирован.")
    except Exception as e:
        await message.answer(f"Не удалось выполнить бан. Проверь права бота. ({type(e).__name__})")

@dp.message(Command("unban"))
async def unban(message: Message):
    if not await is_admin(message):
        await message.answer("⛔ Только администраторы.")
        return
    target = await target_from_reply(message)
    if not target:
        return
    try:
        await bot.unban_chat_member(message.chat.id, target.id, only_if_banned=True)
        await message.answer(f"✅ {target.first_name} разблокирован.")
    except Exception:
        await message.answer("Не удалось выполнить разблокировку. Проверь права бота.")

@dp.message(Command("kick"))
async def kick(message: Message):
    if not await is_admin(message):
        await message.answer("⛔ Только администраторы.")
        return
    target = await target_from_reply(message)
    if not target:
        return
    try:
        await bot.ban_chat_member(message.chat.id, target.id)
        await bot.unban_chat_member(message.chat.id, target.id, only_if_banned=True)
        await message.answer(f"👢 {target.first_name} исключён.")
    except Exception:
        await message.answer("Не удалось исключить пользователя. Проверь права бота.")

@dp.message(Command("mute"))
async def mute(message: Message, command: CommandObject):
    if not await is_admin(message):
        await message.answer("⛔ Только администраторы.")
        return
    target = await target_from_reply(message)
    if not target:
        return
    args = (command.args or "10").split()
    try:
        minutes = max(1, min(int(args[0]), 10080))
    except ValueError:
        minutes = 10
    from aiogram.types import ChatPermissions
    until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    try:
        await bot.restrict_chat_member(
            message.chat.id, target.id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=until
        )
        await message.answer(f"🔇 {target.first_name} получил мут на {minutes} мин.")
    except Exception:
        await message.answer("Не удалось выдать мут. Проверь права бота.")

@dp.message(Command("unmute"))
async def unmute(message: Message):
    if not await is_admin(message):
        await message.answer("⛔ Только администраторы.")
        return
    target = await target_from_reply(message)
    if not target:
        return
    from aiogram.types import ChatPermissions
    try:
        await bot.restrict_chat_member(
            message.chat.id, target.id,
            permissions=ChatPermissions(
                can_send_messages=True, can_send_audios=True, can_send_documents=True,
                can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
                can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True,
                can_add_web_page_previews=True
            )
        )
        await message.answer(f"🔊 Мут снят с {target.first_name}.")
    except Exception:
        await message.answer("Не удалось снять мут. Проверь права бота.")

async def main():
    await init_db()
    print("AURIS is running...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
