"""Actual UI adapter methods against deterministic ports, without Tk/Win32.

These are integration tests of the real method bodies. AST loading avoids OS
imports; controls, schedulers and background completion order are injected.
"""
import ast
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import query
from clawboard.dispatch import EventDispatcher
from clawboard.history import HistoryService, prepare_text
from clawboard.models import default_data
from clawboard.search import SearchService, search_snapshot
from clawboard.viewmodels import ViewProjection


def adapter_class(relative_path, name, namespace=None):
    tree = ast.parse((ROOT / relative_path).read_text(encoding='utf-8'))
    definition = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == name)
    # Dependencies inherited in the product are supplied as ports below. The
    # tested method bodies themselves remain unchanged.
    definition.bases = []
    module = ast.Module(body=[definition], type_ignores=[])
    globals_ = {} if namespace is None else dict(namespace)
    exec(compile(ast.fix_missing_locations(module), relative_path, 'exec'), globals_)
    return globals_[name]


class Scheduler:
    def __init__(self):
        self.pending = {}
        self.sequence = 0

    def after(self, delay, callback):
        self.sequence += 1
        token = 'timer-%d' % self.sequence
        self.pending[token] = (delay, callback)
        return token

    def after_cancel(self, token):
        self.pending.pop(token, None)


class ManualTasks:
    def __init__(self):
        self.jobs = []
        self.reject = False

    def submit(self, fn, *args, **kwargs):
        if self.reject:
            return None
        self.jobs.append((fn, args, kwargs))
        return object()

    def complete(self, index=0):
        fn, args, options = self.jobs.pop(index)
        try:
            result = fn(*args)
        except Exception as error:
            options['on_error'](error)
        else:
            options['on_result'](result)


class ExitPortsTests(unittest.TestCase):
    def test_failed_quit_preserves_hook_tray_hotkey_and_window(self):
        events = []
        system = adapter_class('clawboard/system.py', 'SystemMixin',
                               {'stop_keyboard_hook': lambda: events.append('stop-hook')})
        app = system()
        app.note = lambda text: events.append('note')
        app.tip = lambda text: events.append('tip')
        app._prepare_final_save = lambda: events.append('prepare-save')
        app.hw = SimpleNamespace(unreg_hotkey=lambda: events.append('unregister'),
                                 tray_del=lambda: events.append('delete-tray'),
                                 stop=lambda: events.append('stop-window-thread'))
        app.root = SimpleNamespace(destroy=lambda: events.append('destroy'))
        def fail_close():
            events.append('bridge-close')
            raise OSError('synthetic disk failure')
        app.bridge = SimpleNamespace(close=fail_close)
        app.quit_app()
        self.assertIn('prepare-save', events)
        self.assertIn('tip', events)
        for forbidden in ('stop-hook', 'unregister', 'delete-tray', 'stop-window-thread', 'destroy'):
            self.assertNotIn(forbidden, events)

    def test_successful_quit_saves_before_destroying_system_resources(self):
        events = []
        system = adapter_class('clawboard/system.py', 'SystemMixin',
                               {'stop_keyboard_hook': lambda: events.append('stop-hook')})
        app = system()
        app.note = lambda text: None
        app.tip = lambda text: self.fail('successful quit should not report failure')
        app._prepare_final_save = lambda: events.append('prepare-save')
        app.bridge = SimpleNamespace(close=lambda: events.append('bridge-close'))
        app.hw = SimpleNamespace(unreg_hotkey=lambda: events.append('unregister'),
                                 tray_del=lambda: events.append('delete-tray'),
                                 stop=lambda: events.append('stop-window-thread'))
        app.root = SimpleNamespace(destroy=lambda: events.append('destroy'))
        app.quit_app()
        self.assertEqual(events, ['prepare-save', 'bridge-close', 'stop-hook', 'unregister',
                                  'delete-tray', 'stop-window-thread', 'destroy'])

    def test_wiped_library_does_not_schedule_a_save_when_quitting(self):
        data = adapter_class('clawboard/data_adapter.py', 'DataMixin',
                             {'normalize_item': lambda *args: None,
                              'normalize_data': lambda *args: None,
                              'runtime': SimpleNamespace(NO_SAVE=True)})
        system = adapter_class('clawboard/system.py', 'SystemMixin',
                               {'stop_keyboard_hook': Mock()})
        app = type('WipedApp', (data, system), {})()
        app.application = SimpleNamespace(library_wiped=True, mark_changed=Mock())
        app.save_timer, app.collapsed = None, True
        app.root = SimpleNamespace(destroy=Mock())
        app.note = Mock()
        app.bridge = SimpleNamespace(close=Mock())
        app.quit_app()
        app.application.mark_changed.assert_not_called()
        app.bridge.close.assert_called_once_with()
        app.root.destroy.assert_called_once_with()

    def test_final_application_save_failure_does_not_close_paste_or_cancel_pump(self):
        events = []
        bridge_type = adapter_class('clawboard/tk_bridge.py', 'TkApplicationBridge')
        bridge = bridge_type.__new__(bridge_type)
        bridge._closed = False
        bridge._pump_id = 'pump'
        bridge.root = SimpleNamespace(after_cancel=lambda token: events.append('cancel-pump'))
        bridge.app = SimpleNamespace(close_paste=lambda: events.append('close-paste'))
        def fail():
            events.append('application-close')
            raise OSError('synthetic final-save failure')
        bridge.application = SimpleNamespace(close=fail)
        with self.assertRaises(OSError):
            bridge.close()
        self.assertEqual(events, ['application-close'])
        self.assertFalse(bridge._closed)
        self.assertEqual(bridge._pump_id, 'pump')

    def test_quit_cancels_delayed_write_and_marks_new_geometry_before_close(self):
        from clawboard.application import ApplicationController
        data = adapter_class('clawboard/data_adapter.py', 'DataMixin',
                             {'normalize_item': Mock(), 'normalize_data': Mock(),
                              'runtime': SimpleNamespace(NO_SAVE=False)})
        system = adapter_class('clawboard/system.py', 'SystemMixin',
                               {'stop_keyboard_hook': Mock()})
        app = type('ClosingApp', (data, system), {})()
        app.data = default_data()
        app.data['geom'] = '360x510+40+20'
        # All persistence goes to an in-memory writer owned by this test.
        store = SimpleNamespace(recovery_required=False, save=Mock(return_value=True))
        app.application = ApplicationController(app.data, store, SimpleNamespace())
        self.addCleanup(app.application.close)
        app.root, app.save_timer, app.collapsed = Scheduler(), None, False
        app.root.geometry = Mock(return_value=app.data['geom'])
        app.root.destroy = Mock()
        app.note, app.tip = Mock(), Mock()
        app.bridge = SimpleNamespace(close=app.application.close)

        app.application.request_save()
        app.application.flush()
        store.save.reset_mock()
        app.data['settings']['theme'] = 'light'
        app.save(True)
        app.root.geometry.return_value = '480x650+140+100'
        app.quit_app()

        self.assertEqual(app.root.pending, {})
        self.assertIsNone(app.save_timer)
        store.save.assert_called_once()
        saved = store.save.call_args.args[0]
        self.assertEqual(saved['settings']['theme'], 'light')
        self.assertEqual(saved['geom'], '480x650+140+100')
        app.tip.assert_not_called()
        app.root.destroy.assert_called_once()

    def test_geometry_only_change_is_unsaved_until_final_snapshot(self):
        data = adapter_class('clawboard/data_adapter.py', 'DataMixin',
                             {'normalize_item': Mock(), 'normalize_data': Mock(),
                              'runtime': SimpleNamespace(NO_SAVE=False)})
        app = data()
        app.data = {'geom': '360x510+40+20'}
        app.save_timer, app.collapsed = None, False
        app.root = SimpleNamespace(geometry=lambda: '480x650+140+100')
        app.application = SimpleNamespace(library_wiped=False, mark_changed=Mock())

        app._prepare_final_save()
        self.assertEqual(app.data['geom'], '480x650+140+100')
        app.application.mark_changed.assert_called_once_with()
        app._prepare_final_save()
        app.application.mark_changed.assert_called_once_with()


class PanelWakeTests(unittest.TestCase):
    def setUp(self):
        self.foreground = 10
        self.fullscreen = Mock(return_value=False)
        system = adapter_class('clawboard/system.py', 'SystemMixin', {
            'u32': SimpleNamespace(GetForegroundWindow=lambda: self.foreground),
            'window_is_current_process': {10: False, 20: False, 30: False, 40: True}.get,
            '_class_name_of': lambda hwnd: 'shell_traywnd' if hwnd == 30 else 'editor',
            '_DESKTOP_CLASSES': ('shell_traywnd',),
            'is_fullscreen_window': self.fullscreen})
        geometry = adapter_class('clawboard/app_geometry.py', 'GeometryMixin')
        self.app = app = type('Panel', (system, geometry), {})()
        app.root = Scheduler()
        app.root.deiconify, app.root.lift = Mock(), Mock()
        app.prev_hwnd = None
        app.hidden, app.hotkey_fallback = True, False
        app._need_show, app.save_timer = False, None
        app.application = SimpleNamespace(dispatcher=EventDispatcher(), closed=False)
        app.bridge = SimpleNamespace(_background_pending=Mock(return_value=False))
        app.ensure_onscreen = Mock(return_value=False)
        app.sync_topmost, app.sync_window_dpi, app.edge_update = Mock(), Mock(), Mock()
        app.focus_search, app.render, app.tray_menu, app._poll_hotkey = Mock(), Mock(), Mock(), Mock()
        app.note = Mock()

    def delay(self):
        self.app.poll_bg()
        self.app.note.assert_not_called()
        _, (delay, _) = self.app.root.pending.popitem()
        return delay

    def test_hidden_idle_poll_slows_and_skips_visible_work(self):
        app = self.app
        self.assertEqual(self.delay(), 450)
        self.assertEqual(app.prev_hwnd, 10)
        self.fullscreen.assert_not_called()
        app.sync_topmost.assert_not_called()
        app.sync_window_dpi.assert_not_called()
        app.edge_update.assert_not_called()

        app.bridge._background_pending.return_value = True
        self.assertEqual(self.delay(), 120)
        app.bridge._background_pending.return_value = False
        app.hotkey_fallback = True
        self.assertEqual(self.delay(), 120)
        app._poll_hotkey.assert_called_once_with()
        app.hidden = False
        self.assertEqual(self.delay(), 120)
        self.fullscreen.assert_called_once_with(10)
        app.sync_window_dpi.assert_called_once_with()
        app.edge_update.assert_called_once_with()

    def test_hotkey_preserves_target_from_before_delayed_wake(self):
        app = self.app
        self.delay()
        self.foreground = 20
        app.on_hotkey()
        self.foreground = 40  # An owned window may take focus before the queue drains.
        app.root.deiconify.side_effect = lambda: self.assertEqual(app.prev_hwnd, 20)
        app.application.dispatcher.drain()
        self.assertFalse(app.hidden)
        self.assertEqual(app.prev_hwnd, 20)
        app.root.deiconify.assert_called_once_with()

    def test_tray_events_dispatch_without_waiting_for_poll_and_skip_taskbar(self):
        app = self.app
        self.delay()
        self.foreground = 30
        app.on_tray('right')
        app.tray_menu.assert_not_called()
        app.application.dispatcher.drain()
        app.tray_menu.assert_called_once_with()
        app.on_tray('left')
        app.root.deiconify.assert_not_called()
        app.application.dispatcher.drain()
        self.assertEqual(app.prev_hwnd, 10)
        app.root.deiconify.assert_called_once_with()


class SourcePortsTests(unittest.TestCase):
    def test_data_adapter_uses_the_top_level_handle_for_ingest_and_late_source(self):
        tasks = ManualTasks()
        data = default_data()
        root = SimpleNamespace(winfo_id=lambda: self.fail('adapter used the child HWND'))
        own = Mock(return_value=210)
        source = Mock(side_effect=[('unknown', None), ('editor', 92)])
        data_type = adapter_class('clawboard/data_adapter.py', 'DataMixin', {
            'normalize_item': Mock(), 'normalize_data': Mock(), 'top_hwnd': own,
            'capture_source': source, 'prepare_text': prepare_text,
            'time': SimpleNamespace(sleep=lambda seconds: None)})
        app = data_type()
        app.root, app.data, app.st, app.tab = root, data, data['settings'], 'clip'
        app.application = SimpleNamespace(history=HistoryService(data), tasks=tasks)
        app.save, app.render, app._purge_image_files = Mock(), Mock(), Mock()
        self.assertTrue(app.ingest('synthetic note', manual=True))
        self.assertEqual(data['clip'][0]['source_app'], 'unknown')
        self.assertEqual(own.call_count, 2)
        own.assert_called_with(root)
        tasks.complete()
        self.assertEqual(own.call_count, 2, 'late worker must use the captured wrapper')
        self.assertEqual(data['clip'][0]['source_app'], 'editor')
        self.assertEqual([call.args for call in source.call_args_list], [(210,), (210,)])


class UiStatePortsTests(unittest.TestCase):
    def setUp(self):
        self.query = ['alpha']
        self.events, self.pasted = [], []
        self.scheduler = Scheduler()
        self.tasks = ManualTasks()
        self.samples = [{'id': 'sample-%d' % index, 'text': 'example', 'seq': index}
                        for index in range(1, 7)]
        ui = adapter_class('clawboard/app_ui.py', 'UiMixin',
                           {'Q': query, 'search_snapshot': search_snapshot,
                            'onboard': SimpleNamespace(sample_items=lambda: deepcopy(self.samples))})
        interaction = adapter_class('clawboard/app_interact.py', 'InteractionMixin')
        combined = type('UiPorts', (ui, interaction), {})
        self.app = combined()
        self.app.data = default_data()
        self.app.data['clip'] = [
            {'id': 'a', 'text': 'alpha selected', 'created_at': 1},
            {'id': 'b', 'text': 'beta result', 'created_at': 2},
            {'id': 'c', 'text': 'alpha newest', 'created_at': 3},
        ]
        self.app.st = self.app.data['settings']
        self.app.search = SimpleNamespace(get=lambda: self.query[0])
        self.app.application = SimpleNamespace(data_revision=0, tasks=self.tasks,
                                               search=SearchService(), history=HistoryService(self.app.data))
        self.app.root = self.scheduler
        self.app.tab = 'clip'
        self.app.sel_clip = 'a'
        self.app.sel_phrase = None
        self.app._filter_result = None
        self.app._filter_pending = None
        self.app._search_job = None
        self.app._projection = ViewProjection()
        self.app._last_view_key = None
        self.app._sync_ph = lambda: None
        self.app.tip = lambda text: self.events.append(('tip', text))
        self.app.note = lambda text: self.events.append(('note', text))
        self.app.paste = lambda *args, **kwargs: self.pasted.append((args, kwargs))
        self.app.vlist = SimpleNamespace(items=[], sel='a', multi=set(), update_view=lambda: None)
        def save(later=False):
            self.app.application.data_revision += 1
            self.events.append(('save', later))
        self.app.save = save
        def render():
            rows, selection, keyword = ui.visible_items(self.app)
            self.app.vlist.items = rows
            self.app._last_view_key = (self.app.tab, self.app.data.get('gi'), self.query[0].strip())
            self.events.append(('render', keyword))
        self.app.render = render

    def ready_alpha(self):
        self.app.render()
        self.assertEqual(len(self.tasks.jobs), 1)
        self.tasks.complete()
        self.assertEqual([item['id'] for item in self.app.vlist.items], ['c', 'a'])

    def test_load_samples_advances_history_authority_past_all_sample_sequences(self):
        self.app.data['clip'] = []
        self.app._seq = 0
        self.app.application.history.sequence = 0
        self.app.load_samples()
        maximum = max(item['seq'] for item in self.app.data['clip'])
        self.assertEqual(self.app._seq, maximum)
        self.assertGreater(self.app.application.history.next_sequence(), maximum)

    def test_late_query_result_cannot_replace_newer_query_or_selection(self):
        self.app.render()
        self.query[0] = 'beta'
        self.app.render()
        self.tasks.complete(0)
        self.assertEqual(self.app.vlist.items, [])
        self.tasks.complete(0)
        self.assertEqual([item['id'] for item in self.app.vlist.items], ['b'])
        self.assertEqual(self.app.sel_clip, 'a')
        self.assertEqual(self.pasted, [])

    def test_late_data_snapshot_is_discarded_after_revision_changes(self):
        self.app.render()
        self.app.data['clip'][0]['text'] = 'changed to gamma'
        self.app.application.data_revision += 1
        self.tasks.complete(0)
        self.assertIsNone(self.app._filter_result)
        self.assertEqual(self.app.vlist.items, [])
        self.tasks.complete(0)
        self.assertEqual([item['id'] for item in self.app.vlist.items], ['c'])

    def test_filter_reuses_projection_and_toggles_live_mask_without_saving(self):
        record = self.app.data['clip'][0]
        record.update(text='alpha review@example.invalid', sens=['邮箱'])
        self.app.st['mask_sensitive'] = True
        self.app.render()
        self.tasks.complete()
        row = self.app.vlist.items[-1]
        self.assertIs(row._record, record)
        self.assertNotIn('review@example.invalid', row['disp'])
        self.query[0] = 'review'
        with patch.object(self.app._projection, '_derive', wraps=self.app._projection._derive) as derive:
            self.app.render()
            self.tasks.complete()
            row = self.app.vlist.items[0]
            self.assertIs(row._record, record)
            self.assertNotIn('review@example.invalid', row['disp'])
            derive.assert_not_called()
        revision = self.app.application.data_revision
        for reveal in (True, False):
            self.app.toggle_sens(record['id'])
            self.assertEqual('review@example.invalid' in self.app.vlist.items[0]['disp'], reveal)
        self.assertEqual(self.app.application.data_revision, revision)
        self.assertFalse(self.tasks.jobs)
        self.assertFalse(any(kind == 'save' for kind, _ in self.events))

    def test_filter_detaches_metadata_and_matches_the_right_duplicate_id(self):
        first, second, _ = self.app.data['clip']
        first.update(tags=['email'], mask_off=True, unknown={'private': 'irrelevant'})
        second['id'] = first['id']
        self.query[0] = 'tag:email'
        self.app.render()
        snapshot = self.tasks.jobs[0][1][1]
        self.assertNotIn('unknown', snapshot[0])
        self.assertNotIn('mask_off', snapshot[0])
        first['tags'].clear()
        self.assertEqual(snapshot[0]['tags'], ['email'])
        self.tasks.complete()
        self.assertEqual(len(self.app.vlist.items), 1)
        self.assertIs(self.app.vlist.items[0]._record, first)

    def test_enter_during_debounce_never_pastes_a_previous_query(self):
        self.ready_alpha()
        self.query[0] = 'beta'
        self.app._search_changed()
        self.assertEqual([item['id'] for item in self.app.vlist.items], ['c', 'a'])
        self.app.on_search_return()
        self.assertEqual(self.pasted, [])
        self.assertTrue(any(kind == 'tip' for kind, _ in self.events))
        self.assertEqual(self.app.vlist.items, [])

    def test_quick_paste_during_debounce_never_uses_previous_rows(self):
        self.ready_alpha()
        self.query[0] = 'beta'
        self.app._search_changed()
        self.app.quick_paste(1)
        self.assertEqual(self.pasted, [])
        self.assertEqual(self.app.vlist.items, [])

    def test_ready_search_preserves_selection_identity_then_records_history(self):
        self.ready_alpha()
        self.app.on_search_return()
        self.assertEqual(len(self.pasted), 1)
        self.assertEqual(self.pasted[0][0], ('alpha selected', True, 'a'))
        self.assertEqual(self.app.data['search_history'], ['alpha'])

    def test_capacity_rejection_keeps_search_retryable_without_old_rows(self):
        self.tasks.reject = True
        self.app.render()
        self.assertIsNone(self.app._filter_pending)
        self.assertEqual(self.app.vlist.items, [])
        self.assertTrue(self.scheduler.pending)
        self.tasks.reject = False
        self.app.render()
        self.tasks.complete()
        self.assertEqual([item['id'] for item in self.app.vlist.items], ['c', 'a'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
