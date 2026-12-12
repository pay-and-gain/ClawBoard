"""Popup geometry and timer cleanup using fake Tk controls."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from clawboard import popups, widgets
from test_ui_ports import Scheduler


class Window(Scheduler):
    def __init__(self, parent):
        super().__init__()
        self.geometry = Mock()
        self.overrideredirect = Mock()
        self.attributes = Mock()
        self.configure = Mock()
        self.bind = Mock()
        self.destroy = Mock()


class PopupTests(unittest.TestCase):
    def setUp(self):
        self.app = SimpleNamespace(root=SimpleNamespace(),
                                   preview_corner=Mock(return_value=(-500, 200)))
        self.patches = patch.multiple(popups.tk, Toplevel=Window, Frame=Mock(), Label=Mock(),
                                      Text=Mock(),
                                      PhotoImage=Mock(return_value=Mock(width=lambda: 100, height=lambda: 80)))
        self.addCleanup(self.patches.stop)
        self.patches.start()
        self.bar = patch.object(popups, 'ThinBar', Mock())
        self.addCleanup(self.bar.stop)
        self.bar.start()
        scale = patch.object(popups, 'scaled', lambda px: 2 * px)
        self.addCleanup(scale.stop)
        scale.start()

    def test_legacy_exports_are_the_same_classes_and_sizes_reach_corner_calculation(self):
        for cls, args, expected in (
                (widgets.CopyToast, (1, 5, 'hello'), (600, 168)),
                (widgets.ContentPreview, ('hello',), (920, 680)),
                (widgets.ImagePreview, ('synthetic.png',), (280, 200))):
            with self.subTest(cls=cls):
                self.assertIs(cls, getattr(popups, cls.__name__))
                popup = cls(self.app, *args)
                self.app.preview_corner.assert_called_with(*expected)
                popup.win.geometry.assert_called_once_with('%dx%d+-500+200' % expected)
                popup.close()

    def test_new_toast_closes_old_one_and_cancels_late_fade(self):
        first = popups.CopyToast(self.app, 1, 5, 'first')
        old_callback = first.win.pending[first._fade_job][1]
        second = popups.CopyToast(self.app, 1, 6, 'second')
        first.win.destroy.assert_called_once()
        self.assertEqual(first.win.pending, {})
        old_callback()
        self.assertIs(self.app.root._clawboard_copy_toast, second)
        self.assertEqual(first.win.pending, {})
        second.close()
        self.assertIsNone(self.app.root._clawboard_copy_toast)

    def test_preview_close_cancels_both_animation_and_chunk_insert(self):
        view = popups.ContentPreview(self.app, 'x' * 18000)
        self.assertEqual(len(view.win.pending), 2)
        view.close()
        self.assertEqual(view.win.pending, {})
        self.assertEqual(view._preview_text, '')


if __name__ == '__main__':
    unittest.main(verbosity=2)
