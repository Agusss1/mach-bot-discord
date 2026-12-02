"""/ayuda y /help: guía completa con menú por categorías."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from mach_seguridad import ui

PAGES: dict[str, tuple[str, str, str]] = {
    "inicio": ("🏠", "Inicio", (
        "**MACH protege tu servidor las 24 horas.** Detecta ataques, spam y estafas y actúa solo, "
        "dejando todo registrado.\n\n"
        "⚠️ **OBLIGATORIO: el rol de MACH tiene que estar POR ENCIMA de todos los demás roles.**\n"
        "Discord no deja que un bot actúe sobre roles que están más arriba que el suyo. Si MACH queda abajo, "
        "**no va a poder** castigar atacantes, poner cuarentenas, quitar permisos ni restaurar nada. "
        "Mirá cómo hacerlo en **📌 Tutorial: posición del rol** (menú de abajo).\n\n"
        "**Primeros pasos**\n"
        "1. Subí el rol **MACH** arriba de todo (ver tutorial).\n"
        "2. `/seguridad setup` crea el canal privado **#mach-registros** y el rol **Cuarentena**.\n"
        "3. `/seguridad auditoria` te da un puntaje de 0 a 100 y qué mejorar.\n"
        "4. El dueño agrega a sus administradores con `/confianza agregar`.\n\n"
        "Usá el menú de abajo para ver cada sección.")),
    "tutorial": ("📌", "Tutorial: posición del rol", (
        "## ⚠️ Paso obligatorio\n"
        "MACH **solo puede actuar sobre usuarios y roles que estén DEBAJO de su rol**. Es una regla de Discord, "
        "no de MACH. Si un atacante tiene un rol más alto que MACH, **MACH no lo puede frenar**.\n\n"
        "**💻 Desde la PC**\n"
        "1. Clic en el **nombre del servidor** (arriba a la izquierda) → **Ajustes del servidor**.\n"
        "2. Entrá a **Roles**.\n"
        "3. Buscá el rol **MACH** (tiene el mismo nombre que el bot).\n"
        "4. Mantené apretados los **puntitos ⋮⋮** a la izquierda del rol y **arrastralo hasta arriba de todo**.\n"
        "5. Tocá **Guardar cambios** en la barra de abajo.\n\n"
        "**📱 Desde el celular**\n"
        "1. Tocá el **nombre del servidor** → **Ajustes** → **Roles**.\n"
        "2. Arriba a la derecha tocá **Editar** (o mantené apretado un rol).\n"
        "3. Arrastrá **MACH** con las **≡** hasta arriba de la lista y guardá.\n\n"
        "**✅ Cómo quedaría**\n"
        "```\n"
        "1. MACH            ← primero, arriba de todo\n"
        "2. Administrador\n"
        "3. Moderador\n"
        "4. Miembro\n"
        "5. @everyone\n"
        "```\n"
        "**❗ Importante**\n"
        "• Si no podés moverlo, es porque **solo podés mover roles más bajos que tu rol más alto**: lo tiene que "
        "hacer el **dueño del servidor**.\n"
        "• El dueño del servidor siempre está por encima de todo: MACH nunca actúa sobre él.\n"
        "• Cada vez que crees un rol nuevo con permisos altos, revisá que siga **debajo de MACH**.\n"
        "• Comprobalo con `/seguridad auditoria`: te avisa si el rol de MACH está mal ubicado.")),
    "proteccion": ("🛡️", "Protección automática", (
        "**Anti-nuke**: si alguien (aunque sea admin) borra canales o roles, banea o expulsa en masa, crea "
        "webhooks, agrega bots o da permisos peligrosos, MACH lo frena: cuarentena, expulsión o baneo. Revierte "
        "permisos peligrosos, expulsa bots no autorizados y borra webhooks del atacante.\n\n"
        "**Anti-raid**: si entran muchas cuentas de golpe, pausa las invitaciones, sube la verificación y aísla "
        "o expulsa a quienes entran. Se levanta sola. También puede filtrar cuentas recién creadas.\n\n"
        "**Anti-spam**: flood, mensajes repetidos, menciones masivas, @everyone, mayúsculas, invitaciones a "
        "otros servidores y **links de estafa** (dominios que imitan a Discord o Steam, \"Nitro gratis\"). "
        "Borra el mensaje y aísla con sanciones que van subiendo.\n\n"
        "**Anti-bot**: puntúa cada cuenta que entra (edad, foto, nombre) y pone en cuarentena las que parecen "
        "automatizadas. Avisa si entra un bot no verificado.\n\n"
        "**Anti-webhook**: si un webhook spamea, menciona a todos o manda estafas, lo borra al instante.\n\n"
        "*El dueño, los usuarios de confianza y quienes pueden gestionar mensajes no reciben sanciones automáticas.*")),
    "config": ("⚙️", "Configuración", (
        "`/seguridad setup` · prepara canal de registros y rol de cuarentena\n"
        "`/seguridad estado` · cómo está cada módulo\n"
        "`/seguridad auditoria` · puntaje de seguridad y recomendaciones\n"
        "`/seguridad modulo` · activar o desactivar anti-nuke, anti-raid, anti-spam o verificación\n"
        "`/seguridad ajustar` · cambiar límites (mensajes, ingresos, baneos, tiempos…)\n"
        "`/seguridad castigo` · qué hacer con un atacante: cuarentena, expulsar o banear\n"
        "`/seguridad registros` · elegir el canal de registros\n"
        "`/seguridad ignorar` · excluir un canal o rol del anti-spam\n"
        "`/seguridad dominio` · bloquear o desbloquear un sitio web\n\n"
        "`/confianza agregar · quitar · ver` · usuarios exentos del anti-nuke (solo el dueño)")),
    "moderacion": ("🔨", "Moderación", (
        "`/advertir usuario motivo` · registra una advertencia\n"
        "`/aislar usuario duracion` · silencia (ej. `10m`, `2h`, `7d`, máx. 28 días)\n"
        "`/desaislar usuario` · quita el aislamiento\n"
        "`/expulsar usuario` · lo saca del servidor\n"
        "`/banear usuario` · lo banea (opcional: borrar sus mensajes de hasta 7 días)\n"
        "`/desbanear usuario_id` · quita un baneo\n"
        "`/limpiar cantidad [usuario]` · borra hasta 500 mensajes\n"
        "`/historial usuario` · todos sus casos\n"
        "`/caso numero` · detalle de un caso\n\n"
        "Cada sanción es un **caso numerado**, se avisa al usuario por privado y queda en los registros.")),
    "emergencia": ("🚨", "Emergencias", (
        "`/panico activar:True` · **bloquea todos los canales**, pausa las invitaciones y sube la verificación al "
        "máximo. Usalo si te están atacando.\n"
        "`/panico activar:False` · lo deshace y deja los permisos **exactamente como estaban**.\n\n"
        "`/bloqueo activar [canal]` · nadie puede escribir (un canal o todos)\n"
        "`/bloqueo desactivar [canal]` · lo restaura\n\n"
        "**Protocolos de emergencia** (configurables):\n"
        "`/protocolo activar nivel` · 1: modo lento · 2: + verificación máxima, sin invitaciones y aislar a los "
        "nuevos · 3: + bloqueo total\n"
        "`/protocolo desactivar` · restaura todo\n"
        "`/protocolo configurar` · qué hace cada nivel\n"
        "`/protocolo automatico` · qué nivel se activa solo ante raid, nuke, anomalía o ataque coordinado\n"
        "`/protocolo equipo rol` · rol del equipo de seguridad que recibe las alertas\n\n"
        "`/cuarentena-liberar usuario` · saca a alguien de la cuarentena y le devuelve sus roles")),
    "inteligencia": ("🧠", "Inteligencia", (
        "MACH analiza el comportamiento y le da a cada usuario un **puntaje de riesgo de 0 a 100** que baja solo "
        "con el tiempo. Suma por spam, estafas, cuentas sospechosas, ataques, advertencias…\n"
        "• **Riesgo alto (50)**: le quita los permisos peligrosos.\n"
        "• **Riesgo crítico (80)**: cuarentena automática.\n\n"
        "**Detecta además**: el mismo mensaje enviado por varias cuentas (ataque coordinado), oleadas de cuentas "
        "con nombres en serie, alguien escribiendo en muchos canales a la vez, recién llegados que mandan links "
        "y **picos anormales de actividad** del servidor.\n\n"
        "`/riesgo usuario` · perfil de riesgo e historial de incidentes\n"
        "`/riesgo ranking` · los usuarios más peligrosos\n"
        "`/riesgo reiniciar` · pone en cero a alguien (falso positivo)")),
    "operaciones": ("📡", "Centro de operaciones", (
        "`/panel` · **dashboard**: estado, módulos, amenazas, usuarios de riesgo e incidentes, con botones\n"
        "`/estadisticas` · amenazas detectadas y sanciones (24 h, 7 o 30 días)\n"
        "`/eventos [tipo] [usuario]` · registro detallado de todo lo que pasó\n"
        "`/historial` y `/caso` · historial de sanciones\n\n"
        "**Auditoría de administradores**: cada comando de MACH que usa un admin queda registrado "
        "(`/eventos tipo:Comandos de admins`).\n\n"
        "`/protegidos canal · rol · ver` · recursos críticos: si alguien sin confianza los borra o toca, "
        "se lo castiga al instante y **se restauran**.")),
    "actividad": ("📈", "Estadísticas de actividad", (
        "`/actividad servidor [periodo]` · mensajes, usuarios activos, gráfico por día, **quién escribe más**, "
        "canales más activos, **hora pico** y **palabras y emojis más usados**\n"
        "`/actividad ranking` · top 15 de usuarios que más escriben\n"
        "`/actividad palabras` · las 20 palabras más usadas (sin palabras comunes, links ni menciones)\n"
        "`/actividad usuario [@usuario]` · sus mensajes, puesto, % del servidor, canales favoritos y mejor día\n\n"
        "Períodos: hoy, 7, 30 o 90 días. MACH solo guarda **conteos**, nunca el texto de los mensajes. "
        "Se desactiva con `/seguridad modulo`.")),
    "tickets": ("🎫", "Tickets de soporte", (
        "`/ticket panel canal equipo [categoria] [registros]` · publica un menú para abrir tickets "
        "(Ayuda, Error, Sugerencia, Otro)\n"
        "Cada ticket es un **canal privado** entre el usuario y el equipo de soporte.\n\n"
        "`/ticket cerrar [motivo]` o el botón 🔒 · cierra el ticket, guarda la **transcripción** en registros "
        "y se la manda al usuario por privado\n"
        "`/ticket agregar usuario` · `/ticket quitar usuario` · sumar o sacar gente del ticket")),
    "verificacion": ("✅", "Verificación", (
        "`/verificacion rol canal` · publica un panel con botón **Verificarme**. Al tocarlo, el usuario responde "
        "una cuenta simple y recibe el rol. Frena bots y cuentas automáticas.\n\n"
        "**Para que sea obligatoria**: quitale a @everyone *Ver canales* en el servidor, dáselo al rol de "
        "verificado y dejá visible solo el canal de verificación.")),
    "registros": ("📜", "Registros", (
        "En **#mach-registros** queda todo:\n"
        "• mensajes borrados y editados\n• ingresos (avisa si la cuenta es nueva) y salidas\n"
        "• cambios de roles y apodos\n• canales y roles creados o borrados\n• baneos y desbaneos\n"
        "• cada acción de MACH, con alerta **@here** en ataques graves")),
}


class HelpView(discord.ui.View):
    def __init__(self, owner_id: int, current: str = "inicio") -> None:
        super().__init__(timeout=900)
        self.owner_id = owner_id
        select = discord.ui.Select(placeholder="Elegí una sección…", options=[
            discord.SelectOption(label=title, value=key, emoji=emoji, default=key == current)
            for key, (emoji, title, _) in PAGES.items()])
        select.callback = self._on_select
        self.add_item(select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                embed=ui.error("Este menú es de quien usó el comando. Usá `/ayuda` para abrir el tuyo."),
                ephemeral=True)
            return False
        return True

    async def _on_select(self, interaction: discord.Interaction) -> None:
        key = interaction.data["values"][0]
        await interaction.response.edit_message(embed=page(key), view=HelpView(self.owner_id, key))


def page(key: str) -> discord.Embed:
    emoji, title, text = PAGES[key]
    e = ui.embed(f"Ayuda de MACH · {emoji} {title}", text, ui.BLUE)
    return e


class Help(commands.Cog):
    @app_commands.command(name="ayuda", description="Explica todo lo que hace MACH y cómo usarlo")
    async def ayuda(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(embed=page("inicio"), view=HelpView(interaction.user.id))

    @app_commands.command(name="help", description="Guía de MACH (en español)")
    async def help(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(embed=page("inicio"), view=HelpView(interaction.user.id))


async def setup(bot) -> None:
    await bot.add_cog(Help())
