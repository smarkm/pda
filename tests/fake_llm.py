"""假的 OpenAI 兼容服务：按用户消息里的 [[JSON 数组]] 依次给出回复，用来走通真实的 ADK + LiteLLM 链路。"""
import json, re, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

requests, DEFAULT = [], ["好的"]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, obj, code=200):
        out = json.dumps(obj).encode()
        self.send_response(code); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(out))); self.end_headers(); self.wfile.write(out)

    def do_GET(self):
        if self.path == "/v1/models": return self.reply({"data": [{"id": x} for x in ("fake", "fake-big", "text-embedding-1")]})
        if self.path == "/num": return self.reply({"v": "5"})
        if self.path == "/count": H.n = getattr(H, "n", 4) + 1; return self.reply({"v": str(H.n)})
        if self.path == "/api/ps": return self.reply({"models": [{"name": "glm-4.7-flash:latest", "size_vram": 19 * 1024 ** 3}]})
        if self.path == "/rss":
            out = "<rss><channel><title>源</title><item><title>AI 新闻</title><link>https://a.com/1</link><pubDate>Tue, 29 Dec 2026 08:00:00 GMT</pubDate></item><item><title>体育</title><link>https://a.com/2</link></item></channel></rss>".encode()
            self.send_response(200); self.send_header("content-length", str(len(out))); self.end_headers(); self.wfile.write(out); return
        if self.path == "/api/tags": return self.reply({"models": [{"name": x} for x in ("glm-4.7-flash:latest", "qwen3:8b", "gemma:2b", "bge-m3:latest")]})
        self.reply({}, 404)

    def do_POST(self):
        if self.path == "/api/show":
            name = json.loads(self.rfile.read(int(self.headers["content-length"])))["model"]
            caps = {"gemma:2b": ["completion"], "bge-m3:latest": ["embedding"], "vl": ["completion", "tools", "vision"]}.get(name, ["completion", "tools"])
            return self.reply({"capabilities": caps, "model_info": {"x.context_length": 8192}})
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        requests.append(body)
        msgs = body["messages"]
        if body["model"] == "fake-big" and "image_url" in json.dumps(msgs): return self.reply({"error": {"message": "Only 'text' content type is supported."}}, 400)
        text = lambda m: m["content"] if isinstance(m["content"], str) else "".join(p.get("text", "") for p in m["content"] or [])
        i = max(i for i, m in enumerate(msgs) if m["role"] == "user")
        found = None if re.search("程序刚才重启|你没有安排", text(msgs[i])) else re.search(r"\[\[(.*)\]\]", text(msgs[i]), re.S)      # 重启后的说明里引用了旧任务，不当成剧本
        steps = json.loads("[" + found[1] + "]") if found else DEFAULT
        n = sum(m["role"] == "assistant" for m in msgs[i + 1:])
        if found and "__die__" in steps:             # 像 mlx-lm 内存不够时那样：先回 200，处理到一半整个退出
            self.send_response(200); self.send_header("content-type", "text/event-stream"); self.end_headers(); self.wfile.write(b": keepalive 2048/17442\n\n"); return
        step = steps[min(n, len(steps) - 1)]
        if isinstance(step, str):
            deltas = [{"role": "assistant", "content": c} for c in re.findall(r"[\s\S]{1,8}", step)]
            fin = "stop"
        else:
            calls = step if isinstance(step, list) else [step]
            deltas = [{"role": "assistant", "tool_calls": [{"index": k, "id": f"c{len(requests)}_{k}", "type": "function",
                       "function": {"name": c["name"], "arguments": json.dumps(c["args"])}} for k, c in enumerate(calls)]}]
            fin = "tool_calls"
        base = {"id": "x", "created": 1, "model": body["model"]}
        self.send_response(200)
        if body.get("stream"):
            self.send_header("content-type", "text/event-stream"); self.end_headers()
            for d, f in [*((d, None) for d in deltas), ({}, fin)]:
                self.wfile.write(f"data: {json.dumps({**base, 'object': 'chat.completion.chunk', 'choices': [{'index': 0, 'delta': d, 'finish_reason': f}]})}\n\n".encode())
            if (body.get("stream_options") or {}).get("include_usage"):
                use = {"prompt_tokens": 1000 + len(requests), "completion_tokens": 20, "total_tokens": 1020 + len(requests), "prompt_tokens_details": {"cached_tokens": 400}}
                self.wfile.write(f"data: {json.dumps({**base, 'object': 'chat.completion.chunk', 'choices': [], 'usage': use})}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            msg = {"role": "assistant", "content": step if isinstance(step, str) else None}
            out = json.dumps({**base, "object": "chat.completion", "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode()
            self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(out))); self.end_headers(); self.wfile.write(out)


def start(port=0):
    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_port}/v1"
