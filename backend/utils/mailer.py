"""0-cost email (Brevo HTTPS API / SMTP) and Discord webhook notification helpers."""
import json
import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Optional
import urllib.error
import urllib.request


def is_email_configured() -> bool:
    """Return True if either Brevo HTTPS API or SMTP credentials are configured."""
    brevo_key = os.getenv("BREVO_API_KEY", "").strip()
    sender_email = os.getenv("MAIL_SENDER_EMAIL", "").strip()
    if brevo_key and sender_email:
        return True

    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    return bool(smtp_host and smtp_user and smtp_pass)


def send_email(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: Optional[str] = None,
) -> bool:
    """Send transactional email via Brevo HTTPS API (Render-safe) or SMTP fallback."""
    to_email = (to_email or "").strip()
    if not to_email or "@" not in to_email:
        return False

    brevo_key = os.getenv("BREVO_API_KEY", "").strip()
    sender_email = os.getenv("MAIL_SENDER_EMAIL", "").strip()
    sender_name = os.getenv("MAIL_SENDER_NAME", "KCG 君王卡牌研究室").strip()

    if brevo_key and sender_email:
        payload = {
            "sender": {"name": sender_name, "email": sender_email},
            "to": [{"email": to_email}],
            "subject": subject,
            "textContent": text_body,
        }
        if html_body:
            payload["htmlContent"] = html_body

        req = urllib.request.Request(
            "https://api.brevo.com/v3/smtp/email",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "accept": "application/json",
                "content-type": "application/json",
                "api-key": brevo_key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return 200 <= resp.status < 300
        except urllib.error.HTTPError as exc:
            print(f"Brevo 寄信失敗 (HTTP {exc.code})")
            raise RuntimeError(f"Brevo API error {exc.code}") from exc

    # SMTP fallback (for local dev or paid hosting; Render Free blocks SMTP ports)
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    if not (smtp_host and smtp_user and smtp_pass):
        return False

    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_from = os.getenv("SMTP_FROM", "").strip() or smtp_user

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_from
    msg["To"] = to_email
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
        server.starttls(context=ssl.create_default_context())
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
    return True


def send_email_safe(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: Optional[str] = None,
) -> bool:
    """Best-effort email sender for background tasks (never raises)."""
    try:
        return send_email(to_email, subject, text_body, html_body)
    except Exception as exc:
        print(f"背景寄信失敗 ({type(exc).__name__})")
        return False


def notify_discord_safe(content: str) -> bool:
    """Best-effort Discord webhook notification for seller alerts."""
    webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook_url:
        return False

    try:
        req = urllib.request.Request(
            webhook_url,
            data=json.dumps({"content": content, "allowed_mentions": {"parse": []}}).encode("utf-8"),
            headers={
                "content-type": "application/json",
                "user-agent": "KCG-Store-Notifier/1.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            return 200 <= resp.status < 300
    except Exception as exc:
        print(f"Discord 通知失敗 ({type(exc).__name__})")
        return False
