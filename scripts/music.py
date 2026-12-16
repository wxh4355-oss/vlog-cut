"""Beat cues and the stereo soundtrack. Paths refer to local media; times are seconds."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import warnings
import numpy as np
from scipy import signal, ndimage, fft

SR = 48000
HZ = 250                 # 4 ms onset analysis hop


def _run(ff, args, data=None):
    p = subprocess.run([str(ff), '-nostdin', '-hide_banner', '-nostats', *map(str, args)],
                       input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError(p.stderr.decode(errors='replace')[-900:])
    return p


def _read(ff, path, start=0, dur=None, mono=False):
    args = ['-v', 'error', '-ss', max(0, start), '-i', path]
    if dur is not None:
        args += ['-t', dur]
    args += ['-map', '0:a:0', '-ar', 12000 if mono else SR, '-ac', 1 if mono else 2,
             '-f', 'f32le', '-']
    data = np.frombuffer(_run(ff, args).stdout, dtype='<f4')
    if not len(data):
        raise ValueError(f'Empty audio in {path} at {start:.3f}s')
    return data if mono else data.reshape(-1, 2)


def _bands(wav):
    """Window in chunks so a longer track doesn't allocate its entire spectrogram."""
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(wav, 240), 480)[::48]
    window = np.hanning(480).astype('f')
    ramps, energies = [], []
    prev = None
    for k in range(0, len(frames), 4096):
        mag = abs(fft.rfft(frames[k:k+4096] * window))
        log = np.log(.2 + mag)
        growth = np.maximum(0, np.diff(log, axis=0, prepend=prev if prev is not None else log[:1]))
        splits = [1, 5, 13, 84]   # 25 / 125 / 325 / 2100 Hz
        ramps.append(np.add.reduceat(growth, splits, axis=1))
        energies.append(np.sqrt(np.add.reduceat(mag**2, splits, axis=1)))
        prev = log[-1:].copy()
    flux = np.concatenate(ramps)
    rms = np.concatenate(energies)
    flux /= np.maximum(.03, np.percentile(flux, 95, axis=0))
    rms /= np.maximum(.03, np.percentile(rms, 95, axis=0))
    onsets = flux @ np.array([.32, .19, .17, .32], dtype='f')
    onsets = np.maximum(0, onsets - ndimage.uniform_filter1d(onsets, 25))
    return onsets, rms


def _tempo(onset, forced_bpm, forced_phase):
    # Add support from octave/subdivision pulses. Downweight fast double-time
    # solutions by preferring tempos near the comfortable centre of the range.
    n = fft.next_fast_len(max(65536, len(onset) * 12))
    spectrum = abs(fft.rfft(onset - onset.mean(), n))
    unit = 60 * HZ / n
    bins = np.arange(int(69 / unit), int(186 / unit))
    score = (spectrum[bins] + .7*spectrum[2*bins] + .3*spectrum[3*bins] +
             .2*spectrum[4*bins]) * np.exp(-.62*np.log(bins*unit/119)**2)
    # A strong slower pulse at half the candidate rate often means every
    # other predicted beat is empty, especially on sparse, slow tracks.
    score -= .39*np.minimum(spectrum[bins], spectrum[bins//2])
    bpm = forced_bpm or bins[np.argmax(score)] * unit
    if not forced_bpm and abs(bpm - round(bpm)) * len(onset) / (HZ * bpm) < .030:
        bpm = round(bpm)
    if not .1 < bpm < 600:
        raise ValueError('Check BPM')
    beat = 60 / bpm
    # Fold the transient train into one pulse and find the strongest phase.
    count = max(1, round(HZ * beat))
    phases = np.rint(np.arange(len(onset)) * count / (beat*HZ)).astype(int) % count
    folded = np.bincount(phases, weights=onset, minlength=count)
    profile = ndimage.gaussian_filter1d(folded, 3.1, mode='wrap')
    phase = (np.argmax(profile) * beat / count + .006) % beat
    if min(phase, beat - phase) < .014:
        phase = 0
    if forced_phase is not None:
        phase = forced_phase % beat
    salience = score.max() / max(.0001, np.median(score))
    contrast = profile.max() / max(.0001, profile.mean())
    confidence = np.clip(min((salience - 1.9) / 4, (contrast - 1.2) / 1.35,
                             len(onset) / (12*HZ)), 0, 1)
    return float(bpm), float(phase), float(confidence)


def _lifts(onset, levels, grid, beat):
    """Candidate phrase changes ranked by sustained lift, bass and first hit."""
    # Compare comparable windows on opposite sides of each pulse.
    win = int(round(4*HZ*beat))
    energy = np.minimum(levels, 1.4) @ np.array([.43, .16, .12, .29], 'f')
    energy += .46*np.minimum(2, onset)
    series = np.cumsum(np.r_[0., energy], dtype='d')
    candidates = []
    for t in grid:
        i = round(HZ*t)
        if i < win*.62 or i+win > len(energy):
            continue
        a = max(0, i-win)
        before = (series[i] - series[a]) / (i-a)
        after = (series[i+win] - series[i]) / win
        change = after - before
        accent = np.max(onset[max(0, i-10):i+12])
        if change > .05 and after > .27:
            score = change + .18*after + .055*min(2., accent)
            candidates.append((score, t))
    out = []
    for _, t in sorted(candidates, reverse=True):
        if all(abs(t-z) > 7.5*beat for z in out):
            out.append(round(float(t), 4))
    return out[:16]


def analyze(path, ff, bpm=None, phase=None):
    """Return tempo, beat grid, chronological attacks and ranked drop candidates.

    Override BPM and/or first-beat offset in seconds, e.g. after auditioning.
    A low confidence signals an unreliable global pulse; use actual hits instead.
    For near silence the default 120 BPM is only a placeholder with no beats.
    """
    wav = _read(ff, path, mono=True)
    duration = len(wav) / 12000
    onset, levels = _bands(wav)
    quiet = onset.max() < .001 or levels.max() < .01
    tempo, start, confidence = _tempo(onset, bpm or (120 if quiet else None), phase)
    grid = np.arange(start, duration, 60/tempo) if bpm or not quiet else np.array([])
    peaks, _ = signal.find_peaks(onset, distance=round(.12*HZ),
                                 height=max(.01, np.percentile(onset, 97.5)))
    hits = (peaks/HZ + .006)
    return dict(duration=duration, bpm=round(tempo, 5), phase=round(start, 5),
                confidence=round(confidence, 3), beats=grid.round(5).tolist(),
                hits=hits[hits < duration].round(4).tolist(),
                drops=_lifts(onset, levels, grid, 60/tempo))


def _n(seconds):
    return round(SR*seconds)


def _amp(db):
    return 10**(db/20)


def _fade(x, a, b):
    for array, duration in ((x, a), (x[::-1], b)):
        samples = min(_n(duration), len(x)//2)
        if samples > 0:
            array[:samples] *= np.sin(np.linspace(0, np.pi/2, samples))[:, None]**2
    return x


def _put(target, x, offset):
    first = _n(offset)
    a, b = max(first, 0), min(first+len(x), len(target))
    if a < b:
        target[a:b] += x[a-first:b-first]


def _level(x, db):
    # Upper RMS prevents a quiet passage from pushing up dense music too much.
    total = len(x)//1200*1200
    blocks = x[:total].reshape(-1, 2400) if total else x.reshape(1,-1)
    level = np.quantile(np.sqrt(np.mean(blocks**2, axis=1)), .88)
    return x * np.float32(_amp(db) / max(.003, level))


def _master(audio, path, ff):
    # Measure once, then apply a static gain and look-ahead limiter. This
    # keeps the original dynamics and exact sample count at 48 kHz.
    args = ['-f','f32le','-ar',SR,'-ac',2,'-i','-']
    pcm = audio.astype('<f4', copy=False).tobytes()
    report = _run(ff, args + ['-af','ebur128=framelog=verbose','-f','null','-'], pcm)
    levels = re.findall(rb'I:\s*([-0-9.]+) LUFS', report.stderr)
    gain = min(12, -16 - float(levels[-1])) if levels else 0
    fx = f'volume={gain:.3f}dB,alimiter=limit=0.80:attack=5:release=85:level=0:latency=1'
    _run(ff, args + ['-af',fx,'-c:a','pcm_s24le','-y',path], pcm)


def mix(plan, output, ff):
    """Write a 48 kHz stereo WAV with exactly round(duration*48000) samples.

    tracks, shots and voices carry path, start, src, dur in seconds.
    Tracks and voices accept gain in dB, fade_in and fade_out in seconds.
    Shots use ambience as dB trim (-99 mutes), has_audio and speed. Their
    sound plays at natural speed. Voices use duck (dB, default -8) to soften
    music across the spoken line. Adjacent beds overlap by up to 120 ms.
    """
    tracks, shots, voices = (plan.get(k, []) for k in ('tracks','shots','voices'))
    if any(Path(row['path']).resolve() == Path(output).resolve() for row in tracks+shots+voices):
        raise ValueError('Output would replace source media')
    score = np.zeros((_n(plan['duration']),2), 'f')
    layer = np.zeros_like(score)
    for song in tracks:
        x = _read(ff, song['path'], song['src'], song['dur'])
        if len(x) < _n(song['dur']-.1):
            raise ValueError(f"Track too short for requested section: {song['path']}")
        x = _level(x, -17.5 + song.get('gain',0))
        release = .78 if song['start']+song['dur'] >= plan['duration']-.08 else .13
        _put(score, _fade(x, song.get('fade_in',.025), song.get('fade_out',release)), song['start'])

    def room(row):
        if not row.get('has_audio', True) or row.get('ambience', 0) <= -99:
            return None
        pad = min(.12, row['dur']*.18)
        lead = min(row['src'], pad)
        dur = row['dur'] * min(1, row.get('speed',1))
        try:
            x = _read(ff, row['path'], row['src']-lead, lead+dur+pad)
        except (ValueError, RuntimeError) as exc:
            # A camera can stop its audio stream before the last video frame.
            # Never suppress the same error for a requested voice or song.
            warnings.warn(f"Skipping ambience for {row['path']} at {row['src']}s: {exc}")
            return None
        x = signal.sosfilt(signal.butter(2, 110, fs=SR, btype='highpass', output='sos'),
                           x, axis=0).astype('f')
        return row['start']-lead, _fade(_level(x, -28+row.get('ambience',0)), lead+pad, 2*pad)

    with ThreadPoolExecutor(4) as pool:
        for bed in pool.map(room, shots):
            if bed is not None:
                _put(layer, bed[1], bed[0])

    for clip in voices:
        start = clip['start']
        voice = _read(ff, clip['path'], clip['src'], clip['dur'])
        end = start + len(voice)/SR
        a, b = max(0, _n(start-.32)), min(len(layer), _n(end+.55))
        env = np.interp(np.arange(a,b)/SR, [start-.32,start,end,end+.55], [0,1,1,0])
        layer[a:b] *= _amp(-16*env[:,None])
        score[a:b] *= _amp(clip.get('duck',-8)*env[:,None])
        x = _level(voice, -17 + clip.get('gain', 0))
        _put(layer, _fade(x, clip.get('fade_in', .04), clip.get('fade_out', .12)), start)
    score += layer
    _master(_fade(score,.005,.25), output, ff)
