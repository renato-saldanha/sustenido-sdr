"""Tables of the manual v2.1, rebuilt and checked (F03 spec §3, §6).

The extraction flattens every table into one line ("Sábado 09:00 às 13:00 Domingo e Feriados
Fechado"), and a plain extraction can even misalign the cells. So each table is declared here with
its header, row labels and expected cells: the text is cut at the labels, every row is compared
(normalized) with the expected cells and, once it matches, the table is rendered from those cells.
A table that diverges stops the startup, naming the table and the row, because the text of the
chunks becomes the list of allowed values of the F09 validator (Regra 2).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from sustenido_sdr.policies.extraction import PolicyManualError

DIVERGENCE_MESSAGE = (
    "O manual de políticas diverge do esperado em {table}: {line}. Confira o arquivo {name}."
)

HOURS_TABLE = "horário de funcionamento"
COMPANY_TABLE = "dados da empresa"
PAYMENT_TABLE = "formas de pagamento"
SHIPPING_TABLE = "frete para outras cidades"
CONTACTS_TABLE = "contatos"
HEADER_LINE = "cabeçalho"
TABLE_END_LINE = "fim da tabela"

# Expected values of the v2.1 (PRD §6 F03). Rows keep the order of the manual.
BUSINESS_HOURS = (
    ("Segunda a Sexta-feira", "09:00 às 18:00"),
    ("Sábado", "09:00 às 13:00"),
    ("Domingo e Feriados", "Fechado"),
)
PAYMENT_METHODS = (
    ("PIX", "Pagamento à vista", "5% de desconto sobre o preço de tabela"),
    ("Cartão de Débito", "Pagamento à vista", "Todas as bandeiras aceitas"),
    ("Cartão de Crédito", "Até 12x sem juros", "Parcela mínima de R$ 100,00"),
    ("Boleto Bancário", "Pagamento à vista", "Compensação em até 3 dias úteis"),
)
SHIPPING_OPTIONS = (
    ("PAC (Correios)", "5 a 12 dias úteis", "Sim", "Incluído"),
    ("SEDEX (Correios)", "2 a 5 dias úteis", "Sim", "Incluído"),
    ("Jadlog (.package)", "3 a 8 dias úteis", "Sim", "Incluído"),
)
LEGAL_NAME = "Empório da Música Instrumentos Musicais Ltda."
TRADE_NAME = "Empório da Música"
CNPJ = "12.345.678/0001-90"
STREET = "Rua 14 de Maio, 3200"
DISTRICT = "Centro"
CITY = "Campo Grande"
STATE = "MS"
POSTAL_CODE = "79202-333"
# The table says "(67) 3341-4444" under "Telefone / WhatsApp"; the PRD assumption is that this is
# the calling line and that the WhatsApp is the one in the introduction of section 7.
PHONE = "(67) 3341-4444"
WHATSAPP = "(67) 3321-4500"
EMAIL = "contato@emporiodamusica.com.br"
EMAIL_WITH_ACCENT = "contato@empóriodamusica.com.br"
FOUNDED = "2008"

_DASHES = re.compile("[‐-―−]")
_CEP_TOKEN = re.compile(r"(?<!\w)cep(?!\w)")
_SPACES_AROUND_HYPHEN = re.compile(r"\s*-\s*")
_SPACES = re.compile(r"\s+")
_ADDRESS_FILLER = re.compile(r"[\s,;:/\-]")


@dataclass(frozen=True)
class BusinessHoursRow:
    days: str
    hours: str


@dataclass(frozen=True)
class PaymentMethodRow:
    method: str
    conditions: str
    notes: str


@dataclass(frozen=True)
class ShippingOptionRow:
    carrier: str
    estimated_time: str
    tracking: str
    insurance: str


@dataclass(frozen=True)
class CompanyData:
    legal_name: str
    trade_name: str
    cnpj: str
    street: str
    district: str
    city: str
    state: str
    postal_code: str
    whatsapp: str
    phone: str
    email: str
    founded: str


@dataclass(frozen=True)
class TableReading:
    """What surrounds a checked table: the prose before it and after it, as in the manual."""

    before: str
    after: str


def normalize_for_comparison(text: str) -> str:
    """NFC, case-folded, dashes unified, the word "CEP" and spaces around hyphens dropped.

    Accents are kept: "Empório" and "Emporio" are different on purpose.
    """
    folded = unicodedata.normalize("NFC", text).casefold()
    folded = _DASHES.sub("-", folded)
    folded = _CEP_TOKEN.sub(" ", folded)
    folded = _SPACES_AROUND_HYPHEN.sub("-", folded)
    return _SPACES.sub(" ", folded).strip()


def _diverges(source_name: str, table: str, line: str) -> PolicyManualError:
    return PolicyManualError(DIVERGENCE_MESSAGE.format(table=table, line=line, name=source_name))


def _bounded(normalized_value: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(normalized_value)}(?!\w)")


def _read_table(
    *,
    table: str,
    header: str,
    header_required: bool,
    end_marker: str | None,
    labels: Sequence[str],
    expected_cells: Sequence[Sequence[str]],
    body: str,
    source_name: str,
) -> tuple[TableReading, list[str]]:
    """Cut `body` at the row labels; return the prose around the table and the normalized cells.

    Rows are compared with `expected_cells` by the callers that need a custom comparison; this
    helper only guarantees that every label is there, in order, with nothing before the first.
    """
    header_at = body.find(header)
    if header_at < 0:
        if header_required:
            raise _diverges(source_name, table, HEADER_LINE)
        before, rest = "", body
    else:
        before, rest = body[:header_at].strip(), body[header_at + len(header) :]
    after = ""
    if end_marker is not None:
        end_at = rest.find(end_marker)
        if end_at < 0:
            raise _diverges(source_name, table, TABLE_END_LINE)
        after, rest = rest[end_at:].strip(), rest[:end_at]
    normalized = normalize_for_comparison(rest)
    spans: list[tuple[int, int]] = []
    cursor = 0
    for label in labels:
        match = _bounded(normalize_for_comparison(label)).search(normalized, cursor)
        if match is None:
            raise _diverges(source_name, table, label)
        spans.append(match.span())
        cursor = match.end()
    if normalized[: spans[0][0]].strip():
        raise _diverges(source_name, table, labels[0])
    cells = []
    for index, (_, end) in enumerate(spans):
        next_start = spans[index + 1][0] if index + 1 < len(spans) else len(normalized)
        cells.append(normalized[end:next_start].strip())
    for label, cell, expected in zip(labels, cells, expected_cells, strict=True):
        if expected and cell != normalize_for_comparison(" ".join(expected)):
            raise _diverges(source_name, table, label)
    return TableReading(before, after), cells


def _compose(reading: TableReading, lines: Sequence[str]) -> str:
    parts = [reading.before, "\n".join(lines), reading.after]
    return "\n".join(part for part in parts if part)


def read_business_hours(body: str, source_name: str) -> tuple[tuple[BusinessHoursRow, ...], str]:
    """Table 2: the rows and the text of the chunk."""
    reading, _ = _read_table(
        table=HOURS_TABLE,
        header="Dia Horário",
        header_required=True,
        end_marker="Em datas especiais",
        labels=[days for days, _ in BUSINESS_HOURS],
        expected_cells=[(hours,) for _, hours in BUSINESS_HOURS],
        body=body,
        source_name=source_name,
    )
    rows = tuple(BusinessHoursRow(days, hours) for days, hours in BUSINESS_HOURS)
    return rows, _compose(reading, [f"{row.days}: {row.hours}" for row in rows])


def read_payment_methods(body: str, source_name: str) -> tuple[tuple[PaymentMethodRow, ...], str]:
    """Table 3: the rows and the text of the chunk."""
    reading, _ = _read_table(
        table=PAYMENT_TABLE,
        header="Forma Condições Observações",
        header_required=True,
        end_marker=None,
        labels=[method for method, _, _ in PAYMENT_METHODS],
        expected_cells=[(conditions, notes) for _, conditions, notes in PAYMENT_METHODS],
        body=body,
        source_name=source_name,
    )
    rows = tuple(PaymentMethodRow(*row) for row in PAYMENT_METHODS)
    lines = [f"{row.method}: {row.conditions}; {row.notes}." for row in rows]
    return rows, _compose(reading, lines)


def read_shipping_options(body: str, source_name: str) -> tuple[tuple[ShippingOptionRow, ...], str]:
    """Table 5.2: the rows and the text of the chunk."""
    reading, _ = _read_table(
        table=SHIPPING_TABLE,
        header="Modalidade Prazo Estimado Rastreamento Seguro",
        header_required=True,
        end_marker="O valor do frete é calculado",
        labels=[carrier for carrier, *_ in SHIPPING_OPTIONS],
        expected_cells=[cells for _, *cells in SHIPPING_OPTIONS],
        body=body,
        source_name=source_name,
    )
    rows = tuple(ShippingOptionRow(*row) for row in SHIPPING_OPTIONS)
    lines = [
        f"{row.carrier}: prazo estimado de {row.estimated_time}; "
        f"rastreamento: {row.tracking}; seguro: {row.insurance}."
        for row in rows
    ]
    return rows, _compose(reading, lines)


_COMPANY_LABELS = (
    "Razão Social",
    "Nome Fantasia",
    "CNPJ",
    "Endereço",
    "Telefone / WhatsApp",
    "E-mail",
    "Fundação",
)


def read_company_table(body: str, source_name: str) -> TableReading:
    """Table 1.2: checks every row (the address and the e-mail by their own rules)."""
    expected: list[Sequence[str]] = [
        (LEGAL_NAME,),
        (TRADE_NAME,),
        (CNPJ,),
        (),  # address: its own check below
        (PHONE,),
        (),  # e-mail: accepted with or without the accent
        (FOUNDED,),
    ]
    reading, cells = _read_table(
        table=COMPANY_TABLE,
        header="Campo Informação",
        header_required=False,
        end_marker=None,
        labels=_COMPANY_LABELS,
        expected_cells=expected,
        body=body,
        source_name=source_name,
    )
    _check_address(cells[3], source_name)
    accepted_emails = {normalize_for_comparison(EMAIL), normalize_for_comparison(EMAIL_WITH_ACCENT)}
    if cells[5] not in accepted_emails:
        raise _diverges(source_name, COMPANY_TABLE, _COMPANY_LABELS[5])
    return reading


def _check_address(normalized_cell: str, source_name: str) -> None:
    """The address must hold street, district, city, state and postal code, in this order."""
    parts = (
        ("logradouro", STREET),
        ("bairro", DISTRICT),
        ("cidade", CITY),
        ("UF", STATE),
        ("CEP", POSTAL_CODE),
    )
    cursor = 0
    leftovers = []
    for line, value in parts:
        match = _bounded(normalize_for_comparison(value)).search(normalized_cell, cursor)
        if match is None:
            raise _diverges(source_name, COMPANY_TABLE, line)
        leftovers.append(normalized_cell[cursor : match.start()])
        cursor = match.end()
    leftovers.append(normalized_cell[cursor:])
    if _ADDRESS_FILLER.sub("", "".join(leftovers)):
        raise _diverges(source_name, COMPANY_TABLE, "endereço")


def check_contacts(cover: str, whatsapp_intro: str, source_name: str) -> None:
    """The contacts of the PRD assumption: e-mail and calling line on the cover, WhatsApp in the
    introduction of section 7."""
    cover_text = normalize_for_comparison(cover)
    if normalize_for_comparison(EMAIL) not in cover_text:
        raise _diverges(source_name, CONTACTS_TABLE, "e-mail")
    if normalize_for_comparison(PHONE) not in cover_text:
        raise _diverges(source_name, CONTACTS_TABLE, "telefone")
    if normalize_for_comparison(WHATSAPP) not in normalize_for_comparison(whatsapp_intro):
        raise _diverges(source_name, CONTACTS_TABLE, "WhatsApp")


def build_company() -> CompanyData:
    """The company data of the v2.1, once the table and the contacts were checked."""
    return CompanyData(
        legal_name=LEGAL_NAME,
        trade_name=TRADE_NAME,
        cnpj=CNPJ,
        street=STREET,
        district=DISTRICT,
        city=CITY,
        state=STATE,
        postal_code=POSTAL_CODE,
        whatsapp=WHATSAPP,
        phone=PHONE,
        email=EMAIL,
        founded=FOUNDED,
    )


def render_company(company: CompanyData, reading: TableReading) -> str:
    """Section 1.2 as structured text, with the WhatsApp and the calling line told apart."""
    lines = [
        f"Razão social: {company.legal_name}",
        f"Nome fantasia: {company.trade_name}",
        f"CNPJ: {company.cnpj}",
        f"Endereço: {company.street}, {company.district}, {company.city}/{company.state}, "
        f"CEP {company.postal_code}",
        f"WhatsApp (atendimento por mensagem): {company.whatsapp}",
        f"Telefone para ligações: {company.phone}",
        f"E-mail: {company.email}",
        f"Fundação: {company.founded}",
    ]
    return _compose(reading, lines)
