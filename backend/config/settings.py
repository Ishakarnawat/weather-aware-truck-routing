"""Django settings for WeatherRoute backend."""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
# Load .env from backend/ or repo root if present (local dev only)
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "dev-insecure-secret-key-change-in-production",
)

DEBUG = os.environ.get("DJANGO_DEBUG", "True").lower() in ("1", "true", "yes")

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "api",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Stateless API: no database, no user accounts
DATABASES = {}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# CORS configuration
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

# DRF configuration without auth/database dependency
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
}

# WeatherRoute provider & domain settings
HERE_API_KEY = os.environ.get("HERE_API_KEY", "").strip()
ORS_API_KEY = os.environ.get("ORS_API_KEY", "").strip()
ROUTING_PROVIDER = os.environ.get("ROUTING_PROVIDER", "auto").strip().lower()
EMPTY_TRUCK_WEIGHT_LB = int(os.environ.get("EMPTY_TRUCK_WEIGHT_LB", "35000"))
FALLBACK_TRUCK_MAX_MPH = float(os.environ.get("FALLBACK_TRUCK_MAX_MPH", "55"))
MAX_PLAUSIBLE_SPEED_MPH = float(os.environ.get("MAX_PLAUSIBLE_SPEED_MPH", "75"))
# Dev-only fixture replay switch (never active when DEBUG=False)
WEATHER_FIXTURE = os.environ.get("WEATHER_FIXTURE", "").strip() if DEBUG else ""
