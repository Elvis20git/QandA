# qa/urls.py

from rest_framework.routers import DefaultRouter
from django.urls import path, include
from .views import QuestionViewSet, ResponseViewSet, ReminderViewSet

router = DefaultRouter()
router.register('questions', QuestionViewSet, basename='question')
router.register('responses', ResponseViewSet, basename='response')
router.register('reminders', ReminderViewSet, basename='reminder')

urlpatterns = [path('', include(router.urls))]

