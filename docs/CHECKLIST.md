# Приёмка

Статусы: TODO / IMPLEMENTED (код есть, проверка не завершена) / VERIFIED (есть фактическое подтверждение). Не считать документацию выполненным требованием.

| ID | Критерий | Статус | Подтверждение |
|---|---|---|---|
| А1 | GitHub repo | VERIFIED | Владелец подтвердил [репозиторий](https://github.com/Ivan3707/stock-analytics), main, c43d550 до этапа 4 |
| А2 | PostgreSQL, миграции, запись/чтение | VERIFIED | Владелец подтвердил миграцию `0001`, таблицы и ограничения, 7 из 7 интеграционных тестов после исправления UPSERT |
| А3 | Docker Compose все компоненты | VERIFIED | Владелец собрал образ и запустил оба контейнера. Оба `healthy` |
| А4 | OpenAPI/Swagger | VERIFIED | Unit-тесты проверили `/docs`, `/openapi.json`, параметры индикаторов и схемы ошибок |
| А5 | env, .gitignore, без секретов | VERIFIED | Настройки читаются из окружения, `.env` игнорируется, в `.env.example` нет пароля |
| Б1 | Jenkins CI/CD | VERIFIED | Владелец подтвердил полный pipeline, см. [этап 4](PROGRESS.md#практическая-приёмка-этапа-4-владельцем) |
| Б2 | Две отдельные машины | TODO | Два Engine на одном ноутбуке, требуется отдельное согласование с преподавателем |
| Б3 | Ruff/тесты/build/deploy, fail gate | VERIFIED | 153 unit, 7 integration, остановка при Ruff format и ошибке TOML |
| Б4 | Credentials | VERIFIED | Владелец проверил ghcr-push, ghcr-pull и prod-postgres-password |
| Б5 | healthchecks/service_healthy/smoke | VERIFIED | Владелец подтвердил healthy и HTTP 200 status=ok |
| Б6 | Prometheus/Grafana | IMPLEMENTED | Нужны работающие targets, дашборды и реальные данные app/db |
| В1 | Multi-stage и non-root | VERIFIED | Владелец подтвердил сборку образа и UID 10001 |
| В2 | GHCR SHA, pull, rollback | VERIFIED | A → B → A, B развёрнут отдельным запуском. Контейнер и том БД сохранены, записи не сверялись |
| В3.1 | JMX ≥3 API, запись в БД | TODO | план, asserts, запись |
| В3.2 | Non-GUI отдельная CI stage после deploy | TODO | Jenkins log |
| В3.3 | HTML отчёт artifact всегда | TODO | artifact |
| В3.4 | JMeter на другой машине | TODO | Один ноутбук, требуется согласование с преподавателем |
| В3.5 | -J/__P, response/JSON assertions, ступени | TODO | JMX, run |
| В3.6 | fail при >1% ошибок или p95>SLO | TODO | gate и проверка failure |
| В3.7 | WireMock, без MOEX, отдельная БД | TODO | config, logs, network guard |
| В3.8 | Метрики, точка насыщения и обоснование порога | TODO | JTL, HTML, Grafana, таблица |
| В4.1 | Trivy fail CRITICAL | VERIFIED | Две CRITICAL заблокировали выпуск. На trixie проверка пройдена |
| В4.3 | Loki/Alloy | IMPLEMENTED | Модуль 3 по требованиям. Нужны Explore, поиск по request ID и логи после redeploy |
| Сдача | Word, СДО, очная демонстрация | TODO | отчёт, репозиторий |

## Функциональные критерии
- [x] F1–F3 — VERIFIED до аудита. Владелец подтвердил поиск, запись и чтение 82 свечей SBER, повторный sync из кэша и отсутствие дублей.
- [x] F4–F6 — VERIFIED в unit-тестах. SMA, EMA, RSI, MACD, восемь статистик, сводка и контракты аналитических методов проверены на известных наборах и подменённых зависимостях. Проверка на PostgreSQL входит в интеграционный набор.
- [x] F7, часть этапа 1 — VERIFIED. Unit-тесты подтвердили контракт healthcheck и Swagger/OpenAPI. Проверка healthcheck на реальной PostgreSQL входит в интеграционный набор.
- [x] F7, /metrics — VERIFIED в unit-тестах. Доступность из Prometheus проверяется в рамках Б6.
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
- [x] Владелец подтвердил разные ID, TLS и socket, очистку тестового проекта, CI/CD, Trivy, GHCR, smoke и rollback. Замеры RAM сохранены в PROGRESS.

## Этап 5
- [x] Реализованы изолированные реестры, JSON-логи, ротация, пять компонентов мониторинга и provisioning.
- [x] VERIFIED локально — Ruff, формат 53 файлов, 162 unit-теста. Статически проверены конфигурации, связи источников данных, структура запросов и PowerShell.
- [ ] Проверить новый SHA и /metrics в prod, оба targets, CPU и RAM конкретных app и db, сеть и расход памяти.
- [ ] Проверить оба дашборда Grafana, JSON и LogQL по ID до и после замены контейнера, сохранение данных и retention.
