---
title: Role Runway
one_liner: Finds software jobs that fit you and fills out the forms.
kind: personal
year: 2026
order: 1
stack: [Python, FastAPI, Next.js, PostgreSQL, Google Cloud, Cloudflare, TypeScript, React, Chrome extension, MCP]
links:
  live: https://rolerunway.com
cover: role-runway/logo.png
visuals:
  - src: role-runway/overview.png
    alt: Role Runway overview with the headline Software jobs that fit your resume, with the application already filled out, beside the Apply list and the Chrome extension's panel
    aspect: "16/10"
  - src: role-runway/matches.png
    alt: Apply page listing open software roles, each with a match score, pay range and an Open and fill button
    caption: New roles scored against your resume.
    aspect: "16/10"
  - src: role-runway/form-v2.png
    alt: A job application filled in with name, contact details, resume and work authorization, with the Role Runway panel showing two questions left to answer
    caption: The extension fills out the form and lists what is left for you.
    aspect: "16/10"
  - src: role-runway/needs-you.png
    alt: Needs you page on desktop with an assessment to take, interview times to send, two upcoming interviews and the apply queue
    caption: Needs you shows what to do next.
    aspect: "16/10"
  - src: role-runway/company.png
    alt: Interview page for one company with its stage, the next interview, the contact and a history of what happened
    caption: Each company you interview with gets its own page.
    aspect: "16/10"
  - src: role-runway/phone-needs-you.png
    alt: Needs you page on a phone with a summary of the day and an assessment to take
    caption: The same list on your phone.
    aspect: "9/19.5"
draft: false
---

## Why I built Role Runway

Applying for software jobs mostly means typing the same work history into one form after
another. I got tired of it during my own search and wrote a tool that did the typing for me.
It worked well enough that I turned it into a product other people can use.

Role Runway is live at rolerunway.com. It is free to start, with a paid plan for people who
apply a lot.

## What Role Runway does

Every morning it compares new job postings with your resume and puts the best fits at the
top, along with what you already have and what is missing. When you open one, a Chrome
extension fills out the application on the company's own page. It attaches the resume you
picked and shows the questions that still need you. You look it over and send it.

After that it keeps track of where each application stands, gathers your interviews in one
place and can put together a basic prep sheet for each one. You can also connect your own AI
assistant, which reads the job emails and keeps your applications up to date.

## How Role Runway is built

The website is Next.js and the API is FastAPI on PostgreSQL. Cloudflare serves the site
and the API runs on Google Cloud Run, with slower work like making PDFs handed to a queue.
The extension is plain JavaScript on Chrome's Manifest V3.

Job postings are public and the same for everyone, so Role Runway collects each one once and
shares it between accounts. It reads company job boards four times a day, spaced out so no
job board gets hammered. Each person's own matches are worked out from that shared list.

Personal data gets the opposite treatment. Every personal row belongs to one account, and
PostgreSQL checks that itself with row-level security, underneath the checks in the API.

## What was hard about Role Runway

No two application forms are alike. Dropdowns are often custom widgets, questions are worded
a hundred different ways, and a wrong answer is worse than a blank one. So the extension
fills in only what it can match to something you told it, and leaves the rest for you to
answer.

I run the project like a small team. AI coding agents pick up cards from a shared board,
every change is tested, risky ones get an independent review, and releases go through a
staging site before they reach production.
