"""Generator beban kerja flash sale e-commerce berbasis Locust dan psycopg v3 pool."""

import os
from pathlib import Path
import random
import sys
import time
from dotenv import load_dotenv
from locust import User, between, events
from psycopg_pool import ConnectionPool

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

load_dotenv(dotenv_path=ROOT_DIR / ".env", override=False)

from loadtest.data_pools import OlistDataPool, get_zipf_alpha  # noqa: E402

# Aktifkan profil lonjakan hanya bila LOCUST_USE_SHAPE=1 (default: 1)
if os.getenv("LOCUST_USE_SHAPE", "1") == "1":
    from loadtest.shape import FlashSaleShape  # noqa: F401


def _build_conninfo(port: int) -> str:
    host = os.getenv("PG_HOST", "127.0.0.1")
    dbname = os.getenv("PG_DB", "olist")
    user = os.getenv("PG_SUPERUSER", "postgres")
    password = os.getenv("PG_SUPERUSER_PASSWORD", "postgres_bds_pass")
    return (
        f"host={host} port={port} dbname={dbname} user={user} password={password} "
        "connect_timeout=3 options='-c statement_timeout=10000'"
    )


_READ_POOL: ConnectionPool | None = None
_WRITE_POOL: ConnectionPool | None = None
_DATA_POOL: OlistDataPool | None = None


@events.test_start.add_listener
def on_test_start(environment, **_kwargs) -> None:
    """Inisialisasi pool koneksi PostgreSQL dan pool ID Olist saat uji dimulai."""
    global _READ_POOL, _WRITE_POOL, _DATA_POOL

    write_port = int(os.getenv("HAPROXY_WRITE_PORT", "5000"))
    # LOCUST_READ_PORT dapat ditimpa ke 5000 pada eksperimen E1 (baca ke primary saja)
    read_port = int(os.getenv("LOCUST_READ_PORT", os.getenv("HAPROXY_READ_PORT", "5001")))
    pool_min = int(os.getenv("DB_POOL_MIN", "4"))
    pool_max = int(os.getenv("DB_POOL_MAX", "40"))

    _DATA_POOL = OlistDataPool(_build_conninfo(write_port), zipf_alpha=get_zipf_alpha())
    _READ_POOL = ConnectionPool(
        conninfo=_build_conninfo(read_port),
        min_size=pool_min,
        max_size=pool_max,
        open=True,
        timeout=5.0,
    )
    _WRITE_POOL = ConnectionPool(
        conninfo=_build_conninfo(write_port),
        min_size=min(pool_min, 2),
        max_size=max(pool_min, pool_max // 2),
        open=True,
        timeout=5.0,
    )


@events.test_stop.add_listener
def on_test_stop(environment, **_kwargs) -> None:
    """Tutup seluruh pool koneksi dengan rapi setelah uji selesai."""
    global _READ_POOL, _WRITE_POOL
    if _READ_POOL is not None:
        _READ_POOL.close()
        _READ_POOL = None
    if _WRITE_POOL is not None:
        _WRITE_POOL.close()
        _WRITE_POOL = None


def _run_op(environment, req_type: str, name: str, fn) -> None:
    """Jalankan satu operasi database dan laporkan metrik waktu respons ke Locust."""
    t0 = time.perf_counter()
    exc: Exception | None = None
    resp_len = 0
    try:
        resp_len = fn()
    except Exception as err:
        exc = err
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    environment.events.request.fire(
        request_type=req_type,
        name=name,
        response_time=elapsed_ms,
        response_length=resp_len,
        exception=exc,
    )


def _op_product_detail() -> int:
    pid = _DATA_POOL.sample_product_id()
    with _READ_POOL.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.product_id, p.product_category_name, ct.product_category_name_english,
                       p.product_weight_g, p.stock
                FROM products p
                LEFT JOIN category_translation ct
                  ON ct.product_category_name = p.product_category_name
                WHERE p.product_id = %s;
                """,
                (pid,),
            )
            row = cur.fetchone()
            return 1 if row else 0


def _op_product_list() -> int:
    cat = _DATA_POOL.sample_category()
    with _READ_POOL.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT product_id, product_category_name, stock, product_photos_qty
                FROM products
                WHERE product_category_name = %s
                ORDER BY stock DESC
                LIMIT 20;
                """,
                (cat,),
            )
            return len(cur.fetchall())


def _op_order_history() -> int:
    cid = _DATA_POOL.sample_customer_id()
    with _READ_POOL.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT o.order_id, o.order_status, o.order_purchase_timestamp,
                       oi.order_item_id, p.product_category_name, oi.price
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                JOIN products p ON p.product_id = oi.product_id
                WHERE o.customer_id = %s
                ORDER BY o.order_purchase_timestamp DESC NULLS LAST
                LIMIT 20;
                """,
                (cid,),
            )
            return len(cur.fetchall())


def _op_sales_report() -> int:
    with _READ_POOL.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COALESCE(p.product_category_name, 'uncategorized') AS category,
                       COUNT(*) AS items_sold,
                       ROUND(SUM(oi.price), 2) AS total_revenue
                FROM order_items oi
                JOIN products p ON p.product_id = oi.product_id
                GROUP BY p.product_category_name
                ORDER BY total_revenue DESC NULLS LAST
                LIMIT 15;
                """
            )
            return len(cur.fetchall())


def _op_checkout() -> int:
    order_id = _DATA_POOL.generate_order_id()
    cid = _DATA_POOL.sample_customer_id()
    n_items = random.randint(1, 3)
    # Urutkan product_id untuk mencegah deadlock saat transaksi paralel memperbarui stok
    pids = sorted({_DATA_POOL.sample_product_id() for _ in range(n_items)})
    items = []
    total_val = 0.0
    for idx, pid in enumerate(pids, start=1):
        sid = _DATA_POOL.sample_seller_id()
        price = round(random.uniform(15.0, 350.0), 2)
        freight = round(random.uniform(8.0, 45.0), 2)
        total_val += price + freight
        items.append((order_id, idx, pid, sid, price, freight))

    with _WRITE_POOL.connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO orders (order_id, customer_id, order_status, order_purchase_timestamp)
                    VALUES (%s, %s, 'processing', now());
                    """,
                    (order_id, cid),
                )
                for item in items:
                    cur.execute(
                        """
                        INSERT INTO order_items (
                            order_id, order_item_id, product_id, seller_id,
                            shipping_limit_date, price, freight_value
                        )
                        VALUES (%s, %s, %s, %s, now() + interval '3 days', %s, %s);
                        """,
                        item,
                    )
                    cur.execute(
                        "UPDATE products SET stock = GREATEST(stock - 1, 0) WHERE product_id = %s;",
                        (item[2],),
                    )
                cur.execute(
                    """
                    INSERT INTO order_payments (
                        order_id, payment_sequential, payment_type,
                        payment_installments, payment_value
                    )
                    VALUES (%s, 1, 'credit_card', 1, %s);
                    """,
                    (order_id, round(total_val, 2)),
                )
    return len(items)


def _op_stock_update() -> int:
    pid = _DATA_POOL.sample_product_id()
    restock = random.randint(5, 30)
    with _WRITE_POOL.connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE products SET stock = stock + %s WHERE product_id = %s;",
                    (restock, pid),
                )
    return 1


def _build_weighted_tasks() -> list[tuple[str, str, object]]:
    """Bangun daftar operasi berdasarkan bobot .env (operasi berbobot 0 dilewati)."""
    specs = [
        ("READ", "product_detail", _op_product_detail, int(os.getenv("WEIGHT_PRODUCT_DETAIL", "45"))),
        ("READ", "product_list", _op_product_list, int(os.getenv("WEIGHT_PRODUCT_LIST", "25"))),
        ("READ", "order_history", _op_order_history, int(os.getenv("WEIGHT_ORDER_HISTORY", "15"))),
        ("READ", "sales_report", _op_sales_report, int(os.getenv("WEIGHT_SALES_REPORT", "5"))),
        ("WRITE", "checkout", _op_checkout, int(os.getenv("WEIGHT_CHECKOUT", "7"))),
        ("WRITE", "stock_update", _op_stock_update, int(os.getenv("WEIGHT_STOCK_UPDATE", "3"))),
    ]
    weighted: list[tuple[str, str, object]] = []
    for req_type, name, fn, weight in specs:
        if weight > 0:
            weighted.extend([(req_type, name, fn)] * weight)
    if not weighted:
        raise ValueError("Total bobot operasi Locust harus lebih besar dari 0.")
    return weighted


_WEIGHTED_TASKS = _build_weighted_tasks()


class FlashSaleUser(User):
    """Pengguna virtual simulasi transaksi flash sale e-commerce."""

    wait_time = between(0.05, 0.25)

    def on_start(self) -> None:
        self._tasks = _WEIGHTED_TASKS

    def run_workload(self) -> None:
        req_type, name, fn = random.choice(self._tasks)
        _run_op(self.environment, req_type, name, fn)

    tasks = [run_workload]
