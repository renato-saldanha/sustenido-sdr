#!/usr/bin/env bash
# init-wave.sh — Passos 2 e 3 da skill, de forma determinística: cria o diretório da onda, a trava,
# o wave.meta, status/, dispatch/, queue.txt, waiting.txt, created.log e copia os scripts.
# NÃO cria worktree nem abre aba (isso é do wave-tick.sh).
#
# Uso:
#   init-wave.sh --run-id ID --wave-tag TAG --features "F03:slug,F05:slug" \
#       [--project-root DIR] [--max-parallel 3] [--team-timeout 90m] [--base main] \
#       [--delivery pr|push-only] [--tail "..."] [--progress-path P] [--progress-relpath R] \
#       [--foundations "F01,F02"] [--waits "F06>F01,F07>F01"] [--docs-dir docs] \
#       [--team-model sonnet|opus|haiku|fable|claude-<id>]
#
# --team-model fixa o modelo da sessão de cada aba (`claude --model …`). Vazio (padrão) = a aba usa
# o modelo padrão da CLI/settings do usuário. Os subagentes do /implement-and-evaluate têm o próprio
# modelo por papel (ver a skill); este valor vale para a sessão que orquestra.
#
# Variáveis lidas do ambiente e gravadas (sem segredos) no wave.meta, porque a aba nova do
# Windows Terminal NÃO herda com segurança o ambiente de quem chamou o wt:
#   WAVE_SIGNING_KEY  caminho da chave .pub de assinatura das equipes (opcional)
#   GH_CONFIG_DIR     diretório de configuração do gh (opcional; é um caminho, não um segredo)
# Gancho de teste: WAVE_TEST_META="chave=valor,chave=valor" acrescenta chaves ao wave.meta.
#
# Saída: a última linha é `WAVE_DIR=<caminho>`. Códigos: 0 ok, 2 uso inválido, 3 onda já em execução.

set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"

run_id=""; wave_tag="adhoc"; features=""; project_root=""; max_parallel=3; team_timeout="90m"
base=""; delivery="pr"; tail_arg=""; progress_path=""; progress_relpath=""; foundations=""
waits=""; docs_dir="docs"; team_model=""

while [ $# -gt 0 ]; do
    case "$1" in
        --run-id)           run_id="${2:-}"; shift 2 ;;
        --wave-tag)         wave_tag="${2:-}"; shift 2 ;;
        --features)         features="${2:-}"; shift 2 ;;
        --project-root)     project_root="${2:-}"; shift 2 ;;
        --max-parallel)     max_parallel="${2:-}"; shift 2 ;;
        --team-timeout)     team_timeout="${2:-}"; shift 2 ;;
        --base)             base="${2:-}"; shift 2 ;;
        --delivery)         delivery="${2:-}"; shift 2 ;;
        --tail)             tail_arg="${2-}"; shift 2 ;;
        --progress-path)    progress_path="${2:-}"; shift 2 ;;
        --progress-relpath) progress_relpath="${2:-}"; shift 2 ;;
        --foundations)      foundations="${2:-}"; shift 2 ;;
        --waits)            waits="${2:-}"; shift 2 ;;
        --docs-dir)         docs_dir="${2:-}"; shift 2 ;;
        --team-model)       team_model="${2:-}"; shift 2 ;;
        *) echo "ERRO: argumento desconhecido: $1" >&2; exit 2 ;;
    esac
done

[ -n "$run_id" ]   || { echo "ERRO: falta --run-id" >&2; exit 2; }
[ -n "$features" ] || { echo "ERRO: falta --features" >&2; exit 2; }
case "$max_parallel" in ''|*[!0-9]*|0) echo "ERRO: --max-parallel inválido: '$max_parallel' (inteiro >= 1)" >&2; exit 2 ;; esac
case "$team_timeout" in [0-9]*m) ;; *) echo "ERRO: --team-timeout inválido: '$team_timeout' (formato <N>m, ex.: 90m)" >&2; exit 2 ;; esac
case "$delivery" in pr|push-only) ;; *) echo "ERRO: --delivery inválido: '$delivery'" >&2; exit 2 ;; esac
case "$tail_arg" in *';'*) echo "ERRO: o tail contém ';' (o wt o trata como separador)." >&2; exit 2 ;; esac
[ -n "$base" ] || { echo "ERRO: falta --base (use o BASE do preflight)" >&2; exit 2; }
# O valor vai para a linha de comando do claude de cada aba: só alias conhecido ou ID `claude-*` sem metacaractere.
case "$team_model" in
    ''|sonnet|opus|haiku|fable) ;;
    claude-*) case "$team_model" in *[!A-Za-z0-9._-]*) echo "ERRO: --team-model inválido: '$team_model'" >&2; exit 2 ;; esac ;;
    *) echo "ERRO: --team-model inválido: '$team_model' (use sonnet, opus, haiku, fable ou um ID claude-…)" >&2; exit 2 ;;
esac

[ -n "$project_root" ] || project_root="$(git rev-parse --show-toplevel 2>/dev/null | tr -d '\r')"
[ -n "$project_root" ] && [ -d "$project_root" ] || { echo "ERRO: raiz do projeto não encontrada" >&2; exit 2; }
project_root="$(cd "$project_root" && pwd)"

wave_dir="$project_root/.claude/worktrees/.wave-$run_id"
mkdir -p "$wave_dir" || { echo "ERRO: não consegui criar $wave_dir" >&2; exit 2; }

# --- Trava da onda (PID + run-id). Uma trava órfã de PID morto é sobrescrita e registrada. ---
soft_fails=""
lock="$wave_dir/wave.lock"
if [ -f "$lock" ]; then
    old_pid="$(awk '{ print $1; exit }' "$lock" | tr -d '\r')"
    if is_alive "$old_pid" && [ "$old_pid" != "$$" ]; then
        echo "ERRO: execução concorrente de /implement-and-evaluate-wt para $run_id: PID $old_pid vivo. Espere ou pare-a antes de rodar de novo." >&2
        exit 3
    fi
    soft_fails="trava de onda órfã do PID ${old_pid:-?}; sobrescrita"
fi
printf '%s %s\n' "$$" "$run_id" | write_atomic "$lock"

mkdir -p "$wave_dir/status" "$wave_dir/dispatch"
touch "$wave_dir/created.log"

# --- wave.meta ---
{
    printf 'run_id=%s\n' "$run_id"
    printf 'wave_tag=%s\n' "$wave_tag"
    printf 'started_at=%s\n' "$(now_iso)"
    printf 'max_parallel=%s\n' "$max_parallel"
    printf 'team_timeout=%s\n' "$team_timeout"
    printf 'delivery=%s\n' "$delivery"
    printf 'team_model=%s\n' "$team_model"
    printf 'docs_dir=%s\n' "$docs_dir"
    printf 'progress_path=%s\n' "$progress_path"
    printf 'progress_relpath=%s\n' "$progress_relpath"
    printf 'tail=%s\n' "$tail_arg"
    printf 'base=%s\n' "$base"
    printf 'foundations=%s\n' "$foundations"
    printf 'waits=%s\n' "$waits"
    printf 'signing_key=%s\n' "${WAVE_SIGNING_KEY:-}"
    printf 'gh_config_dir=%s\n' "${GH_CONFIG_DIR:-}"
    printf 'selected_features=%s\n' "$features"
    if [ -n "${WAVE_TEST_META:-}" ]; then
        printf '%s' "$WAVE_TEST_META" | tr ',' '\n'
        printf '\n'
    fi
} | write_atomic "$wave_dir/wave.meta" || { echo "ERRO: não consegui gravar wave.meta" >&2; exit 2; }

# --- queue.txt / waiting.txt ---
: > "$wave_dir/queue.txt.new"
: > "$wave_dir/waiting.txt.new"
for pair in $(printf '%s' "$features" | tr ',' ' '); do
    fid="${pair%%:*}"; slug="${pair#*:}"
    dep=""
    for w in $(printf '%s' "$waits" | tr ',' ' '); do
        [ "${w%%>*}" = "$fid" ] && { dep="${w#*>}"; break; }
    done
    if [ -n "$dep" ]; then printf '%s:%s:%s\n' "$fid" "$slug" "$dep" >> "$wave_dir/waiting.txt.new"
    else printf '%s:%s\n' "$fid" "$slug" >> "$wave_dir/queue.txt.new"; fi
done
mv -f "$wave_dir/queue.txt.new" "$wave_dir/queue.txt"
mv -f "$wave_dir/waiting.txt.new" "$wave_dir/waiting.txt"

# --- Cópia dos scripts (sem link simbólico: no Windows exigiria privilégio) ---
for s in lib.sh preflight.sh team-driver.sh launch-tab.sh wave-tick.sh rollback.sh \
         foundation-done.sh dashboard.sh dashboard-loop.sh; do
    if [ -f "$here/$s" ]; then
        cp -f "$here/$s" "$wave_dir/$s" || { echo "ERRO: falha ao copiar $s" >&2; exit 2; }
        chmod +x "$wave_dir/$s" 2>/dev/null || true
    else
        echo "ERRO: script ausente na skill: $s" >&2; exit 2
    fi
done

[ -n "$soft_fails" ] && printf '%s\n' "$soft_fails" > "$wave_dir/soft-fails.txt"
echo "WAVE_DIR=$wave_dir"
