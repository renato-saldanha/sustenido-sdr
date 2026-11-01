#!/usr/bin/env python3
"""init-claude-rules: detect / stage / render / verify.

Só biblioteca padrão (Python >= 3.8). Subcomandos:

  detect  --root R                      JSON com PRD, stack, comandos e estado do .claude/
  stage   --root R --stage S [--force]  copia os templates para uma área de rascunho S
  status  --stage S                     arquivos ativos para as flags, campos <<...>> pendentes, chaves de regra
  cite    --stage S --prd P             para cada regra de domínio, o trecho do PRD que ela cita (para conferência)
  render  --root R --stage S [...]      valida tudo e só então escreve .claude/rules e .claude/agents
  verify  --root R [--strict]           confere o que já está em .claude/

Códigos de saída: 0 ok · 1 erro de validação · 2 uso/ambiente · 3 conflito de arquivos · 4 falha de escrita (já revertida).
Princípio: render nunca deixa estado pela metade. Validou tudo antes; escreveu via arquivo temporário + os.replace;
se algo falha no meio, restaura o backup.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATES = SKILL_DIR / "templates"

KNOWN_BOOL = [
    "has_tests", "has_zones", "has_limits", "has_llm", "has_db", "has_api",
    "has_arch", "has_integrations", "has_adr", "has_infra",
    "agent_revisor_pr",
]
KNOWN_STR = ["lang", "delivery", "idioma", "verify_cmd", "test_cmd", "projeto"]
KNOWN = set(KNOWN_BOOL) | set(KNOWN_STR)
DELIVERY = {"pr", "push-only", "manual"}
ALLOWED_TOOLS = {"Read", "Grep", "Glob", "Bash", "Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch"}
WRITE_TOOLS = {"Write", "Edit", "NotebookEdit"}
ALWAYS_LOADED_LIMIT = 20480
RULES_MAIN = "rules/regras-inviolaveis.md"
MANIFEST = ".claude/init-claude-rules.manifest.json"
IGNORED_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".ruff_cache",
                ".pytest_cache", "dist", "build", ".tox", ".next"}


# --------------------------------------------------------------------------- util
def out(msg: str = "") -> None:
    print(msg)


def read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8").replace("\r\n", "\n")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def truthy(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() not in ("", "false", "0", "no", "não", "nao")
    return bool(v)


def walk(root: Path, max_depth: int):
    """os.walk podado: ignora pastas pesadas e worktrees do Claude."""
    root = root.resolve()
    base_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root):
        p = Path(dirpath)
        depth = len(p.parts) - base_depth
        rel_parts = p.relative_to(root).parts
        dirnames[:] = [
            d for d in dirnames
            if d not in IGNORED_DIRS and not (rel_parts[:1] == (".claude",) and d == "worktrees")
        ]
        if depth >= max_depth:
            dirnames[:] = []
        yield p, filenames


# --------------------------------------------------------------------------- frontmatter
def parse_frontmatter(text: str):
    """Retorna (dict, corpo) ou (None, texto) se não houver frontmatter válido."""
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 4)
    if end == -1:
        if text.rstrip().endswith("\n---"):
            end = len(text.rstrip()) - 4
        else:
            return None, text
    block = text[4:end]
    body = text[end + 5:]
    data: dict = {}
    key = None
    for line in block.split("\n"):
        if not line.strip():
            continue
        m = re.match(r"^\s+-\s*(.*)$", line)
        if m and key is not None:
            if not isinstance(data.get(key), list):
                data[key] = []
            data[key].append(m.group(1).strip().strip("\"'"))
            continue
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            key = m.group(1)
            val = m.group(2).strip()
            data[key] = val.strip("\"'") if val else ""
    return data, body


# --------------------------------------------------------------------------- detect
HEADING = re.compile(r"^#{1,3}\s*(?:Section\s+|Seção\s+|Secao\s+)?(\d+)[\.\)]\s+(.+?)\s*$", re.M)
PT_WORDS = ["resumo", "problema", "público", "publico", "objetivos", "histórias", "historias",
            "funcionalidades", "escopo", "dependências", "dependencias", "critérios", "criterios", "aceite"]
EN_WORDS = ["summary", "problem", "audience", "objectives", "stories", "functionalities",
            "scope", "dependency", "acceptance"]


def analyze_prd(path: Path) -> dict:
    try:
        text = read_text(path)
    except (OSError, UnicodeDecodeError):
        return {"path": str(path), "legivel": False, "secoes": [], "score": 0}
    heads = HEADING.findall(text)
    secoes = sorted({int(n) for n, _ in heads if 1 <= int(n) <= 9})
    titles = " ".join(t.lower() for _, t in heads)
    pt = sum(titles.count(w) for w in PT_WORDS)
    en = sum(titles.count(w) for w in EN_WORDS)
    idioma = "pt-BR" if pt > en else ("en" if en > pt else "desconhecido")
    feats = sorted(set(re.findall(r"^#{2,4}\s*(F\d+)[\.\s:\-]", text, re.M)))
    return {"path": str(path), "legivel": True, "secoes": secoes, "score": len(secoes),
            "idioma": idioma, "features": feats, "bytes": len(text.encode("utf-8"))}


def find_prd(root: Path):
    cands = []
    names = {"prd.md"}
    for p, files in walk(root, 4):
        for f in files:
            low = f.lower()
            if low in names or (low.endswith(".md") and "prd" in low and "progress" not in low):
                cands.append(p / f)
    infos = [analyze_prd(c) for c in cands]
    infos.sort(key=lambda i: (-i.get("score", 0), len(Path(i["path"]).parts)))
    progress = []
    for p, files in walk(root, 4):
        if "prd_progress.json" in files:
            progress.append(str(p / "prd_progress.json"))
    return infos, progress


def detect_stack(root: Path) -> dict:
    langs: list[str] = []
    cmds: list[str] = []
    notes: list[str] = []

    def has(name):
        return (root / name).exists()

    if has("pyproject.toml") or has("setup.py") or has("Pipfile") or list(root.glob("requirements*.txt")):
        langs.append("python")
        try:
            py = read_text(root / "pyproject.toml") if has("pyproject.toml") else ""
        except (OSError, UnicodeDecodeError):
            py = ""
        runner = "uv run " if has("uv.lock") else ""
        if "[tool.pytest" in py or has("pytest.ini") or has("tests"):
            cmds.append(f"{runner}pytest")
        if "[tool.ruff" in py:
            cmds.append(f"{runner}ruff check .")
        if "[tool.mypy" in py:
            cmds.append(f"{runner}mypy")
    if has("package.json"):
        try:
            pkg = json.loads(read_text(root / "package.json"))
        except (OSError, ValueError, UnicodeDecodeError):
            pkg = {}
            notes.append("package.json ilegível")
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        langs.append("typescript" if ("typescript" in deps or has("tsconfig.json")) else "javascript")
        for s in ("test", "lint", "typecheck", "build"):
            if s in pkg.get("scripts", {}):
                cmds.append(f"npm run {s}" if s != "test" else "npm test")
    for marker, lang in (("go.mod", "go"), ("Cargo.toml", "rust"), ("Gemfile", "ruby"), ("composer.json", "php")):
        if has(marker):
            langs.append(lang)
    if has("pom.xml") or has("build.gradle") or has("build.gradle.kts"):
        langs.append("java")
    if list(root.glob("*.csproj")) or list(root.glob("*.sln")):
        langs.append("dotnet")
    if has("Makefile"):
        try:
            mk = read_text(root / "Makefile")
            targets = set(re.findall(r"^([A-Za-z0-9_.-]+):", mk, re.M))
            for t in ("verificar", "verify", "check", "test", "tests", "lint", "ci"):
                if t in targets:
                    cmds.insert(0, f"make {t}")
                    break
        except (OSError, UnicodeDecodeError):
            notes.append("Makefile ilegível")
    return {"linguagens": sorted(set(langs)), "comandos_sugeridos": cmds, "notas": notes}


def git_info(root: Path) -> dict:
    info = {"repositorio": False, "branch_padrao": None}
    try:
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
                           capture_output=True, text=True, timeout=15)
        info["repositorio"] = r.returncode == 0 and r.stdout.strip() == "true"
        if info["repositorio"]:
            b = subprocess.run(["git", "-C", str(root), "symbolic-ref", "--short", "HEAD"],
                               capture_output=True, text=True, timeout=15)
            info["branch_atual"] = b.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        info["git_indisponivel"] = True
    return info


def cmd_detect(args) -> int:
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"ERRO: raiz não encontrada: {root}", file=sys.stderr)
        return 2
    prds, progress = find_prd(root)
    claude = root / ".claude"
    existing = {
        "rules": sorted(p.name for p in (claude / "rules").glob("*.md")) if (claude / "rules").is_dir() else [],
        "agents": sorted(p.name for p in (claude / "agents").glob("*.md")) if (claude / "agents").is_dir() else [],
        "claude_md": (root / "CLAUDE.md").exists(),
        "settings_json": (claude / "settings.json").exists(),
        "manifest": (root / MANIFEST).exists(),
    }
    warnings = []
    sj = claude / "settings.json"
    if sj.exists():
        try:
            txt = read_text(sj)
            if re.search(r"Edit\(\./?\.claude/(rules|agents)", txt):
                warnings.append("settings.json nega edição em .claude/rules ou .claude/agents: "
                                "o agente não conseguirá manter esses arquivos depois; só o dono edita.")
        except (OSError, UnicodeDecodeError):
            warnings.append("settings.json ilegível")
    result = {
        "raiz": str(root),
        "python": sys.version.split()[0],
        "prd_candidatos": prds,
        "prd_progress": progress,
        "stack": detect_stack(root),
        "git": git_info(root),
        "existente": existing,
        "avisos": warnings,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


# --------------------------------------------------------------------------- stage
def cmd_stage(args) -> int:
    stage = Path(args.stage).resolve()
    if not TEMPLATES.is_dir():
        print(f"ERRO: templates não encontrados em {TEMPLATES}", file=sys.stderr)
        return 2
    if stage.exists() and any(stage.iterdir()):
        if not args.force:
            print(f"ERRO: {stage} já tem conteúdo. Use --force para recomeçar ou escolha outro caminho.", file=sys.stderr)
            return 2
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)
    for sub in ("rules", "agents"):
        shutil.copytree(TEMPLATES / sub, stage / sub)
    flags = {k: False for k in KNOWN_BOOL}
    flags.update({k: "" for k in KNOWN_STR})
    flags["delivery"] = "pr"
    (stage / "flags.json").write_text(json.dumps(flags, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    n = sum(1 for _ in stage.rglob("*.md"))
    out(f"Rascunho criado em {stage} ({n} templates + flags.json).")
    return 0


# --------------------------------------------------------------------------- render: templating
COND_RE = re.compile(r"^<!--(if|else|endif):?([^<>]*)-->\s*$")


def eval_expr(expr: str, flags: dict, errs: list, where: str) -> bool:
    result = True
    for term in expr.split("&"):
        term = term.strip()
        neg = term.startswith("!")
        term = term.lstrip("!").strip()
        if "=" in term:
            k, v = term.split("=", 1)
            k, v = k.strip(), v.strip()
            val = str(flags.get(k, "")) == v
        else:
            k = term
            val = truthy(flags.get(k))
        if k not in KNOWN:
            errs.append(f"{where}: flag desconhecida na condição '{expr}': {k}")
        result = result and (not val if neg else val)
    return result


def apply_conditionals(text: str, flags: dict, errs: list, where: str) -> str:
    out_lines = []
    stack = []  # (parent_active, cond_value, active)
    for i, line in enumerate(text.split("\n"), 1):
        m = COND_RE.match(line.strip())
        if not m and re.search(r"<!--\s*(if|else|endif)\b", line):
            errs.append(f"{where}:{i}: condicional precisa estar sozinha na linha (<!--if:...-->, <!--else-->, <!--endif-->)")
            continue
        if m:
            kind, expr = m.group(1), m.group(2).strip()
            if kind == "if":
                parent = stack[-1][2] if stack else True
                cond = eval_expr(expr, flags, errs, f"{where}:{i}")
                stack.append((parent, cond, parent and cond))
            elif kind == "else":
                if not stack:
                    errs.append(f"{where}:{i}: <!--else--> sem <!--if-->")
                    continue
                parent, cond, _ = stack[-1]
                stack[-1] = (parent, cond, parent and not cond)
            else:
                if not stack:
                    errs.append(f"{where}:{i}: <!--endif--> sem <!--if-->")
                    continue
                stack.pop()
            continue
        if all(s[2] for s in stack):
            out_lines.append(line)
    if stack:
        errs.append(f"{where}: <!--if--> sem <!--endif--> correspondente")
    return "\n".join(out_lines)


VAR_RE = re.compile(r"\{\{V:([a-z_]+)\}\}")
REF_RE = re.compile(r"\{\{R:([a-z0-9,\- ]+)\}\}")
RULE_LINE = re.compile(r"^- \[([a-z0-9][a-z0-9-]+)\] (.*)$")
GROUP_RE = re.compile(r"^<!--grupo:(dominio|processo)-->\s*$")
GATE_RE = re.compile(r"^<!--gerar-se:(.*?)-->\s*\n?")


def load_flags(stage: Path, errs: list) -> dict:
    fp = stage / "flags.json"
    if not fp.exists():
        errs.append("flags.json ausente no rascunho (rode 'stage' primeiro)")
        return {}
    try:
        flags = json.loads(read_text(fp))
    except ValueError as e:
        errs.append(f"flags.json inválido: {e}")
        return {}
    if not isinstance(flags, dict):
        errs.append("flags.json deve ser um objeto")
        return {}
    for k in flags:
        if k not in KNOWN and not k.startswith("_"):
            errs.append(f"flags.json: flag desconhecida '{k}' (válidas: {', '.join(sorted(KNOWN))})")
    if flags.get("delivery") not in DELIVERY:
        errs.append(f"flags.json: delivery deve ser um de {sorted(DELIVERY)} (veio {flags.get('delivery')!r})")
    for k in ("lang", "idioma", "projeto"):
        if not str(flags.get(k, "")).strip():
            errs.append(f"flags.json: '{k}' é obrigatório")
    if flags.get("has_tests") and not str(flags.get("test_cmd", "")).strip():
        errs.append("flags.json: has_tests=true exige test_cmd")
    return flags


def active_texts(stage: Path, flags: dict, errs: list):
    """Aplica o portão <!--gerar-se--> e as condicionais. Retorna (texts, dropped)."""
    raw: dict = {}
    for sub in ("rules", "agents"):
        d = stage / sub
        if not d.is_dir():
            errs.append(f"rascunho sem a pasta {sub}/")
            continue
        for p in sorted(d.glob("*.md")):
            raw[f"{sub}/{p.name}"] = read_text(p)
    texts: dict = {}
    dropped: list = []
    for rel, text in raw.items():
        m = GATE_RE.match(text)
        if m:
            if not eval_expr(m.group(1).strip(), flags, errs, rel):
                dropped.append(rel)
                continue
            text = text[m.end():]
        texts[rel] = apply_conditionals(text, flags, errs, rel)
    return texts, dropped


def build_outputs(stage: Path, flags: dict, errs: list):
    """Retorna (files, uses_refs, keys). files: {'rules/x.md': texto} já numerado e com variáveis resolvidas."""
    # 1) portão de geração + condicionais
    texts, _ = active_texts(stage, flags, errs)

    # 2) variáveis
    for rel in list(texts):
        def sub_var(m, rel=rel):
            k = m.group(1)
            if k not in KNOWN_STR:
                errs.append(f"{rel}: variável desconhecida {{{{V:{k}}}}}")
                return m.group(0)
            v = str(flags.get(k, "")).strip()
            if not v:
                errs.append(f"{rel}: variável {{{{V:{k}}}}} está vazia em flags.json")
            return v
        texts[rel] = VAR_RE.sub(sub_var, texts[rel])

    # 3) numeração das regras
    keys: dict = {}
    if RULES_MAIN in texts:
        group = None
        new_lines = []
        n = 0
        for i, line in enumerate(texts[RULES_MAIN].split("\n"), 1):
            g = GROUP_RE.match(line.strip())
            if g:
                group = g.group(1)
                continue
            if re.match(r"^\d+\.\s", line):
                errs.append(f"{RULES_MAIN}:{i}: regra já numerada; use '- [chave] texto' (a numeração é do render)")
            m = RULE_LINE.match(line)
            if m:
                key, body = m.group(1), m.group(2)
                if group is None:
                    errs.append(f"{RULES_MAIN}:{i}: regra [{key}] fora de um <!--grupo:...-->")
                if key in keys:
                    errs.append(f"{RULES_MAIN}:{i}: chave de regra duplicada [{key}]")
                    continue
                if group == "dominio" and not re.search(r"\(fonte:[^)]*§\s*[1-9](?!\d)[^)]*\)", body, re.I):
                    errs.append(f"{RULES_MAIN}:{i}: regra de domínio [{key}] sem '(fonte: PRD §N …)' com N de 1 a 9. "
                                "Regra sem origem no PRD não pode ser criada")
                n += 1
                keys[key] = n
                new_lines.append(f"{n}. {body}")
            else:
                new_lines.append(line)
        texts[RULES_MAIN] = "\n".join(new_lines)
    elif any(REF_RE.search(t) for t in texts.values()):
        errs.append("há referências {{R:...}} mas regras-inviolaveis.md não será gerado")

    # 4) referências {{R:chave}}
    uses_refs: dict = {}
    for rel in list(texts):
        found = [False]

        def sub_ref(m, rel=rel):
            found[0] = True
            nums = []
            for k in [x.strip() for x in m.group(1).split(",") if x.strip()]:
                if k not in keys:
                    errs.append(f"{rel}: referência a regra inexistente {{{{R:{k}}}}}")
                    return m.group(0)
                nums.append(str(keys[k]))
            return ", ".join(str(n) for n in sorted({int(x) for x in nums}))
        texts[rel] = REF_RE.sub(sub_ref, texts[rel])
        uses_refs[rel] = found[0] or rel == RULES_MAIN
    return texts, uses_refs, keys


# --------------------------------------------------------------------------- checks
CITE_RE = re.compile(r"Regras?\s+(\d+(?:\s*(?:,|e|a|ou|–|-)\s*\d+)*)")
TICK_RE = re.compile(r"`([^`\n]+)`")
LEFTOVER = [
    (re.compile(r"\{\{|\}\}"), "marcador {{ }} não resolvido"),
    (re.compile(r"<<[^<>\n]+>>"), "campo <<...>> sem preencher"),
    (re.compile(r"<!--\s*(if|else|endif|grupo|gerar-se)"), "marcador de template restante"),
]
AGENT_NAME = re.compile(r"^(revisor|escritor|auditor)-[a-z0-9-]+$")


def check_tree(files: dict, exists, claude_md: str | None = None):
    """files: {'rules/x.md': texto, 'agents/y.md': texto}. exists(relpath_from_root)->bool.
    Retorna lista de (relpath, nivel, msg); nivel em {'erro','aviso'}."""
    res: list = []

    def add(rel, lvl, msg):
        res.append((rel, lvl, msg))

    have = set(files)
    agents = {Path(r).stem for r in files if r.startswith("agents/")}
    total_rules = 0
    rules_text = files.get(RULES_MAIN)
    if rules_text is not None:
        nums = [int(m.group(1)) for m in re.finditer(r"^(\d+)\.\s", rules_text, re.M)]
        total_rules = len(nums)
        if nums != list(range(1, len(nums) + 1)):
            add(RULES_MAIN, "erro", f"numeração não é sequencial de 1 a N: {nums}")
        if total_rules == 0:
            add(RULES_MAIN, "erro", "nenhuma regra numerada")
    always_bytes = 0
    for rel, text in sorted(files.items()):
        stem = Path(rel).stem
        fm, body = parse_frontmatter(text)
        if fm is None:
            add(rel, "erro", "sem frontmatter (--- ... ---) no início")
            fm = {}
        else:
            if fm.get("name") != stem:
                add(rel, "erro", f"frontmatter name={fm.get('name')!r} difere do arquivo ({stem!r})")
            desc = fm.get("description", "")
            if not str(desc).strip():
                add(rel, "erro", "frontmatter sem description")
            elif len(str(desc)) < 40:
                add(rel, "aviso", "description muito curta para a skill/agente ser acionado direito")
        for rx, msg in LEFTOVER:
            for m in rx.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                add(rel, "erro", f"linha {line}: {msg}: {m.group(0)[:40]!r}")
        if re.search(r"^- \[[a-z0-9][a-z0-9-]+\] ", text, re.M):
            add(rel, "erro", "linha '- [chave]' sem numerar")
        if rel.startswith("rules/"):
            paths = fm.get("paths")
            if "paths" in fm and (not isinstance(paths, list) or not paths):
                add(rel, "erro", "paths: vazio ou mal formatado (use lista '  - \"glob\"')")
            if "paths" not in fm:
                always_bytes += len(text.encode("utf-8"))
        if rel.startswith("agents/"):
            raw_tools = fm.get("tools", "")
            tools = [t.strip() for t in (raw_tools if isinstance(raw_tools, list) else str(raw_tools).split(",")) if t.strip()]
            if not tools:
                add(rel, "erro", "agente sem tools")
            for t in tools:
                if t not in ALLOWED_TOOLS and not t.startswith("mcp__"):
                    add(rel, "erro", f"ferramenta desconhecida: {t}")
            if set(tools) & WRITE_TOOLS and not stem.startswith("escritor-"):
                add(rel, "erro", "só agentes 'escritor-*' podem ter Write/Edit; revisores são somente leitura")
            if not fm.get("model"):
                add(rel, "erro", "agente sem model")
        # citações de regras
        if rules_text is not None or total_rules:
            for m in CITE_RE.finditer(text):
                for n in re.findall(r"\d+", m.group(1)):
                    if not 1 <= int(n) <= total_rules:
                        add(rel, "erro", f"cita Regra {n}, mas regras-inviolaveis.md tem {total_rules}")
        elif CITE_RE.search(text):
            add(rel, "erro", "cita regra numerada, mas regras-inviolaveis.md não existe")
        # referências a arquivos, skills e agentes
        missing_paths = []
        for m in TICK_RE.finditer(text):
            tok = m.group(1).strip().rstrip(".,;:")
            mm = re.match(r"^\.claude/(rules|agents)/([\w-]+)\.md$", tok)
            if mm:
                key = f"{mm.group(1)}/{mm.group(2)}.md"
                if key not in have and not exists(tok):
                    add(rel, "erro", f"referencia {tok}, que não existe")
                continue
            mm = re.match(r"^\.claude/skills/([\w-]+)(/.*)?$", tok)
            if mm:
                if not exists(f".claude/skills/{mm.group(1)}"):
                    add(rel, "erro", f"referencia a skill inexistente: {tok}")
                continue
            if AGENT_NAME.match(tok):
                if tok not in agents and not exists(f".claude/agents/{tok}.md"):
                    add(rel, "erro", f"menciona o agente `{tok}`, que não existe")
                continue
            if tok.startswith((".github", ".claude/settings")):
                continue  # caminhos opcionais conhecidos: não acusar em projeto novo
            if ("/" in tok and not re.search(r"[\s*{}<>$|=]", tok) and not tok.startswith(("http", "~", "/"))
                    and re.search(r"(\.[a-z0-9]{1,5}|/)$", tok) and not exists(tok.rstrip("/"))):
                missing_paths.append(tok)
        if missing_paths:
            shown = ", ".join(sorted(set(missing_paths))[:6])
            add(rel, "aviso", f"caminhos citados que ainda não existem no repositório: {shown}")
    if always_bytes > ALWAYS_LOADED_LIMIT:
        add("rules/", "aviso", f"regras sempre carregadas somam {always_bytes} bytes (limite sugerido {ALWAYS_LOADED_LIMIT})")
    if claude_md:
        for m in CITE_RE.finditer(claude_md):
            for n in re.findall(r"\d+", m.group(1)):
                if total_rules and not 1 <= int(n) <= total_rules:
                    add("CLAUDE.md", "aviso", f"cita Regra {n}, mas regras-inviolaveis.md tem {total_rules}")
    return res


def print_findings(findings, only=None) -> int:
    errs = 0
    for rel, lvl, msg in findings:
        if only is not None and rel not in only:
            if lvl == "erro":
                lvl = "aviso"  # problema em arquivo que não estamos escrevendo: só informa
                msg = f"(arquivo existente, não alterado) {msg}"
        tag = "ERRO " if lvl == "erro" else "AVISO"
        print(f"  {tag} {rel}: {msg}")
        if lvl == "erro":
            errs += 1
    return errs


# --------------------------------------------------------------------------- status
def cmd_status(args) -> int:
    stage = Path(args.stage).resolve()
    if not stage.is_dir():
        print(f"ERRO: rascunho não encontrado: {stage} (rode 'stage' primeiro)", file=sys.stderr)
        return 2
    errs: list = []
    flags = load_flags(stage, errs)
    texts, dropped = ({}, [])
    if not any("flags.json" in e and "ausente" in e for e in errs):
        texts, dropped = active_texts(stage, flags, errs)
    if errs:
        out("Problemas nas flags ou nos templates:")
        for e in errs:
            out(f"  ERRO {e}")
        return 1
    out(f"Arquivos ativos ({len(texts)}):")
    pendentes = 0
    for rel, text in sorted(texts.items()):
        campos = []
        for name in re.findall(r"<<([A-Z0-9_]+)", text):
            if name not in campos:
                campos.append(name)
        pendentes += len(campos)
        out(f"  {rel}" + (f" — a preencher: {', '.join(campos)}" if campos else " — completo"))
    out(f"Descartados pelas flags ({len(dropped)}): {', '.join(dropped) if dropped else '(nenhum)'}")
    main = texts.get(RULES_MAIN)
    if main:
        group, proc, dom = None, [], []
        for line in main.split("\n"):
            g = GROUP_RE.match(line.strip())
            if g:
                group = g.group(1)
                continue
            m = RULE_LINE.match(line)
            if m:
                (proc if group == "processo" else dom).append(m.group(1))
        out(f"Chaves de regra de processo (use {{{{R:chave}}}} para citar): {', '.join(proc)}")
        if dom:
            out(f"Chaves de regra de domínio já escritas: {', '.join(dom)}")
    out(f"Campos <<...>> pendentes: {pendentes}")
    return 0


# --------------------------------------------------------------------------- fontes (PRD)
FONTE_RE = re.compile(r"\(fonte:([^)]*)\)", re.I)


def prd_sections(text: str) -> dict:
    """{n: (inicio, fim)} do primeiro título de cada seção 1..9 do PRD."""
    pos, seen = [], set()
    for m in HEADING.finditer(text):
        n = int(m.group(1))
        if 1 <= n <= 9 and n not in seen:
            seen.add(n)
            pos.append((m.start(), n))
    pos.sort()
    return {n: (s, pos[i + 1][0] if i + 1 < len(pos) else len(text)) for i, (s, n) in enumerate(pos)}


def feature_block(section_text: str, fid: str):
    m = re.search(r"^(#{2,4})\s*" + re.escape(fid) + r"(?!\d)[\.\s:\-].*$", section_text, re.M)
    if not m:
        return None
    level = len(m.group(1))
    rest = section_text[m.end():]
    nxt = re.search(r"^#{2,%d}\s" % level, rest, re.M)
    return section_text[m.start(): m.end() + (nxt.start() if nxt else len(rest))]


def domain_rules(stage: Path, flags: dict, errs: list) -> list:
    """Regras do grupo 'dominio' do rascunho: [{key, text, secoes, fids, fonte}]."""
    texts, _ = active_texts(stage, flags, errs)
    main = texts.get(RULES_MAIN)
    out, group = [], None
    if not main:
        return out
    for line in main.split("\n"):
        g = GROUP_RE.match(line.strip())
        if g:
            group = g.group(1)
            continue
        m = RULE_LINE.match(line)
        if m and group == "dominio":
            body = m.group(2)
            f = FONTE_RE.search(body)
            raw = f.group(1) if f else ""
            out.append({"key": m.group(1), "text": FONTE_RE.sub("", body).strip(),
                        "secoes": [int(x) for x in re.findall(r"§\s*([1-9])(?!\d)", raw)],
                        "fids": sorted(set(re.findall(r"\bF\d+\b", raw))), "fonte": raw.strip()})
    return out


def check_sources_against_prd(rules: list, prd_text: str, errs: list) -> None:
    secs = prd_sections(prd_text)
    for r in rules:
        for n in r["secoes"]:
            if n not in secs:
                errs.append(f"regra [{r['key']}]: cita §{n}, que não existe no PRD (seções encontradas: {sorted(secs)})")
        for fid in r["fids"]:
            if not re.search(r"^#{2,4}\s*" + re.escape(fid) + r"(?!\d)[\.\s:\-]", prd_text, re.M):
                errs.append(f"regra [{r['key']}]: cita {fid}, que não existe no PRD")


def cmd_cite(args) -> int:
    stage = Path(args.stage).resolve()
    prd = Path(args.prd).resolve()
    if not stage.is_dir() or not prd.is_file():
        print("ERRO: rascunho ou PRD não encontrado", file=sys.stderr)
        return 2
    errs: list = []
    flags = load_flags(stage, errs)
    rules = domain_rules(stage, flags, errs) if not errs else []
    if errs:
        out("Problemas nas flags ou nos templates:")
        for e in errs:
            out(f"  ERRO {e}")
        return 1
    try:
        prd_text = read_text(prd)
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERRO: PRD ilegível: {e}", file=sys.stderr)
        return 2
    secs = prd_sections(prd_text)
    limit = args.max_chars
    out(f"Conferência de fontes: {len(rules)} regra(s) de domínio. Para cada uma, o trecho do PRD que ela cita.")
    out("Julgue SOMENTE pelo trecho: SUSTENTADA, PARCIAL (diga o que sobra) ou NAO_SUSTENTADA.\n")
    for i, r in enumerate(rules, 1):
        out(f"[{i}/{len(rules)}] {r['key']}")
        out(f"  Regra: {r['text']}")
        out(f"  Fonte citada: {r['fonte'] or '(nenhuma)'}")
        if not r["secoes"]:
            out("  !! sem seção citada")
        for n in r["secoes"]:
            if n not in secs:
                out(f"  !! §{n} NÃO EXISTE no PRD")
                continue
            s, e = secs[n]
            sec_text = prd_text[s:e]
            shown = False
            for fid in r["fids"]:
                blk = feature_block(sec_text, fid)
                if blk:
                    shown = True
                    out(f"  --- PRD §{n} {fid} ---")
                    out("  " + (blk[:limit] + (" […cortado…]" if len(blk) > limit else "")).replace("\n", "\n  "))
            if not shown:
                out(f"  --- PRD §{n} (início da seção) ---")
                out("  " + (sec_text[:limit] + (" […cortado…]" if len(sec_text) > limit else "")).replace("\n", "\n  "))
        out("")
    return 0


# --------------------------------------------------------------------------- render
def load_existing(root: Path) -> dict:
    files = {}
    for sub in ("rules", "agents"):
        d = root / ".claude" / sub
        if d.is_dir():
            for p in sorted(d.glob("*.md")):
                try:
                    files[f"{sub}/{p.name}"] = read_text(p)
                except (OSError, UnicodeDecodeError):
                    pass
    return files


def cmd_render(args) -> int:
    root = Path(args.root).resolve()
    stage = Path(args.stage).resolve()
    if not root.is_dir():
        print(f"ERRO: raiz não encontrada: {root}", file=sys.stderr)
        return 2
    if not stage.is_dir():
        print(f"ERRO: rascunho não encontrado: {stage} (rode 'stage' primeiro)", file=sys.stderr)
        return 2
    errs: list = []
    flags = load_flags(stage, errs)
    texts, uses_refs, keys = ({}, {}, {})
    if not errs:
        texts, uses_refs, keys = build_outputs(stage, flags, errs)
    if not errs and args.prd:
        prd_path = Path(args.prd).resolve()
        if not prd_path.is_file():
            print(f"ERRO: PRD não encontrado: {prd_path}", file=sys.stderr)
            return 2
        try:
            check_sources_against_prd(domain_rules(stage, flags, errs), read_text(prd_path), errs)
        except (OSError, UnicodeDecodeError) as e:
            print(f"ERRO: PRD ilegível: {e}", file=sys.stderr)
            return 2
    if errs:
        out("Falhou antes de escrever qualquer coisa:")
        for e in errs:
            out(f"  ERRO {e}")
        return 1

    exists = lambda rel: (root / rel).exists()
    claude = root / ".claude"
    mf_path = root / MANIFEST
    prev = {}
    if mf_path.exists():
        try:
            prev = json.loads(read_text(mf_path)).get("arquivos", {})
        except (OSError, ValueError, UnicodeDecodeError):
            out("AVISO: manifesto anterior ilegível; qualquer arquivo diferente será tratado como conflito.")

    plan = {}   # rel -> ação
    for rel, text in sorted(texts.items()):
        target = claude / rel
        if not target.exists():
            plan[rel] = "novo"
        elif target.is_dir():
            plan[rel] = "conflito"
        else:
            try:
                cur = read_text(target)
            except (OSError, UnicodeDecodeError):
                plan[rel] = "conflito"
                continue
            if sha(cur) == sha(text):
                plan[rel] = "igual"
            elif prev.get(rel) and sha(cur) == prev[rel]:
                plan[rel] = "regerar"
            else:
                plan[rel] = "conflito"

    conflicts = [r for r, a in plan.items() if a == "conflito"]
    skipped: dict = {}
    if conflicts:
        if args.on_conflict == "abort":
            out("Conflito: estes arquivos já existem e foram editados fora desta skill (ou não vieram dela):")
            for r in conflicts:
                out(f"  - .claude/{r}")
            out("Nada foi escrito. Use --on-conflict skip (pula) ou overwrite (sobrescreve com backup), "
                "ou mova/renomeie os arquivos.")
            return 3
        if args.on_conflict == "skip":
            for r in conflicts:
                skipped[r] = "já existe e foi editado"
            if RULES_MAIN in skipped:
                for r, used in uses_refs.items():
                    if used and r != RULES_MAIN and plan.get(r) != "conflito":
                        skipped[r] = "depende da numeração de regras-inviolaveis.md, que não foi substituída"
        else:  # overwrite
            for r in conflicts:
                if (claude / r).is_dir():
                    out(f"ERRO: .claude/{r} é uma pasta; não posso sobrescrever.")
                    return 3
                plan[r] = "regerar"
    for r in skipped:
        plan[r] = "pular"

    to_write = {r: texts[r] for r, a in plan.items() if a in ("novo", "regerar")}

    # verificação do estado final: o que existe hoje + o que vamos escrever
    merged = load_existing(root)
    for r, a in plan.items():
        if a in ("novo", "regerar", "igual"):
            merged[r] = texts[r]
    claude_md = read_text(root / "CLAUDE.md") if (root / "CLAUDE.md").exists() else None
    findings = check_tree(merged, exists, claude_md)
    # arquivos de rascunho que não serão escritos também não devem acusar erro
    focus = set(to_write) | {r for r, a in plan.items() if a == "igual"}
    out("Verificação do resultado final:")
    n_err = print_findings(findings, only=focus)
    if n_err:
        out("Falhou: nada foi escrito.")
        return 1
    if not findings:
        out("  (sem achados)")

    out("Plano:")
    for r, a in sorted(plan.items()):
        extra = f" — {skipped[r]}" if r in skipped else ""
        out(f"  {a:8} .claude/{r}{extra}")
    if args.dry_run:
        out("--dry-run: nada foi escrito.")
        return 0
    if not to_write:
        out("Nada a escrever.")
        _write_manifest(root, plan, texts, keys, flags, prev)
        return 0

    # escrita com reversão
    ts = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    backup_dir = claude / f".init-claude-rules-backup-{ts}"
    tmp_suffix = f".tmp-{os.getpid()}"
    temps: list = []
    replaced: list = []
    try:
        for rel, text in to_write.items():
            target = claude / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + tmp_suffix)
            tmp.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8", newline="\n")
            temps.append((tmp, target, rel))
        for tmp, target, rel in temps:
            had = target.exists()
            if had:
                (backup_dir / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup_dir / rel)
            os.replace(tmp, target)
            replaced.append((target, rel, had))
    except Exception as e:  # noqa: BLE001 - qualquer falha desfaz tudo
        out(f"ERRO ao escrever: {type(e).__name__}: {e}")
        for tmp, _, _ in temps:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
        restored_ok = True
        for target, rel, had in reversed(replaced):
            try:
                if had:
                    shutil.copy2(backup_dir / rel, target)
                else:
                    target.unlink()
            except OSError as e2:
                restored_ok = False
                out(f"  AVISO: não consegui reverter {target}: {e2}")
        if restored_ok:
            shutil.rmtree(backup_dir, ignore_errors=True)
            out("Escrita revertida.")
        else:
            out(f"Reversão incompleta: os originais estão em {backup_dir}.")
        return 4
    _write_manifest(root, plan, texts, keys, flags, prev)
    out(f"Escrito: {len(to_write)} arquivo(s)."
        + (f" Backup dos substituídos em {backup_dir}." if backup_dir.exists() else ""))
    return 0


def _write_manifest(root, plan, texts, keys, flags, prev) -> None:
    arquivos = dict(prev)
    for r, a in plan.items():
        if a in ("novo", "regerar", "igual"):
            arquivos[r] = sha(texts[r])
    data = {"gerado_em": dt.datetime.now().isoformat(timespec="seconds"),
            "arquivos": arquivos, "regras": keys, "flags": flags}
    mp = root / MANIFEST
    tmp = mp.with_name(mp.name + f".tmp-{os.getpid()}")
    try:
        mp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, mp)
    except OSError as e:
        out(f"AVISO: não consegui gravar o manifesto ({e}); a próxima execução tratará edições como conflito.")


# --------------------------------------------------------------------------- verify
def cmd_verify(args) -> int:
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"ERRO: raiz não encontrada: {root}", file=sys.stderr)
        return 2
    files = load_existing(root)
    if not files:
        out("Nada para verificar: .claude/rules e .claude/agents não têm arquivos .md.")
        return 1 if args.strict else 0
    claude_md = read_text(root / "CLAUDE.md") if (root / "CLAUDE.md").exists() else None
    findings = check_tree(files, lambda rel: (root / rel).exists(), claude_md)
    n_err = print_findings(findings)
    n_warn = sum(1 for _, l, _ in findings if l == "aviso")
    out(f"{len(files)} arquivo(s) · {n_err} erro(s) · {n_warn} aviso(s)")
    if n_err or (args.strict and n_warn):
        return 1
    return 0


# --------------------------------------------------------------------------- main
def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="initrules.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("detect")
    d.add_argument("--root", default=".")
    s = sub.add_parser("stage")
    s.add_argument("--root", default=".")
    s.add_argument("--stage", required=True)
    s.add_argument("--force", action="store_true")
    st = sub.add_parser("status")
    st.add_argument("--stage", required=True)
    c = sub.add_parser("cite")
    c.add_argument("--stage", required=True)
    c.add_argument("--prd", required=True)
    c.add_argument("--max-chars", type=int, default=3500)
    r = sub.add_parser("render")
    r.add_argument("--root", default=".")
    r.add_argument("--stage", required=True)
    r.add_argument("--on-conflict", choices=["abort", "skip", "overwrite"], default="abort")
    r.add_argument("--prd", help="caminho do PRD: confere que seção e funcionalidade citadas em (fonte: …) existem")
    r.add_argument("--dry-run", action="store_true")
    v = sub.add_parser("verify")
    v.add_argument("--root", default=".")
    v.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    if sys.version_info < (3, 8):
        print("ERRO: precisa de Python 3.8 ou superior", file=sys.stderr)
        return 2
    return {"detect": cmd_detect, "stage": cmd_stage, "status": cmd_status, "cite": cmd_cite,
            "render": cmd_render, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
