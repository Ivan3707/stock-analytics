# Приёмка

Статусы: TODO / IMPLEMENTED (код есть, проверка не завершена) / VERIFIED (есть фактическое подтверждение). Не считать документацию выполненным требованием.

| ID | Критерий | Статус | Подтверждение |
|---|---|---|---|
| А1 | GitHub repo | VERIFIED | Владелец подтвердил [репозиторий](https://github.com/Ivan3707/stock-analytics), main, c43d550 до этапа 4 |
| А2 | PostgreSQL, миграции, запись/чтение | VERIFIED | Владелец подтвердил миграцию `0001`, таблицы и ограничения, 7 из 7 интеграционных тестов после исправления UPSERT |
| А3 | Docker Compose все компоненты | VERIFIED | Владелец собрал образ и запустил оба контейнера. Оба `healthy` |
| А4 | OpenAPI/Swagger | VERIFIED | Unit-тесты проверили `/docs`, `/openapi.json`, параметры индикаторов и схемы ошибок |
| А5 | env, .gitignore, без секретов | VERIFIED | Настройки читаются из окружения, `.env` игнорируется, в `.env.example` нет пароля |
| Б1 | Jenkins CI/CD | IMPLEMENTED | Jenkinsfile и CI Compose, нужен запуск владельцем |
| Б2 | Две отдельные машины | TODO | Два Engine на одном ноутбуке, требуется отдельное согласование с преподавателем |
| Б3 | Ruff/тесты/build/deploy, fail gate | IMPLEMENTED | Подтвердить успешный запуск и остановку при ошибке |
| Б4 | Credentials | IMPLEMENTED | Настроить три credentials, проверить использование без вывода секретов |
| Б5 | healthchecks/service_healthy/smoke | IMPLEMENTED | Локальные healthchecks подтверждены, prod и HTTP smoke ожидают запуска |
| Б6 | Prometheus/Grafana | TODO | targets UP, dashboard |
| В1 | Multi-stage и non-root | VERIFIED | Владелец подтвердил сборку образа и UID 10001 |
| В2 | GHCR SHA, pull, rollback | IMPLEMENTED | Нужны два опубликованных SHA, deploy и rollback со smoke |
| В3.1 | JMX ≥3 API, запись в БД | TODO | план, asserts, запись |
| В3.2 | Non-GUI отдельная CI stage после deploy | TODO | Jenkins log |
| В3.3 | HTML отчёт artifact всегда | TODO | artifact |
| В3.4 | JMeter на другой машине | TODO | Один ноутбук, требуется согласование с преподавателем |
| В3.5 | -J/__P, response/JSON assertions, ступени | TODO | JMX, run |
| В3.6 | fail при >1% ошибок или p95>SLO | TODO | gate и проверка failure |
| В3.7 | WireMock, без MOEX, отдельная БД | TODO | config, logs, network guard |
| В3.8 | Метрики, точка насыщения и обоснование порога | TODO | JTL, HTML, Grafana, таблица |
| В4.1 | Trivy fail CRITICAL | IMPLEMENTED | Нужны JSON с CRITICAL, ошибка стадии и пропуск push/deploy |
| В4.2 | Loki/Alloy | TODO | Grafana logs |
| Сдача | Word, СДО, очная демонстрация | TODO | отчёт, репозиторий |

## Функциональные критерии
- [x] F1–F3 — VERIFIED до аудита. Владелец подтвердил поиск, запись и чтение 82 свечей SBER, повторный sync из кэша и отсутствие дублей.
- [x] F4–F6 — VERIFIED в unit-тестах. SMA, EMA, RSI, MACD, восемь статистик, сводка и контракты аналитических методов проверены на известных наборах и подменённых зависимостях. Проверка на PostgreSQL входит в интеграционный набор.
- [x] F7, часть этапа 1 — VERIFIED. Unit-тесты подтвердили контракт healthcheck и Swagger/OpenAPI. Проверка healthcheck на реальной PostgreSQL входит в интеграционный набор.
- [ ] F7, метрики — TODO.
- [x] MOEX-клиент — VERIFIED в unit-тестах. Проверены парсинг, пагинация, лимит, повторы, cooldown и кэширование на подменённых ответах.
- [x] MOEX ISS — VERIFIED владельцем до аудита. TLS с дополнительным CA, поиск SBER и SBERP, свечи и аналитика на реальных данных.
- [x] До аудита владелец подтвердил Ruff и 146 тестов, включая 139 unit и 7 интеграционных с PostgreSQL и подменённым MOEX.
- [x] Docker Desktop — VERIFIED владельцем до аудита. Подтверждены сохранность данных при пересоздании контейнеров, 503 DATABASE_UNAVAILABLE при остановке БД и восстановление без перезапуска приложения.

## После аудита этапов 1–3
- [x] VERIFIED локально — Ruff check, format --check, 153 unit-теста, синтаксис блоков PowerShell. Проверены скрытие входных значений настроек, изоляция тестов, URL тестовой БД, ошибки ISS, cooldown и граница суток Москвы.
- [x] VERIFIED владельцем — после аудита прошли 7 интеграционных тестов, суммарно 160 с unit-тестами.
- [x] VERIFIED владельцем — образ пересобран, оба сервиса healthy, /health вернул ok, в OpenAPI девять маршрутов. Live повторно не проверялся.

## Этап 4
- [x] Статически проверены YAML, shell, последовательность стадий и PowerShell. Приёмка выполняется по [README](../README.md#этап-4-jenkins-cicd-на-windows).
- [ ] Сверить ID и хранилища Engine, доступ через TLS и GID, один executor, сохранение истории и потребление памяти.
- [ ] Зафиксировать фактические результаты pipeline, очистку тестовых контейнеров, блокировку при CRITICAL, публикацию, smoke и rollback.
