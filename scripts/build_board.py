from dataclasses import dataclass, field
from pathlib import Path

import chess

ASSETS = Path(__file__).resolve().parent.parent / "assets"

GAME = """
e4 e5 Nf3 d6 d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 Bg5 b5 Nxb5 cxb5
Bxb5+ Nbd7 O-O-O Rd8 Rxd7 Rxd7 Rd1 Qe6 Bxd7+ Nxd7 Qb8+ Nxb8 Rd8#
"""

OPENING_PAUSE = 1.5
SLIDE = 0.7
REST = 0.7
MATE_PAUSE = 5.0
FADE = 0.5

CELL = 16
BOARD = 8 * CELL

SHIPPED = "b"
PALETTES = {
    "a": {
        "light": {
            "light_square": "#e8e4db", "dark_square": "#b9b1a2", "white": "#ffffff",
            "black": "#3b3936", "outline": "#1c1b19", "accent": "#d9a441",
        },
        "dark": {
            "light_square": "#aaa396", "dark_square": "#7d766a", "white": "#f5f2ea",
            "black": "#2b2926", "outline": "#0f0e0d", "accent": "#d9a441",
        },
    },
    "b": {
        "light": {
            "light_square": "#e6e9ed", "dark_square": "#a9b4c0", "white": "#ffffff",
            "black": "#37404b", "outline": "#14181d", "accent": "#e8795a",
        },
        "dark": {
            "light_square": "#97a2af", "dark_square": "#66727f", "white": "#f2f5f8",
            "black": "#232a32", "outline": "#0b0e12", "accent": "#f08a5d",
        },
    },
}

LEFT_HALVES = {
    "p": """
........
........
........
......oo
.....off
....offf
....offf
.....off
....oooo
......of
.....off
....offf
...offff
..oddddd
..oooooo
........
""",
    "r": """
........
........
..ooo.oo
..ofo.of
..ofooof
..offfff
..oddddd
...offff
...offff
...offff
...offff
...oddddd
..offfff
..offfff
..oooooo
........
""",
    "b": """
........
.......o
......of
......of
.....off
....offd
....ofdd
....offd
....offf
.....off
....oddd
......of
....offf
..offfff
..oooooo
........
""",
    "q": """
........
..o....o
.oco..oc
.ooo..oo
.offo.of
.offooff
.offffff
..offfff
..offfff
...offff
..oddddd
..offfff
..offfff
.offffff
.ooooooo
........
""",
    "k": """
........
......oo
....oooc
....occc
....oooc
......oc
..oooooo
.offffof
.offffff
..offfff
..offfff
..oddddd
..offfff
.offffff
.ooooooo
........
""",
}

KNIGHT = """
................
.......o.o......
......ofoo......
.....offffoo....
....offffffo....
...offdffffoo...
..offfffffffo...
.offffffffffo...
.ofdfoofffffoo..
.offo.offffffo..
..oo.offffffo...
....offfffffo...
...offffffffo...
..oddddddddddo..
..oooooooooooo..
................
"""

SPRITES = {
    kind: [row[:8] + row[:8][::-1] for row in half.split()] for kind, half in LEFT_HALVES.items()
}
SPRITES["n"] = KNIGHT.split()


@dataclass
class Track:
    kind: str
    stops: list = field(default_factory=list)
    captured: int | None = None


def play():
    board = chess.Board()
    tracks = {
        square: Track(("w" if piece.color else "b") + piece.symbol().lower(), [(0, square)])
        for square, piece in sorted(board.piece_map().items())
    }
    order = list(tracks.values())
    moves = []
    for ply, san in enumerate(GAME.split(), start=1):
        move = board.parse_san(san)
        shifts = [(move.from_square, move.to_square)]
        if board.is_castling(move):
            rank = chess.square_rank(move.to_square)
            long = chess.square_file(move.to_square) == 2
            shifts.append((chess.square(0 if long else 7, rank), chess.square(3 if long else 5, rank)))
        if board.is_capture(move):
            tracks.pop(move.to_square).captured = ply
        for start, end in shifts:
            track = tracks.pop(start)
            track.stops.append((ply, end))
            tracks[end] = track
        moves.append((move.from_square, move.to_square))
        board.push(move)
    return order, moves


def stacked(tracks):
    captor = {}
    for track in tracks:
        if track.captured:
            captor[id(track)] = next(t for t in tracks if any(ply == track.captured for ply, _ in t.stops[1:]))
    waiting = sorted(tracks, key=lambda track: "prbqkn".index(track.kind[1]))
    drawn = []
    while waiting:
        blocked = {id(captor[id(track)]) for track in waiting if id(track) in captor}
        track = next(track for track in waiting if id(track) not in blocked)
        waiting.remove(track)
        drawn.append(track)
    return drawn


def leave(ply):
    return OPENING_PAUSE + (ply - 1) * (SLIDE + REST)


def arrive(ply):
    return leave(ply) + SLIDE


def percent(seconds, total):
    return f"{seconds / total * 100:.4f}".rstrip("0").rstrip(".") + "%"


def place(square, unit=""):
    x = chess.square_file(square) * CELL
    y = (7 - chess.square_rank(square)) * CELL
    return f"translate({x}{unit},{y}{unit})"


def keyframes(name, frames, total):
    body = "".join(f"{percent(at, total)}{{{rule}}}" for at, rule in frames)
    return f"@keyframes {name}{{{body}}}"


def slide_frames(track, total):
    frames = [(0, f"transform:{place(track.stops[0][1], 'px')}")]
    for (_, start), (ply, end) in zip(track.stops, track.stops[1:]):
        frames.append((leave(ply), f"transform:{place(start, 'px')}"))
        frames.append((arrive(ply), f"transform:{place(end, 'px')}"))
    frames.append((total, frames[-1][1]))
    return frames


def mark_frames(squares, total):
    frames = [(0, f"opacity:0;transform:{place(squares[0], 'px')}")]
    frames += [(leave(ply), f"opacity:1;transform:{place(square, 'px')}") for ply, square in enumerate(squares, 1)]
    frames.append((total, frames[-1][1]))
    return frames


def animation(tracks, moves):
    mate = arrive(len(moves)) + MATE_PAUSE
    total = mate + FADE
    length = f"{total:.4f}".rstrip("0").rstrip(".") + "s"
    lines = [
        keyframes("end", [(0, "opacity:1"), (mate, "opacity:1"), (total, "opacity:0")], total),
        f"#game{{animation:end {length} linear infinite}}",
    ]
    for name, squares in (("from", [move[0] for move in moves]), ("to", [move[1] for move in moves])):
        lines.append(keyframes(f"mark-{name}", mark_frames(squares, total), total))
        lines.append(f"#{name}{{animation:mark-{name} {length} step-end infinite}}")
    for index, track in enumerate(tracks):
        playing = []
        if len(track.stops) > 1:
            lines.append(keyframes(f"m{index}", slide_frames(track, total), total))
            playing.append(f"m{index} {length} ease-in-out infinite")
        if track.captured:
            gone = [(0, "opacity:1"), (arrive(track.captured), "opacity:0"), (total, "opacity:0")]
            lines.append(keyframes(f"c{index}", gone, total))
            playing.append(f"c{index} {length} step-end infinite")
        if playing:
            lines.append(f"#p{index}{{animation:{','.join(playing)}}}")
    return "@media (prefers-reduced-motion: no-preference){\n" + "\n".join(lines) + "\n}"


def runs(rows, symbols):
    path = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            width = 0
            while x + width < len(row) and row[x + width] in symbols:
                width += 1
            if width:
                path.append(f"M{x} {y}h{width}v1h-{width}z")
            x += width or 1
    return "".join(path)


def sprite(kind, colours):
    rows = SPRITES[kind[1]]
    if kind[0] == "w":
        layers = [("white", "fc"), ("outline", "od")]
    else:
        layers = [("black", "f"), ("outline", "o"), ("white", "dc")]
    paths = "".join(f'<path fill="{colours[name]}" d="{runs(rows, symbols)}"/>' for name, symbols in layers)
    return f'<g id="{kind}">{paths}</g>'


def render(colours):
    tracks, moves = play()
    tracks = stacked(tracks)
    dark = "".join(
        f"M{file * CELL} {row * CELL}h{CELL}v{CELL}h-{CELL}z"
        for row in range(8) for file in range(8) if (row + file) % 2
    )
    frame = f"M0 0h{CELL}v{CELL}h-{CELL}zM1 1v{CELL - 2}h{CELL - 2}v-{CELL - 2}z"
    solid = f"M0 0h{CELL}v{CELL}h-{CELL}z"
    kinds = sorted({track.kind for track in tracks})
    pieces = [
        f'<use id="p{index}" href="#{track.kind}" transform="{place(track.stops[-1][1])}"'
        + (' opacity="0"/>' if track.captured else "/>")
        for index, track in enumerate(tracks)
    ]
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {BOARD} {BOARD}" shape-rendering="crispEdges">',
        f"<style>\n{animation(tracks, moves)}\n</style>",
        "<defs>",
        *[sprite(kind, colours) for kind in kinds],
        "</defs>",
        f'<path fill="{colours["light_square"]}" d="M0 0h{BOARD}v{BOARD}h-{BOARD}z"/>',
        f'<path fill="{colours["dark_square"]}" d="{dark}"/>',
        '<g id="game">',
        '<g id="marks">',
        f'<path id="from" fill="{colours["accent"]}" d="{frame}" transform="{place(moves[-1][0])}"/>',
        f'<path id="to" fill="{colours["accent"]}" d="{solid}" transform="{place(moves[-1][1])}"/>',
        "</g>",
        '<g id="pieces">',
        *pieces,
        "</g>",
        "</g>",
        "</svg>",
        "",
    ])


def main():
    for theme, colours in PALETTES[SHIPPED].items():
        path = ASSETS / f"opera-game-{theme}.svg"
        path.write_text(render(colours), encoding="utf-8", newline="\n")
        print(f"{path.name}: {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
