#!/bin/sh
set -e

MODEL="${OLLAMA_MODEL:-llama3.2:3b}"
echo "[ollama-init] Starting Ollama server..."
/bin/ollama serve &
SERVER_PID=$!

echo "[ollama-init] Waiting for Ollama API to become ready..."
until /bin/ollama list >/dev/null 2>&1; do
  sleep 2
done

if /bin/ollama list | grep -q "${MODEL%%:*}"; then
  echo "[ollama-init] Model ${MODEL} already present."
else
  echo "[ollama-init] Pulling model ${MODEL} (this may take a few minutes on first start)..."
  /bin/ollama pull "${MODEL}"
  echo "[ollama-init] Model ${MODEL} ready."
fi

wait "$SERVER_PID"
