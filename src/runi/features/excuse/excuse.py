from datetime import date, datetime
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

from runi.config import WAR_RESET_TIMEZONE
from runi.utils import log
from runi.features.clan_wars.clans import find_member_clan
from .modal import ExcuseSubmissionModal, excuse_date_bounds

if TYPE_CHECKING:
	from runi.main import RuniClient


class Excuse(commands.Cog):
	def __init__(self, bot: "RuniClient"):
		self.bot = bot
		self.delete_expired_excuses.start()

	def cog_unload(self):
		self.delete_expired_excuses.cancel()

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

	@app_commands.command(name="removeexcuse", description="[Admin] Remove an excuse submission and end its excusal.")
	@app_commands.guild_only()
	@app_commands.default_permissions(administrator=True)
	@app_commands.describe(thread="The forum post thread for the excuse to remove.")
	async def removeexcuse(self, interaction: discord.Interaction, thread: discord.Thread):
		guild = interaction.guild
		assert guild is not None

		if thread.guild.id != guild.id:
			embed = self.bot.embed_renderer.render("clan_excuse_remove_wrong_guild", {})
			await interaction.response.send_message(embed=embed, ephemeral=True)
			return

		try:
			excuse_id = await self.bot.db.get_clan_war_excuse_id(guild.id, thread.id)
		except Exception as exc:
			log.error(f"Failed to retrieve excuse record for thread {thread.id}: {exc}")
			embed = self.bot.embed_renderer.render("clan_excuse_remove_failed", {})
			await interaction.response.send_message(embed=embed, ephemeral=True)
			return

		if excuse_id is None:
			embed = self.bot.embed_renderer.render("clan_excuse_not_tracked", {})
			await interaction.response.send_message(embed=embed, ephemeral=True)
			return

		try:
			await self.bot.db.delete_clan_war_excuse(excuse_id)
		except Exception as exc:
			log.error(f"Failed to remove excuse record for thread {thread.id}: {exc}")
			embed = self.bot.embed_renderer.render("clan_excuse_remove_failed", {})
			await interaction.response.send_message(embed=embed, ephemeral=True)
			return

		try:
			await thread.delete(reason=f"Excuse submission removed by {interaction.user}")
		except discord.NotFound:
			pass
		except discord.HTTPException as exc:
			log.error(f"Failed to delete removed excuse thread {thread.id}: {exc}")
			embed = self.bot.embed_renderer.render("clan_excuse_post_delete_failed", {})
			await interaction.response.send_message(embed=embed, ephemeral=True)
			return

		embed = self.bot.embed_renderer.render("clan_excuse_removed", {})
		await interaction.response.send_message(embed=embed, ephemeral=True)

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
			thread_with_message = await channel.create_thread(name=member_name, content=body, allowed_mentions=discord.AllowedMentions.none())

		except discord.HTTPException as exc:
			log.error(f"Failed to post excuse for clan '{clan['name']}' to forum {channel.id}: {exc}")
			embed = self.bot.embed_renderer.render("clan_excused_post_failed", {})
			await self._send_excuse_followup(interaction, embed)
			return

		try:
			await self.bot.db.create_clan_war_excuse(
				guild_id=guild.id,
				clan_id=clan["clan_id"],
				user_id=interaction.user.id,
				start_date=start.isoformat(),
				end_date=end.isoformat(),
				thread_id=thread_with_message.thread.id,
			)
		except Exception as exc:
			log.error(f"Failed to save excuse record for thread {thread_with_message.thread.id}: {exc}")
			try:
				await thread_with_message.thread.delete(reason="Failed to persist excuse record")
			except discord.HTTPException as delete_exc:
				log.error(f"Failed to remove untracked excuse thread {thread_with_message.thread.id}: {delete_exc}")
			embed = self.bot.embed_renderer.render("clan_excused_post_failed", {})
			await self._send_excuse_followup(interaction, embed)
			return

		embed = self.bot.embed_renderer.render("clan_excused_submitted", {
			"name": clan["name"],
			"channel": channel.mention,
		})
		await self._send_excuse_followup(interaction, embed)

	@tasks.loop(hours=1)
	async def delete_expired_excuses(self):
		today = datetime.now(WAR_RESET_TIMEZONE).date().isoformat()
		try:
			excuses = await self.bot.db.get_expired_clan_war_excuses(today)
		except Exception as exc:
			log.error(f"Failed to retrieve expired excuse threads: {exc}")
			return

		for excuse in excuses:
			guild = self.bot.get_guild(excuse["guild_id"])
			if guild is None:
				continue

			try:
				thread = guild.get_thread(excuse["thread_id"])
				if thread is None:
					thread = await self.bot.fetch_channel(excuse["thread_id"])
				await thread.delete(reason="Excuse period ended")
			except discord.NotFound:
				pass
			except discord.HTTPException as exc:
				log.error(f"Failed to delete expired excuse thread {excuse['thread_id']}: {exc}")
				continue

			try:
				await self.bot.db.delete_clan_war_excuse(excuse["excuse_id"])
			except Exception as exc:
				log.error(f"Failed to remove expired excuse record for thread {excuse['thread_id']}: {exc}")

	@delete_expired_excuses.before_loop
	async def before_delete_expired_excuses(self):
		await self.bot.wait_until_ready()

	async def _command_error(self, interaction: discord.Interaction, error: Exception):
		log.error(f"Excuse command error: {error}")
		raise error

	excusedchannel.error(_command_error)
	excusedchannel.autocomplete("clan")(_clan_autocomplete)


async def setup(bot: "RuniClient"):
	await bot.add_cog(Excuse(bot))
