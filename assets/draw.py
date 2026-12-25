import html
import subprocess
import sys
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

HERE = Path(__file__).resolve().parent
INK, PINK, CREAM, BLUE, PALE, WOOD, MINT, RED = "#2b2140", "#ffb3a7", "#fff8ea", "#4b7bec", "#dbe7ff", "#e9a23b", "#9be3c4", "#ff5a4f"
FONTS = {w: instantiateVariableFont(TTFont(sys.argv[1]), {"wght": w}) for w in (600, 800)}


def text(x, y, size, words, fill=INK, weight=800, anchor="start"):
    font = FONTS[weight]
    glyphs, names, scale = font.getGlyphSet(), font.getBestCmap(), size / font["head"].unitsPerEm
    x -= {"start": 0, "middle": 0.5, "end": 1}[anchor] * sum(glyphs[names[ord(c)]].width for c in words) * scale
    pen = SVGPathPen(glyphs, ntos=lambda v: "%g" % round(v, 1))
    for c in words:
        glyph = glyphs[names[ord(c)]]
        glyph.draw(TransformPen(pen, (scale, 0, 0, -scale, x, y)))
        x += glyph.width * scale
    return '<path fill="%s" d="%s"/>' % (fill, pen.getCommands())


def banner():
    line = 'stroke="%s" stroke-width="8" stroke-linejoin="round" stroke-linecap="round"' % INK
    chair = ('<g %s><path d="M196 420L150 640M424 420L470 640" stroke-width="30"/><path d="M196 420L150 640M424 420L470 640" stroke="%s" stroke-width="15"/>'
             '<path d="M168 560H452" stroke-width="24"/><path d="M168 560H452" stroke="%s" stroke-width="10"/>'
             '<rect x="186" y="150" width="248" height="300" rx="52" fill="%s"/></g>' % (line, WOOD, WOOD, WOOD))
    robot = ('<g %s><path d="M310 122V84" fill="none"/><circle cx="310" cy="72" r="15" fill="%s"/>'
             '<rect x="238" y="296" width="144" height="130" rx="30" fill="%s"/>'
             '<rect x="204" y="122" width="212" height="172" rx="56" fill="%s"/><rect x="228" y="152" width="164" height="112" rx="36" fill="%s"/>'
             '<path d="M264 196q12 -18 24 0M318 196q12 -18 24 0" fill="none" stroke="%s"/><ellipse cx="318" cy="234" rx="21" ry="17" fill="%s" stroke="%s"/>'
             '<path d="M252 300q58 74 116 0l10 30q-68 84 -136 0Z" fill="%s"/></g>'
             % (line, RED, BLUE, BLUE, INK, MINT, RED, MINT, CREAM))
    tray = ('<g %s><rect x="146" y="388" width="328" height="44" rx="22" fill="%s"/>'
            '<path d="M236 336Q190 340 186 384M384 336Q430 340 434 384" fill="none" stroke-width="30"/><path d="M236 336Q190 340 186 384M384 336Q430 340 434 384" fill="none" stroke="%s" stroke-width="15"/></g>' % (line, CREAM, BLUE))
    spoon = ('<g transform="rotate(-9 560 250)"><g %s><path d="M650 262H1290" stroke-width="34"/><path d="M650 262H1290" stroke="%s" stroke-width="18"/>'
             '<ellipse cx="556" cy="264" rx="118" ry="38" fill="%s"/>'
             '<rect x="456" y="172" width="200" height="86" rx="18" fill="%s"/><rect x="468" y="164" width="176" height="74" rx="14" fill="#fff"/></g>%s</g>'
             % (line, PALE, PALE, "#cfc6e6", text(556, 212, 36, "continue", anchor="middle")))
    swoosh = '<g fill="none" stroke="%s" stroke-width="7" stroke-linecap="round" stroke-dasharray="2 20"><path d="M1190 60Q900 -10 700 96"/></g>' % INK
    words = text(560, 446, 128, "babysat") + text(566, 512, 38, "How often do you tell your coding", weight=600) + text(566, 558, 38, "agent to continue, and why?", weight=600)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 640" role="img" aria-label="A baby robot in a high chair is fed a key that says continue">'
            '<rect width="1280" height="640" fill="%s"/><path d="M0 590H1280V640H0Z" fill="%s"/>%s%s%s%s%s%s</svg>'
            % (PINK, MINT, chair, robot, tray, swoosh, spoon, words))


def terminal(output):
    rows, y = [], 62
    for row in output.strip("\n").splitlines():
        style = 'fill="#ffd166" font-weight="700"' if " in " in row and "of your messages" in row else 'font-weight="700"' if row.startswith("  What") else 'fill="#9d93b8"' if "Read on" in row else ""
        rows.append('<text x="24" y="%d" xml:space="preserve" %s>%s</text>' % (y, style, html.escape(row).replace("█", '<tspan fill="#ff8a7a">█</tspan>')))
        y += 25
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 %d" role="img" aria-label="Example report of babysat"><rect width="960" height="%d" rx="16" fill="%s"/>'
            '<g fill="#ff5f57"><circle cx="28" cy="26" r="7"/><circle cx="52" cy="26" r="7" fill="#febc2e"/><circle cx="76" cy="26" r="7" fill="#28c840"/></g>'
            '<g font-family="Menlo,Consolas,\'DejaVu Sans Mono\',monospace" font-size="16.5" fill="#f4efff">%s</g></svg>' % (y, y, INK, "".join(rows)))


(HERE / "banner.svg").write_text(banner(), encoding="utf-8")
demo = subprocess.run([sys.executable, str(HERE.parent / "babysat.py"), "--demo"], capture_output=True, text=True, encoding="utf-8", check=True).stdout
(HERE / "report.svg").write_text(terminal(demo), encoding="utf-8")
