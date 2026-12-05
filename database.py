import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

_DEFAULT_DB = "/tmp/tasas.db" if os.getenv("VERCEL") else "tasas.db"
DB_PATH = os.getenv("DB_PATH", _DEFAULT_DB)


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


def init_db() -> None:
    """Inicializa la base de datos SQLite y crea la tabla tasas si no existe."""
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


def save_rate(usd: float, eur: float, fecha_hora: str) -> None:
    """Guarda un registro oficial de tasas en la base de datos."""
    with _get_connection() as conn:
        conn.execute(
            "INSERT INTO tasas (usd, eur, fecha_hora) VALUES (?, ?, ?)",
            (usd, eur, fecha_hora),
        )
        conn.commit()


def get_latest_rate() -> Optional[dict]:
    """Obtiene el último registro guardado de tasas."""
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT fecha_hora, usd, eur FROM tasas ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def get_rate_history(limit: int = 30) -> list[dict]:
    """Obtiene los últimos registros ordenados del más reciente al más antiguo."""
    with _get_connection() as conn:
        rows = conn.execute(
            "SELECT fecha_hora, usd, eur FROM tasas ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]
