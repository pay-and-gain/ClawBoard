# -*- coding: utf-8 -*-
"""通用控件 + 弹窗 + 布局 / 事件 helper。

坑①/坑② 固化点：
  pack_static_then_fill()  固定尺寸控件先 pack、带 expand 的控件后 pack
  bind_recursive()         Tk 事件不冒泡，逐个给子控件接管事件
"""
import re
import tkinter as tk

from clawboard.config import FONT, FONT_B, FONT_SM, FONT_MONO, WHEEL_LINES, scaled
from clawboard.theme import T
from clawboard.popup_menu import new_popup_menu
from clawboard.history import prepare_phrase
from clawboard.scrollbar import ThinBar
from clawboard.popups import CopyToast, ContentPreview, ImagePreview
from clawboard.classify import preview


def pack_static_then_fill(container, fixed_widget, fill_widget,
                          fixed_side='right', fixed_kwargs=None, fill_side='left'):
    """坑①固化：Tk 的 pack 按调用顺序分配空间。

    带 expand 的控件必须在固定尺寸控件之后 pack，否则会把后者压成 1px
    （滚动条/按钮被压成 1px 都是这个坑）。统一走本 helper，新代码默认不踩坑。
    """
    fixed_kwargs = dict(fixed_kwargs) if fixed_kwargs else {'fill': 'y'}
    fixed_widget.pack(side=fixed_side, **fixed_kwargs)
    fill_widget.pack(side=fill_side, fill='both', expand=True)


def bind_recursive(widget, seq, fn):
    """坑②固化：Tk 事件不会从子控件冒泡到父控件。

    滚轮/双击必须逐个绑到每个子控件（含深层），否则鼠标停在子控件上时事件丢失。
    递归接管 widget 的所有子孙。
    """
    for c in widget.winfo_children():
        c.bind(seq, fn)
        bind_recursive(c, seq, fn)


def dark_top(win, title):
    win.configure(bg=T['bg'])
    win.overrideredirect(True)
    win.attributes('-topmost', True)
    bar = tk.Frame(win, bg=T['panel'], height=30)
    bar.pack(fill='x')
    bar.pack_propagate(False)
    tk.Label(bar, text=title, bg=T['panel'], fg=T['fg'], font=FONT_B).pack(side='left', padx=10)
    return bar


def center_on(win, parent, w, h):
    win.update_idletasks()
    px, py = parent.winfo_rootx(), parent.winfo_rooty()
    pw, ph = parent.winfo_width(), parent.winfo_height()
    area = (0, 0, parent.winfo_screenwidth(), parent.winfo_screenheight())
    try:
        import ctypes
        from clawboard.windows_api import u32, MONITORINFO, MONITOR_DEFAULTTONEAREST
        from clawboard.windows_geometry import top_hwnd
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        monitor = u32.MonitorFromWindow(top_hwnd(parent), MONITOR_DEFAULTTONEAREST)
        if u32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            r = info.rcWork
            area = r.left, r.top, r.right, r.bottom
    except (ImportError, AttributeError, OSError):
        pass
    left, top, right, bottom = area
    margin = min(scaled(8), max(0, (right - left - 1) // 2), max(0, (bottom - top - 1) // 2))
    w, h = min(w, max(1, right - left - 2 * margin)), min(h, max(1, bottom - top - 2 * margin))
    x = max(left + margin, min(px + (pw - w) // 2, right - w - margin))
    y = max(top + margin, min(py + (ph - h) // 2, bottom - h - margin))
    win.geometry('%dx%d%+d%+d' % (w, h, x, y))


def safe_release(win):
    """关闭弹窗时释放（可能根本没 grab 过，不能让它抛异常打断流程）"""
    try:
        win.grab_release()
    except Exception:
        pass


class Dialog:
    """非模态输入对话框：on_ok 回调，绝不阻塞主循环"""

    def __init__(self, parent, title, fields, on_ok=None, ok_text='确定'):
        self.result = None
        self.on_ok = on_ok
        self.parent = parent
        self._closed, self._focus_job = False, None
        self.win = tk.Toplevel(parent)
        self.win.transient(parent)
        self.bar = dark_top(self.win, title)
        self.win.attributes('-topmost', True)
        # Actions own their space before editable content can expand.
        self.actions = tk.Frame(self.win, bg=T['bg'])
        self.actions.pack(fill='x', padx=12, pady=(6, 0))
        self.ok_button = self._mk_btn(self.actions, ok_text, T['acc'], self._ok)
        self.ok_button.pack(side='right', padx=(6, 0))
        self.cancel_button = self._mk_btn(self.actions, '取消', T['card_h'], self._cancel)
        self.cancel_button.pack(side='right')
        self.body = ScrollFrame(self.win)
        self.body.canvas.configure(width=1, height=1)
        self.body.pack(fill='both', expand=True, padx=12, pady=10)
        body = self.body.inner
        self.vars = {}
        for label, default, multi in fields:
            if label:
                tk.Label(body, text=label, bg=T['bg'], fg=T['fg2'], font=FONT_SM,
                         anchor='w').pack(fill='x')
            if multi:
                w = tk.Text(body, width=1, height=5, bg=T['card'], fg=T['fg'],
                            insertbackground=T['fg'], relief='flat', font=FONT,
                            wrap='word', bd=0, highlightthickness=1,
                            highlightbackground=T['line'], highlightcolor=T['acc'])
                w.insert('1.0', default or '')
                w.pack(fill='x', pady=(2, 8))
                self.vars[label] = (None, w)
            else:
                v = tk.StringVar(value=default or '')
                e = tk.Entry(body, textvariable=v, bg=T['card'], fg=T['fg'],
                             insertbackground=T['fg'], relief='flat', font=FONT, bd=0,
                             highlightthickness=1, highlightbackground=T['line'],
                             highlightcolor=T['acc'])
                e.pack(fill='x', ipady=4, pady=(2, 8))
                self.vars[label] = (v, None)
        self.body.bind_wheel_tree()
        for _, widget in self.vars.values():
            if widget is not None:
                widget.unbind('<MouseWheel>')
        self.win.bind('<Destroy>', lambda e: self._dispose() if e.widget is self.win else None, add='+')
        self._focus_job = self.win.after(60, self._focus_later)
        self.win.bind('<Return>', lambda e: self._ok())
        self.win.bind('<Escape>', lambda e: self._cancel())
        self.win.protocol('WM_DELETE_WINDOW', self._cancel)

    def _mk_btn(self, master, text, color, cmd):
        b = tk.Button(master, text=text, command=cmd, bg=color, fg=T.get('on_acc', '#fff') if color == T['acc'] else T.get('on_danger', '#fff') if color == T['danger'] else T['fg'], font=FONT_B,
                      padx=14, pady=5, cursor='hand2', relief='flat', bd=0, takefocus=True)
        b.bind('<Return>', lambda e: (cmd(), 'break')[1])
        b.bind('<Enter>', lambda e: b.configure(bg=T['acc2'] if color == T['acc'] else T['line']))
        b.bind('<Leave>', lambda e: b.configure(bg=color))
        return b

    def _ok(self):
        if self._closed:
            return
        out = [w.get('1.0', 'end-1c') if w is not None else v.get()
               for v, w in self.vars.values()]
        validate = getattr(self, 'validate', None)
        if validate is not None and not validate(out):
            return
        self.result = out
        self._dispose()
        safe_release(self.win)
        self.win.destroy()
        if self.on_ok:
            self.on_ok(out)

    def _cancel(self):
        if self._closed:
            return
        self.result = None
        self._dispose()
        safe_release(self.win)
        self.win.destroy()

    def show(self, w=380, h=None):
        if h is None:
            self.win.update_idletasks()
            h = self.win.winfo_reqheight()
        center_on(self.win, self.parent, max(w, self.actions.winfo_reqwidth() + 24),
                  max(h, self.bar.winfo_reqheight() + self.actions.winfo_reqheight() + scaled(80)))
        self.win.update_idletasks()
        self.win.minsize(min(self.win.winfo_width(), max(scaled(240), self.actions.winfo_reqwidth() + 24)),
                         min(self.win.winfo_height(), self.bar.winfo_reqheight() + self.actions.winfo_reqheight() + scaled(80)))
        return self.result

    def _focus_later(self):
        self._focus_job = None
        if not self._closed:
            self.win.lift()
            self.win.focus_force()

    def _dispose(self):
        self._closed = True
        job, self._focus_job = self._focus_job, None
        if job:
            try:
                self.win.after_cancel(job)
            except tk.TclError:
                pass


class SplitDialog:
    MODES = ['自动（换行/逗号/分号/顿号/空格）', '按换行', '按逗号', '按空格', '按分号', '自定义分隔符']

    def __init__(self, app, text):
        self.app = app
        self._closed, self._focus_job, self._action_columns = False, None, None
        self.win = tk.Toplevel(app.root)
        self.win.transient(app.root)
        self.bar = dark_top(self.win, '拆词')
        self.bar.configure(height=scaled(30))
        self.win.attributes('-topmost', True)
        self._focus_job = self.win.after(60, self._focus_later)
        # 先保留操作区，再分配可伸缩内容；长预览和高 DPI 都不能挤掉取消按钮。
        self.footer = tk.Frame(self.win, bg=T['bg'])
        self.footer.pack(fill='x', padx=scaled(12), pady=scaled(8))
        self.action_buttons = [self.mk(self.footer, '拆成常用语', T['acc'], self.ok),
                               self.mk(self.footer, '预览', T['card_h'], self.do_preview),
                               self.mk(self.footer, '取消', T['card_h'], self.cancel)]
        self._layout_actions(1)
        body = tk.Frame(self.win, bg=T['bg'])
        body.pack(fill='both', expand=True, padx=scaled(12), pady=scaled(8))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=3)
        body.rowconfigure(4, weight=1)
        tk.Label(body, text='源文本', bg=T['bg'], fg=T['fg2'], font=FONT_SM,
                 anchor='w').grid(row=0, column=0, sticky='ew')
        source = tk.Frame(body, bg=T['bg'])
        source.grid(row=1, column=0, sticky='nsew', pady=(scaled(2), scaled(8)))
        self.txt = tk.Text(source, width=1, height=5, bg=T['card'], fg=T['fg'], insertbackground=T['fg'],
                           relief='flat', font=FONT, wrap='word', bd=0,
                           highlightthickness=1, highlightbackground=T['line'],
                           highlightcolor=T['acc'])
        self.txt.insert('1.0', text)
        source_scroll = tk.Scrollbar(source, command=self.txt.yview)
        self.txt.configure(yscrollcommand=source_scroll.set)
        pack_static_then_fill(source, source_scroll, self.txt)
        row = tk.Frame(body, bg=T['bg'])
        row.grid(row=2, column=0, sticky='ew', pady=(0, scaled(6)))
        tk.Label(row, text='分隔方式', bg=T['bg'], fg=T['fg2'], font=FONT_SM).pack(side='left')
        self.mode = tk.StringVar(value=self.MODES[0])
        mb = tk.Label(row, text='▾ 选择', bg=T['card'], fg=T['fg'], font=FONT_SM,
                      padx=8, pady=3, cursor='hand2')
        mb.pack(side='right')
        mb.bind('<Button-1>', lambda e: self.mode_menu(mb))
        self.custom = tk.Entry(body, bg=T['card'], fg=T['fg'], insertbackground=T['fg'],
                               relief='flat', font=FONT, bd=0, highlightthickness=1,
                               highlightbackground=T['line'], highlightcolor=T['acc'])
        self.custom.insert(0, '|')
        self.custom.grid(row=3, column=0, sticky='ew', pady=(0, scaled(6)))
        preview_box = tk.Frame(body, bg=T['bg'])
        preview_box.grid(row=4, column=0, sticky='nsew')
        self.prev = tk.Text(preview_box, width=1, height=3, bg=T['bg'], fg=T['acc'],
                            font=FONT_SM, wrap='word', relief='flat', bd=0, state='disabled')
        preview_scroll = tk.Scrollbar(preview_box, command=self.prev.yview)
        self.prev.configure(yscrollcommand=preview_scroll.set)
        pack_static_then_fill(preview_box, preview_scroll, self.prev)
        self.win.bind('<Escape>', lambda e: self.cancel())
        self.win.protocol('WM_DELETE_WINDOW', self.cancel)
        self.win.bind('<Configure>', lambda e: self._layout_actions(e.width - scaled(24)) if e.widget is self.win else None, add='+')
        self.win.bind('<Destroy>', lambda e: self._dispose() if e.widget is self.win else None, add='+')
        self.do_preview()
        self._fit_window()

    def _fit_window(self):
        self.win.update_idletasks()
        parent = self.app.root
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        area = (px, py, px + parent.winfo_screenwidth(), py + parent.winfo_screenheight())
        try:
            import ctypes
            from clawboard.windows_api import u32, MONITORINFO, MONITOR_DEFAULTTONEAREST
            from clawboard.windows_geometry import top_hwnd
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(info)
            monitor = u32.MonitorFromWindow(top_hwnd(parent), MONITOR_DEFAULTTONEAREST)
            if u32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                r = info.rcWork
                area = (r.left, r.top, r.right, r.bottom)
        except (ImportError, AttributeError, OSError):
            pass
        left, top, right, bottom = area
        margin = min(scaled(8), max(0, (right - left - 1) // 2), max(0, (bottom - top - 1) // 2))
        aw, ah = max(1, right - left - 2 * margin), max(1, bottom - top - 2 * margin)
        width = min(aw, max(scaled(380), self.footer.winfo_reqwidth() + scaled(24)))
        height = min(ah, max(scaled(360), self.win.winfo_reqheight()))
        x = max(left + margin, min(px + (pw - width) // 2, right - width - margin))
        y = max(top + margin, min(py + (ph - height) // 2, bottom - height - margin))
        # 负坐标属于合法副屏；不能像旧 center_on 一样直接截到主屏的 0。
        self.win.geometry('%dx%d%+d%+d' % (width, height, x, y))
        self.win.minsize(min(width, scaled(300)),
                         min(height, self.bar.winfo_reqheight() + self.footer.winfo_reqheight() + scaled(160)))

    def mk(self, master, text, color, cmd):
        b = tk.Button(master, text=text, command=cmd, bg=color, fg=T.get('on_acc', '#fff') if color == T['acc'] else T.get('on_danger', '#fff') if color == T['danger'] else T['fg'], font=FONT_B,
                      padx=12, pady=5, cursor='hand2', relief='flat', bd=0, takefocus=True)
        b.bind('<Return>', lambda e: (cmd(), 'break')[1])
        return b

    def _layout_actions(self, width):
        widths = sorted((b.winfo_reqwidth() + 4 for b in self.action_buttons), reverse=True)
        columns = 3 if width >= sum(widths) else 2 if width >= sum(widths[:2]) else 1
        if columns == self._action_columns or self._closed:
            return
        self._action_columns = columns
        for index in range(3):
            self.footer.columnconfigure(index, weight=int(index < columns))
        for index, button in enumerate(self.action_buttons):
            button.grid(row=index // columns, column=index % columns, sticky='ew', padx=2, pady=2)

    _focus_later, _dispose = Dialog._focus_later, Dialog._dispose

    def mode_menu(self, anchor):
        m = new_popup_menu(self.win)
        for x in self.MODES:
            m.add_command(label=x, command=lambda x=x: (self.mode.set(x), self.do_preview()))
        m.tk_popup(anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height())

    def do_split(self):
        raw = self.txt.get('1.0', 'end-1c')
        m = self.mode.get()
        table = {self.MODES[0]: r'[\r\n,;；，、\s]+', self.MODES[1]: r'[\r\n]+',
                 self.MODES[2]: r'[,，]+', self.MODES[3]: r'[ \t]+', self.MODES[4]: r'[;；]+'}
        if m in table:
            parts = re.split(table[m], raw)
        else:
            sep = self.custom.get()
            parts = raw.split(sep) if sep else [raw]
        return [p.strip() for p in parts if p.strip()]

    def do_preview(self):
        parts = self.do_split()
        self._set_preview('预览：共 %d 条 → %s' %
                          (len(parts), ' | '.join(parts[:6]) + (' …' if len(parts) > 6 else '')))

    def _set_preview(self, text, color=None):
        self.prev.configure(state='normal', fg=color or T['acc'])
        self.prev.delete('1.0', 'end')
        self.prev.insert('1.0', text)
        self.prev.configure(state='disabled')

    def ok(self):
        if self._closed:
            return
        parts = self.do_split()
        if not parts:
            self._set_preview('没拆出任何内容', T['danger'])
            return
        g = self.app.cur_group()
        records = [prepare_phrase(preview(part, 12), part) for part in reversed(parts)]
        g['items'][0:0] = records
        self.app.save(True)
        self.app.tab = 'phrase'
        self.app.render()
        self.app.tip('已拆出 %d 条常用语' % len(parts))
        self._dispose()
        safe_release(self.win)
        self.win.destroy()

    def cancel(self):
        if self._closed:
            return
        self._dispose()
        safe_release(self.win)
        self.win.destroy()


class Tip:
    """悬停提示：延迟 450ms 弹出，移开立即销毁"""

    def __init__(self, root):
        self.root = root
        self.win = None
        self.job = None

    def show(self, text, x, y):
        self.hide()
        self.job = self.root.after(450, lambda: self._pop(text, x, y))

    def _pop(self, text, x, y):
        self.hide()
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes('-topmost', True)
        tk.Label(w, text=text, bg=T['panel'], fg=T['fg'], font=FONT_SM,
                 justify='left', padx=8, pady=5, bd=1, relief='solid').pack()
        w.geometry('+%d+%d' % (x + 18, y + 18))
        self.win = w

    def hide(self):
        if self.job:
            try:
                self.root.after_cancel(self.job)
            except Exception:
                pass
            self.job = None
        if self.win:
            try:
                self.win.destroy()
            except Exception:
                pass
            self.win = None


class ScrollFrame(tk.Frame):
    """可滚动容器：内容放 .inner。滚轮 + 右侧细滚动条，内层宽度自动跟随。"""

    def __init__(self, master, bg=None):
        bg = bg or T['bg']
        tk.Frame.__init__(self, master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0,
                                yscrollincrement=24)
        self.sb = ThinBar(self, lambda f: self.canvas.yview_moveto(f),
                          width=8, on_wheel=self._wheel)
        pack_static_then_fill(self, self.sb, self.canvas)   # 先占位，再让 canvas 吃掉剩余宽度
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._wid = self.canvas.create_window((0, 0), window=self.inner, anchor='nw')
        self._acc = 0.0
        self.inner.bind('<Configure>', self._on_inner)
        self.canvas.bind('<Configure>', self._on_canvas)
        self.canvas.bind('<MouseWheel>', self._wheel)

    def _on_inner(self, _=None):
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox('all') or (0, 0, 0, 0))
        except tk.TclError:
            pass

    def _on_canvas(self, e):
        try:
            self.canvas.itemconfigure(self._wid, width=e.width)
        except tk.TclError:
            pass

    def bind_wheel_tree(self, w=None):
        """内容建好后调用一次：给所有子控件补上滚轮绑定（含后加的）"""
        w = w or self.inner
        bind_recursive(w, '<MouseWheel>', self._wheel)

    def _wheel(self, e):
        d = getattr(e, 'delta', 0)
        if not d:
            return 'break'
        self._acc += d / 120.0
        steps = int(self._acc)
        if not steps:
            return 'break'
        self._acc -= steps
        self.canvas.yview_scroll(-steps * WHEEL_LINES, 'units')
        return 'break'
