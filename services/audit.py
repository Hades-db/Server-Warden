import ipaddress
import socket
from html import escape

import psutil

from services.docker_api import list_containers

ANY_ADDRESS = {"0.0.0.0", "::", ""}
TAILSCALE_NETWORK = ipaddress.ip_network("100.64.0.0/10")

# Сервисы, которые нельзя оставлять открытыми: часто работают без пароля или дают полный доступ
SENSITIVE_PORTS = {
    1433: "MS SQL",
    2375: "Docker API",
    3306: "MySQL",
    5432: "PostgreSQL",
    6379: "Redis",
    9200: "Elasticsearch",
    11211: "Memcached",
    27017: "MongoDB",
}


def _is_local(ip: str) -> bool:
    """Адрес недоступен из интернета: сам сервер, домашняя сеть или Tailscale."""
    try:
        address = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    return address.is_private or address.is_multicast or address in TAILSCALE_NETWORK


def _public_addresses() -> dict[int, set[str]]:
    """Публичные адреса на сетевых картах сервера, отдельно IPv4 и IPv6."""
    result = {4: set(), 6: set()}
    for addresses in psutil.net_if_addrs().values():
        for item in addresses:
            if item.family in (socket.AF_INET, socket.AF_INET6):
                address = ipaddress.ip_address(item.address.split("%")[0])
                if address.is_global and not address.is_multicast:
                    result[address.version].add(str(address))
    return result


def _published_ports() -> dict[tuple[str, int, str], tuple[str, str]]:
    """Порты контейнеров: (адрес, порт, протокол) -> (имя контейнера, порт внутри него)."""
    result = {}
    for container in list_containers():
        ports = container.attrs["NetworkSettings"].get("Ports") or {}
        for inner, bindings in ports.items():
            inner_port, proto = inner.split("/")
            for binding in bindings or []:
                key = (binding["HostIp"], int(binding["HostPort"]), proto.upper())
                result[key] = (container.name, inner_port)
    return result


def _process_name(pid: int | None) -> str:
    if not pid:
        return "Неизвестно"
    try:
        return psutil.Process(pid).name()
    except psutil.Error:
        return "Доступ ограничен"


def scan_ports() -> tuple[list[dict], int]:
    """Возвращает порты, открытые не только локально, и число локальных.

    Блокирующий вызов: из асинхронного кода запускать через asyncio.to_thread.
    """
    try:
        published = _published_ports()
    except Exception:
        # Без Docker аудит полезен и так, просто без имён контейнеров
        published = {}

    # Порт контейнера может не иметь своего процесса на сервере, поэтому берём и список Docker
    sockets = {key: None for key in published}
    for conn in psutil.net_connections(kind="inet"):
        if conn.type == socket.SOCK_STREAM:
            if conn.status != psutil.CONN_LISTEN:
                continue
            proto = "TCP"
        else:
            # У UDP нет состояния LISTEN. Если известен собеседник, это исходящее соединение
            if conn.raddr:
                continue
            proto = "UDP"
        key = (conn.laddr.ip, conn.laddr.port, proto)
        sockets[key] = sockets.get(key) or conn.pid

    # Один порт на разных адресах могут занимать разные программы, поэтому имя тоже в ключе
    ports = {}
    for (ip, port, proto), pid in sockets.items():
        container, inner_port = published.get((ip, port, proto), (None, None))
        name = f"Docker: {container}" if container else _process_name(pid)
        entry = ports.setdefault((port, proto, name), {
            "port": port, "proto": proto, "proc": name, "pid": pid,
            "inner_port": inner_port, "interfaces": set(),
        })
        entry["interfaces"].add(ip)

    public = _public_addresses()
    open_ports = []
    for key in sorted(ports):
        entry = ports[key]
        interfaces = entry["interfaces"]
        if all(ip not in ANY_ADDRESS and _is_local(ip) for ip in interfaces):
            continue
        entry["public"] = (
            any(ip not in ANY_ADDRESS and not _is_local(ip) for ip in interfaces)
            or bool(public[4] and interfaces & ANY_ADDRESS)
            or bool(public[6] and interfaces & {"::", ""})
        )
        entry["service"] = SENSITIVE_PORTS.get(entry["port"])
        open_ports.append(entry)
    return open_ports, len(ports) - len(open_ports)


def _how_to_close(entry: dict) -> str:
    if entry["inner_port"]:
        return (
            f"В docker-compose опубликуйте порт как "
            f"<code>127.0.0.1:{entry['port']}:{entry['inner_port']}</code>. "
            f"UFW порты Docker обычно не закрывает."
        )
    return "Привяжите сервис к 127.0.0.1 или закройте порт в UFW."


def _describe(entry: dict) -> str:
    port, public = entry["port"], entry["public"]

    if entry["service"]:
        level = "🚨 КРИТИЧЕСКИЙ" if public else "🟠 Открыт в локальной сети"
        status = f"{level} ({entry['service']})"
        advice = _how_to_close(entry)
    else:
        status = "🔴 Может быть доступен из интернета" if public else "🟡 Открыт в локальной сети"
        if port == 22:
            advice = "Проверьте, что вход по SSH разрешён только по ключам, а не по паролю."
        elif port in (80, 443):
            advice = "Нормально для веб-сервера. Убедитесь в наличии SSL/HTTPS."
        else:
            advice = "Убедитесь, что сервис защищён."

    interfaces = ", ".join(sorted(ip or "*" for ip in entry["interfaces"]))
    return (
        f"🔌 <b>Порт:</b> <code>{port}</code> ({entry['proto']})\n"
        f" ├ 📦 <b>Процесс:</b> <code>{escape(entry['proc'])}</code> (PID: <code>{entry['pid'] or '—'}</code>)\n"
        f" ├ 🌐 <b>Интерфейсы:</b> <code>{interfaces}</code>\n"
        f" ├ 🛡️ <b>Защита:</b> {status}\n"
        f" └ 💡 <b>Инфо:</b> <i>{advice}</i>\n\n"
    )


def _explain_exposure(open_ports: list[dict]) -> str:
    lines = []
    if any(entry["public"] for entry in open_ports):
        lines.append(
            "🌍 У сервера есть публичный адрес: порты с пометкой «из интернета» или «критический» "
            "доступны снаружи, если их не закрывает файрвол."
        )
    if any(not entry["public"] for entry in open_ports):
        lines.append(
            "🏠 Порты с пометкой «в локальной сети» видны из интернета, "
            "только если проброшены на роутере или у хостера."
        )
    return "\n".join(lines) + "\n\n"


def full_report(open_ports: list[dict], local_count: int) -> list[str]:
    """Отчёт для кнопки «Аудит безопасности», по блоку на порт."""
    summary = (
        f"ℹ️ <b>Сводка аудита:</b>\n"
        f" ├ ⚠️ Требуют внимания: <b>{len(open_ports)}</b>\n"
        f" └ 🟢 Доступны только с сервера, из его сети или Tailscale (скрыты): <b>{local_count}</b>"
    )
    if not open_ports:
        return ["🛡️ <b>Аудит безопасности завершён.</b>\n\nОткрытых наружу портов не найдено.\n\n", summary]
    return [
        "🛡️ <b>Результаты сканирования портов сервера:</b>\n\n",
        _explain_exposure(open_ports),
        *(_describe(entry) for entry in open_ports),
        summary,
    ]


def background_report(open_ports: list[dict]) -> list[str]:
    """Отчёт фонового аудита: только базы данных и подобные сервисы. Пусто, если всё в порядке."""
    dangerous = [entry for entry in open_ports if entry["service"]]
    if not dangerous:
        return []
    return [
        "🛡️ <b>Фоновый аудит нашёл открытые базы данных или сервисы управления!</b>\n\n",
        _explain_exposure(dangerous),
        *(_describe(entry) for entry in dangerous),
    ]
