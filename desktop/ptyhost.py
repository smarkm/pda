"""一个终端一个进程：把 shell 接到伪终端上，再和桌面外壳互传数据。只用标准库，不必编译原生模块。

标准输入：1 字节类型（d 数据 / r 改大小）+ 4 字节长度 + 内容；关闭即结束终端。
标准输出：终端的原始输出。文件描述符 3：每行 0 或 1，表示前台是否有程序在跑。
"""
import fcntl, json, os, pty, select, signal, struct, sys, termios, time

cwd, cols, rows = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
shell = next((s for s in (os.environ.get("SHELL"), "/bin/zsh", "/bin/bash", "/bin/sh") if s and os.path.exists(s)), "/bin/sh")
os.set_inheritable(3, False)


def resize(fd, cols, rows):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


pid, fd = pty.fork()
if pid == 0:
    try:
        resize(0, cols, rows)
        os.chdir(cwd)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ELECTRON_", "PDA_", "__CF"))}
        env.update(TERM="xterm-256color", COLORTERM="truecolor", TERM_PROGRAM="PDA")
        if not (env.get("LANG") or env.get("LC_ALL")):      # 从 Dock 启动时没有语言设置，中文会乱
            env["LC_CTYPE"] = "UTF-8" if sys.platform == "darwin" else "C.UTF-8"
        os.execvpe(shell, ["-" + os.path.basename(shell)], env)
    except Exception as e:
        os.write(2, f"终端没能启动：{e}\r\n".encode())
    os._exit(1)


def send(data):
    while data:
        data = data[os.write(1, data):]


os.set_blocking(fd, False)
inbox, out, busy, code = b"", b"", None, 0
try:
    while True:
        r, w, _ = select.select([0, fd], [fd] if out else [], [], 0.7)
        if fd in r:
            try:
                data = os.read(fd, 65536)
            except BlockingIOError:
                data = None
            except OSError:
                data = b""
            if data == b"":
                break
            if data:
                send(data)
        if 0 in r:
            data = os.read(0, 65536)
            if not data:
                break
            inbox += data
            while len(inbox) >= 5 and len(inbox) >= 5 + (n := struct.unpack(">I", inbox[1:5])[0]):
                kind, body, inbox = inbox[:1], inbox[5:5 + n], inbox[5 + n:]
                if kind == b"d":
                    out += body
                elif kind == b"r":
                    resize(fd, *json.loads(body))
        if w and out:
            try:
                out = out[os.write(fd, out):]
            except BlockingIOError:
                pass
        try:
            now = os.tcgetpgrp(fd) != pid
        except OSError:
            now = False
        if now != busy:
            busy = now
            os.write(3, b"1\n" if busy else b"0\n")
except BrokenPipeError:
    pass
finally:
    groups = {pid}
    try:
        groups.add(os.tcgetpgrp(fd))
    except OSError:
        pass
    for sig, wait in ((signal.SIGHUP, 1.5), (signal.SIGKILL, 1)):
        for g in groups:
            try:
                if g > 0:
                    os.killpg(g, sig)
            except (ProcessLookupError, PermissionError):
                pass
        end, done = time.time() + wait, False
        while time.time() < end:
            try:
                got, status = os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                done = True
                break
            if got:
                code, done = os.waitstatus_to_exitcode(status), True
                break
            time.sleep(.03)
        if done:
            break
sys.exit(code if code >= 0 else 128 - code)
