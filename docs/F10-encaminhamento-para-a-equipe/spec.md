# Spec: F10. Encaminhamento para a Equipe

**Complexity:** simple

> **Zona vermelha** (`.claude/rules/zonas-vermelhas.md`, linha "Registro de encaminhamentos"). A gravação de `handoffs.jsonl` põe em jogo a Regra 16 (encaminhamento honesto e higienizado) e toca as Regras 10 (telefone mascarado antes de qualquer gravação, com a única exceção do contato de retorno, gravado inteiro só no campo `contact`: decisão 11), 11 (dado pessoal) e 14 (logs mascarados). Valem as exigências da zona: avisar antes de mexer, fazer a menor mudança possível, ter teste que prova o comportamento de segurança e marcar a entrega como "zona vermelha". O agente não aprova a própria mudança, e a suíte verde não substitui a revisão humana.

## 1. Technical Overview

**What:** o tratador de encaminhamento para a equipe humana. Ele recebe de quem orquestra o atendimento (F05) um pedido de encaminhamento com a sessão, o motivo, o resumo, o pedido e o contato opcionais e a indicação de que o cliente já aceitou. Aplica a regra de confirmação por motivo, higieniza o resumo e o contato, evita protocolo duplicado e grava um registro por linha em `handoffs.jsonl`, no diretório do histórico, com trava de arquivo e troca atômica. Devolve o protocolo `ENC-AAAAMMDD-NNNN` e o prazo "retorno em até 24 horas úteis" como fatos do contrato do F01. Se a gravação falhar, devolve o texto fixo com o WhatsApp da loja e nenhum protocolo.

**Why:** reclamação, garantia, frete especial, exclusão de dados e o que a Morgana não sabe responder precisam chegar à equipe com o caso resumido, sem obrigar o cliente a repetir tudo. O piloto não tem fila real (PRD §7), então um arquivo local faz o papel da fila. A honestidade depende de uma regra em código: o protocolo só existe depois que a linha está no disco (Regra 16). A higienização também é feita em código, para que CPF, cartão, senha ou telefone completo digitados no resumo nunca sejam gravados.

**Scope:**

**Included:**
- Motivos de uma lista fechada: `complaint`, `human_agent`, `warranty`, `special_freight`, `data_deletion`, `return_confirmation`, `out_of_reach` e `other`.
- Regra de confirmação: a reclamação é gravada sem pedir confirmação. Os demais motivos só são gravados quando o chamador informa a confirmação do cliente, e nenhuma leitura ou gravação acontece antes dela.
- Higienização do resumo (CPF, cartão, senha, telefone e e-mail mascarados), com limite de 300 caracteres. Validação e normalização do contato opcional (telefone ou e-mail), com descarte do que não for contato válido.
- Protocolo `ENC-AAAAMMDD-NNNN`, sequencial no dia, com a data do relógio da aplicação (fuso America/Campo_Grande).
- Deduplicação por sessão, motivo e pedido em até 10 minutos. Se o registro existente ainda não tem contato, o contato novo é anexado a ele.
- Arquivo `handoffs.jsonl` no diretório do histórico, com trava de arquivo (`filelock`), escrita atômica (arquivo temporário e troca) e recuperação de arquivo corrompido (`.broken-<carimbo>`).
- Fatos de retorno (protocolo e prazo) no contrato do F01, textos fixos do encaminhamento e o resultado de falha com o canal alternativo.
- Fábrica do serviço a partir da configuração do F01 (`history_dir`) e do relógio da aplicação.
- Entradas do `README.md` com as decisões, as suposições e as limitações do encaminhamento.

**Excluded (owned by other features):**
- Decidir que a mensagem pede encaminhamento e qual é o motivo (F04 e F05). O F10 recebe o motivo como valor da lista fechada.
- Redigir o texto da Morgana (acolhimento, oferta e pedido de contato), lembrar entre turnos que há uma oferta pendente e extrair o contato da mensagem (F05, com F04 e F11).
- Conferir se o número do pedido existe nos dados (F02 e F07).
- Enviar o encaminhamento a alguém, painel da equipe, fechamento de registros e controle de SLA (PRD §7). A fila real (`POST /handoffs`) é evolução de MVP.
- A variável `HISTORY_DIR` (F01, já entregue) e o histórico de conversa no mesmo diretório (F11).

**Input contracts (Consumes):**
- F01: configuração (`Settings.history_dir`), relógio da aplicação (`Clock`), contrato de fatos (`Fact`, `FactKind`) e as máscaras de telefone e de e-mail do logger (`mask_phone`, `mask_email`).

**Output contracts (Provides):**
- Protocolo do encaminhamento e prazo de retorno informado ao cliente, como fatos do contrato, para o F05. O resultado também traz o estado (registrado, duplicado, aguardando confirmação, falhou), o aviso de retorno, as perguntas fixas e a mensagem de falha.

### PRD Traceability

| PRD block (F10) | Where it lands |
|---|---|
| Consumes | §1 Input contracts, §4 |
| Provides | §1 Output contracts, §5 Interfaces |
| Capabilities | §3 Decisions, §5 Interfaces, §6 Data Model |
| Experience | §5 (estados do resultado e textos fixos) |
| Error Handling | §5 Error Handling |

## 2. Architecture Impact

- Novos: `src/sustenido_sdr/handoff/__init__.py`, `models.py`, `sanitize.py`, `store.py` e `service.py`.
- Alterados: `pyproject.toml` e `uv.lock` (dependência `filelock`) e `README.md`.
- Testes novos: `tests/unit/handoff/`.

O F10 fica na camada de tratadores (`.claude/rules/arquitetura.md`) e importa só o F01.

```mermaid
graph TD
    F05["F05 orquestração (consumidor)"] --> SVC["handoff.service.HandoffService"]
    CFG["config.Settings.history_dir (F01)"] --> FAC["build_handoff_service"]
    CLK["clock.Clock (F01)"] --> FAC
    FAC --> SVC
    SVC --> SAN["handoff.sanitize"]
    SAN --> MSK["logging.mask_phone e mask_email (F01)"]
    SVC --> FCT["facts.Fact (F01)"]
    SVC --> STO["handoff.store.HandoffStore"]
    STO --> LCK["handoffs.jsonl.lock (filelock)"]
    STO --> FILE["HISTORY_DIR/handoffs.jsonl"]
    STO --> BRK["handoffs.jsonl.broken-carimbo"]
```

Fluxo de uma solicitação:

1. A solicitação é validada ao ser montada (formato da sessão, pedido e motivo).
2. Se o motivo não é `complaint` e não há confirmação, o resultado é `confirmation_required`, sem leitura nem gravação.
3. O resumo é higienizado e o contato é validado e normalizado.
4. O serviço cria o diretório do histórico se faltar e obtém a trava do arquivo, com espera máxima de 5 s.
5. Lê e valida as linhas. Havendo linha inválida, o arquivo é renomeado para `.broken-<carimbo>` e o registro corrente vai para um arquivo novo.
6. Se existe registro duplicado, devolve o protocolo dele e anexa o contato que faltava.
7. Se não existe, calcula o próximo protocolo do dia, grava o conteúdo completo em um arquivo temporário (com `flush` e `fsync`) e troca o arquivo com `os.replace`.
8. Solta a trava e devolve o resultado.

Qualquer `OSError` ou espera da trava esgotada nos passos 4 a 7 resulta em `failed`.

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Trava de arquivo | `filelock`: um `FileLock` em `<history_dir>/handoffs.jsonl.lock`, com espera máxima de 5 s | `msvcrt.locking` e `fcntl.flock` da biblioteca padrão, um por plataforma | Uma dependência pequena a mais (pura Python, multiplataforma, com timeout). Em troca, nenhum código de trava por sistema operacional para manter e testar no Windows e no Linux |
| Escrita | sob a trava, ler o arquivo, montar o conteúdo novo, gravar em temporário no mesmo diretório (com `flush` e `fsync`) e trocar com `os.replace` | anexar a linha com `open("a")` | Cada gravação custa proporcionalmente ao tamanho do arquivo, o que não pesa no piloto. Em troca, nenhum leitor vê linha parcial, o contato pode ser anexado ao registro existente e a regra de persistência de `.history/` (`.claude/rules/dados.md`) é uma só |
| Confirmação | o F10 não guarda estado entre turnos. O chamador informa `confirmed`, e sem confirmação (motivo diferente de `complaint`) o F10 devolve `confirmation_required` sem ler nem gravar | guardar a oferta pendente em um arquivo próprio do F10 | O F05 reenvia motivo, resumo e pedido depois do "sim", com o contexto que tem no histórico do F11. Em troca, o F10 não depende do F11 e "nada é gravado antes do aceite" pode ser verificado |
| Duplicado de motivo que pede aceite | a deduplicação só roda na gravação, depois do aceite | consultar duplicado antes de oferecer | Quem repete um pedido que não é reclamação ouve a oferta de novo e, no "sim", recebe o protocolo existente. Em troca, o caminho sem aceite continua sem E/S |
| Arquivo corrompido | renomear e começar um arquivo novo só com o registro corrente. A sequência do dia considera os protocolos do arquivo renomeado | copiar as linhas válidas para o arquivo novo | As linhas antigas ficam só no `.broken-*`, para a equipe conferir. Em troca, nenhuma linha aparece nos dois arquivos e nenhum protocolo se repete |
| Contato | telefone ou e-mail validado e normalizado. O que não for contato válido é descartado e o registro segue | recusar o encaminhamento | O cliente pode precisar repetir o contato. Em troca, um CPF ou cartão digitado como contato nunca é gravado (PRD §6 F10, Error Handling) |
| Fatos | `protocol` (valor `ENC-...`, origem `handoffs.jsonl`) e `deadline` (valor `24 horas úteis`, origem `manual §7.3`). Na falha, `contact` (valor `(67) 3321-4500`, origem `manual §7`) | um fato `policy` com a frase "retorno em até 24 horas úteis" | O validador do F09 extrai "24 horas úteis" e o protocolo da resposta e os encontra na lista de valores permitidos. A frase completa sai no campo `return_notice` |
| API | síncrona. Quem chama em código `async` usa `asyncio.to_thread` | API `async` própria | Segue a regra de E/S de `.claude/rules/convencoes-python.md` sem duplicar a trava em asyncio |

### Suposições e decisões (modo batch)

Este spec foi gerado sem entrevista, pela Política de Aceite Automático do `spec-writer`. Cada item abaixo responde a algo que o PRD não fixou e nomeia a linha da política que o produziu. Todos ficam para o dono revisar e, se for o caso, mudar.

1. **Escopo completo.** O PRD não divide o F10 em Core e Full. (política: caso de borda "PRD has no Core Scope / Full Scope blocks")
2. **Biblioteca `filelock`** para a "gravação atômica com bloqueio de arquivo". O piso de versão é o major.minor resolvido no `uv.lock`, como nas outras dependências (spec do F01, §4). É uma biblioteca utilitária pequena, justificada aqui (`.claude/rules/convencoes-python.md` §Dependências). (política: "Feature requires new technology not present in the codebase")
3. **Escrita por reescrita atômica** sob a trava, com temporário e troca. A regra de dados exige temporário e renomeação para tudo em `.history/`. (política: "Technical decisions with a clear recommendation from spec-writer")
4. **Confirmação sem estado no F10.** O chamador informa `confirmed`, e nada é lido ou gravado antes do aceite. Guardar a oferta pendente entre turnos é papel do F05. É o Padrão de Preparação: o F10 não depende do F11. (política: "Technical decisions with a clear recommendation from spec-writer")
5. **Deduplicação só depois do aceite** nos motivos que pedem confirmação (tabela acima). (política: "Technical decisions with a clear recommendation from spec-writer")
6. **Janela de duplicidade inclusiva:** é duplicado quando `0 ≤ agora − created_at ≤ 10 min`. Pedido ausente casa com pedido ausente, e só contam os registros `open` do arquivo corrente. (política: "Partial PRD specifications")
7. **Contato anexado ao duplicado.** Se o registro reaproveitado não tem contato e a solicitação traz um contato válido, o contato é gravado nele. Um contato que já existe nunca é sobrescrito, e isso é silencioso: se o registro reaproveitado já tem contato e o cliente passa outro contato válido, o novo é descartado e o resultado continua dizendo `contact_recorded=true` (o registro tem um contato, só não é o novo). Comportamento mantido de propósito, sem mudança, apontado na revisão da PR #19 (02-11-2026). Quem orquestra (F05) não deve afirmar ao cliente que o contato novo foi o gravado. A Experiência do PRD registra a reclamação e só depois pergunta o contato. (política: "Partial PRD specifications")
8. **Regras de higienização do resumo:** lista fechada aplicada na ordem da §6 (senha, cartão, CPF, telefone e e-mail), com a marca `[removido]` para senha, cartão e CPF. A senha é detectada por palavra-chave, e a palavra-chave é o gatilho: tudo que vem depois dela, até o fim da frase, é o valor e vira `[removido]` (decisão do dono ao revisar a PR #19, 02-11-2026, para reforçar a higienização). Fim da frase é uma quebra de linha ou um `.`, `!` ou `?` seguido de espaço ou do fim do texto; vírgula e ponto e vírgula não encerram a frase. A remoção também termina antes da próxima palavra-chave, e os conectores `e`, `ou`, `o`, `a`, `meu`, `minha`, `também`, `do`, `da` e `de` logo antes dela ficam de fora (por isso `Minha senha: abc123 e o cvv 987.` continua dando `Minha senha: [removido] e o cvv [removido].`). Palavra-chave sem valor (`Esqueci minha senha, preciso trocar.`) não muda o texto; `código de segurança` vale com ou sem acento. Quem escreve a senha em outra frase, ou sem palavra-chave, não é pego: a higienização é uma rede de segurança, não um classificador. CPF e cartão são detectados com qualquer separador (1 a 3 espaços, hífens ou pontos entre grupos de dígitos): 13 a 19 dígitos são cartão, e 11 dígitos são CPF. Em grupos, 11 dígitos só contam como CPF com no máximo 4 grupos e nenhum de 1 dígito, e, se o primeiro grupo tiver 2 dígitos (forma de DDD de telefone), só com dígitos verificadores válidos; o resto segue para a máscara de telefone. O telefone é mascarado com a máscara do F01 por causa da Regra 10. Protocolos `ENC-AAAAMMDD-NNNN` citados são preservados, porque a máscara de telefone do F01 os alcança (ver "Achados"). O e-mail também é mascarado no resumo (`fulana.teste@exemplo.com` vira `f***@exemplo.com`, com o `mask_email` do F01): a exceção da Regra 10 grava o contato inteiro só em `contact`, e o resumo vem do F05 e pode trazer o e-mail digitado na mensagem. Decidido pelo dono em 01-11-2026, ao revisar a PR #17 (opção A). O histórico do F11 não mascara e-mail; essa diferença é intencional, porque o resumo é o campo que a equipe lê. (política: "Partial PRD specifications")
9. **Corte do resumo:** a higienização vem antes do corte, para não sobrar pedaço de número. O texto passa de 300 caracteres? Ficam os 299 primeiros mais `…`. Os espaços são colapsados, e um resumo vazio vira `Resumo não informado.`. (política: "Partial PRD specifications")
10. **Contato:** aceita e-mail (até 254 caracteres, gravado em minúsculas) ou telefone brasileiro (com ou sem `+55` e DDD; celular de 9 dígitos começando em 9, fixo de 8 dígitos começando de 2 a 5). O telefone é gravado como `(67) 99789-0123`, `(67) 3321-4500` ou `99789-0123`. Onze dígitos que formam um CPF válido (dígitos verificadores) são descartados, mesmo com forma de celular. Qualquer outra coisa é descartada, e o registro segue. (política: "Partial PRD specifications")
11. **Contato completo gravado (Regra 10 × PRD §6 F10): decidido pelo dono em 01-11-2026.** O PRD manda gravar o "contato deixado pelo cliente (opcional, telefone ou e-mail)" para a equipe dar o retorno. A Regra 10, na redação original, mandava mascarar o telefone antes de qualquer gravação, e sua fonte era o telefone de verificação do F04 e do F11. O dono decidiu manter o PRD e o contrato: o contato completo é gravado só no campo `contact` de `handoffs.jsonl`, porque um telefone mascarado não serve para o retorno. Resumo, logs, histórico, estado e o que vai ao modelo nunca levam o telefone completo. A Regra 10 ganhou essa exceção explícita no `.claude/` (pelo rascunho e pelo `render`), e `SVC-CONTACT-01` fica como está. (política: "Partial PRD specifications"; decidido e registrado em 01-11-2026)
12. **Protocolo:** a data é a data local do relógio da aplicação (America/Campo_Grande). A sequência é o maior NNNN do dia entre os protocolos do arquivo mais 1, contando o campo `protocol` das linhas válidas e os protocolos citados nas linhas inválidas. O limite é 9999 por dia, e passar dele é falha de gravação. (política: "Partial PRD specifications")
13. **Arquivo corrompido:** é inválida a linha que não é JSON, que não é um objeto ou que não cumpre o esquema da §6. Linha em branco é ignorada, e campo extra também. O arquivo vira `handoffs.jsonl.broken-<AAAAMMDDTHHMMSS>`, com o carimbo do relógio da aplicação e `-2`, `-3` e assim por diante quando o nome já existe. O arquivo novo leva só o registro corrente, e a deduplicação não consulta o arquivo renomeado. (política: "Partial PRD specifications")
14. **Espera da trava:** 5 s, ajustável na construção do serviço. Não é variável de ambiente, então não entra nos quatro lugares exigidos para configuração nova (`.claude/rules/arquitetura.md`). Esgotada, é falha de gravação. Cabe no prazo total de 45 s por mensagem e não é limite de domínio, então não entra em `limites-criticos.md`. (política: "Partial PRD specifications")
15. **Validação da entrada:** a sessão precisa ter o formato da Regra 15, e só o formato é conferido, porque a emissão é do F11, fora do fechamento de dependências. O pedido vai de 1 a 999999, como na extração do F04, e o motivo vem da lista fechada. Entrada inválida é erro de validação, e nada é gravado. O pedido não é conferido nos dados, porque o F02 não é dependência do F10. (política: "Technical decisions with a clear recommendation from spec-writer")
16. **Fatos e textos fixos:** os fatos seguem a tabela acima. `OFFER_QUESTION` e `CONTACT_QUESTION` vêm da Experiência e das Capabilities do PRD. O WhatsApp `(67) 3321-4500` é uma constante do próprio F10, porque F05 e F08 não são dependências dele. (política: "Technical decisions with a clear recommendation from spec-writer")
17. **Prazo de 24 horas úteis para todos os motivos:** suposição do próprio PRD (política 7.3 para reclamações, estendida aos demais motivos).
18. **Logs:** levam protocolo, motivo, sessão, pedido, estado e tipo do erro. Nunca levam o resumo nem o contato (Regras 10 e 14). (política: "Technical decisions with a clear recommendation from spec-writer")
19. **Superfícies do contrato:** `Service`, cujo consumidor é o F05, e `Repository`, extensão já usada pelo F01, para o `git check-ignore`. Não há HTTP nem CLI, que o PRD não pede ao F10. (política: "Contract surface set ambiguous")
20. **Quality gate:** `make check`, detectado no `Makefile` e no `CLAUDE.md`. (política: "Quality gates clarification (detected gates)")
21. **Organização:** subpacote `src/sustenido_sdr/handoff/`, com testes espelhados em `tests/unit/handoff/` (spec do F01 §3, "Convenções fixadas"). O estado de teste é semeado escrevendo `handoffs.jsonl` em um diretório temporário, como o F01 faz com a cópia de `data/`, sem arquivos novos em `tests/fixtures/`. (política: "Technical decisions with a clear recommendation from spec-writer")
22. **API síncrona** (`.claude/rules/convencoes-python.md` §E/S). (política: "Technical decisions with a clear recommendation from spec-writer")

### Achados e propostas (responsável: dono)

- **A máscara de telefone do logger do F01 alcança o protocolo.** `mask_phone("ENC-20260220-0001")` devolve `ENC-*****-0220-0001` (conferido em 01-11-2026), porque os 8 dígitos da data casam com um telefone sem DDD. Nos logs, o protocolo sai parcialmente mascarado. A falha é segura (mascara demais), mas atrapalha cruzar o log com o registro. O logger é zona vermelha do F01 (Regra 14), então a correção fica fora do F10. Proposta: a máscara de telefone ignorar o padrão `ENC-\d{8}-\d{4}`, com teste. Gatilho: antes do F05 usar os logs de encaminhamento na operação, ou na revisão da onda 2, o que vier primeiro. Até lá, o contrato do F10 não afirma o protocolo no texto dos logs, e o resumo preserva o protocolo por regra própria (decisão 8).
- **Contato completo e a Regra 10:** resolvido, ver decisão 11 (exceção aprovada pelo dono).
- **Escrita atômica e `.broken-*` em comum com o F11.** F10 e F11 são da mesma onda e não dependem um do outro, então o F10 tem implementação própria. Proposta: unificar em um utilitário comum do F01, ou alinhar o formato do carimbo `.broken-<AAAAMMDDTHHMMSS>`. Gatilho: depois do merge da onda 2.

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/handoff/__init__.py` | New | API pública do encaminhamento | Reexporta `HandoffService`, `build_handoff_service`, `HandoffRequest`, `HandoffOutcome`, `HandoffOutcomeStatus`, `HandoffReason` e os textos fixos |
| `src/sustenido_sdr/handoff/models.py` | New | Tipos | Enums `HandoffReason` e `HandoffOutcomeStatus`; `HandoffRequest` (entrada imutável, validada na criação); `HandoffRecord` (esquema da linha do arquivo); `HandoffOutcome` (resultado imutável, com a propriedade `registered`) |
| `src/sustenido_sdr/handoff/sanitize.py` | New | Higienização | `sanitize_summary(text)` e `normalize_contact(text)` com as regras da §6; constantes `REMOVED_MARK` e `EMPTY_SUMMARY_TEXT`; usa `SUMMARY_MAX_CHARS`, definida em `models.py` |
| `src/sustenido_sdr/handoff/store.py` | New | Arquivo de encaminhamentos | `HandoffStore`: cria o diretório, obtém a trava com espera máxima, lê e valida as linhas, renomeia o arquivo corrompido, grava em temporário e troca; função de troca injetável na construção (mecanismo de teste); `HandoffStoreError` para falhas de E/S e de trava |
| `src/sustenido_sdr/handoff/service.py` | New | Regras do encaminhamento | `HandoffService.request(request)`: confirmação, deduplicação com anexo de contato, sequência do dia, fatos, resultado de falha e logs sem dado pessoal; `build_handoff_service(settings, clock)`; textos fixos e limites nomeados no topo do módulo |

**Projeto e repositório:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `pyproject.toml` | Modified | Dependências | Acrescenta `filelock>=<major.minor do uv.lock>` às dependências de execução (a suíte do F01 exige piso de versão e declaração de todo import de terceiros) |
| `uv.lock` | Modified | Versões exatas | Regenerado com o `filelock` |
| `README.md` | Modified | Documentação | Decisões técnicas, suposições e limitações do encaminhamento (§3) |

**Testes:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `tests/unit/handoff/__init__.py` | New | Pacote de testes | Espelha o subpacote |
| `tests/unit/handoff/conftest.py` | New | Fixtures | Diretório do histórico temporário, relógio fixo em `2026-02-20T10:00` (America/Campo_Grande), serviço pronto, ajudantes que semeiam e leem as linhas de `handoffs.jsonl` |
| `tests/unit/handoff/test_sanitize.py` | New | Unit | Higienização do resumo e do contato |
| `tests/unit/handoff/test_store.py` | New | Unit/integração com arquivos | Trava, escrita atômica, recuperação de arquivo corrompido, concorrência e `git check-ignore` |
| `tests/unit/handoff/test_service.py` | New | Unit | Confirmação, protocolo, deduplicação, fatos, falha, logs e fábrica |

## 5. API Contracts

O F10 não expõe HTTP nem CLI. O contrato público é a interface Python consumida pelo F05.

### `build_handoff_service(settings, clock) -> HandoffService`

- Usa `settings.history_dir` (padrão `.history`, do F01). O arquivo fica em `<history_dir>/handoffs.jsonl`.
- Nada é lido nem gravado na construção.

### `HandoffService(history_dir, clock, *, lock_timeout_seconds=5.0, replace_file=os.replace)`

- `lock_timeout_seconds`: espera máxima pela trava do arquivo.
- `replace_file`: a troca atômica (origem, destino). Só os testes a substituem, para simular falha de gravação.

### `HandoffService.request(request: HandoffRequest) -> HandoffOutcome`

**Request (`HandoffRequest`, imutável, validado na criação):**

| Field | Type | Required | Validation | Description |
|-------|------|----------|------------|-------------|
| `session_id` | `str` | Yes | `^[A-Za-z0-9_-]{6,64}$` (só o formato; a emissão é do F11) | ID da sessão do cliente |
| `reason` | `HandoffReason` | Yes | um dos 8 motivos | Motivo do encaminhamento |
| `summary` | `str` | Yes | qualquer texto; higienizado e limitado a 300 caracteres antes de gravar | Resumo do caso, montado pelo chamador |
| `order_id` | `int \| None` | No | de 1 a 999999 | Número do pedido |
| `contact` | `str \| None` | No | telefone ou e-mail; o resto é descartado | Contato deixado pelo cliente para o retorno |
| `confirmed` | `bool` | No (padrão `false`) | — | O cliente aceitou o encaminhamento; ignorado quando o motivo é `complaint` |

**Request Example** (campos do `HandoffRequest`):

```json
{
  "session_id": "k3f9a2x7qm",
  "reason": "warranty",
  "summary": "Quer acionar a garantia do fabricante do ukulele do pedido 7.",
  "order_id": 7,
  "contact": "67 99789-0123",
  "confirmed": true
}
```

**Response (`HandoffOutcome`, imutável):**

| Field | Type | Description |
|-------|------|-------------|
| `status` | `HandoffOutcomeStatus` | `registered`, `duplicate`, `confirmation_required` ou `failed` |
| `protocol` | `str \| None` | O protocolo; só em `registered` e `duplicate` |
| `facts` | `tuple[Fact, ...]` | `registered` e `duplicate`: fato `protocol` e fato `deadline`; `failed`: só o fato `contact` do WhatsApp; `confirmation_required`: vazio |
| `return_notice` | `str \| None` | `retorno em até 24 horas úteis`; só em `registered` e `duplicate` |
| `offer_question` | `str \| None` | `Quer que eu encaminhe para a equipe?`; só em `confirmation_required` |
| `ask_contact` | `bool` | `true` quando o encaminhamento está registrado (novo ou duplicado) e o registro não tem contato |
| `contact_recorded` | `bool` | `true` quando o registro tem contato depois da chamada |
| `failure_message` | `str \| None` | O texto fixo de falha; só em `failed` |
| `registered` (propriedade) | `bool` | `true` em `registered` e `duplicate`; é o único sinal de que o pedido está registrado |

**Response Example (`registered`):**

```json
{
  "status": "registered",
  "protocol": "ENC-20260220-0001",
  "facts": [
    {"kind": "protocol", "value": "ENC-20260220-0001", "label": "protocolo do encaminhamento", "source": "handoffs.jsonl"},
    {"kind": "deadline", "value": "24 horas úteis", "label": "prazo de retorno da equipe", "source": "manual §7.3"}
  ],
  "return_notice": "retorno em até 24 horas úteis",
  "offer_question": null,
  "ask_contact": true,
  "contact_recorded": false,
  "failure_message": null
}
```

**Response Example (`confirmation_required`):**

```json
{
  "status": "confirmation_required",
  "protocol": null,
  "facts": [],
  "return_notice": null,
  "offer_question": "Quer que eu encaminhe para a equipe?",
  "ask_contact": false,
  "contact_recorded": false,
  "failure_message": null
}
```

**Response Example (`failed`):**

```json
{
  "status": "failed",
  "protocol": null,
  "facts": [
    {"kind": "contact", "value": "(67) 3321-4500", "label": "WhatsApp da loja", "source": "manual §7"}
  ],
  "return_notice": null,
  "offer_question": null,
  "ask_contact": false,
  "contact_recorded": false,
  "failure_message": "Não consegui registrar agora. Chama a equipe no WhatsApp (67) 3321-4500 que eles resolvem."
}
```

**Textos fixos e limites (constantes nomeadas no topo de `service.py` e `sanitize.py`):**

| Constante | Valor | Origem |
|---|---|---|
| `RETURN_DEADLINE` | `24 horas úteis` | PRD §6 F10; `limites-criticos.md` |
| `RETURN_NOTICE` | `retorno em até 24 horas úteis` | PRD §6 F10 |
| `OFFER_QUESTION` | `Quer que eu encaminhe para a equipe?` | PRD §6 F10, Capabilities |
| `CONTACT_QUESTION` | `Quer deixar um telefone ou e-mail pra gente te chamar?` | PRD §6 F10, Experience |
| `FAILURE_MESSAGE` | `Não consegui registrar agora. Chama a equipe no WhatsApp (67) 3321-4500 que eles resolvem.` | PRD §6 F10, Error Handling |
| `STORE_WHATSAPP` | `(67) 3321-4500` | CLAUDE.md; manual §7 |
| `SUMMARY_MAX_CHARS` (em `models.py`, usada por `sanitize.py` e pelo esquema do registro) | `300` | PRD §6 F10; `limites-criticos.md` |
| `DEDUP_WINDOW` | 10 minutos | PRD §6 F10; `limites-criticos.md` |
| `LOCK_TIMEOUT_SECONDS` | `5` | decisão 14 |
| `MAX_DAILY_SEQUENCE` | `9999` | decisão 12 |
| `ORDER_ID_MAX` | `999999` | PRD §6 F04 (até 6 dígitos) |
| `REMOVED_MARK` | `[removido]` | decisão 8 |
| `EMPTY_SUMMARY_TEXT` | `Resumo não informado.` | decisão 9 |

### Error Handling

| Situação | Comportamento | Resultado devolvido |
|---|---|---|
| Diretório do histórico impossível de criar ou gravar (um arquivo no caminho, sem permissão, disco cheio) | Nada é gravado; log ERROR com o tipo do erro, sem resumo nem contato | `failed`, com `failure_message`, o fato `contact` `(67) 3321-4500` e nenhum protocolo |
| Troca atômica falha (`os.replace` levanta `OSError`) | O temporário é apagado e o arquivo anterior fica intacto; log ERROR | `failed`, como acima |
| Trava não obtida em 5 s (`filelock.Timeout`, subclasse de `TimeoutError`) | Nada é lido nem gravado; log ERROR | `failed`, como acima |
| Linha inválida no arquivo (JSON inválido ou fora do esquema) | Arquivo renomeado para `handoffs.jsonl.broken-<AAAAMMDDTHHMMSS>`; log WARNING com o nome novo e a quantidade de linhas inválidas, sem o conteúdo; o registro corrente vai para um arquivo novo | `registered` |
| Renomeação do arquivo corrompido falha | Nada é gravado; log ERROR | `failed` |
| CPF, cartão ou senha no resumo | O trecho vira `[removido]` antes de gravar | Segue normalmente |
| Contato que não é telefone nem e-mail válido (inclusive CPF ou cartão) | Contato descartado (`null`); log WARNING sem o valor | `registered`, com `contact_recorded=false` e `ask_contact=true` |
| Mesma sessão, motivo e pedido em até 10 minutos | Nenhum registro novo; só o contato que faltava é anexado | `duplicate`, com o protocolo existente |
| Falha ao anexar o contato no duplicado | Registro existente intacto; log ERROR | `duplicate`, com `contact_recorded=false` |
| A sequência do dia passaria de 9999 | Nada é gravado; log ERROR | `failed` |
| Entrada inválida (sessão fora do formato, pedido fora de 1 a 999999, motivo fora da lista) | Erro de validação ao montar a solicitação; nada é lido nem gravado | Exceção (erro de programação do chamador) |

Os logs do F10 levam protocolo, motivo, sessão, pedido, estado e tipo do erro, e nunca o resumo nem o contato. O texto passa pelo logger com máscara do F01. Enquanto a proposta da §3 ("Achados") não for decidida, o protocolo aparece parcialmente mascarado nos logs.

## 6. Data Model

Não há banco de dados. O F10 persiste um arquivo de linhas JSON no diretório do histórico.

### Arquivos em `<history_dir>`

| Arquivo | Conteúdo | Vida |
|---|---|---|
| `handoffs.jsonl` | Um registro por linha, UTF-8, terminado em `\n`, chaves na ordem da tabela abaixo, acentos sem escape (`ensure_ascii` desligado) | Permanente no piloto, fora do git (`.history/`) |
| `handoffs.jsonl.lock` | Arquivo da trava (`filelock`) | Criado na primeira gravação; pode continuar no disco |
| `handoffs.jsonl.broken-<AAAAMMDDTHHMMSS>[-N]` | Cópia intacta de um arquivo que tinha linha inválida | Permanente, para a equipe conferir |
| `handoffs.jsonl.<aleatório>.tmp` | Temporário da escrita atômica | Removido ao fim de cada gravação, com ou sem falha |

### Registro (`HandoffRecord`, uma linha)

| Campo | Tipo JSON | Nulo | Regra |
|---|---|---|---|
| `protocol` | string | Não | `^ENC-[0-9]{8}-[0-9]{4}$`; os 8 dígitos são a data local de `created_at` (`AAAAMMDD`); sequência de `0001` a `9999` no dia |
| `created_at` | string | Não | ISO 8601 com deslocamento e precisão de segundos, no fuso America/Campo_Grande (`2026-02-20T10:00:00-04:00`) |
| `session_id` | string | Não | `^[A-Za-z0-9_-]{6,64}$` |
| `reason` | string | Não | Um dos 8 motivos |
| `summary` | string | Não | De 1 a 300 caracteres, já higienizado |
| `order_id` | integer | Sim | De 1 a 999999 |
| `contact` | string | Sim | Telefone formatado ou e-mail em minúsculas (decisão 10) |
| `status` | string | Não | Sempre `open` no piloto |

**Exemplo de linha:**

```json
{"protocol":"ENC-20260220-0001","created_at":"2026-02-20T10:00:00-04:00","session_id":"k3f9a2x7qm","reason":"complaint","summary":"Cliente chateado: o pedido 8 atrasou e ninguém avisou.","order_id":8,"contact":null,"status":"open"}
```

**Restrições (garantidas em código, sob a trava):**

| Restrição | Definição | Propósito |
|---|---|---|
| Protocolo único | Sequência do dia = maior NNNN do dia entre os protocolos do arquivo + 1 (decisão 12) | Nenhum protocolo se repete, nem depois de uma recuperação |
| Duplicidade | Chave (`session_id`, `reason`, `order_id`) com `status = open` e `0 ≤ agora − created_at ≤ 10 min` | Sem registro duplicado da mesma solicitação (PRD §6 F10) |
| Uma linha por registro | Cada registro é um objeto JSON em uma única linha | A equipe e as ferramentas leem linha a linha |
| Arquivo nunca parcial | Conteúdo completo gravado em temporário, com `fsync`, e trocado com `os.replace` | Um leitor nunca vê linha cortada |

Uma linha é inválida quando não é JSON, não é um objeto ou não cumpre a tabela acima. Linhas em branco são ignoradas, e campos extras também.

### Higienização do resumo (nesta ordem)

| Passo | Detecta | Vira | Exemplo |
|---|---|---|---|
| 1. Senha | As palavras `senha`, `password`, `pin`, `cvv`, `cvc` e `código de segurança`/`codigo de seguranca` (sem distinção de maiúsculas, com fronteira de palavra). O que vem depois, até o fim da frase (quebra de linha, ou `.`, `!`, `?` seguido de espaço ou do fim do texto) ou até a próxima palavra-chave, é o valor; `:`, `=`, `é` e `eh` logo após a palavra ficam; espaços, pontuação final e conectores (`e`, `o`...) antes da próxima palavra-chave ficam fora | `[removido]` no lugar do valor | `senha: abc123` → `senha: [removido]`; `minha senha foi abc12345 ok` → `minha senha [removido]` |
| 2. Cartão | De 13 a 19 dígitos em grupos separados por 1 a 3 espaços, hífens ou pontos (`4111  1111`, `4111 - 1111`), sem dígito colado antes ou depois; vale a maior sequência de grupos que cabe em 19 dígitos | `[removido]` | `4111 - 1111 - 1111 - 1111` → `[removido]` |
| 3. CPF | 11 dígitos contíguos ou em grupos com os mesmos separadores (`123 456 789 09`, `123.456.789 09`, `123456.78909`), sem dígito colado antes ou depois. Em grupos, só conta se houver no máximo 4 grupos, nenhum de 1 dígito, e o primeiro grupo tiver 3 ou mais dígitos ou os dígitos verificadores forem válidos (um telefone como `67 99789-0123` segue para o passo 4) | `[removido]` | `123.456.789-09` → `[removido]` |
| 4. Telefone | Telefone brasileiro em qualquer formato (máscara `mask_phone` do F01). Protocolos `ENC-AAAAMMDD-NNNN` são protegidos antes e devolvidos intactos | `(67) *****-0123` ou `*****-0123` | `(67) 99789-0123` → `(67) *****-0123` |
| 5. E-mail | Endereço de e-mail (máscara `mask_email` do F01) | primeira letra + `***@` + domínio | `fulana.teste@exemplo.com` → `f***@exemplo.com` |
| 6. Espaços | Espaços nas pontas removidos e espaços internos colapsados | — | — |
| 7. Vazio | Texto vazio depois dos passos anteriores | `Resumo não informado.` | — |
| 8. Corte | Mais de 300 caracteres | 299 primeiros caracteres + `…` | — |

Número de pedido, protocolo, valor em reais e data não são afetados pelas regras de CPF e cartão (teste `test_irregular_separator_rules_do_not_touch_ordinary_numbers`). Ficam intactos os valores comuns: número de pedido, preço (`R$ 2.199,00`), rastreio (`BRJL5544332BR`), data (`28/02/2026`), CEP formatado (`79202-333`), prazos (`7 dias`) e protocolos. Um número de 13 dígitos sem formatação, como um telefone com `55` e DDD, é removido como cartão, o que é seguro.

### Normalização do contato

| Entrada (após remover espaços das pontas) | Regra | Gravado |
|---|---|---|
| Contém `@` | E-mail com parte local `[\w.%+-]+`, domínio com ponto e sufixo de 2 ou mais letras, até 254 caracteres | Em minúsculas (`fulana.teste@exemplo.com`) |
| Só dígitos, espaços, `( ) - . +` | Remove o `55` inicial de 12 ou 13 dígitos. Aceita: 11 dígitos (DDD de 11 a 99, sem zero na segunda posição, mais celular começando em 9); 10 dígitos (DDD mais fixo começando de 2 a 5); 9 dígitos começando em 9; 8 dígitos começando de 2 a 5. Onze dígitos que formam CPF válido são recusados | `(67) 99789-0123`, `(67) 3321-4500`, `99789-0123` ou `3321-4500` |
| Qualquer outra coisa | — | Descartado (`null`), com log WARNING sem o valor |

## 7. Testing Strategy

Os testes vêm antes do código (TDD, Regra 21), rodam sem chave e sem rede, usam diretório temporário e nunca tocam o `.history/` do repositório. O relógio é o `FixedClock` do F01, avançado explicitamente. Os valores esperados são escritos à mão a partir do PRD e das regras da §6, nunca derivados do código sob teste.

**Test File Structure:**

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/handoff/conftest.py` | Fixtures | Diretório do histórico, relógio fixo, serviço, semeadura e leitura de linhas | — |
| `tests/unit/handoff/test_sanitize.py` | Unit | `handoff.sanitize` | 100% |
| `tests/unit/handoff/test_store.py` | Unit e integração com arquivos | `handoff.store` | 95% |
| `tests/unit/handoff/test_service.py` | Unit | `handoff.service`, `handoff.models` | 95% |

**`test_sanitize.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_cpf_formatted_and_plain_are_removed` | `123.456.789-09` e `98765432100` no resumo | Ambos viram `[removido]`; o resto do texto fica igual |
| `test_card_numbers_13_to_19_digits_are_removed` | Cartões com espaço, hífen, ponto e sem separador; 13 e 19 dígitos | Todos viram `[removido]`; 12 dígitos ficam (não é cartão nem CPF) |
| `test_password_value_after_keyword_is_removed` | `senha: abc123`, `cvv 987.`, `Password=xyz` | O valor vira `[removido]`; a pontuação final fica |
| `test_password_keyword_removes_the_value_up_to_the_end_of_the_sentence` | `minha senha foi abc12345 ok`, `senha do site: Zz9!x`, `a minha password is hunter2`, `senha "abc def"`, `o codigo de seguranca 123`, duas frases e duas palavras-chave | O valor até o fim da frase vira `[removido]`; outra frase e os conectores antes da próxima palavra-chave ficam |
| `test_password_keyword_without_a_value_keeps_the_text` | `Esqueci minha senha, preciso trocar.` | Texto igual |
| `test_cpf_with_irregular_separators_is_removed` e `test_card_with_irregular_separators_is_removed` | `cpf 123 456 789 09`, `cpf 123456.78909`, `4111  1111  1111  1111`, `4111 - 1111 - 1111 - 1111` | Viram `[removido]` |
| `test_irregular_separator_rules_do_not_touch_ordinary_numbers` e `test_phone_with_spaces_is_masked_not_taken_for_a_cpf` | Pedidos, protocolo, valores em reais, datas; `67 99789-0123` | Texto igual; telefone mascarado |
| `test_phone_is_masked_and_protocol_is_preserved` | `(67) 99789-0123` e `ENC-20260219-0007` | Telefone vira `(67) *****-0123`; protocolo intacto |
| `test_email_is_masked_in_summary` | `fulana.teste@exemplo.com` no meio de uma frase, com ponto final depois | E-mail vira `f***@exemplo.com`; o resto do texto e o ponto final ficam |
| `test_ordinary_values_are_preserved` | Pedido, preço, rastreio, data, CEP formatado, prazo | Texto devolvido igual ao de entrada |
| `test_sanitizes_before_truncating` | Resumo de 320 caracteres: 290 letras, um espaço, um cartão de 16 dígitos e 13 letras | Nenhum dígito no resultado (cortar antes de higienizar deixaria 8 dígitos do cartão) |
| `test_truncates_to_300_with_ellipsis` | 450 vezes a letra `a` | 300 caracteres: 299 `a` mais `…` |
| `test_blank_summary_becomes_fixed_text` | `"   "` | `Resumo não informado.` |
| `test_contact_phone_formats_are_normalized` | `67 99789-0123`, `+55 (67) 99789-0123`, `5567997890123`, `(67) 3321-4500`, `99789-0123` | Formas gravadas da tabela da §6 |
| `test_contact_email_is_lowercased` | ` Fulana.Teste@Exemplo.com ` | `fulana.teste@exemplo.com` |
| `test_contact_with_cpf_or_card_is_discarded` | `123.456.789-09`, `4111 1111 1111 1111` | `None` |
| `test_contact_eleven_digits_forming_valid_cpf_is_discarded` | Onze dígitos com forma de celular e dígitos verificadores de CPF válidos | `None`; `67997890123` (não é CPF) é aceito |
| `test_contact_garbage_is_discarded` | `me liga`, `abc@`, `123` | `None` |

**`test_store.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_creates_history_dir_and_writes_one_json_line_per_record` | Diretório ausente; três gravações | Diretório criado; 3 linhas, cada uma um objeto JSON terminado em `\n` |
| `test_write_is_atomic_and_leaves_no_temp_file` | Gravação normal | Nenhum `*.tmp` no diretório; acentos legíveis em UTF-8 |
| `test_failed_replace_keeps_previous_file` | Troca injetada que levanta `OSError` | `HandoffStoreError`; arquivo idêntico byte a byte; nenhum temporário |
| `test_lock_timeout_is_a_write_failure` | Trava segurada por outro `FileLock`; espera de 0,2 s | `HandoffStoreError` em menos de 2 s; arquivo intacto |
| `test_invalid_json_line_renames_file_to_broken` | Linha truncada | `handoffs.jsonl.broken-20260220T110000` com o conteúdo original; arquivo novo com o registro corrente |
| `test_schema_invalid_line_renames_file_to_broken` | JSON válido com motivo `refund` e campos faltando | Mesmo tratamento |
| `test_blank_lines_are_ignored` | Arquivo com linha em branco entre registros válidos | Sem renomeação |
| `test_broken_name_gets_suffix_when_taken` | `.broken-20260220T110000` já existe | Novo nome com `-2` |
| `test_concurrent_writes_from_threads_keep_file_valid` | 20 threads gravando um registro cada, ao mesmo tempo | 20 linhas, todas objetos JSON válidos; nenhuma perdida |
| `test_handoff_files_are_gitignored` | `git check-ignore` em `.history/handoffs.jsonl`, `.lock` e `.broken-*` | Os três ignorados; pula com motivo se o git não existir |

**`test_service.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_complaint_registers_without_confirmation` | Reclamação sem `confirmed` | `registered`; linha com os campos e valores da §6 |
| `test_complaint_outcome_facts_follow_fact_contract` | Fatos do resultado | `Fact` do F01; `protocol` e `deadline` com as formas canônicas; `return_notice`; `ask_contact` |
| `test_non_complaint_reasons_need_confirmation` | Os 7 motivos, sem confirmação (parametrizado) | `confirmation_required`; `offer_question`; o diretório continua vazio |
| `test_confirmed_warranty_is_registered` | `warranty` com `confirmed=True` | `registered`; linha com `reason` `warranty` |
| `test_contact_is_optional` | Com telefone, com e-mail e sem contato | As três gravadas; `contact` normalizado ou `null` |
| `test_invalid_contact_is_discarded_and_record_kept` | Contato `123.456.789-09` | `registered`; `contact` `null`; `contact_recorded=False` |
| `test_duplicate_within_ten_minutes_reuses_protocol` | Relógio em `10:10:00` sobre registro de `10:00` | `duplicate`; mesmo protocolo; 1 linha |
| `test_after_ten_minutes_gets_new_protocol` | Relógio em `10:10:01` | `registered`; `ENC-20260220-0002` |
| `test_different_session_reason_or_order_is_not_duplicate` | Outro pedido, outro motivo, outra sessão, sem pedido (parametrizado) | `registered`; `ENC-20260220-0002` |
| `test_duplicate_attaches_missing_contact` | Duplicado com contato, registro sem contato | `duplicate`; contato gravado; demais campos intactos |
| `test_duplicate_never_overwrites_existing_contact` | Duplicado com outro contato | Contato original mantido |
| `test_protocol_sequence_per_day` | Registros `0001` e `0002` de 20/02 e `0007` de 19/02 | Próximo é `ENC-20260220-0003` |
| `test_protocol_sequence_restarts_on_new_day` | Relógio em 21/02 | `ENC-20260221-0001` |
| `test_protocol_uses_campo_grande_date` | Relógio em `2026-02-20T23:30-04:00` | `ENC-20260220-0001`; `created_at` com `-04:00` |
| `test_sequence_counts_protocols_cited_in_invalid_lines` | Linha inválida citando `ENC-20260220-0001` | Próximo é `ENC-20260220-0002` |
| `test_daily_sequence_limit_is_a_write_failure` | Registro `ENC-20260220-9999` semeado | `failed`; nada gravado |
| `test_concurrent_requests_get_distinct_protocols` | 20 threads, cada uma com uma sessão diferente, pedindo encaminhamento ao mesmo tempo | 20 resultados `registered` com protocolos distintos, de `ENC-20260220-0001` a `ENC-20260220-0020` |
| `test_write_failure_returns_fallback_without_protocol` | `history_dir` apontando para um arquivo comum | `failed`; `protocol` e `return_notice` nulos; fato `contact` `(67) 3321-4500`; `failure_message`; log ERROR |
| `test_logs_never_contain_summary_or_contact` | Reclamação com resumo e telefone, logs em DEBUG | O texto do resumo e o contato, nem mascarado, não aparecem nos logs |
| `test_invalid_request_is_rejected` | Sessão `abc`, pedido 0 e pedido 1000000 | Erro de validação; nada gravado |
| `test_factory_uses_history_dir_from_settings` | Configuração sem `HISTORY_DIR` em diretório de trabalho temporário | Arquivo em `.history/handoffs.jsonl` |
