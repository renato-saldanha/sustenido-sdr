# CHECKLIST

Entregáveis do projeto, em ordem de execução. Marque `[x]` ao concluir e registre a etapa no [DEVLOG](DEVLOG.md).

Padrão de cada item:

- [ ] **N. Título do entregável**
  - **Critério:** o que precisa estar pronto para considerar concluído
  - **Origem:** onde o requisito está definido

---

## Entregáveis

- [ ] **1. Workflow de IA configurado e validado**
  - **Critério:** skills ajustadas, com modelo por papel e PRD em pt-BR (feito); `init-claude-rules` criada e testada (feito); implementação e avaliação testadas em 4 ondas reais numa fixture descartável (feito); `CLAUDE.md` gerado com o `/init` (feito); PRD gerado com `/prd-writer` em `docs/PRD.md` (feito) e modelo por papel fixado, com Opus em `prd-writer`, `spec-writer` e `init-claude-rules` (feito); `.claude/rules/` e `.claude/agents/` gerados a partir do PRD do projeto com o `/init-claude-rules` (feito em 01-11-2026: 11 regras e 8 agentes, 16 regras de domínio); regras ajustadas à estrutura real depois do F01, porque comandos, pasta de testes e globs `**/*.py` nasceram provisórios (feito em 01-11-2026, depois do F01 mergeado, pelo rascunho em `.claude/.init-claude-rules-last-stage/` e pelo `render`, sem editar `.claude/rules/` à mão: ver a entrada 1.16 do DEVLOG; passo a passo em `.claude/COMO-ATUALIZAR-REGRAS.md` e na entrada 1.9); spec, plano e contrato do F01 gerados em `docs/F01-base-do-projeto-e-configuracao/` (feito em 01-11-2026); spec, plano e contrato de F02, F03, F04, F10 e F11 (onda 2) gerados em `docs/F<ID>-<nome>/` (feito em 01-11-2026, PR #17; etapa 1.18 do DEVLOG); PRD → spec → implementação testada de ponta a ponta (em andamento: F01 implementado, mergeado (PR #8) e avaliado em 01-11-2026 com o `/implement-and-evaluate` (36 itens PASS e 1 manual, contra o contrato atual, no HEAD `6146d11`; relatórios na PR #9, mergeada), pendências da revisão independente fechadas na PR #10, mergeada, e F01 marcado `done` em 01-11-2026 (item manual aceito pelo dono, etapa 1.17 do DEVLOG); depois, seguir pelas ondas; F03 implementado em 02-11-2026 na branch `feat/F03-indice-vetorial-de-politicas`, etapa 1.19 do DEVLOG; avaliado pelo `/implement-and-evaluate` (33 de 33 itens do contrato, relatório em `docs/F03-indice-vetorial-de-politicas/`) e com a PR #21 aberta, que aguarda a revisão humana (a parte da configuração e da chave é zona vermelha) e o merge da própria #21 (a PR #23, correção do prazo de 5 s do `check` do F01, já foi mergeada e a branch está sincronizada com a `main`); ainda não concluído)
  - **Origem:** decisão do dono; desafio, "Entregáveis" item 2 (uso de assistentes de código no README)

- [ ] **2. Tratamento dos dados**
  - **Critério:** dados de `data/*.csv` e as políticas em `data/políticas_da_loja.pdf` limpos e prontos para consulta pelo agente (em andamento: o PDF de políticas é extraído, dividido em 25 trechos e conferido pelo F03, implementado em 02-11-2026; os CSVs ficam com o F02)
  - **Origem:** desafio, "Tratamento dos dados" (e a loja fornecer os materiais em `data/` e as políticas)

- [ ] **3. Agente de atendimento em Python**
  - **Critério:** assume a persona da loja, responde com base no contexto, sabe quando consultar dados (disponibilidade, preços, status de pedido) e quando consultar políticas (troca, horários, pagamento) e lida com perguntas fora do escopo
  - **Origem:** desafio, "O que você precisa construir"

- [ ] **4. Decisões técnicas definidas e justificadas**
  - **Critério:** abordagem do agente, modelo e provedor, interface e persistência do histórico escolhidos e justificados no README
  - **Origem:** desafio, "Decisões Técnicas"

- [ ] **5. Conversas de exemplo (3 a 5)**
  - **Critério:** arquivos `.md`, `.txt` ou imagem no repositório, com cenários variados e ao menos uma conversa não trivial (dados em tempo real ou regra de política)
  - **Origem:** desafio, "Entregáveis" item 3

- [ ] **6. README.md completo**
  - **Critério:** instruções para rodar, justificativas técnicas, limitações conhecidas (e o que faria com mais tempo) e uso de assistentes de código
  - **Origem:** desafio, "Entregáveis" item 2

- [ ] **7. Repositório Git público com histórico real**
  - **Critério:** link do GitHub com commits de progresso real (sem force-push de tudo em um único commit)
  - **Origem:** desafio, "Entregáveis" item 1

- [ ] **8. Envio por e-mail dentro do prazo**
  - **Critério:** link do repositório respondendo o e-mail do processo, sem alterações no repositório após a data e hora de entrega (prazo: a confirmar no e-mail)
  - **Origem:** desafio, "Como Entregar"

---

## Antes da entrega

- [ ] README e DEVLOG revisados, sem `_a preencher_` restantes
- [ ] Nenhum segredo ou dado sensível versionado
- [ ] Suposições para pontos ambíguos do enunciado documentadas no README
- [ ] Todos os itens acima marcados
