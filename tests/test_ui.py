import os

import pytest
from PySide6.QtCore import QElapsedTimer

from dockerdeck.delete_dialog import DeleteDialog
from dockerdeck.mainwindow import MainWindow
from dockerdeck.sim import SimExecutor


@pytest.fixture
def win(app):
    sim = SimExecutor(delay_ms=1)
    w = MainWindow(sim)
    w.timer.stop()
    w.sim = sim
    w.show()
    wait(app, lambda: len(w.controller.containers) == 4)
    yield w
    wait(app, lambda: not w.controller.busy)
    w.close()
    sim.close()


def wait(app, cond, ms=3000):
    t = QElapsedTimer(); t.start()
    while not cond() and t.elapsed() < ms:
        app.processEvents()
    assert cond()


def idle(app, win):
    c = win.controller
    wait(app, lambda: not c.busy and not c._refreshing)


def get(win, name):
    return next((c for c in win.controller.containers if c.name == name), None)


def log(win):
    return win.stack.widget(0).console.log.toPlainText()


def test_list_and_filter(app, win):
    page = win.stack.widget(0)
    assert page.table.rowCount() == 4 and page.count.text() == "2 running · 2 stopped"
    page.filter.buttons[1].click(); page.filter.currentChanged.emit(1)
    assert [c.name for c in page.rows] == ["db", "web"]


def test_start_stop_autostart_show_the_command(app, win):
    win.controller.start(get(win, "cache")); idle(app, win)
    assert get(win, "cache").running and "$ docker start cache" in log(win)
    win.controller.stop(get(win, "cache")); idle(app, win)
    assert not get(win, "cache").running and "$ docker stop cache" in log(win)
    win.controller.set_autostart(get(win, "cache"), True); idle(app, win)
    assert get(win, "cache").restart == "always" and "$ docker update --restart=always cache" in log(win)


def test_one_operation_at_a_time(app, win):
    c = get(win, "cache")
    assert win.controller.run_steps([["docker", "start", "cache"]], "ok")
    assert not win.controller.run_steps([["docker", "stop", c.name]], "ok")
    assert not win.close()                               # the window stays open while a command runs


def test_dialog_ticks_nothing_dangerous_by_default(app, win):
    d = DeleteDialog(get(win, "web"), win.controller.containers, True)
    assert d.choices() == (False, [], [])
    assert d.cancel.isDefault() and not d.confirm.isDefault()
    assert "rm -rf" not in d.preview.toPlainText()
    d.folder_boxes[0][0].setChecked(True)
    assert "rm -rf" in d.preview.toPlainText()
    shared = DeleteDialog(get(win, "db"), win.controller.containers, True)
    assert not shared.volume_boxes[0][0].isEnabled()


def test_remote_daemon_never_offers_folders(app, win):
    d = DeleteDialog(get(win, "web"), win.controller.containers, False)
    assert not d.folder_boxes[0][0].isEnabled()


def test_delete_cleans_ticked_folder(app, win):
    web = get(win, "web")
    folder = web.mounts[0].source
    win.controller.delete(web, False, [], [folder])
    wait(app, lambda: get(win, "web") is None); idle(app, win)
    assert not os.path.exists(folder)
    assert "$ docker stop web" in log(win) and "$ rm -rf" in log(win)


def test_delete_keeps_shared_volume(app, win):
    win.controller.delete(get(win, "db"), False, ["pgdata"], [])
    wait(app, lambda: get(win, "db") is None); idle(app, win)
    assert "pgdata" in win.sim.volumes and "volume rm" not in log(win)


def test_failed_command_stops_the_chain(app, win):
    win.controller.run_steps([["docker", "start", "nope"], ["docker", "start", "cache"]], "ok"); idle(app, win)
    assert "[exit code 1]" in log(win) and "$ docker start cache" not in log(win)


def test_configuration_entry_in_the_sidebar(app, win):
    b = win.nav_group.button(1)
    assert b.text() == "Configuration" and not b.icon().isNull()
    assert b.fontMetrics().horizontalAdvance(b.text()) <= b.width() - 7        # padding + left border: not clipped
