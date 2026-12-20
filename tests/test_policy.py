import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from orbitgate import Policy, PolicyEngine, Proposal

VENDOR = "G" + "A" * 55
STRANGER = "G" + "B" * 55


def engine(**kw):
    policy = Policy(allowlist={VENDOR: "vendor"}, per_tx_cap_xlm="5",
                    daily_cap_xlm="20", task_envelope_xlm="12", **kw)
    return PolicyEngine(policy)


def prop(dest=VENDOR, amount="2", key="k1", task="t1", purpose="data"):
    return Proposal(dest, amount, purpose, task, key)


def test_approved_within_policy():
    d = engine().evaluate(prop(), now=1_700_000_000)
    assert d.approved and len(d.receipt_hex) == 64


def test_allowlist_blocks_stranger():
    d = engine().evaluate(prop(dest=STRANGER), now=1_700_000_000)
    assert not d.approved and "allowlist" in d.reasons[0]


def test_per_tx_cap():
    d = engine().evaluate(prop(amount="5.01"), now=1_700_000_000)
    assert not d.approved


def test_task_envelope_exhaustion():
    e = engine()
    for i in range(3):
        assert e.evaluate(prop(amount="4", key=f"k{i}"), now=1_700_000_000).approved
    assert not e.evaluate(prop(amount="0.1", key="k9"), now=1_700_000_000).approved


def test_daily_cap_across_tasks():
    e = engine()
    assert e.evaluate(prop(amount="5", key="a", task="t1"), now=1_700_000_000).approved
    assert e.evaluate(prop(amount="5", key="b", task="t2"), now=1_700_000_000).approved
    assert e.evaluate(prop(amount="5", key="c", task="t3"), now=1_700_000_000).approved
    assert e.evaluate(prop(amount="5", key="d", task="t4"), now=1_700_000_000).approved
    assert not e.evaluate(prop(amount="0.1", key="e", task="t5"), now=1_700_000_000).approved


def test_replay_blocked():
    e = engine()
    assert e.evaluate(prop(), now=1_700_000_000).approved
    d = e.evaluate(prop(), now=1_700_000_100)
    assert not d.approved and any("duplicate" in r for r in d.reasons)


def test_purpose_required_and_positive_amount():
    e = engine()
    assert not e.evaluate(prop(purpose=" ", key="x"), now=1_700_000_000).approved
    assert not e.evaluate(prop(amount="0", key="y"), now=1_700_000_000).approved
    assert not e.evaluate(prop(amount="-3", key="z"), now=1_700_000_000).approved


def test_receipt_is_deterministic_and_policy_bound():
    d1 = engine().evaluate(prop(), now=1_700_000_000)
    d2 = engine().evaluate(prop(), now=1_700_000_000)
    assert d1.receipt_hex == d2.receipt_hex
    other = PolicyEngine(Policy(allowlist={VENDOR: "v"}, per_tx_cap_xlm="9"))
    assert other.evaluate(prop(), now=1_700_000_000).receipt_hex != d1.receipt_hex
