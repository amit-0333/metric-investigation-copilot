# Case study: building the Metric Investigation Copilot

## The problem

When a number on a dashboard moves, someone has to find out why. That means checking whether the change is real or just a weekday or holiday effect, whether the data is broken, which part of the business moved, and what to do. Done by hand in SQL, this takes a long time and the order of work is easy to get wrong (people blame the business for a data bug).

I built a tool that does this investigation in about half a second and writes a short decision memo.

## The idea that shaped everything

Anyone can build a tool that produces an explanation. The hard question is **how do you know it is right?**

So I built the test first, in a way the tool cannot cheat:
- I plant known problems into a copy of the data (an iPad POS outage, a duplicated feed, a 10x price error and so on).
- The true cause goes into a hidden log. Nothing in the tool reads that file.
- The tool investigates, and a separate scoring script compares its answer with the log.
- I measure false alarms on days where nothing was planted.
- I compare against a simple baseline, so a number like "98% detected" has something to be compared with.
- Settings are tuned on one development world, then **frozen**. Final numbers come from five other worlds that were never used for tuning.

## The journey, phase by phase

| Phase | Goal | Main problem | What I did |
|---|---|---|---|
| 0 | Inspect the data | No channel or region column; refunds are negative rows | Used iPad POS as the channel; grouped 30 cities into 4 regions; confirmed 970,838 rows, no duplicates |
| 1 | Metrics layer | Metric definitions can drift between queries | One SQL definition per metric (revenue net of refunds, orders = distinct payment transactions), 10 tests |
| 2 | Detect changes | Weekday and holiday patterns | Baseline = median of the same weekday over 4 weeks. On clean data, 16 of 722 days flagged, and 13 were holidays |
| 3 | Data checks and calendar | Holidays flagged; data bugs look like business changes | Six data checks and a known-events list: false alarms 16 to 0 |
| 4 | Drill-down | Detector could not see a 34% drop | Fixed the variation estimate, drift and calendar (story 1 below) |
| 5 | Evaluation | Misses, weak baseline | Incident injector, hidden log, segment scan (stories 2 and 3) |
| 6 | LLM memo | The LLM got numbers wrong | Number checker, then moved arithmetic into code (story 4) |
| 7 | App | A bad memo should never reach the screen | Streamlit app with a gate: check, retry once, then fall back |
| 8 | Real data | Tool failed on a different business | Pharmacy data: 57.7% of days alarmed, then 5.5% (story 5) |
| 9 | Documentation | | README, this case study, repo structure |

## The problems that taught me the most

### 1. The detector was blind, then noisy

**Problem.** After Phase 3 the detector gave 0 false alarms on clean data. Then I deleted all iPad POS sales on one normal day, a 33.9% revenue drop, and the tool said "no change" (z-score -1.95, threshold 3).

**Why.** "Normal variation" was measured over the previous 56 days, which included Black Friday (+144%), Easter (-70%) and other swings. Standard deviation is dominated by a few extreme days, so normal looked like plus or minus 15%.

**Fixes, one at a time, each measured on clean data:**
1. Measure variation with the median absolute deviation instead. The drop is now detected (z = -3.86), but false alarms jump to **42**, because seasonal ramps (the December run-up, late January, mid February) look like changes against a 4-week-old baseline.
2. Subtract the recent 7-day drift before scoring. A seasonal ramp keeps moving, a sudden outage does not. False alarms drop to **17**.
3. Add the remaining public holiday periods to the known-events list. False alarms drop to **6 of about 720 days (0.8%)**.

**Lesson.** "0 false alarms" meant nothing until I tested the tool's ability to see a real problem. Detection and false alarms have to be measured together.

**A cost I accepted.** Subtracting drift means a long outage gets absorbed after a few days. The tool is best at catching the start of an incident. I measured detection delay only on 1 to 3 day incidents.

### 2. My first baseline was useless

**Problem.** For the comparison I used a plain 28-day z-score on revenue. It detected 0 of 20 incidents, and also raised 0 false alarms. A baseline that never fires proves nothing.

**Fix.** Replaced it with a fairer one: compare each day with the median of the same weekday over 4 weeks, alert at 15%. That baseline detected 12 of 20 with 26 false alarms in 100 days. Now the comparison means something: my tool on the same development world got 20 of 20 with 2 false alarms.

**Lesson.** Check that your baseline is a real competitor before you beat it.

### 3. Five incidents were invisible at the total level

**Problem.** First evaluation: 15 of 20 detected. The misses were a Beauty stockout (only 4% of revenue), two Cash outages, a Midwest drop and a Footwear stockout.

**Diagnosis, before changing anything.** I printed, for each miss, how much revenue the incident removed and how large normal variation was. The four bigger misses removed 15% to 30% of revenue, but normal variation on a single day was 9% to 14%, so the total needs a 27% to 43% drop to trigger. Watching only total revenue is too coarse.

**Fix.** A segment scan: when the total looks normal, compare every region, category, payment method and device with its own baseline, and alert if a segment fell at least 40 points more than the total did. Result: 20 of 20, but false alarms rose to 7 of 100.

**Second diagnosis.** All the false alarms were one segment: payment method "Other" (about 5% of rows), which is noisy. Real incidents had gaps of 44 to 95 points, while normal days reached 56 on that small segment. Fix: segments under 10% of sales need a 65 point drop. Result on the development world: 20 of 20, 2 of 100 false alarms. Then I froze the settings.

**Final test on 5 unseen worlds:** 98 of 100 detected, 97 of 100 with the correct cause, 12 of 500 false alarms (2.4%). The simple baseline got 61 of 100 and 105 of 500 (21%).

**The 3 failures, stated honestly.** Two 30% discount mistakes in January went unnoticed (sales were already falling after the holidays, which hid a price cut, and the simple baseline did catch both), and one regional drop was detected but blamed on the wrong segment. The 12 false alarms cluster in early January, Dec 4 to 5, and around Labor Day, so they point to gaps in the calendar and not to random noise.

### 4. The LLM kept inventing numbers

**Problem.** The memo writer is an LLM. LLMs make up numbers, and a wrong number in a business memo is worse than no memo.

**What I built.** A checker that extracts every number from the memo and verifies it exists in the findings (percent and "17.5K" forms allowed, small rounding allowed). It also checks that every driver is named. To test the checker itself, I corrupt one number in a good memo and see if it is caught: 20 of 20 were caught.

**Bugs the checker taught me about:**
- **Hidden characters.** The model wrote dates with non-breaking hyphens and thousands as "40 807.252" with narrow spaces. The checker read "40" and "807.252" as two numbers and rejected good memos. Fix: normalise text before checking.
- **The checker was too loose.** A memo said "a decline of 203 orders", a number the model had calculated itself. It passed, because the findings happened to contain 200.0, within the 1.5% tolerance. I tightened the tolerance to 0.5%, and percent forms are only allowed for fractions.
- **Cut-off answers.** The model reported `finish reason: length`. The API usage line showed 1,911 of 2,100 tokens went to hidden reasoning, so the memo was cut mid-sentence. Fix: low reasoning effort, a bigger token budget, and a guard that rejects any answer that did not end normally.

**The real fix was a design change.** With the strict checker, only **6 of 10** memos passed on the first try (seed 32). Reading the rejected memos showed the pattern: the model was doing arithmetic. It wrote "a decline of 348.5 orders" when orders fell from 740.5 to 699 (41.5), and "a loss of 124,994.96" when the effect was 12,494.96. So I moved all arithmetic into code. The findings now carry the order change and its percent, and the prompt defines each field. Result: **20 of 20** passed on the first try on two unseen seeds.

**The gate.** In the app, a memo goes through the checker. If it fails, the model gets one more try. If it fails again, the user sees a rule-based memo built only from the findings. A wrong number cannot reach the screen.

**What the checker cannot do.** It verifies numbers and named segments, not reasoning. Some memos still say "outage" when the data only shows that sales stopped. Only the aggregated findings are sent to the LLM, never raw transactions.

**Lesson.** Don't ask a language model to do what code can do exactly. Let the model write, and let code compute and check.

### 5. The tool failed on a different business

**Why I did this.** The retail data is synthetic and I wrote the incidents, so it can only show the tool works on my own test. I wanted to see how it behaves on real, messy data with nothing planted.

**Setup.** A real Indonesian pharmacy: 627,389 lines, 1,004 days. I mapped its columns to the same table layout, wrote an Indonesian holiday list before running anything, and used the same thresholds.

**Result of run 1: 579 of 1,004 days (57.7%) raised an alarm**, and 551 of them were "data issue" labels from one check, the price check.

**Diagnosis.**
- The price check says "a product's price today is far from its usual price". I had set its limit (0.5% of lines per day) on retail data, where each product has exactly one price and the natural rate is 0.
- In the pharmacy, the median in 2023 was 0.84% of lines per day, and up to 2.4% on some days.
- The cause: 27% of rows belong to drug codes sold in more than one unit (piece, strip, box), and the same code has very different prices per unit.

**Fix, and how I kept it honest.** I tested two definitions of "product" on **2023 only**: drug code alone had 77.7% of days above the limit, while drug code plus unit had 0.0%. I switched the definition. **No detection threshold was changed.**

**Result of run 2: 55 of 1,004 days (5.5%).** The data-issue days went from 551 to 5, which are all genuinely new values appearing (card payments, credit, a new category). The remaining 50 are 10 on total revenue (8 of them follow a holiday or the December season) and 40 on single segments (21 of them on card payments, which grew from almost nothing to about 9% of revenue and are too noisy for the segment scan).

**What I did and did not claim.** Real data has no answer key, so these are *unexplained alarms*, not a measured false-alarm rate. Run 1 stays in the report as "the tool unchanged". The product definition was chosen after seeing run 1, so run 2 is not an independent test.

**A design flaw this exposed.** A failed data check overrides everything else on the same day. On 11 of the 549 false-alarm days there was also a large revenue move (z of at least 3), which a noisy data alarm hid.

**Lesson.** Thresholds belong to a business. Calibrate them on a calibration period and test on a different one, and report the failure along with the fix.

### 6. A bug I found by reading the output

After the first drill-down version, the findings showed drivers and an orders split on a normal day, and showed nothing on the day with a real outage. The code that decides when to drill down was running on the wrong days, because an edit landed on the wrong line. I found it by reading the file and the output together, fixed it, and the outage day then showed the right driver (iPad POS, 95% of the change).

## Decisions I would defend in an interview

- **Data checks run before root-cause analysis.** A failed data check labels the day a data issue. This avoids the worst mistake in this kind of work, blaming the business for a pipeline bug.
- **One SQL definition per metric.** The same "revenue" number appears in the detector, the drill-down and the memo.
- **Code calculates, the model writes.** Every number, including simple differences, is computed in code. The LLM never does arithmetic.
- **The hidden incident log.** It is read only by the scoring script, so the tool cannot overfit to the answers.
- **Freeze, then test on fresh seeds.** Tuning happened on seed 11. The reported numbers come from seeds 21 to 25 (and 33, 34 for memos).
- **The real database is never changed.** Incidents are planted in an in-memory copy.
- **Fall back instead of failing.** If the LLM fails or lies, a rule-based memo is shown.
- **Report failures.** Both the 3 missed incidents and the pharmacy run 1 are in the write-up.

## What I would do differently

- Write the calibration and test split before the first pharmacy run. I only formed it after run 1 failed.
- Test the baseline earlier. My first baseline never fired, and I only noticed after a full evaluation.
- Include incidents on holidays. The known-events list suppresses alarms on those days, so a real incident on Black Friday would be hidden, and I did not test that.
- Keep memos and findings in a stricter format from the start. Several checker bugs came from reading free text.

## Known limits

- The retail evaluation is synthetic and self-made. It shows the tool finds the 10 incident types I wrote.
- The retail holiday calendar was extended after I saw false alarms on clean data (incident dates were never used).
- The pharmacy holiday list was written before the run. The 2024 and 2025 dates were checked against official sources, and some 2023 dates came from memory.
- Detection delay was measured on 1 to 3 day incidents only.
- The memo checker is not a reasoning checker, and the LLM is not deterministic. 20 memos is a small sample.
- Small, fast-growing segments (card payments) cause false alarms in the segment scan. A minimum volume rule is the next improvement.

## What I would build next

1. A minimum-volume rule for the segment scan, tested on fresh seeds.
2. Incidents placed on holidays, to measure what the calendar hides.
3. Longer incidents, to measure detection delay beyond 3 days.
4. A "data issue and business change on the same day" outcome, instead of letting one hide the other.
5. Ratio metrics (refund rate, average order value) in the drill-down.

## Numbers at a glance

| | |
|---|---|
| Synthetic retail data | 970,838 lines, 30 stores, 2 years |
| Planted incidents (unseen seeds) | 100 (10 types) |
| Detected | 98 / 100 (baseline 61 / 100) |
| Root cause correct | 97 / 100 |
| False alarms on 500 clean days | 12 (2.4%), baseline 105 (21.0%) |
| Memos passing the number check first try | 20 / 20 (was 6 / 10 before moving arithmetic into code) |
| Corrupted memos caught by the checker | 20 / 20 |
| Real pharmacy data | 627,389 lines, 1,004 days |
| Alarm days, tool unchanged to adapted | 579 (57.7%) to 55 (5.5%) |
| Automated tests | 55 |