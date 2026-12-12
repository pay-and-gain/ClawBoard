"""Canvas scrollbar shared by the scrolling panels and floating previews."""
import tkinter as tk

from clawboard.theme import T


class ThinBar(tk.Canvas):
    """自绘细滑动条：没有两端箭头，滑块颜色看得见、拖得动。

    直接实现 tk 的 yscrollcommand 协议，谁都能接：
        canvas.configure(yscrollcommand=bar.set)
    """

    MIN_THUMB = 28          # 滑块最小高度，再短就抓不住了

    def __init__(self, master, on_move, width=8, on_wheel=None):
        tk.Canvas.__init__(self, master, width=width, bg=T['bg'],
                           highlightthickness=0, bd=0)
        self.on_move = on_move
        self.w = width
        self._first = 0.0
        self._last = 1.0
        self._grab = None       # 按住滑块时，记录鼠标相对滑块顶端的偏移
        self._mode = 0          # 0 静默 1 悬停 2 拖动
        self.bind('<Configure>', lambda e: self._draw())
        self.bind('<Button-1>', self._press)
        self.bind('<B1-Motion>', self._move)
        self.bind('<ButtonRelease-1>', self._release)
        self.bind('<Enter>', lambda e: self._paint(1))
        self.bind('<Leave>', lambda e: self._paint(0))
        if on_wheel:
            self.bind('<MouseWheel>', on_wheel)

    # ---------- tk Scrollbar 协议 ----------
    def set(self, first, last):
        first, last = float(first), float(last)
        if abs(first - self._first) < 1e-6 and abs(last - self._last) < 1e-6:
            return
        self._first, self._last = first, last
        self._draw()

    def get(self):
        return (self._first, self._last)

    # ---------- 内部 ----------
    def _geom(self):
        """返回 (滑块顶端 y, 滑块高度, 轨道高度)"""
        h = max(1, self.winfo_height())
        span = max(0.0, min(1.0, self._last - self._first))
        if span >= 0.9999:
            return 0, h, h
        th = max(self.MIN_THUMB, int(h * span))
        y = int(self._first * (h - th) / (1.0 - span))
        return y, th, h

    def _draw(self):
        # 窗口销毁瞬间仍可能收到 <Configure>，此时 canvas 已不能画了，直接放弃
        try:
            self.delete('all')
            h = max(1, self.winfo_height())
            # Per-window DPI refresh can resize this canvas after construction.
            # Drawing at its initial width leaves a thin, misplaced thumb.
            width = max(1, self.winfo_width())
            self.create_rectangle(0, 0, width, h, fill=T['panel'], outline='')
            y, th, _ = self._geom()
            if th >= h:             # 内容不满一屏：只留一条淡轨道，不影响观感
                return
            if self._mode == 2:
                col = T['acc']      # 拖动中
            elif self._mode == 1:
                col = T['fg']       # 悬停
            else:
                col = T['fg2']      # 静默也看得见
            inset = min(1, width / 2)
            self.create_rectangle(inset, y + 1, width - inset, y + th - 1, fill=col, outline='')
        except tk.TclError:
            pass

    def _paint(self, mode):
        if self._grab is not None:
            self._mode = 2
            return
        self._mode = mode
        self._draw()

    def _press(self, e):
        y, th, h = self._geom()
        if th >= h:
            return
        if y <= e.y <= y + th:
            self._grab = e.y - y            # 抓住滑块本体
        else:
            self._grab = th // 2            # 点轨道：滑块中心跟过来
            self._move(e)
        self._mode = 2
        self._draw()

    def _move(self, e):
        if self._grab is None:
            return
        _, th, h = self._geom()
        span = max(0.0, min(1.0, self._last - self._first))
        if span >= 0.9999 or h - th <= 0:
            return
        y = max(0, min(h - th, e.y - self._grab))
        first = y * (1.0 - span) / (h - th)
        self._first = first
        self._last = first + span
        self._draw()
        self.on_move(first)

    def _release(self, e):
        self._grab = None
        self._paint(1)
