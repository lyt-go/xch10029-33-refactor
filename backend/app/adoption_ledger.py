"""评审采用处置台账：受理号、意见版本、施工段资格、处置凭据与开工实签。

与 ``app.store`` 共用同一个 SQLite 数据库文件，但使用独立的表，
不改动 ``modules`` 表中既有 18 个业务模块的任何记录与 CSV 口径。

- ``adoption_docs``：按 key 存放聚合档案（如 ``case:AD-618``），读改写在
  ``BEGIN IMMEDIATE`` 事务内完成，保证“撤销段 + 确认开工”并发时判定原子。
- ``adoption_events``：只追加的事实流水，撤销、申请、实签、恢复均留痕，
  供“从原受理回查事实冲突与后续可办范围”。
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import json
import sqlite3
from pathlib import Path
from typing import Any


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class AdoptionLedger:
    def __init__(self, db_path: str | Path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS adoption_docs ("
                "key TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS adoption_events ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "kind TEXT NOT NULL, ref TEXT, payload TEXT NOT NULL, "
                "created_at TEXT NOT NULL)"
            )
            db.commit()

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    # ── 聚合档案 ──────────────────────────────────────────────────────
    def get_doc(self, key: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT payload FROM adoption_docs WHERE key=?", (key,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def put_doc(self, key: str, payload: dict[str, Any], *, updated_at: str | None = None) -> None:
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO adoption_docs(key, payload, updated_at) VALUES (?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET payload=excluded.payload, "
                "updated_at=excluded.updated_at",
                (key, json.dumps(payload, ensure_ascii=False), updated_at or now_text()),
            )

    def all_docs(self) -> dict[str, dict[str, Any]]:
        with closing(self.connect()) as db:
            rows = db.execute("SELECT key, payload FROM adoption_docs").fetchall()
        return {key: json.loads(payload) for key, payload in rows}

    def reset_docs(self, docs: dict[str, dict[str, Any]]) -> None:
        """测试/演示用：整表替换为给定档案并清空事件流水。"""
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM adoption_docs")
            db.execute("DELETE FROM adoption_events")
            for key, payload in docs.items():
                db.execute(
                    "INSERT INTO adoption_docs(key, payload, updated_at) VALUES (?,?,?)",
                    (key, json.dumps(payload, ensure_ascii=False), now_text()),
                )

    # ── 事件流水 ──────────────────────────────────────────────────────
    def add_event(
        self,
        kind: str,
        payload: dict[str, Any],
        *,
        ref: str | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        ts = created_at or now_text()
        with closing(self.connect()) as db, db:
            cur = db.execute(
                "INSERT INTO adoption_events(kind, ref, payload, created_at) "
                "VALUES (?,?,?,?)",
                (kind, ref, json.dumps(payload, ensure_ascii=False), ts),
            )
            event_id = int(cur.lastrowid)
        return {"id": event_id, "kind": kind, "ref": ref, "payload": payload, "created_at": ts}

    def list_events(self, ref: str | None = None) -> list[dict[str, Any]]:
        with closing(self.connect()) as db:
            if ref is None:
                rows = db.execute(
                    "SELECT id, kind, ref, payload, created_at FROM adoption_events ORDER BY id"
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT id, kind, ref, payload, created_at FROM adoption_events "
                    "WHERE ref=? OR payload LIKE ? ORDER BY id",
                    (ref, f'%"{ref}"%'),
                ).fetchall()
        return [
            {"id": eid, "kind": kind, "ref": r, "payload": json.loads(payload), "created_at": ts}
            for eid, kind, r, payload, ts in rows
        ]

    # ── 读改写事务（判定与落账原子完成） ─────────────────────────────
    def transact_case(self, case_no: str):
        """返回一个上下文管理器，进入时锁定并读出 case 文档与事件列表。

        用法::

            with ledger.transact_case("AD-618") as tx:
                case = tx.case
                ... 修改 case ...
                tx.add_event(...)
            # 退出时统一写回文档；事件在 add_event 时已同事务追加。
        """
        return _CaseTransaction(self, case_no)


class _CaseTransaction:
    def __init__(self, ledger: AdoptionLedger, case_no: str):
        self.ledger = ledger
        self.case_no = case_no
        self._db: sqlite3.Connection | None = None
        self.case: dict[str, Any] | None = None
        self.events: list[dict[str, Any]] = []

    def __enter__(self) -> "_CaseTransaction":
        self._db = self.ledger.connect()
        self._db.execute("BEGIN IMMEDIATE")
        row = self._db.execute(
            "SELECT payload FROM adoption_docs WHERE key=?", (f"case:{self.case_no}",)
        ).fetchone()
        if row is None:
            self._db.rollback()
            self._db.close()
            raise KeyError(self.case_no)
        self.case = json.loads(row[0])
        return self

    def add_event(self, kind: str, payload: dict[str, Any], *, created_at: str | None = None) -> dict[str, Any]:
        assert self._db is not None
        ts = created_at or now_text()
        cur = self._db.execute(
            "INSERT INTO adoption_events(kind, ref, payload, created_at) VALUES (?,?,?,?)",
            (kind, self.case_no, json.dumps(payload, ensure_ascii=False), ts),
        )
        event = {
            "id": int(cur.lastrowid), "kind": kind, "ref": self.case_no,
            "payload": payload, "created_at": ts,
        }
        self.events.append(event)
        return event

    def __exit__(self, exc_type, exc, tb) -> bool:
        assert self._db is not None
        try:
            if exc_type is None:
                self._db.execute(
                    "UPDATE adoption_docs SET payload=?, updated_at=? WHERE key=?",
                    (
                        json.dumps(self.case, ensure_ascii=False),
                        now_text(),
                        f"case:{self.case_no}",
                    ),
                )
                self._db.commit()
            else:
                self._db.rollback()
        finally:
            self._db.close()
        return False
