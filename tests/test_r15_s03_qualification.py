"""Original host/wheel/corpus end-to-end Watch driver and trust failures."""
from pathlib import Path
import importlib.util
import os
import runpy
import sys
from types import SimpleNamespace
import pytest
from r15_s03_support import ROOT


def module():
    spec=importlib.util.spec_from_file_location('watch_qualification',ROOT/'services/nsl-watch/verify.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def inputs():
    path=os.environ.get('NEX_R15_S03_QUALIFICATION_CONFIG')
    if not path:pytest.skip('original artifact/Oracle consumer configured separately')
    import json
    return json.loads(Path(path).read_bytes())


def test_original_artifacts_produce_complete_watch_and_identical_oracle_runs(tmp_path,monkeypatch):
    c=inputs();args=['verify.py']
    for key in ('nsl-source','oracle','wheel','linux','windows'):args+=['--'+key,c[key]]
    args+=['--output',str(tmp_path/'watch')];monkeypatch.setattr(sys,'argv',args)
    runpy.run_path(str(ROOT/'services/nsl-watch/verify.py'),run_name='__main__')
    import json
    proof=json.loads((tmp_path/'watch/proof.json').read_bytes());assert proof['cases']==10 and proof['oracle_repeat_identical']and proof['production_acceptance']=='DEFERRED'


def test_reference_wheel_and_import_origin_are_checked(tmp_path,monkeypatch):
    m=module();bad=tmp_path/'bad.whl';bad.write_bytes(b'bad')
    with pytest.raises(AssertionError):m.verify_reference(bad)
    c=inputs()
    monkeypatch.setitem(sys.modules,'nsl.fake',SimpleNamespace(__file__='/outside/nsl.py'))
    with pytest.raises(AssertionError):m.verify_reference(Path(c['wheel']))
