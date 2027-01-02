"""macOS：在任何应用里连按两下 Control（或 Option）时，往标准输出写一行 HIT。

只隔一会儿问一次系统「修饰键现在按着没有」，外加「到目前为止按过几次键」这个计数，用来排除 Ctrl+C 这类组合键。
不监听键盘事件，所以看不到你打的字。标准输入关闭即退出。
"""
import select, sys, time

FLAGS = {"control": 0x40000, "option": 0x80000}
ANY = 0x1E0000                          # Shift、Control、Option、Command
HOLD, GAP, EVERY = .3, .35, .02         # 每下最多按多久；两下之间最多隔多久；多久看一次（秒）


class Double:
    def __init__(self, flag):
        self.flag, self.taps, self.down, self.bad = flag, 0, False, False
        self.start = self.last = self.base = 0

    def feed(self, now, flags, count) -> bool:
        """flags 是现在按着的修饰键，count 是累计按键和点鼠标的次数。刚好完成连按两下时返回 True。"""
        mods = flags & ANY
        if mods & ~self.flag:           # 和别的修饰键一起按的不算，全松开后重新开始
            self.taps, self.bad = 0, True
        down = bool(mods & self.flag)
        if down and not self.down:
            if not self.taps or now - self.last > GAP or count != self.base:
                self.taps, self.base = 0, count
            self.start = now
        elif self.down and not down:
            if self.bad or now - self.start > HOLD or count != self.base:
                self.taps = 0
            else:
                self.taps, self.last = self.taps + 1, now
        self.down = down
        if not mods:
            self.bad = False
        if self.taps == 2:
            self.taps = 0
            return True
        return False


def main(key):
    import ctypes
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cg.CGEventSourceFlagsState.argtypes, cg.CGEventSourceFlagsState.restype = [ctypes.c_int32], ctypes.c_uint64
    cg.CGEventSourceCounterForEventType.argtypes, cg.CGEventSourceCounterForEventType.restype = [ctypes.c_int32, ctypes.c_uint32], ctypes.c_uint32
    d = Double(FLAGS[key])
    print("READY", flush=True)
    while not select.select([sys.stdin], [], [], EVERY)[0]:
        if d.feed(time.monotonic(), cg.CGEventSourceFlagsState(0), sum(cg.CGEventSourceCounterForEventType(0, t) for t in (1, 3, 10))):      # 左键、右键、按键
            print("HIT", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
