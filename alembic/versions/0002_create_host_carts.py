"""Create transactional host cart tables.

Revision ID: 0002_create_host_carts
Revises: 0001_create_catalog
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_create_host_carts"
down_revision = "0001_create_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "host_carts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'confirmed')",
            name=op.f("ck_host_carts_status_is_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_host_carts")),
    )
    op.create_table(
        "host_cart_items",
        sa.Column("cart_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.CheckConstraint(
            "quantity > 0", name=op.f("ck_host_cart_items_quantity_positive")
        ),
        sa.ForeignKeyConstraint(
            ["cart_id"],
            ["host_carts.id"],
            name=op.f("fk_host_cart_items_cart_id_host_carts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_host_cart_items_product_id_products"),
        ),
        sa.PrimaryKeyConstraint(
            "cart_id", "product_id", name=op.f("pk_host_cart_items")
        ),
    )


def downgrade() -> None:
    op.drop_table("host_cart_items")
    op.drop_table("host_carts")
