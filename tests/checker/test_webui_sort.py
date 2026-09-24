"""Web UI 可選依時間或書名排序。見 docs/spec/checker.md「Web UI」的「排序」。

排序函式是頁面裡的純 JS，拿出來丟給 node 跑；找不到 node 就跳過那一支，
字串層面的檢查照跑。頁面是純字串，不需要 Qt，也不需要起伺服器。
"""
import json
import shutil
import subprocess

import pytest

from app.checker import webui

pytestmark = pytest.mark.logic


def _page():
    return webui._render_page('tok-en')


def _sort_source():
    page = _page()
    start = page.index('const byName =')
    end = page.index('\n}', page.index('function sortRows(')) + 2
    return page[start:end]


def _run_sort(rows, key):
    node = shutil.which('node')
    if not node:
        pytest.skip('沒有 node，無法執行頁面裡的 JS')
    script = (_sort_source()
              + f'\nprocess.stdout.write(JSON.stringify(sortRows({json.dumps(rows)}, '
              + f'{json.dumps(key)}).map(r => r.gid)));')
    out = subprocess.run([node, '-e', script], capture_output=True,
                         encoding='utf-8', check=True).stdout
    return json.loads(out)


ROWS = [
    {'gid': 'a', 'title_jpn': 'ほげ 第10話', 'posted': 300},
    {'gid': 'b', 'title_jpn': '', 'title': 'Alpha', 'posted': 100},
    {'gid': 'c', 'title_jpn': 'ほげ 第2話', 'posted': 200},
    {'gid': 'd', 'title': 'beta', 'posted': None},
]


def test_page_has_sort_selector_with_both_keys():
    page = _page()
    assert 'id="sort"' in page
    for key in ('time', 'time_asc', 'name'):
        assert f'value="{key}"' in page


def test_draw_applies_the_selected_sort():
    page = _page()
    body = page[page.index('function draw()'):]
    body = body[:body.index('\n}')]
    assert 'sortRows(rows, document.getElementById("sort").value)' in body


def test_sort_change_redraws_without_passing_the_event():
    """與搜尋框同一個坑：直接綁 draw 會把 Event 當參數傳進去。"""
    page = _page()
    assert 'sortSel.onchange = draw' not in page


def test_time_sort_is_newest_first():
    assert _run_sort(ROWS, 'time') == ['a', 'c', 'b', 'd']


def test_time_asc_sort_is_oldest_first():
    assert _run_sort(ROWS, 'time_asc') == ['d', 'b', 'c', 'a']


def test_name_sort_uses_displayed_title_and_numeric_order():
    order = _run_sort(ROWS, 'name')
    assert order.index('b') < order.index('d'), '不分大小寫：Alpha 在 beta 前'
    assert order.index('c') < order.index('a'), '第2話 在 第10話 前'
