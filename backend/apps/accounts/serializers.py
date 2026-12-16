from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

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
        return attrs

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
