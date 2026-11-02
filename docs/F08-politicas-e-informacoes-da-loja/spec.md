# Spec: F08. Políticas e Informações da Loja

**Complexity:** medium

## 1. Technical Overview

**What:** o tratador da intenção `policy`. Recebe a pergunta do cliente (já com o telefone mascarado pelo F04) e, opcionalmente, o tópico de política, o destino e o valor do pedido, e devolve os fatos de política no contrato de fatos do F01 mais indicadores tipados: "sem informação", oferta de encaminhar para a equipe, situação da loja, região e taxa do frete e remissão às promoções ativas. Para os tópicos conhecidos (horário, contato, pagamento, trocas e devoluções, frete, garantia, campanhas e privacidade), os fatos saem de seções fixas do manual conferido pelo F03 na partida; sem tópico, ou com o tópico `other`, saem dos trechos que a busca vetorial do F03 recupera para a pergunta. Cada seção do manual vira fatos por uma regra fechada: o trecho inteiro como fato `policy`, com algumas seções substituídas por regras compostas a partir do manual conferido (pagamento, campanhas e frete), fatos tipados para os valores que a redação pode citar (prazos, contatos, preços, datas e horários) e cinco seções que nunca viram fato. O F08 também calcula a situação da loja pelo relógio da aplicação (aberta ou fechada agora, até quando e a próxima abertura) e reconhece por regra os assuntos que o manual não trata.

**Why:** a Morgana só responde com o bloco de fatos (Regra 1), e o validador do F09 aprova um valor da resposta só se ele aparece na forma canônica de algum fato, inclusive no texto integral dos fatos `policy` (Regra 2). Por isso o que não pode ser dito não pode estar em fato nenhum: percentuais de campanha (Regra 6), "documento interno", "lojas parceiras" (Regra 12), a "parcela mínima de R$ 100,00" como regra geral do cartão (o PRD decidiu pelas faixas, Regra 4) e a taxa de R$ 35,00 numa pergunta sobre outra cidade. A seleção por tópico, sem busca, deixa horário, contatos, pagamento, devoluções, frete, garantia e campanhas determinísticos e testáveis sem o Gemini, porque o dublê de embeddings do modo `fake` não tem semântica (PRD §6 F03: "Contatos e horário não dependem da busca").

**Zona vermelha.** O F08 não está na tabela de `.claude/rules/zonas-vermelhas.md`, mas os fatos dele viram valores permitidos do validador do F09 (Regras 1 e 2), a zona "Validador anti-alucinação, texto seguro e bloco de fatos". Qualquer mudança no conteúdo dos fatos (seções excluídas, substituições, fatos tipados, textos compostos) merece a mesma cautela: a menor mudança possível, a varredura de expressões proibidas verde e revisão humana do texto novo. A taxa de entrega é dinheiro e segue a Regra 4 (`Decimal`, `ROUND_HALF_UP`).

**Scope:**

**Included:**
- Pacote `src/sustenido_sdr/store_info/` com os tipos, o conteúdo por seção e por tópico, as regras de frete, a situação da loja e o serviço.
- Lista fechada de tópicos do F08 (`StoreInfoTopic`), com os mesmos 9 valores do tópico de política do F04.
- Seleção determinística de seções por tópico e busca vetorial do F03 para a pergunta sem tópico ou com `other`.
- Regra de seção para fatos: trecho inteiro, substituições (§3, §6.1 e o §5.1 para outra cidade), acréscimos (§1.2, §4.1, §4.2, §5.1, §5.2, §8.1) e exclusões (§1, §7.1, §7.2, §7.3, §10).
- Fatos tipados: contatos (`contact`), prazos (`deadline`), taxa e valor do pedido no frete (`price`), data e horário da situação da loja (`date`, `time`).
- Frete: região de destino (região metropolitana de Campo Grande, outra cidade ou desconhecida) por parâmetro ou por regra simples na pergunta, taxa da região metropolitana para um valor de pedido e nunca valor de frete para outra cidade.
- Assuntos que o manual não trata, por lista fechada: "sem informação" com oferta de encaminhar.
- Situação da loja: regra semanal conferida em teste contra o manual, intervalo [abertura, fechamento), próxima abertura com ressalva de feriado, sem calendário de feriados.
- Montagem do serviço a partir dos recursos que as verificações de partida do F03 preenchem.
- Registro no `README.md` (decisões, suposições e limitações), no `DEVLOG.md` e no `CHECKLIST.md`.

**Excluded (owned by other features):**
- Redação da resposta, persona, a linha de loja fechada no fim da resposta e o texto "se não for feriado" (F05); o F08 só sinaliza.
- Mensagem fixa de encaminhamento com o WhatsApp e as "24 horas úteis" e a mensagem de instabilidade (F05).
- Lista das promoções ativas, preço, PIX e parcelamento de um produto (F06); o F08 só remete às promoções ativas.
- Estimativa de devolução de um pedido verificado (F07, Full Scope).
- Validador de valores, texto seguro e filtro de privacidade (F09).
- Timeout de 15 s, novas tentativas e prazo de 45 s das chamadas ao Gemini durante a conversa (F05); o F08 propaga o erro tipado da busca.
- Extração do tópico de política a partir da mensagem (F04).
- Calendário de feriados e cotação de frete por CEP, peso e dimensões (PRD §7).

**Input contracts (Consumes):**
- F01: contrato de fatos (`Fact`, `FactKind`) e relógio da aplicação (`Clock`, `FixedClock` nos testes).
- F03: `PolicyManual` (25 trechos, `chunk(section)`, `company`, `payment_methods`, `business_hours`, `shipping_options`, conferidos contra o PDF na partida), `PolicyIndex.search(query)` com `PolicyPassage` e o contêiner `PolicyResources`.
- Do chamador (F05), a cada pergunta de política: a mensagem mascarada, o tópico convertido de `Entities.policy_topic` pelo valor e, quando conhecidos, o destino e o valor final do pedido.

**Output contracts (Provides):**
- Para F05: `StoreInfo.answer(...)` devolve os fatos de política (trechos e regras com a seção de origem) e os indicadores; `StoreInfo.status()` devolve a situação da loja (aberta ou fechada, até quando, próxima abertura, ressalva de feriado) com os fatos de data e horário, para a linha de loja fechada de cada resposta.

### PRD Traceability

| PRD block (F08) | Where it lands |
|---|---|
| Consumes | §1 Input contracts, §5 Interfaces (`build_store_info`) |
| Provides | §1 Output contracts, §5 Interfaces, §6 Data Model |
| Capabilities | §3 Decisions, §6 Data Model (seções, tópicos, frete, assuntos fora do manual, situação da loja) |
| Experience | §3 (frete para outra cidade, endereço com o horário), §6 (tópicos) |
| Error Handling (o PRD não traz o bloco para o F08) | §5 Error Handling, derivado das Capabilities e do contrato do F03 |

## 2. Architecture Impact

Pacote novo `src/sustenido_sdr/store_info/`, consumido pelo F05. Depende só do F01 e do F03 (camada "Tratadores" de `.claude/rules/arquitetura.md`, fecho de dependências do PRD §8); não importa `router` nem `data`.

- Novos: `src/sustenido_sdr/store_info/__init__.py`, `models.py`, `content.py`, `shipping.py`, `status.py`, `service.py`
- Testes novos: `tests/unit/store_info/` (ver §7)
- Modificados pela documentação: `README.md`, `DEVLOG.md`, `CHECKLIST.md`
- Sem mudança em módulos do F01 e do F03, no `pyproject.toml`, no `uv.lock` e no `.env.example`

```mermaid
graph TD
    F05["F05 orquestração (consumidor)"] -->|"pergunta, tópico, destino, valor"| ANS["store_info.service.StoreInfo.answer"]
    F05 -->|"a cada mensagem"| STA["store_info.service.StoreInfo.status"]
    ANS --> SUB["store_info.content (assuntos fora do manual)"]
    ANS -->|"tópico conhecido"| TOP["store_info.content (tópico para seções)"]
    ANS -->|"sem tópico ou other"| IDX["policies.PolicyIndex.search (F03)"]
    TOP --> SEC["store_info.content (seção para fatos)"]
    IDX --> SEC
    SEC --> MAN["policies.PolicyManual (F03, conferido na partida)"]
    SEC --> SHP["store_info.shipping (região e taxa)"]
    SEC --> STS["store_info.status (regra semanal)"]
    STA --> STS
    CLK["clock.Clock (F01)"] --> STS
    SEC --> FCT["facts.Fact (F01)"]
    RES["policies.PolicyResources (partida do F03)"] --> BLD["store_info.service.build_store_info"]
    BLD --> ANS
```

Direção das dependências: `store_info` importa `sustenido_sdr.clock`, `sustenido_sdr.facts` e `sustenido_sdr.policies`, mais a biblioteca padrão (`dataclasses`, `decimal`, `datetime`, `enum`, `re`, `unicodedata`, `typing`, `logging`). Nenhum módulo do F01 ou do F03 importa `store_info`.

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Fonte dos fatos | Tópico conhecido: seções fixas do manual do F03 (tabela da §6), sem busca. Sem tópico ou com `other`: busca do F03 com a pergunta (até 4 trechos, limiar do índice) | Busca para toda pergunta, somada às seções do tópico | O dublê de embeddings do modo `fake` não tem semântica, e o PRD §6 F03 já tira contatos e horário da busca; a seleção por tópico deixa os critérios testáveis sem o Gemini e economiza uma chamada de embeddings por mensagem. Preço: um tópico errado do roteador traz as seções erradas (o F05 pode reconsultar com `other`); os trechos usados continuam sendo os do F03 |
| Forma dos fatos | Um fato `policy` por trecho (rótulo = título da seção) ou por regra composta a partir do manual conferido; fatos tipados para os valores citáveis: `contact`, `deadline`, `price`, `date`, `time` | Só o texto dos trechos; só fatos tipados | O texto cru dá contexto à redação, e os fatos tipados dão a forma canônica limpa ao validador (o manual escreve "7 (sete) dias", e a redação escreve "7 dias corridos"). Nenhum `FactKind` novo |
| Seções que não viram fato | §1 (o catálogo "abrange mais de 300 instrumentos", inclusive sopros e cordas orquestrais), §7.1 (diretrizes da equipe, com "Sugerir lojas parceiras quando possível"), §7.2 (fluxo interno), §7.3 (procedimentos internos, com "registrar a reclamação") e §10 ("Este manual é um documento interno") | Repassar e confiar na instrução da redação | O validador só confere valores: uma frase errada que está num fato passa. Cada exclusão tem fonte: PRD §2 (catálogo de 65 produtos e 3 categorias vazias), PRD §6 F09 (nenhuma loja parceira), PRD §6 F05 (nada é registrado) e PRD §9 F08 ("documento interno"). Preço: perguntas sobre a história da loja ficam com o §1.1 e o §1.2 (fundação em 2008) |
| Pagamento | O §3 vira 4 fatos, um por linha conferida da tabela (`forma: condições; observações.`); no cartão de crédito, a observação "Parcela mínima de R$ 100,00" é trocada por "parcela mínima por faixa, conforme as regras de parcelamento". O §3.1 vai inteiro | Repassar o §3 cru | O PRD (§2 e §6 F06) decidiu pelo parcelamento escalonado (Regra 4), e o texto cru deixaria "R$ 100,00" como mínimo geral citável. O valor R$ 100,00 continua permitido, na faixa de 7x a 12x do §3.1 |
| Campanhas | O §6.1 vira um fato: "A Empório da Música faz promoções periódicas ao longo do ano. Valem só as promoções ativas no momento.", sem percentuais, nomes, meses nem a data da Semana do Músico; indicador de remissão às promoções ativas | Tirar só os percentuais do texto | Regra 6 e acordo A5: um percentual ou um mês de campanha num fato vira promessa citável. Nome e mês ("Black Friday em novembro") também soam como promessa de campanha futura (PRD §6 F09) |
| Frete: destino | Parâmetro `destination` (texto); sem ele, uma regra simples na pergunta: preposição ("para", "pra", "pro", "em", "até") seguida de "Campo Grande" é a região metropolitana; seguida de outro nome com inicial maiúscula é outra cidade; nenhum dos dois, ou os dois, é desconhecida | Exigir o destino do F05; lista de municípios | O F04 não extrai destino nem valor do pedido (só `max_price`), e a Experience do PRD responde "Tem frete grátis para Dourados?". A regra falha para o lado seguro: outra cidade nunca recebe valor; desconhecida recebe as regras das duas regiões, com a taxa escrita como da região metropolitana |
| Frete: valor e cotação | Valor do pedido só por parâmetro (`order_total`, `Decimal`, centavos com `ROUND_HALF_UP`); com região metropolitana e valor, acima de R$ 500,00 é grátis e até R$ 500,00, inclusive, paga R$ 35,00; outra cidade e desconhecida nunca têm cotação | Ler o valor na mensagem | A base do frete é o valor final já com promoção, que o F05 conhece pelos fatos do F06; ler reais na mensagem duplicaria o extrator do F09. Preço: um valor só dito pelo cliente precisa ser passado pelo F05 |
| Assuntos fora do manual | Lista fechada com os 3 exemplos do PRD (retirada na loja, entrega aos domingos, voltagem), reconhecidos por termos na pergunta normalizada; reconhecido, a resposta não tem fatos e indica "sem informação" e a oferta de encaminhar | Confiar só na busca vazia | Com o Gemini, "retirada na loja" pode passar do limiar contra o §5.1 ou o §1.2; com o dublê `fake`, a busca é aleatória. A lista cobre o critério do PRD; o resto cai na busca vazia |
| Situação da loja | Regra semanal em constantes (segunda a sexta 09:00 às 18:00, sábado 09:00 às 13:00, domingo fechado), conferida em teste contra o §2 e as linhas de horário do F03; intervalo [abertura, fechamento); próxima abertura no formato `segunda-feira, 09/11/2026, às 09:00`; ressalva de feriado quando há próxima abertura | Ler a regra das linhas do manual na partida | É o que o PRD pede ("conferida contra o texto do manual em teste"); as linhas já são conferidas pelo F03 na partida. Sem calendário de feriados (PRD §7): num feriado em dia útil, a situação diz "aberta" (limitação documentada) |
| Erros da busca | Os erros tipados do F03 (`EmbeddingError` e subclasses) passam sem mudança | Embrulhar num erro do F08; devolver "sem informação" | O F05 já aplica timeout, novas tentativas e a mensagem de instabilidade às chamadas ao Gemini; "sem informação" esconderia uma falha (`dados.md`: zero, ausência e erro são coisas distintas) |
| Interface | Síncrona; resultados em dataclasses imutáveis, como o F03; o índice entra por um protocolo com a operação `search` do F03 | Pydantic; índice concreto | O F05 chama com `asyncio.to_thread` no código `async`. O protocolo deixa os testes trocarem o índice por um dublê sem tocar no módulo sob teste |

### Convenções fixadas para o F08

| Item | Valor |
|---|---|
| Pacote | `src/sustenido_sdr/store_info/` (import `sustenido_sdr.store_info`) |
| Pontos de entrada | `build_store_info(resources, clock)`, `StoreInfo.answer(question, topic=None, *, order_total=None, destination=None)` e `StoreInfo.status()` |
| Origem dos fatos | `manual §<seção>` (por exemplo, `manual §4.1`) |
| Rótulos | Em pt-BR, porque a redação os lê (como o exemplo "preço no PIX" da spec do F01) |
| Testes | `tests/unit/store_info/`, espelhando o pacote; sem arquivo de fixture novo |
| Variáveis de ambiente e dependências novas | Nenhuma |

### Suposições e decisões (aceite automático do modo batch)

Cada item é uma decisão que o PRD não respondeu, com a linha da política de aceite automático (ou o acordo do orquestrador da onda 3) que a produziu, para o dono revisar e corrigir. Os acordos (A1 a A10) são as combinações que o orquestrador fixou em 02-11-2026 para as quatro specs geradas em paralelo (F06, F07, F08 e F09) ficarem coerentes; cada item abaixo diz o conteúdo do acordo que cita.

- **Escopo completo.** O F08 não tem blocos Core e Full no PRD; a spec cobre a funcionalidade inteira, inclusive a situação da loja. (política: Scope)
- **Pacote e testes:** `src/sustenido_sdr/store_info/` e `tests/unit/store_info/`, no padrão de `tests/unit/data/` e `tests/unit/session/`; nenhuma spec da onda 3 cria arquivo no pacote de outra. (acordo A1; política: Multiple conflicting patterns)
- **Tópico próprio:** `StoreInfoTopic`, com os valores `hours`, `contact`, `payment`, `returns`, `shipping`, `warranty`, `campaigns`, `privacy` e `other`; o F05 converte `Entities.policy_topic` pelo valor; o F08 não importa `router`, nem nos testes. (acordo A2; política: Technical decisions with a clear recommendation)
- **Seleção por tópico e busca só sem tópico ou com `other`** (§3). (política: Technical decisions with a clear recommendation)
- **Ressalva ao acordo A3:** o acordo reserva o tipo `policy` aos trechos do manual; esta spec usa `policy` também para as regras compostas a partir do manual (pagamento, ressalva de compras online, frete e campanhas), porque são texto de política sem valor único e nenhum outro tipo serve. Nenhum `FactKind` novo. (política: Technical decisions with a clear recommendation)
- **Prazos tipados na forma numérica** (`7 dias corridos`, `30 dias corridos`, `90 dias`, `1 a 3 dias úteis`), conferidos em teste contra o texto do manual, que escreve "7 (sete) dias", "30 (trinta) dias" e "90 (noventa) dias". (política: Partial PRD specifications)
- **Seções excluídas:** §1, §7.1, §7.2, §7.3 e §10 (§3). A exclusão do §1 é acréscimo, com fonte no PRD §2; o dono pode revertê-la. (política: Technical decisions with a clear recommendation)
- **Pagamento** como na §3: o fato do crédito remete às faixas do §3.1, sem a "Parcela mínima de R$ 100,00" da tabela. (política: Technical decisions with a clear recommendation)
- **Campanhas** como na §3, com o indicador `see_active_promotions` sempre que o §6.1 ou o §6.2 entram na resposta. (acordo A5; política: Technical decisions with a clear recommendation)
- **Compra presencial:** o §4.1 ganha o fato "O direito de arrependimento vale para compras online. Em compra feita na loja física, essa regra não se aplica, e a equipe avalia o caso."; o F08 não detecta compra presencial na mensagem, e a redação (F05) oferece encaminhar a partir desse fato. (política: Partial PRD specifications)
- **Endereço com o horário:** o tópico `contact` traz o §1.2, os contatos tipados e o §2, porque a Experience responde "Qual o endereço da loja?" com o endereço e o horário de funcionamento. (política: Partial PRD specifications)
- **Destino do frete** pela regra da §3, porque o F04 não extrai destino. Nome em minúsculas ("pra dourados") não é reconhecido e cai em região desconhecida; "Centro" e outros nomes com maiúscula depois das preposições contam como outra cidade (lado seguro). (política: Partial PRD specifications)
- **Região metropolitana = a cidade de Campo Grande** no piloto: o manual não lista os municípios; os demais são tratados como outra cidade, sem cotação, e a equipe confirma. (política: Partial PRD specifications)
- **Valor do pedido só por parâmetro.** Proposta (responsável: dono, ao especificar o F05): o F05 passa o valor final do pedido quando o conhece (preço do F06, já com promoção, ou o valor que o cliente escreveu). (política: Technical decisions with a clear recommendation)
- **Regras do frete do PRD:** exatamente R$ 500,00 paga a taxa; a base é o valor final com promoção; outra cidade não recebe a taxa de R$ 35,00 nem fato do tipo `price`; os baixos elétricos seguem o frete padrão e o frete especial vale para baterias acústicas, pianos digitais e contrabaixos. (PRD §6 F08; política: Partial PRD specifications)
- **Assuntos fora do manual** pela lista fechada da §6; a resposta não traz fatos. (política: Partial PRD specifications)
- **"Sem informação"** também quando a busca não devolve trecho ou só devolve seções excluídas; a oferta de encaminhar acompanha sempre o "sem informação" e não aparece em outro caso. O texto da oferta é do F05. (acordo A6; política: Technical decisions with a clear recommendation)
- **Situação da loja** como na §3 e na §6: próxima abertura sem "hoje" nem "amanhã"; a ressalva de feriado acompanha a próxima abertura (loja fechada), como o PRD pede; nenhum fato diz "é feriado". (política: Partial PRD specifications)
- **Situação nas respostas:** toda resposta que traz o §2 traz também a situação da loja e os fatos dela; o F05 também chama `status()` a cada mensagem para a linha de loja fechada. (política: Technical decisions with a clear recommendation)
- **Fase própria e cortável** para a situação da loja, a última antes da documentação (gatilho da ADR-001 §5). Se o gatilho disparar, o resto do F08 fica como está, e os itens `SVC-STATUS-*` do contrato saem por decisão do dono (regeneração do contrato). (acordo A10)
- **Erros da busca propagados** (§3). (política: Technical decisions with a clear recommendation)
- **Log:** só em DEBUG, com tópico, seções, região e indicadores; nunca a pergunta, o destino nem o valor do pedido (Regras 10 e 14). (política: Technical decisions with a clear recommendation)
- **Testes:** sem subprocesso e sem espera real; o manual é montado uma vez por sessão a partir das páginas extraídas pelo F03 (fixture `policy_pages` do `tests/conftest.py`) e o índice com o dublê por palavras-chave uma vez por módulo, porque a suíte sem LLM já leva de 61 a 62 s (DEVLOG, etapa 1.28, pendência b). (acordo A9)
- **Superfície do contrato:** só `## Service`; o consumidor externo é o F05 (PRD §6 F08, "Provides"; §8). (política: Contract surface set ambiguous)
- **Quality gate** detectado e incluído sem pergunta: `make check`. (política: Quality gates clarification, detected gates)

### Divergências registradas

- **Manual × PRD:** a tabela do §3 diz "Parcela mínima de R$ 100,00" no crédito, e o §3.1 tem faixas (R$ 50,00, R$ 80,00, R$ 100,00); vale o PRD (faixas). O §5.1 diz "acima de R$ 500,00" e "abaixo de R$ 500,00" e não trata o valor exato; vale o PRD (R$ 500,00 paga a taxa). O §7.1 manda "Sugerir lojas parceiras", e o PRD diz que não há nenhuma. O §7.3 manda "registrar a reclamação", e o PRD diz que nada é registrado. O §1 fala em "mais de 300 instrumentos", inclusive sopros e cordas orquestrais, e o catálogo tem 65 produtos, com as categorias 6, 7 e 8 vazias. O §5.2 cita "contrabaixos", e o PRD decide que os baixos elétricos do catálogo seguem o frete padrão.
- **PRD × esta spec:** o PRD §6 F08 diz que o F08 "usa os trechos recuperados em F03 e, para contatos e horário, fatos estruturados"; esta spec estende a seleção determinística a todos os tópicos conhecidos (§3). Os trechos usados continuam sendo os do F03 (o manual conferido ou a busca), o que mantém o critério de integração "Os trechos recuperados em F03 são os usados por F08".
- **Regra × spec:** o `.claude/rules/core.md` resume o fluxo como "políticas por busca vetorial em RAM (F03, F08)"; com esta spec, a busca vale para a pergunta sem tópico ou com `other`. O mesmo arquivo lista os subpacotes sem `store_info`. Proposta (responsável: dono): atualizar pelo rascunho e o `render` depois da implementação.

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/store_info/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/store_info/__init__.py` | New | Interface pública | Reexporta `StoreInfo`, `build_store_info`, `PolicySearch`, `StoreInfoTopic`, `ShippingRegion`, `UnknownSubject`, `StoreInfoAnswer`, `StoreStatus` e `ShippingInfo` |
| `src/sustenido_sdr/store_info/models.py` | New | Tipos | Enumerações e dataclasses imutáveis da §6 |
| `src/sustenido_sdr/store_info/content.py` | New | Conteúdo do manual | Tópico para seções; seção para fatos (trecho, substituições, acréscimos, exclusões); textos compostos e fatos tipados da §6; normalização de texto (minúsculas, sem acento, espaços colapsados); reconhecimento dos assuntos fora do manual |
| `src/sustenido_sdr/store_info/shipping.py` | New | Frete | Região de destino (parâmetro e regra da pergunta); fatos do §5.1 e do §5.2 por região; cotação da região metropolitana em `Decimal` |
| `src/sustenido_sdr/store_info/status.py` | New | Situação da loja | Regra semanal, aberta ou fechada no intervalo [abertura, fechamento), próxima abertura, texto em pt-BR, fatos de data e horário |
| `src/sustenido_sdr/store_info/service.py` | New | Serviço | `PolicySearch` (protocolo), `StoreInfo` (`answer`, `status`), `build_store_info`; ordem, deduplicação e indicadores da resposta; log em DEBUG sem a pergunta |

**Testes:**

| File Path | New/Modified | Purpose |
|-----------|--------------|---------|
| `tests/unit/store_info/__init__.py`, `tests/unit/store_info/conftest.py` | New | Manual de sessão, índice dublê, dublê de embeddings por palavras-chave, índice real do F03 por módulo, relógio fixo por instante |
| `tests/unit/store_info/test_*.py` | New | Ver §7 |

**Documentação:**

| File Path | New/Modified | Purpose |
|-----------|--------------|---------|
| `README.md` | Modified | Decisões (tópico para seções, seções excluídas, pagamento por faixa, campanhas sem percentual, região do frete, situação da loja), suposições e limitações (feriados, região metropolitana só com Campo Grande, destino em minúsculas, compra presencial pela redação) |
| `DEVLOG.md`, `CHECKLIST.md` | Modified | Etapa do F08 e item da onda 3 |

## 5. API Contracts

O F08 não expõe HTTP nem comando de linha. Os contratos são as interfaces Python consumidas pelo F05.

### Interfaces Python

| Interface | Contrato |
|---|---|
| `build_store_info(resources: PolicyResources, clock: Clock) -> StoreInfo` | Monta o serviço com o manual e o índice que as verificações de partida do F03 deixaram no contêiner; manual ou índice ausente levanta `ValueError` |
| `StoreInfo(manual: PolicyManual, index: PolicySearch, clock: Clock)` | Colaboradores pelo construtor; nenhuma chamada ao índice na construção |
| `PolicySearch` | Protocolo com `search(query: str, *, k: int = 4, min_similarity: float \| None = None) -> list[PolicyPassage]`, a operação do `PolicyIndex` do F03 |
| `StoreInfo.answer(question: str, topic: StoreInfoTopic \| None = None, *, order_total: Decimal \| None = None, destination: str \| None = None) -> StoreInfoAnswer` | Fluxo abaixo. `topic=None` vale como `other`. `order_total` só pesa no frete. `destination` em branco vale como ausente |
| `StoreInfo.status() -> StoreStatus` | Situação da loja no instante do relógio injetado; não usa o manual nem o índice |

Fluxo de `answer`:

1. Assunto fora do manual (lista da §6) na pergunta: devolve sem fatos, com `no_information`, `offer_handoff` e `unknown_subject`; o índice não é consultado.
2. Tópico conhecido: as seções do tópico (§6), na ordem da tabela.
3. Tópico `other` (ou ausente): `index.search(question)` com os padrões do índice (até 4 trechos, limiar do índice); as seções dos trechos, na ordem devolvida, sem repetição.
4. Cada seção vira fatos pela regra de seção da §6; as seções excluídas não viram nada.
5. Com o §2 entre as seções, a situação da loja entra em `store_status`, e os fatos dela vêm logo depois dos fatos do §2. Com o §5.1 ou o §5.2, o frete entra em `shipping`, e os fatos da cotação vêm logo depois dos fatos do §5.1. Com o §6.1 ou o §6.2, `see_active_promotions` é verdadeiro.
6. Nenhum fato: `no_information` e `offer_handoff` verdadeiros.

Exemplo de `answer("Tem frete grátis para Dourados?", StoreInfoTopic.SHIPPING)` (textos de trecho abreviados):

```json
{
  "topic": "shipping",
  "sections": ["5.1", "5.2", "5.3"],
  "no_information": false,
  "offer_handoff": false,
  "unknown_subject": null,
  "see_active_promotions": false,
  "store_status": null,
  "shipping": {"region": "other_city", "order_total": null, "fee": null, "free_shipping": null},
  "facts": [
    {"kind": "policy", "value": "O frete grátis para pedidos acima de R$ 500,00 vale só na região metropolitana de Campo Grande.", "label": "Frete grátis só na região metropolitana", "source": "manual §5.1"},
    {"kind": "policy", "value": "Utilizamos os serviços dos Correios (PAC e SEDEX) e da transportadora Jadlog (...) PAC (Correios): prazo estimado de 5 a 12 dias úteis; rastreamento: Sim; seguro: Incluído. (...)", "label": "Entregas para Outras Cidades", "source": "manual §5.2"},
    {"kind": "policy", "value": "Os baixos elétricos do catálogo seguem o frete padrão; o frete especial, com cotação individual, vale para instrumentos de grande porte: baterias acústicas, pianos digitais e contrabaixos.", "label": "Frete especial", "source": "manual §5.2"},
    {"kind": "policy", "value": "O código de rastreamento é enviado automaticamente por e-mail e WhatsApp (...)", "label": "Código de Rastreamento", "source": "manual §5.3"}
  ]
}
```

Exemplo de `status()` com o relógio em `2026-11-07T14:00` (sábado); `canonical` é a propriedade `Fact.canonical` do F01, mostrada para ilustrar a forma que o validador lê:

```json
{
  "is_open": false,
  "checked_at": "2026-11-07T14:00:00-04:00",
  "closes_at": null,
  "next_opening": "2026-11-09T09:00:00-04:00",
  "next_opening_text": "segunda-feira, 09/11/2026, às 09:00",
  "holiday_caveat": true,
  "facts": [
    {"kind": "date", "value": "2026-11-09", "canonical": "09/11/2026", "label": "Data da próxima abertura", "source": "manual §2"},
    {"kind": "time", "value": "09:00", "canonical": "09:00", "label": "Horário da próxima abertura", "source": "manual §2"}
  ]
}
```

### Error Handling

| Situação | Comportamento do F08 | Uso esperado (outra funcionalidade) |
|---|---|---|
| Pergunta sobre assunto fora do manual | Sem fatos; `no_information`, `offer_handoff` e `unknown_subject`; sem busca | F05: "não tenho essa informação" e a oferta de encaminhar |
| Busca sem trecho, ou só com seções excluídas | Sem fatos; `no_information` e `offer_handoff` | Idem |
| Falha do provedor de embeddings na busca | O erro tipado do F03 (`EmbeddingUnavailableError`, `EmbeddingKeyRejectedError` ou `EmbeddingModelError`) passa sem mudança, sem texto de terceiro | F05: novas tentativas dentro do prazo e, esgotadas, a mensagem de instabilidade |
| `order_total` que não seja `Decimal` finito maior que zero (`float` incluído) | `ValueError` com mensagem fixa em inglês, sem o valor | Erro de programação do chamador |
| Recursos do F03 sem manual ou sem índice | `ValueError` em `build_store_info` | F05 e F12 montam o serviço depois das verificações de partida |
| Tópico fora da lista | `ValueError` na conversão pelo valor (`StoreInfoTopic(valor)`) | F05 converte o tópico do roteador antes de chamar |

O log do F08 fica em DEBUG (tópico, seções usadas, região do frete e indicadores) e nunca traz a pergunta, o destino nem o valor do pedido; o logger do F01 mascara o resto (Regra 14).

## 6. Data Model

Não há banco de dados nem arquivo gravado. Os modelos são dataclasses imutáveis; dinheiro em `Decimal`, datas e horários com o fuso do relógio da aplicação.

### Enumerações

| Tipo | Valores |
|---|---|
| `StoreInfoTopic` | `hours`, `contact`, `payment`, `returns`, `shipping`, `warranty`, `campaigns`, `privacy`, `other` |
| `ShippingRegion` | `metro` (região metropolitana de Campo Grande), `other_city`, `unknown` |
| `UnknownSubject` | `store_pickup`, `sunday_delivery`, `voltage` |

### `StoreInfoAnswer`

| Campo | Tipo | Descrição |
|---|---|---|
| `topic` | `StoreInfoTopic` | O tópico usado (`other` quando veio `None`) |
| `facts` | `tuple[Fact, ...]` | Fatos no contrato do F01, na ordem do fluxo da §5 |
| `sections` | `tuple[str, ...]` | Seções do manual que geraram fatos, na ordem |
| `no_information` | `bool` | Nenhum fato para a pergunta |
| `offer_handoff` | `bool` | Oferecer encaminhar para a equipe; verdadeiro só com `no_information` |
| `unknown_subject` | `UnknownSubject \| None` | O assunto fora do manual reconhecido |
| `store_status` | `StoreStatus \| None` | Presente quando o §2 está entre as seções |
| `shipping` | `ShippingInfo \| None` | Presente quando o §5.1 ou o §5.2 está entre as seções |
| `see_active_promotions` | `bool` | Remeter às promoções ativas (F06); verdadeiro com o §6.1 ou o §6.2 |

### `StoreStatus`

| Campo | Tipo | Descrição |
|---|---|---|
| `is_open` | `bool` | Aberta no instante do relógio |
| `checked_at` | `datetime` com fuso | Instante consultado (rastreabilidade da data do dado) |
| `closes_at` | `time \| None` | Fechamento de hoje, só com a loja aberta |
| `next_opening` | `datetime \| None` | Próxima abertura, só com a loja fechada |
| `next_opening_text` | `str \| None` | `<dia da semana>, dd/mm/aaaa, às HH:MM`, por exemplo `segunda-feira, 09/11/2026, às 09:00` |
| `holiday_caveat` | `bool` | Verdadeiro quando há próxima abertura: o F05 acrescenta "se não for feriado" |
| `facts` | `tuple[Fact, ...]` | Aberta: `time` com o fechamento (rótulo "Horário em que a loja fecha hoje"). Fechada: `date` (rótulo "Data da próxima abertura") e `time` (rótulo "Horário da próxima abertura"). Origem `manual §2` |

Dias da semana no texto: `segunda-feira`, `terça-feira`, `quarta-feira`, `quinta-feira`, `sexta-feira` e `sábado` (o domingo nunca é próxima abertura).

### `ShippingInfo`

| Campo | Tipo | Descrição |
|---|---|---|
| `region` | `ShippingRegion` | Região de destino resolvida |
| `order_total` | `Decimal \| None` | Valor do pedido em centavos, quando informado |
| `fee` | `Decimal \| None` | `35.00` na região metropolitana com valor até R$ 500,00; `None` nos demais casos |
| `free_shipping` | `bool \| None` | Na região metropolitana com valor: `True` acima de R$ 500,00 e `False` até R$ 500,00; `None` nos demais casos |

### Constantes (topo dos módulos, `limites-criticos.md`)

| Constante | Valor | Origem |
|---|---|---|
| `WEEKLY_HOURS` | segunda a sexta (09:00, 18:00), sábado (09:00, 13:00), domingo fechado | PRD §6 F08; manual §2 |
| `FREE_SHIPPING_ABOVE` | `Decimal("500.00")` (grátis só acima) | PRD §6 F08; manual §5.1 |
| `METRO_SHIPPING_FEE` | `Decimal("35.00")` | Manual §5.1 |
| `METRO_DELIVERY_DEADLINE` | `1 a 3 dias úteis` | Manual §5.1 |
| `RETURN_DEADLINE`, `DEFECT_DEADLINE`, `LEGAL_WARRANTY` | `7 dias corridos`, `30 dias corridos`, `90 dias` | Manual §4.1, §4.2, §8.1 |
| `EXCLUDED_SECTIONS` | `1`, `7.1`, `7.2`, `7.3`, `10` | §3 |
| `METRO_CITY` | `campo grande` (normalizado) | Suposição da §3 |
| `IGNORED_PLACE_WORDS` | `PAC`, `SEDEX`, `Jadlog`, `Correios` | §3 |

Todas são conferidas em teste contra o texto do manual extraído pelo F03 (§7, `test_manual_alignment.py`).

### Tópico para seções

| Tópico | Seções, na ordem |
|---|---|
| `hours` | 2 |
| `contact` | 1.2, 2 |
| `payment` | 3, 3.1 |
| `returns` | 4, 4.1, 4.2, 4.3, 4.4, 8.1 |
| `shipping` | 5.1, 5.2, 5.3 |
| `warranty` | 8.1, 8.2, 8.3, 4.2 |
| `campaigns` | 6.1, 6.2 |
| `privacy` | 9 |
| `other` | as da busca |

### Seção para fatos

Por padrão, cada seção vira um fato `policy` com o texto do trecho, rótulo igual ao título da seção e origem `manual §<seção>`. As exceções:

| Seção | Fatos, na ordem |
|---|---|
| 1, 7.1, 7.2, 7.3, 10 | Nenhum (excluídas) |
| 1.2 | O trecho; `contact` `Rua 14 de Maio, 3200, Centro, Campo Grande/MS, CEP 79202-333` (rótulo "Endereço da loja"); `contact` `(67) 3321-4500` ("WhatsApp (atendimento por mensagem)"); `contact` `(67) 3341-4444` ("Telefone para ligações"); `contact` `contato@emporiodamusica.com.br` ("E-mail"). Os valores vêm de `PolicyManual.company`, conferido pelo F03 na partida |
| 3 | Um `policy` por linha de `PolicyManual.payment_methods`, no formato `<forma>: <condições>; <observações>.`, rótulo `Forma de pagamento: <forma>`; no Cartão de Crédito, a observação vira `parcela mínima por faixa, conforme as regras de parcelamento` |
| 4.1 | O trecho; `policy` "O direito de arrependimento vale para compras online. Em compra feita na loja física, essa regra não se aplica, e a equipe avalia o caso." (rótulo "Arrependimento só em compras online"); `deadline` `7 dias corridos` ("Prazo do arrependimento, contado do recebimento") |
| 4.2 | O trecho; `deadline` `30 dias corridos` ("Prazo de troca por defeito de fabricação, contado da compra") |
| 5.1, região `metro` ou `unknown` | O trecho; `policy` "Na região metropolitana de Campo Grande, um pedido de exatamente R$ 500,00 paga a taxa fixa de R$ 35,00; o frete grátis vale para pedidos acima de R$ 500,00." ("Frete na região metropolitana de Campo Grande"); `policy` "O frete considera o valor final do pedido, já com as promoções aplicadas." ("Valor considerado no frete"); `deadline` `1 a 3 dias úteis` ("Prazo de entrega na região metropolitana de Campo Grande"); com região `metro` e valor: `price` com o valor ("Valor do pedido considerado no frete") e, até R$ 500,00, `price` `R$ 35,00` ("Taxa de entrega deste pedido") ou, acima, `policy` "Este pedido tem frete grátis na região metropolitana de Campo Grande, porque passa de R$ 500,00." ("Frete deste pedido") |
| 5.1, região `other_city` | Só `policy` "O frete grátis para pedidos acima de R$ 500,00 vale só na região metropolitana de Campo Grande." ("Frete grátis só na região metropolitana") |
| 5.2, região `other_city` ou `unknown` | O trecho; `policy` "Os baixos elétricos do catálogo seguem o frete padrão; o frete especial, com cotação individual, vale para instrumentos de grande porte: baterias acústicas, pianos digitais e contrabaixos." ("Frete especial") |
| 5.2, região `metro` | Nenhum |
| 6.1 | Só `policy` "A Empório da Música faz promoções periódicas ao longo do ano. Valem só as promoções ativas no momento." ("Promoções periódicas") |
| 8.1 | O trecho; `deadline` `90 dias` ("Garantia legal contra defeito de fabricação, contada do recebimento") |

Nenhum fato do F08 traz, na forma canônica ou no rótulo, "é feriado", "documento interno", "manual interno", "lojas parceiras" nem percentual além de `5%` (o do PIX, no §3 e no §6.2). Os rótulos não carregam valor nenhum (são títulos de seção ou nomes de regra), porque o validador do F09 também extrai valores dos rótulos.

### Região do frete

1. `destination` não vazio: `metro` se, normalizado, contém "campo grande"; senão `other_city`.
2. Sem `destination`, na pergunta normalizada (minúsculas, sem acento, espaços colapsados): "para", "pra", "pro", "em" ou "ate", seguido ou não de "o" ou "a", e de "campo grande", marca a região metropolitana.
3. Na pergunta original: uma dessas preposições (com ou sem maiúscula; "até" com ou sem acento), seguida ou não de "o" ou "a", e de uma palavra com inicial maiúscula que não seja o começo de "Campo Grande" nem `PAC`, `SEDEX`, `Jadlog` ou `Correios`, marca outra cidade.
4. Só a marca 2: `metro`. Só a marca 3: `other_city`. Nenhuma, ou as duas: `unknown`.

| Pergunta | Região |
|---|---|
| "Tem frete grátis para Dourados?" | `other_city` |
| "qual o frete pra Campo Grande?" | `metro` |
| "vocês entregam em campo grande?" | `metro` |
| "como funciona o frete?" | `unknown` |
| "frete pra dourados" | `unknown` (nome em minúsculas) |
| "o frete é grátis fora de Campo Grande?" | `unknown` ("de" não é preposição da regra) |
| "entregam em Dourados e em Campo Grande?" | `unknown` (as duas marcas) |

### Assuntos fora do manual

Sobre a pergunta normalizada:

| Assunto | Reconhecido quando |
|---|---|
| `store_pickup` | Uma palavra que começa com "retir", "busc" ou "peg", seguida, em até 3 palavras, de "na loja", "no local" ou "pessoalmente" ("vocês fazem retirada na loja?", "posso retirar o violão na loja?") |
| `sunday_delivery` | Uma palavra que começa com "entreg" e a palavra "domingo" ou "domingos" ("vocês entregam aos domingos?") |
| `voltage` | "voltagem", "bivolt", "110v", "127v", "220v" (com ou sem espaço antes do "v") ou "110 ou 220" ("qual a voltagem do teclado?") |

## 7. Testing Strategy

Os testes vêm antes do código (TDD, Regra 21), rodam sem chave e sem rede, sem subprocesso e sem espera real. O oráculo é o texto do manual extraído pelo F03 e as regras do PRD, nunca o código sob teste: os valores esperados (por exemplo, `Sábado: 09:00 às 13:00`, `7 (sete) dias corridos`, `R$ 35,00`) são escritos à mão a partir do §2, do §4.1 e do §5.1 do manual. Datas de referência: 06/11/2026 é sexta, 07/11/2026 é sábado e 09/11/2026 é segunda. O instante padrão é `2026-11-04T10:00` (quarta-feira, loja aberta).

**Test File Structure:**

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/store_info/conftest.py` | Fixtures | Manual, dublês, relógio | — |
| `tests/unit/store_info/test_topics.py` | Unit | `content` e `service` pelos tópicos | 95% |
| `tests/unit/store_info/test_search.py` | Unit | Caminho da busca, exclusões e substituições | 95% |
| `tests/unit/store_info/test_shipping.py` | Unit | `shipping` | 100% |
| `tests/unit/store_info/test_missing.py` | Unit | Assuntos fora do manual e busca vazia | 100% |
| `tests/unit/store_info/test_status.py` | Unit | `status` e a situação nas respostas | 100% |
| `tests/unit/store_info/test_wording.py` | Unit (varredura) | Todos os fatos possíveis | Expressões proibidas e percentuais |
| `tests/unit/store_info/test_manual_alignment.py` | Unit | Constantes contra o manual | Todas as constantes da §6 |
| `tests/unit/store_info/test_build.py` | Unit | `build_store_info` e erros de entrada | 100% |

**`conftest.py`:** fixture de sessão `manual` (`parse_policy_manual` sobre a fixture `policy_pages` do `tests/conftest.py`, sem nova extração); `StubIndex` escrito à mão (devolve, para qualquer consulta, os trechos de seções escolhidas, montados a partir de `manual.chunk(section)` com similaridade 0,9, e registra as consultas); `KeywordEmbeddings` escrito à mão, no padrão do dublê dos testes do F03 (vocabulário fixo com "horário", "whatsapp", "pix", "pagamento", "frete", "garantia", "devolução", "troca", "defeito", "prazo", "dias" e "promoç", mais uma dimensão constante; registra as consultas); fixture de módulo `keyword_index` (`build_policy_index` do F03 com esse dublê e limiar 0,5); `clock_at(texto)`, que devolve o `FixedClock` do instante no formato de `REFERENCE_DATE` (via `parse_reference_date` do F01).

**`test_topics.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_hours_topic_uses_section_2_without_search` | `hours`, "qual o horário de sábado?" | Fato `policy` do §2 com `Sábado: 09:00 às 13:00`, `Domingo e Feriados: Fechado` e `Segunda a Sexta-feira: 09:00 às 18:00`; `StubIndex.queries` vazio |
| `test_contact_topic_has_typed_contacts` | `contact`, "como falo com vocês?" | Quatro `contact` com os valores e rótulos da §6; §1.2 e §2 presentes; sem consulta ao índice |
| `test_contact_address_is_exact` | `contact`, "qual o endereço da loja?" | `contact` igual a `Rua 14 de Maio, 3200, Centro, Campo Grande/MS, CEP 79202-333` |
| `test_payment_topic_lists_four_methods` | `payment` | Quatro `policy` do §3 (PIX com `5% de desconto`, débito à vista, crédito `Até 12x sem juros`, boleto `Compensação em até 3 dias úteis`); §3.1 presente |
| `test_credit_card_fact_has_no_flat_minimum` | `payment` | O fato do cartão de crédito não tem `Parcela mínima de R$ 100,00`; tem `parcela mínima por faixa` |
| `test_returns_topic_has_regret_rule_and_online_caveat` | `returns`, "me arrependi da compra, posso devolver?" | `deadline` `7 dias corridos` do §4.1; §4.1 com `embalagem original`, `sem sinais de uso`, `todos os acessórios e manuais`, reembolso em 10 dias úteis e frete de devolução da loja; fato da ressalva com `compras online` e `loja física` |
| `test_defect_deadline_and_legal_warranty_in_both_topics` | `returns` e `warranty` | `deadline` `30 dias corridos` (§4.2) e `90 dias` (§8.1) nas duas respostas; §8.2 com `6 meses a 2 anos` em `warranty` |
| `test_campaigns_topic_has_no_campaign_percent` | `campaigns`, "vai ter Black Friday? de quanto vai ser o desconto?" | Fato do §6.1 com `promoções periódicas`; `see_active_promotions`; percentuais só `5%`; sem `15% a 30%` nem `10% a 25%` |
| `test_privacy_topic_uses_section_9` | `privacy` | Fato do §9 com "LGPD" |
| `test_topic_from_router_value` | `StoreInfoTopic("hours")` e `StoreInfoTopic("xyz")` | O primeiro funciona; o segundo levanta `ValueError` |

**`test_search.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_saturday_hours_through_real_index` | `keyword_index`, "horário de sábado", sem tópico | O dublê recebeu a consulta; fato do §2 com `Sábado: 09:00 às 13:00` e `Domingo e Feriados: Fechado`; nenhum fato do §7.1 |
| `test_internal_sections_never_become_facts` | `StubIndex` com §1, §7.1, §7.2, §7.3 e §10 | Sem fatos; `no_information`; `offer_handoff`; uma consulta |
| `test_campaign_section_from_search_is_replaced` | `StubIndex` com §6.1 e §6.2 | Fato do §6.1 com `promoções periódicas`; sem `descontos de 15% a 30%`; percentuais só `5%`; `see_active_promotions` |
| `test_payment_section_from_search_is_replaced` | `StubIndex` com §3 | Os quatro fatos do §3 da §6, sem `Parcela mínima de R$ 100,00` |
| `test_sections_follow_search_order_without_repeats` | `StubIndex` com §8.1, §4.1 e §8.1 | `sections == ("8.1", "4.1")` |
| `test_search_errors_pass_through` | Índice que levanta `EmbeddingUnavailableError` | O mesmo erro sai de `answer` |
| `test_answer_never_logs_the_question` | `caplog` em DEBUG, pergunta com `(67) 99789-0123` | `99789` fora do log |

**`test_shipping.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_metro_fee_by_order_total` | Destino `Campo Grande`; R$ 450,00, R$ 500,00, R$ 600,00 | Taxa `35.00`, `35.00` e `None`; `free_shipping` `False`, `False`, `True`; `price` `R$ 35,00` só nos dois primeiros; `deadline` `1 a 3 dias úteis` nos três |
| `test_order_total_rounds_half_up_to_cents` | `Decimal("500.004")` e `Decimal("500.005")` | Taxa no primeiro; frete grátis no segundo (500,01) |
| `test_other_city_from_question_has_no_freight_value` | "Tem frete grátis para Dourados?" | Região `other_city`; §5.2 com PAC, SEDEX e Jadlog e prazos; nenhum `price`; `R$ 35,00` ausente; fato do limite de R$ 500,00 só na região metropolitana |
| `test_other_city_never_gets_quote` | Destino `Dourados`, R$ 600,00 | `fee` e `free_shipping` `None`; nenhum `price` |
| `test_region_rule_examples` | As perguntas da tabela da §6 | As regiões da tabela |
| `test_unknown_region_has_both_rule_sets` | "como funciona o frete?" | §5.1 com a taxa e §5.2; sem cotação |
| `test_metro_region_drops_other_city_section` | Destino `Campo Grande` | Sem fatos do §5.2 |
| `test_invalid_order_total_is_refused` | `450.0` (`float`), `Decimal("0")`, `Decimal("-1")`, `Decimal("NaN")` | `ValueError` |

**`test_missing.py`:** `test_pdf_examples_are_unknown_subjects` ("vocês fazem retirada na loja?" com `shipping`, "vocês entregam aos domingos?" com `shipping` e "qual a voltagem do teclado?" sem tópico: sem fatos, `no_information`, `offer_handoff`, o assunto certo e nenhuma consulta ao índice); `test_unknown_subject_variants` ("posso retirar o violão na loja?", "é bivolt?", "220 v"); `test_return_question_is_not_pickup` ("o frete de devolução é por conta da loja?" não é assunto fora do manual); `test_empty_search_is_no_information` (`StubIndex` sem trechos, "vocês têm estacionamento?": sem fatos, os dois indicadores e uma consulta).

**`test_status.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_saturday_after_closing` | `2026-11-07T14:00` | Fechada; `segunda-feira, 09/11/2026, às 09:00`; ressalva; `date` `09/11/2026` e `time` `09:00`; nenhum fato com "é feriado" |
| `test_friday_at_closing_time_is_closed` | `2026-11-06T18:00` | Fechada; `sábado, 07/11/2026, às 09:00`; ressalva |
| `test_saturday_open_until_one_pm` | `2026-11-07T12:59`, depois avançado 1 minuto | Aberta, fecha às 13:00, `time` `13:00`, sem próxima abertura; às 13:00, fechada, segunda-feira às 09:00 |
| `test_before_opening_and_sunday` | `2026-11-07T08:59`, `2026-11-08T10:00` e `2026-11-09T09:00` | Fechada até sábado 09:00; fechada até segunda 09:00; aberta até 18:00 |
| `test_status_uses_reference_date_clock` | `build_clock(load_settings(env_file=None))` com `REFERENCE_DATE=2026-11-07T14:00` e `LLM_MODE=fake` | Mesmo resultado de `test_saturday_after_closing` |
| `test_hours_answer_carries_status` | `hours` às 14:00 de sábado | `store_status` fechada; fatos do §2, `09/11/2026` e `09:00` |

**`test_wording.py`:** `test_no_fact_says_holiday_or_internal_document` e `test_only_pix_percent_in_facts`, que percorrem, nos relógios `2026-11-07T14:00` e `2026-11-04T10:00`, os 8 tópicos conhecidos com a pergunta "pode me explicar?" (no frete, também com destino `Campo Grande` e R$ 450,00 e com "Tem frete grátis para Dourados?") e a pergunta sem tópico com o `StubIndex` devolvendo cada uma das 25 seções, uma por vez; nenhuma forma canônica nem rótulo traz "é feriado", "documento interno" ou "manual interno" (sem diferenciar maiúsculas), e o único percentual, na forma canônica ou no rótulo, é `5%`.

**`test_manual_alignment.py`:** `test_weekly_hours_match_manual_rows` (as linhas de `PolicyManual.business_hours` e o texto do §2 batem com `WEEKLY_HOURS`); `test_shipping_constants_match_section_5_1` (o §5.1 traz `R$ 500,00`, `R$ 35,00` e `1 a 3 dias úteis`); `test_deadlines_match_manual_text` (`7 (sete) dias corridos` no §4.1, `30 (trinta) dias corridos` no §4.2, `90 (noventa) dias` no §8.1); `test_contacts_match_company_data` (os quatro valores de contato da §6 batem com `PolicyManual.company`); `test_payment_rows_are_the_manual_rows` (formas e condições dos quatro fatos do §3 batem com `PolicyManual.payment_methods`); `test_excluded_sections_exist` (as cinco seções excluídas existem no manual).

**`test_build.py`:** `test_build_from_policy_resources` (`PolicyResources` com o manual e o `keyword_index`: o serviço responde a `hours`); `test_build_refuses_incomplete_resources` (`PolicyResources()` e só com o manual: `ValueError`); `test_store_info_imports_only_f01_and_f03` (os imports de `sustenido_sdr.*` nos módulos de `store_info` ficam em `clock`, `facts` e `policies`).

### Documentos a conferir na entrega (Regra 24)

`README.md` (decisões, suposições e limitações da §4), `DEVLOG.md` e `CHECKLIST.md` (etapa do F08), `docs/PRD.md` (sem mudança), `docs/prd_progress.json` (mantido pelas skills), `docs/F03-indice-vetorial-de-politicas/spec.md` (o "Excluded" já atribui ao F08 os fatos estruturais e a situação da loja; sem mudança), `docs/ADR-001-escopo-enxuto-do-piloto.md` (gatilho de corte da §5; sem mudança), `CLAUDE.md` e `.claude/rules/core.md` (estado do projeto e lista de subpacotes sem `store_info`, e o resumo "políticas por busca vetorial": proposta ao dono, porque o `CLAUDE.md` só muda com permissão e as regras só pelo rascunho e o `render`).
