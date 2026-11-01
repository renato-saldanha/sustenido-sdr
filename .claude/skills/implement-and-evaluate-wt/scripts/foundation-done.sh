#!/usr/bin/env bash
# foundation-done.sh — sai com 0 se a funcionalidade está `done` no prd_progress.json da <base>.
# Só lê (git show); nunca marca nada. Qualquer dúvida (arquivo ausente, JSON ilegível, python
# inutilizável) sai com código != 0: na dúvida, o dependente NÃO é despachado.
#
# Uso: foundation-done.sh <base> <progress_relpath> <F-ID> [raiz_do_projeto]
# (sem a raiz, usa o repositório do diretório corrente)
# Códigos: 0 = done · 1 = não está done / ilegível · 2 = sem python utilizável

set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"

base="${1:?uso: foundation-done.sh <base> <progress_relpath> <F-ID>}"
relpath="${2:-}"
fid="${3:?falta F-ID}"
root="${4:-}"
[ -n "$root" ] || root="$(git rev-parse --show-toplevel 2>/dev/null | tr -d '\r')"
[ -n "$root" ] || { echo "foundation-done: fora de um repositório git" >&2; exit 1; }

[ -n "$relpath" ] || exit 1
py="$(find_python)" || { echo "foundation-done: nenhum python utilizável" >&2; exit 2; }

MSYS2_ARG_CONV_EXCL='*' timeout -k 5 20 git -C "$root" show "$base:$relpath" 2>/dev/null | tr -d '\r' | "$py" -c '
import json, sys
fid = sys.argv[1]
try:
    data = json.load(sys.stdin)
except ValueError:
    sys.exit(1)
sys.exit(0 if data.get("features", {}).get(fid, {}).get("status") == "done" else 1)
' "$fid"
