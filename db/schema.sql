-- ==============================================================================
-- Skema Basis Data Olist Brazilian E-Commerce + Tabel Eksperimen
-- Mengikuti spesifikasi Bagian 6.2 PROJECT_SPEC.md
-- ==============================================================================

DROP TABLE IF EXISTS heartbeat CASCADE;
DROP TABLE IF EXISTS products_stock_baseline CASCADE;
DROP TABLE IF EXISTS order_reviews CASCADE;
DROP TABLE IF EXISTS order_payments CASCADE;
DROP TABLE IF EXISTS order_items CASCADE;
DROP TABLE IF EXISTS orders CASCADE;
DROP TABLE IF EXISTS products CASCADE;
DROP TABLE IF EXISTS category_translation CASCADE;
DROP TABLE IF EXISTS sellers CASCADE;
DROP TABLE IF EXISTS customers CASCADE;
DROP TABLE IF EXISTS geolocation CASCADE;

CREATE TABLE customers (
  customer_id varchar(32) PRIMARY KEY,
  customer_unique_id varchar(32) NOT NULL,
  customer_zip_code_prefix varchar(5),
  customer_city text,
  customer_state char(2)
);

CREATE TABLE sellers (
  seller_id varchar(32) PRIMARY KEY,
  seller_zip_code_prefix varchar(5),
  seller_city text,
  seller_state char(2)
);

CREATE TABLE category_translation (
  product_category_name text PRIMARY KEY,
  product_category_name_english text
);

CREATE TABLE products (
  product_id varchar(32) PRIMARY KEY,
  product_category_name text,
  -- Nama kolom mengikuti penulisan asli pada berkas CSV Olist
  product_name_lenght int,
  product_description_lenght int,
  product_photos_qty int,
  product_weight_g int,
  product_length_cm int,
  product_height_cm int,
  product_width_cm int,
  stock int NOT NULL DEFAULT 0          -- kolom sintetis, bukan dari Olist
);

CREATE TABLE orders (
  order_id varchar(32) PRIMARY KEY,
  customer_id varchar(32) NOT NULL REFERENCES customers(customer_id),
  order_status text,
  order_purchase_timestamp timestamp,
  order_approved_at timestamp,
  order_delivered_carrier_date timestamp,
  order_delivered_customer_date timestamp,
  order_estimated_delivery_date timestamp
);

CREATE TABLE order_items (
  order_id varchar(32) REFERENCES orders(order_id),
  order_item_id int,
  product_id varchar(32) REFERENCES products(product_id),
  seller_id varchar(32) REFERENCES sellers(seller_id),
  shipping_limit_date timestamp,
  price numeric(10,2),
  freight_value numeric(10,2),
  PRIMARY KEY (order_id, order_item_id)
);

CREATE TABLE order_payments (
  order_id varchar(32) REFERENCES orders(order_id),
  payment_sequential int,
  payment_type text,
  payment_installments int,
  payment_value numeric(10,2),
  PRIMARY KEY (order_id, payment_sequential)
);

CREATE TABLE order_reviews (
  id bigserial PRIMARY KEY,              -- review_id di data asli tidak unik
  review_id varchar(32),
  order_id varchar(32) REFERENCES orders(order_id),
  review_score int,
  review_comment_title text,
  review_comment_message text,
  review_creation_date timestamp,
  review_answer_timestamp timestamp
);

CREATE TABLE geolocation (
  id bigserial PRIMARY KEY,              -- data asli penuh duplikat dan tanpa kunci
  geolocation_zip_code_prefix varchar(5),
  geolocation_lat double precision,
  geolocation_lng double precision,
  geolocation_city text,
  geolocation_state char(2)
);

-- Tabel khusus eksperimen (probe heartbeat & baseline stok untuk reset)
CREATE TABLE heartbeat (
  id bigserial PRIMARY KEY,
  probe_id text NOT NULL,
  client_ts timestamptz NOT NULL,
  server_ts timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE products_stock_baseline AS
  SELECT product_id, stock FROM products WHERE false;
