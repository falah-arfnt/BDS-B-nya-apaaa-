"""Orkestrator eksperimen E1 sampai E6 sesuai Bagian 9 & 10 PROJECT_SPEC.md."""

import argparse
import csv
import ctypes
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
from dotenv import load_dotenv
import psycopg

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=ROOT_DIR / ".env", override=False)

ALL_PG_NODES = ["pg1", "pg2", "pg3", "pg4", "pg5", "pg6"]
PYTHON_EXE = sys.executable


def now_ms() -> int:
    return int(time.time() * 1000)


def log_msg(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def run_cmd(cmd: list[str], check: bool = True, capture: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT_DIR, text=True, capture_output=capture, check=check)


def get_cluster_members() -> list[dict]:
    """Ambil status anggota klaster dari patronictl list -f json lewat node yang aktif."""
    for node in ALL_PG_NODES:
        proc = subprocess.run(
            ["docker", "exec", node, "patronictl", "list", "-f", "json"],
            cwd=ROOT_DIR,
            text=True,
            capture_output=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip().startswith("["):
            return json.loads(proc.stdout)
    raise RuntimeError("Tidak dapat menghubungi patronictl pada node pg1..pg6 mana pun.")


def get_leader_and_replicas() -> tuple[str, list[str]]:
    members = get_cluster_members()
    leaders = [m["Member"] for m in members if m.get("Role") == "Leader" and m.get("State") == "running"]
    replicas = [m["Member"] for m in members if m.get("Role") == "Replica" and m.get("State") == "streaming"]
    if len(leaders) != 1:
        raise RuntimeError(f"Jumlah leader tidak valid: {leaders}")
    return leaders[0], sorted(replicas)


def ensure_cluster_healthy(expected_replicas: int = 5, timeout_sec: int = 120) -> tuple[str, list[str]]:
    """Pastikan seluruh container klaster berjalan dan klaster sehat (1 Leader + N Replica streaming)."""
    subprocess.run(
        ["docker", "start", "bds-etcd", *ALL_PG_NODES, "bds-haproxy"],
        cwd=ROOT_DIR,
        capture_output=True,
        check=False,
    )
    deadline = time.monotonic() + timeout_sec
    last_err = ""
    while time.monotonic() < deadline:
        try:
            members = get_cluster_members()
            leaders = [m["Member"] for m in members if m.get("Role") == "Leader" and m.get("State") == "running"]
            replicas = [m["Member"] for m in members if m.get("Role") == "Replica" and m.get("State") == "streaming"]
            if len(leaders) == 1 and len(replicas) == expected_replicas:
                return leaders[0], sorted(replicas)
            last_err = f"leaders={leaders}, streaming_replicas={replicas}"
        except Exception as exc:
            last_err = str(exc)
        time.sleep(2.0)
    raise TimeoutError(f"Klaster tidak sehat dalam {timeout_sec}s: {last_err}")


def wait_for_leader(exclude_node: str | None = None, timeout_sec: int = 90) -> str:
    """Tunggu hingga Patroni memilih satu Leader yang berjalan."""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            members = get_cluster_members()
            leaders = [
                m["Member"]
                for m in members
                if m.get("Role") == "Leader" and m.get("State") == "running" and m["Member"] != exclude_node
            ]
            if len(leaders) == 1:
                return leaders[0]
        except Exception:
            pass
        time.sleep(0.5)
    raise TimeoutError(f"Leader baru belum terpilih dalam {timeout_sec}s.")


def haproxy_admin_cmd(command: str) -> str:
    """Kirim perintah ke socket admin HAProxy (TCP 127.0.0.1:9999)."""
    port = int(os.getenv("HAPROXY_ADMIN_PORT", "9999"))
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall((command.strip() + "\n").encode("utf-8"))
        chunks = []
        sock.settimeout(1.0)
        while True:
            try:
                data = sock.recv(4096)
                if not data:
                    break
                chunks.append(data)
            except socket.timeout:
                break
        return b"".join(chunks).decode("utf-8", errors="replace")


def set_all_haproxy_ready(wait_up_replicas: int = 5, timeout_sec: int = 30) -> None:
    """Aktifkan seluruh backend pg_read dan tunggu sampai replica terdeteksi UP di HAProxy."""
    for node in ALL_PG_NODES:
        haproxy_admin_cmd(f"set server pg_read/{node} state ready")
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            statuses = get_haproxy_pg_read_status()
            up_count = sum(1 for st in statuses.values() if st == "UP")
            if up_count >= wait_up_replicas:
                return
        except Exception:
            pass
        time.sleep(1.0)


def get_haproxy_pg_read_status() -> dict[str, str]:
    """Ambil status (UP/DOWN/MAINT) tiap server pada backend pg_read dari halaman stats CSV."""
    stats_port = int(os.getenv("HAPROXY_STATS_PORT", "7000"))
    url = f"http://127.0.0.1:{stats_port}/;csv"
    with urllib.request.urlopen(url, timeout=3) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text.lstrip("# ")))
    statuses: dict[str, str] = {}
    for row in reader:
        if row.get("pxname") == "pg_read" and row.get("svname") in ALL_PG_NODES:
            statuses[row["svname"]] = row.get("status", "")
    return statuses


def reset_database(leader: str) -> None:
    """Reset data sintetis ('lt%' & heartbeat) serta pulihkan stok produk di leader."""
    dbname = os.getenv("PG_DB", "olist")
    user = os.getenv("PG_SUPERUSER", "postgres")
    run_cmd(["docker", "exec", "-i", leader, "psql", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", dbname, "-f", "/db/reset_loadtest_data.sql"])


def write_meta(run_dir: Path, experiment: str, scenario: str, run_num: int, users: int) -> None:
    meta = {
        "experiment": experiment,
        "scenario": scenario,
        "run": run_num,
        "load_scale": float(os.getenv("LOAD_SCALE", "1.0")),
        "users": users,
        "image_versions": {
            "postgres": os.getenv("POSTGRES_IMAGE", "postgres:16.8-bookworm"),
            "etcd": os.getenv("ETCD_IMAGE", "quay.io/coreos/etcd:v3.5.16"),
            "haproxy": os.getenv("HAPROXY_IMAGE", "haproxy:2.9.7-alpine"),
            "python": os.getenv("PYTHON_IMAGE", "python:3.11.11-slim-bookworm"),
        },
        "cpus": os.getenv("PG_CPUS", "1.0"),
        "mem_limit": os.getenv("PG_MEM_LIMIT", "512m"),
    }
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


class EventLogger:
    """Penulis berkas events.csv (ts, event, detail)."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._f = path.open("w", newline="", encoding="utf-8")
        self._w = csv.DictWriter(self._f, fieldnames=["ts", "event", "detail"])
        self._w.writeheader()
        self._f.flush()

    def log(self, event: str, detail: str = "") -> int:
        ts = now_ms()
        self._w.writerow({"ts": ts, "event": event, "detail": detail})
        self._f.flush()
        return ts

    def close(self) -> None:
        self._f.close()


def start_monitors(run_dir: Path, duration_sec: float, probe_mode: str, tag: str) -> list[subprocess.Popen]:
    """Nyalakan sample_lag.py, sample_stats.py, dan probe.py di latar belakang."""
    buf_dur = str(duration_sec + 10)
    procs = [
        subprocess.Popen(
            [PYTHON_EXE, str(ROOT_DIR / "monitoring/sample_lag.py"), "--output", str(run_dir / "lag.csv"), "--duration", buf_dur],
            cwd=ROOT_DIR,
        ),
        subprocess.Popen(
            [PYTHON_EXE, str(ROOT_DIR / "monitoring/sample_stats.py"), "--output", str(run_dir / "docker_stats.csv"), "--duration", buf_dur],
            cwd=ROOT_DIR,
        ),
        subprocess.Popen(
            [
                PYTHON_EXE,
                str(ROOT_DIR / "monitoring/probe.py"),
                "--output",
                str(run_dir / "probe.csv"),
                "--duration",
                buf_dur,
                "--mode",
                probe_mode,
                "--tag",
                tag,
            ],
            cwd=ROOT_DIR,
        ),
    ]
    return procs


def stop_monitors(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            p.terminate()
    for p in procs:
        try:
            p.wait(timeout=8)
        except subprocess.TimeoutExpired:
            p.kill()


def build_locust_cmd(run_dir: Path, use_shape: bool, users: int = 100, duration_sec: int = 120) -> list[str]:
    cmd = [
        PYTHON_EXE,
        "-m",
        "locust",
        "-f",
        str(ROOT_DIR / "loadtest/locustfile.py"),
        "--headless",
        "--csv",
        str(run_dir / "locust"),
        "--only-summary",
    ]
    if not use_shape:
        spawn_rate = max(5, users // 5)
        cmd.extend(["-u", str(users), "-r", str(spawn_rate), "-t", f"{duration_sec}s"])
    return cmd


def scale_users(base_users: int) -> int:
    scale = float(os.getenv("LOAD_SCALE", "1.0"))
    return max(1, round(base_users * scale))


def read_only_env(read_port: int) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "LOCUST_USE_SHAPE": "0",
            "LOCUST_READ_PORT": str(read_port),
            "WEIGHT_PRODUCT_DETAIL": "50",
            "WEIGHT_PRODUCT_LIST": "28",
            "WEIGHT_ORDER_HISTORY": "17",
            "WEIGHT_SALES_REPORT": "5",
            "WEIGHT_CHECKOUT": "0",
            "WEIGHT_STOCK_UPDATE": "0",
        }
    )
    return env


def mixed_env(write_pct: int, use_shape: bool = False) -> dict[str, str]:
    """Atur bobot operasi campuran berdasarkan persentase tulis (10, 30, 50)."""
    presets = {
        10: ("45", "25", "15", "5", "7", "3"),
        30: ("35", "20", "10", "5", "21", "9"),
        50: ("25", "14", "8", "3", "35", "15"),
    }
    pd_w, pl_w, oh_w, sr_w, co_w, su_w = presets[write_pct]
    env = os.environ.copy()
    env.update(
        {
            "LOCUST_USE_SHAPE": "1" if use_shape else "0",
            "LOCUST_READ_PORT": os.getenv("HAPROXY_READ_PORT", "5001"),
            "WEIGHT_PRODUCT_DETAIL": pd_w,
            "WEIGHT_PRODUCT_LIST": pl_w,
            "WEIGHT_ORDER_HISTORY": oh_w,
            "WEIGHT_SALES_REPORT": sr_w,
            "WEIGHT_CHECKOUT": co_w,
            "WEIGHT_STOCK_UPDATE": su_w,
        }
    )
    return env


def is_run_completed(run_dir: Path) -> bool:
    """Periksa apakah run sudah selesai penuh (ada locust_stats.csv dan event run_end)."""
    stats_file = run_dir / "locust_stats.csv"
    events_file = run_dir / "events.csv"
    if not stats_file.exists() or not events_file.exists():
        return False
    return "run_end" in events_file.read_text(encoding="utf-8", errors="ignore")


def run_constant_load(
    exp: str,
    scenario: str,
    run_num: int,
    base_users: int,
    duration_sec: int,
    locust_env: dict[str, str],
    probe_mode: str = "both",
    mid_action=None,
    skip_existing: bool = False,
) -> None:
    """Jalankan satu run beban konstan dengan reset, monitoring, dan opsional aksi di tengah run."""
    run_dir = ROOT_DIR / "results/raw" / exp / scenario / f"run{run_num}"
    if skip_existing and is_run_completed(run_dir):
        log_msg(f"Lewati {exp.upper()} {scenario} run {run_num} (sudah selesai)")
        return

    leader, _ = ensure_cluster_healthy()
    set_all_haproxy_ready()
    reset_database(leader)

    run_dir.mkdir(parents=True, exist_ok=True)
    users = scale_users(base_users)
    write_meta(run_dir, exp.upper(), scenario, run_num, users)

    events = EventLogger(run_dir / "events.csv")
    events.log("run_start", f"leader={leader};users={users};duration={duration_sec}")
    monitors = start_monitors(run_dir, duration_sec, probe_mode, f"{exp}-{scenario}-r{run_num}")
    locust_proc = subprocess.Popen(
        build_locust_cmd(run_dir, use_shape=False, users=users, duration_sec=duration_sec),
        cwd=ROOT_DIR,
        env=locust_env,
    )

    try:
        if mid_action is not None:
            mid_action(locust_proc, events, run_dir)
        locust_proc.wait()
    finally:
        events.log("run_end", "locust_finished")
        stop_monitors(monitors)
        events.close()


# ==============================================================================
# Implementasi E1 .. E6
# ==============================================================================

def run_e1(repeats: int, skip_existing: bool = False) -> None:
    duration = int(os.getenv("E1_DURATION_SEC", "120"))
    write_port = int(os.getenv("HAPROXY_WRITE_PORT", "5000"))
    read_port = int(os.getenv("HAPROXY_READ_PORT", "5001"))
    scenarios = [
        ("primary_u100", write_port, 100),
        ("primary_u300", write_port, 300),
        ("replica_u100", read_port, 100),
        ("replica_u300", read_port, 300),
    ]
    for scenario, port, users in scenarios:
        for r in range(1, repeats + 1):
            log_msg(f"E1 {scenario} run {r}/{repeats} (port={port}, base_users={users}, {duration}s)")
            run_constant_load("e1", scenario, r, users, duration, read_only_env(port), skip_existing=skip_existing)


def run_e2(repeats: int, skip_existing: bool = False) -> None:
    duration = int(os.getenv("E2_DURATION_SEC", "120"))
    read_port = int(os.getenv("HAPROXY_READ_PORT", "5001"))
    for k in range(1, 6):
        scenario = f"replicas_{k}"
        for r in range(1, repeats + 1):
            run_dir = ROOT_DIR / "results/raw/e2" / scenario / f"run{r}"
            if skip_existing and is_run_completed(run_dir):
                log_msg(f"Lewati E2 {scenario} run {r} (sudah selesai)")
                continue

            leader, replicas = ensure_cluster_healthy()
            set_all_haproxy_ready()
            active = replicas[:k]
            maint = replicas[k:]
            for node in maint:
                haproxy_admin_cmd(f"set server pg_read/{node} state maint")
            time.sleep(2.0)

            log_msg(f"E2 {scenario} run {r}/{repeats} (active={active}, maint={maint}, {duration}s)")
            reset_database(leader)

            run_dir.mkdir(parents=True, exist_ok=True)
            users = scale_users(300)
            write_meta(run_dir, "E2", scenario, r, users)
            events = EventLogger(run_dir / "events.csv")
            events.log("haproxy_replicas_active", f"count={k};active={','.join(active)};maint={','.join(maint)}")
            monitors = start_monitors(run_dir, duration, "read", f"e2-{scenario}-r{r}")
            locust_proc = subprocess.Popen(
                build_locust_cmd(run_dir, use_shape=False, users=users, duration_sec=duration),
                cwd=ROOT_DIR,
                env=read_only_env(read_port),
            )
            try:
                locust_proc.wait()
            finally:
                events.log("run_end", "locust_finished")
                stop_monitors(monitors)
                events.close()
                set_all_haproxy_ready()


def run_e3(repeats: int, skip_existing: bool = False) -> None:
    duration = int(os.getenv("E3_DURATION_SEC", "120"))
    for pct in (10, 30, 50):
        scenario = f"write_{pct}pct"
        for r in range(1, repeats + 1):
            log_msg(f"E3 {scenario} run {r}/{repeats} (base_users=100, {duration}s)")
            run_constant_load("e3", scenario, r, 100, duration, mixed_env(pct, use_shape=False), skip_existing=skip_existing)


def audit_heartbeat_loss(new_leader: str, run_dir: Path, tag: str, events: EventLogger) -> None:
    """Hitung jumlah heartbeat ter-acknowledge yang hilang setelah failover E4."""
    acked_count = 0
    with (run_dir / "probe.csv").open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["kind"] == "write" and row["ok"] == "1":
                acked_count += 1

    dbname = os.getenv("PG_DB", "olist")
    user = os.getenv("PG_SUPERUSER", "postgres")
    proc = run_cmd(
        [
            "docker",
            "exec",
            new_leader,
            "psql",
            "-U",
            user,
            "-d",
            dbname,
            "-tAc",
            f"SELECT COUNT(*) FROM heartbeat WHERE probe_id LIKE '{tag}-%';",
        ]
    )
    present_count = int(proc.stdout.strip() or "0")
    lost_count = max(0, acked_count - present_count)
    events.log("heartbeat_audit", f"new_leader={new_leader};acked={acked_count};present={present_count};lost={lost_count}")


def run_e4(repeats: int, skip_existing: bool = False) -> None:
    duration = int(os.getenv("E4_DURATION_SEC", "480"))
    kill_at = int(os.getenv("E4_KILL_AT_SEC", "240"))
    for scenario, docker_action in (("stop_graceful", "stop"), ("kill_crash", "kill")):
        for r in range(1, repeats + 1):
            run_dir = ROOT_DIR / "results/raw/e4" / scenario / f"run{r}"
            if skip_existing and is_run_completed(run_dir):
                log_msg(f"Lewati E4 {scenario} run {r} (sudah selesai)")
                continue

            leader, _ = ensure_cluster_healthy()
            set_all_haproxy_ready()
            reset_database(leader)

            run_dir.mkdir(parents=True, exist_ok=True)
            peak_users = scale_users(500)
            tag = f"e4-{scenario}-r{r}"
            write_meta(run_dir, "E4", scenario, r, peak_users)
            events = EventLogger(run_dir / "events.csv")
            events.log("run_start", f"initial_leader={leader};mode={docker_action};kill_at={kill_at}s")

            monitors = start_monitors(run_dir, duration, "both", tag)
            locust_proc = subprocess.Popen(
                build_locust_cmd(run_dir, use_shape=True),
                cwd=ROOT_DIR,
                env=mixed_env(10, use_shape=True),
            )

            new_leader = leader
            try:
                t_start = time.monotonic()
                while time.monotonic() - t_start < kill_at and locust_proc.poll() is None:
                    time.sleep(0.5)

                # Ambil leader aktif sesaat sebelum dimatikan
                leader_now, _ = get_leader_and_replicas()
                events.log("stop_leader", f"node={leader_now};cmd=docker {docker_action}")
                log_msg(f"E4 {scenario} run {r}: mematikan leader {leader_now} via docker {docker_action}")
                run_cmd(["docker", docker_action, leader_now])

                # Pantau sampai leader baru terpilih oleh Patroni
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    try:
                        members = get_cluster_members()
                        leaders = [m["Member"] for m in members if m.get("Role") == "Leader" and m.get("State") == "running" and m["Member"] != leader_now]
                        if leaders:
                            new_leader = leaders[0]
                            events.log("new_leader", f"node={new_leader};old_leader={leader_now}")
                            log_msg(f"E4 {scenario} run {r}: leader baru aktif -> {new_leader}")
                            break
                    except Exception:
                        pass
                    time.sleep(0.5)

                locust_proc.wait()
            finally:
                events.log("run_end", "locust_finished")
                stop_monitors(monitors)
                try:
                    audit_heartbeat_loss(new_leader, run_dir, tag, events)
                except Exception as exc:
                    events.log("heartbeat_audit_error", str(exc))
                events.close()
                # Pulihkan seluruh node agar run berikutnya dimulai dengan 1 leader + 5 replica sehat
                ensure_cluster_healthy(expected_replicas=5, timeout_sec=120)


def run_e5(repeats: int, skip_existing: bool = False) -> None:
    duration = int(os.getenv("E5_DURATION_SEC", "150"))
    kill_at = int(os.getenv("E5_KILL_AT_SEC", "75"))
    read_port = int(os.getenv("HAPROXY_READ_PORT", "5001"))

    for scenario, fail_count in (("1_replica_down", 1), ("2_replicas_down", 2)):
        for r in range(1, repeats + 1):
            run_dir = ROOT_DIR / "results/raw/e5" / scenario / f"run{r}"
            if skip_existing and is_run_completed(run_dir):
                log_msg(f"Lewati E5 {scenario} run {r} (sudah selesai)")
                continue

            _, replicas = ensure_cluster_healthy()
            targets = replicas[:fail_count]

            def fail_replicas(locust_proc: subprocess.Popen, events: EventLogger, _run_dir: Path) -> None:
                t0 = time.monotonic()
                while time.monotonic() - t0 < kill_at and locust_proc.poll() is None:
                    time.sleep(0.5)
                events.log("stop_replica", f"nodes={','.join(targets)}")
                log_msg(f"E5 {scenario} run {r}: mematikan replica {targets}")
                run_cmd(["docker", "stop", *targets])

                marked = set()
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline and len(marked) < len(targets):
                    try:
                        st = get_haproxy_pg_read_status()
                        for node in targets:
                            status_val = st.get(node, "")
                            if node not in marked and status_val.startswith(("DOWN", "MAINT")):
                                marked.add(node)
                                events.log("haproxy_down", f"node={node};status={status_val}")
                    except Exception:
                        pass
                    time.sleep(0.25)

            log_msg(f"E5 {scenario} run {r}/{repeats} (targets={targets}, {duration}s)")
            try:
                run_constant_load("e5", scenario, r, 100, duration, read_only_env(read_port), probe_mode="read", mid_action=fail_replicas)
            finally:
                ensure_cluster_healthy(expected_replicas=5, timeout_sec=120)


def verify_cluster_sync(run_dir: Path, events: EventLogger) -> None:
    """Verifikasi COUNT(*) dan MD5 order_id terurut di seluruh node pg1..pg6."""
    dbname = os.getenv("PG_DB", "olist")
    user = os.getenv("PG_SUPERUSER", "postgres")
    query = "SET work_mem = '64MB'; SELECT COUNT(*), md5(COALESCE(string_agg(order_id, ',' ORDER BY order_id), '')) FROM orders;"

    rows = []
    for node in ALL_PG_NODES:
        proc = run_cmd(["docker", "exec", node, "psql", "-U", user, "-d", dbname, "-tAc", query])
        # Baris terakhir adalah hasil SELECT (baris pertama 'SET')
        last_line = [ln.strip() for ln in proc.stdout.splitlines() if "|" in ln][-1]
        cnt_str, md5_hash = last_line.split("|", 1)
        rows.append({"node": node, "orders_count": int(cnt_str), "orders_md5": md5_hash})

    ref_cnt = rows[0]["orders_count"]
    ref_md5 = rows[0]["orders_md5"]
    all_match = all(r["orders_count"] == ref_cnt and r["orders_md5"] == ref_md5 for r in rows)

    with (run_dir / "sync_status.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["node", "orders_count", "orders_md5", "in_sync"])
        w.writeheader()
        for r in rows:
            w.writerow({**r, "in_sync": int(r["orders_count"] == ref_cnt and r["orders_md5"] == ref_md5)})

    events.log("sync_verified", f"all_match={int(all_match)};count={ref_cnt};md5={ref_md5}")


def run_e6(repeats: int, skip_existing: bool = False) -> None:
    """E6: Pengukuran recovery time dan sinkronisasi saat bekas leader & replica dinyalakan lagi."""
    for scenario in ("former_leader_recovery", "replica_recovery"):
        for r in range(1, repeats + 1):
            run_dir = ROOT_DIR / "results/raw/e6" / scenario / f"run{r}"
            if skip_existing and is_run_completed(run_dir):
                log_msg(f"Lewati E6 {scenario} run {r} (sudah selesai)")
                continue

            leader, replicas = ensure_cluster_healthy()
            set_all_haproxy_ready()
            reset_database(leader)

            target_node = leader if scenario == "former_leader_recovery" else replicas[0]
            run_dir.mkdir(parents=True, exist_ok=True)
            users = scale_users(50)
            write_meta(run_dir, "E6", scenario, r, users)
            events = EventLogger(run_dir / "events.csv")
            events.log("run_start", f"target={target_node};leader={leader}")

            monitors = start_monitors(run_dir, 180, "both", f"e6-{scenario}-r{r}")
            locust_proc = subprocess.Popen(
                build_locust_cmd(run_dir, use_shape=False, users=users, duration_sec=120),
                cwd=ROOT_DIR,
                env=mixed_env(30, use_shape=False),
            )

            try:
                time.sleep(10)
                log_msg(f"E6 {scenario} run {r}: mematikan {target_node}")
                events.log("stop_node", f"node={target_node}")
                run_cmd(["docker", "stop", target_node])

                # Tunggu leader aktif terpilih (bisa >20s bila bekas leader dimatikan), lalu biarkan tulis berjalan 15s
                active_leader = wait_for_leader(exclude_node=target_node, timeout_sec=90)
                events.log("active_leader_during_outage", f"leader={active_leader}")
                time.sleep(15)

                log_msg(f"E6 {scenario} run {r}: menyalakan kembali {target_node}")
                events.log("node_up", f"node={target_node}")
                run_cmd(["docker", "start", target_node])

                # Pantau hingga target menjadi replica 'streaming' dengan replay_lag < 1 detik
                dbname = os.getenv("PG_DB", "olist")
                user = os.getenv("PG_SUPERUSER", "postgres")
                deadline = time.monotonic() + 120
                synced = False
                while time.monotonic() < deadline:
                    try:
                        members = get_cluster_members()
                        t_info = [m for m in members if m.get("Member") == target_node]
                        patroni_ok = bool(t_info and t_info[0].get("Role") == "Replica" and t_info[0].get("State") == "streaming")

                        sql = (
                            "SELECT state, COALESCE(EXTRACT(EPOCH FROM replay_lag), 0.0) "
                            f"FROM pg_stat_replication WHERE application_name = '{target_node}';"
                        )
                        p = subprocess.run(
                            ["docker", "exec", active_leader, "psql", "-U", user, "-d", dbname, "-tAc", sql],
                            cwd=ROOT_DIR,
                            text=True,
                            capture_output=True,
                            check=False,
                        )
                        pg_ok = False
                        if p.returncode == 0 and "|" in p.stdout:
                            st, lag_s = p.stdout.strip().split("|", 1)
                            pg_ok = st == "streaming" and float(lag_s) < 1.0

                        if patroni_ok and pg_ok:
                            events.log("node_synced", f"node={target_node};leader={active_leader}")
                            synced = True
                            break
                    except Exception:
                        pass
                    time.sleep(0.5)

                if not synced:
                    events.log("node_sync_timeout", f"node={target_node}")

                locust_proc.wait()
                time.sleep(2.0)
                verify_cluster_sync(run_dir, events)
            finally:
                if locust_proc.poll() is None:
                    locust_proc.terminate()
                    locust_proc.wait(timeout=10)
                events.log("run_end", "finished")
                stop_monitors(monitors)
                events.close()
                ensure_cluster_healthy(expected_replicas=5, timeout_sec=120)


def main() -> None:
    parser = argparse.ArgumentParser(description="Jalankan eksperimen Distributed SQL E1..E6.")
    parser.add_argument("--exp", required=True, choices=["e1", "e2", "e3", "e4", "e5", "e6"], help="ID eksperimen")
    parser.add_argument(
        "--repeats",
        type=int,
        default=int(os.getenv("EXPERIMENT_REPEATS", "3")),
        help="Jumlah pengulangan tiap skenario",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Lewati run yang sudah memiliki locust_stats.csv dan event run_end",
    )
    args = parser.parse_args()

    dispatch = {
        "e1": run_e1,
        "e2": run_e2,
        "e3": run_e3,
        "e4": run_e4,
        "e5": run_e5,
        "e6": run_e6,
    }

    # Cegah Windows masuk mode sleep selama eksperimen berjalan
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        dispatch[args.exp](args.repeats, skip_existing=args.skip_existing)
        log_msg(f"Eksperimen {args.exp.upper()} selesai.")
    finally:
        if sys.platform == "win32":
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


if __name__ == "__main__":
    main()
