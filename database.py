from datetime import datetime
import sqlite3
from typing import Any

import mysql.connector
from mysql.connector import Error as MySQLError

from setting import DB_BACKEND, DB_CONFIG, SQLITE_PATH

_mysql_initialized = False
_sqlite_initialized = False
_last_backend_info: dict[str, Any] = {
    "backend": "unknown",
    "connected": False,
    "detail": "Not initialized yet",
}

ALERT_LEVELS = [
    "Extreme Heat",
    "Severe Storm",
    "Flood Risk",
    "Heat Warning",
    "Normal",
]

MYSQL_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS weather_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    state VARCHAR(100) NOT NULL,
    city VARCHAR(100) NOT NULL,
    temperature FLOAT NOT NULL,
    feels_like FLOAT NULL,
    humidity INT NOT NULL,
    wind_speed FLOAT NOT NULL,
    pressure INT NULL,
    visibility FLOAT NULL,
    weather VARCHAR(150) NOT NULL,
    alert_level VARCHAR(50) NOT NULL,
    recorded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_recorded_at (recorded_at DESC),
    INDEX idx_state_city (state, city),
    INDEX idx_alert_level (alert_level)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

SQLITE_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS weather_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    state TEXT NOT NULL,
    city TEXT NOT NULL,
    temperature REAL NOT NULL,
    feels_like REAL NULL,
    humidity INTEGER NOT NULL,
    wind_speed REAL NOT NULL,
    pressure INTEGER NULL,
    visibility REAL NULL,
    weather TEXT NOT NULL,
    alert_level TEXT NOT NULL,
    recorded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""

SQLITE_INDEXES_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_recorded_at ON weather_logs (recorded_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_state_city ON weather_logs (state, city)",
    "CREATE INDEX IF NOT EXISTS idx_alert_level ON weather_logs (alert_level)",
]

OPTIONAL_MYSQL_COLUMNS = {
    "feels_like": "FLOAT NULL",
    "pressure": "INT NULL",
    "visibility": "FLOAT NULL",
}


def _ensure_mysql_schema() -> None:
    global _mysql_initialized
    if _mysql_initialized:
        return

    server_cfg = {k: v for k, v in DB_CONFIG.items() if k != "database"}
    server_cfg["connection_timeout"] = 3
    db_name = DB_CONFIG["database"]

    conn = mysql.connector.connect(**server_cfg)
    try:
        cur = conn.cursor()
        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        cur.execute(f"USE `{db_name}`")
        cur.execute(MYSQL_CREATE_TABLE_SQL)

        # Ensure optional columns exist if the table was created by an older version
        cur.execute("SHOW COLUMNS FROM weather_logs")
        existing_cols = {row[0] for row in cur.fetchall()}
        for col_name, col_def in OPTIONAL_MYSQL_COLUMNS.items():
            if col_name not in existing_cols:
                cur.execute(f"ALTER TABLE weather_logs ADD COLUMN {col_name} {col_def}")

        conn.commit()
        cur.close()
        _mysql_initialized = True
    finally:
        conn.close()


def _get_mysql_conn():
    _ensure_mysql_schema()
    cfg = dict(DB_CONFIG)
    cfg["connection_timeout"] = 3
    return mysql.connector.connect(**cfg)


def _get_sqlite_conn() -> sqlite3.Connection:
    global _sqlite_initialized
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    if not _sqlite_initialized:
        conn.execute(SQLITE_CREATE_TABLE_SQL)
        for idx_sql in SQLITE_INDEXES_SQL:
            conn.execute(idx_sql)
        conn.commit()
        _sqlite_initialized = True
    return conn


def get_db():
    """Return a MySQL connection (kept for backwards compatibility)."""
    return _get_mysql_conn()


def _open_connection() -> tuple[str, Any]:
    """Open a DB connection respecting DB_BACKEND (auto | mysql | sqlite)."""
    global _last_backend_info

    if DB_BACKEND == "sqlite":
        conn = _get_sqlite_conn()
        _last_backend_info = {
            "backend": "sqlite",
            "connected": True,
            "detail": f"SQLite ({SQLITE_PATH})",
        }
        return "sqlite", conn

    try:
        conn = _get_mysql_conn()
        _last_backend_info = {
            "backend": "mysql",
            "connected": True,
            "detail": f"MySQL ({DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']})",
        }
        return "mysql", conn
    except MySQLError as exc:
        if DB_BACKEND == "mysql":
            _last_backend_info = {
                "backend": "mysql",
                "connected": False,
                "detail": str(exc),
            }
            raise
        conn = _get_sqlite_conn()
        _last_backend_info = {
            "backend": "sqlite",
            "connected": True,
            "detail": f"SQLite fallback (MySQL unavailable: {exc.msg})",
        }
        return "sqlite", conn


def get_db_status() -> dict[str, Any]:
    """Probe the active database backend and return status metadata."""
    try:
        _, conn = _open_connection()
        conn.close()
    except Exception as exc:  # pragma: no cover - defensive
        return {
            "backend": DB_BACKEND,
            "connected": False,
            "detail": str(exc),
        }
    return dict(_last_backend_info)


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
    return datetime.now()


def _normalize_row(row: dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    data["recorded_at"] = _parse_timestamp(data.get("recorded_at"))
    return data


def log_weather(
    state: str,
    city: str,
    temperature: float,
    humidity: int,
    wind_speed: float,
    weather: str,
    alert_level: str,
    feels_like: float | None = None,
    pressure: int | None = None,
    visibility: float | None = None,
) -> int:
    """Insert a weather observation and return its row ID."""
    backend, conn = _open_connection()
    placeholder = "?" if backend == "sqlite" else "%s"
    cols = (
        "state, city, temperature, feels_like, humidity, wind_speed, "
        "pressure, visibility, weather, alert_level"
    )
    placeholders = ", ".join([placeholder] * 10)
    sql = f"INSERT INTO weather_logs ({cols}) VALUES ({placeholders})"
    params = (
        state,
        city,
        temperature,
        feels_like,
        humidity,
        wind_speed,
        pressure,
        visibility,
        weather,
        alert_level,
    )
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        conn.commit()
        row_id = cur.lastrowid
        cur.close()
        return int(row_id or 0)
    finally:
        conn.close()


def get_weather_history(
    search: str = "",
    state: str = "",
    alert: str = "",
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Fetch filtered weather log records ordered newest first."""
    backend, conn = _open_connection()
    ph = "?" if backend == "sqlite" else "%s"

    clauses: list[str] = []
    params: list[Any] = []

    if search:
        like_term = f"%{search.strip()}%"
        clauses.append(f"(city LIKE {ph} OR state LIKE {ph} OR weather LIKE {ph})")
        params.extend([like_term, like_term, like_term])

    if state:
        clauses.append(f"state = {ph}")
        params.append(state.strip())

    if alert:
        clauses.append(f"alert_level = {ph}")
        params.append(alert.strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    safe_limit = max(1, min(int(limit), 1000))
    sql = f"SELECT * FROM weather_logs {where_sql} ORDER BY recorded_at DESC LIMIT {ph}"
    params.append(safe_limit)

    try:
        if backend == "sqlite":
            cur = conn.execute(sql, params)
            rows = [_normalize_row(dict(r)) for r in cur.fetchall()]
        else:
            cur = conn.cursor(dictionary=True)
            cur.execute(sql, params)
            rows = [_normalize_row(r) for r in cur.fetchall()]
            cur.close()
        return rows
    finally:
        conn.close()


def get_history_stats() -> dict[str, Any]:
    """Return aggregate statistics across the entire weather_logs table."""
    backend, conn = _open_connection()
    sql = """
        SELECT
            COUNT(*) AS total_records,
            COUNT(DISTINCT state) AS states_count,
            COUNT(DISTINCT city) AS cities_count,
            AVG(temperature) AS avg_temp,
            SUM(CASE WHEN alert_level != 'Normal' THEN 1 ELSE 0 END) AS active_alerts
        FROM weather_logs
    """
    try:
        if backend == "sqlite":
            row = dict(conn.execute(sql).fetchone())
        else:
            cur = conn.cursor(dictionary=True)
            cur.execute(sql)
            row = cur.fetchone() or {}
            cur.close()
        return {
            "total_records": int(row.get("total_records") or 0),
            "states_count": int(row.get("states_count") or 0),
            "cities_count": int(row.get("cities_count") or 0),
            "avg_temp": round(float(row["avg_temp"]), 1) if row.get("avg_temp") is not None else None,
            "active_alerts": int(row.get("active_alerts") or 0),
        }
    finally:
        conn.close()


def get_logged_states() -> list[str]:
    """Return distinct states present in weather_logs."""
    backend, conn = _open_connection()
    sql = "SELECT DISTINCT state FROM weather_logs ORDER BY state ASC"
    try:
        if backend == "sqlite":
            return [r[0] for r in conn.execute(sql).fetchall() if r[0]]
        cur = conn.cursor()
        cur.execute(sql)
        states = [r[0] for r in cur.fetchall() if r[0]]
        cur.close()
        return states
    finally:
        conn.close()


def delete_weather_log(log_id: int) -> bool:
    """Delete a single weather log row by ID."""
    backend, conn = _open_connection()
    ph = "?" if backend == "sqlite" else "%s"
    try:
        cur = conn.cursor()
        cur.execute(f"DELETE FROM weather_logs WHERE id = {ph}", (log_id,))
        conn.commit()
        deleted = cur.rowcount > 0
        cur.close()
        return deleted
    finally:
        conn.close()


def clear_weather_history() -> int:
    """Delete all weather log rows and return how many were removed."""
    _, conn = _open_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM weather_logs")
        conn.commit()
        count = cur.rowcount or 0
        cur.close()
        return int(count)
    finally:
        conn.close()
