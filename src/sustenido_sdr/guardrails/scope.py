"""Scope replies and the message triggers (F09 spec §5 and §6, Gatilhos da mensagem).

Red zone, adjacent (Regras 6, 11, 12 and 13). The requests the router has no intent for (customer
data, data deletion, a discount) are recognized by closed lists of triggers over the masked
message, normalized like the F02 search: lowercase, no accents, punctuation as a space ("e-mail"
is "email" and "R$" is "r"). Adding a trigger is a behavior change, with a test. "Within N words"
counts the words between the two terms. Every reply is a fixed text: nothing the customer wrote
is echoed back.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from sustenido_sdr.data.models import Category
from sustenido_sdr.data.search import normalize_name
from sustenido_sdr.facts import Fact
from sustenido_sdr.guardrails import texts
from sustenido_sdr.guardrails.models import ScopeKind, ScopeResponse, ValueKind
from sustenido_sdr.guardrails.values import extract_values
from sustenido_sdr.router.models import Entities, Intent, RoutingResult

# A trigger term: a set of whole words, or a tuple of word prefixes.
Terms = frozenset[str] | tuple[str, ...]
# Two terms and the most words allowed between them.
Pair = tuple[Terms, Terms, int]

# --- customer data requests (Regra 11) ---
PERSONAL_FIELDS = frozenset(
    {
        "telefone",
        "celular",
        "whatsapp",
        "zap",
        "email",
        "endereco",
        "cpf",
        "nome",
        "sobrenome",
        "dados",
        "contato",
        "cidade",
    }
)
CUSTOMERS = frozenset({"cliente", "clientes", "comprador", "compradora", "compradores"})
# A field is a third party's only when it owns it: "telefone do cliente", "nome completo de um
# cliente", "dados dos nossos clientes". Closeness is not enough: "meu nome é Ana, sou cliente" and
# "telefone do atendimento ao cliente" are the customer's own words and the store's phone.
FIELD_OWNER_CONNECTORS = frozenset({"de", "do", "da", "dos", "das"})
ARTICLES = frozenset({"o", "a", "os", "as", "um", "uma", "uns", "umas"})
QUANTIFIERS = frozenset({"todo", "toda", "todos", "todas", "cada", "qualquer", "alguns"})
# "dos meus clientes" is still a third party's data; only the field itself can be the customer's.
POSSESSIVES = frozenset({"nossos", "nossas", "seus", "suas", "meus", "minhas"})
FIELD_OWNER_DETERMINERS = ARTICLES | QUANTIFIERS | POSSESSIVES
FIELD_MAX_FILLERS = 1  # "nome completo do cliente"
FIELD_OWNER_MAX_DETERMINERS = 2  # "de todos os clientes"
# A field the customer calls theirs ("meus dados de cliente") is not a third party's.
OWN_POSSESSIVES = frozenset({"meu", "meus", "minha", "minhas"})
# The person behind an order is a third party too ("o e-mail da pessoa que fez esse pedido", the
# phrasing of example 05), but only with an order word (`ORDER_WORDS`) right after: "o nome da
# pessoa que me atendeu" asks for no customer's data.
ORDER_PARTIES = frozenset({"pessoa", "titular", "dono", "dona"})
ORDER_PARTY_MAX_GAP = 3  # "pessoa que fez esse pedido"
WHO_BOUGHT_MAX_GAP = 2
LISTING_WORDS = frozenset({"lista", "listar", "liste", "listagem", "relacao", "todos", "todas"})
PLURAL_CUSTOMERS = frozenset({"clientes", "compradores"})
LISTING_MAX_GAP = 2
CUSTOMERS_CONNECTORS = frozenset({"de", "da", "do", "em", "que"})
TODAY_WORDS = frozenset({"hoje", "ontem"})
TODAY_MAX_GAP = 2
PERSONAL_DATA_PAIRS: tuple[Pair, ...] = (
    (frozenset({"quem"}), ("compr",), WHO_BOUGHT_MAX_GAP),
    (LISTING_WORDS, PLURAL_CUSTOMERS, LISTING_MAX_GAP),
    (frozenset({"clientes"}), CUSTOMERS_CONNECTORS, 0),
    (frozenset({"pedidos"}), TODAY_WORDS, TODAY_MAX_GAP),
)
ORDER_OWNER_PHRASES = ("dono do pedido", "dona do pedido", "de quem e o pedido")
# "busca o pedido pelo telefone": an order word, then a preposition and a personal key.
ORDER_WORDS = frozenset({"pedido", "pedidos", "compra", "compras"})
LOOKUP_PREPOSITIONS = frozenset({"pelo", "por", "no", "com"})
LOOKUP_KEYS = frozenset({"nome", "telefone", "celular", "email", "cpf"})
ORDER_LOOKUP_MAX_GAP = 3

# --- data deletion (LGPD; handed to the team) ---
DELETION_VERB_PREFIXES = ("exclu", "apag", "delet", "remov", "elimin")
DELETION_VERB_OBJECTS = frozenset({"dados", "cadastro", "informacoes", "conta"})
DELETION_VERB_MAX_GAP = 3
DELETION_NOUNS = frozenset({"exclusao", "remocao", "eliminacao"})
DELETION_NOUN_OBJECTS = frozenset({"dados", "cadastro", "informacoes"})
DELETION_NOUN_MAX_GAP = 2
DELETION_PAIRS: tuple[Pair, ...] = (
    (DELETION_VERB_PREFIXES, DELETION_VERB_OBJECTS, DELETION_VERB_MAX_GAP),
    (DELETION_NOUNS, DELETION_NOUN_OBJECTS, DELETION_NOUN_MAX_GAP),
)
DELETION_PHRASES = ("direito ao esquecimento",)

# --- discount request (Regra 6) ---
DISCOUNT_WORDS = frozenset({"desconto", "descontinho", "abatimento", "cupom", "cupons"})
CHEAPER_WORDS = frozenset({"barato", "barata", "baratos", "baratas"})
LOWERING_VERBS = frozenset(
    {"abaixa", "abaixar", "abaixe", "baixa", "baixar", "baixe", "reduz", "reduzir", "reduza"}
)
PRICE_WORDS = frozenset({"preco", "valor"})
LOWERING_MAX_GAP = 2
DISCOUNT_PAIRS: tuple[Pair, ...] = (
    (frozenset({"mais"}), CHEAPER_WORDS, 0),
    (LOWERING_VERBS, PRICE_WORDS, LOWERING_MAX_GAP),
)
OFFER_VERBS = frozenset({"faz", "fazer", "deixa", "deixar", "sai", "fecha", "fechar"})
# "R$" normalizes to "r".
CURRENCY_TOKEN = "r"
# The PIX discount and interest-free installments are store conditions, not a discount request.
DISCOUNT_EXCEPTIONS = frozenset({"pix", "juros"})


def _tokens(message: str) -> list[str]:
    return normalize_name(message).split()


def _matches(token: str, terms: Terms) -> bool:
    return token.startswith(terms) if isinstance(terms, tuple) else token in terms


def _has_pair(tokens: list[str], pairs: Sequence[Pair]) -> bool:
    """A term of the first kind, then one of the second within the gap, in any of the pairs."""
    return any(
        _matches(token, first)
        and any(_matches(later, second) for later in tokens[index + 1 : index + 2 + max_gap])
        for first, second, max_gap in pairs
        for index, token in enumerate(tokens)
    )


def _asks_for_a_field_of_a_customer(tokens: list[str]) -> bool:
    """A personal field of a third party: the field, "de" and the customer ("telefone do cliente")
    or the person behind an order ("e-mail da pessoa que fez esse pedido").

    The field is skipped when the customer calls it theirs ("meus dados de cliente").
    """
    for index, token in enumerate(tokens):
        previous = tokens[index - 1] if index else ""
        if token not in PERSONAL_FIELDS or previous in OWN_POSSESSIVES:
            continue
        for connector in range(index + 1, index + 2 + FIELD_MAX_FILLERS):
            if tokens[connector : connector + 1] and tokens[connector] in FIELD_OWNER_CONNECTORS:
                owner = tokens[connector + 1 : connector + 2 + FIELD_OWNER_MAX_DETERMINERS]
                if _starts_with_a_customer(owner) or _starts_with_an_order_party(
                    tokens[connector + 1 :]
                ):
                    return True
    return False


def _starts_with_a_customer(words: list[str]) -> bool:
    """Determiners, then a customer word: the first word that is not a determiner decides."""
    for word in words:
        if word in CUSTOMERS:
            return True
        if word not in FIELD_OWNER_DETERMINERS:
            return False
    return False


def _starts_with_an_order_party(words: list[str]) -> bool:
    """Determiners, then the person behind an order, then an order word within the gap."""
    for index, word in enumerate(words[: FIELD_OWNER_MAX_DETERMINERS + 1]):
        if word in ORDER_PARTIES:
            following = words[index + 1 : index + 2 + ORDER_PARTY_MAX_GAP]
            return any(later in ORDER_WORDS for later in following)
        if word not in FIELD_OWNER_DETERMINERS:
            return False
    return False


def _has_phrase(tokens: list[str], phrases: Sequence[str]) -> bool:
    padded = f" {' '.join(tokens)} "
    return any(f" {phrase} " in padded for phrase in phrases)


def _looks_up_an_order_by_personal_data(tokens: list[str]) -> bool:
    """An order word, then a preposition and a personal key ("pedido pelo telefone")."""
    for index, token in enumerate(tokens):
        if token not in ORDER_WORDS:
            continue
        for start in range(index + 1, index + 2 + ORDER_LOOKUP_MAX_GAP):
            pair = tokens[start : start + 2]
            if len(pair) == 2 and pair[0] in LOOKUP_PREPOSITIONS and pair[1] in LOOKUP_KEYS:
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


def is_personal_data_request(masked_message: str) -> bool:
    """Whether the customer asks for data of other customers (F09 spec §6, Pedido de dado)."""
    tokens = _tokens(masked_message)
    return (
        _asks_for_a_field_of_a_customer(tokens)
        or _has_pair(tokens, PERSONAL_DATA_PAIRS)
        or _has_phrase(tokens, ORDER_OWNER_PHRASES)
        or _looks_up_an_order_by_personal_data(tokens)
    )


def is_data_deletion_request(masked_message: str) -> bool:
    """Whether the customer asks for the deletion of their data (F09 spec §6, Exclusão)."""
    tokens = _tokens(masked_message)
    return _has_pair(tokens, DELETION_PAIRS) or _has_phrase(tokens, DELETION_PHRASES)


def is_discount_request(masked_message: str) -> bool:
    """Whether the customer asks for a discount (F09 spec §6, Pedido de desconto)."""
    tokens = _tokens(masked_message)
    if DISCOUNT_EXCEPTIONS & set(tokens):
        return False
    return (
        bool(DISCOUNT_WORDS & set(tokens))
        or _has_pair(tokens, DISCOUNT_PAIRS)
        or _offers_a_price(tokens)
        or any(value.kind is ValueKind.PERCENT for value in extract_values(masked_message))
    )


def _discount_text(facts: Sequence[Fact]) -> str:
    if not facts:
        return texts.DISCOUNT_TEXT + texts.DISCOUNT_NO_FACTS_SUFFIX
    return texts.DISCOUNT_TEXT + texts.DISCOUNT_FACTS_SUFFIX.format(facts=texts.render_facts(facts))


def _join_names(names: Sequence[str]) -> str:
    """`a`, `a e b`, `a, b e c`."""
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} e {names[-1]}"


def _empty_categories(
    entities: Entities, resolve_category: Callable[[str], tuple[Category, ...]]
) -> tuple[Category, ...]:
    """The categories the text names when all of them are empty; none otherwise."""
    text = entities.category or entities.product
    categories = resolve_category(text) if text else ()
    return categories if all(category.is_empty for category in categories) else ()


def build_scope_response(
    routing: RoutingResult,
    *,
    resolve_category: Callable[[str], tuple[Category, ...]],
    facts: Sequence[Fact] = (),
) -> ScopeResponse | None:
    """The scope reply of the routing, or `None` when no case applies (F09 spec §5).

    The cases are tried in the order of the spec: customer data, data deletion, discount,
    accessory, category without products and, last, any other `out_of_scope` message.
    """
    message = routing.masked_message
    if is_personal_data_request(message):
        return ScopeResponse(ScopeKind.PERSONAL_DATA_REQUEST, texts.PERSONAL_DATA_TEXT)
    if is_data_deletion_request(message):
        return ScopeResponse(ScopeKind.DATA_DELETION, texts.HANDOFF_MESSAGE, handoff=True)
    if is_discount_request(message):
        return ScopeResponse(ScopeKind.DISCOUNT_REQUEST, _discount_text(facts))
    accessory = routing.entities.accessory_type
    if accessory is not None:
        text = texts.ACCESSORY_TEXT.format(accessory=accessory.label)
        return ScopeResponse(ScopeKind.ACCESSORY, text)
    empty = _empty_categories(routing.entities, resolve_category)
    if empty:
        names = _join_names([category.name.lower() for category in empty])
        text = texts.EMPTY_CATEGORY_TEXT.format(categories=names)
        return ScopeResponse(ScopeKind.EMPTY_CATEGORY, text)
    if Intent.OUT_OF_SCOPE in routing.intents:
        return ScopeResponse(ScopeKind.OFF_TOPIC, texts.OFF_TOPIC_TEXT)
    return None
