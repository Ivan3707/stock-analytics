# Развёртывание и эксплуатация

[Локальный запуск](#локальное-развёртывание) · [Интеграционные тесты](#интеграционные-тесты) · [Jenkins](#jenkins-и-dind) · [Мониторинг](#prometheus-и-grafana) · [Нагрузка](#запуск-ci-и-stress) · [Диагностика](#диагностика)

## Системные требования

Команды выполняются из корня репозитория в Bash. Для локального приложения нужны Docker Engine
с Linux-контейнерами и Compose v2 с поддержкой `up --wait`, Git и curl. Для тестов на хосте
потребуется Python 3.12 с pip и venv. Примеры используют также OpenSSL, GNU stat и unzip.

Стенд проверялся в Docker Desktop с WSL 2 на Windows. Команды для Linux проверены статически.
Инструкции для CI предполагают локальный Engine с Unix-сокетом `/var/run/docker.sock`,
Linux x86_64, поддержку привилегированного DinD и доступ к реестрам образов.
Для rootless Docker, удалённого Docker context или другой схемы сокетов потребуется адаптация.

| Компонент | Порт на 127.0.0.1 | Проект Compose |
|---|---:|---|
| Локальное приложение | 8000 или APP_PORT | По имени каталога |
| Временная тестовая БД | 55432 или POSTGRES_TEST_PORT | stock-analytics-test |
| Jenkins | 8080 | stock-analytics-ci |
| Рабочее приложение | 8001 | stock-analytics-prod |
| Prometheus | 9090 | stock-analytics-monitoring |
| Grafana | 3000 | stock-analytics-monitoring |

Для работы с API достаточно локального приложения. Для полного стенда сначала настройте
GHCR и Jenkins, выпустите новый SHA, проверьте сети, затем запустите мониторинг.
Для наблюдения за нагрузкой после первого выпуска используйте LOAD_ONLY.

## Конфигурация окружения

```bash
docker version
docker compose version
docker context show
if [[ ! -e .env && ! -L .env ]]; then
  (umask 077 && cp -n .env.example .env)
fi
mkdir -p certs
```

Сверьте `.env` с [шаблоном](../.env.example). Значения, экспортированные в текущей оболочке,
могут переопределять параметры Compose. Не выводите полную конфигурацию с подставленными секретами.

| Переменная | Назначение |
|---|---|
| `POSTGRES_PASSWORD` | Обязательный пароль локальной БД. Смена строки не меняет пароль в существующем томе |
| `POSTGRES_DB`, `POSTGRES_USER` | По умолчанию stock_analytics |
| `POSTGRES_HOST`, `POSTGRES_PORT` | Для запуска на хосте. В Compose приложение использует db:5432 |
| `APP_PORT` | Внешний порт локального API. В контейнере используется 8000 |
| `MOEX_MODE`, `MOEX_BASE_URL` | Режим и адрес источника котировок |
| `MOEX_CA_FILE` | Дополнительные доверенные CA в формате PEM для клиента ISS |

Не храните учётные данные Jenkins, GHCR и Grafana в `.env` приложения.
Локальный Compose передаёт этот файл в контейнер app.

## Локальное развёртывание

После заполнения пароля запустите оба сервиса.

```bash
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 180
docker compose ps
curl -fsS http://127.0.0.1:8000/health
docker compose exec -T app id
```

Ожидаются два healthy, HTTP 200 и UID 10001 у приложения. PostgreSQL хранит данные
в томе `postgres_data`. После готовности БД приложение выполняет `alembic upgrade head`.
Проверка `/health` выполняет `SELECT 1` и не зависит от доступности MOEX.

Для запуска без контейнера приложения установите [зависимости](../README.md#тестирование)
и укажите в `.env` параметры отдельной доступной PostgreSQL. Локальный сервис db в основном
Compose не публикует порт на хост. Активируйте виртуальное окружение и выполните команды.

```bash
source .venv/bin/activate
python -m alembic upgrade head
python -m app.main
```

Модуль запускает один процесс Uvicorn с параметрами `APP_HOST`, `APP_PORT` и `LOG_LEVEL`
из настроек приложения. Для запуска через CLI Uvicorn вместо последней команды
используйте `uvicorn app.main:app --workers 1 --no-access-log`. В этом случае адрес,
порт и уровень журналирования сервера задаются параметрами Uvicorn.

### MOEX и TLS

В режиме `mock` URL должен указывать на loopback, localhost или wiremock с явным портом.
Адрес `127.0.0.1` в контейнере относится к самому контейнеру. Обычный Compose не создаёт
заглушку. Для чтения сохранённых данных источник не нужен.

В режиме `live` укажите `MOEX_BASE_URL=https://iss.moex.com/iss`. Оставьте
`MOEX_CA_FILE` пустым, если цепочка уже проходит проверку. При ошибке доверия
проверьте время, имя узла и цепочку сертификатов. Если требуется дополнительный CA,
используйте [инструкцию биржи](https://www.moex.com/kak-sohranit-dostup-k-servisam-birzhi)
и [официальный источник сертификатов НУЦ](https://www.gosuslugi.ru/crt).
Проверьте подлинность и отпечатки по доверенному каналу. Соберите только публичные
сертификаты корневого и выпускающего УЦ в `certs/moex-ca.pem`. Файлы DER сначала
преобразуйте в PEM. Не включайте закрытые ключи или сертификат конечного сайта.

```bash
openssl crl2pkcs7 -nocrl -certfile certs/moex-ca.pem | openssl pkcs7 -print_certs -noout
```

Для Compose задайте `MOEX_CA_FILE=/app/certs/moex-ca.pem`, для процесса на хосте —
`certs/moex-ca.pem`. Каталог сертификатов подключён только для чтения.
После изменения режима или замены файла на работающем стенде пересоздайте только приложение.

```bash
docker compose up -d --no-deps --force-recreate --wait --wait-timeout 180 app
docker compose exec -T app test -r /app/certs/moex-ca.pem
```

Последняя команда нужна только при использовании дополнительного CA. Не отключайте проверку TLS.
Для контроля используйте [примеры API](../README.md#примеры-rest-api). В ранее выполненной
проверке за 02.06–29.08.2025 получены 82 свечи SBER, повторный запрос обслужен из кэша.

## Интеграционные тесты

Подготовьте виртуальное окружение по [инструкции](../README.md#тестирование).
Следующий блок запускает отдельную PostgreSQL в tmpfs, создаёт случайный пароль
и останавливает тестовый проект при выходе. Используйте свободный порт. Убедитесь, что имя stock-analytics-test не занято другим проектом.
Не подключайте тесты к рабочей базе.

```bash
(
  set -eu
  source .venv/bin/activate
  export POSTGRES_TEST_PORT=55432
  POSTGRES_TEST_PASSWORD=$(openssl rand -hex 24)
  export POSTGRES_TEST_PASSWORD
  testdb=(docker compose --env-file /dev/null -p stock-analytics-test -f docker-compose.test.yml)
  trap '"${testdb[@]}" down' EXIT
  "${testdb[@]}" up -d --wait --wait-timeout 90
  export TEST_DATABASE_URL="postgresql+psycopg://stock_analytics_test:${POSTGRES_TEST_PASSWORD}@127.0.0.1:${POSTGRES_TEST_PORT}/stock_analytics_test"
  python -m pytest -q -p no:cacheprovider -m integration tests/integration
)
```

Для собственной БД укажите драйвер `postgresql+psycopg` и имя с суффиксом `_test` в пути URL.
Параметры `database` и `dbname` в query запрещены. Тесты сверяют текущее имя базы,
создают временную схему, применяют миграцию и удаляют схему. Ответы ISS подменяются.
CI использует отдельный [Compose для тестов](../docker-compose.ci-test.yml) внутри DinD.

## GHCR

Конвейер привязан к `ghcr.io/ivan3707/stock-analytics`. До публикации Jenkins
проверяет доступ к существующему пакету и его тегам. В пустом реестре проверка
завершится отказом. Потребуется предварительно подготовленный пакет под управлением
его администраторов. Локальный запуск не требует GHCR.

Для форка согласуйте собственный путь пакета в Jenkinsfile, скриптах и Compose,
а также OCI-ссылку на исходный репозиторий. Найти привязки можно локально.

```bash
git grep -in 'ivan3707/stock-analytics' -- Jenkinsfile scripts docker-compose.prod.yml docker-compose.load.yml
```

Подготовьте раздельные учётные данные для [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).
Публикующей учётной записи нужны чтение пакета и `write:packages`, загрузчику —
`read:packages`. Права удаления пакетов не требуются. Не передавайте токены в аргументах команд.

## Jenkins и DinD

Jenkins работает с двумя Engine. Сборочный DinD доступен внутри управляющей сети
по TLS на `docker:2376`. Развёртывание использует сокет основного Engine.
Доступ к сокету даёт полномочия управления Docker, а DinD запускается в privileged.
Не выполняйте на этом узле задания из недоверенных ветвей или внешних pull request.

```bash
(
  set -eu
  test -S /var/run/docker.sock
  DOCKER_SOCKET_GID=$(stat -c '%g' /var/run/docker.sock)
  export DOCKER_SOCKET_GID
  ci=(docker compose --env-file /dev/null -p stock-analytics-ci -f docker-compose.ci.yml)
  "${ci[@]}" config --quiet
  "${ci[@]}" up -d --build --wait --wait-timeout 180
  "${ci[@]}" ps
  "${ci[@]}" exec -T jenkins id
  "${ci[@]}" exec -T jenkins docker compose version
  "${ci[@]}" exec -T jenkins python3 --version
  "${ci[@]}" exec -T jenkins trivy --version
)
```

Дождитесь открытия [Jenkins](http://127.0.0.1:8080/). Для первой разблокировки
получите содержимое `/var/jenkins_home/secrets/initialAdminPassword` внутри контейнера
jenkins в приватной сессии без записи экрана. Не помещайте его в журнал сборки.
Создайте администратора, оставьте аутентификацию включённой. Проверьте
[плагины](../infrastructure/jenkins/plugins.txt) и один executor на встроенном узле.

### Jenkins Credentials

В Manage Jenkins → Credentials → System → Global credentials добавьте следующие записи.

| ID | Тип | Значение |
|---|---|---|
| `ghcr-push` | Username with password | Имя GitHub и токен публикации |
| `ghcr-pull` | Username with password | Имя GitHub и токен чтения |
| `prod-postgres-password` | Secret text | Постоянный пароль рабочей PostgreSQL |

Сохраните пароль БД в менеджере секретов. Ротация требует согласованной смены пароля роли.
Для GHCR используются временные каталоги Docker и вход через `--password-stdin`.

### Pipeline job

Создайте New Item → `stock-analytics` → Pipeline. Выберите Pipeline script from SCM → Git,
URL `https://github.com/Ivan3707/stock-analytics.git`, Branch Specifier `*/main`,
Script Path `Jenkinsfile`. Публичный репозиторий доступен без credentials для checkout.
Сохраните задание без автоматических триггеров. При первом запуске через Build Now
используются значения по умолчанию. После загрузки параметров доступен Build with Parameters.

## Release

Нужен новый коммит main с ещё не опубликованным SHA. Оставьте `ROLLBACK_SHA` пустым,
`LOAD_ONLY`, `DEMO_CRITICAL` и `DEMO_LOAD_FAILURE` выключенными. Выберите `LOAD_PROFILE=CI`
и `MOEX_TARGET=mock` для проверки без обращений к бирже. Для live предусмотрены
`live` и `live-with-ca`. Нагрузочный проект всегда использует WireMock.

Для `live-with-ca` заранее подготовьте проверенный PEM и разместите его в отдельном
именованном томе Deploy Engine. Следующий блок предназначен для первоначального заполнения.

```bash
(
  set -eu
  test -s certs/moex-ca.pem
  docker volume create stock-analytics-prod-certs
  docker run --rm --mount "type=bind,source=$PWD/certs,target=/input,readonly" \
    --mount type=volume,source=stock-analytics-prod-certs,target=/output \
    docker:29.10.2-cli sh -ec 'test ! -e /output/moex-ca.pem && cp /input/moex-ca.pem /output/moex-ca.pem && chmod 644 /output/moex-ca.pem'
)
```

Jenkins проверяет тег перед тестами и повторно перед публикацией. Неопределённый ответ
реестра останавливает выпуск. Защита действует в пределах одного последовательного задания.
После push Jenkins сохраняет ID образа в томе jenkins_home. Deploy проверяет соответствие
образа и контейнера, при необходимости заменяет app и сохраняет существующую db.
Проверка /health предшествует нагрузке. После очистки она повторяется.

```bash
docker ps --filter label=com.docker.compose.project=stock-analytics-prod \
  --format '{{.Names}} {{.Image}} {{.Status}}'
curl -fsS http://127.0.0.1:8001/health
docker volume inspect stock-analytics-prod_postgres_data --format '{{.Name}} {{.CreatedAt}}'
```

### LOAD_ONLY

Выберите `LOAD_ONLY=true`, нужный `LOAD_PROFILE`, пустой `ROLLBACK_SHA` и выключенный
`DEMO_CRITICAL`. Jenkins пропускает тесты кода, сборку, Trivy, push и deploy. Нужны
работающий healthy-контейнер, совпадение текущего main с развёрнутым SHA, локальный
образ и соответствующая запись о публикации в Jenkins. Перед нагрузкой сверяются ID
рабочего и нагрузочного приложения. Смена `MOEX_TARGET` в этом режиме не меняет prod.

### Rollback

Укажите в `ROLLBACK_SHA` полный SHA опубликованного релиза из 40 строчных шестнадцатеричных
символов. Отключите LOAD_ONLY и демонстрационные параметры, укажите нужный MOEX_TARGET.
Выполняются pull, развёртывание и smoke без повторной публикации и JMeter.
Откат не понижает версию схемы. Заранее проверьте совместимость приложения с БД.
Для возврата укажите SHA более новой опубликованной версии.

### Trivy

Сканируется архив собранного образа. При CRITICAL или ошибке сканера публикация
останавливается. Доступный отчёт сохраняется как `trivy.json` в Artifacts.
При обнаружении уязвимости проверьте компонент и базовый образ, выпустите исправление
новым коммитом. Режим `DEMO_CRITICAL=true` сканирует отдельный устаревший образ
и принудительно завершает демонстрацию без публикации. Проверяйте причину отказа по журналу.

## Изолированная сеть нагрузки

Для мониторинга необходимы две внешние сети. `stock-analytics-prod-app` создаётся при
развёртывании prod. `stock-analytics-load-internal` создаёт скрипт нагрузки либо оператор
до старта мониторинга. Обе сети должны существовать на Deploy Engine.

```bash
(
  set -eu
  docker network inspect stock-analytics-prod-app --format '{{.Name}}'
  net=stock-analytics-load-internal
  if ! docker network inspect "$net" >/dev/null 2>&1; then
    docker network create --driver bridge --internal "$net"
  fi
  mode=$(docker network inspect "$net" --format '{{.Internal}} {{.Driver}}')
  [[ "$mode" == 'true bridge' ]] || { echo "Проверьте сеть $net" >&2; exit 1; }
  docker network inspect "$net" --format '{{range .Containers}}{{println .Name}}{{end}}'
)
```

Между испытаниями в сети может оставаться Prometheus. Если тип сети не совпадает
или обнаружены посторонние контейнеры, выясните их назначение до запуска профиля.
У нагрузки нет доступа к реальной MOEX и рабочей БД.

## Prometheus и Grafana

Проверьте расположение сокета containerd на хосте Docker. Для локального Linux можно
проверить типовые пути следующей командой.

```bash
for sock in /run/containerd/containerd.sock /run/docker/containerd/containerd.sock; do
  if [[ -S "$sock" ]]; then printf '%s\n' "$sock"; fi
done
```

Укажите путь без префикса `/rootfs`. Для нового тома Grafana сохраните выбранный пароль
в менеджере секретов. При повторном запуске используйте действующую учётную запись.
Значения окружения и пароль ниже ограничены дочерней оболочкой.

```bash
(
  set -eu
  export CADVISOR_CONTAINERD_SOCKET=/run/containerd/containerd.sock
  export GRAFANA_ADMIN_USER=admin
  read -rsp 'Пароль Grafana: ' GRAFANA_ADMIN_PASSWORD
  printf '\n'
  export GRAFANA_ADMIN_PASSWORD
  mon=(docker compose --env-file /dev/null -p stock-analytics-monitoring -f docker-compose.monitoring.yml)
  "${mon[@]}" config --quiet
  "${mon[@]}" up -d --build --wait --wait-timeout 240
  "${mon[@]}" ps
)
```

В [Prometheus Targets](http://127.0.0.1:9090/targets) проверьте доступность production
и cAdvisor. В отсутствие нагрузочных контейнеров цель load остаётся DOWN.
Дождитесь нескольких интервалов сбора по 15 секунд и проверьте метрики.

```bash
prom=http://127.0.0.1:9090
curl -fsS --get "$prom/api/v1/query" --data-urlencode 'query=up'
curl -fsS --get "$prom/api/v1/query" \
  --data-urlencode 'query=sum by (project,service) (container_memory_working_set_bytes{job="cadvisor"})'
curl -fsS http://127.0.0.1:3000/api/health
```

В [Grafana](http://127.0.0.1:3000/) откройте Dashboards → Stock Analytics.
В Application выберите production или load. В Infrastructure проверьте CPU,
память и сетевой обмен. Панели и источники подключаются из
[каталога Grafana](../infrastructure/grafana/). После изменения JSON при необходимости
перезапустите только grafana с теми же переменными окружения и командой
`"${mon[@]}" restart grafana` внутри блока выше вместо `up`.

cAdvisor читает файловую систему хоста и сокет Docker. Монтирование сокета
в режиме read-only не ограничивает операции Docker API чтением.

### Loki и Alloy

Alloy собирает JSON-события app и load-app через Docker и передаёт их в Loki.
Для проверки выполните запрос без обращения к ISS.

```bash
curl -fsS -D - -o /dev/null 'http://127.0.0.1:8001/api/v1/instruments?limit=1'
```

Скопируйте значение заголовка `X-Request-ID`. В Grafana Explore выберите Loki,
задайте диапазон последних 15 минут и замените `REQUEST_ID` полученным значением.

```logql
{service="stock-analytics",environment="production"} | json | request_id="REQUEST_ID"
```

Сверьте маршрут и код ответа. Для нагрузочного приложения замените окружение на
`load` и выберите временной интервал прогона. Успешные служебные опросы исключены из журнала.

## Запуск CI и Stress

Запустите Release с CI или выберите LOAD_ONLY для текущего опубликованного SHA.
Для расширенного профиля задайте `LOAD_ONLY=true` и `LOAD_PROFILE=Stress`.
Не запускайте параллельно другие сборки на том же стенде. Убедитесь в доступности
ресурсов для Java, PostgreSQL и второй копии приложения.

| Профиль | Прогрев | Измерения |
|---|---|---|
| CI | 5 VU | 10 и 25 VU |
| Stress | 5 VU | 10, 25, 50 и 100 VU |

Во время испытания проверьте четыре контейнера и подключённые сети.

```bash
docker ps --filter label=com.docker.compose.project=stock-analytics-load \
  --format '{{.Names}} {{.Status}} {{.Networks}} {{.Ports}}'
docker stats --no-stream
```

Скрипт загружает синтетические данные через WireMock и проверяет обновления PostgreSQL.
Нарушение порога завершает Jenkins со статусом FAILURE после вычисления метрик.
Автоматического отката приложения нет. Для отдельной демонстрации отказа можно задать
`DEMO_LOAD_FAILURE=true` с CI и LOAD_ONLY. В этом режиме порог p95 равен 0 мс.
Не смешивайте такие результаты с обычными измерениями.

### Артефакты и очистка

Откройте конкретную сборку Jenkins → Artifacts и скачайте ZIP целиком.
Jenkins хранит десять запусков и артефакты пяти. Распакуйте архив в новый каталог.

```bash
(
  set -eu
  read -rp 'Путь к архиву Jenkins: ' archive
  dest=$(mktemp -d)
  unzip -q "$archive" -d "$dest"
  out="$dest/load-testing/results"
  test -s "$out/metadata.json"
  cat "$out/metadata.json" "$out/summary.csv" "$out/summary.json"
  cat "$out/db-seed.txt" "$out/db-after.txt"
  find "$out" -name index.html -print
)
```

Если скачан только подкаталог, укажите в `out` каталог с `metadata.json`.
Сверьте SHA, профиль, границы измерений и массив failures. Открывайте
`users-25/report/index.html` вместе с соседними ресурсами. При сбое до генерации
отчёта проверьте Console Output, services.txt, wiremock.log и журналы JMeter.
Подробности расчёта приведены в [методике](LOAD_TESTING.md).

После завершения две первые команды должны вернуть пустые списки, последняя — HTTP 200.

```bash
docker ps -aq --filter label=com.docker.compose.project=stock-analytics-load
docker volume ls -q --filter label=com.docker.compose.project=stock-analytics-load
curl -fsS -w '\nHTTP %{http_code}\n' http://127.0.0.1:8001/health
```

## Остановка компонентов

Дождитесь завершения заданий. Выполняйте только команды для нужных компонентов.
`stop` сохраняет контейнеры, сети и постоянные тома. Мониторинг и Jenkins можно
остановить независимо от приложения. Для повторного запуска используйте те же
настройки Compose или `docker start` для существующих контейнеров в порядке зависимостей.

```bash
docker compose stop
```

Для мониторинга и Jenkins можно остановить существующие контейнеры по метке проекта
без повторной передачи паролей. Сначала остановите Jenkins, затем его DinD.

```bash
stop_service() {
  local project=$1 service=$2 id
  id=$(docker ps -q --filter "label=com.docker.compose.project=$project" \
    --filter "label=com.docker.compose.service=$service") || return 1
  if [[ -n "$id" ]]; then docker stop -t 90 "$id"; fi
}
for service in grafana prometheus alloy loki cadvisor; do
  stop_service stock-analytics-monitoring "$service"
done
stop_service stock-analytics-ci jenkins && stop_service stock-analytics-ci docker
```

При необходимости остановить также рабочее приложение выполните в той же сессии Bash
после определения функции `stop_service` следующее.

```bash
stop_service stock-analytics-prod app && stop_service stock-analytics-prod db
```

Для восстановления остановленного prod через Jenkins используйте Rollback на уже
опубликованный SHA. Повторный Release того же тега будет заблокирован.

## Docker Desktop и Windows

Включите Linux containers и WSL 2. В PowerShell используйте `curl.exe` и `.venv\Scripts\python.exe` для локальных проверок.
Права сокета и путь containerd определяйте внутри Linux-окружения Docker Desktop.

```powershell
$gid = docker run --rm -v /var/run/docker.sock:/var/run/docker.sock:ro docker:29.10.2-cli stat -c '%g' /var/run/docker.sock
if ($LASTEXITCODE -ne 0 -or "$gid" -notmatch '^[0-9]+$') { throw 'Проверьте сокет Docker' }
$env:DOCKER_SOCKET_GID = "$gid"
docker compose -p stock-analytics-ci -f docker-compose.ci.yml up -d --build --wait --wait-timeout 180
docker run --rm --mount type=bind,source=/,target=/rootfs,readonly docker:29.10.2-cli sh -c 'find /rootfs/run -name containerd.sock -type s'
```

На проверенном стенде использовался `/run/containerd/containerd.sock`.
В другой установке возможен `/run/docker/containerd/containerd.sock`.
Укажите путь без `/rootfs` в `$env:CADVISOR_CONTAINERD_SOCKET`.
Для мониторинга после создания обеих сетей используйте отдельную учётную запись.

```powershell
$login = Get-Credential -UserName 'admin' -Message 'Grafana'
try {
    $env:GRAFANA_ADMIN_USER = $login.UserName
    $env:GRAFANA_ADMIN_PASSWORD = $login.GetNetworkCredential().Password
    docker compose -p stock-analytics-monitoring -f docker-compose.monitoring.yml up -d --build --wait --wait-timeout 240
} finally {
    Remove-Item Env:GRAFANA_ADMIN_USER,Env:GRAFANA_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    Remove-Variable login
}
```

## Диагностика

| Симптом | Что проверить |
|---|---|
| Приложение не готово | `docker compose ps` и `docker compose logs --tail 60 app db`. Проверьте пароль существующего тома и миграции |
| Поиск или sync недоступен | Режим источника, адрес ISS, доверие к CA. Учитывайте Retry-After и ограничения клиента |
| Permission denied при обращении Jenkins к Docker | Сравните GID сокета с группами пользователя jenkins внутри контейнера. Пересоздайте jenkins с корректным GID, не меняйте права сокета |
| Тег уже существует | Для нагрузки выберите LOAD_ONLY, для повторного развёртывания — ROLLBACK_SHA |
| GHCR отказал в доступе или не ответил | Проверьте доступ к пакету, срок токенов, DNS и TLS. Не считайте сетевую ошибку отсутствием тега |
| Не совпадают ID образов | Сверьте SHA checkout, запись Jenkins, тег, фактические ID prod и load. Не подменяйте локальный тег вручную |
| cAdvisor не показывает контейнеры | Проверьте сокет containerd, cgroups, доступ к proc и метки Compose. Не расширяйте привилегии контейнера |
| Нет событий в Loki | Проверьте окружение, интервал времени, состояние Alloy и метки контейнера |
| Ошибка Load Test | Отличите превышение p95 по summary.json от сбоя запуска, отсутствия данных или отчёта. Проверьте cleanup и /health |
