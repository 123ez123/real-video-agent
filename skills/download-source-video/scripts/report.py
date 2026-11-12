"""Export shareable audit records without exposing signed media URLs or raw logs."""
import argparse
import datetime
import json
from pathlib import Path
from urllib.parse import urlparse

from real_video_agent.download_support import digest, write_json


def build_report(roots, reviews=None):
    rows = []
    for root in roots:
        root = Path(root).resolve()
        manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
        for index, item in enumerate(manifest):
            path = root / f'{index:03}' / 'attempt.json'
            d = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'status': 'not_started'}
            meta = d.get('extracted_metadata') or d.get('preflight') or {}
            file = Path(d['file']) if d.get('file') else None
            original_success = d['status'] == 'downloaded_and_decode_verified'
            intact = bool(file and file.is_relative_to(path.parent) and file.is_file() and digest(file) == d.get('sha256')) if original_success else None
            host = urlparse(item['page']).hostname or ''
            channel = ('X' if host in ('x.com', 'twitter.com') else 'YouTube' if host.endswith('youtube.com') or host == 'youtu.be'
                       else 'B站' if host.endswith('bilibili.com') else '官网/其他网站')
            rows.append({
                'channel': channel, 'page_url': item['page'],
                'author': meta.get('uploader') or d.get('observed_author') or item['author'],
                'title': meta.get('title') or d.get('observed_title') or item.get('title'),
                'route': d.get('route'), 'started_utc': d.get('started_utc'), 'finished_utc': d.get('finished_utc'),
                'status': d['status'], 'stage': d.get('stage'), 'failure_category': d.get('failure_category'),
                'size_bytes': d.get('size_bytes'), 'duration_seconds': d.get('duration_seconds'),
                'video_streams': d.get('video_streams', []), 'sha256': d.get('sha256'),
                'decode': d.get('decode') or {'status': 'passed' if original_success else 'not_recorded', 'evidence': 'legacy attempt status; no separate decode log'},
                'hash_rechecked': intact, 'file': str(file) if file else None, 'attempt_record': str(path),
                'quality_policy': d.get('quality_policy'),
                'reuse_permission': item.get('reuse_permission') or d.get('reuse_permission', 'not_determined'),
                'footage_type': item.get('footage_type') or d.get('footage_type', 'unreviewed'),
                'semantic_review': d.get('semantic_review', 'not_performed'),
            })
            for review in reviews or []:
                if review.get('page_url') == item['page'] and review.get('source_url') == item['url']:
                    rows[-1]['source_review'] = review
                    for key in ('author','title','footage_type','reuse_permission'):
                        if review.get(key): rows[-1][key] = review[key]
    return {'generated_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'attempts': len(rows), 'verified_and_unchanged': sum(r['hash_rechecked'] is True for r in rows),
            'unique_byte_hashes': len({r['sha256'] for r in rows if r['hash_rechecked'] is True}),
            'note': '不同哈希不代表不同场景；下载成功不代表事实核验、听审或转载授权。', 'records': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batches', nargs='+')
    parser.add_argument('--out', required=True)
    parser.add_argument('--reviews', help='Explicit source-review annotations; original attempts remain untouched')
    args = parser.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    reviews = json.loads(Path(args.reviews).read_text(encoding='utf-8')) if args.reviews else []
    report = build_report(args.batches,reviews)
    write_json(out / 'records.json', report)
    clean = lambda value: str(value if value is not None else '未知').replace('|', '\\|').replace('\n', ' ')
    lines = ['# 下载审计', '', report['note'], '',
             f"共 {report['attempts']} 条；文件哈希复查通过 {report['verified_and_unchanged']} 条。", '',
             '| 渠道 | 标题 / 作者 | 状态 | 字节数 | 秒 | 分辨率 | 完整解码 |', '|---|---|---|---:|---:|---|---|']
    for r in report['records']:
        resolution = ', '.join(f"{s['width']}×{s['height']}" for s in r['video_streams']) or '未知'
        lines.append('| ' + ' | '.join(map(clean, [r['channel'], f"{r['title']} / {r['author']}",r['status'],r['size_bytes'],r['duration_seconds'],resolution,r['decode']['status']])) + ' |')
    for index,r in enumerate(report['records'],1):
        lines += ['', f"## {index}. {clean(r['title'])}", '', f"原始页面：{r['page_url']}", '',
                  f"作者：{r['author']}；方式：{r['route']}；类别：{r['footage_type']}", '',
                  f"SHA-256：`{r['sha256']}`；当前文件哈希一致：{r['hash_rechecked']}", '',
                  f"解码：{r['decode']['status']}；失败分类：{r['failure_category'] or '无'}", '',
                  f"权利声明：{r['reuse_permission']}", '', f"记录：`{r['attempt_record']}`"]
    (out / 'report.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='records'},ensure_ascii=True))
    return 0 if report['verified_and_unchanged'] == report['attempts'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
