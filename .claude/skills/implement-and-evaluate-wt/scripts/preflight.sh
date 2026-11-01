#!/usr/bin/env bash
# preflight.sh — pré-voo da onda. Roda ANTES de qualquer efeito colateral (não cria nada
# no repositório; só lê, e só grava o arquivo de --emit se pedido).
#
# Uso:
#   preflight.sh [--stage env|plan|all] [--project-root DIR] [--base BRANCH]
#                [--delivery pr|push-only] [--tail "TEXTO"] [--features "F03:slug,F05:slug"]
#                [--docs-dir docs] [--min-free-mb N] [--emit ARQUIVO]
#
#   --stage env   ambiente, ferramentas, repositório, base, skills, identidade git (Passo 0)
#   --stage plan  tail, comprimento dos caminhos, trinca spec/plan/contract na base (fim do Passo 1)
#   --stage all   os dois (padrão)
#
# Todas as falhas são coletadas e listadas; o código de saída é o da PRIMEIRA falha:
#   0  tudo certo (avisos não reprovam)
#   10 não é Windows (Git Bash/MSYS)             11 ferramenta ausente (wt.exe, git, claude, timeout, cygpath)
#   12 nenhum python utilizável                   13 gh ausente/não autenticado (delivery=pr)
#   14 repositório git inválido ou sem commit     15 branch base inexistente
#   16 merge/rebase/cherry-pick em andamento      17 caminho de worktree longo demais (limite do Windows)
#   18 pouco espaço em disco                      19 tail inválido (contém ';' ou quebra de linha)
#   20 WAVE_SIGNING_KEY incoerente                21 argumento inválido
#   22 skills do fluxo ausentes na base           23 git sem user.name/user.email
#   24 remoto 'origin' ausente                    25 spec/plan/contract ausentes na base
#   26 delivery=push-only sem o override 'no pr' no implement-and-evaluate da base
#   27 o Claude não confia na pasta do projeto (cada aba abriria o diálogo de confiança e travaria)
#
# Ganchos de teste (não usados em produção): WAVE_UNAME, WAVE_PYTHON_CANDIDATES, WAVE_CLAUDE_JSON.

set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"

stage="all"; project_root=""; base=""; delivery="pr"; tail_arg=""; features=""
docs_dir="docs"; min_free_mb=2048; emit_file=""

while [ $# -gt 0 ]; do
    case "$1" in
        --stage)         stage="${2:-}"; shift 2 ;;
        --project-root)  project_root="${2:-}"; shift 2 ;;
        --base)          base="${2:-}"; shift 2 ;;
        --delivery)      delivery="${2:-}"; shift 2 ;;
        --tail)          tail_arg="${2-}"; shift 2 ;;
        --features)      features="${2:-}"; shift 2 ;;
        --docs-dir)      docs_dir="${2:-}"; shift 2 ;;
        --min-free-mb)   min_free_mb="${2:-}"; shift 2 ;;
        --emit)          emit_file="${2:-}"; shift 2 ;;
        *) echo "[FALHA 21] argumento desconhecido: $1" >&2; exit 21 ;;
    esac
done

first_code=0
nfail=0
fail() { # fail <código> <mensagem>
    printf '[FALHA %s] %s\n' "$1" "$2"
    nfail=$((nfail + 1))
    [ "$first_code" -eq 0 ] && first_code="$1"
}
warn() { printf '[aviso] %s\n' "$1"; }
ok()   { printf '[ok] %s\n' "$1"; }
info() { printf '[info] %s\n' "$1"; }

case "$stage" in env|plan|all) ;; *) fail 21 "--stage inválido: '$stage' (use env, plan ou all)";; esac
case "$delivery" in pr|push-only) ;; *) fail 21 "--delivery inválido: '$delivery' (use pr ou push-only)";; esac
case "$min_free_mb" in ''|*[!0-9]*) fail 21 "--min-free-mb inválido: '$min_free_mb'"; min_free_mb=2048;; esac
[ "$first_code" -ne 0 ] && { echo "RESULT=fail"; exit "$first_code"; }

# ---------------------------------------------------------------------------------------------
# Raiz do repositório (precisa existir para a maioria das checagens)
# ---------------------------------------------------------------------------------------------
[ -n "$project_root" ] || project_root="$(pwd)"
repo_ok=0
toplevel=""
if command -v git >/dev/null 2>&1; then
    toplevel="$(timeout -k 5 20 git -C "$project_root" rev-parse --show-toplevel 2>/dev/null | tr -d '\r')"
fi
[ -n "$toplevel" ] && project_root="$toplevel"

verify_cmd=""
git_dir=""
signing_key="${WAVE_SIGNING_KEY:-}"
gh_config_dir="${GH_CONFIG_DIR:-}"

check_env() {
    # --- 1. Sistema operacional -------------------------------------------------------------
    local un="${WAVE_UNAME:-$(uname -s 2>/dev/null)}"
    case "$un" in
        MINGW*|MSYS*|CYGWIN*) ok "ambiente: $un (Git Bash)" ;;
        *) fail 10 "esta skill roda no Windows (Git Bash + Windows Terminal); ambiente atual: '$un'. Em Linux/macOS esta skill não se aplica: rode /implement-and-evaluate por funcionalidade." ;;
    esac

    # --- 2. Ferramentas ---------------------------------------------------------------------
    local missing="" c
    for c in wt.exe git claude timeout cygpath; do
        command -v "$c" >/dev/null 2>&1 || missing="$missing $c"
    done
    if [ -n "$missing" ]; then
        fail 11 "ferramenta(s) ausente(s) no PATH:$missing. wt.exe = Windows Terminal (winget install Microsoft.WindowsTerminal); claude = Claude Code CLI."
    else
        ok "ferramentas: wt.exe, git, claude, timeout, cygpath"
        if ! timeout -k 5 30 claude --version >/dev/null 2>&1; then
            warn "'claude --version' falhou ou demorou mais de 30 s; confira a instalação e o login do Claude Code antes de despachar."
        fi
    fi
    local bash_win=""
    if command -v cygpath >/dev/null 2>&1; then
        bash_win="$(cygpath -m /)bin/bash.exe"
        [ -f "$bash_win" ] || fail 11 "bash.exe do Git não encontrado em '$bash_win' (as abas do wt o usam)."
    fi

    # --- 3. Python --------------------------------------------------------------------------
    local py
    if py="$(find_python)"; then ok "python utilizável: $py"
    else fail 12 "nenhum python utilizável (testei: ${WAVE_PYTHON_CANDIDATES:-python python3}). O 'python3' do Windows costuma ser o atalho da Microsoft Store; instale o Python de verdade."; fi

    # --- 4. gh (só para delivery=pr) --------------------------------------------------------
    if [ "$delivery" = "pr" ]; then
        if ! command -v gh >/dev/null 2>&1; then
            fail 13 "delivery=pr exige o gh (GitHub CLI): winget install GitHub.cli. Ou use 'delivery=push-only'."
        elif ! timeout -k 5 30 gh auth status >/dev/null 2>&1; then
            fail 13 "gh não autenticado (ou sem rede): rode 'gh auth login'. Ou use 'delivery=push-only'."
        else
            ok "gh instalado e autenticado (delivery=pr)"
        fi
    else
        info "delivery=push-only: o gh não é exigido; nenhuma equipe abre PR."
    fi

    # --- 5. Repositório git -----------------------------------------------------------------
    if [ -z "$toplevel" ]; then
        fail 14 "'$project_root' não é um repositório git (rode 'git init' e faça o primeiro commit)."
        return 0
    fi
    repo_ok=1
    if ! timeout -k 5 20 git -C "$project_root" rev-parse --verify --quiet HEAD >/dev/null 2>&1; then
        fail 14 "o repositório não tem nenhum commit; worktrees nascem de um commit. Faça o primeiro commit."
        repo_ok=0
        return 0
    fi
    ok "repositório git: $project_root"
    git_dir="$(timeout -k 5 20 git -C "$project_root" rev-parse --absolute-git-dir 2>/dev/null | tr -d '\r')"

    # --- 6. Operação git em andamento -------------------------------------------------------
    local marker busy=""
    for marker in MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD BISECT_LOG rebase-merge rebase-apply; do
        [ -e "$git_dir/$marker" ] && busy="$busy $marker"
    done
    if [ -n "$busy" ]; then
        fail 16 "operação git em andamento no checkout principal ($busy ). Conclua ou aborte (git merge --abort / rebase --abort / cherry-pick --abort) antes."
    else
        ok "checkout principal sem merge/rebase/cherry-pick em andamento"
    fi

    # --- 7. Branch base ---------------------------------------------------------------------
    if [ -z "$base" ]; then
        base="$(timeout -k 5 20 git -C "$project_root" symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null | tr -d '\r')"
        base="${base#origin/}"
        if [ -z "$base" ]; then
            for c in main master; do
                if git -C "$project_root" rev-parse --verify --quiet "refs/heads/$c" >/dev/null 2>&1; then base="$c"; break; fi
            done
        fi
        [ -n "$base" ] || base="$(git -C "$project_root" branch --show-current 2>/dev/null | tr -d '\r')"
    fi
    if [ -n "$base" ] && git -C "$project_root" rev-parse --verify --quiet "$base^{commit}" >/dev/null 2>&1; then
        ok "branch base: $base"
    else
        fail 15 "branch base '${base:-?}' não existe. Informe --base ou crie a branch (git branch -M main)."
        base=""
    fi

    # --- 8. Skills do fluxo na base (ou no usuário) -----------------------------------------
    # Todo `git ... "$base:caminho"` abaixo leva MSYS2_ARG_CONV_EXCL: com base de nome com `/`
    # (feat/…, chore/…) o Git Bash reescreve `base:.claude/…` para `base;.claude\…` e o git falha.
    if [ -n "$base" ]; then
        local s lacking=""
        for s in implement-and-evaluate implement-feature evaluator fix-eval-failures resolve-merge-conflicts; do
            if MSYS2_ARG_CONV_EXCL='*' git -C "$project_root" cat-file -e "$base:.claude/skills/$s/SKILL.md" 2>/dev/null; then :
            elif [ -f "$HOME/.claude/skills/$s/SKILL.md" ]; then :
            else lacking="$lacking $s"; fi
        done
        if [ -n "$lacking" ]; then
            fail 22 "skills ausentes na branch '$base' (e em ~/.claude/skills):$lacking. Um worktree nasce do COMMIT da base, não da árvore de trabalho: commite .claude/skills antes."
        else
            ok "skills do fluxo disponíveis (implement-and-evaluate, implement-feature, evaluator, fix-eval-failures, resolve-merge-conflicts)"
        fi
        # push-only só é seguro se o implement-and-evaluate da base entende `no pr`; senão a equipe
        # abriria PR contra a escolha do dono (o Step 7 dele abre PR sempre que há `success`).
        if [ "$delivery" = "push-only" ]; then
            local ie_text
            ie_text="$( { MSYS2_ARG_CONV_EXCL='*' git -C "$project_root" show "$base:.claude/skills/implement-and-evaluate/SKILL.md" 2>/dev/null
                          cat "$HOME/.claude/skills/implement-and-evaluate/SKILL.md" 2>/dev/null; } | tr -d '
')"
            if printf '%s' "$ie_text" | grep -q 'no pr'; then
                ok "implement-and-evaluate da base entende 'no pr' (delivery=push-only)"
            else
                fail 26 "delivery=push-only exige que o implement-and-evaluate da base entenda o override 'no pr' (hoje o Step 7 dele abre PR sempre que há success). Acrescente o override a ele e commite, ou use delivery=pr."
            fi
        fi
        # Guias do projeto são opcionais, mas informamos o que as equipes vão encontrar.
        if MSYS2_ARG_CONV_EXCL='*' git -C "$project_root" cat-file -e "$base:CLAUDE.md" 2>/dev/null; then info "CLAUDE.md presente na base: as equipes o seguem."
        else info "sem CLAUDE.md na base: valem os padrões da skill."; fi
        if git -C "$project_root" ls-tree -r --name-only "$base" -- .claude/rules 2>/dev/null | grep -q .; then info ".claude/rules presente na base: as equipes as seguem."
        else info "sem .claude/rules na base."; fi
        if [ ! -e "$project_root/.gitignore" ] || ! git -C "$project_root" check-ignore -q ".claude/worktrees/x" 2>/dev/null; then
            warn ".claude/worktrees/ não está no .gitignore: o checkout principal mostrará os worktrees como não rastreados. Adicione a linha '.claude/worktrees/' e commite."
        fi
    fi

    # --- 9. Identidade e remoto (sem isso o commit/push da equipe falha dentro da aba) ------
    local gname gemail
    gname="$(git -C "$project_root" config user.name 2>/dev/null | tr -d '\r')"
    gemail="$(git -C "$project_root" config user.email 2>/dev/null | tr -d '\r')"
    if [ -z "$gname" ] || [ -z "$gemail" ]; then
        fail 23 "git sem user.name/user.email: os commits das equipes falhariam. Configure (git config user.name ...; git config user.email ...)."
    else
        ok "identidade git: $gname <$gemail>"
    fi
    if timeout -k 5 20 git -C "$project_root" remote get-url origin >/dev/null 2>&1; then
        ok "remoto origin configurado"
    else
        fail 24 "remoto 'origin' ausente: as equipes não conseguem subir a branch (git remote add origin <url>)."
    fi

    # --- 9b. Confiança do Claude na pasta do projeto ----------------------------------------
    # Cada aba roda `claude` num worktree novo. Se a raiz do projeto não está marcada como
    # confiável no config do Claude, ele abre o diálogo "confiar nesta pasta" e a aba trava
    # esperando uma resposta até o timeout. O diálogo de um worktree grava a confiança na raiz
    # do repositório principal; por isso a checagem olha a raiz (e seus ancestrais).
    local cj="${WAVE_CLAUDE_JSON:-$HOME/.claude.json}" trust_root trust_verdict
    trust_root="$(cygpath -m "$project_root" 2>/dev/null || printf '%s' "$project_root")"
    if [ -z "${py:-}" ]; then
        :  # sem python o pré-voo já reprovou acima
    elif [ ! -f "$cj" ]; then
        warn "não achei $cj: não consegui verificar se o Claude já confia em '$trust_root'. Se a aba mostrar 'confiar nesta pasta', responda uma vez; para evitar, abra o claude nessa pasta antes da onda."
    else
        trust_verdict="$("$py" -I - "$cj" "$trust_root" 2>/dev/null <<'PYEOF'
import json, sys
def norm(p):
    return p.replace("\\", "/").rstrip("/").lower()
try:
    projects = json.load(open(sys.argv[1], encoding="utf-8")).get("projects", {})
except Exception:
    print("erro")
    sys.exit(0)
trusted = {norm(k) for k, v in projects.items() if isinstance(v, dict) and v.get("hasTrustDialogAccepted")}
cur = norm(sys.argv[2])
while True:
    if cur in trusted:
        print("confiavel")
        break
    parent = cur.rsplit("/", 1)[0] if "/" in cur else ""
    if not parent or parent == cur or parent.endswith(":"):
        print("nao")
        break
    cur = parent
PYEOF
)"
        case "$trust_verdict" in
            confiavel) ok "o Claude já confia na pasta do projeto ($trust_root)" ;;
            nao) fail 27 "o Claude ainda não confia em '$trust_root': cada aba abriria o diálogo 'confiar nesta pasta' e a equipe ficaria parada até o timeout. Abra o claude uma vez nessa pasta (cd '$trust_root' && claude), aceite o diálogo, saia e rode a onda de novo." ;;
            *) warn "não consegui ler a confiança do Claude em $cj; se a aba mostrar 'confiar nesta pasta', responda uma vez." ;;
        esac
    fi

    # --- 10. Assinatura de commits ----------------------------------------------------------
    local gpgfmt gpgsign
    gpgfmt="$(git -C "$project_root" config gpg.format 2>/dev/null | tr -d '\r')"
    gpgsign="$(git -C "$project_root" config commit.gpgsign 2>/dev/null | tr -d '\r')"
    if [ -n "$signing_key" ]; then
        if [ ! -f "$signing_key" ]; then
            fail 20 "WAVE_SIGNING_KEY aponta para '$signing_key', que não existe. Corrija o caminho ou remova a variável."
        elif [ "$gpgfmt" != "ssh" ]; then
            fail 20 "WAVE_SIGNING_KEY só vale com 'gpg.format=ssh' (atual: '${gpgfmt:-openpgp}'). Ajuste a configuração git ou remova a variável."
        else
            ok "chave de assinatura das equipes: $signing_key"
            [ "$gpgsign" = "true" ] || warn "WAVE_SIGNING_KEY definida mas commit.gpgsign não é 'true': os commits sairão sem assinatura."
        fi
    elif [ "$gpgsign" = "true" ]; then
        warn "commit.gpgsign=true usando a configuração do repositório: se a chave tiver senha/passphrase, a aba da equipe trava pedindo-a. Use uma chave sem passphrase ou o ssh-agent, ou defina WAVE_SIGNING_KEY."
    fi

    # --- 11. Espaço em disco (free_mb nunca usa df, que trava no Git Bash; falha vira aviso) ------
    local free=""
    free="$(free_mb "$project_root")"
    case "$free" in
        ''|*[!0-9]*) warn "não consegui medir o espaço livre em disco (a consulta ao volume falhou ou demorou); confirme que há pelo menos ${min_free_mb} MB." ;;
        *)
            if [ "$free" -lt "$min_free_mb" ]; then
                fail 18 "espaço livre insuficiente: ${free} MB (mínimo ${min_free_mb} MB; cada worktree replica o projeto e o ambiente da equipe). Libere espaço ou reduza max-parallel."
            else
                ok "espaço livre: ${free} MB"
            fi ;;
    esac

    # --- 12. Comando de verificação do projeto (informativo) --------------------------------
    verify_cmd="$(discover_verify_cmd)"
    if [ -n "$verify_cmd" ]; then
        info "comando de verificação descoberto: $verify_cmd (as equipes devem rodá-lo antes de declarar 'pronto')."
    else
        info "comando de verificação NÃO descoberto (sem Makefile/package.json/pyproject com alvo conhecido): as equipes seguem o CLAUDE.md e nunca declaram verde sem ter rodado algo."
    fi
}

discover_verify_cmd() {
    local t
    if [ -f "$project_root/Makefile" ]; then
        for t in verificar verify check test lint; do
            if grep -qE "^${t}[[:space:]]*:" "$project_root/Makefile" 2>/dev/null; then echo "make $t"; return 0; fi
        done
    fi
    if [ -f "$project_root/package.json" ]; then
        for t in verify check test lint; do
            if grep -qE "\"${t}\"[[:space:]]*:" "$project_root/package.json" 2>/dev/null; then echo "npm run $t"; return 0; fi
        done
    fi
    if [ -f "$project_root/pyproject.toml" ] || [ -d "$project_root/tests" ]; then
        if grep -qs pytest "$project_root/pyproject.toml"; then
            if [ -f "$project_root/uv.lock" ]; then echo "uv run pytest"; else echo "pytest"; fi
            return 0
        fi
    fi
    return 0
}

check_plan() {
    # --- tail -------------------------------------------------------------------------------
    case "$tail_arg" in
        *';'*) fail 19 "o tail contém ';' (o wt o trata como separador de subcomandos): remova-o. Tail: '$tail_arg'" ;;
        *$'\n'*|*$'\r'*) fail 19 "o tail contém quebra de linha: remova-a." ;;
        *) ok "tail sem caracteres reservados do wt" ;;
    esac
    case "$tail_arg" in *'"'*) warn "o tail contém aspas duplas; evite-as para não quebrar a linha de comando do wt." ;; esac

    [ -n "$features" ] || return 0

    # --- comprimento dos caminhos (MAX_PATH = 260 no Windows) -------------------------------
    local pair fid slug wt_path wlen worst=0 worst_id="" wave_len
    wave_len=$(( ${#project_root} + 60 ))
    for pair in $(printf '%s' "$features" | tr ',' ' '); do
        fid="${pair%%:*}"; slug="${pair#*:}"
        wt_path="$project_root/.claude/worktrees/${fid}-${slug}"
        wlen="$(cygpath -w "$wt_path" 2>/dev/null | tr -d '\r\n' | wc -c | tr -d ' ')"
        [ -n "$wlen" ] && [ "$wlen" -gt 0 ] || wlen=${#wt_path}
        if [ "$wlen" -gt "$worst" ]; then worst="$wlen"; worst_id="$fid"; fi
    done
    if [ "$worst" -gt 200 ]; then
        fail 17 "caminho de worktree com $worst caracteres ($worst_id): o limite do Windows é 260 e o projeto ainda cria subpastas dentro dele. Mova o projeto para um caminho mais curto ou encurte o slug da funcionalidade."
    elif [ "$worst" -gt 150 ]; then
        warn "caminho de worktree com $worst caracteres ($worst_id): perto do limite de 260 do Windows; arquivos profundos (node_modules, .venv) podem falhar."
    else
        ok "caminhos de worktree curtos (maior: $worst caracteres)"
    fi
    [ "$wave_len" -gt 200 ] && warn "o diretório da onda pode passar de 200 caracteres; prefira um projeto em caminho mais curto."

    # --- trinca spec/plan/contract commitada na base ----------------------------------------
    if [ "$repo_ok" -eq 1 ] && [ -n "$base" ]; then
        local f missing_files=""
        for pair in $(printf '%s' "$features" | tr ',' ' '); do
            fid="${pair%%:*}"; slug="${pair#*:}"
            for f in spec.md plan.md contract.md; do
                MSYS2_ARG_CONV_EXCL='*' git -C "$project_root" cat-file -e "$base:${docs_dir}/${fid}-${slug}/$f" 2>/dev/null \
                    || missing_files="$missing_files ${docs_dir}/${fid}-${slug}/$f"
            done
        done
        if [ -n "$missing_files" ]; then
            fail 25 "arquivos ausentes na branch '$base':$missing_files. Gere com o spec-writer e commite antes; o worktree nasce do commit."
        else
            ok "spec.md, plan.md e contract.md de todas as funcionalidades estão em '$base'"
        fi
    fi
}

[ "$stage" = "env" ] || [ "$stage" = "all" ] && check_env
[ "$stage" = "plan" ] || [ "$stage" = "all" ] && {
    # No estágio 'plan' isolado, ainda precisamos de repo_ok e base.
    if [ "$stage" = "plan" ]; then
        if [ -n "$toplevel" ] && git -C "$project_root" rev-parse --verify --quiet HEAD >/dev/null 2>&1; then repo_ok=1; fi
        if [ -z "$base" ] && [ "$repo_ok" -eq 1 ]; then
            base="$(git -C "$project_root" symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null | tr -d '\r')"; base="${base#origin/}"
            [ -n "$base" ] || { git -C "$project_root" rev-parse --verify --quiet refs/heads/main >/dev/null 2>&1 && base=main; }
            [ -n "$base" ] || { git -C "$project_root" rev-parse --verify --quiet refs/heads/master >/dev/null 2>&1 && base=master; }
        fi
    fi
    check_plan
}

# ---------------------------------------------------------------------------------------------
# Saída
# ---------------------------------------------------------------------------------------------
if [ -n "$emit_file" ] && [ "$first_code" -eq 0 ]; then
    {
        printf 'base=%s\n' "$base"
        printf 'project_root=%s\n' "$project_root"
        printf 'delivery=%s\n' "$delivery"
        printf 'verify_cmd=%s\n' "$verify_cmd"
        printf 'signing_key=%s\n' "$signing_key"
        printf 'gh_config_dir=%s\n' "$gh_config_dir"
    } | write_atomic "$emit_file" || warn "não consegui gravar $emit_file"
fi

if [ "$first_code" -ne 0 ]; then
    printf '\nPRÉ-VOO REPROVADO (%s falha(s)); nada foi criado. Código de saída: %s\n' "$nfail" "$first_code"
    echo "RESULT=fail"
    exit "$first_code"
fi
printf '\nPRÉ-VOO APROVADO.\n'
echo "RESULT=ok"
echo "BASE=$base"
exit 0
