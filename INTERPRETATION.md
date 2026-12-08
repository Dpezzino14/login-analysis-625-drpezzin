# Findings and Interpretation

**Course/NetID:** drpezzin

This file is entirely yours — `bot.py` never reads or writes it. `FACTS.md`, the CSVs, and the charts are the computed half of this lab; this file is the judgment half. Replace every bracketed placeholder below with your actual answer. A few sentences per item is normally enough.

## Part 2 — Logins by day of week

The day-of-week pattern makes sense for a normal business. Each weekday has roughly 230,000–250,000 login attempts, while Saturday drops to about 60,000 and Sunday to about 22,000. Since company policy requires employees to log in many times a day and re-authenticate whenever they step away, login volume should follow the work week, with a small amount of weekend activity from people working extra hours.

The chart makes the weekend drop-off much easier to see. In the table, the weekday numbers look similar and you have to compare figures to notice how much lower Saturday and Sunday are, but in the bar chart the gap stands out immediately.

## Part 3 — The failure-rate list

The top of the list is Admin, at a 100% failure rate (1,277 of 1,277 attempts failed). It is not an employee, it never once logged in successfully, and its attempts came from 330 different IP addresses in 42 countries and none from the U.S. A generic, privileged-sounding account name being tried from all over the world with zero successes looks like outside password guessing against a default admin account. Second is EJeanneau51 at 82% on 10,526 attempts, far more volume than anyone else near the top, and 8,444 of those failures came from North Korea.

**Post-termination logins:** 4,595 logins happened one or more days after the employee's termination date, from 5 terminated employees, and 3,413 of them were successful. KMathwen54 was terminated in 2013 but logged in 3,255 times in 2022, and the other four kept logging in after termination dates between September and November 2022.

**Inactive accounts (30+ days, not terminated):** Two employees who are not terminated had no successful login for 30 or more days as of December 1, 2022: AFilon70 (last login 2022-08-16, 107 days) and EJeanneau51 (last login 2022-10-17, 45 days).

**Non-employee logins:** 1,277 login attempts did not match any employee username, and all of them came from one username, Admin. None succeeded and all 1,277 failed. The failures came from 42 countries, led by China (220), Canada (168) and Germany (159), with none from the United States.
## Part 4 — Who deleted the records

Your candidate and one-sentence reasoning:

There are 439 missing LogEntry numbers in 418 gaps, all on 13 dates in two bursts (late May–early June and early August). My candidate is AFilon70: it has the highest share of active days on the gap dates of any user (8 of 73, about 11% vs. a typical 6.7%), more of its logins fall near the gaps than normal (4.33% within 10 minutes vs. 2.39%), and its logins stop completely on August 16, a week after the second burst, even though it is still listed as an active employee.

The agent's take:
- Agent's answer: Justification (two sentences):
AFilon70 ranks first on both independent proximity measures: 8 of its 73 active days (about 11%) fall on the 13 gap dates against a typical 6.7%, and 4.33% of its attempts land within 10 minutes of a gap against a 2.39% baseline. Its logins also stop abruptly on Aug 16, a week after the second burst of gaps ends, even though employee_data still lists it as employed. That timing is unexplained, and together these make it the best lead to investigate first, though not proof that it deleted anything.

I wrote "best lead" rather than "most likely culprit" on purpose. The login log can show who was active near the gaps, but not who had the access to delete rows, and a skeptical manager will push on that.

One additional test: a permutation (null-distribution) test of the ranking.
Randomly redraw 13 "gap dates" (and gap times within them) thousands of times, preserving each user's own activity pattern. For each draw, record the highest day-share and the highest 10-minute-proximity rate across all users. Then check how often the best-ranked user in a random draw looks as extreme as AFilon70 does.

This matters because AFilon70 was picked as the maximum out of many users. Some user will always top the list, so the question is whether a top score of 11% and 4.33% is more extreme than the best of N users would be by chance alone. If those values land well inside the null distribution, the lead is weak. If they fall in the tail, say p < 0.05 after accounting for the number of users compared, the lead is much harder to dismiss.

- Do you agree? I agree with the agent's framing that AFilon70 is the best lead and not proof. The login log only shows who was active, not who had the access to delete rows, and none of my tests passed a strict significance cutoff once I accounted for comparing 471 users. I also agree its permutation test is the right next step, because I picked the top scorer out of many users and some user will always come out on top. Where I'd go further than the agent is the account's timing: an "active" employee whose logins stop for good a week after the last gap burst is something I'd want HR and IT to explain, and I'd check who has database or admin rights to the log, since that matters more than login activity.

## Part 5 — Holidays

Your baseline/expectation and what the bot found:

I expected each holiday to have far fewer logins than a normal workday, since the company is closed. For my baseline I used the average number of login attempts on the same weekday across the whole log, excluding the four holidays: 8,094.82 for a Monday (Memorial Day, Independence Day, Labor Day) and 8,003.69 for a Thursday (Thanksgiving). I chose this because Part 2 showed login volume depends heavily on the day of the week, and it uses the full year of data instead of just a couple of nearby days.

The bot found that three holidays matched my expectation: Memorial Day had 164 attempts (2.0% of baseline), Labor Day 169 (2.1%) and Thanksgiving 180 (2.2%). Independence Day did not: it had 8,533 attempts, 105.4% of a normal Monday. 8,444 of those were failed attempts from North Korea by EJeanneau51, and with those removed, July 4 had only 89 attempts (1.1% of baseline), in line with the other holidays.

The agent's take:
- Agent's answer: Independence Day (2022-07-04) is the one that doesn't match. It had 8,533 attempts, which is 105.4% of the Monday baseline of 8,094.82. The other three holidays ran at only about 2% of baseline (164, 169 and 180 attempts).

Your own file already points to the likely cause. With North Korea's attempts removed, July 4 drops to 89 attempts, or 1.1% of baseline. That is in line with the other holidays, and even a bit lower. So roughly 8,400 attempts, about 98% of that day's volume, came from North Korea. The employees behaved normally, and one source produced almost all of the excess.

One caveat on the baseline: it is the mean of Mondays with the four holidays excluded. If North Korean traffic also inflates ordinary Mondays, the 8,094.82 baseline is itself inflated. The other holidays would then look even quieter than they should, and the North Korea effect would not be isolated to July 4.

What I'd investigate:
1. The North Korea traffic on July 4. I'd look at how many distinct usernames and IP addresses were involved, and the timing, since an automated burst looks very different from steady activity. I'd also check the Success/Failure split. A flood of failures from one country on one day looks like password spraying or credential stuffing, while any successes would be a serious red flag.
2. Whether it happened on other days. I'd count North Korean attempts per date across the whole log. If July 4 is a one-day spike, the holiday is incidental. If it recurs, the baseline problem above applies.
3. Whether it connects to the gap dates. The gap dates from your earlier analysis may be relevant if a burst of attacker activity coincides with, or sits just before, missing LogEntry IDs. I'd check whether July 4 or the days around it overlap with them.
4. Whether any North Korean attempt succeeded. I'd check each successful attempt against employee_data to see whether the username is a real, currently employed person. If it is, I'd look at what that account did afterward.

I'd also keep this separate from AFilon70. Nothing in this file ties that user to July 4, so I wouldn't merge the two findings without evidence from the log.

- Do you agree?
I agree that Independence Day is the holiday that doesn't fit: it had 8,533 attempts (105% of a normal Monday), while the other three holidays were around 2% of normal. With the North Korea attempts removed, July 4 drops to 89 attempts (1.1%), which matches the other holidays, so employees behaved normally and one source caused the whole difference. I followed up on the agent's questions in Claude Code, and the agent's worry that North Korea traffic might also be inflating the Monday baseline doesn't apply: all 8,444 North Korea attempts in the entire log fell on July 4. All of them were failures by EJeanneau51, with 0 successes, so this looks like a blocked password-guessing attack on that account on a day few people were watching, not a successful break-in. I'd still treat it as serious, since that account also has the highest employee failure rate and went inactive in October.

## Part 6 — Travel distance

Your threshold and what the bot flagged:

I paired each user's consecutive U.S. logins in time order and measured the distance between them (haversine formula, in miles), the hours between them, and the implied speed. I flagged a pair if the implied speed was over 60 mph and the distance was over 25 miles. I chose 60 mph because that is faster than anyone could realistically drive, so any faster pair would require a flight, and the 25-mile minimum keeps small jumps from approximate latitude/longitude from being flagged. I included failed attempts, because a failed login from far away can be someone else trying the account.

The bot flagged 47 pairs, and none of them were on the same day. 46 belong to MPiddlesden66, who alternates between Illinois and California (about 1,780 miles apart), usually logging in late in the evening in one state and around 8 AM the next morning in the other. The other flag was DGrose49, at 61 mph, where both logins are labeled Kansas but the first one's coordinates are actually in Illinois.


The agent's take:
- Agent's answer: What separates a pair worth investigating from an explainable one: distance alone isn't the signal. I'd weigh feasibility (up to about 60 to 70 mph is drivable, and speeds that only work by air, repeated over many days, aren't realistic travel), recurrence (real travel and geolocation glitches are sporadic, while shared credentials and fixed network exit points repeat on a pattern), location quality (round-number coordinates like 38.0,-97.0 look like a coarse fallback, and the State label should agree with the coordinates), outcome (success at both ends means two places authenticated), and outside context (HR travel or leave, holidays, remote-work status, known office or VPN locations).

Three calls:
1. MPiddlesden66, entries 5324631 → 5324938 (Jun 16, 23:46 Illinois → Jun 17, 07:53 California): investigate, high priority. 1,782 miles in 8.1 hours (219 mph), and the second attempt failed. It is one of 46 near-identical flags for this user between May 2 and Nov 24; the same two spots keep swapping, and 36 of the 46 pairs succeeded at both ends. One person can't plausibly fly coast to coast this often for six months, which points to shared credentials or a VPN/remote-desktop exit alternating with a home connection. I'd pull the IPs, providers and devices for both locations and check HR for the person's actual work location.
2. DGrose49, entries 6248846 → 6249170: explainable, low priority, but check the data. 492 miles in 8.1 hours is 61 mph, drivable and a one-off. The first login is labeled Kansas but its coordinates (40.11,-88.24) are in the same Illinois cluster as MPiddlesden66's logins, and the second uses the round 38.0,-97.0, which looks like a coarse location. The "distance" probably comes from bad location data, not movement, which also matters for the whole test.
3. MPiddlesden66, entries 6299306 → 6299548 (Nov 23, 22:48 California → Nov 24, 19:14 Illinois): explainable on its own. 20.4 hours at 87 mph fits a flight with a connection on Thanksgiving eve, and it's the only one of the 46 where the second login is in the evening. But it doesn't clear the user, since it uses the same two places as the other 45 pairs.

46 of the 47 flags belong to one user, so this is really one finding about MPiddlesden66 plus one data-quality question. Every flagged pair is overnight; same-day pairs would be a sharper version of this test.

- Do you agree? Yes, mostly. One person flying between Illinois and California overnight 46 times over six months isn't realistic, so I agree MPiddlesden66 is worth investigating as possible shared credentials or a remote/VPN connection. I also agree DGrose49 is not real travel, and my Part 7 work explains why: its first login is labeled Kansas but sits at Illinois coordinates, and its second is at a default "can't locate" point, so the distance comes from bad location data rather than movement. I agree the Thanksgiving-eve pair looks like normal holiday travel by itself, but it doesn't clear the user because it follows the same two-location pattern as the rest.


## Part 7 — What we found on our own

I scanned for patterns not covered in Parts 1–6 (unusual hours, failures followed by a success, shared IP addresses, daily spikes, and location data quality) and chose to look closer at location data. I found that 20,814 login attempts sit at exactly 38.0, -97.0, a round-number point in the middle of the U.S. They all come from the same 12 current employees through 13 IP addresses that never map anywhere else and that nobody else uses. On other days the same 12 log in from Champaign, Illinois IPs, but every one of their rows is labeled "Kansas," even though other users at those Illinois coordinates are labeled Illinois.

I don't think the users themselves need escalating. The pattern most likely has an innocent explanation, office days vs. remote or mobile days, with the location service falling back to a default point. Supporting that, they switch locations only between days, work normal hours, have lower failure rates than everyone else (about 13–14% vs. 20%), and rarely share an IP at the same moment. The location data itself is worth raising, though: this one point accounts for 196 of the 255 "travel" flags at a looser 30 mph threshold, so location-based tests can't be fully trusted. One additional check that would help decide is having IT confirm that the 13 default IPs and the Champaign IP block are approved company, VPN or mobile-carrier addresses.
