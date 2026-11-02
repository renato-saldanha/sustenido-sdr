"""Order owner, phone check, personal identifiers and the privacy boundary."""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import pkgutil
import re
from collections.abc import Iterator
from typing import Any

import pytest

import sustenido_sdr.data as data_package
from sustenido_sdr.data.models import OrderOwner, PersonalIdentifiers
from sustenido_sdr.data.phones import normalize_phone
from sustenido_sdr.data.store import DataStore
from tests.unit.data.helpers import raw_row, raw_rows


def test_order_owner_has_only_id_and_first_name(store: DataStore) -> None:
    owner = store.order_owner(8)
    assert owner == OrderOwner(customer_id=2, first_name="Ana")
    assert {field.name for field in dataclasses.fields(owner)} == {"customer_id", "first_name"}
    assert raw_row("customers", "customer_id", 2)["name"].split()[0] == "Ana"


def test_every_order_owner_is_the_raw_first_name(store: DataStore) -> None:
    customers = {r["customer_id"]: r["name"] for r in raw_rows("customers")}
    for row in raw_rows("orders"):
        owner = store.order_owner(int(row["order_id"]))
        assert owner is not None
        assert owner.customer_id == int(row["customer_id"])
        assert owner.first_name == customers[row["customer_id"]].split()[0]


@pytest.mark.parametrize(
    "phone",
    [
        "(67) 99789-0123",
        "67 99789-0123",
        "+55 (67) 99789-0123",
        "5567997890123",
        "99789-0123",
    ],
)
def test_phone_formats_match_customer_14(store: DataStore, phone: str) -> None:
    assert raw_row("customers", "customer_id", 14)["phone"] == "(67) 99789-0123"
    assert store.phone_matches(14, phone) is True


@pytest.mark.parametrize(
    ("customer_id", "phone"),
    [
        (14, "(67) 99789-0124"),
        (14, "(67) 99654-7821"),  # the phone of customer 2
        (14, "99654-7821"),
        (14, "abc"),
        (14, "123"),
        (14, ""),
        (999, "(67) 99789-0123"),
        (0, "(67) 99789-0123"),
        (-1, "(67) 99789-0123"),
    ],
)
def test_wrong_or_foreign_phone_does_not_match(
    store: DataStore, customer_id: int, phone: str
) -> None:
    assert store.phone_matches(customer_id, phone) is False


def test_nine_digits_compare_only_the_last_nine(store: DataStore) -> None:
    # A different area code with the same 9 final digits still matches without the area code.
    assert store.phone_matches(14, "99789-0123") is True
    assert store.phone_matches(14, "(11) 99789-0123") is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+55 (67) 99789-0123", "67997890123"),
        ("99789-0123", "997890123"),
        ("0 67 99789-0123", "67997890123"),
        ("(67) 99789-0123", "67997890123"),
        ("12345", None),
        ("abc", None),
        ("", None),
        ("+44 7911 123456", None),
        ("123456789012345", None),
        ("55 67 99789-012", None),
    ],
)
def test_normalize_phone_rules(raw: str, expected: str | None) -> None:
    assert normalize_phone(raw) == expected


def test_all_registered_phones_are_eleven_digits_and_unique(store: DataStore) -> None:
    phones = store.personal_identifiers().phones
    assert len(phones) == 50
    assert all(re.fullmatch(r"[0-9]{11}", phone) for phone in phones)
    assert len({phone[-9:] for phone in phones}) == 50


def test_personal_identifiers_are_unlinked_sets(store: DataStore) -> None:
    identifiers = store.personal_identifiers()
    customers = raw_rows("customers")
    assert len(identifiers.full_names) == 50
    assert len(identifiers.emails) == 49
    assert len(identifiers.phones) == 50
    assert identifiers.full_names == frozenset(r["name"] for r in customers)
    assert identifiers.emails == frozenset(r["email"].lower() for r in customers)
    for collection in (identifiers.full_names, identifiers.emails, identifiers.phones):
        assert isinstance(collection, frozenset)
        assert all(isinstance(item, str) for item in collection)
    assert {f.name for f in dataclasses.fields(identifiers)} == {"full_names", "emails", "phones"}


def test_personal_identifiers_repr_hides_values(store: DataStore) -> None:
    identifiers = store.personal_identifiers()
    secrets = [*identifiers.full_names, *identifiers.emails, *identifiers.phones]
    for text in (repr(identifiers), str(identifiers), f"{identifiers}", f"{identifiers!r}"):
        assert "50" in text
        assert "49" in text
        assert not [secret for secret in secrets if secret in text]
    assert isinstance(identifiers, PersonalIdentifiers)


def test_the_whole_store_does_not_leak_customers_in_repr(store: DataStore) -> None:
    text = repr(store) + str(vars(store).keys())
    customers = raw_rows("customers")
    assert not [r["email"] for r in customers if r["email"] in text]


# --- privacy boundary: introspection of the public interface (SVC-PRIVACY-01) ---

CUSTOMER_WORDS = re.compile(r"customers?|clients?|clientes?", re.IGNORECASE)
FORBIDDEN_PARAMETERS = {"name", "email", "phone", "nome", "telefone"}


def public_callables() -> Iterator[tuple[str, Any]]:
    """Every public function and method defined in the data package."""
    for info in pkgutil.iter_modules(data_package.__path__, data_package.__name__ + "."):
        module = importlib.import_module(info.name)
        for name, member in vars(module).items():
            if name.startswith("_") or getattr(member, "__module__", None) != module.__name__:
                continue
            if inspect.isfunction(member):
                yield f"{info.name}.{name}", member
            elif inspect.isclass(member):
                yield f"{info.name}.{name}", member
                for method_name, method in vars(member).items():
                    if method_name.startswith("_"):
                        continue
                    target = method.fget if isinstance(method, property) else method
                    if inspect.isfunction(target):
                        yield f"{info.name}.{name}.{method_name}", target


def test_public_interface_has_no_customer_listing_or_reverse_lookup() -> None:
    members = list(public_callables())
    assert len(members) > 30  # the introspection really found the interface
    offenders = [name for name, _ in members if CUSTOMER_WORDS.search(name.rsplit(".", 1)[-1])]
    assert offenders == []

    phone_parameters = []
    for name, member in members:
        if not inspect.isfunction(member):
            continue
        for parameter in inspect.signature(member).parameters:
            if parameter in FORBIDDEN_PARAMETERS:
                phone_parameters.append((name, parameter))
    # The only way a phone enters is the check against a given customer id.
    assert phone_parameters == [("sustenido_sdr.data.store.DataStore.phone_matches", "phone")]

    returns_customer_data = [
        name
        for name, member in members
        if inspect.isfunction(member)
        and re.search(r"Customer|PersonalIdentifiers|OrderOwner", str(member.__annotations__))
    ]
    assert sorted(returns_customer_data) == [
        "sustenido_sdr.data.store.DataStore.order_owner",
        "sustenido_sdr.data.store.DataStore.personal_identifiers",
    ]


def test_phone_check_returns_only_a_bool() -> None:
    method = DataStore.phone_matches
    assert str(method.__annotations__["return"]) == "bool"
    assert list(inspect.signature(method).parameters) == ["self", "customer_id", "phone"]


def test_no_public_query_finds_an_order_by_a_person_attribute() -> None:
    for name in ("get_order", "order_owner"):
        parameters = list(inspect.signature(getattr(DataStore, name)).parameters)
        assert parameters == ["self", "order_id"]


def test_records_returned_to_consumers_carry_no_customer_data(store: DataStore) -> None:
    from sustenido_sdr.data.models import Order, Product

    for record_type in (Order, Product):
        names = {field.name for field in dataclasses.fields(record_type)}
        assert not names & {"customer_id", "email", "phone", "city", "customer_name"}
