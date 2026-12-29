# Temporal in 5 minutes

## The problem

Think about ordering a pizza online:

1. You pay.
2. The shop makes the pizza.
3. A rider is found.
4. The pizza is delivered.
5. If no rider is found in 30 minutes, you get your money back.

Now imagine the shop's computer **restarts** between step 2 and step 3. A normal program forgets everything: was the payment taken, was the pizza made, how long has it been waiting? Someone has to fix it by hand.

Hiring has the same problem, only it takes weeks instead of minutes.

## What Temporal does

Temporal is like a **notebook that never gets lost**. Before and after every step, it writes down what happened. If the computer restarts, the program reads the notebook and continues from exactly where it stopped. It doesn't start again from the beginning or do any step twice.

## The main words

| Word | In the pizza example | In HireFlow |
|---|---|---|
| **Workflow** | The whole order, from payment to delivery | One candidate's journey, from applying to their first day |
| **Activity** | One real-world step: take payment, call a rider | Send an email, ask the AI, book a meeting |
| **Retry** | The card machine fails, so try again | The AI provider is busy, so try again in a few seconds |
| **Timer** | "Wait 30 minutes for a rider" | "Wait 3 days for the candidate to reply" |
| **Signal** | The customer adds "no onions" | The candidate picks an interview time |
| **Query** | The customer checks "where is my pizza?" | The web app asks "what stage is this candidate in?" |
| **Update** | The customer changes the address and waits for "OK" | The manager approves an offer and gets "accepted" or "salary out of range" at once |
| **Saga** | No rider found, so refund the payment | The laptop order fails, so delete the email account and HR record already made |
| **Worker** | The kitchen staff doing the work | The program `hireflow-worker` that runs our code |
| **Temporal server** | The manager holding the notebook | `hireflow-dev-server`, which stores every workflow's history |

## Why this matters for AI agents

AI agents are slow, cost money and sometimes fail. They also often wait for people. With Temporal:
- if the AI call fails, it's **retried** automatically, or another provider is used,
- if the program crashes after 5 AI calls, those 5 are **not paid for again**,
- the agent can **wait days** for a human answer without keeping a program busy,
- you can **see every step** the agent took in the Temporal UI.

## One candidate in HireFlow, in plain words

1. Sara applies, and a workflow starts just for her.
2. The AI scores her CV, and the workflow **waits** for the recruiter.
3. The recruiter clicks approve (an **Update**).
4. The AI suggests interview times, and the workflow **waits up to 3 days** (a **Timer**) for Sara to pick one (a **Signal**).
5. The interviews happen in parallel (**child workflows**), and the AI summarises the feedback.
6. The manager approves an offer, and Sara accepts.
7. Onboarding creates her accounts. If one step fails, the earlier ones are undone (a **saga**).

Even if the computer restarts at any point in these weeks, nothing is lost.

## Next

- [Glossary](glossary.md): every technical word in one line
- [Overview](00-overview.md): how HireFlow is built
- [Demo script](demo.md): see all of this running
