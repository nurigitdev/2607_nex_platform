from copy import deepcopy
import pytest
from r15_s03_support import watch, admission, replay, LIMITS
from nex_nsl_watch import WatchError, ReplayWatchObserver, WatchLimits
from nex_nsl_watch.model import canonical, digest


def test_dictionary_nodes_are_refused_before_building_pending_stack():
    with pytest.raises(WatchError):canonical({'a':1,'b':2},WatchLimits(1,100,10,2))


@pytest.mark.parametrize('field,value',[('skill_id','OTHER.SKILL'),('expected_semantic_hash','sha256:'+'f'*64)])
def test_recomputed_job_digest_does_not_replace_original_binding(field,value):
    d,b,s=replay();w=watch({'case':'read_replay'});frame=deepcopy(d['frame']);frame['job'][field]=value
    o=ReplayWatchObserver(watch=w,admission=admission(),case_id='case',snapshots=s,nso_bytes=bytes.fromhex(d['nso_hex']),catalog_document=d['catalog'],job_sha256=digest(canonical(frame['job'],LIMITS)))
    with pytest.raises(WatchError):o(frame,d['result']['execution'])
    assert w.report()['status']=='ERROR'


@pytest.mark.parametrize('field,value',[('admission_sha256','0'*64),('backend_profile','LIMITED_READ_PRIMARY')])
def test_other_admission_or_execution_profile_cannot_feed_watch(field,value):
    d,b,s=replay();b[field]=value
    with pytest.raises(WatchError):ReplayWatchObserver(watch=watch({'case':'read_replay'}),admission=admission(),case_id='case',snapshots=s,nso_bytes=bytes.fromhex(d['nso_hex']),catalog_document=d['catalog'],job_sha256=digest(canonical(d['frame']['job'],LIMITS)))
