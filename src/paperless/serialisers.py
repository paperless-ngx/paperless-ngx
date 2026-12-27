import logging
import os
from io import BytesIO

import magic
from allauth.mfa.adapter import get_adapter as get_mfa_adapter
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import TOTP
from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.models import SocialApp
from django.conf import settings
from django.contrib.auth.models import Group
from django.contrib.auth.models import Permission
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.core.files.uploadedfile import UploadedFile
from PIL import Image
from rest_framework import serializers
from rest_framework.authtoken.serializers import AuthTokenSerializer

from paperless.config import OCR_RESERVED_USER_ARGS
from paperless.fields import ObfuscatedPasswordField
from paperless.fields import is_obfuscated_password
from paperless.models import ApplicationConfiguration
from paperless.network import validate_outbound_http_url
from paperless.validators import reject_dangerous_svg
from paperless.validators import validate_raster_image

logger = logging.getLogger("paperless.settings")


class PasswordValidationMixin:
    def _has_real_password(self, value: str | None) -> bool:
        return bool(value) and not is_obfuscated_password(value)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        password = attrs.get("password")
        if not self._has_real_password(password):
            return attrs

        user = self.instance or User(
            username=attrs.get("username", ""),
            email=attrs.get("email", ""),
            first_name=attrs.get("first_name", ""),
            last_name=attrs.get("last_name", ""),
        )
        try:
            validate_password(password, user)
        except ValidationError as exc:
            raise ValidationError({"password": exc}) from exc
        return attrs


class PaperlessAuthTokenSerializer(AuthTokenSerializer):
    code = serializers.CharField(
        label="MFA Code",
        write_only=True,
        required=False,
    )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        user = attrs.get("user")
        code = attrs.get("code")
        mfa_adapter = get_mfa_adapter()
        if mfa_adapter.is_mfa_enabled(user):
            if not code:
                raise serializers.ValidationError(
                    "MFA code is required",
                )
            authenticator = Authenticator.objects.get(
                user=user,
                type=Authenticator.Type.TOTP,
            )
            if not TOTP(instance=authenticator).validate_code(
                code,
            ):
                raise serializers.ValidationError(
                    "Invalid MFA code",
                )
        return attrs


class UserSerializer(PasswordValidationMixin, serializers.ModelSerializer[User]):
    password = ObfuscatedPasswordField(required=False)
    user_permissions = serializers.SlugRelatedField(
        many=True,
        queryset=Permission.objects.exclude(content_type__app_label="admin"),
        slug_field="codename",
        required=False,
    )
    inherited_permissions = serializers.SerializerMethodField()
    is_mfa_enabled = serializers.SerializerMethodField()

    def get_is_mfa_enabled(self, user: User) -> bool:
        mfa_adapter = get_mfa_adapter()
        return mfa_adapter.is_mfa_enabled(user)

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "password",
            "first_name",
            "last_name",
            "date_joined",
            "is_staff",
            "is_active",
            "is_superuser",
            "groups",
            "user_permissions",
            "inherited_permissions",
            "is_mfa_enabled",
        )

    def get_inherited_permissions(self, obj) -> list[str]:
        return obj.get_group_permissions()

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        if self._has_real_password(password):
            instance.set_password(password)
            instance.save()

        super().update(instance, validated_data)
        return instance

    def create(self, validated_data):
        groups = None
        if "groups" in validated_data:
            groups = validated_data.pop("groups")
        user_permissions = None
        if "user_permissions" in validated_data:
            user_permissions = validated_data.pop("user_permissions")
        password = validated_data.pop("password", None)
        user = User.objects.create(**validated_data)
        # set groups
        if groups:
            user.groups.set(groups)
        # set permissions
        if user_permissions:
            user.user_permissions.set(user_permissions)
        # set password
        if self._has_real_password(password):
            user.set_password(password)
        user.save()
        return user


class GroupSerializer(serializers.ModelSerializer[Group]):
    permissions = serializers.SlugRelatedField(
        many=True,
        queryset=Permission.objects.exclude(content_type__app_label="admin"),
        slug_field="codename",
    )

    class Meta:
        model = Group
        fields = (
            "id",
            "name",
            "permissions",
        )


class SocialAccountSerializer(serializers.ModelSerializer[SocialAccount]):
    name = serializers.SerializerMethodField()

    class Meta:
        model = SocialAccount
        fields = (
            "id",
            "provider",
            "name",
        )

    def get_name(self, obj: SocialAccount) -> str:
        try:
            return obj.get_provider_account().to_str()
        except SocialApp.DoesNotExist:
            return "Unknown App"


class ProfileSerializer(PasswordValidationMixin, serializers.ModelSerializer[User]):
    email = serializers.EmailField(allow_blank=True, required=False)
    password = ObfuscatedPasswordField(required=False, allow_null=False)
    auth_token = serializers.SlugRelatedField(read_only=True, slug_field="key")
    social_accounts = SocialAccountSerializer(
        many=True,
        read_only=True,
        source="socialaccount_set",
    )
    is_mfa_enabled = serializers.SerializerMethodField()
    has_usable_password = serializers.SerializerMethodField()

    def get_is_mfa_enabled(self, user: User) -> bool:
        mfa_adapter = get_mfa_adapter()
        return mfa_adapter.is_mfa_enabled(user)

    def get_has_usable_password(self, user: User) -> bool:
        return user.has_usable_password()

    class Meta:
        model = User
        fields = (
            "email",
            "password",
            "first_name",
            "last_name",
            "auth_token",
            "social_accounts",
            "has_usable_password",
            "is_mfa_enabled",
        )


class ApplicationConfigurationSerializer(
    serializers.ModelSerializer[ApplicationConfiguration],
):
    externally_configured_variables = serializers.SerializerMethodField()
    user_args = serializers.JSONField(binary=True, allow_null=True)
    barcode_tag_mapping = serializers.JSONField(binary=True, allow_null=True)
    llm_embedding_api_key = ObfuscatedPasswordField(
        required=False,
        allow_null=True,
        max_length=1024,
    )
    llm_api_key = ObfuscatedPasswordField(
        required=False,
        allow_null=True,
        max_length=1024,
    )
    remote_ocr_api_key = ObfuscatedPasswordField(
        required=False,
        allow_null=True,
        max_length=1024,
    )

    OBFUSCATED_FIELDS = (
        "llm_embedding_api_key",
        "llm_api_key",
        "remote_ocr_api_key",
    )

    def get_externally_configured_variables(
        self,
        instance: ApplicationConfiguration,
    ) -> list[str]:
        return sorted(name for name in os.environ if name.startswith("PAPERLESS_"))

    @staticmethod
    def _require_json_object(field: str, value: object) -> None:
        if value is not None and not isinstance(value, dict):
            raise serializers.ValidationError(f"{field} must be a JSON object.")

    def validate_user_args(self, value):
        self._require_json_object("user_args", value)
        if value is not None:
            reserved = sorted(OCR_RESERVED_USER_ARGS & value.keys())
            if reserved:
                raise serializers.ValidationError(
                    f"user_args may not set arguments managed by paperless: "
                    f"{', '.join(reserved)}.",
                )
        return value

    def validate_barcode_tag_mapping(self, value):
        self._require_json_object("barcode_tag_mapping", value)
        # Each value is the regex substitute applied to a matching barcode
        if value is not None and not all(isinstance(v, str) for v in value.values()):
            raise serializers.ValidationError(
                "barcode_tag_mapping values must be strings.",
            )
        return value

    def run_validation(self, data):
        # Empty strings treated as None to avoid unexpected behavior
        if "user_args" in data and data["user_args"] == "":
            data["user_args"] = None
        if "barcode_tag_mapping" in data and data["barcode_tag_mapping"] == "":
            data["barcode_tag_mapping"] = None
        if "language" in data and data["language"] == "":
            data["language"] = None
        if "llm_output_language" in data and data["llm_output_language"] == "":
            data["llm_output_language"] = None
        for field in self.OBFUSCATED_FIELDS:
            if field in data and data[field] is not None:
                if data[field] == "":
                    data[field] = None
                # Not a real value, don't overwrite the stored one
                elif is_obfuscated_password(data[field]):
                    del data[field]
        return super().run_validation(data)

    def update(self, instance, validated_data):
        if instance.app_logo and "app_logo" in validated_data:
            instance.app_logo.delete()
        return super().update(instance, validated_data)

    def _sanitize_raster_image(self, file: UploadedFile) -> UploadedFile:
        with Image.open(file) as image:
            data = BytesIO()
            image.save(data, format=image.format)
            data.seek(0)

            return InMemoryUploadedFile(
                file=data,
                # An upload past the in memory limit is a temporary file, which has no
                # field name of its own
                field_name="app_logo",
                name=file.name,
                content_type=file.content_type,
                size=data.getbuffer().nbytes,
                charset=getattr(file, "charset", None),
            )

    def validate_app_logo(self, file: UploadedFile):
        """
        Validates and sanitizes the uploaded app logo image. Model field already restricts to
        jpg/png/gif/svg.
        """
        if file:
            mime_type = magic.from_buffer(file.read(2048), mime=True)

            if mime_type == "image/svg+xml":
                reject_dangerous_svg(file)
            else:
                validate_raster_image(file)

                if mime_type in {"image/jpeg", "image/png"}:
                    file = self._sanitize_raster_image(file)

        return file

    def validate_llm_additional_instructions(self, value: str | None) -> str | None:
        return value or None

    validate_llm_chat_instructions = validate_llm_additional_instructions

    def validate_llm_endpoint(self, value: str | None) -> str | None:
        if not value:
            return value

        try:
            validate_outbound_http_url(
                value,
                allow_internal=settings.LLM_ALLOW_INTERNAL_ENDPOINTS,
            )
        except ValueError as e:
            raise serializers.ValidationError(
                f"Invalid LLM endpoint: {e.args[0]}, see logs for details",
            ) from e

        return value

    validate_llm_embedding_endpoint = validate_llm_endpoint

    def validate_remote_ocr_endpoint(self, value: str | None) -> str | None:
        if not value:
            return value

        try:
            validate_outbound_http_url(
                value,
                allow_internal=settings.REMOTE_OCR_ALLOW_INTERNAL_ENDPOINTS,
            )
        except ValueError as e:
            raise serializers.ValidationError(
                f"Invalid remote OCR endpoint: {e.args[0]}, see logs for details",
            ) from e

        return value

    class Meta:
        model = ApplicationConfiguration
        fields = "__all__"


class TOTPActivationSerializer(serializers.Serializer[dict[str, str]]):
    secret = serializers.CharField()
    code = serializers.CharField()
