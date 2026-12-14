"""End-to-end API tests for KCG backend (isolated temp SQLite DB via ASGI)."""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import urlsplit

# Point DATABASE_URL to an isolated temp SQLite database before importing app
_TMP_DIR = tempfile.TemporaryDirectory()
_TEST_DB_PATH = Path(_TMP_DIR.name) / "test_kcg.db"

os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH}"
os.environ["JWT_SECRET"] = "test-secret-key-for-ci"
os.environ["ADMIN_BOOTSTRAP_USERNAME"] = "admin"
os.environ["ADMIN_BOOTSTRAP_PASSWORD"] = "AdminPass123!"
os.environ["DEV_RETURN_RESET_CODE"] = "true"
os.environ["ENVIRONMENT"] = "development"

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import app, lifespan  # noqa: E402
from config.database import SessionLocal, engine  # noqa: E402
from models.user import User  # noqa: E402


class _Response:
    def __init__(self, status_code: int, body: bytes):
        self.status_code = status_code
        self.text = body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.text)


class ASGIClient:
    """Minimal dependency-free ASGI test client."""

    def __init__(self, asgi_app):
        self.app = asgi_app
        self.loop = asyncio.new_event_loop()
        self._cm = lifespan(self.app)
        self.loop.run_until_complete(self._cm.__aenter__())

    def close(self):
        self.loop.run_until_complete(self._cm.__aexit__(None, None, None))
        self.loop.close()

    def request(
        self,
        method: str,
        url: str,
        json_body: Optional[dict] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> _Response:
        parsed = urlsplit(url)
        raw_headers = []
        body_bytes = b""
        if json_body is not None:
            body_bytes = json.dumps(json_body).encode("utf-8")
            raw_headers.append((b"content-type", b"application/json"))
            raw_headers.append((b"content-length", str(len(body_bytes)).encode("ascii")))
        for k, v in (headers or {}).items():
            raw_headers.append((k.lower().encode("ascii"), v.encode("utf-8")))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "path": parsed.path,
            "raw_path": parsed.path.encode("ascii"),
            "query_string": parsed.query.encode("ascii"),
            "headers": raw_headers,
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }

        sent = False
        status_holder = {"code": 500}
        chunks = []

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body_bytes, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                status_holder["code"] = message["status"]
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        self.loop.run_until_complete(self.app(scope, receive, send))
        return _Response(status_holder["code"], b"".join(chunks))

    def get(self, url: str, headers: Optional[Dict[str, str]] = None) -> _Response:
        return self.request("GET", url, headers=headers)

    def post(self, url: str, json: Optional[dict] = None, headers: Optional[Dict[str, str]] = None) -> _Response:
        return self.request("POST", url, json_body=json, headers=headers)

    def put(self, url: str, json: Optional[dict] = None, headers: Optional[Dict[str, str]] = None) -> _Response:
        return self.request("PUT", url, json_body=json, headers=headers)

    def delete(self, url: str, headers: Optional[Dict[str, str]] = None) -> _Response:
        return self.request("DELETE", url, headers=headers)


class TestKCGBackend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = ASGIClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        engine.dispose()
        try:
            _TMP_DIR.cleanup()
        except OSError:
            pass

    def _login(self, username: str, password: str) -> str:
        res = self.client.post("/api/login", json={"username": username, "password": password})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["token"]

    def test_01_health_and_public_products(self):
        r1 = self.client.get("/")
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.get("/api/health")
        self.assertEqual(r2.status_code, 200)
        r3 = self.client.get("/api/products")
        self.assertEqual(r3.status_code, 200)
        self.assertGreaterEqual(len(r3.json()["data"]), 3)

    def test_02_register_blocks_reserved_admin_and_hashes_password(self):
        bad = self.client.post(
            "/api/register",
            json={"username": "admin", "password": "password123"},
        )
        self.assertEqual(bad.status_code, 422)

        ok = self.client.post(
            "/api/register",
            json={
                "username": "buyer01",
                "password": "password123",
                "name": "買家一號",
                "phone": "0912345678",
                "email": "buyer01@example.com",
                "store_711": "鑫信義門市 123456",
            },
        )
        self.assertEqual(ok.status_code, 200, ok.text)

        db = SessionLocal()
        try:
            u = db.query(User).filter(User.username == "buyer01").first()
            self.assertIsNotNone(u)
            self.assertTrue(u.password.startswith("pbkdf2_sha256$"))
            self.assertEqual(u.role, "user")
        finally:
            db.close()

    def test_03_legacy_plaintext_user_auto_rehash_on_login(self):
        db = SessionLocal()
        try:
            db.add(
                User(
                    username="legacy_user",
                    password="OldPlainPassword",
                    name="舊會員",
                    role="user",
                )
            )
            db.commit()
        finally:
            db.close()

        token = self._login("legacy_user", "OldPlainPassword")
        self.assertTrue(len(token) > 20)

        db = SessionLocal()
        try:
            u = db.query(User).filter(User.username == "legacy_user").first()
            self.assertTrue(u.password.startswith("pbkdf2_sha256$"))
        finally:
            db.close()

    def test_04_auth_and_rbac_enforcement(self):
        self.assertEqual(self.client.get("/api/users").status_code, 401)
        self.assertEqual(self.client.get("/api/orders").status_code, 401)
        self.assertEqual(self.client.get("/api/my-orders").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/products",
                json={
                    "name": "X",
                    "price": 10,
                    "image": "x.jpg",
                    "category": "card",
                    "stock": 1,
                },
            ).status_code,
            401,
        )

        user_token = self._login("buyer01", "password123")
        headers = {"Authorization": f"Bearer {user_token}"}
        self.assertEqual(self.client.get("/api/users", headers=headers).status_code, 403)
        self.assertEqual(self.client.get("/api/orders", headers=headers).status_code, 403)
        self.assertEqual(
            self.client.put(
                "/api/users/legacy_user",
                headers=headers,
                json={"name": "hack", "phone": "0900000000", "store_711": "hack"},
            ).status_code,
            403,
        )

    def test_05_order_pricing_inventory_and_cancel_restoration(self):
        admin_token = self._login("admin", "AdminPass123!")
        admin_h = {"Authorization": f"Bearer {admin_token}"}
        user_token = self._login("buyer01", "password123")
        user_h = {"Authorization": f"Bearer {user_token}"}

        prod_res = self.client.post(
            "/api/products",
            headers=admin_h,
            json={
                "name": "SSR 藍眼白龍",
                "price": 1000,
                "image": "../assets/images/sample_product.jpg",
                "category": "card",
                "stock": 3,
                "description": "卡況 NM",
            },
        )
        self.assertEqual(prod_res.status_code, 200, prod_res.text)
        pid = prod_res.json()["data"]["id"]

        bad_order = self.client.post(
            "/api/orders",
            headers=user_h,
            json={
                "shipping_name": "買家一號",
                "shipping_phone": "0912345678",
                "shipping_store": "鑫信義門市 123456",
                "payment_method": "711_cash",
                "items": [{"id": pid, "quantity": 5}],
            },
        )
        self.assertEqual(bad_order.status_code, 400)

        good_order = self.client.post(
            "/api/orders",
            headers=user_h,
            json={
                "username": "admin",
                "total_amount": 1,
                "shipping_name": "買家一號",
                "shipping_phone": "0912345678",
                "shipping_store": "鑫信義門市 123456",
                "payment_method": "bank_transfer",
                "note": "後五碼12345",
                "items": [{"id": pid, "quantity": 2, "price": 1}],
            },
        )
        self.assertEqual(good_order.status_code, 200, good_order.text)
        order_data = good_order.json()
        self.assertEqual(order_data["total_amount"], 2000)
        order_num = order_data["order_number"]

        p_detail = self.client.get(f"/api/products/{pid}").json()["data"]
        self.assertEqual(p_detail["stock"], 1)

        my_orders = self.client.get("/api/my-orders", headers=user_h).json()["data"]
        self.assertTrue(any(o["order_number"] == order_num for o in my_orders))

        cancel_res = self.client.put(
            f"/api/orders/{order_num}/status",
            headers=admin_h,
            json={"status": "已取消"},
        )
        self.assertEqual(cancel_res.status_code, 200, cancel_res.text)
        p_detail_after = self.client.get(f"/api/products/{pid}").json()["data"]
        self.assertEqual(p_detail_after["stock"], 3)

        del_res = self.client.delete(f"/api/products/{pid}", headers=admin_h)
        self.assertEqual(del_res.status_code, 200, del_res.text)

    def test_06_forgot_and_reset_password(self):
        req = self.client.post(
            "/api/forgot-password",
            json={"username": "buyer01", "email": "buyer01@example.com"},
        )
        self.assertEqual(req.status_code, 200, req.text)
        code = req.json()["dev_code"]

        reset = self.client.post(
            "/api/reset-password",
            json={"username": "buyer01", "code": code, "new_password": "NewPassword456"},
        )
        self.assertEqual(reset.status_code, 200, reset.text)

        token = self._login("buyer01", "NewPassword456")
        self.assertTrue(len(token) > 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
