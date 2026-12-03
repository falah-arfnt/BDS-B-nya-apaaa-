# Catatan Keputusan Desain (`DECISIONS.md`)

Dokumen ini mencatat setiap keputusan teknis dan desain beserta alternatif yang dipertimbangkan dan alasannya.

---

## 1. Pinning Versi Image Docker (Fase 0)
- **Keputusan:** Memakai versi spesifik `postgres:16.8-bookworm`, `quay.io/coreos/etcd:v3.5.16`, `haproxy:2.9.7-alpine`, dan `python:3.11.11-slim-bookworm` di `.env` tanpa tag `latest`.
- **Alternatif yang dipertimbangkan:** Menggunakan tag `postgres:16`, `etcd:v3.5`, atau `latest`.
- **Alasan:** Tag `latest` atau minor yang bergerak otomatis dapat mengubah perilaku di tengah eksperimen. Pinning menjamin seluruh anggota tim dan pengulangan eksperimen memakai biner yang identik.

## 2. Pengelolaan Socket Admin HAProxy Melalui Named Volume (Fase 0)
- **Keputusan:** Menyimpan socket admin HAProxy pada Docker named volume `haproxy_sock` yang di-mount ke `/var/run/haproxy` alih-alih bind-mount ke folder host Windows.
- **Alternatif yang dipertimbangkan:** Bind-mount `./haproxy/sockets:/var/run/haproxy`.
- **Alasan:** Sistem berkas Windows yang di-mount ke container Linux (WSL2/Docker Desktop) tidak mendukung Unix domain socket secara stabil. Named volume berjalan mulus baik di Windows Docker Desktop maupun Linux native.

## 3. PostgreSQL Sementara dengan Docker Compose Profile `setup` (Fase 0)
- **Keputusan:** Menambahkan layanan `pg-temp` pada `docker-compose.yml` dengan `profiles: ["setup"]` untuk fase persiapan data Olist (Fase 1).
- **Alternatif yang dipertimbangkan:** Menjalankan `docker run` manual terpisah atau langsung mengimpor ke node Patroni.
- **Alasan:** Memisahkan proses import dan pembersihan awal ke `pg-temp` membuat konfigurasi port dan jaringan tetap terkelola di satu berkas Compose, dan tidak ikut menyala saat klaster Patroni dijalankan normal (`docker compose up -d`).

## 4. Batas Resource per Container PostgreSQL (Fase 0)
- **Keputusan:** Menetapkan `cpus: ${PG_CPUS}` (default `1.0`) dan `mem_limit: ${PG_MEM_LIMIT}` (default `512m`) pada `pg1`–`pg6` melalui anchor YAML `x-patroni-base`.
- **Alternatif yang dipertimbangkan:** Tidak membatasi resource atau menulis angka keras di tiap layanan `pg1`–`pg6`.
- **Alasan:** Pembatasan resource mencegah satu container menghabiskan seluruh CPU/RAM saat beban spike di satu mesin, sekaligus memudahkan penyesuaian lewat `.env` untuk mesin dengan RAM 8 GB.

## 5. Konsistensi Akhir Baris LF via `.gitattributes` (Fase 0)
- **Keputusan:** Memaksa akhir baris `LF` untuk berkas `.sh`, `.py`, `.sql`, `.yml`, `.cfg`, dan `.md`.
- **Alternatif yang dipertimbangkan:** Membiarkan pengaturan default Git (`CRLF` di Windows).
- **Alasan:** Skrip `.sh` dan konfigurasi Linux di dalam container Docker gagal dieksekusi (`\r: command not found`) jika tersimpan dengan akhir baris `CRLF`.

## 6. Pembersihan Data dan Seed Stok Deterministik (Fase 1)
- **Keputusan:** Menggunakan `NULLIF(btrim(...), '')` pada kolom teks `order_reviews` dan `products.product_category_name`, serta `SELECT setseed(0.42)` yang diurutkan berdasarkan `product_id` untuk mengisi stok acak 50–500.
- **Alternatif yang dipertimbangkan:** Menghapus baris ulasan kosong atau memakai `random()` tanpa `setseed()` dan pengurutan.
- **Alasan:** Baris ulasan tanpa komentar tetap menyimpan skor ulasan (`review_score`) yang valid sehingga hanya string kosong yang diubah menjadi `NULL`. Fungsi `setseed()` PostgreSQL menerima rentang `[-1.0, 1.0]` sehingga seed `42` dipetakan ke `0.42` dengan pengurutan `ORDER BY product_id` agar distribusi stok awal selalu identik di setiap lingkungan.

## 7. Urutan Penghapusan Foreign Key pada `reset_loadtest_data.sql` (Fase 1)
- **Keputusan:** Menghapus baris berawalan `lt` pada `order_items`, `order_payments`, dan `order_reviews` sebelum menghapus dari `orders`, lalu melakukan `TRUNCATE heartbeat RESTART IDENTITY` dan memulihkan `products.stock` dari `products_stock_baseline`.
- **Alternatif yang dipertimbangkan:** Mengubah foreign key menjadi `ON DELETE CASCADE`.
- **Alasan:** Menjaga definisi skema agar tetap sama persis dengan spesifikasi, sekaligus menjamin proses reset antar-run berjalan aman tanpa error integritas referensial.

## 8. Konfigurasi Patroni, `pg_rewind`, dan Batas Memori PostgreSQL (Fase 2)
- **Keputusan:** Memakai `patroni[etcd3,psycopg3]==4.1.5` di virtual environment `/opt/patroni-venv`, `synchronous_mode: false`, `use_pg_rewind: true`, `wal_log_hints: on`, `wal_keep_size: 256MB`, `PATRONI_TTL=20`, `PATRONI_LOOP_WAIT=5`, `PATRONI_RETRY_TIMEOUT=5`, serta `max_connections=300` dan `shared_buffers=128MB`.
- **Alternatif yang dipertimbangkan:** Memakai TTL bawaan `30s`/`10s`/`10s` atau `shared_buffers` lebih besar (`256MB+`).
- **Alasan:** Virtual environment menghindari konflik PEP 668 pada Debian Bookworm. `wal_keep_size=256MB` dan `wal_log_hints=on` memungkinkan node bekas leader bergabung kembali cepat via `pg_rewind` dan WAL streaming saat eksperimen E6. `TTL=20s` dan `loop_wait=5s` menjaga failover responsif di bawah 30 detik namun tetap aman dari false-positive di mesin dengan CPU terbatas, sedangkan `shared_buffers=128MB` mencegah OOM di dalam batas `mem_limit=512m`.

## 9. Parameter Health Check & Admin Socket HAProxy (Fase 3)
- **Keputusan:** Menggunakan `inter=2s`, `fall=3`, `rise=2`, `on-marked-down shutdown-sessions`, `maxconn 300`, serta mengaktifkan admin socket Unix (`/var/run/haproxy/admin.sock`) dan socket TCP lokal (`127.0.0.1:9999`).
- **Alternatif yang dipertimbangkan:** Parameter lebih agresif (`inter=1s`, `fall=2`) atau hanya memakai Unix socket dengan instalasi `socat` kustom.
- **Alasan:** Dengan `inter=2s` dan `fall=3`, HAProxy mendeteksi kegagalan node dalam ~4–6 detik tanpa mudah memicu *false down* saat lonjakan CPU. `on-marked-down shutdown-sessions` memutus sesi TCP lama seketika saat leader berpindah. Menyediakan socket TCP di `127.0.0.1:9999` di samping Unix socket memungkinkan skrip eksperimen E2 mengontrol status replica langsung dari Python lintas OS tanpa menambah dependensi `socat` di image HAProxy resmi.

## 10. Implementasi Sampler & Probe Monitoring (Fase 4)
- **Keputusan:** Memakai virtual environment `.venv` dengan dependensi Python di-pin pada `requirements.txt`. Pada `sample_lag.py`, nilai lag `NULL` saat kondisi *idle* disimpan sebagai string kosong (`NaN` di pandas); pada `sample_stats.py`, daftar container disaring khusus ke klaster proyek (`pg1`–`pg6`, `bds-haproxy`, `bds-etcd`); pada `probe.py`, probe tulis dan baca dijalankan pada thread terpisah dengan timeout koneksi `2s` dan rotasi koneksi baca tiap 20 probe.
- **Alternatif yang dipertimbangkan:** Mengonversi `NULL` menjadi `0.0`, memakai satu thread berurutan untuk write+read probe, atau memutus koneksi setiap 100 ms pada semua probe.
- **Alasan:** Menyimpan `NULL` sebagai kosong membedakan periode *idle* (tidak ada WAL baru) dari lag `0 ms` yang terukur. Pemisahan thread pada `probe.py` memastikan gangguan koneksi tulis saat failover primary (E4) tidak memblokir pencatatan probe baca, sementara rotasi koneksi baca tiap 20 probe menjaga keseimbangan round-robin tanpa membanjiri port ephemeral OS (`TIME_WAIT`).

## 11. Pool Data Zipf, Pengurutan Produk Checkout, dan Mode Shape Locust (Fase 5)
- **Keputusan:** Menggunakan tabel CDF diskrit berdasar bobot Zipf (`ZIPF_ALPHA=1.5`) dengan pencarian biner (`bisect_left`) di `data_pools.py`; mengurutkan `product_id` pada transaksi `checkout` serta memakai `GREATEST(stock - 1, 0)`; menaikkan `DB_POOL_MAX=40`; serta menyediakan toggle `LOCUST_USE_SHAPE` dan `LOCUST_READ_PORT` melalui variabel lingkungan.
- **Alternatif yang dipertimbangkan:** Memakai `numpy.random.zipf` dengan *rejection sampling*, membiarkan urutan acak pada `UPDATE products`, dan memisahkan file `locustfile` per eksperimen.
- **Alasan:** Pencarian biner pada CDF Zipf menjamin indeks selalu valid dalam rentang 32.951 produk dengan kompleksitas $O(\log N)$. Pengurutan `product_id` mencegah *deadlock* ketika dua transaksi flash sale menyentuh produk populer yang sama secara bersamaan. Toggle `LOCUST_USE_SHAPE` dan `LOCUST_READ_PORT` membuat satu `locustfile.py` dapat dipakai baik untuk profil lonjakan (E4) maupun uji beban konstan/target primary-only (E1–E3, E5).

## 12. Orkestrator Lintas OS (`runner.py`) & Durasi Eksperimen (Fase 6)
- **Keputusan:** Menempatkan logika orkestrasi eksperimen di `experiments/runner.py` dan membungkusnya melalui `experiments/common.sh` serta `run_e1.sh`–`run_e6.sh`. Durasi beban konstan ditetapkan 120 detik untuk E1–E3 (60 detik warm-up + 60 detik steady-state), 150 detik untuk E5 (kegagalan replica pada detik ke-75), dan profil penuh 480 detik untuk E4 (pemadaman leader pada detik ke-240 / menit ke-1 Spike).
- **Alternatif yang dipertimbangkan:** Menulis seluruh logika manipulasi JSON, socket TCP HAProxy, dan proses latar belakang langsung dalam skrip Bash.
- **Alasan:** Orkestrasi berbasis Python berjalan identik di Windows PowerShell, Git Bash, WSL2, maupun Linux tanpa ketergantungan `jq`, `socat`, atau perbedaan sintaks `date` milidetik antar-OS, sementara antarmuka `.sh` sesuai Bagian 5 tetap tersedia.

## 13. Penambahan `shm_size: 256m` & Pencegahan Sleep Windows (Fase 6)
- **Keputusan:** Menetapkan `shm_size: 256m` pada container PostgreSQL (`x-patroni-base`) dan memanggil `SetThreadExecutionState(0x80000001)` di `runner.py` pada Windows.
- **Alternatif yang dipertimbangkan:** Membiarkan `/dev/shm` bawaan 64 MB atau menonaktifkan *parallel query* PostgreSQL (`max_parallel_workers_per_gather=0`).
- **Alasan:** Pada uji E1 `primary_u300`, beban agregasi `sales_report` memicu *parallel worker* yang melebihi batas bawaan `/dev/shm` 64 MB (`DiskFull`). Menaikkan `shm_size` ke `256m` menghilangkan error tanpa mematikan fitur *parallel query* PostgreSQL, sedangkan `SetThreadExecutionState` mencegah laptop masuk mode sleep di tengah run eksperimen.

## 14. Resolusi DNS Dinamis Docker pada HAProxy (`resolvers docker_dns`) (Fase 6)
- **Keputusan:** Menambahkan blok `resolvers docker_dns` (`127.0.0.11:53`, `hold valid 5s`) serta opsi `init-addr libc,none` pada `default-server` di `haproxy/haproxy.cfg`.
- **Alternatif yang dipertimbangkan:** Mengandalkan resolusi DNS satu kali saat HAProxy startup atau me-restart HAProxy setiap kali ada container PostgreSQL yang direstart.
- **Alasan:** Saat container PostgreSQL direcreate atau di-restart (mis. pada E4/E5/E6), Docker dapat memberikan IP bridge baru. Tanpa resolver dinamis, HAProxy tetap menyimpan IP lama sehingga `pg4`/`pg5` tertukar di backend. Dengan `docker_dns`, HAProxy otomatis memperbarui IP tiap 5 detik.

## 15. Perbaikan Healthcheck HAProxy (`127.0.0.1`) & Polling Leader E6 (Fase 6)
- **Keputusan:** Mengubah URL healthcheck container `bds-haproxy` di `docker-compose.yml` dari `http://localhost:7000/` ke `http://127.0.0.1:7000/`, menambah fungsi `wait_for_leader()` di `runner.py` untuk `run_e6`, serta menunggu HAProxy backend `pg_read` `UP` penuh di `set_all_haproxy_ready()`.
- **Alternatif yang dipertimbangkan:** Menambahkan `bind :::7000 v4v6` di HAProxy atau tidur tetap `sleep(20)` di E6.
- **Alasan:** Di image Alpine, `wget` me-resolve `localhost` ke IPv6 `::1` sehingga ditolak oleh `bind *:7000` (IPv4) dan membuat status container terbaca `unhealthy`. Selain itu, failover leader di E6 dapat memakan waktu >20 detik pada beban campuran, sehingga `wait_for_leader()` mencegah `RuntimeError` yang memutus E6 sebelum fase pemulihan selesai.









