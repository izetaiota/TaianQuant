"""统一响应格式，匹配 art-design-pro 前端拦截器要求: { code, msg, data }"""
from typing import Any

from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute


def ok(data: Any = None, msg: str = "success") -> dict:
    return {"code": 200, "msg": msg, "data": data}


def fail(msg: str = "error", code: int = 400) -> JSONResponse:
    return JSONResponse(status_code=200, content={"code": code, "msg": msg, "data": None})


class ReadableErrors(APIRoute):
    """让路由里的校验错误带着看得懂的提示返回。

    前端请求封装只显示「HTTP 200 + 业务码」里的 msg，遇到 HTTPException（HTTP 400/404）只会提示「服务器内部错误」。
    挂上这个 route_class 的路由，业务性的 HTTPException 与入参校验错误都按 fail() 的格式返回；
    登录相关的 401/403 保持原样，前端的登出流程依赖它们。
    """

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except HTTPException as exc:
                if exc.status_code in (401, 403):
                    raise
                return fail(str(exc.detail), code=exc.status_code)
            except RequestValidationError as exc:
                first = (exc.errors() or [{}])[0]
                field = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
                return fail(f"参数 {field} 不合法：{first.get('msg', '输入有误')}", code=422)

        return handler
