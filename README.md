# Stock Analytics

Учебный REST API для поиска акций TQBR, синхронизации завершённых дневных OHLCV-свечей и технического анализа сохранённой истории из PostgreSQL.

[Требования](docs/REQUIREMENTS.md) · [Архитектура](docs/ARCHITECTURE.md) · [API](docs/API.md) · [План](docs/ROADMAP.md) · [Чек-лист](docs/CHECKLIST.md) · [Прогресс](docs/PROGRESS.md)

## Локальный запуск

Базовая версия Python — 3.12. Этапы 1 и 2 проверены на Python 3.13 в Windows. Для создания окружения с этой версией используйте `py -3.13` или `python3.13`. Для запуска понадобится существующая PostgreSQL и пользователь с правом создавать таблицы в выбранной базе. `requirements.lock` закрепляет прямые и транзитивные зависимости, включая NumPy, Ruff и Pytest.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
Copy-Item .env.example .env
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
cp .env.example .env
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

### Интеграционные тесты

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

### Ручная сверка с MOEX

В чистой БД для реальных котировок примените миграцию и запустите приложение с этими настройками.

```powershell
$env:MOEX_MODE = 'live'
$env:MOEX_BASE_URL = 'https://iss.moex.com/iss'
.\.venv\Scripts\python.exe -m app
```

```bash
MOEX_MODE=live MOEX_BASE_URL=https://iss.moex.com/iss .venv/bin/python -m app
```

В другом терминале проверьте доступность БД, найдите SBER и синхронизируйте один торговый день.

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/health'
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/instruments/search?q=SBER&limit=2'
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/instruments/SBER/sync' -Method Post `
  -ContentType 'application/json' -Body '{"date_from":"2025-06-02","date_to":"2025-06-02"}'
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/instruments/SBER/candles?date_from=2025-06-02&date_to=2025-06-02'
```

```bash
curl -fsS 'http://127.0.0.1:8000/health'
curl -fsS 'http://127.0.0.1:8000/api/v1/instruments/search?q=SBER&limit=2'
curl -fsS 'http://127.0.0.1:8000/api/v1/instruments/SBER/sync' \
  -H 'Content-Type: application/json' --data '{"date_from":"2025-06-02","date_to":"2025-06-02"}'
curl -fsS 'http://127.0.0.1:8000/api/v1/instruments/SBER/candles?date_from=2025-06-02&date_to=2025-06-02'
```
