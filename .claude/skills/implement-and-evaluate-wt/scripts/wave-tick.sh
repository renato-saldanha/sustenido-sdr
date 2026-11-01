#!/usr/bin/env bash
# wave-tick.sh — um tick de vida curta da onda. A Main o chama no despacho inicial e depois a
# cada ~300 s (Monitor ou ScheduleWakeup); nunca fica bloqueada esperando as equipes. Também pode
# ser rodado à mão para RETOMAR uma onda depois de fechar a sessão Main: é idempotente.
#
# O que faz, nesta ordem:
#   0. Pega a trava do tick (dois ticks simultâneos não duplicam worktrees nem abas).
#   1. Equipes `running` cujo driver morreu E cujo heartbeat envelheceu viram `aborted`
#      (abort_reason=crashed-without-status). Equipes despachadas cuja aba nunca gravou status
#      viram `aborted` (abort_reason=tab-did-not-start). O timeout de relógio é do team-driver.sh.
#   2. Funcionalidades em waiting.txt cuja Fundação está `done` em <base> passam para queue.txt.
#   3. Despacha da fila até max_parallel (Fundações são sequenciais): cria o worktree a partir de
#      <base> (registrando em created.log), trava o despacho e abre a aba com launch-tab.sh.
#   4. Imprime uma linha de totais e, se a onda acabou, ALL_DONE.
#
# Uso: wave-tick.sh <wave_dir>
# Saída (stdout): TICK_BUSY | RUNNING=… QUEUED=… WAITING=… SPAWNED=… TOTAL=… [ALL_DONE]
# Códigos: 0 ok · 1 erro de despacho (já tratado: o que não tinha trabalho foi desfeito) · 2 uso.
# Arquivos: wave.meta, queue.txt (F<ID>:<slug>), waiting.txt (F<ID>:<slug>:F<DEP>),
#           status/*.status, dispatch/<F-ID>.lock/, created.log, soft-fails.txt

set -uo pipefail

wave_dir="${1:?uso: wave-tick.sh <wave_dir>}"
wave_dir="$(cd "$wave_dir" && pwd)"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"

meta_file="$wave_dir/wave.meta"
[ -f "$meta_file" ] || { echo "ERRO: wave.meta ausente em $wave_dir" >&2; exit 2; }
project_root="$(cd "$wave_dir/../../.." && pwd)"
status_dir="$wave_dir/status"
dispatch_dir="$wave_dir/dispatch"
queue="$wave_dir/queue.txt"
waiting="$wave_dir/waiting.txt"
mkdir -p "$status_dir" "$dispatch_dir"
touch "$queue" "$waiting" "$wave_dir/created.log"

max_parallel="$(get_meta max_parallel 3)"
base="$(get_meta base main)"
progress_relpath="$(get_meta progress_relpath)"
foundations="$(get_meta foundations)"
start_grace="$(get_meta start_grace_s 120)"
hb_stale="$(get_meta hb_stale_s 150)"
selected_total="$(get_meta selected_features | tr ',' '\n' | grep -c .)"
selected_total="${selected_total:-0}"

# ---------------------------------------------------------------------------------------------
# 0. Trava do tick
# ---------------------------------------------------------------------------------------------
tick_lock="$wave_dir/.tick.lock"
acquire_tick_lock() {
    local other="" i
    if mkdir "$tick_lock" 2>/dev/null; then printf '%s\n' "$$" > "$tick_lock/pid"; return 0; fi
    for i in 1 2 3 4 5 6; do
        other="$(tr -d '\r' < "$tick_lock/pid" 2>/dev/null)"
        [ -n "$other" ] && break
        sleep 0.2
    done
    if [ -z "$other" ]; then
        # Quem pegou a trava ainda não gravou o PID: se a trava é recente, está ocupada.
        [ "$(file_age_s "$tick_lock")" -lt 30 ] && return 1
    elif is_alive "$other" && [ "$other" != "$$" ]; then
        return 1
    fi
    rm -rf "$tick_lock"
    mkdir "$tick_lock" 2>/dev/null || return 1
    printf '%s\n' "$$" > "$tick_lock/pid"
    return 0
}
if ! acquire_tick_lock; then echo "TICK_BUSY"; exit 0; fi
trap 'rm -rf "$tick_lock"' EXIT

softfail() { printf '%s\n' "$1" >> "$wave_dir/soft-fails.txt"; echo "AVISO: $1" >&2; }

# ---------------------------------------------------------------------------------------------
# Ajudantes
# ---------------------------------------------------------------------------------------------
# IDs das equipes em andamento: despachadas sem status ainda (aba subindo) ou `running`.
inflight_ids() {
    local d f fid st
    {
        for d in "$dispatch_dir"/*.lock; do
            [ -d "$d" ] || continue
            fid="$(basename "$d" .lock)"
            st="$(get_field "$status_dir/$fid.status" status)"
            if [ -z "$st" ] || [ "$st" = "running" ]; then echo "$fid"; fi
        done
        for f in "$status_dir"/*.status; do
            [ -f "$f" ] || continue
            [ "$(get_field "$f" status)" = "running" ] && basename "$f" .status
        done
    } | sort -u
}
count_inflight() { inflight_ids | grep -c . ; }

is_foundation() { case ",$foundations," in *",$1,"*) return 0;; esac; return 1; }
foundation_running() {
    local id
    for id in $(inflight_ids); do is_foundation "$id" && return 0; done
    return 1
}

remove_from_queue() { grep -vxF "$1" "$queue" | write_atomic "$queue"; }

write_aborted() { # write_aborted <fid> <slug> <abort_reason>
    local now; now="$(now_iso)"
    printf '%s\n' \
        "feature_id=$1" "feature_slug=$2" \
        "worktree=$project_root/.claude/worktrees/$1-$2" "branch=feat/$1-$2" \
        "started_at=$now" "last_updated=$now" "finished_at=$now" \
        "phase=done" "status=aborted" "abort_reason=$3" | write_atomic "$status_dir/$1.status"
}

# fail_team: marca a equipe como aborted (com motivo), tira da fila e desfaz o que for seguro.
fail_team() { # fail_team <fid> <slug> <abort_reason>
    write_aborted "$1" "$2" "$3"
    remove_from_queue "$1:$2"
    "$here/rollback.sh" "$wave_dir" --feature "$1" >&2 || true
}

# Falha sistêmica (git worktree add ou wt): se nada está rodando, desfaz TUDO que a onda criou.
systemic_fail() { # systemic_fail <fid> <slug> <abort_reason>
    fail_team "$1" "$2" "$3"
    if [ "$(count_inflight)" -eq 0 ]; then
        "$here/rollback.sh" "$wave_dir" --all >&2 || true
        echo "ERRO: $3 em $1. Nada estava em execução: tudo o que esta onda criou e não tinha trabalho foi desfeito." >&2
    else
        echo "ERRO: $3 em $1. As demais equipes seguem; $1 ficou aborted ($3)." >&2
    fi
    exit 1
}

# ---------------------------------------------------------------------------------------------
# 1. Drivers mortos e abas que nunca subiram
# ---------------------------------------------------------------------------------------------
for sf in "$status_dir"/*.status; do
    [ -f "$sf" ] || continue
    [ "$(get_field "$sf" status)" = "running" ] || continue
    fid="$(basename "$sf" .status)"
    is_alive "$(get_field "$sf" driver_pid)" && continue
    # O kill -0 pode errar no Windows: só vale a morte se o heartbeat também envelheceu.
    [ "$(file_age_s "$status_dir/$fid.hb")" -lt "$hb_stale" ] && continue
    # Relê: o driver pode ter gravado o terminal entre a listagem e agora.
    [ "$(get_field "$sf" status)" = "running" ] || continue
    # A aba pode ter sido fechada DEPOIS de a equipe terminar (o claude interativo fica no
    # prompt). Se o diário desta execução já tem o veredito, o resultado real vale mais que
    # "caiu": recupere-o. Só sem veredito é que a equipe vira aborted/crashed-without-status.
    rwt="$(get_field "$sf" worktree)"; rslug="$(get_field "$sf" feature_slug)"; rbranch="$(get_field "$sf" branch)"
    rj="$(run_journal "$rwt/$(get_meta docs_dir docs)/${fid}-${rslug}" "$status_dir/$fid.start")"
    rv=""; [ -n "$rj" ] && rv="$(journal_verdict "$rj")"
    if [ -n "${rv%%|*}" ]; then
        IFS='|' read -r rs rcy rpr <<< "$rv"
        rcommits="$(timeout -k 5 30 git -C "$rwt" rev-list --count "$(get_meta base main)..HEAD" 2>/dev/null | tr -d '\r')"
        rpushed="no"
        timeout -k 5 40 git -C "$rwt" ls-remote --heads origin "$rbranch" 2>/dev/null | grep -q . && rpushed="yes"
        rfields=("last_updated=$(now_iso)" "finished_at=$(now_iso)" "phase=done" "status=$rs"
                 "journal=$rj" "recovered_from_journal=yes" "commits=${rcommits:-0}" "pushed=$rpushed")
        [ -n "$rcy" ] && rfields+=("cycles=$rcy")
        [ -n "$rpr" ] && rfields+=("pr_url=$rpr")
        [ "$rs" = "success" ] || rfields+=("abort_reason=verdict-${rs};driver-ended-before-recording")
        [ "$rs" = "success" ] && [ "$rpushed" != "yes" ] && rfields+=("push_warning=branch-nao-enviada")
        [ "$rs" = "success" ] && [ -z "$rpr" ] && [ "$(get_meta delivery pr)" = "pr" ] && rfields+=("pr_warning=pr-nao-aberta")
        set_fields "$sf" "${rfields[@]}"
        continue
    fi
    set_fields "$sf" "last_updated=$(now_iso)" "finished_at=$(now_iso)" "phase=done" \
        "status=aborted" "abort_reason=crashed-without-status"
done

now_s="$(date -u +%s)"
for d in "$dispatch_dir"/*.lock; do
    [ -d "$d" ] || continue
    fid="$(basename "$d" .lock)"
    [ -f "$status_dir/$fid.status" ] && continue
    at="$(tr -d '\r' < "$d/at" 2>/dev/null)"
    age=$(( now_s - $(to_epoch "$at") ))
    if [ "$age" -gt "$start_grace" ]; then
        write_aborted "$fid" "$(tr -d '\r' < "$d/slug" 2>/dev/null)" "tab-did-not-start"
    fi
done

# ---------------------------------------------------------------------------------------------
# 2. Promove as que esperavam uma Fundação
# ---------------------------------------------------------------------------------------------
while IFS=: read -r -u 4 fid slug dep; do
    fid="$(printf '%s' "$fid" | tr -d '\r')"
    [ -n "$fid" ] || continue
    if "$here/foundation-done.sh" "$base" "$progress_relpath" "$dep" "$project_root" < /dev/null; then
        printf '%s:%s\n' "$fid" "$slug" >> "$queue"
        grep -vxF "$fid:$slug:$dep" "$waiting" | write_atomic "$waiting"
    fi
done 4< "$waiting"

# ---------------------------------------------------------------------------------------------
# 3. Despacha da fila
# ---------------------------------------------------------------------------------------------
pick_next() {
    local line id
    while IFS= read -r -u 5 line; do
        line="$(printf '%s' "$line" | tr -d '\r')"
        [ -n "$line" ] || continue
        id="${line%%:*}"
        if is_foundation "$id" && foundation_running; then continue; fi
        printf '%s\n' "$line"
        return 0
    done 5< "$queue"
}

while [ "$(count_inflight)" -lt "$max_parallel" ] && [ -s "$queue" ]; do
    line="$(pick_next)"
    [ -n "$line" ] || break
    fid="${line%%:*}"; slug="${line#*:}"

    # Já despachada (tick repetido, retomada, aba duplicada): só tira da fila.
    if [ -d "$dispatch_dir/$fid.lock" ] || [ -f "$status_dir/$fid.status" ]; then
        remove_from_queue "$line"
        echo "$fid já despachada; ignorada na fila." >&2
        continue
    fi

    wt_path="$project_root/.claude/worktrees/${fid}-${slug}"
    branch="feat/${fid}-${slug}"
    rec="worktree|$wt_path|$branch|$fid"
    in_log=0
    grep -qxF "$rec" "$wave_dir/created.log" 2>/dev/null && in_log=1
    git -C "$project_root" worktree prune >/dev/null 2>&1
    branch_exists=0
    git -C "$project_root" rev-parse --verify --quiet "refs/heads/$branch" >/dev/null 2>&1 && branch_exists=1

    if [ -d "$wt_path" ]; then
        if [ "$in_log" -eq 0 ]; then
            softfail "$fid: worktree $wt_path já existia antes da onda; equipe não despachada (não vou apagar nem reutilizar trabalho alheio)."
            fail_team "$fid" "$slug" "preexisting-worktree"
            continue
        fi
        # Retomada: worktree criado por esta onda num tick anterior; reutiliza.
    else
        if [ "$branch_exists" -eq 1 ] && [ "$in_log" -eq 0 ]; then
            softfail "$fid: a branch $branch já existia antes da onda; equipe não despachada (não vou sobrescrevê-la)."
            fail_team "$fid" "$slug" "preexisting-branch"
            continue
        fi
        # Registra ANTES de criar: rollback sabe o que é nosso mesmo se o tick cair no meio.
        [ "$in_log" -eq 1 ] || log_created "$wave_dir" "$rec"
        if [ "$branch_exists" -eq 1 ]; then
            git -c core.longpaths=true -C "$project_root" worktree add "$wt_path" "$branch" >&2
        else
            git -c core.longpaths=true -C "$project_root" worktree add -b "$branch" "$wt_path" "$base" >&2
        fi
        rc=$?
        if [ "$rc" -ne 0 ]; then
            systemic_fail "$fid" "$slug" "git-worktree-add-failed-rc$rc"
        fi
    fi

    # Trava o despacho ANTES de abrir a aba: um tick que caia depois daqui nunca duplica a aba.
    if ! mkdir "$dispatch_dir/$fid.lock" 2>/dev/null; then
        remove_from_queue "$line"; continue
    fi
    now_iso > "$dispatch_dir/$fid.lock/at"
    printf '%s\n' "$slug" > "$dispatch_dir/$fid.lock/slug"
    remove_from_queue "$line"

    "$here/launch-tab.sh" "$wave_dir" team "$fid" "$slug" >&2
    rc=$?
    if [ "$rc" -ne 0 ]; then
        systemic_fail "$fid" "$slug" "wt-failed-rc$rc"
    fi
done

# ---------------------------------------------------------------------------------------------
# 4. Totais e condição de término
# ---------------------------------------------------------------------------------------------
queued="$(grep -c . "$queue" 2>/dev/null)"; queued="${queued:-0}"
waiting_n="$(grep -c . "$waiting" 2>/dev/null)"; waiting_n="${waiting_n:-0}"
running="$(count_inflight)"
spawned="$(ls "$status_dir"/*.status 2>/dev/null | grep -c .)"; spawned="${spawned:-0}"
echo "RUNNING=$running QUEUED=$queued WAITING=$waiting_n SPAWNED=$spawned TOTAL=$selected_total"
# O que sobrar em waiting.txt não começa sem o dono integrar a Fundação: não segura a onda.
# Equipes recém-despachadas ainda sem status contam como `running`, então não fecham cedo.
if [ "$queued" -eq 0 ] && [ "$running" -eq 0 ] && [ $((spawned + waiting_n)) -ge "$selected_total" ]; then
    echo "ALL_DONE"
fi
exit 0
