import os
import sys

from dotenv import load_dotenv


load_dotenv()


def _int_setting(name: str, default: int | None = None) -> int:
    raw = os.getenv(name, "").strip()
    if not raw and default is not None:
        return default
    if not raw.isdecimal() or int(raw) == 0:
        sys.exit(f"Ошибка в .env: {name} должен быть целым числом больше нуля, сейчас там {raw!r}")
    return int(raw)


BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
if not BOT_TOKEN:
    sys.exit("Ошибка в .env: не указан BOT_TOKEN")

ADMIN_ID = _int_setting("ADMIN_ID")

CHECK_INTERVAL = _int_setting("CHECK_INTERVAL", 300)

# Второй диск, например /D-huin9. Пусто — в отчёте только системный диск.
EXTRA_DISK = os.getenv("EXTRA_DISK", "").strip().rstrip("/")
