from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.db import Base


# ============================================================
# TENANT OWNERSHIP MIXIN
# ============================================================

class TenantScoped:
    """
    Adds business ownership to every tenant-scoped table.

    Every business record must belong to a business.
    """

    business_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "businesses.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )


# ============================================================
# PRODUCT
# ============================================================

class Product(TenantScoped, Base):
    __tablename__ = "products"

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "id",
            name="uq_products_business_id_id",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        index=True,
    )

    category: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )

    brand: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    product_code: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    purchase_price: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        nullable=True,
    )

    selling_price: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        nullable=True,
    )

    variants: Mapped[list["ProductVariant"]] = relationship(
        back_populates="product",
    )


# ============================================================
# PRODUCT VARIANT
# ============================================================

class ProductVariant(TenantScoped, Base):
    __tablename__ = "product_variants"

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "id",
            name="uq_product_variants_business_id_id",
        ),

        UniqueConstraint(
            "business_id",
            "product_id",
            "color",
            "size",
            name="uq_variant_business_product_color_size",
        ),

        ForeignKeyConstraint(
            ["business_id", "product_id"],
            ["products.business_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_variant_business_product",
        ),

        CheckConstraint(
            "purchase_price >= 0",
            name="ck_variant_purchase_price_nonnegative",
        ),

        CheckConstraint(
            "selling_price >= 0",
            name="ck_variant_selling_price_nonnegative",
        ),

        CheckConstraint(
            "stock_quantity >= 0",
            name="ck_variant_stock_nonnegative",
        ),

        CheckConstraint(
            "low_stock_threshold >= 0",
            name="ck_variant_threshold_nonnegative",
        ),

        Index(
            "uq_product_variants_business_sku",
            "business_id",
            "sku",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    product_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        index=True,
    )

    sku: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
    )

    size: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="One Size",
    )

    color: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="Default",
    )

    purchase_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    selling_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    stock_quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    low_stock_threshold: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5,
        server_default="5",
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        nullable=True,
    )

    product: Mapped["Product"] = relationship(
        back_populates="variants",
    )


# ============================================================
# INVENTORY MOVEMENT
# ============================================================

class InventoryMovement(TenantScoped, Base):
    __tablename__ = "inventory_movements"

    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "variant_id"],
            ["product_variants.business_id", "product_variants.id"],
            ondelete="RESTRICT",
            name="fk_inventory_movement_business_variant",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    variant_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
    )

    movement_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    previous_stock: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    change_quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    new_stock: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    reason: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )


# ============================================================
# SUPPLIER
# ============================================================

class Supplier(TenantScoped, Base):
    __tablename__ = "suppliers"

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "id",
            name="uq_suppliers_business_id_id",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        index=True,
    )

    business_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )

    phone: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        index=True,
    )

    email: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )

    address: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


# ============================================================
# PURCHASE
# ============================================================

class Purchase(TenantScoped, Base):
    __tablename__ = "purchases"

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "id",
            name="uq_purchases_business_id_id",
        ),

        ForeignKeyConstraint(
            ["business_id", "supplier_id"],
            ["suppliers.business_id", "suppliers.id"],
            ondelete="RESTRICT",
            name="fk_purchase_business_supplier",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    supplier_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
    )

    invoice_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    purchase_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0",
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    items: Mapped[list["PurchaseItem"]] = relationship(
        "PurchaseItem",
        back_populates="purchase",
        cascade="all, delete-orphan",
    )


# ============================================================
# PURCHASE ITEM
# ============================================================

class PurchaseItem(TenantScoped, Base):
    __tablename__ = "purchase_items"

    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "purchase_id"],
            ["purchases.business_id", "purchases.id"],
            ondelete="CASCADE",
            name="fk_purchase_item_business_purchase",
        ),

        ForeignKeyConstraint(
            ["business_id", "variant_id"],
            ["product_variants.business_id", "product_variants.id"],
            ondelete="RESTRICT",
            name="fk_purchase_item_business_variant",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    purchase_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
    )

    variant_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    purchase_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    purchase: Mapped["Purchase"] = relationship(
        "Purchase",
        back_populates="items",
    )

    variant: Mapped["ProductVariant"] = relationship(
        "ProductVariant",
    )


# ============================================================
# SALE
# ============================================================

class Sale(TenantScoped, Base):
    __tablename__ = "sales"

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "id",
            name="uq_sales_business_id_id",
        ),

        UniqueConstraint(
            "business_id",
            "invoice_number",
            name="uq_sales_business_invoice",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    invoice_number: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    sale_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    customer_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )

    customer_phone: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0",
    )

    discount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0",
    )

    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0",
    )

    payment_method: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="Cash",
        server_default="Cash",
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    items: Mapped[list["SaleItem"]] = relationship(
        "SaleItem",
        back_populates="sale",
        cascade="all, delete-orphan",
    )


# ============================================================
# SALE ITEM
# ============================================================

class SaleItem(TenantScoped, Base):
    __tablename__ = "sale_items"

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "id",
            name="uq_sale_items_business_id_id",
        ),

        ForeignKeyConstraint(
            ["business_id", "sale_id"],
            ["sales.business_id", "sales.id"],
            ondelete="CASCADE",
            name="fk_sale_item_business_sale",
        ),

        ForeignKeyConstraint(
            ["business_id", "variant_id"],
            ["product_variants.business_id", "product_variants.id"],
            ondelete="RESTRICT",
            name="fk_sale_item_business_variant",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    sale_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
    )

    variant_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    selling_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    sale: Mapped["Sale"] = relationship(
        "Sale",
        back_populates="items",
    )

    variant: Mapped["ProductVariant"] = relationship(
        "ProductVariant",
    )


# ============================================================
# SALES RETURN
# ============================================================

class SalesReturn(TenantScoped, Base):
    __tablename__ = "sales_returns"

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "id",
            name="uq_sales_returns_business_id_id",
        ),

        UniqueConstraint(
            "business_id",
            "return_number",
            name="uq_sales_returns_business_number",
        ),

        ForeignKeyConstraint(
            ["business_id", "sale_id"],
            ["sales.business_id", "sales.id"],
            ondelete="RESTRICT",
            name="fk_sales_return_business_sale",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    return_number: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    sale_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    return_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    customer_name: Mapped[str | None] = mapped_column(
        String(150),
    )

    refund_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
        nullable=False,
    )

    reason: Mapped[str | None] = mapped_column(
        String(255),
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    items: Mapped[list["SalesReturnItem"]] = relationship(
        back_populates="sales_return",
    )


# ============================================================
# SALES RETURN ITEM
# ============================================================

class SalesReturnItem(TenantScoped, Base):
    __tablename__ = "sales_return_items"

    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "return_id"],
            ["sales_returns.business_id", "sales_returns.id"],
            ondelete="CASCADE",
            name="fk_sales_return_item_business_return",
        ),

        ForeignKeyConstraint(
            ["business_id", "sale_item_id"],
            ["sale_items.business_id", "sale_items.id"],
            ondelete="RESTRICT",
            name="fk_sales_return_item_business_sale_item",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    return_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    sale_item_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    refund_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
        nullable=False,
    )

    restock: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    sales_return: Mapped["SalesReturn"] = relationship(
        back_populates="items",
    )


# ============================================================
# EXCHANGE
# ============================================================

class Exchange(TenantScoped, Base):
    __tablename__ = "exchanges"

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "id",
            name="uq_exchanges_business_id_id",
        ),

        UniqueConstraint(
            "business_id",
            "exchange_number",
            name="uq_exchanges_business_number",
        ),

        ForeignKeyConstraint(
            ["business_id", "sale_id"],
            ["sales.business_id", "sales.id"],
            ondelete="RESTRICT",
            name="fk_exchange_business_sale",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    exchange_number: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    sale_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    exchange_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    customer_name: Mapped[str | None] = mapped_column(
        String(150),
    )

    additional_payment: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
        nullable=False,
    )

    refund_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
        nullable=False,
    )

    payment_method: Mapped[str] = mapped_column(
        String(30),
        default="Cash",
        nullable=False,
    )

    reason: Mapped[str | None] = mapped_column(
        String(255),
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    items: Mapped[list["ExchangeItem"]] = relationship(
        back_populates="exchange",
    )


# ============================================================
# EXCHANGE ITEM
# ============================================================

class ExchangeItem(TenantScoped, Base):
    __tablename__ = "exchange_items"

    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "exchange_id"],
            ["exchanges.business_id", "exchanges.id"],
            ondelete="CASCADE",
            name="fk_exchange_item_business_exchange",
        ),

        ForeignKeyConstraint(
            ["business_id", "original_sale_item_id"],
            ["sale_items.business_id", "sale_items.id"],
            ondelete="RESTRICT",
            name="fk_exchange_item_business_sale_item",
        ),

        ForeignKeyConstraint(
            ["business_id", "replacement_variant_id"],
            ["product_variants.business_id", "product_variants.id"],
            ondelete="RESTRICT",
            name="fk_exchange_item_business_variant",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    exchange_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    original_sale_item_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    replacement_variant_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    original_unit_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    replacement_unit_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    exchange: Mapped["Exchange"] = relationship(
        back_populates="items",
    )