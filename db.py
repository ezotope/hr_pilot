import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

load_dotenv()

DB_DRIVER = os.getenv("APP_DB_DRIVER", "sqlite").lower()

# SQLite defaults
DB_PATH = Path("data/workers.db")

# Postgres config (used if DB_DRIVER == 'postgres')
PG_HOST = os.getenv("POSTGRES_HOST", "localhost")
PG_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
PG_DB = os.getenv("POSTGRES_DB", "rusal_pilot")
PG_USER = os.getenv("POSTGRES_USER", "postgres")
PG_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")

try:
	if DB_DRIVER == "postgres":
		import psycopg2
		from psycopg2.extras import RealDictCursor
except Exception:
	# psycopg2 may be absent if user stays on sqlite
	pass


SQLITE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS workers (
	id INTEGER PRIMARY KEY AUTOINCREMENT,
	mrz_document_number TEXT,
	surname TEXT,
	given_names TEXT,
	nationality TEXT,
	date_of_birth TEXT,
	sex TEXT,
	date_of_expiry TEXT,
	personal_number TEXT,
	issuing_state TEXT,
	image_path TEXT,
	agency_code TEXT,
	agency_name TEXT,
	raw_mrz TEXT,
	created_at TEXT DEFAULT (datetime('now')),
	updated_at TEXT DEFAULT (datetime('now'))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_workers_key
	ON workers(mrz_document_number, date_of_birth, date_of_expiry);
"""

POSTGRES_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS workers (
	id SERIAL PRIMARY KEY,
	mrz_document_number TEXT,
	surname TEXT,
	given_names TEXT,
	nationality TEXT,
	date_of_birth TEXT,
	sex TEXT,
	date_of_expiry TEXT,
	personal_number TEXT,
	issuing_state TEXT,
	image_path TEXT,
	agency_code TEXT,
	agency_name TEXT,
	raw_mrz TEXT,
	created_at TIMESTAMPTZ DEFAULT now(),
	updated_at TIMESTAMPTZ DEFAULT now(),
	CONSTRAINT uq_workers_key UNIQUE (mrz_document_number, date_of_birth, date_of_expiry)
);
"""


def ensure_dirs() -> None:
	Path("data").mkdir(parents=True, exist_ok=True)
	Path("data/images").mkdir(parents=True, exist_ok=True)


def _get_sqlite_conn() -> sqlite3.Connection:
	ensure_dirs()
	conn = sqlite3.connect(DB_PATH)
	conn.row_factory = sqlite3.Row
	return conn


def _get_postgres_conn() -> Any:
	conn = psycopg2.connect(
		host=PG_HOST,
		port=PG_PORT,
		database=PG_DB,
		user=PG_USER,
		password=PG_PASSWORD,
	)
	return conn


def init_db() -> None:
	if DB_DRIVER == "postgres":
		with _get_postgres_conn() as conn:
			with conn.cursor() as cur:
				# Ensure base table exists
				cur.execute(POSTGRES_SCHEMA_SQL)
				# Idempotently add new columns if upgrading existing DB
				cur.execute(
					"""
					SELECT column_name FROM information_schema.columns
					WHERE table_name='workers'
					"""
				)
				cols = {row[0] for row in cur.fetchall()}
				if "agency_code" not in cols:
					cur.execute("ALTER TABLE workers ADD COLUMN agency_code TEXT")
				if "agency_name" not in cols:
					cur.execute("ALTER TABLE workers ADD COLUMN agency_name TEXT")
				conn.commit()
	else:
		with _get_sqlite_conn() as conn:
			conn.executescript(SQLITE_SCHEMA_SQL)
			# Add new columns idempotently if upgrading existing DB
			cols = {row[1] for row in conn.execute("PRAGMA table_info(workers)")}
			if "agency_code" not in cols:
				conn.execute("ALTER TABLE workers ADD COLUMN agency_code TEXT")
			if "agency_name" not in cols:
				conn.execute("ALTER TABLE workers ADD COLUMN agency_name TEXT")
			conn.commit()


def upsert_worker(worker: Dict[str, Any]) -> int:
	"""Insert/update worker and return id."""
	columns = [
		"mrz_document_number","surname","given_names","nationality",
		"date_of_birth","sex","date_of_expiry","personal_number",
		"issuing_state","image_path","agency_code","agency_name","raw_mrz",
	]
	if DB_DRIVER == "postgres":
		placeholders = ",".join(["%s"] * len(columns))
		values = [worker.get(c) for c in columns]
		insert_sql = f"""
			INSERT INTO workers ({','.join(columns)})
			VALUES ({placeholders})
			ON CONFLICT (mrz_document_number, date_of_birth, date_of_expiry)
			DO UPDATE SET
				surname = EXCLUDED.surname,
				given_names = EXCLUDED.given_names,
				nationality = EXCLUDED.nationality,
				sex = EXCLUDED.sex,
				personal_number = EXCLUDED.personal_number,
				issuing_state = EXCLUDED.issuing_state,
				image_path = EXCLUDED.image_path,
				raw_mrz = EXCLUDED.raw_mrz,
				mrz_document_number = EXCLUDED.mrz_document_number,
				date_of_birth = EXCLUDED.date_of_birth,
				date_of_expiry = EXCLUDED.date_of_expiry,
				updated_at = now()
			RETURNING id
		"""
		with _get_postgres_conn() as conn:
			with conn.cursor() as cur:
				cur.execute(insert_sql, values)
				row = cur.fetchone()
				conn.commit()
				return int(row[0])
	else:
		# SQLite: emulate upsert via select/update/insert
		keys = (
			worker.get("mrz_document_number"),
			worker.get("date_of_birth"),
			worker.get("date_of_expiry"),
		)
		with _get_sqlite_conn() as conn:
			row = conn.execute(
				"""
				SELECT id FROM workers
				WHERE mrz_document_number = ? AND date_of_birth = ? AND date_of_expiry = ?
				""",
				keys,
			).fetchone()
			if row:
				worker_id = int(row["id"]) 
				set_clause = ", ".join([f"{c} = ?" for c in columns])
				values = [worker.get(c) for c in columns]
				values.append(worker_id)
				conn.execute(
					f"UPDATE workers SET {set_clause}, updated_at = datetime('now') WHERE id = ?",
					values,
				)
				return worker_id
			else:
				placeholders = ",".join(["?"] * len(columns))
				values = [worker.get(c) for c in columns]
				cur = conn.execute(
					f"INSERT INTO workers ({','.join(columns)}) VALUES ({placeholders})",
					values,
				)
				return int(cur.lastrowid)


def get_workers(agency_code: Optional[str] = None) -> List[Dict[str, Any]]:
	if DB_DRIVER == "postgres":
		with _get_postgres_conn() as conn:
			with conn.cursor(cursor_factory=RealDictCursor) as cur:
				if agency_code:
					cur.execute(
						"SELECT * FROM workers WHERE agency_code = %s ORDER BY surname, created_at DESC",
						(agency_code,),
					)
				else:
					cur.execute(
						"SELECT * FROM workers ORDER BY agency_code NULLS LAST, surname, created_at DESC"
					)
				rows = cur.fetchall()
				return [dict(r) for r in rows]
	else:
		with _get_sqlite_conn() as conn:
			if agency_code:
				return list(
					conn.execute(
						"SELECT * FROM workers WHERE agency_code = ? ORDER BY surname, created_at DESC",
						(agency_code,),
					)
				)
			return list(
				conn.execute(
					"SELECT * FROM workers ORDER BY agency_code IS NULL, agency_code, surname, created_at DESC"
				)
			)


def get_worker(worker_id: int) -> Optional[Dict[str, Any]]:
	if DB_DRIVER == "postgres":
		with _get_postgres_conn() as conn:
			with conn.cursor(cursor_factory=RealDictCursor) as cur:
				cur.execute("SELECT * FROM workers WHERE id = %s", (worker_id,))
				row = cur.fetchone()
				return dict(row) if row else None
	else:
		with _get_sqlite_conn() as conn:
			row = conn.execute("SELECT * FROM workers WHERE id = ?", (worker_id,)).fetchone()
			return row


def update_worker(worker_id: int, fields: Dict[str, Any]) -> None:
	if not fields:
		return
	if DB_DRIVER == "postgres":
		set_clause = ", ".join([f"{k} = %s" for k in fields.keys()])
		values = list(fields.values()) + [worker_id]
		with _get_postgres_conn() as conn:
			with conn.cursor() as cur:
				cur.execute(
					f"UPDATE workers SET {set_clause}, updated_at = now() WHERE id = %s",
					values,
				)
				conn.commit()
	else:
		set_clause = ", ".join([f"{k} = ?" for k in fields.keys()])
		values = list(fields.values()) + [worker_id]
		with _get_sqlite_conn() as conn:
			conn.execute(
				f"UPDATE workers SET {set_clause}, updated_at = datetime('now') WHERE id = ?",
				values,
			)


def delete_worker(worker_id: int) -> None:
	if DB_DRIVER == "postgres":
		with _get_postgres_conn() as conn:
			with conn.cursor() as cur:
				cur.execute("DELETE FROM workers WHERE id = %s", (worker_id,))
				conn.commit()
	else:
		with _get_sqlite_conn() as conn:
			conn.execute("DELETE FROM workers WHERE id = ?", (worker_id,))
