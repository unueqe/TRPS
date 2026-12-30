"""Launch Schemathesis against disposable PostgreSQL and a local API."""

import argparse
import asyncio
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import asyncpg
import httpx
from testcontainers.community.postgres import PostgresContainer

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs/api/openapi.yaml"
ROLES = {
    "Alice": [
        "createBooking",
        "getBooking",
        "listBookings",
        "cancelBooking",
        "startPayment",
        "logout",
    ],
    "Owner": [
        "createVenue",
        "updateVenue",
        "createRoom",
        "replaceTariffs",
        "listBookings",
        "cancelBooking",
    ],
    "Moderator": ["moderateVenue"],
}


async def seed(dsn: str) -> None:
    db = await asyncpg.connect(dsn)
    try:
        for path in sorted((ROOT / "seeds").glob("*.sql")):
            await db.execute(path.read_text(encoding="utf-8"))
    finally:
        await db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-examples", type=int, default=50)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--role", choices=ROLES)
    args = parser.parse_args()
    with (
        PostgresContainer("postgres:17-alpine", driver=None) as postgres,
        tempfile.TemporaryDirectory() as work,
        socket.socket() as sock,
    ):
        dsn = postgres.get_connection_url()
        env = dict(
            os.environ,
            no_proxy="localhost,127.0.0.1",
            NO_PROXY="localhost,127.0.0.1",
            DATABASE_URL=dsn,
            ENVIRONMENT="test",
            JWT_SECRET=secrets.token_hex(48),
            PAYMENT_WEBHOOK_SECRET=secrets.token_hex(32),
            LOG_LEVEL="error",
        )
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True
        )
        asyncio.run(seed(dsn))
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        fd = sock.fileno()
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "booking.app:create_app",
                "--factory",
                "--fd",
                str(fd),
                "--no-access-log",
            ],
            pass_fds=(fd,),
            env=env,
            cwd=work,
        )
        try:
            with httpx.Client(base_url=url, trust_env=False, timeout=2) as client:
                for _ in range(100):
                    if server.poll() is not None:
                        raise RuntimeError("Server exited during startup")
                    try:
                        client.get("/health").raise_for_status()
                        break
                    except httpx.TransportError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Server did not start")
                if args.smoke:
                    print("Temporary API ready", url)
                    return 0
                cmd = [
                    "schemathesis",
                    "--config-file",
                    str(ROOT / "schemathesis.toml"),
                    "run",
                    str(SPEC),
                    "--url",
                    url,
                    "--checks",
                    "all",
                    "--max-examples",
                    str(args.max_examples),
                    "--seed",
                    "408",
                    "--max-redirects",
                    "0",
                ]
                if args.role:
                    name = args.role
                    login = client.post(
                        "/v1/auth/token",
                        json={
                            "email": name.lower() + "@example.com",
                            "password": name + "-Lab4-Demo!",
                        },
                    )
                    login.raise_for_status()
                    cmd.extend(["-H", "Authorization: Bearer " + login.json()["access_token"]])
                    for operation in ROLES[name]:
                        cmd.extend(["--include-operation-id", operation])
                return subprocess.run(cmd, cwd=work, env=env).returncode
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    sys.exit(main())
