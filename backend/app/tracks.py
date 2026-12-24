"""Track: satu objek di beberapa frame video.

Hanya keyframe yang ditentukan pengguna. Box di antara dua keyframe dihitung dan disimpan
sebagai anotasi biasa, sehingga galeri dan ekspor tidak perlu tahu soal track.
"""

from collections import defaultdict
from pathlib import Path

from sqlalchemy import Engine, update
from sqlmodel import Session, select

from .config import Settings
from .jobs import Job, JobError
from .models import Annotation, Image, ImageStatus, Project, Video
from .tracking import Tracker, lerp, pick_keyframes
from .videos import frames_from
from .yolo import clip_box


def settle_status(status: str, objects: int) -> str:
    """Status tidak boleh bertentangan dengan isi gambar."""
    if objects and status in (ImageStatus.UNANNOTATED, ImageStatus.NO_OBJECTS):
        return ImageStatus.IN_PROGRESS.value
    if not objects and status == ImageStatus.DONE:
        return ImageStatus.IN_PROGRESS.value
    return ImageStatus(status).value


def frames_of(session: Session, video_id: int) -> list[Image]:
    return list(session.exec(
        select(Image).where(Image.video_id == video_id).order_by(Image.timestamp_ms)
    ).all())


def rows_of(session: Session, video_id: int, track: int | None = None) -> list[Annotation]:
    query = select(Annotation).join(Image).where(Image.video_id == video_id)
    query = query.where(Annotation.track == track if track is not None else Annotation.track.is_not(None))
    return list(session.exec(query.order_by(Image.timestamp_ms)).all())


def _box(row: Annotation):
    return tuple(row.geometry[key] for key in "xywh")


def _geometry(box) -> dict:
    return dict(zip("xywh", (float(value) for value in box), strict=True))


def smallest(session: Session, video_id: int) -> int:
    return session.exec(select(Project.min_side).join(Video).where(Video.id == video_id)).one()


def rebuild(session: Session, video_id: int, tracks: set[int], keep_status: int | None = None) -> None:
    """Hitung ulang interpolasi untuk track yang berubah.

    Frame lain yang ikut berubah dinaikkan versinya. Jika sudah ditandai selesai, statusnya
    menjadi perlu ditinjau, karena isinya bukan lagi yang disetujui pengguna.
    """
    session.flush()
    frames = frames_of(session, video_id)
    order = {frame.id: index for index, frame in enumerate(frames)}
    limit = smallest(session, video_id)
    touched: set[int] = set()
    for track in tracks:
        rows = {row.image_id: row for row in rows_of(session, video_id, track)}
        keys = sorted((row for row in rows.values() if row.is_keyframe), key=lambda r: order[r.image_id])
        wanted: dict[int, tuple[dict, bool]] = {}
        for first, last in zip(keys, keys[1:], strict=False):
            if first.ends:
                continue
            start, stop = order[first.image_id], order[last.image_id]
            # Keyframe kecil yang tetap dianggap pasti adalah pilihan pengguna, jadi ikuti.
            chosen = any(min(_box(row)[2:]) < limit and not row.uncertain for row in (first, last))
            begin, span = frames[start].timestamp_ms, frames[stop].timestamp_ms - frames[start].timestamp_ms
            for frame in frames[start + 1 : stop]:
                t = (frame.timestamp_ms - begin) / span
                box = lerp(_box(first), _box(last), t)
                # Ragu di satu keyframe tidak menular; kedua ujungnya harus ragu.
                doubtful = first.uncertain and last.uncertain or (min(box[2:]) < limit and not chosen)
                wanted[frame.id] = (_geometry(box), bool(doubtful))
        for image_id, row in rows.items():
            if row.is_keyframe:
                continue
            if image_id not in wanted:
                session.delete(row)
                touched.add(image_id)
            elif (row.geometry, row.uncertain) != wanted[image_id]:
                row.geometry, row.uncertain = wanted[image_id]
                touched.add(image_id)
        for image_id in wanted.keys() - rows.keys():
            session.add(Annotation(
                image_id=image_id, class_id=keys[0].class_id, geometry=wanted[image_id][0],
                track=track, is_keyframe=False, uncertain=wanted[image_id][1],
            ))
            touched.add(image_id)
    session.flush()
    refresh_frames(session, [frame for frame in frames if frame.id in touched], keep_status)


def refresh_frames(session: Session, frames: list[Image], keep_status: int | None = None) -> None:
    if not frames:
        return
    filled = set(session.exec(
        select(Annotation.image_id).join(Image).where(Image.video_id == frames[0].video_id).distinct()
    ).all())
    for frame in frames:
        if frame.id == keep_status:
            continue
        status = frame.status
        if status in (ImageStatus.DONE, ImageStatus.NO_OBJECTS):
            status = ImageStatus.NEEDS_REVIEW.value
        frame.status = settle_status(status, frame.id in filled)
        frame.version += 1
    session.flush()


def set_class(session: Session, video_id: int, track: int, class_id: int, except_image: int) -> None:
    """Satu objek hanya punya satu kelas, jadi kelasnya berubah di semua frame."""
    changed = [row for row in rows_of(session, video_id, track)
               if row.class_id != class_id and row.image_id != except_image]
    for row in changed:
        row.class_id = class_id
    ids = [row.image_id for row in changed]
    if ids:
        session.exec(update(Image).where(Image.id.in_(ids)).values(version=Image.version + 1))


def leave_gap(session: Session, frame: Image, tracks: set[int]) -> None:
    """Dipanggil saat objek dihapus di satu frame.

    Di tengah track, box sebelum dan sesudahnya dijadikan keyframe sehingga hanya frame ini
    yang kosong. Di ujung track, track memendek ke keyframe sebelumnya.
    """
    frames = frames_of(session, frame.video_id)
    index = next(i for i, other in enumerate(frames) if other.id == frame.id)
    before = frames[index - 1].id if index else None
    after = frames[index + 1].id if index + 1 < len(frames) else None
    for track in tracks:
        rows = {row.image_id: row for row in rows_of(session, frame.video_id, track)}
        if before in rows and after in rows:
            rows[before].is_keyframe = rows[before].ends = True
            rows[after].is_keyframe = True


def end_track(session: Session, video_id: int, track: int, frame: Image) -> None:
    """Objek tidak terlihat lagi mulai frame ini."""
    times = {item.id: item for item in frames_of(session, video_id)}
    rows = rows_of(session, video_id, track)
    kept = [row for row in rows if times[row.image_id].timestamp_ms < frame.timestamp_ms]
    if not kept:
        raise JobError("Objek ini belum ada sebelum frame ini. Hapus track-nya saja")
    removed = rows[len(kept):]
    kept[-1].is_keyframe = kept[-1].ends = True
    for row in removed:
        session.delete(row)
    session.flush()
    refresh_frames(session, [times[row.image_id] for row in removed])
    rebuild(session, video_id, {track})


def delete_track(session: Session, video_id: int, track: int) -> None:
    rows = rows_of(session, video_id, track)
    ids = {row.image_id for row in rows}
    for row in rows:
        session.delete(row)
    session.flush()
    refresh_frames(session, [frame for frame in frames_of(session, video_id) if frame.id in ids])


def split_track(session: Session, video_id: int, track: int, frame: Image, new_track: int) -> None:
    """Mulai frame ini, objeknya dianggap objek lain."""
    times = {item.id: item.timestamp_ms for item in frames_of(session, video_id)}
    rows = rows_of(session, video_id, track)
    kept = [row for row in rows if times[row.image_id] < frame.timestamp_ms]
    moved = rows[len(kept):]
    if not kept or not moved:
        raise JobError("Track harus memiliki box sebelum dan sesudah frame ini")
    kept[-1].is_keyframe = kept[-1].ends = True
    moved[0].is_keyframe = True
    for row in moved:
        row.track = new_track
    ids = [row.image_id for row in moved]
    session.exec(update(Image).where(Image.id.in_(ids)).values(version=Image.version + 1))
    rebuild(session, video_id, {track, new_track})


def merge_tracks(session: Session, video_id: int, track: int, into: int) -> None:
    """Dua potongan track ternyata objek yang sama. Celah di antaranya tetap kosong."""
    source, target = rows_of(session, video_id, track), rows_of(session, video_id, into)
    if not source or not target or track == into:
        raise JobError("Pilih track lain di video yang sama")
    if {row.image_id for row in source} & {row.image_id for row in target}:
        raise JobError("Kedua track muncul bersamaan di sebagian frame, jadi bukan objek yang sama")
    times = {item.id: item.timestamp_ms for item in frames_of(session, video_id)}
    everything = sorted(source + target, key=lambda row: times[row.image_id])
    for first, second in zip(everything, everything[1:], strict=False):
        if first.track != second.track:
            first.is_keyframe = first.ends = second.is_keyframe = True
    class_id = target[0].class_id
    for row in source:
        row.track, row.class_id = into, class_id
    ids = [row.image_id for row in source]
    session.exec(update(Image).where(Image.id.in_(ids)).values(version=Image.version + 1))
    rebuild(session, video_id, {into})


def timeline(session: Session, video_id: int) -> dict:
    # Kolom saja, bukan objek ORM: satu video bisa memuat puluhan ribu box.
    frames = session.exec(
        select(Image.id, Image.sha256, Image.status, Image.timestamp_ms)
        .where(Image.video_id == video_id).order_by(Image.timestamp_ms)
    ).all()
    index = {frame.id: position for position, frame in enumerate(frames)}
    grouped: dict[int, list] = defaultdict(list)
    for row in session.exec(
        select(
            Annotation.track, Annotation.class_id, Annotation.image_id, Annotation.is_keyframe,
            Annotation.ends, Annotation.id,
        ).join(Image).where(Image.video_id == video_id, Annotation.track.is_not(None))
        .order_by(Image.timestamp_ms)
    ):
        grouped[row.track].append(row)
    last_ids = [rows[-1].id for rows in grouped.values()]
    geometry = dict(session.exec(
        select(Annotation.id, Annotation.geometry).where(Annotation.id.in_(last_ids))
    ).all())
    tracks = []
    for track, rows in grouped.items():
        ranges: list[list[int]] = []
        for row in rows:
            position = index[row.image_id]
            if ranges and ranges[-1][1] == position - 1:
                ranges[-1][1] = position
            else:
                ranges.append([position, position])
        tracks.append({
            "track": track, "class_id": rows[0].class_id, "ranges": ranges,
            "keyframes": [index[row.image_id] for row in rows if row.is_keyframe],
            "last": geometry[rows[-1].id], "open": not rows[-1].ends,
        })
    tracks.sort(key=lambda item: (item["ranges"][0][0], item["track"]))
    return {
        "frames": [
            {"id": f.id, "sha256": f.sha256, "status": f.status, "timestamp_ms": f.timestamp_ms}
            for f in frames
        ],
        "tracks": tracks,
    }


def follow(
    engine: Engine, settings: Settings, video_id: int, track: int, image_id: int, limit: int, job: Job
) -> str:
    """Ikuti objek ke paling banyak `limit` frame berikutnya, sampai keyframe berikutnya."""
    with Session(engine) as session:
        video = session.get(Video, video_id)
        frames = frames_of(session, video_id)
        rows = {row.image_id: row for row in rows_of(session, video_id, track)}
        start = next((i for i, frame in enumerate(frames) if frame.id == image_id), None)
        if start is None or image_id not in rows:
            raise JobError("Objek tidak ada di frame ini")
        ahead = []
        for frame in frames[start + 1 : start + 1 + limit]:
            if frame.id in rows and rows[frame.id].is_keyframe:
                break
            ahead.append((frame.id, frame.timestamp_ms, frame.width, frame.height))
        if not ahead:
            raise JobError("Tidak ada frame kosong setelah frame ini")
        origin = (frames[start].timestamp_ms, _box(rows[image_id]))
        video_path = settings.data_dir / video.stored_path

    # Bagian yang lama berjalan tanpa transaksi terbuka, supaya autosave tidak tertahan.
    found = _follow_pixels(video_path, origin, ahead, job)

    if not found:
        return "Objek tidak bisa diikuti dari frame ini"
    times = [origin[0], *(ms for _, ms, _ in found)]
    boxes = [origin[1], *(box for _, _, box in found)]
    chosen = set(pick_keyframes(times, boxes))
    with Session(engine) as session:
        current = {row.image_id: row for row in rows_of(session, video_id, track)}
        source = current.get(image_id)
        # Pengguna bisa saja mengubah track selama pelacakan berjalan.
        if source is None or _box(source) != origin[1]:
            raise JobError("Objek diubah selama pelacakan. Jalankan lagi")
        if any(item[0] in current and current[item[0]].is_keyframe for item in found):
            raise JobError("Track diubah selama pelacakan. Jalankan lagi")
        source.is_keyframe, source.ends = True, False
        smallest_side = smallest(session, video_id)
        kept_small = min(_box(source)[2:]) < smallest_side and not source.uncertain
        for position, (frame_id, _, box) in enumerate(found, 1):
            if position not in chosen:
                continue
            row = current.get(frame_id)
            if row is None:
                row = Annotation(image_id=frame_id, class_id=source.class_id, track=track, geometry={})
                session.add(row)
            row.geometry, row.is_keyframe = _geometry(box), True
            if min(box[2:]) < smallest_side and not kept_small:
                row.uncertain = True
        rebuild(session, video_id, {track})
        for frame_id, _, _ in found:
            frame = session.get(Image, frame_id)
            frame.status = ImageStatus.NEEDS_REVIEW.value
            frame.version += 1
        session.commit()
    if len(found) < len(ahead):
        return f"Diikuti {len(found)} frame, lalu berhenti karena objeknya meragukan"
    return f"Diikuti {len(found)} frame"


def _follow_pixels(path: Path, origin, ahead, job: Job) -> list[tuple]:
    start_ms, box = origin
    tracker: Tracker | None = None
    found, target = [], 0
    for frame in frames_from(path, start_ms):
        if tracker is None:
            tracker = Tracker(frame.pixels, box)
            continue
        moved = tracker.update(frame.pixels)
        if moved is None:
            break
        frame_id, ms, width, height = ahead[target]
        if frame.ms >= ms - 1:
            clipped = clip_box(*moved, width, height)
            if clipped is None:
                break
            found.append((frame_id, ms, clipped))
            target += 1
            job.advance(target / len(ahead) * 0.98)
            if target == len(ahead):
                break
        else:
            job.advance(0)
    return found
