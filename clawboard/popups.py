"""Non-activating corner popups for copy notifications and previews."""
import tkinter as tk

from clawboard.config import FONT, FONT_B, FONT_SM, FONT_MONO, scaled
from clawboard.scrollbar import ThinBar
from clawboard.theme import T


class _CornerPopup:
    GAP = 12

    def __init__(self, app, title, meta):
        self.app = app
        self.W, self.H = scaled(self.W), scaled(self.H)
        self._closed = False
        self._fade_job = None
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes('-topmost', True)
        self.win.attributes('-alpha', 0.0)
        self.win.configure(bg=T['line'])
        self.win.bind('<Destroy>', self._destroyed, add='+')
        self._box = box = tk.Frame(self.win, bg=T['panel'])
        box.pack(fill='both', expand=True, padx=1, pady=1)
        head = tk.Frame(box, bg=T['panel'])
        head.pack(fill='x', padx=scaled(10), pady=(scaled(8), scaled(4)))
        tk.Label(head, text=title, bg=T['panel'], fg=T['acc'], font=FONT_B).pack(side='left')
        if meta:
            tk.Label(head, text=meta, bg=T['panel'], fg=T['fg2'], font=FONT_SM).pack(side='right')

    def _pos(self):
        try:
            return self.app.preview_corner(self.W, self.H)
        except AttributeError:
            return self.GAP, self.GAP

    def _show(self):
        x, y = self._pos()
        self.win.geometry('%dx%d+%d+%d' % (self.W, self.H, x, y))
        self._fade_in(0.0)

    def _set_alpha(self, alpha):
        self._fade_job = None
        if self._closed:
            return False
        try:
            self.win.attributes('-alpha', alpha)
            return True
        except tk.TclError:
            self.close()
            return False

    def _fade_in(self, alpha):
        alpha = min(0.96, alpha + 0.2)
        if self._set_alpha(alpha) and alpha < 0.96:
            self._fade_job = self.win.after(14, lambda: self._fade_in(alpha))

    def _cancel_job(self, attribute):
        job = getattr(self, attribute)
        setattr(self, attribute, None)
        if job:
            try:
                self.win.after_cancel(job)
            except tk.TclError:
                pass

    def _dispose(self):
        self._closed = True
        self._cancel_job('_fade_job')

    def _destroyed(self, event):
        if event.widget is self.win:
            self._dispose()

    def close(self):
        if not self._closed:
            self._dispose()
            try:
                self.win.destroy()
            except tk.TclError:
                pass


class CopyToast(_CornerPopup):
    """Copy feedback that replaces the previous toast for this panel."""
    W, H = 300, 84

    def __init__(self, app, lines, chars, text, ms=1800):
        previous = getattr(app.root, '_clawboard_copy_toast', None)
        if previous is not None:
            previous.close()
        self.ms = ms
        super().__init__(app, '已复制', '%d 行 · %d 字符' % (lines, chars))
        app.root._clawboard_copy_toast = self
        tk.Label(self._box, text=text, bg=T['panel'], fg=T['fg'], font=FONT_SM,
                 anchor='w', justify='left').pack(fill='x', padx=scaled(10), pady=(0, scaled(8)))
        self._show()

    def _fade_in(self, alpha):
        alpha = min(0.96, alpha + 0.16)
        if not self._set_alpha(alpha):
            return
        if alpha < 0.96:
            self._fade_job = self.win.after(16, lambda: self._fade_in(alpha))
        else:
            self._fade_job = self.win.after(self.ms, lambda: self._fade_out(alpha))

    def _fade_out(self, alpha):
        alpha = max(0.0, alpha - 0.16)
        if not self._set_alpha(alpha):
            return
        if alpha > 0:
            self._fade_job = self.win.after(16, lambda: self._fade_out(alpha))
        else:
            self.close()

    def _dispose(self):
        super()._dispose()
        root = self.app.root
        if getattr(root, '_clawboard_copy_toast', None) is self:
            root._clawboard_copy_toast = None

    _close = _CornerPopup.close


class ContentPreview(_CornerPopup):
    """Read-only preview that inserts long text in bounded chunks."""
    W, H = 460, 340

    def __init__(self, app, text, kind='text', meta=''):
        self._insert_job = None
        self._preview_text = text or ''
        self._preview_offset = 0
        super().__init__(app, '完整内容', meta)
        wrap = tk.Frame(self._box, bg=T['panel'])
        wrap.pack(fill='both', expand=True, padx=scaled(8), pady=(0, scaled(8)))
        mono = kind in ('code', 'json')
        self.txt = tk.Text(wrap, bg=T['card'], fg=T['fg'], bd=0, relief='flat',
                           wrap='none' if mono else 'word', font=FONT_MONO if mono else FONT,
                           insertbackground=T['fg'], highlightthickness=0)
        bar = ThinBar(wrap, self.txt.yview_moveto, width=scaled(8), on_wheel=self._wheel)
        # The fixed-width scrollbar gets its space before the text expands.
        bar.pack(side='right', fill='y', padx=(scaled(4), 0))
        self.txt.configure(yscrollcommand=bar.set)
        self.txt.pack(side='left', fill='both', expand=True)
        self.txt.bind('<MouseWheel>', self._wheel)
        self._append_text_chunk()
        self._show()

    def _append_text_chunk(self):
        self._insert_job = None
        if self._closed:
            return
        try:
            self.txt.configure(state='normal')
            chunk = self._preview_text[self._preview_offset:self._preview_offset + 16384]
            self.txt.insert('end', chunk)
            self._preview_offset += len(chunk)
            self.txt.configure(state='disabled')
            if self._preview_offset < len(self._preview_text):
                self._insert_job = self.win.after(8, self._append_text_chunk)
            else:
                self._preview_text = ''
        except tk.TclError:
            self._preview_text = ''

    def _wheel(self, event):
        try:
            self.txt.yview_scroll(-3 if event.delta > 0 else 3, 'units')
        except tk.TclError:
            pass
        return 'break'

    def _dispose(self):
        super()._dispose()
        self._cancel_job('_insert_job')
        self._preview_text = ''


class ImagePreview(_CornerPopup):
    """Scale the image within the preview's screen-space dimensions."""
    W, H = 460, 340

    def __init__(self, app, image_path=None, meta='', *, data=None):
        super().__init__(app, '图片', meta)
        try:
            options = {'data': data} if data is not None else {'file': image_path}
            self.img = tk.PhotoImage(master=self.win, **options)
            pad_w, pad_h = scaled(20), scaled(44)
            while self.img.width() > self.W - pad_w or self.img.height() > self.H - pad_h:
                self.img = self.img.subsample(2, 2)
            self.W = max(scaled(140), self.img.width() + pad_w)
            self.H = max(scaled(100), self.img.height() + pad_h)
            tk.Label(self._box, image=self.img, bg=T['card']).pack(
                fill='both', expand=True, padx=scaled(8), pady=(0, scaled(8)))
            self._show()
        except tk.TclError:
            self.close()
            raise
