# OrbitGate — policy-enforced agent payments on Stellar

**An AI agent may propose a payment. It may never authorize one.**

OrbitGate sits between an autonomous agent and its Stellar wallet. The
human writes a policy once — payee allowlist, per-transaction cap, daily
cap, a per-task budget envelope, replay protection. The agent only
*proposes* payments. A deterministic policy engine approves or blocks
each proposal **before any signature exists**, and every approved
payment settles on Stellar with the SHA-256 hash of its policy-decision
receipt anchored as the transaction memo (`MemoHash`).

Anyone can later recompute the receipt and verify, from the chain alone,
that the payment was inside the human's policy at the moment it settled.

## Why this exists

Agent payments are arriving faster than agent payment *controls*. Giving
an LLM a funded wallet means a prompt injection, a hallucinated invoice,
or a runaway loop can drain it in one transaction. OrbitGate's answer is
boring on purpose: the model never touches authorization. Policy is
code, decisions are deterministic, and the audit trail is on-chain.

## How it works

```
agent ──proposes──▶ PolicyEngine ──approved──▶ Stellar payment
                         │                        memo = SHA256(receipt)
                         └──blocked──▶ reason returned, nothing signed
```

A receipt binds together: destination, amount, purpose, task id,
idempotency key, the **policy fingerprint** (hash of the exact policy),
decision time, and spend-so-far counters. Change any rule and the
fingerprint changes; old receipts still prove which policy approved them.

Guardrails enforced before signing:

| Rule | Effect |
|---|---|
| Payee allowlist | unknown accounts can never be paid |
| Per-transaction cap | one bad proposal can't drain the wallet |
| Daily cap | bounds worst-case loss per day |
| Task envelope | each task gets a budget; when it's gone, it stops |
| Idempotency keys | replays / double-submits are blocked |
| Purpose required | every payment carries a human-readable reason |
| Cooldown (optional) | rate-limits payment frequency |

## Live proof (Stellar testnet)

`examples/demo_testnet.py` runs a research agent that must pay a data
vendor. Of 7 proposals, 3 settle on-chain and 4 are blocked before
signing (over-cap, non-allowlisted payee, replay, exhausted envelope).
The settled transaction hashes and on-chain memo verification are in
[`demo_result.json`](demo_result.json) and printed by the demo.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install stellar-sdk pytest
.venv/bin/python -m pytest tests/ -q          # 8 policy tests
.venv/bin/python examples/demo_testnet.py     # testnet, Friendbot-funded
```

No mainnet funds, no API keys. The demo creates fresh testnet accounts,
funds them via Friendbot, and writes `demo_result.json` (public keys and
transaction hashes only — secrets are never written to disk).

## Use it in your agent

```python
from orbitgate import Policy, PolicyEngine, Proposal

policy = Policy(
    allowlist={"G…VENDOR": "data vendor"},
    per_tx_cap_xlm="5",
    daily_cap_xlm="20",
    task_envelope_xlm="12",
)
engine = PolicyEngine(policy)

decision = engine.evaluate(Proposal(
    destination="G…VENDOR", amount_xlm="2.5",
    purpose="pay for market-data batch #41",
    task_id="research-2026-12-20", idempotency_key="pay-001",
))
if decision.approved:
    # settle with orbitgate.stellar_client.StellarExecutor.pay_with_receipt(...)
    print("receipt", decision.receipt_hex)
else:
    print("blocked:", decision.reasons)
```

## Design notes & limits

- The policy engine is pure and deterministic — same inputs, same
  receipt — so it is trivially testable and auditable.
- The spend ledger in this version is in-memory; production use should
  persist it (the on-chain memo receipts let you rebuild it).
- XLM native payments on testnet today; the same receipt pattern works
  for issued assets (e.g. USDC) and Soroban contract calls.
- This is a guardrail, not custody: whoever holds the signing key must
  route signing through the engine (or a signer that checks receipts).

## License

MIT
