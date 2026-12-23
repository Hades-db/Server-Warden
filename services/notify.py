import logging
import time
from collections import deque

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

from config.config import ADMIN_ID

logger = logging.getLogger(__name__)

MESSAGE_LIMIT = 4096


def _length(text: str) -> int:
    # Telegram считает длину в UTF-16: многие эмодзи занимают два символа
    return len(text.encode("utf-16-le")) // 2


def split_message(blocks: list[str]) -> list[str]:
    """Собирает блоки в сообщения, которые помещаются в лимит Telegram. Блоки не разрезаются."""
    messages = []
    current = ""
    for block in blocks:
        if current and _length(current + block) > MESSAGE_LIMIT:
            messages.append(current)
            current = ""
        current += block
    if current:
        messages.append(current)
    return messages


class Outbox:
    """Очередь уведомлений: сообщение удаляется из неё только после успешной отправки."""

    def __init__(self, bot: Bot):
        self._bot = bot
        self._queue = deque(maxlen=200)

    def __len__(self) -> int:
        return len(self._queue)

    def add(self, text: str) -> None:
        self._queue.append((time.monotonic(), text))

    async def flush(self) -> None:
        while self._queue:
            created, text = self._queue[0]
            minutes_late = int((time.monotonic() - created) // 60)
            if minutes_late:
                text += f"\n\n🕒 <i>Замечено {minutes_late} мин назад, раньше отправить не удалось.</i>"
            try:
                await self._bot.send_message(chat_id=ADMIN_ID, text=text, parse_mode="HTML")
            except TelegramBadRequest:
                # Telegram отверг само сообщение: повтор не поможет, а очередь встанет
                logger.exception("Telegram не принял уведомление: %s", text)
            except Exception as e:
                logger.warning("Уведомление не отправлено, повторю позже: %s", e)
                return
            self._queue.popleft()
