# Stock Analytics

Учебный REST API для поиска акций TQBR, синхронизации завершённых дневных OHLCV-свечей и технического анализа сохранённой истории из PostgreSQL.

[Требования](docs/REQUIREMENTS.md) · [Архитектура](docs/ARCHITECTURE.md) · [API](docs/API.md) · [План](docs/ROADMAP.md) · [Чек-лист](docs/CHECKLIST.md) · [Прогресс](docs/PROGRESS.md)

## Практическая проверка с Docker Desktop

Запустите Docker Desktop в режиме Linux containers. Выполняйте блоки по порядку из корня репозитория в одном отдельном окне PowerShell. Для интеграционных тестов используйте готовое локальное `.venv` с зависимостями из `requirements.lock`.

### 1. Собрать и проверить контейнеры

Этот блок создаёт `.env` из шаблона, если его ещё нет, и заполняет пустой пароль локальным случайным значением. При наличии volume PostgreSQL сохраняйте пароль, с которым он был инициализирован. При занятом порте `8000` задайте другой `APP_PORT` в блоке. Compose публикует приложение на localhost. Основная PostgreSQL доступна контейнеру приложения по имени `db`.

```powershell
$ErrorActionPreference = 'Stop'
if (-not (Test-Path .env)) {
  Copy-Item .env.example .env
}
if (Select-String -Quiet -Path .env -Pattern '^POSTGRES_PASSWORD=\s*$') {
  $localPassword = [Guid]::NewGuid().ToString('N')
  $envPath = Join-Path $PWD '.env'
  $envLines = [IO.File]::ReadAllLines($envPath) -replace '^POSTGRES_PASSWORD=\s*$', "POSTGRES_PASSWORD=$localPassword"
  [IO.File]::WriteAllLines($envPath, $envLines, [Text.UTF8Encoding]::new($false))
  Remove-Variable localPassword, envLines
}
$env:APP_PORT = '8000'
$env:MOEX_MODE = 'mock'
$env:MOEX_BASE_URL = 'http://127.0.0.1:8080/iss'
$baseUrl = "http://127.0.0.1:$env:APP_PORT"

docker compose config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Проверьте .env и конфигурацию Compose.' }

docker compose up --build --wait --wait-timeout 120
if ($LASTEXITCODE -ne 0) { throw 'Запуск не завершился. Проверьте docker compose ps -a и логи.' }

docker compose ps
docker compose exec -T app python -m alembic current
docker compose exec -T app python -m alembic check
if ($LASTEXITCODE -ne 0) { throw 'Схема PostgreSQL не соответствует миграциям.' }

$appUid = docker compose exec -T app id -u
if ($LASTEXITCODE -ne 0 -or "$appUid".Trim() -ne '10001') { throw 'Ожидался UID 10001.' }

if ((Invoke-RestMethod "$baseUrl/health").status -ne 'ok') { throw 'Healthcheck приложения не прошёл.' }
Start-Process "$baseUrl/docs"
```

В `docker compose ps` оба контейнера должны быть `healthy`, а `alembic current` должен показать `0001 (head)`. При сбое используйте `docker compose ps -a` и `docker compose logs --tail 100 db app`. Приложение запускается только после успешной миграции. Режим `mock` на этом шаге позволяет проверить запуск, PostgreSQL и Swagger.

### 2. Запустить интеграционные тесты на отдельной PostgreSQL

Тестовая PostgreSQL слушает на `127.0.0.1:55432`. При занятом порте поменяйте `POSTGRES_TEST_PORT` в этом блоке. Pytest использует `stock_analytics_test` и подменяет HTTP-транспорт MOEX. Данные в контейнере тестовой БД хранятся во временной файловой системе. Блок `finally` останавливает и удаляет тестовое окружение даже при падении тестов.

```powershell
$testCompose = @('-p', 'stock-analytics-test', '-f', 'docker-compose.test.yml')
$env:POSTGRES_TEST_PORT = '55432'
$env:POSTGRES_TEST_PASSWORD = [Guid]::NewGuid().ToString('N')
try {
  docker compose @testCompose config --quiet
  if ($LASTEXITCODE -ne 0) { throw 'Проверьте конфигурацию тестовой БД.' }

  docker compose @testCompose up --wait --wait-timeout 90
  if ($LASTEXITCODE -ne 0) { throw 'Тестовая БД не запустилась.' }

  $password = $env:POSTGRES_TEST_PASSWORD
  $port = $env:POSTGRES_TEST_PORT
  $env:TEST_DATABASE_URL = "postgresql+psycopg://stock_analytics_test:${password}@127.0.0.1:$port/stock_analytics_test"
  Remove-Variable password
  .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -m integration tests/integration
  if ($LASTEXITCODE -ne 0) { throw 'Интеграционные тесты завершились с ошибкой.' }
}
finally {
  docker compose @testCompose down
  Remove-Item Env:TEST_DATABASE_URL, Env:POSTGRES_TEST_PASSWORD, Env:POSTGRES_TEST_PORT -ErrorAction SilentlyContinue
}
```

### 3. Сверить live MOEX и аналитический API

Для цепочки НУЦ Минцифры подготовьте bundle по разделу [TLS для MOEX ISS](#tls-для-moex-iss) и задайте `MOEX_CA_FILE`. Запрос поиска SBER уже входит в этот блок. Включите `live` для основной БД с реальными котировками. Выполните блок целиком, чтобы повторный запрос попал в TTL кэша sync. Проверка делает один поиск SBER и одну загрузку завершённого периода с июня по август 2025 года. Повторный sync проверяет попадание в кэш, а интеграционный тест из предыдущего шага отдельно проверяет реальный UPSERT с подменённым источником. Чтение и аналитика используют сохранённые данные.

```powershell
$env:MOEX_MODE = 'live'
$env:MOEX_BASE_URL = 'https://iss.moex.com/iss'
docker compose up --wait --wait-timeout 120 app
if ($LASTEXITCODE -ne 0) { throw 'Приложение в режиме live не запустилось.' }

$instrumentsUrl = "$baseUrl/api/v1/instruments"
$tickerUrl = "$instrumentsUrl/SBER"
$fromDate = '2025-06-02'
$toDate = '2025-08-29'
$periodQuery = "date_from=$fromDate&date_to=$toDate"
$syncBody = @{ date_from = $fromDate; date_to = $toDate } | ConvertTo-Json -Compress
$candlesUrl = "$tickerUrl/candles?${periodQuery}&limit=366"

$found = Invoke-RestMethod "$instrumentsUrl/search?q=SBER&limit=20"
if ($found.items.ticker -notcontains 'SBER') { throw 'MOEX не вернул SBER в каталоге TQBR.' }
$found

$firstSync = Invoke-RestMethod "$tickerUrl/sync" -Method Post -ContentType 'application/json' -Body $syncBody
if ($firstSync.cached -or $firstSync.candles_received -le 0 -or
    $firstSync.candles_upserted -ne $firstSync.candles_received) {
  throw 'Первая синхронизация не записала ожидаемые свечи.'
}
$firstSync

$saved = Invoke-RestMethod "${instrumentsUrl}?limit=100"
$saved.items
Invoke-RestMethod $tickerUrl
$beforeRepeat = Invoke-RestMethod $candlesUrl
$beforeRepeat | Select-Object ticker, total, actual_date_from, actual_date_to

$indicators = Invoke-RestMethod "$tickerUrl/indicators?$periodQuery"
$statistics = Invoke-RestMethod "$tickerUrl/statistics?$periodQuery"
$analysis = Invoke-RestMethod "$tickerUrl/analysis?$periodQuery"
if ($indicators.candles_count -ne $beforeRepeat.total -or
    $statistics.candles_count -ne $beforeRepeat.total -or
    $analysis.candles_count -ne $beforeRepeat.total -or
    $analysis.as_of -ne $beforeRepeat.actual_date_to) {
  throw 'Аналитика и сохранённая история расходятся.'
}
$indicators.items | Select-Object -Last 1
$statistics
$analysis

$repeatSync = Invoke-RestMethod "$tickerUrl/sync" -Method Post -ContentType 'application/json' -Body $syncBody
if (-not $repeatSync.cached -or $repeatSync.candles_upserted -ne 0 -or
    $repeatSync.synced_at -ne $firstSync.synced_at) {
  throw 'Ожидался ответ из кэша первой синхронизации.'
}
$afterRepeat = Invoke-RestMethod $candlesUrl
$uniqueDates = @($afterRepeat.items | ForEach-Object { $_.date } | Sort-Object -Unique)
if ($afterRepeat.total -ne $beforeRepeat.total -or
    $afterRepeat.total -ne @($afterRepeat.items).Count -or
    $afterRepeat.total -ne $uniqueDates.Count) {
  throw 'Число свечей изменилось или даты дублируются.'
}
$repeatSync
```

### 4. Проверить сохранность данных и остановить сервисы

`docker compose down` удаляет контейнеры и сеть, сохраняя именованный volume основной БД. Следующий запуск проверяет сохранённые котировки после пересоздания контейнеров.

```powershell
docker compose down
if ($LASTEXITCODE -ne 0) { throw 'Не удалось остановить основной Compose-проект.' }
docker compose up --wait --wait-timeout 120
if ($LASTEXITCODE -ne 0) { throw 'Не удалось пересоздать контейнеры.' }
$afterRestart = Invoke-RestMethod $candlesUrl
if ((ConvertTo-Json -InputObject $afterRestart -Depth 6 -Compress) -cne
    (ConvertTo-Json -InputObject $afterRepeat -Depth 6 -Compress)) {
  throw 'Сохранённые свечи изменились после пересоздания контейнеров.'
}
$afterRestart | Select-Object ticker, total, actual_date_from, actual_date_to

docker compose down
if ($LASTEXITCODE -ne 0) { throw 'Не удалось остановить основной Compose-проект.' }
Remove-Item Env:MOEX_MODE, Env:MOEX_BASE_URL, Env:MOEX_CA_FILE, Env:APP_PORT -ErrorAction SilentlyContinue
```

## Запуск без Docker

Базовая версия Python — 3.12. Этапы 1 и 2 проверены на Python 3.13 в Windows. Для создания окружения с этой версией используйте `py -3.13` или `python3.13`. Для запуска понадобится существующая PostgreSQL и пользователь с правом создавать таблицы в выбранной базе. `requirements.lock` закрепляет прямые и транзитивные зависимости, включая NumPy, Ruff и Pytest.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Заполните `POSTGRES_*` в `.env`, затем выполните миграцию и запустите приложение.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m app
```

### Linux

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
if [ ! -e .env ]; then cp .env.example .env; fi
```

Заполните `POSTGRES_*` в `.env`, затем выполните команды.

```bash
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic check
.venv/bin/python -m app
```

По умолчанию Swagger UI доступен по адресу `http://127.0.0.1:8000/docs`, описание API — `/openapi.json`. `GET /health` проверяет PostgreSQL с помощью `SELECT 1`.

## Аналитика

К каждому запросу добавьте `date_from` и `date_to` в формате `YYYY-MM-DD`. Диапазон включает обе даты и ограничен 366 календарными днями.

| Метод | Результат |
|---|---|
| `GET /api/v1/instruments/{ticker}/indicators` | Ряды SMA, EMA, RSI Уайлдера и MACD. Периоды можно задать в запросе |
| `GET /api/v1/instruments/{ticker}/statistics` | Доходность, дневная волатильность, максимальная, минимальная и средняя цена, просадка, средний объём и его изменение |
| `GET /api/v1/instruments/{ticker}/analysis` | Тренд, состояние RSI, импульс, торговая активность и сводка на русском языке |

Расчёты используют только сохранённые свечи внутри диапазона. Ответ содержит число свечей и фактические границы. Пустая выборка возвращает `404`. При короткой истории ответ содержит `null` для недоступных значений и `insufficient_data` для соответствующих категорий. [Контракт API](docs/API.md) · [Формулы](docs/ANALYTICS.md)

## Режимы MOEX

По умолчанию включён `MOEX_MODE=mock`. Для поиска и синхронизации при локальном запуске нужен WireMock с ISS-совместимыми ответами. Задайте его адрес через `MOEX_BASE_URL` и используйте отдельную БД для синтетических котировок. Интеграционные тесты подменяют HTTP-транспорт в процессе и требуют только PostgreSQL.

Режим `live` использует `https://iss.moex.com/iss`. Для поиска клиент берёт тип акции и валюту расчётов из справочника TQBR. При отсутствии этих полей он запрашивает таблицу рынка `shares` и сопоставляет строки по тикеру и режиму торгов. Синхронизация принимает диапазоны до 366 дней включительно. Если диапазон включает текущую дату Москвы или будущую дату, API возвращает 422. [Описание полей MOEX ISS](https://docshub.moex.com/docs/protocols/ISS/trading_progress/securities/iss_engines_stock_markets_shares_securities)

### TLS для MOEX ISS

Скачайте корневой `Russian Trusted Root CA.cer` и выпускающий `Russian Trusted Sub CA.cer` из раздела Windows на Госуслугах. Проверьте адрес `www.gosuslugi.ru/crt`, открытый по HTTPS с успешной проверкой браузером. Используйте файлы с этого портала. Сертификат сайта `*.moex.com` относится к проверяемой цепочке, а в bundle входят два сертификата УЦ. [Официальная инструкция MOEX](https://www.moex.com/kak-sohranit-dostup-k-servisam-birzhi) · [Сертификаты НУЦ на Госуслугах](https://www.gosuslugi.ru/crt)

Из корня репозитория выполните следующий блок PowerShell. Если браузер сохранил файлы в другой каталог или под другими именами, измените `$downloadDir` и имена в `$caNames`. Блок покажет SHA-256 исходных файлов и содержимое сертификатов. Сравните SHA-256 с эталонами для тех же файлов, если они опубликованы НУЦ или получены по доверенному каналу. В выводе `certutil -dump` у обоих сертификатов проверьте признак CA и срок действия. У корневого субъект и издатель должны совпадать, у выпускающего издатель должен совпадать с субъектом корневого. Имена в сертификате служат дополнительной проверкой вместе с происхождением файла.

```powershell
$downloadDir = Join-Path $env:USERPROFILE 'Downloads'
$certDir = (New-Item -ItemType Directory -Force -Path .\certs).FullName
$caNames = 'Russian Trusted Root CA', 'Russian Trusted Sub CA'
foreach ($caName in $caNames) {
  $source = Join-Path $downloadDir "$caName.cer"
  if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
    throw "Скачайте файл $caName.cer с Госуслуг."
  }
  $pem = Join-Path $certDir "$caName.pem"
  Get-FileHash -LiteralPath $source -Algorithm SHA256
  if (Select-String -LiteralPath $source -Pattern '-----BEGIN CERTIFICATE-----' -SimpleMatch -Quiet) {
    Copy-Item -LiteralPath $source -Destination $pem -Force
  } else {
    certutil.exe -f -encode $source $pem
    if ($LASTEXITCODE -ne 0) { throw "Не удалось преобразовать $caName в PEM." }
  }
  certutil.exe -dump $pem
  if ($LASTEXITCODE -ne 0) { throw "Не удалось прочитать $caName." }
}

$rootPem = Join-Path $certDir 'Russian Trusted Root CA.pem'
$subPem = Join-Path $certDir 'Russian Trusted Sub CA.pem'
Get-Content -LiteralPath $rootPem, $subPem |
  Set-Content -LiteralPath (Join-Path $certDir 'moex-ca.pem') -Encoding ascii
```

Задайте в `.env` значение `MOEX_CA_FILE=/app/certs/moex-ca.pem`, заменив пустое значение из шаблона. Compose монтирует `.\certs` в `/app/certs` в режиме read-only. При запуске без Docker задайте относительный путь `certs/moex-ca.pem` или абсолютный путь на хосте. Пустое значение сохраняет обычное TLS-поведение HTTPX и подходит для mock. Bundle дополняет стандартные доверенные CA только для MOEX-клиента. Системное хранилище Windows остаётся вне этой настройки.

При работающей основной PostgreSQL пересоберите приложение, проверьте доступность файла в контейнере и повторите поиск SBER. Если порт приложения изменён, подставьте его в `$baseUrl`. Успешный поиск после пересоздания контейнера проверяет TLS и имя сервера через тот же клиент, которым приложение обращается к ISS.

```powershell
$env:MOEX_MODE = 'live'
$env:MOEX_BASE_URL = 'https://iss.moex.com/iss'
$env:MOEX_CA_FILE = '/app/certs/moex-ca.pem'
$baseUrl = 'http://127.0.0.1:8000'
docker compose config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Проверьте конфигурацию Compose.' }
docker compose up --build --force-recreate --no-deps --wait --wait-timeout 120 app
if ($LASTEXITCODE -ne 0) { throw 'Приложение не запустилось. Проверьте docker compose logs app.' }
docker compose exec -T app test -r /app/certs/moex-ca.pem
if ($LASTEXITCODE -ne 0) { throw 'PEM-файл должен быть доступен на чтение пользователю приложения.' }

$found = Invoke-RestMethod "$baseUrl/api/v1/instruments/search?q=SBER&limit=20" -ErrorAction Stop
if ($found.items.ticker -notcontains 'SBER') { throw 'Каталог MOEX не вернул SBER.' }
$found.items | Where-Object ticker -eq 'SBER'
```

При сбое вызовите `docker compose logs --tail 100 app`. Для ошибок соединения в журнале указан тип исключения и, если доступна, причина TLS-ошибки. Если получен ответ ISS с ошибкой, журнал содержит HTTP-статус. Успешный `/health` подтверждает только подключение к PostgreSQL.

При развёртывании готового образа из GHCR храните проверенный PEM на хосте развёртывания. Монтируйте каталог с ним read-only в `/app/certs`, сделайте файл доступным на чтение для UID 10001 и задайте `MOEX_CA_FILE=/app/certs/moex-ca.pem`. Для замены bundle обновите файл на хосте и пересоздайте контейнер с тем же образом.

## Проверки

### Ruff и unit-тесты

```powershell
.\.venv\Scripts\ruff.exe check
.\.venv\Scripts\ruff.exe format --check
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

```bash
.venv/bin/ruff check
.venv/bin/ruff format --check
.venv/bin/python -m pytest -q -p no:cacheprovider
```

### Интеграционные тесты с существующей PostgreSQL

Укажите имя тестовой базы в пути `TEST_DATABASE_URL`. Параметры запроса `dbname` и `database` запрещены. Перед созданием схемы тесты сверяют имя подключённой базы с путём URL.

В примерах предполагается, что роль `stock_analytics` уже существует. Тесты создают и удаляют собственную временную схему в БД с суффиксом `_test`. Они проверяют миграцию, синхронизацию, историю и аналитические методы. Укажите пароль через `PGPASSFILE` или подставьте пароль в URL с URL-кодированием специальных символов.

```powershell
createdb -h 127.0.0.1 -U postgres -O stock_analytics stock_analytics_test
$env:TEST_DATABASE_URL = 'postgresql+psycopg://stock_analytics@127.0.0.1:5432/stock_analytics_test'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -m integration tests/integration
```

```bash
createdb -h 127.0.0.1 -U postgres -O stock_analytics stock_analytics_test
export TEST_DATABASE_URL='postgresql+psycopg://stock_analytics@127.0.0.1:5432/stock_analytics_test'
.venv/bin/python -m pytest -q -p no:cacheprovider -m integration tests/integration
```
