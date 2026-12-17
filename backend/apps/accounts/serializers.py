from django.contrib.auth.password_validation import validate_password
from django.db.models import Q
from rest_framework import serializers

from apps.core.exceptions import ApiError

from .models import AccessRole, User


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "role",
            "auth_source",
            "language",
            "is_active",
            "last_login",
            "date_joined",
        ]
        read_only_fields = [
            "id",
            "email",
            "full_name",
            "role",
            "auth_source",
            "is_active",
            "last_login",
            "date_joined",
        ]


class ProfileUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "language"]


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)

    def validate_new_password(self, value):
        validate_password(value, self.context["request"].user)
        return value


def other_active_admin(exclude_pk) -> bool:
    """Esiste almeno un altro amministratore attivo (ruolo admin o superuser)?"""
    return (
        User.objects.filter(is_active=True)
        .filter(Q(role="admin") | Q(is_superuser=True))
        .exclude(pk=exclude_pk)
        .exists()
    )


class AdminUserSerializer(serializers.ModelSerializer):
    """Gestione utenti da parte dell'amministratore."""

    password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, trim_whitespace=False
    )

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "auth_source",
            "language",
            "is_active",
            "last_login",
            "date_joined",
            "password",
        ]
        read_only_fields = ["id", "last_login", "date_joined"]

    def validate(self, attrs):
        source = attrs.get("auth_source", getattr(self.instance, "auth_source", "local"))
        password = attrs.get("password")
        if password:
            if source != "local":
                raise serializers.ValidationError({"password": "not_allowed_for_sso_user"})
            validate_password(password)
        elif self.instance is None and source == "local":
            raise serializers.ValidationError({"password": "required_for_local_user"})
        if self.instance is not None and "email" in attrs and attrs["email"] != self.instance.email:
            raise serializers.ValidationError({"email": "immutable"})
        if self.instance is not None:
            self._check_not_locking_out(attrs)
        return attrs

    def _check_not_locking_out(self, attrs):
        """Né auto-disattivazione, né l'ultimo amministratore attivo che perde i privilegi."""
        inst = self.instance
        actor = self.context["request"].user
        new_active = attrs.get("is_active", inst.is_active)
        new_role = attrs.get("role", inst.role)
        if inst.pk == actor.pk and not new_active:
            raise ApiError("cannot_disable_self", 400)
        stays_admin = new_active and (inst.is_superuser or new_role == "admin")
        if inst.is_active and inst.is_admin and not stays_admin and not other_active_admin(inst.pk):
            raise ApiError("last_admin", 400)

    def validate_email(self, value):
        qs = User.objects.filter(email__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("already_exists")
        return value

    def validate_role(self, value):
        if not AccessRole.objects.filter(key=value).exists():
            raise serializers.ValidationError("invalid_role")
        return value

    def create(self, validated):
        password = validated.pop("password", None)
        user = User(**validated)
        user.set_password(password) if password else user.set_unusable_password()
        user.save()
        return user

    def update(self, instance, validated):
        password = validated.pop("password", None)
        for k, v in validated.items():
            setattr(instance, k, v)
        if password:
            instance.set_password(password)
        instance.save()
        return instance
