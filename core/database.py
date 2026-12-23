import sqlite3
from .config import settings


def init_db():
    with sqlite3.connect(settings.DB_NAME, check_same_thread=False) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute('''
            CREATE TABLE IF NOT EXISTS users (
                email TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS tn_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                user TEXT NOT NULL,
                description TEXT NOT NULL,
                file_path TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user) REFERENCES users(email) ON DELETE CASCADE
            )
        ''')
        columns = {row[1] for row in conn.execute("PRAGMA table_info(tn_files)").fetchall()}
        if "file_name" not in columns:
            conn.execute("ALTER TABLE tn_files ADD COLUMN file_name TEXT NOT NULL DEFAULT ''")
        conn.commit()


def get_db():
    conn = sqlite3.connect(settings.DB_NAME, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


