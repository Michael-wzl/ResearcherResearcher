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

    # convenience helpers used by the Streamlit app and tests

    def get_user_data_paths(self, username: str) -> tuple[Path, Path]:
        """Convenience method returning both database and excel paths.

        Args:
            username: Username whose data paths are requested.

        Returns:
            Tuple of (db_path, excel_path).
        """
        return self.get_user_db_path(username), self.get_user_excel_path(username)

    def update_output_language(self, username: str, language: str) -> bool:
        """Update the user's preferred output language.

        Returns True if the update succeeded.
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

            # return keys matching tests: memory_type, memory_key, memory_value
            return [
                {
                    "memory_type": row[0],
                    "memory_key": row[1],
                    "memory_value": row[2],
                    "created_at": row[3],
                }
                for row in cursor.fetchall()
            ]
        finally:
            conn.close()

    def append_memory(
        self, username: str, memory_type: str, group_key: str, value: str
    ) -> bool:
        """
        Append a new memory entry (allows multiple historical records per group).
        Unlike save_memory (INSERT OR REPLACE), this always inserts a new row by
        combining group_key with a microsecond timestamp.

        Args:
            username: Username.
            memory_type: Type of memory (e.g., "search_query").
            group_key: Logical key for the group (e.g., "professor:Hubert Chan").
                       The actual stored key will be "<group_key>@<timestamp>".
            value: Memory value (JSON string or plain text).

        Returns:
            True if saved successfully.
        """
        user_info = self.get_user_info(username)
        if not user_info:
            return False

        ts = datetime.now().isoformat(timespec="microseconds")
        unique_key = f"{group_key}@{ts}"

        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            conn.execute(
                """
                INSERT INTO user_memory (user_id, memory_type, memory_key, memory_value, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_info["id"], memory_type, unique_key, value, ts),
            )
            conn.commit()
            return True
        finally:
            conn.close()

    def get_professor_memories(
        self, username: str, professor_key: str, limit: int = 10
    ) -> list[dict]:
        """
        Retrieve historical memory entries for a specific professor.

        Args:
            username: Username.
            professor_key: The group_key used when calling append_memory
                           (e.g., "professor:Hubert Chan::The University of Hong Kong").
            limit: Maximum number of entries to return (most recent first).

        Returns:
            List of memory dicts, newest first.
        """
        user_info = self.get_user_info(username)
        if not user_info:
            return []

        # Keys are stored as "<group_key>@<timestamp>" (current) or
        # "<group_key>:<timestamp>" (legacy) or exact "<group_key>".
        # Match all three variants so historic entries are included.
        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            cursor = conn.execute(
                """
                SELECT memory_type, memory_key, memory_value, created_at
                FROM user_memory
                WHERE user_id = ?
                  AND (
                    memory_key LIKE ?    -- current: key@timestamp
                    OR memory_key LIKE ? -- legacy:  key:timestamp
                    OR memory_key = ?    -- exact match
                  )
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (
                    user_info["id"],
                    f"{professor_key}@%",
                    f"{professor_key}:%",
                    professor_key,
                    limit,
                ),
            )
            return [
                {
                    "memory_type": row[0],
                    "memory_key": row[1],
                    "memory_value": row[2],
                    "created_at": row[3],
                }
                for row in cursor.fetchall()
            ]
        finally:
            conn.close()

    def delete_professor_memories(self, username: str, professor_key: str) -> int:
        """Delete all memory entries that belong to a professor group_key.

        Handles all historic key formats:
          - "<professor_key>@<timestamp>"  (current format, @-separated)
          - "<professor_key>:<timestamp>"  (legacy format, :-separated)
          - "<professor_key>"              (exact key, no suffix — edge case)

        Args:
            username: Username.
            professor_key: The group_key, e.g.
                "professor:Hubert Chan::The University of Hong Kong".

        Returns:
            Number of rows deleted.
        """
        user_info = self.get_user_info(username)
        if not user_info:
            return 0
        conn = sqlite3.connect(str(self.accounts_db_path))
        try:
            cur = conn.execute(
                """
                DELETE FROM user_memory
                WHERE user_id = ?
                  AND (
                    memory_key LIKE ?    -- current format: key@timestamp
                    OR memory_key LIKE ? -- legacy format:  key:timestamp
                    OR memory_key = ?    -- exact match (no suffix)
                  )
                """,
                (
                    user_info["id"],
                    f"{professor_key}@%",   # current
                    f"{professor_key}:%",   # legacy
                    professor_key,          # exact
                ),
            )
            conn.commit()
            return cur.rowcount
        except Exception as e:
            logger.error(f"delete_professor_memories failed: {e}")
            return 0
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

    # ------------------------------------------------------------------
    # Resume file management
    # ------------------------------------------------------------------

    def get_user_resume_dir(self, username: str) -> Path:
        """Return the directory where user resumes are stored.

        The directory will be created if it does not already exist.
        """
        user_dir = self._get_user_dir(username)
        resume_dir = user_dir / "resumes"
        resume_dir.mkdir(parents=True, exist_ok=True)
        return resume_dir

    def save_resume(self, username: str, file_bytes: bytes, filename: str) -> Path:
        """Save an uploaded resume file for the given user.

        Args:
            username: Username owning the file.
            file_bytes: Raw bytes of the file.
            filename: Original filename provided by the uploader.

        Returns:
            Path to the saved file.
        """
        resume_dir = self.get_user_resume_dir(username)
        # include timestamp to avoid collisions
        safe_name = "".join(c for c in filename if c.isalnum() or c in ".-_" )
        dest = resume_dir / f"{int(datetime.now().timestamp())}_{safe_name}"
        with open(dest, "wb") as f:
            f.write(file_bytes)
        # New file invalidates the existing parse cache
        self._invalidate_resume_cache(username)
        return dest

    def list_resumes(self, username: str) -> list[Path]:
        """List saved resume file paths for a user (excludes cache files)."""
        resume_dir = self.get_user_resume_dir(username)
        return sorted(p for p in resume_dir.glob("*") if p.name != "_resume_cache.json")

    def delete_resume(self, username: str, filename: str) -> bool:
        """Delete a resume file by name. Returns True if removed."""
        resume_dir = self.get_user_resume_dir(username)
        target = resume_dir / filename
        if target.exists():
            target.unlink()
            self._invalidate_resume_cache(username)
            return True
        return False

    # ------------------------------------------------------------------
    # Resume parse cache
    # ------------------------------------------------------------------

    def _get_resume_cache_path(self, username: str) -> Path:
        """Return the path to the resume parse cache JSON file."""
        return self.get_user_resume_dir(username) / "_resume_cache.json"

    def _invalidate_resume_cache(self, username: str) -> None:
        """Delete the resume parse cache file for the user."""
        cache_path = self._get_resume_cache_path(username)
        try:
            if cache_path.exists():
                cache_path.unlink()
                logger.info(f"Resume cache invalidated for user: {username}")
        except Exception as e:
            logger.warning(f"Failed to invalidate resume cache for {username}: {e}")

    def get_cached_resume_data(self, username: str) -> Optional[dict]:
        """Load cached parsed resume data for the user.

        Returns the cached dict if the cache file exists and is valid,
        otherwise returns None.
        """
        cache_path = self._get_resume_cache_path(username)
        try:
            if cache_path.exists():
                with open(cache_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                logger.info(f"Loaded resume cache for user: {username}")
                return data
        except Exception as e:
            logger.warning(f"Failed to read resume cache for {username}: {e}")
        return None

    def save_cached_resume_data(self, username: str, resume_data: dict) -> None:
        """Persist parsed resume data as a JSON cache file.

        Args:
            username: Username owning the cache.
            resume_data: Parsed resume dict (output of ResumeParser).
        """
        cache_path = self._get_resume_cache_path(username)
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(resume_data, f, ensure_ascii=False, indent=2)
            logger.info(f"Saved resume cache for user: {username}")
        except Exception as e:
            logger.warning(f"Failed to save resume cache for {username}: {e}")
