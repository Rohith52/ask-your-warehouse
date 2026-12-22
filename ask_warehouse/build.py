"""Build the sample warehouse.

The data is synthetic and generated with a fixed seed, so everyone who
clones this repo gets the same numbers. No download and no API key.

Shape of the data: a small online retailer selling across six product
categories, five regions, and four channels, from January 2024 through
December 2025. Orders grow over time and spike around November and
December, because flat random data makes boring charts and hides bugs
in month-over-month questions.
"""

import random
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd

from .paths import DEFAULT_DB, MODELS_DIR

SEED = 42
N_CUSTOMERS = 2500
N_ORDERS = 18000
START = date(2024, 1, 1)
END = date(2025, 12, 31)

REGIONS = {
    "Northeast": ["NY", "MA", "PA", "NJ"],
    "Southeast": ["FL", "GA", "NC", "VA"],
    "Midwest": ["IL", "OH", "MI", "MN"],
    "West": ["CA", "WA", "OR", "CO"],
    "Southwest": ["TX", "AZ", "NM", "OK"],
}
CHANNELS = ["Online", "Retail", "Mobile App", "Marketplace"]
CHANNEL_WEIGHTS = [0.42, 0.23, 0.22, 0.13]

# category -> (typical price, return rate, item names)
CATALOG = {
    "Electronics": (180, 0.06, [
        "Wireless Headphones", "Bluetooth Speaker", "USB-C Charger",
        "Smart Watch", "Tablet Stand", "Mechanical Keyboard",
        "Noise-Cancelling Earbuds", "Webcam", "Portable Monitor",
        "Phone Case", "Laptop Sleeve", "Smart Plug",
    ]),
    "Home": (85, 0.05, [
        "Ceramic Dinner Set", "Desk Lamp", "Cotton Throw Blanket",
        "Storage Basket", "Scented Candle", "Cutting Board",
        "Coffee Mug Set", "Wall Clock", "Plant Pot", "Bed Sheets",
        "Shower Caddy", "Picture Frame",
    ]),
    "Fitness": (95, 0.07, [
        "Yoga Mat", "Resistance Bands", "Dumbbell Pair",
        "Foam Roller", "Running Belt", "Water Bottle",
        "Jump Rope", "Gym Duffel", "Massage Gun", "Fitness Tracker Band",
        "Kettlebell", "Stretch Strap",
    ]),
    "Beauty": (45, 0.04, [
        "Vitamin C Serum", "Moisturizer", "Hair Dryer",
        "Makeup Brush Set", "Lip Balm Trio", "Face Mask Pack",
        "Nail Polish Set", "Shampoo Bar", "Hand Cream",
        "Sunscreen SPF 50", "Bath Salts", "Mirror with Light",
    ]),
    "Toys": (55, 0.05, [
        "Building Block Set", "Plush Bear", "Puzzle 1000 Pieces",
        "Remote Control Car", "Board Game", "Watercolor Set",
        "Toy Train Set", "Dollhouse Kit", "Card Game",
        "Science Kit", "Stuffed Dinosaur", "Marble Run",
    ]),
    "Grocery": (30, 0.02, [
        "Organic Coffee Beans", "Olive Oil", "Trail Mix",
        "Protein Bars 12-Pack", "Honey Jar", "Pasta Variety Pack",
        "Tea Sampler", "Nut Butter", "Dried Fruit Mix",
        "Hot Sauce Set", "Granola", "Sparkling Water 12-Pack",
    ]),
}
CATEGORY_WEIGHTS = {
    "Electronics": 0.24, "Home": 0.20, "Fitness": 0.16,
    "Beauty": 0.15, "Toys": 0.13, "Grocery": 0.12,
}
BRANDS = ["Northwind", "Alder", "Koda", "Brightline", "Harbor", "Summit"]


def _products(rng):
    rows = []
    product_id = 1
    for category, (typical_price, _rate, names) in CATALOG.items():
        for name in names:
            for brand in rng.sample(BRANDS, 2):
                price = round(typical_price * rng.uniform(0.6, 1.7), 2)
                rows.append((product_id, f"{brand} {name}", category, price))
                product_id += 1
    return rows


def _customers(rng):
    regions = list(REGIONS)
    rows = []
    for customer_id in range(1, N_CUSTOMERS + 1):
        region = rng.choice(regions)
        state = rng.choice(REGIONS[region])
        signup = START - timedelta(days=rng.randint(0, 720))
        rows.append((customer_id, region, state, signup))
    return rows


def _order_date(rng):
    total_days = (END - START).days
    while True:
        # Skew toward later dates so the business grows over time.
        offset = int((rng.random() ** 0.72) * total_days)
        day = START + timedelta(days=offset)
        # Holiday spike, summer dip.
        seasonal = {11: 1.45, 12: 1.55, 6: 0.85, 7: 0.85}.get(day.month, 1.0)
        if rng.random() < seasonal / 1.55:
            return day


def _orders_and_items(rng, customers, products):
    by_category = {}
    for product in products:
        by_category.setdefault(product[2], []).append(product)
    categories = list(CATEGORY_WEIGHTS)
    weights = [CATEGORY_WEIGHTS[c] for c in categories]

    orders = []
    items = []
    item_id = 1
    for order_id in range(1, N_ORDERS + 1):
        customer = rng.choice(customers)
        channel = rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS)[0]
        orders.append((
            order_id, customer[0], _order_date(rng), channel,
            customer[1], customer[2],
        ))
        n_items = rng.choices([1, 2, 3, 4], weights=[0.45, 0.32, 0.16, 0.07])[0]
        for _ in range(n_items):
            category = rng.choices(categories, weights=weights)[0]
            product = rng.choice(by_category[category])
            quantity = rng.choices([1, 2, 3], weights=[0.78, 0.17, 0.05])[0]
            unit_price = round(product[3] * rng.uniform(0.9, 1.1), 2)
            discount = rng.choices(
                [0.0, 0.05, 0.10, 0.15, 0.25],
                weights=[0.55, 0.15, 0.15, 0.10, 0.05],
            )[0]
            return_rate = CATALOG[category][1]
            if channel == "Marketplace":
                return_rate += 0.02
            is_returned = rng.random() < return_rate
            items.append((
                item_id, order_id, product[0], quantity,
                unit_price, discount, is_returned,
            ))
            item_id += 1
    return orders, items


def build_warehouse(db_path: Path = DEFAULT_DB) -> dict:
    """Create the DuckDB file and return row counts per table."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    rng = random.Random(SEED)
    products = _products(rng)
    customers = _customers(rng)
    orders, items = _orders_and_items(rng, customers, products)

    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            "CREATE TABLE raw_customers (customer_id INTEGER, region VARCHAR,"
            " state VARCHAR, signup_date DATE)"
        )
        con.execute(
            "CREATE TABLE raw_products (product_id INTEGER, product_name VARCHAR,"
            " category VARCHAR, base_price DOUBLE)"
        )
        con.execute(
            "CREATE TABLE raw_orders (order_id INTEGER, customer_id INTEGER,"
            " order_date DATE, channel VARCHAR, region VARCHAR, state VARCHAR)"
        )
        con.execute(
            "CREATE TABLE raw_order_items (order_item_id INTEGER, order_id INTEGER,"
            " product_id INTEGER, quantity INTEGER, unit_price DOUBLE,"
            " discount_rate DOUBLE, is_returned BOOLEAN)"
        )
        # Bulk load through pandas. Row-by-row inserts into DuckDB are
        # painfully slow, and nobody wants a sample data build that
        # takes minutes.
        frames = {
            "raw_customers": pd.DataFrame(
                customers, columns=["customer_id", "region", "state", "signup_date"]
            ),
            "raw_products": pd.DataFrame(
                products,
                columns=["product_id", "product_name", "category", "base_price"],
            ),
            "raw_orders": pd.DataFrame(
                orders,
                columns=[
                    "order_id", "customer_id", "order_date",
                    "channel", "region", "state",
                ],
            ),
            "raw_order_items": pd.DataFrame(
                items,
                columns=[
                    "order_item_id", "order_id", "product_id", "quantity",
                    "unit_price", "discount_rate", "is_returned",
                ],
            ),
        }
        for table, frame in frames.items():
            con.register("incoming", frame)
            con.execute(f"INSERT INTO {table} SELECT * FROM incoming")
            con.unregister("incoming")

        model_files = [
            MODELS_DIR / "staging" / "stg_orders.sql",
            MODELS_DIR / "staging" / "stg_order_items.sql",
            MODELS_DIR / "marts" / "fct_order_items.sql",
            MODELS_DIR / "marts" / "dim_products.sql",
            MODELS_DIR / "marts" / "dim_customers.sql",
        ]
        for model in model_files:
            con.execute(model.read_text())

        counts = {}
        for table in [
            "raw_customers", "raw_products", "raw_orders", "raw_order_items",
            "stg_orders", "stg_order_items", "fct_order_items",
            "dim_products", "dim_customers",
        ]:
            counts[table] = con.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
        return counts
    finally:
        con.close()


if __name__ == "__main__":
    for name, count in build_warehouse().items():
        print(f"{name}: {count:,}")
