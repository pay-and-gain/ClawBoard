"""Destructive behavior against temporary fixtures, with no App or clipboard."""
from concurrent.futures import wait
from pathlib import Path
import stat
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from clawboard.application import ApplicationController
from clawboard.media import ImageStore
from clawboard.models import default_data
from clawboard.services import ClipboardSnapshot
from clawboard.storage import JsonStore, StorageError, wipe_library_files
from test_application import dib_sample
from test_ui_ports import Scheduler, adapter_class


class WipeFileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='clawboard-wipe-files-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / 'custom-library.json'
        self.images = self.root / 'custom-images'
        self.images.mkdir()
        self.data.write_bytes(b'synthetic history')

    def test_wipes_current_paths_and_keeps_user_zip_and_unrelated_files(self):
        paths = [self.data.with_name(self.data.name + suffix)
                 for suffix in ('.bak', '.bak.1', '.bak.2', '.tmp')]
        paths += [self.root / '.custom-library.json.backup-abcd.tmp',
                  self.images / 'stored.PNG', self.images / 'legacy.blob',
                  self.images / '.capture-orphan']
        untouched = [self.root / 'ClawBoard-backup-test.zip', self.images / 'archive.ZIP',
                     self.root / 'ClawBoard数据.json', self.images / 'user.txt']
        for path in paths + untouched:
            path.write_bytes(b'synthetic')
        self.assertEqual(wipe_library_files(self.data, self.images, {'legacy.blob', 'archive.ZIP'}),
                         (len(paths) + 1, 0))
        self.assertTrue(all(not path.exists() for path in [self.data, *paths]))
        self.assertTrue(all(path.read_bytes() == b'synthetic' for path in untouched))

    def test_preflight_rejects_unsafe_paths_before_any_library_file_is_deleted(self):
        (self.images / 'linked.png').write_bytes(b'synthetic')
        for target in (self.images, self.images / 'linked.png', self.data, self.root):
            with self.subTest(target=target.name):
                original = Path.lstat
                def reparse(path):
                    if path == target:
                        mode = stat.S_IFDIR if target in (self.root, self.images) else stat.S_IFREG
                        return SimpleNamespace(st_mode=mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                    if target == self.root and self.root in path.parents:
                        self.fail('wipe accessed a child through a reparse point')
                    return original(path)
                with patch.object(Path, 'lstat', reparse):
                    with self.assertRaises(StorageError):
                        wipe_library_files(self.data, self.images, set())
                self.assertTrue(self.data.is_file())
        with self.assertRaises(StorageError):
            wipe_library_files(self.data, self.images / '..' / 'custom-images', set())
        self.assertTrue(self.data.is_file())

    def test_cleanup_reports_a_failed_delete_and_can_be_retried(self):
        image = self.images / 'locked.png'
        image.write_bytes(b'synthetic')
        unlink = Path.unlink
        def remove(path):
            if path == image:
                raise PermissionError('synthetic file in use')
            return unlink(path)
        with patch.object(Path, 'unlink', remove):
            self.assertEqual(wipe_library_files(self.data, self.images, set()), (1, 1))
        self.assertTrue(image.is_file())
        self.assertEqual(wipe_library_files(self.data, self.images, set()), (1, 0))
        self.assertFalse(self.images.exists())


class WipeLifecycleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='clawboard-wipe-lifecycle-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.data = default_data()
        self.data['clip'] = [dict(id='old', text='synthetic data', created_at=1)]
        self.store = JsonStore(root / 'test-history.json')
        self.images = ImageStore(root / 'images')
        self.controller = ApplicationController(self.data, self.store, self.images)
        self.addCleanup(self.controller.close)

    def test_pending_snapshot_finishes_before_wipe_and_normal_close_never_recreates_files(self):
        self.controller.request_save()
        self.images.write(b'synthetic image')
        removed, failures = self.controller.wipe_library()
        self.assertEqual((removed, failures), (2, 0))
        self.assertTrue(self.controller.library_wiped)
        self.assertFalse(self.data['settings']['listen'])
        self.assertEqual(self.data['clip'], [])
        self.controller.close()
        self.assertFalse(self.store.path.exists())
        self.assertFalse(self.images.directory.exists())

    def test_capture_already_writing_cannot_repopulate_wiped_library(self):
        entered, release = threading.Event(), threading.Event()
        write = self.images.write
        def delayed(png):
            entered.set()
            if not release.wait(3):
                raise TimeoutError('synthetic writer timed out')
            return write(png)
        self.controller.configure_clipboard(lambda: 1,
            lambda seq: ClipboardSnapshot(seq, 'image', payload=dib_sample()))
        self.addCleanup(release.set)
        def finish_capture(futures, timeout):
            self.assertIn(self.controller._capture_future, futures)
            release.set()
            return wait(futures, timeout)
        with patch.object(self.images, 'write', side_effect=delayed), \
             patch('clawboard.application.wait', side_effect=finish_capture):
            self.assertTrue(self.controller.capture())
            self.assertTrue(entered.wait(2))
            self.assertEqual(self.controller.wipe_library(), (1, 0))
        self.controller.drain()
        self.controller.close()
        self.assertFalse(self.images.directory.exists())
        self.assertFalse(self.store.path.exists())
        self.assertEqual(self.data['clip'], [])

    def test_after_wipe_passive_save_stays_paused_and_resume_listening_saves(self):
        self.controller.wipe_library()
        data = adapter_class('clawboard/data_adapter.py', 'DataMixin',
                             {'normalize_item': Mock(), 'normalize_data': Mock(),
                              'runtime': SimpleNamespace(NO_SAVE=False)})
        system = adapter_class('clawboard/system.py', 'SystemMixin')
        app = type('WipedApp', (data, system), {})()
        app.application, app.data, app.st = self.controller, self.data, self.data['settings']
        app.root, app.save_timer, app.collapsed = Scheduler(), None, True
        app.tip, app.catchup_clipboard = Mock(), Mock()
        app.save(True, passive=True)
        self.assertFalse(app.root.pending)
        self.assertTrue(app.application.library_wiped)
        app.toggle_listen()
        self.assertTrue(app.st['listen'])
        self.assertFalse(app.application.library_wiped)
        app.catchup_clipboard.assert_called_once_with()
        self.controller.close()
        self.assertTrue(self.store.load().data['settings']['listen'])

    def test_explicit_change_after_wipe_creates_only_the_new_library(self):
        self.controller.wipe_library()
        self.data['clip'] = [dict(id='new', text='new synthetic data', created_at=2)]
        self.controller.request_save()
        self.controller.close()
        self.assertEqual([record['id'] for record in self.store.load().data['clip']], ['new'])

    def test_no_save_refuses_the_destructive_operation(self):
        self.controller.no_save = lambda: True
        self.store.path.write_bytes(b'synthetic')
        with self.assertRaises(StorageError):
            self.controller.wipe_library()
        self.assertEqual(self.store.path.read_bytes(), b'synthetic')
        self.assertTrue(self.data['settings']['listen'])


class WipeSettingsTests(unittest.TestCase):
    def test_confirmation_cancels_pending_timer_and_reports_partial_cleanup(self):
        callbacks = []
        disable_startup = Mock(return_value=True)
        settings = adapter_class('clawboard/settings_dialog.py', 'SettingsWindow', {
            'runtime': SimpleNamespace(NO_SAVE=False), 'set_autostart': disable_startup,
            'get_autostart': lambda: (False, ''),
            'T': dict(fg2='', card='', acc='')})
        dialog = settings.__new__(settings)
        dialog._export_cancel, dialog._export_key = threading.Event(), 'export'
        dialog._switches = {'listen': Mock()}
        dialog._autostart_switch = Mock()
        root = Scheduler()
        timer = root.after(300, lambda: self.fail('old save was not cancelled'))
        def wipe():
            self.assertFalse(root.pending)
            return 5, 1
        controller = SimpleNamespace(wipe_library=Mock(side_effect=wipe),
                                     tasks=SimpleNamespace(invalidate=Mock()))
        dialog.app = SimpleNamespace(root=root, save_timer=timer, application=controller,
            close_preview=Mock(), _projection=Mock(), _thumbnail_cache=Mock(),
            search=Mock(), render=Mock(), tip=Mock(),
            confirm=lambda prompt, callback: callbacks.append(callback))
        dialog.wipe_all()
        controller.wipe_library.assert_not_called()
        callbacks[0]()
        self.assertIsNone(dialog.app.save_timer)
        disable_startup.assert_called_once_with(False)
        self.assertTrue(dialog._export_cancel.is_set())
        self.assertEqual(dialog._switches['listen'].configure.call_args.kwargs['text'], '关')
        self.assertIn('清理未全部完成', dialog.app.tip.call_args.args[0])


if __name__ == '__main__':
    unittest.main()
