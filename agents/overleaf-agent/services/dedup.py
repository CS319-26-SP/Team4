import hashlib
import sqlite3
from pathlib import Path

from models.schemas import ReviewFinding


DB_PATH = Path("findings_cache.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS findings_cache (
            id_hash TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            job_id TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    return conn


def finding_hash(project_id: str, finding: ReviewFinding) -> str:
    payload = "||".join(
        [
            project_id or "unknown",
            finding.target_text or "",
            finding.comment_body[:60] if finding.comment_body else "",
            finding.suggestion[:60] if finding.suggestion else "",
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def is_duplicate_finding(project_id: str, finding: ReviewFinding) -> bool:
    id_hash = finding_hash(project_id, finding)
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM findings_cache WHERE id_hash = ?",
            (id_hash,),
        ).fetchone()
    return row is not None


def cache_finding(project_id: str, job_id: str, finding: ReviewFinding) -> None:
    id_hash = finding_hash(project_id, finding)
    with _connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO findings_cache (id_hash, project_id, job_id) VALUES (?, ?, ?)",
            (id_hash, project_id, job_id),
        )
        conn.commit()
