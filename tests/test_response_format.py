"""ReadableErrors：业务性的校验错误要按前端能显示提示的格式返回。"""
import unittest

from fastapi import APIRouter, FastAPI, HTTPException, Query
from fastapi.testclient import TestClient

from app.core.response import ReadableErrors, ok


class ReadableErrorsTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        router = APIRouter(route_class=ReadableErrors)

        @router.get("/bad")
        async def bad():
            raise HTTPException(status_code=400, detail="股票代码应形如 002226.SZ")

        @router.get("/missing")
        async def missing():
            raise HTTPException(status_code=404, detail="条目不存在")

        @router.get("/forbidden")
        async def forbidden():
            raise HTTPException(status_code=403, detail="没有权限")

        @router.get("/auth")
        async def auth():
            raise HTTPException(status_code=401, detail="未登录")

        @router.get("/need")
        async def need(q: int = Query(...)):
            return ok({"q": q})

        @router.get("/fine")
        async def fine():
            return ok([1, 2])

        app.include_router(router)
        self.client = TestClient(app)

    def test_business_errors_carry_their_message(self):
        resp = self.client.get("/bad")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"code": 400, "msg": "股票代码应形如 002226.SZ", "data": None})
        self.assertEqual(self.client.get("/missing").json(), {"code": 404, "msg": "条目不存在", "data": None})

    def test_auth_errors_keep_http_status(self):
        self.assertEqual(self.client.get("/auth").status_code, 401)
        self.assertEqual(self.client.get("/forbidden").status_code, 403)

    def test_validation_errors_are_readable(self):
        body = self.client.get("/need").json()
        self.assertEqual(body["code"], 422)
        self.assertIn("q", body["msg"])

    def test_success_is_untouched(self):
        resp = self.client.get("/fine")
        self.assertEqual(resp.json(), {"code": 200, "msg": "success", "data": [1, 2]})
        self.assertEqual(self.client.get("/need", params={"q": 3}).json()["data"], {"q": 3})


if __name__ == "__main__":
    unittest.main()
