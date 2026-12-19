# progress.plateau

- Load the named lift's official progress, same-window plan coverage when available, and approved, current context scoped to this lift.
- Keep the estimate, trend window and supporting set as returned by Spotter. Neither poor coverage nor a concurrent constraint identifies a cause.
- Exclude other lifts, irrelevant domains, unapproved details, and old or future records. If sharing is revoked, fail closed before loading evidence.
- Ask at most one question when its answer changes the next recommendation. Name an app only if the athlete explicitly said they track the missing measure there. Do not claim an integration or ask for full history.
- When history is insufficient, say so. No diagnosis, no new write, and no unsupported estimate.
