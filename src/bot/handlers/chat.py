"""
Главный хендлер: поиск партнёра, чат, инициатива, завершение.
"""
from __future__ import annotations

import asyncio
import random
import time

from aiogram import Bot, F, Router
from aiogram.enums import ChatAction
from aiogram.types import CallbackQuery, Message

from src.bot.handlers.age_gate import has_consent
from src.bot.handlers.commands import (
    chatting_kb,
    idle_kb,
    searching_kb,
    show_idle_menu,
)
from src.personas.catalog import build_full_prompt
from src.services.openrouter import OpenRouterClient, OpenRouterError
from src.services.session import SessionManager, State, pick_persona, search_delay
from src.utils.logger import get_logger
from src.utils.text import split_messages, strip_asterisks, typing_pause

logger = get_logger(__name__)
router = Router(name="chat")


# ============== helpers ==============

async def _send_typing(bot: Bot, chat_id: int, seconds: float) -> None:
    elapsed = 0.0
    while elapsed < seconds:
        try:
            await bot.send_chat_action(chat_id, ChatAction.TYPING)
        except Exception:  # noqa: BLE001
            pass
        chunk = min(4.0, seconds - elapsed)
        await asyncio.sleep(chunk)
        elapsed += chunk


def _clean(text: str, persona_name: str = "") -> str:
    text = text.strip()
    for p in (f"{persona_name}:", f"{persona_name} —", f"{persona_name} -"):
        if p and text.startswith(p):
            text = text[len(p):].lstrip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in '"«':
        text = text[1:-1].strip()
    return strip_asterisks(text) or "…"


async def _stream_messages(bot: Bot, chat_id: int, text: str) -> None:
    parts = split_messages(text, max_parts=6)
    for part in parts:
        await _send_typing(bot, chat_id, typing_pause(part))
        try:
            await bot.send_message(chat_id, part)
        except Exception as e:  # noqa: BLE001
            logger.warning("send_message failed: %s", e)
            return


# ============== поиск и матч ==============

@router.callback_query(F.data == "act:search")
async def cb_search(cb: CallbackQuery, bot: Bot, sm: SessionManager) -> None:
    if not has_consent(cb.from_user.id):
        await cb.answer("Сначала /start", show_alert=True)
        return

    s = sm.get(cb.from_user.id)
    if s.state == State.SEARCHING:
        await cb.answer("Уже ищу 🔍")
        return
    if s.state == State.CHATTING:
        await cb.answer("Сначала заверши текущий чат", show_alert=True)
        return

    sm.start_search(cb.from_user.id)
    try:
        await cb.message.edit_text(
            "🔍 <b>Ищу собеседницу…</b>\n\n<i>Это может занять несколько секунд.</i>",
            reply_markup=searching_kb(),
        )
    except Exception:  # noqa: BLE001
        await cb.message.answer(
            "🔍 <b>Ищу собеседницу…</b>", reply_markup=searching_kb(),
        )

    task = asyncio.create_task(_search_and_match(bot, sm, cb.from_user.id))
    sm.add_bg_task(cb.from_user.id, task)
    await cb.answer()


@router.callback_query(F.data == "act:cancel_search")
async def cb_cancel_search(cb: CallbackQuery, sm: SessionManager) -> None:
    s = sm.get(cb.from_user.id)
    if s.state != State.SEARCHING:
        await cb.answer()
        return
    sm.end_chat(cb.from_user.id)
    await cb.message.edit_text("🛑 Поиск отменён.", reply_markup=idle_kb())
    await cb.answer()


async def _search_and_match(bot: Bot, sm: SessionManager, user_id: int) -> None:
    """Фоновая задача: имитация поиска → выбор персонажки → анонс матча."""
    try:
        delay = search_delay()
        await asyncio.sleep(delay)

        # Юзер мог отменить за это время.
        s = sm.get(user_id)
        if s.state != State.SEARCHING:
            return

        persona = pick_persona()
        sm.assign_match(user_id, persona)
        logger.info("Match: user=%s ↔ persona=%s", user_id, persona.short_bio)

        # Анонс матча — нейтральный, без имени (чтобы было как анонимка).
        await bot.send_message(
            user_id,
            f"✅ <b>Собеседница найдена</b>\n\n"
            f"<i>Можешь начинать общение.</i>",
            reply_markup=chatting_kb(),
        )

        # Возможно — она пишет первой (с её indi-вероятностью).
        if random.random() < persona.intro_chance:
            intro_delay = random.uniform(*persona.intro_delay_sec)
            await asyncio.sleep(intro_delay)
            # Проверим что юзер ещё в чате и сам ничего не написал.
            s = sm.get(user_id)
            if s.state != State.CHATTING or s.persona != persona:
                return
            if s.history:  # юзер уже написал — пусть стандартный flow ответит
                return
            await _send_intro(bot, sm, user_id)
    except asyncio.CancelledError:
        pass
    except Exception as e:  # noqa: BLE001
        logger.exception("search task error: %s", e)


async def _send_intro(bot: Bot, sm: SessionManager, user_id: int) -> None:
    """Персонажка пишет первой — короткое приветствие в её стиле."""
    s = sm.get(user_id)
    if not s.persona:
        return
    # Просим модель сгенерировать интро.
    llm = _llm_ref[0]
    if llm is None:
        return
    intro_prompt = (
        f"{build_full_prompt(s.persona)}\n\n"
        f"# СИТУАЦИЯ\n"
        f"Тебе только что подобрали случайного собеседника в анонимном чате. "
        f"Ты ничего о нём не знаешь. Напиши ему ПЕРВОЙ — короткое сообщение в "
        f"твоём стиле. 1-2 коротких фразы. Без длинных предисловий, без "
        f"формального «здравствуйте». Просто как живая девушка решила первая "
        f"написать."
    )
    try:
        reply = await llm.chat(
            [{"role": "user", "content": intro_prompt}],
            temperature=1.0, max_tokens=150,
        )
    except OpenRouterError as e:
        logger.warning("Intro failed: %s", e)
        return

    reply = _clean(reply, s.persona.name)
    sm.add_assistant_msg(user_id, reply)
    await _stream_messages(bot, user_id, reply)


# ============== остановка ==============

@router.callback_query(F.data == "act:stop")
async def cb_stop(cb: CallbackQuery, sm: SessionManager) -> None:
    s = sm.get(cb.from_user.id)
    if s.state != State.CHATTING:
        await cb.answer()
        return
    sm.end_chat(cb.from_user.id)
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    await cb.message.answer(
        "💔 <b>Собеседница покинула чат</b>\n\n"
        "<i>Хочешь найти новую?</i>",
        reply_markup=idle_kb(),
    )
    await cb.answer()


@router.callback_query(F.data == "act:help")
async def cb_help(cb: CallbackQuery) -> None:
    await cb.message.edit_text(
        "<b>ℹ️ Как это работает</b>\n\n"
        "🔍 Ты жмёшь <b>поиск</b> — бот ищет случайную собеседницу.\n"
        "💬 Получаешь матч — общаешься, как в обычной анонимке.\n"
        "❌ Когда устал — нажимаешь <b>завершить</b>.\n"
        "🔄 Хочешь другую — снова <b>поиск</b>, и придёт уже не она.\n\n"
        "<i>Каждая собеседница — со своим характером и манерой. "
        "Никогда не знаешь кто попадётся.</i>",
        reply_markup=idle_kb(),
    )
    await cb.answer()


# ============== обработка обычных текстовых сообщений ==============

@router.message(F.text & ~F.text.startswith("/"))
async def handle_text(
    message: Message, bot: Bot, llm: OpenRouterClient, sm: SessionManager,
) -> None:
    if not has_consent(message.from_user.id):
        await message.answer("Сначала /start и подтверди возраст.")
        return

    s = sm.get(message.from_user.id)

    if s.state == State.IDLE:
        await message.answer(
            "Сейчас ты не в чате. Найди собеседницу:",
            reply_markup=idle_kb(),
        )
        return

    if s.state == State.SEARCHING:
        await message.answer(
            "🔍 <i>Подожди, ищу для тебя собеседницу…</i>",
            reply_markup=searching_kb(),
        )
        return

    # state == CHATTING
    lock = s.busy_lock
    if lock.locked():
        # Бот уже отвечает — складываем в очередь.
        s.message_queue.append(message.text)
        try:
            await bot.send_chat_action(message.chat.id, ChatAction.TYPING)
        except Exception:  # noqa: BLE001
            pass
        return

    async with lock:
        text = message.text
        if s.message_queue:
            text = "\n".join(s.message_queue + [text])
            s.message_queue.clear()

        await _process_message(bot, llm, sm, message.from_user.id, text)

        # Сообщения накопились пока отвечали — обработать.
        while s.message_queue and s.state == State.CHATTING:
            queued = "\n".join(s.message_queue)
            s.message_queue.clear()
            await _process_message(bot, llm, sm, message.from_user.id, queued)


async def _process_message(
    bot: Bot, llm: OpenRouterClient, sm: SessionManager,
    user_id: int, text: str,
) -> None:
    s = sm.get(user_id)
    if s.state != State.CHATTING or not s.persona:
        return

    sm.add_user_msg(user_id, text)

    messages = [
        {"role": "system", "content": build_full_prompt(s.persona)},
        *list(s.history),
    ]

    try:
        reply = await llm.chat(messages, temperature=1.0)
    except OpenRouterError as e:
        await bot.send_message(user_id, f"⚠️ {e}")
        # откатываем последний user-msg чтобы не "застрял"
        if s.history and s.history[-1]["role"] == "user":
            s.history.pop()
        return
    except Exception as e:  # noqa: BLE001
        logger.exception("LLM error")
        await bot.send_message(user_id, f"⚠️ что-то пошло не так")
        return

    reply = _clean(reply, s.persona.name)
    sm.add_assistant_msg(user_id, reply)
    await _stream_messages(bot, user_id, reply)


# Хак: даём intro-логике доступ к llm через глобальную ссылку
# (потому что бэкграунд-задача поиска не получает llm через DI).
_llm_ref: list = [None]


def set_llm(llm: OpenRouterClient) -> None:
    _llm_ref[0] = llm
