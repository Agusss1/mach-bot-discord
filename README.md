# MACH — Motor de simulación geopolítica para Discord

MACH convierte cada servidor de Discord en una partida geopolítica independiente: el administrador configura
el mundo (fecha histórica, velocidad, autonomía), los jugadores toman decisiones y MACH interpreta, evalúa,
arbitra y resuelve.

> Estado: **Etapas 1 y 2** — arquitectura, configuración de servidores, reloj de partida persistente,
> sistema de actualizaciones (ciclos), autonomía por servidor y auditoría.
> Ver [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md).

## Requisitos

* Python 3.11+
* Una aplicación de bot en el [Discord Developer Portal](https://discord.com/developers/applications)
  con los scopes `bot` y `applications.commands`. No requiere intents privilegiados.

## Instalación

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # completar DISCORD_TOKEN
python -m mach         # aplica migraciones y arranca el bot
```

Para PostgreSQL: `pip install -e ".[postgres]"` y `DATABASE_URL=postgresql+asyncpg://…`.

## Comandos

| Comando | Quién | Qué hace |
|---|---|---|
| `/partida setup` | Admin | Panel visual: fecha inicial, velocidad, frecuencia, zona horaria, canal, iniciar |
| `/partida estado` | Todos | Fecha simulada, estado, próxima actualización, tiempo transcurrido |
| `/partida roles` | Admin | Rol de Battle Master y rol de administración de MACH |
| `/partida finalizar` | Admin | Finaliza la partida |
| `/tiempo pausar` · `reanudar` | Battle Master | Pausa / reanuda |
| `/tiempo ciclo [dias]` | Battle Master | Ejecuta ya una actualización completa |
| `/tiempo avanzar` · `retroceder` · `fijar-fecha` | Admin | Corrección de fecha (sin procesar sistemas) |
| `/tiempo historial` | Todos | Últimas actualizaciones |
| `/autonomia ver` · `configurar` | Todos / Admin | Autonomía por dominio en este servidor |
| `/auditoria` | Battle Master | Registro de operaciones |

Administrador = permiso *Gestionar servidor* o el rol de administración configurado.

## Pruebas

```bash
pytest
```
