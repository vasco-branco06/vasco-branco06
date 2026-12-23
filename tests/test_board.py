import re
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "build_board.py"
ASSETS = ROOT / "assets"
SVGS = [ASSETS / "opera-game-light.svg", ASSETS / "opera-game-dark.svg"]
SVG_NS = "{http://www.w3.org/2000/svg}"
GAME = (
    "e4 e5 Nf3 d6 d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 Bg5 b5 "
    "Nxb5 cxb5 Bxb5+ Nbd7 O-O-O Rd8 Rxd7 Rxd7 Rd1 Qe6 Bxd7+ Nxd7 Qb8+ Nxb8 Rd8#"
).split()
FINAL = "1n1Rkb1r/p4ppp/4q3/4p1B1/4P3/8/PPP2PPP/2K5"
HOLD_POINTS = (0.2, 0.5, 0.8)


def expected_game():
    board = chess.Board()
    positions = [placed(board)]
    moves = []
    for san in GAME:
        move = board.push_san(san)
        moves.append((chess.square_name(move.from_square), chess.square_name(move.to_square)))
        positions.append(placed(board))
    return board, positions, moves


def placed(board):
    return {
        chess.square_name(square): ("w" if piece.color else "b") + piece.symbol().lower()
        for square, piece in board.piece_map().items()
    }


def braces(text):
    blocks = []
    depth = start = 0
    head = ""
    for index, char in enumerate(text):
        if char == "{":
            if depth == 0:
                head = text[start:index].strip()
                start = index + 1
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                blocks.append((head, text[start:index]))
                start = index + 1
    return blocks


def declarations(text):
    pairs = (item.split(":", 1) for item in text.split(";") if ":" in item)
    return {name.strip(): value.strip() for name, value in pairs}


def translation(text):
    numbers = re.search(r"translate\(([^)]*)\)", text).group(1)
    values = [float(number) for number in re.findall(r"-?[\d.]+", numbers)]
    return tuple(values)


class Film:
    def __init__(self, path):
        self.root = ET.parse(path).getroot()
        self.css = "".join(style.text for style in self.root.iter(SVG_NS + "style"))
        self.media = braces(self.css)
        inner = braces(self.media[0][1])
        self.frames = {}
        self.rules = {}
        for head, body in inner:
            if head.startswith("@keyframes"):
                self.frames[head.split()[1]] = self.parse_frames(body)
            else:
                self.rules[head] = declarations(body)
        self.by_id = {node.get("id"): node for node in self.root.iter() if node.get("id")}
        self.pieces = list(self.by_id["pieces"])

    @staticmethod
    def parse_frames(body):
        frames = []
        for head, text in braces(body):
            for stop in head.split(","):
                stop = stop.strip()
                percent = {"from": 0.0, "to": 100.0}.get(stop)
                percent = float(stop.rstrip("%")) if percent is None else percent
                frames.append((percent, declarations(text)))
        return sorted(frames, key=lambda frame: frame[0])

    def animations(self, node):
        found = []
        selectors = {"#" + node.get("id", ""), node.tag.replace(SVG_NS, "")}
        for selector, rule in self.rules.items():
            if selectors & {part.strip() for part in selector.split(",")} and "animation" in rule:
                for text in rule["animation"].split(","):
                    words = text.split()
                    name = next(word for word in words if word in self.frames)
                    duration = next(float(w[:-1]) for w in words if re.fullmatch(r"[\d.]+s", w))
                    found.append((name, duration, "step-end" in words, "infinite" in words))
        return found

    def value(self, node, prop, percent, base, read):
        for name, _, stepped, _ in self.animations(node):
            frames = [(at, read(rule[prop])) for at, rule in self.frames[name] if prop in rule]
            if not frames:
                continue
            before = [frame for frame in frames if frame[0] <= percent][-1]
            after = next((frame for frame in frames if frame[0] > percent), before)
            if stepped or before[1] == after[1]:
                return before[1]
            share = (percent - before[0]) / (after[0] - before[0])
            if isinstance(before[1], tuple):
                return tuple(a + (b - a) * share for a, b in zip(before[1], after[1]))
            return before[1] + (after[1] - before[1]) * share
        return base

    def opacity(self, node, percent=None):
        base = float(node.get("opacity", "1"))
        return base if percent is None else self.value(node, "opacity", percent, base, float)

    def point(self, node, percent=None):
        base = translation(node.get("transform"))
        return base if percent is None else self.value(node, "transform", percent, base, translation)

    def position(self, percent=None):
        seen = {}
        for node in self.pieces:
            if self.opacity(node, percent) == 0:
                continue
            square = square_at(self.point(node, percent))
            if square is None or square in seen:
                return None
            seen[square] = node.get("href").lstrip("#")
        return seen

    def marks(self, percent=None):
        nodes = [self.by_id["from"], self.by_id["to"]]
        if any(self.opacity(node, percent) == 0 for node in nodes):
            return None
        return tuple(square_at(self.point(node, percent)) for node in nodes)

    def duration(self):
        return next(iter(self.durations()))

    def durations(self):
        return {entry[1] for node in self.root.iter() for entry in self.animations(node)}

    def holds(self):
        times = sorted({at for frames in self.frames.values() for at, _ in frames} | {0.0, 100.0})
        held = []
        for start, end in zip(times, times[1:]):
            points = [start + (end - start) * share for share in HOLD_POINTS]
            if any(self.opacity(self.by_id["game"], point) != 1 for point in points):
                continue
            states = [self.position(point) for point in points]
            if states[0] is None or any(state != states[0] for state in states):
                continue
            seconds = (end - start) * self.duration() / 100
            if held and held[-1]["position"] == states[0]:
                held[-1]["seconds"] += seconds
                held[-1]["marks"] = self.marks(points[1])
            else:
                held.append({"position": states[0], "marks": self.marks(points[1]), "seconds": seconds})
        return held


def square_at(point):
    column, row = point[0] / 16, point[1] / 16
    if column != int(column) or row != int(row) or not (0 <= column < 8 and 0 <= row < 8):
        return None
    return "abcdefgh"[int(column)] + str(8 - int(row))


class GameTest(unittest.TestCase):
    def test_d1_game_is_legal_and_ends_in_the_given_mate(self):
        board, positions, _ = expected_game()
        self.assertEqual(len(positions), 34)
        self.assertTrue(board.is_checkmate())
        self.assertEqual(board.board_fen(), FINAL)

    def test_d1_script_plays_the_same_game(self):
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.remove, str(SCRIPT.parent))
        import build_board

        self.assertEqual(build_board.GAME.split(), GAME)


class SvgTest(unittest.TestCase):
    def each(self):
        for path in SVGS:
            with self.subTest(svg=path.name):
                yield path, Film(path)

    def test_d2_every_ply_matches_python_chess(self):
        _, positions, moves = expected_game()
        for _, film in self.each():
            held = film.holds()
            self.assertEqual(len(held), 34)
            for ply, expected in enumerate(positions):
                self.assertEqual(held[ply]["position"], expected, f"ply {ply}")
            self.assertIsNone(held[0]["marks"])
            self.assertEqual([hold["marks"] for hold in held[1:]], moves)

    def test_d2_castling_moves_king_and_rook_together(self):
        for _, film in self.each():
            stops = {}
            for node in film.pieces:
                for name, *_ in film.animations(node):
                    path = [(at, square_at(translation(rule["transform"])))
                            for at, rule in film.frames[name] if "transform" in rule]
                    for (left, a), (arrived, b) in zip(path, path[1:]):
                        if (a, b) in {("e1", "c1"), ("a1", "d1")}:
                            stops[node.get("href")] = (left, arrived)
            self.assertEqual(set(stops), {"#wk", "#wr"})
            self.assertEqual(stops["#wk"], stops["#wr"])

    def test_d3_small_plain_and_self_contained(self):
        for path, film in self.each():
            source = path.read_text(encoding="utf-8")
            self.assertLess(path.stat().st_size, 300 * 1024)
            tags = {node.tag.replace(SVG_NS, "").lower() for node in film.root.iter()}
            self.assertFalse(tags & {"script", "text", "tspan", "font", "image", "foreignobject", "a"})
            self.assertEqual(re.findall(r"https?://[^\"'\s)]+", source), ["http://www.w3.org/2000/svg"])
            self.assertNotRegex(source, r"(?i)font|@import|url\(|javascript:|\son\w+=|data:")
            links = [node.get(key) for node in film.root.iter() for key in node.keys() if key.endswith("href")]
            self.assertTrue(all(link.startswith("#") for link in links))

    def test_d3_at_most_six_colours(self):
        for path, film in self.each():
            source = path.read_text(encoding="utf-8")
            paints = {node.get(key).lower() for node in film.root.iter() for key in ("fill", "stroke") if node.get(key)}
            paints |= {value.lower() for value in re.findall(r"(?:fill|stroke):\s*([^;}]+)", film.css)}
            paints -= {"none"}
            self.assertTrue(all(re.fullmatch(r"#[0-9a-f]{6}", paint) for paint in paints), paints)
            self.assertLessEqual(len(paints), 6)
            self.assertNotRegex(source, r"(?i)rgba?\(|hsla?\(|gradient|filter")

    def test_d4_still_image_is_the_mate(self):
        _, positions, moves = expected_game()
        for _, film in self.each():
            self.assertEqual(film.position(), positions[-1])
            self.assertEqual(film.marks(), moves[-1])

    def test_d4_motion_only_without_reduced_motion(self):
        for path, film in self.each():
            self.assertEqual([head for head, _ in film.media], ["@media (prefers-reduced-motion: no-preference)"])
            tags = {node.tag.replace(SVG_NS, "").lower() for node in film.root.iter()}
            self.assertFalse(tags & {"animate", "animatetransform", "animatemotion", "set"})
            self.assertFalse([node for node in film.root.iter() if node.get("style")])

    def test_d4_loops_and_pauses_on_mate(self):
        for _, film in self.each():
            self.assertEqual(len(film.durations()), 1)
            played = [entry for node in film.root.iter() for entry in film.animations(node)]
            self.assertTrue(played and all(entry[3] for entry in played))
            seconds = [hold["seconds"] for hold in film.holds()]
            self.assertGreaterEqual(seconds[-1], 2)
            self.assertLessEqual(seconds[-1], 8)
            self.assertGreater(seconds[-1], 2 * max(seconds[1:-1]))
            self.assertGreaterEqual(min(seconds), 0.4)

    def test_d5_build_is_deterministic(self):
        before = [path.read_bytes() for path in SVGS]
        subprocess.run([sys.executable, str(SCRIPT)], cwd=ROOT, check=True, capture_output=True)
        self.assertEqual([path.read_bytes() for path in SVGS], before)


class ReadmeTest(unittest.TestCase):
    def setUp(self):
        self.readme = (ROOT / "README.md").read_text(encoding="utf-8")

    def test_d6_board_picture(self):
        picture = re.search(r"<picture>.*?</picture>", self.readme, re.S).group(0)
        self.assertRegex(picture, r'<source media="\(prefers-color-scheme: dark\)" srcset="assets/opera-game-dark\.svg">')
        self.assertRegex(picture, r'<source media="\(prefers-color-scheme: light\)" srcset="assets/opera-game-light\.svg">')
        self.assertRegex(picture, r'<img [^>]*src="assets/opera-game-light\.svg"')
        self.assertGreater(len(re.search(r'alt="([^"]*)"', picture).group(1)), 30)

    def test_d6_content_in_order(self):
        parts = [
            "<picture>",
            "Paul Morphy vs Duke Karl of Brunswick and Count Isouard, Paris, 1858",
            "# Vasco Branco",
            "I build open tools for marketing and AI.",
            "(https://github.com/vasco-branco06/geo-check)",
            "(https://github.com/vasco-branco06/mmm-trap)",
            "(https://github.com/vasco-branco06/ITE)",
            "(https://github.com/vasco-branco06/ai-text-detector)",
            "(https://www.linkedin.com/in/vasco-branco)",
            "(https://vascobranco.com)",
        ]
        places = [self.readme.find(part) for part in parts]
        self.assertNotIn(-1, places)
        self.assertEqual(places, sorted(places))
        self.assertEqual(len(re.findall(r"https?://", self.readme)), 6)

    def test_d6_one_line_per_project(self):
        lines = [line for line in self.readme.splitlines() if "github.com/vasco-branco06/" in line]
        self.assertEqual(len(lines), 4)
        self.assertRegex(next(line for line in lines if "/ITE)" in line), r"(?i)in development")

    def test_d6_nothing_out_of_scope(self):
        self.assertNotRegex(
            self.readme,
            r"(?i)<script|shields\.io|badge|certif|stats|typing|counter|ipam|student|graduat|looking for|engineer|toolbox",
        )
        self.assertNotRegex(self.readme, "[\u2013\u2014\u2600-\u27bf\U0001f000-\U0001faff]")
        self.assertNotRegex(self.readme, r"(?i)\bnot\b[^.]*\bbut\b")


class FilesTest(unittest.TestCase):
    def test_d7_and_d8_previews_are_images(self):
        for name in ("light", "dark", "mobile-360", "palette-a", "palette-b"):
            with self.subTest(preview=name):
                data = (ASSETS / "previews" / f"{name}.png").read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                self.assertGreaterEqual(int.from_bytes(data[16:20], "big"), 360)

    def test_d9_only_the_new_assets_remain(self):
        found = {path.relative_to(ASSETS).as_posix() for path in ASSETS.rglob("*") if path.is_file()}
        previews = {f"previews/{name}.png" for name in ("light", "dark", "mobile-360", "palette-a", "palette-b")}
        self.assertEqual(found, previews | {"opera-game-light.svg", "opera-game-dark.svg"})


if __name__ == "__main__":
    unittest.main()
