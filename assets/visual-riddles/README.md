# visual-riddles: Physics prediction puzzles

> **Status: pilot made before validation.** No YouTube scouting data exists yet (the API key isn't set), so nothing here proves demand. It comes from the curated concept in `niche_lab/concepts.py`. Run the lab's scout on this concept before committing to a series.

**Premise (from the lab):** Let viewers choose an outcome before a real simulation reveals the answer.
**Pilot question:** Which of these two paths gets a ball to the bottom first?

## Files

| Path | What |
|---|---|
| `out/video.mp4` | Finished pilot, about 3 minutes, 1080p30 |
| `out/thumbnail-which-wins.png`, `out/thumbnail-shortest-loses.png` | Two thumbnails to A/B test |
| `out/metadata.md` | Titles, description with chapters, tags, pinned comment, upload settings, checklist |
| `out/captions.srt` | English captions |
| `out/script.md` | Script and shot list with timestamps |
| `episode.json` | **Source of truth** for the script and metadata. Edit this, then re-render |
| `scenes.py` | The visuals (race, slow motion, results, speed arrows, rolling wheel, timeline, tautochrone, outro, thumbnails) |
| `physics.py` | Exact bead-on-track motion; `python physics.py` checks it against the analytic answers |

Re-render after edits: `python assets/_kit/render.py assets/visual-riddles` (add `--stills` for a quick look first).

## The physics is real

Frictionless beads, g = 9.81 m/s², tracks 20 m across and 10 m down:

| Track | Length | Time |
|---|---|---|
| B cycloid (brachistochrone) | 24.5 m | **2.55 s** |
| C circle arc, flat at the finish | 23.2 m | 2.65 s |
| A straight line | 22.4 m | 3.19 s |

The simulated times match the textbook formulas to 4 decimal places. All three beads finish at 14.0 m/s. In the bonus, beads released at three heights on a cycloid valley all reach the bottom in 1.79 s (the tautochrone).

## Channel brief

**Name options:** Call It First · Predict the Physics · Guess, Then Watch · Which One Wins?
**Tagline:** Pick an answer. Then watch the simulation decide.
**Promise:** Every episode is a fair bet. Same rules for every option, a real simulation, and the "why" in under a minute.

**Episode template** (the pilot follows it):
1. Hook: the setup and the question (≤15 s)
2. Prediction: describe each option, then a 3-2-1 countdown with "Comment A, B or C"
3. Real-time reveal, then a slow-motion replay with timers
4. Results card with the counterintuitive takeaway
5. Why: one mechanism, one formula, one visual
6. Story beat: who first figured it out
7. Bonus twist puzzle (second prediction)
8. Outro: tease the next riddle, ask who called it

**Look:** dark navy (#0C101B) with a faint grid; option colours coral #FF6E5C (A), mint #3ADD96 (B), amber #FFC246 (C); Segoe UI Black headlines; glowing beads. Avatar idea: a single mint bead on a cycloid. Banner: three tracks plus "Pick first. Then watch."

**Next 10 episodes** (each has a clean, simulatable answer):
1. A ball dropped vs. one fired sideways: which lands first? (teased in the pilot)
2. Solid vs. hollow cylinder down a ramp: which rolls faster?
3. Tall thin bottle vs. short wide one, same volume: which drains first?
4. Raw vs. boiled egg: which one keeps spinning?
5. A slow pull vs. a sharp tug: which string breaks, the top or the bottom?
6. A helium balloon in a braking car: forward or backward?
7. An ice cube melts in a full glass: does it overflow?
8. A long vs. short pendulum with the same weight: which swings back first?
9. Sliding off a frictionless dome: where do you leave the surface?
10. Two ramps, one with a dip: does the dip help or hurt?

**Production cost per episode:** about a day of `scenes.py` work per new riddle, plus about 10 minutes of rendering. Audio, captions, metadata, thumbnails and encoding are shared and automatic.
