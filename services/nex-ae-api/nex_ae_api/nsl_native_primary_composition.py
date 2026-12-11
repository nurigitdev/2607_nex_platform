"""The separately admitted dev/test composition; ordinary AE routing is intact."""
from nex_nsl_primary_admission import AdmittedNativePrimary
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_primary_shadow import PythonReplayObserver
from nex_nsl_primary_snapshot_validation import authorize_read
from nex_nsl_primary_validation import delivery_progress
from .nsl_native_primary_delivery import NativeResultDelivery
from .nsl_native_primary_worker import NativePrimaryService,NativePrimaryWorker


def compose_native_primary(*,environment,admission,planning,store,snapshots,nso_bytes,catalog,frame_factory,dispatch,prepare_resume,provider_dispatched,jobs,engine,clock):
    if not isinstance(admission,AdmittedNativePrimary)or environment not in ('local_mock','test')or admission.environment!=environment or admission.admission_sha256!=store.binding['admission_sha256']:
        raise NativePrimaryError('$.composition.admission')
    d=planning.descriptor
    if d['host_admission_sha256']!=admission.admission_sha256 or d['producer_commit']!=admission.source_commit or d['tenant_id']!=store.binding['tenant_id']or d['subject_id']!=store.binding['subject_id']:
        raise NativePrimaryError('$.composition.planning')
    delivery=NativeResultDelivery(environment=environment,store=store,admission_sha256=admission.admission_sha256,current_principal=snapshots.current,authorize_read=authorize_read,validate_plan=planning.validate_compiled,terminal_progress=delivery_progress,clock=clock)
    service=NativePrimaryService(environment=environment,executable=admission.executable,expected_binary_sha256=admission.expected_binary_sha256,admission_sha256=admission.admission_sha256,store=store,frame_factory=frame_factory,dispatch=dispatch,prepare_resume=prepare_resume,provider_dispatched=provider_dispatched,compare=True,snapshots=snapshots,observer=PythonReplayObserver(snapshots=snapshots,nso_bytes=nso_bytes,catalog_document=catalog))
    worker=NativePrimaryWorker(environment=environment,tenant_id=store.binding['tenant_id'],jobs=jobs,engine=engine,resolve_service=lambda *_:service,resolve_delivery=lambda *_:delivery,clock=lambda:clock().isoformat())
    return worker,delivery
