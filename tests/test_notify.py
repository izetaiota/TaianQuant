"""飞书 / 钉钉通知的单元测试 — 地址校验、加签、消息拼装与拆分、配置合并（不发真实请求）"""
import base64
import hmac
import hashlib
import unittest
import urllib.parse

import httpx

from app.services import notify_service as ns

FEISHU = "https://open.feishu.cn/open-apis/bot/v2/hook/abc-123"
DINGTALK = "https://oapi.dingtalk.com/robot/send?access_token=xyz"


class WebhookTest(unittest.TestCase):
    def test_valid(self):
        self.assertIsNone(ns.validate_webhook("feishu", FEISHU))
        self.assertIsNone(ns.validate_webhook("feishu", "https://open.larksuite.com/open-apis/bot/v2/hook/abc"))
        self.assertIsNone(ns.validate_webhook("dingtalk", DINGTALK))
        self.assertIsNone(ns.validate_webhook("feishu", "  " + FEISHU + "  "))

    def test_rejected(self):
        self.assertIn("https", ns.validate_webhook("feishu", FEISHU.replace("https", "http")))
        self.assertIn("飞书", ns.validate_webhook("feishu", DINGTALK))
        self.assertIn("飞书", ns.validate_webhook("feishu", "https://evil.example.com/open-apis/bot/v2/hook/abc"))
        self.assertIn("钉钉", ns.validate_webhook("dingtalk", FEISHU))
        self.assertIn("钉钉", ns.validate_webhook("dingtalk", "https://oapi.dingtalk.com/robot/send"))
        self.assertIn("钉钉", ns.validate_webhook("dingtalk", "https://oapi.dingtalk.com.evil.com/robot/send?access_token=1"))
        self.assertIn("未知渠道", ns.validate_webhook("sms", FEISHU))


class SignTest(unittest.TestCase):
    def test_feishu_sign_shape(self):
        sign = ns.sign_feishu("my-secret", 1700000000)
        self.assertEqual(len(base64.b64decode(sign)), 32)                   # HmacSHA256 的输出长度
        self.assertEqual(sign, ns.sign_feishu("my-secret", 1700000000))     # 同样的输入得到同样的签名
        self.assertNotEqual(sign, ns.sign_feishu("my-secret", 1700000001))
        self.assertNotEqual(sign, ns.sign_feishu("other", 1700000000))

    def test_dingtalk_sign_shape(self):
        sign = ns.sign_dingtalk("SECmy-secret", 1700000000)
        raw = base64.b64decode(urllib.parse.unquote_plus(sign))
        self.assertEqual(len(raw), 32)
        # 钉钉的规则：以密钥为 key，对「时间戳\n密钥」做 HmacSHA256
        expected = hmac.new(b"SECmy-secret", b"1700000000\nSECmy-secret", hashlib.sha256).digest()
        self.assertEqual(raw, expected)


class BuildRequestTest(unittest.TestCase):
    def test_feishu_without_secret(self):
        url, body = ns.build_request("feishu", FEISHU, "标题", "正文", "", timestamp=1700000000)
        self.assertEqual(url, FEISHU)
        self.assertEqual(body, {"msg_type": "text", "content": {"text": "标题\n正文"}})

    def test_feishu_with_secret(self):
        url, body = ns.build_request("feishu", FEISHU, "标题", "正文", "s3cret", timestamp=1700000000)
        self.assertEqual(body["timestamp"], "1700000000")
        self.assertEqual(body["sign"], ns.sign_feishu("s3cret", 1700000000))

    def test_dingtalk(self):
        url, body = ns.build_request("dingtalk", DINGTALK, "标题", "正文", "", timestamp=1700000000)
        self.assertEqual(url, DINGTALK)
        self.assertEqual(body["msgtype"], "text")
        self.assertEqual(body["text"]["content"], "标题\n正文")
        url, _ = ns.build_request("dingtalk", DINGTALK, "标题", "正文", "s3cret", timestamp=1700000000)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(query["access_token"], ["xyz"])
        self.assertEqual(query["timestamp"], ["1700000000"])
        self.assertEqual(query["sign"][0], urllib.parse.unquote_plus(ns.sign_dingtalk("s3cret", 1700000000)))   # parse_qs 已解码


class SplitTest(unittest.TestCase):
    def test_short_message_is_one_chunk(self):
        self.assertEqual(ns.split_message("标题", "a\nb\nc"), ["a\nb\nc"])
        self.assertEqual(ns.split_message("标题", ""), [""])

    def test_long_message_is_split_by_lines_within_limit(self):
        lines = [f"第{i}行" + "字" * 90 for i in range(120)]
        chunks = ns.split_message("标题", "\n".join(lines), limit=1000)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len("标题\n" + chunk), 1000)
        self.assertEqual("\n".join(chunks), "\n".join(lines))               # 内容不丢、不乱序

    def test_single_long_line_is_hard_cut(self):
        chunks = ns.split_message("标题", "x" * 2500, limit=1000)
        self.assertGreater(len(chunks), 2)
        self.assertEqual("".join(chunks), "x" * 2500)


class ResponseTest(unittest.TestCase):
    def test_success_codes(self):
        self.assertIsNone(ns.classify_response("feishu", {"code": 0, "msg": "success", "data": {}}))
        self.assertIsNone(ns.classify_response("feishu", {"StatusCode": 0, "StatusMessage": "success"}))
        self.assertIsNone(ns.classify_response("dingtalk", {"errcode": 0, "errmsg": "ok"}))

    def test_error_codes(self):
        error = ns.classify_response("feishu", {"code": 19021, "msg": "sign match fail or timestamp is not within one hour"})
        self.assertIn("19021", error)
        self.assertIn("飞书", error)
        self.assertIn("keywords", ns.classify_response("dingtalk", {"errcode": 310000, "errmsg": "keywords not in content"}))


class ConfigTest(unittest.TestCase):
    def test_defaults(self):
        cfg = ns.default_config()
        self.assertEqual(cfg["feishu"], {"webhook": "", "secret": ""})
        self.assertTrue(all(cfg["events"].values()))
        public = ns.public_config(cfg)
        self.assertEqual(public["feishu"], {"webhook": "", "secret_set": False})
        self.assertEqual(public["events"]["brief_pre"], True)

    def test_secret_is_not_returned(self):
        public = ns.public_config({"feishu": {"webhook": FEISHU, "secret": "s3cret"}, "events": {}})
        self.assertEqual(public["feishu"]["secret_set"], True)
        self.assertNotIn("s3cret", str(public))

    def test_normalize_keeps_secret_on_mask_and_clears_on_empty(self):
        current = {"feishu": {"webhook": FEISHU, "secret": "old"}, "events": {"brief_pre": True}}
        merged, error = ns.normalize_config(current, {
            "feishu": {"webhook": FEISHU, "secret": ns.SECRET_MASK}, "events": {"brief_pre": False, "brief_post": True},
        })
        self.assertIsNone(error)
        self.assertEqual(merged["feishu"]["secret"], "old")                 # 传掩码 = 不修改
        self.assertEqual(merged["events"], {"brief_pre": False, "brief_post": True, "emotion_phase": True,
                                            "monitor_digest": True, "inspection": True})
        merged, _ = ns.normalize_config(current, {"feishu": {"webhook": FEISHU, "secret": ""}})
        self.assertEqual(merged["feishu"]["secret"], "")                    # 传空 = 清除
        merged, _ = ns.normalize_config(current, {"feishu": {"webhook": FEISHU}})   # 没带字段 = 不修改
        self.assertEqual(merged["feishu"]["secret"], "old")

    def test_invalid_webhook_is_rejected(self):
        merged, error = ns.normalize_config(ns.default_config(), {"dingtalk": {"webhook": "https://evil.example.com/x"}})
        self.assertIsNone(merged)
        self.assertIn("钉钉", error)

    def test_clearing_webhook_is_allowed(self):
        merged, error = ns.normalize_config({"feishu": {"webhook": FEISHU, "secret": "old"}}, {"feishu": {"webhook": ""}})
        self.assertIsNone(error)
        self.assertEqual(merged["feishu"], {"webhook": "", "secret": "old"})


class DescribeErrorTest(unittest.TestCase):
    """httpx 的连接类异常 str() 是空的，通知记录里的失败原因不能因此变成空白。"""

    def test_connect_error_uses_the_underlying_cause(self):
        refused = httpx.ConnectError(None)
        refused.__cause__ = ConnectionRefusedError(61, "Connection refused")
        self.assertEqual(ns.describe_error(refused), "连不上机器人地址：[Errno 61] Connection refused")
        self.assertEqual(ns.describe_error(httpx.ConnectError(None)), "连不上机器人地址：ConnectError")   # 没有消息也不是 "None"
        self.assertEqual(ns.describe_error(httpx.ConnectError("All connection attempts failed")), "连不上机器人地址：All connection attempts failed")

    def test_timeout_and_other_http_errors(self):
        self.assertIn("超时", ns.describe_error(httpx.ReadTimeout(None)))
        self.assertEqual(ns.describe_error(httpx.RemoteProtocolError("分块传输不完整")), "请求失败：分块传输不完整")

    def test_plain_errors_keep_their_message(self):
        self.assertEqual(ns.describe_error(RuntimeError("机器人不存在")), "机器人不存在")
        self.assertEqual(ns.describe_error(ValueError()), "ValueError")


if __name__ == "__main__":
    unittest.main()
