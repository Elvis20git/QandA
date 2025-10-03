from rest_framework.routers import DefaultRouter
from django.urls import path, include
from .views import CompanyViewSet, CompanyMemberViewSet, CompanyStatusHistoryViewSet

router = DefaultRouter()
router.register('companies', CompanyViewSet, basename='company')
router.register('members', CompanyMemberViewSet, basename='member')
router.register('status-history', CompanyStatusHistoryViewSet, basename='status-history')

urlpatterns = [
    path('', include(router.urls)),

]

