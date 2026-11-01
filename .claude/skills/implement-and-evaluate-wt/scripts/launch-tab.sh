#!/usr/bin/env bash
# launch-tab.sh — abre uma aba na janela nomeada do Windows Terminal da onda.
# É o ÚNICO ponto da skill que fala com o wt.exe.
#
# Uso:
#   launch-tab.sh <wave_dir> dashboard
#   launch-tab.sh <wave_dir> team <feature_id> <slug>
#
# Lê de <wave_dir>/wave.meta: wave_tag, run_id, team_timeout (ex.: 90m) e tail.
# A janela se chama iaet-<wave_tag>-<run_id>: `wt -w <nome>` cria a janela na primeira chamada
# e adiciona abas nas seguintes.
#
# Cuidados com o wt:
#   - `;` separa subcomandos do wt: o tail não pode conter `;` (o preflight reprova).
#   - tail vazio vai como "-" (argumento vazio some na passagem pelo wt).
#   - MSYS2_ARG_CONV_EXCL='*': o Git Bash reescreve argumentos que parecem caminho POSIX quando
#     chama um .exe nativo (ex.: /f/proj vira F:\proj); como já passamos caminhos C:/..., a
#     conversão automática só pode atrapalhar (e corromperia um tail com '/').
#   - A aba nova não herda com segurança o ambiente de quem chamou o wt: tudo de que a equipe
#     precisa vai no wave.meta e o team-driver.sh lê de lá.

set -uo pipefail

wave_dir="${1:?uso: launch-tab.sh <wave_dir> dashboard | team <F-ID> <slug>}"
mode="${2:?falta o modo (dashboard | team)}"

wave_dir="$(cd "$wave_dir" && pwd)"
meta_file="$wave_dir/wave.meta"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"

[ -f "$meta_file" ] || { echo "ERRO: wave.meta ausente em $wave_dir" >&2; exit 2; }
command -v wt.exe >/dev/null 2>&1 || { echo "ERRO: wt.exe não encontrado no PATH" >&2; exit 4; }

window="iaet-$(get_meta wave_tag)-$(get_meta run_id)"
project_root="$(cd "$wave_dir/../../.." && pwd)"

# Caminhos no formato C:/... (aceito pelo wt e pelo Git Bash), inclusive com espaços.
wave_win="$(cygpath -m "$wave_dir")"
root_win="$(cygpath -m "$project_root")"
bash_win="$(cygpath -m /)bin/bash.exe"
[ -f "$bash_win" ] || { echo "ERRO: bash.exe do Git não encontrado em $bash_win" >&2; exit 4; }

export MSYS2_ARG_CONV_EXCL='*'

case "$mode" in
    dashboard)
        wt.exe -w "$window" new-tab --title "dashboard" --suppressApplicationTitle \
            -d "$root_win" "$bash_win" -l "$wave_win/dashboard-loop.sh" "$wave_win"
        ;;
    team)
        fid="${3:?falta feature_id}"
        slug="${4:?falta slug}"
        timeout_s="$(get_meta team_timeout_s)"
        if [ -z "$timeout_s" ]; then
            timeout_m="$(get_meta team_timeout 90m)"
            timeout_m="${timeout_m%m}"
            case "$timeout_m" in ''|*[!0-9]*) timeout_m=90 ;; esac
            timeout_s=$(( timeout_m * 60 ))
        fi
        tail_arg="$(get_meta tail)"
        [ -n "$tail_arg" ] || tail_arg="-"
        wt.exe -w "$window" new-tab --title "$fid-$slug" --suppressApplicationTitle \
            -d "$root_win" "$bash_win" -l "$wave_win/team-driver.sh" \
            "$fid" "$slug" "$wave_win" "$tail_arg" "$timeout_s"
        ;;
    *)
        echo "modo inválido: $mode" >&2
        exit 2
        ;;
esac
