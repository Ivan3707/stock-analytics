# Stock Analytics

Учебный REST API для поиска акций TQBR, синхронизации завершённых дневных OHLCV-свечей и технического анализа сохранённой истории из PostgreSQL.

[Требования](docs/REQUIREMENTS.md) · [Архитектура](docs/ARCHITECTURE.md) · [API](docs/API.md) · [План](docs/ROADMAP.md) · [Чек-лист](docs/CHECKLIST.md) · [Прогресс](docs/PROGRESS.md)

## Как запустить проект

Сервис ищет инструменты, синхронизирует завершённые дневные свечи, читает историю и рассчитывает SMA, EMA, RSI, MACD, восемь статистик и текстовую сводку. Это учебная аналитика без торговых рекомендаций.

Стек приложения — Python 3.12, FastAPI, Pydantic, HTTPX, NumPy, SQLAlchemy, Alembic и PostgreSQL 17. Для локального запуска нужны Git и Docker Compose с Linux-контейнерами. На проверенном стенде используются Windows PowerShell и Docker Desktop. Для локальных тестов нужен Python с зависимостями из requirements.lock.

```text
Swagger / клиент → FastAPI → сервисы → PostgreSQL
                               ├──→ NumPy
                               └──→ MOEX ISS (live) или WireMock (load)
GitHub → Jenkins → DinD → Trivy → GHCR → Docker Desktop → prod
JMeter → load-app → load-db + WireMock
FastAPI + cAdvisor → Prometheus → Grafana ← Loki ← Alloy ← Docker logs
```

- [Локальный запуск и .env](#практическая-проверка-с-docker-desktop) · [Без Docker](#запуск-без-docker) · [Тесты](#проверки) · [MOEX и TLS](#режимы-moex)
- [Jenkins, credentials и rollback](#этап-4-jenkins-cicd-на-windows) · [Мониторинг](#этап-5) · [Режимы pipeline и JMeter](#этап-6) · [Результаты](docs/LOAD_TESTING.md)

Для нового окружения сначала подготовьте приложение и Jenkins, затем внутреннюю сеть по шагу 4 этапа 6 до запуска мониторинга. Режим mock не создаёт локальный сервер котировок автоматически. В нагрузочном окружении WireMock запускается отдельно. Для Release требуется доступный существующий пакет GHCR с правом чтения и публикации. Подробности в [архитектуре](docs/ARCHITECTURE.md#защита-публикации).

**Ограничения.** Стенд рассчитан на доверенный локальный доступ, без авторизации в API. DinD привилегирован, Docker socket даёт широкие права. Используйте проверенную main. Один ноутбук не закрывает Б2 и В3.4. Данные не учитывают дивиденды и самостоятельные поправки на корпоративные события.

## Финальная приёмка

Этапы 1–6 приняты на одном ноутбуке. На 6303c9f подтверждены исправленный Release, запрет повторного SHA и LOAD_ONLY. Для текущих правок нужны только сверка Grafana и один Release нового SHA с CI. Повторять Stress, rollback и демонстрации отказов не требуется. Сначала сохраните архивы CI и Stress, Jenkins хранит артефакты только пяти сборок.

### Проверить изменения и обновить Grafana

Команды выполняет владелец из корня проекта в Windows PowerShell в одной сессии. Предполагаются работающие Jenkins, DinD, prod и мониторинг. Проверки Ruff и unit приведены в [разделе тестов](#проверки).

```powershell
$ErrorActionPreference = 'Stop'
git status --short --branch
git diff --stat
git diff --check
if ($LASTEXITCODE) { throw 'Проверьте diff' }
$dash = 'infrastructure/grafana/dashboards/application.json'
$panels = (Get-Content $dash -Raw -Encoding UTF8 | ConvertFrom-Json).panels
$panels | Where-Object { $_.id -in 3,7,11,12 } | Select-Object id,title
$grafana = docker ps -q --filter label=com.docker.compose.project=stock-analytics-monitoring --filter label=com.docker.compose.service=grafana
if ($LASTEXITCODE -or @($grafana).Count -ne 1) { throw 'Проверьте Grafana' }
docker restart $grafana
if ($LASTEXITCODE) { throw 'Grafana не перезапущена' }
```

JSON подключён через bind mount. Перезапуск только Grafana перечитывает provisioning и сохраняет том. После готовности откройте [Application](http://127.0.0.1:3000/d/stock-application) и обновите страницу. При проверке production счётчик HTTP нейтральный. Обе шкалы от 0 до 100%. При отсутствии обращений к кэшу доля может быть неопределённой. Для MOEX errors/retries ожидается 0 при успешном scrape без событий. В load после cleanup нет успешного scrape и не должно появляться искусственного нуля. Проверьте также сохранённый интервал Stress, если он ещё доступен в Prometheus.

### Опубликовать финальный коммит

```powershell
git add -- AGENTS.md README.md docs/ANALYTICS.md docs/API.md docs/ARCHITECTURE.md docs/CHECKLIST.md docs/LOAD_TESTING.md docs/PROGRESS.md docs/REQUIREMENTS.md docs/ROADMAP.md infrastructure/grafana/dashboards/application.json
if ($LASTEXITCODE) { throw 'Ошибка git add' }
git diff --cached --stat
git diff --cached --check
if ($LASTEXITCODE) { throw 'Проверьте индекс' }
```

Проверьте, что в индексе только перечисленные файлы. Сохраните локальный trivy-report.json за пределами Git.

```powershell
git commit -m "fix: correct Grafana ratios and document final acceptance results"
if ($LASTEXITCODE) { throw 'Коммит не создан' }
git push origin main
if ($LASTEXITCODE) { throw 'Ошибка публикации' }
$sha = git rev-parse HEAD
$sha
```

В [Jenkins](http://127.0.0.1:8080/) откройте stock-analytics → Build with Parameters. Если сборка уже стартовала автоматически, дождитесь её. Для нового SHA один раз выберите LOAD_PROFILE=CI, MOEX_TARGET=mock, пустой ROLLBACK_SHA и выключите LOAD_ONLY, DEMO_CRITICAL, DEMO_LOAD_FAILURE. Сверьте SHA и SUCCESS, Trivy, deploy, smoke, обе ступени CI, archive и cleanup.

### Проверить выпуск и очистку

```powershell
$base = 'http://127.0.0.1:8001'
$prodFilter = 'label=com.docker.compose.project=stock-analytics-prod'
docker ps --filter $prodFilter --format '{{.Names}} {{.Image}} {{.Status}}'
$appId = docker ps -q --filter $prodFilter --filter label=com.docker.compose.service=app
if (!$appId) { throw 'Нет production app' }
$expected = docker image inspect "ghcr.io/ivan3707/stock-analytics:$sha" --format '{{.Id}}'
if ($LASTEXITCODE -or !$expected -or (docker inspect $appId --format '{{.Image}}') -ne $expected) { throw 'Не совпал ID' }
if ((Invoke-RestMethod "$base/health").status -ne 'ok') { throw 'Ошибка health' }
(Invoke-WebRequest "$base/docs" -UseBasicParsing).StatusCode
(Invoke-RestMethod "$base/openapi.json").paths.PSObject.Properties.Name
$response = Invoke-WebRequest "$base/api/v1/instruments?limit=1" -UseBasicParsing
$requestId = $response.Headers['X-Request-ID'] | Select-Object -First 1
if (!$requestId) { throw 'Нет request ID' }
docker logs --since 2m $appId | Select-String -SimpleMatch $requestId
(Invoke-WebRequest "$base/metrics" -UseBasicParsing).Content -split "\n" | Select-String '^http_requests_total'
$q = [uri]::EscapeDataString('up{job="stock-analytics",environment="production"}')
(Invoke-RestMethod "http://127.0.0.1:9090/api/v1/query?query=$q").data.result.value
(Invoke-RestMethod 'http://127.0.0.1:3000/api/health').database
$filter = 'label=com.docker.compose.project=stock-analytics-load'
$left = docker ps -aq --filter $filter
if ($LASTEXITCODE -or $left) { throw 'Проверьте load-контейнеры' }
$volumes = docker volume ls -q --filter $filter
if ($LASTEXITCODE -or $volumes) { throw 'Проверьте load volumes' }
docker volume inspect stock-analytics-prod_postgres_data --format '{{.Name}}'
$requestId
```

Ожидаются два healthy, Swagger 200, маршруты OpenAPI, метрики, последнее значение up равное 1 и база Grafana ok. В Grafana Explore → Loki подставьте полученный ID в `{service="stock-analytics",environment="production"} | json | request_id="REQUEST_ID"`. Общая внутренняя сеть после cleanup сохраняется.

В Artifacts проверьте trivy.json и скачайте ZIP. Выполните первый блок PowerShell из раздела «12–16. Проверить assertions, артефакты, gate и cleanup» ниже. Сверьте metadata.sha с $sha, профиль CI, пустой failures, наличие JTL и HTML для 10 и 25 VU. Если сборка провалилась, сохраните диагностику до любых повторных запусков.

## Этап 6

Справочная инструкция для изолированных испытаний на подготовленном стенде. Параметры, результаты и ограничения приведены в [методике](docs/LOAD_TESTING.md). Не запускайте несколько сборок одновременно.

### 1–3. Подготовка

Выполните проверку, публикацию нового SHA и подготовку Jenkins согласно разделам выше и [этапу 4](#этап-4-jenkins-cicd-на-windows). На принятом стенде Python 3 в образе Jenkins уже установлен. Для повторной нагрузки на текущий опубликованный main используйте LOAD_ONLY.

### 4. Подготовить общую внутреннюю сеть

В PowerShell проверьте, что активен Docker Desktop, а не DinD. Ожидается ID основного Engine из PROGRESS, если он не был пересоздан. Эту подготовку выполняют также перед первым запуском мониторинга в новой установке. Pipeline создаёт сеть самостоятельно, когда мониторинг отключён.

```powershell
docker info --format '{{.ID}}'
$net = 'stock-analytics-load-internal'
$networks = docker network ls --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'Недоступен Deploy Engine' }
if ($networks -notcontains $net) {
    docker network create --driver bridge --internal $net
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось создать сеть' }
}
$mode = docker network inspect $net --format '{{.Internal}} {{.Driver}}'
if ($LASTEXITCODE -ne 0 -or $mode -ne 'true bridge') { throw 'Нужна внутренняя bridge-сеть' }
docker network inspect $net --format '{{range .Containers}}{{println .Name}}{{end}}'
```

Между запусками в этой сети ожидается только Prometheus либо ни одного контейнера. При чужих участниках или неправильном типе сети остановитесь и проверьте её происхождение. Общая сеть не удаляется при cleanup.

### 5–6. Обновить мониторинг и проверить Grafana

В том же PowerShell укажите ранее созданную учётную запись Grafana. Для ранее принятого Docker Desktop путь containerd уже известен. При смене машины повторите диагностику из раздела этапа 5.

```powershell
$mon = @('-p','stock-analytics-monitoring','-f','docker-compose.monitoring.yml')
$cred = Get-Credential -UserName 'admin' -Message 'Действующий администратор Grafana'
$env:GRAFANA_ADMIN_USER = $cred.UserName
$env:GRAFANA_ADMIN_PASSWORD = $cred.GetNetworkCredential().Password
Remove-Variable cred
$env:CADVISOR_CONTAINERD_SOCKET = '/run/containerd/containerd.sock'
docker compose @mon config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Проверьте Compose' }
docker compose @mon up -d --wait --wait-timeout 240
if ($LASTEXITCODE -ne 0) { throw 'Проверьте сервисы мониторинга' }
docker compose @mon exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
if ($LASTEXITCODE -ne 0) { throw 'Ошибка Prometheus' }
docker compose @mon exec -T alloy /bin/alloy validate /etc/alloy/config.alloy
if ($LASTEXITCODE -ne 0) { throw 'Ошибка Alloy' }
docker compose @mon up -d --no-deps --force-recreate --wait --wait-timeout 180 prometheus alloy
if ($LASTEXITCODE -ne 0) { throw 'Проверьте конфигурации после пересоздания' }
docker compose @mon ps
Remove-Item Env:GRAFANA_ADMIN_PASSWORD,Env:GRAFANA_ADMIN_USER -ErrorAction SilentlyContinue
```

Это разовая перезагрузка изменённых конфигураций с сохранением томов. Jenkins не перезапускает мониторинг. Обновите страницу Grafana после очередного цикла provisioning. Проверьте переключатель environment в Application и панели Load в Infrastructure. Если JSON на bind mount не обновился, повторно задайте credentials и пересоздайте только grafana с --no-deps --force-recreate.

```powershell
function Show-StockTargets {
    (Invoke-RestMethod 'http://127.0.0.1:9090/api/v1/targets').data.activeTargets |
        Select-Object scrapeUrl,health,@{Name='Environment';Expression={$_.labels.environment}},lastError
}
Show-StockTargets
```

Откройте http://127.0.0.1:9090/targets и http://127.0.0.1:3000. До теста ожидаются production и cAdvisor UP, load DOWN. Во время замера должны быть UP все три.

### 7. Запустить Jenkins CI

Сохраните состояние prod перед запуском. Во время обычного deploy контейнер app может смениться.

```powershell
$base = 'http://127.0.0.1:8001'
$prodVolume = 'stock-analytics-prod_postgres_data'
$created = docker volume inspect $prodVolume --format '{{.CreatedAt}}'
Invoke-RestMethod "$base/health"
docker stats --no-stream
```

В http://127.0.0.1:8080 выберите существующий job stock-analytics → Build with Parameters. LOAD_ONLY=false, ROLLBACK_SHA пуст, DEMO_CRITICAL выключен, MOEX_TARGET=mock, LOAD_PROFILE=CI, DEMO_LOAD_FAILURE выключен. На первой загрузке обновлённого Jenkinsfile новые параметры могут появиться только после запуска. По умолчанию выбран CI. Проверяйте Checkout → Check Engines → Check GHCR Tag → Tests → Build → Trivy → Push → Deploy → Smoke Test → Load Test. Не используйте ROLLBACK_SHA для нагрузки. При rollback и DEMO_CRITICAL стадия пропускается.

Запускайте Release только для нового SHA. [Результаты первого CI](docs/LOAD_TESTING.md#первый-ci) относятся к 9db1f4f. При первой попытке Stress повторная публикация изменила digest и нагрузка не стартовала. Последующий Stress через LOAD_ONLY на 6303c9f выполнен, отказ gate подтверждён. Не перезаписывайте старый тег для восстановления.

| Режим | Параметры сверх значений по умолчанию | После Checkout и Check Engines |
|---|---|---|
| Release | Нет | GHCR, тесты, build, Trivy, повторная проверка и push, deploy, smoke, нагрузка |
| Load Only | LOAD_ONLY=true | Проверка уже развёрнутого main, smoke и нагрузка без публикации и deploy |
| Rollback | ROLLBACK_SHA из 40 символов | Pull и deploy предыдущей версии, smoke внутри rollback |
| Demo | DEMO_CRITICAL=true | Сканирование старого образа, ожидается FAILURE |

Для Release и Load Only после запуска Load Test выполняются сбор артефактов, cleanup и повторный smoke даже при отказе gate. LOAD_ONLY несовместим с rollback и Demo. MOEX_TARGET при Load Only не меняет prod. Нужны совпадение текущего main с prod, локальный образ и запись об опубликованном ID в томе Jenkins. Старые SHA без записи для этого режима не подходят. При сбое после успешного push используйте ROLLBACK_SHA для развёртывания опубликованной версии. [Границы защиты](docs/ARCHITECTURE.md#защита-публикации) включают один доверенный job и уже существующий пакет GHCR.

### 8–11. Проверить изоляцию, WireMock и запись

Пока выполняется Load Test, во втором PowerShell проверьте четыре контейнера. Не вызывайте sync вручную во время измерения.

```powershell
$filter = 'label=com.docker.compose.project=stock-analytics-load'
docker ps --filter $filter --format '{{.Names}} {{.Status}} {{.Networks}} {{.Ports}}'
docker network inspect stock-analytics-load-internal --format '{{.Internal}} {{range .Containers}}{{println .Name}}{{end}}'
$loadApp = docker ps -q --filter $filter --filter label=com.docker.compose.service=load-app
$mock = docker ps -q --filter $filter --filter label=com.docker.compose.service=wiremock
$loadDb = docker ps -q --filter $filter --filter label=com.docker.compose.service=load-db
docker inspect --format '{{.Config.Image}} {{range .Mounts}}{{.Destination}} {{end}}' $loadApp
docker exec $loadApp printenv MOEX_MODE MOEX_BASE_URL MOEX_CA_FILE
docker exec $mock curl -fsS http://127.0.0.1:8080/__admin/health
docker exec $loadDb psql -U stock_load -d stock_analytics_load_test -c 'SELECT count(*) AS instruments FROM instruments; SELECT count(*) AS candles, count(DISTINCT (instrument_id,date)) AS unique_candles FROM candles; SELECT relname,n_tup_upd FROM pg_stat_user_tables;'
```

У каждого сервиса единственная сеть stock-analytics-load-internal, нет опубликованных портов и Docker Socket. У load-app тот же SHA, mock, http://wiremock:8080/iss и пустой путь CA. Выводите только указанные переменные. Не проверяйте изоляцию запросом на биржу. В Console Output проверьте сообщения TESTA–TESTD о страницах 80 + 0, начальных четырёх sync и 320 уникальных свечах. После прогрева счётчик обновлений candles растёт, физическое число строк остаётся 320.

### 12–16. Проверить assertions, артефакты, gate и cleanup

В Jenkins откройте Build → Artifacts и скачайте весь ZIP, включая каталоги report. Извлеките его в отдельный каталог. Не открывайте только index.html без соседних файлов JS и CSS. Для каждого прогона используйте отдельное имя каталога. В первом PowerShell:

```powershell
$zip = Read-Host 'Полный путь к ZIP всех артефактов'
$dest = Join-Path $env:TEMP ('stock-load-' + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath $zip -DestinationPath $dest
$metadata = Get-ChildItem -LiteralPath $dest -Recurse -Filter metadata.json |
    Where-Object { $_.Directory.Name -eq 'results' } | Select-Object -First 1
if (-not $metadata) { throw 'Проверьте Console Output и диагностику запуска' }
$out = $metadata.DirectoryName
$meta = Get-Content -Raw -Encoding UTF8 $metadata.FullName | ConvertFrom-Json
$meta | Select-Object sha,profile,demo
$meta.steps
Get-Content "$out\db-seed.txt","$out\db-after.txt"
Import-Csv "$out\summary.csv" | Format-Table users,label,requests,errors,error_percent,rps,p90_ms,p95_ms,p99_ms
(Get-Content -Raw "$out\summary.json" | ConvertFrom-Json).failures
Import-Csv "$out\users-25\results.jtl" | Group-Object label,success
Import-Csv "$out\users-25\results.jtl" | Where-Object success -eq 'false' |
    Select-Object -First 10 label,responseCode,failureMessage,elapsed
Start-Process "$out\users-25\report\index.html"
```

Сопоставьте параметры с JMX и проверьте все четыре метки. При assertion failure возможен HTTP 200 и success=false. Убедитесь, что прогрев не попал в сводку. Проверьте report/index.html также для warmup и остальных ступеней. Gate должен проверять общий процент ошибок и p95 отдельно для All и каждого label. При проблемах смотрите jmeter.log, dashboard.log, файлы console.txt, services.txt и wiremock.log. Пустая выдача не является успешным тестом.

```powershell
docker ps -a --filter label=com.docker.compose.project=stock-analytics-load
docker volume ls --filter label=com.docker.compose.project=stock-analytics-load
docker network inspect $net --format '{{.Internal}} {{range .Containers}}{{println .Name}}{{end}}'
if ((docker volume inspect $prodVolume --format '{{.CreatedAt}}') -ne $created) { throw 'Сменился том prod' }
docker ps --filter label=com.docker.compose.project=stock-analytics-prod
Invoke-RestMethod "$base/health" -TimeoutSec 5
Show-StockTargets
```

Контейнеров и томов load после cleanup быть не должно. Сеть и мониторинг остаются, load-target снова DOWN. В Jenkins проверьте повторный GET /health после очистки. Время создания тома подтверждает его идентичность. Для проверки конкретных данных отдельно сравните известный сохранённый диапазон до и после, если он имеется.

### 17–20. Провести Stress и определить предел

После CI, при достаточном запасе памяти, выберите LOAD_ONLY=true и LOAD_PROFILE=Stress. Остальные параметры оставьте как при CI. Убедитесь, что Tests, Docker Build, Trivy, Push и Deploy пропущены. Не запускайте несколько профилей одновременно. Перед каждым запуском сверяйте SHA. Время, счётчики и графики разных сборок разделяйте.

Во время эксперимента повторяйте Show-StockTargets и docker stats --no-stream. Проверяйте общий расход в Docker Desktop и диспетчере задач. При росте памяти к пределу, OOM, зависании генератора или недоступности prod нажмите Stop текущей сборки в Jenkins и дождитесь post. Если Jenkins недоступен, сначала остановите только генератор во втором PowerShell:

```powershell
$runner = docker ps -q --filter label=com.docker.compose.project=stock-analytics-load --filter label=com.docker.compose.service=jmeter
if ($runner) { docker stop -t 10 $runner }
```

При недоступности Jenkins после остановки job сохраните доступные результаты и используйте аварийную очистку только для load. Выполняйте из корня проекта, не параллельно с Jenkins. Служебное значение пароля нужно лишь для разбора Compose при down, запускать с ним контейнеры нельзя.

```powershell
if ($runner) { docker cp "$($runner):/work/results" (Join-Path $env:TEMP ("stock-partial-" + [guid]::NewGuid())) }
$env:IMAGE_TAG = git rev-parse HEAD
$env:LOAD_DB_PASSWORD = 'unused'
try {
    docker compose -p stock-analytics-load -f docker-compose.load.yml down --volumes
} finally {
    Remove-Item Env:IMAGE_TAG,Env:LOAD_DB_PASSWORD -ErrorAction SilentlyContinue
}
Invoke-RestMethod 'http://127.0.0.1:8001/health'
```

В Grafana Application переключите environment на load. Проверьте HTTP, счётчики MOEX и кэша каталога, sync, обработанные свечи, задержки аналитики. Кэш sync в mock отключён, ретраи при штатном WireMock могут отсутствовать. В Infrastructure сравните load-app, load-db, wiremock и jmeter по CPU, RAM и сети. В Explore используйте:

```logql
{service="stock-analytics", environment="load"} | json | event="sync_completed"
```

В Prometheus можно дополнительно проверить:

```promql
sum by (result) (increase(sync_operations_total{environment="load"}[1m]))
```

```promql
sum by (service) (rate(container_cpu_usage_seconds_total{project="stock-analytics-load"}[1m]))
```

Скачайте архив Stress по шагам 12–16 и установите в Grafana границы каждого окна. Команды для преобразования метаданных в локальное время:

```powershell
$meta.steps.PSObject.Properties | ForEach-Object {
    if ($_.Value.complete) {
        [pscustomobject]@{
            Step = $_.Name
            Start = [DateTimeOffset]::FromUnixTimeMilliseconds($_.Value.start_ms).LocalDateTime
            End = [DateTimeOffset]::FromUnixTimeMilliseconds($_.Value.end_ms).LocalDateTime
        }
    }
}
Import-Csv "$out\summary.csv" | Where-Object label -eq 'All' |
    Format-Table users,rps,p90_ms,p95_ms,p99_ms,error_percent
```

Сопоставьте с [результатами владельца](docs/LOAD_TESTING.md#как-интерпретировать-stress). Отделите первую ступень с нарушенным SLO от насыщения приложения или генератора. Ориентир дополнительной RAM — JMeter 350, WireMock 250, FastAPI 150 и PostgreSQL 100 МиБ, всего около 850 МиБ. Фактическое потребление Java превышает heap. Эти числа не гарантируют достаточного запаса.

### 21–22. Дополнительная демонстрация отказа gate

Этот шаг необязателен. Реальный Stress уже подтвердил отказ по p95 и архивацию.

Выберите LOAD_ONLY=true, LOAD_PROFILE=CI и DEMO_LOAD_FAILURE=true. ROLLBACK_SHA пуст, DEMO_CRITICAL выключен, MOEX_TARGET=mock. Профиль не усиливается, применяется более строгий предел p95 0 мс. Ожидается FAILURE на Load Test. Проверьте фактическое превышение p95 в summary.json, доступность HTML, JTL и summary.csv даже при failure, затем повторите проверку cleanup и prod. Сбой скачивания, запуска или пустая выборка не подтверждают срабатывание порога. Снимите флаг для следующего выпуска. Провал теста после deploy не откатывает prod автоматически.

**Скриншоты для защиты.** Сохраните параметры Jenkins и JMeter, успешный pipeline с Load Test при выполнении SLO, HTML Dashboard, сводку ступеней и методов, Targets во время теста, Application и Infrastructure с интервалами измерения, CPU/RAM WireMock и JMeter, логи load-app, отрицательный gate и список артефактов неуспешной сборки. Не показывайте пароли, токены и полный вывод окружения.

### Проверка запрета повторной публикации

После успешного Release без новых коммитов зафиксируйте digest тега в GHCR → Packages и ID контейнеров. Команды одинаковы в PowerShell и Linux.

```sh
git rev-parse HEAD
docker ps --no-trunc --filter label=com.docker.compose.project=stock-analytics-prod --format '{{.Names}} {{.ID}} {{.Image}} {{.Status}}'
docker ps -aq --filter label=com.docker.compose.project=stock-analytics-load
curl -fsS http://127.0.0.1:8001/health
```

В Windows PowerShell используйте curl.exe вместо curl. Только на исправленном Jenkinsfile повторите Release с тем же SHA и флагами по умолчанию. Ожидается FAILURE в Check GHCR Tag с текстом «already exists» до Tests. Ошибка сети или доступа результат не подтверждает. Повторите команды, сравните digest в GHCR, ID app и db, убедитесь в отсутствии load-контейнеров и HTTP 200. Не вызывайте push вручную.

## Этап 5

Этот раздел описывает базовую приёмку версии eb539b2. На этапе 6 используйте команды выше. В новой установке перед запуском мониторинга создайте сеть по шагу 4 этапа 6. Теперь между экспериментами ожидается дополнительный target load в состоянии DOWN.

### 1–2. Подготовить выпуск

На принятом стенде используйте уже развёрнутый релиз. Для нового стенда подготовьте Jenkins по этапу 4 и выполните Release. Проверки локального кода описаны в [разделе тестов](#проверки).

```powershell
$sha = git rev-parse HEAD
```

### 3. Сверить релиз на Deploy Engine

```powershell
docker info --format '{{.ID}} {{.Driver}}'
docker network inspect stock-analytics-prod-app --format '{{.Name}}'
function Get-StockProductionApp {
    docker ps -q --filter label=com.docker.compose.project=stock-analytics-prod --filter label=com.docker.compose.service=app
}
$appId = Get-StockProductionApp
if (-not $appId) { throw 'Нет prod app' }
$image = docker inspect --format '{{.Config.Image}}' $appId
if ($image -ne "ghcr.io/ivan3707/stock-analytics:$sha") { throw 'Другой SHA' }
$base = 'http://127.0.0.1:8001'
Invoke-RestMethod "$base/health" -TimeoutSec 5
docker stats --no-stream
```

Проверьте пути внутри Linux VM без изменения настроек. Сокет containerd может находиться в другом каталоге. При нескольких кандидатах проверьте, какой использует Docker, затем подтвердите наличием метрик app и db на шаге 10.

```powershell
docker run --rm --mount type=bind,source=/,target=/rootfs,readonly docker:29.10.2-cli sh -c 'ls -ld /rootfs/sys/fs/cgroup /rootfs/proc; find /rootfs/run -name containerd.sock -type s'
$env:CADVISOR_CONTAINERD_SOCKET = '/run/containerd/containerd.sock'
```

Задайте найденный путь без префикса /rootfs, например /run/docker/containerd/containerd.sock, если это фактический путь. Не переключайте image store. Не выдавайте cAdvisor privileged.

### 4. Задать учётную запись Grafana

Используйте отдельный пароль из менеджера паролей. Следующий блок запрашивает его без вывода в терминал. Не используйте пароль PostgreSQL. Переменные действуют в текущем PowerShell. В новом окне повторите настройку с тем же паролем. Grafana инициализирует администратора при создании своей БД.

```powershell
$grafanaLogin = Get-Credential -UserName 'admin' -Message 'Локальная Grafana'
$env:GRAFANA_ADMIN_USER = $grafanaLogin.UserName
$env:GRAFANA_ADMIN_PASSWORD = $grafanaLogin.GetNetworkCredential().Password
Remove-Variable grafanaLogin
$mon = @('-p','stock-analytics-monitoring','-f','docker-compose.monitoring.yml')
```

### 5. Проверить Compose

```powershell
docker compose @mon config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Ошибка Compose' }
docker compose @mon config --services
```

Не выводите полный config, inspect с окружением или содержимое переменных. В списке должно быть пять сервисов.

### 6. Запустить мониторинг

```powershell
docker compose @mon up -d --build --wait --wait-timeout 240
if ($LASTEXITCODE -ne 0) { throw 'Проверьте ps и диагностику ниже' }
```

Собираются только два инфраструктурных образа с утилитой проверки готовности. В [Loki](https://github.com/grafana/loki/blob/v3.6.3/cmd/loki/Dockerfile) используется distroless, в [Alloy](https://github.com/grafana/alloy/blob/v1.12.2/Dockerfile) наличие HTTP-клиента не гарантируется. Для обеих целей сборки копируется статический BusyBox. Jenkins, DinD, prod app и БД не входят в этот проект.

### 7. Проверить сервисы и конфигурацию

```powershell
docker compose @mon ps
docker compose @mon exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
docker compose @mon exec -T alloy /bin/alloy validate /etc/alloy/config.alloy
docker compose @mon exec -T loki /usr/bin/loki '-config.file=/etc/loki/loki.yml' '-verify-config=true'
if ((Get-StockProductionApp) -ne $appId) { throw 'Контейнер app сменился' }
```

### 8. Проверить экспорт приложения

```powershell
$metrics = Invoke-WebRequest "$base/metrics" -UseBasicParsing -TimeoutSec 5
$metrics.StatusCode
$metrics.Headers['Content-Type']
$metrics.Content -split "\n" | Select-String '^# TYPE |^database_up '
```

Ожидаются HTTP 200, text/plain и database_up 1 после успешного /health. Новые серии с метками появляются при первом событии.

### 9. Проверить Prometheus Targets

Подождите минимум два интервала опроса. Откройте http://127.0.0.1:9090/targets. Production и cAdvisor должны быть UP. На этапе 6 load доступен только во время эксперимента.

```powershell
$prom = 'http://127.0.0.1:9090'
(Invoke-RestMethod "$prom/api/v1/targets").data.activeTargets |
    Select-Object scrapeUrl,health,lastError
function Get-StockPromQuery([string]$Expression) {
    $q = [uri]::EscapeDataString($Expression)
    (Invoke-RestMethod "$prom/api/v1/query?query=$q").data.result |
        ForEach-Object { [pscustomobject]@{ Job=$_.metric.job; Service=$_.metric.service; Value=$_.value[1] } }
}
Get-StockPromQuery 'up'
Get-StockPromQuery 'database_up'
```

### 10. Подтвердить контейнерные метрики

```powershell
Get-StockPromQuery 'sum by(service)(rate(container_cpu_usage_seconds_total{project="stock-analytics-prod",service=~"app|db"}[2m]))'
Get-StockPromQuery 'sum by(service)(container_memory_working_set_bytes{project="stock-analytics-prod",service=~"app|db"})'
Get-StockPromQuery 'sum by(service)(rate(container_network_receive_bytes_total{project="stock-analytics-prod"}[2m]))'
Get-StockPromQuery 'sum by(service)(rate(container_network_transmit_bytes_total{project="stock-analytics-prod"}[2m]))'
```

Нужны строки app и db для CPU и RAM. Нулевой CPU при простое возможен. Пустая выдача не подтверждает работу. Системные файлы и сокет Docker предоставлены [cAdvisor](https://github.com/google/cadvisor/tree/v0.55.1) для чтения метаданных контейнеров, cgroups и proc. Общий namespace cgroup не создаёт вторую машину. Даже read-only mount Docker Socket даёт cAdvisor и Alloy полномочия Docker API. Запускайте только доверенные образы в локальной среде.

### 11. Проверить provisioning

Откройте http://127.0.0.1:3000 и войдите под созданной учётной записью. В Connections → Data sources должны быть Prometheus и Loki. В Dashboards → Stock Analytics найдите Application и Infrastructure. Выберите интервал Last 15 minutes. Если папка отсутствует, проверьте логи grafana и пути provisioning. Дашборды загружаются из репозитория, ручной импорт не нужен.

### 12. Создать несколько запросов без MOEX

Дождитесь первого scrape. Следующие обращения только читают БД или проверяют маршрутизацию и параметры. Два последних запроса должны дать 422 и 404.

```powershell
$api = "$base/api/v1/instruments"
$response = Invoke-WebRequest $api -UseBasicParsing -TimeoutSec 5
$requestId = $response.Headers['X-Request-ID'] | Select-Object -First 1
if ($requestId -notmatch '^[0-9a-f]{32}$') { throw 'Проверьте X-Request-ID' }
$requestId
Start-Sleep -Seconds 20
1..4 | ForEach-Object { Invoke-WebRequest $api -UseBasicParsing -TimeoutSec 5 | Out-Null }
foreach ($path in @('?limit=0','/NO_SUCH_TICKER/analysis?date_from=2025-01-01&date_to=2025-01-03')) {
    try {
        Invoke-WebRequest "$api$path" -UseBasicParsing -TimeoutSec 5 | Out-Null
        throw 'Ожидалась ошибка'
    } catch {
        $expected = if ($path.StartsWith('?')) { 422 } else { 404 }
        if ([int]$_.Exception.Response.StatusCode -ne $expected) { throw }
        Write-Host "HTTP $expected"
    }
}
```

### 13. Сверить графики

Подождите ещё 20–30 секунд, затем выполните запросы.

```powershell
Get-StockPromQuery 'sum by(status)(http_requests_total{route!="/health"})'
Get-StockPromQuery 'sum(rate(http_requests_total{route!="/health"}[2m]))'
Get-StockPromQuery 'histogram_quantile(0.95,sum by(le)(rate(http_request_duration_seconds_bucket{route!="/health"}[2m])))'
```

Проверьте RPS, рост счётчиков, 4xx и перцентили. Первая серия может появиться с ненулевым начальным значением, rate и increase требуют нескольких наблюдений. Маленькая выборка подходит для проверки сбора, её недостаточно для оценки производительности. Серверное время до заголовков отличается от будущего измерения JMeter. Короткий запрос может пройти между опросами Gauge. Панели MOEX и sync до появления безопасного источника данных могут оставаться пустыми. Проверка успешного sync и нагрузка относятся к следующему этапу.

### 14. Сверить Docker и Loki

```powershell
docker logs --since 10m $appId 2>&1 | Select-String -SimpleMatch $requestId
docker compose @mon exec -T alloy /busybox wget -qO- http://loki:3100/ready
docker compose @mon exec -T alloy /busybox wget -qO- http://127.0.0.1:12345/-/ready
```

В Docker найдите одну JSON-запись request_completed со значением из X-Request-ID. В Grafana Explore выберите Loki и выполните LogQL.

```logql
{service="stock-analytics",environment="production"} | json | event="request_completed"
```

### 15. Найти один запрос

Вставьте ID из PowerShell вместо REQUEST_ID. Сверьте метод, шаблон маршрута и статус с Docker. Не включайте в скриншоты секреты.

```logql
{service="stock-analytics",environment="production"} | json | request_id="REQUEST_ID"
```

### 16. Проверить переобнаружение после deploy

Оставьте мониторинг включённым. При следующем выпуске другого проверенного SHA с поддержкой метрик и логов используйте тот же Jenkins job в mock. Повторный запуск неизменённого SHA может оставить прежний контейнер. Откат к A или B уберёт инструментацию.

```powershell
$newAppId = Get-StockProductionApp
if (-not $newAppId -or $newAppId -eq $appId) { throw 'Нужен новый контейнер app' }
Start-Sleep -Seconds 20
$newRequest = Invoke-WebRequest $api -UseBasicParsing -TimeoutSec 5
$newRequest.Headers['X-Request-ID']
docker compose @mon ps
```

Найдите новый ID в Explore без перезапуска Alloy. При достаточном интервале времени должны находиться записи обоих контейнеров. Снова проверьте targets. Сохраните факт смены ID контейнера.

### 17. Ресурсы и диагностика

```powershell
docker stats --no-stream
docker compose @mon stats --no-stream
docker compose @mon logs --tail 40 cadvisor alloy loki
docker compose @mon exec -T alloy /busybox wget -qO- http://loki:3100/loki/api/v1/labels
docker compose @mon exec -T alloy /busybox wget -qO- http://cadvisor:8080/metrics |
    Select-String '^container_(cpu_usage_seconds_total|memory_working_set_bytes).*stock-analytics-prod' |
    Select-Object -First 12
docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}}' $newAppId
```

Если шаг 16 отложен, в последней команде используйте $appId. В Docker Desktop доступно около 3,528 ГиБ. До мониторинга измерено около 1,74 ГиБ. Сравните с замером после запуска, через 10–15 минут и во время CI. Дополнительные 800 МиБ — ориентир. При нехватке RAM остановите мониторинг и проверьте потребление отдельных сервисов. Жёсткие лимиты не заданы.

- Нет данных cAdvisor — сравните сырую выдачу и Prometheus. Проверьте com.docker.compose.project и service, доступ к /rootfs/proc и cgroups, сообщения о containerd, Docker API и permission denied. При исправлении пути на шаге 3 пересоздайте только cAdvisor командой `docker compose @mon up -d --no-deps --force-recreate cadvisor`. Если статистики нет, сохраните диагностику как ограничение Docker Desktop.
- Нет логов — проверьте JSON в Docker, метки stock-analytics-prod и app, готовность Loki и Alloy, сообщения о подключении к socket и HTTP-ответы Loki. Убедитесь, что выбран нужный временной интервал. Неструктурированные служебные строки в Loki отбрасываются.
- Не готовы сервисы — проверьте `docker compose @mon logs --tail 40 grafana prometheus` и наличие внешней prod-сети. При ошибке прав доступа не меняйте глобальные настройки Docker.

### 18. Остановить мониторинг

```powershell
docker compose @mon down
if ($LASTEXITCODE -ne 0) { throw 'Ошибка остановки мониторинга' }
docker volume ls --filter label=com.docker.compose.project=stock-analytics-monitoring
Invoke-RestMethod "$base/health"
Remove-Item Env:GRAFANA_ADMIN_PASSWORD,Env:GRAFANA_ADMIN_USER,Env:CADVISOR_CONTAINERD_SOCKET -ErrorAction SilentlyContinue
```

Не используйте -v. Перед удалением внешней сети prod сначала остановите мониторинг. Для проверки сохранности повторите шаги 3–7 и откройте прошлый интервал в Grafana. Для подтверждения retention отдельно проверьте старые записи спустя 72 часа с запасом на цикл Compactor и задержку удаления.

**Скриншоты для отчёта.** Сохраните успешный SHA и smoke в Jenkins, состояние пяти сервисов, /metrics, оба targets UP, CPU и RAM app/db, автоматические источники и оба дашборда, один ID в ответе, Docker и Explore, смену контейнера и появление его логов, docker stats. Не показывайте пароли, токены или содержимое окружения.

## Этап 4. Jenkins CI/CD на Windows

Эти шаги выполняет владелец после публикации файлов этапа 4 в доверенной ветке `main` [GitHub](https://github.com/Ivan3707/stock-analytics). Запускайте блоки по очереди из корня проекта в одном окне Windows PowerShell. Локальный `.env` менять не нужно. Для CI используются отдельные проекты, порты и тома.

```text
Docker Desktop (Deploy Engine)
  Jenkins :8080 ── TLS 2376 ──> DinD (Build Engine) ── push SHA ──> GHCR
     │                          Ruff, pytest, build                 │
     │<── docker save ──────────┘                                   │
     │    Trivy в Jenkins до push                                   │
     └── Unix socket ──> Docker Desktop <────────── pull SHA ────────┘
                          app :8001 ──> db
```

Два Engine имеют отдельные хранилища и общее ядро Linux. Это эмуляция на одном ноутбуке. **Б2 и часть В3 об отдельной машине генератора требуют согласования с преподавателем.** Исходные требования сохранены в [REQUIREMENTS](docs/REQUIREMENTS.md).

### 1. Подготовить Docker Desktop

Включите Linux containers и WSL 2. Проверьте свободные порты 8080 и 8001. Если PowerShell открыт заново, повторите определение GID и переменной `$ci`.

```powershell
$ErrorActionPreference = 'Stop'
docker version
docker compose version
docker info --format '{{.OSType}} {{.Architecture}} {{.ID}}'
$ci = @('-p','stock-analytics-ci','-f','docker-compose.ci.yml')
$gid = docker run --rm -v /var/run/docker.sock:/var/run/docker.sock:ro docker:29.10.2-cli stat -c '%g' /var/run/docker.sock
if ($LASTEXITCODE -ne 0 -or "$gid" -notmatch '^[0-9]+$') { throw 'Проверьте Docker Socket' }
$env:DOCKER_SOCKET_GID = "$gid"
```

Ожидается Linux x86_64. Используются [Docker CLI и DinD 29.10.2](https://github.com/docker-library/official-images/blob/master/library/docker), Compose и Buildx из CLI-образа, [Trivy 0.74.0](https://github.com/aquasecurity/trivy/releases/tag/v0.74.0), [Jenkins LTS с JDK 21](https://github.com/jenkinsci/docker). Плавающий тег LTS выбран для обновлений исправлений Jenkins. Плагины разрешаются при сборке, поэтому для отчёта сохраните фактические версии.

Только DinD получает privileged для вложенного daemon, контейнерных сетей и mounts. Docker API доступен внутри управляющей сети с взаимной проверкой TLS. Том клиентских ключей доступен Jenkins для чтения. CA-ключ остаётся у DinD. Jenkins работает пользователем jenkins с дополнительным GID сокета. Доступ к socket фактически даёт управление хостом Docker. Используйте только доверенную локальную среду, один job, защищённый вход и проверенную main. Не запускайте чужие PR, произвольные ветки или недоверенные задания на этом контроллере.

### 2. Запустить Jenkins и DinD

```powershell
docker compose @ci config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Ошибка CI Compose' }
docker compose @ci up -d --build --wait --wait-timeout 180
if ($LASTEXITCODE -ne 0) { throw 'Проверьте состояние DinD и Jenkins' }
docker compose @ci ps
docker compose @ci exec -T jenkins id
docker compose @ci exec -T jenkins docker compose version
docker compose @ci exec -T jenkins trivy --version
```

Дождитесь загрузки UI на http://127.0.0.1:8080. DinD должен быть healthy. Jenkins хранит настройки, историю и кэш Trivy в jenkins_home. Данные DinD и TLS находятся в собственных томах.

### 3. Разблокировать Jenkins

В локальной сессии без записи экрана и синхронизации буфера скопируйте одноразовый пароль в буфер, вставьте в UI и очистите буфер. Не публикуйте логи начального запуска, они могут содержать пароль.

```powershell
docker compose @ci exec -T jenkins cat /var/jenkins_home/secrets/initialAdminPassword | Set-Clipboard
```

```powershell
Set-Clipboard -Value ' '
```

### 4. Проверить плагины и доступ

В мастере выберите самостоятельный выбор плагинов, снимите дополнительные предложения. [Список](infrastructure/jenkins/plugins.txt) уже установлен в образ вместе с зависимостями. Проверьте Git, Pipeline Job, Groovy, Declarative, SCM Step, Multibranch (переменная scm), Basic Steps, Nodes and Processes и Credentials Binding. Создайте администратора, оставьте аутентификацию включённой. Jenkins URL — `http://127.0.0.1:8080/`. В Manage Jenkins → Nodes → Built-In Node проверьте один executor. Порт агентов не опубликован.

### 5. Подготовить GHCR

В GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic) создайте два отдельных токена с ограниченным сроком действия. Для отправки используйте [write:packages без автоматического выбора repo](https://github.com/settings/tokens/new?scopes=write:packages), для чтения только read:packages. Не выдавайте delete:packages или права изменения исходного кода. См. [инструкцию GitHub](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).

### 6. Создать Jenkins Credentials

Manage Jenkins → Credentials → System → Global credentials → Add Credentials. Доступ к job и изменению его кода оставьте только доверенному владельцу.

| ID | Тип | Значение |
|---|---|---|
| `ghcr-push` | Username with password | Ivan3707 и PAT для публикации |
| `ghcr-pull` | Username with password | Ivan3707 и PAT для чтения |
| `prod-postgres-password` | Secret text | Один стойкий случайный пароль для всего срока жизни prod-тома |

Сохраните пароль БД в менеджере паролей. Смена credential сама по себе не изменит пароль уже созданной роли. Pipeline использует отдельный вход для pull даже при публичном пакете. Для docker login токены передаются через stdin. Проверка GHCR читает credentials из окружения и использует HTTPS, временные каталоги Docker удаляются при выходе. Не включайте shell tracing, вывод окружения или полный вывод Compose config.

### 7. Создать Pipeline job

New Item → `stock-analytics` → Pipeline → Pipeline script from SCM → Git. URL `https://github.com/Ivan3707/stock-analytics.git`, Credentials для публичного чтения — none, Branch Specifier `*/main`, Script Path `Jenkinsfile`. Триггеры не включайте. Сохраните. Первый запуск вручную через Build Now, после загрузки параметров доступен Build with Parameters.

### 8. Сравнить два Engine до первого запуска

Команды выполняются из PowerShell. Внутри Jenkins используется POSIX sh. Функция запускает копию локального скрипта в /tmp, поэтому workspace ещё не нужен.

```powershell
docker compose @ci cp ./scripts/engine.sh jenkins:/tmp/stock-engine.sh
if ($LASTEXITCODE -ne 0) { throw 'Не удалось передать engine.sh' }
function Invoke-StockEngine {
    param([string]$Engine, [string[]]$Arguments)
    docker compose @ci exec -T jenkins sh /tmp/stock-engine.sh $Engine @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Ошибка $Engine" }
}
foreach ($engine in 'build-engine','deploy-engine') {
    Write-Host $engine
    Invoke-StockEngine $engine @('info','--format','{{.ID}}')
    Invoke-StockEngine $engine @('ps','-a')
    Invoke-StockEngine $engine @('image','ls')
    Invoke-StockEngine $engine @('volume','ls')
}
```

ID должны различаться. Jenkins и DinD видны на Deploy Engine. До первой сборки Build Engine может быть пустым. CLI-обёртка очищает переменные выбора context и задаёт один endpoint на команду, глобальный context не меняется.

### 9. Первый pipeline

Запустите Build Now с пустым ROLLBACK_SHA, выключенным DEMO_CRITICAL и MOEX_TARGET=mock. В Console Output проверьте разные ID и последовательность стадий.

| Стадия | Где выполняется | Ожидаемый результат |
|---|---|---|
| Checkout, Check Engines | Jenkins | Полный SHA main, разные доступные Engine |
| Prepare Tests, Lint | DinD | Python 3.12 из Dockerfile.test, обе проверки Ruff |
| Unit Tests, Integration Tests | DinD | На этапе 4 прошли 153 и 7. Для этапа 6 ожидаются 183 и 7, проверьте запуск integration |
| Docker Build | DinD | Образ с полным SHA, OCI source и revision |
| Trivy Security Scan | Jenkins | Сканируется архив из DinD, отчёт trivy.json в Artifacts |
| Push to GHCR | DinD | Опубликован SHA после успешного сканирования |
| Deploy or Rollback | Docker Desktop | Pull, up без build, оба сервиса healthy |
| Smoke Test | Docker Desktop | HTTP 200 и JSON status=ok |
| Load Test с этапа 6 | Docker Desktop | Проверка SLO, архивы, очистка и контроль prod |

Стадии последовательны. Общий предел 95 минут, тестам отведено 18 минут, сборке 12, сканированию с загрузкой базы 16, push 8, deploy 10, smoke 1 и Load Test 30. Первый запуск при холодном кэше может потребовать корректировки. Хранятся последние 10 запусков и артефакты пяти. Ошибка шага до публикации блокирует выпуск. Провал Load Test сохраняет уже развёрнутую версию. При CRITICAL изучите JSON и исправьте причину отдельным коммитом. При ошибке загрузки базы восстановите доступ к ней. Не отключайте gate.

### 10. Проверить остановку pipeline

В отдельном запуске выберите DEMO_CRITICAL с пустым ROLLBACK_SHA. Jenkins скачивает в DinD старый `python:3.8-slim-buster` исключительно для сканирования тем же скриптом. Контейнер из него не запускается. Ожидайте FAILURE, пропуск push/deploy и отчёт с CRITICAL. Даже при пустом отчёте демонстрация принудительно завершается без публикации. Только реальная запись CRITICAL в отчёте вместе с ошибкой стадии подтверждает gate. Недоступный тег, ошибка БД или отсутствие находок доказательством не являются. Для демонстрации остановки после lint можно отдельно провести согласованный с владельцем запуск доверенного коммита с ошибкой форматирования и затем исправить её.

### 11. Проверить GHCR

Откройте GitHub → профиль Ivan3707 → Packages → stock-analytics. Сверьте полный SHA с описанием успешного запуска. Пакет может оставаться приватным при публичном репозитории. Проверьте связь с репозиторием по OCI source, при необходимости выберите Connect repository в настройках пакета. Для публичного доступа владелец отдельно меняет Visibility, для работы pipeline это не требуется. Не удаляйте тег предыдущей успешной версии. Повторный Release блокируется. Для демонстрации rollback используйте два разных SHA.

### 12. Проверить Deploy и Smoke Test

```powershell
docker ps --filter label=com.docker.compose.project=stock-analytics-prod
$appId = docker ps -q --filter label=com.docker.compose.project=stock-analytics-prod --filter label=com.docker.compose.service=app
if (-not $appId) { throw 'Нет контейнера prod app' }
docker inspect --format '{{.Config.Image}} {{.State.Health.Status}}' $appId
docker exec $appId id -u
$health = Invoke-RestMethod 'http://127.0.0.1:8001/health' -TimeoutSec 5
if ($health.status -ne 'ok') { throw 'Smoke failed' }
Invoke-StockEngine 'build-engine' @('ps','-a')
```

Сверьте тег, healthy и UID 10001. Тестовые контейнеры должны быть удалены. Jenkins сам проверяет `http://app:8000/health` из временного контейнера в prod-сети. В mock без WireMock поиск и sync недоступны. Smoke подтверждает HTTP и доступ приложения к PostgreSQL. Реальных запросов к MOEX в CI и smoke нет.

**Live по решению владельца.** Параметр MOEX_TARGET=live включает официальный HTTPS ISS со стандартным доверием. Для дополнительного CA подготовьте проверенный файл по [инструкции TLS](#tls-для-moex-iss) без запуска локального dev-стека. В PowerShell на хосте Docker Desktop перенесите PEM в отдельный том. Используется временный контейнер с каталогом Windows только для чтения.

```powershell
$certDir = (Resolve-Path .\certs).Path
if (-not (Test-Path .\certs\moex-ca.pem)) { throw 'Нужен проверенный PEM' }
docker volume create stock-analytics-prod-certs
docker run --rm --mount "type=bind,source=$certDir,target=/input,readonly" --mount type=volume,source=stock-analytics-prod-certs,target=/output docker:29.10.2-cli sh -ec 'cp /input/moex-ca.pem /output/moex-ca.pem && chmod 644 /output/moex-ca.pem'
if ($LASTEXITCODE -ne 0) { throw 'Не удалось скопировать PEM' }
```

Выберите live-with-ca при следующем запуске. Приложение получает том read-only и `MOEX_CA_FILE=/app/certs/moex-ca.pem`. При замене PEM для того же SHA перезапустите контейнер app после копирования, чтобы заново загрузить контекст TLS. В прод-том не загружайте синтетические котировки.

### 13. Продемонстрировать rollback

Сохраните SHA первого успешного релиза A. Выпустите второй проверенный коммит B с совместимой схемой и убедитесь в смене тега по шагу 12. В Build with Parameters введите полный 40-символьный SHA A в ROLLBACK_SHA, выберите тот же MOEX_TARGET, снимите DEMO_CRITICAL. Pipeline использует скрипты текущей main, пропускает сборку, сканирование и публикацию, получает ранее опубликованный A и выполняет smoke внутри rollback. Повторите шаг 12 и сравните том БД до и после.

```powershell
docker volume ls --filter label=com.docker.compose.project=stock-analytics-prod
```

Rollback не делает downgrade миграций и требует совместимости приложения со схемой. Отсутствующий SHA должен приводить к ошибке pull. Для возврата к B укажите его опубликованный SHA.

### 14. Остановить без потери данных

Дождитесь завершения job. Остановка CI оставляет prod запущенным. Чтобы остановить и prod, выполните также цикл ниже. Повторный запуск CI — шаги 1–2, запуск prod — job с опубликованным SHA.

```powershell
docker compose @ci down
foreach ($service in 'app','db') {
    $ids = docker ps -q --filter label=com.docker.compose.project=stock-analytics-prod --filter "label=com.docker.compose.service=$service"
    if ($ids) { docker stop -t 75 $ids }
}
```

Не применяйте down -v или глобальный prune. Сохраните именованные тома, включая Jenkins и PostgreSQL.

### 15. Диагностика

- **Permission denied** — заново определите GID, сравните с `docker compose @ci exec -T jenkins id` и `docker compose @ci exec -T jenkins stat -c '%g %a' /var/run/docker.sock`. Пересоздайте Jenkins с корректной группой. Проверьте политику Docker Desktop для socket и privileged. Не расширяйте права файла через chmod.
- **TLS DinD** — проверьте `docker compose @ci ps`, `docker compose @ci logs --tail 40 docker` и доступ к клиентскому тому. Не публикуйте приватные ключи. Для сбоя загрузки образов проверьте доступ обоих Engine к Docker Hub и GHCR.
- **Отказ GHCR** — проверьте регистр пути пакета, срок PAT, права пакета и ID credentials. Для ошибки старта БД проверьте исходный постоянный пароль без вывода переменных окружения.
- **Таймаут или нехватка памяти** — наблюдайте Docker Desktop, диспетчер задач Windows и команды ниже в ходе сборки. Heap 512 МБ ограничивает только Java heap. Достаточность для 7,41 ГБ RAM определяется приёмкой. Остановите ненужные dev-контейнеры. После аварийного прерывания тестовый проект очищается при следующей подготовке.
- **Ошибки shell и путей** — скрипты запускаются через sh из корня Git checkout, LF задан в .gitattributes. Контексты сборки передаются клиентом. Каталог workspace не монтируется с другого Engine.

```powershell
docker stats --no-stream
Invoke-StockEngine 'build-engine' @('stats','--no-stream')
Get-Process -Name 'vmmem*' -ErrorAction SilentlyContinue | Select-Object ProcessName,WorkingSet64
```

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
