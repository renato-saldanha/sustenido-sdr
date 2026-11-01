#!/usr/bin/env bash
# dashboard.sh — renderiza a tabela de estado da onda. Roda em laço (dashboard-loop.sh) na aba 0
# da janela do Windows Terminal da onda.
#
# Lê:
#   - $1/wave.meta               (metadados da onda)
#   - $1/status/*.status         (status por equipe, gravado pelo team-driver / wave-tick)
#   - $1/dispatch/*.lock         (equipes despachadas cuja aba ainda não gravou status)
#   - <worktree>/<docs>/F<ID>-<slug>/orchestration-*.md  (diário: ciclo e contagens ao vivo)
#
# Uso: dashboard.sh <wave_dir>

set -uo pipefail
wave_dir="${1:?uso: dashboard.sh <wave_dir>}"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"

meta_file="$wave_dir/wave.meta"
status_dir="$wave_dir/status"
dispatch_dir="$wave_dir/dispatch"

[ -f "$meta_file" ] || { echo "sem wave.meta em $meta_file"; exit 0; }

run_id="$(get_meta run_id)"
wave_tag="$(get_meta wave_tag)"
started_at="$(get_meta started_at)"
max_parallel="$(get_meta max_parallel)"
team_timeout="$(get_meta team_timeout)"
delivery="$(get_meta delivery pr)"
docs_dir="$(get_meta docs_dir docs)"
selected="$(get_meta selected_features)"

elapsed_s=$(( $(date -u +%s) - $(to_epoch "$started_at") ))
[ "$elapsed_s" -lt 0 ] && elapsed_s=0
printf 'Onda %s — run %s\n' "$wave_tag" "$run_id"
printf 'Início: %s · decorrido: %dh%02dm · max-parallel=%s · team-timeout=%s · entrega=%s\n\n' \
    "$started_at" $(( elapsed_s / 3600 )) $(( (elapsed_s % 3600) / 60 )) "$max_parallel" "$team_timeout" "$delivery"

fmt='%-5s  %-20s  %-12s  %-5s  %-10s  %-8s  %s\n'
# shellcheck disable=SC2059
printf "$fmt" "ID" "Slug" "Fase" "Ciclo" "P/F/B/M" "Decorr." "Status"
printf '%s\n' "$(printf '%.0s-' {1..100})"

IFS=',' read -r -a pairs <<< "$selected"
done_count=0; running_count=0
for pair in "${pairs[@]}"; do
    pair_trim="$(printf '%s' "$pair" | tr -d ' \r')"
    [ -n "$pair_trim" ] || continue
    fid="${pair_trim%%:*}"
    pair_slug="${pair_trim#*:}"
    [ "$pair_slug" = "$pair_trim" ] && pair_slug=""
    sf="$status_dir/$fid.status"

    if [ ! -f "$sf" ]; then
        if [ -d "$dispatch_dir/$fid.lock" ]; then
            running_count=$((running_count + 1))
            # shellcheck disable=SC2059
            printf "$fmt" "$fid" "${pair_slug:-—}" "—" "—" "—" "—" "◌ abrindo aba"
        else
            # shellcheck disable=SC2059
            printf "$fmt" "$fid" "${pair_slug:-(pendente)}" "—" "—" "—" "—" "na fila"
        fi
        continue
    fi

    feat_slug="$(get_field "$sf" feature_slug)"; [ -n "$feat_slug" ] || feat_slug="$pair_slug"
    started="$(get_field "$sf" started_at)"
    finished="$(get_field "$sf" finished_at)"
    phase="$(get_field "$sf" phase)"
    status="$(get_field "$sf" status)"
    pr_url="$(get_field "$sf" pr_url)"
    journal="$(get_field "$sf" journal)"
    worktree="$(get_field "$sf" worktree)"
    abort_reason="$(get_field "$sf" abort_reason)"

    cycle_str="—"; items_str="—/—/—/—"; live_phase="$phase"
    if [ -z "$journal" ] && [ -n "$worktree" ] && [ -d "$worktree/$docs_dir/${fid}-${feat_slug}" ]; then
        journal="$(ls -1t "$worktree/$docs_dir/${fid}-${feat_slug}"/orchestration-*.md 2>/dev/null | head -n1)"
    fi
    case "$journal" in /*|?:*) ;; *) [ -n "$journal" ] && [ -n "$worktree" ] && journal="$worktree/$journal" ;; esac
    if [ -n "$journal" ] && [ -f "$journal" ]; then
        last_row="$(tr -d '\r' < "$journal" | awk '
            /^## Cycle Log/ { in_log=1; next }
            in_log && /^## / { exit }
            in_log && /^\| *[0-9]+ *\|/ { last=$0 }
            END { print last }')"
        if [ -n "$last_row" ]; then
            cycle_str="$(echo "$last_row" | awk -F'|' '{ gsub(/ /,"",$2); print $2 }')"
            live_phase="$(echo "$last_row" | awk -F'|' '{ gsub(/^ +| +$/,"",$3); print $3 }')"
            counts_cell="$(echo "$last_row" | awk -F'|' '{ print $5 }')"
            p="$(echo "$counts_cell" | grep -oE 'P=[0-9]+' | head -n1 | cut -d= -f2)"
            f="$(echo "$counts_cell" | grep -oE 'F=[0-9]+' | head -n1 | cut -d= -f2)"
            b="$(echo "$counts_cell" | grep -oE 'B=[0-9]+' | head -n1 | cut -d= -f2)"
            m="$(echo "$counts_cell" | grep -oE 'M=[0-9]+' | head -n1 | cut -d= -f2)"
            items_str="${p:-—}/${f:-—}/${b:-—}/${m:-—}"
        fi
    fi

    if [ -n "$started" ]; then
        end_ref="${finished:-$(now_iso)}"
        diff=$(( $(to_epoch "$end_ref") - $(to_epoch "$started") ))
        [ "$diff" -lt 0 ] && diff=0
        elapsed_team="$(printf '%dh%02dm' $(( diff / 3600 )) $(( (diff % 3600) / 60 )))"
    else
        elapsed_team="—"
    fi

    case "$status" in
        success)               marker="✓ success" ;;
        human-review-required) marker="⚠ human-review-required" ;;
        manual-pending)        marker="⚠ manual-pending" ;;
        stuck)                 marker="✗ stuck" ;;
        exhausted)             marker="✗ exhausted" ;;
        aborted)               marker="✗ aborted" ;;
        pr-blocked)            marker="✗ pr-blocked" ;;
        timeout)               marker="✗ timeout" ;;
        running)               marker="● running" ;;
        *)                     marker="? ${status:-sem status}" ;;
    esac
    [ -n "$abort_reason" ] && marker="$marker [$abort_reason]"
    [ -n "$pr_url" ] && marker="$marker ($pr_url)"
    [ -n "$(get_field "$sf" pr_warning)" ] && marker="$marker ⚠ sem PR"

    if is_terminal_status "$status"; then done_count=$((done_count + 1))
    elif [ "$status" = "running" ]; then running_count=$((running_count + 1)); fi

    # shellcheck disable=SC2059
    printf "$fmt" "$fid" "${feat_slug:-—}" "${live_phase:-—}" "$cycle_str" "$items_str" "$elapsed_team" "$marker"
done

echo
total="${#pairs[@]}"
queued=$(( total - done_count - running_count ))
[ "$queued" -lt 0 ] && queued=0
waiting_n="$(grep -c . "$wave_dir/waiting.txt" 2>/dev/null)"
printf 'Totais: %s concluídas · %s em execução · %s na fila/aguardando · %s no total\n' \
    "$done_count" "$running_count" "$queued" "$total"
[ "${waiting_n:-0}" -gt 0 ] && printf '(%s aguardando uma Fundação ficar done na base)\n' "$waiting_n"
exit 0
