"""Shared seller display settings. Resets leave the actual order ledger intact."""
from sqlalchemy import Column, Integer

from config.database import Base


class DashboardSettings(Base):
    __tablename__ = "dashboard_settings"

    id = Column(Integer, primary_key=True)
    revenue_after_id = Column(Integer, default=0, nullable=False)
    reset_at = Column(Integer, nullable=True)
    low_stock_threshold = Column(Integer, default=5, nullable=False)
