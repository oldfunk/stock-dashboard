"""analyze_batch_parallel 把成功/失败写入 attempt 台账（2026-12-12）。"""
from src import ai_queue
from src.models import database as db_mod
from src.models.database import AiAnalysisAttemptDAO


def test_batch_logs_ok_and_failed_attempts(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr(db_mod, "get_db_path", lambda: db_path)
    db_mod.init_database()
    monkeypatch.setenv("STOCK_AI_API_KEY", "test-key")

    import src.analyzer.ai_analyzer as aa

    class Fake:
        configured = True
        model = "fake-model"

        def __init__(self, cfg):
            self._last_usage = {"model": "fake-model", "prompt_tokens": 1,
                                "completion_tokens": 2}
            self._last_error = None

        def analyze_stock(self, stock, extra_instruction=None):
            if stock["code"] == "000002":
                self._last_error = "timeout"
                return None
            return {"analysis": "ok"}

    monkeypatch.setattr(aa, "AiAnalyzer", Fake)
    monkeypatch.setattr(aa, "_save_analysis", lambda *a, **k: None)
    monkeypatch.setattr(aa, "_save_failure", lambda *a, **k: None)
    monkeypatch.setattr(aa, "_attach_batch_context", lambda *a, **k: None)

    ok, failed = ai_queue.analyze_batch_parallel(
        [{"code": "000001"}, {"code": "000002"}], "r1",
        interval_seconds=0, max_workers=1)
    assert (ok, failed) == (1, 1)
    rows = AiAnalysisAttemptDAO().list_by_run("r1")
    by_code = {r["code"]: r for r in rows}
    assert by_code["000001"]["status"] == "ok"
    assert by_code["000002"]["status"] == "failed"
    assert by_code["000002"]["reason"] == "timeout"
