"""Pixel-level regressions for the baked art; Pillow is only needed for art checks."""
import unittest
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None

ASSETS = Path(__file__).resolve().parents[1] / 'assets/motion'
HUMANOIDS = ('mage', 'archer', 'priest', 'goblin', 'skeleton', 'orc')


@unittest.skipIf(Image is None, 'Install Pillow to run the optional art checks')
class CharacterMotionTests(unittest.TestCase):
    def sheet(self, kind):
        with Image.open(ASSETS / f'{kind}.png') as source:
            return source.convert('RGBA')

    def test_all_action_cells_are_present_and_fit_the_cell(self):
        for kind in HUMANOIDS:
            sheet = self.sheet(kind)
            columns = 19 if kind in ('mage', 'archer', 'priest') else 13
            self.assertEqual(sheet.size, (columns * 96, 384), kind)
            for row in range(4):
                for col in range(columns):
                    with self.subTest(kind=kind, row=row, col=col):
                        bounds = sheet.crop((col * 96, row * 96, (col + 1) * 96, (row + 1) * 96)).getbbox()
                        self.assertIsNotNone(bounds)
                        self.assertTrue(0 < bounds[0] < bounds[2] < 96)
                        self.assertTrue(0 < bounds[1] < bounds[3] < 96)

    def test_archer_and_priest_have_six_distinct_foot_poses(self):
        for kind in ('archer', 'priest'):
            sheet = self.sheet(kind)
            for row in range(4):
                with self.subTest(kind=kind, row=row):
                    feet = [sheet.crop((col * 96 + 30, row * 96 + 61,
                                        col * 96 + 65, row * 96 + 73)).tobytes() for col in range(1, 7)]
                    self.assertEqual(len(set(feet)), 6, 'Repeated foot poses cause visible gait stalls')

    def test_attack_limbs_do_not_form_detached_pixel_islands(self):
        from tools.build_character_motion import components

        for kind in HUMANOIDS:
            sheet = self.sheet(kind)
            for row in range(4):
                for col in range(7, sheet.width // 96):
                    with self.subTest(kind=kind, row=row, col=col):
                        alpha = sheet.crop((col * 96, row * 96, (col + 1) * 96, (row + 1) * 96)).getchannel('A')
                        regions = sorted((len(region) for region in components(alpha, 90)), reverse=True)
                        # At native scale, four opaque detached pixels can already be an entire hand.
                        self.assertLess(max(regions[1:], default=0), 4)


if __name__ == '__main__':
    unittest.main()
