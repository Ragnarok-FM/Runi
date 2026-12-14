import asyncio
import random
from datetime import datetime, UTC, time as datetime_time
from typing import Optional, TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

from runi.config import (
    WORK_COOLDOWN_SECONDS,
    DAILY_BASE,
    DAILY_STREAK_BONUS,
    DAILY_STREAK_MAX,
    DICE_ROLL_DELAY_SECONDS,
)
from runi.utils import log

if TYPE_CHECKING:
    from runi.main import RuniClient


def _fmt_time(seconds: float) -> str:
    """Turn a raw seconds float into a human-readable countdown string."""
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    if s or not parts:
        parts.append(f"{s}s")
    return " ".join(parts)


def _parse_bet(value: str, balance: int) -> int:
    normalized = value.strip().lower().replace("-", "").replace("_", "")

    if normalized.startswith("bet:"):
        normalized = normalized[4:].strip()

    if normalized == "allin":
        amount = balance
    elif normalized == "half":
        amount = balance // 2
    elif normalized == "quarter":
        amount = balance // 4
    elif normalized.endswith("%"):
        try:
            percentage = int(normalized[:-1])
        except ValueError as error:
            raise ValueError from error

        if not 1 <= percentage <= 100:
            raise ValueError

        amount = balance * percentage // 100
    else:
        try:
            amount = int(normalized)
        except ValueError as error:
            raise ValueError from error

    if amount <= 0:
        raise ValueError

    return amount


# ── /dice helpers ─────────────────────────────────────────────────────────────
DICE_FACES = {1: "⚀", 2: "⚁", 3: "⚂", 4: "⚃", 5: "⚄", 6: "⚅"}


def _dice_line(name: str, dice: list[int] | None) -> str:
    """One row of the dice board. dice=None shows the row as still rolling."""
    if dice is None:
        return f"**{name}**\n🎲 🎲 — *rolling...*"
    faces = " ".join(DICE_FACES[d] for d in dice)
    return f"**{name}**\n{faces}  ({dice[0]} + {dice[1]}) = **{sum(dice)}**"


def _dice_board(player_name: str, player_dice: list[int] | None, runi_dice: list[int] | None) -> str:
    return f"{_dice_line(player_name, player_dice)}\n\n{_dice_line('Runi', runi_dice)}"


# ── /work flavour text ────────────────────────────────────────────────────────
# One of these is picked at random each time /work succeeds or hits its cooldown,
# so the response doesn't feel identical every hour. {earned} / {wait} are filled
# in before the embed is rendered.

WORK_SUCCESS_LINES = [
    "You swung the hammer until your arms gave out and earned {earned:,} :Runes:.",
    "You hammered away at the forge and pocketed {earned:,} :Runes: for your trouble.",
    "Sweat, soot, and a solid hour's work — you earned {earned:,} :Runes:.",
    "You picked up some odd jobs around the forge and walked away with {earned:,} :Runes:.",
    "The Forge Master nodded approvingly and slipped you {earned:,} :Runes:.",
    "You mined, you toiled, you triumphed — {earned:,} :Runes: richer.",
    "You forged ahead (pun intended) and earned {earned:,} :Runes:.",
    "Blood, sweat, and Runes — mostly Runes. You earned {earned:,} :Runes:.",
    "You hustled hard and came back with {earned:,} :Runes: to show for it.",
    "Somebody had to man the anvil. You earned {earned:,} :Runes: for your troubles.",
    "You stoked the forge fires all shift and earned {earned:,} :Runes:.",
    "Honest work, mostly. You earned {earned:,} :Runes:.",
]

WORK_COOLDOWN_LINES = [
    "Your arms are still sore from last shift. Come back in {wait}.",
    "The forge is still hot from your last go — give it {wait}.",
    "Even a legendary blacksmith needs rest. Try again in {wait}.",
    "You're on cooldown, not on strike. Back in {wait}.",
    "The anvil's ready, but you aren't. Come back in {wait}.",
    "One shift an hour keeps the burnout away. Come back in {wait}.",
    "You're forged out for now. Try again in {wait}.",
]

BET_SUGGESTIONS = [
    ("All-in", "allin"),
    ("Half", "half"),
    ("Quarter", "quarter"),
]


async def bet_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    current = current.lower().strip()

    return [
        app_commands.Choice(name=name, value=value)
        for name, value in BET_SUGGESTIONS
        if not current or current in name.lower() or current in value.lower()
    ][:25]

class Economy(commands.Cog):
    def __init__(self, bot: 'RuniClient'):
        self.bot = bot
        self.daily_reminder.start()

    def cog_unload(self):
        self.daily_reminder.cancel()

    @property
    def db(self):
        return self.bot.cogs  # accessed via bot reference below

    @app_commands.command(name="dailyreminder", description="[Admin] Configure the daily reward reminder role and channel.")
    @app_commands.guild_only()
    @app_commands.describe(role="Role to ping when /daily resets.", channel="Channel where the reminder should be posted.")
    @app_commands.default_permissions(administrator=True)
    async def dailyreminder(
        self,
        interaction: discord.Interaction,
        role: discord.Role | None = None,
        channel: discord.TextChannel | None = None,
    ):
        if role is None and channel is None:
            await self.bot.db.clear_daily_reminder(interaction.guild_id)
            await interaction.response.send_message("Daily reminders disabled.", ephemeral=True, delete_after=5)
            return

        if role is None or channel is None:
            await interaction.response.send_message(
                "Provide both a role and channel, or omit both to disable reminders.",
                ephemeral=True,
                delete_after=5,
            )
            return

        await self.bot.db.set_daily_reminder(interaction.guild_id, role.id, channel.id)
        await interaction.response.send_message(
            f"Daily reminders will ping {role.mention} in {channel.mention} at the UTC daily reset.",
            ephemeral=True,
            delete_after=5,
        )

    @tasks.loop(time=datetime_time(hour=0, minute=0, tzinfo=UTC))
    async def daily_reminder(self):
        for guild_id in self.bot.guild_ids:
            try:
                reminder = await self.bot.db.get_daily_reminder(guild_id)
            except Exception as exc:
                log.error(f"Failed to load daily reminder for guild {guild_id}: {exc}")
                continue

            if reminder is None:
                continue

            guild = self.bot.get_guild(guild_id)
            if guild is None:
                continue

            role = guild.get_role(reminder["role_id"])
            channel = guild.get_channel(reminder["channel_id"])
            if role is None or not isinstance(channel, discord.TextChannel):
                continue

            try:
                await channel.send(f"{role.mention} Your daily Runes reward is ready to claim with `/daily`!", allowed_mentions=discord.AllowedMentions(roles=[role]))
            except discord.HTTPException as exc:
                log.error(f"Failed to send daily reminder for guild {guild_id}: {exc}")

    @daily_reminder.before_loop
    async def before_daily_reminder(self):
        await self.bot.wait_until_ready()

    # ── /work ──────────────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="work", description="Work to earn Runes (once per hour).")
    async def work(self, ctx: commands.Context):
        guild = ctx.guild
        assert guild is not None
        result = await self.bot.db.do_work(ctx.author.id, guild.id)

        if not result["success"]:
            wait = _fmt_time(result["wait_seconds"])
            flavor = random.choice(WORK_COOLDOWN_LINES).format(wait=wait)
            embed = self.bot.embed_renderer.render("work_cooldown", {"wait": wait, "flavor": flavor})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        flavor = random.choice(WORK_SUCCESS_LINES).format(earned=result["earned"])
        embed = self.bot.embed_renderer.render("work_success", {
            "earned": result["earned"],
            "balance": result["balance"],
            "cooldown": _fmt_time(WORK_COOLDOWN_SECONDS),
            "flavor": flavor,
        })
        await ctx.send(embed=embed)

    # ── /daily ─────────────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="daily", description="Claim your daily Runes reward.")
    async def daily(self, ctx: commands.Context):
        guild = ctx.guild
        assert guild is not None
        result = await self.bot.db.do_daily(ctx.author.id, guild.id)

        if not result["success"]:
            wait = _fmt_time(result["wait_seconds"])
            embed = self.bot.embed_renderer.render("daily_already_claimed", {"wait": wait})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        streak = result["streak"]
        next_bonus = DAILY_STREAK_BONUS if streak < DAILY_STREAK_MAX else 0
        next_payout = DAILY_BASE + DAILY_STREAK_BONUS * min(streak, DAILY_STREAK_MAX - 1)

        # Build a small streak bar (filled/empty circles)
        display_max = 10
        filled = min(streak, display_max)
        streak_bar = "🔥" * filled + "⬜" * (display_max - filled)
        streak_label = f"Day {streak}" + (f"/{DAILY_STREAK_MAX}" if streak >= DAILY_STREAK_MAX else "")

        footer = (
            f"Tomorrow: {next_payout:,} Runes (+{next_bonus} streak bonus)"
            if streak < DAILY_STREAK_MAX
            else "Max streak reached! You're getting the full bonus every day."
        )

        embed = self.bot.embed_renderer.render("daily_claim", {
            "earned": result["earned"],
            "balance": result["balance"],
            "streak": streak,
            "streak_bar": streak_bar,
            "footer": footer,
        })

        await ctx.send(embed=embed)

    # ── /balance ───────────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="balance", description="Check your (or another user's) Runes balance.")
    @app_commands.describe(member="The member to check (leave blank for yourself).")
    async def balance(self, ctx: commands.Context, member: Optional[discord.Member] = None):
        target = member or ctx.author

        guild = ctx.guild
        assert guild is not None
        user = await self.bot.db.get_user(target.id, guild.id)

        embed = self.bot.embed_renderer.render("balance", {
            "username": target.display_name,
            "runes": user["runeshards"],
            "daily_streak": user["daily_streak"],
            "avatar": target.display_avatar.url,
        })

        await ctx.send(embed=embed)

    # ── /coinflip ──────────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="coinflip", description="Bet your Runes on a coin flip!")
    @app_commands.autocomplete(bet=bet_autocomplete)
    @app_commands.describe(choice="Pick heads or tails.", bet="Enter an amount, whole percentage (i.e. 30%), or preset such as all, half, or quarter.")
    @app_commands.choices(choice=[
        app_commands.Choice(name="Heads", value="heads"),
        app_commands.Choice(name="Tails", value="tails"),
    ])
    async def coinflip(self, ctx: commands.Context, choice: app_commands.Choice[str], bet: str):
        guild = ctx.guild
        assert guild is not None

        user = await self.bot.db.get_user(ctx.author.id, guild.id)

        try:
            bet = _parse_bet(bet, user["runeshards"])
        except ValueError:
            embed = self.bot.embed_renderer.render("slots_invalid_bet", {})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        if bet <= 0:
            embed = self.bot.embed_renderer.render("coinflip_invalid_bet", {})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        result = await self.bot.db.coinflip(ctx.author.id, guild.id, bet, choice.value)

        if not result["success"]:
            embed = self.bot.embed_renderer.render("error_insufficient_funds", {
                "balance": result["balance"]
            })
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return;

        result_label = result["result"].capitalize()

        outcome = "You Won!" if result["won"] else "You Lost!"

        description = (
            f"You bet on **{choice.name}** and won **{result['change']:,} :Runes:**!"
            if result["won"]
            else f"You bet on **{choice.name}** but it landed on **{result_label}**. You lost {result['change']:,} :Runes:."
        )

        embed = self.bot.embed_renderer.render("coinflip_result", {
            "result": result_label,
            "outcome": outcome,
            "description": description,
            "balance": result["balance"]
        })

        message = await ctx.send(embed=embed)

        await self.bot.db.add_gambling_record(
            guild_id=guild.id,
            user_id=ctx.author.id,
            display_name=ctx.author.display_name,
            game="coinflip",
            won=result["won"],
            amount=bet,
            message_url=message.jump_url,
        )

    # ── /slots ───────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="slots", description="Bet your Runes on a slot machine!")
    @app_commands.autocomplete(bet=bet_autocomplete)
    @app_commands.describe(bet="Enter an amount, whole percentage (i.e. 30%), or preset such as all, half, or quarter.")
    async def slots(self, ctx: commands.Context, bet: str):
        guild = ctx.guild
        assert guild is not None

        user = await self.bot.db.get_user(ctx.author.id, guild.id)

        try:
            bet = _parse_bet(bet, user["runeshards"])
        except ValueError:
            embed = self.bot.embed_renderer.render("slots_invalid_bet", {})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        if bet <= 0:
            embed = self.bot.embed_renderer.render("slots_invalid_bet", {})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return


        if user["runeshards"] < bet:
            embed = self.bot.embed_renderer.render("error_insufficient_funds", {
                "balance": user["runeshards"]
            })
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        results = await self.bot.db.spin_slots(ctx.author.id, guild.id, bet)

        if not results["success"]:
            embed = self.bot.embed_renderer.render("error_insufficient_funds", {
                "balance": results["balance"]
            })
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        stages = [
            ("🎰", "🎰", "🎰", 0.6),
            (results["symbols"][0], "🎰", "🎰", 0.5),
            (results["symbols"][0], results["symbols"][1], "🎰", 0.5),
            (results["symbols"][0], results["symbols"][1], results["symbols"][2], 0.8),
        ]

        embed = self.bot.embed_renderer.render("slots_spinning", {
            "slot1": stages[0][0],
            "slot2": stages[0][1],
            "slot3": stages[0][2],
        })
        message = await ctx.send(embed=embed)

        for s1, s2, s3, delay in stages[1:-1]:
            await asyncio.sleep(delay)
            embed = self.bot.embed_renderer.render("slots_spinning", {
                "slot1": s1,
                "slot2": s2,
                "slot3": s3,
            })
            await message.edit(embed=embed)

        await asyncio.sleep(stages[-1][3])

        if results["won"]:
            outcome = "You Won!"
            description = (
                f"You hit **{results['match_type']}**! "
                f"You won **{results['payout']:,} :Runes:**!"
            )
        elif results["payout"] > 0:
            outcome = "You Lost!"
            description = (
                f"You hit **{results['match_type']}**, but the payout was less than "
                f"your bet. You lost **{results['change']:,} :Runes:**."
            )
        else:
            outcome = "You Lost!"
            description = f"No match. You lost **{bet:,} :Runes:**."

        embed = self.bot.embed_renderer.render("slots_result", {
            "slot1": results["symbols"][0],
            "slot2": results["symbols"][1],
            "slot3": results["symbols"][2],
            "outcome": outcome,
            "description": description,
            "balance": results["balance"]
        })
        await message.edit(embed=embed)

        await self.bot.db.add_gambling_record(
            guild_id=guild.id,
            user_id=ctx.author.id,
            display_name=ctx.author.display_name,
            game="slots",
            won=results["won"],
            amount=results["change"],
            message_url=message.jump_url,
        )

    # ── /dice ──────────────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="dice", description="Roll two dice against Runi — highest total wins!")
    @app_commands.autocomplete(bet=bet_autocomplete)
    @app_commands.describe(bet="Enter an amount, whole percentage (i.e. 30%), or preset such as all, half, or quarter.")
    async def dice(self, ctx: commands.Context, bet: str):
        guild = ctx.guild
        assert guild is not None

        user = await self.bot.db.get_user(ctx.author.id, guild.id)

        try:
            bet = _parse_bet(bet, user["runeshards"])
        except ValueError:
            embed = self.bot.embed_renderer.render("slots_invalid_bet", {})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        # Outcome is decided and the balance updated before any animation, so a
        # failed message edit can never leave the bet in limbo.
        result = await self.bot.db.roll_dice(ctx.author.id, guild.id, bet)

        if not result["success"]:
            embed = self.bot.embed_renderer.render("error_insufficient_funds", {
                "balance": result["balance"]
            })
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        player_name = ctx.author.display_name

        # Stage 1: both rolling → Stage 2: player revealed → Final: Runi revealed
        embed = self.bot.embed_renderer.render("dice_rolling", {
            "board": _dice_board(player_name, None, None),
        })
        message = await ctx.send(embed=embed)

        await asyncio.sleep(DICE_ROLL_DELAY_SECONDS)
        embed = self.bot.embed_renderer.render("dice_rolling", {
            "board": _dice_board(player_name, result["player_dice"], None),
        })
        await message.edit(embed=embed)

        await asyncio.sleep(DICE_ROLL_DELAY_SECONDS)

        p_total, r_total = result["player_total"], result["runi_total"]
        if result["outcome"] == "win":
            outcome = "You Won!"
            description = f"**{p_total}** beats **{r_total}**. You won **{result['change']:,} :Runes:**!"
        elif result["outcome"] == "loss":
            outcome = "You Lost!"
            description = f"Runi's **{r_total}** beats your **{p_total}**. You lost **{result['change']:,} :Runes:**."
        else:
            outcome = "It's a Tie!"
            description = f"Both rolled **{p_total}**. Your **{bet:,} :Runes:** bet is returned."

        embed = self.bot.embed_renderer.render("dice_result", {
            "board": _dice_board(player_name, result["player_dice"], result["runi_dice"]),
            "outcome": outcome,
            "description": description,
            "balance": result["balance"],
        })
        await message.edit(embed=embed)

        # Ties are neither a win nor a loss, so they stay off /highroller.
        if result["outcome"] != "tie":
            await self.bot.db.add_gambling_record(
                guild_id=guild.id,
                user_id=ctx.author.id,
                display_name=player_name,
                game="dice",
                won=result["outcome"] == "win",
                amount=result["change"],
                message_url=message.jump_url,
            )

    # ── /richlist ──────────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="richlist", description="See the wealthiest members on this server.")
    async def richlist(self, ctx: commands.Context):
        await ctx.defer()

        guild = ctx.guild
        assert guild is not None

        rows = await self.bot.db.get_rich_list(guild.id, limit=10)

        medals = [":Runi_Gold:", ":Runi_Silver:", ":Runi_Bronze:"]
        lines = []

        for i, row in enumerate(rows):
            member = guild.get_member(row["user_id"])
            name = member.display_name if member else f"Unknown ({row['user_id']})"
            rank = medals[i] if i < 3 else f"`{i + 1}.`"
            lines.append(f"{rank:>2} **{name}** \n:Runes: {row['runeshards']:,}\n")

        content = "\n".join(lines) if lines else "No data yet — get earning!"
        embed = self.bot.embed_renderer.render("richlist", {
            "content": content
        })

        await ctx.send(embed=embed)

    @commands.guild_only()
    @commands.hybrid_command(name="highroller", description="View the biggest gambling wins or losses.")
    @app_commands.describe(type="View biggest wins, losses, net profit, or net loss.", game="Filter by game (leave blank to show all games).")
    @app_commands.choices(
        type=[
            app_commands.Choice(name="Wins", value="wins"),
            app_commands.Choice(name="Losses", value="losses"),
            app_commands.Choice(name="Net Profit", value="net_profit"),
            app_commands.Choice(name="Net Loss", value="net_loss"),
        ],
        game=[app_commands.Choice(name="Coinflip", value="coinflip"), app_commands.Choice(name="Slots", value="slots"), app_commands.Choice(name="Dice", value="dice")]
    )
    async def highroller(self, ctx: commands.Context, type: app_commands.Choice[str], game: Optional[app_commands.Choice[str]] = None):
        await ctx.defer()

        guild = ctx.guild
        assert guild is not None

        content = []
        medals = [":Runi_Gold:", ":Runi_Silver:", ":Runi_Bronze:"]

        if type.value in ("net_profit", "net_loss"):
            rows = await self.bot.db.get_gambling_net_leaderboard(
                guild.id,
                game=game.value if game else None,
                highest_net=type.value == "net_profit",
            )
            for i, row in enumerate(rows):
                member = guild.get_member(row["user_id"])
                name = member.display_name if member else row["display_name"]
                place = medals[i] if i < 3 else f"`{i + 1}.`"
                net = row["net"]
                content.append(f"{place} **{name}**\n:Runes: **{abs(net):,}** {'profit' if net >= 0 else 'loss'}")
        else:
            rows = await self.bot.db.get_gambling_records(
                guild.id,
                won=type.value == "wins",
                game=game.value if game else None,
            )
            for i, row in enumerate(rows):
                member = guild.get_member(row["user_id"])
                name = member.display_name if member else row["display_name"]
                place = medals[i] if i < 3 else f"`{i + 1}.`"
                rank_span = ""
                if row["additional_ranks"]:
                    ranges = []
                    range_start = range_end = row["additional_ranks"][0]
                    for rank in row["additional_ranks"][1:]:
                        if rank == range_end + 1:
                            range_end = rank
                            continue
                        ranges.append(f"#{range_start}" if range_start == range_end else f"#{range_start}–{range_end}")
                        range_start = range_end = rank
                    ranges.append(f"#{range_start}" if range_start == range_end else f"#{range_start}–{range_end}")
                    rank_span = f"🔥 **{', '.join(ranges)}**\n"

                game_line = f"🎮 **{row['game'].capitalize()}**\n" if not game else ""
                content.append(
                    f"{place} **{name}**\n"
                    f":Runes: **{row['amount']:,}**\n"
                    f"{rank_span}"
                    f"{game_line}"
                    f"[Jump to Game]({row['message_url']})"
                )

        title_suffix = f" — {game.name}" if game else ""
        title_type = {
            "wins": "Fortune",
            "losses": "Misfortune",
            "net_profit": "Greater Fortune",
            "net_loss": "Greater Misfortune",
        }[type.value]
        if type.value in ("net_profit", "net_loss"):
            result_type = "profit" if type.value == "net_profit" else "loss"
            opposite_result = "loss" if type.value == "net_profit" else "profit"
            footer = f"Only users with a net {result_type} are included. Users with a net {opposite_result} are excluded."
        else:
            footer = "Other results by the same user that would be in the top 10 are marked with 🔥."
        embed = self.bot.embed_renderer.render("highroller", {
            "type": f"{title_type}{title_suffix}",
            "content": "\n\n".join(content) if content else "No records yet.",
            "footer": footer,
        })

        await ctx.send(embed=embed)

    @commands.guild_only()
    @commands.hybrid_command(name="gamblingtotals", description="View a member's all-time gambling totals.")
    @app_commands.describe(member="The member to check (leave blank for yourself).")
    async def gamblingtotals(self, ctx: commands.Context, member: Optional[discord.Member] = None):
        guild = ctx.guild
        assert guild is not None

        target = member or ctx.author
        totals = await self.bot.db.get_user_gambling_totals(guild.id, target.id)
        net = totals["net"]
        net_label = "Net Profit" if net > 0 else "Net Loss" if net < 0 else "Break-even"
        game_breakdown = "\n".join(
            f"**{game['game'].capitalize()}** — :Runes: {abs(game['net']):,} "
            f"{'profit' if game['net'] > 0 else 'loss' if game['net'] < 0 else 'break-even'}"
            for game in totals["games"]
        ) or "No games played."

        embed = self.bot.embed_renderer.render("gambling_totals", {
            "member": target.display_name,
            "total_won": totals["total_won"],
            "total_lost": totals["total_lost"],
            "net_label": net_label,
            "net": abs(net),
            "fields": [("By Game", game_breakdown, False)],
        })
        await ctx.send(embed=embed)

    # ── /give ──────────────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="give", description="Give Runes to another user (admin-only).")
    @commands.has_permissions(administrator=True)
    @app_commands.describe(member="The user to give Runes to.", amount="How many Runes to give.")
    @app_commands.default_permissions(administrator=True)
    async def give(self, ctx: commands.Context, member: discord.Member, amount: int):
        if amount <= 0:
            embed = self.bot.embed_renderer.render("give_invalid_amount", {})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        guild = ctx.guild
        assert guild is not None

        result = await self.bot.db.add_runes(member.id, guild.id, amount)

        embed = self.bot.embed_renderer.render("give_success", {
            "receiver": member.display_name,
            "amount": amount,
            "balance": result["balance"]
        })

        await ctx.send(embed=embed)

    # ── /giveall ───────────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="giveall", description="Give Runes to all guild members or a specific role (admin-only).")
    @commands.has_permissions(administrator=True)
    @app_commands.describe(amount="How many Runes to give to each member.", role="Optional: Give Runes only to members with this role.")
    @app_commands.default_permissions(administrator=True)
    async def giveall(self, ctx: commands.Context, amount: int, role: discord.Role = None):
        if amount <= 0:
            embed = self.bot.embed_renderer.render("give_invalid_amount", {})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        await ctx.defer()

        guild = ctx.guild
        assert guild is not None

        if role:
            member_ids = [member.id for member in role.members if not member.bot]
            role_name = role.name
        else:
            member_ids = [member.id for member in guild.members if not member.bot]
            role_name = "all members"

        if not member_ids:
            embed = self.bot.embed_renderer.render("giveall_no_members", {
                "target": role_name
            })
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        result = await self.bot.db.add_runes_to_all(guild.id, member_ids, amount)

        embed = self.bot.embed_renderer.render("giveall_success", {
            "amount": amount,
            "total_members": result["total_members"],
            "total_distributed": result["total_distributed"],
            "target": role_name
        })

        await ctx.send(embed=embed)

    # ── /take ──────────────────────────────────────────────────────────────────
    @commands.guild_only()
    @commands.hybrid_command(name="take", description="Take Runes from a user (admin-only).")
    @commands.has_permissions(administrator=True)
    @app_commands.describe(member="The user to take Runes from.", amount="How many Runes to take.")
    @app_commands.default_permissions(administrator=True)
    async def take(self, ctx: commands.Context, member: discord.Member, amount: int):
        if amount <= 0:
            embed = self.bot.embed_renderer.render("take_invalid_amount", {})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        guild = ctx.guild
        assert guild is not None

        result = await self.bot.db.remove_runes(member.id, guild.id, amount)

        if not result["success"] and result["reason"] == "insufficient_funds":
            embed = self.bot.embed_renderer.render("take_insufficient_funds", {
                "balance": result["balance"],
                "member": member.display_name
            })
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)
            return

        embed = self.bot.embed_renderer.render("take_success", {
            "member": member.display_name,
            "amount": amount,
            "balance": result["balance"]
        })

        await ctx.send(embed=embed)

    # ── Error handler ──────────────────────────────────────────────────────────
    @give.error
    @giveall.error
    @take.error
    async def admin_error(self, ctx: commands.Context, error):
        error = getattr(error, "original", error)
        if isinstance(error, commands.MissingPermissions):
            embed = self.bot.embed_renderer.render("error_missing_admin_permissions", {})
            await ctx.send(embed=embed, ephemeral=True, delete_after=5)

async def setup(bot: 'RuniClient'):
    await bot.add_cog(Economy(bot))
