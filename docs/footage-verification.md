# Footage verification

Two silent, real ISS time-lapse extracts were created from NASA **Earth Illuminated**, released 15 April 2014. They are not AI-generated frames or a synthetic slideshow.

- Source page: https://svs.gsfc.nasa.gov/11474/
- Download: https://svs.gsfc.nasa.gov/vis/a010000/a011400/a011474/Earth_Illuminated-540-MASTER_high.mp4
- Usage guidelines: https://www.nasa.gov/nasa-brand-center/images-and-media/
- Credit: NASA Goddard Space Flight Center; NASA/JSC/Image Science and Analysis Laboratory/The Gateway to Astronaut Photography of Earth.

## Media checks

Original: 154.466667 seconds, 25,806,469 bytes, H.264 960×540 at 30 fps. Source audio was excluded from derived clips.

1. `earth-night-aurora.mp4`: source seconds 17–25; 8 seconds. Nighttime Earth, city lights, green aurora; includes a cut between views.
2. `earth-blue-horizon.mp4`: source seconds 111–117; 6 seconds. Blue atmosphere, cloud-covered Earth horizon, bright celestial objects. No unsupported geographical labels used.

Contact sheets were visually inspected at one-second intervals around selected segments. No people, promotional claims, or NASA insignia observed in selected views. ffprobe JSON files preserve codec/duration verification. Clips are muted, with only one video stream. Semantic tags are manually checked, not model-inferred guarantees.

## Rights limits

`public-domain` is a US-government copyright-status shorthand, not a CC0 license. NASA guidelines say content generally is not subject to US copyright, require source acknowledgment, prohibit implied endorsement, and exclude third-party copyright-marked materials. The source page credits NASA/JSC imagery; no third-party imagery rights mark appears for this video. Original soundtrack is not reused. NASA logos, people, promotional uses, and non-US legal contexts can require additional review.

This is an informational technology test. Suggested visible text: “从太空看地球。夜色中，灯光与极光交织。镜头转向蓝色地平线，云层铺展在眼前。” Credit the footage source separately; do not attribute generated narration or factual accuracy to NASA, and do not imply NASA reviewed or endorsed this demo.

## Live research fetch

Official source page fetched directly with HTTP 200; response HTML and headers are saved as `examples/assets/nasa-source.html` and `nasa-source.headers.txt`. `research-fetch.json` records URL/status. These files verify live ingestion, while online_assets.json records provenance, hashes, tags and clip paths.
