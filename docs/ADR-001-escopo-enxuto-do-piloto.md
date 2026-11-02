# ADR-001: Escopo enxuto do piloto para o prazo do desafio

- **Data:** 02-11-2026
- **Status:** Aceita pelo dono em 02-11-2026, como está (seção 8). Só o prazo e o campo de upload do Forms seguem a confirmar com a recrutadora.
- **Responsável pela decisão:** dono do projeto.
- **Fontes:** e-mail do processo seletivo (`.claude/email.md`, fora do git), `docs/desafio_tecnico_ai_eng_artefact.pdf`, `docs/PRD.md`, `docs/prd_progress.json`, `DEVLOG.md` e o histórico do Git.

## 1. Contexto

### 1.1 O que o e-mail do processo exige

| Ponto do e-mail | Consequência para o projeto |
|---|---|
| O caso foi enviado em 31/10/2026 (sábado). O prazo é o fim do segundo dia útil depois dessa data, às 23:59. | Segunda 02/11 é Finados, feriado nacional. Se não conta como dia útil, o prazo é **quarta 04/11 às 23:59**; se conta, é **terça 03/11 às 23:59**. O fuso não está dito. A leitura é ambígua e deve ser confirmada com a recrutadora. O planejamento usa a leitura mais curta (terça) como meta e a quarta como folga. |
| "This test is designed to assess your logical reasoning, and you should solve it in the simplest way possible." | O critério é raciocínio e simplicidade, não completude de produção. |
| Entrega em `.pdf`, pelo Google Forms, com conta Gmail. | O formulário (primeira página) traz nome, e-mail, cargo, LinkedIn e Greenhouse ID, e não tem campo de arquivo nessa página. Há "Avançar", então o upload deve estar na página seguinte, o que ainda não foi verificado. |
| "All responses must be in English!" | README, o PDF e as notas das conversas de exemplo precisam estar em inglês. As falas da Morgana e do cliente ficam em português, porque o agente atende em pt-BR. |
| Arquivo nomeado `[Nome] - [Cargo]`. | `Renato Saldanha - AI Engineer – Full-Stack para Aplicações com IA Generativa.pdf`. |
| O PDF do desafio pede o link do repositório público por resposta ao e-mail, e não altera nada depois do prazo. | Os dois canais são atendidos: o PDF pelo Forms e o link por e-mail. O último merge na `main` precisa acontecer antes do prazo. |

### 1.2 Onde o projeto está

- Só o F01 está implementado (`status: done`). O `src/` tem cerca de 1.230 linhas. F02, F03, F04, F10 e F11 têm spec, plano e contrato, sem código. F05 a F09 e F12 a F15 não têm nem spec.
- O F01 levou cerca de 16 h corridas entre o início (01-11, 03:15) e o merge final (01-11, 19:05): 4 PRs e 79 commits até o merge da PR #11, e a maior parte do tempo foi em ciclos de avaliação e revisão independente (DEVLOG 1.9 a 1.17). O gargalo é o ritual de processo (Regras 22 e 23), não a escrita do código.
- Restam 14 funcionalidades em 6 ondas. Com o mesmo ritual por funcionalidade, elas não cabem em 1 a 2 dias.

### 1.3 Onde o PRD está acima do que o desafio avalia

O desafio diz que avalia "lógica, clareza e iniciativa" e que importa mais "como você resolve o problema e toma decisões do que uma solução perfeita". Os itens obrigatórios são persona, resposta com base no contexto, saber quando consultar dados ou políticas, lidar com o fora de escopo, README, 3 a 5 conversas de exemplo e histórico Git real. Estão acima disso: rate limit por sessão e por IP, trava de concorrência do modelo, protocolo de encaminhamento persistido, API HTTP separada da CLI e suíte de 55 casos com limiares percentuais e relatório.

O próprio PRD já separa **Core Scope** de **Full Scope** em F06, F07, F12 e F13. O corte abaixo adota o Core e usa o que o PRD já prevê.

## 2. Decisão

Entregar o piloto como **uma fatia vertical completa e enxuta**: o agente funcionando pela CLI, com dados exatos, políticas por busca vetorial, pedido em dois níveis e guardrails essenciais, mais as conversas de exemplo e a documentação em inglês. O restante vira "o que eu faria com mais tempo" no README.

## 3. O que muda, funcionalidade a funcionalidade

| Funcionalidade | Decisão | Justificativa | Alternativa descartada |
|---|---|---|---|
| F02 Dados | Mantém. | Preço, estoque e pedido por consulta exata com pandas é a base do "saber quando consultar dados". | — |
| F03 Políticas | Mantém. | É o lado "políticas" do desafio (troca, horário, pagamento). A reconstrução das tabelas do PDF fica, porque horário e endereço dependem delas. | Colocar as políticas inteiras no prompt: perde a justificativa de RAG pedida no README. |
| F04 Roteador | Mantém, com saída de até 2 intenções. | É a decisão central de abordagem. A extração e a máscara do telefone são zona vermelha (Regra 10) e não se cortam. | — |
| F11 Histórico | Mantém só: JSON por sessão, ID emitido pelo servidor (Regra 15), estado de verificação e contador por pedido. Sem fila de escrita entre sessões simultâneas além do estritamente necessário. | O desafio pede persistência "se fizer sentido" e o F07 precisa do estado. | Só memória do processo: perde a retomada por `--session`. |
| F06 Catálogo | **Core Scope**: preço, PIX, parcelas, promoção, disponibilidade e até 3 alternativas. Sem a comparação entre produtos. | Cobre as perguntas do enunciado ("quanto custa o GD20", "violões até R$ 1.000"). A comparação é o Full Scope do próprio PRD. | — |
| F07 Pedido | **Core Scope completo, sem afrouxar nenhuma regra.** O Full Scope (estimativa de devolução e previsão vencida) entra só se sobrar tempo. | É zona vermelha (Regras 8 e 9) e é o ponto de privacidade do projeto: os números de pedido são sequenciais. Cortar o contador por pedido ou a expiração enfraqueceria a regra, e as regras só mudam pelo ciclo do `render`. | Nível único só com o número: libera dado pessoal de qualquer pedido. |
| F08 Políticas e loja | Mantém, com "a loja está aberta agora?". | É a conversa não trivial exigida pelo desafio (regra de política com dado em tempo real) e custa pouco com o relógio do F01. | — |
| F09 Guardrails | **Versão enxuta**: redirecionamento de acessórios e de fora de escopo, ignorar tentativa de mudar as regras, filtro de privacidade e validador de valores (reais, percentuais, parcelas, datas, número de pedido) com uma regeneração e texto seguro. | O validador é o diferencial contra alucinação (Regras 1 e 2). Sai a conferência de URL, rastreio e nome de produto no validador. | Só instrução no prompt: não garante nada e contraria a Regra 2. |
| F10 Encaminhamento | **Cortado para uma mensagem fixa**: a Morgana orienta o WhatsApp da loja e informa o retorno em até 24 horas úteis. Sem `handoffs.jsonl` e sem protocolo. | Persistir encaminhamento é qualidade de produto, não critério do desafio. Como a Morgana não diz que registrou nada, a Regra 16 continua válida e a exceção da Regra 10 passa a não ter uso. O spec já escrito fica como "próximo passo". | Manter o registro local: ~5 h de implementação, avaliação e revisão por um recurso que o avaliador não vê. |
| F05 Morgana | Mantém. | É o agente. O prompt combina roteiro de raciocínio e few-shots (decisão do dono). | — |
| F13 CLI | **Passa a chamar o agente no mesmo processo.** Mantém `/novo`, `/sair`, `/ajuda`, `--session` e `--save`. A dependência muda de F12 para F05. | Desafio: "CLI, notebook, API ou UI simples. O foco é o agente funcionando". O agente fica utilizável logo depois do F05, e não só depois de duas camadas HTTP. | Manter CLI sobre HTTP: exige F12 pronto antes de qualquer demonstração. |
| F12 API | **Core mínimo, depois da CLI e só se houver tempo**: `POST /sessions`, `POST /chat`, `GET /health`. Sem rate limit, sem trava de concorrência e sem `GET /sessions/{id}/messages`. | A stack decidida inclui FastAPI, então a camada fina existe. Os limites de taxa eram suposição de uso (DEVLOG, "Onde a IA errou") e protegem um serviço que o piloto não expõe. | Cortar a API de vez: contraria a stack já decidida e perde a justificativa "CLI como cliente". Fica como segunda opção. |
| F14 Exemplos | Mantém as 5 conversas, geradas pela CLI com o Gemini real e com `REFERENCE_DATE`. A conferência automática dos exemplos vira conferência manual. | É entregável obrigatório (3 a 5, uma não trivial). | — |
| F15 Avaliação | **Reduzida**: os testes sem LLM de cada funcionalidade (TDD) mais cerca de 12 casos golden e 6 adversariais com o Gemini. Sem os mínimos 40/15, sem relatório em Markdown e sem limiares percentuais. | O desafio pede raciocínio, não uma suíte de avaliação de produto. A prova de que o roteamento e os guardrails funcionam continua existindo, em tamanho proporcional. | Cortar a avaliação com Gemini: sem ela, não há evidência de que o agente roteia e recusa certo. |

## 4. O que não muda

- As **zonas vermelhas** (`.claude/rules/zonas-vermelhas.md`) mantêm o comportamento: consulta de pedido em dois níveis, dados pessoais, preço e promoção, disponibilidade, validador e prompts. O corte tira funcionalidades inteiras e não afrouxa a proteção das que ficam, com uma exceção: o validador do F09 deixa de conferir URL, rastreio e nome de produto no piloto (§3, F09), o que afrouxa a zona do validador nesses três tipos de valor. A Regra 2 foi alinhada a isso, e o desvio aguarda a confirmação explícita do dono.
- As 16 regras invioláveis continuam valendo, com três ajustes de texto pelo rascunho e `render` em 02-11-2026: a Regra 2 sem URL, rastreio e nome de produto (desvio a confirmar pelo dono); a Regra 10 sem a exceção do contato em `handoffs.jsonl`; e a Regra 16 descrevendo a mensagem fixa do F05, sem registro.
- TDD (Regra 21) e a evidência de pronto (Regra 17).
- Branch e PR para tudo, sem push direto na `main` (Regra 22).

## 5. Consequências

**Positivas**
- O agente fica utilizável pela CLI na onda 5 (F13, logo depois do F05), e não na 6.
- Reduz o caminho crítico de 7 ondas para 6 (o F14 depende do F13), com a API opcional na onda 5 (contagem corrigida na regeneração do PRD, 02-11-2026).
- Cada corte vira justificativa do README ("o que eu faria com mais tempo"), o que o desafio pede.

**Negativas e riscos**
- A CLI no mesmo processo muda o PRD (F13 consumia F12). O contrato de F13 e o de F12 ainda não existem, então não há retrabalho em spec.
- Os limites de `limites-criticos.md` dos itens cortados (taxa, concorrência, encaminhamento, avaliação) ficam como metas adiadas.
- O critério "mais de 40 casos" do PRD §4 não será cumprido; precisa sair do PRD ou ser marcado como adiado. Resolvido na regeneração do PRD (02-11-2026): cerca de 12 casos golden e 6 adversariais.
- Risco de prazo continua: mesmo enxuto, são 9 funcionalidades a implementar. Gatilho de corte adicional: se na terça às 12:00 o F05 não estiver integrado, o F06 perde as alternativas e o F08 perde o "aberto agora".

## 6. Processo (desvio proposto das Regras 22 e 23)

As Regras 22 e 23 pedem uma PR e uma revisão independente por funcionalidade. É o gargalo medido no F01.

- **Proposta:** uma PR por onda, um commit por fase do plano, e o `revisor-de-pr` com contexto novo uma vez por onda, rodando os testes de todas as funcionalidades da PR. O merge continua sendo do dono.
- **O que se mantém:** branch de funcionalidade, verificação verde em cada commit, review de contexto novo antes de qualquer merge e zona vermelha marcada na entrega.
- **O que muda:** o número de PRs e de revisões.
- **Responsável:** dono do projeto. Sem a aprovação explícita, o ritual por funcionalidade continua valendo.

## 7. Plano de execução

| Quando | O quê |
|---|---|
| Hoje, 02/11 | Onda 2 enxuta: F02, F03, F04 e F11 (F10 sai). Onda 3: F06 Core, F07 Core, F08 e F09 enxuto. |
| Terça, 03/11, manhã | F05 e a CLI no mesmo processo. |
| Terça, tarde | Conversas de exemplo, README em inglês e PDF. Se o prazo for terça, o envio fecha aqui. |
| Quarta, 04/11 (só se o prazo for quarta) | Folga: F12 mínimo, Full Scope do F07, conferência final, envio pelo Forms e por e-mail. |

## 8. Decisões do dono (02-11-2026)

1. **Corte da seção 3: aprovado como está**, inclusive o F10 como mensagem fixa e a CLI no mesmo processo. A PR #19 (F10 completo) fica fora do piloto.
2. **Desvio das Regras 22 e 23 da seção 6: aprovado.** Uma PR e uma revisão independente por onda; as PRs podem vir empilhadas, cada uma com base na anterior, e o dono as mergeia em ordem, com merge commit.
3. **Prazo:** segue a confirmar com a recrutadora (terça ou quarta), junto com o campo de upload do Forms. O plano usa terça.
4. **Idioma: decidido.** README, PDF e notas das conversas de exemplo em inglês. O DEVLOG fica em pt-BR, e o PDF em inglês é feito a partir dele. O `CLAUDE.md` e a regra `documentacao.md` foram ajustados.
5. **Repositório público: conferido** (`gh repo view`: `PUBLIC`).

## 9. Documentos afetados depois da aprovação

| Documento | Situação | Ação |
|---|---|---|
| `docs/PRD.md` (§4, §6 F10/F12/F13/F14/F15, §7, §8) e `docs/prd_progress.json` | **Feito em 02-11-2026** pelo `prd-writer` (F10 `removed`, 6 ondas) | Regenerar pelo `prd-writer` (a regra `documentacao.md` proíbe editar IDs, dependências e ondas à mão), depois os specs das funcionalidades afetadas. |
| `.claude/rules/limites-criticos.md` | **Feito em 02-11-2026**, pelo rascunho e `render` (seção "Metas adiadas (ADR-001)") | Marcar as metas adiadas, pelo rascunho e `render`. |
| `CLAUDE.md` | **Feito em 02-11-2026**, com a permissão do dono | Interface "CLI no mesmo processo, com API opcional", idioma da entrega, processo por onda, roteador de 6 intenções e a seção "Guardrails de escopo". |
| `.claude/rules/documentacao.md` e `.claude/agents/revisor-de-documentacao.md` | **Feito em 02-11-2026**, pelo rascunho e `render` | Exceção de idioma: a entrega ao avaliador é em inglês. |
| `README.md` | Pendente | Escrever em inglês, com as decisões desta ADR em "Known limitations". |
| `DEVLOG.md` e `CHECKLIST.md` | **Atualizados** na entrega desta ADR e na aprovação | Etapas 1.19 e 1.20, prazo e itens 9 e 10. |
| `.claude/rules/` e `.claude/agents/` (8 arquivos e mais 3 na segunda rodada) | **Feito em 02-11-2026**, em duas rodadas do `render`, com conferência de fontes por agente novo | Regras 2, 10, 16 e 19, zonas vermelhas, `core`, `arquitetura`, `integracoes`, `dados`, `ia-e-prompts` e dois agentes revisores alinhados ao PRD novo. |
| Specs de F01, F04 e F11 (citam o F10 entre os consumidores) | Pendente; gatilho: antes do merge da PR da onda 2 (#26) | Tirar o F10 das listas de consumidores. |
| `README.md` (limitações) | Pendente; gatilho: reescrita em inglês (§7) | Registrar também: comparação entre produtos sem resposta definida (o F04 ainda roteia para `product`) e o limite de 1 a 1000 caracteres só na API opcional. |
| `DEVLOG.md` (tabela de decisões) | **Feito em 02-11-2026** | Linhas substituídas pela ADR marcadas como tal. |
