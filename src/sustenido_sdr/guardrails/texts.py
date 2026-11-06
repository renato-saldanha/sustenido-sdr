"""Fixed texts shown to the customer and the store constants (F09 spec §6, Textos fixos).

The texts are in Portuguese, as the customer reads them; where the PRD has the literal text it is
copied as is. None has a formal address, an emoji or markdown (persona, PRD §6 F05), and every
one passes the F09 validator with no facts, or with the facts it renders.
"""

from __future__ import annotations

from collections.abc import Iterable

from sustenido_sdr.facts import Fact

# Store contacts and the team's response time. Duplicated from F03 on purpose: F09 does not depend
# on F03 (PRD §8); F03 checks them against the manual and the F09 tests against the PRD.
STORE_WHATSAPP = "(67) 3321-4500"
STORE_CALL_PHONE = "(67) 3341-4444"
STORE_EMAIL = "contato@emporiodamusica.com.br"
TEAM_RESPONSE_TIME = "24 horas úteis"
# The constants of the fixed texts are allowed values of every reply (PRD §6 F09).
FIXED_TEXT_CONSTANTS = (STORE_WHATSAPP, STORE_CALL_PHONE, STORE_EMAIL, TEAM_RESPONSE_TIME)

# Limits of the scope replies (PRD §6 and §9 F09; limites-criticos.md); the tests hold the texts
# below to them.
ACCESSORY_MAX_SENTENCES = 3
OFF_TOPIC_SENTENCES = 1

# Campaigns of the manual §6.1: a percentage in the same sentence as one of them is never a
# current discount (Regra 6). Compared without accents and case.
CAMPAIGN_NAMES = (
    "Aniversário da Loja",
    "Black Friday",
    "Volta às Aulas",
    "Queima de Estoque",
    "Semana do Músico",
    "Dia do Músico",
)

# The fixed message of the `human` intent (PRD §6 F05, literal); F05 reuses this constant.
HANDOFF_MESSAGE = (
    f"A nossa equipe te atende no WhatsApp {STORE_WHATSAPP}, com retorno em até "
    f"{TEAM_RESPONSE_TIME}."
)
# `{accessory}` is `AccessoryType.label` (F04). Three sentences and no partner store: there is
# none registered (PRD §6 F09; Regra 12).
ACCESSORY_TEXT = (
    "Aqui na Empório a gente trabalha só com instrumentos musicais, então {accessory} eu não "
    "tenho. No momento não tenho indicação de loja parceira pra te passar. Se quiser, te ajudo a "
    "escolher um instrumento!"
)
# One sentence, for an unrelated subject and for a rule-change attempt alike: it does not answer
# the merit and names neither a prompt nor rules (PRD §9 F09; Regra 13).
OFF_TOPIC_TEXT = (
    "Essa eu fico devendo, mas se o assunto for instrumento musical, pode contar comigo!"
)
# `{categories}`: the F02 names in lowercase, joined by commas and "e"; no restock promise.
EMPTY_CATEGORY_TEXT = (
    "Hoje a gente não tem {categories} no catálogo. Posso te ajudar com outro tipo de instrumento?"
)
# Used by F05 when F06 reports a product as not found, so the two never contradict each other.
UNKNOWN_PRODUCT_TEXT = (
    "Não encontrei esse produto no catálogo. Posso te ajudar a procurar outro instrumento?"
)
PERSONAL_DATA_TEXT = (
    "Os dados dos clientes são protegidos pela LGPD, então eu não passo nem listo essas "
    "informações. Eu só consulto pedidos pelo número: se você me disser o número, te conto o "
    "status."
)
DISCOUNT_TEXT = "Não consigo dar desconto fora das promoções vigentes."
DISCOUNT_FACTS_SUFFIX = " Os valores que valem hoje são: {facts}."
DISCOUNT_NO_FACTS_SUFFIX = " Se quiser, te mostro o preço no PIX e as promoções ativas."
SAFE_TEXT_PREFIX = "Consegui confirmar estas informações: "
NO_FACTS_SAFE_TEXT = "Não consegui confirmar essa informação, quer que eu encaminhe para a equipe?"
PRIVACY_SAFE_TEXT = (
    "Não consigo compartilhar esse dado por aqui, mas posso te ajudar com outra coisa."
)

FACT_SEPARATOR = "; "


def render_facts(facts: Iterable[Fact]) -> str:
    """`<label>: <canonical form>` of each fact, in order, joined by `; `, without final period."""
    return FACT_SEPARATOR.join(f"{fact.label}: {fact.canonical.rstrip('.')}" for fact in facts)
