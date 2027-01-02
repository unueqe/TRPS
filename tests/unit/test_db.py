"""The database boundary turns connection failures into a clear domain error."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, cast

import pytest

from booking.adapters.db import UnitOfWork
from booking.domain.errors import StorageUnavailable


class BrokenPool:
    def acquire(self) -> Any:
        raise ConnectionRefusedError("database is down")


async def test_unavailable_database_is_a_service_error() -> None:
    with pytest.raises(StorageUnavailable) as error:
        async with UnitOfWork(cast(Any, BrokenPool())).begin() as _connection:
            pass
    assert isinstance(error.value.__cause__, ConnectionRefusedError)
    assert "database is down" not in str(error.value)


class BrokenConnection:
    def transaction(self) -> Any:
        raise ConnectionRefusedError("transaction cannot start")


class TransactionPool:
    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[BrokenConnection]:
        yield BrokenConnection()


async def test_failure_inside_the_transaction_boundary_is_mapped() -> None:
    with pytest.raises(StorageUnavailable):
        async with UnitOfWork(cast(Any, TransactionPool())).begin():
            pass


async def test_query_timeout_is_a_service_error() -> None:
    class TimeoutConnection:
        def transaction(self) -> Any:
            raise TimeoutError("query exceeded command_timeout")

    class TimeoutPool:
        @asynccontextmanager
        async def acquire(self) -> AsyncIterator[TimeoutConnection]:
            yield TimeoutConnection()

    with pytest.raises(StorageUnavailable):
        async with UnitOfWork(cast(Any, TimeoutPool())).begin():
            pass
