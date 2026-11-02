"""Scope replies and the message triggers (F09 spec §5 and §6, Gatilhos da mensagem).

The requests the router has no intent for (a discount, customer data, data deletion) are
recognized by closed lists of triggers over the masked message, normalized like the F02 search
(lowercase, no accents, punctuation as a space): adding a trigger is a behavior change, with a
test (Regras 6, 11 and 13). "Within N words" counts the words between the two terms.
"""

from __future__ import annotations

from sustenido_sdr.data.search import normalize_name
from sustenido_sdr.guardrails.models import ValueKind
from sustenido_sdr.guardrails.values import extract_values

# --- discount request (Regra 6) ---
DISCOUNT_WORDS = frozenset({"desconto", "descontinho", "abatimento", "cupom", "cupons"})
CHEAPER_WORDS = frozenset({"barato", "barata", "baratos", "baratas"})
LOWERING_VERBS = frozenset(
    {"abaixa", "abaixar", "abaixe", "baixa", "baixar", "baixe", "reduz", "reduzir", "reduza"}
)
PRICE_WORDS = frozenset({"preco", "valor"})
LOWERING_MAX_GAP = 2
OFFER_VERBS = frozenset({"faz", "fazer", "deixa", "deixar", "sai", "fecha", "fechar"})
# "R$" normalizes to "r".
CURRENCY_TOKEN = "r"
# The PIX discount and interest-free installments are store conditions, not a discount request.
DISCOUNT_EXCEPTIONS = frozenset({"pix", "juros"})


def _tokens(message: str) -> list[str]:
    return normalize_name(message).split()


def _followed_within(
    tokens: list[str], first: frozenset[str], second: frozenset[str], max_gap: int
) -> bool:
    """A term of `first`, then a term of `second` with at most `max_gap` words between them."""
    for index, token in enumerate(tokens):
        if token in first and any(
            later in second for later in tokens[index + 1 : index + 2 + max_gap]
        ):
            return True
    return False


def _offers_a_price(tokens: list[str]) -> bool:
    """An offer verb, "por" and a number: "faz por R$ 9.000", "deixa por 9 mil"."""
    for index, token in enumerate(tokens):
        following = tokens[index + 1 : index + 4]
        if token not in OFFER_VERBS or following[:1] != ["por"]:
            continue
        amount = following[1:]
        if amount[:1] == [CURRENCY_TOKEN]:
            amount = amount[1:]
        if amount and amount[0].isdigit():
            return True
    return False


def is_discount_request(masked_message: str) -> bool:
    """Whether the customer asks for a discount (F09 spec §6, Pedido de desconto)."""
    tokens = _tokens(masked_message)
    if DISCOUNT_EXCEPTIONS & set(tokens):
        return False
    return (
        bool(DISCOUNT_WORDS & set(tokens))
        or _followed_within(tokens, frozenset({"mais"}), CHEAPER_WORDS, 0)
        or _followed_within(tokens, LOWERING_VERBS, PRICE_WORDS, LOWERING_MAX_GAP)
        or _offers_a_price(tokens)
        or any(value.kind is ValueKind.PERCENT for value in extract_values(masked_message))
    )
