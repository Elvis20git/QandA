# reports/urls.py  ✅
from django.urls import path, include
from rest_framework.routers import SimpleRouter
from .views import DashboardViewSet

app_name = "reports"

router = SimpleRouter()
router.register(r"", DashboardViewSet, basename="reports")  # <-- empty prefix

urlpatterns = [
    path("", include(router.urls)),
]
