"""ps4fpkg - offline-searchable catalog + cookie-authenticated link generator
for the archive.org PS4 FPKG collections.

Typical usage::

    ps4fpkg build-index          # scrape metadata -> local games.db (one time)
    ps4fpkg search limbo         # offline search
    ps4fpkg link --query limbo   # ready-to-run download command
    ps4fpkg gui                  # desktop window
"""

__version__ = "1.0.0"
