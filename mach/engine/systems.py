"""Sistemas de simulación incluidos por defecto.

En la Etapa 2 solo existe la crónica del calendario. Las etapas siguientes
agregan aquí (o en sus propios módulos) los sistemas de reformas, movimientos
militares, etc., y se registran en ``default_systems``.
"""

from __future__ import annotations

from datetime import date

from mach.core.simtime import MONTHS_ES
from mach.engine.tick import TickContext, TickSystem


class CalendarChronicle:
    """Registra en la crónica el comienzo de cada nuevo año simulado."""

    name = "calendar_chronicle"
    order = 1000  # al final: después de los sistemas que modifican estado

    async def run(self, ctx: TickContext) -> None:
        for year in range(ctx.sim_from.year + 1, ctx.sim_to.year + 1):
            first = date(year, 1, 1)
            if ctx.sim_from < first <= ctx.sim_to:
                await ctx.emit_event(
                    "calendar.new_year",
                    f"Comienza el año {year}",
                    {"year": year},
                    sim_date=first,
                    dedupe_key=f"calendar:year:{year}",
                )
        ctx.summary["calendar"] = {
            "from": ctx.sim_from.isoformat(),
            "to": ctx.sim_to.isoformat(),
            "month_to": MONTHS_ES[ctx.sim_to.month - 1],
        }


def default_systems() -> list[TickSystem]:
    return [CalendarChronicle()]
