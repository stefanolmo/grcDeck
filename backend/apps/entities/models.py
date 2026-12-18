import uuid

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import models, transaction
from django.utils import timezone


class Counter(models.Model):
    """Contatore per tipo di entità: assegna l'``incremental_id`` leggibile (#1, #2…)."""

    key = models.CharField(max_length=40, primary_key=True)
    value = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.key}={self.value}"

    @classmethod
    def next(cls, key: str) -> int:
        with transaction.atomic():
            counter, _ = cls.objects.select_for_update().get_or_create(key=key)
            counter.value += 1
            counter.save(update_fields=["value"])
            return counter.value


class EntityBase(models.Model):
    """Base di ogni tipo di entità. I campi variabili stanno in ``custom_fields`` (JSONB)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incremental_id = models.PositiveIntegerField(editable=False)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    custom_fields = models.JSONField(default=dict, blank=True)
    responsible_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="responsible_for_%(class)s"
    )
    version = models.PositiveIntegerField(default=1, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(default=timezone.now, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        abstract = True
        ordering = ["incremental_id"]
        indexes = [GinIndex(fields=["custom_fields"], name="%(class)s_cf_gin")]
        constraints = [models.UniqueConstraint(fields=["incremental_id"], name="%(class)s_incid")]

    def __str__(self):
        return f"#{self.incremental_id} {self.name}"


class FieldType(models.TextChoices):
    TEXT = "text", "Text"
    LONG_TEXT = "long_text", "Long text"
    NUMBER = "number", "Number"
    DATE = "date", "Date"
    CHECKBOX = "checkbox", "Checkbox"
    LINK = "link", "Link"
    SELECT = "select", "Single select"
    MULTI_SELECT = "multi_select", "Multiple select"
    FILE = "file", "File"


class CustomFieldDefinition(models.Model):
    """Campo personalizzato di un tipo di entità. Il valore sta in ``entity.custom_fields[name]``."""

    entity_type = models.CharField(max_length=40, db_index=True)
    name = models.CharField(max_length=60, help_text="Nome interno stabile (immutabile)")
    labels = models.JSONField(default=dict)  # {"it": "...", "en": "..."}
    help_text = models.JSONField(default=dict, blank=True)
    type = models.CharField(max_length=20, choices=FieldType.choices)
    options = models.JSONField(default=list, blank=True)  # [{"value","labels":{it,en}}]
    required = models.BooleanField(default=False)
    default = models.JSONField(null=True, blank=True)
    position = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)  # disattivato = nascosto, valori conservati
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["entity_type", "position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["entity_type", "name"], name="customfield_name_uniq")
        ]

    def __str__(self):
        return f"{self.entity_type}.{self.name}"

    def label(self, lang="it") -> str:
        return self.labels.get(lang) or self.labels.get("it") or self.labels.get("en") or self.name


class ConnectionDefinition(models.Model):
    """Tipo di relazione N:N tra due tipi di entità (es. Sistema → Asset)."""

    name = models.CharField(max_length=60, unique=True, help_text="Nome interno stabile")
    from_type = models.CharField(max_length=40, db_index=True)
    to_type = models.CharField(max_length=40, db_index=True)
    forward_labels = models.JSONField(default=dict)  # come la vede from_type
    reverse_labels = models.JSONField(default=dict)  # come la vede to_type
    hierarchical = models.BooleanField(default=False)  # solo from==to: vieta i cicli
    is_system = models.BooleanField(default=False, editable=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.name}: {self.from_type}→{self.to_type}"

    @property
    def self_typed(self) -> bool:
        return self.from_type == self.to_type


class Connection(models.Model):
    definition = models.ForeignKey(
        ConnectionDefinition, on_delete=models.CASCADE, related_name="links"
    )
    from_type = models.CharField(max_length=40)
    from_id = models.UUIDField()
    to_type = models.CharField(max_length=40)
    to_id = models.UUIDField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["definition", "from_id", "to_id"], name="connection_unique"
            )
        ]
        indexes = [
            models.Index(fields=["from_type", "from_id"]),
            models.Index(fields=["to_type", "to_id"]),
        ]

    def __str__(self):
        return f"{self.from_type}:{self.from_id} -> {self.to_type}:{self.to_id}"


class Revision(models.Model):
    """Storico versioni: istantanea completa a ogni modifica, indipendente dall'entità."""

    class Action(models.TextChoices):
        CREATE = "create", "Create"
        UPDATE = "update", "Update"
        DELETE = "delete", "Delete"
        TRANSITION = "transition", "Transition"

    entity_type = models.CharField(max_length=40)
    entity_id = models.UUIDField()
    version = models.PositiveIntegerField()
    action = models.CharField(max_length=10, choices=Action.choices)
    snapshot = models.JSONField()
    changes = models.JSONField(default=list)  # chiavi di primo livello cambiate
    note = models.TextField(blank=True)  # motivazione (transizioni di stato)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    user_email = models.CharField(max_length=254, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["entity_type", "entity_id", "version"], name="revision_unique"
            )
        ]
        indexes = [models.Index(fields=["entity_type", "entity_id"])]

    def __str__(self):
        return f"{self.entity_type}:{self.entity_id} v{self.version} {self.action}"


def _file_path(instance, filename):
    return f"files/{instance.pk}"


class FileEntry(models.Model):
    """Allegato/evidenza. Su disco col nome = UUID; il nome originale resta nel DB."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=127, blank=True)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    file = models.FileField(upload_to=_file_path)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name
