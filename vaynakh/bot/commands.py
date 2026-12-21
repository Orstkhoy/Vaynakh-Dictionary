"""Slash command definitions for the Vaynakh Dictionary Discord bot."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord import app_commands

from vaynakh.bot.client import DictionaryAPIClient
from vaynakh.bot.config import (
    BRAND_FOOTER,
    COLOR_BLUE,
    COLOR_DARK,
    COLOR_GOLD,
    COLOR_PRIMARY,
    COLOR_PURPLE,
    COLOR_RED,
    ICON_CATEGORY,
    ICON_LATIN,
    ICON_RANDOM,
    ICON_STATS,
    SEARCH_MODE_CHOICES,
    BotSettings,
)
from vaynakh.bot.formatting import (
    api_down_embed,
    compact_word_line,
    cut,
    get_main_translation,
    get_multiple_choice_options,
    is_answer_correct,
    premium_embed,
    safe_text,
    word_summary_lines,
    word_title,
)
from vaynakh.bot.storage import BotStorage
from vaynakh.bot.views import SearchResultsView


def register_commands(
    tree: app_commands.CommandTree,
    bot: discord.Client,
    api: DictionaryAPIClient,
    storage: BotStorage,
    settings: BotSettings,
) -> None:
    def _avatar_url() -> str | None:
        return bot.user.display_avatar.url if bot.user else None

    async def _send_api_down(interaction: discord.Interaction) -> None:
        embed = api_down_embed(
            settings.api_url,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        await interaction.followup.send(embed=embed)

    # ------------------------------------------------------------------
    # Dictionary & Transliteration Commands
    # ------------------------------------------------------------------

    @tree.command(name="chechen", description="Search Chechen, Noxçiy Latin, Russian, or English")
    @app_commands.describe(
        word="Word or phrase to search. Supports Cyrillic, Noxçiy Latin, Russian, Russian Latin, English.",
        mode="Search mode. Auto is recommended.",
    )
    @app_commands.choices(mode=SEARCH_MODE_CHOICES)
    async def chechen(
        interaction: discord.Interaction,
        word: str,
        mode: Optional[app_commands.Choice[str]] = None,
    ) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "chechen", word)

        lang = mode.value if mode else "all"
        data = await api.search(word, lang=lang, limit=3, offset=0)

        if data is None:
            await _send_api_down(interaction)
            return

        total = int(data.get("total", data.get("count", 0)))
        results = data.get("results", [])

        if total == 0 or not results:
            embed = premium_embed(
                "No results found",
                description=(
                    f"I could not find anything for `{word}`.\n\n"
                    "Try a different spelling, Cyrillic, Latin, Russian, or English."
                ),
                color=COLOR_RED,
                interaction=interaction,
                bot_avatar_url=_avatar_url(),
            )
            await interaction.followup.send(embed=embed)
            return

        view = SearchResultsView(
            api=api,
            owner_id=interaction.user.id,
            query=word,
            lang=lang,
            total=total,
            offset=0,
            limit=3,
            bot_avatar_url=_avatar_url(),
        )
        embed = view.render_embed(data, interaction)
        view.message = await interaction.followup.send(embed=embed, view=view, wait=True)

    @tree.command(name="transliterate", description="Convert Cyrillic Chechen/Russian into Noxçiy Abat Latin")
    @app_commands.describe(text="Cyrillic text, for example: хьо, къамел, цӀога")
    async def transliterate(interaction: discord.Interaction, text: str) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "transliterate", text)

        data = await api.transliterate(text)
        if data is None:
            await _send_api_down(interaction)
            return

        embed = premium_embed(
            f"{ICON_LATIN} Noxçiy Abat Transliteration",
            color=COLOR_BLUE,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        embed.add_field(name="Original", value=f"`{safe_text(data.get('text'))}`", inline=False)
        embed.add_field(name="Noxçiy Abat", value=f"`{safe_text(data.get('latin'))}`", inline=False)
        embed.add_field(
            name="Easy ASCII fallback",
            value=f"`{safe_text(data.get('latin_ascii_fallback'))}`",
            inline=False,
        )
        await interaction.followup.send(embed=embed)

    @tree.command(name="random", description="Get a random Chechen dictionary entry")
    async def random_word(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "random")

        data = await api.random_word()
        if not data:
            await _send_api_down(interaction)
            return

        embed = premium_embed(
            f"{ICON_RANDOM} Random Chechen Word",
            color=COLOR_PURPLE,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        embed.add_field(name=word_title(data), value=word_summary_lines(data), inline=False)
        await interaction.followup.send(embed=embed)

    @tree.command(name="categories", description="Show available dictionary categories")
    async def categories(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "categories")

        data = await api.categories()
        if not data:
            await _send_api_down(interaction)
            return

        categories_data = data.get("categories", {})
        total = data.get("total_categories", len(categories_data))

        if not categories_data:
            embed = premium_embed(
                "No categories found",
                description="Your current API/database did not return category information.",
                color=COLOR_RED,
                interaction=interaction,
                bot_avatar_url=_avatar_url(),
            )
            await interaction.followup.send(embed=embed)
            return

        sorted_categories = sorted(categories_data.items(), key=lambda item: item[1], reverse=True)[:20]
        lines = [
            f"`{i:02d}` **{name}** — {count:,} entries"
            for i, (name, count) in enumerate(sorted_categories, start=1)
        ]

        embed = premium_embed(
            f"{ICON_CATEGORY} Dictionary Categories",
            description="\n".join(lines),
            color=COLOR_BLUE,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        embed.set_footer(text=f"{BRAND_FOOTER} • {total} categories")
        await interaction.followup.send(embed=embed)

    @tree.command(name="category", description="Show words from a specific category")
    @app_commands.describe(category_name="Example: imported_auto_translated, religion, basic")
    async def category(interaction: discord.Interaction, category_name: str) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "category", category_name)

        data = await api.category(category_name, limit=10)
        if not data or int(data.get("count", 0)) == 0:
            embed = premium_embed(
                "No category results",
                description=f"No entries found for category/search `{category_name}`.",
                color=COLOR_RED,
                interaction=interaction,
                bot_avatar_url=_avatar_url(),
            )
            await interaction.followup.send(embed=embed)
            return

        words = data.get("words") or data.get("results") or []
        embed = premium_embed(
            f"{ICON_CATEGORY} Category: {category_name}",
            description=f"Showing up to `{min(len(words), 10)}` entries.",
            color=COLOR_GOLD,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        for word in words[:10]:
            embed.add_field(name=cut(word_title(word), 256), value=compact_word_line(word), inline=False)
        embed.set_footer(text=f"{BRAND_FOOTER} • total {data.get('count', len(words))} entries")
        await interaction.followup.send(embed=embed)

    @tree.command(name="word_of_day", description="Get the Chechen word of the day")
    async def word_of_day(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "word_of_day")

        word_data = await api.word_of_day()
        if not word_data:
            await _send_api_down(interaction)
            return

        current_date = word_data.get("date") or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        embed = premium_embed(
            "🌅 Chechen Word of the Day",
            description=f"Daily learning card for `{current_date}`.",
            color=COLOR_GOLD,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        embed.add_field(name=word_title(word_data), value=word_summary_lines(word_data), inline=False)
        embed.set_footer(text=f"{BRAND_FOOTER} • same day, same word ✦")
        await interaction.followup.send(embed=embed)

    @tree.command(name="statistics", description="Show dictionary statistics")
    async def statistics(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "statistics")

        data = await api.stats()
        if not data:
            await _send_api_down(interaction)
            return

        total_words = data.get("total_words", 0)
        latin_words = data.get("words_with_chechen_latin", 0)
        cats = data.get("top_categories") or data.get("category_breakdown") or {}
        total_categories = data.get("total_categories", len(cats))

        embed = premium_embed(
            f"{ICON_STATS} Dictionary Statistics",
            color=COLOR_BLUE,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        embed.add_field(name="Total entries", value=f"**{int(total_words):,}**", inline=True)
        embed.add_field(name="Latin supported", value=f"**{int(latin_words or 0):,}**", inline=True)
        embed.add_field(name="Categories", value=f"**{int(total_categories or 0):,}**", inline=True)

        if cats:
            top = sorted(cats.items(), key=lambda item: item[1], reverse=True)[:8]
            text = "\n".join(f"**{name}** — {count:,}" for name, count in top)
            embed.add_field(name="Top categories", value=text, inline=False)

        await interaction.followup.send(embed=embed)

    @tree.command(name="batch_search", description="Search multiple words at once")
    @app_commands.describe(words="Up to 8 words separated by spaces")
    async def batch_search(interaction: discord.Interaction, words: str) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "batch_search", words)

        word_list = words.split()[:8]
        found = await api.search_many(word_list, lang="all")

        if not found:
            embed = premium_embed(
                "No results",
                description="No results found for any of the searched words.",
                color=COLOR_RED,
                interaction=interaction,
                bot_avatar_url=_avatar_url(),
            )
            await interaction.followup.send(embed=embed)
            return

        embed = premium_embed(
            "🔍 Batch Search",
            description=f"Found `{len(found)}` of `{len(word_list)}` searched words.",
            color=COLOR_GOLD,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        for original, word in found:
            embed.add_field(
                name=cut(f"{original} → {word_title(word)}", 256),
                value=compact_word_line(word),
                inline=False,
            )
        await interaction.followup.send(embed=embed)

    @tree.command(name="pronunciation", description="Show pronunciation and Noxçiy Abat Latin for a word")
    async def pronunciation(interaction: discord.Interaction, word: str) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "pronunciation", word)

        data = await api.search(word, lang="all", limit=1)
        if not data or not data.get("results"):
            embed = premium_embed(
                "No pronunciation found",
                description=f"No result found for `{word}`.",
                color=COLOR_RED,
                interaction=interaction,
                bot_avatar_url=_avatar_url(),
            )
            await interaction.followup.send(embed=embed)
            return

        result = data["results"][0]
        embed = premium_embed(
            "🗣️ Pronunciation Guide",
            color=COLOR_PURPLE,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        embed.add_field(name="Chechen", value=f"`{safe_text(result.get('chechen_word'))}`", inline=False)
        embed.add_field(
            name="Noxçiy Abat",
            value=f"`{safe_text(result.get('chechen_latin'), safe_text(result.get('pronunciation')))}`",
            inline=False,
        )
        if result.get("pronunciation"):
            embed.add_field(name="Stored pronunciation", value=f"`{result['pronunciation']}`", inline=False)
        embed.add_field(name="Meaning", value=safe_text(result.get("english_translation")), inline=False)
        await interaction.followup.send(embed=embed)

    # ------------------------------------------------------------------
    # Quiz & Learning Commands
    # ------------------------------------------------------------------

    @tree.command(name="quiz", description="Start a Chechen vocabulary quiz")
    async def quiz(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "quiz")

        data = await api.random_word()
        if not data:
            await _send_api_down(interaction)
            return

        user_id = interaction.user.id
        storage.quiz_data[user_id] = {
            "word_data": data,
            "quiz_type": "text",
            "start_time": datetime.now(timezone.utc).isoformat(),
        }

        stats = storage.get_user_stats(user_id)
        embed = premium_embed(
            "🧠 Vocabulary Quiz",
            description=(
                f"What does **{safe_text(data.get('chechen_word'))}** "
                f"`/{safe_text(data.get('chechen_latin'), '')}/` mean?\n\n"
                "Answer with English, Russian, Chechen, or Latin."
            ),
            color=COLOR_PURPLE,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        if stats["current_streak"] > 0:
            embed.add_field(name="Current streak", value=f"🔥 **{stats['current_streak']}**", inline=True)
        embed.set_footer(text=f"{BRAND_FOOTER} • use /answer")
        await interaction.followup.send(embed=embed)

    @tree.command(name="quiz_mc", description="Start a multiple choice quiz")
    async def quiz_mc(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "quiz_mc")

        candidates = await api.random_many(8)
        all_words = [word for word in candidates if get_main_translation(word).strip()]

        if len(all_words) < 4:
            embed = premium_embed(
                "Quiz unavailable",
                description="Could not fetch enough quiz words. Try again.",
                color=COLOR_RED,
                interaction=interaction,
                bot_avatar_url=_avatar_url(),
            )
            await interaction.followup.send(embed=embed)
            return

        correct = all_words[0]
        options = get_multiple_choice_options(correct, all_words[1:])
        if not options:
            embed = premium_embed(
                "Quiz unavailable",
                description="Could not generate multiple-choice options. Try `/quiz`.",
                color=COLOR_RED,
                interaction=interaction,
                bot_avatar_url=_avatar_url(),
            )
            await interaction.followup.send(embed=embed)
            return

        storage.quiz_data[interaction.user.id] = {
            "word_data": correct,
            "quiz_type": "multiple_choice",
            "mc_options": options,
            "start_time": datetime.now(timezone.utc).isoformat(),
        }

        letters = ["A", "B", "C", "D"]
        options_text = "\n".join(
            f"**{letters[i]})** {get_main_translation(option)}"
            for i, option in enumerate(options["options"])
        )

        embed = premium_embed(
            "🎯 Multiple Choice Quiz",
            description=(
                f"What does **{safe_text(correct.get('chechen_word'))}** "
                f"`/{safe_text(correct.get('chechen_latin'), '')}/` mean?"
            ),
            color=COLOR_PURPLE,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        embed.add_field(name="Options", value=options_text, inline=False)
        embed.set_footer(text=f"{BRAND_FOOTER} • answer with /answer A, B, C, or D")
        await interaction.followup.send(embed=embed)

    @tree.command(name="answer", description="Submit your quiz answer or reveal the answer")
    @app_commands.describe(your_answer="Your answer. For multiple choice: A, B, C, or D.")
    async def answer(interaction: discord.Interaction, your_answer: Optional[str] = None) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "answer", your_answer or "")

        user_id = interaction.user.id
        if user_id not in storage.quiz_data:
            embed = premium_embed(
                "No active quiz",
                description="Start with `/quiz` or `/quiz_mc` first.",
                color=COLOR_RED,
                interaction=interaction,
                bot_avatar_url=_avatar_url(),
            )
            await interaction.followup.send(embed=embed)
            return

        quiz_info = storage.quiz_data[user_id]
        word = quiz_info["word_data"]
        quiz_type = quiz_info.get("quiz_type", "text")

        is_correct = False
        submitted = bool(your_answer and your_answer.strip())

        if submitted and quiz_type == "multiple_choice":
            assert your_answer is not None
            options = quiz_info["mc_options"]
            correct_letter = options["correct_letter"].casefold()
            submitted_letter = your_answer.strip().casefold()

            if submitted_letter not in {"a", "b", "c", "d"}:
                embed = premium_embed(
                    "Invalid answer",
                    description="Please answer with **A**, **B**, **C**, or **D**.",
                    color=COLOR_RED,
                    interaction=interaction,
                    bot_avatar_url=_avatar_url(),
                )
                await interaction.followup.send(embed=embed)
                return

            is_correct = submitted_letter == correct_letter
        elif submitted:
            assert your_answer is not None
            is_correct = is_answer_correct(your_answer, word)

        if submitted:
            stats = storage.update_user_streak(user_id, is_correct)
            title = "🎉 Correct" if is_correct else "❌ Incorrect"
            color = COLOR_PRIMARY if is_correct else COLOR_RED
        else:
            stats = storage.get_user_stats(user_id)
            title = "✅ Quiz Answer"
            color = COLOR_BLUE

        embed = premium_embed(
            title,
            color=color,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        embed.add_field(name=word_title(word), value=word_summary_lines(word), inline=False)

        if submitted:
            embed.add_field(name="Your answer", value=f"`{your_answer}`", inline=True)
            embed.add_field(name="Current streak", value=f"🔥 **{stats['current_streak']}**", inline=True)
            embed.add_field(name="Best streak", value=f"🏆 **{stats['best_streak']}**", inline=True)

        del storage.quiz_data[user_id]
        await interaction.followup.send(embed=embed)

    @tree.command(name="my_stats", description="View your learning statistics")
    async def my_stats(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "my_stats")

        stats = storage.get_user_stats(interaction.user.id)
        embed = premium_embed(
            "📈 Your Learning Profile",
            color=COLOR_BLUE,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )

        if stats["total_questions"] == 0:
            embed.description = "You have not answered any quiz questions yet.\nStart with `/quiz` or `/quiz_mc`."
            await interaction.followup.send(embed=embed)
            return

        accuracy = (stats["total_correct"] / max(stats["total_questions"], 1)) * 100
        embed.add_field(name="Current streak", value=f"🔥 **{stats['current_streak']}**", inline=True)
        embed.add_field(name="Best streak", value=f"🏆 **{stats['best_streak']}**", inline=True)
        embed.add_field(name="Accuracy", value=f"🎯 **{accuracy:.1f}%**", inline=True)
        embed.add_field(name="Correct answers", value=f"✅ **{stats['total_correct']}**", inline=True)
        embed.add_field(name="Total questions", value=f"🧠 **{stats['total_questions']}**", inline=True)
        embed.add_field(name="Commands used", value=f"⚡ **{stats['total_commands']}**", inline=True)

        if stats["current_streak"] >= 10:
            embed.add_field(name="Status", value="🌟 Elite streak. Keep going.", inline=False)
        elif stats["current_streak"] >= 5:
            embed.add_field(name="Status", value="🔥 Strong momentum.", inline=False)
        elif accuracy >= 80:
            embed.add_field(name="Status", value="✨ Clean accuracy. Nice work.", inline=False)

        await interaction.followup.send(embed=embed)

    # ------------------------------------------------------------------
    # Admin & Help Commands
    # ------------------------------------------------------------------

    @tree.command(name="user_info", description="Get user safety information (admin only)")
    async def user_info(interaction: discord.Interaction, user_id: str) -> None:
        await interaction.response.defer(ephemeral=True)
        storage.track_command_usage(interaction, "user_info", user_id)

        if interaction.user.id not in settings.admin_user_ids:
            await interaction.followup.send("This command is for administrators only.", ephemeral=True)
            return

        try:
            target_user_id = int(user_id)
        except ValueError:
            await interaction.followup.send("Invalid user ID format.", ephemeral=True)
            return

        info = storage.get_user_safety_info(target_user_id)
        if "error" in info:
            await interaction.followup.send(f"Error: {info['error']}", ephemeral=True)
            return

        stats = info.get("stats", {})
        embed = premium_embed("🔍 User Safety Information", color=COLOR_BLUE, bot_avatar_url=_avatar_url())
        embed.add_field(name="User ID", value=str(target_user_id), inline=True)
        embed.add_field(name="Total commands", value=str(stats.get("total_commands", 0)), inline=True)
        embed.add_field(name="Total sessions", value=str(info.get("total_sessions", 0)), inline=True)
        embed.add_field(name="Best streak", value=str(stats.get("best_streak", 0)), inline=True)
        embed.add_field(name="First seen", value=str(stats.get("first_seen", "Unknown"))[:16], inline=True)
        embed.add_field(name="Last active", value=str(stats.get("last_active", "Unknown"))[:16], inline=True)

        recent = info.get("recent_sessions", [])[-5:]
        if recent:
            recent_text = "\n".join(
                f"• {session.get('timestamp', '')[:16]} — {session.get('action', 'Unknown')}"
                for session in recent
            )
            embed.add_field(name="Recent activity", value=recent_text, inline=False)

        await interaction.followup.send(embed=embed, ephemeral=True)

    @tree.command(name="export_data", description="Show bot usage analytics (admin only)")
    async def export_data(interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        storage.track_command_usage(interaction, "export_data")

        if interaction.user.id not in settings.admin_user_ids:
            await interaction.followup.send("This command is for administrators only.", ephemeral=True)
            return

        total_users = len(storage.user_stats)
        total_questions = sum(s.get("total_questions", 0) for s in storage.user_stats.values())
        total_correct = sum(s.get("total_correct", 0) for s in storage.user_stats.values())
        avg_accuracy = (total_correct / max(total_questions, 1)) * 100

        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        active_users = 0
        for stats in storage.user_stats.values():
            try:
                ts = datetime.fromisoformat(stats.get("last_active", ""))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts > week_ago:
                    active_users += 1
            except Exception:
                pass

        embed = premium_embed("📈 Bot Usage Analytics", color=COLOR_BLUE, bot_avatar_url=_avatar_url())
        embed.add_field(name="Total users", value=str(total_users), inline=True)
        embed.add_field(name="Active users, 7 days", value=str(active_users), inline=True)
        embed.add_field(name="Quiz questions", value=str(total_questions), inline=True)
        embed.add_field(name="Correct answers", value=str(total_correct), inline=True)
        embed.add_field(name="Average accuracy", value=f"{avg_accuracy:.1f}%", inline=True)
        embed.add_field(name="Data directory", value=f"`{settings.data_dir}`", inline=False)

        await interaction.followup.send(embed=embed, ephemeral=True)

    @tree.command(name="help", description="Show bot commands")
    async def help_command(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        storage.track_command_usage(interaction, "help")

        embed = premium_embed(
            "📚 NoxchoDictionary Commands",
            description=(
                "Chechen dictionary with Cyrillic, **Noxçiy Abat Latin**, "
                "Russian, and English support."
            ),
            color=COLOR_DARK,
            interaction=interaction,
            bot_avatar_url=_avatar_url(),
        )
        embed.add_field(
            name="Dictionary",
            value=(
                "`/chechen word:<text>` — search dictionary\n"
                "`/random` — random entry\n"
                "`/word_of_day` — daily word\n"
                "`/categories` — category overview\n"
                "`/category` — category/search listing\n"
                "`/statistics` — dictionary stats"
            ),
            inline=False,
        )
        embed.add_field(
            name="Noxçiy Abat",
            value=(
                "`/transliterate text:<text>` — Cyrillic → Noxçiy Latin\n"
                "`/pronunciation word:<text>` — pronunciation card\n"
                "`/batch_search words:<text>` — search multiple words"
            ),
            inline=False,
        )
        embed.add_field(
            name="Learning",
            value=(
                "`/quiz` — text quiz\n"
                "`/quiz_mc` — multiple-choice quiz\n"
                "`/answer` — answer or reveal\n"
                "`/my_stats` — personal learning profile"
            ),
            inline=False,
        )
        if interaction.user.id in settings.admin_user_ids:
            embed.add_field(
                name="Admin",
                value="`/user_info` — user safety info\n`/export_data` — analytics",
                inline=False,
            )

        await interaction.followup.send(embed=embed)
