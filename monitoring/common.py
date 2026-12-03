"""Utilitas bersama untuk skrip monitoring dan pembangkitan beban."""

import csv
import os
import time
from pathlib import Path
from dotenv import load_dotenv


def load_project_env() -> Path:
    """Muat variabel lingkungan dari berkas .env di root proyek."""
    root_dir = Path(__file__).resolve().parent.parent
    env_path = root_dir / ".env"
    load_dotenv(dotenv_path=env_path, override=False)
    return root_dir


def now_ms() -> int:
    """Kembalikan timestamp saat ini dalam epoch milidetik UTC."""
    return int(time.time() * 1000)


def build_conninfo(port: int, connect_timeout: int = 2, statement_timeout_ms: int = 3000) -> str:
    """Bangun string koneksi PostgreSQL dari variabel .env."""
    host = os.getenv("PG_HOST", "127.0.0.1")
    dbname = os.getenv("PG_DB", "olist")
    user = os.getenv("PG_SUPERUSER", "postgres")
    password = os.getenv("PG_SUPERUSER_PASSWORD", "postgres_bds_pass")
    return (
        f"host={host} port={port} dbname={dbname} user={user} password={password} "
        f"connect_timeout={connect_timeout} options='-c statement_timeout={statement_timeout_ms}'"
    )


def open_csv(path_str: str, fieldnames: list[str]):
    """Buka berkas CSV, tulis header, dan kembalikan (file_handle, DictWriter)."""
    path = Path(path_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    f = path.open("w", newline="", encoding="utf-8")
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    f.flush()
    return f, writer
