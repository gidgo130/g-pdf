# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saving from the UI: damaged files (#2), files changed on disk (#15),
saves that fail."""

import os

import pymupdf
import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from gpdf.core import document as document_mod
from gpdf.ui import doc_tab
from gpdf.ui.main_window import MainWindow
from tests.test_data_safety import change_on_disk, truncated_pdf


def settle(qapp):
    for _ in range(3):
        qapp.processEvents()


@pytest.fixture(autouse=True)
def clean_windows(qapp, monkeypatch):
    settle(qapp)
    yield
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    for w in MainWindow.windows():
        w.close()
    settle(qapp)


def test_opening_damaged_file_warns(qapp, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    win = MainWindow()
    win.open_path(truncated_pdf(tmp_path / "broken.pdf"))
    assert len(shown) == 1
    assert shown[0].startswith("broken.pdf is damaged.")
    assert "Save will ask for a new file name" in shown[0]


def test_opening_intact_file_does_not_warn(qapp, make_pdf):
    MainWindow().open_path(make_pdf())  # the conftest guard fails on any dialog


def test_save_on_damaged_file_asks_for_recovered_name(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Ok)
    path = truncated_pdf(tmp_path / "broken.pdf")
    original = path.read_bytes()
    tab = MainWindow().open_path(path)
    tab.document.rotate_pages([0], 90)
    asked = []

    def fake_dialog(parent, caption, default, filt):
        asked.append(default)
        return default, filt

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_dialog)
    assert tab.save() is True
    recovered = tmp_path / "broken (recovered).pdf"
    assert asked == [str(recovered)]
    assert path.read_bytes() == original
    with pymupdf.open(str(recovered)) as check:
        assert check[0].rotation == 90
    assert tab.path == recovered and not tab.document.is_dirty


# -- #15 file changed by another program -------------------------------------------


@pytest.fixture
def changed(qapp, make_pdf, monkeypatch):
    """Window with two tabs; the first one is edited, then its file is replaced
    on disk. Returns (window, tab, path, the other program's bytes)."""
    win = MainWindow()
    path = make_pdf("mine.pdf")
    tab = win.open_path(path)
    win.open_path(make_pdf("other.pdf"))
    tab.document.rotate_pages([0], 90)
    theirs = change_on_disk(path)
    return win, tab, path, theirs


def answer(monkeypatch, choice):
    asked = []
    monkeypatch.setattr(doc_tab, "ask_file_changed",
                        lambda parent, name: asked.append(name) or choice)
    return asked


def test_file_changed_save_as(changed, tmp_path, monkeypatch):
    win, tab, path, theirs = changed
    asked = answer(monkeypatch, "save_as")
    copy = tmp_path / "copy.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(copy), ""))
    assert tab.save() is True
    assert asked == ["mine.pdf"]
    assert path.read_bytes() == theirs
    with pymupdf.open(str(copy)) as check:
        assert check[0].rotation == 90
    assert not tab.document.is_dirty


def test_file_changed_overwrite(changed, monkeypatch):
    win, tab, path, theirs = changed
    answer(monkeypatch, "overwrite")
    assert tab.save() is True
    with pymupdf.open(str(path)) as check:
        assert check.page_count == 3 and check[0].rotation == 90
    assert not tab.document.is_dirty


def test_file_changed_discard_reopens_in_place(changed, qapp, monkeypatch):
    win, tab, path, theirs = changed
    answer(monkeypatch, "discard")
    assert tab.save() is False
    settle(qapp)
    fresh = win.tabs.widget(0)
    assert fresh is not tab and fresh.path == path
    assert win.tabs.count() == 2 and win.tabs.tabText(0).startswith("mine.pdf")
    assert fresh.document.page_count == 1 and "THEIRS" in fresh.document.raw[0].get_text()
    assert not fresh.document.is_dirty
    assert path.read_bytes() == theirs
    assert not tab.document.is_open  # the old tab was disposed


def test_file_changed_discard_keeps_tab_if_reopen_fails(changed, monkeypatch):
    win, tab, path, theirs = changed
    path.write_bytes(b"not a pdf any more")
    answer(monkeypatch, "discard")
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    assert tab.save() is False
    assert shown and "not a PDF" in shown[0]
    assert win.tabs.widget(0) is tab and tab.document.is_dirty


def test_file_changed_cancel(changed, monkeypatch):
    win, tab, path, theirs = changed
    answer(monkeypatch, "cancel")
    assert tab.save() is False
    assert tab.document.is_dirty and win.tabs.widget(0) is tab
    assert path.read_bytes() == theirs


def click_on_exec(monkeypatch, label):
    """Make QMessageBox.exec click the button labelled ``label`` (or nothing)."""
    def fake_exec(box):
        for button in box.buttons():
            if button.text() == label:
                button.click()
    monkeypatch.setattr(QMessageBox, "exec", fake_exec)


@pytest.mark.parametrize("label, choice", [
    ("Save As…", "save_as"), ("Overwrite", "overwrite"),
    ("Discard my changes", "discard"), ("Cancel", "cancel"), (None, "cancel"),
])
def test_ask_file_changed_maps_buttons(qapp, monkeypatch, label, choice):
    click_on_exec(monkeypatch, label)
    assert doc_tab.ask_file_changed(None, "mine.pdf") == choice


# -- saving fails ------------------------------------------------------------------


@pytest.fixture
def dirty(qapp, make_pdf):
    win = MainWindow()
    path = make_pdf("mine.pdf")
    tab = win.open_path(path)
    tab.document.rotate_pages([0], 90)
    return win, tab, path


def fail_writes(monkeypatch, to, exc):
    """Make writing to the path ``to`` raise ``exc``; other paths still work."""
    real = document_mod._atomic_write

    def write(target, data):
        if target == to:
            raise exc
        real(target, data)
    monkeypatch.setattr(document_mod, "_atomic_write", write)


def answer_failed(monkeypatch, choice):
    asked = []
    monkeypatch.setattr(doc_tab, "ask_save_failed",
                        lambda parent, name, reason: asked.append((name, reason)) or choice)
    return asked


def test_locked_file_gets_a_friendly_reason(dirty, monkeypatch):
    win, tab, path = dirty
    original = path.read_bytes()
    fail_writes(monkeypatch, path, PermissionError(13, "Access is denied"))
    asked = answer_failed(monkeypatch, "cancel")
    assert tab.save() is False
    assert asked == [("mine.pdf", "it's open in another program or read-only")]
    assert tab.document.is_dirty and path.read_bytes() == original


def test_other_write_errors_show_their_message(dirty, monkeypatch):
    win, tab, path = dirty
    fail_writes(monkeypatch, path, OSError(28, "No space left on device"))
    asked = answer_failed(monkeypatch, "cancel")
    assert tab.save() is False
    assert asked == [("mine.pdf", "[Errno 28] No space left on device")]


def test_save_as_from_the_failure_dialog(dirty, tmp_path, monkeypatch):
    win, tab, path = dirty
    fail_writes(monkeypatch, path, PermissionError(13, "Access is denied"))
    answer_failed(monkeypatch, "save_as")
    copy = tmp_path / "copy.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(copy), ""))
    assert tab.save() is True
    with pymupdf.open(str(copy)) as check:
        assert check[0].rotation == 90
    assert tab.path == copy and not tab.document.is_dirty


def test_failed_save_as_asks_again(dirty, tmp_path, monkeypatch):
    win, tab, path = dirty
    copy = tmp_path / "copy.pdf"
    fail_writes(monkeypatch, copy, PermissionError(13, "Access is denied"))
    asked = answer_failed(monkeypatch, "cancel")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(copy), ""))
    assert tab.save_as() is False
    assert asked == [("copy.pdf", "it's open in another program or read-only")]
    assert tab.path == path and tab.document.is_dirty and not copy.exists()


def test_closing_a_tab_whose_save_fails_keeps_it_open(dirty, monkeypatch):
    win, tab, path = dirty
    fail_writes(monkeypatch, path, PermissionError(13, "Access is denied"))
    answer_failed(monkeypatch, "cancel")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Save)
    win.close_tab_at(0)
    assert win.tabs.count() == 1 and win.tabs.widget(0) is tab
    assert tab.document.is_dirty


@pytest.mark.parametrize("label, choice", [
    ("Save As…", "save_as"), ("Cancel", "cancel"), (None, "cancel"),
])
def test_ask_save_failed_maps_buttons(qapp, monkeypatch, label, choice):
    click_on_exec(monkeypatch, label)
    assert doc_tab.ask_save_failed(None, "mine.pdf", "reason") == choice


# -- closing and extracting never lose pages (#23, #24) ------------------------------


def test_closing_the_window_when_save_fails_unexpectedly(dirty, qapp, monkeypatch):
    """A damaged object can make MuPDF raise something other than OSError; every close
    path must then keep the window, its other tab and the edits."""
    win, tab, path = dirty

    def boom(*args, **kwargs):
        raise RuntimeError("code=7: bad xref")

    monkeypatch.setattr(document_mod, "_atomic_write", boom)
    asked = answer_failed(monkeypatch, "cancel")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Save)
    win.show()
    assert win.close() is False
    qapp.closeAllWindows()
    settle(qapp)
    assert asked == [("mine.pdf", "code=7: bad xref")] * 2
    assert win in MainWindow.windows() and win.isVisible()
    assert win.tabs.widget(0) is tab and tab.document.is_open and tab.document.is_dirty


def test_an_error_while_closing_does_not_close_the_window(dirty, monkeypatch):
    win, tab, path = dirty
    from PySide6.QtGui import QCloseEvent

    def boom():
        raise RuntimeError("anything")

    event = QCloseEvent()
    with monkeypatch.context() as m, pytest.raises(RuntimeError):
        m.setattr(tab, "confirm_close", boom)
        win.closeEvent(event)
    assert not event.isAccepted() and tab.document.is_open


@pytest.fixture
def extract(monkeypatch):
    """extract(tab, target) runs Extract Pages with that name chosen; returns the
    messages shown."""
    def run(tab, target):
        shown = []
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
        tab.panel.select_pages([0])
        tab.extract_pages()
        return shown
    return run


@pytest.mark.parametrize("where", ["same tab", "other tab", "other window", "other spelling"])
def test_extract_refuses_a_file_that_is_open(qapp, make_pdf, extract, where):
    win = MainWindow()
    path = make_pdf("mine.pdf")
    tab = win.open_path(path)
    target = path
    if where in ("other tab", "other window"):
        target = make_pdf("other.pdf")
        (win if where == "other tab" else win.new_window()).open_path(target)
    elif where == "other spelling":
        target = path.parent / "." / "x" / ".." / path.name
    before = target.resolve().read_bytes()
    shown = extract(tab, target)
    assert len(shown) == 1 and f"{path.name if target is path else target.name} is open" in shown[0]
    assert target.resolve().read_bytes() == before


def test_extract_over_a_file_whose_tab_was_closed(qapp, make_pdf, extract):
    win = MainWindow()
    other = make_pdf("other.pdf")
    win.open_path(other)
    win.close_current_tab()
    tab = win.open_path(make_pdf("mine.pdf"))
    assert extract(tab, other) == []
    assert pymupdf.open(other).page_count == 1


def test_extract_reports_a_failed_write(qapp, make_pdf, extract, tmp_path, monkeypatch):
    tab = MainWindow().open_path(make_pdf("mine.pdf"))
    target = tmp_path / "locked.pdf"
    target.write_bytes(b"keep")
    fail_writes(monkeypatch, target, PermissionError(13, "Access is denied"))
    assert extract(tab, target) == [
        "Couldn't save locked.pdf: it's open in another program or read-only."]
    assert target.read_bytes() == b"keep"
    fail_writes(monkeypatch, target, RuntimeError("code=7: bad xref"))
    assert extract(tab, target) == ["Couldn't save locked.pdf: code=7: bad xref."]


def spelled_differently(path) -> str:
    """The same file under another name: in capitals where case does not matter (Windows),
    through its folder's "." elsewhere (in capitals it would be another file there)."""
    if os.name == "nt":
        return str(path).upper()
    return os.path.join(str(path.parent), ".", path.name)


@pytest.mark.parametrize("where", ["same window", "other window"])
def test_save_as_refuses_a_file_open_in_another_tab(dirty, make_pdf, monkeypatch, where):
    """#33: that tab would go on showing the document just overwritten."""
    win, tab, own = dirty
    target = make_pdf("other.pdf")
    (win if where == "same window" else win.new_window()).open_path(target)
    was, shown = target.read_bytes(), []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a, **k: (spelled_differently(target), ""))
    assert tab.save_as() is False
    assert target.read_bytes() == was and tab.document.is_dirty and tab.document.path == own
    assert len(shown) == 1 and "is open in g-pdf" in shown[0]


def test_save_as_onto_its_own_file_still_works(dirty, monkeypatch):
    _, tab, path = dirty
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    assert tab.save_as() is True
    assert not tab.document.is_dirty and tab.document.path == path
