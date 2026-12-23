import logging
import time
from html import escape

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.types import Message

from config.config import ADMIN_ID

logger = logging.getLogger(__name__)

# Не чаще одного уведомления за это время от одного человека и не больше лимита от всех сразу
ALERT_WINDOW = 600
MAX_ALERTS_PER_WINDOW = 10

TEXT_PREVIEW = 500


class SecurityMiddleware(BaseMiddleware):
    """Пропускает к командам только хозяина и только в личном чате."""

    def __init__(self):
        # ID чужого -> когда о нём сообщили
        self._alerted: dict[int, float] = {}

    async def __call__(self, handler, event: Message, data: dict):
        if event.chat.type != ChatType.PRIVATE:
            # Отчёты о сервере не должны попасть на глаза участникам группы
            return None

        if event.from_user and event.from_user.id == ADMIN_ID:
            return await handler(event, data)

        if event.from_user and self._should_alert(event.from_user.id):
            await self._alert(event)
        return None

    def _should_alert(self, user_id: int) -> bool:
        now = time.monotonic()
        self._alerted = {uid: at for uid, at in self._alerted.items() if now - at < ALERT_WINDOW}
        if user_id in self._alerted or len(self._alerted) >= MAX_ALERTS_PER_WINDOW:
            return False
        self._alerted[user_id] = now
        return True

    async def _alert(self, event: Message) -> None:
        user = event.from_user
        username = f"@{escape(user.username)}" if user.username else "отсутствует"
        text = event.text or event.caption or f"[{event.content_type.value}]"
        if len(text) > TEXT_PREVIEW:
            text = text[:TEXT_PREVIEW] + "…"
        try:
            await event.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🔔 <b>Кто-то чужой пишет твоему боту!</b>\n\n"
                     f"👤 <b>Имя:</b> {escape(user.full_name)}\n"
                     f"🤖 <b>Юзернейм:</b> {username}\n"
                     f"🆔 <b>ID пользователя:</b> <code>{user.id}</code>\n"
                     f"💬 <b>Что он написал:</b> <i>{escape(text)}</i>\n\n"
                     f"Ближайшие {ALERT_WINDOW // 60} минут о его новых сообщениях не сообщаю.",
                parse_mode="HTML",
            )
        except Exception as e:
            # Не дошло: пусть следующее сообщение чужого попробует снова
            self._alerted.pop(user.id, None)
            logger.warning("Не удалось сообщить о чужом пользователе %s: %s", user.id, e)
