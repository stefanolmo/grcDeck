import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class Role(models.TextChoices):
    VIEWER = "viewer", "Viewer"
    CONTRIBUTOR = "contributor", "Contributor"
    MANAGER = "manager", "Manager"
    ADMIN = "admin", "Admin"


class AccessRole(models.Model):
    """Ruolo di accesso. I 4 ruoli di sistema (is_system) non si eliminano."""

    key = models.SlugField(primary_key=True, max_length=40)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    is_system = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["-is_system", "key"]

    def __str__(self):
        return self.name


class RolePermission(models.Model):
    """Override esplicito dei permessi di un ruolo su una risorsa (vedi ``rbac``)."""

    role = models.ForeignKey(AccessRole, on_delete=models.CASCADE, related_name="permissions")
    resource = models.CharField(max_length=60)
    actions = models.JSONField(default=list)
    scopes = models.JSONField(
        default=dict, blank=True
    )  # {"view": "unit", "edit": "assigned"}; assente = tutti

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "resource"], name="role_resource_unique")
        ]

    def __str__(self):
        return f"{self.role_id}:{self.resource}={self.actions}"


class AuthSource(models.TextChoices):
    LOCAL = "local", "Local"
    ENTRA = "entra", "Microsoft Entra ID"


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create(self, email, password, **extra):
        if not email:
            raise ValueError("L'email è obbligatoria")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_superuser", False)
        return self._create(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_superuser", True)
        extra.setdefault("role", Role.ADMIN)
        return self._create(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField()
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    # chiave di AccessRole (4 ruoli di sistema + personalizzati)
    role = models.CharField(max_length=40, default=Role.VIEWER)
    auth_source = models.CharField(
        max_length=10, choices=AuthSource.choices, default=AuthSource.LOCAL
    )
    entra_oid = models.CharField(max_length=64, null=True, blank=True, unique=True)
    language = models.CharField(
        max_length=5, choices=[("it", "Italiano"), ("en", "English")], default="it"
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False, editable=False)  # derivato dal ruolo
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="user_email_ci_unique")]
        ordering = ["email"]

    def __str__(self):
        return self.email

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip() or self.email

    @property
    def is_admin(self) -> bool:
        return self.is_superuser or self.role == Role.ADMIN

    def can(self, resource: str, action: str) -> bool:
        from . import rbac

        return rbac.user_can(self, resource, action)

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        self.is_staff = self.is_admin
        super().save(*args, **kwargs)


class AuthSettings(models.Model):
    """Impostazioni di accesso (riga unica, pk=1), modificabili dall'admin da interfaccia.

    Le variabili d'ambiente GRC_ENTRA_* / GRC_AUTH_LOCAL_ENABLED servono solo a *inizializzare*
    la riga al primo avvio; da lì in poi vale il database. Il client secret è cifrato a riposo.
    """

    entra_enabled = models.BooleanField(default=False)
    tenant_id = models.CharField(max_length=64, blank=True)
    client_id = models.CharField(max_length=64, blank=True)
    client_secret_enc = models.TextField(blank=True)
    auto_provision = models.BooleanField(default=False)
    default_role = models.CharField(max_length=40, default="viewer")
    local_login_enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(default=timezone.now)
    updated_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    def __str__(self):
        return "Auth settings"


class AuthEvent(models.Model):
    """Registro degli accessi (riusciti e falliti): serve anche al blocco anti brute-force."""

    class Kind(models.TextChoices):
        LOGIN = "login", "Login"
        LOGOUT = "logout", "Logout"
        PASSWORD_CHANGE = "password_change", "Password change"
        SETTINGS_CHANGE = "settings_change", "Settings change"
        USER_CHANGE = "user_change", "User change"

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    method = models.CharField(max_length=10, default="local")  # local | entra
    success = models.BooleanField()
    email = models.CharField(max_length=254, blank=True, db_index=True)
    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="auth_events"
    )
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    reason = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.kind} {self.email}"
