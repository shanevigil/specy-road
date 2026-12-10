"""The five line-break characters a round-trip or rewrite must keep exactly.

CRLF, a lone CR, U+0085, U+2028 and U+2029: :meth:`Path.read_text` translates the first two
and :meth:`str.splitlines` breaks on all five (sr/docs/research/text-round-trip-audit.md).
"""

#: One line of text holding each of the five, with no trailing newline.
BREAKS = "crlf\r\ncr\rnel\x85ls ps end"
