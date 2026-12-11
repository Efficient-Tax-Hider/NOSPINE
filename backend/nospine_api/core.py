from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

APP_HOME = Path(os.environ.get("NOSPINE_HOME", Path.home() / ".nospine")).expanduser()
DB_PATH = APP_HOME / "nospine.db"
MODELS_DIR = APP_HOME / "models"
PLUGINS_DIR = APP_HOME / "plugins"
OUTPUT_DIR = APP_HOME / "exports"
KEYRING_SERVICE = "nospine-desktop"


def ensure_dirs() -> None:
    for path in (APP_HOME, MODELS_DIR, PLUGINS_DIR, OUTPUT_DIR):
        path.mkdir(parents=True, exist_ok=True)


def connect() -> sqlite3.Connection:
    ensure_dirs()
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def initialize_db() -> None:
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL DEFAULT '',
                language TEXT NOT NULL DEFAULT 'en', content TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS bibles (
                project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
                content_json TEXT NOT NULL, locked INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS api_connections (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, base_url TEXT NOT NULL,
                spec_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS model_routes (
                task TEXT PRIMARY KEY, engine TEXT NOT NULL, model TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, source TEXT,
                date TEXT, units REAL, revenue REAL, currency TEXT
            );
            """
        )


def json_response(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-")
    return cleaned[:100] or "untitled"


def absolute_child(base: Path, relative: str) -> Path:
    resolved_base = base.resolve()
    target = (resolved_base / relative).resolve()
    if target != resolved_base and resolved_base not in target.parents:
        raise ValueError("Path must stay inside the selected NOSPINE folder")
    return target


if getattr(sys, "frozen", False):
    ensure_dirs()
