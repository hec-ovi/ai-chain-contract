"""
Solidity compiler wrapper using py-solc-x.
Handles version detection, compilation, and structured error reporting.
"""
import asyncio
import json
import re
from functools import partial
from typing import Optional

import solcx


def _detect_solc_version(source_code: str) -> str:
    """Parse pragma and return the best available solc version."""
    match = re.search(r"pragma solidity\s+[\^>=<~]*(\d+\.\d+\.\d+)", source_code)
    if match:
        return match.group(1)
    return "0.8.24"


def _detect_contract_name(source_code: str) -> str:
    """Extract main contract name from source."""
    # Prefer the last non-abstract, non-interface contract
    matches = re.findall(
        r"^(?:contract)\s+(\w+)", source_code, re.MULTILINE
    )
    return matches[-1] if matches else "Contract"


def compile_solidity(source_code: str, contract_name: Optional[str] = None) -> dict:
    """
    Compile Solidity source and return ABI + bytecode.

    Returns:
        {
          "valid": bool,
          "errors": list[str],
          "warnings": list[str],
          "abi": list,
          "bytecode": str,
          "contract_name": str,
        }
    """
    version = _detect_solc_version(source_code)
    if not contract_name:
        contract_name = _detect_contract_name(source_code)

    # Install if not cached (no-op if already installed)
    try:
        solcx.install_solc(version, show_progress=False)
        solcx.set_solc_version(version)
    except Exception:
        # Fall back to 0.8.24
        version = "0.8.24"
        solcx.set_solc_version(version)

    file_name = f"{contract_name}.sol"
    compiler_input = {
        "language": "Solidity",
        "sources": {file_name: {"content": source_code}},
        "settings": {
            "optimizer": {"enabled": True, "runs": 200},
            "outputSelection": {
                "*": {
                    "*": [
                        "abi",
                        "evm.bytecode.object",
                        "evm.deployedBytecode.object",
                    ]
                }
            },
        },
    }

    try:
        output = solcx.compile_standard(compiler_input)
    except solcx.exceptions.SolcError as exc:
        return {
            "valid": False,
            "errors": [str(exc)],
            "warnings": [],
            "abi": [],
            "bytecode": "",
            "contract_name": contract_name,
        }

    errors, warnings = [], []
    for item in output.get("errors", []):
        if item["severity"] == "error":
            errors.append(item.get("formattedMessage", item.get("message", str(item))))
        else:
            warnings.append(item.get("formattedMessage", item.get("message", str(item))))

    if errors:
        return {
            "valid": False,
            "errors": errors,
            "warnings": warnings,
            "abi": [],
            "bytecode": "",
            "contract_name": contract_name,
        }

    # Extract first matching contract name
    contracts_section = output.get("contracts", {}).get(file_name, {})
    if contract_name not in contracts_section:
        # Try any available contract name
        if contracts_section:
            contract_name = list(contracts_section.keys())[-1]
        else:
            return {
                "valid": False,
                "errors": ["No contracts found in compiled output"],
                "warnings": warnings,
                "abi": [],
                "bytecode": "",
                "contract_name": contract_name,
            }

    data = contracts_section[contract_name]
    abi = data.get("abi", [])
    bytecode = data.get("evm", {}).get("bytecode", {}).get("object", "")

    return {
        "valid": True,
        "errors": [],
        "warnings": warnings,
        "abi": abi,
        "bytecode": bytecode,
        "contract_name": contract_name,
    }


async def compile_solidity_async(
    source_code: str, contract_name: Optional[str] = None
) -> dict:
    """Non-blocking wrapper for compile_solidity."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None, partial(compile_solidity, source_code, contract_name)
    )
