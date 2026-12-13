# Приёмка

Статусы: TODO / IMPLEMENTED (код есть, проверка не завершена) / VERIFIED (есть фактическое подтверждение). Не считать документацию выполненным требованием.

| ID | Критерий | Статус | Подтверждение |
|---|---|---|---|
| А1 | GitHub repo | TODO | URL, commit |
| А2 | PostgreSQL, миграции, запись/чтение | IMPLEMENTED | SQL наката и отката сгенерирован. PostgreSQL-тесты ожидают запуска |
| А3 | Docker Compose все компоненты | TODO | compose config/up/ps |
| А4 | OpenAPI/Swagger | VERIFIED | Unit-тесты проверили `/docs`, `/openapi.json`, параметры индикаторов и схемы ошибок |
| А5 | env, .gitignore, без секретов | VERIFIED | Настройки читаются из окружения, `.env` игнорируется, в `.env.example` нет пароля |
| Б1 | Jenkins CI/CD | TODO | Jenkinsfile, успешный run |
| Б2 | Две отдельные машины | TODO | схема, hostnames, запуск |
| Б3 | Ruff/тесты/build/deploy, fail gate | TODO | успешный и failing test run |
| Б4 | Credentials | TODO | настройки без показа секретов |
| Б5 | healthchecks/service_healthy/smoke | TODO | compose ps, smoke output |
| Б6 | Prometheus/Grafana | TODO | targets UP, dashboard |
| В1 | Multi-stage и non-root | TODO | Dockerfile, id в контейнере |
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
- [ ] F1–F3 — IMPLEMENTED. Поиск, sync и чтение покрыты unit-тестами с подменами. Проверки PostgreSQL и живого каталога ожидают запуска.
- [x] F4–F6 — VERIFIED в unit-тестах. SMA, EMA, RSI, MACD, восемь статистик, сводка и контракты аналитических методов проверены на известных наборах и подменённых зависимостях. Проверка на PostgreSQL входит в интеграционный набор.
- [x] F7, часть этапа 1 — VERIFIED. Unit-тесты подтвердили контракт healthcheck и Swagger/OpenAPI. Проверка healthcheck на реальной PostgreSQL входит в интеграционный набор.
- [ ] F7, метрики — TODO.
- [x] MOEX-клиент — VERIFIED в unit-тестах. Проверены парсинг, пагинация, лимит, повторы, cooldown и кэширование на подменённых ответах.
- [ ] MOEX ISS — ручная сверка реального каталога и свечей ожидает запуска.
- [x] Ruff и 131 unit-тест — VERIFIED.
- [ ] Интеграция PostgreSQL с подменённым MOEX и аналитический API — IMPLEMENTED. Пять сценариев бэкенда и два сценария аналитики ожидают запуска на отдельной PostgreSQL.
