"""单元测试：版本与系统兼容性自检（compat.py）。"""
import unittest
from unittest import mock

from endstone_bot import compat


def _item(results, name):
    """按名称取一项检测结果。"""
    for r in results:
        if r["name"] == name:
            return r
    raise AssertionError(f"检测结果中缺少 {name!r}: {results}")


class VersionCompareTests(unittest.TestCase):
    def test_ver_tuple_parses_leading_digits(self):
        self.assertEqual(compat._ver_tuple("0.11.16"), (0, 11, 16))
        self.assertEqual(compat._ver_tuple("4.3.0"), (4, 3, 0))
        self.assertEqual(compat._ver_tuple("1.26.66.1"), (1, 26, 66, 1))
        # 非数字后缀被忽略
        self.assertEqual(compat._ver_tuple("0.11.16-beta1"), (0, 11, 16))

    def test_ge_handles_different_lengths(self):
        self.assertTrue(compat._ge("0.11.16", (0, 11)))       # 三段 >= 两段
        self.assertTrue(compat._ge("0.11", (0, 11, 0)))       # 补零后相等
        self.assertTrue(compat._ge("3.10.0", (3, 10)))
        self.assertFalse(compat._ge("3.9.18", (3, 10)))
        self.assertFalse(compat._ge("0.10.9", (0, 11)))
        self.assertFalse(compat._ge("40", (41,)))


class AggregateTests(unittest.TestCase):
    def test_worst_status_priority(self):
        self.assertEqual(
            compat.worst_status([{"status": "ok"}, {"status": "warn"}]), "warn"
        )
        self.assertEqual(
            compat.worst_status(
                [{"status": "ok"}, {"status": "warn"}, {"status": "fail"}]
            ),
            "fail",
        )
        self.assertEqual(compat.worst_status([{"status": "ok"}]), "ok")
        self.assertEqual(compat.worst_status([]), "ok")

    def test_summary_line_lists_fails_and_warns(self):
        results = [
            {"name": "安装记录", "status": "fail", "detail": ""},
            {"name": "Node.js", "status": "warn", "detail": ""},
            {"name": "Python", "status": "ok", "detail": ""},
        ]
        line = compat.summary_line(results)
        self.assertIn("发现问题", line)
        self.assertIn("安装记录", line)
        self.assertIn("Node.js", line)


class CheckStructureTests(unittest.TestCase):
    def test_check_returns_all_items_with_valid_status(self):
        results = compat.check(protocol=2225)
        names = {r["name"] for r in results}
        expected = {
            "插件版本", "安装记录", "协议核心", "Python",
            "Endstone", "cryptography", "Node.js", "目标协议",
        }
        self.assertTrue(expected.issubset(names), f"缺少: {expected - names}")
        for r in results:
            self.assertIn(r["status"], ("ok", "warn", "fail"))
            self.assertTrue(r["detail"])

    def test_known_protocol_label(self):
        results = compat.check(protocol=2225)
        self.assertEqual(_item(results, "目标协议")["status"], "ok")
        self.assertIn("1.26.66", _item(results, "目标协议")["detail"])

    def test_protocol_2193_label_is_1_26_51(self):
        """1.26.51 / 2193 必须被识别，不能显示成未知版本。"""
        self.assertEqual(compat._KNOWN_PROTOCOLS.get(2193), "1.26.51")
        results = compat.check(protocol=2193)
        item = _item(results, "目标协议")
        self.assertEqual(item["status"], "ok")
        self.assertIn("1.26.51", item["detail"])
        self.assertNotIn("未知", item["detail"])

    def test_unknown_protocol_is_ok_too(self):
        results = compat.check(protocol=12345)
        self.assertEqual(_item(results, "目标协议")["status"], "ok")
        self.assertIn("未知版本", _item(results, "目标协议")["detail"])

    def test_missing_protocol_is_warn(self):
        results = compat.check(protocol=None)
        self.assertEqual(_item(results, "目标协议")["status"], "warn")


class VersionMismatchTests(unittest.TestCase):
    def test_dist_version_mismatch_is_fail(self):
        with mock.patch.object(compat, "_dist_version", return_value="4.2.0"), \
             mock.patch.object(compat, "_plugin_version", return_value="4.3.0"):
            results = compat.check()
        item = _item(results, "安装记录")
        self.assertEqual(item["status"], "fail")
        self.assertIn("错配", item["detail"])
        self.assertEqual(compat.worst_status(results), "fail")

    def test_dist_version_match_is_ok(self):
        with mock.patch.object(compat, "_dist_version", return_value="4.3.0"), \
             mock.patch.object(compat, "_plugin_version", return_value="4.3.0"):
            results = compat.check()
        self.assertEqual(_item(results, "安装记录")["status"], "ok")

    def test_source_run_without_dist_is_warn(self):
        with mock.patch.object(compat, "_dist_version", return_value=None):
            results = compat.check()
        item = _item(results, "安装记录")
        self.assertEqual(item["status"], "warn")
        self.assertIn("源码", item["detail"])

    def test_core_missing_is_fail(self):
        with mock.patch.object(
            compat, "_core_state", return_value=(False, "缺少核心模块：codec", None)
        ):
            results = compat.check()
        item = _item(results, "协议核心")
        self.assertEqual(item["status"], "fail")
        self.assertIn("codec", item["detail"])

    def test_core_version_mismatch_is_fail(self):
        with mock.patch.object(
            compat, "_core_state", return_value=(True, "协议核心模块齐全", "4.2.0")
        ), mock.patch.object(compat, "_plugin_version", return_value="4.3.0"):
            results = compat.check()
        item = _item(results, "协议核心")
        self.assertEqual(item["status"], "fail")
        self.assertIn("错配", item["detail"])


class SystemRequirementTests(unittest.TestCase):
    def test_old_python_is_fail(self):
        with mock.patch.object(compat.sys, "version_info", (3, 9, 18)):
            results = compat.check()
        self.assertEqual(_item(results, "Python")["status"], "fail")

    def test_node_required_and_missing_is_fail(self):
        with mock.patch.object(compat, "_node_state", return_value=(False, "未安装 Node.js")):
            results = compat.check(need_nethernet=True)
        item = _item(results, "Node.js")
        self.assertEqual(item["status"], "fail")
        self.assertIn("必需", item["detail"])

    def test_node_optional_and_missing_is_warn(self):
        with mock.patch.object(compat, "_node_state", return_value=(False, "未安装 Node.js")):
            results = compat.check(need_nethernet=False)
        item = _item(results, "Node.js")
        self.assertEqual(item["status"], "warn")
        self.assertIn("可不装", item["detail"])


if __name__ == "__main__":
    unittest.main()
