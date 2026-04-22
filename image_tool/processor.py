from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = None

SUPPORTED_INPUT_SUFFIXES = {
    ".bmp",
    ".gif",
    ".jpeg",
    ".jpg",
    ".png",
    ".tga",
    ".tif",
    ".tiff",
    ".webp",
}

FORMAT_LABELS = {
    "same": "保持原格式",
    "png": "PNG 无损",
    "jpg": "JPG 有损",
    "webp": "WEBP",
}

PRESET_LABELS = {
    "standard": "标准",
    "extreme": "极致体积",
}

_PIL_FORMAT_BY_SUFFIX = {
    ".bmp": "BMP",
    ".gif": "GIF",
    ".jpeg": "JPEG",
    ".jpg": "JPEG",
    ".png": "PNG",
    ".tga": "TGA",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".webp": "WEBP",
}

_SUFFIX_BY_FORMAT_KEY = {
    "png": ".png",
    "jpg": ".jpg",
    "webp": ".webp",
}

ProgressCallback = Callable[[int, int, "ProcessingResult"], None]


class ProcessingError(RuntimeError):
    pass


@dataclass(slots=True)
class SourceItem:
    path: Path
    root_dir: Path


@dataclass(slots=True)
class ProcessOptions:
    output_format: str = "png"
    output_dir: Path | None = None
    recursive: bool = True
    keep_structure: bool = True
    overwrite: bool = False
    jpg_quality: int = 92
    png_compress_level: int = 9
    webp_lossless: bool = True
    jpeg_background: tuple[int, int, int] = (255, 255, 255)
    compression_preset: str = "standard"
    max_long_edge: int | None = None
    png_palette_colors: int | None = None
    strip_metadata: bool = False


@dataclass(slots=True)
class ProcessingResult:
    source: Path
    target: Path
    status: str
    before_size: int
    after_size: int
    message: str


def discover_inputs(entries: Iterable[Path], recursive: bool = True) -> list[SourceItem]:
    found: dict[Path, SourceItem] = {}

    for entry in entries:
        path = Path(entry).expanduser().resolve()
        if not path.exists():
            continue

        if path.is_file():
            if path.suffix.lower() in SUPPORTED_INPUT_SUFFIXES:
                found[path] = SourceItem(path=path, root_dir=path.parent)
            continue

        walker = path.rglob("*") if recursive else path.glob("*")
        for candidate in walker:
            if candidate.is_file() and candidate.suffix.lower() in SUPPORTED_INPUT_SUFFIXES:
                resolved = candidate.resolve()
                found[resolved] = SourceItem(path=resolved, root_dir=path)

    return sorted(found.values(), key=lambda item: str(item.path).lower())


def process_sources(
    sources: Sequence[SourceItem],
    options: ProcessOptions,
    progress_callback: ProgressCallback | None = None,
) -> list[ProcessingResult]:
    results: list[ProcessingResult] = []
    total = len(sources)

    for index, source in enumerate(sources, start=1):
        try:
            result = _process_one(source, options)
        except Exception as exc:
            result = ProcessingResult(
                source=source.path,
                target=source.path,
                status="failed",
                before_size=_safe_size(source.path),
                after_size=0,
                message=str(exc),
            )

        results.append(result)
        if progress_callback is not None:
            progress_callback(index, total, result)

    return results


def summarize_results(results: Sequence[ProcessingResult]) -> dict[str, int]:
    done = [result for result in results if result.status == "done"]
    failed = [result for result in results if result.status != "done"]
    before = sum(result.before_size for result in done)
    after = sum(result.after_size for result in done)
    return {
        "done": len(done),
        "failed": len(failed),
        "before": before,
        "after": after,
        "saved": before - after,
    }


def format_bytes(value: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(abs(value))
    unit = units[0]
    for unit in units:
        if size < 1024 or unit == units[-1]:
            break
        size /= 1024
    sign = "-" if value < 0 else ""
    return f"{sign}{size:.2f} {unit}"


def _process_one(source: SourceItem, options: ProcessOptions) -> ProcessingResult:
    before_size = _safe_size(source.path)
    output_path = _build_output_path(source, options)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _save_image(source.path, output_path, options)
    after_size = _safe_size(output_path)

    delta = before_size - after_size
    if delta > 0:
        message = f"节省 {format_bytes(delta)}"
    elif delta < 0:
        message = f"增大 {format_bytes(-delta)}"
    else:
        message = "体积未变化"

    return ProcessingResult(
        source=source.path,
        target=output_path,
        status="done",
        before_size=before_size,
        after_size=after_size,
        message=message,
    )


def _build_output_path(source: SourceItem, options: ProcessOptions) -> Path:
    output_root = options.output_dir or (source.root_dir / "output")
    output_root = output_root.resolve()

    relative_parent = Path()
    if options.keep_structure:
        try:
            relative_parent = source.path.parent.relative_to(source.root_dir)
        except ValueError:
            relative_parent = Path()

    suffix = _target_suffix(source.path, options.output_format)
    target_dir = output_root / relative_parent
    target_path = target_dir / f"{source.path.stem}{suffix}"

    if options.overwrite:
        return target_path

    counter = 1
    candidate = target_path
    while candidate.exists():
        candidate = target_dir / f"{source.path.stem}_{counter}{suffix}"
        counter += 1
    return candidate


def _save_image(source_path: Path, output_path: Path, options: ProcessOptions) -> None:
    try:
        with Image.open(source_path) as image:
            if getattr(image, "n_frames", 1) > 1:
                raise ProcessingError("暂不支持动画图片，请先拆帧后再处理。")

            target_format = _target_format(source_path, options.output_format)
            normalized = ImageOps.exif_transpose(image)
            resized = _resize_if_needed(normalized, options.max_long_edge)
            prepared = _prepare_image(resized, target_format, options)
            save_kwargs = _build_save_kwargs(image, source_path, target_format, options)
            prepared.save(output_path, format=target_format, **save_kwargs)
    except UnidentifiedImageError as exc:
        raise ProcessingError("无法识别图片格式。") from exc


def _target_format(source_path: Path, format_key: str) -> str:
    if format_key == "same":
        try:
            return _PIL_FORMAT_BY_SUFFIX[source_path.suffix.lower()]
        except KeyError as exc:
            raise ProcessingError(f"不支持保持原格式输出: {source_path.suffix}") from exc

    if format_key == "png":
        return "PNG"
    if format_key == "jpg":
        return "JPEG"
    if format_key == "webp":
        return "WEBP"
    raise ProcessingError(f"未知输出格式: {format_key}")


def _target_suffix(source_path: Path, format_key: str) -> str:
    if format_key == "same":
        return source_path.suffix.lower()
    return _SUFFIX_BY_FORMAT_KEY[format_key]


def _prepare_image(image: Image.Image, target_format: str, options: ProcessOptions) -> Image.Image:
    if target_format == "JPEG":
        rgba = image.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, options.jpeg_background)
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas

    if target_format == "PNG":
        base = image.convert("RGBA") if _has_alpha(image) else image.convert("RGB")
        if options.png_palette_colors:
            return _quantize_png(base, options.png_palette_colors)
        return base

    if target_format == "WEBP":
        return image.convert("RGBA") if _has_alpha(image) else image.convert("RGB")

    if target_format in {"BMP", "TGA"}:
        return image.convert("RGBA") if _has_alpha(image) else image.convert("RGB")

    if target_format == "GIF":
        return image.convert("RGBA")

    return image.copy()


def _build_save_kwargs(
    image: Image.Image,
    source_path: Path,
    target_format: str,
    options: ProcessOptions,
) -> dict[str, object]:
    kwargs: dict[str, object] = {}

    if not options.strip_metadata:
        exif = image.getexif()
        if exif:
            # Orientation is already baked into the output pixels after exif_transpose.
            if 274 in exif:
                exif[274] = 1
            kwargs["exif"] = exif.tobytes()

        icc_profile = image.info.get("icc_profile")
        if icc_profile:
            kwargs["icc_profile"] = icc_profile

    if target_format == "PNG":
        kwargs["optimize"] = True
        kwargs["compress_level"] = options.png_compress_level
    elif target_format == "JPEG":
        kwargs["optimize"] = True
        kwargs["progressive"] = True
        if (
            source_path.suffix.lower() in {".jpg", ".jpeg"}
            and options.output_format == "same"
            and options.compression_preset == "standard"
        ):
            kwargs["quality"] = "keep"
            kwargs["subsampling"] = "keep"
        else:
            kwargs["quality"] = options.jpg_quality
            if options.compression_preset == "extreme":
                kwargs["subsampling"] = 2
    elif target_format == "WEBP":
        kwargs["method"] = 6
        if options.webp_lossless:
            kwargs["lossless"] = True
            kwargs["quality"] = 100
        else:
            kwargs["quality"] = options.jpg_quality
    elif target_format == "TIFF":
        kwargs["compression"] = "tiff_deflate"
    elif target_format == "GIF":
        kwargs["optimize"] = True

    return kwargs


def _has_alpha(image: Image.Image) -> bool:
    if "A" in image.getbands():
        return True
    return image.mode == "P" and "transparency" in image.info


def _resize_if_needed(image: Image.Image, max_long_edge: int | None) -> Image.Image:
    if not max_long_edge or max_long_edge <= 0:
        return image.copy()

    width, height = image.size
    current_long_edge = max(width, height)
    if current_long_edge <= max_long_edge:
        return image.copy()

    scale = max_long_edge / current_long_edge
    new_size = (
        max(1, int(round(width * scale))),
        max(1, int(round(height * scale))),
    )
    return image.resize(new_size, Image.Resampling.LANCZOS)


def _quantize_png(image: Image.Image, colors: int) -> Image.Image:
    if colors <= 0:
        return image

    method = Image.Quantize.FASTOCTREE if _has_alpha(image) else Image.Quantize.MEDIANCUT
    try:
        return image.quantize(
            colors=colors,
            method=method,
            dither=Image.Dither.FLOYDSTEINBERG,
        )
    except ValueError:
        return image.quantize(colors=colors)


def _safe_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0
