# Implementation Plan: F13. CLI de Atendimento

**Prerequisites:**
- F05 implementado e integrado na branch da onda (o agente em processo, `start_agent` e os erros de sessão reexportados), com F01 a F11 por trás dele
- Python 3.11 ou superior e `uv`, com o projeto instalado por `uv sync`; GNU make para o alvo `check` (sem make, os comandos `uv run` equivalentes do README)
- Nenhuma dependência nova; variável de ambiente nova só a `CHAT_LOG_FILE`, acrescentada depois da entrega (`DEVLOG.md` §1.54); tudo roda com `LLM_MODE=fake`, sem chave e sem rede
- **Zona vermelha adjacente** (Regras 10 e 15): a CLI retoma só pelo ID que o F05 valida e grava na transcrição só a mensagem mascarada; avisar antes de mexer nisso e provar em teste (spec §1)

### Stage 1: Subcomando e partida

**1. Registro do subcomando** - Acrescentar o subcomando `chat` ao executável existente, com as opções de sessão e de transcrição e a ajuda em pt-BR, conforme a §3 e a §5 da spec.

**2. Partida e sessão** - Implementar a leitura da configuração, a montagem do agente pela partida do F05 com a fábrica substituível, a abertura ou retomada da sessão e os códigos de saída das falhas, conforme o Fluxo e o Error Handling da §5 (Regra 15).

### Stage 2: Conversa

**3. Laço de conversa** - Implementar o prompt, o indicador de digitação substituído pela resposta, a exibição do texto do agente sem reescrita, as linhas vazias ignoradas e a entrada e a saída em UTF-8, conforme a §5 da spec.

**4. Comandos e encerramento** - Implementar `/novo`, `/sair`, `/ajuda` e o comando desconhecido, e o encerramento com a despedida e o código 0 no fim da entrada e no Ctrl+C, no prompt ou durante a espera, conforme a §5 da spec.

### Stage 3: Transcrição e documentação

**5. Transcrição em Markdown** - Implementar a transcrição de `--save` no formato da §6, com a mensagem mascarada do agente, uma seção por sessão e a reescrita atômica do arquivo ao fim de cada turno, e as falhas de gravação da §5 (Regra 10).

**6. Helper de subprocesso** - Permitir que o helper de execução da CLI dos testes envie a entrada padrão, para a partida real e a conferência de UTF-8 em subprocesso.

**7. Documentação da funcionalidade** - Registrar no `README.md` como rodar o chat (comandos, retomada, transcrição, log mais limpo e o fim de entrada no Windows), as decisões e as limitações, a etapa no `DEVLOG.md` e o item no `CHECKLIST.md`. Conferir um a um os documentos que a funcionalidade pode deixar velhos e propor ao dono as atualizações do `CLAUDE.md` e de `.claude/` (sempre pelo rascunho e pelo `render`, nunca à mão).
