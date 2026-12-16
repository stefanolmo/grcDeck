from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.middleware.csrf import get_token
from django.shortcuts import redirect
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

from . import entra, events
from .models import AuthEvent, AuthSource, User
from .serializers import (
    AdminUserSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    ProfileUpdateSerializer,
    UserSerializer,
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
        return Response(
            {
                "local_enabled": settings.AUTH_LOCAL_ENABLED,
                "entra_enabled": settings.ENTRA_ENABLED,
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
        if not settings.AUTH_LOCAL_ENABLED:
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
    """Niente DELETE: gli utenti si disattivano (conserva lo storico)."""

    permission_classes = [IsAdminRole]
    serializer_class = AdminUserSerializer
    queryset = User.objects.all().order_by("email")
    http_method_names = ["get", "post", "patch", "head", "options"]
