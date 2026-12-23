import asyncio
import json
import struct
import subprocess
import zlib
from io import BytesIO

import pillow_heif
import pytest
from PIL import Image, ImageCms, TiffImagePlugin

from app.articles import media
from app.articles.media import MediaError, convert, kind_of, remove_files
from app.articles.models import BlockKind

PHOTO, VIDEO = BlockKind.PHOTO, BlockKind.VIDEO
SECRET = "Secret-Phone"


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "media").mkdir()
    return tmp_path / "media"


def ffmpeg(*arguments) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, arguments)], check=True)


def clip(path, *output, size="320x240", seconds=1, sound=True):
    """A short test video; `output` are extra ffmpeg options."""
    ffmpeg(
        *("-f", "lavfi", "-i", f"testsrc=size={size}:rate=10:duration={seconds}"),
        *(("-f", "lavfi", "-i", f"sine=duration={seconds}") if sound else ()),
        *("-pix_fmt", "yuv420p", "-preset", "ultrafast"),
        *output,
        path,
    )
    return path


def probe(path) -> dict:
    options = "-v error -show_format -show_streams -show_chapters -of json".split()
    return json.loads(subprocess.check_output(["ffprobe", *options, str(path)]))


def packets(path) -> list[str]:
    """Checksums of the video packets: equal when the stream was copied."""
    command = ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-c", "copy", "-f", "framemd5", "-"]
    lines = subprocess.check_output(command, text=True).splitlines()
    return [line.split(",")[-1].strip() for line in lines if not line.startswith("#")]


def files(folder) -> list[str]:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


def exif(orientation: int) -> Image.Exif:
    data = Image.Exif()
    data[0x0112] = orientation
    data[0x0110] = SECRET
    data.get_ifd(0x8825).update({1: "N", 2: tuple(TiffImagePlugin.IFDRational(x) for x in (50, 27, 1))})
    return data


# Photos


@pytest.mark.parametrize(
    ("name", "mime", "kind"),
    [
        ("a.JPG", None, PHOTO),
        ("a.heic", "application/octet-stream", PHOTO),
        ("no-extension", "image/png", PHOTO),
        ("a.jpg", "video/mp4", VIDEO),
        ("a.gif", "image/gif", VIDEO),
        ("a.bin", 'Video/MP4; codecs="avc1"', VIDEO),
        ("a.MOV", None, VIDEO),
        ("a.pdf", "application/pdf", None),
        ("a.svg", "image/svg+xml", None),
        (None, None, None),
    ],
)
def test_kind_of(name, mime, kind):
    assert kind_of(name, mime) is kind


async def test_phone_photo_is_turned_shrunk_and_cleaned(folder, tmp_path):
    source = tmp_path / "source.jpg"
    image = Image.new("RGB", (2000, 1000), "blue")
    image.paste("red", (0, 0, 1000, 1000))
    image.save(source, exif=exif(6), xmp=f"<x>{SECRET}</x>".encode(), comment=SECRET)
    assert SECRET.encode() in source.read_bytes()

    result = await convert(PHOTO, source, folder, "12/34")

    assert (result.file, result.poster, result.width, result.height) == ("12/34.webp", None, 800, 1600)
    assert files(folder) == ["12/34.webp"]
    assert source.exists()
    data = (folder / result.file).read_bytes()
    for trace in (SECRET.encode(), b"EXIF", b"XMP ", b"ICCP"):
        assert trace not in data
    with Image.open(folder / result.file) as image:
        assert (image.format, image.size) == ("WEBP", (800, 1600))
        assert not image.getexif()
        # Orientation 6 turns the picture clockwise: the left half goes up.
        assert image.getpixel((400, 100))[0] > 200
        assert image.getpixel((400, 1500))[2] > 200


async def test_heic(folder, tmp_path):
    source = tmp_path / "source.heic"
    heif = pillow_heif.from_pillow(Image.new("RGB", (640, 480), "green"))
    heif.save(source, exif=exif(1).tobytes())
    assert SECRET.encode() in source.read_bytes()
    result = await convert(PHOTO, source, folder, "1/2")
    assert (result.width, result.height) == (640, 480)
    assert SECRET.encode() not in (folder / result.file).read_bytes()


@pytest.mark.parametrize("mode", ["RGBA", "LA", "P"])
async def test_transparency_is_kept(folder, tmp_path, mode):
    source = tmp_path / "source.png"
    image = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    image.paste((200, 200, 200, 255), (0, 0, 20, 40))
    image.convert(mode).save(source)
    result = await convert(PHOTO, source, folder, "1/2")
    with Image.open(folder / result.file) as image:
        assert image.mode == "RGBA"
        assert image.size == (40, 40)
        assert image.getpixel((5, 20))[3] == 255
        assert image.getpixel((35, 20))[3] == 0


@pytest.mark.parametrize(
    ("name", "mode", "color", "expected"),
    [
        ("a.jpg", "CMYK", (0, 255, 255, 0), (255, 0, 0)),
        ("a.gif", "P", 0, (0, 0, 0)),
        ("a.png", "I;16", 32768, (128, 128, 128)),
        ("a.png", "1", 1, (255, 255, 255)),
    ],
)
async def test_unusual_colour_modes(folder, tmp_path, name, mode, color, expected):
    Image.new(mode, (50, 50), color).save(tmp_path / name)
    result = await convert(PHOTO, tmp_path / name, folder, "1/2")
    with Image.open(folder / result.file) as image:
        assert image.getpixel((25, 25)) == pytest.approx(expected, abs=8)


async def test_wide_gamut_becomes_srgb(folder, tmp_path):
    # An sRGB profile with red and blue swapped: ignoring it would leave the picture red.
    profile = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    red, blue = profile.index(b"rXYZ"), profile.index(b"bXYZ")
    profile[red : red + 4], profile[blue : blue + 4] = b"bXYZ", b"rXYZ"
    source = tmp_path / "source.png"
    Image.new("RGB", (20, 20), (255, 0, 0)).save(source, icc_profile=bytes(profile))
    result = await convert(PHOTO, source, folder, "1/2")
    with Image.open(folder / result.file) as image:
        assert image.getpixel((10, 10)) == pytest.approx((0, 0, 255), abs=12)

    Image.new("RGB", (20, 20), (255, 0, 0)).save(source, icc_profile=b"not a profile")
    result = await convert(PHOTO, source, folder, "1/3")
    with Image.open(folder / result.file) as image:
        assert image.getpixel((10, 10)) == pytest.approx((255, 0, 0), abs=12)


def png_header(width: int, height: int) -> bytes:
    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", b"") + chunk(b"IEND", b"")


@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
@pytest.mark.parametrize("side", [12_000, 60_000])
async def test_bomb_is_refused_before_decoding(folder, tmp_path, side):
    source = tmp_path / "source.png"
    source.write_bytes(png_header(side, side))
    with pytest.raises(MediaError, match="завелике"):
        await convert(PHOTO, source, folder, "1/2")
    assert files(folder) == []


async def test_broken_photos(folder, tmp_path):
    buffer = BytesIO()
    Image.effect_noise((300, 300), 50).save(buffer, "JPEG")
    source = tmp_path / "source.jpg"
    for data in (b"", b"just text", buffer.getvalue()[:2000], b"%!PS-Adobe-3.0 EPSF-3.0\n"):
        source.write_bytes(data)
        with pytest.raises(MediaError, match="Не вдалося відкрити фото"):
            await convert(PHOTO, source, folder, "1/2")
    assert files(folder) == []


# Videos


async def test_suitable_video_is_copied_without_metadata(folder, tmp_path):
    chapters = tmp_path / "chapters.txt"
    chapters.write_text(f";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1\nSTART=0\nEND=1\ntitle={SECRET}\n")
    # User data inside the picture stream, the way some dashcams store coordinates.
    sei = "h264_metadata=sei_user_data=086f3693-b7b3-4f2c-9653-21492feee5b8+Hidden-Place"
    source = tmp_path / "source.mp4"
    ffmpeg(
        *("-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=1"),
        *("-f", "lavfi", "-i", "sine=duration=1", "-i", chapters),
        *("-map", "0:v", "-map", "1:a", "-map_chapters", "2", "-pix_fmt", "yuv420p"),
        *("-c:v", "libx264", "-c:a", "aac", "-bsf:v", sei, "-timecode", "01:00:00:00"),
        *("-metadata", f"model={SECRET}", "-metadata", "location=+50.4501+030.5234/"),
        *("-metadata", "creation_time=2026-12-23T10:00:00Z", "-metadata:s:v", f"handler_name={SECRET}"),
        *("-movflags", "use_metadata_tags", source),
    )
    original = source.read_bytes()
    traces = (SECRET.encode(), b"+50.4501", b"Hidden-Place")
    assert all(trace in original for trace in traces)
    assert len(probe(source)["streams"]) > 2

    result = await convert(VIDEO, source, folder, "5/6")

    assert (result.file, result.poster) == ("5/6.mp4", "5/6-poster.webp")
    assert (result.width, result.height) == (320, 240)
    assert files(folder) == ["5/6-poster.webp", "5/6.mp4"]
    data = (folder / result.file).read_bytes()
    assert not any(trace in data for trace in traces)
    assert data.index(b"moov") < data.index(b"mdat")
    info = probe(folder / result.file)
    assert [s["codec_name"] for s in info["streams"]] == ["h264", "aac"]
    assert info["chapters"] == []
    assert set(info["format"]["tags"]) <= {"major_brand", "minor_version", "compatible_brands"}
    for stream in info["streams"]:
        assert "creation_time" not in stream["tags"]
    assert float(info["format"]["duration"]) == pytest.approx(1, abs=0.15)
    with Image.open(folder / result.poster) as poster:
        assert (poster.format, poster.size) == ("WEBP", (320, 240))


async def test_copy_keeps_the_picture_untouched(folder, tmp_path):
    source = clip(tmp_path / "source.mp4", "-c:v", "libx264", "-x264-params", "sei=0", sound=False)
    result = await convert(VIDEO, source, folder, "5/6")
    assert len(packets(folder / result.file)) == len(packets(source)) == 10
    assert packets(folder / result.file)[1:] == packets(source)[1:]
    assert [s["codec_type"] for s in probe(folder / result.file)["streams"]] == ["video"]


def trimmed_start(path, tmp_path):
    ffmpeg("-ss", 1, "-i", clip(tmp_path / "whole.mp4", "-g", 100, seconds=3), "-c", "copy", path)


def trimmed_end(path, tmp_path):
    """Like phones do: every frame stays in the file, only the edit list says to play one second."""
    data = bytearray(clip(tmp_path / "whole.mp4", seconds=3, sound=False).read_bytes())
    edit = data.index(b"elst") + 12  # type, version and flags, number of entries
    data[edit : edit + 4] = struct.pack(">I", 1000)
    path.write_bytes(data)


@pytest.mark.parametrize("trim", [trimmed_start, trimmed_end])
async def test_cut_out_part_of_a_video_is_not_published(folder, tmp_path, trim):
    source = tmp_path / "trimmed.mp4"
    trim(source, tmp_path)
    assert probe(source)["streams"][0]["nb_frames"] == "30"
    await convert(VIDEO, source, folder, "1/2")
    frames = int(probe(folder / "1/2.mp4")["streams"][0]["nb_frames"])
    assert frames in ((20, 21) if trim is trimmed_start else (10, 11))


def rotated(path, tmp_path):
    plain = clip(tmp_path / "plain.mp4", "-c:v", "libx264")
    ffmpeg("-display_rotation", "90", "-i", plain, "-c", "copy", path)
    return path


def hdr(path, tmp_path):
    colours = "colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc:log-level=error"
    return clip(
        path,
        *("-vf", "format=gbrp,zscale=tin=bt709:pin=bt709:min=gbr:t=arib-std-b67:p=bt2020:m=bt2020nc:r=tv"),
        *("-c:v", "libx265", "-pix_fmt", "yuv420p10le", "-x265-params", colours, "-tag:v", "hvc1"),
    )


@pytest.mark.parametrize(
    ("name", "make", "size"),
    [
        ("hevc.mov", lambda p, t: clip(p, "-c:v", "libx265", "-x265-params", "log-level=error"), (320, 240)),
        ("hdr.mov", hdr, (320, 240)),
        ("rotated.mp4", rotated, (240, 320)),
        ("odd.mkv", lambda p, t: clip(p, "-c:v", "ffv1", "-pix_fmt", "yuv444p", size="321x241"), (320, 240)),
        ("large.mp4", lambda p, t: clip(p, "-c:v", "libx264", size="1440x1920"), (960, 1280)),
        ("wide_pixels.mp4", lambda p, t: clip(p, "-c:v", "libx264", "-vf", "setsar=2"), (640, 240)),
        ("silent.webm", lambda p, t: clip(p, "-c:v", "libvpx", "-cpu-used", "8", sound=False), (320, 240)),
        ("old.avi", lambda p, t: clip(p, "-c:v", "mpeg4", "-c:a", "libmp3lame"), (320, 240)),
        ("camera.ts", lambda p, t: clip(p, "-c:v", "libx264", "-c:a", "aac"), (320, 240)),
        ("moving.gif", lambda p, t: clip(p, "-pix_fmt", "rgb8", sound=False), (320, 240)),
    ],
)
async def test_other_videos_are_converted(folder, tmp_path, name, make, size):
    source = make(tmp_path / name, tmp_path)
    has_sound = any(s["codec_type"] == "audio" for s in probe(source)["streams"])

    result = await convert(VIDEO, source, folder, "5/6")

    assert (result.width, result.height) == size
    info = probe(folder / result.file)
    video, *rest = info["streams"]
    assert (video["codec_name"], video["pix_fmt"]) == ("h264", "yuv420p")
    assert (video["width"], video["height"]) == size
    assert "side_data_list" not in video
    assert video.get("color_transfer", "bt709") not in media.HDR_TRANSFERS
    assert [s["codec_name"] for s in rest] == (["aac"] if has_sound else [])
    assert float(info["format"]["duration"]) == pytest.approx(1, abs=0.2)
    with Image.open(folder / result.poster) as poster:
        assert poster.size == size
        assert max(high for _, high in poster.convert("RGB").getextrema()) > 150


async def test_static_gif_is_a_video_of_one_frame(folder, tmp_path):
    Image.new("P", (60, 40)).save(tmp_path / "source.gif")
    result = await convert(VIDEO, tmp_path / "source.gif", folder, "5/6")
    assert (result.width, result.height) == (60, 40)
    assert files(folder) == ["5/6-poster.webp", "5/6.mp4"]


@pytest.mark.parametrize(
    "playlist",
    [
        "ffconcat version 1.0\nfile secret.mp4\n",
        "#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nsecret.mp4\n#EXT-X-ENDLIST\n",
        "#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nhttp://127.0.0.1:9/x.ts\n#EXT-X-ENDLIST\n",
    ],
)
async def test_playlist_named_mp4_is_refused(folder, tmp_path, playlist):
    clip(tmp_path / "secret.mp4", "-c:v", "libx264", sound=False)
    source = tmp_path / "source.mp4"
    source.write_text(playlist)
    if playlist.startswith("ffconcat"):
        # Without the restrictions ffmpeg does open the other file.
        assert probe(source)["format"]["format_name"] == "concat"
    with pytest.raises(MediaError, match="Не вдалося обробити відео"):
        await convert(VIDEO, source, folder, "5/6")
    assert files(folder) == []


async def test_broken_and_soundtrack_only_videos(folder, tmp_path):
    good = clip(tmp_path / "good.mp4", "-c:v", "libx264")
    source = tmp_path / "source.mp4"
    source.write_bytes(good.read_bytes()[:3000])
    with pytest.raises(MediaError, match="пошкоджений"):
        await convert(VIDEO, source, folder, "5/6")
    ffmpeg("-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac", source)
    with pytest.raises(MediaError, match="немає відео"):
        await convert(VIDEO, source, folder, "5/6")
    assert files(folder) == []


async def test_size_limit(folder, tmp_path, monkeypatch):
    source = clip(tmp_path / "source.avi", "-c:v", "mpeg4", seconds=2)
    monkeypatch.setattr(media, "VIDEO_BUDGET", 2 * (media.MIN_VIDEO_RATE + media.AUDIO_RATE) - 10)
    with pytest.raises(MediaError, match="задовге"):
        await convert(VIDEO, source, folder, "5/6")
    # The declared duration was wrong and the result came out bigger than planned.
    monkeypatch.undo()
    monkeypatch.setattr(media, "MAX_VIDEO_BYTES", 20_000)
    with pytest.raises(MediaError, match="задовге"):
        await convert(VIDEO, source, folder, "5/6")
    assert files(folder) == []


def test_rate_keeps_long_videos_within_the_limit():
    def options(duration, audio=1):
        video = media._Video(0, audio, 1920, 1080, duration, None, False)
        values = media._encode(video)
        return int(values[values.index("-maxrate") + 1])

    assert options(5) == media.MAX_VIDEO_RATE
    for duration in (60, 200, 350):
        assert (options(duration) * (duration + 1) + media.AUDIO_RATE * duration) / 8 < media.MAX_VIDEO_BYTES
    assert options(300, audio=None) > options(300)


@pytest.mark.parametrize("cancel", [False, True])
async def test_stuck_ffmpeg_is_killed(folder, tmp_path, monkeypatch, cancel):
    source = clip(tmp_path / "source.avi", "-c:v", "mpeg4", sound=False)
    started = []
    real_exec = asyncio.create_subprocess_exec

    async def slow_exec(program, *arguments, **options):
        if program == "ffmpeg":
            # Endless input that writes into the same temporary file.
            arguments = ("-v", "error", "-y", "-re", "-f", "lavfi", "-i", "testsrc", *arguments[-3:])
        process = await real_exec(program, *arguments, **options)
        if program == "ffmpeg":
            started.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", slow_exec)
    if cancel:
        task = asyncio.create_task(convert(VIDEO, source, folder, "5/6"))
        while not files(folder):  # noqa: ASYNC110
            await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        monkeypatch.setattr(media, "VIDEO_TIMEOUT", 1.5)
        with pytest.raises(MediaError, match="зупинено"):
            await convert(VIDEO, source, folder, "5/6")
    assert [process.returncode for process in started] == [-9]
    assert files(folder) == []


async def test_remove_files(folder, tmp_path):
    Image.new("RGB", (10, 10)).save(tmp_path / "source.png")
    await convert(PHOTO, tmp_path / "source.png", folder, "7/1")
    await convert(PHOTO, tmp_path / "source.png", folder, "8/1")
    remove_files(folder, 7)
    remove_files(folder, 7)
    assert files(folder) == ["8/1.webp"]
