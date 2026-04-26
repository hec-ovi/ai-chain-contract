<h1 align="center">ai-chain-contract</h1>

<p align="center">
  <strong>LLM-first Solidity contract pipeline. Generate, review, compile, persist, and deploy with a deterministic multi-agent loop. SSE-streamed, wallet-first.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Status-Working-brightgreen" alt="Status" />
  <img src="https://img.shields.io/badge/Solidity-0.8.24-363636?logo=solidity" alt="Solidity" />
  <img src="https://img.shields.io/badge/Ollama-ROCm-ff6b35" alt="Ollama ROCm" />
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js-16-000?logo=nextdotjs&logoColor=white" alt="Next.js" />
  <img src="https://img.shields.io/badge/License-MIT-blue" alt="License" />
</p>

---

## Tech Stack

- `Backend` ![FastAPI](https://img.shields.io/badge/FastAPI-SSE_API-009688?style=flat-square&logo=fastapi) ![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python)
- `Frontend` ![Next.js](https://img.shields.io/badge/Next.js-App_Router-111111?style=flat-square&logo=next.js) ![ethers](https://img.shields.io/badge/ethers-v6-3C3C3D?style=flat-square)
- `Inference` ![Ollama](https://img.shields.io/badge/Ollama-Local_LLM-000000?style=flat-square) ![ROCm](https://img.shields.io/badge/ROCm-gfx1151-E01F3D?style=flat-square)
- `Chain Tooling` ![solc](https://img.shields.io/badge/solc-py--solc--x-6C7A89?style=flat-square) ![Foundry](https://img.shields.io/badge/Foundry-anvil-4E5EE4?style=flat-square)
- `Persistence` ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Contract_Registry-336791?style=flat-square&logo=postgresql)

## Why This Repo

- LLM-native pipeline with explicit agent stages and SSE events.
- Registry-backed lifecycle tracking for every generated contract run.
- Wallet-first deployment flow for practical Web3 UX.
- API-first architecture designed for automation by other agents.

## What It Does

1. `Generator` writes Solidity source + optional test code.
2. `Reviewer` audits quality/security and can reject.
3. `Validator` compiles source with `solc`.
4. Loop continues up to per-request `max_iterations` (default `5`, max `10`).
5. Compiled artifacts (`abi`, `bytecode`) are persisted.
6. Deployment is executed separately (MetaMask flow by default).

## Architecture

- Frontend: Next.js 16 (`/` generator workspace, `/contracts` contracts lab)
- Backend: FastAPI + SSE pipeline + compile/deploy APIs + PostgreSQL registry
- LLM: Ollama (ROCm), model selected by `OLLAMA_MODEL`
- DB: PostgreSQL 16 with persistent bind mount

Runtime behavior:
- Backend serializes all Ollama chat calls with a global async lock, so one logical agent request is active at a time per backend instance.
- Contracts Lab uses manual refresh only (no auto-polling).

## Deployment Truth (Verified In Code)

- Default UI deploy uses MetaMask directly with `ethers.ContractFactory.deploy(...)`.
- Deploy target network is whatever chain MetaMask is currently connected to.
- Generator UI has no explicit network dropdown at this time.
- After wallet deployment, frontend persists metadata via `POST /api/contracts/{id}/mark-deployed`.
- Backend standalone deploy (`POST /api/deploy`) is server-signed and disabled by default unless `ALLOW_STANDALONE_DEPLOY=1`.
- `POST /api/generate/stream` does not auto-deploy; it stops at compiled artifacts.
- Generated `test_code` is stored/displayed but not executed by backend pipeline.

## Quick Start

### Prerequisites

- Docker + Docker Compose plugin
- MetaMask (optional but recommended for default deploy flow)
- AMD ROCm host if using `ollama/ollama:rocm`

### Configure

```bash
cp .env.template .env
# Set at least:
# - OLLAMA_MODELS_DIR to your host models path
# - OLLAMA_MODEL to an installed model tag (default gpt-oss:20b)
```

### Run

```bash
docker compose up --build
```

Then open:
- Frontend: `http://localhost:3000`
- Contracts Lab: `http://localhost:3000/contracts`
- Backend docs: `http://localhost:8000/docs`

## Services

| Service | Port | Description |
|---|---|---|
| `frontend` | `3000` | Next.js UI |
| `backend` | `8000` | FastAPI API + pipeline |
| `ollama` | `11434` | LLM inference |
| `db` | `5432` | PostgreSQL registry |

## API Overview

Pipeline and build:
- `POST /api/generate/stream`
- `POST /api/compile`

Deployment:
- `POST /api/deploy` (standalone signer, disabled by default)
- `POST /api/deploy/build-tx` (unsigned tx builder for wallet flows)

Registry:
- `GET /api/contracts`
- `POST /api/contracts`
- `GET /api/contracts/{contract_id}`
- `DELETE /api/contracts/{contract_id}`
- `POST /api/contracts/{contract_id}/mark-deployed`

System:
- `GET /health`

## Persisted Contract Data

Each contract entry stores:
- identity: `id`, `name`, `prompt`
- lifecycle: `state`, `runs_count`, `max_iterations`
- generation: `contract_name`, `source_code`, `test_code`, `explanation`
- compile: `compiled_success`, `compile_errors`, `compile_warnings`, `abi`, `bytecode`
- deploy: `signed_success`, `deployed_success`, `deployed_network`, `deployed_chain_id`, `contract_address`, `deploy_tx_hash`, `deployer_address`, `deploy_method`
- diagnostics: `last_error`, `created_at`, `updated_at`

Common `state` values:
- `created`
- `solidity_ready`
- `compile_failed`
- `compiled_success`
- `pipeline_failed`
- `deployed`
- `deploy_failed`
- `error`

## Environment Variables

From `.env` / `.env.template`:

```bash
# Host paths
OLLAMA_MODELS_DIR=/absolute/host/path/to/models/ollama
OLLAMA_MODELS=/root/.ollama
DB_DATA_DIR=./db/data

# DB
DB_NAME=ai_chain
DB_USER=ai_chain
DB_PASSWORD=ai_chain
DB_PORT=5432
DATABASE_URL=postgresql://ai_chain:ai_chain@db:5432/ai_chain
SEED_DUMMY_CONTRACTS=1

# Ollama
OLLAMA_MODEL=gpt-oss:20b
OLLAMA_CONTEXT_LENGTH=8192
OLLAMA_KEEP_ALIVE=5m

# Blockchain + pipeline
DEPLOYER_PRIVATE_KEY=0x...
SEPOLIA_RPC_URL=https://...
ALLOW_STANDALONE_DEPLOY=0
MAX_ITERATIONS=5
```

## Notes

- Backend image uses `uv` for dependency install (`uv pip install --system -r requirements.txt`).
- First run may download model artifacts if they are not present in mounted models storage.
- PostgreSQL uses `PGDATA=/var/lib/postgresql/data/pgdata` to avoid init issues when mount root already contains files.
- Optional startup seeding (`SEED_DUMMY_CONTRACTS=1`) inserts sample entries when DB is empty.
- Iteration count is currently controlled by request payload (`max_iterations`); bundled generator UI sends `5`.

## Project Structure

```text
ai-chain-contract/
├── docker-compose.yml
├── .env.template
├── llm.txt
├── db/
├── ollama/
├── backend/
│   ├── agents/pipeline.py
│   ├── routers/contracts.py
│   └── services/
│       ├── blockchain.py
│       ├── compiler.py
│       └── contracts_store.py
└── frontend/
    └── src/
        ├── app/
        │   ├── page.tsx
        │   ├── contracts/page.tsx
        │   └── api/
        └── components/
            ├── ContractGenerator.tsx
            ├── ContractsLab.tsx
            └── PipelineStatus.tsx
```

---

## License

[MIT](LICENSE) for original code in this repository (FastAPI backend, Next.js frontend, Compose configs). Third-party tools invoked at runtime (the Solidity compiler `solc`, Foundry/anvil, Ollama, PostgreSQL) retain their own upstream licenses; this repository does not redistribute their source.
