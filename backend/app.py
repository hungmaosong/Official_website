"""KCG 君王卡牌研究室 - FastAPI Backend Application."""
from contextlib import asynccontextmanager
import os
import re
import secrets
import time
from typing import Dict, List, Literal, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from config.database import Base, SessionLocal, engine, get_db
from models.dashboard import DashboardSettings
from models.email_verification import EmailVerification
from models.order import Order, OrderItem
from models.password_reset import PasswordReset
from models.product import Product
from models.user import User
from utils.stores import StoreChoice, router as store_router, validate_store
from utils.mailer import (
    is_email_configured,
    notify_discord_safe,
    send_email,
    send_email_safe,
)
from utils.security import (
    create_access_token,
    get_current_user,
    hash_password,
    hash_reset_code,
    require_admin,
    verify_password,
)

VALID_ORDER_STATUSES = ("準備出貨", "已出貨", "已完成", "已取消")
VALID_PAYMENT_METHODS = {
    "711_cash": "7-11 門市取貨付款",
    "bank_transfer": "銀行 ATM 轉帳 / 匯款",
    "atm": "銀行 ATM 轉帳 / 匯款",
    "credit_card": "線上刷卡（待確認）",
}

INITIAL_DATA = [
    {
        "name": "景品模型 A",
        "price": 500,
        "image": "../assets/images/sample_product.jpg",
        "category": "figure",
        "stock": 10,
        "gallery": [],
        "description": "全新未拆日版景品，八角刺人。",
    },
    {
        "name": "稀有卡片 B",
        "price": 1200,
        "image": "../assets/images/sample_product.jpg",
        "category": "card",
        "stock": 2,
        "gallery": [],
        "description": "卡況 NM（無明顯白邊刮痕），附保護卡套出貨。",
    },
    {
        "name": "樂園 T-shirt",
        "price": 890,
        "image": "../assets/images/sample_product.jpg",
        "category": "clothes",
        "stock": 15,
        "gallery": [],
        "description": "100% 純棉重磅質感，頻道限定紀念款。",
    },
]


def ensure_schema_columns() -> None:
    """Safely add newly introduced columns to existing tables (SQLite & PostgreSQL)."""
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    migrations = {
        "products": {
            "description": "TEXT DEFAULT ''",
        },
        "users": {
            "email_verified": "BOOLEAN NOT NULL DEFAULT FALSE",
            "session_version": "INTEGER NOT NULL DEFAULT 0",
            "store_711_choice": "JSON",
        },
        "email_verifications": {
            "attempts": "INTEGER NOT NULL DEFAULT 0",
        },
        "password_resets": {
            "attempts": "INTEGER NOT NULL DEFAULT 0",
        },
        "orders": {
            "payment_method": "VARCHAR DEFAULT '711_cash'",
            "payment_status": "VARCHAR DEFAULT '待付款'",
            "note": "TEXT DEFAULT ''",
        },
    }

    with engine.begin() as conn:
        for table, columns in migrations.items():
            if table not in table_names:
                continue
            existing = {col["name"] for col in inspector.get_columns(table)}
            for col_name, col_def in columns.items():
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))


def _change_password(db: Session, user: User, password: str) -> None:
    user.password = hash_password(password)
    user.session_version += 1
    db.query(PasswordReset).filter_by(username=user.username, used=False).update(
        {PasswordReset.used: True}, synchronize_session=False
    )


def seed_database() -> None:
    """Seed initial products and optional bootstrap admin account."""
    db = SessionLocal()
    try:
        if db.get(DashboardSettings, 1) is None:
            db.add(DashboardSettings(id=1))
            db.commit()

        if db.query(Product).count() == 0:
            print("📦 偵測到空商品庫，正在寫入初始商品...")
            for item in INITIAL_DATA:
                db.add(Product(**item))
            db.commit()

        has_admin = db.query(User).filter(User.role == "admin").first() is not None
        admin_username = os.getenv("ADMIN_BOOTSTRAP_USERNAME", "admin").strip()
        admin_password = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "")
        force_sync = os.getenv("ADMIN_FORCE_SYNC", "").lower() == "true"

        if not admin_password or (has_admin and not force_sync):
            return
        if (
            not admin_username or len(admin_password.strip()) < 12 or len(admin_password) > 128
            or admin_password == "replace-with-strong-password"
        ):
            print("略過管理員設定，請確認帳號與 12 至 128 字元的自訂密碼。")
            return
        if has_admin:
            existing_user = db.query(User).filter(User.username == admin_username).first()
            if not existing_user or existing_user.role != "admin":
                print("找不到同名管理員，已取消密碼同步。")
                return
            if verify_password(admin_password, existing_user.password)[0]:
                return
            _change_password(db, existing_user, admin_password)
        else:
            if db.query(User).filter_by(username=admin_username).first():
                print("此帳號已被使用，請指定其他管理員帳號。")
                return
            db.add(User(
                username=admin_username,
                password=hash_password(admin_password),
                name="KCG 指揮官",
                role="admin",
            ))
        db.commit()
        print("已設定管理員帳號。請關閉 ADMIN_FORCE_SYNC 並移除初始化密碼。")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns()
    seed_database()
    yield


app = FastAPI(title="KCG 總部 API 伺服器", version="2.0.0", lifespan=lifespan)
app.include_router(store_router)

raw_origins = os.getenv(
    "ALLOWED_ORIGINS",
    "https://hungmaosong.github.io,http://localhost:5500,http://127.0.0.1:5500,http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000,http://127.0.0.1:3000",
)
allowed_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# ==========================================
# Pydantic Schemas
# ==========================================
class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    price: int = Field(ge=0)
    image: str = Field(min_length=1)
    category: str = Field(min_length=1, max_length=40)
    stock: int = Field(ge=0)
    gallery: Optional[List[str]] = Field(default_factory=list)
    description: Optional[str] = Field(default="", max_length=2000)

    @field_validator("name", "category", "image")
    @classmethod
    def strip_required(cls, v: str) -> str:
        val = v.strip()
        if not val:
            raise ValueError("欄位不可為空白")
        return val


class UserRegister(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    name: Optional[str] = Field(default="", max_length=60)
    phone: Optional[str] = Field(default="", max_length=20)
    email: Optional[str] = Field(default="", max_length=120)
    email_code: Optional[str] = Field(default="", max_length=12)
    store_711: Optional[StoreChoice] = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        val = v.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{3,32}", val):
            raise ValueError("帳號僅能包含英數字、底線 (_) 或減號 (-)，長度 3~32 碼")
        reserved = os.getenv("ADMIN_BOOTSTRAP_USERNAME", "admin").strip().lower()
        if val.lower() in {"admin", "root", "system", "administrator", reserved}:
            raise ValueError("此帳號代號為系統保留字，無法註冊")
        return val


class SendRegisterCodeRequest(BaseModel):
    email: str = Field(min_length=3, max_length=120)


class MemberVerification(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


class UserLogin(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class UserUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=8, max_length=20)
    password: Optional[str] = Field(default="", max_length=128)
    store_711: StoreChoice

    @field_validator("password")
    @classmethod
    def validate_optional_password(cls, v: Optional[str]) -> str:
        val = v or ""
        if val and len(val) < 6:
            raise ValueError("新密碼長度至少需 6 碼")
        return val


class ForgotPasswordRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    email: str = Field(min_length=3, max_length=120)


class ResetPasswordRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    code: str = Field(min_length=6, max_length=12)
    new_password: str = Field(min_length=6, max_length=128)


class CartItem(BaseModel):
    id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=999)
    name: Optional[str] = None
    price: Optional[int] = None


class OrderCreate(BaseModel):
    shipping_name: str = Field(min_length=1, max_length=60)
    shipping_phone: str = Field(min_length=8, max_length=20)
    shipping_store: StoreChoice
    payment_method: Optional[str] = Field(default="711_cash")
    note: Optional[str] = Field(default="", max_length=500)
    items: List[CartItem] = Field(min_length=1)
    # Ignored server-side, kept optional for older client payloads
    username: Optional[str] = None
    total_amount: Optional[int] = None


class OrderStatusUpdate(BaseModel):
    status: str
    payment_status: Optional[str] = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v not in VALID_ORDER_STATUSES:
            raise ValueError(f"無效的訂單狀態，僅允許：{', '.join(VALID_ORDER_STATUSES)}")
        return v


def _serialize_product(p: Product) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "price": p.price,
        "image": p.image,
        "category": p.category,
        "stock": p.stock,
        "gallery": p.gallery or [],
        "description": p.description or "",
    }


def _serialize_order(o: Order) -> dict:
    return {
        "order_number": o.order_number,
        "username": o.username,
        "shipping_name": o.shipping_name,
        "shipping_phone": o.shipping_phone,
        "shipping_store": o.shipping_store,
        "payment_method": o.payment_method or "711_cash",
        "payment_method_label": VALID_PAYMENT_METHODS.get(
            o.payment_method or "711_cash", o.payment_method or "7-11 門市取貨付款"
        ),
        "payment_status": o.payment_status or "待付款",
        "note": o.note or "",
        "total_amount": o.total_amount,
        "status": o.status,
        "created_at": o.created_at.strftime("%Y-%m-%d %H:%M:%S") if o.created_at else "未知",
        "items": [
            {
                "product_id": i.product_id,
                "product_name": i.product_name,
                "quantity": i.quantity,
                "price": i.price,
            }
            for i in o.items
        ],
    }


def _production() -> bool:
    return os.getenv("ENVIRONMENT", "").lower() == "production" or bool(os.getenv("RENDER"))


def _is_verification_required() -> bool:
    return (
        _production() or is_email_configured()
        or os.getenv("REQUIRE_EMAIL_VERIFICATION", "").lower() == "true"
    )


def _dev_codes_enabled() -> bool:
    return (
        not _production()
        and os.getenv("ENVIRONMENT", "").lower() == "development"
        and os.getenv("DEV_RETURN_RESET_CODE", "").lower() == "true"
    )


def _email_address(value: str) -> str:
    email = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", email):
        raise HTTPException(status_code=400, detail="請輸入有效的電子信箱")
    return email


CODE_TTL = 600
RESEND_INTERVAL = 60
MAX_ATTEMPTS = 5


def _codes(db, email, reset_username):
    if reset_username:
        return db.query(PasswordReset).filter_by(username=reset_username)
    return db.query(EmailVerification).filter_by(email=email)


def _send_code(db: Session, email: str, reset_username: str = "") -> dict:
    configured = is_email_configured()
    dev_code = _dev_codes_enabled() and not configured
    if not dev_code and not configured:
        raise HTTPException(status_code=503, detail="信箱服務尚未啟用，請聯絡管理員。")

    # Serialise simultaneous requests for the same recipient on PostgreSQL.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": email})
    now = int(time.time())
    codes = _codes(db, email, reset_username)
    model = PasswordReset if reset_username else EmailVerification
    if codes.filter(model.expires_at > now + CODE_TTL - RESEND_INTERVAL).first():
        raise HTTPException(status_code=429, detail="請在上次寄送 60 秒後再試。")

    code = f"{secrets.randbelow(900000) + 100000}"
    purpose = "密碼重設" if reset_username else "電子信箱驗證"
    record = PasswordReset(username=reset_username) if reset_username else EmailVerification(email=email)
    record.expires_at = now + CODE_TTL
    record.code_hash = hash_reset_code(f"{reset_username}:{email}:{code}")
    codes.delete(synchronize_session=False)
    db.add(record)
    db.flush()

    result = {"status": "success", "message": "驗證碼已寄出，請於 10 分鐘內輸入。"}
    if dev_code:
        result["dev_code"] = code
    else:
        try:
            sent = send_email(
                email, f"【KCG 君王卡牌研究室】{purpose}碼",
                f"您的{purpose}碼為 {code}，10 分鐘內有效。\n"
                "請勿將驗證碼提供給任何人。若非本人操作，請忽略這封信。",
            )
        except Exception as exc:
            print(f"驗證信寄送失敗 ({type(exc).__name__})")
            sent = False
        if not sent:
            db.rollback()
            raise HTTPException(status_code=502, detail="暫時無法寄出驗證信，請稍後重試。")
    db.commit()
    return result


def _consume_code(db: Session, email: str, code: str, reset_username: str = "") -> None:
    """Claim the code in the same transaction as the protected change."""
    model = PasswordReset if reset_username else EmailVerification
    pending = _codes(db, email, reset_username).filter(
        model.used.is_(False), model.expires_at > int(time.time()), model.attempts < MAX_ATTEMPTS
    )
    digest = hash_reset_code(f"{reset_username}:{email}:{code.strip()}")
    if pending.filter(model.code_hash == digest).update({model.used: True}, synchronize_session=False) != 1:
        pending.update({model.attempts: model.attempts + 1}, synchronize_session=False)
        db.commit()
        raise HTTPException(status_code=400, detail="驗證碼錯誤或已失效，請確認後再試或重新取得。")


def _notify_new_order(
    buyer_email: str,
    order_number: str,
    username: str,
    shipping_name: str,
    shipping_phone: str,
    shipping_store: str,
    payment_label: str,
    total_amount: int,
    items_summary: List[str],
    note: str,
) -> None:
    items_text = "\n".join(f"  - {line}" for line in items_summary)
    if buyer_email:
        buyer_subject = f"【KCG 君王卡牌研究室】訂單成立通知 ({order_number})"
        buyer_body = (
            f"您好 {shipping_name}（@{username}）：\n\n"
            f"感謝您的訂購！我們已收到您的訂單：\n"
            f"訂單編號：{order_number}\n"
            f"訂購品項：\n{items_text}\n"
            f"訂單總金額：NT${total_amount}\n"
            f"付款方式：{payment_label}\n"
            f"取貨門市：{shipping_store}\n"
            + (f"訂單備註：{note}\n" if note else "")
            + "\n商品進入出貨排程後，您可至網站「我的訂單」查詢進度。\n\nKCG 君王卡牌研究室"
        )
        send_email_safe(buyer_email, buyer_subject, buyer_body)

    seller_email = os.getenv("SELLER_NOTIFY_EMAIL", "").strip()
    if seller_email:
        seller_subject = f"【KCG 新訂單通知】{order_number} / NT${total_amount}"
        seller_body = (
            f"收到新訂單！請至後台確認出貨：\n\n"
            f"訂單編號：{order_number}\n"
            f"買家帳號：@{username}\n"
            f"收件人：{shipping_name}（{shipping_phone}）\n"
            f"7-11 門市：{shipping_store}\n"
            f"付款方式：{payment_label}\n"
            f"訂購品項：\n{items_text}\n"
            f"總金額：NT${total_amount}\n"
            + (f"備註：{note}\n" if note else "")
        )
        send_email_safe(seller_email, seller_subject, seller_body)

    # Keep buyer contact details and free-form input out of shared channels.
    notify_discord_safe(f"🛒 新訂單 {order_number}｜{payment_label}｜NT${total_amount}，請至後台確認。")


def _notify_order_status(
    buyer_email: str,
    order_number: str,
    shipping_name: str,
    shipping_store: str,
    new_status: str,
    total_amount: int,
) -> None:
    if not buyer_email:
        return
    subject = f"【KCG 君王卡牌研究室】訂單狀態更新：{new_status} ({order_number})"
    body = (
        f"您好 {shipping_name}：\n\n"
        f"您的訂單 {order_number}（總金額 NT${total_amount}）狀態已更新為：【{new_status}】\n"
        f"取貨門市：{shipping_store}\n\n"
        f"可隨時登入官網「我的訂單」查看最新詳情。\n\n"
        f"KCG 君王卡牌研究室"
    )
    send_email_safe(buyer_email, subject, body)


# ==========================================
# Health & System Routes
# ==========================================
@app.head("/", include_in_schema=False)
def monitor():
    """UptimeRobot checks the API process without waking the database."""
    return Response(status_code=200)


@app.get("/")
def root():
    return {"status": "online", "message": "KCG 伺服器已上線 (System Online) ! 🚀"}


@app.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


@app.get("/api/config/public")
def get_public_config():
    return {
        "status": "success",
        "email_verification_enabled": _is_verification_required(),
        "email_available": is_email_configured() or _dev_codes_enabled(),
    }


# ==========================================
# Products API
# ==========================================
@app.get("/api/products")
def get_products(
    category: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Product)
    if category and category != "all":
        query = query.filter(Product.category == category)
    if search:
        query = query.filter(Product.name.ilike(f"%{search.strip()}%"))
    products = query.order_by(Product.id.asc()).all()
    return {"status": "success", "data": [_serialize_product(p) for p in products]}


@app.get("/api/products/{product_id}")
def get_product_detail(product_id: int, db: Session = Depends(get_db)):
    db_product = db.query(Product).filter(Product.id == product_id).first()
    if not db_product:
        raise HTTPException(status_code=404, detail="找不到該商品")
    return {"status": "success", "data": _serialize_product(db_product)}


@app.post("/api/products")
def create_product(
    product: ProductCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    db_product = Product(**product.model_dump())
    db.add(db_product)
    db.commit()
    db.refresh(db_product)
    return {"status": "success", "data": _serialize_product(db_product)}


@app.put("/api/products/{product_id}")
def update_product(
    product_id: int,
    product: ProductCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    db_product = db.query(Product).filter(Product.id == product_id).first()
    if not db_product:
        raise HTTPException(status_code=404, detail="找不到該商品")

    for key, value in product.model_dump().items():
        setattr(db_product, key, value)

    db.commit()
    db.refresh(db_product)
    return {"status": "success", "data": _serialize_product(db_product)}


@app.delete("/api/products/{product_id}")
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    db_product = db.query(Product).filter(Product.id == product_id).first()
    if not db_product:
        raise HTTPException(status_code=404, detail="找不到該商品")

    # Preserve historical order items when deleting a product
    db.query(OrderItem).filter(OrderItem.product_id == product_id).update(
        {OrderItem.product_id: None}, synchronize_session=False
    )
    db.delete(db_product)
    db.commit()
    return {"status": "success", "message": "商品已成功刪除"}


# ==========================================
# Users & Auth API
# ==========================================
def _ensure_unused_email(db: Session, email: str) -> None:
    if db.query(User.id).filter(func.lower(func.trim(User.email)) == email).first():
        raise HTTPException(status_code=400, detail="這個電子信箱已註冊，請直接登入或使用忘記密碼。")


@app.post("/api/send-register-code")
def send_register_code(payload: SendRegisterCodeRequest, db: Session = Depends(get_db)):
    email = _email_address(payload.email)
    _ensure_unused_email(db, email)
    return _send_code(db, email)


@app.post("/api/register")
def register_user(user: UserRegister, db: Session = Depends(get_db)):
    if db.query(User.id).filter(User.username == user.username).first():
        raise HTTPException(status_code=400, detail="這個代號已經被其他使用者使用了！")

    clean_email = (user.email or "").strip()
    if clean_email:
        clean_email = _email_address(clean_email)
        _ensure_unused_email(db, clean_email)

    verify = _is_verification_required() or bool(user.email_code)
    if verify and (not clean_email or not (user.email_code or "").strip()):
        raise HTTPException(status_code=400, detail="請先取得驗證碼並完成信箱驗證")
    store_label = validate_store(user.store_711) if user.store_711 else ""
    if verify:
        _consume_code(db, clean_email, user.email_code)

    db_user = User(
        username=user.username,
        password=hash_password(user.password),
        name=(user.name or "").strip(),
        phone=(user.phone or "").strip(),
        email=clean_email,
        email_verified=verify,
        store_711=store_label,
        store_711_choice=user.store_711.model_dump() if user.store_711 else None,
        role="user",
    )
    db.add(db_user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="帳號已被使用，請改用其他帳號。")
    return {"status": "success", "message": "註冊成功，歡迎加入 KCG！"}


@app.post("/api/login")
def login_user(user: UserLogin, db: Session = Depends(get_db)):
    username = user.username.strip()
    db_user = db.query(User).filter(User.username == username).first()

    if not db_user:
        raise HTTPException(status_code=401, detail="帳號或密碼錯誤，拒絕存取！")

    is_valid, needs_rehash = verify_password(user.password, db_user.password)
    if not is_valid:
        raise HTTPException(status_code=401, detail="帳號或密碼錯誤，拒絕存取！")

    if needs_rehash:
        db_user.password = hash_password(user.password)
        db.commit()

    token = create_access_token(username=db_user.username, role=db_user.role, version=db_user.session_version)
    return {
        "status": "success",
        "message": "登入成功",
        "token": token,
        "data": {
            "id": db_user.id,
            "username": db_user.username,
            "role": db_user.role,
            "name": db_user.name,
            "phone": db_user.phone,
            "email": db_user.email,
            "email_verified": db_user.email_verified,
            "store_711": db_user.store_711,
            "store_711_choice": db_user.store_711_choice,
        },
    }


@app.get("/api/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "status": "success",
        "data": {
            "id": current_user.id,
            "username": current_user.username,
            "role": current_user.role,
            "name": current_user.name,
            "phone": current_user.phone,
            "email": current_user.email,
            "email_verified": current_user.email_verified,
            "store_711": current_user.store_711,
            "store_711_choice": current_user.store_711_choice,
        },
    }


@app.post("/api/me/email-code")
def send_member_code(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.email_verified:
        raise HTTPException(status_code=400, detail="信箱已驗證。")
    return _send_code(db, _email_address(user.email or ""))


@app.post("/api/me/verify-email")
def verify_member_email(
    payload: MemberVerification, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    _consume_code(db, _email_address(user.email or ""), payload.code)
    user.email_verified = True
    db.commit()
    return {"status": "success", "message": "信箱驗證完成，您將收到訂單通知。"}


@app.post("/api/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    username = payload.username.strip()
    email = _email_address(payload.email)
    db_user = db.query(User).filter(User.username == username).first()

    if not db_user or (db_user.email or "").strip().lower() != email:
        raise HTTPException(status_code=404, detail="找不到符合的帳號與電子信箱")
    return _send_code(db, email, username)


@app.post("/api/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    username = payload.username.strip()
    db_user = db.query(User).filter(User.username == username).first()
    if not db_user or not db_user.email:
        raise HTTPException(status_code=400, detail="驗證碼錯誤或已失效，請重新申請")
    _consume_code(db, _email_address(db_user.email), payload.code, username)
    _change_password(db, db_user, payload.new_password)
    db_user.email_verified = True
    db.commit()
    return {"status": "success", "message": "密碼已成功重設，請使用新密碼登入"}


@app.get("/api/users")
def get_all_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    users = db.query(User).order_by(User.id.asc()).all()
    safe_users = [
        {
            "id": u.id,
            "username": u.username,
            "name": u.name,
            "phone": u.phone,
            "email": u.email,
            "email_verified": u.email_verified,
            "store_711": u.store_711,
            "role": u.role,
            "created_at": u.created_at.strftime("%Y-%m-%d %H:%M:%S") if u.created_at else "未知",
        }
        for u in users
    ]
    return {"status": "success", "data": safe_users}


@app.put("/api/users/{username}")
def update_user_profile(
    username: str,
    user_update: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.username != username and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="無權修改其他會員的個人資料")

    db_user = db.query(User).filter(User.username == username).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="找不到該會員資料")

    db_user.name = user_update.name.strip()
    db_user.phone = user_update.phone.strip()
    db_user.store_711 = validate_store(user_update.store_711)
    db_user.store_711_choice = user_update.store_711.model_dump()

    if user_update.password:
        _change_password(db, db_user, user_update.password)

    db.commit()
    db.refresh(db_user)

    return {
        "status": "success",
        "message": "個人資料更新成功",
        "data": {
            "username": db_user.username,
            "name": db_user.name,
            "phone": db_user.phone,
            "store_711": db_user.store_711,
            "store_711_choice": db_user.store_711_choice,
        },
    }


# ==========================================
# Seller dashboard
# ==========================================
class DashboardChange(BaseModel):
    action: Literal["reset_revenue", "restore_revenue", "set_threshold"]
    threshold: Optional[int] = Field(default=None, ge=0, le=99999)
    last_order_id: Optional[int] = Field(default=None, ge=0)


def _dashboard(db: Session) -> dict:
    settings = db.get(DashboardSettings, 1)
    # The displayed total and the last order used to confirm a reset must
    # reflect the same set of orders, even if a new checkout is in progress.
    total, last_order_id, pending, low_stock, users = db.query(
        func.sum(Order.total_amount).filter(
            Order.status != "已取消", Order.id > settings.revenue_after_id
        ),
        func.max(Order.id),
        func.count(Order.id).filter(Order.status == "準備出貨"),
        db.query(func.count(Product.id)).filter(
            Product.stock <= settings.low_stock_threshold
        ).scalar_subquery(),
        db.query(func.count(User.id)).scalar_subquery(),
    ).one()
    return {"status": "success", "data": {
        "revenue": total or 0,
        "reset_at": settings.reset_at,
        "last_order_id": last_order_id or 0,
        "low_stock_threshold": settings.low_stock_threshold,
        "low_stock": low_stock,
        "users": users,
        "pending": pending,
    }}


@app.get("/api/admin/dashboard")
def read_dashboard(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _dashboard(db)


@app.put("/api/admin/dashboard")
def change_dashboard(
    change: DashboardChange, db: Session = Depends(get_db), _: User = Depends(require_admin)
):
    settings = db.query(DashboardSettings).filter_by(id=1).with_for_update().one()
    if change.action == "set_threshold":
        if change.threshold is None:
            raise HTTPException(status_code=400, detail="請輸入低庫存警報件數。")
        settings.low_stock_threshold = change.threshold
    elif change.action == "reset_revenue":
        # Exclude every previously placed order, even if later cancelled or reopened.
        latest = db.query(func.max(Order.id)).scalar() or 0
        if change.last_order_id != latest:
            raise HTTPException(status_code=409, detail="有新訂單，請重新整理並確認金額後再歸零。")
        settings.revenue_after_id = latest
        settings.reset_at = int(time.time())
    else:
        settings.revenue_after_id = 0
        settings.reset_at = None
    db.commit()
    return _dashboard(db)


# ==========================================
# Orders API
# ==========================================
@app.post("/api/orders")
def create_order(
    order_data: OrderCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    payment_method = (order_data.payment_method or "711_cash").strip()
    if payment_method not in VALID_PAYMENT_METHODS:
        raise HTTPException(status_code=400, detail="不支援的付款方式")

    shipping_store = validate_store(order_data.shipping_store)

    # Merge duplicate product IDs in cart before checking stock
    merged_qty: Dict[int, int] = {}
    for item in order_data.items:
        merged_qty[item.id] = merged_qty.get(item.id, 0) + item.quantity

    computed_total = 0
    order_items_to_create: List[OrderItem] = []

    try:
        for product_id, qty in merged_qty.items():
            db_product = db.query(Product).filter(Product.id == product_id).first()
            if not db_product:
                raise HTTPException(status_code=404, detail=f"商品編號 #{product_id} 不存在或已下架")

            updated_rows = (
                db.query(Product)
                .filter(Product.id == product_id, Product.stock >= qty)
                .update({Product.stock: Product.stock - qty}, synchronize_session=False)
            )
            if updated_rows != 1:
                raise HTTPException(
                    status_code=400,
                    detail=f"商品「{db_product.name}」庫存不足（目前剩餘 {db_product.stock} 件）",
                )

            computed_total += db_product.price * qty
            order_items_to_create.append(
                OrderItem(
                    product_id=db_product.id,
                    product_name=db_product.name,
                    quantity=qty,
                    price=db_product.price,
                )
            )

        order_number = f"KCG{int(time.time())}{secrets.token_hex(2).upper()}"
        payment_status = "取貨付款" if payment_method == "711_cash" else "待付款"

        db_order = Order(
            order_number=order_number,
            username=current_user.username,
            total_amount=computed_total,
            shipping_name=order_data.shipping_name.strip(),
            shipping_phone=order_data.shipping_phone.strip(),
            shipping_store=shipping_store,
            payment_method=payment_method,
            payment_status=payment_status,
            note=(order_data.note or "").strip(),
            status="準備出貨",
        )
        db.add(db_order)
        db.flush()

        for oi in order_items_to_create:
            oi.order_id = db_order.id
            db.add(oi)

        items_summary = [
            f"{oi.product_name} x{oi.quantity} (NT${oi.price * oi.quantity})"
            for oi in order_items_to_create
        ]
        buyer_email = current_user.email if current_user.email_verified else ""
        buyer_username = current_user.username
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    background_tasks.add_task(
        _notify_new_order,
        buyer_email=buyer_email,
        order_number=order_number,
        username=buyer_username,
        shipping_name=order_data.shipping_name.strip(),
        shipping_phone=order_data.shipping_phone.strip(),
        shipping_store=shipping_store,
        payment_label=VALID_PAYMENT_METHODS.get(payment_method, payment_method),
        total_amount=computed_total,
        items_summary=items_summary,
        note=(order_data.note or "").strip(),
    )

    return {
        "status": "success",
        "order_number": order_number,
        "total_amount": computed_total,
        "payment_method": payment_method,
        "message": "結帳成功，裝備已進入出貨排程！",
    }


@app.get("/api/my-orders")
def get_my_orders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    orders = (
        db.query(Order)
        .filter(Order.username == current_user.username)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .all()
    )
    return {"status": "success", "data": [_serialize_order(o) for o in orders]}


@app.get("/api/orders")
def get_all_orders(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    orders = db.query(Order).order_by(Order.created_at.desc(), Order.id.desc()).all()
    return {"status": "success", "data": [_serialize_order(o) for o in orders]}


@app.put("/api/orders/{order_number}/status")
def update_order_status(
    order_number: str,
    status_data: OrderStatusUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    db_order = db.query(Order).filter(Order.order_number == order_number).with_for_update().first()
    if not db_order:
        raise HTTPException(status_code=404, detail="找不到該筆訂單")

    old_status = db_order.status
    new_status = status_data.status

    try:
        # Restore inventory when cancelling an active order
        if old_status != "已取消" and new_status == "已取消":
            for item in db_order.items:
                if item.product_id is not None:
                    db.query(Product).filter(Product.id == item.product_id).update(
                        {Product.stock: Product.stock + item.quantity},
                        synchronize_session=False,
                    )
        # Re-deduct inventory if restoring a previously cancelled order
        elif old_status == "已取消" and new_status != "已取消":
            for item in db_order.items:
                if item.product_id is None:
                    raise HTTPException(
                        status_code=400,
                        detail=f"商品「{item.product_name}」已不存在，無法恢復該訂單",
                    )
                updated_rows = (
                    db.query(Product)
                    .filter(Product.id == item.product_id, Product.stock >= item.quantity)
                    .update(
                        {Product.stock: Product.stock - item.quantity},
                        synchronize_session=False,
                    )
                )
                if updated_rows != 1:
                    raise HTTPException(
                        status_code=400,
                        detail=f"商品「{item.product_name}」庫存不足，無法恢復訂單",
                    )

        db_order.status = new_status
        if status_data.payment_status:
            db_order.payment_status = status_data.payment_status.strip()
        buyer_email = None
        if old_status != new_status:
            buyer_email = db.query(User.email).filter_by(username=db_order.username, email_verified=True).scalar()
            shipping_name, shipping_store = db_order.shipping_name, db_order.shipping_store
            total_amount = db_order.total_amount
        db.commit()
    except HTTPException:
        db.rollback()
        raise

    if buyer_email:
        background_tasks.add_task(
            _notify_order_status,
            buyer_email=buyer_email,
            order_number=order_number,
            shipping_name=shipping_name,
            shipping_store=shipping_store,
            new_status=new_status,
            total_amount=total_amount,
        )

    return {
        "status": "success",
        "message": f"訂單 {order_number} 狀態已更新為：{new_status}",
    }
