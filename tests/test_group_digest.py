"""Daily group Word digest: window, text cleanup and package shape."""
from datetime import date, datetime
import hashlib
import io
import tempfile
import zipfile
import unittest
from pathlib import Path

from trigger.group_digest import BEIJING, clean, document, freeze, label, window


class DigestTests(unittest.TestCase):
    def test_window_covers_one_beijing_day(self):
        start, end = window(date(2026, 12, 5))
        self.assertEqual(datetime.fromtimestamp(start, BEIJING), datetime(2026, 12, 5, tzinfo=BEIJING))
        self.assertEqual(end - start, 86400)

    def test_group_prefix_is_removed_and_text_keeps_its_own_lines(self):
        self.assertEqual(clean('wxid_abc:\n第一行\n第二行', 'wxid_abc'), '第一行\n第二行')
        self.assertEqual(clean('wxid_abc:\r\n内容', 'wxid_abc'), '内容')
        self.assertEqual(clean('没有前缀', 'wxid_abc'), '没有前缀')

    def test_non_text_messages_get_a_marker(self):
        self.assertEqual(label('', 3), '[图片]')
        self.assertEqual(label('', 47), '[表情]')
        self.assertEqual(label('', 49), '[卡片消息]')

    def test_document_is_a_readable_docx_and_escapes_text(self):
        items = [{'time': 1796400000, 'name': '瑀', 'self': False, 'text': '第一行\n<第二行> & 结尾'},
                 {'time': 1796400060, 'name': '星语', 'self': True, 'text': '[图片]'}]
        blob = document('Gaia.AI', date(2026, 12, 5), items, 1)
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            self.assertEqual(sorted(archive.namelist()),
                             ['[Content_Types].xml', '_rels/.rels', 'docProps/core.xml', 'word/document.xml'])
            body = archive.read('word/document.xml').decode('utf-8')
        self.assertIn('Gaia.AI 群聊日报', body)
        self.assertIn('共 2 条 · 1 人发言', body)
        self.assertNotIn('<第二行>', body)
        self.assertIn('&lt;第二行&gt;', body)
        self.assertIn('<w:br/>', body)
        self.assertIn('星语：', body)

    def test_a_day_is_frozen_once_with_the_same_bytes(self):
        blob = document('Gaia.AI', date(2026, 12, 5), [{'time': 1796400000, 'name': 'a',
                                                         'self': False, 'text': 'x'}], 1)
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            first = freeze(date(2026, 12, 5), blob, 'Gaia.AI', state)
            self.assertEqual(hashlib.sha256(first.read_bytes()).hexdigest(), hashlib.sha256(blob).hexdigest())
            self.assertEqual(freeze(date(2026, 12, 5), blob, 'Gaia.AI', state), first)

