import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.entities.defaults import ensure_default_fields
from apps.entities.models import ConnectionDefinition, CustomFieldDefinition

OLD = [("inventory", "0001_initial"), ("entities", "0001_initial")]
NEW = [("inventory", "0002_inventario_nuova_struttura"), ("entities", "0001_initial")]
pytestmark = pytest.mark.django_db


def test_default_connections_cover_every_inventory_pair():
    names = set(ConnectionDefinition.objects.filter(is_system=True).values_list("name", flat=True))
    assert {
        "hardware-children",
        "software-hardware",
        "contract-organization",
        "flow-data",
        "process-organization",
        "person-organization",
    } <= names


def test_default_fields_are_created_once_and_never_overwritten():
    f = CustomFieldDefinition.objects.get(entity_type="organization", name="kind")
    assert f.required and {o["value"] for o in f.options} >= {"department", "supplier"}
    f.is_active = False
    f.labels = {"it": "Categoria", "en": "Category"}
    f.save()
    ensure_default_fields()
    f.refresh_from_db()
    assert not f.is_active and f.labels["it"] == "Categoria"
    assert (
        CustomFieldDefinition.objects.filter(entity_type="organization", name="kind").count() == 1
    )


@pytest.mark.django_db(transaction=True)
def test_migration_moves_old_inventory_data():
    ex = MigrationExecutor(connection)
    ex.migrate([("inventory", "0001_initial")])
    old = ex.loader.project_state(OLD).apps
    Asset, Dept, BF = (
        old.get_model("inventory", "Asset"),
        old.get_model("inventory", "Department"),
        old.get_model("inventory", "BusinessFunction"),
    )
    a = Asset.objects.create(incremental_id=7, name="Srv", custom_fields={"x": 1})
    Dept.objects.create(incremental_id=1, name="Rep")
    BF.objects.create(incremental_id=1, name="Fun")
    CD = old.get_model("entities", "ConnectionDefinition")
    CD.objects.filter(name="asset-children").delete()
    CD.objects.create(
        name="asset-children",
        from_type="asset",
        to_type="asset",
        hierarchical=True,
        forward_labels={},
        reverse_labels={},
    )
    old.get_model("entities", "Counter").objects.update_or_create(
        key="asset", defaults={"value": 7}
    )
    old.get_model("entities", "Revision").objects.create(
        entity_type="asset",
        entity_id=a.id,
        version=1,
        action="create",
        snapshot={"connections": {"asset-children": []}},
        changes=["asset-children"],
    )

    ex = MigrationExecutor(connection)
    ex.migrate([("inventory", "0002_inventario_nuova_struttura")])
    new = ex.loader.project_state(NEW).apps
    hw = new.get_model("inventory", "Hardware").objects.get(id=a.id)
    assert hw.incremental_id == 7 and hw.custom_fields == {"x": 1}
    orgs = new.get_model("inventory", "Organization").objects.order_by("incremental_id")
    assert [(o.name, o.custom_fields["kind"], o.incremental_id) for o in orgs] == [
        ("Rep", "department", 1),
        ("Fun", "business_function", 2),
    ]
    ent = lambda n: new.get_model("entities", n)  # noqa: E731
    assert ent("Counter").objects.get(key="hardware").value == 7
    assert ent("Counter").objects.get(key="organization").value == 2
    assert not ent("Counter").objects.filter(key="asset").exists()
    assert (
        ent("ConnectionDefinition")
        .objects.filter(name="hardware-children", from_type="hardware")
        .exists()
    )
    rev = ent("Revision").objects.get(entity_id=a.id)
    assert rev.entity_type == "hardware" and "hardware-children" in rev.snapshot["connections"]
    assert rev.changes == ["hardware-children"]
    # ripristino dello stato corrente per i test successivi
    MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
