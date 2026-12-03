# Panduan Teknis Lengkap Sistem (`PROJEK_BDS`)

Dokumen ini menjelaskan keseluruhan arsitektur, peran setiap berkas (`.sh`, `.sql`, `.py`, `.yml`, `.cfg`, `.env`), alur data, model, algoritma, sifat eksekusi sekuensial vs paralel, rancangan lanjutan, serta cara menjalankan sistem pada proyek **Evaluasi Performa dan High Availability Distributed SQL PostgreSQL dengan Replikasi dan HAProxy pada Skenario Flash Sale E-Commerce**.

---

## 1. Status Progres Proyek Saat Ini

Berdasarkan tahapan pada `PROJECT_SPEC.md`:
- **Fase 0 (Kerangka Repositori):** Selesai & terverifikasi (`docker compose config` valid).
- **Fase 1 (Data Olist):** Selesai & terverifikasi (9 berkas CSV diimpor, dibersihkan, diindeks, stok sintetis terisi).
- **Fase 2 (Klaster Patroni + etcd):** Selesai & terverifikasi (1 Leader + 5 Streaming Replica, jumlah baris `orders` identik di semua node).
- **Fase 3 (Load Balancer HAProxy):** Selesai & terverifikasi (port `5000` → Leader, port `5001` → round-robin 5 Replica, stats `:7000`, admin socket aktif).
- **Fase 4 (Sampler & Probe Monitoring):** Selesai & terverifikasi (uji 60 detik menghasilkan `lag.csv`, `docker_stats.csv`, `probe.csv`).
- **Fase 5 (Beban Kerja Locust):** Selesai & terverifikasi (uji 2 menit, 20 user, `14.613` request, `0` error).
- **Fase 6 (Eksperimen E1–E6):** Selesai & terverifikasi (`54` run lengkap di `results/raw/e1` s.d. `e6`).
- **Fase 7 (Analisis Data `analysis/analyze.py`):** Tahap berikutnya (mengolah data mentah `results/raw/` menjadi tabel CSV dan grafik PNG).
- **Fase 8 (Pengemasan Akhir):** Tahap penutup (`scripts/collect_env_info.sh`, pelengkapan `README.md`).

---

## 2. Peran Setiap Berkas Berdasarkan Ekstensi & Modul

### A. Konfigurasi Inti & Docker
| Berkas | Ekstensi | Peran |
|---|---|---|
| `.env` | Env | Menyimpan seluruh parameter yang dapat diubah: tag image Docker yang di-pin, kredensial PostgreSQL, batas CPU/RAM (`PG_CPUS=1.0`, `PG_MEM_LIMIT=512m`), port (`5000`, `5001`, `7000`, `9999`), parameter health check HAProxy (`inter=2s`, `fall=3`, `rise=2`), `LOAD_SCALE`, bobot operasi Locust, interval sampler, dan durasi eksperimen. |
| `docker-compose.yml` | `.yml` | Mendefinisikan topologi 8 container utama (`bds-etcd`, `pg1`–`pg6`, `bds-haproxy`) serta 1 container sementara `pg-temp` (`profiles: ["setup"]`), jaringan bridge `bds-net`, volume persisten (`etcd_data`, `pg1_data`–`pg6_data`, `haproxy_sock`), dan batas resource (`cpus`, `mem_limit`, `shm_size: 256m`). |
| `docker/patroni/Dockerfile` | Dockerfile | Membangun image node database dari `postgres:16.8-bookworm`, memasang utilitas sistem (`python3`, `curl`, `gettext-base`) dan `patroni[etcd3,psycopg3]==4.1.5` di `/opt/patroni-venv`. |
| `docker/patroni/patroni.yml.tmpl` | `.tmpl` | Template konfigurasi Patroni (`synchronous_mode: false`, `use_pg_rewind: true`, `wal_log_hints: "on"`, `wal_keep_size: 256MB`, `max_connections: 300`, `shared_buffers: 128MB`). |
| `docker/patroni/entrypoint.sh` | `.sh` | Mengatur kepemilikan direktori `/var/lib/postgresql/data/pgdata`, merender `patroni.yml` dari template via `envsubst`, lalu menjalankan proses `patroni` sebagai user `postgres` via `gosu`. |
| `haproxy/haproxy.cfg` | `.cfg` | Mengatur routing HAProxy: `pg_write` (`:5000`, cek `/primary`), `pg_read` (`:5001`, `balance roundrobin`, cek `/replica`), `stats` (`:7000`), `resolvers docker_dns` (`127.0.0.11:53`), serta admin socket Unix & TCP (`127.0.0.1:9999`). |
| `requirements.txt` | `.txt` | Daftar pustaka Python di lingkungan host `.venv` yang seluruh versinya di-pin (`psycopg`, `psycopg-pool`, `locust`, `pandas`, `matplotlib`, `python-dotenv`). |
| `.gitattributes` & `.gitignore` | Git | Memastikan seluruh `.sh`, `.py`, `.sql`, `.yml`, `.cfg`, `.md` berformat akhir baris `LF`, serta mencegah file CSV besar dan `.venv/` ter-commit ke Git. |

### B. Berkas Basis Data (`db/`)
| Berkas | Ekstensi | Peran |
|---|---|---|
| `db/schema.sql` | `.sql` | Membuat 9 tabel dataset Olist beserta primary/foreign key, ditambah kolom sintetis `products.stock`, tabel `heartbeat`, dan tabel `products_stock_baseline`. |
| `db/clean.sql` | `.sql` | Mengubah string kosong/spasi di `order_reviews` dan `products.product_category_name` menjadi `NULL`, mengisi `stock` acak `50–500` secara deterministik (`setseed(0.42)`), dan menyalinnya ke `products_stock_baseline`. |
| `db/indexes.sql` | `.sql` | Membuat 7 indeks pada kolom join/filter utama (`orders(customer_id)`, `orders(order_purchase_timestamp)`, `order_items(product_id)`, `order_items(seller_id)`, `order_reviews(order_id)`, `products(product_category_name)`, `geolocation(geolocation_zip_code_prefix)`). |
| `db/reset_loadtest_data.sql` | `.sql` | Dijalankan sebelum tiap run eksperimen untuk menghapus baris sintetis uji beban (`order_id LIKE 'lt%'`), mengosongkan tabel `heartbeat`, dan mengembalikan `products.stock` dari `products_stock_baseline`. |
| `db/verify_fase1.sql` | `.sql` | Menguji hasil import dengan menghitung `COUNT(*)` semua tabel, memeriksa rentang stok (`MIN`, `MAX`, `AVG`), dan menjalankan query join contoh `orders`–`order_items`–`products`. |
| `db/load_olist.sh` | `.sh` | Mengorkestrasi pipeline ingestion: membuat database `olist` jika belum ada, menjalankan `schema.sql`, mengimpor 9 CSV Olist memakai `\copy` UTF-8, menjalankan `clean.sql`, `indexes.sql`, `ANALYZE`, dan `verify_fase1.sql`. |

### C. Pembangkit Beban (`loadtest/`)
| Berkas | Ekstensi | Peran |
|---|---|---|
| `loadtest/data_pools.py` | `.py` | Memuat daftar `product_id`, `customer_id`, `seller_id`, dan kategori dari PostgreSQL; membangun tabel CDF distribusi **Zipf** (`ZIPF_ALPHA=1.5`) untuk memilih produk populer *flash sale*; membangkitkan `order_id` unik berawalan `lt`. |
| `loadtest/shape.py` | `.py` | Mendefinisikan `FlashSaleShape` (`LoadTestShape` Locust) dengan 4 tahap lonjakan: Baseline (`20` user, `120s`) → Ramp-up (`20→300` user, `60s`) → Spike (`500` user, `180s`) → Recovery (`20` user, `120s`), dikalikan `LOAD_SCALE`. |
| `loadtest/locustfile.py` | `.py` | Menjalankan 6 operasi SQL (4 baca ke `:5001` / `LOCUST_READ_PORT`, 2 tulis ke `:5000`) menggunakan `psycopg_pool.ConnectionPool` dengan bobot yang diatur lewat `.env` serta dukungan mode beban konstan (`LOCUST_USE_SHAPE=0`) maupun lonjakan (`LOCUST_USE_SHAPE=1`). |

### D. Monitoring & Probe (`monitoring/`)
| Berkas | Ekstensi | Peran |
|---|---|---|
| `monitoring/common.py` | `.py` | Fungsi utilitas bersama: memuat `.env`, membangun DSN koneksi PostgreSQL, timestamp epoch milidetik UTC (`now_ms`), dan membuka penulis CSV dengan flush langsung per baris. |
| `monitoring/sample_lag.py` | `.py` | Mengambil `write_lag_ms`, `flush_lag_ms`, `replay_lag_ms`, dan `lsn_diff_bytes` dari `pg_stat_replication` pada Leader (`:5000`) tiap `1 detik` ke `lag.csv`; otomatis menyambung ulang jika leader sedang failover. |
| `monitoring/sample_stats.py` | `.py` | Mengambil `cpu_pct` dan `mem_mb` via `docker stats --no-stream` tiap `2 detik` khusus untuk container proyek (`pg1`–`pg6`, `bds-haproxy`, `bds-etcd`) ke `docker_stats.csv`. |
| `monitoring/probe.py` | `.py` | Mengirim heartbeat tulis (`INSERT INTO heartbeat` ke `:5000`) dan baca (`SELECT 1` ke `:5001`) tiap `100 ms` pada 2 thread terpisah ke `probe.csv` untuk mengukur *failover time*, *availability*, dan *data loss*. |

### E. Orkestrasi Eksperimen (`experiments/`)
| Berkas | Ekstensi | Peran |
|---|---|---|
| `experiments/runner.py` | `.py` | Mesin orkestrasi utama E1–E6 lintas OS (Windows/Linux): memastikan klaster sehat, mereset DB, mengatur status replica via admin socket HAProxy (E2), menjalankan Locust + 3 monitor secara paralel, melakukan *fault injection* (`docker stop`/`kill` di E4–E6), mengaudit `heartbeat` & MD5 sinkronisasi, serta mencatat `events.csv` dan `meta.json`. |
| `experiments/common.sh` | `.sh` | Skrip helper Bash untuk memuat `.env`, memilih interpreter `.venv`, dan memanggil `runner.py`. |
| `experiments/run_e1.sh` – `run_e6.sh` | `.sh` | Antarmuka skrip per eksperimen sesuai Bagian 5 `PROJECT_SPEC.md` (`run_e1.sh` memanggil `runner.py --exp e1`, dst.). |

### F. Dokumentasi & Tahap Lanjutan (`docs/`, `analysis/`, `scripts/`)
| Berkas | Ekstensi | Peran |
|---|---|---|
| `docs/DECISIONS.md` | `.md` | Catatan keputusan desain beserta alternatif dan alasannya (14 poin keputusan dari Fase 0 hingga Fase 6). |
| `docs/PANDUAN_SISTEM.md` | `.md` | Dokumentasi teknis lengkap sistem (berkas ini). |
| `README.md` | `.md` | Panduan ringkas menjalankan proyek dari nol (akan dilengkapi pada Fase 8). |
| `analysis/analyze.py` | `.py` | *(Fase 7 — tahap berikutnya)* Mengagregasi `results/raw/e1`–`e6` (membuang 60 detik warm-up, menghitung rata-rata & simpangan baku 3 run) menjadi `results/tables/tbl_e*.csv` dan `results/figures/fig_e*.png`. |
| `scripts/collect_env_info.sh` | `.sh` | *(Fase 8 — tahap penutup)* Mencatat spesifikasi CPU, RAM, versi OS/Docker, dan versi image ke `results/env_info.txt`. |

---

## 3. Data & Pipeline Ingestion

Dataset berasal dari **Olist Brazilian E-Commerce** (9 CSV) di `data/raw/`:
- `customers` (`99.441`), `sellers` (`3.095`), `category_translation` (`71`), `products` (`32.951`), `orders` (`99.441`), `order_items` (`112.650`), `order_payments` (`103.886`), `order_reviews` (`99.224`), dan `geolocation` (`1.000.163`).
- `products.stock` diisi acak `50–500` dengan `SELECT setseed(0.42)` urut `product_id` agar identik di setiap pengulangan.
- Pada `Fase 1`, skrip `db/load_olist.sh` diverifikasi pada container sementara `bds-pg-temp`. Pada `Fase 2`, data dimuat ke node **Leader** Patroni lalu otomatis disalin ke 5 node **Replica** melalui *streaming replication* sehingga seluruh 6 node menyimpan jumlah baris yang sama (`99.441` order sebelum uji beban).

---

## 4. Arsitektur Pipeline End-to-End

```
+-------------------------------------------------------------------------+
|                         MESIN HOST / CLIENT                             |
|                                                                         |
|  [experiments/runner.py] (Orkestrator Sekuensial E1..E6 + Reset Data)   |
|     |                                                                   |
|     +---> [loadtest/locustfile.py] (Beban Flash Sale, Zipf, Shape)      |
|     +---> [monitoring/probe.py]    (Heartbeat :5000 & :5001 tiap 100ms) |
|     +---> [monitoring/sample_lag.py]   (pg_stat_replication tiap 1s)    |
|     +---> [monitoring/sample_stats.py] (docker stats tiap 2s)           |
+------------------|------------------------------------|-----------------+
                   | Tulis (:5000) & Baca (:5001)       | Kontrol (E2) & Fault (E4-E6)
                   v                                    v
+-------------------------------------------------------------------------+
|                      JARINGAN DOCKER (bds-net)                          |
|                                                                         |
|  [bds-haproxy] (HAProxy 2.9.7 + resolvers docker_dns 127.0.0.11:53)     |
|     |-- :5000 (pg_write, cek GET /primary)  --> Leader aktif            |
|     |-- :5001 (pg_read, roundrobin /replica)--> 5 Replica sehat         |
|     |-- :7000 (Stats UI & CSV)  |  :9999 & admin.sock (Kontrol E2)      |
|                                                                         |
|  [pg1] [pg2] [pg3] [pg4] [pg5] [pg6]  (PostgreSQL 16.8 + Patroni 4.1.5) |
|     |-- 1 Leader (terima tulis + kirim WAL asinkron)                    |
|     |-- 5 Replica (streaming WAL + layani baca)                         |
|     |                                                                   |
|  [bds-etcd] (etcd v3.5.16 - Raft consensus & leader lock)               |
+-------------------------------------------------------------------------+
                   |
                   v
     [results/raw/e<1..6>/<skenario>/run<1..3>/]
       (locust_stats*.csv, lag.csv, docker_stats.csv, probe.csv, events.csv, meta.json)
                   |
                   v  (Fase 7: analysis/analyze.py)
     [results/tables/tbl_e*.csv]  &  [results/figures/fig_e*.png]
```

---

## 5. Tools, Model, dan Algoritma yang Digunakan

1. **Model Replikasi Basis Data:**
   - **Leader-Based Asynchronous Streaming Replication** pada PostgreSQL 16 (`synchronous_mode: false`). Seluruh operasi tulis (`INSERT`/`UPDATE`) masuk ke 1 node Leader yang menulis ke *Write-Ahead Log* (WAL) lalu mengirimkannya secara asinkron ke 5 node Replica untuk diputar ulang (*replay*).
2. **Algoritma Konsensus & Failover Otomatis:**
   - **Raft Consensus (`etcd v3.5.16`):** Menjaga *leader lock* terpusat sehingga hanya ada 1 Leader pada satu waktu (mencegah *split-brain*).
   - **Patroni Leader Election (`TTL=20s`, `loop_wait=5s`, `retry_timeout=5s`):** Memantau kesehatan PostgreSQL dan otomatis mempromosikan replica yang paling mutakhir (`maximum_lag_on_failover: 1048576` byte) ketika Leader mati.
   - **`pg_rewind` (`wal_log_hints=on`, `wal_keep_size=256MB`):** Memungkinkan bekas Leader yang dinyalakan kembali menyelaraskan blok data yang berbeda secara inkremental tanpa menyalin ulang seluruh database.
3. **Algoritma Load Balancing & Health Check (`HAProxy 2.9.7`):**
   - **Round-Robin (`balance roundrobin`):** Membagi koneksi baca pada port `5001` secara bergiliran merata ke seluruh replica sehat.
   - **L7 REST Health Check:** HAProxy memeriksa `http://<node>:8008/primary` dan `/replica` tiap `2 detik` (`fall=3` untuk menandai mati, `rise=2` untuk menandai pulih), dengan `on-marked-down shutdown-sessions` untuk memutus sesi lama seketika saat leader berpindah, serta `resolvers docker_dns` (`hold valid 5s`) untuk memperbarui IP container dinamis.
4. **Algoritma & Pola Simulasi Beban (`Locust` + `psycopg_pool`):**
   - **Distribusi Zipf ($\alpha = 1{,}5$):** Memetakan probabilitas pemilihan `product_id` berbasis peringkat ($w_i \propto 1/(i+1)^\alpha$) menggunakan tabel CDF dan pencarian biner (`bisect_left`) sehingga sebagian kecil produk populer menerima mayoritas trafik *flash sale*.
   - **Pencegahan Deadlock Transaksi:** Dalam operasi `checkout` (membeli 1–3 produk dan mengurangi stok), `product_id` selalu diurutkan terlebih dahulu sebelum `UPDATE products`, sehingga dua transaksi paralel tidak saling mengunci secara silang.
   - **Profil Lonjakan (`FlashSaleShape`):** Menjalankan fase Baseline (20 user) → Ramp-up (20→300) → Spike (500) → Recovery (20).

---

## 6. Eksekusi Program: Sekuensial (Otomatis) atau Paralel?

Program ini bekerja dengan arsitektur **Hibrid (Sekuensial Otomatis pada Orkestrasi + Paralel Konkuren pada Eksekusi)**:

### Bagian yang Berjalan Sekuensial (Berurutan Otomatis)
1. **Pipeline Persiapan Data (`db/load_olist.sh`):** Berjalan berurutan dari membuat skema → import `COPY` 9 tabel (induk ke anak) → `clean.sql` → `indexes.sql` → `ANALYZE` → verifikasi.
2. **Antar-Eksperimen & Antar-Run (`experiments/runner.py`):**
   - Eksperimen `E1` s.d. `E6`, skenario di dalamnya, dan pengulangan `run1` → `run2` → `run3` dijalankan **secara sekuensial satu per satu**.
   - **Alasan wajib sekuensial:** Setiap eksperimen mengubah kondisi klaster bersama (misalnya menonaktifkan replica via admin socket pada E2 atau mematikan container pada E4–E6) dan menguji kapasitas CPU/RAM penuh dari satu mesin. Sebelum tiap run dimulai, `runner.py` otomatis memulihkan klaster ke 1 Leader + 5 Replica sehat lalu menjalankan `reset_loadtest_data.sql` agar kondisi awal setiap run identik.

### Bagian yang Berjalan Paralel / Konkuren
1. **8 Container Klaster Docker:** `bds-etcd`, `pg1`–`pg6`, dan `bds-haproxy` berjalan bersamaan sepanjang waktu.
2. **4 Proses Pengujian per Run:** Di dalam satu run eksperimen, `runner.py` meluncurkan **secara paralel**:
   - `locust` (generator beban),
   - `sample_lag.py` (pencatat lag replikasi tiap 1s),
   - `sample_stats.py` (pencatat CPU/memori Docker tiap 2s), dan
   - `probe.py` (ping heartbeat tiap 100 ms).
3. **2 Thread Independen di `probe.py`:** Thread `write` (`:5000`) dan `read` (`:5001`) berjalan paralel agar gangguan failover leader tidak memblokir pencatatan ketersediaan baca.
4. **Ratusan Virtual User Locust:** Hingga `300`–`500` virtual user berjalan bersamaan menggunakan *greenlet* `gevent` dan `psycopg_pool`, lalu HAProxy membagi permintaan baca secara paralel ke replica aktif.

---

## 7. Rancangan ke Depan agar Sistem End-to-End Selesai

1. **Fase 7 (`analysis/analyze.py`):** Membaca 54 run di `results/raw/e1`–`e6`, membuang 60 detik *warm-up* pada uji steady-state (`locust_stats_history.csv`), menghitung rata-rata dan simpangan baku dari 3 run per skenario, serta menyimpan tabel CSV (`results/tables/tbl_e1.csv` dst.) dan grafik PNG (`results/figures/fig_e1_latency.png` dst.).
2. **Fase 8 (Pengemasan):** Membuat `scripts/collect_env_info.sh` untuk mencatat spesifikasi mesin ke `results/env_info.txt`, memperbaiki healthcheck `127.0.0.1:7000` di `docker-compose.yml` bila diperlukan, serta melengkapi `README.md`.
3. **Ekstensi Opsional (Sesuai Diskusi Dosen — Round-Robin vs Quorum + Web Simulasi):**
   - Menambahkan eksperimen pembanding **Async + Round-Robin** vs **Quorum Synchronous Replication (`ANY 3` dari 5 replica via Patroni)** pada beban campuran dan lonjakan *flash sale*.
   - Membangun **aplikasi web simulasi lokal (Flask + grafik interaktif)** yang terhubung ke klaster Docker untuk mendemonstrasikan perbandingan keduanya secara visual.

---

## 8. Panduan Menjalankan Sistem (Windows PowerShell)

1. **Nyalakan Docker Desktop**, lalu pastikan seluruh container klaster aktif dari direktori `PROJEK_BDS`:
   ```powershell
   docker compose up -d
   ```
2. **Periksa status klaster Patroni dan HAProxy:**
   ```powershell
   docker exec pg1 patronictl list
   ```
   Akses dashboard statistik HAProxy melalui browser: `http://localhost:7000/`
3. **Aktifkan / gunakan virtual environment Python (`.venv`) untuk menjalankan uji beban atau eksperimen:**
   - **Uji beban Locust ad-hoc (mis. 2 menit, 20 user):**
     ```powershell
     $env:LOCUST_USE_SHAPE = "0"
     .\.venv\Scripts\locust.exe -f loadtest/locustfile.py --headless -u 20 -r 5 -t 120s --csv results/raw/_uji/locust --only-summary
     ```
   - **Menjalankan eksperimen otomatis E1–E6 (3 run per skenario):**
     ```powershell
     .\.venv\Scripts\python.exe experiments/runner.py --exp e1
     ```
     *(Ganti `e1` dengan `e2`..`e6`, atau tambahkan `--skip-existing` untuk melewati run yang sudah selesai. Di Linux/WSL2/Git Bash dapat menjalankan `./experiments/run_e1.sh` s.d. `./experiments/run_e6.sh`.)*
4. **Reset manual data sintetis setelah uji ad-hoc:**
   Ganti `<leader>` dengan nama node berstatus `Leader` pada `patronictl list`:
   ```powershell
   docker exec -i <leader> psql -U postgres -d olist -f /db/reset_loadtest_data.sql
   ```
5. **Menghentikan seluruh klaster (tanpa menghapus data volume):**
   ```powershell
   docker compose stop
   ```
