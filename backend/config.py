from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    # Ollama
    OLLAMA_URL: str = "http://ollama:11434"
    OLLAMA_MODEL: str = "gpt-oss:20b"
    OLLAMA_TIMEOUT: float = 300.0  # 5 min — large models are slow
    OLLAMA_CONTEXT_LENGTH: int = 8192
    OLLAMA_KEEP_ALIVE: str = "5m"

    # Blockchain
    DEPLOYER_PRIVATE_KEY: Optional[str] = (
        "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
    )
    SEPOLIA_RPC_URL: Optional[str] = None
    ALLOW_STANDALONE_DEPLOY: bool = False

    # Pipeline
    MAX_ITERATIONS: int = 5

    # Database
    DATABASE_URL: str = "postgresql://ai_chain:ai_chain@db:5432/ai_chain"
    SEED_DUMMY_CONTRACTS: bool = True

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
