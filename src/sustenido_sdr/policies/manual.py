"""The policies manual v2.1 as 25 chunks (F03 spec §3, §5, §6).

`parse_policy_manual` is a pure function over the text of the pages (page 1 is the cover). It
checks the pages, the version and the quality of the text, strips the running header, the footer
and the colophon, cuts the text at a closed, ordered list of the v2.1 headings (a generic
"number + title" pattern would take "3. Consulta:", a step of the flow on page 7, for section 3),
rebuilds the tables and fails closed on anything that is not the v2.1.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sustenido_sdr.config import POLICIES_PDF_NAME
from sustenido_sdr.policies import tables
from sustenido_sdr.policies.extraction import (
    PolicyManualError,
    extract_pdf_pages,
    normalize_text,
)
from sustenido_sdr.policies.tables import (
    BusinessHoursRow,
    CompanyData,
    PaymentMethodRow,
    ShippingOptionRow,
)

EXPECTED_CHUNK_COUNT = 25
EXPECTED_PAGE_COUNT = 8
EXPECTED_VERSION = "2.1"

BROKEN_TEXT_MESSAGE = "O texto extraído de {name} tem caracteres quebrados. Confira o arquivo."
FORMAT_MESSAGE = (
    "O manual de políticas não está no formato esperado (versão 2.1): {detail}. "
    "Confira o arquivo {name}."
)

REQUIRED_WORDS = ("Empório", "políticas", "Código de Defesa do Consumidor")
_REPLACEMENT_CHARACTER = "�"
# "Ã" or "Â" followed by a C1/Latin-1 symbol (UTF-8 read as Latin-1), or the "â€" of a quote.
_MOJIBAKE = re.compile("[ÃÂ][\u0080-¿]|â€")

_RUNNING_HEADER = "Empório da Música Manual de Políticas e Procedimentos"
_FOOTER = re.compile(r"\s*Página\s+\d+\s*$")
_LAST_UPDATE = re.compile(r"\s*Última atualização:.*$")
_SLOGAN = re.compile(r"\s*Empório da Música\s*[—–-]\s*Sua música começa aqui\.?\s*$")
_LIST_BULLET = re.compile(r"\s*•\s*")

# (section, title, has a chunk of its own). Sections 5, 6 and 8 are only the parent title of
# their subsections: the text between them and the first subsection must be empty.
_OUTLINE: tuple[tuple[str, str, bool], ...] = (
    ("1", "Sobre a Empório da Música", True),
    ("1.1", "Missão", True),
    ("1.2", "Dados da Empresa", True),
    ("2", "Horário de Funcionamento", True),
    ("3", "Formas de Pagamento", True),
    ("3.1", "Regras de Parcelamento", True),
    ("4", "Política de Trocas e Devoluções", True),
    ("4.1", "Direito de Arrependimento (Compras Online)", True),
    ("4.2", "Trocas por Defeito", True),
    ("4.3", "Trocas por Preferência", True),
    ("4.4", "Itens Não Elegíveis para Troca", True),
    ("5", "Política de Frete e Entregas", False),
    ("5.1", "Entregas na Região Metropolitana de Campo Grande", True),
    ("5.2", "Entregas para Outras Cidades", True),
    ("5.3", "Código de Rastreamento", True),
    ("6", "Promoções e Descontos", False),
    ("6.1", "Tipos de Promoção", True),
    ("6.2", "Regras de Promoções", True),
    ("7", "Atendimento via WhatsApp", True),
    ("7.1", "Diretrizes de Atendimento", True),
    ("7.2", "Fluxo de Atendimento Padrão", True),
    ("7.3", "Situações Especiais", True),
    ("8", "Garantia", False),
    ("8.1", "Garantia Legal", True),
    ("8.2", "Garantia do Fabricante", True),
    ("8.3", "O que Não Cobre a Garantia", True),
    ("9", "Privacidade e Proteção de Dados", True),
    ("10", "Disposições Finais", True),
)
_TOP_LEVEL_TITLES = {section: title for section, title, _ in _OUTLINE if "." not in section}


@dataclass(frozen=True)
class PolicyChunk:
    """One section of the manual: the body is clean text, tables as structured lines."""

    section: str
    title: str
    parent_title: str | None
    page: int
    text: str

    @property
    def heading(self) -> str:
        """ "4.1 Título" for a subsection and "4. Título" for a first-level section."""
        separator = "." if "." not in self.section else ""
        return f"{self.section}{separator} {self.title}"

    @property
    def embedding_text(self) -> str:
        """What is embedded: the parent title (if any), the heading and the body."""
        parts = [self.parent_title, self.heading, self.text]
        return "\n".join(part for part in parts if part)


@dataclass(frozen=True)
class PolicyManual:
    """The checked manual: the 25 chunks and the tables, ready for the F08 to cross-check."""

    version: str
    page_count: int
    chunks: tuple[PolicyChunk, ...]
    business_hours: tuple[BusinessHoursRow, ...]
    company: CompanyData
    payment_methods: tuple[PaymentMethodRow, ...]
    shipping_options: tuple[ShippingOptionRow, ...]

    def chunk(self, section: str) -> PolicyChunk:
        for chunk in self.chunks:
            if chunk.section == section:
                return chunk
        raise KeyError(section)


def _format_error(detail: str, source_name: str) -> PolicyManualError:
    return PolicyManualError(FORMAT_MESSAGE.format(detail=detail, name=source_name))


def _broken_text_error(source_name: str) -> PolicyManualError:
    return PolicyManualError(BROKEN_TEXT_MESSAGE.format(name=source_name))


def _has_broken_characters(text: str) -> bool:
    return _REPLACEMENT_CHARACTER in text or _MOJIBAKE.search(text) is not None


def _clean_page(text: str) -> str:
    """Drop the running header and the `Página N` footer, when they are there."""
    if text.startswith(_RUNNING_HEADER):
        text = text[len(_RUNNING_HEADER) :]
    return _FOOTER.sub("", text).strip()


def _heading_pattern(section: str, title: str) -> re.Pattern[str]:
    number = f"{section}\\." if "." not in section else re.escape(section)
    return re.compile(rf"(?<![\w.]){number} {re.escape(title)}(?!\w)")


@dataclass(frozen=True)
class _Located:
    section: str
    title: str
    chunked: bool
    start: int
    end: int


def _locate_headings(text: str, source_name: str) -> list[_Located]:
    located: list[_Located] = []
    cursor = 0
    for section, title, chunked in _OUTLINE:
        match = _heading_pattern(section, title).search(text, cursor)
        if match is None:
            raise _format_error(f"seção {section} não encontrada", source_name)
        located.append(_Located(section, title, chunked, match.start(), match.end()))
        cursor = match.end()
    return located


def _format_body(text: str) -> str:
    """Each list item starts a new line with a bullet."""
    return _LIST_BULLET.sub("\n• ", text).strip()


def parse_policy_manual(
    pages: Sequence[str], *, source_name: str = POLICIES_PDF_NAME
) -> PolicyManual:
    """Check the text of the pages (the first one is the cover) and build the manual.

    Checks run in this order: page count, quality of the text, version, headings, tables and
    contacts, required words, chunk count. The first failure raises `PolicyManualError`.
    """
    texts = tuple(normalize_text(page) for page in pages)
    if len(texts) != EXPECTED_PAGE_COUNT:
        raise _format_error(
            f"páginas encontradas: {len(texts)}; esperadas: {EXPECTED_PAGE_COUNT}", source_name
        )
    if any(_has_broken_characters(text) for text in texts):
        raise _broken_text_error(source_name)
    cover = texts[0]
    if f"Versão {EXPECTED_VERSION}" not in cover:
        raise _format_error(f"versão {EXPECTED_VERSION} não encontrada na capa", source_name)

    combined = ""
    page_starts: list[int] = []
    for page_text in texts[1:]:
        page_starts.append(len(combined))
        combined += _clean_page(page_text) + " "

    located = _locate_headings(combined, source_name)
    bodies: dict[str, str] = {}
    chunks_meta: list[tuple[_Located, str]] = []
    for index, item in enumerate(located):
        next_start = located[index + 1].start if index + 1 < len(located) else len(combined)
        body = combined[item.end : next_start].strip()
        if not item.chunked:
            if body:
                raise _format_error(
                    f"texto inesperado antes da seção {located[index + 1].section}", source_name
                )
            continue
        if item.section == "10":
            body = _SLOGAN.sub("", _LAST_UPDATE.sub("", body)).strip()
        bodies[item.section] = body
        chunks_meta.append((item, body))

    company_reading = tables.read_company_table(bodies["1.2"], source_name)
    hours, hours_text = tables.read_business_hours(bodies["2"], source_name)
    payments, payment_text = tables.read_payment_methods(bodies["3"], source_name)
    shipping, shipping_text = tables.read_shipping_options(bodies["5.2"], source_name)
    tables.check_contacts(cover, bodies["7"], source_name)
    company = tables.build_company()
    rebuilt = {
        "1.2": tables.render_company(company, company_reading),
        "2": hours_text,
        "3": payment_text,
        "5.2": shipping_text,
    }

    chunks = []
    for item, body in chunks_meta:
        # `page_starts` holds pages 2 to 8, so the count of starts up to the heading is page - 1.
        page = bisect.bisect_right(page_starts, item.start) + 1
        text = rebuilt.get(item.section, body)
        parent = None if "." not in item.section else _TOP_LEVEL_TITLES[item.section.split(".")[0]]
        chunks.append(PolicyChunk(item.section, item.title, parent, page, _format_body(text)))

    all_text = "\n".join(chunk.text for chunk in chunks)
    if any(word not in all_text for word in REQUIRED_WORDS):
        raise _broken_text_error(source_name)
    if len(chunks) != EXPECTED_CHUNK_COUNT:
        raise _format_error(
            f"trechos encontrados: {len(chunks)}; esperados: {EXPECTED_CHUNK_COUNT}", source_name
        )
    return PolicyManual(
        version=EXPECTED_VERSION,
        page_count=len(texts),
        chunks=tuple(chunks),
        business_hours=hours,
        company=company,
        payment_methods=payments,
        shipping_options=shipping,
    )


def load_policy_manual(path: Path) -> PolicyManual:
    """Extract the pages of the PDF and parse them; raises `PolicyManualError`."""
    return parse_policy_manual(extract_pdf_pages(path), source_name=path.name)
