"""Membaca video dan mengekstrak frame. PyAV membawa pustaka FFmpeg sendiri."""

import hashlib
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import mkdtemp
from typing import NamedTuple

import av
import cv2
import numpy as np
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlmodel import Session

from .config import Settings
from .hdr import is_hdr, to_sdr
from .images import THUMBNAIL_SIZE
from .jobs import Job, JobError
from .models import Image, Video
from .quality import measure

EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm"}
JPEG_QUALITY = 95


class VideoRejected(Exception):
    """Video tidak bisa dipakai; pesannya ditampilkan ke pengguna."""


class Probe(BaseModel):
    width: int
    height: int
    duration_ms: float
    source_fps: float
    frame_bytes: int


class Frame(NamedTuple):
    number: int
    ms: float
    pixels: np.ndarray


def encode(pixels: np.ndarray, quality: int = JPEG_QUALITY) -> bytes:
    ok, data = cv2.imencode(".jpg", pixels, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise JobError("Frame tidak bisa ditulis sebagai JPEG")
    return data.tobytes()


class Reader:
    """Membaca frame berurutan. Warna hanya dikonversi untuk frame yang benar-benar dipakai."""

    def __init__(self, path: Path) -> None:
        try:
            self._container = av.open(str(path))
        except (av.FFmpegError, OSError) as error:
            raise VideoRejected("Video rusak atau formatnya tidak didukung") from error
        if not self._container.streams.video:
            self._container.close()
            raise VideoRejected("File ini tidak berisi video")
        self._stream = self._container.streams.video[0]
        self._stream.codec_context.thread_type = "AUTO"

    def close(self) -> None:
        self._container.close()

    @property
    def fps(self) -> float:
        fps = float(self._stream.average_rate or self._stream.guessed_rate or 0)
        return fps if 0 < fps <= 1000 else 30.0

    @property
    def duration_ms(self) -> float:
        if self._stream.duration:
            return float(self._stream.duration * self._stream.time_base * 1000)
        if self._container.duration:
            return self._container.duration / 1000
        return max(self._stream.frames, 1) / self.fps * 1000

    def seek(self, ms: float) -> None:
        """Lompat ke keyframe video terdekat sebelum waktu ini."""
        start = self._stream.start_time or 0
        self._container.seek(int(ms / 1000 / self._stream.time_base) + start, stream=self._stream)

    def frames(self) -> Iterator[tuple[float, av.VideoFrame]]:
        start, last = self._stream.start_time or 0, -1.0
        for packet in self._container.demux(self._stream):
            try:
                decoded = packet.decode()
            except av.FFmpegError:
                continue  # Bagian yang rusak dilewati, sisanya tetap terbaca.
            for frame in decoded:
                # Tanpa waktu yang sah, pakai jarak antar frame rata-rata.
                ms = last + 1000 / self.fps if last >= 0 else 0.0
                if frame.pts is not None:
                    ms = float((frame.pts - start) * self._stream.time_base * 1000)
                if ms <= last:
                    ms = last + 0.001
                last = ms
                yield ms, frame


def pixels_of(frame: av.VideoFrame) -> np.ndarray:
    """BGR 8-bit, sudah tegak dan dalam warna biasa."""
    space = int(frame.colorspace)
    if space == 2:  # Tidak disebutkan: ikuti kebiasaan pemutar video.
        space = 1 if min(frame.width, frame.height) >= 720 else 5
    if is_hdr(int(frame.color_trc)):
        pixels = to_sdr(
            frame.to_ndarray(format="rgb48le", src_colorspace=space), int(frame.color_trc))
    else:
        pixels = frame.to_ndarray(format="bgr24", src_colorspace=space)
    turns = round(frame.rotation / 90) % 4
    return np.ascontiguousarray(np.rot90(pixels, turns)) if turns else pixels


@contextmanager
def open_video(path: Path) -> Iterator[Reader]:
    reader = Reader(path)
    try:
        yield reader
    finally:
        reader.close()


def probe(path: Path) -> Probe:
    with open_video(path) as reader:
        first = next(reader.frames(), None)
        if first is None:
            raise VideoRejected("Video tidak berisi gambar yang bisa dibaca")
        pixels = pixels_of(first[1])
        height, width = pixels.shape[:2]
        sizes = [len(encode(pixels))]
        duration, fps = reader.duration_ms, reader.fps
        # Frame pembuka sering polos, jadi ukuran diambil juga dari tengah video.
        try:
            reader.seek(duration / 2)
            middle = next(reader.frames(), None)
            if middle:
                sizes.append(len(encode(pixels_of(middle[1]))))
        except av.FFmpegError:
            pass
        return Probe(
            width=width, height=height, source_fps=fps, frame_bytes=max(sizes), duration_ms=duration)


def sampled(reader: Reader, fps: float) -> Iterator[tuple[Frame | None, float]]:
    """Baca berurutan dan hasilkan frame pertama pada setiap interval waktu.

    Waktunya diambil dari video, bukan dihitung dari nomor frame, karena video ponsel
    sering memiliki frame rate yang tidak tetap. (None, ms) berarti frame dilewati.
    """
    interval, due = 1000 / fps, 0.0
    for number, (ms, frame) in enumerate(reader.frames()):
        if ms + 0.5 >= due:
            yield Frame(number, ms, pixels_of(frame)), ms
            due = (np.floor((ms + 0.5) / interval) + 1) * interval
        else:
            yield None, ms


def video_dir(settings: Settings, video: Video) -> Path:
    return settings.project_dir(video.project_id) / "videos" / str(video.id)


def numbered(reader: Reader, wanted: set[int]) -> Iterator[tuple[Frame | None, float]]:
    """Hanya frame dengan nomor tertentu. Berhenti setelah yang terakhir."""
    last = max(wanted)
    for number, (ms, frame) in enumerate(reader.frames()):
        yield (Frame(number, ms, pixels_of(frame)) if number in wanted else None), ms
        if number == last:
            return


def extract(
    engine: Engine, settings: Settings, video_id: int, job: Job,
    fps: float | None = None, frames: int | None = None,
) -> str:
    """Jarak tetap (`fps`), atau paling banyak `frames` frame yang saling berbeda."""
    from .picker import pick

    with Session(engine) as session:
        video = session.get(Video, video_id)
        source, length = settings.data_dir / video.stored_path, video.duration_ms
        needed = video.frame_bytes * (frames or length / 1000 * min(fps, video.source_fps))
        if needed * 1.1 > shutil.disk_usage(settings.data_dir).free:
            raise JobError("Ruang disk tidak cukup. Kurangi jumlah frame per detik")
        folder = video_dir(settings, video)
        thumbs = settings.project_dir(video.project_id) / "thumbs"
        thumbs.mkdir(parents=True, exist_ok=True)
        staging = Path(mkdtemp(prefix="frames-", dir=folder))
        written_thumbs: list[Path] = []
        rows: list[Image] = []
        stem = Path(video.file_name).stem
        try:
            wanted = pick(source, length, frames, job) if frames else None
            begin = 0.45 if frames else 0.0
            with open_video(source) as reader:
                for frame, ms in numbered(reader, wanted) if wanted else sampled(reader, fps):
                    job.advance(begin + ms / length * (0.98 - begin))
                    if frame is None:
                        continue
                    height, width = frame.pixels.shape[:2]
                    (staging / f"{frame.number}.jpg").write_bytes(encode(frame.pixels))
                    # Dua frame bisa identik, jadi penandanya video dan nomor frame, bukan isinya.
                    key = hashlib.sha256(f"{video.sha256}:{frame.number}".encode()).hexdigest()
                    scale = min(THUMBNAIL_SIZE[0] / width, THUMBNAIL_SIZE[1] / height, 1)
                    small = cv2.resize(
                        frame.pixels, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                    thumb = thumbs / f"{key}.jpg"
                    thumb.write_bytes(encode(small, 82))
                    written_thumbs.append(thumb)
                    path = folder / "frames" / f"{frame.number}.jpg"
                    quality = measure(cv2.cvtColor(frame.pixels, cv2.COLOR_BGR2GRAY))
                    rows.append(Image(
                        brightness=quality.brightness, blur=quality.blur,
                        project_id=video.project_id, video_id=video.id, sha256=key,
                        file_name=f"{stem}_{frame.number:06d}.jpg",
                        stored_path=path.relative_to(settings.data_dir).as_posix(),
                        width=width, height=height,
                        frame_number=frame.number, timestamp_ms=frame.ms,
                    ))
            if not rows:
                raise JobError("Tidak ada frame yang bisa dibaca")
            job.advance(0.98)
            staging.rename(folder / "frames")
            if frames:
                video.picked, video.sample_fps = True, round(len(rows) * 1000 / max(length, 1), 4)
            else:
                video.sample_fps, video.duration_ms = fps, max(ms, rows[-1].timestamp_ms)
            session.add_all(rows)
            session.commit()
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            shutil.rmtree(folder / "frames", ignore_errors=True)
            for thumb in written_thumbs:
                thumb.unlink(missing_ok=True)
            raise
        if frames and len(rows) < frames:
            return f"{len(rows)} frame diambil. Sisanya hampir kembar dengan yang sudah terpilih"
        return f"{len(rows)} frame diambil"


def require_source(path: Path) -> None:
    if not path.is_file():
        raise JobError(
            "File video asli tidak ada di sini, mungkin karena data ini dipulihkan dari cadangan tanpa video. "
            "Kotaknya masih bisa dipindahkan sendiri")


def frames_from(path: Path, start_ms: float) -> Iterator[Frame]:
    """Hasilkan setiap frame asli mulai dari waktu start_ms."""
    require_source(path)
    for seek in (True, False):
        with open_video(path) as reader:
            if seek:
                try:
                    reader.seek(start_ms)
                except av.FFmpegError:
                    continue
            found = False
            for ms, frame in reader.frames():
                if not found and ms < start_ms - 1:
                    continue
                # Lompatan yang meleset melewati frame awalnya; ulangi dari awal video.
                if not found and ms > start_ms + 1:
                    break
                found = True
                yield Frame(0, ms, pixels_of(frame))
            if found:
                return
    raise JobError("Posisi frame di video tidak bisa ditemukan")
