"""Offline checks. Run python -B -m unittest discover -s scripts."""
from datetime import date, timedelta
import re
import unittest
from pathlib import Path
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
            for old in ("Contributions", "Active days", "Longest streak", "Last 30 days"):
                self.assertNotIn(old, content)
            line = root.find('.//{*}g[@class="trend"]')
            if name.startswith("stats"):
                self.assertIsNotNone(line)
                self.assertEqual(line.findall(".//{*}text"), [])
                self.assertNotIn("<tspan", content)
                self.assertIn("30-day trend", content)
                width = int(root.get("width"))
                points = line.find('{*}path[@stroke]').get("d")[1:].split()
                self.assertEqual(len(points), 30)
                xs = [float(pt.split(",")[0]) for pt in points]
                self.assertGreater(xs[-1] - xs[0], width * .9)
                self.assertTrue(all(x < y for x, y in zip(xs, xs[1:])))
            else:
                self.assertIsNone(line)

    def test_trend_is_recent_and_can_be_flat(self):
        # A spike 31 days ago should not affect the 30-day scale.
        counts = [9000] + [0]*29 + [1]
        for recent in (counts, [0]*31):
            days = self.days[:-31] + [Day(d.date, n) for d, n in zip(self.days[-31:], recent)]
            for name, content in render(days).items():
                if not name.startswith("stats"):
                    continue
                group = ET.fromstring(content).find('.//{*}g[@class="trend"]')
                path = group.find('{*}path[@stroke]').get("d")
                points = [tuple(map(float, pt.split(","))) for pt in path[1:].split()]
                marker = group.find("{*}circle")
                self.assertEqual(points[-1], (float(marker.get("cx")), float(marker.get("cy"))))
                self.assertEqual(len({y for _, y in points[:-1]}), 1)
                if recent[-1]:
                    self.assertGreater(points[0][1] - points[-1][1], 40)
                else:
                    self.assertEqual(points[0][1], points[-1][1])

    def test_daily_markers_and_compact_dates(self):
        for name, content in render(self.days).items():
            root = ET.fromstring(content)
            for cls, fmt in (("full", "%Y.%m.%d"), ("compact", "%Y.%m")):
                span = root.find(f'.//{{*}}text[@class="dates {cls}"]')
                self.assertEqual(span.text, f"{self.start:{fmt}} – {self.today:{fmt}}")
            if not name.startswith("stats"):
                continue
            trend = root.find('.//{*}g[@class="trend"]')
            samples = trend.find('{*}path[@stroke]').get("d")[1:].split()
            points = [(float(x), float(y)) for x, y in (s.split(",") for s in samples)]
            circles = trend.findall('.//{*}circle')
            self.assertEqual([(float(c.get("cx")), float(c.get("cy"))) for c in circles], points)
            self.assertEqual(circles[-1].get("class"), "latest")
            self.assertEqual(len(circles), 30)

    def test_snake_timing_is_independent_of_route_length(self):
        # Cover both the shortest path and a busy year with a partial 54th week.
        for counts in ([0]*364 + [1], [1]*372):
            days = [Day(self.start + timedelta(days=i), n) for i, n in enumerate(counts)]
            content = render(days)["stats-dark.svg"]
            root = ET.fromstring(content)
            track = root.find('.//{*}path[@id="track"]').get("d")[1:].split()
            self.assertEqual(len(track), len(route(days)))
            motion = root.findall(".//{*}animateMotion")
            for part in motion:
                ref = part.find("{*}mpath").get("{http://www.w3.org/1999/xlink}href")
                self.assertEqual(ref, "#track")
            duration = float(motion[0].get("dur").rstrip("s"))
            step = duration / (len(track)-1)
            times = re.search(r"@keyframes eat\{0%,([\d.]+)%\{opacity:0\}([\d.]+)%", content)
            hidden, restored = (float(n)*duration/100 for n in times.groups())
            self.assertAlmostEqual(hidden, len(motion)*step, delta=.005)
            self.assertAlmostEqual(restored, (len(motion)+8)*step, delta=.005)

    def test_published_cards_stay_in_sync(self):
        # An older external publisher once brought the four metric tiles back.
        # Check the checked-in files without requiring a network call or fresh dates.
        profile = Path(__file__).resolve().parents[1] / "profile"
        for filename in render(self.days):
            root = ET.parse(profile / filename)
            self.assertEqual(len(root.findall(".//{*}animateMotion")), 6)
            trend = root.find('.//{*}g[@class="trend"]')
            self.assertEqual(trend is not None, filename.startswith("stats"))
            for text in root.findall(".//{*}text"):
                self.assertNotIn(text.text, ("Contributions", "Active days", "Longest streak", "Last 30 days"))

    def test_readme_uses_one_source_per_theme(self):
        root = Path(__file__).resolve().parents[1]
        readme = (root / "README.md").read_text("utf-8")
        pictures = re.findall(r"<picture>(.*?)</picture>", readme, re.S)
        self.assertEqual(len(pictures), 3)
        for picture, (night, day) in zip(pictures, (
            ("./assets/litz-macao-night.jpg", "./assets/litz-macao-v2.jpg"),
            ("./profile/stats-dark.svg", "./profile/stats.svg"),
            ("/screenshots/night.jpg", "/screenshots/grid.jpg"),
        )):
            self.assertEqual(picture.count("<source "), 2)
            for scheme, suffix in (("dark", night), ("light", day)):
                prefix = f'media="(prefers-color-scheme: {scheme})" srcset="'
                self.assertIn(prefix, picture)
                src = picture.split(prefix, 1)[1].split('"', 1)[0]
                path = src.partition("?")[0]
                self.assertTrue(path.endswith(suffix), src)
                if suffix.startswith("./"):
                    self.assertTrue((root / path).is_file())
                if scheme == "light":
                    self.assertIn(f'src="{src}"', picture)
        self.assertNotIn("最长连续活跃天数", readme)
