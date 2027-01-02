"""RFC 9457 responses for domain, validation, routing and unexpected errors."""

from collections.abc import Mapping
from http import HTTPStatus
from typing import NamedTuple

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from booking.api.middleware import REQUEST_ID_HEADER
from booking.domain import errors


class Problem(NamedTuple):
    status: int
    code: str
    title: str


_MISSING = Problem(404, "missing", "Ресурс не найден")  # noqa: RUF001
_VALIDATION = Problem(422, "validation", "Ошибка проверки данных")
_INTERNAL = Problem(500, "internal", "Внутренняя ошибка сервера")
_UNAVAILABLE = Problem(503, "unavailable", "Сервис временно недоступен")

_FORBIDDEN = Problem(403, "forbidden", "Операция недоступна для этой роли")

_DOMAIN: dict[type[errors.DomainError], tuple[Problem, tuple[str, ...], str]] = {
    errors.InvalidSession: (
        Problem(401, "unauthorized", "Недействительный или отсутствующий маркер"),
        (),
        "",
    ),
    errors.InvalidCredentials: (Problem(401, "credentials", "Неверная почта или пароль"), (), ""),
    errors.InvalidWebhook: (Problem(400, "bad-webhook", "Некорректное уведомление"), (), ""),
    errors.DuplicateResource: (
        Problem(409, "duplicate", "Такая запись уже существует"),
        (),
        "",
    ),
    errors.InvalidTariffs: (_VALIDATION, ("body",), "Проверьте границы и пересечения тарифов"),
    errors.StateConflict: (
        Problem(409, "state-conflict", "Операция недоступна в текущем состоянии"),
        (),
        "",
    ),
    errors.AccessDenied: (_FORBIDDEN, (), ""),
    errors.InvalidCursor: (_VALIDATION, ("cursor",), "Некорректный курсор страницы"),
    errors.InvalidSelection: (
        _VALIDATION,
        ("mine", "venue_id"),
        "Укажите только mine=true или venue_id",
    ),
    errors.BookingNotFound: (_MISSING, (), ""),
    errors.IdempotencyKeyReused: (
        _VALIDATION,
        ("Idempotency-Key",),
        "Ключ уже использован для другого запроса",
    ),
    errors.TariffUnavailable: (
        _VALIDATION,
        ("starts_at", "ends_at"),
        "Тариф отсутствует или неоднозначен для выбранного интервала",
    ),
    errors.InvalidPeriod: (
        _VALIDATION,
        ("starts_at", "ends_at"),
        "Проверьте начало и длительность брони",
    ),
    errors.OutsideWorkingHours: (
        _VALIDATION,
        ("starts_at", "ends_at"),
        "Интервал вне часов работы",
    ),
    errors.BookingTooLong: (_VALIDATION, ("ends_at",), "Превышена допустимая длительность"),
    errors.InvalidAmount: (_VALIDATION, ("amount",), "Сумма должна быть положительной"),
    errors.CancellationReasonRequired: (_VALIDATION, ("reason",), "Укажите причину снятия брони"),
    errors.RoomAlreadyBooked: (
        Problem(409, "room-already-booked", "Зал занят в выбранное время"),
        (),
        "",
    ),
    errors.RoomNotFound: (_MISSING, (), ""),
    errors.MusicianNotFound: (_MISSING, (), ""),
    errors.StorageUnavailable: (_UNAVAILABLE, (), ""),
}
_HTTP = {
    400: Problem(400, "bad-query", "Некорректные параметры запроса"),
    401: Problem(401, "unauthorized", "Недействительный или отсутствующий маркер"),
    403: _FORBIDDEN,
    404: _MISSING,
    409: Problem(409, "state-conflict", "Операция недоступна в текущем состоянии"),
    422: _VALIDATION,
    429: Problem(429, "rate-limit", "Слишком много попыток входа"),
    500: _INTERNAL,
    503: _UNAVAILABLE,
}


def _response(
    request: Request,
    problem: Problem,
    fields: list[dict[str, str]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    request_id = request.state.request_id
    body: dict[str, object] = {
        "type": f"urn:trps:problem:{problem.code}",
        "title": problem.title,
        "status": problem.status,
        "request_id": request_id,
    }
    if problem.status == 422:
        body["errors"] = fields or [{"field": "body", "message": problem.title}]
    response = JSONResponse(
        body, problem.status, headers=headers, media_type="application/problem+json"
    )
    response.headers[REQUEST_ID_HEADER] = request_id
    return response


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(errors.DomainError)
    async def domain(request: Request, exc: errors.DomainError) -> JSONResponse:
        rule = _DOMAIN.get(type(exc))
        if rule is None:
            structlog.get_logger().exception("unmapped_domain_error")
            return _response(request, _INTERNAL)
        problem, names, message = rule
        return _response(request, problem, [{"field": name, "message": message} for name in names])

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        if request.method == "GET" and request.url.path == "/v1/venues":
            return _response(request, _HTTP[400])
        fields = []
        for error in exc.errors():
            loc = error["loc"]
            field = ".".join(map(str, loc[1:])) or "body"
            fields.append({"field": field[:255], "message": error["msg"][:500]})
        return _response(request, _VALIDATION, fields)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        status = exc.status_code
        if status == 400 and exc.detail == "There was an error parsing the body":
            return _response(
                request, _VALIDATION, [{"field": "body", "message": "Invalid JSON encoding"}]
            )
        problem = _HTTP.get(status)
        if problem is None:
            title = HTTPStatus(status).phrase if status in HTTPStatus else "HTTP error"
            problem = Problem(status, f"http-{status}", title)
        return _response(request, problem, headers=exc.headers)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        # request_context logs the traceback before Starlette invokes this handler.
        return _response(request, _INTERNAL)
