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
        timeout_seconds: float = 10.0,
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
        resp = self._client.patch(
            f"{self.base_url}/rest/v1/bot_commands",
            params={"id": f"eq.{command_id}"},
            json=payload,
            headers=self.headers,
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

    def insert_backtest_run(self, record: dict[str, Any]) -> None:
        headers = {**self.headers, "Prefer": "return=minimal"}
        resp = self._client.post(
            f"{self.base_url}/rest/v1/backtest_runs",
            json=record,
            headers=headers,
        )
        resp.raise_for_status()
