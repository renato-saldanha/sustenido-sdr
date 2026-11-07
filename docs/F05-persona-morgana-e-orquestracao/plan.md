# Implementation Plan: F05. Persona Morgana e Orquestração

**Prerequisites:**
- F01, F02, F03, F04, F06, F07, F08, F09 e F11 implementados e integrados na branch da onda (`feat/onda-4`, empilhada sobre a `feat/onda-3`)
- Python 3.11 ou superior e `uv`, com o projeto instalado por `uv sync`; GNU make para o alvo `check` (sem make, os comandos `uv run` equivalentes do README)
- Nenhuma dependência nova e nenhuma variável de ambiente nova; tudo roda com `LLM_MODE=fake`, sem chave e sem rede, exceto a medição `live`, que exige `GOOGLE_API_KEY` e rede
- **Zona vermelha** (Regras 1, 2, 8 a 10, 13, 15 e 16): prompt da Morgana, bloco de fatos e guarda, ordem entre a recusa do F09 e a verificação do F07 e a retomada de sessão. Avisar antes de mexer, fazer a menor mudança possível, provar o comportamento de segurança, marcar a entrega como "zona vermelha" com o que foi provado e deixar a aprovação para a revisão humana (spec §1)

### Stage 1: Tipos, textos fixos e política de chamadas

**1. Pacote do agente e tipos da resposta** - Criar o pacote do agente com a interface pública, os tipos da resposta e da abertura de sessão e as fontes, sem ler nada na importação, conforme a §4 e a §6 da spec.

**2. Textos fixos e gatilhos** - Escrever os textos fixos do F05 e as listas fechadas de gatilho de reclamação e de identidade da §5 da spec, conferindo que cada texto cabe nos limites da persona e passa no validador do F09 (Regras 2 e 16).

**3. Política de chamadas ao modelo** - Implementar a política de tempo das chamadas ao Gemini (tempo por chamada, novas tentativas com espera e prazo total da mensagem), com relógio e espera injetáveis e só as falhas do provedor repetidas, conforme a §3 e a §5 da spec.

### Stage 2: Persona e redação

**4. Prompt da Morgana** - Escrever o prompt de redação em pt-BR com a persona, as regras, o roteiro de 5 passos e os 6 few-shots da §5, e a montagem das mensagens de redação e de regeneração com a mensagem do cliente, o histórico e os fatos como dados (Regra 13).

**5. Redação** - Implementar a chamada de redação e a de regeneração sobre o modelo de chat injetado, com a temperatura da spec, o texto extraído dos blocos de conteúdo e o rascunho vazio ou o erro do provedor tratados como falha da chamada, sem levar a mensagem original adiante (Regra 14).

### Stage 3: Pipeline do turno

**6. Abertura e retomada de sessão** - Implementar a abertura de sessão nova e a retomada pelo ID com as últimas mensagens, recusando ID malformado ou não emitido sem criar arquivo, pelas interfaces do F11 (Regra 15).

**7. Contexto, trava e roteamento** - Implementar o começo do turno: prazo da mensagem, validação da sessão, trava de turno dentro do prazo, janela do histórico, estado, sinal `awaiting` derivado como na §3 e o roteamento pela política de chamadas, usando só a mensagem mascarada daí em diante (Regra 10).

**8. Escopo e partes por intenção** - Implementar a resposta de escopo do F09 com a precedência da verificação do F07 sobre a recusa de dado pessoal, os casos que respondem o turno inteiro e as partes de cada intenção da tabela da §5, com o F07 chamado no máximo uma vez por turno e fora das novas tentativas (Regras 8 e 9).

**9. Redação, composição e guarda** - Montar o bloco de fatos das partes redigidas, chamar a redação uma vez, compor a resposta (apresentação, partes, oferta de continuar, linha de loja fechada e pergunta de fechamento) e passá-la inteira pelo passo de guarda do F09 com os valores extras do turno e a regeneração ligada à redação (Regras 1 e 2).

**10. Gravação, falhas e log** - Gravar o turno com as intenções e as fontes e o indicador de apresentação relendo o estado, atualizar o `awaiting` em memória, e tratar a instabilidade, o erro inesperado e a falha de gravação como na tabela de Error Handling da §5, com o log só de formas e tipos (Regra 14).

### Stage 4: Montagem na partida

**11. Partida do agente** - Implementar a montagem do agente na partida: registrar as verificações de dados, de políticas e do índice de produtos depois das do F01, rodar a partida e montar o catálogo com o armazém e o índice construídos, a loja, a consulta de pedido, os guardrails, a sessão, a trava, o roteador e a redação, conforme a §5 da spec.

### Stage 5: Medição e documentação

**12. Medição com o Gemini real** - Entregar a medição `live` dos dois critérios do PRD que exigem o modelo real (persona na resposta de preço e tamanho e listas numa amostra própria), com contexto novo por mensagem e teto de chamadas (Regra 26).

**13. Documentação da funcionalidade** - Registrar no `README.md` as decisões, as suposições e as limitações do agente, a etapa no `DEVLOG.md` e o item no `CHECKLIST.md`. Conferir um a um os documentos que a funcionalidade pode deixar velhos, inclusive as divergências da §3 da spec, e propor ao dono as atualizações do `CLAUDE.md` e de `.claude/` (sempre pelo rascunho e pelo `render`, nunca à mão).
