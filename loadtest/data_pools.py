"""Pool data Olist untuk generator beban Locust (produk Zipf, pelanggan, penjual, kategori)."""

from bisect import bisect_left
import os
import random
import uuid
import psycopg


class OlistDataPool:
    """Menyimpan daftar ID dari tabel Olist dengan sampling Zipf untuk product_id."""

    def __init__(self, conninfo: str, zipf_alpha: float = 1.5) -> None:
        self.zipf_alpha = zipf_alpha
        self.product_ids: list[str] = []
        self.product_cdf: list[float] = []
        self.customer_ids: list[str] = []
        self.seller_ids: list[str] = []
        self.categories: list[str] = []
        self._load(conninfo)

    def _load(self, conninfo: str) -> None:
        with psycopg.connect(conninfo, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT product_id FROM products ORDER BY product_id;")
                self.product_ids = [row[0] for row in cur.fetchall()]

                cur.execute("SELECT customer_id FROM customers;")
                self.customer_ids = [row[0] for row in cur.fetchall()]

                cur.execute("SELECT seller_id FROM sellers;")
                self.seller_ids = [row[0] for row in cur.fetchall()]

                cur.execute("SELECT product_category_name FROM category_translation ORDER BY 1;")
                self.categories = [row[0] for row in cur.fetchall()]

        if not self.product_ids or not self.customer_ids or not self.seller_ids or not self.categories:
            raise RuntimeError("Pool data Olist kosong. Pastikan Fase 1 & Fase 2 sudah dijalankan.")

        # Bangun CDF Zipf agar produk populer flash sale lebih sering dipilih (O(log N) per sample)
        weights = [1.0 / ((rank + 1) ** self.zipf_alpha) for rank in range(len(self.product_ids))]
        total = sum(weights)
        cdf: list[float] = []
        acc = 0.0
        for w in weights:
            acc += w / total
            cdf.append(acc)
        cdf[-1] = 1.0
        self.product_cdf = cdf

    def sample_product_id(self) -> str:
        """Ambil satu product_id secara Zipf (sebagian kecil produk dominan)."""
        r = random.random()
        idx = bisect_left(self.product_cdf, r)
        if idx >= len(self.product_ids):
            idx = len(self.product_ids) - 1
        return self.product_ids[idx]

    def sample_customer_id(self) -> str:
        """Ambil satu customer_id acak seragam."""
        return random.choice(self.customer_ids)

    def sample_seller_id(self) -> str:
        """Ambil satu seller_id acak seragam."""
        return random.choice(self.seller_ids)

    def sample_category(self) -> str:
        """Ambil satu kategori produk acak."""
        return random.choice(self.categories)

    @staticmethod
    def generate_order_id() -> str:
        """Bangkitkan order_id sintetis berformat 'lt' + 30 karakter heksadesimal."""
        return f"lt{uuid.uuid4().hex[:30]}"


def get_zipf_alpha() -> float:
    return float(os.getenv("ZIPF_ALPHA", "1.5"))
