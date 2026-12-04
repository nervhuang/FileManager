"""SRCH-22：存在性對帳只檢查位在異動目錄底下的列。

舊作法對每一列都 os.path.exists，20000 筆分散在兩顆硬碟時一次要 5–12 秒，
改名一個檔案整個程式就卡住。這裡用可注入的 `exists` 記錄被查了哪些路徑。
"""
import pytest

from app.search.results import stale_rows


class _Recorder:
    def __init__(self, missing=()):
        self.missing = {p.lower() for p in missing}
        self.checked = []

    def __call__(self, path):
        self.checked.append(path)
        return path.lower() not in self.missing


PATHS = [
    r'D:\books\a.zip',
    r'D:\books\sub\b.zip',
    r'D:\books2\c.zip',          # 前綴相同但不是子目錄，不可誤中
    r'E:\other\d.zip',
    None,                        # 沒有路徑的列直接跳過
]


@pytest.mark.logic
def test_only_rows_under_changed_dir_are_checked():
    exists = _Recorder()
    stale_rows(PATHS, [r'D:\books'], exists)
    assert exists.checked == [r'D:\books\a.zip', r'D:\books\sub\b.zip']


@pytest.mark.logic
def test_missing_rows_under_changed_dir_are_reported():
    exists = _Recorder(missing=[r'D:\books\a.zip', r'E:\other\d.zip'])
    # E:\other 不在異動範圍內，就算真的不見了也不在這一輪處理。
    assert stale_rows(PATHS, [r'D:\books'], exists) == [0]


@pytest.mark.logic
def test_changed_dir_matching_is_case_and_separator_insensitive():
    exists = _Recorder(missing=[r'D:\books\sub\b.zip'])
    assert stale_rows(PATHS, ['d:/BOOKS/'], exists) == [1]


@pytest.mark.logic
def test_drive_root_as_changed_dir():
    exists = _Recorder()
    stale_rows(PATHS, ['E:\\'], exists)
    assert exists.checked == [r'E:\other\d.zip']


@pytest.mark.logic
def test_unknown_changes_fall_back_to_checking_everything():
    exists = _Recorder(missing=[r'E:\other\d.zip'])
    assert stale_rows(PATHS, None, exists) == [3]
    assert len(exists.checked) == 4


@pytest.mark.logic
def test_empty_changed_dirs_checks_nothing():
    exists = _Recorder()
    assert stale_rows(PATHS, [], exists) == []
    assert exists.checked == []


# ── 外殼接線：監看器回報的目錄要一路傳到對帳 ─────────────────────────────

def _fill_search_model(window, paths):
    from PyQt5.QtGui import QStandardItem
    window.search_model.removeRows(0, window.search_model.rowCount())
    for path in paths:
        item = QStandardItem(path)
        item.setData(path, window.search_model.FILEPATH_ROLE)
        window.search_model.appendRow([item])


def _remaining(window):
    model = window.search_model
    return [model.item(r, 0).data(model.FILEPATH_ROLE) for r in range(model.rowCount())]


@pytest.mark.gui
def test_watcher_change_only_checks_that_dir(main_window, monkeypatch):
    """檔案面板目錄裡改一個檔名，不可去碰其他目錄的搜尋結果。"""
    import app.search.results as results
    exists = _Recorder(missing=[r'D:\books\a.zip', r'E:\other\d.zip'])
    monkeypatch.setattr(results.stale_rows, '__defaults__', (None, exists))
    _fill_search_model(main_window, [p for p in PATHS if p])

    main_window._on_mid_dir_changed(r'D:\books')
    main_window._panel_refresh_timer.stop()
    main_window._do_scheduled_panel_refresh()

    assert exists.checked == [r'D:\books\a.zip', r'D:\books\sub\b.zip']
    assert _remaining(main_window) == [r'D:\books\sub\b.zip', r'D:\books2\c.zip',
                                       r'E:\other\d.zip']
    assert main_window._pending_changed_dirs == set(), '用過的目錄要清掉，不可累積到下一輪'


@pytest.mark.gui
def test_refresh_without_known_dir_still_checks_everything(main_window, monkeypatch):
    """沒有目錄資訊的刷新（來源不明）照舊全部檢查，不可變成什麼都不查。"""
    import app.search.results as results
    exists = _Recorder(missing=[r'E:\other\d.zip'])
    monkeypatch.setattr(results.stale_rows, '__defaults__', (None, exists))
    _fill_search_model(main_window, [p for p in PATHS if p])

    main_window._schedule_panel_refreshes((250,), full_search=False)
    main_window._panel_refresh_timer.stop()
    main_window._do_scheduled_panel_refresh()

    assert len(exists.checked) == 4
    assert r'E:\other\d.zip' not in _remaining(main_window)
