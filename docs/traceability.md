# Матрица прослеживаемости

Связывает требования с решениями, проверками и кодом.
Обновляется **в том же запросе на слияние**, в котором меняется требование,
решение или тест. Полнота матрицы проверяется на защите (ЛР 9Б).

**Состояния**: `Записано` → `Спроектировано` → `Частично` → `Реализовано` → `Проверено`

«Частично» означает, что выполнена часть сценария. «Реализовано» означает,
что основной сценарий работает на уровне API. Пробелы в проверках и отличия
от критериев приёмки перечислены ниже.

## Функциональные требования

Для операций ЛР 4Б см. [связь требований с маршрутами и ролями](api/resources.md)
и [контракт OpenAPI](api/openapi.yaml). В задании `contract` тесты
`test_business_routes` и `test_protected_errors` сверяют маршруты и защиту.
`scripts/check_contract.py` проверяет ответы через Schemathesis и выполняет
сценарий от входа до оплаты и выхода.

| ID | Требование | Приоритет | Источник | Решение | Код | Проверка | Состояние |
|---|---|---|---|---|---|---|---|
| `FR-01` | Размещение точки владельцем | Should | Персона «Владелец» | [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/api/catalog.py`, `src/booking/services/catalog.py` | `tests/integration/test_postgres_api.py`, `tests/contract/test_openapi_contract.py`, `tests/unit/test_catalog_service.py` | Реализовано |
| `FR-02` | Просмотр вариантов точек | Must | Персона «Музыкант» | [ADR-0005](adr/0005-no-cache-for-availability.md), [ADR-0006](adr/0006-data-access.md) | `src/booking/services/catalog.py`, `migrations/versions/0001_initial_schema.py`, `migrations/versions/0002_indexes.py`, `src/booking/api/catalog.py` | `tests/integration/test_postgres_api.py`, `tests/contract/test_openapi_contract.py`, `tests/unit/test_catalog_service.py` | Реализовано |
| `FR-03` | Бронирование точки на дату | Must | Персона «Музыкант» | [ADR-0003](adr/0003-architecture-style.md), [ADR-0005](adr/0005-no-cache-for-availability.md), [ADR-0006](adr/0006-data-access.md) | `src/booking/services/reservations.py`, `src/booking/services/booking_service.py`, `src/booking/adapters/postgres_booking_repository.py`, `src/booking/api/bookings.py`, `migrations/versions/0001_initial_schema.py`, `src/booking/adapters/postgres_booking_details.py`, `migrations/versions/0006_booking_keys.py` | `tests/integration/test_postgres_api.py`, `tests/integration/test_postgres_booking_repository.py`, `tests/unit/test_booking_service.py`, `tests/unit/test_bookings_api.py`, `tests/unit/test_booking_rules.py`, `tests/unit/test_domain_models.py`, `tests/unit/test_pricing.py`, `tests/contract/test_openapi_contract.py`, `tests/contract/test_authorisation.py` | Реализовано |
| `FR-04` | Оплата бронирования | Must | Персона «Музыкант» | [ADR-0003](adr/0003-architecture-style.md), [ADR-0004](adr/0004-authentication-strategy.md), [ADR-0006](adr/0006-data-access.md) | `src/booking/services/payments.py`, `src/booking/domain/models.py` (`PaymentInfo`), `src/booking/adapters/postgres_booking_repository.py`, `migrations/versions/0001_initial_schema.py`, `src/booking/api/payments.py` | `tests/integration/test_postgres_api.py`, `tests/contract/test_authorisation.py`, `tests/unit/test_payments_service.py`, `tests/e2e/test_booking_lifecycle.py` | Частично |
| `FR-05` | Получение напоминания | Should | Персона «Музыкант» | [ADR-0003](adr/0003-architecture-style.md) | — | — | Записано |
| `FR-06` | Ведение истории (аудит) | Must | Сторона «Эксплуатация» | [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/adapters/postgres_booking_repository.py`, `src/booking/logging.py` | `tests/integration/test_postgres_booking_repository.py`, `tests/e2e/test_booking_lifecycle.py` | Реализовано |
| `FR-07` | Подтверждение брони с деталями | Must | Путь пользователя (обратная проверка), моделирование событий (ЛР 2Б) | [ADR-0003](adr/0003-architecture-style.md) | `src/booking/services/booking_service.py`, `src/booking/domain/events.py`, `src/booking/adapters/rabbitmq_publisher.py`, `src/booking/workers/notifier.py`, `src/booking/adapters/smtp_mail.py` | `tests/unit/test_booking_service.py`, `tests/unit/test_notifier.py`, `tests/integration/test_event_flow.py`, `tests/integration/test_resilience.py`, `tests/unit/test_bookings_api.py`, `tests/e2e/test_booking_lifecycle.py` | Частично |
| `FR-08` | Отмена брони музыкантом | Must | Путь пользователя (обратная проверка), моделирование событий (ЛР 2Б), критерий MVP | [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/services/reservations.py`, `src/booking/api/bookings.py`, `src/booking/adapters/postgres_booking_repository.py` | `tests/integration/test_postgres_booking_repository.py`, `tests/unit/test_bookings_api.py`, `tests/integration/test_postgres_api.py`, `tests/unit/test_cancellation_decision_table.py`, `tests/unit/test_booking_state_transitions.py`, `tests/unit/test_booking_access_pairwise.py`, `tests/e2e/test_booking_lifecycle.py` | Проверено |
| `FR-09` | Модерация точки | Must | MVP (ручная проверка объявлений), моделирование событий (ЛР 2Б) | [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/services/catalog.py`, `src/booking/api/catalog.py` | `tests/integration/test_postgres_api.py`, `tests/contract/test_openapi_contract.py`, `tests/unit/test_catalog_service.py` | Реализовано |
| `FR-13` | Снятие брони владельцем | Should | Путь пользователя (обратная проверка), моделирование событий (ЛР 2Б) | [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/services/reservations.py`, `src/booking/api/bookings.py`, `src/booking/adapters/postgres_booking_repository.py`, `src/booking/workers/notifier.py`, `src/booking/workers/cache_invalidator.py` | `tests/integration/test_postgres_booking_repository.py`, `tests/unit/test_bookings_api.py`, `tests/integration/test_postgres_api.py`, `tests/unit/test_cancellation_decision_table.py`, `tests/unit/test_booking_state_transitions.py`, `tests/unit/test_booking_access_pairwise.py`, `tests/integration/test_resilience.py`, `tests/integration/test_cache.py`, `tests/e2e/test_booking_lifecycle.py` | Проверено |

## Требования к качеству

| ID | Требование | Приоритет | Сторона | Решение | Код | Проверка | Состояние |
|---|---|---|---|---|---|---|---|
| `NFR-01` | 95 % запросов слотов ≤ 300 мс | Should | Пользователь | [ADR-0005](adr/0005-no-cache-for-availability.md), [async-decisions.md](architecture/async-decisions.md); рассмотрено, не повлияло: [ADR-0002](adr/0002-backend-language.md), [ADR-0003](adr/0003-architecture-style.md), [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/adapters/postgres_catalog.py`, `migrations/versions/0002_indexes.py`, `src/booking/services/slot_query.py`, `src/booking/adapters/valkey_cache.py`, `src/booking/workers/cache_invalidator.py` | `tests/unit/test_slot_query.py`, `tests/integration/test_cache.py`, `tests/load/smoke.js`, `tests/load/saturation.js`, `tests/load/seed.sql`; результаты — [metrics.md](testing/metrics.md) | Проверено |
| `NFR-02` | JWT доступа и права на операции с бронями | Must | Заказчик / Пользователь | [ADR-0004](adr/0004-authentication-strategy.md) | `src/booking/api/auth.py`, `src/booking/api/security.py`, `src/booking/api/dependencies.py`, `src/booking/services/reservations.py`, `migrations/versions/0007_users_password_hash.py` | `tests/unit/test_security.py`, `tests/contract/test_authorisation.py`, `tests/unit/test_auth.py`, `tests/contract/test_openapi_contract.py`, `tests/integration/test_postgres_api.py`, `tests/unit/test_security_headers.py`, `tests/unit/test_booking_access_pairwise.py` | Проверено |
| `NFR-03` | Структурный JSON-лог | Should | Эксплуатация | — | `src/booking/logging.py`, `src/booking/api/middleware.py` | `tests/unit/test_api_errors.py`, `tests/unit/test_system_api.py` | Реализовано |
| `NFR-04` | Сохранность при перезапуске | Must | Эксплуатация | [ADR-0003](adr/0003-architecture-style.md), [ADR-0006](adr/0006-data-access.md) | `src/booking/adapters/db.py`, `src/booking/adapters/postgres_booking_repository.py`, `src/booking/api/dependencies.py`, `migrations/versions/0001_initial_schema.py` | `tests/integration/test_postgres_booking_repository.py`, `tests/integration/test_migrations.py`; [проверка перезапуском в README](../README.md#проверка-сохранности-после-перезапуска) | Реализовано |
| `NFR-05` | Тесты ≤ 60 с, развёртывание ≤ 10 мин и ≤ 5 команд | Should | Разработка | [ADR-0001](adr/0001-record-architecture-decisions.md), [ADR-0002](adr/0002-backend-language.md), [ADR-0003](adr/0003-architecture-style.md), [ADR-0004](adr/0004-authentication-strategy.md), [ADR-0005](adr/0005-no-cache-for-availability.md) | `.github/workflows/ci.yml` | Полный прогон: замер ЛР 5 — 262 теста за 9,24 с; в ЛР 6А добавлены тесты асинхронной части; порог 60 с проверяется в задании `quality`; замер в [metrics.md](testing/metrics.md). Развёртывание на чистой машине не замерено. | Частично |
| `NFR-06` | Версия и среда запущенного экземпляра доступны через API | Should | Эксплуатация | — | `src/booking/api/system.py`, `src/booking/config.py` | `tests/unit/test_system_api.py`: запрос `GET /version` возвращает HTTP 200 и настроенные `version` и `environment` | Реализовано |

## Конфликты требований и ограничения → решения

| Что | Где решено |
|---|---|
| `К-1`: `NFR-01` против актуальной занятости слотов | [ADR-0005](adr/0005-no-cache-for-availability.md): без кеша на старте, пересмотр по результатам нагрузочной проверки (ЛР 5) |
| `К-2`: `NFR-02` против открытого просмотра каталога | [ADR-0004](adr/0004-authentication-strategy.md): перечень открытых обработчиков, остальное закрыто по умолчанию |
| `К-3`: `NFR-04` против простоты развёртывания | [ADR-0003](adr/0003-architecture-style.md): одна база PostgreSQL (`C-02`), одно приложение |
| `C-01`: Python + FastAPI | [ADR-0002](adr/0002-backend-language.md) |

## Критерии приёмки и проверки

| Критерий | Требование | Что проверено и что осталось |
|---|---|---|
| `AC-01.1`, `AC-01.2` | `FR-01` | `test_manage_catalog` проверяет создание точки, зала, тарифа и конфликт 409. Дубль проверен у того же владельца. Для другого владельца нужна отдельная проверка. Заголовок ошибки общий «Такая запись уже существует». |
| `AC-01.3`, `AC-01.4` | `FR-01` | `test_manage_catalog` добавляет один зал. Проверить пять залов, пустые название и адрес и поля в ответе 422. |
| `AC-02.1`, `AC-02.2`, `AC-02.3` | `FR-02` | `test_public_catalog` проверяет видимость точек, залы, слоты и пустой список. Сообщение «Ничего не найдено» относится к клиенту. Проверить страницу ровно на `limit` записей. |
| `AC-02.4` | `FR-02` | `test_public_catalog` проверяет недопустимый лимит. Отдельно проверить поиск со спецсимволами и запрос длиннее 255 символов. |
| `AC-03.1`, `AC-03.2`, `AC-03.3` | `FR-03` | `test_booking_is_created`, `test_slot_occupancy`, `test_overlapping_booking_is_rejected`, `test_overlap_boundaries`, `test_touching_intervals_are_allowed` и `test_touching_intervals_do_not_overlap_in_either_direction` проверяют создание, занятость, пересечение и смежные интервалы. |
| `AC-03.4` | `FR-03` | `test_invalid_interval_is_rejected` проверяет 422. Дополнительно проверить указание поля `ends_at` в ошибке. |
| `AC-03.5`, `AC-03.6` | `FR-03` | `test_fixed_price_and_foreign_cancellation` проверяет сумму по двум тарифам, её сохранение и отказ при пробеле в тарифах. |
| `AC-03.7` | `FR-03` | `test_retry_and_rate_change` и `test_concurrent_retry_and_expiration` проверяют повторы, изменение тела, конкурентные запросы и истечение срока ключа. |
| `AC-04.1`, `AC-04.2` | `FR-04` | `test_payment_round_trip` проверяет статус `paid`, единственную запись `BookingPaid` и 409 при повторе. Получение подтверждения музыкантом не проверено. |
| `AC-04.3`, `AC-04.4` | `FR-04` | `test_payment_round_trip` и `test_registered_musician_flow` проверяют повтор до подтверждения, 400 при несовпадении суммы и отрицательную сумму. Таймаут шлюза не проверяется: внешний шлюз недоступен. |
| `AC-05.1`, `AC-05.2`, `AC-05.3`, `AC-05.4` | `FR-05` | Предстоит проверить планировщик, границу 24 часов, пропуск отменённых и снятых броней и обработку неверного контакта. |
| `AC-06.1`, `AC-06.2`, `AC-06.3`, `AC-06.4` | `FR-06` | `test_withdrawn_booking_reads_reason_and_author_from_events` проверяет данные события в БД. Для журнала приложения отдельно проверить состав записи, порядок под нагрузкой, ограничение длины и скрытие секретов. |
| `AC-07.1` | `FR-07` | `test_event_flow.py` проверяет, что событие `BookingCreated` доставляется обработчиком и письмо уходит на адрес музыканта; `test_notifier.py` проверяет тему и текст письма. В письме есть идентификатор зала и время, но нет названия зала и контактов точки. |
| `AC-07.2`, `AC-07.3` | `FR-07` | `test_resilience.py` проверяет временный отказ почты: повтор и очередь отказов, бронь не откатывается; при отказе брокера бронь создаётся (`test_broker_failure_does_not_break_booking`). Неизвестный адрес считается постоянным отказом (`test_notifier.py`). |
| `AC-08.1`, `AC-08.2` | `FR-08` | `test_cancel_and_rebook`, `test_cancellation_decision_table`, `test_forbidden_state_transitions` и `test_cancellation_access_pairwise_table` проверяют отмену, 409 при повторе, оплаченную бронь, все конечные статусы и повторную бронь слота. |
| `AC-08.3`, `AC-08.5` | `FR-08` | `test_cancellation_boundary` и `test_cancellation_decision_table` проверяют ровно 24 часа и опоздание на секунду на уровне сервиса и API. |
| `AC-08.4`, `AC-13.4` | `FR-08`, `FR-13`, `NFR-02` | `test_fixed_price_and_foreign_cancellation` проверяет 404 для чужой брони у обеих ролей и неизменность данных. |
| `AC-09.1`, `AC-09.2`, `AC-09.3`, `AC-09.4` | `FR-09` | `test_moderation` проверяет решение, видимость, повтор, автора и причину до 500 символов. Проверить события `VenueApproved` и `VenueRejected` в журнале. При отсутствии причины тест проверяет 422, но не имя поля `reason`. |
| `AC-13.1`, `AC-13.2`, `AC-13.3` | `FR-13` | `test_real_role_boundaries`, `test_cancel_and_rebook`, `test_cancellation_decision_table` и `test_owner_withdrawal_flow` проверяют обязательность причины, статус `withdrawn`, запись причины и автора в `booking_events` и 409 при повторном снятии. `test_withdrawal_tells_the_musician_why` и `test_cache_invalidated_after_create_cancel_and_withdraw` проверяют письмо с причиной и сброс кеша. |
| Вид и срок действия JWT | `NFR-02` | `test_access` проверяет обязательные поля, тип и срок. `test_session` проверяет 401 для обновляющего маркера вместо JWT, `test_expired_access_rejected` — для просроченного JWT. |
| Права на операции | `NFR-02` | `test_protected_errors` проверяет 401 без JWT. `test_real_role_boundaries` проверяет доступ с реальными маркерами, в том числе 403 для модератора при отмене и 404 для другого музыканта. |

## Обратная проверка: шаг пути пользователя без требования

| Шаг пути (из Карты пути) | Из какого требования следует |
|---|---|
| Нашёл точку, выбрал слот | `FR-02` |
| Забронировал и оплатил | `FR-03`, `FR-04` |
| **Получил подтверждение (зал, время, контакты)** | `FR-07` |
| **Владелец видит, кто пришёл (встреча на месте)** | Отметка прихода исключена из MVP (Won't) |
| **Владелец снимает бронь с указанием причины** | `FR-13` |
| **Отменил бронь** | `FR-08` (для музыканта) |
| **Опубликовал объявление** | `FR-01` (создание), `FR-09` (проверка модератором) |
