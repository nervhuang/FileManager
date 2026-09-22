"""改搜尋或改分類要回到第一排。見 docs/spec/checker.md「Web UI」的「判定之後留在原位」。

`draw()` 的第一個參數是「保留捲動位置」的旗標，只有判定完之後才該是真。
但搜尋框與分類選單是 `oninput = draw` 這樣綁的——DOM 事件處理器會被餵進一個
Event 物件，那是真值，於是每一次改搜尋都走了「保留位置」那條路：清單整批換成
另一批，人卻還停在第 20 排的高度，看到的是新結果的中段，完全看不出剛才發生什麼事。

頁面是純字串，不需要 Qt，也不需要起伺服器。
"""
import pytest

from app.checker import webui

pytestmark = pytest.mark.logic


def _page():
    return webui._render_page('tok-en')


@pytest.mark.parametrize('binding', ['"q").oninput', '"cat").onchange'])
def test_filters_never_hand_the_event_object_to_draw(binding):
    """處理器不得直接綁 `draw`：Event 是真值，會被當成「保留捲動位置」。"""
    page = _page()
    index = page.index(binding)
    line = page[index:page.index('\n', index)]
    assert '= draw;' not in line, f'{line.strip()} 會把 Event 當成旗標傳進去'
    assert 'draw()' in line, f'{line.strip()} 要明確地不帶參數呼叫'
