# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scan cleaning (gpdf-cli scan-clean): dark edges, punch holes, grey paper and skew of a
scanned book, into a new file that keeps every page, bookmark and word of the text layer.

pixels   image decoding, connected components, skew, paper level, codecs
onebit   1-bit pages: dark edges, streaks, dust, edge lines
colour   8-bit single-image pages: edge band, gutter shadow, punch holes
layered  background + masked foreground pages: paper to white
clean    the pages of a document, the deskew turn, the checks and the report
"""
