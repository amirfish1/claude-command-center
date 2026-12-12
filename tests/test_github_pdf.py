import subprocess

from ccc_server.github_pdf import lookup


def test_preview_uses_only_committed_pdf_from_matching_origin(tmp_path):
    root = tmp_path / "slides"
    root.mkdir()

    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True)

    git("init", "-q")
    git("remote", "add", "origin", "git@github.com:example/slides.git")
    pdf = root / "first draft.pdf"
    original = b"%PDF-1.4\n%%EOF"
    pdf.write_bytes(original)
    (root / "other.pdf").write_text("<html>not a PDF</html>")
    (root / "link.pdf").symlink_to(pdf.name)
    git("add", "--", pdf.name, "other.pdf", "link.pdf")
    git("-c", "user.name=Test", "-c", "user.email=test@example.org",
        "-c", "commit.gpgsign=false", "commit", "-qm", "slides")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    pdf.write_bytes(b"%PDF-local edit")
    url = "https://github.com/example/slides/blob/main/first%20draft.pdf"
    assert lookup(url, [root]) == original
    assert lookup(url, []) is None
    for old, new in [
        ("github.com", "othergithub.com"), ("example", "another"),
        ("main", "unpublished"), ("main", "main~1"),
        ("first%20draft", "link"), ("first%20draft", "other"),
        ("first", "%2e%2e/first"), ("first", "%00first"),
    ]:
        assert lookup(url.replace(old, new), [root]) is None
