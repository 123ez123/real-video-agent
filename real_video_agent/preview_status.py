"""Local preview checkpoints and read-only recovery plans, never approvals.

No network requests, credential values, background jobs or production-state
mutations. Preview registration does not render or authorize publication.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from .download_support import digest
from .minute_voice import cached_synthesis, resolve_prosody, resolve_timing, synthesis_config

INPUTS=('episode.json','brief.json','script.json','shot-bank.json',
        'research/evidence.json','voice/timing.json','voice/narration.wav')


def local(root, name):
    path=(root/name).resolve()
    if not path.is_relative_to(root):raise ValueError('Preview paths must stay inside the project')
    return path


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def fingerprint(root, dependencies=()):
    """Missing fixed inputs remain bound, so later creation makes a preview stale."""
    names=set(INPUTS)|set(dependencies)
    names.update(str(p.relative_to(root)) for p in (root/'acquisition').glob('**/source.mp4'))
    return {name:digest(local(root,name)) if local(root,name).is_file() else None for name in sorted(names)}


def voice_plan(root):
    script=read(local(root,'script.json'))
    if not isinstance(script,dict):raise ValueError('Invalid script')
    deliveries=resolve_prosody(script);resolve_timing(script)
    reuse=[];pending=[]
    for i,(text,delivery) in enumerate(zip(script['clauses'],deliveries)):
        config=synthesis_config(script,text,delivery)
        (reuse if cached_synthesis(root,i,config) is not None else pending).append(i)
    return {'total':len(deliveries),'reusable':reuse,'needs_synthesis':pending,
            'provider':script.get('voice_provider','edge-tts'),
            'scope':'Same-index clause cache; insertion/reordering may require additional synthesis',
            'assembly_required':True,'listening_required_after_audio_change':True}


def preflight(project, *, require_remotion=False):
    root=Path(project).resolve();checks=[];plan=None
    for name in ('ffmpeg','ffprobe'):
        checks.append({'name':name,'ok':shutil.which(name) is not None})
    from .font_resolver import resolve_font
    try:resolve_font();font_ok=True
    except (OSError,RuntimeError):font_ok=False
    checks.append({'name':'chinese_font','ok':font_ok})
    try:
        plan=voice_plan(root);checks.append({'name':'voice_inputs','ok':True})
    except (OSError,ValueError,TypeError,KeyError):
        checks.append({'name':'voice_inputs','ok':False})
    if plan:
        compiled=read(local(root,'script.json'))
        for filename,label in [('brief.json','compiled_text_current'),('episode.json','compiled_voice_current')]:
            path=local(root,filename)
            if path.exists():
                try:
                    data=read(path)
                    if not isinstance(data,dict):raise ValueError('Invalid inputs')
                    if filename=='brief.json':
                        ok=[b['text'] for b in data['beats']]==compiled['clauses']
                        if compiled.get('timing_mode')=='natural':
                            ok=ok and [b.get('original_after',{}).get('duration',0) for b in data['beats']]==compiled.get('pauses_after',[0]*len(data['beats']))
                        if compiled.get('voice_provider')=='fish':
                            expected=[b.get('delivery','hook' if i==0 else 'verdict' if i==len(data['beats'])-1 else 'evidence') for i,b in enumerate(data['beats'])]
                            ok=ok and expected==compiled.get('prosody',expected)
                    else:
                        keys=('voice_provider','fish_model','fish_voice_id','elevenlabs_voice_id','elevenlabs_model','elevenlabs_tempo','voice','rate','pitch')
                        ok=all(data[k]==compiled.get(k) for k in keys if k in data)
                except (OSError,ValueError,KeyError,TypeError,AttributeError):ok=False
                checks.append({'name':label,'ok':ok})
    if plan and plan['needs_synthesis'] and plan['provider']=='fish':
        from .fish_voice import api_key,FishVoiceError
        try:api_key();present=True
        except FishVoiceError:present=False
        checks.append({'name':'fish_credential_available','ok':present})
    if plan and plan['needs_synthesis'] and plan['provider']=='elevenlabs':
        from .elevenlabs_feature_voice import api_key
        try:api_key();present=True
        except ValueError:present=False
        checks.append({'name':'elevenlabs_credential_available','ok':present})
    if require_remotion:
        ok=False
        if shutil.which('node'):
            try:
                result=subprocess.run(['node','-e','try{require("os").networkInterfaces()}catch(e){process.exit(1)}'],capture_output=True,timeout=10)
                ok=result.returncode==0
            except (OSError,subprocess.TimeoutExpired):pass
        checks.append({'name':'remotion_network_interface_prerequisite','ok':ok})
    return {'checks':checks,'ready_for_local_work':all(c['ok'] for c in checks),
            'voice':plan,'network_or_account_verified':False,
            'limits':['No account quota/billing or browser render probe; no listening/visual approval.']}


def register_preview(project, artifact, *, dependencies=()):
    root=Path(project).resolve();target=local(root,artifact)
    if not target.is_file() or target.suffix.lower()!='.mp4':raise ValueError('An existing project-local MP4 is required')
    deps=list(dependencies);before=fingerprint(root,deps);sha=digest(target)
    checkpoint=local(root,'flow/preview.json')
    if checkpoint.exists():
        try:prior=read(checkpoint)
        except (OSError,ValueError):raise ValueError('Existing checkpoint is unreadable; preserve and inspect it') from None
        if not isinstance(prior,dict):raise ValueError('Existing checkpoint is invalid')
        if prior.get('sha256')==sha and prior.get('inputs')!=before:
            raise ValueError('Cannot bind an unchanged preview to changed inputs; render a new preview')
    try:
        probe=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type','-of','json',str(target)],capture_output=True,check=True,timeout=30)
        info=json.loads(probe.stdout)
        if not any(s.get('codec_type')=='video' for s in info['streams']):raise ValueError('Preview needs a video stream')
        seconds=float(info['format']['duration'])
        if not 0<seconds<86400:raise ValueError('Invalid preview duration')
        subprocess.run(['ffmpeg','-v','error','-i',str(target),'-f','null','-'],capture_output=True,check=True,timeout=600)
    except (OSError,subprocess.SubprocessError,ValueError,KeyError) as exc:
        raise ValueError('Preview media probe/decode failed') from None
    if before!=fingerprint(root,deps) or sha!=digest(target):raise ValueError('Inputs changed during preview registration')
    value={'schema':'engineering-preview/v1','status':'preview_ready_unreviewed',
           'artifact':str(target.relative_to(root)),'sha256':sha,'seconds':seconds,
           'inputs':before,'dependencies':deps,'technical_decode':'passed',
           'actual_listening_verified':False,'formal_acceptance':False}
    dest=local(root,'flow/preview.json');dest.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.preview-',suffix='.tmp',dir=dest.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,indent=2)
        os.replace(name,dest)
    finally:Path(name).unlink(missing_ok=True)
    return value


def status(project, *, require_remotion=False):
    root=Path(project).resolve();result={'schema':'production-progress/v1','preflight':preflight(root,require_remotion=require_remotion)}
    try:
        state=read(local(root,'flow/state.json'))
        if not isinstance(state,dict):raise ValueError('Invalid controller')
        # Allowlist only labels; don't expose prompts, diagnostics or credentials.
        allowed={'stage':{'research','select','promoted_select','acquire','draft','repair','compile','match','render','review','audio_review','complete','stopped'},'status':{'running','awaiting_agent_tools','needs_attention','complete'}}
        result['formal_controller']={k:state.get(k) if isinstance(state.get(k),str) and state[k] in values else 'unknown' for k,values in allowed.items()}
    except (OSError,ValueError,TypeError):result['formal_controller']={'status':'unavailable'}
    result['preview']={'status':'not_registered'}
    checkpoint=local(root,'flow/preview.json')
    if checkpoint.exists():
        try:
            record=read(checkpoint)
            if not isinstance(record,dict) or record.get('schema')!='engineering-preview/v1':raise ValueError('Unknown checkpoint')
            target=local(root,record['artifact'])
            current=(record['inputs']==fingerprint(root,record['dependencies']) and target.is_file() and record['sha256']==digest(target))
            result['preview']={'status':'preview_ready_unreviewed' if current else 'preview_stale',
                'artifact':record['artifact'],'seconds':record['seconds'],
                'actual_listening_verified':False,'formal_acceptance':False}
        except (OSError,ValueError,KeyError,TypeError):result['preview']={'status':'invalid_checkpoint'}
    plan=result['preflight']['voice']
    stale_compile=any(not c['ok'] and c['name'].startswith('compiled_') for c in result['preflight']['checks'])
    result['next_action']=('compile_current_brief' if stale_compile else
                          'repair_voice_inputs' if plan is None else
                          'resolve_preflight_blockers' if not result['preflight']['ready_for_local_work'] else
                          'generate_changed_clauses' if plan['needs_synthesis'] else
                          'reuse_voice_and_check_assembly_then_listen')
    return result



def readable(result):
    """A compact status view; counts are completed cache checks, not fake ETA."""
    pre=result.get('preflight',result);voice=pre.get('voice')
    lines=['工程进度（不代表正式验收）']
    labels={'preview_ready_unreviewed':'预览可查看，尚未听审/验收','preview_stale':'预览已过期，需要返修','not_registered':'尚未登记预览','invalid_checkpoint':'预览记录无效'}
    if 'preview' in result:lines.append('预览：'+labels[result['preview']['status']])
    if voice:
        lines.append(f"配音缓存：{len(voice['reusable'])}/{voice['total']} 段可复用；{len(voice['needs_synthesis'])} 段需生成")
        if voice['needs_synthesis']:lines.append('需生成段号：'+', '.join(str(i+1) for i in voice['needs_synthesis']))
    failed=[c['name'] for c in pre.get('checks',[]) if not c['ok']]
    lines.append('开工检查：'+('需处理 '+', '.join(failed) if failed else '本地前置检查通过；未验证账户额度或实际听审'))
    if 'next_action' in result:lines.append('下一步：'+result['next_action'])
    return '\n'.join(lines)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['status','preflight','register'])
    parser.add_argument('project');parser.add_argument('--artifact')
    parser.add_argument('--dependency',action='append',default=[])
    parser.add_argument('--require-remotion',action='store_true')
    parser.add_argument('--text',action='store_true',help='Show compact human-readable progress')
    args=parser.parse_args(argv)
    try:
        if args.action=='register':
            if not args.artifact:parser.error('register requires --artifact')
            result=register_preview(args.project,args.artifact,dependencies=args.dependency)
        else:result=(status if args.action=='status' else preflight)(args.project,require_remotion=args.require_remotion)
    except (ValueError,OSError,TypeError):parser.exit(2,'Invalid project or preview inputs; no approval/state changed.\n')
    print(readable(result) if args.text and args.action!='register' else json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
