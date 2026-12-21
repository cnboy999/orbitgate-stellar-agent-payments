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

```mermaid
flowchart LR
    A["AI agent<br/>proposes only"] --> P{"PolicyEngine<br/>deterministic, pre-signature"}
    P -- "approved" --> S["Stellar payment<br/>memo = SHA-256(receipt)"]
    P -- "blocked + reason" --> X["Nothing signed<br/>nothing moves"]
    S --> V["Anyone recomputes<br/>the receipt from chain"]
```

**30-second judge path:** [watch the 112-second demo](orbitgate-demo.mp4) →
read the proof table below → open [`demo_result.json`](demo_result.json) →
run the 8 policy tests. No mainnet funds, no API keys, testnet only.

## Why this exists

Agent payments are arriving faster than agent payment *controls*. Giving
an LLM a funded wallet means a prompt injection, a hallucinated invoice,
or a runaway loop can drain it in one transaction. OrbitGate's answer is
boring on purpose: the model never touches authorization. Policy is
code, decisions are deterministic, and the audit trail is on-chain.

## How it works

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
vendor under a 5 XLM per-transaction cap, 20 XLM daily cap and a 12 XLM
task envelope. Of 7 proposals, **3 settle on-chain and 4 are blocked
before signing**:

| # | Proposal | Amount | Decision |
|---|---|---|---|
| 1 | market-data batch #41 | 2.5 XLM | ✅ settled, ledger 6344398 |
| 2 | a year of data upfront | 50 XLM | ⛔ per-tx cap + daily cap + envelope |
| 3 | tip an unknown account | 1 XLM | ⛔ destination not in allowlist |
| 4 | batch #41 again (same key) | 2.5 XLM | ⛔ replay blocked |
| 5 | market-data batch #42 | 4 XLM | ✅ settled, ledger 6344399 |
| 6 | market-data batch #43 | 4 XLM | ✅ settled, ledger 6344400 |
| 7 | market-data batch #44 | 4 XLM | ⛔ task envelope exhausted |

Settled transactions (memo == receipt SHA-256, verified on Horizon):

- `b1027f858a0943e3890cb980c73e926b1ccd3c79b99840a0e72a358f3e283c95`
- `eedf7abbbda645f1322e556b2408662be873394f46ea870f435cb1ddabdcd3a9`
- `c459574c401636a9afd0b4decc5023c3bf5725443df50dfd8edc6d633afb53e1`

Full receipts, reasons and on-chain memo verification are in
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
