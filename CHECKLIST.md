# CHECKLIST

Entregáveis do projeto, em ordem de execução. Marque `[x]` ao concluir e registre a etapa no [DEVLOG](DEVLOG.md).

Padrão de cada item:

- [ ] **N. Título do entregável**
  - **Critério:** o que precisa estar pronto para considerar concluído
  - **Origem:** onde o requisito está definido

---

## Entregáveis

- [ ] **1. Workflow de IA configurado e validado**
  - **Critério:** skills ajustadas, com modelo por papel e PRD em pt-BR (feito); `init-claude-rules` criada e testada (feito); implementação e avaliação testadas em 4 ondas reais numa fixture descartável (feito); `CLAUDE.md` gerado com o `/init` (feito); PRD gerado com `/prd-writer` em `docs/PRD.md` (feito) e modelo por papel fixado, com Opus em `prd-writer`, `spec-writer` e `init-claude-rules` (feito); `.claude/rules/` e `.claude/agents/` gerados a partir do PRD do projeto com o `/init-claude-rules` (feito em 01-11-2026: 11 regras e 8 agentes, 16 regras de domínio); regras ajustadas à estrutura real depois do F01, porque comandos, pasta de testes e globs `**/*.py` nasceram provisórios (feito em 01-11-2026, depois do F01 mergeado, pelo rascunho em `.claude/.init-claude-rules-last-stage/` e pelo `render`, sem editar `.claude/rules/` à mão: ver a entrada 1.16 do DEVLOG; passo a passo em `.claude/COMO-ATUALIZAR-REGRAS.md` e na entrada 1.9); spec, plano e contrato do F01 gerados em `docs/F01-base-do-projeto-e-configuracao/` (feito em 01-11-2026); spec, plano e contrato de F02, F03, F04, F10 e F11 (onda 2) gerados em `docs/F<ID>-<nome>/` (feito em 01-11-2026, PR #17; etapa 1.18 do DEVLOG); spec, plano e contrato de F06, F07, F08 e F09 (onda 3) gerados em `docs/F<ID>-<nome>/` (feito em 02-11-2026, na branch `feat/onda-3`, empilhada sobre a da onda 2; issues #27 a #30; etapa 1.29 do DEVLOG); spec, plano e contrato do F05 (onda 4) e do F13 (onda 5) gerados em `docs/F05-persona-morgana-e-orquestracao/` e `docs/F13-cli-de-atendimento/` (feito em 02-11-2026, na branch `feat/onda-4`, empilhada sobre a da onda 3; issues #32 e #33; etapa 1.36 do DEVLOG); PRD → spec → implementação testada de ponta a ponta (em andamento: F01 implementado, mergeado (PR #8) e avaliado em 01-11-2026 com o `/implement-and-evaluate` (36 itens PASS e 1 manual, contra o contrato atual, no HEAD `6146d11`; relatórios na PR #9, mergeada), pendências da revisão independente fechadas na PR #10, mergeada, e F01 marcado `done` em 01-11-2026 (item manual aceito pelo dono, etapa 1.17 do DEVLOG); onda 2 implementada e avaliada com o `/implement-and-evaluate`, com as correções da revisão de cada PR feitas, e integrada na PR da onda 2 (branch `feat/onda-2`, ADR-001 §6; etapa 1.28 do DEVLOG), que aguarda a revisão humana (zona vermelha) e o merge, sem nada marcado como concluído antes dele: F02 (46 de 46 itens do contrato, PR #20; item 2), F03 implementado em 02-11-2026 na branch `feat/F03-indice-vetorial-de-politicas` (33 de 33 itens do contrato, relatório em `docs/F03-indice-vetorial-de-politicas/`, correções da revisão da PR #21 feitas; a parte da configuração e da chave é zona vermelha; etapas 1.22 e 1.23 do DEVLOG), F04 (33 de 33 itens do contrato, PR #22; item 3) e F11 implementado e avaliado na branch `feat/F11-historico-e-estado-de-sessao` (40 itens PASS e 11 critérios verificados em 02-11-2026, relatório em `docs/F11-historico-e-estado-de-sessao/eval-report-2026-11-02T01-26-05Z.md`; correções da revisão da PR #18 feitas, etapas 1.26 e 1.27 do DEVLOG); onda 3 implementada e avaliada, e integrada na PR da onda 3 (branch `feat/onda-3`, ADR-001 §6; etapa 1.34 do DEVLOG), que aguarda a revisão humana (zona vermelha) e o merge, sem nada marcado como concluído antes dele: F06 (27 de 27 itens, relatório em `docs/F06-catalogo-preco-e-alternativas/`; etapa 1.30 do DEVLOG), F07 (31 de 31 itens, relatório em `docs/F07-consulta-de-pedido-em-dois-niveis/`; etapa 1.31 do DEVLOG), F08 (19 de 19 itens, relatório em `docs/F08-politicas-e-informacoes-da-loja/`; etapa 1.32 do DEVLOG) e F09 (34 de 34 itens, relatório em `docs/F09-guardrails-de-escopo-privacidade-e-anti-alucinacao/`; etapa 1.33 do DEVLOG); onda 4 implementada (F05 na branch `feat/F05-persona-morgana-e-orquestracao`, 5 etapas do plano e 247 testes sem LLM em `tests/unit/agent/`, em 02-11-2026; etapa 1.37 do DEVLOG), aguardando a avaliação com o Gemini real, a revisão humana (zona vermelha) e o merge, sem nada marcado como concluído antes dele; onda 5 em andamento: F13 implementado na branch `feat/F13-cli-de-atendimento` (3 etapas do plano e 48 testes sem LLM em `tests/unit/test_cli_chat*.py`, em 02-11-2026; etapa 1.38 do DEVLOG), aguardando a revisão humana (zona vermelha adjacente) e o merge, sem nada marcado como concluído antes dele; depois, seguir pelas ondas)
  - **Origem:** decisão do dono; desafio, "Entregáveis" item 2 (uso de assistentes de código no README)

- [ ] **2. Tratamento dos dados**
  - **Critério:** dados de `data/*.csv` e as políticas em `data/políticas_da_loja.pdf` limpos e prontos para consulta pelo agente. Andamento: os 6 CSVs estão tratados e consultáveis com pandas (F02 implementado e avaliado em 01-11-2026 (46 de 46 itens do contrato e 12 de 12 critérios), com as correções da revisão da PR #20 feitas: carga única, tipos, `specs`, disponibilidade, promoções, busca por nome e por filtro, pedido, telefone e relatório de qualidade; etapa 1.21 do DEVLOG), e o PDF de políticas é extraído, dividido em 25 trechos e conferido (F03, implementado e avaliado em 02-11-2026, com as correções da revisão da PR #21 feitas; etapas 1.22 e 1.23 do DEVLOG); os dois integrados na PR da onda 2 (branch `feat/onda-2`, ADR-001 §6), aguardando revisão humana e merge, e não concluídos até o merge
  - **Origem:** desafio, "Tratamento dos dados" (e a loja fornecer os materiais em `data/` e as políticas)

- [ ] **3. Agente de atendimento em Python**
  - **Critério:** assume a persona da loja, responde com base no contexto, sabe quando consultar dados (disponibilidade, preços, status de pedido) e quando consultar políticas (troca, horários, pagamento) e lida com perguntas fora do escopo (em andamento: roteador de intenção F04 implementado em 01-11-2026 (etapas 1.24 e 1.25 do DEVLOG), com a medição `live` feita em 02-11-2026: acerto de 57 de 57 mensagens rotuladas e 33 de 33 itens do contrato, mas p95 de 7,23 s contra a meta de 3 s, registrado como limitação aberta do dono; correções da revisão da PR #22 feitas; integrado na PR da onda 2 (branch `feat/onda-2`, ADR-001 §6) com F02 e F03 (consultas de dados e de políticas, item 2) e F11 (histórico e estado de sessão, item 1), aguardando revisão humana (zona vermelha: máscara do telefone e prompt do roteador) e merge; catálogo, preço e alternativas (F06) implementado em 02-11-2026 na branch `feat/F06-catalogo-preco-e-alternativas`, com fatos de preço, PIX, parcelamento, promoção e disponibilidade, alternativas, listagens, pergunta aberta e o índice de produtos na partida (zona vermelha, aprovação humana; 27 de 27 itens do contrato; etapa 1.30 do DEVLOG); consulta de pedido em dois níveis (F07) implementada em 02-11-2026 na branch `feat/F07-consulta-de-pedido-em-dois-niveis`, com 70 testes sem LLM em `tests/unit/orders/` (zona vermelha: verificação por telefone, bloqueios e dados pessoais; 31 de 31 itens do contrato; etapa 1.31 do DEVLOG); políticas e informações da loja (F08) implementadas em 02-11-2026 na branch `feat/F08-politicas-e-informacoes-da-loja`, em 4 fases (19 de 19 itens do contrato; etapa 1.32 do DEVLOG); guardrails de escopo, privacidade e anti-alucinação (F09) implementados em 02-11-2026 na branch `feat/F09-guardrails-de-escopo-privacidade-e-anti-alucinacao` (zona vermelha: validador, texto seguro e filtro de privacidade; 34 de 34 itens do contrato; etapa 1.33 do DEVLOG); as quatro integradas na PR da onda 3 (branch `feat/onda-3`, ADR-001 §6; etapa 1.34 do DEVLOG; correções do review da PR #31 na etapa 1.35), aguardando a revisão humana e o merge; a persona Morgana e a orquestração (F05) implementadas em 02-11-2026 na branch `feat/F05-persona-morgana-e-orquestracao`: pipeline em processo que abre ou retoma a sessão, roteia, chama os tratadores, redige com a persona numa só chamada, passa a resposta inteira pela guarda do F09 (uma regeneração, texto seguro) e grava o turno, com a política de tempo do Gemini (15 s, 2 novas tentativas e 45 s por mensagem), a precedência da verificação do pedido sobre a recusa de dado pessoal e `start_agent` na partida (zona vermelha: prompt, bloco de fatos, guarda, retomada de sessão e precedência; a medição com o Gemini real é do avaliador; etapa 1.37 do DEVLOG); a CLI de atendimento (F13) implementada em 02-11-2026 na branch `feat/F13-cli-de-atendimento`: `sustenido-sdr chat [--session ID] [--save CAMINHO.md]` chama o agente no mesmo processo, com `/novo`, `/sair` e `/ajuda`, a retomada pelo ID que o F05 valida, o fim por Ctrl+C e Ctrl+D e a transcrição em Markdown com o telefone mascarado (zona vermelha adjacente: ID de sessão e máscara; 48 testes sem LLM; a conferência dos acentos num terminal Windows e a conversa com o Gemini real ficam pendentes; etapa 1.38 do DEVLOG); F10, F12, F14 e F15 ainda não)
  - **Origem:** desafio, "O que você precisa construir"

- [ ] **4. Decisões técnicas definidas e justificadas**
  - **Critério:** abordagem do agente, modelo e provedor, interface e persistência do histórico escolhidos e justificados no README
  - **Origem:** desafio, "Decisões Técnicas"

- [ ] **5. Conversas de exemplo (3 a 5)**
  - **Critério:** arquivos `.md`, `.txt` ou imagem no repositório, com cenários variados e ao menos uma conversa não trivial (dados em tempo real ou regra de política)
  - **Origem:** desafio, "Entregáveis" item 3

- [ ] **6. README.md completo**
  - **Critério:** instruções para rodar, justificativas técnicas, limitações conhecidas (e o que faria com mais tempo) e uso de assistentes de código; **em inglês** (o e-mail do processo exige "All responses must be in English")
  - **Origem:** desafio, "Entregáveis" item 2; e-mail do processo seletivo

- [ ] **7. Repositório Git público com histórico real**
  - **Critério:** link do GitHub com commits de progresso real (sem force-push de tudo em um único commit)
  - **Origem:** desafio, "Entregáveis" item 1

- [ ] **8. Envio por e-mail dentro do prazo**
  - **Critério:** link do repositório respondendo o e-mail do processo, sem alterações no repositório após a data e hora de entrega. Prazo: fim do segundo dia útil depois de 31-10-2026, às 23:59, ou seja, **terça 03-11-2026** (se Finados, 02-11, conta como dia útil) ou **quarta 04-11-2026** (se não conta); fuso não informado; **confirmar com a recrutadora** (contato no e-mail do processo, fora do git). O planejamento usa terça como meta e quarta como folga ([ADR-001](docs/ADR-001-escopo-enxuto-do-piloto.md))
  - **Origem:** desafio, "Como Entregar"; e-mail do processo seletivo

- [ ] **9. PDF em inglês enviado pelo Google Forms**
  - **Critério:** arquivo `.pdf` em inglês, nomeado `Renato Saldanha - AI Engineer – Full-Stack para Aplicações com IA Generativa.pdf`, com o link do repositório, as decisões técnicas e as limitações, enviado pelo Forms com a conta Gmail logada e sem editar os campos pré-preenchidos (a primeira página não tem campo de arquivo: conferir a página seguinte; se não houver, escrever à recrutadora). O conteúdo vem do DEVLOG (em pt-BR) e do README, escrito em inglês no PDF (decisão do dono, 02-11-2026)
  - **Origem:** e-mail do processo seletivo (etapa "Written Case")

- [x] **10. Escopo enxuto do piloto decidido e registrado**
  - **Critério:** [ADR-001](docs/ADR-001-escopo-enxuto-do-piloto.md) aprovada ou ajustada pelo dono (corte de funcionalidades, CLI no mesmo processo e uma PR por onda); depois da aprovação, PRD e `prd_progress.json` regenerados, `limites-criticos.md` atualizado pelo rascunho e `render`, e `CLAUDE.md` ajustado com a permissão do dono (ADR aprovada pelo dono em 02-11-2026, como está; `CLAUDE.md`, `documentacao.md` e `revisor-de-documentacao` ajustados no mesmo dia, etapa 1.20 do DEVLOG; também no mesmo dia, o PRD e o `prd_progress.json` regenerados pelo `prd-writer` e o `limites-criticos.md` atualizado pelo rascunho e `render`, com as metas adiadas)
  - **Origem:** decisão do dono; e-mail do processo ("the simplest way possible")

---

## Antes da entrega

- [ ] README e DEVLOG revisados, sem `_a preencher_` restantes
- [ ] Nenhum segredo ou dado sensível versionado
- [ ] Suposições para pontos ambíguos do enunciado documentadas no README
- [ ] Repositório público e última `main` mergeada antes do prazo (nada muda depois)
- [ ] README, PDF e notas das conversas de exemplo em inglês
- [ ] Todos os itens acima marcados
