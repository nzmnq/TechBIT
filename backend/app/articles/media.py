"""Turns photos and videos sent by people into files that are safe to put on a public site.

Sources are untrusted. Results carry no metadata: phones write the place and the device into every file.
"""

import asyncio
import json
import logging
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import pillow_heif
from PIL import Image, ImageCms, ImageOps

from app.articles.models import BlockKind

logger = logging.getLogger(__name__)

pillow_heif.register_heif_opener()

PHOTO_FORMATS = ("JPEG", "PNG", "WEBP", "HEIF", "GIF")
PHOTO_SIDE = 1600
PHOTO_QUALITY = 82
# Phones make photos of up to 108 megapixels.
MAX_PHOTO_PIXELS = 120_000_000
Image.MAX_IMAGE_PIXELS = MAX_PHOTO_PIXELS

VIDEO_SIDE = 1280
VIDEO_TIMEOUT = 600
# Cloudflare Pages refuses files over 25 MiB.
MAX_VIDEO_BYTES = 24 * 1024 * 1024
MAX_VIDEO_RATE = 5_000_000
MIN_VIDEO_RATE = 400_000  # below this 1280x720 falls apart into squares
AUDIO_RATE = 128_000
# Bits for picture and sound; the rest is for the container and for peaks of the encoder.
VIDEO_BUDGET = MAX_VIDEO_BYTES * 8 * 0.95
# Some browsers record WebM without a duration. The size is checked after encoding anyway.
ASSUMED_DURATION = 180.0

# A text file named .mp4 may be a playlist that points to local files or to the network.
UNTRUSTED_INPUT = (
    "-protocol_whitelist", "file",
    "-format_whitelist", "mov,matroska,avi,mpegts,gif",  # mov is also mp4 and 3gp, matroska is also webm
    "-max_pixels", "40000000",
)  # fmt: skip
HDR_TRANSFERS = ("smpte2084", "arib-std-b67")

BROKEN_PHOTO = "Не вдалося відкрити фото: файл пошкоджений або має непідтримуваний формат."
HUGE_PHOTO = (
    f"Фото завелике: можна до {MAX_PHOTO_PIXELS // 1_000_000} мегапікселів. Зменште його і надішліть ще раз."
)
BROKEN_VIDEO = "Не вдалося обробити відео: файл пошкоджений або має непідтримуваний формат."
NO_VIDEO = "У цьому файлі немає відео."
LONG_VIDEO = (
    f"Відео задовге: на сайт поміщається до {int(VIDEO_BUDGET / (MIN_VIDEO_RATE + AUDIO_RATE) / 60)} хв. "
    "Обріжте його або надішліть частинами."
)
SLOW_VIDEO = (
    f"Відео оброблялося понад {VIDEO_TIMEOUT // 60} хв, і обробку зупинено. "
    "Надішліть коротше відео або відео меншого розміру."
)

# GIF files count as video whether they move or not: the type alone does not tell.
MIME_TYPES = {
    **dict.fromkeys(
        ("image/jpeg", "image/jpg", "image/png", "image/webp", "image/heic", "image/heif"), BlockKind.PHOTO
    ),
    **dict.fromkeys(
        (
            "image/gif", "video/mp4", "video/x-m4v", "video/quicktime", "video/webm", "video/x-matroska",
            "video/matroska", "video/avi", "video/x-msvideo", "video/3gpp", "video/3gpp2", "video/mp2t",
        ),
        BlockKind.VIDEO,
    ),
}  # fmt: skip
EXTENSIONS = {
    **dict.fromkeys((".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"), BlockKind.PHOTO),
    **dict.fromkeys(
        (".gif", ".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".3gp", ".3g2", ".ts", ".mts", ".m2ts"),
        BlockKind.VIDEO,
    ),
}


class MediaError(Exception):
    """A refusal with a text that can be shown to the person."""


@dataclass(frozen=True, slots=True)
class Converted:
    """Paths are relative to the media folder."""

    file: str
    poster: str | None
    width: int
    height: int


def kind_of(file_name: str | None, mime_type: str | None) -> BlockKind | None:
    """None: the file is neither a supported photo nor a supported video."""
    mime = (mime_type or "").partition(";")[0].strip().lower()
    return MIME_TYPES.get(mime) or EXTENSIONS.get(Path(file_name or "").suffix.lower())


async def convert(kind: BlockKind, source: Path, media_dir: Path, stem: str) -> Converted:
    """Writes `<stem>.webp`, or `<stem>.mp4` and `<stem>-poster.webp`.

    The source stays where it is, so it must not have one of these names.
    """
    target = media_dir / stem
    await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
    if kind is BlockKind.PHOTO:
        photo = target.with_name(f"{target.name}.webp")
        width, height = await asyncio.to_thread(_convert_photo, source, photo)
        return Converted(f"{stem}.webp", None, width, height)
    video, poster = target.with_name(f"{target.name}.mp4"), target.with_name(f"{target.name}-poster.webp")
    try:
        async with asyncio.timeout(VIDEO_TIMEOUT):
            width, height = await _convert_video(source, video, poster)
    except TimeoutError:
        raise MediaError(SLOW_VIDEO) from None
    return Converted(f"{stem}.mp4", f"{stem}-poster.webp", width, height)


def remove_files(media_dir: Path, draft_id: int) -> None:
    try:
        shutil.rmtree(media_dir / str(draft_id))
    except FileNotFoundError:
        pass


@contextmanager
def replacing(target: Path) -> Iterator[Path]:
    """A temporary file that takes the place of the target on success and disappears on failure."""
    temporary = target.with_name(f".{target.name}.tmp")
    try:
        yield temporary
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


# Photos


def _convert_photo(source: Path, target: Path) -> tuple[int, int]:
    try:
        image = _read_photo(source)
    except MediaError:
        raise
    except Exception as error:  # parsers fail on broken files with all kinds of exceptions
        logger.info("Photo %s was refused: %r", source, error)
        raise MediaError(BROKEN_PHOTO) from error
    image.info.clear()
    with replacing(target) as temporary:
        image.save(temporary, "WEBP", quality=PHOTO_QUALITY)
    return image.size


def _read_photo(source: Path) -> Image.Image:
    try:
        image = Image.open(source, formats=PHOTO_FORMATS)
    except Image.DecompressionBombError:
        raise MediaError(HUGE_PHOTO) from None
    with image:
        # Pillow only warns until the limit is exceeded twice. Nothing is decoded yet.
        if image.width * image.height > MAX_PHOTO_PIXELS:
            raise MediaError(HUGE_PHOTO)
        if image.mode.startswith("I;16"):
            # A plain conversion cuts everything above 255 to white.
            image = image.point(lambda value: value / 256).convert("L")
        elif image.mode in ("P", "PA", "LA", "1", "I", "F") or "transparency" in image.info:
            image = image.convert("RGBA" if image.has_transparency_data else "RGB")
        image.thumbnail((PHOTO_SIDE, PHOTO_SIDE), Image.Resampling.LANCZOS)
        return _to_srgb(ImageOps.exif_transpose(image))


def _to_srgb(image: Image.Image) -> Image.Image:
    mode = "RGBA" if image.mode == "RGBA" else "RGB"
    if profile := image.info.get("icc_profile"):
        try:
            own, srgb = ImageCms.ImageCmsProfile(BytesIO(profile)), ImageCms.createProfile("sRGB")
            return ImageCms.profileToProfile(image, own, srgb, outputMode=mode)
        except (ImageCms.PyCMSError, OSError) as error:
            logger.info("Colour profile was ignored: %s", error)
    return image.convert(mode)


# Videos


@dataclass(frozen=True, slots=True)
class _Video:
    stream: int
    audio: int | None
    # As people see it: after rotation, with square pixels.
    width: int
    height: int
    duration: float | None
    hdr_transfer: str | None
    # Browsers play it as is, so the streams can be copied.
    ready: bool


async def _convert_video(source: Path, target: Path, poster: Path) -> tuple[int, int]:
    video = await _probe(source)
    with replacing(target) as temporary, replacing(poster) as temporary_poster:
        copy = video.ready and not await _hides_frames(source, video)
        await _ffmpeg(source, video, _copy(video) if copy else _encode(video), temporary)
        if _size(temporary) > MAX_VIDEO_BYTES:
            raise MediaError(LONG_VIDEO)
        result = await _probe(temporary)
        await _save_poster(temporary, result, temporary_poster)
    return result.width, result.height


def _size(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


async def _run(*command: str) -> bytes:
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        output, errors = await process.communicate()
    finally:
        if process.returncode is None:  # timeout or cancellation
            process.kill()
            await process.wait()
    if process.returncode:
        logger.warning("%s failed: %s", command[0], errors.decode(errors="replace")[-2000:].strip())
        raise MediaError(BROKEN_VIDEO)
    return output


async def _probe(path: Path) -> _Video:
    output = await _run(
        "ffprobe", "-v", "error", *UNTRUSTED_INPUT,
        "-show_format", "-show_streams", "-of", "json", f"file:{path}",
    )  # fmt: skip
    info = json.loads(output)
    stream = audio = None
    for candidate in info.get("streams", []):
        match candidate.get("codec_type"):
            # A cover picture of a music file is also a video stream.
            case "video" if not stream and not candidate["disposition"]["attached_pic"]:
                stream = candidate
            # iPhones add a second track that ffmpeg does not know.
            case "audio" if not audio and candidate.get("codec_name", "unknown") != "unknown":
                audio = candidate
    if stream is None:
        raise MediaError(NO_VIDEO)
    if not stream.get("width") or not stream.get("height"):
        raise MediaError(BROKEN_VIDEO)

    width, height = stream["width"], stream["height"]
    pixel_width, _, pixel_height = stream.get("sample_aspect_ratio", "1:1").partition(":")
    square = pixel_width == pixel_height or "0" in (pixel_width, pixel_height)
    if not square:
        width = round(width * int(pixel_width) / int(pixel_height)) or 1
    rotation = next((s["rotation"] for s in stream.get("side_data_list", []) if "rotation" in s), None)
    if rotation is not None and round(abs(rotation)) % 180 == 90:
        width, height = height, width

    transfer = stream.get("color_transfer")
    container = info["format"]
    ready = (
        "mp4" in container["format_name"].split(",")
        and stream.get("codec_name") == "h264"
        and stream.get("pix_fmt") == "yuv420p"
        and transfer not in HDR_TRANSFERS
        and square
        and rotation is None
        and max(width, height) <= VIDEO_SIDE
        and width % 2 == height % 2 == 0
        and (audio is None or audio["codec_name"] == "aac")
        # A little less than the limit: the new container can be slightly bigger.
        and int(container["size"]) <= MAX_VIDEO_BYTES * 0.98
    )
    return _Video(
        stream=stream["index"],
        audio=audio["index"] if audio else None,
        width=width,
        height=height,
        duration=float(container.get("duration", 0)) or None,
        hdr_transfer=transfer if transfer in HDR_TRANSFERS else None,
        ready=ready,
    )


async def _hides_frames(path: Path, video: _Video) -> bool:
    """Phones trim MP4 files by hiding the cut part, and a copy would publish it to anyone who looks."""

    async def duration(ignore_cuts: str) -> float:
        output = await _run(
            "ffprobe", "-v", "error", *UNTRUSTED_INPUT, "-ignore_editlist", ignore_cuts,
            "-select_streams", str(video.stream), "-show_entries", "stream=duration", "-of", "json",
            f"file:{path}",
        )  # fmt: skip
        return float(json.loads(output)["streams"][0].get("duration", 0))

    return await duration("1") - await duration("0") > 0.1


async def _ffmpeg(source: Path, video: _Video, how: list[str], target: Path) -> None:
    # Only the chosen streams are mapped: phones and dashcams keep coordinates in data streams.
    streams = ["-map", f"0:{video.stream}"]
    if video.audio is not None:
        streams += ["-map", f"0:{video.audio}"]
    await _run(
        "ffmpeg", "-v", "error", "-nostdin", "-y", *UNTRUSTED_INPUT, "-i", f"file:{source}",
        *streams, *how, "-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact",
        "-movflags", "+faststart", "-f", "mp4", f"file:{target}",
    )  # fmt: skip


def _copy(video: _Video) -> list[str]:
    # Type 6 is supplemental information inside the picture stream; some cameras put coordinates there.
    return ["-c", "copy", "-bsf:v", "filter_units=remove_types=6"]


def _encode(video: _Video) -> list[str]:
    duration = video.duration or ASSUMED_DURATION
    audio_rate = AUDIO_RATE if video.audio is not None else 0
    rate = min(int(VIDEO_BUDGET / duration) - audio_rate, MAX_VIDEO_RATE)
    if rate < MIN_VIDEO_RATE:
        raise MediaError(LONG_VIDEO)

    scale = min(1, VIDEO_SIDE / max(video.width, video.height))
    width, height = (max(2, round(side * scale / 2) * 2) for side in (video.width, video.height))
    filters = [f"scale={width}:{height}:out_range=tv"]
    if video.hdr_transfer:
        # iPhones record HDR by default; without this the picture is grey and dull.
        filters += [
            f"zscale=tin={video.hdr_transfer}:pin=bt2020:min=bt2020nc:t=linear:npl=100",
            "format=gbrpf32le",
            "zscale=p=bt709",
            "tonemap=mobius:desat=0",
            "zscale=t=bt709:m=bt709:r=tv",
        ]
    filters += ["format=yuv420p", "setsar=1"]
    return [
        "-vf", ",".join(filters),
        "-c:v", "libx264", "-preset", "fast", "-crf", "26", "-maxrate", str(rate), "-bufsize", str(rate),
        "-c:a", "aac", "-b:a", str(AUDIO_RATE), "-ac", "2", "-ar", "48000",
        # Stops a file whose real duration is not the declared one.
        "-fs", str(MAX_VIDEO_BYTES + 1),
    ]  # fmt: skip


async def _save_poster(video_path: Path, video: _Video, target: Path) -> None:
    position = min(1.0, (video.duration or 0) / 3)
    # A video of one frame has nothing after its start.
    for start in (position, 0):
        await _run(
            "ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", f"{start:.3f}", "-i", f"file:{video_path}",
            "-map", "0:v:0", "-frames:v", "1", "-vf", "format=bgra",
            "-c:v", "libwebp", "-quality", str(PHOTO_QUALITY), "-f", "webp", f"file:{target}",
        )  # fmt: skip
        if _size(target):
            return
    raise MediaError(BROKEN_VIDEO)
