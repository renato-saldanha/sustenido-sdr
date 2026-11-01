#!/usr/bin/env bash
# team-driver.sh — roda numa aba do Windows Terminal (dentro do Git Bash), uma por equipe.
#
# Responsabilidades:
#   1. Garantir que só UM driver rode por funcionalidade (aba aberta duas vezes não duplica).
#   2. Gravar o status inicial (status=running, driver_pid, phase=spawning) e um heartbeat.
#   3. Entrar no worktree e rodar `claude /implement-and-evaluate F<ID> <tail>` sob `timeout`.
#   4. Quando o claude sair (por qualquer motivo), ler o bloco "Final Verdict" do diário da
#      equipe e gravar o status terminal — SEMPRE com abort_reason quando não for sucesso.
#   5. Esperar um Enter para a aba não sumir antes de o usuário ler a saída final.
#
# Entradas (posicionais):
#   $1 feature_id   ex.: F03       $2 feature_slug  ex.: video-upload
#   $3 wave_dir     ex.: /f/Proj/.claude/worktrees/.wave-2026-05-02T18-02-13Z
#   $4 tail         overrides repassados ao /implement-and-evaluate ("-" ou vazio = nenhum)
#   $5 timeout_s    timeout de relógio em segundos (vazio ou 0 = sem timeout)
#
# Tudo o mais (entrega, chave de assinatura, docs_dir, base) vem do wave.meta: a aba nova do
# Windows Terminal não herda com segurança o ambiente de quem chamou o wt.
#
# O timeout é aplicado aqui, não pela sessão Main: o Windows Terminal não deixa a Main fechar
# uma aba de fora, então o driver mata o claude e grava status=timeout.
#
# Este script nunca liga `set -e` (só -uo pipefail): a leitura "best effort" abaixo (grep/awk
# sem casamento) pode "falhar" sem abortar. Um `trap EXIT` garante que uma saída inesperada
# vire status=aborted com motivo, em vez de deixar o status em `running` para sempre.

set -uo pipefail

feature_id="${1:?falta feature_id}"
feature_slug="${2:?falta feature_slug}"
wave_dir="${3:?falta wave_dir}"
tail_override="${4:-}"
timeout_s="${5:-0}"
[ "$tail_override" = "-" ] && tail_override=""

wave_dir="$(cd "$wave_dir" && pwd)"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"
meta_file="$wave_dir/wave.meta"

status_dir="$wave_dir/status"
status_file="$status_dir/$feature_id.status"
project_root="$(cd "$wave_dir/../../.." && pwd)"
worktree_abspath="$project_root/.claude/worktrees/${feature_id}-${feature_slug}"
branch="feat/${feature_id}-${feature_slug}"
delivery="$(get_meta delivery pr)"
team_model="$(get_meta team_model)"
docs_dir="$(get_meta docs_dir docs)"
base="$(get_meta base main)"
signing_key="$(get_meta signing_key)"
gh_config_dir="$(get_meta gh_config_dir)"
hb_int="$(get_meta hb_interval_s 30)"
finish_grace="$(get_meta finish_grace_s 90)"
watch_int="$(get_meta watch_interval_s 15)"

mkdir -p "$status_dir" "$wave_dir/dispatch"

finalized=0
owns_lock=0
hb_pid=""
watch_pid=""
driver_lock="$wave_dir/dispatch/$feature_id.driver"
started_at="$(now_iso)"

wait_for_enter() {
    echo
    echo "[team-driver] aba mantida para inspeção. Enter (ou feche a aba) quando terminar."
    read -r _ || true
    exit 0
}

cleanup() {
    local rc=$?
    [ -n "$hb_pid" ] && kill "$hb_pid" 2>/dev/null
    [ -n "$watch_pid" ] && kill "$watch_pid" 2>/dev/null
    if [ "$owns_lock" -eq 1 ]; then
        if [ "$finalized" -eq 0 ]; then
            set_fields "$status_file" "last_updated=$(now_iso)" "finished_at=$(now_iso)" \
                "phase=done" "status=aborted" "abort_reason=driver-exited-unexpectedly-rc${rc}"
        fi
        rm -rf "$driver_lock" 2>/dev/null
    fi
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

# --- 1. Um driver por funcionalidade -------------------------------------------------------
if ! mkdir "$driver_lock" 2>/dev/null; then
    other="$(tr -d '\r' < "$driver_lock/pid" 2>/dev/null)"
    if is_alive "$other" && [ "$other" != "$$" ]; then
        echo "[team-driver] $feature_id já está em execução (PID $other); esta aba não fará nada." >&2
        wait_for_enter
    fi
    rm -rf "$driver_lock"
    mkdir "$driver_lock" 2>/dev/null || { echo "[team-driver] não consegui travar $feature_id" >&2; wait_for_enter; }
fi
printf '%s\n' "$$" > "$driver_lock/pid"
owns_lock=1

write_running() { # write_running <phase>
    set_fields "$status_file" \
        "feature_id=$feature_id" "feature_slug=$feature_slug" "worktree=$worktree_abspath" \
        "branch=$branch" "driver_pid=$$" "started_at=$started_at" \
        "last_updated=$(now_iso)" "phase=$1" "status=running"
}

abort_now() { # abort_now <abort_reason> <mensagem>
    set_fields "$status_file" \
        "feature_id=$feature_id" "feature_slug=$feature_slug" "worktree=$worktree_abspath" \
        "branch=$branch" "started_at=$started_at" "last_updated=$(now_iso)" \
        "finished_at=$(now_iso)" "phase=done" "status=aborted" "abort_reason=$1"
    finalized=1
    echo "[team-driver] FATAL: $2" >&2
    wait_for_enter
}

: > "$status_dir/$feature_id.start"   # marcador: só vale diário mais novo que ele
rm -f "$status_file"
write_running spawning

if [ ! -d "$worktree_abspath" ]; then
    abort_now "worktree-missing" "worktree não encontrado em $worktree_abspath"
fi
cd "$worktree_abspath" || abort_now "worktree-inacessivel" "não consegui entrar em $worktree_abspath"

# --- 2. Ambiente da equipe (vem do wave.meta, nunca do ambiente herdado) --------------------
if [ -n "$signing_key" ]; then
    if [ -f "$signing_key" ]; then
        # Chave dedicada só para esta equipe, por variável de ambiente: não altera o
        # `user.signingkey` que o dono usa nos commits dele.
        export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=user.signingkey GIT_CONFIG_VALUE_0="$(cygpath -m "$signing_key" 2>/dev/null || printf '%s' "$signing_key")"
    else
        abort_now "signing-key-missing" "chave de assinatura ausente em $signing_key (WAVE_SIGNING_KEY)"
    fi
fi
[ -n "$gh_config_dir" ] && export GH_CONFIG_DIR="$gh_config_dir"

ie_input="$feature_id"
[ -n "$tail_override" ] && ie_input="$ie_input $tail_override"
# push-only: a equipe sobe a branch mas NÃO abre PR (o preflight garantiu que o override existe).
[ "$delivery" = "push-only" ] && ie_input="$ie_input no pr"
# Modelo da sessão da aba (opcional; vem do wave.meta). Vazio = padrão da CLI/settings do usuário.
claude_model_args=()
[ -n "$team_model" ] && claude_model_args=(--model "$team_model")

write_running running

# --- 3. Heartbeat: prova de vida para o wave-tick (o kill -0 sozinho pode errar no Windows) --
hb_file="$status_dir/$feature_id.hb"
driver_pid=$$
(
    while kill -0 "$driver_pid" 2>/dev/null; do
        : > "$hb_file"
        sleep "$hb_int"
    done
) >/dev/null 2>&1 &
hb_pid=$!

# --- 3b. Vigia -------------------------------------------------------------------------------
# O claude interativo NÃO sai sozinho ao fim do /implement-and-evaluate: ele volta ao prompt e
# espera a próxima entrada. Sem isto, uma equipe que já terminou ficaria `running` até o timeout.
# O vigia espera o bloco `## Final Verdict` DESTE diário (mais novo que o início), dá `finish_grace`
# segundos para o claude terminar o relatório e então encerra o claude (via `timeout`, que
# derruba o filho nativo). O claude_exit resultante não vira timeout: o driver só aceita
# timeout se o relógio realmente estourou.
feature_docs="${docs_dir}/${feature_id}-${feature_slug}"
start_marker="$status_dir/$feature_id.start"
watch_flag="$status_dir/$feature_id.watch"
rm -f "$watch_flag"
(
    while kill -0 "$driver_pid" 2>/dev/null; do
        sleep "$watch_int"
        j="$(run_journal "$feature_docs" "$start_marker")"
        [ -n "$j" ] || continue
        v="$(journal_verdict "$j")"
        [ -n "${v%%|*}" ] || continue
        sleep "$finish_grace"
        kill -0 "$driver_pid" 2>/dev/null || exit 0
        tp="$(ps -ef 2>/dev/null | awk -v p="$driver_pid" '$3 == p && $NF ~ /(timeout|claude)(\.exe)?$/ { print $2; exit }')"
        [ -n "$tp" ] || exit 0
        printf 'ended_by=watcher\nverdict=%s\n' "${v%%|*}" > "$watch_flag"
        kill -TERM "$tp" 2>/dev/null
        sleep 20
        kill -KILL "$tp" 2>/dev/null
        exit 0
    done
) >/dev/null 2>&1 &
watch_pid=$!

# --- 4. claude interativo nesta aba, para o usuário acompanhar ------------------------------
# --dangerously-skip-permissions é intencional dentro do worktree (a onda consentiu execução
# autônoma). `--foreground` mantém o claude no TTY da aba; `-k 30` mata de vez se ignorar o TERM.
SECONDS=0
if [ "$timeout_s" -gt 0 ] 2>/dev/null; then
    timeout --foreground -k 30 "$timeout_s" \
        claude --dangerously-skip-permissions ${claude_model_args[@]+"${claude_model_args[@]}"} "/implement-and-evaluate $ie_input"
else
    claude --dangerously-skip-permissions ${claude_model_args[@]+"${claude_model_args[@]}"} "/implement-and-evaluate $ie_input"
fi
claude_exit=$?
elapsed_s=$SECONDS

# --- 5. Lê o bloco Final Verdict do diário desta execução -----------------------------------
finished_at="$(now_iso)"
journal=""
status_value="aborted"
abort_reason=""
pr_url=""
cycles=""

journal="$(run_journal "$feature_docs" "$start_marker")"

if [ -n "$journal" ] && [ -f "$journal" ]; then
    IFS='|' read -r fv_status cycles pr_url <<< "$(journal_verdict "$journal")"
    if [ -n "$fv_status" ]; then
        status_value="$fv_status"
    else
        status_value="aborted"
        abort_reason="journal-missing-final-verdict"
    fi
else
    abort_reason="journal-not-found"
fi

# O timeout vale mesmo que o diário traga um veredito: a equipe foi interrompida.
if { [ "$claude_exit" -eq 124 ] || [ "$claude_exit" -eq 137 ]; } \
    && [ "$timeout_s" -gt 0 ] 2>/dev/null && [ "$elapsed_s" -ge $(( timeout_s - 5 )) ]; then
    status_value="timeout"
    abort_reason="timeout-${timeout_s}s"
elif [ "$status_value" = "aborted" ] && [ -z "$abort_reason" ]; then
    abort_reason="claude-exit-${claude_exit}"
elif [ "$status_value" = "aborted" ] && [ "$claude_exit" -ne 0 ]; then
    abort_reason="${abort_reason};claude-exit-${claude_exit}"
fi

# --- 6. Estado da entrega (best effort; nunca muda o veredito) ------------------------------
commits="$(timeout -k 5 30 git rev-list --count "$base..HEAD" 2>/dev/null | tr -d '\r')"
pushed="no"
if timeout -k 5 40 git ls-remote --heads origin "$branch" 2>/dev/null | grep -q .; then pushed="yes"; fi

pr_warning=""
if [ "$delivery" = "pr" ] && [ "$status_value" = "success" ]; then
    if [ -z "$pr_url" ] && command -v gh >/dev/null 2>&1; then
        pr_url="$(timeout -k 5 40 gh pr list --head "$branch" --json url -q '.[0].url' 2>/dev/null | tr -d '\r')"
    fi
    [ -n "$pr_url" ] || pr_warning="pr-nao-aberta"
fi
push_warning=""
if [ "$status_value" = "success" ] && [ "$pushed" != "yes" ]; then push_warning="branch-nao-enviada"; fi

# --- 7. Gravação final ----------------------------------------------------------------------
fields=(
    "feature_id=$feature_id" "feature_slug=$feature_slug" "worktree=$worktree_abspath"
    "branch=$branch" "started_at=$started_at" "last_updated=$finished_at"
    "finished_at=$finished_at" "phase=done" "status=$status_value"
    "claude_exit=$claude_exit" "elapsed_s=$elapsed_s" "delivery=$delivery"
    "commits=${commits:-0}" "pushed=$pushed"
)
[ -n "$team_model" ]   && fields+=("team_model=$team_model")
[ -n "$cycles" ]       && fields+=("cycles=$cycles")
[ -n "$journal" ]      && fields+=("journal=$journal")
[ -n "$pr_url" ]       && fields+=("pr_url=$pr_url")
[ -n "$abort_reason" ] && fields+=("abort_reason=$abort_reason")
[ -n "$pr_warning" ]   && fields+=("pr_warning=$pr_warning")
[ -n "$push_warning" ] && fields+=("push_warning=$push_warning")
[ -f "$watch_flag" ] && fields+=("ended_by=watcher")

if printf '%s\n' "${fields[@]}" | write_atomic "$status_file"; then
    finalized=1
else
    echo "[team-driver] ERRO: não consegui gravar o status final; o wave-tick marcará a equipe como aborted." >&2
fi

echo
echo "[team-driver] $feature_id status terminal: $status_value${abort_reason:+ ($abort_reason)}"
[ -n "$pr_url" ] && echo "[team-driver] PR: $pr_url"
wait_for_enter
