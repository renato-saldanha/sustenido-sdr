---
name: implement-and-evaluate-wt
description: Despacha uma onda inteira do PRD em paralelo no Windows, criando um git worktree isolado + uma aba do Windows Terminal (`wt`) por funcionalidade, cada uma rodando `/implement-and-evaluate` de forma independente dentro do Git Bash. Agnóstica de projeto — segue o CLAUDE.md e as .claude/rules/ do repositório onde roda, se existirem. A sessão principal (Main) só orquestra o despacho (pré-voo, worktrees, abas, limite de concorrência), consulta o estado com `wave-tick.sh` até todas as equipes chegarem a um status terminal, emite um único relatório no chat e grava `wave-status.md`. Entrega padrão `delivery=pr`: cada equipe sobe a própria branch e abre a própria PR; o merge é sempre do dono, com confirmação explícita. `delivery=push-only` sobe a branch sem PR. Falhas viram status com `abort_reason`, nunca silêncio; o que a onda criou e não tem trabalho é desfeito (`rollback.sh`). Exige Windows com Windows Terminal e Git Bash; fora do Windows, use `/implement-and-evaluate` por funcionalidade. Use quando o usuário quiser conduzir uma onda inteira de forma concorrente no Windows — por exemplo `/implement-and-evaluate-wt wave 2`, `/implement-and-evaluate-wt F03,F05,F07`, `/implement-and-evaluate-wt wave 3 except F04 delivery=push-only`.
---

# Implement with Teammates (Windows Terminal)

Despachante de **nível de onda**, de ponta a ponta, para Windows. Onde o `implement-and-evaluate` conduz **uma** funcionalidade por `impl → eval → fix → eval → PR`, esta skill dispara **N equipes independentes** — uma por funcionalidade da onda —, cada uma no seu próprio git worktree e na sua própria aba do Windows Terminal, cada uma rodando a sua própria invocação de `/implement-and-evaluate`.

Cada aba é uma equipe independente; a semântica da onda (seleção, Fundações, status, relatório) vive nos arquivos de estado, não na janela. O timeout é imposto pelo driver de cada aba e o acompanhamento é feito pelo laço de consulta (`wave-tick.sh`).

A Main é **despachante e consolidadora**: valida o ambiente, cria os worktrees, abre as abas, limita a concorrência e depois consulta o estado. Ela nunca decide nada no meio de um ciclo de nenhuma equipe — isso fica inteiro dentro do `/implement-and-evaluate` de cada equipe.

## Princípios centrais

1. **Uma equipe por funcionalidade, um worktree por equipe, uma aba por equipe.** O paralelismo é físico (processos, árvores de trabalho e branches separados). Se a equipe precisar de recursos próprios (banco, porta), cria os seus e **só remove o que ela mesma criou**.
2. **Reutilize, não reinvente.** Cada equipe é literalmente `claude /implement-and-evaluate F<ID>` na sua aba. O laço de tentativas, o circuit-breaker, o diário e o fluxo de PR são da skill existente.
3. **Nenhuma orquestração da Main durante os ciclos.** A Main não supervisiona ciclos, não intervém em equipes travadas e não reescreve artefatos das equipes. Despacha, espera e consolida.
4. **Independência acima de coordenação.** A falha de uma equipe não aborta as outras. Fechar a sessão Main não mata as abas.
5. **O timeout é do driver, não da Main.** O Windows Terminal não deixa a Main fechar uma aba de fora; por isso `team-driver.sh` roda o claude sob `timeout` e grava `status=timeout`.
6. **Nada falha em silêncio e nada fica pela metade.** O pré-voo reprova antes de qualquer efeito colateral; todo caminho de erro grava `abort_reason`; o que a onda criou e não tem trabalho é desfeito; rodar o tick de novo é seguro. Veja **GARANTIAS DE ROBUSTEZ**.

---

## Regras do projeto (precedem qualquer instrução abaixo)

1. **Leia e obedeça o projeto.** Se existirem, valem `CLAUDE.md` (raiz e de pacote) e `.claude/rules/`; onde o texto desta skill contradiz o projeto, **vale o projeto**. Onde o projeto é omisso, valem os padrões desta seção. Esta skill não assume nenhuma regra, comando, banco ou convenção que o projeto não declare.
2. **Entrega.** `delivery=pr` (padrão): cada equipe, ao terminar com `success`, sobe a própria branch `feat/F<ID>-<slug>` e **abre a própria PR** (fluxo do `/implement-and-evaluate`). `delivery=push-only`: sobe a branch e **não** abre PR. Nos dois modos, **nenhum agente da onda faz merge de PR, `git rebase`, `git reset --hard`, `git commit --amend` nem force push; o merge é do dono, com confirmação explícita, ato a ato** (a confirmação de um ato não vale para o próximo). Nenhum agente commita, edita ou faz push direto na branch padrão. A Main nunca commita código nem edita código-fonte.
3. **Padrões de commit** (quando o projeto não define outros): assinatura mantida como o repositório configura (nunca desligar); um commit por fase concluída do `plan.md` e um por ciclo de correção, só com a verificação do projeto verde; mensagem `feat(F<ID>): …` / `fix(F<ID>): …` no idioma do projeto, no imperativo, curta. Proibidos: `--no-verify`, `git add -f`/`-A`/`.`, desligar a assinatura.
4. **"Pronto" exige evidência.** A verificação é o comando que o projeto declara (o pré-voo informa o que descobriu: `make verificar|verify|check|test`, `npm run verify|check|test`, `pytest`). Se nenhum for descoberto, diga isso e rode o que existir; **nunca declare verde sem ter rodado algo**.
5. **Nada se edita para passar.** Snapshots, arquivos de referência, gabaritos, migrações já aplicadas e testes de segurança/isolamento não são alterados para um item ficar verde. Contornar um hook ou uma proteção do projeto só com autorização expressa do dono.
6. **Áreas sensíveis** que o projeto marque (por exemplo "zona vermelha" em `.claude/rules/`): o laço **para**, avisa qual regra está em jogo, faz a menor mudança, prova com teste e marca "revisão humana necessária"; o agente nunca aprova a própria mudança ali.
7. **Segredo nunca aparece em saída.** Só nome e tamanho; nunca `cat`/`head`/`grep` de valor em `.env*`, cofre ou credencial. PII nunca em claro.
8. **Escopo:** uma tarefa por vez; nada de iniciativa não pedida.
9. **Idioma:** relatórios e mensagens em pt-BR (os títulos que os modelos definem ficam como estão).

---

## ENTRADA

Texto livre; quatro famílias de tokens são reconhecidas, o resto é repassado.

### Família 1 — Seleção

| Forma | Efeito |
|---|---|
| `wave <N>` (ou `onda <N>`) | Todas as funcionalidades da Seção 8 do PRD na onda `<N>` com status em {`pending`, `fail`, `implemented`}. |
| `F0X,F0Y,...` | IDs explícitos. |
| `wave <N> except F0X[,F0Y]` | A onda menos as exclusões. |
| `wave <N> only F0X[,F0Y]` | A onda restrita às inclusões (interseção). |
| Mista: `F0X wave <N> except F0Y` | União dos IDs explícitos com a onda, depois as exclusões. |

A seleção DEVE resolver para ≥1 funcionalidade. Cada uma DEVE ter:
- `docs/F<ID>-<slug>/` com `spec.md`, `plan.md` e `contract.md`, **commitados na base** (o worktree nasce do commit; o pré-voo `--stage plan` confere);
- status em `prd_progress.json` fora de {`done`, `removed`, `pr-blocked`, `implementing`} (esses geram aviso, não aborto);
- todas as dependências da Seção 8 com status `done`, exceto uma **Fundação pendente desta seleção** (despachada só depois da Fundação; Passo 1.5).

### Família 2 — Overrides do despachante (valem para a onda, não são repassados)

| Override | Efeito | Padrão |
|---|---|---|
| `max-parallel=<N>` | Limite de equipes concorrentes. `N ≥ 1`. | `3` |
| `team-timeout=<N>m` | Timeout de relógio por equipe, imposto pelo `team-driver.sh`. | `90m` |
| `delivery=pr` \| `delivery=push-only` | Modo de entrega (ver Regras do projeto, item 2). `no pr` / `skip pr` são apelidos de `delivery=push-only`. | `pr` |
| `keep worktrees` | Obsoleto: todo worktree é mantido. Aceito e ignorado. | ligado |
| `clean worktrees` | Remove os worktrees na finalização, só a pedido do dono e nunca de equipe `timeout`; trabalho não publicado exige `y/N` (Passo 7.2). | desligado |
| `team-model=<alias>` | Modelo da sessão de cada aba (`claude --model <alias>`, aplicado pelo `team-driver.sh`). `<alias>` é `sonnet`, `opus`, `haiku`, `fable` ou um ID `claude-…`. Não afeta o modelo dos subagentes do `/implement-and-evaluate` (esses seguem `model=` / `model-<papel>=`, Família 3). | modelo padrão da CLI/settings |
| `progress-path=<path>` | Caminho único de `prd_progress.json` para todas as equipes (Regime B, Passo 7.1). **Só chega às equipes se for acrescentado ao `tail`** (o driver repassa apenas o tail): a Main o acrescenta (`progress-path=<abs>`) ao `--tail` do Passo 3. | automático |

### Família 3 — Overrides repassados

Tudo o que está na gramática do `/implement-and-evaluate` e não está na Família 4 vai literalmente ao `/implement-and-evaluate` de cada equipe (`max <N> retries`, `no retries`, `unlimited retries`, `keep eval env`, `model=<alias>`, `model-<papel>=<alias>`; os dois últimos escolhem o modelo dos subagentes de cada papel, ver o `/implement-and-evaluate`). **O tail não pode conter `;`** (o `wt` o trata como separador de subcomandos; o pré-voo reprova com código 19).

### Família 4 — Bloqueados

| Override | Ação |
|---|---|
| `pause between cycles`, `pause between phases` | Abortar: `"'pause between cycles/phases' incompatível com onda paralela; invoque /implement-and-evaluate por funcionalidade para execuções passo a passo"`. |
| `pr`, `open pr`, `draft pr` | Não repassados (a PR já é o padrão em `delivery=pr`); listados em "Overrides ignored". |

Interprete a Família 2 (maior correspondência primeiro), depois a 4, e deixe o resto como o **`tail`**. Valor inválido na Família 2 (`max-parallel=five`, `team-timeout=2hours`, `delivery=x`) aborta mostrando o texto ofensor e o formato esperado.

---

## SAÍDA

1. **Janela do Windows Terminal** `iaet-<wave-tag>-<run-id>` com a aba `dashboard` (`dashboard-loop.sh`, redesenha a cada 5 s) e uma aba por funcionalidade `<F-ID>-<slug>` (`team-driver.sh`).
2. **Diretório da onda** `.claude/worktrees/.wave-<run-id>/`: `wave.lock`, `wave.meta`, `queue.txt`, `waiting.txt`, `created.log`, `soft-fails.txt`, `status/F<ID>.status` (+ `.hb`, `.start`), `dispatch/`, os scripts copiados e, no fim, `wave-status.md`.
3. **Worktrees** `.claude/worktrees/F<ID>-<slug>/` (sempre mantidos; removidos só com `clean worktrees`).
4. **Artefatos por equipe** (do `/implement-and-evaluate`, dentro de cada worktree): `docs/F<ID>-<slug>/orchestration-<ts>.md`, `eval-report-<ts>.md`, a branch `feat/F<ID>-<slug>` com os commits e, em `delivery=pr`, a PR aberta.
5. **Relatório consolidado no chat**, conforme `references/wave-status-template.md`.

---

## PASSOS DE EXECUÇÃO

`<SKILL>` abaixo é a pasta desta skill (onde está este `SKILL.md`). Todos os scripts rodam no Git Bash (a ferramenta Bash da Main já é Git Bash). **Cada script é a fonte da verdade do seu passo: chame-o, não reimplemente.**

### Passo 0 — Pré-voo de ambiente (antes de qualquer efeito colateral)

```bash
"<SKILL>/scripts/preflight.sh" --stage env --delivery <pr|push-only> --emit "$TMP/preflight.env"
```

Confere: Windows/Git Bash; `wt.exe`, `git`, `claude`, `timeout`, `cygpath`; `python` utilizável (o `python3` pode ser o atalho da Microsoft Store); `gh` instalado e autenticado (só `delivery=pr`); repositório git com commit; sem merge/rebase/cherry-pick em andamento; branch base; skills `implement-and-evaluate`, `implement-feature`, `evaluator`, `fix-eval-failures`, `resolve-merge-conflicts` na base (ou em `~/.claude/skills`); `user.name`/`user.email`; remoto `origin`; `WAVE_SIGNING_KEY` coerente (se definida); **o Claude já confia na pasta do projeto** (no config do Claude; senão cada aba abriria o diálogo "confiar nesta pasta" e a equipe ficaria parada até o timeout, código 27 — a confiança de um worktree é registrada na raiz do repositório principal, então basta ter aberto o `claude` uma vez na raiz do projeto); espaço em disco; e informa o comando de verificação descoberto. **Qualquer reprovação aborta a skill** mostrando a saída do script e o código (tabela no cabeçalho do `preflight.sh`); nada foi criado. Guarde `base` e `verify_cmd` do arquivo `--emit`.

Avisos (`[aviso]`) não reprovam, mas devem ir ao relatório como soft-fail.

### Passo 1 — Resolver a entrada

1.1 — `<run-id>` = timestamp ISO 8601 normalizado para nome de arquivo (ex.: `2026-05-02T18-02-13Z`). 1.2 — `<wave-tag>` = `wave-<N>` se a entrada tem `wave <N>`/`onda <N>`; senão `adhoc`.

1.3 — Interprete as famílias (ENTRADA). Aborte em valor inválido da Família 2 ou token da Família 4 que aborta.

1.4 — **Resolva a seleção em pares `(feature_id, slug)`.**
- Com `wave <N>`: use `prd_progress.json` (campos `features.<ID>.wave` e `dependencies`), procurado subindo a partir do CWD (no máximo 4 níveis), depois em `docs/prd/` e `docs/`. Só sem ele, leia a Seção 8 do PRD (`prd.md`, `PRD.md`, `docs/prd/PRD.md`, `docs/PRD.md`). Aplique `except`/`only`; ordene pelo ID.
- Slug: varra `docs/` atrás de `F<ID>-*/`. Zero → aborte `"Nenhuma pasta de docs encontrada para F<ID>; esperava-se docs/F<ID>-<slug>/. Rode o spec-writer primeiro."`; mais de uma → aborte listando as candidatas.
- Registre `progress_relpath`: o caminho de `prd_progress.json` relativo à raiz do repositório (vazio se não existir).
- Sem PRD nem `prd_progress.json` → aborte: `"Nem prd_progress.json nem o PRD foram encontrados no CWD, até 4 níveis acima, nem em docs/; não é possível resolver 'wave <N>'. Passe IDs explícitos de funcionalidade ou rode da raiz do projeto."`.

1.5 — **Valide cada funcionalidade:**
- Status em `prd_progress.json`: `done`, `removed`, `pr-blocked` e `implementing` geram aviso (regressão, ressurreição, sobrescrita de tentativa de resolução, resíduo de execução caída), mas a funcionalidade entra; `pending`/`fail`/`implemented` sem aviso.
- Dependências (Seção 8): toda dependência não `done` deve ser uma **Fundação pendente da seleção** → registre `F<ID>>F<DEP>` em `waits`; senão aborte: `"F<ID> depende de F<DEP> (status=<S>), que não é uma Fundação pendente desta onda. Implemente F<DEP> antes com /implement-and-evaluate e rode de novo."`.
- **Sequenciamento das Fundações:** as Fundações pendentes da seleção rodam **uma de cada vez, na ordem da Seção 8** (registre-as, ordenadas, como `foundations`). Uma funcionalidade espera uma Fundação **somente se depender dela**; as demais despacham em paralelo desde o início. Como o worktree nasce do commit de `<base>`, uma funcionalidade em espera só é despachada quando a Fundação está `done` **na base** (a branch/PR da Fundação integrada pelo dono; Passo 6).
- ID explícito sem linha na Seção 8: pule a verificação de dependências, registre o soft-fail `"F<ID> fora da Seção 8 do PRD; validação de dependências ignorada"` e prossiga.

1.6 — Seleção vazia após os filtros → aborte explicando o conjunto resolvido.

1.7 — **Pré-voo do plano:**
```bash
"<SKILL>/scripts/preflight.sh" --stage plan --base <base> --delivery <d> \
    --tail "<tail>" --features "F03:video-upload,F05:transcription"
```
Reprova: tail com `;` (19), caminho de worktree acima de ~200 caracteres (17; o Windows limita em 260), `spec.md`/`plan.md`/`contract.md` ausentes na base (25).

### Passo 2 — Colisões (interativo, antes de qualquer criação)

2.1 — Para cada funcionalidade, **worktree e branch** independentes:
- **a) Worktree** `.claude/worktrees/F<ID>-<slug>/` já existe: meça `git -C <path> status --porcelain | wc -l` e `git rev-list --count <base>..feat/F<ID>-<slug>` e pergunte: `"O worktree de F<ID> já existe em <path> e tem <N> arquivos não commitados e <M> commits fora de <base>. Recriar APAGA esse trabalho (remove o worktree e força a remoção da branch). Recriar? [y/N]"`. Aceito (`y`/`yes`/`s`/`sim`): `git worktree remove --force <path>`, `git branch -D feat/F<ID>-<slug>`; não apague banco nem recurso nenhum (anote em Soft-fails o que a execução anterior possa ter deixado).
- **b) Branch** `feat/F<ID>-<slug>` existe sem worktree: pergunte `"A branch feat/F<ID>-<slug> já existe localmente (provavelmente órfã de uma execução anterior). Forçar a remoção? [y/N]"`; aceito → `git branch -D`.
- Qualquer outra resposta, em qualquer pergunta, aborta a **onda inteira** (nada foi criado ainda).

Mesmo que você pule este passo, o `wave-tick.sh` **recusa** (com `abort_reason=preexisting-worktree|preexisting-branch`) criar sobre worktree/branch que a onda não criou: nunca sobrescreve trabalho alheio.

### Passo 3 — Inicializar a onda

```bash
"<SKILL>/scripts/init-wave.sh" --run-id <run-id> --wave-tag <wave-tag> \
    --features "F03:video-upload,F05:transcription" --base <base> \
    --max-parallel <N> --team-timeout <N>m --delivery <pr|push-only> \
    --tail "<tail>" --progress-path "<abs ou vazio>" --progress-relpath "<rel ou vazio>" \
    --foundations "F01,F02" --waits "F06>F01" --team-model "<alias ou vazio>"
```

Cria `.claude/worktrees/.wave-<run-id>/`, a trava (`wave.lock`: PID vivo aborta com código 3; PID morto é sobrescrito e registrado), `wave.meta`, `status/`, `dispatch/`, `queue.txt`, `waiting.txt`, `created.log` e **copia** os scripts (sem link simbólico: no Windows exigiria privilégio). A última linha da saída é `WAVE_DIR=<caminho>`. O `wave.meta` guarda tudo de que as abas precisam (entrega, `signing_key`, `gh_config_dir`, `docs_dir`, `base`), porque **a aba nova do Windows Terminal não herda com segurança o ambiente de quem chamou o `wt`**. Variáveis lidas do seu ambiente e gravadas (sem segredos): `WAVE_SIGNING_KEY` (caminho da `.pub`, opcional) e `GH_CONFIG_DIR` (caminho do diretório do `gh`, opcional). Nenhum segredo é gravado em disco; credenciais devem estar no nível do usuário/do `gh`/do ssh-agent, não em variável da sessão.

### Passo 4 — Abrir a janela do Windows Terminal

```bash
"$WAVE_DIR/launch-tab.sh" "$WAVE_DIR" dashboard
```
`launch-tab.sh` é o único ponto que fala com o `wt.exe`: `wt -w iaet-<wave-tag>-<run-id> new-tab …` (a primeira chamada cria a janela nomeada, as seguintes adicionam abas). Se falhar, aborte a onda com o erro do `wt` (não despache às cegas).

### Passo 5 — Primeiro tick

```bash
"$WAVE_DIR/wave-tick.sh" "$WAVE_DIR"
```
Cria os worktrees (a partir de `<base>`), registra cada um em `created.log` **antes** de criá-lo, trava o despacho e abre as abas até `max-parallel`. **Se sair com código 1**, a falha já foi tratada (a equipe ficou `aborted` com `abort_reason`; se nada estava rodando, o que a onda criou e não tinha trabalho foi desfeito): mostre a mensagem de erro ao usuário e pare; não tente de novo às cegas.

O que o `team-driver.sh` faz em cada aba:
- recusa rodar se já houver outro driver vivo para a mesma funcionalidade;
- grava o status inicial (`status=running`, `driver_pid`) e mantém um heartbeat;
- lê o ambiente do `wave.meta` (nunca do ambiente herdado), entra no worktree e roda `claude --dangerously-skip-permissions [--model <team-model>] "/implement-and-evaluate F<ID> <tail>"` sob `timeout --foreground -k 30 <segundos>` (em `push-only` acrescenta `no pr` ao comando);
- ao sair, lê o bloco `## Final Verdict` do diário **desta execução** (mais novo que o início do driver) e grava o status terminal (`success`, `human-review-required`, `manual-pending`, `stuck`, `exhausted`, `aborted`, `pr-blocked`, ou `timeout`), sempre com `abort_reason` quando não for sucesso, mais `commits`, `pushed` e, em `delivery=pr`, a URL da PR (do diário ou de `gh pr list --head`);
- **vigia:** o `claude` interativo **não sai sozinho** ao fim do `/implement-and-evaluate` (volta ao prompt e espera). Por isso um vigia dentro do driver espera o bloco `## Final Verdict` do diário **desta execução**, dá `finish_grace_s` (padrão 90 s) para o `claude` terminar o relatório e então o encerra; o status ganha `ended_by=watcher`. O encerramento não é confundido com timeout: o driver só grava `timeout` se o relógio estourou de verdade;
- espera um Enter para a aba não fechar antes de o usuário ler a saída.

### Passo 6 — Esperar o status terminal e despachar o restante

A Main **não** fica bloqueada numa chamada Bash em primeiro plano (o teto é 10 minutos). Use `Monitor` sobre `status/` ou `ScheduleWakeup` em intervalos de **300 s** e, a cada tick:
```bash
"$WAVE_DIR/wave-tick.sh" "$WAVE_DIR"
```
Saída: `TICK_BUSY` (outro tick está rodando; não é erro) ou `RUNNING=… QUEUED=… WAITING=… SPAWNED=… TOTAL=…` e, se a onda acabou, `ALL_DONE`. O `wave-tick.sh`, em ordem:
1. pega a trava do tick (dois ticks simultâneos não duplicam nada);
2. **recupera o veredito antes de condenar:** se o diário desta execução já tem o `## Final Verdict` (a aba pode ter sido fechada depois de a equipe terminar), o status real é gravado com `recovered_from_journal=yes`, em vez de `aborted`. Só sem veredito é que marca como `aborted` (`crashed-without-status`) as equipes `running` cujo `driver_pid` morreu **e** cujo heartbeat envelheceu, e (`tab-did-not-start`) as despachadas cuja aba nunca gravou status dentro da carência. O **timeout** não é daqui: é do driver;
3. promove de `waiting.txt` para `queue.txt` as funcionalidades cuja Fundação está `done` em `<base>` (`foundation-done.sh` lê `git show <base>:<progress_relpath>`; na dúvida, não promove);
4. despacha da fila até `max-parallel` (Fundações são sequenciais; despacho já feito é ignorado);
5. imprime os totais.

`ALL_DONE` = fila vazia, nada rodando e `spawned + waiting ≥ total`. O que sobrar em `waiting.txt` não segura a onda aberta: vira `not-dispatched` no Passo 7. Ao ver `ALL_DONE`, siga ao Passo 7; senão agende o próximo tick e termine o turno. **Retomada:** se a sessão Main foi fechada, rodar `wave-tick.sh` à mão (ou pedir à Main que o rode) continua a onda do ponto em que parou.

6.2 — **Equipe em `timeout`:** o driver já matou o claude e gravou `status=timeout`. O worktree e a aba são preservados; `clean worktrees` não os apaga. `timeout` é terminal e vale `fail` na reconciliação (Passo 7.1).

### Passo 7 — Consolidar, finalizar, emitir o relatório

7.1 — **Reconcilie o `prd_progress.json` — só no Regime B.**
- **Regime A (sem `progress-path`, padrão):** cada equipe gravou na cópia do arquivo da própria branch; as gravações chegam à base quando o dono integra a branch/PR. **Não toque no `prd_progress.json` do checkout principal**: criaria estado sujo que bloqueia os merges. O retrato da onda vive no `wave-status.md`.
- **Regime B (`progress-path=<caminho absoluto>`):** as N equipes gravaram no mesmo arquivo, com risco de atualização perdida. A Main reconcilia como **único escritor**: para cada equipe, leia o `orchestration-<ts>.md` desta execução, mapeie o **Final Verdict.Status** para status/failure_reason/updated_at/completed_at/cycles/report_path (regras do bloco de finalização de **PROGRESS TRACKING** do `implement-and-evaluate`) e grave o arquivo inteiro de forma atômica. `timeout` → `status=fail`, `failure_reason="implement-and-evaluate-wt: wall-clock timeout (<Nm>) exceeded"`.
- Diário ausente ou ilegível, em qualquer regime: soft-fail e pule a equipe.

7.2 — **Os worktrees são mantidos (padrão).** Para cada equipe registre o caminho absoluto, a branch, `commits`, `pushed` e a URL da PR (dos campos do `status/F<ID>.status`; confirme `commits`/`pushed` com `git rev-list --count <base>..feat/F<ID>-<slug>` e `git rev-list --count origin/<branch>..<branch>`). `clean worktrees` remove os das equipes que não estão em `timeout`; antes de cada remoção rode `git -C <wt> status --porcelain` e `git rev-list --count <base>..<branch>`: com trabalho não commitado ou commits fora de `<base>`, liste e pergunte `y/N` (dispensado só para commits de branch já enviada ao remoto; trabalho **não commitado** sempre exige `y/N`); sem nenhum dos dois, `git worktree remove <wt>`. Sem `clean worktrees`, o dono remove cada worktree depois do merge.

**Push de contingência — só em `delivery=push-only`.** Para cada equipe `success` (e fora de qualquer área que exija aval humano: `human-review-required` fica de fora) cuja branch não está no remoto (`pushed=no`), a Main pode rodar `git -C <wt> push -u origin feat/F<ID>-<slug>` — nunca para a branch padrão, nunca com `--force`/`-f`/`--force-with-lease`. Push rejeitado (a branch remota divergiu): não force, não faça `pull`/`rebase`/`merge`; registre um Soft-fail e deixe ao dono. Em `delivery=pr` a Main **não** faz push nem abre PR: uma equipe `success` com `pr_warning=pr-nao-aberta` ou `push_warning=branch-nao-enviada` vai ao relatório com o comando manual para o dono.

7.3 — **Grave o `wave-status.md`** em `.claude/worktrees/.wave-<run-id>/wave-status.md`, conforme `references/wave-status-template.md`, **lendo os arquivos** (`status/*.status`, `created.log`, `soft-fails.txt`), não de memória. Além da tabela: calcule, só leitura, os caminhos alterados por mais de uma equipe (`git -C <wt> diff --name-only <base>...feat/F<ID>-<slug>` mais `git -C <wt> status --porcelain`, interseção) e liste em "Arquivos tocados por mais de uma equipe", com a ordem de merge sugerida (Fundações primeiro, depois a ordem da Seção 8); liste as funcionalidades que sobraram em `waiting.txt` como `not-dispatched` (`"F<ID> aguardou a Fundação F<DEP>; depois que o dono integrar F<DEP> em <base>, rode /implement-and-evaluate-wt F<ID>"`); leve para a linha da equipe qualquer `abort_reason`, `pr_warning`, `push_warning` ou sinalização de revisão humana.

7.4 — **Emita o relatório no chat** conforme a seção "Modelo do relatório no chat" do template (formato D: resumo compacto + detalhe por equipe que falhou).

7.5 — **Não libere a trava da onda.** Execuções novas usam run-id novo; a trava antiga serve só para perícia.

7.6 — **A janela do Windows Terminal continua aberta.** Informe o nome (`iaet-<wave-tag>-<run-id>`); o usuário inspeciona as abas das equipes que falharam e fecha a janela quando quiser. A Main não a fecha.

---

## GARANTIAS DE ROBUSTEZ

Cada item abaixo é implementado por um script e exercitado pelo `scripts/selftest.sh`.

| Garantia | Como |
|---|---|
| **Aborta antes de criar qualquer coisa** | `preflight.sh` (Passos 0 e 1.7) coleta todas as falhas e sai com código distinto (10 a 25). Nada é criado antes dele aprovar. |
| **Sem estado pela metade** | Cada worktree/branch é registrado em `created.log` **antes** de ser criado. Falha no primeiro `git worktree add` ou no `wt` ⇒ `rollback.sh --all` automático; falha depois ⇒ só aquela equipe. O rollback **nunca** toca em worktree/branch preexistente, com arquivos modificados ou com commits fora da base, nem em equipe `running`; o que não puder remover é listado como `MANTIDO`. |
| **Idempotência / retomada** | Trava do tick (`.tick.lock`), trava de despacho (`dispatch/<F-ID>.lock`) e trava de driver (`dispatch/<F-ID>.driver`): ticks simultâneos, tick repetido, retomada após fechar a Main e aba aberta duas vezes não duplicam worktree nem equipe. |
| **Falha sempre tem motivo** | Todo status `aborted`/`timeout` carrega `abort_reason` (tabela no template). Um `trap EXIT` no driver transforma saída inesperada em `aborted` com motivo. |
| **Morte de driver não é adivinhada** | `kill -0` sozinho pode errar no Windows; o `wave-tick.sh` só declara `crashed-without-status` com PID morto **e** heartbeat velho. Aba que nunca subiu vira `tab-did-not-start`. |
| **Estado em disco íntegro** | Escrita atômica (arquivo temporário + `mv`, com nova tentativa para o bloqueio momentâneo do Windows); leitura tolerante a CRLF; caminhos convertidos por `cygpath -m`; `MSYS2_ARG_CONV_EXCL='*'` no `wt` para o Git Bash não reescrever argumentos. |
| **Diário velho não vale** | O driver só lê diário mais novo que o marcador de início da execução; um `orchestration-*.md` antigo, vindo da base, nunca vira veredito. |
| **Ambiente da aba é explícito** | Tudo o que a equipe precisa vem do `wave.meta`, não do ambiente herdado do `wt`. |
| **`df` e `claude` instáveis não travam** | Tudo que toca disco/rede no pré-voo roda sob `timeout`; falha de medição vira aviso. |

Rode `scripts/selftest.sh` (2 a 4 minutos) depois de qualquer mudança nos scripts: ele monta um repositório descartável com `claude`, `wt.exe` e `gh` de mentira (nenhuma janela real é aberta, nenhum Claude real roda).

---

## REGRAS

**Sempre:**
- Rode o pré-voo (Passos 0 e 1.7) antes de qualquer efeito colateral e aborte com a mensagem em pt-BR e o código do script.
- Chame os scripts; não reimplemente seus passos à mão.
- Consulte o estado só por `wave-tick.sh`, via `Monitor` ou `ScheduleWakeup`.
- Reconcilie o `prd_progress.json` só no Regime B.
- Deixe a janela do Windows Terminal aberta e mantenha todo worktree, com caminho, branch, commits, estado do push, PR e `abort_reason` no relatório.
- Trate `exit 1` do `wave-tick.sh` como erro já tratado: reporte e pare.

**Nunca:**
- Edite código-fonte, nem rode `git commit`, `git rebase`, `git merge`, `gh pr merge` ou `gh pr create` a partir da Main. A Main só faz `git push` da branch de uma equipe `success` em `delivery=push-only`, nunca da padrão e nunca com force.
- Faça (ou peça a uma equipe) merge de PR sem a confirmação explícita do dono para aquele ato.
- Bloqueie numa chamada Bash em primeiro plano esperando as equipes.
- Mate ou interrompa uma equipe no meio de um ciclo por motivo que não seja o timeout do driver.
- Repasse overrides da Família 4 nem tail com `;`.
- Modifique a entrada de `prd_progress.json` de outra funcionalidade além dos membros da onda.
- Apague um worktree `timeout`, nem qualquer worktree sem `clean worktrees`, nem um banco/papel/recurso que a onda não criou.
- Despache uma funcionalidade que depende de uma Fundação pendente antes de ela estar `done` em `<base>`.
- Declare "tudo certo" sem ter lido `status/*.status`.
- Reimplemente lógica do `/implement-and-evaluate`; correções vão para a skill de origem.

---

## CASOS DE BORDA

- **Linux/macOS, ou sem `wt.exe`** → o pré-voo aborta (10/11); nada é criado. Fora do Windows, use `/implement-and-evaluate` por funcionalidade.
- **Seleção vazia, trinca ausente na base, skills fora da base, dependência fora de Fundação** → abortam nos Passos 0/1 com a mensagem do passo.
- **`delivery=push-only` e o `implement-and-evaluate` da base sem o override `no pr`** → o pré-voo aborta (código 26): sem ele a equipe abriria PR contra a sua escolha. O `implement-and-evaluate` deste projeto já tem o override; o aborto só ocorre se a base tiver uma cópia antiga dele, e a solução é commitar a versão atual.
- **Diálogos do próprio `claude` que o pré-voo não enxerga** → a confiança na pasta é checada (código 27), mas a confirmação única do modo `--dangerously-skip-permissions` (primeira vez que ele é usado na máquina) não tem como ser lida do config. Se uma aba parar num diálogo, responda-o uma vez à mão; as próximas ondas não repetem. O timeout da equipe cobre o pior caso.
- **`human-review-required`** → vocabulário reservado: o `implement-and-evaluate` deste projeto não emite esse status hoje. O driver e o dashboard o aceitam para projetos cujas regras (zonas vermelhas) levem o diário a trazê-lo; quando aparecer, a Main não faz push de contingência dessa equipe.
- **Funcionalidade em espera quando a onda termina** → `not-dispatched` com o comando para rodar de novo; não é erro.
- **Worktree ou branch de execução anterior** → pergunta do Passo 2; recusar aborta a onda inteira. Se aparecer depois do Passo 2, o tick recusa só aquela equipe.
- **`git worktree add` ou `wt` falham no despacho** → `wave-tick.sh` sai com 1, marca a equipe `aborted` e aplica o rollback seguro.
- **O `/implement-and-evaluate` de uma equipe aborta cedo** → o veredito do diário vira `status=aborted`; as outras continuam.
- **O driver não grava o status terminal** (aba fechada à mão, claude derrubado, janela fechada) → `crashed-without-status` (ou `driver-exited-unexpectedly-rc…` se o driver ainda conseguiu gravar). Se o usuário **fechar a janela inteira**, todas as equipes `running` caem assim; o trabalho fica nos worktrees.
- **Timeout** → `status=timeout` (`claude_exit=124` ou 137); worktree preservado; as outras continuam. Todas em timeout → `all-failed`.
- **Duas equipes mexem nos mesmos arquivos** → trabalho do dono ao integrar; o relatório lista os caminhos e a ordem de merge.
- **Fechar a sessão Main (Ctrl-C)** → as abas continuam. Nenhum relatório é emitido; `wave-tick.sh` pode ser rodado à mão depois (retomada idempotente).
- **`max-parallel=1`** → onda serial, ainda em worktrees. **`max-parallel` > total** → tudo de uma vez.
- **Mesma funcionalidade listada duas vezes** → deduplique em silêncio.
- **`progress-path` relativo** → resolvido por equipe a partir do worktree (como o Regime A); só o absoluto dá o arquivo compartilhado (Regime B).
- **Várias pastas `docs/F<ID>-*/`** → Passo 1.4 aborta com a lista.
- **`wt` ignora `-w <nome>` e abre uma janela por aba** → o resto funciona igual (o estado vem dos arquivos de status, não da janela).
- **`commit.gpgsign=true` com chave de senha** → a aba da equipe travaria pedindo a passphrase; o pré-voo avisa. Use chave sem passphrase, ssh-agent, ou `WAVE_SIGNING_KEY`.
- **Projeto em caminho longo** → o pré-voo reprova worktrees acima de ~200 caracteres (limite de 260 do Windows) e avisa acima de 150.

---

## LIMITES (o que o selftest não prova)

O `selftest.sh` usa `claude`, `wt.exe` e `gh` de mentira. Portanto **não** está provado por ele: o `wt.exe` real abrindo e nomeando abas e janelas, o TTY interativo do `claude` real dentro da aba (e a mensagem de `timeout --foreground` com ele), a autenticação real do `gh`, a chave de assinatura real, o comportamento do Windows Terminal quando a janela é fechada à mão, e o fluxo real do `/implement-and-evaluate` (PR, merge de sincronização com a base). Na primeira onda real, rode com `max-parallel=1` e uma funcionalidade pequena e confira a aba, a PR e o `wave-status.md`.

---

## ARQUIVOS EMPACOTADOS

**`scripts/`** — copiados para o diretório da onda no Passo 3 e rodados de lá (Git Bash). `selftest.sh` e `init-wave.sh` ficam na skill.
- `preflight.sh` — pré-voo (Passos 0 e 1.7); códigos de saída distintos; `--emit` grava `base`/`verify_cmd`.
- `init-wave.sh` — Passos 2 a 3 determinísticos: diretório da onda, trava, `wave.meta`, filas, cópia dos scripts.
- `lib.sh` — funções comuns (leitura tolerante a CRLF, escrita atômica, epoch, python utilizável).
- `wave-tick.sh` — um tick da onda: trava do tick, drivers mortos, promoção das em espera, despacho até `max-parallel`, totais e `ALL_DONE`.
- `launch-tab.sh` — abre uma aba na janela nomeada (`wt.exe -w iaet-… new-tab`); o único ponto que fala com o `wt`.
- `team-driver.sh` — roda em cada aba; dispara o `claude /implement-and-evaluate` sob `timeout` e grava o status terminal com `abort_reason`.
- `rollback.sh` — desfaz só o que a onda criou e que não tem trabalho; idempotente.
- `foundation-done.sh` — sai com 0 se a Fundação está `done` no `prd_progress.json` de `<base>` (só leitura).
- `dashboard.sh` / `dashboard-loop.sh` — tabela de estado ao vivo (o Git Bash não tem `watch`).
- `selftest.sh` — teste de integração com stubs (não abre janelas reais).

**`references/wave-status-template.md`** — formato fixado do `wave-status.md` e do relatório no chat, e a tabela de `abort_reason`.
