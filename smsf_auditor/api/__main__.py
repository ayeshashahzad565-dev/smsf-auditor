import uvicorn

from ..net import LOOPBACK_HOST

# This Mac only: the API is reached by the web UI's /api proxy, never from the network.
uvicorn.run("smsf_auditor.api.main:app", host=LOOPBACK_HOST, port=8000)
