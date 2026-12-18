"""Build standalone guided .rpk prototypes following the supplied v1.4.0 layout."""

import argparse
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent
IDS = tuple(f"S{i:02d}" for i in range(1, 13))
VERSION = "0.1.0"
DEFAULT_SDK = "v1.0.0"  # Sample value from the supplied guide; check the target device.


def load_cards():
    cards = json.loads((ROOT / "guided-cards.json").read_text(encoding="utf-8"))
    if set(cards) != set(IDS):
        raise ValueError("expected S01 through S12")
    if len({card["slug"] for card in cards.values()}) != len(IDS):
        raise ValueError("duplicate slug")
    for card in cards.values():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", card["slug"]):
            raise ValueError("invalid slug")
        if not 1 <= len(card["steps"]) <= 5 or not all(
            isinstance(line, str) and line.strip() for line in [card["title"], *card["steps"]]
        ):
            raise ValueError("invalid guided card")
    return cards


def build_one(skill_id, card, sdk_version):
    if skill_id not in IDS or not re.fullmatch(r"v?\d+\.\d+\.\d+", sdk_version):
        raise ValueError("invalid skill ID or SDK version")
    name = f"yanxu_{skill_id.lower()}_{card['slug']}"
    description = json.dumps(card["title"] + "：触摸推进的引导自练原型，不采集回答。", ensure_ascii=False)
    entry = (ROOT / "guided_runtime.py").read_text(encoding="utf-8").rstrip() + f'''


TITLE = {card['title']!r}
STEPS = {card['steps']!r}


def main():
    run(robot, log, TITLE, STEPS)


if __name__ == "__main__":
    main()
'''
    package = BytesIO()
    with ZipFile(package, "w") as archive:
        archive.writestr(ZipInfo("skill.md"), f"---\nname: {name}\ndescription: {description}\n---\n")
        archive.writestr(ZipInfo("cfg/"), "")
        archive.writestr(ZipInfo("cfg/pkg.yaml"), (
            f'package_name: {name}\nversion: "{VERSION}"\nsdk_version: "{sdk_version}"\n'
            f"pkg_type: skill\ndescription: {description}\n"
        ))
        archive.writestr(ZipInfo("src/"), "")
        archive.writestr(ZipInfo("src/main.py"), entry)
    return name + ".rpk", package.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", nargs="?", choices=IDS, help="default: build all 12")
    parser.add_argument("--sdk-version", default=DEFAULT_SDK)
    args = parser.parse_args()
    cards = load_cards()
    destination = ROOT / "packages"
    destination.mkdir(exist_ok=True)
    for skill_id in ([args.skill] if args.skill else IDS):
        name, data = build_one(skill_id, cards[skill_id], args.sdk_version)
        (destination / name).write_bytes(data)
        print(name)


if __name__ == "__main__":
    main()
