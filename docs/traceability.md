# Матрица прослеживаемости

Связывает требования с решениями, проверками и кодом.
Обновляется **в том же запросе на слияние**, в котором меняется требование,
решение или тест. Полнота матрицы проверяется на защите (ЛР 9Б).

**Состояния**: `Записано` → `Спроектировано` → `Реализовано` → `Проверено`

## Функциональные требования

| ID | Требование | Приоритет | Источник | Решение | Код | Проверка | Состояние |
|---|---|---|---|---|---|---|---|
| `FR-01` | Размещение точки владельцем | Must | Персона «Владелец» | — | `src/booking/api/catalog.py` | `tests/test_postgres_api.py` | Частично |
| `FR-02` | Просмотр вариантов точек | Must | Персона «Музыкант» | [ADR-0005](adr/0005-no-cache-for-availability.md), [ADR-0006](adr/0006-data-access.md) | `src/booking/services/catalog.py`, `migrations/versions/0001_initial_schema.py`, `migrations/versions/0002_indexes.py` | `tests/test_postgres_api.py` | Реализовано |
| `FR-03` | Бронирование точки на дату | Must | Персона «Музыкант» | [ADR-0003](adr/0003-architecture-style.md), [ADR-0005](adr/0005-no-cache-for-availability.md), [ADR-0006](adr/0006-data-access.md) | `src/booking/services/reservations.py`, `src/booking/services/booking_service.py`, `src/booking/adapters/postgres_booking_repository.py`, `src/booking/api/bookings.py`, `migrations/versions/0001_initial_schema.py` | `tests/test_postgres_api.py`, `tests/test_booking_service.py`, `tests/test_bookings_api.py`, `tests/test_postgres_booking_repository.py` (включая `AC-03.3`) | Частично |
| `FR-04` | Оплата бронирования | Must | Персона «Музыкант» | [ADR-0003](adr/0003-architecture-style.md), [ADR-0004](adr/0004-authentication-strategy.md), [ADR-0006](adr/0006-data-access.md) | `src/booking/services/payments.py`, `src/booking/domain/models.py` (`PaymentInfo`), `src/booking/adapters/postgres_booking_repository.py`, `migrations/versions/0001_initial_schema.py` | `tests/test_postgres_api.py` | Частично |
| `FR-05` | Получение напоминания | Should | Персона «Музыкант» | [ADR-0003](adr/0003-architecture-style.md) | — | — | Записано |
| `FR-06` | Ведение истории (аудит) | Should | Сторона «Эксплуатация» | [ADR-0004](adr/0004-authentication-strategy.md) | — | — | Записано |
| `FR-07` | Подтверждение брони с деталями | Must | Путь пользователя (обратная проверка), моделирование событий (ЛР 2Б) | [ADR-0003](adr/0003-architecture-style.md) | — | — | Записано |
| `FR-08` | Отмена брони музыкантом | Must | Путь пользователя (обратная проверка), моделирование событий (ЛР 2Б), критерий MVP | [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/services/reservations.py` | `tests/test_postgres_booking_repository.py` | Частично |
| `FR-09` | Модерация точки | Must | MVP (ручная проверка объявлений), моделирование событий (ЛР 2Б) | [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/services/catalog.py` | `tests/test_postgres_api.py` | Частично |
| `FR-13` | Снятие брони владельцем | Should | Путь пользователя (обратная проверка), моделирование событий (ЛР 2Б) | [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/services/reservations.py` | `tests/test_postgres_booking_repository.py` | Частично |

## Требования к качеству

| ID | Требование | Приоритет | Сторона | Решение | Код | Проверка | Состояние |
|---|---|---|---|---|---|---|---|
| `NFR-01` | 95 % запросов слотов ≤ 300 мс | Should | Пользователь | [ADR-0005](adr/0005-no-cache-for-availability.md); рассмотрено, не повлияло: [ADR-0002](adr/0002-backend-language.md), [ADR-0003](adr/0003-architecture-style.md), [ADR-0004](adr/0004-authentication-strategy.md) | — | — | Записано |
| `NFR-02` | Маркер на операции с бронями | Must | Заказчик | [ADR-0004](adr/0004-authentication-strategy.md) | — | — | Записано |
| `NFR-03` | Структурный JSON-лог | Should | Эксплуатация | — | `src/booking/logging.py`, `src/booking/api/middleware.py` | Проверка журнала, шаг 9 | Реализовано |
| `NFR-04` | Сохранность при перезапуске | Must | Эксплуатация | [ADR-0003](adr/0003-architecture-style.md), [ADR-0006](adr/0006-data-access.md) | `src/booking/adapters/db.py`, `src/booking/adapters/postgres_booking_repository.py`, `src/booking/api/dependencies.py`, `migrations/versions/0001_initial_schema.py` | `tests/test_postgres_booking_repository.py`, `tests/test_migrations.py`; [проверка перезапуском в README](../README.md#проверка-сохранности-после-перезапуска) | Реализовано |
| `NFR-05` | Прогон тестов ≤ 60 с | Should | Разработка | [ADR-0001](adr/0001-record-architecture-decisions.md), [ADR-0002](adr/0002-backend-language.md), [ADR-0003](adr/0003-architecture-style.md), [ADR-0004](adr/0004-authentication-strategy.md), [ADR-0005](adr/0005-no-cache-for-availability.md) | `.github/workflows/ci.yml` | Порог в конвейере | Реализовано |
| `NFR-06` | Версия и среда запущенного экземпляра доступны через API | Should | Эксплуатация | — | `src/booking/api/system.py`, `src/booking/config.py` | `tests/test_system_api.py`: запрос `GET /version` возвращает HTTP 200 и настроенные `version` и `environment` | Реализовано |

## Конфликты требований и ограничения → решения

| Что | Где решено |
|---|---|
| `К-1`: `NFR-01` против актуальной занятости слотов | [ADR-0005](adr/0005-no-cache-for-availability.md): без кеша на старте, пересмотр по результатам нагрузочной проверки (ЛР 5) |
| `К-2`: `NFR-02` против открытого просмотра каталога | [ADR-0004](adr/0004-authentication-strategy.md): перечень открытых обработчиков, остальное закрыто по умолчанию |
| `К-3`: `NFR-04` против простоты развёртывания | [ADR-0003](adr/0003-architecture-style.md): одна база PostgreSQL (`C-02`), одно приложение |
| `C-01`: Python + FastAPI | [ADR-0002](adr/0002-backend-language.md) |

## Критерии приёмки и проверки

| Критерий | Требование | Тест или план проверки |
|---|---|---|
| `AC-03.5–03.6` стоимость | `FR-03` | `test_fixed_price_and_foreign_cancellation` |
| `AC-03.7` повтор создания | `FR-03` | `test_retry_and_rate_change` |
| `AC-04.2` идемпотентность оплаты (повторный вебхук) | `FR-04` | `test_payment_round_trip` |
| `AC-08.3`, `AC-08.5` срок отмены | `FR-08` | `test_cancellation_boundary` |
| `AC-08.4`, `AC-13.4` чужая бронь | `FR-08`, `FR-13`, `NFR-02` | `test_fixed_price_and_foreign_cancellation` |
| Вид маркера | `NFR-02` | ЛР 4Б, отказ 401 для JWT без `typ`, с другим типом и для обновляющего маркера вместо JWT |
| `AC-07.1` подтверждение с деталями (зал, время, контакты) | `FR-07` | ЛР 4Б: интеграционный тест с эмуляцией уведомлений |
| `AC-13.1` снятие брони с указанием причины | `FR-13` | `test_cancel_and_rebook` |

## Обратная проверка: шаг пути пользователя без требования

| Шаг пути (из Карты пути) | Из какого требования следует |
|---|---|
| Нашёл точку, выбрал слот | `FR-02` |
| Забронировал и оплатил | `FR-03`, `FR-04` |
| **Получил подтверждение (зал, время, контакты)** | `FR-07` |
| **Владелец видит, кто пришёл (встреча на месте)** | `FR-13` |
| **Отменил бронь** | `FR-08` (для музыканта) |
| **Опубликовал объявление** | `FR-01` (создание), `FR-09` (проверка модератором) |
