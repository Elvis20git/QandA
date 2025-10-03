# accounts/views.py
import logging
import time

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes
from django.core.mail import send_mail
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework_simplejwt.views import TokenObtainPairView

from .serializers import (
    UserSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    CustomTokenObtainPairSerializer,
)

User = get_user_model()

# Use a dedicated logger for this module/app
logger = logging.getLogger("accounts")


class ViewSetLoggingMixin:
    """Logs every request hitting this ViewSet/APIView (start, end, errors) with masking."""

    SENSITIVE_KEYS = {
        "password",
        "new_password",
        "password1",
        "password2",
        "token",
        "uid",
        "authorization",
        "access",
        "refresh",
        "email_host_password",
        "email",  # mask email for password-reset flows
    }

    def _mask(self, data):
        """Return a shallow masked copy for logs (hide sensitive keys)."""
        try:
            # DRF often provides QueryDict; coerce to plain dict for logging
            if hasattr(data, "dict"):
                data = data.dict()
            if isinstance(data, (list, tuple)):
                return data
            if isinstance(data, dict):
                masked = {}
                for k, v in data.items():
                    masked[k] = "***" if str(k).lower() in self.SENSITIVE_KEYS else v
                return masked
        except Exception:
            pass
        return data

    def initial(self, request, *args, **kwargs):
        self._start_ts = time.monotonic()
        action = getattr(self, "action", request.method.lower())
        logger.info(
            "START %s.%s method=%s path=%s user=%s params=%s data=%s",
            self.__class__.__name__,
            action,
            request.method,
            request.get_full_path(),
            getattr(request.user, "username", None),
            dict(request.query_params),
            self._mask(request.data),
        )
        return super().initial(request, *args, **kwargs)

    def finalize_response(self, request, response, *args, **kwargs):
        dur_ms = (time.monotonic() - getattr(self, "_start_ts", time.monotonic())) * 1000
        action = getattr(self, "action", request.method.lower())
        try:
            rlen = len(response.data) if hasattr(response, "data") else None
        except Exception:
            rlen = None
        logger.info(
            "END   %s.%s status=%s duration_ms=%.1f resp_len=%s",
            self.__class__.__name__,
            action,
            getattr(response, "status_code", None),
            dur_ms,
            rlen,
        )
        return super().finalize_response(request, response, *args, **kwargs)

    def handle_exception(self, exc):
        action = getattr(self, "action", None)
        logger.exception("ERROR %s.%s %s", self.__class__.__name__, action, exc)
        return super().handle_exception(exc)


class UserViewSet(ViewSetLoggingMixin, viewsets.ModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAdminUser]

    @action(methods=["post"], detail=False, permission_classes=[permissions.AllowAny])
    def forgot_password(self, request):
        ser = PasswordResetRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        # Do NOT log raw email; initial() already logged masked request.data
        email = ser.validated_data["email"]

        # Safe breadcrumb (no email value)
        logger.info("forgot_password: attempt received")

        try:
            user = User.objects.get(email=email)
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = f"{request.data.get('redirect_base', 'http://localhost:5173')}/reset?uid={uid}&token={token}"

            send_mail(
                subject="Password Reset",
                message=f"Use the following link to reset your password: {reset_url}",
                from_email=None,
                recipient_list=[email],
            )

            logger.info("forgot_password: reset email enqueued for existing account")
            # Return OK regardless, to avoid enumeration
            return Response({"detail": "If the email exists, a reset link has been sent."})
        except User.DoesNotExist:
            logger.info("forgot_password: no account for provided email; responded generically")
            return Response({"detail": "If the email exists, a reset link has been sent."})

    @action(methods=["post"], detail=False, permission_classes=[permissions.AllowAny])
    def reset_password_confirm(self, request):
        ser = PasswordResetConfirmSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        uid = ser.validated_data["uid"]
        token = ser.validated_data["token"]
        new_password = ser.validated_data["new_password"]

        # Safe breadcrumb (we do NOT log uid/token/new_password)
        logger.info("reset_password_confirm: attempt received")

        try:
            uid_int = urlsafe_base64_decode(uid).decode()
            user = User.objects.get(pk=uid_int)
        except Exception:
            logger.info("reset_password_confirm: invalid uid")
            return Response({"detail": "Invalid uid."}, status=400)

        if not default_token_generator.check_token(user, token):
            logger.info("reset_password_confirm: invalid token")
            return Response({"detail": "Invalid token."}, status=400)

        user.set_password(new_password)
        user.save()
        logger.info("reset_password_confirm: password reset successful")
        return Response({"detail": "Password has been reset."})


class CustomTokenObtainPairView(ViewSetLoggingMixin, TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer
