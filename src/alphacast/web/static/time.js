/* Where a forecast target stands relative to now. Shared by the dashboard and its tests
   (tests/test_web.py runs this file in Node), so a label can never call an elapsed target "ahead". */
(function (g) {
  "use strict";
  // "2h 12m", "45m", "<1m"
  function span(ms) {
    const m = Math.floor(ms / 60000), h = Math.floor(m / 60);
    if (m < 1) return "<1m";
    if (h >= 24) return `${Math.floor(h / 24)}d ${h % 24}h`;
    return h ? `${h}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`;
  }
  // target, now: epoch ms. outcome: the scored ledger row ({in80}) or null while unscored.
  // Before the target: due. At or after it: passed, until the observation is scored.
  function targetStatus(target, now, outcome) {
    if (outcome && outcome.in80 !== null && outcome.in80 !== undefined) {
      return { kind: "scored", text: outcome.in80 ? "Scored · inside the 80% range" : "Scored · outside the 80% range" };
    }
    if (now < target) return { kind: "due", text: `Due in ${span(target - now)}` };
    return { kind: "passed", text: "Target passed · awaiting observation" };
  }
  g.ACTime = { span, targetStatus };
})(typeof window !== "undefined" ? window : globalThis);
