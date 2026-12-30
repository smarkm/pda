import argparse, json, secrets, socket, sys, threading, time, webbrowser

import uvicorn


def main():
    ap = argparse.ArgumentParser(prog="pda")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--open", action="store_true", help="用浏览器打开")
    ap.add_argument("--child", action="store_true", help="由桌面外壳启动：标准输入关闭时退出")
    a = ap.parse_args()
    from . import logs
    logs.setup()
    from .server import create_app
    token = secrets.token_urlsafe(24)
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", a.port))
    except OSError:
        sock.bind(("127.0.0.1", 0))      # 重启时原端口被占就换一个
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/?token={token}"
    app, restart = create_app(token), threading.Event()
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", log_config=None, timeout_graceful_shutdown=1))
    if a.child:
        app.state.notify = lambda n: print("NOTIFY " + json.dumps(n, ensure_ascii=False), flush=True)      # 由桌面外壳弹
        def watch():
            for line in sys.stdin:
                if line.strip() == "restart":
                    restart.set()
            restart.clear()
            server.should_exit = True

        def restart_when_idle():
            restart.wait()
            while app.state.e.runs or app.state.e.redoing or any(app.state.e.crew.values()):
                time.sleep(.3)
            server.should_exit = True
        threading.Thread(target=watch, daemon=True).start()
        threading.Thread(target=restart_when_idle, daemon=True).start()
    sock.listen()
    print("READY " + url, flush=True)
    if a.open:
        webbrowser.open(url)
    server.run(sockets=[sock])
    if not server.started:
        sys.exit(1)
    if restart.is_set():
        sys.exit(75)      # 桌面外壳看到 75 会重新拉起


if __name__ == "__main__":
    main()
