---
name: resolve-merge-conflicts
description: Resolve conflitos de merge de uma feature. Use quando (1) um merge deixou conflitos na árvore de trabalho (informe `conflicted-files=`) ou (2) receber a referência de uma PR (`pr=<número|URL|branch>`) — nesse caso busca a base da PR, traz a base para o branch atual (que precisa ser o head da PR, sem trocar de branch) e resolve os conflitos que surgirem. Valida pelos quality gates e testes do projeto e produz um commit de merge (`merge: …`). Não faz review da PR e não corrige falhas de avaliação (para isso, use `fix-eval-failures`). Em português: "resolver conflitos de merge/PR".
---

# Resolve Merge Conflicts

Resolve conflitos de merge para uma única feature. Faz **uma** coisa: leva o branch atual a um estado mesclado, coerente e validado, e registra isso em um commit de merge.

Não é review: não lê o diff da PR para procurar defeitos nem dá veredito. Não corrige itens reprovados de avaliação: isso é `fix-eval-failures`. Não faz push, não abre PR e não troca de branch.

Somente leitura em `contract.md`, `spec.md`, `plan.md`, no histórico de `eval-report-*.md` e em qualquer pasta de feature vizinha. Só altera os arquivos em conflito (e o que a resolução exigir), mais o objeto de commit.

## IDIOMA DA SAÍDA — pt-BR

O relatório no chat, os soft-fails e as mensagens de aborto são escritos em português do Brasil. Se o `CLAUDE.md` ou as `.claude/rules/` do projeto fixarem outro idioma, siga o projeto. Ficam **literais**: valores de status, IDs, nomes de arquivo, chaves de JSON e o prefixo da mensagem de commit (`merge: …`), cujo restante segue o idioma das regras do projeto. As mensagens de aborto entre aspas neste documento (algumas em inglês) são exemplos de conteúdo: emita-as em pt-BR.

## RELÓGIO — nunca estime a hora

Todo horário que esta skill grava (`updated_at` e qualquer data em relatório ou commit) vem do relógio da máquina: rode `date -u +%Y-%m-%dT%H:%M:%SZ` no Bash no momento em que precisar. Nunca estime, arredonde nem invente uma hora a partir da conversa.

## ENTRADA

Texto livre com os campos abaixo.

- **feature** — ID da feature (`F03`), pasta, arquivo dentro da pasta ou nome aproximado. É resolvido para uma pasta que contenha `contract.md` + `spec.md` + `plan.md` (dá o contexto da resolução).
- **pr** — `<URL|número|nome-do-branch>`. Mutuamente exclusivo com `conflicted-files`. A skill busca os metadados com `gh pr view`, exige que o branch atual seja o head da PR, traz a base da PR para o branch atual e resolve os conflitos. O título e o corpo da PR ficam como contexto.
- **conflicted-files** — mutuamente exclusivo com `pr`; obrigatório quando `pr` está ausente. Lista, separada por vírgula ou espaço, de caminhos que hoje contêm marcadores `<<<<<<<` / `=======` / `>>>>>>>`. Normalmente obtida com `git diff --name-only --diff-filter=U`.
- **cycle** — inteiro ≥ 1; rótulo usado no commit. Padrão 1.
- **progress-path** (opcional) — caminho do `prd_progress.json`. Se omitido, procura o mais próximo subindo a partir do diretório atual (máx. 4 níveis). Ver **REGISTRO DE PROGRESSO**.

Se a entrada trouxer `eval-report=` ou `failed-items=` → aborta: `"falha de avaliação não é desta skill; use fix-eval-failures"`. Se trouxer `pr=` e `conflicted-files=` juntos → aborta citando os dois campos.

Exemplos:

```
feature=F03 pr=42 cycle=2
```

```
feature=F03 conflicted-files=src/session.py,src/main.py cycle=2
```

Se faltar ou não for possível resolver qualquer campo obrigatório → aborta citando o campo.

## SAÍDA

- 0 ou 1 commit de merge no branch atual. Só faz commit em caso de sucesso; em `gates-failed` ou `aborted` o merge permanece em andamento (nada commitado) para inspeção humana, e a saída diz `git merge --abort` como forma de desfazer.
- **Relatório no chat**, em pt-BR (os valores de status — `fixed`, `gates-failed`, `aborted` — ficam literais; o orquestrador os lê pelo JSON do subagente):

```
Resolve Merge Conflicts — F<ID> ciclo <N>

Status: fixed | gates-failed | aborted

PR: <ref> (<head> ← <base>)                 (quando pr= foi usado)
Arquivos em conflito: <lista>
Arquivos alterados: <lista>
Commit: <SHA> | (nenhum)

Validação:
  Gates: ✓ | ✗ (tentativa <N>/<orçamento>)
  Testes: ✓ | ✗ (tentativa <N>/<orçamento>)

Avisos não bloqueantes (soft-fails):
- <questão>

Motivo do aborto (se houver): <motivo>
```

---

## PASSOS DE EXECUÇÃO

### Passo 1 — Resolver a entrada

Interprete a entrada livre. Valide os campos e aborte com um motivo claro se algo estiver faltando, não puder ser resolvido ou for contraditório.

### Passo 2 — Iniciar o merge (somente com `pr=`)

1. Busque os metadados com `gh pr view <ref> --json baseRefName,headRefName,state,title,body,url`. Aborte se o `gh` não estiver instalado ou autenticado, se a PR não existir ou se o estado não for `OPEN`.
2. Verifique que o branch atual é igual ao `headRefName`. Se não for, aborte com `"PR head is <X>; current branch is <Y> — refusing to switch branches"`.
3. Verifique que a árvore de trabalho está limpa. Se estiver suja, aborte incluindo no motivo os caminhos que a sujam.
4. `git fetch origin <baseRefName>` e depois `git merge --no-ff --no-commit origin/<baseRefName>`. O `--no-commit` deixa o commit de merge para o Passo 6, com a mensagem certa, sem precisar de `--amend`.
5. Resultados:
   - **"Already up to date"** → não há o que mesclar: relate `fixed` com `Commit: (none)` e o soft-fail "branch already contains <base>"; encerre.
   - **Merge sem conflitos** (`.git/MERGE_HEAD` existe e `git diff --name-only --diff-filter=U` está vazio) → vá direto ao Passo 6 na **variante limpa**.
   - **Com conflitos** → continue no Passo 3.

Com `conflicted-files=` no lugar de `pr`, verifique que `.git/MERGE_HEAD` existe e que cada caminho da entrada aparece em `git diff --name-only --diff-filter=U`. Se o estado do merge não bater, aborte descrevendo a inconsistência.

### Passo 3 — Carregar o contexto

Leia os itens do `contract.md` (focando nas superfícies a que os arquivos em conflito pertencem) e as seções relevantes de Component Overview / Architecture do `spec.md`. Obtenha o conjunto canônico de conflitos em `git diff --name-only --diff-filter=U` — ele é a autoridade; se `conflicted-files=` foi informado e divergir, registre soft-fail e prossiga com o conjunto descoberto. Leia cada arquivo em conflito com os marcadores no lugar; leia os dois lados de todo bloco `<<<<<<< / ======= / >>>>>>>`. Quando `pr=` foi usado, o título e o corpo da PR fazem parte desse contexto — descrevem a intenção do lado que está entrando.

### Passo 4 — Resolver

Em cada arquivo em conflito, edite para remover os marcadores e produzir uma versão mesclada coerente. Regras de resolução, em ordem:

1. **A intenção do spec/contrato vence.** Quando os dois lados divergem sobre algo que o spec ou o contrato definem (assinatura de função, caminho de rota, coluna de schema), siga o que o spec/contrato dizem.
2. **Merges aditivos combinam.** Quando os dois lados acrescentam a uma lista (imports, definições de rota, campos de schema) sem entradas sobrepostas, fique com a união — as duas adições, sem duplicatas.
3. **Alterações conflitantes na mesma linha:** prefira o lado do branch da feature (o lado em que o chamador desta skill está trabalhando). Documente a escolha no corpo do commit.
4. **Realmente irreconciliável** (intenções incompatíveis e o contrato não define), ou **arquivo binário** em conflito: aborte com o motivo `"unresolvable conflict in <file>: <descrição em uma linha>"`. Não entregue uma resolução pela metade.

**As convenções do projeto são autoritativas.** Respeite as regras que o próprio projeto documenta (`CLAUDE.md`, `.claude/rules/`, `README*`): o resultado do merge deve estar em conformidade por construção (regras de arquitetura para artefatos de backend, regras de design system para artefatos de frontend etc.), e não remendado depois que os gates falharem.

Depois de resolver todos os arquivos, faça `git add` em cada um, **por nome**.

### Passo 5 — Validar

Execute os quality gates e os testes. **Descubra os dois comandos no projeto — não os fixe no código.**

- **Gates** — leia a seção `## Quality gates` do contrato e execute o comando literal de cada entrada. Se o contrato não tiver a seção, use o que a documentação do projeto indicar; se nada estiver declarado, registre o soft-fail "no gates declared in contract or project docs; skipping gate validation" e siga para os testes.
- **Testes** — descubra o comando nos manifestos/scripts do projeto (`package.json`, `Makefile`, `Taskfile`, `pyproject.toml` etc.).

**Orçamento interno de retentativas: 3 tentativas com gates ou testes em vermelho.** O orçamento é compartilhado entre gates e testes. Se a validação não ficar verde dentro do orçamento, relate `gates-failed`; não faça commit; o merge permanece em andamento para inspeção humana. **Falhas pré-existentes** (vermelhas já na entrada, não atribuíveis à resolução) não contam contra o orçamento: registre em `Soft-fails`.

Na variante limpa (merge sem conflitos), a validação é dispensada: o chamador reavalia o estado mesclado depois.

### Passo 6 — Commit

Faça o commit do merge com `git commit -m "<mensagem>"` (o `--no-commit` do Passo 2 deixou o merge pendente; **não use `--amend`**). Duas variantes:

- **Conflitos resolvidos:**
  ```
  merge: resolve conflicts from <base> into <head> (cycle <N>)

  Resolved files:
  - <path>
  - <path>
  ```
- **Merge limpo** (sem conflitos):
  ```
  merge: bring <base> into <head> (cycle <N>) — clean
  ```

Quando a entrada foi `conflicted-files=` (o merge já estava em andamento, iniciado por quem chamou), use `<base>` e `<head>` do que o git informa (`MERGE_HEAD` e o branch atual).

Restrições: não pule hooks (`--no-verify`); não faça amend; não faça push; não crie nem troque de branch. Um commit por invocação. Se um hook de commit falhar, corrija a causa e refaça o stage; não o contorne.

### Passo 7 — Relatório

Emita o relatório de chat mostrado em SAÍDA. Status:

- `fixed` — merge concluído e commitado (ou nada a mesclar).
- `gates-failed` — orçamento esgotado com gates ou testes vermelhos; sem commit; merge em andamento.
- `aborted` — a checagem prévia falhou, a PR não está aberta, o branch não é o head, a árvore estava suja ou há conflito irreconciliável; sem commit; se um merge foi iniciado por esta skill, ele fica em andamento para inspeção (desfaz-se com `git merge --abort`).

---

## REGISTRO DE PROGRESSO

Igual ao de `fix-eval-failures`: incrementa `cycles` em um `prd_progress.json` compartilhado a cada execução, restrito à entrada da feature alvo.

**Localizando o arquivo:** `progress-path=<caminho>` se informado; senão o `prd_progress.json` mais próximo subindo a partir do diretório atual (máx. 4 níveis). Se não achar, registre em `Soft-fails` "progress file not found, cycles not tracked" e siga: o trabalho nunca é bloqueado por isso.

**Regra de escopo:** nunca toque em entrada de outra feature, em campos de nível superior (`schema_version`, `prd_path`, `generated_at`) nem em `status`.

**Escrita — uma vez por execução, depois que o Passo 1 tiver sucesso:** `cycles` ← valor anterior + 1; `updated_at` ← agora (RFC 3339 UTC); todo o resto intocado. Falha ao ler, interpretar ou gravar → `Soft-fails` e pula a escrita. O incremento acontece no **início** do trabalho.

---

## REGRAS

**Sempre:**

- Resolva a referência da feature por ID, pasta, arquivo dentro da pasta ou nome aproximado.
- Use `git merge --no-ff --no-commit` ao iniciar o merge e `git commit -m` para concluí-lo.
- Faça stage por nome de arquivo e produza exatamente um commit por invocação bem-sucedida, no branch atual.
- Descubra os comandos de validação em tempo de execução.
- Deixe o merge em andamento (sem commit) quando não conseguir concluir.

**Nunca:**

- Modifique `contract.md`, `spec.md` ou `plan.md`; pastas de outras features; ou `eval-report-*.md` anteriores.
- Troque, crie ou apague branches. Faça push. Abra PR. Faça merge de PR.
- Use `git commit --amend`, `--no-verify`, `git add -A` ou `git add .`.
- Entregue uma resolução pela metade ou apague um lado do conflito sem uma regra de resolução que o justifique.
- Faça review do conteúdo da PR.

---

## OVERRIDES

Overrides livres reconhecidos (grafia literal em inglês, pois é o que o orquestrador envia):

- `max <N> retries` — ajusta o orçamento de retentativas dos gates. Padrão 3.
- `dry-run` — resolve e valida, mas pula o commit. O merge fica em andamento.
- `skip gates` — pula a fase de gates; só os testes rodam.

Overrides não reconhecidos ou contraditórios → vale o padrão, registrado em `Overrides ignored` no relatório.

---

## CASOS LIMITE

- **A PR não está `OPEN`** → aborte: "PR <ref> is <state>; refusing to merge".
- **O branch atual não é o head da PR** → aborte sem trocar de branch (Passo 2).
- **A árvore de trabalho está suja ao iniciar com `pr=`** → aborte listando os caminhos.
- **`conflicted-files=` não bate com o estado do git** (sem `MERGE_HEAD`, ou arquivo que não está em conflito) → aborte descrevendo a inconsistência; se só divergir em parte, use o conjunto descoberto e registre soft-fail.
- **Conflito irreconciliável ou arquivo binário** → `aborted` com `"unresolvable conflict in <file>: …"`; merge em andamento.
- **Já existe um merge em andamento quando `pr=` é informado** → aborte: "a merge is already in progress; finish or abort it first".
- **Comandos de validação não encontrados** → registre cada ausente em `Soft-fails`; se faltarem gates e testes, aborte: "no validation commands available; can't verify the merge would not regress".
- **Falhas de teste pré-existentes** → `Soft-fails`; não contam contra o orçamento.
- **O hook de commit rejeita o merge** → corrija a causa e refaça o stage; se não conseguir, `gates-failed`.
