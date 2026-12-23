from contextlib import closing

import docker

# Без лимита Docker SDK ждёт ответа целую минуту
DOCKER_TIMEOUT = 10


def list_containers() -> list:
    """Блокирующий вызов: из асинхронного кода запускать через asyncio.to_thread."""
    with closing(docker.from_env(timeout=DOCKER_TIMEOUT)) as client:
        return client.containers.list(all=True, ignore_removed=True)
