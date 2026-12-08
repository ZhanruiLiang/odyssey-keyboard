"""label.py IN.png ANCHORS.json OUT.png: add labels to the exploded picture.

`render.py exploded` makes the picture, and ANCHORS.json, which says where each part is in it. A
label goes into the margin on its part's side, with a line to the part.
"""

import json
import sys

from PIL import Image, ImageDraw, ImageFont

WHITE, BLACK = (255, 255, 255, 255), (20, 20, 20, 255)
LINE, SHADOW = (255, 255, 255, 200), (0, 0, 0, 150)
ONTO_PART = 14.0  # px: a line ends this far inside its part
# as shares of the picture's width
FONT_SIZE, LABEL_SPACING, MARGIN = 0.019, 0.034, 0.035
TEXT_GAP, LEVEL_RUN = 0.012, 0.03  # between the text and its line; the level part of the line


class Label:
    def __init__(self, anchor, side, scale):
        edge = anchor['left' if side == 'L' else 'right']
        centre = anchor['centre']
        dx, dy = centre[0] - edge[0], centre[1] - edge[1]
        share = ONTO_PART / max(1.0, (dx**2 + dy**2) ** 0.5)
        self.x, self.y = (edge[0] + dx * share) * scale, (edge[1] + dy * share) * scale
        self.text = anchor['label']
        self.text_y = self.y


def make_labels(anchors, width):
    """The labels on each side."""
    first = next(iter(anchors.values()))
    scale = width / first['size'][0]  # the positions are in pixels of the picture that render.py made
    middle = sorted(a['centre'][0] for a in anchors.values())[len(anchors) // 2]
    labels = {'L': [], 'R': []}
    for anchor in anchors.values():
        side = anchor.get('side') or ('L' if anchor['centre'][0] < middle else 'R')
        labels[side].append(Label(anchor, side, scale))
    return labels


def spread(labels, spacing):
    """Sort labels by height and push them apart."""
    labels.sort(key=lambda label: (label.y, label.x))
    for above, label in zip(labels, labels[1:]):
        label.text_y = max(label.text_y, above.text_y + spacing)
    for label, below in reversed(list(zip(labels, labels[1:]))):
        label.text_y = min(label.text_y, below.text_y - spacing)


def draw_label(draw, label, side, width, font):
    text_width = draw.textlength(label.text, font=font)
    if side == 'L':
        text_x = width * MARGIN
        line_x = text_x + text_width + width * TEXT_GAP
        bend_x = line_x + width * LEVEL_RUN
    else:
        text_x = width - width * MARGIN - text_width
        line_x = text_x - width * TEXT_GAP
        bend_x = line_x - width * LEVEL_RUN
    x, y, text_y = label.x, label.y, label.text_y
    path = [(line_x, text_y), (bend_x, text_y), (x, y)]
    draw.line(path, fill=LINE, width=max(2, width // 900))
    r = width / 400
    dot = [x - r, y - r, x + r, y + r]
    draw.ellipse(dot, fill=WHITE, outline=BLACK, width=max(1, width // 1600))
    draw.text((text_x + 2, text_y + 2), label.text, font=font, fill=SHADOW, anchor='lm')
    draw.text((text_x, text_y), label.text, font=font, fill=WHITE, anchor='lm')


def main():
    source, anchor_file, target = sys.argv[1:4]
    image = Image.open(source).convert('RGBA')
    width = image.width
    with open(anchor_file) as f:
        anchors = json.load(f)
    font = ImageFont.load_default(size=int(width * FONT_SIZE))
    overlay = Image.new('RGBA', image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for side, labels in make_labels(anchors, width).items():
        spread(labels, width * LABEL_SPACING)
        for label in labels:
            draw_label(draw, label, side, width, font)
    Image.alpha_composite(image, overlay).convert('RGB').save(target, optimize=True)
    print('wrote', target)


if __name__ == '__main__':
    main()
