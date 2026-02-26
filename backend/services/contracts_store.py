"""
PostgreSQL persistence for generated/deployed contracts.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Json

from config import settings


CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS contracts (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL,
    prompt TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'created',
    runs_count INTEGER NOT NULL DEFAULT 0,
    max_iterations INTEGER NOT NULL DEFAULT 5,
    contract_name TEXT,
    source_code TEXT,
    test_code TEXT,
    explanation TEXT,
    abi JSONB,
    bytecode TEXT,
    compile_errors JSONB NOT NULL DEFAULT '[]'::jsonb,
    compile_warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
    compiled_success BOOLEAN NOT NULL DEFAULT FALSE,
    signed_success BOOLEAN NOT NULL DEFAULT FALSE,
    deployed_success BOOLEAN NOT NULL DEFAULT FALSE,
    deployed_network TEXT,
    deployed_chain_id BIGINT,
    contract_address TEXT,
    deploy_tx_hash TEXT,
    deployer_address TEXT,
    deploy_method TEXT,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_contracts_created_at ON contracts (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_contracts_state ON contracts (state);
"""


def _connect() -> psycopg.Connection:
    return psycopg.connect(
        settings.DATABASE_URL,
        autocommit=True,
        row_factory=dict_row,
    )


def _json_to_python(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _row_to_api(row: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, UUID):
            data[key] = str(value)
            continue
        if isinstance(value, datetime):
            data[key] = value.isoformat()
            continue
        if key in {"abi", "compile_errors", "compile_warnings"}:
            data[key] = _json_to_python(value)
            continue
        data[key] = value
    return data


def init_database(retries: int = 30, delay_seconds: float = 1.0) -> None:
    last_error: Exception | None = None
    for _ in range(retries):
        try:
            with _connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(CREATE_TABLE_SQL)
            return
        except Exception as exc:  # pragma: no cover - startup retry path
            last_error = exc
            time.sleep(delay_seconds)
    raise RuntimeError(f"Database init failed after {retries} retries: {last_error}")


def create_contract_entry(name: str, prompt: str, max_iterations: int) -> dict[str, Any]:
    contract_id = uuid4()
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO contracts (
                    id, name, prompt, state, runs_count, max_iterations
                ) VALUES (%s, %s, %s, 'created', 0, %s)
                RETURNING *;
                """,
                (contract_id, name, prompt, max_iterations),
            )
            row = cur.fetchone()
    if not row:
        raise RuntimeError("Failed to create contract entry")
    return _row_to_api(row)


def list_contract_entries(limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id,
                    name,
                    prompt,
                    state,
                    runs_count,
                    max_iterations,
                    contract_name,
                    compiled_success,
                    signed_success,
                    deployed_success,
                    deployed_network,
                    contract_address,
                    deploy_tx_hash,
                    deploy_method,
                    last_error,
                    created_at,
                    updated_at
                FROM contracts
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s;
                """,
                (limit, offset),
            )
            rows = cur.fetchall()
    return [_row_to_api(row) for row in rows]


def get_contract_entry(contract_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM contracts WHERE id = %s;",
                (contract_id,),
            )
            row = cur.fetchone()
    return _row_to_api(row) if row else None


def delete_contract_entry(contract_id: str) -> bool:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM contracts WHERE id = %s;", (contract_id,))
            return cur.rowcount > 0


def update_contract_after_generator(
    contract_id: str,
    *,
    runs_count: int,
    contract_name: str,
    source_code: str,
    test_code: str,
    explanation: str,
) -> None:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE contracts
                SET
                    state = 'solidity_ready',
                    runs_count = GREATEST(runs_count, %s),
                    contract_name = %s,
                    source_code = %s,
                    test_code = %s,
                    explanation = %s,
                    last_error = NULL,
                    updated_at = NOW()
                WHERE id = %s;
                """,
                (runs_count, contract_name, source_code, test_code, explanation, contract_id),
            )


def update_contract_after_validator(
    contract_id: str,
    *,
    runs_count: int,
    valid: bool,
    compile_errors: list[str],
    compile_warnings: list[str],
) -> None:
    state = "compiled_success" if valid else "compile_failed"
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE contracts
                SET
                    state = %s,
                    runs_count = GREATEST(runs_count, %s),
                    compiled_success = %s,
                    compile_errors = %s,
                    compile_warnings = %s,
                    last_error = CASE WHEN %s THEN NULL ELSE 'Compilation failed' END,
                    updated_at = NOW()
                WHERE id = %s;
                """,
                (
                    state,
                    runs_count,
                    valid,
                    Json(compile_errors),
                    Json(compile_warnings),
                    valid,
                    contract_id,
                ),
            )


def finalize_contract_pipeline_success(
    contract_id: str,
    *,
    runs_count: int,
    contract_name: str,
    source_code: str,
    test_code: str,
    explanation: str,
    abi: list[dict[str, Any]],
    bytecode: str,
    warnings: list[str],
) -> None:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE contracts
                SET
                    state = 'compiled_success',
                    runs_count = GREATEST(runs_count, %s),
                    contract_name = %s,
                    source_code = %s,
                    test_code = %s,
                    explanation = %s,
                    abi = %s,
                    bytecode = %s,
                    compile_errors = '[]'::jsonb,
                    compile_warnings = %s,
                    compiled_success = TRUE,
                    last_error = NULL,
                    updated_at = NOW()
                WHERE id = %s;
                """,
                (
                    runs_count,
                    contract_name,
                    source_code,
                    test_code,
                    explanation,
                    Json(abi),
                    bytecode,
                    Json(warnings),
                    contract_id,
                ),
            )


def finalize_contract_pipeline_failed(
    contract_id: str,
    *,
    runs_count: int,
    message: str,
    last_source_code: str | None,
    last_errors: list[str],
) -> None:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE contracts
                SET
                    state = 'pipeline_failed',
                    runs_count = GREATEST(runs_count, %s),
                    source_code = COALESCE(%s, source_code),
                    compile_errors = %s,
                    compiled_success = FALSE,
                    last_error = %s,
                    updated_at = NOW()
                WHERE id = %s;
                """,
                (runs_count, last_source_code, Json(last_errors), message, contract_id),
            )


def mark_contract_error(contract_id: str, *, message: str, runs_count: int) -> None:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE contracts
                SET
                    state = 'error',
                    runs_count = GREATEST(runs_count, %s),
                    last_error = %s,
                    updated_at = NOW()
                WHERE id = %s;
                """,
                (runs_count, message, contract_id),
            )


def mark_contract_deployed(
    contract_id: str,
    *,
    contract_address: str,
    network: str,
    tx_hash: str | None = None,
    deployer_address: str | None = None,
    deploy_method: str = "standalone",
    chain_id: int | None = None,
    signed_success: bool = True,
) -> dict[str, Any] | None:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE contracts
                SET
                    state = 'deployed',
                    signed_success = %s,
                    deployed_success = %s,
                    deployed_network = %s,
                    deployed_chain_id = %s,
                    contract_address = %s,
                    deploy_tx_hash = %s,
                    deployer_address = %s,
                    deploy_method = %s,
                    last_error = NULL,
                    updated_at = NOW()
                WHERE id = %s
                RETURNING *;
                """,
                (
                    signed_success,
                    signed_success,
                    network,
                    chain_id,
                    contract_address,
                    tx_hash,
                    deployer_address,
                    deploy_method,
                    contract_id,
                ),
            )
            row = cur.fetchone()
    return _row_to_api(row) if row else None


def mark_contract_deploy_failed(contract_id: str, *, message: str) -> None:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE contracts
                SET
                    state = 'deploy_failed',
                    signed_success = FALSE,
                    deployed_success = FALSE,
                    last_error = %s,
                    updated_at = NOW()
                WHERE id = %s;
                """,
                (message, contract_id),
            )


def seed_dummy_entries_if_empty() -> int:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS count FROM contracts;")
            row = cur.fetchone()
            if row and row["count"] > 0:
                return 0

            sample_abi = [
                {
                    "inputs": [],
                    "name": "value",
                    "outputs": [{"internalType": "uint256", "name": "", "type": "uint256"}],
                    "stateMutability": "view",
                    "type": "function",
                },
                {
                    "inputs": [],
                    "name": "increment",
                    "outputs": [],
                    "stateMutability": "nonpayable",
                    "type": "function",
                },
            ]

            draft_id = uuid4()
            deployed_id = uuid4()

            cur.execute(
                """
                INSERT INTO contracts (
                    id, name, prompt, state, runs_count, max_iterations,
                    contract_name, source_code, explanation, compiled_success,
                    compile_errors, compile_warnings
                ) VALUES (
                    %s, %s, %s, 'solidity_ready', 1, 5,
                    %s, %s, %s, FALSE,
                    '[]'::jsonb, '[]'::jsonb
                );
                """,
                (
                    draft_id,
                    "Dummy Counter Draft",
                    "Create a simple counter with increment and decrement.",
                    "DummyCounter",
                    "// SPDX-License-Identifier: MIT\npragma solidity ^0.8.20;\ncontract DummyCounter { uint256 public value; }",
                    "Draft entry seeded at startup for UI testing.",
                ),
            )

            cur.execute(
                """
                INSERT INTO contracts (
                    id, name, prompt, state, runs_count, max_iterations,
                    contract_name, source_code, explanation,
                    abi, bytecode, compile_errors, compile_warnings,
                    compiled_success, signed_success, deployed_success,
                    deployed_network, deployed_chain_id, contract_address,
                    deploy_tx_hash, deployer_address, deploy_method
                ) VALUES (
                    %s, %s, %s, 'deployed', 2, 5,
                    %s, %s, %s,
                    %s, %s, '[]'::jsonb, '[]'::jsonb,
                    TRUE, TRUE, TRUE,
                    %s, %s, %s,
                    %s, %s, %s
                );
                """,
                (
                    deployed_id,
                    "Dummy Counter Deployed",
                    "Create a counter and deploy to local testnet.",
                    "DummyCounter",
                    "// SPDX-License-Identifier: MIT\npragma solidity ^0.8.20;\ncontract DummyCounter { uint256 public value; function increment() external { value += 1; } }",
                    "Example deployed contract row seeded at startup.",
                    Json(sample_abi),
                    "0x6080604052348015600f57600080fd5b5060c08061001d6000396000f3fe",
                    "local",
                    31337,
                    "0x000000000000000000000000000000000000dEaD",
                    "0xfeedfeedfeedfeedfeedfeedfeedfeedfeedfeedfeedfeedfeedfeedfeedfeed",
                    "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266",
                    "seeded",
                ),
            )
            return 2
