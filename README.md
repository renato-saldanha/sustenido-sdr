# Sustenido SDR - Atendente para loja de instrumentos musicais

## Como rodar

**Pré-requisitos:** Python 3.11 ou superior, o [uv](https://docs.astral.sh/uv/) e, para o `make check`, o GNU make (sem make, use os comandos `uv run` do passo 4).

1. **Instalar as dependências** nas versões exatas do `uv.lock`:

   ```bash
   uv sync          # ou: make install
   ```

2. **Criar o `.env`** a partir do modelo e preencher a chave do Gemini (Google AI Studio):

   ```bash
   cp .env.example .env     # PowerShell: Copy-Item .env.example .env
   ```

   Só a `GOOGLE_API_KEY` é obrigatória, e só no modo `gemini`. As outras variáveis aparecem comentadas no `.env.example` com o valor padrão. As variáveis de ambiente têm precedência sobre o `.env`. Para rodar sem chave e sem rede, use `LLM_MODE=fake`: o chat e os embeddings viram dublês determinísticos. `REFERENCE_DATE` (`AAAA-MM-DD`, que vira 10:00, ou `AAAA-MM-DDTHH:MM`) congela o relógio da aplicação no fuso America/Campo_Grande, para testes e exemplos. `POLICY_MIN_SIMILARITY` (0 a 1, padrão `0.69`) é a similaridade mínima para um trecho do manual de políticas entrar na busca (veja as decisões técnicas). O `.env` precisa estar em UTF-8: no PowerShell 5, `echo ... > .env` grava em UTF-16, e o `check` responde `Arquivo .env ilegível. Salve-o em UTF-8.` (salve pelo editor ou use `Set-Content -Encoding utf8`).

3. **Conferir a partida**, que valida a configuração, a chave e os arquivos de `data/` e imprime uma linha por verificação:

   ```bash
   uv run sustenido-sdr check      # também: uv run python -m sustenido_sdr check
   ```

   ```text
   Modo dos provedores: gemini
   Chave do Gemini: definida
   Dados: 6 arquivos CSV e o PDF de políticas encontrados
   Chave do Gemini: aceita
   Relógio: 01/11/2026 14:32 (relógio do sistema, America/Campo_Grande)
   Dados carregados: 65 produtos, 9 categorias, 25 promoções, 50 clientes, 20 pedidos e 22 itens de pedido (6 avisos de qualidade no log)
   Manual de políticas: 25 trechos e 4 tabelas conferidas
   Índice de políticas: pronto, em memória
   Inicialização concluída.
   ```

   A linha `Dados carregados` vem da camada de dados (F02): os CSVs são lidos uma vez, tratados e contados. Os avisos de qualidade saem no log, que vai para o stderr, uma linha WARNING por item, só com tabela e ids, nunca com dado de cliente. Com os dados reais são 6: pedidos 3 e 20 com total diferente da soma dos itens, produtos 96, 130 e 136 com status e estoque que se contradizem, pedidos 3 e 14 com o produto 130 (ainda não lançado), categorias 6, 7 e 8 sem produtos, 4 promoções ativas em 25 e o e-mail repetido entre os clientes 11 e 43. O relatório é informativo e não impede a partida.

   O manual de políticas é lido e conferido na partida (se não for a versão 2.1, o `check` encerra com código 1 dizendo o que diverge), e o índice de políticas é montado com os embeddings do Gemini (ou do dublê, no modo `fake`). Essas duas verificações têm orçamento próprio de 3 s e 20 s, além dos 5 s da validação. O limite de 5 s vale para as verificações do F01 até a linha do relógio no caso feliz, não para o comando inteiro. O tempo do `check` completo com a chave real (índice incluído) não foi medido de forma independente: a medição da implementação (cerca de 4,2 s, com a linha do relógio em 1,9 a 2,0 s) é anterior à correção do prazo da PR #23 e não foi repetida, porque medir exige a chave e a rede.

   Qualquer problema encerra com código 1 e uma mensagem em português, como `Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example).` ou `Arquivo de dados não encontrado ou ilegível: <arquivo>. Confira se o arquivo está na pasta de dados.`. A chave nunca aparece na saída nem no log. No modo `gemini`, a verificação da chave faz uma chamada leve ao Gemini e precisa de rede.

4. **Verificação do projeto**: lint, formato e a camada de testes sem LLM, que roda sem chave e sem rede:

   ```bash
   make check
   ```

   Sem make, os comandos equivalentes:

   ```bash
   uv run ruff check .
   uv run ruff format --check .
   uv run pytest
   ```

   Os testes com o Gemini real têm o marcador `live` e ficam fora do padrão. Para rodá-los (exigem `GOOGLE_API_KEY` e rede): `uv run pytest -m live`. Para formatar o código: `make format`.

A API (`sustenido-sdr serve`) e a conversa pela CLI (`sustenido-sdr chat`) chegam com as funcionalidades F12 e F13; por enquanto, o executável traz só o `check`.

## Decisões técnicas

- **Abordagem do agente:** LangChain com um roteador de intenção antes do RAG: o LLM classifica a mensagem (produto, política, pedido, atendimento humano, fora de escopo ou conversa) e só então busca o contexto. A decisão de qual fonte consultar fica com o modelo, o que é mais consistente do que regras fixas. O RAG usa os CSVs tratados e o PDF de políticas, exposto por FastAPI. Os arquivos são poucos e pequenos, então um RAG simples basta. Se a massa de dados fosse maior, o recomendado seria criar um banco vetorizado com os dados.
- **Consulta de dados:** Depois que o roteador escolhe "dados", preço, estoque e status de pedido vêm de consulta exata com pandas, porque a busca por similaridade pode confundir modelos parecidos. Os vetores atendem às políticas e às perguntas abertas sobre produtos.
- **Armazenamento vetorial:** em memória (RAM), porque são poucos documentos. Os embeddings são do próprio Gemini, chamados pelo LangChain (`GoogleGenerativeAIEmbeddings`), com a mesma chave do modelo de chat e sem modelo local para baixar. O índice usa o `InMemoryVectorStore` do LangChain. Com um volume maior de dados, o FAISS seria o indicado, por trabalhar melhor com altos volumes.
- **Manual de políticas (F03):** o `pypdf` (Python puro, licença BSD) lê o PDF página a página. Foi escolhido porque devolve os acentos já compostos e as tabelas em ordem de linha, em cerca de 0,6 s para as 8 páginas, e não exige binário externo (o `pdftotext` do Poppler não vem no Windows e o PyMuPDF é AGPL). O texto é conferido (sem caractere quebrado e com "Empório", "políticas" e "Código de Defesa do Consumidor"), limpo de capa, cabeçalho, rodapé e colofão, e dividido em exatamente 25 trechos por uma lista fechada dos títulos da versão 2.1, cada um com seção, título e página. As quatro tabelas que a extração desalinha (dados da empresa, horário, pagamento e frete) são reconstruídas e conferidas linha a linha contra os valores esperados: uma divergência, como "Sábado 09:00 às 12:00", impede a partida e diz qual tabela e qual linha. O motivo é que o texto dos trechos vira a lista de valores permitidos do validador, e um horário ou um telefone errado ali viraria resposta errada com aval do validador.
- **Índice e busca de políticas (F03):** os 25 trechos são embutidos numa única chamada em lote e ficam no `InMemoryVectorStore`, sem gravar nada em disco. A busca devolve até 4 trechos, ordenados por similaridade de cosseno (no empate, pela ordem do manual), e só os que atingem o limiar `POLICY_MIN_SIMILARITY`; se nenhum atinge, devolve lista vazia e a assistente diz que não tem a informação, em vez de usar o trecho "menos ruim". O índice em RAM basta para 25 trechos (a busca exaustiva é instantânea). Com um manual ou um catálogo maiores, o recomendado é um banco vetorial com os dados indexados e o FAISS no lugar do índice em RAM, que trabalha melhor com altos volumes.
- **Limiar de similaridade (F03):** o padrão `0.69` foi calibrado em 02-11-2026 com o Gemini real (`gemini-embedding-001`) e 16 consultas: 10 de política e 6 sem relação com a loja. A maior similaridade de primeiro lugar entre as alheias foi 0,6443 ("receita de bolo") e a menor entre as de política foi 0,7354 ("aceitam pix?"); o padrão é o ponto médio, 0,69. As alheias: "previsão do tempo amanhã" 0,6344, "resultado do jogo" 0,6253, "me ensina a programar em Python" 0,6418, "qual a capital da França?" 0,5615 e "qual o melhor filme do ano?" 0,6044. As de política ficaram entre 0,7354 e 0,7916, e em 9 das 10 a seção esperada veio em primeiro (em "qual o endereço da loja?", a 1.2 veio em segundo, atrás do horário, 0,7370). A margem é de cerca de 0,05 de cada lado e a amostra é pequena: trocar o modelo de embeddings exige calibrar de novo (o teste `live` de calibração imprime a tabela).
- **Modelo e provedor:** Gemini, via API do Google.
- **Roteador de intenção (F04):** o Gemini (temperatura 0) classifica cada mensagem em até 2 intenções (`product`, `policy`, `order`, `human`, `out_of_scope`, `chat`); as demais viram oferta de continuar. A saída é um JSON pedido no prompt e validado por esquema Pydantic no código, com uma nova tentativa para saída inválida e queda em `chat` com pergunta de esclarecimento, em vez do modo estruturado do LangChain, porque o dublê `FakeChatModel` não implementa `bind_tools` e assim Gemini e dublê usam o mesmo caminho. Confiança abaixo de 0,6 gera uma pergunta de esclarecimento; na segunda ambiguidade seguida, a Morgana segue com o melhor palpite e avisa. O número do pedido e o telefone são extraídos por regra, nunca pelo modelo, e o telefone é mascarado (`(67) *****-0123`) antes de qualquer chamada ao modelo, com uma máscara própria do roteador que troca o que a regra reconheceu e, numa segunda passada, qualquer outra sequência de 9 ou mais dígitos. A mensagem do cliente e as 6 mensagens mais recentes do histórico vão ao modelo como dado (JSON), nunca misturadas às instruções. Quando a Morgana acabou de pedir o número do pedido ou o telefone e a resposta é só esse valor, o roteador responde `order` sem chamar o modelo (um "8" solto não tem sentido para o modelo e custaria um turno a mais).
- **Interface:** CLI, que conversa com o agente servido pelo FastAPI.
- **Persistência do histórico:** histórico por ID de sessão, usando o LangChain, com armazenamento em disco, para a assistente responder com contexto quando o cliente perguntar sobre algo que já passou. A classe de histórico é própria (`SessionChatHistory`, compatível com o `BaseChatMessageHistory` do LangChain), porque a classe de arquivo padrão não faz escrita atômica nem limita as mensagens. Tudo fica em `.history/` (fora do git): `sessions/<id>.json` com as mensagens (as 12 últimas formam o contexto e o arquivo guarda no máximo 200), `sessions/<id>.state.json` com o estado (o cliente verificado entra só pelo `customer_id`, nunca pelo telefone) e `order_attempts.json` com o contador de tentativas erradas por pedido, compartilhado entre as sessões. A gravação é atômica (arquivo temporário, `fsync` e renomeação), um arquivo ilegível vai para `.broken-<timestamp>` e a sessão recomeça sem contexto e sem cliente verificado, e não há cache em memória: se a gravação falha, o cliente não fica "verificado" só em memória. O ID de sessão tem 10 caracteres sorteados com `secrets` e só vale se o servidor o emitiu. Turnos simultâneos da mesma sessão são serializados por uma trava por sessão, com espera limitada.
- **Tratamento dos dados:** pandas para carregar, limpar e consultar os CSVs de `data/` (pacote `src/sustenido_sdr/data/`). Cada coluna é lida como texto e convertida de forma explícita: preço e total em `Decimal` a partir do texto (nunca `float`), datas em `date`, estoque em `int` e o JSON de `specs` em dicionário. A disponibilidade combina `status` e estoque: só `active` com estoque maior que zero é `available`, e os produtos 96, 130 e 136, em que os dois campos se contradizem, nunca aparecem como disponíveis. Os CSVs são carregados uma única vez por processo e entregues como registros imutáveis, sem DataFrame para quem consulta. A busca por nome ignora acento, caixa, espaço e hífen (`gd 20` = `gd20`) e compara por token inteiro, sem prefixo nem distância de edição: `Martin D-28` não confunde com o `D-28E`, e um nome com letra trocada vira "não encontrado" ou lista de candidatos, em vez de arriscar o preço de outro modelo. Quando o nome é ambíguo, devolve até 5 candidatos e o total. Nenhuma consulta lista clientes ou busca pedido por nome, telefone ou e-mail.
- **Lembrete para as próximas funcionalidades (F06 e F09):** a camada de dados devolve `stock_quantity` e a promoção ativa mesmo de produto que não está `available` (por exemplo, o 136 está descontinuado e tem estoque 13). A quantidade em estoque nunca vai à resposta, e a promoção só vale para produto `available`; quem redige a resposta (F06) e quem valida (F09) precisa aplicar essas duas regras.
- **Persona e estratégia de prompt:** a atendente se chama Morgana. O prompt combina um roteiro de raciocínio (skeleton of thoughts) com few-shots, para fixar o tom "informal mas profissional" da loja e o jeito de tratar perguntas fora de escopo.
- **Identificação do pedido:** o cliente informa o número do pedido, o que é mais básico por ser um piloto. Como os números são sequenciais (1 a 20) e fáceis de adivinhar, a consulta tem dois níveis: só o número libera o status e a previsão de entrega, e o número mais o telefone cadastrado libera os detalhes (itens, total, pagamento, rastreio e motivo do cancelamento). Os dados não têm CPF, então o telefone, que existe nos dados e não cria um dado pessoal novo no chat, é o segundo fator.
- **Anti-alucinação:** a resposta é redigida só com os fatos consultados e depois passa por um validador determinístico, que confere todo valor em reais, percentual, prazo, parcela, data, horário e contato contra esses fatos. Se algo não bater, a resposta é refeita uma vez e, persistindo, vira um texto seguro montado a partir dos fatos. Um filtro de privacidade barra dados pessoais de clientes.
- **Encaminhamento para a equipe:** reclamações e casos fora do alcance do agente viram um registro local simulado, fora do git, com retorno informado em até 24 horas úteis. É um piloto, e uma fila real seria a evolução para um MVP.
- **Avaliação:** testes sem LLM para dados e regras, casos "golden" e casos adversariais com o Gemini real, desenvolvidos com TDD (o teste nasce falhando e só depois vem a implementação).

Detalhes e alternativas em [DEVLOG.md](DEVLOG.md).

## Suposições

- Codebase e convenções em inglês, documentação e PR's em pt-BR
- ID de sessão: o PRD pede "10 caracteres base32" sem dizer qual base32, e o exemplo dele (`k3f9a2x7qm`) tem um `9`, que a RFC 4648 não tem. O alfabeto é o base32 de Crockford em minúsculas (`0123456789abcdefghjkmnpqrstvwxyz`), sem `i`, `l`, `o` e `u`, para não confundir ao digitar `--session`. "Emitido pelo servidor" é verificado pelo tamanho, pelo alfabeto e pela existência do arquivo da sessão; um ID bem formado fora disso (como `aaaaaa` ou um ID emitido escrito em maiúsculas) é "não encontrado", nunca "malformado".
- O telefone digitado pelo cliente é mascarado de novo na gravação do histórico (`(67) *****-0123`), como defesa em profundidade da máscara do roteador. O texto da Morgana não é mascarado, para não estragar o WhatsApp da loja; um telefone de cliente na resposta é barrado pelo filtro de privacidade.
- O WhatsApp da loja, onde as perguntas chegam, é o `(67) 3321-4500` (seção 7 do manual). O `(67) 3341-4444`, que o manual rotula como "Telefone / WhatsApp" na seção 1.2, é usado para ligações.
- A consulta de pedido é feita só pelo número do pedido, sem outra verificação de identidade, por ser um piloto. Para ver os detalhes, o cliente confirma o telefone do cadastro (3 erros na sessão bloqueiam a verificação, e ela expira em 30 minutos). Depois de verificado, a Morgana pode usar o primeiro nome do cliente, e nunca expõe sobrenome, e-mail ou cidade.
- Dados com problema na carga: linha com valor fora do domínio (preço que não é número, status desconhecido, data inválida) é descartada com um aviso que cita só tabela, id e coluna, nunca o valor, porque a célula pode ser dado pessoal. Id repetido descarta todas as linhas do id, e referência quebrada mantém a linha sem o campo derivado (promoção de produto inexistente e item de pedido de pedido inexistente são descartados). Os dados atuais não têm nenhum desses casos.
- Busca por nome: "erro de digitação" cobre acento, caixa, pontuação, espaço e hífen. Não há tolerância por prefixo (`strato`) nem por letra trocada (`takamnie`), porque isso quebraria a regra de token inteiro (`D-28` x `D-28E`). Um termo que é sinônimo de categoria (`violão`, `guitarra`, `sopros`) casa com os produtos da categoria, inclusive as sem produtos (6, 7 e 8). `contrabaixo` resolve para os baixos (2) e para as cordas orquestrais (8), e `cordas` não é sinônimo de nada, porque é acessório.
- Telefone: normalizado para dígitos, sem `55` nem o `0` de tronco, e confere com 11 dígitos (DDD e celular) ou com os 9 finais, quando o cliente não informa o DDD. A cidade do cliente e a data de cadastro do produto não são carregadas, porque nenhuma funcionalidade as usa.
- Parcelamento: vale a regra escalonada da seção 3.1 do manual (parcela mínima de R$ 50 até 3x, R$ 80 de 4x a 6x e R$ 100 de 7x a 12x). A tabela da seção 3 diz "parcela mínima de R$ 100" para tudo, e foi tratada como resumo.
- E-mail da loja: `contato@emporiodamusica.com.br`, a versão da capa do manual (a seção 1.2 traz o mesmo endereço com acento).
- Devolução: o arrependimento conta 7 dias do recebimento, mas os dados só têm a previsão de entrega. A Morgana estima o prazo pela `estimated_delivery`, avisa que é uma estimativa e encaminha à equipe para confirmar. A data atual vem do relógio (fuso America/Campo_Grande), e uma variável de ambiente permite fixá-la em testes e exemplos.
- Promoção: se um produto tiver mais de uma promoção ativa, vale a de maior percentual, sem acumular. A quantidade em estoque nunca é informada, só se o produto está disponível.
- Alternativas para produto esgotado, descontinuado ou em breve: até 3 produtos da mesma categoria, disponíveis, com preço dentro de ±30%. Sem nenhum nessa faixa, a Morgana oferece o de preço mais próximo e encaminha para a equipe.
- Acessórios além dos citados no manual (afinadores, correias, capotrastes, baquetas, suportes) recebem o mesmo redirecionamento. Não há lojas parceiras cadastradas, então a Morgana não indica nenhuma.
- Encaminhamento para a equipe: o prazo de "até 24 horas úteis", que o manual define para reclamações, é usado também para os demais motivos.
- Rate limiting da API (20 mensagens por minuto por sessão e 60 por minuto por IP) é uma suposição de uso, com valores ilustrativos de piloto e configuráveis. Serve para proteger a cota do Gemini e dificultar a tentativa de adivinhar pedidos e telefones. Só entra se for necessário.
- O manual não tem calendário de feriados, então a Morgana não afirma que "hoje é feriado" e apenas lembra que a loja fecha em feriados.
- Roteador, número do pedido: vale o primeiro número que vem depois de uma pista ("pedido", `#`, "nº", "n°", "n.º", com até 3 preenchimentos como "é o" ou "número"), de 1 a 6 dígitos; "fiz um pedido de 3 itens" não extrai. Um número solto ("8") só vale quando a última mensagem da Morgana pediu o número.
- Roteador, telefone: celular de 9 dígitos começando com 9, com ou sem DDD, ou fixo de 8 dígitos começando com 2 a 5 com DDD; `+55` ou `55` opcionais antes do DDD; separadores espaço, ponto e hífen (inclusive os travessões que o teclado do celular gera). Um telefone dentro de uma frase é sempre extraído; sozinho, só quando a última mensagem da Morgana pediu o telefone. Em qualquer caso o telefone é mascarado antes do modelo e do disco. O sinal do que a Morgana pediu (`awaiting`) é guardado pelo F05 entre os turnos.

## Limitações conhecidas e próximos passos

- **Próximo passo, interface:** o piloto usa CLI, mas o canal real da loja é o WhatsApp. Como o FastAPI já expõe o agente, dá para acrescentar uma página de chat simples ou um webhook do WhatsApp.
- **Fila de atendimento:** o encaminhamento é um registro local simulado. Em um MVP, seria uma fila real (por exemplo, um endpoint `POST /handoffs` consumido por outro sistema), com retorno ao cliente.
- **Rate limiting:** o contador fica em memória e não é distribuído. Com mais de uma instância, o indicado seria um armazenamento compartilhado, como o Redis.
- **Verificação do pedido:** o bloqueio após 3 erros vale por sessão, e abrir uma sessão nova o reinicia. Em produção, o limite deveria ser por pedido e por IP, e o segundo fator mais forte.
- **Dados e vetores:** os CSVs são lidos uma vez na partida e o índice vetorial fica em RAM. Com mais dados, o recomendado seria um banco vetorial com os dados indexados e o FAISS no lugar do índice em RAM.
- **Estimativa de devolução:** usa a previsão de entrega, não a data real de recebimento, que os dados não trazem.
- **Telefone como segundo fator:** é um dado de contato, não um segredo forte. O bloqueio vale por sessão e por pedido, e o telefone é mascarado antes de ir ao modelo e ao disco, mas em produção o segundo fator deveria ser mais forte.
- **Histórico em disco:** as conversas ficam sem expiração, e as respostas do nível 2 (primeiro nome, itens, total, rastreio) ficam gravadas. Os fatos consultados são enviados ao Gemini. Um MVP precisaria de retenção, anonimização e o aviso de privacidade correspondente.
- **ID de sessão como chave de acesso:** quem souber o ID de 10 caracteres lê o histórico daquela sessão, e o ID não é assinado nem expira. Com 50 bits sorteados com `secrets`, adivinhar um ID emitido é inviável no piloto, mas um MVP precisaria de autenticação do cliente. Apagar `sessions/<id>.json` "desemite" a sessão.
- **Um único processo:** as travas (a de cada arquivo e a de cada turno de sessão) valem dentro de um processo, então a API roda com um único worker. Com vários processos, o próximo passo é uma trava em arquivo (por exemplo, `filelock`) ou um armazenamento compartilhado.
- **Contador por pedido ilegível recomeça do zero (aceito pelo dono, Regra 9):** se `order_attempts.json` estiver corrompido, ele vai para quarentena e `unreadable=True` é devolvido só na chamada que faz a quarentena (`attempts.py`, `_read_locked` e `get`). A chamada seguinte devolve 0 tentativas e `unreadable=False`, e os bloqueios de 30 minutos de todos os pedidos somem. **Exigência para o consumidor:** o F07 precisa guardar o indicador `unreadable` da primeira leitura do turno e não pode chamar `get` duas vezes.
- **Estado de sessão ilegível perde o bloqueio (aceito pelo dono, Regra 9):** um `*.state.json` ilegível vai para quarentena e vira o estado padrão, e com isso se perdem `wrong_phone_attempts` e `verification_blocked` (`store.py`, `_read_state_locked`). O cliente volta a não verificado, mas o bloqueio da sessão também some.
- **Máscara de telefone em camadas:** a proteção primária do telefone (Regra 10) é a máscara por regra do F04, antes do modelo e do disco. A máscara que o F11 reaplica ao gravar o texto do cliente é só defesa em profundidade e usa o `mask_phone` do F01, que não alcança telefone colado a letras (`tel67991234567`, `67991234567x`). Se o F04 deixasse um número assim passar, ele seria gravado no histórico.
- **Feriados:** sem calendário, o horário de reabertura traz a ressalva "se não for feriado".
- **Manual atrelado à versão 2.1:** a divisão em seções e a conferência das tabelas valem para o manual v2.1. Se a loja publicar outra versão, a partida falha dizendo o que mudou, de propósito, e a lista de títulos e os valores esperados precisam ser atualizados junto.
- **Limiar de similaridade:** calibrado com 16 consultas e um só modelo de embeddings; consultas parecidas com o manual, mas fora do que ele diz, podem passar do limiar.
- **Partida mais lenta:** montar o índice chama o Gemini na partida. Sem rede, a partida tenta 3 vezes (esperas de 1 s e 2 s) e falha.
- **Roteador, formatos de telefone:** fixo sem DDD ("3321-4500") não é reconhecido, porque 8 dígitos soltos se confundem com outros números (os 50 telefones dos dados são celulares); telefone escrito por extenso também não. Um telefone em formato fora dos reconhecidos (por exemplo, `(67) 9 9789 - 0123`, com barra ou sublinhado, ou com um dígito a mais) não é extraído como telefone, mas uma segunda passada de segurança esconde qualquer sequência de 9 ou mais dígitos (contando separadores e algarismos largos) antes do modelo e do disco; o preço dessa passada é que um número longo qualquer, como um CPF ou um cartão digitado, também some da mensagem. O número do pedido sem pista ("quero ver o 8") não é extraído, a menos que a Morgana tenha acabado de pedi-lo.
- **Roteador, saída do modelo:** o JSON é pedido no prompt, não imposto pelo provedor. Se a taxa de saída inválida na execução `live` passar de 5%, a proposta é ligar o JSON nativo do Gemini (`response_mime_type`), o que muda o `providers.py` do F01. A quantidade pedida ("3 unidades") não é entidade do roteador.
- **Roteador, medição com o Gemini real:** `uv run pytest tests/unit/test_router_live.py -m live` roda no máximo 160 chamadas e espaça as chamadas em 6,5 s por padrão, para caber na cota por minuto da camada gratuita (`ROUTER_LIVE_MIN_INTERVAL_SECONDS=0` desliga o espaço com uma chave paga). Na execução de 02-11-2026 (avaliador, Gemini real, modelo `gemini-3.1-flash-lite`, 81 chamadas de um teto de 160, relatório em `docs/F04-roteador-de-intencao/eval-report-2026-11-02T03-13-28Z.md`) passaram os 33 de 33 itens do contrato, e o acerto de intenção foi de 57 de 57 mensagens rotuladas (meta de 95%, sem nenhuma saída inválida). **Limitação aberta, responsável o dono:** a latência do roteador no mesmo conjunto foi de p50 1,03 s e p95 7,23 s, contra a meta de p95 até 3 s (PRD §4 e §6 F04); a causa não foi investigada (modelo, rede desta máquina ou espaçamento das chamadas) e a meta só fecha com uma nova medição. O modelo padrão da configuração, `gemini-2.5-flash`, responde 404 para chaves novas; as medições usaram `GEMINI_CHAT_MODEL=gemini-3.1-flash-lite`, e trocar o padrão é correção do F01, fora da PR do F04.
- _Demais itens: a preencher._

## Uso de assistentes de código

**Ferramenta:** Claude Code (extensão do VS Code), com skills no projeto.

**Workflow:**

1. **Documentos iniciais.** Inicializei o `README.md` e o `DEVLOG.md` com a skill `init-docs`, para que o projeto siga uma padronização.
2. **Checklist de entregáveis.** Gerei o `CHECKLIST.md` com a mesma skill, com os entregáveis do desafio em ordem de execução e o critério e a origem de cada um.
3. **CLAUDE.md e revisão dos documentos.** Gerei o `CLAUDE.md` com o `/init`, a partir da descrição do projeto, e revisei a consistência entre README, DEVLOG, CHECKLIST e CLAUDE.md antes de criar o repositório.
4. **PRD.** Rodei o `/prd-writer`, que leu o repositório inteiro e me entrevistou, uma pergunta por vez. Saíram o `docs/PRD.md` (15 funcionalidades em 7 ondas) e o `docs/prd_progress.json`. Os números do PRD foram conferidos contra os CSVs e o manual, e um agente Opus, independente e só de leitura, revisou o documento.
5. **Modelo por papel.** Fixei Opus nas skills que produzem documentação de planejamento (`prd-writer`, `spec-writer`, `init-claude-rules`, inclusive nos subagentes do batch do `spec-writer`) e mantive Sonnet na implementação, avaliação, correção e conflitos de merge. A razão é que os subagentes só leem o que está escrito no PRD e na spec. As skills são material meu, reaproveitado em outros projetos, e por isso o `.claude/` fica fora do repositório (está no `.gitignore`). O workflow está descrito aqui e no DEVLOG.
6. **Regras e agentes revisores.** Rodei o `/init-claude-rules` sobre o PRD e saíram 11 regras e 8 agentes revisores em `.claude/` (também fora do repositório), com 16 regras de domínio que citam a seção do PRD de origem. Um agente independente conferiu cada regra só contra o trecho citado, e as que diziam mais do que o trecho foram reduzidas. Comandos, pasta de testes e caminhos das regras são provisórios até o F01 criar o código, e a atualização é feita regerando a partir do rascunho, não editando as regras à mão (detalhes na etapa 1.9 do DEVLOG).

**Regras criadas em `.claude/rules/`** (como a pasta fica fora do repositório, segue um resumo de cada uma):

| Regra | Quando carrega | Para que serve |
|---|---|---|
| `core` | sempre | Visão geral do produto, fluxo da mensagem, stack, estrutura de pastas e comandos. |
| `regras-inviolaveis` | sempre | 16 regras de domínio, cada uma com a seção do PRD de origem (resposta só com fatos, validador de valores, disponibilidade, dinheiro em `Decimal`, promoção ativa, sem desconto fora do vigente, total do pedido, pedido em dois níveis, bloqueio por telefone errado, telefone mascarado, filtro de privacidade, só instrumentos, blindagem contra injeção de prompt, chave e logs, ID de sessão, encaminhamento). Traz também as regras de processo: evidência antes de dar como pronto, TDD, entrega por branch e PR, segredos e documentação no mesmo ciclo do código. |
| `zonas-vermelhas` | sempre | As 9 áreas em que um erro vira vazamento ou valor errado (consulta de pedido, dados pessoais, preço e parcelamento, disponibilidade, validador, prompts, chave do Gemini, ID de sessão e registro de encaminhamento) e que exigem revisão humana. |
| `limites-criticos` | sempre | Tabela dos limites numéricos do PRD: mensagem de 1 a 1000 caracteres, 20 mensagens por minuto por sessão, 3 telefones errados, 45 s por mensagem, 12 mensagens de contexto e outros. |
| `testes` | ao mexer em testes | TDD, dublês só na fronteira, três camadas de teste (sem LLM, golden e adversarial), relógio fixo, oráculo vindo dos dados e varredura de privacidade. |
| `dados` | ao mexer em `data/`, `.history/` e código Python | Tratamento dos CSVs, contagens esperadas, `specs`, disponibilidade, regras do pedido e persistência em disco com escrita atômica. |
| `arquitetura` | ao mexer em código Python | Camadas das 15 funcionalidades, o que cada uma não pode fazer e a direção das dependências (a CLI só fala HTTP com a API). |
| `ia-e-prompts` | ao mexer em código Python e em `eval/` | Persona Morgana, prompt de redação, roteador de intenção, orçamento de chamadas ao modelo e medição com o Gemini real. |
| `integracoes` | ao mexer em código Python e em `.env.example` | O Gemini como única integração externa, com timeout, novas tentativas, limite de concorrência e prazo total. |
| `convencoes-python` | ao mexer em `.py` e `pyproject.toml` | Código em inglês, mensagens ao cliente em pt-BR, `Decimal` a partir de texto, datas com fuso, tipos, erros, logs e dependências. |
| `documentacao` | ao mexer em `docs/` | Como escrever e manter a documentação: idioma, referências a outros documentos e proveniência do conteúdo. |

Os 8 agentes em `.claude/agents/` são revisores independentes, que recebem a PR sem a conversa de quem implementou: `revisor-de-pr`, `revisor-de-seguranca`, `revisor-de-documentacao`, `revisor-de-dados`, `revisor-de-prompt`, `revisor-de-api-e-integracoes` e `auditor-de-regras` (todos somente leitura), e o `escritor-de-testes`, o único que escreve, e só em pastas de teste.

**Onde a IA errou ou precisei corrigir:**

- O PRD foi escrito em Sonnet, porque o `prd-writer` não fixava modelo, mesmo com o balanceamento que eu tinha pedido. Percebi, a IA confirmou, e as skills foram corrigidas.
- Eu tinha proposto o CPF como segundo fator da consulta de pedido, e a IA apontou que os dados não têm CPF. Troquei pelo telefone do cadastro.
- A IA tratou os limites de rate limiting como requisito. Corrigi: são suposição de uso, com valores ilustrativos.

**O que eu decidi sozinho vs. o que deleguei:**

- **Decidi eu:** a stack (Gemini como modelo e provedor, FastAPI, LangChain com RAG básico, CLI como interface e persistência do histórico); a justificativa de que, com mais dados, o recomendado seria um banco vetorizado; que as skills do workflow já estavam prontas e não entram como decisão do projeto; o que fica de fora do repositório (o PDF do enunciado e o `.claude/` inteiro, com as skills e a configuração, por serem material privado meu); mover o PDF de políticas de volta para `data/`; o recorte do PRD (agente, exemplos e avaliação, deixando README, DEVLOG e envio no CHECKLIST); a consulta de pedido em dois níveis com o telefone do cadastro; o parcelamento pela seção 3.1; a estimativa de devolução pela previsão de entrega; o registro local de encaminhamentos; Opus nas skills de planejamento e Sonnet na implementação.
- **Deleguei ao Claude Code:** a leitura do enunciado e a extração dos entregáveis; a análise dos CSVs e do manual de políticas (valores de status, campos que exigem tratamento, inconsistências como os dois telefones da loja); a escrita do `CLAUDE.md`; a revisão de consistência entre README, DEVLOG, CHECKLIST e CLAUDE.md; a criação do `.gitignore`, do `.env.example` e do `.gitattributes`; o `git init` e o primeiro commit.
- **Corrigi o que a IA havia registrado:** o `CHECKLIST.md` dizia que o `CLAUDE.md` sairia do PRD, informação que eu não tinha dado, e o DEVLOG e o README descreviam alterações nas skills, que já estavam prontas. Pedi para corrigir os dois.

O registro passo a passo está em [DEVLOG.md](DEVLOG.md), e o histórico de commits reflete as mesmas etapas.

## Exemplos de interação

_A preencher: 3 a 5 conversas em `examples/`, ao menos uma não trivial (consulta a dados ou aplicação de política)._