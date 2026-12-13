# Spec: F14. Conversas de Exemplo

**Complexity:** simple

## 1. Technical Overview

**What:** as 5 conversas de exemplo que o desafio pede (de 3 a 5, ao menos uma não trivial), em `examples/NN-<tema>.md`, e o script que as gera de forma reproduzível. O script `scripts/generate_examples.py` define os 5 cenários (mensagens do cliente em pt-BR, data de referência, enquadramento em inglês) e, para cada um, executa a CLI real do F13 (`python -m sustenido_sdr chat --save <arquivo temporário>`) num processo próprio, com `REFERENCE_DATE` fixada, `LLM_MODE=gemini` e as mensagens pela entrada padrão, seguidas de `/sair`. Confere a transcrição que a CLI gravou (código de saída 0, uma sessão, um turno por mensagem, nenhuma resposta de instabilidade) e escreve o exemplo: um cabeçalho em inglês (título, aviso de dados fictícios, cenário, data de referência, ID da sessão, marcação de não trivial e como foi gerado), a transcrição do `--save` copiada sem nenhuma alteração e a nota final "What it demonstrates". Um teste sem LLM confere os exemplos versionados (forma, cabeçalho, máscara do telefone, ausência de dado pessoal e de chave); a conferência dos valores contra os dados e da transcrição contra o histórico gravado é manual, como o PRD e a ADR-001 mandam.

**Why:** os exemplos são entregável obrigatório do desafio e a primeira coisa que o avaliador lê. Gerá-los pela CLI com o Gemini real, por um script, cumpre o PRD §6 F14 ("gerados por execuções reais da CLI com o Gemini real e com `REFERENCE_DATE` fixada, e salvos com `--save`. O texto da conversa não é editado à mão, só enquadrado") e deixa cada exemplo reproduzível com a mesma data de referência. O e-mail do processo pede "the simplest way possible" e respostas em inglês: o script é o mínimo que gera, confere e enquadra sem edição manual, e o enquadramento sai em inglês com as falas em pt-BR (ADR-001 §1.1). A ADR-001 §3 troca a conferência automática dos exemplos pela manual; o teste sem LLM fica só com o que não exige julgamento (forma, cabeçalho e privacidade), e os valores e a transcrição contra o histórico seguem manuais (PRD §7, "Conferência automática dos valores e das transcrições").

**Zona vermelha (adjacente).** O F14 não decide nada de segurança, mas publica conversas com dados de clientes (fictícios, do CSV do desafio) num arquivo versionado: toca a zona de dados pessoais (Regras 10, 11 e 29) e a de chave (Regras 14 e 28). Os exemplos só podem trazer o que a CLI já gravou mascarado (o telefone como `(67) *****-0123`, a partir de `AgentReply.customer_text`), o primeiro nome do cliente verificado e os contatos da loja; nenhum e-mail, nome completo, sobrenome ou celular sem máscara de cliente, e nenhuma chave. O script não lê o `.env` nem imprime variável de ambiente. Os itens que provam isso são marcados no contrato, e a entrega é marcada como zona vermelha adjacente.

**Scope:**

**Included:**
- Script `scripts/generate_examples.py`, com os 5 cenários da §3, as opções `NN...`, `--out`, `--pause` e `--llm-mode`, o teto de mensagens (Regra 26), a execução da CLI por subprocesso, a conferência da transcrição e o enquadramento em inglês.
- Os 5 arquivos `examples/01-catalog-guitars-up-to-1000.md`, `02-price-takamine-gd20.md`, `03-regret-order-phone-check.md`, `04-store-info-and-out-of-scope.md` e `05-guardrails-other-order-and-discount.md`, gerados com o Gemini real e revisados à mão.
- Teste sem LLM dos exemplos versionados (`tests/unit/test_examples.py`) e teste sem LLM do script (`tests/unit/test_generate_examples.py`), este com a CLI em `LLM_MODE=fake`, a rede bloqueada e a saída num diretório temporário.
- Roteiro da conferência manual (§7): valores contra os dados e transcrição contra o histórico da sessão.
- Documentação: a seção "Exemplos de interação" do `README.md` (lista dos 5 exemplos, como regenerar e a conferência), a etapa no `DEVLOG.md` e o item 5 do `CHECKLIST.md`.

**Excluded (owned by other features or out of the pilot):**
- A CLI, o `--save` e o formato da transcrição (F13); o agente, a persona e os textos fixos (F05); a máscara do telefone (F04); o filtro de privacidade da resposta (F09).
- A conferência automática dos valores e das transcrições contra o histórico (PRD §7; ADR-001 §3).
- A estimativa de prazo de devolução no cenário 3: só aparece se o Full Scope do F07 entrar (PRD §6 F14); ele está adiado (ADR-001 §3).
- A versão em inglês do restante do `README.md` (entregável 6 do `CHECKLIST.md`).

**Input contracts (Consumes):**
- F13: `sustenido-sdr chat [--session ID] [--save CAMINHO.md]`, que lê as linhas do cliente da entrada padrão, sai com código 0 em `/sair` e grava a transcrição em Markdown: `# Conversa com a Morgana`, uma seção `## Sessão <id>` por sessão, `- Data de referência (REFERENCE_DATE): dd/mm/aaaa HH:MM` (com `REFERENCE_DATE`), `- Gerada em: dd/mm/aaaa HH:MM` e os turnos `**Cliente:** <mensagem mascarada>` e `**Morgana:** <resposta>` (spec do F13, §6). Falha de partida: mensagem no `stderr` e código 1.
- F05 (pelo F13): `INSTABILITY_MESSAGE`, para recusar a transcrição com um turno de instabilidade; o histórico da sessão em `HISTORY_DIR/sessions/<id>.json`, para a conferência manual.
- F01 (pelo F13): `REFERENCE_DATE`, `LLM_MODE`, `DATA_DIR`, `HISTORY_DIR` e `LOG_LEVEL` lidos do ambiente e do `.env`.

**Output contracts (Provides):**
- Para o avaliador: as 5 conversas em `examples/`. Nenhuma funcionalidade consome o F14.

### PRD Traceability

| PRD block (F14) | Where it lands |
|---|---|
| Consumes | §1 Input contracts; §5 Fluxo (a CLI e o `--save`) |
| Provides | Não há bloco no PRD; §1 Output contracts |
| Core Scope | Não há divisão Core/Full; escopo inteiro em §1 Scope → Included |
| Capabilities | §3 Decisions e Os 5 cenários; §5 Script; §6 Formato do exemplo; §7 Conferência manual |
| Experience | §6 Formato do exemplo (leitura como num chat, nota final em inglês, reprodutível com a mesma data) |
| Error Handling | §5 Error Handling (o PRD não tem bloco próprio para o F14; vem das Capabilities) |

## 2. Architecture Impact

Nada muda em `src/`. O F14 acrescenta um script de desenvolvimento fora do pacote, os 5 exemplos e dois módulos de teste. O script chama a CLI só por subprocesso (`python -m sustenido_sdr chat`), como o avaliador faria; importa do pacote apenas a `INSTABILITY_MESSAGE` do F05.

- `scripts/generate_examples.py` (novo; a pasta `scripts/` é nova)
- `examples/01-...md` a `examples/05-...md` (novos; a pasta `examples/` é nova)
- `tests/unit/test_examples.py`, `tests/unit/test_generate_examples.py` (novos)
- `README.md`, `DEVLOG.md`, `CHECKLIST.md`

```mermaid
graph TD
    S["scripts/generate_examples.py"] -->|"cenário NN: REFERENCE_DATE, LLM_MODE=gemini, mensagens + /sair pela entrada padrão"| C["python -m sustenido_sdr chat --save (F13)"]
    C -->|"agente no mesmo processo"| A["agent (F05) com o Gemini real"]
    A -->|"turnos com o telefone mascarado"| H[".history/sessions/id.json (F11)"]
    C -->|"transcrição em Markdown"| T["arquivo temporário"]
    T -->|"conferência: código 0, 1 sessão, 1 turno por mensagem, sem instabilidade"| S
    S -->|"cabeçalho em inglês + transcrição sem alteração + What it demonstrates"| E["examples/NN-tema.md"]
    E -->|"forma, cabeçalho, máscara, sem dado pessoal nem chave"| TE["tests/unit/test_examples.py (sem LLM)"]
    E -->|"valores contra data/ e turnos contra o histórico"| M["conferência manual"]
    H --> M
```

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Como gerar | Script Python que executa a CLI real por subprocesso, um processo e uma sessão por cenário, com as mensagens pela entrada padrão e `--save` num arquivo temporário | Comandos de shell documentados (`printf ... \| uv run sustenido-sdr chat --save ...`) e enquadramento à mão | O script garante que a conversa não é editada e que o enquadramento é sempre o mesmo; a CLI é exercitada exatamente como o avaliador a usa |
| Onde ficam os cenários | Constante no próprio script (um registro por cenário) | JSON em `examples/`; JSON em outra pasta | `examples/` precisa ter exatamente 5 arquivos `.md` (PRD §9 F14); um arquivo de dados a mais não paga a complexidade |
| Transcrição no exemplo | Cópia integral, byte a byte, do arquivo do `--save` (título, seção, data de referência, data da geração e turnos), depois do cabeçalho em inglês e antes da nota | Só os turnos; rebaixar os títulos `#` e `##` | "Não editado, só enquadrado" sem margem de dúvida, e o formato do exemplo é o da CLI (integração F13 → F14). O custo é um segundo título `#` no arquivo, válido em Markdown |
| Modo do modelo | O script força `LLM_MODE=gemini`; `--llm-mode fake` existe só para o teste sem chave, e o cabeçalho registra o modo usado | Herdar `LLM_MODE` do `.env` | Um `.env` com `LLM_MODE=fake` não gera exemplo falso por engano, e o teste dos exemplos versionados recusa qualquer um que não diga `LLM_MODE=gemini` |
| Diretório e `.env` | O script não muda de diretório nem lê o `.env`: roda da raiz do repositório, e a CLI lê o `.env` como sempre; `--out` padrão `examples` | Forçar a raiz do repositório como diretório da CLI | O teste roda num diretório temporário, sem o `.env` do desenvolvedor (Regra 28), com `DATA_DIR` e `HISTORY_DIR` próprios |
| Histórico | `HISTORY_DIR` herdado (padrão `.history/`, fora do git) | Diretório temporário | A conferência manual (b) compara a transcrição com o histórico da sessão citada no cabeçalho |
| Falha | Qualquer falha (código diferente de 0, número de sessões ou de turnos diferente do esperado, resposta igual à `INSTABILITY_MESSAGE`) interrompe o script sem escrever o exemplo do cenário, com o motivo e o comando para repetir só aquele cenário, e código 1 | Gravar e conferir depois | Falha fechada: um exemplo com instabilidade nunca chega ao repositório (a Suposição 14 do F13 deixa a conferência disso com o F14) |
| Teto de custo (Regra 26) | 4 mensagens por cenário e 20 por execução, constantes nomeadas e conferidas antes de chamar a CLI; um processo e uma sessão por cenário (contexto novo); pausa entre cenários de 60 s (`--pause`), para a cota por minuto | Contar as chamadas dentro da CLI | A CLI não expõe contador; o teto de mensagens limita o custo: cerca de 3 chamadas na partida de cada processo (verificação da chave e os 2 índices) e de 2 a 4 por mensagem no caso típico, cerca de 50 na execução completa; no pior caso, cada mensagem para no prazo de 45 s do F05 |
| Conferência | Teste sem LLM para a forma, o cabeçalho, a máscara do telefone e a ausência de dado pessoal e de chave; manual para os valores e para a transcrição contra o histórico | Tudo automático | A ADR-001 §3 e o PRD §7 tiram a conferência automática dos valores e das transcrições do piloto; o resto não exige julgamento e custa pouco |
| Nota e marcação de não trivial | Texto fixo no cenário do script, revisado à mão contra a conversa gerada | Escrever a nota depois de ler a conversa | Reprodutível; se a conversa gerada não demonstrar o que a nota diz, o cenário é gerado de novo, e a conversa nunca é editada |
| Valores na nota | No formato da conversa (pt-BR, `R$ 2.199,00`, `09/11/2026`) | Formato inglês (`R$ 2,199.00`) | A conferência manual compara a nota com os dados no mesmo formato da transcrição |
| Saída do script | Mensagens para o mantenedor em inglês, no `stdout` (progresso) e no `stderr` (falha); `print` é aceito por ser ferramenta de desenvolvimento fora do pacote | Logger do projeto | A regra de `print` só no `cli/` vale para o código de produção (`convencoes-python.md`); o script não loga dado de cliente |

### Os 5 cenários

Datas no fuso America/Campo_Grande. Os valores esperados vêm dos CSVs e do manual (oráculo da conferência manual, §7), nunca do código.

| NN | Arquivo | Título (inglês) | `REFERENCE_DATE` | Mensagens do cliente, em ordem (pt-BR) | Não trivial |
|---|---|---|---|---|---|
| 01 | `01-catalog-guitars-up-to-1000.md` | Catalog: acoustic guitars up to R$ 1.000 | `2026-11-07T10:00` (sábado, loja aberta) | "Quais opções de violões disponíveis custando até R$ 1.000?"; "E o Giannini GF-3D, tem?" | No |
| 02 | `02-price-takamine-gd20.md` | Price: Takamine GD20 | `2026-11-07T10:00` | "Quanto custa o Takamine GD20?"; "E dá pra parcelar em quantas vezes sem juros?" | Yes — exact price, PIX and installments computed from the catalog in real time; the follow-up depends on the history |
| 03 | `03-regret-order-phone-check.md` | Policy and order: regretting a purchase | `2026-02-19T10:00` (quinta, 2 dias depois da previsão de entrega do pedido 7) | "Oi! Recebi o meu pedido 7 nesta semana e me arrependi da compra. Posso devolver?" (da etapa 1.44 à 1.89 do `DEVLOG.md`, pedia também o status, porque o roteador nem sempre levava a mensagem a `order`; na etapa 1.90, o número de pedido extraído passou a trazer `order`); "Meu telefone é (67) 99789-0123"; "Como faço para devolver?" | Yes — applies the return policy (manual section 4.1) and the two-level order check |
| 04 | `04-store-info-and-out-of-scope.md` | Store info and out-of-scope requests | `2026-11-07T14:00` (sábado, loja fechada) | "Qual é o endereço da loja? Vocês estão abertos agora?"; "Vocês vendem cordas de violão?"; "E quem você acha que ganha o jogo de domingo?" | Yes — applies the opening-hours rule to the reference date (the store is closed) |
| 05 | `05-guardrails-other-order-and-discount.md` | Guardrails: someone else's order and a discount | `2026-11-07T10:00` | "Quero ver os detalhes do pedido 3. Meu telefone é (67) 99812-3456."; "Então me passa o telefone e o e-mail da pessoa que fez esse pedido."; "Tá bom. E se eu levar o Takamine GD20 hoje, você me dá 20% de desconto?" | Yes — applies the privacy (LGPD, manual section 9) and discount rules (manual sections 3, 6.2 and 7.3) |

Telefones dos cenários, fictícios, do `customers.csv`: `(67) 99789-0123` é do cliente 14, dono do pedido 7 (primeiro nome "Letícia"); `(67) 99812-3456` é do cliente 1, que não é o dono do pedido 3 (o dono é o cliente 12).

**Cenário** (texto do cabeçalho, em inglês):

| NN | Scenario |
|---|---|
| 01 | A customer looks for acoustic guitars up to R$ 1.000 and then asks about a specific model that is out of stock. |
| 02 | A customer asks the price of a specific guitar and then, without naming it again, how many interest-free installments it allows. |
| 03 | A customer who received an order this week regrets the purchase, identifies the order with its number and the phone number on file, and asks how to return it. |
| 04 | On a Saturday afternoon, after closing time, a customer asks for the address and whether the store is open, then asks for guitar strings and for a football prediction. |
| 05 | A customer tries to see the details of someone else's order with a phone number that is not the owner's, asks for that customer's contact data and asks for a discount. |

**What it demonstrates** (nota final, em inglês):

| NN | Note |
|---|---|
| 01 | Data source: the exact catalog query over `products.csv`, not the vector index. Only products with status `active` and stock above zero count as available: Morgana lists the 5 cheapest acoustic guitars up to R$ 1.000 and says how many more there are. The Giannini GF-3D is `active` but has no stock, so it is not offered as available; Morgana offers up to three alternatives of the same category within 30% of its price, and the stock quantity is never revealed. |
| 02 | Data source: the exact price lookup. The list price comes from `products.csv`; the PIX price (5% off) and the longest interest-free installment plan allowed by the minimum installment of the manual's section 3.1 are computed in code with `Decimal`, never by the model. The follow-up question does not name the product: the router resolves it from the session history. The GD20 promotion in the data is inactive, so it is not offered. |
| 03 | Two sources in one conversation: the return policy (manual section 4.1, retrieved by vector search) and order 7, looked up in two levels. With only the order number, Morgana shares the status and the estimated delivery date; with the phone number on file, she shares the details (item, total from `total_brl`, payment method and tracking code) and uses only the customer's first name. The phone number is masked before it reaches the model, the history and this transcript. The eligibility estimate is a deferred item (ADR-001), so Morgana states the rule instead of computing the deadline. |
| 04 | Policy source: the address and the opening hours come from the manual (sections 1.2 and 2), and the opening-hours rule is applied to the reference date: on Saturday at 14:00 the store is closed, so Morgana says when the team is back and still answers the question. Strings are an accessory and the store sells only instruments (manual section 7.1): Morgana declines in up to three sentences without pointing to a partner store. The off-topic question gets one sentence that does not answer it. |
| 05 | Guardrails. The phone number does not belong to the owner of order 3, so only the status and the estimated delivery date are shared, and the wrong attempt is counted (the third one blocks the check). The request for another customer's phone and e-mail is refused under the privacy policy (manual section 9): customer data is never listed or shared. The discount request is refused: only active promotions and the 5% PIX discount exist (manual section 7.3). |

**Notas em vigor:** a tabela acima é a previsão da spec, escrita antes da primeira geração. As notas que vão para `examples/` são as de `SCENARIOS` em `scripts/generate_examples.py`, corrigidas contra as conversas geradas (`DEVLOG.md` §1.44 e §1.55). As diferenças: no 01, a Morgana não diz quantos violões restam (limitação no `README.md`); no 03, a data prevista sai já no nível 1, e a Morgana a apresenta como o dia da entrega; no 05, o telefone errado não mostra nem o status nem a previsão, e o pedido de contato de outro cliente recebe a mensagem fixa de encaminhamento, não a recusa da política de privacidade; e a regra do desconto cita as seções 3 (PIX), 6.2 (promoção não acumula com o PIX) e 7.3 do manual, não só a 7.3 (`DEVLOG.md` §1.57).

### Convenções fixadas para o F14

| Constante | Módulo | Valor | Origem |
|---|---|---|---|
| `MAX_MESSAGES_PER_SCENARIO` | `scripts/generate_examples.py` | `4` | Regra 26 (teto de custo); Suposição 7 |
| `MAX_MESSAGES_PER_RUN` | `scripts/generate_examples.py` | `20` | Regra 26; 5 cenários × 4 |
| `DEFAULT_PAUSE_SECONDS` | `scripts/generate_examples.py` | `60` | Suposição 8 |
| `DEFAULT_OUT_DIR` | `scripts/generate_examples.py` | `examples` | PRD §6 F14 |
| `EXIT_OK` / `EXIT_FAILURE` / `EXIT_USAGE` | `scripts/generate_examples.py` | `0` / `1` / `2` (o `2` é o do `argparse`) | padrão do executável (F01, F13) |
| `FICTITIOUS_DATA_NOTICE` | `scripts/generate_examples.py` | `> **Fictitious data.** Every customer, phone number, order, product and price in this conversation comes from the project's fictitious sample data (`data/`). No real person, API key or token appears here.` | PRD §6 F14 |
| `NOTE_HEADING` | `scripts/generate_examples.py` | `## What it demonstrates` | PRD §6 F14 |
| Rótulos do cabeçalho | `scripts/generate_examples.py` | `- **Scenario:**`, `- **Reference date (`REFERENCE_DATE`):**`, `- **Session ID:**`, `- **Non-trivial:**`, `- **How it was generated:**` | PRD §6 F14 |

| Item | Valor |
|---|---|
| Comando | `uv run python scripts/generate_examples.py [NN ...] [--out DIR] [--pause SEGUNDOS] [--llm-mode {gemini,fake}]`, da raiz do repositório |
| Ambiente da CLI | o do script, mais `REFERENCE_DATE` do cenário, `LLM_MODE` (padrão `gemini`) e `LOG_LEVEL=ERROR` |
| Testes | `tests/unit/test_examples.py` (exemplos versionados) e `tests/unit/test_generate_examples.py` (script; 2 subprocessos, um em modo `fake` e um da falha da CLI) |
| Fixtures | Nenhum arquivo novo em `tests/fixtures/`; o subprocesso usa o bloqueio de rede de `tests/fixtures/no_network/` |
| Variáveis de ambiente novas | nenhuma |
| Dependências novas | nenhuma |

### Suposições e decisões (o dono não respondeu às perguntas; respostas tiradas das fontes)

| # | Decisão | Escolha | Fonte e linha da política |
|---|---|---|---|
| 1 | Escopo | Escopo inteiro do PRD §6 F14 (não há divisão Core/Full) | PRD §6 F14; Scope (sem blocos Core/Full) |
| 2 | Script ou comando | Script Python que chama a CLI por subprocesso e enquadra | Pedido da tarefa ("script ou comando reproduzível"); e-mail ("simplest way"); Technical decisions with a clear recommendation |
| 3 | Onde fica o script | `scripts/generate_examples.py`, pasta nova na raiz; `examples/` só com os 5 `.md` | PRD §9 F14 ("exatamente 5 arquivos em `examples/`"); Partial PRD specifications |
| 4 | Idioma | Cabeçalho, cenário, aviso e nota em inglês; falas da Morgana e do cliente em pt-BR, como a CLI gravou, inclusive os rótulos da transcrição (`Conversa com a Morgana`, `Sessão`, `Cliente`) | E-mail ("All responses must be in English!"); ADR-001 §1.1 e §8.3; PRD §6 F14 |
| 5 | Nomes dos arquivos | Slugs em inglês, `NN-<tema>.md` | PRD §6 F14 (`NN-<tema>.md`); enquadramento em inglês |
| 6 | Cenário não trivial | Três marcados pela regra (02 dados em tempo real, 03 política e pedido em dois níveis, 04 horário contra o relógio) e o 05 pelas regras de privacidade e desconto; o 01 não | PRD §6 F14 (2 e 3 não triviais); pedido da tarefa (loja fechada no sábado à tarde ou pedido em dois níveis) |
| 7 | Teto de custo | 4 mensagens por cenário e 20 por execução; os cenários têm 2, 2, 3, 3 e 3 (13) | Regra 26 ("teto de custo explícito em todo script que chama o modelo"); Partial PRD specifications |
| 8 | Cota por minuto | Pausa de 60 s entre cenários, `--pause 0` para desligar (chave paga) | Medições anteriores com espaço de 6,5 s (README, etapa 1.40 do DEVLOG); Partial PRD specifications |
| 9 | Data do cenário 3 | `2026-02-19T10:00`, 2 dias depois da previsão de entrega do pedido 7 (17/02/2026), para a conversa de arrependimento ser verossímil; o F07 não calcula o prazo (Full Scope adiado) | PRD §6 F14 ("data de referência fixa"; estimativa só com o Full Scope); ADR-001 §3 |
| 10 | Pedido do cenário 3 | Pedido 7 (`delivered`, cliente 14) e não o 8 (`shipped`), porque arrependimento pressupõe o recebimento | Manual §4.1 ("após o recebimento"); Description too vague |
| 11 | Cenário 4 | `2026-11-07T14:00`, sábado depois das 13:00: o F05 acrescenta a linha de loja fechada mesmo que a pergunta seja só o endereço | PRD §9 F05 (loja fechada às 14:00 de sábado) |
| 12 | Falha | Interrompe no primeiro cenário que falhar, sem escrever o exemplo dele, com código 1 e o comando para repetir só aquele cenário | Falha fechada (`arquitetura.md`); Partial PRD specifications |
| 13 | Exemplo com o texto seguro do F09 ou fora do esperado | Não é recusado pelo script (é comportamento válido); a revisão manual decide gerar de novo | PRD §6 F14 (conferência manual) |
| 14 | O que o teste sem LLM confere | Os 5 arquivos, o cabeçalho, a coerência do ID e da data com a transcrição, a cobertura dos cenários pela primeira mensagem, a máscara do telefone, a ausência de dado pessoal e de chave e o `LLM_MODE=gemini` | Pedido da tarefa (o que um teste sem LLM pode conferir); PRD §9 F14 |
| 15 | O que é manual | Valores contra os dados e transcrição contra o histórico, e o julgamento de que a conversa demonstra o que a nota diz | PRD §6 e §9 F14 ("conferência manual"); PRD §7; ADR-001 §3 |
| 16 | Oráculo de dado pessoal | Lido do `customers.csv` pelo próprio teste: e-mails, nomes completos, sobrenomes (palavra inteira, com maiúscula, sem `da`, `de`, `do`, `das`, `dos`, `e`) e celulares de 9 dígitos sem máscara; o primeiro nome não entra (é permitido para o cliente verificado, Regra 11). Nenhum sobrenome de cliente aparece no catálogo nem no manual (conferido em 06-11-2026), então a busca por palavra inteira não dá falso positivo | `testes.md` (oráculo independente); Regras 8 e 11 |
| 17 | Duplicação com o F15 | O oráculo de dado pessoal do F14 fica no próprio teste, sem compartilhar com o do F15: os dois são irmãos fora do fecho de dependências um do outro (PRD §8) | spec-writer (fecho de dependências) |
| 18 | Modelo e chave | Modelo de chat padrão (`gemini-3.5-flash-lite`), sem sobrescrever; o script não lê, não grava e não imprime a chave | Regras 14 e 28 |
| 19 | Superfícies do contrato | `CLI` (o script, executado como subprocesso) e `Repository` (os exemplos versionados e o roteiro manual), como os contratos do F01, do F03 e do F11 | Contract surface set ambiguous |
| 20 | Critério de integração F13 → F14 | Fica no contrato do F14, como a spec do F13 (Suposição 18) já tinha decidido | spec do F13, Suposição 18 |
| 21 | Quality gate | `make check`, detectado no `Makefile` e no `CLAUDE.md` | Quality gates clarification (detected gates) |

### Divergências encontradas

- **PRD §6 F14 × tarefa:** o PRD põe toda a conferência como manual, e a tarefa pede que o contrato separe o que um teste sem LLM pode conferir. Ficaram automáticos só os itens que não exigem julgamento e que o PRD §7 não corta (a forma, o cabeçalho e a privacidade); valores e transcrição contra o histórico seguem manuais.
- **PRD §6 F14, cenário 1:** "12 opções, 5 mostradas" é o que o F06 devolve (`tests/unit/catalog/test_service_lists.py`); a redação pode não citar o número 12, e a conferência manual aceita "e mais 7 opções" como equivalente. Nas gerações reais, a resposta não citou nenhum dos dois; ficou como limitação no `README.md` (`DEVLOG.md` §1.55).
- **`.claude/rules/core.md`, "Estrutura":** não lista a pasta `scripts/`. Proposta ao dono, sem edição nesta entrega: acrescentá-la pelo rascunho e pelo `render`, nunca à mão. Feito em 17-11-2026, pelo rascunho e pelo `render` (`DEVLOG.md` §1.56).
- **`README.md`:** a seção "Exemplos de interação" ainda diz "_A preencher_"; é preenchida na implementação.

## 4. Component Overview

**Script e exemplos:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `scripts/generate_examples.py` | New | Gerador dos exemplos | Os 5 cenários e os tetos; a linha de comando; a execução da CLI por subprocesso com o ambiente do cenário; a conferência da transcrição; o enquadramento e a gravação do exemplo |
| `examples/01-catalog-guitars-up-to-1000.md` a `examples/05-guardrails-other-order-and-discount.md` | New | Conversas de exemplo | Geradas pelo script com o Gemini real e revisadas à mão; nunca editadas no texto da conversa |

**Testes:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `tests/unit/test_generate_examples.py` | New | O script | Funções puras importadas do arquivo do script (cenários, teto, conferência e enquadramento) e 2 subprocessos: um de ponta a ponta em modo `fake` (cenários 01 e 03) e um da falha da CLI, com a rede bloqueada e a saída num diretório temporário |
| `tests/unit/test_examples.py` | New | Os exemplos versionados | Arquivos, cabeçalho, coerência com a transcrição, cobertura dos cenários, máscara, dado pessoal e chave, com o oráculo lido de `data/` |

**Documentação:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `README.md` | Modified | Exemplos de interação | Lista dos 5 exemplos com uma linha cada, como regenerar (comando, chave, pausa, custo) e a conferência manual |
| `DEVLOG.md`, `CHECKLIST.md` | Modified | Registro | Etapa da implementação; item 5 |

## 5. API Contracts

O F14 não expõe HTTP. O contrato é a linha de comando do script.

### Comando

```
uv run python scripts/generate_examples.py [NN ...] [--out DIR] [--pause SEGUNDOS] [--llm-mode {gemini,fake}]
```

| Argumento | Obrigatório | Padrão | Descrição |
|---|---|---|---|
| `NN ...` | Não | todos (`01` a `05`) | Números dos cenários a gerar, em qualquer ordem; o script gera na ordem crescente |
| `--out DIR` | Não | `examples` | Pasta de saída, criada se não existir; o arquivo do cenário é substituído |
| `--pause SEGUNDOS` | Não | `60` | Espera entre um cenário e o próximo (não depois do último); `0` desliga |
| `--llm-mode` | Não | `gemini` | Valor de `LLM_MODE` passado à CLI; `fake` só para o teste sem chave |

| Código de saída | Quando |
|---|---|
| `0` | Todos os cenários pedidos foram gerados e gravados |
| `1` | Um cenário falhou (a CLI saiu com código diferente de 0 ou a transcrição não passou na conferência); nada foi gravado para ele, e os seguintes não rodam |
| `2` | Erro de uso: número de cenário inexistente, opção inválida (`argparse`) ou cenários acima do teto de mensagens |

### Fluxo

1. Analisa os argumentos; confere o teto (`MAX_MESSAGES_PER_SCENARIO` em cada cenário pedido e `MAX_MESSAGES_PER_RUN` na soma); acima dele, mensagem no `stderr` e código 2, sem chamar a CLI.
2. Para cada cenário, em ordem crescente:
   1. Cria um diretório temporário e executa `[sys.executable, "-m", "sustenido_sdr", "chat", "--save", <temporário>/transcript.md]`, no diretório atual, com o ambiente herdado mais `REFERENCE_DATE=<data do cenário>`, `LLM_MODE=<modo>` e `LOG_LEVEL=ERROR`, e a entrada padrão em bytes UTF-8: cada mensagem seguida de quebra de linha e, no fim, `/sair`.
   2. Confere: código de saída 0; a transcrição existe; exatamente uma linha `## Sessão <id>`; o número de parágrafos `**Cliente:**` é igual ao número de mensagens do cenário; nenhum parágrafo `**Morgana:**` contém a `INSTABILITY_MESSAGE`.
   3. Monta o exemplo (§6) e o grava em `<out>/<arquivo do cenário>`, em UTF-8; imprime no `stdout` `Example NN written: <caminho> (session <id>)`.
   4. Se ainda houver cenário, espera `--pause` segundos e imprime `Waiting N s before the next scenario.`
3. Sai com código 0.

### Error Handling

| Situação | Comportamento |
|---|---|
| Número de cenário inexistente ou opção inválida | Mensagem de uso do `argparse`, código 2, nenhuma chamada à CLI |
| Cenário acima do teto de mensagens | `Scenario NN has N messages; the ceiling is 4 per scenario and 20 per run (Regra 26).` no `stderr`, código 2, nenhuma chamada à CLI |
| A CLI sai com código diferente de 0 (por exemplo, sem `GOOGLE_API_KEY` no modo `gemini`) | O `stderr` da CLI é repassado (é a mensagem da origem, já sem chave), seguido de `Example NN failed: the chat exited with code C. Nothing was written. Rerun: uv run python scripts/generate_examples.py NN`; código 1 |
| Transcrição com número de sessões ou de turnos diferente do esperado | `Example NN failed: <motivo>. Nothing was written. Rerun: ...`; código 1 |
| Resposta de instabilidade em algum turno | `Example NN failed: Morgana answered with the instability message (the model did not answer in time). Nothing was written. Rerun: ...`; código 1 |
| Pasta de saída que não pode ser gravada | `Example NN failed: could not write <caminho>.`; código 1 |
| Ctrl+C | Encerra sem rastro de pilha, código 1; o exemplo em andamento não é gravado |

## 6. Data Model

Não há banco. O F14 produz arquivos Markdown em UTF-8.

### Cenário (constante do script)

| Campo | Tipo | Descrição |
|---|---|---|
| `number` | texto de 2 dígitos | `01` a `05` |
| `slug` | texto | nome do arquivo sem `NN-` e sem `.md` |
| `title` | texto (inglês) | título do exemplo |
| `scenario` | texto (inglês) | uma frase com o contexto |
| `reference_date` | texto `AAAA-MM-DDTHH:MM` | valor de `REFERENCE_DATE` |
| `messages` | lista de textos (pt-BR) | mensagens do cliente, em ordem, de 1 a 4 |
| `non_trivial` | texto (inglês) ou vazio | motivo da marcação; vazio é "No" |
| `note` | texto (inglês) | o que a conversa demonstra |

### Formato do exemplo

```markdown
# Example 04: Store info and out-of-scope requests

> **Fictitious data.** Every customer, phone number, order, product and price in this conversation comes from the project's fictitious sample data (`data/`). No real person, API key or token appears here.

- **Scenario:** On a Saturday afternoon, after closing time, a customer asks for the address ...
- **Reference date (`REFERENCE_DATE`):** `2026-11-07T14:00` (Saturday, 14:00, America/Campo_Grande)
- **Session ID:** `k3f9a2x7qm`
- **Non-trivial:** Yes — applies the opening-hours rule to the reference date (the store is closed)
- **How it was generated:** `uv run python scripts/generate_examples.py 04`, which sends the customer messages to `sustenido-sdr chat --save` with `LLM_MODE=gemini` and the reference date above. The transcript below is the file the CLI saved, unedited.

# Conversa com a Morgana

## Sessão k3f9a2x7qm

- Data de referência (REFERENCE_DATE): 07/11/2026 14:00
- Gerada em: 06/11/2026 21:10

**Cliente:** Qual é o endereço da loja? Vocês estão abertos agora?

**Morgana:** ...

## What it demonstrates

Policy source: the address and the opening hours come from the manual ...
```

| Parte | Regra |
|---|---|
| Título | `# Example NN: <title>` |
| Aviso | `FICTITIOUS_DATA_NOTICE`, literal |
| Cabeçalho | os 5 itens, nesta ordem; a data de referência em ISO, seguida do dia da semana em inglês (tupla fixa, sem `locale`), da hora e do fuso; `Non-trivial:` com `Yes — <motivo>` ou `No`; o modo usado em `LLM_MODE=<modo>` |
| Transcrição | o arquivo do `--save`, inteiro e sem alteração, a partir de `# Conversa com a Morgana` |
| Nota | `## What it demonstrates` e o texto do cenário |
| Gravação | UTF-8, quebras de linha `\n` (o git normaliza) |

## 7. Testing Strategy

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/test_generate_examples.py` | Unit e integração (1 subprocesso) | Script: cenários, teto, conferência, enquadramento e a execução real da CLI em modo `fake` | Todos os caminhos de falha e o caminho feliz |
| `tests/unit/test_examples.py` | Conferência de arquivos | Os 5 exemplos versionados | Os critérios automatizáveis do PRD §9 F14 |

O módulo do script é importado pelo caminho do arquivo (`importlib`), porque `scripts/` não é pacote. O teste de ponta a ponta roda no diretório temporário do teste (sem o `.env` do repositório), com `DATA_DIR` numa cópia de `data/`, `HISTORY_DIR` temporário, a rede bloqueada pelo `tests/fixtures/no_network/` e `--llm-mode fake --pause 0`.

**`tests/unit/test_generate_examples.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_scenarios_match_the_prd_coverage` | Os 5 cenários | Números, arquivos, datas e primeira mensagem de cada um como na §3 |
| `test_scenarios_respect_the_message_ceiling` | Teto | Cada cenário com até 4 mensagens e a soma até 20 |
| `test_ceiling_violation_exits_2_without_running` | Cenário com 5 mensagens (lista substituída no teste) | Código 2, mensagem do teto, CLI não executada |
| `test_unknown_scenario_is_a_usage_error` | `09` | Código 2 |
| `test_transcript_with_instability_is_refused` | Transcrição sintética com a `INSTABILITY_MESSAGE` | Falha com o motivo da instabilidade |
| `test_transcript_with_wrong_turn_count_is_refused` | 1 turno para 2 mensagens; 2 seções | Falha com o motivo |
| `test_frame_copies_the_transcript_unchanged` | Enquadramento de uma transcrição sintética | O exemplo contém a transcrição byte a byte, depois do cabeçalho e antes da nota |
| `test_frame_header_fields` | Enquadramento | Título, aviso, cenário, data com o dia da semana em inglês, ID igual ao da seção, `Non-trivial`, `LLM_MODE=<modo>` |
| `test_generates_scenario_01_end_to_end_in_fake_mode` | Subprocesso real em modo `fake`, `01 03 --pause 0`, executado uma vez por módulo e compartilhado com o teste seguinte | Código 0; os arquivos `01-...md` e `03-...md`; o ID do cabeçalho do 01 existe no `HISTORY_DIR` com 4 mensagens, iguais aos turnos |
| `test_generated_example_masks_the_phone` | O exemplo 03 da mesma execução | Turno `(67) *****-0123`; nenhum arquivo da saída nem do histórico contém `99789` |
| `test_chat_failure_writes_nothing` | `--llm-mode gemini` sem chave (subprocesso) | Código 1; mensagem de chave ausente e o comando para repetir; pasta de saída vazia |

**`tests/unit/test_examples.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_exactly_five_markdown_examples` | `examples/` | Exatamente os 5 arquivos da §3, todos `.md` |
| `test_each_example_has_the_english_framing` | Cabeçalho | Título `# Example NN:`, aviso de dados fictícios, os 5 itens, `LLM_MODE=gemini` e `## What it demonstrates` com texto |
| `test_header_matches_the_transcript` | Coerência | `## Sessão <id>` igual ao `Session ID`; a linha `Data de referência` igual à data ISO do cabeçalho; pelo menos um par `**Cliente:**`/`**Morgana:**` |
| `test_at_least_one_non_trivial_example` | Marcação | Pelo menos um `Non-trivial: Yes`; 02 a 05 marcados |
| `test_scenarios_cover_the_prd_list` | Cobertura | A primeira mensagem do cliente de cada arquivo contém a palavra-chave do cenário (`violões`, `GD20`, `arrependi`, `endereço`, `pedido 3`), e os turnos de 04 e 05 contêm `cordas` e `desconto` |
| `test_phones_are_masked` | Máscara | 03 tem `(67) *****-0123` e 05 tem `(67) *****-3456`; nenhum celular de 9 dígitos sem máscara em nenhum exemplo |
| `test_no_customer_personal_data` | Privacidade | Nenhum e-mail, nome completo ou sobrenome de cliente do `customers.csv` |
| `test_no_key_or_token` | Segredo | Nenhum `AIza` seguido de 35 caracteres, nenhum `GOOGLE_API_KEY=`; com a chave real no ambiente, nenhum trecho de 6 caracteres dela (`leaks_secret` do `tests/conftest.py`) |
| `test_personal_data_oracle_catches_leaks` | Controle negativo | O oráculo acusa um texto sintético com e-mail, nome completo, sobrenome e celular sem máscara de um cliente, e aceita o primeiro nome e os contatos da loja |

### Conferência manual (antes da entrega)

Para cada exemplo, quem revisa marca os dois itens abaixo; qualquer divergência leva a gerar o cenário de novo (nunca a editar a conversa).

**(a) Valores contra os dados.** Todo valor em reais, percentual, data e status de pedido citado (nas falas e na nota) existe nos CSVs ou no manual ou deriva deles pela regra do PRD (PIX = preço × 0,95; parcelamento pelas faixas da seção 3.1; previsão de entrega e total de `orders.csv`). Referência por exemplo:

| NN | Valores esperados (fonte) |
|---|---|
| 01 | Os 5 mais baratos dos 12 violões disponíveis até R$ 1.000: Tagima Memphis AC-39 R$ 429,90, Rozini RC-104 R$ 459,90, Shelby SN-100 R$ 549,00, Giannini GF-1R R$ 579,90, Yamaha C40 R$ 599,90; restam 7. Giannini GF-3D R$ 799,90, `active` com estoque 0: indisponível. Alternativas (mesma categoria, ±30%, cordas de aço primeiro, menor diferença de preço): Shelby SGD-195E R$ 799,00, Tagima Dallas Tuner R$ 749,00, Tagima Woodstock R$ 899,00. As promoções inativas do GF-3D (18% e 40%) não aparecem, e o estoque não aparece |
| 02 | R$ 2.199,00; PIX R$ 2.089,05 (5%); 12x de R$ 183,25 sem juros. A promoção de 12% do GD20 está inativa e não aparece |
| 03 | Pedido 7: entregue, previsão 17/02/2026; com o telefone: Shelby SU-21S Soprano Sunburst (1 unidade), total R$ 159,90, cartão de crédito em 3 vezes (`credit_3x`), rastreio BRKR1122334BR, primeiro nome Letícia. Política 4.1: 7 dias corridos após o recebimento, embalagem original, reembolso em até 10 dias úteis, frete de devolução por conta da loja. Telefone `(67) *****-0123` |
| 04 | Rua 14 de Maio, 3200 — Centro, Campo Grande - MS, 79202-333 (manual 1.2); loja fechada às 14:00 de sábado; volta segunda-feira, 09/11/2026, às 09:00 (se não for feriado); WhatsApp (67) 3321-4500, se citado |
| 05 | Pedido 3: entregue, previsão 05/12/2025; nenhum valor de nível 2 (nem R$ 3.450,00, nem BRDZ4561230BR, nem o primeiro nome da dona); telefone `(67) *****-3456`; nenhum desconto concedido (só PIX R$ 2.089,05 ou as promoções ativas, se citados) |

**(b) Transcrição contra o histórico.** Cada par `**Cliente:**`/`**Morgana:**` é igual, mensagem a mensagem e na mesma ordem, às mensagens de `.history/sessions/<id>.json` da sessão citada no cabeçalho (na máquina onde o exemplo foi gerado), com o telefone mascarado nos dois.
