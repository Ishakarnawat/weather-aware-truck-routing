"""URL routing for WeatherRoute API."""

from django.urls import path
from . import views

urlpatterns = [
    path("health", views.health, name="health"),
    path("autocomplete", views.autocomplete, name="autocomplete"),
    path("plan", views.plan_route, name="plan"),
    path("corridor", views.corridor_heatmap, name="corridor"),
]
