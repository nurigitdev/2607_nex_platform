"""Explicit dev/test admission loader; never selected by a public NSL Job."""
from dataclasses import dataclass
from pathlib import Path
import platform,sys
from nex_nsl_primary_host import NativePrimaryError

@dataclass(frozen=True)
class AdmittedNativePrimary:
    environment:str
    admission_sha256:str
    source_commit:str
    executable:Path
    expected_binary_sha256:str


def load_native_primary(*,environment,entry,expected_sha256,bundles):
    if environment not in ('local_mock','test'):
        raise NativePrimaryError('$.admission.environment')
    try:
        # The deployment verifier is also the source/binary verifier used by CI.
        # Applications install its reviewed module on the host's explicit path.
        from nsl_native_primary_bundle import admit
        import json
        result=admit(Path(entry),expected_sha256,{k:Path(v)for k,v in bundles.items()})
        if sys.platform=='win32'and platform.machine().lower()in ('amd64','x86_64'):
            target='x86_64-pc-windows-msvc'
        elif sys.platform=='linux'and platform.machine().lower()in ('amd64','x86_64'):
            target='x86_64-unknown-linux-gnu'
        else:raise ValueError()
        pin=result['executables'][target];metadata=json.loads(Path(entry).read_bytes())
        return AdmittedNativePrimary(environment,expected_sha256,metadata['source']['commit'],Path(pin['executable']),pin['expected_binary_sha256'])
    except Exception:raise NativePrimaryError('$.admission.native_primary')from None
