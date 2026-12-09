"""Gunicorn settings. On App Service the startup command binds port 8000
(infra/modules/app-service); the release test sets PORT (blue 8081, green 8082)."""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8080')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
worker_class = "gthread"
threads = 4
timeout = 30
# On SIGTERM a worker stops accepting and finishes in-flight requests first.
graceful_timeout = 20
keepalive = 5
# Heartbeat files in memory (tmpfs) instead of the app's file system.
worker_tmp_dir = "/dev/shm" if os.path.isdir("/dev/shm") else None  # noqa: S108 (tmpfs, per machine)
# No gunicorn control socket: nothing uses it.
control_socket_disable = True
accesslog = "-"
errorlog = "-"
access_log_format = '%(h)s "%(r)s" %(s)s %(b)s %(M)sms'
