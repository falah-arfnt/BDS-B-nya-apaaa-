"""Probe heartbeat tulis (:5000) dan baca (:5001) untuk mengukur failover dan availability."""

import argparse
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
import psycopg

from common import build_conninfo, load_project_env, now_ms, open_csv


def probe_loop(
    kind: str,
    port: int,
    interval_sec: float,
    duration_sec: float,
    stop_event: threading.Event,
    csv_lock: threading.Lock,
    writer,
    file_handle,
    run_tag: str,
) -> None:
    """Jalankan loop probe tulis atau baca secara independen."""
    conninfo = build_conninfo(port, connect_timeout=2, statement_timeout_ms=2000)
    conn = None
    seq = 0
    start_time = time.monotonic()

    try:
        while not stop_event.is_set():
            if duration_sec > 0 and (time.monotonic() - start_time) >= duration_sec:
                break

            tick_start = time.monotonic()
            ts = now_ms()
            seq += 1
            ok = 0
            err_msg = ""
            t0 = time.perf_counter()

            try:
                # Untuk probe baca, rotasi koneksi berkala tiap 20 probe agar tetap menyebar di round-robin
                if kind == "read" and conn is not None and (seq % 20 == 1):
                    conn.close()
                    conn = None

                if conn is None or conn.closed:
                    conn = psycopg.connect(conninfo, autocommit=True)

                with conn.cursor() as cur:
                    if kind == "write":
                        probe_id = f"{run_tag}-{seq}"
                        client_ts = datetime.fromtimestamp(ts / 1000.0, tz=timezone.utc)
                        cur.execute(
                            "INSERT INTO heartbeat (probe_id, client_ts) VALUES (%s, %s);",
                            (probe_id, client_ts),
                        )
                    else:
                        cur.execute("SELECT 1;")
                        cur.fetchone()
                ok = 1
            except Exception as exc:
                err_msg = " ".join(str(exc).split())[:160]
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    conn = None

            latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            with csv_lock:
                writer.writerow(
                    {
                        "ts": ts,
                        "kind": kind,
                        "ok": ok,
                        "latency_ms": latency_ms,
                        "error": err_msg,
                    }
                )
                file_handle.flush()

            elapsed = time.monotonic() - tick_start
            sleep_for = max(0.0, interval_sec - elapsed)
            if sleep_for > 0:
                stop_event.wait(sleep_for)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def main() -> None:
    load_project_env()
    parser = argparse.ArgumentParser(description="Probe heartbeat tulis dan baca ke HAProxy.")
    parser.add_argument("--output", default="results/raw/probe.csv", help="Path berkas CSV keluaran")
    parser.add_argument("--duration", type=float, default=0.0, help="Durasi detik (0 = sampai dihentikan)")
    parser.add_argument(
        "--interval-ms",
        type=float,
        default=float(os.getenv("PROBE_INTERVAL_MS", "100")),
        help="Interval probe dalam milidetik",
    )
    parser.add_argument("--mode", choices=["both", "write", "read"], default="both", help="Jenis probe")
    parser.add_argument("--tag", default=None, help="Prefix unik probe_id")
    args = parser.parse_args()

    write_port = int(os.getenv("HAPROXY_WRITE_PORT", "5000"))
    read_port = int(os.getenv("HAPROXY_READ_PORT", "5001"))
    interval_sec = args.interval_ms / 1000.0
    run_tag = args.tag or f"p{now_ms()}"

    stop_event = threading.Event()

    def handle_stop(_signum, _frame):
        stop_event.set()

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    fieldnames = ["ts", "kind", "ok", "latency_ms", "error"]
    f, writer = open_csv(args.output, fieldnames)
    csv_lock = threading.Lock()

    threads: list[threading.Thread] = []
    if args.mode in ("both", "write"):
        threads.append(
            threading.Thread(
                target=probe_loop,
                args=("write", write_port, interval_sec, args.duration, stop_event, csv_lock, writer, f, run_tag),
                daemon=True,
            )
        )
    if args.mode in ("both", "read"):
        threads.append(
            threading.Thread(
                target=probe_loop,
                args=("read", read_port, interval_sec, args.duration, stop_event, csv_lock, writer, f, run_tag),
                daemon=True,
            )
        )

    for t in threads:
        t.start()

    try:
        while any(t.is_alive() for t in threads):
            time.sleep(0.2)
    except KeyboardInterrupt:
        stop_event.set()
    finally:
        stop_event.set()
        for t in threads:
            t.join(timeout=3.0)
        f.close()


if __name__ == "__main__":
    sys.exit(main())
