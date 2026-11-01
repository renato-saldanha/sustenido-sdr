---
name: regras-inviolaveis
description: Regras invioláveis do projeto — domínio e processo de trabalho. Carregado sempre.
---

Cite a regra pelo número em código, comentários e PRs ("Regra 3"). Desvio de uma regra: **PARAR**, reportar o trade-off e esperar aprovação. Justificativa longa e histórico vão para o ADR ou para `docs/`, não para este arquivo.

## Regras do domínio

<!--grupo:dominio-->
<<REGRAS_DE_DOMINIO: uma linha por regra no formato "- [chave-curta] **Título.** Texto objetivo e verificável. (fonte: PRD §6 F03)". Só regra que o PRD sustenta; sem fonte, não entra. Apague este cabeçalho se o PRD não gerar nenhuma>>

## Processo de trabalho

<!--grupo:processo-->
<!--if:verify_cmd-->
- [evidencia] **"Pronto" exige evidência.** Rodar o que prova (`{{V:verify_cmd}}`). Para o que o usuário lê ou recebe, exercitar ponta a ponta e citar a saída; suíte verde não substitui. Ferramenta ausente: dizer isso e rodar o que existir; nunca declarar verde sem ter rodado.
<!--else-->
- [evidencia] **"Pronto" exige evidência.** Descobrir no repositório o comando que prova o resultado e rodá-lo. Para o que o usuário lê ou recebe, exercitar ponta a ponta e citar a saída; suíte verde não substitui. Sem comando de verificação, dizer isso; nunca declarar verde sem ter rodado.
<!--endif-->
- [uma-tarefa] **Uma tarefa por vez, validada antes da próxima.** Sem validação em lote; lote com mais de 10 itens usa agregado mais amostra de pelo menos 10%.
- [falha-preexistente] **Falha pré-existente achada na validação entra no escopo** se custar até 30 min ou 20 correções triviais; maior que isso, reportar e perguntar. Achado pequeno de revisão se corrige na mesma entrega. Sinais de fuga: "fora de escopo", "tratar depois".
- [escopo] **O escopo é o que foi pedido.** Parar e perguntar antes de iniciativa não pedida: refatorar, renomear, "limpar", criar arquivo "útil", ampliar o pedido por interpretação. Única exceção: typo no trecho exato que já está sendo editado.
<!--if:has_tests-->
- [tdd] **TDD para código novo e bugfix.** O teste vermelho vem antes e falha pelo motivo certo (comportamento ausente, não fixture ou import quebrado). Bug achado em revisão ou medição ganha primeiro o teste que o reproduz. Dispensa: typo, refactor mecânico sem mudar comportamento, mudança só de documentação ou configuração.
<!--endif-->
<!--if:delivery=pr-->
- [entrega] **Toda mudança entra por branch e PR; nunca commit direto na branch padrão.** O agente commita na branch da funcionalidade (mensagem em {{V:idioma}}, no imperativo, com escopo; um commit por fase do `plan.md` e um por ciclo de correção, só com a verificação verde, mais um commit final só com os artefatos da execução: diário, eval-report e progresso), faz push da branch e abre a PR. **Só com a confirmação explícita do dono na sessão, a cada ato:** merge de PR na branch padrão, qualquer mudança direto na branch padrão, `--amend`, `reset --hard`, `rebase` e force push; a confirmação de um ato não vale para o próximo. Trazer a branch padrão para a branch da funcionalidade (sincronizar) não precisa de confirmação. Proibidos ao agente: `--no-verify`, `git add -f`, `git add -A`, `git add .` e desligar a assinatura de commits quando ela existir.
<!--endif-->
<!--if:delivery=push-only-->
- [entrega] **Toda mudança entra por branch; nunca commit direto na branch padrão.** O agente commita na branch da funcionalidade (mensagem em {{V:idioma}}, no imperativo, com escopo; um commit por fase do `plan.md` e um por ciclo de correção, só com a verificação verde, mais um commit final só com os artefatos da execução: diário, eval-report e progresso) e faz push dela. PR só a pedido do dono. **Só com a confirmação explícita do dono na sessão, a cada ato:** merge de PR na branch padrão, qualquer mudança direto na branch padrão, `--amend`, `reset --hard`, `rebase` e force push. Trazer a branch padrão para a branch da funcionalidade (sincronizar) não precisa de confirmação. Proibidos ao agente: `--no-verify`, `git add -f`, `git add -A`, `git add .` e desligar a assinatura de commits quando ela existir.
<!--endif-->
<!--if:delivery=manual-->
- [entrega] **O agente só commita ou sobe código quando o dono pedir.** Nunca commit direto na branch padrão. **Só com a confirmação explícita do dono na sessão, a cada ato:** push, PR, merge, `--amend`, `reset --hard`, `rebase` e force push. Proibidos ao agente: `--no-verify`, `git add -f`, `git add -A` e `git add .`.
<!--endif-->
<!--if:agent_revisor_pr-->
- [revisao-independente] **Merge exige review de um agente de contexto novo.** Antes do merge, o `revisor-de-pr` revisa a PR com contexto novo (recebe a PR e os comandos, nunca a conversa de quem implementou) e roda o teste do que foi implementado, incluindo o de integração quando o comportamento atravessa componentes. O merge continua sendo do dono.
<!--endif-->
<!--if:has_adr-->
- [adr] **Decisão de arquitetura é ADR**, na mesma entrega do código. Especificação, arquitetura e `docs/` mudam no mesmo ciclo do código que mudou o comportamento; documentação não se acumula.
<!--else-->
- [docs-no-ciclo] **Documentação muda no mesmo ciclo do código.** Decisão de arquitetura e mudança de comportamento são registradas em `docs/` na mesma entrega; decisão em aberto fica como proposta com responsável, nunca como fato.
<!--endif-->
- [renomeou] **Renomeou ou moveu símbolo** (tabela, coluna, identificador de domínio, tipo de evento, campo de contrato, arquivo citado)? `git grep` do nome antigo no código **e** em `docs/` e `.claude/`. Hit fora do diff é achado, não ruído.
<!--if:has_llm-->
- [medicao-ia] **Medição com IA:** contexto novo por amostra; controle negativo (um teste que reprove a versão errada); teto de custo explícito em todo script que chama o modelo.
<!--endif-->
<!--if:has_infra-->
- [infra-verificada] **Infraestrutura só conta como aplicada quando verificada contra o recurso real**, com a fonte de verdade em script ou IaC versionado e idempotente; documentar não é aplicar.
<!--endif-->
- [fase-sem-divida] **Uma fase só fecha sem dívida.** Achado de revisão ou decisão pendente da fase não vira "TODO da próxima"; exceção só registrada com data e gatilho (por exemplo, dependência externa bloqueante).
- [segredo] **Segredo nunca aparece em saída de ferramenta.** Só nome e tamanho (`grep -q "^VAR=.\+$"`, `wc`); nunca `cat`, `sed`, `head` ou `grep` de valor em `.env*`, cofre ou credencial. Vazou: avisar na hora, citando só o **nome**, e recomendar rotação.
- [dados-sinteticos] **Exemplo, teste e prompt usam dado sintético.** Nunca dado pessoal real de cliente ou pessoa em arquivo versionado.
