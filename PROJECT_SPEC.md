# PROJECT_SPEC.md: Project Big Data Storage (Distributed SQL)

Dokumen ini adalah spesifikasi tunggal proyek. AI agent wajib membacanya sampai selesai sebelum menulis kode apa pun.

---

## 0. Aturan Kerja untuk AI Agent

1. Kerjakan **satu fase per permintaan** (lihat Bagian 7). Setelah satu fase selesai, berhenti, tampilkan ringkasan hasil dan perintah verifikasi, lalu tunggu instruksi berikutnya.
2. Jangan mengubah keputusan teknis di Bagian 3 tanpa persetujuan eksplisit dari pengguna.
3. Semua versi image Docker dan library di-pin (tidak memakai `latest`).
4. Semua parameter yang bisa berubah (port, batas resource, jumlah user) disimpan di `.env`, tidak ditulis keras di kode.
5. Komentar kode dan README ditulis dalam **bahasa Indonesia yang singkat dan jelas**. Pengguna harus bisa menjelaskan setiap baris konfigurasi saat sesi tanya jawab individu.
6. Catat setiap keputusan desain beserta alasannya di `docs/DECISIONS.md` (format: keputusan, alternatif yang dipertimbangkan, alasan).
7. **Jangan menulis isi laporan.** Tugas agent terbatas pada kode, konfigurasi, data hasil eksperimen, tabel, dan grafik. Laporan ditulis sendiri oleh pengguna.
8. Lingkungan target: Docker Desktop (Windows dengan WSL2) atau Linux. Gunakan `docker compose` (v2), akhir baris `LF` untuk semua file `.sh` (tambahkan `.gitattributes`), dan hindari perintah yang hanya berjalan di satu sistem operasi.
9. Jika ada informasi yang kurang atau ambigu, ajukan satu pertanyaan singkat sebelum melanjutkan, bukan menebak.

---

## 1. Konteks

- **Mata kuliah:** Big Data Storage, S1 Sains Data, Fakultas Teknologi Informasi dan Sains Data.
- **Topik yang dipilih:** Distributed SQL, yaitu replication dan high availability dengan HAProxy, minimal 5 replica, minimal 100.000 data.
- **Tema:** performa dan high availability PostgreSQL pada skenario **flash sale e-commerce**.
- **Dataset:** Olist Brazilian E-Commerce Public Dataset (Kaggle), sekitar 100 ribu order, 9 file CSV.
- **Yang dikumpulkan:** konfigurasi Docker, kode program, laporan PDF, dan file presentasi.

### Eksperimen dan metrik yang diwajibkan dosen

| Eksperimen | Metrik |
|---|---|
| Primary vs read replica | Read latency dan throughput |
| Jumlah read replica aktif | Throughput dan resource usage |
| Replication | Replication lag |
| Primary failure | Failover time dan request failure rate |
| Replica failure | Availability dan latency |
| Recovery | Recovery time serta status sinkronisasi |

---

## 2. Tujuan Penelitian

- Penelitian ini membangun cluster PostgreSQL dengan 1 primary dan 5 read replica yang diakses melalui HAProxy.
- Penelitian ini mengukur pengaruh read replica terhadap latency dan throughput pada beban baca tinggi.
- Penelitian ini mengukur replication lag pada berbagai tingkat beban tulis.
- Penelitian ini mengukur failover time, request failure rate, dan recovery time saat primary atau replica gagal.
- Seluruh eksperimen berjalan pada dataset Olist dengan pola beban flash sale yang disimulasikan.

---

## 3. Keputusan Teknis (Tetap)

| Komponen | Pilihan | Catatan |
|---|---|---|
| Database | PostgreSQL 16 (image resmi, tag di-pin) | Streaming replication asinkron |
| Manajemen HA | Patroni + etcd (1 node etcd) | Failover otomatis, `use_pg_rewind: true`, `wal_log_hints: on` |
| Load balancer | HAProxy 2.x | Port 5000 untuk tulis, 5001 untuk baca, 7000 untuk stats, admin socket aktif |
| Generator beban | Locust (Python 3.11) | Klien database memakai `psycopg` v3 dengan connection pool |
| Monitoring | Skrip sampler Python yang menulis CSV | Prometheus dan Grafana opsional, tidak wajib |
| Orkestrasi | Docker Compose | 6 node PostgreSQL + etcd + HAProxy |
| Analisis | pandas dan matplotlib | Menghasilkan tabel CSV dan grafik PNG |
| Batas resource | Per container PostgreSQL: `cpus` dan `mem_limit` dari `.env` | Default awal 1.0 CPU dan 512 MB, bisa diturunkan untuk laptop 8 GB |

Catatan: jika Patroni terlalu rumit untuk dijalankan di lingkungan pengguna, fallback-nya adalah streaming replication manual dengan `pg_basebackup`, dengan konsekuensi failover dilakukan manual (promote replica) dan failover time dicatat sebagai keterbatasan. Fallback hanya dipakai setelah pengguna menyetujui.

---

## 4. Arsitektur

```
                 Locust (generator beban)
                          |
                       HAProxy
        +-----------------+------------------+
        | :5000 (tulis)                      | :5001 (baca, roundrobin)
        v                                    v
   Node leader  <--- streaming replication ---> 5 node replica
   (Patroni)                                   (Patroni)
        \_______________ etcd (konsensus) _______________/
```

- Node bernama `pg1` sampai `pg6`. Leader awal bisa berpindah setelah failover.
- HAProxy memakai health check REST Patroni pada port 8008: backend tulis memeriksa `/primary`, backend baca memeriksa `/replica`.
- Parameter `inter`, `fall`, dan `rise` pada HAProxy memengaruhi failover time. Nilainya dicatat di `docs/DECISIONS.md` dan dijadikan parameter di `.env`.

---

## 5. Struktur Repositori

```
bds-distributed-sql/
├── PROJECT_SPEC.md
├── README.md                  # cara menjalankan dari nol
├── docker-compose.yml
├── .env                       # parameter yang bisa diubah
├── .gitattributes
├── docs/
│   └── DECISIONS.md
├── docker/
│   └── patroni/               # Dockerfile, template patroni.yml, entrypoint
├── haproxy/
│   └── haproxy.cfg
├── db/
│   ├── schema.sql
│   ├── indexes.sql
│   ├── load_olist.sh          # import CSV dengan COPY
│   ├── clean.sql
│   └── reset_loadtest_data.sql
├── data/
│   └── raw/                   # CSV Olist (tidak di-commit)
├── loadtest/
│   ├── locustfile.py
│   ├── shape.py               # profil lonjakan trafik
│   └── data_pools.py          # pool ID dari data Olist
├── monitoring/
│   ├── sample_lag.py          # pg_stat_replication tiap 1 detik
│   ├── sample_stats.py        # docker stats tiap 2 detik
│   └── probe.py               # heartbeat tulis dan baca tiap 100 ms
├── experiments/
│   ├── run_e1.sh ... run_e6.sh
│   └── common.sh
├── analysis/
│   └── analyze.py             # hasil mentah -> tabel dan grafik
├── scripts/
│   └── collect_env_info.sh    # spesifikasi mesin dan versi image
└── results/
    ├── raw/                   # per eksperimen dan per run
    ├── tables/
    └── figures/
```

---

## 6. Data (Olist)

### 6.1 Sumber dan tabel

Unduh dari Kaggle (Brazilian E-Commerce Public Dataset by Olist). Lisensi CC BY-NC-SA 4.0, wajib disitasi di laporan.

| File CSV | Tabel | Perkiraan baris |
|---|---|---|
| olist_customers_dataset | `customers` | 99.441 |
| olist_orders_dataset | `orders` | 99.441 |
| olist_order_items_dataset | `order_items` | 112.650 |
| olist_order_payments_dataset | `order_payments` | 103.886 |
| olist_order_reviews_dataset | `order_reviews` | 99.224 |
| olist_products_dataset | `products` | 32.951 |
| olist_sellers_dataset | `sellers` | 3.095 |
| olist_geolocation_dataset | `geolocation` | 1.000.163 |
| product_category_name_translation | `category_translation` | 71 |

Jumlah di atas hanya perkiraan. Agent wajib menjalankan `COUNT(*)` setelah import dan melaporkan jumlah aktual.

### 6.2 Skema (`db/schema.sql`)

```sql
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

-- Tabel khusus eksperimen
CREATE TABLE heartbeat (
  id bigserial PRIMARY KEY,
  probe_id text NOT NULL,
  client_ts timestamptz NOT NULL,
  server_ts timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE products_stock_baseline AS SELECT product_id, stock FROM products WHERE false;
```

Nama kolom `product_name_lenght` dan `product_description_lenght` sengaja mengikuti penulisan asli di CSV (ada salah ketik dari sumbernya).

### 6.3 Index (`db/indexes.sql`)

`orders(customer_id)`, `orders(order_purchase_timestamp)`, `order_items(product_id)`, `order_items(seller_id)`, `order_reviews(order_id)`, `products(product_category_name)`, `geolocation(geolocation_zip_code_prefix)`.

### 6.4 Pembersihan dan data sintetis

- Kolom timestamp kosong dibiarkan `NULL`. Teks kosong pada review dijadikan `NULL`.
- Pastikan encoding UTF-8 saat import.
- Kolom `stock` diisi acak 50 sampai 500 dengan seed tetap (42), lalu salin ke `products_stock_baseline`.
- Semua langkah pembersihan ditulis di `db/clean.sql` dan dijelaskan di `docs/DECISIONS.md`.

### 6.5 Reset antar-run

`db/reset_loadtest_data.sql` menghapus semua baris yang dibuat saat uji beban (`order_id` berawalan `lt`, baris `heartbeat`), lalu mengembalikan `stock` dari `products_stock_baseline`. Setiap run eksperimen dimulai dari kondisi data yang identik.

---

## 7. Fase Kerja

Kerjakan berurutan. Setiap fase punya kriteria selesai yang harus terverifikasi sebelum lanjut.

### Fase 0: Kerangka repositori
- Buat struktur folder (Bagian 5), `.env` berisi semua parameter, `.gitattributes`, README awal.
- **Selesai jika:** `docker compose config` valid tanpa error.

### Fase 1: Data
- Buat skema, import CSV dengan `COPY` ke satu PostgreSQL sementara, bersihkan, tambah indeks, isi `stock`.
- **Selesai jika:** jumlah baris tiap tabel dilaporkan, `orders` dan `order_items` di atas 100.000, dan query contoh (join `orders`, `order_items`, `products`) berjalan.

### Fase 2: Cluster Patroni
- Bangun 6 node PostgreSQL + etcd dengan Patroni. Data dari Fase 1 dimuat ke leader dan tereplikasi.
- **Selesai jika:** `patronictl list` menunjukkan 1 Leader dan 5 Replica, `pg_stat_replication` di leader menunjukkan 5 baris dengan `state = streaming`, dan jumlah baris `orders` sama di semua node.

### Fase 3: HAProxy
- Tulis `haproxy.cfg` sesuai Bagian 4, termasuk admin socket dan halaman stats.
- **Selesai jika:** koneksi ke port 5000 selalu mendarat di leader (`SELECT pg_is_in_recovery()` = false), koneksi ke port 5001 bergantian ke replica (`pg_is_in_recovery()` = true), dan bukti pembagian beban ditampilkan.

### Fase 4: Sampler dan probe
- `sample_lag.py`, `sample_stats.py`, `probe.py` menulis CSV sesuai Bagian 10.
- **Selesai jika:** ketiganya berjalan 60 detik dan menghasilkan CSV yang terbaca.

### Fase 5: Beban kerja Locust
- Implementasikan operasi dan profil beban di Bagian 8.
- **Selesai jika:** uji singkat 2 menit (20 user) berjalan, ada hasil `locust_stats.csv`, dan tidak ada error koneksi.

### Fase 6: Eksperimen E1 sampai E6
- Satu skrip per eksperimen (Bagian 9), tiap skenario diulang 3 kali, hasil mentah disimpan terpisah per run.
- **Selesai jika:** semua `results/raw/` terisi dan konsisten dengan format di Bagian 10.

### Fase 7: Analisis
- `analyze.py` menghasilkan satu tabel CSV dan satu grafik PNG per eksperimen (rata-rata dan simpangan baku dari 3 run).
- **Selesai jika:** semua tabel dan grafik tersimpan di `results/tables/` dan `results/figures/` dengan penamaan `tbl_e1.csv`, `fig_e1_latency.png`, dan seterusnya.

### Fase 8: Pengemasan
- Lengkapi README (cara menjalankan dari nol), jalankan `collect_env_info.sh`, rapikan `docs/DECISIONS.md`.
- **Selesai jika:** pengguna bisa menjalankan seluruh proyek dari repositori bersih hanya dengan mengikuti README.

---

## 8. Spesifikasi Beban Kerja (Locust)

### 8.1 Operasi

| Operasi | Bobot | Tipe | Port | Deskripsi |
|---|---|---|---|---|
| `product_detail` | 45% | Baca | 5001 | Detail produk berdasarkan `product_id` |
| `product_list` | 25% | Baca | 5001 | Daftar produk per kategori, dengan `LIMIT` |
| `order_history` | 15% | Baca | 5001 | Riwayat order pelanggan (join `orders`, `order_items`, `products`) |
| `sales_report` | 5% | Baca | 5001 | Agregasi penjualan per kategori (query berat) |
| `checkout` | 7% | Tulis | 5000 | Satu transaksi: insert `orders`, 1 sampai 3 `order_items`, `order_payments`, kurangi `stock` |
| `stock_update` | 3% | Tulis | 5000 | Tambah stok produk |

Bobot dibuat bisa diubah lewat `.env` (dipakai pada E3).

### 8.2 Pool data

- `product_id` diambil dari tabel `products` dengan distribusi Zipf (sebagian kecil produk dominan), sehingga mensimulasikan produk flash sale yang populer.
- `customer_id` diambil acak dari `customers`.
- Kategori diambil dari `category_translation`.
- `order_id` baru berformat `lt` + 30 karakter heksadesimal acak.

### 8.3 Profil lonjakan (`shape.py`)

| Tahap | Jumlah user | Durasi |
|---|---|---|
| Baseline | 20 | 120 detik |
| Ramp-up | 20 menjadi 300 | 60 detik |
| Spike | 500 | 180 detik |
| Recovery | 20 | 120 detik |

Semua jumlah user dikalikan faktor `LOAD_SCALE` dari `.env` (default 1.0, turunkan jika laptop kewalahan). Locust dan monitoring berbagi CPU yang sama dengan database, jadi catat `LOAD_SCALE` yang dipakai di setiap hasil. 60 detik pertama tiap run ditandai sebagai warm-up dan dikecualikan dari rata-rata.

---

## 9. Spesifikasi Eksperimen

Setiap skenario diulang **3 kali**. Setiap run diawali `reset_loadtest_data.sql` dan diakhiri dengan penyimpanan hasil mentah di `results/raw/<eksperimen>/<skenario>/run<n>/`.

| ID | Eksperimen | Variabel | Prosedur | Metrik |
|---|---|---|---|---|
| E1 | Primary vs read replica | Target baca: port 5000 (primary saja) vs port 5001 (5 replica) | Beban baca saja pada 100 dan 300 user | Latency (p50, p95, p99), throughput (request/detik) |
| E2 | Jumlah replica aktif | 1, 2, 3, 4, 5 replica aktif | Atur backend baca via admin socket HAProxy (`set server ... state maint/ready`), beban baca 300 user | Throughput, CPU dan memori per container |
| E3 | Replication lag | Rasio tulis 10%, 30%, 50% | Beban campuran 100 user, sampler lag tiap 1 detik | `write_lag`, `flush_lag`, `replay_lag` (rata-rata, p95, maksimum) |
| E4 | Primary failure | Mode: `docker stop` (graceful) dan `docker kill` (crash) | Pada menit ke-1 tahap Spike, matikan leader. Probe tulis jalan terus | Failover time, request failure rate, leader baru, jumlah heartbeat yang hilang |
| E5 | Replica failure | 1 replica mati, lalu 2 replica mati | Beban baca konstan 100 user, matikan replica di tengah run | Availability (rasio sukses), perubahan latency p95, waktu HAProxy menandai node down |
| E6 | Recovery | Node yang dimatikan di E4 dan E5 dinyalakan lagi | Pantau sampai node kembali sehat | Recovery time, status sinkronisasi |

Definisi pengukuran:

- **Failover time:** `t_write_sukses_pertama_setelah_stop` dikurangi `t_stop`, diukur oleh `probe.py` (tulis ke port 5000 tiap 100 ms).
- **Request failure rate:** request gagal dibagi total request pada jendela dari 10 detik sebelum `t_stop` sampai 30 detik setelah tulis pertama pulih.
- **Data loss:** jumlah heartbeat yang di-acknowledge klien dikurangi jumlah yang ada di leader baru.
- **Availability (E5):** request sukses dibagi total request selama kegagalan replica.
- **Recovery time:** dari node dinyalakan sampai Patroni melaporkan `running` sebagai replica **dan** `pg_stat_replication` menunjukkan `state = streaming` dengan `replay_lag` di bawah 1 detik.
- **Status sinkronisasi:** perbandingan `COUNT(*)` dan checksum sampel (misalnya `md5` agregat `order_id` terurut) antar-node.
- Setiap run mencatat: `LOAD_SCALE`, versi image, dan `cpus` serta `mem_limit` yang dipakai.

Opsional (hanya jika waktu cukup): ulangi E1 dengan data digandakan sampai sekitar 1 juta order untuk melihat pengaruh ukuran data.

---

## 10. Format Keluaran Data

Semua timestamp berupa epoch milidetik UTC.

| File | Kolom |
|---|---|
| `locust_stats.csv`, `locust_stats_history.csv` | Format bawaan Locust (`--csv`) |
| `lag.csv` | `ts, node, state, write_lag_ms, flush_lag_ms, replay_lag_ms, lsn_diff_bytes` |
| `docker_stats.csv` | `ts, container, cpu_pct, mem_mb` |
| `probe.csv` | `ts, kind (write/read), ok (0/1), latency_ms, error` |
| `events.csv` | `ts, event, detail` (contoh: `stop_leader`, `node_up`, `haproxy_down`) |
| `meta.json` | `experiment, scenario, run, load_scale, users, image_versions, cpus, mem_limit` |

---

## 11. Kerangka Laporan (Referensi, Ditulis oleh Pengguna)

Format laporan dari dosen: Cover, Daftar Isi, Daftar Tabel, Daftar Gambar (Times New Roman), lalu bab berikut. Agent tidak menulis isi bab. Tabel berikut hanya memetakan artefak repositori ke bagian laporan.

| Bagian laporan | Sumber dari repositori |
|---|---|
| BAB 1 Pendahuluan | Konteks Bagian 1 dan tujuan Bagian 2 |
| BAB 2 Tinjauan Pustaka | Referensi tentang streaming replication, Patroni, HAProxy, dan benchmarking database |
| BAB 3 Metodologi Penelitian | Arsitektur (Bagian 4), dataset dan skema (Bagian 6), beban kerja (Bagian 8), eksperimen dan metrik (Bagian 9), spesifikasi mesin dari `results/env_info.txt` |
| BAB 4 Hasil dan Pembahasan | `results/tables/` dan `results/figures/` per eksperimen, keterbatasan eksperimen di satu mesin |
| BAB 5 Kesimpulan dan Saran | Ringkasan temuan E1 sampai E6 |
| Daftar Pustaka | Sitasi Olist, dokumentasi PostgreSQL, Patroni, HAProxy, Locust |

---

## 12. Ketentuan Penilaian yang Memengaruhi Cara Kerja

- Setiap anggota menjawab pertanyaan secara individu, sehingga kode dan konfigurasi harus mudah dijelaskan. Gunakan nama yang deskriptif dan hindari trik yang sulit dipahami.
- Teks yang dihasilkan AI pada laporan dibatasi maksimal 25%, sehingga agent tidak menulis narasi laporan.
- Keterlambatan pengumpulan dikenai pengurangan nilai 5 poin per hari, jadi prioritaskan fase 0 sampai 6 dan pastikan eksperimen inti berjalan lebih dulu.

---

## 13. Prompt Awal yang Dipakai Pengguna

Salin ke agent setelah file ini ada di root workspace:

```
Baca PROJECT_SPEC.md sampai selesai. Kerjakan HANYA Fase 0 sekarang.
Ikuti Aturan Kerja di Bagian 0. Setelah selesai, tampilkan ringkasan file yang
dibuat dan perintah untuk memverifikasi kriteria selesai Fase 0, lalu berhenti
dan tunggu instruksi saya untuk fase berikutnya.
```

Untuk fase berikutnya:

```
Lanjut ke Fase <n> sesuai PROJECT_SPEC.md. Tampilkan perintah verifikasi
dan hasil yang diharapkan, lalu berhenti.
```
