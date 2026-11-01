# Implementation Plan: F04. Roteador de Intenção

**Prerequisites:**
- F01 na `main`: configuração (`Settings`), `build_chat_model`, o dublê `FakeChatModel` e o logger com máscara
- Python 3.11 ou superior e `uv` instalados, com o projeto instalado por `uv sync`; GNU make para o `make check`
- Nenhuma dependência nem variável de ambiente nova
- `GOOGLE_API_KEY` válida no ambiente só para a execução com o Gemini real; o restante roda com `LLM_MODE=fake`, sem chave e sem rede
- Zona vermelha: a extração e a máscara do telefone (Regras 10, 11 e 14) e o prompt do roteador (Regra 13) exigem aviso antes, menor mudança possível, entrega marcada "zona vermelha" e aprovação humana (`zonas-vermelhas.md`)

### Stage 1: Tipos e extração determinística

**1. Tipos do roteamento** - Criar o pacote do roteador com as enumerações, a mensagem do histórico, as entidades, o resultado do roteamento e o esquema da saída do modelo, incluindo o tipo de telefone que só mostra a forma mascarada. Seguir a §6 da spec, inclusive as listas fechadas e as constantes de domínio.

**2. Extração do número do pedido** - Implementar a extração do número do pedido pelas pistas e preenchimentos da §6 da spec e a aceitação do número isolado só quando a Morgana pediu o número.

**3. Reconhecimento e máscara do telefone** - Implementar o reconhecimento do telefone nos formatos da §6 da spec, a máscara de cada trecho reconhecido e a regra que só aceita o telefone isolado quando a Morgana pediu o telefone, garantindo que os dígitos de um telefone nunca virem número do pedido.

### Stage 2: Prompt e chamada ao modelo

**4. Prompt do roteador** - Escrever as instruções, a definição das intenções e das listas fechadas e os few-shots, e montar a requisição com as instruções separadas do payload de dados (mensagem e as 6 mensagens mais recentes do histórico, mascaradas), conforme as §3 e §5 da spec.

**5. Leitura da saída do modelo** - Implementar a leitura do texto devolvido pelo modelo, com a remoção da cerca de código, os decimais lidos sem ponto flutuante e a validação contra o esquema, ignorando qualquer campo de pedido ou telefone vindo do modelo.

**6. Fluxo do roteamento** - Implementar o fluxo da §5 da spec: mensagem vazia recusada, extração e máscara, atalho da resposta isolada pedida, chamada ao modelo, limpeza das intenções com as adiadas e junção das entidades do modelo com as da regra.

**7. Nova tentativa, queda e falha do provedor** - Acrescentar a nova tentativa única para saída inválida, a queda em `chat` com a pergunta fixa e o erro tipado para falha do provedor, sem detalhe nem exceção original, com o log da §5 da spec.

**8. Limiar de confiança e esclarecimento** - Acrescentar a pergunta de esclarecimento abaixo de 0,6 (do modelo ou o texto fixo) e o melhor palpite com aviso quando a Morgana já tinha pedido esclarecimento.

**9. Construção pela configuração** - Implementar a construção do roteador a partir da configuração do F01, com o modelo de chat configurado e temperatura 0, sem chamada de rede, e exportar a API pública do pacote.

### Stage 3: Conjunto rotulado

**10. Conjunto rotulado de mensagens** - Montar o conjunto rotulado declarado nos Prerequisites do contrato (3 mensagens por intenção e 40 ou mais casos rotulados, com erros de digitação, mensagens com 2 intenções e referências ao histórico), com mensagens sintéticas e sem repetir os few-shots do prompt.

### Stage 4: Documentação

**11. README, DEVLOG e CHECKLIST** - Registrar no `README.md` as decisões, as suposições e as limitações do roteador (extração por regra, atalho da resposta isolada, máscara própria, formatos de telefone aceitos, tempo medido), acrescentar a etapa ao `DEVLOG.md` e marcar o F04 no `CHECKLIST.md`. Conferir cada arquivo de `docs/` e as regras de `.claude/` (pelo rascunho e pelo `render`, nunca à mão) e dizer na entrega quais mudaram e quais não precisavam.
