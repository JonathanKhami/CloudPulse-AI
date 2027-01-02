"""Request boundaries shared by FastAPI routes. Never reflect rejected data."""

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

CONTROL_LIMIT = 1024


async def invalid_input(_request: Request, _error: RequestValidationError) -> JSONResponse:
    # FastAPI's default diagnostics can contain arbitrary field names and values.
    # Keep the documented validation response shape with only application-owned text.
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {
                    "loc": ["request"],
                    "msg": "Check the path, query parameters and request body.",
                    "type": "value_error",
                }
            ]
        },
    )


async def no_query(request: Request) -> None:
    if request.query_params:
        raise HTTPException(422, "This operation accepts no query parameters.")


async def no_body(request: Request) -> None:
    async for chunk in request.stream():
        if chunk:
            raise HTTPException(422, "This operation does not take a request body.")


async def unique_filters(request: Request) -> None:
    if len(request.query_params.multi_items()) != len(request.query_params):
        raise HTTPException(422, "Supply each filter once.")


async def require_json(request: Request) -> None:
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send a JSON request.")


def body_schema(model: type[BaseModel]) -> dict:
    """Document JSON read by a dependency instead of a FastAPI body parameter."""
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


async def read_json[T: BaseModel](request: Request, model: type[T], message: str) -> T:
    """Read a body bounded by the route's max_body_size, including chunked input."""
    await require_json(request)
    try:
        return model.model_validate_json(await request.body())
    except ValidationError:
        raise HTTPException(422, message) from None
