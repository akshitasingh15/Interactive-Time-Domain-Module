from fastapi import Request
from fastapi.responses import JSONResponse

from eeg_core.validation import ValidationError


import math
from typing import Any


def json_safe(obj: Any) -> Any:
    """Replace NaN/Inf with None for JSON responses."""
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [json_safe(v) for v in obj]
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    try:
        import numpy as np

        if isinstance(obj, (np.floating,)):
            v = float(obj)
            return v if math.isfinite(v) else None
        if isinstance(obj, (np.integer,)):
            return int(obj)
    except ImportError:
        pass
    return obj


def error_body(code: str, message: str, field: str | None = None) -> dict:
    err = {"code": code, "message": message}
    if field is not None:
        err["field"] = field
    return {"error": err}


async def validation_exception_handler(request: Request, exc: ValidationError):
    return JSONResponse(status_code=400, content=error_body(exc.code, exc.message, exc.field))


async def generic_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, ValidationError):
        return await validation_exception_handler(request, exc)
    return JSONResponse(status_code=400, content=error_body("ERROR", str(exc)))


async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(status_code=400, content=error_body("VALIDATION", str(exc)))