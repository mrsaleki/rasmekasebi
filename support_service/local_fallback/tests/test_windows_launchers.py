from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WindowsLauncherTests(unittest.TestCase):
    def test_batch_files_use_crlf_and_ascii(self):
        files = list(ROOT.glob('*.bat'))
        self.assertGreaterEqual(len(files), 4)
        for path in files:
            data = path.read_bytes()
            self.assertTrue(data, path.name)
            self.assertNotIn(b'\n', data.replace(b'\r\n', b''), path.name)
            self.assertNotIn(b'\r', data.replace(b'\r\n', b''), path.name)
            data.decode('ascii')

    def test_launchers_have_python_utf8_mode(self):
        for name in ('CHECK_ALMAS_SERVICE.bat', 'RUN_ALMAS_SERVICE.bat'):
            text = (ROOT / name).read_text(encoding='ascii')
            self.assertIn('PYTHONIOENCODING=utf-8', text)
            self.assertIn('-X utf8', text)


if __name__ == '__main__':
    unittest.main()
