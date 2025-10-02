import streamlit as st

# ---- Config ----
ROOMS = ["A", "B", "1", "2", "3", "4"]
SENIORS = {"jerry", "sam", "ian"}  # lowercase for matching
DEFAULT_DURATION_MIN = 30
LONG_DURATION_MIN = 60
CLEANING_BUFFER_MIN = 30  # desired cleaning window
CLINIC_OPEN_MIN = 8 * 60
CLINIC_CLOSE_MIN = 19 * 60

# ⚙️ Toggle: control whether flags are shown in the UI (kept in logic)
SHOW_FLAGS = False  # set True if you want to see FLAG markers & list again

st.set_page_config(page_title="PT Room Scheduler", page_icon="🗂️", layout="centered")
st.title("🗂️ PT Room Scheduler")
st.caption("Case-insensitive names · Seniors prefer B · Balanced rooms · Soft-clean checks (flags hidden in output)")

# ---- Helpers ----
def parse_minutes(t: str) -> int:
    try:
        s = t.strip()
        if ":" in s:
            h_str, m_str = s.split(":", 1)
            h, m = int(h_str), int(m_str)
        else:
            h, m = int(s), 0
        if 1 <= h <= 7:
            h += 12  # treat 1–7 as PM for 8–19 clinic day
        return h * 60 + m
    except:
        return 10**9  # push bad times to the end

def get_duration(name_key: str, time_str: str, long_evals_set: set) -> int:
    return LONG_DURATION_MIN if (name_key, time_str) in long_evals_set else DEFAULT_DURATION_MIN

def pick_balanced_from(eligible_rooms, name_key, room_counts):
    if not eligible_rooms:
        return None
    # Senior pref for B if not skewing usage (> +1 vs min among eligible)
    if name_key in SENIORS and "B" in eligible_rooms:
        min_count = min(room_counts[r] for r in eligible_rooms)
        if room_counts["B"] <= min_count + 1:
            return "B"
    # Otherwise least-used; tie-break by room name for stability
    eligible_sorted = sorted(eligible_rooms, key=lambda r: (room_counts[r], r))
    return eligible_sorted[0]

def parse_phase1(text: str):
    """Return list of (name_original, name_key_lower, time_str), sorted by time."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.lower() == "done":
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        name_original = parts[0]
        name_key = name_original.lower()
        for t in parts[1:]:
            if t:
                out.append((name_original, name_key, t))
    out.sort(key=lambda x: parse_minutes(x[2]))
    return out

def parse_phase2(text: str):
    """Return set of (name_key_lower, time_str) for long evals."""
    s = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.lower() == "done":
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2:
            s.add((parts[0].lower(), parts[1]))
    return s

# ---- UI ----
with st.form("scheduler_form"):
    st.subheader("Phase 1 — Schedules")
    phase1 = st.text_area(
        "Paste schedules (Name, time, time, ...). One provider per line.",
        height=220,
        value=""  # empty by default
    )
    st.subheader("Phase 2 — Long evals (60m)")
    phase2 = st.text_area(
        "Only exceptions (Name, time). Leave blank if none.",
        height=100,
        value=""  # empty by default
    )
    submitted = st.form_submit_button("Run Scheduler")

if not submitted:
    st.info("Paste your schedules above and click **Run Scheduler**.")
    st.stop()

# ---- Parse input ----
requests = parse_phase1(phase1)
long_evals = parse_phase2(phase2)

# ---- Scheduling state ----
last_end = {r: CLINIC_OPEN_MIN for r in ROOMS}           # end of last eval (overlap check)
next_hard_start = {r: CLINIC_OPEN_MIN for r in ROOMS}    # end + cleaning buffer (gap rule)
room_counts = {r: 0 for r in ROOMS}
schedule_by_room = {r: [] for r in ROOMS}                # list of dicts per room
skipped_overlap, unparsed = [], []

# ---- Assign (soft-clean allowed; requested times never change) ----
for name_original, name_key, time_str in requests:
    start_min = parse_minutes(time_str)
    if start_min >= 10**9:
        unparsed.append((name_original, time_str))
        continue

    dur = get_duration(name_key, time_str, long_evals)
    end_min = start_min + dur

    # HARD eligible: meets cleaning gap
    hard_eligible = [r for r in ROOMS if start_min >= next_hard_start[r]]
    if hard_eligible:
        room = pick_balanced_from(hard_eligible, name_key, room_counts)
        room_counts[room] += 1
        last_end[room] = end_min
        next_hard_start[room] = end_min + CLEANING_BUFFER_MIN
        schedule_by_room[room].append({"time": time_str, "dur": dur, "who": name_original, "flag": False, "min": start_min})
        continue

    # SOFT eligible: no overlap, but gap not met -> schedule & FLAG (kept internally)
    soft_eligible = [r for r in ROOMS if start_min >= last_end[r]]
    if soft_eligible:
        room = pick_balanced_from(soft_eligible, name_key, room_counts)
        room_counts[room] += 1
        last_end[room] = end_min
        next_hard_start[room] = end_min + CLEANING_BUFFER_MIN
        schedule_by_room[room].append({"time": time_str, "dur": dur, "who": name_original, "flag": True, "min": start_min})
        continue

    # Could not place anywhere
    skipped_overlap.append((name_original, time_str, dur))

# ---- Output (flags hidden if SHOW_FLAGS=False) ----
st.subheader("📅 Daily Schedule (Grouped by Room)")
any_output = any(schedule_by_room[r] for r in ROOMS)
if not any_output:
    st.write("_No appointments scheduled._")
else:
    for r in ROOMS:
        entries = sorted(schedule_by_room[r], key=lambda e: e["min"])
        if not entries:
            continue
        st.markdown(f"**Room {r} (total {len(entries)}):**")
        body = []
        for e in entries:
            flag_suffix = ("  🧹FLAG" if e["flag"] else "") if SHOW_FLAGS else ""
            body.append(f"{e['time']:>7} | {e['who']:<10} ({e['dur']}m){flag_suffix}")
        st.code("\n".join(body))

    total_all = sum(len(v) for v in schedule_by_room.values())
    st.markdown(f"**🏁 Grand total evals: {total_all}**")

# Flags section (hidden unless SHOW_FLAGS=True)
if SHOW_FLAGS:
    flag_items = []
    for r, entries in schedule_by_room.items():
        for e in entries:
            if e["flag"]:
                flag_items.append((r, e["time"], e["who"]))
    if flag_items:
        st.subheader("🚩 Quick-Clean Needed (no full cleaning gap met)")
        st.code("\n".join([f"Room {r} at {t}: {w}" for r, t, w in flag_items]))

# Could not place
if skipped_overlap:
    st.subheader("⚠️ Could not place (overlap in all rooms at requested time)")
    st.code("\n".join([f"{t:>7} | {n} ({d}m)" for n, t, d in skipped_overlap]))

# Unparsed
if unparsed:
    st.subheader("❓ Unparsed times (check formatting)")
    st.code("\n".join([f"{t:>7} | {n}" for n, t in unparsed]))
