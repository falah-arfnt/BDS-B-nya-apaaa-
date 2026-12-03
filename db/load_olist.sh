#!/usr/bin/env bash
# ==============================================================================
# Skrip Import Dataset Olist ke PostgreSQL (Fase 1)
# Dijalankan di dalam container PostgreSQL yang memiliki akses ke /data/raw dan /db.
# Contoh: docker compose exec -T pg-temp bash /db/load_olist.sh
# ==============================================================================
set -euo pipefail

PGHOST="${PGHOST:-}"
PGPORT="${PGPORT:-5432}"
PGUSER="${PGUSER:-postgres}"
PGDATABASE="${PGDATABASE:-olist}"
DATA_DIR="${DATA_DIR:-/data/raw}"
DB_DIR="${DB_DIR:-/db}"

if [ -n "${POSTGRES_PASSWORD:-}" ] && [ -z "${PGPASSWORD:-}" ]; then
  export PGPASSWORD="${POSTGRES_PASSWORD}"
fi

HOST_OPT=""
if [ -n "${PGHOST}" ]; then
  HOST_OPT="-h ${PGHOST} -p ${PGPORT}"
fi

PSQL_ADMIN="psql -v ON_ERROR_STOP=1 ${HOST_OPT} -U ${PGUSER} -d postgres"
PSQL="psql -v ON_ERROR_STOP=1 ${HOST_OPT} -U ${PGUSER} -d ${PGDATABASE}"

# Buat database target jika belum ada (mis. pada klaster Patroni baru)
DB_EXISTS=$(${PSQL_ADMIN} -tAc "SELECT 1 FROM pg_database WHERE datname='${PGDATABASE}'")
if [ "${DB_EXISTS}" != "1" ]; then
  echo "[0/5] Membuat database ${PGDATABASE} ..."
  ${PSQL_ADMIN} -c "CREATE DATABASE ${PGDATABASE} ENCODING 'UTF8';"
fi

echo "[1/5] Membuat skema tabel dari ${DB_DIR}/schema.sql ..."
${PSQL} -f "${DB_DIR}/schema.sql"

echo "[2/5] Mengimpor 9 berkas CSV Olist dengan COPY (UTF-8) ..."
${PSQL} <<SQL
SET client_encoding = 'UTF8';

\copy customers FROM '${DATA_DIR}/olist_customers_dataset.csv' WITH (FORMAT csv, HEADER true, NULL '', ENCODING 'UTF8')
\copy sellers FROM '${DATA_DIR}/olist_sellers_dataset.csv' WITH (FORMAT csv, HEADER true, NULL '', ENCODING 'UTF8')
\copy category_translation FROM '${DATA_DIR}/product_category_name_translation.csv' WITH (FORMAT csv, HEADER true, NULL '', ENCODING 'UTF8')
\copy products (product_id, product_category_name, product_name_lenght, product_description_lenght, product_photos_qty, product_weight_g, product_length_cm, product_height_cm, product_width_cm) FROM '${DATA_DIR}/olist_products_dataset.csv' WITH (FORMAT csv, HEADER true, NULL '', ENCODING 'UTF8')
\copy orders FROM '${DATA_DIR}/olist_orders_dataset.csv' WITH (FORMAT csv, HEADER true, NULL '', ENCODING 'UTF8')
\copy order_items FROM '${DATA_DIR}/olist_order_items_dataset.csv' WITH (FORMAT csv, HEADER true, NULL '', ENCODING 'UTF8')
\copy order_payments FROM '${DATA_DIR}/olist_order_payments_dataset.csv' WITH (FORMAT csv, HEADER true, NULL '', ENCODING 'UTF8')
\copy order_reviews (review_id, order_id, review_score, review_comment_title, review_comment_message, review_creation_date, review_answer_timestamp) FROM '${DATA_DIR}/olist_order_reviews_dataset.csv' WITH (FORMAT csv, HEADER true, NULL '', ENCODING 'UTF8')
\copy geolocation (geolocation_zip_code_prefix, geolocation_lat, geolocation_lng, geolocation_city, geolocation_state) FROM '${DATA_DIR}/olist_geolocation_dataset.csv' WITH (FORMAT csv, HEADER true, NULL '', ENCODING 'UTF8')
SQL

echo "[3/5] Membersihkan data dan mengisi stok sintetis (${DB_DIR}/clean.sql) ..."
${PSQL} -f "${DB_DIR}/clean.sql"

echo "[4/5] Membuat indeks (${DB_DIR}/indexes.sql) dan ANALYZE ..."
${PSQL} -f "${DB_DIR}/indexes.sql"
${PSQL} -c "ANALYZE;"

echo "[5/5] Verifikasi jumlah baris dan query contoh ..."
${PSQL} -f "${DB_DIR}/verify_fase1.sql"

echo "Import dan verifikasi Fase 1 selesai."
