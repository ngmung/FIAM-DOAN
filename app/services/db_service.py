import os
from pathlib import Path
import mysql.connector


def load_env():
    env_path = Path(__file__).resolve().parent.parent / ".env"
    env = {}

    if not env_path.exists():
        return env

    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()

    return env


ENV = load_env()


def get_db_connection():
    return mysql.connector.connect(
        host=ENV.get("DB_HOST", "localhost"),
        user=ENV.get("DB_USER", "root"),
        password=ENV.get("DB_PASSWORD", ""),
        database=ENV.get("DB_NAME", "fiam_db"),
    )


def get_env(key, default=None):
    return ENV.get(key, default)