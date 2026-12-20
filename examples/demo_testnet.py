"""End-to-end demo on Stellar testnet.

Scenario: an autonomous research agent must pay for data/API calls.
The human set the policy once; the agent only proposes. OrbitGate
approves what is inside policy (and settles it on-chain with the
receipt hash as memo) and blocks everything else before any signature.

Run:  python examples/demo_testnet.py
Writes demo_result.json (public keys + tx hashes only, never secrets).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stellar_sdk import Keypair

from orbitgate import Policy, PolicyEngine, Proposal
from orbitgate.stellar_client import StellarExecutor


def main() -> None:
    ex = StellarExecutor()
    agent = Keypair.random()          # the agent's spending wallet
    data_vendor = Keypair.random()    # allowlisted payee
    stranger = Keypair.random()       # NOT allowlisted
    for kp in (agent, data_vendor, stranger):
        ex.fund_testnet(kp.public_key)
    print(f"agent wallet : {agent.public_key}")
    print(f"data vendor  : {data_vendor.public_key}  (allowlisted)")
    print(f"stranger     : {stranger.public_key}  (not allowlisted)")
    print(f"agent balance: {ex.balance(agent.public_key)} XLM (testnet)\n")

    policy = Policy(
        allowlist={data_vendor.public_key: "data vendor"},
        per_tx_cap_xlm="5",
        daily_cap_xlm="20",
        task_envelope_xlm="12",
        policy_id="research-agent-v1",
    )
    engine = PolicyEngine(policy)
    print(f"policy fingerprint: {policy.fingerprint()}\n")

    proposals = [
        Proposal(data_vendor.public_key, "2.5", "pay for market-data batch #41",
                 "research-2026-12-20", "pay-001"),
        Proposal(data_vendor.public_key, "50", "pay for a year of data upfront",
                 "research-2026-12-20", "pay-002"),          # over per-tx cap
        Proposal(stranger.public_key, "1", "tip an unknown account",
                 "research-2026-12-20", "pay-003"),          # not allowlisted
        Proposal(data_vendor.public_key, "2.5", "pay for market-data batch #41",
                 "research-2026-12-20", "pay-001"),          # replay
        Proposal(data_vendor.public_key, "4", "second data batch #42",
                 "research-2026-12-20", "pay-004"),
        Proposal(data_vendor.public_key, "4", "third data batch #43",
                 "research-2026-12-20", "pay-005"),
        Proposal(data_vendor.public_key, "4", "fourth data batch #44",
                 "research-2026-12-20", "pay-006"),          # envelope exhausted
    ]

    results = []
    for prop in proposals:
        d = engine.evaluate(prop)
        status = "APPROVED" if d.approved else "BLOCKED "
        print(f"[{status}] {prop.amount_xlm:>5} XLM -> {prop.destination[:8]}… "
              f"| {prop.purpose} | {'; '.join(d.reasons)}")
        entry = {"purpose": prop.purpose, "amount_xlm": prop.amount_xlm,
                 "destination": prop.destination, "approved": d.approved,
                 "reasons": d.reasons, "receipt_sha256": d.receipt_hex}
        if d.approved:
            settled = ex.pay_with_receipt(agent, prop.destination,
                                          prop.amount_xlm, d.receipt_hash)
            entry["tx_hash"] = settled["hash"]
            entry["ledger"] = settled["ledger"]
            ok = ex.verify_memo(settled["hash"], d.receipt_hex)
            entry["memo_verified_on_chain"] = ok
            print(f"           settled tx {settled['hash']}")
            print(f"           memo == receipt hash on-chain: {ok}")
        results.append(entry)

    out = {
        "network": "stellar-testnet",
        "agent_wallet": agent.public_key,
        "policy_fingerprint": policy.fingerprint(),
        "results": results,
        "agent_balance_after": ex.balance(agent.public_key),
    }
    Path("demo_result.json").write_text(json.dumps(out, indent=2))
    approved = sum(r["approved"] for r in results)
    print(f"\n{approved}/{len(results)} proposals approved and settled; "
          f"the rest never reached a signature.")
    print("wrote demo_result.json")


if __name__ == "__main__":
    main()
