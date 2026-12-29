import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-secret-change-me")
DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() == "true"
ALLOWED_HOSTS = [h.strip() for h in os.getenv("DJANGO_ALLOWED_HOSTS", "*").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.core",
    "apps.agenda",
    "apps.comercial",
    "apps.financeiro",
    "apps.producao",
    "apps.arquivos",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.PerfilMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.perfil",
                "apps.core.context_processors.agente_recente",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

if os.getenv("DB_ENGINE", "sqlite") == "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "central_grafica"),
            "USER": os.getenv("DB_USER", "postgres"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "127.0.0.1"),
            "PORT": os.getenv("DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

TIME_ZONE = os.getenv("TIME_ZONE", "America/Bahia")
USE_TZ = True
LANGUAGE_CODE = "pt-br"
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"] if (BASE_DIR / "static").exists() else []
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
INTAKE_DIR = BASE_DIR / os.getenv("INTAKE_DIR", "fixtures_ficticios/entrada_arquivos")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "25"))
INTAKE_JANELA_MINUTOS = int(os.getenv("INTAKE_JANELA_MINUTOS", "30"))
PREPRESS_SANGRIA_PAPELARIA_MM = float(os.getenv("PREPRESS_SANGRIA_PAPELARIA_MM", "3"))
PREPRESS_SANGRIA_BANNERS_MM = float(os.getenv("PREPRESS_SANGRIA_BANNERS_MM", "5"))
PREPRESS_COBERTURA_MAX = float(os.getenv("PREPRESS_COBERTURA_MAX", "300"))
BACKUP_DIR = BASE_DIR / os.getenv("BACKUP_DIR", "backups")
ALERT_LEAD_MINUTES = int(os.getenv("ALERT_LEAD_MINUTES", "60"))
AUTH_MODE = os.getenv("AUTH_MODE", "profiles")  # profiles = selecao sem senha (limitacao documentada)
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_DIR") or (Path.home() / "Downloads"))
MEGACOPIAS_CNPJ = os.getenv("MEGACOPIAS_CNPJ", "")
MEGACOPIAS_NOMES = [n.strip() for n in os.getenv(
    "MEGACOPIAS_NOMES", "MEGACÓPIAS,MEGACOPIAS,MEGA CÓPIAS").split(",") if n.strip()]
OPENCODE_BIN = os.getenv("OPENCODE_BIN", "")
TRIAGEM_TIMEOUT_SEGUNDOS = int(os.getenv("TRIAGEM_TIMEOUT_SEGUNDOS", "120"))
TRIAGEM_USAR_MODELO = os.getenv("TRIAGEM_USAR_MODELO", "False").lower() == "true"
TESSERACT_BIN = os.getenv("TESSERACT_BIN", "")
ARQUIVOS_MEGACOPIAS_DIR = Path(os.getenv(
    "ARQUIVOS_MEGACOPIAS_DIR", str(BASE_DIR.parent / "ArquivosMegacopias")))
AI_PROVIDER = os.getenv("AI_PROVIDER", "stub")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
