import os
import re


def _unescape(path: str) -> str:
    # Пробелы и спецсимволы в mountinfo записаны как \040
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), path)


def _host_mounts() -> dict[str, str]:
    """Точка монтирования на сервере -> номер устройства.

    PID 1 — это init самого сервера: в docker-compose.yml указано pid: host.
    Список внутри контейнера не подходит: там подключение диска остаётся,
    даже когда на сервере его уже отключили.
    """
    mounts = {}
    with open("/proc/1/mountinfo", encoding="utf-8", errors="surrogateescape") as file:
        for line in file:
            fields = line.split()
            mounts[_unescape(fields[4])] = fields[2]
    return mounts


def is_disk_mounted(path: str) -> bool:
    """Проверяет, что по этому пути смонтирован диск, а не лежит папка системного диска.

    К самому диску не обращается, поэтому не зависнет, даже если он неисправен.
    """
    device = _host_mounts().get(path)
    if device is None:
        return False
    # Физически пропавшее устройство исчезает из /sys (у сетевых и виртуальных дисков номер 0:x)
    return device.startswith("0:") or os.path.exists(f"/sys/dev/block/{device}")
