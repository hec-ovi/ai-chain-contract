### Docker & Containerization

All services run in isolated Docker containers. **Never run services directly on host.**

**Images & Efficiency:**
- Always use the most lightweight, up-to-date base images available (e.g., `alpine`, `slim` variants, `ubuntu:rolling` only when required like ROCm).
- Install only what is strictly needed — use `--no-install-recommends` and clean up caches (`rm -rf /var/lib/apt/lists/*`).
- Each service has its own Dockerfile. No shared images between unrelated services.

**Networking:**
- Services communicate via Docker internal network names — `backend:8000`, `ollama:11434`, `database:5432`.
- Frontend and Backend communicate via internal Docker network only. Never expose internal services to the host unless explicitly needed (e.g., Ollama API for development).

**Startup & Health:**
- Use `depends_on` with `condition: service_healthy` for startup ordering.
- **Define health checks for every service** — no exceptions. Include `--start-period` to account for slow initialization (model downloads, migrations).

**Volume Strategy (Critical):**
- **All persistent data (models, databases, vector DBs, embeddings, large datasets):** Bind-mount to physical folders on the host machine (`${HOST_PATH}:/container-path`). These must NOT live inside Docker volumes — they must survive container rebuilds, are easier to back up, inspect, and share across services. Define every host path in `.env`.
- **Config and code:** Mounted via Dockerfile `COPY` or build context, never bind-mounted in production.

**.env Template Structure:**
Organize `.env.template` by sections — keys, paths, and configuration separated clearly:
```bash
# === API KEYS ===
OPENAI_API_KEY=
ANTHROPIC_API_KEY=

# === HOST PATHS (machine-specific, absolute paths) ===
OLLAMA_MODELS_DIR=/home/user/models/ollama

# === SERVICE CONFIGURATION ===
OLLAMA_MODEL=gpt-oss:20b
OLLAMA_CONTEXT_LENGTH=8192
OLLAMA_KEEP_ALIVE=5m
POSTGRES_USER=app
POSTGRES_PASSWORD=
POSTGRES_DB=appdb
```

### ROCm GPU & Inference (AMD Strix Halo)

**ROCm is the default for all AI/inference workloads.** AMD Strix Halo (RDNA 3.5 / gfx1151).

**Reference Repository:** `https://github.com/hec-ovi/rocm-strix-docker`

**On the first plan of any project**, fetch and read this repo's `llm.txt`. It contains the verified, working Docker setup for Ollama + ROCm on gfx1151. Use it as the base pattern — do not deviate unless you have a tested reason.

**Host Requirements:**
- Ubuntu 25.10+ (Kernel 6.17+)
- AMD Ryzen AI Max (Strix Halo)
- Docker with compose plugin

**Critical ROCm Configuration:**
- `HSA_OVERRIDE_GFX_VERSION=11.5.1` — required for gfx1151 recognition. Without it, ROCm ignores the GPU.
- `privileged: true` — grants full device access (`/dev/kfd`, `/dev/dri`). Makes explicit `devices`, `group_add`, and `security_opt` unnecessary.
- `ipc: host` — shared memory for PyTorch inter-process communication.
- `HIP_VISIBLE_DEVICES=0` — limits to first GPU.

**Python & Package Management (for ROCm containers):**
- Use `uv` — not pip. UV handles venv creation and package installs.
- Pin Python 3.12 via UV (`uv venv .venv --python 3.12`) — system Python on Ubuntu Rolling is 3.13, but ROCm wheels target 3.12.
- Use AMD prerelease wheel index: `https://rocm.prereleases.amd.com/whl/gfx1151/` with `--pre` flag.

**Ollama Inference Container:**
- Base image: `ollama/ollama:rocm` (official ROCm build).
- **Models stored on host filesystem** — bind-mount via `${OLLAMA_MODELS_DIR}:/ollama-models`. Models must survive container rebuilds and can be shared across instances.
- Expose API on port `11434`.
- Enable `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` — flash attention is prerequisite for KV cache quantization, which halves VRAM usage with negligible quality loss.
- Auto-download model on first start via entrypoint script.
- Health check: `ollama list` every 30s with 60s start period.

**Verification:**
```bash
# GPU detection
docker exec rocm-strix python3 -c "import torch; print(torch.cuda.get_device_name(0))"

# Ollama inference
curl -s http://localhost:11434/api/generate -d '{"model":"gpt-oss:20b","prompt":"Hello","stream":false}'
```
