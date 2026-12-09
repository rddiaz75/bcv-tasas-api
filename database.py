import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

import httpx

logger = logging.getLogger("bcv_db")

_DEFAULT_DB = "/tmp/tasas.db" if os.getenv("VERCEL") else "tasas.db"
DB_PATH = os.getenv("DB_PATH", _DEFAULT_DB)
BLOB_TOKEN = os.getenv("BLOB_READ_WRITE_TOKEN", "")
BLOB_KEY = "tasas_historial.json"
_BLOB_API = "https://blob.vercel-storage.com"


@contextmanager
def _get_connection() -> Iterator[sqlite3.Connection]:
    db_file = Path(DB_PATH)
    if db_file.parent != Path("."):
        db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _blob_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {BLOB_TOKEN}"}


def _sync_from_blob(conn: sqlite3.Connection) -> None:
    """Restaura el historial desde Vercel Blob si la base local está vacía."""
    if not BLOB_TOKEN:
        return
    try:
        res = httpx.get(
            _BLOB_API,
            params={"prefix": BLOB_KEY, "limit": 1},
            headers=_blob_headers(),
            timeout=10.0,
        )
        res.raise_for_status()
        blobs = res.json().get("blobs", [])
        if not blobs:
            return
        data_res = httpx.get(blobs[0]["url"], timeout=10.0)
        data_res.raise_for_status()
        records = data_res.json()
        for rec in reversed(records):
            conn.execute(
                "INSERT INTO tasas (fecha_hora, usd, eur) VALUES (?, ?, ?)",
                (rec["fecha_hora"], float(rec["usd"]), float(rec["eur"])),
            )
        conn.commit()
    except Exception as exc:
        logger.warning("No se pudo restaurar historial desde Vercel Blob: %s", exc)


def _sync_to_blob(records: list[dict]) -> None:
    """Persiste el historial completo en Vercel Blob."""
    if not BLOB_TOKEN:
        return
    try:
        res = httpx.put(
            f"{_BLOB_API}/{BLOB_KEY}",
            content=json.dumps(records, ensure_ascii=False),
            headers={
                **_blob_headers(),
                "content-type": "application/json",
                "x-add-random-suffix": "0",
                "x-allow-overwrite": "1",
            },
            timeout=10.0,
        )
        res.raise_for_status()
    except Exception as exc:
        logger.warning("No se pudo guardar historial en Vercel Blob: %s", exc)


def init_db() -> None:
    """Inicializa la base de datos SQLite y restaura desde Blob si aplica."""
    with _get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                usd REAL NOT NULL,
                eur REAL NOT NULL,
                fecha_hora TEXT NOT NULL
            )
            """
        )
        conn.commit()
        count = conn.execute("SELECT COUNT(*) FROM tasas").fetchone()[0]
        if count == 0:
            _sync_from_blob(conn)


def save_rate(usd: float, eur: float, fecha_hora: str) -> None:
    """Guarda o actualiza el registro único del día en SQLite y Vercel Blob."""
    day_prefix = fecha_hora[:10]
    with _get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM tasas WHERE substr(fecha_hora, 1, 10) = ? ORDER BY id DESC LIMIT 1",
            (day_prefix,),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE tasas SET usd = ?, eur = ?, fecha_hora = ? WHERE id = ?",
                (usd, eur, fecha_hora, existing["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO tasas (usd, eur, fecha_hora) VALUES (?, ?, ?)",
                (usd, eur, fecha_hora),
            )
        conn.commit()
        rows = conn.execute(
            "SELECT fecha_hora, usd, eur FROM tasas ORDER BY fecha_hora DESC, id DESC LIMIT 365"
        ).fetchall()

    _sync_to_blob([dict(row) for row in rows])


def get_latest_rate() -> Optional[dict]:
    """Obtiene el registro más reciente guardado."""
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT fecha_hora, usd, eur FROM tasas ORDER BY fecha_hora DESC, id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def get_rate_history(limit: int = 30) -> list[dict]:
    """Obtiene los últimos registros ordenados del más reciente al más antiguo."""
    with _get_connection() as conn:
        rows = conn.execute(
            "SELECT fecha_hora, usd, eur FROM tasas ORDER BY fecha_hora DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]
