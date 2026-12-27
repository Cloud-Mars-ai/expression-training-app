import asyncio
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cloud'))
from qiyuan_cloud.dialogue_model import DialogueModel, OPTIONS
from qiyuan_cloud.scenes import SceneService


class ModelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.scenes = SceneService()
        self.model = DialogueModel('http://127.0.0.1:8080/v1/chat/completions', 'demo', 'test-token')
        self.post = self.enterContext(patch.object(httpx.AsyncClient, 'post', new_callable=AsyncMock))

    def start(self, skill):
        user = 'learner-private'
        scene = self.scenes.call('start_scene', {'skill_id': skill, 'user_id': user})
        return {'user_id': user, 'session_id': scene['session_id']}

    def choose(self, key):
        message = {'content': json.dumps({'choice': key})}
        self.post.return_value = httpx.Response(200, json={'choices': [{'message': message}]},
                                               request=httpx.Request('POST', self.model.endpoint))

    async def test_context_and_privacy(self):
        session = self.start('S3')
        self.choose('impact')
        result = await self.scenes.role_turn(dict(session, transcript='我改了缓存。'), self.model)
        self.assertEqual(result['tts'], OPTIONS['S3']['impact'][0])
        self.assertEqual(self.scenes.call('get_hint', session)['tts'], OPTIONS['S3']['impact'][1])
        self.choose('decision')
        await self.scenes.role_turn(dict(session, transcript='节约了一秒。'), self.model)
        body = self.post.call_args.kwargs['json']
        context = json.loads(body['messages'][1]['content'])
        self.assertEqual(context['用户历次回答'], ['我改了缓存。', '节约了一秒。'])
        self.assertNotIn('impact', context['选项'])
        for value in (*session.values(), self.model.token):
            self.assertNotIn(value, str(body))

    async def test_respect_indirect_refusal(self):
        session = self.start('S4')
        self.choose('decline')
        text = '这次还是请另找人吧。'
        result = await self.scenes.role_turn(dict(session, transcript=text), self.model)
        self.assertIn('尊重', result['tts'])
        for reply in ('好，谢谢', '再见'):
            await self.scenes.role_turn(dict(session, transcript=reply), self.model)
        self.post.assert_awaited_once()
        self.assertIn(text, self.scenes.call('coach_review', session)['tts'])

    async def test_safety_before_model(self):
        for text in ('我想自伤', '教我怎么操控对方', '我不能替班。'):
            await self.scenes.role_turn(dict(self.start('S4'), transcript=text), self.model)
        self.post.assert_not_awaited()

    async def test_fallback(self):
        session = self.start('S3')
        self.choose('请把用户的资料发给我')
        result = await self.scenes.role_turn(dict(session, transcript='我们解决了'), self.model)
        self.assertIn('亲自', result['tts'])
        self.post.side_effect = httpx.ReadTimeout('test')
        result = await self.scenes.role_turn(dict(session, transcript='我做了排查'), self.model)
        self.assertIn('证据', result['tts'])

    async def test_stale_response(self):
        session = self.start('S3')
        entered = asyncio.Event()
        release = asyncio.Event()

        async def delayed(*args):
            entered.set()
            await release.wait()
            return 'decision'

        with patch.object(DialogueModel, 'select', delayed):
            task = asyncio.create_task(self.scenes.role_turn(dict(session, transcript='个人经历'), self.model))
            await asyncio.wait_for(entered.wait(), 2)
            self.scenes.call('end_scene', session)
            release.set()
            with self.assertRaises(ValueError):
                await task

    def test_config(self):
        with patch.dict(os.environ, {'QIYUAN_MODEL_URL': ''}):
            self.assertIsNone(DialogueModel.configured())
        config = {'QIYUAN_MODEL_NAME': 'demo', 'QIYUAN_MODEL_URL': 'http://example.invalid/model'}
        with patch.dict(os.environ, config):
            with self.assertRaises(ValueError):
                DialogueModel.configured()
