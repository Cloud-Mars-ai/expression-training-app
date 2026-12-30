import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'robot-skills' / 'structured-one-minute' / 'src'
VERSION = '0.4.1'
DIST = ROOT / 'dist' / VERSION

# 统一入口与单项包使用互斥的唤醒短语，避免同时安装时误触发。
SKILLS = {
    'HUB': ('shiyu-expression-coach', '拾语表达教练', '启动拾语表达训练、打开拾语表达教练', '统一入口，可选择复述、结构化表达、面试追问、边界对练、关键词即兴、复习、讲解、观点对练和演讲。'),
    'S1': ('retell-coach', '复述教练', '拾语复述教练、启动拾语复述', '听短文并复述，核对信息点、数字和顺序。'),
    'S2': ('structured-one-minute', '一分钟结构化表达', '拾语一分钟表达、启动拾语结构化表达', '在一分钟内表达观点，听一条基于原话的建议。'),
    'S3': ('interview-followup', '面试连环追问', '拾语面试追问、启动拾语面试追问', '回答面试官的连续追问，听取复盘或重练。'),
    'S4': ('boundary-practice', '拒绝与边界对练', '拾语边界练习、启动拾语边界练习', '在生活与工作情境中练习明确拒绝和表达边界。'),
    'S5': ('keyword-improv', '即兴关键词', '拾语关键词即兴、启动拾语关键词即兴', '围绕一到三个关键词进行三十秒即兴表达。'),
    'S6': ('spaced-review', '复习提醒与延迟复测', '拾语复习、启动拾语复习', '本机同场延迟复测；联网可登记匿名练习者并查询到期项目。'),
    'S7': ('exhibit-guide', '讲解员训练', '拾语讲解员、启动拾语展馆讲解', '介绍模拟展项，回应观众追问，复盘操作、效果和互动。'),
    'S8': ('viewpoint-debate', '观点对练', '拾语观点对练、启动拾语辩论', '表明立场，回应反方质疑，练习理由、例证和回应。'),
    'S9': ('speech-judge', '演讲评委', '拾语演讲评委、启动拾语演讲', '限时演讲，按转写中的主题、主张、例证和收束线索复盘。'),
    'S10': ('team-assessment', '团队表达考核', '拾语团队考核、启动拾语团队考核', '独立团队模式，二到八人匿名轮流表达，汇总文字线索，可选导出。'),
}


def _write_checksum(paths: list[Path]) -> None:
    manifest = {}
    for path in sorted(paths):
        manifest[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (ROOT / 'SHA256SUMS.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def single_file():
    """Flatten only our explicit internal imports; the firmware shares sys.modules across apps."""
    import ast
    modules = [ROOT / 'cloud/qiyuan_cloud/safety.py']
    modules.extend(SOURCE / 'skill' / (name + '.py') for name in ('clients', 'router', 'advanced', 'offline', 'flow'))
    modules.append(SOURCE / 'main.py')
    chunks, symbols, needed = [], set(), set()
    for path in modules:
        text = path.read_text(encoding='utf8')
        tree = ast.parse(text)
        lines = text.splitlines(True)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.level or node.module in
                    ('skill', 'skill.clients', 'skill.router', 'skill.flow', 'qiyuan_cloud.safety')):
                needed.update(n.name for n in node.names)
                for i in range(node.lineno - 1, node.end_lineno):
                    lines[i] = ''
        for node in tree.body:
            names = []
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names.append(node.name)
            if isinstance(node, ast.Assign):
                names.extend(n.id for n in node.targets if isinstance(n, ast.Name))
            for name in names:
                if name in symbols:
                    raise ValueError('Duplicate symbol: ' + name)
                symbols.add(name)
        chunks.append(''.join(lines))
    missing = needed - symbols - {'SKILL_ID'}
    if missing:
        raise ValueError(missing)
    return '\n\n'.join(chunks)


def build_all(output: Path) -> list[Path]:
    output.mkdir(parents=True, exist_ok=True)
    paths = []
    entry = single_file()
    for skill, (slug, title, triggers, description) in SKILLS.items():
        path = output / f'{slug}-{VERSION}.rpk'
        metadata = {
            'package_name': slug,
            'version': VERSION,
            'sdk_version': 'v1.0.0',
            'pkg_type': 'app',
            'author': 'Shiyu Team',
            'user_id': 'robot_local',
            'description': description,
        }
        generated_entry = f'SKILL_ID = {skill!r}\n' + entry
        compile(generated_entry, 'main.py', 'exec')
        notice = '无服务配置时单项使用本机练习，不保存历史；联网训练将听写文字发送到拾语，不上传录音。'
        if skill in ('S7', 'S8', 'S9', 'S10'):
            notice = '本机处理转写，不向拾语发送原话或录音。'
            if skill == 'S10':
                notice += '双端开启 QIYUAN_TEAM_EXPORT=1 并确认后才发送匿名统计到训练服务。'
        elif skill == 'HUB':
            notice = '无配置时入口只提供讲解、观点、演讲。' + notice
        skill_md = (
            '---\n'
            f'name: {slug}\n'
            f'description: {description} 中文名称：{title}。\n'
            '---\n\n'
            '这是一次一场对话的拾语表达训练 App。\n'
            f'候选触发词：{triggers}。是否可语音启动以固件为准。\n'
            f'{notice}说“退出”可随时结束。\n'
        )
        readme = f'''# {title}\n\n{description}\n\n- 包名：`{slug}`\n- 版本：`{VERSION}`\n- 类型：`app`\n- {notice}\n- 需要退出时说“退出”。\n\n联网配置仅由管理员通过进程环境变量注入，不写入本包。讲完请说“我讲完了”。\n'''
        with ZipFile(path, 'w', ZIP_DEFLATED) as archive:
            def put(name, content):
                info = ZipInfo(name, date_time=(2026, 12, 30, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, content, compress_type=ZIP_DEFLATED)

            put('cfg/pkg.yaml', ''.join(f'{key}: {json.dumps(value, ensure_ascii=False)}\n' for key, value in metadata.items()))
            put('skill.md', skill_md)
            put('README.md', readme)
            put('main.py', generated_entry)
            put('src/main.py', generated_entry)
        paths.append(path)
    if output.resolve() == DIST.resolve():
        _write_checksum(paths)
    return paths


if __name__ == '__main__':
    for package in build_all(DIST):
        print(package.name)
