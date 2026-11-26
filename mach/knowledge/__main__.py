"""CLI de la base histórica.

    python -m mach.knowledge import all            # descarga e importa todas las fuentes
    python -m mach.knowledge import worldbank imf  # solo algunas
    python -m mach.knowledge export                # regenera el snapshot del repositorio
    python -m mach.knowledge load [--force]        # carga el snapshot en la base
    python -m mach.knowledge status
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys

from mach.__main__ import run_migrations
from mach.db import Database
from mach.knowledge import snapshot, store
from mach.core.simtime import utcnow
from mach.knowledge.importers import IMPORTERS, ORDER
from mach.models import ImportBatch
from mach.settings import load_settings

log = logging.getLogger("mach.knowledge")


async def _import(db: Database, names: list[str]) -> list[str]:
    """Importa cada fuente por separado; un fallo no detiene a las demás.
    Devuelve las fuentes que fallaron (quedan registradas en kb_import_batches)."""
    failed = []
    for name in [n for n in ORDER if n in names]:
        async with db.session() as s:
            known = await store.known_countries(s)
        log.info("Importando %s…", name)
        fn = IMPORTERS[name]
        try:
            if name == "ucdp":
                result = await asyncio.to_thread(fn, set(known), known)
            else:
                result = await asyncio.to_thread(fn, set(known))
        except Exception as exc:  # la fuente no respondió: se conserva lo que ya había
            log.error("✘ %s falló: %s", name, exc)
            async with db.session() as s:
                s.add(ImportBatch(source_code=name, importer=name, origin="api", status="failed",
                                  finished_at=utcnow(), details={"error": str(exc)[:500]}))
            failed.append(name)
            continue
        async with db.session() as s:
            batch = await store.apply_result(s, result)
        log.info("✔ %s: %d registros (lote %d) %s", name, batch.rows, batch.id,
                 json.dumps(result.details, ensure_ascii=False)[:400])
    return failed


async def _main(args) -> None:
    settings = load_settings()
    db = Database(settings.database_url)
    try:
        if args.cmd == "import":
            names = ORDER if "all" in args.sources else args.sources
            unknown = set(names) - set(IMPORTERS)
            if unknown:
                sys.exit(f"Importadores desconocidos: {unknown}. Disponibles: {', '.join(ORDER)}")
            failed = await _import(db, names)
            if failed:
                log.warning("Fuentes que no se pudieron actualizar: %s (se conservan sus datos previos)", ", ".join(failed))
        elif args.cmd == "export":
            m = await snapshot.export_snapshot(db)
            print(json.dumps(m["tables"], indent=2), "versión", m["version"])
        elif args.cmd == "load":
            print("cargado" if await snapshot.load_snapshot(db, force=args.force) else "sin cambios")
        elif args.cmd == "status":
            async with db.session() as s:
                print(json.dumps(await snapshot.counts(s), indent=2))
                print("versión snapshot en BD:", await snapshot.current_version(s))
    finally:
        await db.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="python -m mach.knowledge")
    sub = p.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("sources", nargs="+", help=f"all | {' | '.join(ORDER)}")
    sub.add_parser("export")
    ld = sub.add_parser("load")
    ld.add_argument("--force", action="store_true")
    sub.add_parser("status")
    args = p.parse_args()
    run_migrations(load_settings().database_url)  # fuera del loop: Alembic usa su propio asyncio.run
    asyncio.run(_main(args))


if __name__ == "__main__":
    main()
