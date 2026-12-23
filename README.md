# Inventory Shortage Agent

A small Python agent that finds items about to run out of stock, works out whether a purchase order is the cause, and drafts a message asking the vendor for faster delivery.

![Eight items that run short between 26 December and 5 January. For five of them the agent proposes to expedite a purchase order line, and three go to the planner](docs/shortages.png)

**Result:** 8 of 13 items run short within 30 days, and the offline rules match all 8 answers worked out by hand. They were written for these eight cases, so this shows that the parts work together, not that the rules are clever. AI mode has not been run live yet.

```bash
python3 -m shortage_agent demo
```

You need Python 3.12 and nothing else. A person approves every message, and nothing is ever sent. All data here is synthetic. This is a portfolio project, and it makes no claims about business results.

## The problem

My [D365FO Vendor Delivery Management](https://github.com/faizalam70806/D365FO-Vendor-Delivery-Management) project finds purchase order lines that are late. But a late line is not always urgent. If there is plenty of stock, it can wait. If stock runs out next week, someone has to call the vendor today.

This project answers the next question: **what do those lines do to stock?** For each item it projects 30 days of stock, and for each item that runs short it proposes one of two things:

- **Expedite:** ask the vendor to deliver one order line by a certain date.
- **Escalate:** hand it to the planner, because no open order can prevent the shortage.

## How to run

You need Python 3.12. There is nothing to install.

```bash
python3 -m shortage_agent demo
```

The demo runs the whole flow with scripted review answers and writes to `demo_output/`. To review the proposals yourself:

```bash
python3 -m shortage_agent plan
python3 -m shortage_agent review
```

| Command | What it does |
|---|---|
| `stock` | Shows projected stock and the orders that were not counted |
| `plan` | Makes one proposal for each at-risk item. `plan --ai` uses Claude |
| `review` | Shows the figures, reason and draft, and asks you to approve, edit or reject |
| `log` | Shows the decision log |
| `score` | Compares the latest plan with answers worked out by hand |

Run the tests with `python3 -m unittest`.

## Demo output

From a real run of `demo`, shortened where you see `[...]`.

```text
Stock for 30 days from 2026-12-18

Company  Item          On hand    Per day     Lowest  Runs short
DEMF     FILTER-02        4 ea        0.5        -11  2026-12-26
DEMF     SEAL-45         30 ea          2        -30  2027-01-02
USMF     ADH-11        22.5 kg       2.25        -45  2026-12-28
USMF     BELT-10         12 ea          1        -18  2026-12-30
USMF     BRG-6203       400 ea         10        100  -
USMF     FRAME-9         60 ea          5         10  -
USMF     GEAR-12         26 ea          1          0  -
USMF     GLUE-2        8.25 kg      0.275          0  -
USMF     MTR-3PH         36 ea          2        -14  2027-01-05
USMF     OIL-20           64 l          4        -56  2027-01-03
USMF     PUMP-3          70 ea          5        -35  2027-01-01
USMF     SEAL-45         45 ea          3        -45  2027-01-02
USMF     VALVE-7         40 ea          4          0  -

Open orders not counted as incoming stock:
  DEMF PO-51001 line 2: 6 ea of FILTER-02 was due 2026-12-03
  USMF PO-51001 line 2: 60 ea of SEAL-45 was due 2026-12-10
  USMF PO-51002 line 1: 50 kg of ADH-11 was due 2026-12-16
  USMF PO-51004 line 1: 80 ea of MTR-3PH was due 2026-12-02
  USMF PO-51006 line 1: 0.25 kg of GLUE-2 was due 2026-12-14
  USMF PO-51007 line 1: 100 l of OIL-20 has no due date

Plan: offline mode, no AI used
    1 DEMF FILTER-02  escalate
    2 USMF ADH-11     expedite PO-51002 line 1 by 2026-12-28
    3 USMF BELT-10    escalate
    4 USMF PUMP-3     expedite PO-51009 line 1 by 2027-01-01
    5 DEMF SEAL-45    escalate
    6 USMF SEAL-45    expedite PO-51001 line 2 by 2027-01-02
    7 USMF OIL-20     expedite PO-51007 line 1 by 2027-01-03
    8 USMF MTR-3PH    expedite PO-51004 line 1 by 2027-01-05

Review. The answers here come from a script, so the demo needs no typing.
8 proposals to review.

[...]

========================================================================
Proposal 2: EXPEDITE ADH-11 in USMF
  On hand       22.5 kg, uses 2.25 kg a day
  Runs short    2026-12-28, lowest -45 kg on 2027-01-16
  Order         PO-51002 line 1, 50 kg open, was due 2026-12-16, so not counted
  Ask vendor    50 kg by 2026-12-28
  If it works   lowest stock is 0 kg on 2026-12-27
  Reason        ADH-11 runs out on 2026-12-28. Order PO-51002 line 1 was due on 2026-12-16 and has no new date.

Draft to vendor V-077:

Hello,

We need 50 kg of ADH-11 from order PO-51002, line 1, by 2026-12-28. It was due on 2026-12-16 and we have no new date for it.

Can you deliver by 2026-12-28? If not, please send us the earliest date you can confirm.

Thank you
------------------------------------------------------------------------
[a]pprove, [e]dit, [r]eject or [s]kip? a
Logged as approved. Saved to outbox/0002-USMF-PO-51002-1.txt. Nothing was sent.

[...]

Decision log
  [...]
  2026-12-23 19:08:59 UTC | demo script | proposal 2: expedite USMF ADH-11 PO-51002 line 1 | approved | - | offline rules | 0 + 0 tokens
  2026-12-23 19:08:59 UTC | demo script | proposal 4: expedite USMF PUMP-3 PO-51009 line 1 | edited | A part delivery is easier for this vendor | offline rules | 0 + 0 tokens
  2026-12-23 19:08:59 UTC | demo script | proposal 7: expedite USMF OIL-20 PO-51007 line 1 | rejected | The vendor gave a new date by phone | offline rules | 0 + 0 tokens

Compared with the answers worked out by hand:
offline rules | started 2026-12-23 19:08:59 UTC
  right  DEMF FILTER-02  expected escalate
  right  USMF ADH-11     expected expedite PO-51002 / 1
  right  USMF BELT-10    expected escalate
  right  USMF PUMP-3     expected expedite PO-51009 / 1
  right  DEMF SEAL-45    expected escalate
  right  USMF SEAL-45    expected expedite PO-51001 / 2
  right  USMF OIL-20     expected expedite PO-51007 / 1
  right  USMF MTR-3PH    expected expedite PO-51004 / 1
Score: 8 of 8 | passed the checks on the first try: 8 | tokens: 0 in, 0 out

offline mode, no AI used. Files are in demo_output/. Nothing was sent.
```

## How it works

```mermaid
flowchart TD
    A[CSV files] --> B[(SQLite)]
    B --> C[SQL projects 30 days of stock]
    C --> D{Below zero?}
    D -- no --> E[Nothing to do]
    D -- yes --> F["Planner investigates with read-only tools:<br/>offline rules or Claude"]
    F --> G[One proposal]
    G --> H{Code checks pass?}
    H -- no, first time --> F
    H -- no, second time --> I[Marked for manual work]
    H -- yes --> J{A person decides}
    J -- approve or edit --> K["Text file in outbox/"]
    J -- approve, edit or reject --> L[(Decision log)]
```

**Stock rules**

- Stock on hand is as of the start of today. A delivery counts from the day it arrives.
- Which lines are open, and which due date applies, follows the vendor project: the status is `Backorder`, something is left to receive, and the confirmed date wins over the requested date.
- An order that is overdue or has no date does not count as incoming stock. It is flagged.
- An item is at risk if projected stock falls below zero. Exactly zero is fine.
- Companies are kept apart. `PO-51001` exists in both USMF and DEMF, for different items.
- Quantities are stored as whole thousandths. With floats, 8.25 kg used at 0.275 kg a day ends just below zero on day 30, which would be a false shortage.
- "Today" is fixed at 2026-12-18, so the results never change.

**Where to look in the code**

| File | What is in it |
|---|---|
| `stock.py` | The projection query and the what-if |
| `tools.py` | The three read-only tools |
| `checks.py`, `placeholders.py` | The checks on every proposal |
| `offline_planner.py`, `ai_planner.py` | The two planners, with the same tools and proposal format |
| `agent.py` | Propose, check, retry once, save |
| `review.py` | The review command, the outbox and the decision log |

## What the AI can and cannot do

| It can | It cannot |
|---|---|
| Read stock and open orders for an item | Change any data. Its database connection is read-only |
| Test "what if this order came on another date, or only a part of it" | Calculate stock itself. SQL and Python do that |
| Choose between expedite and escalate, and pick the order line, quantity and date | Get a proposal past the checks if it does not prevent the shortage |
| Write the reason and the draft message | Type a digit in them. It writes `{po}` or `{quantity}` and code fills in the value |
| Try once more after a failed check | Try forever. Tool rounds are limited, and then the item goes to manual work |
| | Send anything. There is no code for sending |

Code refuses a proposal if the order line belongs to another company or item, the quantity is more than what is still open, the date does not prevent the shortage, the text has a digit, or it escalates while an open order could still help.

Every tool call, reply and failed check is saved. SQLite triggers stop rows in the log tables from being changed or deleted.

## AI mode

**AI mode has not been run live yet.** It is tested only with a scripted fake client, without a network connection. A live run costs money, so the command asks before it starts.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-ai.txt
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
.venv/bin/python -m shortage_agent plan --ai
python3 -m shortage_agent score
```

The model is set in one place, `MODEL` in `shortage_agent/config.py`. The default is `claude-opus-5-6`, and `claude-haiku-5-5` is the cheaper choice. Never put an API key in this folder.

| Planner | Date | Score | Passed on the first try | Tokens |
|---|---|---|---|---|
| Offline rules | 2026-12-23 UTC | 8 of 8 | 8 | 0 |
| Claude | not run yet | | | |

The offline score shows that the parts work together. It does not show that the rules are clever, because they were written for these eight cases.

## Limits

- Daily usage is the same every day. There is no safety stock, no weekend calendar and no demand forecast.
- A proposal covers one order line. If only two orders together would prevent a shortage, the item is escalated.
- The text check finds digits. It does not find a figure written in words, such as "fifty". The reviewer sees the draft before it is saved.
- Text that the reviewer types in an edit is saved as typed, without checks.
- `plan` starts a new review list, so an item you approved earlier can be proposed again.
- The log is protected against changes through SQL, but not against someone who deletes the database file.
- If Claude refuses a request, the item goes to manual work. There is no second model to fall back on.
- Not included: production rescheduling, substitute items, sending messages, a web page and a connection to D365. The project has never run against a real D365 system.
