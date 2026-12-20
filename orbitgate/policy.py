"""Deterministic policy engine for autonomous-agent payments.

An AI agent may *propose* a payment; it may never *authorize* one.
OrbitGate evaluates every proposal against a human-written policy and
produces a signed-by-construction receipt: the SHA-256 hash of the
canonical decision record.  That hash is anchored on Stellar as the
transaction memo (MemoHash), so anyone can later recompute the receipt
and prove the payment was inside policy at the moment it settled.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation


@dataclass
class Policy:
    """Human-owned guardrails for one agent wallet."""

    allowlist: dict[str, str]  # destination account -> human label
    per_tx_cap_xlm: str = "5"
    daily_cap_xlm: str = "20"
    task_envelope_xlm: str = "12"  # budget for a single task, then it stops
    cooldown_seconds: int = 0
    require_purpose: bool = True
    policy_id: str = "orbitgate-default-v1"

    def fingerprint(self) -> str:
        canonical = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass
class Proposal:
    destination: str
    amount_xlm: str
    purpose: str
    task_id: str
    idempotency_key: str


@dataclass
class Decision:
    approved: bool
    reasons: list[str]
    proposal: Proposal
    policy_fingerprint: str
    decided_at: int
    spent_today_before: str
    spent_task_before: str

    @property
    def receipt(self) -> dict:
        return {
            "v": 1,
            "approved": self.approved,
            "reasons": self.reasons,
            "destination": self.proposal.destination,
            "amount_xlm": self.proposal.amount_xlm,
            "purpose": self.proposal.purpose,
            "task_id": self.proposal.task_id,
            "idempotency_key": self.proposal.idempotency_key,
            "policy": self.policy_fingerprint,
            "decided_at": self.decided_at,
            "spent_today_before": self.spent_today_before,
            "spent_task_before": self.spent_task_before,
        }

    @property
    def receipt_hash(self) -> bytes:
        canonical = json.dumps(self.receipt, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).digest()

    @property
    def receipt_hex(self) -> str:
        return self.receipt_hash.hex()


@dataclass
class Ledger:
    """In-memory spend ledger; the chain is the durable audit trail."""

    spent_by_day: dict[str, Decimal] = field(default_factory=dict)
    spent_by_task: dict[str, Decimal] = field(default_factory=dict)
    seen_keys: set[str] = field(default_factory=set)
    last_payment_at: int = 0

    @staticmethod
    def _day(ts: int) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(ts))


class PolicyEngine:
    def __init__(self, policy: Policy, ledger: Ledger | None = None):
        self.policy = policy
        self.ledger = ledger or Ledger()

    def evaluate(self, proposal: Proposal, now: int | None = None) -> Decision:
        now = int(time.time()) if now is None else now
        p, led = self.policy, self.ledger
        reasons: list[str] = []

        try:
            amount = Decimal(proposal.amount_xlm)
        except InvalidOperation:
            amount = Decimal("-1")
        if amount <= 0:
            reasons.append("amount must be positive")
        if proposal.destination not in p.allowlist:
            reasons.append("destination not in allowlist")
        if amount > Decimal(p.per_tx_cap_xlm):
            reasons.append(f"amount exceeds per-transaction cap {p.per_tx_cap_xlm} XLM")
        day = Ledger._day(now)
        spent_today = led.spent_by_day.get(day, Decimal("0"))
        spent_task = led.spent_by_task.get(proposal.task_id, Decimal("0"))
        if spent_today + amount > Decimal(p.daily_cap_xlm):
            reasons.append(f"daily cap {p.daily_cap_xlm} XLM would be exceeded")
        if spent_task + amount > Decimal(p.task_envelope_xlm):
            reasons.append(
                f"task envelope {p.task_envelope_xlm} XLM exhausted for {proposal.task_id}"
            )
        if proposal.idempotency_key in led.seen_keys:
            reasons.append("duplicate idempotency key (replay blocked)")
        if p.require_purpose and not proposal.purpose.strip():
            reasons.append("purpose is required")
        if p.cooldown_seconds and led.last_payment_at:
            if now - led.last_payment_at < p.cooldown_seconds:
                reasons.append(f"cooldown {p.cooldown_seconds}s not elapsed")

        decision = Decision(
            approved=not reasons,
            reasons=reasons or ["within policy"],
            proposal=proposal,
            policy_fingerprint=p.fingerprint(),
            decided_at=now,
            spent_today_before=str(spent_today),
            spent_task_before=str(spent_task),
        )
        if decision.approved:
            led.spent_by_day[day] = spent_today + amount
            led.spent_by_task[proposal.task_id] = spent_task + amount
            led.seen_keys.add(proposal.idempotency_key)
            led.last_payment_at = now
        return decision
