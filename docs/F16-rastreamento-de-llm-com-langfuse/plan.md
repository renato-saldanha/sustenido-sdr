# Implementation Plan: F16. Rastreamento de LLM com Langfuse

**Prerequisites:**
- F01, F05 e F13 implementados (estão na `main`), com o resto do pipeline por trás do F05.
- Python 3.11 ou superior e `uv`. GNU make para o alvo `check`; sem make, valem os comandos `uv run` equivalentes do README.
- Dependências novas: `langfuse` 5.x, que traz o OpenTelemetry, e `langsmith`, declarado. Com o `langfuse` instalado, o `langsmith` carrega o OpenTelemetry mesmo com o rastreamento desligado (ADR-002, decisão 12); o que o desligado garante é que o `langfuse` não é carregado.
- Variáveis novas: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` e `LANGFUSE_BASE_URL`. Os testes rodam sem chave e sem rede, com o rastreamento ligado só pelo rastreador de teste.
- **Zona vermelha** (Regras 10, 11, 14, 15 e 28): configuração e chaves, máscara do que sai, hash do ID de sessão e LangSmith desligado. No que é enviado, a chave do Gemini e a secreta do Langfuse nunca aparecem, e a pública só no atributo `public_key` do escopo de instrumentação, onde o SDK a põe (ADR-002, decisão 11; Regra 14). Avisar antes de mexer, fazer a menor mudança e provar cada comportamento em teste (spec §1).

### Stage 1: Configuração e partida

**1. Variáveis do Langfuse** - Acrescentar as três variáveis à configuração central, com a validação do par, o endereço padrão, a decisão de ligar e o registro das duas chaves como segredo. Atualizar os quatro lugares que a regra de arquitetura exige para variável nova, conforme a §3 e a §5 da spec (Regras 14 e 28).

**2. Linha do `check`** - Acrescentar a verificação de rastreamento ao registro de partida, logo depois da linha da chave do Gemini, só a partir da configuração, conforme a §5 da spec.

**3. Dependências** - Declarar o SDK do Langfuse e o `langsmith` no `pyproject.toml` e atualizar o `uv.lock`, conforme a §3 da spec.

### Stage 2: Ganchos nas camadas existentes

**4. Callbacks e LangSmith** - Permitir que a montagem do modelo de chat, do roteador e do agente receba callbacks opcionais. Desligar o LangSmith no código em toda montagem de modelo de chat, conforme a §3 e a §5 da spec.

**5. Números do turno** - Fazer o pipeline calcular uma vez, por turno, o resultado do guardrail, o número de chamadas ao modelo e a duração. Usar esses valores na linha de log e devolvê-los na resposta do agente. Atualizar quem constrói essa resposta (Regra 25), conforme a §4 e a §5 da spec.

### Stage 3: Pacote de rastreamento

**6. API leve e log do SDK** - Criar o pacote de rastreamento com a parte que não carrega o SDK `langfuse` e a redução do log do SDK e do OpenTelemetry a um aviso fixo, conforme a §3 e a §5 da spec.

**7. Máscara de exportação e handler** - Implementar o gancho de máscara de exportação com falha fechada e o handler do LangChain que troca o texto do erro do modelo pelo tipo, conforme a §3 e a §6 da spec (Regras 10, 11 e 14).

**8. Rastreador** - Implementar o rastreador sobre o SDK, com o cliente num provedor próprio e a máscara, a observação do turno com a sessão em hash e sem deixar exceção atravessá-la, o envio pendente com espera limitada e o mecanismo de teste que captura o que seria enviado. Detalhes na §3, na §5 e na §6 da spec (Regra 15).

### Stage 4: Chat e documentação

**9. Rastreamento no `chat`** - Ligar o rastreador ao `chat` quando a configuração manda: import tardio do SDK, callbacks na montagem do agente, um trace em volta de cada turno e o envio pendente em toda saída, sem mudar a tela nem o código de saída. Detalhes no Fluxo da §5 da spec.

**10. Documentação da funcionalidade** - Registrar no `README.md`, em inglês, a configuração opcional, as decisões e as limitações (dados de nível 2 no Langfuse, a retenção do plano e o hash de cerca de 50 bits da sessão), mais a etapa no `DEVLOG.md` e o item 9 no `CHECKLIST.md`. Conferir um a um os documentos que a funcionalidade pode deixar velhos e propor ao dono as atualizações do `.claude/` (pelo rascunho e pelo `render`) e do `CLAUDE.md` (só com permissão).
