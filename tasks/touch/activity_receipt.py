"""Bounded bonus-drop execution and independent quota receipt checks."""
from dataclasses import dataclass


@dataclass(frozen=True)
class DoubleDropResult:
    status: str
    planned: int
    settled: int | None
    before: int
    after: int | None = None


def _integer_quota(quota):
    return (quota is not None and type(quota.remaining) is int
            and type(quota.total) is int and 0 <= quota.remaining <= quota.total)


def execute_quota_batch(quota, plan, *, run_instance, reopen_event, read_quota, wait):
    """Run once; only stable, matching quota consumption confirms bonus drops.

    reopen_event must provide an independently verified navigation path. It
    must not claim rewards or start a challenge. A failed receipt is terminal
    for this invocation; never replay a spending operation to obtain evidence.
    """
    if not callable(reopen_event):
        raise ValueError("A verified event return adapter is required")
    if not all(callable(adapter) for adapter in (run_instance, read_quota, wait)):
        raise ValueError("Explicit execution and receipt adapters are required")
    kind, name, planned = plan
    if not _integer_quota(quota) or type(planned) is not int or not 0 < planned <= quota.remaining:
        raise ValueError("Invalid quota batch")
    settled = run_instance(kind, name, planned)
    if type(settled) is not int or not 0 <= settled <= planned:
        return DoubleDropResult("settlement_unconfirmed", planned, None, quota.remaining)
    if reopen_event(quota.event) is not True:
        return DoubleDropResult("return_unconfirmed", planned, settled, quota.remaining)
    first = read_quota(quota.event)
    wait()
    second = read_quota(quota.event)
    if (not _integer_quota(first) or not _integer_quota(second)
            or first != second or first.event != quota.event
            or first.total != quota.total or not 0 <= first.remaining <= quota.remaining):
        return DoubleDropResult("quota_unconfirmed", planned, settled, quota.remaining)
    if quota.remaining - first.remaining != settled:
        return DoubleDropResult("quota_mismatch", planned, settled, quota.remaining, first.remaining)
    if settled == 0:
        status = "no_progress"
    elif first.remaining == 0:
        status = "exhausted"
    elif settled == planned:
        status = "batch_confirmed"
    else:
        status = "partial_confirmed"
    return DoubleDropResult(status, planned, settled, quota.remaining, first.remaining)
