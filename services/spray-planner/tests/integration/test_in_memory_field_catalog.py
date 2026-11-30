"""Catálogo em memória carregado do seed.json."""

import asyncio

from spray_planner.adapters.outbound.fields.in_memory import InMemoryFieldCatalog


def test_seed_loads_two_farms_and_eight_fields() -> None:
    fields = asyncio.run(InMemoryFieldCatalog.from_seed().list_fields())

    assert len(fields) == 8
    assert {f.farm_name for f in fields} == {"Fazenda Santa Rita", "Sítio Boa Esperança"}


def test_lists_by_farm_and_gets_by_id() -> None:
    catalog = InMemoryFieldCatalog.from_seed()

    santa_rita = asyncio.run(catalog.list_fields("farm-santa-rita"))
    picked = asyncio.run(catalog.get_fields(("fld-be-t7", "nope")))

    assert len(santa_rita) == 5
    assert [f.name for f in picked] == ["T7"]


def test_last_application_is_the_most_recent() -> None:
    catalog = InMemoryFieldCatalog.from_seed()

    record = asyncio.run(catalog.last_application("fld-sr-t1"))
    never = asyncio.run(catalog.last_application("fld-sr-t4"))

    assert record is not None
    assert record.product_name == "Fungicida FG-12"
    assert never is None
