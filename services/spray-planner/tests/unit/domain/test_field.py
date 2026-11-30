"""Talhão e registro de aplicação validam a si mesmos."""

from datetime import datetime
from decimal import Decimal

import pytest

from spray_planner.domain.entities.field import ApplicationRecord, CropRef, ProductKind
from tests.builders import make_field


def test_field_area_must_be_positive() -> None:
    with pytest.raises(ValueError, match="area"):
        make_field(area_ha="0")


def test_field_requires_name() -> None:
    with pytest.raises(ValueError, match="required"):
        make_field(name=" ")


def test_crop_requires_code_and_name() -> None:
    with pytest.raises(ValueError, match="crop"):
        CropRef("", "Soja")


def test_application_date_must_have_timezone() -> None:
    naive = datetime(2026, 11, 20, 8)
    with pytest.raises(ValueError, match="timezone"):
        ApplicationRecord("f1", naive, "Fungicida", ProductKind.FUNGICIDE)


def test_area_keeps_decimal_precision() -> None:
    assert make_field(area_ha="42.55").area_ha == Decimal("42.55")
