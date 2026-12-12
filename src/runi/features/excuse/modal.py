import calendar
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

import discord
from discord import ui

from runi.config import WAR_RESET_TIMEZONE
from runi.utils import log

if TYPE_CHECKING:
	from .excuse import Excuse


def excuse_date_bounds(today: date | None = None) -> tuple[date, date, date]:
	today = today or datetime.now(WAR_RESET_TIMEZONE).date()
	previous_month = today.replace(day=1) - timedelta(days=1)
	earliest_start = previous_month.replace(day=1)
	earliest_till = today + timedelta(days=1)
	if today.month == 12:
		first_month_after_latest = date(today.year + 2, 1, 1)
	else:
		first_month_after_latest = date(today.year + 1, today.month + 1, 1)

	latest = first_month_after_latest - timedelta(days=1)
	return earliest_start, earliest_till, latest


class ExcuseSubmissionModal(ui.Modal):
	def __init__(self, cog: "Excuse"):
		super().__init__(title="Submit Excuse")
		self.cog = cog
		self.today = datetime.now(WAR_RESET_TIMEZONE).date()

		self.from_day = ui.TextInput(label="From day", placeholder="1–31", style=discord.TextStyle.short, min_length=1, max_length=2, required=True)
		self.add_item(self.from_day)
		self.from_month = self._month_select("from")
		self.add_item(ui.Label(text="From month and year", description="Choose the month and year for the From day.", component=self.from_month))

		self.till_day = ui.TextInput(label="Till day", placeholder="1–31", style=discord.TextStyle.short, min_length=1, max_length=2, required=True)
		self.add_item(self.till_day)
		self.till_month = self._month_select("till")
		self.add_item(ui.Label(text="Till month and year", description="Choose the month and year for the Till day.", component=self.till_month))

		self.reason = ui.TextInput(label="Reason", placeholder="Why are you excused?", style=discord.TextStyle.paragraph, max_length=1000, required=True)
		self.add_item(self.reason)

	def _month_select(self, field: str) -> ui.Select:
		earliest_start, earliest_till, latest = excuse_date_bounds(self.today)
		lower = earliest_start if field == "from" else earliest_till
		year, month = lower.year, lower.month
		choices = []
		while (year, month) <= (latest.year, latest.month):
			month_start = date(year, month, 1)
			month_end = date(year, month, calendar.monthrange(year, month)[1])
			if max(lower, month_start) <= min(latest, month_end):
				choices.append((year, month))
			if month == 12:
				year, month = year + 1, 1
			else:
				month += 1

		default_date = self.today if field == "from" else self.today + timedelta(days=1)
		return ui.Select(
			placeholder=f"Choose {field} month and year",
			options=[
				discord.SelectOption(
					label=date(option_year, option_month, 1).strftime("%B %Y"),
					value=f"{option_year:04d}-{option_month:02d}",
					default=(option_year, option_month) == (default_date.year, default_date.month),
				)
				for option_year, option_month in choices
			],
			min_values=1,
			max_values=1,
		)

	def _parse_date(self, field: str, day_text: str, month_value: str) -> tuple[date | None, str | None]:
		day_text = day_text.strip()
		if not day_text.isdecimal() or not 1 <= int(day_text) <= 31:
			return None, f"Enter a {field} day from 1 to 31."

		year, month = map(int, month_value.split("-"))
		day = int(day_text)
		days_in_month = calendar.monthrange(year, month)[1]
		if day > days_in_month:
			return None, f"{calendar.month_name[month]} {year} does not have a day {day}."

		selected = date(year, month, day)
		earliest_start, earliest_till, latest = excuse_date_bounds(self.today)
		lower = earliest_start if field == "from" else earliest_till
		if not lower <= selected <= latest:
			return None, f"The {field} date must be between {lower:%d/%m/%Y} and {latest:%d/%m/%Y}."
		return selected, None

	async def on_submit(self, interaction: discord.Interaction) -> None:
		start, error = self._parse_date("from", self.from_day.value, self.from_month.values[0])
		if error:
			await interaction.response.send_message(error, ephemeral=True, delete_after=5)
			return

		end, error = self._parse_date("till", self.till_day.value, self.till_month.values[0])
		if error:
			await interaction.response.send_message(error, ephemeral=True, delete_after=5)
			return

		if start > end:
			await interaction.response.send_message("The Till date must be on or after the From date.", ephemeral=True, delete_after=5)
			return

		await self.cog._submit_excuse(interaction, start, end, self.reason.value)

	async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
		log.error(f"ExcuseSubmissionModal error: {error}")
		if not interaction.response.is_done():
			await interaction.response.send_message("Something went wrong submitting that excuse. Please try `/excuse` again.", ephemeral=True, delete_after=5)
