from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from image_tool.processor import ProcessOptions, discover_inputs, process_sources


class ProcessorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_discover_inputs_respects_supported_suffixes(self) -> None:
        images = self.root / "images"
        images.mkdir()
        nested = images / "nested"
        nested.mkdir()

        Image.new("RGB", (16, 16), "#336699").save(images / "cover.png")
        Image.new("RGBA", (16, 16), (255, 0, 0, 120)).save(nested / "sprite.tga")
        (images / "notes.txt").write_text("ignore me", encoding="utf-8")

        sources = discover_inputs([images], recursive=True)
        self.assertEqual([item.path.name for item in sources], ["cover.png", "sprite.tga"])

    def test_convert_tga_to_png_and_jpg(self) -> None:
        source = self.root / "sample.tga"
        Image.new("RGBA", (32, 24), (25, 180, 90, 150)).save(source)

        png_results = process_sources(
            discover_inputs([source], recursive=False),
            ProcessOptions(output_format="png", output_dir=self.root / "png-out"),
        )
        png_output = self.root / "png-out" / "sample.png"
        self.assertEqual(png_results[0].status, "done")
        self.assertTrue(png_output.exists())

        jpg_results = process_sources(
            discover_inputs([source], recursive=False),
            ProcessOptions(output_format="jpg", output_dir=self.root / "jpg-out"),
        )
        jpg_output = self.root / "jpg-out" / "sample.jpg"
        self.assertEqual(jpg_results[0].status, "done")
        self.assertTrue(jpg_output.exists())

        with Image.open(jpg_output) as image:
            self.assertEqual(image.mode, "RGB")

    def test_folder_processing_keeps_relative_path(self) -> None:
        source_root = self.root / "assets"
        source_root.mkdir()
        nested = source_root / "effects"
        nested.mkdir()

        file_path = nested / "smoke.tga"
        Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(file_path)

        results = process_sources(
            discover_inputs([source_root], recursive=True),
            ProcessOptions(output_format="png", output_dir=self.root / "output", keep_structure=True),
        )

        self.assertEqual(results[0].status, "done")
        self.assertTrue((self.root / "output" / "effects" / "smoke.png").exists())

    def test_extreme_jpg_resizes_long_edge(self) -> None:
        source = self.root / "photo.png"
        Image.new("RGB", (1600, 900), "#884422").save(source)

        results = process_sources(
            discover_inputs([source], recursive=False),
            ProcessOptions(
                output_format="jpg",
                output_dir=self.root / "jpg-extreme",
                compression_preset="extreme",
                jpg_quality=35,
                max_long_edge=400,
                strip_metadata=True,
            ),
        )

        output_path = self.root / "jpg-extreme" / "photo.jpg"
        self.assertEqual(results[0].status, "done")
        self.assertTrue(output_path.exists())

        with Image.open(output_path) as image:
            self.assertEqual(max(image.size), 400)

    def test_extreme_png_quantizes_colors(self) -> None:
        source = self.root / "sprite.tga"
        image = Image.new("RGBA", (128, 128))
        for x in range(128):
            for y in range(128):
                image.putpixel((x, y), (x * 2, y * 2, (x + y) % 256, 255 if (x + y) % 3 else 140))
        image.save(source)

        results = process_sources(
            discover_inputs([source], recursive=False),
            ProcessOptions(
                output_format="png",
                output_dir=self.root / "png-extreme",
                compression_preset="extreme",
                png_palette_colors=32,
                strip_metadata=True,
            ),
        )

        output_path = self.root / "png-extreme" / "sprite.png"
        self.assertEqual(results[0].status, "done")
        self.assertTrue(output_path.exists())

        with Image.open(output_path) as compressed:
            colors = compressed.getcolors(maxcolors=1000000)
            self.assertIsNotNone(colors)
            self.assertLessEqual(len(colors), 32)


if __name__ == "__main__":
    unittest.main()
