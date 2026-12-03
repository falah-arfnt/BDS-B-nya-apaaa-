"""Sampler penggunaan CPU dan memori container klaster via docker stats."""

import argparse
import os
import re
import signal
import subprocess
import sys
import time

from common import load_project_env, now_ms, open_csv

TARGET_CONTAINERS = {"pg1", "pg2", "pg3", "pg4", "pg5", "pg6", "bds-haproxy", "bds-etcd"}
MEM_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGTP]i?B|B)\s*/", re.IGNORECASE)


def parse_mem_to_mb(mem_usage: str) -> float:
    """Konversi string MemUsage docker stats (mis. '123.4MiB / 512MiB') ke MB (MiB)."""
    match = MEM_RE.match(mem_usage)
    if not match:
        return 0.0
    value = float(match.group(1))
    unit = match.group(2).lower()
    factors = {
        "b": 1.0 / (1024 * 1024),
        "kb": 1000.0 / (1024 * 1024),
        "kib": 1.0 / 1024,
        "mb": (1000.0 * 1000.0) / (1024 * 1024),
        "mib": 1.0,
        "gb": (1000.0**3) / (1024 * 1024),
        "gib": 1024.0,
    }
    return round(value * factors.get(unit, 1.0), 3)


def parse_cpu_pct(cpu_str: str) -> float:
    """Konversi string CPUPerc docker stats (mis. '12.34%') ke float."""
    cleaned = cpu_str.strip().rstrip("%")
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def main() -> None:
    load_project_env()
    parser = argparse.ArgumentParser(description="Catat CPU dan memori container Docker ke CSV.")
    parser.add_argument("--output", default="results/raw/docker_stats.csv", help="Path berkas CSV keluaran")
    parser.add_argument("--duration", type=float, default=0.0, help="Durasi detik (0 = sampai dihentikan)")
    parser.add_argument(
        "--interval",
        type=float,
        default=float(os.getenv("STATS_SAMPLE_INTERVAL_SEC", "2.0")),
        help="Interval sampling dalam detik",
    )
    args = parser.parse_args()

    running = True

    def handle_stop(_signum, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    fieldnames = ["ts", "container", "cpu_pct", "mem_mb"]
    f, writer = open_csv(args.output, fieldnames)
    start_time = time.monotonic()

    try:
        while running:
            if args.duration > 0 and (time.monotonic() - start_time) >= args.duration:
                break

            tick_start = time.monotonic()
            ts = now_ms()
            try:
                proc = subprocess.run(
                    ["docker", "stats", "--no-stream", "--format", "{{.Name}},{{.CPUPerc}},{{.MemUsage}}"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if proc.returncode == 0:
                    for line in proc.stdout.splitlines():
                        parts = [p.strip() for p in line.split(",", 2)]
                        if len(parts) != 3:
                            continue
                        name, cpu_raw, mem_raw = parts
                        if name not in TARGET_CONTAINERS:
                            continue
                        writer.writerow(
                            {
                                "ts": ts,
                                "container": name,
                                "cpu_pct": parse_cpu_pct(cpu_raw),
                                "mem_mb": parse_mem_to_mb(mem_raw),
                            }
                        )
                    f.flush()
            except subprocess.SubprocessError:
                pass

            elapsed = time.monotonic() - tick_start
            sleep_for = max(0.0, args.interval - elapsed)
            if sleep_for > 0:
                time.sleep(sleep_for)
    finally:
        f.close()


if __name__ == "__main__":
    sys.exit(main())
