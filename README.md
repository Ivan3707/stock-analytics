# Stock Analytics

Учебный REST API для получения, хранения и технического анализа дневных котировок акций Московской биржи. Источник данных — MOEX ISS. Аналитика: SMA, EMA, RSI, MACD, статистика за период и детерминированная текстовая сводка. Без портфелей, сделок, авторизации, прогнозов и фронтенда.

Стек: Python, FastAPI, SQLAlchemy 2.0 (sync), PostgreSQL, Alembic, HTTPX, Pydantic, NumPy/Pandas, Pytest, Ruff; Docker Compose, Jenkins, GHCR, Prometheus, Grafana, Trivy, Loki, Grafana Alloy, Apache JMeter, WireMock.

Цель — закрыть блоки А, Б и В университетского задания. Проект создаётся с нуля, без готового шаблона.

Документация: [требования](docs/REQUIREMENTS.md), [архитектура](docs/ARCHITECTURE.md), [API](docs/API.md), [аналитика](docs/ANALYTICS.md), [план](docs/ROADMAP.md), [чек-лист](docs/CHECKLIST.md), [прогресс](docs/PROGRESS.md). Инструкции агента — `AGENTS.md`.

Статус: проектирование завершено, реализация ещё не начата. Команды запуска будут добавлены после реализации.
