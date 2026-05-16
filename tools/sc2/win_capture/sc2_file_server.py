#!/usr/bin/env python3
import argparse
import http.server
import os
import pathlib
import posixpath
import urllib.parse


class Handler(http.server.SimpleHTTPRequestHandler):
    upload_dir: pathlib.Path

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        name = pathlib.Path(posixpath.basename(parsed.path)).name
        if not name:
            self.send_error(400, "missing filename")
            return

        length = int(self.headers.get("Content-Length", "0"))
        target = self.upload_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)

        with target.open("wb") as f:
            remaining = length
            while remaining:
                chunk = self.rfile.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                f.write(chunk)
                remaining -= len(chunk)

        self.send_response(201)
        self.end_headers()
        self.wfile.write(f"saved {target}\n".encode())
        print(f"saved {target} ({target.stat().st_size} bytes)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--root", default=".")
    parser.add_argument("--upload-dir", default="./captures")
    args = parser.parse_args()

    root = pathlib.Path(args.root).resolve()
    Handler.upload_dir = pathlib.Path(args.upload_dir).resolve()
    Handler.upload_dir.mkdir(parents=True, exist_ok=True)
    os.chdir(root)

    with http.server.ThreadingHTTPServer((args.bind, args.port), Handler) as server:
        print(f"serving {root} on http://{args.bind}:{args.port}")
        print(f"uploads -> {Handler.upload_dir}")
        server.serve_forever()


if __name__ == "__main__":
    main()

