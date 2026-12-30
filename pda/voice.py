"""语音识别：SenseVoice + 断句（Silero VAD），全部在本机跑，声音不上传也不保存。"""
import asyncio, hashlib, os, tarfile, threading, time, uuid

import httpx

from .config import HOME

DIR = HOME / "models" / "voice"
RATE, STEP, LEAD = 16000, 512, 4800
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
NAME = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
# 文件名 → SHA-256。下载来的东西先核对再用
PACK, PACK_SIZE, PACK_SUM = NAME + ".tar.bz2", 163002883, "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e"
VAD, VAD_SUM = "silero_vad.onnx", "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6"
FILES = ("model.int8.onnx", "tokens.txt", VAD)
DEFAULTS = {"language": "auto", "pause": 1.0, "zh": "", "en": "", "rate": 1.0, "barge": "on"}
IDLE = 60                       # 界面这么久没送声音来，就当已经关了
KEEP = 600                      # 模型占几百 MB 内存，闲置这么久就放掉


class Session:
    def __init__(self, pause):
        import sherpa_onnx
        c = sherpa_onnx.VadModelConfig()
        c.silero_vad.model = str(DIR / VAD)
        c.silero_vad.min_silence_duration, c.silero_vad.min_speech_duration, c.silero_vad.max_speech_duration = pause, .25, 25
        c.sample_rate = RATE
        self.vad, self.seen, self.lock = sherpa_onnx.VoiceActivityDetector(c, buffer_size_in_seconds=60), time.time(), threading.Lock()
        self.rest = b""                 # 不够一格的零头，留到下次
        self.past, self.at = None, 0    # 最近的声音和它的起点，用来给每句话补上开头


class Voice:
    def __init__(self, store):
        self.store, self.sessions, self.job, self.got, self.error = store, {}, None, 0, ""
        self.model, self.lang, self.used, self.lock = None, None, 0, threading.Lock()

    def settings(self):
        return {**DEFAULTS, **self.store.get("voice", {})}

    def ready(self):
        return all((DIR / f).is_file() for f in FILES)

    def status(self):
        return {"ready": self.ready(), "downloading": bool(self.job and not self.job.done()), "got": self.got, "total": PACK_SIZE, "error": self.error, "settings": self.settings()}

    # ---- 下载 ----
    def download(self):
        if not self.ready() and not (self.job and not self.job.done()):
            self.got, self.error = 0, ""
            self.job = asyncio.create_task(self._download())

    async def _download(self):
        DIR.mkdir(parents=True, exist_ok=True)
        try:
            async with httpx.AsyncClient(timeout=60, follow_redirects=True) as http:
                await self._get(http, VAD, VAD_SUM)
                await self._get(http, PACK, PACK_SUM)
            await asyncio.to_thread(self._unpack)
        except httpx.HTTPError as e:
            self.error = f"没下载成功，检查网络后再试（要能打开 github.com）。{type(e).__name__} {e}"[:300]
        except (OSError, ValueError, tarfile.TarError) as e:
            self.error = f"没装好：{e}"[:300]

    async def _get(self, http, name, want):
        if (DIR / name).is_file():
            return
        tmp, h = DIR / (name + ".part"), hashlib.sha256()
        async with http.stream("GET", BASE + name) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                async for b in r.aiter_bytes(1 << 18):
                    f.write(b)
                    h.update(b)
                    if name == PACK:
                        self.got += len(b)
        if h.hexdigest() != want:
            tmp.unlink()
            raise ValueError("下载的文件不完整或被改过，请再试一次")
        os.replace(tmp, DIR / name)

    def _unpack(self):
        """只取需要的两个文件，按固定名字写出，不管压缩包里写的路径。"""
        with tarfile.open(DIR / PACK) as t:
            for m in t:
                name = m.name.rsplit("/", 1)[-1]
                if name in FILES and m.name == f"{NAME}/{name}" and m.isfile():
                    with open(DIR / (name + ".part"), "wb") as f:
                        src = t.extractfile(m)
                        while b := src.read(1 << 20):
                            f.write(b)
                    os.replace(DIR / (name + ".part"), DIR / name)
        (DIR / PACK).unlink()
        if not self.ready():
            raise ValueError("压缩包里缺文件")

    # ---- 识别 ----
    def recognize(self, samples) -> str:
        import sherpa_onnx
        with self.lock:
            lang = self.settings()["language"]
            if not self.model or self.lang != lang:
                self.model = sherpa_onnx.OfflineRecognizer.from_sense_voice(model=str(DIR / FILES[0]), tokens=str(DIR / FILES[1]), num_threads=4, use_itn=True, language=lang)
                self.lang = lang
            s = self.model.create_stream()
            s.accept_waveform(RATE, samples)
            self.model.decode_stream(s)
            self.used = time.time()
            text = s.result.text.strip()
        return text if any(c.isalnum() for c in text) else ""      # 咳嗽、敲桌子常常只识别出一个句号

    def start(self, mode) -> str:
        if not self.ready():
            raise RuntimeError("还没下载识别模型")
        self.sweep()
        id = uuid.uuid4().hex
        self.sessions[id] = Session(self.settings()["pause"] if mode == "chat" else .5)
        threading.Thread(target=self._warm, daemon=True).start()      # 趁用户开口之前先加载
        return id

    def _warm(self):
        import numpy as np
        try:
            self.recognize(np.zeros(RATE // 2, dtype=np.float32))
        except Exception as e:
            self.error = f"识别模型打不开：{e}"[:300]

    def feed(self, id, data: bytes, end=False) -> dict:
        """送一段 16 位单声道声音，返回这段时间里说完的话。在线程里跑。"""
        import numpy as np
        s = self.sessions.get(id)
        if not s:
            raise KeyError(id)
        with s.lock:
            s.seen, texts = time.time(), []
            data = s.rest + data
            if end:
                data += bytes(2 * STEP)
            n = len(data) // (2 * STEP) * STEP
            a, s.rest = np.frombuffer(data[:n * 2], dtype="<i2").astype(np.float32) / 32768, data[n * 2:]
            s.past = a if s.past is None else np.concatenate([s.past, a])
            if (cut := len(s.past) - 40 * RATE) > 0:
                s.past, s.at = s.past[cut:], s.at + cut
            for i in range(0, n, STEP):         # 一次送太多，它会把句子开头切错
                s.vad.accept_waveform(a[i:i + STEP])
            speaking = s.vad.is_speech_detected()
            if end:
                s.vad.flush()
                self.sessions.pop(id, None)
            while not s.vad.empty():
                seg = s.vad.front               # 断句常把第一个字切掉一点，往前多取 0.3 秒
                i = seg.start - s.at
                part = np.concatenate([s.past[max(0, i - LEAD):max(0, i)], np.array(seg.samples, dtype=np.float32)])
                s.vad.pop()
                if t := self.recognize(part):
                    texts.append(t)
        return {"speaking": speaking and not end, "texts": texts}

    def sweep(self):
        now = time.time()
        for id in [i for i, s in self.sessions.items() if now - s.seen > IDLE]:
            self.sessions.pop(id, None)
        if self.model and not self.sessions and now - self.used > KEEP and self.lock.acquire(blocking=False):
            self.model = None
            self.lock.release()
