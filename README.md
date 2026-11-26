# MACH — Motor de simulación geopolítica para Discord

MACH convierte cada servidor de Discord en una partida geopolítica independiente: el administrador configura
el mundo (fecha histórica, velocidad, autonomía), los jugadores toman decisiones y MACH interpreta, evalúa,
arbitra y resuelve.

> Estado: **Etapas 1 a 3** — arquitectura, configuración de servidores, reloj de partida persistente,
> sistema de actualizaciones (ciclos), autonomía por servidor, auditoría y base histórica 2000-2026
> (Banco Mundial, SIPRI, IISS, Wikidata, UCDP) consultable a la fecha de cada partida.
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

## Despliegue sin instalar nada (Railway, desde el navegador)

1. Entrá a <https://railway.com> e iniciá sesión con tu cuenta de GitHub.
2. **New Project → Deploy from GitHub repo →** `mach-bot-discord`. En *Settings → Source* elegí la rama de trabajo.
3. En el proyecto: **+ Create → Database → PostgreSQL** (para que los datos de las partidas no se pierdan).
4. En el servicio del bot, pestaña **Variables**:
   * `DISCORD_TOKEN` = el token del bot
   * `DATABASE_URL` = `${{Postgres.DATABASE_URL}}` (referencia a la base creada en el paso 3)
5. Railway detecta el `Dockerfile`, construye y arranca el bot. Cada push a la rama lo vuelve a desplegar.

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
| `/pais perfil` | Todos | Perfil histórico de un país a la fecha de la partida: economía, fuerzas armadas, gobierno, conflictos |
| `/pais dato` | Todos | Un indicador con fuente, alternativas y evolución |
| `/fuentes` | Todos | Fuentes de la base histórica y su estado |

Administrador = permiso *Gestionar servidor* o el rol de administración configurado.

## Pruebas

```bash
pytest
```
