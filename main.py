import asyncio
import logging

from aiogram import Bot, Dispatcher
from config.config import BOT_TOKEN
from middlewares.auth import SecurityMiddleware
from handlers.commands import router as commands_router
from services.docker_mon import start_monitoring

async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    dp.message.outer_middleware(SecurityMiddleware())

    dp.include_router(commands_router)

    monitoring = asyncio.create_task(start_monitoring(bot))
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        monitoring.cancel()

if __name__ == "__main__":
    asyncio.run(main())
