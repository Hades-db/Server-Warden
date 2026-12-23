import asyncio
import logging
import time
from dataclasses import dataclass
from html import escape

from aiogram import Bot

from config.config import CHECK_INTERVAL, EXTRA_DISK
from services.audit import background_report, scan_ports
from services.disks import is_disk_mounted
from services.docker_api import list_containers
from services.notify import Outbox, split_message

logger = logging.getLogger(__name__)

AUDIT_INTERVAL = 86400
# Пауза перед повтором, если Docker не ответил или уведомление не ушло
RETRY_INTERVAL = 30


@dataclass
class ContainerState:
    id: str
    status: str
    exit_code: int
    oom_killed: bool
    health: str | None
    started_at: str
    restarts: int
    auto_remove: bool

    @classmethod
    def read(cls, container) -> "ContainerState":
        state = container.attrs["State"]
        return cls(
            id=container.id,
            status=container.status,
            exit_code=state.get("ExitCode", 0),
            oom_killed=state.get("OOMKilled", False),
            health=(state.get("Health") or {}).get("Status"),
            started_at=state.get("StartedAt", ""),
            restarts=container.attrs.get("RestartCount", 0),
            auto_remove=container.attrs["HostConfig"].get("AutoRemove", False),
        )

    def describe(self) -> str:
        text = self.status
        if self.status == "exited":
            text += f", код выхода {self.exit_code}"
        if self.oom_killed:
            text += ", не хватило памяти"
        if self.status == "running" and self.health == "unhealthy":
            text += ", unhealthy"
        return text


def _message(title: str, name: str, status: str) -> str:
    return f"{title}\n📦 <b>Имя:</b> <code>{escape(name)}</code>\n📊 <b>Статус:</b> {escape(status)}"


class ContainerWatcher:
    """Сравнивает состояние контейнеров с прошлой проверкой и описывает, что изменилось."""

    def __init__(self):
        self._known: dict[str, ContainerState] | None = None
        # Имя -> "down" или "unhealthy": проблемы, о которых уже сообщили
        self._problems: dict[str, str] = {}

    def update(self, current: dict[str, ContainerState]) -> list[str]:
        # Контейнер в процессе удаления считаем уже удалённым
        current = {name: state for name, state in current.items() if state.status != "removing"}
        if self._known is None:
            messages = self._first_check(current)
        else:
            messages = [
                message for name, state in current.items()
                if (message := self._compare(name, self._known.get(name), state))
            ]
            messages += self._removed(current)
        self._known = current
        return messages

    def _first_check(self, current: dict[str, ContainerState]) -> list[str]:
        # Что было до запуска бота, неизвестно, поэтому одно общее сообщение вместо тревоги на каждый
        lines = []
        for name, state in current.items():
            if problem := self._problem(state, crashed=False):
                self._problems[name] = problem
                lines.append(f"🔴 <code>{escape(name)}</code> — <i>{escape(state.describe())}</i>")
        if not lines:
            return []
        return split_message([
            "ℹ️ <b>Бот запущен. Сейчас не работают контейнеры:</b>\n",
            *(line + "\n" for line in lines),
        ])

    @staticmethod
    def _problem(state: ContainerState, crashed: bool) -> str | None:
        if state.status != "running" or crashed:
            return "down"
        if state.health == "unhealthy":
            return "unhealthy"
        return None

    def _compare(self, name: str, old: ContainerState | None, new: ContainerState) -> str | None:
        was_running = old is not None and old.status == "running"
        # Счётчик растёт, когда Docker сам поднимает упавший контейнер
        crashed = old is not None and old.id == new.id and new.restarts > old.restarts
        problem = self._problem(new, crashed)
        reported = self._problems.get(name)

        if problem:
            if problem == reported:
                return None
            finished_ok = new.status == "exited" and new.exit_code == 0
            if not was_running and not reported and (finished_ok or new.status == "created"):
                # Ещё не запускался или разовая задача успешно закончилась
                return None
            self._problems[name] = problem
            if problem == "unhealthy":
                return _message("🟠 <b>Контейнер работает, но нездоров!</b>", name, new.describe())
            if crashed:
                return _message(
                    "❌ <b>Внимание! Контейнер упал!</b>", name,
                    f"{new.describe()} (Docker перезапускает его сам, перезапусков: {new.restarts})",
                )
            if finished_ok or new.status == "paused":
                return _message("⏹️ <b>Контейнер остановлен</b>", name, new.describe())
            return _message("❌ <b>Внимание! Контейнер упал!</b>", name, new.describe())

        if reported:
            if new.health == "starting":
                # Проверка здоровья ещё идёт, радоваться рано
                return None
            del self._problems[name]
            return _message("✅ <b>Контейнер снова в строю!</b>", name, "ожил (running)")

        if was_running and old.started_at != new.started_at:
            return _message("🔁 <b>Контейнер перезапустили</b>", name, new.describe())
        return None

    def _removed(self, current: dict[str, ContainerState]) -> list[str]:
        messages = []
        for name in self._known.keys() - current.keys():
            self._problems.pop(name, None)
            old = self._known[name]
            # Контейнеры с --rm исчезают сами, а об остановленных уже сообщали
            if old.status == "running" and not old.auto_remove:
                messages.append(_message("🗑️ <b>Работавший контейнер удалён!</b>", name, "удалён"))
        return messages


class Monitor:
    def __init__(self, bot: Bot):
        self._outbox = Outbox(bot)
        self._watcher = ContainerWatcher()
        self._docker_failures = 0
        self._disk_ok = True
        self._next_audit = 0.0

    async def run(self) -> None:
        while True:
            for check in (self._check_containers, self._check_disk, self._check_ports):
                try:
                    await check()
                except Exception:
                    logger.exception("Сбой фоновой проверки %s", check.__name__)
            await self._outbox.flush()

            need_retry = self._docker_failures or self._outbox
            await asyncio.sleep(min(CHECK_INTERVAL, RETRY_INTERVAL) if need_retry else CHECK_INTERVAL)

    async def _check_containers(self) -> None:
        try:
            containers = await asyncio.to_thread(list_containers)
        except Exception as e:
            self._docker_failures += 1
            logger.warning("Docker не ответил (%s подряд): %s", self._docker_failures, e)
            # Один сбой бывает случайным, сообщаем со второго
            if self._docker_failures == 2:
                self._outbox.add(f"🚨 <b>Docker не отвечает!</b>\n<code>{escape(str(e))}</code>")
            return

        if self._docker_failures >= 2:
            self._outbox.add("✅ <b>Docker снова отвечает.</b>")
        self._docker_failures = 0

        for message in self._watcher.update({c.name: ContainerState.read(c) for c in containers}):
            self._outbox.add(message)

    async def _check_disk(self) -> None:
        if not EXTRA_DISK:
            return
        disk_ok = is_disk_mounted(EXTRA_DISK)
        if disk_ok != self._disk_ok:
            path = f"<code>{escape(EXTRA_DISK)}</code>"
            self._outbox.add(
                f"✅ <b>Диск {path} снова подключён.</b>" if disk_ok else
                f"🚨 <b>Диск {path} не смонтирован!</b>\n"
                f"Всё, что пишется в эту папку, сейчас попадает на системный диск или теряется."
            )
        self._disk_ok = disk_ok

    async def _check_ports(self) -> None:
        if time.monotonic() < self._next_audit:
            return
        open_ports, _ = await asyncio.to_thread(scan_ports)
        self._next_audit = time.monotonic() + AUDIT_INTERVAL
        for message in split_message(background_report(open_ports)):
            self._outbox.add(message)


async def start_monitoring(bot: Bot) -> None:
    await Monitor(bot).run()
