"""A finished chat turn that answers in prose is still that turn's reply."""
import unittest

from receiver.codex_worker import completion_text


def chat(fields):
    return {'mode': 'chat', 'scope': ['self', 'g@chatroom'],
            'schema': {'properties': fields}}


STANDARD = {'speak': {'type': 'boolean'}, 'text': {'type': 'string'},
            'work_index': {'type': ['integer', 'null']}}


class ProseCompletionTests(unittest.TestCase):
    def test_plain_answer_is_sent_as_the_speaking_reply(self):
        completion_text(chat(STANDARD), '今天 Gaia DR4 相关的工作一共 14 篇。')

    def test_json_string_answer_keeps_its_inner_text(self):
        completion_text(chat(STANDARD), '"好，我整理一下。"')

    def test_structured_answers_keep_their_own_decision(self):
        completion_text(chat(STANDARD), '{"speak":false,"text":"","work_index":null}')
        completion_text(chat(STANDARD), '{"speak":true,"text":"好","work_index":2}')

    def test_broken_or_foreign_structures_still_fail(self):
        with self.assertRaises(ValueError):
            completion_text(chat(STANDARD), '{"speak":true,"text":"好"}')
        with self.assertRaises(ValueError):
            completion_text(chat({'invoice': {'type': 'string'}, 'text': {'type': 'string'}}), '说明')

    def test_sticker_schema_only_adds_a_quiet_default(self):
        fields = dict(STANDARD, sticker={'type': ['string', 'null'], 'enum': ['好笑', None]})
        completion_text(chat(fields), '一句普通的回答。')
        completion_text(chat(fields), '{"speak":false,"text":"","work_index":null,"sticker":"好笑"}')

