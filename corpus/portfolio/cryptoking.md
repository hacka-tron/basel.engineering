---
title: CryptoKing
one_liner: My first website, coded by hand before AI. A game for trading crypto with fake money.
kind: personal
year: 2018
order: 3
stack: [Angular, Node.js, Express, MongoDB, TypeScript, AWS Lambda]
links:
  live: https://cryptoking.fyi
  code: https://github.com/hacka-tron/CryptoKing
cover: cryptoking/cover.png
visuals:
  - src: cryptoking/wallet.png
    alt: CryptoKing wallet page listing dollars, Bitcoin, Ethereum and Solana with a Sell button beside each coin
    caption: A wallet with a few coins in it.
    aspect: "16/10"
  - src: cryptoking/currencies.png
    alt: CryptoKing home page listing coins by rank, with two favorites pinned at the top
    caption: The top 100 coins, with favorites on top.
    aspect: "16/10"
  - src: cryptoking/leaderboard.png
    alt: CryptoKing Top Portfolios page ranking players by what their wallet is worth
    caption: The leaderboard, which was the whole point.
    aspect: "16/10"
draft: false
---

## CryptoKing is the first website I ever built

I started CryptoKing in August 2018 to teach myself web development. I built it completely by
hand, years before AI could write code for you. There was no ChatGPT and no Claude. If
something broke, I had to work out why myself.

It isn't polished. I keep it here to show where I started.

## What CryptoKing does

It's a crypto trading game. Everyone gets $1,000 of fake money, buys and sells the top 100
coins at real prices, and tries to climb the leaderboard. You can keep more than one wallet
and pin your favorite coins to the top.

## How CryptoKing is built

It uses the MEAN stack, which is MongoDB, Express, Angular and Node. The backend checks every
trade against live prices from CoinMarketCap. In 2024 I came back to it, moved it to a newer
Angular and put the backend on AWS Lambda.

## What I learned from CryptoKing

Looking back at your own first code is humbling. I cleaned it up in 2026, this time with AI
helping, and found that the server never checked who owned a wallet, so one player could have
spent another player's money. Logging in with an unknown email could crash the whole server.

I fixed those and left the design alone.
