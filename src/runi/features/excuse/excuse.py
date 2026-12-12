from datetime import date
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from runi.utils import log
from runi.features.clan_wars.clans import find_member_clan
from .modal import ExcuseSubmissionModal, excuse_date_bounds

if TYPE_CHECKING:
	from runi.main import RuniClient


class Excuse(commands.Cog):
	def __init__(self, bot: "RuniClient"):
		self.bot = bot

	async def _clan_autocomplete(self, interaction: discord.Interaction, current: str) -> list[app_commands.Choice[int]]:
		guild = interaction.guild
		if guild is None:
			return []
		try:
			clans = await self.bot.db.get_clans(guild.id)
		except Exception as exc:
			log.error(f"Clan autocomplete: failed to load clans for guild {guild.id}: {exc}")
			return []
		return [
			app_commands.Choice(name=clan["name"], value=clan["clan_id"])
			for clan in clans if current.lower() in clan["name"].lower()
		][:25]

	@app_commands.command(name="excusedchannel", description="[Admin] Set where a clan's excuse submissions are posted.")
	@app_commands.describe(clan="Which registered clan this forum is for.", channel="The Forum channel where excuses should be posted.")
	@app_commands.default_permissions(administrator=True)
	async def excusedchannel(self, interaction: discord.Interaction, clan: int, channel: discord.ForumChannel):
		guild = interaction.guild
		assert guild is not None

		clan_row = await self.bot.db.get_clan(clan)
		if not clan_row or clan_row["guild_id"] != guild.id:
			embed = self.bot.embed_renderer.render("clan_not_found", {})
			await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=5)
			return

		if channel.type is not discord.ChannelType.forum:
			embed = self.bot.embed_renderer.render("clan_excused_forum_required", {})
			await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=5)
			return

		await self.bot.db.set_excused_channel(clan, channel.id)
		embed = self.bot.embed_renderer.render("clan_excused_channel_updated", {
			"name": clan_row["name"],
			"channel": channel.mention,
		})
		await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=5)

	@app_commands.command(name="excuse", description="Start an excuse submission for your clan.")
	@app_commands.guild_only()
	async def excuse(self, interaction: discord.Interaction):
		guild = interaction.guild
		assert guild is not None

		clans = await self.bot.db.get_clans(guild.id)
		clan = find_member_clan(interaction.user, clans) if isinstance(interaction.user, discord.Member) else None
		if clan is None:
			embed = self.bot.embed_renderer.render("clan_excused_no_role", {})
			await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=5)
			return

		if not clan["excused_channel_id"]:
			embed = self.bot.embed_renderer.render("clan_excused_no_channel", {"name": clan["name"]})
			await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=5)
			return

		await interaction.response.send_modal(ExcuseSubmissionModal(self))

	async def _send_excuse_followup(self, interaction: discord.Interaction, embed: discord.Embed) -> None:
		message = await interaction.followup.send(embed=embed, ephemeral=True, wait=True)
		if message:
			await message.delete(delay=5)

	async def _submit_excuse(self, interaction: discord.Interaction, start: date, end: date, reason: str) -> None:
		guild = interaction.guild
		assert guild is not None

		clans = await self.bot.db.get_clans(guild.id)
		clan = find_member_clan(interaction.user, clans) if isinstance(interaction.user, discord.Member) else None
		if clan is None:
			embed = self.bot.embed_renderer.render("clan_excused_no_role", {})
			await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=5)
			return

		if not clan["excused_channel_id"]:
			embed = self.bot.embed_renderer.render("clan_excused_no_channel", {"name": clan["name"]})
			await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=5)
			return

		earliest_start, earliest_till, latest = excuse_date_bounds()
		if start < earliest_start or end < earliest_till or end > latest or start > end or not reason.strip() or len(reason) > 1000:
			embed = self.bot.embed_renderer.render("clan_excused_invalid_details", {})
			await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=5)
			return

		await interaction.response.defer(ephemeral=True)
		channel = guild.get_channel(clan["excused_channel_id"])
		if channel is None:
			try:
				channel = await guild.fetch_channel(clan["excused_channel_id"])
			except discord.HTTPException:
				channel = None

		if not isinstance(channel, discord.ForumChannel) or channel.type is not discord.ChannelType.forum or channel.guild.id != guild.id:
			embed = self.bot.embed_renderer.render("clan_excused_no_channel", {"name": clan["name"]})
			await self._send_excuse_followup(interaction, embed)
			return

		member_name = getattr(interaction.user, "display_name", None) or interaction.user.name
		body = f"**From:** {start.strftime('%d/%m/%Y')}\n**Till:** {end.strftime('%d/%m/%Y')}\n\n**Reason:**\n{reason.strip()}"
		try:
			await channel.create_thread(name=member_name, content=body, allowed_mentions=discord.AllowedMentions.none())
		except discord.HTTPException as exc:
			log.error(f"Failed to post excuse for clan '{clan['name']}' to forum {channel.id}: {exc}")
			embed = self.bot.embed_renderer.render("clan_excused_post_failed", {})
			await self._send_excuse_followup(interaction, embed)
			return

		embed = self.bot.embed_renderer.render("clan_excused_submitted", {
			"name": clan["name"],
			"channel": channel.mention,
		})
		await self._send_excuse_followup(interaction, embed)

	async def _command_error(self, interaction: discord.Interaction, error: Exception):
		log.error(f"Excuse command error: {error}")
		raise error

	excusedchannel.error(_command_error)
	excusedchannel.autocomplete("clan")(_clan_autocomplete)


async def setup(bot: "RuniClient"):
	await bot.add_cog(Excuse(bot))
