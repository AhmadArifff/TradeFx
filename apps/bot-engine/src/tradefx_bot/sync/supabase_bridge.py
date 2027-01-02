"""Outbound-only HTTPS bridge to Supabase PostgREST & Atomic RPC (Service Role)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx


class SupabaseBridge:
    """Lightweight REST/RPC client using SUPABASE_SERVICE_ROLE_KEY (never exposed to frontend)."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        timeout_seconds: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = supabase_url.rstrip("/")
        self.headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds, headers=self.headers)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def find_account(
        self, *, account_id: str | None = None, mt5_login: int = 0, mt5_server: str = ""
    ) -> dict[str, Any] | None:
        params: dict[str, str] = {"select": "*", "limit": "1"}
        if account_id and not account_id.startswith("CHANGE_ME") and account_id != "local-demo":
            params["id"] = f"eq.{account_id}"
        else:
            params["mt5_login"] = f"eq.{mt5_login}"
            if mt5_server:
                params["mt5_server"] = f"eq.{mt5_server}"
        resp = self._client.get(
            f"{self.base_url}/rest/v1/trading_accounts", params=params, headers=self.headers
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if isinstance(rows, list) and rows else None

    def fetch_bot_config(self, account_id: str) -> dict[str, Any] | None:
        resp = self._client.get(
            f"{self.base_url}/rest/v1/bot_configs",
            params={"account_id": f"eq.{account_id}", "select": "*", "limit": "1"},
            headers=self.headers,
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if isinstance(rows, list) and rows else None

    def update_bot_config_state(
        self,
        account_id: str,
        *,
        is_running: bool | None = None,
        circuit_breaker_tripped: bool | None = None,
        circuit_breaker_reason: str | None = None,
    ) -> None:
        body: dict[str, Any] = {}
        if is_running is not None:
            body["is_running"] = is_running
        if circuit_breaker_tripped is not None:
            body["circuit_breaker_tripped"] = circuit_breaker_tripped
            body["circuit_breaker_reason"] = circuit_breaker_reason
        if not body:
            return
        headers = {**self.headers, "Prefer": "return=minimal"}
        resp = self._client.patch(
            f"{self.base_url}/rest/v1/bot_configs",
            params={"account_id": f"eq.{account_id}"},
            json=body,
            headers=headers,
        )
        resp.raise_for_status()

    def fetch_symbol_rules(self, account_id: str) -> list[dict[str, Any]]:
        resp = self._client.get(
            f"{self.base_url}/rest/v1/symbol_session_rules",
            params={"account_id": f"eq.{account_id}", "select": "*"},
            headers=self.headers,
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows if isinstance(rows, list) else []

    def fetch_runtime_state(self, account_id: str) -> dict[str, Any] | None:
        resp = self._client.get(
            f"{self.base_url}/rest/v1/account_runtime_state",
            params={"account_id": f"eq.{account_id}", "select": "*", "limit": "1"},
            headers=self.headers,
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if isinstance(rows, list) and rows else None

    def upsert_runtime_state(self, state: dict[str, Any]) -> None:
        headers = {**self.headers, "Prefer": "resolution=merge-duplicates,return=minimal"}
        resp = self._client.post(
            f"{self.base_url}/rest/v1/account_runtime_state",
            params={"on_conflict": "account_id"},
            json=state,
            headers=headers,
        )
        resp.raise_for_status()

    def claim_pending_commands(self, account_id: str, instance_id: str) -> list[dict[str, Any]]:
        resp = self._client.post(
            f"{self.base_url}/rest/v1/rpc/claim_pending_commands",
            json={"p_account_id": account_id, "p_instance_id": instance_id},
            headers=self.headers,
        )
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, list) else []

    def complete_command(
        self,
        command_id: str,
        *,
        status: str,
        result_message: str,
        result_payload: dict[str, Any] | None = None,
    ) -> None:
        payload = {
            "status": status,
            "result_message": result_message,
            "result_payload": result_payload or {},
            "executed_at": datetime.now(UTC).isoformat(),
        }
        headers = {**self.headers, "Prefer": "return=minimal"}
        resp = self._client.patch(
            f"{self.base_url}/rest/v1/bot_commands",
            params={"id": f"eq.{command_id}"},
            json=payload,
            headers=headers,
        )
        resp.raise_for_status()

    def upsert_heartbeat(
        self,
        *,
        account_id: str,
        owner_id: str,
        instance_id: str,
        bot_state: str,
        mt5_connected: bool,
        algo_trading_allowed: bool,
        balance: float,
        equity: float,
        free_margin: float,
        margin_level_pct: float | None,
        floating_pnl: float,
        daily_pnl: float,
        daily_dd_used_pct: float,
        overall_dd_used_pct: float,
        open_positions_count: int,
        live_spreads: dict[str, int],
        last_eval_summary: list[dict[str, Any]],
        engine_version: str,
        lease_ttl_seconds: int = 45,
    ) -> None:
        now = datetime.now(UTC)
        body = {
            "account_id": account_id,
            "owner_id": owner_id,
            "instance_id": instance_id,
            "lease_expires_at": (now + timedelta(seconds=lease_ttl_seconds)).isoformat(),
            "bot_state": bot_state,
            "mt5_connected": mt5_connected,
            "algo_trading_allowed": algo_trading_allowed,
            "balance": round(balance, 2),
            "equity": round(equity, 2),
            "free_margin": round(free_margin, 2),
            "margin_level_pct": round(margin_level_pct, 2) if margin_level_pct is not None else None,
            "floating_pnl": round(floating_pnl, 2),
            "daily_pnl": round(daily_pnl, 2),
            "daily_dd_used_pct": round(daily_dd_used_pct, 2),
            "overall_dd_used_pct": round(overall_dd_used_pct, 2),
            "open_positions_count": open_positions_count,
            "live_spreads": live_spreads,
            "last_eval_summary": last_eval_summary[-10:],
            "engine_version": engine_version,
            "last_seen_at": now.isoformat(),
        }
        headers = {**self.headers, "Prefer": "resolution=merge-duplicates,return=minimal"}
        resp = self._client.post(
            f"{self.base_url}/rest/v1/bot_heartbeats",
            params={"on_conflict": "account_id"},
            json=body,
            headers=headers,
        )
        resp.raise_for_status()

    def upsert_trades(self, records: list[dict[str, Any]]) -> None:
        if not records:
            return
        headers = {**self.headers, "Prefer": "resolution=merge-duplicates,return=minimal"}
        resp = self._client.post(
            f"{self.base_url}/rest/v1/trades",
            params={"on_conflict": "account_id,mt5_position_id"},
            json=records,
            headers=headers,
        )
        resp.raise_for_status()

    def insert_equity_snapshot(
        self, *, account_id: str, owner_id: str, balance: float, equity: float, daily_pnl: float
    ) -> None:
        headers = {**self.headers, "Prefer": "return=minimal"}
        resp = self._client.post(
            f"{self.base_url}/rest/v1/equity_snapshots",
            json={
                "account_id": account_id,
                "owner_id": owner_id,
                "balance": round(balance, 2),
                "equity": round(equity, 2),
                "daily_pnl": round(daily_pnl, 2),
            },
            headers=headers,
        )
        resp.raise_for_status()

    def insert_alert_log(
        self,
        *,
        account_id: str,
        owner_id: str,
        severity: str,
        category: str,
        message: str,
        dedup_key: str | None = None,
    ) -> None:
        headers = {**self.headers, "Prefer": "return=minimal"}
        resp = self._client.post(
            f"{self.base_url}/rest/v1/alert_logs",
            json={
                "account_id": account_id,
                "owner_id": owner_id,
                "severity": severity,
                "category": category,
                "message": message,
                "dedup_key": dedup_key,
                "sent_to_telegram": False,
            },
            headers=headers,
        )
        resp.raise_for_status()

    def insert_backtest_run(self, record: dict[str, Any]) -> None:
        headers = {**self.headers, "Prefer": "return=minimal"}
        resp = self._client.post(
            f"{self.base_url}/rest/v1/backtest_runs",
            json=record,
            headers=headers,
        )
        resp.raise_for_status()

    def upsert_market_analysis_snapshots(self, records: list[dict[str, Any]]) -> None:
        if not records:
            return
        headers = {**self.headers, "Prefer": "resolution=merge-duplicates,return=minimal"}
        resp = self._client.post(
            f"{self.base_url}/rest/v1/market_analysis_snapshots",
            params={"on_conflict": "account_id,canonical_symbol,timeframe"},
            json=records,
            headers=headers,
        )
        resp.raise_for_status()
