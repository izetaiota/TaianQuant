"""迁移 ed7dad927942（情绪 / 观点 / 监控 / Tushare 参考数据建表）的幂等逻辑，不连数据库。

本项目启动时会自动建表，迁移经常在表已存在的情况下执行；离线模式（--sql）又拿不到连接。
两种情况下都应生成恰当的语句：在线时只补缺的，离线时生成完整的一份。
"""
import importlib.util
import pathlib
import unittest
from unittest import mock

REVISION = "ed7dad927942"


def _load():
    path = next(pathlib.Path(__file__).resolve().parents[1].glob(f"alembic/versions/{REVISION}_*.py"))
    spec = importlib.util.spec_from_file_location(f"migration_{REVISION}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Inspector:
    """假装是一个库：tables 里的表存在，indexes 里的 (表, 索引) 存在。"""

    def __init__(self, tables, indexes):
        self.tables, self.indexes = set(tables), set(indexes)

    def has_table(self, name):
        return name in self.tables

    def get_indexes(self, table):
        return [{"name": index} for owner, index in self.indexes if owner == table]


class MigrationIdempotencyTest(unittest.TestCase):
    def setUp(self):
        self.module = _load()
        self.new_tables = list(self.module.NEW_TABLES)
        # 先在「空库」上跑一次，记下这次迁移会创建的全部对象，后面的用例以此为基准
        recorder, _ = self._run(upgrade=True, inspector=_Inspector([], []))
        self.index_pairs = [(call.args[1], call.args[0]) for call in recorder.create_index.call_args_list]      # (表, 索引)
        self.hypertable_sql = [call.args[0] for call in recorder.execute.call_args_list]

    def _run(self, *, upgrade: bool, inspector, offline=False):
        """在被替换掉的 op / context / inspect 下执行迁移函数，返回 (记录器, 假的 inspect)。"""
        recorder = mock.MagicMock()
        recorder.f.side_effect = lambda name: name          # op.f('x') 在真实的 alembic 里原样返回名字
        env = mock.MagicMock()
        env.get_context.return_value.as_sql = offline
        inspect = mock.Mock(side_effect=AssertionError("离线模式不应去查库")) if offline else mock.Mock(return_value=inspector)
        with mock.patch.object(self.module, "op", recorder), mock.patch.object(self.module, "context", env), \
                mock.patch.object(self.module.sa, "inspect", inspect):
            self.module.upgrade() if upgrade else self.module.downgrade()
        return recorder, inspect

    def test_covers_the_expected_tables(self):
        self.assertEqual(len(self.new_tables), 25)
        self.assertEqual(len(set(self.new_tables)), 25)
        self.assertEqual(len(self.index_pairs), 13)
        for table in self.module.HYPERTABLES:
            self.assertIn(table, self.new_tables)
        for table, _ in self.index_pairs:
            self.assertIn(table, self.new_tables)

    def test_empty_database_creates_everything(self):
        recorder, _ = self._run(upgrade=True, inspector=_Inspector([], []))
        self.assertEqual([call.args[0] for call in recorder.create_table.call_args_list], self.new_tables)
        self.assertEqual([(call.args[1], call.args[0]) for call in recorder.create_index.call_args_list], self.index_pairs)
        self.assertEqual(self.hypertable_sql, [
            f"SELECT create_hypertable('{table}', 'trade_date', if_not_exists => TRUE)" for table in sorted(self.module.HYPERTABLES)
        ])

    def test_tables_created_at_startup_are_skipped(self):
        recorder, _ = self._run(upgrade=True, inspector=_Inspector(self.new_tables, self.index_pairs))
        recorder.create_table.assert_not_called()
        recorder.create_index.assert_not_called()
        recorder.execute.assert_not_called()

    def test_only_the_missing_index_is_added(self):
        recorder, _ = self._run(upgrade=True, inspector=_Inspector(self.new_tables, self.index_pairs[1:]))
        recorder.create_table.assert_not_called()
        recorder.execute.assert_not_called()
        self.assertEqual(recorder.create_index.call_count, 1)
        self.assertEqual((recorder.create_index.call_args.args[1], recorder.create_index.call_args.args[0]), self.index_pairs[0])

    def test_offline_mode_emits_a_complete_script_without_touching_the_database(self):
        recorder, inspect = self._run(upgrade=True, inspector=None, offline=True)
        self.assertEqual(recorder.create_table.call_count, 25)
        self.assertEqual(recorder.create_index.call_count, 13)
        self.assertEqual(recorder.execute.call_count, 3)
        inspect.assert_not_called()

    def test_downgrade_drops_only_what_exists(self):
        recorder, _ = self._run(upgrade=False, inspector=_Inspector([], []))
        recorder.drop_table.assert_not_called()                 # 表都不在：什么都不删
        recorder, _ = self._run(upgrade=False, inspector=_Inspector(self.new_tables[:3], []))
        self.assertEqual(sorted(call.args[0] for call in recorder.drop_table.call_args_list), sorted(self.new_tables[:3]))

    def test_downgrade_offline_emits_every_drop(self):
        recorder, inspect = self._run(upgrade=False, inspector=None, offline=True)
        self.assertEqual(sorted(call.args[0] for call in recorder.drop_table.call_args_list), sorted(self.new_tables))
        inspect.assert_not_called()                              # 离线时无从判断，生成完整的删表语句


if __name__ == "__main__":
    unittest.main()
