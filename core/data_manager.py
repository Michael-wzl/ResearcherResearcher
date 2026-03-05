"""
Data manager for storing, retrieving, and exporting professor records.
Each user has an isolated SQLite database and Excel output file.
Handles record merging, updating, and status management.
"""

import json
import sqlite3
import logging
from pathlib import Path
from typing import Optional
from datetime import datetime

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

import config
from utils.helpers import normalize_professor_name

logger = logging.getLogger(__name__)


class DataManager:
    """
    Manages professor data storage, retrieval, and Excel export for a single user.
    Uses SQLite for persistence and exports to Excel for user consumption.
    """

    def __init__(self, db_path: Path, excel_path: Path):
        """
        Initialize the data manager for a specific user.

        Args:
            db_path: Path to the user's SQLite database.
            excel_path: Path to the user's Excel output file.
        """
        self.db_path = db_path
        self.excel_path = excel_path
        self._init_db()

    def _init_db(self):
        """Create the professors table if it doesn't exist."""
        conn = sqlite3.connect(str(self.db_path))
        try:
            # Build columns from config
            columns = []
            for field in config.PROFESSOR_FIELDS:
                if field in ("created_at", "updated_at"):
                    columns.append(f"{field} TEXT DEFAULT ''")
                else:
                    columns.append(f"{field} TEXT DEFAULT 'N/A'")

            columns_sql = ", ".join(columns)

            conn.execute(f"""
                CREATE TABLE IF NOT EXISTS professors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    {columns_sql},
                    UNIQUE(name, university)
                )
            """)
            conn.commit()

            # Auto-migrate: add any new columns that are in config but not yet in the table
            cursor = conn.execute("PRAGMA table_info(professors)")
            existing_cols = {row[1] for row in cursor.fetchall()}
            for field in config.PROFESSOR_FIELDS:
                if field not in existing_cols:
                    default = "''" if field in ("created_at", "updated_at") else "'N/A'"
                    conn.execute(
                        f"ALTER TABLE professors ADD COLUMN {field} TEXT DEFAULT {default}"
                    )
                    logger.info(f"DB migration: added column '{field}' to professors table")
            conn.commit()

        finally:
            conn.close()

    def update_professor_fields(self, record_id: int, updates: dict) -> bool:
        """
        Update one or more fields for a professor by ID.

        Args:
            record_id: The primary key of the professor record.
            updates: Dictionary of field -> new value.

        Returns:
            True if the record was updated (i.e. existed), False otherwise.
        """
        if not updates:
            return False

        # filter to valid columns
        valid = set(config.PROFESSOR_FIELDS.keys())
        filtered = {k: v for k, v in updates.items() if k in valid and k != "id"}
        if not filtered:
            return False

        # always update timestamp
        now = datetime.now().isoformat(timespec="seconds")
        filtered["updated_at"] = now

        set_clause = ", ".join(f"{k} = ?" for k in filtered)
        values = list(filtered.values()) + [record_id]

        conn = sqlite3.connect(str(self.db_path))
        try:
            cursor = conn.execute(
                f"UPDATE professors SET {set_clause} WHERE id = ?",
                values,
            )
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()

    def update_professor_field(self, record_id: int, field: str, value: str) -> bool:
        """
        Convenience wrapper to update a single field.
        """
        return self.update_professor_fields(record_id, {field: value})

    def add_or_update_professor(self, data: dict) -> tuple[str, int]:
        """
        Add a new professor record or update an existing one.
        Uses (name, university) as the unique key for merging.
        If data contains '_record_id', that ID is used for precise lookup first.

        Args:
            data: Dictionary of professor data fields.

        Returns:
            Tuple of (action: "added" or "updated", record_id: int).
        """
        # Normalize name before storing/searching
        raw_name = data.get("name", "").strip()
        name = normalize_professor_name(raw_name) if raw_name else raw_name
        if name:
            data["name"] = name
        university = data.get("university", "").strip()

        if not name:
            raise ValueError("Professor name is required.")

        # Set timestamps
        now = datetime.now().isoformat(timespec="seconds")
        data["updated_at"] = now

        # Pop internal routing field (not a DB column)
        forced_id = data.pop("_record_id", None)

        conn = sqlite3.connect(str(self.db_path))
        try:
            existing = None

            # Priority: use explicit record ID (e.g. from Update button)
            if forced_id:
                cursor = conn.execute(
                    "SELECT id FROM professors WHERE id = ?", (forced_id,)
                )
                existing = cursor.fetchone()

            # Fallback: match by (name, university)
            if not existing:
                cursor = conn.execute(
                    "SELECT id FROM professors WHERE name = ? AND university = ?",
                    (name, university),
                )
                existing = cursor.fetchone()

            # Also try matching by normalized original name in DB
            if not existing and raw_name != name:
                cursor = conn.execute(
                    "SELECT id FROM professors WHERE name = ? AND university = ?",
                    (raw_name, university),
                )
                existing = cursor.fetchone()

            if existing:
                # Update existing record (merge: only update non-N/A fields)
                record_id = existing[0]
                self._merge_update(conn, record_id, data)
                action = "updated"
                logger.info(f"Updated professor: {name} at {university}")
            else:
                # Insert new record
                data["created_at"] = now
                # If homepage is not provided but a personal_website is,
                # use personal_website as homepage (convenience fallback).
                if not data.get("homepage") or data.get("homepage") in (None, "", "N/A"):
                    if data.get("personal_website"):
                        data["homepage"] = data.get("personal_website")
                if "status" not in data or not data["status"]:
                    data["status"] = "Pending"
                record_id = self._insert(conn, data)
                action = "added"
                logger.info(f"Added professor: {name} at {university}")

            conn.commit()
            return action, record_id

        finally:
            conn.close()

    def _merge_update(self, conn: sqlite3.Connection, record_id: int, data: dict):
        """
        Merge update: only update fields that have meaningful new values.
        Won't overwrite existing data with 'N/A'.
        """
        # Get current record
        cursor = conn.execute(
            "SELECT * FROM professors WHERE id = ?", (record_id,)
        )
        row = cursor.fetchone()
        if not row:
            return

        # Get column names
        col_names = [desc[0] for desc in cursor.description]
        current = dict(zip(col_names, row))

        # Merge: only update if new value is meaningful
        updates = {}
        for field, value in data.items():
            if field in ("id", "created_at"):
                continue
            if field not in col_names:
                continue
            # 'name' is always updated so the normalized version persists
            if field == "name":
                if value and value != "N/A":
                    updates[field] = value
            # Update if: new value is not N/A and not empty,
            # OR current value is N/A/empty
            elif value and value != "N/A":
                updates[field] = value
            # Always update timestamps
            elif field == "updated_at":
                updates[field] = value

        if updates:
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            values = list(updates.values()) + [record_id]
            conn.execute(
                f"UPDATE professors SET {set_clause} WHERE id = ?",
                values,
            )

    def _insert(self, conn: sqlite3.Connection, data: dict) -> int:
        """Insert a new professor record."""
        # Filter to valid fields
        valid_fields = set(config.PROFESSOR_FIELDS.keys()) | {"id"}
        filtered = {k: v for k, v in data.items() if k in valid_fields and k != "id"}

        columns = ", ".join(filtered.keys())
        placeholders = ", ".join("?" * len(filtered))
        values = list(filtered.values())

        cursor = conn.execute(
            f"INSERT INTO professors ({columns}) VALUES ({placeholders})",
            values,
        )
        return cursor.lastrowid or 0

    def get_all_professors(self) -> list[dict]:
        """
        Get all professor records for the user.

        Returns:
            List of professor data dicts.
        """
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("SELECT * FROM professors ORDER BY id")
            return [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def get_professor(self, name: str, university: str = "") -> Optional[dict]:
        """
        Get a specific professor record.

        Args:
            name: Professor name.
            university: University name (optional).

        Returns:
            Professor data dict, or None.
        """
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.row_factory = sqlite3.Row
            # Support querying by numeric ID as well as by name
            if isinstance(name, int):
                cursor = conn.execute(
                    "SELECT * FROM professors WHERE id = ?", (name,)
                )
            else:
                if university:
                    cursor = conn.execute(
                        "SELECT * FROM professors WHERE name = ? AND university = ?",
                        (name, university),
                    )
                else:
                    cursor = conn.execute(
                        "SELECT * FROM professors WHERE name = ?", (name,)
                    )
            row = cursor.fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def update_status(self, record_id: int, status: str) -> bool:
        """
        Update the processing status of a professor record.

        Args:
            record_id: Record ID.
            status: New status (from config.STATUS_OPTIONS).

        Returns:
            True if updated successfully.
        """
        if status not in config.STATUS_OPTIONS:
            logger.warning(f"Invalid status: {status}")
            return False

        conn = sqlite3.connect(str(self.db_path))
        try:
            now = datetime.now().isoformat(timespec="seconds")
            cursor = conn.execute(
                "UPDATE professors SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, record_id),
            )
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()

    def update_notes(self, record_id: int, notes: str) -> bool:
        """
        Update the notes field of a professor record.

        Args:
            record_id: Record ID.
            notes: New notes text.

        Returns:
            True if updated successfully.
        """
        conn = sqlite3.connect(str(self.db_path))
        try:
            now = datetime.now().isoformat(timespec="seconds")
            cursor = conn.execute(
                "UPDATE professors SET notes = ?, updated_at = ? WHERE id = ?",
                (notes, now, record_id),
            )
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()

    def delete_professor(self, record_id: int) -> bool:
        """
        Delete a professor record.

        Args:
            record_id: Record ID to delete.

        Returns:
            True if deleted successfully.
        """
        conn = sqlite3.connect(str(self.db_path))
        try:
            cursor = conn.execute(
                "DELETE FROM professors WHERE id = ?", (record_id,)
            )
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()

    def export_to_excel(self, records: list[dict] | None = None) -> Path:
        """
        Export professor records to an Excel file with formatting.

        By default exports all records stored in the database, but callers
        may supply an explicit list of record dictionaries (e.g. the data
        currently shown in the Professor Details view).  This allows
        exporting unsaved results or a subset of professors.

        Args:
            records: Optional list of professor dicts to export instead of
                querying the database.

        Returns:
            Path to the exported Excel file.
        """
        professors = records if records is not None else self.get_all_professors()
        if not professors:
            # Create empty Excel with headers
            wb = Workbook()
            ws = wb.active
            ws.title = "Professors"
            headers = list(config.PROFESSOR_FIELDS.values())
            for col, header in enumerate(headers, 1):
                ws.cell(row=1, column=col, value=header)
            self._apply_excel_formatting(ws, 1)
            wb.save(str(self.excel_path))
            return self.excel_path

        # Create DataFrame
        # build DataFrame from supplied records; make sure each record is a flat dict
        df = pd.DataFrame(professors)

        # Ensure all configured fields are present as columns, even if no record has a value yet.
        # This guarantees the Excel export will include every field header.
        for field in config.PROFESSOR_FIELDS.keys():
            if field not in df.columns:
                df[field] = ""

        # Remove internal fields (starting with _) but keep id so user can correlate
        display_cols = [c for c in df.columns if not c.startswith("_")]
        # Reorder columns to match config order.  We'll put 'id' first if present.
        ordered_cols = []
        if "id" in display_cols:
            ordered_cols.append("id")
        for f in config.PROFESSOR_FIELDS:
            if f in display_cols and f not in ordered_cols:
                ordered_cols.append(f)
        # Add any remaining columns
        for c in display_cols:
            if c not in ordered_cols:
                ordered_cols.append(c)
        df = df[ordered_cols]

        # Rename columns to human-readable names
        rename_map = {k: v for k, v in config.PROFESSOR_FIELDS.items() if k in ordered_cols}
        df = df.rename(columns=rename_map)

        # Write to Excel with formatting
        wb = Workbook()
        ws = wb.active
        ws.title = "Professors"

        # Headers
        headers = list(df.columns)
        for col, header in enumerate(headers, 1):
            ws.cell(row=1, column=col, value=header)

        # Data rows
        for row_idx, (_, row) in enumerate(df.iterrows(), 2):
            for col_idx, value in enumerate(row, 1):
                # leave genuinely empty values blank instead of inserting "N/A";
                # the requirement is to include all fields even if they are empty.
                if value is None or value == "" or (isinstance(value, str) and value.strip() == ""):
                    cell_value = ""
                else:
                    cell_value = str(value)
                ws.cell(row=row_idx, column=col_idx, value=cell_value)

        # Apply formatting
        self._apply_excel_formatting(ws, len(df) + 1)

        wb.save(str(self.excel_path))
        logger.info(f"Exported {len(professors)} records to: {self.excel_path}")
        return self.excel_path

    def _apply_excel_formatting(self, ws, total_rows: int):
        """Apply professional formatting to the Excel worksheet."""
        # Header styling
        header_font = Font(bold=True, color="FFFFFF", size=11)
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )

        for cell in ws[1]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = thin_border

        # Data styling
        data_alignment = Alignment(vertical="top", wrap_text=True)
        for row in ws.iter_rows(min_row=2, max_row=total_rows):
            for cell in row:
                cell.alignment = data_alignment
                cell.border = thin_border

        # Auto-adjust column widths (approximate)
        for col in ws.columns:
            max_length = 0
            col_letter = col[0].column_letter
            for cell in col:
                try:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                except Exception:
                    pass
            adjusted_width = min(max(max_length + 2, 12), 50)
            ws.column_dimensions[col_letter].width = adjusted_width

        # Freeze header row
        ws.freeze_panes = "A2"

    def get_record_count(self) -> int:
        """Get the total number of professor records."""
        conn = sqlite3.connect(str(self.db_path))
        try:
            cursor = conn.execute("SELECT COUNT(*) FROM professors")
            return cursor.fetchone()[0]
        finally:
            conn.close()

    def delete_all_professors(self) -> int:
        """
        Delete all professor records from the database.

        Returns:
            The number of rows deleted.
        """
        conn = sqlite3.connect(str(self.db_path))
        try:
            cursor = conn.execute("DELETE FROM professors")
            conn.commit()
            # sqlite3's cursor.rowcount should report number of deleted rows
            return cursor.rowcount if cursor.rowcount is not None else 0
        finally:
            conn.close()

    def search_professors(self, query: str) -> list[dict]:
        """
        Search professor records by name, university, or research areas.

        Args:
            query: Search query string.

        Returns:
            List of matching professor dicts.
        """
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                """
                SELECT * FROM professors 
                WHERE name LIKE ? OR university LIKE ? OR research_areas LIKE ? 
                      OR department LIKE ?
                ORDER BY id
                """,
                (f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%"),
            )
            return [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()
