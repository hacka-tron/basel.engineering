# Playful redesign: a tiger that turns into a bunny (2026-12-18 17:14 PT)

**Status:** merged (#227, 564323d) and live on basel.engineering. The page was checked live in both color schemes. The post-release stream check passed. No stress test was pressed on the live site.

## TL;DR

- Green "Jungle" colors in light mode and purple "Night" colors in dark mode, following the device.
- A tiger leans on the ask box. It and the worker pods turn into bunnies during a stress test, and every press still shakes the screen.
- A line under the diagram says whether a run is simulated or real. It replaces the tiger and rabbit icon in the footer.
- On phones the view switch is in the header, and the pending answer names its stage in place of the row of dots.

## Key decisions (owner, 2026-12-18)

- Colors "Both, automatic", no toggle. Simulated runs "Say it in words". The screen shake stays.
- Rules and tokens are in `project/MOBILE_DESIGN.md` "Look".

## What review caught (Sonnet, APPROVED after one fix)

- A second press during a real run replaced it with a simulated one, so the page said nothing was scaling while workers were. Reproduced in the browser and fixed.
- CI caught a golden eval snippet quoting the old icon text, and a deep-dive section that had grown past one chunk.

## Open items

- If the cluster stream ends for good in the middle of a real run, the bunny stays until the three minute cap.
- Not tried on a physical phone (on-screen keyboard, iOS safe areas).
