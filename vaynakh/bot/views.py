"""Interactive Discord UI views for paginated dictionary results."""

from __future__ import annotations

from typing import Any

import discord

from vaynakh.bot.client import DictionaryAPIClient
from vaynakh.bot.config import COLOR_PRIMARY, ICON_SEARCH
from vaynakh.bot.formatting import cut, premium_embed, word_summary_lines, word_title


class SearchResultsView(discord.ui.View):
    """Paginated search result view bound to the invoking user."""

    def __init__(
        self,
        *,
        api: DictionaryAPIClient,
        owner_id: int,
        query: str,
        lang: str,
        total: int,
        offset: int = 0,
        limit: int = 3,
        bot_avatar_url: str | None = None,
    ) -> None:
        super().__init__(timeout=120)
        self.api = api
        self.owner_id = owner_id
        self.query = query
        self.lang = lang
        self.total = total
        self.offset = offset
        self.limit = limit
        self.bot_avatar_url = bot_avatar_url
        self.message: discord.Message | None = None
        self._update_button_state()

    def _update_button_state(self) -> None:
        self.previous_button.disabled = self.offset <= 0
        self.next_button.disabled = self.offset + self.limit >= self.total

    def render_embed(
        self,
        data: dict[str, Any],
        interaction: discord.Interaction,
    ) -> discord.Embed:
        results = data.get("results", [])
        self.total = int(data.get("total", data.get("count", 0)))
        self._update_button_state()

        embed = premium_embed(
            f"{ICON_SEARCH} {self.query}",
            description=(
                f"`{self.total}` result(s) • page `{self.offset // self.limit + 1}` • mode `{self.lang}`"
            ),
            color=COLOR_PRIMARY,
            interaction=interaction,
            bot_avatar_url=self.bot_avatar_url,
        )

        for index, word in enumerate(results, start=self.offset + 1):
            embed.add_field(
                name=cut(f"{index}. {word_title(word)}", 256),
                value=word_summary_lines(word, include_example=True),
                inline=False,
            )

        if not results:
            embed.description = "No results found."

        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Only the person who ran this search can use these buttons.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self) -> None:
        self.previous_button.disabled = True
        self.next_button.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass

    @discord.ui.button(label="Previous", emoji="◀️", style=discord.ButtonStyle.secondary)
    async def previous_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.offset = max(0, self.offset - self.limit)
        data = await self.api.search(self.query, self.lang, self.limit, self.offset)
        if data is None:
            await interaction.response.send_message("API is offline.", ephemeral=True)
            return
        embed = self.render_embed(data, interaction)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Next", emoji="▶️", style=discord.ButtonStyle.secondary)
    async def next_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.offset += self.limit
        data = await self.api.search(self.query, self.lang, self.limit, self.offset)
        if data is None:
            await interaction.response.send_message("API is offline.", ephemeral=True)
            return
        embed = self.render_embed(data, interaction)
        await interaction.response.edit_message(embed=embed, view=self)
