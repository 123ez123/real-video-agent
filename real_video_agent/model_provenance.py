"""Evidence gate for footage presented as a particular AI model's output.

A shared topic or visual similarity is never sufficient. The reviewer must bind
an original creator's result to the named model and exact on-screen work. This
records an attributed creator claim, not a claim we executed the model ourselves.
"""
import re
from urllib.parse import urlparse
from .core import PipelineError


def validate_model_provenance(asset, expected_model):
    proof=asset.get('model_provenance',{})
    if not isinstance(proof, dict) or not isinstance(expected_model, str) or not expected_model.strip():
        raise PipelineError('Model-demo footage needs a named model and evidence object')
    required=('model','creator','primary_source_url','work','evidence_quote','evidence_source_url','reviewer','source_video_sha256','asset_sha256')
    if any(not isinstance(proof.get(k),str) or not proof[k].strip() for k in required):
        raise PipelineError('Model-demo footage needs complete creator/model/work evidence')
    for key in ('source_video_sha256', 'asset_sha256'):
        if not re.fullmatch(r'[0-9a-f]{64}', proof[key]):
            raise PipelineError('Model-demo evidence requires lowercase SHA256 digests')
    for key in ('primary_source_url', 'evidence_source_url'):
        try:
            url = urlparse(proof[key])
            valid = url.scheme == 'https' and bool(url.hostname) and not url.username and not url.password and url.port in (None, 443)
        except ValueError:
            valid = False
        if not valid:
            raise PipelineError('Model-demo evidence requires public HTTPS source URLs')
    if proof['model'].strip().casefold()!=expected_model.strip().casefold():
        raise PipelineError('Footage model/version does not match narration')
    if proof.get('source_identity_reviewed') is not True or proof.get('on_screen_result_reviewed') is not True:
        raise PipelineError('Unverified original-source identity or scene; do not use a thematic substitute')
    if proof.get('evidence_type') not in ('original-creator-demonstration','published-execution-trace'):
        raise PipelineError('Topic tags, search snippets and secondary reposts do not prove model-output provenance')
    if proof.get('is_illustrative_substitute') is not False:
        raise PipelineError('Illustrative stock footage is forbidden in model-output mode')
    return proof
