import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'robot-skills' / 'structured-one-minute' / 'src'
VERSION = '0.4.0'
DIST = ROOT / 'dist' / VERSION

# 统一入口与单项包使用互斥的唤醒短语，避免同时安装时误触发。
SKILLS = {
    'HUB': ('shiyu-expression-coach', '拾语表达教练', '启动拾语表达训练、打开拾语表达教练', '统一入口，可选择复述、结构化表达、面试追问、边界对练、关键词即兴、复习、讲解、观点对练和演讲。'),
    'S1': ('retell-coach', '复述教练', '拾语复述教练、启动拾语复述', '听短文并复述，核对信息点、数字和顺序。'),
    'S2': ('structured-one-minute', '一分钟结构化表达', '拾语一分钟表达、启动拾语结构化表达', '在一分钟内表达观点，听一条基于原话的建议。'),
    'S3': ('interview-followup', '面试连环追问', '拾语面试追问、启动拾语面试追问', '回答面试官的连续追问，听取复盘或重练。'),
    'S4': ('boundary-practice', '拒绝与边界对练', '拾语边界练习、启动拾语边界练习', '在生活与工作情境中练习明确拒绝和表达边界。'),
    'S5': ('keyword-improv', '即兴关键词', '拾语关键词即兴、启动拾语关键词即兴', '围绕一到三个关键词进行三十秒即兴表达。'),
    'S6': ('spaced-review', '复习提醒与延迟复测', '拾语复习、启动拾语复习', '查询到期项目，登记匿名练习者后复测到期内容。'),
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


def build_all(output: Path) -> list[Path]:
    output.mkdir(parents=True, exist_ok=True)
    paths = []
    entry = (SOURCE / 'main.py').read_text(encoding='utf-8')
    for skill, (slug, title, triggers, description) in SKILLS.items():
        path = output / f'{slug}-{VERSION}.rpk'
        module = f'shiyu_{skill.lower()}_{VERSION.replace(".", "_")}'
        metadata = {
            'package_name': slug,
            'version': VERSION,
            'sdk_version': 'v1.0.0',
            'pkg_type': 'app',
            'author': 'Shiyu Team',
            'user_id': 'robot_local',
            'description': description,
        }
        generated_entry = entry.replace('from skill', f'from src.{module}')
        notice = '训练时将听写文字发送到管理员配置的拾语训练服务，不上传录音。'
        if skill in ('S7', 'S8', 'S9', 'S10'):
            notice = '本机处理转写，不向拾语发送原话或录音。'
            if skill == 'S10':
                notice += '双端开启 QIYUAN_TEAM_EXPORT=1 并确认后才发送匿名统计到训练服务。'
        elif skill == 'HUB':
            notice = '讲解、观点、演讲在本机处理。其余项目：' + notice
        skill_md = (
            '---\n'
            f'name: {slug}\n'
            f'description: {description} 中文名称：{title}。\n'
            '---\n\n'
            '这是一次一场对话的拾语表达训练 App。\n'
            f'候选触发词：{triggers}。是否可语音启动以固件为准。\n'
            f'{notice}说“退出”可随时结束。\n'
        )
        readme = f'''# {title}\n\n{description}\n\n- 包名：`{slug}`\n- 版本：`{VERSION}`\n- 类型：`app`\n- {notice}\n- 需要退出时说“退出”。\n\n服务地址和令牌由机器人运行环境或管理员配置注入，不写入本包。\n'''
        with ZipFile(path, 'w', ZIP_DEFLATED) as archive:
            def put(name, content):
                info = ZipInfo(name, date_time=(2026, 12, 28, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, content, compress_type=ZIP_DEFLATED)

            put('cfg/pkg.yaml', ''.join(f'{key}: {json.dumps(value, ensure_ascii=False)}\n' for key, value in metadata.items()))
            put('skill.md', skill_md)
            put('README.md', readme)
            put('src/__init__.py', '')
            put('src/main.py', generated_entry)
            put(f'src/{module}/__init__.py', f'SKILL_ID = {skill!r}\n')
            for name in ('flow.py', 'clients.py', 'router.py', 'advanced.py', 'safety.py'):
                source = (ROOT / 'cloud/qiyuan_cloud' if name == 'safety.py' else SOURCE / 'skill') / name
                code = source.read_text(encoding='utf-8').replace('from qiyuan_cloud.safety', 'from .safety')
                put(f'src/{module}/{name}', code.replace('from .', f'from src.{module}.'))
        paths.append(path)
    if output.resolve() == DIST.resolve():
        _write_checksum(paths)
    return paths


if __name__ == '__main__':
    for package in build_all(DIST):
        print(package.name)
