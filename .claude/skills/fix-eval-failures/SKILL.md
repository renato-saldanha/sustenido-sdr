---
name: fix-eval-failures
description: Passada corretiva pontual sobre uma única feature, guiada por um relatório de avaliação. Use quando um `eval-report-<ts>.md` (produzido pela skill `evaluator`) tem itens reprovados (FAIL ou BLOCKED) que precisam passar a verde — lê a evidência esperado/observado de cada item e edita implementação, fixtures, seeds, testes ou configs para corrigi-los. Valida pelos quality gates e testes do projeto e produz um commit por execução (`fix(F<ID>): cycle <N> — …`). Não resolve conflito de merge nem faz review de PR (para conflitos, use `resolve-merge-conflicts`). Em português, também serve para "corrigir os itens reprovados da avaliação".
---

# Fix Eval Failures

Passada corretiva pontual para uma única feature, guiada por um `eval-report-<ts>.md` que lista os itens reprovados.

A skill não refaz o trabalho de implementação por fase que produziu a feature e não verifica por conta própria o resultado dos itens — o próximo ciclo de avaliação é o verificador canônico. Somente leitura em `contract.md`, `spec.md`, `plan.md`, no histórico de `eval-report-*.md` anteriores e em qualquer pasta de feature vizinha. Só altera código de produção, testes, fixtures, seeds, configs e o objeto de commit.

Conflito de merge e referência de PR **não** são desta skill: use `resolve-merge-conflicts`.

## IDIOMA DA SAÍDA — pt-BR

O relatório no chat, os soft-fails e as mensagens de aborto são escritos em português do Brasil. Se o `CLAUDE.md` ou as `.claude/rules/` do projeto fixarem outro idioma, siga o projeto. Ficam **literais**: valores de status, IDs de itens, nomes de arquivo, chaves de JSON e a convenção de mensagem de commit (`fix(F<ID>): cycle <N> — …`), cujo idioma segue as regras do projeto. As mensagens de aborto entre aspas neste documento (algumas em inglês) são exemplos de conteúdo: emita-as em pt-BR.

## RELÓGIO — nunca estime a hora

Todo horário que esta skill grava (`updated_at` e qualquer data em relatório ou commit) vem do relógio da máquina: rode `date -u +%Y-%m-%dT%H:%M:%SZ` no Bash no momento em que precisar. Nunca estime, arredonde nem invente uma hora a partir da conversa.

## ENTRADA

Texto livre com os campos abaixo.

- **feature** — ID da feature (`F03`), pasta, arquivo dentro da pasta ou nome aproximado. É resolvido para uma pasta que contenha `contract.md` + `spec.md` + `plan.md`.
- **eval-report** — caminho do arquivo `eval-report-<ts>.md` com as falhas. Deve existir e estar dentro da pasta da feature resolvida.
- **failed-items** — lista de IDs de itens separados por vírgula ou espaço (`API-UPLOAD-03`, `UI-UPLOAD-01` etc.). Pode ser vazia quando o avaliador abortou antes dos itens (ver **CASOS LIMITE**).
- **cycle** — inteiro ≥ 1 que identifica qual ciclo de retentativa é este. Usado na mensagem de commit. Padrão 1 se ausente.
- **progress-path** (opcional) — caminho do `prd_progress.json` do projeto. Se omitido, procura o mais próximo subindo a partir do diretório atual (máx. 4 níveis). Ver **REGISTRO DE PROGRESSO**.

Se a entrada trouxer `pr=` ou `conflicted-files=` → aborta: `"conflito de merge e PR não são desta skill; use resolve-merge-conflicts"`.

Exemplos:

```
feature=F03 eval-report=docs/F03-video-upload/eval-report-2026-05-01T14-22-33Z.md failed-items=API-UPLOAD-03,UI-UPLOAD-01 cycle=2
```

```
Fix F03. Eval report at docs/F03-video-upload/eval-report-2026-05-01T14-22-33Z.md. Items API-UPLOAD-03 and UI-UPLOAD-01 failed. Cycle 2.
```

Se faltar ou não for possível resolver qualquer campo obrigatório → aborta citando o campo.

## SAÍDA

- 0 ou 1 commit no branch atual (só faz commit em caso de sucesso; em `gates-failed` a árvore de trabalho fica suja para inspeção).
- **Relatório no chat**, em pt-BR (os valores de status — `fixed`, `gates-failed`, `aborted` — ficam literais; o orquestrador os lê pelo JSON do subagente):

```
Fix Eval Failures — F<ID> ciclo <N>

Status: fixed | gates-failed | aborted

Itens visados: <ID-1>, <ID-2>, ...
Arquivos alterados: <lista>
Commit: <SHA> | (nenhum)

Validação:
  Gates: ✓ | ✗ (tentativa <N>/<orçamento>)
  Testes: ✓ | ✗ (tentativa <N>/<orçamento>)

Avisos não bloqueantes (soft-fails):
- <questão>

Motivo do aborto (se houver): <motivo>
```

Nenhum arquivo é escrito além de código/testes/fixtures/seeds/configs. O relatório no chat é efêmero; o commit (quando produzido) é o artefato durável.

---

## PASSOS DE EXECUÇÃO

### Passo 1 — Resolver a entrada

Interprete a entrada livre. Valide os campos e aborte com um motivo claro se algo estiver faltando, não puder ser resolvido ou for contraditório.

### Passo 2 — Carregar o contexto

Leia por inteiro:

- **`contract.md`** — foque no corpo dos itens em `failed-items`. Os itens são canônicos para o comportamento de fronteira que a correção deve satisfazer (códigos de status, formato da resposta, efeitos colaterais persistidos, códigos de erro, rótulos de UI). Leia também os blocos `Common given:` da seção de superfície dos itens em questão e a seção `## Prerequisites` (itens BLOCKED normalmente apontam para uma de suas entradas).
- **`spec.md`** — apenas as seções que correspondem aos itens visados: as entradas de Component Overview que os itens referenciam, mais as fatias correspondentes de API Contracts / Data Model / Error Handling. O spec é canônico para a **estrutura interna** (caminhos de arquivo, decomposição, nomes).
- **O eval-report** no caminho informado — para cada ID de item reprovado extraia:
  - o `**Verdict:**` do item (FAIL / BLOCKED — qualquer outro valor é registrado como soft-fail e ignorado);
  - o `expected` / `observed` de cada bullet `✗` e a narrativa `→ root cause:` quando houver;
  - o bloco `Evidence` (`<details>` recolhido) — leia-o para ver corpos HTTP, resultados de consultas ao banco e trechos do DOM que mostram o comportamento real.

Não leia o `plan.md` — as fases não importam no fluxo de correção. Não leia pastas de features vizinhas.

### Passo 3 — Diagnosticar

Para cada item reprovado, classifique pela superfície (o título dentro de `## Items` do eval-report). A classificação direciona a correção para a camada mais provável:

| Superfície | Local mais provável da correção |
|---|---|
| Service | use case / lógica de domínio — backend |
| HTTP API | route handler, DTO, validação, mapper, repository — backend |
| CLI | ponto de entrada do comando — onde o projeto hospedar a CLI |
| Worker | handler de fila, job runner — backend |
| Event | listener, dispatcher — backend |
| UI | componente, página, formulário, cliente — frontend |
| E2E | composição que cruza UI + backend |

Em itens BLOCKED, a falha costuma ser um Prerequisite ausente ou malformado. Veja qual subseção ele consumiu (Persistent state / Static inputs / Configuration / Runtime services / External dependencies) e ataque esse artefato:

- Seed ausente / atributos errados no seed → edite o mecanismo de seed do projeto (descubra pelas Assumptions do `spec.md`).
- Fixture ausente ou inválida → crie/repare no caminho que o contrato indica.
- Default de configuração errado → corrija o arquivo de exemplo de configuração e/ou a config de teste.
- Divergência de schema → edite a fonte da verdade do schema do projeto (atenção: aplicar a migration pode ser interativo; ver Passo 5 e CASOS LIMITE).

Um FAIL com `expected 201 / observed 500` normalmente indica uma exceção em tempo de execução — leia o corpo do erro no bloco Evidence e rastreie até a implementação. Um FAIL com `expected 201 / observed 404` indica rota ausente ou caminho errado.

### Passo 4 — Editar

Aplique o menor conjunto de edições que plausivelmente satisfaça os itens, tratando os itens do `contract.md` como canônicos para o comportamento observável e o `spec.md` para a estrutura interna. Quando o spec contradiz um item sobre uma propriedade observável externamente, siga o item.

**As convenções do projeto são autoritativas.** Antes de editar, respeite as regras que o próprio projeto documenta (em `CLAUDE.md`, `.claude/rules/`, `README*` ou qualquer documento que o projeto use por convenção) sobre quais regras de camadas, design systems ou padrões de código valem para cada tipo de artefato. Esta skill é agnóstica de projeto — segue o que o projeto declara; não enumera essas regras.

**Testes** — só edite testes existentes quando eles afirmarem um formato desatualizado (por exemplo, um teste unitário preso a um schema de resposta antigo que o contrato já esclareceu). Não adicione testes novos nesta skill — as asserções canônicas ficam nos itens do `contract.md` e são exercitadas no próximo ciclo de avaliação.

**Migrations** — se for necessária mudança de schema, edite a fonte da verdade do schema do projeto (o arquivo ou DSL que o projeto usa — descubra pelas Assumptions do `spec.md` ou pela documentação). Não rode comando de migration interativo que bloquearia aguardando o usuário; registre um soft-fail com o comando de migration que o usuário (ou o chamador) precisa executar depois que esta skill terminar.

### Passo 5 — Validar

Execute os quality gates e os testes. **Descubra os dois comandos no projeto — não os fixe no código.**

- **Gates** — leia a seção `## Quality gates` do contrato e execute o comando literal de cada entrada. Se o contrato não tiver a seção `## Quality gates`, use o que a documentação do projeto (`CLAUDE.md`, `.claude/rules/`, `README*`) indicar como executor de gates; se nada estiver declarado em lugar nenhum, registre o soft-fail "no gates declared in contract or project docs; skipping gate validation" e siga para os testes.
- **Testes** — descubra o comando nos manifestos/scripts do projeto (`package.json`, `Makefile`, `Taskfile`, `pyproject.toml` etc.).

**Orçamento interno de retentativas: 3 tentativas com gates ou testes em vermelho.** Em cada tentativa: leia a falha, ajuste a edição, rode de novo. O orçamento é compartilhado entre gates e testes.

Se o orçamento acabar com gates ou testes ainda vermelhos:
- Status = `gates-failed`.
- Sem commit. A árvore de trabalho fica suja para inspeção.
- Relate o que foi tentado.

Se gates e testes ficarem verdes dentro do orçamento, siga para o commit.

**Falhas pré-existentes** (vermelhas já na entrada, não atribuíveis às edições desta execução) não contam contra o orçamento. Registre em `Soft-fails`. Siga para o commit se todo o resto estiver verde.

### Passo 6 — Commit

Faça stage **somente dos arquivos que esta execução tocou**. Faça o commit com:

```
fix(F<ID>): cycle <N> — address items <ID-1>, <ID-2>, ...
```

Acompanhe o estilo das mensagens de commit recentes do projeto olhando as últimas ~10 (maiúsculas/minúsculas, convenções de escopo). Ajuste o modelo se o projeto fugir do padrão.

Restrições: faça stage apenas por nome de arquivo (nunca `git add -A` / `git add .`); não pule hooks (`--no-verify`); não faça amend de commits anteriores; não faça push; não crie nem troque de branch. Um commit por invocação. Se um hook de commit falhar, corrija a causa e refaça o stage; não o contorne.

### Passo 7 — Relatório

Emita o relatório de chat mostrado em SAÍDA, preenchido com os valores reais desta execução. Status:

- `fixed` — gates verdes, testes verdes, commit produzido.
- `gates-failed` — orçamento interno esgotado com gates ou testes vermelhos; sem commit; árvore de trabalho suja.
- `aborted` — a checagem prévia falhou ou um tratamento de CASO LIMITE disparou um aborto; árvore de trabalho limpa; sem commit.

---

## REGISTRO DE PROGRESSO

Esta skill incrementa o contador `cycles` em um `prd_progress.json` compartilhado a cada execução, restrito à entrada da feature alvo. O schema do arquivo está documentado junto de quem o produz (`prd-writer`); esta seção descreve apenas as escritas desta skill.

**Localizando o arquivo:**
- Se a entrada contiver `progress-path=<caminho>`, use-o.
- Caso contrário, procure o `prd_progress.json` mais próximo subindo a partir do diretório atual (máx. 4 níveis).
- Se não encontrar, registre em `Soft-fails` a linha "progress file not found, cycles not tracked" e siga em frente. O trabalho de correção nunca é bloqueado por isso.

**Regra de escopo:** nunca toque em entrada de feature que não seja a da feature alvo. Nunca modifique campos de nível superior (`schema_version`, `prd_path`, `generated_at`). Nunca modifique `status` — esse campo é escrito por outras etapas do fluxo; esta skill é neutra quanto a status.

**Modos de falha — continuação silenciosa:**
- Arquivo não encontrado, falha ao interpretar, ou ID da feature ausente como chave em `features` → registre em `Soft-fails` e pule a escrita.
- Falha na escrita atômica → registre em `Soft-fails` e pule.

**Escrita — uma vez por execução, depois que o Passo 1 tiver sucesso:**

- `cycles` ← valor anterior de `cycles` + 1 (leia, incremente, grave de volta)
- `updated_at` ← agora (RFC 3339 UTC)
- Todos os outros campos intocados (inclusive `status`, `failure_reason`, `report_path`, `started_at`, `completed_at`).

O incremento acontece no **início** do trabalho, não no fim. Uma execução que resolveu suas entradas se comprometeu a tentar o trabalho; os recursos do ciclo são considerados consumidos mesmo que a validação falhe depois (`gates-failed`) ou que um caso limite aborte a execução.

**Nota sobre a entrada `cycle` x o campo JSON `cycles`:** são independentes. A entrada `cycle` é um rótulo para a mensagem de commit (`fix(F<ID>): cycle <N> — ...`), passado pelo chamador e refletindo a contagem do loop dele. O `cycles` do JSON é a contagem acumulada de execuções corretivas já feitas nesta feature (desta skill e de `resolve-merge-conflicts`), mantida por cada uma independentemente do que foi passado em `cycle`. Costumam coincidir no uso orquestrado, mas podem divergir no uso avulso; isso é intencional.

---

## REGRAS

**Sempre:**

- Resolva a referência da feature por ID, pasta, arquivo dentro da pasta ou nome aproximado.
- Exija um caminho de `eval-report-<ts>.md` que exista e esteja dentro da pasta da feature resolvida.
- Leia por inteiro os itens do `contract.md` para os IDs reprovados antes de editar — os itens são canônicos para o comportamento de fronteira.
- Aplique o desempate itens x spec: os itens vencem no comportamento observável; o spec vence na estrutura interna.
- Respeite a governança documentada do projeto para os tipos de artefato sendo editados.
- Descubra os comandos de validação em tempo de execução: gates na seção `## Quality gates` do contrato (ou na documentação do projeto, se ausente), testes nos manifestos/scripts do projeto.
- Ao commitar, faça stage apenas de arquivos específicos.
- Produza exatamente um commit por invocação bem-sucedida, no branch atual.
- Pare no orçamento interno de retentativas (padrão 3) e relate `gates-failed` em vez de commitar uma árvore vermelha.
- Incremente `cycles` em `prd_progress.json` conforme **REGISTRO DE PROGRESSO**, uma vez por execução.

**Nunca:**

- Modifique `contract.md`, `spec.md` ou `plan.md`. São entradas.
- Modifique `status`, `failure_reason`, `report_path`, `started_at` ou `completed_at` em `prd_progress.json`. Só `cycles` e `updated_at` são escritos.
- Modifique qualquer entrada de feature em `prd_progress.json` que não seja a da feature alvo. Nunca modifique campos de nível superior.
- Modifique pastas de outras features. A skill é restrita a uma feature.
- Modifique qualquer `eval-report-*.md` anterior.
- Crie / troque / apague branches. Faça push. Abra PRs.
- Pule hooks do git (`--no-verify`) nem contorne assinatura.
- Adicione testes novos. Asserções novas pertencem ao contrato.
- Use stubs de serviços externos em código de produção. Stubs em testes são aceitáveis quando a infraestrutura de testes do projeto já os suporta.
- Rode um ciclo completo de avaliação ou a suíte e2e inteira como substituto da validação direta de gates + testes.
- Use `git add -A` nem `git add .`.

---

## OVERRIDES

Overrides livres reconhecidos (mantenha a grafia literal em inglês, pois é o que o orquestrador envia):

- `max <N> retries` — ajusta o orçamento interno de retentativas dos gates. Padrão 3.
- `dry-run` — aplica as edições mas pula o passo de commit. A árvore de trabalho fica suja para revisão humana.
- `skip gates` — pula a fase de gates; só os testes rodam. Use apenas quando os gates já estavam vermelhos antes e o chamador quer uma tentativa de correção mesmo assim.

Overrides não reconhecidos ou contraditórios → vale o padrão, registrado em `Overrides ignored` no relatório de chat.

---

## CASOS LIMITE

- **O caminho do eval-report aponta para outra feature que não a `feature` resolvida** — aborte: "eval-report belongs to `<other-feature>`; refusing to mix".
- **Um item de `failed-items` não está no eval-report** — registre em `Soft-fails` ("item `<ID>` not in report; skipped") e continue com os demais. Só aborte se a lista inteira ficar vazia **e** o relatório não tiver `## Abort reason` (ver o caso do avaliador abortado).
- **O avaliador abortou antes dos itens (`failed-items` vazio e o relatório tem `## Abort reason`)** — opere a partir do motivo do aborto e do estado do projeto (por exemplo, migration quebrada ou app que não sobe): diagnostique a causa e corrija-a.
- **Todos os itens visados são `MANUAL`** — aborte: "all targeted items are subjective (`MANUAL`); fix-eval-failures can't auto-fix manual items".
- **Todos os `failed-items` estão BLOCKED pelo mesmo Prerequisite** — corrija o Prerequisite uma vez; provavelmente isso desbloqueia todos em uma única edição.
- **A correção exigiria modificar `contract.md` / `spec.md` / `plan.md`** — aborte: "the fix would require contract/spec/plan changes; that is a feature-triple revision, not a corrective pass. Re-author the triple and re-invoke."
- **Mudança de schema necessária** — edite a fonte da verdade do schema do projeto e registre um soft-fail orientando o usuário a rodar o comando de migration do projeto depois que esta skill terminar. Não tente executar migration interativa.
- **A árvore de trabalho estava suja no início** — prossiga; o commit faz stage só dos arquivos que esta execução tocou. Os arquivos que já estavam sujos continuam sujos. Registre "pre-existing dirty files: `<lista>`" em `Soft-fails`.
- **Nenhuma alteração de código parece necessária** (por exemplo, a falha foi instável/flaky) — aborte com status `aborted` e o motivo "no edits identified; the failure may be flaky. Re-invoke evaluation without a fix cycle."
- **Comandos de validação não encontrados** — registre cada comando ausente em `Soft-fails`. Se faltarem gates e testes, aborte: "no validation commands available; can't verify the fix would not regress".
- **Falhas de teste pré-existentes** — registre em `Soft-fails`; não contam contra o orçamento de retentativas; não bloqueiam o commit.
- **A evidência de um item reprovado é erro de rede/transporte** e não uma falha HTTP — o serviço provavelmente não subiu na avaliação anterior. Olhe a implementação como se o serviço estivesse quebrado (provável exceção na inicialização ou em uma rota).
- **O eval-report é mais antigo que o HEAD** — registre o soft-fail "eval-report is older than HEAD; some failures may already be resolved", mas continue.
