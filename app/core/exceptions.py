from fastapi.responses import JSONResponse

from app.schemas.common import ErrorInfo, ErrorResponse

ERRORS = {
    400: ("BAD_REQUEST", "Некорректный запрос"),
    404: ("NOT_FOUND", "Ресурс не найден"),
    405: ("METHOD_NOT_ALLOWED", "Метод не поддерживается"),
    422: ("VALIDATION_ERROR", "Некорректные параметры запроса"),
    429: ("SYNC_BUSY", "Уже выполняется синхронизация"),
    500: ("INTERNAL_ERROR", "Внутренняя ошибка сервиса"),
    502: ("MOEX_BAD_RESPONSE", "Некорректный ответ MOEX"),
    503: ("MOEX_UNAVAILABLE", "MOEX временно недоступна"),
    504: ("MOEX_TIMEOUT", "Истекло время ожидания MOEX"),
}


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str | None = None,
        message: str | None = None,
        *,
        retry_after: int | None = None,
    ):
        default_code, default_message = ERRORS.get(status, ("HTTP_ERROR", "Ошибка запроса"))
        self.info = ErrorInfo(code=code or default_code, message=message or default_message)
        self.status = status
        self.headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
        super().__init__(self.info.message)

    def response(self) -> JSONResponse:
        return JSONResponse(
            ErrorResponse(error=self.info).model_dump(),
            status_code=self.status,
            headers=self.headers,
        )


def instrument_not_found() -> ApiError:
    return ApiError(404, "INSTRUMENT_NOT_FOUND", "Инструмент не найден")


def database_unavailable() -> ApiError:
    return ApiError(503, "DATABASE_UNAVAILABLE", "База данных недоступна")


def error_responses(*statuses: int) -> dict:
    responses = {}
    for status in statuses:
        response = {
            "model": ErrorResponse,
            "description": ERRORS[status][1] if status != 503 else "Зависимость недоступна",
        }
        if status in {429, 503, 504}:
            response["headers"] = {
                "Retry-After": {
                    "description": "Время до повторного запроса в секундах, если известно",
                    "schema": {"type": "integer"},
                }
            }
        responses[status] = response
    return responses
