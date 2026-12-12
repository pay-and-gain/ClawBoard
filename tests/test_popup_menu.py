"""Check popup ownership with a Tk-compatible stub and no live app."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from clawboard.popup_menu import new_popup_menu


class PopupMenuTests(unittest.TestCase):
    def test_repeated_popups_destroy_old_widgets_before_creating_new_ones(self):
        panel = SimpleNamespace(children=[])
        dialog = SimpleNamespace(children=[])
        menu_test = self

        class Menu:
            def __init__(self, host, **options):
                menu_test.assertEqual(host.children, [])
                self.host = host
                self.options = options
                host.children.append(self)

            def destroy(self):
                self.host.children.remove(self)

        with patch('clawboard.popup_menu.tk.Menu', Menu):
            dialog_menu = new_popup_menu(dialog)
            for _ in range(100):
                latest = new_popup_menu(panel, font=('TkDefaultFont', 10), flat=False)
                self.assertEqual(panel.children, [latest])
                self.assertEqual(dialog.children, [dialog_menu])

        self.assertEqual(latest.options['font'], ('TkDefaultFont', 10))
        self.assertEqual(latest.options['tearoff'], 0)
        self.assertNotIn('relief', latest.options)

    def test_stale_menu_reference_does_not_prevent_new_popup(self):
        from tkinter import TclError

        host = SimpleNamespace()
        with patch('clawboard.popup_menu.tk.Menu') as menu:
            previous = new_popup_menu(host)
            previous.destroy.side_effect = TclError('already destroyed')
            replacement = object()
            menu.return_value = replacement
            self.assertIs(new_popup_menu(host), replacement)
        previous.destroy.assert_called_once_with()
        self.assertIs(host._clawboard_popup, replacement)


if __name__ == '__main__':
    unittest.main(verbosity=2)
