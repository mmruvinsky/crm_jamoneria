from fastapi import HTTPException


class ApiError(HTTPException):
    """Error con un código estable para que la PWA sepa qué mostrar.

    La respuesta es {"detail": mensaje, "code": código, ...extra}.
    """

    def __init__(self, status: int, mensaje: str, code: str, **extra):
        super().__init__(status_code=status, detail=mensaje)
        self.code = code
        self.extra = extra


def no_encontrado(que: str) -> ApiError:
    return ApiError(404, f"{que} no encontrado", "no_encontrado")


def sin_permiso() -> ApiError:
    return ApiError(403, "Tu rol no tiene permiso para esto", "sin_permiso")
