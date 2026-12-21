"""Atomic persistence for Discord user stats and opt-in session/command logging."""

from __future__ import annotations

import csv
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import discord

logger = logging.getLogger("NoxchoDictionary.storage")


def _atomic_write_json(path: Path, payload: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class BotStorage:
    """Manages user learning stats and opt-in command/session logs."""

    def __init__(self, data_dir: Path, *, enable_message_logging: bool = False) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.enable_message_logging = enable_message_logging

        self.user_stats_file = self.data_dir / "user_stats.json"
        self.user_messages_file = self.data_dir / "user_messages.csv"
        self.user_sessions_file = self.data_dir / "user_sessions.json"

        self.user_stats: dict[int, dict[str, Any]] = {}
        self.quiz_data: dict[int, dict[str, Any]] = {}

    def load_user_stats(self) -> None:
        try:
            if self.user_stats_file.exists():
                data = json.loads(self.user_stats_file.read_text(encoding="utf-8"))
                self.user_stats = {int(k): v for k, v in data.items()}
                logger.info("Loaded user stats for %s users", len(self.user_stats))
            else:
                self.user_stats = {}
        except Exception as exc:
            logger.error("Error loading user stats: %s", exc)
            self.user_stats = {}

    def save_user_stats(self) -> None:
        try:
            data = {str(k): v for k, v in self.user_stats.items()}
            _atomic_write_json(self.user_stats_file, data)
        except Exception as exc:
            logger.error("Error saving user stats: %s", exc)

    def get_user_stats(self, user_id: int) -> dict[str, Any]:
        now = _utc_now_iso()
        if user_id not in self.user_stats:
            self.user_stats[user_id] = {
                "current_streak": 0,
                "best_streak": 0,
                "total_correct": 0,
                "total_questions": 0,
                "last_quiz_date": None,
                "first_seen": now,
                "last_active": now,
                "total_commands": 0,
            }
            self.save_user_stats()
        self.user_stats[user_id]["last_active"] = now
        return self.user_stats[user_id]

    def update_user_streak(self, user_id: int, is_correct: bool) -> dict[str, Any]:
        stats = self.get_user_stats(user_id)
        stats["total_questions"] += 1

        if is_correct:
            stats["current_streak"] += 1
            stats["total_correct"] += 1
            stats["best_streak"] = max(stats["best_streak"], stats["current_streak"])
        else:
            stats["current_streak"] = 0

        stats["last_quiz_date"] = _utc_now_iso()
        self.save_user_stats()

        accuracy = (stats["total_correct"] / max(stats["total_questions"], 1)) * 100
        self.log_user_session(
            user_id,
            {
                "action": "quiz_answer",
                "correct": is_correct,
                "current_streak": stats["current_streak"],
                "accuracy": round(accuracy, 2),
            },
        )
        return stats

    def track_command_usage(
        self,
        interaction: discord.Interaction,
        command_name: str,
        message_text: str = "",
    ) -> None:
        user_id = interaction.user.id
        stats = self.get_user_stats(user_id)
        stats["total_commands"] += 1
        self.save_user_stats()

        self.log_user_message(interaction, command_name, message_text)
        self.log_user_session(
            user_id,
            {
                "action": "command_used",
                "command": command_name,
                "total_commands": stats["total_commands"],
            },
        )

    def log_user_message(
        self,
        interaction: discord.Interaction,
        command: str,
        message_text: str = "",
    ) -> None:
        if not self.enable_message_logging:
            return
        try:
            user = interaction.user
            guild = interaction.guild
            channel = interaction.channel
            file_exists = self.user_messages_file.exists()

            row_data = [
                _utc_now_iso(),
                user.id,
                user.name,
                user.display_name,
                getattr(user, "discriminator", "0000"),
                guild.id if guild else "DM",
                guild.name if guild else "Direct Message",
                channel.id if channel else "DM",
                getattr(channel, "name", "DM"),
                command,
                message_text[:500],
            ]

            with self.user_messages_file.open("a", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                if not file_exists:
                    writer.writerow(
                        [
                            "timestamp",
                            "user_id",
                            "username",
                            "display_name",
                            "discriminator",
                            "guild_id",
                            "guild_name",
                            "channel_id",
                            "channel_name",
                            "command",
                            "message_text",
                        ]
                    )
                writer.writerow(row_data)
        except Exception as exc:
            logger.error("Error logging user message: %s", exc)

    def log_user_session(self, user_id: int, session_data: dict[str, Any]) -> None:
        if not self.enable_message_logging:
            return
        try:
            sessions: dict[str, Any] = {}
            if self.user_sessions_file.exists():
                sessions = json.loads(self.user_sessions_file.read_text(encoding="utf-8"))

            user_key = str(user_id)
            sessions.setdefault(user_key, [])
            sessions[user_key].append({"timestamp": _utc_now_iso(), **session_data})
            sessions[user_key] = sessions[user_key][-50:]

            _atomic_write_json(self.user_sessions_file, sessions)
        except Exception as exc:
            logger.error("Error logging user session: %s", exc)

    def get_user_safety_info(self, user_id: int) -> dict[str, Any]:
        try:
            sessions: dict[str, Any] = {}
            if self.user_sessions_file.exists():
                sessions = json.loads(self.user_sessions_file.read_text(encoding="utf-8"))

            user_sessions = sessions.get(str(user_id), [])
            return {
                "user_id": user_id,
                "stats": self.user_stats.get(user_id, {}),
                "recent_sessions": user_sessions[-10:],
                "total_sessions": len(user_sessions),
            }
        except Exception as exc:
            return {"error": str(exc)}
