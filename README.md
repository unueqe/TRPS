# Сервис для бронирования репетиционных точек

Веб-сервис, в котором музыкант видит свободные залы и время, бронирует и оплачивает репетицию сам, а владелец точки видит загрузку залов и не ведёт расписание вручную.

- **Команда**: Войтов Д., Пунченко Д., Шинкоренко Н.
- **Курс**: Технологии разработки программных систем, ОмГТУ, 09.03.01
- **Предметная область**: бронирование репетиционных точек (залы, слоты, брони, оплата, уведомления)

## О проекте

Сервис рассчитан на две группы пользователей:

- **музыканты и коллективы**, которые регулярно арендуют залы на несколько часов: ищут точку, смотрят свободные слоты, оборудование и цену, бронируют и оплачивают онлайн, отменяют бронь в пару шагов;
- **владельцы репетиционных точек**: публикуют залы и цены, видят брони и загрузку, не отвечают на вопросы «свободно ли?».

Успех измеряем долей броней без участия владельца, числом конфликтов (двойных броней) за месяц, временем от открытия сервиса до подтверждённой брони и долей неявок и поздних отмен. Подробности, персоны и границы MVP — в [docs/requirements.md](docs/requirements.md).

## Как запустить

### Требования

- Python 3.13 — ставится командой `uv python install` по файлу `.python-version`
- [uv](https://docs.astral.sh/uv/) — менеджер зависимостей
- Docker с Compose — для базы данных, брокера, кеша и почты

### Локально

```bash
uv sync                                  # поставить зависимости по uv.lock
cp -n .env.example .env                  # сохранить существующие настройки
# При первой настройке заполните пустой JWT_SECRET в .env значением команды openssl rand -hex 32
docker compose up -d db broker cache mailpit  # инфраструктура; api и worker — ниже
# для подключения с машины раскомментируйте ports у db в compose.yaml
uv run alembic upgrade head              # применить миграции
for f in seeds/*.sql; do
  docker compose exec -T db psql -U booking -d booking < "$f"
done
uv run python -m booking                 # запустить API
uv run python -m booking.workers.notifier  # обработчик событий (отдельный процесс)
```

Сервис доступен на `http://localhost:8080`. Только в режиме `ENVIRONMENT=development`
доступны Swagger UI (`/docs`), ReDoc (`/redoc`) и схема FastAPI (`/openapi.json`).
Контракт проекта хранится в [docs/api/openapi.yaml](docs/api/openapi.yaml).

Для браузерного клиента задайте в `.env` список разрешённых источников,
например `CORS_ALLOWED_ORIGINS=["https://studio.example"]`. Указывайте схему,
домен и при необходимости порт без пути и подстановочных знаков.
По умолчанию в разработке разрешён `http://localhost:5173`, в остальных
средах список пуст. Для отключения межсайтового доступа задайте `[]`.

### Полностью в контейнерах

```bash
# Перед запуском задайте JWT_SECRET в .env (openssl rand -hex 32).
docker compose up -d --build
docker compose run --rm --no-deps api alembic upgrade head
for f in seeds/*.sql; do
  docker compose exec -T db psql -U booking -d booking < "$f"
done
curl http://localhost:8080/health
```

Схема и данные для разработки загружаются повторяемо: Alembic не применяет
уже применённые версии, а `seeds/*.sql` используют `ON CONFLICT (id) DO NOTHING`.

### Проверка сохранности после перезапуска

Требование `NFR-04`: подтверждённая бронь должна пережить перезапуск сервиса.
Для конфигурации в контейнерах:

```bash
curl -s -X POST http://localhost:8080/bookings -H 'Content-Type: application/json' -d '{
  "room_id": "11111111-1111-1111-1111-111111111111",
  "musician_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1",
  "starts_at": "2030-10-14T09:00:00Z",
  "ends_at": "2030-10-14T12:00:00Z"}'
docker compose exec -T db psql -U booking -d booking \
  -c "SELECT id, status FROM bookings ORDER BY created_at DESC LIMIT 1;"
docker compose restart api
# Повторная бронь того же интервала после перезапуска: 409 ожидаем.
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8080/bookings \
  -H 'Content-Type: application/json' -d '{
  "room_id": "11111111-1111-1111-1111-111111111111",
  "musician_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1",
  "starts_at": "2030-10-14T09:00:00Z",
  "ends_at": "2030-10-14T12:00:00Z"}'
```

### Тесты

Тесты разделены по уровням: `tests/unit/` — быстрый прогон без базы,
`tests/integration/` — PostgreSQL в контейнере, `tests/contract/` — контракт
OpenAPI, `tests/e2e/` — сквозные сценарии через API и базу.

```bash
uv run pytest tests/unit -q                    # быстрый прогон без базы
docker compose up -d --wait broker cache db    # для интеграционных тестов
uv run pytest tests/integration -q             # PostgreSQL, RabbitMQ и Valkey
uv run pytest tests/contract -q                # соответствие описанию API
uv run pytest -q                               # весь набор (≤ 60 с, NFR-05)
uv run pytest tests/unit --cov=src/booking --cov-branch --cov-fail-under=70
```

Интеграционные тесты с брокером и кешем запускают потребителей внутри теста:
служба `worker` для этого не нужна.

Покрытие по ветвям замеряется на быстрых тестах. Стратегия, техники
проектирования, метрики и журнал хрупких тестов — в [docs/testing/](docs/testing/).

### Проверки качества

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src/ tests/
bash ./scripts/check-boundaries.sh
bash ./scripts/check-ubiquitous-language.sh
uv export --frozen --no-hashes --no-emit-project --format requirements-txt -o requirements-audit.txt
uv run pip-audit --strict -r requirements-audit.txt
```

### Нагрузочная проверка NFR-01

После запуска Compose и загрузки `seeds/*.sql`, затем `tests/load/seed.sql`:

```bash
docker run --rm -i --network host grafana/k6 run - < tests/load/smoke.js -e BASE_URL=http://localhost:8080
docker run --rm -i --network host grafana/k6 run - < tests/load/saturation.js -e BASE_URL=http://localhost:8080
```

Условия и результаты замеров — в [docs/testing/metrics.md](docs/testing/metrics.md).

## Конфигурация

| Переменная | Обязательна | По умолчанию | Назначение |
|---|---|---|---|
| `DATABASE_URL` | да | — | Адрес PostgreSQL |
| `BROKER_URL` | да | — | Адрес RabbitMQ (AMQP) |
| `CACHE_URL` | да | — | Адрес Valkey (Redis-совместимый) |
| `JWT_SECRET` | да | — | Секрет подписи маркеров, не короче 32 символов |
| `SMTP_HOST` | нет | `mailpit` | Почтовый сервер обработчика |
| `SMTP_PORT` | нет | `1025` | Порт почтового сервера |
| `NOTIFICATION_MAX_ATTEMPTS` | нет | `3` | Число попыток доставки (1–10) |
| `SLOTS_CACHE_TTL_SECONDS` | нет | `5` | Срок жизни кеша слотов (0–300) |
| `PROCESSED_EVENTS_TTL_HOURS` | нет | `24` | Срок хранения отметок событий (1–168) |
| `PROCESSING_LEASE_SECONDS` | нет | `60` | Аренда обработки события (10–600) |
| `PORT` | нет | `8080` | Порт сервиса |
| `LOG_LEVEL` | нет | `info` | `debug` / `info` / `warning` / `error` |
| `ENVIRONMENT` | нет | `development` | `development` / `test` / `production` |
| `APP_VERSION` | нет | `0.0.0-dev` | Подставляется при сборке образа |

Сервис **не стартует**, если `DATABASE_URL`, `BROKER_URL`, `CACHE_URL` или `JWT_SECRET` не заданы, или в `.env` встретилось неизвестное имя переменной. Опечатка в имени переменной окружения (`compose.yaml`, оболочка) **не** обнаруживается — сверяйте имена с этой таблицей.

## Как внести изменение

1. Создайте ветку от `main`: `git switch -c feat/<короткое-описание>`
2. Внесите изменения, закоммитьте по [соглашению о коммитах](CONTRIBUTING.md)
3. Отправьте ветку и откройте запрос на слияние
4. Дождитесь зелёного конвейера и ревью второго участника

Подробные правила — в [CONTRIBUTING.md](CONTRIBUTING.md).

## Настройка окружения разработчика

Один раз после клонирования установите хуки:

```bash
pip install pre-commit
pre-commit install
```

## Документация

| Документ | Содержание |
|---|---|
| [docs/architecture/overview.md](docs/architecture/overview.md) | **Начните отсюда**: что за система, из чего, какие решения |
| [docs/architecture/README.md](docs/architecture/README.md) | Диаграммы (C4, сценарий, модель данных): указатель и результат сверки |
| [docs/architecture/async-decisions.md](docs/architecture/async-decisions.md) | Решения по брокеру, кешу, повторам и очереди отказов |
| [docs/runbooks/async.md](docs/runbooks/async.md) | Очереди, очередь отказов, кеш и признаки неполадок |
| [docs/architecture/data-notes.md](docs/architecture/data-notes.md) | Расхождения схемы с моделью ЛР 2Г, планы запросов, «расширяй-затем-сжимай» |
| [docs/api/resources.md](docs/api/resources.md) | Перечень ресурсов и операций REST API |
| [docs/requirements.md](docs/requirements.md) | Проблема, персоны, путь пользователя, MVP, границы |
| [docs/traceability.md](docs/traceability.md) | Требование → решение → код → проверка |
| [docs/adr/README.md](docs/adr/README.md) | Журнал архитектурных решений |
| [docs/customer-journey-map.md](docs/customer-journey-map.md) | Карта пути клиента |
| [docs/user-story-map.md](docs/user-story-map.md) | Карта историй, позвоночник MVP, слои релизов |
| [docs/roadmap.md](docs/roadmap.md) | Дорожная карта |
| [docs/gantt.md](docs/gantt.md) | План семестра |
| [docs/process.md](docs/process.md) | Процесс команды, DoR, DoD |
| [docs/refactoring-notes.md](docs/refactoring-notes.md) | Заметки по рефакторингу |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | Журнал изменений |
