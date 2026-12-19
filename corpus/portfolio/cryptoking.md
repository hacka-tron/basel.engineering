---
title: CryptoKing
one_liner: My first website, a game for trading crypto with fake money.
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

## Why I built CryptoKing

CryptoKing is the first website I ever made. I started it in August 2018 to teach myself web
development, and I learned by piecing together Angular, Node and MongoDB tutorials until
they turned into something of my own.

I keep it here to show where I started. My newer projects show where I am now.

## What CryptoKing does

It's a crypto trading game. Everyone gets $1,000 of fake money, buys and sells the top 100
coins at real prices, and tries to climb the leaderboard. You can keep more than one wallet
and pin your favorite coins to the top.

## How CryptoKing is built

It uses the MEAN stack, which is MongoDB, Express, Angular and Node. The backend checks every
trade against live prices from CoinMarketCap. In 2024 I came back to it, moved it to a newer
Angular and put the backend on AWS Lambda.

## What I learned from CryptoKing

Looking back at your own first code is humbling. When I cleaned it up in 2026, I found that
the server never checked who owned a wallet, so one player could have spent another player's
money. Logging in with an unknown email could crash the whole server.

I fixed those and left the design alone. These days I check who is allowed to do what before
I build anything else.
