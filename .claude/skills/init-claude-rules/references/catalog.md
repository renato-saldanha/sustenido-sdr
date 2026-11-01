# Catálogo — flags, arquivos e como preencher

Referência da skill `init-claude-rules`. Os templates ficam em `templates/`; o script `scripts/initrules.py` é a fonte de verdade para as flags válidas (`KNOWN_BOOL`, `KNOWN_STR`).

## Flags (`flags.json` do rascunho)

Princípio: **`true` só com evidência** (seção do PRD ou arquivo do repositório). Na dúvida, `false` e registre no relatório. Flag a mais gera regra sem fonte; flag a menos só deixa de gerar um arquivo (e o `auditor-de-regras` aponta a lacuna depois).

### Textos obrigatórios

| Flag | Valor | De onde vem |
|---|---|---|
| `projeto` | nome curto do produto | H1 do PRD sem subtítulo nem parênteses |
| `idioma` | `pt-BR`, `en`… | idioma do PRD (`detect` → `idioma`); é o idioma de nomes de teste, mensagens de commit e documentação |
| `lang` | `python`, `typescript`, `other` | `detect` → `stack.linguagens`, o PRD ou o usuário. `other` = nenhuma regra de convenção de linguagem é gerada |
| `delivery` | `pr` (padrão), `push-only`, `manual` | argumento da skill (decisão do dono) |
| `verify_cmd` | comando que prova o resultado, ou vazio | `detect` → `comandos_sugeridos`, `CLAUDE.md`, `Makefile`. Vazio é válido: o texto diz "descubra o comando" |
| `test_cmd` | comando dos testes; **obrigatório se `has_tests`** | mesma precedência de `verify_cmd` (ver SKILL.md, passo 2); padrão da linguagem só como último recurso |

### Booleanas

| Flag | Gera | Marque `true` quando |
|---|---|---|
| `has_tests` | `rules/testes.md`, `agents/escritor-de-testes.md`, regra `tdd` | O PRD tem critérios de aceite testáveis (§9) **ou** o repositório já tem runner de teste. Quase todo projeto com código. |
| `has_zones` | `rules/zonas-vermelhas.md` | O PRD trata de ao menos um destes: segurança/acesso, dado pessoal, dinheiro ou preço calculado, política de negócio que não pode errar, dado irreversível. Cada zona da tabela precisa de origem no PRD. |
| `has_limits` | `rules/limites-criticos.md` | O PRD (ou documentação de serviço citada por ele) dá **3 ou mais** limites numéricos concretos (tamanho, prazo, quantidade, latência, taxa). |
| `has_llm` | `rules/ia-e-prompts.md`, `agents/revisor-de-prompt.md`, regra `medicao-ia` | O produto usa modelo de linguagem, agente, RAG ou prompt. |
| `has_db` | `rules/dados.md`, `agents/revisor-de-dados.md` | O PRD ou o repositório tem dados estruturados que o produto trata ou consulta (banco, planilhas, CSV) ou persiste histórico. |
| `has_api` | `agents/revisor-de-api-e-integracoes.md` | O produto expõe ou consome API HTTP, webhook ou eventos. |
| `has_integrations` | `rules/integracoes.md` | O produto integra canais ou serviços externos (mensagens, pagamento, e-mail, terceiros). Costuma acompanhar `has_api`. |
| `has_arch` | `rules/arquitetura.md` | O PRD define módulos ou camadas explícitos **ou** o repositório já tem estrutura multi-módulo. Arquitetura "a definir" = `false`. |
| `has_adr` | regra `adr`; trechos de ADR em `documentacao.md` e no revisor | O repositório tem `docs/adr/` ou o PRD manda registrar decisões em ADR. Caso contrário, vale a regra `docs-no-ciclo`. |
| `has_infra` | regra `infra-verificada` | O PRD pede infraestrutura a provisionar (nuvem, contêiner, IaC). |
| `agent_revisor_pr` | regra `revisao-independente` | `true` com `delivery` `pr` ou `push-only`; `false` com `manual`. (O agente `revisor-de-pr` é sempre gerado.) |

## Arquivos gerados

Chaves de regra de **processo** (fixas; usadas como `{{R:chave}}`): `evidencia`, `uma-tarefa`, `falha-preexistente`, `escopo`, `tdd`*, `entrega`, `revisao-independente`*, `adr`* / `docs-no-ciclo`, `renomeou`, `medicao-ia`*, `infra-verificada`*, `fase-sem-divida`, `segredo`, `dados-sinteticos`. (* = dependem de flag; o `status` mostra as que existem de fato.)

Só cite com `{{R:chave}}` uma regra que exista com as flags escolhidas; o `render` acusa referência inexistente.

### Campos `<<NOME>>` que o PRD preenche

| Arquivo | Campo | O que escrever |
|---|---|---|
| `core.md` | `PROJETO`, `ARQUITETURA`, `STACK`, `ESTRUTURA`, `COMANDOS` | Resumo fiel do PRD e do repositório; "a definir" onde o PRD não decide. |
| `regras-inviolaveis.md` | `REGRAS_DE_DOMINIO` | Em geral de 3 a 20 regras (orientação, não trava; o que pesa é o orçamento de ~20 KB sempre carregados) `- [chave] **Título.** Texto. (fonte: PRD §N …)`. Cada uma é verificável e vem de requisito, restrição ou risco do PRD. |
| `zonas-vermelhas.md` | `TABELA_ZONAS` | Linhas `\| descrição \| onde fica \| risco \|`. |
| `limites-criticos.md` | `TABELA_LIMITES` | Linhas `\| recurso \| valor com unidade \| ação/origem \|`. |
| `testes.md` | `PATHS_DE_TESTE`, `TESTES_DO_DOMINIO` | Globs (`  - "tests/**"`) e exigências de teste que saem dos critérios de aceite (§9). |
| `arquitetura.md`, `dados.md`, `ia-e-prompts.md`, `integracoes.md` | `PATHS_*`, `CAMADAS`, `*_DO_DOMINIO` | Globs dos arquivos que a regra governa; conteúdo específico do PRD. |
| `agents/*.md` | `*_DO_DOMINIO`, `PASTAS_DE_TESTE` | Seções extras de verificação derivadas das regras de domínio e das zonas; pastas onde o `escritor-de-testes` pode escrever. |

`paths:` (frontmatter das regras por caminho) deve listar globs que existem ou existirão; o `verify` só avisa se o glob não casa com nada, não falha.

### Como derivar regras de domínio do PRD (guia)

1. Varra a §6 (funcionalidades) e a §9 (critérios de aceite) atrás de **verbos de obrigação e proibição** ("deve", "nunca", "somente", "até N", "apenas").
2. Varra a §2/§3/§7 atrás de **restrições** (público, o que está fora de escopo, política de negócio citada).
3. Cada candidata vira regra se for: (a) verificável por código, teste ou revisão; (b) específica deste produto (não repete uma regra de processo); (c) com seção de origem. Descarte o resto.
4. Escreva curto e no imperativo. Uma regra, uma ideia. Regra que depende de número cita o número do PRD.

## Agentes — resumo do que cada um cobre

| Agente | Quando | Escopo | Ferramentas |
|---|---|---|---|
| `revisor-de-pr` | sempre | revisão independente antes do merge; roda verificação e testes; confere alegações da PR | Read, Grep, Glob, Bash |
| `revisor-de-seguranca` | sempre | segredos, injeção, acesso, dado pessoal, falha fechada, dependências + zonas do domínio | Read, Grep, Glob, Bash |
| `revisor-de-documentacao` | sempre | docs acompanham o código; referências mortas; ADR; exemplo de configuração | Read, Grep, Glob, Bash |
| `auditor-de-regras` | sempre | consistência de `.claude/` (contradição, duplicação, regra morta, lacuna) | Read, Grep, Glob, Bash |
| `escritor-de-testes` | `has_tests` | escreve teste vermelho ou revisa lacunas; só nas pastas de teste | + Write, Edit |
| `revisor-de-prompt` | `has_llm` | papel do modelo, injeção de prompt, orçamento, fora de escopo, medição | Read, Grep, Glob, Bash |
| `revisor-de-dados` | `has_db` | tratamento, consultas, migrações, rastreabilidade | Read, Grep, Glob, Bash |
| `revisor-de-api-e-integracoes` | `has_api` | contrato, idempotência, limites, segurança de borda | Read, Grep, Glob, Bash |

Convenção que o `verify` impõe: **só agentes cujo nome começa com `escritor-` podem ter Write/Edit.** Se um dia precisar de outro agente que escreve, dê a ele um nome `escritor-…`.

## Acrescentando um template novo

1. Crie o arquivo em `templates/rules/` ou `templates/agents/`. Se for opcional, a **primeira linha** é `<!--gerar-se:EXPR-->` (flag, `!flag`, `a&b`, `var=valor`).
2. Use apenas `{{V:nome}}` (variáveis string de `KNOWN_STR`), `{{R:chave}}` (regras) e `<<NOME: instrução>>` (campo para o PRD). Condicionais ficam **sozinhas na linha**: `<!--if:EXPR-->`, `<!--else-->`, `<!--endif-->`.
3. Só referencie `.claude/rules/x.md`, `.claude/agents/y.md` ou `.claude/skills/z` se o arquivo existir sempre naquela combinação de flags (proteja com `<!--if-->` igual à do portão do arquivo referenciado).
4. Se criar uma flag nova, inclua-a em `KNOWN_BOOL` (ou `KNOWN_STR`) no script.
5. Rode `python scripts/selftest.py`: a varredura de combinações de flags acha referências quebradas entre templates.
