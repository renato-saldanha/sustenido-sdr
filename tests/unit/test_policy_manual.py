"""Cleaning, the 25 chunks, rebuilt tables and fail-closed checks of the manual (F03 spec)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from sustenido_sdr.policies import (
    BusinessHoursRow,
    CompanyData,
    PaymentMethodRow,
    PolicyManual,
    PolicyManualError,
    ShippingOptionRow,
    load_policy_manual,
    parse_policy_manual,
)
from sustenido_sdr.policies.tables import normalize_for_comparison
from tests.conftest import DATA_DIR

PDF_PATH = DATA_DIR / "políticas_da_loja.pdf"

# Oracle written by hand from the F03 spec (§6), not derived from the code.
EXPECTED_CHUNKS = [
    ("1", "Sobre a Empório da Música", 2),
    ("1.1", "Missão", 2),
    ("1.2", "Dados da Empresa", 2),
    ("2", "Horário de Funcionamento", 2),
    ("3", "Formas de Pagamento", 3),
    ("3.1", "Regras de Parcelamento", 3),
    ("4", "Política de Trocas e Devoluções", 4),
    ("4.1", "Direito de Arrependimento (Compras Online)", 4),
    ("4.2", "Trocas por Defeito", 4),
    ("4.3", "Trocas por Preferência", 4),
    ("4.4", "Itens Não Elegíveis para Troca", 4),
    ("5.1", "Entregas na Região Metropolitana de Campo Grande", 4),
    ("5.2", "Entregas para Outras Cidades", 4),
    ("5.3", "Código de Rastreamento", 5),
    ("6.1", "Tipos de Promoção", 6),
    ("6.2", "Regras de Promoções", 6),
    ("7", "Atendimento via WhatsApp", 6),
    ("7.1", "Diretrizes de Atendimento", 6),
    ("7.2", "Fluxo de Atendimento Padrão", 6),
    ("7.3", "Situações Especiais", 7),
    ("8.1", "Garantia Legal", 7),
    ("8.2", "Garantia do Fabricante", 7),
    ("8.3", "O que Não Cobre a Garantia", 7),
    ("9", "Privacidade e Proteção de Dados", 7),
    ("10", "Disposições Finais", 8),
]
ADDRESS_RAW = "Rua 14 de Maio, 3200 — Centro, Campo Grande - MS, 79202-333"
FILE = "políticas_da_loja.pdf"


def _m3(detail: str) -> str:
    return (
        f"O manual de políticas não está no formato esperado (versão 2.1): {detail}. "
        f"Confira o arquivo {FILE}."
    )


def _m4(table: str, line: str) -> str:
    return (
        f"O manual de políticas diverge do esperado em {table}: {line}. Confira o arquivo {FILE}."
    )


M2 = f"O texto extraído de {FILE} tem caracteres quebrados. Confira o arquivo."


def _replace(pages: tuple[str, ...], page_no: int, old: str, new: str) -> tuple[str, ...]:
    """The pages with `old` replaced by `new` on one page (1 is the cover)."""
    text = pages[page_no - 1]
    assert old in text, f"{old!r} not on page {page_no}"
    changed = list(pages)
    changed[page_no - 1] = text.replace(old, new, 1)
    return tuple(changed)


def _fail(pages: tuple[str, ...]) -> PolicyManualError:
    with pytest.raises(PolicyManualError) as info:
        parse_policy_manual(pages)
    return info.value


@pytest.fixture(scope="module")
def manual() -> PolicyManual:
    return load_policy_manual(PDF_PATH)


def test_twenty_five_chunks_with_section_title_and_page(manual: PolicyManual) -> None:
    assert [(c.section, c.title, c.page) for c in manual.chunks] == EXPECTED_CHUNKS
    assert len(manual.chunks) == 25
    assert (manual.version, manual.page_count) == ("2.1", 8)
    assert all(chunk.text for chunk in manual.chunks)
    assert {"5", "6", "8"}.isdisjoint(c.section for c in manual.chunks)


def test_parent_titles_and_headings(manual: PolicyManual) -> None:
    assert manual.chunk("4.1").parent_title == "Política de Trocas e Devoluções"
    assert manual.chunk("4.1").heading == "4.1 Direito de Arrependimento (Compras Online)"
    assert manual.chunk("5.2").parent_title == "Política de Frete e Entregas"
    assert manual.chunk("8.3").parent_title == "Garantia"
    assert manual.chunk("1.2").parent_title == "Sobre a Empório da Música"
    assert manual.chunk("4").parent_title is None
    assert manual.chunk("4").heading == "4. Política de Trocas e Devoluções"
    embedded = manual.chunk("4.2").embedding_text
    assert embedded.startswith("Política de Trocas e Devoluções\n4.2 Trocas por Defeito\n")
    assert embedded.endswith(manual.chunk("4.2").text)
    with pytest.raises(KeyError):
        manual.chunk("5")


def test_intro_chunks_for_sections_four_and_seven(manual: PolicyManual) -> None:
    assert manual.chunk("4").text.startswith(
        "A Empório da Música segue as diretrizes do Código de Defesa do Consumidor"
    )
    assert "(67) 3321-4500" in manual.chunk("7").text


def test_required_words_survive(manual: PolicyManual) -> None:
    text = "\n".join(chunk.text for chunk in manual.chunks)
    for word in ("Empório", "políticas", "Código de Defesa do Consumidor"):
        assert word in text


def test_cover_header_footer_and_colophon_removed(manual: PolicyManual) -> None:
    for chunk in manual.chunks:
        assert not re.search(r"Página\s+\d", chunk.text), chunk.section
        for forbidden in (
            "Manual de Políticas e Procedimentos",
            "Uso restrito",
            "Última atualização",
        ):
            assert forbidden not in chunk.text, (chunk.section, forbidden)
        assert "Sua música começa aqui" not in chunk.text
    assert manual.chunk("10").text.endswith("a melhor experiência possível para o cliente.")


def test_step_three_of_flow_stays_in_section_seven_two(manual: PolicyManual) -> None:
    text = manual.chunk("7.2").text
    for step in ("1. Saudação", "2. Entendimento", "3. Consulta", "4. Resposta", "5. Fechamento"):
        assert step in text
    assert text.index("2. Entendimento") < text.index("3. Consulta") < text.index("5. Fechamento")


def test_list_items_start_a_new_line(manual: PolicyManual) -> None:
    lines = manual.chunk("4.1").text.splitlines()
    assert len(lines) == 4
    assert all(line.startswith("• ") for line in lines)
    assert lines[0].startswith("• O cliente pode solicitar a devolução em até 7 (sete) dias")


def test_company_chunk_has_whatsapp_calls_phone_and_plain_email(manual: PolicyManual) -> None:
    assert manual.chunk("1.2").text.splitlines() == [
        "Razão social: Empório da Música Instrumentos Musicais Ltda.",
        "Nome fantasia: Empório da Música",
        "CNPJ: 12.345.678/0001-90",
        "Endereço: Rua 14 de Maio, 3200, Centro, Campo Grande/MS, CEP 79202-333",
        "WhatsApp (atendimento por mensagem): (67) 3321-4500",
        "Telefone para ligações: (67) 3341-4444",
        "E-mail: contato@emporiodamusica.com.br",
        "Fundação: 2008",
    ]
    assert "empóriodamusica" not in manual.chunk("1.2").text
    assert "Telefone / WhatsApp" not in manual.chunk("1.2").text
    assert manual.company == CompanyData(
        legal_name="Empório da Música Instrumentos Musicais Ltda.",
        trade_name="Empório da Música",
        cnpj="12.345.678/0001-90",
        street="Rua 14 de Maio, 3200",
        district="Centro",
        city="Campo Grande",
        state="MS",
        postal_code="79202-333",
        whatsapp="(67) 3321-4500",
        phone="(67) 3341-4444",
        email="contato@emporiodamusica.com.br",
        founded="2008",
    )


def test_business_hours_rows(manual: PolicyManual) -> None:
    assert manual.business_hours == (
        BusinessHoursRow("Segunda a Sexta-feira", "09:00 às 18:00"),
        BusinessHoursRow("Sábado", "09:00 às 13:00"),
        BusinessHoursRow("Domingo e Feriados", "Fechado"),
    )
    lines = manual.chunk("2").text.splitlines()
    assert "Segunda a Sexta-feira: 09:00 às 18:00" in lines
    assert "Sábado: 09:00 às 13:00" in lines
    assert "Domingo e Feriados: Fechado" in lines
    assert lines[0].startswith("O atendimento presencial na loja segue os horários abaixo.")
    assert lines[-1].endswith("e no atendimento via WhatsApp.")
    assert "Sábado 09:00 às 18:00" not in manual.chunk("2").text


def test_payment_rows(manual: PolicyManual) -> None:
    assert manual.payment_methods == (
        PaymentMethodRow("PIX", "Pagamento à vista", "5% de desconto sobre o preço de tabela"),
        PaymentMethodRow("Cartão de Débito", "Pagamento à vista", "Todas as bandeiras aceitas"),
        PaymentMethodRow("Cartão de Crédito", "Até 12x sem juros", "Parcela mínima de R$ 100,00"),
        PaymentMethodRow("Boleto Bancário", "Pagamento à vista", "Compensação em até 3 dias úteis"),
    )
    assert manual.chunk("3").text.splitlines() == [
        "Aceitamos as seguintes formas de pagamento para compras presenciais e online:",
        "PIX: Pagamento à vista; 5% de desconto sobre o preço de tabela.",
        "Cartão de Débito: Pagamento à vista; Todas as bandeiras aceitas.",
        "Cartão de Crédito: Até 12x sem juros; Parcela mínima de R$ 100,00.",
        "Boleto Bancário: Pagamento à vista; Compensação em até 3 dias úteis.",
    ]


def test_shipping_rows(manual: PolicyManual) -> None:
    assert manual.shipping_options == (
        ShippingOptionRow("PAC (Correios)", "5 a 12 dias úteis", "Sim", "Incluído"),
        ShippingOptionRow("SEDEX (Correios)", "2 a 5 dias úteis", "Sim", "Incluído"),
        ShippingOptionRow("Jadlog (.package)", "3 a 8 dias úteis", "Sim", "Incluído"),
    )
    lines = manual.chunk("5.2").text.splitlines()
    assert (
        "SEDEX (Correios): prazo estimado de 2 a 5 dias úteis; rastreamento: Sim; seguro: Incluído."
        in lines
    )
    assert lines[0].startswith("Utilizamos os serviços dos Correios")
    assert any(line.startswith("O valor do frete é calculado automaticamente") for line in lines)


def test_parsing_does_not_alter_the_pages(policy_pages: tuple[str, ...]) -> None:
    before = tuple(policy_pages)
    parse_policy_manual(policy_pages)
    assert policy_pages == before


@pytest.mark.parametrize(
    "address",
    [
        "Rua 14 de Maio, 3200 - Centro, Campo Grande - MS, 79202-333",
        "Rua 14 de Maio, 3200 – Centro, Campo Grande – MS, 79202-333",
        "Rua 14 de Maio, 3200 — Centro, Campo Grande - MS, CEP 79202-333",
        "Rua 14 de Maio, 3200 — Centro, Campo Grande - MS, 79202-333",
    ],
)
def test_address_variants_are_accepted(
    policy_pages: tuple[str, ...], manual: PolicyManual, address: str
) -> None:
    pages = _replace(policy_pages, 2, ADDRESS_RAW, address)
    variant = parse_policy_manual(pages)
    assert variant.company == manual.company
    assert variant.chunk("1.2").text == manual.chunk("1.2").text


def test_divergent_hours_fail(policy_pages: tuple[str, ...]) -> None:
    changed = _replace(policy_pages, 2, "Sábado 09:00 às 13:00", "Sábado 09:00 às 12:00")
    assert _fail(changed).message == _m4("horário de funcionamento", "Sábado")
    swapped = _replace(
        policy_pages,
        2,
        "Segunda a Sexta-feira 09:00 às 18:00 Sábado 09:00 às 13:00",
        "Segunda a Sexta-feira 09:00 às 13:00 Sábado 09:00 às 18:00",
    )
    assert _fail(swapped).message == _m4("horário de funcionamento", "Segunda a Sexta-feira")


def test_swapped_hour_rows_fail(policy_pages: tuple[str, ...]) -> None:
    swapped = _replace(
        policy_pages,
        2,
        "Segunda a Sexta-feira 09:00 às 18:00 Sábado 09:00 às 13:00",
        "Sábado 09:00 às 13:00 Segunda a Sexta-feira 09:00 às 18:00",
    )
    assert _fail(swapped).message.startswith(
        "O manual de políticas diverge do esperado em horário de funcionamento:"
    )


def test_divergent_address_fails(policy_pages: tuple[str, ...]) -> None:
    cep = _replace(policy_pages, 2, "79202-333", "79202-334")
    assert _fail(cep).message == _m4("dados da empresa", "CEP")
    street = _replace(policy_pages, 2, "Rua 14 de Maio", "Rua 15 de Maio")
    assert _fail(street).message == _m4("dados da empresa", "logradouro")


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        ("CNPJ 12.345.678/0001-90", "CNPJ 12.345.678/0001-91", "CNPJ"),
        ("Fundação 2008", "Fundação 2009", "Fundação"),
        (
            "Telefone / WhatsApp (67) 3341 - 4444",
            "Telefone / WhatsApp (67) 3321 - 4500",
            "Telefone / WhatsApp",
        ),
        ("Nome Fantasia Empório da Música", "Nome Fantasia Armazém da Música", "Nome Fantasia"),
        ("E-mail contato@emp", "E-mail outro@emp", "E-mail"),
    ],
)
def test_divergent_company_rows_fail(
    policy_pages: tuple[str, ...], old: str, new: str, line: str
) -> None:
    assert _fail(_replace(policy_pages, 2, old, new)).message == _m4("dados da empresa", line)


def test_plain_email_in_the_table_is_accepted(policy_pages: tuple[str, ...]) -> None:
    pages = _replace(
        policy_pages, 2, "contato@empóriodamusica.com.br", "contato@emporiodamusica.com.br"
    )
    assert parse_policy_manual(pages).company.email == "contato@emporiodamusica.com.br"


def test_missing_payment_row_fails(policy_pages: tuple[str, ...]) -> None:
    pages = _replace(
        policy_pages, 3, "Boleto Bancário Pagamento à vista Compensação em até 3 dias úteis", ""
    )
    assert _fail(pages).message == _m4("formas de pagamento", "Boleto Bancário")


def test_divergent_payment_cell_fails(policy_pages: tuple[str, ...]) -> None:
    pages = _replace(policy_pages, 3, "5% de desconto", "10% de desconto")
    assert _fail(pages).message == _m4("formas de pagamento", "PIX")


def test_divergent_shipping_fails(policy_pages: tuple[str, ...]) -> None:
    pages = _replace(policy_pages, 5, "2 a 5 dias úteis", "2 a 6 dias úteis")
    assert _fail(pages).message == _m4("frete para outras cidades", "SEDEX (Correios)")


def test_missing_table_header_fails(policy_pages: tuple[str, ...]) -> None:
    pages = _replace(policy_pages, 2, "Dia Horário", "")
    assert _fail(pages).message == _m4("horário de funcionamento", "cabeçalho")


def test_missing_whatsapp_fails(policy_pages: tuple[str, ...]) -> None:
    pages = _replace(policy_pages, 6, "(67) 3321-4500", "")
    assert _fail(pages).message == _m4("contatos", "WhatsApp")


def test_cover_contacts_are_checked(policy_pages: tuple[str, ...]) -> None:
    no_email = _replace(policy_pages, 1, "contato@emporiodamusica.com.br", "")
    assert _fail(no_email).message == _m4("contatos", "e-mail")
    no_phone = _replace(policy_pages, 1, "(67) 3341-4444", "")
    assert _fail(no_phone).message == _m4("contatos", "telefone")


def test_missing_heading_fails(policy_pages: tuple[str, ...]) -> None:
    pages = _replace(policy_pages, 4, "4.3 Trocas por Preferência", "")
    assert _fail(pages).message == _m3("seção 4.3 não encontrada")


def test_text_under_parent_heading_fails(policy_pages: tuple[str, ...]) -> None:
    pages = _replace(
        policy_pages, 4, "5. Política de Frete e Entregas", "5. Política de Frete e Entregas Aviso."
    )
    assert _fail(pages).message == _m3("texto inesperado antes da seção 5.1")


def test_mojibake_and_replacement_character_fail(policy_pages: tuple[str, ...]) -> None:
    assert _fail(_replace(policy_pages, 2, "Empório", "EmpÃ³rio")).message == M2
    assert _fail(_replace(policy_pages, 4, "Código", "C�digo")).message == M2
    assert _fail(_replace(policy_pages, 3, "PIX", "PIX â€")).message == M2


def test_required_words_missing_fail(policy_pages: tuple[str, ...]) -> None:
    pages = tuple(text.replace("Código de Defesa do Consumidor", "CDC") for text in policy_pages)
    assert _fail(pages).message == M2


def test_wrong_page_count_and_version_fail(policy_pages: tuple[str, ...]) -> None:
    assert _fail(policy_pages[:7]).message == _m3("páginas encontradas: 7; esperadas: 8")
    wrong_version = _replace(policy_pages, 1, "Versão 2.1", "Versão 2.2")
    assert _fail(wrong_version).message == _m3("versão 2.1 não encontrada na capa")
    assert _fail(()).message == _m3("páginas encontradas: 0; esperadas: 8")


def test_source_name_goes_into_the_messages(policy_pages: tuple[str, ...]) -> None:
    with pytest.raises(PolicyManualError) as info:
        parse_policy_manual(policy_pages[:3], source_name="outro.pdf")
    assert info.value.message.endswith("Confira o arquivo outro.pdf.")


def test_missing_header_and_footer_are_not_an_error(
    policy_pages: tuple[str, ...], manual: PolicyManual
) -> None:
    header = "Empório da Música Manual de Políticas e Procedimentos "
    bare = tuple(
        re.sub(r" Página \d$", "", text.removeprefix(header)) if index else text
        for index, text in enumerate(policy_pages)
    )
    assert bare != policy_pages
    assert parse_policy_manual(bare).chunks == manual.chunks


def test_load_from_path_matches_parse(manual: PolicyManual, policy_pages: tuple[str, ...]) -> None:
    assert parse_policy_manual(policy_pages) == manual


def test_load_truncated_pdf_is_unreadable(tmp_path: Path) -> None:
    broken = tmp_path / FILE
    broken.write_bytes(PDF_PATH.read_bytes()[:1024])
    with pytest.raises(PolicyManualError) as info:
        load_policy_manual(broken)
    assert info.value.message.startswith("Arquivo de dados não encontrado ou ilegível: " + FILE)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Sexta — feira", "sexta-feira"),
        ("Sexta – feira", "Sexta-Feira"),
        ("Centro, Campo Grande - MS", "Centro, Campo Grande — MS"),
        ("CEP 79202-333", "79202-333"),
        ("cep 79202-333", "79202-333"),
        ("Rua  14 de   Maio", "rua 14 de maio"),
        ("Empório", "Empório"),
    ],
)
def test_comparison_normalization_ignores(left: str, right: str) -> None:
    assert normalize_for_comparison(left) == normalize_for_comparison(right)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Empório", "Emporio"),
        ("79202-333", "79202-334"),
        ("cepa 79202", "79202"),
        ("Sábado", "Sabado"),
    ],
)
def test_comparison_normalization_keeps(left: str, right: str) -> None:
    assert normalize_for_comparison(left) != normalize_for_comparison(right)
