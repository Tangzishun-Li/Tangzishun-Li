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
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">\n'
            f'<title id="title">{title}</title>\n'
            '<g font-family="Arial, Helvetica, sans-serif">\n' +
            "\n".join(body) + "\n</g>\n</svg>\n")


def trend(days, p, width, small):
    """One point per day. Keep a linear scale and mark the latest day."""
    counts = [day.count for day in days[-30:]]
    peak = max(1, max(counts))
    edge, top, baseline = (14, 12, 54) if small else (32, 21, 75)
    end = width - edge
    points = [(edge + (end-edge)*i/max(1, len(counts)-1),
               baseline - (baseline-top)*count/peak)
              for i, count in enumerate(counts)]
    path = "M" + " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    body = [
        '<defs><linearGradient id="wash" x2="0" y2="1">'
        f'<stop stop-color="{p.accent}" stop-opacity=".28"/>'
        f'<stop offset="1" stop-color="{p.accent}" stop-opacity="0"/>'
        '</linearGradient></defs>',
        '<g class="trend">',
        f'<path d="{path} V{baseline+10} H{edge} Z" fill="url(#wash)"/>',
        f'<path d="{path}" stroke="{p.accent}" fill="none" stroke-width="2.5" '
        'stroke-linecap="round" stroke-linejoin="round"/>',
        f'<g class="samples" fill="{p.paper}" stroke="{p.accent}" stroke-width="1.6">',
    ]
    for x, y in points[:-1]:
        body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{1.9 if small else 2.6}"/>')
    body.extend([
        '</g>',
        f'<circle class="latest" cx="{end}" cy="{points[-1][1]:.1f}" r="4.6" '
        f'fill="{p.accent}" stroke="{p.accent}" stroke-opacity=".18" stroke-width="8"/>',
        '</g>',
    ])
    return body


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
    top = 39
    # Start restoring each day as soon as the tail passes, regardless of route length.
    tail = 6
    hidden = 100 * tail * step / duration
    restored = 100 * (tail + 8) * step / duration
    track = "M" + " ".join(f"{left+x*pitch},{top+y*pitch}" for x, y in path)
    # Use the SVG viewport for small screens. GitHub chooses the image by theme.
    compact = ('.month,.dates{font-size:30px}.alternate,.full{display:none}'
               '.compact{display:inline}.legend{transform:translate(388px,189px) scale(1.78)}')
    if not small:
        compact = ('@media(max-width:600px){' + compact +
                   '.trend path[stroke]{stroke-width:4px}.samples{stroke-width:2px}'
                   '.samples circle{r:3.6px}.latest{r:6px;stroke-width:11px}}')
    body = [
        f'<defs><path id="track" d="{track}"/>'
        f'<clipPath id="grid"><rect x="{left-10}" y="{top-10}" '
        f'width="{(cols-1)*pitch+20}" height="{6*pitch+20}"/></clipPath></defs>',
        '<style>.compact{display:none}'
        f'.dot{{animation:eat {duration:.3f}s linear infinite}}'
        f'@keyframes eat{{0%,{hidden:.2f}%{{opacity:0}}{restored:.2f}%,100%{{opacity:1}}}}'
        '@media(prefers-reduced-motion:reduce){.snake{display:none}.dot{animation:none}}'
        + compact + '</style>',
    ]
    for i, day in enumerate(days):
        x, y = divmod(i, 7)
        cx, cy = left + pitch*x, top + pitch*y
        if day.date.day == 1 and x < cols-1:
            cls = "month" if day.date.month % 2 else "month alternate"
            body.append(f'<text class="{cls}" x="{min(cx-7, 900)}" y="15" '
                        f'fill="{p.muted}" font-size="17">'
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
    body.append(f'<g class="snake" fill="{p.accent}" clip-path="url(#grid)">')
    for i in reversed(range(tail)):
        r = 8.6 - i*.85
        body.append(f'<g opacity="{1-i*.098:.2f}"><animateMotion dur="{duration:.3f}s" '
                    f'begin="{i*step-offset:.3f}s" repeatCount="indefinite" rotate="auto">'
                    '<mpath xlink:href="#track"/></animateMotion>'
                    f'<rect x="{-r:.1f}" y="{-r:.1f}" width="{2*r:.1f}" '
                    f'height="{2*r:.1f}" rx="{r*.65:.1f}"/>')
        if not i:
            body.append(f'<circle cx="3" cy="-3.5" r="1.9" fill="{p.paper}"/>'
                        f'<circle cx="3" cy="3.5" r="1.9" fill="{p.paper}"/>')
        body.append('</g>')
    body.append('</g>')
    span = f"{days[0].date:%d %b %Y} – {days[-1].date:%d %b %Y}"
    body.append(f'<g font-size="17" fill="{p.muted}">')
    for cls, fmt in (("full", "%Y.%m.%d"), ("compact", "%Y.%m")):
        dates = f"{days[0].date:{fmt}} – {days[-1].date:{fmt}}"
        body.append(f'<text class="dates {cls}" x="{left-7}" y="189">{dates}</text>')
    body.append('<g class="legend" transform="translate(636 189)">')
    for x, color, label in zip((0, 53, 117, 181, 257), p.cells, ("0", "1+", "5+", "20+", "100+")):
        body.append(f'<rect x="{x}" y="-14" width="15" height="15" rx="3" fill="{color}"/>'
                    f'<text x="{x+22}" y="0">{label}</text>')
    body.append("</g></g>")
    return span, body


def artwork(days, p, *, small=False, standalone=False):
    span, grid = snake(days, p, small)
    title = f"Tangzishun-Li · GitHub · {span}"
    width, height = (536, 196) if small else (1000, 314)
    if standalone:
        height = 236
    body = [f'<rect width="{width}" height="{height}" rx="14" fill="{p.paper}"/>']
    if standalone:
        transform = "translate(20 25)"
    else:
        title += " · 近 30 天走势与年度贡献热力图 / 30-day trend and yearly contribution heatmap"
        body.extend(trend(days, p, width, small))
        transform = "translate(12 77) scale(.533333)" if small else "translate(20 104)"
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
