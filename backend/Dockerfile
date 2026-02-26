FROM ghcr.io/astral-sh/uv:latest AS uv
FROM python:3.11-slim

WORKDIR /app

# Install uv binary
COPY --from=uv /uv /uvx /bin/

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Install Foundry (anvil for local testnet)
ENV HOME=/root
RUN curl -L https://foundry.paradigm.xyz | bash
RUN /root/.foundry/bin/foundryup
ENV PATH="/root/.foundry/bin:${PATH}"

# Python dependencies
COPY requirements.txt .
RUN uv pip install --system -r requirements.txt

# Pre-install solc versions (cached in image layer)
RUN python -c "import solcx; solcx.install_solc('0.8.24', show_progress=False); solcx.install_solc('0.8.20', show_progress=False)"

COPY . .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
