"""Compatibility view over the shared, versioned JSON card bank."""
import json
from pathlib import Path

CATALOG = json.loads(Path(__file__).with_name('cards.json').read_text(encoding='utf-8'))
if CATALOG['schema_version'] != 1:
    raise ValueError('Unsupported card schema')
CARDS = CATALOG['cards']
if len({c['id'] for c in CARDS}) != len(CARDS):
    raise ValueError('Duplicate card identifiers')
for c in CARDS:
    if c['skill_id'] not in ('S1', 'S2', 'S5') or not c['prompt'] or not c['points']:
        raise ValueError('Invalid card')
RETELL = [(c['category'], c['prompt'], tuple(c['points'])) for c in CARDS if c['skill_id'] == 'S1']
STRUCTURED = [(c['category'], c['prompt'], tuple(c['points'])) for c in CARDS if c['skill_id'] == 'S2']
KEYWORDS = [(c['category'], tuple(c['points'])) for c in CARDS if c['skill_id'] == 'S5']
CARD_INDEX = {skill: [c for c in CARDS if c['skill_id'] == skill] for skill in ('S1', 'S2', 'S5')}
