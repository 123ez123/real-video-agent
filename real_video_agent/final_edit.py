"""Version-bound human/host final editor stage, not automatic prose judgement."""
import argparse
import json
from pathlib import Path
from . import script_development as w

ASPECTS={'clarity','rhythm','decision_value','source_fidelity','no_new_claims'}


def begin(project):
    root=Path(project).resolve()
    report=w.check(root)
    if report['reviews']!={'fact':'pass','cold':'pass'}:
        raise ValueError('Final editing starts only after actual current fact and cold passes')
    target=root/'research/final-edit-request.json'
    if target.exists():
        old=json.loads(target.read_text())
        if old['base_sha256']!=report['sha256']:
            raise ValueError('Existing edit request belongs to another revision; preserve it, do not reset')
        return old
    _,plan,brief,evidence=w.inputs(root)
    snapshot={'plan':plan,'brief':brief,'evidence':evidence}
    target.parent.mkdir(exist_ok=True)
    packet={'schema':'final-edit-request/v1','base_sha256':report['sha256'],
            'snapshot':snapshot,'instructions':'An independent final editor must read and polish, preserve claims and source limits, identify changed beats and reasons. After any change, get fresh independent fact/cold reviews. Do not generate audio.'}
    config_path=root/'episode.json';config=json.loads(config_path.read_text()) if config_path.exists() else {}
    if config.get('program_format') != 'multi_item_briefing':
        packet['instructions'] += ' ' + w.PRACTITIONER_OPENING
    target.write_text(json.dumps(packet,ensure_ascii=False,indent=2))
    config['require_final_edit']=True;config_path.write_text(json.dumps(config,ensure_ascii=False,indent=2))
    return packet


def check(root,plan,brief,evidence,sha):
    root=Path(root)
    config_path=root/'episode.json'
    required=(root/'research/final-edit-request.json').exists() or (config_path.exists() and json.loads(config_path.read_text()).get('require_final_edit') is True)
    if not required:return {'enabled':False,'ready':True}
    try:
        request=json.loads((root/'research/final-edit-request.json').read_text())
        final=json.loads((root/'research/final-edit-review.json').read_text())
        old=request['snapshot']
        if w.fingerprint(old['plan'],old['brief'],old['evidence'])!=request['base_sha256']:
            raise ValueError('Corrupt editorial baseline')
        if evidence!=old['evidence']:
            raise ValueError('Research changed during polish; resolve evidence change explicitly')
        if len(old['brief']['beats'])!=len(brief['beats']):
            raise ValueError('Final polish preserves beat identities; restructure via writing stage')
        changed=[i for i,(a,b) in enumerate(zip(old['brief']['beats'],brief['beats'])) if a!=b]
        if final.get('sha256')!=sha or final.get('base_sha256')!=request['base_sha256']:
            raise ValueError('Final editor signature is stale')
        w.text(final.get('editor'),'Final editor identity')
        if w.identity(final['editor'])==w.identity(plan['writer']):
            raise ValueError('Writer cannot sign independent final edit')
        if final.get('method')!='independent_agent_final_edit' or final.get('verdict')!='pass':
            raise ValueError('Actual independent final edit requests revision or is missing')
        if final.get('issues',[]) != []:
            raise ValueError('Final editor has unresolved issues')
        edits=final.get('edits',[])
        if (not isinstance(edits,list) or any(not isinstance(x,dict) or type(x.get('beat_index')) is not int for x in edits)
                or sorted(x['beat_index'] for x in edits)!=changed):
            raise ValueError('Declare every changed beat exactly once')
        for edit in edits:w.text(edit.get('reason'),'Final edit reason')
        observations=final.get('observations',[])
        if (not isinstance(observations,list) or any(not isinstance(x,dict) for x in observations)
                or {x.get('aspect') for x in observations}!=ASPECTS):
            raise ValueError('Final editor must inspect all editorial aspects')
        for o in observations:w.text(o.get('observation'),'Final editor observation')
        return {'enabled':True,'ready':True,'changed_beats':changed,'semantic_verified_by_program':False}
    except (OSError,ValueError,KeyError,TypeError) as exc:
        return {'enabled':True,'ready':False,'blocker':str(exc),'semantic_verified_by_program':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('project');a=p.parse_args()
    print(json.dumps(begin(a.project),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
