---
name: init-claude-rules
model: opus
description: Depois que o PRD existe, gera a estrutura padrão de regras (`.claude/rules/`) e de agentes revisores (`.claude/agents/`) do projeto, de forma agnóstica de domínio e de stack. Um conjunto fixo de regras de processo e de agentes-base vem dos templates; o que é do domínio (regras invioláveis, zonas vermelhas, limites, agentes especializados) é derivado do PRD, e cada regra de domínio cita a seção de origem. Valida tudo antes de escrever (numeração, referências cruzadas, ferramentas dos agentes), escreve de forma atômica com backup e nunca sobrescreve edição sua sem confirmação. Use quando o usuário pedir `/init-claude-rules`, "criar as regras e os agentes do projeto", "gerar a estrutura de agentes a partir do PRD" ou ao começar um projeto novo cujo PRD já foi escrito pelo `prd-writer`.
---

# Init Claude Rules

Gera, a partir do PRD, a estrutura `.claude/rules/` + `.claude/agents/` no padrão já validado em outros projetos do dono: regras sempre carregadas e regras por caminho, mais revisores independentes somente leitura. **Não inventa regra**: o que não está no PRD nem no repositório não entra.

## O que esta skill produz

| Saída | Origem do conteúdo |
|---|---|
| `rules/regras-inviolaveis.md` | Regras de **domínio** numeradas primeiro (derivadas do PRD, cada uma com `(fonte: PRD §…)`), depois as regras de **processo** fixas (evidência, escopo, TDD, entrega, segredo…). |
| `rules/core.md`, `zonas-vermelhas.md`, `limites-criticos.md` | PRD. Os dois últimos só existem se o PRD sustentar (flags `has_zones`, `has_limits`). |
| `rules/testes.md`, `documentacao.md`, `convencoes-<lang>.md` | Padrão fixo por linguagem, com poucos campos do PRD. |
| `rules/arquitetura.md`, `dados.md`, `ia-e-prompts.md`, `integracoes.md` | Esqueleto fixo + campos do PRD; só quando a flag correspondente é verdadeira. |
| `agents/revisor-de-pr`, `revisor-de-seguranca`, `revisor-de-documentacao`, `auditor-de-regras` | Sempre. Somente leitura. |
| `agents/escritor-de-testes` | Com `has_tests`. Única escrita permitida, e só nas pastas de teste. |
| `agents/revisor-de-prompt`, `revisor-de-dados`, `revisor-de-api-e-integracoes` | Quando o PRD tem IA, dados ou API/integrações. |
| `.claude/init-claude-rules.manifest.json` | Hash de cada arquivo gerado: permite regerar depois sem pisar em edição sua. |

Detalhes de cada arquivo, critérios das flags e como preencher os campos: [references/catalog.md](references/catalog.md).

## Entrada

`/init-claude-rules [prd=<caminho>] [delivery=pr|push-only|manual] [on-conflict=abort|skip|overwrite] [dry-run]`

- `delivery` (padrão **`pr`**): o agente abre a PR; merge, push na branch padrão, `--amend`, `reset --hard`, `rebase` e force push só com confirmação do dono, a cada ato. `push-only`: sobe a branch, PR a pedido. `manual`: só age quando o dono pedir.
- `on-conflict` (padrão **`abort`**): o que fazer com arquivo existente que você editou. `skip` pula; `overwrite` sobrescreve com backup.
- `dry-run`: vai até o ensaio do passo 4 (`render --dry-run`), mostra o plano e **para**: não roda o `render` real nem o `verify`, e o relatório diz que nada foi escrito. Não confunda com o `--dry-run` do passo 4, que existe sempre.

Tudo o mais (stack, comando de testes, idioma) é descoberto; só pergunta quando não há como descobrir.

## Garantias (a skill não pode falhar no meio do caminho)

1. **Nada é escrito antes de tudo validar.** O trabalho acontece num rascunho (`.claude/.init-claude-rules-stage/`). `render` confere numeração, referências cruzadas, frontmatter, ferramentas dos agentes e marcadores esquecidos; só então escreve.
2. **Escrita atômica com reversão.** Cada arquivo vai por arquivo temporário + `os.replace`; se algo falhar no meio, os arquivos voltam ao estado anterior. Substituições têm backup em `.claude/.init-claude-rules-backup-<ts>/`.
3. **Não pisa em edição sua.** Arquivo que existe e difere do que seria gerado é conflito (exit 3) a menos que seja idêntico ao último gerado pela skill (manifesto). Regerar depois de mudar o PRD é seguro.
4. **Sem regra sem origem, e a origem sustenta a regra.** Regra de domínio sem `(fonte: … §N …)` (N de 1 a 9) faz o `render` falhar; com `--prd`, o `render` também falha se a seção ou a funcionalidade citada não existir no PRD. Para conferir que o trecho **diz o que a regra afirma**, o passo 3.4 usa `cite` e um agente independente, que julga cada regra só pelo trecho. Isso é um julgamento de modelo, não uma prova: o relatório diz quantas regras foram sustentadas, parciais e removidas.
5. **Sem referência quebrada.** `Regra N` citada tem que existir; agente, regra e skill mencionados têm que existir. As referências são simbólicas (`{{R:chave}}`) e o script as converte em número, então reordenar regras não quebra nada.
6. **Idempotente.** Rodar de novo com o mesmo rascunho não muda nada e não cria backup.
7. **Autoteste:** `python .claude/skills/init-claude-rules/scripts/selftest.py` (81 verificações, incluindo 270 combinações de flags). Rode depois de editar templates ou script.

## Passos

Defina `SKILL_DIR` = pasta deste SKILL.md (normalmente `<raiz>/.claude/skills/init-claude-rules`) e `ROOT` = raiz do projeto (diretório de trabalho). Não escreva fora de `ROOT/.claude/`.

### 0 — Pré-voo

0.1 Escolha um Python utilizável (em Windows, `python3` pode ser o atalho da Microsoft Store). **O estado do shell não persiste entre chamadas do Bash:** redefina `PY`, `ROOT` e `SKILL_DIR` no começo de cada chamada. Caminhos `/c/...` e `C:/...` funcionam com o script.
```bash
PY=""; for c in python python3; do "$c" -c "import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)" >/dev/null 2>&1 && { PY="$c"; break; }; done
[ -n "$PY" ] || echo "SEM_PYTHON"
```
Sem Python 3.8+, **pare** com: `"init-claude-rules precisa de Python 3.8+ para validar e escrever com segurança. Instale e rode de novo."` Não tente gerar os arquivos à mão: a validação é o que garante a consistência.

0.2 Rode `"$PY" -I "$SKILL_DIR/scripts/initrules.py" detect --root "$ROOT"` e leia o JSON. Pare, explicando, se:
- `prd_candidatos` está vazio ou nenhum tem `legivel: true` → `"Nenhum PRD encontrado. Rode o prd-writer antes ou passe prd=<caminho>."`;
- o melhor candidato tem `score < 6` → mostre as seções encontradas e pergunte se é o PRD certo (sem resposta, pare);
- há mais de um candidato com o mesmo `score` máximo e `prd=` não foi passado → pergunte qual.
Mostre os `avisos` ao usuário (por exemplo, `settings.json` negando edição em `.claude/rules`: a skill escreve uma vez, mas o agente não conseguirá manter os arquivos depois).

### 1 — Entender o projeto (leitura, sem escrever)

1.1 Leia o PRD **inteiro** (e `prd_progress.json`, se existir, só para a lista de funcionalidades). Reconheça as seções pelo **número** (`## 1.` … `## 9.`), não pelo título: o PRD pode estar em português ou inglês.
1.2 Leia `CLAUDE.md` (se existir) e, se houver, os arquivos que `detect` apontou em `stack` (comandos, linguagens). Não leia `.env*` nem arquivos de segredo.
1.3 Registre o que o PRD **afirma** sobre: produto e público, funcionalidades e critérios de aceite, o que está fora de escopo, riscos (segurança, dado pessoal, dinheiro, política de negócio), números concretos (limites), uso de IA, dados e integrações. Anote a seção de cada fato: ela vira o `(fonte: PRD §…)`. Anote também se o PRD descreve uma política de entrega própria (quem faz push, PR, merge, assinatura de commit).

### 2 — Decidir as flags (com evidência)

Crie o rascunho e preencha `flags.json`:
```bash
"$PY" -I "$SKILL_DIR/scripts/initrules.py" stage --root "$ROOT" --stage "$ROOT/.claude/.init-claude-rules-stage"
```
Se existir `.claude/.init-claude-rules-last-stage/` (geração anterior), copie-o para o rascunho no lugar de rodar `stage` (`cp -r`) e revise só o que o PRD mudou. O `stage` cria `flags.json` com tudo `false`/vazio e `delivery: "pr"`: **edite esse arquivo** com os valores decididos, inclusive o `delivery` da entrada. (`on-conflict` e `dry-run` não são flags: vão para o `render`.)

Defina cada flag segundo [references/catalog.md](references/catalog.md) §Flags. **Regra:** só marque `true` com evidência no PRD ou no repositório, e guarde a evidência (seção ou arquivo) para o relatório final. Dúvida entre `true` e `false` → `false` e diga no relatório.

Precedência dos textos: `verify_cmd` e `test_cmd` = 1º alvo do Makefile ou script do projeto (`verificar`, `check`, `test`/`testes`), 2º o que o `CLAUDE.md` declara, 3º `detect` → `comandos_sugeridos`, 4º padrão da linguagem (`pytest`, `npm test`). `projeto` = o H1 do PRD **sem** subtítulo nem parênteses (nome curto).

Campos obrigatórios que não podem ser deduzidos com segurança — `lang`, `test_cmd` (se `has_tests`), `idioma`, `projeto` — são perguntados ao usuário, **uma vez, todos juntos**, com a sugestão descoberta como padrão. Se a sessão não permitir perguntar, use o padrão descoberto (linguagem do `detect`; `pytest` para Python e `npm test` para TypeScript; idioma do PRD) e marque "a confirmar" no relatório. Se nem `lang` for descobrível, use `lang: other`: nenhuma regra de convenção de linguagem é gerada e isso vai para o relatório.

### 3 — Preencher o rascunho

3.1 Rode `status` para ver o que está ativo e o que falta:
```bash
"$PY" -I "$SKILL_DIR/scripts/initrules.py" status --stage "$ROOT/.claude/.init-claude-rules-stage"
```
3.2 Para cada arquivo ativo, substitua cada marcador `<<NOME: instrução>>` pelo conteúdo, **editando o arquivo do rascunho** (nunca os arquivos finais). Regras de preenchimento:
- **Só fato do PRD ou do repositório.** Nada de regra "boa prática" sem origem. Se o PRD não diz, apague o marcador (campos opcionais dizem "apague esta linha se não houver") ou escreva "a definir" (campos de `core.md`).
- **Regra de domínio** vai em `regras-inviolaveis.md` como `- [chave-curta] **Título.** Texto verificável. (fonte: PRD §6 F02)`. O `§N` (N de 1 a 9) é obrigatório; o ID da funcionalidade é opcional; para fato que aparece em várias seções, cite a principal. A chave tem 2+ caracteres, minúsculas, números e hífen. **Não escreva o número**; o script numera.
- **Referência a regra** em qualquer arquivo do rascunho: `{{R:chave}}`, ou `{{R:chave1,chave2}}` para várias (vira "3, 5"). Escreva "Regra {{R:x}}" / "Regras {{R:x,y}}". As chaves de processo disponíveis aparecem no `status`.
- **Campos de frontmatter e inline:** `PATHS_*` ocupam linhas inteiras de YAML (`  - "tests/**"`, uma por glob); campos inline como `PASTAS_DE_TESTE` são texto simples dentro da frase.
- **Orçamento de contexto:** as regras de processo fixas ocupam cerca de 5,5 KB dos ~20 KB sempre carregados. Priorize as regras de domínio cuja violação causa dano (segurança, dado pessoal, dinheiro, política de negócio) e as transversais; detalhe de uma camada vai para a regra por caminho (`dados`, `ia-e-prompts`, `integracoes`, `arquitetura`), que só carrega quando o arquivo é tocado. Passar de 20 KB dá `AVISO`, não erro: se passar, mova conteúdo para regras por caminho antes de aceitar. O limite de "3 a 20 regras de domínio" é orientação, não trava.
- **Variáveis:** `{{V:nome}}` já vem nos templates (`verify_cmd`, `test_cmd`, `idioma`…); não precisa mexer.
- **Texto no idioma do PRD** (`idioma`). Os templates estão em pt-BR; traduza o que você escrever e os trechos fixos se o PRD estiver em outro idioma.
- **Seja curto.** Regras sempre carregadas somam cerca de 20 KB no máximo; cada regra diz o que fazer e como se verifica.
- Não edite o frontmatter nem remova `<!--if…-->`, `<!--grupo…-->` ou `<!--gerar-se…-->`: o script os trata.
3.3 Rode `status` de novo até `Campos <<...>> pendentes: 0`.

3.4 **Conferência das fontes (obrigatória quando houver regra de domínio).** Quem escreveu a regra tende a achar que ela está sustentada; por isso quem julga é outro.
- Gere o dossiê: `"$PY" -I "$SKILL_DIR/scripts/initrules.py" cite --stage "$ROOT/.claude/.init-claude-rules-stage" --prd "<caminho do PRD>" > "$ROOT/.claude/.init-claude-rules-stage/cite.txt"`. Ele lista cada regra de domínio, a fonte citada e o trecho do PRD correspondente (`!!` marca seção inexistente ou ausente).
- Com a ferramenta de subagentes, lance **um agente novo** (`general-purpose`) que receba **só** o conteúdo de `cite.txt` e esta instrução: "Para cada regra, compare o texto da regra com o trecho do PRD citado e responda SUSTENTADA, PARCIAL (diga o que na regra o trecho não cobre) ou NAO_SUSTENTADA. Seja cético; use só o trecho; não complete com conhecimento próprio. Devolva uma linha por regra: chave | veredito | motivo em uma frase." Sem a ferramenta, faça a conferência você mesmo, linha por linha, e marque "autoconferência" no relatório.
- Aja no **rascunho**: `NAO_SUSTENTADA` → apague a regra ou reescreva só com o que o trecho sustenta; `PARCIAL` → reduza o texto ao que o trecho cobre ou corrija a fonte para a seção certa. No máximo **2 rodadas** (gere `cite` de novo depois de corrigir); o que continuar `NAO_SUSTENTADA` é removido.
- As linhas das tabelas de `zonas-vermelhas` e `limites-criticos` não passam por esta conferência automática: cada uma precisa de origem no PRD que **você** conferiu ao escrevê-la; diga isso no relatório.
- Guarde os vereditos para o relatório (quantas SUSTENTADA, PARCIAL, removidas).

### 4 — Validar e escrever

```bash
# 1) ensaio: valida tudo (inclui seção e funcionalidade citadas existirem no PRD), mostra o plano, não escreve
"$PY" -I "$SKILL_DIR/scripts/initrules.py" render --root "$ROOT" --stage "$ROOT/.claude/.init-claude-rules-stage" --prd "<caminho do PRD>" --dry-run [--on-conflict <política>]
# 2) escrita (somente se o ensaio saiu com 0 e o plano é o esperado; sem dry-run, o mesmo comando)
"$PY" -I "$SKILL_DIR/scripts/initrules.py" render --root "$ROOT" --stage "$ROOT/.claude/.init-claude-rules-stage" --prd "<caminho do PRD>" [--on-conflict <política>]
```
| Saída | Significado | O que fazer |
|---|---|---|
| 0 | validou (e escreveu, sem `--dry-run`) | seguir |
| 1 | erro de validação; **nada foi escrito** | ler as linhas `ERRO`, corrigir o **rascunho** e repetir |
| 2 | uso ou ambiente (rascunho ou raiz ausente) | corrigir o caminho |
| 3 | conflito com arquivo que você editou; **nada foi escrito** | mostrar a lista ao usuário e perguntar: manter (`skip`), sobrescrever com backup (`overwrite`) ou parar |
| 4 | falha de escrita já revertida | informar o erro (permissão, disco, arquivo aberto) e parar |

Repita a correção do rascunho até no máximo **3 ciclos**; passando disso, pare e mostre os erros restantes em vez de insistir.

### 5 — Verificar o resultado

```bash
"$PY" -I "$SKILL_DIR/scripts/initrules.py" verify --root "$ROOT"
```
Deve sair com 0. Avisos (`AVISO`) não bloqueiam; leve-os ao relatório. Então guarde o rascunho preenchido (flags e conteúdo dos campos) para a próxima regeneração: `rm -rf "$ROOT/.claude/.init-claude-rules-last-stage"; mv "$ROOT/.claude/.init-claude-rules-stage" "$ROOT/.claude/.init-claude-rules-last-stage"`. Ele não é carregado pelo Claude Code (não está em `rules/` nem `agents/`).

### 6 — Relatório final (no chat)

```
init-claude-rules — <projeto> (PRD: <caminho>, idioma <idioma>)
Entrega: <delivery> · on-conflict: <política>

Flags e evidência:
  has_llm     = true   (PRD §6 F01: "agente com modelo de linguagem")
  has_db      = false  (nenhuma persistência no PRD)   …

Gerado (<n> arquivos): <lista rules/ e agents/>
Pulado / sem alteração: <lista com o motivo>
Não gerado e por quê: <ex.: convencoes-<lang>: linguagem não identificada>
Regras de domínio (<k>): 1 <título>, 2 <título>, …   Regras de processo: <k+1>–<n>
Fontes: <n> regras de domínio · <a> SUSTENTADAS · <b> PARCIAIS (ajustadas) · <c> removidas · conferência por <agente independente | autoconferência>
A confirmar: <o que foi assumido sem poder perguntar>
Divergência com o PRD: <se o PRD descreve outro fluxo de entrega que o `delivery` escolhido contradiz, diga qual e recomende `push-only` ou `manual`; a skill mantém o `delivery` pedido>
Avisos do verify: <lista ou "nenhum">
Backup: <caminho ou "não houve">
Próximos passos: revisar as regras de domínio (só você sabe se estão certas); apontar o CLAUDE.md para .claude/rules/; <aviso sobre settings.json, se houve>
```

## O que a skill nunca faz

- Editar código-fonte, `CLAUDE.md`, `settings.json`, hooks ou skills. (Se faltar algo disso, diz no relatório.)
- Escrever em `.claude/rules` ou `.claude/agents` por fora do `render`.
- Copiar regra de outro projeto: o conteúdo de domínio sai do PRD; os templates não têm nome de produto, de empresa nem de domínio.
- Ler `.env*`, cofre ou credencial.
- Gerar agente com ferramenta de escrita que não seja `escritor-*`.
- Apagar arquivo do usuário. O backup só é removido quando a escrita falha e a reversão conclui.

## Casos de borda

- **`.claude/rules` já existe com regras suas** → conflito (exit 3). Com `skip`, os arquivos novos entram e os seus ficam; se `regras-inviolaveis.md` for um dos seus, **todo arquivo que cita número de regra** é pulado também (a numeração não é a sua), e o relatório diz isso.
- **PRD mudou depois da primeira geração** → rode de novo: arquivos que você não editou são regerados; os que você editou viram conflito.
- **Rascunho de uma execução anterior abandonada** → `stage` recusa (exit 2); use `--force` para recomeçar.
- **Python é só o stub da Microsoft Store** → o pré-voo 0.1 testa de verdade (`-c "import sys"`) e cai para `python3`/aborta.
- **Arquivo com CRLF** → lido normalmente; a saída é sempre LF.
- **Windows e caminhos longos** → a skill só escreve em `.claude/rules` e `.claude/agents`; nomes de arquivo são curtos.
- **PRD incompleto** (menos de 6 das 9 seções) → o pré-voo pergunta e, sem confirmação, para; não gere regras a partir de um PRD de rascunho.
- **Sem `git`** → irrelevante para esta skill; o `detect` só informa. (Os agentes gerados falam de git porque o fluxo de entrega os usa.)
