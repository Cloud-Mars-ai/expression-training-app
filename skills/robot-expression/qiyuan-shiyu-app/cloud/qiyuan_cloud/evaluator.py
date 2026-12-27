import re
from difflib import SequenceMatcher
from unicodedata import normalize as unicode_normalize

from .rubrics import RUBRICS, RUBRIC_VERSION
from .semantic import assess


LIMIT = '本次只看文字，语速、停顿和口头禅不评分。'
DIGITS = '零一二三四五六七八九'


def normalize(text: str) -> str:
    def to_number(match: re.Match) -> str:
        value = 0
        digit = 0
        for char in match.group().replace('两', '二'):
            if char in DIGITS:
                digit = digit * 10 + DIGITS.index(char)
            else:
                value += (digit or 1) * {'十': 10, '百': 100, '千': 1000}[char]
                digit = 0
        return str(value + digit)

    def clock(match: re.Match) -> str:
        period, hour, digital, fraction, spoken = match.groups()
        h = int(hour)
        if period in ('下午', '晚上') and 1 <= h < 12:
            h += 12
        minutes = {'半': 30, '1刻': 15, '3刻': 45}.get(fraction, int(digital or spoken or 0))
        return f'{h:02}:{minutes:02}'

    text = re.sub(r'\s+', '', unicode_normalize('NFKC', text))
    text = text.replace('明早', '明天早上').replace('今晚', '今天晚上')
    # 先分开星期与小时，避免把“周三十四点”里的“三十四”读成一个数。
    text = re.sub(r'(?:星期|周|礼拜)([一二三四五六七日天1-7])', r'周\1_', text)
    text = re.sub('[零一二两三四五六七八九十百千]+', to_number, text)
    text = re.sub(r'(?<=[点时])(?=\d+(?:人|名|位|个|组|班|辆))', ' ', text)
    return re.sub(r'(?<!\d)(上午|早上|下午|晚上)?([01]?\d|2[0-3])'
                  r'(?::([0-5]\d)(?!\d)|[点时](?:(半|[13]刻)|([0-5]?\d)分?|整)?(?!\d))', clock, text)


def evaluate(skill: str, points: tuple[str, ...], text: str, prompt: str = '') -> dict:
    dimensions = {}
    suggestions = []

    def record(key: str, label: str, score: int | None, tip: str, index: int = 0) -> None:
        index = max(0, min(index, len(text) - 1))
        start = max([text.rfind(c, 0, index) for c in '。！？!?；\n']) + 1
        ends = [text.find(c, index) for c in '。！？!?；\n' if text.find(c, index) >= 0]
        end = min(ends) + 1 if ends else len(text)
        quote = text[start:end]
        dimensions[key] = {'name': label, 'score': score, 'evidence': {'quote': quote, 'start': start, 'end': end}}
        if score is not None and score < 4:
            suggestions.append((key, tip, quote))

    if skill == 'S1':
        spoken = normalize(text)
        matched = []
        missing = []
        for point in points:
            token = normalize(point)
            pattern = (r'(?<!\d)' if token[0].isdigit() else '') + re.escape(token)
            if token[-1].isdigit():
                pattern += r'(?!\d)'
            found = re.search(pattern, spoken)
            if found:
                matched.append((found.start(), point))
            else:
                missing.append(point)
        numbers = [p for p in points if re.search(r'\d', normalize(p))]
        missed_numbers = [p for p in numbers if p in missing]
        if numbers:
            record('numbers', '数字与时间', round(4 * (1 - len(missed_numbers) / len(numbers))),
                   f'再核对一下材料里的{missed_numbers[0]}。' if missed_numbers else '')
        record('coverage', '关键信息与专名', round(4 * len(matched) / len(points)),
               f'下一次注意带上“{missing[0]}”这个信息点。' if missing else '')
        if len(matched) > 1:
            in_order = SequenceMatcher(None, matched, sorted(matched)).ratio()
            record('order', '顺序', round(4 * in_order), '试着按原文的信息顺序复述。')
        summary = f'听到了{len(points)}个信息点中的{len(matched)}个。'
    else:
        hits = [p for p in points if p in text]
        if skill == 'S5':
            absent = [p for p in points if p not in hits]
            record('keywords', '关键词覆盖', round(4 * len(hits) / len(points)),
                   f'试着把“{absent[0]}”也放进同一个故事里。' if absent else '')
        for key, (label, _) in RUBRICS[skill].items():
            record(key, label, None, '')
        if skill == 'S2':
            record('fluency', '口语流畅度', None, '')
        semantic = assess(skill, prompt or '、'.join(points), text)
        if semantic is not None:
            dimensions.update(semantic)
            for key, detail in sorted(semantic.items(), key=lambda pair: pair[1]['score']):
                if detail['score'] < 4:
                    suggestions.append((key, detail['tip'], detail['evidence']['quote']))
        else:
            quote = next(iter(dimensions.values()))['evidence']['quote']
            suggestions.append(('content', '请补充一项具体做法或细节，再说明它与题目的关系。', quote))
        summary = '' if semantic is not None else '这次语义评价未完成，我先不判断逻辑和内容质量。'
    key, tip, quote = suggestions[0] if suggestions else ('practice', '可以换一道题继续练习。', next(iter(dimensions.values()))['evidence']['quote'])
    return {'dimensions': dimensions, 'priority_correction': {'dimension': key, 'tip': tip},
            'priority_correction_tts': f'你说“{quote}”。{summary}{tip}', 'limitations': [LIMIT],
            'assessment_mode': 'semantic' if skill != 'S1' and semantic is not None else 'rules',
            'rubric_version': RUBRIC_VERSION}
