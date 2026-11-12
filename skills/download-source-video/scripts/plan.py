"""Split already-reviewed candidates into bounded batches; never discover or download implicitly."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlparse
from real_video_agent.download_support import write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidates')
    parser.add_argument('--out', required=True)
    parser.add_argument('--chunk-size', type=int, default=10)
    args = parser.parse_args()
    if not 1 <= args.chunk_size <= 10: raise ValueError('chunk-size must be 1..10')
    candidates = json.loads(Path(args.candidates).read_text(encoding='utf-8'))
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 10000: raise ValueError('Expected 1..10000 reviewed candidates')
    seen = set(); unique = []; duplicates = []
    for index, item in enumerate(candidates):
        if not isinstance(item, dict) or not all(isinstance(item.get(k),str) and item[k].strip() for k in ('url','page','author')):
            raise ValueError(f'Candidate {index} requires url/page/author')
        for key in ('url','page'):
            parsed = urlparse(item[key])
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError(f'Candidate {index} requires public HTTPS without embedded credentials')
        identity = (item['url'], item['page'])
        if identity in seen: duplicates.append(index)
        else: seen.add(identity); unique.append(item)
    out = Path(args.out).resolve(); out.mkdir(parents=True, exist_ok=False)
    batches = []
    for start in range(0,len(unique),args.chunk_size):
        name = f'batch-{len(batches):03}.json'; write_json(out/name,unique[start:start+args.chunk_size]);batches.append(name)
    write_json(out/'plan.json',{'input_count':len(candidates),'unique_page_url_pairs':len(unique),'duplicate_indices':duplicates,'batches':batches,
                               'execution':'Run each batch explicitly; inspect restrictions before the next batch. No automatic retries or playlist expansion.'})
    print(json.dumps({'batches':len(batches),'unique':len(unique),'duplicates':len(duplicates)}))
    return 0


if __name__ == '__main__': raise SystemExit(main())
