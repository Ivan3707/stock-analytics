# Архитектура

## Приложение
Простой модульный монолит: Router → Service → Repository → PostgreSQL; сервисы обращаются к MOEX Client и чистым функциям аналитики. FastAPI sync endpoints, SQLAlchemy 2.0 sync, HTTPX sync client с переиспользованием соединений и закрытием в lifespan. Один процесс Uvicorn. Сессия БД на запрос, транзакции в сервисе; не держать транзакцию открытой во время внешних HTTP-запросов. Не вводить абстрактные репозитории и DI-фреймворки.

## Целевая структура (создавать по этапам)
```
app/
  main.py          # ASGI app.main:app
  __main__.py      # python -m app
  factory.py       # create_app, lifespan и обработчики ошибок
  api/{router,dependencies,instruments,candles,analytics,health}.py
  core/{config,exceptions,logging,metrics}.py
  db/{base,session}.py
  models/{instrument,candle}.py
  schemas/{instrument,candle,analytics,common}.py
  repositories/{instrument,candle}.py
  services/{instrument,candle,analytics}.py
  integrations/moex/{client,parser,rate_limiter,cache}.py
  analytics/{indicators,statistics,interpretation}.py
migrations/versions/
tests/{unit,integration,fixtures}/
infrastructure/{prometheus,grafana,loki,alloy,wiremock}/
load-testing/{stock-analytics.jmx,data/,check_thresholds.py}
scripts/{deploy,rollback,smoke_test}.sh
docs/
Dockerfile
docker-compose.yml
docker-compose.prod.yml
docker-compose.load.yml
Jenkinsfile
alembic.ini
pyproject.toml
requirements.lock
.env.example
.gitignore
.dockerignore
AGENTS.md
README.md
```
Нужные __init__.py, конфигурации и дополнительные файлы допускаются. Не создавать файлы ради структуры. Python 3.12 — предложенный базовый вариант; совместимые версии зависимостей закрепить и документировать. Ruff и pytest настраиваются в pyproject.toml; воспроизводимый lock зависимостей.

## БД
`instruments`: id BIGINT identity PK; ticker VARCHAR(36) NOT NULL UNIQUE; name VARCHAR(255) NOT NULL; currency VARCHAR(3) NOT NULL; board VARCHAR(12) NOT NULL (TQBR); created_at, updated_at TIMESTAMPTZ NOT NULL; last_synced_at TIMESTAMPTZ NULL.
`candles`: id BIGINT identity PK; instrument_id BIGINT NOT NULL FK instruments.id; date DATE NOT NULL; open/high/low/close NUMERIC(20,8) NOT NULL; volume BIGINT NOT NULL; UNIQUE(instrument_id,date). Проверки: цены >0; volume>=0; high>=open,close,low; low<=open,close. Уникальный индекс достаточен для диапазонов дат по инструменту. Миграции Alembic, не create_all при старте production.

Храним только дневные свечи, данные аналитики не сохраняем. Цены храним как Decimal/NUMERIC, расчёты float64. Синхронизация: загрузить и валидировать все страницы → атомарный UPSERT инструмента и свечей → commit → обновить кэш. Повторный запрос не создаёт дубликаты. При ошибке никаких частичных записей. UTC для timestamps, Europe/Moscow для торговых дат. Сортировать свечи по дате. Не обещать актуальную биржевую цену: latest_close — сохранённое закрытие.

## MOEX
Официальная документация: https://docshub.moex.com/docs/protocols/ISS . Base URL https://iss.moex.com/iss, stock/shares/TQBR, interval=24.
- Справочник: `/engines/stock/markets/shares/boards/TQBR/securities.json`, `iss.meta=off`, `iss.only=securities`; извлечь SECID, SHORTNAME/SECNAME, BOARDID, CURRENCYID, SECTYPE при наличии. Подтвердить реальные имена/наличие полей и способ фильтрации обыкновенных/привилегированных акций по документации или предоставленному владельцем образцу. Если нужного поля нет — использовать проверенные данные справочника/метаданных, не угадывать тип или валюту. Нормализовать SUR → RUB. Фильтрация каталога локально по регистронезависимому совпадению тикера/названия.
- Свечи: `/engines/stock/markets/shares/boards/TQBR/securities/{ticker}/candles.json`, interval=24, from, till, start, iss.meta=off, iss.only=candles, candles.columns=begin,open,high,low,close,volume. Парсить columns + data по названиям полей. begin → дата. Не принимать некорректные данные или тихо пропускать повреждённые строки. Пагинация start += len(data) до пустой страницы либо достоверного конца по cursor; максимум 20 страниц на загрузку, при достижении без подтверждения конца — ошибка, без частичного сохранения. Каталог также пагинировать, если требуется источником.
- Период sync до 366 календарных дней включительно, исключить текущую московскую дату (консервативное правило завершённости). Не загружать будущие даты. Пустой валидный диапазон у известного тикера допустим: zero candles, без вымышленных данных.
- MOEX live: только поиск (при промахе кэша) и sync обращаются наружу. Общий потокобезопасный лимитер: не чаще 1 старта HTTP-запроса за секунду, не более одного внешнего запроса одновременно, одна sync-операция одновременно (при занятости 429); все страницы и retries через лимитер. Это наш консервативный лимит, не официальная гарантия MOEX.
- Кэш каталога 3600 с, успешных sync по ключу (ticker,date_from,date_to) 900 с, максимум 256 записей. TTL монотонный, потокобезопасный; повторный идентичный sync без внешнего запроса, данные уже в БД. Не кэшировать ошибки; предотвращать stampede каталога. БД — постоянное хранилище, остальные методы не обращаются к MOEX.
- Connect 3 с, read 10 с, общий бюджет операции 60 с (включает ожидания и retries; не начинать запрос за пределами бюджета, ограничивать timeout остатком). До двух повторов сетевых/временных 5xx с паузами 2,4 с и jitter. 400/404 без повторов; 401/403 — общий cooldown 15 мин; 429 — cooldown по Retry-After (секунды/HTTP date), иначе 60 с; при 3 последовательных временных сбоях — cooldown 60 с. Не ждать дольше бюджета; вернуть ошибку с Retry-After, если применимо. Некорректный JSON/схема → 502. Состояние лимитера/кэша локально в одном процессе. Не обходить блокировки.
- Не запускать реальные запросы агентом. Проверку формата и доступности выполнит владелец небольшим числом запросов. До неё интеграция считается неподтверждённой. Учитывать задержку бесплатных данных и условия использования.
- Mock: `MOEX_MODE=mock`, только локальный WireMock (явный разрешённый адрес mock-окружения, без redirects/fallback к live); disable sync cache/rate limiter/ограничение одной sync только в mock-режиме. Каталог можно кэшировать. Каждый нагрузочный POST выполняет реальный UPSERT. В тестовом окружении отдельная БД/volume, чтобы синтетические котировки не попали в обычные данные.

## Конфигурация
pydantic-settings, переменные: APP_NAME, APP_ENV, APP_HOST, APP_PORT, LOG_LEVEL, POSTGRES_HOST, POSTGRES_PORT, POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD, MOEX_BASE_URL, MOEX_MODE, MOEX_CONNECT_TIMEOUT=3, MOEX_READ_TIMEOUT=10, MOEX_OPERATION_TIMEOUT=60, MOEX_REQUEST_INTERVAL=1.0, MOEX_MAX_RETRIES=2, MOEX_MAX_PAGES=20, MOEX_CATALOG_TTL=3600, MOEX_SYNC_TTL=900, MOEX_SYNC_CACHE_SIZE=256, MOEX_SYNC_MAX_DAYS=366. Позже GRAFANA_ADMIN_USER/PASSWORD, APP_IMAGE, IMAGE_TAG. Не хранить секреты; `.env.example` без реальных паролей. Валидировать live rate не ниже 1 секунды. Не логировать URL с credentials.

## Инфраструктура этапа 4
Один ноутбук Windows с Docker Desktop и WSL 2. Jenkins (один executor) и привилегированный DinD работают на основном Engine. Jenkins обращается к DinD через TLS по внутренней сети и к Docker Desktop через Unix socket. Два хранилища образов и два ID Engine, общее ядро. SSH не используется. Исходные требования [Б2 и В3](REQUIREMENTS.md) об отдельных машинах требуют согласования с преподавателем.

1. Checkout доверенной main. В DinD передаётся контекст сборки. Runner Python 3.12 и PostgreSQL с tmpfs работают в изолированной сети. После Ruff и двух наборов pytest тестовый проект удаляется даже при ошибке.
2. DinD собирает runtime с полным SHA. Jenkins сканирует временный архив этого образа через Trivy. CRITICAL или ошибка сканера блокирует публикацию. Jenkins хранит JSON-отчёт. Передача на Deploy Engine только через GHCR.
3. Compose stock-analytics-prod получает готовый образ, поднимает PostgreSQL с отдельным томом и приложение с миграциями. Временный контейнер проверяет HTTP /health по имени app. Откат использует тот же Compose и ранее опубликованный SHA без downgrade БД. Постоянный пароль БД и раздельные токены GHCR находятся в Jenkins Credentials.

## Последующие этапы

Pipeline: checkout → Ruff → unit → integration → build → Trivy (fail CRITICAL) → push → deploy → smoke → load test → quality gate → archive (always); после load test восстановить обычный режим даже при failure и выполнить smoke. Тестовая БД изолирована; не допускать реальных MOEX-запросов в нагрузочной стадии. CI/CD сценарий и rollback проверяются владельцем.

## Наблюдаемость
Prometheus: HTTP requests counter и latency histogram по шаблону route, status, method; MOEX calls/latency/retries/cache hit/miss; sync results, candles upserted, analytics latency, database_up; не использовать ticker, request_id как labels. /health проверяет SELECT 1, но не MOEX. Grafana: RPS, ошибки, p50/p95/p99, MOEX и кэш, sync, БД, CPU/RAM через cAdvisor. Логи JSON stdout/stderr (timestamp, level, event, request_id, duration, ticker где уместно); без секретов; Alloy → Loki → Grafana. Provisioning datasource/dashboard автоматически. Уточнить необходимые метрики при реализации без избыточных зависимостей.
