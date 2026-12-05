"""One error shape for the whole API."""

from __future__ import annotations


class ApiError(Exception):
    """Raised before any money moves. The request transaction is rolled back."""

    def __init__(
        self,
        status: int,
        type_: str,
        code: str,
        message: str,
        param: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.headers = headers
        self.status = status
        self.type = type_
        self.code = code
        self.message = message
        self.param = param

    def body(self, request_id: str) -> dict:
        return error_body(self.type, self.code, self.message, self.param, request_id)


def error_body(
    type_: str, code: str, message: str, param: str | None, request_id: str
) -> dict:
    return {
        "error": {
            "type": type_,
            "code": code,
            "message": message,
            "param": param,
            "request_id": request_id,
        }
    }


def invalid(code: str, message: str, param: str | None = None) -> ApiError:
    return ApiError(400, "invalid_request", code, message, param)


def not_found(what: str, id_: str) -> ApiError:
    return ApiError(404, "invalid_request", "not_found", f"No {what} with id {id_}.", "id")
