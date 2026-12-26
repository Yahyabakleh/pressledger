"""A durable event inbox for a fictional print cooperative."""
import sqlite3
from contextlib import contextmanager
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field


class PrintRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edition: str = Field(pattern=r"^[a-z0-9-]{1,48}$")
    copies: int = Field(strict=True, ge=1, le=100000)


def create_app(path="press.db"):
    api = FastAPI(title="PressLedger", version="1.0")

    @contextmanager
    def transaction():
        db = sqlite3.connect(path, timeout=10)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    with transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS runs(
            id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL,
            edition TEXT NOT NULL, copies INTEGER NOT NULL, applied INTEGER DEFAULT 0)""")
        db.execute("CREATE INDEX IF NOT EXISTS pending ON runs(id) WHERE applied=0")
        db.execute("CREATE TABLE IF NOT EXISTS totals(edition TEXT PRIMARY KEY, copies INTEGER)")

    @api.post("/runs", status_code=201)
    def record(run: PrintRun, response: Response,
               idempotency_key: Annotated[str, Header(min_length=1, max_length=100)]):
        """Retry the same key and payload safely. Changed payloads conflict."""
        with transaction() as db:
            row = db.execute("SELECT id,edition,copies FROM runs WHERE token=?",
                             (idempotency_key,)).fetchone()
            if row:
                if row[1:] != (run.edition, run.copies):
                    raise HTTPException(409, "Key already used for a different run")
                response.status_code = 200
                return {"id": row[0]}
            cursor = db.execute("INSERT INTO runs(token,edition,copies) VALUES(?,?,?)",
                                (idempotency_key, run.edition, run.copies))
            return {"id": cursor.lastrowid}

    @api.post("/process")
    def process(limit: int = 50):
        """Apply one bounded batch. Totals and markers commit together."""
        if not 1 <= limit <= 500:
            raise HTTPException(422, "Batch size must be 1 to 500")
        with transaction() as db:
            batch = db.execute("SELECT id,edition,copies FROM runs WHERE applied=0 ORDER BY id LIMIT ?",
                               (limit,)).fetchall()
            for run_id, edition, copies in batch:
                db.execute("""INSERT INTO totals VALUES(?,?) ON CONFLICT(edition)
                              DO UPDATE SET copies=copies+excluded.copies""", (edition, copies))
                db.execute("UPDATE runs SET applied=1 WHERE id=?", (run_id,))
            return {"processed": len(batch)}

    @api.get("/report")
    def report():
        with transaction() as db:
            return {"copies": dict(db.execute("SELECT edition,copies FROM totals ORDER BY edition")),
                    "pending": db.execute("SELECT count(*) FROM runs WHERE applied=0").fetchone()[0]}

    return api
