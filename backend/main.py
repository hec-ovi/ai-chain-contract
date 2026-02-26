"""
AI Chain Contract — FastAPI backend.
OpenAPI docs: /docs (Swagger UI) | /redoc (ReDoc) | /openapi.json
"""
import asyncio
import logging
from functools import partial

import solcx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from routers.contracts import router as contracts_router
from services.contracts_store import init_database, seed_dummy_entries_if_empty

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ai-chain-contract")

app = FastAPI(
    title="AI Chain Contract",
    description="""
## AI-Powered Solidity Smart Contract Generator

A **multi-agent pipeline** that takes a plain-English description and produces a
reviewed, compiled, and deployable Solidity smart contract.

### Pipeline
| Step | Agent | Description |
|---|---|---|
| 1 | **Generator** | Writes Solidity code from your prompt |
| 2 | **Reviewer** | Audits for security, gas, and best practices |
| 3 | **Validator** | Compiles with `solc` — errors are fed back to step 1 |

Maximum **5 iterations** before the pipeline fails.

### Deployment options
- **Standalone API** — sign with a configured private key (Anvil or Sepolia)
- **Browser Wallet** — build an unsigned tx and sign with MetaMask in the frontend

### Quick example
```bash
curl -X POST http://localhost:8000/api/generate/stream \\
  -H "Content-Type: application/json" \\
  -d '{"prompt": "Escrow-based 1v1 Tic-Tac-Toe game with entry fee and winner-takes-all pool"}'
```
""",
    version="1.0.0",
    contact={
        "name": "AI Chain Contract",
        "url": "https://github.com/your-org/ai-chain-contract",
    },
    license_info={"name": "MIT"},
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(contracts_router, prefix="/api")


@app.on_event("startup")
async def on_startup():
    """Pre-warm: ensure solc binaries are available."""
    init_database()
    if settings.SEED_DUMMY_CONTRACTS:
        seeded = seed_dummy_entries_if_empty()
        if seeded:
            logger.info(f"seeded {seeded} dummy contract entries")

    loop = asyncio.get_event_loop()
    for version in ["0.8.24", "0.8.20"]:
        try:
            await loop.run_in_executor(
                None,
                partial(solcx.install_solc, version, show_progress=False),
            )
            logger.info(f"solc {version} ready")
        except Exception as exc:
            logger.warning(f"Could not install solc {version}: {exc}")


@app.get("/health", tags=["System"], summary="Health check")
async def health():
    """Returns 200 OK when the service is ready."""
    return {"status": "ok", "version": "1.0.0"}
