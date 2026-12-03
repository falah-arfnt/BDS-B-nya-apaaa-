# Evaluasi Performa dan High Availability Distributed SQL PostgreSQL

Proyek Big Data Storage (S1 Sains Data) untuk membangun dan mengevaluasi klaster PostgreSQL 16 (1 primary + 5 read replica) menggunakan Patroni, etcd, dan HAProxy pada skenario beban *flash sale e-commerce* dengan dataset Olist.

## Prasyarat
- Docker Desktop (Windows + WSL2) atau Docker Engine + Docker Compose v2 (Linux)
- Python 3.11+ (untuk generator beban Locust, skrip monitoring, dan analisis data)
- Dataset **Olist Brazilian E-Commerce Public Dataset** (9 berkas CSV dari Kaggle) diletakkan di `data/raw/`

## Struktur Direktori
- `docker/patroni/` : Dockerfile, template `patroni.yml`, dan skrip entrypoint node PostgreSQL
- `haproxy/` : konfigurasi load balancer `haproxy.cfg` (port `5000` tulis, `5001` baca, `7000` stats)
- `db/` : skema SQL, indeks, skrip import `COPY`, pembersihan, dan reset antar-run
- `data/raw/` : berkas CSV Olist mentah (tidak di-commit ke Git)
- `loadtest/` : generator beban Locust (`locustfile.py`, `shape.py`, `data_pools.py`)
- `monitoring/` : sampler lag replikasi, statistik Docker, dan probe heartbeat
- `experiments/` : skrip otomatis eksperimen E1 sampai E6
- `analysis/` : skrip pengolahan hasil (`analyze.py`) menjadi tabel CSV dan grafik PNG
- `results/` : keluaran mentah (`raw/`), tabel ringkasan (`tables/`), dan grafik (`figures/`)
- `docs/DECISIONS.md` : catatan keputusan teknis dan alasannya

## Tahapan Pengerjaan
Proyek ini dikerjakan bertahap sesuai `PROJECT_SPEC.md`:
1. **Fase 0:** Kerangka repositori, `.env`, `.gitattributes`, dan validasi `docker compose config`.
2. **Fase 1:** Pembuatan skema, import CSV Olist, pembersihan data, indeks, dan kolom stok sintetis.
3. **Fase 2:** Pembangunan klaster 6 node Patroni + 1 node etcd dan verifikasi streaming replication.
4. **Fase 3:** Konfigurasi HAProxy (routing tulis/baca, health check REST Patroni, admin socket).
5. **Fase 4:** Skrip monitoring (`sample_lag.py`, `sample_stats.py`, `probe.py`).
6. **Fase 5:** Generator beban Locust dengan profil lonjakan *flash sale*.
7. **Fase 6:** Eksekusi eksperimen E1–E6 (masing-masing 3 run).
8. **Fase 7:** Analisis data hasil eksperimen menjadi tabel CSV dan grafik PNG.
9. **Fase 8:** Pengemasan akhir, dokumentasi lengkap, dan pencatatan info lingkungan.

## Verifikasi Fase 0
Validasi berkas `docker-compose.yml` dan `.env`:
```bash
docker compose config
```
*(Panduan menjalankan lengkap dari nol akan dilengkapi seiring selesainya fase berikutnya hingga Fase 8.)*
