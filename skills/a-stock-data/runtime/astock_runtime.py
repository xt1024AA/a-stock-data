# -*- coding: utf-8 -*-
"""a-stock-data 运行时 —— 由 scripts/build_runtime.py 从 SKILL.md 生成，请勿手改。

生成源：SKILL.md（sha256 71d97dd1ddbcf75a…）
生成物：skills/a-stock-data/runtime/astock_runtime.py
重新生成：python scripts/build_runtime.py

为什么是生成而不是手抄：87 个端点的实现在 SKILL.md 里，手抄必然漂移。
本文件由 scripts/check_parity.py 守护，与 SKILL.md 不一致时构建失败。
"""

import functools
import sys as _sys
import types as _types


def _install_soft_stubs() -> list:
    """给缺失的可选依赖装 stub，返回被 stub 掉的模块名。

    mootdx 会要求 httpx<0.26，而宿主 litellm/mcp 需要 httpx>=0.27——
    两者不可兼得，所以 mootdx 一律当可选：装了就用，没装就 stub。
    baostock / stockstats 同理（只有部分端点用得上）。
    """
    import importlib.util

    stubbed = []
    for _name in ('mootdx', 'baostock', 'stockstats'):
        try:
            if importlib.util.find_spec(_name) is not None:
                continue
        except (ImportError, ValueError):
            pass
        _mod = _types.ModuleType(_name)
        if _name == "mootdx":
            _q = _types.ModuleType("mootdx.quotes")
            _q.Quotes = None
            _mod.quotes = _q
            _sys.modules["mootdx.quotes"] = _q
        if _name == "baostock":
            _mod.login = lambda *a, **k: None
            _mod.logout = lambda *a, **k: None
        _sys.modules[_name] = _mod
        stubbed.append(_name)
    return stubbed


SOFT_STUBS = _install_soft_stubs()

# ---- SKILL.md block 0 (in 87 行 → out 73 行) ----
import socket
from mootdx.quotes import Quotes
_TDX_SERVERS = [('119.97.185.59', 7709), ('124.70.133.119', 7709), ('116.205.183.150', 7709), ('123.60.73.44', 7709), ('116.205.163.254', 7709), ('121.36.225.169', 7709), ('123.60.70.228', 7709), ('124.71.9.153', 7709), ('110.41.147.114', 7709), ('124.71.187.122', 7709)]

def _probe(ip, port, timeout=2.0):
    """TCP 握手探测（快速粗筛）。注意：握手成功 ≠ 能取数，必须再经 _validate 验活。"""
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except Exception:
        return False

def _validate(client, market: str='std', check: str='bars') -> bool:
    """真实取数验活：坏服务器可 TCP 握手通过却回 2 字节空 body → 静默空表。用一次真实请求兜底。

    check='bars'   ：用 K 线请求验活（§1.7 行情类调用）；
    check='finance'：财务快照、F10 类别表里的「最新提示」及其正文都要取到才算活（§6.1 财务 / §6.2、§7.2 F10 调用），
                     只验财务会选中「财务正常、F10 为空」的服务器，F10 随后静默给空文本；
                     只看类别表非空，又会放过只回别的类别或畸形对象的服务器。
    两者要分开：2026-09 起通达信公开服务器的行情类命令（bars / quotes / transaction）普遍返回空表，
    而 finance / F10「最新提示」/ 除权除息仍正常（#52）。财务类调用若仍用 K 线验活，会被误判成「全部不可达」。
    验活样本 '000001' 是 A 股代码，只对 market='std' 有意义。其它市场（如扩展行情 'ext'）
    用它必然取不到数，会把所有正常服务器都判死、误报「全部不可达」，故非 std 时跳过验活。
    """
    if market != 'std':
        return True
    try:
        if check == 'finance':
            cats = client.F10C(symbol='000001')
            if not any((isinstance(c, dict) and c.get('name') == '最新提示' for c in cats)):
                return False
            text = client.F10(symbol='000001', name='最新提示')
            if not isinstance(text, str) or not text.strip():
                return False
            df = client.finance(symbol='000001')
        else:
            df = client.bars(symbol='000001', frequency=9, offset=1)
        return df is not None and (not df.empty)
    except Exception:
        return False

def tdx_client(market='std', check='bars'):
    """
    创建 mootdx 客户端，规避 0.11.x BESTIP.HQ 空串 bug + 坏服务器静默空表（#43）。
    check: 'bars'（默认，K 线 / 盘口 / 逐笔）或 'finance'（财务快照 / F10），决定用哪类请求验活（#52）。
    每个候选都必须「真实取数验活」通过才采用（_probe TCP 握手是假阳性来源）：
      1) 顺序探测 _TDX_SERVERS，对 probe 通过者再 _validate 真实取数，取第一个验活成功的；
      2) 全部失败 → 回退 mootdx 自带 bestip 测速选优（同样验活）；
      3) 再回退裸 factory（老用户 config 已有可用 BESTIP 时成立）；
      4) 仍失败 → 抛 RuntimeError，明确报错而非静默返回空表 / 崩溃。
    """
    if check not in ('bars', 'finance'):
        raise ValueError("check 只能是 'bars' 或 'finance'")
    for ip, port in _TDX_SERVERS:
        if not _probe(ip, port):
            continue
        try:
            c = Quotes.factory(market=market, server=(ip, port))
            if _validate(c, market, check):
                return c
        except Exception:
            continue
    for kwargs in ({'bestip': True}, {}):
        try:
            c = Quotes.factory(market=market, **kwargs)
            if _validate(c, market, check):
                return c
        except Exception:
            continue
    hint = '海外网络通常全部超时（TCP 7709），请走国内代理或更新 _TDX_SERVERS 列表。'
    if check == 'bars':
        hint += "若国内网络也如此：2026-09 起通达信公开服务器的 K 线 / 盘口 / 逐笔命令普遍返回空（#52），K 线改用 §1.2 tencent_kline()（日周月 + 1~60 分钟）或 §1.3 tdx_daily_package()（全市场当日日线含成交额），逐笔改用 §1.4 tencent_ticks()（当日）；财务与 F10 用 tdx_client(check='finance') 仍可取。"
    raise RuntimeError('所有 mootdx 服务器均无法取到数据（TCP 可达但返回空 / 被 reset）。' + hint)

# ---- SKILL.md block 1 (in 23 行 → out 20 行) ----
SH_INDEX = {'000300', '000905', '000016', '000688', '000852', '000010'}

def get_prefix(code: str) -> str:
    """6位代码 → 市场前缀（sh/sz/bj）。支持显式前缀/后缀（sh000016 / 000016.SH）透传以解决歧义。"""
    c = code.lower().strip()
    if c.endswith(('.sh', '.sz', '.bj')):
        return c[-2:]
    if c.endswith(('.xshg', '.xshe')):
        return 'sh' if c.endswith('.xshg') else 'sz'
    if c.startswith(('sh', 'sz', 'bj')):
        return c[:2]
    if c.startswith('92'):
        return 'bj'
    if c.startswith(('5', '6', '9')):
        return 'sh'
    if c.startswith(('4', '8')):
        return 'bj'
    if c in SH_INDEX:
        return 'sh'
    return 'sz'

# ---- SKILL.md block 2 (in 110 行 → out 67 行) ----
import re
_TICKER_RE = re.compile('^(?:(sh|sz|bj)(\\d{6})|(\\d{6})(?:\\.(sh|sz|bj|xshg|xshe))?)$', re.IGNORECASE)
_JQ_SUFFIX = {'xshg': 'sh', 'xshe': 'sz'}

def _natural_market(digits: str) -> str:
    """6 位码的自然归属市场。仅用于校验显式前缀是否自相矛盾。
    注意 000xxx 是沪指数/深个股共用的歧义段，由调用处单独处理，不走这里。"""
    if digits.startswith(('4', '8', '92')):
        return 'bj'
    if digits[0] in ('5', '6', '9'):
        return 'sh'
    return 'sz'

def norm_ticker(code: str, stock_only: bool=False) -> str:
    """任意受支持写法 → 纯 6 位数字代码。

    支持 600519 / SH600519 / sh600519 / 600519.SH / BJ920982 等。
    stock_only=True：个股专用接口（研报、一致预期等）传这个，会拒绝显式指数写法。
    ⚠️ 不匹配时**抛 ValueError，绝不静默返回空串或猜一个代码**——
    否则调用方会把「代码格式写错」误读成「这只票没有数据」，
    或者更糟：拿到另一只股票的数据还以为是对的。
    """
    raw = str(code).strip()
    m = _TICKER_RE.match(raw)
    if not m:
        raise ValueError(f'无法把 {code!r} 解析为 6 位股票代码；支持格式：600519 / SH600519 / sh600519 / 600519.SH / 600519.XSHG（聚宽）（前缀与后缀二选一，不能同时写）')
    digits = m.group(2) or m.group(3)
    market = (m.group(1) or m.group(4) or '').lower()
    market = _JQ_SUFFIX.get(market, market)
    if market:
        if digits.startswith('000'):
            if market == 'bj':
                raise ValueError(f'{code!r} 市场标识与号段矛盾：000xxx 不属北交所。')
            if stock_only and market == 'sh':
                raise ValueError(f'{code!r} 指向沪市指数而非个股（沪市无 000xxx 个股），本接口只服务个股。要查同号段的深市个股请显式传 sz{digits}。')
        else:
            nat = _natural_market(digits)
            if market != nat:
                raise ValueError(f'{code!r} 的市场标识与号段矛盾：{digits} 属 {nat} 市，而不是 {market} 市。（改用 {nat}{digits} 或去掉市场标识）')
    return digits

def em_market_code(code: str) -> int:
    """东财 secid 的市场号：**沪=1，深/北=0**（V3.7.0 新增 · #46）。

    ⚠️ 绝不要用 `code.startswith("6")` 判市场 —— 那会把**沪市 ETF（51x）**、
    **科创板 ETF（588x）**、**沪 B 股（900x）** 全部错判成深市，接口返回 `data: null`。
    2026-08-19 实测：510300 / 588000 / 600519 / 688112 / 900901 → m=1；
    300750 / 159915 / 920982 / 832982 → m=0（北交所与深市共用 m=0）。
    """
    return 1 if get_prefix(code) == 'sh' else 0

def em_secid(code: str) -> str:
    """东财 push2/push2his 的 secid，如 `1.600519` / `0.300750`。"""
    return f'{em_market_code(code)}.{norm_ticker(code)}'

def to_joinquant(code: str) -> str:
    """任意受支持写法 → 聚宽代码，如 `600519.XSHG` / `000001.XSHE`（#55）。

    000 段歧义码按 get_prefix() 的规则走：`to_joinquant("sh000001")` → `000001.XSHG`（上证指数），
    `to_joinquant("000001")` → `000001.XSHE`（平安银行）。反方向（聚宽 → 本 Skill）用
    `get_prefix(c) + norm_ticker(c)` 得到 `sh000001` 这类显式前缀写法，再传给各端点。
    北交所：聚宽公开文档与 jqdatasdk 源码（2026-09-20 查）只有 .XSHG / .XSHE，没查到北交所后缀，抛 ValueError 不猜。
    """
    digits, market = (norm_ticker(code), get_prefix(code))
    if market == 'bj':
        raise ValueError(f'{code!r} 是北交所证券；聚宽公开文档未给出北交所后缀，不做转换')
    return f"{digits}.{('XSHG' if market == 'sh' else 'XSHE')}"

# ---- SKILL.md block 3 (in 63 行 → out 33 行) ----
import threading
import time
import random
import requests
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
DATACENTER_URL = 'https://datacenter-web.eastmoney.com/api/data/v1/get'
EM_SESSION = requests.Session()
from typing import Optional
EM_MIN_INTERVAL = 1.0
_em_last_call = [0.0]
_em_lock = threading.Lock()

def em_get(url: str, params: Optional[dict]=None, headers: Optional[dict]=None, timeout: int=15, **kwargs):
    """东财统一请求入口：自动节流 + 复用 session + 默认 UA。
    所有 eastmoney.com 接口都应通过它请求，避免高频被封 IP。
    整个请求期间占着锁：不要传 stream=True，也不要在 hooks 回调里再调 em_get（会卡死）。"""
    with _em_lock:
        wait = EM_MIN_INTERVAL - (time.time() - _em_last_call[0])
        if wait > 0:
            time.sleep(wait + random.uniform(0.1, 0.5))
        try:
            return EM_SESSION.get(url, params=params, headers=headers, timeout=timeout, **kwargs)
        finally:
            _em_last_call[0] = time.time()

def eastmoney_datacenter(report_name: str, columns: str='ALL', filter_str: str='', page_size: int=50, sort_columns: str='', sort_types: str='-1') -> list[dict]:
    """东财数据中心统一查询 — 龙虎榜/解禁/融资融券/大宗交易/股东户数/分红 共用（已内置限流）"""
    params = {'reportName': report_name, 'columns': columns, 'filter': filter_str, 'pageNumber': '1', 'pageSize': str(page_size), 'sortColumns': sort_columns, 'sortTypes': sort_types, 'source': 'WEB', 'client': 'WEB'}
    r = em_get(DATACENTER_URL, params=params, timeout=15)
    d = r.json()
    if d.get('result') and d['result'].get('data'):
        return d['result']['data']
    return []

# ---- SKILL.md block 4 (in 233 行 → out 189 行) ----
import functools
import math
import re
from datetime import date as _date_cls, datetime, timezone
import pandas as pd
import requests
V39_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
V39_RETRY_SESSION = requests.Session()

def _v39_http(url, params=None, data=None, headers=None, method='GET', timeout=(10, 40), allow_status=(), allow_redirects=True, session=None):
    """非东财的 HTTP 请求：带浏览器 UA。网络错误、非 2xx 一律抛 RuntimeError（不把错误页当数据）；
    allow_status 里的状态码（源用 404 表示「当天没发布」时）原样返回，由调用方判断。
    session：传 V39_RETRY_SESSION 复用连接并自动重试（哪些情况重试见它的定义）；不传每次新建连接、不重试。"""
    merged = {'User-Agent': V39_UA}
    merged.update(headers or {})
    try:
        response = (session or requests).request(method, url, params=params, data=data, headers=merged, timeout=timeout, allow_redirects=allow_redirects)
        if response.status_code not in allow_status:
            response.raise_for_status()
    except requests.RequestException as exc:
        raise RuntimeError(f'请求 {url} 失败: {type(exc).__name__}: {exc}') from exc
    return response

def _v39_json(response):
    """解析 JSON；不是 JSON 抛 RuntimeError。json 的解析错误是 ValueError 的子类，
    不转换会被调用方当成「确实没有数据」。"""
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError(f"{getattr(response, 'url', '')} 返回的不是 JSON，可能是错误页") from exc

def _v39_date(value):
    """'2026-09-18' / '20260918' / date 对象 → '2026-09-18'；其他写法抛 ValueError。"""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, _date_cls):
        return value.isoformat()
    text = str(value).strip()
    fmt = '%Y%m%d' if re.fullmatch('[0-9]{8}', text) else '%Y-%m-%d'
    return datetime.strptime(text, fmt).date().isoformat()

def _v39_src_date(value):
    """来源返回的日期 → 'YYYY-MM-DD'；认不出抛 RuntimeError（源格式变了，不是参数写错）。"""
    try:
        return _v39_date(value)
    except ValueError as exc:
        raise RuntimeError(f'来源返回了无法识别的日期 {value!r}') from exc

def _v39_num(value):
    """'1,234.50' → 1234.5；空串 / '-' / '--' / None → None；其他非数字抛 RuntimeError
    （来源给了认不出的值是「源的格式变了」，不能和参数错误的 ValueError 混在一起）。
    JSON 布尔值同样抛错：float(True)=1.0 会把格式错误静默写成价格 / 成交量。"""
    if value is None:
        return None
    if isinstance(value, bool):
        raise RuntimeError(f'来源在数值字段给了布尔值 {value!r}')
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (not math.isfinite(value)):
            return None
        return float(value)
    text = str(value).replace(',', '').strip()
    if text in ('', '-', '--', 'None', 'null'):
        return None
    try:
        number = float(text)
    except ValueError as exc:
        raise RuntimeError(f'来源返回了无法识别的数值 {value!r}') from exc
    return number if math.isfinite(number) else None

def _v39_rows(value, what):
    """来源里可能整段缺失的行列表：字段没有（None）按空处理，其余必须是对象列表。
    写成 `value or []` 会把 {} / '' / 0 这类结构改变也当成空表，静默丢掉整段数据。"""
    if value is None:
        return []
    if not isinstance(value, list) or not all((isinstance(row, dict) for row in value)):
        raise RuntimeError(f'{what} 应为对象列表，实际是 {type(value).__name__}: {str(value)[:120]}')
    return value

def _v39_labels(value, what):
    """来源的标签数组（频道名之类）：None 按空处理，其余必须是字符串列表。
    直接 `value or []` 再 join，来源把数组改成字符串时会被拆成单字（'ab' → 'a,b'）。"""
    if value is None:
        return []
    if not isinstance(value, list) or not all((isinstance(x, str) for x in value)):
        raise RuntimeError(f'{what} 应为字符串列表，实际是 {type(value).__name__}: {str(value)[:120]}')
    return value

def _v39_req_num(value, what):
    """必填数值（价格、成交量）：在 _v39_num 之上，空值 / NaN / inf 也抛 RuntimeError，不能当缺失放过。"""
    number = _v39_num(value)
    if number is None:
        raise RuntimeError(f'来源的 {what} 为空或不是有限数值: {value!r}')
    return number

def _v39_contract(func):
    """统一异常契约：来源行缺字段时 row["X"] 会漏出 KeyError，调用方按「参数错 / 没数据」处理就会
    把「来源格式变了」当成正常情况。这里把它转成带函数名和字段名的 RuntimeError。
    （函数内所有按用户参数取字典的地方都先校验过参数，不会走到这里。）"""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except KeyError as exc:
            raise RuntimeError(f'{func.__name__}: 来源数据缺少字段 {exc}，格式可能已变') from exc
    return wrapper

def _v39_count(value, what):
    """来源自报的页数 / 条数 → 非负 int。只认 int 或纯数字串；bool 抛错（int(True)=1 会让
    「只返回 1 条」通过完整性核对），其他写法也抛 RuntimeError。"""
    text = str(value).strip() if isinstance(value, (int, str)) and (not isinstance(value, bool)) else ''
    if not re.fullmatch('[0-9]+', text):
        raise RuntimeError(f'{what} 不是非负整数: {value!r}')
    return int(text)

def _v39_frame(rows, source, url, columns=None):
    """统一出表：附 source / source_url / fetched_at。rows 为空时返回带列名的空表，
    是否允许为空由调用方判断（「确实没有」与「接口坏了」要分开处理）。"""
    frame = pd.DataFrame(rows, columns=columns)
    frame['source'] = source
    frame['source_url'] = url
    frame['fetched_at'] = datetime.now(timezone.utc).isoformat()
    return frame

def _em_datacenter_strict(report_name, filter_str='', sort_columns='', sort_types='', page_size=500, max_rows=5000, columns='ALL', extra=None):
    """东财 datacenter 严格版：code=0 取数据；第 1 页就 9201(返回数据为空) → []；其他错误码直接抛。

    与旧 eastmoney_datacenter() 的区别：后者把任何失败都变成 []，调用方分不清
    「这只票确实没有」和「参数写错/被风控」。sortTypes 个数必须与 sortColumns 一致，
    否则东财返回 9501「排序字段和顺序数量不一致」。
    翻页中途失败（第 2 页起 9201、空页、非末页不满页、缺 pages / count、总页数或总条数变了、
    最终条数与 count 不符）抛 RuntimeError，不把部分结果当完整结果返回。
    payload / result 不是对象、data 不是由对象组成的列表，同样抛 RuntimeError。
    只有「第 1 页、pages=1、data 为空」才算确实没有数据。
    max_rows 只在来源自报总数 count > max_rows 时提前截断；count 不超过上限的，一律走完分页并核对总数。
    """
    n_cols = len([c for c in sort_columns.split(',') if c]) if sort_columns else 0
    n_types = len([t for t in sort_types.split(',') if t]) if sort_types else 0
    if n_cols != n_types:
        raise ValueError(f'sortColumns({n_cols}) 与 sortTypes({n_types}) 个数不一致')
    rows, page, first = ([], 1, None)
    while True:
        params = {'reportName': report_name, 'columns': columns, 'filter': filter_str, 'pageNumber': str(page), 'pageSize': str(page_size), 'sortColumns': sort_columns, 'sortTypes': sort_types, 'source': 'WEB', 'client': 'WEB'}
        params.update(extra or {})
        try:
            response = em_get(DATACENTER_URL, params=params, timeout=20)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise RuntimeError(f'东财 {report_name} 请求失败: {type(exc).__name__}: {exc}') from exc
        payload = _v39_json(response)
        if not isinstance(payload, dict):
            raise RuntimeError(f'东财 {report_name} 返回的不是 JSON 对象: {str(payload)[:100]}')
        if payload.get('code') == 9201:
            if page == 1:
                return []
            raise RuntimeError(f'东财 {report_name} 第 {page} 页返回「数据为空」，前面已取 {len(rows)} 条，结果不完整')
        if payload.get('code') != 0 or not payload.get('result'):
            raise RuntimeError(f"东财 {report_name} 返回错误: {payload.get('code')} {payload.get('message')}")
        result = payload['result']
        if not isinstance(result, dict):
            raise RuntimeError(f'东财 {report_name} 的 result 不是对象: {str(result)[:100]}')
        pages, count, data = (result.get('pages'), result.get('count'), result.get('data'))
        if data is None:
            data = []
        if not isinstance(data, list) or not all((isinstance(r, dict) for r in data)):
            raise RuntimeError(f'东财 {report_name} 第 {page} 页的 data 不是由对象组成的列表，格式可能已变')
        if any((isinstance(v, bool) or not isinstance(v, int) for v in (pages, count))) or pages < 1 or count < 0:
            raise RuntimeError(f'东财 {report_name} 缺少分页信息（pages={pages!r}, count={count!r}）')
        if first is None:
            first = (pages, count)
        elif (pages, count) != first:
            raise RuntimeError(f'东财 {report_name} 翻页时总页数 / 总条数从 {first} 变成 {(pages, count)}，结果可能错位，请重试')
        if not data and (page > 1 or pages > 1):
            raise RuntimeError(f'东财 {report_name} 第 {page}/{pages} 页是空的，结果不完整')
        if page < pages and len(data) != int(page_size):
            raise RuntimeError(f'东财 {report_name} 第 {page}/{pages} 页只有 {len(data)} 条（非末页应为 {page_size} 条），结果不完整')
        rows.extend(data)
        if len(rows) >= max_rows and count > max_rows:
            return rows[:max_rows]
        if page >= pages:
            if len(rows) != count:
                raise RuntimeError(f'东财 {report_name} 翻页后 {len(rows)} 条，与总数 {count} 不符')
            return rows
        page += 1

def _em_day(value):
    """东财日期串 '2026-09-18 00:00:00' → '2026-09-18'；空值 → None；认不出的写法抛 RuntimeError
    （只截前 10 个字符会把 '2026/09/18' 原样放行，再拿去和日期串比较就会比错）。"""
    return _v39_src_date(str(value)[:10]) if value else None

# ---- SKILL.md block 5 (in 90 行 → out 49 行) ----
import urllib.request

def tencent_quote(codes: list[str]) -> dict[str, dict]:
    """
    批量拉取腾讯财经实时行情。
    codes: ["688017", "300476", "002463"]
    也支持指数: ["000001", "000300", "399006"]
    也支持ETF: ["510050", "510300"]
    返回: {code: {name, price, pe_ttm, pb, mcap, ...}}
    """
    SH_INDEX = {'000300', '000905', '000016', '000688', '000852', '000010'}
    prefixed = []
    key_of = {}
    for c in codes:
        low = c.lower()
        if low.startswith(('sh', 'sz', 'bj')):
            p = low
        elif c.startswith('92'):
            p = f'bj{c}'
        elif c in SH_INDEX or c.startswith(('5', '6', '9')):
            p = f'sh{c}'
        elif c.startswith(('4', '8')):
            p = f'bj{c}'
        else:
            p = f'sz{c}'
        prefixed.append(p)
        key_of[p] = c
    url = 'https://qt.gtimg.cn/q=' + ','.join(prefixed)
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'Mozilla/5.0')
    resp = urllib.request.urlopen(req, timeout=10)
    data = resp.read().decode('gbk')
    result = {}
    for line in data.strip().split(';'):
        if not line.strip() or '=' not in line or '"' not in line:
            continue
        key = line.split('=')[0].split('_')[-1]
        vals = line.split('"')[1].split('~')
        if len(vals) < 53:
            continue
        code = key_of.get(key, key[2:])
        result[code] = {'name': vals[1], 'price': float(vals[3]) if vals[3] else 0, 'last_close': float(vals[4]) if vals[4] else 0, 'open': float(vals[5]) if vals[5] else 0, 'change_amt': float(vals[31]) if vals[31] else 0, 'change_pct': float(vals[32]) if vals[32] else 0, 'high': float(vals[33]) if vals[33] else 0, 'low': float(vals[34]) if vals[34] else 0, 'amount_wan': float(vals[37]) if vals[37] else 0, 'turnover_pct': float(vals[38]) if vals[38] else 0, 'pe_ttm': float(vals[39]) if vals[39] else 0, 'amplitude_pct': float(vals[43]) if vals[43] else 0, 'float_mcap_yi': float(vals[44]) if vals[44] else 0, 'mcap_yi': float(vals[45]) if vals[45] else 0, 'pb': float(vals[46]) if vals[46] else 0, 'limit_up': float(vals[47]) if vals[47] else 0, 'limit_down': float(vals[48]) if vals[48] else 0, 'vol_ratio': float(vals[49]) if vals[49] else 0, 'pe_static': float(vals[52]) if vals[52] else 0}
        q = result[code]
        q['is_stale'] = q['amount_wan'] == 0 and q['price'] == q['last_close'] and (q['price'] > 0)
        if q['is_stale'] and key[2:4] in ('43', '83', '87'):
            q['stale_reason'] = '北交所老号段，多数已迁至 920xxx，请按名称反查现行代码'
        elif q['is_stale']:
            q['stale_reason'] = '成交量为 0（停牌 / 未开盘 / 废码），报价非当日真实成交'
    return result

# ---- SKILL.md block 6 (in 198 行 → out 157 行) ----
import time
from datetime import date, datetime, timedelta
TENCENT_KLINE_HOSTS = ['https://web.ifzq.gtimg.cn', 'https://proxy.finance.qq.com/ifzqgtimg', 'https://ifzq.gtimg.cn']
_TENCENT_HOST_COOLDOWN = 120
_tencent_host_down_until = {}
_TENCENT_MINUTES = ('m1', 'm5', 'm15', 'm30', 'm60')
_TENCENT_SPAN_DAYS = {'day': 700, 'week': 3650, 'month': 18250}

def _tencent_kline_call(path, param):
    """按顺序尝试三个入口；空响应或异常视为该入口被限流，冷却后换下一个。返回 (data, 实际成功的入口)。"""
    errors = []
    for host in TENCENT_KLINE_HOSTS:
        if _tencent_host_down_until.get(host, 0) > time.time():
            continue
        try:
            response = _v39_http(host + path, params={'param': param}, headers={'Referer': 'https://gu.qq.com/'}, timeout=(8, 20))
            payload = _v39_json(response) if response.text.strip() else {}
        except RuntimeError as exc:
            errors.append(f'{host}: {type(exc.__cause__ or exc).__name__}')
            _tencent_host_down_until[host] = time.time() + _TENCENT_HOST_COOLDOWN
            continue
        if not isinstance(payload, dict):
            errors.append(f'{host}: 顶层是 {type(payload).__name__}，不是对象')
            _tencent_host_down_until[host] = time.time() + _TENCENT_HOST_COOLDOWN
            continue
        if payload.get('msg') == 'param error':
            raise ValueError(f'腾讯 K 线参数错误（区间过长或代码不存在）: {param}')
        if isinstance(payload.get('data'), dict) and param.split(',')[0] in payload['data']:
            return (payload['data'], host)
        errors.append(f'{host}: ' + ('返回的不是这只' if payload.get('data') else '空响应'))
        _tencent_host_down_until[host] = time.time() + _TENCENT_HOST_COOLDOWN
    raise RuntimeError('腾讯 K 线三个入口均不可用（可能被限流，稍后重试）: ' + '; '.join(errors))

@_v39_contract
def tencent_kline(code, period='day', adjust=None, start=None, end=None, count=320):
    """腾讯 K 线 — 日/周/月（默认前复权）与 1/5/15/30/60 分钟（不复权）。

    period: day / week / month / m1 / m5 / m15 / m30 / m60
    adjust: None=日周月默认 qfq、分钟默认不复权；可显式传 'qfq' / 'hfq' / ''（不复权）
    start/end: 仅日周月可用，'YYYY-MM-DD'；给了 start 会自动按段分页（单次最多 640 根）。
               开始有数据之后、整段一根都没有的区间列在 frame.attrs["windows_without_bars"]（多半是长期停牌或退市，要自己核对）
    count: 不给 start 时取最近 count 根；日周月 ≤ 640，分钟 ≤ 320
    成交量单位：科创板（688/689）是股，其余是手；科创板以外，最近一个交易日的分钟量是整手、下一个交易日才回填成精确股数（见 §1.2 说明）。
    日周月带 amount（元，来源精度 100 元；B 股是美元 / 港元）和 turnover_rate_pct（%）；分钟线没有成交额。
    不支持北交所：腾讯给的北交所成交额和同花顺对不上，直接抛 ValueError。
    """
    period = str(period).lower()
    if get_prefix(code) == 'bj':
        raise ValueError('腾讯 K 线不支持北交所（成交额与同花顺对不上、分钟线为空）；北交所日线请用 §1.9 ths_kline(code)，或 §1.3 tdx_daily_package(date) 按交易日取')
    symbol = get_prefix(code) + norm_ticker(code)
    if period in _TENCENT_MINUTES:
        if adjust not in (None, ''):
            raise ValueError('分钟线只有不复权数据，adjust 请留空')
        if start or end:
            raise ValueError('分钟线只能取最近 count 根，不支持 start/end')
        if not 1 <= int(count) <= 320:
            raise ValueError('分钟线 count 范围 1–320')
        data, host = _tencent_kline_call('/appstock/app/kline/mkline', f'{symbol},{period},,{int(count)}')
        node = data.get(symbol)
        if not isinstance(node, dict) or not isinstance(node.get(period), list):
            raise RuntimeError(f'腾讯分钟线 {symbol} 的返回里没有 {period} 列表，格式可能已变')
        rows, seen = ([], set())
        try:
            for item in node[period]:
                stamp = datetime.strptime(item[0], '%Y%m%d%H%M')
                if stamp in seen:
                    raise RuntimeError(f'腾讯分钟线 {symbol} 同一时刻 {stamp} 出现两次，结果不可信')
                seen.add(stamp)
                rows.append({'datetime': stamp.strftime('%Y-%m-%d %H:%M'), 'open': _v39_req_num(item[1], 'open'), 'high': _v39_req_num(item[3], 'high'), 'low': _v39_req_num(item[4], 'low'), 'close': _v39_req_num(item[2], 'close'), 'volume': _v39_req_num(item[5], 'volume'), 'turnover_rate_pct': _v39_num(item[7]) / 100 if len(item) > 7 and _v39_num(item[7]) is not None else None})
        except (ValueError, TypeError, IndexError, KeyError) as exc:
            raise RuntimeError(f'腾讯分钟线 {symbol} 行格式改变: {exc}') from exc
        if not rows:
            raise RuntimeError(f'腾讯分钟线 {symbol} {period} 返回 0 根')
        frame = _v39_frame(rows, 'tencent', host + '/appstock/app/kline/mkline')
        frame.insert(0, 'code', symbol)
        return frame
    if period not in _TENCENT_SPAN_DAYS:
        raise ValueError('period 只能是 day/week/month 或 m1/m5/m15/m30/m60')
    adjust = 'qfq' if adjust is None else adjust
    if adjust not in ('qfq', 'hfq', ''):
        raise ValueError("adjust 只能是 'qfq' / 'hfq' / ''")
    if start:
        first = datetime.strptime(_v39_date(start), '%Y-%m-%d').date()
        last = datetime.strptime(_v39_date(end), '%Y-%m-%d').date() if end else date.today()
        if first > last:
            raise ValueError('start 不能晚于 end')
        windows, cursor = ([], first)
        while cursor <= last:
            stop = min(cursor + timedelta(days=_TENCENT_SPAN_DAYS[period] - 1), last)
            windows.append((cursor.isoformat(), stop.isoformat(), 640))
            cursor = stop + timedelta(days=1)
    else:
        if end:
            raise ValueError('只给 end 时请同时给 start')
        if not 1 <= int(count) <= 640:
            raise ValueError('日周月 count 范围 1–640')
        windows = [('', '', int(count))]
    by_date, used_hosts, no_bars = ({}, [], [])
    for s, e, n in windows:
        data, host = _tencent_kline_call('/appstock/app/newfqkline/get', f'{symbol},{period},{s},{e},{n},{adjust}')
        if host not in used_hosts:
            used_hosts.append(host)
        node = data.get(symbol)
        key = adjust + period
        items = node.get(key, node.get(period)) if isinstance(node, dict) else None
        if items == {'-1': {'9': '1'}}:
            items = []
        if not isinstance(items, list):
            raise RuntimeError(f"腾讯 K 线 {symbol} {s or '最近'}~{e or ''} 的返回里没有 {key} / {period}，格式可能已变")
        if key != period and key in node and (not items) and node.get(period):
            raise RuntimeError(f'腾讯 K 线 {symbol} {s}~{e} 的 {key} 为空、{period} 却有数据，不能拿原始价冒充复权价')
        latest, seen = (max(by_date, default=None), None)
        try:
            for item in items:
                day = seen = _v39_src_date(item[0])
                if key != period and key not in node and (len(item) > 6) and item[6]:
                    raise RuntimeError(f'腾讯 K 线 {symbol} {day} 有除权记录，返回里却没有 {key}，不能拿原始价冒充复权价')
                if s and day > e:
                    raise RuntimeError(f'腾讯 K 线 {symbol} 请求 {s}~{e} 却返回了 {day}，结果不可信')
                if s and day < s:
                    if day >= windows[0][0] and day not in by_date:
                        raise RuntimeError(f'腾讯 K 线 {symbol} 缺 {day}：这一天在后一段里有、在它自己那一段里没有，结果不完整')
                    continue
                if day in by_date:
                    raise RuntimeError(f'腾讯 K 线 {symbol} 日期 {day} 出现两次，结果不可信')
                by_date[day] = {'date': day, 'open': _v39_req_num(item[1], 'open'), 'high': _v39_req_num(item[3], 'high'), 'low': _v39_req_num(item[4], 'low'), 'close': _v39_req_num(item[2], 'close'), 'volume': _v39_req_num(item[5], 'volume'), 'amount': round(_v39_req_num(item[8], 'amount') * 10000, 2), 'turnover_rate_pct': _v39_num(item[7])}
        except (ValueError, TypeError, IndexError, KeyError) as exc:
            raise RuntimeError(f'腾讯 K 线 {symbol} 行格式改变: {exc}') from exc
        if s and latest and (max(by_date) == latest):
            if seen and seen != latest:
                raise RuntimeError(f'腾讯 K 线 {symbol} 请求 {s}~{e} 只给到 {seen}，比前一段还旧，结果不可信')
            no_bars.append((s, e))
    tail = [w for w in no_bars if w[0] > max(by_date)]
    if tail:
        data, _ = _tencent_kline_call('/appstock/app/newfqkline/get', f'{symbol},{period},,,640,{adjust}')
        node = data.get(symbol)
        items = node.get(adjust + period, node.get(period)) if isinstance(node, dict) else None
        if not isinstance(items, list) or not items:
            raise RuntimeError(f'腾讯 K 线 {symbol} {tail[0][0]} 起没有数据，再取一次核对也没取到，结果可能不完整')
        try:
            missed = [d for d in (_v39_src_date(item[0]) for item in items) if tail[0][0] <= d <= tail[-1][1]]
        except (ValueError, TypeError, IndexError, KeyError) as exc:
            raise RuntimeError(f'腾讯 K 线 {symbol} 行格式改变: {exc}') from exc
        if missed:
            raise RuntimeError(f'腾讯 K 线 {symbol} 缺 {missed[0]}：分段取时没有、再取一次有，结果不完整')
    rows = [by_date[k] for k in sorted(by_date)]
    if start:
        rows = [r for r in rows if windows[0][0] <= r['date'] <= windows[-1][1]]
    if not rows:
        raise RuntimeError(f'腾讯 K 线 {symbol} {period} 在所给区间内 0 根（未上市/停牌区间/代码有误）')
    if any((min(r['open'], r['high'], r['low'], r['close']) <= 0 for r in rows)):
        raise RuntimeError(f"腾讯 {adjust or '原始'} 价格出现 ≤0（等差复权口径的副作用）；个股请改用 adjust='' 取不复权价，再用 §1.6 sina_adjust_factor + apply_adjust 比例复权；基金长区间请用 hfq")
    frame = _v39_frame(rows, 'tencent', ' | '.join((h + '/appstock/app/newfqkline/get' for h in used_hosts)))
    frame.insert(0, 'code', symbol)
    frame.insert(1, 'adjust', adjust or 'none')
    frame.attrs['windows_without_bars'] = no_bars
    return frame

# ---- SKILL.md block 8 (in 104 行 → out 86 行) ----
import io
import math
import re
import struct
import zipfile
import zlib
TDX_PACKAGE_URL = 'https://www.tdx.com.cn/products/data/data/g4day/{ymd}.zip'
TDX_BJ_FIRST_DAY = '20220506'
TDX_MIN_PRICED = {'sh': 10000, 'sz': 3000, 'bj': 50}

def _tdx_parse_package(content, ymd):
    """解析通达信每日增量包：每个市场一对 .cod（代码表，150 字节/条）+ .md1（行情块，512 字节/块）。
    布局参考 jing2uo/tdx2db（MIT）的 tdx/merge.go，已用 600519/000001/920000 与腾讯收盘价对拍。"""
    archive = zipfile.ZipFile(io.BytesIO(content))
    names = set(archive.namelist())
    rows = []
    for market in ('sh', 'sz', 'bj'):
        cod_name, md1_name = (f'{market}{ymd[2:]}.cod', f'{market}{ymd[2:]}.md1')
        if market == 'bj' and ymd < TDX_BJ_FIRST_DAY and (cod_name not in names) and (md1_name not in names):
            continue
        if cod_name not in names or md1_name not in names:
            raise RuntimeError(f'通达信盘后包缺少 {cod_name}/{md1_name}，格式可能已变')
        cod, md1 = (archive.read(cod_name), archive.read(md1_name))
        if len(cod) % 150 or len(md1) % 512:
            raise RuntimeError(f'{market} 代码表或行情块长度不是整块，文件可能被截断')
        if len(cod) // 150 != len(md1) // 512:
            raise RuntimeError(f'{market} 代码表 {len(cod) // 150} 条、行情块 {len(md1) // 512} 块，对不上')
        before, codes, seqs = (len(rows), set(), set())
        for offset in range(0, len(cod), 150):
            record = cod[offset:offset + 150]
            code = record[0:6].rstrip(b'\x00 ').decode('ascii', 'replace')
            seq = struct.unpack('<H', record[32:34])[0]
            if not re.fullmatch('[0-9]{6}', code):
                raise RuntimeError(f'通达信盘后包 {market} 代码表出现非 6 位数字代码 {code!r}，格式可能已变')
            if code in codes or seq in seqs:
                raise RuntimeError(f'通达信盘后包 {market} 代码表有重复的代码 / 行情块序号（{code!r}, seq={seq}）')
            codes.add(code)
            seqs.add(seq)
            block = md1[seq * 512:(seq + 1) * 512]
            if len(block) != 512:
                raise RuntimeError(f'{market}{code} 行情块越界（seq={seq}）')
            prev_close = struct.unpack('<d', block[4:12])[0]
            open_, high, low, close = struct.unpack('<4d', block[12:44])
            amount = struct.unpack('<d', block[72:80])[0]
            if not all((math.isfinite(v) for v in (prev_close, open_, high, low, close, amount))):
                raise RuntimeError(f'通达信盘后包 {market}{code} 行情块出现非有限数值，文件可能已损坏')
            if close <= 0:
                continue
            volume = struct.unpack('<Q', block[56:64])[0]
            raw_name = record[40:72].split(b'\x00')[0]
            try:
                name = raw_name.decode('gbk').strip()
            except UnicodeDecodeError as exc:
                raise RuntimeError(f'通达信盘后包 {market}{code} 的名称不是 GBK，文件可能已损坏') from exc
            if not name:
                raise RuntimeError(f'通达信盘后包 {market}{code} 有价格却没有名称，文件可能已损坏')
            rows.append({'date': f'{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}', 'market': market, 'code': code, 'name': name, 'prev_close': round(prev_close, 4), 'open': round(open_, 4), 'high': round(high, 4), 'low': round(low, 4), 'close': round(close, 4), 'volume': volume, 'amount': round(amount, 2)})
        if len(rows) - before < TDX_MIN_PRICED[market]:
            raise RuntimeError(f'通达信盘后包 {market} 市场只有 {len(rows) - before} 条有价记录（实测下限 {TDX_MIN_PRICED[market]}），文件可能残缺或格式已变')
    return rows

@_v39_contract
def tdx_daily_package(date):
    """通达信官网每日盘后包 — 某一交易日沪深北全部证券的日线（含成交额）。

    走 HTTP 下载（约 2.7MB），与 #52 失效的 TCP 行情命令是两条路。
    个股 volume 单位是「股」、amount 单位是「元」；指数等特殊代码的 volume 为通达信原值。
    非交易日或当日包尚未发布时官网返回 404，本函数抛 ValueError，不返回空表。
    历史包实测 2022-01-04、2023-01-03 可取，2021-01-04 已 404，未逐日验证；
    2022-05-06 之前的包没有北交所文件，只返回沪深，之后缺北交所文件会报错。
    某个市场有价记录少于 TDX_MIN_PRICED 的实测下限、代码不是 6 位数字或重复、行情块序号重复、
    代码表与行情块条数对不上、价格 / 成交额不是有限数，
    都按文件残缺抛 RuntimeError，不把部分市场当全市场返回。
    """
    ymd = _v39_date(date).replace('-', '')
    url = TDX_PACKAGE_URL.format(ymd=ymd)
    response = _v39_http(url, timeout=(10, 90), allow_status=(404,))
    if response.status_code == 404:
        raise ValueError(f'{date} 没有通达信盘后包：非交易日、当日包尚未发布（通常收盘后数小时），或早于官网保留范围（实测 2021-01-04 已没有）')
    if not response.content.startswith(b'PK'):
        raise RuntimeError('通达信盘后包不是 zip 文件，可能是错误页')
    try:
        rows = _tdx_parse_package(response.content, ymd)
    except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise RuntimeError(f'通达信盘后包 {url} 无法解压: {type(exc).__name__}: {exc}') from exc
    return _v39_frame(rows, 'tdx', url)

# ---- SKILL.md block 10 (in 228 行 → out 194 行) ----
import re
import time
TENCENT_TICK_URL = 'https://web.ifzq.gtimg.cn/appstock/app/dealinfo/getMingxiV2'
TENCENT_QT_URL = 'https://qt.gtimg.cn/q='
_TICK_BATCH = 100
_TICK_OVERLAP = 20
_TICK_ANCHOR = 5
_TICK_RETRIES = 5
_TICK_MAX_CALLS = 400
_TICK_SESSION_END = '15:00:59'

def _tencent_qt_snapshot(symbol):
    """腾讯行情快照 → (交易日 'YYYY-MM-DD', 时刻 'HHMMSS', 当日成交额 元, 盘后定价成交额 元)。代码不存在抛 ValueError。
    盘后定价成交额是下标 58 的字段（万元、4 位小数）；字段没有或认不出时为 None，只是不做盘后核对。"""
    response = _v39_http(TENCENT_QT_URL + symbol, timeout=(5, 15), session=V39_RETRY_SESSION)
    text = response.content.decode('gbk', 'replace')
    if 'v_pv_none_match' in text:
        raise ValueError(f'腾讯没有 {symbol} 这个代码')
    match = re.search(f'v_{symbol}="([^"]*)"', text)
    if not match:
        raise RuntimeError(f'腾讯行情快照 {symbol} 的返回里没有 v_{symbol} 变量，格式可能已变')
    fields = match.group(1).split('~')
    if len(fields) < 36 or not re.fullmatch('[0-9]{14}', fields[30]):
        raise RuntimeError(f'腾讯行情快照 {symbol} 字段数 {len(fields)} 或时间字段不对，格式可能已变')
    parts = fields[35].split('/')
    if len(parts) != 3:
        raise RuntimeError(f'腾讯行情快照 {symbol} 的价/量/额字段是 {fields[35]!r}，格式可能已变')
    after_hours = fields[58] if len(fields) > 58 else ''
    after_hours = round(float(after_hours) * 10000.0, 2) if re.fullmatch('\\d+(\\.\\d+)?', after_hours) else None
    return (_v39_src_date(fields[30][:8]), fields[30][8:], _v39_req_num(parts[2], '成交额'), after_hours)

def _tencent_tick_batch(symbol, cursor):
    """序号不超过 cursor 的最近 100 笔（cursor 为 None 取最新的 100 笔）→ (交易日 'YYYY-MM-DD' 或 None, 记录列表，按时间先后)。
    序号是这一批所在那份明细的编号；一批里序号必须递增、时间不倒退，跳号照实带出，由调用方处理。"""
    params = {'code': symbol, 'limit': _TICK_BATCH, 'direction': 1}
    if cursor is not None:
        params['id'] = cursor
    payload = _v39_json(_v39_http(TENCENT_TICK_URL, params=params, timeout=(5, 15), session=V39_RETRY_SESSION))
    if not isinstance(payload, dict) or type(payload.get('code')) is not int or payload['code'] != 0 or (not isinstance(payload.get('data'), dict)):
        raise RuntimeError(f'腾讯逐笔 {symbol} 返回错误或不是预期格式: {str(payload)[:120]}')
    data = payload['data']
    items = data.get('data')
    if not isinstance(items, list) or not all((isinstance(item, str) for item in items)):
        raise RuntimeError(f'腾讯逐笔 {symbol} 的 data.data 不是字符串列表，格式可能已变: {str(payload)[:120]}')
    records = []
    try:
        for item in reversed(items):
            seq, clock, price, change, volume, amount, side = item.split('/')
            if not re.fullmatch('[0-9]+', seq) or not re.fullmatch('([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]', clock) or side not in ('B', 'S', 'M'):
                raise ValueError(item)
            records.append({'seq': int(seq), 'time': clock, 'price': _v39_req_num(price, 'price'), 'change': _v39_req_num(change, 'change'), 'volume': _v39_req_num(volume, 'volume'), 'amount': _v39_req_num(amount, 'amount'), 'side': side})
    except ValueError as exc:
        raise RuntimeError(f'腾讯逐笔 {symbol} 记录格式改变: {exc}') from exc
    for a, b in zip(records, records[1:]):
        if b['seq'] <= a['seq'] or b['time'] < a['time']:
            raise RuntimeError(f"腾讯逐笔 {symbol} 一批里序号或时间倒退（{a['seq']} {a['time']} → {b['seq']} {b['time']}），结果不可信")
    if cursor is not None and records and (records[-1]['seq'] > cursor):
        raise RuntimeError(f"腾讯逐笔 {symbol} 要序号不超过 {cursor} 的明细，却给了 {records[-1]['seq']}，接口可能已变")
    return (_v39_src_date(data.get('date')) if records else None, records)

def _tick_key(record):
    return (record['time'], record['price'], record['change'], record['volume'], record['amount'], record['side'])

def _tick_boundary(rows):
    """rows 里第一个整秒分界 k：rows[k] 是它那一秒的第一笔（前一笔早一秒以上）。全在同一秒里返回 None。"""
    return next((k for k in range(1, len(rows)) if rows[k]['time'] > rows[k - 1]['time']), None)

def _tick_anchor_end(rows, k):
    """接头区 rows[k:e] 的结尾 e：从整秒分界 k 起至少 _TICK_ANCHOR 笔，再延到下一个整秒分界（rows[e] 比 rows[e-1] 晚一秒以上）。
    rows 里凑不出（k 之后的笔数不够，或都挤在一两秒里）返回 None。"""
    return next((e for e in range(k + _TICK_ANCHOR, len(rows)) if rows[e]['time'] > rows[e - 1]['time']), None)

def _tick_junction(rows, batch):
    """更早的一批 batch 怎么接到 rows 前面 → (k, j, n)：拼出来是 batch[:j + n] + rows[k + n:]；接不上返回 None，由调用方重取。
    只在整秒分界处接：rows[k]、batch[j] 都是各自那一秒的第一笔。接头区是从这一秒起的几个整秒、至少 _TICK_ANCHOR 笔，
    两份在接头区里按序号以外的字段逐笔一模一样，而且 batch 在接头区后面还有更晚一秒的成交（接头区最后一秒在两份里都是完整的）。
    腾讯几份明细会把一笔成交拆到相邻两个时刻（#66 实测 09:30:12 那笔，另一份拆成 09:30:09 和 09:30:12 两笔），同一秒里几笔的次序也未必一样；
    分界那一秒在两份里完整相同，就没有哪笔成交被两份分到这个分界的两边，分界之前的成交合计两份一样。
    rows 在 k 之前那几笔（和 rows[0] 同一秒）换成 batch 那一份的，接头区也用 batch 那一份，下一批的编号上限就只按 batch 这一份的序号算。
    batch 里第一笔不早于这一秒的位置只有一个，不会接错地方。"""
    k = _tick_boundary(rows)
    e = _tick_anchor_end(rows, k) if k is not None else None
    if e is None:
        return None
    n = e - k
    j = next((i for i, r in enumerate(batch) if r['time'] >= rows[k]['time']), None)
    if not j or len(batch) <= j + n or batch[j + n]['time'] <= rows[e - 1]['time']:
        return None
    if [_tick_key(r) for r in batch[j:j + n]] != [_tick_key(r) for r in rows[k:e]]:
        return None
    return (k, j, n)

def _tencent_tick_day(symbol):
    """从最新一笔往前翻到第 0 笔 → (明细自带的交易日 或 None, 记录列表)。每条记录的 seq 换成本次从 0 起的编号，
    另加 _gap：与上一笔之间跳过的编号个数（那一份明细本身缺笔），由调用方按连续竞价 / 盘后分别处理。"""
    day, rows = _tencent_tick_batch(symbol, None)
    for prev, r in zip(rows, rows[1:]):
        r['_step'] = r['seq'] - prev['seq']
    calls = 1
    edge, edge_seq = (len(rows), None)
    while rows and rows[0]['seq'] > 0:
        k = _tick_boundary(rows)
        e = _tick_anchor_end(rows, k) if k is not None else None
        if e is None:
            raise RuntimeError(f"腾讯逐笔 {symbol} 最早一笔（{rows[0]['time']}）的序号是 {rows[0]['seq']}、不是 0，后面几笔凑不出 {_TICK_ANCHOR} 笔以上、按整秒截断的接头区，没法往前接")
        cursor = (edge_seq if e == edge else rows[e]['seq']) + _TICK_OVERLAP
        saw_earlier = False
        for attempt in range(_TICK_RETRIES + 1):
            if calls >= _TICK_MAX_CALLS:
                raise RuntimeError(f'腾讯逐笔 {symbol} 请求了 {_TICK_MAX_CALLS} 次仍未取完，格式可能已变')
            time.sleep(0.1 if attempt == 0 else 0.5)
            batch_day, batch = _tencent_tick_batch(symbol, cursor)
            calls += 1
            if batch and batch_day != day:
                raise RuntimeError(f'腾讯逐笔 {symbol} 取数期间交易日从 {day} 变成 {batch_day}，请重试')
            earlier = bool(batch) and (batch[0]['time'] < rows[0]['time'] or (batch[0]['seq'] == 0 and batch[0]['time'] == rows[0]['time']))
            saw_earlier = saw_earlier or earlier
            junction = _tick_junction(rows, batch) if earlier else None
            if junction:
                break
        else:
            if not saw_earlier:
                raise RuntimeError(f"腾讯逐笔 {symbol} 最早一笔（{rows[0]['time']}）的序号是 {rows[0]['seq']}、不是 0，重取 {_TICK_RETRIES} 次也没有更早的明细，前面缺了，稍后重试")
            raise RuntimeError(f"腾讯逐笔 {symbol} 在 {rows[0]['time']} 之前接不上（重取 {_TICK_RETRIES} 次，腾讯几份明细这一段分笔不同），稍后重试")
        k, j, n = junction
        newer = batch[:j + n]
        for prev, r in zip(newer, newer[1:]):
            r['_step'] = r['seq'] - prev['seq']
        edge, edge_seq = (j + n, batch[j + n]['seq'])
        rows = newer + rows[k + n:]
    for i, r in enumerate(rows):
        step = r.pop('_step', 1)
        r['_gap'] = step - 1
        r['seq'] = rows[i - 1]['seq'] + step if i else 0
    return (day, rows)

@_v39_contract
def tencent_ticks(code):
    """腾讯逐笔成交（分笔）— 最近一个交易日的全部成交明细，沪深个股与 ETF。

    一行一笔：date / code / time / seq（本次从 0 起的序号）/ price / change（较上一笔）/ volume（手）/ amount（元）/
    side（B 主动买 · S 主动卖 · M 中性）。约 3 秒一笔的分笔，不是 Level-2 逐笔。
    腾讯后台有几份明细、分笔略有不同，在整秒分界处按内容接头拼成一份，所以两次调用的笔数可能差几笔（#66）。
    北交所、指数、代码不存在、当日没有成交抛 ValueError。收盘后调用会用行情快照的当日成交额核对连续竞价段，
    对不上抛 RuntimeError；盘后定价段腾讯偶尔缺几笔：中间缺的序号在 frame.attrs["missing_seq"]，
    15:31 以后再用快照的盘后成交额核对，结果在 frame.attrs["complete"]（True 对上 / False 有缺 / None 没法核对；
    低价 ETF 一两手的小额缺笔可能看不出）。
    """
    prefix, ticker = (get_prefix(code), norm_ticker(code))
    if prefix == 'bj':
        raise ValueError('腾讯逐笔不支持北交所（返回空）；北交所日线见 §1.3 tdx_daily_package')
    if (prefix, ticker[:3]) in (('sh', '000'), ('sz', '399')):
        raise ValueError(f'{prefix}{ticker} 是指数，没有逐笔成交')
    symbol = prefix + ticker
    day, clock, amount_before, after_hours_before = _tencent_qt_snapshot(symbol)
    if amount_before == 0:
        raise ValueError(f'{symbol} 在 {day} 没有成交（停牌、尚未开盘或集合竞价未撮合）')
    tick_day, rows = _tencent_tick_day(symbol)
    if not rows:
        if clock < '092500':
            raise ValueError(f'{symbol} 集合竞价尚未撮合（{clock}），还没有逐笔')
        raise RuntimeError(f'{symbol} 在 {day} 成交 {amount_before:.0f} 元，腾讯逐笔却为空：开盘前腾讯可能已清空上一交易日的明细，否则是接口变了')
    if tick_day != day:
        raise RuntimeError(f'腾讯逐笔 {symbol} 的交易日是 {tick_day}，行情快照是 {day}，稍后重试')
    missing = []
    for prev, r in zip(rows, rows[1:]):
        if r['time'] < prev['time']:
            raise RuntimeError(f"腾讯逐笔 {symbol} 接头处时间倒退（{prev['time']} → {r['time']}），结果不可信")
        if r['_gap']:
            if r['time'] <= _TICK_SESSION_END:
                raise RuntimeError(f"腾讯逐笔 {symbol} 缺序号 {prev['seq'] + 1}–{r['seq'] - 1}（{r['time']} 之前），腾讯明细不完整，稍后重试")
            missing.extend(range(prev['seq'] + 1, r['seq']))
    for r in rows:
        del r['_gap']
    day_after, clock_after, amount_after, after_hours_after = _tencent_qt_snapshot(symbol)
    if day_after != day:
        raise RuntimeError(f'取数期间交易日从 {day} 变成 {day_after}，请重试')
    session_amounts = [r['amount'] for r in rows if r['time'] <= _TICK_SESSION_END]
    session = sum(session_amounts)
    tolerance = min(len(session_amounts) + 1, amount_before * 0.001 + 1000)
    if amount_after == amount_before and abs(session - amount_before) > tolerance:
        raise RuntimeError(f'腾讯逐笔 {symbol} 连续竞价段成交额 {session:.0f} 元，与行情快照 {amount_before:.0f} 元对不上，逐笔可能不全')
    after_hours = [r['amount'] for r in rows if r['time'] > _TICK_SESSION_END]
    complete = None
    if missing:
        complete = False
    elif amount_after == amount_before and after_hours_before is not None and (after_hours_after == after_hours_before) and (clock >= '153100'):
        complete = abs(sum(after_hours) - after_hours_before) <= len(after_hours) + 1
    frame = _v39_frame(rows, 'tencent', f'{TENCENT_TICK_URL}?code={symbol}', ['time', 'seq', 'price', 'change', 'volume', 'amount', 'side'])
    frame.insert(0, 'date', day)
    frame.insert(1, 'code', symbol)
    frame.attrs['missing_seq'] = missing
    frame.attrs['complete'] = complete
    return frame

# ---- SKILL.md block 12 (in 31 行 → out 14 行) ----
import requests

def baidu_kline_with_ma(code: str, start_time: str='') -> dict:
    """百度股市通K线 — 独有能力: 返回时自带 ma5/ma10/ma20 均价"""
    url = 'https://finance.pae.baidu.com/selfselect/getstockquotation'
    params = {'all': '1', 'isIndex': 'false', 'isBk': 'false', 'isBlock': 'false', 'isFutures': 'false', 'isStock': 'true', 'newFormat': '1', 'group': 'quotation_kline_ab', 'finClientType': 'pc', 'code': code, 'start_time': start_time, 'ktype': '1'}
    headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'application/vnd.finance-web.v1+json', 'Origin': 'https://gushitong.baidu.com', 'Referer': 'https://gushitong.baidu.com/'}
    r = requests.get(url, params=params, headers=headers, timeout=10)
    d = r.json()
    result = d.get('Result', {})
    md = result.get('newMarketData', {})
    keys = md.get('keys', [])
    rows = md.get('marketData', '').split(';')
    return {'keys': keys, 'rows': rows}

# ---- SKILL.md block 13 (in 190 行 → out 141 行) ----
import json
import re
import requests

def sina_adjust_factor(code: str, kind: str='qfq') -> list:
    """新浪复权因子序列 — kind='qfq'(前复权) | 'hfq'(后复权)，按日期倒序（最新在前）

    个股返回 date/factor；基金（ETF/LOF）另含 split/dividend，对应 s/u 等差+折算口径。
    """
    if kind not in ('qfq', 'hfq'):
        raise ValueError(f"kind 只能是 'qfq' 或 'hfq'，收到 {kind!r}")
    raw = str(code).strip()
    digits = norm_ticker(raw)
    m = re.match('^(sh|sz|bj)', raw, re.I) or re.search('\\.(sh|sz|bj|xshg|xshe)$', raw, re.I)
    prefix = {'xshg': 'sh', 'xshe': 'sz'}.get(m.group(1).lower(), m.group(1).lower()) if m else get_prefix(digits)
    symbol = f'{prefix}{digits}'
    url = f'https://finance.sina.com.cn/realstock/company/{symbol}/{kind}.js'
    r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://finance.sina.com.cn/'}, timeout=10)
    r.raise_for_status()
    text = r.text
    brace = text.find('{')
    if brace < 0:
        raise RuntimeError(f'新浪复权因子响应无 JSON（{symbol}/{kind}）: {text[:120]}')
    try:
        data, _ = json.JSONDecoder().raw_decode(text[brace:])
    except json.JSONDecodeError as e:
        raise RuntimeError(f'新浪复权因子 JSON 解析失败（{symbol}/{kind}）: {e}') from e
    rows = []
    for it in data.get('data', []):
        row = {'date': it['d'], 'factor': float(it['f'])}
        if 's' in it or 'u' in it:
            try:
                row.update(split=float(it['s']), dividend=float(it['u']))
            except (KeyError, TypeError, ValueError) as e:
                raise RuntimeError(f'新浪基金复权因子 s/u 格式异常（{symbol}/{kind}）: {e}') from e
        rows.append(row)
    return rows

def apply_adjust(bars, factors: list, kind: str='qfq', price_keys=('open', 'high', 'low', 'close')):
    """把复权因子套到不复权 K 线上。

    `bars` 接受两种形态：
      - **§1.7 `tdx_client().bars()` 的 DataFrame**（日期列名是 `datetime`）或 §1.2 `tencent_kline(adjust='')` 的 DataFrame（`date` 列）→ 返回 DataFrame
      - list[dict]（需含 `date` 键）→ 返回 list[dict]

    🔴 **qfq 与 hfq 的运算方向相反，必须传对 kind**：
      - `qfq`（前复权）因子是**除数**：`前复权价 = 不复权价 ÷ factor`
      - `hfq`（后复权）因子是**乘数**：`后复权价 = 不复权价 × factor`
    传错方向不会报错，只会把历史价格放大/缩小几倍（见下方实测对照表）。

    基金（ETF/LOF）每行带 split/dividend，走 s/u 等差+折算口径：
      - qfq：`v / split - dividend`；hfq：`(v + dividend) * split`
    输出保留 4 位小数，另记 adj_split/adj_dividend；基金 qfq 舍入后非正价抛错，长区间改用 hfq。

    因子表是「生效日 → 因子」的阶梯，每根 K 线取**不晚于它**的最近一个因子。
    K 线和因子日期支持 YYYY-MM-DD 开头（后面可带时分）或 8 位 YYYYMMDD，统一按交易日比较；
    其他写法、无效日期或缺 date 键时报 ValueError，写明是 K 线还是因子、第几行（按位置从 0 数）。
    """
    import re
    from datetime import date

    def trading_day(value, where):
        text = str(value).strip()
        if re.fullmatch('[0-9]{8}', text):
            text = f'{text[:4]}-{text[4:6]}-{text[6:]}'
        elif re.match('[0-9]{4}-[0-9]{2}-[0-9]{2}', text):
            text = text[:10]
        else:
            text = None
        if text is not None:
            try:
                return date.fromisoformat(text).isoformat()
            except ValueError:
                pass
        raise ValueError(f'{where}的日期无效：{value!r}；只支持 YYYY-MM-DD 开头或 8 位 YYYYMMDD')
    if kind not in ('qfq', 'hfq'):
        raise ValueError(f"kind 只能是 'qfq' 或 'hfq'，收到 {kind!r}")
    if not factors:
        raise ValueError('复权因子列表为空，无法复权。请先确认 sina_adjust_factor() 是否取到数据（新浪对不支持的标的会返回空 data），不要用未复权价继续计算。')
    fund_mode = all(('split' in f and 'dividend' in f for f in factors))
    if not fund_mode and any(('split' in f or 'dividend' in f for f in factors)):
        raise RuntimeError('复权因子表口径混杂：基金每行必须同时含 split/dividend')
    if fund_mode:
        for f in factors:
            if f['split'] <= 0 or f['factor'] != 1:
                raise RuntimeError('基金复权因子异常：split 必须 >0，factor 必须为 1')
    is_df = hasattr(bars, 'columns') and hasattr(bars, 'to_dict')
    if is_df:
        date_col = next((c for c in ('date', 'datetime') if c in bars.columns), None)
        if date_col is None:
            raise ValueError(f'DataFrame 需含 date 或 datetime 列，实际列={list(bars.columns)}')
        rows = bars.to_dict('records')
    else:
        date_col = 'date'
        rows = [dict(b) for b in bars]
    for n, r in enumerate(rows):
        if date_col not in r:
            raise ValueError(f"K 线第 {n} 行缺 'date' 键，实际键={sorted(r)}")
        r['date'] = trading_day(r[date_col], f'K 线第 {n} 行')
    fac = []
    for n, f in enumerate(factors):
        if 'date' not in f:
            raise ValueError(f"复权因子第 {n} 条缺 'date' 键，实际键={sorted(f)}")
        fac.append(dict(f, date=trading_day(f['date'], f'复权因子第 {n} 条')))
    fac.sort(key=lambda f: f['date'])
    order = sorted(range(len(rows)), key=lambda n: rows[n]['date'])
    out, i, cur = ([], 0, None)
    for n in order:
        bar = rows[n]
        while i < len(fac) and fac[i]['date'] <= bar['date']:
            cur = fac[i] if fund_mode else fac[i]['factor']
            i += 1
        if cur is None:
            raise RuntimeError(f"K 线日期 {bar['date']} 早于因子序列最早日 {fac[0]['date']}，无法复权；不返回未复权价以免与已复权行混淆。")
        factor = cur['factor'] if fund_mode else cur
        if factor == 0:
            raise RuntimeError(f"复权因子为 0（{bar['date']}），无法换算")
        nb = dict(bar)
        for k in price_keys:
            if k in nb and nb[k] is not None:
                v = float(nb[k])
                if fund_mode:
                    v = v / cur['split'] - cur['dividend'] if kind == 'qfq' else (v + cur['dividend']) * cur['split']
                    nb[k] = round(v, 4)
                    if kind == 'qfq' and nb[k] <= 0:
                        raise RuntimeError(f"基金前复权价格 ≤0（{bar['date']}/{k}），长区间请改用 hfq")
                else:
                    nb[k] = round(v / factor if kind == 'qfq' else v * factor, 4)
        nb['adj_factor'] = factor
        if fund_mode:
            nb.update(adj_split=cur['split'], adj_dividend=cur['dividend'])
        out.append(nb)
    if is_df:
        import pandas as pd
        res = pd.DataFrame(out)
        if getattr(bars, 'index', None) is not None and (not isinstance(bars.index, pd.RangeIndex)):
            res.index = bars.index[order]
            res.index.name = bars.index.name
        return res
    return out
bars = [{'date': '2015-01-05', 'close': 202.52}]

# ---- SKILL.md block 14 (in 28 行 → out 1 行) ----
from mootdx.quotes import Quotes

# ---- SKILL.md block 15 (in 76 行 → out 61 行) ----
TENCENT_RANK_BASE = 'https://proxy.finance.qq.com/cgi/cgi-bin/rank'
TENCENT_SNAPSHOT_BOARDS = {'all': ('aStock', None), 'kcb': ('aStock', 'GP-A-KCB'), 'cyb': ('aStock', 'GP-A-CYB'), 'bj': ('bjs', None)}
_TENCENT_SNAPSHOT_NUMS = {'price': 'zxj', 'change': 'zd', 'change_pct': 'zdf', 'volume_lot': 'volume', 'amount_wan': 'turnover', 'turnover_pct': 'hsl', 'volume_ratio': 'lb', 'amplitude_pct': 'zf', 'pe_ttm': 'pe_ttm', 'pb': 'pn', 'mcap_yi': 'zsz', 'float_mcap_yi': 'ltsz', 'main_net_wan': 'zljlr', 'chg_5d_pct': 'zdf_d5', 'chg_10d_pct': 'zdf_d10', 'chg_20d_pct': 'zdf_d20', 'chg_60d_pct': 'zdf_d60', 'chg_52w_pct': 'zdf_w52', 'chg_ytd_pct': 'zdf_y'}

def _tencent_rank_page(path, params, what):
    """腾讯榜单的一页：返回 (总数, 行列表)。"""
    response = _v39_http(f'{TENCENT_RANK_BASE}/{path}', params=params, headers={'Referer': 'https://stockapp.finance.qq.com/'}, timeout=(8, 20), session=V39_RETRY_SESSION)
    payload = _v39_json(response)
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, dict) or payload.get('code') != 0:
        raise RuntimeError(f'腾讯{what}返回错误: {str(payload)[:160]}')
    return (_v39_count(data.get('total'), f'腾讯{what}总数'), _v39_rows(data.get('rank_list'), f'腾讯{what}'))

def _tencent_rank_all(path, params, size, what):
    """翻完一整张榜单 → {代码: 行}。来源只能按价格这类会变的列排序，盘中名次会挪动，所以相邻两页重叠五分之一、按代码去重；
    每一遍单独算，只有一遍之内就取齐（条数 = 来源总数，且总数中途没变）才算数，最多扫 4 遍。拿不齐抛 RuntimeError。"""
    for _ in range(4):
        found, total, offset = ({}, None, 0)
        while total is None or offset < total:
            count, batch = _tencent_rank_page(path, {**params, 'direct': 'down', 'offset': offset, 'count': size}, what)
            if count == 0:
                raise RuntimeError(f'腾讯{what}返回 0 条')
            if not batch or (total is not None and count != total):
                break
            total = count
            found.update({rec['code']: rec for rec in batch})
            offset += len(batch) if offset + len(batch) >= total else max(1, len(batch) * 4 // 5)
        else:
            if len(found) == total:
                return found
    raise RuntimeError(f'腾讯{what}扫了 4 遍仍不完整（来源总数 {total}，拿到 {len(found)} 条），请稍后再试')

@_v39_contract
def market_snapshot(board='all'):
    """全市场实时快照（腾讯）：一次拿全沪深北 A 股的价、涨跌幅、估值、市值、换手、主力净流入。

    board: 'all' 沪深北全部 A 股 / 'kcb' 科创板 / 'cyb' 创业板 / 'bj' 北交所。
    单位：volume_lot 是手（所有板块统一 1 手 = 100 股，科创板也已折成手），amount_wan / main_net_wan 是万元，
    mcap_yi / float_mcap_yi 是亿元，*_pct 是百分数。suspended=True 为停牌。北交所没有主力净流入（None）。
    盘中按价格排序翻页时名次会变，同一只可能出现两次、另一只被挤掉；本函数让相邻两页重叠、按代码去重，
    一遍之内取齐了才返回，不拿上一遍的旧价补缺，所以各行的取价时刻最多差十来秒。
    """
    if board not in TENCENT_SNAPSHOT_BOARDS:
        raise ValueError('board 只能是 ' + ' / '.join(TENCENT_SNAPSHOT_BOARDS))
    source_board, only = TENCENT_SNAPSHOT_BOARDS[board]
    found = _tencent_rank_all('hs/getBoardRankList', {'_appver': '11.17.0', 'board_code': source_board, 'sort_type': 'price'}, 200, '全市场榜单')
    rows = []
    for symbol in sorted(found):
        rec = found[symbol]
        if only and rec['stock_type'] != only:
            continue
        if not re.fullmatch('(sh|sz|bj)[0-9]{6}', symbol):
            raise RuntimeError(f'腾讯全市场榜单出现无法识别的代码 {symbol!r}')
        row = {'code': symbol, 'name': str(rec['name']).strip(), 'suspended': rec['state'] == 'S'}
        row.update({dest: _v39_num(rec[src]) for dest, src in _TENCENT_SNAPSHOT_NUMS.items()})
        if symbol.startswith('bj'):
            row['main_net_wan'] = None
        rows.append(row)
    if not rows:
        raise RuntimeError(f'腾讯全市场榜单里没有 {board} 的股票，来源分类可能已变')
    return _v39_frame(rows, 'tencent', TENCENT_RANK_BASE + '/hs/getBoardRankList')

# ---- SKILL.md block 17 (in 113 行 → out 97 行) ----
import json
import time
from datetime import datetime, timedelta, timezone
THS_KLINE_URL = 'https://quota-h.10jqka.com.cn/fuyao/common_hq_aggr/quote/v1/single_kline'
_THS_PERIODS = {'day': 'day_1', 'week': 'week_1', 'month': 'month_1', 'm1': 'min_1', 'm5': 'min_5', 'm15': 'min_15', 'm30': 'min_30', 'm60': 'min_60'}
_THS_ADJUST = {'': 'actual', 'qfq': 'forward', 'hfq': 'backward'}
_BEIJING = timezone(timedelta(hours=8))

def _ths_symbol(code):
    """任意受支持写法 → (同花顺代码, 市场号, 带前缀的代码)。市场号按 2026-12-14 逐类实测。"""
    digits, market = (norm_ticker(code), get_prefix(code))
    if market == 'bj':
        return (digits, '151', 'bj' + digits)
    if market == 'sh':
        if digits.startswith('000'):
            return (('1A' if digits in ('000001', '000002', '000003') else '1B') + digits[2:], '16', 'sh' + digits)
        if digits.startswith('5'):
            return (digits, '20', 'sh' + digits)
        return (digits, '18' if digits.startswith('900') else '17', 'sh' + digits)
    if digits.startswith('399'):
        return (digits, '32', 'sz' + digits)
    if digits.startswith(('15', '16', '18')):
        return (digits, '36', 'sz' + digits)
    if digits.startswith('12'):
        return (digits, '35', 'sz' + digits)
    if digits.startswith('11'):
        return (digits, '19', 'sh' + digits)
    return (digits, '34' if digits.startswith('200') else '33', 'sz' + digits)

@_v39_contract
def ths_kline(code, period='day', adjust='', start=None, end=None):
    """同花顺 K 线：沪深北个股、ETF / LOF、可转债、沪深指数；日 / 周 / 月全历史 + 1~60 分钟。带成交额。

    period: day / week / month（全历史）；m1（近两个月）/ m5 / m15 / m30 / m60（约近 10 个月）。
            分钟线要更早的：来源几台服务器存的深度不同，有时给得到（实测到过 2024-01）、有时只给近 10 个月还不报错；
            第一根晚于 start 时，本函数会再取一次日线核对：那几天其实有成交就抛 ValueError 并写明这次最早到哪天，可以重试几次；
            没有成交（放假、还没上市、停牌）就照常返回
    adjust: ''（不复权，默认）/ 'qfq' / 'hfq'；分钟线和指数只能用 ''
    start / end: 'YYYY-MM-DD'，不给 start 取来源有的全部
    volume 一律是股（基金是份、可转债是张的来源原始计数），amount 是元——不用区分科创板。
    前复权和腾讯一样是等差口径，高分红老股早年会被减成负数：区间里出现 ≤0 的价格直接抛 RuntimeError，
    长区间请取不复权、再用 §1.6 的因子按比例复权。
    """
    period = str(period).lower()
    if period not in _THS_PERIODS:
        raise ValueError('period 只能是 ' + ' / '.join(_THS_PERIODS))
    if adjust not in _THS_ADJUST:
        raise ValueError("adjust 只能是 '' / 'qfq' / 'hfq'")
    ths_code, market, symbol = _ths_symbol(code)
    is_minute = period.startswith('m') and period != 'month'
    if adjust and (is_minute or market in ('16', '32')):
        raise ValueError('分钟线和指数没有复权价，adjust 请留空')
    first = datetime.strptime(_v39_date(start), '%Y-%m-%d').replace(tzinfo=_BEIJING) if start else None
    last = (datetime.strptime(_v39_date(end), '%Y-%m-%d').replace(tzinfo=_BEIJING) if end else datetime.now(_BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)) + timedelta(days=1)
    if first and first >= last:
        raise ValueError('start 不能晚于 end')
    body = {'code_list': [{'codes': [ths_code], 'market': market}], 'data_fields': ['1', '7', '8', '9', '11', '13', '19'], 'trade_class': 'intraday', 'time_period': _THS_PERIODS[period], 'trade_date': -1, 'begin_time': int(first.timestamp() * 1000) if first else 0, 'end_time': int(last.timestamp() * 1000) - 1, 'adjust_type': _THS_ADJUST[adjust]}
    response = _v39_http(THS_KLINE_URL, data=json.dumps(body), method='POST', timeout=(8, 40), headers={'Content-Type': 'application/json', 'Referer': 'https://stock.10jqka.com.cn/'})
    payload = _v39_json(response)
    if not isinstance(payload, dict) or payload.get('status_code') != 0 or (not isinstance(payload.get('data'), dict)):
        raise RuntimeError(f'同花顺 K 线返回错误: {str(payload)[:160]}')
    series = _v39_rows(payload['data'].get('quote_data'), '同花顺 K 线 quote_data')
    bars = series[0].get('value') if series else None
    if bars and (str(series[0].get('code')), str(series[0].get('market'))) != (ths_code, market):
        raise RuntimeError(f"同花顺返回的是 {series[0].get('market')}:{series[0].get('code')}，不是请求的 {market}:{ths_code}")
    if bars and series[0].get('data_fields') != body['data_fields']:
        raise RuntimeError(f"同花顺 K 线的列变了: {series[0].get('data_fields')}")
    if not bars:
        raise ValueError(f'同花顺没有 {symbol} 在所给区间的 {period} K 线（代码不存在 / 未上市 / 停牌区间 / 超出可取深度）')
    rows, previous = ([], None)
    for bar in bars:
        if not isinstance(bar, list) or len(bar) != 7:
            raise RuntimeError(f'同花顺 K 线行格式改变: {str(bar)[:120]}')
        stamp = datetime.fromtimestamp(_v39_req_num(bar[0], 'time') / 1000, _BEIJING)
        if previous is not None and stamp <= previous:
            raise RuntimeError(f'同花顺 K 线 {symbol} 时间没有递增（{stamp}），结果不可信')
        previous = stamp
        if not (first is None or stamp >= first) or stamp >= last:
            continue
        rows.append({'datetime' if is_minute else 'date': stamp.strftime('%Y-%m-%d %H:%M' if is_minute else '%Y-%m-%d'), **{name: _v39_req_num(value, name) for name, value in zip(('open', 'high', 'low', 'close', 'volume'), bar[1:6])}, 'amount': _v39_num(bar[6])})
    if not rows:
        raise ValueError(f'同花顺没有 {symbol} 在所给区间的 {period} K 线')
    if is_minute and first and (rows[0]['datetime'][:10] > first.strftime('%Y-%m-%d')):
        begin = datetime.strptime(rows[0]['datetime'][:10], '%Y-%m-%d')
        try:
            daily = ths_kline(code, start=first.strftime('%Y-%m-%d'), end=(begin - timedelta(days=1)).strftime('%Y-%m-%d'))
            missed = list(daily.loc[daily['volume'] > 0, 'date'])
        except ValueError:
            missed = []
        if missed:
            raise ValueError(f'同花顺 {symbol} 的 {period} 线这次最早只给到 {begin:%Y-%m-%d}，但 {missed[0]} 起就有成交（超出来源深度）；来源各服务器深度不同，可以重试几次，或把 start 改到这天之后')
    if any((min(r['open'], r['high'], r['low'], r['close']) <= 0 for r in rows)):
        raise RuntimeError("同花顺价格出现 ≤0（等差复权口径的副作用）；请改用 adjust='' 再按 §1.6 比例因子复权")
    frame = _v39_frame(rows, 'ths', THS_KLINE_URL)
    frame.insert(0, 'code', symbol)
    frame.insert(1, 'adjust', adjust or 'none')
    return frame

# ---- SKILL.md block 19 (in 75 行 → out 53 行) ----
import requests
import re
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Optional
REPORT_API = 'https://reportapi.eastmoney.com/report/list'
PDF_TPL = 'https://pdf.dfcfw.com/pdf/H3_{info_code}_1.pdf'
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'

def eastmoney_reports(code: str, max_pages: int=5) -> list[dict]:
    """拉取指定股票的研报列表。

    code 支持 600519 / SH600519 / 600519.SH 等写法（内部归一化为纯 6 位）。
    ⚠️ reportapi 只认纯 6 位数字：传 "SH600519" 会返回 hits=0，
       看起来像「这只票没研报」，实际是格式没归一化——务必先过 norm_ticker()。
    返回 [] 仅表示东财确无该标的研报覆盖（格式错误已在上游抛 ValueError）。
    """
    code = norm_ticker(code, stock_only=True)
    all_records = []
    for page in range(1, max_pages + 1):
        params = {'industryCode': '*', 'pageSize': '100', 'industry': '*', 'rating': '*', 'ratingChange': '*', 'beginTime': '2000-01-01', 'endTime': '2030-01-01', 'pageNo': str(page), 'fields': '', 'qType': '0', 'orgCode': '', 'code': code, 'rcode': '', 'p': str(page), 'pageNum': str(page), 'pageNumber': str(page)}
        r = em_get(REPORT_API, params=params, headers={'Referer': 'https://data.eastmoney.com/'}, timeout=30)
        d = r.json()
        rows = d.get('data') or []
        if not rows:
            break
        all_records.extend(rows)
        if page >= (d.get('TotalPage', 1) or 1):
            break
    if not all_records and code[:2] in ('43', '83', '87'):
        raise ValueError(f'{code} 属北交所老号段（43/83/87），东财研报库已不再按老码索引。北交所存量标的已基本迁至 920xxx（如 832982→920982）；请按股票名称反查现行 920 代码后重试。详见「北交所老号段」警告。')
    return all_records

def download_pdf(record: dict, target_dir: str='./reports') -> Optional[str]:
    """下载单份研报PDF，返回保存路径或None"""
    info_code = record.get('infoCode', '')
    if not info_code:
        return None
    date = (record.get('publishDate') or '')[:10]
    org = re.sub('[\\\\/:*?"<>|]', '_', record.get('orgSName') or '未知')[:40]
    title = re.sub('[\\\\/:*?"<>|]', '_', record.get('title', ''))[:80]
    fname = f'{date}_{org}_{title}.pdf'
    target = Path(target_dir) / fname
    if target.exists():
        return str(target)
    url = PDF_TPL.format(info_code=info_code)
    r = em_get(url, headers={'Referer': 'https://data.eastmoney.com/'}, timeout=60)
    if r.status_code == 200 and len(r.content) >= 1024:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(r.content)
        return str(target)
    return None

# ---- SKILL.md block 20 (in 42 行 → out 21 行) ----
from datetime import date, timedelta

def eastmoney_industry_reports(industry_code: str='*', max_pages: int=5, begin: str='') -> list[dict]:
    """拉取行业研报列表（qType=1）。
    industry_code="*" = 全行业；传东财行业码（如 "1238"=IT服务Ⅱ）= 单行业。
    行业名 / 行业码在每条 record 的 industryName / industryCode 字段。
    begin 留空 = 近两年（相对今天算，避免硬编码日期越用越旧）。"""
    if not begin:
        begin = (date.today() - timedelta(days=730)).isoformat()
    all_records = []
    for page in range(1, max_pages + 1):
        params = {'industryCode': industry_code, 'pageSize': '100', 'industry': '*', 'rating': '*', 'ratingChange': '*', 'beginTime': begin, 'endTime': '2030-01-01', 'pageNo': str(page), 'fields': '', 'qType': '1'}
        r = em_get(REPORT_API, params=params, headers={'Referer': 'https://data.eastmoney.com/'}, timeout=30)
        d = r.json()
        rows = d.get('data') or []
        if not rows:
            break
        all_records.extend(rows)
        if page >= (d.get('TotalPage', 1) or 1):
            break
    return all_records

# ---- SKILL.md block 21 (in 34 行 → out 23 行) ----
import requests
import pandas as pd
from io import StringIO

def ths_eps_forecast(code: str) -> pd.DataFrame:
    """
    同花顺机构一致预期EPS。
    直连 basic.10jqka.com.cn，解析HTML表格。
    code 支持 688017 / SH688017 / 688017.SH 等写法（内部归一化为纯 6 位）。
    返回 DataFrame: 年度, 预测机构数, 最小值, 均值, 最大值
    "均值" = 机构一致预期EPS
    """
    code = norm_ticker(code, stock_only=True)
    url = f'https://basic.10jqka.com.cn/new/{code}/worth.html'
    headers = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36', 'Referer': 'https://basic.10jqka.com.cn/'}
    r = requests.get(url, headers=headers, timeout=15)
    r.encoding = 'gbk'
    dfs = pd.read_html(StringIO(r.text))
    for df in dfs:
        cols = [str(c) for c in df.columns]
        if any(('每股收益' in c or '均值' in c for c in cols)):
            return df
    return dfs[0] if dfs else pd.DataFrame()

# ---- SKILL.md block 22 (in 94 行 → out 51 行) ----
import os
import json
import secrets
import requests
IWENCAI_BASE = os.environ.get('IWENCAI_BASE_URL', 'https://openapi.iwencai.com')
IWENCAI_KEY = os.environ.get('IWENCAI_API_KEY', '')

def _claw_headers(call_type: str='normal') -> dict:
    """SkillHub 2.0 必须的 X-Claw 鉴权头"""
    return {'X-Claw-Call-Type': call_type, 'X-Claw-Skill-Id': 'report-search', 'X-Claw-Skill-Version': '2.0.0', 'X-Claw-Plugin-Id': 'none', 'X-Claw-Plugin-Version': 'none', 'X-Claw-Trace-Id': secrets.token_hex(32)}

def iwencai_search(query: str, channel: str='report', size: int=50) -> list[dict]:
    """
    iwencai 语义搜索。
    channel: "report"(研报) / "announcement"(公告) / "news"(新闻)
    size: 默认10, 实测可调到50（隐藏参数）
    """
    headers = {'Authorization': f'Bearer {IWENCAI_KEY}', 'Content-Type': 'application/json', **_claw_headers()}
    payload = {'channels': [channel], 'app_id': 'AIME_SKILL', 'query': query, 'size': size}
    r = requests.post(f'{IWENCAI_BASE}/v1/comprehensive/search', json=payload, headers=headers, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f'iwencai HTTP {r.status_code}: {r.text[:200]}')
    data = r.json()
    if data.get('status_code', 0) != 0:
        raise RuntimeError(f"iwencai error: {data.get('status_msg', '')}")
    return data.get('data') or []

def iwencai_query(query: str, page: int=1, limit: int=50) -> list[dict]:
    """
    iwencai NL数据查询（结构化字段）。
    例: "贵州茅台 ROE" → DataFrame-like rows
    """
    headers = {'Authorization': f'Bearer {IWENCAI_KEY}', 'Content-Type': 'application/json', **_claw_headers()}
    payload = {'query': query, 'page': str(page), 'limit': str(limit), 'is_cache': '1', 'expand_index': 'true'}
    r = requests.post(f'{IWENCAI_BASE}/v1/query2data', json=payload, headers=headers, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f'iwencai HTTP {r.status_code}: {r.text[:200]}')
    data = r.json()
    if data.get('status_code', 0) != 0:
        raise RuntimeError(f"iwencai error: {data.get('status_msg', '')}")
    return data.get('datas') or []

def dedup_articles(articles: list[dict]) -> list[dict]:
    """同一uid仅保留score最高的段落"""
    best = {}
    for a in articles:
        uid = a.get('uid', '') or f"{a.get('title', '')}|{a.get('publish_date', '')}"
        score = float(a.get('score', 0))
        if uid not in best or score > float(best[uid].get('score', 0)):
            best[uid] = a
    return sorted(best.values(), key=lambda x: x.get('publish_date', ''), reverse=True)

# ---- SKILL.md block 23 (in 75 行 → out 54 行) ----
import re
import time
import html as _html
SINA_REPORT_URL = 'https://vip.stock.finance.sina.com.cn/q/go.php/vReport_List/kind/{kind}/index.phtml'
_SINA_REPORT_ROW = re.compile('<tr>\\s*<td>\\d+</td>\\s*<td class=\\"tal f14\\">\\s*<a[^>]*?title=\\"([^\\"]*)\\"[^>]*?href=\\"([^\\"]*?/rptid/(\\d+)/[^\\"]*)\\"[^>]*>.*?</a>\\s*</td>\\s*<td>([^<]*)</td>\\s*<td>([^<]*)</td>\\s*<td>(.*?)</td>\\s*<td>(.*?)</td>\\s*</tr>', re.S)
SINA_REPORT_MIN_INTERVAL = 6.0
_sina_report_last = [0.0]

def _sina_report_page(url, params):
    for attempt in range(2):
        wait = SINA_REPORT_MIN_INTERVAL - (time.time() - _sina_report_last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            response = _v39_http(url, params=params, headers={'Referer': 'https://finance.sina.com.cn/'})
        finally:
            _sina_report_last[0] = time.time()
        text = response.content.decode('gbk', 'replace')
        if '没有找到相关内容' not in text:
            return (response, text)
    return (response, text)

def _sina_text(fragment):
    return _html.unescape(re.sub('<[^>]+>', '', fragment)).strip()

@_v39_contract
def sina_research_reports(code=None, page=1):
    """新浪研报列表 — 研报标题/类型/日期/机构/研究员（#53 的第二来源）。

    code=None 返回全市场最新；给代码则只看该股。每页约 40 条，page 从 1 开始。
    只给列表与详情页链接，不含评级与目标价（需要这些用 §2.1 东财）。
    新浪对连续请求会返回假的「没有找到」空页，本函数内置 6 秒最小间隔，批量翻页会比较慢。
    """
    if int(page) < 1:
        raise ValueError('page 从 1 开始')
    if code is None:
        url = SINA_REPORT_URL.format(kind='lastest')
        params = {'p': int(page)}
    else:
        url = SINA_REPORT_URL.format(kind='search')
        symbol = norm_ticker(code, stock_only=True)
        if get_prefix(code) == 'bj':
            symbol = 'bj' + symbol
        params = {'symbol': symbol, 't1': 'all', 'p': int(page)}
    response, text = _sina_report_page(url, params)
    if 'tb_01' not in text or '研究员' not in text:
        raise RuntimeError('新浪研报页面结构改变（找不到研报表格）')
    rows = []
    for title, href, rptid, kind, day, org, author in _SINA_REPORT_ROW.findall(text):
        rows.append({'date': _v39_src_date(day.strip()), 'title': _html.unescape(title).strip(), 'type': kind.strip(), 'org': _sina_text(org), 'author': _sina_text(author), 'report_id': rptid, 'url': 'https:' + href if href.startswith('//') else href})
    numbered = len(re.findall('<tr>\\s*<td>\\d+</td>', text))
    if len(rows) != numbered or (not rows and '没有找到相关内容' not in text):
        raise RuntimeError(f'新浪研报表格有 {numbered} 行带序号、解析出 {len(rows)} 条，行结构可能已变')
    return _v39_frame(rows, 'sina', response.url, ['date', 'title', 'type', 'org', 'author', 'report_id', 'url'])

# ---- SKILL.md block 25 (in 51 行 → out 27 行) ----
import requests
import pandas as pd

def ths_hot_reason(date: str=None) -> pd.DataFrame:
    """
    同花顺当日强势股归因。
    date: 'YYYY-MM-DD' 格式，None=今天
    返回 DataFrame，含每只股票的题材标签 (reason)。

    实测: 73ms 拿到 ~125 只 + 完整字段
    """
    from datetime import date as _date
    if date is None:
        date = _date.today().strftime('%Y-%m-%d')
    url = f'http://zx.10jqka.com.cn/event/api/getharden/date/{date}/orderby/date/orderway/desc/charset/GBK/'
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/117.0.0.0 Safari/537.36'}
    r = requests.get(url, headers=headers, timeout=10)
    data = r.json()
    if data.get('errocode', 0) != 0:
        raise RuntimeError(f"同花顺热点错误: {data.get('errormsg', '')}")
    rows = data.get('data') or []
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    rename_map = {'name': '名称', 'code': '代码', 'reason': '题材归因', 'close': '收盘价', 'zhangdie': '涨跌额', 'zhangfu': '涨幅%', 'huanshou': '换手率%', 'chengjiaoe': '成交额', 'chengjiaoliang': '成交量', 'ddejingliang': '大单净量', 'market': '市场'}
    df = df.rename(columns=rename_map)
    return df

# ---- SKILL.md block 26 (in 78 行 → out 48 行) ----
import requests
import pandas as pd
from pathlib import Path
HSGT_HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/117.0.0.0 Safari/537.36', 'Host': 'data.hexin.cn', 'Referer': 'https://data.hexin.cn/'}

def hsgt_realtime() -> pd.DataFrame:
    """
    沪深股通当日实时分钟流向（含集合竞价 09:10–15:00，262 个时间点）。
    返回字段: time, hgt(沪股通累计净买入), sgt(深股通累计净买入)
    单位: 亿元
    """
    url = 'https://data.hexin.cn/market/hsgtApi/method/dayChart/'
    r = requests.get(url, headers=HSGT_HEADERS, timeout=10)
    d = r.json()
    times = d.get('time', [])
    hgt = d.get('hgt', [])
    sgt = d.get('sgt', [])
    n = len(times)
    return pd.DataFrame({'time': times, 'hgt_yi': hgt[:n] + [None] * (n - len(hgt)), 'sgt_yi': sgt[:n] + [None] * (n - len(sgt))})

def _northbound_cache_path() -> Path:
    """北向资金本地 CSV 缓存路径"""
    p = Path.home() / '.tradingagents' / 'cache' / 'northbound_daily.csv'
    p.parent.mkdir(parents=True, exist_ok=True)
    return p

def _save_northbound_snapshot(date: str, hgt: float, sgt: float):
    """写入/更新当天北向收盘数据到 CSV"""
    path = _northbound_cache_path()
    rows = {}
    if path.exists():
        for line in path.read_text().strip().split('\n')[1:]:
            parts = line.split(',')
            if len(parts) == 3:
                rows[parts[0]] = line
    rows[date] = f'{date},{hgt},{sgt}'
    with open(path, 'w') as f:
        f.write('date,hgt,sgt\n')
        for d in sorted(rows.keys()):
            f.write(rows[d] + '\n')

def _load_northbound_history(n: int=20) -> pd.DataFrame:
    """读取最近 N 天北向历史"""
    path = _northbound_cache_path()
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path)
    return df.tail(n)

# ---- SKILL.md block 27 (in 44 行 → out 21 行) ----
def eastmoney_concept_blocks(code: str) -> dict:
    """
    个股所属板块/概念归属（东财 slist，一次请求拿全，已内置限流）。
    返回: {total, boards: [{name, code(BK码), change_pct, lead_stock}], concept_tags: [板块名...]}
    boards 混合 行业/概念/地域，板块名自解释；concept_tags 是所有板块名的便捷列表。
    """
    market_code = em_market_code(code)
    params = {'fltt': '2', 'invt': '2', 'secid': f'{market_code}.{code}', 'spt': '3', 'pi': '0', 'pz': '200', 'po': '1', 'fields': 'f12,f14,f3,f128'}
    headers = {'User-Agent': UA, 'Referer': 'https://quote.eastmoney.com/'}
    try:
        r = em_get('https://push2.eastmoney.com/api/qt/slist/get', params=params, headers=headers, timeout=15)
        d = r.json()
    except Exception as e:
        print(f'[WARN] 东财板块归属请求失败: {e}')
        return {'total': 0, 'boards': [], 'concept_tags': []}
    diff = (d.get('data') or {}).get('diff') or {}
    items = diff.values() if isinstance(diff, dict) else diff
    boards = []
    for it in items:
        boards.append({'name': it.get('f14', ''), 'code': it.get('f12', ''), 'change_pct': it.get('f3', ''), 'lead_stock': it.get('f128', '')})
    return {'total': len(boards), 'boards': boards, 'concept_tags': [b['name'] for b in boards]}

# ---- SKILL.md block 28 (in 59 行 → out 25 行) ----
import requests

def eastmoney_fund_flow_minute(code: str) -> list[dict]:
    """
    个股资金流向（分钟级，当日盘中）。
    code: 6位股票代码
    返回: [{time, main_net, small_net, mid_net, large_net, super_net}, ...]
    单位: 元
    """
    secid = em_secid(code)
    url = 'https://push2.eastmoney.com/api/qt/stock/fflow/kline/get'
    params = {'secid': secid, 'klt': 1, 'fields1': 'f1,f2,f3,f7', 'fields2': 'f51,f52,f53,f54,f55,f56,f57'}
    headers = {'User-Agent': UA, 'Referer': 'https://quote.eastmoney.com/', 'Origin': 'https://quote.eastmoney.com'}
    try:
        r = em_get(url, params=params, headers=headers, timeout=10)
        d = r.json()
    except Exception as e:
        print(f'[WARN] push2 资金流请求失败: {e}')
        return []
    rows = []
    for line in (d.get('data') or {}).get('klines') or []:
        parts = line.split(',')
        if len(parts) >= 6:
            rows.append({'time': parts[0], 'main_net': float(parts[1]), 'small_net': float(parts[2]), 'mid_net': float(parts[3]), 'large_net': float(parts[4]), 'super_net': float(parts[5])})
    return rows

# ---- SKILL.md block 29 (in 92 行 → out 39 行) ----
import requests
from datetime import datetime, timedelta

def dragon_tiger_board(code: str, trade_date: str, look_back: int=30) -> dict:
    """
    龙虎榜数据聚合。
    trade_date: YYYY-MM-DD
    look_back: 回看天数
    返回: {records: [...], seats: {buy: [...], sell: [...]}, institution: {...}}
    """
    start = datetime.strptime(trade_date, '%Y-%m-%d') - timedelta(days=look_back)
    start_str = start.strftime('%Y-%m-%d')
    records = []
    data = eastmoney_datacenter('RPT_DAILYBILLBOARD_DETAILSNEW', filter_str=f'''(TRADE_DATE>='{start_str}')(TRADE_DATE<='{trade_date}')(SECURITY_CODE="{code}")''', page_size=50, sort_columns='TRADE_DATE', sort_types='-1')
    for row in data:
        records.append({'date': str(row.get('TRADE_DATE', ''))[:10], 'reason': row.get('EXPLANATION', ''), 'net_buy': round((row.get('BILLBOARD_NET_AMT') or 0) / 10000, 1), 'turnover': round(float(row.get('TURNOVERRATE') or 0), 2)})
    buy_data, sell_data = ([], [])
    seats = {'buy': [], 'sell': []}
    if records:
        latest_date = records[0]['date']
        buy_data = eastmoney_datacenter('RPT_BILLBOARD_DAILYDETAILSBUY', filter_str=f'''(TRADE_DATE='{latest_date}')(SECURITY_CODE="{code}")''', page_size=10, sort_columns='BUY', sort_types='-1')
        for row in buy_data[:5]:
            seats['buy'].append({'name': row.get('OPERATEDEPT_NAME', ''), 'buy_amt': round((row.get('BUY') or 0) / 10000, 1), 'sell_amt': round((row.get('SELL') or 0) / 10000, 1), 'net': round((row.get('NET') or 0) / 10000, 1)})
        sell_data = eastmoney_datacenter('RPT_BILLBOARD_DAILYDETAILSSELL', filter_str=f'''(TRADE_DATE='{latest_date}')(SECURITY_CODE="{code}")''', page_size=10, sort_columns='SELL', sort_types='-1')
        for row in sell_data[:5]:
            seats['sell'].append({'name': row.get('OPERATEDEPT_NAME', ''), 'buy_amt': round((row.get('BUY') or 0) / 10000, 1), 'sell_amt': round((row.get('SELL') or 0) / 10000, 1), 'net': round((row.get('NET') or 0) / 10000, 1)})
    institution = {'buy_amt': 0, 'sell_amt': 0, 'net_amt': 0}
    for detail_data, side in [(buy_data, 'buy'), (sell_data, 'sell')]:
        for row in detail_data:
            if str(row.get('OPERATEDEPT_CODE', '')) == '0':
                amt = row.get('BUY') or 0 if side == 'buy' else row.get('SELL') or 0
                if side == 'buy':
                    institution['buy_amt'] += amt
                else:
                    institution['sell_amt'] += amt
    institution['buy_amt'] = round(institution['buy_amt'] / 10000, 1)
    institution['sell_amt'] = round(institution['sell_amt'] / 10000, 1)
    institution['net_amt'] = round(institution['buy_amt'] - institution['sell_amt'], 1)
    return {'records': records, 'seats': seats, 'institution': institution}

# ---- SKILL.md block 30 (in 55 行 → out 18 行) ----
from datetime import datetime, timedelta

def lockup_expiry(code: str, trade_date: str, forward_days: int=90) -> dict:
    """
    限售解禁日历。
    返回: {history: [...], upcoming: [...]}
    """
    history_data = eastmoney_datacenter('RPT_LIFT_STAGE', filter_str=f'(SECURITY_CODE="{code}")', page_size=15, sort_columns='FREE_DATE', sort_types='-1')
    history = []
    for row in history_data:
        history.append({'date': str(row.get('FREE_DATE', ''))[:10], 'type': row.get('FREE_SHARES_TYPE', ''), 'shares': row.get('FREE_SHARES', 0), 'able_shares': row.get('ABLE_FREE_SHARES', 0), 'ratio': row.get('FREE_RATIO', 0)})
    end_date = datetime.strptime(trade_date, '%Y-%m-%d') + timedelta(days=forward_days)
    end_str = end_date.strftime('%Y-%m-%d')
    upcoming_data = eastmoney_datacenter('RPT_LIFT_STAGE', filter_str=f"""(SECURITY_CODE="{code}")(FREE_DATE>='{trade_date}')(FREE_DATE<='{end_str}')""", page_size=20, sort_columns='FREE_DATE', sort_types='1')
    upcoming = []
    for row in upcoming_data:
        upcoming.append({'date': str(row.get('FREE_DATE', ''))[:10], 'type': row.get('FREE_SHARES_TYPE', ''), 'shares': row.get('FREE_SHARES', 0), 'able_shares': row.get('ABLE_FREE_SHARES', 0), 'ratio': row.get('FREE_RATIO', 0)})
    return {'history': history, 'upcoming': upcoming}

# ---- SKILL.md block 31 (in 50 行 → out 19 行) ----
import requests

def industry_comparison(top_n: int=20) -> dict:
    """
    全行业涨跌幅排名（东财行业板块，~100 个行业）。
    返回: {top: [...], bottom: [...], total: int}
    """
    url = 'https://push2.eastmoney.com/api/qt/clist/get'
    params = {'pn': '1', 'pz': '100', 'po': '1', 'np': '1', 'fltt': '2', 'invt': '2', 'fid': 'f3', 'fs': 'm:90+t:2', 'fields': 'f2,f3,f4,f12,f13,f14,f104,f105,f128,f136,f140,f141,f207'}
    headers = {'User-Agent': UA}
    r = em_get(url, params=params, headers=headers, timeout=15)
    d = r.json()
    items = (d.get('data') or {}).get('diff') or []
    if not items:
        return {'top': [], 'bottom': [], 'total': 0}
    rows = []
    for i, item in enumerate(items):
        rows.append({'rank': i + 1, 'name': item.get('f14', ''), 'change_pct': item.get('f3', 0), 'code': item.get('f12', ''), 'up_count': item.get('f104', 0), 'down_count': item.get('f105', 0), 'leader': item.get('f140', ''), 'leader_change': item.get('f136', 0)})
    return {'top': rows[:top_n], 'bottom': rows[-top_n:], 'total': len(rows)}

# ---- SKILL.md block 32 (in 100 行 → out 52 行) ----
import requests
_BOARD_FS = {'industry': 'm:90+t:2', 'concept': 'm:90+t:3', 'region': 'm:90+t:1'}
_BOARD_PERIOD = {'today': ('f62', 'f62', 'f184', 'f3', 'f204'), '5d': ('f164', 'f164', 'f165', 'f109', 'f257'), '10d': ('f174', 'f174', 'f175', 'f160', None)}

def board_fund_flow(board_type: str='industry', period: str='today', top_n: int=20) -> dict:
    """
    板块资金流向排名（按主力净流入降序）。
    board_type: industry(行业) / concept(概念) / region(地域)
    period:     today(今日) / 5d(5日) / 10d(10日)
    返回: {board_type, period, total, rows:[{rank, name, code, change_pct,
           main_net(主力净额,元), main_pct(主力净占比,%), leader(领涨股),
           # 仅 today：super_large_net/large_net/medium_net/small_net(超大/大/中/小单净额,元)}]}
    注：板块级只有 今日/5日/10日（无 3日，个股级才有）。主力净额 = 超大单 + 大单。
    """
    if board_type not in _BOARD_FS:
        raise ValueError(f'board_type 须为 {list(_BOARD_FS)}')
    if period not in _BOARD_PERIOD:
        raise ValueError(f'period 须为 {list(_BOARD_PERIOD)}')
    fid, f_main, f_pct, f_chg, f_leader = _BOARD_PERIOD[period]
    fields = ['f12', 'f14', f_chg, f_main, f_pct]
    if f_leader:
        fields.append(f_leader)
    if period == 'today':
        fields += ['f66', 'f72', 'f78', 'f84']
    url = 'https://push2.eastmoney.com/api/qt/clist/get'
    base = {'pz': '200', 'po': '1', 'np': '1', 'fltt': '2', 'invt': '2', 'fid': fid, 'fs': _BOARD_FS[board_type], 'fields': ','.join(dict.fromkeys(fields))}

    def _page(pn: int):
        r = em_get(url, params={**base, 'pn': str(pn)}, headers={'User-Agent': UA}, timeout=15)
        d = r.json().get('data') or {}
        return (d.get('diff') or [], int(d.get('total') or 0))
    _PAGE = 200
    items, total = _page(1)
    pn = 2
    while len(items) < top_n:
        if total and len(items) >= total:
            break
        more, _ = _page(pn)
        if not more:
            break
        items += more
        pn += 1
        if len(more) < _PAGE:
            break
    total = max(total, len(items))
    rows = []
    for i, it in enumerate(items):
        row = {'rank': i + 1, 'name': it.get('f14', ''), 'code': it.get('f12', ''), 'change_pct': it.get(f_chg, 0), 'main_net': it.get(f_main, 0), 'main_pct': it.get(f_pct, 0), 'leader': it.get(f_leader, '') if f_leader else ''}
        if period == 'today':
            row.update({'super_large_net': it.get('f66', 0), 'large_net': it.get('f72', 0), 'medium_net': it.get('f78', 0), 'small_net': it.get('f84', 0)})
        rows.append(row)
    return {'board_type': board_type, 'period': period, 'total': total, 'rows': rows[:top_n]}

# ---- SKILL.md block 33 (in 52 行 → out 23 行) ----
from datetime import datetime

def daily_dragon_tiger(trade_date: str=None, min_net_buy: float=None) -> dict:
    """
    全市场龙虎榜。
    trade_date: YYYY-MM-DD（默认当日）
    min_net_buy: 净买入下限（万元），None 不过滤
    返回: {date, total_records, stocks: [{code, name, reason, close, change_pct,
           net_buy_wan, buy_wan, sell_wan, turnover_pct}]}
    """
    if trade_date is None:
        trade_date = datetime.now().strftime('%Y-%m-%d')
    data = eastmoney_datacenter('RPT_DAILYBILLBOARD_DETAILSNEW', filter_str=f"(TRADE_DATE>='{trade_date}')(TRADE_DATE<='{trade_date}')", page_size=500, sort_columns='BILLBOARD_NET_AMT', sort_types='-1')
    if not data:
        return {'date': trade_date, 'total_records': 0, 'stocks': [], 'note': '无数据（非交易日或盘后未更新）'}
    actual_date = str(data[0].get('TRADE_DATE', ''))[:10] if data else trade_date
    stocks = []
    for row in data:
        net_buy = (row.get('BILLBOARD_NET_AMT') or 0) / 10000
        if min_net_buy is not None and net_buy < min_net_buy:
            continue
        stocks.append({'code': row.get('SECURITY_CODE', ''), 'name': row.get('SECURITY_NAME_ABBR', ''), 'reason': row.get('EXPLANATION', ''), 'close': row.get('CLOSE_PRICE') or 0, 'change_pct': round(float(row.get('CHANGE_RATE') or 0), 2), 'net_buy_wan': round(net_buy, 1), 'buy_wan': round((row.get('BILLBOARD_BUY_AMT') or 0) / 10000, 1), 'sell_wan': round((row.get('BILLBOARD_SELL_AMT') or 0) / 10000, 1), 'turnover_pct': round(float(row.get('TURNOVERRATE') or 0), 2)})
    return {'date': actual_date, 'total_records': len(stocks), 'stocks': stocks}

# ---- SKILL.md block 34 (in 27 行 → out 3 行) ----
from collections import Counter
all_tags = []
cnt = Counter(all_tags)

# ---- SKILL.md block 35 (in 30 行 → out 10 行) ----
def margin_trading(code: str, page_size: int=30) -> list[dict]:
    """
    融资融券明细（日级）。
    返回: [{date, rzye(融资余额), rzmre(融资买入), rqye(融券余额), ...}]
    """
    data = eastmoney_datacenter('RPTA_WEB_RZRQ_GGMX', filter_str=f'(SCODE="{code}")', page_size=page_size, sort_columns='DATE', sort_types='-1')
    rows = []
    for row in data:
        rows.append({'date': str(row.get('DATE', ''))[:10], 'rzye': row.get('RZYE', 0), 'rzmre': row.get('RZMRE', 0), 'rzche': row.get('RZCHE', 0), 'rqye': row.get('RQYE', 0), 'rqmcl': row.get('RQMCL', 0), 'rqchl': row.get('RQCHL', 0), 'rzrqye': row.get('RZRQYE', 0)})
    return rows

# ---- SKILL.md block 36 (in 33 行 → out 13 行) ----
def block_trade(code: str, page_size: int=20) -> list[dict]:
    """
    大宗交易记录。
    返回: [{date, price, vol, amount, buyer, seller, premium_pct}]
    """
    data = eastmoney_datacenter('RPT_DATA_BLOCKTRADE', filter_str=f'(SECURITY_CODE="{code}")', page_size=page_size, sort_columns='TRADE_DATE', sort_types='-1')
    rows = []
    for row in data:
        close = row.get('CLOSE_PRICE') or 0
        deal_price = row.get('DEAL_PRICE') or 0
        premium = (deal_price / close - 1) * 100 if close else 0
        rows.append({'date': str(row.get('TRADE_DATE', ''))[:10], 'price': deal_price, 'close': close, 'premium_pct': round(premium, 2), 'vol': row.get('DEAL_VOLUME', 0), 'amount': row.get('DEAL_AMT', 0), 'buyer': row.get('BUYER_NAME', ''), 'seller': row.get('SELLER_NAME', '')})
    return rows

# ---- SKILL.md block 37 (in 28 行 → out 10 行) ----
def holder_num_change(code: str, page_size: int=10) -> list[dict]:
    """
    股东户数变化（季度级）。
    返回: [{date, holder_num, change_num, change_ratio, avg_shares}]
    """
    data = eastmoney_datacenter('RPT_HOLDERNUMLATEST', filter_str=f'(SECURITY_CODE="{code}")', page_size=page_size, sort_columns='END_DATE', sort_types='-1')
    rows = []
    for row in data:
        rows.append({'date': str(row.get('END_DATE', ''))[:10], 'holder_num': row.get('HOLDER_NUM', 0), 'change_num': row.get('HOLDER_NUM_CHANGE', 0), 'change_ratio': row.get('HOLDER_NUM_RATIO', 0), 'avg_shares': row.get('AVG_FREE_SHARES', 0)})
    return rows

# ---- SKILL.md block 38 (in 27 行 → out 10 行) ----
def dividend_history(code: str, page_size: int=20) -> list[dict]:
    """
    分红送转历史。
    返回: [{date, bonus_rmb(每股派息), transfer_ratio(转增比例), bonus_ratio(送股比例)}]
    """
    data = eastmoney_datacenter('RPT_SHAREBONUS_DET', filter_str=f'(SECURITY_CODE="{code}")', page_size=page_size, sort_columns='EX_DIVIDEND_DATE', sort_types='-1')
    rows = []
    for row in data:
        rows.append({'date': str(row.get('EX_DIVIDEND_DATE', ''))[:10], 'bonus_rmb': row.get('PRETAX_BONUS_RMB', 0), 'transfer_ratio': row.get('TRANSFER_RATIO', 0), 'bonus_ratio': row.get('BONUS_RATIO', 0), 'plan': row.get('ASSIGN_PROGRESS', '')})
    return rows

# ---- SKILL.md block 39 (in 53 行 → out 25 行) ----
import requests

def stock_fund_flow_120d(code: str) -> list[dict]:
    """
    个股资金流（日级，最近120个交易日）。
    返回: [{date, main_net(主力净流入), small_net, mid_net, large_net, super_net}]
    单位: 元
    """
    market_code = em_market_code(code)
    url = 'https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get'
    params = {'secid': f'{market_code}.{code}', 'fields1': 'f1,f2,f3,f7', 'fields2': 'f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65', 'lmt': '120'}
    headers = {'User-Agent': UA, 'Referer': 'https://quote.eastmoney.com/', 'Origin': 'https://quote.eastmoney.com'}
    try:
        r = em_get(url, params=params, headers=headers, timeout=15)
        d = r.json()
    except Exception as e:
        print(f'[WARN] push2 资金流请求失败: {e}')
        return []
    klines = (d.get('data') or {}).get('klines') or []
    rows = []
    for line in klines:
        parts = line.split(',')
        if len(parts) >= 7:
            rows.append({'date': parts[0], 'main_net': float(parts[1]) if parts[1] != '-' else 0, 'small_net': float(parts[2]) if parts[2] != '-' else 0, 'mid_net': float(parts[3]) if parts[3] != '-' else 0, 'large_net': float(parts[4]) if parts[4] != '-' else 0, 'super_net': float(parts[5]) if parts[5] != '-' else 0})
    return rows

# ---- SKILL.md block 40 (in 122 行 → out 72 行) ----
import numpy as np
import pandas as pd

def _triangular_weights(grid: np.ndarray, low: float, high: float, avg: float) -> np.ndarray:
    """当日筹码在价格网格上的三角分布权重（峰值在均价，面积归一）"""
    w = np.zeros_like(grid)
    if not np.isfinite([low, high, avg]).all() or high < low:
        return w
    if high - low < 1e-09:
        w[np.argmin(np.abs(grid - low))] = 1.0
        return w
    avg = min(max(avg, low), high)
    left = (grid >= low) & (grid <= avg)
    right = (grid > avg) & (grid <= high)
    if avg - low > 1e-09:
        w[left] = (grid[left] - low) / (avg - low)
    else:
        w[left] = 1.0
    if high - avg > 1e-09:
        w[right] = (high - grid[right]) / (high - avg)
    else:
        w[right] = 1.0
    total = w.sum()
    if total > 0:
        return w / total
    w[np.argmin(np.abs(grid - avg))] = 1.0
    return w

def chip_distribution(df: pd.DataFrame, grid_size: int=300, decay: float=1.0) -> dict:
    """筹码分布 — df 需含 high/low/close/turn（turn 为百分数，0.31 表示 0.31%）

    decay: 换手衰减系数。1.0=按真实换手率换手；同花顺口径常用 1.5~2.0 加快历史筹码消散。
    """
    need = {'date', 'high', 'low', 'close', 'turn'}
    missing = need - set(df.columns)
    if missing:
        raise ValueError(f'chip_distribution 缺少列: {sorted(missing)}（date 用于强制时间升序）')
    d = df.dropna(subset=['high', 'low', 'close', 'turn']).copy()
    d = d[d['high'] > 0]
    if d.empty:
        raise ValueError('chip_distribution: 有效行数为 0（检查是否全是停牌日，或字段类型不对）')
    d = d.sort_values('date').reset_index(drop=True)
    lo, hi = (float(d['low'].min()), float(d['high'].max()))
    pad = (hi - lo) * 0.02 or max(lo * 0.02, 0.01)
    grid = np.linspace(lo - pad, hi + pad, grid_size)
    chips = None
    for row in d.itertuples(index=False):
        t = float(row.turn) / 100.0 * decay
        t = min(max(t, 0.0), 1.0)
        avg = (float(row.high) + float(row.low) + float(row.close)) / 3.0
        w = _triangular_weights(grid, float(row.low), float(row.high), avg)
        if w.sum() <= 0:
            continue
        if chips is None:
            chips = w.copy()
            continue
        chips = chips * (1.0 - t) + w * t
    if chips is None:
        raise RuntimeError('chip_distribution: 所有交易日的价格区间都无效，无法构建分布')
    total = chips.sum()
    if total <= 0:
        raise RuntimeError('chip_distribution: 筹码总量为 0，无法计算指标')
    chips = chips / total
    price = float(d['close'].iloc[-1])
    cum = np.cumsum(chips)

    def price_at(q: float) -> float:
        return float(np.interp(q, cum, grid))
    p05, p15, p85, p95 = (price_at(q) for q in (0.05, 0.15, 0.85, 0.95))
    peak_i = int(np.argmax(chips))
    return {'price': price, 'profit_ratio': float(chips[grid <= price].sum()), 'avg_cost': float((grid * chips).sum()), 'cost_90': (p05, p95), 'cost_70': (p15, p85), 'concentration_90': float((p95 - p05) / (p95 + p05)) if p95 + p05 else None, 'concentration_70': float((p85 - p15) / (p85 + p15)) if p85 + p15 else None, 'peak_price': float(grid[peak_i]), 'histogram': [(float(pp), float(cc)) for pp, cc in zip(grid, chips) if cc > 1e-06]}
import baostock as bs

# ---- SKILL.md block 41 (in 112 行 → out 87 行) ----
import re
import time
SSE_ETF_SHARES_URL = 'https://query.sse.com.cn/commonQuery.do'
SZSE_FUND_LIST_URL = 'https://fund.szse.cn/api/report/ShowReport/data'

def _etf_shares_sse(day):
    params = {'sqlId': 'COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L', 'STAT_DATE': day, 'isPagination': 'true', 'pageHelp.pageSize': 10000, 'pageHelp.pageNo': 1, 'pageHelp.beginPage': 1, 'pageHelp.cacheSize': 1, 'pageHelp.endPage': 1}
    response = _v39_http(SSE_ETF_SHARES_URL, params=params, headers={'Referer': 'https://www.sse.com.cn/'})
    payload = _v39_json(response)
    result = payload.get('result') if isinstance(payload, dict) else None
    page_help = payload.get('pageHelp') if isinstance(payload, dict) else None
    if not isinstance(result, list) or not all((isinstance(r, dict) for r in result)) or (not isinstance(page_help, dict)):
        raise RuntimeError('上交所 ETF 规模接口返回结构改变')
    total = _v39_count(page_help.get('total'), '上交所 ETF 规模 pageHelp.total')
    if len(result) != total:
        raise RuntimeError(f'上交所 ETF 规模返回 {len(result)} 条，与自报总数 {total} 不符，结果不完整')
    if not result:
        raise ValueError(f'上交所 {day} 没有 ETF 份额数据：非交易日或尚未发布')
    rows = []
    for rec in result:
        if rec.get('STAT_DATE') != day:
            raise RuntimeError('上交所返回了其他日期的数据')
        try:
            rows.append({'date': day, 'exchange': 'SH', 'code': rec['SEC_CODE'], 'name': rec['SEC_NAME'], 'etf_type': rec.get('ETF_TYPE'), 'shares_10k': _v39_req_num(rec['TOT_VOL'], '上交所 ETF 份额')})
        except KeyError as exc:
            raise RuntimeError(f'上交所 ETF 规模字段缺失: {exc!r}') from exc
    return (rows, response.url)

def _etf_shares_szse(day):
    rows, page, first, url = ([], 1, None, SZSE_FUND_LIST_URL)
    while first is None or page <= first[1]:
        response = _v39_http(SZSE_FUND_LIST_URL, params={'SHOWTYPE': 'JSON', 'CATALOGID': '1000_lf', 'TABKEY': 'tab1', 'selectJjlb': 'ETF', 'PAGENO': page}, headers={'Referer': 'https://fund.szse.cn/'})
        payload = _v39_json(response)
        table = payload[0] if isinstance(payload, list) and payload else None
        meta = table.get('metadata') if isinstance(table, dict) else None
        data = table.get('data') if isinstance(table, dict) else None
        if not isinstance(meta, dict) or not isinstance(data, list):
            raise RuntimeError(f'深交所基金列表第 {page} 页的返回结构变了（缺 metadata / data）')
        snap = (_v39_src_date(meta.get('subname')), _v39_count(meta.get('pagecount'), '深交所基金列表 pagecount'), _v39_count(meta.get('recordcount'), '深交所基金列表 recordcount'))
        if snap[1] < 1:
            raise RuntimeError(f'深交所基金列表 pagecount={snap[1]}，分页信息异常')
        if first is None:
            if snap[0] != day:
                raise ValueError(f'深交所当前规模快照日期是 {snap[0]}，不是 {day}；深市只能取最新一天，历史份额请自行按日留存')
            first = snap
        elif snap != first:
            raise RuntimeError(f'深交所 ETF 列表翻页时快照从 {first} 变成 {snap}，请重试')
        if not data:
            raise RuntimeError(f'深交所 ETF 列表第 {page}/{first[1]} 页是空的，结果不完整')
        for rec in data:
            try:
                code = re.search('<u>(\\d{6})</u>', rec['sys_key'])
                name = re.search('<u>(.*?)</u>', rec['jjjcurl'])
                shares = re.search('>([\\d,\\.]+)</a>', rec['dqgm'])
            except (KeyError, TypeError) as exc:
                raise RuntimeError(f'深交所基金列表字段缺失: {exc!r}') from exc
            if not (code and name and shares):
                raise RuntimeError('深交所基金列表字段格式改变')
            rows.append({'date': day, 'exchange': 'SZ', 'code': code.group(1), 'name': name.group(1), 'fund_category': rec.get('tzlb'), 'shares_10k': _v39_req_num(shares.group(1), '深交所 ETF 份额'), 'manager': rec.get('glrmc'), 'listing_date': rec.get('ssrq')})
        url = response.url
        page += 1
        time.sleep(0.3)
    if len(rows) != first[2]:
        raise RuntimeError(f'深交所 ETF 列表取到 {len(rows)} 条，与它自报的总数 {first[2]} 不符')
    return (rows, url)

@_v39_contract
def etf_shares(date, exchange='SH'):
    """ETF 份额（万份）— 上交所按日归档，深交所只有当前快照。

    date: 'YYYY-MM-DD'。上交所可查历史日期（实测 2023-01-03 仍有 446 只）；
    深交所只返回最新一天，date 与快照日期不符直接抛错（深交所注明 T 日晚为预估、T+1 早为确认值）。
    exchange: 'SH' 或 'SZ'。两所单位都是万份。上交所的 etf_type 是单市/跨市/跨境等，
    深交所给的是 fund_category（股票基金/债券基金…），两者口径不同，没有混成一列。
    """
    day = _v39_date(date)
    exchange = str(exchange).upper()
    if exchange == 'SH':
        rows, url = _etf_shares_sse(day)
    elif exchange == 'SZ':
        rows, url = _etf_shares_szse(day)
    else:
        raise ValueError("exchange 只能是 'SH' 或 'SZ'")
    frame = _v39_frame(rows, exchange.lower() + 'se', url)
    if frame.duplicated(['code']).any():
        raise RuntimeError('ETF 份额数据代码重复，不能当成完整快照')
    return frame

# ---- SKILL.md block 43 (in 77 行 → out 58 行) ----
import xml.etree.ElementTree as ElementTree
from datetime import datetime, timedelta, timezone
_PCF_FLAGS = {'0': '禁止现金替代', '1': '允许现金替代', '2': '必须现金替代'}

def _pcf_fields(node):
    """XML 节点的直接子元素 → {去掉命名空间的标签: 文本}。"""
    return {child.tag.split('}')[-1]: (child.text or '').strip() for child in node}

@_v39_contract
def etf_pcf(code, date=None):
    """ETF 申购赎回清单（PCF，交易所官方）：一篮子成分、数量、现金替代标志，加最小申赎单位和上一日净值。

    沪市 ETF 只有当前这一份（date 给了就核对，对不上抛 ValueError）；深市按交易日存档，实测 2023-01 起可取。
    每行一只成分；creation_unit / nav / nav_per_cu / estimated_cash 是整只 ETF 的值，每行重复。nav 是上一交易日的单位净值。
    申购和赎回分开给：premium_ratio 申购溢价比例、discount_ratio 赎回折价比例；creation_cash 申购替代金额、
    redemption_cash 赎回替代金额（元，深市这两个数常不一样；沪市来源只有一个「替代金额」，两列填同一个数）。
    is_cash_row=True 是「申赎现金」占位行（代表用现金代替的那部分成分，深市代码写 159900），不是证券，算持仓时去掉。
    """
    digits, exchange = (norm_ticker(code), get_prefix(code))
    if not digits.startswith(('5', '15', '16')):
        raise ValueError(f'{code!r} 不是沪深 ETF 代码（沪 5 开头、深 15 / 16 开头）')
    want = _v39_date(date).replace('-', '') if date else None
    if exchange == 'sh':
        url = 'https://query.sse.com.cn/etfDownload/downloadETF2Bulletin.do'
        response = _v39_http(url, params={'fundCode': digits}, headers={'Referer': 'https://www.sse.com.cn/'})
        names = {'code': 'InstrumentID', 'name': 'InstrumentName', 'quantity': 'Quantity', 'flag': 'SubstitutionFlag', 'premium': 'CreationPremiumRate', 'discount': 'RedemptionDiscountRate', 'creation': 'SubstitutionCashAmount', 'redemption': 'SubstitutionCashAmount'}
        id_field, cash_field, count_field = ('FundInstrumentID', 'EstimatedCashComponent', 'RecordNumber')
    else:
        day = want or datetime.now(timezone(timedelta(hours=8))).strftime('%Y%m%d')
        url = f'https://reportdocs.static.szse.cn/files/text/ETFDown/pcf_{digits}_{day}.xml'
        response = _v39_http(url, headers={'Referer': 'https://www.szse.cn/'}, allow_status=(404,))
        if response.status_code == 404:
            raise ValueError(f'深交所没有 {digits} 在 {day} 的申赎清单（非交易日 / 当天还没发布 / 不是 ETF）')
        names = {'code': 'UnderlyingSecurityID', 'name': 'UnderlyingSymbol', 'quantity': 'ComponentShare', 'flag': 'SubstituteFlag', 'premium': 'PremiumRatio', 'discount': 'DiscountRatio', 'creation': 'CreationCashSubstitute', 'redemption': 'RedemptionCashSubstitute'}
        id_field, cash_field, count_field = ('SecurityID', 'EstimateCashComponent', 'TotalRecordNum')
    try:
        root = ElementTree.fromstring(response.content)
    except ElementTree.ParseError as exc:
        if exchange == 'sh' and b'"success":"false"' in response.content:
            if digits != '510300':
                etf_pcf('510300')
                again = _v39_http(url, params={'fundCode': digits}, headers={'Referer': 'https://www.sse.com.cn/'})
                if b'"success":"false"' in again.content:
                    raise ValueError(f'上交所没有 {digits} 的申赎清单（不是 ETF 或已终止）') from exc
        raise RuntimeError(f'{digits} 申赎清单不是有效的 XML，来源可能繁忙或格式已变') from exc
    head = _pcf_fields(root)
    if head[id_field] != digits:
        raise RuntimeError(f'交易所返回的是 {head[id_field]} 的申赎清单，不是 {digits}')
    if exchange == 'sz' and head['TradingDay'] != day:
        raise RuntimeError(f"深交所 {day} 的文件里写的是 {head['TradingDay']} 的清单")
    if want and head['TradingDay'] != want:
        raise ValueError(f"{digits} 当前清单是 {head['TradingDay']} 的，不是 {want}（沪市没有历史清单）")
    parts = [_pcf_fields(node) for node in root.iter() if node.tag.split('}')[-1] == 'Component']
    if len(parts) != _v39_count(head[count_field], '申赎清单成分数'):
        raise RuntimeError(f'{digits} 申赎清单应有 {head[count_field]} 只成分，实际 {len(parts)} 只')
    shared = {'etf_code': exchange + digits, 'trading_day': _v39_src_date(head['TradingDay']), 'creation_unit': _v39_req_num(head['CreationRedemptionUnit'], '最小申赎单位'), 'nav': _v39_num(head.get('NAV')), 'nav_per_cu': _v39_num(head.get('NAVperCU')), 'estimated_cash': _v39_num(head.get(cash_field))}
    rows = [{**shared, 'code': p[names['code']], 'name': p[names['name']], 'quantity': _v39_num(p.get(names['quantity'])), 'substitute_flag': p[names['flag']], 'substitute_rule': _PCF_FLAGS.get(p[names['flag']]), 'premium_ratio': _v39_num(p.get(names['premium'])), 'discount_ratio': _v39_num(p.get(names['discount'])), 'creation_cash': _v39_num(p.get(names['creation'])), 'redemption_cash': _v39_num(p.get(names['redemption'])), 'is_cash_row': p[names['name']] == '申赎现金'} for p in parts]
    return _v39_frame(rows, 'sse' if exchange == 'sh' else 'szse', response.url, None if rows else [*shared, 'code', 'name', 'quantity', 'substitute_flag', 'substitute_rule', 'premium_ratio', 'discount_ratio', 'creation_cash', 'redemption_cash', 'is_cash_row'])

# ---- SKILL.md block 45 (in 49 行 → out 23 行) ----
import requests
import re
import json

def eastmoney_stock_news(code: str, page_size: int=20) -> list[dict]:
    """
    东财个股新闻（JSONP 接口）。
    返回: [{title, content, time, source, url}]
    """
    cb = 'jQuery_news'
    url = 'https://search-api-web.eastmoney.com/search/jsonp'
    inner_params = json.dumps({'uid': '', 'keyword': code, 'type': ['cmsArticleWebOld'], 'client': 'web', 'clientType': 'web', 'clientVersion': 'curr', 'param': {'cmsArticleWebOld': {'searchScope': 'default', 'sort': 'default', 'pageIndex': 1, 'pageSize': page_size, 'preTag': '', 'postTag': ''}}}, separators=(',', ':'))
    params = {'cb': cb, 'param': inner_params}
    headers = {'User-Agent': UA, 'Referer': 'https://so.eastmoney.com/'}
    r = em_get(url, params=params, headers=headers, timeout=15)
    text = r.text
    json_str = text[text.index('(') + 1:text.rindex(')')]
    d = json.loads(json_str)
    rows = []
    articles = d.get('result', {}).get('cmsArticleWebOld', []) or []
    for a in articles:
        rows.append({'title': re.sub('<[^>]+>', '', a.get('title', '')), 'content': re.sub('<[^>]+>', '', a.get('content', ''))[:200], 'time': a.get('date', ''), 'source': a.get('mediaName', ''), 'url': a.get('url', '')})
    return rows

# ---- SKILL.md block 46 (in 35 行 → out 22 行) ----
import requests
import hashlib
from datetime import datetime

def cls_telegraph(page_size: int=50) -> list[dict]:
    """
    财联社电报（全市场实时快讯）。v1 API + 本地签名，零 key。
    返回: [{title, content, time}]  time 已转为 'YYYY-MM-DD HH:MM:SS'
    """
    params = {'appName': 'CailianpressWeb', 'os': 'web', 'sv': '7.7.5', 'last_time': '', 'refresh_type': '1', 'rn': str(page_size)}
    qs = '&'.join((f'{k}={params[k]}' for k in sorted(params)))
    sign = hashlib.md5(hashlib.sha1(qs.encode()).hexdigest().encode()).hexdigest()
    url = f'https://www.cls.cn/v1/roll/get_roll_list?{qs}&sign={sign}'
    headers = {'User-Agent': UA, 'Referer': 'https://www.cls.cn/'}
    r = requests.get(url, headers=headers, timeout=10)
    d = r.json()
    rows = []
    for item in (d.get('data') or {}).get('roll_data') or []:
        ts = item.get('ctime')
        t = datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M:%S') if ts else ''
        rows.append({'title': item.get('title', '') or item.get('brief', ''), 'content': item.get('content', '') or item.get('brief', ''), 'time': t})
    return rows

# ---- SKILL.md block 47 (in 34 行 → out 17 行) ----
import requests
import uuid

def eastmoney_global_news(page_size: int=50) -> list[dict]:
    """
    东方财富全球财经资讯（7x24 滚动）。
    返回: [{title, summary, time}]
    """
    url = 'https://np-weblist.eastmoney.com/comm/web/getFastNewsList'
    params = {'client': 'web', 'biz': 'web_724', 'fastColumn': '102', 'sortEnd': '', 'pageSize': str(page_size), 'req_trace': str(uuid.uuid4())}
    headers = {'User-Agent': UA, 'Referer': 'https://kuaixun.eastmoney.com/'}
    r = em_get(url, params=params, headers=headers, timeout=10)
    d = r.json()
    rows = []
    for item in (d.get('data') or {}).get('fastNewsList') or []:
        rows.append({'title': item.get('title', ''), 'summary': item.get('summary', '')[:200], 'time': item.get('showTime', '')})
    return rows

# ---- SKILL.md block 48 (in 48 行 → out 39 行) ----
import re
from datetime import datetime, timedelta, timezone
WSCN_LIVES_URL = 'https://api-one-wscn.awtmt.com/apiv1/content/lives'
_CN_TZ = timezone(timedelta(hours=8))

@_v39_contract
def wallstreetcn_lives(channel='global-channel', limit=50, cursor=None):
    """华尔街见闻 7×24 快讯（新闻层第三来源，与 §5.2 财联社 / §5.3 东财互备）。

    channel: global-channel（要闻，默认）/ a-stock-channel（A 股）等频道名。
    limit ≤ 100。翻页：把返回表的 attrs['next_cursor'] 传给下一次的 cursor。
    importance 取见闻的 score 字段：实测只有 1 / 2，100 条里约 6 条为 2（头条级快讯）。时间为北京时间。
    """
    if not re.fullmatch('[a-z0-9-]+-channel', str(channel)):
        raise ValueError("channel 形如 'global-channel' / 'a-stock-channel'")
    if not 1 <= int(limit) <= 100:
        raise ValueError('limit 范围 1–100')
    params = {'channel': channel, 'limit': int(limit)}
    if cursor:
        params['cursor'] = cursor
    response = _v39_http(WSCN_LIVES_URL, params=params)
    payload = _v39_json(response)
    if not isinstance(payload, dict) or payload.get('code') != 20000 or (not isinstance(payload.get('data'), dict)):
        raise RuntimeError(f'华尔街见闻返回错误: {str(payload)[:200]}')
    items = _v39_rows(payload['data'].get('items'), '华尔街见闻快讯的 items')
    rows = []
    try:
        for item in items:
            stamp = item['display_time']
            if isinstance(stamp, bool) or not isinstance(stamp, (int, float)):
                raise TypeError(f'display_time={stamp!r}')
            rows.append({'id': item['id'], 'time': datetime.fromtimestamp(stamp, _CN_TZ).strftime('%Y-%m-%d %H:%M:%S'), 'title': item.get('title') or '', 'content': (item.get('content_text') or '').strip(), 'importance': item.get('score'), 'channels': ','.join(_v39_labels(item.get('channels'), '快讯 channels')), 'url': item.get('uri') or ''})
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError, OSError) as exc:
        raise RuntimeError(f'华尔街见闻快讯条目格式改变: {type(exc).__name__}: {exc}') from exc
    if not rows:
        raise RuntimeError(f'华尔街见闻 {channel} 返回 0 条（频道名可能不存在）')
    frame = _v39_frame(rows, 'wallstreetcn', response.url)
    frame.attrs['next_cursor'] = payload['data'].get('next_cursor')
    return frame

# ---- SKILL.md block 49 (in 59 行 → out 50 行) ----
import html as _html
import re
import time
CCTV_DAY_URL = 'https://tv.cctv.com/lm/xwlb/day/{ymd}.shtml'

def _cctv_body(url):
    text = _v39_http(url).content.decode('utf-8', 'replace')
    if len(text) < 1000 and 'error.html' in text:
        return None
    match = re.search('<div class="content_area"[^>]*>(.*?)</div>', text, re.S) or re.search('<div class="cnt_bd"[^>]*>(.*?)</div>', text, re.S)
    if not match:
        raise RuntimeError(f'新闻联播正文页结构改变: {url}')
    body = re.sub('</p>|<br\\s*/?>', '\n', match.group(1))
    body = _html.unescape(re.sub('<[^>]+>', '', body))
    body = '\n'.join((line.strip() for line in body.splitlines() if line.strip()))
    return re.sub('^央视网消息\\s*[（(]新闻联播[)）]\\s*[：:]', '', body)

@_v39_contract
def cctv_news(date, with_content=True):
    """央视《新闻联播》当日条目（央视网官方页面）— 标题 + 文字稿。

    with_content=True 会逐条打开详情页取正文（约 15 次请求）；False 只要标题和链接。
    个别老视频已被下架，其 content 为 None（标题仍在）。
    内容以时政为主：可用于政策信号研究，**做短视频文案时不要引用**。
    """
    ymd = _v39_date(date).replace('-', '')
    url = CCTV_DAY_URL.format(ymd=ymd)
    response = _v39_http(url, allow_status=(404,))
    if response.status_code == 404:
        raise ValueError(f'{date} 没有新闻联播页面（日期过早或尚未发布，当晚约 20:00 后更新）')
    text = response.content.decode('utf-8', 'replace')
    rows = []
    for chunk in text.split('<li')[1:]:
        link = re.search('href="([^"]*/VIDE[^"]+)"', chunk)
        if not link:
            continue
        href = link.group(1)
        title = re.search('title="([^"]+)"', chunk) or re.search('class="title">(.*?)</div>', chunk, re.S) or re.search('<a[^>]*>(.*?)</a>', chunk, re.S)
        title = _html.unescape(re.sub('<[^>]+>', '', title.group(1))).strip() if title else ''
        if not title or re.match('《新闻联播》\\s*\\d{8}|新闻联播完整版', title):
            continue
        title = re.sub('^\\[视频\\]', '', title).strip()
        rows.append({'date': _v39_date(ymd), 'title': title, 'url': 'https:' + href if href.startswith('//') else href})
    if not rows:
        raise RuntimeError(f'新闻联播 {ymd} 页面没有解析出条目，结构可能已变')
    if with_content:
        for row in rows:
            row['content'] = _cctv_body(row['url'])
            time.sleep(0.2)
    return _v39_frame(rows, 'cctv', url)

# ---- SKILL.md block 51 (in 14 行 → out 1 行) ----
from mootdx.quotes import Quotes

# ---- SKILL.md block 52 (in 11 行 → out 1 行) ----
from mootdx.quotes import Quotes

# ---- SKILL.md block 53 (in 33 行 → out 14 行) ----
import requests

def eastmoney_stock_info(code: str) -> dict:
    """
    东财个股基本面信息。
    返回: {code, name, industry, total_shares, float_shares, mcap, float_mcap, list_date}
    """
    market_code = em_market_code(code)
    url = 'https://push2.eastmoney.com/api/qt/stock/get'
    params = {'fltt': '2', 'invt': '2', 'fields': 'f57,f58,f84,f85,f127,f116,f117,f189,f43', 'secid': f'{market_code}.{code}'}
    headers = {'User-Agent': UA}
    r = em_get(url, params=params, headers=headers, timeout=10)
    d = r.json().get('data', {})
    return {'code': d.get('f57', ''), 'name': d.get('f58', ''), 'industry': d.get('f127', ''), 'total_shares': d.get('f84', 0), 'float_shares': d.get('f85', 0), 'mcap': d.get('f116', 0), 'float_mcap': d.get('f117', 0), 'list_date': str(d.get('f189', '')), 'price': d.get('f43', 0)}

# ---- SKILL.md block 54 (in 56 行 → out 34 行) ----
import requests

def sina_financial_report(code: str, report_type: str='lrb', num: int=8) -> list[dict]:
    """
    新浪财报三表。
    code: 6位代码
    report_type: "fzb"(资产负债表) / "lrb"(利润表) / "llb"(现金流量表)
    num: 取最近 N 期（默认 8 期）
    返回: 按报告期倒序的记录列表，每期一条 dict：
          {"报告期": "2026-03-31", "<科目>": "<值>", "<科目>_同比": <同比>, ...}
          （item_value 为新浪原始字符串数值，仅在有同比时附 "_同比" 键）
    """
    prefix = get_prefix(code)
    paper_code = f'{prefix}{code}'
    url = 'https://quotes.sina.cn/cn/api/openapi.php/CompanyFinanceService.getFinanceReport2022'
    params = {'paperCode': paper_code, 'source': report_type, 'type': '0', 'page': '1', 'num': str(num)}
    headers = {'User-Agent': UA}
    r = requests.get(url, params=params, headers=headers, timeout=15)
    _j = r.json() or {}
    report_list = ((_j.get('result') or {}).get('data') or {}).get('report_list') or {}
    rows = []
    for period in sorted(report_list.keys(), reverse=True)[:num]:
        obj = report_list[period]
        rec = {'报告期': f'{period[:4]}-{period[4:6]}-{period[6:8]}'}
        for it in obj.get('data', []) or []:
            title = it.get('item_title', '')
            if not title or it.get('item_value') is None:
                continue
            rec[title] = it.get('item_value')
            tongbi = it.get('item_tongbi')
            if tongbi not in (None, ''):
                rec[title + '_同比'] = tongbi
        rows.append(rec)
    return rows

# ---- SKILL.md block 55 (in 69 行 → out 43 行) ----
from contextlib import contextmanager
import baostock as bs
import pandas as pd

@contextmanager
def bs_session():
    """baostock 登录会话 — 必须用上下文管理器，异常路径也保证 logout"""
    lg = bs.login()
    if lg.error_code != '0':
        raise RuntimeError(f'baostock 登录失败: {lg.error_code} {lg.error_msg}')
    try:
        yield
    finally:
        bs.logout()

def _rs_to_df(rs) -> pd.DataFrame:
    """baostock ResultData → DataFrame；错误码转异常，绝不静默返回空表"""
    if rs.error_code != '0':
        raise RuntimeError(f'baostock 查询失败: {rs.error_code} {rs.error_msg}')
    rows = []
    while rs.next():
        rows.append(rs.get_row_data())
    return pd.DataFrame(rows, columns=rs.fields)

def _bs_code(code: str) -> str:
    """6位代码 → baostock 格式；北交所在登录前就拦掉"""
    code = str(code).zfill(6)
    if code[:2] in ('60', '68', '90'):
        return f'sh.{code}'
    if code[:2] in ('00', '30', '20'):
        return f'sz.{code}'
    raise ValueError(f'baostock 不支持该代码: {code}（北交所 4/8/92/920 号段会被服务端拒绝，报 10004011 股票代码未标识sh或sz）。北交所估值请改用 §1.1 腾讯当日快照。')

def baostock_valuation_history(code: str, start_date: str, end_date: str) -> pd.DataFrame:
    """估值历史序列 — PE/PB/PS/PCF + 换手率 + 停牌 + ST，日频"""
    bs_code = _bs_code(code)
    fields = 'date,code,close,peTTM,pbMRQ,psTTM,pcfNcfTTM,turn,tradestatus,isST'
    with bs_session():
        rs = bs.query_history_k_data_plus(bs_code, fields, start_date=start_date, end_date=end_date, frequency='d', adjustflag='3')
        df = _rs_to_df(rs)
    for c in ('close', 'peTTM', 'pbMRQ', 'psTTM', 'pcfNcfTTM', 'turn'):
        df[c] = pd.to_numeric(df[c], errors='coerce')
    return df

# ---- SKILL.md block 56 (in 13 行 → out 6 行) ----
def baostock_stock_basic(code: str) -> dict:
    """标的基本信息 — ipoDate(上市日) / outDate(退市日，在市为空) / status(1=上市 0=退市)"""
    bs_code = _bs_code(code)
    with bs_session():
        df = _rs_to_df(bs.query_stock_basic(code=bs_code))
    return df.iloc[0].to_dict() if not df.empty else {}

# ---- SKILL.md block 57 (in 65 行 → out 33 行) ----
import io
from typing import Optional
import pandas as pd
import requests
SW_URL = 'https://www.swsresearch.com/swindex/pdf/SwClass2021/StockClassifyUse_stock.xls'

def sw_industry_history() -> pd.DataFrame:
    """申万行业归属变迁史 — 每只股票每次行业调整一行"""
    try:
        r = requests.get(SW_URL, headers={'User-Agent': 'Mozilla/5.0'}, timeout=60)
        r.raise_for_status()
    except requests.exceptions.SSLError as e:
        raise RuntimeError(f'申万站点 SSL 握手失败。2026-08 实测其证书链正常，若你遇到此错误，多半是本机 CA 包过旧或中间人代理：先试 `pip install -U certifi`。原始错误: {e}') from e
    df = pd.read_excel(io.BytesIO(r.content))
    df = df.rename(columns={'股票代码': 'code', '计入日期': 'start_date', '行业代码': 'industry_code', '更新日期': 'update_date'})
    missing = {'code', 'start_date', 'industry_code'} - set(df.columns)
    if missing:
        raise RuntimeError(f'申万表结构变了，缺列 {sorted(missing)}；实际列={list(df.columns)}')
    df['code'] = df['code'].astype(str).str.zfill(6)
    df['industry_code'] = df['industry_code'].astype(str).str.zfill(6)
    df['l1_code'] = df['industry_code'].str[:2] + '0000'
    df['l2_code'] = df['industry_code'].str[:4] + '00'
    df['start_date'] = pd.to_datetime(df['start_date'], errors='coerce')
    return df.sort_values(['code', 'start_date']).reset_index(drop=True)

def sw_industry_as_of(df: pd.DataFrame, code: str, as_of: str) -> Optional[dict]:
    """某只股票在 as_of 日所属的申万行业（取不晚于该日的最后一次调整）"""
    code = str(code).zfill(6)
    sub = df[(df['code'] == code) & (df['start_date'] <= pd.Timestamp(as_of))]
    if sub.empty:
        return None
    row = sub.iloc[-1]
    return {'code': code, 'as_of': as_of, 'industry_code': row['industry_code'], 'l1_code': row['l1_code'], 'l2_code': row['l2_code'], 'since': row['start_date'].strftime('%Y-%m-%d')}

# ---- SKILL.md block 58 (in 104 行 → out 83 行) ----
import requests
EM_CLIST_HOSTS = ['https://push2.eastmoney.com', 'https://push2delay.eastmoney.com']

def _em_clist_all(fs, fields, page_size=100):
    """东财 clist 全量翻页。主域网络失败时换 push2delay（同一接口，行情延迟约 15 分钟）。
    网络层全部失败抛 requests.ConnectionError；服务端返回异常内容（含非 JSON 的错误页）抛 RuntimeError，
    不换域重试，也不会让 st_stock_list 退到只有沪深的备胎。"""
    errors = []
    for host in EM_CLIST_HOSTS:
        url = host + '/api/qt/clist/get'
        rows, page, total = ([], 1, None)
        try:
            while True:
                response = em_get(url, params={'pn': page, 'pz': page_size, 'po': 1, 'np': 1, 'fltt': 2, 'invt': 2, 'fid': 'f12', 'fs': fs, 'fields': fields}, timeout=15)
                response.raise_for_status()
                payload = _v39_json(response)
                data = payload.get('data') if isinstance(payload, dict) else None
                if not isinstance(data, dict) or payload.get('rc') != 0 or (not data):
                    raise RuntimeError(f'东财 clist 返回异常或无数据（fs={fs}）: {str(payload)[:100]}')
                page_total = _v39_count(data.get('total'), f'东财 clist total（fs={fs}）')
                diff = _v39_rows(data.get('diff'), f'东财 clist 的 diff（fs={fs}）')
                if total is None:
                    total = page_total
                elif page_total != total:
                    raise RuntimeError(f'东财 clist 翻页时 total 从 {total} 变成 {page_total}，请重试')
                rows.extend(diff)
                if not diff or len(rows) >= total:
                    break
                page += 1
        except requests.RequestException as exc:
            errors.append(f'{host}: {type(exc).__name__}')
            continue
        if len(rows) != total:
            raise RuntimeError(f'东财 clist 翻页后 {len(rows)} 条，与 total={total} 不符')
        return (rows, url)
    raise requests.ConnectionError('东财 push2 / push2delay 均不可达: ' + '; '.join(errors))

@_v39_contract
def st_stock_list():
    """全市场 ST / *ST 名单（风险警示）— 当日快照。

    沪深：东财「风险警示板」过滤（含 B 股）；北交所：东财不纳入该过滤，改为拉北交所全表按名称筛。
    东财两个域名都连不上时退到 baostock 证券列表按名称筛（**只有沪深、没有价格**，attrs 里注明）。
    price / pct_change 在走 push2delay 时约有 15 分钟延迟（source_url 可看出走的是哪个域）。
    """
    fields = 'f12,f13,f14,f2,f3'
    try:
        shsz, url = _em_clist_all('m:0+f:4,m:1+f:4', fields)
        bj, bj_url = _em_clist_all('m:0+t:81+s:2048', fields)
    except requests.ConnectionError as exc:
        return _st_list_baostock(str(exc))
    if not shsz or not bj:
        raise RuntimeError(f'东财风险警示板 {len(shsz)} 条、北交所全表 {len(bj)} 条，有一边为空，不能当成沪深京完整名单')
    if bj_url != url:
        url = url + ' | ' + bj_url
    rows = []
    for rec, is_bj in [(r, False) for r in shsz] + [(r, True) for r in bj]:
        code, market_id, name = (rec['f12'], rec['f13'], str(rec['f14']).strip())
        if not re.fullmatch('[0-9]{6}', str(code)) or isinstance(market_id, bool) or market_id not in (0, 1):
            raise RuntimeError(f'东财 clist 返回了认不出的代码 / 市场号: f12={code!r} f13={market_id!r}')
        if not name:
            raise RuntimeError(f'东财 clist 里 {code} 没有名称，ST 判定要靠名称，不能当成完整名单')
        if is_bj and 'ST' not in name.upper():
            continue
        rows.append({'code': code, 'market': 'bj' if is_bj else 'sh' if market_id == 1 else 'sz', 'name': name, 'st_type': '*ST' if name.startswith('*') else 'ST', 'price': _v39_num(rec.get('f2')), 'pct_change': _v39_num(rec.get('f3'))})
    frame = _v39_frame(rows, 'eastmoney', url)
    if frame.empty or frame.duplicated(['code']).any():
        raise RuntimeError('ST 名单为空或代码重复，不能当成完整快照')
    frame.attrs['coverage'] = '沪深京'
    return frame

def _st_list_baostock(reason):
    import baostock as bs
    with bs_session():
        basic = _rs_to_df(bs.query_stock_basic(code_name='ST'))
    picked = basic[(basic['type'] == '1') & (basic['status'] == '1') & basic['code_name'].str.upper().str.contains('ST')]
    rows = [{'code': c.split('.')[1], 'market': c.split('.')[0], 'name': n, 'st_type': '*ST' if n.startswith('*') else 'ST', 'price': None, 'pct_change': None} for c, n in zip(picked['code'], picked['code_name'])]
    frame = _v39_frame(rows, 'baostock', 'baostock.query_stock_basic')
    if frame.empty:
        raise RuntimeError('baostock 证券列表里没有筛出 ST，结果不可信')
    frame.attrs['coverage'] = '沪深（东财不可达，baostock 不含北交所）'
    frame.attrs['fallback_reason'] = reason
    return frame

# ---- SKILL.md block 60 (in 35 行 → out 27 行) ----
from datetime import datetime, timedelta, timezone

@_v39_contract
def suspension_list(date=None):
    """某天处于停牌状态的沪深北股票：起止时间、停牌期限、原因、预计复牌日。默认今天。

    来源给的是「到那天还没结束的全部停牌」，会夹带以后才开始停的，这里按日期筛掉；所以查越早的日期要翻的页越多
    （2020 年约 2,100 条、11 秒）。expected_resume 为 None 表示没给复牌日（重组、连续停牌常见）。没有停牌时返回空表。
    """
    day = _v39_date(date) if date else datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    report = 'RPT_CUSTOM_SUSPEND_DATA_INTERFACE'
    records = _em_datacenter_strict(report, f"""(MARKET="全部")(DATETIME='{day}')""", 'SUSPEND_START_DATE,SECURITY_CODE', '-1,1', max_rows=50000)
    if len(records) >= 50000:
        raise RuntimeError('东财停复牌超过 50,000 条，结果会被截断')
    rows, seen = ([], set())
    for rec in records:
        begin, finish = (_em_day(rec['SUSPEND_START_DATE']), _em_day(rec['SUSPEND_END_TIME']))
        if begin is None:
            raise RuntimeError(f"东财停复牌 {rec['SECURITY_CODE']} 没有停牌开始日期")
        key = (rec['SECUCODE'], rec['SUSPEND_START_TIME'], rec['SUSPEND_END_TIME'])
        if key in seen:
            raise RuntimeError(f"东财停复牌 {rec['SECUCODE']} 出现两次，翻页结果不可信")
        seen.add(key)
        if begin > day or (finish is not None and finish < day):
            continue
        rows.append({'date': day, 'code': rec['SECURITY_CODE'], 'name': rec['SECURITY_NAME_ABBR'], 'market': rec['TRADE_MARKET'], 'suspend_from': rec['SUSPEND_START_TIME'], 'suspend_to': rec['SUSPEND_END_TIME'], 'duration': rec['SUSPEND_EXPIRE'], 'reason': rec['SUSPEND_REASON'], 'expected_resume': _em_day(rec['PREDICT_RESUME_DATE'])})
    return _v39_frame(rows, 'eastmoney', DATACENTER_URL + '?reportName=' + report, ['date', 'code', 'name', 'market', 'suspend_from', 'suspend_to', 'duration', 'reason', 'expected_resume'])

# ---- SKILL.md block 62 (in 79 行 → out 41 行) ----
import requests
from datetime import datetime

def _cninfo_ts_to_date(ts):
    """巨潮 announcementTime 返回 Unix 毫秒整数，需转换为日期字符串。"""
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(ts / 1000).strftime('%Y-%m-%d')
    return str(ts)[:10] if ts else ''
_CNINFO_ORGID_MAP = {}

def _cninfo_orgid(code: str) -> str:
    """查股票真实 orgId。巨潮 orgId 并非统一 `gssx0{code}` 格式（如 601318→9900002221、
    601398→jjxt0000019、688017→9900041602），硬编码会导致大量股票（尤其 601xxx 段）
    返回 totalAnnouncement=0、查不到公告（#19）。优先动态查官方映射表，查不到再回退硬编码。"""
    global _CNINFO_ORGID_MAP
    if not _CNINFO_ORGID_MAP:
        try:
            r = requests.get('http://www.cninfo.com.cn/new/data/szse_stock.json', headers={'User-Agent': UA}, timeout=15)
            _CNINFO_ORGID_MAP = {s['code']: s['orgId'] for s in r.json().get('stockList', [])}
        except Exception as e:
            print(f'[WARN] 巨潮 orgId 映射表拉取失败，回退硬编码规则: {e}')
    org = _CNINFO_ORGID_MAP.get(code)
    if org:
        return org
    return f'gs{get_prefix(code)}0{code}'

def cninfo_announcements(code: str, page_size: int=30) -> list[dict]:
    """
    巨潮公告全文检索。
    返回: [{title, type, date, url}]
    """
    url = 'https://www.cninfo.com.cn/new/hisAnnouncement/query'
    org_id = _cninfo_orgid(code)
    payload = {'stock': f'{code},{org_id}', 'tabName': 'fulltext', 'pageSize': str(page_size), 'pageNum': '1', 'column': '', 'category': '', 'plate': '', 'seDate': '', 'searchkey': '', 'secid': '', 'sortName': '', 'sortType': '', 'isHLtitle': 'true'}
    headers = {'User-Agent': UA, 'Content-Type': 'application/x-www-form-urlencoded', 'Referer': 'https://www.cninfo.com.cn/new/disclosure', 'Origin': 'https://www.cninfo.com.cn'}
    r = requests.post(url, data=payload, headers=headers, timeout=15)
    d = r.json()
    rows = []
    for item in d.get('announcements', []) or []:
        rows.append({'title': item.get('announcementTitle', ''), 'type': item.get('announcementTypeName', ''), 'date': _cninfo_ts_to_date(item.get('announcementTime')), 'url': f"https://www.cninfo.com.cn/new/disclosure/detail?annoId={item.get('announcementId', '')}"})
    return rows

# ---- SKILL.md block 63 (in 5 行 → out 1 行) ----
from mootdx.quotes import Quotes

# ---- SKILL.md block 64 (in 83 行 → out 56 行) ----
import requests
ZTB_UT = '7eea3edcaed734bea9cbfc24409ed989'

def _fmt_zt_time(t) -> str:
    """涨停板时间整数 → HH:MM:SS（92500 → 09:25:00）。"""
    s = str(t).zfill(6)
    return f'{s[0:2]}:{s[2:4]}:{s[4:6]}'

def _em_zt_api(endpoint: str, sort: str, date: str) -> list[dict]:
    """东财涨停板行情中心通用请求（push2ex，走 em_get 限流）。
    endpoint: getTopicZTPool / getTopicZBPool / getTopicDTPool / getYesterdayZTPool
    返回 data.pool 原始列表（data 为 null = 非交易日 / 参数错）。"""
    url = f'https://push2ex.eastmoney.com/{endpoint}'
    params = {'ut': ZTB_UT, 'dpt': 'wz.ztzt', 'Pageindex': 0, 'pagesize': 10000, 'sort': sort, 'date': date}
    headers = {'User-Agent': UA, 'Referer': 'https://quote.eastmoney.com/'}
    try:
        r = em_get(url, params=params, headers=headers, timeout=10)
        return (r.json().get('data') or {}).get('pool') or []
    except Exception as e:
        print(f'[WARN] 涨停板池 {endpoint} 请求失败: {e}')
        return []

def em_zt_pool(date: str) -> list[dict]:
    """涨停池。date=YYYYMMDD（交易日）。
    返回每只: code/name/price/pct/amount/float_cap/turnover/limit_days(连板数)/
    first_seal/last_seal(封板时间)/seal_fund(封板资金,元)/break_times(炸板次数)/
    industry/zt_stat(N天M板)"""
    out = []
    for p in _em_zt_api('getTopicZTPool', 'fbt:asc', date):
        out.append({'code': p['c'], 'name': p['n'], 'price': p['p'] / 1000, 'pct': round(p['zdp'], 2), 'amount': p['amount'], 'float_cap': p['ltsz'], 'turnover': round(p['hs'], 2), 'limit_days': p['lbc'], 'first_seal': _fmt_zt_time(p['fbt']), 'last_seal': _fmt_zt_time(p['lbt']), 'seal_fund': p['fund'], 'break_times': p['zbc'], 'industry': p.get('hybk', ''), 'zt_stat': f"{(p.get('zttj') or {}).get('days', '?')}天{(p.get('zttj') or {}).get('ct', '?')}板"})
    return out

def em_zb_pool(date: str) -> list[dict]:
    """炸板池（涨停后开板）。返回 code/name/price/limit_price(涨停价)/pct/turnover/
    first_seal/break_times/amplitude(振幅)/speed(涨速)/industry/zt_stat"""
    out = []
    for p in _em_zt_api('getTopicZBPool', 'fbt:asc', date):
        out.append({'code': p['c'], 'name': p['n'], 'price': p['p'] / 1000, 'limit_price': p['ztp'] / 1000, 'pct': round(p['zdp'], 2), 'turnover': round(p['hs'], 2), 'first_seal': _fmt_zt_time(p['fbt']), 'break_times': p['zbc'], 'amplitude': round(p['zf'], 2), 'speed': round(p['zs'], 2), 'industry': p.get('hybk', ''), 'zt_stat': f"{(p.get('zttj') or {}).get('days', '?')}天{(p.get('zttj') or {}).get('ct', '?')}板"})
    return out

def em_dt_pool(date: str) -> list[dict]:
    """跌停池。返回 code/name/price/pct/turnover/pe/seal_fund(封单资金)/last_seal/
    board_amount(板上成交额)/dt_days(连续跌停)/open_times(开板次数)/industry"""
    out = []
    for p in _em_zt_api('getTopicDTPool', 'fund:asc', date):
        out.append({'code': p['c'], 'name': p['n'], 'price': p['p'] / 1000, 'pct': round(p['zdp'], 2), 'turnover': round(p['hs'], 2), 'pe': p.get('pe'), 'seal_fund': p['fund'], 'last_seal': _fmt_zt_time(p['lbt']), 'board_amount': p.get('fba'), 'dt_days': p.get('days'), 'open_times': p.get('oc'), 'industry': p.get('hybk', '')})
    return out

def em_yzt_pool(date: str) -> list[dict]:
    """昨日涨停池（昨涨停今表现，算晋级率/赚钱效应）。返回 code/name/price/
    pct(今日涨幅)/turnover/amplitude/speed/y_first_seal(昨封板时间)/
    y_limit_days(昨连板)/industry/zt_stat"""
    out = []
    for p in _em_zt_api('getYesterdayZTPool', 'zs:desc', date):
        out.append({'code': p['c'], 'name': p['n'], 'price': p['p'] / 1000, 'pct': round(p['zdp'], 2), 'turnover': round(p['hs'], 2), 'amplitude': round(p['zf'], 2), 'speed': round(p['zs'], 2), 'y_first_seal': _fmt_zt_time(p['yfbt']), 'y_limit_days': p['ylbc'], 'industry': p.get('hybk', ''), 'zt_stat': f"{(p.get('zttj') or {}).get('days', '?')}天{(p.get('zttj') or {}).get('ct', '?')}板"})
    return out

# ---- SKILL.md block 65 (in 33 行 → out 20 行) ----
from datetime import datetime

def ths_limit_up_pool(date: str) -> list[dict]:
    """同花顺涨停揭秘（涨停原因 + 封板质量增强源）。date=YYYYMMDD。
    返回每只: code/name/price/pct/reason(涨停原因题材)/board_type(换手板/一字板/T字板)/
    seal_rate(封板成功率,0~1)/break_times(炸板次数)/seal_amount(封单额,元)/
    high_days(几天几板)/first_time(首次涨停时间)/is_again(是否回封 0/1)"""
    url = 'https://data.10jqka.com.cn/dataapi/limit_up/limit_up_pool'
    params = {'page': 1, 'limit': 200, 'field': '199112,10,9001,330323,330324,330325,9002,330329,133971,133970,1968584,3475914,9003,9004', 'filter': 'HS,GEM2STAR', 'order_field': '330324', 'order_type': '0', 'date': date}
    try:
        r = requests.get(url, params=params, headers={'User-Agent': UA}, timeout=10)
        info = (r.json().get('data') or {}).get('info', [])
    except Exception as e:
        print(f'[WARN] 同花顺涨停揭秘请求失败: {e}')
        return []
    out = []
    for it in info:
        ft = it.get('first_limit_up_time')
        out.append({'code': it.get('code'), 'name': it.get('name'), 'price': it.get('latest'), 'pct': it.get('change_rate'), 'reason': it.get('reason_type', ''), 'board_type': it.get('limit_up_type', ''), 'seal_rate': it.get('limit_up_suc_rate'), 'break_times': it.get('open_num') or 0, 'seal_amount': it.get('order_amount'), 'high_days': it.get('high_days', ''), 'first_time': datetime.fromtimestamp(int(ft)).strftime('%H:%M:%S') if ft else '', 'is_again': it.get('is_again_limit')})
    return out

# ---- SKILL.md block 66 (in 18 行 → out 8 行) ----
def limit_up_sentiment(date: str) -> dict:
    """打板情绪温度计：连板梯队 + 炸板率 + 涨跌停对比。"""
    zt, zb, dt = (em_zt_pool(date), em_zb_pool(date), em_dt_pool(date))
    ladder = {}
    for s in zt:
        ladder[s['limit_days']] = ladder.get(s['limit_days'], 0) + 1
    zt_n, zb_n = (len(zt), len(zb))
    return {'date': date, 'zt_count': zt_n, 'zb_count': zb_n, 'dt_count': len(dt), 'break_rate': round(zb_n / (zt_n + zb_n) * 100, 1) if zt_n + zb_n else 0, 'max_height': max((s['limit_days'] for s in zt), default=0), 'ladder': dict(sorted(ladder.items()))}

# ---- SKILL.md block 67 (in 48 行 → out 25 行) ----
from datetime import datetime, timedelta, timezone
CN_TZ = timezone(timedelta(hours=8))

def cn_today() -> str:
    """北京时间的今天（YYYY-MM-DD）。"""
    return datetime.now(CN_TZ).date().isoformat()
MONITOR_URL = 'https://mobappconfig.securities.eastmoney.com/emcfg/stock_monitor.json'
_MONITOR_MARKET = {'1': 'SH', '0': 'SZ', 'B': 'BJ'}

def em_stock_monitor(only_active: bool=True) -> list[dict]:
    """东财重点监控池。
    only_active=True 只留今天仍在监控窗口内的（按 VALIDATESTARTDATE~VALIDATEENDDATE 过滤）。
    返回: [{code, name, market, start, end, link}]
    """
    r = em_get(MONITOR_URL, headers={'Referer': 'https://vipmoney.eastmoney.com/'}, timeout=20)
    rows = r.json() or []
    today = cn_today()
    out = []
    for x in rows:
        start, end = (x.get('VALIDATESTARTDATE', ''), x.get('VALIDATEENDDATE', ''))
        if only_active and (not start <= today <= end):
            continue
        raw_mkt = str(x.get('MARKET', '')).upper()
        out.append({'code': x.get('STKCODE', ''), 'name': x.get('STKNAME', ''), 'market': _MONITOR_MARKET.get(raw_mkt, f'?{raw_mkt}'), 'start': start, 'end': end, 'link': x.get('LINK_URL', '')})
    return out

# ---- SKILL.md block 68 (in 93 行 → out 38 行) ----
ANOMALY_BASE = 'https://dycalchis.eastmoney.com/price-anomaly'
HQ_PARAMS = {'team': 'h5', 'product': 'EastMoney', 'client': 'WAP', 'version': '9001', 'name': 'WAP', 'user': '123'}
ANOMALY_RULES = {1: '主板连续10个交易日内4次出现同向异常波动', 2: '创业板连续10个交易日内3次出现同向异常波动', 3: '科创板连续10个交易日内3次出现同向异常波动', 4: '连续十个交易日内日收盘价涨跌幅偏离值累计达到+100%', 5: '连续十个交易日内日收盘价涨跌幅偏离值累计达到-50%', 6: '连续三十个交易日内日收盘价涨跌幅偏离值累计达到+200%', 7: '连续三十个交易日内日收盘价涨跌幅偏离值累计达到-70%', 8: '北交所连续10个交易日内3次出现同向异常波动', 40: '连续十个交易日内日收盘价涨跌幅偏离值累计达到+150%', 50: '连续十个交易日内日收盘价涨跌幅偏离值累计达到-60%', 60: '连续30个交易日内日收盘价涨跌幅偏离值累计达到+300%', 70: '连续30个交易日内日收盘价涨跌幅偏离值累计达到-75%'}

def _anomaly_market(code, m, board=None) -> str:
    """异动记录 → 交易所。
    ⚠️ 不能只看 m：东财体系里**北交所与深市同为 m=0**（拉北交所清单用的就是 `m:0+t:81`），
       只按 `m==1 else "SZ"` 会把北交所标的错标成 SZ——而异动规则码 8 正是北交所专用，
       说明北交所记录确实会出现在本接口。代码号段无歧义，优先用它判。
    """
    c = str(code or '')
    if c.startswith(('4', '8', '92')) or board == 8:
        return 'BJ'
    return 'SH' if m == 1 else 'SZ'

def _anomaly_get(path: str, page_size: int, page_no: int, **extra) -> dict:
    params = {**HQ_PARAMS, 'pageSize': str(page_size), 'pageNo': str(page_no), **extra}
    r = em_get(f'{ANOMALY_BASE}/{path}', params=params, headers={'Referer': 'https://vipmoney.eastmoney.com/'}, timeout=20)
    d = r.json()
    if d.get('result') != 0:
        raise RuntimeError(f"东财异动接口拒绝: result={d.get('result')} msg={d.get('msg')!r}")
    return d

def em_price_anomaly(page_size: int=200, page_no: int=1) -> dict:
    """日内异动明细（price-anomaly/list）。返回 {date, items:[...]}"""
    d = _anomaly_get('list', page_size, page_no)
    items = []
    for x in d.get('data') or []:
        e = x.get('e')
        key = e * 10 if x.get('s') == 6 and e in (4, 5, 6, 7) else e
        items.append({'code': x.get('c'), 'name': x.get('n'), 'market': _anomaly_market(x.get('c'), x.get('m'), x.get('s')), 'change_pct': x.get('a'), 'deviation': x.get('x'), 'days': x.get('d'), 'board': x.get('s'), 'rule_code': key, 'rule': ANOMALY_RULES.get(key, f'未知规则码 {key}'), 'is_today': x.get('o') != 2})
    return {'date': str(d.get('date', '')), 'pages': d.get('pages', 0), 'items': items}

def em_price_anomaly_count(page_size: int=50, page_no: int=1, sort_key: str='', sort_dir: str='') -> dict:
    """异动统计（price-anomaly/count）：按标的聚合的异动次数 + 现价。"""
    d = _anomaly_get('count', page_size, page_no, sortKey=sort_key, sortDir=sort_dir)
    items = [{'code': x.get('c'), 'name': x.get('n'), 'market': _anomaly_market(x.get('c'), x.get('m'), x.get('s')), 'price': x.get('p'), 'change_pct': x.get('a'), 'times': x.get('t'), 'deviation': x.get('x'), 'days': x.get('d'), 'board': x.get('s')} for x in d.get('data') or []]
    return {'date': str(d.get('date', '')), 'pages': d.get('pages', 0), 'items': items}

# ---- SKILL.md block 69 (in 70 行 → out 51 行) ----
import requests
SINA_OPT_HDR = {'Referer': 'https://stock.finance.sina.com.cn/', 'User-Agent': UA}

def _opt_f(x):
    try:
        return float(x)
    except Exception:
        return x

def _sina_opt_list(param: str) -> list:
    """新浪 hq.sinajs.cn 取值（GBK，逗号分隔，去 var hq_str_XXX="..." 壳）。"""
    r = requests.get(f'https://hq.sinajs.cn/list={param}', headers=SINA_OPT_HDR, timeout=10)
    r.encoding = 'gbk'
    t = r.text
    return t.split('"')[1].split(',') if '"' in t else []

def sina_option_codes(underlying: str='510050', call: bool=True) -> dict:
    """ETF期权合约清单。underlying: 510050/510300/588000/510500。call=True认购/False认沽。
    返回 {月份YYMM: [合约代码,...]}，第一个 key 即近月。"""
    cate = {'510050': '50ETF', '510300': '300ETF', '588000': '科创50ETF', '510500': '500ETF'}.get(underlying, '50ETF')
    url = f'https://stock.finance.sina.com.cn/futures/api/openapi.php/StockOptionService.getStockName?exchange=null&cate={cate}'
    try:
        months = requests.get(url, headers=SINA_OPT_HDR, timeout=10).json()['result']['data']['contractMonth']
    except Exception as e:
        print(f'[WARN] 期权月份获取失败: {e}')
        return {}
    months = [m.replace('-', '')[2:] for m in months[1:]]
    flag = 'OP_UP_' if call else 'OP_DOWN_'
    out = {}
    for m in months:
        codes = [c.replace('CON_OP_', '') for c in _sina_opt_list(f'{flag}{underlying}{m}') if c.startswith('CON_OP_')]
        if codes:
            out[m] = codes
    return out

def sina_option_tquote(code: str) -> dict:
    """期权T型报价。返回 bid_vol/bid/last/ask/ask_vol/open_interest(持仓量)/pct/
    strike(行权价)/prev_close/open/limit_up/limit_down/name/amplitude/high/low/volume/amount。"""
    v = _sina_opt_list(f'CON_OP_{code}')
    if len(v) < 43:
        return {}
    return {'bid_vol': _opt_f(v[0]), 'bid': _opt_f(v[1]), 'last': _opt_f(v[2]), 'ask': _opt_f(v[3]), 'ask_vol': _opt_f(v[4]), 'open_interest': _opt_f(v[5]), 'pct': _opt_f(v[6]), 'strike': _opt_f(v[7]), 'prev_close': _opt_f(v[8]), 'open': _opt_f(v[9]), 'limit_up': _opt_f(v[10]), 'limit_down': _opt_f(v[11]), 'name': v[37], 'amplitude': _opt_f(v[38]), 'high': _opt_f(v[39]), 'low': _opt_f(v[40]), 'volume': _opt_f(v[41]), 'amount': _opt_f(v[42])}

def sina_option_greeks(code: str) -> dict:
    """期权希腊字母 + 隐含波动率。返回 name/volume/delta/gamma/theta/vega/
    iv(隐含波动率,小数)/high/low/trade_code/strike/last/theory(理论价值)。"""
    raw = _sina_opt_list(f'CON_SO_{code}')
    if len(raw) < 16:
        return {}
    v = [raw[0]] + raw[4:]
    return {'name': v[0], 'volume': _opt_f(v[1]), 'delta': _opt_f(v[2]), 'gamma': _opt_f(v[3]), 'theta': _opt_f(v[4]), 'vega': _opt_f(v[5]), 'iv': _opt_f(v[6]), 'high': _opt_f(v[7]), 'low': _opt_f(v[8]), 'trade_code': v[9], 'strike': _opt_f(v[10]), 'last': _opt_f(v[11]), 'theory': _opt_f(v[12])}

# ---- SKILL.md block 70 (in 37 行 → out 24 行) ----
import requests
from datetime import datetime

def cninfo_irm(code: str, page_size: int=30, page_num: int=1) -> list[dict]:
    """互动易问答（巨潮，深市公司）。code: 6位代码。沪市公司实测返回 0 条，请用 §10.3 sse_e_interaction()。
    返回每条: code/company/question(投资者提问)/answer(公司回复,None=未回复)/
    answerer(回答方)/ask_time。"""
    try:
        r1 = requests.post('https://irm.cninfo.com.cn/newircs/index/queryKeyboardInfo', data={'keyWord': code}, headers={'User-Agent': UA}, timeout=10)
        d1 = r1.json().get('data') or []
        if not d1:
            return []
        org_id = d1[0].get('secid')
        params = {'_t': 1, 'stockcode': code, 'orgId': org_id, 'pageSize': page_size, 'pageNum': page_num, 'keyWord': '', 'startDay': '', 'endDay': ''}
        r2 = requests.post('https://irm.cninfo.com.cn/newircs/company/question', params=params, headers={'User-Agent': UA}, timeout=10)
        rows = r2.json().get('rows') or []
    except Exception as e:
        print(f'[WARN] 互动易请求失败: {e}')
        return []
    out = []
    for it in rows:
        pd = it.get('pubDate')
        out.append({'code': it.get('stockCode'), 'company': it.get('companyShortName'), 'question': it.get('mainContent'), 'answer': it.get('attachedContent'), 'answerer': it.get('attachedAuthor'), 'ask_time': datetime.fromtimestamp(pd / 1000).strftime('%Y-%m-%d %H:%M') if pd else ''})
    return out

# ---- SKILL.md block 71 (in 72 行 → out 51 行) ----
EM_HOT_BODY = {'appId': 'appId01', 'globalId': '786e4c21-70dc-435a-93bb-38'}

def ths_hot_list(period: str='hour') -> list[dict]:
    """同花顺热榜（单接口拿名称+人气+概念标签+排名变化）。period: hour/day。
    返回每只: rank/code/name/heat(人气值)/pct/rank_chg(排名变化)/concepts(概念标签)/tag。"""
    try:
        r = requests.get('https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/stock', params={'stock_type': 'a', 'type': period, 'list_type': 'normal'}, headers={'User-Agent': UA}, timeout=10)
        lst = (r.json().get('data') or {}).get('stock_list') or []
    except Exception as e:
        print(f'[WARN] 同花顺热榜失败: {e}')
        return []
    out = []
    for it in lst:
        tag = it.get('tag') or {}
        out.append({'rank': it.get('order'), 'code': it.get('code'), 'name': it.get('name'), 'heat': it.get('rate'), 'pct': it.get('rise_and_fall'), 'rank_chg': it.get('hot_rank_chg'), 'concepts': tag.get('concept_tag') or [], 'tag': tag.get('popularity_tag', '')})
    return out

def em_hot_rank(top: int=50) -> list[dict]:
    """东财人气榜（排名 + 排名变化 + 名称/价格）。返回 rank/code/name/price/pct/rank_chg。"""
    try:
        r = requests.post('https://emappdata.eastmoney.com/stockrank/getAllCurrentList', json={**EM_HOT_BODY, 'marketType': '', 'pageNo': 1, 'pageSize': top}, headers={'User-Agent': UA}, timeout=10)
        data = r.json().get('data') or []
        if not data:
            return []
        secids = [('0.' if it['sc'].startswith('SZ') else '1.') + it['sc'][2:] for it in data]
        u = requests.get('https://push2.eastmoney.com/api/qt/ulist.np/get', params={'ut': 'f057cbcbce2a86e2866ab8877db1d059', 'fltt': 2, 'invt': 2, 'fields': 'f14,f3,f12,f2', 'secids': ','.join(secids)}, headers={'User-Agent': UA, 'Referer': 'https://quote.eastmoney.com/'}, timeout=10)
        diff = (u.json().get('data') or {}).get('diff') or []
        if isinstance(diff, dict):
            diff = list(diff.values())
        nm = {x['f12']: (x.get('f14'), x.get('f2'), x.get('f3')) for x in diff}
    except Exception as e:
        print(f'[WARN] 东财人气榜失败: {e}')
        return []
    out = []
    for it in data:
        code = it['sc'][2:]
        name, price, pct = nm.get(code, ('', None, None))
        out.append({'rank': it['rk'], 'code': code, 'name': name, 'price': price, 'pct': pct, 'rank_chg': it.get('hisRc')})
    return out

def em_hot_concept(code: str) -> list[dict]:
    """东财个股热门概念命中（这只票当下被市场归到哪些概念在炒）。
    返回 [{concept, bk, hit(命中热度)}, ...]，按热度降序。"""
    try:
        prefix = get_prefix(code).upper()
        r = requests.post('https://emappdata.eastmoney.com/stockrank/getHotStockRankList', json={**EM_HOT_BODY, 'srcSecurityCode': prefix + code}, headers={'User-Agent': UA}, timeout=10)
        data = r.json().get('data') or []
    except Exception as e:
        print(f'[WARN] 东财个股概念失败: {e}')
        return []
    return [{'concept': x.get('conceptName'), 'bk': x.get('conceptId'), 'hit': x.get('hitCount')} for x in data]

# ---- SKILL.md block 72 (in 209 行 → out 171 行) ----
import datetime as _dt
import html as _html
import re
SSE_E_BASE = 'https://sns.sseinfo.com'
_SSE_CN_TZ = _dt.timezone(_dt.timedelta(hours=8))
_sse_uid_cache = {}
_sse_company_pages = {}
_SSE_COMPANY_END = '没有任何上市公司的信息'
_SSE_EMPTY_NOTE = re.compile('class="m_feed_note"[^>]*>[^<]*(暂无|暂时没有)[^<]*<')

def _sse_company_page(page):
    if page not in _sse_company_pages:
        response = _v39_http(SSE_E_BASE + '/allcompany.do', method='POST', data={'code': '0', 'order': '2', 'areaId': '0', 'page': page}, headers={'Referer': SSE_E_BASE + '/'})
        payload = _v39_json(response)
        content = payload.get('content') if isinstance(payload, dict) else None
        if not isinstance(content, str):
            raise RuntimeError(f'上证e互动公司列表第 {page} 页的返回结构变了（没有 content 字符串）')
        pairs = [(code, uid) for uid, code in re.findall('uid=[\'\\"]?(\\d+)[\'\\"]?[^>]*>\\s*<img[^>]*company/(\\d{6})\\.png', content)]
        if not pairs and (page == 1 or _SSE_COMPANY_END not in content):
            raise RuntimeError(f'上证e互动公司列表第 {page} 页解析出 0 家公司，页面格式可能已变')
        _sse_company_pages[page] = pairs
        for code, uid in pairs:
            _sse_uid_cache[code] = uid
    return _sse_company_pages[page]

def _sse_company_uid(code):
    """上证e互动按公司 uid 查询；公司列表按代码升序分页（每页 32 家），倍增 + 二分定位。"""
    if code in _sse_uid_cache:
        return _sse_uid_cache[code]
    low, high = (1, 1)
    while _sse_company_page(high):
        if _sse_company_page(high)[-1][0] >= code:
            break
        low, high = (high, high * 2)
    while low <= high:
        mid = (low + high) // 2
        pairs = _sse_company_page(mid)
        if not pairs or code < pairs[0][0]:
            high = mid - 1
        elif code > pairs[-1][0]:
            low = mid + 1
        else:
            break
    if code not in _sse_uid_cache:
        raise ValueError(f'上证e互动没有 {code}（公司不在上交所，或已退市）')
    return _sse_uid_cache[code]

def _sse_text(fragment):
    return _html.unescape(re.sub('<[^>]+>', '', fragment)).strip()
_SSE_ABS_TIME = re.compile('(\\d{4})\\s*[年\\-/]\\s*(\\d{1,2})\\s*[月\\-/]\\s*(\\d{1,2})\\s*日?\\s*(\\d{1,2}):(\\d{2})')
_SSE_DAY_WORD_TIME = re.compile('^(今天|昨天|前天)\\s*(\\d{1,2}):(\\d{2})$')
_SSE_MONTH_DAY_TIME = re.compile('^(\\d{1,2})-(\\d{1,2})\\s+(\\d{1,2}):(\\d{2})$')
_SSE_AGO_TIME = re.compile('^(\\d+)\\s*(秒|分钟|小时|天)前$')
_SSE_CLOCK_TIME = re.compile('^(\\d{1,2}):(\\d{2})$')
_SSE_DAY_WORD = {'今天': 0, '昨天': 1, '前天': 2}
_SSE_AGO_UNIT = {'秒': 'seconds', '分钟': 'minutes', '小时': 'hours', '天': 'days'}

def _sse_time(text, now=None):
    """把站点的时间文案换算成「YYYY-MM-DD HH:MM」；认不出返回 None，由调用方决定是否报错。

    相对写法按北京时间算；now 可注入，便于离线测试固定日期。
    """
    text = (text or '').strip()
    now = (now or _dt.datetime.now(_SSE_CN_TZ)).replace(tzinfo=None)
    match = _SSE_ABS_TIME.search(text)
    if match:
        year, month, day, hour, minute = (int(group) for group in match.groups())
        try:
            return _dt.datetime(year, month, day, hour, minute).strftime('%Y-%m-%d %H:%M')
        except ValueError:
            return None
    match = _SSE_DAY_WORD_TIME.match(text)
    if match:
        when = now - _dt.timedelta(days=_SSE_DAY_WORD[match.group(1)])
        try:
            return when.replace(hour=int(match.group(2)), minute=int(match.group(3)), second=0, microsecond=0).strftime('%Y-%m-%d %H:%M')
        except ValueError:
            return None
    match = _SSE_MONTH_DAY_TIME.match(text)
    if match:
        month, day, hour, minute = (int(group) for group in match.groups())
        try:
            when = _dt.datetime(now.year, month, day, hour, minute)
        except ValueError:
            return None
        if when - now > _dt.timedelta(days=1):
            try:
                when = when.replace(year=now.year - 1)
            except ValueError:
                return None
        return when.strftime('%Y-%m-%d %H:%M')
    match = _SSE_AGO_TIME.match(text)
    if match:
        try:
            delta = _dt.timedelta(**{_SSE_AGO_UNIT[match.group(2)]: int(match.group(1))})
            return (now - delta).strftime('%Y-%m-%d %H:%M')
        except (OverflowError, ValueError):
            return None
    if text in ('刚刚', '刚才'):
        return now.strftime('%Y-%m-%d %H:%M')
    match = _SSE_CLOCK_TIME.match(text)
    if match:
        try:
            return now.replace(hour=int(match.group(1)), minute=int(match.group(2)), second=0, microsecond=0).strftime('%Y-%m-%d %H:%M')
        except ValueError:
            return None
    return None

def _sse_required_time(item_id, text):
    """问答时间必须解析出来：认不出还照常返回，就是把「时间格式变了」变成了一列 None。"""
    when = _sse_time(text)
    if when is None:
        raise RuntimeError(f'上证e互动第 {item_id} 条的提问时间认不出: {text!r}')
    return when

def _sse_parse_feed(text):
    """「最新回复」与「最新提问」两种列表的标记不同（问题框有没有 id），
    所以不靠 id 区分问答，而是以回复块 class="m_feed_detail m_qa" 为界切成问题段和回复段。"""
    rows = []
    for chunk in re.split('<div class="m_feed_item[^"]*" id="item-', text)[1:]:
        numbered = re.match('(\\d+)', chunk)
        if not numbered:
            raise RuntimeError(f'上证e互动条目 id 不是数字，页面结构可能已变: {chunk[:60]}')
        item_id = numbered.group(1)
        ask_part, _, answer_part = chunk.partition('class="m_feed_detail m_qa"')
        question = re.search('<div class="m_feed_txt"[^>]*>\\s*<a[^>]*>:(.*?)\\((\\d{6})\\)</a>(.*?)</div>', ask_part, re.S)
        asker = re.search('rel="face"[^>]*?title="([^"]*)"', ask_part, re.S)
        ask_time = re.search('<div class="m_feed_from"[^>]*>\\s*<span>([^<]+)</span>', ask_part)
        if not question or not ask_time:
            raise RuntimeError(f'上证e互动第 {item_id} 条结构改变，无法解析问题或时间')
        answer = answer_time = None
        if answer_part:
            body = re.search('<div class="m_feed_txt"[^>]*>(.*?)</div>', answer_part, re.S)
            when = re.search('<div class="m_feed_from"[^>]*>\\s*<span>([^<]+)</span>', answer_part)
            if not body or not when:
                raise RuntimeError(f'上证e互动第 {item_id} 条有回复块但解析不出回复内容或回复时间')
            answer, answer_time = (_sse_text(body.group(1)), _sse_time(when.group(1)))
            if answer_time is None:
                raise RuntimeError(f'上证e互动第 {item_id} 条的回复时间认不出: {when.group(1)!r}')
        rows.append({'id': item_id, 'code': question.group(2), 'name': _sse_text(question.group(1)), 'asker': asker.group(1) if asker else None, 'question': _sse_text(question.group(3)), 'question_time': _sse_required_time(item_id, ask_time.group(1)), 'answer': answer, 'answer_time': answer_time})
    return rows
_SSE_KIND = {'answered': 11, 'questions': 10}

@_v39_contract
def sse_e_interaction(code=None, kind='answered', page=1, page_size=10):
    """上证e互动 — 投资者提问与沪市上市公司回复（上交所官方平台）。

    code=None 看全市场，给沪市代码（60/68/900 开头）只看该公司。
    kind='answered'：最新已回复问答；kind='questions'：最新提问（含未回复，answer 为 None）。
    平台只开放近期问答：公司维度实测约近 1 个月，更早的翻页为空。
    §10.1 巨潮互动易实测对沪市返回 0 条（2026-09-20，600519/600000/688981），沪市问答只能走本函数。
    首次查某家公司要先在公司列表里定位 uid（倍增 + 二分，约 10–13 次请求），之后走缓存。
    """
    if kind not in _SSE_KIND:
        raise ValueError("kind 只能是 'answered' 或 'questions'")
    if int(page) < 1 or not 1 <= int(page_size) <= 50:
        raise ValueError('page 从 1 开始，page_size 范围 1–50')
    if code is None:
        response = _v39_http(SSE_E_BASE + '/ajax/feeds.do', params={'type': _SSE_KIND[kind], 'pageSize': int(page_size), 'lastid': -1, 'show': 1, 'page': int(page)}, headers={'Referer': SSE_E_BASE + '/'})
    else:
        digits = norm_ticker(code, stock_only=True)
        if get_prefix(code) != 'sh':
            raise ValueError(f'{code} 不是沪市证券；深市互动问答请用 §10.1 cninfo_irm')
        response = _v39_http(SSE_E_BASE + '/ajax/userfeeds.do', method='POST', data={'typeCode': 'company', 'type': _SSE_KIND[kind], 'pageSize': int(page_size), 'uid': _sse_company_uid(digits), 'page': int(page)}, headers={'Referer': SSE_E_BASE + '/'})
    text = response.content.decode('utf-8', 'replace')
    rows = _sse_parse_feed(text)
    if not rows and (not _SSE_EMPTY_NOTE.search(text)):
        raise RuntimeError('上证e互动返回的页面既没有问答也没有「暂无」提示，结构可能已变')
    if code is not None and any((r['code'] != digits for r in rows)):
        raise RuntimeError('上证e互动返回了其他公司的问答，uid 映射可能已变')
    return _v39_frame(rows, 'sse_e', response.url, ['id', 'code', 'name', 'asker', 'question', 'question_time', 'answer', 'answer_time'])

# ---- SKILL.md block 74 (in 109 行 → out 73 行) ----
import io
import re
from typing import Optional
import pandas as pd
import requests
_UA = {'User-Agent': 'Mozilla/5.0'}
PBC_BASE = 'https://www.pbc.gov.cn'
PBC_INDEX = f'{PBC_BASE}/diaochatongjisi/116219/116319/index.html'

def _macro_get(url: str, timeout: int=30) -> str:
    r = requests.get(url, headers=_UA, timeout=timeout)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or 'utf-8'
    return r.text

def _abs_pbc(href: str) -> str:
    return href if href.startswith('http') else PBC_BASE + href

def pboc_social_financing(year: Optional[int]=None) -> pd.DataFrame:
    """人民银行「社会融资规模增量统计表」— 月度，单位亿元；year=None 取最新年"""
    idx = _macro_get(PBC_INDEX)
    years = re.findall('href=["\']([^"\']+)["\'][^>]*>\\s*(\\d{4})年统计数据\\s*</a>', idx)
    if not years:
        raise RuntimeError('人民银行索引页未找到「XXXX年统计数据」链接，页面结构可能已变更')
    table = {int(y): href for href, y in years}
    target = max(table) if year is None else year
    if target not in table:
        raise ValueError(f'人民银行无 {target} 年数据，可选年份: {sorted(table, reverse=True)[:8]}')
    ypage = _macro_get(_abs_pbc(table[target]))
    topics = re.findall('href=["\']([^"\']+)["\'][^>]*>\\s*(社会融资规模)\\s*</a>', ypage)
    if not topics:
        raise RuntimeError(f'{target} 年页未找到「社会融资规模」专题链接')
    tpage = _macro_get(_abs_pbc(topics[0][0]))
    books = re.findall('href=["\']([^"\']+\\.xlsx?)["\']', tpage)
    if not books:
        raise RuntimeError(f'{target} 年社融专题页未找到 xls/xlsx 附件')
    content = requests.get(_abs_pbc(books[0]), headers=_UA, timeout=60).content
    raw = pd.read_excel(io.BytesIO(content), header=None)
    start = None
    for i in range(len(raw)):
        if str(raw.iloc[i, 0]).strip() == '月份':
            start = i
            break
    if start is None:
        raise RuntimeError(f'{target} 年社融表没有独立的「月份」表头单元格。**2020 及更早采用旧版式**（表头与项目名合并在同一单元格，且附表含 2017 年以来的历史区），本端点仅支持 **2021 年起**（2026-08-19 实测 2021~2026 全部可解析）。')
    cols = ['month', 'afre_total', 'rmb_loans', 'fx_loans', 'entrusted_loans', 'trust_loans', 'undiscounted_bankers_acceptance', 'corporate_bonds', 'government_bonds', 'equity_financing', 'abs_by_depository', 'loans_written_off']
    df = raw.iloc[start + 3:].copy().iloc[:, :len(cols)]
    df.columns = cols
    df = df[df['month'].astype(str).str.match('^\\d{4}\\.\\d{1,2}$', na=False)].copy()
    for c in cols[1:]:
        df[c] = pd.to_numeric(df[c], errors='coerce')

    def _month_label(v):
        """`2026.01` → 2026-01；`2026.1` → 2026-10。

        Excel 把 `2026.10` 的尾零吃掉读成浮点 `2026.1`，与 1 月的 `2026.01` 撞车。
        1 月在表里始终写作两位 `.01`，因此**单个小数位必然是被吃了尾零的 x0 月**。
        按单元格逐行解析（而不是按行序编号），跨年工作簿也不会错位。
        """
        m = re.match('^(\\d{4})\\.(\\d{1,2})$', str(v).strip())
        if not m:
            return None
        year_s, mon_s = (m.group(1), m.group(2))
        if len(mon_s) == 1:
            mon_s += '0'
        return f'{year_s}-{int(mon_s):02d}'
    df['month'] = [_month_label(v) for v in df['month']]
    df = df[df['month'].notna()]
    df = df[df['month'].str.startswith(f'{target}-')].reset_index(drop=True)
    df = df.dropna(subset=['afre_total']).reset_index(drop=True)
    if df.empty:
        raise RuntimeError(f'社融表解析后无有效月份（{target} 年），格式可能已变更')
    return df

# ---- SKILL.md block 75 (in 94 行 → out 55 行) ----
import re
import requests
NBS_INDEX = 'https://www.stats.gov.cn/sj/zxfb/'
_UA = {'User-Agent': 'Mozilla/5.0'}

def _macro_get(url: str, timeout: int=30) -> str:
    """与 §11.1 同名同实现 —— 本块按「端点路由速查」单独取用时也能独立跑，
    不必先执行 §11.1。两处同时执行时后定义覆盖前者，行为一致，无副作用。"""
    r = requests.get(url, headers=_UA, timeout=timeout)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or 'utf-8'
    return r.text

def nbs_pmi() -> dict:
    """国家统计局最新 PMI — 制造业 / 非制造业商务活动 / 综合产出 + 大中小型企业"""
    idx = _macro_get(NBS_INDEX)
    links = re.findall('<a[^>]+href="([^"]+)"[^>]*>\\s*([^<]{6,80}?)\\s*</a>', idx)
    hit = next(((u, t) for u, t in links if '采购经理指数' in t), None)
    if not hit:
        raise RuntimeError('国家统计局最新发布页未找到「采购经理指数」条目')
    href, title = hit
    url = href if href.startswith('http') else NBS_INDEX + href.lstrip('./')
    html = _macro_get(url)
    text = re.sub('<(script|style)[^>]*>.*?</\\1>', '', html, flags=re.S)
    text = re.sub('<[^>]+>', '', text)
    text = re.sub('[\\s\\u3000\\xa0]+', '', text)

    def grab(pat):
        m = re.search(pat, text)
        return float(m.group(1)) if m else None
    ym = re.search('(\\d{4})年(\\d{1,2})月', title)
    large = medium = small = None
    combined = re.search('大、中、小型企业PMI分别为([\\d.]+)%、([\\d.]+)%和([\\d.]+)%', text)
    if combined:
        large, medium, small = (float(x) for x in combined.groups())
    else:
        m_ms = re.search('中、小型企业PMI分别为([\\d.]+)%和([\\d.]+)%', text)
        if m_ms:
            medium, small = (float(x) for x in m_ms.groups())
        for _name, _pat in (('large', '大型企业PMI为([\\d.]+)%'), ('medium', '中型企业PMI为([\\d.]+)%'), ('small', '小型企业PMI为([\\d.]+)%')):
            _m = re.search(_pat, text)
            if _m:
                _v = float(_m.group(1))
                if _name == 'large':
                    large = _v
                elif _name == 'medium' and medium is None:
                    medium = _v
                elif _name == 'small' and small is None:
                    small = _v
    result = {'title': title.strip(), 'period': f'{ym.group(1)}-{int(ym.group(2)):02d}' if ym else None, 'manufacturing_pmi': grab('(?<!非)制造业采购经理指数（PMI）为([\\d.]+)%'), 'non_manufacturing_pmi': grab('非制造业商务活动指数为([\\d.]+)%'), 'composite_pmi': grab('综合PMI产出指数为([\\d.]+)%'), 'pmi_large': large, 'pmi_medium': medium, 'pmi_small': small, 'source_url': url}
    core = ('manufacturing_pmi', 'non_manufacturing_pmi', 'composite_pmi')
    absent = [k for k in core if result[k] is None]
    if absent:
        raise RuntimeError(f'PMI 正文措辞可能已变更，无法解析 {absent}；请核对页面：{url}')
    return result

# ---- SKILL.md block 76 (in 82 行 → out 74 行) ----
import re
from datetime import date, datetime, timedelta
CHINABOND_HISTORY_URL = 'https://yield.chinabond.com.cn/cbweb-pbc-web/pbc/historyQuery'
CHINABOND_CURVES = {'all': 'ycqx', 'treasury': 'hzsylqx', 'bank_aaa': 'syyhsylqx', 'mtn_aaa': 'zdqpjsylqx'}
_CHINABOND_HEADER = ['曲线名称', '日期', '3月', '6月', '1年', '3年', '5年', '7年', '10年', '30年']
_CHINABOND_TENORS = ['3m', '6m', '1y', '3y', '5y', '7y', '10y', '30y']
CHINABOND_CURVE_NAMES = {'treasury': '中债国债收益率曲线', 'bank_aaa': '中债商业银行普通债收益率曲线(AAA)', 'mtn_aaa': '中债中短期票据收益率曲线(AAA)'}
CHINABOND_FIRST_DAY = {'treasury': '2006-03-01', 'mtn_aaa': '2006-12-25', 'bank_aaa': '2009-12-24'}

@_v39_contract
def chinabond_yield_curve(start, end=None, curve='all'):
    """中债收益率曲线（中央结算公司官方）— 国债 / 商业银行普通债 AAA / 中短期票据 AAA。

    curve: 'all' / 'treasury'（国债）/ 'bank_aaa' / 'mtn_aaa'。收益率单位为 %。
    期限 3 月到 30 年共 8 档；中短期票据曲线没有 30 年，该列为 None。
    官网单次查询超过 1 年会静默返回 0 行，本函数按 360 天切片。
    各曲线起点：国债 2006-03-01、中短期票据 2006-12-25、商业银行 2009-12-24；
    start 早于起点时从起点开始取。all 模式下 2006-03-01 至 2006-12-24 每天只有国债一条，
    2006-12-25 至 2009-12-23 每天两条（国债 + 中短期票据），2009-12-24 起三条；
    返回的每一天都按这个规则核对曲线是否齐全，缺一条抛 RuntimeError。
    中债不公布债券市场交易日历，页面也没有总条数，所以整天缺失（某个交易日一条都没返回）
    无法判定，只有整段切片 7 天以上 0 行才报错；需要严格逐日核对请自备交易日历比对 date 列。
    """
    if curve not in CHINABOND_CURVES:
        raise ValueError('curve 只能是 ' + ' / '.join(CHINABOND_CURVES))
    first = datetime.strptime(_v39_date(start), '%Y-%m-%d').date()
    last = datetime.strptime(_v39_date(end), '%Y-%m-%d').date() if end else date.today()
    if first > last:
        raise ValueError('start 不能晚于 end')
    wanted = [k for k in CHINABOND_CURVE_NAMES if curve in ('all', k)]
    begin = datetime.strptime(min((CHINABOND_FIRST_DAY[k] for k in wanted)), '%Y-%m-%d').date()
    if last < begin:
        raise ValueError(f'中债 {curve} 曲线从 {begin} 起才有数据')
    first = max(first, begin)
    by_name = {CHINABOND_CURVE_NAMES[k]: k for k in wanted}
    rows, cursor, url, seen = ([], first, CHINABOND_HISTORY_URL, {})
    while cursor <= last:
        stop = min(cursor + timedelta(days=359), last)
        response = _v39_http(CHINABOND_HISTORY_URL, params={'startDate': cursor.isoformat(), 'endDate': stop.isoformat(), 'gjqx': 0, 'qxId': CHINABOND_CURVES[curve], 'locale': 'cn_ZH'})
        text = re.sub('<!--.*?-->', '', response.content.decode('utf-8', 'replace'), flags=re.S)
        tables = text.split('<table')
        table_rows = re.findall('<tr[^>]*>(.*?)</tr>', tables[-1], re.S) if len(tables) > 2 else []
        cells = [[re.sub('<[^>]+>|\\s+', '', c) for c in re.findall('<t[dh][^>]*>(.*?)</t[dh]>', r, re.S)] for r in table_rows]
        if not cells or cells[0] != _CHINABOND_HEADER:
            raise RuntimeError('中债收益率页面表头改变，不能按原列序解析')
        chunk = 0
        for rec in cells[1:]:
            if len(rec) != len(_CHINABOND_HEADER):
                raise RuntimeError(f'中债收益率行列数不对: {rec}')
            day = _v39_src_date(rec[1])
            if not cursor.isoformat() <= day <= stop.isoformat():
                raise RuntimeError(f'中债 请求 {cursor}~{stop} 却返回了 {day} 的曲线，结果不可信')
            if rec[0] not in by_name:
                raise RuntimeError(f'中债 返回了未请求的曲线「{rec[0]}」（请求的是 {curve}）')
            seen.setdefault(day, set()).add(by_name[rec[0]])
            row = {'date': day, 'curve': rec[0]}
            row.update({k: _v39_num(v) for k, v in zip(_CHINABOND_TENORS, rec[2:])})
            rows.append(row)
            chunk += 1
        if chunk == 0 and (stop - cursor).days >= 6:
            raise RuntimeError(f'中债 {cursor}~{stop} 一周以上却 0 行，接口口径可能变了')
        url = response.url
        cursor = stop + timedelta(days=1)
    if not rows:
        raise ValueError(f'{first}~{last} 没有中债收益率（区间内无交易日）')
    for day, keys in seen.items():
        expected = {k for k in wanted if CHINABOND_FIRST_DAY[k] <= day}
        if keys != expected:
            raise RuntimeError(f'中债 {day} 缺少曲线 {sorted(expected - keys)}，结果不完整')
    frame = _v39_frame(rows, 'chinabond', url)
    frame = frame.sort_values(['date', 'curve']).reset_index(drop=True)
    if frame.duplicated(['date', 'curve']).any():
        raise RuntimeError('中债收益率出现重复的 日期+曲线')
    return frame

# ---- SKILL.md block 77 (in 37 行 → out 29 行) ----
CHINAMONEY_FIXING_URL = 'https://www.chinamoney.com.cn/r/cms/www/chinamoney/data/currency/{name}-chrt.csv'

@_v39_contract
def repo_fixing_rates(kind='FR'):
    """银行间回购定盘利率（中国货币网 / 外汇交易中心官方）。

    kind='FR'：全市场回购定盘利率 FR001/FR007/FR014（约近 3 年）；
    kind='FDR'：银银间回购定盘利率 FDR001/FDR007/FDR014（约近 1 年）。单位 %。
    """
    names = {'FR': 'frr', 'FDR': 'fdr'}
    kind = str(kind).upper()
    if kind not in names:
        raise ValueError("kind 只能是 'FR' 或 'FDR'")
    url = CHINAMONEY_FIXING_URL.format(name=names[kind])
    response = _v39_http(url, headers={'Referer': 'https://www.chinamoney.com.cn/chinese/bkfrr/'})
    rows = []
    for line in response.content.decode('utf-8-sig').splitlines():
        if not line.strip():
            continue
        parts = line.split(',')
        if len(parts) != 9 or any((p.strip() for p in parts[1:6])):
            raise RuntimeError(f'货币网定盘利率 CSV 格式改变: {line[:60]}')
        rows.append({'date': _v39_src_date(parts[0]), kind + '001': _v39_req_num(parts[6], f'{kind}001'), kind + '007': _v39_req_num(parts[7], f'{kind}007'), kind + '014': _v39_req_num(parts[8], f'{kind}014')})
    if not rows:
        raise RuntimeError(f'货币网 {kind} 定盘利率为空')
    frame = _v39_frame(rows, 'chinamoney', url).sort_values('date').reset_index(drop=True)
    if frame.duplicated(['date']).any():
        raise RuntimeError('定盘利率日期重复')
    return frame

# ---- SKILL.md block 78 (in 15 行 → out 11 行) ----
@_v39_contract
def lpr_history():
    """贷款市场报价利率 LPR 全历史。单位 %。
    2013-10 至 2019-08 为旧机制的逐日 1 年期 LPR（lpr_5y 为 None，5 年期品种 2019-08-20 才设立）；
    2019-08 改革后每月 20 日报价。东财同一报表里还混着旧贷款基准利率调整行（实测最早 1991-04-21、最晚 2015-10-24，共 38 行），
    LPR 字段为空，已剔除；不为空却认不出的值会报错，不会返回空的 lpr_1y。"""
    rows = _em_datacenter_strict('RPTA_WEB_RATE', sort_columns='TRADE_DATE', sort_types='1', columns='TRADE_DATE,LPR1Y,LPR5Y')
    out = [{'date': _v39_src_date(str(r['TRADE_DATE'])[:10]), 'lpr_1y': _v39_req_num(r['LPR1Y'], 'LPR 1 年期'), 'lpr_5y': _v39_num(r.get('LPR5Y'))} for r in rows if r.get('LPR1Y') is not None]
    if not out:
        raise RuntimeError('东财 LPR 报表里没有 LPR 数据')
    return _v39_frame(out, 'eastmoney', DATACENTER_URL + '?reportName=RPTA_WEB_RATE')

# ---- SKILL.md block 79 (in 87 行 → out 71 行) ----
from datetime import datetime, timedelta, timezone
WSCN_MACRO_URL = 'https://api-one-wscn.awtmt.com/apiv1/finance/macrodatas'
_CN_TZ = timezone(timedelta(hours=8))

def _blank_none(value):
    """空串 → None；数值 0 与字符串 '0' 原样保留（`value or None` 会把数值 0 变成缺失）。"""
    return None if value is None or value == '' else value

@_v39_contract
def macro_calendar(start, end=None, country=None, min_importance=1):
    """全球宏观日历（华尔街见闻）— 经济数据公布值/预期/前值 + 重要事件。

    start/end: 'YYYY-MM-DD'（北京时间，含两端）；end 默认 start 后 6 天；区间含两端最多 92 天。
    接口单次只允许一周，本函数按 7 天切片。country 例: '中国' / '美国'；
    importance 1–4，数字越大越重要（实测 4 = 工业增加值、社零这类头条数据），0 = 没评级（少数公司事件）；
    min_importance 按它过滤，默认 1 不含没评级的，传 0 全要。
    kind: data=经济数据，event=事件。
    满 7 天且已开始的窗口 0 条抛 RuntimeError（实测过去任一周都有 150 条以上）；
    单日、周末或三周以后的日期可能确实为空（2026-09-19 周六 0 条），整个区间都没有条目时抛 ValueError；
    min_importance 只收 0–4，区间有条目但按 country / min_importance 筛完为空也抛 ValueError（不返回空表）。
    """
    first = datetime.strptime(_v39_date(start), '%Y-%m-%d').date()
    last = datetime.strptime(_v39_date(end), '%Y-%m-%d').date() if end else first + timedelta(days=6)
    if first > last or (last - first).days > 91:
        raise ValueError('区间需满足 start ≤ end 且含两端不超过 92 天')
    if isinstance(min_importance, bool) or str(min_importance) not in ('0', '1', '2', '3', '4'):
        raise ValueError('min_importance 只能是 0–4（数字越大越重要，0 = 连没评级的也要）')
    rows, cursor, url = ({}, first, WSCN_MACRO_URL)
    today = datetime.now(_CN_TZ).date()
    while cursor <= last:
        stop = min(cursor + timedelta(days=6), last)
        begin = int(datetime(cursor.year, cursor.month, cursor.day, tzinfo=_CN_TZ).timestamp())
        finish = int(datetime(stop.year, stop.month, stop.day, 23, 59, 59, tzinfo=_CN_TZ).timestamp())
        response = _v39_http(WSCN_MACRO_URL, params={'start': begin, 'end': finish})
        payload = _v39_json(response)
        if not isinstance(payload, dict) or payload.get('code') != 20000:
            raise RuntimeError(f'华尔街见闻宏观日历返回错误: {str(payload)[:200]}')
        items = payload.get('data').get('items') if isinstance(payload.get('data'), dict) else None
        if items is None:
            items = []
        if not isinstance(items, list) or not all((isinstance(item, dict) for item in items)):
            raise RuntimeError('华尔街见闻宏观日历的 items 不是由对象组成的列表，格式可能已变')
        if not items and stop - cursor == timedelta(days=6) and (cursor <= today):
            raise RuntimeError(f'华尔街见闻 {cursor}~{stop} 宏观日历 0 条（整周不该为空），接口可能改了')
        for item in items:
            stamp = item.get('public_date')
            if 'id' not in item or isinstance(stamp, bool) or (not isinstance(stamp, (int, float))):
                raise RuntimeError(f"华尔街见闻宏观日历条目缺 id 或 public_date 格式改变: id={item.get('id')!r} public_date={stamp!r}")
            try:
                when = datetime.fromtimestamp(stamp, _CN_TZ)
            except (ValueError, OverflowError, OSError) as exc:
                raise RuntimeError(f'华尔街见闻宏观日历时间戳无效: {stamp!r}') from exc
            if not cursor <= when.date() <= stop:
                raise RuntimeError(f'华尔街见闻 请求 {cursor}~{stop} 却返回了 {when:%Y-%m-%d} 的条目，结果不可信')
            level = item.get('importance')
            if isinstance(level, bool) or not isinstance(level, int) or level not in (0, 1, 2, 3, 4):
                raise RuntimeError(f'华尔街见闻宏观日历 importance 超出 0–4: {level!r}')
            if item['id'] in rows:
                raise RuntimeError(f"华尔街见闻宏观日历 id {item['id']!r} 出现两次，结果不可信")
            rows[item['id']] = {'time': when.strftime('%Y-%m-%d %H:%M'), 'country': item.get('country'), 'title': item.get('title'), 'kind': {'FD': 'data', 'FE': 'event'}.get(item.get('calendar_type'), item.get('calendar_type')), 'importance': level, 'actual': _blank_none(item.get('actual')), 'forecast': _blank_none(item.get('forecast')), 'previous': _blank_none(item.get('previous')), 'revised': _blank_none(item.get('revised')), 'unit': item.get('unit') or None, 'period': item.get('period') or None}
        url = response.url
        cursor = stop + timedelta(days=1)
    if not rows:
        raise ValueError(f'{first}~{last} 没有宏观日历条目（单日、周末或较远的未来日期可能确实没有）')
    frame = _v39_frame(sorted(rows.values(), key=lambda r: r['time']), 'wallstreetcn', url)
    if country:
        frame = frame[frame['country'] == country]
    frame = frame[frame['importance'].fillna(0) >= int(min_importance)].reset_index(drop=True)
    if frame.empty:
        raise ValueError(f"{first}~{last} 有条目，但 country={country!r} / min_importance={min_importance} 筛完是空的（country 例: '中国' / '美国'）")
    return frame

# ---- SKILL.md block 81 (in 153 行 → out 122 行) ----
import json
from datetime import datetime, timedelta, timezone
NBS_BASE = 'https://data.stats.gov.cn/dg/website/publicrelease/web/external'
_NBS_HEADERS = {'Referer': 'https://data.stats.gov.cn/dg/website/page.html', 'Content-Type': 'application/json'}
_NBS_FREQ = {'month': (1, 'MM'), 'quarter': (2, 'SS'), 'year': (3, 'YY')}
NBS_PRESETS = {'cpi': ('month', ['价格指数', '居民消费价格分类指数(上年同月=100)', '全国居民消费价格分类指数(上年同月=100)']), 'ppi': ('month', ['价格指数', '工业生产者出厂价格分类指数', '工业生产者出厂价格指数(上年同月=100)']), 'industrial': ('month', ['工业', '规上工业增加值增长速度']), 'retail': ('month', ['国内贸易', '社会消费品零售总额']), 'fixed_investment': ('month', ['固定资产投资(不含农户)', '固定资产投资概况']), 'unemployment': ('month', ['城镇调查失业率', '城镇调查失业率']), 'money_supply': ('month', ['金融', '货币供应量']), 'trade': ('month', ['对外经济', '货物进出口总额']), 'gdp': ('quarter', ['国民经济核算', '国内生产总值(现价)']), 'gdp_growth': ('quarter', ['国民经济核算', '国内生产总值指数'])}

def _nbs_name(text):
    """目录名里夹着不规则空格和全半角括号，比较前统一。"""
    return re.sub('\\s+', '', str(text)).replace('（', '(').replace('）', ')')

def _nbs_call(path, params=None, body=None):
    response = _v39_http(NBS_BASE + path, params=params, headers=_NBS_HEADERS, timeout=(10, 60), method='POST' if body is not None else 'GET', data=json.dumps(body) if body is not None else None)
    payload = _v39_json(response)
    if not isinstance(payload, dict) or payload.get('success') is not True or payload.get('data') is None:
        raise RuntimeError(f'国家统计局返回错误: {str(payload)[:160]}')
    return payload['data']

def _nbs_children(pid, freq):
    return _v39_rows(_nbs_call('/new/queryIndexTreeAsync', {'pid': pid, 'code': _NBS_FREQ[freq][0]}), '统计局目录')

def _nbs_leaf(node):
    if not isinstance(node['isLeaf'], bool):
        raise RuntimeError(f"统计局目录的 isLeaf 不再是布尔值: {node['isLeaf']!r}")
    return node['isLeaf']

def _nbs_locate(path, freq):
    """按名字走目录，返回 (根 id, 最后一级匹配到的节点列表)。"""
    roots = _nbs_children('', freq)
    if not roots:
        raise RuntimeError('国家统计局目录是空的')
    root, nodes = (roots[0]['_id'], [roots[0]])
    for depth, name in enumerate(path):
        children = _nbs_children(nodes[0]['_id'], freq)
        want = _nbs_name(name)
        nodes = [c for c in children if _nbs_name(c['name']) == want]
        if not nodes and depth == len(path) - 1:
            nodes = [c for c in children if _nbs_name(c['name']).startswith(want)]
        if not nodes:
            raise ValueError(f'统计局目录里没有「{name}」；这一级有: ' + ' / '.join((_nbs_name(c['name']) for c in children)))
    return (root, nodes)

@_v39_contract
def nbs_catalog(path=(), freq='month'):
    """浏览国家统计局数据目录：返回 path 这一级下面的条目名（is_leaf=True 的可以交给 nbs_data 取数）。"""
    if freq not in _NBS_FREQ:
        raise ValueError('freq 只能是 month / quarter / year')
    _, nodes = _nbs_locate(list(path), freq)
    rows = [{'name': _nbs_name(c['name']), 'is_leaf': _nbs_leaf(c)} for node in nodes for c in _nbs_children(node['_id'], freq)]
    return _v39_frame(rows, 'nbs', NBS_BASE + '/new/queryIndexTreeAsync', ['name', 'is_leaf'])

def _nbs_period(value, freq):
    """'2026' / '2026-11' / '2026Q3' → (接口的期码, 可比较的 6 位数字)。"""
    text = str(value).strip().upper()
    suffix = _NBS_FREQ[freq][1]
    if freq == 'year':
        match = re.fullmatch('([0-9]{4})', text)
        if match:
            return text + suffix
    elif freq == 'quarter':
        match = re.fullmatch('([0-9]{4})-?Q([1-4])', text)
        if match:
            return f'{match.group(1)}0{match.group(2)}{suffix}'
    else:
        match = re.fullmatch('([0-9]{4})-?(0[1-9]|1[0-2])', text)
        if match:
            return match.group(1) + match.group(2) + suffix
    raise ValueError(f"{value!r} 不是 {freq} 的写法：月 '2026-11'、季 '2026Q3'、年 '2026'")

@_v39_contract
def nbs_data(indicator, start, end=None, freq=None):
    """国家统计局数据库（官方，全国口径）：CPI / PPI / 工业 / 社零 / 投资 / 失业率 / M2 / 进出口 / GDP，以及目录里的任意指标。

    indicator: NBS_PRESETS 里的名字（'cpi' 'ppi' 'industrial' 'retail' 'fixed_investment' 'unemployment'
               'money_supply' 'trade' 'gdp' 'gdp_growth'），或 nbs_catalog() 一级级查到的目录路径列表（须同时给 freq）。
    start / end: 月 '2025-01'、季 '2025Q1'、年 '2020'；end 默认到今年底。
    返回长表：period / indicator / value / unit / table。还没发布的期不返回；一期都没有抛 ValueError。
    CPI、PPI 是「上年同月 = 100」的指数，100.6 表示同比涨 0.6%；统计局每年 1、2 月的工业和社零只发累计值。
    """
    if isinstance(indicator, str):
        if indicator not in NBS_PRESETS:
            raise ValueError('indicator 只能是 ' + ' / '.join(NBS_PRESETS) + '，或目录路径列表')
        preset_freq, path = NBS_PRESETS[indicator]
        if freq not in (None, preset_freq):
            raise ValueError(f'{indicator} 是 {preset_freq} 数据')
        freq = preset_freq
    else:
        path = list(indicator)
        if freq not in _NBS_FREQ or not path:
            raise ValueError('传目录路径时要同时给 freq：month / quarter / year')
    this_year = datetime.now(timezone(timedelta(hours=8))).year
    first = _nbs_period(start, freq)
    last = _nbs_period(end if end else {'month': f'{this_year}-12', 'quarter': f'{this_year}Q4', 'year': str(this_year)}[freq], freq)
    if first > last:
        raise ValueError('start 不能晚于 end')
    root, nodes = _nbs_locate(path, freq)
    rows = []
    for node in nodes:
        if not _nbs_leaf(node):
            raise ValueError(f"「{_nbs_name(node['name'])}」下面还有分类，请用 nbs_catalog() 再往下选一级")
        listing = _nbs_call('/new/queryIndicatorsByCid', {'cid': node['_id'], 'dt': '', 'name': ''})
        ids = [item['_id'] for item in _v39_rows(listing.get('list') if isinstance(listing, dict) else None, '统计局指标')]
        if not ids:
            raise RuntimeError(f"统计局「{_nbs_name(node['name'])}」没有指标")
        periods = _nbs_call('/stream/esData', body={'cid': node['_id'], 'indicatorIds': ids, 'daCatalogId': '', 'showType': '1', 'rootId': root, 'das': [{'text': '全国', 'value': '000000000000'}], 'dts': [f'{first}-{last}']})
        for period in _v39_rows(periods, '统计局数据'):
            stamp = str(period['code'])
            if not re.fullmatch('[0-9]{4}([0-9]{2})?' + _NBS_FREQ[freq][1], stamp) or not first <= stamp <= last:
                raise RuntimeError(f'统计局返回了请求区间以外的期 {stamp}')
            label = {'month': f'{stamp[:4]}-{stamp[4:6]}', 'quarter': f'{stamp[:4]}Q{stamp[5:6]}', 'year': stamp[:4]}[freq]
            if not isinstance(period['values'], list):
                raise RuntimeError(f"统计局 {label} 的数据不是列表: {str(period['values'])[:80]}")
            for cell in _v39_rows(period['values'], '统计局数据'):
                value = _v39_num(cell['value'])
                if value is not None:
                    rows.append({'period': label, 'indicator': _nbs_name(cell['i_showname']), 'value': value, 'unit': None if cell.get('du_name') in ('无', '', None) else cell['du_name'], 'table': _nbs_name(node['name'])})
    if not rows:
        raise ValueError(f"统计局在 {start}~{end or '现在'} 没有已发布的数据")
    frame = _v39_frame(rows, 'nbs', NBS_BASE + '/stream/esData')
    if frame.duplicated(['period', 'indicator', 'table']).any():
        raise RuntimeError('统计局同一期同一指标出现两次，结果不可信')
    return frame.sort_values(['period', 'table', 'indicator']).reset_index(drop=True)

# ---- SKILL.md block 83 (in 99 行 → out 85 行) ----
from datetime import datetime, timedelta, timezone
CHINAMONEY_API = 'https://www.chinamoney.com.cn/ags/ms/'
CNY_PAIRS = 'USD/CNY EUR/CNY 100JPY/CNY HKD/CNY GBP/CNY AUD/CNY NZD/CNY SGD/CNY CHF/CNY CAD/CNY CNY/MOP CNY/MYR CNY/RUB CNY/ZAR CNY/KRW CNY/AED CNY/SAR CNY/HUF CNY/PLN CNY/DKK CNY/SEK CNY/NOK CNY/TRY CNY/MXN CNY/THB'.split()
_SHIBOR_TENORS = {'ON': 'on', '1W': '1w', '2W': '2w', '1M': '1m', '3M': '3m', '6M': '6m', '9M': '9m', '1Y': '1y'}

def _chinamoney_windows(start, end):
    """货币网一次最多给一年：按 360 天切片。"""
    first = datetime.strptime(_v39_date(start), '%Y-%m-%d').date()
    last = datetime.strptime(_v39_date(end), '%Y-%m-%d').date() if end else datetime.now(timezone(timedelta(hours=8))).date()
    if first > last:
        raise ValueError('start 不能晚于 end')
    while first <= last:
        stop = min(first + timedelta(days=359), last)
        yield (first.isoformat(), stop.isoformat())
        first = stop + timedelta(days=1)

def _chinamoney_call(path, params, referer):
    response = _v39_http(CHINAMONEY_API + path, params=params, headers={'Referer': referer}, session=V39_RETRY_SESSION)
    payload = _v39_json(response)
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, dict) or str((payload.get('head') or {}).get('rep_code')) != '200':
        raise RuntimeError(f'货币网返回错误: {str(payload)[:160]}')
    if data.get('flagMessage'):
        raise RuntimeError(f"货币网拒绝了请求: {data['flagMessage']}")
    return (data, _v39_rows(payload.get('records'), '货币网 records'))

@_v39_contract
def cny_central_parity(start, end=None, pairs=('USD/CNY', 'EUR/CNY', '100JPY/CNY', 'HKD/CNY')):
    """人民币汇率中间价（外汇交易中心官方，每个交易日 9:15 公布）。返回长表 date / pair / rate。

    pairs: 货币对，写法照来源：'USD/CNY'、'100JPY/CNY'（100 日元兑人民币）、'CNY/KRW'（1 人民币兑韩元）等共 25 个；
           传 None 取全部。早年还没挂牌的货币对没有行。
    """
    wanted = list(pairs) if pairs is not None else None
    if wanted is not None and (isinstance(pairs, str) or not wanted or (not set(wanted) <= set(CNY_PAIRS))):
        raise ValueError('pairs 要传货币对列表（取全部传 None），可选: ' + ' '.join(CNY_PAIRS))
    rows, url = ([], CHINAMONEY_API + 'cm-u-bk-ccpr/CcprHisNew')
    for begin, stop in _chinamoney_windows(start, end):
        page, pages, total, records, columns = (1, 1, None, [], [])
        while page <= pages:
            data, batch = _chinamoney_call('cm-u-bk-ccpr/CcprHisNew', {'startDate': begin, 'endDate': stop, 'currency': ','.join(wanted or []), 'pageNum': page, 'pageSize': 50}, 'https://www.chinamoney.com.cn/chinese/bkccpr/')
            size = (_v39_count(data['pageTotal'], '中间价页数'), _v39_count(data['total'], '中间价条数'))
            if page > 1 and size != (pages, total):
                raise RuntimeError(f'中间价翻页时总数从 {(pages, total)} 变成 {size}，请重试')
            pages, total = size
            labels = _v39_labels(data['searchlist'] if wanted else data['head'], '中间价货币对')
            if page > 1 and labels != columns or (wanted and set(labels) != set(wanted)):
                raise RuntimeError(f'中间价第 {page} 页的货币对是 {labels}，和请求或前一页不一致')
            columns = labels
            records.extend(batch)
            page += 1
        if len(records) != total:
            raise RuntimeError(f'中间价 {begin}~{stop} 应有 {total} 天，实际 {len(records)} 天')
        for rec in records:
            day = _v39_src_date(rec['date'])
            if not begin <= day <= stop or not isinstance(rec['values'], list) or len(rec['values']) != len(columns):
                raise RuntimeError(f'中间价行格式改变: {str(rec)[:120]}')
            rows.extend(({'date': day, 'pair': pair, 'rate': _v39_num(value)} for pair, value in zip(columns, rec['values']) if _v39_num(value) is not None))
    if not rows:
        raise ValueError('所给区间没有人民币中间价（非交易日或太早）')
    frame = _v39_frame(rows, 'chinamoney', url).sort_values(['pair', 'date']).reset_index(drop=True)
    if frame.duplicated(['date', 'pair']).any():
        raise RuntimeError('人民币中间价同一天同一货币对出现两次')
    return frame

@_v39_contract
def shibor_rates(start, end=None):
    """上海银行间同业拆放利率 Shibor（官方，2006-10 起每个交易日 11:00 公布）：隔夜到 1 年共 8 档，单位 %。"""
    rows, url = ([], CHINAMONEY_API + 'cm-u-bk-shibor/ShiborHis')
    for begin, stop in _chinamoney_windows(start, end):
        data, records = _chinamoney_call('cm-u-bk-shibor/ShiborHis', {'lang': 'cn', 'startDate': begin, 'endDate': stop}, 'https://www.chinamoney.com.cn/chinese/bkshibor/')
        for key in ('total', 'totalCount'):
            if data.get(key) is not None and _v39_count(data[key], 'Shibor 条数') != len(records):
                raise RuntimeError(f'Shibor {begin}~{stop} 应有 {data[key]} 天，实际 {len(records)} 天')
        for rec in records:
            day = _v39_src_date(rec['showDateCN'])
            if not begin <= day <= stop:
                raise RuntimeError(f'Shibor 请求 {begin}~{stop} 却返回了 {day}')
            rows.append({'date': day, **{dest: _v39_req_num(rec[src], f'Shibor {src}') for src, dest in _SHIBOR_TENORS.items()}})
    if not rows:
        raise ValueError('所给区间没有 Shibor（非交易日，或早于 2006-10-08）')
    frame = _v39_frame(rows, 'chinamoney', url).sort_values('date').reset_index(drop=True)
    if frame.duplicated(['date']).any():
        raise RuntimeError('Shibor 同一天出现两次')
    return frame

# ---- SKILL.md block 85 (in 178 行 → out 146 行) ----
import calendar
import math
import re
from datetime import datetime, timezone
from io import BytesIO
import pandas as pd
import requests

def _official_code(value):
    value = str(value).strip()
    if not re.fullmatch('[0-9]{6}', value):
        raise ValueError('代码必须是 6 位纯数字；指数 provider 与证券交易所不是同一概念')
    return value

def _official_date(value):
    value = str(value).strip()
    fmt = '%Y%m%d' if re.fullmatch('[0-9]{8}', value) else '%Y-%m-%d'
    return datetime.strptime(value, fmt).date().isoformat()

def _official_number(value, required=False):
    if pd.isna(value) or str(value).strip() in ('', '-', '--'):
        if required:
            raise RuntimeError('官方源缺少必需数值')
        return None
    number = float(str(value).replace(',', ''))
    if not math.isfinite(number):
        raise RuntimeError('官方源返回非有限数值')
    return number

def _official_get(url, params=None, referer=None):
    response = requests.get(url, params=params, headers={'User-Agent': 'Mozilla/5.0', 'Referer': referer or url}, timeout=(10, 40))
    response.raise_for_status()
    return response

def _official_excel(response):
    try:
        frame = pd.read_excel(BytesIO(response.content), dtype=str)
    except (ValueError, OSError) as exc:
        raise RuntimeError('官方源未返回可解析的 Excel；可能未发布或响应结构改变') from exc
    frame.columns = [re.sub('\\s+', '', str(c)) for c in frame.columns]
    return frame

def _official_columns(frame, names):
    missing = set(names) - set(frame.columns)
    if missing:
        raise RuntimeError('官方数据列缺失: ' + ', '.join(sorted(missing)))

def _official_frame(rows, keys, source, url):
    frame = pd.DataFrame(rows)
    if frame.empty or frame.duplicated(keys).any():
        raise RuntimeError('官方数据为空或主键重复，不能当成完整快照')
    frame['source'] = source
    frame['source_url'] = url
    frame['fetched_at'] = datetime.now(timezone.utc).isoformat()
    return frame.sort_values(keys).reset_index(drop=True)

def _official_index_members(index_code, provider, weights):
    index_code = _official_code(index_code)
    if provider not in ('csi', 'cni'):
        raise ValueError('provider 必须是 csi（中证）或 cni（国证）')
    if provider == 'csi':
        kind = 'closeweight' if weights else 'cons'
        url = f'https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/{kind}/{index_code}{kind}.xls'
        response = _official_get(url)
        data = _official_excel(response)
        cols = ['日期Date', '指数代码IndexCode', '成份券代码ConstituentCode', '成份券名称ConstituentName', '交易所Exchange']
        if weights:
            cols.append('权重(%)weight')
    else:
        url = 'https://www.cnindex.com.cn/sample-detail/download-history'
        response = _official_get(url, {'indexcode': index_code})
        data = _official_excel(response)
        cols = ['日期', '样本代码', '样本简称', '权重（%）']
    _official_columns(data, cols)
    rows = []
    for rec in data.to_dict('records'):
        if provider == 'csi':
            if str(rec['指数代码IndexCode']).zfill(6) != index_code:
                raise RuntimeError('中证返回了不同指数的数据')
            code = str(rec['成份券代码ConstituentCode']).zfill(6)
            exchanges = {'上海证券交易所': 'SH', '深圳证券交易所': 'SZ', '北京证券交易所': 'BJ'}
            exchange = exchanges.get(rec['交易所Exchange'])
            if exchange is None:
                raise ValueError('本端点仅支持沪深北成分，请使用相应市场的数据工具')
            row = {'date': _official_date(rec['日期Date']), 'index_code': index_code, 'code': _official_code(code), 'name': rec['成份券名称ConstituentName'], 'exchange': exchange}
            weight = rec.get('权重(%)weight')
        else:
            code = _official_code(rec['样本代码'])
            exchange = 'SH' if code.startswith('6') else 'SZ' if code.startswith(('0', '3')) else 'BJ' if code.startswith(('4', '8', '92')) else None
            if exchange is None:
                raise ValueError('国证该指数包含本端点不支持的证券类型')
            row = {'date': _official_date(rec['日期']), 'index_code': index_code, 'code': code, 'name': rec['样本简称'], 'exchange': exchange}
            weight = rec['权重（%）']
        if weights:
            row['weight_percent'] = _official_number(weight, required=True)
        rows.append(row)
    frame = _official_frame(rows, ['date', 'code', 'exchange'], provider, response.url)
    if frame['date'].nunique() != 1:
        raise RuntimeError('成分文件混有多个日期，不能当作单日快照')
    if weights and (not frame.weight_percent.between(0, 100).all() or not 99 <= frame.weight_percent.sum() <= 101):
        raise RuntimeError('权重范围或合计异常；可能文件残缺或不是百分数口径')
    return frame

def index_constituents(index_code, provider='csi'):
    """最近公布的沪深北成分；date 是源文件日期，不是抓取日。"""
    return _official_index_members(index_code, provider, weights=False)

def index_weights(index_code, provider='csi'):
    """最近公布的指数权重，weight_percent 单位为百分数。"""
    return _official_index_members(index_code, provider, weights=True)

def index_valuation(index_code):
    """中证近期 PE/股息率文件；不含 PB，两种股本口径不混用。"""
    index_code = _official_code(index_code)
    url = f'https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/indicator/{index_code}indicator.xls'
    response = _official_get(url)
    data = _official_excel(response)
    mapping = {'市盈率1（总股本）P/E1': 'pe_total', '市盈率2（计算用股本）P/E2': 'pe_calculation', '股息率1（总股本）D/P1': 'dividend_yield_total_percent', '股息率2（计算用股本）D/P2': 'dividend_yield_calculation_percent'}
    _official_columns(data, ['日期Date', '指数代码IndexCode', *mapping])
    rows = []
    for rec in data.to_dict('records'):
        if str(rec['指数代码IndexCode']).zfill(6) != index_code:
            raise RuntimeError('中证估值文件返回了不同指数')
        rows.append({'date': _official_date(rec['日期Date']), 'index_code': index_code, **{dest: _official_number(rec[src]) for src, dest in mapping.items()}})
    return _official_frame(rows, ['date', 'index_code'], 'csi', response.url)

def trading_calendar(year, month):
    """深交所完整自然月日历。未发布或缺日抛错，周末调休不视为交易日。"""
    if type(year) is not int or type(month) is not int or (not 1 <= month <= 12):
        raise ValueError('year/month 必须为整数，month 在 1–12 之间')
    last = calendar.monthrange(year, month)[1]
    expected = {datetime(year, month, day).date().isoformat() for day in range(1, last + 1)}
    url = 'https://www.szse.cn/api/report/exchange/onepersistenthour/monthList'
    response = _official_get(url, {'month': f'{year}-{month}'})
    data = response.json().get('data')
    if not isinstance(data, list) or not data:
        raise RuntimeError('深交所尚未返回该月日历；不能推断全月休市')
    rows = []
    for rec in data:
        if str(rec.get('jybz')) not in ('0', '1') or not rec.get('jyrq'):
            raise RuntimeError('深交所日历字段异常')
        rows.append({'date': _official_date(rec['jyrq']), 'is_open': str(rec['jybz']) == '1'})
    frame = _official_frame(rows, ['date'], 'szse', response.url)
    if set(frame.date) != expected:
        raise RuntimeError('日历月份错位或日期不完整，不能继续调度')
    return frame

# ---- SKILL.md block 87 (in 76 行 → out 61 行) ----
from datetime import datetime, timedelta, timezone

@_v39_contract
def index_daily(index_code, start, end=None, provider='csi'):
    """指数官方日线：中证指数公司（'csi'，沪深 300 / 中证系列 / 上证系列）或国证指数（'cni'，399xxx / 980xxx 等）。

    返回 date / open / high / low / close / change_pct / volume（股）/ amount（元）/ pe_ttm。
    两家官方单位不同，这里统一换算：中证给股和亿元，国证给万手和亿元。amount 因此只精确到百万元。
    pe_ttm 只有中证给（官网字段名叫 peg，数值是滚动市盈率；早年和部分指数为空），国证恒为 None。
    中证当天的数据要等收盘后才有；部分中证指数早年只有收盘价，开高低为 None。
    ⚠️ 中证接口遇到起始日不是交易日时，会把下一个交易日的数据冒充成起始日那天多给一行（2026-12-14 实测，
    起始日传周六 12-05 会多出一行「12-05」），本函数从更早的日期取起再裁掉，不会带出这一行。
    """
    if provider not in ('csi', 'cni'):
        raise ValueError('provider 只能是 csi（中证）或 cni（国证）')
    code = str(index_code).strip().upper()
    if not re.fullmatch('[0-9A-Z]{6}', code):
        raise ValueError('index_code 要 6 位指数代码，例如 000300 / H30269 / 399001')
    first = _v39_date(start)
    last = _v39_date(end) if end else datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    if first > last:
        raise ValueError('start 不能晚于 end')
    rows = []
    if provider == 'csi':
        url = 'https://www.csindex.com.cn/csindex-home/perf/index-perf'
        earlier = (datetime.strptime(first, '%Y-%m-%d') - timedelta(days=15)).strftime('%Y%m%d')
        payload = _v39_json(_v39_http(url, params={'indexCode': code, 'startDate': earlier, 'endDate': last.replace('-', '')}, headers={'Referer': 'https://www.csindex.com.cn/'}))
        if not isinstance(payload, dict) or str(payload.get('code')) != '200':
            raise RuntimeError(f'中证指数返回错误: {str(payload)[:160]}')
        for rec in _v39_rows(payload.get('data'), '中证指数日线'):
            if rec['indexCode'] != code:
                raise RuntimeError(f"中证返回了 {rec['indexCode']}，不是请求的 {code}")
            amount = _v39_num(rec['tradingValue'])
            rows.append({'date': _v39_src_date(rec['tradeDate']), 'name': rec['indexNameCn'], **{k: _v39_num(rec[k]) for k in ('open', 'high', 'low')}, 'close': _v39_req_num(rec['close'], '收盘'), 'change_pct': _v39_num(rec['changePct']), 'volume': _v39_num(rec['tradingVol']), 'amount': None if amount is None else round(amount * 100000000.0, 2), 'pe_ttm': _v39_num(rec['peg'])})
    else:
        url = 'http://hq.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat'
        payload = _v39_json(_v39_http(url, params={'indexCode': code, 'startDate': first, 'endDate': last, 'frequency': 'day'}, headers={'Referer': 'http://www.cnindex.com.cn/'}))
        data = payload.get('data') if isinstance(payload, dict) else None
        if not isinstance(data, dict) or payload.get('code') != 200:
            raise RuntimeError(f'国证指数返回错误: {str(payload)[:160]}')
        fields = data.get('item')
        if fields != ['timestamp', 'current', 'high', 'open', 'low', 'close', 'chg', 'percent', 'amount', 'volume', 'avg']:
            raise RuntimeError(f'国证指数日线的列改变: {fields}')
        if data.get('indexCode') != code:
            raise RuntimeError(f"国证返回了 {data.get('indexCode')}，不是请求的 {code}")
        for values in data.get('data') or []:
            if not isinstance(values, list) or len(values) != len(fields):
                raise RuntimeError(f'国证指数日线行格式改变: {str(values)[:120]}')
            rec = dict(zip(fields, values))
            amount, volume = (_v39_num(rec['amount']), _v39_num(rec['volume']))
            percent = rec['percent']
            rows.append({'date': _v39_src_date(rec['timestamp']), 'name': data.get('indexName'), **{k: _v39_num(rec[k]) for k in ('open', 'high', 'low')}, 'close': _v39_req_num(rec['close'], '收盘'), 'change_pct': _v39_num(percent.rstrip('%') if isinstance(percent, str) else percent), 'volume': None if volume is None else round(volume * 1000000.0), 'amount': None if amount is None else round(amount * 100000000.0, 2), 'pe_ttm': None})
    rows = [r for r in rows if first <= r['date'] <= last]
    if not rows:
        raise ValueError(f"{('中证' if provider == 'csi' else '国证')}没有 {code} 在 {first}~{last} 的日线（代码不属于这家 / 区间内无交易日）")
    frame = _v39_frame(rows, provider, url)
    frame.insert(0, 'code', code)
    frame = frame.sort_values('date').reset_index(drop=True)
    if frame.duplicated(['date']).any():
        raise RuntimeError('指数日线同一天出现两次')
    return frame

# ---- SKILL.md block 89 (in 734 行 → out 558 行) ----
import csv
import io
import json
import re
from xml.etree import ElementTree
FUTURES_EXCHANGES = ('SHFE', 'INE', 'CZCE', 'CFFEX', 'GFEX')
_SHFE_HOSTS = {'SHFE': 'https://www.shfe.com.cn', 'INE': 'https://www.ine.cn'}
CZCE_FILE_URL = 'https://www.czce.com.cn/cn/DFSStaticFiles/{kind}/{year}/{ymd}/{name}.txt'
CZCE_FIRST_DAY = '20150921'
CFFEX_DAILY_URL = 'http://www.cffex.com.cn/fzjy/mrhq/{ym}/{dd}/{ymd}_1.csv'
CFFEX_DAILY_XML = 'http://www.cffex.com.cn/fzjy/mrhq/{ym}/{dd}/index.xml'
CFFEX_RANK_URL = 'http://www.cffex.com.cn/sj/ccpm/{ym}/{dd}/{product}_1.csv'
CFFEX_RANK_FIRST_DAY = {'IF': '20100416', 'IH': '20150416', 'IC': '20150416', 'IM': '20220722', 'TS': '20180817', 'TF': '20130906', 'T': '20150320', 'TL': '20230421'}
GFEX_DAILY_URL = 'http://www.gfex.com.cn/u/interfacesWebTiDayQuotes/loadList'
SINA_HQ_URL = 'https://hq.sinajs.cn/list='
SINA_FUT_KLINE_URL = 'https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_{code}=/InnerFuturesNewService.getDailyKLine'
SGE_DAILY_URL = 'https://www.sge.com.cn/graph/Dailyhq'
_CFFEX_SINA_PRODUCTS = ('IF', 'IH', 'IC', 'IM', 'TS', 'TF', 'T', 'TL')
_DCE_HINT = "大商所官网有 JS 反爬（纯 HTTP 返回 412），不提供官方日行情；大商所品种（豆粕 M、铁矿 I、塑料 L…）请用 futures_kline('M0') 取逐日 K 线（新浪），futures_realtime('M0') 取实时/收盘快照"
_FUT_COLUMNS = ['date', 'exchange', 'symbol', 'product', 'open', 'high', 'low', 'close', 'settle', 'pre_settle', 'volume', 'open_interest', 'oi_change', 'turnover_10k']
_OPT_COLUMNS = ['date', 'exchange', 'symbol', 'series', 'option_type', 'strike', 'open', 'high', 'low', 'close', 'settle', 'pre_settle', 'volume', 'open_interest', 'oi_change', 'turnover_10k', 'delta', 'iv_pct', 'series_iv_pct']
_RANK_COLUMNS = ['date', 'exchange', 'level', 'symbol', 'rank', 'volume_member', 'volume', 'volume_chg', 'long_member', 'long_oi', 'long_chg', 'short_member', 'short_oi', 'short_chg']

def _fut_price(value):
    """期货/期权价格：0 不是有效价格（无成交时交易所填 0 或空），统一成 None。"""
    number = _v39_num(value)
    return None if number == 0 else number

def _fut_product(code):
    """合约代码的品种字母（rb2610 -> rb、IF2609 -> IF）；不是字母开头说明来源格式变了。"""
    match = re.match('[A-Za-z]+', str(code))
    if not match:
        raise RuntimeError(f'合约代码 {code!r} 不是字母开头，格式可能已变')
    return match.group(0)

def _fut_exchange(exchange):
    exchange = str(exchange).upper()
    if exchange == 'DCE':
        raise ValueError(_DCE_HINT)
    if exchange not in FUTURES_EXCHANGES:
        raise ValueError('exchange 只能是 ' + ' / '.join(FUTURES_EXCHANGES) + '（大商所见 futures_kline / futures_realtime）')
    return exchange

def _shfe_json(exchange, path, ymd, key, allow_missing=False):
    """上期所 / 上期能源的 .dat（实为 JSON）。非交易日官网 404；allow_missing 时返回 (None, url)。
    key 是调用方要读的行列表字段（o_curinstrument / o_cursor）；顶层不是对象、它不是由对象组成的列表，抛 RuntimeError。"""
    url = f'{_SHFE_HOSTS[exchange]}/data/tradedata/{path}{ymd}.dat'
    first = _INE_FIRST_DAY.get(path) if exchange == 'INE' else None
    if first and ymd < first:
        if allow_missing:
            return (None, url)
        raise ValueError(f'上期能源该类数据从 {first} 起才有（{ymd} 早于首日）')
    response = _v39_http(url, timeout=(10, 60), allow_status=(404,))
    payload = None
    if response.status_code != 404:
        try:
            payload = json.loads(response.content.decode('utf-8'))
        except ValueError as exc:
            raise RuntimeError(f'{exchange} {url} 返回的不是 JSON，可能是错误页') from exc
        rows = payload.get(key) if isinstance(payload, dict) else None
        if not isinstance(rows, list) or not all((isinstance(r, dict) for r in rows)):
            raise RuntimeError(f'{exchange} {url} 的 {key} 不是由对象组成的列表，格式可能已变')
        reported = payload.get('report_date')
        if reported is not None and str(reported) != ymd:
            raise RuntimeError(f'{exchange} 返回的 report_date={reported}，不是 {ymd}')
        if reported is None and (not any((v for v in payload.values() if isinstance(v, list)))):
            payload = None
    if payload is None:
        if allow_missing:
            return (None, url)
        raise ValueError(f'{exchange} {ymd} 没有数据：非交易日、尚未发布或该品种当时未上市')
    return (payload, url)

def _czce_text(kind, name, ymd):
    if ymd < CZCE_FIRST_DAY:
        raise ValueError(f'郑商所数据从 {CZCE_FIRST_DAY} 起接入（更早的文件是另一套格式）')
    url = CZCE_FILE_URL.format(kind=kind, year=ymd[:4], ymd=ymd, name=name)
    response = _v39_http(url, timeout=(10, 60), allow_status=(404,))
    if response.status_code == 404:
        raise ValueError(f'郑商所 {ymd} 没有 {name}：非交易日或尚未发布')
    try:
        text = response.content.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = response.content.decode('gbk')
    if f'({ymd[:4]}-{ymd[4:6]}-{ymd[6:]})' not in text.split('\n', 1)[0] + text[:200]:
        raise RuntimeError(f'郑商所 {name} 标题里的日期不是 {ymd}')
    return (text, url)
_CZCE_HEADER_ALIAS = {'品种月份': '合约代码', '品种代码': '合约代码', '空盘量': '持仓量'}

def _czce_table(text, header_prefix):
    """郑商所竖线分隔表：返回 (表头, 数据行)，千分位逗号已去掉，小计/总计已剔除。"""
    lines = [line for line in text.splitlines() if '|' in line]
    header = [_CZCE_HEADER_ALIAS.get(c.strip(), c.strip()) for c in lines[0].split('|')] if lines else []
    if not header or header[0] != header_prefix:
        raise RuntimeError('郑商所文件表头改变')
    rows = []
    for line in lines[1:]:
        cells = [c.strip().replace(',', '') for c in line.split('|')]
        if not cells[0] or cells[0].endswith(('小计', '总计', '合计')):
            continue
        rows.append(dict(zip(header, cells)))
    return (header, rows)

def _cffex_csv(url, allow_missing=False):
    response = _v39_http(url, timeout=(10, 60), allow_status=(302, 404), allow_redirects=False)
    if response.status_code in (302, 404):
        if allow_missing:
            return None
        raise ValueError(f'中金所没有该文件（非交易日或尚未发布）: {url}')
    return list(csv.reader(io.StringIO(response.content.decode('gbk'))))

def _cffex_daily_table(ymd):
    """中金所日行情 CSV（期货 + 期权同一个文件）。CSV 里没有交易日列，同目录的 index.xml 每行都带
    tradingday；用它核对交易日，并逐合约核对成交量 / 收盘价 / 持仓量，对不上就抛 RuntimeError，
    不把别的交易日的文件标成这一天（2010–2026 抽 5 天实测两者逐合约一致）。"""
    url = CFFEX_DAILY_URL.format(ym=ymd[:6], dd=ymd[6:], ymd=ymd)
    table = _cffex_csv(url)
    if not table or table[0][:3] != ['合约代码', '今开盘', '最高价']:
        raise RuntimeError('中金所日行情表头改变')
    xml_url = CFFEX_DAILY_XML.format(ym=ymd[:6], dd=ymd[6:])
    response = _v39_http(xml_url, timeout=(10, 60), allow_status=(302, 404), allow_redirects=False)
    if response.status_code in (302, 404):
        raise RuntimeError(f'中金所 {ymd} 有行情 CSV 却没有 index.xml，无法核对交易日: {xml_url}')
    if b'<!DOCTYPE' in response.content or b'<!ENTITY' in response.content:
        raise RuntimeError(f'中金所 index.xml 含 DOCTYPE / ENTITY，拒绝解析: {xml_url}')
    try:
        nodes = ElementTree.fromstring(response.content).findall('dailydata')
    except ElementTree.ParseError as exc:
        raise RuntimeError(f'中金所 index.xml 无法解析: {exc}') from exc
    witness = {}
    for node in nodes:
        values = {k: (node.findtext(k) or '').strip() for k in ('instrumentid', 'tradingday', 'volume', 'closeprice', 'openinterest')}
        if values['tradingday'] != ymd:
            raise RuntimeError(f"中金所 index.xml 的交易日是 {values['tradingday']}，不是 {ymd}")
        witness[values['instrumentid']] = tuple((_v39_num(values[k]) for k in ('volume', 'closeprice', 'openinterest')))
    header = [c.strip() for c in table[0]]
    csv_rows = {}
    for rec in table[1:]:
        code = rec[0].strip() if rec else ''
        if not code or code in ('小计', '合计', '总计'):
            continue
        r = dict(zip(header, rec))
        csv_rows[code] = tuple((_v39_num(r.get(k)) for k in ('成交量', '今收盘', '持仓量')))
    if not witness or len(witness) != len(nodes) or csv_rows != witness:
        diff = sorted(set(csv_rows) ^ set(witness)) or sorted((k for k in csv_rows if csv_rows[k] != witness.get(k)))
        raise RuntimeError(f'中金所 {ymd} 行情 CSV 与 index.xml 对不上（{len(csv_rows)} / {len(witness)} 个合约，例如 {diff[:3]}），不能确认 CSV 属于这一天')
    return (table, url)
_CFFEX_RANK_SUB = ['会员简称', '成交量', '比上一交易日增减', '会员简称', '持买单量', '比上一交易日增减', '会员简称', '持卖单量', '比上一交易日增减']

def _cffex_rank_rows(table, product, ymd):
    """中金所持仓排名 CSV → 行。只在核对过两行表头的「排名」段里取数，列顺序不对就抛错。
    2015 年前后的旧文件在排名段前面还有一段「会员类别」合计（表头同样以 交易日,合约 开头），跳过。"""
    out, in_rank, i = ([], False, 0)
    while i < len(table):
        cells = [c.strip() for c in table[i]]
        if cells[:2] == ['交易日', '合约']:
            in_rank = cells[2:3] == ['排名']
            if in_rank:
                sub = [c.strip() for c in table[i + 1][3:12]] if i + 1 < len(table) else []
                if cells[3:12:3] != ['成交量排名', '持买单量排名', '持卖单量排名'] or sub != _CFFEX_RANK_SUB:
                    raise RuntimeError(f'中金所 {product} 持仓排名表头变了: {cells} / {sub}')
                i += 1
        elif cells[2:3] and cells[2].isdigit():
            if not in_rank:
                raise RuntimeError(f'中金所 {product} 持仓排名在排名表头之前出现数据行: {cells}')
            if len(cells) < 12:
                raise RuntimeError(f'中金所 {product} 持仓排名行缺列: {cells}')
            if cells[0] != ymd:
                raise RuntimeError(f'中金所 {product} 持仓排名交易日是 {cells[0]}，不是 {ymd}')
            out.append({'level': 'contract', 'symbol': cells[1], 'rank': int(cells[2]), 'volume_member': _rank_member(cells[3]), 'volume': _v39_num(cells[4]), 'volume_chg': _v39_num(cells[5]), 'long_member': _rank_member(cells[6]), 'long_oi': _v39_num(cells[7]), 'long_chg': _v39_num(cells[8]), 'short_member': _rank_member(cells[9]), 'short_oi': _v39_num(cells[10]), 'short_chg': _v39_num(cells[11])})
        i += 1
    return out

def _gfex_rows(ymd, trade_type):
    response = _v39_http(GFEX_DAILY_URL, method='POST', data={'trade_date': ymd, 'trade_type': trade_type}, headers={'Referer': 'http://www.gfex.com.cn/gfex/rihq/hqsj_tjsj.shtml'})
    payload = _v39_json(response)
    if not isinstance(payload, dict) or str(payload.get('code')) != '0':
        raise RuntimeError(f'广期所返回错误: {str(payload)[:200]}')
    param = payload.get('param')
    if not isinstance(param, dict):
        raise RuntimeError(f'广期所没有回显请求参数（param 应为对象）: {str(payload)[:200]}')
    data = _v39_rows(payload.get('data'), '广期所 data')
    if param.get('trade_date') not in ([ymd], ymd) or param.get('trade_type') not in ([str(trade_type)], str(trade_type)):
        raise RuntimeError(f'广期所回显的请求参数 {param} 与请求的 {ymd}/{trade_type} 不符')
    rows = []
    for r in data:
        if str(r.get('variety', '')).endswith(('小计', '总计')):
            continue
        if not r.get('delivMonth'):
            raise RuntimeError(f'广期所合约行缺 delivMonth，格式可能已变: {str(r)[:120]}')
        rows.append(r)
    if not rows:
        raise ValueError(f'广期所 {ymd} 没有行情：非交易日或尚未发布')
    return (rows, response.url)
_INE_FIRST_DAY = {'future/dailydata/kx': '20180326', 'future/dailydata/pm': '20200703', 'option/dailydata/kx': '20210621'}

def _shfe_ine_ids(path, ymd, key, field):
    """上期所文件里混有上期能源的品种；取能源中心同一天的 ID 集合用来剔除。
    能源中心该文件第一天之前没有文件（或是空壳），上期所文件里也没有能源品种，返回空集合；
    第一天起缺文件不能当成「没有能源品种」，否则 sc 等合约会被标成上期所，直接抛 RuntimeError。"""
    payload, url = _shfe_json('INE', path, ymd, key, allow_missing=True)
    ids = {str(r[field]).strip() for r in payload[key]} if payload else set()
    if not ids and ymd >= _INE_FIRST_DAY[path]:
        raise RuntimeError(f'上期能源 {ymd} 的对照文件缺失或为空（{url}），无法从上期所数据里剔除能源品种；可能尚未发布，稍后重试')
    return ids

@_v39_contract
def futures_daily(date, exchange):
    """期货日行情（交易所官方收盘数据）— 上期所 / 上期能源 / 郑商所 / 中金所 / 广期所。

    exchange: 'SHFE' / 'INE' / 'CZCE' / 'CFFEX' / 'GFEX'；大商所（DCE）官网有反爬，见 futures_kline / futures_realtime。
    一行一个合约（不含小计），settle 为当日结算价，turnover_10k 单位万元，价格为 0 的统一成 None。
    上期所的官方文件里也包含上期能源的品种（原油、20号胶等），这里按能源中心同日文件剔除，
    所以 SHFE 与 INE 两次调用不会重复。非交易日抛 ValueError。
    实测可用起点：上期所 2002-01-07 起（2021 年及以前没有成交额，turnover_10k 为 None）；
    上期能源 2018-03 开业；郑商所 2015-09-21 起（更早是另一套格式，未接入）；中金所 2010-04-16 开业即有；广期所 2022-12 开业。
    """
    exchange = _fut_exchange(exchange)
    day = _v39_date(date)
    ymd = day.replace('-', '')
    rows = []
    if exchange in ('SHFE', 'INE'):
        payload, url = _shfe_json(exchange, 'future/dailydata/kx', ymd, 'o_curinstrument')
        skip = _shfe_ine_ids('future/dailydata/kx', ymd, 'o_curinstrument', 'PRODUCTID') if exchange == 'SHFE' else set()
        for r in payload['o_curinstrument']:
            month = str(r.get('DELIVERYMONTH', '')).strip()
            product_id = r['PRODUCTID'].strip()
            if not product_id.endswith('_f') or not month.isdigit() or product_id in skip:
                continue
            rows.append({'symbol': product_id[:-2] + month, 'product': r['PRODUCTNAME'].strip(), 'open': _fut_price(r['OPENPRICE']), 'high': _fut_price(r['HIGHESTPRICE']), 'low': _fut_price(r['LOWESTPRICE']), 'close': _fut_price(r['CLOSEPRICE']), 'settle': _fut_price(r['SETTLEMENTPRICE']), 'pre_settle': _fut_price(r['PRESETTLEMENTPRICE']), 'volume': _v39_num(r['VOLUME']), 'open_interest': _v39_num(r['OPENINTEREST']), 'oi_change': _v39_num(r['OPENINTERESTCHG']), 'turnover_10k': _v39_num(r.get('TURNOVER'))})
    elif exchange == 'CZCE':
        text, url = _czce_text('Future', 'FutureDataDaily', ymd)
        _, table = _czce_table(text, '合约代码')
        for r in table:
            rows.append({'symbol': r['合约代码'], 'product': _fut_product(r['合约代码']), 'open': _fut_price(r['今开盘']), 'high': _fut_price(r['最高价']), 'low': _fut_price(r['最低价']), 'close': _fut_price(r['今收盘']), 'settle': _fut_price(r['今结算']), 'pre_settle': _fut_price(r['昨结算']), 'volume': _v39_num(r['成交量(手)']), 'open_interest': _v39_num(r['持仓量']), 'oi_change': _v39_num(r['增减量']), 'turnover_10k': _v39_num(r['成交额(万元)'])})
    elif exchange == 'CFFEX':
        table, url = _cffex_daily_table(ymd)
        for rec in table[1:]:
            code = rec[0].strip()
            if not code or code in ('小计', '合计', '总计') or '-C-' in code or ('-P-' in code):
                continue
            r = dict(zip(table[0], rec))
            rows.append({'symbol': code, 'product': _fut_product(code), 'open': _fut_price(r['今开盘']), 'high': _fut_price(r['最高价']), 'low': _fut_price(r['最低价']), 'close': _fut_price(r['今收盘']), 'settle': _fut_price(r['今结算']), 'pre_settle': _fut_price(r['前结算']), 'volume': _v39_num(r['成交量']), 'open_interest': _v39_num(r['持仓量']), 'oi_change': _v39_num(r['持仓变化']), 'turnover_10k': _v39_num(r['成交金额'])})
    else:
        data, url = _gfex_rows(ymd, 0)
        for r in data:
            rows.append({'symbol': r['varietyOrder'] + r['delivMonth'], 'product': r['variety'], 'open': _fut_price(r['open']), 'high': _fut_price(r['high']), 'low': _fut_price(r['low']), 'close': _fut_price(r['close']), 'settle': _fut_price(r['clearPrice']), 'pre_settle': _fut_price(r['lastClear']), 'volume': _v39_num(r['volumn']), 'open_interest': _v39_num(r['openInterest']), 'oi_change': _v39_num(r['diffI']), 'turnover_10k': _v39_num(r['turnover'])})
    if not rows:
        raise RuntimeError(f'{exchange} {day} 解析出 0 个期货合约，格式可能已变')
    for row in rows:
        row['date'], row['exchange'] = (day, exchange)
    frame = _v39_frame(rows, exchange.lower(), url, _FUT_COLUMNS)
    if frame.duplicated(['symbol']).any():
        raise RuntimeError(f'{exchange} {day} 期货合约代码重复')
    return frame
_OPTION_CODE = re.compile('^([A-Za-z]+\\d{3,4}(?:[A-Z]{2})?)-?([CP])-?(\\d+(?:\\.\\d+)?)$')

@_v39_contract
def options_daily(date, exchange):
    """商品期权 / 股指期权日行情（交易所官方）— 上期所 / 上期能源 / 郑商所 / 中金所 / 广期所。

    series：期权系列（商品期权 = 标的期货合约，如 cu2610；中金所 = HO/IO/MO + 月份；
    郑商所部分品种另有 CF701MS 这类带后缀的系列，按官方代码原样保留，与 CF701 分开）。
    delta：交易所公布值（中金所不公布，为 None）。
    iv_pct：逐合约隐含波动率 %（郑商所、广期所公布）；series_iv_pct：上期所/能源中心按系列公布的
    隐含波动率（官方 SIGMA × 100）。ETF 期权不在这里，见 Layer 9。非交易日抛 ValueError。
    各所期权上市时间不同（上期所铜期权 2018-09、郑商所白糖期权 2017-04），之前的日期抛 ValueError。
    """
    exchange = _fut_exchange(exchange)
    day = _v39_date(date)
    ymd = day.replace('-', '')
    rows = []
    if exchange in ('SHFE', 'INE'):
        payload, url = _shfe_json(exchange, 'option/dailydata/kx', ymd, 'o_curinstrument')
        skip = _shfe_ine_ids('option/dailydata/kx', ymd, 'o_curinstrument', 'PRODUCTID') if exchange == 'SHFE' else set()
        sigma_rows = _v39_rows(payload.get('o_cursigma'), f'{exchange} {url} 的 o_cursigma')
        if not all(('INSTRUMENTID' in r for r in sigma_rows)):
            raise RuntimeError(f'{exchange} {url} 的 o_cursigma 行没有 INSTRUMENTID')
        sigma = {}
        for r in sigma_rows:
            series_id = str(r['INSTRUMENTID']).strip()
            if series_id in ('小计', '合计', '总计'):
                continue
            if not series_id:
                raise RuntimeError(f'{exchange} {url} 的 o_cursigma 有空的 INSTRUMENTID')
            if series_id in sigma:
                raise RuntimeError(f'{exchange} {url} 的 o_cursigma 里 {series_id} 出现两次，隐含波动率会互相覆盖')
            sigma[series_id] = _v39_req_num(r.get('SIGMA'), f'{exchange} {series_id} 的 SIGMA')
        for r in payload['o_curinstrument']:
            code = str(r.get('INSTRUMENTID', '')).strip()
            kind = {'1': 'C', '2': 'P'}.get(str(r.get('OPTIONSTYPE')))
            if kind is None or r['PRODUCTID'].strip() in skip:
                continue
            parsed = _OPTION_CODE.match(code)
            if not parsed or parsed.group(2) != kind:
                raise RuntimeError(f"{exchange} 期权 {code} 的代码与 OPTIONSTYPE={r.get('OPTIONSTYPE')} 不一致")
            series = str(r['UNDERLYINGINSTRID']).strip()
            if series not in sigma:
                raise RuntimeError(f'{exchange} {url} 的 o_cursigma 里没有系列 {series}，结果不完整')
            iv = sigma[series]
            rows.append({'symbol': code, 'series': series, 'option_type': kind, 'strike': _v39_num(r['STRIKEPRICE']), 'open': _fut_price(r['OPENPRICE']), 'high': _fut_price(r['HIGHESTPRICE']), 'low': _fut_price(r['LOWESTPRICE']), 'close': _fut_price(r['CLOSEPRICE']), 'settle': _fut_price(r['SETTLEMENTPRICE']), 'pre_settle': _fut_price(r['PRESETTLEMENTPRICE']), 'volume': _v39_num(r['VOLUME']), 'open_interest': _v39_num(r['OPENINTEREST']), 'oi_change': _v39_num(r['OPENINTERESTCHG']), 'turnover_10k': _v39_num(r['TURNOVER']), 'delta': _v39_num(r.get('DELTA')), 'iv_pct': None, 'series_iv_pct': round(iv * 100, 4) if iv is not None else None})
    elif exchange == 'CZCE':
        text, url = _czce_text('Option', 'OptionDataDaily', ymd)
        if '无交易记录' in text:
            raise ValueError(f'郑商所 {ymd} 没有期权成交记录（郑商所期权 2017-04-19 起上市）')
        _, table = _czce_table(text, '合约代码')
        for r in table:
            parsed = _OPTION_CODE.match(r['合约代码'])
            if not parsed:
                raise RuntimeError(f"郑商所期权代码无法解析: {r['合约代码']}")
            rows.append({'symbol': r['合约代码'], 'series': parsed.group(1), 'option_type': parsed.group(2), 'strike': _v39_num(parsed.group(3)), 'open': _fut_price(r['今开盘']), 'high': _fut_price(r['最高价']), 'low': _fut_price(r['最低价']), 'close': _fut_price(r['今收盘']), 'settle': _fut_price(r['今结算']), 'pre_settle': _fut_price(r['昨结算']), 'volume': _v39_num(r['成交量(手)']), 'open_interest': _v39_num(r['持仓量']), 'oi_change': _v39_num(r['增减量']), 'turnover_10k': _v39_num(r['成交额(万元)']), 'delta': _v39_num(r['DELTA']), 'iv_pct': _v39_num(r['隐含波动率']), 'series_iv_pct': None})
    elif exchange == 'CFFEX':
        table, url = _cffex_daily_table(ymd)
        for rec in table[1:]:
            code = rec[0].strip()
            if '-C-' not in code and '-P-' not in code:
                continue
            parsed = _OPTION_CODE.match(code)
            if not parsed:
                raise RuntimeError(f'中金所期权代码无法解析: {code}')
            r = dict(zip(table[0], rec))
            rows.append({'symbol': code, 'series': parsed.group(1), 'option_type': parsed.group(2), 'strike': _v39_num(parsed.group(3)), 'open': _fut_price(r['今开盘']), 'high': _fut_price(r['最高价']), 'low': _fut_price(r['最低价']), 'close': _fut_price(r['今收盘']), 'settle': _fut_price(r['今结算']), 'pre_settle': _fut_price(r['前结算']), 'volume': _v39_num(r['成交量']), 'open_interest': _v39_num(r['持仓量']), 'oi_change': _v39_num(r['持仓变化']), 'turnover_10k': _v39_num(r['成交金额']), 'delta': None, 'iv_pct': None, 'series_iv_pct': None})
    else:
        data, url = _gfex_rows(ymd, 1)
        for r in data:
            parsed = _OPTION_CODE.match(r['delivMonth'])
            if not parsed:
                raise RuntimeError(f"广期所期权代码无法解析: {r['delivMonth']}")
            rows.append({'symbol': r['delivMonth'], 'series': parsed.group(1), 'option_type': parsed.group(2), 'strike': _v39_num(parsed.group(3)), 'open': _fut_price(r['open']), 'high': _fut_price(r['high']), 'low': _fut_price(r['low']), 'close': _fut_price(r['close']), 'settle': _fut_price(r['clearPrice']), 'pre_settle': _fut_price(r['lastClear']), 'volume': _v39_num(r['volumn']), 'open_interest': _v39_num(r['openInterest']), 'oi_change': _v39_num(r['diffI']), 'turnover_10k': _v39_num(r['turnover']), 'delta': _v39_num(r['delta']), 'iv_pct': _v39_num(r['impliedVolatility']), 'series_iv_pct': None})
    if not rows:
        raise RuntimeError(f'{exchange} {day} 解析出 0 个期权合约，格式可能已变')
    for row in rows:
        row['date'], row['exchange'] = (day, exchange)
    frame = _v39_frame(rows, exchange.lower(), url, _OPT_COLUMNS)
    if frame.duplicated(['symbol']).any():
        raise RuntimeError(f'{exchange} {day} 期权合约代码重复')
    return frame

def _rank_member(value):
    value = str(value or '').strip()
    return value if value and value != '-' else None

@_v39_contract
def futures_position_rank(date, exchange, symbol=None):
    """期货会员成交量 / 持买单 / 持卖单前 20 名（交易所官方持仓排名）。

    exchange: 'SHFE' / 'INE' / 'CZCE' / 'CFFEX'（广期所、大商所未接入）。
    level='contract' 为单个合约；level='product' 为品种合计，只有郑商所公布（symbol 为品种字母，如 AP）。
    上期所 / 能源中心文件里的 cuall 行是按会员类型的汇总、没有名次，已剔除。
    symbol 可选，按合约或品种过滤（不区分大小写）。中金所按 IF/IH/IC/IM/TS/TF/T/TL 各取一个文件，
    当天已上市的品种缺任何一个都抛 RuntimeError（不返回部分品种）；source_url 列出实际读取的文件。
    上期能源 2019 年的排名文件是空的（抛 ValueError），实测 2021 年起有数据。
    """
    exchange = _fut_exchange(exchange)
    if exchange == 'GFEX':
        raise ValueError('广期所持仓排名未接入')
    day = _v39_date(date)
    ymd = day.replace('-', '')
    rows = []
    if exchange in ('SHFE', 'INE'):
        payload, url = _shfe_json(exchange, 'future/dailydata/pm', ymd, 'o_cursor')
        skip = _shfe_ine_ids('future/dailydata/pm', ymd, 'o_cursor', 'INSTRUMENTID') if exchange == 'SHFE' else set()
        for r in payload['o_cursor']:
            code = str(r['INSTRUMENTID']).strip()
            rank = _v39_num(r['RANK'])
            if rank is None:
                raise RuntimeError(f'{exchange} {code} 持仓排名缺名次字段')
            if not 1 <= rank <= 20 or code in skip:
                continue
            rows.append({'level': 'contract', 'symbol': code, 'rank': int(rank), 'volume_member': _rank_member(r['PARTICIPANTABBR1']), 'volume': _v39_num(r['CJ1']), 'volume_chg': _v39_num(r['CJ1_CHG']), 'long_member': _rank_member(r['PARTICIPANTABBR2']), 'long_oi': _v39_num(r['CJ2']), 'long_chg': _v39_num(r['CJ2_CHG']), 'short_member': _rank_member(r['PARTICIPANTABBR3']), 'short_oi': _v39_num(r['CJ3']), 'short_chg': _v39_num(r['CJ3_CHG'])})
    elif exchange == 'CZCE':
        text, url = _czce_text('Future', 'FutureDataHolding', ymd)
        level = code = None
        for line in text.splitlines():
            head = re.match('^(品种|合约)：\\s*(\\S+)\\s+日期：', line)
            if head:
                level = 'product' if head.group(1) == '品种' else 'contract'
                found = re.search('[A-Za-z]+\\d*$', head.group(2))
                if not found:
                    raise RuntimeError(f'郑商所持仓排名表头认不出品种 / 合约: {line[:60]}')
                code = found.group(0)
                continue
            cells = [c.strip().replace(',', '') for c in line.split('|')]
            if len(cells) < 10 or not cells[0].isdigit():
                continue
            if code is None:
                raise RuntimeError('郑商所持仓排名在品种/合约标题之前出现数据行')
            rows.append({'level': level, 'symbol': code, 'rank': int(cells[0]), 'volume_member': _rank_member(cells[1]), 'volume': _v39_num(cells[2]), 'volume_chg': _v39_num(cells[3]), 'long_member': _rank_member(cells[4]), 'long_oi': _v39_num(cells[5]), 'long_chg': _v39_num(cells[6]), 'short_member': _rank_member(cells[7]), 'short_oi': _v39_num(cells[8]), 'short_chg': _v39_num(cells[9])})
    else:
        expected = [p for p, first in CFFEX_RANK_FIRST_DAY.items() if ymd >= first]
        if not expected:
            raise ValueError('中金所持仓排名从 2010-04-16（沪深300 期货上市）起才有')
        urls, missing = ([], [])
        for product in expected:
            file_url = CFFEX_RANK_URL.format(ym=ymd[:6], dd=ymd[6:], product=product)
            table = _cffex_csv(file_url, allow_missing=True)
            if table is None:
                missing.append(product)
                continue
            urls.append(file_url)
            parsed = _cffex_rank_rows(table, product, ymd)
            rows.extend(parsed)
            if not parsed:
                raise RuntimeError(f'中金所 {product} {day} 持仓排名文件解析出 0 行，格式可能已变')
        if len(missing) == len(expected):
            raise ValueError(f'中金所 {day} 没有持仓排名：非交易日或尚未发布')
        if missing:
            raise RuntimeError(f"中金所 {day} 缺少已上市品种 {'/'.join(missing)} 的持仓排名，结果不完整（可能尚未全部发布，稍后重试）")
        url = ' | '.join(urls)
    if not rows:
        raise RuntimeError(f'{exchange} {day} 持仓排名解析出 0 行，格式可能已变')
    for row in rows:
        row['date'], row['exchange'] = (day, exchange)
    frame = _v39_frame(rows, exchange.lower(), url, _RANK_COLUMNS)
    if frame.duplicated(['level', 'symbol', 'rank']).any():
        raise RuntimeError(f'{exchange} {day} 持仓排名 合约+名次 重复')
    if symbol:
        frame = frame[frame['symbol'].str.upper() == str(symbol).upper()].reset_index(drop=True)
    return frame

def _sina_hq(codes):
    response = _v39_http(SINA_HQ_URL + ','.join(codes), headers={'Referer': 'https://finance.sina.com.cn/'})
    out = {}
    for key, body in re.findall('var hq_str_([^=]+)="([^"]*)"', response.content.decode('gbk', 'replace')):
        out[key] = body.split(',') if body else []
    if not out:
        raise RuntimeError(f'新浪行情页没有 hq_str 变量（{response.url}），格式可能已变')
    return (out, response.url)

@_v39_contract
def futures_realtime(symbols):
    """国内期货实时行情（新浪）— 覆盖全部六家交易所，大商所品种只能走这里。

    symbols: 'RB0'（主力连续）/ 'CU2610' / 'IF2609' / 'M0' 等，可传列表；带不带 'nf_' 前缀都行。
    中金所品种（IF/IH/IC/IM/TS/TF/T/TL）另有 pre_close / 涨跌停价。无效代码抛 ValueError。
    盘中是实时价；收盘后是当日收盘快照，结算价以 futures_daily 为准。
    """
    if isinstance(symbols, str):
        symbols = [symbols]
    if not isinstance(symbols, (list, tuple, set)) or not symbols:
        raise ValueError("symbols 需为非空的代码或代码列表（例 'RB0' / ['RB0', 'IF2609']）")
    codes = []
    for raw in symbols:
        code = str(raw).strip()
        code = code[3:] if code.lower().startswith('nf_') else code
        if not re.fullmatch('[A-Za-z]{1,2}\\d{1,4}', code):
            raise ValueError(f'期货代码格式不对: {raw}（例 RB0 / CU2610 / IF2609）')
        codes.append(code.upper())
    data, url = _sina_hq(['nf_' + c for c in codes])
    rows = []
    for code in codes:
        fields = data.get('nf_' + code)
        if not fields:
            raise ValueError(f'新浪没有期货 {code} 的行情（代码不存在或已摘牌）')
        product = _fut_product(code)
        if product in _CFFEX_SINA_PRODUCTS:
            if len(fields) < 50:
                raise RuntimeError(f'新浪中金所期货 {code} 字段数 {len(fields)}，格式可能已变')
            rows.append({'symbol': code, 'name': fields[49], 'datetime': f'{fields[36]} {fields[37]}', 'open': _fut_price(fields[0]), 'high': _fut_price(fields[1]), 'low': _fut_price(fields[2]), 'last': _fut_price(fields[3]), 'bid': _fut_price(fields[16]), 'ask': _fut_price(fields[26]), 'bid_vol': _v39_num(fields[17]), 'ask_vol': _v39_num(fields[27]), 'volume': _v39_num(fields[4]), 'open_interest': _v39_num(fields[6]), 'pre_settle': _fut_price(fields[14]), 'pre_close': _fut_price(fields[13]), 'upper_limit': _fut_price(fields[9]), 'lower_limit': _fut_price(fields[10]), 'avg_price': _fut_price(fields[48])})
        else:
            if len(fields) < 28:
                raise RuntimeError(f'新浪商品期货 {code} 字段数 {len(fields)}，格式可能已变')
            clock = fields[1].zfill(6)
            rows.append({'symbol': code, 'name': fields[0], 'datetime': f'{fields[17]} {clock[:2]}:{clock[2:4]}:{clock[4:]}', 'open': _fut_price(fields[2]), 'high': _fut_price(fields[3]), 'low': _fut_price(fields[4]), 'last': _fut_price(fields[8]), 'bid': _fut_price(fields[6]), 'ask': _fut_price(fields[7]), 'bid_vol': _v39_num(fields[11]), 'ask_vol': _v39_num(fields[12]), 'volume': _v39_num(fields[14]), 'open_interest': _v39_num(fields[13]), 'pre_settle': _fut_price(fields[10]), 'pre_close': None, 'upper_limit': None, 'lower_limit': None, 'avg_price': _fut_price(fields[27])})
    return _v39_frame(rows, 'sina', url)

@_v39_contract
def futures_kline(symbol, start=None, end=None):
    """国内期货日 K 线（新浪）— 单个合约或主力连续的逐日序列，覆盖全部六家交易所（含大商所）。

    symbol: 'RB0' / 'M0'（主力连续）或 'RB2601' / 'M2601' / 'IF2612'；郑商所也写 4 位年月（'MA2601'），带不带 'nf_' 前缀都行。
    start/end: 'YYYY-MM-DD'，可只给一端。主力连续换月当天会跳空，未做复权。
    实测（2026-09-22）价格与交易所官方 futures_daily 逐日一致，成交量 / 持仓偶有 ≤0.1% 的出入，精确值以 futures_daily 为准。
    结算价新浪给得不全（给 0 的统一成 None）：中金所品种基本没有；主力连续早年缺得多（CU0 5285 根缺 1364 根，
    最晚缺到 2024-09-25），需要结算价用 futures_daily。具体合约只能取到约 2022 年起到期的，更早的新浪返回空；
    中金所主力连续（IF0 / IC0 / IH0 / T0 / TF0）只从 2017-01-17 起，更早的用 futures_daily。
    新浪每次都返回该代码的全部历史（RB0 约 0.5 MB），start / end 是取回后本地筛选。
    代码不存在 / 太老、区间内没有 K 线抛 ValueError；返回格式改变抛 RuntimeError。
    """
    code = str(symbol).strip()
    code = code[3:] if code.lower().startswith('nf_') else code
    if not re.fullmatch('[A-Za-z]{1,2}\\d{1,4}', code):
        raise ValueError(f'期货代码格式不对: {symbol}（例 RB0 / RB2601 / MA2601）')
    code = code.upper()
    lo = _v39_date(start) if start else None
    hi = _v39_date(end) if end else None
    if lo and hi and (lo > hi):
        raise ValueError(f'start {lo} 晚于 end {hi}')
    response = _v39_http(SINA_FUT_KLINE_URL.format(code=code), params={'symbol': code}, timeout=(5, 20), headers={'Referer': 'https://finance.sina.com.cn/'}, session=V39_RETRY_SESSION)
    text = response.content.decode('gbk', 'replace')
    match = re.search(f'var _{re.escape(code)}=\\((.*)\\);?\\s*$', text, re.S)
    if not match:
        raise RuntimeError(f'新浪期货日 K {code} 的返回不是预期的 JSONP（{response.url}），格式可能已变')
    body = match.group(1).strip()
    if body == 'null':
        raise ValueError(f'新浪没有期货 {code} 的日 K：代码不存在，或是约 2022 年以前到期的老合约（郑商所也要写 4 位年月，如 MA2601）')
    try:
        items = json.loads(body)
    except ValueError as exc:
        raise RuntimeError(f'新浪期货日 K {code} 的返回不是 JSON，格式可能已变') from exc
    rows, seen = ([], set())
    for r in _v39_rows(items, f'新浪期货日 K {code}'):
        day = _v39_src_date(r['d'])
        if day in seen:
            raise RuntimeError(f'新浪期货日 K {code} 同一天 {day} 出现两次，结果不可信')
        seen.add(day)
        if lo and day < lo or (hi and day > hi):
            continue
        rows.append({'date': day, 'symbol': code, 'open': _fut_price(r['o']), 'high': _fut_price(r['h']), 'low': _fut_price(r['l']), 'close': _fut_price(r['c']), 'settle': _fut_price(r['s']), 'volume': _v39_num(r['v']), 'open_interest': _v39_num(r['p'])})
    if not rows:
        raise ValueError(f'新浪期货 {code} 在所给区间内没有日 K（合约当时未上市或已到期）')
    rows.sort(key=lambda row: row['date'])
    return _v39_frame(rows, 'sina', response.url, ['date', 'symbol', 'open', 'high', 'low', 'close', 'settle', 'volume', 'open_interest'])

@_v39_contract
def a50_futures():
    """富时中国 A50 期指（新浪 hf_CHA50CFD，连续合约报价）— 盘前/夜盘看 A 股外资情绪。"""
    data, url = _sina_hq(['hf_CHA50CFD'])
    fields = data.get('hf_CHA50CFD')
    if not fields or len(fields) < 14:
        raise RuntimeError('新浪 A50 期指行情为空或字段数不对')
    row = {'name': fields[13], 'datetime': f'{fields[12]} {fields[6]}', 'last': _fut_price(fields[0]), 'open': _fut_price(fields[8]), 'high': _fut_price(fields[4]), 'low': _fut_price(fields[5]), 'bid': _fut_price(fields[2]), 'ask': _fut_price(fields[3]), 'pre_settle': _fut_price(fields[7])}
    if row['last'] is None:
        raise RuntimeError('新浪 A50 期指最新价为空')
    return _v39_frame([row], 'sina', url)

@_v39_contract
def sge_spot(instrument='Au99.99'):
    """上海黄金交易所现货日线（官方）— 2016-12 至今。

    instrument 例: 'Au99.99' / 'Au(T+D)' / 'mAu(T+D)' / 'Ag(T+D)' / 'Ag99.99' / 'Pt99.95'。
    黄金单位 元/克，白银 元/千克。无成交日交易所填 0，这里剔除；代码不存在时上金所返回全 0，抛 ValueError。
    少数日子收盘价略超出高低区间是原始数据如此，日期列在 attrs['ohlc_anomaly_dates']。
    """
    response = _v39_http(SGE_DAILY_URL, method='POST', data={'instid': instrument}, headers={'Referer': 'https://www.sge.com.cn/'})
    payload = _v39_json(response)
    series = payload.get('time') if isinstance(payload, dict) else None
    if not isinstance(series, list):
        raise RuntimeError('上金所日线返回结构改变')
    rows = []
    for rec in series:
        if not isinstance(rec, list) or len(rec) != 5:
            raise RuntimeError(f'上金所日线字段数不对: {rec}')
        prices = [_v39_num(v) for v in rec[1:]]
        if None in prices:
            raise RuntimeError(f'上金所日线出现空值或非有限数值: {rec}')
        if not all(prices):
            continue
        open_, close, low, high = prices
        rows.append({'date': _v39_src_date(rec[0]), 'instrument': instrument, 'open': open_, 'high': high, 'low': low, 'close': close})
    if not rows:
        raise ValueError(f'上金所没有 {instrument} 的有效行情（代码不存在时返回全 0）')
    bad = [r['date'] for r in rows if not r['low'] <= min(r['open'], r['close']) <= max(r['open'], r['close']) <= r['high']]
    if len(bad) > 0.05 * len(rows):
        raise RuntimeError(f'上金所日线 {len(bad)}/{len(rows)} 天高低开收关系不成立，字段顺序可能已变')
    frame = _v39_frame(rows, 'sge', response.url)
    frame.attrs['ohlc_anomaly_dates'] = bad
    return frame

# ---- SKILL.md block 91 (in 309 行 → out 197 行) ----
import json

def _v39_limit(limit, upper=5000):
    limit = int(limit)
    if not 1 <= limit <= upper:
        raise ValueError(f'limit 范围 1–{upper}')
    return limit

def _em_event_filter(code=None, date_field=None, start=None, end=None, extra=''):
    """拼东财 datacenter filter：个股代码 + 公告日期区间 + 额外条件。start 晚于 end 在请求前抛 ValueError。"""
    if start and end and (_v39_date(start) > _v39_date(end)):
        raise ValueError('start 不能晚于 end')
    parts = [extra] if extra else []
    if code is not None:
        parts.append(f'(SECURITY_CODE="{norm_ticker(code, stock_only=True)}")')
    if start:
        parts.append(f"({date_field}>='{_v39_date(start)}')")
    if end:
        parts.append(f"({date_field}<='{_v39_date(end)}')")
    return ''.join(parts)

def _em_event_rows(report, filter_str, sort_columns, sort_types, limit, narrowed, extra=None, equal=None, dates=None):
    """narrowed=False（全市场、不带任何条件）时 0 行说明接口坏了，直接抛错；
    带了个股 / 日期条件时 0 行是「确实没有」，返回空表。

    排序字段必须能唯一确定一行：东财按页切片，排序有并列时翻页会重复一行、同时漏掉另一行
    （实测质押表只按质押比例排序时 2212 行里重复 1 行、漏 1 行）。出现完全相同的行就直接抛错。

    服务端筛选只是请求：equal={字段: 值}、dates={日期字段: (起, 止)} 逐行核对返回的行，
    接口忽略筛选或回了别的缓存页时抛 RuntimeError，不把别的标的 / 报告期 / 日期当结果返回。"""
    rows = _em_datacenter_strict(report, filter_str, sort_columns, sort_types, page_size=min(limit, 500), max_rows=limit, extra=extra)
    if not rows and (not narrowed):
        raise RuntimeError(f'东财 {report} 全市场返回 0 行，接口可能改了')
    if len({json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows}) != len(rows):
        raise RuntimeError(f'东财 {report} 翻页返回了重复行（排序不唯一），结果不完整')
    for r in rows:
        for field, value in (equal or {}).items():
            if r.get(field) != value:
                raise RuntimeError(f'东财 {report} 请求 {field}={value}，却返回了 {r.get(field)!r}，结果不可信')
        for field, (lo, hi) in (dates or {}).items():
            day = _v39_src_date(str(r.get(field) or '')[:10])
            if lo and day < lo or (hi and day > hi):
                raise RuntimeError(f"东财 {report} 请求 {field} 在 {lo or ''}~{hi or ''}，却返回了 {day}，结果不可信")
    return rows
_FORECAST_COLUMNS = ['code', 'name', 'notice_date', 'report_date', 'indicator', 'forecast_type', 'amount_lower', 'amount_upper', 'change_pct_lower', 'change_pct_upper', 'prior_year_amount', 'content', 'reason']

@_v39_contract
def earnings_forecast(code=None, report_date=None, limit=500):
    """业绩预告（东财数据中心，沪深京全市场）。

    code 不给 = 全市场最新 limit 条（按公告日倒序）；report_date 为报告期，如 '2026-09-30'。
    一次预告会拆成多行：indicator 是预告指标（归母净利润 / 扣非净利润 / 营业收入…）。
    金额单位 元，change_pct 为同比变动 %。
    """
    limit = _v39_limit(limit)
    period = _v39_date(report_date) if report_date else None
    extra = f"(REPORT_DATE='{period}')" if period else ''
    filter_str = _em_event_filter(code, extra=extra)
    rows = _em_event_rows('RPT_PUBLIC_OP_NEWPREDICT', filter_str, 'NOTICE_DATE,SECURITY_CODE,REPORT_DATE,PREDICT_FINANCE_CODE', '-1,1,-1,1', limit, narrowed=bool(code or report_date), equal={} if code is None else {'SECURITY_CODE': norm_ticker(code, stock_only=True)}, dates={'REPORT_DATE': (period, period)} if period else None)
    out = [{'code': r['SECURITY_CODE'], 'name': r.get('SECURITY_NAME_ABBR'), 'notice_date': _em_day(r.get('NOTICE_DATE')), 'report_date': _em_day(r.get('REPORT_DATE')), 'indicator': r.get('PREDICT_FINANCE'), 'forecast_type': r.get('PREDICT_TYPE'), 'amount_lower': _v39_num(r.get('PREDICT_AMT_LOWER')), 'amount_upper': _v39_num(r.get('PREDICT_AMT_UPPER')), 'change_pct_lower': _v39_num(r.get('ADD_AMP_LOWER')), 'change_pct_upper': _v39_num(r.get('ADD_AMP_UPPER')), 'prior_year_amount': _v39_num(r.get('PREYEAR_SAME_PERIOD')), 'content': r.get('PREDICT_CONTENT'), 'reason': r.get('CHANGE_REASON_EXPLAIN')} for r in rows]
    return _v39_frame(out, 'eastmoney', DATACENTER_URL + '?reportName=RPT_PUBLIC_OP_NEWPREDICT', _FORECAST_COLUMNS)
_SURVEY_COLUMNS = ['code', 'name', 'notice_date', 'survey_date', 'survey_end', 'org_count', 'survey_way', 'place', 'receptionist']

@_v39_contract
def institution_survey(code=None, start=None, end=None, detail=False, limit=500):
    """机构调研（东财数据中心，汇总自上市公司投资者关系活动记录表）。

    detail=False：一次调研一行，org_count 为参与机构家数；
    detail=True：一家机构一行，多出 org_name / org_type / investigators（很多记录表不写机构类型和人名，为 None）。
    start / end 按公告日（notice_date）筛选；survey_date 是实际接待日，通常早于公告日几天。
    """
    limit = _v39_limit(limit)
    extra = '(IS_SOURCE="1")' + ('' if detail else '(NUMBERNEW="1")')
    filter_str = _em_event_filter(code, 'NOTICE_DATE', start, end, extra)
    sort = ('NOTICE_DATE,SECURITY_CODE,RECEIVE_START_DATE,NUMBERNEW', '-1,1,-1,1') if detail else ('NOTICE_DATE,SECURITY_CODE,RECEIVE_START_DATE', '-1,1,-1')
    equal = {'IS_SOURCE': '1'} if detail else {'IS_SOURCE': '1', 'NUMBERNEW': '1'}
    if code is not None:
        equal['SECURITY_CODE'] = norm_ticker(code, stock_only=True)
    rows = _em_event_rows('RPT_ORG_SURVEYNEW', filter_str, sort[0], sort[1], limit, narrowed=bool(code or start or end), equal=equal, dates={'NOTICE_DATE': (start and _v39_date(start), end and _v39_date(end))} if start or end else None)
    out = []
    for r in rows:
        row = {'code': r['SECURITY_CODE'], 'name': r.get('SECURITY_NAME_ABBR'), 'notice_date': _em_day(r.get('NOTICE_DATE')), 'survey_date': _em_day(r.get('RECEIVE_START_DATE')), 'survey_end': _em_day(r.get('RECEIVE_END_DATE')), 'org_count': _v39_num(r.get('SUM')), 'survey_way': r.get('RECEIVE_WAY_EXPLAIN'), 'place': r.get('RECEIVE_PLACE'), 'receptionist': r.get('RECEPTIONIST')}
        if detail:
            row.update({'org_name': r.get('RECEIVE_OBJECT'), 'org_type': r.get('ORG_TYPE'), 'investigators': r.get('INVESTIGATORS')})
        out.append(row)
    columns = _SURVEY_COLUMNS + (['org_name', 'org_type', 'investigators'] if detail else [])
    return _v39_frame(out, 'eastmoney', DATACENTER_URL + '?reportName=RPT_ORG_SURVEYNEW', columns)
_HOLDER_COLUMNS = ['code', 'name', 'holder', 'direction', 'change_shares_10k', 'change_pct_total', 'change_pct_float', 'after_shares_10k', 'after_pct_total', 'after_float_shares_10k', 'after_pct_float', 'avg_price', 'channel', 'start_date', 'end_date', 'notice_date']

@_v39_contract
def holder_trades(code=None, direction=None, start=None, end=None, limit=500):
    """股东增减持（东财数据中心，重要股东二级市场 / 大宗交易等变动公告）。

    direction: None / '增持' / '减持'。start / end 按公告日筛选。
    股数单位 万股；change_shares_10k 带符号（减持为负）；*_pct_total 占总股本 %，*_pct_float 占流通股 %。
    avg_price 为公告披露的成交均价，很多公告不披露，为 None。channel 为变动方式（二级市场 / 大宗交易 / 协议转让…）。
    """
    limit = _v39_limit(limit)
    if direction not in (None, '增持', '减持'):
        raise ValueError("direction 只能是 None / '增持' / '减持'")
    extra = f'(DIRECTION="{direction}")' if direction else ''
    filter_str = _em_event_filter(code, 'NOTICE_DATE', start, end, extra)
    equal = {'DIRECTION': direction} if direction else {}
    if code is not None:
        equal['SECURITY_CODE'] = norm_ticker(code, stock_only=True)
    rows = _em_event_rows('RPT_SHARE_HOLDER_INCREASE', filter_str, 'NOTICE_DATE,SECURITY_CODE,HOLDER_NAME,START_DATE,END_DATE', '-1,1,1,1,1', limit, narrowed=bool(code or start or end), equal=equal, dates={'NOTICE_DATE': (start and _v39_date(start), end and _v39_date(end))} if start or end else None)
    out = []
    for r in rows:
        signed = _v39_num(r.get('CHANGE_NUM_SYMBOL'))
        if signed is not None and r.get('DIRECTION') in ('增持', '减持') and ((signed < 0) != (r['DIRECTION'] == '减持')):
            raise RuntimeError(f"东财增减持方向与变动股数符号不一致: {r['SECURITY_CODE']} {r['HOLDER_NAME']}")
        out.append({'code': r['SECURITY_CODE'], 'name': r.get('SECURITY_NAME_ABBR'), 'holder': r.get('HOLDER_NAME'), 'direction': r.get('DIRECTION'), 'change_shares_10k': signed, 'change_pct_total': _v39_num(r.get('AFTER_CHANGE_RATE')), 'change_pct_float': _v39_num(r.get('CHANGE_FREE_RATIO')), 'after_shares_10k': _v39_num(r.get('AFTER_HOLDER_NUM')), 'after_pct_total': _v39_num(r.get('HOLD_RATIO')), 'after_float_shares_10k': _v39_num(r.get('FREE_SHARES')), 'after_pct_float': _v39_num(r.get('FREE_SHARES_RATIO')), 'avg_price': _v39_num(r.get('TRADE_AVERAGE_PRICE')), 'channel': r.get('MARKET'), 'start_date': _em_day(r.get('START_DATE')), 'end_date': _em_day(r.get('END_DATE')), 'notice_date': _em_day(r.get('NOTICE_DATE'))})
    return _v39_frame(out, 'eastmoney', DATACENTER_URL + '?reportName=RPT_SHARE_HOLDER_INCREASE', _HOLDER_COLUMNS)
_BUYBACK_PROGRESS = {'001': '董事会预案', '002': '股东大会通过', '003': '股东大会否决', '004': '实施中', '005': '停止实施', '006': '完成实施'}
_BUYBACK_COLUMNS = ['code', 'name', 'progress', 'progress_code', 'plan_start', 'plan_end', 'price_cap', 'shares_lower', 'shares_upper', 'amount_lower', 'amount_upper', 'pct_total_lower', 'pct_total_upper', 'done_shares', 'done_amount', 'done_price_low', 'done_price_high', 'latest_notice', 'objective']

@_v39_contract
def share_buyback(code=None, progress=None, limit=500):
    """股票回购（东财数据中心）— 回购方案与实施进度，一个方案一行、按最新公告日倒序。

    progress: None 或 '董事会预案' / '股东大会通过' / '股东大会否决' / '实施中' / '停止实施' / '完成实施'。
    股数单位 股，金额单位 元，pct_total_* 为占公告前一日总股本 %。done_* 为已回购部分（未开始实施为 None）。
    东财另有 007 / 008 两个进度码（2026-09-20 实测 5516 条里共 13 条），它自己的页面也不显示名称，
    这里 progress 为 None、progress_code 保留原码。
    """
    limit = _v39_limit(limit)
    codes = {v: k for k, v in _BUYBACK_PROGRESS.items()}
    if progress is not None and progress not in codes:
        raise ValueError('progress 只能是 ' + ' / '.join(codes))
    equal = {}
    if code is not None:
        equal['DIM_SCODE'] = norm_ticker(code, stock_only=True)
    if progress:
        equal['REPURPROGRESS'] = codes[progress]
    filter_str = ''.join((f'({field}="{value}")' for field, value in equal.items()))
    rows = _em_event_rows('RPTA_WEB_GETHGLIST_NEW', filter_str, 'UPD,DIM_SCODE,REPURCODE', '-1,1,1', limit, narrowed=bool(equal), equal=equal)
    out = []
    for r in rows:
        out.append({'code': r['DIM_SCODE'], 'name': r.get('SECURITYSHORTNAME'), 'progress': _BUYBACK_PROGRESS.get(r.get('REPURPROGRESS')), 'progress_code': r.get('REPURPROGRESS'), 'plan_start': _em_day(r.get('REPURSTARTDATE')), 'plan_end': _em_day(r.get('REPURENDDATE')), 'price_cap': _v39_num(r.get('REPURPRICECAP')), 'shares_lower': _v39_num(r.get('REPURNUMLOWER')), 'shares_upper': _v39_num(r.get('REPURNUMCAP')), 'amount_lower': _v39_num(r.get('REPURAMOUNTLOWER')), 'amount_upper': _v39_num(r.get('REPURAMOUNTLIMIT')), 'pct_total_lower': _v39_num(r.get('ZSZXX')), 'pct_total_upper': _v39_num(r.get('ZSZSX')), 'done_shares': _v39_num(r.get('REPURNUM')), 'done_amount': _v39_num(r.get('REPURAMOUNT')), 'done_price_low': _v39_num(r.get('REPURPRICELOWER1')), 'done_price_high': _v39_num(r.get('REPURPRICECAP1')), 'latest_notice': _em_day(r.get('UPDATEDATE')), 'objective': r.get('REPUROBJECTIVE')})
    return _v39_frame(out, 'eastmoney', DATACENTER_URL + '?reportName=RPTA_WEB_GETHGLIST_NEW', _BUYBACK_COLUMNS)
_PLEDGE_COLUMNS = ['date', 'code', 'name', 'industry', 'pledge_ratio_pct', 'pledged_shares_10k', 'pledged_mktcap_10k', 'pledge_count', 'unrestricted_pledged_10k', 'restricted_pledged_10k']

@_v39_contract
def equity_pledge(code=None, date=None, limit=5000):
    """股权质押比例（中国结算每周统计，经东财数据中心）。

    code 给了：该股历次统计（按日期倒序）；date 给了：该统计日全市场；都不给：最近一个统计日全市场；
    两个都给抛 ValueError（不会静默丢掉其中一个）。
    中国结算按周发布（通常为周五），date 不是统计日会得到 ValueError。
    pledge_ratio_pct 为质押股数占总股本 %；股数单位 万股，市值单位 万元。
    只覆盖沪深（2026-09-20 实测全市场 2212 条没有北交所），北交所代码直接抛 ValueError，不返回空表。
    """
    limit = _v39_limit(limit)
    if code is not None and date is not None:
        raise ValueError('code 与 date 只能给一个：code 取该股历次统计，date 取该统计日全市场')
    if code is not None and get_prefix(code) == 'bj':
        raise ValueError(f'{code} 是北交所证券；中国结算质押统计只覆盖沪深，没有北交所数据')
    report = 'RPT_CSDC_LIST'
    url = DATACENTER_URL + '?reportName=' + report
    if code is not None:
        rows = _em_event_rows(report, _em_event_filter(code), 'TRADE_DATE', '-1', limit, narrowed=True, equal={'SECURITY_CODE': norm_ticker(code, stock_only=True)})
    else:
        if date is None:
            latest = _em_event_rows(report, '', 'TRADE_DATE', '-1', 1, narrowed=False)
            date = latest[0]['TRADE_DATE']
        day = _v39_date(str(date)[:10])
        rows = _em_event_rows(report, f"(TRADE_DATE='{day}')", 'PLEDGE_RATIO,SECURITY_CODE', '-1,1', limit, narrowed=True, dates={'TRADE_DATE': (day, day)})
        if not rows:
            raise ValueError(f'{day} 不是中国结算质押统计日（按周发布，通常为周五）')
    out = []
    for r in rows:
        total = _v39_num(r.get('REPURCHASE_BALANCE'))
        free, locked = (_v39_num(r.get('REPURCHASE_UNLIMITED_BALANCE')), _v39_num(r.get('REPURCHASE_LIMITED_BALANCE')))
        if None not in (total, free, locked) and abs(free + locked - total) > max(1.0, total * 0.001):
            raise RuntimeError(f"东财质押数据 无限售 + 限售 ≠ 合计: {r['SECURITY_CODE']} {r['TRADE_DATE']}")
        out.append({'date': _em_day(r.get('TRADE_DATE')), 'code': r['SECURITY_CODE'], 'name': r.get('SECURITY_NAME_ABBR'), 'industry': r.get('INDUSTRY'), 'pledge_ratio_pct': _v39_num(r.get('PLEDGE_RATIO')), 'pledged_shares_10k': total, 'pledged_mktcap_10k': _v39_num(r.get('PLEDGE_MARKET_CAP')), 'pledge_count': _v39_num(r.get('PLEDGE_DEAL_NUM')), 'unrestricted_pledged_10k': free, 'restricted_pledged_10k': locked})
    frame = _v39_frame(out, 'eastmoney', url, _PLEDGE_COLUMNS)
    if frame.duplicated(['date', 'code']).any():
        raise RuntimeError('东财质押数据 日期+代码 重复')
    return frame
_IPO_COLUMNS = ['code', 'name', 'apply_code', 'exchange', 'board', 'apply_date', 'ballot_date', 'pay_date', 'listing_date', 'issue_price', 'issue_pe', 'industry_pe', 'issue_shares_10k', 'online_shares', 'apply_upper_shares', 'top_apply_mktcap_10k', 'win_rate_pct', 'first_close', 'first_close_chg_pct']

@_v39_contract
def ipo_calendar(limit=100):
    """新股申购日历（东财数据中心，沪深京）— 按申购日倒序，包含尚未申购的排期。

    issue_price 在定价前为 None。issue_shares_10k 单位万股；online_shares / apply_upper_shares 单位股；
    top_apply_mktcap_10k 为顶格申购需配市值（万元）；win_rate_pct 为网上中签率 %；
    first_close_chg_pct 为上市首日收盘涨幅 %（未上市为 None）。
    """
    limit = _v39_limit(limit)
    rows = _em_event_rows('RPTA_APP_IPOAPPLY', '', 'APPLY_DATE,SECURITY_CODE', '-1,-1', limit, narrowed=False)
    out = [{'code': r['SECURITY_CODE'], 'name': r.get('SECURITY_NAME'), 'apply_code': r.get('APPLY_CODE'), 'exchange': r.get('TRADE_MARKET'), 'board': r.get('MARKET') or r.get('MARKET_TYPE_NEW'), 'apply_date': _em_day(r.get('APPLY_DATE')), 'ballot_date': _em_day(r.get('BALLOT_NUM_DATE')), 'pay_date': _em_day(r.get('BALLOT_PAY_DATE')), 'listing_date': _em_day(r.get('LISTING_DATE')), 'issue_price': _v39_num(r.get('ISSUE_PRICE')) or None, 'issue_pe': _v39_num(r.get('AFTER_ISSUE_PE')), 'industry_pe': _v39_num(r.get('INDUSTRY_PE')), 'issue_shares_10k': _v39_num(r.get('ISSUE_NUM')), 'online_shares': _v39_num(r.get('ONLINE_ISSUE_NUM')), 'apply_upper_shares': _v39_num(r.get('ONLINE_APPLY_UPPER')), 'top_apply_mktcap_10k': _v39_num(r.get('TOP_APPLY_MARKETCAP')), 'win_rate_pct': _v39_num(r.get('ONLINE_ISSUE_LWR')), 'first_close': _v39_num(r.get('CLOSE_PRICE')), 'first_close_chg_pct': _v39_num(r.get('LD_CLOSE_CHANGE'))} for r in rows]
    frame = _v39_frame(out, 'eastmoney', DATACENTER_URL + '?reportName=RPTA_APP_IPOAPPLY', _IPO_COLUMNS)
    if frame.duplicated(['code']).any():
        raise RuntimeError('东财新股日历代码重复')
    return frame

# ---- SKILL.md block 93 (in 62 行 → out 39 行) ----
from datetime import datetime, timedelta, timezone
_CB_QUOTES = 'f2~01~CONVERT_STOCK_CODE~CONVERT_STOCK_PRICE,f235~10~SECURITY_CODE~TRANSFER_PRICE,f236~10~SECURITY_CODE~TRANSFER_VALUE,f2~10~SECURITY_CODE~CURRENT_BOND_PRICE,f237~10~SECURITY_CODE~TRANSFER_PREMIUM_RATIO'
_CB_COLUMNS = ['code', 'name', 'status', 'stock_code', 'stock_name', 'rating', 'issue_size_100m', 'apply_date', 'apply_code', 'listing_date', 'delist_date', 'expire_date', 'convert_start', 'initial_convert_price', 'convert_price', 'bond_price', 'stock_price', 'convert_value', 'premium_pct']

@_v39_contract
def convertible_bonds(include_delisted=False):
    """可转债全表（东财数据中心）— 基本条款 + 最新转股价 / 债价 / 正股价 / 转股价值 / 溢价率。

    status: 'upcoming'（已发行未上市）/ 'listed'（交易中）/ 'delisted'（已摘牌，include_delisted=True 才返回）/
    'unknown'（交易市场不认识，或既没有上市日也没有申购日，不猜）。
    退市板块的转债（代码 404xxx、TRADE_MARKET=STAS00，如 404005 普利退债）东财不填上市日和摘牌日，按 delisted 处理。
    行情类字段由东财服务端按最新报价填入：盘中为实时价，停牌或未上市为 None。
    转股价值 = 100 / 转股价 × 正股价；premium_pct = 债价 / 转股价值 − 1（%）。issue_size_100m 单位亿元。
    """
    rows = _em_datacenter_strict('RPT_BOND_CB_LIST', '', 'PUBLIC_START_DATE,SECURITY_CODE', '-1,1', page_size=500, max_rows=20000, extra={'quoteColumns': _CB_QUOTES, 'quoteType': '0'})
    if not rows:
        raise RuntimeError('东财可转债列表为空，接口可能改了')
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    out = []
    for r in rows:
        listing, delist = (_em_day(r.get('LISTING_DATE')), _em_day(r.get('DELIST_DATE')))
        market = r.get('TRADE_MARKET')
        if delist and delist <= today or market == 'STAS00':
            status = 'delisted'
        elif market not in ('CNSESH', 'CNSESZ'):
            status = 'unknown'
        elif listing and listing <= today:
            status = 'listed'
        elif listing or r.get('PUBLIC_START_DATE'):
            status = 'upcoming'
        else:
            status = 'unknown'
        if status == 'delisted' and (not include_delisted):
            continue
        out.append({'code': r['SECURITY_CODE'], 'name': r.get('SECURITY_NAME_ABBR'), 'status': status, 'stock_code': r.get('CONVERT_STOCK_CODE'), 'stock_name': r.get('SECURITY_SHORT_NAME'), 'rating': r.get('RATING'), 'issue_size_100m': _v39_num(r.get('ACTUAL_ISSUE_SCALE')), 'apply_date': _em_day(r.get('PUBLIC_START_DATE')), 'apply_code': r.get('CORRECODE'), 'listing_date': listing, 'delist_date': delist, 'expire_date': _em_day(r.get('EXPIRE_DATE')), 'convert_start': _em_day(r.get('TRANSFER_START_DATE')), 'initial_convert_price': _v39_num(r.get('INITIAL_TRANSFER_PRICE')), 'convert_price': _v39_num(r.get('TRANSFER_PRICE')), 'bond_price': _v39_num(r.get('CURRENT_BOND_PRICE')), 'stock_price': _v39_num(r.get('CONVERT_STOCK_PRICE')), 'convert_value': _v39_num(r.get('TRANSFER_VALUE')), 'premium_pct': _v39_num(r.get('TRANSFER_PREMIUM_RATIO'))})
    frame = _v39_frame(out, 'eastmoney', DATACENTER_URL + '?reportName=RPT_BOND_CB_LIST', _CB_COLUMNS)
    if frame.duplicated(['code']).any():
        raise RuntimeError('东财可转债列表代码重复')
    return frame

# ---- SKILL.md block 95 (in 6 行 → out 5 行) ----
def forward_pe(price: float, eps_forecast: float) -> float:
    """前向PE = 当前股价 / 未来年度一致预期EPS"""
    if eps_forecast <= 0:
        return float('inf')
    return price / eps_forecast

# ---- SKILL.md block 96 (in 14 行 → out 13 行) ----
import math

def pe_digestion(current_pe: float, cagr: float, target_pe: float=30) -> float:
    """
    当前PE消化到目标PE需要多少年。
    target_pe 固定30x（A股成长股合理估值锚点）。
    cagr: 用 下一年EPS / 当年EPS - 1
    """
    if current_pe <= target_pe:
        return 0.0
    if cagr <= 0:
        return float('inf')
    return math.log(current_pe / target_pe) / math.log(1 + cagr)

# ---- SKILL.md block 97 (in 11 行 → out 10 行) ----
def calc_peg(pe: float, cagr: float) -> float:
    """
    PEG = 前向PE / (CAGR * 100)
    PEG < 1   → 便宜
    PEG 1-1.5 → 合理
    PEG > 1.5 → 贵
    """
    if cagr <= 0:
        return float('inf')
    return pe / (cagr * 100)

# ---- SKILL.md block 98 (in 72 行 → out 45 行) ----
import requests
import urllib.request
import math
import pandas as pd

def full_valuation(code: str) -> dict:
    """单票完整估值分析"""
    prefix = 'bj' if code.startswith(('92', '8')) else 'sh' if code.startswith(('6', '9')) else 'sz'
    url = f'https://qt.gtimg.cn/q={prefix}{code}'
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'Mozilla/5.0')
    resp = urllib.request.urlopen(req, timeout=10)
    data = resp.read().decode('gbk')
    vals = data.split('"')[1].split('~')
    price = float(vals[3])
    mcap = float(vals[45])
    pe_ttm = float(vals[39]) if vals[39] else 0
    pb = float(vals[46]) if vals[46] else 0
    df = ths_eps_forecast(code)
    eps_cur = eps_next = None
    analyst_count = 0
    if not df.empty and len(df.columns) >= 3:

        def _pick(row, name):
            for c in df.columns:
                if name in str(c):
                    return row.get(c)
            return None
        try:
            r0 = df.iloc[0]
            v = _pick(r0, '均值')
            eps_cur = float(v) if pd.notna(v) else None
            cnt = _pick(r0, '预测机构数')
            analyst_count = int(cnt) if pd.notna(cnt) else 0
            if len(df) >= 2:
                vn = _pick(df.iloc[1], '均值')
                eps_next = float(vn) if pd.notna(vn) else None
        except (ValueError, TypeError) as e:
            print(f'[WARN] full_valuation EPS 解析失败({e})，估值可能不完整')
    positive_eps = eps_cur is not None and eps_cur > 0
    pe_fwd = price / eps_cur if positive_eps else float('inf')
    cagr = eps_next / eps_cur - 1 if positive_eps and eps_next else 0
    peg = pe_fwd / (cagr * 100) if cagr > 0 else float('inf')
    digest = pe_digestion(pe_fwd, cagr) if positive_eps else float('inf')
    return {'name': vals[1], 'price': price, 'mcap_yi': mcap, 'pe_ttm': pe_ttm, 'pb': pb, 'eps_cur': eps_cur, 'eps_next': eps_next, 'pe_fwd': round(pe_fwd, 1) if positive_eps else None, 'cagr_pct': round(cagr * 100, 0) if cagr else None, 'peg': round(peg, 2) if peg != float('inf') else None, 'digest_years': round(digest, 1) if math.isfinite(digest) else None, 'analyst_count': analyst_count}

# ---- SKILL.md block 99 (in 9 行 → out 1 行) ----
stocks = ['688017', '300308', '300476', '002463']

# ---- SKILL.md block 100 (in 26 行 → out 3 行) ----
queries = ['人形机器人产业链深度 2026', '人形机器人减速器 丝杠', '特斯拉Optimus 国产供应链']
seen_uids = set()
all_articles = []

# ---- SKILL.md block 101 (in 48 行 → out 1 行) ----
code = '688017'

# ---- SKILL.md block 102 (in 178 行 → out 156 行) ----
import json
from datetime import datetime, timedelta, timezone
from html import unescape
FUND_REFERER = 'https://fundf10.eastmoney.com/'
FUND_RANK_TYPES = {'all': 'all', 'stock': 'gp', 'mixed': 'hh', 'bond': 'zq', 'index': 'zs', 'qdii': 'qdii', 'fof': 'fof'}

def _fund_get(url, params=None, referer=FUND_REFERER):
    """天天基金（东财旗下）请求：同样走 em_get 限流。"""
    try:
        response = em_get(url, params=params, headers={'Referer': referer}, timeout=40)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise RuntimeError(f'天天基金请求失败: {type(exc).__name__}: {exc}') from exc
    return response

def _fund_code(code):
    text = str(code).strip()
    if not re.fullmatch('[0-9]{6}', text):
        raise ValueError(f'基金代码要 6 位数字，收到 {code!r}')
    return text

@_v39_contract
def fund_list():
    """全部公募基金的代码、简称、类型（含已清盘以外的各份额，约 3 万条；文件约 3.5 MB）。"""
    url = 'https://fund.eastmoney.com/js/fundcode_search.js'
    text = _fund_get(url).content.decode('utf-8-sig', 'replace')
    match = re.search('=\\s*(\\[.*\\])\\s*;?\\s*$', text, re.S)
    try:
        data = json.loads(match.group(1)) if match else None
    except ValueError:
        data = None
    if not data or not all((isinstance(r, list) and len(r) == 5 and re.fullmatch('[0-9]{6}', str(r[0])) for r in data)):
        raise RuntimeError('天天基金代码表格式改变')
    if len({r[0] for r in data}) != len(data):
        raise RuntimeError('天天基金代码表里有重复的代码')
    return _v39_frame([{'code': r[0], 'name': r[2], 'type': r[3]} for r in data], 'eastmoney', url)

@_v39_contract
def fund_nav(code, start=None, end=None, limit=200):
    """公募基金历史净值（场外、ETF、LOF、货币基金都行），新的在前。

    start / end 不给时取最近 limit 条；给了就取整个区间（来源每页固定 20 条，一页一秒，跨十年约两分钟）。
    普通基金：nav 单位净值、acc_nav 累计净值、change_pct 日增长率。
    货币基金（money_fund=True）：nav 列是每万份收益（元）、acc_nav 列是七日年化（%），不是净值，别拿去算收益率。
    dividend 是当天的分红送配说明，没有为 None。
    """
    code = _fund_code(code)
    limit = int(limit)
    if limit < 1:
        raise ValueError('limit 必须 ≥ 1')
    begin, stop = (_v39_date(start) if start else '', _v39_date(end) if end else '')
    if begin and stop and (begin > stop):
        raise ValueError('start 不能晚于 end')
    url, rows, page, total = ('https://api.fund.eastmoney.com/f10/lsjz', [], 1, None)
    while total is None or len(rows) < total:
        payload = _v39_json(_fund_get(url, {'fundCode': code, 'pageIndex': page, 'pageSize': 20, 'startDate': begin, 'endDate': stop}))
        if not isinstance(payload, dict) or payload.get('ErrCode') != 0 or (not isinstance(payload.get('Data'), dict)):
            raise RuntimeError(f'天天基金净值返回错误: {str(payload)[:160]}')
        count = _v39_count(payload['TotalCount'], '净值总条数')
        if total is not None and count != total:
            raise RuntimeError('翻页时净值总条数变了，请重试')
        total, data = (count, payload['Data'])
        if total == 0:
            raise ValueError(f'没有 {code} 的净值（代码不存在 / 区间内没有净值）')
        batch = _v39_rows(data.get('LSJZList'), '净值')
        if not batch:
            raise RuntimeError(f'净值第 {page} 页是空的，应有 {total} 条、只拿到 {len(rows)} 条')
        if rows and (data.get('SYType') == '每万份收益') != money:
            raise RuntimeError('翻页时净值的收益类型变了，请重试')
        money = data.get('SYType') == '每万份收益'
        for rec in batch:
            day = _v39_src_date(rec['FSRQ'])
            if rows and day >= rows[-1]['date'] or (begin and day < begin) or (stop and day > stop):
                raise RuntimeError(f'净值日期 {day} 重复、乱序或不在请求区间里，结果不可信')
            rows.append({'code': code, 'date': day, 'nav': _v39_num(rec['DWJZ']), 'acc_nav': _v39_num(rec['LJJZ']), 'change_pct': _v39_num(rec['JZZZL']), 'purchase': rec['SGZT'], 'redeem': rec['SHZT'], 'dividend': rec.get('FHSP') or None, 'money_fund': money})
        if len(rows) > total:
            raise RuntimeError(f'净值应有 {total} 条，实际 {len(rows)} 条')
        if not begin and (not stop) and (len(rows) >= limit):
            rows = rows[:limit]
            break
        page += 1
    else:
        if len(rows) != total:
            raise RuntimeError(f'净值应有 {total} 条，实际 {len(rows)} 条')
    return _v39_frame(rows, 'eastmoney', url)

@_v39_contract
def fund_holdings(code, year):
    """公募基金某一年各季度末的前十大重仓股：占净值比例 %、持股数（万股）、市值（万元）。

    港股、美股也在里面（market 列是东财的市场号：1 沪、0 深北、116 港、105/106/107 美）。
    债券型、货币型基金没有股票持仓，返回空表。只有定期报告披露的前十大，不是完整持仓。
    """
    code, year = (_fund_code(code), int(year))
    url = 'https://fundf10.eastmoney.com/FundArchivesDatas.aspx'
    text = _fund_get(url, {'type': 'jjcc', 'code': code, 'topline': 10, 'year': year, 'month': ''}).content.decode('utf-8', 'replace')
    match = re.search('content:"(.*)",arryear:\\[([0-9,]*)\\],curyear:([0-9]+)', text, re.S)
    if not match:
        raise RuntimeError('天天基金持仓页格式改变')
    rows = []
    if match.group(1) and int(match.group(3)) != year:
        raise ValueError(f'{code} 没有 {year} 年的持仓（来源给的是 {match.group(3)} 年）')
    boxes = re.split('<div class=[\'\\"]boxitem', match.group(1))[1:]
    if match.group(1).strip() and (not boxes):
        raise RuntimeError(f'天天基金 {code} 的持仓页有内容却没有认出季度，格式可能已变')
    for box in boxes:
        stamp = re.search('截止至：<font[^>]*>([0-9-]+)<', box)
        head = [re.sub('<[^>]+>', '', h) for h in re.findall('<th[^>]*>(.*?)</th>', box, re.S)]
        if not stamp or head[:3] != ['序号', '股票代码', '股票名称'] or [h[:3] for h in head[-3:]] != ['占净值', '持股数', '持仓市']:
            raise RuntimeError(f'天天基金持仓表头改变: {head}')
        if not re.fullmatch(f'{year}-(03-31|06-30|09-30|12-31)', stamp.group(1)):
            raise RuntimeError(f'天天基金持仓的报告日 {stamp.group(1)} 不是 {year} 年的季末')
        lines = re.findall('<tr[^>]*>\\s*<td[^>]*>(.*?)</tr>', box, re.S)
        if not lines:
            raise RuntimeError(f'天天基金 {code} 有 {stamp.group(1)} 的持仓表头却没有读到行，格式可能已变')
        for rank, line in enumerate(lines, 1):
            cells = ['' if '<td' not in '<td>' + c else re.sub('<[^>]+>', '', c).strip() for c in re.split('</td>\\s*<td[^>]*>', line)]
            market = re.search('/unify/r/([0-9]+)\\.', line)
            if len(cells) != len(head) or _v39_count(cells[0], '序号') != rank:
                raise RuntimeError(f'天天基金持仓行的列数或序号不对: {cells}')
            rows.append({'fund': code, 'report_date': _v39_src_date(stamp.group(1)), 'rank': rank, 'code': cells[1], 'name': unescape(cells[2]), 'market': market.group(1) if market else None, 'pct_of_nav': _v39_num(cells[-3].rstrip('%')), 'shares_wan': _v39_num(cells[-2]), 'value_wan': _v39_num(cells[-1])})
    return _v39_frame(rows, 'eastmoney', url, None if rows else ['fund', 'report_date', 'rank', 'code', 'name', 'market', 'pct_of_nav', 'shares_wan', 'value_wan'])

@_v39_contract
def fund_rank(kind='all', sort='1y', limit=100):
    """开放式基金业绩排行。kind: all / stock / mixed / bond / index / qdii / fof；sort: 1d 1w 1m 3m 6m 1y 2y 3y ytd since。

    涨幅都是百分数，按历史净值算，不代表以后；不含货币基金和部分场内基金。
    """
    sorts = {'1d': 'rzdf', '1w': 'zzf', '1m': '1yzf', '3m': '3yzf', '6m': '6yzf', '1y': '1nzf', '2y': '2nzf', '3y': '3nzf', 'ytd': 'jnzf', 'since': 'lnzf'}
    if kind not in FUND_RANK_TYPES or sort not in sorts:
        raise ValueError(f"kind 只能是 {' / '.join(FUND_RANK_TYPES)}；sort 只能是 {' / '.join(sorts)}")
    if not 1 <= int(limit) <= 500:
        raise ValueError('limit 范围 1–500')
    today = datetime.now(timezone(timedelta(hours=8))).date()
    url = 'https://fund.eastmoney.com/data/rankhandler.aspx'
    text = _fund_get(url, {'op': 'ph', 'dt': 'kf', 'ft': FUND_RANK_TYPES[kind], 'rs': '', 'gs': 0, 'sc': sorts[sort], 'st': 'desc', 'sd': (today - timedelta(days=365)).isoformat(), 'ed': today.isoformat(), 'qdii': '', 'tabSubtype': ',,,,,', 'pi': 1, 'pn': int(limit), 'dx': 1}, 'https://fund.eastmoney.com/data/fundranking.html').content.decode('utf-8', 'replace')
    match = re.search('datas:(\\[.*?\\]),allRecords:([0-9]+)', text, re.S)
    if not match:
        raise RuntimeError(f'天天基金排行格式改变: {text[:160]}')
    names = ('nav', 'acc_nav', 'chg_1d', 'chg_1w', 'chg_1m', 'chg_3m', 'chg_6m', 'chg_1y', 'chg_2y', 'chg_3y', 'chg_ytd', 'chg_since')
    try:
        lines = json.loads(match.group(1))
    except ValueError as exc:
        raise RuntimeError('天天基金排行不是有效的 JSON，格式可能已变') from exc
    rows = []
    for line in lines:
        cells = line.split(',')
        if len(cells) < 17 or not re.fullmatch('[0-9]{6}', cells[0]):
            raise RuntimeError(f'天天基金排行行格式改变: {line[:120]}')
        rows.append({'code': cells[0], 'name': cells[1], 'date': _v39_src_date(cells[3]) if cells[3] else None, **{k: _v39_num(v) for k, v in zip(names, cells[4:16])}, 'established': cells[16] or None})
    if len(rows) != min(int(limit), _v39_count(match.group(2), '排行总数')):
        raise RuntimeError(f'天天基金排行应有 {min(int(limit), int(match.group(2)))} 条，实际 {len(rows)} 条')
    if len({r['code'] for r in rows}) != len(rows):
        raise RuntimeError('天天基金排行里有重复的代码')
    return _v39_frame(rows, 'eastmoney', url)

# ---- SKILL.md block 104 (in 134 行 → out 108 行) ----
import json
import time

def _official_total(value):
    if not re.fullmatch('[0-9]+', str(value)):
        raise RuntimeError('官方分页总数必须为非负整数')
    return int(value)

def _official_margin_code(value, exchange):
    code = _official_code(value)
    prefixes = ('5', '6', '900') if exchange == 'SH' else ('0', '1', '2', '3')
    if not code.startswith(prefixes):
        raise ValueError('两融证券代码与请求的交易所不符')
    return code

def margin_trading_backup(trade_date, exchange, code=None):
    """一次只取一个交易所。未发布抛错；完整源中筛不到 code 才返回空表。"""
    trade_date = _official_date(trade_date)
    exchange = str(exchange).upper()
    if exchange not in ('SH', 'SZ'):
        raise ValueError('exchange 必须为 SH 或 SZ；本函数不覆盖北交所两融')
    if code is not None:
        code = _official_margin_code(code, exchange)
    if exchange == 'SH':
        url = 'https://query.sse.com.cn/marketdata/tradedata/queryMargin.do'
        data, total, page_no = ([], None, 1)
        while total is None or len(data) < total:
            response = _official_get(url, {'isPagination': 'true', 'tabType': 'mxtype', 'detailsDate': trade_date.replace('-', ''), 'pageHelp.pageSize': 2000, 'pageHelp.pageNo': page_no, 'pageHelp.beginPage': page_no, 'pageHelp.cacheSize': 1, 'pageHelp.endPage': page_no}, 'https://www.sse.com.cn/')
            page = response.json().get('pageHelp') or {}
            batch, count = (page.get('data'), _official_total(page.get('total')))
            if not isinstance(batch, list) or not batch or (total is not None and count != total):
                raise RuntimeError('上交所该日数据未发布或分页不完整')
            data, total, page_no = (data + batch, count, page_no + 1)
        if len(data) != total:
            raise RuntimeError('上交所该日数据未发布或分页不完整')
        fields = {'rzye': 'margin_balance', 'rzmre': 'margin_buy', 'rqylje': 'short_balance', 'rqyl': 'short_volume', 'rqmcl': 'short_sell_volume'}
        rows = []
        for rec in data:
            if _official_date(rec.get('opDate')) != trade_date:
                raise RuntimeError('上交所两融数据日期不符')
            if not set(fields).issubset(rec):
                raise RuntimeError('上交所两融字段发生变化')
            rows.append({'date': trade_date, 'code': _official_margin_code(rec['stockCode'], exchange), 'name': rec.get('securityAbbr'), 'exchange': exchange, **{dest: _official_number(rec[src], required=src != 'rqylje') for src, dest in fields.items()}})
    else:
        url = 'https://www.szse.cn/api/report/ShowReport'
        response = _official_get(url, {'SHOWTYPE': 'xlsx', 'CATALOGID': '1837_xxpl', 'TABKEY': 'tab2', 'txtDate': trade_date}, 'https://www.szse.cn/')
        data = _official_excel(response)
        fields = {'融资余额(元)': 'margin_balance', '融资买入额(元)': 'margin_buy', '融券余额(元)': 'short_balance', '融券余量(股/份)': 'short_volume', '融券卖出量(股/份)': 'short_sell_volume'}
        _official_columns(data, ['证券代码', '证券简称', *fields])
        rows = [{'date': trade_date, 'code': _official_margin_code(str(rec['证券代码']).zfill(6), exchange), 'name': rec['证券简称'], 'exchange': exchange, **{dest: _official_number(rec[src], required=True) for src, dest in fields.items()}} for rec in data.to_dict('records')]
    frame = _official_frame(rows, ['date', 'code'], 'sse' if exchange == 'SH' else 'szse', response.url)
    return frame if code is None else frame.loc[frame.code == code].reset_index(drop=True)

def bse_quote_backup(trade_date, code=None):
    """北交所当前全板/单票快照；拒绝用当前数据回填其他交易日。"""
    trade_date = _official_date(trade_date)
    if code is not None:
        code = _official_code(code)
        if not code.startswith(('4', '8', '92')):
            raise ValueError('请输入北交所代码（4/8/92 开头）')
    page_url = 'https://www.bse.cn/nq/quotation.html'
    url = 'https://www.bse.cn/nqhqController/nqhq_en.do'
    raw_rows = []
    total = None
    with requests.Session() as session:
        session.headers.update({'User-Agent': 'Mozilla/5.0', 'Referer': page_url, 'Accept': 'application/json, text/javascript, */*; q=0.01'})
        session.get(page_url, timeout=(10, 40), allow_redirects=False).raise_for_status()
        for page_number in range(100):
            form = {'page': page_number, 'type_en': '["B"]', 'sortfield': 'hqzqdm', 'sorttype': 'asc', 'xxfcbj_en': '[2]', 'zqdm': code or ''}
            response = session.post(url, data=form, timeout=(10, 40), allow_redirects=False)
            if 300 <= response.status_code < 400:
                session.get(page_url, timeout=(10, 40), allow_redirects=False).raise_for_status()
                response = session.post(url, data=form, timeout=(10, 40), allow_redirects=False)
            response.raise_for_status()
            if response.status_code != 200:
                raise RuntimeError('北交所匿名会话尚未建立')
            payload = response.text.strip()
            match = re.fullmatch('[A-Za-z_$][\\w$]*\\((.*)\\);?', payload, re.S)
            data = json.loads(match.group(1) if match else payload)
            if not isinstance(data, list) or len(data) != 1 or (not isinstance(data[0].get('content'), list)):
                raise RuntimeError('北交所行情响应结构异常')
            current_total = _official_total(data[0].get('totalElements'))
            if total is not None and total != current_total:
                raise RuntimeError('分页期间北交所记录总数变化，请重试')
            total = current_total
            batch = data[0]['content']
            if total < 0 or not batch:
                raise RuntimeError('北交所未返回目标行情或分页提前结束')
            raw_rows.extend(batch)
            if len(raw_rows) >= total:
                break
            time.sleep(0.2)
        if len(raw_rows) != total:
            raise RuntimeError('北交所分页不完整，不能标记全板成功')
    fields = {'hqjrkp': 'open', 'hqzgcj': 'high', 'hqzdcj': 'low', 'hqzjcj': 'close', 'hqzrsp': 'previous_close', 'hqcjsl': 'volume', 'hqcjje': 'amount'}
    rows = []
    for rec in raw_rows:
        if _official_date(rec.get('hqjsrq')) != trade_date:
            raise RuntimeError('北交所快照不是请求的交易日；本接口不提供历史回填')
        ticker = _official_code(rec.get('hqzqdm'))
        if not ticker.startswith(('4', '8', '92')) or (code is not None and ticker != code):
            raise RuntimeError('北交所返回了请求范围之外的标的')
        row = {'date': trade_date, 'code': ticker, 'name': rec.get('hqzqjc'), 'exchange': 'BJ', 'quote_time': str(rec.get('hqgxsj', '')), 'pe_source': _official_number(rec.get('hqsyl1')), **{dest: _official_number(rec.get(src), required=True) for src, dest in fields.items()}}
        for level in range(1, 6):
            for src, dest in (('hqbjw', 'bid_price'), ('hqbsl', 'bid_volume'), ('hqsjw', 'ask_price'), ('hqssl', 'ask_volume')):
                row[f'{dest}_{level}'] = _official_number(rec.get(f'{src}{level}'), required=True)
        rows.append(row)
    return _official_frame(rows, ['date', 'code'], 'bse', url)

# ---- SKILL.md block 106 (in 64 行 → out 41 行) ----
import json, urllib.request

def dragon_tiger_backup(trade_date: str) -> dict:
    """龙虎榜官方备用源（东财被封时用）：上交所+深交所官方，零鉴权权威一手，含营业部席位。"""
    out = {'date': trade_date, 'sse_raw': '', 'szse': []}
    su = f'https://www.szse.cn/api/report/ShowReport/data?SHOWTYPE=JSON&CATALOGID=1842_xxpl&TABKEY=tab1&txtStart={trade_date}&txtEnd={trade_date}&random=0.9'
    req = urllib.request.Request(su, headers={'User-Agent': UA, 'Referer': 'https://www.szse.cn/disclosure/supervision/dealinfo/index.html'})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.loads(r.read())
    for row in d[0].get('data', []):
        out['szse'].append({'code': row.get('zqdm'), 'name': row.get('zqjc'), 'amount': row.get('cjje'), 'reason': row.get('plyy')})
    eu = f'https://query.sse.com.cn/infodisplay/showTradePublicFile.do?jsonCallBack=cb&isPagination=false&dateTx={trade_date}'
    req = urllib.request.Request(eu, headers={'User-Agent': UA, 'Referer': 'https://www.sse.com.cn/disclosure/diclosure/public/'})
    with urllib.request.urlopen(req, timeout=15) as r:
        t = r.read().decode('utf-8', 'ignore')
    out['sse_raw'] = '\n'.join(json.loads(t[t.index('(') + 1:t.rindex(')')]).get('fileContents', []))
    return out

def fund_flow_backup(code: str, days: int=60) -> list:
    """个股资金流备用源（东财被封时用）：新浪，日度四档单净额。"""
    pre = ('bj' if code.startswith(('92', '8')) else 'sh' if code.startswith(('6', '9')) else 'sz') + code
    u = f'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_qsfx_zjlrqs?page=1&num={days}&sort=opendate&asc=0&daima={pre}'
    req = urllib.request.Request(u, headers={'User-Agent': UA, 'Referer': 'https://finance.sina.com.cn/'})
    with urllib.request.urlopen(req, timeout=15) as r:
        t = r.read().decode('utf-8', 'ignore')
    arr = json.loads(t[t.index('['):t.rindex(']') + 1])
    return [{'date': x.get('opendate'), 'close': x.get('trade'), 'net_amount': x.get('netamount'), 'turnover': x.get('turnover')} for x in arr]

def announcements_backup(code: str, page_size: int=20) -> list:
    """公告备用源（巨潮被封时用）：深市走深交所官方，沪市走东财，均带 PDF 直链。"""
    if code.startswith(('0', '3')):
        body = json.dumps({'channelCode': ['listedNotice_disc'], 'pageSize': page_size, 'pageNum': 1, 'stock': [code]}).encode()
        req = urllib.request.Request('https://www.szse.cn/api/disc/announcement/annList', data=body, headers={'User-Agent': UA, 'Content-Type': 'application/json', 'Referer': 'https://www.szse.cn/disclosure/listed/notice/index.html'})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read())
        return [{'title': a.get('title'), 'time': a.get('publishTime', '')[:10], 'pdf': 'https://disc.static.szse.cn/download' + a.get('attachPath', '')} for a in d.get('data', [])]
    u = f'https://np-anotice-stock.eastmoney.com/api/security/ann?sr=-1&page_size={page_size}&page_index=1&ann_type=A&client_source=web&stock_list={code}&f_node=0&s_node=0'
    req = urllib.request.Request(u, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.loads(r.read())
    return [{'title': a.get('title'), 'time': a.get('notice_date', '')[:10], 'pdf': f"https://pdf.dfcfw.com/pdf/H2_{a.get('art_code', '')}_1.pdf"} for a in (d.get('data') or {}).get('list') or []]

# ---- SKILL.md block 107 (in 236 行 → out 187 行) ----
import json
from datetime import datetime, timedelta, timezone
TENCENT_STOCK_API = 'https://proxy.finance.qq.com'
TDX_DATA_HOSTS = {'page3': 'http://page3.tdx.com.cn:7615', 'hot': 'http://hot.icfqs.com:7615'}
_CLS_POOLS = {'up': 'up_pool', 'streak': 'continuous_up_pool', 'broken': 'up_open_pool', 'down': 'down_pool'}

def _backup_today():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()

@_v39_contract
def fund_flow_tencent(code, days=50):
    """个股资金流备胎（腾讯，替 §3.4 / §4.5 东财）：最近 ≤50 个交易日的主力净流入，单位元。沪深个股 + ETF，不含北交所。

    腾讯的「主力」= 单笔成交 ≥20 万元或 ≥6 万股的超大单 + 大单，与东财的分档不同，两家数值不能混着比。
    最后一行是最近一个交易日，另带 super / big / mid / small 四档净额；历史日子来源只给主力合计，四档为 None。
    """
    if not 1 <= int(days) <= 50:
        raise ValueError('days 范围 1–50')
    if get_prefix(code) == 'bj':
        raise ValueError('腾讯资金流不含北交所')
    symbol, url = (get_prefix(code) + norm_ticker(code), TENCENT_STOCK_API + '/cgi/cgi-bin/fundflow/hsfundtab')
    payload = _v39_json(_v39_http(url, params={'code': symbol, 'type': 'historyFundFlow,todayFundFlow,fiveDayFundFlow', 'klineNeedDay': int(days)}, headers={'Referer': 'https://gu.qq.com/'}))
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise RuntimeError(f'腾讯资金流返回错误: {str(payload)[:160]}')
    if not data.get('historyFundFlow'):
        raise ValueError(f'腾讯没有 {symbol} 的资金流（代码不存在 / 不支持的品种）')
    today = data.get('todayFundFlow') or {}
    if today and today.get('stockCode') != symbol:
        raise RuntimeError(f"腾讯资金流返回的是 {today.get('stockCode')}，不是 {symbol}")
    rows = [{'code': symbol, 'date': _v39_src_date(r['date']), 'close': _v39_num(r['price']), 'main_net': _v39_req_num(r['mainNetIn'], '主力净流入'), 'super_net': None, 'big_net': None, 'mid_net': None, 'small_net': None} for r in _v39_rows(data['historyFundFlow'].get('oneDayKlineList'), '腾讯资金流日线')]
    if not rows or [r['date'] for r in rows] != sorted({r['date'] for r in rows}):
        raise RuntimeError('腾讯资金流日线为空或日期乱序')
    recent = _v39_rows((data.get('fiveDayFundFlow') or {}).get('DayMainNetInList'), '腾讯近 5 日资金流')
    if recent and recent[-1]['date'] == rows[-1]['date'] and today.get('mainNetIn') and (_v39_num(today['mainNetIn']) == _v39_num(recent[-1]['mainNetIn']) == rows[-1]['main_net']):
        rows[-1].update({dest: _v39_num(today[src]) for dest, src in (('super_net', 'superFlow'), ('big_net', 'bigFlow'), ('mid_net', 'normalFlow'), ('small_net', 'smallFlow'))})
    return _v39_frame(rows, 'tencent', url)

@_v39_contract
def board_rank_tencent(kind='industry'):
    """板块涨跌和资金流备胎（腾讯，替 §3.7 / §3.8 东财）。kind: industry 一级行业 / industry2 二级行业 / concept 概念 / region 地域。

    main_net_wan / _5d / _20d 是当日、5 日、20 日主力净流入（万元）；up_count / total_count 是上涨家数 / 总家数；leader 是领涨股。
    行业是申万口径，和东财行业板块名称、成分都不同，不能直接对号。
    """
    kinds = {'industry': 'hy', 'industry2': 'hy2', 'concept': 'gn', 'region': 'dy'}
    if kind not in kinds:
        raise ValueError('kind 只能是 ' + ' / '.join(kinds))
    found = _tencent_rank_all('pt/getRank', {'board_type': kinds[kind], 'sort_type': 'priceRatio'}, 100, '板块榜单')
    rows = []
    for rec in found.values():
        breadth = re.fullmatch('([0-9]+)/([0-9]+)', str(rec.get('zgb') or ''))
        leader = rec.get('lzg') or {}
        rows.append({'code': rec['code'], 'name': rec['name'], 'change_pct': _v39_num(rec['zdf']), 'chg_5d_pct': _v39_num(rec['zdf_d5']), 'chg_20d_pct': _v39_num(rec['zdf_d20']), 'amount_wan': _v39_num(rec['turnover']), 'turnover_pct': _v39_num(rec['hsl']), 'main_net_wan': _v39_num(rec['zljlr']), 'main_net_5d_wan': _v39_num(rec['zljlr_d5']), 'main_net_20d_wan': _v39_num(rec['zljlr_d20']), 'up_count': int(breadth.group(1)) if breadth else None, 'total_count': int(breadth.group(2)) if breadth else None, 'leader_code': leader.get('code'), 'leader_name': leader.get('name'), 'leader_change_pct': _v39_num(leader.get('zdf'))})
    frame = _v39_frame(rows, 'tencent', TENCENT_RANK_BASE + '/pt/getRank')
    return frame.sort_values('change_pct', ascending=False, kind='stable').reset_index(drop=True)

@_v39_contract
def stock_boards_tencent(code):
    """个股所属板块备胎（腾讯，替 §3.3 东财）：地域 / 行业 / 概念 + 板块当日涨跌幅。"""
    symbol, url = (get_prefix(code) + norm_ticker(code), TENCENT_STOCK_API + '/ifzqgtimg/appstock/app/stockinfo/plateNew')
    payload = _v39_json(_v39_http(url, params={'code': symbol, 'app': 'wzq', 'zdf': '1'}, headers={'Referer': 'https://gu.qq.com/'}))
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, dict) or payload.get('code') != 0 or 'plate' not in data:
        raise RuntimeError(f'腾讯所属板块返回错误: {str(payload)[:160]}')
    rows = [{'code': symbol, 'kind': kind, 'board_code': rec['id'], 'board_name': rec['name'], 'change_pct': _v39_num(rec.get('zdf'))} for kind, key in (('地域', 'area'), ('行业', 'industry'), ('行业', 'plate'), ('概念', 'concept')) for rec in _v39_rows(data.get(key), '腾讯所属板块')]
    if not rows:
        raise ValueError(f'腾讯没有 {symbol} 的所属板块（代码不存在，或是北交所 / 基金等没有板块的品种）')
    frame = _v39_frame(rows, 'tencent', url)
    return frame.drop_duplicates(['kind', 'board_code']).reset_index(drop=True)

@_v39_contract
def limit_pool_cls(kind='up'):
    """涨停 / 连板 / 炸板 / 跌停池备胎（财联社，替 §8.1 东财）：只有最近一个交易日，没有历史日期参数。

    kind: up 涨停 / streak 连板 / broken 炸板（曾涨停后打开）/ down 跌停。含 ST（is_st 列），东财涨停池不含 ST，所以会多几只。
    reason 是财联社编辑写的涨停原因，「题材|说明」；limit_up_days 是连板数（炸板、跌停没有）。当天没有时返回空表。
    数据是哪天的看 time 列的日期：周末、节假日和开盘前取到的是上一个交易日的。
    """
    if kind not in _CLS_POOLS:
        raise ValueError('kind 只能是 ' + ' / '.join(_CLS_POOLS))
    url = 'https://x-quote.cls.cn/quote/index/up_down_analysis'
    payload = _v39_json(_v39_http(url, params={'app': 'CailianpressWeb', 'os': 'web', 'sv': '8.7.9', 'type': _CLS_POOLS[kind], 'way': 'last_px', 'rever': 1}, headers={'Referer': 'https://www.cls.cn/'}))
    if not isinstance(payload, dict) or payload.get('code') != 200 or 'data' not in payload:
        raise RuntimeError(f'财联社涨停池返回错误: {str(payload)[:160]}')
    pool = _v39_rows(payload['data'], '财联社涨停池')
    if any((_v39_count(rec['num_stocks'], '财联社涨停池总数') != len(pool) for rec in pool)):
        raise RuntimeError(f"财联社涨停池自报 {pool[0]['num_stocks']} 只，实际 {len(pool)} 只")
    if len({str(rec['time'])[:10] for rec in pool if rec['time']}) > 1:
        raise RuntimeError('财联社涨停池里混了不同日期的股票')
    rows = [{'code': rec['secu_code'], 'name': str(rec['secu_name']).strip(), 'price': _v39_num(rec['last_px']), 'change_pct': round(_v39_req_num(rec['change'], '涨跌幅') * 100, 4), 'time': rec['time'] or None, 'limit_up_days': _v39_num(rec.get('limit_up_days')), 'is_st': str(rec['is_st']) == '1', 'reason': rec.get('up_reason') or None, 'boards': ','.join((str(p['secu_name']) for p in _v39_rows(rec.get('plate'), '财联社板块'))) or None} for rec in pool]
    return _v39_frame(rows, 'cls', url, ['code', 'name', 'price', 'change_pct', 'time', 'limit_up_days', 'is_st', 'reason', 'boards'])

def _tdx_data_call(entry, params, host='page3'):
    """通达信数据中心：返回 [ [ {列: 值}, ... ], ... ]，每个结果集一个列表。"""
    url = f'{TDX_DATA_HOSTS[host]}/TQLEX?Entry=CWServ.{entry}'
    payload = _v39_json(_v39_http(url, data=json.dumps({'Params': params, 'oauth_zzfw': '1'}), method='POST', headers={'Content-Type': 'text/plain;charset=UTF-8'}))
    if not isinstance(payload, dict) or payload.get('ErrorCode') != 0:
        raise RuntimeError(f'通达信数据中心 {entry} 返回错误: {str(payload)[:160]}')
    tables = []
    for table in _v39_rows(payload.get('ResultSets'), f'通达信 {entry}'):
        names, content = (table['ColName'], table['Content'] or [])
        if any((not isinstance(r, list) or len(r) != len(names) for r in content)):
            raise RuntimeError(f'通达信数据中心 {entry} 的行列数不对')
        if _v39_count(table['Count'], f'通达信 {entry} 行数') != len(content):
            raise RuntimeError(f"通达信数据中心 {entry} 自报 {table['Count']} 行，实际 {len(content)} 行")
        tables.append([dict(zip(names, r)) for r in content])
    return (tables, url)

@_v39_contract
def block_trade_tdx(date=None):
    """某天沪深北全部大宗交易备胎（通达信数据中心，替 §4.2 东财）：成交价 / 量（万股）/ 额（万元）/ 折溢价 / 买卖营业部。"""
    day = _v39_date(date) if date else _backup_today()
    rows, page, pages = ([], 1, 1)
    while page <= pages:
        tables, url = _tdx_data_call('tdxsj_dzjy_gg', ['0', day, '001', '0', str(page), '2000'])
        if len(tables) < 2 or not tables[1]:
            raise RuntimeError('通达信大宗交易缺少页数，格式可能已变')
        count = _v39_count(tables[1][0]['page'], '大宗交易页数')
        if page > 1 and (count != pages or not tables[0]):
            raise RuntimeError(f'大宗交易第 {page} 页是空的，或页数从 {pages} 变成了 {count}，请重试')
        pages = count
        rows.extend(tables[0])
        page += 1
    if not rows:
        raise ValueError(f'{day} 没有大宗交易（非交易日，或当天还没公布——通常收盘后约 18 点）')
    return _v39_frame([{'date': day, 'code': r['code'], 'name': r['name'], 'price': _v39_req_num(r['T004'], '成交价'), 'volume_wan': _v39_req_num(r['T006'], '成交量'), 'amount_wan': _v39_req_num(r['T005'], '成交额'), 'close': _v39_num(r['ClosePrice']), 'premium_pct': _v39_num(r['yjl']), 'buyer': r['T007'], 'seller': r['T008']} for r in rows], 'tdx', url)

@_v39_contract
def dragon_tiger_tdx(code, start, end=None):
    """个股龙虎榜席位备胎（通达信数据中心，替 §3.5 东财）：区间内每次上榜的买卖营业部和金额（元）。没上榜返回空表。

    同一天既上当日榜又上三日榜时两套席位都给，用 list_type（当日 / 三日）区分，别直接相加；reason 是当天全部上榜原因。"""
    first, last = (_v39_date(start), _v39_date(end) if end else _backup_today())
    if first > last:
        raise ValueError('start 不能晚于 end')
    digits = norm_ticker(code, stock_only=True)
    tables, url = _tdx_data_call('cfg_fx_yzlhb', ['yybxq', first, last, digits, '', 0, 2000], 'hot')
    if len(tables) < 2:
        raise RuntimeError('通达信龙虎榜返回的结果集不足，格式可能已变')
    if len(tables[0]) >= 2000:
        raise RuntimeError(f'{digits} 在 {first}~{last} 的席位超过一次能取的 2,000 行，请把区间切短')
    reasons = {str(r['rq'])[:10]: r for r in tables[1]}
    rows = []
    for rec in tables[0]:
        day = _v39_src_date(str(rec['rq'])[:10])
        if rec['gpdm'] != digits or not first <= day <= last or rec['dealtype'] not in ('B', 'S'):
            raise RuntimeError(f'通达信龙虎榜返回了请求以外的行: {str(rec)[:160]}')
        day_info = reasons.get(day, {})
        rows.append({'date': day, 'code': digits, 'name': rec['gpmc'], 'side': '买' if rec['dealtype'] == 'B' else '卖', 'rank': rec['deallevel'], 'list_type': {'dr': '当日', '3r': '三日'}.get(rec['sblx'], rec['sblx']), 'branch': rec['yyb'], 'buy_amount': _v39_num(rec['mrje']), 'sell_amount': _v39_num(rec['mcje']), 'reason': day_info.get('sbmc'), 'change_pct': _v39_num(day_info.get('zdf')), 'close': _v39_num(day_info.get('close_price'))})
    frame = _v39_frame(rows, 'tdx', url, ['date', 'code', 'name', 'side', 'rank', 'list_type', 'branch', 'buy_amount', 'sell_amount', 'reason', 'change_pct', 'close'])
    return frame.sort_values(['date', 'list_type', 'side', 'rank'], kind='stable').reset_index(drop=True)

@_v39_contract
def sse_daily_kline(code, start=None, end=None):
    """沪深日 K 官方备胎（上交所行情站，不复权、全历史）：价（元）、量（股 / 份）、额（元）。不含北交所。

    沪市指数来源按手给量，这里已乘 100 统一成股。"""
    market = get_prefix(code)
    if market == 'bj':
        raise ValueError('上交所行情站不含北交所；北交所日线用 §1.9 ths_kline()')
    symbol = market + norm_ticker(code)
    url = f'https://yunhq.sse.com.cn:32042/v1/{market}1/dayk/{symbol[2:]}'
    response = _v39_http(url, params={'begin': 0, 'end': -1, 'select': 'date,open,high,low,close,volume,amount'}, headers={'Referer': 'https://www.sse.com.cn/'}, allow_status=(404,))
    if response.status_code == 404:
        raise ValueError(f'上交所行情站没有 {symbol}')
    payload = _v39_json(response)
    bars = payload.get('kline') if isinstance(payload, dict) else None
    if not isinstance(bars, list) or str(payload.get('code')) != symbol[2:]:
        raise RuntimeError(f'上交所日 K 返回错误: {str(payload)[:160]}')
    if len(bars) != _v39_count(payload.get('total'), '日 K 总数'):
        raise RuntimeError(f"上交所日 K 应有 {payload.get('total')} 根，实际 {len(bars)} 根")
    first, last = (_v39_date(start) if start else '', _v39_date(end) if end else '9999-12-31')
    lot = 100 if symbol.startswith('sh000') else 1
    rows = []
    for bar in bars:
        if not isinstance(bar, list) or len(bar) != 7:
            raise RuntimeError(f'上交所日 K 行格式改变: {str(bar)[:120]}')
        day = _v39_src_date(str(bar[0]))
        if first <= day <= last:
            rows.append({'code': symbol, 'date': day, **{name: _v39_req_num(v, name) for name, v in zip(('open', 'high', 'low', 'close', 'volume', 'amount'), bar[1:])}})
            rows[-1]['volume'] *= lot
    if not rows:
        raise ValueError(f'上交所行情站在所给区间没有 {symbol} 的日 K')
    if any((a['date'] >= b['date'] for a, b in zip(rows, rows[1:]))):
        raise RuntimeError(f'上交所日 K {symbol} 的日期重复或乱序，结果不可信')
    return _v39_frame(rows, 'sse', url)

