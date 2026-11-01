#!/usr/bin/env bash
# rollback.sh — desfaz SÓ o que esta onda criou (worktrees e branches registrados em created.log).
#
# Uso:
#   rollback.sh <wave_dir> --all              tenta desfazer tudo o que a onda criou
#   rollback.sh <wave_dir> --feature F03      tenta desfazer só a equipe F03
#
# Regras de segurança (nunca relaxadas):
#   - só toca entradas de created.log; worktree/branch que já existia antes da onda é intocável;
#   - NUNCA remove worktree com arquivo modificado/não rastreado ou com commits fora da base;
#   - NUNCA remove a branch se ela tem commits fora da base;
#   - NUNCA mexe numa equipe cujo status é `running` (a aba está viva);
#   - o que não puder ser removido é MANTIDO e listado; rodar de novo é seguro (idempotente).
# Saída: linhas `REMOVIDO <ID> ...` e `MANTIDO <ID> ... (motivo)`, e `ROLLBACK removidos=N mantidos=M`.

set -uo pipefail

wave_dir="${1:?uso: rollback.sh <wave_dir> --all | --feature F03}"
mode="${2:?falta --all ou --feature}"
target=""
case "$mode" in
    --all) ;;
    --feature) target="${3:?falta o ID da funcionalidade}" ;;
    *) echo "uso: rollback.sh <wave_dir> --all | --feature F03" >&2; exit 2 ;;
esac

wave_dir="$(cd "$wave_dir" && pwd)"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"
meta_file="$wave_dir/wave.meta"
project_root="$(cd "$wave_dir/../../.." && pwd)"
base="$(get_meta base main)"
created="$wave_dir/created.log"
status_dir="$wave_dir/status"

removed=0; kept=0
[ -f "$created" ] || { echo "ROLLBACK removidos=0 mantidos=0"; exit 0; }

while IFS='|' read -r -u 3 kind wt_path branch fid; do
    [ "$kind" = "worktree" ] || continue
    fid="$(printf '%s' "$fid" | tr -d '\r')"
    branch="$(printf '%s' "$branch" | tr -d '\r')"
    [ -z "$target" ] || [ "$fid" = "$target" ] || continue
    grep -qxF "rolledback|$fid" "$created" 2>/dev/null && continue

    st="$(get_field "$status_dir/$fid.status" status)"
    if [ "$st" = "running" ]; then
        echo "MANTIDO $fid $wt_path (equipe em execução)"; kept=$((kept + 1)); continue
    fi

    why=""
    ahead=0
    if git -C "$project_root" rev-parse --verify --quiet "refs/heads/$branch" >/dev/null 2>&1; then
        ahead="$(git -C "$project_root" rev-list --count "$base..$branch" 2>/dev/null | tr -d '\r')"
        ahead="${ahead:-0}"
    fi

    if [ -d "$wt_path" ]; then
        dirty="$(git -C "$wt_path" status --porcelain 2>/dev/null | wc -l | tr -d ' ')"
        if [ "${dirty:-0}" -gt 0 ]; then why="arquivos não commitados: $dirty"
        elif [ "$ahead" -gt 0 ]; then why="$ahead commit(s) fora de $base"
        elif ! git -C "$project_root" worktree remove "$wt_path" >/dev/null 2>&1; then why="git worktree remove recusou"
        fi
    fi

    if [ -z "$why" ] && git -C "$project_root" rev-parse --verify --quiet "refs/heads/$branch" >/dev/null 2>&1; then
        if [ "$ahead" -gt 0 ]; then why="$ahead commit(s) fora de $base na branch"
        elif ! git -C "$project_root" branch -D "$branch" >/dev/null 2>&1; then why="não consegui apagar a branch $branch"
        fi
    fi

    if [ -n "$why" ]; then
        echo "MANTIDO $fid $wt_path ($why)"; kept=$((kept + 1))
    else
        echo "REMOVIDO $fid $wt_path $branch"; removed=$((removed + 1))
        printf 'rolledback|%s\n' "$fid" >> "$created"
        rm -rf "$wave_dir/dispatch/$fid.lock" "$wave_dir/dispatch/$fid.driver" 2>/dev/null
    fi
done 3< "$created"

git -C "$project_root" worktree prune >/dev/null 2>&1
echo "ROLLBACK removidos=$removed mantidos=$kept"
exit 0
