#!/bin/bash
set -e

echo "[ollama] Starting Ollama server..."
ollama serve &
OLLAMA_PID=$!

echo "[ollama] Waiting for API to be ready..."
until ollama list > /dev/null 2>&1; do
    sleep 2
done
echo "[ollama] API ready."

MODEL="${OLLAMA_MODEL:-gpt-oss:120b}"
echo "[ollama] Checking model: ${MODEL}"

if ollama list 2>/dev/null | grep -q "^${MODEL}"; then
    echo "[ollama] Model ${MODEL} already downloaded."
else
    echo "[ollama] Pulling model ${MODEL}... (this may take a while)"
    if ollama pull "${MODEL}"; then
        echo "[ollama] Model ${MODEL} ready."
    else
        echo "[ollama] WARNING: Failed to pull ${MODEL}."
        echo "[ollama] Pull it manually: docker exec ollama ollama pull ${MODEL}"
    fi
fi

echo "[ollama] Fully operational."
wait $OLLAMA_PID
