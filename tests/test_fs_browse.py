import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

import server
from tests.test_static_asset_caching import _get


class FolderViewerListingTests(unittest.TestCase):
    def test_lists_dirs_files_and_categories(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "sub").mkdir()
            (root / ".hidden").write_text("x")
            (root / "a.png").write_bytes(b"12345")
            (root / "b.bin").write_bytes(b"1")
            r = server._browse_folder_for_viewer(str(root))
            self.assertTrue(r["ok"])
            self.assertEqual([x["name"] for x in r["dirs"]], ["sub"])
            files = {f["name"]: f for f in r["files"]}
            self.assertEqual(set(files), {"a.png", "b.bin"})
            self.assertEqual(files["a.png"]["category"], "images")
            self.assertEqual(files["a.png"]["size"], 5)
            self.assertIsNone(files["b.bin"]["category"])

    def test_file_path_lists_parent_with_selected(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.png"
            f.write_bytes(b"1")
            r = server._browse_folder_for_viewer(str(f))
            self.assertEqual(r["selected"], "a.png")
            self.assertEqual(r["path"], str(Path(d).resolve()))

    def test_source_files_preview_as_text_but_secrets_and_openers_do_not(self):
        for name in ("a.ts", "b.py", "c.yaml"):
            self.assertEqual(server._categorize_file_target(name, preview=True), "text", name)
            self.assertIsNone(server._categorize_file_target(name), name)
        for name in (".env", "id.pem", "a.bin"):
            self.assertIsNone(server._categorize_file_target(name, preview=True), name)

    def test_missing_path_errors(self):
        self.assertFalse(server._browse_folder_for_viewer("/nonexistent/zzz")["ok"])


if __name__ == "__main__":
    unittest.main()


def test_text_reports_stream_as_inert_text_with_existing_file_boundary(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_RECENT_REPOS_FILE", tmp_path / "recent-repos.txt")
    repo = str(Path(server.__file__).parent)
    content = '<script>window.reportExecuted=true</script>\nReport details\n'
    for ext in ('.txt', '.log', '.json', '.bin'):
        report = tmp_path / ('report' + ext)
        report.write_text(content)
        listing = server._browse_folder_for_viewer(str(report))
        assert listing['selected'] == report.name
        category = next(f['category'] for f in listing['files'] if f['name'] == report.name)
        query = urlencode({'path': str(report), 'repo_path': repo})
        status, headers, body = _get(server, f'/api/media?{query}')
        if ext == '.bin':
            assert category is None
            assert status == 404
            continue
        assert category == 'text'
        assert status == 200
        assert headers['content-type'] == 'text/plain; charset=utf-8'
        assert headers['x-content-type-options'] == 'nosniff'
        assert body.decode() == content


def test_text_preview_does_not_expand_os_opener_categories(tmp_path):
    for ext in ('.txt', '.log', '.json'):
        assert server._categorize_file_target('/tmp/report' + ext) is None
        assert server._categorize_file_target('/tmp/report' + ext, preview=True) == 'text'
        report = tmp_path / ('report' + ext)
        report.write_text('Inert report')
        assert not server._safe_local_file_open_path(report)
    for ext in ('.sh', '.py'):
        # Readable as inert source (CCC-876), still never handed to the OS opener.
        script = tmp_path / ('script' + ext)
        script.write_text('echo hi')
        assert server._categorize_file_target(str(script), preview=True) == 'text'
        assert server._categorize_file_target(str(script)) is None
        assert not server._safe_local_file_open_path(script)
    for ext in ('.app', '.command', '.bin'):
        assert server._categorize_file_target('/tmp/unsafe' + ext, preview=True) is None
