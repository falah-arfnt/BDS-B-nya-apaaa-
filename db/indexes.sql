-- ==============================================================================
-- Indeks untuk mempercepat query baca pada beban kerja flash sale
-- Mengikuti spesifikasi Bagian 6.3 PROJECT_SPEC.md
-- ==============================================================================

CREATE INDEX IF NOT EXISTS idx_orders_customer_id
  ON orders (customer_id);

CREATE INDEX IF NOT EXISTS idx_orders_purchase_ts
  ON orders (order_purchase_timestamp);

CREATE INDEX IF NOT EXISTS idx_order_items_product_id
  ON order_items (product_id);

CREATE INDEX IF NOT EXISTS idx_order_items_seller_id
  ON order_items (seller_id);

CREATE INDEX IF NOT EXISTS idx_order_reviews_order_id
  ON order_reviews (order_id);

CREATE INDEX IF NOT EXISTS idx_products_category_name
  ON products (product_category_name);

CREATE INDEX IF NOT EXISTS idx_geolocation_zip_prefix
  ON geolocation (geolocation_zip_code_prefix);
