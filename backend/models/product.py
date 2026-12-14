"""Product ORM model."""
from sqlalchemy import Column, Integer, JSON, String, Text
from config.database import Base


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String, index=True, nullable=False)
    price = Column(Integer, nullable=False)
    image = Column(String, nullable=False)
    category = Column(String, index=True, nullable=False)
    stock = Column(Integer, default=0)
    gallery = Column(JSON, default=list)
    description = Column(Text, default="")
