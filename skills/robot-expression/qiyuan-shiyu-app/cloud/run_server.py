import argparse
import hmac
import os
from pathlib import Path

import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from qiyuan_cloud.dialogue_model import DialogueModel
from qiyuan_cloud.practice import Practice
from qiyuan_cloud.scenes import SceneService
from qiyuan_cloud.team import TeamReports


def create_server(data: Path) -> FastMCP:
    server = FastMCP('Shiyu', stateless_http=True, json_response=True, log_level='WARNING')
    practice = Practice(data / 'practice.db')
    server.add_tool(TeamReports(data / 'team-reports').export_team, description='经同意后导出匿名团队线索统计')
    scenes = SceneService()
    model = DialogueModel.configured()
    server.add_tool(practice.pick_exercise, description='领取复述、结构化表达或即兴题目')
    server.add_tool(practice.evaluate_attempt, description='提交转写并获取原话反馈')
    server.add_tool(practice.next_review, description='查询今天到期的练习')
    server.add_tool(practice.cancel_exercise, description='退出或切换时撤销本人未完成的任务')
    server.add_tool(practice.learner_progress, description='查询当前练习者最近50次基础训练的分项记录')

    @server.tool()
    def start_scene(user_id: str, skill_id: str) -> dict:
        return scenes.call('start_scene', {'user_id': user_id, 'skill_id': skill_id})

    @server.tool()
    async def role_turn(user_id: str, session_id: str, transcript: str) -> dict:
        return await scenes.role_turn({'user_id': user_id, 'session_id': session_id, 'transcript': transcript}, model)

    def register(name: str) -> None:
        def handle(user_id: str, session_id: str) -> dict:
            return scenes.call(name, {'user_id': user_id, 'session_id': session_id})
        server.add_tool(handle, name=name)

    for name in ('get_hint', 'coach_review', 'retry_scene', 'end_scene'):
        register(name)
    return server


def http_app(server: FastMCP, token: str):
    app = server.streamable_http_app()

    async def authorize(request: Request, call_next):
        if request.url.path == '/health':
            return JSONResponse({'ok': True})
        if not token:
            return JSONResponse({'error': 'Server token is not configured'}, status_code=503)
        expected = f'Bearer {token}'.encode()
        actual = request.headers.get('authorization', '').encode()
        if not hmac.compare_digest(actual, expected):
            return JSONResponse({'error': 'Unauthorized'}, status_code=401)
        return await call_next(request)

    app.add_middleware(BaseHTTPMiddleware, dispatch=authorize)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--stdio', action='store_true')
    parser.add_argument('--host', default=os.getenv('QIYUAN_BIND_HOST', '127.0.0.1'))
    parser.add_argument('--port', type=int, default=int(os.getenv('QIYUAN_BIND_PORT', '8788')))
    args = parser.parse_args()
    data_dir = Path(os.getenv('QIYUAN_DATA_DIR', Path(__file__).parent / 'data'))
    mcp = create_server(data_dir)
    if args.stdio:
        mcp.run(transport='stdio')
    else:
        token = os.getenv('QIYUAN_MCP_TOKEN', '').strip()
        if not token:
            raise SystemExit('QIYUAN_MCP_TOKEN is required for HTTP mode')
        uvicorn.run(http_app(mcp, token), host=args.host, port=args.port, ws='none')
