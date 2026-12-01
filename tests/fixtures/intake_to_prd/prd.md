# Follow feed __INITIATIVE__ (run __RUN__)

## Intent

Followers see new posts from the people they follow in one feed.

## Requirements

1. A follower's feed lists posts of the people they follow, newest first.
2. A post appears in the feed within one minute of being published.

## Journeys

A member follows an author, the author posts, and the member sees the post in the feed.

## Constraints

The feed reads from the service's own store and adds no new service.

## Open questions

Whether fan-out goes to every follower or only to active ones.

## Job

Keep a member up to date with the people they follow.

## Actors

Follower, author and the feed service.

## Non goals

Ranking and recommendations.
