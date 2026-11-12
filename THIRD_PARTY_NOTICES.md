# Third-party components and media

- NASA Earth Illuminated: NASA/JSC imagery, governed by NASA media-use guidelines; not a CC0 grant. Media and derivatives are not included in this Git source repository. See examples/online_assets.json and docs/footage-verification.md for historical provenance.
- eSpeak NG: open-source speech synthesizer; underlying project GPL-3.0. `espeakng-loader==0.2.4` is installed from PyPI as a separate runtime dependency. Its wheel/binaries are not included in this source delivery. Review its distributed license and source obligations if bundling it yourself. Source: https://github.com/espeak-ng/espeak-ng and https://pypi.org/project/espeakng-loader/0.2.4/ .
- FFmpeg: external system dependency, not bundled. Build options and linked codecs affect distribution license obligations. Source: https://ffmpeg.org/legal.html .
- Noto Sans CJK: external installed font; not bundled. Source: https://github.com/notofonts/noto-cjk .
- OpenMontage and VideoSeek: AGPL-3.0 projects independently inspected/tested. Their source/runtime is not bundled or copied into the agent. Public interface adapters are original code. See docs/official-framework-tests.md for fixed upstream versions and tests.

Do not assume software licensing grants rights to third-party video, music, logos, people or product screenshots. Asset usage must be independently reviewed.
