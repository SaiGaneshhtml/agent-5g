"""The demo shop's API. Small on purpose."""

import json
import logging
import os
import signal
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

if len(os.environ.get("SIGN_IN_SECRET", "")) < 32:
    logging.error("SIGN_IN_SECRET must be at least 32 characters. The API cannot start.")
    sys.exit(1)


def total(prices):
    return sum(prices) / (0 if os.environ.get("BUG") else 1)


class Api(BaseHTTPRequestHandler):
    def do_GET(self):
        code, body = 200, {"status": "ok"}
        try:
            with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3) as db:
                db.execute("SELECT 1")
            total([10, 20])
        except psycopg.OperationalError as error:
            logging.error("Cannot reach the database: %s", str(error).strip())
            code, body = 503, {"status": "degraded", "database": "down"}
        except Exception:
            logging.exception("The request failed")
            code, body = 500, {"status": "error"}
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
logging.info("Shop API is listening on port 3000")
ThreadingHTTPServer(("0.0.0.0", 3000), Api).serve_forever()
