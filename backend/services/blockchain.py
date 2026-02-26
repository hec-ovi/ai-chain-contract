"""
Blockchain deployment service.
Supports local Anvil testnet and public networks (Sepolia, etc.).
"""
import subprocess
import time
from typing import Optional

from eth_account import Account
from web3 import Web3

from config import settings

# Anvil's deterministic test private key (account #0) — public knowledge, local only
ANVIL_TEST_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
ANVIL_PORT = 8545

_anvil_process: Optional[subprocess.Popen] = None


def _start_anvil() -> str:
    """Start a local Anvil node. Returns RPC URL."""
    global _anvil_process
    rpc_url = f"http://127.0.0.1:{ANVIL_PORT}"

    # Already running?
    if _anvil_process and _anvil_process.poll() is None:
        return rpc_url

    try:
        _anvil_process = subprocess.Popen(
            [
                "anvil",
                "--host", "127.0.0.1",
                "--port", str(ANVIL_PORT),
                "--chain-id", "31337",
                "--block-time", "1",
                "--accounts", "10",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        raise RuntimeError(
            "anvil not found. Foundry should be installed in this container. "
            "If running locally, install at https://getfoundry.sh"
        )

    # Wait up to 10 s for Anvil to accept connections
    for _ in range(20):
        time.sleep(0.5)
        try:
            w3 = Web3(Web3.HTTPProvider(rpc_url))
            if w3.is_connected():
                return rpc_url
        except Exception:
            pass

    raise RuntimeError("Anvil failed to start within 10 seconds")


def _get_rpc_url(network: str) -> str:
    if network == "local":
        return _start_anvil()
    if network == "sepolia":
        if not settings.SEPOLIA_RPC_URL:
            raise ValueError("SEPOLIA_RPC_URL is not configured. Add it to .env")
        return settings.SEPOLIA_RPC_URL
    # Treat as raw RPC URL
    return network


def deploy_contract(
    abi: list,
    bytecode: str,
    constructor_args: list,
    network: str = "local",
    private_key: Optional[str] = None,
) -> dict:
    """
    Sign and deploy a compiled contract.

    Args:
        abi: Contract ABI
        bytecode: Hex bytecode string
        constructor_args: List of constructor arguments
        network: "local" (Anvil), "sepolia", or raw RPC URL
        private_key: Hex private key (uses configured key if None)

    Returns:
        {contract_address, tx_hash, block_number, gas_used, deployer, network}
    """
    rpc_url = _get_rpc_url(network)
    w3 = Web3(Web3.HTTPProvider(rpc_url))

    if not w3.is_connected():
        raise RuntimeError(f"Cannot connect to RPC: {rpc_url}")

    # Resolve private key
    if not private_key:
        private_key = (
            ANVIL_TEST_KEY if network == "local" else settings.DEPLOYER_PRIVATE_KEY
        )
    if not private_key:
        raise ValueError(
            "No private key available. Set DEPLOYER_PRIVATE_KEY in .env or pass it in the request."
        )

    account = Account.from_key(private_key)
    contract = w3.eth.contract(abi=abi, bytecode=bytecode)

    nonce = w3.eth.get_transaction_count(account.address)
    chain_id = w3.eth.chain_id

    tx = contract.constructor(*constructor_args).build_transaction(
        {
            "from": account.address,
            "nonce": nonce,
            "gasPrice": w3.eth.gas_price,
            "chainId": chain_id,
        }
    )

    # Estimate gas with fallback
    try:
        tx["gas"] = w3.eth.estimate_gas(tx)
    except Exception:
        tx["gas"] = 3_000_000

    signed = w3.eth.account.sign_transaction(tx, account.key)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)

    if receipt["status"] == 0:
        raise RuntimeError(
            f"Deployment transaction reverted. TX: {tx_hash.hex()}"
        )

    return {
        "contract_address": receipt["contractAddress"],
        "tx_hash": tx_hash.hex(),
        "block_number": receipt["blockNumber"],
        "gas_used": receipt["gasUsed"],
        "deployer": account.address,
        "network": network,
        "chain_id": chain_id,
        "rpc_url": rpc_url,
    }


def build_deploy_transaction(
    abi: list,
    bytecode: str,
    constructor_args: list,
    from_address: str,
    network: str = "sepolia",
) -> dict:
    """
    Build an unsigned deployment transaction for browser wallet signing.
    Returns the raw transaction dict for MetaMask / ethers.js.
    """
    rpc_url = _get_rpc_url(network)
    w3 = Web3(Web3.HTTPProvider(rpc_url))

    if not w3.is_connected():
        raise RuntimeError(f"Cannot connect to RPC: {rpc_url}")

    contract = w3.eth.contract(abi=abi, bytecode=bytecode)
    nonce = w3.eth.get_transaction_count(from_address)
    chain_id = w3.eth.chain_id

    tx = contract.constructor(*constructor_args).build_transaction(
        {
            "from": from_address,
            "nonce": nonce,
            "gasPrice": w3.eth.gas_price,
            "chainId": chain_id,
        }
    )

    try:
        tx["gas"] = w3.eth.estimate_gas(tx)
    except Exception:
        tx["gas"] = 3_000_000

    # Convert to hex-serialisable dict for JSON response
    return {
        "from": tx["from"],
        "to": tx.get("to"),
        "data": tx["data"],
        "gas": hex(tx["gas"]),
        "gasPrice": hex(tx["gasPrice"]),
        "nonce": hex(tx["nonce"]),
        "chainId": hex(chain_id),
        "value": "0x0",
    }
