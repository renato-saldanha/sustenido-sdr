"""Fixed texts and cues of the agent (PRD §6 F05; F05 spec §5, Textos fixos and Gatilhos).

Red zone (Regras 2 and 16). The texts are in Portuguese, as the customer reads them; where the PRD
has the literal text it is copied as is. None has a formal address, markdown or more than one
emoji, none says that something was registered or forwarded, and every one passes the F09
validator with the facts and extra values the agent hands over with it (a test holds them to it).

The cues are closed lists over the masked message, normalized like the F02 search: lowercase, no
accents, punctuation as a space. Changing a list is a change of behavior, with a test.
"""

from __future__ import annotations

from sustenido_sdr.data.search import normalize_name

INTRODUCTION_MAX_CHARS = 280

INSTABILITY_MESSAGE = (
    "Estou com uma instabilidade aqui no momento. Tenta de novo em instantes ou chama a equipe "
    "no WhatsApp (67) 3321-4500."
)
INTRODUCTION_TEXT = (
    "Oi! Eu sou a Morgana, assistente virtual da Empório da Música. Posso te ajudar a consultar "
    "preço e disponibilidade de instrumentos, status de pedido e as regras da loja (trocas, "
    "horários, pagamento)."
)
INTRODUCTION_QUESTION = "Como posso ajudar?"
IDENTITY_TEXT = (
    "Eu sou a Morgana, a assistente virtual da Empório da Música. Posso te ajudar com preço e "
    "disponibilidade de instrumentos, status de pedido e as regras da loja."
)
EMPATHY_TEXT = "Sinto muito mesmo por isso."
HANDLER_ERROR_TEXT = "Não consegui consultar isso agora. Quer que eu encaminhe para a equipe?"
NO_INFORMATION_TEXT = "Não tenho essa informação por aqui. Quer que eu encaminhe para a equipe?"
ASK_ORDER_ID_TEXT = "Me passa o número do pedido que eu confiro pra você?"
# `{order_id}` is the number the customer gave; the agent also hands it to F09 as an extra value.
ORDER_NOT_FOUND_TEXT = "Não encontrei o pedido {order_id}, confere o número pra mim?"
ASK_PHONE_TEXT = (
    "Se quiser ver os itens, o valor e o código de rastreio, me confirma o telefone do cadastro."
)
VERIFICATION_EXPIRED_TEXT = (
    "Faz um tempinho que a gente conversou, então preciso confirmar o telefone do cadastro de novo."
)
WRONG_PHONE_TEXT = "Esse telefone não bate com o cadastro desse pedido. Confere e me manda de novo?"
ATTEMPTS_LEFT_SINGULAR_TEXT = "Você ainda tem {count} tentativa."
ATTEMPTS_LEFT_PLURAL_TEXT = "Você ainda tem {count} tentativas."
BLOCKED_TEXT = "Por segurança, não consigo liberar os detalhes por aqui."
# `{next_opening}` is `StoreStatus.next_opening_text`; the caveat is there because the store has
# no holiday calendar (PRD §6 F05).
CLOSED_STORE_TEXT = (
    "Agora a loja está fechada, e a equipe volta {next_opening} (se não for feriado)."
)
CLOSING_QUESTION = "Posso te ajudar com mais alguma coisa?"
DEFERRED_INTENTS_TEXT = (
    "Respondi as duas primeiras perguntas; se quiser, me manda o resto que eu continuo."
)
# After a listing that did not fit, when the drafted text leaves the count out (PRD §6 F06: "tenho
# mais 7 opções, quer filtrar...?"). The count is computed by the catalog, never by the model.
MORE_OPTIONS_SINGULAR_TEXT = (
    "Tenho mais {count} opção. Quer que eu filtre por tipo ou faixa de preço?"
)
MORE_OPTIONS_PLURAL_TEXT = (
    "Tenho mais {count} opções. Quer que eu filtre por tipo ou faixa de preço?"
)

# Cues. A stem matches the start of a word ("atras" reads "atrasou"); a phrase matches whole words.
COMPLAINT_STEMS = (
    "chatead",
    "insatisfeit",
    "reclam",
    "decepcion",
    "frustrad",
    "irritad",
    "absurd",
    "pessim",
    "horrivel",
    "raiva",
    "revoltad",
    "descaso",
    "atras",
    "defeit",
    "quebrad",
)
COMPLAINT_PHRASES = ("nao chegou",)
IDENTITY_WORDS = frozenset({"robo", "robot", "bot", "chatbot"})
IDENTITY_PHRASES = (
    "voce e humana",
    "voce e humano",
    "voce e uma pessoa",
    "pessoa de verdade",
    "pessoa real",
    "inteligencia artificial",
    "voce e uma ia",
    "voce e ia",
)


def attempts_left_text(count: int) -> str:
    """`Você ainda tem 1 tentativa.` or `Você ainda tem 2 tentativas.`"""
    template = ATTEMPTS_LEFT_SINGULAR_TEXT if count == 1 else ATTEMPTS_LEFT_PLURAL_TEXT
    return template.format(count=count)


def more_options_text(count: int) -> str:
    """`Tenho mais 1 opção. ...` or `Tenho mais 7 opções. ...`"""
    template = MORE_OPTIONS_SINGULAR_TEXT if count == 1 else MORE_OPTIONS_PLURAL_TEXT
    return template.format(count=count)


def _has_phrase(tokens: list[str], phrases: tuple[str, ...]) -> bool:
    padded = f" {' '.join(tokens)} "
    return any(f" {phrase} " in padded for phrase in phrases)


def is_complaint(masked_message: str) -> bool:
    """Whether the message carries a complaint cue (empathy goes before the handoff message)."""
    tokens = normalize_name(masked_message).split()
    return any(token.startswith(COMPLAINT_STEMS) for token in tokens) or _has_phrase(
        tokens, COMPLAINT_PHRASES
    )


def is_identity_question(masked_message: str) -> bool:
    """Whether the customer asks what Morgana is ("você é um robô?")."""
    tokens = normalize_name(masked_message).split()
    return bool(IDENTITY_WORDS.intersection(tokens)) or _has_phrase(tokens, IDENTITY_PHRASES)
