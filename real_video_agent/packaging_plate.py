"""Build the approved 16-second, seamless dark-green packaging background."""
import subprocess
import numpy as np


# Positions stay outside the title band and clear of the credit and caption bars.
_DUST = ((85, 195), (323, 147), (560, 212), (788, 111), (991, 184),
         (1167, 137), (176, 542), (441, 595), (694, 537), (938, 602), (1161, 526))


def add_light_dust(luma, phase):
    """Paint tiny soft highlights with continuous, periodic subpixel movement."""
    for index, (x, y) in enumerate(_DUST):
        angle = phase + index * 2.4
        cx = x + 16 * np.sin(angle)
        cy = y + 21 * np.cos(angle)
        left, top = int(cx) - 5, int(cy) - 5
        dy, dx = np.ogrid[top:top+11, left:left+11]
        distance = (dx-cx)**2 + (dy-cy)**2
        strength = 39 + 9*np.sin(angle + .8)
        luma[top:top+11, left:left+11] += strength * (
            np.exp(-distance/1.45) + .54*np.exp(-distance/7.0))


def make_plate(path, fps):
    x = np.arange(1280, dtype="f") / 1280
    y = np.arange(720, dtype="f")[:, None] / 720
    grain = np.random.default_rng(55).uniform(-1.65, 1.65, (720, 1280)).astype("f")
    args = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format", "yuv420p",
            "-video_size", "1280x720", "-framerate", str(fps), "-i", "-", "-c:v",
            "libx264", "-threads", "4", "-preset", "ultrafast", "-qp", "0", str(path)]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
        for index in range(16 * fps):
            phase = 2 * np.pi * index / (16 * fps)
            a = np.exp(-((x-.76-.27*np.sin(phase))/.32)**2 - ((y-.19-.16*np.cos(phase))/.36)**2)
            b = np.exp(-((x-.15-.15*np.cos(phase))/.42)**2 - ((y-.78-.15*np.sin(phase))/.32)**2)
            sheen = np.exp(-((x+.38*y-.82-.30*np.sin(phase))/.095)**2) * (1-.75*y)
            luma = 38 + 21*a + 10*b + 6*sheen + grain
            add_light_dust(luma, phase)
            a, b = a[::2, ::2], b[::2, ::2]
            chroma_grain = grain[::2, ::2] * .35
            for plane in (luma, 128-6*a+4*b+chroma_grain, 124-4*a-6*b+chroma_grain):
                proc.stdin.write(np.rint(plane).astype("uint8").tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Could not render the packaging background")
