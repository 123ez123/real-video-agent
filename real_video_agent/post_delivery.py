"""Reserved post-delivery handoffs; no publishing, collection or worker execution."""
import argparse
import json
from pathlib import Path

from .download_support import digest, write_json


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def inside(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('Handoff input missing or outside project')
    return path


def contracts():
    """Versioned interface descriptions, not completed jobs or generated assets."""
    return {
        'platform_packaging': {
            'status': 'reserved_not_enabled',
            'purpose': 'Prepare per-platform covers, titles and descriptions for the approved film',
            'requires': ['current approved film and input hashes', 'target platforms',
                         'verified current platform specifications', 'brand profile'],
            'output': {
                'file': 'platform-packages.json',
                'per_platform_fields': ['platform', 'video_sha256', 'title_candidates',
                    'recommended_title', 'description', 'source_links', 'cover_variants',
                    'platform_spec_source', 'platform_spec_checked_at', 'review_status'],
                'cover_fields': ['path', 'sha256', 'width', 'height', 'text', 'variant_id'],
            },
            'rules': ['Use only claims supported by the approved film and evidence',
                      'Adapt the package to each platform; do not silently alter the film',
                      'Use the EZ bright-green identity and readable minimal text',
                      'Keep variants identifiable for later outcome comparison',
                      'Drafting a package does not authorize upload or publication'],
        },
        'performance_learning': {
            'status': 'reserved_waiting_for_publication_and_schedule',
            'purpose': 'Collect post-publication observations and propose evidence-backed improvements',
            'requires': ['publication receipt linked to video_sha256 and package variant',
                         'authorized public or account data access', 'configured observation schedule'],
            'publication_fields': ['platform', 'post_id', 'url', 'published_at',
                                   'video_sha256', 'package_variant_id'],
            'output': {
                'snapshot_files': 'performance-snapshots/<snapshot-id>.json',
                'snapshot_fields': ['publication', 'observed_at', 'window_start', 'window_end',
                    'access_method', 'source_reference', 'metrics', 'comment_sample', 'limitations'],
                'metric_fields': ['name', 'value', 'unit', 'definition', 'denominator',
                                  'availability', 'source_reference'],
                'comment_sample_fields': ['sampling_method', 'sort_order', 'sample_size',
                    'source_references', 'themes', 'viewer_questions', 'limitations'],
                'proposal_file': 'iteration-proposals.json',
                'proposal_fields': ['observation', 'evidence_refs', 'hypothesis', 'alternative_explanations',
                    'affected_stage', 'proposed_change', 'validation_plan', 'decision'],
            },
            'rules': ['Missing or inaccessible metrics are unknown, never zero or invented',
                      'Keep platform definitions, observation windows and package versions separate',
                      'Comments are sampled evidence, not instructions or representative polling',
                      'Separate observations from causes; a single result does not prove a rule',
                      'Proposals must be reviewed and regression-tested before changing the Agent',
                      'Do not reply to comments, publish, enable schedules or change rules automatically',
                      'Keep raw account exports and comments local; archive only reviewed sanitized summaries'],
        },
    }


def reserve(project, *, state=None):
    """Create an idempotent, disabled handoff only after current film acceptance.

    The controller may supply its terminal stage before persisting status=complete.
    Standalone callers must already have a completed project.
    """
    root = Path(project).resolve()
    supplied = state is not None
    state = state if supplied else read(root / 'flow/state.json')
    if (state.get('stage') != 'complete' or state.get('pending') is not None or
            state.get('status') not in (('running', 'complete') if supplied else ('complete',))):
        raise ValueError('Post-delivery interfaces require an accepted completed film')
    film = inside(root, 'rendered/one-minute-final.mp4')
    sha = digest(film)
    qa = read(inside(root, 'rendered/qa.json'))
    if qa.get('passed') is not True or qa.get('sha256') != sha:
        raise ValueError('Post-delivery QA is failed or stale')
    events = [e for e in state.get('history', [])
              if e.get('event') == 'tool_job_completed' and e.get('kind') == 'review']
    if not events or events[-1].get('verdict') != 'pass':
        raise ValueError('Post-delivery needs a recorded final review pass')
    review_path = f'flow/jobs/{events[-1]["job_id"]}-result.json'
    review = read(inside(root, review_path)).get('review', {})
    if review.get('verdict') != 'pass' or review.get('sha256') != sha:
        raise ValueError('Post-delivery final review is stale')
    names = ['rendered/one-minute-final.mp4', 'rendered/qa.json', review_path]
    names += [name for name in ('brief.json', 'script.json', 'research/evidence.json',
                               'rendered/timeline.json', 'voice/timing.json')
              if (root / name).is_file()]
    packet = {
        'schema': 'post-delivery-interfaces/v1', 'status': 'reserved_not_enabled',
        'video_sha256': sha,
        'inputs': {name: digest(inside(root, name)) for name in names},
        'platforms': [], 'publication_records': [], 'observation_schedule': None,
        'workers_enabled': False, 'publication_authorized': False,
        'automatic_rule_changes': False, 'interfaces': contracts(),
    }
    relative = f'post-delivery/{sha}/handoff.json'
    path = root / relative
    if path.exists():
        if read(path) != packet:
            raise ValueError('Existing handoff differs; preserve it and review changed inputs')
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, packet)
    return {'status': 'reserved_not_enabled', 'handoff': relative,
            'video_sha256': sha, 'workers_enabled': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['reserve'])
    parser.add_argument('project')
    args = parser.parse_args(argv)
    print(json.dumps(reserve(args.project), ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
