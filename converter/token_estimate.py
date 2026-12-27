"""Rough tokens a file and its .md use in each AI.

Rules and sources: docs/tokens-doc4ai.md. Where this file differs from it:
- Gemini bills the text of a PDF depending on the model, per
  ai.google.dev/gemini-api/docs/document-processing (December 2026).
- GPT and Gemini bytes per token were measured on Portuguese and English texts
  with o200k and Google's public tokenizer; Claude's comes from its glossary
  (3.5 characters per token, and 30% more tokens on Claude 4.7 and later).
"""
import math
import os
from itertools import islice

from PIL import Image

# ponytail: bytes per token is a rule of thumb, only each vendor's token counter
# beats it. Bytes, not characters, so Chinese and Hindi aren't underestimated.
_CLAUDE, _GPT, _GEMINI = 2.7, 4.1, 3.8

# What each AI reads of every PDF page: an image, and its text if "text" is true.
# "up_to": OpenAI doesn't publish the image's cost, so this is its ceiling (2,500
# patches x 1.2), and ChatGPT itself may send no image at all.
PDF_MODELS = [
    {'ai': 'Claude', 'ratio': _CLAUDE, 'image': 1568, 'text': True, 'up_to': False},
    {'ai': 'GPT-6', 'ratio': _GPT, 'image': 3000, 'text': True, 'up_to': True},
    {'ai': 'Gemini Carbon, Neon, Hydrogen', 'ratio': _GEMINI, 'image': 560, 'text': True, 'up_to': False},
    {'ai': 'Gemini Helium, Gemini 3', 'ratio': _GEMINI, 'image': 560, 'text': False, 'up_to': False},
]
PDF_MAX_PAGES = 100  # past this, Claude's chat app reads only the text


def _photo_tokens(width, height):
    scale = min(1, 2576 / max(width, height))
    claude = math.ceil(width * scale / 28) * math.ceil(height * scale / 28)
    patches = min(2500, math.ceil(width / 32) * math.ceil(height / 32))
    return min(4784, claude), math.ceil(patches * 1.2)


def _originals(path, ext, text_size):
    """(AI, bytes per token, tokens of the original, up to?) for each AI."""
    if ext == '.pdf':
        from pdfminer.pdfpage import PDFPage  # comes with markitdown[pdf]
        with open(path, 'rb') as f:
            pages = sum(1 for _page in islice(PDFPage.get_pages(f), PDF_MAX_PAGES + 1))
        if pages > PDF_MAX_PAGES:
            return []
        return [
            (m['ai'], m['ratio'], pages * m['image'] + m['text'] * text_size / m['ratio'], m['up_to'])
            for m in PDF_MODELS
        ]
    if ext in ('.jpg', '.jpeg', '.png'):  # the ones all of them accept
        with Image.open(path) as img:
            claude, gpt = _photo_tokens(*img.size)
        return [('Claude', _CLAUDE, claude, False), ('GPT-6', _GPT, gpt, True), ('Gemini', _GEMINI, 1120, False)]
    if ext in ('.html', '.htm', '.csv'):
        size = os.path.getsize(path)
        ais = [('Claude', _CLAUDE), ('GPT-6', _GPT), ('Gemini', _GEMINI)]
        # OpenAI sends a summary of spreadsheets, not their text.
        return [(ai, ratio, size / ratio, False) for ai, ratio in ais if (ai, ext) != ('GPT-6', '.csv')]
    return []


def estimate(path, ext, content, scanned=False):
    """One row per AI, or None when it can't tell or no AI has a clear difference.
    Rows where the .md uses more tokens stay in: hiding them would mislead."""
    size = len(content.encode())
    try:
        originals = _originals(path, ext, 0 if scanned else size)
    except Exception:
        return None  # only an extra: never fail a conversion that worked
    rows = [
        {'ai': ai, 'original': math.ceil(tokens), 'md': math.ceil(size / ratio), 'up_to': up_to}
        for ai, ratio, tokens, up_to in originals
    ]
    # Under 10% is within the error of the estimate.
    return rows if any(abs(row['original'] - row['md']) > 0.1 * row['original'] for row in rows) else None
