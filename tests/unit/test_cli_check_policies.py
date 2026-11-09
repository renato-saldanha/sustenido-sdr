"""`sustenido-sdr check` with the F03 checks (CLI-STARTUP-*)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import DATA_DIR, run_cli

PDF_NAME = "políticas_da_loja.pdf"
MAX_SECONDS = 5
# Oracle: lines and messages copied from the F03 spec (§5) and the contract.
ORDERED_LINES = [
    "Relógio: 31/10/2026 10:00 (REFERENCE_DATE)",
    # F02: the composition root registers the data check before the F03 ones (F02 spec §5).
    "Dados carregados: 65 produtos, 9 categorias, 25 promoções, 50 clientes, "
    "20 pedidos e 22 itens de pedido (6 avisos de qualidade no log)",
    "Manual de políticas: 25 trechos e 4 tabelas conferidas",
    "Índice de políticas: pronto, em memória",
    # F06: the composition root registers the product index check after the F03 ones.
    "Índice de produtos: 65 produtos, em memória",
    "Inicialização concluída.",
]
UNREADABLE_PDF = (
    "Arquivo de dados não encontrado ou ilegível: políticas_da_loja.pdf. "
    "Confira se o arquivo está na pasta de dados."
)
BLANK_PDF = (
    "O manual de políticas não está no formato esperado (versão 2.1): "
    "páginas encontradas: 1; esperadas: 8. Confira o arquivo políticas_da_loja.pdf."
)


def _tree(root: Path) -> set[str]:
    return {str(path.relative_to(root)) for path in root.rglob("*")}


@pytest.mark.timing
def test_check_shows_policy_lines_in_fake_mode(tmp_path: Path, data_copy: Path) -> None:
    before = _tree(tmp_path)
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[lines.index(ORDERED_LINES[0]) :] == ORDERED_LINES
    # Only the F02 data quality report reaches the log (stderr); the F03 checks add nothing.
    assert all("Data quality [" in line for line in result.stderr.splitlines())
    assert result.elapsed <= MAX_SECONDS
    # Nothing written: no index file, no history, no cache next to the copy of `data/`.
    assert _tree(tmp_path) == before


def test_check_with_truncated_pdf_exits_1(tmp_path: Path, data_copy: Path) -> None:
    (data_copy / PDF_NAME).write_bytes((DATA_DIR / PDF_NAME).read_bytes()[:1024])
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    assert result.returncode == 1
    assert UNREADABLE_PDF in result.stderr
    assert "Manual de políticas" not in result.stdout
    assert "Inicialização concluída." not in result.stdout
    assert "Traceback" not in result.stderr
    assert "pypdf" not in result.stderr


def test_check_with_blank_pdf_exits_1(tmp_path: Path, data_copy: Path) -> None:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with (data_copy / PDF_NAME).open("wb") as stream:
        writer.write(stream)
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    assert result.returncode == 1
    assert BLANK_PDF in result.stderr
    assert "Inicialização concluída." not in result.stdout
    assert "Manual de políticas" not in result.stdout


def test_check_with_invalid_threshold_exits_1(tmp_path: Path, data_copy: Path) -> None:
    result = run_cli(tmp_path, "check", LLM_MODE="fake", POLICY_MIN_SIMILARITY="1.5")
    assert result.returncode == 1
    assert "Configuração inválida em POLICY_MIN_SIMILARITY. Veja .env.example." in result.stderr
