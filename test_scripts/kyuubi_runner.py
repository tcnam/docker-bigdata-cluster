#!/usr/bin/env python3
"""
Reusable Apache Kyuubi REST API SQL Runner.

Opens a Kyuubi session, splits a SQL file into statements, executes each
statement sequentially within the same session (preserving USE <db> and warm
Spark engine state), polls until completion, and always closes the session.

Uses Python standard library only so it runs on macOS/Linux hosts and inside
Airflow containers without extra dependencies.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

TERMINAL_STATES = {
    "FINISHED_STATE",
    "ERROR_STATE",
    "CANCELED_STATE",
    "CLOSED_STATE",
    "TIMEDOUT_STATE",
}


def split_sql_statements(sql_text: str) -> list[str]:
    """Split SQL text into executable statements, stripping comments outside quotes."""
    statements: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False

    i = 0
    n = len(sql_text)
    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                buf.append(ch)
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue

        if not in_single and not in_double:
            if ch == "-" and nxt == "-":
                in_line_comment = True
                i += 2
                continue
            if ch == "/" and nxt == "*":
                in_block_comment = True
                i += 2
                continue
            if ch == ";":
                stmt = "".join(buf).strip()
                if stmt:
                    statements.append(stmt)
                buf = []
                i += 1
                continue

        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double

        buf.append(ch)
        i += 1

    trailing = "".join(buf).strip()
    if trailing:
        statements.append(trailing)
    return statements


class KyuubiRestClient:
    def __init__(
        self,
        base_url: str,
        user: str = "spark",
        password: str = "",
        verify_ssl: bool = True,
        request_timeout: int = 60,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.user = user
        self.request_timeout = request_timeout

        token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
        self._auth_header = f"Basic {token}"

        if verify_ssl:
            self._ssl_ctx = ssl.create_default_context()
        else:
            self._ssl_ctx = ssl._create_unverified_context()

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Authorization": self._auth_header,
            "Accept": "application/json",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(
                req, timeout=self.request_timeout, context=self._ssl_ctx
            ) as resp:
                raw = resp.read().decode("utf-8").strip()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"Kyuubi REST HTTP {exc.code} on {method} {url}: {body}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Failed to reach Kyuubi REST at {url}: {exc.reason}"
            ) from exc

    def open_session(self, configs: dict[str, str] | None = None) -> str:
        body: dict[str, Any] = {"configs": configs or {}}
        resp = self._request("POST", "/api/v1/sessions", body)
        session_id = resp.get("identifier")
        if not session_id:
            raise RuntimeError(f"Failed to open Kyuubi session: {resp}")
        return session_id

    def close_session(self, session_id: str) -> None:
        self._request("DELETE", f"/api/v1/sessions/{session_id}")

    def submit_statement(
        self, session_id: str, statement: str, query_timeout: int = 0
    ) -> str:
        body = {
            "statement": statement,
            "runAsync": True,
            "queryTimeout": query_timeout,
        }
        resp = self._request(
            "POST", f"/api/v1/sessions/{session_id}/operations/statement", body
        )
        op_id = resp.get("identifier")
        if not op_id:
            raise RuntimeError(f"Failed to submit statement: {resp}")
        return op_id

    def get_operation_event(self, op_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/operations/{op_id}/event")

    def get_operation_log(self, op_id: str, max_rows: int = 50) -> list[str]:
        try:
            resp = self._request(
                "GET", f"/api/v1/operations/{op_id}/log?maxrows={max_rows}"
            )
            return resp.get("logRowSet", [])
        except Exception:
            return []

    def close_operation(self, op_id: str) -> None:
        try:
            self._request("DELETE", f"/api/v1/operations/{op_id}")
        except Exception:
            pass

    def execute_statement(
        self,
        session_id: str,
        statement: str,
        poll_interval: float = 2.0,
        query_timeout: int = 0,
    ) -> float:
        start = time.monotonic()
        op_id = self.submit_statement(
            session_id, statement, query_timeout=query_timeout
        )
        try:
            last_state = ""
            while True:
                event = self.get_operation_event(op_id)
                state = event.get("state", "UNKNOWN")
                if state != last_state:
                    print(f"    state={state}", flush=True)
                    last_state = state
                if state in TERMINAL_STATES:
                    elapsed = time.monotonic() - start
                    if state != "FINISHED_STATE":
                        logs = self.get_operation_log(op_id)
                        err_detail = event.get("exception") or event.get(
                            "errorMessage"
                        ) or "\n".join(logs[-15:])
                        raise RuntimeError(
                            f"Statement failed with state={state} after {elapsed:.1f}s:\n{err_detail}"
                        )
                    return elapsed
                time.sleep(poll_interval)
        finally:
            self.close_operation(op_id)


def rewrite_sql_database(sql_text: str, source_db: str, target_db: str) -> str:
    """Replace references to source_db (DDL/USE/qualified tables) with target_db for parallel isolation."""
    if not target_db or target_db == source_db:
        return sql_text
    escaped = re.escape(source_db)
    sql_text = re.sub(
        rf"(?i)(\b(?:DATABASE|SCHEMA|EXISTS|USE)\s+){escaped}\b",
        rf"\g<1>{target_db}",
        sql_text,
    )
    sql_text = re.sub(rf"\b{escaped}(?=\.)", target_db, sql_text)
    return sql_text


def run_sql_file(
    sql_path: str | Path,
    kyuubi_url: str = "http://gateway:10099",
    user: str = "spark",
    password: str = "",
    verify_ssl: bool = True,
    poll_interval: float = 2.0,
    session_configs: dict[str, str] | None = None,
    source_db: str = "raw",
    target_db: str | None = None,
) -> dict[str, Any]:
    path = Path(sql_path)
    if not path.is_file():
        raise FileNotFoundError(f"SQL file not found: {path}")

    sql_text = path.read_text(encoding="utf-8")
    if target_db:
        sql_text = rewrite_sql_database(sql_text, source_db=source_db, target_db=target_db)

    statements = split_sql_statements(sql_text)
    if not statements:
        raise ValueError(f"No SQL statements found in {path}")

    client = KyuubiRestClient(
        base_url=kyuubi_url,
        user=user,
        password=password,
        verify_ssl=verify_ssl,
    )

    print(
        f"Opening Kyuubi session at {kyuubi_url} as user='{user}' "
        f"({len(statements)} statements from {path.name})...",
        flush=True,
    )
    session_id = client.open_session(configs=session_configs)
    print(f"Opened session: {session_id}", flush=True)

    total_start = time.monotonic()
    completed = 0
    try:
        for idx, stmt in enumerate(statements, start=1):
            preview = " ".join(stmt.split())[:100]
            print(f"[{idx}/{len(statements)}] {preview}", flush=True)
            elapsed = client.execute_statement(
                session_id, stmt, poll_interval=poll_interval
            )
            print(f"    completed in {elapsed:.1f}s", flush=True)
            completed += 1
    finally:
        print(f"Closing Kyuubi session: {session_id}", flush=True)
        try:
            client.close_session(session_id)
        except Exception as exc:
            print(f"Warning: failed to close session {session_id}: {exc}", flush=True)

    total_elapsed = time.monotonic() - total_start
    print(
        f"All {completed}/{len(statements)} statements finished in {total_elapsed:.1f}s.",
        flush=True,
    )
    return {
        "session_id": session_id,
        "sql_file": str(path),
        "statements_executed": completed,
        "elapsed_seconds": round(total_elapsed, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Execute a SQL file against Apache Kyuubi via REST API."
    )
    parser.add_argument("sql_file", help="Path to the .sql file to execute")
    parser.add_argument(
        "--url",
        default="https://gateway.localhost",
        help="Kyuubi REST base URL (default: https://gateway.localhost)",
    )
    parser.add_argument("--user", default="spark", help="Kyuubi session user (default: spark)")
    parser.add_argument("--password", default="", help="Kyuubi password (default: empty)")
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS certificate verification (for self-signed local certs)",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=2.0,
        help="Seconds between operation status polls (default: 2.0)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and print SQL statements without connecting to Kyuubi",
    )
    args = parser.parse_args()

    if args.dry_run:
        stmts = split_sql_statements(Path(args.sql_file).read_text(encoding="utf-8"))
        print(f"Parsed {len(stmts)} statements from {args.sql_file}:")
        for idx, stmt in enumerate(stmts, start=1):
            preview = " ".join(stmt.split())[:100]
            print(f"  [{idx}] {preview}")
        return 0

    run_sql_file(
        sql_path=args.sql_file,
        kyuubi_url=args.url,
        user=args.user,
        password=args.password,
        verify_ssl=not args.insecure,
        poll_interval=args.poll_interval,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
