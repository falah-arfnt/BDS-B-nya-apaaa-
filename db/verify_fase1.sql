-- ==============================================================================
-- Verifikasi Fase 1: Jumlah baris tiap tabel dan query contoh join
-- ==============================================================================

SELECT 'customers' AS tabel, COUNT(*) AS jumlah_baris FROM customers
UNION ALL
SELECT 'sellers', COUNT(*) FROM sellers
UNION ALL
SELECT 'category_translation', COUNT(*) FROM category_translation
UNION ALL
SELECT 'products', COUNT(*) FROM products
UNION ALL
SELECT 'orders', COUNT(*) FROM orders
UNION ALL
SELECT 'order_items', COUNT(*) FROM order_items
UNION ALL
SELECT 'order_payments', COUNT(*) FROM order_payments
UNION ALL
SELECT 'order_reviews', COUNT(*) FROM order_reviews
UNION ALL
SELECT 'geolocation', COUNT(*) FROM geolocation
UNION ALL
SELECT 'products_stock_baseline', COUNT(*) FROM products_stock_baseline
ORDER BY tabel;

-- Verifikasi rentang stok sintetis (harus di antara 50 dan 500)
SELECT
  MIN(stock) AS min_stock,
  MAX(stock) AS max_stock,
  ROUND(AVG(stock), 2) AS avg_stock
FROM products;

-- Query contoh: join orders, order_items, dan products
SELECT
  o.order_id,
  o.order_status,
  p.product_category_name,
  oi.price,
  p.stock
FROM orders o
JOIN order_items oi ON oi.order_id = o.order_id
JOIN products p ON p.product_id = oi.product_id
ORDER BY o.order_purchase_timestamp DESC NULLS LAST
LIMIT 5;
