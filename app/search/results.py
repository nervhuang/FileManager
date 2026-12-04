"""搜尋結果的呈現與對帳。不依賴 Qt。"""

import os

_UNITS = (
    (1024 ** 3, 'GB'),
    (1024 ** 2, 'MB'),
    (1024, 'KB'),
)


def format_size(size):
    """把位元組數格式化成人看的大小。

    未滿 1 KB 顯示整數位元組，其餘取一位小數——搜尋結果一次幾百列，
    小數點後兩位只會讓欄位變寬而不會讓人更懂。
    """
    for threshold, unit in _UNITS:
        if size >= threshold:
            return f'{size / threshold:.1f} {unit}'
    return f'{size} B'


def _norm(path):
    return os.path.normcase(os.path.normpath(path))


def stale_rows(paths, changed_dirs=None, exists=os.path.exists):
    """回傳已不存在、該從搜尋結果移除的列號（SRCH-22）。

    `paths[i]` 是第 i 列的完整路徑（None 代表沒有路徑，跳過）。只檢查落在
    `changed_dirs` 底下的列：一個目錄裡的異動不可能讓別處的檔案消失，而每一次
    `exists` 都是一次磁碟讀取——20000 列分散在兩顆硬碟時全查一次要 5–12 秒，
    還是在 GUI 執行緒上。`changed_dirs=None` 代表不知道異動在哪裡，才全部檢查。
    """
    if changed_dirs is None:
        bases = None
    else:
        bases = tuple(d if d.endswith(os.sep) else d + os.sep
                      for d in (_norm(c) for c in changed_dirs if c))
        if not bases:
            return []
    stale = []
    for row, path in enumerate(paths):
        if not path:
            continue
        if bases is not None and not _norm(path).startswith(bases):
            continue
        if not exists(path):
            stale.append(row)
    return stale
