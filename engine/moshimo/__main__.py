"""起動口: python -m moshimo --port 0 --token <t> --data-dir <dir>

待受を始めたら stdout に "READY <port>" を1行出す。127.0.0.1 のみにバインドする。
トークンは --token か環境変数 MOSHIMO_TOKEN で渡す。
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="moshimo-engine")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--token", default=os.environ.get("MOSHIMO_TOKEN"))
    ap.add_argument("--data-dir", default=str(Path.home() / ".moshimo-backtest"))
    args = ap.parse_args(argv)
    if not args.token:
        print("token is required", file=sys.stderr)
        sys.exit(2)

    import uvicorn

    from .api import create_app
    from .data import PriceStore

    if os.environ.get("MOSHIMO_FAKE_DATA") == "1":
        from .fake import fake_downloader, fake_splits

        store = PriceStore(Path(args.data_dir) / "prices-fake.db", fake_downloader, split_downloader=fake_splits)
    else:
        store = PriceStore(Path(args.data_dir) / "prices.db")
    app = create_app(store, args.token)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", args.port))
    sock.listen(128)
    port = sock.getsockname()[1]
    config = uvicorn.Config(app, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    print(f"READY {port}", flush=True)
    server.run(sockets=[sock])


if __name__ == "__main__":
    main()
