"""Create instruments and daily candles."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "instruments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("ticker", sa.String(36), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("board", sa.String(12), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("board = 'TQBR'", name="ck_instruments_board"),
    )
    op.create_table(
        "candles",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "instrument_id", sa.BigInteger(), sa.ForeignKey("instruments.id"), nullable=False
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("open", sa.Numeric(20, 8), nullable=False),
        sa.Column("high", sa.Numeric(20, 8), nullable=False),
        sa.Column("low", sa.Numeric(20, 8), nullable=False),
        sa.Column("close", sa.Numeric(20, 8), nullable=False),
        sa.Column("volume", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("instrument_id", "date", name="uq_candles_instrument_date"),
        sa.CheckConstraint(
            "open > 0 AND high > 0 AND low > 0 AND close > 0 "
            "AND 'NaN'::numeric NOT IN (open, high, low, close)",
            name="ck_candles_positive_prices",
        ),
        sa.CheckConstraint("volume >= 0", name="ck_candles_volume"),
        sa.CheckConstraint(
            "high >= open AND high >= close AND high >= low AND low <= open AND low <= close",
            name="ck_candles_price_range",
        ),
    )


def downgrade():
    op.drop_table("candles")
    op.drop_table("instruments")
