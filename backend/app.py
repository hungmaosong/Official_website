"""KCG 君王卡牌研究室 - FastAPI Backend Application."""
from contextlib import asynccontextmanager
from email.message import EmailMessage
import os
import re
import secrets
import smtplib
import time
from typing import Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from config.database import Base, SessionLocal, engine, get_db
from models.order import Order, OrderItem
from models.password_reset import PasswordReset
from models.product import Product
from models.user import User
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


def seed_database() -> None:
    """Seed initial products and optional bootstrap admin account."""
    db = SessionLocal()
    try:
        if db.query(Product).count() == 0:
            print("📦 偵測到空商品庫，正在寫入初始商品...")
            for item in INITIAL_DATA:
                db.add(Product(**item))
            db.commit()

        has_admin = db.query(User).filter(User.role == "admin").first() is not None
        admin_username = os.getenv("ADMIN_BOOTSTRAP_USERNAME", "admin").strip()
        admin_password = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "").strip()
        if not has_admin and admin_password:
            existing_user = db.query(User).filter(User.username == admin_username).first()
            if existing_user:
                existing_user.role = "admin"
                existing_user.password = hash_password(admin_password)
            else:
                db.add(
                    User(
                        username=admin_username,
                        password=hash_password(admin_password),
                        name="KCG 指揮官",
                        role="admin",
                    )
                )
            db.commit()
            print(f"🛡️ 已建立管理員帳號：{admin_username}")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns()
    seed_database()
    yield


app = FastAPI(title="KCG 總部 API 伺服器", version="2.0.0", lifespan=lifespan)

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
    store_711: Optional[str] = Field(default="", max_length=120)

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        val = v.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{3,32}", val):
            raise ValueError("帳號僅能包含英數字、底線 (_) 或減號 (-)，長度 3~32 碼")
        if val.lower() in {"admin", "root", "system", "administrator"}:
            raise ValueError("此帳號代號為系統保留字，無法註冊")
        return val


class UserLogin(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class UserUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=8, max_length=20)
    password: Optional[str] = Field(default="", max_length=128)
    store_711: str = Field(min_length=2, max_length=120)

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
    shipping_store: str = Field(min_length=2, max_length=120)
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


def _send_reset_email(to_email: str, username: str, code: str) -> bool:
    """Send verification code via free SMTP (Gmail/Brevo) if configured."""
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    if not (smtp_host and smtp_user and smtp_pass):
        return False

    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_from = os.getenv("SMTP_FROM", smtp_user).strip()

    msg = EmailMessage()
    msg["Subject"] = "【KCG 君王卡牌研究室】密碼重設驗證碼"
    msg["From"] = smtp_from
    msg["To"] = to_email
    msg.set_content(
        f"您好 {username}：\n\n"
        f"您的密碼重設驗證碼為：{code}\n"
        f"此驗證碼將於 10 分鐘後失效，若非本人操作請忽略此信件。\n\n"
        f"KCG 君王卡牌研究室"
    )

    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
    return True


# ==========================================
# Health & System Routes
# ==========================================
@app.get("/")
def root():
    return {"status": "online", "message": "KCG 伺服器已上線 (System Online) ! 🚀"}


@app.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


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
@app.post("/api/register")
def register_user(user: UserRegister, db: Session = Depends(get_db)):
    existing_user = db.query(User).filter(User.username == user.username).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="這個代號已經被其他使用者使用了！")

    db_user = User(
        username=user.username,
        password=hash_password(user.password),
        name=(user.name or "").strip(),
        phone=(user.phone or "").strip(),
        email=(user.email or "").strip(),
        store_711=(user.store_711 or "").strip(),
        role="user",
    )
    db.add(db_user)
    db.commit()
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

    token = create_access_token(username=db_user.username, role=db_user.role)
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
            "store_711": db_user.store_711,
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
            "store_711": current_user.store_711,
        },
    }


@app.post("/api/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    username = payload.username.strip()
    email = payload.email.strip().lower()
    db_user = db.query(User).filter(User.username == username).first()

    if not db_user or (db_user.email or "").strip().lower() != email:
        raise HTTPException(status_code=404, detail="找不到符合的帳號與電子信箱")

    code = f"{secrets.randbelow(900000) + 100000}"
    expires_at = int(time.time()) + 600

    db.query(PasswordReset).filter(
        PasswordReset.username == username,
        PasswordReset.used.is_(False),
    ).update({PasswordReset.used: True}, synchronize_session=False)

    db.add(
        PasswordReset(
            username=username,
            code_hash=hash_reset_code(code),
            expires_at=expires_at,
            used=False,
        )
    )
    db.commit()

    try:
        sent = _send_reset_email(db_user.email, username, code)
    except Exception as exc:
        print(f"⚠️ SMTP 發信失敗：{exc}")
        raise HTTPException(status_code=502, detail="郵件伺服器發信失敗，請稍後再試或聯繫管理員")

    if not sent:
        if os.getenv("DEV_RETURN_RESET_CODE", "").lower() == "true":
            return {
                "status": "success",
                "message": "已產生驗證碼（開發模式）",
                "dev_code": code,
            }
        raise HTTPException(
            status_code=503,
            detail="系統尚未設定免費寄信服務（SMTP），請透過「聯絡我們」聯繫管理員協助重設密碼。",
        )

    return {"status": "success", "message": "驗證碼已寄送至您的註冊信箱，10 分鐘內有效。"}


@app.post("/api/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    username = payload.username.strip()
    now = int(time.time())
    reset_record = (
        db.query(PasswordReset)
        .filter(
            PasswordReset.username == username,
            PasswordReset.used.is_(False),
            PasswordReset.expires_at >= now,
        )
        .order_by(PasswordReset.id.desc())
        .first()
    )

    if not reset_record or reset_record.code_hash != hash_reset_code(payload.code.strip()):
        raise HTTPException(status_code=400, detail="驗證碼錯誤或已失效，請重新申請")

    db_user = db.query(User).filter(User.username == username).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="找不到該會員帳號")

    db_user.password = hash_password(payload.new_password)
    reset_record.used = True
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
    db_user.store_711 = user_update.store_711.strip()

    if user_update.password:
        db_user.password = hash_password(user_update.password)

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
        },
    }


# ==========================================
# Orders API
# ==========================================
@app.post("/api/orders")
def create_order(
    order_data: OrderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    payment_method = (order_data.payment_method or "711_cash").strip()
    if payment_method not in VALID_PAYMENT_METHODS:
        raise HTTPException(status_code=400, detail="不支援的付款方式")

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
            shipping_store=order_data.shipping_store.strip(),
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

        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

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
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    db_order = db.query(Order).filter(Order.order_number == order_number).first()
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
        db.commit()
    except HTTPException:
        db.rollback()
        raise

    return {
        "status": "success",
        "message": f"訂單 {order_number} 狀態已更新為：{new_status}",
    }
