"""Exercise export snapshot selection without a Tk window or worker I/O."""
from copy import deepcopy
from itertools import chain
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from test_ui_ports import adapter_class


class ExportDialogTests(unittest.TestCase):
    def test_clicking_format_description_selects_format(self):
        labels = {}

        def make_label(parent, *, text, **options):
            widget = Mock()
            labels[text] = widget
            return widget

        fmt = Mock(get=lambda: 'txt')
        dialog_type = adapter_class('clawboard/export_dialog.py', 'ExportDialog', {
            'tk': SimpleNamespace(Toplevel=Mock(), Frame=Mock(), Label=make_label,
                                  Button=Mock(), StringVar=lambda **kw: fmt),
            'T': dict(bg='white', fg='black', fg2='gray', acc='blue', card_h='gray'),
            'FONT': (), 'FONT_SM': (), 'FONT_B': (), 'scaled': int, 'Event': Event,
            'dark_top': Mock(), 'ScrollFrame': Mock()})
        dialog_type._fit_window = Mock()
        dialog_type.paint = Mock()
        dialog = dialog_type(SimpleNamespace(root=Mock(),
            vlist=SimpleNamespace(items=[{'id': 'synthetic'}], multi=[])))
        description = next(w for text, w in labels.items() if text.startswith('CSV（'))
        button_event, callback = description.bind.call_args.args
        self.assertEqual(button_event, '<Button-1>')
        callback(None)
        dialog.fmt.set.assert_called_once_with('csv')
        self.assertEqual(dialog.paint.call_count, 2)

    def test_export_builds_a_single_index_and_copies_raw_records_in_view_order(self):
        class TrackedItems(list):
            iterations = 0

            def __iter__(self):
                self.iterations += 1
                return super().__iter__()

        clip = TrackedItems([{'id': 'same', 'text': 'raw history', 'meta': [1]}])
        phrases = TrackedItems([{'id': 'same', 'text': 'duplicate phrase'},
                                {'id': 'phrase', 'text': 'raw phrase'}])
        with tempfile.TemporaryDirectory(prefix='cb-export-port-') as temp:
            task = Mock()
            path = Path(temp) / 'export.json'
            write_items = Mock()
            dialog_type = adapter_class('clawboard/export_dialog.py', 'ExportDialog', {
                'runtime': SimpleNamespace(NO_SAVE=False), 'BASE_DIR': temp,
                'deepcopy': deepcopy, 'chain': chain, 'new_export_path': lambda *_: path,
                'write_items': write_items})
            dialog = dialog_type.__new__(dialog_type)
            dialog.app = SimpleNamespace(data={'clip': clip, 'groups': [{'items': phrases}]},
                application=SimpleNamespace(tasks=SimpleNamespace(submit=task)))
            dialog.fmt = SimpleNamespace(get=lambda: 'json')
            dialog._alive = lambda: True
            dialog._export_pending = False
            dialog._export_key = 'export'
            dialog._export_cancel = Event()
            dialog._export_button = Mock()
            dialog.items = [{'id': 'phrase'}, {'id': 'deleted'}, {'id': 'same', 'text': 'masked'}]
            dialog.do_export()

            self.assertEqual((clip.iterations, phrases.iterations), (1, 1))
            task.assert_called_once()
            args = task.call_args.args
            self.assertEqual(args[:2], (write_items, path))
            self.assertEqual(args[3], 'json')
            clip[0]['meta'].append(2)
            self.assertEqual(args[2], [{'id': 'phrase', 'text': 'raw phrase'},
                                       {'id': 'same', 'text': 'raw history', 'meta': [1]}])
            write_items.assert_not_called()
            self.assertFalse(path.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
