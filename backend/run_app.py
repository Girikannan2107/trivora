"""Start Echo's API. Databricks Apps pass the port in DATABRICKS_APP_PORT; elsewhere PORT or 8000."""
import os
import sys

import uvicorn

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

if __name__ == "__main__":
    # Load the SAMPLE data in the background at start-up instead of inside the first request.
    os.environ.setdefault("ECHO_BACKGROUND_SEED", "true")
    port = int(os.environ.get("DATABRICKS_APP_PORT") or os.environ.get("PORT") or 8000)
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, proxy_headers=True, forwarded_allow_ips="*")
