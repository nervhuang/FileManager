"""判定之後只拿掉那一張卡，不重畫整面牆。

見 docs/spec/checker.md「Web UI」的「判定之後只拿掉那一張卡」。

原本每按一次「已下載／忽略」就 `draw()` 一次，代價隨清單長度走：實測「新書」分頁
3996 張卡＝2.6MB 的 innerHTML、約 5.6 萬個 DOM 節點砍掉重建，外加 3996 次 observe()，
而且視窗內每一張圖都被重新請求一次。清單愈長按鈕愈鈍。

頁面是純字串，不需要 Qt，也不需要起伺服器。
"""
import pytest

from app.checker import webui

pytestmark = pytest.mark.logic


def _decide_body():
    """抓出 `decide()` 的函式本體。"""
    page = webui._render_page('tok-en')
    start = page.index('async function decide(')
    return page[start:page.index('\n}', start)]


def test_decide_does_not_redraw_the_whole_wall():
    body = _decide_body()
    assert 'draw(' not in body.replace('drawTabs(', ''), '判定不得整段重畫'


def test_decide_removes_exactly_the_decided_card():
    body = _decide_body()
    assert '.remove()' in body, '要把那一張卡的節點拿掉'
    assert 'getElementById("g" + gid)' in body, '卡片的 id 是 g+gid'


def test_shown_count_follows_without_a_redraw():
    """「顯示 N 筆」是重畫時算出來的，不重畫就得自己減。"""
    page = webui._render_page('tok-en')
    assert 'function setShown(' in page, '計數要有單一的出口'
    assert 'setShown(shown - 1)' in _decide_body(), '拿掉一張就少一筆'


def test_last_card_leaves_the_empty_notice():
    """最後一張被拿掉時，空清單的提示不會有人來補——重畫才會。"""
    assert 'main.innerHTML = EMPTY' in _decide_body(), '減到 0 要補上空清單提示'
    assert 'class="empty"' in webui._render_page('tok-en'), 'EMPTY 就是那段提示'


def test_draw_no_longer_carries_the_keep_flag():
    """只剩「換掉整批內容」這一種重畫，一律回到第一排。"""
    page = webui._render_page('tok-en')
    assert 'function draw(){' in page, 'draw() 不該再有保留捲動位置的旗標'
    assert 'draw(true)' not in page
