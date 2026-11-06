"""Content of the manual for the F08 (spec §6): topic to sections and section to facts.

Every fact becomes an allowed value of the F09 validator, the full text of the `policy` facts
included (Regras 1 e 2). So what must never be said is in no fact at all: the sections written for
the team are dropped, the payment table loses the flat "Parcela mínima de R$ 100,00" (the PRD
decided for the installment bands, Regra 4) and the campaigns lose their percentages, names and
months (Regra 6). Labels carry no value, because the validator reads them too.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from types import MappingProxyType

from sustenido_sdr.facts import Fact, FactKind
from sustenido_sdr.policies import CompanyData, PaymentMethodRow, PolicyChunk, PolicyManual
from sustenido_sdr.store_info.models import StoreInfoTopic, UnknownSubject

SOURCE_TEMPLATE = "manual §{section}"

# Never facts (spec §3): §1 claims "mais de 300 instrumentos", with winds and orchestral strings
# (the catalog has 65 products, PRD §2); §7.1 tells the team to suggest partner stores (there are
# none, PRD §6 F09); §7.2 is the internal flow; §7.3 says to "registrar a reclamação" (nothing is
# recorded, PRD §6 F05); §10 calls the manual "um documento interno" (PRD §9 F08).
EXCLUDED_SECTIONS = ("1", "7.1", "7.2", "7.3", "10")

# In numeric form: the manual writes "7 (sete) dias corridos" (test_manual_alignment.py).
RETURN_DEADLINE = "7 dias corridos"
DEFECT_DEADLINE = "30 dias corridos"
LEGAL_WARRANTY = "90 dias"

COMPANY_SECTION = "1.2"
PAYMENT_SECTION = "3"
CAMPAIGNS_SECTION = "6.1"

# Known topics read fixed sections, without a search (spec §3); `other` goes to the search.
TOPIC_SECTIONS: Mapping[StoreInfoTopic, tuple[str, ...]] = MappingProxyType(
    {
        StoreInfoTopic.HOURS: ("2",),
        StoreInfoTopic.CONTACT: ("1.2", "2"),
        StoreInfoTopic.PAYMENT: ("3", "3.1"),
        StoreInfoTopic.RETURNS: ("4", "4.1", "4.2", "4.3", "4.4", "8.1"),
        StoreInfoTopic.SHIPPING: ("5.1", "5.2", "5.3"),
        StoreInfoTopic.WARRANTY: ("8.1", "8.2", "8.3", "4.2"),
        StoreInfoTopic.CAMPAIGNS: ("6.1", "6.2"),
        StoreInfoTopic.PRIVACY: ("9",),
    }
)

CREDIT_CARD_METHOD = "Cartão de Crédito"
CREDIT_CARD_NOTES = "parcela mínima por faixa, conforme as regras de parcelamento"
ONLINE_ONLY_TEXT = (
    "O direito de arrependimento vale para compras online. Em compra feita na loja física, essa "
    "regra não se aplica, e a equipe avalia o caso."
)
CAMPAIGNS_TEXT = (
    "A Empório da Música faz promoções periódicas ao longo do ano. "
    "Valem só as promoções ativas no momento."
)

# Typed facts added after the chunk of a section: (kind, value, label).
_ADDED_FACTS: Mapping[str, tuple[tuple[FactKind, str, str], ...]] = MappingProxyType(
    {
        "4.1": (
            (FactKind.POLICY, ONLINE_ONLY_TEXT, "Arrependimento só em compras online"),
            (
                FactKind.DEADLINE,
                RETURN_DEADLINE,
                "Prazo do arrependimento, contado do recebimento",
            ),
        ),
        "4.2": (
            (
                FactKind.DEADLINE,
                DEFECT_DEADLINE,
                "Prazo de troca por defeito de fabricação, contado da compra",
            ),
        ),
        "8.1": (
            (
                FactKind.DEADLINE,
                LEGAL_WARRANTY,
                "Garantia legal contra defeito de fabricação, contada do recebimento",
            ),
        ),
    }
)

# Subjects the manual does not cover; every pattern of a subject must match the normalized
# question (spec §6). The list is closed: anything else falls to the empty search.
_UNKNOWN_SUBJECTS: tuple[tuple[UnknownSubject, tuple[re.Pattern[str], ...]], ...] = (
    (
        UnknownSubject.STORE_PICKUP,
        (
            re.compile(
                r"\b(?:retir|busc|peg)\S*(?:\s+\S+){0,3}?\s+(?:na loja|no local|pessoalmente)\b"
            ),
        ),
    ),
    (UnknownSubject.SUNDAY_DELIVERY, (re.compile(r"\bentreg"), re.compile(r"\bdomingos?\b"))),
    (
        UnknownSubject.VOLTAGE,
        (re.compile(r"\bvoltagem|\bbivolt|\b(?:110|127|220) ?v\b|\b110 ou 220\b"),),
    ),
)


def normalize(text: str) -> str:
    """Lowercase, without accents, inner whitespace collapsed: how the rules read a question."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(without_accents.split())


def source_of(section: str) -> str:
    """`4.1` -> `manual §4.1`."""
    return SOURCE_TEMPLATE.format(section=section)


def make_fact(kind: FactKind, value: object, label: str, section: str) -> Fact:
    """A fact whose source is the given section of the manual."""
    return Fact(kind=kind, value=value, label=label, source=source_of(section))


def chunk_fact(chunk: PolicyChunk) -> Fact:
    """The default rule: the whole chunk as a `policy` fact labeled with the section title."""
    return make_fact(FactKind.POLICY, chunk.text, chunk.title, chunk.section)


def _payment_fact(row: PaymentMethodRow) -> Fact:
    # The table says "Parcela mínima de R$ 100,00" for the credit card, but the PRD decided for
    # the bands of §3.1 (Regra 4); R$ 100,00 stays allowed there, for 7x to 12x.
    notes = CREDIT_CARD_NOTES if row.method == CREDIT_CARD_METHOD else row.notes
    return make_fact(
        FactKind.POLICY,
        f"{row.method}: {row.conditions}; {notes}.",
        f"Forma de pagamento: {row.method}",
        PAYMENT_SECTION,
    )


def _contact_facts(company: CompanyData) -> list[Fact]:
    address = (
        f"{company.street}, {company.district}, {company.city}/{company.state}, "
        f"CEP {company.postal_code}"
    )
    return [
        make_fact(FactKind.CONTACT, address, "Endereço da loja", COMPANY_SECTION),
        make_fact(
            FactKind.CONTACT,
            company.whatsapp,
            "WhatsApp (atendimento por mensagem)",
            COMPANY_SECTION,
        ),
        make_fact(FactKind.CONTACT, company.phone, "Telefone para ligações", COMPANY_SECTION),
        make_fact(FactKind.CONTACT, company.email, "E-mail", COMPANY_SECTION),
    ]


def section_facts(manual: PolicyManual, section: str) -> tuple[Fact, ...]:
    """The facts of one section by the rule of the spec (§6). Sections 5.1 and 5.2 depend on the
    destination and belong to `shipping`. A section the manual lacks raises `KeyError`."""
    if section in EXCLUDED_SECTIONS:
        return ()
    if section == PAYMENT_SECTION:
        return tuple(_payment_fact(row) for row in manual.payment_methods)
    if section == CAMPAIGNS_SECTION:
        # No percentage, name, month or date: they would read as a promise (Regra 6).
        return (make_fact(FactKind.POLICY, CAMPAIGNS_TEXT, "Promoções periódicas", section),)
    facts = [chunk_fact(manual.chunk(section))]
    if section == COMPANY_SECTION:
        # The company data the F03 checked against the PDF at startup.
        facts.extend(_contact_facts(manual.company))
    facts.extend(
        make_fact(kind, value, label, section)
        for kind, value, label in _ADDED_FACTS.get(section, ())
    )
    return tuple(facts)


def unknown_subject(question: str) -> UnknownSubject | None:
    """The subject the manual does not cover that the question asks about, if any."""
    normalized = normalize(question)
    for subject, patterns in _UNKNOWN_SUBJECTS:
        if all(pattern.search(normalized) for pattern in patterns):
            return subject
    return None
