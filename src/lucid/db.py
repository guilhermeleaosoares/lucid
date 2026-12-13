"""Versioned SQLite store (WAL, FKs, FTS5) for sessions, trajectories, memories, adapters, and evals."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import functools
import inspect
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Iterator


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _synchronize_methods(cls: type) -> type:
    """Serialize all DB methods on self._lock so check_same_thread=False is actually thread-safe."""
    for name, attr in list(cls.__dict__.items()):
        if name.startswith("__") or name == "transaction" or not inspect.isfunction(attr):
            continue

        @functools.wraps(attr)
        def _wrapped(self: Any, *args: Any, __fn: Any = attr, **kwargs: Any) -> Any:
            with self._lock:
                return __fn(self, *args, **kwargs)

        setattr(cls, name, _wrapped)
    return cls


SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS adapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain TEXT NOT NULL,
    version INTEGER NOT NULL,
    parent_id INTEGER REFERENCES adapters(id) ON DELETE SET NULL,
    peft_path TEXT NOT NULL DEFAULT '',
    gguf_path TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate','active','retired','rejected')),
    eval_score REAL NOT NULL DEFAULT 0.0,
    loss_curve_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    UNIQUE(domain, version)
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'main' CHECK (kind IN ('main','fork','subagent')),
    parent_session_id INTEGER REFERENCES sessions(id) ON DELETE SET NULL,
    fork_turn_id INTEGER,
    workspace_path TEXT NOT NULL,
    domain TEXT NOT NULL,
    adapter_id INTEGER REFERENCES adapters(id) ON DELETE SET NULL,
    folded_state TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','archived')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    domain TEXT NOT NULL,
    adapter_id INTEGER REFERENCES adapters(id) ON DELETE SET NULL,
    kind TEXT NOT NULL DEFAULT 'task' CHECK (kind IN ('task','btw','subagent')),
    task_prompt TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running','completed','failed','aborted')),
    verifier_cmd TEXT NOT NULL DEFAULT '',
    verifier_passed INTEGER,
    user_signal TEXT NOT NULL DEFAULT 'none' CHECK (user_signal IN ('none','accepted','edited','rejected')),
    curated_status TEXT NOT NULL DEFAULT 'pending' CHECK (curated_status IN ('pending','curated','skipped','consolidated')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id INTEGER NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('system','user','assistant','tool')),
    content TEXT NOT NULL DEFAULT '',
    tool_name TEXT NOT NULL DEFAULT '',
    tool_args_json TEXT NOT NULL DEFAULT '{}',
    tool_output_raw TEXT NOT NULL DEFAULT '',
    tool_output_shown TEXT NOT NULL DEFAULT '',
    injected_memory_ids_json TEXT NOT NULL DEFAULT '[]',
    token_est INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain TEXT NOT NULL,
    trigger_type TEXT NOT NULL DEFAULT 'fts' CHECK (trigger_type IN ('tool','path','error','fts')),
    trigger_value TEXT NOT NULL DEFAULT '',
    lesson TEXT NOT NULL,
    source_episode_id INTEGER REFERENCES episodes(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','consolidated','deprecated')),
    hit_count INTEGER NOT NULL DEFAULT 0,
    consolidated_adapter_id INTEGER REFERENCES adapters(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    lesson,
    trigger_value,
    content='memories',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, lesson, trigger_value) VALUES (new.id, new.lesson, new.trigger_value);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, lesson, trigger_value) VALUES ('delete', old.id, old.lesson, old.trigger_value);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, lesson, trigger_value) VALUES ('delete', old.id, old.lesson, old.trigger_value);
    INSERT INTO memories_fts(rowid, lesson, trigger_value) VALUES (new.id, new.lesson, new.trigger_value);
END;

CREATE TABLE IF NOT EXISTS eval_cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain TEXT NOT NULL,
    prompt TEXT NOT NULL,
    setup_cmd TEXT NOT NULL DEFAULT '',
    verify_cmd TEXT NOT NULL,
    linked_memory_id INTEGER REFERENCES memories(id) ON DELETE SET NULL,
    is_anchor INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS eval_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    adapter_id INTEGER REFERENCES adapters(id) ON DELETE CASCADE,
    case_id INTEGER NOT NULL REFERENCES eval_cases(id) ON DELETE CASCADE,
    passed INTEGER NOT NULL,
    retries INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_updated ON sessions(status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_episodes_session ON episodes(session_id, id);
CREATE INDEX IF NOT EXISTS idx_episodes_curate ON episodes(domain, curated_status, kind);
CREATE INDEX IF NOT EXISTS idx_turns_episode ON turns(episode_id, seq);
CREATE INDEX IF NOT EXISTS idx_memories_domain_status ON memories(domain, status);
CREATE INDEX IF NOT EXISTS idx_eval_cases_domain ON eval_cases(domain, is_anchor);
"""


@_synchronize_methods
class LucidDB:
    """Thread-safe SQLite facade with automatic versioned migrations."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._conn.execute("PRAGMA busy_timeout=5000;")
        self._migrate()

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock, self._conn:
            yield self._conn

    def _migrate(self) -> None:
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        row = self._conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
        current = int(row["v"]) if row and row["v"] is not None else 0
        if current < 1:
            self._conn.executescript(SCHEMA_V1)
            with self._conn:
                self._conn.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (1, ?)",
                    (_utc_now(),),
                )

    def schema_version(self) -> int:
        row = self._conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
        return int(row["v"]) if row and row["v"] is not None else 0

    # --- Sessions ---

    def create_session(
        self,
        title: str,
        workspace_path: str | Path,
        domain: str,
        *,
        kind: str = "main",
        parent_session_id: int | None = None,
        fork_turn_id: int | None = None,
        adapter_id: int | None = None,
        folded_state: str = "",
    ) -> int:
        now = _utc_now()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO sessions(
                    title, kind, parent_session_id, fork_turn_id, workspace_path,
                    domain, adapter_id, folded_state, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)
                """,
                (
                    title.strip() or "Untitled session",
                    kind,
                    parent_session_id,
                    fork_turn_id,
                    str(workspace_path),
                    domain,
                    adapter_id,
                    folded_state,
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def get_session(self, session_id: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return dict(row) if row else None

    def list_sessions(
        self,
        *,
        status: str | None = None,
        domain: str | None = None,
        include_subagents: bool = False,
        query: str = "",
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status in ("open", "archived"):
            clauses.append("s.status = ?")
            params.append(status)
        if domain:
            clauses.append("s.domain = ?")
            params.append(domain)
        if not include_subagents:
            clauses.append("s.kind != 'subagent'")
        if query.strip():
            clauses.append("(s.title LIKE ? OR s.domain LIKE ?)")
            like = f"%{query.strip()}%"
            params.extend([like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT s.*,
                   a.version AS adapter_version,
                   (SELECT COUNT(*) FROM episodes e WHERE e.session_id = s.id AND e.kind = 'task') AS episode_count,
                   (SELECT COUNT(*) FROM episodes e WHERE e.session_id = s.id AND e.kind = 'task'
                    AND e.curated_status = 'pending'
                    AND (e.verifier_passed = 1 OR e.user_signal IN ('accepted','edited'))) AS ready_count,
                   (SELECT COUNT(*) FROM episodes e WHERE e.session_id = s.id AND e.kind = 'task'
                    AND e.curated_status = 'consolidated') AS consolidated_count
            FROM sessions s
            LEFT JOIN adapters a ON a.id = s.adapter_id
            {where}
            ORDER BY s.updated_at DESC, s.id DESC
            LIMIT ?
        """
        params.append(limit)
        return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def update_session(
        self,
        session_id: int,
        *,
        title: str | None = None,
        folded_state: str | None = None,
        status: str | None = None,
        adapter_id: int | None = None,
    ) -> None:
        sets = ["updated_at = ?"]
        params: list[Any] = [_utc_now()]
        if title is not None:
            sets.append("title = ?")
            params.append(title.strip() or "Untitled session")
        if folded_state is not None:
            sets.append("folded_state = ?")
            params.append(folded_state)
        if status is not None:
            sets.append("status = ?")
            params.append(status)
        if adapter_id is not None:
            sets.append("adapter_id = ?")
            params.append(adapter_id)
        params.append(session_id)
        with self._conn:
            self._conn.execute(f"UPDATE sessions SET {', '.join(sets)} WHERE id = ?", params)

    def delete_session(self, session_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    def fork_session(self, parent_session_id: int, title: str | None = None) -> int:
        parent = self.get_session(parent_session_id)
        if parent is None:
            raise KeyError(f"Session {parent_session_id} not found")
        last_turn = self._conn.execute(
            """
            SELECT t.id FROM turns t
            JOIN episodes e ON e.id = t.episode_id
            WHERE e.session_id = ?
            ORDER BY t.id DESC LIMIT 1
            """,
            (parent_session_id,),
        ).fetchone()
        fork_turn_id = int(last_turn["id"]) if last_turn else None
        fork_title = title.strip() if title and title.strip() else f"Fork of {parent['title']}"
        return self.create_session(
            title=fork_title,
            workspace_path=parent["workspace_path"],
            domain=parent["domain"],
            kind="fork",
            parent_session_id=parent_session_id,
            fork_turn_id=fork_turn_id,
            adapter_id=parent["adapter_id"],
            folded_state=parent["folded_state"],
        )

    # --- Episodes & Turns ---

    def create_episode(
        self,
        session_id: int,
        domain: str,
        task_prompt: str,
        *,
        adapter_id: int | None = None,
        kind: str = "task",
        verifier_cmd: str = "",
    ) -> int:
        now = _utc_now()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO episodes(
                    session_id, domain, adapter_id, kind, task_prompt,
                    status, verifier_cmd, created_at
                ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?)
                """,
                (session_id, domain, adapter_id, kind, task_prompt, verifier_cmd, now),
            )
            self._conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
            return int(cur.lastrowid)

    def finish_episode(
        self,
        episode_id: int,
        *,
        status: str = "completed",
        verifier_passed: bool | None = None,
        user_signal: str | None = None,
    ) -> None:
        sets = ["status = ?"]
        params: list[Any] = [status]
        if verifier_passed is not None:
            sets.append("verifier_passed = ?")
            params.append(1 if verifier_passed else 0)
        if user_signal is not None:
            sets.append("user_signal = ?")
            params.append(user_signal)
        params.append(episode_id)
        with self._conn:
            self._conn.execute(f"UPDATE episodes SET {', '.join(sets)} WHERE id = ?", params)

    def mark_episodes_curated(self, episode_ids: list[int], status: str) -> None:
        if not episode_ids:
            return
        placeholders = ",".join("?" for _ in episode_ids)
        with self._conn:
            self._conn.execute(
                f"UPDATE episodes SET curated_status = ? WHERE id IN ({placeholders})",
                [status, *episode_ids],
            )

    def get_episode(self, episode_id: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM episodes WHERE id = ?", (episode_id,)).fetchone()
        return dict(row) if row else None

    def list_episodes(
        self,
        *,
        session_id: int | None = None,
        domain: str | None = None,
        curated_status: str | None = None,
        kind: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if session_id is not None:
            clauses.append("session_id = ?")
            params.append(session_id)
        if domain is not None:
            clauses.append("domain = ?")
            params.append(domain)
        if curated_status is not None:
            clauses.append("curated_status = ?")
            params.append(curated_status)
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return [
            dict(r)
            for r in self._conn.execute(f"SELECT * FROM episodes {where} ORDER BY id ASC", params).fetchall()
        ]

    def count_ready_episodes(self, domain: str | None = None) -> int:
        if domain:
            row = self._conn.execute(
                """
                SELECT COUNT(*) AS c FROM episodes
                WHERE domain = ? AND kind = 'task' AND curated_status = 'pending'
                  AND (verifier_passed = 1 OR user_signal IN ('accepted','edited'))
                """,
                (domain,),
            ).fetchone()
        else:
            row = self._conn.execute(
                """
                SELECT COUNT(*) AS c FROM episodes
                WHERE kind = 'task' AND curated_status = 'pending'
                  AND (verifier_passed = 1 OR user_signal IN ('accepted','edited'))
                """
            ).fetchone()
        return int(row["c"]) if row else 0

    def add_turn(
        self,
        episode_id: int,
        seq: int,
        role: str,
        content: str = "",
        *,
        tool_name: str = "",
        tool_args: dict[str, Any] | None = None,
        tool_output_raw: str = "",
        tool_output_shown: str = "",
        injected_memory_ids: list[int] | None = None,
        token_est: int = 0,
    ) -> int:
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO turns(
                    episode_id, seq, role, content, tool_name, tool_args_json,
                    tool_output_raw, tool_output_shown, injected_memory_ids_json,
                    token_est, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    episode_id,
                    seq,
                    role,
                    content,
                    tool_name,
                    json.dumps(tool_args or {}, ensure_ascii=False),
                    tool_output_raw,
                    tool_output_shown,
                    json.dumps(injected_memory_ids or []),
                    token_est,
                    _utc_now(),
                ),
            )
            return int(cur.lastrowid)

    def get_turns(self, episode_id: int) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM turns WHERE episode_id = ? ORDER BY seq ASC, id ASC",
            (episode_id,),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["tool_args"] = json.loads(d["tool_args_json"] or "{}")
            d["injected_memory_ids"] = json.loads(d["injected_memory_ids_json"] or "[]")
            result.append(d)
        return result

    def get_session_turns(self, session_id: int, *, include_btw: bool = False, limit: int = 50) -> list[dict[str, Any]]:
        """Fetch turns for a session, following fork lineage up to fork_turn_id."""
        session = self.get_session(session_id)
        if session is None:
            return []
        chain: list[tuple[int, int | None]] = []
        cur = session
        seen: set[int] = set()
        while cur and cur["id"] not in seen:
            seen.add(cur["id"])
            chain.append((cur["id"], cur["fork_turn_id"]))
            if cur["kind"] == "fork" and cur["parent_session_id"]:
                cur = self.get_session(cur["parent_session_id"])
            else:
                break
        chain.reverse()

        turns: list[dict[str, Any]] = []
        kind_clause = "" if include_btw else "AND e.kind = 'task'"
        for idx, (sid, _) in enumerate(chain):
            cutoff = chain[idx + 1][1] if idx + 1 < len(chain) else None
            params: list[Any] = [sid]
            cutoff_clause = ""
            if cutoff is not None:
                cutoff_clause = "AND t.id <= ?"
                params.append(cutoff)
            rows = self._conn.execute(
                f"""
                SELECT t.*, e.kind AS episode_kind, e.task_prompt
                FROM turns t
                JOIN episodes e ON e.id = t.episode_id
                WHERE e.session_id = ? {kind_clause} {cutoff_clause}
                ORDER BY t.id ASC
                """,
                params,
            ).fetchall()
            for r in rows:
                d = dict(r)
                d["tool_args"] = json.loads(d["tool_args_json"] or "{}")
                d["injected_memory_ids"] = json.loads(d["injected_memory_ids_json"] or "[]")
                turns.append(d)
        return turns[-limit:] if limit else turns

    def get_turn_by_id(self, turn_id: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM turns WHERE id = ?", (turn_id,)).fetchone()
        return dict(row) if row else None

    # --- Memories ---

    def add_memory(
        self,
        domain: str,
        lesson: str,
        *,
        trigger_type: str = "fts",
        trigger_value: str = "",
        source_episode_id: int | None = None,
    ) -> int:
        clean = lesson.strip()
        if not clean:
            raise ValueError("memory lesson cannot be empty")
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO memories(domain, trigger_type, trigger_value, lesson, source_episode_id, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'active', ?)
                """,
                (domain, trigger_type, trigger_value.strip(), clean, source_episode_id, _utc_now()),
            )
            return int(cur.lastrowid)

    def list_memories(
        self,
        *,
        domain: str | None = None,
        status: str | None = "active",
        session_id: int | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if domain:
            clauses.append("m.domain = ?")
            params.append(domain)
        if status:
            clauses.append("m.status = ?")
            params.append(status)
        if session_id is not None:
            clauses.append("m.source_episode_id IN (SELECT id FROM episodes WHERE session_id = ?)")
            params.append(session_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return [
            dict(r)
            for r in self._conn.execute(
                f"SELECT m.* FROM memories m {where} ORDER BY m.hit_count DESC, m.id DESC",
                params,
            ).fetchall()
        ]

    def search_memories_fts(self, domain: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
        tokens = [t for t in "".join(ch if ch.isalnum() else " " for ch in query).split() if len(t) >= 2]
        if not tokens:
            return []
        fts_query = " OR ".join(f'"{t}"' for t in tokens[:8])
        rows = self._conn.execute(
            """
            SELECT m.* FROM memories m
            JOIN memories_fts f ON f.rowid = m.id
            WHERE m.domain = ? AND m.status = 'active' AND memories_fts MATCH ?
            ORDER BY bm25(memories_fts), m.hit_count DESC
            LIMIT ?
            """,
            (domain, fts_query, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def bump_memory_hits(self, memory_ids: list[int]) -> None:
        if not memory_ids:
            return
        placeholders = ",".join("?" for _ in memory_ids)
        with self._conn:
            self._conn.execute(
                f"UPDATE memories SET hit_count = hit_count + 1 WHERE id IN ({placeholders})",
                memory_ids,
            )

    def mark_memories_consolidated(self, memory_ids: list[int], adapter_id: int) -> None:
        if not memory_ids:
            return
        placeholders = ",".join("?" for _ in memory_ids)
        with self._conn:
            self._conn.execute(
                f"""
                UPDATE memories
                SET status = 'consolidated', consolidated_adapter_id = ?
                WHERE id IN ({placeholders}) AND status = 'active'
                """,
                [adapter_id, *memory_ids],
            )

    # --- Adapters ---

    def next_adapter_version(self, domain: str) -> int:
        row = self._conn.execute(
            "SELECT MAX(version) AS v FROM adapters WHERE domain = ?", (domain,)
        ).fetchone()
        return (int(row["v"]) + 1) if row and row["v"] is not None else 1

    def register_adapter(
        self,
        domain: str,
        version: int,
        *,
        parent_id: int | None = None,
        peft_path: str | Path = "",
        gguf_path: str | Path = "",
        status: str = "candidate",
        eval_score: float = 0.0,
        loss_curve: list[float] | None = None,
    ) -> int:
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO adapters(
                    domain, version, parent_id, peft_path, gguf_path,
                    status, eval_score, loss_curve_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    domain,
                    version,
                    parent_id,
                    str(peft_path),
                    str(gguf_path),
                    status,
                    eval_score,
                    json.dumps(loss_curve or []),
                    _utc_now(),
                ),
            )
            return int(cur.lastrowid)

    def get_active_adapter(self, domain: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM adapters WHERE domain = ? AND status = 'active' ORDER BY version DESC LIMIT 1",
            (domain,),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["loss_curve"] = json.loads(d["loss_curve_json"] or "[]")
        return d

    def get_adapter(self, adapter_id: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM adapters WHERE id = ?", (adapter_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["loss_curve"] = json.loads(d["loss_curve_json"] or "[]")
        return d

    def list_adapters(
        self,
        domain: str | None = None,
        *,
        statuses: tuple[str, ...] | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if domain:
            clauses.append("domain = ?")
            params.append(domain)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            params.extend(statuses)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM adapters {where} ORDER BY domain ASC, version DESC, id DESC",
            params,
        ).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["loss_curve"] = json.loads(d["loss_curve_json"] or "[]")
            result.append(d)
        return result

    def list_validated_adapters(self, domain: str | None = None) -> list[dict[str, Any]]:
        """List all Recall-Gate-validated adapters (active or previously promoted/retired)."""
        return self.list_adapters(domain=domain, statuses=("active", "retired"))

    def select_adapter(self, domain: str, adapter_id: int | None) -> dict[str, Any] | None:
        """Switch the active adapter for a domain to any validated version, or None for Base."""
        if adapter_id is None:
            with self._conn:
                self._conn.execute(
                    "UPDATE adapters SET status = 'retired' WHERE domain = ? AND status = 'active'",
                    (domain,),
                )
            return None

        adapter = self.get_adapter(adapter_id)
        if adapter is None:
            raise KeyError(f"Adapter {adapter_id} not found")
        if adapter["domain"] != domain:
            raise ValueError(f"Adapter {adapter_id} belongs to domain '{adapter['domain']}', not '{domain}'")
        if adapter["status"] not in ("active", "retired"):
            raise ValueError(f"Adapter {adapter_id} is '{adapter['status']}' and has not passed validation")

        with self._conn:
            self._conn.execute(
                "UPDATE adapters SET status = 'retired' WHERE domain = ? AND status = 'active' AND id != ?",
                (domain, adapter_id),
            )
            self._conn.execute(
                "UPDATE adapters SET status = 'active' WHERE id = ?",
                (adapter_id,),
            )
        return self.get_adapter(adapter_id)

    def promote_adapter(self, adapter_id: int, eval_score: float) -> None:
        adapter = self.get_adapter(adapter_id)
        if adapter is None:
            raise KeyError(f"Adapter {adapter_id} not found")
        with self._conn:
            self._conn.execute(
                "UPDATE adapters SET status = 'retired' WHERE domain = ? AND status = 'active'",
                (adapter["domain"],),
            )
            self._conn.execute(
                "UPDATE adapters SET status = 'active', eval_score = ? WHERE id = ?",
                (eval_score, adapter_id),
            )

    def reject_adapter(self, adapter_id: int, eval_score: float) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE adapters SET status = 'rejected', eval_score = ? WHERE id = ?",
                (eval_score, adapter_id),
            )

    # --- Eval Cases & Runs ---

    def add_eval_case(
        self,
        domain: str,
        prompt: str,
        verify_cmd: str,
        *,
        setup_cmd: str = "",
        linked_memory_id: int | None = None,
        is_anchor: bool = False,
    ) -> int:
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO eval_cases(domain, prompt, setup_cmd, verify_cmd, linked_memory_id, is_anchor, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (domain, prompt, setup_cmd, verify_cmd, linked_memory_id, 1 if is_anchor else 0, _utc_now()),
            )
            return int(cur.lastrowid)

    def list_eval_cases(self, domain: str) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self._conn.execute(
                "SELECT * FROM eval_cases WHERE domain = ? ORDER BY is_anchor DESC, id ASC",
                (domain,),
            ).fetchall()
        ]

    def record_eval_run(
        self,
        adapter_id: int | None,
        case_id: int,
        passed: bool,
        *,
        retries: int = 0,
        duration_ms: int = 0,
    ) -> int:
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO eval_runs(adapter_id, case_id, passed, retries, duration_ms, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (adapter_id, case_id, 1 if passed else 0, retries, duration_ms, _utc_now()),
            )
            return int(cur.lastrowid)

    def get_eval_results(self, adapter_id: int | None, domain: str) -> dict[int, bool]:
        if adapter_id is None:
            rows = self._conn.execute(
                """
                SELECT r.case_id, r.passed
                FROM eval_runs r
                JOIN eval_cases c ON c.id = r.case_id
                WHERE r.adapter_id IS NULL AND c.domain = ?
                ORDER BY r.id ASC
                """,
                (domain,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT r.case_id, r.passed
                FROM eval_runs r
                JOIN eval_cases c ON c.id = r.case_id
                WHERE r.adapter_id = ? AND c.domain = ?
                ORDER BY r.id ASC
                """,
                (adapter_id, domain),
            ).fetchall()
        return {int(r["case_id"]): bool(r["passed"]) for r in rows}
