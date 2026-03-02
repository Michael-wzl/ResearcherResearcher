"""
User management module.
Handles user registration, authentication, preferences, and data isolation.
Each user gets their own SQLite database file for data isolation.
"""

import os
import json
import sqlite3
import logging
from pathlib import Path
from typing import Optional
from datetime import datetime

import bcrypt

import config

logger = logging.getLogger(__name__)


class UserManager:
    """
    Manages user accounts, authentication, and preferences.
    Uses a shared SQLite database for user accounts and per-user databases for data.
    """

    def __init__(self):
        """Initialize user manager with the shared accounts database."""
        self.accounts_db_path = config.DATA_DIR / "accounts.db"
        self._init_accounts_db()

    def _init_accounts_db(self):
        """Create the accounts database and table if they don't exist."""
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    display_name TEXT,
                    output_language TEXT DEFAULT 'English',
                    preferences TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    last_login TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS user_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    memory_type TEXT NOT NULL,
                    memory_key TEXT NOT NULL,
                    memory_value TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id),
                    UNIQUE(user_id, memory_type, memory_key)
                )
            """)
            conn.commit()
        finally:
            conn.close()

    def register(
        self,
        username: str,
        password: str,
        display_name: str = "",
        output_language: str = "English",
    ) -> tuple[bool, str]:
        """
        Register a new user.

        Args:
            username: Unique username.
            password: User password.
            display_name: Display name (defaults to username).
            output_language: Preferred output language.

        Returns:
            Tuple of (success: bool, message: str).
        """
        if not username or not password:
            return False, "Username and password are required."

        if len(password) < 6:
            return False, "Password must be at least 6 characters."

        # Hash password
        password_hash = bcrypt.hashpw(
            password.encode("utf-8"), bcrypt.gensalt()
        ).decode("utf-8")

        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            conn.execute(
                """
                INSERT INTO users (username, password_hash, display_name, output_language, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    username,
                    password_hash,
                    display_name or username,
                    output_language,
                    datetime.now().isoformat(),
                ),
            )
            conn.commit()

            # Create user data directory
            user_dir = self._get_user_dir(username)
            user_dir.mkdir(parents=True, exist_ok=True)

            logger.info(f"User registered: {username}")
            return True, "Registration successful."

        except sqlite3.IntegrityError:
            return False, "Username already exists."
        finally:
            conn.close()

    def login(self, username: str, password: str) -> tuple[bool, str]:
        """
        Authenticate a user.

        Args:
            username: Username.
            password: Password.

        Returns:
            Tuple of (success: bool, message: str).
        """
        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            cursor = conn.execute(
                "SELECT password_hash FROM users WHERE username = ?",
                (username,),
            )
            row = cursor.fetchone()

            if not row:
                return False, "User not found."

            password_hash = row[0]
            if bcrypt.checkpw(
                password.encode("utf-8"), password_hash.encode("utf-8")
            ):
                # Update last login
                conn.execute(
                    "UPDATE users SET last_login = ? WHERE username = ?",
                    (datetime.now().isoformat(), username),
                )
                conn.commit()
                logger.info(f"User logged in: {username}")
                return True, "Login successful."
            else:
                return False, "Incorrect password."

        finally:
            conn.close()

    def get_user_info(self, username: str) -> Optional[dict]:
        """
        Get user information.

        Args:
            username: Username.

        Returns:
            User info dict, or None if not found.
        """
        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            cursor = conn.execute(
                """
                SELECT id, username, display_name, output_language, preferences, 
                       created_at, last_login
                FROM users WHERE username = ?
                """,
                (username,),
            )
            row = cursor.fetchone()
            if not row:
                return None

            return {
                "id": row[0],
                "username": row[1],
                "display_name": row[2],
                "output_language": row[3],
                "preferences": json.loads(row[4]) if row[4] else {},
                "created_at": row[5],
                "last_login": row[6],
            }
        finally:
            conn.close()

    def update_preferences(self, username: str, preferences: dict) -> bool:
        """
        Update user preferences.

        Args:
            username: Username.
            preferences: Preferences dict to merge with existing.

        Returns:
            True if updated successfully.
        """
        current = self.get_user_info(username)
        if not current:
            return False

        merged = {**current.get("preferences", {}), **preferences}
        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            conn.execute(
                "UPDATE users SET preferences = ? WHERE username = ?",
                (json.dumps(merged), username),
            )
            conn.commit()
            return True
        finally:
            conn.close()

    def set_output_language(self, username: str, language: str) -> bool:
        """
        Set the user's preferred output language.

        Args:
            username: Username.
            language: Language name (e.g., "English", "Chinese").

        Returns:
            True if updated successfully.
        """
        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            cursor = conn.execute(
                "UPDATE users SET output_language = ? WHERE username = ?",
                (language, username),
            )
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()

    # ================================================================
    # User memory (for context retention across sessions)
    # ================================================================

    def save_memory(
        self, username: str, memory_type: str, key: str, value: str
    ) -> bool:
        """
        Save a memory entry for a user (for context retention).

        Args:
            username: Username.
            memory_type: Type of memory (e.g., "search_query", "resume", "preference").
            key: Memory key.
            value: Memory value.

        Returns:
            True if saved successfully.
        """
        user_info = self.get_user_info(username)
        if not user_info:
            return False

        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            conn.execute(
                """
                INSERT OR REPLACE INTO user_memory (user_id, memory_type, memory_key, memory_value, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    user_info["id"],
                    memory_type,
                    key,
                    value,
                    datetime.now().isoformat(),
                ),
            )
            conn.commit()
            return True
        finally:
            conn.close()

    def get_memories(
        self, username: str, memory_type: Optional[str] = None
    ) -> list[dict]:
        """
        Retrieve user memories for context.

        Args:
            username: Username.
            memory_type: Optional filter by memory type.

        Returns:
            List of memory dicts.
        """
        user_info = self.get_user_info(username)
        if not user_info:
            return []

        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            if memory_type:
                cursor = conn.execute(
                    """
                    SELECT memory_type, memory_key, memory_value, created_at
                    FROM user_memory WHERE user_id = ? AND memory_type = ?
                    ORDER BY created_at DESC
                    """,
                    (user_info["id"], memory_type),
                )
            else:
                cursor = conn.execute(
                    """
                    SELECT memory_type, memory_key, memory_value, created_at
                    FROM user_memory WHERE user_id = ?
                    ORDER BY created_at DESC
                    """,
                    (user_info["id"],),
                )

            return [
                {
                    "type": row[0],
                    "key": row[1],
                    "value": row[2],
                    "created_at": row[3],
                }
                for row in cursor.fetchall()
            ]
        finally:
            conn.close()

    def get_user_db_path(self, username: str) -> Path:
        """
        Get the path to a user's isolated SQLite database.

        Args:
            username: Username.

        Returns:
            Path to the user's database file.
        """
        user_dir = self._get_user_dir(username)
        user_dir.mkdir(parents=True, exist_ok=True)
        return user_dir / "professors.db"

    def get_user_excel_path(self, username: str) -> Path:
        """
        Get the path to a user's Excel output file.

        Args:
            username: Username.

        Returns:
            Path to the user's Excel file.
        """
        user_dir = self._get_user_dir(username)
        user_dir.mkdir(parents=True, exist_ok=True)
        return user_dir / "professors.xlsx"

    def _get_user_dir(self, username: str) -> Path:
        """Get the data directory for a specific user."""
        # Sanitize username for filesystem
        safe_name = "".join(
            c if c.isalnum() or c in "-_" else "_" for c in username
        )
        return config.USERS_DATA_DIR / safe_name
