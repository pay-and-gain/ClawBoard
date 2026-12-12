"""Exercise small interaction contracts through synthetic owner-thread ports."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from tkinter import TclError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import transform
from clawboard.classify import preview
from clawboard.history import HistoryService, prepare_phrase
from clawboard.models import default_data
from clawboard.search import match
from clawboard.theme import T, apply_theme
from clawboard.widgets import SplitDialog
from test_ui_ports import Scheduler, adapter_class


class PhraseTests(unittest.TestCase):
    def setUp(self):
        def dialog_factory(*args, **kwargs):
            self.dialog = SimpleNamespace(win=object(), show=Mock(), on_ok=kwargs['on_ok'])
            return self.dialog

        phrase = adapter_class('clawboard/app_interact.py', 'PhraseMixin', {
            'prepare_phrase': prepare_phrase, 'Dialog': dialog_factory,
            'messagebox': SimpleNamespace(showwarning=Mock()), 'clip_read': lambda: ''})
        self.app = app = phrase()
        app.data = default_data()
        app.cur_group = lambda: app.data['groups'][0]
        app.application = SimpleNamespace(history=HistoryService(app.data))
        app.root = object()
        app.save, app.render, app.tip = Mock(), Mock(), Mock()

    def assert_searchable_phrase(self, record):
        self.assertGreater(record['created_at'], 0)
        self.assertEqual(record['content_size'], len(record['text'].encode('utf-8')))
        self.assertEqual(record['content_type'], 'text')
        self.assertIn('kind_auto', record)
        self.assertIn('email', record['tags'])
        self.assertIn('邮箱', record['sens'])
        self.assertEqual(match('type:text tag:email size:>10 is:sens', [record])[0], [record])

    def test_added_phrase_is_searchable_without_reload(self):
        self.app.push_phrase('联系邮箱', 'demo@example.invalid', '  contact  ')
        record = self.app.cur_group()['items'][0]
        self.assert_searchable_phrase(record)
        self.assertEqual(record['trigger'], 'contact')
        self.assertEqual(match('lianxiyouxiang', [record])[0], [record])
        self.app.save.assert_called_once_with(True)

    def test_split_adds_normalized_records_in_original_insertion_order(self):
        window = SplitDialog.__new__(SplitDialog)
        window._closed = False
        window.app = self.app
        window.win = Mock()
        window._focus_job = None
        window.do_split = lambda: ['https://example.invalid', 'demo@example.invalid']
        window.ok()
        records = self.app.cur_group()['items']
        self.assertEqual([record['name'] for record in records],
                         [preview(text, 12) for text in reversed(window.do_split())])
        self.assert_searchable_phrase(records[0])
        self.assertEqual(match('type:url tag:url', records)[0], [records[1]])
        self.app.save.assert_called_once_with(True)
        window.win.destroy.assert_called_once()

    def test_conflicting_trigger_cannot_overwrite_another_group_or_save_edit(self):
        taken = {'id': 'other', 'text': 'other content', 'trigger': '  taken  '}
        self.app.data['groups'].append({'name': 'second', 'items': [taken]})
        self.app.push_phrase('rejected', 'new content', 'taken')
        self.assertEqual(self.app.cur_group()['items'], [])
        self.app.tip.assert_called_once()
        self.app.save.assert_not_called()

        self.app.push_phrase('existing', 'old content', 'mine')
        item = self.app.cur_group()['items'][0]
        self.app.save.reset_mock()
        self.app.edit_phrase(item['id'])
        self.assertFalse(self.dialog.validate(['this is still a draft', ' taken ']))
        self.dialog.on_ok(['this is still a draft', ' taken '])
        self.assertEqual((item['text'], item['trigger']), ('old content', 'mine'))
        self.app.save.assert_not_called()
        self.assertTrue(self.dialog.validate(['new body', 'mine']))
        self.dialog.on_ok(['new body', 'mine'])
        self.assertEqual((item['text'], item['trigger']), ('new body', 'mine'))
        self.app.save.assert_called_once_with(True)


class PanelTests(unittest.TestCase):
    def test_tips_reuse_font_and_only_the_latest_timer_can_restore_the_title(self):
        font = Mock()
        font.measure.side_effect = lambda text: len(text) * 8
        factory = Mock(return_value=font)
        cls = adapter_class('clawboard/app_ui.py', 'UiMixin', {
            'tk': SimpleNamespace(TclError=TclError), 'tkfont': SimpleNamespace(Font=factory),
            'FONT_TITLE': ('TkDefaultFont', 10), 'APP_NAME': 'ClawBoard'})
        app = cls()
        app.root = Scheduler()
        app.title_lb = title = Mock()
        title.winfo_width.return_value = 120
        title.winfo_exists.return_value = True
        app._tip_font = app._tip_job = None
        app.tip('first tip')
        old_id = app._tip_job
        delay, old = app.root.pending[old_id]
        self.assertEqual(delay, 2500)
        app.tip('second tip with longer text')
        self.assertNotIn(old_id, app.root.pending)
        factory.assert_called_once()
        displayed = title.configure.call_args.kwargs['text']
        self.assertTrue(displayed.endswith('…'))
        self.assertLessEqual(font.measure(displayed), 80)
        old()
        self.assertEqual(title.configure.call_args.kwargs['text'], displayed)
        app.root.pending.pop(app._tip_job)[1]()
        title.configure.assert_called_with(text='ClawBoard')
        app.tip('last')
        restore = app.root.pending.pop(app._tip_job)[1]
        title.configure.reset_mock()
        title.winfo_exists.side_effect = TclError('destroyed')
        restore()
        title.configure.assert_not_called()
        self.assertIsNone(app._tip_job)

    def test_reset_expands_the_panel_and_respects_scale_and_minimum(self):
        geometry = adapter_class('clawboard/app_geometry.py', 'GeometryMixin',
                                 {'scaled': lambda px: px * 2})
        app = geometry()
        app.root, app.body = Mock(), Mock()
        app.min_size = lambda: (700, 600)
        app.collapsed, app.hidden, app._edge_hidden = True, True, True
        app.st = {'collapsed': True}
        app._remember_foreground, app.sync_topmost = Mock(), Mock()
        app.tip, app.save, app.render = Mock(), Mock(), Mock()
        app.reset_position((-1700, -160, 0, 1040))
        self.assertFalse(app.collapsed)
        self.assertFalse(app.st['collapsed'])
        self.assertFalse(app.hidden)
        self.assertFalse(app._edge_hidden)
        app.body.pack.assert_called_once_with(fill='both', expand=True)
        app.root.minsize.assert_called_once_with(700, 600)
        app.root.geometry.assert_called_once_with('700x960+-714+18')
        app._remember_foreground.assert_called_once()
        app.save.assert_called_once_with(True, passive=True)

    def test_settings_reuses_open_window_and_recreates_closed_one(self):
        existing = SimpleNamespace(win=Mock(), _alive=Mock(return_value=True))
        factory = Mock(side_effect=[existing, object()])
        interaction = adapter_class('clawboard/app_interact.py', 'InteractionMixin',
                                    {'SettingsWindow': factory})
        app = interaction()
        app.open_settings()
        app.open_settings()
        factory.assert_called_once_with(app)
        self.assertIs(app._settings_window, existing)
        for action in (existing.win.deiconify, existing.win.lift, existing.win.focus_force):
            action.assert_called_once_with()
        existing._alive.return_value = False
        app.open_settings()
        self.assertEqual(factory.call_count, 2)
        self.assertIsNot(app._settings_window, existing)

    def test_theme_and_hotkey_commit_pending_settings_before_destroying_window(self):
        for method, value in (('set_theme', 'light'), ('set_hk', 'alt+v')):
            with self.subTest(method=method):
                window_type = adapter_class('clawboard/settings_dialog.py', 'SettingsWindow',
                    {'set_theme': Mock(), 'safe_release': Mock()})
                window = window_type.__new__(window_type)
                actions = []
                window.app = SimpleNamespace(st={}, save=Mock(), rebuild=Mock(),
                                             apply_hotkey=Mock(), tip=Mock(),
                                             application=SimpleNamespace(tasks=Mock()))
                window._closed = False
                window._export_cancel = Mock()
                window._export_key = 'test'
                window._cancel_scale_job = Mock()
                window._input_commits = [(Mock(), lambda: actions.append('commit'))]
                window.win = SimpleNamespace(destroy=lambda: actions.append('destroy'))
                getattr(window, method)(value)
                self.assertEqual(actions, ['commit', 'destroy'])
                self.assertTrue(window._closed)


class DataEdgeTests(unittest.TestCase):
    def test_legacy_background_color_gets_canonical_tk_hex_without_mutation(self):
        original = dict(T)
        try:
            settings = {'theme': 'dark', 'bg_color': ' 16202E '}
            apply_theme(settings)
            self.assertEqual(T['bg'], '#16202e')
            self.assertEqual(settings['bg_color'], ' 16202E ')
            apply_theme({'theme': 'dark', 'bg_color': '0x1234'})
            self.assertNotEqual(T['bg'], '#0x1234')
        finally:
            T.clear()
            T.update(original)

    def test_recommend_json_only_for_arrays_and_objects(self):
        for scalar in ('123', '  3.14 ', 'true', 'null', '"text"', '[not json'):
            with self.subTest(value=scalar):
                self.assertNotIn('jsonfmt', transform.recommend(scalar))
        for container in (' \n{"value":1}', '[1,2,3]'):
            with self.subTest(value=container):
                self.assertEqual(transform.recommend(container)[:2], ['jsonfmt', 'jsonmin'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
