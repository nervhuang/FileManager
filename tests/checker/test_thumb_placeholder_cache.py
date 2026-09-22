"""缺圖的佔位回應要帶 Cache-Control。見 docs/spec/checker.md「縮圖 → 缺圖也要帶快取標頭」。

按「已下載／忽略」會重畫整面牆，卡片的 `<img>` 只帶 `data-src`，等於把視窗內每張圖
重新請求一次。下載成功的那些帶著 max-age=86400，瀏覽器自己擋掉；佔位圖原本不帶任何
標頭，於是每按一次按鈕就重試一輪，每一次都要排一個 0.5 秒的節流名額——名額佔住瀏覽器
對 loopback 僅有的 6 條連線，下一次的 /api/decision 就卡在後面（實測 0.13 秒變 3.1 秒）。

起真的伺服器但不碰網路：資料庫指向 tmp_path，thumbs.fetch 由測試換掉。
"""
import urllib.request

import pytest

from app.checker import store, thumbs, webui

pytestmark = pytest.mark.logic


@pytest.fixture
def server(monkeypatch, tmp_path):
    """一台只對 127.0.0.1 講話的伺服器，資料庫是空的暫存檔。"""
    monkeypatch.setenv('FILEMANAGER_HOME', str(tmp_path))
    ui = webui.WebUI()
    ui.start()
    yield ui
    ui.stop()


def _headers(ui, gid):
    url = ui.url().split('/?')[0] + f'/thumb/{gid}?t={ui.token}'
    with urllib.request.urlopen(url, timeout=10) as response:
        body = response.read()
        return response.headers, body


def _is_placeholder(body):
    return body.startswith(b'GIF89a') and len(body) < 64


def _max_age(headers):
    value = headers.get('Cache-Control') or ''
    assert 'max-age=' in value, f'佔位圖沒帶 Cache-Control：{value!r}'
    return int(value.split('max-age=')[1].split(',')[0])


def _add_finding(tmp_path, gid, thumb_url):
    conn = store.connect()
    conn.execute(
        'INSERT INTO checker_findings (gid, thumb, verdict, found_at) VALUES (?, ?, ?, ?)',
        (gid, thumb_url, 'new', '2026-01-01T00:00:00'))
    conn.commit()
    conn.close()


def test_no_thumb_url_is_cached_for_a_day(server):
    """這筆根本沒有縮圖網址，再問幾次都一樣。"""
    headers, body = _headers(server, 'nosuch')
    assert _is_placeholder(body)
    assert _max_age(headers) == 86400


def test_failed_download_is_cached_for_ten_minutes(server, monkeypatch, tmp_path):
    """下載失敗多半是一時的，值得再試，但不值得每次重畫都試。"""
    _add_finding(tmp_path, '4140403', 'https://s.exhentai.org/t/ab/cd.jpg')
    monkeypatch.setattr(thumbs, 'fetch', lambda *a, **k: None)
    monkeypatch.setattr(thumbs, 'cooling_down', lambda: False)

    headers, body = _headers(server, '4140403')
    assert _is_placeholder(body)
    assert _max_age(headers) == 600


def test_cooldown_placeholder_expires_with_the_cooldown(server, monkeypatch, tmp_path):
    """停手只有 60 秒，佔位圖沒有理由活得比它久——否則一次 429 鎖死整個視窗一整天。"""
    _add_finding(tmp_path, '4140404', 'https://s.exhentai.org/t/ab/ef.jpg')
    monkeypatch.setattr(thumbs, 'fetch', lambda *a, **k: None)
    monkeypatch.setattr(thumbs, 'cooling_down', lambda: True)

    headers, body = _headers(server, '4140404')
    assert _is_placeholder(body)
    assert _max_age(headers) == thumbs.COOLDOWN_SECONDS == 60
