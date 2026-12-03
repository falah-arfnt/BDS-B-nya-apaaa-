-- ==============================================================================
-- Reset data uji beban antar-run eksperimen (Bagian 6.5 PROJECT_SPEC.md)
-- Menghapus transaksi sintetis ('lt%') dan heartbeat, lalu mengembalikan stok.
-- ==============================================================================

BEGIN;
DELETE FROM order_items WHERE order_id LIKE 'lt%';
DELETE FROM order_payments WHERE order_id LIKE 'lt%';
DELETE FROM order_reviews WHERE order_id LIKE 'lt%';
DELETE FROM orders WHERE order_id LIKE 'lt%';
TRUNCATE TABLE heartbeat RESTART IDENTITY;

UPDATE products p
SET stock = b.stock
FROM products_stock_baseline b
WHERE p.product_id = b.product_id;
COMMIT;
