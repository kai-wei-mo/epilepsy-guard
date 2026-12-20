# https://developer.mozilla.org/en-US/docs/Web/Accessibility/Seizure_disorders

limit = 35
cumulative = 90

# flashing check (see flash.py). Defaults follow WCAG 2.3.1: no more than
# 3 flashes in any one second. A flash is a brightness rise and then fall (or
# the reverse), so 3 flashes = 6 changes, and 7 changes is over the limit.
brightness_change = 0.1   # a swing of at least 10% relative luminance counts (WCAG general flash)
changes_per_second = 6    # more than this is too fast (6 changes = 3 flashes, the WCAG limit)
flashing_cells = 16       # sections of the 8x8 grid that must flash (16 = a quarter of the screen)

# Servers can change the two settings above with .guardset, but only within these limits.
bounds = {
    'changes_per_second': (3, 10),
    'flashing_cells': (8, 16),
}