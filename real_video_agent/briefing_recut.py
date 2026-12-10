"""Re-edit picture against a locked, already-delivered EZ briefing soundtrack."""
import re
import subprocess
import shutil
import tempfile
from pathlib import Path

from .briefing_film import coverage, local
from .briefing_preview import read, sha, write
from .viewer_review import validate_viewer_pass

FPS = 24
CHANNEL = 'EZ'
WRONG_NAME = re.compile(r'(?<![A-Za-z])E[.\s]*J(?![A-Za-z])', re.I)


def check_brand(text, graphics=False):
    for match in WRONG_NAME.finditer(text):
        prefix = text[max(0,match.start()-16):match.start()]
        if graphics or re.search(r'(我是|我叫|频道|主持人|大家好)[， ,：:]*$',prefix):
            raise ValueError('Incorrect EZ presenter identity in copy or graphics')


def check_editorial_holds(shots):
    hold = static = total = 0.
    for duration, moving in shots:
        total += duration
        hold = 0. if moving else hold + duration
        static += 0. if moving else duration
        if hold > 5.00001:
            raise ValueError('More than five continuous seconds of cards or stills; add action footage')
    if not total or static / total > .20001:
        raise ValueError('Excessive static footage in EZ news briefing')


def validate(plan):
    check_brand(plan['script'])
    check_brand(plan['captions'], graphics=True)
    if plan['channel'] != CHANNEL:
        raise ValueError('Incorrect EZ presenter identity in copy or graphics')
    total = plan['frames']
    if type(total) is not int or total <= 0:
        raise ValueError('Expected a positive timeline frame count')
    previous = 0
    story_motion = {}
    rows = []
    for shot in plan['shots']:
        end = shot['end_frame']
        if type(end) is not int or not previous < end <= total:
            raise ValueError('Invalid cut boundary')
        kind = shot['kind']
        if kind not in ('footage', 'still', 'plate'):
            raise ValueError('Unknown cut type')
        moving = kind == 'footage'
        story = shot['story']
        story_motion[story] = story_motion.get(story, False) or moving
        if not shot['observation'].strip() or (kind != 'plate' and not shot['source_url'].startswith('https://')):
            raise ValueError('Describe the inspected action or source image and its provenance')
        rows.append(dict(kind='video' if moving else 'image', start=previous/FPS, end=end/FPS,
                         motion_class='official_demo', motion_observation=shot['observation']))
        previous = end
    if previous != total or not all(story_motion.values()):
        raise ValueError('Every story needs source footage and the full audio timeline must be covered')
    check_editorial_holds([(r['end']-r['start'],r['kind']=='video') for r in rows])
    return coverage(dict(shots=rows, dynamic_policy=dict(max_static_ratio=.2)), total/FPS)


def render(project, destination):
    root = Path(project).resolve()
    target = Path(destination).resolve()
    if target.exists():
        raise FileExistsError(target)
    plan_hash = sha(root/'cut.json')
    plan = read(root/'cut.json')
    motion = validate(plan)
    locked = local(root, plan['original'])
    if sha(locked) != plan['original_sha256']:
        raise ValueError('Locked master changed')
    def run(args):
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y',*map(str,args)],check=True)
    def duration(path, stream):
        raw = subprocess.check_output(['ffprobe','-v','error','-select_streams',stream,
            '-show_entries','stream=duration','-of','csv=p=0',str(path)])
        return float(raw.strip())
    if abs(duration(locked,'a:0') - plan['frames']/FPS) > 1/FPS:
        raise ValueError('Locked audio and shot timeline differ')
    checked = {}
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        (work/'titles.ass').write_text(plan['captions'], encoding='utf-8')
        previous = 0
        for index, shot in enumerate(plan['shots']):
            media = local(root,shot['file'])
            if media not in checked:
                checked[media] = sha(media)
            if checked[media] != shot['sha256']:
                raise ValueError('Shot media changed')
            frames = shot['end_frame'] - previous
            previous = shot['end_frame']
            offset = shot.get('offset',0)
            if offset < 0:
                raise ValueError('Negative source offset')
            if shot['kind'] == 'still':
                args = ['-loop','1','-framerate',FPS]
            else:
                if offset + frames/FPS > duration(media,'v:0') + .04:
                    raise ValueError('Source ends before planned cut')
                args = ['-ss',offset]
            vf='fps=24,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1'
            run([*args,'-i',media,'-an','-vf',vf,'-frames:v',frames,'-threads',2,'-c:v','libx264','-preset','veryfast','-crf',17,'-pix_fmt','yuv420p',work/f'{index}.mp4'])
        (work/'cuts.txt').write_text(''.join(f"file '{i}.mp4'\n" for i in range(len(plan['shots']))))
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','concat','-safe','0','-i','cuts.txt',
            '-i',str(locked),'-vf','ass=titles.ass','-map','0:v','-map','1:a:0','-c:v','libx264',
            '-threads','3','-preset','veryfast','-crf','18','-c:a','copy','-movflags','+faststart','film.mp4'],cwd=work,check=True)
        master = work/'film.mp4'
        if abs(duration(master,'v:0')-plan['frames']/FPS)>.01:
            raise ValueError('Frame coverage mismatch after export')
        run(['-xerror','-i',master,'-map','0:v','-map','0:a','-f','null','-'])
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as stream:
            staged = Path(stream.name)
        try:
            shutil.copyfile(master, staged)
            staged.replace(target)
        finally:
            staged.unlink(missing_ok=True)
    if sha(root/'cut.json') != plan_hash:
        raise ValueError('Cut decisions changed during rendering')
    report=dict(plan_sha256=plan_hash,renderer='real_video_agent.briefing_recut',channel=CHANNEL,
                original_sha256=sha(locked),output_sha256=sha(target),coverage=motion,
                status='awaiting_visual_review',audio_stream_copied=True,viewer_review_required=True)
    write(root/'cut-receipt.json',report)
    return report

def verify(project, destination):
    root = Path(project)
    receipt = read(root/'cut-receipt.json')
    review = read(root/'cut-review.json')
    actual = sha(Path(destination))
    if (receipt.get('renderer') != 'real_video_agent.briefing_recut'
            or receipt.get('output_sha256') != actual or review.get('output_sha256') != actual
            or receipt.get('plan_sha256') != sha(root/'cut.json')):
        raise ValueError('Current export, cut plan, and independent review must match')
    if review.get('verdict') != 'pass' or not str(review.get('reviewer','')).strip():
        raise ValueError('Current output still needs independent visual review')
    if not all(isinstance(review.get(key),str) and review[key].strip()
               for key in ('branding_observation','footage_observation','audio_observation')):
        raise ValueError('Record checks of rendered identity, narrative motion and sound')
    if receipt.get('viewer_review_required'):
        validate_viewer_pass(review)
    return dict(status='reviewed_private_cut', output_sha256=actual)
