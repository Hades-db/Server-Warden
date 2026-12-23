import asyncio
import logging
import time
from datetime import timedelta
from html import escape

import psutil
from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from config.config import EXTRA_DISK
from keyboards.reply import get_main_keyboard
from services.audit import full_report, scan_ports
from services.disks import is_disk_mounted
from services.docker_api import list_containers
from services.notify import split_message

logger = logging.getLogger(__name__)

router = Router()


async def _show_report(status_msg: Message, blocks: list[str]) -> None:
    """Первая часть заменяет сообщение «подождите», остальные приходят следом."""
    first, *rest = split_message(blocks)
    await status_msg.edit_text(text=first, parse_mode="HTML")
    for text in rest:
        await status_msg.answer(text=text, parse_mode="HTML")


async def _show_error(status_msg: Message, title: str, error: Exception) -> None:
    logger.error("%s", title, exc_info=error)
    # Текст ошибки может содержать < и >, без escape Telegram отклонит сообщение
    details = escape(str(error)[:1000]) or type(error).__name__
    await status_msg.edit_text(f"❌ <b>{title}</b>\n<code>{details}</code>", parse_mode="HTML")


@router.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        text="👋 <b>Приветствую, Хозяин!</b>\n"
             "Сервер под полным контролем. Используйте кнопки ниже для ручной проверки.",
        reply_markup=get_main_keyboard(),
        parse_mode="HTML"
    )


@router.message(F.text == "🔄 Проверить Docker")
async def cmd_status(message: Message):
    status_msg = await message.answer("🔄 Связываюсь с Docker-сокетом, подождите...")

    try:
        containers = await asyncio.to_thread(list_containers)

        if not containers:
            await status_msg.edit_text("📭 На сервере пока нет ни одного контейнера.")
            return

        blocks = ["📋 <b>Текущий статус контейнеров:</b>\n\n"]
        for container in containers:
            status = container.status
            unhealthy = container.health == "unhealthy"

            status_emoji = "🔴" if status != "running" else "🟠" if unhealthy else "🟢"
            if unhealthy:
                status += ", unhealthy"

            blocks.append(f"{status_emoji} <code>{escape(container.name)}</code> — <i>{status}</i>\n")

        await _show_report(status_msg, blocks)

    except Exception as e:
        await _show_error(status_msg, "Не удалось получить данные от Docker:", e)


def _disk_block(title: str, path: str) -> str:
    disk = psutil.disk_usage(path)
    return (
        f"{title}\n"
        f" ├ Занято: <code>{disk.used / 1024 ** 3:.1f} ГБ</code> из <code>{disk.total / 1024 ** 3:.1f} ГБ</code>\n"
        f" └ Заполнено: <code>{disk.percent}%</code>"
    )


def _extra_disk_block() -> str:
    title = f"💾 <b>Дополнительный диск (<code>{escape(EXTRA_DISK)}</code>):</b>"
    try:
        if not is_disk_mounted(EXTRA_DISK):
            return f"{title}\n └ 🚨 Не смонтирован на сервере!"
        return _disk_block(title, EXTRA_DISK)
    except OSError as e:
        # Сбой второго диска не должен прятать остальные показатели
        return f"{title}\n └ 🚨 Ошибка чтения: <code>{escape(str(e))}</code>"


def _server_report() -> str:
    uptime = timedelta(seconds=int(time.time() - psutil.boot_time()))
    cpu_usage = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory()

    blocks = [
        "🖥️ <b>Статус сервера:</b>",
        f"⏱️ <b>Время работы (Uptime):</b>\n<code>{uptime}</code>",
        f"🧠 <b>Загрузка CPU:</b> <code>{cpu_usage}%</code>",
        f"💾 <b>Оперативная память (RAM):</b>\n"
        f" ├ Занято: <code>{ram.used / 1024 ** 3:.1f} ГБ</code> из <code>{ram.total / 1024 ** 3:.1f} ГБ</code>\n"
        f" └ Нагрузка: <code>{ram.percent}%</code>",
        _disk_block("💽 <b>Системный диск (/):</b>", "/"),
    ]
    if EXTRA_DISK:
        blocks.append(_extra_disk_block())
    return "\n\n".join(blocks)


@router.message(F.text == "🖥️ Статус сервера")
async def cmd_server_status(message: Message):
    status_msg = await message.answer("📊 Опрашиваю датчики системы...")

    try:
        report = await asyncio.to_thread(_server_report)
        await status_msg.edit_text(text=report, parse_mode="HTML")

    except Exception as e:
        await _show_error(status_msg, "Не удалось собрать метрики сервера:", e)


@router.message(F.text == "🛡️ Аудит безопасности")
async def cmd_security_audit(message: Message):
    status_msg = await message.answer("🔍 Сканирую систему и анализирую открытые порты...")

    try:
        open_ports, local_count = await asyncio.to_thread(scan_ports)
        await _show_report(status_msg, full_report(open_ports, local_count))

    except Exception as e:
        await _show_error(status_msg, "Не удалось провести сканирование системы:", e)
