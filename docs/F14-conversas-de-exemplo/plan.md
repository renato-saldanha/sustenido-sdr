# Implementation Plan: F14. Conversas de Exemplo

**Prerequisites:**
- F13 implementado e integrado na branch (o `sustenido-sdr chat` com `--save`), com o F05 e as funcionalidades de F01 a F11 por trás dele
- Python 3.11 ou superior e `uv`, com o projeto instalado por `uv sync`; GNU make para o alvo `check`
- Nenhuma dependência nova e nenhuma variável de ambiente nova
- Para gerar os exemplos (etapa 2): um `.env` na raiz do repositório, fora do git, com uma `GOOGLE_API_KEY` válida, e rede; quem tem a chave executa o script (Regras 14 e 28: o valor da chave nunca é lido nem impresso)
- **Zona vermelha adjacente** (Regras 10, 11, 14, 28 e 29): os exemplos publicam conversas com dados fictícios de clientes; avisar antes de mexer nisso, provar a máscara e a ausência de dado pessoal e de chave, e marcar a entrega (spec §1)

### Stage 1: Script de geração

**1. Cenários e teto** - Criar o script de geração com os 5 cenários da §3 da spec (mensagens, datas de referência, títulos, cenário, marcação de não trivial e nota) e o teto de mensagens por cenário e por execução, conferido antes de qualquer chamada (Regra 26).

**2. Execução da CLI e conferência** - Implementar a execução da CLI real por subprocesso, um processo por cenário, com o ambiente do cenário e as mensagens pela entrada padrão, e a conferência da transcrição gravada com falha fechada, conforme o Fluxo e o Error Handling da §5 da spec.

**3. Enquadramento** - Implementar o cabeçalho em inglês, a cópia da transcrição sem alteração e a nota final no formato da §6 da spec, e as opções de cenários, pasta de saída, pausa e modo do modelo.

### Stage 2: Exemplos

**4. Geração com o Gemini real** - Executar o script uma vez, da raiz do repositório, com a chave e a pausa padrão, e regenerar só o cenário que falhar, dentro do teto da execução.

**5. Revisão manual** - Conferir cada exemplo pelo roteiro da §7 da spec (valores contra os dados e transcrição contra o histórico da sessão) e confirmar que a conversa demonstra o que a nota diz; o que divergir é gerado de novo, nunca editado.

**6. Conferência dos exemplos versionados** - Acrescentar a conferência sem LLM dos 5 exemplos (arquivos, cabeçalho, coerência com a transcrição, cobertura, máscara, dado pessoal e chave), versionada junto dos exemplos, conforme a §7 da spec.

### Stage 3: Documentação

**7. Documentação da funcionalidade** - Preencher a seção "Exemplos de interação" do `README.md` (lista dos 5 exemplos, como regenerar, custo e conferência manual), registrar a etapa no `DEVLOG.md` e atualizar o item 5 do `CHECKLIST.md`. Conferir um a um os documentos que a funcionalidade pode deixar velhos e propor ao dono a pasta `scripts/` no `core.md` (pelo rascunho e pelo `render`, nunca à mão).
