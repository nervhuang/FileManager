"""單擊檔名的自動搜尋：延後到雙擊判定時間過後才執行（SRCH-8a）。

自動搜尋在 GUI 執行緒上同步查 Everything，一次會停住幾百毫秒。如果在第一下
放開時就跑，雙擊的第二下會被擋在後面，結果被當成「再點一次已選取的項目」，
檔案沒有開，反而進入改名。延後執行之後，兩次點擊之間不會有任何阻塞；
雙擊時也不必白跑一次搜尋。
"""

from PyQt5.QtCore import QObject, QTimer
from PyQt5.QtWidgets import QApplication


class DeferredClickAction(QObject):
    """排一件「確定只是單擊」之後才做的事；期間發生雙擊就呼叫 `cancel()`。"""

    def __init__(self, parent=None, interval_ms=None):
        super().__init__(parent)
        self._interval_ms = interval_ms     # None 代表用系統的雙擊間隔
        self._action = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fire)

    def schedule(self, action):
        """排入 `action`。前一件還沒執行的會被取代：連點兩個檔案只搜後面那個。"""
        self._action = action
        interval = (self._interval_ms if self._interval_ms is not None
                    else QApplication.doubleClickInterval())
        self._timer.start(interval)

    def cancel(self):
        self._timer.stop()
        self._action = None

    def is_pending(self):
        return self._timer.isActive()

    def _fire(self):
        action, self._action = self._action, None
        if action is not None:
            action()
