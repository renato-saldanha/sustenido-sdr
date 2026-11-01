#!/usr/bin/env python3
"""Autoteste do init-claude-rules. Cria projetos descartáveis em diretório temporário.

Uso: python selftest.py        (sai com 0 se tudo passou)
Não toca no projeto real, não usa rede e não chama o claude.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("initrules", HERE / "initrules.py")
ir = importlib.util.module_from_spec(spec)
sys.modules["initrules"] = ir
spec.loader.exec_module(ir)

PRD_PT = """# Meu Produto

## 1. Resumo Executivo
Texto.

## 2. Problema e Oportunidade
Texto.

## 3. Público-alvo
Texto.

## 4. Objetivos
Texto.

## 5. Histórias de Usuário
### F01. Atendimento
Texto.

## 6. Funcionalidades
### F01. Atendimento
Texto.
### F02. Consulta de dados
Texto.

## 7. Fora de Escopo
Texto.

## 8. Grafo de Dependências
Texto.

## 9. Critérios de Aceite
Texto.
"""

FILLS = {
    "REGRAS_DE_DOMINIO": "- [escopo-do-pedido] **Só consulta dados da loja.** Texto. (fonte: PRD §6 F02)\n"
                         "- [politica-troca] **Troca segue a política.** Texto. (fonte: PRD §6 F01)",
    "PROJETO": "Produto de teste.", "ARQUITETURA": "A definir.", "STACK": "Python.",
    "ESTRUTURA": "src/ e tests/.", "COMANDOS": "pytest.",
    "TABELA_ZONAS": "| Troca ({{R:politica-troca}}) | src/agent/ | resposta errada |",
    "TABELA_LIMITES": "| Mensagem | 4096 caracteres | corta |",
    "PATHS_DE_TESTE": '  - "tests/**"',
    "PASTAS_DE_TESTE": "tests/",
    "PATHS_DA_ARQUITETURA": '  - "src/**"', "PATHS_DE_DADOS": '  - "data/**"',
    "PATHS_DE_IA": '  - "src/agent/**"', "PATHS_DE_INTEGRACAO": '  - "src/integrations/**"',
    "CAMADAS": "| Camada | O que contém | Não pode |\n|---|---|---|\n| a | b | c |",
}
PLACEHOLDER = re.compile(r"<<([A-Z0-9_]+):[^<>]*>>")

results: list = []


def run(argv):
    buf = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        try:
            code = ir.main(argv)
        except SystemExit as e:  # argparse
            code = e.code if isinstance(e.code, int) else 2
    return code, buf.getvalue() + err.getvalue()


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("  ok   " if cond else "  FALHA ") + name + (f"  [{detail}]" if (detail and not cond) else ""))


def base_flags(**over):
    f = {k: False for k in ir.KNOWN_BOOL}
    f.update({k: "" for k in ir.KNOWN_STR})
    f.update({"lang": "python", "delivery": "pr", "idioma": "pt-BR", "projeto": "Teste",
              "verify_cmd": "pytest", "test_cmd": "pytest", "has_tests": True, "agent_revisor_pr": True})
    f.update(over)
    return f


def new_project(prd=True):
    root = Path(tempfile.mkdtemp(prefix="irules-"))
    (root / ".claude").mkdir()
    if prd:
        (root / "docs").mkdir()
        (root / "docs" / "PRD.md").write_text(PRD_PT, encoding="utf-8")
    return root


def fill_stage(stage: Path, flags: dict, only_active=True):
    (stage / "flags.json").write_text(json.dumps(flags), encoding="utf-8")
    for p in list(stage.glob("rules/*.md")) + list(stage.glob("agents/*.md")):
        t = p.read_text(encoding="utf-8")
        t = PLACEHOLDER.sub(lambda m: FILLS.get(m.group(1), ""), t)
        p.write_text(t, encoding="utf-8")


def build(root: Path, flags: dict, extra=()):
    stage = root / ".claude" / ".stage"
    code, o = run(["stage", "--root", str(root), "--stage", str(stage), "--force"])
    assert code == 0, o
    fill_stage(stage, flags)
    return stage, run(["render", "--root", str(root), "--stage", str(stage), *extra])


def tree(root):
    return sorted(str(p.relative_to(root)) for p in (root / ".claude").rglob("*") if p.is_file()
                  and ".stage" not in p.parts)


# ---------------------------------------------------------------- testes
def t_detect():
    print("detect")
    r = new_project(prd=False)
    code, o = run(["detect", "--root", str(r)])
    d = json.loads(o)
    check("detect em projeto sem PRD retorna lista vazia", code == 0 and d["prd_candidatos"] == [])
    r2 = new_project()
    (r2 / "pyproject.toml").write_text("[tool.pytest.ini_options]\n[tool.ruff]\n", encoding="utf-8")
    (r2 / "Makefile").write_text("verificar:\n\techo ok\n", encoding="utf-8")
    code, o = run(["detect", "--root", str(r2)])
    d = json.loads(o)
    c = d["prd_candidatos"][0]
    check("detect acha o PRD com 9 seções em pt-BR", c["score"] == 9 and c["idioma"] == "pt-BR", str(c))
    check("detect acha features F01 e F02", c["features"] == ["F01", "F02"], str(c["features"]))
    check("detect infere python e make verificar", "python" in d["stack"]["linguagens"]
          and d["stack"]["comandos_sugeridos"][0] == "make verificar", str(d["stack"]))
    code, o = run(["detect", "--root", str(r2 / "naoexiste")])
    check("detect em raiz inexistente sai com 2", code == 2)
    shutil.rmtree(r), shutil.rmtree(r2)


def t_stage_status():
    print("stage/status")
    r = new_project()
    stage = r / ".claude" / ".stage"
    code, o = run(["stage", "--root", str(r), "--stage", str(stage)])
    check("stage cria rascunho", code == 0 and (stage / "flags.json").exists(), o)
    code, o = run(["stage", "--root", str(r), "--stage", str(stage)])
    check("stage não sobrescreve rascunho existente sem --force", code == 2, o)
    (stage / "flags.json").write_text(json.dumps(base_flags(has_llm=True)), encoding="utf-8")
    code, o = run(["status", "--stage", str(stage)])
    check("status lista arquivos ativos e campos pendentes", code == 0 and "a preencher: PROJETO" in o
          and "ia-e-prompts.md" in o and "Chaves de regra de processo" in o, o)
    check("status descarta o que as flags desligam", "rules/dados.md" in o.split("Descartados")[1], o)
    shutil.rmtree(r)


def t_happy_path():
    print("caminho feliz")
    r = new_project()
    flags = base_flags(has_zones=True, has_limits=True, has_llm=True, has_db=True, has_api=True,
                       has_integrations=True, has_arch=True)
    stage, (code, o) = build(r, flags)
    check("render conclui com 0", code == 0, o)
    files = tree(r)
    for must in ("rules/regras-inviolaveis.md", "rules/core.md", "rules/zonas-vermelhas.md",
                 "agents/revisor-de-pr.md", "agents/escritor-de-testes.md", "agents/revisor-de-prompt.md",
                 "rules/convencoes-python.md", "init-claude-rules.manifest.json"):
        check(f"gerou {must}", any(f.replace("\\", "/").endswith(must) for f in files), str(files))
    text = (r / ".claude/rules/regras-inviolaveis.md").read_text(encoding="utf-8")
    nums = [int(x) for x in re.findall(r"^(\d+)\. ", text, re.M)]
    check("regras numeradas de 1 a N sem lacuna", nums == list(range(1, len(nums) + 1)) and len(nums) >= 10, str(nums))
    check("regras de domínio vêm antes das de processo", text.index("Só consulta dados") < text.index("Pronto"))
    z = (r / ".claude/rules/zonas-vermelhas.md").read_text(encoding="utf-8")
    check("referência {{R:chave}} virou número", "Troca (2)" in z, z)
    code, o = run(["verify", "--root", str(r)])
    check("verify do resultado sai com 0", code == 0, o)
    # idempotência
    code, o = run(["render", "--root", str(r), "--stage", str(stage)])
    check("segundo render igual não gera conflito", code == 0 and "conflito" not in o.lower().split("plano")[0], o)
    check("segundo render não cria backup", not list((r / ".claude").glob(".init-claude-rules-backup-*")))
    shutil.rmtree(r)


def t_validation_failures():
    print("falhas de validação não escrevem nada")
    cases = {
        "chave duplicada": lambda t: t.replace("[politica-troca]", "[escopo-do-pedido]"),
        "regra de domínio sem fonte": lambda t: t.replace(" (fonte: PRD §6 F02)", ""),
        "referência inexistente": lambda t: t.replace("Texto. (fonte: PRD §6 F01)", "Veja {{R:nao-existe}}. (fonte: PRD §6 F01)"),
        "regra já numerada": lambda t: t.replace("- [politica-troca]", "7. [politica-troca]"),
        "fonte sem seção do PRD": lambda t: t.replace("(fonte: PRD §6 F02)", "(fonte: banana)"),
        "fonte com seção fora de 1..9": lambda t: t.replace("(fonte: PRD §6 F02)", "(fonte: PRD §99 F02)"),
    }
    for name, fn in cases.items():
        r = new_project()
        stage, _ = build(r, base_flags(), extra=["--dry-run"])
        p = stage / "rules/regras-inviolaveis.md"
        p.write_text(fn(p.read_text(encoding="utf-8")), encoding="utf-8")
        code, o = run(["render", "--root", str(r), "--stage", str(stage)])
        check(f"{name}: exit 1", code == 1, o)
        check(f"{name}: nada escrito em rules/ nem agents/",
              not (r / ".claude/rules").exists() and not (r / ".claude/agents").exists())
        shutil.rmtree(r)
    r = new_project()
    stage, _ = build(r, base_flags(), extra=["--dry-run"])
    (stage / "rules/core.md").write_text((stage / "rules/core.md").read_text(encoding="utf-8")
                                         + "\n<<ESQUECIDO: preencher>>\n", encoding="utf-8")
    code, o = run(["render", "--root", str(r), "--stage", str(stage)])
    check("campo <<...>> esquecido: exit 1", code == 1 and "sem preencher" in o, o)
    (stage / "rules/core.md").write_text((stage / "rules/core.md").read_text(encoding="utf-8")
                                         .replace("<<ESQUECIDO: preencher>>", "<!--if:has_llm--> inline <!--endif-->"),
                                         encoding="utf-8")
    code, o = run(["render", "--root", str(r), "--stage", str(stage)])
    check("condicional no meio da linha é recusada", code == 1 and "sozinha na linha" in o, o)
    shutil.rmtree(r)
    for name, flags, frag in [
        ("delivery inválido", base_flags(delivery="x"), "delivery"),
        ("has_tests sem test_cmd", base_flags(test_cmd=""), "test_cmd"),
        ("flag desconhecida", {**base_flags(), "tem_gato": True}, "desconhecida"),
        ("idioma vazio", base_flags(idioma=""), "idioma"),
    ]:
        r = new_project()
        stage, _ = build(r, base_flags(), extra=["--dry-run"])
        (stage / "flags.json").write_text(json.dumps(flags), encoding="utf-8")
        code, o = run(["render", "--root", str(r), "--stage", str(stage)])
        check(f"flags: {name}", code == 1 and frag in o, o)
        shutil.rmtree(r)
    r = new_project()
    code, o = run(["render", "--root", str(r), "--stage", str(r / "nao-existe")])
    check("rascunho inexistente: exit 2", code == 2, o)
    shutil.rmtree(r)


def t_conflicts():
    print("conflitos e regeneração")
    r = new_project()
    flags = base_flags()
    stage, (code, o) = build(r, flags)
    assert code == 0, o
    core = r / ".claude/rules/core.md"
    core.write_text(core.read_text(encoding="utf-8") + "\nEDITADO PELO DONO\n", encoding="utf-8")
    # muda o rascunho para forçar diferença
    (stage / "rules/core.md").write_text((stage / "rules/core.md").read_text(encoding="utf-8") + "\nnovo\n", encoding="utf-8")
    code, o = run(["render", "--root", str(r), "--stage", str(stage)])
    check("arquivo editado à mão: abort, exit 3", code == 3 and "core.md" in o, o)
    check("abort não altera o arquivo editado", "EDITADO PELO DONO" in core.read_text(encoding="utf-8"))
    code, o = run(["render", "--root", str(r), "--stage", str(stage), "--on-conflict", "skip"])
    check("skip: exit 0 e arquivo editado preservado", code == 0 and "EDITADO PELO DONO" in core.read_text(encoding="utf-8"), o)
    code, o = run(["render", "--root", str(r), "--stage", str(stage), "--on-conflict", "overwrite"])
    check("overwrite: exit 0, sobrescreve com backup", code == 0 and "EDITADO" not in core.read_text(encoding="utf-8")
          and list((r / ".claude").glob(".init-claude-rules-backup-*")), o)
    # regeneração segura: arquivo intacto desde o manifesto
    (stage / "rules/core.md").write_text((stage / "rules/core.md").read_text(encoding="utf-8") + "\nmais\n", encoding="utf-8")
    code, o = run(["render", "--root", str(r), "--stage", str(stage)])
    check("arquivo intacto desde a geração é regerado sem conflito", code == 0 and "mais" in core.read_text(encoding="utf-8"), o)
    # regras-inviolaveis editada + skip -> dependentes com referência são pulados
    regras = r / ".claude/rules/regras-inviolaveis.md"
    regras.write_text(regras.read_text(encoding="utf-8") + "\nEDIT\n", encoding="utf-8")
    (stage / "rules/regras-inviolaveis.md").write_text((stage / "rules/regras-inviolaveis.md").read_text(encoding="utf-8")
                                                       + "\n- [extra-regra] **Extra.** Texto.\n", encoding="utf-8")
    (stage / "agents/auditor-de-regras.md").write_text((stage / "agents/auditor-de-regras.md").read_text(encoding="utf-8")
                                                       + "\nlinha nova\n", encoding="utf-8")
    code, o = run(["render", "--root", str(r), "--stage", str(stage), "--on-conflict", "skip"])
    aud = (r / ".claude/agents/auditor-de-regras.md").read_text(encoding="utf-8")
    check("skip em regras-inviolaveis também pula quem depende da numeração",
          code == 0 and "linha nova" not in aud and "depende da numeração" in o, o)
    # pasta no lugar de arquivo
    shutil.rmtree(r / ".claude/agents/revisor-de-seguranca.md", ignore_errors=True)
    os.remove(r / ".claude/agents/revisor-de-seguranca.md")
    (r / ".claude/agents/revisor-de-seguranca.md").mkdir()
    code, o = run(["render", "--root", str(r), "--stage", str(stage), "--on-conflict", "overwrite"])
    check("pasta no lugar do arquivo não é sobrescrita (exit 3)", code == 3, o)
    shutil.rmtree(r)


def t_write_failure_rollback():
    print("falha de escrita é revertida")
    r = new_project()
    stage, (code, o) = build(r, base_flags())
    assert code == 0, o
    before = {p: p.read_bytes() for p in (r / ".claude").rglob("*.md") if ".stage" not in p.parts}
    (stage / "rules/core.md").write_text((stage / "rules/core.md").read_text(encoding="utf-8") + "\nA\n", encoding="utf-8")
    (stage / "agents/revisor-de-pr.md").write_text((stage / "agents/revisor-de-pr.md").read_text(encoding="utf-8") + "\nB\n", encoding="utf-8")
    real = ir.os.replace
    calls = {"n": 0}

    def boom(a, b):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disco cheio simulado")
        return real(a, b)
    ir.os.replace = boom
    try:
        code, o = run(["render", "--root", str(r), "--stage", str(stage)])
    finally:
        ir.os.replace = real
    after = {p: p.read_bytes() for p in (r / ".claude").rglob("*.md") if ".stage" not in p.parts}
    leftovers = [p for p in (r / ".claude").rglob("*") if ".tmp-" in p.name]
    check("falha no meio: exit 4", code == 4, o)
    check("falha no meio: arquivos voltam ao estado anterior", before == after)
    check("falha no meio: sem arquivos temporários", not leftovers, str(leftovers))
    shutil.rmtree(r)
    # falha em projeto novo: nada deve sobrar
    r = new_project()
    stage = r / ".claude" / ".stage"
    run(["stage", "--root", str(r), "--stage", str(stage)])
    fill_stage(stage, base_flags())
    calls["n"] = 0

    def boom2(a, b):
        calls["n"] += 1
        if calls["n"] == 3:
            raise OSError("falha simulada")
        return real(a, b)
    ir.os.replace = boom2
    try:
        code, o = run(["render", "--root", str(r), "--stage", str(stage)])
    finally:
        ir.os.replace = real
    left = [f for f in tree(r) if f.replace("\\", "/").startswith(".claude/rules/") or f.replace("\\", "/").startswith(".claude/agents/")]
    check("falha em projeto novo: exit 4 e nenhum arquivo de regra/agente sobra", code == 4 and not left, f"{code} {left}")
    shutil.rmtree(r)


def t_verify():
    print("verify pega defeitos")
    r = new_project()
    (r / ".claude/rules").mkdir(parents=True)
    (r / ".claude/agents").mkdir(parents=True)
    (r / ".claude/rules/regras-inviolaveis.md").write_text(
        "---\nname: regras-inviolaveis\ndescription: Regras do projeto, carregadas sempre em toda sessão.\n---\n\n1. A.\n3. B.\n", encoding="utf-8")
    (r / ".claude/rules/outra.md").write_text(
        "---\nname: errada\ndescription: Descrição longa o bastante para passar na checagem.\n---\n\nVeja a Regra 99 e `.claude/rules/fantasma.md` e {{R:x}}.\n", encoding="utf-8")
    (r / ".claude/agents/revisor-x.md").write_text(
        "---\nname: revisor-x\ndescription: Revisor de teste com descrição longa o bastante para passar.\ntools: Read, Write, Foo\nmodel: inherit\n---\n\nTexto. Chame `revisor-fantasma`.\n", encoding="utf-8")
    code, o = run(["verify", "--root", str(r)])
    for frag in ("não é sequencial", "difere do arquivo", "cita Regra 99", "fantasma.md", "marcador {{ }}",
                 "só agentes 'escritor-*'", "ferramenta desconhecida: Foo", "revisor-fantasma"):
        check(f"verify acusa: {frag}", frag in o, o)
    check("verify sai com 1", code == 1)
    shutil.rmtree(r)
    r = new_project()
    code, o = run(["verify", "--root", str(r)])
    check("verify sem arquivos não quebra", code == 0, o)
    shutil.rmtree(r)


def t_sources():
    print("conferência de fontes contra o PRD")
    r = new_project()
    stage, _ = build(r, base_flags(), extra=["--dry-run"])
    prd = r / "docs" / "PRD.md"
    code, o = run(["render", "--root", str(r), "--stage", str(stage), "--prd", str(prd), "--dry-run"])
    check("fontes que existem no PRD: render passa", code == 0, o)
    code, o = run(["cite", "--stage", str(stage), "--prd", str(prd)])
    check("cite lista cada regra de domínio", code == 0 and "[1/2] escopo-do-pedido" in o and "[2/2] politica-troca" in o, o)
    check("cite mostra o trecho da funcionalidade citada", "PRD §6 F02" in o and "Consulta de dados" in o, o)
    # PRD curto: só até a seção 6, então citar §8 deve falhar
    short = r / "docs" / "curto.md"
    short.write_text(prd.read_text(encoding="utf-8").split("## 7.")[0], encoding="utf-8")
    p = stage / "rules/regras-inviolaveis.md"
    orig = p.read_text(encoding="utf-8")
    p.write_text(orig.replace("(fonte: PRD §6 F02)", "(fonte: PRD §8 F02)"), encoding="utf-8")
    code, o = run(["render", "--root", str(r), "--stage", str(stage), "--prd", str(short), "--dry-run"])
    check("seção citada que não existe no PRD: exit 1", code == 1 and "§8" in o and "não existe" in o, o)
    p.write_text(orig.replace("(fonte: PRD §6 F02)", "(fonte: PRD §6 F77)"), encoding="utf-8")
    code, o = run(["render", "--root", str(r), "--stage", str(stage), "--prd", str(prd), "--dry-run"])
    check("funcionalidade citada que não existe no PRD: exit 1", code == 1 and "F77" in o, o)
    code, o = run(["render", "--root", str(r), "--stage", str(stage), "--prd", str(r / "nao-existe.md")])
    check("PRD inexistente: exit 2", code == 2, o)
    shutil.rmtree(r)


def t_refs_and_paths():
    print("referências ordenadas e caminhos opcionais")
    r = new_project()
    stage, _ = build(r, base_flags(), extra=["--dry-run"])
    p = stage / "rules/core.md"
    p.write_text(p.read_text(encoding="utf-8").replace("{{R:evidencia,escopo}}", "{{R:escopo,evidencia}}"), encoding="utf-8")
    code, o = run(["render", "--root", str(r), "--stage", str(stage)])
    core = (r / ".claude/rules/core.md").read_text(encoding="utf-8")
    m = re.search(r"Regras (\d+), (\d+)", core)
    check("{{R:b,a}} sai em ordem crescente", code == 0 and m and int(m.group(1)) < int(m.group(2)), core[-200:])
    code, o = run(["verify", "--root", str(r)])
    check(".github e settings.json opcionais não geram aviso", ".github" not in o and "settings.json" not in o, o)
    shutil.rmtree(r)


def t_variants():
    print("variantes de entrega e CRLF")
    seen = {}
    for d in ("pr", "push-only", "manual"):
        r = new_project()
        stage, (code, o) = build(r, base_flags(delivery=d, agent_revisor_pr=(d != "manual")))
        t = (r / ".claude/rules/regras-inviolaveis.md").read_text(encoding="utf-8")
        line = next((l for l in t.split("\n") if re.match(r"^\d+\. \*\*(Toda mudança|O agente só)", l)), "")
        seen[d] = re.search(r"\*\*(.*?)\*\*", line)
        check(f"delivery={d} renderiza e passa no verify", code == 0 and run(["verify", "--root", str(r)])[0] == 0, o)
        shutil.rmtree(r)
    check("as três variantes de entrega são diferentes",
          len({v.group(1) if v else None for v in seen.values()}) >= 2)
    r = new_project()
    stage, _ = build(r, base_flags(), extra=["--dry-run"])
    for p in stage.rglob("*.md"):
        p.write_bytes(p.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))
    code, o = run(["render", "--root", str(r), "--stage", str(stage)])
    check("rascunho com CRLF renderiza", code == 0, o)
    check("saída é LF", b"\r\n" not in (r / ".claude/rules/core.md").read_bytes())
    shutil.rmtree(r)


def t_flag_matrix():
    print("varredura de combinações de flags (referências quebradas entre templates)")
    toggles = ["has_tests", "has_zones", "has_limits", "has_llm", "has_db", "has_api",
               "has_arch", "has_integrations", "has_adr", "has_infra", "agent_revisor_pr"]
    rnd = random.Random(7)
    combos = set()
    combos.add(tuple([False] * len(toggles)))
    combos.add(tuple([True] * len(toggles)))
    for i in range(len(toggles)):
        one = [False] * len(toggles)
        one[i] = True
        combos.add(tuple(one))
        allbut = [True] * len(toggles)
        allbut[i] = False
        combos.add(tuple(allbut))
    while len(combos) < 90:
        combos.add(tuple(rnd.random() < 0.5 for _ in toggles))
    bad = []
    for combo in sorted(combos):
        for lang, deliv, vc in (("python", "pr", "pytest"), ("typescript", "push-only", ""), ("other", "manual", "make test")):
            flags = base_flags(lang=lang, delivery=deliv, verify_cmd=vc, **dict(zip(toggles, combo)))
            if not flags["has_tests"]:
                flags["test_cmd"] = ""
            else:
                flags["test_cmd"] = "pytest"
            r = new_project()
            stage = r / ".claude" / ".stage"
            run(["stage", "--root", str(r), "--stage", str(stage)])
            fill_stage(stage, flags)
            code, o = run(["render", "--root", str(r), "--stage", str(stage)])
            code2, o2 = run(["verify", "--root", str(r)]) if code == 0 else (None, "")
            if code != 0 or code2 != 0:
                bad.append((dict(zip(toggles, combo)), lang, deliv, o[-400:], o2[-300:]))
            shutil.rmtree(r)
            if len(bad) > 3:
                break
        if len(bad) > 3:
            break
    check(f"{len(combos) * 3} combinações renderizam e passam no verify", not bad, json.dumps(bad[:2], ensure_ascii=False)[:900])


def t_cli_smoke():
    print("CLI real (subprocess)")
    r = new_project()
    p = subprocess.run([sys.executable, "-I", str(HERE / "initrules.py"), "detect", "--root", str(r)],
                       capture_output=True, text=True, encoding="utf-8")
    check("python -I initrules.py detect funciona", p.returncode == 0 and "prd_candidatos" in p.stdout, p.stderr)
    p = subprocess.run([sys.executable, "-I", str(HERE / "initrules.py"), "render", "--root", str(r)],
                       capture_output=True, text=True, encoding="utf-8")
    check("argumento obrigatório ausente sai com 2", p.returncode == 2, str(p.returncode))
    shutil.rmtree(r)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    for fn in (t_detect, t_stage_status, t_happy_path, t_validation_failures, t_conflicts,
               t_write_failure_rollback, t_verify, t_sources, t_refs_and_paths, t_variants, t_flag_matrix, t_cli_smoke):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check(f"{fn.__name__} sem exceção", False, repr(e))
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} verificações passaram")
    if failed:
        print("Falharam:\n  - " + "\n  - ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
