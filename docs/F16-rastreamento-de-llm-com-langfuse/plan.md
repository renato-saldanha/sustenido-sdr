# Implementation Plan: F16. Rastreamento de LLM com Langfuse

**Prerequisites:**
- F01, F05 e F13 implementados (o `chat` no mesmo processo, `start_agent` e a política de chamadas do F05), com o `make check` verde antes de começar
- Python 3.11 ou superior e `uv`; GNU make para o alvo `check` (sem make, os comandos `uv run` equivalentes do README)
- Dependências novas: `langfuse` 5.x, com o SDK e o exportador do OpenTelemetry que ele traz, e `langsmith` declarado de forma explícita (spec §4)
- Variáveis de ambiente novas: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` e `LANGFUSE_BASE_URL` (spec §5); tudo roda sem chave real e sem rede, com o envio capturado em memória
- **Zona vermelha** (Regras 10, 11, 14, 15 e 28): configuração e chaves, rastreamento com Langfuse e o bloco de fatos no trace. Avisar antes de mexer, fazer a menor mudança, provar em teste e marcar a entrega (spec §1)

### Stage 1: Configuração e partida

**1. Dependências** - Acrescentar o SDK do Langfuse e as bibliotecas que o código passa a importar diretamente ao `pyproject.toml`, com piso pela versão resolvida, e atualizar o `uv.lock`, conforme a §4 da spec.

**2. Variáveis e regra do par** - Acrescentar as duas chaves como segredos e o endereço opcional à configuração central, com o valor em branco tratado como ausente, a regra que encerra a partida com uma chave sem a outra, a propriedade que diz se o rastreamento liga e o registro das chaves na máscara do logger, conforme a §3 (decisões 2 e 3) e a §5 da spec.

**3. Linha do `check`** - Registrar a verificação leve do rastreamento na sequência de partida do F01, logo depois da chave do Gemini, mostrando ligado ou desligado sem rede e sem valor de chave, e ajustar a contagem de verificações do F01 que os testes usam, conforme a §3 (decisão 4) e a §5 da spec.

**4. Exemplo de configuração e isolamento dos testes** - Acrescentar o bloco do Langfuse ao `.env.example` e fazer os testes removerem do ambiente toda variável com o prefixo do Langfuse, no processo e no subprocesso da CLI, conforme a §5 e a Suposição 7 da spec.

### Stage 2: Rastreador

**5. Contrato do rastreador e modo desligado** - Criar o pacote de rastreamento com o contrato do rastreador e do turno, o rastreador sem efeito, o hash da sessão, os metadados do turno e a fábrica que só importa o SDK quando o rastreamento liga, com o exportador substituível para os testes, conforme a §4 e a §5 da spec.

**6. Máscara na saída** - Implementar o gancho que aplica a máscara do logger do F01 a todo atributo de texto dos spans de cada lote e descarta o lote quando a máscara falha, com o aviso que leva só o tipo do erro, conforme a §3 (decisão 9) da spec.

**7. Rastreador ligado** - Implementar o rastreador do Langfuse: o cliente com o provedor de spans próprio e sem os ganchos de saída do SDK, a sessão em hash propagada, o span raiz aberto e fechado sem gravar exceção, o handler do LangChain que troca o texto do erro pelo tipo, o tratamento dos logs de terceiros e o encerramento com espera limitada, conforme a §3 (decisões 7, 8, 10, 12 e 13) e a §6 da spec.

### Stage 3: Integração

**8. Callbacks e LangSmith** - Fazer o modelo de chat, o roteador e a composição do agente receberem os callbacks do rastreador, e desligar o rastreamento do LangSmith na construção do modelo de chat, nos dois modos, conforme a §3 (decisões 6 e 14) e a §5 da spec.

**9. Números do turno** - Acrescentar à resposta do agente o resultado do guardrail, as chamadas ao modelo e a duração do turno, com a duração calculada uma única vez e igual à da linha de log, e ajustar quem constrói essa resposta, conforme a §4 e a §5 da spec.

**10. Trace por turno no `chat`** - Fazer o `chat` construir o rastreador depois de mandar o log ao arquivo, montar o agente com os callbacks dele, abrir o trace em volta de cada resposta do agente e gravar a entrada, a saída e os metadados, e fazer o envio pendente na saída, com espera limitada, antes de devolver o log ao terminal, sem mudar a tela nem o código de saída, conforme o Fluxo e o Error Handling da §5 da spec.

### Stage 4: Documentação

**11. Documentação da funcionalidade** - Registrar no `README.md` como ligar o rastreamento, a dependência e as limitações (os dados de nível 2 no Langfuse e a retenção do plano, a chave pública no escopo dos spans, o hash de um ID de cerca de 50 bits e o escape de JSON), a etapa no `DEVLOG.md`, o item no `CHECKLIST.md` e a situação na ADR-002 §8. Conferir um a um os documentos que a funcionalidade pode deixar velhos e levar ao dono a proposta da §3 da spec (Divergências encontradas) para `arquitetura.md` e `core.md`, pelo rascunho e pelo `render`, nunca à mão, e a do `CLAUDE.md`, que só muda com a permissão dele.
