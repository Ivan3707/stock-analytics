# Приёмка

Этапы 1–6 приняты владельцем в согласованном объёме. Основание — [критерии](REQUIREMENTS.md), [история проверок](PROGRESS.md) и [замеры](LOAD_TESTING.md). Статус относится к проверенному решению до финальной правки Grafana. Владелец выбрал один ноутбук. Преподаватель оценивает отклонение отдельно.

## Матрица соответствия

| ID | Требование | Реализация и файлы | Фактическое подтверждение | Статус | Ограничение |
|---|---|---|---|---|---|
| А1 | Собственный GitHub | [Репозиторий](https://github.com/Ivan3707/stock-analytics), Jenkinsfile | main, checkout и выпуск 6303c9f | Реализовано и практически подтверждено | Финальный коммит ещё не опубликован |
| А2 | PostgreSQL | app/models, app/repositories, migrations/versions/0001_initial.py | 7 интеграционных тестов, 82 свечи SBER, повторный sync | Реализовано и практически подтверждено | Две таблицы |
| А3 | Приложение в Docker Compose | Dockerfile, docker-compose.yml | Оба сервиса healthy, данные пережили пересоздание | Реализовано и практически подтверждено | Docker Desktop в режиме Linux |
| А4 | OpenAPI и Swagger UI | app/factory.py, app/api, tests/unit/test_api.py | Проверены /docs, /openapi.json, контракт ошибок и параметров | Реализовано и практически подтверждено | Доступ локальный |
| А5 | Настройки и секреты вне Git | app/core/config.py, .env.example, .gitignore | Запуск с окружением, проверка индекса и маскирования | Реализовано и практически подтверждено | Локальные секреты хранит владелец |
| Б1 | Jenkins из GitHub, сборка и deploy | Jenkinsfile, docker-compose.ci.yml | Владелец подтвердил успешный Release 6303c9f | Реализовано и практически подтверждено | Доверенная main |
| Б2 | Две физические машины или ВМ | scripts/engine.sh, docker-compose.ci.yml | У DinD и Docker Desktop разные ID на одном ноутбуке | Не выполнено | Разделены Engines, общий физический хост |
| Б3 | Lint и тесты до build и deploy, отказ блокирует выпуск | Jenkinsfile, scripts/ci-tests.sh, Dockerfile.test | Успешные тесты, остановка при ошибке Ruff format и TOML | Реализовано и практически подтверждено | Для Release |
| Б4 | Jenkins Credentials | Jenkinsfile, scripts/registry.sh, scripts/ghcr.py | Использованы ghcr-push, ghcr-pull и prod-postgres-password | Реализовано и практически подтверждено | Socket и privileged DinD требуют доверия к job |
| Б5 | Проверки готовности, service_healthy, HTTP smoke | docker-compose.yml, docker-compose.prod.yml, scripts/smoke_test.sh | healthy и HTTP 200, при остановке БД 503, затем восстановление | Реализовано и практически подтверждено | Проверяется доступность БД без MOEX |
| Б6 | Prometheus и Grafana | docker-compose.monitoring.yml, infrastructure/prometheus, infrastructure/grafana | Метрики приложения и ресурсов в production и load, redeploy | Реализовано и практически подтверждено | Оформление этапа 7 ещё проверяется |
| В1 | Multi-stage и non-root | Dockerfile | Сборка и UID 10001 подтверждены | Реализовано и практически подтверждено | Касается runtime приложения |
| В2 | GHCR, SHA, pull и rollback | Jenkinsfile, scripts/{publish,deploy,rollback,release-image}.sh, scripts/ghcr.py | Повторный Release заблокирован, ранее A → B → A, контейнер и том БД сохранены | Реализовано и практически подтверждено | Защита в пределах job, схема БД должна быть совместима |
| В3 | Нагрузочные испытания JMeter | load-testing, Jenkinsfile, docker-compose.load.yml | CI и Stress, включая отказ gate | Частично выполнено | См. В3.4 |
| В3.1 | JMX в Git, ≥3 метода, запись | load-testing/stock-analytics.jmx, verify_data.py | 4 метода, 320 свечей, 323200 обновлений в Stress | Реализовано и практически подтверждено | Синтетические данные |
| В3.2 | Non-GUI стадия после deploy | Jenkinsfile, load-testing/run_profile.py | CI после smoke, Stress через LOAD_ONLY | Реализовано и практически подтверждено | Повторная нагрузка только для текущего main |
| В3.3 | HTML в артефактах при отказе | Jenkinsfile post, scripts/load-test.sh | Архивация при реальном FAILURE | Реализовано и практически подтверждено | При аварии до генерации возможны только диагностические файлы |
| В3.4 | Генератор на другой машине | docker-compose.load.yml, infrastructure/jmeter/Dockerfile | Изолированный контейнер на том же ноутбуке | Не выполнено | Общие CPU и память |
| В3.5 | Параметры адреса, assertions и ступени | load-testing/stock-analytics.jmx, run_profile.py | -J, __P(), проверки ответа и JSON, 10/25/50/100 VU без ошибок | Реализовано и практически подтверждено | Один генератор |
| В3.6 | Остановить pipeline при ошибках >1% или p95 >1 с | load-testing/check_thresholds.py, tests/unit/test_load_thresholds.py | Реальный отказ на 50 и 100 VU, границы проверены unit-тестами | Реализовано и практически подтверждено | Ошибок запросов в Stress не было |
| В3.7 | Изоляция от внешнего API | docker-compose.load.yml, infrastructure/wiremock, scripts/load-test.sh | Внутренняя сеть, WireMock и отдельная БД, cleanup | Реализовано и практически подтверждено | Общая сеть мониторинга для scrape через Prometheus |
| В3.8 | Метрики, насыщение и обоснование порога | docs/LOAD_TESTING.md, infrastructure/grafana/dashboards | 13559 запросов, 25 VU в SLO, переход 25–50, максимум 64.20 RPS | Реализовано и практически подтверждено | Скриншоты для сдачи собирает владелец, точная граница неизвестна |
| В4.1 | Trivy, блокировка CRITICAL | Jenkinsfile, scripts/scan.sh | Две CRITICAL остановили выпуск, после исправления сканирование прошло | Реализовано и практически подтверждено | Состояние базы уязвимостей меняется |
| В4.2 | Дополнительный модуль вне выбранной пары | — | Не выбран владельцем | Не выбрано | Взяты В4.1 и В4.3 |
| В4.3 | Централизованные логи Loki и Alloy в Grafana | app/core/logging.py, infrastructure/alloy, infrastructure/loki | Поиск JSON по request_id до и после redeploy | Реализовано и практически подтверждено | Удаление по retention отдельно не наблюдалось |

## Функциональные критерии
- [x] F1–F3 — VERIFIED до аудита. Владелец подтвердил поиск, запись и чтение 82 свечей SBER, повторный sync из кэша и отсутствие дублей.
- [x] F4–F6 — VERIFIED в unit-тестах. SMA, EMA, RSI, MACD, восемь статистик, сводка и контракты аналитических методов проверены на известных наборах и подменённых зависимостях. Проверка на PostgreSQL входит в интеграционный набор.
- [x] F7, часть этапа 1 — VERIFIED. Unit-тесты подтвердили контракт healthcheck и Swagger/OpenAPI. Проверка healthcheck на реальной PostgreSQL входит в интеграционный набор.
- [x] F7, /metrics — VERIFIED владельцем. HTTP 200 и все 12 метрик.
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
- [x] Практически проверено владельцем — Jenkins SUCCESS, smoke, пять healthy, CPU и RAM app/db, сеть, расход памяти.
- [x] Оба дашборда, JSON и LogQL по ID до и после замены контейнера подтверждены владельцем.
- [ ] Фактическое удаление по retention отдельно не проверялось.

## Этап 6

- [x] Приняты CI, исправленный Release, запрет повторного SHA, LOAD_ONLY, совпадение ID, Stress и отказ по p95 с архивацией, очисткой и HTTP 200. DEMO_LOAD_FAILURE не запускался.
- [x] Выводы и приблизительные пики ресурсов внесены в методику.

## Этап 7

- [x] Статический аудит, правки Application и сверка документации.
- [ ] Владелец проверяет панели Grafana и [финальный Release](../README.md#финальная-приёмка) с CI на новом SHA.
- [ ] Сдача владельцем — материалы для Word, скриншоты, СДО и очная защита. Формальные отклонения Б2 и В3.4 сохраняются.
