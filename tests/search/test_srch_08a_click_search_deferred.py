"""SRCH-8a：檔案面板單擊的自動搜尋延後到雙擊判定時間過後，雙擊就取消。

舊作法在第一下放開時就同步查 Everything（實測 55–732 毫秒），雙擊的第二下
被擋在後面，變成「再點一次已選取的項目」而進入改名，檔案沒有開。
"""
import os

import pytest
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from app.search.click_search import DeferredClickAction

pytestmark = pytest.mark.gui

FILE_NAME = '(C80) [サークル (作者)] 作品.zip'


@pytest.fixture
def file_index(main_window, tmp_path):
    folder = tmp_path / 'books'
    folder.mkdir()
    (folder / FILE_NAME).write_bytes(b'')
    QTest.qWait(300)            # 讓啟動時的分頁還原先跑完，免得蓋掉導覽
    main_window._navigate_to_path(str(folder))
    view = main_window.listView
    for _ in range(100):
        if main_window.file_proxy.rowCount(view.rootIndex()) == 1:
            break
        QTest.qWait(20)
    return main_window.file_proxy.index(0, 0, view.rootIndex())


@pytest.fixture
def searches(main_window, monkeypatch):
    calls = []
    monkeypatch.setattr(main_window, 'execute_search_command', calls.append)
    monkeypatch.setattr(os, 'startfile', lambda path: None, raising=False)
    return calls


def _click(window, index):
    window._listview_mouse_pressed = True    # eventFilter 在真的按下時設的旗標
    window.on_listView_clicked(index)


def test_click_does_not_search_synchronously(main_window, file_index, searches):
    _click(main_window, file_index)
    assert searches == [], '單擊放開當下就搜尋，雙擊的第二下會被擋在後面'


def test_click_searches_after_double_click_interval(main_window, file_index, searches):
    _click(main_window, file_index)
    QTest.qWait(QApplication.doubleClickInterval() + 150)
    assert len(searches) == 1, '單擊確定之後還是要搜尋'


def test_double_click_cancels_pending_search(main_window, file_index, searches):
    _click(main_window, file_index)
    main_window.on_listView_doubleClicked(file_index)
    QTest.qWait(QApplication.doubleClickInterval() + 150)
    assert searches == [], '雙擊是要開檔，不該再跑那次搜尋'


def test_later_click_replaces_pending_one(qapp):
    done = []
    deferred = DeferredClickAction(interval_ms=50)
    deferred.schedule(lambda: done.append('first'))
    deferred.schedule(lambda: done.append('second'))
    QTest.qWait(150)
    assert done == ['second']
    assert not deferred.is_pending()
