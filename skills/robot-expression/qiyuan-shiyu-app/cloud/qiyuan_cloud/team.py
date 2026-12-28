"""S10: optional write-only CSV export. No names, IDs, transcripts or user-supplied paths."""
import csv
from datetime import datetime, timezone
import os
from pathlib import Path
from secrets import token_hex


METRICS = ('proposal', 'reason', 'example')


class TeamReports:
    def __init__(self, directory: Path):
        self.directory = directory

    def export_team(self, rows: list[dict | None]) -> dict:
        if os.getenv('QIYUAN_TEAM_EXPORT') != '1':
            return {'status': 'disabled'}
        if not 2 <= len(rows) <= 8 or not any(rows):
            return {'status': 'invalid'}
        totals = [0, 0, 0]
        count = 0
        output = [['匿名序号', '收听窗口毫秒', '建议线索', '理由线索', '例证线索', '线索数']]
        for number, row in enumerate(rows, 1):
            if row is None:
                output.append([number, '', '', '', '', '未计入'])
                continue
            if set(row) != {'window_ms', *METRICS} or any(type(v) is not int for v in row.values()):
                return {'status': 'invalid'}
            markers = [row[k] for k in METRICS]
            if not 0 <= row['window_ms'] <= 60000 or not any(markers) or not set(markers) <= {0, 1}:
                return {'status': 'invalid'}
            count += 1
            totals = [a + b for a, b in zip(totals, markers)]
            output.append([number, row['window_ms'], *markers, sum(markers)])
        output.append([f'可统计{count}人', '', *totals, sum(totals)])
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        destination = self.directory / f'team-{stamp}-{token_hex(8)}.csv'
        with destination.open('x', encoding='utf-8-sig', newline='') as stream:
            csv.writer(stream).writerows(output)
        return {'status': 'exported', 'count': count}
