"""Offline checks. Run python -B -m unittest discover -s scripts."""
from datetime import date, timedelta
import unittest
import xml.etree.ElementTree as ET

from activity import Calendar, Day, from_snapshot, metrics, render, route


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.start = date(2025, 12, 14)  # Sunday
        self.days = [Day(self.start + timedelta(days=i), int(i % 5 == 0))
                     for i in range(368)]
        self.today = self.days[-1].date

    def test_calendar(self):
        cells = [f'<td id="d{i}" data-date="{d.date}"></td>' for i, d in enumerate(self.days)]
        tips = [f'<tool-tip for="d{i}">{"1 contribution" if d.count else "No contributions"} on day {i}.</tool-tip>'
                for i, d in enumerate(self.days)]
        heading = '<h2 id="js-contribution-activity-description">74 contributions</h2>'

        def parse(page, today=self.today):
            cal = Calendar()
            cal.feed(page)
            cal.close()
            return cal.days(today)

        html = heading + "".join(reversed(cells)) + "".join(tips)
        self.assertEqual(parse(html), self.days)
        for broken in ("", html.replace(tips[8], ""), html.replace("74 contributions", "73 contributions"),
                       html.replace(str(self.days[5].date), str(self.days[6].date))):
            with self.assertRaises(ValueError):
                parse(broken)
        with self.assertRaises(ValueError):
            parse(html, self.today + timedelta(days=3))

    def test_snapshot(self):
        data = {"total": 74, "days": [[d.date.isoformat(), d.count] for d in self.days]}
        self.assertEqual(from_snapshot(data, self.today), self.days)
        data["days"][5][1] = -1
        with self.assertRaises(ValueError):
            from_snapshot(data, self.today)

    def test_metrics(self):
        self.assertEqual(metrics(self.days), (74, 74, 1, 6))
        recent = [Day(self.today, n) for n in (2, 3, 0, 1, 0, 7, 2, 1000)]
        self.assertEqual(metrics(recent), (1015, 6, 3, 1015))

    def test_snake_visits_every_contribution_once(self):
        for days in (self.days, [Day(d.date, 1) for d in self.days],
                     [Day(d.date, int(i % 7 in (0, 6))) for i, d in enumerate(self.days)]):
            path = route(days)
            self.assertEqual(len(path), len(set(path)))
            self.assertTrue(all(abs(x-u) + abs(y-v) == 1
                                for (x, y), (u, v) in zip(path, path[1:])))
            self.assertTrue({divmod(i, 7) for i, d in enumerate(days) if d.count} <= set(path))

    def test_svg_set_and_motion(self):
        images = render(self.days)
        self.assertEqual(len(images), 6)
        self.assertEqual(images, render(self.days))
        for name, content in images.items():
            root = ET.fromstring(content)
            self.assertNotIn("script", content.lower())
            self.assertEqual(len(root.findall('.//*[@class="dot"]')), 74)
            self.assertEqual(len(root.findall('.//{*}animateMotion')), 6)
            self.assertIn("prefers-reduced-motion", content)
            paper = root.find("./{*}g/{*}rect")
            self.assertEqual(paper.get("fill"), "#171c22" if "-dark" in name else "#fbf5eb")
            self.assertEqual(paper.get("width"), root.get("width"))
            self.assertEqual(paper.get("height"), root.get("height"))
            if name.startswith("stats"):
                self.assertIn("Contributions 74", content)
