"""Track a player attachment point on one continuous 1080p / 30 fps shot."""
import math
import subprocess
import warnings

import numpy as np

try:
    import cv2
except (ImportError, OSError):
    cv2 = None


WIDTH, HEIGHT = 640, 360
IDENTITY = (0.0, 0.0, 0.0, 1.0)


def _motion(before, after, pivot):
    """Measure motion near the anchor, rejecting inconsistent and occluded points."""
    x, y = np.rint(pivot).astype(int)
    x0, x1 = max(0, x - 75), min(WIDTH, x + 76)
    y0, y1 = max(0, y - 51), min(HEIGHT, y + 52)
    patch = before[y0:y1, x0:x1]
    if min(patch.shape) < 12 or patch.std() < 3:
        return None
    points = cv2.goodFeaturesToTrack(patch, maxCorners=85, qualityLevel=.02,
                                     minDistance=6, blockSize=5)
    if points is None or len(points) < 6:
        return None
    points += np.array([x0, y0], dtype=np.float32)
    params = dict(winSize=(19, 19), maxLevel=2,
                  criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 18, .02))
    moved, fwd, error = cv2.calcOpticalFlowPyrLK(before, after, points, None, **params)
    back, rev, _ = cv2.calcOpticalFlowPyrLK(after, before, moved, None, **params)
    keep = (fwd & rev).ravel().astype(bool)
    keep &= (error.ravel() < 25) & (np.linalg.norm(back - points, axis=2).ravel() < 1.25)
    src, dst = points[keep, 0], moved[keep, 0]
    if len(src) < max(6, .32 * len(points)):
        return None

    # A similarity transform avoids the severe shear of a noisy homography.
    matrix, inliers = cv2.estimateAffinePartial2D(
        src, dst, method=cv2.RANSAC, ransacReprojThreshold=1.65, maxIters=150,
        confidence=.99, refineIters=8)
    if matrix is None or not np.isfinite(matrix).all() or inliers.sum() < max(5, .55*len(src)):
        return None
    valid = inliers.ravel().astype(bool)
    linear = matrix[:, :2]
    offset = linear @ pivot + matrix[:, 2] - pivot
    scale = math.hypot(*linear[:, 0])
    angle = math.degrees(math.atan2(linear[1, 0], linear[0, 0]))
    if not .92 < scale < 1.08 or abs(angle) > 5 or np.linalg.norm(offset) > 20:
        return None
    # A small feature cluster can support translation but not reliable rotation.
    if np.linalg.norm(src[valid].std(axis=0)) < 14:
        offset = np.median(dst[valid] - src[valid], axis=0)
        scale, angle = 1., 0.
    return np.array([offset[0], offset[1], angle, math.log(scale)])


def track(base, ff, start, frames, anchor, strength=1.0):
    """Return (dx, dy, clockwise degrees, scale) per frame, relative to frame zero.

    Call separately for each shot. Rotate and scale around the normalized image
    anchor, then translate by dx/dy in 1920x1080 pixels. Strength ranges from
    zero (locked) to one (full follow). Lost features hold the previous pose.
    """
    if frames < 2 or strength <= 0:
        return [IDENTITY] * max(0, frames)
    if cv2 is None:
        warnings.warn("OpenCV unavailable. Using a fixed player position.")
        return [IDENTITY] * frames
    origin = np.clip(np.asarray(anchor, dtype=float), 0., 1.) * [WIDTH, HEIGHT]
    # Prevent a moving background from carrying the graphic off screen.
    limits = np.array([48., 30., 4.5, math.log(1.08)])
    path = np.zeros((frames, 4))
    args = [str(ff), "-nostdin", "-v", "error", "-threads", "2", "-ss",
            f"{start:.7f}", "-i", str(base), "-map", "0:v:0", "-frames:v", str(frames),
            "-vf", f"scale={WIDTH}:{HEIGHT}:flags=area", "-pix_fmt", "gray",
            "-f", "rawvideo", "pipe:1"]
    try:
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            prev = None
            misses = 0
            for i in range(frames):
                raw = proc.stdout.read(WIDTH * HEIGHT)
                if len(raw) != WIDTH * HEIGHT:
                    path[i:] = path[max(0, i - 1)]
                    break
                img = np.frombuffer(raw, dtype=np.uint8).reshape(HEIGHT, WIDTH)
                if prev is not None:
                    state = path[i - 1]
                    step = _motion(prev, img, origin + state[:2])
                    if step is None:
                        path[i] = state
                        misses += 1
                        # Retain the last clear frame through a short occlusion.
                        # Reacquire locally after 0.75s or an empty starting patch.
                        if misses <= 22 and i > misses:
                            continue
                    else:
                        path[i] = np.clip(state + step, -limits, limits)
                        misses = 0
                prev = img
        if proc.returncode:
            warnings.warn("Incomplete player tracking pass. Check the shot in the preview.")
    except (OSError, cv2.error) as exc:
        warnings.warn(f"Player tracking unavailable. Using a fixed position. {exc}")
        return [IDENTITY] * frames

    # Symmetric smoothing suppresses jitter without a trailing optical delay.
    extended = np.pad(path, ((2, 2), (0, 0)), mode="edge")
    path = sum(w*extended[i:i+frames] for i, w in enumerate([1, 3, 5, 3, 1])) / 13
    path[0] = 0.
    path *= min(1., strength)
    path[:, :2] *= 3.
    path[:, 3] = np.exp(path[:, 3])
    return list(map(tuple, path.tolist()))
