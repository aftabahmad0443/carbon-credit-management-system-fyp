"""Blockchain connectivity + safety probe (READ-ONLY).

Verifies:
  * whether a node is actually reachable at BLOCKCHAIN_RPC_URL
  * the chain id (must be a local/dev chain, never mainnet)
  * that the deployed contract addresses actually have code
  * that balance reads work

Sends NO transactions. Usage (from backend/):
    python scripts/blockchain_check.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.services import blockchain_service as chain  # noqa: E402

#: Mainnets / funded networks the probe must never touch.
FORBIDDEN_CHAIN_IDS = {
    1: "Ethereum mainnet",
    56: "BNB Smart Chain",
    137: "Polygon",
    10: "Optimism",
    42161: "Arbitrum One",
    8453: "Base",
    43114: "Avalanche C-Chain",
}
ALLOWED_CHAIN_IDS = {31337: "Hardhat/local", 1337: "Local dev", 11155111: "Sepolia testnet", 5: "Goerli (deprecated)"}


def main() -> int:
    print("Blockchain connectivity check (read-only, no transactions)\n")

    rpc = os.getenv("BLOCKCHAIN_RPC_URL", "")
    print(f"  RPC url:      {rpc or '(unset)'}")
    print(f"  network name: {chain.network_name()}")
    print(f"  peers/addresses file: {'present' if chain.contract_addresses() else 'MISSING'}")

    if not chain.is_configured():
        print("\nRESULT: NOT CONFIGURED. Set BLOCKCHAIN_RPC_URL, BLOCKCHAIN_PRIVATE_KEY and deploy")
        print("        the contracts (blockchain/scripts/deploy.js) to enable on-chain features.")
        print("        The app correctly falls back to the off-chain ledger.")
        return 2

    try:
        ctx = chain._ctx()
    except chain.BlockchainNotConfigured as exc:
        print(f"\nRESULT: NOT CONFIGURED ({exc})")
        return 2

    w3 = ctx["w3"]
    try:
        connected = w3.is_connected()
    except Exception as exc:  # noqa: BLE001 - node is simply not running
        print(f"\nRESULT: UNREACHABLE. No node at {rpc}: {type(exc).__name__}: {exc}")
        print("        Start one with:  cd blockchain; npx hardhat node")
        return 2

    if not connected:
        print(f"\nRESULT: UNREACHABLE. w3.is_connected() is False for {rpc}")
        print("        Start one with:  cd blockchain; npx hardhat node")
        return 2

    chain_id = w3.eth.chain_id
    print(f"  chain id:     {chain_id}")
    if chain_id in FORBIDDEN_CHAIN_IDS:
        print(f"\nREFUSED: connected to {FORBIDDEN_CHAIN_IDS[chain_id]}. This probe never operates on a live network.")
        return 1
    label = ALLOWED_CHAIN_IDS.get(chain_id, "unknown/dev")
    print(f"  chain class:  {label}")

    ok = True
    for name, addr in chain.contract_addresses().items():
        if name in ("network", "chainId", "deployedAt"):
            continue
        code = w3.eth.get_code(w3.to_checksum_address(addr))
        deployed = len(code) > 0
        ok = ok and deployed
        print(f"  contract {name:<12} {addr}  code={'yes' if deployed else 'NO (not deployed on this chain)'}")

    issuer = ctx["acct"].address
    print(f"  issuer wallet: {issuer}")
    try:
        bal = w3.eth.get_balance(issuer)
        print(f"  issuer balance: {w3.from_wei(bal, 'ether')} ETH (local dev funds only)")
    except Exception as exc:  # noqa: BLE001
        print(f"  issuer balance: unavailable ({exc})")

    print("\nRESULT:", "OK - a local/dev chain is reachable and the contracts are deployed." if ok
          else "DEGRADED - chain reachable but some contracts are not deployed.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
