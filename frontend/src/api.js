let csrfToken;
const expiredEvent = "tracker-session-expired";

async function request(path, options = {}) {
  const headers = new Headers(options.headers);
  if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
  const response = await fetch(`/api${path}`, {
    ...options,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });
  if (response.status === 401 && path !== "/auth/session") {
    csrfToken = undefined;
    window.dispatchEvent(new Event(expiredEvent));
  }
  return response;
}

export function onSessionExpired(listener) {
  window.addEventListener(expiredEvent, listener);
  return () => window.removeEventListener(expiredEvent, listener);
}

export async function checkSession() {
  const response = await request("/auth/session");
  if (response.status === 401) {
    csrfToken = undefined;
    return false;
  }
  if (!response.ok) throw new Error("Could not check your session.");
  csrfToken = (await response.json()).csrf_token;
  return true;
}

export async function signIn(destination) {
  const response = await request("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ destination }),
  });
  if (!response.ok) throw new Error("Google sign-in is unavailable.");
  window.location.assign((await response.json()).authorization_url);
}

export async function signOut() {
  const response = await request("/auth/logout", { method: "POST" });
  if (!response.ok && response.status !== 401) throw new Error("Could not sign out.");
  csrfToken = undefined;
}

export async function getSummary(date = null) {
  const params = new URLSearchParams();
  if (date) params.append("date", date);
  const response = await request(`/summary?${params}`);
  if (!response.ok) throw new Error("Failed to fetch summary");
  return response.json();
}

export async function completeRep(repId) {
  const response = await request(`/reps/${repId}/complete`, {
    method: "POST",
  });
  if (!response.ok) throw new Error("Failed to complete rep");
  return response.json();
}

export async function markMissed() {
  const response = await request(`/reps/mark-missed`, {
    method: "POST",
  });
  if (!response.ok) throw new Error("Failed to mark missed");
  return response.json();
}

// Goals CRUD
export async function getGoals() {
  const response = await request(`/goals`);
  if (!response.ok) throw new Error("Failed to fetch goals");
  return response.json();
}

export async function createGoal(data) {
  const response = await request(`/goals`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error("Failed to create goal");
  return response.json();
}

export async function updateGoal(goalId, data) {
  const response = await request(`/goals/${goalId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error("Failed to update goal");
  return response.json();
}

export async function deleteGoal(goalId) {
  const response = await request(`/goals/${goalId}`, {
    method: "DELETE",
  });
  if (!response.ok) throw new Error("Failed to delete goal");
}

export async function deleteGoalHard(goalId) {
  const response = await request(`/goals/${goalId}?hard=true`, {
    method: "DELETE",
  });
  if (!response.ok) throw new Error("Failed to permanently delete goal");
}

// Rep Types CRUD
export async function getRepTypes(goalId, includeArchived = false) {
  const qs = includeArchived ? "?include_archived=true" : "";
  const response = await request(`/goals/${goalId}/rep-types${qs}`);
  if (!response.ok) throw new Error("Failed to fetch rep types");
  return response.json();
}

export async function createRepType(goalId, data) {
  const response = await request(`/goals/${goalId}/rep-types`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error("Failed to create rep type");
  return response.json();
}

export async function updateRepType(repTypeId, data) {
  const response = await request(`/rep-types/${repTypeId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error("Failed to update rep type");
  return response.json();
}

export async function deleteRepType(repTypeId) {
  const response = await request(`/rep-types/${repTypeId}`, {
    method: "DELETE",
  });
  if (!response.ok) throw new Error("Failed to delete rep type");
}

// Reps scheduling
export async function createRep(data) {
  const response = await request(`/reps`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error("Failed to create rep");
  return response.json();
}

export async function createReps(repsArray) {
  const response = await request(`/reps/bulk`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reps: repsArray }),
  });
  if (!response.ok) throw new Error("Failed to schedule reps");
  return response.json();
}

export async function deleteRep(repId) {
  const response = await request(`/reps/${repId}`, {
    method: "DELETE",
  });
  if (!response.ok) throw new Error("Failed to delete rep");
}

// Analytics & Week View
export async function getAnalytics() {
  const response = await request(`/summary/analytics`);
  if (!response.ok) throw new Error("Failed to fetch analytics");
  return response.json();
}

export async function getWeek(date = null) {
  const params = new URLSearchParams();
  if (date) params.append("date", date);
  const response = await request(`/summary/week?${params}`);
  if (!response.ok) throw new Error("Failed to fetch week");
  return response.json();
}

export async function getHistory() {
  const response = await request(`/history`);
  if (!response.ok) throw new Error("Failed to fetch history");
  return response.json();
}

export async function getDebriefHistory() {
  const response = await request(`/history/debriefs`);
  if (!response.ok) throw new Error("Failed to fetch debrief history");
  return response.json();
}

export async function getDebrief(date = null) {
  const params = new URLSearchParams();
  if (date) params.append("date", date);
  const response = await request(`/debrief?${params}`);
  if (!response.ok) throw new Error("Failed to fetch debrief");
  return response.json();
}

// Tasks — calendar events tagged "[Goal] …" (calendar-first redesign)
export async function getTasks(date = null) {
  const params = new URLSearchParams();
  if (date) params.append("date", date);
  const response = await request(`/tasks?${params}`);
  if (!response.ok) throw new Error("Failed to fetch tasks");
  return response.json();
}

export async function syncTasks(date = null) {
  const params = new URLSearchParams();
  if (date) params.append("date", date);
  const response = await request(`/tasks/sync?${params}`, { method: "POST" });
  if (response.status === 503) throw new Error("Google Calendar is not connected");
  if (!response.ok) throw new Error("Could not sync with Google Calendar");
  return response.json();
}

export async function completeTask(taskId) {
  const response = await request(`/tasks/${taskId}/complete`, { method: "POST" });
  if (!response.ok) throw new Error("Failed to check off task");
  return response.json();
}

export async function giveCancelReason(taskId, reason) {
  const response = await request(`/tasks/${taskId}/cancel-reason`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
  if (!response.ok) throw new Error("Failed to save reason");
  return response.json();
}

// One of { date } for a day or { weekStart } for the Mon–Sun week containing it.
export async function getTaskGraph({ date = null, weekStart = null } = {}) {
  const params = new URLSearchParams();
  if (date) params.append("date", date);
  if (weekStart) params.append("week_start", weekStart);
  const response = await request(`/tasks/graph?${params}`);
  if (!response.ok) throw new Error("Failed to fetch the graph");
  return response.json();
}

// Web push (Build Plan 3)
export async function getPushConfig() {
  const response = await request(`/push/config`);
  if (!response.ok) throw new Error("Failed to load notification settings");
  return response.json();
}

export async function savePushSubscription(subscription) {
  const response = await request(`/push/subscribe`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(subscription),
  });
  if (!response.ok) throw new Error("Failed to turn on notifications");
}

export async function deletePushSubscription(endpoint) {
  const response = await request(`/push/subscribe`, {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ endpoint }),
  });
  if (!response.ok) throw new Error("Failed to turn off notifications");
}

export async function sendTestPush() {
  const response = await request(`/push/test`, { method: "POST" });
  if (!response.ok) throw new Error("Failed to send a test notification");
  return response.json();
}
