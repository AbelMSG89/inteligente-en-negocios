from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from faker import Faker
from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    create_engine,
    inspect,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


class Region(Base):
    __tablename__ = "regions"
    id = Column(Integer, primary_key=True)
    name = Column(String(64), nullable=False, unique=True)
    country = Column(String(64), nullable=False)

    customers = relationship("Customer", back_populates="region")
    campaigns = relationship("MarketingCampaign", back_populates="region")


class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False)
    category = Column(String(64), nullable=False)
    unit_price = Column(Float, nullable=False)

    sales = relationship("Sale", back_populates="product")


class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False)
    segment = Column(String(32), nullable=False)
    region_id = Column(Integer, ForeignKey("regions.id"), nullable=False)
    created_at = Column(DateTime, nullable=False)

    region = relationship("Region", back_populates="customers")
    sales = relationship("Sale", back_populates="customer")


class Sale(Base):
    __tablename__ = "sales"
    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    total = Column(Float, nullable=False)
    sale_date = Column(Date, nullable=False)
    channel = Column(String(32), nullable=False)

    customer = relationship("Customer", back_populates="sales")
    product = relationship("Product", back_populates="sales")


class MarketingCampaign(Base):
    __tablename__ = "marketing_campaigns"
    id = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False)
    region_id = Column(Integer, ForeignKey("regions.id"), nullable=False)
    channel = Column(String(32), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    budget = Column(Float, nullable=False)

    region = relationship("Region", back_populates="campaigns")
    spend = relationship("MarketingSpend", back_populates="campaign")


class MarketingSpend(Base):
    __tablename__ = "marketing_spend"
    id = Column(Integer, primary_key=True)
    campaign_id = Column(Integer, ForeignKey("marketing_campaigns.id"), nullable=False)
    spend_date = Column(Date, nullable=False)
    amount = Column(Float, nullable=False)

    campaign = relationship("MarketingCampaign", back_populates="spend")


settings.db_path.parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(
    f"sqlite:///{settings.db_path}",
    echo=False,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def _seed(session: Session) -> None:
    fake = Faker("es_ES")
    Faker.seed(42)
    random.seed(42)

    regions_data = [
        ("Norte", "México"),
        ("Centro", "México"),
        ("Sur", "México"),
        ("Bajío", "México"),
        ("Pacífico", "México"),
        ("Caribe", "México"),
    ]
    regions = [Region(name=n, country=c) for n, c in regions_data]
    session.add_all(regions)
    session.flush()

    products_data = [
        ("Laptop Pro 14", "Electrónica", 28500.0),
        ("Smartphone X12", "Electrónica", 14200.0),
        ("Tablet Lite", "Electrónica", 7800.0),
        ("Audífonos Wireless", "Accesorios", 1850.0),
        ("Smartwatch Sport", "Accesorios", 3450.0),
        ("Cámara Mirrorless", "Electrónica", 22300.0),
        ("Monitor 27 4K", "Electrónica", 9800.0),
        ("Teclado Mecánico", "Accesorios", 1650.0),
        ("Mouse Ergonómico", "Accesorios", 850.0),
        ("Silla Ejecutiva", "Mobiliario", 5400.0),
        ("Escritorio Ajustable", "Mobiliario", 8900.0),
        ("Impresora Láser", "Oficina", 4200.0),
    ]
    products = [Product(name=n, category=c, unit_price=p) for n, c, p in products_data]
    session.add_all(products)
    session.flush()

    segments = ["Consumidor", "PyME", "Corporativo", "Gobierno"]
    customers: list[Customer] = []
    for _ in range(220):
        customers.append(
            Customer(
                name=fake.company(),
                segment=random.choice(segments),
                region_id=random.choice(regions).id,
                created_at=fake.date_time_between(start_date="-3y", end_date="-3M"),
            )
        )
    session.add_all(customers)
    session.flush()

    channels = ["Tienda en línea", "Distribuidor", "Tienda física", "Marketplace"]
    today = date.today()
    start_window = today - timedelta(days=730)

    sales: list[Sale] = []
    for _ in range(6500):
        product = random.choice(products)
        customer = random.choice(customers)
        qty = random.choices([1, 2, 3, 5, 10], weights=[60, 20, 10, 7, 3])[0]
        sale_date = fake.date_between(start_date=start_window, end_date=today)
        seasonal_boost = 1.0
        if sale_date.month in (11, 12):
            seasonal_boost = 1.35
        elif sale_date.month in (6, 7):
            seasonal_boost = 1.15
        discount = random.choice([0.0, 0.0, 0.05, 0.1, 0.15])
        total = round(product.unit_price * qty * (1 - discount) * seasonal_boost, 2)
        sales.append(
            Sale(
                customer_id=customer.id,
                product_id=product.id,
                quantity=qty,
                total=total,
                sale_date=sale_date,
                channel=random.choice(channels),
            )
        )
    session.add_all(sales)

    mkt_channels = ["Google Ads", "Facebook", "Instagram", "Email", "TV", "Radio"]
    campaigns: list[MarketingCampaign] = []
    for region in regions:
        for quarter_offset in range(8):
            quarter_start = today - timedelta(days=730) + timedelta(days=90 * quarter_offset)
            channel = random.choice(mkt_channels)
            campaigns.append(
                MarketingCampaign(
                    name=f"{channel} Q{(quarter_offset % 4) + 1} {region.name}",
                    region_id=region.id,
                    channel=channel,
                    start_date=quarter_start,
                    end_date=quarter_start + timedelta(days=85),
                    budget=round(random.uniform(80000, 450000), 2),
                )
            )
    session.add_all(campaigns)
    session.flush()

    spend_records: list[MarketingSpend] = []
    for campaign in campaigns:
        days = (campaign.end_date - campaign.start_date).days
        daily_budget = campaign.budget / max(days, 1)
        d = campaign.start_date
        while d <= campaign.end_date:
            variation = random.uniform(0.6, 1.4)
            spend_records.append(
                MarketingSpend(
                    campaign_id=campaign.id,
                    spend_date=d,
                    amount=round(daily_budget * variation, 2),
                )
            )
            d += timedelta(days=1)
    session.add_all(spend_records)

    session.commit()


def init_db(force: bool = False) -> None:
    if force and settings.db_path.exists():
        settings.db_path.unlink()
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        has_data = session.query(Region).count() > 0
        if not has_data:
            _seed(session)


def get_session() -> Session:
    return SessionLocal()


def schema_description() -> str:
    """Plain-text description of the schema, used to prompt the LLM."""
    inspector = inspect(engine)
    lines: list[str] = []
    for table in inspector.get_table_names():
        cols = inspector.get_columns(table)
        fks = inspector.get_foreign_keys(table)
        fk_map = {fk["constrained_columns"][0]: fk for fk in fks}

        col_descs = []
        for c in cols:
            col_type = str(c["type"])
            extra = ""
            if c["name"] in fk_map:
                ref = fk_map[c["name"]]
                extra = f" -> {ref['referred_table']}.{ref['referred_columns'][0]}"
            col_descs.append(f"  {c['name']} {col_type}{extra}")
        lines.append(f"Tabla {table}:\n" + "\n".join(col_descs))
    return "\n\n".join(lines)


SAMPLE_QUESTIONS: list[str] = [
    "¿Cuáles fueron las ventas totales por región en el último trimestre?",
    "Compara las ventas vs el gasto en marketing por región el año pasado",
    "Top 5 productos más vendidos por monto total",
    "Ventas mensuales de los últimos 12 meses",
    "Distribución de ventas por canal este año",
    "ROI de marketing por canal (ventas / gasto) en el último año",
    "¿Qué segmento de cliente genera más ingresos?",
    "Tendencia de ventas por categoría de producto",
]


def run_readonly_sql(sql: str, limit: int | None = None) -> dict[str, Any]:
    """Execute a read-only SQL statement. Returns dict with columns and rows."""
    cleaned = sql.strip().rstrip(";")
    lowered = cleaned.lower()
    forbidden = ("insert", "update", "delete", "drop", "alter", "create", "replace", "truncate", "attach", "pragma")
    for word in forbidden:
        if lowered.startswith(word) or f" {word} " in f" {lowered} ":
            raise ValueError(f"Sentencia SQL no permitida (contiene '{word}'). Solo SELECT está habilitado.")
    if not lowered.startswith("select") and not lowered.startswith("with"):
        raise ValueError("Solo se aceptan consultas SELECT o WITH ... SELECT.")

    if limit is not None and "limit" not in lowered:
        cleaned = f"{cleaned} LIMIT {limit}"

    with engine.connect() as conn:
        result = conn.execute(text(cleaned))
        columns = list(result.keys())
        rows: list[dict[str, Any]] = []
        for row in result:
            row_dict = {}
            for col, value in zip(columns, row):
                if isinstance(value, (datetime, date)):
                    row_dict[col] = value.isoformat()
                else:
                    row_dict[col] = value
            rows.append(row_dict)
    return {"columns": columns, "rows": rows, "row_count": len(rows)}
