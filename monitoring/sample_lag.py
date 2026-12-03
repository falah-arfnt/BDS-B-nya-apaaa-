"""Sampler replication lag dari pg_stat_replication pada leader (port 5000)."""

import argparse
import os
import signal
import sys
import time
import psycopg

from common import build_conninfo, load_project_env, now_ms, open_csv

LAG_QUERY = """
SELECT
    application_name AS node,
    state,
    ROUND(EXTRACT(EPOCH FROM write_lag) * 1000.0, 3) AS write_lag_ms,
    ROUND(EXTRACT(EPOCH FROM flush_lag) * 1000.0, 3) AS flush_lag_ms,
    ROUND(EXTRACT(EPOCH FROM replay_lag) * 1000.0, 3) AS replay_lag_ms,
    pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn)::bigint AS lsn_diff_bytes
FROM pg_stat_replication
ORDER BY application_name;
"""


def main() -> None:
    load_project_env()
    parser = argparse.ArgumentParser(description="Catat replication lag PostgreSQL ke CSV.")
    parser.add_argument("--output", default="results/raw/lag.csv", help="Path berkas CSV keluaran")
    parser.add_argument("--duration", type=float, default=0.0, help="Durasi detik (0 = sampai dihentikan)")
    parser.add_argument(
        "--interval",
        type=float,
        default=float(os.getenv("LAG_SAMPLE_INTERVAL_SEC", "1.0")),
        help="Interval sampling dalam detik",
    )
    args = parser.parse_args()

    write_port = int(os.getenv("HAPROXY_WRITE_PORT", "5000"))
    conninfo = build_conninfo(write_port, connect_timeout=2, statement_timeout_ms=2000)

    running = True

    def handle_stop(_signum, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    fieldnames = ["ts", "node", "state", "write_lag_ms", "flush_lag_ms", "replay_lag_ms", "lsn_diff_bytes"]
    f, writer = open_csv(args.output, fieldnames)
    conn = None
    start_time = time.monotonic()

    try:
        while running:
            if args.duration > 0 and (time.monotonic() - start_time) >= args.duration:
                break

            tick_start = time.monotonic()
            ts = now_ms()
            try:
                if conn is None or conn.closed:
                    conn = psycopg.connect(conninfo, autocommit=True)
                with conn.cursor() as cur:
                    cur.execute(LAG_QUERY)
                    rows = cur.fetchall()
                for node, state, w_ms, f_ms, r_ms, lsn_diff in rows:
                    writer.writerow(
                        {
                            "ts": ts,
                            "node": node,
                            "state": state,
                            "write_lag_ms": "" if w_ms is None else float(w_ms),
                            "flush_lag_ms": "" if f_ms is None else float(f_ms),
                            "replay_lag_ms": "" if r_ms is None else float(r_ms),
                            "lsn_diff_bytes": "" if lsn_diff is None else int(lsn_diff),
                        }
                    )
                f.flush()
            except psycopg.Error as exc:
                # Leader kemungkinan sedang failover; tutup koneksi dan coba lagi pada tick berikutnya
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    conn = None
                writer.writerow(
                    {
                        "ts": ts,
                        "node": "leader_unavailable",
                        "state": str(exc).splitlines()[0][:120],
                        "write_lag_ms": "",
                        "flush_lag_ms": "",
                        "replay_lag_ms": "",
                        "lsn_diff_bytes": "",
                    }
                )
                f.flush()

            elapsed = time.monotonic() - tick_start
            sleep_for = max(0.0, args.interval - elapsed)
            if sleep_for > 0:
                time.sleep(sleep_for)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        f.close()


if __name__ == "__main__":
    sys.exit(main())
