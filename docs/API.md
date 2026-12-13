# REST API

Префикс `/api/v1`. JSON. Тикеры принимаются в обоих регистрах и приводятся к верхнему. Первый символ — латинская буква или цифра, далее допустимы также `_` и `-`. Даты YYYY-MM-DD, включительные; timestamps UTC ISO 8601. Данные OHLCV цены — JSON number, аналитика float/number; недоступные значения null (не NaN/Inf). Валидация ticker (непустой, до 36, допустимые символы MOEX, без path traversal), q, дат и параметров. date_from <= date_to; обязательные границы для sync, candles, indicators, statistics, analysis. В sync обе даты передаются в теле JSON, в GET — в query. Для аналитики и истории ограничить один диапазон 366 календарными днями (уточнение для ограниченного ресурса, допускается позже расширить). Отрицательные offset запрещены. Не обещать полноту истории при частичной синхронизации: возвращать фактические границы и число свечей.

| Метод | Путь | Результат |
|---|---|---|
| GET | /instruments/search?q=сбер&limit=20 | items, total; q 1..100, limit 1..100 (20) |
| GET | /instruments?limit=20&offset=0 | items, total; limit 1..100; сортировка ticker |
| GET | /instruments/{ticker} | метаданные и последняя сохранённая цена |
| POST | /instruments/{ticker}/sync | загрузка и атомарная запись |
| GET | /instruments/{ticker}/candles | OHLCV из БД; limit 1..366 (100), offset=0 |
| GET | /instruments/{ticker}/indicators | временной ряд индикаторов |
| GET | /instruments/{ticker}/statistics | статистика |
| GET | /instruments/{ticker}/analysis | сводка по умолчанию |

Search/list item: `ticker, name, currency, board`. Search total — число совпадений до limit. Details: те же поля + `latest_close, latest_candle_date, last_synced_at, candles_count`; null если цены нет.

Sync body: `{"date_from":"2025-01-01","date_to":"2025-12-01"}`. Response 200: `ticker,date_from,date_to,candles_received,candles_upserted,cached,synced_at`. На cache hit candles_upserted=0, synced_at время предыдущей операции; cached=true. При первой sync автоматически создаётся инструмент. На пустом диапазоне для известного инструмента 200 с нулевыми счётчиками. При повторном live запросе в TTL обращаться к БД не обязательно при наличии успешного кэша. Не создавать дубликаты.

Candles response: `ticker,interval:"1d",items,total,actual_date_from,actual_date_to`; items: `date,open,high,low,close,volume`; ASC date; total по всему диапазону, фактические даты по всему набору до pagination. Для известного инструмента и пустого диапазона items=[], total=0, actual dates=null.

Indicators query: date_from,date_to,sma_short=20,sma_long=50,ema_short=12,ema_long=26,rsi_period=14,macd_fast=12,macd_slow=26,macd_signal=9. SMA/EMA/MACD fast/slow 2..250, RSI/MACD signal 2..100; short< long, fast< slow. Response: `ticker,candles_count,actual_date_from,actual_date_to,parameters,items`. В объекте `parameters` указаны все восемь применённых периодов под именами параметров запроса. Items: `date,close,sma_short,sma_long,ema_short,ema_long,rsi,macd,macd_signal,macd_histogram`. Расчёт по всем свечам диапазона ASC, без pagination и прогрева до date_from.

Statistics response: `ticker,candles_count,actual_date_from,actual_date_to,return_percent,volatility_percent,max_price,min_price,average_price,max_drawdown_percent,average_volume,volume_change_percent`.

Analysis response: `ticker,as_of,price,candles_count,actual_date_from,actual_date_to,trend,momentum,market_state,volume_activity,indicators,statistics,summary`. Параметры индикаторов фиксированы по умолчанию; indicators: `sma_20,sma_50,ema_12,ema_26,rsi,macd,macd_signal,macd_histogram`; statistics — восемь числовых полей. as_of = последняя фактическая дата, price = close. summary на русском, без прогнозов/советов.

## Ошибки
Единый формат `{"error":{"code":"INSTRUMENT_NOT_FOUND","message":"Инструмент не найден","details":null}}` (включая validation handler, не раскрывать внутренние исключения). 404 неизвестный инструмент. Аналитические методы возвращают 404 с кодом `CANDLES_NOT_FOUND`, если инструмент сохранён, а в диапазоне нет свечей. 422 неверные параметры; 429 внутренняя занятость/лимит; 500 неожиданные ошибки; 502 неправильный ответ MOEX; 503 недоступность БД/MOEX/cooldown; 504 timeout. Retry-After по возможности. При наличии свечей, но недостатке истории — 200 с null и insufficient_data.

## Служебные
`GET /health` выполняет SELECT 1 и возвращает 200 при доступной БД, 503 при ошибке подключения. Внешних запросов нет. `GET /metrics` возвращает текст Prometheus для текущего процесса без запросов к БД и MOEX. См. [метрики](ARCHITECTURE.md#наблюдаемость). Документация доступна по /docs, /redoc, /openapi.json. /instruments/search регистрируется раньше динамического маршрута.

Каждому запросу сервер присваивает новый идентификатор из 32 шестнадцатеричных символов и возвращает его в заголовке `X-Request-ID`, в том числе при ошибке. Входной идентификатор игнорируется. Тела JSON прежних методов сохранены.
