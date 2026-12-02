# 🛡️ MACH — Seguridad avanzada para tu servidor de Discord

**MACH no espera a que el daño ocurra: lo anticipa, lo frena, lo revierte y lo documenta.**

La mayoría de los bots de seguridad hacen una sola cosa: cuentan acciones y banean cuando alguien se pasa de un límite. **MACH es un centro de operaciones completo**: varias capas de defensa conectadas entre sí, un **sistema de riesgo** que aprende de cada usuario y **protocolos de emergencia** que se activan solos. Todo en español, todo configurable y todo registrado.

### [➕ Agregar MACH a mi servidor](https://discord.com/oauth2/authorize?client_id=1575326377501007883&scope=bot+applications.commands&permissions=8)

---

## 💣 Anti-Nuke: tu servidor no se puede destruir
Si alguien, **aunque sea un administrador hackeado**, empieza a borrar canales o roles, banear o expulsar en masa, crear webhooks, agregar bots o darse permisos peligrosos, MACH lo detecta **en tiempo real** desde el registro de auditoría y:
- 🔒 Lo **pone en cuarentena, lo expulsa o lo banea** (vos elegís).
- ↩️ **Revierte el daño**: quita permisos peligrosos recién otorgados, expulsa bots no autorizados y borra los webhooks del atacante.
- 🏛️ **Canales y roles protegidos**: si alguien los toca, se lo castiga al instante y **se recrean solos**.

## 🚪 Anti-Raid + Anti-Bot
- Detecta **entradas masivas** en segundos: pausa invitaciones, sube la verificación y aísla a los que siguen entrando. **Se levanta solo** cuando pasa el peligro.
- Cada cuenta nueva recibe un **puntaje de 0 a 100** según su edad, foto de perfil, nombre visible y patrones de nombre. Las cuentas automatizadas van directo a cuarentena.
- Reconoce **oleadas de cuentas con nombres en serie** (`raider_01`, `Raider-02`…), aunque cambien mayúsculas o símbolos.
- Avisa si entra un **bot no verificado**.

## 🎣 Anti-Phishing de verdad
No depende solo de una lista negra que siempre va un paso atrás. MACH analiza cada enlace y detecta:
- Dominios que **imitan** a Discord o Steam (`dlscord`, `discorcl-gift`, `steamcommunlty`…).
- **Letras falsas** escondidas (punycode).
- Combinaciones de marca con palabras de estafa (`nitro`, `gift`, `free`…).

Atrapa estafas **creadas hace 5 minutos**, sin falsos positivos en sitios reales como GitHub o Steam.

## 💬 Anti-Spam y Anti-Webhook
Flood, mensajes repetidos, menciones masivas, `@everyone`, abuso de mayúsculas, invitaciones a otros servidores y dominios bloqueados. Las sanciones **van subiendo** con cada reincidencia. Los webhooks que spamean, mencionan a todos o mandan estafas **se eliminan al instante**.

## 🧠 Inteligencia algorítmica
- **Puntaje de riesgo por usuario (0-100)** que se reduce a la mitad cada 12 horas. Quien se equivoca una vez no queda marcado para siempre, pero quien acumula señales sube rápido.
  - 🟧 **Riesgo alto** → le quita los permisos peligrosos.
  - 🟥 **Riesgo crítico** → cuarentena automática.
- **Ataques coordinados**: el mismo mensaje enviado por varias cuentas a la vez se borra y las cuentas se aíslan.
- Detecta a quien **escribe en muchos canales a la vez**, a los **recién llegados que publican links** y los **picos anormales de actividad** comparados con lo normal de tu servidor.

## 🚨 Protocolos de emergencia por niveles
| Nivel | Qué hace |
|---|---|
| **1** | Alerta al equipo + modo lento en todos los canales |
| **2** | + Verificación al máximo, invitaciones pausadas y aislamiento de cada nueva entrada |
| **3** | + Bloqueo total de escritura |

Se activan **solos** ante un raid, un nuke, una anomalía o un ataque coordinado (lo configurás vos). Al desactivarlos, **todo vuelve exactamente como estaba**: MACH guarda los permisos previos de cada canal.

## 📡 Centro de operaciones
- `/panel`: **dashboard** con estado, módulos, amenazas de 24 h y 7 días, usuarios de mayor riesgo e incidentes, con botones para actuar.
- `/estadisticas`: gráfico de amenazas detectadas y sanciones.
- `/eventos`: **registro detallado** filtrable por tipo y usuario.
- `/riesgo usuario`: **perfil de riesgo** con historial de incidentes.
- `/seguridad auditoria`: revisa la configuración de tu servidor y te da un **puntaje de 0 a 100** con recomendaciones concretas.
- **Auditoría de administradores**: cada comando que usa un admin queda registrado.

## 📈 Estadísticas de actividad
- `/actividad servidor`: mensajes, usuarios activos, gráfico por día, **quién escribe más**, canales más activos, **hora pico** y **palabras y emojis más usados**.
- `/actividad ranking`, `/actividad palabras` y `/actividad usuario`.
- MACH guarda **solo conteos, nunca el texto** de los mensajes.

## 🔨 Moderación completa
`/advertir` · `/aislar` · `/expulsar` · `/banear` · `/desbanear` · `/limpiar` · `/historial` · `/caso`
Cada sanción es un **caso numerado**: se le avisa al usuario por privado y queda en los registros.

## ✅ Y además
- **Verificación con captcha** mediante un botón, para frenar bots.
- **Tickets de soporte** con canal privado y transcripción al cerrar.
- **Registros completos**: mensajes borrados y editados, ingresos, salidas, roles, apodos, canales y baneos.
- **Modo pánico** y **bloqueo de canales** con un solo comando, y restauración exacta.

---

## ⚡ Configuración en 1 minuto
1. **Agregá MACH** y **subí su rol arriba de todos los demás** (Ajustes del servidor → Roles). *Es obligatorio: Discord no deja que un bot actúe sobre roles más altos que el suyo.*
2. Usá `/seguridad setup`: crea el canal privado de registros y el rol de cuarentena.
3. Usá `/seguridad auditoria` y seguí las recomendaciones.
4. Listo. MACH ya está protegiendo tu servidor las 24 horas.

¿Dudas? `/ayuda` tiene una guía completa con tutorial paso a paso.

---

## 🏆 ¿Por qué MACH?
| | Bot típico | **MACH** |
|---|:---:|:---:|
| Anti-nuke que **revierte** el daño | ❌ | ✅ |
| Canales y roles protegidos con restauración | ❌ | ✅ |
| Phishing sin depender de listas negras | ❌ | ✅ |
| Puntaje de cuentas sospechosas | ⚠️ | ✅ |
| Riesgo por usuario que aprende | ❌ | ✅ |
| Detección de ataques coordinados | ❌ | ✅ |
| Anomalías de actividad | ❌ | ✅ |
| Protocolos de emergencia por niveles | ❌ | ✅ |
| Restauración exacta de permisos | ⚠️ | ✅ |
| Dashboard, estadísticas y auditoría | ⚠️ | ✅ |
| 100 % en español | ⚠️ | ✅ |

### [🛡️ Proteger mi servidor ahora](https://discord.com/oauth2/authorize?client_id=1575326377501007883&scope=bot+applications.commands&permissions=8)
