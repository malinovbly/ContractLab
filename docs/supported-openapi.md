# Поддержка OpenAPI

Основной формат — OpenAPI **3.0.3**; остальные `3.0.x` принимаются только после успешной валидации в том же поднаборе. `3.1+`, Swagger 2, GraphQL и gRPC отклоняются с объяснением. Семантика соответствует [OAS 3.0.3](https://spec.openapis.org/oas/v3.0.3.html); новый формат не конвертируется незаметно.

MVP: загрузка JSON и безопасно разобранного YAML, только внутренние `$ref`, ациклические ссылки; HTTP(S); генерация и ручные сценарии только GET, без request body; JSON response, пустое тело 204; path/query примитивы, header API key или Bearer, скалярные query без сложной сериализации; object/properties/required/additionalProperties, array/items, string/number/integer/boolean/nullability, enum, простые длины и числовые границы. `readOnly/writeOnly` учитываются по направлению контрактного анализа. `format` считается аннотацией, кроме явных проверок UUID/date-time в сценариях. Контрактный diff может анализировать поддержанные схемы request body других методов, но runner их не исполняет; coverage явно отделяет static analysis от execution.

`oneOf/anyOf/allOf/not`, discriminator, рекурсия, пользовательские regex `pattern`, callbacks/links, XML/multipart, streaming, OAuth refresh, cookie auth и автоматические многошаговые stateful-сценарии не исполняются. Для выбранной операции неподдержанная конструкция блокирует её запуск. Для остальных операций показывается coverage warning; обязательная проверка не может тихо исчезнуть. Сведения `servers` из файла не определяют сетевой адрес: используются только явно настроенные среды.

## Правила совместимости

| ID | Изменение baseline → candidate | Решение в поддерживаемом поднаборе |
| --- | --- | --- |
| D01 | Удалены path/method или JSON response media type | Breaking для старого клиента |
| D02 | Добавлен обязательный input (parameter/body/property), optional input стал required | Breaking; удаление обязательности input само по себе совместимо |
| D03 | Удалён обязательный response property или он стал optional | Breaking; удаление optional property — warning с пояснением |
| D04 | Изменён тип input/output | Доказанное input narrowing или output widening — breaking; integer→number в input — расширение, а number→integer — сужение. Для output направления обратные; остальные изменения без доказательства включения — needs-review |
| D05 | Input enum сузился / output enum расширился | Breaking для прежнего множества допустимых inputs / известных клиенту outputs; обратные направления допустимы при прочих равных |
| D06 | Удалён ранее объявленный status / появился новый успешный status | Removed — breaking; новый успешный status — needs-review, не автоматически safe; обычное добавление 4xx — warning |
| D07 | Input bounds сужены / output bounds расширены; response nullable false→true | Breaking в поддерживаемых скалярных ограничениях; reverse — совместимо при прочих равных |
| D08 | Изменены security requirement, readOnly/writeOnly или additionalProperties | Needs-review, кроме доказуемого input narrowing/required output weakening; не объявлять универсальную совместимость |

Неизвестная конструкция получает `unsupported`, анализ сомнительной семантики — `needs_review`. Удаление обязательного поля в request и в response имеет разные последствия. `default` не равен точному ожидаемому коду; wildcard status codes не входят в исполняемый поднабор MVP. Минимизация counterexample/shrinking на живом API отложена: replay показывает сохранённый исходный случай без дополнительных запросов с побочными эффектами.
