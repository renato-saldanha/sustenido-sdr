#!/usr/bin/env bash
# selftest.sh — teste de integração dos scripts da onda, ponta a ponta, SEM tocar no que é real:
#   - repositório git descartável (com ESPAÇO no caminho, para exercitar cygpath e aspas) e um
#     remoto bare local;
#   - `claude`, `wt.exe` e `gh` DE MENTIRA no início do PATH: o claude falso simula sucesso, falha
#     (stuck/exhausted/...), timeout, queda e diário inválido; o wt falso só executa o comando da
#     aba em segundo plano (nenhuma janela do Windows Terminal é aberta; nenhum Claude real roda).
#
# Uso: selftest.sh [--keep]      (--keep preserva o sandbox para inspeção)
#      SELFTEST_ONLY=S2,S5 selftest.sh   (roda só as seções indicadas; S0 a S9)
# Saída: uma linha `ok`/`FALHA` por verificação e o total; código 0 só se tudo passou.
# Duração típica: 2 a 4 minutos (há esperas reais de timeout, heartbeat e carência de abertura).
#
# O que ele NÃO prova (depende do ambiente real): o wt.exe real abrindo abas, o `claude` real, o
# `gh` real e a chave de assinatura real. Esses pontos estão marcados na seção "Limites" do SKILL.md.

set -uo pipefail
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$SCRIPTS/lib.sh"

KEEP=0; [ "${1:-}" = "--keep" ] && KEEP=1
PASS=0; FAIL=0
ok_()   { PASS=$((PASS + 1)); printf 'ok     - %s\n' "$1"; }
bad_()  { FAIL=$((FAIL + 1)); printf 'FALHA  - %s%s\n' "$1" "${2:+  [$2]}"; }
assert() { # assert <descrição> <comando...>
    local d="$1"; shift
    if "$@" >/dev/null 2>&1; then ok_ "$d"; else bad_ "$d"; fi
}
assert_eq() { # assert_eq <descrição> <esperado> <obtido>
    if [ "$2" = "$3" ]; then ok_ "$1"; else bad_ "$1" "esperado='$2' obtido='$3'"; fi
}
skip_() { printf 'pulado - %s\n' "$1"; }

SB="$(mktemp -d "${TMPDIR:-/tmp}/wave selftest.XXXXXX")" || { echo "não consegui criar o sandbox"; exit 1; }
REPO="$SB/repo"; CTRL="$SB/ctrl"; BIN="$SB/bin"; ORIGIN="$SB/origin.git"
mkdir -p "$CTRL" "$BIN" "$SB/fakehome"

cleanup() {
    local f p
    for f in "$REPO"/.claude/worktrees/.wave-*/status/*.status "$REPO"/.claude/worktrees/.wave-*/dispatch/*.driver/pid; do
        [ -f "$f" ] || continue
        case "$f" in *.status) p="$(get_field "$f" driver_pid)";; *) p="$(tr -d '\r' < "$f")";; esac
        [ -n "$p" ] && kill -9 "$p" 2>/dev/null
    done
    if [ -f "$CTRL/pids" ]; then while read -r p; do kill -9 "$p" 2>/dev/null; done < "$CTRL/pids"; fi
    sleep 1
    if [ "$KEEP" -eq 1 ]; then echo "sandbox preservado em: $SB"; else rm -rf "$SB" 2>/dev/null; fi
}
trap cleanup EXIT

# ----------------------------------------------------------------------------------------------
# Stubs
# ----------------------------------------------------------------------------------------------
cat > "$BIN/claude" <<'EOF'
#!/usr/bin/env bash
ctrl="$(cd "$(dirname "$0")/../ctrl" && pwd)"
[ "${1:-}" = "--version" ] && { echo "claude-stub"; exit 0; }
fid="$(printf '%s' "$*" | grep -oE 'F[0-9]+' | head -n1)"
mode="$(tr -d '\r' < "$ctrl/mode-$fid" 2>/dev/null || true)"; mode="${mode:-success}"
echo "$$" >> "$ctrl/pids"; echo "$fid $(date +%s)" >> "$ctrl/started.log"
printf '%s\n' "$*" > "$ctrl/args-$fid"
git config --get user.signingkey > "$ctrl/sign-$fid" 2>/dev/null || true
docs="docs/$(basename "$PWD")"; mkdir -p "$docs"
verdict() { # verdict <status> <com PR: yes|no>
    { echo "# Orchestration"; echo; echo "## Cycle Log"; echo
      echo "| Cycle | Kind | Status | Counts |"; echo "|---|---|---|---|"
      echo "| 0 | evaluator | clean | P=3 F=0 B=0 M=0 |"; echo
      echo "## Final Verdict"; echo; echo "**Status:** \`$1\`"; echo
      echo "**Total cycles:** \`2\` (1 implement-feature + 1 fix-eval-failures)"
      [ "$2" = yes ] && { echo; echo "Pull request: https://github.com/acme/demo/pull/12"; }
    } > "$docs/orchestration-$(date +%Y%m%dT%H%M%S)-$$.md"
}
work() { echo "$fid" > "work-$fid.txt"; git add "work-$fid.txt"; git commit -q -m "feat($fid): trabalho de mentira"; git push -q -u origin HEAD 2>/dev/null || true; }
case "$mode" in
    success)      sleep 2; work; verdict success yes; exit 0 ;;
    success-nopr) sleep 2; work; verdict success no; exit 0 ;;
    slow)         sleep 6; work; verdict success yes; exit 0 ;;
    stuck|exhausted|manual-pending|aborted|human-review-required) sleep 1; verdict "$mode" no; exit 0 ;;
    badverdict)   verdict banana no; exit 0 ;;
    timeout|hang) exec sleep 600 ;;
    verdict-hang) sleep 1; work; verdict success yes; exec sleep 600 ;;   # como o claude interativo: termina e fica no prompt
    crash)        exit 3 ;;
    nojournal)    exit 0 ;;
esac
EOF
cat > "$BIN/wt.exe" <<'EOF'
#!/usr/bin/env bash
ctrl="$(cd "$(dirname "$0")/../ctrl" && pwd)"
{ printf 'CALL'; for a in "$@"; do printf '\t%s' "$a"; done; printf '\n'; } >> "$ctrl/wt-args.log"
[ -f "$ctrl/wt-fail" ] && { echo "wt: falha simulada" >&2; exit 1; }
dir=""
while [ $# -gt 0 ]; do
    case "$1" in
        -w) shift 2 ;; new-tab) shift ;; --title) shift 2 ;; --suppressApplicationTitle) shift ;;
        -d) dir="$2"; shift 2 ;; *) break ;;
    esac
done
[ "$#" -gt 0 ] || exit 3
[ -f "$ctrl/wt-nostart" ] && exit 0          # wt "funciona", mas a aba nunca sobe
( cd "$dir" && nohup "$@" </dev/null >"$ctrl/tab-$(date +%s%N).out" 2>&1 & )
exit 0
EOF
cat > "$BIN/gh" <<'EOF'
#!/usr/bin/env bash
ctrl="$(cd "$(dirname "$0")/../ctrl" && pwd)"
case "${1:-} ${2:-}" in
    "auth status") [ -f "$ctrl/gh-unauth" ] && exit 1; exit 0 ;;
    "pr list")     [ -f "$ctrl/gh-nopr" ] && exit 0; echo "https://github.com/acme/demo/pull/99"; exit 0 ;;
esac
exit 0
EOF
cat > "$BIN/pyfake" <<'EOF'
#!/usr/bin/env bash
echo "Python was not found; run without arguments to install from the Microsoft Store" >&2
exit 49
EOF
chmod +x "$BIN"/*
mkdir -p "$SB/bin-nowt"; cp "$BIN/claude" "$BIN/gh" "$SB/bin-nowt/"
export PATH="$BIN:$PATH"
# Config do Claude falso: confia no sandbox inteiro (testa também a herança por ancestral).
# O pré-voo nunca lê o ~/.claude.json real durante o autoteste.
SB_M="$(cygpath -m "$SB" 2>/dev/null || printf '%s' "$SB")"
printf '{"projects":{"%s":{"hasTrustDialogAccepted":true},"C:/outra/pasta":{"hasTrustDialogAccepted":false}}}\n' "$SB_M" > "$SB/claude-trust.json"
export WAVE_CLAUDE_JSON="$SB/claude-trust.json"

# ----------------------------------------------------------------------------------------------
# Repositórios descartáveis
# ----------------------------------------------------------------------------------------------
mkrepo() { # mkrepo <dir> <com_skills 0|1> <com_identidade 0|1> <com_origin 0|1>
    local d="$1" s
    mkdir -p "$d"
    git init -q -b main "$d"
    git -C "$d" config core.autocrlf false
    if [ "$3" -eq 1 ]; then git -C "$d" config user.name "Teste"; git -C "$d" config user.email "t@example.com"; fi
    git -C "$d" config commit.gpgsign false
    echo "x" > "$d/README.md"
    printf '.claude/worktrees/\n' > "$d/.gitignore"
    if [ "$2" -eq 1 ]; then
        for s in implement-and-evaluate implement-feature evaluator fix-eval-failures resolve-merge-conflicts; do
            mkdir -p "$d/.claude/skills/$s"; printf '# %s
| `no pr` | nao abre PR |
' "$s" > "$d/.claude/skills/$s/SKILL.md"
        done
    fi
    git -C "$d" add -A
    git -C "$d" -c user.name=x -c user.email=x@example.com commit -q -m "base"
    [ "$4" -eq 1 ] && git -C "$d" remote add origin "$ORIGIN"
    return 0
}
git init -q --bare "$ORIGIN"
mkrepo "$REPO" 1 1 1
for i in 01 02 03 04 05 06 10 11 12 13 14 15 16 17 18 19; do
    case "$i" in 01) n=base;; 02) n=alpha;; 03) n=beta;; 04) n=gamma;; 05) n=delta;; 06) n=epsilon;; *) n="t$i";; esac
    mkdir -p "$REPO/docs/F$i-$n"
    for f in spec plan contract; do echo "# $f F$i" > "$REPO/docs/F$i-$n/$f.md"; done
done
cat > "$REPO/prd_progress.json" <<'EOF'
{"features": {"F01": {"status": "pending"}, "F06": {"status": "pending"}}}
EOF
git -C "$REPO" add -A
git -C "$REPO" commit -q -m "docs e progresso"
git -C "$REPO" push -q -u origin main 2>/dev/null

SCRIPTS_P() { echo "$SCRIPTS/preflight.sh"; }
pf() { "$SCRIPTS/preflight.sh" --project-root "$REPO" --base main "$@" 2>&1; }
pf_code() { pf "$@" >/dev/null; echo $?; }

# ----------------------------------------------------------------------------------------------
# Ajudantes de onda
# ----------------------------------------------------------------------------------------------
TEST_META="team_timeout_s=8,hb_interval_s=1,hb_stale_s=4,start_grace_s=6"
WAVE_N=0; WD=""
new_wave() { # new_wave <tag> <features> [args extras do init-wave]
    local tag="$1" feats="$2" out; shift 2
    WAVE_N=$((WAVE_N + 1))
    out="$(WAVE_TEST_META="$TEST_META" "$SCRIPTS/init-wave.sh" --run-id "t${WAVE_N}-$$" --wave-tag "$tag" \
        --features "$feats" --project-root "$REPO" --base main "$@" 2>&1)" || { echo "$out"; return 1; }
    WD="$(printf '%s\n' "$out" | sed -n 's/^WAVE_DIR=//p')"
    [ -n "$WD" ] && [ -d "$WD" ]
}
run_ticks() { # run_ticks <wave_dir> <máx s>  -> TICK_OUT, TICK_RC, MAX_INFLIGHT; 0 = ALL_DONE
    local wd="$1" max="$2" t0=$SECONDS out rc running
    MAX_INFLIGHT=0; TICK_OUT=""; TICK_RC=0
    while [ $((SECONDS - t0)) -lt "$max" ]; do
        out="$("$wd/wave-tick.sh" "$wd" 2>>"$SB/tick.err")"; rc=$?
        TICK_OUT="$out"; TICK_RC=$rc
        running="$(printf '%s\n' "$out" | grep -oE 'RUNNING=[0-9]+' | head -n1 | cut -d= -f2)"
        [ -n "$running" ] && [ "$running" -gt "$MAX_INFLIGHT" ] && MAX_INFLIGHT="$running"
        printf '%s\n' "$out" | grep -q ALL_DONE && return 0
        [ "$rc" -ne 0 ] && return 1
        sleep 2
    done
    return 2
}
st() { get_field "$WD/status/$1.status" "${2:-status}"; }
mode() { printf '%s\n' "$2" > "$CTRL/mode-$1"; }
launches() { grep -c "	$1	" "$CTRL/wt-args.log" 2>/dev/null || true; }


sec_S0() {
echo "== S0. Sintaxe =="
for f in "$SCRIPTS"/*.sh; do
    if bash -n "$f" 2>/dev/null; then ok_ "bash -n $(basename "$f")"; else bad_ "bash -n $(basename "$f")"; fi
done
if command -v shellcheck >/dev/null 2>&1; then
    for f in "$SCRIPTS"/*.sh; do
        if shellcheck -x -S warning "$f" >/dev/null 2>&1; then ok_ "shellcheck $(basename "$f")"; else bad_ "shellcheck $(basename "$f")"; fi
    done
else
    skip_ "shellcheck não está instalado nesta máquina: só 'bash -n' foi aplicado"
fi

}
sec_S1() {
echo "== S1. Pré-voo =="
assert_eq "pré-voo aprovado (ambiente + plano)" 0 "$(pf_code --features "F02:alpha,F03:beta")"
assert_eq "pré-voo --emit grava base/verify_cmd" 0 "$(pf_code --emit "$SB/emit.txt")"
assert "emit contém base=main" grep -q '^base=main$' "$SB/emit.txt"
assert_eq "10: ambiente que não é Windows" 10 "$(WAVE_UNAME=Linux pf_code)"
assert_eq "11: wt.exe ausente do PATH" 11 "$(PATH="$SB/bin-nowt:/usr/bin:/mingw64/bin" pf_code)"
assert_eq "12: python inutilizável (atalho da Store)" 12 "$(WAVE_PYTHON_CANDIDATES="pyfake" pf_code)"
touch "$CTRL/gh-unauth"
assert_eq "13: gh não autenticado em delivery=pr" 13 "$(pf_code)"
assert_eq "gh não autenticado é tolerado em push-only" 0 "$(pf_code --delivery push-only)"
rm -f "$CTRL/gh-unauth"
mkdir -p "$SB/notrepo"
assert_eq "14: não é repositório git" 14 "$("$SCRIPTS/preflight.sh" --project-root "$SB/notrepo" >/dev/null 2>&1; echo $?)"
assert_eq "15: branch base inexistente" 15 "$("$SCRIPTS/preflight.sh" --project-root "$REPO" --base nao-existe >/dev/null 2>&1; echo $?)"
touch "$REPO/.git/MERGE_HEAD"
assert_eq "16: merge em andamento" 16 "$(pf_code)"
rm -f "$REPO/.git/MERGE_HEAD"
LONG="$(printf 'x%.0s' $(seq 1 190))"
assert_eq "17: caminho de worktree longo demais" 17 "$(pf_code --features "F02:$LONG")"
free="$(free_mb "$REPO")"
case "$free" in
    ''|*[!0-9]*) skip_ "df não mediu o espaço livre aqui; o código 18 não foi exercitado (o pré-voo só avisa nesse caso)" ;;
    *) assert_eq "18: pouco espaço em disco" 18 "$(pf_code --min-free-mb 999999999)" ;;
esac
assert_eq "19: tail com ';'" 19 "$(pf_code --tail "skip lint; rm -rf x")"
assert_eq "20: WAVE_SIGNING_KEY inexistente" 20 "$(WAVE_SIGNING_KEY="$SB/nao-existe.pub" pf_code)"
echo "ssh-ed25519 AAAA fake" > "$SB/key.pub"
assert_eq "20: chave existe mas gpg.format não é ssh" 20 "$(WAVE_SIGNING_KEY="$SB/key.pub" pf_code)"
git -C "$REPO" config gpg.format ssh
assert_eq "chave coerente (gpg.format=ssh) passa" 0 "$(WAVE_SIGNING_KEY="$SB/key.pub" pf_code)"
git -C "$REPO" config --unset gpg.format
REPO_M="$(cygpath -m "$REPO" 2>/dev/null || printf '%s' "$REPO")"
printf '{"projects":{"C:/outra/pasta":{"hasTrustDialogAccepted":true},"%s":{"hasTrustDialogAccepted":false}}}\n' "$REPO_M" > "$SB/claude-untrusted.json"
assert_eq "27: o Claude não confia na pasta do projeto" 27 "$(WAVE_CLAUDE_JSON="$SB/claude-untrusted.json" pf_code)"
printf '{"projects":{"%s":{"hasTrustDialogAccepted":true}}}\n' "$REPO_M" > "$SB/claude-exact.json"
assert_eq "confiança registrada exatamente na raiz passa" 0 "$(WAVE_CLAUDE_JSON="$SB/claude-exact.json" pf_code)"
assert_eq "confiança herdada de uma pasta ancestral passa" 0 "$(pf_code)"
assert_eq "config do Claude ausente é só aviso" 0 "$(WAVE_CLAUDE_JSON="$SB/nao-existe.json" pf_code)"
echo '{ isto nao e json' > "$SB/claude-quebrado.json"
assert_eq "config do Claude ilegível é só aviso" 0 "$(WAVE_CLAUDE_JSON="$SB/claude-quebrado.json" pf_code)"
assert_eq "21: argumento inválido" 21 "$("$SCRIPTS/preflight.sh" --nada >/dev/null 2>&1; echo $?)"
mkrepo "$SB/repo-noskills" 0 1 1
assert_eq "22: skills ausentes na base" 22 "$(HOME="$SB/fakehome" "$SCRIPTS/preflight.sh" --project-root "$SB/repo-noskills" --base main >/dev/null 2>&1; echo $?)"
mkrepo "$SB/repo-noid" 1 0 1
assert_eq "23: git sem identidade" 23 "$(HOME="$SB/fakehome" GIT_CONFIG_NOSYSTEM=1 "$SCRIPTS/preflight.sh" --project-root "$SB/repo-noid" --base main >/dev/null 2>&1; echo $?)"
mkrepo "$SB/repo-noorigin" 1 1 0
assert_eq "24: remoto origin ausente" 24 "$(HOME="$SB/fakehome" "$SCRIPTS/preflight.sh" --project-root "$SB/repo-noorigin" --base main >/dev/null 2>&1; echo $?)"
assert_eq "25: spec/plan/contract ausentes na base" 25 "$(pf_code --features "F77:fantasma")"
mkrepo "$SB/repo-nonopr" 1 1 1
printf '# implement-and-evaluate sem o override
' > "$SB/repo-nonopr/.claude/skills/implement-and-evaluate/SKILL.md"
git -C "$SB/repo-nonopr" add -A && git -C "$SB/repo-nonopr" commit -q -m "sem no pr"
assert_eq "26: push-only sem o override 'no pr' no implement-and-evaluate" 26 "$(HOME="$SB/fakehome" "$SCRIPTS/preflight.sh" --project-root "$SB/repo-nonopr" --base main --delivery push-only >/dev/null 2>&1; echo $?)"
assert_eq "delivery=pr não exige o override 'no pr'" 0 "$(HOME="$SB/fakehome" "$SCRIPTS/preflight.sh" --project-root "$SB/repo-nonopr" --base main --delivery pr >/dev/null 2>&1; echo $?)"
pf_out="$(pf --features "F02:alpha")"
case "$pf_out" in *"comando de verificação"*) ok_ "pré-voo informa o comando de verificação (ou a ausência dele)" ;; *) bad_ "pré-voo não informou o comando de verificação" ;; esac

}

sec_S2() {
echo "== S2. Onda completa: fila, max-parallel=2, sucesso/stuck/timeout, Fundação em espera =="
touch "$CTRL/gh-nopr"
mode F01 success; mode F02 success; mode F03 stuck; mode F04 success-nopr; mode F05 timeout; mode F06 success
echo "ssh-ed25519 AAAA fake" > "$SB/key2.pub"
WAVE_SIGNING_KEY="$SB/key2.pub" new_wave wave-2 "F01:base,F02:alpha,F03:beta,F04:gamma,F05:delta,F06:epsilon" \
    --max-parallel 2 --foundations F01 --waits "F06>F01" --progress-relpath prd_progress.json \
    && ok_ "init-wave criou a onda" || bad_ "init-wave falhou"
WAVE_A="$WD"
assert "init-wave copiou lib.sh, wave-tick.sh e rollback.sh" test -x "$WD/lib.sh" -a -x "$WD/wave-tick.sh" -a -x "$WD/rollback.sh"
assert "F06 está em waiting.txt" grep -q '^F06:epsilon:F01$' "$WD/waiting.txt"
assert "F06 não está na fila" bash -c "! grep -q '^F06' '$WD/queue.txt'"
assert "wave.meta guardou a chave de assinatura (aba não herda o ambiente)" grep -q "^signing_key=$SB/key2.pub$" "$WD/wave.meta"
"$WD/launch-tab.sh" "$WD" dashboard && ok_ "launch-tab abriu a aba do dashboard" || bad_ "launch-tab dashboard falhou"
run_ticks "$WD" 150; rc=$?
assert_eq "onda chegou a ALL_DONE (F06 em espera não segura a onda)" 0 "$rc"
[ "$MAX_INFLIGHT" -le 2 ] && ok_ "nunca mais de 2 equipes em paralelo (máximo visto: $MAX_INFLIGHT)" || bad_ "excedeu max-parallel" "máximo=$MAX_INFLIGHT"
assert_eq "F01 success" success "$(st F01)"
assert_eq "F02 success" success "$(st F02)"
assert_eq "F02 PR vem do diário" "https://github.com/acme/demo/pull/12" "$(st F02 pr_url)"
assert_eq "F02 ciclos" 2 "$(st F02 cycles)"
assert_eq "F02 branch enviada ao remoto" yes "$(st F02 pushed)"
[ "$(st F02 commits)" -ge 1 ] 2>/dev/null && ok_ "F02 contou commits da equipe ($(st F02 commits))" || bad_ "F02 sem contagem de commits"
assert_eq "F03 stuck" stuck "$(st F03)"
assert_eq "F04 success mas sem PR é sinalizado" pr-nao-aberta "$(st F04 pr_warning)"
assert_eq "F05 timeout" timeout "$(st F05)"
assert_eq "F05 abort_reason" timeout-8s "$(st F05 abort_reason)"
assert_eq "F06 ainda sem status (aguarda a Fundação)" "" "$(st F06)"
assert "WAITING=1 no último tick" bash -c "echo '$TICK_OUT' | grep -q 'WAITING=1'"
assert_eq "equipe usou a chave do wave.meta (no formato C:/)" "$(cygpath -m "$SB/key2.pub")" "$(tr -d '\r' < "$CTRL/sign-F02")"
for f in F01 F02 F03 F04 F05; do
    assert_eq "$f foi aberta UMA vez" 1 "$(launches "$f")"
done
assert "wt recebeu caminho com espaço no formato C:/ e entre argumentos separados" \
    bash -c "grep -F \"	-d	$(cygpath -m "$REPO")	\" '$CTRL/wt-args.log' | grep -qF \"$(cygpath -m /)bin/bash.exe\""
assert "created.log registra os 5 worktrees despachados" bash -c "[ \"\$(grep -c '^worktree|' '$WD/created.log')\" -eq 5 ]"
assert "worktree da equipe existe" test -d "$REPO/.claude/worktrees/F02-alpha"
assert "dashboard renderiza as linhas (incluindo timeout)" bash -c "'$WD/dashboard.sh' '$WD' | grep -q 'timeout' && '$WD/dashboard.sh' '$WD' | grep -q 'F04'"

echo "-- Fundação integrada na base: o tick seguinte promove e despacha F06 (retomada) --"
sed -i 's/"F01": {"status": "pending"}/"F01": {"status": "done"}/' "$REPO/prd_progress.json"
git -C "$REPO" add prd_progress.json && git -C "$REPO" commit -q -m "F01 done"
run_ticks "$WD" 90; rc=$?
assert_eq "segunda fase chegou a ALL_DONE" 0 "$rc"
if [ "$(st F06)" != success ]; then
    echo "   [diag] queue: $(tr '
' ' ' < "$WD/queue.txt")| waiting: $(tr '
' ' ' < "$WD/waiting.txt")| soft: $(tr '
' ' ' < "$WD/soft-fails.txt" 2>/dev/null)"
    echo "   [diag] base prd: $(git -C "$REPO" show main:prd_progress.json | tr '
' ' ')"
    echo "   [diag] foundation-done rc: $("$WD/foundation-done.sh" main prd_progress.json F01 </dev/null >/dev/null 2>&1; echo $?)"
    echo "   [diag] tick.err: $(tail -5 "$SB/tick.err" | tr '
' '|')"
fi
assert_eq "F06 despachada após a Fundação ficar done na base" success "$(st F06)"
assert_eq "F06 aberta uma vez" 1 "$(launches F06)"
assert_eq "F01 continua aberta uma vez" 1 "$(launches F01)"

echo "-- rollback nunca apaga trabalho --"
out="$("$WAVE_A/rollback.sh" "$WAVE_A" --all)"
assert "rollback --all manteve as equipes com commits" bash -c "echo '$out' | grep -q 'MANTIDO F02'"
assert "worktree com commits continua existindo" test -d "$REPO/.claude/worktrees/F02-alpha"
assert "branch com commits continua existindo" git -C "$REPO" rev-parse --verify --quiet refs/heads/feat/F02-alpha

echo "-- leitura tolerante a CRLF --"
WD="$WAVE_A"
for f in "$WD/wave.meta" "$WD"/status/*.status "$WD/queue.txt" "$WD/waiting.txt"; do sed -i 's/$/\r/' "$f"; done
out="$("$WD/wave-tick.sh" "$WD" 2>&1)"
assert "wave-tick lê arquivos CRLF e fecha a onda" bash -c "echo '$out' | grep -q ALL_DONE"
assert "dashboard lê arquivos CRLF" bash -c "'$WD/dashboard.sh' '$WD' | grep -q 'F02'"

}
sec_S3() {
echo "== S3. Idempotência e ticks simultâneos =="
mode F10 slow; mode F11 slow
# timeout folgado só nesta onda: o modo slow dorme 6 s e, com 8 s, a margem some quando a máquina está ocupada
_tm_saved="$TEST_META"; TEST_META="team_timeout_s=40,hb_interval_s=1,hb_stale_s=4,start_grace_s=6"
new_wave wave-3 "F10:t10,F11:t11" --max-parallel 2 && ok_ "onda B criada" || bad_ "onda B"
TEST_META="$_tm_saved"
( "$WD/wave-tick.sh" "$WD" >"$SB/t1.out" 2>&1 & "$WD/wave-tick.sh" "$WD" >"$SB/t2.out" 2>&1 & wait )
sleep 1
assert_eq "F10 aberta exatamente uma vez com dois ticks simultâneos" 1 "$(launches F10)"
assert_eq "F11 aberta exatamente uma vez com dois ticks simultâneos" 1 "$(launches F11)"
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
assert_eq "tick repetido não reabre F10" 1 "$(launches F10)"
assert_eq "created.log sem duplicata" 2 "$(grep -c '^worktree|' "$WD/created.log")"
run_ticks "$WD" 90; rc=$?
assert_eq "onda B terminou" 0 "$rc"
assert_eq "F10 success" success "$(st F10)"

}
sec_S4() {
echo "== S4. Driver morto e aba que nunca sobe =="
mode F12 hang
new_wave wave-4 "F12:t12" && ok_ "onda C criada" || bad_ "onda C"
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
for _ in $(seq 1 20); do [ "$(st F12)" = running ] && break; sleep 1; done
assert_eq "F12 em execução" running "$(st F12)"
dpid="$(st F12 driver_pid)"
kill -9 "$dpid" 2>/dev/null
if [ -f "$CTRL/pids" ]; then while read -r p; do kill -9 "$p" 2>/dev/null; done < "$CTRL/pids"; fi
sleep 7
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
assert_eq "driver morto vira aborted" aborted "$(st F12)"
assert_eq "motivo registrado" crashed-without-status "$(st F12 abort_reason)"

touch "$CTRL/wt-nostart"
new_wave wave-4b "F13:t13" && ok_ "onda D criada" || bad_ "onda D"
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
sleep 8
out="$("$WD/wave-tick.sh" "$WD" 2>&1)"
assert_eq "aba que nunca gravou status vira aborted" aborted "$(st F13)"
assert_eq "motivo tab-did-not-start" tab-did-not-start "$(st F13 abort_reason)"
assert "e a onda fecha em vez de ficar esperando" bash -c "echo '$out' | grep -q ALL_DONE"
rm -f "$CTRL/wt-nostart"

}
sec_S5() {
echo "== S5. Falha do wt: rollback automático, sem tocar no que já existia =="
git -C "$REPO" worktree add -q -b feat/F90-pre "$REPO/.claude/worktrees/F90-pre" main
echo "meu trabalho" > "$REPO/.claude/worktrees/F90-pre/nota.txt"
touch "$CTRL/wt-fail"
new_wave wave-5 "F14:t14,F15:t15" --max-parallel 2 && ok_ "onda E criada" || bad_ "onda E"
"$WD/wave-tick.sh" "$WD" >/dev/null 2>"$SB/e.err"; rc=$?
assert_eq "tick sai com erro (1) quando o wt falha no primeiro despacho" 1 "$rc"
assert_eq "equipe marcada aborted" aborted "$(st F14)"
assert "abort_reason registra a falha do wt" bash -c "[[ '$(st F14 abort_reason)' == wt-failed-rc* ]]"
assert "worktree criado pela onda foi desfeito" bash -c "[ ! -d '$REPO/.claude/worktrees/F14-t14' ]"
assert "branch criada pela onda foi desfeita" bash -c "! git -C '$REPO' rev-parse --verify --quiet refs/heads/feat/F14-t14"
assert "worktree PRÉ-EXISTENTE intacto" test -f "$REPO/.claude/worktrees/F90-pre/nota.txt"
assert "branch PRÉ-EXISTENTE intacta" git -C "$REPO" rev-parse --verify --quiet refs/heads/feat/F90-pre
assert "created.log marca F14 como rolledback" grep -q '^rolledback|F14$' "$WD/created.log"
rm -f "$CTRL/wt-fail"
mode F15 success
run_ticks "$WD" 60; rc=$?
assert_eq "retomada: após o wt voltar, F15 é despachada e a onda fecha" 0 "$rc"
assert_eq "F15 success" success "$(st F15)"
assert_eq "F14 não é re-despachada (continua aborted)" aborted "$(st F14)"

}
sec_S6() {
echo "== S6. Worktree/branch que já existiam antes da onda =="
git -C "$REPO" branch feat/F16-t16 main
git -C "$REPO" worktree add -q -b feat/F18-t18 "$REPO/.claude/worktrees/F18-t18" main
echo "alheio" > "$REPO/.claude/worktrees/F18-t18/alheio.txt"
mode F17 success
new_wave wave-6 "F16:t16,F17:t17,F18:t18" --max-parallel 3 && ok_ "onda F criada" || bad_ "onda F"
run_ticks "$WD" 60; rc=$?
assert_eq "onda F terminou" 0 "$rc"
assert_eq "F16 recusada: branch pré-existente" preexisting-branch "$(st F16 abort_reason)"
assert_eq "F18 recusada: worktree pré-existente" preexisting-worktree "$(st F18 abort_reason)"
assert "branch alheia intacta" git -C "$REPO" rev-parse --verify --quiet refs/heads/feat/F16-t16
assert "arquivo alheio intacto" test -f "$REPO/.claude/worktrees/F18-t18/alheio.txt"
assert_eq "F17 (sem conflito) foi em frente" success "$(st F17)"
assert "soft-fails.txt registra as recusas" bash -c "[ \"\$(grep -c . '$WD/soft-fails.txt')\" -ge 2 ]"

}
sec_S7() {
echo "== S7. Resultados de claude fora do roteiro =="
mode F19 crash
new_wave wave-7 "F19:t19" && ok_ "onda G criada" || bad_ "onda G"
run_ticks "$WD" 60; rc=$?
assert_eq "claude que cai (exit 3) sem diário vira aborted" aborted "$(st F19)"
assert "abort_reason cita a falta de diário e o exit" bash -c "[[ '$(st F19 abort_reason)' == *journal-not-found* ]]"

}
sec_S8() {
echo "== S8. Aba aberta duas vezes =="
mode F19 hang
rm -rf "$REPO/.claude/worktrees/F19-t19" 2>/dev/null; git -C "$REPO" worktree prune; git -C "$REPO" branch -D feat/F19-t19 >/dev/null 2>&1
new_wave wave-8 "F19:t19" && ok_ "onda H criada" || bad_ "onda H"
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
for _ in $(seq 1 20); do [ "$(st F19)" = running ] && break; sleep 1; done
first_pid="$(st F19 driver_pid)"
out="$("$WD/team-driver.sh" F19 t19 "$WD" - 30 </dev/null 2>&1)"
assert "segundo driver recusa rodar" bash -c "echo '$out' | grep -q 'já está em execução'"
assert_eq "status continua do primeiro driver" "$first_pid" "$(st F19 driver_pid)"
assert_eq "e continua running" running "$(st F19)"

}

sec_S9() {
echo "== S9. O claude interativo não sai sozinho: vigia e recuperação do veredito =="
_tm_saved="$TEST_META"

# a) O vigia encerra o claude depois do veredito: success, não timeout.
mode F20 verdict-hang
TEST_META="team_timeout_s=120,hb_interval_s=1,hb_stale_s=4,start_grace_s=6,finish_grace_s=2,watch_interval_s=1"
new_wave wave-9a "F20:t20" && ok_ "onda I criada" || bad_ "onda I"
TEST_META="$_tm_saved"
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
for _ in $(seq 1 90); do case "$(st F20)" in running|"") sleep 1 ;; *) break ;; esac; done
assert_eq "claude que fica no prompt após o veredito: success (não timeout)" success "$(st F20)"
assert_eq "e o status registra que o vigia encerrou o claude" watcher "$(st F20 ended_by)"
assert_eq "ciclos lidos do diário" 2 "$(st F20 cycles)"
out="$("$WD/wave-tick.sh" "$WD" 2>&1)"
assert "e a onda fecha (ALL_DONE) sem esperar o timeout" bash -c "echo '$out' | grep -q ALL_DONE"

# b) Driver morto DEPOIS do veredito (aba fechada): o tick recupera o resultado real.
mode F21 verdict-hang
TEST_META="team_timeout_s=120,hb_interval_s=1,hb_stale_s=4,start_grace_s=6,finish_grace_s=600,watch_interval_s=1"
new_wave wave-9b "F21:t21" && ok_ "onda J criada" || bad_ "onda J"
TEST_META="$_tm_saved"
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
for _ in $(seq 1 40); do ls "$REPO"/.claude/worktrees/F21-t21/docs/*/orchestration-*.md >/dev/null 2>&1 && break; sleep 1; done
assert "diário com veredito existe antes da queda" bash -c "ls '$REPO'/.claude/worktrees/F21-t21/docs/*/orchestration-*.md >/dev/null 2>&1"
kill -9 "$(st F21 driver_pid)" 2>/dev/null
if [ -f "$CTRL/pids" ]; then while read -r p; do kill -9 "$p" 2>/dev/null; done < "$CTRL/pids"; fi
sleep 7
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
assert_eq "driver morto depois do veredito: success recuperado" success "$(st F21)"
assert_eq "marcado como recuperado do diário" yes "$(st F21 recovered_from_journal)"
assert_eq "ciclos recuperados" 2 "$(st F21 cycles)"
assert "URL da PR recuperada do diário" bash -c "[[ '$(st F21 pr_url)' == https://github.com/* ]]"

# c) Controle negativo: veredito de uma execução ANTERIOR não vale.
mkdir -p "$REPO/docs/F22-t22"
{ echo "# Orchestration (execução antiga)"; echo "## Final Verdict"; echo; echo '**Status:** `success`'; echo; echo '**Total cycles:** `9`'; } > "$REPO/docs/F22-t22/orchestration-antigo.md"
git -C "$REPO" add -A >/dev/null 2>&1; git -C "$REPO" -c user.name=x -c user.email=x@example.com commit -q -m "diário antigo" 2>/dev/null
mode F22 hang
new_wave wave-9c "F22:t22" && ok_ "onda K criada" || bad_ "onda K"
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
for _ in $(seq 1 20); do [ "$(st F22)" = running ] && break; sleep 1; done
kill -9 "$(st F22 driver_pid)" 2>/dev/null
if [ -f "$CTRL/pids" ]; then while read -r p; do kill -9 "$p" 2>/dev/null; done < "$CTRL/pids"; fi
sleep 7
"$WD/wave-tick.sh" "$WD" >/dev/null 2>&1
assert_eq "diário antigo não vira veredito: continua aborted" aborted "$(st F22)"
assert_eq "motivo: crashed-without-status" crashed-without-status "$(st F22 abort_reason)"

}

sec_S10() {
echo "== S10. Base com '/' no nome e modelo da sessão de cada aba (--team-model) =="
# Regressão do teste real: no Git Bash, `git cat-file base:.claude/…` com base `feat/x` virava `feat\x;.claude\…`.
git -C "$REPO" branch feat/slash-base main
assert_eq "pré-voo aprovado com base de nome com '/' (feat/slash-base)" 0 "$(pf_code --base feat/slash-base --features "F02:alpha")"
git -C "$REPO" branch -D feat/slash-base >/dev/null 2>&1

for pair in "23 t23" "24 t24"; do
    set -- $pair; mkdir -p "$REPO/docs/F$1-$2"
    for f in spec plan contract; do echo "# $f F$1" > "$REPO/docs/F$1-$2/$f.md"; done
done
git -C "$REPO" add -A >/dev/null 2>&1; git -C "$REPO" -c user.name=x -c user.email=x@example.com commit -q -m "docs F23 F24" 2>/dev/null

# a) Validação: alias desconhecido e ID com metacaractere são recusados antes de criar a onda.
out="$("$SCRIPTS/init-wave.sh" --run-id "m1-$$" --features "F23:t23" --project-root "$REPO" --base main --team-model "gpt-4" 2>&1)"; rc=$?
assert_eq "alias desconhecido: exit 2" 2 "$rc"
out="$("$SCRIPTS/init-wave.sh" --run-id "m2-$$" --features "F23:t23" --project-root "$REPO" --base main --team-model 'claude-x;rm' 2>&1)"; rc=$?
assert_eq "ID com metacaractere: exit 2" 2 "$rc"

# b) Com --team-model a aba roda `claude --model opus`; sem ele, nenhum --model é passado.
mode F23 success; mode F24 success
new_wave wave-10a "F23:t23" --team-model opus && ok_ "onda com team-model criada" || bad_ "onda com team-model"
assert "wave.meta guardou team_model=opus" grep -q '^team_model=opus$' "$WD/wave.meta"
run_ticks "$WD" 90; rc=$?
assert_eq "onda com team-model chegou a ALL_DONE" 0 "$rc"
assert "claude recebeu --model opus" grep -q -- '--model opus' "$CTRL/args-F23"
assert_eq "status registra o team_model" opus "$(st F23 team_model)"

new_wave wave-10b "F24:t24" && ok_ "onda sem team-model criada" || bad_ "onda sem team-model"
run_ticks "$WD" 90; rc=$?
assert_eq "onda sem team-model chegou a ALL_DONE" 0 "$rc"
assert "claude NÃO recebeu --model" bash -c "! grep -q -- '--model' '$CTRL/args-F24'"
assert_eq "status sem team_model" "" "$(st F24 team_model)"

}

want() { [ -z "${SELFTEST_ONLY:-}" ] || [[ ",$SELFTEST_ONLY," == *",$1,"* ]]; }
for s_ in S0 S1 S2 S3 S4 S5 S6 S7 S8 S9 S10; do want "$s_" && "sec_$s_"; done

echo
echo "RESULTADO: $PASS ok, $FAIL falha(s)"
[ "$FAIL" -eq 0 ]
