# Приёмка

Статусы: TODO / IMPLEMENTED (код есть, проверка не завершена) / VERIFIED (есть фактическое подтверждение). Не считать документацию выполненным требованием.

| ID | Критерий | Статус | Подтверждение |
|---|---|---|---|
| А1 | GitHub repo | TODO | URL, commit |
| А2 | PostgreSQL, миграции, запись/чтение | VERIFIED | Владелец подтвердил миграцию `0001`, таблицы и ограничения, 7 из 7 интеграционных тестов после исправления UPSERT |
| А3 | Docker Compose все компоненты | VERIFIED | Владелец собрал образ и запустил оба контейнера. Оба `healthy` |
| А4 | OpenAPI/Swagger | VERIFIED | Unit-тесты проверили `/docs`, `/openapi.json`, параметры индикаторов и схемы ошибок |
| А5 | env, .gitignore, без секретов | VERIFIED | Настройки читаются из окружения, `.env` игнорируется, в `.env.example` нет пароля |
| Б1 | Jenkins CI/CD | TODO | Jenkinsfile, успешный run |
| Б2 | Две отдельные машины | TODO | схема, hostnames, запуск |
| Б3 | Ruff/тесты/build/deploy, fail gate | TODO | успешный и failing test run |
| Б4 | Credentials | TODO | настройки без показа секретов |
| Б5 | healthchecks/service_healthy/smoke | IMPLEMENTED | Владелец подтвердил локальную готовность обоих контейнеров. Smoke после деплоя ожидается |
| Б6 | Prometheus/Grafana | TODO | targets UP, dashboard |
| В1 | Multi-stage и non-root | VERIFIED | Владелец подтвердил сборку образа и UID 10001 |
| В2 | GHCR SHA, pull, rollback | TODO | registry, два SHA, rollback smoke |
| В3.1 | JMX ≥3 API, запись в БД | TODO | план, asserts, запись |
| В3.2 | Non-GUI отдельная CI stage после deploy | TODO | Jenkins log |
| В3.3 | HTML отчёт artifact всегда | TODO | artifact |
| В3.4 | JMeter на другой машине | TODO | hostnames |
| В3.5 | -J/__P, response/JSON assertions, ступени | TODO | JMX, run |
| В3.6 | fail при >1% ошибок или p95>SLO | TODO | gate и проверка failure |
| В3.7 | WireMock, без MOEX, отдельная БД | TODO | config, logs, network guard |
| В3.8 | Метрики, точка насыщения и обоснование порога | TODO | JTL, HTML, Grafana, таблица |
| В4.1 | Trivy fail CRITICAL | TODO | pipeline stage, scan/gate |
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
- [ ] IMPLEMENTED — повторить семь интеграционных тестов после изменения проверки тестовой БД и импорта фабрики.
- [ ] IMPLEMENTED — пересобрать приложение, проверить запуск и /health в Compose. Live-запросы для этой проверки не нужны.
