"""Auditoría de seguridad del servidor: lógica pura sobre una "foto" del servidor."""

from __future__ import annotations

from dataclasses import dataclass, field

DANGEROUS = ("administrator", "manage_guild", "manage_roles", "manage_channels", "manage_webhooks",
             "ban_members", "kick_members", "mention_everyone", "manage_expressions")
BOT_NEEDS = ("view_audit_log", "manage_roles", "manage_channels", "ban_members", "kick_members",
             "moderate_members", "manage_messages", "manage_guild")


@dataclass
class RoleInfo:
    name: str
    position: int
    perms: set[str]
    managed: bool = False
    members: int = 0


@dataclass
class GuildFacts:
    verification_level: int  # 0 ninguno … 4 máximo
    mfa_required: bool
    content_filter_all: bool
    everyone_perms: set[str]
    roles: list[RoleInfo]
    bot_top_position: int
    bot_perms: set[str]
    log_channel: bool
    modules: dict[str, bool]
    trusted_count: int = 0


@dataclass
class Check:
    ok: bool
    weight: int
    title: str
    advice: str = ""
    warn_only: bool = False


@dataclass
class AuditReport:
    score: int
    checks: list[Check] = field(default_factory=list)


def run_audit(f: GuildFacts) -> AuditReport:
    c: list[Check] = []
    missing = [p for p in BOT_NEEDS if p not in f.bot_perms and "administrator" not in f.bot_perms]
    c.append(Check(not missing, 20, "MACH tiene los permisos que necesita",
                   f"Faltan: {', '.join(missing)}." if missing else ""))
    above = [r.name for r in f.roles if not r.managed and r.position > f.bot_top_position
             and (r.perms & set(DANGEROUS))]
    c.append(Check(not above, 15, "El rol de MACH está por encima de los roles con poder",
                   f"Subí el rol de MACH por encima de: {', '.join(above[:5])}. Si no, no podrá frenar a quien los tenga."
                   if above else ""))
    bad_everyone = sorted(f.everyone_perms & set(DANGEROUS))
    c.append(Check(not bad_everyone, 15, "@everyone no tiene permisos peligrosos",
                   f"Quitale a @everyone: {', '.join(bad_everyone)}." if bad_everyone else ""))
    admins = [r.name for r in f.roles if "administrator" in r.perms and not r.managed]
    c.append(Check(len(admins) <= 2, 8, "Pocos roles con Administrador",
                   f"{len(admins)} roles tienen Administrador ({', '.join(admins[:5])}). Usá permisos específicos."
                   if len(admins) > 2 else ""))
    c.append(Check(f.verification_level >= 2, 8, "Nivel de verificación medio o superior",
                   "Servidor → Seguridad: subí el nivel de verificación a Medio o Alto."))
    c.append(Check(f.mfa_required, 8, "2FA obligatorio para moderadores",
                   "Servidor → Seguridad: activá 'Requerir 2FA para moderación'."))
    c.append(Check(f.content_filter_all, 4, "Filtro de contenido explícito para todos",
                   "Servidor → Seguridad: filtrá contenido de todos los miembros."))
    c.append(Check(f.log_channel, 7, "Canal de registros configurado", "Usá `/seguridad setup`."))
    for key, label, w in (("antinuke", "Anti-nuke activo", 7), ("antiraid", "Anti-raid activo", 4),
                          ("automod", "Anti-spam activo", 4)):
        c.append(Check(f.modules.get(key, False), w, label, f"Activalo con `/seguridad modulo {key}`."))
    total = sum(x.weight for x in c)
    got = sum(x.weight for x in c if x.ok)
    return AuditReport(round(100 * got / total), c)
