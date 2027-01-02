"""Launch Schemathesis against disposable PostgreSQL and a local API."""

import argparse
import asyncio
import hmac
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import schemathesis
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


def scenario(url: str, secret: str) -> None:
    """Exercise valid references, credentials and a signed payment notification."""
    os.environ["no_proxy"] = "localhost,127.0.0.1"
    schema = schemathesis.openapi.from_path(str(SPEC))

    def post(
        path: str,
        status: int,
        body: dict[str, Any] | None = None,
        token: str = "",
        identifier: str = "",
    ) -> Any:
        headers = {"Authorization": "Bearer " + token} if token else {}
        options: dict[str, Any] = {}
        if body is not None:
            options.update(body=body, media_type="application/json")
        if identifier:
            options["path_parameters"] = {"id": identifier}
        if path == "webhooks/payment":
            import json

            raw = json.dumps(body).encode()
            headers["X-Payment-Signature"] = hmac.digest(secret.encode(), raw, "sha256").hex()
        case = schema["/v1/" + path]["POST"].Case(headers=headers, **options)
        if path == "webhooks/payment":
            # The gateway contract requires 400 rather than the bearer 401/403.
            unsigned = schema["/v1/" + path]["POST"].Case(**options)
            rejected = unsigned.call(base_url=url)
            unsigned.operation.validate_response(rejected)
            if rejected.status_code != 400:
                raise RuntimeError("Unsigned webhook must return 400")
            result = case.call(base_url=url)
            case.operation.validate_response(result)
        else:
            result = case.call_and_validate(base_url=url)
        if result.status_code != status:
            raise RuntimeError(f"{path}: expected {status}, got {result.status_code}")
        print(path, status)
        return result.json() if status != 204 else None

    pair = post("auth/token", 200, {"email": "alice@example.com", "password": "Alice-Lab4-Demo!"})
    pair = post("auth/refresh", 200, {"refresh_token": pair["refresh_token"]})
    token = pair["access_token"]
    start = (datetime.now(UTC) + timedelta(days=5)).replace(
        hour=5, minute=0, second=0, microsecond=0
    )
    booking = post(
        "bookings",
        201,
        {
            "room_id": "11111111-1111-1111-1111-111111111111",
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=1)).isoformat(),
        },
        token,
    )
    payment = post("bookings/{id}/payment", 200, token=token, identifier=booking["id"])
    post("webhooks/payment", 200, payment)
    post("auth/logout", 204, {"refresh_token": pair["refresh_token"]}, token)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-examples", type=int, default=50)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--scenario", action="store_true")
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
            BROKER_URL="amqp://booking:booking@127.0.0.1:1/",
            CACHE_URL="redis://127.0.0.1:1/0",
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
                if args.scenario:
                    scenario(url, env["PAYMENT_WEBHOOK_SECRET"])
                    return 0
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
