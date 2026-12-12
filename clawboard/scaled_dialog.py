"""Geometry, local pixel fonts and scroll layout for per-monitor Tk dialogs."""
import ctypes
import math
import os
import tkinter as tk
import tkinter.font as tkfont

from clawboard import config


class ScaledDialogMixin:
    _initial_size = (560, 640)
    _minimum_size = (320, 300)
    _center_initial = False
    _scale_event = '<<ClawBoardUIScaleChanged>>'

    def _window_scale(self, window=None):
        try:
            from clawboard.windows_system import dpi_scale
            return dpi_scale(window or self.win) * config.UI_SCALE
        except (ImportError, OSError, AttributeError, tk.TclError):
            return config.DPI_SCALE * config.UI_SCALE

    def _px(self, logical):
        return max(1, round(logical * self._scale))

    def _area(self, initial=False):
        target = self.app.root if initial else self.win
        try:
            from clawboard.windows_api import MONITORINFO, MONITOR_DEFAULTTONEAREST, u32
            from clawboard.windows_geometry import top_hwnd
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(info)
            monitor = u32.MonitorFromWindow(top_hwnd(target), MONITOR_DEFAULTTONEAREST)
            if monitor and u32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                r = info.rcWork
                return r.left, r.top, r.right, r.bottom
        except (ImportError, AttributeError, OSError, tk.TclError):
            pass
        return 0, 0, target.winfo_screenwidth(), target.winfo_screenheight()

    def _requested_size(self):
        w, h = self._initial_size
        return self._px(w), self._px(h)

    def _minimum_pixels(self):
        w, h = self._minimum_size
        return self._px(w), self._px(h)

    def _bounds(self):
        return (self.win.winfo_x(), self.win.winfo_y(),
                self.win.winfo_width(), self.win.winfo_height())

    def _fit(self, initial=False, ratio=1, *, center_on_previous=None):
        win = self.win
        win.update_idletasks()
        left, top, right, bottom = self._area(initial)
        margin = self._px(8)
        edge = max(0, win.winfo_rootx() - win.winfo_x())
        extra_w = edge * 2
        extra_h = max(0, win.winfo_rooty() - win.winfo_y()) + edge
        available_w = max(1, right - left - 2 * margin - extra_w)
        available_h = max(1, bottom - top - 2 * margin - extra_h)
        min_w, min_h = self._minimum_pixels()
        min_w, min_h = min(min_w, available_w), min(min_h, available_h)
        if initial:
            parent = self.app.root
            requested_w, requested_h = self._requested_size()
            x, y = parent.winfo_rootx(), parent.winfo_rooty()
        else:
            x, y, old_w, old_h = center_on_previous or self._bounds()
            requested_w, requested_h = round(old_w * ratio), round(old_h * ratio)
        width = min(available_w, max(min_w, requested_w))
        height = min(available_h, max(min_h, requested_h))
        if initial:
            if self._center_initial:
                x += (parent.winfo_width() - width) // 2
                y += (parent.winfo_height() - height) // 2
            else:
                x, y = x + self._px(18), y + self._px(18)
        elif center_on_previous is not None:
            x, y = x + (old_w - width) // 2, y + (old_h - height) // 2
        x = max(left + margin, min(x, right - width - extra_w - margin))
        y = max(top + margin, min(y, bottom - height - extra_h - margin))
        win.minsize(1, 1)
        # "+-N" is an absolute negative coordinate. "-N" is an offset from
        # the opposite screen edge, which would move a left-hand dialog.
        win.geometry('%dx%d+%d+%d' % (width, height, x, y))
        win.minsize(min_w, min_h)

    def _watch_scale(self):
        self._scale_binding = self.app.root.bind(
            self._scale_event, lambda _: self._schedule_scale(), add='+')

    def _unwatch_scale(self):
        binding = getattr(self, '_scale_binding', None)
        self._scale_binding = None
        if binding:
            try:
                self.app.root.unbind(self._scale_event, binding)
            except tk.TclError:
                pass

    def _sync_scale(self):
        if self._closed:
            return False
        if os.name == 'nt':
            from clawboard.windows_api import u32
            if u32.GetAsyncKeyState(1) & 0x8000:
                self._schedule_scale()
                return False
        scale = self._window_scale()
        if abs(scale - self._scale) < .001:
            return False
        self._apply_scale(scale)
        return True


class ScrolledDialogMixin(ScaledDialogMixin):
    _focus_margin = 6

    def _font(self, template):
        key = tuple(template)
        if key not in self._fonts:
            # Local pixel fonts allow each dialog to follow its own monitor.
            font = tkfont.Font(self.win, font=key)
            font.configure(size=-self._px(abs(key[1]) * 96 / 72))
            self._fonts[key] = font
        return self._fonts[key]

    def _remember_metrics(self, parent):
        metrics = []
        for widget in parent.winfo_children():
            keys = widget.keys()
            options = ('padx', 'pady', 'borderwidth', 'highlightthickness',
                       'insertwidth', 'selectborderwidth', 'yscrollincrement')
            if isinstance(widget, (tk.Canvas, tk.Frame, tk.Scrollbar)):
                options += ('width', 'height')
            pixels = {key: float(widget.cget(key)) / self._scale for key in options if key in keys}
            manager = widget.winfo_manager()
            spacing = {}
            if manager in ('pack', 'grid'):
                info = getattr(widget, manager + '_info')()
                for key in ('padx', 'pady', 'ipadx', 'ipady'):
                    if key in info:
                        value = info[key]
                        parts = value if isinstance(value, (tuple, list)) else self.win.tk.splitlist(str(value))
                        spacing[key] = tuple(float(part) / self._scale for part in parts)
            metrics.append((widget, pixels, manager, spacing))
            metrics.extend(self._remember_metrics(widget))
        return metrics

    def _scroll_frames(self):
        return (self.body,)

    def _apply_scale(self, scale):
        # Reuse the controls and their unrounded logical metrics. Rebuilding
        # would discard scroll positions and commit entries on FocusOut.
        ratio, self._scale = scale / self._scale, scale
        scroll = [(frame, frame.canvas.yview()[0]) for frame in self._scroll_frames()]
        for template, font in self._fonts.items():
            font.configure(size=-self._px(abs(template[1]) * 96 / 72))
        for widget, metrics, manager, spacing in self._metrics:
            pixels = {key: round(value * scale) for key, value in metrics.items()}
            if isinstance(widget, tk.Canvas) and hasattr(widget, 'w') and 'width' in pixels:
                widget.w = pixels['width']
            if pixels:
                widget.configure(**pixels)
            if spacing:
                getattr(widget, manager + '_configure')(**{
                    key: tuple(round(value * scale) for value in parts)
                    for key, parts in spacing.items()})
        self._fit(ratio=ratio)
        self.win.update_idletasks()
        for frame, fraction in scroll:
            frame._on_inner()
            frame.canvas.yview_moveto(fraction)

    def _bind_focus_reveal(self, parent, frame=None):
        if frame is None:
            frame = self.body
        for widget in parent.winfo_children():
            widget.bind('<FocusIn>', lambda event: self._reveal_focused(event, frame), add='+')
            self._bind_focus_reveal(widget, frame)

    def _reveal_focused(self, event, frame=None):
        canvas = (self.body if frame is None else frame).canvas
        canvas.update_idletasks()
        extent = canvas.bbox('all')
        if not extent:
            return
        top = canvas.canvasy(0)
        y = event.widget.winfo_rooty() - canvas.winfo_rooty() + top
        bottom = y + event.widget.winfo_height()
        height = canvas.winfo_height()
        if y < top or bottom > top + height:
            margin = self._px(self._focus_margin)
            step = max(1, int(canvas.cget('yscrollincrement')))
            # Round toward visibility so small scrolls do not round away.
            units = math.floor((y - margin) / step) if y < top else math.ceil((bottom - height + margin) / step)
            canvas.yview_moveto(max(0, units * step) / max(1, extent[3]))
