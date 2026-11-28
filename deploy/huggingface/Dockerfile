# Live demo of the Sustenido SDR chat on a Hugging Face Space (Docker SDK), DEVLOG §1.62.
#
# The Space repository holds only this file and README.md (the Space card). The build downloads
# the project from GitHub at REPO_REF, installs it with uv and serves `sustenido-sdr chat` in the
# browser through ttyd (deploy/huggingface/start.sh).
#
# Space secrets: GOOGLE_API_KEY (used at runtime) and, while the GitHub repository is private,
# GITHUB_TOKEN (used at build time: a fine-grained token with read-only access to its contents).
# To publish a new version of the project: Settings > Factory rebuild.

FROM python:3.12-slim-trixie

ARG REPO=renato-saldanha/sustenido-sdr
ARG REPO_REF=main

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl ttyd \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv

# Spaces run the container as uid 1000.
RUN useradd --create-home --uid 1000 user
USER user
WORKDIR /home/user/app

# The token, when there is one, only goes in a request header: nothing of it stays in the image.
RUN --mount=type=secret,id=GITHUB_TOKEN,mode=0444,required=false \
    set -eu; \
    url="https://api.github.com/repos/${REPO}/tarball/${REPO_REF}"; \
    if [ -s /run/secrets/GITHUB_TOKEN ]; then \
        curl -fsSL -H "Authorization: Bearer $(cat /run/secrets/GITHUB_TOKEN)" "$url"; \
    else \
        curl -fsSL "$url"; \
    fi | tar -xz --strip-components=1

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
RUN uv sync --frozen --no-dev

# What the demo writes goes to /tmp: the Space disk is not kept between restarts.
ENV PATH="/home/user/app/.venv/bin:${PATH}" \
    LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    LLM_MODE=gemini \
    HISTORY_DIR=/tmp/sustenido/history \
    CHAT_LOG_FILE=/tmp/sustenido/chat.log \
    EMBEDDINGS_CACHE_FILE=/tmp/sustenido/embeddings.json

EXPOSE 7860
CMD ["sh", "deploy/huggingface/start.sh"]
