# Implementation Plan: F08. Políticas e Informações da Loja

**Prerequisites:**
- F01 e F03 implementados na branch: configuração, relógio da aplicação, contrato de fatos, manual de políticas com os 25 trechos e as tabelas conferidas, índice vetorial e o contêiner de recursos da partida
- Python 3.11 ou superior e `uv`; GNU make para o `make check` (sem make, os comandos `uv run` do README)
- `data/políticas_da_loja.pdf` (manual v2.1), versionado e somente leitura
- Nenhuma dependência nova e nenhuma variável de ambiente nova; tudo roda com `LLM_MODE=fake`, sem chave e sem rede
- Não é zona vermelha, mas os fatos viram valores permitidos do validador do F09 (Regras 1 e 2): o que não pode ser dito não entra em fato nenhum (§1 da spec)

### Stage 1: Tipos e conteúdo do manual

**1. Pacote e tipos** - Criar o pacote de informações da loja com a interface pública, a lista fechada de tópicos, as regiões de frete, os assuntos fora do manual e os resultados imutáveis da resposta, da situação da loja e do frete, conforme a §4 e a §6 da spec.

**2. Fatos por seção do manual** - Implementar a regra que transforma cada seção do manual conferido pelo F03 em fatos: o trecho inteiro por padrão, as cinco seções excluídas, as substituições do pagamento e das campanhas e os acréscimos de contatos e prazos, com os textos, rótulos e origens fixados na §6 da spec.

**3. Regras de frete** - Implementar a região de destino (pelo destino informado e, sem ele, pela regra simples sobre a pergunta), os fatos do frete por região e a cotação da região metropolitana a partir do valor do pedido, de modo que outra cidade nunca receba valor de frete (§3 e §6 da spec).

**4. Tópicos e assuntos fora do manual** - Implementar a correspondência entre tópico e seções e o reconhecimento, na pergunta normalizada, dos três assuntos que o manual não trata, conforme as tabelas da §6 da spec.

### Stage 2: Serviço de informações da loja

**5. Resposta por tópico** - Implementar a resposta para os tópicos conhecidos, sem consultar o índice, com a ordem dos fatos, os indicadores de frete e de promoções ativas e o "sem informação" com a oferta de encaminhar, conforme o fluxo da §5 da spec.

**6. Resposta pela busca** - Implementar a resposta para a pergunta sem tópico ou com o tópico `other`, com os trechos que a busca do F03 devolve, na ordem da busca e sem repetição, aplicando a mesma regra de seção para fatos, propagando os erros tipados da busca e sem registrar a pergunta em log (§3 e §5 da spec).

**7. Montagem a partir da partida do F03** - Expor a montagem do serviço a partir do contêiner de recursos que as verificações de partida do F03 preenchem e do relógio da aplicação, recusando recursos incompletos, conforme a §5 da spec.

### Stage 3: Situação da loja

**8. Regra semanal e próxima abertura** - Implementar a regra semanal de funcionamento, a situação aberta ou fechada no intervalo [abertura, fechamento), a próxima abertura com o texto em português e a ressalva de feriado, e os fatos de data e horário, sem calendário de feriados, conforme a §3 e a §6 da spec. Esta fase é a que sai se o gatilho de corte da ADR-001 §5 disparar.

**9. Situação no serviço** - Expor a consulta da situação da loja no relógio injetado e anexá-la às respostas que trazem o horário de funcionamento, com os fatos logo depois dos fatos do horário (§5 da spec).

### Stage 4: Documentação

**10. Documentação da funcionalidade** - Registrar no `README.md` as decisões, as suposições e as limitações do F08 listadas na §4 da spec, a etapa no `DEVLOG.md` e o item no `CHECKLIST.md`, conferir um a um os documentos da lista da §7 da spec e propor ao dono as atualizações do `CLAUDE.md` e de `.claude/rules/core.md` (subpacote `store_info` e resumo da busca de políticas).
