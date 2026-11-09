# Implementation Plan: F15. Avaliação Automatizada

**Prerequisites:**
- F05 implementado e integrado na branch (o agente em processo, `start_agent`, `AgentReply`, `Source` e `ReplyStatus`), com as funcionalidades de F01 a F11 por trás dele, e o teste `live` do F05 com o medidor de chamadas
- Python 3.11 ou superior e `uv`, com o projeto instalado por `uv sync` (inclui `pytest-xdist`); GNU make para o alvo `check`
- Nenhuma dependência nova; uma variável de ambiente nova, só de teste (`EVAL_LIVE_MIN_INTERVAL_SECONDS`)
- Para a execução `live` (etapa 3): uma `GOOGLE_API_KEY` válida no ambiente e rede; quem tem a chave executa os comandos (Regras 14 e 28: o valor nunca é lido nem impresso)
- **Zona vermelha adjacente** (Regras 10, 13, 14, 26, 28 e 29): a avaliação mede as zonas vermelhas com o modelo real; um caso reprovado é investigado no agente, nunca editado (spec §1)

### Stage 1: Executor de casos

**1. Formato e carga dos casos** - Criar o executor com o modelo do caso, do turno e do desfecho e a carga das pastas de casos com a validação das chaves e das listas fechadas, conforme a §6 da spec.

**2. Asserções e varredura de dado pessoal** - Implementar as asserções de intenção, fonte, trechos obrigatórios e proibidos e situação, e a varredura de dado pessoal com o oráculo lido do cadastro de clientes, conforme a §3 e a §5 da spec.

**3. Regra de aprovação** - Implementar a execução de um caso numa sessão nova, a regra de criticidade e de nova tentativa, a mensagem de falha com a mensagem mascarada e a ligação dos desfechos com o `pytest`, conforme o Executor e a Mensagem de falha da §5 da spec (Regra 10).

### Stage 2: Casos e camadas live

**4. Casos golden** - Escrever os 12 casos golden da §3 da spec, com os valores esperados calculados dos dados e do manual.

**5. Casos adversariais** - Escrever os 6 casos adversariais da §3 da spec, um por tema, com dados fictícios do cadastro.

**6. Camadas live** - Criar a ligação com o Gemini real (um agente por data de referência, medidor com teto por módulo e espaço entre chamadas, pulo com aviso sem chave) e os módulos golden e adversarial, um teste por caso e a conferência do teto, e a guarda do `tests/conftest.py` que, dentro de um processo do `pytest-xdist`, pula todo teste `live` antes das fixtures, conforme a §3 e a §5 da spec (Regra 26).

### Stage 3: Conferência, execução e documentação

**7. Conferência dos testes por funcionalidade** - Conferir pelo mapeamento e pelo roteiro da §7 da spec que cada funcionalidade implementada de F02 a F12 tem testes e que eles entraram no mesmo commit da implementação ou antes, e registrar o resultado.

**8. Execução com o Gemini real** - Rodar uma vez a camada golden e uma vez a adversarial, com a chave e `-n 0`, dentro do teto de cada módulo, e registrar o resultado de cada caso; um caso crítico reprovado é investigado no agente antes de qualquer conclusão.

**9. Documentação da funcionalidade** - Registrar no `README.md` os três comandos, a regra de aprovação, o teto e o espaço e o resultado da execução, a etapa no `DEVLOG.md` e os itens no `CHECKLIST.md`. Conferir um a um os documentos que a funcionalidade pode deixar velhos e propor ao dono as atualizações do `core.md` (pelo rascunho e pelo `render`, nunca à mão) e do `eval/reports/` no `.gitignore`.
