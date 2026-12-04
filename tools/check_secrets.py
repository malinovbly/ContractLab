"""Check selected public artifacts against actual private installation secrets; no values printed."""

import json
import os
from pathlib import Path
import subprocess
import re

ROOT=Path(__file__).resolve().parents[1]
NAMES={'master-key','operator-password','db-password','demo-alice','demo-bob','demo-admin','cli-token','test-ci-token'}


def main() -> None:
    secrets=set()
    for key, value in os.environ.items():
        if re.search(r"(?:TOKEN|SECRET|PASSWORD|API_KEY)$", key, re.I) and len(value) >= 16:
            secrets.add(value.encode())
    for directory in (ROOT/'.local').glob('contractlab-*'):
        if directory.is_dir():
            for file in directory.iterdir():
                if file.is_file() and file.name in NAMES:
                    value=file.read_bytes().strip()
                    if len(value)>=16:secrets.add(value)
    paths=subprocess.run(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT,capture_output=True,check=True).stdout.split(b'\0')
    violations=[];checked=0
    for raw in paths:
        if not raw:continue
        path=ROOT/raw.decode('utf-8');content=path.read_bytes();checked+=1
        if any(value in content for value in secrets):violations.append(path.relative_to(ROOT).as_posix())
    # Sanitized reports only; raw request traces and private backups are deliberately not public.
    for file in [ROOT/'work/playwright-results.json',ROOT/'work/backend.xml',ROOT/'work/npm-sbom.json']:
        if file.exists():
            checked+=1
            if any(value in file.read_bytes() for value in secrets):violations.append(file.name)
    result={'checked_files':checked,'private_values_checked':len(secrets),'violations':violations,'scope':'Known actual installation secrets; not a universal PII detector'}
    (ROOT/'docs/evidence/secret-scan.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result))
    if violations:raise SystemExit(1)


if __name__=='__main__':main()
