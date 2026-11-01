#!/usr/bin/env bash
# dashboard-loop.sh — redesenha o dashboard da onda a cada 5 s (o Git Bash não tem `watch`).
# Roda na aba 0 do Windows Terminal da onda.
#
# Uso: dashboard-loop.sh <wave_dir>

wave_dir="${1:?uso: dashboard-loop.sh <wave_dir>}"
here="$(cd "$(dirname "$0")" && pwd)"

while true; do
    clear
    "$here/dashboard.sh" "$wave_dir"
    echo
    echo "(atualiza a cada 5 s; Ctrl-C para sair do dashboard)"
    sleep 5
done
