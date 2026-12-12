"""Воспроизводимый прогон с сохранением фактических журналов и сводки.

python tools/verify_submission.py
"""

import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(args, name, expected, output):
    process = subprocess.run([sys.executable, '-X', 'utf8', *args], cwd=ROOT, capture_output=True,
                             text=True, encoding='utf-8', timeout=240)
    (output / name).write_text(process.stdout, encoding='utf-8')
    if process.stderr:
        (output / (name + '.stderr.txt')).write_text(process.stderr, encoding='utf-8')
    ok = process.returncode == expected
    print(f'{name}: exit {process.returncode}, expected {expected}, {"OK" if ok else "FAIL"}')
    return {'command': [sys.executable, *args], 'exit_code': process.returncode,
            'expected_exit_code': expected, 'passed': ok, 'log': name}


def main():
    output = ROOT / 'evidence/logs'
    output.mkdir(parents=True, exist_ok=True)
    checks = [run(['tools/check_kit.py'], 'kit.txt', 0, output),
              run(['main.py', '--mode', 'starter', '--headless', '--scenario', 'all'], 'starter.jsonl', 1, output),
              run(['main.py', '--mode', 'secure', '--headless', '--scenario', 'all'], 'secure.jsonl', 0, output),
              run(['main.py', '--mode', 'secure', '--headless'], 'route-check.jsonl', 0, output),
              run(['main.py', '--mode', 'secure', '--headless', '--commands', 'examples/starter_shift.json'],
                  'profile-cycle-archive.jsonl', 0, output),
              run(['-m', 'unittest', 'discover', '-s', 'tests', '-v'], 'tests.txt', 0, output)]
    results = {}
    for mode in ('starter', 'secure'):
        rows = [json.loads(line) for line in (output / f'{mode}.jsonl').read_text(encoding='utf-8').splitlines()
                if line.startswith('{')]
        results[mode] = [row for row in rows if row.get('operation') == 'trial_result']
    passed = all(row['passed'] for row in checks)
    summary = {'verified_date': '2026-12-13', 'python': sys.version, 'platform': platform.platform(),
               'checks': checks, 'trials': results, 'passed': passed,
               'config_sha256': hashlib.sha256((ROOT / 'src/misc/config.py').read_bytes()).hexdigest()}
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Submission validation: {"PASS" if passed else "FAIL"}')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
