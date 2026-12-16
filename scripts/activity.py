"""Build the profile artwork from GitHub's signed-out contribution calendar.

Python 3.10+ with no dependencies. Run: python scripts/activity.py --out profile
"""
import argparse
from dataclasses import dataclass
from datetime import date, datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

CALENDAR = "https://github.com/users/Tangzishun-Li/contributions"


@dataclass(frozen=True)
class Day:
    date: date
    count: int


class Calendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = {}
        self.counts = {}
        self.tip = None
        self.in_heading = False
        self.heading = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h2" and a.get("id") == "js-contribution-activity-description":
            self.in_heading = True
        elif tag == "td" and "data-date" in a:
            self.cells[a["id"]] = date.fromisoformat(a["data-date"])
        elif tag == "tool-tip":
            self.tip = a.get("for")

    def handle_endtag(self, tag):
        if tag == "h2":
            self.in_heading = False
        elif tag == "tool-tip":
            self.tip = None

    def handle_data(self, data):
        if self.in_heading:
            self.heading += data
        if self.tip:
            m = re.match(r"\s*(No|[\d,]+) contributions?\b", data, re.I)
            if m:
                self.counts[self.tip] = (0 if m[1].lower() == "no"
                                         else int(m[1].replace(",", "")))

    def days(self, today):
        heading = re.search(r"([\d,]+)\s+contributions?\b", self.heading)
        if not heading:
            raise ValueError("Missing GitHub calendar heading")
        if self.cells.keys() - self.counts.keys():
            raise ValueError("Missing daily counts")
        days = [Day(d, self.counts[k]) for k, d in
                sorted(self.cells.items(), key=lambda item: item[1])]
        return checked(days, int(heading[1].replace(",", "")), today)


def checked(days, total, today):
    if not 365 <= len(days) <= 372:
        raise ValueError("Incomplete GitHub year")
    if days[0].date.weekday() != 6 or any(
        (b.date - a.date).days != 1 for a, b in zip(days, days[1:])
    ):
        raise ValueError("Unexpected calendar alignment or gap")
    if abs((today - days[-1].date).days) > 1:
        raise ValueError("Stale calendar")
    if any(type(d.count) is not int or d.count < 0 for d in days):
        raise ValueError("Invalid daily contribution count")
    if total < 1 or total != sum(d.count for d in days):
        raise ValueError("Contribution counts inconsistent with GitHub total")
    return days


def from_snapshot(data, today):
    days = [Day(date.fromisoformat(key), n) for key, n in data["days"]]
    return checked(days, data["total"], today)


def download():
    request = Request(CALENDAR, headers={
        "Accept-Language": "en-US,en;q=0.9",
        "User-Agent": "Litz-profile/1.0 (+https://github.com/Tangzishun-Li)",
    })
    with urlopen(request, timeout=25) as response:
        if response.status != 200 or response.headers.get_content_type() != "text/html":
            raise ValueError("Unexpected calendar response")
        return response.read(2_000_000).decode("utf-8")


def metrics(days):
    run = best = 0
    for d in days:
        run = run + 1 if d.count else 0
        best = max(best, run)
    return (sum(d.count for d in days), sum(d.count > 0 for d in days),
            best, sum(d.count for d in days[-30:]))


# Paper, ink and vermilion. Ranges are fixed so one unusually busy day
# doesn't wash out the rest of the year.
@dataclass(frozen=True)
class Palette:
    paper: str
    ink: str
    muted: str
    accent: str
    cells: tuple[str, ...]


LIGHT = Palette("#fbf5eb", "#292723", "#655d52", "#b83c25",
                ("#eae3d8", "#b7bdb6", "#80908a", "#4a5e5d", "#233330"))
DARK = Palette("#171c22", "#f0e8db", "#c2b9ac", "#ff8666",
               ("#2a3138", "#50615f", "#798f8d", "#a7b8b2", "#e1e5d9"))


def intensity(n):
    return sum(n >= start for start in (1, 5, 20, 100))


def svg(height, title, body, width=960):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">\n'
            f'<title id="title">{title}</title>\n'
            '<g font-family="Arial, Helvetica, sans-serif">\n' +
            "\n".join(body) + "\n</g>\n</svg>\n")


def summary(days, p, small):
    values = metrics(days)
    labels = ("Contributions", "Active days", "Longest streak", "Last 30 days")
    body = [
        f'<defs><linearGradient id="wash" x2="0" y2="1">'
        f'<stop stop-color="{p.accent}" stop-opacity=".24"/>'
        f'<stop offset="1" stop-color="{p.accent}" stop-opacity=".015"/>'
        '</linearGradient></defs>'
    ]
    positions = [(12, 0), (259, 0), (474, 0), (705, 0)]
    if small:
        positions = [(12, 0), (258, 0), (12, 103), (258, 103)]
    for (x, y), value, label in zip(positions, values, labels):
        body.append(f'<g transform="translate(0 {y})">')
        body.append(f'<text x="{x}" y="29" font-size="20" fill="{p.muted}">{label}</text>')
        suffix = "day" if value == 1 else "days"
        unit = (f'<tspan font-size="22" fill="{p.muted}"> {suffix}</tspan>'
                if label == "Longest streak" else "")
        color = p.accent if label == "Last 30 days" else p.ink
        size = 58 if value < 10000 else 45
        body.append(f'<text x="{x-1}" y="86" font-family="Times New Roman, Georgia, serif" '
                    f'font-size="{size}" fill="{color}">{value:,}{unit}</text>')
        body.append('</g>')
    if small:
        body.append('<g transform="translate(-447 103)">')
    points = [d.count for d in days[-30:]]
    x = 823 if values[-1] < 1000 else 864
    pts = [(x + (948-x)*i/29, 85 - 59*v/max(1, max(points))) for i, v in enumerate(points)]
    line = "M" + " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
    body.extend([
        f'<path d="{line} V90 H{x} Z" fill="url(#wash)"/>',
        f'<path d="{line}" stroke="{p.accent}" fill="none" stroke-width="2.5" '
        'stroke-linecap="round" stroke-linejoin="round"/>',
        f'<circle cx="948" cy="{pts[-1][1]:.1f}" r="4" fill="{p.accent}"/>',
    ])
    description = ", ".join(f"{label} {v:,}" for label, v in zip(labels, values))
    if small:
        body.append('</g>')
    return description, body


def route(days):
    """Shortest left-to-right path with one vertical pass per week.

    Keep the best path for each exit row so the snake never doubles back
    over its own tail while eating both ends of a busy week.
    """
    paths = {y: [(-2, y), (-1, y)] for y in range(7)}
    for x in range((len(days) + 6) // 7):
        rows = [i for i, d in enumerate(days[7*x:7*x+7]) if d.count]
        options = {}
        for start, prefix in paths.items():
            for end in range(7):
                lo, hi = sorted((start, end))
                if rows and (lo > rows[0] or hi < rows[-1]):
                    continue
                step = 1 if end >= start else -1
                candidate = prefix + [(x, y) for y in range(start, end+step, step)]
                if end not in options or len(candidate) < len(options[end]):
                    options[end] = candidate
        paths = options
    path = min(paths.values(), key=len)
    x, y = path[-1]
    return path + [(x+i, y) for i in range(1, 9)]


def snake(days, p, small=False):
    path = route(days)
    visits = {xy: i for i, xy in enumerate(path)}
    step = .154
    duration = (len(path)-1) * step
    offset = 11 * step
    cols = (len(days) + 6) // 7
    pitch = min(18, 936 // (cols-1))
    left = (960 - (cols-1)*pitch) // 2
    top = 48 if small else 39
    caption = 27 if small else 16
    body = [
        f'<style>.dot{{animation:eat {duration:.3f}s linear infinite}}'
        '@keyframes eat{0%,10%{opacity:0}16%,99.9%{opacity:1}}'
        '@media(prefers-reduced-motion:reduce){.snake{display:none}.dot{animation:none}}</style>',
    ]
    for i, day in enumerate(days):
        x, y = divmod(i, 7)
        cx, cy = left + pitch*x, top + pitch*y
        if day.date.day == 1 and x < cols-1 and (not small or day.date.month % 2):
            body.append(f'<text x="{cx-6}" y="{top-22}" fill="{p.muted}" font-size="{caption}">'
                        f'{day.date:%b}</text>')
        base = f'<rect x="{cx-7}" y="{cy-7}" width="14" height="14" rx="3"'
        body.append(f'{base} fill="{p.cells[0]}"/>')
        if day.count:
            delay = visits[x, y] * step - offset
            body.append(f'{base} fill="{p.cells[intensity(day.count)]}" class="dot" '
                        f'style="animation-delay:{delay:.3f}s">'
                        f'<title>{day.date} · {day.count:,}</title></rect>')

    # The head and each tail segment follow the same path one step apart.
    # The path runs beyond both edges so the loop seam is off the grid.
    track = "M" + " ".join(f"{left+x*pitch},{top+y*pitch}" for x, y in path)
    body.append(f'<g class="snake" fill="{p.accent}">')
    for i in reversed(range(6)):
        r = 8.6 - i*.85
        body.append(f'<g opacity="{1-i*.098:.2f}"><animateMotion dur="{duration:.3f}s" '
                    f'begin="{i*step-offset:.3f}s" repeatCount="indefinite" rotate="auto" '
                    f'path="{track}"/><rect x="{-r:.1f}" y="{-r:.1f}" width="{2*r:.1f}" '
                    f'height="{2*r:.1f}" rx="{r*.65:.1f}"/>')
        if not i:
            body.append('<circle cx="3" cy="-3.5" r="1.7" fill="white"/>'
                        '<circle cx="3" cy="3.5" r="1.7" fill="white"/>')
        body.append('</g>')
    body.append('</g>')
    span = f"{days[0].date:%d %b %Y} – {days[-1].date:%d %b %Y}"
    bottom = 207 if small else 186
    body.append(f'<text x="6" y="{bottom}" fill="{p.muted}" font-size="{caption}">{span}</text>')
    legend = (518, 583, 658, 733, 835) if small else (629, 679, 740, 807, 886)
    box = 21 if small else 14
    for x, color, label in zip(legend, p.cells, ("0", "1+", "5+", "20+", "100+")):
        body.append(f'<rect x="{x}" y="{bottom-box+1}" width="{box}" height="{box}" rx="3" fill="{color}"/>'
                    f'<text x="{x+box+7}" y="{bottom}" fill="{p.muted}" font-size="{caption}">{label}</text>')
    return span, body


def artwork(days, p, *, small=False, standalone=False):
    # The browser's OS theme and GitHub's selected theme can disagree.
    # Draw the paper too, so labels have the same contrast on either page.
    span, grid = snake(days, p, small)
    title = f"Tangzishun-Li · GitHub · {span}"
    width, height = (536, 352) if small else (1000, 330)
    if standalone:
        height = 228
    body = [f'<rect width="{width}" height="{height}" rx="14" fill="{p.paper}"/>']
    if not standalone:
        description, stats = summary(days, p, small)
        title += f" · {description}"
        dx, y = (12, 215) if small else (20, 114)
        body.extend([f'<g transform="translate({dx} 8)">', *stats, '</g>',
                     f'<path d="M{dx+10} {y}H{width-dx-10}" stroke="{p.cells[1]}" opacity=".56"/>'])
    transform = "translate(12 226) scale(.533333)" if small else "translate(20 126)"
    if standalone:
        transform = "translate(20 15)"
    body.extend([f'<g transform="{transform}">', *grid, '</g>'])
    return svg(height, title, body, width)


def render(days):
    files = {}
    for suffix, palette in (("", LIGHT), ("-dark", DARK)):
        files[f"stats{suffix}.svg"] = artwork(days, palette)
        files[f"stats-small{suffix}.svg"] = artwork(days, palette, small=True)
        files[f"github-contribution-grid-snake{suffix}.svg"] = artwork(days, palette, standalone=True)
    for content in files.values():
        ET.fromstring(content)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--calendar", type=Path, help="Use a saved GitHub HTML response")
    source.add_argument("--snapshot", type=Path, help="Use calendar-cache/calendar.json")
    args = parser.parse_args()
    today = datetime.now(timezone.utc).date()
    if args.snapshot:
        days = from_snapshot(json.loads(args.snapshot.read_text("utf-8")), today)
    else:
        calendar = Calendar()
        calendar.feed(args.calendar.read_text("utf-8") if args.calendar else download())
        calendar.close()
        days = calendar.days(today)
    files = render(days)
    args.out.mkdir(parents=True, exist_ok=True)
    for filename, content in files.items():
        (args.out / filename).write_text(content, encoding="utf-8", newline="\n")
    print(f"{days[0].date} .. {days[-1].date} | contributions, active days, "
          f"longest streak, last 30 days = {metrics(days)}")


if __name__ == "__main__":
    main()
