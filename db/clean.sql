-- ==============================================================================
-- Pembersihan data Olist & pengisian stok sintetis (Bagian 6.4 PROJECT_SPEC.md)
-- ==============================================================================

-- 1. Ubah teks kosong atau spasi saja pada ulasan menjadi NULL
UPDATE order_reviews
SET
  review_comment_title   = NULLIF(btrim(review_comment_title), ''),
  review_comment_message = NULLIF(btrim(review_comment_message), '')
WHERE
  review_comment_title IS NOT NULL
  OR review_comment_message IS NOT NULL;

-- 2. Rapikan spasi berlebih pada nama kategori produk
UPDATE products
SET product_category_name = NULLIF(btrim(product_category_name), '')
WHERE product_category_name IS NOT NULL;

-- 3. Isi stok sintetis acak 50..500 dengan seed tetap (42 -> setseed(0.42))
--    Diurutkan berdasarkan product_id agar hasil deterministik.
BEGIN;
SELECT setseed(0.42);
WITH seeded AS (
  SELECT
    product_id,
    (50 + floor(random() * 451))::int AS init_stock
  FROM products
  ORDER BY product_id
)
UPDATE products p
SET stock = s.init_stock
FROM seeded s
WHERE p.product_id = s.product_id;

-- 4. Simpan salinan stok awal ke products_stock_baseline untuk reset antar-run
TRUNCATE TABLE products_stock_baseline;
INSERT INTO products_stock_baseline (product_id, stock)
SELECT product_id, stock
FROM products;
COMMIT;
