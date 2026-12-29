"""备好要装进安装包的东西，放在 build/ 里：代码、自带的 Python 和依赖。由 make-dmg.command 调用。"""
import argparse, json, os, re, shutil, subprocess, sys
from pathlib import Path

ROOT, PY = Path(__file__).resolve().parents[1], "3.13"
TARGETS = {"mac": (f"cpython-{PY}-macos-aarch64-none", "aarch64-apple-darwin"), "linux-x64": (f"cpython-{PY}-linux-x86_64-gnu", "x86_64-manylinux_2_28"), "linux-arm64": (f"cpython-{PY}-linux-aarch64-gnu", "aarch64-manylinux_2_28")}
DROP = ("include", "share", "lib/tcl*", "lib/tk*", "lib/libtcl*", "lib/libtk*", "lib/itcl*", "lib/thread*", "lib/pkgconfig", "lib/python3*/idlelib", "lib/python3*/tkinter", "lib/python3*/turtledemo", "lib/python3*/ensurepip",
        "lib/python3*/test", "lib/python3*/config-*", "lib/python3*/lib-dynload/_tkinter*", "lib/python3*/site-packages/pip", "lib/python3*/site-packages/pip-*", "lib/python3*/site-packages/*/tests", "lib/python3*/site-packages/litellm/proxy/_experimental/out", "bin/idle*", "bin/pip*", "bin/pydoc*", "bin/2to3*", "bin/*config")


def generic(text: str) -> str:
    """把默认配置里只适合我自己的部分换成通用的：局域网里的模型地址、Films 和用它的出片助手。"""
    def cut(pattern, to=""):
        nonlocal text
        text, n = re.subn(pattern, to, text, flags=re.M | re.S)
        assert n, "default_config.yaml 变了，改一下 pack/stage.py：" + pattern
    cut(r"^  - id: video\n.*?(?=^# -)", "\n")
    cut(r"^# 默认从 Claude 桌面版的配置里.*?\n")
    cut(r"^mcp:\n  films:\n    import_from: claude_desktop\n", "mcp: {}\n")
    cut(r"^  films_[^\n]*\n")
    cut(r"http://llm\.local:11434", "http://127.0.0.1:11434")
    cut("不写就用仓库里的 workspace/", "不写就用个人文件夹里的 PDA")
    for word in ("films", "Films", "studio.local", "小店"):
        assert word not in text, word
    return text


def version() -> str:
    return json.loads((ROOT / "desktop/package.json").read_text())["version"]


def code(out: Path):
    skip = shutil.ignore_patterns("__pycache__", ".DS_Store", "node_modules")
    shutil.copytree(ROOT / "pda", out / "code/pda", ignore=skip)
    cfg = out / "code/pda/default_config.yaml"; cfg.write_text(generic(cfg.read_text(encoding="utf-8")), encoding="utf-8")
    (out / "code/assets/logo").mkdir(parents=True); shutil.copy(ROOT / "assets/logo/pda-icon-1024.png", out / "code/assets/logo")
    shutil.copytree(ROOT / "desktop", out / "app/desktop", ignore=shutil.ignore_patterns("node_modules", "package*.json", "icon.icns", "__pycache__", ".DS_Store"))
    (out / "app/package.json").write_text(json.dumps({"name": "pda", "productName": "PDA", "version": version(), "description": "Personal Digital Assistant", "author": {"name": "PDA", "email": "noreply@example.com"}, "homepage": "https://github.com/OWNER/PDA", "desktopName": "pda.desktop", "main": "desktop/main.js"}, indent=2))


def drop(dst: Path):
    for pattern in DROP:
        for p in list(dst.glob(pattern)): shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()


def python(out: Path, uv: str, target: str):
    name, platform = TARGETS[target]
    env = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(out / "uv"), "UV_PYTHON_PREFERENCE": "only-managed"}
    subprocess.run([uv, "python", "install", "--no-bin", name], env=env, check=True)
    got = [d for d in (out / "uv").glob("cpython-*") if d.is_dir() and not d.is_symlink()]; assert len(got) == 1, got
    dst = out / "python"; os.replace(got[0], dst); shutil.rmtree(out / "uv")
    lib = next((dst / "lib").glob("python3.*")); (lib / "EXTERNALLY-MANAGED").unlink(missing_ok=True)
    subprocess.run([uv, "pip", "install", "-q", "--only-binary", ":all:", "--python-version", PY, "--python-platform", platform, "--target", str(lib / "site-packages"), "-r", str(ROOT / "requirements.txt")], env=env, check=True)
    shutil.rmtree(lib / "site-packages/bin", ignore_errors=True)
    drop(dst)
    for f in lib.glob("_sysconfigdata*.py"): f.write_text(f.read_text().replace(str(out / "uv" / got[0].name), "/opt/python").replace(str(ROOT), "/opt/pda"))      # 不把我电脑上的路径带出去
    # 先编译好：装好的应用不能往自己里面写东西，否则签名失效
    for d in (lib, out / "code/pda"):
        subprocess.run([uv, "run", "--no-project", "--python", PY, "python", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", "-s", str(d.parent), str(d)], env={**env, "UV_PYTHON_PREFERENCE": "managed", "UV_PYTHON_INSTALL_DIR": str(out / "tool")})
    shutil.rmtree(out / "tool", ignore_errors=True)


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("--uv", required=True); a.add_argument("--target", choices=TARGETS, default="mac"); a = a.parse_args()
    out = ROOT / "build"; shutil.rmtree(out, ignore_errors=True); out.mkdir()
    code(out); print("代码好了，正在准备 Python 和依赖，要几分钟…", flush=True); python(out, a.uv, a.target)
    print("版本", version(), "，Python 部分", round(sum(p.stat().st_size for p in (out / "python").rglob("*") if p.is_file() and not p.is_symlink()) / 1e6), "MB")
