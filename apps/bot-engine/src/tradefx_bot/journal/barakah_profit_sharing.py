"""Barakah Profit-Sharing Journal Calculator (50% Owner : 50% Infaq above High-Water Mark)."""

from __future__ import annotations

from dataclasses import dataclass, field

from tradefx_bot.core.config import ProfitSharingConfig


@dataclass(frozen=True)
class BucketAllocation:
    code: str
    name: str
    priority_order: int
    allocation_pct: float
    amount: float
    dalil_reference: str


@dataclass(frozen=True)
class BarakahPeriodReport:
    period_label: str
    currency: str
    period_net_profit: float
    cumulative_net_profit: float
    hwm_before: float
    hwm_after: float
    allocatable_profit: float
    owner_share_amount: float
    charity_share_amount: float
    buckets: list[BucketAllocation] = field(default_factory=list)
    swap_detected_count: int = 0
    swap_warning: str | None = None


class BarakahProfitSharingCalculator:
    """Computes fair 50/50 profit sharing strictly on Net Realized Profit above HWM."""

    def __init__(self, config: ProfitSharingConfig | None = None) -> None:
        self.config = config or ProfitSharingConfig()

    def settle_period(
        self,
        *,
        period_label: str,
        period_net_profit: float,
        previous_cumulative_profit: float,
        hwm_before: float,
        currency: str = "USD",
        swap_detected_count: int = 0,
    ) -> BarakahPeriodReport:
        cumulative_after = round(previous_cumulative_profit + period_net_profit, 2)
        hwm_effective = max(0.0, hwm_before)

        if not self.config.is_enabled or cumulative_after <= hwm_effective:
            allocatable = 0.0
            hwm_after = hwm_effective
        else:
            allocatable = round(cumulative_after - hwm_effective, 2)
            hwm_after = cumulative_after

        owner_share = round(allocatable * (self.config.owner_share_pct / 100.0), 2)
        charity_share = round(allocatable - owner_share, 2)

        buckets: list[BucketAllocation] = []
        if charity_share > 0 and self.config.buckets:
            sorted_buckets = sorted(self.config.buckets, key=lambda b: b.priority_order)
            running = 0.0
            for idx, b in enumerate(sorted_buckets):
                if idx == len(sorted_buckets) - 1:
                    amt = round(charity_share - running, 2)
                else:
                    amt = round(charity_share * (b.allocation_pct / 100.0), 2)
                    running = round(running + amt, 2)
                buckets.append(
                    BucketAllocation(
                        code=b.code,
                        name=b.name,
                        priority_order=b.priority_order,
                        allocation_pct=b.allocation_pct,
                        amount=amt,
                        dalil_reference=b.dalil_reference,
                    )
                )

        swap_warning = None
        if swap_detected_count > 0:
            swap_warning = (
                f"Detected {swap_detected_count} trade(s) with non-zero swap. "
                "Verify Exness Extended Swap-Free status (HR. Muslim 1015 / DSN-MUI 28/2002)."
            )

        return BarakahPeriodReport(
            period_label=period_label,
            currency=currency,
            period_net_profit=round(period_net_profit, 2),
            cumulative_net_profit=cumulative_after,
            hwm_before=round(hwm_effective, 2),
            hwm_after=round(hwm_after, 2),
            allocatable_profit=allocatable,
            owner_share_amount=owner_share,
            charity_share_amount=charity_share,
            buckets=buckets,
            swap_detected_count=swap_detected_count,
            swap_warning=swap_warning,
        )
