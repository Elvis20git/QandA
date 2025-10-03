# calendarfeed/urls.py
from django.urls import path
from .views import EventsView

app_name = "calendarfeed"

urlpatterns = [
    path("events/", EventsView.as_view(), name="events"),
]
