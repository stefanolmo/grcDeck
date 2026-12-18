import re

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.db import transaction
from django.db.models import Q
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.core.permissions import IsAdminRole
from apps.entities.fields import SLUG_RE

from . import crypto, entra, events, rbac
from .authconfig import get_config, load_row
from .models import AccessRole, AuthEvent, AuthSource, RolePermission, User
from .serializers import (
    AdminUserSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    ProfileUpdateSerializer,
    UserSerializer,
    other_active_admin,
)

LOGIN = AuthEvent.Kind.LOGIN


class LoginThrottle(AnonRateThrottle):
    scope = "login"

    def get_rate(self):
        return settings.LOGIN_THROTTLE_RATE


@method_decorator(ensure_csrf_cookie, name="dispatch")
class AuthConfigView(APIView):
    """Cosa può fare la schermata di login. Imposta anche il cookie CSRF."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request):
        cfg = get_config()
        return Response(
            {
                "local_enabled": cfg.local_login_enabled,
                "entra_enabled": cfg.entra_ready,
                "languages": [code for code, _ in settings.LANGUAGES],
                "csrf_token": get_token(request),
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [LoginThrottle]

    def post(self, request):
        if not get_config().local_login_enabled:
            raise ApiError("local_login_disabled", status.HTTP_403_FORBIDDEN)
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        email = data.validated_data["email"].strip().lower()

        if events.is_locked_out(email):
            events.record(request, LOGIN, success=False, email=email, reason="locked_out")
            raise ApiError("too_many_attempts", status.HTTP_429_TOO_MANY_REQUESTS)

        user = authenticate(request, username=email, password=data.validated_data["password"])
        if user is None:
            events.record(request, LOGIN, success=False, email=email, reason="bad_credentials")
            raise ApiError("invalid_credentials", status.HTTP_400_BAD_REQUEST)

        login(request, user, backend="apps.accounts.backends.EmailBackend")
        events.record(request, LOGIN, success=True, email=email, user=user)
        return Response(UserSerializer(user).data)


class LogoutView(APIView):
    def post(self, request):
        events.record(
            request,
            AuthEvent.Kind.LOGOUT,
            success=True,
            email=request.user.email,
            user=request.user,
            method=request.user.auth_source,
        )
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        ser = ProfileUpdateSerializer(request.user, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(UserSerializer(request.user).data)


class PasswordChangeView(APIView):
    def post(self, request):
        user = request.user
        if user.auth_source != AuthSource.LOCAL:
            raise ApiError("password_managed_by_sso", status.HTTP_403_FORBIDDEN)
        ser = PasswordChangeSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        if not user.check_password(ser.validated_data["current_password"]):
            events.record(
                request,
                AuthEvent.Kind.PASSWORD_CHANGE,
                success=False,
                email=user.email,
                user=user,
                reason="bad_current_password",
            )
            raise ApiError("invalid_credentials", status.HTTP_400_BAD_REQUEST)
        user.set_password(ser.validated_data["new_password"])
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)  # le altre sessioni decadono, questa resta
        events.record(
            request, AuthEvent.Kind.PASSWORD_CHANGE, success=True, email=user.email, user=user
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Entra ID --------------------------------------------------------------------------
def _safe_next(request, candidate: str | None) -> str:
    if (
        candidate
        and candidate.startswith("/")
        and not candidate.startswith("//")
        and url_has_allowed_host_and_scheme(candidate, allowed_hosts={request.get_host()})
    ):
        return candidate
    return "/"


def _login_error(code: str):
    return redirect(f"{settings.PUBLIC_URL}/login?error={code}")


class EntraLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request):
        oauth_client = entra.client()
        request.session["post_login_next"] = _safe_next(request, request.GET.get("next"))
        return oauth_client.authorize_redirect(request, entra.redirect_uri())


class EntraCallbackView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request):
        oauth_client = entra.client()
        if request.GET.get("error"):
            events.record(
                request,
                LOGIN,
                success=False,
                method="entra",
                reason=f"idp:{request.GET.get('error')}"[:60],
            )
            return _login_error("entra_denied")
        try:
            token = oauth_client.authorize_access_token(request)
            claims = dict(token.get("userinfo") or {})
        except Exception:  # state/nonce/firma non validi, token scaduto, rete
            events.record(request, LOGIN, success=False, method="entra", reason="token_invalid")
            return _login_error("entra_failed")
        try:
            user = entra.resolve_user(claims)
        except ApiError as exc:
            events.record(
                request,
                LOGIN,
                success=False,
                method="entra",
                email=claims.get("email") or claims.get("preferred_username") or "",
                reason=exc.code,
            )
            return _login_error(exc.code)
        next_url = request.session.pop("post_login_next", "/")
        login(request, user, backend="apps.accounts.backends.EmailBackend")
        events.record(request, LOGIN, success=True, method="entra", email=user.email, user=user)
        return redirect(f"{settings.PUBLIC_URL}{_safe_next(request, next_url)}")


# --- Amministrazione utenti ------------------------------------------------------------
class UserAdminViewSet(viewsets.ModelViewSet):
    """Gestione utenti (solo admin). Disattivare conserva lo storico; eliminare lo stacca (email conservata)."""

    permission_classes = [IsAdminRole]
    serializer_class = AdminUserSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = User.objects.all().order_by("email")
        if q := self.request.query_params.get("search", "").strip():
            qs = qs.filter(
                Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
            )
        return qs

    def _audit(self, reason, target_email):
        events.record(
            self.request,
            AuthEvent.Kind.USER_CHANGE,
            success=True,
            email=target_email,
            user=self.request.user,
            method="admin",
            reason=reason[:60],
        )

    def perform_create(self, serializer):
        user = serializer.save()
        self._audit(f"created:{user.role}", user.email)

    def perform_update(self, serializer):
        before = serializer.instance
        was_active, was_role = before.is_active, before.role
        user = serializer.save()
        if user.is_active != was_active:
            self._audit("activated" if user.is_active else "deactivated", user.email)
        if user.role != was_role:
            self._audit(f"role:{was_role}>{user.role}", user.email)

    def perform_destroy(self, instance):
        if instance.pk == self.request.user.pk:
            raise ApiError("cannot_delete_self", 400)
        if instance.is_active and instance.is_admin and not other_active_admin(instance.pk):
            raise ApiError("last_admin", 400)
        self._audit("deleted", instance.email)  # prima di cancellare: l'email resta nel registro
        instance.delete()


# --- Ruoli e permessi ------------------------------------------------------------------
def _role_order(role):
    system = rbac.SYSTEM_ROLES
    return (system.index(role.key), "") if role.key in system else (len(system), role.key)


def unit_resources() -> list[str]:
    """Risorse su cui l'ambito «della mia articolazione» ha effetto (le altre lo trattano come «tutti»)."""
    from apps.entities.registry import all_specs

    return [s.key for s in all_specs() if s.unit_connection or s.unit_self]


class RoleView(APIView):
    """Elenco ruoli con matrice dei permessi effettivi; creazione ruoli personalizzati."""

    permission_classes = [IsAdminRole]

    @staticmethod
    def _present(role):
        return {
            "key": role.key,
            "name": role.name,
            "description": role.description,
            "is_system": role.is_system,
            "users_count": User.objects.filter(role=role.key).count(),
            "permissions": {
                r: sorted(a, key=rbac.ACTIONS.index) for r, a in rbac.resolve(role.key).items()
            },
            "scopes": rbac.resolve_scopes(role.key),
        }

    def get(self, request):
        return Response(
            {
                "actions": list(rbac.ACTIONS),
                "scopes": list(rbac.SCOPES),
                "resources": rbac.matrix_resources(),
                "resource_actions": {
                    r: list(rbac.resource_actions(r)) for r in rbac.matrix_resources()
                },
                "unit_resources": unit_resources(),
                "roles": [
                    self._present(r) for r in sorted(AccessRole.objects.all(), key=_role_order)
                ],
            }
        )

    def post(self, request):
        key = str(request.data.get("key", "")).strip().lower()
        name = str(request.data.get("name", "")).strip()
        if not name or not SLUG_RE.match(key):
            raise ApiError("invalid_role", 400)
        if AccessRole.objects.filter(key=key).exists():
            raise ApiError("role_exists", 400)
        role = AccessRole.objects.create(
            key=key, name=name[:120], description=str(request.data.get("description", ""))
        )
        return Response(self._present(role), status=status.HTTP_201_CREATED)


class RoleDetailView(APIView):
    permission_classes = [IsAdminRole]

    def _role(self, key):
        role = AccessRole.objects.filter(key=key).first()
        if role is None:
            raise ApiError("not_found", 404)
        return role

    def patch(self, request, key):
        role = self._role(key)
        if "name" in request.data and str(request.data["name"]).strip():
            role.name = str(request.data["name"]).strip()[:120]
        if "description" in request.data:
            role.description = str(request.data["description"])
        role.save()
        return Response(RoleView._present(role))

    def delete(self, request, key):
        role = self._role(key)
        if role.is_system:
            raise ApiError("system_protected", 403)
        if User.objects.filter(role=role.key).exists():
            raise ApiError("role_in_use", 409)
        role.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class RolePermissionsView(APIView):
    """PUT {permissions: {risorsa: [azioni]}}: salva in modo esplicito le risorse indicate."""

    permission_classes = [IsAdminRole]

    def put(self, request, key):
        role = AccessRole.objects.filter(key=key).first()
        if role is None:
            raise ApiError("not_found", 404)
        if role.key == "admin":
            raise ApiError("system_protected", 403)
        perms = request.data.get("permissions")
        if not isinstance(perms, dict):
            raise ApiError("invalid_permissions", 400)
        scopes = request.data.get("scopes") or {}
        if not isinstance(scopes, dict) or set(scopes) - set(perms):
            raise ApiError(
                "invalid_permissions", 400
            )  # gli ambiti viaggiano con i permessi della risorsa
        valid = set(rbac.matrix_resources())
        rows = []
        for resource, actions in perms.items():
            if (
                resource not in valid
                or not isinstance(actions, list)
                or not set(actions) <= set(rbac.resource_actions(resource))
            ):
                raise ApiError("invalid_permissions", 400, field=str(resource))
            actions = [a for a in rbac.ACTIONS if a in actions]
            if actions and "view" not in actions:
                actions = ["view", *actions]  # non si può modificare ciò che non si vede
            sc = scopes.get(resource) or {}
            if not isinstance(sc, dict) or any(
                a not in rbac.SCOPED_ACTIONS or v not in rbac.SCOPES for a, v in sc.items()
            ):
                raise ApiError("invalid_permissions", 400, field=str(resource))
            sc = {a: v for a, v in sc.items() if v != "all"}
            rows.append(RolePermission(role=role, resource=resource, actions=actions, scopes=sc))
        with transaction.atomic():
            RolePermission.objects.filter(role=role, resource__in=perms.keys()).delete()
            RolePermission.objects.bulk_create(rows)
        return Response(RoleView._present(role))


class UserDirectoryView(APIView):
    """Rubrica minima per i selettori (responsabili…): visibile a ogni utente autenticato."""

    def get(self, request):
        users = User.objects.filter(is_active=True).order_by("first_name", "last_name", "email")
        return Response(
            [{"id": str(u.pk), "email": u.email, "full_name": u.full_name} for u in users]
        )


# --- Impostazioni di accesso (SSO) ------------------------------------------------------
GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")


def _present_auth_settings():
    row = load_row()
    admin_via_entra = User.objects.filter(
        is_active=True, role="admin", auth_source=AuthSource.ENTRA, entra_oid__isnull=False
    ).exists()
    return {
        "entra_enabled": row.entra_enabled,
        "tenant_id": row.tenant_id,
        "client_id": row.client_id,
        "has_client_secret": bool(crypto.decrypt(row.client_secret_enc)),
        "auto_provision": row.auto_provision,
        "default_role": row.default_role,
        "local_login_enabled": row.local_login_enabled,
        "redirect_uri": entra.redirect_uri(),
        "admin_via_entra": admin_via_entra,  # c'è già un admin entrato con Entra almeno una volta
    }


def _guid(value, field):
    value = str(value or "").strip()
    if value and not GUID_RE.match(value):
        raise ApiError("invalid_guid", 400, field=field)
    return value.lower()


class AuthSettingsView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        return Response(_present_auth_settings())

    @transaction.atomic
    def patch(self, request):
        row = load_row()
        d = request.data
        before = _present_auth_settings()
        if "tenant_id" in d:
            row.tenant_id = _guid(d["tenant_id"], "tenant_id")
        if "client_id" in d:
            row.client_id = _guid(d["client_id"], "client_id")
        if d.get("clear_client_secret") is True:
            row.client_secret_enc = ""
        secret = d.get("client_secret")
        if isinstance(secret, str) and secret.strip():
            row.client_secret_enc = crypto.encrypt(secret.strip())
        for flag in ("entra_enabled", "auto_provision", "local_login_enabled"):
            if flag in d:
                if not isinstance(d[flag], bool):
                    raise ApiError("invalid_value", 400, field=flag)
                setattr(row, flag, d[flag])
        if "default_role" in d:
            if not AccessRole.objects.filter(key=d["default_role"]).exists():
                raise ApiError("invalid_role", 400, field="default_role")
            row.default_role = d["default_role"]

        has_secret = bool(crypto.decrypt(row.client_secret_enc))
        if row.entra_enabled and not (row.tenant_id and row.client_id and has_secret):
            raise ApiError("entra_incomplete", 400)
        if not row.entra_enabled and not row.local_login_enabled:
            raise ApiError("no_login_method", 400)
        if not row.local_login_enabled:
            # Prima di spegnere la password serve la prova che un admin possa entrare con Entra.
            if not before["admin_via_entra"]:
                raise ApiError("lockout_risk", 400)
        row.updated_at, row.updated_by = timezone.now(), request.user
        row.save()
        events.record(
            request,
            AuthEvent.Kind.SETTINGS_CHANGE,
            success=True,
            email=request.user.email,
            user=request.user,
            method="admin",
            reason=",".join(sorted(k for k in d if k != "client_secret"))[:60],
        )
        return Response(_present_auth_settings())


class AuthSettingsTestView(APIView):
    """Verifica tenant + client ID + secret presso Microsoft (con i valori del form o quelli salvati)."""

    permission_classes = [IsAdminRole]

    def post(self, request):
        row = load_row()
        tenant = _guid(request.data.get("tenant_id") or row.tenant_id, "tenant_id")
        client_id = _guid(request.data.get("client_id") or row.client_id, "client_id")
        secret = (request.data.get("client_secret") or "").strip() or crypto.decrypt(
            row.client_secret_enc
        )
        if not (tenant and client_id):
            raise ApiError("entra_incomplete", 400)
        if not secret:
            raise ApiError("secret_required", 400)
        entra.verify_app(tenant, client_id, secret)
        return Response({"ok": True})
