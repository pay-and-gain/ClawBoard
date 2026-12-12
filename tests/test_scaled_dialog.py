"""Shared DPI and scroll behavior exercised with synthetic widget ports."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from clawboard import scaled_dialog as dpi


class Canvas:
    def __init__(self, **options):
        self.options = options.copy()
        self.w = options['width']
        self.changed = []
        self.yview_moveto = Mock()

    def cget(self, key):
        return self.options[key]

    def keys(self):
        return self.options.keys()

    def winfo_children(self):
        return []

    def winfo_manager(self):
        return 'grid'

    def grid_info(self):
        return {'padx': (3, 7), 'pady': 0}

    def grid_configure(self, **options):
        self.spacing = options

    def configure(self, **options):
        # Draw handlers can run at configure time and must see the new width.
        self.changed.append(self.w)
        self.options.update(options)

    def yview(self):
        return (.35, .65)


class ScaledDialogTests(unittest.TestCase):
    def test_scales_canvas_width_cache_and_round_trips_without_drift(self):
        dlg = dpi.ScrolledDialogMixin()
        canvas = Canvas(width=8, yscrollincrement=24)
        other = Canvas(width=1, yscrollincrement=24)
        pages = [SimpleNamespace(canvas=widget, _on_inner=Mock()) for widget in (canvas, other)]
        dlg._scroll_frames = lambda: pages
        dlg._scale = 1
        font = Mock()
        dlg._fonts = {('TkDefaultFont', 9): font}
        dlg._fit = Mock()
        dlg.win = SimpleNamespace(winfo_children=lambda: [canvas, other], update_idletasks=Mock(),
                                  tk=SimpleNamespace(splitlist=lambda s: tuple(s.split())))
        with patch.object(dpi.tk, 'Canvas', Canvas):
            dlg._metrics = dlg._remember_metrics(dlg.win)
            dlg._apply_scale(1.5)
            self.assertEqual((canvas.w, canvas.options['width'], canvas.changed[-1]), (12, 12, 12))
            self.assertEqual(canvas.options['yscrollincrement'], 36)
            self.assertEqual(canvas.spacing['padx'], (4, 10))
            font.configure.assert_called_with(size=-18)
            for page in pages:
                page._on_inner.assert_called_once()
                page.canvas.yview_moveto.assert_called_once_with(.35)
            dlg._apply_scale(1)
        self.assertEqual((canvas.w, canvas.options['width']), (8, 8))
        self.assertEqual(canvas.spacing['padx'], (3, 7))

    def test_fit_clamps_to_negative_work_area_with_window_borders(self):
        dlg = dpi.ScaledDialogMixin()
        dlg._scale = 2
        dlg._area = Mock(return_value=(-650, -80, 0, 420))
        dlg.app = SimpleNamespace(root=Mock(winfo_rootx=lambda: -25, winfo_rooty=lambda: 200))
        dlg.win = SimpleNamespace(update_idletasks=Mock(), winfo_x=lambda: -100,
            winfo_y=lambda: 100, winfo_rootx=lambda: -95, winfo_rooty=lambda: 125,
            geometry=Mock(), minsize=Mock())
        dlg._fit(initial=True)
        dlg._area.assert_called_once_with(True)
        dlg.win.geometry.assert_called_once_with('608x438+-634+-64')
        dlg.win.minsize.assert_called_with(608, 438)

    def test_focus_reveal_scrolls_only_the_target_page(self):
        dlg = dpi.ScrolledDialogMixin()
        dlg._scale = 1
        widget = Mock(winfo_rooty=lambda: 240, winfo_height=lambda: 30)
        canvas = Mock(winfo_rooty=lambda: 100, winfo_height=lambda: 100,
                      canvasy=lambda _: 0, bbox=lambda _: (0, 0, 200, 480),
                      cget=lambda _: '24')
        dlg.body = SimpleNamespace(canvas=Mock())
        dlg._reveal_focused(SimpleNamespace(widget=widget), SimpleNamespace(canvas=canvas))
        canvas.yview_moveto.assert_called_once_with(.2)
        dlg.body.canvas.yview_moveto.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
