"""Tests of the geometry helpers: overlaps, pushing, free room, bands."""

import unittest

from usb_dashboard import catalog
from usb_dashboard import layout
from usb_dashboard.layout import Box


class BoxTest(unittest.TestCase):
    """The Box rectangle."""

    def test_edges(self):
        """The right and bottom edges are the first column and line after the box."""
        box = Box(10, 20, 30, 40)
        self.assertEqual((box.right, box.bottom), (40, 60))

    def test_touching_boxes_do_not_intersect(self):
        """Sharing an edge is not an overlap: widgets can sit side by side."""
        # Sharing an edge is not an overlap: widgets can sit side by side.
        self.assertFalse(Box(0, 0, 10, 10).intersects(Box(10, 0, 10, 10)))

    def test_overlapping_boxes_intersect(self):
        """Boxes that share at least one pixel intersect."""
        self.assertTrue(Box(0, 0, 10, 10).intersects(Box(9, 9, 10, 10)))

    def test_inside_screen(self):
        """A box must be entirely on the 480 x 320 screen."""
        self.assertTrue(Box(0, 0, catalog.WIDTH, catalog.HEIGHT).inside_screen())
        self.assertFalse(Box(1, 0, catalog.WIDTH, 10).inside_screen())
        self.assertFalse(Box(-1, 0, 10, 10).inside_screen())

    def test_at_keeps_the_size(self):
        """Moving a box changes its corner, not its size."""
        self.assertEqual(Box(1, 2, 3, 4).at(5, 6), Box(5, 6, 3, 4))


class OverlapsTest(unittest.TestCase):
    """Finding overlapping widgets."""

    def test_reports_each_pair_once(self):
        """Each overlapping pair is listed once, whatever the order."""
        boxes = {"a": Box(0, 0, 10, 10), "b": Box(5, 5, 10, 10), "c": Box(50, 50, 5, 5)}
        self.assertEqual(layout.overlaps(boxes), [("a", "b")])

    def test_default_widgets_do_not_overlap(self):
        """The widgets of a new configuration are a valid layout."""
        boxes = {name: Box(x, y, *catalog.TYPES[kind].size)
                 for name, kind, x, y in catalog.DEFAULT_WIDGETS}
        self.assertEqual(layout.overlaps(boxes), [])
        self.assertTrue(all(box.inside_screen() for box in boxes.values()))


class PushTest(unittest.TestCase):
    """Pushing widgets out of the way."""

    def test_nothing_to_push(self):
        """Without overlap, pushing changes nothing."""
        boxes = {"a": Box(0, 0, 50, 50), "b": Box(100, 0, 50, 50)}
        self.assertEqual(layout.push(boxes, "a"), boxes)

    def test_overlapped_widget_moves_to_the_nearest_free_side(self):
        """The overlapped widget goes to the side that needs the smallest move."""
        boxes = {"a": Box(40, 0, 50, 50), "b": Box(60, 0, 50, 50)}
        result = layout.push(boxes, "a")
        self.assertEqual(result["a"], boxes["a"])  # the moved widget never moves
        self.assertEqual(result["b"], Box(90, 0, 50, 50))  # pushed to its right

    def test_pushing_cascades(self):
        """A pushed widget pushes the ones it now overlaps."""
        boxes = {"a": Box(0, 0, 50, 50), "b": Box(40, 0, 50, 50), "c": Box(90, 0, 50, 50)}
        result = layout.push(boxes, "a")
        self.assertEqual(layout.overlaps(result), [])
        self.assertEqual(result["c"].x, 100)  # b moved to x=50, which pushed c

    def test_no_room_gives_none(self):
        """When nobody can move aside, the push fails with None."""
        # Two screen-wide widgets: nothing can move aside.
        full = (catalog.WIDTH, catalog.HEIGHT)
        boxes = {"a": Box(0, 0, *full), "b": Box(0, 0, *full)}
        self.assertIsNone(layout.push(boxes, "a"))


class FreeSpotTest(unittest.TestCase):
    """Finding room for a new widget."""

    def test_empty_screen_starts_at_the_corner(self):
        """On an empty screen the first free spot is the top-left corner."""
        self.assertEqual(layout.free_spot({}, 100, 50), (0, 0))

    def test_skips_occupied_areas(self):
        """The spot found never overlaps an existing widget."""
        boxes = {"a": Box(0, 0, 100, 50)}
        x, y = layout.free_spot(boxes, 100, 50)
        self.assertFalse(Box(x, y, 100, 50).intersects(boxes["a"]))

    def test_none_when_the_widget_does_not_fit(self):
        """No spot is found on a full screen."""
        boxes = {"a": Box(0, 0, catalog.WIDTH, catalog.HEIGHT)}
        self.assertIsNone(layout.free_spot(boxes, 10, 10))


class BandsTest(unittest.TestCase):
    """The strips compared between refreshes."""

    def test_widgets_sharing_lines_share_a_band(self):
        """Widgets that share lines are in one band; a gap starts another."""
        boxes = {"a": Box(0, 0, 10, 40), "b": Box(20, 30, 10, 40), "c": Box(0, 100, 10, 20)}
        self.assertEqual(layout.bands(boxes), [(0, 70), (100, 120)])

    def test_no_widgets_no_bands(self):
        """An empty layout has no bands."""
        self.assertEqual(layout.bands({}), [])


if __name__ == "__main__":
    unittest.main()


class HeadlineMetricsTest(unittest.TestCase):
    """layout.headline_metrics(): the text scales with the number of headlines."""

    def test_one_headline_gets_the_largest_text(self):
        """A single line is capped, not stretched over the whole card."""
        self.assertEqual(layout.headline_metrics(1, 200),
                         (layout.MAX_HEADLINE_FONT, layout.MAX_HEADLINE_SPACING))

    def test_ten_headlines_fit_in_the_card(self):
        """The last baseline stays inside the card, with the font below the spacing."""
        font, spacing = layout.headline_metrics(10, 200)
        self.assertLessEqual(layout.HEADLINES_TOP + 9 * spacing, 200 - layout.HEADLINES_BOTTOM_MARGIN)
        self.assertLess(font, spacing)

    def test_more_headlines_never_grow_the_text(self):
        """The font and the spacing only shrink as headlines are added."""
        results = [layout.headline_metrics(n, 200) for n in range(1, 11)]
        self.assertEqual(results, sorted(results, reverse=True))

    def test_the_font_has_a_floor(self):
        """A tiny card does not give an unreadable font."""
        self.assertEqual(layout.headline_metrics(10, 60)[0], layout.MIN_HEADLINE_FONT)

    def test_the_catalog_allows_ten_headlines_by_default(self):
        """The news feed offers up to 10 headlines and shows 10 by default."""
        option = next(o for o in catalog.TYPES["rss"].options if o.name == "count")
        self.assertEqual((option.default, option.maximum), ("10", 10))
