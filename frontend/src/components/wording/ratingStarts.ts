// Said wherever a person starts to fill in their profile. The half hour is
// SETTLED_AFTER in the backend's scoring/who_is_scored.py. Only the schedule on AWS
// waits for it, and the page cannot tell what starts the rating.
export const RATING_STARTS =
  'Each job is rated once. Rating may wait until your profile has gone half an hour without a change, or it may start sooner.'
