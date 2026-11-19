"""Web3 bridge to the Solidity contracts in /blockchain (Ethereum testnet).

Reads ABIs + addresses written by ``blockchain/scripts/deploy.js`` from
``app/blockchain_artifacts``. If the chain is not configured the functions
raise ``BlockchainNotConfigured`` and callers fall back to the off-chain
ledger (status recorded as pending) so the app keeps working.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

# Ensure .env is loaded even when this module is imported before app.core.config,
# and regardless of the working directory the process was started from.
load_dotenv(Path(__file__).resolve().parents[2] / ".env")
load_dotenv()

ARTIFACTS = Path(__file__).resolve().parent.parent / "blockchain_artifacts"
DECIMALS = 10**18


class BlockchainNotConfigured(Exception):
    pass


@lru_cache(maxsize=1)
def _ctx():
    rpc = os.getenv("BLOCKCHAIN_RPC_URL", "").strip()
    key = os.getenv("BLOCKCHAIN_PRIVATE_KEY", "").strip()
    addr_file = ARTIFACTS / "addresses.json"
    if not (rpc and key and addr_file.exists()):
        raise BlockchainNotConfigured(
            "Set BLOCKCHAIN_RPC_URL and BLOCKCHAIN_PRIVATE_KEY and deploy the contracts "
            "(see blockchain/README.md)."
        )
    from web3 import Web3

    w3 = Web3(Web3.HTTPProvider(rpc))
    acct = w3.eth.account.from_key(key)
    addrs = json.loads(addr_file.read_text())

    def load(name, addr):
        abi = json.loads((ARTIFACTS / f"{name}.abi.json").read_text())
        return w3.eth.contract(address=Web3.to_checksum_address(addr), abi=abi)

    return {
        "w3": w3,
        "acct": acct,
        "network": os.getenv("BLOCKCHAIN_NETWORK", "localhost"),
        "token": load("CarbonCreditToken", addrs["token"]),
        "cert": load("ExcellenceCertificate", addrs["certificate"]),
        "mgr": load("CarbonCreditManager", addrs["manager"]),
        "addresses": addrs,
    }


def network_name() -> str:
    return os.getenv("BLOCKCHAIN_NETWORK", "localhost")


def contract_addresses() -> dict:
    try:
        return _ctx()["addresses"]
    except BlockchainNotConfigured:
        return {}


def is_configured() -> bool:
    try:
        _ctx()
        return True
    except BlockchainNotConfigured:
        return False


def _send(fn, sender: str | None = None, value: int = 0) -> str:
    """Sign and broadcast a transaction.

    The issuer wallet (BLOCKCHAIN_PRIVATE_KEY) signs privileged calls such as
    mint/burn. For user-initiated operations (listing, buying, transfer,
    retirement) the prototype resolves a per-user key from the dev keyring so
    ``msg.sender`` is genuinely the user's wallet and the contract's own checks
    (ownership, self-purchase, balances) apply for real.
    """
    c = _ctx()
    w3 = c["w3"]
    acct = _signer_for(sender, c)
    tx = fn.build_transaction(
        {
            "from": acct.address,
            "nonce": w3.eth.get_transaction_count(acct.address, "pending"),
            "chainId": w3.eth.chain_id,
            "value": value,
        }
    )
    signed = acct.sign_transaction(tx)
    raw = getattr(signed, "raw_transaction", None) or signed.rawTransaction
    last_exc: Exception | None = None
    for _ in range(3):
        try:
            h = w3.eth.send_raw_transaction(raw)
            receipt = w3.eth.wait_for_transaction_receipt(h, timeout=120)
            if receipt.status != 1:
                raise RuntimeError(f"Transaction {h.hex()} reverted on-chain")
            return h.hex()
        except Exception as exc:  # noqa: BLE001 - retry a nonce collision once
            last_exc = exc
            if "nonce" not in str(exc).lower():
                raise
            tx = fn.build_transaction(
                {
                    "from": acct.address,
                    "nonce": w3.eth.get_transaction_count(acct.address, "pending"),
                    "chainId": w3.eth.chain_id,
                    "value": value,
                }
            )
            signed = acct.sign_transaction(tx)
            raw = getattr(signed, "raw_transaction", None) or signed.rawTransaction
    raise last_exc  # type: ignore[misc]


def _signer_for(sender: str | None, ctx: dict):
    """Return the account that should sign a call.

    A user's own key is only known on the local/dev chain (the well-known
    Hardhat accounts are loaded from BLOCKCHAIN_DEV_KEYS). On a real testnet the
    user would sign client-side; the backend then falls back to the issuer key.
    """
    if not sender:
        return ctx["acct"]
    wanted = sender.lower()
    for key in _dev_keys():
        acct = ctx["w3"].eth.account.from_key(key)
        if acct.address.lower() == wanted:
            return acct
    return ctx["acct"]


@lru_cache(maxsize=1)
def _dev_keys() -> tuple[str, ...]:
    raw = os.getenv("BLOCKCHAIN_DEV_KEYS", "").strip()
    if not raw:
        return ()
    return tuple(k.strip() for k in raw.split(",") if k.strip())


def _addr(a: str) -> str:
    from web3 import Web3

    return Web3.to_checksum_address(a)


def balance_of(address: str) -> float:
    return _ctx()["token"].functions.balanceOf(_addr(address)).call() / DECIMALS


def reward_excellent(address: str, amount: float, cert_uri: str) -> str:
    return _send(_ctx()["mgr"].functions.rewardExcellent(_addr(address), int(amount * DECIMALS), cert_uri))


def start_grace(address: str, days: int, penalty: float) -> str:
    return _send(_ctx()["mgr"].functions.startGrace(_addr(address), days, int(penalty * DECIMALS)))


def resolve_grace(address: str, improved: bool) -> str:
    return _send(_ctx()["mgr"].functions.resolveGrace(_addr(address), improved))


def penalize_critical(address: str, amount: float) -> str:
    return _send(_ctx()["mgr"].functions.penalizeCritical(_addr(address), int(amount * DECIMALS)))


def mint_credits(address: str, amount: float, record_ref: str) -> str:
    """Controlled issuance for an eligible verified record."""
    return _send(_ctx()["mgr"].functions.mintCredits(_addr(address), int(amount * DECIMALS), record_ref))


def retire_credits(address: str, amount: float, reason: str = "") -> str:
    """Permanently retire (offset) credits on-chain for a holder.

    Uses the manager's owner-only ``retireFor`` because the backend issuer
    wallet signs transactions in this prototype (the holder's balance is still
    the one burned).
    """
    return _send(_ctx()["mgr"].functions.retireFor(_addr(address), int(amount * DECIMALS), reason))


def retired_total(address: str) -> float:
    return _ctx()["mgr"].functions.retiredCredits(_addr(address)).call() / DECIMALS


def transfer_credits(from_address: str, to_address: str, amount: float) -> str:
    """Peer-to-peer transfer between two holders.

    Uses the manager's owner-only ``transferFor`` because the backend issuer
    wallet signs in this prototype; the *from* holder's balance is still the one
    debited.
    """
    return _send(
        _ctx()["mgr"].functions.transferFor(_addr(from_address), _addr(to_address), int(amount * DECIMALS))
    )


def create_listing(address: str, amount: float, price_per_credit_wei: int) -> str:
    """Seller lists credits. Requires the seller to have approved the manager.

    On a local/dev chain the backend wallet acts on the user's behalf when the
    user has no signing key configured, so the demo remains runnable.
    """
    return _send(
        _ctx()["mgr"].functions.createListing(int(amount * DECIMALS), price_per_credit_wei),
        sender=address,
    )


def cancel_listing(address: str, listing_id: int) -> str:
    return _send(_ctx()["mgr"].functions.cancelListing(listing_id), sender=address)


def buy_credits(buyer_address: str, listing_id: int, value_wei: int) -> str:
    return _send(
        _ctx()["mgr"].functions.buyCredits(listing_id),
        sender=buyer_address,
        value=value_wei,
    )


def approve_manager(owner_address: str, amount: float) -> str:
    """ERC-20 approval so the manager can move the seller's credits."""
    return _send(
        _ctx()["token"].functions.approve(_addr(_ctx()["addresses"]["manager"]), int(amount * DECIMALS)),
        sender=owner_address,
    )


def tx_status(tx_hash: str) -> dict:
    """Real confirmation state from the chain, never assumed."""
    try:
        c = _ctx()
        receipt = c["w3"].eth.get_transaction_receipt(tx_hash)
        if receipt is None:
            return {"status": "pending", "tx_hash": tx_hash}
        return {
            "status": "confirmed" if receipt.status == 1 else "failed",
            "tx_hash": tx_hash,
            "block": receipt.blockNumber,
            "network": network_name(),
        }
    except BlockchainNotConfigured:
        return {"status": "not_configured", "tx_hash": tx_hash}
    except Exception as exc:  # noqa: BLE001 - a missing tx is simply pending/unknown
        return {"status": "unknown", "tx_hash": tx_hash, "detail": str(exc)}