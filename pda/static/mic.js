// 在音频线程里把麦克风声音切成小段 16 位数据，交给 voice.js
class Mic extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Int16Array(3200); this.n = 0; this.sum = 0; }
  process([[ch]]) {
    for (const x of ch || []) {
      this.sum += x * x; this.buf[this.n++] = Math.max(-1, Math.min(1, x)) * 32767;
      if (this.n === this.buf.length) { this.port.postMessage({ pcm: this.buf.slice().buffer, level: Math.sqrt(this.sum / this.n) }); this.n = 0; this.sum = 0; }
    }
    return true;
  }
}
registerProcessor('mic', Mic);
