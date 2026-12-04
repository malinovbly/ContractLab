"""Native server wrapper with a private, installation-scoped graceful stop signal."""

import argparse
import asyncio

import uvicorn

from contractlab.settings import settings


def stopping() -> bool:
    path = settings().directory / "stop-request"
    try:
        return path.read_text(encoding="utf-8").strip() == settings().installation_id
    except OSError:
        return False


async def serve(component: str) -> None:
    cfg = settings()
    app = {
        "api": "contractlab.api.app:app",
        "baseline": "demo.api.app:baseline",
        "candidate": "demo.api.app:candidate",
    }[component]
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=cfg.ports[component],
            access_log=False,
            log_level="warning",
            timeout_graceful_shutdown=12,
        )
    )

    async def watch() -> None:
        while not server.should_exit:
            if stopping():
                server.should_exit = True
                return
            await asyncio.sleep(0.2)

    task = asyncio.create_task(watch())
    try:
        await server.serve()
    finally:
        task.cancel()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=["api", "baseline", "candidate"])
    args = parser.parse_args()
    asyncio.run(serve(args.component))


if __name__ == "__main__":
    main()
