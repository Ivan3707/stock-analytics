import uvicorn

from app.core.config import Settings
from app.core.logging import configure_logging
from app.factory import create_app


def main() -> None:
    settings = Settings()
    configure_logging()
    uvicorn.run(
        create_app(settings),
        host=settings.app_host,
        port=settings.app_port,
        workers=1,
        access_log=False,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
