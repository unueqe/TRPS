# Проектирование тестов

Случаи получены техниками, а не интуицией. Ожидания взяты из критериев
приёмки `docs/requirements.md` и инвариантов ЛР 2Б, **не из кода**.

## § 1. Классы эквивалентности: длительность брони

Правило: бронь длится от 30 минут до 4 часов, лежит внутри рабочих часов
зала (08:00–22:00) и не начинается в прошлом. Минимум 30 минут и максимум
4 часа — правило домена из ЛР 2Б/ЛР 3Б, остальные границы — из критериев
приёмки.

| Класс | Представитель | Ожидание | Источник ожидания | Тест |
|---|---|---|---|---|
| Отрицательная длительность (конец раньше начала) | 20:00–18:00 | `InvalidPeriod` / `422` | `AC-03.4`, И-1 | `test_time_range_rejects_reversed_interval`, `test_invalid_interval_is_rejected[end-before-start]` |
| Нулевая длительность | 18:00–18:00 | `InvalidPeriod` / `422` | И-1 | `test_time_range_rejects_zero_length_interval`, `test_invalid_interval_is_rejected[zero-length]` |
| Меньше минимума | 15 минут | `InvalidPeriod` / `422` | Правило длительности ЛР 3Б | `test_shorter_than_minimum_slot_is_rejected`, `test_minimum_duration_boundaries[below-minimum]` |
| Допустимая | 3 часа, 18:00–21:00 | Успех | `AC-03.1` | `test_time_range_accepts_positive_interval`, `test_duration_limit_boundary[at-limit]` |
| Больше предела | 5 часов | `BookingTooLong` / `422` | И-2 (не более 4 часов) | `test_duration_above_limit_is_rejected`, `test_duration_limit_boundary[above-limit]` |
| Вне рабочих часов | 07:59–09:00 или 20:00–22:01 | `OutsideWorkingHours` / `422` | Правило рабочего времени ЛР 3Б, `seeds/04_tariffs.sql` | `test_start_outside_working_hours_is_rejected`, `test_end_outside_working_hours_is_rejected` |
| В прошлом | начало на минуту раньше `now` | `InvalidPeriod` / `422` | Правило «бронь не в прошлом» ЛР 3Б | `test_booking_in_the_past_is_rejected`, `test_booking_starting_a_minute_ago_is_rejected` |

Пять классов длительности проверяются одним представителем каждый; границы
между классами дополнительно разобраны в § 2.

## § 2. Граничные значения

На каждой границе берутся три значения: перед, на и после. Значение «на
границе» выделено: оно различает `<` и `<=`.

| Граница | Перед | На | После | Источник ожидания | Тест |
|---|---|---|---|---|---|
| Минимум 30 минут | 29 мин → отказ | **30 мин → успех** | 31 мин → успех | Правило длительности ЛР 3Б | `test_minimum_duration_boundaries` |
| Предел 4 часа | 3:59 → успех | **4:00 → успех** | 4:01 → отказ | И-2 | `test_maximum_duration_boundaries` |
| Открытие 08:00 | 07:59 → отказ | **08:00 → успех** | 08:01 → успех | Правило рабочего времени | `test_working_hours_rule_boundaries`, `test_working_hours_boundaries` |
| Закрытие 22:00 | 21:59 → успех | **22:00 → успех** | 22:01 → отказ | То же | `test_working_hours_rule_boundaries`, `test_working_hours_boundaries` |
| Соприкосновение интервалов | 11:59 → конфликт | **12:00 → нет конфликта** | 12:01 → нет конфликта | `AC-03.3` | `test_overlap_boundary_around_touching`, `test_touching_intervals_do_not_overlap_in_either_direction` |
| Отмена за 24 часа | 23:59:59 → `409` | **24:00:00 → успех** | 24:00:01 → успех | `AC-08.3`, `AC-08.5` | `test_cancellation_boundary`, `test_cancellation_decision_table[musician-late-cancel]` |
| Лимит страницы каталога | 99 → успех | **100 → успех** | 101 → `400` | `AC-02.3`, `AC-02.4` | `test_public_catalog` |
| Верхняя сумма тарифа | 99 999 999,98 → успех | **99 999 999,99 → успех** | 100 000 000,00 → `TariffUnavailable` | Верхняя граница `price` | `test_price_accepts_exact_upper_amount_boundary`, `test_price_rejects_amount_above_upper_boundary` |

Свойства `TimeRange.overlaps` проверяют ту же границу соприкосновения для
любых интервалов (`test_touching_ranges_never_overlap`), а не только для
примера 9:00–12:00.

## § 3. Таблица решений: прекращение брони

Условия: роль (музыкант, владелец, модератор, аноним), владелец ли брони,
указана ли причина, состояние брони и срок до начала. Ожидания — `FR-08`,
`FR-13`, `NFR-02`.

| № | Роль | Владелец | Причина | Состояние | До начала | Результат | Тест (id) |
|---|---|---|---|---|---|---|---|
| 1 | музыкант | да | — | `created` | 120 ч | `200`, `cancelled` | `musician-own-cancels` |
| 2 | музыкант | нет | — | `created` | 120 ч | `404`, без изменений | `musician-foreign-absent` |
| 3 | музыкант | да | — | `cancelled` | 120 ч | `409`, без изменений | `musician-double-cancel` |
| 4 | музыкант | да | — | `completed` | 120 ч | `409`, без изменений | `musician-cancel-completed` |
| 5 | музыкант | да | — | `withdrawn` | 120 ч | `409`, без изменений | `musician-cancel-withdrawn` |
| 6 | музыкант | да | — | `paid` | 120 ч | `200`, `cancelled` | `musician-cancels-paid` |
| 7 | музыкант | да | — | `created` | 23 ч | `409`, без изменений | `musician-late-cancel` |
| 8 | владелец | да | да | `created` | 120 ч | `200`, `withdrawn` | `owner-withdraws` |
| 9 | владелец | да | нет | `created` | 120 ч | `422`, без изменений | `owner-without-reason` |
| 10 | владелец | да | да | `cancelled` | 120 ч | `409`, без изменений | `owner-withdraw-cancelled` |
| 11 | владелец | да | да | `withdrawn` | 120 ч | `409`, без изменений | `owner-double-withdraw` |
| 12 | владелец | нет | да | `created` | 120 ч | `404`, без изменений | `owner-foreign-absent` |
| 13 | владелец | да | да | `created` | 1 ч | `200`, `withdrawn` (лимит 24 ч не действует) | `owner-ignores-24h-limit` |
| 14 | модератор | да | да | `created` | 120 ч | `403`, без изменений | `moderator-forbidden` |
| 15 | аноним | да | — | `created` | 120 ч | `401`, без изменений | `anonymous-unauthorized` |

Строки 3–5, 7, 9–11, 13–15 — отрицательные и граничные случаи, которые
до этой работы отсутствовали. Строка 9 — инвариант И-4 из ЛР 2Б.

Тест: `tests/unit/test_cancellation_decision_table.py::test_cancellation_decision_table`.

## § 4. Переходы состояний

Состояния брони: `created`, `paid`, `cancelled`, `withdrawn`, `completed`.
Допустимые переходы — из активных состояний `created` и `paid`; финальные
состояния `cancelled`, `withdrawn`, `completed` не меняются.

| Из | В | Допустим | Ожидание | Тест |
|---|---|---|---|---|
| `created` | `paid` | Да | `200` через подписанный вебхук | `test_created_to_paid_through_signed_webhook` |
| `created` | `cancelled` | Да | `200` | `test_created_to_cancelled` |
| `created` | `withdrawn` | Да | `200` | `test_created_to_withdrawn` |
| `paid` | `cancelled` | Да | `200` | `test_paid_to_cancelled` |
| `paid` | `withdrawn` | Да | `200` | `test_paid_to_withdrawn` |
| `cancelled` | отмена | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[cancelled-cancel-]` |
| `cancelled` | снятие | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[cancelled-withdraw-]` |
| `cancelled` | оплата | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[cancelled-pay-]` |
| `withdrawn` | отмена | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[withdrawn-cancel-]` |
| `withdrawn` | снятие | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[withdrawn-withdraw-]` |
| `withdrawn` | оплата | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[withdrawn-pay-]` |
| `completed` | отмена | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[completed-cancel-]` |
| `completed` | снятие | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[completed-withdraw-]` |
| `completed` | оплата | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[completed-pay-]` |
| `paid` | оплата | **Нет** | `409`, состояние сохранено | `test_forbidden_state_transitions[paid-pay-]` |

Недопустимых переходов больше, чем допустимых (10 против 5). Каждый
запрещённый переход проверяет не только код `409`, но и неизменность
статуса в хранилище. Тест: `tests/unit/test_booking_state_transitions.py`.

## § 5. Попарное покрытие: доступ к отмене

Параметры: роль (3 значения: музыкант, владелец, модератор) × владелец
брони (2) × состояние (5) × причина (2) = **60** сочетаний. Полный перебор
дороже, чем набор, который мы готовы поддерживать; попарное покрытие
достигается **15** случаями — по одному на каждую пару значений.

| № | Роль | Владелец | Состояние | Причина | Ожидание | id |
|---|---|---|---|---|---|---|
| 1 | музыкант | да | `created` | есть | `200`, `cancelled` | `musician-own-created-reason` |
| 2 | музыкант | нет | `paid` | нет | `404`, без изменений | `musician-other-paid-no-reason` |
| 3 | владелец | да | `cancelled` | нет | `409`, без изменений | `owner-own-cancelled-no-reason` |
| 4 | владелец | нет | `withdrawn` | есть | `404`, без изменений | `owner-other-withdrawn-reason` |
| 5 | модератор | да | `paid` | есть | `403`, без изменений | `moderator-own-paid-reason` |
| 6 | модератор | нет | `created` | нет | `403`, без изменений | `moderator-other-created-no-reason` |
| 7 | музыкант | да | `withdrawn` | нет | `409`, без изменений | `musician-own-withdrawn-no-reason` |
| 8 | музыкант | да | `completed` | есть | `409`, без изменений | `musician-own-completed-reason` |
| 9 | музыкант | нет | `cancelled` | есть | `404`, без изменений | `musician-other-cancelled-reason` |
| 10 | владелец | нет | `completed` | нет | `404`, без изменений | `owner-other-completed-no-reason` |
| 11 | владелец | да | `created` | есть | `200`, `withdrawn` | `owner-own-created-reason` |
| 12 | владелец | да | `paid` | есть | `200`, `withdrawn` | `owner-own-paid-reason` |
| 13 | модератор | да | `cancelled` | есть | `403`, без изменений | `moderator-own-cancelled-reason` |
| 14 | модератор | да | `withdrawn` | есть | `403`, без изменений | `moderator-own-withdrawn-reason` |
| 15 | модератор | да | `completed` | есть | `403`, без изменений | `moderator-own-completed-reason` |

Таблица покрывает все пары значений; тест также проверяет, что состояние
брони в хранилище не изменилось при отказе. Реализовано одним табличным
тестом: `tests/unit/test_booking_access_pairwise.py::test_cancellation_access_pairwise_table`.
