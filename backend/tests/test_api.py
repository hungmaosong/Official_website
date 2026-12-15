"""End-to-end API tests for KCG backend (isolated temp SQLite DB via ASGI)."""
import asyncio
import json
import os
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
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
for key in (
    "RENDER", "ADMIN_FORCE_SYNC", "REQUIRE_EMAIL_VERIFICATION", "BREVO_API_KEY",
    "MAIL_SENDER_EMAIL", "SELLER_NOTIFY_EMAIL", "DISCORD_WEBHOOK_URL", "SMTP_HOST",
    "SMTP_USER", "SMTP_PASS",
):
    os.environ[key] = ""  # Ignore local .env and guarantee no real delivery in tests.

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import app, ensure_schema_columns, lifespan, seed_database  # noqa: E402
from config.database import SessionLocal, engine  # noqa: E402
from models.email_verification import EmailVerification  # noqa: E402
from models.user import User  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from utils.security import hash_password  # noqa: E402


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

    def _create_buyer(self, username: str, verified: bool = False) -> dict:
        with SessionLocal() as db:
            db.add(User(username=username, password=hash_password("testpass"),
                        email=f"{username}@example.com", email_verified=verified))
            db.commit()
        return {"Authorization": "Bearer " + self._login(username, "testpass")}

    def test_01_health_and_public_products(self):
        r1 = self.client.get("/")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(self.client.request("HEAD", "/").status_code, 200)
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
        old = {"Authorization": "Bearer " + self._login("buyer01", "password123")}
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
        self.assertEqual(self.client.get("/api/me", headers=old).status_code, 401)
        replay = self.client.post(
            "/api/reset-password",
            json={"username": "buyer01", "code": code, "new_password": "different"},
        )
        self.assertEqual(replay.status_code, 400)

        token = self._login("buyer01", "NewPassword456")
        self.assertTrue(len(token) > 20)

    def test_07_seller_login_and_restock(self):
        admin = {"Authorization": "Bearer " + self._login("admin", "AdminPass123!")}
        self.assertEqual(self.client.get("/api/me", headers=admin).json()["data"]["role"], "admin")
        product = self.client.get("/api/products").json()["data"][0]
        product["stock"] += 6
        path = f"/api/products/{product['id']}"
        buyer = self._create_buyer("stock_buyer")
        self.assertEqual(self.client.put(path, json=product, headers=buyer).status_code, 403)
        self.assertEqual(self.client.put(path, json=product, headers=admin).status_code, 200)
        self.assertEqual(self.client.get(path).json()["data"]["stock"], product["stock"])

    @patch.dict(os.environ, {"ENVIRONMENT": "production"})
    def test_08_production_never_returns_codes_or_bypasses_verification(self):
        self._create_buyer("no_mail")
        settings = self.client.get("/api/config/public").json()
        self.assertTrue(settings["email_verification_enabled"])
        self.assertFalse(settings["email_available"])
        email = "new@example.com"
        self.assertEqual(self.client.post("/api/register", json={
            "username": "newbuyer", "password": "password", "email": email,
        }).status_code, 400)
        for url, body in [
            ("/api/send-register-code", {"email": email}),
            ("/api/forgot-password", {"username": "no_mail", "email": "no_mail@example.com"}),
        ]:
            result = self.client.post(url, json=body)
            self.assertEqual(result.status_code, 503)
            self.assertNotIn("dev_code", result.json())

    @patch.dict(os.environ, {"BREVO_API_KEY": "test-key", "MAIL_SENDER_EMAIL": "shop@example.com",
                             "ENVIRONMENT": "production"})
    @patch("utils.mailer.urllib.request.urlopen")
    def test_09_brevo_registration_delivery_retry_and_one_time_code(self, post):
        address = {"email": "BuyerTest@Example.com"}
        post.side_effect = TimeoutError()
        self.assertEqual(self.client.post("/api/send-register-code", json=address).status_code, 502)
        post.side_effect = None
        post.return_value.__enter__.return_value.status = 201
        sent = self.client.post("/api/send-register-code", json=address)
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertNotIn("dev_code", sent.json())
        request = post.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.brevo.com/v3/smtp/email")
        message = json.loads(request.data)
        self.assertEqual(message["to"], [{"email": "buyertest@example.com"}])
        code = re.search(r"[0-9]{6}", message["textContent"])[0]
        self.assertEqual(self.client.post("/api/send-register-code", json=address).status_code, 429)
        self.assertEqual(post.call_count, 2)
        body = {**address, "username": "buyerTest", "password": "password"}
        self.assertEqual(self.client.post("/api/register", json={**body, "email_code": "000000"}).status_code, 400)
        registered = self.client.post("/api/register", json={**body, "email_code": code})
        self.assertEqual(registered.status_code, 200, registered.text)
        with SessionLocal() as db:
            self.assertTrue(db.query(User).filter_by(username="buyerTest").one().email_verified)
            self.assertTrue(db.query(EmailVerification).filter_by(email="buyertest@example.com").one().used)
        self.assertEqual(self.client.post("/api/register", json={
            **body, "username": "duplicate", "email_code": code,
        }).status_code, 400)

    @patch.dict(os.environ, {"REQUIRE_EMAIL_VERIFICATION": "true"})
    def test_10_wrong_attempts_expiry_and_email_binding(self):
        for label in ("expired", "locked"):
            email = label + "@example.com"
            code = self.client.post("/api/send-register-code", json={"email": email}).json()["dev_code"]
            body = {"email": email, "username": label, "password": "goodpassword", "email_code": code}
            self.assertEqual(self.client.post("/api/register", json={
                **body, "email": "other@example.com"
            }).status_code, 400)
            if label == "expired":
                with SessionLocal() as db:
                    db.query(EmailVerification).filter_by(email=email).update({"expires_at": 1})
                    db.commit()
            else:
                for _ in range(5):
                    bad = self.client.post("/api/register", json={**body, "email_code": "000000"})
                    self.assertEqual(bad.status_code, 400)
            self.assertEqual(self.client.post("/api/register", json=body).status_code, 400)

    def test_11_legacy_member_verifies_existing_email(self):
        address = "prior@example.com"
        self.client.post("/api/register", json={
            "username": "prior", "password": "password", "email": address,
        })
        headers = {"Authorization": "Bearer " + self._login("prior", "password")}
        self.assertFalse(self.client.get("/api/me", headers).json()["data"]["email_verified"])
        self.assertEqual(self.client.post("/api/me/email-code").status_code, 401)
        code = self.client.post("/api/me/email-code", headers=headers).json()["dev_code"]
        self.assertEqual(self.client.post("/api/me/verify-email", json={"code": code}, headers=headers).status_code, 200)
        self.assertTrue(self.client.get("/api/me", headers).json()["data"]["email_verified"])
        self.assertEqual(self.client.post("/api/me/verify-email", json={"code": code}, headers=headers).status_code, 400)

    @patch.dict(os.environ, {"SELLER_NOTIFY_EMAIL": "seller@example.com"})
    @patch("app.notify_discord_safe")
    @patch("app.send_email_safe")
    def test_12_order_notifications_and_status_changes(self, mail, discord):
        headers = self._create_buyer("verified", verified=True)
        admin = {"Authorization": "Bearer " + self._login("admin", "AdminPass123!")}
        item = self.client.get("/api/products").json()["data"][0]
        order = {
            "shipping_name": "測試", "shipping_phone": "0912345678",
            "shipping_store": "測試門市", "note": "private note",
            "items": [{"id": item["id"], "quantity": 999}],
        }
        self.assertEqual(self.client.post("/api/orders", json=order, headers=headers).status_code, 400)
        mail.assert_not_called()
        discord.assert_not_called()
        order["items"][0]["quantity"] = 1
        result = self.client.post("/api/orders", json=order, headers=headers)
        self.assertEqual(result.status_code, 200)
        number = result.json()["order_number"]
        self.assertEqual([call.args[0] for call in mail.call_args_list], ["verified@example.com", "seller@example.com"])
        self.assertIn(number, mail.call_args.args[1])
        self.assertIn(item["name"], mail.call_args.args[2])
        discord.assert_called_once()
        self.assertNotIn("0912345678", discord.call_args.args[0])
        self.assertNotIn("private note", discord.call_args.args[0])
        for state in ["已出貨", "已出貨"]:
            changed = self.client.put(f"/api/orders/{number}/status", json={"status": state}, headers=admin)
            self.assertEqual(changed.status_code, 200)
        self.assertEqual(mail.call_count, 3)
        self.assertEqual(mail.call_args.args[0], "verified@example.com")
        self.assertIn("已出貨", mail.call_args.args[1])

    @patch.dict(os.environ, {"ADMIN_FORCE_SYNC": "true", "ADMIN_BOOTSTRAP_PASSWORD": "admin-new-passphrase"})
    def test_13_recovery_only_resets_matching_admin_and_revokes_sessions(self):
        buyer = self._create_buyer("not_seller")
        admin = {"Authorization": "Bearer " + self._login("admin", "AdminPass123!")}
        with patch.dict(os.environ, {"ADMIN_BOOTSTRAP_USERNAME": "not_seller"}):
            seed_database()
        self.assertEqual(self.client.get("/api/users", headers=admin).status_code, 200)
        self.assertEqual(self.client.get("/api/users", headers=buyer).status_code, 403)
        seed_database()
        self.assertEqual(self.client.get("/api/users", headers=admin).status_code, 401)
        self._login("admin", "admin-new-passphrase")
        with patch.dict(os.environ, {"ADMIN_BOOTSTRAP_PASSWORD": "AdminPass123!"}):
            seed_database()

    def test_14_schema_upgrade_keeps_old_members_unverified_and_is_repeatable(self):
        legacy = create_engine("sqlite://")
        self.addCleanup(legacy.dispose)
        with legacy.begin() as db:
            db.exec_driver_sql("CREATE TABLE users (username TEXT, email TEXT)")
            db.exec_driver_sql("INSERT INTO users VALUES ('old', 'old@example.com')")
            db.exec_driver_sql("CREATE TABLE password_resets (id INTEGER)")
        with patch("app.engine", legacy):
            ensure_schema_columns()
            ensure_schema_columns()
        with legacy.begin() as db:
            row = db.exec_driver_sql("SELECT username, email_verified, session_version FROM users").one()
            self.assertEqual(tuple(row), ("old", 0, 0))
            db.exec_driver_sql("SELECT attempts FROM password_resets")

    @patch.dict(os.environ, {"BREVO_API_KEY": "fake", "MAIL_SENDER_EMAIL": "sender@example.com",
                             "SELLER_NOTIFY_EMAIL": "seller@example.com"})
    @patch("utils.mailer.urllib.request.urlopen", side_effect=TimeoutError())
    def test_15_mail_failure_preserves_order_with_no_unverified_buyer_mail(self, post):
        buyer = self._create_buyer("unverified")
        item = self.client.get("/api/products").json()["data"][0]
        response = self.client.post("/api/orders", json={
            "shipping_name": "本機測試", "shipping_phone": "0900000000", "shipping_store": "測試門市",
            "items": [{"id": item["id"], "quantity": 1}],
        }, headers=buyer)
        self.assertEqual(response.status_code, 200)
        post.assert_called_once()
        self.assertEqual(json.loads(post.call_args.args[0].data)["to"], [{"email": "seller@example.com"}])
        orders = self.client.get("/api/my-orders", headers=buyer).json()["data"]
        self.assertEqual(orders[0]["order_number"], response.json()["order_number"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
