import uvicorn

uvicorn.run("smsf_auditor.api.main:app", host="0.0.0.0", port=8000)
