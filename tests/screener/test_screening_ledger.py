"""筛选漏斗台账：7 门通过者全量落库，TopN 才 selected_for_ai（2026-12-07）。"""
from src.models import database as db_mod
from src.models.database import ScreeningResultDAO
from src.screener import value_screener as vs


def _rows(n=5):
    return [{
        'run_id': 'r1', 'run_date': '2026-12-07', 'code': f'00000{i}',
        'name': f'股票{i}', 'score': 100.0 - i, 'reason': 'PE/ROE',
    } for i in range(n)]


def test_max_n_reads_nested_screener_config():
    # 2026-12-07：config.yaml 的 max_candidates 在 screener 段下，旧实现读顶层
    # 导致配置永远不生效；这里锁死嵌套读取。
    assert vs.ValueScreener(
        {'screener': {'max_candidates': 7}})._max_n() == 7
    assert vs.ValueScreener({})._max_n() == 20


def test_run_screener_persists_all_and_marks_top_n(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr(db_mod, "get_db_path", lambda: db_path)
    db_mod.init_database()

    monkeypatch.setattr(
        vs.ValueScreener, 'score_candidates',
        lambda self, *a, **k: _rows(5))

    selected = vs.run_screener(
        {'screener': {'max_candidates': 2}}, [], run_id='r1',
        run_date='2026-12-07')
    assert [r['code'] for r in selected] == ['000000', '000001']

    dao = ScreeningResultDAO()
    all_rows = dao.get_results_for_run('r1', selected_only=False)
    assert [r['code'] for r in all_rows] == ['000000', '000001', '000002',
                                             '000003', '000004']
    assert [r['rank'] for r in all_rows] == [1, 2, 3, 4, 5]
    assert [r['selected_for_ai'] for r in all_rows] == [1, 1, 0, 0, 0]
    assert all_rows[2]['excluded_stage'] == 'top_n'
    assert 'Top2' in all_rows[2]['excluded_reason']

    assert [r['code'] for r in dao.get_results_for_run('r1')] == [
        '000000', '000001']
    assert [r['code'] for r in dao.get_latest_results(limit=50)] == [
        '000000', '000001']
