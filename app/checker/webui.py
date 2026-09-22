"""更新檢查器的本機 Web UI：縮圖牆、四區塊、標記已下載／忽略。

面板只放摘要，逐本判斷「這本我到底有沒有」要看縮圖與並排的本機檔名，
那需要瀏覽器的排版能力，所以另開一個頁面。

安全邊界（不可放寬）：

* 只綁 `127.0.0.1`，埠號由系統指派，不對外開放。
* 每一個請求都要帶對 token，否則回 403。token 每次啟動重新產生。
* **頁面與 API 永不輸出 cookie 值。** 縮圖由本機快取供應，
  瀏覽器不會、也不需要對站方發出任何請求。
"""

import html
import json
import os
import secrets
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import matcher, store, thumbs

VERDICT_ORDER = (matcher.VERDICT_NEW, matcher.VERDICT_UPGRADE,
                 matcher.VERDICT_MAYBE, matcher.VERDICT_HAVE)
VERDICT_LABEL = {
    matcher.VERDICT_NEW: '🆕 新書',
    matcher.VERDICT_UPGRADE: '⬆️ 版本升級',
    matcher.VERDICT_MAYBE: '❓ 疑似已有',
    matcher.VERDICT_HAVE: '✅ 已有',
}


def safe_gid(raw):
    """把網址裡的 gid 消毒成「查得到、也能當檔名」的樣子。

    gid 會被拿去查資料庫、也會變成縮圖快取的檔名，所以只留英數、底線與連字號：
    句點、斜線、反斜線一律去掉，跳脫目錄與改副檔名都不可能。

    原本的寫法是「只留數字」——那是 exhentai gid 全為數字的年代。第二個來源的
    `wn-377256` 會被它洗成 `377256`，查不到那筆（站方剛好有同號畫廊時還會張冠李戴）。
    """
    return ''.join(ch for ch in (raw or '') if ch.isascii() and (ch.isalnum() or ch in '_-'))


class _Handler(BaseHTTPRequestHandler):
    server_version = 'FileManagerChecker/1.0'

    # ── 基礎 ────────────────────────────────────────────────────────────

    def log_message(self, *args):
        """關掉預設的 stderr 存取紀錄：網址帶著 token，寫進 log 等於外洩。"""

    def _authorized(self, query):
        token = (query.get('t') or [''])[0]
        return secrets.compare_digest(token, self.server.token)

    def _send(self, code, content_type, body, *, extra_headers=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        # 頁面完全自足，不連任何外部主機；順手把瀏覽器也鎖住。
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; img-src 'self' data:; "
                         "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
        self.send_header('Referrer-Policy', 'no-referrer')
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload, code=200):
        self._send(code, 'application/json; charset=utf-8',
                   json.dumps(payload, ensure_ascii=False))

    # ── 路由 ────────────────────────────────────────────────────────────

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if not self._authorized(query):
            self._send(403, 'text/plain; charset=utf-8', '403 需要有效的存取權杖')
            return

        if parsed.path in ('/', '/index.html'):
            self._send(200, 'text/html; charset=utf-8', _render_page(self.server.token))
        elif parsed.path == '/api/findings':
            self._json(self._findings())
        elif parsed.path.startswith('/thumb/'):
            self._thumb(parsed.path[len('/thumb/'):])
        else:
            self._send(404, 'text/plain; charset=utf-8', '404')

    def do_POST(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if not self._authorized(query):
            self._send(403, 'text/plain; charset=utf-8', '403 需要有效的存取權杖')
            return
        if parsed.path != '/api/decision':
            self._send(404, 'text/plain; charset=utf-8', '404')
            return

        length = int(self.headers.get('Content-Length') or 0)
        try:
            payload = json.loads(self.rfile.read(length).decode('utf-8') or '{}')
        except ValueError:
            self._json({'ok': False, 'error': '請求格式錯誤'}, 400)
            return

        gid = str(payload.get('gid') or '')
        state = payload.get('state') or ''
        if not gid:
            self._json({'ok': False, 'error': '缺少 gid'}, 400)
            return
        try:
            with closing(store.connect()) as conn:
                if state == 'clear':
                    store.clear_decision(conn, gid)
                else:
                    store.set_decision(conn, gid, state,
                                       entity_id=payload.get('entity_id'),
                                       title=payload.get('title') or '')
                self._json({'ok': True, 'counts': store.counts(conn)})
        except Exception as exc:
            self._json({'ok': False, 'error': str(exc)}, 500)

    # ── 資料 ────────────────────────────────────────────────────────────

    def _findings(self):
        with closing(store.connect()) as conn:
            items = store.load_findings(conn)
            counts = store.counts(conn)
        for item in items:
            item['label'] = VERDICT_LABEL.get(item['verdict'], item['verdict'])
            item['has_thumb'] = bool(item.get('thumb'))
            item.pop('found_at', None)
        return {'items': items, 'counts': counts,
                'order': list(VERDICT_ORDER), 'labels': VERDICT_LABEL}

    def _thumb(self, gid):
        gid = safe_gid(gid)
        if not gid:
            self._send(404, 'text/plain', '404')
            return
        with closing(store.connect()) as conn:
            row = conn.execute(
                'SELECT thumb FROM checker_findings WHERE gid = ?', (gid,)).fetchone()
        url = row['thumb'] if row else ''
        path = thumbs.fetch(gid, url, self.server.cookie_header) if url else None
        if not path or not os.path.isfile(path):
            self._placeholder(has_url=bool(url))
            return
        try:
            with open(path, 'rb') as handle:
                data = handle.read()
        except OSError:
            self._send(404, 'text/plain', '404')
            return
        self._send(200, thumbs.content_type(path), data,
                   extra_headers={'Cache-Control': 'max-age=86400'})

    # 1×1 透明 GIF。缺圖不該讓版面塌掉，也不值得再往站方要一次。
    _PLACEHOLDER = (b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\x00\x00\x00'
                    b'!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01'
                    b'\x00\x00\x02\x02D\x01\x00;')

    def _placeholder(self, *, has_url):
        """回佔位圖，**一定要帶 `Cache-Control`**。

        沒有標頭的話，每一次重畫都會把視窗內所有缺圖再要一次，而每一次都要排一個
        0.5 秒的節流名額——那些名額佔住瀏覽器對 loopback 僅有的 6 條連線，
        下一次按鈕的 `/api/decision` 只能排在後面（實測 0.13 秒變成 3.1 秒）。

        壽命看「為什麼沒有圖」：沒有網址的再問幾次都一樣；停手期與
        `COOLDOWN_SECONDS` 同一個數，停手一結束就會自己再試，不會被一次 429
        鎖死整個視窗一整天；下載失敗多半是一時的，值得再試，但不值得每次重畫都試。
        """
        if not has_url:
            max_age = 86400
        elif thumbs.cooling_down():
            max_age = int(thumbs.COOLDOWN_SECONDS)
        else:
            max_age = 600
        self._send(200, 'image/gif', self._PLACEHOLDER,
                   extra_headers={'Cache-Control': f'max-age={max_age}'})


class WebUI:
    """本機 Web UI 的生命週期管理。與主視窗同生共死。"""

    def __init__(self):
        self._server = None
        self._thread = None
        self.token = ''

    @property
    def running(self):
        return self._server is not None

    def start(self, cookie_header=None):
        """啟動伺服器，回傳基底網址。已啟動時直接回傳現有網址。"""
        if self._server is not None:
            return self.url()

        self.token = secrets.token_urlsafe(24)
        # 埠號交給系統指派（port 0）：寫死埠號會在被別的程式佔用時直接啟動失敗。
        server = ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
        server.token = self.token
        server.cookie_header = cookie_header
        server.daemon_threads = True

        self._server = server
        self._thread = threading.Thread(target=server.serve_forever,
                                        name='checker-webui', daemon=True)
        self._thread.start()
        return self.url()

    def url(self, gid=''):
        if self._server is None:
            return ''
        host, port = self._server.server_address[:2]
        base = f'http://{host}:{port}/?t={self.token}'
        return f'{base}#g{gid}' if gid else base

    def stop(self):
        if self._server is None:
            return
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception:
            pass
        if self._thread is not None:
            self._thread.join(timeout=3)
        self._server = None
        self._thread = None
        self.token = ''


_PAGE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'page.html')


def _read_page():
    """頁面模板放在同目錄的 page.html，跟著這個模組走。

    找不到就讓例外帶著路徑炸出來，不做降級備援：那只會變成「新版面沒生效」
    這種難認的症狀，而不是一個指得出打包漏收的錯誤。打包指令必須收這個檔
    （scripts/build_nuitka.ps1、BUILD.md、FileManager.spec），
    tests/checker/test_page_asset_is_packaged.py 負責擋住漏收。
    """
    with open(_PAGE_PATH, encoding='utf-8') as handle:
        return handle.read()


def _render_page(token):
    """整頁自足：CSS 與 JS 全部內嵌，不引用任何外部主機。"""
    return _read_page().replace('__TOKEN__', html.escape(token, quote=True))
