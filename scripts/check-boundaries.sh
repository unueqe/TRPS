#!/usr/bin/env bash
# Verify that domain and services layers do not import framework or driver code.
# This enforces the hexagonal architecture boundary from ADR-0003.

set -euo pipefail

FORBIDDEN_PATTERN="fastapi|starlette|asyncpg|psycopg|sqlalchemy|httpx|requests|aio_pika|redis\."

if grep -rEn "$FORBIDDEN_PATTERN" src/booking/domain src/booking/services --include="*.py" 2>/dev/null; then
    echo "::error::Forbidden framework/driver import found in domain or services layer"
    echo "::error::See ADR-0003: domain and services must not depend on external frameworks"
    exit 1
fi

echo "Boundary check PASSED: domain and services are framework-agnostic"
exit 0
