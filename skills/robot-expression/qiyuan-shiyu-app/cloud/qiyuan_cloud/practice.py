import secrets
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .bank import KEYWORDS, RETELL, STRUCTURED, CARD_INDEX
from .evaluator import evaluate
from .scenes import safety_message


BANK = {'S1': RETELL, 'S2': STRUCTURED, 'S5': KEYWORDS}
NAMES = {'S1': '复述', 'S2': '一分钟结构化表达', 'S5': '即兴关键词'}
SPACING = (1, 3, 7)


class Practice:
    def __init__(self, database: Path):
        self.database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(database)) as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY, user TEXT, skill TEXT, card INTEGER, expires REAL);
                CREATE TABLE IF NOT EXISTS reviews (
                    user TEXT, skill TEXT, task TEXT, card INTEGER, stage INTEGER, due REAL, tip TEXT,
                    PRIMARY KEY(user, skill));
                CREATE TABLE IF NOT EXISTS progress (
                    user TEXT, skill TEXT, card TEXT, created REAL, rubric TEXT, mode TEXT, scores TEXT);
            ''')

    def pick_exercise(self, user_id: str, skill_id: str = 'S2', exclude_task_id: str = '', card_id: str = '') -> dict:
        if skill_id not in BANK:
            raise ValueError('不支持的练习')
        selected = next((i for i, c in enumerate(CARD_INDEX[skill_id]) if c['id'] == card_id), None)
        if card_id and selected is None:
            raise ValueError('题卡不属于该练习')
        task_id = secrets.token_urlsafe(18)
        now = time.time()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('DELETE FROM tasks WHERE expires <= ?', (now,))
            cards = range(len(BANK[skill_id]))
            if user_id.startswith('guest-'):
                # 访客提交后不留复习记录，换题只需从任务编号识别上一张卡。
                previous = exclude_task_id.partition('.')[2]
                card = secrets.choice([i for i in cards if f'{skill_id}-{i}' != previous])
            else:
                prior = db.execute('''SELECT card FROM reviews WHERE user=? AND skill=? AND task=?
                    UNION SELECT card FROM tasks WHERE user=? AND skill=? AND id=?''',
                    (user_id, skill_id, exclude_task_id) * 2).fetchone()
                card = secrets.choice([i for i in cards if not prior or prior[0] != i])
            if selected is not None:
                card = selected
            if user_id.startswith('guest-'):
                task_id += f'.{skill_id}-{card}'
            db.execute('INSERT INTO tasks VALUES (?, ?, ?, ?, ?)', (task_id, user_id, skill_id, card, now + 900))
        item = BANK[skill_id][card]
        if skill_id == 'S1':
            prompt = f'请记住这段{item[0]}。{item[1]}请复述刚才的内容，准备三秒。'
        elif skill_id == 'S2':
            prompt = f'请用一分钟回答。{item[1]}准备十秒，先想好你的观点。'
        else:
            prompt = f'请用三十秒讲一段话，关键词是{"、".join(item[-1])}。准备三秒。'
        return {'task_id': task_id, 'skill_id': skill_id, 'voice_prompt': prompt,
                'card_id': CARD_INDEX[skill_id][card]['id'], 'rubric_version': CARD_INDEX[skill_id][card]['version'],
                'prep_seconds': 10 if skill_id == 'S2' else 3, 'answer_seconds': 30 if skill_id == 'S5' else 60}

    def evaluate_attempt(self, user_id: str, task_id: str, transcript: str) -> dict:
        text = transcript.strip()
        if not text or len(text) > 8000:
            raise ValueError('无效转写')
        now = time.time()
        with closing(sqlite3.connect(self.database)) as db, db:
            row = db.execute('DELETE FROM tasks WHERE id=? AND user=? AND expires>? RETURNING skill,card',
                             (task_id, user_id, now)).fetchone()
            if not row:
                raise ValueError('任务不存在或已过期')
            warning = safety_message(text)
            if warning:
                return {'status': 'stopped', 'tts': warning}
            skill, card = row
            card_spec = CARD_INDEX[skill][card]
            result = evaluate(skill, BANK[skill][card][-1], text, card_spec['prompt'])
            result['card_id'] = card_spec['id']
            old = db.execute('SELECT stage,due FROM reviews WHERE user=? AND skill=?', (user_id, skill)).fetchone()
            if user_id.startswith('guest-'):
                return result
            # 仅存维度分数，避免将原话转写写入长期档案。
            scores = {key: value['score'] for key, value in result['dimensions'].items()}
            db.execute('INSERT INTO progress VALUES (?, ?, ?, ?, ?, ?, ?)',
                       (user_id, skill, card_spec['id'], now, result['rubric_version'],
                        result['assessment_mode'], json.dumps(scores)))
            stage, due = old or (0, now + SPACING[0] * 86400)
            if due <= now:
                stage = min(stage + 1, len(SPACING) - 1)
                due = now + SPACING[stage] * 86400
            db.execute('INSERT OR REPLACE INTO reviews VALUES (?, ?, ?, ?, ?, ?, ?)',
                       (user_id, skill, task_id, card, stage, due, result['priority_correction']['tip']))
            return dict(result, learner={'next_review': due, 'interval_days': SPACING[stage]})

    def next_review(self, user_id: str) -> dict:
        with closing(sqlite3.connect(self.database)) as db:
            rows = db.execute('SELECT skill,task,tip FROM reviews WHERE user=? AND due<=? ORDER BY due',
                              (user_id, time.time())).fetchall()
            known = db.execute('SELECT 1 FROM reviews WHERE user=?', (user_id,)).fetchone()
        items = [{'skill_id': skill, 'task_id': task} for skill, task, _ in rows]
        if rows:
            reason = f'今天该复习{NAMES[rows[0][0]]}了。上次的建议是，{rows[0][2]}'
            recommended = items[0]
        elif known:
            reason = '今天没有到期的复习任务。'
            recommended = None
        else:
            reason = '还没有练习记录，建议先试试一分钟结构化表达。'
            recommended = {'skill_id': 'S2', 'task_id': ''}
        return {'items': items, 'due_count': len(items), 'recommended': recommended,
                'recommendation': {'reason_tts': reason}}

    def delete_user(self, user_id: str) -> None:
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('DELETE FROM reviews WHERE user=?', (user_id,))
            db.execute('DELETE FROM tasks WHERE user=?', (user_id,))
            db.execute('DELETE FROM progress WHERE user=?', (user_id,))

    def learner_progress(self, user_id: str) -> dict:
        with closing(sqlite3.connect(self.database)) as db:
            rows = db.execute('SELECT skill,card,created,rubric,mode,scores FROM progress WHERE user=? ORDER BY rowid DESC LIMIT 50',
                              (user_id,)).fetchall()
        return {'items': [{'skill_id': s, 'card_id': c, 'created': t, 'rubric_version': r,
                           'assessment_mode': m, 'scores': json.loads(v)} for s, c, t, r, m, v in rows]}

    def cancel_exercise(self, user_id: str, task_id: str) -> dict:
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('DELETE FROM tasks WHERE id=? AND user=?', (task_id, user_id))
        return {'status': 'cancelled'}
