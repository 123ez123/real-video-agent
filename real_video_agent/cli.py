import argparse
import json
from pathlib import Path
import shutil
import sys

from .core import ROOT, PipelineError, approve, discover, fetch, clean_text, pipeline, read_json, write_json

NASA_SOURCE = "https://svs.gsfc.nasa.gov/11474/"


def init_demo(project, offline=False):
    project = Path(project).resolve()
    if (project / "project.json").exists():
        raise PipelineError("Project already exists; use run or choose a new project directory")
    project.mkdir(parents=True, exist_ok=True)
    if offline:
        evidence = {"mode": "bundled-source-snapshot", "url": NASA_SOURCE}
    else:
        data, evidence = fetch(NASA_SOURCE, max_bytes=3_000_000)
        if "Earth Illuminated" not in clean_text(data.decode("utf-8")):
            raise PipelineError("Expected official source title not found")
        evidence["mode"] = "live-source-catalog"
    topics = {"topics": [{"id": "earth-demo", "title": "从太空看地球", "url": NASA_SOURCE,
                           "original_title": "Earth Illuminated"}], "evidence": evidence}
    write_json(project / "topics.json", topics)
    source = {"id": "nasa-earth", "title": "NASA Earth Illuminated", "url": NASA_SOURCE}
    if offline:
        source["fixture_file"] = "examples/assets/nasa-source.html"
    config = {"topic": topics["topics"][0], "sources": [source],
              "assets_file": "examples/online_assets.json", "script_provider": "asset-template",
              "tts_provider": "espeak", "speech_speed": 170,
              "template_source_id": "nasa-earth"}
    write_json(project / "project.json", config)
    return {"project": str(project), "topic": config["topic"], "status": "waiting_for_topic_approval"}


def init_project(project, topics_file, topic_id, assets_file, script_file=None, sources_file=None, use_llm=False):
    project = Path(project).resolve()
    if (project / "project.json").exists():
        raise PipelineError("Project already exists; choose a new directory")
    topics = read_json(topics_file)
    candidates = topics.get("topics", [])
    matches = [t for t in candidates if t.get("id") == topic_id]
    if len(matches) != 1:
        raise PipelineError("Select one unique topic ID from the candidate file")
    topic = matches[0]
    if not topic.get("title") or not topic.get("url"):
        raise PipelineError("Selected topic requires title and URL")
    if not script_file and not use_llm:
        raise PipelineError("Supply a reviewed script file or explicitly select --llm")
    sources = read_json(sources_file) if sources_file else [{"id": "source1", "title": topic["title"], "url": topic["url"]}]
    if isinstance(sources, dict):
        sources = sources["sources"]
    config = {"topic": topic, "sources": sources, "assets_file": str(Path(assets_file).resolve()),
              "script_provider": "openai" if use_llm else "reviewed-file", "tts_provider": "espeak"}
    if script_file:
        config["script"] = read_json(script_file)
    project.mkdir(parents=True, exist_ok=True)
    write_json(project / "topics.json", topics)
    write_json(project / "project.json", config)
    return {"project": str(project), "topic": topic, "status": "waiting_for_topic_approval",
            "next_step": "Review project.json and run approve with this exact topic ID"}


def asset_search(query, output):
    import urllib.parse
    url = "https://images-api.nasa.gov/search?" + urllib.parse.urlencode({"q": query, "media_type": "video", "page_size": 10})
    data, evidence = fetch(url, max_bytes=5_000_000)
    reply = json.loads(data)
    candidates = []
    for item in reply.get("collection", {}).get("items", []):
        d = (item.get("data") or [{}])[0]
        candidates.append({"nasa_id": d.get("nasa_id"), "title": d.get("title"), "description": d.get("description"),
                           "asset_manifest_url": item.get("href"), "creator": d.get("center"),
                           "rights_reviewed": False, "license_review_url": "https://www.nasa.gov/nasa-brand-center/images-and-media/"})
    result = {"query": query, "evidence": evidence, "candidates": candidates,
              "next_step": "Review credits, third-party restrictions and usable file URLs; only then add approved assets to registry"}
    write_json(output, result)
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'autopilot':
        from .autopilot import main as autopilot_main
        return autopilot_main(argv[1:])
    if argv and argv[0] == 'episode':
        from .episode import main as episode_main
        return episode_main(argv[1:])
    if argv and argv[0] == 'make-minute':
        parser = argparse.ArgumentParser(description='Render a researched, source-bound one-minute project')
        parser.add_argument('project')
        parser.add_argument('--acquire', action='store_true')
        parser.add_argument('--voice', action='store_true')
        parser.add_argument('--free-online', action='store_true')
        args = parser.parse_args(argv[1:])
        from .minute_pipeline import render
        print(json.dumps(render(args.project, acquire=args.acquire, synthesize=args.voice, free_online=args.free_online), ensure_ascii=False, indent=2))
        return 0
    download_commands = {'download-source': 'acquire.py', 'download-batch': 'batch.py', 'download-doctor': 'check_dependencies.py', 'download-plan': 'plan.py', 'download-report': 'report.py'}
    if argv and argv[0] in download_commands:
        import subprocess
        helper = ROOT / 'skills' / 'download-source-video' / 'scripts' / download_commands[argv[0]]
        if not helper.is_file():
            print('Download skill not found; run from the complete source bundle with editable installation.', file=sys.stderr)
            return 2
        return subprocess.run([sys.executable, str(helper), *argv[1:]]).returncode
    p = argparse.ArgumentParser(description="Auditable real-footage narration agent. Never auto-publishes.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    sub.add_parser('episode', help='Topic-independent agent research and matching workflow')
    sub.add_parser('make-minute', help='One-minute researched project; run make-minute --help')
    for name in download_commands:
        sub.add_parser(name, help="Integrated source download skill; run command --help for options")
    d = sub.add_parser("search-footage", help="Commons thematic discovery, not exact-model evidence")
    d.add_argument("captions")
    d.add_argument("out")
    d.add_argument("--expand", action="store_true")
    d = sub.add_parser("acquire-footage", help="Bounded Commons downloads for manual review")
    d.add_argument("search_file")
    d.add_argument("directory")
    d.add_argument("--per-concept", type=int, default=1)
    d.add_argument("--known-assets")
    d = sub.add_parser("trace-source", help="Verify public YouTube identity metadata, not scene truth")
    d.add_argument("url")
    d.add_argument("--model", required=True)
    d.add_argument("--creator", required=True)
    d.add_argument("--works", required=True, help="JSON object: work name -> aliases")
    d.add_argument("--out", required=True)
    d = sub.add_parser("validate-provenance", help="Validate reviewed model evidence schema, not authenticity")
    d.add_argument("assets")
    d.add_argument("--model", required=True)
    d = sub.add_parser("discover-official", help="Extract static direct videos; official/model claims require review")
    d.add_argument("page_url")
    d.add_argument("directory")
    d.add_argument("--model", required=True)
    d.add_argument("--media-host", action="append", default=[])
    d = sub.add_parser("acquire-official", help="Download up to three selected candidates within strict bounds")
    d.add_argument("directory")
    d.add_argument("--candidate", action="append", required=True)
    d.add_argument("--max-bytes", type=int, default=100_000_000)
    d = sub.add_parser("review-official", help="Import hash-bound human source and timestamped scene review")
    d.add_argument("directory")
    d.add_argument("review_file")
    d = sub.add_parser("prepare-demo-voice", help="Prepare local Chinese speech using existing MeloTTS models")
    d.add_argument("project")
    d.add_argument("--model-dir", required=True)
    d = sub.add_parser("render-demo", help="Render hash-bound reviewed official-demo clips")
    d.add_argument("project")
    nr = sub.add_parser("render-news")
    nr.add_argument("project")
    d = sub.add_parser("discover")
    d.add_argument("--feed", default="https://www.nasa.gov/feed/")
    d.add_argument("--fixture")
    d.add_argument("--out", default="topics.json")
    d = sub.add_parser("search-assets")
    d.add_argument("query")
    d.add_argument("--out", default="asset-candidates.json")
    d = sub.add_parser("init-demo")
    d.add_argument("project")
    d.add_argument("--offline", action="store_true")
    d = sub.add_parser("init-project")
    d.add_argument("project")
    d.add_argument("--topics", required=True)
    d.add_argument("--topic-id", required=True)
    d.add_argument("--assets", required=True)
    d.add_argument("--sources")
    selection = d.add_mutually_exclusive_group(required=True)
    selection.add_argument("--script")
    selection.add_argument("--llm", action="store_true")
    d = sub.add_parser("approve")
    d.add_argument("project")
    d.add_argument("--topic-id", required=True)
    d = sub.add_parser("run")
    d.add_argument("project")
    d.add_argument("--allow-paid", action="store_true", help="Explicitly allow configured metered API requests. No budget meter is implemented.")
    args = p.parse_args(argv)
    try:
        if args.cmd == "prepare-demo-voice":
            from .demo_voice import prepare_voice
            result = prepare_voice(args.project, args.model_dir)
        elif args.cmd == "render-demo":
            from .demo_renderer import render_demo
            result = render_demo(args.project)
        elif args.cmd == "discover-official":
            from .official_media import discover_official
            result = discover_official(args.page_url, args.directory, args.model, args.media_host)
        elif args.cmd == "acquire-official":
            from .official_media import acquire_official
            result = acquire_official(args.directory, args.candidate, args.max_bytes)
        elif args.cmd == "review-official":
            from .official_media import review_official
            result = review_official(args.directory, args.review_file)
        elif args.cmd == "search-footage":
            from .footage_search import discover as discover_footage
            result = discover_footage(args.captions, args.out, expand=args.expand)
        elif args.cmd == "acquire-footage":
            from .footage_acquire import acquire
            result = acquire(args.search_file, args.directory, per_concept=args.per_concept, known_assets=args.known_assets)
        elif args.cmd == "trace-source":
            from .source_trace import trace
            result = trace(args.url, args.model, args.creator, json.loads(args.works), args.out)
        elif args.cmd == "validate-provenance":
            from .model_provenance import validate_model_provenance
            assets = read_json(args.assets).get("assets")
            if not isinstance(assets, list) or not assets or any(not isinstance(asset, dict) for asset in assets):
                raise PipelineError("Expected a nonempty assets list")
            for asset in assets:
                validate_model_provenance(asset, args.model)
            result = {"validated_records": len(assets), "model": args.model,
                      "scope": "Evidence schema only; authenticity, bytes and scene review remain required"}
        elif args.cmd == "render-news":
            from .news_renderer import render_news
            result = render_news(args.project)
        elif args.cmd == "doctor":
            result = {"python": sys.version.split()[0], "ffmpeg": shutil.which("ffmpeg"), "ffprobe": shutil.which("ffprobe"),
                      "no_auto_publication": True, "cloud_tts_requires_key": True}
        elif args.cmd == "discover":
            result = discover(args.feed, args.fixture)
            write_json(args.out, result)
        elif args.cmd == "search-assets":
            result = asset_search(args.query, args.out)
        elif args.cmd == "init-demo":
            result = init_demo(args.project, args.offline)
        elif args.cmd == "init-project":
            result = init_project(args.project, args.topics, args.topic_id, args.assets, args.script, args.sources, args.llm)
        elif args.cmd == "approve":
            result = approve(args.project, args.topic_id)
        else:
            result = pipeline(args.project, args.allow_paid)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (PipelineError, OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
