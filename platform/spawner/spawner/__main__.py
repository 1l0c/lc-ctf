"""Entry point.

``python -m spawner``          serve the API on CTF_SPAWNER_LISTEN (default 0.0.0.0:9000)
``python -m spawner cleanup``  remove every instance and team network, then exit
"""

import asyncio
import logging
import os
import sys

import uvicorn

from .api import create_app
from .config import ConfigError, Settings
from .core import Spawner
from .docker import DockerCLI


def main() -> None:
    logging.basicConfig(level=os.environ.get("CTF_LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(f"spawner: {exc}", file=sys.stderr)
        sys.exit(2)
    if sys.argv[1:] == ["cleanup"]:
        spawner = Spawner(settings, DockerCLI(settings.docker_bin, settings.docker_timeout))
        removed = asyncio.run(spawner.remove_all())
        print(f"removed {len(removed)} instance(s): {' '.join(removed)}")
        return
    if sys.argv[1:]:
        print("usage: python -m spawner [cleanup]", file=sys.stderr)
        sys.exit(2)
    host, _, port = os.environ.get("CTF_SPAWNER_LISTEN", "0.0.0.0:9000").rpartition(":")
    uvicorn.run(create_app(settings), host=host or "0.0.0.0", port=int(port),
                access_log=True, proxy_headers=False, server_header=False)


if __name__ == "__main__":
    main()
