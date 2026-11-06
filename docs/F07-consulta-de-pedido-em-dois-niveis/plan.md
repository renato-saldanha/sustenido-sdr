# Implementation Plan: F07. Consulta de Pedido em Dois Níveis

**Prerequisites:**
- F01, F02 e F11 implementados e integrados na branch da onda: contrato de fatos e relógio da aplicação (F01); armazém de dados com o pedido, o dono do pedido e a conferência de telefone (F02); estado da sessão e contador de tentativas por pedido (F11)
- Python 3.11 ou superior e `uv`, com o projeto instalado por `uv sync`; GNU make para o alvo `check` (sem make, os comandos `uv run` equivalentes do README)
- Nenhuma dependência nova e nenhuma variável de ambiente nova; tudo roda com `LLM_MODE=fake`, sem chave e sem rede
- **Zona vermelha** (Regras 8, 9, 10 e 11), a funcionalidade inteira: avisar antes de mexer, fazer a menor mudança possível, provar o comportamento de segurança, marcar a entrega como "zona vermelha" com o que foi provado e deixar a aprovação para a revisão humana; quem implementa não aprova a própria mudança (spec §1)

### Stage 1: Resultado e fatos por nível

**1. Pacote de pedidos e tipos do resultado** - Criar o pacote de consulta de pedido com a interface pública, os desfechos, o escopo do bloqueio e o resultado imutável com os fatos e os indicadores tipados, sem nenhum campo de telefone ou de dono, conforme a §5 e a §6 da spec.

**2. Fatos do nível 1** - Montar os fatos de status e de previsão de entrega de um pedido, sem nenhum outro campo do pedido nem referência ao cliente, pela tabela "Fatos por nível" da §6 (Regra 8).

**3. Fatos do nível 2** - Montar, sobre os fatos do nível 1, os fatos de itens, total sem recálculo, forma de pagamento, rastreio com o lembrete do manual só para pedidos enviados ou entregues, observação do pedido e primeiro nome do dono, sem sobrenome, e-mail, telefone nem cidade, pela tabela da §6 (Regras 7 e 8).

### Stage 2: Consulta e verificação

**4. Identificação do pedido do turno** - Implementar a leitura do estado, a resolução do pedido do turno (número recebido ou pedido em consulta válido), o pedido de número quando não há nenhum e o "não encontrado", sem conferir nem guardar o telefone nesses casos e sem busca por nome, telefone ou e-mail, conforme os passos 1 a 4 do fluxo da §5 (Regra 11).

**5. Verificação por telefone** - Implementar o nível 2 para a sessão já verificada como o dono, a conferência do telefone contra o dono do pedido com a gravação da verificação antes de liberar o nível 2 e o pedido em consulta do fluxo em dois turnos, conforme os passos 8 a 10 do fluxo da §5 (Regras 8 e 10).

**6. Validades** - Aplicar pelo relógio da aplicação a validade da verificação e a do pedido em consulta, com o indicador de verificação expirada e a fronteira definida na §3 da spec.

### Stage 3: Bloqueio e falha fechada

**7. Tentativas erradas e bloqueios** - Implementar a contagem de telefones errados na sessão e no pedido, as tentativas restantes e os bloqueios da sessão e do pedido, com o alcance e a janela decididos na §3 e os passos 5, 7 e 11 do fluxo da §5 (Regra 9).

**8. Leitura única do contador e falha fechada** - Garantir uma única leitura do contador do pedido por turno, valendo o indicador de ilegível dessa leitura, e o desfecho de detalhes indisponíveis para contador ilegível e para falha de leitura ou de gravação, conforme o passo 6 e a tabela de Error Handling da §5 (Regra 9).

**9. Telefone só em memória** - Garantir que o telefone recebido não chega ao resultado, ao estado, ao contador, ao log nem a mensagens de erro, e que o log das falhas traz só o tipo do erro, o desfecho e o número do pedido, conforme a §3 e a §5 da spec (Regras 10 e 14).

### Stage 4: Documentação

**10. Documentação da funcionalidade** - Registrar no `README.md` as decisões, as suposições e as limitações da consulta de pedido (telefone como segredo fraco, contadores que não são zerados, alcance dos bloqueios, limitações herdadas do F11), a etapa no `DEVLOG.md` e o item no `CHECKLIST.md`. Conferir um a um os documentos que a funcionalidade pode deixar velhos, inclusive as linhas do `DEVLOG.md` sobre a identificação do pedido apontadas nas divergências da §3, e propor ao dono as atualizações do `CLAUDE.md` e de `.claude/` (sempre pelo rascunho e pelo `render`, nunca à mão).
