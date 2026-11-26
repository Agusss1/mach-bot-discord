"""Snapshot versionado de la base histórica dentro del repositorio.

Permite que MACH funcione sin acceso a las APIs: al iniciar, si la base no
tiene la versión del snapshot, se carga. Los importadores (CLI) lo regeneran.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mach.core.simtime import utcnow
from mach.db import Database
from mach.models import (
    Country, FactCountry, HistoricalFact, ImportBatch, Indicator, KnowledgeMeta, KnowledgeSource, Observation,
)

log = logging.getLogger(__name__)
SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshot"
TABLES = [KnowledgeSource, Indicator, Country, Observation, HistoricalFact, FactCountry]
DATE_COLS = {"period_start", "period_end", "start_date", "end_date"}
DATETIME_COLS = {"retrieved_at"}
CHUNK = 5000


def _ser(v):
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return v


def _de(col: str, v):
    if v is None:
        return None
    if col in DATE_COLS:
        return date.fromisoformat(v)
    if col in DATETIME_COLS:
        return datetime.fromisoformat(v)
    return v


async def export_snapshot(db: Database, directory: Path = SNAPSHOT_DIR) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    manifest: dict = {"created_at": utcnow().isoformat(), "tables": {}}
    digest = hashlib.sha256()
    async with db.session() as s:
        for model in TABLES:
            cols = [c.name for c in model.__table__.columns if c.name != "batch_id"]
            order = list(model.__table__.primary_key.columns)
            rows = (await s.execute(select(*[model.__table__.c[c] for c in cols]).order_by(*order))).all()
            lines = [json.dumps(dict(zip(cols, map(_ser, r))), ensure_ascii=False, sort_keys=True) for r in rows]
            payload = ("\n".join(lines) + "\n").encode("utf-8")
            digest.update(model.__tablename__.encode())
            digest.update(payload)
            path = directory / f"{model.__tablename__}.jsonl.gz"
            with gzip.GzipFile(path, "wb", mtime=0) as fh:  # mtime=0: archivo reproducible
                fh.write(payload)
            manifest["tables"][model.__tablename__] = len(rows)
        batches = (await s.scalars(select(ImportBatch).where(ImportBatch.status == "completed")
                                   .order_by(ImportBatch.id))).all()
        latest = {}
        for b in batches:
            latest[b.importer] = {"source": b.source_code, "finished_at": b.finished_at.isoformat(), "details": b.details}
        manifest["imports"] = latest
    manifest["version"] = digest.hexdigest()[:16]
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", "utf-8")
    return manifest


def read_manifest(directory: Path = SNAPSHOT_DIR) -> dict | None:
    path = directory / "manifest.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else None


async def current_version(session: AsyncSession) -> str | None:
    row = await session.get(KnowledgeMeta, "snapshot_version")
    return row.value if row else None


async def load_snapshot(db: Database, directory: Path = SNAPSHOT_DIR, force: bool = False) -> bool:
    """Carga el snapshot si la base no tiene esa versión. Devuelve True si cargó."""
    manifest = read_manifest(directory)
    if manifest is None:
        log.warning("No hay snapshot de la base histórica en %s", directory)
        return False
    async with db.session() as s:
        if not force and await current_version(s) == manifest["version"]:
            return False
        for model in reversed(TABLES):
            await s.execute(delete(model))
        for model in TABLES:
            path = directory / f"{model.__tablename__}.jsonl.gz"
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                buf = []
                for line in fh:
                    if not line.strip():
                        continue
                    rec = json.loads(line)
                    buf.append({k: _de(k, v) for k, v in rec.items()})
                    if len(buf) >= CHUNK:
                        await s.execute(model.__table__.insert(), buf)
                        buf = []
                if buf:
                    await s.execute(model.__table__.insert(), buf)
        await s.merge(KnowledgeMeta(key="snapshot_version", value=manifest["version"]))
        s.add(ImportBatch(source_code="SNAPSHOT", importer="snapshot", origin="snapshot", status="completed",
                          finished_at=utcnow(), rows=sum(manifest["tables"].values()),
                          details={"version": manifest["version"], "imports": manifest.get("imports", {})}))
    log.info("Base histórica cargada desde snapshot %s (%s)", manifest["version"], manifest["tables"])
    return True


async def counts(session: AsyncSession) -> dict[str, int]:
    out = {}
    for model in TABLES:
        out[model.__tablename__] = await session.scalar(select(func.count()).select_from(model))
    return out
