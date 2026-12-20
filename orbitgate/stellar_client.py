import base64
"""Stellar testnet execution: approved decisions settle with a memo-hash receipt."""
from __future__ import annotations

import requests
from stellar_sdk import Asset, Keypair, HashMemo, Network, Server, TransactionBuilder

HORIZON_TESTNET = "https://horizon-testnet.stellar.org"
FRIENDBOT = "https://friendbot.stellar.org"


class StellarExecutor:
    def __init__(self, horizon_url: str = HORIZON_TESTNET):
        self.server = Server(horizon_url)

    def fund_testnet(self, public_key: str) -> dict:
        r = requests.get(FRIENDBOT, params={"addr": public_key}, timeout=60)
        r.raise_for_status()
        return r.json()

    def balance(self, public_key: str) -> str:
        acct = self.server.accounts().account_id(public_key).call()
        for b in acct["balances"]:
            if b["asset_type"] == "native":
                return b["balance"]
        return "0"

    def pay_with_receipt(self, source: Keypair, destination: str,
                         amount_xlm: str, receipt_hash: bytes) -> dict:
        """Settle an approved payment; the memo anchors the policy receipt."""
        account = self.server.load_account(source.public_key)
        tx = (
            TransactionBuilder(account, Network.TESTNET_NETWORK_PASSPHRASE, base_fee=100)
            .append_payment_op(destination, Asset.native(), amount_xlm)
            .add_memo(HashMemo(receipt_hash))
            .set_timeout(60)
            .build()
        )
        tx.sign(source)
        # Direct POST with a hard timeout (SDK submit long-polls on some proxies).
        last_err = None
        for _ in range(3):
            try:
                r = requests.post(
                    f"{HORIZON_TESTNET}/transactions",
                    data={"tx": tx.to_xdr()}, timeout=30)
                if r.status_code == 200:
                    resp = r.json()
                    return {"hash": resp["hash"], "ledger": resp["ledger"],
                            "successful": resp["successful"]}
                last_err = f"HTTP {r.status_code}: {r.text[:300]}"
            except requests.RequestException as e:  # may still have landed
                last_err = str(e)
                try:
                    got = self.server.transactions().transaction(tx.hash_hex()).call()
                    return {"hash": got["hash"], "ledger": got["ledger"],
                            "successful": got["successful"]}
                except Exception:
                    pass
        raise RuntimeError(f"submit failed: {last_err}")

    def verify_memo(self, tx_hash: str, expected_receipt_hex: str) -> bool:
        """Re-read the settled transaction and check its memo anchors the receipt."""
        tx = self.server.transactions().transaction(tx_hash).call()
        memo = tx.get("memo") or ""
        try:  # Horizon returns hash memos base64-encoded
            memo_hex = base64.b64decode(memo).hex()
        except Exception:
            memo_hex = memo.lower()
        return (
            tx.get("memo_type") == "hash"
            and memo_hex == expected_receipt_hex.lower()
            and tx.get("successful") is True
        )
