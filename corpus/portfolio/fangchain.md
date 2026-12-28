---
title: Fangchain
one_liner: A street fighting card game built on timed combos.
kind: personal
year: 2026
order: 3
stack: [TypeScript, Three.js, WebGL, Vite, Vitest]
links:
  live: https://fangchain.app
cover: fangchain/cover.jpg
visuals:
  - src: fangchain/combo.jpg
    alt: A Fangchain fight at night with a three card combo running, one opponent knocked into the air and a hand of cards below
    caption: Three cards in, and the clock is running for the next one.
    aspect: "16/10"
  - src: fangchain/hit.jpg
    alt: Jex landing a punch on the Butcher in front of a cheering crowd on Ember Row
    caption: Every card is a move you see land.
    aspect: "16/10"
  - src: fangchain/map.jpg
    alt: The Fangchain map with branching paths of fights, unknown events, rest stops and loot leading to the boss Bog
    caption: Pick a path to the boss.
    aspect: "16/10"
  - src: fangchain/reward.jpg
    alt: Reward screen after a won fight with coins and a choice of three new cards
    caption: Learn a new move after each fight.
    aspect: "16/10"
  - src: fangchain/story.jpg
    alt: An event where Jex meets the Old Champ and picks one of three answers
    caption: Not everyone you meet wants to fight.
    aspect: "16/10"
draft: false
---

## Why I built Fangchain

Fangchain puts two kinds of games together. It has the runs and choices of a deckbuilder and
the long combos of a fighting game.

When I played the first version, the cards all felt the same and the combos weren't exciting.
So I made the combo timed, and that became the heart of the game.

Fangchain is out now at [fangchain.app](https://fangchain.app). You can play it in your
browser, from the title screen to the last boss. It is made for a computer screen. You can
also play it on itch.io at [bagellabs.itch.io/fangchain](https://bagellabs.itch.io/fangchain).

## What Fangchain is like to play

You are Jex, a street boxer crossing the Gloam, a night world where every place has its own
fighters. You can think for as long as you like. Once you play a card, a short window opens,
and the next card has to land inside it to keep the combo going. Every card makes the next
one hit harder, but the window keeps shrinking.

Some cards cash in the whole combo and end it, so a big part of each turn is deciding when to
stop. If you would rather not play against a clock, you can slow the timer down or turn it off.

There are three acts, 38 opponents, 97 cards to find and 13 named combos to work out.

## How Fangchain is built

It runs in the browser and is written in TypeScript with Three.js. The fighters look drawn,
but they are 3D figures with two-tone shading, ink outlines and hand-posed frames, which is a
method Arc System Works described for Guilty Gear Xrd.

The rules live in their own code and know nothing about the screen. That lets a bot play the
same game as a person, only much faster.

## What was hard about Fangchain

Balance was the hard part. A card can look fair and still be far too strong once it
meets the right partner. So I had bots of different skill play thousands of runs, from one that plays
at random to one that plans its combos.

In one round of 3,200 runs per level, the best bot won about two in three on the easiest level
and about 16 percent on the hardest. In a separate set of 800 runs on the easiest level, the
bot that played at random never won.

Bots can't tell you if a game is fun, though, so I play it myself too. The timed combo came
from playing it, not from the numbers.
