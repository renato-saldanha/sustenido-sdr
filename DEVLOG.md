# DEVLOG

Registro curto das decisões e passos do projeto, incluindo o uso de assistentes de código.
Uma entrada por etapa relevante. O resumo curado está na seção "Uso de assistentes de código" do [README](README.md).

Formato de cada entrada:

- **O que fiz:** ação concreta (e qual ferramenta/skill, se houve)
- **Por quê:** a decisão ou o problema que motivou
- **Resultado / ajuste:** o que saiu da IA, o que eu corrigi ou descartei
- **Commit:** hash ou mensagem

---

## 31-10-2026

### 1.1 Leitura e organização do desafio
- **O que fiz:** li `docs/desafio_tecnico_ai_eng_artefact.pdf` e pedi ao Claude Code para extrair os requisitos e entregáveis.
- **Por quê:** entender e alinhar o escopo antes de escrever qualquer código.
- **Resultado / ajuste:** checklist de entregáveis: repositório público com histórico real de commits, README (setup, justificativas, limitações, uso de IA) e de 3 a 5 conversas de exemplo, sendo ao menos uma não trivial.
- **Commit:** `d6870e2` (mesmo commit da 1.2)

### 1.2 Inicialização do repositório
- **O que fiz:** criei o `README.md` e o `DEVLOG.md` na raiz com a skill `init-docs`, que já fazia parte do meu workflow.
- **Por quê:** documentar o workflow desde o início, já que o desafio pede o uso de assistentes de código e um histórico com progresso real, e manter a documentação padronizada.
- **Resultado / ajuste:** `README.md` e `DEVLOG.md` na raiz com seções fixas (decisões, suposições, limitações, uso de assistentes).
- **Commit:** `d6870e2`

### 1.3 Checklist de entregáveis
- **O que fiz:** gerei o `CHECKLIST.md` com a skill `init-docs`, a partir dos materiais do projeto (os entregáveis do PDF do desafio).
- **Por quê:** ter os entregáveis numa lista única e ordenada, para acompanhar o progresso e não deixar nenhum requisito do desafio de fora.
- **Resultado / ajuste:** `CHECKLIST.md` na raiz com 8 entregáveis em ordem de execução (critério e origem de cada um) e a seção "Antes da entrega".
- **Commit:** `d6870e2`

### 1.4 CLAUDE.md e revisão de consistência dos documentos
- **O que fiz:** rodei o `/init` com a descrição do projeto (stack, persona, escopo e persistência) para gerar o `CLAUDE.md`, e pedi uma revisão de consistência entre `README.md`, `DEVLOG.md`, `CHECKLIST.md` e `CLAUDE.md` antes de criar o repositório.
- **Por quê:** o repositório ainda não tinha código, então o `CLAUDE.md` registra as decisões de stack e os pontos dos dados que exigem tratamento. A revisão evita que os documentos entrem no primeiro commit contradizendo uns aos outros.
- **Resultado / ajuste:** corrigi a contagem de entregáveis (8), tirei do `CHECKLIST.md` a afirmação de que o `CLAUDE.md` sairia do PRD, removi referências a projetos externos, e preenchi as decisões técnicas no DEVLOG e no README. O PDF de políticas volta para `data/`.
- **Commit:** `d6870e2`, `6b8dff6` e `244c68c` (PR #1)

### 1.5 PRD do agente
- **O que fiz:** rodei o `/prd-writer` lendo o repositório inteiro (enunciado, manual de políticas, CSVs, README, DEVLOG, CHECKLIST e CLAUDE.md) e respondi a entrevista. Gerei `docs/PRD.md` e `docs/prd_progress.json`: 15 funcionalidades em 7 ondas.
- **Por quê:** o PRD alimenta o `spec-writer`, o `/init-claude-rules` e o `/implement-and-evaluate`, e antes de qualquer código precisava ter as decisões e as ambiguidades dos materiais resolvidas.
- **Resultado / ajuste:** o recorte ficou em agente, conversas de exemplo e avaliação automatizada. README, DEVLOG, repositório e envio ficam no CHECKLIST, porque o pipeline não consegue verificá-los e eles têm texto meu (a decisão está na tabela abaixo). Também conferi os números do PRD (preços, PIX, parcelas, promoções, pedidos) contra os CSVs. Uma revisão independente com um agente Opus, só de leitura, apontou 36 achados (3 altos, 16 médios e 17 baixos). Conferi os pontos factuais contra os CSVs e o manual e reescrevi o PRD: 22 linhas de itens (e não 21), horários de teste que caíam no feriado de Finados (02/11/2026), dependências de F01 que faltavam na tabela, alternativas que olham o tipo de corda além do preço, filtro de privacidade que bloquearia "Campo Grande" e "7 dias", telefone mascarado antes de ir ao modelo e ao disco, contador de tentativas também por pedido, só IDs de sessão emitidos pelo servidor e identificadores de código em inglês, como manda o CLAUDE.md. Ver também "Onde a IA errou".
- **Commit:** `adeebab`

### 1.6 Modelo por papel nas skills de documentação
- **O que fiz:** percebi que o PRD tinha sido escrito em Sonnet, porque o `prd-writer` não fixava modelo, e pedi o balanceamento. Fixei `model: opus` no `prd-writer`, no `spec-writer` e no `init-claude-rules`, e o batch do `spec-writer` agora despacha os subagentes com `model: opus`. Implementação, avaliação, correção e conflitos de merge continuam em Sonnet, como no `implement-and-evaluate`.
- **Por quê:** PRD, spec, plano, contrato e regras são o único material que os subagentes Sonnet leem. Uma lacuna ali se propaga para a implementação e a avaliação, e o volume de tokens dessas etapas é pequeno perto do da implementação.
- **Resultado / ajuste:** o `model:` do frontmatter vale a partir da próxima sessão. Os revisores (`revisor-de-pr` e outros) continuam `inherit` nos templates, e a decisão sobre usá-los em Opus fica para o `/init-claude-rules`. Um revisor independente antes do push foi considerado como hook em `settings.json` e fica para depois que o agente existir.
- **Commit:** `e20dfe9`

### 1.7 `.claude/` fora do repositório
- **O que fiz:** tirei o `.claude/` do rastreamento do Git (`git rm --cached`) e coloquei no `.gitignore`. Os arquivos continuam na minha máquina.
- **Por quê:** o enunciado pede que eu explique qual ferramenta usei e como, mas não pede as skills. Elas são material meu, reaproveitado em outros projetos, e prefiro não publicá-las.
- **Resultado / ajuste:** o repositório é público e o `.claude/` já estava na `main` desde o primeiro commit, então o conteúdo antigo continua no histórico e deve ser tratado como exposto. Reescrever o histórico (`filter-repo` e force-push) foi descartado, porque o enunciado pede histórico real de commits e as PRs #1 a #4 perderiam o vínculo com os commits. O workflow segue descrito no README e neste DEVLOG. O CLAUDE.md ainda tem a seção "Workflow de IA em `.claude/`", que continua válida na minha máquina; ajustá-la depende da minha decisão.
- **Commit:** `593a5aa`

### 1.8 Volta ao repositório original
- **O que fiz:** depois da 1.7, cheguei a recriar o repositório no GitHub com o mesmo nome, publicando os commits sem o `.claude/`, e renomeei o original para `sustenido-sdr-antigo`, privado. Voltei atrás: renomeei o original de volta para `sustenido-sdr` e o deixei público, e renomeei o recriado para `sustenido-sdr-recriado`, a ser apagado por mim. O `origin` local aponta de novo para o original.
- **Por quê:** a recriação reescreveu todos os hashes. As PRs #1 a #3 e a PR #4 aberta perdiam o vínculo com os commits, e os hashes registrados neste DEVLOG deixavam de bater com o histórico publicado. O enunciado pede histórico real de commits com PRs, e a 1.7 já tinha descartado reescrever o histórico pelo mesmo motivo. Eu tinha contradito minha própria decisão.
- **Resultado / ajuste:** vale o que a 1.7 decidiu. O `.claude/` sai do código atual pela PR #4 (commit `593a5aa`), mas continua no histórico antigo da `main` e deve ser tratado como exposto. Conferi antes de tornar o repositório público que o `.claude/` não tem chave nem token, e que o único arquivo `.env*` do histórico é o `.env.example`. A recriação ficou só como cópia sem o `.claude/`, e as entradas 1.7 e 1.8 do DEVLOG do recriado não valem.
- **Commit:** `615d72f`

## 01-11-2026

### 1.9 Regras e agentes do projeto (`.claude/rules/` e `.claude/agents/`)
- **O que fiz:** rodei o `/init-claude-rules` sobre o `docs/PRD.md`. Saíram 11 regras e 8 agentes revisores (somente leitura, exceto o `escritor-de-testes`, que só escreve em pasta de teste), com 16 regras de domínio, cada uma citando a seção do PRD de origem. Os arquivos ficam em `.claude/`, fora do Git (etapa 1.7).
- **Por quê:** os subagentes da implementação só leem o que está escrito, então as restrições do domínio (dados pessoais, preço, disponibilidade, escopo, validador anti-alucinação) precisam estar em regras carregadas sempre, e não só no PRD.
- **Resultado / ajuste:** a conferência das fontes foi feita por um agente independente, que lia só o trecho do PRD de cada regra. Na primeira rodada, 13 regras saíram sustentadas e 3 parciais (`fatos-consultados`, `promocao-ativa` e `sem-desconto`), porque diziam mais do que o trecho; reduzi o texto ou corrigi a fonte, e na segunda rodada as 3 saíram sustentadas. Nenhuma regra foi removida. É um julgamento de modelo, não prova: as 16 regras ainda precisam da minha revisão. Dois trechos fixos dos modelos contradiziam o PRD e foram ajustados: nomes de teste em inglês (identificadores em inglês, F01) e datas pelo relógio da aplicação em America/Campo_Grande, em vez de UTC. O `verify` saiu com 0 erros e 6 avisos, todos de pastas que o PRD prevê e que ainda não existem.
- **Pendente, depois do F01:** três pontos nasceram provisórios porque ainda não há código. (1) Os comandos `ruff check . && pytest -m "not live"` e `pytest -m "not live"` são composição minha a partir do PRD (F01 cita pytest e ruff, F15 cita o marcador `live`); o PRD não traz a linha literal, e quem fixa o comando é o `pyproject.toml`. (2) A pasta de testes `tests/` é suposição, o PRD não a nomeia nem diz onde ficam os casos golden e adversariais; hoje a regra de testes cobre `eval/**`, mas o `escritor-de-testes` só escreve em `tests/`. (3) Os caminhos das regras de arquitetura, dados, IA e integrações usam `**/*.py` e devem ser estreitados para o pacote real. A spec do F01 deve fixar o nome do pacote, a pasta de testes, o lugar dos casos do F15, o marcador `live` e um alvo único de verificação.
- **Como atualizar (não editar `.claude/rules/` à mão):** o `.claude/init-claude-rules.manifest.json` guarda o hash do que a skill escreveu, e arquivo editado à mão vira conflito (exit 3). O caminho certo é: (1) copiar `.claude/.init-claude-rules-last-stage/` para `.claude/.init-claude-rules-stage/`; (2) editar os arquivos do rascunho (`flags.json` para os comandos, `rules/core.md`, `rules/testes.md`, `agents/escritor-de-testes.md` e os `paths:` de `arquitetura`, `dados`, `ia-e-prompts` e `integracoes`); (3) rodar `render --dry-run`, depois `render`, depois `verify`; (4) mover o rascunho de volta para `last-stage`. Os comandos exatos, a tabela do que ajustar e o tratamento de conflito estão em `.claude/COMO-ATUALIZAR-REGRAS.md`, local por estar em `.claude/`.
- **Ajuste depois da geração:** reforcei a regra de processo `docs-no-ciclo` (sempre carregada) para exigir, antes de dar uma entrega como pronta, a conferência de `README.md`, `DEVLOG.md`, `CHECKLIST.md`, de cada arquivo de `docs/` (os documentos novos entram na lista quando existirem) e de `.claude/`, informando quais foram atualizados e quais não precisavam. O `revisor-de-documentacao` ganhou um item de inventário para cobrar isso. Foi feito pelo rascunho, com `render` e `verify` sem erro.
- **Revisão do `convencoes-python`:** conferi a regra contra o PRD e testei na minha máquina. Corrigi seis pontos pelo rascunho: (1) o Windows não traz o banco de fusos e `ZoneInfo("America/Campo_Grande")` falhou aqui, então a regra exige `tzdata` nas dependências; (2) `Decimal(87.475)` arredonda para 87,47 e `Decimal("87.475")` para 87,48, e o pandas lê os preços como `float64`, então os preços do CSV são lidos como texto; (3) docstrings, comentários e logs ficam em inglês, como o `CLAUDE.md` já dizia (o modelo da skill os mandava para pt-BR, e o mesmo erro estava em `testes` e `escritor-de-testes`); (4) `print` é permitido na CLI e nas linhas de verificação da partida; (5) datas puras dos dados (`order_date`, `estimated_delivery`) ficam sem fuso; (6) arquivo de lock só se houver ferramenta de lock. Eu tinha pedido o Context7 para essa revisão, mas ele não estava conectado à sessão, então a conferência foi contra o PRD e testes reais, sem consulta à documentação das bibliotecas.
- **README:** ganhou uma tabela com o resumo de cada regra criada, já que `.claude/` fica fora do repositório.
- **CLAUDE.md:** com minha permissão, ganhou a subseção "Regras e agentes" e perdeu a frase desatualizada que dizia que o PRD e as regras ainda não existiam. O Claude Code descobre as regras sozinho; a subseção só registra a numeração e como atualizá-las.
- **Commit:** `d5053df`

### 1.10 Tradução das descrições em inglês do PRD (§8)
- **O que fiz:** traduzi para pt-BR as descrições que sobraram em inglês na §8 do `docs/PRD.md`: o parágrafo de "Foundation Features", o de "Execution Waves", o texto da nota sobre funcionalidades de fundação e a legenda dos níveis de prioridade. Os títulos (`### Foundation Features`, `### Execution Waves`, `### Priority levels`), o rótulo `**Note:**`, o `Wave N` e o `None` da tabela ficaram em inglês.
- **Por quê:** o PRD é em pt-BR (`documentacao.md`), mas a `prd-writer` gera esses parágrafos como texto fixo em inglês. Conferi nas skills que `spec-writer` e `prd-writer` só leem os títulos e o formato `- **Wave N**: ...`, nunca o texto dos parágrafos nem a legenda de prioridade, então traduzir as descrições não quebra o fluxo. Traduzir os títulos exigiria mudar as skills junto.
- **Resultado / ajuste:** só documentação. Se o PRD for regenerado pela `prd-writer`, esses trechos voltam ao inglês, porque o texto fixo está no `SKILL.md`; nesse caso, traduzir de novo ou traduzir o modelo na skill (mudança em `.claude/`, não feita). O `README.md`, o `CHECKLIST.md` e o `prd_progress.json` não precisaram mudar.
- **Commit:** `495756f`

### 1.11 Spec, plano e contrato do F01
- **O que fiz:** rodei o `/spec-writer` para o F01 (Base do Projeto e Configuração) e gerei `docs/F01-base-do-projeto-e-configuracao/` com `spec.md`, `plan.md` e `contract.md`. Pedi que a spec fixasse o que as regras tinham deixado provisório: nome do pacote, pasta de testes, lugar dos casos golden e adversariais, marcador `live`, alvo único de verificação e `tzdata`. Também configurei um hook `SessionStart` em `.claude/` que me avisa para ajustar as regras quando o `pyproject.toml` existir e as regras ainda estiverem provisórias.
- **Por quê:** o F01 é a fundação e as ondas seguintes dependem dele. Fixar essas decisões na spec deixa o ajuste das regras, depois do merge, em copiar valores já decididos. As escolhas foram minhas, uma pergunta por vez: `uv` com `uv.lock` versionado, pacote `src/sustenido_sdr/`, `tests/` para o código de teste e `eval/cases/golden` e `eval/cases/adversarial` para os casos, `make check` como gate único (`ruff check`, `ruff format --check` e `pytest` sem LLM), pydantic-settings para a configuração, comando `sustenido-sdr check` e os modelos `gemini-2.5-flash` e `gemini-embedding-001`.
- **Resultado / ajuste:** o contrato tem 37 itens e cobre os 9 critérios de aceite do F01, conferidos por script contra o texto do PRD. Dois desvios do PRD, registrados na spec: o leitor de PDF sai do F01 e vai para o F03, porque a escolha da biblioteca depende dos testes de extração; e o tipo de fato `installments` foi acrescentado, porque o exemplo `12x` do próprio PRD não cabe nos 13 tipos listados. Os IDs dos modelos Gemini são os que a IA conhecia e ficam para eu conferir no Google AI Studio. Os valores definitivos estão na tabela "Convenções fixadas para o projeto" da §3 da spec. O hash fica em branco até o commit da etapa.
- **Commit:** `439d19b`

### 1.12 Implementação do F01
- **O que fiz:** rodei o `/implement-and-evaluate` para o F01, e a skill `implement-feature` seguiu o `plan.md` em 4 fases, uma por commit, com TDD (teste vermelho antes do código) e o `make check` verde antes de cada commit. A primeira tentativa foi interrompida depois do commit do esqueleto (`ea27599`), que foi mantido e conferido contra o Stage 1 e o contrato; faltavam só os testes de rastreio do `.env.example` e do `uv.lock` e de seleção do marcador `live` (REPO-ENVIRONMENT-01, REPO-TOOLING-01 e REPO-TOOLING-02), que entraram num commit próprio. Depois vieram o núcleo de configuração (configuração, relógio, contrato de fatos e logger com máscara), os provedores com as verificações de partida e o comando `sustenido-sdr check`, e esta documentação.
- **Por quê:** o F01 é a fundação das outras 14 funcionalidades: configuração única, relógio único, formas canônicas dos valores para o validador do F09, provedores trocáveis por dublês e a partida que falha fechada.
- **Resultado / ajuste:** 123 testes sem LLM verdes em cerca de 20 s, sem chave e sem rede (o subprocesso do `check` roda com a rede bloqueada por um `sitecustomize` de teste). Os 2 testes `live` passaram contra o Gemini real: chave válida aceita e chave sentinela recusada, sem a chave em nenhuma saída. Pontos que a spec não fixava e que decidi na implementação: (1) a validação da chave lê os metadados do modelo de chat (primeiro por `urllib`, com a chave no cabeçalho; na etapa 1.13 passou para o cliente do SDK do Gemini, ver abaixo), sem a chave em URL, erro ou log; (2) HTTP 400, 401 e 403 contam como chave recusada, 404 vira `Configuração inválida em GEMINI_CHAT_MODEL. Veja .env.example.`, e 429, 5xx, timeout e falta de rede viram a mensagem de "não consegui validar"; (3) CSV com o caractere U+FFFD também é ilegível, como manda a regra de dados; (4) o log sai no stderr, e as falhas conhecidas da partida são registradas em DEBUG, para o terminal mostrar só a mensagem; (5) cada verificação tem um orçamento, e a soma do F01 dá os 5 s, com a mensagem de erro inesperado se estourar; uma verificação registrada depois soma o próprio orçamento (`budget_seconds`), o que deixa espaço para os 30 s de dados e índices do F02 e do F03; (6) ajuda e erros de uso da CLI em português, com código 2 para comando inválido; (7) `LLM_MODE` e `LOG_LEVEL` aceitam maiúsculas e minúsculas. O timeout de 4 s vale por operação de rede e não cobre a resolução de DNS, que um DNS lento pode estourar (aí o orçamento de 5 s encerra a partida). Os comandos e a estrutura definitiva (`make check`, `uv run pytest`, pacote `src/sustenido_sdr/`, testes em `tests/`) foram para o `CLAUDE.md` com a minha permissão (etapa 1.13) e ainda precisam ir para as regras de `.claude/`, pelo rascunho e pelo `render`, depois do merge (etapa 1.9).
- **Commit:** `ea27599`, `bd70955`, `7f3cc8d`, `b259caf` e `107580f`.

### 1.13 Comandos no CLAUDE.md e separação das PRs
- **O que fiz:** com a permissão do dono, troquei no `CLAUDE.md` o aviso de que não havia código nem comandos pelo estado real (só o F01 implementado) e pela lista de comandos (`uv sync`, `make check`, `uv run pytest`, `pytest -m live`, `make format`, `uv run sustenido-sdr check`). Preenchi o hash da etapa 1.12. Separei o trabalho em duas PRs: a da especificação (`docs/spec-f01`, já publicada) e a da implementação (`feat/F01-base-do-projeto-e-configuracao`, empilhada sobre a primeira).
- **Por quê:** o `CLAUDE.md` guia as próximas sessões e dizia o contrário do repositório; e a revisão do F01 é de zona vermelha (configuração, chave e logger), então a implementação precisa de uma PR que só mostre o código.
- **Resultado / ajuste:** na revisão do dono, o logger só mascarava telefone, e-mail e chave nos handlers que usam o `MaskingFormatter`; um handler adicionado depois, com o formatter padrão, imprimiria os dados em claro. O teste vermelho veio primeiro (um handler comum recebia telefone, e-mail e chave) e a correção passou a mascarar na criação do registro de log (`LogRecord`), para valer em qualquer handler, com falha fechada se a mensagem não puder ser formatada (`f972b27`). A validação da chave deixou de montar a requisição à mão (`urllib`, com a chave num cabeçalho montado por nós): agora usa o cliente do SDK do Gemini que o `langchain-google-genai` já traz (`models.get`, com o timeout por chamada), e nenhum código nosso lê o valor da chave nem monta URL ou cabeçalho com ela. A chave ainda viaja no cabeçalho dentro do SDK, único jeito de autenticar com chave de API. O teste vermelho veio antes (a validação não pode chamar `urllib`), e o `check` com a chave real terminou com código 0, com os 2 testes `live` passando. O SDK passou a trazer o log de requisições do `httpx` (INFO com a URL de cada chamada) e do `httpcore`, e o logger agora os silencia abaixo de WARNING. A convenção de Python de `.claude/` ganhou a seção "Segredos nunca vazam" e a exceção `from None` quando o erro original carrega segredo ou dado pessoal (pelo rascunho e pelo `render`, fora do git). O item manual `REPO-IDENTIFIERS-01` (identificadores em inglês, mensagens em português) foi conferido pelo dono, que achou os nomes corretos. Continuam pendentes as regras de `.claude/`, pelo rascunho e pelo `render`, e a confirmação do dono sobre `raise ... from None` nos três pontos em que a Regra 14 prevalece sobre `from e` da convenção de Python.
- **Commit:** `1bd6bd1`

---

## Decisões técnicas

| Decisão | Escolha | Alternativas consideradas | Justificativa |
|---|---|---|---|
| Abordagem do agente | LangChain com roteador de intenção antes do RAG: o LLM classifica a mensagem (dados, políticas, pedido ou fora de escopo) e só então busca o contexto. Exposto por FastAPI | function calling, ReAct, agente de SQL, híbrido | A decisão de qual fonte consultar fica com o modelo, o que é mais consistente do que regras fixas. Poucos arquivos e pequenos (65 produtos, 20 pedidos, 1 PDF de 8 páginas), então um RAG simples basta. Com uma massa de dados maior, o recomendado seria um banco vetorizado com os dados. |
| Fontes do RAG | Os CSVs tratados e o PDF de políticas | só o PDF de políticas | O agente precisa dos dois lados: dados (preço, estoque, pedido) e políticas (troca, horários, pagamento). Os CSVs são tabelas relacionadas (produtos, categorias, pedidos, itens, clientes, promoções), então precisam de tratamento e de junção antes de virar contexto. Depois que o roteador escolhe "dados", preço, estoque e status de pedido vêm de consulta exata com pandas, porque a busca por similaridade pode confundir modelos parecidos. Os vetores atendem às políticas e às perguntas abertas sobre produtos. |
| Armazenamento vetorial | Em memória (RAM) | FAISS, Chroma | Poucos documentos, então o índice em RAM basta. Com um volume maior de dados, o FAISS seria o indicado, por trabalhar melhor com altos volumes. Os embeddings são do próprio Gemini, chamados pelo LangChain (`GoogleGenerativeAIEmbeddings`), com a mesma chave do modelo de chat e sem modelo local para baixar. O índice usa o `InMemoryVectorStore` do LangChain. |
| Modelo e provedor | Gemini (API do Google) | outros modelos pagos, grátis ou locais | Modelo e provedor escolhidos pelo dono do projeto. |
| Interface | CLI | notebook, API, UI simples | O foco do desafio é o agente funcionando. O CLI conversa com o agente servido pelo FastAPI. |
| Persistência do histórico | Histórico por ID de sessão, usando o LangChain, com armazenamento em disco | sem persistência, só memória do processo | Melhora a experiência: o cliente pode se referir a algo que já passou, e o histórico sobrevive a reinícios. |
| Persona e prompt | Atendente Morgana, com prompt que combina roteiro de raciocínio (skeleton of thoughts) e few-shots | só instruções, sem exemplos | Os exemplos fixam o tom "informal mas profissional" da política 7.1 e o jeito de tratar perguntas fora de escopo. |
| Identificação do pedido | O cliente informa o número do pedido | telefone, e-mail ou login | É um piloto, então a identificação fica mais básica. |
| Recorte do PRD | Agente, conversas de exemplo e avaliação automatizada | só o agente; tudo do CHECKLIST | README final, DEVLOG, repositório e envio não são verificáveis pelo avaliador (gastariam o orçamento de retentativas sem chance de passar), e o README e o DEVLOG têm texto que só eu escrevo. A rotina de manter os dois atualizados a cada decisão já cobre o fim do projeto. |
| Consulta de pedido | Dois níveis: o número libera status e previsão de entrega; o número mais o telefone do cadastro libera itens, total, pagamento, rastreio e motivo do cancelamento | só o número; CPF; e-mail | Os números de pedido são sequenciais e fáceis de adivinhar. Os dados não têm CPF, e o telefone existe e não cria dado pessoal novo no chat. 3 erros na sessão bloqueiam a verificação, que expira em 30 minutos. Nome completo, e-mail e cidade nunca saem, e o primeiro nome só após a verificação. |
| Anti-alucinação | Validador determinístico depois da redação, com uma regeneração e texto seguro | só instruções no prompt | Instrução não garante nada. O validador confere todo valor, prazo, data e contato da resposta contra os fatos consultados. |
| Parcelamento | Seção 3.1 do manual, escalonada (R$ 50 até 3x, R$ 80 de 4x a 6x, R$ 100 de 7x a 12x) | tabela da seção 3 (R$ 100 para tudo) | O manual traz duas regras. A 3.1 é a mais detalhada, e a tabela foi tratada como resumo. |
| Devolução | Regra do manual mais estimativa pela `estimated_delivery`, com aviso e confirmação da equipe | só explicar a regra; perguntar a data ao cliente | Os dados não têm a data de recebimento. A estimativa dá resposta útil sem prometer o que a loja não confirmou. |
| Encaminhamento para a equipe | Registro local simulado, fora do git, com retorno em até 24 horas úteis | só orientar os canais; endpoint da API | Basta para o piloto. A fila real (`POST /handoffs`) fica como evolução de MVP. |
| Avaliação | Testes sem LLM, casos golden e adversariais com o Gemini real, com TDD | também LLM como juiz; só testes sem LLM | Dá objetividade (valores, privacidade, desconto) sem o custo e a variação de um juiz. |
| Rate limiting | 20 mensagens por minuto por sessão e 60 por IP, em memória | sem limite | Suposição de uso, com valores ilustrativos e configuráveis, para proteger a cota do Gemini e dificultar a tentativa de adivinhar pedidos. Só entra se for necessário. |
| CLI e sessão | Sessão nova por padrão, retomada com `--session <id>` | retomar sempre a última; perguntar o ID | Mantém conversas de teste separadas e facilita gravar os exemplos. |
| Modelo por papel | Opus em PRD, spec, plano, contrato e regras; Sonnet na implementação, avaliação, correção e conflitos | tudo em Sonnet; tudo em Opus | A documentação é o que os subagentes leem, então uma lacuna ali se propaga. O volume de tokens está na implementação. |
| Tratamento dos dados | pandas para carregar, limpar e consultar os CSVs | módulo `csv` da biblioteca padrão, SQLite | Dados tabulares pequenos (65 produtos, 20 pedidos, 50 clientes), com campos que pedem tratamento, como o JSON em `specs` e os valores de `status`. O que exatamente será tratado fica registrado quando a etapa for implementada. |

## Suposições assumidas

- O WhatsApp da loja, onde as perguntas chegam, é o `(67) 3321-4500` (seção 7 do manual). O `(67) 3341-4444`, que o manual rotula como "Telefone / WhatsApp" na seção 1.2, é usado para ligações.
- A consulta de pedido é feita só pelo número do pedido, sem outra verificação de identidade, por ser um piloto.
- A atendente se chama Morgana.
- Parcelamento pela seção 3.1 do manual, e e-mail da loja `contato@emporiodamusica.com.br` (versão da capa).
- A promoção ativa de maior percentual vale quando há mais de uma, sem acumular, e a quantidade em estoque nunca é informada.
- Alternativas para produto indisponível: até 3, da mesma categoria, disponíveis e com preço dentro de ±30%.
- O prazo de "até 24 horas úteis" do manual para reclamações vale para todos os encaminhamentos.
- Sem calendário de feriados, a Morgana não afirma que o dia é feriado.
- Rate limiting de 20 por minuto por sessão e 60 por IP é suposição de uso, com valores ilustrativos de piloto.

## Onde a IA errou ou eu discordei

- **Modelo do PRD:** o PRD foi escrito em Sonnet, porque o `prd-writer` não fixava modelo, apesar de eu ter pedido balanceamento justamente para evitar lacunas na documentação. Perguntei, a IA confirmou e corrigiu as três skills (etapa 1.6). O PRD ganhou uma revisão independente com um agente Opus.
- **Erros do PRD achados na revisão:** a IA contou 21 itens de pedido (são 22), testou o horário em uma segunda-feira que é feriado (02/11/2026, Finados), esqueceu F01 nas dependências de 6 funcionalidades, afirmou que o manual pede que só o cliente identificado veja o pedido (o manual não diz isso), listou nomes de produtos e campos de API em português apesar do CLAUDE.md pedir inglês no código, e escolheu alternativas só pelo preço (um violão de nylon descontinuado recebia violões de aço). Tudo corrigido na reescrita do PRD.
- **Pendência com o CLAUDE.md:** o CLAUDE.md ainda diz que o pedido é identificado "sem outra verificação de identidade". Isso contradiz a decisão do telefone como segundo fator. A IA não edita o CLAUDE.md sem a minha permissão; autorizei, e a linha da stack passou a descrever a consulta em dois níveis com o telefone do cadastro.
- **CPF:** eu tinha proposto pedir o CPF como segundo fator da consulta de pedido, e a IA apontou que os dados não têm CPF. Troquei por telefone do cadastro.
- **Rate limiting:** a IA tratou os limites como requisito. Corrigi: são suposição de uso, com valores ilustrativos, para eu poder justificar a decisão.

