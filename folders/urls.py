# folders/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import SubfolderViewSet

router = DefaultRouter()
router.register("subfolders", SubfolderViewSet, basename="subfolder")

urlpatterns = [
    path("", include(router.urls)),
]
