"""Verificación de nuevos miembros con desafío (contra bots y cuentas automáticas)."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from mach_seguridad import ui
from mach_seguridad.bot import MachSecurity, UserError


class CaptchaModal(discord.ui.Modal, title="Verificación"):
    answer = discord.ui.TextInput(label="Respuesta", max_length=4)

    def __init__(self, bot: MachSecurity, question: str) -> None:
        super().__init__()
        self.bot = bot
        self.answer.label = question[:45]

    async def on_submit(self, interaction: discord.Interaction) -> None:
        g, user = interaction.guild, interaction.user
        result = self.bot.captchas.check(g.id, user.id, self.answer.value)
        if result != "ok":
            msg = {"wrong": "Respuesta incorrecta. Volvé a intentarlo.",
                   "locked": "Demasiados intentos. Presioná el botón para un desafío nuevo.",
                   "expired": "El desafío expiró. Presioná el botón otra vez."}[result]
            return await interaction.response.send_message(embed=ui.error(msg), ephemeral=True)
        role = g.get_role((await self.bot.cfg(g.id)).get("verified_role_id") or 0)
        if role is None:
            return await interaction.response.send_message(embed=ui.error("El rol de verificado no existe."), ephemeral=True)
        try:
            await user.add_roles(role, reason="Verificación superada")
        except discord.HTTPException:
            return await interaction.response.send_message(embed=ui.error("No pude darte el rol. Avisá a un administrador."), ephemeral=True)
        await interaction.response.send_message(embed=ui.ok(f"¡Verificado! Ya tenés {role.mention}."), ephemeral=True)
        await self.bot.log_event(g, ui.embed("Verificación", f"{user.mention} se verificó", ui.GREEN))


class VerifyButton(discord.ui.DynamicItem[discord.ui.Button], template=r"mach:verify:(?P<g>\d+)"):
    def __init__(self, guild_id: int) -> None:
        super().__init__(discord.ui.Button(label="Verificarme", emoji="✅", style=discord.ButtonStyle.success,
                                           custom_id=f"mach:verify:{guild_id}"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):  # type: ignore[override]
        return cls(int(match["g"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        bot: MachSecurity = interaction.client  # type: ignore[assignment]
        cfg = await bot.cfg(interaction.guild_id)
        if not cfg["verification"]["enabled"]:
            return await interaction.response.send_message(embed=ui.error("La verificación está desactivada."), ephemeral=True)
        role_id = cfg.get("verified_role_id")
        if role_id and any(r.id == role_id for r in interaction.user.roles):
            return await interaction.response.send_message(embed=ui.ok("Ya estás verificado."), ephemeral=True)
        question = bot.captchas.new(interaction.guild_id, interaction.user.id)
        await interaction.response.send_modal(CaptchaModal(bot, question))


class Verification(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot
        bot.add_dynamic_items(VerifyButton)

    @app_commands.command(name="verificacion", description="Publica el panel de verificación y define el rol que otorga")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def setup_verification(self, interaction: discord.Interaction, rol: discord.Role,
                                 canal: discord.TextChannel) -> None:
        g = interaction.guild
        if rol >= g.me.top_role or rol.managed:
            raise UserError("Ese rol está por encima del mío o lo gestiona una integración.")
        cfg = await self.bot.cfg(g.id)
        cfg["verified_role_id"] = rol.id
        cfg["verification"]["enabled"] = True
        await self.bot.save_cfg(g.id, cfg)
        view = discord.ui.View(timeout=None)
        view.add_item(VerifyButton(g.id))
        await canal.send(embed=ui.embed("Verificación", "Para acceder al servidor, presioná el botón y respondé "
                                        "una pregunta simple. Así frenamos bots y cuentas automáticas.", ui.BLUE),
                         view=view)
        tip = (f"Para que sea obligatoria: quitale a @everyone *Ver canales* en los canales del servidor y dáselo a "
               f"{rol.mention}, dejando visible solo {canal.mention}.")
        await interaction.response.send_message(embed=ui.ok(f"Panel publicado en {canal.mention}.\n\n{tip}"), ephemeral=True)


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Verification(bot))
