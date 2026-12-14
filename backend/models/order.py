"""Order and OrderItem ORM models."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from config.database import Base


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    order_number = Column(String, unique=True, index=True)
    username = Column(String, index=True)
    total_amount = Column(Integer)
    shipping_name = Column(String)
    shipping_phone = Column(String)
    shipping_store = Column(String)
    payment_method = Column(String, default="711_cash")
    payment_status = Column(String, default="待付款")
    note = Column(Text, default="")
    status = Column(String, default="準備出貨")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    order_id = Column(Integer, ForeignKey("orders.id"))
    product_id = Column(Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    product_name = Column(String)
    quantity = Column(Integer)
    price = Column(Integer)

    order = relationship("Order", back_populates="items")
