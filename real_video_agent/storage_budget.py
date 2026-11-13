"""Conservative scratch-space planning, not a guarantee of final encode size."""
import math
import shutil
from pathlib import Path


def render_storage_check(project, duration_seconds):
    if isinstance(duration_seconds,bool) or not isinstance(duration_seconds,(int,float)) or not math.isfinite(duration_seconds) or duration_seconds<=0:
        raise ValueError('Render duration must be positive and finite')
    # Both lossless segments and concatenated picture coexist. Reserve room for
    # audio, the final encode and review frames; never delete older work here.
    required=math.ceil(duration_seconds*48_000_000+1_000_000_000)
    root=Path(project).resolve();free=shutil.disk_usage(root).free
    report=dict(free_bytes=free,required_bytes=required,passed=free>=required,
                basis='48 MB per second scratch + 1 GB reserve; conservative estimate',
                project=str(root))
    if not report['passed']:
        raise ValueError(f'Insufficient render space: {free} free, {required} estimated required bytes. Resume the project on a larger volume; do not discard evidence.')
    return report
