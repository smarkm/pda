import argparse, logging, os, secrets, socket, sys, threading, webbrowser

import uvicorn


def main():
    ap = argparse.ArgumentParser(prog="pda")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--open", action="store_true", help="用浏览器打开")
    ap.add_argument("--child", action="store_true", help="由桌面外壳启动：标准输入关闭时退出")
    a = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    from .server import create_app
    token = secrets.token_urlsafe(24)
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", a.port))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/?token={token}"
    server = uvicorn.Server(uvicorn.Config(create_app(token), log_level="warning", timeout_graceful_shutdown=2))
    if a.child:
        def watch():
            sys.stdin.read()
            server.should_exit = True
        threading.Thread(target=watch, daemon=True).start()
    sock.listen()
    print("READY " + url, flush=True)
    if a.open:
        webbrowser.open(url)
    server.run(sockets=[sock])


main()
