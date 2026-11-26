"""Modelos ORM. Importar este paquete registra todas las tablas en Base.metadata.

Regla de aislamiento: toda tabla de estado de partida lleva ``guild_id`` y toda
consulta de servicio filtra por él. La base histórica (etapa 3) es la única
información compartida entre servidores, y es de solo lectura para las partidas.
"""

from mach.models.audit import AuditEntry
from mach.models.autonomy import AutonomyPolicy
from mach.models.clock import GameClock, TickRun
from mach.models.events import GameEvent
from mach.models.guild import Guild

__all__ = ["AuditEntry", "AutonomyPolicy", "GameClock", "GameEvent", "Guild", "TickRun"]
