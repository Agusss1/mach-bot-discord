"""Enumeraciones compartidas del dominio."""

from __future__ import annotations

from enum import StrEnum


class SimulationStatus(StrEnum):
    SETUP = "setup"  # configurándose, todavía no comenzó
    ACTIVE = "active"
    PAUSED = "paused"
    FINISHED = "finished"


class AutonomyDomain(StrEnum):
    REFORM_EVALUATION = "reform_evaluation"
    REFORM_APPROVAL = "reform_approval"
    MILITARY_RESOLUTION = "military_resolution"
    CONSEQUENCE_APPLICATION = "consequence_application"
    TIME_UPDATES = "time_updates"


class AutonomyMode(StrEnum):
    AUTOMATIC = "automatic"
    REQUIRES_APPROVAL = "requires_approval"
    EVALUATION_ONLY = "evaluation_only"
    DISABLED = "disabled"


class TickTrigger(StrEnum):
    SCHEDULER = "scheduler"  # actualización periódica automática
    MANUAL = "manual"  # forzada por un administrador / Battle Master
    APPROVAL = "approval"  # programada y aprobada manualmente


class TickRunStatus(StrEnum):
    COMPLETED = "completed"


class ActorType(StrEnum):
    USER = "user"
    SYSTEM = "system"
    SCHEDULER = "scheduler"


STATUS_LABELS_ES = {
    SimulationStatus.SETUP: "En configuración",
    SimulationStatus.ACTIVE: "Activa",
    SimulationStatus.PAUSED: "Pausada",
    SimulationStatus.FINISHED: "Finalizada",
}

DOMAIN_LABELS_ES = {
    AutonomyDomain.REFORM_EVALUATION: "Evaluación de reformas",
    AutonomyDomain.REFORM_APPROVAL: "Aprobación de reformas",
    AutonomyDomain.MILITARY_RESOLUTION: "Resolución de movimientos militares",
    AutonomyDomain.CONSEQUENCE_APPLICATION: "Aplicación de consecuencias",
    AutonomyDomain.TIME_UPDATES: "Actualizaciones temporales",
}

MODE_LABELS_ES = {
    AutonomyMode.AUTOMATIC: "Automático",
    AutonomyMode.REQUIRES_APPROVAL: "Requiere aprobación",
    AutonomyMode.EVALUATION_ONLY: "Solo evaluación",
    AutonomyMode.DISABLED: "Desactivado",
}
