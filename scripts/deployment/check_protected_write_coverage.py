"""Enforce the existing Platform per-file 95% / 94% coverage contract."""
import json
from pathlib import Path
import sys

def check(path):
    files=json.loads(path.read_bytes())['files']
    for suffix in ('nsl_native_test_schema.py','nsl_native_state.py','nex_nsl_protected_write_host.py','nex_nsl_protected_write_ports.py','nex_nsl_policy_snapshot.py','outbox_publication.py'):
        rows=[v['summary'] for name,v in files.items() if name.replace('\\','/').endswith('/'+suffix)]
        if len(rows)!=1:raise ValueError('coverage scope missing or duplicated')
        s=rows[0]
        if s['covered_lines']*100 < s['num_statements']*95 or s['covered_branches']*100 < s['num_branches']*94:
            raise ValueError('Platform coverage threshold failed')
    return 'PASS'

if __name__=='__main__':print(check(Path(sys.argv[1])))
