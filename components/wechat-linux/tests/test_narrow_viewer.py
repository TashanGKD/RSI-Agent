"""Narrow official viewers keep the same Save control as wide ones."""
import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import image_client


def viewer(width):
    return {'id': '0x4000d0', 'title': 'Photos and Videos',
            'x': 12, 'y': 30, 'width': width, 'height': 600}


class NarrowViewerTests(unittest.TestCase):
    def test_save_glyph_left_of_the_old_search_start_is_found(self):
        tiny = Image.new('RGB', (4, 4), (255, 0, 0))
        digest = hashlib.sha256(tiny.tobytes()).hexdigest()
        capture = Image.new('RGB', (900, 700), (10, 10, 10))
        capture.paste(tiny, (12 + 120, 30 + 10))
        with patch.object(image_client, 'SAVE_GLYPH', ((4, 4), digest)):
            proof = image_client.viewer_save_proof(viewer(430), capture)
        self.assertEqual(proof['layout'], 'save-glyph')
        self.assertEqual(proof['point'][0], 12 + 120 + 9)

    def test_narrow_viewer_without_a_known_control_still_defers(self):
        capture = Image.new('RGB', (900, 700), (10, 10, 10))
        with self.assertRaises(image_client.UnrecognizedSaveToolbar):
            image_client.viewer_save_proof(viewer(430), capture)

    def test_viewer_narrower_than_the_supported_minimum_defers(self):
        capture = Image.new('RGB', (900, 700), (10, 10, 10))
        with self.assertRaisesRegex(ValueError, 'unsupported complete viewer geometry'):
            image_client.viewer_save_proof(viewer(280), capture)

