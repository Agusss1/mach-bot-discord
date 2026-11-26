# MACH — Diagnóstico técnico y arquitectura (Etapa 1)

## 1. Diagnóstico del proyecto existente

Inspección realizada sobre el repositorio `mach-bot-discord` (rama de trabajo y `origin`):

| Aspecto | Hallazgo |
|---|---|
| Código | **Ninguno.** El repositorio no tenía commits ni archivos; el remoto también estaba vacío. |
| Lenguaje / framework | No definidos. |
| Base de datos | No existía. |
| Sistema de comandos | No existía. |
| Dependencias | Ninguna. |
| Funcionalidades implementadas | Ninguna. |

**Conclusión:** no hay componentes que preservar ni interfaces que respetar. La arquitectura se diseña desde cero,
priorizando que las etapas 3 a 7 (y los sistemas futuros: economía, diplomacia, elecciones, inteligencia,
comercio…) se agreguen **sin reconstruir** lo ya hecho.

## 2. Decisiones tecnológicas

| Componente | Elección | Motivo |
|---|---|---|
| Lenguaje | **Python 3.11+** | Ecosistema de datos (World Bank, FMI, SIPRI, OWID se procesan con pandas/CSV/APIs), tipado moderno, async nativo. |
| Discord | **discord.py 2.x** | Slash commands, embeds, botones, menús, modales y vistas persistentes. |
| Persistencia | **SQLAlchemy 2.0 (async)** + **Alembic** | ORM relacional, migraciones versionadas. |
| Motor SQL | **SQLite** (desarrollo) / **PostgreSQL** (producción) | Mismo código; se cambia solo `DATABASE_URL`. |
| Tareas programadas | Planificador asyncio propio, respaldado por la base | El estado del reloj vive en la base: sobrevive a reinicios, no depende de un cron externo. |
| Pruebas | pytest + pytest-asyncio | |
| IA (etapas 4-6) | Capa de interpretación aislada (Claude API) | Interpreta lenguaje natural → estructura validada. **Nunca** escribe en el estado directamente. |

## 3. Capas

```
┌──────────────────────────────────────────────────────────────┐
│ 5. Interfaz Discord      mach/bot/  (cogs, vistas, embeds)    │  ← solo presenta y traduce
├──────────────────────────────────────────────────────────────┤
│ 6. Autonomía             mach/services/autonomy.py            │  ← decide: auto / aprobación / …
│ 7. Auditoría             mach/services/audit.py               │  ← todo cambio queda registrado
├──────────────────────────────────────────────────────────────┤
│ 4. Motor de evaluación   mach/evaluation/   (etapas 4-5)      │  ← IA interpreta, reglas calculan
│ 3. Motor de simulación   mach/engine/  (ticks + sistemas)     │  ← avanza el mundo
├──────────────────────────────────────────────────────────────┤
│ 2. Estado de la partida  mach/models/  (todo con guild_id)    │
│ 1. Datos históricos      mach/knowledge/  (etapa 3, compartido│
│                          y de solo lectura para las partidas) │
└──────────────────────────────────────────────────────────────┘
```

Reglas de dependencia:

* `engine/`, `services/`, `models/`, `core/` **no importan `discord`**. El motor se puede ejecutar desde
  pruebas, una CLI o una futura API web.
* `bot/` llama a servicios y al motor; nunca escribe en la base por su cuenta.
* La IA (cuando exista) produce **propuestas estructuradas** que pasan por validación y por el
  motor de reglas. Los números (recursos, unidades, presupuestos) salen de la base, no del modelo.

## 4. Aislamiento por servidor

* Un servidor de Discord = una partida. La clave es `guild_id`.
* **Toda** tabla de estado de partida lleva `guild_id` (FK a `guilds`, `ON DELETE CASCADE`) y todo servicio
  recibe `guild_id` explícito. No existen consultas de estado sin ese filtro.
* La autonomía, las reglas, el reloj, la auditoría y los acontecimientos son por servidor. **No hay
  configuración global** de partida; las variables de entorno son solo técnicas.
* La base histórica (etapa 3) es la única información compartida y es de solo lectura desde las partidas.
  Cuando una partida diverge de la historia (p. ej. una reforma cambia el PIB), la divergencia se guarda en
  tablas de estado **de esa partida**, nunca en la base histórica.
* Si MACH sale de un servidor, los datos se conservan (`guilds.left_at`) y la partida continúa si vuelve.

## 5. Reloj y ciclos (implementado en la Etapa 2)

* `game_clocks`: fecha inicial, fecha actual, días por ciclo, intervalo real, zona horaria, estado
  (`setup`/`active`/`paused`/`finished`), número de ciclo, próximo vencimiento. Totalmente independiente de la
  fecha real del sistema.
* **Ciclo (tick):** el motor ejecuta, en orden, los *sistemas* registrados sobre la ventana
  `[fecha_actual, fecha_actual + días)` y luego avanza la fecha. Todo en **una transacción**.
* **Idempotencia** (triple protección):
  1. El llamador indica `expected_tick`; si el reloj ya avanzó, el ciclo se descarta.
  2. Bloqueo optimista por `version` en `game_clocks`.
  3. Restricción única `(guild_id, tick_number)` en `tick_runs` y `(guild_id, dedupe_key)` en `game_events`.
* **Caídas del bot:** al volver, recupera hasta `MAX_CATCHUP_TICKS` ciclos atrasados y luego se realinea al
  presente, registrando cuántos se omitieron (evita "avalanchas" de 40 ciclos tras un corte largo).
* **Fallos:** si un sistema falla, el ciclo completo se revierte; se registra en auditoría y tras
  `MAX_CONSECUTIVE_TICK_FAILURES` fallos la partida se pausa sola y se avisa.
* **Autonomía de actualizaciones temporales:** *Automático* → el planificador procesa;
  *Requiere aprobación* / *Solo evaluación* → se publica un aviso con botón de aprobación persistente;
  *Desactivado* → el tiempo avanza solo manualmente.
* **Correcciones administrativas** (`/tiempo avanzar|retroceder|fijar-fecha`) cambian la fecha **sin**
  procesar sistemas y quedan auditadas. Para avanzar procesando, `/tiempo ciclo dias:N`.

### Interfaz para sistemas futuros

```python
class TickSystem(Protocol):
    name: str
    order: int            # orden de ejecución dentro del ciclo
    async def run(self, ctx: TickContext) -> None: ...
```

`TickContext` da acceso a la sesión de base de datos, `guild_id`, ventana simulada, número de ciclo, política de
autonomía del servidor, `summary` y `emit_event(...)` (crónica deduplicada). Reformas, movimientos militares,
economía, diplomacia, elecciones, etc. serán sistemas independientes que se registran en el motor.

Orden previsto: 100 movimientos militares → 200 reformas → 300 consecuencias programadas → 400 economía →
… → 1000 crónica.

## 6. Base de conocimientos histórica (implementada en la Etapa 3)

### Estado actual

| Fuente | Qué aporta | Registros | Estado |
|---|---|---|---|
| Banco Mundial (WDI) | 217 países con nombres en español; PIB, crecimiento, inflación, desempleo, comercio, estructura productiva, energía, demografía, superficie, infraestructura | ~120.000 | ✅ importada |
| Banco Mundial (WGI) | Estabilidad política, efectividad del gobierno, estado de derecho, corrupción, calidad regulatoria, rendición de cuentas (0-100) | incl. arriba | ✅ importada |
| SIPRI (vía Banco Mundial) | Gasto militar (US$, % PIB, % gasto público), 2000-2025 | incl. arriba | ✅ importada |
| IISS (vía Banco Mundial) | Personal de las fuerzas armadas (serie hasta 2020) | incl. arriba | ✅ importada |
| Wikidata | 2.771 mandatos de jefes de Estado y de Gobierno con fechas exactas | 2.771 | ✅ importada |
| UCDP/PRIO ACD 26.1 | 150 conflictos armados 2000-2025, participantes e intensidad **por año** | 150 | ✅ importada |
| FMI (WEO) | Deuda pública, resultado fiscal, cuenta corriente, proyecciones; Taiwán | — | ⚠️ importador listo; el sitio del FMI rechazó (403) las descargas desde el entorno de desarrollo. Ejecutar `python -m mach.knowledge import imf` desde otro equipo y regenerar el snapshot. |

Pendiente de fuentes estructuradas abiertas: inventario de equipamiento militar (blindados, aviación,
flota), tratados, sanciones y alianzas. Hasta que se incorporen, MACH informa *Sin datos*.

### Funcionamiento

* `mach/knowledge/importers/*`: un módulo por fuente. Cada importación reemplaza por completo los datos de
  su fuente en una transacción (idempotente) y queda registrada en `kb_import_batches`. Si una fuente
  falla, las demás continúan y se conservan los datos previos de la que falló.
* `mach/knowledge/snapshot/`: copia versionada y comprimida (~2 MB) incluida en el repositorio. Al iniciar,
  el bot la carga si la versión cambió, así funciona sin acceso a las APIs.
* `KnowledgeBase` (consulta): `value(país, indicador, fecha)` devuelve el dato del período que contiene la
  fecha o, si no existe, el último anterior marcado como desactualizado; **nunca** un dato posterior a la
  fecha (sin anacronismos). Elige fuente por prioridad, prefiere datos confirmados a estimaciones y expone
  las alternativas. Sin datos → `Unknown` explícito.
* Conflictos: UCDP es anual y cubre hasta 2025. Para 2026 se muestran los conflictos activos al cierre de
  2025 con un aviso explícito de que su continuidad no está confirmada.
* Correspondencia de países UCDP (códigos Gleditsch-Ward) → ISO3: lista oficial de Gleditsch + nombres del
  Banco Mundial + correspondencias explícitas documentadas en el código.

```
python -m mach.knowledge import all       # actualizar desde las fuentes oficiales
python -m mach.knowledge export           # regenerar el snapshot del repositorio
python -m mach.knowledge status
```

### Diseño de referencia

Objetivo: datos **consultables, con procedencia y sin inventar**.

```
knowledge_sources       id, code (WB, IMF_WEO, SIPRI_MILEX, UCDP, UN_POP, OWID, CIA_WFB, NATIONAL…),
                        name, url, license, default_reliability
countries               iso3 (PK), iso2, name_es, name_en, region, subregion, capital, valid_from, valid_to
                        (permite cambios: Sudán del Sur 2011, Kosovo, etc.)
indicators              code (PK, p. ej. gdp_current_usd, inflation_cpi, milex_usd, active_personnel),
                        domain (economy|military|demography|geography|politics), unit, description
observations            country_iso3, indicator_code, period_start, period_end, value, unit,
                        source_id, source_ref (código de serie original), retrieved_at, reliability,
                        is_estimate, notes, import_batch_id
                        UNIQUE(country, indicator, period_start, source_id)
historical_facts        country_iso3, kind (government|election|coup|war|treaty|sanction|alliance|crisis|reform|
                        territorial_change), title, start_date, end_date, participants (JSON),
                        attributes (JSON), source_id, source_ref, retrieved_at, reliability
government_periods      country_iso3, head_of_state, head_of_government, party/coalition, regime_type,
                        start_date, end_date, source…
import_batches          id, source_id, started_at, finished_at, status, rows_in, rows_upserted, errors (auditoría)
```

* **Importadores modulares** (`mach/knowledge/importers/<fuente>.py`): cada uno descarga *un* dataset
  concreto (API del Banco Mundial, WEO del FMI, SIPRI Military Expenditure, UCDP/PRIO, OWID…), lo
  normaliza a `observations`/`historical_facts` y registra un `import_batch`. Se ejecutan por CLI, no en el bot.
* **Consulta temporal:** `knowledge.get(country, indicator, at=fecha)` devuelve el valor vigente a esa fecha
  **con su fuente, unidad y confiabilidad**, o `Unknown` explícito. Jamás interpola silenciosamente; si se
  permite una estimación, se marca `is_estimate` y se muestra como tal.
* **Conflicto entre fuentes:** se guardan todas; la consulta elige por prioridad de fuente configurable y
  expone las alternativas.
* **Capacidades militares detalladas** (equipamiento por tipo): las fuentes abiertas estructuradas son
  limitadas (SIPRI Arms Transfers, World Bank para personal). Se modelarán como `observations` con
  confiabilidad explícita, y la partida podrá completarlas manualmente (Battle Master) como *supuestos
  explícitos de partida*, separados de los datos históricos.

## 7. Estado de partida previsto (etapas 4-6)

```
nations                 guild_id, iso3, player_user_id, display_name, joined_at
                        (país controlado en la partida; se inicializa desde la base histórica a la fecha inicial)
nation_state            guild_id, iso3, indicator_code, value, unit, origin (historical|simulated|bm_override),
                        valid_from, set_by_tick           ← divergencia de la partida respecto de la historia
reforms                 guild_id, id, iso3, name, category, description, objectives, scope, budget,
                        status (draft|evaluating|needs_changes|awaiting_approval|approved|partial|rejected|
                        in_progress|completed|failed), evaluation (JSON estructurado), submitted_by, …
reform_stages           reform_id, order, name, duration_days, start_date, progress, outcome, effects (JSON)
scheduled_effects       guild_id, source_type/id, apply_on (fecha simulada), target, delta, applied_tick
                        (consecuencias de mediano y largo plazo; se aplican en el ciclo que corresponda)
military_units          guild_id, id, iso3, branch, kind, personnel, equipment (JSON), readiness, wear,
                        location_id, status (available|moving|deployed|engaged|recovering)
locations               guild_id|NULL, id, name, iso3, lat, lon, kind (base|port|airfield|region)
military_movements      guild_id, id, iso3, kind, units (JSON), origin, destination, objective, resources,
                        start_date, eta, status, evaluation (JSON), result (JSON)
approvals               guild_id, id, subject_type/id, domain, requested_at, decided_by, decision, notes
```

Un movimiento **reserva** los efectivos de las unidades involucradas (estado `moving`) hasta que el ciclo lo
resuelve; no pueden asignarse a dos operaciones a la vez.

## 8. Arbitraje con IA (etapas 4-6)

Flujo de una reforma o movimiento:

1. **Interpretación (IA):** texto del jugador → JSON validado (`ReformProposal`, `MovementOrder`). Si faltan
   datos, MACH los pide; nunca los inventa.
2. **Contexto (determinista):** se reúne el estado de la partida + datos históricos vigentes a la fecha
   simulada, con su incertidumbre.
3. **Evaluación:** reglas deterministas calculan capacidades y costos verificables; la IA aporta el análisis
   cualitativo (riesgos, resistencias, compatibilidad) dentro de rangos que las reglas acotan. Se registra la
   semilla de azar para reproducibilidad.
4. **Autonomía:** según el dominio y el servidor, se aplica, se pide aprobación o solo se informa.
5. **Aplicación:** solo el motor modifica el estado, en un ciclo, con auditoría.

Salvaguarda: el módulo militar trabaja con resultados abstractos y estratégicos (completado, retraso,
desgaste, tensión diplomática). No produce instrucciones tácticas reales.

## 9. Hoja de ruta

| Etapa | Contenido | Estado |
|---|---|---|
| 1 | Diagnóstico y arquitectura | ✅ este documento |
| 2 | Configuración de servidores, calendario simulado, ciclos, autonomía base, auditoría | ✅ implementada |
| 3 | Base histórica 2000-2026, fuentes e importadores | ✅ implementada (FMI pendiente de descarga) |
| 4 | Motor de reformas | pendiente |
| 5 | Motor de movimientos militares | pendiente |
| 6 | Autonomía completa, aprobaciones, resultados en Discord | pendiente (base lista) |
| 7 | Pruebas de aislamiento, persistencia y consistencia | parcial (suite de la etapa 2) |
