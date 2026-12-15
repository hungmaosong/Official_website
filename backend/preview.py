"""Local, disposable storefront for testing registration without email delivery."""
import os
from pathlib import Path
import secrets
import tempfile

import uvicorn
from fastapi.staticfiles import StaticFiles


def main():
    with tempfile.TemporaryDirectory(prefix="kcg-preview-") as folder:
        # Set every integration before importing app/config so .env cannot target live data.
        os.environ.update(
            DATABASE_URL="sqlite:///" + (Path(folder) / "preview.db").as_posix(),
            JWT_SECRET=secrets.token_hex(32),
            ALLOWED_ORIGINS="http://127.0.0.1:8000",
            ENVIRONMENT="development", RENDER="",
            REQUIRE_EMAIL_VERIFICATION="true", DEV_RETURN_RESET_CODE="true",
            ADMIN_BOOTSTRAP_USERNAME="preview_seller",
            ADMIN_BOOTSTRAP_PASSWORD=secrets.token_urlsafe(16), ADMIN_FORCE_SYNC="",
            MAIL_SENDER_EMAIL="", BREVO_API_KEY="", SMTP_HOST="", SMTP_USER="", SMTP_PASS="",
            SELLER_NOTIFY_EMAIL="", DISCORD_WEBHOOK_URL="",
        )
        from app import app
        from config.database import engine

        frontend = Path(__file__).resolve().parents[1] / "frontend"
        app.mount("/", StaticFiles(directory=frontend, html=True), name="preview")
        print("本機測試站，請使用假資料。驗證碼會顯示在表單，不會寄出郵件。")
        print("註冊測試 http://127.0.0.1:8000/pages/register.html")
        print("戰情室測試 http://127.0.0.1:8000/pages/admin.html")
        print("臨時帳號 preview_seller   臨時密碼", os.environ["ADMIN_BOOTSTRAP_PASSWORD"])
        print("按 Ctrl+C 結束，臨時帳號及測試訂單會一併清除。")
        try:
            uvicorn.run(app, host="127.0.0.1", port=8000)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
