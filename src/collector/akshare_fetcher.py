"""A 股数据采集模块
数据源：AKShare（东方财富/同花顺多数据源，社区维护，长期稳定）
首次运行时用AKShare获取股票代码表并缓存，
后续运行直接读缓存+腾讯批查。

本模块是行情采集的唯一入口：
- 全A股行情 / 大盘指数 / 财务补充 都集中在此
- scheduler 与 scripts 均复用本模块函数，避免重复实现
"""

import json
import time
import logging
import os
import re
import threading
from collections import defaultdict
from datetime import datetime

import akshare as ak
import pandas as pd

from src.utils import (
    safe_float, curl_get, tc_encode, parse_tc_line,
    parse_tc_indices, split_tc_response, INDEX_CODES, INDEX_TARGETS, now_cn,
    em_secid, em_secucode, em_f10_symbol, market_of, sina_symbol,
)
from src.collector.price_model import merge_price_model
from src.data_source_policy import kline_chain

logger = logging.getLogger(__name__)


class SourceUnsupportedError(RuntimeError):
    """某个数据源在结构上不支持**这只票**（如腾讯对北交所、单个停牌空壳）。

    为什么要有这个类型而不是返回 ``[]``：``[]`` 在回填侧的含义是"这只票没数据"
    （会被记 ``no_data``，之后被进度表永久排除），而"这个源供不了这只票"是**我们的
    能力边界**，不是上游没数。把两者混成一个信号，就会出现批10-c 挖出的那种后果：
    一次选错源 = 一只活跃票从此不再被采集。

    注意：这是**单只代码**的边界，不是整个市场/交易所的判决。2026-12-05 实测
    新浪 920 号段大部分可用，只有 920305 这类停牌票抛空壳；不要再按前缀一刀切。
    """

CACHE_FILE = os.path.join(os.path.dirname(__file__), '../../data/cache/stock_codes.json')
SECTOR_CACHE_FILE = os.path.join(
    os.path.dirname(__file__), '../../data/cache/sector_map.json')
SECTOR_MAP_MIN = 1000  # S8：低于此规模视为上游异常，照常返回但不覆盖缓存


# ── 股票代码缓存 ──

def _get_stock_codes() -> list[dict]:
    """获取股票代码列表：优先读缓存，否则用AKShare生成"""
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)

    # 尝试读缓存
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE) as f:
                codes = json.load(f)
            if len(codes) > 5000:
                logger.info(f"[代码表] 从缓存读取 {len(codes)} 只")
                return codes
        except Exception:
            pass

    # 缓存不足，用AKShare获取全A股代码表
    logger.info("[代码表] 缓存不足，从AKShare获取股票列表（首次约70s）...")
    import akshare as ak
    try:
        df = ak.stock_zh_a_spot()
        codes = []
        for _, r in df.iterrows():
            code = str(r.get('代码', '')).strip()
            name = str(r.get('名称', '')).strip()
            m = re.search(r'(\d{6})', code)
            if m and name:
                codes.append({'code': m.group(1), 'name': name})
    except Exception as e:
        logger.error(f"[代码表] AKShare失败: {e}")
        return []

    logger.info(f"[代码表] 获取 {len(codes)} 只")
    with open(CACHE_FILE, 'w') as f:
        json.dump(codes, f, ensure_ascii=False)
    return codes


# ── 腾讯批量行情 ──

def fetch_tencent_batch(codes: list[str], batch_size=80, max_retries: int = 2) -> list[dict]:
    """从腾讯API批量获取股票行情。

    单批失败会**重试**（2026-11-12 产线实证：11-10 缺 80 只、11-12 缺 7 只，
    都是某一批 curl 返回空、那批代码整天没进 daily_close 覆盖层）。
    重试仍失败则如实告警"哪一批缺了多少只"——覆盖层可以少，但不能静默少。
    """
    results, tc_codes = [], [tc_encode(c) for c in codes]
    for i in range(0, len(tc_codes), batch_size):
        batch = tc_codes[i:i + batch_size]
        raw = None
        for att in range(max_retries):
            try:
                raw = curl_get(f"https://qt.gtimg.cn/q={','.join(batch)}", timeout=30)
            except Exception as e:  # noqa: BLE001 - 单批失败不该拖垮全市场
                logger.warning(f"[腾讯] 批次 {i // batch_size + 1} 第 {att + 1} 次异常: {e}")
            if raw:
                break
            if att < max_retries - 1:
                time.sleep(1.5)
        if raw:
            for val in split_tc_response(raw):
                q = parse_tc_line(val)
                if q:
                    results.append(q)
        else:
            logger.warning(
                f"[腾讯] 批次 {i // batch_size + 1}/"
                f"{(len(tc_codes) + batch_size - 1) // batch_size} "
                f"重试 {max_retries} 次仍失败，{len(batch)} 只本次缺失"
                "（daily_close 覆盖层会少这批，market_state 广度如实下降）")
        if i + batch_size < len(tc_codes):
            time.sleep(0.5)
    logger.info(f"[腾讯] {len(results)} 只")
    return results


# ── 大盘指数（统一实现，scheduler 复用）──

def fetch_market_index(max_retries: int = 2) -> list[dict]:
    """获取大盘指数（腾讯主 → AKShare日线兜底）

    腾讯 qt.gtimg.cn 为主数据源，失败时自动切换到 AKShare 日线。
    返回标准字典列表，字段与 MarketIndexDAO.save 兼容。
    """
    from datetime import datetime, timedelta

    # 主路径：腾讯行情
    for att in range(max_retries):
        try:
            raw = curl_get(
                f"https://qt.gtimg.cn/q={','.join(INDEX_CODES)}", timeout=15
            )
            if raw:
                results = parse_tc_indices(raw)
                if results:
                    return results
        except Exception as e:
            logger.warning(f"[指数] 腾讯第{att+1}次失败: {e}")
            if att < max_retries - 1:
                import time
                time.sleep(3)

    # 兜底：AKShare 日线
    logger.warning("[指数] 腾讯全部失败，启动 AKShare 日线兜底")
    import akshare as ak
    import pandas as pd
    fallback_results = []
    today = datetime.now()
    start = (today - timedelta(days=5)).strftime("%Y%m%d")
    end = today.strftime("%Y%m%d")

    for code, name in INDEX_TARGETS.items():
        try:
            df = ak.stock_zh_index_daily(symbol=code)
            if df is not None and not df.empty:
                last = df.iloc[-1]
                prev = df.iloc[-2] if len(df) > 1 else last
                current = float(last.get('close', 0))
                prev_close = float(prev.get('close', 0))
                change_pct = ((current / prev_close) - 1) * 100 if prev_close else 0
                fallback_results.append({
                    'code': code,
                    'index_name': name,
                    'current_value': round(current, 2),
                    'change': round(current - prev_close, 2),
                    'change_percent': round(change_pct, 2),
                    'open': float(last.get('open', 0)),
                    'high': float(last.get('high', 0)),
                    'low': float(last.get('low', 0)),
                    'volume': float(last.get('volume', 0)),
                    'date': str(last.name)[:10] if hasattr(last.name, 'strftime') else str(last.name)[:10],
                })
        except Exception as e:
            logger.warning(f"[指数] {name} 兜底失败: {e}")

    return fallback_results


def _computed_fallback(codes: list[dict]) -> list[dict]:
    """兜底策略：腾讯失败时，用 Sina 原始API + AKShare 财务数据自算行情

    自算 PE/PB/市值：
      PE = 价格 / EPS（EPS>0）
      PB = 价格 / BVPS（BVPS>0）
      总股本 = 净利润 / EPS → 市值 = 价格 × 总股本

    返回与腾讯接口一致的字段格式。
    """
    import urllib.request
    from src.utils import safe_float
    total = len(codes)
    logger.warning(f"[兜底] 腾讯不可用，启动自算行情（{total} 只）")

    # 1. Sina 原始API获取实时价格
    logger.info("[兜底] Sina 批量价格...")
    price_map = {}
    batch_size = 80
    for i in range(0, total, batch_size):
        batch = codes[i:i + batch_size]
        sina_codes = []
        for c in batch:
            sina_codes.append(sina_symbol(c['code']))
        url = f"https://hq.sinajs.cn/list={','.join(sina_codes)}"
        req = urllib.request.Request(url, headers={
            'Referer': 'https://finance.sina.com.cn',
            'User-Agent': 'Mozilla/5.0',
        })
        try:
            resp = urllib.request.urlopen(req, timeout=15)
            text = resp.read().decode('gbk')
            for line in text.strip().split('\n'):
                line = line.strip()
                if not line or '=' not in line:
                    continue
                quoted = line.split('"')
                if len(quoted) < 2:
                    continue
                csv = quoted[1].split(',')
                if len(csv) < 32:
                    continue
                code = ''.join(filter(str.isdigit, line.split('=')[0]))
                if not code:
                    continue
                try:
                    price_map[code] = {
                        'price': float(csv[3]) if csv[3] else 0,
                        'prev_close': float(csv[2]) if csv[2] else 0,
                        'open': float(csv[1]) if csv[1] else 0,
                        'high': float(csv[4]) if csv[4] else 0,
                        'low': float(csv[5]) if csv[5] else 0,
                        'volume': int(csv[8]) if csv[8] else 0,
                        'amount': float(csv[9]) if csv[9] else 0,
                    }
                except (ValueError, IndexError):
                    pass
        except Exception as e:
            logger.warning(f"[兜底] Sina 批次 {i} 失败: {e}")
        if i + batch_size < total:
            import time
            time.sleep(0.5)

    logger.info(f"[兜底] Sina 获取 {len(price_map)} 只价格")

    # 2. AKShare 财务数据（EPS/BVPS/净利润）
    logger.info("[兜底] AKShare 财务数据...")
    import akshare as ak
    fin_map = {}
    try:
        for y in [2026, 2025]:
            for m in ['0331', '0630', '0930', '1231']:
                df = ak.stock_yjbb_em(date=f"{y}{m}")
                if df is not None and len(df) > 1000:
                    for _, r in df.iterrows():
                        code = str(r.get('股票代码', '')).strip().zfill(6)
                        eps = safe_float(r.get('每股收益'), nd=None)
                        bvps = safe_float(r.get('每股净资产'), nd=None)
                        np_ = safe_float(r.get('净利润-净利润'))
                        if code not in fin_map and eps is not None:
                            fin_map[code] = {'eps': eps, 'bvps': bvps, 'net_profit': np_}
                    break  # 取到最新的即可
            if fin_map:
                break
    except Exception as e:
        logger.error(f"[兜底] AKShare财务失败: {e}")

    logger.info(f"[兜底] AKShare 获取 {len(fin_map)} 只财务")

    # 3. 合并计算
    results = []
    for s in codes:
        code = s['code']
        name = s['name']
        pdata = price_map.get(code, {})
        fdata = fin_map.get(code, {})
        price = pdata.get('price', 0)
        prev_close = pdata.get('prev_close', 0)
        eps = fdata.get('eps')
        bvps = fdata.get('bvps')
        net_profit = fdata.get('net_profit')

        # 涨跌幅
        change_pct = ((price / prev_close) - 1) * 100 if price and prev_close else None

        # PE
        pe = round(price / eps, 2) if price and eps and eps > 0 else None
        # PB
        pb = round(price / bvps, 2) if price and bvps and bvps > 0 else None
        # 市值(亿) = 价格 × (净利润/EPS) / 1e8
        total_shares = None
        if net_profit is not None and eps is not None and eps > 0:
            total_shares = net_profit / eps
        market_cap = round(price * total_shares / 1e8, 1) if price and total_shares else None
        # 兜底：如果市值不可算但 price 有值，用小市值兜底（避免初筛全挂）
        if market_cap is None and price > 0:
            market_cap = 50.0  # 默认50亿小市值，让初筛自行过滤

        results.append({
            'code': code,
            'name': name,
            'price': price,
            'prev_close': prev_close,
            'change_percent': round(change_pct, 2) if change_pct is not None else None,
            'open': pdata.get('open'),
            'high': pdata.get('high'),
            'low': pdata.get('low'),
            'volume': pdata.get('volume'),
            'amount': pdata.get('amount'),
            'pe': pe,
            # 自算兜底无 TTM 口径数据，不冒充（N8①）：门经 _num('pe_ttm','pe')
            # 回退到 pe，行为与旧版一致但不污染新列语义
            'pe_ttm': None,
            'pb': pb,
            'market_cap': market_cap,
        })

    logger.info(f"[兜底] 自算完成 {len(results)} 只")
    return results


def fetch_all_stocks_basic(max_retries: int = 2) -> list[dict]:
    """全A股行情：腾讯主 → 自算兜底

    腾讯为主数据源（PE/PB/市值/价格），
    腾讯失败时自动切换到 Sina 价格 + AKShare 财务自算。
    """
    codes = _get_stock_codes()
    if not codes:
        return []

    result = None
    # 主路径：腾讯批查
    for att in range(max_retries):
        try:
            raw = fetch_tencent_batch([s['code'] for s in codes])
            if raw and len(raw) > 100:
                name_map = {s['code']: s['name'] for s in codes}
                for r in raw:
                    if r.get('name') is None:
                        r['name'] = name_map.get(r['code'], '')
                result = raw
                break
        except Exception as e:
            logger.warning(f"[行情] 腾讯第{att+1}次失败: {e}")
            if att < max_retries - 1:
                import time
                time.sleep(3)

    # 兜底：腾讯未取到
    if result is None:
        logger.warning("[行情] 腾讯全部失败，启动自算兜底")
        result = _computed_fallback(codes)

    return result or []


# ── 财务筛选条件（与 config.yaml 联动）──

def pre_filter_stocks(stocks: list[dict], config: dict) -> list[dict]:
    """初筛：基于配置的行筛条件过滤

    主要是 PE/PB/市值 等行情指标，财务指标在后续步骤补充。
    """
    screen = config.get('screener', {})
    conditions = screen.get('conditions', {})
    min_pe = conditions.get('min_pe', 1)
    max_pe = conditions.get('max_pe', 20)
    max_pb = conditions.get('max_pb', 3.5)
    min_mc = conditions.get('min_market_cap', 30)
    max_mc = conditions.get('max_market_cap', 50000)
    exclude_keys = [k.strip() for k in conditions.get('exclude_keywords', 'ST,退').split(',')]
    min_price = conditions.get('min_price', 0.5)

    candidates = []
    skip_reasons = defaultdict(int)

    for s in stocks:
        name = (s.get('name') or '').upper()
        if any(k.upper() in name for k in exclude_keys):
            skip_reasons['ST/退市'] += 1
            continue

        pe = safe_float(s.get('pe'))
        pe_ttm = safe_float(s.get('pe_ttm'))
        pb = safe_float(s.get('pb'))
        mc = safe_float(s.get('market_cap'))
        price = safe_float(s.get('price'))

        if pe is None and pe_ttm is None:
            skip_reasons['无PE'] += 1
            continue
        pe_val = pe if pe is not None else pe_ttm

        if mc is None or mc < min_mc or mc > max_mc:
            skip_reasons['市值'] += 1
            continue
        if pb is None or pb > max_pb:
            skip_reasons['PB'] += 1
            continue
        if pe_val < min_pe or pe_val > max_pe:
            skip_reasons['PE'] += 1
            continue
        if price is not None and price < min_price:
            skip_reasons['低价'] += 1
            continue

        candidates.append(s)

    logger.info(f"[初筛] {'/'.join(f'{k}={v}' for k, v in skip_reasons.items())}")
    logger.info(f"[初筛] {len(candidates)} 只通过")
    return candidates


# ── 财务补充（AKShare 核心数据源 + 东财 datacenter 兜底）──

def _code_to_em(code: str) -> str:
    """东财 datacenter 的 SECUCODE 形式：600519.SH / 000001.SZ / **920000.BJ**。

    注意这里只服务 datacenter 的 `SECUCODE=` 过滤（实测 920000.BJ 给 5 行、
    `.SH`/`.SZ` 给 0 行）。**不要**把它喂给 `ak.stock_zh_a_hist`——那个函数
    要的是裸 6 位代码，见 `_fetch_kline_em`。
    """
    return em_secucode(code)


def _fetch_eastmoney_direct(code: str) -> dict | None:
    """东财 datacenter 公开 JSON API — AKShare 失败时的兜底财务源。

    直接 HTTP 调用 datacenter.eastmoney.com，不依赖 AKShare。
    返回 dict 含 roe/gross_margin/eps/revenue_growth/profit_growth/net_profit/bvps，
    全部失败返回 None。
    """
    secucode = _code_to_em(code)
    url = (
        "https://datacenter.eastmoney.com/securities/api/data/get"
        f"?type=RPT_F10_FINANCE_MAINFINADATA&sty=ALL"
        f"&filter=(SECUCODE%3D%22{secucode}%22)(REPORT_TYPE%3D%22%E5%B9%B4%E6%8A%A5%22)"
        f"&p=1&ps=1&sr=-1&st=REPORT_DATE&source=HSF10&client=PC"
    )
    raw = curl_get(url, timeout=10)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        reports = data.get("result", {}).get("data", [])
        if not reports:
            return None
        r = reports[0]
        return {
            'roe': safe_float(r.get('ROEJQ')),
            'gross_margin': safe_float(r.get('XSMLL')),
            'eps': safe_float(r.get('EPSJB'), nd=None),
            'bvps': safe_float(r.get('BPS'), nd=None),
            'revenue_growth': safe_float(r.get('TOTALOPERATEREVETZ')),
            'profit_growth': safe_float(r.get('PARENTNETPROFITTZ')),
            'net_profit': safe_float(r.get('PARENTNETPROFIT')),
        }
    except Exception as e:
        logger.debug(f"[C2] {code} 东财 datacenter 解析失败: {e}")
        return None



def _fetch_eastmoney_roic_fcf(code: str) -> dict:
    """东财 datacenter 补 roic/fcf — AKShare 利润表/现金流 API 挂掉时的兜底。

    返回 {report_date_str: {roic: float, fcf: float}}，仅年报。
    """
    secucode = _code_to_em(code)
    url = (
        "https://datacenter.eastmoney.com/securities/api/data/get"
        f"?type=RPT_F10_FINANCE_MAINFINADATA&sty=ALL"
        f"&filter=(SECUCODE%3D%22{secucode}%22)"
        f"&p=1&ps=30&sr=-1&st=REPORT_DATE&source=HSF10&client=PC"
    )
    raw = curl_get(url, timeout=10)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        reports = data.get("result", {}).get("data", [])
        if not reports:
            return {}
        result = {}
        for r in reports:
            rpt_type = r.get("REPORT_TYPE", "")
            if rpt_type != "年报":
                continue
            date_str = str(r.get("REPORT_DATE", ""))[:10]
            if not date_str:
                continue
            roic = safe_float(r.get("ROIC"))
            fcf = safe_float(r.get("FCFF_BACK"))
            notice = str(r.get("NOTICE_DATE", ""))[:10] or None
            shares = safe_float(r.get("TOTAL_SHARE"))
            if roic is not None or fcf is not None or notice or shares is not None:
                result[date_str] = {"roic": roic, "fcf": fcf,
                                    "notice_date": notice, "total_share": shares}
        return result
    except Exception as e:
        logger.debug(f"[C2.5] {code} 东财 roic/fcf 解析失败: {e}")
        return {}

def _yjbb_candidate_dates(now: datetime | None = None) -> list[str]:
    """按最新优先生成已到期的报告期候选（YYYYMMDD），不取未来季度。"""
    dt = now or now_cn()
    today = dt.strftime("%Y%m%d")
    dates: list[str] = []
    for year in (dt.year, dt.year - 1, dt.year - 2):
        for md in ("1231", "0930", "0630", "0331"):
            date = f"{year}{md}"
            if date <= today:
                dates.append(date)
    return dates


def _find_latest_yjbb_date(ak_module, now: datetime | None = None) -> str:
    """找到 stock_yjbb_em 最新的可用报告期。

    2026-12-19 修复：旧实现按 0331→0630→0930→1231 升序且固定年份，
    年内 0331 有数据就永远返回 20260331（H-006 Phase 0 实测筛选一直用 Q1
    报告期，尽管 Q3 已披露/上游可得）。改为按当前日期生成候选并降序探测；
    仍保留 >1000 行的可用性判断，全部失败返回首个候选（最新预期期）供调用侧
    fail-closed（后续 C2 兜底），不静默退回旧报告期。
    """
    candidates = _yjbb_candidate_dates(now)
    for date in candidates:
        try:
            df = ak_module.stock_yjbb_em(date=date)
            if df is not None and len(df) > 1000:
                return date
        except Exception:
            pass
    return candidates[0] if candidates else "20260331"


# ── 财务深度补充缓存 ──
_FINANCIAL_ABSTRACT_CACHE_DIR = os.path.join(
    os.path.dirname(__file__), '../../data/cache/financial_abstract'
)
_FINANCIAL_ABSTRACT_TTL_SECONDS = 7 * 24 * 3600  # 财报季度数据 7 天内不会变


def _financial_abstract_cache_path(code: str) -> str:
    os.makedirs(_FINANCIAL_ABSTRACT_CACHE_DIR, exist_ok=True)
    return os.path.join(_FINANCIAL_ABSTRACT_CACHE_DIR, f"{code}.json")


def _load_financial_abstract_cache(code: str) -> dict | None:
    """加载股票财务摘要缓存，TTL 内有效则返回。"""
    path = _financial_abstract_cache_path(code)
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        cached_at = data.get('cached_at', 0)
        if time.time() - cached_at > _FINANCIAL_ABSTRACT_TTL_SECONDS:
            return None
        return data
    except Exception:
        return None


def _save_financial_abstract_cache(code: str, report_date: str,
                                   net_margin: float | None, debt_ratio: float | None):
    """保存股票财务摘要缓存。"""
    path = _financial_abstract_cache_path(code)
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({
                'report_date': report_date,
                'net_margin': net_margin,
                'debt_ratio': debt_ratio,
                'cached_at': time.time(),
            }, f, ensure_ascii=False)
    except Exception as e:
        logger.debug(f"[财务缓存] 保存失败 {code}: {e}")


def _fetch_single_financial_abstract(s: dict) -> tuple[str, float | None, float | None, str | None]:
    """单只股票获取同花顺财务摘要，优先读缓存。返回 (code, net_margin, debt_ratio, report_date)。"""
    code = s['code']
    # 已有完整字段则跳过
    if s.get('net_margin') is not None and s.get('debt_ratio') is not None:
        return code, s.get('net_margin'), s.get('debt_ratio'), None

    # 读缓存
    cached = _load_financial_abstract_cache(code)
    if cached:
        return (code, cached.get('net_margin'), cached.get('debt_ratio'),
                cached.get('report_date'))

    try:
        import akshare as ak
        df = ak.stock_financial_abstract_ths(symbol=code)
        if df is None or df.empty:
            return code, None, None, None
        latest = df.iloc[0]
        report_date = str(latest.get('报告期', ''))[:10]
        net_margin, debt_ratio = None, None
        net_margin_str = latest.get('销售净利率', '')
        if net_margin_str and net_margin_str != '-':
            try:
                net_margin = float(str(net_margin_str).replace('%', ''))
            except (ValueError, TypeError):
                pass
        debt_str = latest.get('资产负债率', '')
        if debt_str and debt_str != '-':
            try:
                debt_ratio = float(str(debt_str).replace('%', ''))
            except (ValueError, TypeError):
                pass
        _save_financial_abstract_cache(code, report_date, net_margin, debt_ratio)
        return code, net_margin, debt_ratio, report_date
    except Exception as e:
        logger.debug(f"[财务] {code} 深度补充失败: {e}")
        return code, None, None, None


def enrich_financial_data(stocks: list[dict], batch_size=200) -> list[dict]:
    """用AKShare批量获取财务指标（ROE/毛利率/净利率/OCF/负债率等）。

    - 全A股用 stock_yjbb_em 一次批量调用（~6秒）
    - 若 stock_yjbb_em 失败，启动 C2 兜底：东财 datacenter 直连 HTTP
    - 候选股深度数据用 stock_financial_abstract_ths 并发获取，并带 7 天本地缓存
    原地补充字段后返回同一列表。
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    import akshare as ak
    total = len(stocks)
    with_roe = 0  # 提前初始化：若下方 all_df 为 None(批量接口失败)，避免 UnboundLocalError
    logger.info(f"[财务] AKShare 采集 {total} 只...")

    # ── 第一步：stock_yjbb_em — 一次调用获取全量基础数据 ──
    latest_date = _find_latest_yjbb_date(ak)
    logger.info(f"[财务] stock_yjbb_em 最新可用报告期: {latest_date}")
    try:
        all_df = ak.stock_yjbb_em(date=latest_date)
    except Exception as e:
        logger.warning(f"[财务] stock_yjbb_em失败({e})，跳过基础字段")
        all_df = None

    if all_df is not None:
        by_code = {}
        for _, r in all_df.iterrows():
            raw = str(r.get('股票代码', '')).strip().zfill(6)
            by_code[raw] = r

        for s in stocks:
            code = s['code']
            r = by_code.get(code)
            if r is None:
                continue
            s['roe'] = safe_float(r.get('净资产收益率'))
            s['gross_margin'] = safe_float(r.get('销售毛利率'))
            s['ocf_per_share'] = safe_float(r.get('每股经营现金流量'), nd=None)
            s['eps'] = safe_float(r.get('每股收益'), nd=None)
            s['revenue_growth'] = safe_float(r.get('营业总收入-同比增长'))
            s['profit_growth'] = safe_float(r.get('净利润-同比增长'))
            s['net_profit'] = safe_float(r.get('净利润-净利润'))
            s['bvps'] = safe_float(r.get('每股净资产'), nd=None)

        with_roe = sum(1 for s in stocks if s.get('roe') is not None)
        logger.info(f"[财务] stock_yjbb_em: {with_roe}/{total} 有ROE")

    # ── C2 兜底：东财 datacenter 直连（stock_yjbb_em 失败时触发）──
    if all_df is None:
        still_missing = [s for s in stocks if s.get('roe') is None]
        if still_missing:
            logger.warning(f"[C2] stock_yjbb_em 失败，启动东财 datacenter 直连兜底（{len(still_missing)} 只）...")
            fallback_ok = 0
            for s in still_missing:
                result = _fetch_eastmoney_direct(s['code'])
                if result is None:
                    continue
                for k, v in result.items():
                    if v is not None:
                        s[k] = v
                fallback_ok += 1
                time.sleep(0.1)  # 温和限流
            with_roe = sum(1 for s in stocks if s.get('roe') is not None)
            logger.info(f"[C2] 东财 datacenter 兜底: {fallback_ok}/{len(still_missing)} 成功, 总ROE覆盖: {with_roe}/{total}")

    # ── 第二步：stock_financial_abstract_ths 并发深度补充 ──
    # 补齐：净利率/负债率（stock_yjbb_em 不提供）
    # AKShare 对同花顺接口有隐性限流，并发控制在 5，每次请求后小睡 0.2s
    pending = [s for s in stocks
               if s.get('net_margin') is None or s.get('debt_ratio') is None]
    fetched = 0
    with ThreadPoolExecutor(max_workers=5) as executor:
        future_to_code = {
            executor.submit(_fetch_single_financial_abstract, s): s
            for s in pending
        }
        for future in as_completed(future_to_code):
            s = future_to_code[future]
            try:
                code, net_margin, debt_ratio, _ = future.result()
                if net_margin is not None:
                    s['net_margin'] = net_margin
                if debt_ratio is not None:
                    s['debt_ratio'] = debt_ratio
                fetched += 1
            except Exception as e:
                logger.debug(f"[财务] {s['code']} 并发获取异常: {e}")
            if (fetched + 1) % 50 == 0:
                logger.info(f"[财务] 深度补充 {fetched}/{len(pending)}")
            time.sleep(0.2)  # 温和限流

    with_gm = sum(1 for s in stocks if s.get('gross_margin') is not None)
    with_nm = sum(1 for s in stocks if s.get('net_margin') is not None)
    logger.info(f"[财务] ROE:{with_roe}/{total} 毛利率:{with_gm}/{total} 净利率:{with_nm}/{total}")
    return stocks


# ── 财务历史数据采集（AKShare 逐只）──

def _parse_pct(value) -> float | None:
    """解析带%标记的百分比值"""
    if value is None or value == '-' or value is False:
        return None
    try:
        return float(str(value).replace('%', '').replace(',', ''))
    except (ValueError, TypeError):
        return None


# ── 增量"仅缺字段才拉"的判定（批16-a）──

EM_DEEP_WINDOW = 8   # 只看本次要写的最近 8 个报告期（≈2 年）；见 _em_sheets_needed
# 判据字段清单：顺序即两张表的产物 —— [0]=东财利润表填的，[1]=东财现金流量表填的。
# 这是**单一来源**：`get_deep_field_dates(codes, EM_DEEP_FIELDS)` 用它决定查哪几列，
# `_em_sheets_needed` 用它决定判哪几列。新增深度字段时改这一行就够（DAO 侧还要把列名
# 加进 `FinancialHistoryDAO.DEEP_FIELD_COLUMNS` 白名单，两处一致由用例守着）。
EM_DEEP_FIELDS = ("interest_coverage", "fcf")


def _em_sheets_needed(report_dates: list[str], filled: dict[str, set],
                      window: int = EM_DEEP_WINDOW) -> tuple[bool, bool]:
    """增量模式下这次还需不需要东财**利润表**与**现金流量表**两个 F10 接口。

    批15-b 把这两个接口激活之后（以前一直传裸代码、两个拉全失败且 except 静默），
    平日增量对每只 todo 股票都发 3 个请求：同花顺骨架 1 + 东财两张表 2。产线日志
    实测 todo 高峰期一天 737 只 → 2211 次请求里 1474 次是这两张表，而它们的产物
    （interest_coverage / fcf）多数早就填过了，重复拉只是白花配额。

    判据是"本次要写的最近 window 期里，有没有哪一期在库里还没有对应字段"
    （字段名取自 `EM_DEEP_FIELDS`，与 DAO 查询用的是同一份清单）：
    - **只看最近 window 期**：产线只读实测 interest_coverage 在 2017 年及以前
      覆盖只有 12.4%（东财不供那么老的利息费用），银行/券商/保险 26 只**全历史
      为 0**——若不设窗口，"有一期缺就拉"会变成"永远都拉"，开关等于没装。
    - **新报告期自动算缺**：库里没有这一期 → 需要拉（这正是每日增量想要的效果）。
    - **骨架没出数就不拉**：records 为空时两张表的产物没人消费（旧写法照样发 2 个
      请求，返回值被丢弃）。
    跳过是安全的：`FinancialHistoryDAO.batch_save` 逐列 ``COALESCE``，采集器不提供
    的字段保持原值，不会因为这次没拉就把已填的 interest_coverage/fcf 抹成 NULL。
    周六 `force_full` 不走这里——全量重采本来就是修老数据的手段。
    """
    # Hermes H3（2026-11-05）小建议①：window<=0 原先退化成"全历史参与判定"。
    # 全历史里一定有空期（2017 年及以前 ic 覆盖只有 12.4%），于是退化成"每天都拉"，
    # 开关正好废在它要防的那个形状上。现在钳到最少 1 期：窗口只可能变小，不会被关成全量。
    recent = sorted(set(report_dates), reverse=True)[:max(1, int(window))]
    if not recent:
        return False, False
    ps_field, cf_field = EM_DEEP_FIELDS     # 顺序错/长度错在这里就炸，不靠下标蒙
    return (any(d not in (filled.get(ps_field) or set()) for d in recent),
            any(d not in (filled.get(cf_field) or set()) for d in recent))


# 进度表任务名：增量"同一报告期拉过就冷却"的标记（母方 2026-11-05 EM 冷却裁定）。
# 与 financial_extra / financial_full 等回填任务分开，互不影响各自的目标集。
EM_DEEP_TASK = "em_deep_gap"


def _mark_deep_progress(dao, code: str, records: list[dict],
                        filled: dict[str, set], fetch_failed: bool) -> str:
    """把"这次拉完深度字段还缺不缺"记进进度表，返回记录的 status。

    为什么必须有冷却（批19-a 取证）：东财利润表的 ``INTEREST_EXPENSE`` 对
    **非金融股恒为 NaN**（产线实测 605259 0/31 期、000983 0/108 期），所以
    ``op / abs(ie)`` 这句算不出 ic，拉多少次都一样。19-a 把"近 8 期缺字段"
    纳入 todo 之后，771 只候选会**全部**入选（实测 0 → 771），不冷却就是
    每天 2313 个白请求，且缺口永不闭合。

    status 语义（与 ``backfill_progress`` 既有口径一致）：
    - ``partial``：这次有请求失败 → 不冷却，明天重试（网络问题不是"上游没有"）；
    - ``no_data``：请求成功但字段仍缺 → 冷却到**新报告期**出现为止；
    - ``done``：近窗口字段补齐。
    ``covered_report_date`` 取本次写到的最新报告期，新期一到自动重新入选。
    """
    got = {f: set(filled.get(f) or ()) for f in EM_DEEP_FIELDS}
    for rec in records:
        for f in EM_DEEP_FIELDS:
            if rec.get(f) is not None:
                got[f].add(rec['report_date'])
    still_missing = any(_em_sheets_needed(
        [r['report_date'] for r in records], got))
    status = "partial" if fetch_failed else ("no_data" if still_missing else "done")
    dao.mark_backfill_done(
        EM_DEEP_TASK, code, len(records), status,
        covered_report_date=max(r['report_date'] for r in records))
    return status


def expected_latest_report(day=None) -> str:
    """按 A 股披露节奏返回"今天本应已披露的最新报告期"。

    Q1 04-30 / H1 08-31 / Q3 10-31 / 年报次年 04-30；在披露截止日前，
    不把"还没到披露日"当成数据陈旧。用于增量采集，避免季度末 800 只全量重拉。
    """
    from datetime import date
    d = day or date.today()
    if d >= date(d.year, 10, 31):
        return f"{d.year}-09-30"
    if d >= date(d.year, 8, 31):
        return f"{d.year}-06-30"
    if d >= date(d.year, 4, 30):
        return f"{d.year}-03-31"
    return f"{d.year - 1}-09-30"


def collect_historical_financial_data(all_stocks: list[dict],
                                      force_full: bool = False,
                                      incremental_days: int = 60,
                                      time_budget_sec: int = 7200) -> dict:
    """用AKShare逐只拉取历史财务数据，存入financial_history。

    all_stocks: 候选股列表（筛选过的）
    force_full: 为 True 时全量重新采集所有候选股（适合每周/数据修复）
    incremental_days: 保留兼容；陈旧判断已改用 expected_latest_report()
    （按披露截止日，避免季度末全量重拉）
    time_budget_sec: 单次采集时间预算；超过就停，剩余留到下一次（默认 2h）
    返回: {stock_code: True} 表示获取成功的股票
    """
    from datetime import datetime, timedelta
    from src.models.database import FinancialHistoryDAO
    import akshare as ak
    import pandas as pd

    dao = FinancialHistoryDAO()
    today = datetime.now()
    filled_all: dict[str, dict[str, set]] = {}
    stale_added = gap_added = gap_cooled = 0

    if force_full:
        todo = all_stocks
        logger.info("[历史财务] 强制全量采集模式")
    else:
        # 每日增量模式：没有历史数据、最新报告期过旧、或近窗口深层字段仍缺的股票
        codes = [s['code'] for s in all_stocks]
        latest_dates = dao.get_latest_report_dates(codes)
        # 批19-a：判"近 EM_DEEP_WINDOW 期缺不缺字段"要的两份集合都在这里一次
        # 批量取回（产线候选池 771 只，逐只查就是 771 次 SQL）。同一份 filled_all
        # 稍后直接喂给循环内的两张表开关，不再重复查一遍。
        filled_all = dao.get_deep_field_dates(codes, EM_DEEP_FIELDS)
        periods_all = dao.get_report_dates(codes)
        cooled = dao.get_backfill_marks(EM_DEEP_TASK, codes)
        expected = expected_latest_report(today.date())
        todo = []
        for s in all_stocks:
            code = s['code']
            latest = latest_dates.get(code)
            if not latest:
                stale_added += 1
                todo.append(s)
                continue
            # 2026-11-30：不再用"距今天数 >60"，改用"是否落后于本应披露的
            # 最新报告期"。否则 09-30 报告在 11-30 刚好 61 天，800 只全部重拉。
            if latest < expected:
                stale_added += 1
                todo.append(s)
                continue
            # 报告期够新，但近 8 期里 ic/fcf 还缺 → 也要拉。判据复用
            # _em_sheets_needed：与循环内"要不要发这两张表"是同一份逻辑，
            # 不会出现"入选了却两张表都跳过"的空转。
            if not any(_em_sheets_needed(periods_all.get(code, []),
                                         filled_all.get(code, {}))):
                continue
            mark = cooled.get(code)
            if (mark and mark['status'] in ('done', 'no_data')
                    and (mark['covered_report_date'] or '') >= latest):
                gap_cooled += 1
                continue
            gap_added += 1
            todo.append(s)
        logger.info(
            f"[历史财务] 增量入选：无历史/报告期过旧 {stale_added} 只、"
            f"近 {EM_DEEP_WINDOW} 期深层字段缺失 {gap_added} 只"
            f"（同一报告期已拉过、冷却跳过 {gap_cooled} 只）")

    if not todo:
        logger.info("[历史财务] 全部候选股已有近期历史数据，跳过")
        return {}

    logger.info(f"[历史财务] AKShare 逐只采集 {len(todo)} 只（全量={force_full}）...")
    collected = {}
    started = time.monotonic()
    # 增量判定要的"哪些报告期已经有东财深度字段"，上面已一次批量读好
    filled_map = {} if force_full else filled_all
    skipped_ps = skipped_cf = 0

    for idx, s in enumerate(todo):
        if (time_budget_sec and time_budget_sec > 0
                and time.monotonic() - started >= time_budget_sec):
            logger.warning(
                "[历史财务] 时间预算 %ss 用尽：已处理 %d/%d，剩余 %d 只留到下次",
                time_budget_sec, idx, len(todo), len(todo) - idx)
            break
        code = s['code']
        try:
            # 方法1：stock_financial_abstract_ths — 带净利率/负债率/毛利率的完整历史
            # （同花顺接口要的是裸 6 位代码，与下面两个东财 F10 接口不同形）
            try:
                df_abs = ak.stock_financial_abstract_ths(symbol=code)
            except Exception as e:  # noqa: BLE001 - 单源失败只降级不中断
                logger.warning(f"[历史财务] {code} 同花顺摘要失败: {e}")
                df_abs = None

            # 合并数据：以 financial_abstract 为骨架，补充深度字段
            records = []
            if df_abs is not None and not df_abs.empty:
                for _, row in df_abs.iterrows():
                    rpt_date = str(row.get('报告期', ''))[:10]
                    if not rpt_date:
                        continue
                    rec = {
                        'stock_code': code,
                        'report_date': rpt_date,
                        'roe': _parse_pct(row.get('净资产收益率')),
                        'gross_margin': _parse_pct(row.get('销售毛利率')),
                        'net_margin': _parse_pct(row.get('销售净利率')),
                        'ocf_per_share': safe_float(row.get('每股经营现金流'), nd=None),
                        'debt_ratio': _parse_pct(row.get('资产负债率')),
                        'eps': safe_float(row.get('基本每股收益'), nd=None),
                        'net_profit': safe_float(row.get('净利润')),
                    }
                    # 解析净利润（可能带"亿"）
                    np_val = row.get('净利润')
                    if np_val and isinstance(np_val, str):
                        if '亿' in np_val:
                            try:
                                rec['net_profit'] = float(np_val.replace('亿', '')) * 100_000_000
                            except (ValueError, TypeError):
                                pass
                    # 解析营收增长率和净利增长率
                    rec['revenue_growth'] = _parse_pct(row.get('营业总收入同比增长率'))
                    rec['profit_growth'] = _parse_pct(row.get('净利润同比增长率'))
                    # 解析营业总收入（完整值，来自financial_abstract）
                    rev = row.get('营业总收入')
                    if rev and isinstance(rev, str) and '亿' in rev:
                        try:
                            rec['total_operate_reve'] = float(rev.replace('亿', '')) * 100_000_000
                        except (ValueError, TypeError):
                            pass
                    records.append(rec)

            # 方法2/3：东财 F10 利润表 / 现金流量表（**批16-a：仅缺字段才拉**）
            #
            # 批15-b（U6 激活）：这两个接口的 symbol 形态是**带市场前缀**的
            # （akshare 签名默认 'SH600519'）。本仓一直传裸 6 位代码，产线实测
            # `TypeError: 'NoneType' object is not subscriptable`——两拉全失败，
            # 而 except 是静默的，于是"利息覆盖/总股本/FCF/每股经营现金流"这四段
            # 补充**从来没执行过**（2026-11-03 取证、母方裁定激活）。
            # 激活后用的是 em_f10_symbol(code)：SH600519 / SZ000001 / BJ920000
            # （北交所实测 41 期出数），失败记 warning——静默是这次能瞒这么久的原因。
            #
            # 批16-a：请求挪到 records 之后，先判"这次要写的报告期还缺不缺 ic/fcf"
            # （见 _em_sheets_needed）。放在 records 之后是必须的——判定要的期间
            # 集合来自骨架，骨架没出数时两张表的产物本来就没处消费。
            need_ps, need_cf = ((True, True) if force_full else _em_sheets_needed(
                [rec['report_date'] for rec in records], filled_map.get(code, {})))
            df_ps = df_cf = None
            ps_failed = cf_failed = False
            if need_ps:
                try:
                    df_ps = ak.stock_profit_sheet_by_report_em(
                        symbol=em_f10_symbol(code))
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"[历史财务] {code} 东财利润表失败: {e}")
                    df_ps = None
                    ps_failed = True
            else:
                skipped_ps += 1
            if need_cf:
                try:
                    df_cf = ak.stock_cash_flow_sheet_by_report_em(
                        symbol=em_f10_symbol(code))
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"[历史财务] {code} 东财现金流量表失败: {e}")
                    df_cf = None
                    cf_failed = True
            else:
                skipped_cf += 1

            # 从利润表补充利息费用/总股本/FCF
            if df_ps is not None and not df_ps.empty:
                ps_by_date = {}
                for _, row in df_ps.iterrows():
                    d = (str(row.get('REPORT_DATE', '')))[:10]
                    if d:
                        ps_by_date[d] = row
                for rec in records:
                    d = rec['report_date']
                    # U6（2026-11-03 复核成立）：只按**同一报告期**精确取数。
                    # 旧兜底是"同年任意一期"（且按 reverse=True 取年内最新），
                    # 于是 2024-09-30 三季报的**年初至今累计值**会盖进 2024-12-31
                    # 年报行或 2024-03-31 一季报行——利润表/现金流量表都是累计口径，
                    # 跨期即错值（total_operate_reve 还是无条件覆盖）。顺带：
                    # 那句 `A or (A and B)` 是恒等式，第二个条件永远不会单独起作用。
                    # 现在精确匹配不到就保持 NULL（fail-closed），不拿别的期间凑数。
                    row_ps = ps_by_date.get(d)
                    if row_ps is not None:
                        # 利息覆盖倍数 = 营业利润 / 利息费用
                        op = safe_float(row_ps.get('OPERATE_PROFIT'))
                        ie = safe_float(row_ps.get('INTEREST_EXPENSE'))
                        if op is not None and ie is not None and ie != 0:
                            rec['interest_coverage'] = round(op / abs(ie), 2)
                        rec['total_shares'] = safe_float(row_ps.get('TOTAL_SHARES'))
                        if rec.get('total_shares') is None:
                            # 利润表接口不可用时的兜底：总股本 = 净利润 / EPS
                            # （快照市值即用此口径倒推，与 V1 验算闸一致）
                            _np, _ep = rec.get('net_profit'), rec.get('eps')
                            if _np is not None and _ep is not None and _ep > 0:
                                rec['total_shares'] = _np / _ep
                        # 利润表净利润
                        ps_np = safe_float(row_ps.get('NETPROFIT'))
                        if ps_np is not None and rec.get('net_profit') is None:
                            rec['net_profit'] = ps_np
                        # 营收入（利润表更精确）
                        ps_rev = safe_float(row_ps.get('OPERATE_INCOME'))
                        if ps_rev is not None:
                            rec['total_operate_reve'] = ps_rev

            # 从现金流量表补充FCF
            if df_cf is not None and not df_cf.empty:
                cf_by_date = {}
                for _, row in df_cf.iterrows():
                    d = (str(row.get('REPORT_DATE', '')))[:10]
                    if d:
                        cf_by_date[d] = row
                for rec in records:
                    d = rec['report_date']
                    # U6（同上）：现金流量表也只按同报告期精确匹配，
                    # 09-30 的累计经营现金流不许盖进年报/一季报行。
                    row_cf = cf_by_date.get(d)
                    if row_cf is not None:
                        ocf = safe_float(row_cf.get('NETCASH_OPERATE'))
                        capex = safe_float(row_cf.get('NETCASH_INVEST'))
                        if ocf is not None and capex is not None:
                            rec['fcf'] = ocf + capex  # capex是负值
                        elif ocf is not None:
                            rec['fcf'] = ocf
                        # OCF/share 补充
                        cf_ocf = safe_float(row_cf.get('NETCASH_OPERATE'))
                        shares = rec.get('total_shares')
                        if cf_ocf is not None and shares and shares > 0:
                            ocfps = round(cf_ocf / shares, 4)
                            if rec.get('ocf_per_share') is None:
                                rec['ocf_per_share'] = ocfps

            # C2.5: AKShare 利润表/现金流 API 挂掉时，用东财 datacenter 补 roic/fcf
            if records:
                has_gap = any(
                    r.get('fcf') is None or r.get('roic') is None
                    or r.get('notice_date') is None or r.get('total_shares') is None
                    for r in records)
                if has_gap:
                    try:
                        em_data = _fetch_eastmoney_roic_fcf(code)
                        if em_data:
                            filled = 0
                            for rec in records:
                                rpt = rec['report_date']
                                if rpt in em_data:
                                    em = em_data[rpt]
                                    if rec.get('fcf') is None and em.get('fcf') is not None:
                                        rec['fcf'] = em['fcf']
                                        filled += 1
                                    if rec.get('roic') is None and em.get('roic') is not None:
                                        rec['roic'] = em['roic']
                                        filled += 1
                                    if rec.get('notice_date') is None and em.get('notice_date'):
                                        rec['notice_date'] = em['notice_date']
                                        filled += 1
                                    if rec.get('total_shares') is None and em.get('total_share') is not None:
                                        rec['total_shares'] = em['total_share']
                                        filled += 1
                            if filled:
                                logger.info(f"[C2.5] {code}: 东财补 roic/fcf {filled} 项")
                    except Exception as e:
                        logger.debug(f"[C2.5] {code} 东财兜底失败: {e}")

            # P0-3: 东财 F10 资产负债表（现金/有息负债/商誉/总资产/净资产）
            try:
                from src.collector.balance_sheet_fetcher import fetch_balance_sheet_annual
                bs = fetch_balance_sheet_annual(code)
                if bs:
                    filled = 0
                    for rec in records:
                        rpt = rec['report_date']
                        b = bs.get(rpt)
                        if not b:
                            continue
                        for k in ('cash', 'interest_bearing_debt', 'goodwill',
                                  'total_assets', 'total_equity'):
                            if rec.get(k) is None and b.get(k) is not None:
                                rec[k] = b[k]
                                filled += 1
                    if filled:
                        logger.info(f"[P0-3] {code}: 资产负债表补 {filled} 项")
            except Exception as e:
                logger.debug(f"[P0-3] {code} 资产负债表失败: {e}")

            # P0-4: 东财 F10 现金流量表（capex / 经营现金流净额）
            try:
                from src.collector.cashflow_fetcher import fetch_cash_flow_annual
                cf = fetch_cash_flow_annual(code)
                if cf:
                    filled = 0
                    for rec in records:
                        c = cf.get(rec['report_date'])
                        if not c:
                            continue
                        for k in ('capex', 'net_operate_cashflow'):
                            if rec.get(k) is None and c.get(k) is not None:
                                rec[k] = c[k]
                                filled += 1
                    if filled:
                        logger.info(f"[P0-4] {code}: 现金流补 {filled} 项")
            except Exception as e:
                logger.debug(f"[P0-4] {code} 现金流失败: {e}")

            if records:
                # 简化：去重（同一个报告期只留一个）
                seen_dates = set()
                deduped = []
                for rec in sorted(records, key=lambda x: x['report_date'], reverse=True):
                    d = rec['report_date']
                    if d not in seen_dates:
                        seen_dates.add(d)
                        deduped.append(rec)

                dao.batch_save(deduped)
                collected[code] = True
                logger.info(f"[历史] {code} {s.get('name','')}: {len(deduped)} 期")
                # 冷却标记：这次拉完还缺不缺（见 _mark_deep_progress）。
                # 骨架没出数时不标记——那是"这次没取到"，不是"上游没有"，明天该重试。
                _mark_deep_progress(dao, code, deduped, filled_map.get(code, {}),
                                    ps_failed or cf_failed)
            else:
                logger.warning(f"[历史] {code}: 无数据")

        except Exception as e:
            logger.warning(f"[历史] {code} 异常: {e}")

        time.sleep(0.3)  # AKShare 防限流

    if not force_full:
        # 这行是批16-a 的效果证据：没有它，"省了多少请求"只能靠推断。
        logger.info(
            f"[历史财务] 增量省请求：跳过东财利润表 {skipped_ps} 只、"
            f"现金流量表 {skipped_cf} 只（判定窗口=近 {EM_DEEP_WINDOW} 期，"
            f"共少发 {skipped_ps + skipped_cf} 个请求）")
    logger.info(f"[历史财务] AKShare 完成: {len(collected)} 只")
    return collected


def rebuild_financial_summaries(stocks: list[dict] | None):
    """从 financial_history 重建 financial_summary 表（5年 + 10年均值）。

    `stocks` 传列表时**只**重建其中列出的代码；传 `None` 才是全量重建。
    审计 N20：旧实现收下 `stocks` 却从不使用，钉选 1 只票（onboard.py）
    也会重写全市场数千条 summary，而该调用跑在 `onboard_stock_async` 的
    请求线程里，与后台回填抢 SQLite 写锁。
    """
    from src.models.database import FinancialHistoryDAO, FinancialSummaryDAO

    fh_dao = FinancialHistoryDAO()
    fs_dao = FinancialSummaryDAO()
    if stocks is None:
        annual = fh_dao.get_all_annual()  # >= 2016, 覆盖10年
    else:
        codes = [s.get('code') for s in stocks if s.get('code')]
        if not codes:
            logger.info("[财务汇总] 无待重建代码，跳过")
            return
        annual = fh_dao.get_annual_by_codes(codes)

    # 按股票代码分组
    by_code = defaultdict(list)
    for r in annual:
        by_code[r['stock_code']].append(r)

    def _avg(vals: list) -> float | None:
        vals = [v for v in vals if v is not None]
        return sum(vals) / len(vals) if vals else None

    def _std(vals: list) -> float | None:
        """标准差 — 衡量波动性"""
        vals = [v for v in vals if v is not None]
        if len(vals) < 2:
            return None
        mean = sum(vals) / len(vals)
        var = sum((v - mean) ** 2 for v in vals) / len(vals)
        return var ** 0.5

    count = 0
    for code, reports in by_code.items():
        if len(reports) < 2:
            continue
        reports.sort(key=lambda x: x['report_date'])

        # ── 5年窗口（最近5份年报）──
        last5 = reports[-5:] if len(reports) >= 5 else reports
        roe_vals_5 = [r['roe'] for r in last5 if r['roe'] is not None]
        gm_vals_5 = [r['gross_margin'] for r in last5 if r['gross_margin'] is not None]
        nm_vals_5 = [r['net_margin'] for r in last5 if r['net_margin'] is not None]
        intcov_vals_5 = [r['interest_coverage'] for r in last5 if r.get('interest_coverage') is not None]
        fcf_vals_5 = [r['fcf'] for r in last5 if r.get('fcf') is not None and r['report_type'] == 'A']
        shares_vals_5 = [r['total_shares'] for r in last5 if r.get('total_shares') is not None]
        ocf_vals_5 = [r['ocf_per_share'] for r in last5 if r['ocf_per_share'] is not None]
        roic_vals_5 = [r['roic'] for r in last5 if r.get('roic') is not None]

        # OCF/NI 精确门分子/分母（N5①，2026-10-29）：同窗配对——只取同时有
        # 经营现金流净额（元）与净利（元）的年份，共同年份 <3 不产出（宁缺勿错：
        # 分子分母必须同一报告期窗口，比值才无量纲）。不用 ocf_per_share×
        # total_shares 反推——上游 total_shares 当前值盖历史年份，会引入静默误差。
        paired = [(r['net_operate_cashflow'], r['net_profit'])
                  for r in last5
                  if r.get('net_operate_cashflow') is not None
                  and r.get('net_profit') is not None]
        if len(paired) >= 3:
            ocf_5y_sum = round(sum(p[0] for p in paired), 2)
            net_profit_5y_sum = round(sum(p[1] for p in paired), 2)
        else:
            ocf_5y_sum = None
            net_profit_5y_sum = None

        # ── 10年窗口 ──
        last10 = reports[-10:] if len(reports) >= 10 else reports
        roe_vals_10 = [r['roe'] for r in last10 if r['roe'] is not None]
        nm_vals_10 = [r['net_margin'] for r in last10 if r['net_margin'] is not None]
        intcov_vals_10 = [r['interest_coverage'] for r in last10 if r.get('interest_coverage') is not None]
        fcf_vals_10 = [r['fcf'] for r in last10 if r.get('fcf') is not None and r['report_type'] == 'A']
        shares_vals_10 = [r['total_shares'] for r in last10 if r.get('total_shares') is not None]
        roic_vals_10 = [r['roic'] for r in last10 if r.get('roic') is not None]

        # ROE 波动性（10年标准差，越小越稳）
        roe_volatility = _std(roe_vals_10)

        # ROE 5年→10年趋势差（正值=改善；任一侧缺失则 None，不拿 0 冒充）
        roe_5y_avg = _avg(roe_vals_5)
        roe_10y_avg = _avg(roe_vals_10)
        roe_improvement = (round(roe_5y_avg - roe_10y_avg, 2)
                           if roe_5y_avg is not None and roe_10y_avg is not None
                           else None)
        # S4：ROE 5 年为空时写可解释原因，不把空值转 0。
        from src.data_gaps import roe_unavailable_reason
        roe_reason = roe_unavailable_reason(
            roe_5y_avg, roe_10y_avg, len(roe_vals_5))

        # FCF 一致性：10年中多少年年报FCF为正
        fcf_vals_10_annual = [r['fcf'] for r in reports if r.get('fcf') is not None and r['report_type'] == 'A']
        fcf_positive_years_10 = sum(1 for v in fcf_vals_10_annual if v and v > 0) if fcf_vals_10_annual else 0

        # OCF趋势
        ocf_latest = ocf_vals_5[-1] if ocf_vals_5 else None
        ocf_positive = sum(1 for v in ocf_vals_5 if v and v > 0) if ocf_vals_5 else 0
        ocf_trend = 0
        if len(ocf_vals_5) >= 3:
            last3 = ocf_vals_5[-3:]
            if last3[-1] > last3[0] and last3[-1] > last3[1]:
                ocf_trend = 1
            elif last3[-1] < last3[0] and last3[-1] < last3[1]:
                ocf_trend = -1

        # 股本稀释率
        # shares_vals_* 跟随 reports 的 report_date **升序**（见上方 reports.sort），
        # 故 [0] 是最早、[-1] 是最新；取反会让扩股算出负数、回购算出正数，门规 9 双向失效
        share_dilution_5y = None
        if len(shares_vals_5) >= 2:
            earliest = shares_vals_5[0]
            latest = shares_vals_5[-1]
            if earliest and earliest > 0:
                share_dilution_5y = round((latest - earliest) / earliest * 100, 2)
        share_dilution_10y = None
        if len(shares_vals_10) >= 2:
            earliest = shares_vals_10[0]
            latest = shares_vals_10[-1]
            if earliest and earliest > 0:
                share_dilution_10y = round((latest - earliest) / earliest * 100, 2)

        gm_5 = _avg(gm_vals_5)
        nm_5 = _avg(nm_vals_5)
        intcov_5 = _avg(intcov_vals_5)
        roic_5 = _avg(roic_vals_5)
        nm_10 = _avg(nm_vals_10)
        intcov_10 = _avg(intcov_vals_10)
        roic_10 = _avg(roic_vals_10)

        fs_dao.save(code, {
            # 5年字段（不变；0 是有效值，只有 None 才写 NULL）
            'roe_5y_avg': round(roe_5y_avg, 2) if roe_5y_avg is not None else None,
            'roe_5y_count': len(roe_vals_5),
            'gross_margin_5y_avg': round(gm_5, 2) if gm_5 is not None else None,
            'net_margin_5y_avg': round(nm_5, 2) if nm_5 is not None else None,
            'ocf_5y_trend': ocf_trend,
            'ocf_latest': ocf_latest,
            'ocf_positive_years': ocf_positive,
            'debt_ratio_latest': reports[-1].get('debt_ratio') if reports else None,
            # N5①：同窗 5 年累计（元），与 ocf_5y_sum 配对产出；不足 3 个共同年份为 NULL
            'net_profit_5y_sum': net_profit_5y_sum,
            'ocf_5y_sum': ocf_5y_sum,
            'intcov_5y_avg': round(intcov_5, 2) if intcov_5 is not None else None,
            'fcf_5y_sum': round(sum(fcf_vals_5), 2) if fcf_vals_5 else None,
            'share_dilution_5y': share_dilution_5y,
            'roic_5y_avg': round(roic_5, 2) if roic_5 is not None else None,

            # 10年新增字段
            'roe_10y_avg': round(roe_10y_avg, 2) if roe_10y_avg is not None else None,
            'net_margin_10y_avg': round(nm_10, 2) if nm_10 is not None else None,
            'intcov_10y_avg': round(intcov_10, 2) if intcov_10 is not None else None,
            'fcf_10y_sum': round(sum(fcf_vals_10), 2) if fcf_vals_10 else None,
            'share_dilution_10y': share_dilution_10y,
            'fcf_positive_years_10': fcf_positive_years_10,
            'roe_volatility': round(roe_volatility, 2) if roe_volatility is not None else None,
            'roe_improvement': roe_improvement,
            'roic_10y_avg': round(roic_10, 2) if roic_10 is not None else None,
            'roe_unavailable_reason': roe_reason,

            'data_years': f"{reports[0]['report_date'][:4]}-{reports[-1]['report_date'][:4]}" if reports else None,
        })
        count += 1

    logger.info(f"[财务汇总] 重建完成: {count} 只")


# ── 采集流水线 ──

def run_collect_pipeline(config: dict) -> list[dict]:
    """采集大盘指数 + 全A股行情 + 初筛 + 财务补充，返回候选股列表。"""
    from src.models.database import MarketIndexDAO

    indices = fetch_market_index()
    if indices:
        MarketIndexDAO().save(indices)
        for i in indices:
            logger.info(f"  {i['index_name']}: {i['current_value']}")

    records = fetch_all_stocks_basic()
    if not records:
        return []

    # 当日全市场收盘覆盖层（F2，2026-10-30）：market_state 的广度/波动率/流动性
    # 需要当日全市场样本，而 kline 增量只写观察池+Top25（产线实测 21 只/日）。
    # 腾讯批查本来就把全市场行情拿在手里，顺手落 daily_close（raw 口径），
    # 成本一次批量写；失败只降级（向量退化为 kline 样本，不阻断流水线）。
    try:
        from src.models.database import DailyCloseDAO
        saved = DailyCloseDAO().upsert_batch(
            records, now_cn().strftime("%Y-%m-%d"))
        logger.info(f"[daily_close] 当日全市场收盘落库 {saved} 只")
    except Exception as e:
        logger.warning(f"[daily_close] 落库失败（market_state 覆盖层降级）: {e}")

    candidates = pre_filter_stocks(records, config)
    if not candidates:
        return []

    # 年报分红数据：为空/过期时每周最多刷一次；失败只告警，不阻断选股
    try:
        from src.collector.dividend_fetcher import ensure_dividend_data
        ensure_dividend_data(config)
    except Exception as e:
        logger.warning(f"[股息] 数据准备失败: {e}")

    enrich_financial_data(candidates)

    # 真实股息：DB 读，不联网；缺失保持 None（红利策略 fail-closed）
    try:
        from src.collector.dividend_fetcher import attach_dividends
        attach_dividends(candidates)
    except Exception as e:
        logger.warning(f"[股息] 挂载失败（红利策略将 fail-closed）: {e}")
    return candidates


def fetch_trade_calendar() -> list[str]:
    """拉取全市场交易日历（历史+未来，升序 ISO 日期，仅交易日）。

    源：新浪 `tool_trade_date_hist_sina`（akshare 中唯一覆盖未来交易日的
    接口；交易所年度休市安排发布后源才会延长，如 2027 年安排约 2026-12
    才公布——源未覆盖的日期不臆造）。

    失败返回 []（调用方 fail-closed：不写任何未来行）。
    """
    from datetime import date
    try:
        df = ak.tool_trade_date_hist_sina()
    except Exception as e:
        logger.warning(f"[交易日历] 拉取失败: {e}")
        return []
    if df is None or df.empty:
        return []
    col = "trade_date" if "trade_date" in df.columns else df.columns[0]
    out = set()
    for x in df[col]:
        s = str(x)[:10]
        try:
            date.fromisoformat(s)
        except ValueError:
            continue
        out.add(s)
    return sorted(out)


def fetch_index_kline(index_code: str, limit: int = 250) -> list[dict]:
    """拉取大盘指数日K线（实时，不缓存）。

    index_code: sh000001 / sz399001 等
    返回格式与 fetch_kline_data 一致（trade_date/open/close/high/low/volume/amount）
    """
    from datetime import datetime, timedelta
    now = now_cn()
    start = now - timedelta(days=limit + 60)  # 多拉一些应对节假日
    start_str = start.strftime("%Y%m%d")
    end_str = now.strftime("%Y%m%d")
    try:
        df = ak.stock_zh_index_daily(symbol=index_code)
    except Exception as e:
        logger.warning(f"[指数K线] 拉取失败 {index_code}: {e}")
        return []
    if df is None or df.empty:
        return []
    records = []
    for _, row in df.iterrows():
        records.append({
            "trade_date": str(row.get("date", row.name))[:10],
            "open": float(row["open"]) if pd.notna(row.get("open")) else None,
            "close": float(row["close"]) if pd.notna(row.get("close")) else None,
            "high": float(row["high"]) if pd.notna(row.get("high")) else None,
            "low": float(row["low"]) if pd.notna(row.get("low")) else None,
            "volume": float(row["volume"]) if pd.notna(row.get("volume")) else 0,
            "amount": None,
            "turnover": None,
        })
    # 按日期升序，截取最近 limit 条
    records.sort(key=lambda x: x["trade_date"])
    return records[-limit:] if len(records) > limit else records


def fetch_index_kline_em(index_code: str, limit: int = 6000) -> list[dict]:
    """拉取指数日线（东方财富），用于需要最新数据的中证红利等指数。

    新浪的 stock_zh_index_daily 对 sh000922 只更新到 2019 年，不能用于
    当前信号验证；东财接口覆盖到最近交易日。返回格式与 fetch_index_kline 一致。
    """
    try:
        df = ak.stock_zh_index_daily_em(symbol=index_code)
    except Exception as e:
        logger.warning(f"[指数K线-EM] 拉取失败 {index_code}: {e}")
        return []
    if df is None or df.empty:
        return []
    records = []
    for _, row in df.iterrows():
        date = str(row.get("date", row.name))[:10]
        close = safe_float(row.get("close"))
        if not date or close is None or close <= 0:
            continue
        records.append({
            "trade_date": date,
            "open": safe_float(row.get("open")),
            "close": close,
            "high": safe_float(row.get("high")),
            "low": safe_float(row.get("low")),
            "volume": safe_float(row.get("volume")) or 0,
            "amount": safe_float(row.get("amount")),
            "turnover": None,
        })
    records.sort(key=lambda x: x["trade_date"])
    return records[-limit:] if len(records) > limit else records


def fetch_index_kline_tx(index_code: str, limit: int = 6000) -> list[dict]:
    """拉取指数日线（腾讯），东财/新浪都拿不到最新交易日时的第三兜底。

    2026-12-05 实测：东财 `push2his` 连接被重置、新浪 sh000922 停在 11-30，
    而腾讯 `stock_zh_index_daily_tx` 已有 12-01..12-04。腾讯只给 amount、
    没有 volume，这里 volume 记 0（benchmark_daily 只落 close，不伪造成交量）。
    返回格式与 fetch_index_kline 一致。
    """
    try:
        df = ak.stock_zh_index_daily_tx(symbol=index_code)
    except Exception as e:
        logger.warning(f"[指数K线-TX] 拉取失败 {index_code}: {e}")
        return []
    if df is None or df.empty:
        return []
    records = []
    for _, row in df.iterrows():
        trade_date = str(row.get("date", row.name))[:10]
        close = safe_float(row.get("close"))
        if not trade_date or close is None or close <= 0:
            continue
        records.append({
            "trade_date": trade_date,
            "open": safe_float(row.get("open")),
            "close": close,
            "high": safe_float(row.get("high")),
            "low": safe_float(row.get("low")),
            "volume": 0,
            "amount": safe_float(row.get("amount")),
            "turnover": None,
        })
    records.sort(key=lambda x: x["trade_date"])
    return records[-limit:] if len(records) > limit else records


def fetch_kline_data(code: str, start_date: str | None = None,
                     adjust: str = "qfq") -> list[dict]:
    """拉取单只股票的日K线数据。

    参数：
    - code: 6位股票代码
    - start_date: 起始日期（YYYY-MM-DD），None 则拉最近1年
    - adjust: 复权类型，qfq=前复权（默认）

    返回：[{"trade_date", "open", "close", "high", "low", "volume", "amount", "turnover"}, ...]
    adjust="qfq"（写库默认口径）时额外带 ``close_raw``/``close_adj``——三列模型
    （U9-A，2026-10-29）：双拉 不复权+后复权 经 merge_price_model 合流，
    两源全链失败返回 []（不写单列残行）。

    数据源优先级：东方财富（stock_zh_a_hist）→ 腾讯（stock_zh_a_hist_tx）备用。
    push2his.eastmoney.com 域名在某些网络环境下可能被封禁，腾讯数据源作为兜底。
    """
    from datetime import datetime, timedelta

    # 计算日期范围
    now = now_cn()
    if start_date is None:
        start = now - timedelta(days=365)
    else:
        start = datetime.strptime(start_date, "%Y-%m-%d")
    start_str = start.strftime("%Y%m%d")
    end_str = now.strftime("%Y%m%d")

    # 回退链集中在 src.data_source_policy；这里不再按市场写 if。
    sources = kline_chain(code, adjust)
    if adjust == "qfq":
        # U9 方案 A（Issue #9，2026-10-29 用户拍板）：qfq 是写库默认口径，
        # 增量行必须带三列——双拉 不复权+后复权 走 merge_price_model（与 Sina
        # 全量回填同一合流模型），close 由 hfq×scale 推导 = 锚点日正数前复权，
        # 天然满足 §9.1 契约（B3 实证增量行缺 raw/adj 会把当日 coverage 压到
        # 质量门阈值边缘）。任一源全链失败返回 []——宁可不增量，不写单列残行。
        for source in sources:
            try:
                if source == "em":
                    records = _fetch_kline_full_model_em(code, start_str, end_str)
                elif source == "tx":
                    records = _fetch_kline_full_model_tx(code, start_str, end_str)
                elif source == "sina":
                    records = _fetch_kline_full_model_sina_bj(
                        code, start_str, end_str)
                else:
                    continue
            except SourceUnsupportedError as e:
                logger.info("[K线] %s 结构不支持 %s，跳过：%s", source, code, e)
                continue
            if records:
                return records
            logger.info("[K线] %s 三列双拉失败 %s，回退下一源", source, code)
        return []

    # 非 qfq 的明确口径调用（研究/工具侧，不写库）：保持单拉，不擅自改口径
    for source in sources:
        try:
            if source == "em":
                records = _fetch_kline_em(code, start_str, end_str, adjust)
            elif source == "tx":
                records = _fetch_kline_tx(
                    code, start_str, end_str, adjust=adjust)
            elif source == "sina":
                records = _fetch_kline_sina(
                    code, start_str, end_str, adjust)
            else:
                continue
        except SourceUnsupportedError as e:
            logger.info("[K线] %s 结构不支持 %s，跳过：%s", source, code, e)
            continue
        if records:
            return records
        logger.info("[K线] %s 无数据 %s，回退下一源", source, code)
    return []


def _fetch_kline_em(code: str, start_str: str, end_str: str,
                    adjust: str) -> list[dict]:
    """东方财富数据源拉取日K。

    `symbol` 传**裸 6 位代码**：akshare 自己按 `market_code = 1 if symbol.startswith("6")
    else 0` 拼 secid（1.20.1 源码 `stock/quote/stock_hist_em.py`），所以北交所 920xxx
    天然落到 `0.920000` —— 正是实测有 1,417 根日线的那个 secid。
    （旧实现传的是 `_code_to_em(code)` 即 `600519.SH`，会让 akshare 拼出
    `1.600519.SH`；那种写法对沪深是否曾被东财容忍，我今天被 push2his 限流挡死
    无法实测，见交付帖的待验证项——但**它对 BJ 一定不成立**，且裸代码是 akshare
    文档签名里的正解。）
    """
    bare = (code or "").strip()
    try:
        df = ak.stock_zh_a_hist(
            symbol=bare, period="daily",
            start_date=start_str, end_date=end_str, adjust=adjust
        )
    except Exception as e:
        logger.warning(f"[K线] 东方财富拉取失败 {code}: {e}")
        return []

    if df is None or df.empty:
        return []

    records = []
    for _, row in df.iterrows():
        records.append({
            "trade_date": str(row["日期"])[:10],
            "open": float(row["开盘"]) if pd.notna(row["开盘"]) else None,
            "close": float(row["收盘"]) if pd.notna(row["收盘"]) else None,
            "high": float(row["最高"]) if pd.notna(row["最高"]) else None,
            "low": float(row["最低"]) if pd.notna(row["最低"]) else None,
            "volume": float(row["成交量"]) if pd.notna(row["成交量"]) else None,
            "amount": float(row["成交额"]) if pd.notna(row["成交额"]) else None,
            "turnover": float(row["换手率"]) if pd.notna(row["换手率"]) else None,
        })
    return records


def _fetch_kline_tx(code: str, start_str: str, end_str: str,
                    adjust: str = "qfq") -> list[dict]:
    """腾讯数据源拉取日K（备用，无成交量和换手率）

    adjust 透传给 akshare（Issue #9 T1/N6-②）：EM 失败回退时必须保持
    与 EM qfq 同一口径，不能静默丢参写入不复权价。
    """
    # 腾讯 K 线供不了北交所，两条证据都在（批12-a）：
    # ① 实测 `web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=bj920000,day,...`
    #    返回 data 里 **0 根**（同接口 sh600519 给 20 根）；
    # ② akshare 1.20.1 的 `_normalize_tx_symbol` 只认 430/440/830/831/832/833/839
    #    这几个旧号段，**920 号段会被原样丢掉前缀**。
    # 所以这里不返回 []（那会被上层当成"这只票没数据"），而是显式抛能力边界。
    if market_of(code) == 'BJ':
        raise SourceUnsupportedError(
            f"腾讯 K 线源不支持北交所代码 {code}（实测 bj 前缀 0 根）")
    tx_code = sina_symbol(code)
    try:
        df = ak.stock_zh_a_hist_tx(
            symbol=tx_code, start_date=start_str, end_date=end_str,
            adjust=adjust,
        )
    except Exception as e:
        logger.warning(f"[K线] 腾讯拉取失败 {code}: {e}")
        return []

    if df is None or df.empty:
        return []

    records = []
    for _, row in df.iterrows():
        records.append({
            "trade_date": str(row["date"])[:10],
            "open": float(row["open"]) if pd.notna(row["open"]) else None,
            "close": float(row["close"]) if pd.notna(row["close"]) else None,
            "high": float(row["high"]) if pd.notna(row["high"]) else None,
            "low": float(row["low"]) if pd.notna(row["low"]) else None,
            "volume": None,  # 腾讯数据源无成交量
            "amount": float(row["amount"]) if pd.notna(row["amount"]) else None,
            "turnover": None,  # 腾讯数据源无换手率
        })
    return records


def _fetch_kline_sina(code: str, start_str: str, end_str: str,
                      adjust: str) -> list[dict]:
    """新浪日线（北交所兜底，2026-12-05）。

    历史审计（批13-d）曾把“Sina 不支持北交所”当成能力边界，依据是 920305
    的 `JSONDecodeError`。2026-12-05 生产实测：`stock_zh_a_daily(symbol="bj920156")`
    正常返回 25 根到 12-04，920000/920001/920002/920003/920005/920008 同样有数；
    只有停牌/无数据的 920305 报错。因此这里按**单只代码**尝试，失败返回 []，
    不再把整个北交所判死。`--source sina` 的旧回填守卫仍保留，另行收敛。
    """
    try:
        df = ak.stock_zh_a_daily(
            symbol=sina_symbol(code), start_date=start_str,
            end_date=end_str, adjust=adjust)
    except Exception as e:
        logger.warning(f"[K线] 新浪拉取失败 {code} adjust={adjust or 'raw'}: {e}")
        return []
    if df is None or df.empty:
        return []
    records = []
    for _, row in df.iterrows():
        trade_date = str(row.get("date", row.name))[:10]
        close = safe_float(row.get("close"))
        if not trade_date or close is None or close <= 0:
            continue
        records.append({
            "trade_date": trade_date,
            "open": safe_float(row.get("open")),
            "close": close,
            "high": safe_float(row.get("high")),
            "low": safe_float(row.get("low")),
            # 2026-12-06 实测：库内 volume 是股（amount/volume≈close，
            # 如 002843 15.76≈16.24）；新浪 volume 同为股，直接写入，不 /100。
            "volume": safe_float(row.get("volume")),
            "amount": safe_float(row.get("amount")),
            "turnover": None,
            "shares": safe_float(row.get("outstanding_share")),
        })
    records.sort(key=lambda x: x["trade_date"])
    return records


def _fetch_kline_full_model_sina_bj(code: str, start_str: str,
                                    end_str: str) -> list[dict]:
    """北交所：新浪不复权 + 后复权双拉 → 三列价格模型。"""
    raw = _fetch_kline_sina(code, start_str, end_str, "")
    if not raw:
        return []
    adj = _fetch_kline_sina(code, start_str, end_str, "hfq")
    if not adj:
        return []
    return merge_price_model(raw, adj)


def _fetch_kline_full_model_em(code: str, start_str: str, end_str: str) -> list[dict]:
    """东财 不复权+后复权 双拉 → 三列模型（U9-A，Issue #9 方案 A）。

    任一拉取为空即返回 []（fail-closed：不写单列残行，由调用方决定回退）。
    """
    raw = _fetch_kline_em(code, start_str, end_str, "")
    if not raw:
        return []
    adj = _fetch_kline_em(code, start_str, end_str, "hfq")
    if not adj:
        return []
    return merge_price_model(raw, adj)


def _fetch_kline_full_model_tx(code: str, start_str: str, end_str: str) -> list[dict]:
    """腾讯 不复权+后复权 双拉 → 三列模型（U9-A：东财限流日的兜底链）。

    T1 之后 ``_fetch_kline_tx`` 透传 adjust，''/hfq 均为腾讯原生支持口径；
    volume/turnover 腾讯不供（merge 取 raw 侧 .get → NULL，与既有回退行为一致）。
    """
    raw = _fetch_kline_tx(code, start_str, end_str, adjust="")
    if not raw:
        return []
    adj = _fetch_kline_tx(code, start_str, end_str, adjust="hfq")
    if not adj:
        return []
    return merge_price_model(raw, adj)


# ── S8 行业分类（新浪 49 板块，stock_snapshot.sector 回填数据源）──

SINA_HY_URL = 'http://money.finance.sina.com.cn/q/view/newSinaHy.php'
SINA_NODE_URL = ('http://money.finance.sina.com.cn/quotes_service/api/json_v2.php/'
                 'Market_Center.getHQNodeData')
_SINA_HEADERS = {
    'User-Agent': ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/124.0 Safari/537.36'),
    'Referer': 'http://finance.sina.com.cn/',
}
SINA_PAGE_SLEEP = 0.6  # 页间节奏：实测背靠背连打会被新浪拖慢；0.6s 全量约 80s

_SINA_SESSION = None


def _sina_session():
    """惰性新浪 Session（TCP 连接复用 + 浏览器头）。"""
    global _SINA_SESSION
    if _SINA_SESSION is None:
        import requests
        _SINA_SESSION = requests.Session()
        _SINA_SESSION.headers.update(_SINA_HEADERS)
    return _SINA_SESSION


def _sina_get(url: str, timeout: int = 20):
    """新浪 GET：失败/非 200 返回 None。

    不用 curl_get：newSinaHy 实测裸 curl 15s 超时（RC28），requests 约 11s 可回；
    requests 栈与 S2/S3 同源，生产每日验证可达。
    """
    try:
        r = _sina_session().get(url, timeout=timeout)
        return r.text if r.status_code == 200 else None
    except Exception as e:
        logger.debug(f"[S8] GET 失败 {url}: {e}")
        return None


def _fetch_sector_map_impl() -> dict:
    """新浪直连：newSinaHy 取板块名单 -> getHQNodeData 按页取成分，
    返回 {6位代码: 中文板块名}。单板块响应坏仅跳过该板块（其余保留）。

    不走 akshare 封装：stock_sector_detail 实测每次固定约 5s（分页进度条），
    49 板块累计超出超时护栏。全量实测（Session + 0.6s 节奏）49 板块约 80s。
    """
    body = _sina_get(SINA_HY_URL, timeout=25)  # 名单接口慢，实测约 11s
    if not body or '=' not in body:
        raise RuntimeError('新浪行业名单响应异常')
    payload = json.loads(body.split('=', 1)[1].strip().rstrip(';').strip())
    out: dict = {}
    for label, val in payload.items():
        label = str(label).strip()
        parts = str(val).split(',')
        board = parts[1].strip() if len(parts) >= 2 else ''
        if not label or not board:
            continue
        for page in range(1, 61):  # 空页即停；60 页仅作兜底上限
            url = (f'{SINA_NODE_URL}?page={page}&num=100&sort=symbol'
                   f'&asc=1&node={label}')
            try:
                nb = _sina_get(url)
                rows = json.loads(nb) if nb else []
            except Exception as e:
                logger.warning(
                    f"[S8] 板块「{board}」第 {page} 页解析失败（跳过板块）: {e}")
                rows = []
            time.sleep(SINA_PAGE_SLEEP)
            if not isinstance(rows, list) or not rows:
                break
            for row in rows:
                code = str(row.get('code') or '').strip()
                if re.fullmatch(r'\d{6}', code):
                    out[code] = board
    return out


def _load_sector_cache() -> dict:
    """读取上次成功的行业映射（任何异常 -> {}）。"""
    try:
        with open(SECTOR_CACHE_FILE, encoding='utf-8') as f:
            data = json.load(f)
        m = data.get('map')
        return {str(k): str(v) for k, v in m.items()} if isinstance(m, dict) else {}
    except Exception:
        return {}


def _save_sector_cache(sector_map: dict):
    try:
        os.makedirs(os.path.dirname(SECTOR_CACHE_FILE), exist_ok=True)
        with open(SECTOR_CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump({'fetched': now_cn().strftime('%Y-%m-%d'), 'map': sector_map},
                      f, ensure_ascii=False)
    except Exception as e:
        logger.warning(f"[S8] 行业映射缓存写入失败: {e}")


def fetch_sector_map(timeout: int = 420) -> dict:
    """S8 行业分类（新浪 49 板块）：{6位代码: 行业名}，供 stock_snapshot.sector 回填。

    兜底链：新浪实时（daemon 线程超时护栏，防上游无超时接口挂死）
            -> 上次成功磁盘缓存 -> {}（调用方跳过回填，不清旧值）。
    """
    result: dict = {}
    errors: list = []

    def _run():
        nonlocal result
        try:
            result = _fetch_sector_map_impl()
        except Exception as e:
            errors.append(e)

    th = threading.Thread(target=_run, daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        errors.append(TimeoutError(f"新浪行业映射拉取超时 {timeout}s"))
    if not errors and result:
        if len(result) >= SECTOR_MAP_MIN:
            _save_sector_cache(result)
        else:
            logger.warning(
                f"[S8] 行业映射仅 {len(result)} 只（<{SECTOR_MAP_MIN}），不覆盖缓存")
        return result
    if not errors:
        errors.append(ValueError("上游返回空行业映射"))
    logger.warning(f"[S8] 新浪行业实时拉取失败（{errors[0]}），尝试磁盘缓存兜底")
    cached = _load_sector_cache()
    if cached:
        logger.warning(f"[S8] 使用磁盘行业缓存 {len(cached)} 只兜底")
    return cached


# ── S8-b 申万一级行业全量映射（批9-b，2026-10-29） ──────────────────────────
#
# 派工单点名的是 `stock_board_industry_name_em` / `stock_board_industry_cons_em`
# （东财行业板块）。在 nec 上立前实测（命令与输出见 Issue #9 交付帖）：
# - 该 akshare 封装在产线**直接失败**：`ConnectionError: ('Connection aborted.',
#   RemoteDisconnected('Remote end closed connection without response'))`，重跑仍失败；
#   手拼同样参数直连第一次 HTTP 200、随后同样断连——它不能作为"每天都能批量打"的源。
# - 而且它对到的"行业板块"有 **496 个、且分层**（名字带 Ⅱ/Ⅲ 后缀，如"航天装备Ⅱ/Ⅲ"），
#   逐板块取成分 = 496 次 HTTP，正好撞在 N10 修的"东财快速请求被限流"上。
# 因此本件改打**申万官方一级行业**（`sw_index_first_info` + `index_component_sw`）：
# 31 次请求、一次拿到全市场划分、行业名就是业界通用口径——既满足派工单的字面
# （"申万行业"），也比东财板块更满足目的（全量映射）。新浪 49 板块按派工单要求
# 继续作回退源。

SECTOR_SW_CACHE_FILE = os.path.join(
    os.path.dirname(__file__), '../../data/cache/sector_map_sw.json')
SW_SECTOR_MAP_MIN = 3000        # 一级行业应覆盖全市场；低于此判上游异常，不覆盖缓存
SW_CACHE_MAX_AGE_DAYS = 30      # 行业分类变动很慢：缓存够新就不打网络
SW_PAGE_SLEEP = 0.3             # 31 次请求之间的节奏（申万镜像无并发优待）


def _load_map_cache(path: str) -> tuple[dict, str | None]:
    """读行业映射缓存 -> (map, fetched 日期)；任何异常 -> ({}, None)。"""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        m = data.get('map')
        fetched = data.get('fetched')
        mapping = ({str(k): str(v) for k, v in m.items()}
                   if isinstance(m, dict) else {})
        return mapping, (str(fetched) if fetched else None)
    except Exception:
        return {}, None


def _save_map_cache(path: str, sector_map: dict) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'fetched': now_cn().strftime('%Y-%m-%d'), 'map': sector_map},
                      f, ensure_ascii=False)
    except Exception as e:
        logger.warning(f"[S8-b] 行业映射缓存写入失败: {e}")


def _cache_age_ok(fetched: str | None, max_age_days: int) -> bool:
    """缓存日期可解析且不晚于 `max_age_days` 前 -> True；坏日期一律 False（重新拉）。"""
    if not fetched:
        return False
    try:
        age = (now_cn().date() - datetime.strptime(fetched, '%Y-%m-%d').date()).days
    except (TypeError, ValueError):
        return False
    return 0 <= age <= max_age_days


def _guarded(impl, timeout: int) -> tuple[object, Exception | None]:
    """在 daemon 线程里跑 `impl`，最多等 `timeout` 秒 -> (结果或 None, 异常或 None)。

    上游镜像偶发不返回，必须有护栏才不会挂住调用方；超时后线程留在后台自生自灭
    （daemon），与 `fetch_sector_map` 的既有做法一致。这里**没有**顺手把新浪那条
    也改造过来：它在日管道路径上跑着，我不在扩图源这一件里改已上线路径的行为。
    """
    box: dict = {}

    def _run():
        try:
            box['result'] = impl()
        except Exception as e:            # noqa: BLE001 - 异常要交给调用方判定
            box['error'] = e

    th = threading.Thread(target=_run, daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        return None, TimeoutError(f"取数超时 {timeout}s（线程留在后台，不影响本进程）")
    if 'error' in box:
        return None, box['error']
    return box.get('result'), None


def _sw_first_industries() -> list[tuple[str, str]]:
    """申万一级行业 [(行业代码, 行业名称)]，如 ('801010', '农林牧渔')。"""
    df = ak.sw_index_first_info()
    cols = list(df.columns)
    code_col = next((c for c in cols if '行业代码' in str(c)), cols[0])
    name_col = next((c for c in cols if '行业名称' in str(c)), cols[1])
    out: list[tuple[str, str]] = []
    for rec in df.to_dict('records'):
        code = str(rec.get(code_col) or '').split('.')[0].strip()
        name = str(rec.get(name_col) or '').strip()
        if code and name:
            out.append((code, name))
    return out


def _sw_industry_members(code: str) -> list[str]:
    """某一级行业的成分股 6 位代码（申万成分表按 `证券代码` 给）。"""
    df = ak.index_component_sw(symbol=code)
    cols = list(df.columns)
    col = next((c for c in cols if '证券代码' in str(c) or str(c) == '代码'), None)
    if col is None:
        return []
    codes = []
    for value in df[col].tolist():
        text = str(value or '').strip()
        if re.fullmatch(r'\d{1,6}', text):     # 纯数字才认；None/空会被 zfill 成 '000000'
            codes.append(text.zfill(6))
    return codes


def _fetch_sw_sector_map_impl(sleep: float = SW_PAGE_SLEEP) -> tuple[dict, dict]:
    """逐行业取成分，建 {6位代码: 一级行业名} 全量映射。

    返回 `(map, stats)`。stats 带 `industries / per_industry / errors / duplicates`
    ——**部分失败要看得见**：某个行业成分拉不到只影响那些票留在 NULL，不静默当作
    "这只票没有行业"；行业划分本应互斥，若同一 code 落进两个行业则计数并保留先归入
    的那个（不静默改写，改写会让最后一次成功覆盖前一次，口径随抓取顺序漂移）。
    """
    industries = _sw_first_industries()
    out: dict = {}
    per: dict = {}
    errors: list = []
    duplicates = 0
    for code, name in industries:
        try:
            members = _sw_industry_members(code)
        except Exception as e:            # noqa: BLE001 - 单行业失败只记不抛
            logger.warning(f"[S8-b] 申万行业「{name}」({code}) 成分拉取失败，跳过: {e}")
            errors.append([name, f"{type(e).__name__}: {str(e)[:120]}"])
            time.sleep(sleep)
            continue
        if not members:
            logger.warning(f"[S8-b] 申万行业「{name}」({code}) 成分为空，跳过")
            errors.append([name, "空成分"])
        for member in members:
            if member in out:
                duplicates += 1
                continue
            out[member] = name
        per[name] = len(members)
        time.sleep(sleep)
    return out, {'industries': len(industries), 'per_industry': per,
                 'errors': errors, 'duplicates': duplicates}


def fetch_sw_sector_map(timeout: int = 900, force: bool = False,
                        sleep: float = SW_PAGE_SLEEP,
                        max_age_days: int = SW_CACHE_MAX_AGE_DAYS) -> dict:
    """S8-b 申万一级行业映射。返回 `{'map', 'source', 'stats'}`。

    兜底链与 S8 同构：**缓存够新直接用**（31 次慢请求不该天天打）-> 实时拉取
    （daemon 超时护栏）-> 上次成功的磁盘缓存 -> `{}`。
    实时结果规模低于 `SW_SECTOR_MAP_MIN` 时照常返回，但**不覆盖缓存**（防半截映射
    被后续运行当成"最新全量"）。
    """
    if not force:
        cached, fetched = _load_map_cache(SECTOR_SW_CACHE_FILE)
        if cached and _cache_age_ok(fetched, max_age_days):
            return {'map': cached, 'source': 'cache',
                    'stats': {'fetched': fetched, 'cached': True}}
    result, stats, error = {}, {}, None
    payload, err = _guarded(lambda: _fetch_sw_sector_map_impl(sleep=sleep), timeout)
    if err is not None:
        error = err
    elif payload:
        result, stats = payload
    if error is None and result:
        if len(result) >= SW_SECTOR_MAP_MIN:
            _save_map_cache(SECTOR_SW_CACHE_FILE, result)
        else:
            logger.warning(
                f"[S8-b] 申万映射仅 {len(result)} 只（<{SW_SECTOR_MAP_MIN}），不覆盖缓存")
        return {'map': result, 'source': 'live', 'stats': stats, 'error': None}
    if error is None:
        error = ValueError('申万行业镜像返回空映射')
    logger.warning(f"[S8-b] 申万行业实时拉取失败（{error}），尝试磁盘缓存兜底")
    cached, fetched = _load_map_cache(SECTOR_SW_CACHE_FILE)
    if cached:
        logger.warning(f"[S8-b] 使用申万行业磁盘缓存 {len(cached)} 只兜底")
    return {'map': cached, 'source': 'cache' if cached else 'empty',
            'stats': dict(stats, fetched=fetched),
            'error': f"{type(error).__name__}: {error}"}


def merge_sector_maps(primary: dict, fallback: dict) -> dict:
    """主映射优先、回退映射只补主映射没有的 code；两边都没有的 code **不进结果**。

    "不进结果"是关键：`backfill_sectors` 只碰 map 里的 code，所以未收录的新股
    保持 NULL——映射缺失不等于"无行业"，不拿猜值去覆盖空值。
    """
    out = dict(primary or {})
    for code, name in (fallback or {}).items():
        if code and name:
            out.setdefault(code, name)
    return out
