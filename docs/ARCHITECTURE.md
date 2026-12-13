# Архитектура

## Приложение
Stock Analytics — модульный монолит. Маршруты FastAPI проверяют параметры и передают управление сервисам. Сервисы координируют вызовы клиента ISS, функций аналитики и репозиториев. Репозитории выполняют запросы SQLAlchemy к PostgreSQL.

Один процесс Uvicorn обслуживает синхронные обработчики. Сессия БД ограничена запросом, транзакцией управляет сервис. HTTPX переиспользует соединения. При завершении приложения закрываются HTTP-клиент и пул подключений к БД.

Ошибки преобразуются в [единый формат API](API.md#ошибки). Некорректные данные запроса дают 422, недоступность БД — 503, некорректный ответ ISS — 502, тайм-аут — 504. Неожиданные ошибки возвращают 500 без внутренних подробностей. Для поиска события в журнале клиент получает X-Request-ID.

## Структура репозитория

```text
app/
  main.py                              запуск Uvicorn и ASGI-объект app.main:app
  factory.py                           фабрика create_app и жизненный цикл
  api/, schemas/                       маршруты и модели запросов и ответов
  core/, db/, models/                  настройки, ошибки, метрики, БД и ORM
  services/, repositories/             прикладные операции и доступ к данным
  integrations/moex/                   клиент ISS, разбор, кэш и лимитер
  analytics/                           индикаторы, статистика и интерпретация
migrations/versions/                   миграции Alembic
tests/{unit,integration}/              модульные и интеграционные тесты
infrastructure/
  jenkins/, jmeter/, wiremock/         образы и синтетические данные
  prometheus/, grafana/, loki/         сбор метрик, панели и хранилище логов
  alloy/, probes/                      доставка событий и проверки готовности
load-testing/                          JMX, запуск профилей, проверка данных и порогов
scripts/                               сборка, публикация, deploy, rollback и проверки
docs/                                  техническая документация
Dockerfile, Dockerfile.test            приложение и тестовый образ
docker-compose.yml                     локальный запуск
docker-compose.{test,ci,ci-test}.yml   тестовая БД, Jenkins и тесты в DinD
docker-compose.{prod,load,monitoring}.yml
Jenkinsfile, alembic.ini, pyproject.toml, requirements.lock
.env.example, .dockerignore, Dockerfile.test.dockerignore, .gitignore, .gitattributes
README.md
```

## БД
`instruments`: id BIGINT identity PK; ticker VARCHAR(36) NOT NULL UNIQUE; name VARCHAR(255) NOT NULL; currency VARCHAR(3) NOT NULL; board VARCHAR(12) NOT NULL (TQBR); created_at, updated_at TIMESTAMPTZ NOT NULL; last_synced_at TIMESTAMPTZ NULL.
`candles`: id BIGINT identity PK; instrument_id BIGINT NOT NULL FK instruments.id; date DATE NOT NULL; open/high/low/close NUMERIC(20,8) NOT NULL; volume BIGINT NOT NULL; UNIQUE(instrument_id,date). Проверки: цены >0; volume>=0; high>=open,close,low; low<=open,close. Уникальный индекс достаточен для диапазонов дат по инструменту. Миграции Alembic, не create_all при старте production.

Храним только дневные свечи, данные аналитики не сохраняем. Цены храним как Decimal/NUMERIC, расчёты float64. Синхронизация: загрузить и валидировать все страницы → атомарный UPSERT инструмента и свечей → commit → обновить кэш. Повторный запрос не создаёт дубликаты. При ошибке никаких частичных записей. UTC для timestamps, Europe/Moscow для торговых дат. Сортировать свечи по дате. Не обещать актуальную биржевую цену: latest_close — сохранённое закрытие.

## MOEX
Официальная документация: https://docshub.moex.com/docs/protocols/ISS . Base URL https://iss.moex.com/iss, stock/shares/TQBR, interval=24.
- Справочник запрашивается по пути `/engines/stock/markets/shares/boards/TQBR/securities.json`. Клиент отбирает строки TQBR с SECTYPE 1 или 2, читает SECID, SHORTNAME или SECNAME и CURRENCYID. При нехватке полей используются дополнительные метаданные. Валюта SUR нормализуется в RUB. Поиск по тикеру или названию выполняется локально без учёта регистра.
- Свечи: `/engines/stock/markets/shares/boards/TQBR/securities/{ticker}/candles.json`, interval=24, from, till, start, iss.meta=off, iss.only=candles, candles.columns=begin,open,high,low,close,volume. Парсить columns + data по названиям полей. begin → дата. Не принимать некорректные данные или тихо пропускать повреждённые строки. Пагинация start += len(data) до пустой страницы либо достоверного конца по cursor; максимум 20 страниц на загрузку, при достижении без подтверждения конца — ошибка, без частичного сохранения. Каталог также пагинировать, если требуется источником.
- Период sync до 366 календарных дней включительно, исключить текущую московскую дату (консервативное правило завершённости). Не загружать будущие даты. Пустой валидный диапазон у известного тикера допустим: zero candles, без вымышленных данных.
- MOEX live: только поиск (при промахе кэша) и sync обращаются наружу. Общий потокобезопасный лимитер: не чаще 1 старта HTTP-запроса за секунду, не более одного внешнего запроса одновременно, одна sync-операция одновременно (при занятости 429); все страницы и retries через лимитер. Это наш консервативный лимит, не официальная гарантия MOEX.
- Кэш каталога 3600 с, успешных sync по ключу (ticker,date_from,date_to) 900 с, максимум 256 записей. TTL монотонный, потокобезопасный; повторный идентичный sync без внешнего запроса, данные уже в БД. Не кэшировать ошибки; предотвращать stampede каталога. БД — постоянное хранилище, остальные методы не обращаются к MOEX.
- Connect 3 с, read 10 с, общий бюджет операции 60 с (включает ожидания и retries; не начинать запрос за пределами бюджета, ограничивать timeout остатком). До двух повторов сетевых/временных 5xx с паузами 2,4 с и jitter. 400/404 без повторов; 401/403 — общий cooldown 15 мин; 429 — cooldown по Retry-After (секунды/HTTP date), иначе 60 с; при 3 последовательных временных сбоях — cooldown 60 с. Не ждать дольше бюджета; вернуть ошибку с Retry-After, если применимо. Некорректный JSON/схема → 502. Состояние лимитера/кэша локально в одном процессе. Не обходить блокировки.
- В режиме `mock` клиент принимает только локальные адреса с явным портом. На нагрузочном стенде используется WireMock без перехода к внешнему ISS. Ограничения частоты live и кэш синхронизации отключены, кэш каталога сохраняется. Каждый успешный POST выполняет UPSERT в отдельной БД.

## Конфигурация
pydantic-settings, переменные: APP_NAME, APP_ENV, APP_HOST, APP_PORT, LOG_LEVEL, POSTGRES_HOST, POSTGRES_PORT, POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD, MOEX_BASE_URL, MOEX_MODE, MOEX_CONNECT_TIMEOUT=3, MOEX_READ_TIMEOUT=10, MOEX_OPERATION_TIMEOUT=60, MOEX_REQUEST_INTERVAL=1.0, MOEX_MAX_RETRIES=2, MOEX_MAX_PAGES=20, MOEX_CATALOG_TTL=3600, MOEX_SYNC_TTL=900, MOEX_SYNC_CACHE_SIZE=256, MOEX_SYNC_MAX_DAYS=366. Для дополнительного доверенного CA есть MOEX_CA_FILE. Compose мониторинга требует GRAFANA_ADMIN_USER и GRAFANA_ADMIN_PASSWORD. Jenkins задаёт IMAGE_TAG. Не хранить секреты; `.env.example` без реальных паролей. Валидировать live rate не ниже 1 секунды. Не логировать URL с credentials.

## Сети и выпуск

На проверенном стенде один компьютер с Docker Desktop и WSL 2. Основной Engine обслуживает Jenkins, привилегированный DinD, production, мониторинг и нагрузочный проект. Сборочный Engine работает внутри DinD. У движков разные ID и хранилища образов, аппаратные ресурсы общие.

| Сеть | Назначение |
|---|---|
| stock-analytics-ci-management | Jenkins и DinD, взаимная проверка TLS на порту 2376 |
| stock-analytics-prod-app | Рабочие app, db и подключение Prometheus |
| stock-analytics-monitoring-net | Внутренний обмен компонентов мониторинга |
| stock-analytics-load-internal | Нагрузочные сервисы и Prometheus, внутренний bridge без внешней маршрутизации |

Jenkins подключается к основному Engine через Unix-сокет. Для локального запуска и интеграционных тестов используются отдельные проекты Compose. [Руководство по развёртыванию](DEPLOYMENT.md) описывает подготовку сетей и порядок запуска.

1. Checkout доверенной main. В DinD передаётся контекст сборки. Runner Python 3.12 и PostgreSQL с tmpfs работают в изолированной сети. После Ruff и двух наборов pytest тестовый проект удаляется даже при ошибке.
2. DinD собирает runtime с полным SHA. Jenkins сканирует временный архив этого образа через Trivy. CRITICAL или ошибка сканера блокирует публикацию. Jenkins хранит JSON-отчёт. Передача на Deploy Engine только через GHCR.
3. Compose stock-analytics-prod получает готовый образ, поднимает PostgreSQL с отдельным томом и приложение с миграциями. Временный контейнер проверяет HTTP /health по имени app. Откат использует тот же Compose и ранее опубликованный SHA без downgrade БД. Постоянный пароль БД и раздельные токены GHCR находятся в Jenkins Credentials.

## Защита публикации

До Tests и ещё раз в publish.sh перед login и push выполняется запрос манифеста по полному SHA через HTTPS с существующим ghcr-push. Продолжение разрешено только при HTTP 404 с MANIFEST_UNKNOWN и успешном чтении списка тегов нужного пакета. Для нового пустого реестра без пакета проверка закрывает публикацию. HTTP 200 для манифеста блокирует повторный Release. Сбой доступа, таймаут, ошибка сети и неожиданный ответ также останавливают выпуск.

Гарантия ограничена одним доверенным job с disableConcurrentBuilds. Проверка и push не атомарны. Внешний клиент может изменить тег, глобальной защиты GHCR эта схема не устанавливает. После push Jenkins сохраняет локальный ID сборки в JENKINS_HOME/stock-releases/<SHA> на постоянном томе. Это доверенная запись job, потеря тома блокирует Load Only. Digest манифеста реестра и Docker image ID сравниваются отдельно.

После pull проверяется локальный ID. Compose сохраняет существующую db и том, при несовпадении принудительно пересоздаёт только app с --no-deps. До smoke проверяются имя образа, состояние running/healthy и ID. Smoke использует проверенный ID. Для release и load ID обязан совпадать с записью Jenkins для SHA checkout. Rollback сохраняет возможность запустить опубликованный до исправления SHA. Load Only не делает pull приложения и не меняет prod. После старта load-app его фактический ID сравнивается с production до заполнения БД и запуска JMeter.

## Нагрузочное окружение

После smoke Jenkins запускает Load Test на Deploy Engine. Четыре контейнера проекта stock-analytics-load используют единственную внешнюю для Compose сеть stock-analytics-load-internal. Сеть создаётся командой Docker с --internal, проверяется через inspect и переживает cleanup. В ней нет внешней маршрутизации. Ни один нагрузочный сервис не получает socket, порты хоста или production-сеть. Внешняя для Compose сеть не допускает одновременного объявления internal в YAML.

load-app использует уже загруженный образ того же SHA и ID, что и работающий prod. В load-db отдельный пользователь и случайный временный пароль, каталог данных на собственном Docker volume. Так рабочий набор PostgreSQL не обязан целиком помещаться в tmpfs. Миграции и UPSERT штатные. WireMock и JMeter собираются как вспомогательные образы из контекстов. Jenkins передаёт скрипт проверки через stdin и забирает результаты через docker cp без монтирования workspace. После архивирования удаляются только ресурсы load-проекта, проверяется prod /health. Ошибка нагрузки останавливает pipeline без автоматического rollback. См. [методику](LOAD_TESTING.md).

## Наблюдаемость

В Application доли HTTP 5xx и попаданий в кэш передаются как отношения в диапазоне 0–1. Grafana преобразует их в проценты. Для ошибок и повторов MOEX при отсутствии ряда скорости выводится 0 только при up=1 выбранного окружения. Во время недоступности scrape ряд обрывается. В начале сбора rate может ещё не иметь двух точек.
На Deploy Engine один проект stock-analytics-monitoring. Только Prometheus подключён к stock-analytics-prod-app и stock-analytics-load-internal. Он опрашивает app:8000 и load-app:8000 с разными environment, не выполняет функции маршрутизатора. Между экспериментами load-target ожидаемо DOWN. В сети мониторинга опрашивается cadvisor:8080. Grafana читает Prometheus и Loki. Для Application выбирается production или load, в Infrastructure используются project и service.

### Метрики приложения

Один процесс Uvicorn и один CollectorRegistry на экземпляр приложения. Счётчики обнуляются при перезапуске. HTTP и MOEX используют монотонное время, гистограммы имеют одинаковые границы от 5 мс до 60 с и +Inf. Для гистограмм Prometheus добавляет le к сериям bucket.

| Метрика | Метки | Смысл |
|---|---|---|
| http_requests_total | method, route, status | Один завершённый запрос, включая ошибки. Незнакомый метод OTHER, неизвестный путь unknown |
| http_request_duration_seconds | method, route | До получения заголовков ответа внутри приложения. Время внешнего клиента измеряется отдельно |
| http_requests_in_progress | нет | Запросы в обработке на момент опроса |
| moex_requests_total | operation, result | Фактические HTTP-попытки, включая страницы и повторы. catalog или candles, success или error. Успех означает HTTP 200 и разобранный JSON, последующая проверка схемы выполняется отдельно |
| moex_request_duration_seconds | operation | Одна HTTP-попытка с чтением и декодированием, без ожидания лимитера и пауз |
| moex_retries_total | operation | Только начатые дополнительные попытки |
| moex_cache_hits_total, moex_cache_misses_total | cache | catalog или sync. Один итог поиска после повторной проверки под блокировкой. Отказ в блокировке не считается. В mock кэш sync отключён |
| sync_operations_total | result | success, cached или error после входа в сервис |
| candles_upserted_total | нет | Вставленные и обновлённые строки после успешной операции и commit. При откате и cache hit прироста нет |
| analytics_duration_seconds | operation | Время сервиса с чтением БД, включая ошибки, для indicators, statistics, analysis |
| database_up | нет | Результат последнего SELECT 1 в /health. До первой проверки NaN, затем 1 или 0. Доступность приложения показывает up от Prometheus |

Исключены /metrics и успешный /health. Ошибка /health попадает в счётчик и гистограмму, но исключена из графиков пользовательского трафика. Gauge не считает служебные запросы. Для route используется шаблон FastAPI. Идентификаторы запросов, тикеры и query не образуют временных рядов. Prometheus собирает данные раз в 15 с и хранит их 3 дня. От cAdvisor остаются CPU, working set и сетевые байты Compose-проектов prod, ci, monitoring и load. CPU в ядрах, память в байтах. Сетевой трафик суммируется без lo.

### Журнал

Приложение пишет JSON в stdout через logging, уровень задаёт LOG_LEVEL. ContextVar передаёт серверный request_id в синхронные потоки и сбрасывается после запроса. Для запроса сохраняются UTC, уровень, событие, метод, шаблон маршрута, статус, миллисекунды и допустимый тикер. Системные успешные опросы и дублирующий access log исключены. Диагностика ошибок ограничена типами и фиксированными полями. Docker json-file хранит до трёх файлов по 10 МиБ для prod app.

Alloy обнаруживает контейнеры через API Docker, повторно фильтрует пары stock-analytics-prod/app и stock-analytics-load/load-app с environment production и load соответственно, читает JSON, сохраняет позиции в томе. Метки потока — service, environment, level. Остальные поля разбираются при запросе через LogQL. Loki работает в одном процессе с TSDB v13, локальным томом и индексом за 24 часа. Compactor применяет retention 72 часа каждые 10 минут, удаление файлов откладывается на 2 часа. Проверить фактическое удаление можно только при длительном наблюдении.

### Права и ресурсы

У cAdvisor общий с хостом cgroup namespace и read-only доступ к корню Linux VM, /sys и Docker Socket для чтения cgroups, proc, метаданных Docker и сокета containerd. Хранилище слоёв и /dev/kmsg отдельно не подключаются. У Alloy только Docker Socket из системных ресурсов. Даже read-only bind сокета позволяет изменять состояние через API. Доступ к rootfs также чувствителен. Только доверенная локальная среда. Привилегированный режим для мониторинга не задан. Фактические пути и доступность статистики зависят от Docker Desktop.

Loki 3.6.3 и Alloy v1.12.2 получают статический BusyBox из Alpine 3.23.3 в двух целях одного Dockerfile для HTTP readiness. Приложение при этом не собирается. Prometheus 3.5.1 использует promtool, Grafana 12.3.1 — curl, cAdvisor 0.55.1 — wget. Порты 9090 и 3000 привязаны к localhost, остальные сервисы доступны внутри сети. Ориентир дополнительного потребления — 800 МиБ, без жёстких лимитов и гарантий.
