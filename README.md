<p align="center"><img src="banner.png" width="100%"></p>

<div align="center">

# Server-Warden — Premium Asynchronous Server Infrastructure Monitor

</div>

An enterprise-grade infrastructure watchdog engine engineered using Python's modern asynchronous ecosystem. Docker and system calls run in worker threads, so the bot keeps answering even when the Docker daemon hangs.

<div align="center">

## Features Grid

</div>

* **Asynchronous Engine Core:** Operates natively over `aiogram 3.x` and `asyncio` execution loops.
* **Network Socket Audit:** Intercepts system port bindings (`psutil`) to identify global network threats, tracking open sockets directly back to their parent Docker applications, and tells ports reachable from the internet apart from LAN and Tailscale ones.
* **Background Worker:** Every `CHECK_INTERVAL` seconds reports containers that crashed, restarted, became unhealthy or were removed. Checks for exposed databases at startup and then every 24 hours. Alerts that could not be delivered are retried.
* **Perimeter Security Firewall:** Only the admin can use the bot, and only in a private chat; in groups it stays silent. Alerts about strangers are rate-limited.
* **Second Disk Watch:** Alerts when the disk from `EXTRA_DISK` is unmounted instead of showing the system disk's numbers under its name.

<div align="center">

## Architecture Tree

</div>

```text
Server-Warden/
├── config/
│   └── config.py
├── handlers/
│   └── commands.py
├── keyboards/
│   └── reply.py
├── middlewares/
│   └── auth.py
├── services/
│   ├── audit.py
│   ├── disks.py
│   ├── docker_api.py
│   ├── docker_mon.py
│   └── notify.py
├── .env.example
├── .gitignore
├── Dockerfile
├── LICENSE
├── README.md
├── banner.png
├── docker-compose.yml
├── main.py
└── requirements.txt
```

<div align="center">

## 📦 Local Deployment & Verification

</div>

1. Clone the Repository
```bash
git clone https://github.com/Hades-db/Server-Warden
```

2. Enter the workspace directory:
```bash
cd Server-Warden
```

3. Environment Configuration
Create a production configuration file named `.env` within the root framework directory:
```env
BOT_TOKEN=Bot_Father_Bot_TOKEN
ADMIN_ID=Ur_TG_ID
CHECK_INTERVAL=300
CONTAINER_NAME=serverwarden
EXTRA_DISK=
```
`EXTRA_DISK` is the mount point of a second disk, for example `/mnt/data`. Leave it empty if there is none.

4. Local Automated Stack Deployment
```bash
docker compose up -d --build
```

If Docker answers `is not a shared or slave mount`, run this on the server and start the bot again:
```bash
sudo mount --make-rshared /
```

> The bot has access to the Docker socket, which equals root access to the server. Keep `BOT_TOKEN` secret and never commit `.env`.
