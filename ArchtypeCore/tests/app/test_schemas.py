from datetime import UTC, datetime
from importlib import import_module
from pkgutil import walk_packages
from typing import Annotated, Any, get_args, get_origin

import pytest
from pydantic import AfterValidator, AwareDatetime, BaseModel, FutureDatetime, NaiveDatetime, PastDatetime, TypeAdapter, ValidationError

# A moment without its offset is compared and written as if it stood in the machine's own zone, and
# a browser reads one as its own local time, so no schema takes one. The schemas are read from their
# packages and not named, so a field added later is held without a line here. Each type of a moment
# is asked on its own, wherever a field holds it, in a list, a mapping or beside None.

MOMENT = datetime(2026, 11, 22, 1, 57, 35, tzinfo=UTC)
MOMENTS = (datetime, AwareDatetime, NaiveDatetime, PastDatetime, FutureDatetime)


def moments_in(annotation: Any) -> list[Any]:
    annotation = getattr(annotation, "__value__", annotation)
    parts = get_args(annotation)
    if annotation in MOMENTS or (get_origin(annotation) is Annotated and parts[0] in MOMENTS):
        return [annotation]
    return [moment for part in parts for moment in moments_in(part)]


def takes(moment: Any, value: datetime) -> bool:
    try:
        TypeAdapter(moment).validate_python(value)
    except ValidationError:
        return False
    return True


def moments_of(schema: type[BaseModel]) -> list[tuple[str, Any]]:
    fields = {name: Annotated[field.annotation, *field.metadata] if field.metadata else field.annotation for name, field in schema.model_fields.items()}
    return [(f"{schema.__name__}.{name}", moment) for name, annotation in fields.items() for moment in moments_in(annotation)]


def schemas_of(package: str) -> set[type[BaseModel]]:
    modules = [import_module(found.name) for found in walk_packages(import_module(package).__path__, f"{package}.")]
    return {item for module in modules for item in vars(module).values() if isinstance(item, type) and issubclass(item, BaseModel)}


@pytest.mark.parametrize("package", ["app.domain.schemas", "app.api.v1.schemas"])
def test_no_schema_takes_a_moment_without_its_offset(package: str) -> None:
    moments = [moment for schema in schemas_of(package) for moment in moments_of(schema)]

    assert {"TimeStampMixin.created_at", "TimeStampMixin.updated_at"} <= {name for name, _ in moments}
    assert sorted(name for name, moment in moments if takes(moment, MOMENT.replace(tzinfo=None))) == []
    assert sorted(name for name, moment in moments if not takes(moment, MOMENT)) == []


type Stamp = AwareDatetime


def with_its_offset(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("a moment carries its offset")
    return value


class Kept(BaseModel):
    alone: AwareDatetime
    listed: list[AwareDatetime]
    named: dict[str, AwareDatetime | None]
    aliased: Stamp
    checked: Annotated[datetime, AfterValidator(with_its_offset)]
    either: Annotated[datetime, AfterValidator(with_its_offset)] | None


class Plain(BaseModel):
    alone: datetime
    listed: list[datetime]
    named: dict[str, datetime | None]
    past: PastDatetime
    marked: Annotated[datetime, "a note"] | None
    naive: NaiveDatetime
    future: FutureDatetime


def test_a_moment_is_found_wherever_a_field_holds_it() -> None:
    naive = [name for name, moment in moments_of(Plain) if takes(moment, MOMENT.replace(tzinfo=None)) or not takes(moment, MOMENT)]

    assert naive == [f"Plain.{name}" for name in Plain.model_fields]
    assert [name for name, moment in moments_of(Kept) if takes(moment, MOMENT) and not takes(moment, MOMENT.replace(tzinfo=None))] == [f"Kept.{name}" for name in Kept.model_fields]
