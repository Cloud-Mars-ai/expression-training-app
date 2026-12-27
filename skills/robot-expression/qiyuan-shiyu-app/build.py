import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'robot-skills' / 'structured-one-minute' / 'src'
VERSION = '0.3.2'

# 统一入口与单项包使用互斥的唤醒短语，避免同时安装时误触发。
SKILLS = {
    'HUB': ('shiyu-expression-coach', '拾语表达教练', '启动拾语表达训练、打开拾语表达教练', '统一入口，可选择复述、结构化表达、面试追问、边界对练、关键词即兴和复习。'),
    'S1': ('retell-coach', '复述教练', '拾语复述教练、启动拾语复述', '听短文并复述，核对信息点、数字和顺序。'),
    'S2': ('structured-one-minute', '一分钟结构化表达', '拾语一分钟表达、启动拾语结构化表达', '在一分钟内表达观点，听一条基于原话的建议。'),
    'S3': ('interview-followup', '面试连环追问', '拾语面试追问、启动拾语面试追问', '回答面试官的连续追问，听取复盘或重练。'),
    'S4': ('boundary-practice', '拒绝与边界对练', '拾语边界练习、启动拾语边界练习', '在生活与工作情境中练习明确拒绝和表达边界。'),
    'S5': ('keyword-improv', '即兴关键词', '拾语关键词即兴、启动拾语关键词即兴', '围绕一到三个关键词进行三十秒即兴表达。'),
    'S6': ('spaced-review', '复习提醒与延迟复测', '拾语复习、启动拾语复习', '查询到期项目，登记匿名练习者后复测到期内容。'),
}


def _write_checksum(paths: list[Path]) -> None:
    manifest = {}
    for path in sorted(paths):
        manifest[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (ROOT / 'SHA256SUMS.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def build_all(output: Path) -> list[Path]:
    output.mkdir(parents=True, exist_ok=True)
    for stale in output.glob('*.rpk'):
        stale.unlink()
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
        generated_entry = entry.replace('from skill', f'from {module}')
        skill_md = (
            '---\n'
            f'name: {slug}\n'
            f'description: {description} 中文名称：{title}。\n'
            '---\n\n'
            '这是一次一场对话的拾语表达训练 App。\n'
            f'用户说“{triggers}”时启动本包。\n'
            '训练前会告知转写上传范围；说“退出”可随时结束。\n'
        )
        readme = f'''# {title}\n\n{description}\n\n- 包名：`{slug}`\n- 版本：`{VERSION}`\n- 类型：`app`\n- 训练时将听写文字发送到管理员配置的拾语训练服务，不上传录音。\n- 需要退出时说“退出”。\n\n服务地址和令牌由机器人运行环境或管理员配置注入，不写入本包。\n'''
        with ZipFile(path, 'w', ZIP_DEFLATED) as archive:
            archive.writestr('cfg/pkg.yaml', ''.join(f'{key}: {json.dumps(value, ensure_ascii=False)}\n' for key, value in metadata.items()))
            archive.writestr('skill.md', skill_md)
            archive.writestr('README.md', readme)
            archive.writestr('src/__init__.py', '')
            archive.writestr('src/main.py', generated_entry)
            archive.writestr(f'src/{module}/__init__.py', f'SKILL_ID = {skill!r}\n')
            for name in ('flow.py', 'clients.py', 'router.py'):
                archive.write(SOURCE / 'skill' / name, f'src/{module}/{name}')
        paths.append(path)
    if output.resolve() == (ROOT / 'dist').resolve():
        _write_checksum(paths)
    return paths


if __name__ == '__main__':
    for package in build_all(ROOT / 'dist'):
        print(package.name)



