# Implementation Plan: F10. Encaminhamento para a Equipe

> **Fora do piloto (ADR-001, aprovada em 02-11-2026).** Esta funcionalidade não foi implementada: no piloto, a intenção `human` responde com a mensagem fixa do F05 (WhatsApp `(67) 3321-4500`, retorno em até 24 horas úteis), sem `handoffs.jsonl` e sem protocolo. Este documento fica como registro do próximo passo (PRD §7).

**Prerequisites:**
- F01 entregue na `main`: configuração com `history_dir`, relógio da aplicação, contrato de fatos e máscara de telefone do logger
- Python 3.11 ou superior e `uv`; GNU make para `make check` (sem make, os comandos `uv run` equivalentes do README)
- Biblioteca `filelock`, acrescentada pelo `uv`, com piso igual ao major.minor resolvido no `uv.lock`
- Git, para conferir o que fica fora do versionamento
- Nenhuma chave do Gemini nem rede: o F10 não chama o modelo
- Zona vermelha (registro de encaminhamentos, Regra 16): a entrega é marcada como tal e passa por revisão humana

### Stage 1: Tipos e higienização

**1. Dependência de trava de arquivo** - Acrescentar a biblioteca de trava de arquivo às dependências de execução, com piso de versão, e regenerar o arquivo de lock. Seguir a §3 e a §4 da spec.

**2. Tipos do encaminhamento** - Criar o subpacote do encaminhamento com os motivos, a solicitação validada, o resultado, o esquema da linha do arquivo, os limites nomeados e os textos fixos, conforme a §5 e a §6 da spec.

**3. Higienização do resumo e do contato** - Implementar a limpeza do resumo (dados sensíveis, telefone e e-mail mascarados, protocolos preservados, corte em 300 caracteres) e a validação e normalização do contato, na ordem e com as regras da §6 da spec.

### Stage 2: Arquivo e regras do encaminhamento

**4. Arquivo de encaminhamentos** - Implementar o armazenamento no diretório do histórico, com trava de arquivo e espera máxima, leitura e validação das linhas, renomeação do arquivo corrompido e gravação atômica com a troca substituível, conforme a §5 e a §6 da spec.

**5. Serviço de encaminhamento** - Implementar a regra de confirmação por motivo, a deduplicação com anexo de contato, a sequência do protocolo no dia, os fatos de retorno, o resultado de falha com o canal alternativo, os logs sem dado pessoal e a fábrica a partir da configuração, seguindo a §3, a §5 e a §6 da spec.

### Stage 3: Documentação

**6. Documentação do encaminhamento** - Registrar no `README.md` as decisões, as suposições e as limitações do encaminhamento (fila simulada, trava e escrita atômica, contato, prazo de 24 horas úteis para todos os motivos, arquivo aberto por outro programa no Windows impedindo a troca) e deixar as propostas da §3 da spec ("Achados e propostas") registradas como pendências do dono, com gatilho.
