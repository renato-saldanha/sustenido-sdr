# Implementation Plan: F11. Histórico e Estado de Sessão

**Prerequisites:**
- F01 implementado e na `main` (configuração com `HISTORY_DIR`, relógio da aplicação e logger com máscara)
- Python 3.11 ou superior e `uv` instalados; GNU make para o alvo `check` (sem make, os comandos `uv run` equivalentes do README)
- Git, para conferir o que o `.gitignore` cobre
- Nenhuma dependência nova (`langchain-core` já declarado) e nenhuma variável de ambiente nova; `.history/` já está no `.gitignore`
- Zona vermelha (Regras 9, 10 e 15): avisar antes de mexer, menor mudança possível e entrega marcada, conforme a §1 da spec

### Stage 1: Identificadores e arquivos

**1. Pacote de sessão e erros** - Criar o pacote de sessão com a interface pública e os erros tipados (ID malformado, sessão não encontrada, sessão ocupada e falha de gravação), cada um com o código estável e a regra de nunca repetir o ID recebido, conforme a §4 e a §5 da spec.

**2. IDs de sessão** - Implementar a emissão de IDs aleatórios no tamanho e no alfabeto fixados na §3 da spec e a validação em duas etapas (formato do PRD, depois forma de emissão), sem nenhum acesso a disco.

**3. Camada de arquivos JSON** - Implementar o escritor atômico substituível pelo construtor, a leitura que distingue arquivo ausente, legível e ilegível, a quarentena com o sufixo `.broken-<timestamp>` e as travas curtas de E/S por arquivo, conforme a §3 e a §6 da spec.

### Stage 2: Histórico e estado

**4. Modelos persistidos** - Implementar os modelos de mensagem, de estado da sessão e de tentativas por pedido, com as invariantes, o estado padrão, o registro de produto citado e o formato dos três arquivos da §6 da spec.

**5. Armazenamento de sessões** - Implementar a criação de sessão, a validação de sessão emitida sem criar arquivo, a janela de contexto, as últimas mensagens para retomada e a gravação do turno com o teto do arquivo e a máscara do telefone do cliente, conforme a §5 da spec.

**6. Estado da sessão** - Implementar a leitura e a gravação do estado em arquivo próprio, sempre a partir do disco, de modo que só o `customer_id` do cliente verificado seja guardado.

**7. Recuperação e falha de gravação** - Implementar a quarentena e o recomeço para cada arquivo ilegível e o tratamento da falha de gravação, de modo que o arquivo anterior fique intacto e nada fique verificado só em memória, conforme a tabela de Error Handling da §5 da spec.

**8. Histórico compatível com o LangChain** - Implementar a classe de histórico ligada a uma sessão sobre o armazenamento, com a janela de contexto, o acréscimo de mensagens humanas e de IA e a limpeza das mensagens.

### Stage 3: Contador por pedido e concorrência

**9. Contador de tentativas por pedido** - Implementar o contador compartilhado entre sessões, com leitura, registro de tentativa errada, zeragem e o indicador de contador ilegível, protegido contra gravações simultâneas.

**10. Travas por sessão** - Implementar o registro de travas de turno, com as formas síncrona e assíncrona sobre a mesma trava, a espera limitada e o indicador de sessão ocupada.

**11. Montagem a partir da configuração** - Expor a montagem do armazenamento de sessões e do contador por pedido a partir da configuração e do relógio do F01, usando o diretório do histórico configurado.

### Stage 4: Documentação

**12. Documentação da funcionalidade** - Registrar no `README.md` as decisões, as suposições e as limitações do histórico (alfabeto do ID, processo único, histórico sem expiração com respostas do nível 2), a etapa no `DEVLOG.md` e o item no `CHECKLIST.md`, e propor ao dono as atualizações do `CLAUDE.md` e das regras de `.claude/` que a funcionalidade deixar desatualizadas.
