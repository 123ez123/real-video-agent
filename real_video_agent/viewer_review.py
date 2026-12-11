"""Validate the host's review of a finished audiovisual export."""

import argparse
import json
from pathlib import Path

from .download_support import digest


CONTRACT = (
    'Read docs/final-viewer-review.md. Watch and listen to the exact exported MP4 '
    'from beginning to end as a first-time viewer, then replay any unclear cuts. '
    'Check whether the opening poses a concrete question about the actual task, '
    'whether each important spoken claim matches what is shown and heard. Replay narration joins '
    'and sentence edges for clipped syllables. For model comparisons, check the original test '
    'and before/after visuals, the model labels and settings, and why each rival example explains '
    'the featured model. Check that the logic follows and the last line lands without a scripted '
    'audience question. Explain a concrete production workflow impact grounded in the evidence. '
    'Record timestamped observations for opening, audiovisual, logic and ending. '
    'Use verdict=revise and report the location, issue and fix for anything blocking delivery. '
    'When everything passes, record viewer_review.watched_with_sound=true and '
    'opening_observation, audiovisual_observation, logic_observation and ending_observation '
    'inside viewer_review. Technical QA and draft listening do not substitute for this pass.'
)


def validate_viewer_pass(review):
    """Check the attestation format. Playback and editorial judgment are host duties."""
    viewer = review.get('viewer_review')
    if not isinstance(viewer, dict) or viewer.get('watched_with_sound') is not True:
        raise ValueError('Final viewer review requires full playback with sound')
    observations = ('opening_observation', 'audiovisual_observation',
                    'logic_observation', 'ending_observation')
    for field in observations:
        note = viewer.get(field)
        if not isinstance(note, str) or not note.strip():
            raise ValueError(f'Final viewer review is missing {field}')
    if review.get('issues'):
        raise ValueError('Final viewer review cannot pass with unresolved issues')


def verify(output, review):
    actual = digest(output)
    if review.get('output_sha256') != actual:
        raise ValueError('Final viewer review does not match this export')
    if review.get('verdict') != 'pass':
        raise ValueError('Final viewer review must pass before delivery')
    validate_viewer_pass(review)
    return {'status': 'viewer_review_record_verified', 'output_sha256': actual}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('review', type=Path)
    args = parser.parse_args()
    review = json.loads(args.review.read_text(encoding='utf-8'))
    print(json.dumps(verify(args.output, review), ensure_ascii=False))


if __name__ == '__main__':
    main()
