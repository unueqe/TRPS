# Инструкция: асинхронная часть

## Посмотреть состояние очередей

    docker compose exec broker rabbitmqctl list_queues name messages consumers

Рабочие очереди две — `booking.notifications` и `booking.cache-invalidation`,
у каждой своя очередь отказов с суффиксом `.dlq`. Потребители — две
очереди в процессе `worker`, у каждой свой канал и свой предел выборки.

| Что видно | Что означает |
|---|---|
| `messages` растёт, `consumers` = 0 | Обработчик не запущен или отвалился |
| `messages` растёт, `consumers` > 0 | Обработчик не успевает: смотреть его журнал |
| Очередь отказов непуста | Есть сообщения, требующие разбора |

## Разобрать очередь отказов

    docker compose exec broker rabbitmqadmin get queue=booking.notifications.dlq count=10

В заголовках каждого сообщения: `x-attempts`, `x-failure-kind`,
`x-failure-reason`, `x-failed-at`, `x-original-routing-key`.

| `x-failure-kind` | Что делать |
|---|---|
| `PermanentFailure` | Разобрать причину. Повторная отправка не поможет, пока не исправлено |
| `TransientFailure` | Внешняя система была недоступна. После восстановления отправить обратно в рабочую очередь |
| Другое (`KeyError`, `TypeError`…) | Дефект в коде обработчика. Исправить, выпустить, затем отправить обратно |

## Отправить сообщения из очереди отказов обратно

Перенос между очередями делает модуль RabbitMQ `shovel`; в образе он есть,
но выключен. Включить (до пересоздания контейнера брокера):

    docker compose exec broker rabbitmq-plugins enable rabbitmq_shovel rabbitmq_shovel_management

Затем в панели управления: Queues → `booking.notifications.dlq` →
Move messages → в поле назначения `booking.notifications` → Move messages.
Переносятся все сообщения очереди отказов.

**Перед этим** убедитесь, что причина устранена: иначе сообщения пройдут
три попытки и вернутся. Счётчик попыток у возвращённого сообщения
начинается заново: в очередь отказов `x-attempt` не переносится.
Вид события сообщение несёт в `x-original-routing-key`, поэтому обработчик
разбирает его верно, хотя возвращено оно по имени очереди.

## Кеш

    docker compose exec cache valkey-cli keys 'slots:*'
    docker compose exec cache valkey-cli ttl slots:11111111-1111-1111-1111-111111111111:2026-12-01
    docker compose exec cache valkey-cli del slots:11111111-1111-1111-1111-111111111111:2026-12-01

**Полная очистка кеша безопасна**: источник истины — база, при промахе
данные читаются оттуда.

    docker compose exec -T cache valkey-cli --scan --pattern 'slots:*' | \
      xargs -r docker compose exec -T cache valkey-cli del

**Таблицу обработанных идентификаторов (`processed:*`) очищать нельзя**:
это приведёт к повторной обработке событий, доставленных повторно.
Это единственное в Valkey, чего нет в базе (до счётчиков ограничения
частоты в ЛР 7). Значение ключа — `in_progress` (аренда, 60 с) или `done`
(24 часа), долговечность включена параметром `--appendonly yes`:

    docker compose exec cache valkey-cli get processed:<event_id>
    docker compose exec cache valkey-cli ttl processed:<event_id>

## Признаки неполадок и первые шаги

| Признак | Первое, что проверить |
|---|---|
| Оповещения не приходят | `list_queues`: есть ли потребители; журнал обработчика; `event_publish_failed` в журнале API |
| Оповещения приходят дважды | Не дольше ли обработка срока аренды; ставится ли `done` (в журнале `dedup_mark_failed`); `ttl` ключей `processed:*` |
| Событие подолгу не обрабатывается, в журнале `event_retry_scheduled` с задержкой 60 с | Аренда упавшего обработчика: дождаться её истечения, это штатно |
| Список слотов показывает устаревшую занятость | Работает ли обработчик сброса кеша; привязана ли `booking.cache-invalidation` ко всем трём видам (`created`, `cancelled`, `withdrawn`); есть ли `cache_invalidation_failed` в журнале |
| Бронирование медленное | Не ждёт ли публикация брокера: проверить `command_timeout` и таймаут публикации (2 с) |
| В журнале `cache_unavailable` | Кеш недоступен; система работает медленнее. Проверить службу `cache` |
| Бронирование отвечает `503` | База данных недоступна. Проверить службу `db`; API вернёт `unavailable`, а не `500` с трассировкой |
| Сообщение после исправления вернулось в очередь отказов | Проверить `x-failure-reason`; убедиться, что `x-attempt` сброшен при переносе через `shovel` |
