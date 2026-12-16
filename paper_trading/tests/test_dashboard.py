"""面板 import 门禁：dashboard.py 必须可导入（语法错误直接发版会导致 Pi 服务崩溃循环）。"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_dashboard_imports():
    import paper_trading.dashboard as d

    assert hasattr(d, "Handler") and hasattr(d, "main")
    assert "market-row" in d.PAGE
    # /api/quotes 仍在后端（P1 分时/未来用），但 P0 页面改用服务端展示价，
    # 不再让"价格实时、市值昨日"的半截数据同屏出现。
    import inspect as _inspect

    assert "/api/quotes" in _inspect.getsource(d.Handler.do_GET)
    assert "price_source" in d.PAGE
    assert "运行时刻" in d.PAGE and "/api/agent/runtime" in d.PAGE
    assert "/api/agent/schedule" not in d.PAGE  # 旧可编辑队列已从界面移除
    assert "写死" in d.PAGE and "16:30" in d.PAGE
    # T95 P0：曲线/今日卡接口与容器；设计规范要求无 emoji
    assert "perfchart" in d.PAGE and "/api/performance" in d.PAGE
    assert "/api/overview" in d.PAGE and "今日 / 系统" in d.PAGE
    assert 'id="tabs"' in d.PAGE and 'data-tab="trading"' in d.PAGE
    assert "/api/intents" in d.PAGE and "意图队列" in d.PAGE
    assert "运行健康" in d.PAGE and "最新计划与数据新鲜度" in d.PAGE
    assert "intradaychart" in d.PAGE and "/api/intraday" in d.PAGE
    assert "/api/export.csv?type=nav" in d.PAGE
    assert "/api/export.csv?type=positions" in d.PAGE
    assert "/api/benchmark" in d.PAGE and "沪深300" in d.PAGE
    assert "/api/sectors" in d.PAGE and "行业分布" in d.PAGE
    assert "成交记录" in d.PAGE and "/api/export.csv?type=fills" in d.PAGE
    assert "母项目契约" in d.PAGE and "/api/contract" in d.PAGE
    assert "AI 成绩" in d.PAGE and "/api/ai-scorecard" in d.PAGE
    assert "策略资金额度" in d.PAGE and "/api/strategy-allocations" in d.PAGE
    assert "运维巡检" in d.PAGE and "/api/ops-status" in d.PAGE
    assert "报告" in d.PAGE and "/api/report" in d.PAGE
    assert "逐日审计" in d.PAGE and "/api/audit" in d.PAGE
    assert "已实现" in d.PAGE
    assert "🔴" not in d.PAGE and "✅" not in d.PAGE


def test_entry_modules_import():
    """所有入口模块必须可导入（曾带着语法错误发版过）。"""
    import paper_trading.agent.loop
    import paper_trading.cli
    import paper_trading.main

    assert hasattr(paper_trading.cli, "main")
    assert hasattr(paper_trading.agent.loop, "AgentTrader")


def test_cond_tick_budget_uses_engine_config():
    """面板手动条件 tick 必须使用配置的 max_orders_per_day，不硬编码 8（2026-12-16）。"""
    import inspect

    import paper_trading.dashboard as d

    src = inspect.getsource(d.Handler.do_POST)
    assert "max_per_day=8" not in src
    assert 'max_per_day=int(eng.get("max_orders_per_day") or 8)' in src


def test_schemes_have_source():
    """Scheme 必带 source/allow_buy（cli scheme list 序列化依赖；缺失曾 500）。"""
    from paper_trading.strategy.schemes import all_schemes
    ss = all_schemes()
    assert set(ss) == {"mother", "general", "custom"} or set(ss) >= {"general", "custom"}
    for name, s in ss.items():
        assert s.source, name
        assert isinstance(s.allow_buy, bool), name


def test_models_endpoint_has_no_token_gate():
    """拉模型不得被口令门禁拦（用户抱怨点：重启后提示"必须保存 Key 才能拉"）。
    源码级锁定：/api/llm/models 分支内不得出现 _admin_ok / 403。"""
    import inspect

    import paper_trading.dashboard as d

    src = inspect.getsource(d.Handler.do_GET)
    start = src.index('u.path == "/api/llm/models"')
    seg = src[start:start + 700]
    seg = seg.split("elif u.path", 1)[0]
    assert "_admin_ok" not in seg
    assert "403" not in seg
    # 前端不得再有"先保存配置才能拉"的拦截
    assert "请先保存一次配置" not in d.PAGE
    assert '/api/llm/models"' in d.PAGE  # 直接拉，不带 token


@pytest.fixture
def cloud_panel(tmp_path):
    """真面板 + 已存云端 Key 的密钥文件（模拟"换浏览器/换地址后口令不在"）。"""
    import json as _json
    import threading
    import urllib.error
    import urllib.request
    from http.server import HTTPServer

    import paper_trading.dashboard as d
    from paper_trading.llm.secrets import save_provider

    sec = str(tmp_path / "s.json")
    save_provider({"preset": "glm",
                   "base_url": "https://open.bigmodel.cn/api/paas/v4",
                   "model": "glm-4.5-flash", "api_key": "sk-SAVED-KEY"}, sec)

    class _H(d.Handler):
        pass

    _H.data_db = str(tmp_path / "data.db")
    _H.account_db = str(tmp_path / "acct.db")
    _H.secrets_path = sec
    srv = HTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"

    def call(body):
        req = urllib.request.Request(base + "/api/llm/config",
                                     data=_json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, _json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, _json.loads(e.read().decode())

    yield base, call, sec
    srv.shutdown()
    srv.server_close()


def test_llm_config_model_only_needs_no_token(cloud_panel):
    """"换模型不用口令"：只改模型名直接保存成功，已存 Key 沿用。

    真实痛点：口令只存浏览器 localStorage，换浏览器/换访问地址就丢；
    旧逻辑连改个模型名都要口令 → 反复要求重输已保存的 Key。
    但免口令保存**不回传** admin_token：否则一次改模型就能拿到全部写权限。
    """
    _, call, sec = cloud_panel
    st, r = call({"preset": "glm", "base_url": "https://open.bigmodel.cn/api/paas/v4",
                  "model": "glm-5.3-flash", "api_key": ""})
    assert st == 200 and r["ok"] and r["model"] == "glm-5.3-flash"
    assert r["key_masked"] == "****-KEY"      # 已存 Key 没被洗掉（掩码只露末 4 位）
    assert "admin_token" not in r             # 未鉴权的保存不泄露写入口令


def test_llm_config_model_only_with_valid_token_returns_it(cloud_panel):
    """调用方本来就持有口令时，回传不增加权限（前端可继续刷新 localStorage）。"""
    import json as _json

    _, call, sec = cloud_panel
    tok = _json.loads(Path(sec).read_text(encoding="utf-8"))["admin_token"]
    st, r = call({"admin_token": tok, "preset": "glm",
                  "base_url": "https://open.bigmodel.cn/api/paas/v4",
                  "model": "glm-4.5-flash", "api_key": ""})
    assert st == 200 and r["ok"] and r["admin_token"] == tok


def test_llm_config_base_url_change_requires_token(cloud_panel, monkeypatch):
    """改接口地址（会把已存 Key 发出去的地方）必须口令或凭**已存** Key 接管。"""
    import paper_trading.llm as _llm

    def _bad(cfg):
        raise _llm.LLMError("HTTP 401：Key 无效")

    monkeypatch.setattr(_llm, "list_models", _bad)
    _, call, sec = cloud_panel
    st, r = call({"preset": "glm", "base_url": "https://evil.test/v1",
                  "model": "glm-5.3-flash", "api_key": ""})
    assert st == 403 and "口令" in r["error"]
    # 随便填一个 Key 不能接管；新 Key 必须先对新地址验证通过（这里故意失败）
    st2, r2 = call({"preset": "glm", "base_url": "https://evil.test/v1",
                    "model": "glm-5.3-flash", "api_key": "sk-ANY-KEY"})
    assert st2 == 403 and "口令" in r2["error"]
    import json as _json

    saved = _json.loads(Path(sec).read_text(encoding="utf-8"))
    assert saved["provider"]["base_url"] == "https://open.bigmodel.cn/api/paas/v4"


def test_llm_config_takeover_requires_saved_key(cloud_panel):
    """凭 Key 接管必须与当前已存 Key 一致（证明知道密钥），否则拒绝。"""
    _, call, sec = cloud_panel
    st, r = call({"preset": "glm", "base_url": "https://new-provider.test/v1",
                  "model": "glm-5.3-flash", "api_key": "sk-SAVED-KEY"})
    assert st == 200 and r["ok"] and r["admin_token"]
    import json as _json

    saved = _json.loads(Path(sec).read_text(encoding="utf-8"))
    assert saved["provider"]["base_url"] == "https://new-provider.test/v1"


def test_llm_config_model_only_ignores_trailing_slash(cloud_panel):
    """只改模型名时，base_url 末尾多/少一个 `/` 不该被误判为改地址。"""
    _, call, sec = cloud_panel
    st, r = call({"preset": "glm",
                  "base_url": "https://open.bigmodel.cn/api/paas/v4/",
                  "model": "glm-5.3-flash", "api_key": ""})
    assert st == 200 and r["ok"] and r["model"] == "glm-5.3-flash"
    assert r["key_masked"] == "****-KEY"


def test_llm_config_provider_switch_with_new_key(cloud_panel, monkeypatch):
    """换厂商：新 Key 对新地址验证通过即可保存；旧 Key 被替换、不会外发。"""
    import json as _json

    import paper_trading.llm as _llm

    monkeypatch.setattr(_llm, "list_models", lambda cfg: ["nv-model"])
    _, call, sec = cloud_panel
    st, r = call({"preset": "custom",
                  "base_url": "https://integrate.api.nvidia.com/v1",
                  "model": "nvidia/nemotron-3.5-super-vl-120b-a12b",
                  "api_key": "nvapi-NEW-KEY"})
    assert st == 200 and r["ok"]
    assert "admin_token" not in r          # 未鉴权的换厂商不回传写入口令
    saved = _json.loads(Path(sec).read_text(encoding="utf-8"))
    assert saved["provider"]["base_url"] == "https://integrate.api.nvidia.com/v1"
    assert saved["provider"]["api_key"] == "nvapi-NEW-KEY"   # 旧 Key 已被替换
    assert saved["provider"]["model"].startswith("nvidia/")


def test_llm_config_provider_switch_bad_new_key_is_clear_error(cloud_panel, monkeypatch):
    """新 Key 对新地址验证失败 ⇒ 403 + 可直接照着改的原因，不进入口令死循环。"""
    import json as _json

    import paper_trading.llm as _llm

    def _bad(cfg):
        raise _llm.LLMError("HTTP 401：Key 无效")

    monkeypatch.setattr(_llm, "list_models", _bad)
    _, call, sec = cloud_panel
    st, r = call({"preset": "custom",
                  "base_url": "https://integrate.api.nvidia.com/v1",
                  "model": "x", "api_key": "nvapi-BAD"})
    assert st == 403 and "验证失败" in r["error"]
    saved = _json.loads(Path(sec).read_text(encoding="utf-8"))
    assert saved["provider"]["base_url"] == "https://open.bigmodel.cn/api/paas/v4"


def test_llm_config_tokenless_switch_needs_no_token(cloud_panel):
    """切到本地/无令牌预设（ollama）时旧 Key 会被清掉，无需口令。"""
    import json as _json

    _, call, sec = cloud_panel
    st, r = call({"preset": "ollama",
                  "base_url": "http://127.0.0.1:11434/v1",
                  "model": "llama3", "api_key": ""})
    assert st == 200 and r["ok"]
    saved = _json.loads(Path(sec).read_text(encoding="utf-8"))
    assert saved["provider"]["base_url"] == "http://127.0.0.1:11434/v1"
    assert saved["provider"]["api_key"] == ""       # 旧云端 Key 已清掉


def test_read_json_bad_body_raises():
    """坏 JSON 必须报真实原因（以前静默变空 body → 用户看到误导性报错）。"""
    import io

    import paper_trading.dashboard as d

    h = d.Handler.__new__(d.Handler)          # 不跑 __init__（不绑 socket）
    h.headers = {"Content-Length": "7"}
    h.rfile = io.BytesIO(b"{bad js")
    with pytest.raises(ValueError) as ei:
        h._read_json()
    assert "合法 JSON" in str(ei.value)
    h.headers = {"Content-Length": "0"}
    h.rfile = io.BytesIO(b"")
    assert h._read_json() == {}
    h.headers = {"Content-Length": "2"}
    h.rfile = io.BytesIO(b"[]")
    with pytest.raises(ValueError):
        h._read_json()


def test_llm_config_key_change_requires_token(cloud_panel):
    """未鉴权不能覆盖已存 Key：改 Key → 凭新 Key 接管 = 任意写权限。"""
    import json as _json

    _, call, sec = cloud_panel
    st, r = call({"preset": "glm",
                  "base_url": "https://open.bigmodel.cn/api/paas/v4",
                  "model": "glm-4.5-flash", "api_key": "sk-NEW-KEY"})
    assert st == 403 and "口令" in r["error"]
    saved = _json.loads(Path(sec).read_text(encoding="utf-8"))
    assert saved["provider"]["api_key"] == "sk-SAVED-KEY"

    # 用已存 Key 提交（未变化）只改模型：允许，且不回传口令
    st2, r2 = call({"preset": "glm",
                    "base_url": "https://open.bigmodel.cn/api/paas/v4",
                    "model": "glm-5.3-flash", "api_key": "sk-SAVED-KEY"})
    assert st2 == 200 and r2["ok"] and "admin_token" not in r2

    # 持口令轮换 Key：允许
    tok = saved["admin_token"]
    st3, r3 = call({"admin_token": tok, "preset": "glm",
                    "base_url": "https://open.bigmodel.cn/api/paas/v4",
                    "model": "glm-5.3-flash", "api_key": "sk-ROTATED"})
    assert st3 == 200 and r3["ok"]
    saved = _json.loads(Path(sec).read_text(encoding="utf-8"))
    assert saved["provider"]["api_key"] == "sk-ROTATED"


def test_provenance_panel_and_endpoint():
    import inspect

    import paper_trading.dashboard as d

    assert "/api/data-provenance" in d.PAGE
    assert 'id="prov"' in d.PAGE
    assert "/api/data-provenance" in inspect.getsource(d.Handler.do_GET)


def test_data_provenance_summary(tmp_path, monkeypatch):
    import paper_trading.dashboard as d

    class _Bridge:
        daily_source = "auto"
        stock_pool = []

    monkeypatch.setenv("STOCK_DASHBOARD_DIR", str(tmp_path / "no-sd"))
    d._PROV_CACHE.update(ts=0.0, data=None)
    try:
        out = d._data_provenance(_Bridge(), [])
        assert out["daily_source"] == "auto"
        assert "screening" in out["interfaces"]
        assert isinstance(out["unavailable"], list)
    finally:
        d._PROV_CACHE.update(ts=0.0, data=None)


def test_long_lists_are_collapsible_latest_first():
    """长列表（资产走势/订单/条件单/操作流水）默认折叠，最新在上。"""
    import paper_trading.dashboard as d

    src = d.PAGE
    assert "function rowsC(" in src
    for tid in ("nav", "ops", "orders"):
        assert f'rowsC(document.getElementById("{tid}")' in src
    assert 'rowsC(box,[["状态"]' in src
    # 资产走势不再 reverse：API 已按 id DESC，最新在上
    assert "(nav.data||[]).reverse()" not in src
    # 折叠状态记忆 + 展开按钮 + 条件单按创建时间倒序
    assert "COLLAPSE" in src and "展开剩余" in src
    assert "created_at" in src and "localeCompare" in src


def test_same_origin_guard():
    """跨站 POST（CSRF）拒绝；同源或非浏览器请求放行。"""
    import paper_trading.dashboard as d

    h = d.Handler.__new__(d.Handler)
    h.headers = {"Origin": "http://evil.test", "Host": "192.168.1.10:8080"}
    assert not h._same_origin()
    h.headers = {"Origin": "http://192.168.1.10:8080", "Host": "192.168.1.10:8080"}
    assert h._same_origin()
    h.headers = {}
    assert h._same_origin()


def test_takeover_token(tmp_path):
    """凭 Key 接管：对 Key 放行并返回可存口令；错 Key/空配置拒绝。"""
    from paper_trading.llm.secrets import save_provider
    from paper_trading.dashboard import _takeover_token
    p = save_provider({"preset": "custom", "base_url": "https://x.test/v1",
                       "model": "m", "api_key": "sk-fake-key"},
                      path=str(tmp_path / "s.json"))
    import json as _json
    stored = _json.loads(p.read_text(encoding="utf-8"))
    token = stored["admin_token"]
    assert token
    assert _takeover_token({"api_key": "sk-fake-key"}, str(tmp_path / "s.json")) == token
    assert _takeover_token({"api_key": "wrong"}, str(tmp_path / "s.json")) == ""
    assert _takeover_token({}, str(tmp_path / "s.json")) == ""
    assert _takeover_token({"api_key": "k"}, str(tmp_path / "nope.json")) == ""


def test_scheme_low_risk_boundary():
    """方案切换的免口令边界：内置 mother/general 免；custom/改指令仍要口令。"""
    from paper_trading.dashboard import _scheme_low_risk

    assert _scheme_low_risk("general", None)
    assert _scheme_low_risk("mother", None)
    assert not _scheme_low_risk("custom", None)       # 自定义指令是注入面
    assert not _scheme_low_risk("general", "")         # 清空指令也是变更
    assert not _scheme_low_risk("general", "改指令")    # 任何指令变更
    assert not _scheme_low_risk("nope", None)


@pytest.fixture
def plain_panel(tmp_path, monkeypatch):
    """没有 admin_token 的面板（模拟 8081 第二实例的浏览器无口令状态）。"""
    import threading
    from http.server import HTTPServer

    import paper_trading.dashboard as d
    import paper_trading.strategy as st

    calls: list[tuple] = []

    def fake_set_active(root, name, instruction=None):
        calls.append((name, instruction))
        return True, f"ok:{name}"

    monkeypatch.setattr(st, "set_active", fake_set_active)

    class _H(d.Handler):
        pass

    _H.data_db = str(tmp_path / "data.db")
    _H.account_db = str(tmp_path / "acct.db")
    _H.secrets_path = str(tmp_path / "s.json")
    srv = HTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", calls
    srv.shutdown()
    srv.server_close()


def test_scheme_switch_builtin_needs_no_token(plain_panel):
    """2026-11-24 母实例 :8081 抱怨点：切内置方案不得再索要 API Key。"""
    import json as _json
    import urllib.error
    import urllib.request

    base, calls = plain_panel

    def call(body):
        req = urllib.request.Request(base + "/api/schemes/active",
                                     data=_json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, _json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, _json.loads(e.read().decode())

    st, r = call({"name": "general"})
    assert st == 200 and r["ok"] and calls[-1] == ("general", None)
    st, r = call({"name": "mother"})
    assert st == 200 and calls[-1] == ("mother", None)
    # custom / 改指令仍 fail-closed
    st, r = call({"name": "custom"})
    assert st == 403 and "口令" in r["error"]
    st, r = call({"name": "general", "instruction": "注入"})
    assert st == 403 and "口令" in r["error"]


def test_intents_endpoint_degrades_without_rq_table(tmp_path):
    """旧线实例没有 rq_intents 表：/api/intents 返回空列表而不是 500。"""
    import json as _json
    import sqlite3
    import threading
    import urllib.request
    from http.server import HTTPServer

    import paper_trading.dashboard as d

    acct = tmp_path / "acct.db"
    sqlite3.connect(acct).close()               # 合法空库（无 rq_intents）

    class _H(d.Handler):
        pass

    _H.data_db = str(tmp_path / "data.db")
    _H.account_db = str(acct)
    _H.secrets_path = str(tmp_path / "s.json")
    srv = HTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{srv.server_port}/api/intents", timeout=10) as r:
            assert r.status == 200
            body = _json.loads(r.read().decode())
        assert body["ok"] is True and body["data"] == []
        assert "rq_intents" in body.get("unavailable", "")
        for path in ("/api/ai-scorecard", "/api/strategy-allocations",
                     "/api/ops-status",
                     "/api/report?kind=daily&date=2026-11-27",
                     "/api/audit?date=2026-11-27"):
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{srv.server_port}{path}", timeout=20) as r:
                assert r.status == 200
                b = _json.loads(r.read().decode())
            assert b["ok"] is True and isinstance(b["data"], dict)
    finally:
        srv.shutdown()
        srv.server_close()


def test_health_payload_passes_engine_enabled(monkeypatch):
    import paper_trading.dashboard as d
    from paper_trading.utils import heartbeat as hb

    seen = {}

    def fake_probe(**kw):
        seen.update(kw)
        return {"healthy": True, "checks": {}, "unhealthy": []}

    monkeypatch.setattr("paper_trading.engine.config.load_engine_config",
                        lambda *a, **k: {"enabled": False})
    monkeypatch.setattr(hb, "read_status", lambda **k: {})
    monkeypatch.setattr(hb, "probe", fake_probe)
    out = d._health_payload()
    assert out["healthy"] is True
    assert seen.get("engine_enabled") is False


def test_scorecard_payload_uses_calibration(monkeypatch):
    import paper_trading.dashboard as d
    import paper_trading.strategy.calibration as cal

    sample = {"available": True, "sufficient": True, "n": 10,
              "by_signal": {"BUY": {"n": 5, "avg_excess_20": 0.1,
                                    "hit_rate": 0.8}}}
    monkeypatch.setattr(cal, "build_calibration", lambda **k: sample)
    d._SCORE_CACHE.update(ts=0.0, data=None)
    out = d._scorecard_payload(ttl=0)
    assert out["available"] is True and out["n"] == 10
    assert d._scorecard_payload(ttl=0) is out       # 60s 缓存命中


def test_allocations_payload_from_bridge(monkeypatch, tmp_path):
    import paper_trading.dashboard as d
    from paper_trading.strategy.allocation import AllocationBook

    book = AllocationBook(tmp_path / "acct.db")
    book.record_buy("ma_cross", "600519", 12000)

    class _B:
        allocations = {"ma_cross": 0.5}
        alloc_book = book

        def get_status(self):
            return {"total_value": 100000.0}

    d._ALLOC_CACHE.update(ts=0.0, data=None)
    out = d._allocations_payload(_B(), ttl=0)
    assert out["enabled"] is True
    assert out["items"][0]["used"] == 12000
    assert out["items"][0]["remaining"] == 38000


def test_ops_status_payload_uses_build_status(monkeypatch):
    import paper_trading.dashboard as d
    import paper_trading.utils.ops_status as ops

    sample = {"ok": True, "red": [], "warn": [], "checks": [
        {"id": "backup", "status": "green", "detail": "ok"}]}
    monkeypatch.setattr(ops, "build_status", lambda b, **k: sample)
    d._OPS_CACHE.update(ts=0.0, data=None)
    out = d._ops_status_payload(object(), ttl=0)
    assert out["ok"] is True and out["checks"][0]["id"] == "backup"


