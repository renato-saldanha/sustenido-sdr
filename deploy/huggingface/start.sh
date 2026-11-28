#!/bin/sh
# Starts the live demo (deploy/huggingface/Dockerfile, DEVLOG §1.62): fills the embeddings cache
# once, then serves one `sustenido-sdr chat` per browser tab through ttyd.
set -u

mkdir -p "$(dirname "$EMBEDDINGS_CACHE_FILE")" "$HISTORY_DIR"

# `check` validates the key and builds both indexes, which writes the cache every chat reads.
# A failure does not stop the server: each chat then tries again and shows its own message.
sustenido-sdr check || echo "sustenido-sdr check failed; each chat will try again" >&2

# The command is the chat itself, never an interactive shell: a visitor can only talk to Morgana.
# Each tab is one chat process, and MAX_CLIENTS caps them to spare the Gemini quota.
exec ttyd \
    --port "${PORT:-7860}" \
    --writable \
    --max-clients "${MAX_CLIENTS:-3}" \
    --client-option "titleFixed=Morgana | Empório da Música" \
    --client-option fontSize=16 \
    --client-option disableLeaveAlert=true \
    sh -c 'printf "Abrindo o atendimento, um instante...\n\n"; exec sustenido-sdr chat'
