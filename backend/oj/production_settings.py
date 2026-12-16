from utils.shortcuts import get_env

DATABASES = {
    'default': {
        'ENGINE': 'django_prometheus.db.backends.postgresql',
        'HOST': get_env("POSTGRES_HOST", "oj-postgres"),
        'PORT': get_env("POSTGRES_PORT", "5432"),
        'NAME': get_env("POSTGRES_DB"),
        'USER': get_env("POSTGRES_USER"),
        'PASSWORD': get_env("POSTGRES_PASSWORD")
    }
}

REDIS_CONF = {"host": get_env("REDIS_HOST", "oj-redis"), "port": get_env("REDIS_PORT", "6379")}

DEBUG = False

# HTTPS로만 운영하므로 로그인 쿠키가 http 요청에 실려 나가지 않게 한다
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

ALLOWED_HOSTS = ['*']

DATA_DIR = "/data"
