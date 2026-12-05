from datetime import datetime, UTC
from typing import TYPE_CHECKING

from discord.ext import commands, tasks

from runi.config import WAR_RESET_TIME, BOOST_REWARD_RUNES
from runi.utils import log

if TYPE_CHECKING:
    from runi.main import RuniClient


class BoostRewards(commands.Cog):
    def __init__(self, bot: 'RuniClient'):
        self.bot = bot
        self.monthly_boost_rewards.start()

    def cog_unload(self):
        self.monthly_boost_rewards.cancel()

    async def _reward_active_boosters(self):
        for guild_id in self.bot.guild_ids:
            guild = self.bot.get_guild(guild_id)
            if guild is None:
                continue

            booster_ids = [member.id for member in guild.members if member.premium_since is not None]
            try:
                result = await self.bot.db.add_runes_to_all(guild.id, booster_ids, BOOST_REWARD_RUNES)
            except Exception as ex:
                log.error(f"Monthly boost reward failed for guild {guild.id}: {ex}")
                continue

            if result["total_members"]:
                log.info(f"Awarded {BOOST_REWARD_RUNES:,} Runes to {result['total_members']} server booster(s) in guild {guild.id}.")

    @tasks.loop(time=WAR_RESET_TIME)
    async def monthly_boost_rewards(self):
        if datetime.now(UTC).day != 1:
            return

        await self._reward_active_boosters()

    @monthly_boost_rewards.before_loop
    async def before_monthly_boost_rewards(self):
        await self.bot.wait_until_ready()


async def setup(bot: 'RuniClient'):
    await bot.add_cog(BoostRewards(bot))
