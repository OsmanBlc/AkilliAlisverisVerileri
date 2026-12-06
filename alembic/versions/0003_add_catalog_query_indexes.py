"""Add indexes for catalog filtering and latest price/stock lookups.

Revision ID: 0003_add_catalog_query_indexes
Revises: 0002_create_host_carts
"""
from alembic import op

revision = "0003_add_catalog_query_indexes"
down_revision = "0002_create_host_carts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        op.f("ix_products_brand_id"), "products", ["brand_id"], unique=False
    )
    op.create_index(
        op.f("ix_products_category_id"), "products", ["category_id"], unique=False
    )
    op.drop_index(op.f("ix_prices_product_id"), table_name="prices")
    op.create_index(
        "ix_prices_latest_by_product",
        "prices",
        ["product_id", "recorded_at", "id"],
        unique=False,
    )
    op.drop_index(op.f("ix_stocks_product_id"), table_name="stocks")
    op.create_index(
        "ix_stocks_latest_by_product",
        "stocks",
        ["product_id", "recorded_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_stocks_latest_by_product", table_name="stocks")
    op.create_index(
        op.f("ix_stocks_product_id"), "stocks", ["product_id"], unique=False
    )
    op.drop_index("ix_prices_latest_by_product", table_name="prices")
    op.create_index(
        op.f("ix_prices_product_id"), "prices", ["product_id"], unique=False
    )
    op.drop_index(op.f("ix_products_category_id"), table_name="products")
    op.drop_index(op.f("ix_products_brand_id"), table_name="products")
