#!/usr/bin/env bash
# lib.sh — funções comuns dos scripts da onda. Não é executado: faça `. "$here/lib.sh"`.
#
# Garantias que todos os scripts herdam daqui:
#   - leitura tolerante a CRLF (todo valor lido passa por `tr -d '\r'`);
#   - escrita atômica de arquivos de estado (arquivo temporário + mv, com nova tentativa:
#     no Windows o mv falha por instantes se outro processo estiver lendo o destino);
#   - relógio em UTC ISO-8601 e conversão para epoch que não depende de BSD/GNU.

# Status terminais de uma equipe (o mesmo vocabulário do /implement-and-evaluate, mais `timeout`).
WAVE_TERMINAL_RE='^(success|human-review-required|manual-pending|stuck|exhausted|aborted|pr-blocked|timeout)$'

now_iso() { date -u +"%Y-%m-%dT%H:%M:%SZ"; }

# ISO-8601 UTC -> epoch. GNU date primeiro, BSD como alternativa; 0 se não der para interpretar.
to_epoch() {
    local e
    e="$(date -u -d "$1" +%s 2>/dev/null)" || e=""
    [ -n "$e" ] || e="$(date -u -j -f "%Y-%m-%dT%H:%M:%SZ" "$1" +%s 2>/dev/null)" || e=""
    echo "${e:-0}"
}

# get_field <arquivo chave=valor> <chave>  -> valor (vazio se não existir)
get_field() {
    [ -f "$1" ] || return 0
    awk -F= -v k="$2" '$1==k { sub(/^[^=]+=/, ""); print; exit }' "$1" 2>/dev/null | tr -d '\r'
}

# get_meta <chave> [padrão]   (exige a variável $meta_file)
get_meta() {
    local v
    v="$(get_field "$meta_file" "$1")"
    if [ -n "$v" ]; then printf '%s\n' "$v"; else printf '%s\n' "${2:-}"; fi
}

# write_atomic <destino>   (conteúdo pela entrada padrão)
write_atomic() {
    local dest="$1" tmp="$1.tmp.$$" i
    if ! cat > "$tmp"; then rm -f "$tmp"; return 1; fi
    for i in 1 2 3 4 5 6 7 8; do
        mv -f "$tmp" "$dest" 2>/dev/null && return 0
        sleep 0.25
    done
    rm -f "$tmp"
    return 1
}

# set_fields <arquivo> chave=valor...  — substitui/acrescenta campos preservando os demais.
set_fields() {
    local f="$1"; shift
    local keys="" kv
    for kv in "$@"; do keys="$keys ${kv%%=*}"; done
    {
        if [ -f "$f" ]; then
            tr -d '\r' < "$f" | awk -v keys="$keys" '
                BEGIN { n = split(keys, a, " "); for (i = 1; i <= n; i++) skip[a[i]] = 1 }
                { split($0, p, "="); if (!(p[1] in skip)) print }'
        fi
        printf '%s\n' "$@"
    } | write_atomic "$f"
}

is_alive() { [ -n "${1:-}" ] && kill -0 "$1" 2>/dev/null; }

# file_age_s <arquivo>  -> segundos desde a última modificação (999999 se não existir)
file_age_s() {
    local m
    [ -e "$1" ] || { echo 999999; return 0; }
    m="$(stat -c %Y "$1" 2>/dev/null)" || { echo 999999; return 0; }
    echo $(( $(date -u +%s) - m ))
}

is_terminal_status() { printf '%s' "${1:-}" | grep -qE "$WAVE_TERMINAL_RE"; }

# run_journal <pasta docs da funcionalidade> <marcador de início>
#   -> caminho do diário mais novo que o marcador (o desta execução); vazio se não houver.
run_journal() {
    local f
    [ -d "$1" ] || return 0
    # `while read` e não `for f in $(ls ...)`: o caminho pode ter espaços (comum no Windows).
    while IFS= read -r f; do
        [ -n "$f" ] || continue
        if [ "$f" -nt "$2" ]; then printf '%s\n' "$f"; return 0; fi
    done < <(ls -1t "$1"/orchestration-*.md 2>/dev/null)
}

# journal_verdict <diário>  -> "status|ciclos|url_da_pr"
#   status vazio = o diário ainda não tem um bloco `## Final Verdict` com status válido.
journal_verdict() {
    local j="$1" st cy pr
    [ -f "$j" ] || return 0
    st="$(awk '
        /^## Final Verdict/ { in_fv = 1; next }
        in_fv && /^\*\*Status:\*\*/ {
            sub(/^\*\*Status:\*\*[[:space:]]*/, ""); gsub(/`/, ""); gsub(/\r/, ""); print; exit
        }' "$j")"
    case "$st" in
        success|human-review-required|manual-pending|stuck|exhausted|aborted|pr-blocked) ;;
        *) st="" ;;
    esac
    cy="$(awk '
        /^\*\*Total cycles:\*\*/ {
            sub(/^\*\*Total cycles:\*\*[[:space:]]*/, ""); gsub(/`/, ""); gsub(/\r/, ""); print $1; exit
        }' "$j")"
    pr="$( { grep -oE 'https://github\.com/[^[:space:]]+/pull/[0-9]+' "$j" || true; } | tail -n1)"
    printf '%s|%s|%s\n' "$st" "$cy" "$pr"
}

# child_pids <pid>  -> PIDs (MSYS) dos filhos diretos. O `ps` do Git Bash não mostra os
# argumentos, só o executável, por isso a busca é pelo PID do pai.
child_pids() {
    ps -ef 2>/dev/null | awk -v p="$1" '$3 == p { print $2 }'
}

# log_created <wave_dir> <worktree|caminho|branch|F-ID>  — registro do que ESTA execução criou.
log_created() { printf '%s\n' "$2" >> "$1/created.log"; }

# python utilizável (o `python3` do Windows pode ser o atalho da Microsoft Store, que não roda).
find_python() {
    local cand
    for cand in ${WAVE_PYTHON_CANDIDATES:-python python3}; do
        if command -v "$cand" >/dev/null 2>&1 \
            && timeout -k 5 15 "$cand" -c "import sys; sys.exit(0)" >/dev/null 2>&1; then
            printf '%s\n' "$cand"
            return 0
        fi
    done
    return 1
}

# free_mb <caminho>  -> MB livres no volume do caminho (vazio se não conseguir medir).
# NÃO usa `df`: no Git Bash ele pode travar enumerando pontos de montagem e ignora o SIGTERM do
# `timeout` (já travou aqui, inclusive sem sair com kill -9). O PowerShell também chegou a demorar
# mais de 25 s. `cmd /c dir /-c <pasta>` responde em menos de 1 s e a última linha traz os bytes
# livres, sem separador de milhar, em qualquer idioma. Sempre sob timeout; falha devolve vazio.
free_mb() {
    local out bytes
    # `cd` em vez de passar o caminho ao cmd: aspas embutidas (espaços no caminho) quebram o cmd.
    out="$(cd "$1" 2>/dev/null && MSYS2_ARG_CONV_EXCL='*' timeout -k 3 12 cmd.exe /c "dir /-c" </dev/null 2>/dev/null         | tr -d '' | tail -n 1)"
    bytes="$(printf '%s' "$out" | grep -oE '[0-9]+' | tail -n 1)"
    case "$bytes" in ''|*[!0-9]*) return 0 ;; esac
    echo $(( bytes / 1048576 ))
}
