"""Gli errori API portano un ``code`` stabile: la traduzione la fa il frontend."""

from rest_framework import status
from rest_framework.views import exception_handler


class ApiError(Exception):
    def __init__(self, code: str, http_status: int = status.HTTP_400_BAD_REQUEST, **extra):
        self.code, self.http_status, self.extra = code, http_status, extra
        super().__init__(code)


def api_exception_handler(exc, context):
    from rest_framework.response import Response

    if isinstance(exc, ApiError):
        return Response({"code": exc.code, **exc.extra}, status=exc.http_status)
    response = exception_handler(exc, context)
    if response is not None and isinstance(response.data, dict) and "code" not in response.data:
        codes = {
            status.HTTP_401_UNAUTHORIZED: "not_authenticated",
            status.HTTP_403_FORBIDDEN: "permission_denied",
            status.HTTP_404_NOT_FOUND: "not_found",
            status.HTTP_429_TOO_MANY_REQUESTS: "throttled",
        }
        code = codes.get(response.status_code)
        if code:
            response.data = {**response.data, "code": code}
    return response
