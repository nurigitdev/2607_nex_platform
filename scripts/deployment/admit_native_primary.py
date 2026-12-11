"""Verify Native Primary dev/test only bundles and exact successful producer CI identities."""
from pathlib import Path
import argparse
import json
import os
import sys
from urllib.request import Request, urlopen
sys.path.insert(0,str(Path(__file__).resolve().parent))
from nsl_native_primary_bundle import admit, TARGETS, sha, HostBundleError

REPOSITORY='nurigitdev/2607_nex_platform'


def read_entry(path,expected):
    if path.is_symlink() or path.is_junction() or not path.is_file() or not 0<path.stat().st_size<=2_097_152:
        raise HostBundleError('admission input invalid')
    raw=path.read_bytes()
    if len(expected)!=64 or sha(raw)!=expected:raise HostBundleError('trusted admission digest changed')
    return json.loads(raw)


def verify_producer(entry,run,artifacts):
    producer=entry['producer']
    if (run['id']!=producer['run_id'] or run['run_attempt']!=1 or producer['run_attempt']!=1
        or run['head_sha']!=entry['source']['commit'] or run['status']!='completed' or run['conclusion']!='success'
        or run['repository']['full_name']!=REPOSITORY or run['path']!='.github/workflows/nsl-native-primary.yml'):
        raise HostBundleError('producer CI identity changed')
    by_id={row['id']:row for row in artifacts}
    for target in TARGETS:
        pin=entry['targets'][target]['artifact'];actual=by_id.get(pin['id'])
        if (actual is None or actual['name']!='native-primary-host-'+target or actual.get('expired')is not False
            or actual['digest']!=pin['digest'] or actual['size_in_bytes']!=pin['size_in_bytes']):
            raise HostBundleError('producer artifact identity changed')
    return 'PASS'


def github_json(suffix):
    # The only endpoint is the same fixed repository's Actions metadata API.
    # Tokens and signed artifact URLs never enter reports or command output.
    token=os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    headers={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'}
    if token:headers['Authorization']='Bearer '+token
    with urlopen(Request('https://api.github.com/repos/'+REPOSITORY+'/'+suffix,headers=headers),timeout=30)as response:
        raw=response.read(2_097_153)
    if len(raw)>2_097_152:raise HostBundleError('producer metadata limit')
    return json.loads(raw)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--entry',type=Path,required=True)
    p.add_argument('--expected-sha256',required=True)
    p.add_argument('--bundles-root',type=Path)
    p.add_argument('--verify-producer',action='store_true')
    a=p.parse_args()
    try:
        entry=read_entry(a.entry,a.expected_sha256)
        if a.verify_producer:
            run_id=entry['producer']['run_id']
            if type(run_id)is not int or run_id<1:raise HostBundleError('producer run invalid')
            run=github_json(f'actions/runs/{run_id}')
            artifacts=github_json(f'actions/runs/{run_id}/artifacts?per_page=100')['artifacts']
            print(verify_producer(entry,run,artifacts))
        else:
            if a.bundles_root is None:raise HostBundleError('bundle root required')
            print(json.dumps(admit(a.entry,a.expected_sha256,{t:a.bundles_root/t/'bundle'for t in TARGETS}),sort_keys=True))
    except (ValueError,OSError,KeyError,TypeError):
        print('R15-S01 Native Primary dev/test admission rejected',file=sys.stderr);raise SystemExit(1)
