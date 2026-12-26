<p align="center"><img src="banner.svg" alt="Server-Warden: watches Docker and open ports, alerts you in Telegram. A cat with glowing eyes sits on a server rack." width="100%"></p>

# Server-Warden

A Telegram bot that watches your server. It tells you when a container crashes, when a database is open to the internet and when a disk goes missing.

## ✨ What it does

* **Watches containers.** Every `CHECK_INTERVAL` seconds it reports containers that crashed, restarted, became unhealthy or were removed.
* **Checks open ports.** It finds the program or container behind each port and tells ports reachable from the internet apart from LAN and Tailscale ones.
* **Warns about exposed databases** (PostgreSQL, MySQL, Redis, MongoDB and others) and an open Docker API, at startup and then every 24 hours.
* **Watches a second disk.** If the disk from `EXTRA_DISK` is unmounted, it says so instead of showing the system disk's numbers.
* **Doesn't lose alerts.** An alert that could not be delivered is sent again.
* **Talks only to you.** Only the admin can use the bot, and only in a private chat.

Three buttons in the chat show the current state: Docker, server status and security audit. The bot's messages are in Russian.

## 🚀 How to run

You need a Linux server with Docker, a bot token from [@BotFather](https://t.me/BotFather) and your Telegram ID from [@userinfobot](https://t.me/userinfobot).

1. Get the code:
   ```bash
   git clone https://github.com/Hades-db/Server-Warden
   cd Server-Warden
   ```
2. Create the settings file and fill in `BOT_TOKEN` and `ADMIN_ID`:
   ```bash
   cp .env.example .env
   ```
3. Start the bot:
   ```bash
   docker compose up -d --build
   ```

If Docker answers `is not a shared or slave mount`, run this on the server and start the bot again:

```bash
sudo mount --make-rshared /
```

> [!WARNING]
> The bot has access to the Docker socket, which equals root access to the server. Keep `BOT_TOKEN` secret and never commit `.env`.

## ⚙️ Settings

| Variable | What it is |
| :--- | :--- |
| `BOT_TOKEN` | Bot token |
| `ADMIN_ID` | Your Telegram ID |
| `CHECK_INTERVAL` | How often to check containers, in seconds. 300 by default |
| `CONTAINER_NAME` | Name of the bot's own container |
| `EXTRA_DISK` | Mount point of a second disk, for example `/mnt/data`. Leave it empty if there is none |

## 📂 Structure

```text
Server-Warden/
├── main.py              # start
├── config/              # settings from .env
├── handlers/            # commands and buttons
├── keyboards/           # chat keyboard
├── middlewares/         # admin-only access
├── services/
│   ├── audit.py         # open ports
│   ├── disks.py         # second disk
│   ├── docker_api.py    # Docker requests
│   ├── docker_mon.py    # background checks
│   └── notify.py        # alerts and retries
├── Dockerfile
└── docker-compose.yml
```

**Built with** Python, aiogram 3, Docker SDK and psutil. **License:** [MIT](LICENSE).
