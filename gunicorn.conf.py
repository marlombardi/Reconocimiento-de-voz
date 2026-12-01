import os

bind = "0.0.0.0:" + os.environ.get("PORT", "10000")
workers = 1
threads = 2
timeout = 180
accesslog = "-"
errorlog = "-"
# OAuth callback authorization codes must never appear in access logs.
access_log_format = '%(h)s %(m)s %(U)s %(s)s %(L)s'
