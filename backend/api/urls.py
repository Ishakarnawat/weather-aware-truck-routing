"""URL routing for WeatherRoute API."""

from django.urls import path
from . import views

urlpatterns = [
    path("health", views.health, name="health"),
    path("autocomplete", views.autocomplete, name="autocomplete"),
]
