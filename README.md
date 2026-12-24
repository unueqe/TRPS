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
- Docker с Compose — для базы данных

### Локально

```bash
uv sync                      # поставить зависимости по uv.lock
cp .env.example .env         # создать локальную конфигурацию
docker compose up -d db      # поднять только базу данных
uv run python -m booking     # запустить сервис
```

Сервис доступен на `http://localhost:8080`, описание API — на `http://localhost:8080/docs`.

### Полностью в контейнерах

```bash
docker compose up -d --build
curl http://localhost:8080/health
```

### Тесты

```bash
uv run pytest                                                                  # весь набор
uv run pytest --cov=src/booking --cov-report=term-missing --cov-fail-under=81  # с покрытием
```

### Проверки качества

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src/ tests/
./scripts/check-boundaries.sh
./scripts/check-ubiquitous-language.sh
```

## Конфигурация

| Переменная | Обязательна | По умолчанию | Назначение |
|---|---|---|---|
| `DATABASE_URL` | да | — | Адрес PostgreSQL |
| `PORT` | нет | `8080` | Порт сервиса |
| `LOG_LEVEL` | нет | `info` | `debug` / `info` / `warning` / `error` |
| `ENVIRONMENT` | нет | `development` | `development` / `test` / `production` |
| `APP_VERSION` | нет | `0.0.0-dev` | Подставляется при сборке образа |

Сервис **не стартует**, если `DATABASE_URL` не задана или в `.env` встретилось неизвестное имя переменной. Опечатка в имени переменной окружения (`compose.yaml`, оболочка) **не** обнаруживается — сверяйте имена с этой таблицей.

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
