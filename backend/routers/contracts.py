"""
Smart contract API routes.

Includes:
- generation pipeline stream
- compiler/deployer endpoints
- persistent contract registry CRUD
"""
import asyncio
import json
import logging
from functools import partial
from typing import Any, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agents.pipeline import run_pipeline
from config import settings
from services.blockchain import build_deploy_transaction, deploy_contract
from services.compiler import compile_solidity
from services.contracts_store import (
    create_contract_entry,
    delete_contract_entry,
    finalize_contract_pipeline_failed,
    finalize_contract_pipeline_success,
    get_contract_entry,
    list_contract_entries,
    mark_contract_deployed,
    mark_contract_deploy_failed,
    mark_contract_error,
    update_contract_after_generator,
    update_contract_after_validator,
)

router = APIRouter()
logger = logging.getLogger("ai-chain-contract.api")


def _derive_name_from_prompt(prompt: str) -> str:
    words = [w for w in prompt.strip().split() if w]
    if not words:
        return "Untitled Contract"
    return " ".join(words[:6]).strip().capitalize()


# ── Request / Response schemas ────────────────────────────────────────────────


class GenerateRequest(BaseModel):
    prompt: str = Field(
        ...,
        description="Natural language description of the smart contract to generate.",
        examples=["Create an escrow contract for a 1v1 Tic-Tac-Toe game where players pay an entry fee and the winner takes the pool."],
    )
    name: Optional[str] = Field(
        None,
        description="Human-friendly contract entry name for persistence.",
    )
    max_iterations: int = Field(
        5,
        ge=1,
        le=10,
        description="Maximum pipeline retries before failing.",
    )


class ContractCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    prompt: str = Field("", description="Optional initial prompt")
    max_iterations: int = Field(5, ge=1, le=10)


class CompileRequest(BaseModel):
    source_code: str = Field(..., description="Solidity source code to compile.")
    contract_name: Optional[str] = Field(
        None, description="Main contract name. Auto-detected from source if omitted."
    )


class DeployRequest(BaseModel):
    abi: List = Field(..., description="Contract ABI (from /compile or SSE result).")
    bytecode: str = Field(..., description="Hex-encoded bytecode.")
    constructor_args: List = Field(
        [], description="Constructor arguments as a JSON array."
    )
    network: str = Field(
        "local",
        description="Deployment target: 'local' (Anvil), 'sepolia', or any RPC URL.",
    )
    private_key: Optional[str] = Field(
        None,
        description="Deployer private key. Uses DEPLOYER_PRIVATE_KEY from env if omitted.",
    )
    contract_id: Optional[str] = Field(
        None, description="Optional persisted contract entry ID to update on success/failure."
    )


class MarkDeployedRequest(BaseModel):
    contract_address: str = Field(..., description="Deployed contract address.")
    network: str = Field(..., description="Deployment network.")
    tx_hash: Optional[str] = Field(None, description="Optional transaction hash.")
    deployer_address: Optional[str] = Field(None, description="Optional deployer wallet.")
    deploy_method: str = Field("metamask", description="e.g. metamask, standalone")
    chain_id: Optional[int] = Field(None, description="Optional chain id.")
    signed_success: bool = Field(True, description="Whether signing/deploy succeeded.")


class BuildTxRequest(BaseModel):
    abi: List = Field(..., description="Contract ABI.")
    bytecode: str = Field(..., description="Hex-encoded bytecode.")
    constructor_args: List = Field([], description="Constructor arguments.")
    from_address: str = Field(..., description="Wallet address that will sign.")
    network: str = Field("sepolia", description="Network for gas/nonce estimation.")


# ── Contract registry CRUD ────────────────────────────────────────────────────


@router.get(
    "/contracts",
    summary="List persisted contracts",
    tags=["Contracts"],
)
async def list_contracts(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return await asyncio.to_thread(list_contract_entries, limit, offset)


@router.post(
    "/contracts",
    summary="Create a contract entry",
    tags=["Contracts"],
)
async def create_contract(req: ContractCreateRequest):
    prompt = req.prompt.strip()
    if not prompt:
        prompt = "Manual entry"
    entry = await asyncio.to_thread(
        create_contract_entry,
        req.name.strip(),
        prompt,
        req.max_iterations,
    )
    return entry


@router.get(
    "/contracts/{contract_id}",
    summary="Get contract entry",
    tags=["Contracts"],
)
async def get_contract(contract_id: str):
    entry = await asyncio.to_thread(get_contract_entry, contract_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Contract entry not found")
    return entry


@router.delete(
    "/contracts/{contract_id}",
    summary="Delete contract entry",
    tags=["Contracts"],
)
async def delete_contract(contract_id: str):
    deleted = await asyncio.to_thread(delete_contract_entry, contract_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Contract entry not found")
    return {"ok": True, "contract_id": contract_id}


@router.post(
    "/contracts/{contract_id}/mark-deployed",
    summary="Mark persisted contract as deployed (e.g. MetaMask flow)",
    tags=["Contracts"],
)
async def mark_deployed(contract_id: str, req: MarkDeployedRequest):
    entry = await asyncio.to_thread(
        mark_contract_deployed,
        contract_id,
        contract_address=req.contract_address,
        network=req.network,
        tx_hash=req.tx_hash,
        deployer_address=req.deployer_address,
        deploy_method=req.deploy_method,
        chain_id=req.chain_id,
        signed_success=req.signed_success,
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Contract entry not found")
    return entry


# ── Generation pipeline ───────────────────────────────────────────────────────


@router.post(
    "/generate/stream",
    summary="Generate smart contract (streaming SSE)",
    response_description="Server-Sent Events stream of pipeline progress",
    tags=["Pipeline"],
)
async def generate_stream(req: GenerateRequest):
    """
    Run the **Generator → Reviewer → Validator** pipeline and stream real-time progress.

    Every event includes `contract_id` so the frontend can track persistence.
    """

    name = (req.name or "").strip() or _derive_name_from_prompt(req.prompt)
    try:
        entry = await asyncio.to_thread(
            create_contract_entry,
            name,
            req.prompt,
            req.max_iterations,
        )
    except Exception as exc:  # pragma: no cover - connection/runtime safety
        logger.exception("failed to create persisted entry")
        raise HTTPException(status_code=500, detail=f"Failed to create contract entry: {exc}")

    contract_id = entry["id"]

    async def event_stream():
        runs_count = 0

        created_event = {
            "type": "contract_created",
            "contract_id": contract_id,
            "data": {
                "contract_id": contract_id,
                "name": entry["name"],
                "state": entry["state"],
            },
        }
        yield f"data: {json.dumps(created_event)}\n\n"

        try:
            async for event in run_pipeline(req.prompt, req.max_iterations):
                iteration = int(event.get("iteration") or 0)
                runs_count = max(runs_count, iteration)
                event_type = event.get("type")
                agent = event.get("agent")
                event_data: dict[str, Any] = (
                    event.get("data") if isinstance(event.get("data"), dict) else {}
                )

                try:
                    if event_type == "agent_done" and agent == "generator":
                        await asyncio.to_thread(
                            update_contract_after_generator,
                            contract_id,
                            runs_count=runs_count,
                            contract_name=str(event_data.get("contract_name", "Contract")),
                            source_code=str(event_data.get("source_code", "")),
                            test_code=str(event_data.get("test_code", "")),
                            explanation=str(event_data.get("explanation", "")),
                        )

                    elif event_type == "agent_done" and agent == "validator":
                        await asyncio.to_thread(
                            update_contract_after_validator,
                            contract_id,
                            runs_count=runs_count,
                            valid=bool(event_data.get("valid", False)),
                            compile_errors=list(event_data.get("errors", [])),
                            compile_warnings=list(event_data.get("warnings", [])),
                        )

                    elif event_type == "pipeline_complete":
                        await asyncio.to_thread(
                            finalize_contract_pipeline_success,
                            contract_id,
                            runs_count=runs_count,
                            contract_name=str(event_data.get("contract_name", "Contract")),
                            source_code=str(event_data.get("source_code", "")),
                            test_code=str(event_data.get("test_code", "")),
                            explanation=str(event_data.get("explanation", "")),
                            abi=list(event_data.get("abi", [])),
                            bytecode=str(event_data.get("bytecode", "")),
                            warnings=list(event_data.get("warnings", [])),
                        )

                    elif event_type == "pipeline_failed":
                        await asyncio.to_thread(
                            finalize_contract_pipeline_failed,
                            contract_id,
                            runs_count=runs_count,
                            message=str(event_data.get("message", "Pipeline failed")),
                            last_source_code=event_data.get("last_source_code"),
                            last_errors=list(event_data.get("last_errors", [])),
                        )

                    elif event_type == "agent_error":
                        await asyncio.to_thread(
                            mark_contract_error,
                            contract_id,
                            message=str(event.get("message", "Agent error")),
                            runs_count=runs_count,
                        )
                except Exception as persistence_exc:  # pragma: no cover - safety path
                    logger.exception("failed to persist event for contract=%s", contract_id)
                    if isinstance(event_data, dict):
                        event_data["persistence_warning"] = str(persistence_exc)
                        event["data"] = event_data

                event["contract_id"] = contract_id
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as pipeline_exc:  # pragma: no cover - safety path
            logger.exception("pipeline stream crashed contract=%s", contract_id)
            await asyncio.to_thread(
                mark_contract_error,
                contract_id,
                message=f"Pipeline stream crashed: {pipeline_exc}",
                runs_count=runs_count,
            )
            error_event = {
                "type": "pipeline_failed",
                "contract_id": contract_id,
                "data": {
                    "message": f"Pipeline crashed: {pipeline_exc}",
                    "last_source_code": "",
                    "last_errors": [str(pipeline_exc)],
                },
            }
            yield f"data: {json.dumps(error_event)}\n\n"

        yield f'data: {json.dumps({"type": "stream_end", "contract_id": contract_id})}\n\n'

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ── Compiler / Deployment ─────────────────────────────────────────────────────


@router.post(
    "/compile",
    summary="Compile Solidity source code",
    tags=["Compiler"],
)
async def compile_endpoint(req: CompileRequest):
    """
    Compile Solidity source code and return ABI + bytecode.

    Automatically detects the required `solc` version from the `pragma` statement.
    Returns `422` with compiler errors if compilation fails.
    """
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None, partial(compile_solidity, req.source_code, req.contract_name)
    )
    if not result["valid"]:
        raise HTTPException(
            status_code=422,
            detail={"message": "Compilation failed", "errors": result["errors"]},
        )
    return result


@router.post(
    "/deploy",
    summary="Deploy contract (standalone — private key)",
    tags=["Deployment"],
)
async def deploy_endpoint(req: DeployRequest):
    """
    Deploy a compiled contract using a **server-side private key**.

    - `network: "local"` — spins up an Anvil local testnet automatically.
    - `network: "sepolia"` — requires `SEPOLIA_RPC_URL` in the environment.
    - Any raw RPC URL is also accepted.
    """
    if not settings.ALLOW_STANDALONE_DEPLOY:
        raise HTTPException(
            status_code=403,
            detail=(
                "Standalone deploy is disabled. Use browser-wallet signing "
                "via /api/deploy/build-tx + MetaMask."
            ),
        )

    if req.contract_id:
        existing = await asyncio.to_thread(get_contract_entry, req.contract_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Contract entry not found")

    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(
            None,
            partial(
                deploy_contract,
                req.abi,
                req.bytecode,
                req.constructor_args,
                req.network,
                req.private_key,
            ),
        )
    except Exception as exc:
        if req.contract_id:
            await asyncio.to_thread(
                mark_contract_deploy_failed,
                req.contract_id,
                message=str(exc),
            )
        raise HTTPException(status_code=500, detail=str(exc))

    if req.contract_id:
        updated = await asyncio.to_thread(
            mark_contract_deployed,
            req.contract_id,
            contract_address=result["contract_address"],
            network=result["network"],
            tx_hash=result.get("tx_hash"),
            deployer_address=result.get("deployer"),
            deploy_method="standalone",
            chain_id=result.get("chain_id"),
            signed_success=True,
        )
        if updated:
            result["contract_id"] = req.contract_id

    return result


@router.post(
    "/deploy/build-tx",
    summary="Build unsigned deploy transaction (MetaMask / browser wallet)",
    tags=["Deployment"],
)
async def build_tx_endpoint(req: BuildTxRequest):
    """
    Build an **unsigned** deployment transaction for browser wallet signing.

    Returns a transaction object ready for `window.ethereum.request({ method: 'eth_sendTransaction', params: [tx] })`
    or `ethers.ContractFactory.deploy()` with a MetaMask signer.
    """
    loop = asyncio.get_event_loop()
    try:
        tx = await loop.run_in_executor(
            None,
            partial(
                build_deploy_transaction,
                req.abi,
                req.bytecode,
                req.constructor_args,
                req.from_address,
                req.network,
            ),
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return tx
