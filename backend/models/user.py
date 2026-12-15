"""User ORM model."""
from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, String
from sqlalchemy.sql import func
from config.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)
    name = Column(String, default="")
    phone = Column(String, default="")
    email = Column(String, default="")
    email_verified = Column(Boolean, default=False, nullable=False)
    session_version = Column(Integer, default=0, nullable=False)
    store_711 = Column(String, default="")
    store_711_choice = Column(JSON, nullable=True)
    role = Column(String, default="user")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
