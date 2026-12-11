from __future__ import annotations

import argparse
import logging

import uvicorn

from nospine_api.core import APP_HOME, ensure_dirs
from nospine_api.main import app


def main() -> None:
    parser = argparse.ArgumentParser(description="NOSPINE local API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("The local API must bind to loopback only")
    ensure_dirs()
    logging.basicConfig(
        filename=APP_HOME / "nospine.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    uvicorn.run(app, host=args.host, port=args.port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
