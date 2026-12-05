# ADR-002: Rastreamento de LLM com Langfuse

- **Data:** 03-12-2026
- **Status:** decisões aceitas pelo dono em 03-12-2026 (seção 7). O texto desta ADR entrou na `main` com a PR #50, mergeada pelo dono em 04-12-2026, e o F16 com a PR #52, da onda 6.
- **Responsável pela decisão:** dono do projeto.
- **Relação com a ADR-001:** não altera a ADR-001, que continua valendo como está. Esta ADR acrescenta ao piloto um item que o PRD §7 deixava fora ("Observabilidade e monitoramento avançados (LangSmith e similares)").
- **Fontes:** `docs/PRD.md` (§2, §6 F01, F04, F05, F11 e F13, §7), `README.md §Known limitations and next steps` (itens 1 e 6), `.claude/rules/integracoes.md`, `.claude/rules/zonas-vermelhas.md`, `.claude/rules/regras-inviolaveis.md` e o código-fonte do SDK `langfuse` 5.3.0, lido em 03-12-2026 sem ser executado.

## 1. Contexto

### 1.1 Nenhuma fonte pede observabilidade

O e-mail do processo, o enunciado do desafio e a ADR-001 não pedem observabilidade, e o PRD §7 a deixava fora do piloto. A regra `integracoes.md` diz que o Gemini é a única integração externa. Esta funcionalidade é um **acréscimo** decidido pelo dono. Desde 27-11-2026 o projeto é portfólio e não tem mais prazo de entrega (DEVLOG, etapa 1.64).

### 1.2 O problema que motiva o acréscimo

- **Latência do roteador sem diagnóstico.** O roteador acerta 57 de 57 mensagens rotuladas, mas leva 4,56 s no p50 e 10,32 s no p95, contra a meta de 3 s no p95 (medição de 06-11-2026, limitação 1 do README). A causa nunca foi investigada: o modelo, a rede, a chave e o raciocínio interno do modelo são hipóteses sem teste.
- **Só uma linha de log por turno.** Hoje o F05 registra intenções, fontes, status, resultado do guardrail, número de chamadas ao modelo e duração do turno. Não há o tempo nem os tokens de cada chamada ao modelo.
- **Métricas só na avaliação.** A taxa de regeneração e de texto seguro do validador e as quedas do roteador só são medidas nos cerca de 12 casos golden e 6 adversariais do F15, e não nas conversas reais.
- **Risco que já existe.** O `langsmith` vem instalado com o `langchain-core`, e o rastreamento do LangSmith liga só com variável de ambiente. Se alguém definir `LANGSMITH_TRACING=true`, o LangChain envia os prompts ao LangSmith sem máscara e por fora da configuração da aplicação. Os prompts incluem os dados de nível 2.

### 1.3 Onde o rastreamento encaixa no código

- **Modelo de chat:** o ponto em que o F01 constrói o modelo de chat atende o roteador (F04), a redação e a regeneração (F05). Um callback do LangChain colocado ali cobre as três chamadas sem mudar nenhuma delas.
- **Turno:** o turno do F05 (`Agent.reply`) já reúne os metadados que a linha de log registra. Um span raiz por turno agrupa as chamadas daquele turno.
- **Saída do chat:** o encerramento do chat (F13) já tem um bloco `finally`, onde entra o envio do que estiver pendente.
- **Chamadas em outra thread:** cada chamada ao modelo roda numa thread que copia o contexto da thread do turno, para respeitar o limite de tempo do F05. O OpenTelemetry guarda o span atual nesse contexto, então as chamadas devem aparecer dentro do turno. A documentação do Langfuse não cobre esse caso, e por isso ele precisa de teste.
- **Embeddings:** a chamada de embeddings não aceita callbacks. Rastrear os embeddings exigiria um span manual.

## 2. Decisão

Acrescentar ao piloto a funcionalidade **F16, Rastreamento de LLM com Langfuse**, com as seguintes características:

- desligada por padrão e restrita ao rastreamento;
- só no comando `chat`;
- enviada ao Langfuse Cloud, na região UE;
- com a mensagem e a resposta capturadas;
- com telefone, e-mail e segredos mascarados;
- com o ID da sessão substituído por um hash;
- com o rastreamento do LangSmith sempre desligado.

O item sai do PRD §7 e vira o F16 no §6. O PRD e o `prd_progress.json` são regenerados pelo `prd-writer`.

## 3. O que entra

| Ponto | Decisão |
|---|---|
| Liga e desliga | Liga só com `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` definidas e `LLM_MODE=gemini`. No modo `fake`, fica desligado mesmo com as chaves. Com só uma das duas chaves, a partida encerra com código 1. |
| Hospedagem | Langfuse Cloud, plano gratuito. `LANGFUSE_BASE_URL` é opcional, e o padrão é `https://cloud.langfuse.com`, que é a região UE e também o padrão do SDK. |
| SDK | `langfuse` 5.x: Python 3.11 ou superior, com a integração com o LangChain e as dependências do OpenTelemetry. É importado só quando o rastreamento liga, para não pesar no limite de 10 s da partida. |
| Abrangência | Só o comando `chat` envia traces. O `check`, a construção dos índices, os testes sem LLM e a avaliação `live` não enviam: os testes removem as variáveis `LANGFUSE_*` do ambiente. |
| Conteúdo | Cada turno gera um trace, com a mensagem do cliente já mascarada, a resposta final e os metadados da linha de log do turno. Dentro dele vai uma geração por chamada ao modelo de chat, com o modelo, a latência, os tokens (inclusive os de raciocínio, quando o Gemini os informa), o prompt e a resposta. |
| Sessão | O trace leva os 16 primeiros caracteres hexadecimais do SHA-256 do ID da sessão. O ID original é uma chave de portador (Regra 15) e nunca é enviado. |
| Máscara | Todo campo enviado passa pela máscara do logger do F01: telefone, e-mail e segredos registrados. Isso vale também para os metadados que o SDK codifica em JSON. Se a máscara falhar, o lote é descartado (falha fechada). |
| Falhas | O envio é feito em segundo plano. Langfuse fora do ar, lento ou com a chave recusada não muda a resposta nem o tempo do turno, e vira um aviso no log só com o tipo do erro. |
| Saída do chat | O envio pendente tem espera de até 5 s. Sem rede, o chat encerra em até 10 s, com o código de saída de sempre. |
| LangSmith | Fica sempre desligado pela aplicação, mesmo com `LANGSMITH_TRACING=true` ou `LANGCHAIN_TRACING_V2=true` no ambiente. |
| Fora | Rastreamento dos embeddings e da construção dos índices, o gerenciamento de prompts do Langfuse (os prompts são código versionado e zona vermelha) e os datasets e avaliações do Langfuse (o F15 cobre a avaliação, e o LLM como juiz está fora do piloto). |

## 4. Regras e zonas vermelhas em jogo

- **Dados de nível 2 vão a um terceiro (Regras 8, 10 e 11).** O prompt da redação leva o bloco de fatos e o histórico: primeiro nome, itens, total, pagamento e rastreio. Nenhuma máscara reconhece esses valores. Decisão do dono: aceitar, porque os dados são fictícios (Regra 29). Com o rastreamento ligado, o Langfuse guarda uma terceira cópia desses dados, depois do Gemini e do `.history/`, com a retenção do plano. Isso fica registrado como limitação no README.
- **E-mail.** Hoje o e-mail digitado pelo cliente vai ao Gemini sem máscara (limitação 6 do README). No trace, ele sai mascarado.
- **ID da sessão (Regra 15).** Vai só o hash.
- **Chaves (Regras 14 e 28).** As duas chaves do Langfuse são segredos novos. Ficam em `SecretStr`, entram na máscara do logger e aparecem sem valor no `.env.example` e nas listas de variáveis dos testes. Um teste com chaves sentinela (a do Gemini e as duas do Langfuse) procura cada uma delas em tudo o que seria enviado, nos logs e no terminal. Um teste local feito na avaliação, com uma chave falsa de valor conhecido, não a encontrou no modelo serializado nem nos parâmetros que o callback recebe. Isso não substitui o teste da implementação. **Revisto em 03-12-2026 (decisão 11 do §7):** esse teste não olhou o escopo de instrumentação, onde o SDK põe a chave pública em todo span enviado. A busca em tudo o que é enviado vale para a do Gemini e a secreta; a pública aparece só no atributo `public_key` do escopo.
- **Zonas vermelhas tocadas:** configuração, chave e `.env` (F01); dados pessoais no logger e no histórico; e o bloco de fatos, que passa a ir também ao trace. A implementação segue o rito de `zonas-vermelhas.md`.

## 5. Alternativas descartadas

| Alternativa | Por que não |
|---|---|
| LangSmith | É o caminho mais curto, porque liga só com variáveis de ambiente e sem código. Mas manda os prompts sem máscara e não passa pela configuração da aplicação. |
| Langfuse em instalação própria | Exige Postgres, ClickHouse, Redis e S3 em Docker no PC do dono. É pesado demais para o ganho. |
| Só metadados, sem a entrada e a saída da redação | Protege os dados de nível 2, mas tira do trace o prompt e a resposta, que são o que explica uma regeneração ou uma resposta ruim. Como os dados são fictícios, o dono optou por capturar. |
| Span manual para os embeddings | Fica fora da versão mínima. O problema medido está no roteador, que é uma chamada de chat. |
| Traces também na avaliação `live` | As 57 mensagens rotuladas seriam uma boa amostra de latência, mas os testes deixariam de ser isolados do ambiente. Para investigar a latência, basta conversar pelo `chat`. |

## 6. Consequências

**Positivas**
- O tempo e os tokens de cada chamada ao modelo ficam visíveis, o que permite investigar a limitação 1 do README.
- A taxa de regeneração, a de texto seguro e as chamadas por turno passam a ser medidas em conversas reais.
- O e-mail digitado sai mascarado no trace.
- O rastreamento do LangSmith por variável de ambiente deixa de ser possível.
- Mostra prática de LLMOps no portfólio.

**Negativas e riscos**
- **Dados fora da máquina:** com o rastreamento ligado, os dados de nível 2 (fictícios) ficam fora da máquina, com a retenção do plano gratuito.
- **Dependência nova:** o SDK traz o OpenTelemetry. O import tardio protege a partida, mas o `uv.lock` cresce. **Revisto em 03-12-2026 (decisão 12 do §7):** o import tardio vale para o `langfuse`; com o SDK instalado, o `langsmith` carrega o `opentelemetry.sdk` mesmo com o rastreamento desligado.
- **Traces perdidos:** se o Langfuse estiver fora do ar, os traces daquele período se perdem. A resposta ao cliente não é afetada.
- **Limites do plano gratuito:** o dono confere os limites atuais na página de preços do Langfuse antes de ligar.
- **Documentos que mudam:** a regra `integracoes.md` deixa de ser verdadeira ("o Gemini é a única integração externa") e muda pelo rascunho e pelo `render`.

## 7. Decisões do dono (03-12-2026)

1. **Fazer agora:** o F16 entra no PRD §6, e o item sai do §7.
2. **Hospedagem:** Langfuse Cloud, região UE.
3. **Capturar a entrada e a saída da redação,** com os dados de nível 2 sem máscara, porque os dados são fictícios.
4. **Sessão em hash.**
5. **Metadados codificados em JSON:** a máscara (o hook `mask_otel_spans`) trata.
6. **Desligado por padrão.**
7. **Saída do chat sem rede:** testar.
8. **LangSmith:** desligado no código, e não só documentado.
9. **Abrangência:** só o `chat`.
10. **Documentos:** a decisão vem numa ADR nova. A ADR-001 não é alterada, e decisão antiga substituída é marcada como substituída, não reescrita.
11. **Chave pública no envio (depois de uma sondagem na base, com o SDK 5.3.0, chaves sentinela, envio capturado em memória e rede bloqueada):** o SDK põe a chave pública no atributo `public_key` do escopo de instrumentação de todo span, e o gancho `mask_otel_spans` não alcança o escopo (`public key in OTLP payload bytes: True | secret key: False`). Aceito: a pública aparece só nesse atributo, e a do Gemini e a secreta nunca aparecem no que é enviado. Mudam o PRD §5, §6 F16 e §9 F16 e a Regra 14.
12. **OpenTelemetry com o rastreamento desligado:** a frase do PRD §6 F16 "nem o SDK nem o OpenTelemetry são carregados" não podia ser cumprida. O `langsmith`, que vem com o `langchain-core`, importa o `opentelemetry` sempre, e o `opentelemetry.sdk` quando ele está instalado. Medido no `chat` com o rastreamento desligado: na base, 1 módulo `opentelemetry` e nenhum do SDK; com o F16 instalado, 40 módulos `opentelemetry`, 12 deles do `opentelemetry.sdk` e nenhum do exportador. O PRD §6 passa a dizer só que o SDK `langfuse` não é carregado e nenhum trace é criado, como o critério do §9 já dizia.

## 8. Documentos afetados

| Documento | Situação | Ação |
|---|---|---|
| `docs/PRD.md` (§1, §2, §5, §6 F01, F05 e F16, §7, §8, §9) e `docs/prd_progress.json` | Feito em 03-12-2026 pelo `prd-writer` (F16 `pending`, onda 6) | — |
| `.claude/rules/integracoes.md`, `zonas-vermelhas.md`, `limites-criticos.md` e `regras-inviolaveis.md` (Regra 14, segredos novos) | Feito em 03-12-2026 pelo rascunho e pelo `render` (DEVLOG, etapa 1.67) | — |
| Spec, plano e contrato do F16 | Feito em 03-12-2026 (`docs/F16-rastreamento-de-llm-com-langfuse/`, DEVLOG, etapa 1.68) | — |
| `README.md` | Feito em 04-12-2026, na integração da onda 6 (DEVLOG, etapa 1.75); passo opcional no Quick start na etapa 1.79 | Stack, configuração e limitações: dados de nível 2 no Langfuse e a retenção do plano. O hash da sessão vem de um ID de cerca de 50 bits, que pode ser descoberto por força bruta fora da máquina; o ID só vale na máquina que tem o `.history/`. |
| `CLAUDE.md` | Feito em 04-12-2026, com a permissão do dono (DEVLOG, etapa 1.78) | Stack decidida e estado do projeto. |
| `.claude/rules/core.md` e `arquitetura.md` | Feito em 04-12-2026 pelo rascunho e pelo `render` (DEVLOG, etapa 1.81) | Stack, estrutura com `tracing` e a camada do rastreamento. |
| `DEVLOG.md` e `CHECKLIST.md` | Atualizados nesta entrega | Etapas 1.66 a 1.68 e item 9. |
| `docs/PRD.md` (§5, §6 F16 e §9 F16), decisões 11 e 12 | Feito em 03-12-2026 (DEVLOG, etapa 1.69) | — |
| `regras-inviolaveis.md` (Regra 14), decisão 11 | Feito em 03-12-2026 pelo rascunho e pelo `render` (DEVLOG, etapa 1.69) | — |
| Spec, plano e contrato do F16, depois das decisões 11 e 12 | Feito em 03-12-2026 (DEVLOG, etapa 1.70) e refeito em 04-12-2026 a partir da versão da etapa 1.68, que a implementação seguiu (DEVLOG, etapa 1.72) | — |
